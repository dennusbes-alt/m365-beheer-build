"""Mapmachtigingen zonder klantaccount (v2.116.6): eigen app 'Justdata mapmachtigingen' in de tenant van de klant.

Microsoft laat GDAP-accounts niet in de inhoud van SharePoint-sites. Met deze app werkt Mapmachtigingen zonder dat iemand van de
klant hoeft in te loggen, nadat een globale beheerder van de klant EENMALIG toestemming geeft (link). Beveiliging:
- Aparte app per klant, alleen in de tenant van die klant (single-tenant), met één recht: SharePoint Sites.FullControl.All
  (nodig om machtigingen te wijzigen; geen Graph-, mail- of gebruikersrechten). De klant ziet hem bij Enterprise-apps en kan hem
  altijd verwijderen of de toestemming intrekken.
- Er wordt NERGENS een geheim opgeslagen. Per werksessie maakt de app in het geheugen een nieuw sleutelpaar met een certificaat
  dat GELDIG_UUR uur geldig is; alleen het openbare deel gaat (via je eigen GDAP-rechten) naar de app-registratie. De privésleutel
  verlaat het geheugen nooit en is weg bij afsluiten. 'Klaar' (of afsluiten van de app) haalt het certificaat direct weg.
- Alleen met een Justdata-login en GDAP-toegang tot de klant (het certificaat zetten gaat met je eigen GDAP-token).
- In de certificaatnaam staat wie de sessie startte (zichtbaar voor de klant in Entra); elke wijziging staat in het app-logboek.
- Openbare certificaten van lopende sessies (geen geheimen) staan gedeeld in 'spm-app-sleutels', zodat sessies van collega's bij
  dezelfde klant elkaar niet wegpoetsen (Graph vervangt bij PATCH alle certificaten van een app tegelijk).
NIET getest met een echte tenant: app-only SharePoint-token met certificaat (moet), toestemming via GDAP (lukt meestal niet: link).
"""
from __future__ import annotations

import atexit
import base64
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
NAAM = 'Justdata mapmachtigingen'
SPO_APP = '00000003-0000-0ff1-ce00-000000000000'   # Office 365 SharePoint Online
ROL = 'Sites.FullControl.All'
GELDIG_UUR = 8
GEDEELD_SLEUTEL = 'spm-app-sleutels'
_SESSIES: dict[str, dict] = {}    # tenant -> {appId, objId, keyId, pem, thumb, end, app (msal), c}
_STATUS: dict[str, tuple] = {}    # tenant -> (tijd, status)
_lk = threading.Lock()


def _mag(c: Ctx) -> bool:
    from .rechten import is_justdata
    return is_justdata(c.staat)


def _spo(c: Ctx) -> tuple[str, str]:
    sp = c.g.all(f"/servicePrincipals?$filter=appId eq '{SPO_APP}'&$select=id,appRoles")
    if not sp:
        raise ApiFout('SharePoint Online is niet gevonden in deze tenant.')
    rol = next((r['id'] for r in sp[0].get('appRoles') or [] if r.get('value') == ROL), None)
    if not rol:
        raise ApiFout(f'Het SharePoint-recht {ROL} is niet gevonden.')
    return sp[0]['id'], rol


def app_zoek(c: Ctx) -> dict | None:
    l = c.g.all(f"/applications?$filter=displayName eq '{NAAM}'&$select=id,appId,displayName,keyCredentials")
    return l[0] if l else None


def _toestemming(c: Ctx, app_id: str) -> bool:
    sp = c.g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
    if not sp:
        return False
    spo, rol = _spo(c)
    return any(a.get('resourceId') == spo and a.get('appRoleId') == rol for a in c.g.all(f"/servicePrincipals/{sp[0]['id']}/appRoleAssignments"))


def toestemmingslink(tid: str, app_id: str) -> str:
    from .h_migapp import toestemmingslink as link
    return link(tid, app_id)


def status(c: Ctx, vers: bool = False) -> dict:
    tid = c.t.id
    m = _STATUS.get(tid)
    if m and not vers and time.time() - m[0] < (300 if m[1].get('consented') else 30):
        st = dict(m[1])
    else:
        app = app_zoek(c)
        st = {'app': bool(app), 'appId': (app or {}).get('appId', ''), 'consented': bool(app) and _toestemming(c, app['appId'])}
        st['consentUrl'] = toestemmingslink(tid, st['appId']) if app else ''
        _STATUS[tid] = (time.time(), dict(st))
    s = _SESSIES.get(tid)
    st['active'] = bool(s and s['end'] > time.time())
    st['end'] = datetime.fromtimestamp(s['end']).strftime('%H:%M') if st['active'] else ''
    st['allowed'] = _mag(c)
    return st


