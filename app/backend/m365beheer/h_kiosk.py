"""Kioskcomputers met Windows 11 (v2.167, 'kiosk.', Microsoft 365 > Apparaten > Kioskcomputers): een paar accounts zien alleen de gekozen programma's.

Waarom niet het sjabloon Kiosk van Intune: dat maakt een kiosk met meer programma's alleen voor Windows 10 (startmenu als XML met tegels). Windows 11 wil een
Assigned Access-configuratie met het startmenu als JSON (v5:StartPins), via een eigen OMA-URI. Een taakbalk-XML (TaskbarPinList) doet niets met het startmenu.

Wat de app per kiosk neerzet, alles met dezelfde naam 'Justdata - Kiosk <naam>':
- een groep met de gekozen computers;
- een configuratieprofiel met de Assigned Access-XML (`maak_xml`), en als de collega dat wil Edge als standaardbrowser;
- een script dat ontbrekende snelkoppelingen maakt (een tegel zonder snelkoppeling verschijnt niet), kijkt of de kiosk er echt op staat en anders zelf
  toepast, en terugmeldt wat er mis is (`lees_uitslag`). De keuzes van de collega staan als een regel in dat script: Intune is de enige opslag.
Zo is op het scherm per computer te zien of het werkt, in plaats van 'Geslaagd' of een foutcode van Intune.

Regels van Microsoft: alleen gewone gebruikers (nooit lokale beheerders), werkt vanaf de eerstvolgende aanmelding, één kioskprofiel per computer, en Taakbeheer
gaat in een kiosk altijd uit. De XML is in de test gekeurd met het XML-schema van Microsoft (Scripts/tests/test_kiosk.py). NIET getest op een echte kiosk.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import struct
import uuid
from datetime import datetime, timezone
from xml.sax.saxutils import quoteattr

from . import h_kioskaan as A, h_kiosksso as S, h_klantdatto as D, h_klantstandaard as K, h_printbeheer as P, klussen
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api
from .h_intune import BETA, _groepnamen, _probeer

log = logging.getLogger('m365beheer')
G = '#microsoft.graph.'
VOOR = 'Justdata - Kiosk '
UITLEG = 'Gemaakt door Justdata beheer (Kioskcomputers). Niet handmatig aanpassen.'
DC = BETA + '/deviceManagement/deviceConfigurations'
VOOR_BEELD = 'Justdata - Kioskachtergrond '   # begint bewust anders dan VOOR: dit zijn geen kiosken
SC = BETA + '/deviceManagement/configurationPolicies'
SCRIPTS = BETA + '/deviceManagement/deviceManagementScripts'
APPS = BETA + '/deviceAppManagement/mobileApps'
OMA = './Vendor/MSFT/AssignedAccess/Configuration'
OMA_EDGE = './Device/Vendor/MSFT/Policy/Config/ApplicationDefaults/DefaultAssociationsConfiguration'
OMA_HELLO = './Device/Vendor/MSFT/PassportForWork/{}/Policies/DisablePostLogonProvisioning'
MIN_BUILD = 22621   # Windows 11 22H2: vanaf hier kent Windows v5:StartPins
MERK = '# jd-kiosk:'
UIT = 'JDKIOSK:'

# ---------------------------------------------------------------- programma's
PF, PF86, WIN = '%ProgramFiles%', '%ProgramFiles(x86)%', '%windir%'
ALLE_MENU, EIGEN_MENU = '%ALLUSERSPROFILE%\\Microsoft\\Windows\\Start Menu\\Programs\\', '%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\'
EIGEN = ALLE_MENU + 'Justdata Kiosk\\'
EIGEN_WEB = EIGEN + 'Web\\'   # eigen map sinds v2.173: een andere plek laat Windows de taakbalk opnieuw opbouwen, met het logo
BOUW = 2   # hoger = bestaande kiosken krijgen de knop Bijwerken, ook als de XML gelijk blijft


def _office(exe: str) -> list:
    return [f'{p}\\Microsoft Office\\root\\Office16\\{exe}' for p in (PF, PF86)]


# key: (naam, groep, paden, aumid, snelkoppeling, uitleg). De eerste snelkoppeling is precies wat Windows 11 zelf gebruikt (Export-StartLayout).
CATALOGUS = {
    'edge': ('Microsoft Edge', 'Internet', [PF86 + '\\Microsoft\\Edge\\Application\\msedge.exe', PF86 + '\\Microsoft\\Edge\\Application\\msedge_proxy.exe'], '', ALLE_MENU + 'Microsoft Edge.lnk', ''),
    'chrome': ('Google Chrome', 'Internet', [PF + '\\Google\\Chrome\\Application\\chrome.exe'], '', ALLE_MENU + 'Google Chrome.lnk', ''),
    'word': ('Word', 'Office', _office('WINWORD.EXE'), '', ALLE_MENU + 'Word.lnk', ''),
    'excel': ('Excel', 'Office', _office('EXCEL.EXE'), '', ALLE_MENU + 'Excel.lnk', ''),
    'powerpoint': ('PowerPoint', 'Office', _office('POWERPNT.EXE'), '', ALLE_MENU + 'PowerPoint.lnk', ''),
    'onenote': ('OneNote', 'Office', _office('ONENOTE.EXE'), '', ALLE_MENU + 'OneNote.lnk', ''),
    'outlook': ('Outlook (classic)', 'Office', _office('OUTLOOK.EXE'), '', ALLE_MENU + 'Outlook (classic).lnk', ''),
    'outlooknieuw': ('Outlook (nieuw)', 'Office', [], 'Microsoft.OutlookForWindows_8wekyb3d8bbwe!Microsoft.OutlookforWindows', '', ''),
    'teams': ('Teams', 'Office', [], 'MSTeams_8wekyb3d8bbwe!MSTeams', '', ''),
    'onedrive': ('OneDrive', 'Office', [PF + '\\Microsoft OneDrive\\OneDrive.exe', PF86 + '\\Microsoft OneDrive\\OneDrive.exe'], '', ALLE_MENU + 'OneDrive.lnk',
                 'Kies hieronder Alle mappen, anders zijn de bestanden niet te zien. De app zet de nieuwste OneDrive van Microsoft op de computer, voor alle gebruikers.'),
    'whiteboard': ('Microsoft Whiteboard', 'Office', [], '', '', 'Opent in een eigen venster van Edge. Microsoft is in oktober 2026 gestopt met de losse app voor Windows.'),
    'verkenner': ('Verkenner', 'Windows', [WIN + '\\explorer.exe'], '', EIGEN_MENU + 'File Explorer.lnk', ''),
    'kladblok': ('Kladblok', 'Windows', [WIN + '\\System32\\notepad.exe'], 'Microsoft.WindowsNotepad_8wekyb3d8bbwe!App', '', ''),
    'paint': ('Paint', 'Windows', [], 'Microsoft.Paint_8wekyb3d8bbwe!App', '', ''),
    'rekenmachine': ('Rekenmachine', 'Windows', [], 'Microsoft.WindowsCalculator_8wekyb3d8bbwe!App', '', ''),
    'knippen': ('Knipprogramma', 'Windows', [], 'Microsoft.ScreenSketch_8wekyb3d8bbwe!App', '', ''),
    'toetsenbord': ('Schermtoetsenbord', 'Windows', [WIN + '\\System32\\osk.exe'], '', EIGEN_MENU + 'Accessibility\\On-Screen Keyboard.lnk', ''),
    'mediaspeler': ('Mediaspeler', 'Windows', [], 'Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic', '', ''),
    'wmplayer': ('Windows Media Player (oud)', 'Windows', [PF86 + '\\Windows Media Player\\wmplayer.exe', PF + '\\Windows Media Player\\wmplayer.exe'], '',
                 ALLE_MENU + 'Accessories\\Windows Media Player Legacy.lnk', ''),
    'foxit': ('Foxit PDF Reader', 'Overig', [PF + '\\Foxit Software\\Foxit PDF Reader\\FoxitPDFReader.exe', PF86 + '\\Foxit Software\\Foxit PDF Reader\\FoxitPDFReader.exe'], '',
              ALLE_MENU + 'Foxit PDF Reader\\Foxit PDF Reader.lnk', ''),
    'acrobat': ('Adobe Acrobat', 'Overig', [PF + '\\Adobe\\Acrobat DC\\Acrobat\\Acrobat.exe', PF86 + '\\Adobe\\Acrobat DC\\Acrobat\\Acrobat.exe', PF86 + '\\Adobe\\Acrobat Reader DC\\Reader\\AcroRd32.exe'], '', ALLE_MENU + 'Adobe Acrobat.lnk', ''),
    'rollback': ('Rollback Desktop', 'Overig', [PF + '\\Datto\\Datto Rollback Driver\\RollbackDesktop\\rollbackDesktop.exe'], '', ALLE_MENU + 'Datto\\Rollback Desktop.lnk', 'Onderdeel van Datto.'),
    'agentbrowser': ('Datto Agent Browser', 'Overig', [PF86 + '\\CentraStage\\Gui.exe'], '', ALLE_MENU + 'CentraStage\\Agent Browser.lnk',
                     'Voor beheerders. Datto RMM zelf werkt gewoon door, ook zonder dit programma.'),
}
WEB = {'whiteboard': 'https://whiteboard.cloud.microsoft/'}   # opent als eigen venster in Edge
WHITEBOARD_STORE = '9MSPC6MP8FM4'
# Windows zet deze in een kiosk zelf uit of laat ermee de kiosk omzeilen
NIET = {'taskmgr.exe': 'Taakbeheer: Windows zet dit in een kiosk altijd uit, ook als je het toestaat. Vastgelopen programma\'s sluit je met Alt+F4, of door af te melden.',
        'cmd.exe': 'Opdrachtprompt: hiermee is de kiosk te omzeilen.', 'powershell.exe': 'PowerShell: hiermee is de kiosk te omzeilen.', 'pwsh.exe': 'PowerShell: hiermee is de kiosk te omzeilen.',
        'regedit.exe': 'Register-editor: hiermee is de kiosk te omzeilen.', 'mmc.exe': 'Beheerconsole: hiermee is de kiosk te omzeilen.'}
VERKENNER = {'geen': 'Geen mappen', 'downloads': 'Alleen Downloads', 'usb': 'Downloads en USB-sticks', 'alles': 'Alle mappen'}

_AUMID = re.compile(r'^[A-Za-z0-9.-]+_[a-z0-9]{13}![A-Za-z0-9._-]+$')
_PAD = re.compile(r'^(?:[A-Za-z]:|%[A-Za-z0-9()]+%)\\[^<>"|?*\r\n\t/]+\.exe$', re.I)
_URL = re.compile(r'^https?://[^\s"<>\'`|^]{3,400}$', re.I)
_LNK = re.compile(r'^(?:[A-Za-z]:|%[A-Za-z0-9()]+%)\\[^<>"|?*\r\n\t/]+\.lnk$', re.I)
_NAAM = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$')
_VASTE_MAP = (('c:\\program files (x86)\\', PF86 + '\\'), ('c:\\program files\\', PF + '\\'), ('c:\\programdata\\', '%ALLUSERSPROFILE%\\'), ('c:\\windows\\', WIN + '\\'),
              ('%programw6432%\\', PF + '\\'), ('%systemroot%\\', WIN + '\\'), ('%programdata%\\', '%ALLUSERSPROFILE%\\'), ('%programfiles%\\', PF + '\\'), ('%programfiles(x86)%\\', PF86 + '\\'),
              ('%windir%\\', WIN + '\\'), ('%allusersprofile%\\', '%ALLUSERSPROFILE%\\'), ('%appdata%\\', '%APPDATA%\\'))


def _netjes(pad: str) -> str:
    """Vaste schijfpaden naar de variabelen van Windows, en dubbele schuine strepen en aanhalingstekens weg."""
    p = re.sub(r'\\{2,}', r'\\', str(pad or '').strip().strip('"“”').replace('/', '\\'))
    for oud, nieuw in _VASTE_MAP:
        if p.lower().startswith(oud):
            return nieuw + p[len(oud):]
    m = re.match(r'^C:\\Users\\[^\\]+\\AppData\\Roaming\\(.+)$', p, re.I)
    return '%APPDATA%\\' + m[1] if m else p


def _exe(pad: str) -> str:
    return str(pad or '').lower().rsplit('\\', 1)[-1]


def _bekend(pad: str, aumid: str, naam: str, link: str = '') -> str:
    """Welke catalogus-app is dit? Op programma, anders op Store-naam, anders op gewone naam."""
    exe = _exe(pad)
    if exe == 'gui.exe' and 'centrastage' in pad.lower():
        return 'agentbrowser' if 'monitor' not in (naam + link).lower() else ''
    if exe == 'mspaint.exe':
        return 'paint'
    if exe:
        return next((k for k, x in CATALOGUS.items() if any(_exe(p) == exe for p in x[2]) and not (exe == 'msedge.exe' and re.search('edge (dev|beta|sxs)', pad, re.I))), '')
    if aumid.lower().startswith('microsoft.whiteboard_'):
        return 'whiteboard'
    if aumid:
        return next((k for k, x in CATALOGUS.items() if x[3] and x[3].split('_')[0].lower() == aumid.split('_')[0].lower()), '')
    n = re.sub(r'[^a-z]', '', naam.lower())
    return next((k for k, x in CATALOGUS.items() if n and n in (k, re.sub(r'[^a-z]', '', x[0].lower()))), '')


def _uit_catalogus(k: str) -> dict:
    naam, _, paden, aumid, link, _ = CATALOGUS[k]
    if k in WEB:
        return _website(k, naam, WEB[k])
    return {'key': k, 'name': naam, 'paths': list(paden), 'aumid': aumid, 'link': link, 'args': '', 'url': ''}


def _website(k: str, naam: str, url: str) -> dict:
    """Een website als programma: een snelkoppeling naar Edge die alleen die site opent, zonder adresbalk."""
    return {'key': k, 'name': naam, 'paths': list(CATALOGUS['edge'][2]), 'aumid': '', 'link': EIGEN_WEB + naam + '.lnk', 'args': '', 'url': url}


def _linkargs(a: dict) -> str:
    # altijd het eerste profiel van Edge: dat is het profiel dat vanzelf aanmeldt, en daar hoort de naam op de taakbalk bij (h_kiosksso.appid)
    return '--profile-directory=Default --app=' + a['url'] if a.get('url') else ''


def app_van(x: dict) -> dict:
    """Een keuze van de collega ({key} of {name, path|aumid, link}) als volledig programma. Klopt er iets niet, dan een duidelijke melding."""
    args = str(x.get('args') or '').strip()
    if re.search(r'[<>"\r\n]', args) or len(args) > 400:
        raise ApiFout('Het adres of de toevoeging bij het opstarten bevat tekens die niet mogen.')
    k = str(x.get('key') or '')
    if k in CATALOGUS:
        return {**_uit_catalogus(k), 'args': args}
    naam = re.sub(r'[\\/:*?"<>|\r\n\t]', '', str(x.get('name') or '')).strip()[:60]
    pad, aumid, link = _netjes(x.get('path') or (x.get('paths') or [''])[0]), str(x.get('aumid') or '').strip(), _netjes(x.get('link'))
    if not naam:
        raise ApiFout('Geef elk eigen programma een naam.')
    url = str(x.get('url') or '').strip()
    if url:
        if not _URL.match(url):
            raise ApiFout(f'{naam}: vul het volledige adres van de website in, beginnend met https://.')
        return _website('', naam, url)
    if aumid:
        if not _AUMID.match(aumid):
            raise ApiFout(f"{naam}: '{aumid[:80]}' is geen geldige naam van een Store-app. Die ziet eruit als Uitgever.App_1234567890abc!App.")
        return {'key': '', 'name': naam, 'paths': [], 'aumid': aumid, 'link': '', 'args': args, 'url': ''}
    if _exe(pad) in NIET:
        raise ApiFout(NIET[_exe(pad)])
    if not _PAD.match(pad) or '\\..' in pad:
        raise ApiFout(f'{naam}: vul het volledige pad naar het programma in, eindigend op .exe (bijvoorbeeld C:\\Program Files\\Naam\\programma.exe).')
    if link and not _LNK.match(link):
        link = ''
    return {'key': '', 'name': naam, 'paths': [pad], 'aumid': '', 'link': link or EIGEN + naam + '.lnk', 'args': args, 'url': ''}


def _sid(oid: str) -> str:
    """De naam waaronder Windows een account uit Entra kent: S-1-12-1 plus de vier delen van het object-ID."""
    return 'S-1-12-1-' + '-'.join(str(n) for n in struct.unpack('<4I', uuid.UUID(oid).bytes_le))


def keur(b: dict) -> dict:
    """De keuzes van de collega als vaste opzet ('spec'). Alles wat in de XML en het script komt, gaat hierdoor."""
    naam = re.sub(r'\s+', ' ', str(b.get('name') or '')).strip()
    if not _NAAM.match(naam):
        raise ApiFout('Geef de kiosk een korte naam met alleen letters en cijfers, bijvoorbeeld Digiborden.')
    apps, gezien = [], set()
    for x in b.get('apps') or []:
        a = app_van(x)
        sleutel = a['key'] or a['url'] or a['aumid'].lower() or a['paths'][0].lower()
        if sleutel not in gezien:
            gezien.add(sleutel)
            apps.append(a)
    if not apps:
        raise ApiFout('Kies minimaal één programma.')
    if len(apps) > 60:
        raise ApiFout('Kies hooguit 60 programma\'s.')
    links = [a['link'].lower() for a in apps if a['link']]
    if len(links) != len(set(links)):
        raise ApiFout('Twee eigen programma\'s hebben dezelfde naam of snelkoppeling. Geef ze elk een eigen naam.')
    ids = [a['key'] or a['name'] for a in apps]
    accounts = []
    for u in b.get('users') or []:
        upn = str(u.get('upn') or '').strip()
        if not re.fullmatch(r"[^\s@<>&\"\\]+@[^\s@<>&\"\\]+\.[^\s@<>&\"\\]+", upn) or not P.GUID.match(str(u.get('id') or '')):
            raise ApiFout(f"Het account '{upn[:80]}' klopt niet. Kies het opnieuw uit de lijst.")
        if upn.lower() not in {a['upn'].lower() for a in accounts}:
            accounts.append({'id': str(u['id']).lower(), 'upn': upn, 'name': str(u.get('name') or upn)[:80]})
    if not accounts:
        raise ApiFout('Kies minimaal één account dat op deze computers inlogt.')
    if len(accounts) > 50:
        raise ApiFout('Kies hooguit 50 accounts.')
    start = str(b.get('start') or '')
    pid = str(b.get('pid') or '')
    return {'name': naam, 'pid': pid if P.GUID.match(pid) else str(uuid.uuid4()), 'apps': apps, 'users': accounts, 'start': start if start in ids else '',
            'taskbar': [x for x in b.get('taskbar') or [] if x in ids], 'files': b.get('files') if b.get('files') in VERKENNER else 'downloads', 'edgeDefault': bool(b.get('edgeDefault')) and 'edge' in ids}


# ---------------------------------------------------------------- de XML
def _id(a: dict) -> str:
    return a['key'] or a['name']


def _startmenu(spec: dict) -> str:
    return json.dumps({'pinnedList': [{'desktopAppLink': a['link']} if a['link'] else {'packagedAppId': a['aumid']} for a in spec['apps']]}, ensure_ascii=False, indent=2)


def _taakbalk(spec: dict) -> str:
    vast = [a for k in spec['taskbar'] for a in spec['apps'] if _id(a) == k]
    rijen = '\n'.join('        ' + (f"<taskbar:DesktopApp DesktopApplicationLinkPath={quoteattr(a['link'])} />" if a['link'] else f"<taskbar:UWA AppUserModelID={quoteattr(a['aumid'])} />") for a in vast)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<LayoutModificationTemplate xmlns="http://schemas.microsoft.com/Start/2014/LayoutModification" xmlns:defaultlayout="http://schemas.microsoft.com/Start/2014/FullDefaultLayout" xmlns:start="http://schemas.microsoft.com/Start/2014/StartLayout" xmlns:taskbar="http://schemas.microsoft.com/Start/2014/TaskbarLayout" Version="1">
  <CustomTaskbarLayoutCollection PinListPlacement="Replace">
    <defaultlayout:TaskbarLayout>
      <taskbar:TaskbarPinList>
{rijen or '        <taskbar:DesktopApp DesktopApplicationLinkPath="#leaveempty" />'}
      </taskbar:TaskbarPinList>
    </defaultlayout:TaskbarLayout>
  </CustomTaskbarLayoutCollection>
</LayoutModificationTemplate>"""


