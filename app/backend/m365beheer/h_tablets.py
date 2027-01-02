"""Android-tablets als kiosk (v2.170, 'tablet.', Microsoft 365 > Apparaten > Android-tablets): Managed Home Screen met meerdere apps, per klant in te richten, in te zien en te wijzigen.

Een 'set' is een configuratieprofiel voor toegewezen Android-apparaten (androidDeviceOwnerGeneralDeviceConfiguration met Managed Home Screen). Intune is de enige opslag:
ook profielen die iemand eerder met de hand maakte, staan in de lijst en zijn hier te wijzigen. Bij wijzigen gaan alleen de velden mee die dit scherm kent
(`naar_intune`); al het andere in het profiel blijft zoals het is.

Wat de app voor een nieuwe set maakt, alles met de naam 'Justdata - Tablets <naam>': een inschrijfprofiel met QR-code, een dynamische groep met alle tablets die
daarmee zijn ingeschreven, het kioskprofiel en desgewenst een vast wifi-netwerk. Daarna worden de apps verplicht toegewezen aan die groep: op een toegewezen
apparaat komt alleen een verplichte app, ook een systeem-app zoals de camera.

Wifi: medewerkers moeten zelf een netwerk kunnen kiezen. Daarvoor zijn meer velden nodig dan alleen de wifi-knop (`WIFI_VELDEN`). Vanaf Android 12 kan Intune de
rechten voor locatie en camera op dit soort apparaten niet vooraf geven; zonder locatie ziet Managed Home Screen geen netwerken. Die vraag staat daarom in de
instructie voor de medewerker (h_tablets_pdf). NIET getest op een echte tablet.

Indeling ('tegels'): zonder eigen indeling zet de tablet alles op alfabet; de volgorde van kioskModeApps doet dan niets. Een eigen indeling vraagt van Microsoft
een vastgezet startscherm, een raster, kioskModeAppOrderEnabled en voor elke tegel een plek (kioskModeAppPositions, telt vanaf 1). Een tegel is een app ('a'), een
website ('w') of een map ('m') met apps en websites. Een website opent in een browser: Edge of Chrome moet dan ook op de tablet staan.
Overige instellingen: h_tablets_velden. Zoeken in Google Play: h_tablets_play. Vergrendeling: h_tablets_slot. Achtergrond: h_tablets_beeld. Merkprofiel en rechten: h_tablets_merk.
"""
from __future__ import annotations

import logging
import re
import time
import uuid

from . import h_tablets_beeld  # noqa: F401  (registreert tablet.beeld)
from . import h_klantstandaard as K, h_kiosk as KI, h_printbeheer as P, h_tablets_merk as M, h_tablets_play as PL, h_tablets_slot as S, h_tablets_velden as V, klussen
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api
from .h_macapple import _opslaan
from .h_intune import _doel as _intune_doel
from .h_intune import BETA, _groepnamen, _probeer, _toewijzingen, in_android_qr, wacht_op_publicatie

log = logging.getLogger('m365beheer')
G = '#microsoft.graph.'
SOORT = G + 'androidDeviceOwnerGeneralDeviceConfiguration'
WIFI = G + 'androidDeviceOwnerWiFiConfiguration'
NALEVING = G + 'androidDeviceOwnerCompliancePolicy'
VOOR = 'Justdata - Tablets '
UITLEG = 'Gemaakt door Justdata beheer (Android-tablets).'
DC = BETA + '/deviceManagement/deviceConfigurations'
APPS = BETA + '/deviceAppManagement/mobileApps'
INSCHRIJF = BETA + '/deviceManagement/androidDeviceOwnerEnrollmentProfiles'
STORE = BETA + '/deviceManagement/androidManagedStoreAccountEnterpriseSettings'
MHS = 'com.microsoft.launcher.enterprise'

# Bekende apps: pakketnaam -> (naam, groep). Elke andere app kan met de link uit Google Play.
PLAY = {
    'com.microsoft.emmx': ('Microsoft Edge', 'Microsoft'), 'com.microsoft.office.outlook': ('Outlook', 'Microsoft'), 'com.microsoft.teams': ('Teams', 'Microsoft'),
    'com.microsoft.skydrive': ('OneDrive', 'Microsoft'), 'com.microsoft.sharepoint': ('SharePoint', 'Microsoft'), 'com.microsoft.office.word': ('Word', 'Microsoft'),
    'com.microsoft.office.excel': ('Excel', 'Microsoft'), 'com.microsoft.office.powerpoint': ('PowerPoint', 'Microsoft'), 'com.microsoft.office.onenote': ('OneNote', 'Microsoft'),
    'com.microsoft.office.officehubrow': ('Microsoft 365 Copilot', 'Microsoft'), 'com.microsoft.planner': ('Planner', 'Microsoft'), 'com.microsoft.todos': ('To Do', 'Microsoft'),
    'com.azure.authenticator': ('Microsoft Authenticator', 'Microsoft'), 'com.microsoft.powerbim': ('Power BI', 'Microsoft'),
    'com.android.chrome': ('Google Chrome', 'Veelgebruikt'), 'com.google.android.apps.maps': ('Google Maps', 'Veelgebruikt'), 'com.adobe.reader': ('Adobe Acrobat Reader', 'Veelgebruikt'),
    'com.whatsapp': ('WhatsApp', 'Veelgebruikt'), 'com.whatsapp.w4b': ('WhatsApp Business', 'Veelgebruikt'), 'com.google.android.youtube': ('YouTube', 'Veelgebruikt'),
    'us.zoom.videomeetings': ('Zoom', 'Veelgebruikt'), 'org.videolan.vlc': ('VLC', 'Veelgebruikt'), 'com.google.android.apps.nbu.files': ('Files van Google', 'Veelgebruikt'),
    'com.teamviewer.teamviewer.market.mobile': ('TeamViewer', 'Veelgebruikt'),
}
# Apps die al op het toestel staan. Android zet ze op een kiosk uit, tenzij ze als systeem-app in Intune staan en verplicht zijn.
SYSTEEM = {
    'com.sec.android.app.camera': ('Camera', 'Samsung'), 'com.sec.android.app.myfiles': ('Mijn bestanden', 'Samsung'), 'com.sec.android.gallery3d': ('Galerij', 'Samsung'),
    'com.sec.android.app.popupcalculator': ('Rekenmachine', 'Samsung'), 'com.sec.android.app.clockpackage': ('Klok', 'Samsung'), 'com.samsung.android.calendar': ('Agenda', 'Samsung'),
    'com.samsung.android.dialer': ('Telefoon', 'Samsung'), 'com.samsung.android.app.contacts': ('Contacten', 'Samsung'), 'com.samsung.android.messaging': ('Berichten', 'Samsung'),
}
CAMERA = {'com.sec.android.app.camera', 'com.android.camera', 'com.android.camera2', 'com.google.android.GoogleCamera'}
BESTANDEN = {'com.sec.android.app.myfiles', 'com.google.android.apps.nbu.files', 'com.android.documentsui', 'com.google.android.documentsui'}
# Nodig om een bluetooth-apparaat te koppelen dat om een code vraagt (Android 10 en nieuwer); ze krijgen geen tegel.
KOPPELEN = {'com.android.bluetooth': 'Android System Bluetooth', 'com.android.settings': 'Android System Settings', 'com.android.systemui': 'Android System UI'}
# Alles wat zo moet staan voordat een medewerker zelf wifi kan kiezen: (veld, goede waarde, wat er mis is als het anders staat).
WIFI_VELDEN = (
    ('kioskModeWiFiConfigurationEnabled', True, 'de wifi-knop staat uit in Managed Home Screen'),
    ('wifiBlockEditConfigurations', False, 'wifi-netwerken wijzigen is geblokkeerd'),
    ('kioskModeManagedSettingsEntryDisabled', False, 'het menu met instellingen in Managed Home Screen is verborgen'),
    ('kioskCustomizationDeviceSettingsBlocked', False, 'het venster van Android waarin je een netwerk bevestigt, is geblokkeerd'),
    ('systemWindowsBlocked', False, 'meldingsvensters van Android zijn geblokkeerd'),
    ('statusBarBlocked', False, 'de statusbalk is geblokkeerd; op Android 10 staat daar de vraag om te verbinden'),
)
BROWSERS = ('com.microsoft.emmx', 'com.android.chrome')
CAMERASTAND = ('tegel', 'apps', 'uit')
STANDEN = {'autoRotate': 'Draait mee', 'landscape': 'Liggend', 'portrait': 'Staand'}
ICONEN = {'small': 'Klein', 'regular': 'Normaal', 'large': 'Groot', 'largest': 'Extra groot'}
_NAAM = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$')
_PAK = re.compile(r'^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_-]+)+$')
_REGEL = re.compile(r'enrollmentProfileName\s+-eq\s+["\']([^"\']+)["\']', re.I)


def pakket(w) -> str:
    """Pakketnaam uit een link van Google Play, 'app:com.x' of de naam zelf; '' als het dat niet is."""
    w = str(w or '').strip()
    m = re.search(r'[?&]id=([\w.-]+)', w)
    w = m.group(1) if m else re.sub(r'^app:', '', w)
    return w if _PAK.match(w) and len(w) < 200 else ''