def inrichten(c: Ctx) -> dict:
    """App aanmaken (of aanvullen) en zelf toestemming proberen te geven; lukt dat niet via GDAP, dan de link voor de klant."""
    if not _mag(c):
        raise ApiFout('Alleen met een Justdata-login.')
    spo, rol = _spo(c)
    rra = [{'resourceAppId': SPO_APP, 'resourceAccess': [{'id': rol, 'type': 'Role'}]}]
    app = app_zoek(c)
    if not app:
        app = c.g.post('/applications', {'displayName': NAAM, 'signInAudience': 'AzureADMyOrg', 'web': {'redirectUris': ['https://office.com']},
                                          'requiredResourceAccess': rra,
                                          'notes': 'Justdata beheer: SharePoint-mapmachtigingen beheren zonder klantaccount. Er staat nooit een blijvend '
                                                   'geheim op; certificaten gelden maximaal 8 uur per werksessie. Verwijderen = toegang voor Justdata weg.'})
        c.L(f"App '{NAAM}' aangemaakt in de tenant van de klant (alleen SharePoint {ROL}).")
    else:
        c.g.patch(f"/applications/{app['id']}", {'requiredResourceAccess': rra})   # precies dit ene recht, niets meer
    from .h_migapp import na_aanmaak, sp_maak
    sp_id = sp_maak(c.g, app['appId'])
    if not _toestemming(c, app['appId']):
        try:
            na_aanmaak(lambda: c.g.post(f'/servicePrincipals/{spo}/appRoleAssignedTo', {'principalId': sp_id, 'resourceId': spo, 'appRoleId': rol}))
            c.L('Toestemming voor de app gegeven via GDAP.')
        except ApiFout as e:
            log.info('Mapmachtigingen-app: toestemming via GDAP niet gelukt (%s), link voor de klant', str(e)[:160])
    return status(c, vers=True)


# ---------------------------------------------------------------- certificaat per werksessie (alleen in het geheugen)
def _certificaat(wie: str) -> tuple[str, bytes, str, datetime]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    sleutel = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nu = datetime.now(timezone.utc)
    eind = nu + timedelta(hours=GELDIG_UUR)
    naam = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f'{NAAM} - {wie}'[:64])])
    cert = (x509.CertificateBuilder().subject_name(naam).issuer_name(naam).public_key(sleutel.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(nu - timedelta(minutes=5)).not_valid_after(eind)
            .sign(sleutel, hashes.SHA256()))
    pem = sleutel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return pem, cert.public_bytes(serialization.Encoding.DER), cert.fingerprint(hashes.SHA1()).hex(), eind   # noqa: S303 - x5t-vingerafdruk, eis van Entra


def _gedeeld_lees() -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(GEDEELD_SLEUTEL, 0) or '{}')
    except ValueError:
        return {}


def _gedeeld_schrijf(d: dict) -> None:
    from .h_backup import GEDEELD
    GEDEELD.schrijf_raw(GEDEELD_SLEUTEL, json.dumps(d))


def _zet_sleutels(c: Ctx, app: dict, erbij: dict | None, weg: str = '') -> None:
    """Certificaten van de app = nog geldige sessies (ook van collega's) + eventueel de nieuwe, zonder `weg`. Verlopen gaan eruit."""
    tid = c.t.id
    alles = _gedeeld_lees()
    nu = datetime.now(timezone.utc).isoformat()
    lijst = [k for k in alles.get(tid) or [] if k.get('end', '') > nu and k.get('keyId') != weg]
    if erbij:
        lijst.append(erbij)
    c.g.patch(f"/applications/{app['id']}", {'keyCredentials': [
        {'keyId': k['keyId'], 'type': 'AsymmetricX509Cert', 'usage': 'Verify', 'key': k['key'], 'displayName': k.get('name', NAAM)[:90]} for k in lijst]})
    if lijst:
        alles[tid] = lijst
    else:
        alles.pop(tid, None)
    for t in [t for t, v in alles.items() if not any(k.get('end', '') > nu for k in v)]:
        alles.pop(t, None)
    _gedeeld_schrijf(alles)