def _xml(spec: dict, versie: str) -> str:
    gid, rijen, gezien = '{' + spec['pid'].upper() + '}', [], set()
    s = next((a for a in spec['apps'] if spec['start'] == _id(a)), None)   # één programma mag vanzelf starten: een Store-app via zijn eigen naam, anders het eerste pad
    begin, args = ((s['aumid'] or s['paths'][0]).lower(), _linkargs(s) or s['args']) if s else ('', '')
    for a in spec['apps']:
        for soort, w in [('DesktopAppPath', p) for p in a['paths']] + ([('AppUserModelId', a['aumid'])] if a['aumid'] else []):
            if w.lower() in gezien:
                continue
            gezien.add(w.lower())
            extra = ' rs5:AutoLaunch="true"' + (f' rs5:AutoLaunchArguments={quoteattr(args)}' if args else '') if w.lower() == begin else ''
            rijen.append(f'          <App {soort}={quoteattr(w)}{extra} />')
    mappen = {'geen': '', 'downloads': '<rs5:AllowedNamespace Name="Downloads" />', 'usb': '<rs5:AllowedNamespace Name="Downloads" /><v3:AllowRemovableDrives />', 'alles': '<v3:NoRestriction />'}[spec['files']]
    configs = '\n'.join(f"""    <Config>
      <Account>AzureAD\\{u['upn'].replace('&', '&amp;')}</Account>
      <DefaultProfile Id="{gid}" />
    </Config>""" for u in spec['users'])
    nl = '\n'
    return f"""<?xml version="1.0" encoding="utf-8"?>
<AssignedAccessConfiguration xmlns="http://schemas.microsoft.com/AssignedAccess/2017/config" xmlns:rs5="http://schemas.microsoft.com/AssignedAccess/201810/config" xmlns:v3="http://schemas.microsoft.com/AssignedAccess/2020/config" xmlns:v5="http://schemas.microsoft.com/AssignedAccess/2022/config">
  <Profiles>
    <Profile Id="{gid}" Name="{versie}">
      <AllAppsList>
        <AllowedApps>
{nl.join(rijen)}
        </AllowedApps>
      </AllAppsList>
      <rs5:FileExplorerNamespaceRestrictions>{mappen}</rs5:FileExplorerNamespaceRestrictions>
      <v5:StartPins><![CDATA[{_startmenu(spec)}]]></v5:StartPins>
      <Taskbar ShowTaskbar="true" />
      <v5:TaskbarLayout><![CDATA[{_taakbalk(spec)}]]></v5:TaskbarLayout>
    </Profile>
  </Profiles>
  <Configs>
{configs}
  </Configs>
</AssignedAccessConfiguration>"""