# ---------------------------------------------------------------- spec <-> profiel
def _keur_tegel(t: dict, apps: list, gehad: set, diep: bool = False) -> dict | None:
    """Een tegel nakijken; apps uit tegels komen vanzelf in de lijst met apps."""
    k = t.get('k')
    if k == 'a':
        p = pakket(t.get('pkg'))
        return {'k': 'a', 'pkg': p} if p and p in {a['pkg'] for a in apps} and p not in gehad and not gehad.add(p) else None
    if k == 'w':
        naam, link = ' '.join(str(t.get('name') or '').split())[:200], str(t.get('link') or '').strip()
        if not naam or not re.fullmatch(r'https?://[^\s"<>]{3,1000}', link):
            raise ApiFout('Een website heeft een naam nodig en een adres dat begint met https://.')
        return {'k': 'w', 'name': naam, 'link': link}
    if k == 'm' and not diep:
        naam = ' '.join(str(t.get('name') or '').split())[:60]
        if not naam:
            raise ApiFout('Geef de map een naam.')
        items = [x for x in (_keur_tegel(i, apps, gehad, True) for i in t.get('items') or []) if x]
        if not items:
            raise ApiFout(f"De map '{naam}' is leeg. Zet er een app in of haal hem weg.")
        return {'k': 'm', 'id': str(t.get('id') or '')[:80] or 'map-' + uuid.uuid4().hex[:8], 'name': naam, 'items': items}
    return None


def _webs(tegels: list) -> list[dict]:
    return [x for t in tegels for x in (t.get('items') or [t]) if x['k'] == 'w']


