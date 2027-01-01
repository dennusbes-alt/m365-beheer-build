"""Services en register op een computer (v2.88), en de Datto-agent per klant downloaden.

Services en register: via het bestaande versleutelde kanaal van de verkenner (h_verkenner, console/verkenner.ps1). In Datto hoeft daarvoor
niets te veranderen en het is live (geen Datto-job per klik). Alles wat wijzigt komt als interne notitie op het ticket, met de oude waarde.
Een hele registersleutel verwijderen maakt eerst een reservekopie (.reg) op de computer zelf (ProgramData\\Justdata\\Registerbackup).

Agent: dezelfde links en installatieopdrachten als in Datto RMM (Add Device), per Datto-site.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

import requests

from . import h_console as H, h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')

# ---------------------------------------------------------------- services
# Stoppen hiervan breekt Windows of de verbinding met de computer (de Datto-agent draagt de console zelf)
VAST = {'cagservice': 'Dit is de Datto RMM-agent: daarmee loopt deze console. Herstart hem via Datto RMM.',
        **{n: 'Windows heeft deze service nodig om te blijven werken.' for n in
           ('rpcss', 'rpceptmapper', 'dcomlaunch', 'lsm', 'samss', 'brokerinfrastructure', 'power', 'plugplay', 'systemeventsbroker', 'coremessagingregistrar', 'gpsvc', 'profsvc')}}
SVC_ACTIES = {'start': 'gestart', 'stop': 'gestopt', 'herstart': 'herstart', 'auto': 'opstarttype automatisch', 'uitgesteld': 'opstarttype automatisch (uitgesteld)',
              'handmatig': 'opstarttype handmatig', 'uit': 'uitgeschakeld'}


@api('con.svc')
def con_svc(c: Ctx, b: dict) -> dict:
    """{id}: alle services van de computer."""
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'svc'}, 90)
    return {'l': r.get('l') or []}


# ---------------------------------------------------------------- v2.96: Windows-logboeken (alleen lezen, zoals Logboeken / Event Viewer)
EVT_BOVEN = ['System', 'Application', 'Security', 'Setup']


@api('con.evt.logs')
def con_evt_logs(c: Ctx, b: dict) -> dict:
    """{id}: alle logboeken met gebeurtenissen (System, Application, Security en Setup eerst)."""
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'evtlogs'}, 90)
    l = list({x['n'].lower(): x for x in (r.get('l') or []) if isinstance(x, dict) and x.get('n')}.values())   # soms dubbel in de lijst van Windows
    for n in EVT_BOVEN:   # Beveiliging staat er soms niet in als de lijst het niet kon lezen; als SYSTEM kan het wel
        if not any(x['n'].lower() == n.lower() for x in l):
            l.append({'n': n, 'c': None})
    rang = {n.lower(): i for i, n in enumerate(EVT_BOVEN)}
    l.sort(key=lambda x: (rang.get(x['n'].lower(), 99), x['n'].lower()))
    return {'l': l}


@api('con.evt')
def con_evt(c: Ctx, b: dict) -> dict:
    """{id, log, levels[1-5], audit['ok'|'fout'], hours, source, eventId, q, max}: gebeurtenissen, nieuwste eerst."""
    log = str(b.get('log') or '').strip()
    if not log or len(log) > 300 or re.search(r"['\"\x00-\x1f]", log):
        raise ApiFout('Kies een logboek.')
    lv = [int(x) for x in (b.get('levels') or []) if str(x).isdigit() and 1 <= int(x) <= 5]
    audit = [x for x in (b.get('audit') or []) if x in ('ok', 'fout')]
    try:
        uren = max(0.0, min(float(b.get('hours') or 0), 24 * 365))
    except (TypeError, ValueError):
        uren = 0.0
    try:
        mx = max(1, min(int(b.get('max') or 500), 2000))
    except (TypeError, ValueError):
        mx = 500
    ids = str(b.get('eventId') or '').strip()
    if ids and not re.fullmatch(r'[\d,; ]+', ids):
        raise ApiFout('Event-ID: alleen getallen (meerdere met een komma).')
    o = {'a': 'evt', 'p': log, 'lv': lv, 'audit': audit, 'uren': uren, 'max': mx,
         'bron': str(b.get('source') or '').strip()[:300], 'id': ids[:200], 'q': str(b.get('q') or '').strip()[:200]}
    s, v = V._v(c, b)
    r = V._doe(v, o, 150)
    gezien = s.setdefault('logboeken', [])
    if log not in gezien:   # in het ticketverslag één keer per logboek
        gezien.append(log)
        V._verslag(v, f"logboek {log} bekeken")
    return {'l': r.get('l') or [], 'meer': bool(r.get('meer')), 'searched': r.get('doorzocht') or 0}


@api('con.svc.doe')
def con_svc_doe(c: Ctx, b: dict) -> dict:
    """{id, naam, actie}: starten, stoppen, herstarten of het opstarttype wijzigen. Geeft de service zoals hij nu is."""
    naam, actie = str(b.get('naam') or '').strip(), str(b.get('actie') or '')
    if actie not in SVC_ACTIES:
        raise ApiFout('Onbekende actie.')
    if not naam or re.search(r'[\'"\\/]', naam):
        raise ApiFout('Onbekende service.')
    if actie in ('stop', 'herstart', 'uit', 'handmatig') and naam.lower() in VAST:
        raise ApiFout(f'{naam} kan hier niet worden gestopt of uitgezet. {VAST[naam.lower()]}')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'svcdo', 'p': naam, 'naam': actie}, 150)
    x = r.get('s') or {}
    V._verslag(v, f"service {x.get('d') or naam} ({naam}): {SVC_ACTIES[actie]}, nu {x.get('s', '?')} / {x.get('m', '?')}")
    return {'s': x}


# ---------------------------------------------------------------- register
KORT = {'HKEY_LOCAL_MACHINE': 'HKLM', 'HKEY_USERS': 'HKU', 'HKEY_CLASSES_ROOT': 'HKCR', 'HKEY_CURRENT_CONFIG': 'HKCC',
        'HKLM': 'HKLM', 'HKU': 'HKU', 'HKCR': 'HKCR', 'HKCC': 'HKCC'}
HIVES = [{'p': 'HKLM', 'naam': 'HKEY_LOCAL_MACHINE'}, {'p': 'HKU', 'naam': 'HKEY_USERS'}, {'p': 'HKCR', 'naam': 'HKEY_CLASSES_ROOT'}, {'p': 'HKCC', 'naam': 'HKEY_CURRENT_CONFIG'}]
# deze sleutels zelf nooit in één keer weg (wel wat eronder hangt)
BESCHERMD = {x.lower() for x in (
    'HKLM\\SOFTWARE\\Microsoft', 'HKLM\\SOFTWARE\\WOW6432Node', 'HKLM\\SOFTWARE\\Classes', 'HKLM\\SOFTWARE\\Policies', 'HKLM\\SOFTWARE\\CentraStage',
    'HKLM\\SOFTWARE\\Microsoft\\Windows', 'HKLM\\SOFTWARE\\Microsoft\\Windows NT', 'HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion',
    'HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion', 'HKLM\\SOFTWARE\\Policies\\Microsoft', 'HKLM\\SOFTWARE\\Policies\\Microsoft\\Windows',
    'HKLM\\SYSTEM\\CurrentControlSet', 'HKLM\\SYSTEM\\ControlSet001', 'HKLM\\SYSTEM\\ControlSet002', 'HKLM\\SYSTEM\\Setup', 'HKLM\\SYSTEM\\MountedDevices',
    'HKLM\\SYSTEM\\CurrentControlSet\\Control', 'HKLM\\SYSTEM\\CurrentControlSet\\Services', 'HKLM\\SYSTEM\\CurrentControlSet\\Enum')}
SOORTEN = ('String', 'ExpandString', 'MultiString', 'DWord', 'QWord', 'Binary')


def regpad(p: str) -> str:
    """'Computer\\HKEY_LOCAL_MACHINE\\Software\\' -> 'HKLM\\Software'. Leeg = de lijst met hoofdsleutels. HKCU kan niet (de console is SYSTEM)."""
    p = str(p or '').strip().strip('"').replace('/', '\\')
    p = re.sub(r'^(?i:computer)\\', '', p)
    p = re.sub(r'^(?i:Registry::)', '', p).replace(':\\', '\\').rstrip(':')
    p = re.sub(r'\\{2,}', r'\\', p).strip('\\')
    if not p:
        return ''
    kop, _, rest = p.partition('\\')
    if kop.upper() in ('HKCU', 'HKEY_CURRENT_USER'):
        raise ApiFout('HKEY_CURRENT_USER is hier het register van SYSTEM. Open HKEY_USERS en kies daar de gebruiker.')
    h = KORT.get(kop.upper())
    if not h:
        raise ApiFout('Een registerpad begint met HKEY_LOCAL_MACHINE (HKLM), HKEY_USERS (HKU), HKEY_CLASSES_ROOT (HKCR) of HKEY_CURRENT_CONFIG (HKCC).')
    if '\x00' in rest or len(rest) > 2000:
        raise ApiFout('Dit registerpad kan niet.')
    return h + ('\\' + rest if rest else '')


def _diepte(p: str) -> int:
    return len(p.split('\\'))


def _kan_weg(p: str) -> None:
    min_ = 4 if p.startswith('HKU\\') else 3   # HKU\<gebruiker>\Software\X, HKLM\SOFTWARE\X
    if _diepte(p) < min_ or p.lower() in BESCHERMD:
        raise ApiFout(f'{p} hoort bij Windows en kan hier niet in één keer worden verwijderd. Verwijder wat eronder staat.')


def _toon(w) -> str:
    """Waarde voor het verslag op het ticket (kort, zonder herkende wachtwoorden)."""
    if w is None:
        return '(leeg)'
    x = w.get('w')
    t = ' | '.join(x) if isinstance(x, list) else str(x if x is not None else '')
    return H.zonder_geheimen(f"{w.get('k')}: {t[:200]}{'...' if len(t) > 200 else ''}")


def _waarde_in(soort: str, w) -> object:
    """Invoer uit het venster controleren en omzetten naar wat de computer verwacht."""
    if soort not in SOORTEN:
        raise ApiFout('Kies het soort waarde.')
    if soort in ('String', 'ExpandString'):
        t = str(w if w is not None else '')
        if '\x00' in t or len(t) > 100_000:
            raise ApiFout('Deze tekst kan niet in het register.')
        return t
    if soort == 'MultiString':
        regels = w if isinstance(w, list) else str(w or '').split('\n')
        regels = [str(x).rstrip('\r') for x in regels]
        while regels and not regels[-1]:
            regels.pop()
        if any('\x00' in x for x in regels) or sum(len(x) for x in regels) > 100_000:
            raise ApiFout('Deze tekst kan niet in het register.')
        return regels
    if soort in ('DWord', 'QWord'):
        t = str(w or '').strip().replace(' ', '').replace('_', '').lower()
        try:
            n = int(t, 16) if t.startswith('0x') else int(t or '0')
        except ValueError as e:
            raise ApiFout('Vul een getal in (decimaal, of hexadecimaal met 0x ervoor).') from e
        top = 0xFFFFFFFF if soort == 'DWord' else 0xFFFFFFFFFFFFFFFF
        if n < 0:   # -1 = FFFFFFFF, zoals regedit het ook kent
            n += top + 1
        if not 0 <= n <= top:
            raise ApiFout(f"Dit getal past niet in een {'DWORD (32-bits)' if soort == 'DWord' else 'QWORD (64-bits)'}.")
        return str(n)
    t = re.sub(r'[\s,\-:]', '', str(w or ''))
    if t.lower().startswith('0x'):
        t = t[2:]
    if len(t) % 2 or not re.fullmatch(r'[0-9a-fA-F]*', t):
        raise ApiFout('Binaire gegevens: hexadecimaal in paren, bijvoorbeeld 01 00 FF.')
    if len(t) > 2 * 1_000_000:
        raise ApiFout('Te veel binaire gegevens.')
    return t.upper()


def _naam(n, wat: str = 'waarde') -> str:
    n = str(n if n is not None else '')
    if '\x00' in n or len(n) > 16383 or (wat == 'sleutel' and (not n.strip() or '\\' in n or len(n) > 255)):
        raise ApiFout('Deze naam kan niet' + (' (geen \\ en maximaal 255 tekens).' if wat == 'sleutel' else '.'))
    return n


@api('con.reg')
def con_reg(c: Ctx, b: dict) -> dict:
    """{id, p}: subsleutels en waarden van een registersleutel ('' = de hoofdsleutels)."""
    p = regpad(b.get('p'))
    if not p:   # de hoofdsleutels: vast, niet van de computer
        H._sessie(c, b)
        return {'p': '', 'sub': [h['p'] for h in HIVES], 'labels': {h['p']: h['naam'] for h in HIVES}, 'w': []}
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'regls', 'p': p}, 60)
    return {'p': p, 'sub': sorted(r.get('sub') or [], key=str.lower), 'w': sorted(r.get('w') or [], key=lambda x: str(x.get('n')).lower()),
            'labels': r.get('labels') or {}, 'meer': bool(r.get('meer'))}


@api('con.reg.zoek')
def con_reg_zoek(c: Ctx, b: dict) -> dict:
    """{id, p, q}: zoeken onder een sleutel (sleutelnamen, waardenamen en tekst), max. 45 seconden en 500 treffers."""
    p = regpad(b.get('p'))
    q = str(b.get('q') or '').strip()
    if not p:
        raise ApiFout('Kies eerst een sleutel om in te zoeken (bijvoorbeeld HKLM\\SOFTWARE).')
    if len(q) < 2:
        raise ApiFout('Typ minstens 2 tekens.')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'regzoek', 'p': p, 'q': q[:200]}, 75)
    return {'l': r.get('l') or [], 'meer': bool(r.get('meer'))}


@api('con.reg.zet')
def con_reg_zet(c: Ctx, b: dict) -> dict:
    """{id, p, naam, soort, w, oud?, nieuw?}: waarde maken of wijzigen (oud = vorige naam bij hernoemen)."""
    p = regpad(b.get('p'))
    if not p or _diepte(p) < 2:
        raise ApiFout('Kies eerst een sleutel.')
    soort = str(b.get('soort') or '')
    o = {'a': 'regzet', 'p': p, 'naam': _naam(b.get('naam')), 'soort': soort, 'w': _waarde_in(soort, b.get('w')), 'nieuw': bool(b.get('nieuw'))}
    if b.get('oud') is not None:
        o['oud'] = _naam(b.get('oud'))
    s, v = V._v(c, b)
    r = V._doe(v, o, 60)
    nm = o['naam'] or '(Standaard)'
    if o.get('oud') is not None and o['oud'] != o['naam']:
        V._verslag(v, f"register {p}: waarde {o['oud'] or '(Standaard)'} hernoemd naar {nm}; was {_toon(r.get('oud'))}, nu {_toon(r.get('nu'))}")
    elif r.get('oud'):
        V._verslag(v, f"register {p}: waarde {nm} gewijzigd; was {_toon(r.get('oud'))}, nu {_toon(r.get('nu'))}")
    else:
        V._verslag(v, f"register {p}: nieuwe waarde {nm} = {_toon(r.get('nu'))}")
    return {'nu': r.get('nu')}


@api('con.reg.nieuw')
def con_reg_nieuw(c: Ctx, b: dict) -> dict:
    """{id, p, naam}: nieuwe subsleutel."""
    p = regpad(b.get('p'))
    if not p:
        raise ApiFout('Kies eerst een sleutel.')
    naam = _naam(str(b.get('naam') or '').strip(), 'sleutel')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'regnieuw', 'p': p, 'naam': naam}, 60)
    V._verslag(v, f"register: nieuwe sleutel {r.get('p')}")
    return {'p': r.get('p')}


@api('con.reg.weg')
def con_reg_weg(c: Ctx, b: dict) -> dict:
    """{id, p, l: waardenamen} of {id, p, sleutel: true}: waarden of een hele sleutel verwijderen (sleutel: eerst een .reg-reservekopie op de computer)."""
    p = regpad(b.get('p'))
    if not p:
        raise ApiFout('Kies eerst een sleutel.')
    s, v = V._v(c, b)
    if b.get('sleutel'):
        _kan_weg(p)
        r = V._doe(v, {'a': 'regweg', 'p': p, 'naam': 'sleutel'}, 180)
        V._verslag(v, f"register: sleutel {p} verwijderd (met alles eronder); reservekopie op de computer: {r.get('backup')}")
        return {'backup': r.get('backup')}
    l = [_naam(x) for x in (b.get('l') or [])][:500]
    if not l:
        raise ApiFout('Kies eerst wat je wilt verwijderen.')
    r = V._doe(v, {'a': 'regweg', 'p': p, 'l': l}, 60)
    for w in r.get('oud') or []:
        V._verslag(v, f"register {p}: waarde {w.get('n') or '(Standaard)'} verwijderd; was {_toon(w)}")
    return {'n': r.get('n', 0), 'f': r.get('f') or []}


# ---------------------------------------------------------------- Datto-agent per klant (Add Device)
def _platform() -> str:
    from .h_rmm import _sleutels
    sl = _sleutels()
    if not sl:
        raise ApiFout('Datto RMM is nog niet gekoppeld (Beheer > Instellingen).')
    m = re.match(r'https://([a-z]+)-api\.centrastage\.net', sl['url'])
    if not m:
        raise ApiFout('Het Datto-platform is onbekend (API URL in de instellingen).')
    return m.group(1)


def links(platform: str, site_uid: str) -> dict:
    basis = f'https://{platform}.rmm.datto.com/download-agent'
    w, m, lx = f'{basis}/windows/{site_uid}', f'{basis}/mac/{site_uid}', f'{basis}/linux/{site_uid}'
    return {
        'windows': {'url': w, 'cmd': f'(New-Object System.Net.WebClient).DownloadFile("{w}", "$env:TEMP/AgentInstall.exe");start-process "$env:TEMP/AgentInstall.exe"',
                    'cmdLabel': 'PowerShell (als beheerder)'},
        'mac': {'url': m, 'cmd': f'cd /tmp && curl -L -o AgentInstall.zip "{m}" && unzip -o AgentInstall.zip && sudo installer -pkg "AgentSetup/CAG.pkg" -target /',
                'cmdLabel': 'Terminal'},
        'linux': {'url': lx, 'cmd': f'cd /tmp && sudo wget -O setup.sh "{lx}" && sudo sh setup.sh', 'cmdLabel': 'Terminal (vereist mono-devel)'},
    }


def _site(site_uid: str) -> dict:
    from .h_rmm import site_van
    if not re.fullmatch(r'[0-9a-fA-F-]{8,64}', site_uid or ''):
        raise ApiFout('Kies een klant (Datto-site).')
    s = site_van(site_uid)   # net aangemaakt: staat dan nog niet in de onthouden lijst
    if not s:
        raise ApiFout('Deze Datto-site bestaat niet (meer).')
    return s


@api('rmm.agent')
def rmm_agent(c: Ctx, b: dict) -> dict:
    """{siteUid}: downloadlinks en installatieopdrachten van de Datto-agent voor deze klant (Windows, macOS, Linux)."""
    from .h_backup import _zet_auth
    _zet_auth(c)
    uid = str(b.get('siteUid') or '')
    s = _site(uid)
    on_demand = bool(s.get('onDemand'))
    return {'site': s.get('name') or '', 'siteUid': uid, 'onDemand': on_demand, 'links': links(_platform(), uid),
            'devices': (s.get('devicesStatus') or {}).get('numberOfDevices')}


_GEDOWNLOAD: dict[str, str] = {}


@api('rmm.agent.download')
def rmm_agent_download(c: Ctx, b: dict) -> dict:
    """{siteUid, os}: de agent van deze klant in Downloads zetten (zelfde bestand als Download in Datto)."""
    from .h_backup import _zet_auth
    _zet_auth(c)
    uid, soort = str(b.get('siteUid') or ''), str(b.get('os') or '')
    if soort not in ('windows', 'mac', 'linux'):
        raise ApiFout('Kies Windows, macOS of Linux.')
    s = _site(uid)
    url = links(_platform(), uid)[soort]['url']
    try:
        r = requests.get(url, stream=True, timeout=(15, 120), allow_redirects=True)
    except requests.RequestException as e:
        raise ApiFout('Datto is niet bereikbaar om de agent te downloaden. Probeer het zo opnieuw.') from e
    with r:
        if r.status_code in (404, 500):   # Datto geeft 500 bij een onbekende of niet-geschikte site
            raise ApiFout('Datto heeft geen agent voor deze klant en dit systeem' + (' (macOS en Linux kunnen alleen op een Managed site).' if soort != 'windows' else '.'))
        if r.status_code >= 400:
            raise ApiFout(f'Datto gaf een fout bij het downloaden ({r.status_code}).')
        if 'text/html' in (r.headers.get('content-type') or '').lower():
            raise ApiFout('Datto gaf een webpagina in plaats van de agent. Download hem via Datto RMM (Add Device).')
        naam = ''
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', r.headers.get('content-disposition') or '', re.I)
        if m:
            naam = unquote(m.group(1)).strip()
        if not naam:
            naam = f"AgentSetup_{s.get('name') or 'klant'}" + {'windows': '.exe', 'mac': '.zip', 'linux': '.sh'}[soort]
        map_ = Path.home() / 'Downloads'
        if not map_.is_dir():
            map_ = Path.home()
        doel = V._vrij(map_, V.lokale_naam(naam))
        deel = doel.with_name(doel.name + '.deel')
        groot = 0
        try:
            with open(deel, 'wb') as f:
                for stuk in r.iter_content(1 << 20):
                    groot += len(stuk)
                    if groot > 500 * 1024 * 1024:
                        raise ApiFout('Het bestand is onverwacht groot; download gestopt.')
                    f.write(stuk)
            if groot < 1024:
                raise ApiFout('Datto gaf een leeg bestand. Download de agent via Datto RMM (Add Device).')
            os.replace(deel, doel)
        except (OSError, requests.RequestException) as e:
            raise ApiFout(f'Opslaan in Downloads lukte niet: {e}') from e
        finally:
            if deel.exists():
                try:
                    deel.unlink()
                except OSError:
                    pass
    V._merk(doel)
    sleutel = f'{uid}:{soort}:{time.time()}'
    _GEDOWNLOAD[sleutel] = str(doel)
    log.info('Datto-agent (%s) gedownload: %d bytes', soort, groot)
    return {'naam': doel.name, 'pad': str(doel), 'groot': groot, 'x': sleutel}


@api('rmm.agent.tonen')
def rmm_agent_tonen(c: Ctx, b: dict) -> dict:
    """{x}: de gedownloade agent aanwijzen in Verkenner of Finder."""
    p = _GEDOWNLOAD.get(str(b.get('x') or ''))
    if not p or not os.path.exists(p):
        raise ApiFout('Het bestand staat niet meer in Downloads.')
    if sys.platform == 'darwin':
        subprocess.Popen(['/usr/bin/open', '-R', p], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os.name == 'nt':
        subprocess.Popen(f'explorer.exe /select,"{p}"', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return {}
