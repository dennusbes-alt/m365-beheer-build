"""Bewerkprinter voor labels (v2.169, 'prt.bw.', Microsoft 365 > Apparaten > Printers > Bewerkprinter).

Loftware Designer geeft op een ARM-laptop een A4-vel in plaats van een etiket, omdat er voor de echte labelprinter geen ARM-driver is. Een printer die niets
afdrukt (ALLEEN_BEWERKEN, TSC-driver van Loftware, poort NUL:) met het juiste etiketformaat lost dat op. De collega vinkt gebruikers aan; Intune zet hem neer.

Wat de app in Intune zet:
- een Win32-app 'Justdata - Bewerkprinter' met server/datto/Bewerkprinter.ps1 en de driver-zip, alleen voor ARM64 (Intel/AMD = niet van toepassing);
- twee groepen met gebruikers: verplicht installeren (aangevinkt) en weghalen (uitgevinkt nadat hij was aangevinkt).
De keuzes staan als regel in de notities van de app: Intune is de enige opslag. De driver is van Loftware en zit dus niet in deze app of de bouwrepo:
de collega kiest de zip een keer per klant, daarna staat hij in Intune.

De printer geldt voor de hele laptop. Alles loopt via Microsofts eigen volgorde voor Win32-apps (mggraph-intune-samples, Win32_Application_Add.ps1).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import sys
import time
import zipfile
from pathlib import Path

import requests

from . import h_klantstandaard as K, h_printbeheer as P, klussen
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api
from .h_intune import BETA, _probeer

log = logging.getLogger('m365beheer')
G = '#microsoft.graph.'
APPS = BETA + '/deviceAppManagement/mobileApps'
RAPPORT = BETA + '/deviceManagement/reports/'
NAAM = 'Justdata - Bewerkprinter'
JA, NEE = 'Justdata - Bewerkprinter', 'Justdata - Bewerkprinter weghalen'
PRINTER, MODEL = 'ALLEEN_BEWERKEN', 'TSC TE310'
MERK = 'jd-bewerkprinter:'
SETUP, ZIP, PAKKET = 'Bewerkprinter.ps1', 'tsc-driver.zip', 'IntunePackage.intunewin'
REV = 1   # ophogen als Bewerkprinter.ps1 op de laptop iets anders doet: het scherm biedt dan Bijwerken aan
UITLEG = 'Gemaakt door Justdata beheer. Printer om labels te bewerken op ARM-laptops; drukt niets af.'
MB = 1024 * 1024
MAX_ZIP = 300 * MB
BLOK = 4 * MB
# exitcode van Bewerkprinter.ps1 -> wat er mis is
CODES = {71: 'Deze computer heeft geen ARM-processor.', 72: 'Het driverbestand is niet goed. Zet de driver opnieuw klaar.', 73: 'Windows weigerde de driver.',
         74: 'De driver staat erop, maar de printer aanmaken lukte niet.', 75: 'De printer staat er, maar het etiketformaat is niet goed ingesteld. Gebruik hem nog niet.', 76: 'De printer weghalen lukte niet.'}
STAAT = {1: 'installed', 2: 'failed', 3: 'notinstalled', 4: 'uninstallfailed', 5: 'pendinginstall', 99: 'unknown', -1: 'notapplicable'}


# ---------------------------------------------------------------- het pakket (pure functies)
def maat(b: dict) -> tuple[int, int]:
    try:
        w, h = int(b.get('width')), int(b.get('height'))
    except (TypeError, ValueError):
        raise ApiFout('Vul de breedte en hoogte van het etiket in, in hele millimeters.') from None
    if not (10 <= w <= 300 and 10 <= h <= 1000):
        raise ApiFout('Dat formaat klopt niet: de breedte is 10 tot 300 mm en de hoogte 10 tot 1000 mm.')
    return w, h


def versie(w: int, h: int) -> str:
    return f'{w}x{h}-r{REV}'


def arm_drivers(inf: bytes) -> list[str]:
    """Drivernamen uit de ARM64-secties van een INF-bestand (zelfde regels als het script op de laptop)."""
    t = inf.decode('utf-16') if inf[:2] in (b'\xff\xfe', b'\xfe\xff') else inf.decode('utf-8-sig', 'replace')
    teksten = {m[1].lower(): m[2] for m in re.finditer(r'(?m)^\s*([^\s=";%]+)\s*=\s*"([^"]*)"', t)}
    uit, aan = set(), False
    for r in t.splitlines():
        if m := re.match(r'\s*\[(.+?)\]', r):
            aan = '.ntarm64' in m[1].lower()
        elif aan and (m := re.match(r'\s*(?:"([^"]+)"|%([^%]+)%)\s*=', r)):
            uit.add(m[1] or teksten.get(m[2].lower(), ''))
    return sorted(uit - {''})


def keur_zip(data: bytes) -> str:
    """Zit de ARM-driver erin? Geeft de driverversie terug."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            namen = z.namelist()
            for n in (x for x in namen if x.lower().endswith('.inf')):
                inf = z.read(n)
                if not any(MODEL.lower() in d.lower() for d in arm_drivers(inf)):
                    continue
                if not any(x.lower().endswith('.cat') for x in namen):
                    raise ApiFout('In deze zip ontbreekt het handtekeningbestand (.cat) van de driver. Zip de hele uitgepakte map.')
                m = re.search(rb'(?im)^\s*DriverVer\s*=\s*[^,\r\n]*,\s*([\d.]+)', inf.replace(b'\0', b''))
                return m[1].decode() if m else ''
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, UnicodeError):
        raise ApiFout('Dit is geen geldig zipbestand.') from None
    raise ApiFout(f"In deze zip zit geen ARM-driver voor de {MODEL}. Kies de zip met de TSC-driver van Loftware (de map waarin TSC.inf staat).")