def _raster(b: dict, n: int, oud: dict | None = None) -> tuple[int, int]:
    """Kolommen en rijen; zelf gekozen, anders passend bij de schermstand."""
    k, r = ((int(b[x]) if str(b.get(x) or '').isdigit() else 0) for x in ('kolommen', 'rijen'))
    if not k and not r:
        k, r = (5, 6) if b.get('scherm') == 'portrait' else (6, 4)
        return k, max(r, -(-n // k))
    if not 1 <= k <= 12 or not 1 <= r <= 12:
        raise ApiFout('Kies 1 tot 12 kolommen en 1 tot 12 rijen.')
    if k * r < n and not b.get('id'):   # bij een bestaande indeling kan er al een tweede scherm zijn: daar waarschuwt het scherm alleen
        raise ApiFout(f'Er passen {k * r} tegels op {k} bij {r}, en het zijn er {n}. Kies meer kolommen of rijen, of zet apps in een map.')
    return k, r


def keur(b: dict) -> dict:
    naam = ' '.join(str(b.get('name') or '').split())
    apps, gehad = [], set()
    for a in b.get('apps') or []:
        p = pakket(a.get('pkg'))
        if not p:
            raise ApiFout(f"'{str(a.get('name') or a.get('pkg'))[:60]}' is geen geldige Android-app.")
        if p not in gehad and p != MHS:
            gehad.add(p)
            apps.append({'pkg': p, 'name': (' '.join(str(a.get('name') or '').split()) or p)[:100], 'system': bool(a.get('system')) or p in SYSTEEM})
    cam = b.get('camera') if b.get('camera') in CAMERASTAND else 'tegel'
    heeft = {a['pkg'] for a in apps}
    if cam == 'tegel' and not heeft & CAMERA:
        apps.append({'pkg': 'com.sec.android.app.camera', 'name': 'Camera', 'system': True})
    if cam != 'tegel':
        apps = [a for a in apps if a['pkg'] not in CAMERA]
    if b.get('bestanden') and not heeft & BESTANDEN:
        apps.append({'pkg': 'com.sec.android.app.myfiles', 'name': 'Mijn bestanden', 'system': True})
    if not b.get('bestanden'):
        apps = [a for a in apps if a['pkg'] not in BESTANDEN]
    tegels, in_tegel = [], set()
    for t in b.get('tegels') or []:
        x = _keur_tegel(t, apps, in_tegel)
        if x:
            tegels.append(x)
    eigen = bool(b.get('eigenVolgorde')) or any(t['k'] != 'a' for t in tegels)   # een website of map kan alleen met een eigen indeling
    if _webs(tegels) and not {a['pkg'] for a in apps} & set(BROWSERS):
        apps.append({'pkg': BROWSERS[0], 'name': 'Microsoft Edge', 'system': False})
    tegels += [{'k': 'a', 'pkg': a['pkg']} for a in apps if a['pkg'] not in in_tegel]
    if not apps:
        raise ApiFout('Kies minimaal één app.')
    if len(apps) > 100:
        raise ApiFout('Kies hooguit 100 apps.')
    if cam == 'uit' and b.get('zaklamp'):
        raise ApiFout('De zaklamp gebruikt de flitser van de camera. Zet de camera niet helemaal uit, of zet de zaklamp uit.')
    ssids = list(dict.fromkeys(s for s in (str(x).strip() for x in b.get('ssids') or []) if s))
    if any(len(s.encode()) > 32 for s in ssids):
        raise ApiFout('Een wifi-naam is hooguit 32 tekens.')
    code = str(b.get('exit') or '').strip()
    if code and not re.fullmatch(r'\d{4,6}', code):
        raise ApiFout('De beheercode is 4 tot 6 cijfers.')
    net = b.get('netwerk') or {}
    ssid, ww = str(net.get('ssid') or '').strip(), str(net.get('wachtwoord') or '')
    if ssid and (len(ssid.encode()) > 32 or ww and not 8 <= len(ww) <= 63):
        raise ApiFout('Een wifi-wachtwoord is 8 tot 63 tekens, en de naam hooguit 32.')
    nieuwe_naam = ' '.join(str(b.get('titel') or '').split())
    if nieuwe_naam and (len(nieuwe_naam) > 120 or re.search(r'[<>"\\]', nieuwe_naam)):
        raise ApiFout('De naam is hooguit 120 tekens, zonder aanhalingstekens of haakjes.')
    if not _NAAM.match(naam) and not b.get('id'):
        raise ApiFout('Geef de set een naam van hooguit 40 letters, cijfers, spaties, punten of streepjes.')
    kol, rij = _raster(b, len(tegels)) if eigen else (None, None)
    return {'name': naam, 'titel': nieuwe_naam, 'apps': apps, 'tegels': tegels, 'eigenVolgorde': eigen, 'kolommen': kol, 'rijen': rij, 'velden': V.keur(b.get('velden')), 'slot': S.keur(b.get('slot')), 'merken': M.keur(b.get('merken')), **{k: bool(b.get(k)) for k in ('wifi', 'zaklamp', 'volume', 'bluetooth', 'bestanden', 'info', 'meldingen', 'vanzelf')}, 'camera': cam,
            'ssids': ssids[:50] if b.get('wifi') else [], 'exit': code, 'netwerk': {'ssid': ssid, 'wachtwoord': ww, 'hidden': bool(net.get('hidden'))} if ssid else None, 'netwerkWeg': bool(b.get('netwerkWeg')) and not ssid,
            'scherm': b.get('scherm') if b.get('scherm') in STANDEN else 'autoRotate', 'icoon': b.get('icoon') if b.get('icoon') in ICONEN else 'regular'}


def _sleutel_van(item: dict) -> tuple:
    """Waar een tegel over gaat, los van hoe Microsoft hem opschrijft."""
    item = item or {}
    if item.get('folderIdentifier'):
        return 'm', item['folderIdentifier']
    if item.get('link'):
        return 'w', item['link'], item.get('label') or ''
    return 'a', pakket(item.get('package'))


def lees_tegels(p: dict, apps: list[dict]) -> list[dict]:
    """Het startscherm zoals het nu is: eerst de vaste plekken, dan de rest op alfabet (zo toont de tablet het ook)."""
    mappen = {m.get('folderIdentifier'): m for m in p.get('kioskModeManagedFolders') or []}
    bekend = {a['pkg'] for a in apps}
    uit, gehad = [], set()

    def tegel(item: dict, diep: bool = False) -> dict | None:
        k = _sleutel_van(item)
        if k in gehad or k[0] == 'a' and k[1] not in bekend or diep and k[0] == 'm':
            return None
        gehad.add(k)
        if k[0] == 'a':
            return {'k': 'a', 'pkg': k[1]}
        if k[0] == 'w':
            return {'k': 'w', 'name': item.get('label') or item['link'], 'link': item['link']}
        m = mappen.get(k[1]) or {}
        items = [x for x in (tegel(i, True) for i in m.get('items') or []) if x]
        return {'k': 'm', 'id': k[1], 'name': m.get('folderName') or item.get('folderName') or 'Map', 'items': items} if items else None
    for x in sorted(p.get('kioskModeAppPositions') or [], key=lambda x: x.get('position') or 0):
        uit.append(tegel(x.get('item')))
    uit += [tegel({'folderIdentifier': i}) for i in mappen]
    uit += [tegel({'package': a['pkg']}) for a in sorted(apps, key=lambda a: a['name'].lower())]
    return [x for x in uit if x]


def lees_spec(p: dict) -> dict:
    """Profiel uit Intune -> wat het scherm toont."""
    apps = [{'pkg': pakket(a.get('appId')) or str(a.get('appId') or ''), 'name': a.get('name') or a.get('appId') or ''} for a in p.get('kioskModeApps') or []]
    apps = [{**a, 'system': a['pkg'] in SYSTEEM} for a in apps if a['pkg'] != MHS]
    heeft = {a['pkg'] for a in apps}
    naam = str(p.get('displayName') or '')
    return {'name': naam.removeprefix(VOOR), 'apps': apps, 'tegels': lees_tegels(p, apps), 'eigenVolgorde': bool(p.get('kioskModeAppOrderEnabled')), 'kolommen': p.get('kioskModeGridWidth'),
            'rijen': p.get('kioskModeGridHeight'), 'velden': V.lees(p), 'slot': S.lees(p), 'wifi': bool(p.get('kioskModeWiFiConfigurationEnabled')), 'ssids': list(p.get('kioskModeWifiAllowedSsids') or []),
            'zaklamp': bool(p.get('kioskModeFlashlightConfigurationEnabled')), 'volume': bool(p.get('kioskModeMediaVolumeConfigurationEnabled')) and not p.get('volumeBlockAdjustment'),
            'bluetooth': bool(p.get('kioskModeBluetoothConfigurationEnabled')) and not p.get('bluetoothBlockConfiguration'),
            'camera': 'uit' if p.get('cameraBlocked') else 'tegel' if heeft & CAMERA else 'apps', 'bestanden': bool(heeft & BESTANDEN), 'info': bool(p.get('kioskModeShowDeviceInfo')),
            'meldingen': p.get('kioskCustomizationStatusBar') == 'notificationsAndSystemInfoEnabled', 'vanzelf': p.get('appsDefaultPermissionPolicy') == 'autoGrant',
            'scherm': p.get('kioskModeScreenOrientation') if p.get('kioskModeScreenOrientation') in STANDEN else 'autoRotate',
            'icoon': p.get('kioskModeIconSize') if p.get('kioskModeIconSize') in ICONEN else 'regular', 'exitSet': bool(p.get('isKioskModeExitCodeSet'))}


def _in_indeling(item: dict, weg: set) -> bool:
    return pakket((item or {}).get('package')) not in weg


def _indeling(s: dict, oud: dict) -> dict:
    """Vaste indeling van het startscherm. Is er niets aan veranderd, dan gaat de bestaande precies zo terug."""
    oude = {}
    for x in [y.get('item') for y in oud.get('kioskModeAppPositions') or []] + [i for m in oud.get('kioskModeManagedFolders') or [] for i in m.get('items') or []]:
        oude.setdefault(_sleutel_van(x), x)

    def item(t: dict) -> dict:
        if t['k'] == 'a':
            return oude.get(('a', t['pkg'])) or {'@odata.type': G + 'androidDeviceOwnerKioskModeApp', 'package': t['pkg']}
        if t['k'] == 'w':
            return oude.get(('w', t['link'], t['name'])) or {'@odata.type': G + 'androidDeviceOwnerKioskModeWeblink', 'label': t['name'], 'link': t['link']}
        return {'@odata.type': G + 'androidDeviceOwnerKioskModeManagedFolderReference', 'folderIdentifier': t['id'], 'folderName': t['name']}
    mappen = [{'@odata.type': G + 'androidDeviceOwnerKioskModeManagedFolder', 'folderIdentifier': t['id'], 'folderName': t['name'], 'items': [item(i) for i in t['items']]} for t in s['tegels'] if t['k'] == 'm']
    posities = oud.get('kioskModeAppPositions') or []
    nu = [_sleutel_van(x.get('item')) for x in sorted(posities, key=lambda x: x.get('position') or 0)]
    if nu != [_sleutel_van(item(t)) for t in s['tegels']]:
        begin = 0 if posities and min(x.get('position') or 0 for x in posities) == 0 else 1
        posities = [{'@odata.type': G + 'androidDeviceOwnerKioskModeAppPositionItem', 'position': i, 'item': item(t)} for i, t in enumerate(s['tegels'], begin)]
    kol, rij = s.get('kolommen'), s.get('rijen')
    if not kol or not rij:
        kol, rij = _raster({'scherm': s['scherm']}, len(s['tegels']))
    uit = {'kioskModeAppOrderEnabled': True, 'kioskModeLockHomeScreen': True, 'kioskModeGridWidth': kol, 'kioskModeGridHeight': rij, 'kioskModeAppPositions': posities, 'kioskModeManagedFolders': mappen}
    if mappen:
        uit['kioskModeAppsInFolderOrderedByName'] = False
    return uit


def naar_intune(s: dict, oud: dict | None = None) -> dict:
    """Alleen de velden die dit scherm kent. oud = het huidige profiel: bestaande regels van apps en een eigen indeling blijven staan."""
    oud = oud or {}
    bekend = {pakket(a.get('appId')): a for a in oud.get('kioskModeApps') or []}
    b = {'@odata.type': SOORT, 'kioskModeUseManagedHomeScreenApp': 'multiAppMode', 'enrollmentProfile': 'dedicatedDevice',
         'kioskModeApps': [bekend.get(a['pkg']) or {'@odata.type': G + 'appListItem', 'name': a['name'], 'publisher': a.get('publisher') or None, 'appStoreUrl': a.get('url') or None, 'appId': a['pkg']} for a in s['apps']],
         'kioskModeWiFiConfigurationEnabled': s['wifi'], 'kioskModeWifiAllowedSsids': s['ssids'], 'kioskModeFlashlightConfigurationEnabled': s['zaklamp'],
         'kioskModeMediaVolumeConfigurationEnabled': s['volume'], 'kioskModeBluetoothConfigurationEnabled': s['bluetooth'], 'kioskModeShowDeviceInfo': s['info'],
         'cameraBlocked': s['camera'] == 'uit', 'kioskModeScreenOrientation': s['scherm'], 'kioskModeIconSize': s['icoon'],
         'appsDefaultPermissionPolicy': 'autoGrant' if s['vanzelf'] else 'prompt'}
    weg = set(bekend) - {a['pkg'] for a in s['apps']}
    if s.get('eigenVolgorde'):
        b |= _indeling(s, oud)
    elif oud.get('kioskModeAppOrderEnabled'):   # terug naar alfabetisch
        b |= {'kioskModeAppOrderEnabled': False, 'kioskModeAppPositions': [], 'kioskModeManagedFolders': []}
    elif weg and oud.get('kioskModeAppPositions'):
        b['kioskModeAppPositions'] = [x for x in oud['kioskModeAppPositions'] if _in_indeling(x.get('item'), weg)]
    if weg and oud.get('kioskModeManagedFolders') and not s.get('eigenVolgorde') and not oud.get('kioskModeAppOrderEnabled'):
        b['kioskModeManagedFolders'] = [{**m, 'items': [x for x in m.get('items') or [] if _in_indeling(x, weg)]} for m in oud['kioskModeManagedFolders']]
    if s['wifi']:
        b |= {v: w for v, w, _ in WIFI_VELDEN} | {'networkEscapeHatchAllowed': True}
    if s['volume']:
        b['volumeBlockAdjustment'] = False
    if s['bluetooth']:
        b |= {'bluetoothBlockConfiguration': False, 'kioskCustomizationDeviceSettingsBlocked': False, 'systemWindowsBlocked': False}
    if s['zaklamp'] or s['volume'] or s['bluetooth'] or s['info']:
        b['kioskModeManagedSettingsEntryDisabled'] = False
    if s['meldingen']:   # Android wil voor meldingen ook de startknop
        b |= {'kioskCustomizationStatusBar': 'notificationsAndSystemInfoEnabled', 'statusBarBlocked': False,
              'kioskCustomizationSystemNavigation': oud.get('kioskCustomizationSystemNavigation') if oud.get('kioskCustomizationSystemNavigation') in ('homeButtonOnly', 'navigationEnabled') else 'homeButtonOnly'}
    else:
        b['kioskCustomizationStatusBar'] = 'systemInfoOnly'
    extra = V.wijziging(s.get('velden') or {}, oud)
    if s['meldingen'] and extra.get('kioskCustomizationSystemNavigation') == 'notConfigured':
        extra.pop('kioskCustomizationSystemNavigation')   # zonder startknop kan Android geen meldingen tonen
    b |= extra | S.wijziging(s.get('slot'), oud)
    if s['exit']:
        b['kioskModeExitCode'] = s['exit']
    if not oud:
        b = {'appsAutoUpdatePolicy': 'wiFiOnly', **b, 'displayName': VOOR + s['name'], 'description': UITLEG, 'roleScopeTagIds': ['0'], 'kioskModeLockHomeScreen': True}
    return b


def wijziging(s: dict, oud: dict) -> dict:
    """Alleen wat de collega echt verandert, plus wat nodig is om een gekozen knop te laten werken. De rest van het profiel raakt de app niet aan."""
    nieuw, was = naar_intune(s, oud), naar_intune(lees_spec(oud) | {'exit': ''}, oud)
    was = {**was, **{k: oud.get(k) for k in nieuw if k in V.REGELS or k.startswith('password')}}
    if s.get('titel') and s['titel'] not in (oud.get('displayName'), str(oud.get('displayName') or '').removeprefix(VOOR)):
        nieuw['displayName'] = (VOOR if str(oud.get('displayName') or '').startswith(VOOR) else '') + s['titel'].removeprefix(VOOR)
    return {k: v for k, v in nieuw.items() if k == '@odata.type' or v != was.get(k) or isinstance(v, bool) and bool(oud.get(k)) != v}


def wifi_punten(p: dict) -> list[str]:
    """Waarom kan een medewerker geen ander wifi-netwerk kiezen? Leeg = dat kan."""
    return [t for v, goed, t in WIFI_VELDEN if bool(p.get(v)) != goed]


# ---------------------------------------------------------------- lezen
def _doel(a: dict) -> dict:
    return a.get('target') or {}


def _sleutel(t: dict) -> tuple:
    return str(t.get('@odata.type') or '').rsplit('.', 1)[-1], t.get('groupId') or '', t.get('deviceAndAppManagementAssignmentFilterId') or ''


def _doelen(p: dict) -> list[dict]:
    """Voor welke tablets geldt dit profiel (zonder uitsluitingen)."""
    return [_doel(a) for a in p.get('assignments') or [] if 'exclusion' not in str(_doel(a).get('@odata.type') or '')]


def _android_app(a: dict) -> dict | None:
    t = str(a.get('@odata.type') or '').replace(G, '')
    if t not in ('androidManagedStoreApp', 'androidManagedStoreWebApp', 'androidForWorkApp', 'androidLobApp'):
        return None
    p = pakket(a.get('packageId') or a.get('appIdentifier'))
    return {'id': a['id'], 'pkg': p, 'name': a.get('displayName') or p, 'publisher': a.get('publisher') or '', 'url': a.get('appStoreUrl') or '', 'system': bool(a.get('isSystemApp')),
            'soort': 'Website' if t.endswith('WebApp') or p.startswith('com.google.enterprise.webapp') else 'Eigen app' if t == 'androidLobApp' or a.get('isPrivate') else 'Op het toestel' if a.get('isSystemApp') else 'Google Play',
            'assignments': a.get('assignments') or []} if p else None


def _apps(c: Ctx) -> list[dict]:
    return [x for x in (_android_app(a) for a in c.g.all(APPS + '?$expand=assignments&$top=500')) if x]


def _is_set(p: dict) -> bool:
    return p.get('@odata.type') == SOORT and (p.get('kioskModeUseManagedHomeScreenApp') in ('multiAppMode', 'singleAppMode') or bool(p.get('kioskModeApps')))


def _basis(c: Ctx) -> dict:
    r = parallel({'dc': lambda: c.g.all(DC + '?$expand=assignments'), 'apps': lambda: _apps(c), 'prof': lambda: c.g.all(INSCHRIJF + '?$top=100'), 'store': lambda: c.g.get(STORE), 'oem': lambda: M.ophalen(c), 'naleving': lambda: c.g.all(BETA + '/deviceManagement/deviceCompliancePolicies?$expand=assignments'),
                  'dev': lambda: c.g.all(BETA + '/deviceManagement/managedDevices?$select=id,deviceName,azureADDeviceId,operatingSystem,osVersion,model,manufacturer,serialNumber,lastSyncDateTime,enrollmentProfileName')})
    for k in ('dc', 'apps', 'dev'):
        if isinstance(r[k], Exception):
            raise r[k]
    r['oem'] = None if isinstance(r['oem'], Exception) else r['oem']
    r['naleving'] = [] if isinstance(r['naleving'], Exception) else r['naleving']   # alleen voor een waarschuwing
    r['dev'] = [d for d in r['dev'] if 'android' in str(d.get('operatingSystem') or '').lower()]
    st = r['store'] if isinstance(r['store'], dict) else {}
    r['gekoppeld'] = str(st.get('bindStatus') or '').startswith('bound')
    r['proffout'] = str(r['prof'])[:200] if isinstance(r['prof'], Exception) else ''
    r['prof'] = [] if isinstance(r['prof'], Exception) else [p for p in r['prof'] if p.get('enrollmentMode') == 'corporateOwnedDedicatedDevice']
    return r


def _groepen(c: Ctx, sets: list) -> dict:
    ids = {t.get('groupId') for p in sets for t in _doelen(p)} - {None, ''}
    r = parallel({i: (lambda i=i: c.g.get(f'/groups/{i}?$select=id,displayName,membershipRule')) for i in ids}) if ids else {}
    return {i: x for i, x in r.items() if not isinstance(x, Exception)}


def _inschrijving(p: dict, f: dict, groepen: dict) -> dict | None:
    """Met welk inschrijfprofiel komt een tablet in deze set: via de regel van de groep, anders op dezelfde naam."""
    namen = {n for t in _doelen(p) for n in _REGEL.findall(str((groepen.get(t.get('groupId')) or {}).get('membershipRule') or ''))} or {p.get('displayName')}
    x = next((x for x in f['prof'] if x.get('displayName') in namen), None)
    return {'id': x['id'], 'name': x.get('displayName') or '', 'expires': x.get('tokenExpirationDateTime') or '', 'token': bool(x.get('tokenValue')), 'devices': x.get('enrolledDeviceCount') or 0} if x else None


def _tablets(c: Ctx, p: dict, ins: dict | None, f: dict) -> list[dict]:
    if ins:
        dev = [d for d in f['dev'] if d.get('enrollmentProfileName') == ins['name']]
    elif any(_sleutel(t)[0] == 'allDevicesAssignmentTarget' for t in _doelen(p)):
        dev = f['dev']
    else:
        gids = [t['groupId'] for t in _doelen(p) if t.get('groupId')]
        leden = {x['id'] for g in gids for x in P._groep_leden(c, g)} if gids and f['dev'] else set()
        entra = KI._entra(c) if leden else {}
        dev = [d for d in f['dev'] if entra.get(str(d.get('azureADDeviceId') or '').lower()) in leden]
    try:
        st = {str(x.get('deviceDisplayName') or '').lower(): x.get('status') for x in c.g.all(f"{DC}/{p['id']}/deviceStatuses")} if dev else {}
    except ApiFout:
        st = {}
    return [{'id': d['id'], 'name': d.get('deviceName') or '', 'model': ' '.join(x for x in (d.get('manufacturer'), d.get('model')) if x), 'serial': d.get('serialNumber') or '', 'os': d.get('osVersion') or '',
             'sync': d.get('lastSyncDateTime') or '', 'state': {'succeeded': 'ok', 'compliant': 'ok', 'error': 'fout', 'conflict': 'botst', 'notApplicable': 'nvt'}.get(st.get(str(d.get('deviceName') or '').lower()), 'wacht')} for d in dev]


def _slotpunten(p: dict, s: dict, f: dict, doelen: set) -> list[dict]:
    """Ander beleid voor dezelfde tablets dat een pincode eist, terwijl deze set zonder pincode moet werken."""
    if S.eist(p):
        return []
    alle = doelen | {('allDevicesAssignmentTarget', '', '')}
    raakt = lambda q: bool(alle & {_sleutel(t) for t in _doelen(q)})  # noqa: E731
    uit = [q.get('displayName') for q in f['dc'] if q['id'] != p['id'] and q.get('@odata.type') == SOORT and S.eist(q) and raakt(q)]
    uit += [q.get('displayName') for q in f['naleving'] if q.get('@odata.type') == NALEVING and q.get('passwordRequired') and raakt(q)]
    return [{'text': f"'{n}' eist voor deze tablets wel een pincode of wachtwoord. De tablet kan er dan toch om vragen, of als onveilig worden gemeld.", 'fix': False} for n in uit]


def _problemen(p: dict, s: dict, f: dict) -> list[dict]:
    """Wat klopt er niet aan deze set, in gewone taal. fix: kan de app het herstellen door opnieuw op te slaan."""
    uit = []
    doelen = {_sleutel(t) for t in _doelen(p)}
    if not doelen:
        return [{'text': 'Dit profiel is aan geen enkele tablet toegewezen, dus het doet nu niets.', 'fix': False}]
    w = wifi_punten(p)
    if w:
        uit.append({'text': 'Medewerkers kunnen geen ander wifi-netwerk kiezen: ' + '; '.join(w) + '.', 'fix': True, 'wifi': True})
    for q in f['dc']:   # een tweede profiel op dezelfde tablets dat wifi dichtzet, wint het altijd
        if q['id'] != p['id'] and q.get('@odata.type') == SOORT and doelen & {_sleutel(t) for t in _doelen(q)}:
            if q.get('wifiBlockEditConfigurations') and not w:
                uit.append({'text': f"Het profiel '{q.get('displayName')}' geldt ook voor deze tablets en blokkeert het wijzigen van wifi.", 'fix': False})
            if _is_set(q):
                uit.append({'text': f"Het profiel '{q.get('displayName')}' richt dezelfde tablets ook als kiosk in. Twee kioskprofielen zitten elkaar in de weg.", 'fix': False})
    uit += _slotpunten(p, s, f, doelen)
    per = {a['pkg']: a for a in f['apps']}
    nodig = [(MHS, 'Managed Home Screen')] + [(a['pkg'], a['name']) for a in s['apps']]

    def los(k: str) -> bool:
        return k not in per or not any(x.get('intent') == 'required' and _sleutel(_doel(x)) in doelen | {('allDevicesAssignmentTarget', '', '')} for x in per[k]['assignments'])
    mist = [n for k, n in nodig if los(k)]
    if mist:
        uit.append({'text': f"Nog niet verplicht gesteld voor deze tablets, en dan verschijnt de app niet: {', '.join(mist)}.", 'fix': True})
    if s['bluetooth'] and any(los(k) for k in KOPPELEN):
        uit.append({'text': 'Bluetooth staat aan, maar een apparaat dat om een koppelcode vraagt, is misschien niet te koppelen. Microsoft wil daarvoor drie onderdelen van Android zelf verplicht hebben staan: '
                            + ', '.join(n for k, n in KOPPELEN.items() if los(k)) + '. Ze krijgen geen tegel op de tablet.', 'fix': True})
    return uit


def _een(c: Ctx, p: dict, f: dict, groepen: dict, namen: dict) -> dict:
    s = lees_spec(p)
    ins = _inschrijving(p, f, groepen)
    doelen = {_sleutel(t) for t in _doelen(p)}
    per = {a['pkg']: a for a in f['apps']}
    for a in s['apps']:
        if a['pkg'] in per:
            a.update(name=per[a['pkg']]['name'], soort=per[a['pkg']]['soort'])
    alle, wie = K._voor(p.get('assignments'), namen)
    tablets = _tablets(c, p, ins, f)
    merken = M.stand(f, doelen, tablets) if doelen and f['oem'] is not None else []
    s['merken'] = M.gekozen(f, doelen) if doelen else []
    return {'id': p['id'], 'toewijzing': _toewijzingen(p.get('assignments'), namen), 'name': p.get('displayName') or p['id'], 'eigen': str(p.get('displayName') or '').startswith(VOOR), 'spec': s, 'slot': S.zin(s['slot']), 'enkel': p.get('kioskModeUseManagedHomeScreenApp') == 'singleAppMode',
            'wie': 'alle apparaten' if alle else wie, 'inschrijving': ins, 'tablets': tablets, 'merken': merken, 'problemen': _problemen(p, s, f) + M.punten(merken), 'gewijzigd': p.get('lastModifiedDateTime') or '',
            'netwerken': [q.get('ssid') or q.get('networkName') or '' for q in f['dc'] if q.get('@odata.type') == WIFI and doelen & {_sleutel(t) for t in _doelen(q)}]}


def _lijst(apps: list) -> list[dict]:
    return sorted(({k: a[k] for k in ('pkg', 'name', 'soort', 'system')} for a in apps if a['pkg'] != MHS and a['pkg'] not in KOPPELEN), key=lambda a: a['name'].lower())


def _stand(c: Ctx) -> dict:
    if not K._licentie(c.g.all('/subscribedSkus'))['intune']:
        return {'intune': False, 'sets': [], 'apps': [], 'profielen': []}
    f = _basis(c)
    sets = [p for p in f['dc'] if _is_set(p)]
    groepen = _groepen(c, sets)
    namen = {i: g.get('displayName') or i for i, g in groepen.items()}
    weg = {(_doel(a).get('groupId')) for p in sets for a in p.get('assignments') or []} - set(namen) - {None, ''}   # uitgesloten groepen
    namen |= _groepnamen(c, weg)
    r = parallel({p['id']: (lambda p=p: _een(c, p, f, groepen, namen)) for p in sets}) if sets else {}
    for x in r.values():
        if isinstance(x, Exception):
            raise x
    gebruikt = {x['inschrijving']['id'] for x in r.values() if x['inschrijving']}
    return {'intune': True, 'gekoppeld': f['gekoppeld'], 'proffout': f['proffout'], 'sets': sorted(r.values(), key=lambda x: x['name'].lower()),
            'apps': _lijst(f['apps']),
            'profielen': [{'id': x['id'], 'name': x.get('displayName') or '', 'devices': x.get('enrolledDeviceCount') or 0, 'vrij': x['id'] not in gebruikt} for x in f['prof']],
            'bekend': [{'pkg': k, 'name': n, 'groep': g, 'system': k in SYSTEEM} for bron in (PLAY, SYSTEEM) for k, (n, g) in bron.items()],
            'camera': sorted(CAMERA, key=lambda x: x not in SYSTEEM), 'bestanden': sorted(BESTANDEN, key=lambda x: x != 'com.sec.android.app.myfiles'),
            'intuneUrl': f'https://intune.microsoft.com/{c.tid}/#view/Microsoft_Intune_DeviceSettings/AppsMenu/~/allApps', 'browsers': BROWSERS, 'instellingen': V.definitie(), 'slot': S.definitie(), 'merken': M.definitie(), 'standaard': V.lees({}), 'schermen': [{'v': k, 'l': t} for k, t in STANDEN.items()], 'iconen': [{'v': k, 'l': t} for k, t in ICONEN.items()]}


@api('tablet.stand')
def tablet_stand(c: Ctx, b: dict) -> dict:
    """Alleen lezen: alle kiosksets voor Android-tablets van deze klant, met apps, rechten, tablets en wat er niet klopt."""
    return _probeer(c, lambda: c.t.cache('tablet.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


def _profiel(c: Ctx, pid) -> dict:
    if not re.fullmatch(r'[\w-]{1,64}', str(pid or '')):
        raise ApiFout('Kies een set.')
    p = next((x for x in _probeer(c, lambda: c.g.all(DC + '?$expand=assignments')) if x['id'] == pid), None)
    if not p or not _is_set(p):
        raise ApiFout('Deze set staat niet meer in Intune. Klik op Vernieuwen.')
    return p


# Alle instellingen in gewone taal, per groep: (veld, naam). Wat hier niet staat, komt onder Overig met de naam van Microsoft.
NAMEN = (
    ('Startscherm', (('kioskModeUseManagedHomeScreenApp', 'Soort kiosk'), ('kioskModeApps', 'Apps'), ('kioskModeManagedFolders', 'Mappen'), ('kioskModeAppPositions', 'Vaste plekken'), ('kioskModeAppOrderEnabled', 'Eigen volgorde'),
                     ('kioskModeLockHomeScreen', 'Startscherm vastgezet'), ('kioskModeScreenOrientation', 'Schermstand'), ('kioskModeIconSize', 'Grootte van de apps'), ('kioskModeWallpaperUrl', 'Achtergrond'),
                     ('kioskModeGridWidth', 'Kolommen'), ('kioskModeGridHeight', 'Rijen'), ('kioskModeShowAppNotificationBadge', 'Aantal meldingen op de app'), ('kioskModeVirtualHomeButtonEnabled', 'Startknop op het scherm'),
                     ('isKioskModeExitCodeSet', 'Beheercode om de kiosk te verlaten'), ('kioskModeManagedHomeScreenSignInEnabled', 'Aanmelden op het startscherm'), ('kioskModeManagedHomeScreenAutoSignout', 'Vanzelf afmelden'),
                     ('kioskModeScreenSaverConfigurationEnabled', 'Schermbeveiliging'))),
    ('Wat de medewerker zelf kan', (('kioskModeWiFiConfigurationEnabled', 'Wifi kiezen in het menu'), ('kioskModeWifiAllowedSsids', 'Alleen deze netwerken'), ('kioskModeFlashlightConfigurationEnabled', 'Zaklamp in het menu'),
                                    ('kioskModeMediaVolumeConfigurationEnabled', 'Volume in het menu'), ('kioskModeBluetoothConfigurationEnabled', 'Bluetooth in het menu'), ('kioskModeShowDeviceInfo', 'Toestelgegevens in het menu'),
                                    ('kioskModeManagedSettingsEntryDisabled', 'Menu verborgen'), ('kioskCustomizationStatusBar', 'Statusbalk'), ('kioskCustomizationSystemNavigation', 'Knoppen onderin'),
                                    ('networkEscapeHatchAllowed', 'Netwerk kiezen als de tablet bij het opstarten geen verbinding heeft'))),
    ('Geblokkeerd', (('wifiBlockEditConfigurations', 'Wifi-netwerken wijzigen'), ('wifiBlockEditPolicyDefinedConfigurations', 'Vaste netwerken van het beheer wijzigen'), ('bluetoothBlockConfiguration', 'Bluetooth instellen'),
                     ('bluetoothBlockContactSharing', 'Contacten delen via bluetooth'), ('cameraBlocked', 'Camera'), ('volumeBlockAdjustment', 'Volume wijzigen'), ('microphoneForceMute', 'Microfoon'), ('screenCaptureBlocked', 'Schermafdrukken'),
                     ('statusBarBlocked', 'Statusbalk'), ('systemWindowsBlocked', 'Meldingsvensters van Android'), ('kioskCustomizationDeviceSettingsBlocked', 'Instellingen van Android'),
                     ('kioskCustomizationPowerButtonActionsBlocked', 'Menu van de aan-uitknop'), ('factoryResetBlocked', 'Terugzetten naar fabrieksinstellingen'), ('storageBlockExternalMedia', 'Geheugenkaart'),
                     ('storageBlockUsbFileTransfer', 'Bestanden overzetten via usb'), ('cellularBlockWiFiTethering', 'Internet delen'), ('dataRoamingBlocked', 'Internet in het buitenland'), ('usersBlockAdd', 'Gebruikers toevoegen'),
                     ('usersBlockRemove', 'Gebruikers verwijderen'), ('accountsBlockModification', 'Accounts wijzigen'), ('dateTimeConfigurationBlocked', 'Datum en tijd wijzigen'), ('nfcBlockOutgoingBeam', 'Delen via nfc'))),
    ('Vergrendeling', (('passwordRequiredType', 'Wat de tablet vraagt'), ('passwordMinimumLength', 'Minimale lengte'), ('passwordBlockKeyguard', 'Vergrendelscherm overslaan'), ('passwordBlockKeyguardFeatures', 'Niet toegestaan op het vergrendelscherm'),
                       ('passwordMinutesOfInactivityBeforeScreenTimeout', 'Scherm uit na (minuten)'), ('passwordSignInFailureCountBeforeFactoryReset', 'Tablet wissen na foute pogingen'), ('passwordExpirationDays', 'Opnieuw kiezen na (dagen)'),
                       ('passwordPreviousPasswordCountToBlock', 'Aantal vorige dat niet opnieuw mag'), ('passwordRequireUnlock', 'Pincode naast biometrie'))),
    ('Apps en updates', (('appsDefaultPermissionPolicy', 'Rechten van apps'), ('appsAutoUpdatePolicy', 'Apps bijwerken'), ('appsAllowInstallFromUnknownSources', 'Apps buiten Google Play'), ('playStoreMode', 'Google Play'),
                         ('systemUpdateInstallType', 'Android bijwerken'), ('systemUpdateWindowStartMinutesAfterMidnight', 'Bijwerken vanaf (minuten na middernacht)'), ('systemUpdateWindowEndMinutesAfterMidnight', 'Bijwerken tot (minuten na middernacht)'),
                         ('securityDeveloperSettingsEnabled', 'Ontwikkelaarsopties en veilige modus'), ('securityRequireVerifyApps', 'Apps controleren op virussen'), ('stayOnModes', 'Scherm blijft aan bij opladen'))),
)
WOORD = {'multiAppMode': 'Meerdere apps', 'singleAppMode': 'Een app', 'dedicatedDevice': 'Toegewezen apparaat', 'fullyManaged': 'Volledig beheerd', 'autoRotate': 'Draait mee', 'landscape': 'Liggend', 'portrait': 'Staand',
         'smallest': 'Heel klein', 'small': 'Klein', 'regular': 'Normaal', 'large': 'Groot', 'largest': 'Extra groot', 'notificationsAndSystemInfoEnabled': 'Met meldingen', 'systemInfoOnly': 'Alleen tijd, wifi en batterij',
         'homeButtonOnly': 'Alleen de startknop', 'navigationEnabled': 'Alle knoppen', 'autoGrant': 'Vanzelf toestaan', 'autoDeny': 'Vanzelf weigeren', 'prompt': 'De tablet vraagt het', 'wiFiOnly': 'Alleen via wifi', 'always': 'Altijd',
         'never': 'Nooit', 'userChoice': 'De gebruiker kiest', 'allowList': 'Alleen toegestane apps', 'blockList': 'Alles behalve geblokkeerde apps', 'automatic': 'Vanzelf', 'postpone': '30 dagen uitstellen', 'windowed': 'Alleen in een vast tijdvak',
         'deviceDefault': 'Standaard van het toestel', 'numericComplex': 'Pincode zonder makkelijke reeks', 'numeric': 'Pincode', 'alphanumeric': 'Wachtwoord met letters en cijfers', 'alphabetic': 'Wachtwoord met letters',
         'alphanumericWithSymbols': 'Wachtwoord met letters, cijfers en leestekens', 'required': 'Pincode, wachtwoord of patroon', 'lowSecurityBiometric': 'Eenvoudige biometrie', 'customPassword': 'Wachtwoord met eigen eisen',
         'daily': 'Minstens een keer per dag', 'fingerprint': 'vingerafdruk', 'face': 'gezicht', 'iris': 'oogscan', 'biometrics': 'alle biometrie', 'unredactedNotifications': 'inhoud van meldingen', 'notifications': 'meldingen',
         'trustAgents': 'Smart Lock', 'remoteInput': 'antwoorden vanuit een melding', 'camera': 'camera', 'allFeatures': 'alles'}


def _tekst(v) -> str:
    if isinstance(v, bool):
        return 'ja' if v else 'nee'
    if isinstance(v, list):
        return ', '.join(x for x in map(_tekst, v) if x)
    if isinstance(v, dict):
        d = v.get('item') or v
        return str(d.get('name') or d.get('folderName') or d.get('label') or d.get('package') or d.get('appId') or ', '.join(f'{k}: {_tekst(x)}' for k, x in d.items() if not k.startswith('@') and x not in (None, '', [])))
    return WOORD.get(str(v), str(v))


def alle_instellingen(p: dict) -> list[dict]:
    """Alles wat in het profiel staat. Niet ingesteld = niet genoemd; de beheercode zelf nooit."""
    from .h_beleiduitleg import _woorden
    weg = {'id', 'displayName', 'description', 'version', 'assignments', 'roleScopeTagIds', 'supportsScopeTags', 'createdDateTime', 'lastModifiedDateTime', 'kioskModeExitCode', 'enrollmentProfile',
           'deviceManagementApplicabilityRuleOsEdition', 'deviceManagementApplicabilityRuleOsVersion', 'deviceManagementApplicabilityRuleDeviceMode'}
    gezet = {k: v for k, v in p.items() if k not in weg and not k.startswith('@') and '@odata' not in k and v not in (None, '', [], {}, 'notConfigured')}
    uit = []
    for titel, velden in NAMEN:
        r = [{'l': naam, 'v': _tekst(gezet.pop(k))} for k, naam in velden if k in gezet]
        if r:
            uit.append({'titel': titel, 'regels': r})
    rest = [{'l': _woorden(k), 'v': _tekst(v)} for k, v in gezet.items() if v is not False]
    return uit + ([{'titel': 'Overig (namen van Microsoft)', 'regels': rest}] if rest else [])


@api('tablet.alles')
def tablet_alles(c: Ctx, b: dict) -> dict:
    """{id}: alle instellingen van het profiel in gewone taal, ook wat dit scherm zelf niet kan wijzigen."""
    return {'groepen': alle_instellingen(_profiel(c, b.get('id')))}


# ---------------------------------------------------------------- apps
def _app_zeker(c: Ctx, app: dict, per: dict) -> dict:
    """Zorgt dat de app in Intune staat: een systeem-app maken, of een app uit Google Play goedkeuren en ophalen."""
    pkg = app['pkg']
    if pkg in per:
        return per[pkg]
    if app.get('system'):
        x = c.g.post(APPS, {'@odata.type': G + 'androidManagedStoreApp', 'displayName': app['name'], 'publisher': SYSTEEM.get(pkg, ('', 'Android'))[1], 'description': UITLEG,
                            'appIdentifier': pkg, 'isSystemApp': True})
        wacht_op_publicatie(c, x['id'])
        per[pkg] = {**app, 'id': x['id'], 'soort': 'Op het toestel', 'assignments': []}
        c.L(f"Systeem-app '{app['name']}' toegevoegd aan Intune.")
        return per[pkg]
    try:
        c.g.post(STORE + '/approveApps', {'packageIds': ['app:' + pkg], 'approveAllPermissions': True})
    except ApiFout as e:
        if e.status in (401, 403):
            raise
        try:   # Microsoft heeft twee manieren om een app toe te voegen; niet elke koppeling kent de eerste nog
            c.g.post(STORE + '/addApps', {'productIds': ['app:' + pkg]})
        except ApiFout as e2:
            if e2.status in (401, 403):
                raise
            raise ApiFout(f"'{app['name']}' ({pkg}) is niet toe te voegen: Google Play kent de app niet, of hij is in Nederland niet voor bedrijven te krijgen. Controleer de link. "
                          f"Lukt het daarna nog niet, voeg hem dan toe in Intune en klik hier op 'Ophalen uit Intune'. ({str(e)[:160]})", e.status) from None
    for i in range(20):
        if i % 6 == 0:
            try:
                c.g.post(STORE + '/syncApps', {})
            except ApiFout as e:   # er loopt al een synchronisatie
                log.info('Google Play synchroniseren: %s', e)
        x = next((a for a in _apps(c) if a['pkg'] == pkg), None)
        if x:
            per[pkg] = x
            c.L(f"App '{x['name']}' uit Google Play toegevoegd aan Intune.")
            return x
        time.sleep(5)
    try:
        st = str((c.g.get(STORE) or {}).get('lastAppSyncStatus') or '')
    except ApiFout:
        st = ''
    reden = {'credentialsNotValid': ' De koppeling met Google Play is verlopen: vernieuw die in Intune.', 'androidForWorkApiError': ' Google Play gaf een storing.'}.get(st, '')
    raise ApiFout(f"'{app['name']}' is goedgekeurd in Google Play, maar staat nog niet in Intune. Dat duurt soms een kwartier. Probeer het daarna opnieuw.{reden}")


@api('tablet.app')
def tablet_app(c: Ctx, b: dict) -> dict:
    """{link, name?, system?}: app zoeken voor de set. Er verandert nog niets: de app komt pas in Intune bij het uitrollen."""
    p = pakket(b.get('link'))
    if not p:
        raise ApiFout('Plak de link van de app uit Google Play. Die begint met https://play.google.com/store/apps/details?id=')
    naam = (PLAY.get(p) or SYSTEEM.get(p) or ('',))[0]
    systeem = bool(b.get('system')) or p in SYSTEEM
    eigen = ' '.join(str(b.get('name') or '').split())[:100]
    info = None if systeem else PL.app_info(p)
    if not systeem and info is None and p not in PLAY:
        raise ApiFout('Deze app staat niet in Google Play. Controleer de link. Een app die speciaal voor deze klant is gemaakt, voeg je eenmalig toe in Intune; klik daarna op \'Ophalen uit Intune\'.')
    return {'pkg': p, 'name': eigen or naam or (info or {}).get('name') or p, 'system': systeem, 'maker': (info or {}).get('maker', ''), 'icon': (info or {}).get('icon', '')}


@api('tablet.zoek')
def tablet_zoek(c: Ctx, b: dict) -> dict:
    """{q}: apps in Google Play bij een naam. Alleen de zoekterm gaat naar Google."""
    q = str(b.get('q') or '').strip()
    if len(q) < 2:
        return {'apps': []}
    if pakket(q) and ('play.google.com' in q or q.count('.') >= 2):   # een geplakte link of pakketnaam
        return {'apps': [tablet_app(c, {'link': q})]}
    return {'apps': [{**a, 'system': False} for a in PL.zoek(q)]}


@api('tablet.app.erbij')
def tablet_app_erbij(c: Ctx, b: dict) -> dict:
    """{pkg, name, system?}: de app nu al in Intune zetten (nog voor niemand verplicht), zodat meteen duidelijk is of het lukt."""
    p = pakket(b.get('pkg'))
    if not p:
        raise ApiFout('Kies een app.')
    if not str((_probeer(c, lambda: c.g.get(STORE)) or {}).get('bindStatus') or '').startswith('bound'):
        raise ApiFout('Google Play is bij deze klant nog niet aan Intune gekoppeld.')
    per = {a['pkg']: a for a in _probeer(c, lambda: _apps(c))}
    x = _probeer(c, lambda: _app_zeker(c, {'pkg': p, 'name': ' '.join(str(b.get('name') or '').split())[:100] or p, 'system': bool(b.get('system')) or p in SYSTEEM}, per))
    c.t.weg('tablet.stand', 'in.apps')
    return {'pkg': p, 'name': x.get('name') or p, 'soort': x.get('soort') or 'Google Play', 'system': bool(x.get('system'))}


@api('tablet.sync')
def tablet_sync(c: Ctx, b: dict) -> dict:
    """Apps die iemand in Intune of Google Play toevoegde (eigen app, webapp) ophalen."""
    voor = {a['pkg'] for a in _probeer(c, lambda: _apps(c))}
    try:
        _probeer(c, lambda: c.g.post(STORE + '/syncApps', {}))
    except ApiFout as e:
        log.info('Google Play synchroniseren: %s', e)   # er loopt er al een
    l = []
    for i in range(6):
        l = _probeer(c, lambda: _apps(c))
        if {a['pkg'] for a in l} - voor:
            break
        time.sleep(5)
    c.t.weg('tablet.stand', 'in.apps')
    return {'apps': _lijst(l), 'nieuw': [a['name'] for a in l if a['pkg'] not in voor]}


def _verplicht(c: Ctx, app: dict, doelen: list[dict]) -> bool:
    """De app verplicht maken voor deze tablets; toewijzingen voor anderen blijven staan."""
    nu = app['assignments']
    if all(any(_sleutel(_doel(a)) == _sleutel(t) and a.get('intent') == 'required' for a in nu) for t in doelen):
        return False
    zelf = {_sleutel(t) for t in doelen}
    _zet_toewijzing(c, app, [a for a in nu if _sleutel(_doel(a)) not in zelf] + [{'intent': 'required', 'target': t} for t in doelen])
    return True


def _zet_toewijzing(c: Ctx, app: dict, lijst: list[dict]) -> None:
    body = {'mobileAppAssignments': [{'@odata.type': G + 'mobileAppAssignment', **{x: a[x] for x in ('intent', 'target', 'settings') if a.get(x) is not None}} for a in lijst]}
    K._nog_eens(lambda: c.g.post(f"{APPS}/{app['id']}/assign", body))
    app['assignments'] = lijst


# ---------------------------------------------------------------- maken en wijzigen
def _inschrijf_zeker(c: Ctx, naam: str, pid: str, dagen: int, f: dict) -> dict:
    x = next((p for p in f['prof'] if p['id'] == pid or not pid and p.get('displayName') == naam), None)
    if pid and not x:
        raise ApiFout('Dit inschrijfprofiel bestaat niet meer. Klik op Vernieuwen.')
    if not x:
        x = c.g.post(INSCHRIJF, {'displayName': naam, 'description': UITLEG, 'enrollmentMode': 'corporateOwnedDedicatedDevice', 'enrollmentTokenType': 'default'})
        c.L(f"Inschrijfprofiel '{naam}' aangemaakt.")
    if not x.get('tokenValue'):
        K._nog_eens(lambda: c.g.post(f"{INSCHRIJF}/{x['id']}/createToken", {'tokenValidityInSeconds': dagen * 86400}))
    return x


def _groep(c: Ctx, naam: str, profiel: str) -> str:
    """Dynamische groep: elke tablet die met dit inschrijfprofiel binnenkomt, hoort er vanzelf bij."""
    g = next(iter(c.g.all(f"/groups?$filter=displayName eq '{naam}'&$select=id,displayName,membershipRule")), None)
    regel = '(device.enrollmentProfileName -eq "' + profiel.replace('"', '') + '")'
    if g:
        if g.get('membershipRule') != regel:
            raise ApiFout(f"Er is al een groep '{naam}' die niet bij dit inschrijfprofiel hoort. Kies een andere naam voor de set.")
        return g['id']
    try:
        return c.g.post('/groups', {'displayName': naam, 'description': UITLEG, 'mailNickname': 'tablets' + uuid.uuid4().hex[:10], 'mailEnabled': False, 'securityEnabled': True,
                                    'groupTypes': ['DynamicMembership'], 'membershipRule': regel, 'membershipRuleProcessingState': 'On'})['id']
    except ApiFout as e:
        if re.search(r'licen|premium|dynamic', str(e), re.I):
            raise ApiFout('De groep die zichzelf met nieuwe tablets vult, heeft Entra ID P1 nodig. Dat zit in Microsoft 365 Business Premium.', e.status) from None
        raise


def _toewijzen(c: Ctx, pid: str, doelen: list[dict]) -> None:
    K._nog_eens(lambda: c.g.post(f'{DC}/{pid}/assign', {'assignments': [{'target': t} for t in doelen]}))


def _hernoem(c: Ctx, f: dict, oud: dict, van: str, naar: str) -> None:
    """Groep en vast wifi-netwerk van een eigen set krijgen dezelfde naam. Het inschrijfprofiel niet: daaraan herkent Microsoft de tablets."""
    for q in f['dc']:
        if q.get('@odata.type') == WIFI and q.get('displayName') == van + ' wifi':
            _probeer(c, lambda q=q: c.g.patch(f"{DC}/{q['id']}", {'@odata.type': WIFI, 'displayName': naar + ' wifi'}))
            q['displayName'] = naar + ' wifi'
    for i, g in _groepen(c, [oud]).items():
        if g.get('displayName') == van:
            _probeer(c, lambda i=i: c.g.patch(f'/groups/{i}', {'displayName': naar}))


def _netwerk(c: Ctx, naam: str, net: dict, doelen: list[dict], f: dict) -> None:
    """Vast netwerk, zodat een tablet op kantoor vanzelf verbindt. Andere netwerken kiezen kan daarnaast gewoon."""
    oud = next((p for p in f['dc'] if p.get('@odata.type') == WIFI and p.get('displayName') == naam + ' wifi'), None)
    body = {'@odata.type': WIFI, 'displayName': naam + ' wifi', 'description': UITLEG, 'roleScopeTagIds': ['0'], 'networkName': net['ssid'], 'ssid': net['ssid'], 'connectAutomatically': True,
            'connectWhenNetworkNameIsHidden': net['hidden'], 'wiFiSecurityType': 'wpaPersonal' if net['wachtwoord'] else 'open', 'proxySettings': 'none',
            **({'preSharedKey': net['wachtwoord'], 'preSharedKeyIsSet': True} if net['wachtwoord'] else {})}
    if oud:
        c.g.patch(f"{DC}/{oud['id']}", body)
    pid = oud['id'] if oud else c.g.post(DC, body)['id']
    _toewijzen(c, pid, doelen)
    c.L(f"Wifi-netwerk '{net['ssid']}' klaargezet voor de tablets.")


def _nieuwe_doelen(lijst) -> list[dict] | None:
    """[{kind: group|exclude|all_devices, groupId}] uit het scherm -> doelen voor Microsoft; None = niet gewijzigd."""
    if lijst is None:
        return None
    uit = []
    for t in lijst:
        if t.get('kind') not in ('group', 'exclude', 'all_devices') or t.get('kind') != 'all_devices' and not re.fullmatch(r'[\w-]{1,64}', str(t.get('groupId') or '')):
            raise ApiFout('Kies voor welke tablets dit geldt: een groep of alle apparaten.')
        x = _intune_doel(t)
        if _sleutel(x) not in {_sleutel(y) for y in uit}:
            uit.append(x)
    if not any('exclusion' not in t['@odata.type'] for t in uit):
        raise ApiFout('Kies minimaal één groep tablets. Zonder groep doet het profiel niets.')
    return uit


def _uitvoeren(c: Ctx, s: dict, pid: str, inschrijf: str, dagen: int, wie: list | None = None) -> dict:
    klussen.stap(c, 'Kijken wat er nu staat', 0.05)
    f = _probeer(c, lambda: _basis(c))
    if not f['gekoppeld']:
        raise ApiFout('Google Play is bij deze klant nog niet aan Intune gekoppeld. Dat is eenmalig en kan alleen in het beheercentrum van Intune: Apparaten > Android > Inschrijving > Beheerde Google Play.')
    oud = next((p for p in f['dc'] if p['id'] == pid), None) if pid else None
    if pid and not oud:
        raise ApiFout('Deze set staat niet meer in Intune. Klik op Vernieuwen.')
    naam = oud['displayName'] if oud else VOOR + s['name']
    if not oud and any(p.get('displayName') == naam for p in f['dc']):
        raise ApiFout(f"Er is al een set '{s['name']}'. Kies een andere naam, of wijzig de bestaande.")
    per = {a['pkg']: a for a in f['apps']}
    nodig = [{'pkg': MHS, 'name': 'Managed Home Screen'}, *s['apps']] + ([{'pkg': k, 'name': n, 'system': True} for k, n in KOPPELEN.items()] if s['bluetooth'] else [])
    for i, a in enumerate(nodig):
        klussen.stap(c, f"App klaarzetten: {a['name']}", 0.1 + 0.35 * i / len(nodig))
        x = _probeer(c, lambda a=a: _app_zeker(c, a, per))
        a.update(publisher=x.get('publisher') or '', url=x.get('url') or '')
    if oud:
        was = _doelen(oud)
        doelen = was if wie is None else [t for t in wie if 'exclusion' not in t['@odata.type']]
        if not doelen:
            raise ApiFout('Dit profiel is aan geen enkele tablet toegewezen. Kies eerst bij Voor welke tablets een groep.')
        klussen.stap(c, 'Kioskprofiel bijwerken', 0.55)
        patch = wijziging(s, oud)
        if len(patch) > 1:   # meer dan alleen het soort profiel
            _probeer(c, lambda: c.g.patch(f'{DC}/{pid}', patch))
        if patch.get('displayName'):
            if naam.startswith(VOOR):
                _hernoem(c, f, oud, naam, patch['displayName'])
            M.hernoem(c, f, naam, patch['displayName'])
        naam = patch.get('displayName') or naam
        if wie is not None and {_sleutel(t) for t in wie} != {_sleutel(_doel(a)) for a in oud.get('assignments') or []}:
            klussen.stap(c, 'Toewijzen aan de tablets', 0.6)
            _probeer(c, lambda: _toewijzen(c, pid, wie))
    else:
        klussen.stap(c, 'Inschrijfprofiel met QR-code', 0.5)
        ins = _probeer(c, lambda: _inschrijf_zeker(c, naam, inschrijf, dagen, f))
        klussen.stap(c, 'Groep voor de tablets', 0.55)
        doelen = [{'@odata.type': G + 'groupAssignmentTarget', 'groupId': _probeer(c, lambda: _groep(c, naam, ins.get('displayName') or naam))}]
        klussen.stap(c, 'Kioskprofiel maken', 0.6)
        pid = _probeer(c, lambda: c.g.post(DC, naar_intune(s)))['id']
        try:
            _probeer(c, lambda: _toewijzen(c, pid, doelen))
        except ApiFout:   # niets half achterlaten
            c.g.delete(f'{DC}/{pid}')
            raise
    toew = (wie if wie is not None else [_doel(a) for a in oud.get('assignments') or []]) if oud else doelen
    for i, a in enumerate(nodig):
        klussen.stap(c, f"Verplicht stellen: {a['name']}", 0.65 + 0.25 * i / len(nodig))
        _probeer(c, lambda a=a: _verplicht(c, per[a['pkg']], doelen))
    klussen.stap(c, 'Merkprofiel voor de rechten', 0.9)
    merktekst = M.uitvoeren(c, s['merken'], naam, doelen, toew, {_sleutel(t) for t in was} if oud else set(), f, per)
    if oud and naam.startswith(VOOR):   # alleen in onze eigen groep: een app die eraf is, hoeft daar ook niet meer verplicht te zijn
        weg = {pakket(a.get('appId')) for a in oud.get('kioskModeApps') or []} - {a['pkg'] for a in nodig}
        ander = {_sleutel(t) for p in f['dc'] if p['id'] != pid and _is_set(p) for t in _doelen(p)}   # groepen die nog bij een andere set horen
        blijft = {_sleutel(t) for t in doelen}
        af = {_sleutel(t) for t in was} - blijft - ander
        for k in [x for x in {*weg, *(a['pkg'] for a in nodig), *M.PAKKETTEN} if x in per]:
            a = per[k]
            houd = [t for t in a['assignments'] if _sleutel(_doel(t)) not in (af | blijft if k in weg else af)]
            if len(houd) != len(a['assignments']):
                _probeer(c, lambda a=a, houd=houd: _zet_toewijzing(c, a, houd))
    if s['netwerk']:
        klussen.stap(c, 'Wifi-netwerk', 0.95)
        _probeer(c, lambda: _netwerk(c, naam, s['netwerk'], doelen, f))
    elif oud:
        vast = next((q for q in f['dc'] if q.get('@odata.type') == WIFI and q.get('displayName') == naam + ' wifi'), None)
        if vast and s['netwerkWeg']:
            _probeer(c, lambda: c.g.delete(f"{DC}/{vast['id']}"))
            c.L(f"Vast wifi-netwerk '{vast.get('ssid') or vast.get('networkName')}' weggehaald bij de tablets.")
        elif vast and wie is not None:   # het vaste netwerk gaat mee naar de nieuwe groep
            _probeer(c, lambda: _toewijzen(c, vast['id'], doelen))
    c.t.weg('tablet.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'groepen')
    c.L(f"Tabletset '{s['name'] or naam}' {'bijgewerkt' if oud else 'aangemaakt'} met {len(s['apps'])} apps.")
    return {'id': pid, 'merk': merktekst, 'tekst': ' '.join(['Bijgewerkt. Tablets die aan staan, nemen het meestal binnen een paar uur over; opnieuw opstarten gaat sneller.' if oud else
                                                                'Klaar. Maak nu de instructie met de QR-code en schrijf eerst één tablet in.', *merktekst])}


@api('tablet.zet')
def tablet_zet(c: Ctx, b: dict) -> dict:
    """{spec, id?, inschrijf?, dagen?, doelen?}: een set maken of wijzigen (klus). doelen = alleen bij wijzigen, als het voor andere tablets moet gelden."""
    spec = b.get('spec') or {}
    pid = str(b.get('id') or '')
    s = keur({**spec, 'id': pid})
    try:
        dagen = max(1, min(3650, int(b.get('dagen') or 365)))
    except (TypeError, ValueError):
        raise ApiFout('Kies hoe lang de QR-code geldig is.') from None
    wie = _nieuwe_doelen(b.get('doelen')) if pid else None
    return klussen.start(c, 'Android-tablets', [s], lambda sub, x: _uitvoeren(sub, x, pid, str(b.get('inschrijf') or ''), dagen, wie), lambda x: x['name'] or 'Tablets', tegelijk=1)


@api('tablet.herstel')
def tablet_herstel(c: Ctx, b: dict) -> dict:
    """{id, wifi?}: dezelfde keuzes opnieuw opslaan zodat ontbrekende onderdelen worden aangevuld; wifi = medewerkers mogen zelf een netwerk kiezen."""
    p = _profiel(c, b.get('id'))
    s = lees_spec(p)
    nu = next((x for x in tablet_stand(c, {})['sets'] if x['id'] == p['id']), None)
    mist = [y['merk'] for y in (nu or {}).get('problemen') or [] if y.get('merk')]
    return tablet_zet(c, {'id': p['id'], 'spec': {**s, 'velden': {}, 'merken': nu['spec']['merken'] + mist if mist else None, 'wifi': s['wifi'] or bool(b.get('wifi'))}})


@api('tablet.weg')
def tablet_weg(c: Ctx, b: dict) -> dict:
    """{id}: een set van de app verwijderen. Staan er nog tablets in, dan blijven de groep en het inschrijfprofiel staan."""
    p = _profiel(c, b.get('id'))
    naam = str(p.get('displayName') or '')
    if not naam.startswith(VOOR):
        raise ApiFout('Deze set is niet met de app gemaakt. Verwijder hem bij Configuratieprofielen.')
    f = _probeer(c, lambda: _basis(c))
    groepen = _groepen(c, [p])
    ins = _inschrijving(p, f, groepen)
    zelf = {_sleutel(t) for t in _doelen(p)}
    for a in f['apps']:
        houd = [t for t in a['assignments'] if _sleutel(_doel(t)) not in zelf]
        if len(houd) != len(a['assignments']):
            _probeer(c, lambda a=a, houd=houd: _zet_toewijzing(c, a, houd))
    for q in f['dc']:
        if q.get('displayName') == naam + ' wifi' and q.get('@odata.type') == WIFI:
            _probeer(c, lambda q=q: c.g.delete(f"{DC}/{q['id']}"))
    M.weg(c, f, naam)
    _probeer(c, lambda: c.g.delete(f"{DC}/{p['id']}"))
    leeg = not ins or not any(d.get('enrollmentProfileName') == ins['name'] for d in f['dev'])
    if leeg:
        if ins and (ins['name'] == naam or any(q['id'] == ins['id'] and q.get('description') == UITLEG for q in f['prof'])):
            _probeer(c, lambda: c.g.delete(f"{INSCHRIJF}/{ins['id']}"))
        for i, g in groepen.items():
            if g.get('displayName') == naam:
                _probeer(c, lambda i=i: c.g.delete(f'/groups/{i}'))
    c.t.weg('tablet.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'groepen')
    c.L(f"Tabletset '{naam}' verwijderd uit Intune." + ('' if leeg else ' De groep en het inschrijfprofiel staan er nog, omdat er tablets mee zijn ingeschreven.'))
    return {'leeg': leeg}


# ---------------------------------------------------------------- QR-code en instructie
@api('tablet.qr')
def tablet_qr(c: Ctx, b: dict) -> dict:
    """{inschrijf}: QR-code en code van het inschrijfprofiel (alleen getoond, niet bewaard)."""
    if not re.fullmatch(r'[\w-]{1,64}', str(b.get('inschrijf') or '')):
        raise ApiFout('Kies een inschrijfprofiel.')
    return in_android_qr(c, {'id': b['inschrijf']})


@api('tablet.pdf')
def tablet_pdf(c: Ctx, b: dict) -> dict:
    """{id, inschrijf}: instructie voor de medewerker met de QR-code en de stappen, ook voor afw#setup. Komt in Downloads."""
    from .h_tablets_pdf import maak_pdf
    s = lees_spec(_profiel(c, b.get('id')))
    nu = next((x for x in tablet_stand(c, {})['sets'] if x['id'] == b.get('id')), None) or {}
    s['rechtenZelf'] = not nu.get('merken') or not all(x['geregeld'] for x in nu['merken'])
    q = tablet_qr(c, b)
    if not q['qr'] or not q['token']:
        raise ApiFout('De QR-code is verlopen of ingetrokken. Maak eerst een nieuwe code.')
    veilig = re.sub(r'[^\w-]+', '-', f"{c.naam}-{s['name']}").strip('-')[:80]
    return {'path': _opslaan(f'Tablet-inschrijven-{veilig}.pdf', maak_pdf(c.naam, s, q))}