def maak_xml(spec: dict) -> tuple[str, str]:
    """(XML, versie). De versie staat als naam in het profiel: daaraan ziet het script of de computer deze opzet heeft of nog een oude."""
    versie = 'JD-' + hashlib.sha256(_xml(spec, '').encode('utf-8')).hexdigest()[:12]
    return _xml(spec, versie), versie


def edge_xml() -> str:
    rij = '\n'.join(f'  <Association Identifier="{i}" ProgId="MSEdgeHTM" ApplicationName="Microsoft Edge" />' for i in ('.htm', '.html', 'http', 'https'))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<DefaultAssociations>\n{rij}\n</DefaultAssociations>'


# ---------------------------------------------------------------- het script
SCRIPT = r"""{MERK}{SPEC}
# Gemaakt door Justdata beheer (Kioskcomputers). Niet handmatig aanpassen.
# 1. maakt ontbrekende snelkoppelingen  2. zet de kiosk erop als dat nog niet zo is  3. meldt wat er mis is
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$leesbaar = {LEESBAAR}
$versie = '{VERSIE}'
$ronde = '{RONDE}'
function Tekst($b) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }
$apps = @((Tekst '{APPS}') | ConvertFrom-Json | ForEach-Object { $_ })
$sids = @('{SIDS}' -split ',')
$xml = Tekst '{XML}'
$u = [ordered]@{ v = $versie; n = $ronde; c = 'geen'; z = 0; e = ''; mis = @(); lnk = @(); id = @(); adm = @(); ses = @(); wie = @(); k = ''; af = ''; ai = 0; ab = @(); ae = ''; bg = ''; bz = 0; be = ''; od = ''; oa = ''; oe = ''; bl = @(); sa = @(); sb = @(); sc = ''; se = ''; ic = @() }
if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne 'S-1-5-18') {
    Write-Output 'Dit script moet als SYSTEM draaien. Start het via Datto RMM (snelle taak of component), niet vanuit een gewoon venster.'
    exit 1
}
function Vol($p) { [Environment]::ExpandEnvironmentVariables($p) }
function OdVersie($f) { try { [version](Get-Item -LiteralPath $f).VersionInfo.ProductVersion } catch { [version]'0.0' } }
function OneDrive($paden) {
    # De OneDrive die bij Windows zit is vaak ruim een jaar oud. Heeft een account al met een nieuwere gewerkt, dan kan een oude de gegevens niet lezen en geeft
    # hij fout 0x8004def4. Daarom altijd de nieuwste van Microsoft, en nooit de oude uit Windows. Versie 26.218 = dag 218 van 2026.
    $zoek = { @($paden | ForEach-Object { Vol $_ } | Where-Object { Test-Path -LiteralPath $_ })[0] }
    # de oude Store-app van OneDrive geeft volgens Microsoft dezelfde fout
    try { Get-AppxPackage -AllUsers -Name 'microsoft.microsoftskydrive' | Remove-AppxPackage -AllUsers } catch { }
    $exe = & $zoek
    $nu = if ($exe) { OdVersie $exe } else { [version]'0.0' }
    $account = [version]'0.0'
    foreach ($s in $sids) { try { $v = [version][string](Get-ItemProperty -Path "$hku\$s\Software\Microsoft\OneDrive" -ErrorAction Stop).Version; if ($v -gt $account) { $account = $v } } catch { } }
    $grens = (Get-Date).AddDays(-150)
    if (-not $exe -or $nu -lt $account -or $nu -lt [version]"$($grens.Year - 2000).$($grens.DayOfYear)") {
        $bestand = Join-Path $beeldmap 'OneDriveSetup.exe'
        try {
            New-Item -ItemType Directory -Force -Path $beeldmap | Out-Null
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri 'https://go.microsoft.com/fwlink/?linkid=844652' -OutFile $bestand -TimeoutSec 900
            $h = Get-AuthenticodeSignature -LiteralPath $bestand
            if ([string]$h.Status -ne 'Valid' -or $h.SignerCertificate.Subject -notlike '*O=Microsoft Corporation,*') { throw 'Het gedownloade bestand is niet van Microsoft.' }
            if (-not $exe -or (OdVersie $bestand) -gt $nu) {
                $pr = Start-Process -FilePath $bestand -ArgumentList '/allusers /silent' -PassThru
                [void]$pr.WaitForExit(600000)
                for ($w = 0; $w -lt 24; $w++) { $exe = & $zoek; if ($exe -and (OdVersie $exe) -gt $nu) { break }; Start-Sleep 5 }
                if (-not $exe -or (OdVersie $exe) -le $nu) { throw 'OneDrive is gedownload, maar de installatie is niet gelukt.' }
            }
        } catch { $script:u.oe = ([string]$_.Exception.Message -replace '\s+', ' ').Trim(); if ($script:u.oe.Length -gt 150) { $script:u.oe = $script:u.oe.Substring(0, 150) } }
        Remove-Item -LiteralPath $bestand -Force -ErrorAction SilentlyContinue
    }
    if ($exe) { $script:u.od = [string](OdVersie $exe); if ((OdVersie $exe) -lt $account) { $script:u.oa = [string]$account } }
    $exe
}
{DELEN}
{LOGO}
$bouw = {BOUW}
# 1. programma's en snelkoppelingen
$shell = New-Object -ComObject WScript.Shell
$menu = Vol '%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs'
$bestaand = @(Get-ChildItem -LiteralPath $menu -Recurse -Filter *.lnk -ErrorAction SilentlyContinue)
$pakketten = $null
$mappen = @{}
for ($i = 0; $i -lt $apps.Count; $i++) {
    $a = $apps[$i]
    try {
        if ($a.a) {
            if ($null -eq $pakketten) { $pakketten = @(Get-AppxPackage -AllUsers) }
            $fam, $app = $a.a -split '!', 2
            $p = @($pakketten | Where-Object { $_.PackageFamilyName -eq $fam })
            if (-not $p.Count) { $u.mis += $i; continue }
            $ids = @()
            foreach ($x in $p) { try { [xml]$mf = Get-Content -LiteralPath (Join-Path $x.InstallLocation 'AppxManifest.xml') -Raw; $ids += @($mf.Package.Applications.Application | ForEach-Object { $_.Id } | Where-Object { $_ }) } catch { } }
            if ($ids.Count -and $ids -notcontains $app) { $u.id += "$i=$($ids[0])" }
            continue
        }
        if ($a.o) { $exe = OneDrive $a.p }
        else { $exe = @($a.p | ForEach-Object { Vol $_ } | Where-Object { Test-Path -LiteralPath $_ })[0] }
        if (-not $exe) { $u.mis += $i; continue }
        $mappen[$i] = (Split-Path $exe).ToLower() + '\'
        if (-not $a.l -or $a.l -like '%APPDATA%*') { continue }
        $doel = Vol $a.l
        $logo = $null
        if ($a.w) { try { $logo = HaalLogo $a.w } catch { }; if (-not $logo) { $u.ic += $i } }
        if ((Test-Path -LiteralPath $doel) -and (-not $a.u -or ($shell.CreateShortcut($doel).Arguments -eq $a.u -and (-not $logo -or $shell.CreateShortcut($doel).IconLocation -like "$logo*")))) { continue }
        New-Item -ItemType Directory -Force -Path (Split-Path $doel) | Out-Null
        $zelfde = $null
        if (-not $a.u) { $zelfde = $bestaand | Where-Object { try { $l = $shell.CreateShortcut($_.FullName); $l.TargetPath -eq $exe -and $l.Arguments -notlike '*--app=*' } catch { $false } } | Select-Object -First 1 }
        if ($zelfde) { Copy-Item -LiteralPath $zelfde.FullName -Destination $doel -Force }
        else { $s = $shell.CreateShortcut($doel); $s.TargetPath = $exe; if ($a.u) { $s.Arguments = $a.u }; if ($logo) { $s.IconLocation = "$logo,0" }; $s.WorkingDirectory = (Split-Path $exe); $s.Save(); if ($a.m) { try { ZetAppId $doel $a.m } catch { } } }
        if (-not (Test-Path -LiteralPath $doel)) { $u.lnk += $i }
    } catch { $u.lnk += $i; if (-not $u.e) { $u.e = $_.Exception.Message } }
}

# 2. staat de kiosk erop?
try { & "$env:SystemRoot\System32\wevtutil.exe" sl Microsoft-Windows-AssignedAccess/Operational /e:true 2>$null } catch { }
$begin = Get-Date
function Kiosk { Get-CimInstance -Namespace 'root\cimv2\mdm\dmmap' -ClassName 'MDM_AssignedAccess' }
try {
    $k = Kiosk
    if ([string]$k.Configuration -like "*$versie*") { $u.c = 'ok' }
    else {
        if ([string]$k.Configuration) { $u.c = 'oud' }
        if (-not $k) { throw 'Windows kent de kioskinstelling hier niet (Windows Home, of niet in beheer).' }
        $k.Configuration = [Net.WebUtility]::HtmlEncode($xml)
        Set-CimInstance -CimInstance $k
        if ([string](Kiosk).Configuration -like "*$versie*") { $u.c = 'ok'; $u.z = 1 }
    }
} catch {
    $u.c = 'fout'; $u.e = $_.Exception.Message
    $m = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-AssignedAccess/Admin'; StartTime = $begin.AddMinutes(-1) } -MaxEvents 1 -ErrorAction SilentlyContinue
    if ($m) { $u.e += ' | ' + $m.Message }
}

# 3. accounts: beheerder (dan start de kiosk niet), en al eens als kiosk gestart
$beheer = @()
try {
    $naam = (New-Object Security.Principal.SecurityIdentifier 'S-1-5-32-544').Translate([Security.Principal.NTAccount]).Value.Split('\')[-1]
    $beheer = @(([ADSI]"WinNT://$env:COMPUTERNAME/$naam,group").Invoke('Members') | ForEach-Object {
        $b = $_.GetType().InvokeMember('objectSid', 'GetProperty', $null, $_, $null); (New-Object Security.Principal.SecurityIdentifier $b, 0).Value })
} catch { }
for ($i = 0; $i -lt $sids.Count; $i++) {
    $s = $sids[$i]
    if ($beheer -contains $s) { $u.adm += $i }
    if (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$s") { $u.wie += $i }
    # bewijs blijft staan na afmelden, maar geldt alleen voor deze opzet
    if ($u.c -eq 'ok' -and $u.z -eq 0 -and (Test-Path "Registry::HKEY_USERS\$s\SOFTWARE\Microsoft\Windows\AssignedAccessConfiguration")) {
        if (-not (Test-Path $merk)) { New-Item -Path $merk -Force | Out-Null }
        Set-ItemProperty -Path $merk -Name $s -Value $versie
    }
    if ((Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue).$s -eq $versie) { $u.ses += $i }
}
# heeft de kiosk een onderdeel van een gekozen programma tegengehouden (AppLocker, de laatste twee dagen)
try {
    $dicht = @(Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-AppLocker/EXE and DLL'; Id = 8004; StartTime = (Get-Date).AddDays(-2) } -MaxEvents 300 -ErrorAction Stop | Where-Object { $sids -contains [string]$_.UserId } |
        ForEach-Object { ([xml]$_.ToXml()).Event.UserData.RuleAndFileData.FullFilePath } | Where-Object { $_ } | Select-Object -Unique)
    $win = (Vol '%windir%').ToLower()
    foreach ($i in $mappen.Keys) { if (-not $mappen[$i].StartsWith($win)) { foreach ($p in $dicht) { if ($p.ToLower().StartsWith($mappen[$i]) -and $u.bl.Count -lt 5) { $u.bl += "$i=$(Split-Path $p -Leaf)" } } } }
} catch { }
{STAP}$u.e = ([string]$u.e -replace '\s+', ' ').Trim()
if ($u.e.Length -gt 400) { $u.e = $u.e.Substring(0, 400) }
if ($leesbaar) {
    Write-Output ('Kiosk op deze computer: ' + @{ ok = 'JA, staat erop'; oud = 'NEE, er staat nog een andere kiosk'; geen = 'NEE'; fout = 'NEE, Windows geeft een fout' }[$u.c])
    if ($u.e) { Write-Output "Melding van Windows: $($u.e)" }
    foreach ($i in $u.mis) { Write-Output "Niet gevonden op deze computer: $($apps[$i].n)" }
    foreach ($i in $u.adm) { Write-Output "Account $($i + 1) is beheerder van deze computer. Dan start de kiosk niet." }
    if ($u.c -eq 'ok') { Write-Output 'Meld nu af en meld aan met het kioskaccount.' }
}
Write-Output ('{UIT}' + ($u | ConvertTo-Json -Compress))
exit 0
"""