def _script() -> bytes:
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    try:
        return (basis / SETUP).read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    except OSError as e:
        raise ApiFout('Het installatiescript ontbreekt in deze versie van de app; werk de app bij.') from e


def pak_in(script: bytes, driver: bytes) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr(SETUP, script, zipfile.ZIP_DEFLATED)
        z.writestr(ZIP, driver, zipfile.ZIP_STORED)   # is al ingepakt
    return b.getvalue()


def versleutel(data: bytes) -> tuple[bytes, dict]:
    """Zoals de Win32 Content Prep Tool: HMAC-SHA256 (32) + IV (16) + AES-256-CBC. De HMAC gaat over IV + versleutelde inhoud."""
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    sleutel, mac_sleutel, iv = os.urandom(32), os.urandom(32), os.urandom(16)
    vul, enc = padding.PKCS7(128).padder(), Cipher(algorithms.AES(sleutel), modes.CBC(iv)).encryptor()
    lijf = iv + enc.update(vul.update(data) + vul.finalize()) + enc.finalize()
    mac = hmac.new(mac_sleutel, lijf, hashlib.sha256).digest()
    b64 = lambda x: base64.b64encode(x).decode('ascii')   # noqa: E731
    return mac + lijf, {'@odata.type': 'microsoft.graph.fileEncryptionInfo', 'encryptionKey': b64(sleutel), 'macKey': b64(mac_sleutel), 'initializationVector': b64(iv), 'mac': b64(mac),
                        'profileIdentifier': 'ProfileVersion1', 'fileDigest': b64(hashlib.sha256(data).digest()), 'fileDigestAlgorithm': 'SHA256'}


def app_velden(w: int, h: int, spec: dict) -> dict:
    """Wat bij een ander formaat verandert: de opdracht en de detectie. Klopt de detectie niet meer, dan voert Intune de opdracht opnieuw uit."""
    regel = lambda pad, naam, soort, op, waarde: {'@odata.type': G + 'win32LobAppRegistryRule', 'ruleType': 'detection', 'check32BitOn64System': False, 'keyPath': pad,   # noqa: E731
                                                  'valueName': naam, 'operationType': soort, 'operator': op, 'comparisonValue': waarde}
    ps = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File {SETUP}'
    return {'@odata.type': G + 'win32LobApp', 'installCommandLine': f'{ps} -Breedte {w} -Hoogte {h} -Versie {versie(w, h)}', 'uninstallCommandLine': ps + ' -Weg',
            'rules': [regel('HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\Print\\Printers\\' + PRINTER, None, 'exists', 'notConfigured', None),
                      regel('HKEY_LOCAL_MACHINE\\SOFTWARE\\Justdata\\Bewerkprinter', 'Versie', 'string', 'equal', versie(w, h))],
            'notes': MERK + json.dumps({**spec, 'w': w, 'h': h, 'r': REV}, separators=(',', ':'))}


