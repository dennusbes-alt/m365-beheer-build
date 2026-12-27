"""Mac-beheer: de koppeling tussen Apple en Intune (v2.165, 'mstd.'). Hoort bij h_macstandaard.py.

1. Apple-certificaat (APNs): zonder dit kan Intune geen enkele Mac beheren. De app haalt de aanvraag op en levert het certificaat in; het
   inloggen op identity.apple.com doet de collega zelf. Een jaar geldig. Verlengen MOET met dezelfde Apple-account: een certificaat met een
   ander onderwerp (topic) maakt alle Macs los van Intune, dus dat weigert de app.
2. Apple Business (ADE): nieuwe Macs melden zich bij de eerste keer aanzetten vanzelf bij Intune. De app maakt de koppeling en de openbare
   sleutel, de collega zet die in business.apple.com en levert de token in. Ook een jaar geldig.
- De toestemming om gegevens met Apple te delen geeft de collega zelf (vinkje, `consent`), nooit stil.
- Tokens en certificaten staan nooit in het logboek en worden niet bewaard; de aanvraag en de openbare sleutel komen in Downloads.
NIET getest met een echte klant: vooral de vorm van depToken (tekst van het .p7m-bestand, anders base64) wordt pas in de praktijk bevestigd.
"""
from __future__ import annotations

import base64
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from .clients import ApiFout, parallel
from .context import Ctx, api
from .h_intune import BETA, _probeer

log = logging.getLogger('m365beheer')
G = '#microsoft.graph.'
APNS = '/deviceManagement/applePushNotificationCertificate'
AKKOORD = BETA + '/deviceManagement/dataSharingConsents/appleMDMPushCertificate'
ADE = BETA + '/deviceManagement/depOnboardingSettings'
BIJTIJDS = 30   # zoveel dagen vooraf waarschuwen
_MAIL = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')


# ---------------------------------------------------------------- lezen
def dagen(iso) -> int | None:
    try:
        d = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError:
        return None
    if d.year < 2000:   # Microsoft geeft 0001-01-01 als er niets is
        return None
    return (d.replace(tzinfo=d.tzinfo or timezone.utc) - datetime.now(timezone.utc)).days


def _cert(c: Ctx) -> dict:
    try:
        return c.g.get(APNS) or {}
    except ApiFout as e:
        if e.status == 404:   # nog nooit een certificaat gehad
            return {}
        raise


def _ade(c: Ctx) -> list[dict]:
    uit = []
    for t in c.g.all(ADE):
        r = parallel({'prof': lambda i=t['id']: c.g.all(f'{ADE}/{i}/enrollmentProfiles'), 'std': lambda i=t['id']: c.g.get(f'{ADE}/{i}/defaultMacOsEnrollmentProfile')})
        uit.append({**t, 'profielen': r['prof'] if isinstance(r['prof'], list) else [], 'standaard': (r['std'] if isinstance(r['std'], dict) else {}).get('id') or ''})
    return uit


def lezen(c: Ctx) -> dict:
    """De drie bronnen voor parallel()."""
    return {'cert': lambda: _cert(c), 'ade': lambda: _ade(c), 'akkoord': lambda: c.g.get(AKKOORD)}


def cert_beeld(f: dict) -> dict:
    x = f.get('cert') or {}
    d = dagen(x.get('expirationDateTime'))
    s = 'onbekend' if 'cert' in f['fouten'] else 'mist' if d is None else 'verlopen' if d < 0 else 'bijna' if d <= BIJTIJDS else 'ok'
    return {'state': s, 'appleId': x.get('appleIdentifier') or '', 'expires': x.get('expirationDateTime') if d is not None else '', 'days': d,
            'consent': bool((f.get('akkoord') or {}).get('granted')) or s in ('ok', 'bijna', 'verlopen'), 'error': f['fouten'].get('cert') or ''}


def ade_beeld(t: dict) -> dict:
    d = dagen(t.get('tokenExpirationDateTime'))
    s = 'wacht' if d is None else 'verlopen' if d < 0 else 'bijna' if d <= BIJTIJDS else 'ok'
    gesynct = t.get('lastSuccessfulSyncDateTime')
    return {'id': t['id'], 'name': t.get('tokenName') or 'Apple Business', 'state': s, 'appleId': t.get('appleIdentifier') or '', 'expires': t.get('tokenExpirationDateTime') if d is not None else '', 'days': d,
            'devices': t.get('syncedDeviceCount') or 0, 'synced': gesynct if dagen(gesynct) is not None else '', 'error': t.get('lastSyncErrorCode') or 0}


# ---------------------------------------------------------------- hulpjes
def _opslaan(naam: str, data: bytes) -> str:
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    stam, _, ext = naam.rpartition('.')
    pad, n = map_ / naam, 1
    while pad.exists():
        n += 1
        pad = map_ / f'{stam} ({n}).{ext}'
    pad.write_bytes(data)
    return str(pad)