ONGEDAAN = r"""# Gemaakt door Justdata beheer: haalt de kiosk van deze computer. Draaien als SYSTEM (Datto RMM).
$ErrorActionPreference = 'Stop'
$k = Get-CimInstance -Namespace 'root\cimv2\mdm\dmmap' -ClassName 'MDM_AssignedAccess'
$k.Configuration = $null
Set-CimInstance -CimInstance $k
{DELEN}
if ((Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue).aan) { AanUit }
BeeldUit
BeleidUit
TaakUit
Remove-Item -LiteralPath (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\Justdata Kiosk') -Recurse -Force -ErrorAction SilentlyContinue
Write-Output 'De kiosk is weg. Start de computer opnieuw op.'
""".replace('{DELEN}', A.DELEN)


def _b64(t: str) -> str:
    return base64.b64encode(t.encode('utf-8')).decode('ascii')


def maak_script(spec: dict, ronde: str, leesbaar: bool = False) -> str:
    xml, versie = maak_xml(spec)
    apps = json.dumps([{'n': a['name'], 'p': a['paths'], 'a': a['aumid'], 'l': a['link'], 'u': _linkargs(a), 'o': a['key'] == 'onedrive', 'w': a.get('url') or '', 'm': S.appid(a['url']) if a.get('url') else ''} for a in spec['apps']], ensure_ascii=True)
    t = SCRIPT.replace('{DELEN}', A.DELEN).replace('{STAP}', A.STAP).replace('{LOGO}', S.LOGO)
    for k, v in {'AAN': A.rijen(spec), 'SSO': S.wat(spec), 'MAPPEN': S.mappen_b64(spec), 'BOUW': str(BOUW), 'NAMEN': _b64(json.dumps([u['upn'] for u in spec['users']], ensure_ascii=True)), 'TAAKB64': A.taak_b64(), 'BEELD': (spec.get('beeld') or {}).get('af') or '', 'MERK': MERK, 'SPEC': _b64(json.dumps({**{x: w for x, w in spec.items() if x != 'auto'}, 'ronde': ronde}, ensure_ascii=True)), 'LEESBAAR': '$true' if leesbaar else '$false', 'VERSIE': versie, 'RONDE': ronde,
                 'APPS': _b64(apps), 'SIDS': ','.join(_sid(u['id']) for u in spec['users']), 'XML': _b64(xml), 'UIT': UIT}.items():
        t = t.replace('{' + k + '}', v)
    return t


def lees_spec(inhoud: str) -> dict | None:
    """De keuzes terug uit een script dat de app eerder maakte (None: niet van ons of beschadigd)."""
    m = re.search(re.escape(MERK) + r'([A-Za-z0-9+/=]+)', inhoud or '')
    if not m:
        return None
    try:
        s = json.loads(base64.b64decode(m[1]).decode('utf-8'))
        v = re.search(r"\$versie = '(JD-[0-9a-f]{12})'", inhoud)
        s2 = keur(s)
        bg = s.get('beeld') if isinstance(s.get('beeld'), dict) else {}
        bg = {'af': bg['af'], 'name': str(bg.get('name') or '')[:80]} if re.fullmatch(r'[0-9a-f]{12}', str(bg.get('af') or '')) else {}
        bouw = re.search(r'(?m)^\$bouw = (\d+)', inhoud)
        return {**s2, 'auto': A.lees(inhoud, s2), 'beeld': bg, 'mappen': S.keur_mappen(s.get('mappen')), 'bouw': int(bouw[1]) if bouw else 1, 'versie': v[1] if v else '', 'ronde': str(s.get('ronde') or ''), 'groupId': str(s.get('groupId') or '')}
    except (ValueError, KeyError, TypeError, ApiFout) as e:
        log.info('Kioskscript niet te lezen: %s', e)
        return None


def lees_uitslag(tekst: str) -> dict | None:
    m = re.search(re.escape(UIT) + r'(\{.*\})', str(tekst or ''), re.S)
    try:
        return json.loads(m[1]) if m else None
    except ValueError:
        return None


# ---------------------------------------------------------------- beoordelen per computer
def _build(v: str) -> int:
    m = re.match(r'^10\.0\.(\d+)', str(v or ''))
    return int(m[1]) if m else 0


def _leeftijd(s) -> float | None:
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return None if d.year < 2000 else (datetime.now(timezone.utc) - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))).total_seconds() / 3600


def _lijst(l: list) -> str:
    return l[0] if len(l) == 1 else ', '.join(l[:-1]) + ' en ' + l[-1] if l else ''


def _namen(rij, lijst: list, veld: str) -> list[str]:
    rij = rij if isinstance(rij, list) else [rij] if rij not in (None, '') else []
    return [lijst[i][veld] for i in rij if isinstance(i, int) and 0 <= i < len(lijst)]


def computer_stand(spec: dict, dev: dict, run: dict | None, prof: dict | None) -> dict:
    """Per computer: de controlestappen (ok / wacht / fout), met bij een fout wat eraan te doen is. Alleen 'werkt' als de computer het zelf heeft gemeld."""
    versie = spec.get('versie') or maak_xml(spec)[1]
    r = lees_uitslag((run or {}).get('resultMessage'))
    nu = bool(r and r.get('v') == versie)
    stap = []

    def zet(s: str, t: str, w: str = '') -> None:
        stap.append({'s': s, 'text': t, 'why': w})
    b, sku = _build(dev.get('osVersion')), str(dev.get('skuFamily') or '').lower()
    if sku.startswith('core') or sku == 'home':
        zet('fout', 'Windows Home', 'Een kiosk kan alleen met Windows Pro, Enterprise of Education.')
    elif b and b < MIN_BUILD:
        zet('fout', 'Windows 10' if b < 22000 else 'Windows 11 is te oud', 'Werk eerst bij naar Windows 11 24H2 of nieuwer.')
    else:
        zet('ok', 'Windows-versie is geschikt')
    uur = _leeftijd(dev.get('lastSyncDateTime'))
    if uur is None or uur > 24:
        zet('wacht', 'Geen contact met Intune' + (f' sinds {int(uur // 24)} {"dag" if uur < 48 else "dagen"}' if uur else ''), 'Zet de computer aan en controleer de internetverbinding.')
    else:
        zet('ok', 'Heeft contact met Intune')
    if not r:
        mislukt = str((run or {}).get('runState') or '').lower() in ('fail', 'scripterror', 'failed')
        zet('fout' if mislukt else 'wacht', 'Het controlescript gaf een fout' if mislukt else 'De computer heeft nog niets gemeld',
            str((run or {}).get('resultMessage') or '')[:300] if mislukt else 'Dit kan een paar uur duren. Start de computer opnieuw op, dan gaat het sneller.')
    elif not nu:
        zet('wacht', 'De computer heeft nog de vorige opzet', 'Start de computer opnieuw op, dan haalt hij de nieuwe op.')
    elif r.get('c') == 'ok':
        zet('ok', 'De kiosk staat op de computer')
    elif r.get('c') == 'fout':
        zet('fout', 'Windows weigert de kiosk', str(r.get('e') or ''))
    else:
        zet('wacht', 'De kiosk staat er nog niet op', 'Start de computer opnieuw op en controleer daarna opnieuw.')
    if nu:
        mis, lnk, adm, ses = (_namen(r.get('mis'), spec['apps'], 'name'), _namen(r.get('lnk'), spec['apps'], 'name'), _namen(r.get('adm'), spec['users'], 'upn'), _namen(r.get('ses'), spec['users'], 'upn'))
        ids = r.get('id') if isinstance(r.get('id'), list) else [r['id']] if r.get('id') else []
        n = len(spec['apps'])
        if mis:
            zet('fout', f"{len(mis)} van {n} programma's niet gevonden: {_lijst(mis)}", 'Installeer ze op deze computer, of haal ze uit de kiosk. Een programma dat er niet op staat, verschijnt niet in het startmenu.')
        for x in ids:
            i, _, echt = str(x).partition('=')
            if echt and i.isdigit() and int(i) < n:
                zet('fout', f"{spec['apps'][int(i)]['name']} heet op deze computer anders", f"Voeg het programma opnieuw toe met: {spec['apps'][int(i)]['aumid'].split('!')[0]}!{echt}")
        if lnk:
            zet('fout', f'Geen snelkoppeling gemaakt voor {_lijst(lnk)}', str(r.get('e') or ''))
        if not (mis or lnk or any(str(x).partition('=')[2] for x in ids)):
            zet('ok', f"{'Het programma is' if n == 1 else f'Alle {n} programma' + chr(39) + 's zijn'} gevonden")
        if r.get('oe'):
            zet('fout', 'OneDrive bijwerken lukte niet', str(r['oe']))
        elif r.get('oa'):
            zet('fout', 'OneDrive is ouder dan de versie waarmee het account werkte', f"Op de computer staat {r.get('od')}, het account gebruikte {r['oa']}. Klik op Opnieuw controleren, dan probeert de computer het nog een keer.")
        elif r.get('od'):
            zet('ok', f"OneDrive is bijgewerkt ({'.'.join(str(r['od']).split('.')[:2])})")
        bl = r.get('bl') if isinstance(r.get('bl'), list) else [r['bl']] if r.get('bl') else []
        dicht: dict[int, list[str]] = {}
        for x in bl:
            i, _, f = str(x).partition('=')
            if f and i.isdigit() and int(i) < n:
                dicht.setdefault(int(i), []).append(f)
        for i, f in dicht.items():
            zet('fout', f"De kiosk houdt een onderdeel van {spec['apps'][i]['name']} tegen: {_lijst(f)}", 'Werkt het programma niet goed, voeg dit onderdeel dan toe als eigen programma.')
        if adm:
            zet('fout', f"{_lijst(adm)} {'is' if len(adm) == 1 else 'zijn'} beheerder van deze computer", 'Voor een beheerder start Windows nooit een kiosk. Haal het account uit de lokale groep Administrators.')
        else:
            zet('ok', 'De kioskaccounts zijn gewone gebruikers')
        if ses:
            zet('ok', f'De kiosk is gestart met {_lijst(ses)}')
        else:
            zet('wacht', 'Nog niet gezien dat iemand als kiosk is aangemeld', 'Meld aan met een kioskaccount, blijf aangemeld en klik hier op Opnieuw controleren.')
    a = (spec.get('auto') or {}).get(dev['id'])
    if a and nu:
        A.stappen(spec, a, r, zet)
    if nu and spec.get('beeld'):
        A.beeld_stap(spec['beeld']['af'], r, zet)
    if nu:
        S.stappen(spec, r, zet, a['user'] if a else '')
        if ic := _namen(r.get('ic'), spec['apps'], 'name'):   # alleen uiterlijk: geen reden om 'werkt' tegen te houden
            zet('ok', f"{_lijst(ic)} {'houdt' if len(ic) == 1 else 'houden'} het logo van Edge: de website geeft geen bruikbaar logo")
    if str((prof or {}).get('status') or '').lower() == 'conflict':
        zet('fout', 'Intune meldt een conflict', 'Er regelt nog een ander profiel de kiosk of de standaardbrowser op deze computer.')
    s = {x['s'] for x in stap}
    k = 'fout' if 'fout' in s else 'werkt' if s == {'ok'} else 'bijna' if nu and r.get('c') == 'ok' else 'wacht'
    return {'id': dev['id'], 'name': dev.get('deviceName') or dev['id'], 'state': k, 'steps': stap, 'reported': (run or {}).get('lastStateUpdateDateTime') if r else '', 'fresh': bool(r and r.get('n') == spec.get('ronde')),
            'sync': dev.get('lastSyncDateTime') or '', 'auto': a['user'] if a else '', 'key': bool(r and A.vinger(r.get('k')))}