def app_body(w: int, h: int, spec: dict) -> dict:
    return {**app_velden(w, h, spec), 'displayName': NAAM, 'description': UITLEG, 'publisher': 'Justdata', 'developer': '', 'owner': '', 'isFeatured': False, 'fileName': PAKKET, 'setupFilePath': SETUP,
            'allowedArchitectures': 'arm64', 'applicableArchitectures': 'none', 'minimumSupportedOperatingSystem': {'v10_1607': True},
            'installExperience': {'runAsAccount': 'system', 'deviceRestartBehavior': 'suppress'},
            'returnCodes': [{'returnCode': c, 'type': t} for c, t in ((0, 'success'), (1707, 'success'), (3010, 'softReboot'), (1641, 'hardReboot'), (1618, 'retry'))]}


def lees_spec(app: dict) -> dict | None:
    t = str((app or {}).get('notes') or '')
    if not t.startswith(MERK):
        return None
    try:
        s = json.loads(t[len(MERK):])
        return {'w': int(s['w']), 'h': int(s['h']), 'r': int(s.get('r') or 0), 'drv': str(s.get('drv') or ''), 'ja': str(s.get('ja') or ''), 'nee': str(s.get('nee') or '')}
    except (ValueError, KeyError, TypeError):
        return None


# ---------------------------------------------------------------- uploaden
def _wacht(c: Ctx, pad: str, stap: str, slaap=time.sleep) -> dict:
    """Wachten tot Intune een stap van de upload heeft verwerkt."""
    for n in range(120):
        f = c.g.get(pad)
        s = str(f.get('uploadState') or '')
        if s.lower() == (stap + 'Success').lower():
            return f
        if s and s.lower() != (stap + 'Pending').lower() and re.search('failed|timedout|^error$', s, re.I):
            raise ApiFout(f'Intune kon het pakket niet verwerken ({s}). Probeer het opnieuw.')
        slaap(1 if n < 20 else 3)
    raise ApiFout('Intune is te lang bezig met het pakket. Probeer het later opnieuw.')


def _put(sessie, url: str, data: bytes, kop: dict, slaap=time.sleep) -> int:
    """Naar de opslag van Microsoft. Het adres is zelf een sleutel: nooit in een melding of het logboek."""
    code = 0
    for n in range(5):
        try:
            code = sessie.put(url, data=data, headers=kop, timeout=180).status_code
        except requests.exceptions.RequestException as e:
            log.info('Bewerkprinter: upload onderbroken (%s), opnieuw', type(e).__name__)
            code = 0
        if code in (200, 201) or code == 403:
            return code
        slaap(2 ** n)
    raise ApiFout('Uploaden naar Microsoft lukte niet' + (f' (code {code})' if code else ': de verbinding viel weg') + '. Probeer het opnieuw.')


