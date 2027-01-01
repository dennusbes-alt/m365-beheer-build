"""v2.170: functies die voor het dagelijkse beheer nog in de portalen van Microsoft moesten.

Gebruikers: aanmeldlogboek, verwijderde gebruikers terughalen, gast uitnodigen, leidinggevende, tijdelijke toegangspas, alle postvakregels en
mobiele apparaten. Apparaten: wissen, buiten gebruik stellen, vergrendelen, toegangscode, virusscan en de FileVault-sleutel van een Mac.
Groepen: eigenaren, distributielijst openzetten voor buiten, vergaderruimtes. E-mail: geblokkeerde afzenders en de toestaan/blokkeren-lijst.
Auditlog: wie deed wat (Exchange, SharePoint, Teams, Entra).

Geen nieuwe rechten nodig, behalve mogelijk bij het terughalen van een gebruiker (User.DeleteRestore.All volgens de documentatie).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import common as C
from .clients import ApiFout, parallel
from .context import Ctx, api

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
_MAIL = re.compile(r'^[^@\s<>,;"]+@[^@\s<>,;"]+\.[^@\s<>,;"]+$')


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _mail(v, wat: str = 'e-mailadres') -> str:
    m = str(v or '').strip()
    if not _MAIL.match(m):
        raise ApiFout(f'Vul een geldig {wat} in.')
    return m


def _tekst(v) -> str:
    """Exchange geeft soms een object of lijst terug waar PowerShell tekst toont."""
    v = C._waarde(v)
    return ', '.join(_tekst(x) for x in v) if isinstance(v, list) else '' if v is None else str(v)


def _lijst(v) -> list[str]:
    v = v if isinstance(v, list) else [v] if v not in (None, '') else []
    return [_tekst(x) for x in v if _tekst(x)]


# ---------------------------------------------------------------- Aanmeldingen
# De meest voorkomende foutcodes in gewone taal; onbekende codes tonen de tekst van Microsoft
AANMELDFOUT = {
    50126: 'Verkeerd wachtwoord of verkeerde gebruikersnaam', 50053: 'Account tijdelijk op slot of aanmelding vanaf een verdacht adres',
    50055: 'Wachtwoord is verlopen', 50057: 'Account is geblokkeerd', 50074: 'Extra beveiliging (MFA) niet afgerond',
    50076: 'Extra beveiliging (MFA) gevraagd', 50079: 'Moet eerst MFA instellen', 50072: 'Moet eerst MFA instellen',
    50097: 'Apparaat moet zich eerst aanmelden', 50105: 'Geen toegang tot deze app', 50140: 'Vraag "Aangemeld blijven?" gekregen',
    50158: 'Extra controle nodig', 50173: 'Moet opnieuw aanmelden (wachtwoord gewijzigd of sessies afgemeld)', 50034: 'Deze gebruiker bestaat niet',
    53000: 'Tegengehouden: apparaat voldoet niet aan het beleid', 53001: 'Tegengehouden: apparaat is niet van de organisatie',
    53002: 'Tegengehouden: app niet goedgekeurd', 53003: 'Tegengehouden door voorwaardelijke toegang', 53004: 'MFA instellen geblokkeerd',
    500121: 'MFA mislukt of geweigerd', 65001: 'Nog geen toestemming voor deze app', 70043: 'Sessie verlopen door het beleid',
    70044: 'Sessie verlopen door het beleid', 90094: 'Toestemming van een beheerder nodig', 530034: 'Tegengehouden door voorwaardelijke toegang',
}
_TUSSENSTAP = {50074, 50076, 50140, 50097, 50158, 16000, 50072, 50079}   # hoort bij normaal aanmelden, dus geen mislukte poging


@api('user.signins')
def user_signins(c: Ctx, b: dict) -> dict:
    dagen = max(1, min(30, int(b.get('days') or 7)))
    vanaf = _iso(datetime.now(timezone.utc) - timedelta(days=dagen))
    f = quote(f"userId eq '{b['id']}' and createdDateTime ge {vanaf}", safe="'")
    try:
        r = c.g.get(f'/auditLogs/signIns?$filter={f}&$top=200')
    except ApiFout as e:
        t = str(e).lower()
        if 'premium' in t or 'license' in t or 'licentie' in t:
            return {'items': [], 'geenP1': True}
        if e.status == 403:
            raise ApiFout('Microsoft geeft geen toegang tot het aanmeldlogboek. In de GDAP-relatie is de rol Reports Reader, Security Reader of '
                          'Security Administrator nodig.', 403) from e
        raise
    items = []
    for s in r.get('value') or []:
        st, plek, dev = s.get('status') or {}, s.get('location') or {}, s.get('deviceDetail') or {}
        code = int(st.get('errorCode') or 0)
        items.append({'id': s.get('id') or '', 'at': s.get('createdDateTime') or '', 'app': s.get('appDisplayName') or '-', 'client': s.get('clientAppUsed') or '',
                      'ip': s.get('ipAddress') or '', 'plaats': ', '.join(x for x in (plek.get('city'), plek.get('countryOrRegion')) if x),
                      'land': plek.get('countryOrRegion') or '', 'os': dev.get('operatingSystem') or '', 'browser': dev.get('browser') or '', 'apparaat': dev.get('displayName') or '',
                      'code': code, 'ok': code == 0, 'tussen': code in _TUSSENSTAP,
                      'uitleg': '' if code == 0 else AANMELDFOUT.get(code) or st.get('failureReason') or f'Foutcode {code}',
                      'ca': {'success': 'Toegestaan', 'failure': 'Geblokkeerd', 'notApplied': 'Niet van toepassing'}.get(s.get('conditionalAccessStatus') or '', ''),
                      'risico': s.get('riskLevelDuringSignIn') if s.get('riskLevelDuringSignIn') in ('low', 'medium', 'high') else ''})
    items.sort(key=lambda x: x['at'], reverse=True)
    return {'items': items, 'meer': bool(r.get('@odata.nextLink')), 'days': dagen}


# ---------------------------------------------------------------- Verwijderde gebruikers
@api('user.deleted')
def user_deleted(c: Ctx, b: dict) -> dict:
    r = c.g.all('/directory/deletedItems/microsoft.graph.user?$select=id,displayName,userPrincipalName,mail,deletedDateTime&$top=500')
    nu, uit = datetime.now(timezone.utc), []
    for u in r:
        weg = str(u.get('deletedDateTime') or '')
        try:
            rest = 30 - (nu - datetime.fromisoformat(weg.replace('Z', '+00:00'))).days
        except ValueError:
            rest = None
        upn = str(u.get('userPrincipalName') or '')   # Entra zet het object-ID (zonder streepjes) voor de oude inlognaam
        kaal = str(u.get('id') or '').replace('-', '')
        uit.append({'id': u['id'], 'name': u.get('displayName') or upn, 'upn': upn[len(kaal):] if kaal and upn.lower().startswith(kaal.lower()) else upn,
                    'deleted': weg, 'left': rest})
    return {'users': sorted(uit, key=lambda x: x['deleted'], reverse=True)}


@api('user.restore')
def user_restore(c: Ctx, b: dict) -> dict:
    naam = str(b.get('name') or 'De gebruiker')
    body = {'autoReconcileProxyConflict': True} if b.get('reconcile') else {}
    if b.get('upn'):
        body['newUserPrincipalName'] = _mail(b['upn'], 'inlogadres')
    try:
        r = c.g.post(f"/directory/deletedItems/{b['id']}/restore", body)
    except ApiFout as e:
        t = str(e).lower()
        if e.status == 403:
            raise ApiFout('Microsoft staat terughalen nog niet toe met de huidige rechten van de app (User.DeleteRestore.All) of jouw rol bij deze klant '
                          '(User Administrator). Haal deze gebruiker terug in het Microsoft 365-beheercentrum bij Verwijderde gebruikers.', 403) from e
        if not b.get('reconcile') and ('proxy' in t or 'conflict' in t or 'already' in t or 'same value' in t):
            return {'conflict': True, 'why': str(e)}   # het scherm vraagt dan of het dubbele adres mag vervallen
        raise
    c.t.weg('users', 'skus')
    c.L(f"{naam} is teruggehaald ({(r or {}).get('userPrincipalName') or b.get('upn') or 'zelfde inlognaam'}). Het postvak is meestal binnen een uur terug; controleer de licenties.")
    return {'ok': True}


# ---------------------------------------------------------------- Gast, leidinggevende, tijdelijke toegangspas
@api('user.guest')
def user_guest(c: Ctx, b: dict) -> dict:
    mail = _mail(b.get('mail'))
    body = {'invitedUserEmailAddress': mail, 'invitedUserDisplayName': str(b.get('name') or '').strip() or mail,
            'inviteRedirectUrl': 'https://myapps.microsoft.com', 'sendInvitationMessage': bool(b.get('send', True))}
    if b.get('message') and body['sendInvitationMessage']:
        body['invitedUserMessageInfo'] = {'customizedMessageBody': str(b['message'])[:2000], 'messageLanguage': 'nl-NL'}
    try:
        r = c.g.post('/invitations', body) or {}
    except ApiFout as e:
        if e.status == 403 or 'not allowed' in str(e).lower():
            raise ApiFout(f'Gasten uitnodigen is bij deze klant niet toegestaan (externe samenwerking in Entra). Microsoft meldt: {e}', e.status) from e
        raise
    c.t.weg('users')
    c.L(f"{mail} is uitgenodigd als gast{'' if body['sendInvitationMessage'] else ' (zonder e-mail)'}.")
    return {'ok': True, 'id': (r.get('invitedUser') or {}).get('id') or '', 'url': '' if body['sendInvitationMessage'] else r.get('inviteRedeemUrl') or ''}


@api('user.manager')
def user_manager(c: Ctx, b: dict) -> dict:
    try:
        m = c.g.get(f"/users/{b['id']}/manager?$select=id,displayName,userPrincipalName")
    except ApiFout as e:
        if e.status == 404:   # geen leidinggevende ingevuld
            return {'manager': None}
        raise
    return {'manager': {'id': m.get('id'), 'name': m.get('displayName') or '', 'upn': m.get('userPrincipalName') or ''}}


@api('user.manager.set')
def user_manager_set(c: Ctx, b: dict) -> dict:
    naam = b.get('name') or 'de gebruiker'
    if b.get('managerId'):
        if b['managerId'] == b['id']:
            raise ApiFout('Iemand kan niet de eigen leidinggevende zijn.')
        c.g.req('PUT', f"/users/{b['id']}/manager/$ref", {'@odata.id': f"https://graph.microsoft.com/v1.0/users/{b['managerId']}"})
        c.L(f"Leidinggevende van {naam} is nu {b.get('managerName') or 'ingesteld'}.")
    else:
        try:
            c.g.delete(f"/users/{b['id']}/manager/$ref")
        except ApiFout as e:
            if e.status != 404:
                raise
        c.L(f'Leidinggevende van {naam} is leeggemaakt.')
    return {'ok': True}


@api('user.tap')
def user_tap(c: Ctx, b: dict) -> dict:
    """Tijdelijke toegangspas: een code waarmee iemand zonder MFA kan aanmelden om die (opnieuw) in te stellen. De code wordt nergens bewaard."""
    minuten = int(b.get('minutes') or 60)
    if not 10 <= minuten <= 43200:
        raise ApiFout('Een tijdelijke toegangspas is minimaal 10 minuten en maximaal 30 dagen geldig.')
    try:
        r = c.g.post(f"/users/{b['id']}/authentication/temporaryAccessPassMethods", {'lifetimeInMinutes': minuten, 'isUsableOnce': bool(b.get('once', True))})
    except ApiFout as e:
        t = str(e).lower()
        if 'policy' in t or 'not enabled' in t or 'disabled' in t:
            raise ApiFout('De tijdelijke toegangspas staat bij deze klant uit, of de gekozen tijd valt buiten het beleid. Zet hem aan bij Tenant > '
                          f'Authenticatiemethoden (Tijdelijke toegangspas). Microsoft meldt: {e}', e.status) from e
        if 'already' in t or 'exist' in t:
            raise ApiFout('Deze gebruiker heeft al een geldige tijdelijke toegangspas. Verwijder die eerst in de lijst met methoden.', e.status) from e
        if e.status == 403:
            raise ApiFout('Hiervoor is de rol Authentication Administrator nodig (voor beheerders: Privileged Authentication Administrator).', 403) from e
        raise
    c.L(f"Tijdelijke toegangspas gemaakt voor {b.get('name') or 'de gebruiker'} ({minuten} minuten geldig{', eenmalig' if b.get('once', True) else ''}).")
    return {'code': r.get('temporaryAccessPass') or '', 'minutes': r.get('lifetimeInMinutes') or minuten, 'once': bool(r.get('isUsableOnce', b.get('once', True)))}


# ---------------------------------------------------------------- Postvak: regels en mobiele apparaten
_ACTIE = (('ForwardTo', 'stuurt door naar'), ('RedirectTo', 'leidt om naar'), ('ForwardAsAttachmentTo', 'stuurt als bijlage door naar'), ('MoveToFolder', 'verplaatst naar map'),
          ('CopyToFolder', 'kopieert naar map'))


@api('mbx.rules')
def mbx_rules(c: Ctx, b: dict) -> dict:
    """Alle regels in een postvak, ook verborgen. Bij een gehackt account staan hier vaak regels die e-mail wissen, verplaatsen of doorsturen."""
    from .h_groepen import _doelen
    mail, x = str(b['mailbox']), c.x
    r = parallel({'alle': lambda: x.run('Get-InboxRule', Mailbox=mail, IncludeHidden=True), 'zichtbaar': lambda: x.run('Get-InboxRule', Mailbox=mail)})
    if isinstance(r['alle'], Exception):
        raise r['alle']
    sleutel = lambda g: str(g.get('RuleIdentity') or g.get('Identity') or g.get('Name'))   # noqa: E731
    bekend = {sleutel(g) for g in r['zichtbaar']} if isinstance(r['zichtbaar'], list) else None
    uit = []
    for g in r['alle']:
        doet, extern = [], False
        for veld, t in _ACTIE:
            if g.get(veld):
                doelen = _doelen(g[veld]) if veld.endswith('To') else [_tekst(g[veld])]
                doet.append(f"{t} {', '.join(doelen)}")
                extern = extern or veld.endswith('To')
        doet += [t for k, t in (('DeleteMessage', 'verwijdert het bericht'), ('MarkAsRead', 'markeert als gelezen'), ('StopProcessingRules', 'stopt daarna')) if g.get(k) is True]
        map_ = _tekst(g.get('MoveToFolder')).lower()
        verdacht = extern or g.get('DeleteMessage') is True or any(w in map_ for w in ('rss', 'conversation', 'archive', 'archief', 'deleted', 'verwijderd', 'junk', 'ongewenst'))
        uit.append({'id': str(g.get('Identity') or sleutel(g)), 'name': str(g.get('Name') or '(zonder naam)'), 'enabled': g.get('Enabled') is not False,
                    'hidden': bekend is not None and sleutel(g) not in bekend, 'doet': doet, 'verdacht': bool(verdacht), 'text': str(g.get('Description') or '')[:900]})
    return {'rules': uit}


@api('mbx.mobile')
def mbx_mobile(c: Ctx, b: dict) -> dict:
    uit = [{'id': _tekst(d.get('Identity')), 'naam': _tekst(d.get('DeviceFriendlyName')) or _tekst(d.get('DeviceModel')) or _tekst(d.get('DeviceType')) or 'Onbekend apparaat',
            'os': _tekst(d.get('DeviceOS')), 'soort': _tekst(d.get('ClientType') or d.get('DeviceUserAgent')), 'eerste': _tekst(d.get('FirstSyncTime')),
            'laatste': _tekst(d.get('LastSuccessSync')), 'stand': _tekst(d.get('DeviceAccessState') or d.get('Status')), 'gewist': _tekst(d.get('DeviceWipeAckTime')),
            'wisgevraagd': _tekst(d.get('DeviceWipeSentTime') or d.get('DeviceWipeRequestTime'))}
           for d in c.x.run('Get-MobileDeviceStatistics', Mailbox=str(b['mailbox']))]
    return {'devices': sorted(uit, key=lambda d: d['laatste'], reverse=True)}


@api('mbx.mobile.actie')
def mbx_mobile_actie(c: Ctx, b: dict) -> dict:
    if b.get('action') == 'wis':   # altijd AccountOnly: nooit de hele (vaak eigen) telefoon wissen
        c.x.run('Clear-MobileDevice', Identity=b['id'], AccountOnly=True, Confirm=False)
        c.L(f"Werkmail wordt gewist van {b.get('naam') or 'het apparaat'} ({b.get('mailbox')}), zodra het apparaat weer verbinding maakt. De rest van de telefoon blijft staan.")
    elif b.get('action') == 'weg':
        c.x.run('Remove-MobileDevice', Identity=b['id'], Confirm=False)
        c.L(f"{b.get('naam') or 'Apparaat'} is losgekoppeld van {b.get('mailbox')}.")
    else:
        raise ApiFout('Onbekende actie.')
    return {'ok': True}


# ---------------------------------------------------------------- Geblokkeerde afzenders (gehackt of te veel verstuurd)
@api('blok.afzenders')
def blok_afzenders(c: Ctx, b: dict) -> dict:
    uit = []
    for s in c.x.run('Get-BlockedSenderAddress'):
        reden = _tekst(s.get('Reason'))
        m = re.search(r'ExceedingLimitType=(\w+)', reden)
        uit.append({'adres': _tekst(s.get('SenderAddress')), 'sinds': _tekst(s.get('CreatedDatetime') or s.get('CreatedDateTime')), 'reden': reden[:400],
                    'kort': 'Verstuurde te veel e-mail' if m else 'Verstuurde spam of verdachte e-mail' if re.search('spam|suspicious', reden, re.I) else ''})
    return {'items': uit}


@api('blok.afzender.vrij')
def blok_afzender_vrij(c: Ctx, b: dict) -> dict:
    a = _mail(b.get('adres'))
    c.x.run('Remove-BlockedSenderAddress', SenderAddress=a, Reason=str(b.get('reden') or 'Vrijgegeven via beheer')[:200])
    c.L(f'{a} mag weer e-mail versturen. Het kan een uur duren voor dat overal werkt.')
    return {'ok': True}


# ---------------------------------------------------------------- Lijst Toestaan/blokkeren van de tenant
LIJSTSOORT = {'Sender': 'Afzender of domein', 'Url': 'Webadres', 'FileHash': 'Bestand (SHA-256)'}


def _ingang(soort: str, v: str) -> str:
    v = v.strip()
    if soort == 'FileHash':
        if not re.fullmatch(r'[0-9a-fA-F]{64}', v):
            raise ApiFout(f'{v[:20]}... is geen SHA-256-code (64 tekens 0-9 en a-f).')
        return v.upper()
    if soort == 'Url':
        v = re.sub(r'(?i)^https?://', '', v).rstrip('/')
        if not re.match(r'^[~*.\w-]+\.[\w-]{2,}', v):
            raise ApiFout(f'{v[:60]} is geen geldig webadres. Voorbeeld: voorbeeld.nl of *.voorbeeld.nl')
        return v
    v = v.lstrip('@').lower()
    if not (_MAIL.match(v) or re.fullmatch(r'(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+', v)):
        raise ApiFout(f'{v[:60]} is geen geldig e-mailadres of domein.')
    return v


@api('tabl.lijst')
def tabl_lijst(c: Ctx, b: dict) -> dict:
    x = c.x

    def een(s):
        return [{'id': _tekst(i.get('Identity')), 'soort': s, 'waarde': _tekst(i.get('Value')), 'actie': _tekst(i.get('Action')), 'tot': _tekst(i.get('ExpirationDate')),
                 'notitie': _tekst(i.get('Notes')), 'gewijzigd': _tekst(i.get('LastModifiedDateTime') or i.get('ModifiedDateTime') or i.get('CreatedDateTime')),
                 'laatst': _tekst(i.get('LastUsedDate'))} for i in x.run('Get-TenantAllowBlockListItems', ListType=s)]
    r = parallel({s: (lambda s=s: een(s)) for s in LIJSTSOORT})
    fout = {LIJSTSOORT[s]: str(v)[:300] for s, v in r.items() if isinstance(v, Exception)}
    if len(fout) == len(r):
        raise ApiFout(f'De lijst ophalen lukte niet. Microsoft meldt: {next(iter(fout.values()))}')
    return {'items': [i for s in LIJSTSOORT if isinstance(r[s], list) for i in r[s]], 'errors': fout}


@api('tabl.nieuw')
def tabl_nieuw(c: Ctx, b: dict) -> dict:
    soort, blok = b.get('soort'), b.get('actie') != 'Allow'
    if soort not in LIJSTSOORT:
        raise ApiFout('Kies wat je wilt blokkeren of toestaan.')
    w = list(dict.fromkeys(_ingang(soort, v) for v in re.split(r'[\s,;]+', str(b.get('waarden') or '')) if v.strip()))
    if not w:
        raise ApiFout('Vul minstens een adres, webadres of bestandscode in.')
    if len(w) > 20:
        raise ApiFout('Maximaal 20 tegelijk.')
    p = {'ListType': soort, 'Entries': w, 'Notes': str(b.get('notitie') or '')[:200] or None}
    dagen = int(b.get('dagen') or 0)
    if blok:
        p['Block'] = True
        if dagen:
            p['ExpirationDate'] = _iso(datetime.now(timezone.utc) + timedelta(days=min(dagen, 90)))
        else:
            p['NoExpiration'] = True
    else:   # toestaan kan niet voor altijd: Microsoft haalt de regel 45 dagen na het laatste gebruik weg
        p.update(Allow=True, RemoveAfter=45)
    try:
        c.x.run('New-TenantAllowBlockListItems', **p)
    except ApiFout as e:
        if re.search('already exist|duplicate', str(e), re.I):
            raise ApiFout('Een van deze waarden staat al in de lijst. Verwijder die eerst als je hem wilt wijzigen.') from e
        raise
    c.L(f"{'Geblokkeerd' if blok else 'Toegestaan'}: {', '.join(w)[:300]}.")
    return {'ok': True, 'n': len(w)}


@api('tabl.weg')
def tabl_weg(c: Ctx, b: dict) -> dict:
    n, fout = 0, []
    per: dict[str, list] = {}
    for i in b.get('items') or []:
        per.setdefault(i['soort'], []).append(i)
    for s, l in per.items():
        try:
            c.x.run('Remove-TenantAllowBlockListItems', ListType=s, Ids=[i['id'] for i in l])
            n += len(l)
        except ApiFout as e:
            fout.append(f'{LIJSTSOORT.get(s, s)}: {e}')
    if fout and not n:
        raise ApiFout('Verwijderen lukte niet. ' + ' '.join(fout)[:400])
    c.L(f'{n} regel(s) verwijderd uit de lijst Toestaan/blokkeren.')
    return {'ok': n, 'errors': fout}


# ---------------------------------------------------------------- Apparaten (Intune)
ACTIES = {
    'wis': ('wipe', 'wordt volledig gewist zodra het verbinding maakt. Alle gegevens op het apparaat verdwijnen', None),
    'buiten': ('retire', 'wordt buiten gebruik gesteld: bedrijfsgegevens en instellingen gaan eraf, persoonlijke gegevens blijven staan', None),
    'vergrendel': ('remoteLock', 'wordt vergrendeld zodra het verbinding maakt', r'ios|ipad|android|mac'),
    'code': ('resetPasscode', 'krijgt een nieuwe of lege toegangscode zodra het verbinding maakt', r'ios|ipad|android'),
    'scan': ('windowsDefenderScan', 'wordt gecontroleerd op virussen (Microsoft Defender)', r'windows'),
}


@api('dev.actie')
def dev_actie(c: Ctx, b: dict) -> dict:
    if b.get('action') not in ACTIES:
        raise ApiFout('Onbekende actie.')
    pad, tekst, platform = ACTIES[b['action']]
    d = c.g.get(f"/deviceManagement/managedDevices/{b['id']}?$select=id,deviceName,operatingSystem")   # altijd de naam van Intune zelf, niet die van het scherm
    naam, os_ = d.get('deviceName') or 'Het apparaat', str(d.get('operatingSystem') or '').lower()
    if platform and not re.search(platform, os_):
        raise ApiFout(f"Dit kan niet bij een apparaat met {d.get('operatingSystem') or 'dit besturingssysteem'}.")
    if b['action'] == 'wis' and str(b.get('confirm') or '').strip().lower() != naam.lower():
        raise ApiFout(f'Typ de naam van het apparaat ({naam}) om te bevestigen dat het gewist mag worden.')
    body = None
    if b['action'] == 'wis':
        body = {'keepEnrollmentData': False, 'keepUserData': False}
        if 'mac' in os_:
            pin = str(b.get('pin') or '')
            if not re.fullmatch(r'\d{6}', pin):
                raise ApiFout('Kies een pincode van 6 cijfers. Die is na het wissen nodig om een Mac zonder Apple-chip weer te openen.')
            body['macOsUnlockCode'] = pin
    elif b['action'] == 'scan':
        body = {'quickScan': not b.get('volledig')}
    try:
        c.g.post(f"/deviceManagement/managedDevices/{b['id']}/{pad}", body)
    except ApiFout as e:
        if e.status == 403:
            raise ApiFout('Hiervoor is de rol Intune Administrator nodig in de GDAP-relatie met deze klant.', 403) from e
        raise
    c.L(f'{naam} {tekst}.')
    c.t.weg('apparaten')
    return {'ok': True, 'naam': naam}


@api('dev.filevault')
def dev_filevault(c: Ctx, b: dict) -> dict:
    try:
        r = c.g.get(f"{BETA}/deviceManagement/managedDevices/{b['id']}/getFileVaultKey")
    except ApiFout as e:
        if e.status in (400, 404):
            return {'key': ''}
        raise
    sleutel = str(r.get('value') or '') if isinstance(r, dict) else str(r or '')
    if sleutel:
        c.L(f"FileVault-herstelsleutel opgevraagd van {b.get('name') or 'een Mac'} (Microsoft legt dit vast in de auditlog).")
    return {'key': sleutel}


# ---------------------------------------------------------------- Groepen: eigenaren en distributielijsten
@api('group.owners')
def group_owners(c: Ctx, b: dict) -> dict:
    """Eigenaren van een groep. Bij een distributielijst ook of afzenders van buiten mogen mailen."""
    if b.get('type') in ('Distributielijst', 'Mail-beveiliging'):
        g = c.x.een('Get-DistributionGroup', Identity=b['mail'])
        if not g:
            raise ApiFout('Deze distributielijst is niet gevonden in Exchange.')
        return {'owners': [{'id': n, 'name': n} for n in _lijst(g.get('ManagedBy'))], 'extern': g.get('RequireSenderAuthenticationEnabled') is False}
    return {'owners': [{'id': o['id'], 'name': o.get('displayName') or o.get('userPrincipalName') or o['id'], 'upn': o.get('userPrincipalName') or ''}
                       for o in c.g.all(f"/groups/{b['id']}/owners?$select=id,displayName,userPrincipalName")], 'extern': None}


@api('group.owner')
def group_owner(c: Ctx, b: dict) -> dict:
    weg, wie = b.get('action') == 'remove', b.get('userName') or b['userId']
    if b.get('type') in ('Distributielijst', 'Mail-beveiliging'):
        g = c.x.een('Get-DistributionGroup', Identity=b['mail']) or {}
        nu = _lijst(g.get('ManagedBy'))
        nieuw = [n for n in nu if n != b['userId']] if weg else [*nu, b['userId']]
        if not nieuw:
            raise ApiFout('Een distributielijst heeft minstens een eigenaar nodig. Voeg eerst een andere eigenaar toe.')
        c.x.run('Set-DistributionGroup', Identity=b['mail'], ManagedBy=nieuw, BypassSecurityGroupManagerCheck=True)
    elif weg:
        if len(c.g.all(f"/groups/{b['id']}/owners?$select=id")) < 2:
            raise ApiFout('Dit is de laatste eigenaar. Voeg eerst een andere eigenaar toe.')
        c.g.delete(f"/groups/{b['id']}/owners/{b['userId']}/$ref")
    else:
        try:
            c.g.post(f"/groups/{b['id']}/owners/$ref", {'@odata.id': f"https://graph.microsoft.com/v1.0/users/{b['userId']}"})
        except ApiFout as e:
            if 'already exist' not in str(e).lower():
                raise
    c.L(f"{wie} is {'geen eigenaar meer' if weg else 'nu eigenaar'} van {b.get('name') or 'de groep'}.")
    return {'ok': True}


@api('group.extern')
def group_extern(c: Ctx, b: dict) -> dict:
    """Mogen mensen van buiten de organisatie naar deze distributielijst mailen? Standaard weigert Microsoft dat."""
    c.x.run('Set-DistributionGroup', Identity=b['mail'], RequireSenderAuthenticationEnabled=not b.get('aan'), BypassSecurityGroupManagerCheck=True)
    c.L(f"{b.get('name') or b['mail']}: e-mail van buiten de organisatie is nu {'toegestaan' if b.get('aan') else 'niet toegestaan'}.")
    return {'ok': True}


# ---------------------------------------------------------------- Vergaderruimtes en apparatuur
@api('ruimte.lijst')
def ruimte_lijst(c: Ctx, b: dict) -> dict:
    x = c.x
    l = x.run('Get-Mailbox', RecipientTypeDetails=['RoomMailbox', 'EquipmentMailbox'], ResultSize='Unlimited')

    def regels(m):
        return x.een('Get-CalendarProcessing', Identity=_tekst(m.get('PrimarySmtpAddress'))) or {}
    r = parallel({i: (lambda m=m: regels(m)) for i, m in enumerate(l[:60])}) if l else {}
    uit = []
    for i, m in enumerate(l):
        p = r.get(i) if isinstance(r.get(i), dict) else {}
        uit.append({'mail': _tekst(m.get('PrimarySmtpAddress')), 'name': _tekst(m.get('DisplayName')), 'soort': 'Apparatuur' if 'Equipment' in _tekst(m.get('RecipientTypeDetails')) else 'Ruimte',
                    'plaatsen': m.get('ResourceCapacity'), 'auto': _tekst(p.get('AutomateProcessing')) == 'AutoAccept' if p else None,
                    'dubbel': p.get('AllowConflicts') is True, 'dagen': p.get('BookingWindowInDays')})
    return {'items': sorted(uit, key=lambda x_: x_['name'].lower())}


@api('ruimte.nieuw')
def ruimte_nieuw(c: Ctx, b: dict) -> dict:
    from .h_groepen import _exo_aanmaken
    naam, alias = str(b.get('name') or '').strip(), str(b.get('alias') or '').strip().lower()
    if not naam or not re.fullmatch(r'[a-z0-9._-]+', alias):
        raise ApiFout('Vul een naam en een geldig adres in (kleine letters, cijfers, punt, streepje).')
    app = b.get('soort') == 'Apparatuur'
    _exo_aanmaken(c, 'New-Mailbox', naam, alias, b.get('domain'), **{'Equipment' if app else 'Room': True})
    mail, over = f"{alias}@{b.get('domain')}".lower(), []
    c.L(f"{'Apparatuur' if app else 'Ruimte'} {naam} aangemaakt ({mail}).")
    try:
        _ruimte_regels(c, mail, True, False, 365)
    except ApiFout as e:   # het postvak is er al; de rest kan zo nodig later
        log.info('ruimte instellen: %s', e)
        over.append('De agenda-instellingen zijn nog niet ingesteld: Exchange kent het nieuwe postvak nog niet overal. Probeer het over een paar minuten bij Instellingen.')
    if b.get('plaatsen') and not app:
        try:
            c.x.run('Set-Mailbox', Identity=mail, ResourceCapacity=int(b['plaatsen']))
        except ApiFout as e:
            log.info('ruimte plaatsen: %s', e)
            over.append('Het aantal plaatsen is nog niet ingesteld.')
    return {'ok': True, 'mail': mail, 'over': over}


def _ruimte_regels(c: Ctx, mail: str, auto: bool, dubbel: bool, dagen: int) -> None:
    c.x.run('Set-CalendarProcessing', Identity=mail, AutomateProcessing='AutoAccept' if auto else 'AutoUpdate', AllowConflicts=bool(dubbel), BookingWindowInDays=max(1, min(1080, int(dagen or 365))),
            DeleteSubject=False, AddOrganizerToSubject=False)


@api('ruimte.zet')
def ruimte_zet(c: Ctx, b: dict) -> dict:
    _ruimte_regels(c, b['mail'], bool(b.get('auto')), bool(b.get('dubbel')), b.get('dagen'))
    if b.get('plaatsen') not in (None, ''):
        c.x.run('Set-Mailbox', Identity=b['mail'], ResourceCapacity=int(b['plaatsen']))
    c.L(f"Instellingen van {b.get('name') or b['mail']} opgeslagen: uitnodigingen {'worden vanzelf geaccepteerd' if b.get('auto') else 'moeten door iemand worden geaccepteerd'}.")
    return {'ok': True}


# ---------------------------------------------------------------- Auditlog
AUDIT = {   # bewerking -> gewone taal; de rest toont de naam van Microsoft
    'UserLoggedIn': 'Aangemeld', 'UserLoginFailed': 'Aanmelden mislukt', 'New-InboxRule': 'Postvakregel gemaakt', 'Set-InboxRule': 'Postvakregel gewijzigd',
    'Remove-InboxRule': 'Postvakregel verwijderd', 'UpdateInboxRules': 'Postvakregels gewijzigd (Outlook)', 'Set-Mailbox': 'Postvak gewijzigd (bijv. doorsturen)',
    'Add-MailboxPermission': 'Postvakrechten gegeven', 'Remove-MailboxPermission': 'Postvakrechten weggehaald', 'Add-RecipientPermission': 'Verzenden als gegeven',
    'MailItemsAccessed': 'E-mail gelezen', 'Send': 'E-mail verstuurd', 'SendAs': 'Verstuurd als iemand anders', 'SendOnBehalf': 'Verstuurd namens iemand anders',
    'HardDelete': 'E-mail definitief verwijderd', 'SoftDelete': 'E-mail verwijderd', 'MoveToDeletedItems': 'E-mail naar Verwijderde items', 'Move': 'E-mail verplaatst',
    'FileAccessed': 'Bestand geopend', 'FileDownloaded': 'Bestand gedownload', 'FileDeleted': 'Bestand verwijderd', 'FileModified': 'Bestand gewijzigd', 'FileRenamed': 'Bestand hernoemd',
    'FileMoved': 'Bestand verplaatst', 'FileUploaded': 'Bestand geupload', 'FileRecycled': 'Bestand naar de prullenbak', 'FolderDeleted': 'Map verwijderd', 'FolderRecycled': 'Map naar de prullenbak', 'FolderMoved': 'Map verplaatst',
    'FileDeletedFirstStageRecycleBin': 'Bestand uit de prullenbak gewist', 'SharingSet': 'Delen ingesteld', 'SharingInvitationCreated': 'Deeluitnodiging gemaakt',
    'AnonymousLinkCreated': 'Anonieme link gemaakt', 'AnonymousLinkUsed': 'Anonieme link gebruikt', 'SecureLinkCreated': 'Deellink gemaakt', 'Add user.': 'Gebruiker gemaakt',
    'Delete user.': 'Gebruiker verwijderd', 'Update user.': 'Gebruiker gewijzigd', 'Reset user password.': 'Wachtwoord opnieuw ingesteld', 'Change user password.': 'Wachtwoord gewijzigd',
    'Add member to role.': 'Beheerdersrol gegeven', 'Remove member from role.': 'Beheerdersrol weggehaald', 'Add member to group.': 'Lid aan groep toegevoegd', 'Consent to application.': 'App toegestaan',
    'Add service principal.': 'App toegevoegd', 'Disable account.': 'Account geblokkeerd', 'Enable account.': 'Account vrijgegeven', 'User registered security info': 'MFA-methode toegevoegd',
}
AUDITSOORT = {
    'alles': None,
    'hack': ['New-InboxRule', 'Set-InboxRule', 'UpdateInboxRules', 'Set-Mailbox', 'Add-MailboxPermission', 'Add-RecipientPermission', 'SendAs', 'SendOnBehalf', 'HardDelete',
             'Consent to application.', 'Add service principal.', 'Update user.', 'Reset user password.', 'Change user password.', 'Add member to role.'],
    'bestanden': ['FileDeleted', 'FileRecycled', 'FileMoved', 'FileRenamed', 'FileDownloaded', 'FileDeletedFirstStageRecycleBin', 'FolderDeleted', 'FolderRecycled', 'FolderMoved'],
    'delen': ['SharingSet', 'SharingInvitationCreated', 'AnonymousLinkCreated', 'AnonymousLinkUsed', 'SecureLinkCreated'],
    'aanmelden': ['UserLoggedIn', 'UserLoginFailed'],
}
MAX_AUDIT = 5000


def _audit_regel(r: dict) -> dict:
    try:
        d = json.loads(r.get('AuditData') or '{}')
    except (ValueError, TypeError):
        d = {}
    op = _tekst(r.get('Operations')) or d.get('Operation') or ''
    wanneer = str(d.get('CreationTime') or _tekst(r.get('CreationDate')))
    if re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?', wanneer):
        wanneer += 'Z'   # Microsoft geeft UTC zonder aanduiding
    bron = d.get('SourceFileName') or d.get('ObjectId') or ''
    pars = '; '.join(f"{p.get('Name')}: {str(p.get('Value'))[:120]}" for p in d.get('Parameters') or [] if isinstance(p, dict))
    return {'id': _tekst(r.get('Identity')) or d.get('Id') or str(uuid.uuid4()), 'at': wanneer, 'wie': _tekst(r.get('UserIds')) or d.get('UserId') or '', 'op': op, 'wat': AUDIT.get(op, op),
            'dienst': d.get('Workload') or _tekst(r.get('RecordType')), 'ip': re.sub(r'^\[?([0-9a-fA-F:.]+?)\]?(:\d+)?$', r'\1', str(d.get('ClientIP') or d.get('ClientIPAddress') or '')),
            'op_wat': str(bron)[:300], 'extra': (str(d.get('SiteUrl') or '') + (' ' + str(d.get('SourceRelativeUrl')) if d.get('SourceRelativeUrl') else '') or '')[:300], 'details': pars[:900],
            'ok': str(d.get('ResultStatus') or '').lower() not in ('failed', 'failure', 'false')}


@api('audit.zoek')
def audit_zoek(c: Ctx, b: dict) -> dict:
    try:
        van = datetime.fromisoformat(str(b['from']).replace('Z', '+00:00'))
        tot = datetime.fromisoformat(str(b['to']).replace('Z', '+00:00'))
    except (KeyError, ValueError) as e:
        raise ApiFout('Kies een geldige periode.') from e
    van, tot = (d if d.tzinfo else d.astimezone() for d in (van, tot))
    if tot <= van:
        raise ApiFout('De einddatum moet na de begindatum liggen.')
    if van < datetime.now(timezone.utc) - timedelta(days=181):
        raise ApiFout('Microsoft bewaart de auditlog 180 dagen. Kies een latere begindatum.')
    if b.get('soort') not in AUDITSOORT:
        raise ApiFout('Kies wat je zoekt.')
    wie = [w for w in re.split(r'[\s,;]+', str(b.get('user') or '')) if w]
    p = {'StartDate': _iso(van), 'EndDate': _iso(tot), 'ResultSize': 1000, 'SessionId': str(uuid.uuid4()), 'SessionCommand': 'ReturnLargeSet',
         'Operations': AUDITSOORT[b['soort']], 'UserIds': wie or None, 'FreeText': str(b.get('tekst') or '').strip() or None}
    rijen: dict[str, dict] = {}
    while len(rijen) < MAX_AUDIT:   # zelfde SessionId = volgende bladzijde
        deel = c.x.run('Search-UnifiedAuditLog', **p)
        erbij = [x for x in (_audit_regel(r) for r in deel if isinstance(r, dict)) if x['id'] not in rijen]
        rijen.update((x['id'], x) for x in erbij)
        if len(deel) < p['ResultSize'] or not erbij:
            break
    uit = None
    if not rijen:   # niets gevonden: staat vastleggen wel aan?
        try:
            uit = (c.x.een('Get-AdminAuditLogConfig') or {}).get('UnifiedAuditLogIngestionEnabled') is False
        except ApiFout as e:
            log.info('auditstand: %s', e)
    return {'items': sorted(rijen.values(), key=lambda x: x['at'], reverse=True), 'vol': len(rijen) >= MAX_AUDIT, 'uit': bool(uit)}