# ---------------------------------------------------------------- lezen
def _computers(c: Ctx) -> list[dict]:
    return c.g.all(BETA + "/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,azureADDeviceId,osVersion,skuFamily,lastSyncDateTime,userPrincipalName")


def _entra(c: Ctx) -> dict:
    """{deviceId: object-ID}: een groep in Entra wil het object-ID van een computer."""
    return {str(x.get('deviceId')).lower(): x['id'] for x in c.g.all('/devices?$select=id,deviceId,displayName&$top=999') if x.get('deviceId')}


def _soort(p: dict) -> str:
    """Wat regelt dit profiel: 'kiosk', 'start' (startmenu of taakbalk) of niets."""
    t = str(p.get('@odata.type') or '')
    if t.endswith('windowsKioskConfiguration'):
        return 'kiosk'
    uris = ' '.join(str(o.get('omaUri') or '') for o in p.get('omaSettings') or []).lower()
    if '/assignedaccess/' in uris:
        return 'kiosk'
    if '/start/configurestartpins' in uris or '/start/startlayout' in uris or p.get('startMenuLayoutXml'):
        return 'start'
    return ''


_START_DID = re.compile(r'policy_config_start_(configurestartpins|startlayout)$', re.I)


def _anderen(c: Ctx, dc: list, sc: list) -> list[dict]:
    """Toegewezen profielen van een ander die de kiosk of het startmenu regelen: die zitten elkaar op één computer in de weg."""
    uit = [{'id': 'dc:' + p['id'], 'name': p.get('displayName') or p['id'], 'kind': k, 'assignments': p['assignments']}
           for p in dc if p.get('assignments') and not str(p.get('displayName') or '').startswith(VOOR) and (k := _soort(p))]
    win = [p for p in sc if p.get('assignments') and 'windows' in str(p.get('platforms') or '').lower()][:100]
    r = parallel({p['id']: (lambda i=p['id']: c.g.all(f'{SC}/{i}/settings?$top=1000')) for p in win}) if win else {}
    for p in win:
        s = r.get(p['id'])
        if not isinstance(s, Exception) and any(_START_DID.search(str((x.get('settingInstance') or {}).get('settingDefinitionId') or '')) for x in s or []):
            uit.append({'id': 'sc:' + p['id'], 'name': p.get('name') or p['id'], 'kind': 'start', 'assignments': p['assignments']})
    namen = _groepnamen(c, {(a.get('target') or {}).get('groupId') for x in uit for a in x['assignments']})
    for x in uit:
        alle, wie = K._voor(x['assignments'], namen)
        x['who'] = 'iedereen' if alle else wie or 'niemand'
    return uit


def _basis(c: Ctx) -> dict:
    r = parallel({'dc': lambda: c.g.all(DC + '?$expand=assignments'), 'sc': lambda: c.g.all(SC + '?$expand=assignments&$top=100'),
                  'scr': lambda: c.g.all(SCRIPTS + '?$select=id,displayName'), 'dev': lambda: _computers(c)})
    for x in r.values():
        if isinstance(x, Exception):
            raise x
    return r


def _kiosken(c: Ctx, f: dict) -> list[dict]:
    """Kiosken die de app eerder maakte: [{sid, spec, prof}]."""
    eigen = [s for s in f['scr'] if str(s.get('displayName') or '').startswith(VOOR)]
    r = parallel({s['id']: (lambda i=s['id']: c.g.get(f'{SCRIPTS}/{i}')) for s in eigen}) if eigen else {}
    uit = []
    for s in eigen:
        x = r[s['id']]
        if isinstance(x, Exception):
            raise x
        spec = lees_spec(D.tekst_van(x))
        if spec:
            uit.append({'sid': s['id'], 'spec': spec, 'prof': next((p for p in f['dc'] if p.get('displayName') == VOOR + spec['name']), None)})
    return uit


def _verouderd(spec: dict) -> bool:
    """Zou de app deze kiosk nu anders maken dan hij is uitgerold (na een verbetering in de app)?"""
    return spec['versie'] != maak_xml(spec)[1] or spec.get('bouw', 1) < BOUW


def _een_stand(c: Ctx, k: dict, dev: dict, entra: dict) -> dict:
    spec, prof = k['spec'], k['prof']
    r = parallel({'run': lambda: c.g.all(f"{SCRIPTS}/{k['sid']}/deviceRunStates?$expand=managedDevice($select=id,deviceName)"),
                  'prof': lambda: c.g.all(f"{DC}/{prof['id']}/deviceStatuses") if prof else [],
                  'leden': lambda: P._groep_leden(c, spec['groupId']) if spec['groupId'] else []})
    mis = {n: str(x)[:200] for n, x in r.items() if isinstance(x, Exception)}
    runs = {} if 'run' in mis else {(x.get('managedDevice') or {}).get('id') or str(x.get('id') or '').rsplit(':', 1)[-1]: x for x in r['run']}
    profs = {} if 'prof' in mis else {str(x.get('deviceDisplayName') or '').lower(): x for x in r['prof']}
    leden = [] if 'leden' in mis else [x['id'] for x in r['leden'] if x['type'] == 'device']
    rug = {o: i for i, o in entra.items()}
    lijst = [dev[rug[o]] for o in leden if rug.get(o) in dev]
    return {'id': k['sid'], 'name': spec['name'], 'spec': {x: w for x, w in spec.items() if x != 'auto'}, 'devices': [computer_stand(spec, d, runs.get(d['id']), profs.get(str(d.get('deviceName') or '').lower())) for d in sorted(lijst, key=lambda d: str(d.get('deviceName')).lower())],
            'outdated': _verouderd(spec), 'broken': '' if prof else 'Het profiel van deze kiosk is uit Intune verdwenen. Klik op Aanpassen en rol hem opnieuw uit.',
            'unread': 'Niet alles was te lezen bij Microsoft: ' + '; '.join(mis.values()) if mis else ''}


def _stand(c: Ctx) -> dict:
    if not K._licentie(c.g.all('/subscribedSkus'))['intune']:   # eerst de licentie: zonder Intune weigert Microsoft de rest van de vragen
        return {'intune': False, 'kiosks': [], 'others': [], 'computers': 0}
    f = _basis(c)
    ks = _kiosken(c, f)
    entra = _entra(c) if ks else {}
    dev = {str(d.get('azureADDeviceId') or '').lower(): d for d in f['dev']}
    return {'intune': True, 'computers': len(f['dev']), 'kiosks': [_een_stand(c, k, dev, entra) for k in sorted(ks, key=lambda k: k['spec']['name'].lower())],
            'others': [{k: v for k, v in x.items() if k != 'assignments'} | {'importable': x['kind'] == 'kiosk' and x['id'].startswith('dc:') and any('dc:' + p['id'] == x['id'] and p.get('kioskProfiles') for p in f['dc'])}
                       for x in c.t.cache('kiosk.anderen', lambda: _anderen(c, f['dc'], f['sc']), 600, False)]}