def _upload(c: Ctx, pad: str, data: bytes, slaap=time.sleep) -> None:
    url, ids = _wacht(c, pad, 'azureStorageUriRequest', slaap)['azureStorageUri'], []
    vers = time.monotonic()
    with requests.Session() as s:
        def stuur(achter: str, blok: bytes, kop: dict) -> None:
            nonlocal url, vers
            for poging in range(3):
                if poging or time.monotonic() - vers > 420:   # het uploadadres is kort geldig: op tijd verlengen
                    c.g.post(pad + '/renewUpload', {})
                    url, vers = _wacht(c, pad, 'azureStorageUriRenewal', slaap)['azureStorageUri'], time.monotonic()
                if _put(s, url + achter, blok, kop, slaap) != 403:
                    return
            raise ApiFout('Microsoft weigerde de upload van het pakket. Probeer het opnieuw.')
        n = max(1, -(-len(data) // BLOK))
        for i in range(n):
            ids.append(base64.b64encode(b'%04d' % i).decode('ascii'))
            stuur('&comp=block&blockid=' + requests.utils.quote(ids[-1], safe=''), data[i * BLOK:(i + 1) * BLOK], {'x-ms-blob-type': 'BlockBlob', 'Content-Type': 'application/octet-stream'})
            klussen.stap(c, f'Uploaden naar Intune ({min(len(data), (i + 1) * BLOK) // MB} van {max(1, len(data) // MB)} MB)', 0.15 + 0.6 * (i + 1) / n)
        xml = '<?xml version="1.0" encoding="utf-8"?><BlockList>' + ''.join(f'<Latest>{i}</Latest>' for i in ids) + '</BlockList>'
        stuur('&comp=blocklist', xml.encode('utf-8'), {'Content-Type': 'text/plain'})


def _inhoud(c: Ctx, aid: str, pakket: bytes) -> str:
    """Het pakket als nieuwe inhoud bij de app zetten. Geeft het nummer van de inhoud terug."""
    basis = f'{APPS}/{aid}/microsoft.graph.win32LobApp/contentVersions'
    data, sleutels = versleutel(pakket)
    cv = c.g.post(basis, {})['id']
    f = c.g.post(f'{basis}/{cv}/files', {'@odata.type': G + 'mobileAppContentFile', 'name': PAKKET, 'size': len(pakket), 'sizeEncrypted': len(data), 'manifest': None, 'isDependency': False})
    pad = f"{basis}/{cv}/files/{f['id']}"
    _upload(c, pad, data)
    klussen.stap(c, 'Microsoft controleert het pakket', 0.8)
    c.g.post(pad + '/commit', {'fileEncryptionInfo': sleutels})
    _wacht(c, pad, 'commitFile')
    return str(cv)


# ---------------------------------------------------------------- lezen
def _app(c: Ctx) -> dict | None:
    """De app van deze klant, herkend aan onze regel in de notities."""
    for a in c.g.all(f"{APPS}?$filter=displayName eq '{NAAM}'"):
        a = a if 'notes' in a else c.g.get(f"{APPS}/{a['id']}")
        if lees_spec(a):
            return a
    return None


def _groepen(c: Ctx, spec: dict) -> dict:
    """{'ja': id, 'nee': id}: het bewaarde ID, anders op naam."""
    er = P._bestaande_ids(c, [spec['ja'], spec['nee']]) if spec['ja'] or spec['nee'] else set()
    return {k: spec[k] if spec[k] in er else next(iter(P._groep_op_naam(c, n)), '') for k, n in (('ja', JA), ('nee', NEE))}


def _leden(c: Ctx, gid: str) -> dict:
    if not gid:
        return {}
    try:
        return {x['id']: x for x in P._groep_leden(c, gid) if x['type'] == 'user'}
    except ApiFout as e:
        if e.status != 404:
            raise
        return {}   # net gemaakt: Entra kent de groep nog niet overal


def _laptops(c: Ctx) -> list[dict]:
    """Windows-computers met hun processor en wie erop werkt. Wat de lijst niet geeft, per computer vragen (kwartier onthouden)."""
    lijst = BETA + "/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,userId,lastSyncDateTime,processorArchitecture"
    try:
        dev = c.g.all(lijst + ',usersLoggedOn')
    except ApiFout as e:
        if e.status != 400:
            raise
        dev = c.g.all(lijst)
    onbekend = lambda d: str(d.get('processorArchitecture') or 'unknown').lower() == 'unknown'   # noqa: E731
    leeg = [d['id'] for d in dev if onbekend(d) or not d.get('usersLoggedOn')][:400]

    def ophalen() -> dict:
        r = parallel({i: (lambda i=i: c.g.get(f'{BETA}/deviceManagement/managedDevices/{i}?$select=id,processorArchitecture,usersLoggedOn')) for i in leeg})
        return {i: x for i, x in r.items() if not isinstance(x, Exception)}
    los = c.t.cache('bwp.los', ophalen, 900) if leeg else {}
    for d in dev:
        x = los.get(d['id']) or {}
        d['cpu'] = {'arm64': 'arm', 'x64': 'intel', 'x86': 'intel', 'arm': 'intel'}.get(str((x if onbekend(d) else d).get('processorArchitecture') or '').lower(), '')
        d['wie'] = wie_werkt(d.get('userId') or '', d.get('usersLoggedOn') or x.get('usersLoggedOn') or [])
    return dev


def wie_werkt(ingeschreven: str, aanmeldingen: list) -> list[str]:
    """Pure functie: gebruikers van een laptop, wie er het laatst inlogde voorop. Het account waarmee de laptop is ingeschreven (Intune: 'primaire gebruiker')
    is vaak een inschrijfaccount van de beheerder, en zegt dus niets over wie erop werkt. Intune zet de printer neer voor wie inlogt."""
    op = sorted((x for x in aanmeldingen if x.get('userId')), key=lambda x: str(x.get('lastLogOnDateTime') or ''), reverse=True)
    return list(dict.fromkeys([x['userId'] for x in op] + ([ingeschreven] if ingeschreven else [])))


def lees_rapport(r: dict) -> dict:
    """{device-ID: {state, code}} uit een Intune-rapport (kolomnamen in Schema, rijen in Values)."""
    kol = [str(x.get('Column') or x.get('column') or '') if isinstance(x, dict) else str(x) for x in r.get('Schema') or r.get('schema') or []]
    uit, van = {}, {}
    for rij in r.get('Values') or r.get('values') or []:
        x = dict(zip(kol, rij))
        did = str(x.get('DeviceId') or '').lower()
        ruw = x.get('InstallState', x.get('AppInstallState'))
        try:
            s = STAAT.get(int(ruw), 'unknown')
        except (TypeError, ValueError):
            s = re.sub(r'[^a-z]', '', str(ruw or '').lower())
        try:
            code = int(x.get('ErrorCode') or 0)
        except (TypeError, ValueError):
            code = 0
        op = str(x.get('LastModifiedDateTime') or '')
        if did and op >= van.get(did, ''):   # een laptop kan per gebruiker een regel hebben: de nieuwste telt
            uit[did], van[did] = {'state': s, 'code': code}, op
    return uit


def _rapport(c: Ctx, aid: str) -> dict:
    """Per laptop of de printer erop staat. Microsoft hernoemde deze opvraging; de oude naam als terugval."""
    fout = None
    for naam in ('microsoft.graph.retrieveDeviceAppInstallationStatusReport', 'getDeviceInstallStatusReport'):
        try:
            uit = {}
            for blad in range(40):
                r = c.g.post(RAPPORT + naam, {'filter': f"(ApplicationId eq '{aid}')", 'top': 50, 'skip': blad * 50})
                uit |= lees_rapport(r)
                if len(r.get('Values') or r.get('values') or []) < 50:
                    break
            return uit
        except ApiFout as e:
            if e.status not in (400, 404):
                raise
            fout = fout or e
    raise fout


def uitleg_code(code: int) -> str:
    """Intune meldt de exitcode zelf of als 0x8007xxxx."""
    kaal = code & 0xFFFF if (code & 0xFFFFFFFF) >> 16 == 0x8007 else code
    return CODES.get(kaal) or (f'Installeren lukte niet (code 0x{code & 0xFFFFFFFF:08X}).' if code else 'Installeren lukte niet.')


def laptop_stand(d: dict, aan: bool, weg: bool, r: dict | None) -> dict:
    """Pure functie: wat is er met de printer op deze laptop?"""
    s, code = (r or {}).get('state') or '', (r or {}).get('code') or 0
    k, t = '', ''
    if aan:
        if s == 'installed':
            k, t = 'ok', 'Printer staat klaar'
        elif s in ('failed', 'uninstallfailed') and d['cpu'] != 'intel':
            k, t = 'fout', uitleg_code(code)
        elif d['cpu'] == 'intel' or s == 'notapplicable':
            k, t = 'nvt', 'Niet nodig: geen ARM-laptop'
        else:
            k, t = 'wacht', 'Wacht op de laptop'
    elif weg and d['cpu'] != 'intel':
        if s == 'uninstallfailed':
            k, t = 'fout', uitleg_code(code or 76)
        elif s in ('installed', 'pendinginstall'):
            k, t = 'wacht', 'Wordt weggehaald'
        elif s == 'notinstalled':
            k, t = 'weg', 'Weggehaald'
    return {'id': d['id'], 'name': d.get('deviceName') or '', 'cpu': d['cpu'], 'seen': d.get('lastSyncDateTime') or '', 'state': k, 'text': t}


def _stand(c: Ctx) -> dict:
    r = parallel({'sku': lambda: c.g.all('/subscribedSkus'), 'app': lambda: _app(c), 'dev': lambda: _laptops(c),
                  'users': lambda: c.g.all('/users?$filter=accountEnabled eq true&$select=id,displayName,userPrincipalName,userType,assignedLicenses&$top=999')})
    if not isinstance(r['sku'], Exception) and not K._licentie(r['sku'])['intune']:
        return {'intune': False, 'users': []}
    for x in r.values():
        if isinstance(x, Exception):
            raise x
    app = r['app']
    spec = lees_spec(app) if app else None
    klaar = bool(app) and bool(app.get('committedContentVersion')) and app.get('publishingState') != 'notPublished'
    ja, nee, rap, ongelezen = {}, {}, {}, ''
    if app:
        g = _groepen(c, spec)
        s = parallel({'ja': lambda: _leden(c, g['ja']), 'nee': lambda: _leden(c, g['nee']), 'rap': lambda: _rapport(c, app['id'])})
        for k in ('ja', 'nee'):
            if isinstance(s[k], Exception):
                raise s[k]
        ja, nee = s['ja'], s['nee']
        if isinstance(s['rap'], Exception):
            ongelezen = str(s['rap'])[:200]
            log.info('Bewerkprinter: installatiestand niet te lezen: %s', ongelezen)
        else:
            rap = s['rap']
    per: dict = {}
    for d in r['dev']:
        for i in d['wie']:
            per.setdefault(i, []).append(d)
    lijst = {u['id']: {'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or ''} for u in r['users']
             if str(u.get('userType') or 'Member') != 'Guest' and (u.get('assignedLicenses') or u['id'] in per or u['id'] in ja)}
    for i, x in ja.items():   # aangevinkt, maar inmiddels geblokkeerd: wel laten zien
        lijst.setdefault(i, {'id': i, 'name': x['name'], 'upn': x['upn']})
    namen = {u['id']: u.get('displayName') or '' for u in r['users']}

    def laptop(d: dict, i: str) -> dict:
        x = laptop_stand(d, i in ja, i in nee, rap.get(str(d['id']).lower()))
        if d['wie'][0] == i:
            return {**x, 'current': True, 'by': ''}
        # een ander logde hier het laatst in: hierop wachten we niet
        return {**x, **({'state': '', 'text': ''} if x['state'] == 'wacht' else {}), 'current': False, 'by': namen.get(d['wie'][0]) or 'iemand anders'}
    for i, u in lijst.items():
        u['on'] = i in ja
        u['laptops'] = sorted((laptop(d, i) for d in per.get(i) or []), key=lambda x: (not x['current'], x['name'].lower()))
    return {'intune': True, 'printer': PRINTER, 'model': MODEL, 'unread': ongelezen, 'users': sorted(lijst.values(), key=lambda u: u['name'].lower()),
            'app': {'id': app['id'], 'ready': klaar, 'width': spec['w'], 'height': spec['h'], 'driver': spec['drv'], 'outdated': spec['r'] != REV} if app else None}


@api('prt.bw.stand')
def bw_stand(c: Ctx, b: dict) -> dict:
    """Alleen lezen: staat de printer klaar in Intune, wie krijgt hem en op welke laptops staat hij."""
    return _probeer(c, lambda: c.t.cache('bwp.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


# ---------------------------------------------------------------- klaarzetten
@api('prt.bw.kies')
def bw_kies(c: Ctx, b: dict) -> dict:
    """Venster van Windows/macOS om de driver-zip te kiezen."""
    try:
        import webview
        w = webview.windows[0] if webview.windows else None
    except Exception:  # noqa: BLE001
        w = None
    if not w:
        raise ApiFout('Kiezen kan hier niet; vul het pad van het zipbestand in.')
    soort = getattr(getattr(webview, 'FileDialog', None), 'OPEN', None) or webview.OPEN_DIALOG
    p = w.create_file_dialog(soort, allow_multiple=False, file_types=('Zipbestand (*.zip)',)) or []
    return {'path': (p[0] if isinstance(p, (list, tuple)) else p) if p else ''}


def _lees_zip(pad: str) -> bytes:
    p = Path(str(pad or '').strip().strip('"'))
    if p.suffix.lower() != '.zip' or not p.is_file():
        raise ApiFout('Kies het zipbestand met de driver.')
    if p.stat().st_size > MAX_ZIP:
        raise ApiFout('Dit bestand is te groot voor een printerdriver. Kies de zip met alleen de TSC-driver.')
    try:
        return p.read_bytes()
    except OSError as e:
        raise ApiFout(f'Het zipbestand is niet te lezen: {e.strerror or type(e).__name__}.') from None


def _groep(c: Ctx, gid: str, naam: str) -> str:
    return gid or c.g.post('/groups', {'displayName': naam, 'description': UITLEG, 'mailNickname': 'bewerkprinter' + os.urandom(4).hex(), 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': []})['id']


def _toewijzen(c: Ctx, aid: str, ja: str, nee: str) -> None:
    doel = lambda gid, intent: {'@odata.type': G + 'mobileAppAssignment', 'intent': intent, 'target': {'@odata.type': G + 'groupAssignmentTarget', 'groupId': gid},   # noqa: E731
                                'settings': {'@odata.type': G + 'win32LobAppAssignmentSettings', 'notifications': 'hideAll', 'deliveryOptimizationPriority': 'notConfigured'}}
    K._nog_eens(lambda: c.g.post(f'{APPS}/{aid}/assign', {'mobileAppAssignments': [doel(ja, 'required'), doel(nee, 'uninstall')]}))


def _klaarzetten(c: Ctx, w: int, h: int, driver: bytes) -> dict:
    klussen.stap(c, 'Driver controleren', 0.03)
    drv = keur_zip(driver)
    pakket = pak_in(_script(), driver)
    klussen.stap(c, 'Kijken wat er nu staat', 0.08)
    if not K._licentie(_probeer(c, lambda: c.g.all('/subscribedSkus')))['intune']:
        raise ApiFout('Deze klant heeft geen licentie met Intune.')
    oud = _probeer(c, lambda: _app(c))
    spec = {'ja': '', 'nee': ''} | (lees_spec(oud) or {} if oud else {})
    spec['drv'] = drv
    if oud:
        aid = oud['id']
    else:
        aid = c.g.post(APPS, app_body(w, h, spec))['id']
    try:
        cv = _inhoud(c, aid, pakket)
        klussen.stap(c, 'Groepen maken en toewijzen', 0.88)
        g = _groepen(c, {'ja': spec['ja'], 'nee': spec['nee']})
        spec['ja'], spec['nee'] = _groep(c, g['ja'], JA), _groep(c, g['nee'], NEE)
        c.g.patch(f'{APPS}/{aid}', {**app_velden(w, h, spec), 'committedContentVersion': cv})
        for _ in range(60):   # toewijzen kan pas als Intune de app heeft gepubliceerd
            if (c.g.get(f'{APPS}/{aid}') or {}).get('publishingState') in ('published', None):
                break
            time.sleep(2)
        _toewijzen(c, aid, spec['ja'], spec['nee'])
    except Exception:
        if not oud:   # niets half achterlaten
            try:
                c.g.delete(f'{APPS}/{aid}')
            except ApiFout as e:
                c.L(f"FOUT De half gemaakte app '{NAAM}' weghalen lukte niet; verwijder hem in Intune. ({e})")
        raise
    c.t.weg('bwp.stand', 'in.apps', 'groepen')
    c.L(f"Bewerkprinter {'bijgewerkt' if oud else 'klaargezet'} in Intune: {PRINTER}, {w} x {h} mm.")
    return {'tekst': 'De printer staat klaar in Intune. ' + ('Laptops die hem al hebben, werken vanzelf bij.' if oud else 'Vink nu aan wie hem krijgt.')}


@api('prt.bw.maak')
def bw_maak(c: Ctx, b: dict) -> dict:
    """{path, width, height}: de driver-zip inpakken en als app in Intune zetten, of een bestaande bijwerken (klus)."""
    w, h = maat(b)
    driver = _lees_zip(b.get('path'))
    keur_zip(driver)   # meteen melden als het verkeerde bestand is gekozen
    return klussen.start(c, 'Bewerkprinter', [driver], lambda sub, d: _klaarzetten(sub, w, h, d), lambda d: PRINTER, tegelijk=1)


def _moet(c: Ctx) -> tuple[dict, dict]:
    app = _probeer(c, lambda: _app(c))
    if not app or not app.get('committedContentVersion'):
        raise ApiFout('De bewerkprinter staat nog niet klaar in Intune. Doe dat eerst.')
    return app, lees_spec(app)


def _wek(c: Ctx, wie: set) -> int:
    """De ARM-laptops van deze gebruikers vragen om nu bij Intune te kijken."""
    ids = [d['id'] for d in _laptops(c) if wie & set(d['wie']) and d['cpu'] != 'intel']
    r = parallel({i: (lambda i=i: c.g.post(f'/deviceManagement/managedDevices/{i}/syncDevice')) for i in ids}) if ids else {}
    return sum(not isinstance(x, Exception) for x in r.values())


@api('prt.bw.gebruikers')
def bw_gebruikers(c: Ctx, b: dict) -> dict:
    """{add: [gebruiker-ID], remove: [gebruiker-ID]}: wie de printer krijgt en wie niet meer. Alleen de verschillen, zodat het werk van een collega blijft staan."""
    erbij, eraf = ({str(x) for x in b.get(k) or [] if P.GUID.match(str(x))} for k in ('add', 'remove'))
    eraf -= erbij
    app, spec = _moet(c)
    g = _probeer(c, lambda: _groepen(c, spec))
    for _ in range(3):   # net gemaakt: Entra kent de groep soms pas na enkele seconden. Niet meteen een tweede maken
        if g['ja'] and g['nee']:
            break
        time.sleep(4)
        g = _groepen(c, spec)
    if not g['ja'] or not g['nee']:   # een groep is met de hand verwijderd: opnieuw maken en toewijzen
        g = {'ja': _groep(c, g['ja'], JA), 'nee': _groep(c, g['nee'], NEE)}
        _toewijzen(c, app['id'], g['ja'], g['nee'])
        c.g.patch(f"{APPS}/{app['id']}", {k: v for k, v in app_velden(spec['w'], spec['h'], spec | g).items() if k in ('@odata.type', 'notes')})
    ja, nee = _leden(c, g['ja']), _leden(c, g['nee'])
    erbij, eraf = erbij - set(ja), eraf & set(ja)
    if not erbij and not eraf:
        raise ApiFout('Er is niets gewijzigd.')

    def een(i: str) -> None:
        naar, van, stond = (g['ja'], g['nee'], nee) if i in erbij else (g['nee'], g['ja'], ja)
        P._lid_zeker(c, naar, i, True)   # eerst erbij, dan eraf: nooit een tussenstand waarin iemand nergens in staat
        if i in stond:
            P._lid(c, van, i, False)
    r = parallel({i: (lambda i=i: een(i)) for i in erbij | eraf})
    fout = {i: x for i, x in r.items() if isinstance(x, Exception)}
    goed = (erbij | eraf) - set(fout)
    c.t.weg('bwp.stand', 'groepen')
    if goed:
        n = _wek(c, goed)
        a, z = len(erbij & goed), len(eraf & goed)
        c.L('Bewerkprinter: ' + ' en '.join(([f"{a} {'gebruiker' if a == 1 else 'gebruikers'} erbij"] if a else []) + ([f"{z} eraf"] if z else [])) + f". {n} {'laptop' if n == 1 else 'laptops'} direct gewaarschuwd.")
    if fout:
        c.L(f"FOUT Bij {len(fout)} {'gebruiker' if len(fout) == 1 else 'gebruikers'} lukte het niet: {next(iter(fout.values()))}")
        if not goed:
            raise next(iter(fout.values()))
    return {'done': len(goed), 'failed': sorted(fout)}


@api('prt.bw.formaat')
def bw_formaat(c: Ctx, b: dict) -> dict:
    """{width, height}: ander etiketformaat. Laptops die de printer al hebben passen het vanzelf aan; de driver hoeft niet opnieuw."""
    w, h = maat(b)
    app, spec = _moet(c)
    if (w, h) == (spec['w'], spec['h']):
        raise ApiFout('Dit is al het formaat.')
    if spec['r'] != REV:
        raise ApiFout('Werk de printer eerst bij met de knop Bijwerken.')
    _probeer(c, lambda: c.g.patch(f"{APPS}/{app['id']}", app_velden(w, h, spec)))
    n = _wek(c, set(_leden(c, _groepen(c, spec)['ja'])))
    c.t.weg('bwp.stand')
    c.L(f"Bewerkprinter: formaat is nu {w} x {h} mm. {n} {'laptop' if n == 1 else 'laptops'} direct gewaarschuwd.")
    return {}


@api('prt.bw.weg')
def bw_weg(c: Ctx, b: dict) -> dict:
    """De app en de groepen uit Intune halen. Kan pas als niemand meer is aangevinkt: anders blijft de printer op de laptops achter."""
    app = _probeer(c, lambda: _app(c))
    if not app:
        raise ApiFout('De bewerkprinter staat niet meer in Intune.')
    g = _groepen(c, lees_spec(app))
    if _leden(c, g['ja']):
        raise ApiFout('Vink eerst iedereen uit en wacht tot de printer van de laptops is gehaald.')
    _probeer(c, lambda: c.g.delete(f"{APPS}/{app['id']}"))
    for gid in filter(None, g.values()):
        P._groep_weg(c, gid)
    c.t.weg('bwp.stand', 'in.apps', 'groepen')
    c.L('Bewerkprinter uit Intune gehaald.')
    return {}