def start(c: Ctx) -> dict:
    """Werksessie starten: nieuw certificaat (GELDIG_UUR uur) op de app zetten en wachten tot Microsoft het kent."""
    import msal
    if not _mag(c):
        raise ApiFout('Alleen met een Justdata-login.')
    tid = c.t.id
    with _lk:
        s = _SESSIES.get(tid)
        if s and s['end'] - time.time() > 900:
            return status(c)
        app = app_zoek(c)
        if not app:
            raise ApiFout(f"De app '{NAAM}' bestaat nog niet bij deze klant.")
        if not _toestemming(c, app['appId']):
            raise ApiFout('De klant heeft nog geen toestemming gegeven. Laat een globale beheerder van de klant de toestemmingslink openen.')
        wie = str((c.staat.auth.account or {}).get('username') or 'Justdata')
        pem, der, thumb, eind = _certificaat(wie)
        key_id = str(uuid.uuid4())
        _zet_sleutels(c, app, {'keyId': key_id, 'key': base64.b64encode(der).decode(), 'end': eind.isoformat(), 'by': wie,
                               'name': f"Sessie {wie} {datetime.now():%d-%m %H:%M}"})
        if s:
            try:
                _zet_sleutels(c, app, None, weg=s['keyId'])   # vorige (bijna verlopen) sessie van mij
            except ApiFout:
                pass
        ma = msal.ConfidentialClientApplication(app['appId'], authority=f'https://login.microsoftonline.com/{tid}',
                                                client_credential={'private_key': pem, 'thumbprint': thumb})
        del pem   # alleen nog binnen MSAL in het geheugen
        _SESSIES[tid] = {'appId': app['appId'], 'objId': app['id'], 'keyId': key_id, 'end': eind.timestamp(), 'app': ma, 'c': c, 'memo': {}}
    c.L(f"Mapmachtigingen via de app '{NAAM}' (certificaat tot {eind.astimezone():%H:%M}, alleen in het geheugen).")
    return status(c)


def token(c: Ctx, host: str) -> str | None:
    """App-token voor de SharePoint-host van deze klant, alleen als er een werksessie loopt."""
    s = _SESSIES.get(c.t.id)
    if not s or s['end'] - time.time() < 120:
        return None
    host = host.rstrip('/')
    m = s['memo'].get(host)
    if m and m[1] - time.time() > 300:
        return m[0]
    laatste = ''
    for poging in range(12):   # een nieuw certificaat is soms pas na een halve minuut bekend (AADSTS700027)
        res = s['app'].acquire_token_for_client([host + '/.default'])
        if 'access_token' in res:
            s['memo'][host] = (res['access_token'], time.time() + int(res.get('expires_in') or 3600))
            return res['access_token']
        laatste = str(res.get('error_description') or res.get('error') or '')[:220]
        if not any(x in laatste for x in ('AADSTS700027', 'AADSTS7000215', 'AADSTS700016', 'AADSTS90002')):
            break
        time.sleep(min(10, 2 + poging))
    raise ApiFout(f"Aanmelden met de app '{NAAM}' lukte niet: {laatste}")


def stop(c: Ctx) -> bool:
    """Werksessie beëindigen: certificaat direct van de app halen en de sleutel uit het geheugen."""
    s = _SESSIES.pop(c.t.id, None)
    if not s:
        return False
    try:
        _zet_sleutels(c, {'id': s['objId']}, None, weg=s['keyId'])
    except Exception as e:  # noqa: BLE001 - het certificaat verloopt hoe dan ook binnen GELDIG_UUR uur
        log.info('Mapmachtigingen-app: certificaat weghalen niet gelukt: %s', str(e)[:160])
    c.L(f"Sessie met de app '{NAAM}' beëindigd; het certificaat is weggehaald.")
    return True


@atexit.register
def _bij_afsluiten() -> None:
    for tid in list(_SESSIES):
        s = _SESSIES.get(tid) or {}
        try:
            stop(s['c'])
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- acties
@api('spm.app.status')
def spm_app_status(c: Ctx, b: dict) -> dict:
    if not _mag(c):
        return {'allowed': False}
    return status(c, vers=bool(b.get('fresh')))


@api('spm.app.inrichten')
def spm_app_inrichten(c: Ctx, b: dict) -> dict:
    return inrichten(c)


@api('spm.app.start')
def spm_app_start(c: Ctx, b: dict) -> dict:
    return start(c)


@api('spm.app.stop')
def spm_app_stop(c: Ctx, b: dict) -> dict:
    stop(c)
    return status(c)


@api('spm.app.weg')
def spm_app_weg(c: Ctx, b: dict) -> dict:
    if not _mag(c):
        raise ApiFout('Alleen met een Justdata-login.')
    stop(c)
    app = app_zoek(c)
    if app:
        c.g.delete(f"/applications/{app['id']}")
        c.L(f"App '{NAAM}' verwijderd uit de tenant van de klant.")
    alles = _gedeeld_lees()
    if alles.pop(c.t.id, None) is not None:
        _gedeeld_schrijf(alles)
    _STATUS.pop(c.t.id, None)
    return status(c, vers=True)