@api('kiosk.stand')
def kiosk_stand(c: Ctx, b: dict) -> dict:
    """Alleen lezen: de kiosken van deze klant, per computer of het werkt, en oude profielen die in de weg zitten. {others} = ook die profielen opnieuw lezen."""
    if b.get('others'):
        c.t.weg('kiosk.anderen')
    return _probeer(c, lambda: c.t.cache('kiosk.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


@api('kiosk.keuzes')
def kiosk_keuzes(c: Ctx, b: dict) -> dict:
    """Voor het samenstellen: de programma's en de Windows-computers van deze klant."""
    dev = _probeer(c, lambda: _computers(c))
    return {'apps': [{'key': k, 'name': x[0], 'group': x[1], 'note': x[5], 'web': k in WEB} for k, x in CATALOGUS.items()], 'files': [{'v': k, 'l': t} for k, t in VERKENNER.items()],
            'computers': sorted(({'id': d['id'], 'name': d.get('deviceName') or d['id'], 'user': d.get('userPrincipalName') or '', 'old': bool(_build(d.get('osVersion'))) and _build(d.get('osVersion')) < MIN_BUILD}
                                 for d in dev if d.get('azureADDeviceId')), key=lambda d: d['name'].lower())}


# ---------------------------------------------------------------- overnemen
def uit_sjabloon(p: dict) -> dict:
    """Een kioskprofiel van Intune (sjabloon Kiosk) naar onze keuzes: {apps, start, files, upns, groups, notes}. Pure functie."""
    apps, notes, start, files, upns, groepen = [], [], '', 'geen', [], []
    for kp in p.get('kioskProfiles') or []:
        conf = kp.get('appConfiguration') or {}
        files = 'downloads' if conf.get('allowAccessToDownloadsFolder') else files
        for a in conf.get('apps') or ([conf['win32App']] if conf.get('win32App') else [conf['uwpApp']] if conf.get('uwpApp') else []):
            naam, pad = str(a.get('name') or '').strip(), _netjes(a.get('classicAppPath') or a.get('path') or '')
            aumid, link = str(a.get('appUserModelId') or '').strip(), _netjes(a.get('desktopApplicationLinkPath') or '')
            if _exe(pad) in NIET:
                notes.append(NIET[_exe(pad)])
                continue
            k = _bekend(pad, aumid if '!' in aumid else '', naam, link)
            if k:
                x = {'key': k, 'name': CATALOGUS[k][0], 'args': ''}
                if k == 'whiteboard':
                    notes.append('Whiteboard: Microsoft is gestopt met de losse app voor Windows. Whiteboard opent nu in een eigen venster van Edge.')
                if _exe(pad) == 'mspaint.exe':
                    notes.append('Paint: mspaint.exe bestaat niet meer in Windows 11. De app gebruikt nu de Paint van Windows 11.')
            else:
                x = {'key': '', 'name': naam or _exe(pad)[:-4] or aumid, 'path': pad, 'aumid': aumid if _AUMID.match(aumid) else '', 'link': link, 'args': ''}
                try:
                    app_van(x)
                except ApiFout as e:
                    notes.append(f'{x["name"]} is overgeslagen. {e}')
                    continue
            if not any((x['key'] and y['key'] == x['key']) or y['name'] == x['name'] for y in apps):
                apps.append(x)
                if a.get('autoLaunch') and not start:
                    start = x['key'] or x['name']
        for u in kp.get('userAccountsConfiguration') or []:
            t = str(u.get('@odata.type') or '')
            if t.endswith('AzureADUser') and u.get('userPrincipalName'):
                upns.append(u['userPrincipalName'])
            elif t.endswith('AzureADGroup') and u.get('groupId'):
                groepen.append(u['groupId'])
            else:
                notes.append('Een lokaal of automatisch aanmeldend account is niet overgenomen. Kies hieronder de accounts uit Microsoft 365.')
    if 'verkenner' in {a['key'] for a in apps} and files == 'geen':
        files = 'alles' if any(a['key'] == 'onedrive' for a in apps) else 'downloads'
    return {'apps': apps, 'start': start, 'files': files, 'upns': upns, 'groups': groepen, 'notes': list(dict.fromkeys(notes))}


@api('kiosk.overnemen')
def kiosk_overnemen(c: Ctx, b: dict) -> dict:
    """{id: 'dc:<profiel>'}: programma's, accounts en computers uit een bestaand kioskprofiel van Intune, als begin voor een nieuwe kiosk."""
    pid = str(b.get('id') or '').removeprefix('dc:')
    if not re.fullmatch(r'[\w-]{1,64}', pid):
        raise ApiFout('Kies een bestaand kioskprofiel.')
    p = _probeer(c, lambda: c.g.get(f'{DC}/{pid}?$expand=assignments'))
    r = uit_sjabloon(p)
    upns, comp = {u.lower() for u in r['upns']}, set()
    for gid in r['groups']:
        upns |= {x['upn'].lower() for x in P._groep_leden(c, gid) if x['type'] == 'user' and x['upn']}
    doelen = {(a.get('target') or {}).get('groupId') for a in p.get('assignments') or [] if 'exclusion' not in str((a.get('target') or {}).get('@odata.type'))} - {None}
    for gid in doelen:
        comp |= {x['id'] for x in P._groep_leden(c, gid) if x['type'] == 'device'}
    if comp:
        entra = _entra(c)
        comp = {d['id'] for d in _computers(c) if entra.get(str(d.get('azureADDeviceId') or '').lower()) in comp}
    return {'name': re.sub(r'[^A-Za-z0-9 ._-]', '', re.sub(r'(?i)\bkiosk\b', '', str(p.get('displayName') or ''))).strip(' .-_')[:40], 'apps': r['apps'], 'start': r['start'], 'files': r['files'], 'upns': sorted(upns),
            'computers': sorted(comp), 'notes': r['notes']}


@api('kiosk.lijst')
def kiosk_lijst(c: Ctx, b: dict) -> dict:
    """{text}: de geplakte programmalijst van een computer (naam | programma of Store-naam | snelkoppeling per regel)."""
    uit: dict = {}
    for regel in str(b.get('text') or '').splitlines()[:3000]:
        d = [x.strip() for x in regel.split('|')]
        if len(d) < 2 or not d[0]:
            continue
        pad, link = _netjes(d[1]), _netjes(d[2]) if len(d) > 2 else ''
        aumid = d[1] if _AUMID.match(d[1]) else ''
        if not aumid and (not _PAD.match(pad) or _exe(pad) in NIET or re.search(r'uninst|unins\d|verwijder|msiexec', (d[0] + pad).lower())):
            continue
        k = _bekend('' if aumid else pad, aumid, d[0], link)
        sleutel = k or (aumid or link or pad).lower()
        uit.setdefault(sleutel, {'key': k, 'name': CATALOGUS[k][0] if k else d[0][:60], 'path': '' if aumid else pad, 'aumid': aumid, 'link': link, 'args': ''})
    if not uit:
        raise ApiFout('Hierin staan geen programma\'s. Voer de opdracht uit op de kioskcomputer en plak wat er dan op het klembord staat.')
    return {'apps': sorted(uit.values(), key=lambda x: x['name'].lower())}


# ---------------------------------------------------------------- maken
@api('kiosk.voorbeeld')
def kiosk_voorbeeld(c: Ctx, b: dict) -> dict:
    """{spec}: de keuzes nakijken zonder iets te wijzigen. Geeft de XML en waarschuwingen terug."""
    spec = keur(b.get('spec') or {})
    ids = {a['key'] for a in spec['apps']}
    let = []
    if 'verkenner' not in ids and spec['files'] != 'geen':
        let.append('Verkenner staat er niet bij. Openen en opslaan in een programma werkt wel, maar er is geen los mappenvenster.')
    if 'onedrive' in ids and spec['files'] != 'alles':
        let.append('OneDrive staat erbij, maar de mappen niet: zet Mappen op Alle mappen, anders zien de gebruikers hun OneDrive-bestanden niet.')
    rollen = parallel({u['upn']: (lambda i=u['id']: c.g.all(f'/users/{i}/memberOf/microsoft.graph.directoryRole?$select=id,displayName')) for u in spec['users']})
    baas = [u for u, r in rollen.items() if not isinstance(r, Exception) and any(re.search('Global|Joined Device|Hoofd', str(x.get('displayName') or '')) for x in r)]
    if baas:
        let.append(f"{_lijst(baas)} {'heeft' if len(baas) == 1 else 'hebben'} een beheerdersrol en {'is' if len(baas) == 1 else 'zijn'} daardoor beheerder van elke computer. Dan start de kiosk niet.")
    return {'xml': maak_xml(spec)[0], 'warnings': let}


def _groep(c: Ctx, naam: str, gid: str, leden: set) -> str:
    """De groep van deze kiosk met precies deze computers."""
    if gid and gid not in P._bestaande_ids(c, [gid]):
        gid = ''
    if not gid:
        gid = next((x['id'] for x in c.g.all(f"/groups?$filter=displayName eq '{VOOR + naam}'&$select=id,displayName")), '')
    nieuw = not gid
    if nieuw:
        gid = c.g.post('/groups', {'displayName': VOOR + naam, 'description': UITLEG, 'mailNickname': 'kiosk' + uuid.uuid4().hex[:10], 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': []})['id']
    nu = set() if nieuw else {x['id'] for x in P._groep_leden(c, gid)}
    for oid in leden - nu:
        P._lid_zeker(c, gid, oid, nieuw)
    for oid in nu - leden:
        P._lid(c, gid, oid, False)
    return gid


def _toewijzen(c: Ctx, pad: str, sleutel: str, gid: str) -> None:
    doel = {'target': {'@odata.type': G + 'groupAssignmentTarget', 'groupId': gid}}
    K._nog_eens(lambda: c.g.post(pad + '/assign', {sleutel: [doel]}))


def _profiel(c: Ctx, spec: dict, gid: str, oud: dict | None) -> str:
    def oma(naam: str, uri: str, waarde: str) -> dict:
        return {'@odata.type': G + 'omaSettingString', 'displayName': naam, 'description': UITLEG, 'omaUri': uri, 'value': waarde}
    body = {'@odata.type': G + 'windows10CustomConfiguration', 'displayName': VOOR + spec['name'], 'description': UITLEG, 'roleScopeTagIds': ['0'],
            'omaSettings': [oma('AssignedAccess_Configuration', OMA, maak_xml(spec)[0])] + ([oma('Edge als standaardbrowser', OMA_EDGE, _b64(edge_xml()))] if spec['edgeDefault'] else [])
            # wie vanzelf aanmeldt, moet niet alsnog een pincode instellen (Windows Hello for Business vraagt daar na het aanmelden om)
            + ([{'@odata.type': G + 'omaSettingBoolean', 'displayName': 'Geen pincode instellen na aanmelden', 'description': UITLEG, 'omaUri': OMA_HELLO.format(c.t.id), 'value': True}] if spec.get('auto') and P.GUID.match(str(c.t.id)) else [])}
    if oud:
        c.g.patch(f"{DC}/{oud['id']}", body)
    pid = oud['id'] if oud else c.g.post(DC, body)['id']
    try:
        _toewijzen(c, f'{DC}/{pid}', 'assignments', gid)
    except ApiFout:
        if not oud:   # niets half achterlaten
            c.g.delete(f'{DC}/{pid}')
        raise
    return pid


def _script(c: Ctx, spec: dict, gid: str, sid: str) -> str:
    inhoud = maak_script({**spec, 'groupId': gid}, uuid.uuid4().hex[:8])
    body = {'@odata.type': G + 'deviceManagementScript', 'displayName': VOOR + spec['name'], 'description': UITLEG, 'runAsAccount': 'system', 'enforceSignatureCheck': False, 'runAs32Bit': False,
            'fileName': 'justdata-kiosk.ps1', 'roleScopeTagIds': ['0'], 'scriptContent': base64.b64encode(inhoud.replace('\r\n', '\n').encode('ascii')).decode('ascii')}
    oud = sid
    if oud:
        c.g.patch(f'{SCRIPTS}/{sid}', body)
    else:
        sid = c.g.post(SCRIPTS, body)['id']
    try:
        _toewijzen(c, f'{SCRIPTS}/{sid}', 'deviceManagementScriptAssignments', gid)
    except ApiFout:
        if not oud:
            c.g.delete(f'{SCRIPTS}/{sid}')
        raise
    return sid


def _whiteboard_weg(c: Ctx, gid: str) -> None:
    """v2.167.0 zette de Whiteboard-app uit de Store klaar. Die bestaat niet meer en geeft in Intune alleen fouten: onze toewijzing eraf, en onze eigen app weg als niemand hem meer gebruikt.
    Lukt het niet, dan gaat de rest gewoon door: het is alleen opruimen."""
    try:
        _whiteboard_eraf(c, gid)
    except ApiFout as e:
        c.L(f'FOUT De oude Whiteboard-app in Intune opruimen lukte niet: {e}')


def _whiteboard_eraf(c: Ctx, gid: str) -> None:
    for a in c.g.all(APPS + '?$expand=assignments&$top=500'):
        al = a.get('assignments') or []
        houd = [t for t in al if (t.get('target') or {}).get('groupId') != gid]
        if a.get('packageIdentifier') != WHITEBOARD_STORE or len(houd) == len(al):
            continue
        if not houd and UITLEG in str(a.get('description') or ''):
            c.g.delete(f"{APPS}/{a['id']}")
        else:
            c.g.post(f"{APPS}/{a['id']}/assign", {'mobileAppAssignments': [{'@odata.type': G + 'mobileAppAssignment', **{x: t[x] for x in ('intent', 'target', 'settings') if t.get(x) is not None}} for t in houd]})
        c.t.weg('in.apps')
        c.L('De Whiteboard-app uit de Store is niet meer nodig en is weggehaald: Whiteboard opent nu in Edge.')


def _oude_weg(c: Ctx, wat: dict, gid: str) -> list[str]:
    """Oude profielen: 'uit' haalt de toewijzing weg, 'niet' sluit alleen onze kioskcomputers uit. Het profiel zelf blijft staan."""
    if not wat:
        return []
    f = parallel({'dc': lambda: c.g.all(DC + '?$expand=assignments'), 'sc': lambda: c.g.all(SC + '?$expand=assignments&$top=100')})
    gedaan = []
    for soort, pad in (('dc', DC), ('sc', SC)):
        if isinstance(f[soort], Exception):
            raise f[soort]
        for p in f[soort]:
            keuze, naam = wat.get(f"{soort}:{p['id']}"), p.get('displayName') or p.get('name') or p['id']
            if keuze not in ('uit', 'niet') or naam.startswith(VOOR):
                continue
            houd = [] if keuze == 'uit' else [{'target': a['target']} for a in p.get('assignments') or [] if (a.get('target') or {}).get('groupId') != gid]
            if keuze == 'niet':
                houd.append({'target': {'@odata.type': G + 'exclusionGroupAssignmentTarget', 'groupId': gid}})
            c.g.post(f"{pad}/{p['id']}/assign", {'assignments': houd})
            gedaan.append(naam)
            c.L(f"Intune-profiel '{naam}' " + ('uitgezet (toewijzing weg, het profiel staat er nog).' if keuze == 'uit' else 'geldt niet meer voor de kioskcomputers.'))
    return gedaan


def _sync(c: Ctx, ids: list) -> int:
    r = parallel({i: (lambda i=i: c.g.post(f'/deviceManagement/managedDevices/{i}/syncDevice')) for i in ids}) if ids else {}
    return sum(not isinstance(x, Exception) for x in r.values())


def _uitvoeren(c: Ctx, spec: dict, comp: list, oud: dict) -> dict:
    klussen.stap(c, 'Kijken wat er nu staat', 0.05)
    f = _probeer(c, lambda: _basis(c))
    ks = _kiosken(c, f)
    zelf = next((k for k in ks if k['spec']['name'].lower() == spec['name'].lower()), None)
    if zelf:   # vanzelf aanmelden blijft zoals het is, voor computers en accounts die blijven
        spec = {**spec, 'pid': zelf['spec']['pid'], 'beeld': zelf['spec']['beeld'], 'mappen': zelf['spec']['mappen'], 'auto': {d: a for d, a in zelf['spec']['auto'].items() if d in comp and a['user'] in {u['id'] for u in spec['users']}}}
    entra = _entra(c)
    per = {d['id']: d for d in f['dev']}
    leden, weg = {}, []
    for i in comp:
        o = entra.get(str((per.get(i) or {}).get('azureADDeviceId') or '').lower())
        if o:
            leden[i] = o
        else:
            weg.append((per.get(i) or {}).get('deviceName') or 'een computer')
    if not leden:
        raise ApiFout('Geen van deze computers staat in Entra ID. Vernieuw het scherm en kies ze opnieuw.')
    for k in ks:   # één kiosk per computer
        if k is not zelf and k['spec']['groupId']:
            dubbel = {x['id'] for x in P._groep_leden(c, k['spec']['groupId'])} & set(leden.values())
            if dubbel:
                raise ApiFout(f"{_lijst([per[i]['deviceName'] for i, o in leden.items() if o in dubbel])} hoort al bij de kiosk '{k['spec']['name']}'. Een computer kan maar één kiosk hebben: haal hem daar eerst uit.")
    klussen.stap(c, 'Groep met de computers', 0.2)
    gid = _probeer(c, lambda: _groep(c, spec['name'], zelf['spec']['groupId'] if zelf else '', set(leden.values())))
    klussen.stap(c, 'Kioskprofiel maken', 0.4)
    prof = next((p for p in f['dc'] if p.get('displayName') == VOOR + spec['name']), None)
    _probeer(c, lambda: _profiel(c, spec, gid, prof))
    klussen.stap(c, 'Controlescript maken', 0.6)
    _probeer(c, lambda: _script(c, spec, gid, zelf['sid'] if zelf else ''))
    _whiteboard_weg(c, gid)
    klussen.stap(c, 'Oude profielen', 0.8)
    af = _probeer(c, lambda: _oude_weg(c, oud, gid))
    klussen.stap(c, 'Computers waarschuwen', 0.9)
    n = _sync(c, list(leden))
    c.t.weg('kiosk.stand', 'kiosk.anderen', 'in.profielen', 'in.apps', 'groepen')
    c.L(f"Kiosk '{spec['name']}' {'bijgewerkt' if zelf else 'aangemaakt'} voor {len(leden)} {'computer' if len(leden) == 1 else 'computers'}.")
    t = f"Uitgerold naar {len(leden)} {'computer' if len(leden) == 1 else 'computers'}, {n} direct gewaarschuwd. Start ze opnieuw op."
    return {'tekst': ' '.join([t] + ([f'Uitgezet: {_lijst(af)}.'] if af else []) + ([f'Niet in Entra ID en overgeslagen: {_lijst(weg)}.'] if weg else []))}


@api('kiosk.zet')
def kiosk_zet(c: Ctx, b: dict) -> dict:
    """{spec, computers: [id], old: {profiel: 'uit' | 'niet' | 'houd'}}: de kiosk maken of bijwerken (klus)."""
    spec = keur(b.get('spec') or {})
    comp = list(dict.fromkeys(str(x) for x in b.get('computers') or []))
    if not comp:
        raise ApiFout('Kies minimaal één computer.')
    if len(comp) > 300:
        raise ApiFout('Kies hooguit 300 computers per kiosk.')
    oud = {str(k): v for k, v in (b.get('old') or {}).items() if v in ('uit', 'niet')}
    return klussen.start(c, 'Kioskcomputers', [spec], lambda sub, s: _uitvoeren(sub, s, comp, oud), lambda s: s['name'], tegelijk=1)


def _zoek(c: Ctx, sid) -> dict:
    sid = str(sid or '')
    if not re.fullmatch(r'[\w-]{1,64}', sid):
        raise ApiFout('Kies een kiosk.')
    x = _probeer(c, lambda: c.g.get(f'{SCRIPTS}/{sid}'))
    spec = lees_spec(D.tekst_van(x))
    if not spec or not str(x.get('displayName') or '').startswith(VOOR):
        raise ApiFout('Deze kiosk is niet door de app gemaakt.')
    return spec


def _leden_intune(c: Ctx, spec: dict) -> list[dict]:
    if not spec['groupId']:
        return []
    leden, entra = {x['id'] for x in P._groep_leden(c, spec['groupId'])}, _entra(c)
    return [d for d in _computers(c) if entra.get(str(d.get('azureADDeviceId') or '').lower()) in leden]


@api('kiosk.controle')
def kiosk_controle(c: Ctx, b: dict) -> dict:
    """{id}: elke computer opnieuw laten controleren. Intune draait een script maar één keer; een nieuw ronde-nummer laat het opnieuw draaien.
    Maakt de app deze kiosk inmiddels anders (verouderd), dan gaat het profiel meteen mee."""
    spec = _zoek(c, b.get('id'))
    if _verouderd(spec):
        prof = next((p for p in _probeer(c, lambda: c.g.all(DC + '?$select=id,displayName')) if p.get('displayName') == VOOR + spec['name']), None)
        _probeer(c, lambda: _profiel(c, spec, spec['groupId'], prof))
        _whiteboard_weg(c, spec['groupId'])
    _probeer(c, lambda: _script(c, spec, spec['groupId'], str(b['id'])))
    n = _sync(c, [d['id'] for d in _leden_intune(c, spec)])
    c.t.weg('kiosk.stand')
    c.L(f"Kiosk '{spec['name']}': nieuwe controle gevraagd aan {n} {'computer' if n == 1 else 'computers'}. Dit kan een paar uur duren; na opnieuw opstarten gaat het sneller.")
    return {'done': n}


@api('kiosk.aanmelden')
def kiosk_aanmelden(c: Ctx, b: dict) -> dict:
    """{id, computers: {computer: account-ID | ''}, passwords: {account-ID: wachtwoord}}: welke computers melden vanzelf aan, en met wie ('' = niet).
    Het wachtwoord wordt hier per computer versleuteld en verder nergens bewaard of gelogd. Zonder nieuw wachtwoord blijft wat er al stond."""
    spec = _zoek(c, b.get('id'))
    namen = {u['id']: u['upn'] for u in spec['users']}
    ww = {str(k): str(v) for k, v in (b.get('passwords') or {}).items() if v}
    dev = {d['id']: d.get('deviceName') or d['id'] for d in _leden_intune(c, spec)}
    runs = _probeer(c, lambda: c.g.all(f"{SCRIPTS}/{b['id']}/deviceRunStates?$expand=managedDevice($select=id,deviceName)"))
    sleutel = {(x.get('managedDevice') or {}).get('id') or str(x.get('id') or '').rsplit(':', 1)[-1]: str((lees_uitslag(x.get('resultMessage')) or {}).get('k') or '') for x in runs}
    auto = {d: a for d, a in spec['auto'].items() if d in dev}
    for d, u in (b.get('computers') or {}).items():
        if d not in dev or (u and u not in namen):
            raise ApiFout('Kies computers en accounts van deze kiosk. Vernieuw het scherm en probeer het opnieuw.')
        oud, fp = auto.get(d), A.vinger(sleutel.get(d))
        if not u:
            auto.pop(d, None)
        elif not (oud and oud['user'] == u and u not in ww and (not fp or fp == oud['fp'])):
            if not fp:
                raise ApiFout(f"{dev[d]} heeft nog geen sleutel gemeld. Klik op Opnieuw controleren, start de computer opnieuw op en probeer het daarna nog eens.")
            if u not in ww:
                raise ApiFout(f'Vul het wachtwoord van {namen[u]} in.')
            auto[d] = {'fp': fp, 'user': u, 'blob': A.versleutel(sleutel[d], ww[u])}
    if auto == spec['auto']:
        raise ApiFout('Er is niets gewijzigd.')
    nieuw = {**spec, 'auto': auto}
    prof = next((p for p in _probeer(c, lambda: c.g.all(DC + '?$select=id,displayName')) if p.get('displayName') == VOOR + spec['name']), None)
    _probeer(c, lambda: _profiel(c, nieuw, spec['groupId'], prof))
    _probeer(c, lambda: _script(c, nieuw, spec['groupId'], str(b['id'])))
    _sync(c, list(dev))
    c.t.weg('kiosk.stand')
    aan = [f"{dev[d]} met {namen[a['user']]}" for d, a in auto.items()]
    c.L(f"Kiosk '{spec['name']}': " + (f"vanzelf aanmelden ingesteld voor {_lijst(aan)}." if aan else 'geen enkele computer meldt nog vanzelf aan.') + ' Start de computers opnieuw op.')
    return {'on': len(auto)}


def _beeld_scripts(c: Ctx, naam: str) -> list[dict]:
    patroon = re.compile(re.escape(VOOR_BEELD + naam) + r' \([0-9a-f]{12}, deel \d+ van \d+\)')
    return [s for s in c.g.all(SCRIPTS + '?$select=id,displayName') if patroon.fullmatch(str(s.get('displayName') or ''))]


@api('kiosk.achtergrond')
def kiosk_achtergrond(c: Ctx, b: dict) -> dict:
    """{id, image: 'data:image/jpeg;base64,...', name} of {id, off: true}: een eigen achtergrond op de computers van deze kiosk."""
    spec = _zoek(c, b.get('id'))
    oud = _probeer(c, lambda: _beeld_scripts(c, spec['name']))
    beeld, nieuw = {}, []
    if not b.get('off'):
        m = re.match(r'^data:image/jpeg;base64,([A-Za-z0-9+/=]+)$', str(b.get('image') or ''))
        if not m:
            raise ApiFout('Kies een afbeelding.')
        af, delen = A.beeld_delen(base64.b64decode(m[1]))
        beeld = {'af': af, 'name': re.sub(r'[^\w .()-]', '', str(b.get('name') or ''))[:80]}
        zelfde = [s for s in oud if f'({af},' in s['displayName']]
        compleet = len(zelfde) == len(delen)   # dezelfde afbeelding staat er al helemaal: niet nog eens sturen
        if compleet:
            oud = [s for s in oud if s not in zelfde]
        else:
            try:
                for i, t in enumerate(delen, 1):
                    x = _probeer(c, lambda t=t, i=i: c.g.post(SCRIPTS, {'@odata.type': G + 'deviceManagementScript', 'displayName': f"{VOOR_BEELD}{spec['name']} ({af}, deel {i} van {len(delen)})", 'description': UITLEG,
                                 'runAsAccount': 'system', 'enforceSignatureCheck': False, 'runAs32Bit': False, 'fileName': f'justdata-achtergrond-{i}.ps1', 'roleScopeTagIds': ['0'],
                                 'scriptContent': base64.b64encode(t.encode('ascii')).decode('ascii')}))
                    nieuw.append(x['id'])
                    _probeer(c, lambda i=x['id']: _toewijzen(c, f'{SCRIPTS}/{i}', 'deviceManagementScriptAssignments', spec['groupId']))
            except ApiFout:   # niets half achterlaten
                for i in nieuw:
                    c.g.delete(f'{SCRIPTS}/{i}')
                raise
    _probeer(c, lambda: _script(c, {**spec, 'beeld': beeld}, spec['groupId'], str(b['id'])))
    for s in oud:
        _probeer(c, lambda i=s['id']: c.g.delete(f'{SCRIPTS}/{i}'))
    n = _sync(c, [d['id'] for d in _leden_intune(c, spec)])
    c.t.weg('kiosk.stand')
    c.L(f"Kiosk '{spec['name']}': " + (f"achtergrond '{beeld['name']}' klaargezet voor {n} {'computer' if n == 1 else 'computers'}. Start ze opnieuw op." if beeld else 'eigen achtergrond weggehaald. Start de computers opnieuw op.'))
    return {'parts': len(nieuw)}


# ---------------------------------------------------------------- SharePoint-mappen in Verkenner
@api('kiosk.sites')
def kiosk_sites(c: Ctx, b: dict) -> dict:
    """De SharePoint-sites van deze klant, om een map uit te kiezen."""
    from .h_sharepoint import sp_sites
    return {'sites': sorted(({'url': s['url'], 'title': s['title']} for s in sp_sites(c, {})['sites']), key=lambda s: s['title'].lower())}


def _zonder_toegang(c: Ctx, groep: str, users: list[dict]) -> list[str]:
    """Welke kioskaccounts zijn geen lid van de groep achter deze site? Alleen te zeggen bij een besloten site met een groep; anders leeg."""
    try:
        g = c.g.get(f'/groups/{groep}?$select=id,visibility')
        if str(g.get('visibility') or '').lower() == 'public':
            return []
        leden = {x['id'].lower() for x in c.g.all(f'/groups/{groep}/transitiveMembers?$select=id&$top=999')} | {x['id'].lower() for x in c.g.all(f'/groups/{groep}/owners?$select=id&$top=999')}
    except ApiFout as e:
        log.info('Kiosk: leden van de site niet te lezen: %s', str(e)[:160])
        return []
    return [u['upn'] for u in users if u['id'] not in leden]


@api('kiosk.bibliotheken')
def kiosk_bibliotheken(c: Ctx, b: dict) -> dict:
    """{id, url}: de bibliotheken van een site, en welke kioskaccounts er (waarschijnlijk) niet bij mogen."""
    from . import h_klantteams as T
    from .h_sharepoint import sp_sites
    spec = _zoek(c, b.get('id'))
    site = next((s for s in sp_sites(c, {})['sites'] if s['url'] == b.get('url')), None)
    if not site:
        raise ApiFout('Deze site is niet gevonden bij deze klant. Vernieuw het scherm.')
    j = T.bibliotheken_van(c, site['url'])
    return {'libs': [{'listId': x['listId'], 'name': x['name'], 'title': x['title'], 'count': x['count'], 'folder': S.map_van('', '', x['folder'])['f']} for x in j['libs']], 'many': T.VEEL,
            'noAccess': _zonder_toegang(c, site['groupId'], spec['users']) if site.get('groupId') else []}


@api('kiosk.mappen')
def kiosk_mappen(c: Ctx, b: dict) -> dict:
    """{id, add: [{url, listId}], keep: [adres van een bibliotheek die er al in staat]}: precies deze SharePoint-bibliotheken staan vanzelf in Verkenner."""
    from . import h_klantteams as T
    from .h_sharepoint import sp_sites
    spec = _zoek(c, b.get('id'))
    houd = {str(x) for x in b.get('keep') or []}
    mappen = [m for m in spec['mappen'] if m['f'] in houd]
    per: dict = {}
    for x in b.get('add') or []:
        per.setdefault(str(x.get('url') or ''), []).append(str(x.get('listId') or '').lower())
    if mappen or per:
        S.eis_mappen(spec)
    bekend = {s['url'] for s in sp_sites(c, {})['sites']} if per else set()
    for url, lijsten in per.items():
        if url not in bekend:
            raise ApiFout('Deze site is niet gevonden bij deze klant. Vernieuw het scherm.')
        j = T.bibliotheken_van(c, url)
        er = {x['listId']: x for x in j['libs']}
        for l in lijsten:
            if l not in er:
                raise ApiFout('Een gekozen map bestaat niet meer. Kies hem opnieuw.')
            m = S.map_van(er[l]['name'], T.lib_id(c.t.id, j['siteId'], j['webId'], l, j['url']), er[l]['folder'])
            if m['f'] not in {y['f'] for y in mappen}:
                mappen.append(m)
    if len(mappen) > S.MAX_MAPPEN:
        raise ApiFout(f'Kies hooguit {S.MAX_MAPPEN} mappen.')
    mappen = S.keur_mappen(mappen)
    if mappen == spec['mappen']:
        raise ApiFout('Er is niets gewijzigd.')
    nieuw = {**spec, 'mappen': mappen}
    if _verouderd(spec):   # dan gaat het profiel meteen mee, anders past het script er niet bij
        prof = next((p for p in _probeer(c, lambda: c.g.all(DC + '?$select=id,displayName')) if p.get('displayName') == VOOR + spec['name']), None)
        _probeer(c, lambda: _profiel(c, nieuw, spec['groupId'], prof))
    _probeer(c, lambda: _script(c, nieuw, spec['groupId'], str(b['id'])))
    _sync(c, [d['id'] for d in _leden_intune(c, spec)])
    c.t.weg('kiosk.stand')
    c.L(f"Kiosk '{spec['name']}': " + (f"{_lijst([m['n'] for m in mappen])} {'komt' if len(mappen) == 1 else 'komen'} vanzelf in Verkenner." if mappen else 'er worden geen SharePoint-mappen meer gekoppeld.') + ' Start de computers opnieuw op.')
    return {'count': len(mappen)}


@api('kiosk.herstart')
def kiosk_herstart(c: Ctx, b: dict) -> dict:
    """{id, computers: [id]}: deze kioskcomputers nu opnieuw opstarten."""
    spec = _zoek(c, b.get('id'))
    goed = {d['id']: d['deviceName'] for d in _leden_intune(c, spec)}
    ids = [str(x) for x in b.get('computers') or [] if str(x) in goed]
    if not ids:
        raise ApiFout('Kies minimaal één computer van deze kiosk.')
    r = parallel({i: (lambda i=i: c.g.post(f'/deviceManagement/managedDevices/{i}/rebootNow')) for i in ids})
    fout = [i for i in ids if isinstance(r[i], Exception)]
    if len(fout) == len(ids):
        raise r[ids[0]]
    c.L(f"Opnieuw opstarten gevraagd: {', '.join(goed[i] for i in ids if i not in fout)}.")
    return {'done': len(ids) - len(fout), 'failed': [goed[i] for i in fout]}


@api('kiosk.weg')
def kiosk_weg(c: Ctx, b: dict) -> dict:
    """{id}: de kiosk uit Intune halen. De computers worden weer gewoon na de volgende synchronisatie en een herstart. De groep blijft staan."""
    spec = _zoek(c, b.get('id'))
    dev = _leden_intune(c, spec)
    prof = next((p for p in _probeer(c, lambda: c.g.all(DC + '?$select=id,displayName')) if p.get('displayName') == VOOR + spec['name']), None)
    _probeer(c, lambda: c.g.delete(f"{SCRIPTS}/{b['id']}"))   # eerst het script: dat zou de kiosk er anders weer op zetten
    for s in _probeer(c, lambda: _beeld_scripts(c, spec['name'])):
        _probeer(c, lambda i=s['id']: c.g.delete(f'{SCRIPTS}/{i}'))
    if prof:
        _probeer(c, lambda: c.g.delete(f"{DC}/{prof['id']}"))
    _sync(c, [d['id'] for d in dev])
    c.t.weg('kiosk.stand', 'in.profielen')
    c.L(f"Kiosk '{spec['name']}' verwijderd uit Intune. Start de computers opnieuw op.")
    return {}


def _opslaan(naam: str, data: bytes) -> str:
    from .h_macapple import _opslaan as opslaan
    return opslaan(naam, data)


@api('kiosk.proef')
def kiosk_proef(c: Ctx, b: dict) -> dict:
    """{spec}: scripts om de kiosk eerst op één computer te proberen, zonder Intune: een om hem erop te zetten en een om hem weg te halen."""
    spec = keur(b.get('spec') or {})
    kort = re.sub(r'[^A-Za-z0-9]+', '-', spec['name']).strip('-') or 'kiosk'
    pad = _opslaan(f'Kiosk-{kort}-proef.ps1', maak_script(spec, 'proef', True).replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii'))
    pad2 = _opslaan(f'Kiosk-{kort}-weghalen.ps1', ONGEDAAN.replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii'))
    return {'path': pad, 'undo': pad2}