def _bestand(c: Ctx, wat: str, ext: str) -> str:
    klant = re.sub(r'[^\w -]', '', str(c.t.naam or 'klant')).strip()[:50] or 'klant'
    return f'{wat} {klant} {datetime.now():%Y-%m-%d}.{ext}'


def _appleid(b: dict) -> str:
    w = str(b.get('appleId') or '').strip()
    if not _MAIL.fullmatch(w):
        raise ApiFout('Vul het e-mailadres in van de Apple-account waarmee je bent ingelogd.')
    return w


def _waarde(r) -> str:
    return str((r.get('value') if isinstance(r, dict) else r) or '')


def onderwerp(pem: str) -> str:
    """Het topic van een APNs-certificaat (com.apple.mgmt.External.…); hieraan herkennen Macs hun beheer."""
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    try:
        x = x509.load_pem_x509_certificate(pem.encode('ascii'))
    except (ValueError, UnicodeEncodeError) as e:
        raise ApiFout('Dit is geen certificaat van Apple. Kies het .pem-bestand dat je op identity.apple.com hebt gedownload.') from e
    if dagen(x.not_valid_after_utc.isoformat()) < 0:
        raise ApiFout('Dit certificaat is al verlopen. Download op identity.apple.com het nieuwe.')
    u = x.subject.get_attributes_for_oid(NameOID.USER_ID)
    t = str(u[0].value) if u else ''
    if not t.startswith('com.apple.mgmt.'):
        raise ApiFout('Dit is wel een certificaat, maar niet het beheercertificaat van Apple. Kies het .pem-bestand van identity.apple.com.')
    return t


def sleutel_pem(w: str) -> bytes:
    """Openbare sleutel voor Apple Business als .pem, of Microsoft hem nu als pem, als base64 van een pem of als kale base64 geeft."""
    w = w.strip()
    if 'BEGIN' in w:
        return w.encode('ascii')
    ruw = base64.b64decode(re.sub(r'\s', '', w))
    if b'BEGIN' in ruw[:60]:
        return ruw
    from cryptography import x509
    try:
        x509.load_der_x509_certificate(ruw)
        soort = 'CERTIFICATE'
    except ValueError:
        soort = 'PUBLIC KEY'
    kaal = base64.b64encode(ruw).decode('ascii')
    return '\n'.join([f'-----BEGIN {soort}-----', *[kaal[i:i + 64] for i in range(0, len(kaal), 64)], f'-----END {soort}-----', '']).encode('ascii')


# ---------------------------------------------------------------- Apple-certificaat
@api('mstd.cert.csr')
def cert_csr(c: Ctx, b: dict) -> dict:
    """{consent}: aanvraagbestand voor identity.apple.com in Downloads. De eerste keer moet de collega akkoord geven voor het delen van gegevens met Apple."""
    def doe() -> str:
        if not (c.g.get(AKKOORD) or {}).get('granted'):
            if not b.get('consent'):
                raise ApiFout('Geef eerst akkoord voor het delen van gegevens met Apple.')
            c.g.post(AKKOORD + '/consentToDataSharing')
            c.L('Akkoord gegeven voor het delen van apparaatgegevens met Apple (nodig om Macs te beheren).')
        return _waarde(c.g.get(APNS + '/downloadApplePushNotificationCertificateSigningRequest'))
    csr = _probeer(c, doe)
    if not csr:
        raise ApiFout('Microsoft gaf geen aanvraagbestand. Probeer het over een paar minuten opnieuw.')
    pad = _opslaan(_bestand(c, 'Apple-aanvraag Intune', 'csr'), csr.encode('utf-8'))
    c.L('Aanvraagbestand voor het Apple-certificaat gemaakt.')
    return {'path': pad}


@api('mstd.cert.zet')
def cert_zet(c: Ctx, b: dict) -> dict:
    """{appleId, pem}: het certificaat van Apple in Intune zetten (nieuw of verlengd)."""
    wie, pem = _appleid(b), str(b.get('pem') or '').strip()
    topic = onderwerp(pem)

    def doe() -> None:
        nu = _cert(c)
        oud = str(nu.get('topicIdentifier') or '')
        if oud and dagen(nu.get('expirationDateTime')) is not None and oud != topic:
            in_beheer = c.g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'macOS' or operatingSystem eq 'iOS'&$select=id&$top=100")
            if in_beheer:
                raise ApiFout('Dit certificaat hoort bij een andere Apple-account dan het huidige' + (f" ({nu['appleIdentifier']})" if nu.get('appleIdentifier') else '')
                              + f'. Daarmee raken {len(in_beheer)} Apple-apparaten hun beheer kwijt. Log op identity.apple.com in met de oude account en kies daar Renew.')
        c.g.patch(APNS, {'@odata.type': G + 'applePushNotificationCertificate', 'appleIdentifier': wie, 'certificate': pem})
    _probeer(c, doe)
    c.t.weg('mstd.stand')
    c.L(f'Apple-certificaat ingesteld in Intune (Apple-account {wie}).')
    return {}


