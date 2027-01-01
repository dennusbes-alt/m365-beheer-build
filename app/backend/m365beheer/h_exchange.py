"""Exchange-functies: message trace, transportregels (e-mailstroomregels) en connectors."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import logging

from .clients import ApiFout, parallel
from .context import Ctx, api

log = logging.getLogger('m365beheer')


def _s(v) -> str:
    if isinstance(v, list):
        return ', '.join(str(x) for x in v)
    return '' if v is None else str(v)


def prioriteit(c: Ctx, regel: str, v, nieuw: bool) -> int:
    """Prioriteit van een regel ('TransportRule', 'AntiPhishRule', ...) vooraf nakijken: Microsoft weigert een te hoog getal in het Engels."""
    try:
        n = int(str(v).strip())
    except ValueError:
        raise ApiFout('Vul bij prioriteit een heel getal in.')
    aantal = len(c.x.run(f'Get-{regel}'))
    hoogste = aantal if nieuw else max(aantal - 1, 0)
    if not 0 <= n <= hoogste:
        raise ApiFout(f'Prioriteit {n} kan niet. ' + (f'Kies 0 (hoogste) t/m {hoogste}' if hoogste else 'Alleen 0 kan: er zijn geen andere regels')
                      + (', of laat het veld leeg.' if nieuw else '.'))
    return n


def _lijst(v) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    return [x.strip() for x in str(v or '').replace(';', ',').replace('\n', ',').split(',') if x.strip()]


def _datum(s: str, eind: bool = False) -> str:
    """'2026-11-25' of ISO -> UTC ISO-tekst voor Exchange."""
    if not s:
        return ''
    d = datetime.fromisoformat(s.replace('Z', '+00:00')) if 'T' in s else datetime.fromisoformat(s)
    if 'T' not in s and eind:
        d = d + timedelta(days=1) - timedelta(seconds=1)
    if d.tzinfo is None:
        d = d.astimezone() if 'T' in s else d.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------------- Message trace ----------------
MAX_PER_BLOK = 5000          # Get-MessageTraceV2 geeft per aanvraag maximaal 5000 resultaten
BLOK = timedelta(days=10) - timedelta(seconds=1)   # Microsoft staat maximaal 10 dagen per aanvraag toe
MAX_TOTAAL = 100000


def _tijd(s: str) -> datetime:
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _adres_patroon(w: str) -> str:
    """'domein.nl' / '@domein.nl' -> '*@domein.nl'; volledig adres blijft; '*' mag de gebruiker zelf gebruiken."""
    w = w.strip()
    if '*' in w:
        return w
    if w.startswith('@'):
        return '*' + w
    if '@' not in w and '.' in w:
        return '*@' + w
    if '@' not in w:
        return f'*{w}*'
    return w


@api('trace.search')
def trace_search(c: Ctx, b: dict) -> dict:
    """Berichten zoeken, tot 90 dagen terug. Een langere periode dan 10 dagen wordt automatisch opgedeeld in blokken van
    maximaal 10 dagen die tegelijk worden opgevraagd. Een blok met 5000 resultaten (het maximum) wordt verder opgedeeld,
    zodat er geen berichten wegvallen."""
    nu = datetime.now(timezone.utc)
    start = _tijd(_datum(b.get('start')) or _iso(nu - timedelta(days=2)))
    eind = _tijd(_datum(b.get('end'), eind=True) or _iso(nu))
    grens = nu - timedelta(days=90) + timedelta(minutes=5)
    if start < grens:
        start = grens
    if eind > nu:
        eind = nu
    if eind <= start:
        raise ApiFout('De einddatum moet na de begindatum liggen.')
    filt = {}
    # v2.126.5: afzender/ontvanger mag ook een domein zijn (domein.nl, @domein.nl of *@domein.nl) of een deel van een adres (*info*).
    # Exchange krijgt dan een wildcard; weigert Exchange die, dan zonder dat filter opvragen en hier filteren (`na`).
    na: dict = {}
    for veld, param in (('sender', 'SenderAddress'), ('recipient', 'RecipientAddress')):
        if not b.get(veld):
            continue
        waarden = [_adres_patroon(w) for w in _lijst(b[veld])]
        filt[param] = waarden
        if any('*' in w for w in waarden):
            na[param] = waarden
    for veld, param in (('messageId', 'MessageId'), ('fromIp', 'FromIP'), ('toIp', 'ToIP')):
        if str(b.get(veld) or '').strip():
            filt[param] = str(b[veld]).strip()
    if b.get('status'):
        filt['Status'] = _lijst(b['status'])
    if b.get('subject'):
        filt['Subject'] = str(b['subject'])
        filt['SubjectFilterType'] = 'Contains'
    x = c.x
    oud = {'v': False}   # tenant zonder Get-MessageTraceV2: oude cmdlet (alleen laatste 10 dagen, geen onderwerpfilter)

    def blok(van: datetime, tot: datetime, diepte: int = 0) -> list[dict]:
        p = {**filt, 'StartDate': _iso(van), 'EndDate': _iso(tot), 'ResultSize': MAX_PER_BLOK}
        try:
            if oud['v']:
                raise ApiFout('not recognized')
            rijen = x.run('Get-MessageTraceV2', **p)
        except ApiFout as e:
            if any(k in p for k in na) and 'not recognized' not in str(e).lower():   # wildcard geweigerd: zonder adresfilter, hier filteren
                log.info('Message trace: wildcard geweigerd (%s), zonder adresfilter opnieuw', str(e)[:160])
                for k in na:
                    filt.pop(k, None)
                return blok(van, tot, diepte)
            if 'not recognized' not in str(e).lower() and not ('is not' in str(e).lower() and 'cmdlet' in str(e).lower()):
                raise
            oud['v'] = True
            p.pop('Subject', None), p.pop('SubjectFilterType', None)
            p['PageSize'] = p.pop('ResultSize')
            rijen = x.run('Get-MessageTrace', **p)
        # Maximum bereikt: periode halveren en beide helften opvragen (tot op een half uur nauwkeurig)
        if len(rijen) >= MAX_PER_BLOK and tot - van > timedelta(minutes=30) and diepte < 8:
            midden = van + (tot - van) / 2   # na elkaar: binnen een blok geen nieuwe taken op de gedeelde werkpool
            return blok(van, midden, diepte + 1) + blok(midden, tot, diepte + 1)
        return rijen

    blokken, van = [], start
    while van < eind:
        tot = min(van + BLOK, eind)
        blokken.append((van, tot))
        van = tot
    r = parallel({str(k): (lambda a=a, z=z: blok(a, z)) for k, (a, z) in enumerate(blokken)})
    rijen, fouten = [], []
    for k in sorted(r, key=int):
        if isinstance(r[k], Exception):
            fouten.append(r[k])
        else:
            rijen.extend(r[k])
    if fouten and not rijen:
        raise fouten[0]
    for f in fouten[:3]:
        c.L(f'FOUT bij een deel van de periode: {f}')
    gezien, uit = set(), []
    import fnmatch
    for param, waarden in na.items():   # altijd nog eens zelf controleren (ook als Exchange de wildcard wel deed)
        veld = 'SenderAddress' if param == 'SenderAddress' else 'RecipientAddress'
        rijen = [m for m in rijen if any(fnmatch.fnmatch(_s(m.get(veld)).lower(), w.lower()) for w in waarden)]
    for m in rijen:
        sleutel = (_s(m.get('MessageTraceId')), _s(m.get('RecipientAddress')), _s(m.get('Received')))
        if sleutel in gezien:
            continue
        gezien.add(sleutel)
        uit.append({'received': _s(m.get('Received')), 'sender': _s(m.get('SenderAddress')), 'recipient': _s(m.get('RecipientAddress')),
                    'subject': _s(m.get('Subject')), 'status': _s(m.get('Status')), 'size': m.get('Size') or 0,
                    'traceId': _s(m.get('MessageTraceId')), 'messageId': _s(m.get('MessageId')), 'fromIp': _s(m.get('FromIP')),
                    'toIp': _s(m.get('ToIP'))})
    uit.sort(key=lambda m: m['received'], reverse=True)
    afgekapt = len(uit) > MAX_TOTAAL
    if oud['v'] and (nu - start).days > 10:
        c.L('Let op: deze klant heeft nog de oude message trace; Microsoft geeft dan alleen de laatste 10 dagen.')
    return {'messages': uit[:MAX_TOTAAL], 'start': _iso(start), 'end': _iso(eind), 'blocks': len(blokken), 'truncated': afgekapt}


@api('trace.detail')
def trace_detail(c: Ctx, b: dict) -> dict:
    p = {'MessageTraceId': b['traceId'], 'RecipientAddress': b['recipient']}
    try:
        rijen = c.x.run('Get-MessageTraceDetailV2', **p)
    except ApiFout as e:
        if 'not recognized' not in str(e).lower():
            raise
        rijen = c.x.run('Get-MessageTraceDetail', **p)
    return {'events': [{'date': _s(r.get('Date')), 'event': _s(r.get('Event')), 'action': _s(r.get('Action')),
                        'detail': _s(r.get('Detail')), 'data': _s(r.get('Data'))[:2000]} for r in rijen]}


# ---------------- Transportregels ----------------
@api('rules.list')
def rules_list(c: Ctx, b: dict) -> dict:
    uit = []
    for r in c.x.run('Get-TransportRule', ResultSize='Unlimited'):
        uit.append({'id': _s(r.get('Guid') or r.get('Identity')), 'name': _s(r.get('Name')), 'state': _s(r.get('State')),
                    'priority': r.get('Priority'), 'mode': _s(r.get('Mode')), 'desc': _s(r.get('Description')),
                    'comments': _s(r.get('Comments')), 'modified': _s(r.get('WhenChanged'))})
    uit.sort(key=lambda r: (r['priority'] if isinstance(r['priority'], int) else 999))
    return {'rules': uit}


# Eenvoudige voorwaarden en acties die vaak nodig zijn (vrij uit te breiden)
VOORWAARDEN = {'from': ('From', True), 'sentTo': ('SentTo', True), 'subjectContains': ('SubjectContainsWords', True),
               'subjectOrBodyContains': ('SubjectOrBodyContainsWords', True), 'senderDomain': ('SenderDomainIs', True),
               'recipientDomain': ('RecipientDomainIs', True), 'fromScope': ('FromScope', False), 'sentToScope': ('SentToScope', False),
               'attachmentExt': ('AttachmentExtensionMatchesWords', True)}
ACTIES = {'redirectTo': ('RedirectMessageTo', True), 'bccTo': ('BlindCopyTo', True), 'addTo': ('AddToRecipients', True),
          'prependSubject': ('PrependSubject', False), 'setScl': ('SetSCL', False), 'reject': ('RejectMessageReasonText', False),
          'moderateBy': ('ModerateMessageByUser', True), 'setHeaderName': ('SetHeaderName', False), 'setHeaderValue': ('SetHeaderValue', False)}


@api('rules.create')
def rules_create(c: Ctx, b: dict) -> dict:
    if not str(b.get('name') or '').strip():
        raise ApiFout('Geef de regel een naam.')
    p: dict = {'Name': b['name'].strip(), 'Enabled': bool(b.get('enabled', True)), 'Mode': b.get('mode') or 'Enforce'}
    for sleutel, (param, lijst) in {**VOORWAARDEN, **ACTIES}.items():
        v = b.get(sleutel)
        if v in (None, '', []):
            continue
        p[param] = _lijst(v) if lijst else (int(v) if param == 'SetSCL' else str(v))
    if b.get('disclaimer'):
        p.update(ApplyHtmlDisclaimerText=str(b['disclaimer']), ApplyHtmlDisclaimerLocation=b.get('disclaimerLocation') or 'Append',
                 ApplyHtmlDisclaimerFallbackAction=b.get('disclaimerFallback') or 'Wrap')
    if b.get('delete'):
        p['DeleteMessage'] = True
    if b.get('stop'):
        p['StopRuleProcessing'] = True
    if b.get('priority') not in (None, ''):
        p['Priority'] = prioriteit(c, 'TransportRule', b['priority'], True)
    if b.get('comments'):
        p['Comments'] = str(b['comments'])
    if not any(k in p for k in (*[v[0] for v in ACTIES.values()], 'ApplyHtmlDisclaimerText', 'DeleteMessage')):
        raise ApiFout('Kies minimaal één actie.')
    c.x.run('New-TransportRule', **p)
    c.L(f"Regel '{p['Name']}' aangemaakt.")
    return {}


@api('rules.set')
def rules_set(c: Ctx, b: dict) -> dict:
    rid = b['id']
    if 'enabled' in b:
        c.x.run('Enable-TransportRule' if b['enabled'] else 'Disable-TransportRule', Identity=rid)
        c.L(f"Regel {'ingeschakeld' if b['enabled'] else 'uitgeschakeld'}.")
    if b.get('priority') not in (None, ''):
        c.x.run('Set-TransportRule', Identity=rid, Priority=prioriteit(c, 'TransportRule', b['priority'], False))
        c.L(f"Prioriteit gewijzigd naar {b['priority']}.")
    return {}


@api('rules.delete')
def rules_delete(c: Ctx, b: dict) -> dict:
    for rid in b.get('ids') or [b.get('id')]:
        try:
            c.x.run('Remove-TransportRule', Identity=rid, Confirm=False)
            c.L(f'Regel verwijderd: {rid}')
        except ApiFout as e:
            c.L(f'FOUT {rid}: {e}')
    return {}


# ---------------- Connectors ----------------
@api('connectors.list')
def connectors_list(c: Ctx, b: dict) -> dict:
    uit = []
    for soort, cmd in (('Inkomend', 'Get-InboundConnector'), ('Uitgaand', 'Get-OutboundConnector')):
        for r in c.x.run(cmd):
            uit.append({'id': _s(r.get('Guid') or r.get('Identity')), 'name': _s(r.get('Name')), 'dir': soort,
                        'enabled': bool(r.get('Enabled')), 'type': _s(r.get('ConnectorType')), 'comment': _s(r.get('Comment')),
                        'domains': _s(r.get('SenderDomains') if soort == 'Inkomend' else r.get('RecipientDomains')),
                        'ips': _s(r.get('SenderIPAddresses')), 'smarthosts': _s(r.get('SmartHosts')),
                        'tls': _s(r.get('RequireTls') if soort == 'Inkomend' else r.get('TlsSettings')),
                        'useMx': bool(r.get('UseMXRecord'))})
    return {'connectors': uit}


@api('connectors.create')
def connectors_create(c: Ctx, b: dict) -> dict:
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de connector een naam.')
    eigen = b.get('type') == 'OnPremises'
    if b.get('dir') == 'Uitgaand':   # Microsoft weigert deze anders met een Engelse melding
        if eigen and not _lijst(b.get('smarthosts')):
            raise ApiFout('Vul de eigen mailserver (smarthost) in waar de e-mail naartoe moet.')
    elif eigen and not _lijst(b.get('ips')):
        raise ApiFout('Vul de IP-adressen van de eigen mailserver in; daaraan herkent Exchange die server.')
    if b.get('dir') == 'Uitgaand':
        p = {'Name': naam, 'ConnectorType': b.get('type') or 'Partner', 'Enabled': bool(b.get('enabled', True)),
             'RecipientDomains': _lijst(b.get('domains')) or ['*'], 'Comment': b.get('comment') or None}
        hosts = _lijst(b.get('smarthosts'))
        if hosts:
            p.update(SmartHosts=hosts, UseMXRecord=False)
        else:
            p['UseMXRecord'] = True
        if b.get('tls'):
            p['TlsSettings'] = b['tls']
        c.x.run('New-OutboundConnector', **p)
    else:
        p = {'Name': naam, 'ConnectorType': b.get('type') or 'Partner', 'Enabled': bool(b.get('enabled', True)),
             'SenderDomains': _lijst(b.get('domains')) or ['*'], 'Comment': b.get('comment') or None,
             'RequireTls': bool(b.get('requireTls'))}
        ips = _lijst(b.get('ips'))
        if ips:
            p.update(SenderIPAddresses=ips, RestrictDomainsToIPAddresses=bool(b.get('restrictIps')))
        c.x.run('New-InboundConnector', **p)
    c.L(f"Connector '{naam}' aangemaakt.")
    return {}


@api('connectors.set')
def connectors_set(c: Ctx, b: dict) -> dict:
    cmd = 'Set-OutboundConnector' if b.get('dir') == 'Uitgaand' else 'Set-InboundConnector'
    c.x.run(cmd, Identity=b['id'], Enabled=bool(b.get('enabled')))
    c.L(f"Connector {'ingeschakeld' if b.get('enabled') else 'uitgeschakeld'}.")
    return {}


@api('connectors.delete')
def connectors_delete(c: Ctx, b: dict) -> dict:
    cmd = 'Remove-OutboundConnector' if b.get('dir') == 'Uitgaand' else 'Remove-InboundConnector'
    c.x.run(cmd, Identity=b['id'], Confirm=False)
    c.L('Connector verwijderd.')
    return {}


# ---------------- Quarantaine (v2.126.8) ----------------
Q_TYPES = {'Spam': 'Spam', 'HighConfSpam': 'Spam (hoge zekerheid)', 'Bulk': 'Bulk', 'Phish': 'Phishing', 'HighConfPhish': 'Phishing (hoge zekerheid)',
           'Malware': 'Malware', 'TransportRule': 'Transportregel', 'SPOMalware': 'Malware (SharePoint)', 'FileTypeBlock': 'Geblokkeerd bestandstype'}


def _q_fout(e: Exception) -> ApiFout:
    t = str(e)
    if 'not recognized' in t.lower() or 'access' in t.lower() or 'denied' in t.lower() or 'permission' in t.lower():
        return ApiFout('Quarantaine beheren lukt niet bij deze klant: de GDAP-rol Security Administrator of Exchange Administrator ontbreekt '
                       f'(of is nog niet actief). Melding van Exchange: {t[:200]}')
    return ApiFout(t)


def _q_status(v) -> str:
    """Exchange geeft de status soms in hoofdletters (NOTRELEASED): altijd de vaste schrijfwijze."""
    t = _s(v)
    vast = {x.lower(): x for x in ('NotReleased', 'Released', 'Requested', 'Denied', 'PreparingToRelease', 'Error', 'Approved')}
    return vast.get(t.lower(), t)


def _q_rij(r: dict) -> dict:
    ont = r.get('RecipientAddress')
    soort = _s(r.get('QuarantineTypes') or r.get('Type'))
    return {'id': _s(r.get('Identity')), 'received': _s(r.get('ReceivedTime')), 'sender': _s(r.get('SenderAddress')),
            'recipients': [_s(x) for x in ont] if isinstance(ont, list) else [x for x in _s(ont).split(',') if x],
            'subject': _s(r.get('Subject')), 'type': soort, 'typeNl': Q_TYPES.get(soort, soort), 'status': _q_status(r.get('ReleaseStatus')),
            'expires': _s(r.get('Expires')), 'messageId': _s(r.get('MessageId')), 'policy': _s(r.get('PolicyName')),
            'direction': _s(r.get('Direction')), 'size': r.get('Size'), 'released': [_s(x) for x in (r.get('ReleasedUser') or [])]
            if isinstance(r.get('ReleasedUser'), list) else []}


@api('quar.list')
def quar_list(c: Ctx, b: dict) -> dict:
    """Berichten in quarantaine (tot 30 dagen terug). Afzender/ontvanger mag een adres, domein of deel met * zijn: exacte adressen gaan
    naar Exchange, de rest filteren we hier. {sender, recipient, subject, messageId, type, status, start, end}"""
    import fnmatch
    nu = datetime.now(timezone.utc)
    start = _tijd(_datum(b.get('start')) or _iso(nu - timedelta(days=7)))
    eind = _tijd(_datum(b.get('end'), eind=True) or _iso(nu))
    p: dict = {'StartReceivedDate': _iso(start), 'EndReceivedDate': _iso(eind), 'PageSize': 1000}
    na: dict = {}
    for veld, param in (('sender', 'SenderAddress'), ('recipient', 'RecipientAddress')):
        if not b.get(veld):
            continue
        w = [_adres_patroon(x) for x in _lijst(b[veld])]
        if any('*' in x for x in w):
            na[veld] = [x.lower() for x in w]
        else:
            p[param] = w
    if str(b.get('messageId') or '').strip():
        p = {'MessageId': str(b['messageId']).strip()}   # Message-ID gaat niet samen met de andere filters
    if b.get('type'):
        p['QuarantineTypes'] = _lijst(b['type'])
    if b.get('status'):
        p['ReleaseStatus'] = _lijst(b['status'])
    uit: list[dict] = []
    try:
        for pagina in range(1, 6):   # hooguit 5000 berichten
            rijen = c.x.run('Get-QuarantineMessage', **p, Page=pagina)
            uit.extend(_q_rij(r) for r in rijen)
            if len(rijen) < 1000:
                break
    except ApiFout as e:
        raise _q_fout(e) from e
    if na.get('sender'):
        uit = [m for m in uit if any(fnmatch.fnmatch(m['sender'].lower(), w) for w in na['sender'])]
    if na.get('recipient'):
        uit = [m for m in uit if any(fnmatch.fnmatch(x.lower(), w) for x in m['recipients'] for w in na['recipient'])]
    if str(b.get('subject') or '').strip():
        t = str(b['subject']).strip().lower()
        uit = [m for m in uit if t in m['subject'].lower()]
    uit.sort(key=lambda m: m['received'], reverse=True)
    return {'messages': uit, 'types': Q_TYPES, 'truncated': len(uit) >= 5000}


@api('quar.preview')
def quar_preview(c: Ctx, b: dict) -> dict:
    try:
        r = c.x.een('Preview-QuarantineMessage', Identity=b['id']) or {}
    except ApiFout as e:
        raise _q_fout(e) from e
    body = _s(r.get('Body'))
    return {'subject': _s(r.get('Subject')), 'sender': _s(r.get('SenderAddress')), 'body': body[:200000], 'html': bool(r.get('IsHtml', '<' in body[:200])),
            'attachments': [_s(a) for a in (r.get('AttachmentNames') or [])] if isinstance(r.get('AttachmentNames'), list) else []}


@api('quar.release')
def quar_release(c: Ctx, b: dict) -> dict:
    """{ids: [...], users?: [...] (anders alle ontvangers), allowSender?: bool, report?: bool (vals alarm melden bij Microsoft)}"""
    ids = [str(i) for i in (b.get('ids') or []) if i]
    if not ids:
        raise ApiFout('Kies minimaal één bericht.')
    ok, fout, zonder_extra = 0, [], False
    for i in ids:
        p: dict = {'Identity': i}
        if b.get('users'):
            p['User'] = _lijst(b['users'])
        else:
            p['ReleaseToAll'] = True
        if b.get('allowSender') and not zonder_extra:
            p['AllowSender'] = True
        if b.get('report') and not zonder_extra:
            p['ReportFalsePositive'] = True
        try:
            try:
                c.x.run('Release-QuarantineMessage', **p)
            except ApiFout as e:
                # v2.126.11: AllowSender/ReportFalsePositive roepen intern Get-HostedContentFilterPolicy aan; die is via GDAP soms niet
                # beschikbaar ('not recognized'). Dan gewoon vrijgeven; de afzender zetten we daarna zelf op de toegestane lijst.
                if ('AllowSender' in p or 'ReportFalsePositive' in p) and 'not recognized' in str(e).lower():
                    zonder_extra = True
                    p.pop('AllowSender', None), p.pop('ReportFalsePositive', None)
                    c.x.run('Release-QuarantineMessage', **p)
                else:
                    raise
            ok += 1
        except ApiFout as e:
            t = str(e)
            if 'already' in t.lower() and 'released' in t.lower():
                ok += 1
                continue
            fout.append(str(_q_fout(e)))
    toegestaan: list[str] = []
    if ok and b.get('allowSender') and zonder_extra:
        afz = sorted({str(s).strip().lower() for s in (b.get('senders') or []) if str(s).strip()})
        if afz:
            try:   # Tenant Allow/Block List: afzender toestaan (30 dagen na laatste gebruik, zoals Microsoft aanraadt)
                c.x.run('New-TenantAllowBlockListItems', ListType='Sender', Entries=afz, Allow=True, RemoveAfter=45,
                        Notes='Toegestaan bij vrijgeven uit quarantaine (Justdata beheer)')
                toegestaan = afz
            except ApiFout as e:   # zonder einddatum toestaan mag bij afzenders niet van Microsoft: dus geen tweede poging
                fout.append(f'Vrijgegeven, maar de afzender kon niet worden toegestaan: {str(e)[:200]}')
    if ok:
        c.L(f'{ok} bericht(en) vrijgegeven uit quarantaine' + (' (afzender voortaan toegestaan)' if b.get('allowSender') and (toegestaan or not zonder_extra) else '') + '.')
    if fout and not ok:
        raise ApiFout(fout[0])
    return {'ok': ok, 'failed': len([f for f in fout if not f.startswith('Vrijgegeven')]), 'errors': fout[:5], 'allowed': toegestaan}


@api('quar.delete')
def quar_delete(c: Ctx, b: dict) -> dict:
    ids = [str(i) for i in (b.get('ids') or []) if i]
    if not ids:
        raise ApiFout('Kies minimaal één bericht.')
    ok, fout = 0, []
    for i in ids:
        try:
            c.x.run('Delete-QuarantineMessage', Identity=i, Confirm=False)
            ok += 1
        except ApiFout as e:
            fout.append(str(_q_fout(e)))
    if fout and not ok:
        raise ApiFout(fout[0])
    c.L(f'{ok} bericht(en) uit quarantaine verwijderd.')
    return {'ok': ok, 'failed': len(fout), 'errors': fout[:5]}
