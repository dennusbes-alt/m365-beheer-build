"""Gevoeligheidslabels in Microsoft 365 zetten volgens het labelplan (v2.145, 'lab.', Microsoft 365 > Compliance > Gevoeligheidslabels).

Microsoft heeft geen Graph-API om gevoeligheidslabels aan te maken; dat kan alleen met Security & Compliance PowerShell (New-Label,
New-LabelPolicy). De app gebruikt daarvoor dezelfde REST-route als de ExchangeOnlineManagement-module (Connect-IPPSSession):
POST https://ps.compliance.protection.outlook.com/adminapi/beta/{tenant}/InvokeCommand met een token voor
https://ps.compliance.protection.outlook.com (zelfde app-registratie en GDAP-rollen; Compliance Administrator of Security Administrator).
Een doorverwijzing naar de regio van de klant (301/302/307/308) wordt opnieuw gepost.

- `lab.stand`: labels en labelbeleid in de tenant (Security & Compliance; lukt dat niet, dan alleen-lezen via Graph beta).
- `lab.plan {projectId?, profile?}`: het plan om toe te passen: het labelplan van het project (moet akkoord van de klant hebben) of het
  standaardvoorstel ('algemeen' / 'zorg'), met de stappen die de app gaat doen (`stappen`).
- `lab.toepassen {projectId?, profile?}`: per label New-Label of Set-Label (kleur, uitleg, markering, versleuteling, alleen binnen de
  organisatie, labels voor Teams en sites), daarna één labelbeleid 'Justdata - Gevoeligheidslabels' voor iedereen met standaardlabel,
  verplicht labelen en reden bij verlagen. Nog een keer uitvoeren werkt bij (niets dubbel). Met projectId: het plan krijgt `applied`
  (kompasstap), de projecttaak voor de labels wordt afgerond en er komt een notitie bij die taak.
Microsoft publiceert labels en beleid binnen 24 uur bij de gebruikers. NIET getest met een echte tenant (REST-route, hashtabellen als JSON).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from concurrent.futures import Future
from datetime import datetime
from typing import Any

from .clients import NULL, ApiFout, _exo_fout, _sessie, _verstuur
from .context import Ctx, api

log = logging.getLogger('m365beheer')
BELEID = 'Justdata - Gevoeligheidslabels'
RECHTEN = 'VIEW,VIEWRIGHTSDATA,DOCEDIT,EDIT,PRINT,EXTRACT,REPLY,REPLYALL,FORWARD,OBJMODEL'
EXTERN_LEZEN = 'VIEW,VIEWRIGHTSDATA,REPLY,REPLYALL'   # externen na aanmelden: alleen lezen en antwoorden
TAAK_RE = r'gevoeligheidslabel|sensitivity label|\blabels?\b|classificatie'


class Compliance:
    """Security & Compliance-cmdlets via de REST-API van Connect-IPPSSession (zelfde vorm als clients.Exchange)."""

    def __init__(self, tenant_id: str, token, anker_domein: str = ''):
        self.url = f'https://ps.compliance.protection.outlook.com/adminapi/beta/{tenant_id}/InvokeCommand'
        self._token = token
        self.s = _sessie()
        # v2.153.1: zoals de ExchangeOnlineManagement-module: anker (bepaalt de regio; zonder anker gaf Microsoft 'Internal Server
        # Error'), JSON-antwoord en een vaste connection-id per sessie.
        self.anker = f'UPN:OAuthUser@{anker_domein}' if anker_domein else f'TID:{tenant_id}'
        self.verbinding = str(uuid.uuid4())

    def run(self, cmdlet: str, _timeout: Any = (10, 120), **params: Any) -> list[dict]:
        body = {'CmdletInput': {'CmdletName': cmdlet, 'Parameters': {k: (None if v is NULL else v) for k, v in params.items() if v is not None}}}
        uit, url = [], self.url
        while url:
            r = None
            for _ in range(4):
                h = {'Authorization': 'Bearer ' + self._token(), 'Content-Type': 'application/json', 'Accept': 'application/json',
                     'X-CmdletName': cmdlet, 'X-ClientApplication': 'ExoManagementModule', 'X-ClientModuleVersion': '3.10.0',
                     'Prefer': 'odata.maxpagesize=1000', 'X-ResponseFormat': 'json', 'X-SerializationLevel': 'Partial',
                     'X-AnchorMailbox': self.anker, 'connection-id': self.verbinding, 'client-request-id': str(uuid.uuid4())}
                r = _verstuur(self.s, 'POST', url, json=body, headers=h, timeout=_timeout, allow_redirects=False)
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get('Location'):   # regio van de klant
                    nieuw = regio_url(r.headers['Location'])
                    if nieuw == url:
                        raise ApiFout('Security & Compliance verwijst steeds naar hetzelfde adres (doorverwijzing in een kring).')
                    log.info('Security & Compliance: doorverwezen naar %s', nieuw.split('/adminapi')[0])
                    self.url = url = nieuw
                    continue
                if r.status_code in (429, 503):
                    time.sleep(3)
                    continue
                break
            if r.status_code >= 400:
                fout = _exo_fout(r)
                # v2.154: de volledige melding van Microsoft in het logboek (bij 'Invalid Operation' staat de echte reden vaak dieper)
                log.info('Security & Compliance %s: HTTP %s %s | %s', cmdlet, r.status_code, fout[:300], (r.text or '')[:1500].replace('\n', ' '))
                raise ApiFout(_diep(r) or fout, r.status_code)
            if not r.content:
                break
            j = r.json()
            v = j.get('value')
            uit.extend(v if isinstance(v, list) else [j] if j else [])
            url = j.get('@odata.nextLink')
        return uit


def _diep(r) -> str:
    """De meest concrete melding uit het foutantwoord (InnerError/details/Message), zonder technische voorvoegsels."""
    import json as _j
    try:
        j = r.json()
    except ValueError:
        return ''
    teksten: list[str] = []

    def loop(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k.lower() in ('message', 'value') and isinstance(v, str) and v.strip():
                    teksten.append(v.strip())
                else:
                    loop(v)
        elif isinstance(x, list):
            for y in x:
                loop(y)
        elif isinstance(x, str) and x.lstrip().startswith('{'):
            try:
                loop(_j.loads(x))
            except ValueError:
                pass
    loop(j)
    schoon = [t.split('|')[-1].strip() for t in teksten]
    schoon = [t for t in schoon if t and t.lower() not in ('invalid operation', 'invalidoperation') and not t.startswith('{')]
    # v2.161.12: 'Exception of type ... was thrown' en 'Error executing cmdlet' zeggen niets; de echte melding staat in details
    echt = [t for t in schoon if not re.match(r'(exception of type|error executing cmdlet)', t, re.I)]
    beste = max(echt or schoon, key=len) if schoon else ''
    return uitleg_fout(beste)[:600]


RMS_UIT = ('versleuteling kan niet: Azure Rights Management staat uit bij deze klant. Zet het aan in het Microsoft 365-beheercentrum '
           '(Instellingen > Organisatie-instellingen > Microsoft Azure Information Protection) of met Enable-AipService, en pas daarna opnieuw toe')


def uitleg_fout(t: str) -> str:
    if re.search(r'Rights Management is not active|RmsInactiveForTenant', t or '', re.I):
        return RMS_UIT
    return t


def _ipps(c: Ctx) -> Compliance:
    # v2.146.3: nooit interactief. In de eigen Justdata-tenant opende dit een browserlogin die niemand zag, waardoor het scherm
    # eindeloos bleef laden. Zonder geldig token: direct een fout (terugval op Graph, alleen lezen, met de echte melding).
    anker = next((d['id'] for d in (c.t.domeinen or []) if d.get('initial')), '') or getattr(c.t, 'standaard_domein', '') or ''
    return Compliance(c.t.id, lambda: c.t._auth.token(c.t.id, 'ipps', interactief=False), anker)


def regio_url(loc: str) -> str:
    """Doorverwijzing naar de regio van de klant. Microsoft stuurt een adres op de beheer-backend (`*.admin.protection.outlook.com`,
    vaak poort 446) dat zo niet bereikbaar is: de module zet dat om naar `*.ps.compliance.protection.outlook.com` op poort 443.
    Zonder die omzetting bleef de aanroep hangen ('geen antwoord binnen 45 s' / 'Geen verbinding met Microsoft')."""
    u = loc.replace('.admin.protection.outlook.com', '.ps.compliance.protection.outlook.com', 1)
    return re.sub(r'^(https://[^/:]+):446(?=/|$)', r'\1', u)


def _naam(x: dict) -> str:
    return str(x.get('DisplayName') or x.get('Name') or x.get('displayName') or x.get('name') or '')


# ---------------------------------------------------------------- van labelplan naar cmdlet-parameters (los te testen)
def _markering(tekst: str) -> tuple[bool, bool, str]:
    """'Voettekst "Intern"' / 'Kop- en voettekst "X"' -> (kop, voet, tekst)."""
    t = str(tekst or '').strip()
    if not t:
        return False, False, ''
    m = re.search(r'["“”\']([^"“”\']+)["“”\']', t)
    tekst_ = m.group(1) if m else t
    laag = t.lower()
    kop = bool(re.search(r'\bkop', laag))
    voet = 'voet' in laag or not kop
    return kop, voet, tekst_[:100]


def soort(x: dict) -> dict:
    """Wat een label doet (v2.161.9, Microsoft-standaard). 'Delen met externen' uit het plan telt mee:
    'niet' = alleen de eigen organisatie, 'alleen met aanmelden' = versleuteld, collega's bewerken en externen lezen na aanmelden
    (zo stond het al in het plan, maar zonder versleuteling deed het niets). Intern: Teams en sites zonder gasten."""
    ext = str(x.get('external') or '').strip().lower()
    intern = bool(x.get('internalOnly')) or ext in ('niet', 'niet toegestaan', 'nee')
    lezen = not intern and 'aanmeld' in ext
    gasten = x.get('guests')
    if gasten is None:
        gasten = not intern and str(x.get('name') or '').strip().lower() != 'intern'
    return {'versleuteld': bool(x.get('encrypt')) or intern or lezen, 'intern': intern, 'externLezen': lezen, 'gasten': bool(gasten) and not intern}


def label_params(x: dict, domeinen: list[str], containers: bool) -> dict:
    """Parameters voor New-Label / Set-Label uit een label van het plan."""
    p: dict[str, Any] = {'DisplayName': x['name'], 'Tooltip': (x.get('when') or x['name'])[:1000],
                         'Comment': f"Labelplan Justdata. Voorbeelden: {x.get('examples') or '-'}"[:1000],
                         'ContentType': 'File, Email, Site, UnifiedGroup' if containers else 'File, Email'}
    kop, voet, tekst = _markering(x.get('marking') or '')
    # v2.161.11: nooit 'Enabled = False' meesturen: Microsoft wil dan toch een tekst ('The text can not be empty') en weigerde zo de hele markering
    if voet and tekst:
        p.update(ApplyContentMarkingFooterEnabled=True, ApplyContentMarkingFooterText=tekst, ApplyContentMarkingFooterFontSize=10, ApplyContentMarkingFooterFontColor='#000000', ApplyContentMarkingFooterAlignment='Center')
    if kop and tekst:
        p.update(ApplyContentMarkingHeaderEnabled=True, ApplyContentMarkingHeaderText=tekst, ApplyContentMarkingHeaderFontSize=10, ApplyContentMarkingHeaderFontColor='#be2828', ApplyContentMarkingHeaderAlignment='Center')
    k = soort(x)
    if k['versleuteld']:
        if domeinen:   # collega's (alle domeinen van de klant) mogen alles; externen alleen lezen na aanmelden, of helemaal niet
            wie = [f'{d}:{RECHTEN}' for d in domeinen] + ([] if k['intern'] else [f"AuthenticatedUsers:{EXTERN_LEZEN if k['externLezen'] else RECHTEN}"])
        else:
            wie = [f'AuthenticatedUsers:{RECHTEN}']
        p.update(EncryptionEnabled=True, EncryptionProtectionType='Template', EncryptionRightsDefinitions=';'.join(wie),
                 EncryptionContentExpiredOnDateInDaysOrNever='Never', EncryptionOfflineAccessDays=-1)
    else:
        p['EncryptionEnabled'] = False
    if containers:   # Teams, groepen en sites: privacy en gasten volgens het label
        p.update(SiteAndGroupProtectionEnabled=True, SiteAndGroupProtectionPrivacy='Private' if k['versleuteld'] or not k['gasten'] else 'Unspecified',
                 SiteAndGroupProtectionAllowAccessToGuestUsers=k['gasten'])
    return p


# v2.161.11: hashtabellen (AdvancedSettings, Settings) via REST. Een JSON-object en een lijst 'a=b' gaven 'cannot be converted to type
# PswsHashtable'. Volgorde van proberen; de vorm die werkt wordt onthouden.
HT_VORMEN = ('odata', 'tekst', 'json', 'lijst')
_HT = {'vorm': ''}


def _ht(d: dict, vorm: str):
    if vorm == 'odata':
        return {'@odata.type': '#Exchange.GenericHashTable', **d}
    if vorm == 'tekst':
        return '@{' + '; '.join(f'{k}="{v}"' for k, v in d.items()) + '}'
    if vorm == 'lijst':
        return [f'{k}={v}' for k, v in d.items()]
    return d


def zet_ht(cp: 'Compliance', cmdlet: str, ident: str, param: str, d: dict) -> None:
    """Set-Label / Set-LabelPolicy met een hashtabel; probeert de schrijfwijzen tot Microsoft er een accepteert."""
    vormen = ([_HT['vorm']] if _HT['vorm'] else []) + [v for v in HT_VORMEN if v != _HT['vorm']]
    laatste = None
    for vorm in vormen:
        try:
            cp.run(cmdlet, Identity=ident, **{param: _ht(d, vorm)})
        except ApiFout as e:
            laatste = e
            if re.search(r'PswsHashtable|argument transformation|Cannot convert', str(e), re.I):
                continue
            raise
        if _HT['vorm'] != vorm:
            log.info('Security & Compliance: hashtabel werkt als %s', vorm)
            _HT['vorm'] = vorm
        return
    raise laatste or ApiFout('Hashtabel niet geaccepteerd.')


def stappen(pl: dict, bestaand: list[str]) -> list[dict]:
    """Wat de app gaat doen, in gewone taal (voor de controle vooraf)."""
    best = {b.lower() for b in bestaand}
    s = pl.get('settings') or {}
    uit = []
    for x in pl.get('labels') or []:
        k = soort(x)
        bits = [x.get('marking') or '', 'versleuteld' if k['versleuteld'] else '',
                'alleen binnen de organisatie' if k['intern'] else 'externen alleen lezen na aanmelden' if k['externLezen'] else '',
                'Teams en sites zonder gasten' if not k['gasten'] and not k['intern'] else '']
        uit.append({'key': 'label:' + x['name'], 'title': f"Label '{x['name']}' {'bijwerken' if x['name'].lower() in best else 'aanmaken'}",
                    'text': ', '.join(b for b in bits if b) or 'alleen het label (geen markering of versleuteling)', 'color': x.get('color')})
    inst = [f"standaardlabel documenten: {s.get('defaultDoc') or 'geen'}", f"standaardlabel e-mail: {s.get('defaultMail') or 'geen'}",
            'labelen verplicht' if s.get('mandatory') else 'labelen niet verplicht', 'reden vragen bij een lager label' if s.get('justify') else '']
    uit.append({'key': 'beleid', 'title': f"Labelbeleid '{BELEID}' voor alle medewerkers", 'text': '; '.join(i for i in inst if i)})
    if s.get('auto'):
        uit.append({'key': 'auto', 'title': 'Automatisch labelen', 'text': 'Kan de app niet aanzetten (vraagt E5 of Purview); in Purview instellen.', 'manual': True})
    return uit


# ---------------------------------------------------------------- uitlezen
# v2.151.1: het scherm bleef eindeloos laden (Justdata-tenant): Security & Compliance gaf geen antwoord en elke poging mocht
# 180 s duren (met herhalingen minutenlang), en lab.stand en lab.plan vroegen het tegelijk twee keer. Nu: korte tijdslimieten,
# een totale grens (`MAX_SEC`), daarna direct de terugval op Graph met een duidelijke melding; één ophaalactie per klant
# tegelijk en het antwoord 60 s hergebruikt (`_KLAAR`).
MAX_SEC = 45
_LEES = (8, 35)
_BEZIG: dict[str, Future] = {}
_KLAAR: dict[str, tuple[float, tuple]] = {}
_SLOT = threading.Lock()


def _ipps_lezen(c: Ctx) -> tuple[list[dict], list[dict]]:
    cp = _ipps(c)
    labels = cp.run('Get-Label', _timeout=_LEES)
    try:
        beleid = cp.run('Get-LabelPolicy', _timeout=_LEES)
    except Exception as e:  # noqa: BLE001
        log.info('Get-LabelPolicy: %s', e)
        beleid = []
    return labels, beleid


def _labels(c: Ctx, vers: bool = False) -> tuple[list[dict], list[dict], str]:
    """(labels, beleid, bron). Eerst Security & Compliance, anders Graph beta (alleen-lezen)."""
    tid = c.t.id
    with _SLOT:
        k = _KLAAR.get(tid)
        if k and not vers and time.time() - k[0] < 60:
            return k[1]
        fut = _BEZIG.get(tid)
        eigen = fut is None
        if eigen:
            fut = _BEZIG[tid] = Future()
    if not eigen:
        return fut.result(timeout=MAX_SEC + 40)
    try:
        uit = _labels_ophalen(c)
        with _SLOT:
            _KLAAR[tid] = (time.time(), uit)
        fut.set_result(uit)
        return uit
    except BaseException as e:
        fut.set_exception(e)
        raise
    finally:
        with _SLOT:
            _BEZIG.pop(tid, None)


def _labels_ophalen(c: Ctx) -> tuple[list[dict], list[dict], str]:
    t0 = time.time()
    res: Future = Future()

    def werk():
        try:
            try:
                res.set_result(_ipps_lezen(c))
            except ApiFout as e:
                if e.status not in (404, 500, 502, 504):
                    raise
                log.info('Security & Compliance (Get-Label) bij %s: HTTP %s, nog een keer', c.t.id, e.status)   # de eerste keer na het openen hapert dit soms
                time.sleep(3)
                res.set_result(_ipps_lezen(c))
        except BaseException as e:  # noqa: BLE001
            res.set_exception(e)
    threading.Thread(target=werk, daemon=True, name='labels-ipps').start()
    try:
        labels, beleid = res.result(timeout=MAX_SEC)
        log.info('Gevoeligheidslabels bij %s: Security & Compliance in %.1f s (%d labels)', c.t.id, time.time() - t0, len(labels))
        return labels, beleid, 'ipps'
    except TimeoutError:
        fout = f'Security & Compliance PowerShell gaf binnen {MAX_SEC} seconden geen antwoord'
        log.info('Security & Compliance (Get-Label) bij %s: geen antwoord binnen %d s', c.t.id, MAX_SEC)
    except Exception as e:  # noqa: BLE001
        log.info('Security & Compliance (Get-Label) bij %s na %.1f s: %s', c.t.id, time.time() - t0, e)
        fout = str(e) or type(e).__name__
    try:
        from .h_readiness import BETA
        v = c.g.get(BETA + '/security/informationProtection/sensitivityLabels').get('value', [])
        return [{'DisplayName': x.get('name') or x.get('displayName'), 'Guid': x.get('id'), 'Tooltip': x.get('description') or x.get('toolTip') or '',
                 'AdvancedSettings': {'color': x.get('color') or ''}, 'Disabled': not x.get('isActive', True)} for x in v], [], 'graph:' + fout[:200]
    except Exception as e:  # noqa: BLE001
        log.info('Gevoeligheidslabels via Graph (terugval) bij %s: %s', c.t.id, e)
        raise ApiFout(f'De gevoeligheidslabels van deze klant zijn niet te lezen. Security & Compliance: {fout[:200]}. '
                      f'Graph (alleen lezen): {str(e)[:200]}') from e


def _kleur(x: dict) -> str:
    a = x.get('AdvancedSettings') or x.get('Settings') or {}
    if isinstance(a, dict):
        return str(a.get('color') or a.get('Color') or '')
    m = re.search(r'color\s*[,=]\s*\]?\s*(#[0-9a-fA-F]{6})', str(a))
    return m.group(1) if m else ''


_WEG: dict[str, dict[str, float]] = {}   # tenant -> {sleutel: tijd}: door de app verwijderd, Microsoft toont het nog even
WEG_SEC = 48 * 3600


def _onthoud_weg(tid: str, sleutels) -> None:
    with _SLOT:
        d = _WEG.setdefault(tid, {})
        nu = time.time()
        for k in sleutels:
            if k:
                d[str(k).lower()] = nu
        for k in [k for k, t in d.items() if nu - t > WEG_SEC]:
            d.pop(k, None)


def _niet_meer_weg(tid: str, naam: str) -> None:
    with _SLOT:
        (_WEG.get(tid) or {}).pop(str(naam).lower(), None)


def wordt_verwijderd(tid: str, x: dict) -> bool:
    """v2.161.12: na Remove-Label/Remove-LabelPolicy geeft Microsoft het label of beleid nog een tijd terug (status 'PendingDeletion'),
    waardoor het in de app 'terugkwam'. Herkend aan de status of aan wat de app zelf net verwijderde."""
    if any('pendingdeletion' in str(x.get(k) or '').replace(' ', '').lower() or 'deletionpending' in str(x.get(k) or '').replace(' ', '').lower()
           for k in ('Mode', 'Status', 'State', 'DistributionStatus', 'LabelStatus')):
        return True
    d = _WEG.get(tid) or {}
    return bool(d) and any(k in d for k in _sleutels(x))


@api('lab.stand')
def lab_stand(c: Ctx, b: dict) -> dict:
    labels, beleid, bron = _labels(c, vers=bool(b.get('fresh')))
    ipps = bron == 'ipps'
    weg = [_naam(x) for x in labels if _naam(x) and wordt_verwijderd(c.t.id, x)]
    labels = [x for x in labels if not wordt_verwijderd(c.t.id, x)]
    weg += [f"labelbeleid '{_naam(x)}'" for x in beleid if _naam(x) and wordt_verwijderd(c.t.id, x)]
    beleid = [x for x in beleid if not wordt_verwijderd(c.t.id, x)]

    def prio(x):
        v = str(x.get('Priority') if x.get('Priority') is not None else '')
        return int(v) if v.lstrip('-').isdigit() else 999
    lijst = []
    for x in sorted((y for y in labels if _naam(y)), key=prio):
        e = label_bewerkbaar(x) if ipps else None
        if ipps:
            _log_acties(c.t.id, x)
        lijst.append({'name': _naam(x), 'id': str(x.get('Guid') or x.get('ImmutableId') or ''), 'color': (e or {}).get('color') or _kleur(x),
                      'tooltip': str(x.get('Tooltip') or '')[:400], 'encrypt': bool((e or {}).get('encrypt') or x.get('EncryptionEnabled')),
                      'disabled': bool(x.get('Disabled')), 'edit': e, 'parent': str(x.get('ParentId') or '')})
    bel = [beleid_bewerkbaar(x, labels) for x in beleid if _naam(x)]
    return {'labels': lijst, 'policies': bel, 'source': 'ipps' if ipps else 'graph', 'editable': ipps, 'removing': weg,
            'reason': '' if bron == 'ipps' else ('Security & Compliance PowerShell is nu niet bereikbaar; alleen lezen via Graph. Toepassen lukt dan waarschijnlijk ook niet. '
                                                 'Controleer of de GDAP-relatie de rol Compliance Administrator bevat. Melding: ' + bron[6:])}


def _plan(c: Ctx, b: dict) -> tuple[dict, int | None, str]:
    from .h_labelplan import INSTELLINGEN, VOORSTEL, normaal, schoon_labels
    if isinstance(b.get('plan'), dict):   # v2.161.11: zelf aangepast in Gevoeligheidslabels (of het plan dat nu bij de klant staat)
        eigen = b['plan']
        labels = [normaal(x) for x in schoon_labels(eigen.get('labels'))]
        namen = {x['name'].lower(): x['name'] for x in labels}
        s0 = eigen.get('settings') or {}
        inst = {k: bool(s0.get(k, v)) if isinstance(v, bool) else v for k, v in INSTELLINGEN.items()}
        for k in ('defaultDoc', 'defaultMail'):   # alleen een label uit dit plan, anders geen
            inst[k] = namen.get(str(s0.get(k) or '').strip().lower(), '')
        return {'labels': labels, 'settings': inst, 'profile': str(eigen.get('profile') or 'eigen')[:20]}, None, ''
    if b.get('projectId'):
        from .h_projectwerk import lees
        pid = int(b['projectId'])
        pl = lees(pid).get('labels')
        if not pl:
            raise ApiFout('Dit project heeft nog geen labelplan.')
        if pl.get('status') not in ('akkoord', 'geinstrueerd'):
            raise ApiFout('De klant heeft het labelplan nog niet goedgekeurd. Stuur het eerst naar de klant en zet het op "Klant is akkoord".')
        return {**pl, 'labels': [normaal(x) for x in pl.get('labels') or []]}, pid, str(b.get('projectName') or '')
    prof = 'zorg' if b.get('profile') == 'zorg' else 'algemeen'
    return {'labels': [normaal(x) for x in VOORSTEL[prof]], 'settings': dict(INSTELLINGEN), 'profile': prof}, None, ''


@api('lab.plan')
def lab_plan(c: Ctx, b: dict) -> dict:
    pl, pid, _ = _plan(c, b)
    try:
        labs, pols, _b = _labels(c)
        labs = [x for x in labs if _naam(x) and not wordt_verwijderd(c.t.id, x)]
        pols = [x for x in pols if not wordt_verwijderd(c.t.id, x)]
    except ApiFout:
        labs, pols = [], []
    bestaand = [_naam(x) for x in labs]
    overig = overige_labels(labs, pols, pl)
    from .h_labeluitleg import van
    nu = van(c.t.id)   # het plan dat de app eerder bij deze klant heeft toegepast (startpunt om aan te passen)
    if nu:
        from .h_labelplan import normaal
        nu = {**nu, 'labels': [normaal(x) for x in nu.get('labels') or []]}
    return {'plan': pl, 'projectId': pid, 'steps': stappen(pl, bestaand), 'existing': bestaand, 'current': nu, 'others': overig}


def overige_labels(labs: list[dict], pols: list[dict], pl: dict) -> list[dict]:
    """v2.161.12: labels die de klant al heeft maar die niet in het labelplan staan. Bij toepassen kies je per label:
    'beleid' (blijft bestaan en in het labelbeleid), 'los' (blijft bestaan, uit elk labelbeleid) of 'weg' (verwijderen)."""
    plan = {str(x.get('name') or '').lower() for x in pl.get('labels') or []}
    uit = []
    for x in labs:
        if _naam(x).lower() in plan or str(x.get('Name') or '').lower() in plan:
            continue
        sl = _sleutels(x)
        in_ = [_naam(p) for p in pols if any(str(y).lower() in sl for y in p.get('Labels') or p.get('ScopedLabels') or [])]
        uit.append({'id': str(x.get('Guid') or x.get('ImmutableId') or x.get('Name') or ''), 'name': _naam(x), 'color': _kleur(x),
                    'policies': in_, 'parent': str(x.get('ParentId') or ''), 'default': 'beleid' if in_ else 'los'})
    return uit


def _domeinen(c: Ctx) -> list[str]:
    """Domeinen van de klant (= 'de eigen organisatie' bij versleuteling). v2.161.11: zijn ze bij het openen niet binnengekomen,
    dan via Graph; anders versleutelde 'alleen eigen organisatie' voor iedereen met een account."""
    try:
        doms = [d['id'] for d in c.t.domeinen if not str(d['id']).endswith('.mail.onmicrosoft.com')][:20]
    except Exception:  # noqa: BLE001
        doms = []
    if not doms:
        try:
            v = c.g.get('/domains').get('value', [])
            doms = [d['id'] for d in v if d.get('isVerified') and not str(d.get('id')).endswith('.mail.onmicrosoft.com')][:20]
        except Exception as e:  # noqa: BLE001
            log.info('Domeinen voor labels bij %s: %s', getattr(c.t, 'id', ''), e)
    return doms


GROEPEN = [   # (naam, sleutels uit label_params) - na een minimaal label los bijgewerkt, zodat één onderdeel de rest niet tegenhoudt
    ('markering', ('ApplyContentMarkingFooterEnabled', 'ApplyContentMarkingHeaderEnabled', 'ApplyContentMarkingFooterText', 'ApplyContentMarkingFooterFontSize',
                   'ApplyContentMarkingFooterFontColor', 'ApplyContentMarkingFooterAlignment', 'ApplyContentMarkingHeaderText', 'ApplyContentMarkingHeaderFontSize',
                   'ApplyContentMarkingHeaderFontColor', 'ApplyContentMarkingHeaderAlignment')),
    ('versleuteling', ('EncryptionEnabled', 'EncryptionProtectionType', 'EncryptionRightsDefinitions', 'EncryptionContentExpiredOnDateInDaysOrNever', 'EncryptionOfflineAccessDays')),
    ('Teams en sites', ('ContentType', 'SiteAndGroupProtectionEnabled', 'SiteAndGroupProtectionPrivacy', 'SiteAndGroupProtectionAllowAccessToGuestUsers')),
    ('omschrijving', ('Comment',)),
]
MINIMAAL = ('DisplayName', 'Tooltip')


def _ik_anker(c: Ctx | None) -> str:
    try:
        u = str((c.staat.auth.account or {}).get('username') or '') if c else ''
    except Exception:  # noqa: BLE001
        u = ''
    return f'UPN:{u}' if '@' in u else ''


def _met_anker(cp: Compliance, anker: str, fn):
    oud = cp.anker
    cp.anker = anker
    try:
        return fn()
    finally:
        cp.anker = oud


def label_maken(cp: Compliance, x: dict, dom: list[str], containers: bool, oud: dict | None, c: Ctx | None = None) -> dict:
    """Eén label aanmaken of bijwerken (v2.154, v2.161.11). Eerst alles in één keer, lukt dat niet dan een minimaal label (naam,
    weergavenaam, uitleg) en daarna per onderdeel Set-Label. Lukt zelfs het minimale label niet, dan nog een keer met het eigen account
    als anker. Daarna de kleur (hashtabel, `zet_ht`) en `nalopen` (wat staat er echt). Geeft {ok, guid, text, partial}."""
    k0 = soort(x)
    if k0['versleuteld'] and (k0['intern'] or k0['externLezen']) and not dom:
        return {'ok': False, 'guid': '', 'text': "niet opgeslagen: de domeinen van de klant zijn niet te lezen, en zonder domeinen weet Microsoft niet "
                                                  "wie 'de eigen organisatie' is. Klik op Vernieuwen en probeer het opnieuw."}
    p = label_params(x, dom, containers)
    naam = x['name'][:64]
    kleur = x.get('color') or '#00aeef'

    def nieuw(params):
        return cp.run('New-Label', Name=naam, **params)

    def zet(params):
        return cp.run('Set-Label', Identity=str((oud or {}).get('Guid') or (oud or {}).get('Name') or naam), **params)

    def guid(r):
        return str((r[0] if r else {}).get('Guid') or (r[0] if r else {}).get('ImmutableId') or (oud or {}).get('Guid') or '')

    weg = []   # v2.161.11: markering die er nu staat maar niet meer hoort
    if oud and 'LabelActions' in oud:
        oe = label_bewerkbaar(oud)
        for pre, soorten in (('ApplyContentMarkingFooter', ('voet', 'beide')), ('ApplyContentMarkingHeader', ('kop', 'beide'))):
            if oe['markingKind'] in soorten and not p.get(f'{pre}Enabled'):
                weg.append((pre, oe['markingText']))

    def afronden(g_: str, tekst: str, mis_: list[str]) -> dict:
        ident = g_ or naam
        for pre, oude in weg:
            f = _markering_uit(cp, ident, pre, oude)
            if f:
                mis_.append(f"markering uitzetten ({'voettekst' if 'Footer' in pre else 'koptekst'}): {f}")
        try:
            zet_ht(cp, 'Set-Label', ident, 'AdvancedSettings', {'color': kleur})
        except ApiFout as e5:
            mis_.append(f'kleur: {str(e5)[:150]}')
        return nalopen(cp, x, p, ident, {'ok': True, 'guid': g_, 'text': tekst}, mis_)
    try:
        r = zet(p) if oud else nieuw(p)
        return afronden(guid(r), 'bijgewerkt' if oud else 'aangemaakt', [])
    except ApiFout as e:
        eerste = str(e)
    log.info("Label '%s' in één keer lukte niet (%s); nu minimaal en per onderdeel", naam, eerste[:200])
    basis = {k: p[k] for k in MINIMAAL if k in p}
    g = ''
    if not oud:
        try:
            g = guid(nieuw(basis))
        except ApiFout as e2:
            anker = _ik_anker(c)
            if not anker:
                return {'ok': False, 'guid': '', 'text': f'{eerste[:250]} (ook een label met alleen de naam lukte niet: {str(e2)[:200]})'}
            try:
                g = guid(_met_anker(cp, anker, lambda: nieuw(basis)))
                cp.anker = anker   # dit anker werkt voor schrijven: daarmee verder
                log.info('Security & Compliance: schrijven lukt met het eigen account als anker')
            except ApiFout as e3:
                return {'ok': False, 'guid': '', 'text': f'{eerste[:250]} (ook een label met alleen de naam lukte niet: {str(e3)[:200]})'}
        oud = {'Guid': g, 'Name': naam}
    goed, mis = [], []
    for titel, sleutels in GROEPEN:
        deel = {k: p[k] for k in sleutels if k in p}
        if not deel or (titel == 'versleuteling' and deel == {'EncryptionEnabled': False} and not g):
            continue
        try:
            zet(deel)
            goed.append(titel)
        except ApiFout as e4:
            if titel == 'Teams en sites' and 'AllowAccessToGuestUsers' in str(e4):   # oudere naam/zonder gastenregel
                try:
                    zet({k: v for k, v in deel.items() if k != 'SiteAndGroupProtectionAllowAccessToGuestUsers'})
                    goed.append(titel + ' (zonder gastenregel)')
                    continue
                except ApiFout:
                    pass
            mis.append(f"{titel}: {str(e4)[:300 if titel == 'versleuteling' else 150]}")
    tekst = ('aangemaakt' if g else 'bijgewerkt') + (f" ({', '.join(goed)} gezet)" if goed else '')
    return afronden(g or str(oud.get('Guid') or ''), tekst, mis)


def _acties(lab: dict) -> list[dict] | None:
    """LabelActions van Get-Label (lijst JSON-teksten) als dicts; None = het veld ontbreekt (dan niet te controleren)."""
    if 'LabelActions' not in lab:
        return None
    uit = []
    for a in lab.get('LabelActions') or []:
        try:
            a = json.loads(a) if isinstance(a, str) else a
        except ValueError:
            continue
        if isinstance(a, dict):
            a = {str(k).lower(): v for k, v in a.items()}
            # v2.161.12: een onderdeel dat uit staat laat Microsoft als actie met 'disabled = true' staan (bij een klant las de app
            # 'Openbaar' daardoor als versleuteld). 'removeprotection' = versleuteling eraf halen, ook niet versleuteld.
            if _instelling(a, 'disabled').strip().lower() == 'true' or _instelling(a, 'protectiontype').strip().lower() == 'removeprotection':
                continue
            uit.append(a)
    return uit


_GELOGD: set = set()


def _log_acties(tid: str, x: dict) -> None:
    """Eens per label en stand: de LabelActions zoals Microsoft ze geeft (om de uitleg in de app te kunnen controleren)."""
    ruw = json.dumps(x.get('LabelActions'), ensure_ascii=False)[:1500]
    k = (tid, _naam(x), hash(ruw))
    if k not in _GELOGD:
        _GELOGD.add(k)
        log.info("Label '%s': Mode=%s ContentType=%s LabelActions=%s", _naam(x), x.get('Mode'), x.get('ContentType'), ruw)


def stand_label(cp: Compliance, ident: str) -> dict | None:
    """Wat Microsoft echt bij het label heeft staan: voettekst, koptekst, versleuteling, Teams en sites (None = niet te lezen)."""
    try:
        r = cp.run('Get-Label', Identity=ident, _timeout=_LEES)
    except ApiFout as e:
        log.info('Label %s nalezen lukte niet: %s', ident, str(e)[:200])
        return None
    lab = next((x for x in r if ident in (str(x.get('Guid') or ''), str(x.get('ImmutableId') or ''), _naam(x), str(x.get('Name') or ''))), r[0] if len(r) == 1 else None)
    if not lab:
        return None
    return stand_van(lab)


def stand_van(lab: dict) -> dict | None:
    """Zelfde, uit een al opgehaald label van Get-Label."""
    acties = _acties(lab)
    if acties is None:
        log.info('Label nalezen: geen LabelActions; velden %s', sorted(lab.keys())[:60])
        return None
    sub = {str(a.get('subtype') or '').lower() for a in acties if str(a.get('type') or '').lower() == 'applycontentmarking'}
    return {'voet': 'footer' in sub, 'kop': 'header' in sub,
            'versleuteld': any(str(a.get('type') or '').lower() == 'encrypt' for a in acties) or bool(lab.get('EncryptionEnabled')),
            'sites': 'site' in str(lab.get('ContentType') or '').lower()}


_ONDERDEEL = {'versleuteling': 'versleuteld', 'voettekst': 'voet', 'koptekst': 'kop', 'Teams en sites': 'sites'}


def nog_mis(lab: dict, mis: list[str]) -> list[str]:
    """Van wat Microsoft bij het toepassen niet overnam: wat ontbreekt nu nog echt? (Is het intussen hersteld, dan telt het niet meer.)"""
    st = stand_van(lab) if mis else None
    return [m for m in mis if st is not None and m.split(':')[0] in _ONDERDEEL and not st[_ONDERDEEL[m.split(':')[0]]]]


def nalopen(cp: Compliance, x: dict, p: dict, ident: str, uit: dict, vooraf: list[str] | None = None) -> dict:
    """v2.161.9: Microsoft nam bij een klant de voettekst van 'Intern' niet over terwijl het label wel 'gelukt' was. Nu wordt elk label
    na het opslaan nagelezen; ontbreekt de markering of versleuteling, dan nog een keer los (eerst eenvoudig, dan volledig) en
    staat in de uitkomst wat er niet is overgenomen."""
    vooraf = list(vooraf or [])
    st = stand_label(cp, ident)
    if st is None:
        if vooraf:
            return {**uit, 'partial': True, 'mis': vooraf, 'text': uit['text'] + '; niet gelukt: ' + '; '.join(vooraf)}
        return uit
    # markering en versleuteling worden hieronder nagelezen: een eerdere fout daarover telt alleen als het echt ontbreekt
    mis = [m for m in vooraf if not m.startswith(('markering:', 'versleuteling:'))]
    hersteld = []
    wil = {'voet': bool(p.get('ApplyContentMarkingFooterEnabled')), 'kop': bool(p.get('ApplyContentMarkingHeaderEnabled'))}
    for deel, naam_nl in (('voet', 'voettekst'), ('kop', 'koptekst')):
        if not wil[deel] or st[deel]:
            continue
        pre = 'ApplyContentMarkingFooter' if deel == 'voet' else 'ApplyContentMarkingHeader'
        fout = ''
        for vorm in ({f'{pre}Enabled': True, f'{pre}Text': p[f'{pre}Text']}, {k: v for k, v in p.items() if k.startswith(pre)}):
            try:
                cp.run('Set-Label', Identity=ident, **vorm)
            except ApiFout as e:
                fout = str(e)[:150]
                continue
            st2 = stand_label(cp, ident)
            if st2 and st2[deel]:
                fout = ''
                hersteld.append(naam_nl)
                break
            fout = fout or 'Microsoft nam het niet over'
        if fout:
            mis.append(f'{naam_nl}: {fout}')
    if p.get('EncryptionEnabled') and not st['versleuteld']:
        try:
            cp.run('Set-Label', Identity=ident, **{k: v for k, v in p.items() if k.startswith('Encryption')})
            st3 = stand_label(cp, ident)
            if st3 and not st3['versleuteld']:
                mis.append('versleuteling: Microsoft nam het niet over')
        except ApiFout as e:
            mis.append(f'versleuteling: {str(e)[:300]}')   # heel: hierin staat wat je moet doen (bijv. Rights Management aanzetten)
    if p.get('SiteAndGroupProtectionEnabled') and not st['sites'] and not any(m.startswith('Teams en sites') for m in mis):
        mis.append('Teams en sites: niet overgenomen (staan labels voor Teams, groepen en sites aan in de tenant? Entra-instelling EnableMIPLabels)')
    if mis:
        log.info("Label '%s' nagelezen, niet overgenomen: %s", x.get('name'), '; '.join(mis))
        uit = {**uit, 'partial': True, 'mis': mis, 'text': uit['text'] + (f" ({', '.join(hersteld)} opnieuw gezet)" if hersteld else '') + '; niet gelukt: ' + '; '.join(mis)}
    else:
        uit = {**uit, 'text': uit['text'] + (f" (nagelezen: klopt; {', '.join(hersteld)} opnieuw gezet)" if hersteld else ' (nagelezen: klopt)')}
    return uit


def beleid_maken(cp: Compliance, namen: list[str], inst: dict, adv: dict, tid: str = '') -> dict:
    """Labelbeleid aanmaken/bijwerken (v2.154, v2.161.11): alleen labels toevoegen die er nog niet in staan (anders 'already published'),
    daarna de instellingen los als hashtabel (`zet_ht`)."""
    bestaat, huidig = True, ''
    try:
        r = cp.run('Get-LabelPolicy', Identity=BELEID, _timeout=_LEES)
        b0 = r[0] if r else {}
        huidig = ' '.join(str(y) for y in (b0.get('Labels') or b0.get('ScopedLabels') or [])).lower()
    except ApiFout as e:
        if not re.search(r'not found|niet gevonden|couldn.t be found|ManagementObjectNotFound|doesn.t exist', str(e), re.I):
            log.info('Get-LabelPolicy %s: %s', BELEID, e)
        bestaat = False
    wat = 'bijgewerkt' if bestaat else 'aangemaakt'
    klaar = f"{wat} voor alle medewerkers; Microsoft zet het binnen 24 uur bij iedereen klaar."
    try:
        if not bestaat:
            cp.run('New-LabelPolicy', Name=BELEID, Labels=namen, ExchangeLocation='All', Comment='Labelplan Justdata')
            _niet_meer_weg(tid, BELEID)
        else:
            nieuw = [n for n in namen if n.lower() not in huidig]
            if nieuw:
                cp.run('Set-LabelPolicy', Identity=BELEID, AddLabels=nieuw)
    except ApiFout as e2:
        if not re.search(r'already published', str(e2), re.I):
            return {'ok': False, 'text': str(e2)[:300]}
    mis = []
    for titel, param, d in (('instellingen (standaardlabel, verplicht, reden)', 'Settings', inst), ('standaardlabel e-mail', 'AdvancedSettings', adv)):
        try:
            zet_ht(cp, 'Set-LabelPolicy', BELEID, param, d)
        except ApiFout as e3:
            mis.append(f'{titel}: {str(e3)[:150]}')
    return {'ok': True, 'partial': bool(mis), 'text': klaar + (f" Niet gelukt: {'; '.join(mis)}. Zet dat in Microsoft Purview bij het labelbeleid." if mis else '')}


@api('lab.toepassen')
def lab_toepassen(c: Ctx, b: dict) -> dict:
    pl, pid, pnaam = _plan(c, b)
    cp = _ipps(c)
    s = pl.get('settings') or {}
    containers = bool(s.get('containers'))
    try:
        alle_ = [x for x in cp.run('Get-Label', _timeout=_LEES) if not wordt_verwijderd(c.t.id, x)]
        # v2.161.12: ook op de interne naam (Name); na hernoemen in de app blijft die gelijk (anders 'Label X already exists')
        bestaand = {**{str(x.get('Name') or '').lower(): x for x in alle_ if x.get('Name')}, **{_naam(x).lower(): x for x in alle_}}
    except Exception as e:  # noqa: BLE001   (ook tijdslimiet/verbinding: nooit eindeloos laden)
        raise ApiFout(f'Security & Compliance PowerShell van deze klant is niet bereikbaar: {e}. Controleer of de GDAP-relatie de rol Compliance Administrator '
                      'bevat; anders de labels in Microsoft Purview aanmaken volgens het labelplan.') from e
    dom = _domeinen(c)
    uit, guids, mis = [], {}, {}
    for x in pl.get('labels') or []:
        r_ = label_maken(cp, x, dom, containers, bestaand.get(x['name'].lower()), c)
        guids[x['name'].lower()] = r_['guid']
        if r_.get('mis') and r_['guid']:
            mis[str(r_['guid']).lower()] = r_['mis']
        uit.append({'title': f"Label '{x['name']}'", 'ok': r_['ok'], 'text': r_['text'], 'partial': bool(r_.get('partial'))})
    namen = [x['name'] for x in pl.get('labels') or [] if guids.get(x['name'].lower()) is not None and any(u['ok'] and u['title'] == f"Label '{x['name']}'" for u in uit)]
    keuze = {str(k).lower(): str(v) for k, v in (b.get('others') or {}).items()} if isinstance(b.get('others'), dict) else {}
    if keuze and namen:
        plan_n = {str(x['name']).lower() for x in pl.get('labels') or []}
        overig = sorted((x for x in alle_ if _naam(x).lower() not in plan_n and str(x.get('Name') or '').lower() not in plan_n),
                        key=lambda x: 0 if x.get('ParentId') else 1)   # sublabels eerst (een hoofdlabel met sublabels kan niet weg)
        for x in overig:
            k = next((keuze[s_] for s_ in _sleutels(x) if s_ in keuze), '')
            if k == 'beleid':
                namen.append(str(x.get('Name') or _naam(x)))
            elif k in ('los', 'weg'):
                try:
                    tekst, _later = label_weghalen(c, cp, x, k == 'weg')
                    uit.append({'title': f"Bestaand label '{_naam(x)}'", 'ok': True, 'text': tekst})
                except ApiFout as e:
                    uit.append({'title': f"Bestaand label '{_naam(x)}'", 'ok': False, 'text': str(e)[:300]})
    if namen:
        inst = {'requiredowngradejustification': 'true' if s.get('justify') else 'false', 'mandatory': 'true' if s.get('mandatory') else 'false'}
        if s.get('defaultDoc') and guids.get(str(s['defaultDoc']).lower()):
            inst['defaultlabelid'] = guids[str(s['defaultDoc']).lower()]
        adv = {'OutlookDefaultLabel': guids.get(str(s.get('defaultMail') or '').lower()) or 'None'}
        r_ = beleid_maken(cp, namen, inst, adv, c.t.id)
        uit.append({'title': f"Labelbeleid '{BELEID}'", 'ok': r_['ok'], 'text': r_['text'], 'partial': bool(r_.get('partial'))})
    if s.get('auto'):
        uit.append({'title': 'Automatisch labelen', 'ok': False, 'manual': True, 'text': 'Niet door de app: vraagt E5 of Purview. Stel het in Microsoft Purview in.'})
    with _SLOT:
        _KLAAR.pop(c.t.id, None)   # daarna de echte stand tonen
    if any(u['ok'] for u in uit):   # v2.154: voor de uitleg en handleiding aan de medewerkers; v2.161.12: zoals het echt in Microsoft 365 staat
        from .h_labeluitleg import bewaar
        bewaar(c.t.id, pl, mis)   # direct (voorbeelden en uitrol), daarna gelijkgezet met Microsoft 365
        sync_uitleg(c, wacht=True)
    goed = sum(1 for u in uit if u['ok'] and not u.get('partial'))
    c.L(f"Gevoeligheidslabels toegepast{f' (project {pnaam or pid})' if pid else ''}: " + '; '.join(
        f"{u['title']} {'NIET gelukt' if not u['ok'] else 'deels gelukt' if u.get('partial') else 'ok'}" for u in uit))
    if pid:
        _na_project(c, pid, uit)
    return {'results': uit, 'ok': goed, 'partial': sum(1 for u in uit if u['ok'] and u.get('partial')), 'failed': sum(1 for u in uit if not u['ok'] and not u.get('manual')),
            'plan': {k: pl.get(k) for k in ('labels', 'settings', 'rollout') if pl.get(k) is not None}}


def _na_project(c: Ctx, pid: int, uit: list[dict]) -> None:
    """Plan krijgt 'applied' (kompas), projecttaak voor de labels afgerond + notitie (alleen als alles gelukt is)."""
    from .h_projectklant import _ik
    from .h_projectwerk import _bewaar, _lock, lees
    alles = all((u['ok'] and not u.get('partial')) or u.get('manual') for u in uit)   # deels gelukt (bijv. zonder versleuteling) is niet klaar
    try:
        door = (_ik(c) or {}).get('name') or ''
    except Exception:  # noqa: BLE001
        door = ''
    with _lock:
        st = lees(pid, True)
        if st.get('labels'):
            st['labels']['applied'] = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': door, 'ok': alles, 'tenant': str(getattr(c.t, 'id', '') or ''),
                                       'results': [{k: u.get(k) for k in ('title', 'ok', 'text', 'partial')} for u in uit]}
            _bewaar(pid, st)
    try:
        from . import h_autotask as A
        from .context import API
        d = API['pr.project'](c, {'id': pid})
        taak = next((t for t in d.get('tasks') or [] if re.search(TAAK_RE, str(t.get('title') or ''), re.I) and not t.get('done')), None)
        if taak:
            tekst = 'Gevoeligheidslabels in Microsoft 365 gezet door de app:\n' + '\n'.join(f"- {u['title']}: {'NIET gelukt: ' if not u['ok'] else 'DEELS gelukt: ' if u.get('partial') else ''}{u['text']}" for u in uit)
            try:
                A._notitie(A._at(), int(taak['id']), 'Gevoeligheidslabels in Microsoft 365', tekst[:3000], A._instellingen(), soort='taak')
            except ApiFout as e:
                log.info('Notitie bij labeltaak %s: %s', taak['id'], e)
            if alles:
                API['pr.taak'](c, {'projectId': pid, 'id': taak['id'], 'status': 5})
    except Exception as e:  # noqa: BLE001 - de labels staan er; taak bijwerken is bijzaak
        log.info('Labeltaak afronden (project %s): %s', pid, e)


# ---------------------------------------------------------------- v2.161.11: labels en labelbeleid zelf beheren (aanmaken, wijzigen, verwijderen)
def _inst(v) -> dict:
    """Settings/AdvancedSettings van Get-Label(Policy): dict, lijst '[k, v]' of tekst -> {sleutel (klein): waarde}."""
    if isinstance(v, dict):
        return {str(k).lower(): str(w) for k, w in v.items() if not str(k).startswith('@')}
    s = ' '.join(str(y) for y in v) if isinstance(v, list) else str(v or '')
    return {k.strip().strip('"').lower(): w.strip().strip('"') for k, w in re.findall(r'\[\s*([^,\[\]]+?)\s*,\s*([^\[\]]*?)\s*\]', s)}


def _instelling(a: dict | None, sleutel: str) -> str:
    for s in (a or {}).get('settings') or []:
        if isinstance(s, dict) and str(s.get('Key') or s.get('key') or '').lower() == sleutel:
            w = s.get('Value') if 'Value' in s else s.get('value')
            return '' if w is None else str(w)
    return ''


def _sleutels(x: dict) -> set[str]:
    return {str(v).lower() for v in (x.get('Guid'), x.get('ImmutableId'), x.get('Name'), x.get('DisplayName')) if v}


def label_bewerkbaar(x: dict) -> dict:
    """Get-Label -> de velden van het bewerkvenster (zelfde vorm als een label in het labelplan)."""
    acties = _acties(x) or []

    def actie(t, sub=None):
        return next((a for a in acties if str(a.get('type') or '').lower() == t and (sub is None or str(a.get('subtype') or '').lower() == sub)), None)
    voet, kop = actie('applycontentmarking', 'footer'), actie('applycontentmarking', 'header')
    if voet is None and kop is None and 'LabelActions' not in x:   # zonder LabelActions: losse velden (oudere uitvoer)
        voet = {'settings': [{'Key': 'text', 'Value': x.get('ApplyContentMarkingFooterText')}]} if x.get('ApplyContentMarkingFooterEnabled') else None
        kop = {'settings': [{'Key': 'text', 'Value': x.get('ApplyContentMarkingHeaderText')}]} if x.get('ApplyContentMarkingHeaderEnabled') else None
    tekst = _instelling(voet, 'text') or _instelling(kop, 'text')
    mk = 'beide' if voet and kop else 'kop' if kop else 'voet' if voet else 'geen'
    enc = actie('encrypt')
    versl = enc is not None or bool(x.get('EncryptionEnabled'))
    rechten = (json.dumps(enc) if enc else '') + ' ' + str(x.get('EncryptionRightsDefinitions') or '')
    ext = 'toegestaan'
    if versl:
        laag = rechten.lower().replace('\\', '')
        i = laag.find('authenticatedusers')
        if i < 0:
            ext = 'niet'
        else:
            stuk = re.split(r'identity|;', laag[i + 18:i + 400])[0]
            ext = 'toegestaan' if re.search(r'(^|[^a-z])(doc)?edit([^a-z]|$)', stuk) else 'alleen lezen na aanmelden'
    pg = actie('protectgroup')
    gasten = None
    if pg is not None:
        g = _instelling(pg, 'allowaccesstoguestusers').lower()
        gasten = None if g == '' else g != 'false'
    elif 'SiteAndGroupProtectionAllowAccessToGuestUsers' in x:
        gasten = bool(x.get('SiteAndGroupProtectionAllowAccessToGuestUsers'))
    containers = 'site' in str(x.get('ContentType') or '').lower() or pg is not None
    m = re.search(r'Voorbeelden:\s*(.*)$', str(x.get('Comment') or ''), re.S)
    vb = (m.group(1).strip() if m else '').strip()
    return {'name': _naam(x), 'color': _kleur(x) or _inst(x.get('Settings')).get('color') or '', 'when': str(x.get('Tooltip') or ''),
            'examples': '' if vb == '-' else vb[:400], 'markingKind': mk, 'markingText': tekst, 'encrypt': versl, 'external': ext, 'internalOnly': ext == 'niet',
            'guests': gasten, 'containers': containers}


def beleid_bewerkbaar(pol: dict, labels: list[dict]) -> dict:
    inst = {**_inst(pol.get('Settings')), **_inst(pol.get('AdvancedSettings'))}
    per = {k: x for x in labels for k in _sleutels(x)}
    gekozen = []
    for y in pol.get('Labels') or pol.get('ScopedLabels') or []:
        lab = per.get(str(y).lower())
        if lab and lab not in gekozen:
            gekozen.append(lab)
    def lid(guid):
        lab = per.get(str(guid or '').lower())
        return str(lab.get('Guid') or lab.get('ImmutableId') or '') if lab else ''
    return {'name': _naam(pol), 'ours': _naam(pol) == BELEID, 'mode': str(pol.get('Mode') or ''),
            'labels': [_naam(x) for x in gekozen], 'labelIds': [str(x.get('Guid') or x.get('ImmutableId') or '') for x in gekozen],
            'defaultDoc': lid(inst.get('defaultlabelid')), 'defaultMail': lid(inst.get('outlookdefaultlabel')),
            'mandatory': inst.get('mandatory', '').lower() == 'true', 'justify': inst.get('requiredowngradejustification', '').lower() == 'true'}


NAAM_MARKERING = {'voet': 'Voettekst', 'kop': 'Koptekst', 'beide': 'Kop- en voettekst'}


def plan_uit_tenant(labels: list[dict], beleid: list[dict], oud: dict | None, tid: str = '') -> dict:
    """v2.161.12: het labelplan zoals het nu echt in Microsoft 365 staat (labels die in een labelbeleid staan, in volgorde), in dezelfde vorm
    als een labelplan. Hiermee worden de uitleg en handleiding aan de medewerkers na elke wijziging bijgewerkt (`sync_uitleg`)."""
    oud = oud or {}
    labels = [x for x in labels if _naam(x) and not wordt_verwijderd(tid, x)]
    beleid = [x for x in beleid if _naam(x) and not wordt_verwijderd(tid, x)]
    pols = [beleid_bewerkbaar(p, labels) for p in beleid]
    in_beleid = {i for p in pols for i in p['labelIds']}

    def prio(x):
        v = str(x.get('Priority') if x.get('Priority') is not None else '')
        return int(v) if v.lstrip('-').isdigit() else 999
    oud_vb = {str(y.get('name') or '').lower(): y.get('examples') or '' for y in oud.get('labels') or []}
    uit, ids = [], {}
    for x in sorted(labels, key=prio):
        lid = str(x.get('Guid') or x.get('ImmutableId') or '')
        if lid not in in_beleid:
            continue
        e = label_bewerkbaar(x)
        ids[lid] = e['name']
        uit.append({'name': e['name'], 'color': e['color'] or '#00aeef', 'when': e['when'], 'examples': e['examples'] or oud_vb.get(e['name'].lower(), ''),
                    'marking': (f"{NAAM_MARKERING[e['markingKind']]} \"{e['markingText']}\"" if e['markingKind'] in NAAM_MARKERING and e['markingText'] else ''),
                    'encrypt': e['encrypt'], 'external': e['external'], 'internalOnly': e['internalOnly'],
                    'guests': (e['guests'] is not False) and not e['internalOnly'], '_containers': e['containers']})
    pol = next((p for p in pols if p['ours']), pols[0] if pols else None)
    s0 = oud.get('settings') or {}
    inst = {'defaultDoc': ids.get(pol['defaultDoc'], '') if pol else '', 'defaultMail': ids.get(pol['defaultMail'], '') if pol else '',
            'mandatory': bool(pol and pol['mandatory']), 'justify': bool(pol and pol['justify']),
            'containers': any(y.pop('_containers') for y in uit) if uit else bool(s0.get('containers', True)), 'auto': bool(s0.get('auto'))}
    return {'labels': uit, 'settings': inst, 'rollout': oud.get('rollout') or {}, 'profile': oud.get('profile') or 'eigen'}


def sync_uitleg(c: Ctx, wacht: bool = False) -> None:
    """Na elke wijziging van labels of labelbeleid: het bewaarde labelplan van deze klant (basis voor de aankondiging, handleiding en
    instructie aan de medewerkers) gelijkzetten met wat nu in Microsoft 365 staat. Op de achtergrond."""
    tid = c.t.id

    def werk():
        try:
            from .h_labeluitleg import bewaar, van
            cp = _ipps(c)
            labels = cp.run('Get-Label', _timeout=_LEES)
            beleid = cp.run('Get-LabelPolicy', _timeout=_LEES)
            bewaar(tid, plan_uit_tenant(labels, beleid, van(tid), tid))
            log.info('Uitleg gevoeligheidslabels bij %s bijgewerkt naar de stand in Microsoft 365', tid)
        except Exception as e:  # noqa: BLE001
            log.info('Uitleg gevoeligheidslabels bijwerken bij %s: %s', tid, e)
    if wacht:
        werk()
    else:
        threading.Thread(target=werk, daemon=True, name='label-uitleg').start()


def _vind(alle: list[dict], ident: str) -> dict | None:
    ident = str(ident or '').lower()
    return next((x for x in alle if ident and ident in _sleutels(x)), None)


def _vergeet(c: Ctx) -> None:
    with _SLOT:
        _KLAAR.pop(c.t.id, None)


def _markering_uit(cp: Compliance, ident: str, pre: str, oude_tekst: str) -> str:
    """Koptekst of voettekst uitzetten. Microsoft wil daarbij soms toch een tekst ('The text can not be empty'): dan met de oude tekst."""
    fout = ''
    for vorm in ({f'{pre}Enabled': False}, {f'{pre}Enabled': False, f'{pre}Text': oude_tekst or '-'}):
        try:
            cp.run('Set-Label', Identity=ident, **vorm)
            return ''
        except ApiFout as e:
            fout = str(e)[:150]
    return fout


@api('lab.label.opslaan')
def lab_label_opslaan(c: Ctx, b: dict) -> dict:
    """Eén label aanmaken of wijzigen in Microsoft 365 {id?, label: {name, color, when, marking, encrypt, external, internalOnly, guests},
    containers, policy?}. Bij een nieuw label: optioneel meteen in een labelbeleid (anders ziet niemand het)."""
    from .h_labelplan import normaal, schoon_labels
    x = normaal(schoon_labels([b.get('label') or {}])[0])
    cp = _ipps(c)
    alle = cp.run('Get-Label', _timeout=_LEES)
    lid = str(b.get('id') or '')
    oud = _vind(alle, lid) if lid else None
    if lid and not oud:
        raise ApiFout('Dit label staat niet meer in Microsoft 365. Klik op Vernieuwen.')
    dubbel = next((y for y in alle if x['name'].lower() in (_naam(y).lower(), str(y.get('Name') or '').lower())), None)
    if dubbel is not None and dubbel is not oud and wordt_verwijderd(c.t.id, dubbel):
        raise ApiFout(f"Er is net een label '{x['name']}' verwijderd en Microsoft is dat nog aan het opruimen (kan enkele uren duren). "
                      'Kies tijdelijk een andere naam.')
    if dubbel is not None and dubbel is not oud:
        raise ApiFout(f"Er bestaat al een label '{x['name']}'. Kies een andere naam of bewerk dat label.")
    r = label_maken(cp, x, _domeinen(c), b.get('containers') is not False, oud, c)
    tekst = r['text']
    if r['ok'] and not oud and b.get('policy'):
        try:
            cp.run('Set-LabelPolicy', Identity=str(b['policy']), AddLabels=[x['name'][:64]])
            tekst += f"; toegevoegd aan labelbeleid '{b['policy']}'"
        except ApiFout as e:
            if not re.search(r'already published', str(e), re.I):
                r = {**r, 'partial': True}
                tekst += f"; niet in labelbeleid '{b['policy']}' gezet: {str(e)[:150]}"
    _vergeet(c)
    c.L(f"Gevoeligheidslabel '{x['name']}' {'gewijzigd' if oud else 'aangemaakt'}: {tekst}")
    if r['ok']:
        from .h_labeluitleg import zet_niet_overgenomen
        zet_niet_overgenomen(c.t.id, r.get('guid') or '', r.get('mis') or [])
    sync_uitleg(c)
    return {**r, 'text': tekst, 'title': f"Label '{x['name']}'"}


def _later_weghalen(c: Ctx, ident: str, naam: str) -> None:
    """Microsoft verwerkt 'uit het labelbeleid' soms pas na een paar minuten; tot die tijd weigert Remove-Label. Dan later opnieuw."""
    def werk():
        for wacht in (60, 180, 300, 600, 900):
            time.sleep(wacht)
            try:
                _ipps(c).run('Remove-Label', Identity=ident, Confirm=False)
                log.info("Label '%s' alsnog verwijderd", naam)
                _vergeet(c)
                return
            except Exception as e:  # noqa: BLE001
                log.info("Label '%s' verwijderen (later): %s", naam, str(e)[:200])
    threading.Thread(target=werk, daemon=True, name='label-weg').start()


@api('lab.label.weg')
def lab_label_weg(c: Ctx, b: dict) -> dict:
    """Label verwijderen: eerst uit elk labelbeleid halen (anders weigert Microsoft), dan Remove-Label."""
    cp = _ipps(c)
    alle = cp.run('Get-Label', _timeout=_LEES)
    lab = _vind(alle, b.get('id') or b.get('name'))
    if not lab:
        _vergeet(c)
        return {'ok': True, 'text': 'Het label stond al niet meer in Microsoft 365.'}
    tekst, later = label_weghalen(c, cp, lab, True)
    _vergeet(c)
    c.L(f"Gevoeligheidslabel '{_naam(lab)}' verwijderd: {tekst}")
    sync_uitleg(c)
    return {'ok': True, 'later': later, 'text': tekst[:1].upper() + tekst[1:] + '.'}


def label_weghalen(c: Ctx, cp: Compliance, lab: dict, ook_label: bool) -> tuple[str, bool]:
    """Label uit elk labelbeleid halen en (ook_label) daarna verwijderen. Geeft (tekst, later)."""
    naam, ident = _naam(lab), str(lab.get('Guid') or lab.get('ImmutableId') or lab.get('Name'))
    sleutels, stappen = _sleutels(lab), []
    for pol in cp.run('Get-LabelPolicy', _timeout=_LEES):
        if any(str(y).lower() in sleutels for y in pol.get('Labels') or pol.get('ScopedLabels') or []):
            try:
                cp.run('Set-LabelPolicy', Identity=_naam(pol), RemoveLabels=[str(lab.get('Name') or naam)])
            except ApiFout as e:
                raise ApiFout(f"Het label staat in labelbeleid '{_naam(pol)}' en kon daar niet uit worden gehaald: {str(e)[:200]}") from e
            stappen.append(f"uit labelbeleid '{_naam(pol)}' gehaald")
    if not ook_label:
        return (', '.join(stappen) + '; het label blijft bestaan (medewerkers kunnen het niet meer kiezen, bestaande documenten houden het)'
                if stappen else 'blijft bestaan; stond in geen labelbeleid'), False
    try:
        cp.run('Remove-Label', Identity=ident, Confirm=False)
        stappen.append('verwijderd (Microsoft ruimt het de komende uren op; de app toont het niet meer)')
        _onthoud_weg(c.t.id, [lab.get('Guid'), lab.get('ImmutableId')])
        tekst, later = ', '.join(stappen), False
    except ApiFout as e:
        if not stappen and not re.search(r'publish|policy|beleid', str(e), re.I):
            raise
        _later_weghalen(c, ident, naam)
        _onthoud_weg(c.t.id, [lab.get('Guid'), lab.get('ImmutableId')])
        tekst, later = ', '.join(stappen + ['Microsoft verwerkt dat nog; de app verwijdert het label de komende 30 minuten vanzelf']), True
        log.info("Label '%s' verwijderen: eerst %s (%s)", naam, str(e)[:200], ', '.join(stappen))
    return tekst, later


@api('lab.label.volgorde')
def lab_label_volgorde(c: Ctx, b: dict) -> dict:
    """Volgorde van de labels (Priority): bovenaan = minst gevoelig. {ids: [...]}"""
    cp = _ipps(c)
    mis = []
    for i, ident in enumerate([str(y) for y in b.get('ids') or []][:50]):
        try:
            cp.run('Set-Label', Identity=ident, Priority=i)
        except ApiFout as e:
            mis.append(str(e)[:150])
    _vergeet(c)
    if mis:
        raise ApiFout('Volgorde niet helemaal overgenomen: ' + '; '.join(mis[:3]))
    c.L('Volgorde gevoeligheidslabels gewijzigd')
    sync_uitleg(c)
    return {'ok': True}


@api('lab.beleid.opslaan')
def lab_beleid_opslaan(c: Ctx, b: dict) -> dict:
    """Labelbeleid aanmaken of wijzigen {name, isNew, labels: [label-id], defaultDoc, defaultMail, mandatory, justify}."""
    naam = str(b.get('name') or '').strip()[:64]
    if not naam:
        raise ApiFout('Geef het labelbeleid een naam.')
    cp = _ipps(c)
    alle = cp.run('Get-Label', _timeout=_LEES)
    gekozen = [lab for lab in (_vind(alle, y) for y in b.get('labels') or []) if lab]
    if not gekozen:
        raise ApiFout('Kies minstens één label voor dit labelbeleid.')
    intern = [str(x.get('Name') or _naam(x)) for x in gekozen]
    beleid = {_naam(p).lower(): p for p in cp.run('Get-LabelPolicy', _timeout=_LEES)}
    oud = beleid.get(naam.lower())
    if b.get('isNew') and oud:
        raise ApiFout(f"Er bestaat al een labelbeleid '{naam}'. Kies een andere naam of bewerk dat beleid.")
    stappen, mis = [], []
    if not oud:
        cp.run('New-LabelPolicy', Name=naam, Labels=intern, ExchangeLocation='All', Comment='Justdata beheer')
        _niet_meer_weg(c.t.id, naam)
        stappen.append(f"aangemaakt met {len(intern)} label{'s' if len(intern) != 1 else ''} voor alle medewerkers")
    else:
        nu = {str(y).lower() for y in oud.get('Labels') or oud.get('ScopedLabels') or []}
        erbij = [n for x, n in zip(gekozen, intern) if not (_sleutels(x) & nu)]
        gekozen_s = set().union(*(_sleutels(x) for x in gekozen))
        eraf = []
        for y in oud.get('Labels') or oud.get('ScopedLabels') or []:
            lab = _vind(alle, y)
            if str(y).lower() not in gekozen_s and not (lab and _sleutels(lab) & gekozen_s):
                eraf.append(str(lab.get('Name') or _naam(lab)) if lab else str(y))
        if erbij:
            try:
                cp.run('Set-LabelPolicy', Identity=_naam(oud), AddLabels=erbij)
            except ApiFout as e:
                if not re.search(r'already published', str(e), re.I):
                    mis.append(f'labels toevoegen: {str(e)[:150]}')
            stappen.append(f"{len(erbij)} label{'s' if len(erbij) != 1 else ''} erbij")
        if eraf:
            try:
                cp.run('Set-LabelPolicy', Identity=_naam(oud), RemoveLabels=eraf)
                stappen.append(f"{len(eraf)} label{'s' if len(eraf) != 1 else ''} eraf")
            except ApiFout as e:
                mis.append(f'labels weghalen: {str(e)[:150]}')
    guid = {k: str(x.get('Guid') or x.get('ImmutableId') or '') for x in gekozen for k in _sleutels(x)}
    doc, mail = guid.get(str(b.get('defaultDoc') or '').lower(), ''), guid.get(str(b.get('defaultMail') or '').lower(), '')
    inst = {'requiredowngradejustification': 'true' if b.get('justify') else 'false', 'mandatory': 'true' if b.get('mandatory') else 'false',
            'defaultlabelid': doc or 'None'}
    for titel, param, d in (('instellingen (standaardlabel, verplicht, reden)', 'Settings', inst), ('standaardlabel e-mail', 'AdvancedSettings', {'OutlookDefaultLabel': mail or 'None'})):
        try:
            zet_ht(cp, 'Set-LabelPolicy', naam if not oud else _naam(oud), param, d)
        except ApiFout as e:
            mis.append(f'{titel}: {str(e)[:150]}')
    _vergeet(c)
    tekst = ', '.join(stappen + ['instellingen bijgewerkt' if not mis else '']).strip(', ') or 'bijgewerkt'
    if mis:
        tekst += '; niet gelukt: ' + '; '.join(mis)
    c.L(f"Labelbeleid '{naam}': {tekst}")
    sync_uitleg(c)
    return {'ok': True, 'partial': bool(mis), 'title': f"Labelbeleid '{naam}'",
            'text': tekst[:1].upper() + tekst[1:] + '. Microsoft zet wijzigingen binnen 24 uur bij de medewerkers klaar.'}


@api('lab.beleid.weg')
def lab_beleid_weg(c: Ctx, b: dict) -> dict:
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Kies eerst een labelbeleid.')
    cp = _ipps(c)
    try:
        cp.run('Remove-LabelPolicy', Identity=naam, Confirm=False)
    except ApiFout as e:
        if not re.search(r'not found|couldn.t be found|ManagementObjectNotFound', str(e), re.I):
            raise
    _onthoud_weg(c.t.id, [naam])
    _vergeet(c)
    c.L(f"Labelbeleid '{naam}' verwijderd")
    sync_uitleg(c)
    return {'ok': True, 'text': f"Labelbeleid '{naam}' verwijderd. De labels zelf blijven bestaan; medewerkers zien ze niet meer zodra Microsoft dit heeft verwerkt (tot 24 uur)."}