# ---------------------------------------------------------------- Apple Business
def _token(c: Ctx, tid: str) -> dict:
    t = next((x for x in c.g.all(ADE) if x['id'] == tid), None)
    if not t:
        raise ApiFout('Deze koppeling met Apple Business bestaat niet meer. Vernieuw het scherm.')
    return t


@api('mstd.ade.start')
def ade_start(c: Ctx, b: dict) -> dict:
    """{id?, appleId, consent}: koppeling klaarzetten en de openbare sleutel voor business.apple.com in Downloads."""
    def doe() -> tuple[str, str]:
        tid = str(b.get('id') or '')
        if tid:
            _token(c, tid)
        else:
            wie = _appleid(b)
            if not b.get('consent'):
                raise ApiFout('Geef eerst akkoord voor het delen van gegevens met Apple.')
            half = next((x for x in c.g.all(ADE) if dagen(x.get('tokenExpirationDateTime')) is None), None)   # eerder begonnen en niet afgemaakt
            tid = half['id'] if half else c.g.post(ADE, {'@odata.type': G + 'depOnboardingSetting', 'appleIdentifier': wie, 'tokenName': 'Justdata - Apple Business', 'tokenType': 'dep',
                                                         'dataSharingConsentGranted': True, 'roleScopeTagIds': ['0']})['id']
        w = ''
        try:
            w = _waarde(c.g.get(f'{ADE}/{tid}/getEncryptionPublicKey'))
        except ApiFout as e:
            if e.status not in (400, 404, 500):
                raise
        return tid, w or _waarde(c.g.post(f'{ADE}/{tid}/generateEncryptionPublicKey'))
    tid, w = _probeer(c, doe)
    if not w:
        raise ApiFout('Microsoft gaf geen sleutel. Probeer het over een paar minuten opnieuw.')
    pad = _opslaan(_bestand(c, 'Intune-sleutel voor Apple Business', 'pem'), sleutel_pem(w))
    c.t.weg('mstd.stand')
    c.L('Koppeling met Apple Business klaargezet.')
    return {'id': tid, 'path': pad}


@api('mstd.ade.token')
def ade_token(c: Ctx, b: dict) -> dict:
    """{id, appleId, token: inhoud van het .p7m-bestand}: koppeling afmaken of verlengen, daarna direct de eerste keer ophalen."""
    tid, wie, tekst = str(b.get('id') or ''), _appleid(b), str(b.get('token') or '')
    if 'pkcs7' not in tekst.lower() and not re.match(r'\s*(-----BEGIN|MI[A-Za-z0-9+/])', tekst):
        raise ApiFout('Dit is niet de token van Apple Business. Kies het .p7m-bestand dat je daar hebt gedownload.')
    if len(tekst) > 200_000:
        raise ApiFout('Dit bestand is te groot om de token van Apple te zijn.')

    def doe() -> None:
        _token(c, tid)
        try:
            c.g.post(f'{ADE}/{tid}/uploadDepToken', {'appleId': wie, 'depToken': tekst})
        except ApiFout as e:
            if e.status not in (400, 500):
                raise
            log.info('Apple Business: token als tekst geweigerd (%s), nu als base64', str(e)[:160])
            try:
                c.g.post(f'{ADE}/{tid}/uploadDepToken', {'appleId': wie, 'depToken': base64.b64encode(tekst.encode('utf-8')).decode('ascii')})
            except ApiFout as e2:
                raise ApiFout('Microsoft neemt deze token niet aan. Hoort hij bij de sleutel die je net in Apple Business hebt gezet? Download daar anders een nieuwe token. Melding: '
                              + str(e2)[:200], e2.status) from e2
    _probeer(c, doe)
    c.L('Token van Apple Business ingesteld in Intune.')
    try:
        c.g.post(f'{ADE}/{tid}/syncWithAppleDeviceEnrollmentProgram')
    except ApiFout as e:   # Intune haalt ze anders binnen een dag zelf op
        log.info('Apple Business: eerste keer ophalen lukte nog niet: %s', str(e)[:160])
    c.t.weg('mstd.stand')
    return {}


@api('mstd.ade.sync')
def ade_sync(c: Ctx, b: dict) -> dict:
    """{id}: Macs uit Apple Business ophalen (Apple staat dit eens per kwartier toe)."""
    try:
        _probeer(c, lambda: c.g.post(f"{ADE}/{_token(c, str(b.get('id') or ''))['id']}/syncWithAppleDeviceEnrollmentProgram"))
    except ApiFout as e:
        if e.status in (400, 409, 429):
            raise ApiFout('Er is net al opgehaald. Apple staat dit eens per kwartier toe.', e.status) from e
        raise
    c.t.weg('mstd.stand')
    c.L('Macs ophalen uit Apple Business gestart.')
    return {}
