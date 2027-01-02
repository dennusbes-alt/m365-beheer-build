"""Extern bureaublad (RDP) naar een server via de Justdata console (v2.82), zonder Agent Browser en zonder open poorten.

De app luistert alleen op 127.0.0.1 en stuurt het RDP-verkeer versleuteld (eigen sleutels van de verkenner, h_verkenner) via het doorgeefluik naar
de computer, die het aan zijn eigen RDP-poort geeft. Andere adressen zijn niet mogelijk. Windows: venster in Justdata-stijl (console/rdp.ps1,
eigen proces) of de gewone RDP-app; Mac: Windows App / Microsoft Remote Desktop. Inloggegevens typt de medewerker in dat venster: de app ziet ze
niet. Verloop staat in het verslag op het ticket.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests

from . import h_console as H, h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
BLOK = 65536


def _map() -> Path:
    return Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'console' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent / 'console'


def bericht(v: dict, o: dict) -> None:
    """Vanuit h_verkenner._bericht (binnen v['cv'])."""
    t = v['tun'].get(str(o.get('x')))
    if t:
        if o.get('ok'):
            t['open'] = True
        if o.get('dicht'):
            t['eind'] = int(o.get('n') or 0)
            t['fout'] = str(o.get('fout') or '')[:200]


def _post(v: dict, a: str, x: str, i: int, data: bytes = b'', weg: str = ''):
    return v['http'].post(v['relay'], headers={**V._kop(v, a, x, i), 'X-Snel': '1', **({'X-Weg': weg} if weg else {})}, data=data, timeout=30)


def _verbinding(v: dict, r: dict, sok: socket.socket) -> None:
    """Een TCP-verbinding van de RDP-client."""
    x = secrets.token_hex(8)
    t = {'open': False, 'eind': None, 'fout': '', 'stop': False}
    v['tun'][x] = t
    uit: queue.Queue = queue.Queue(8)
    st = {'in': 0, 'af': 0, 'klaar': {}, 'weg': []}
    cv = threading.Condition()

    def leeft() -> bool:
        return not t['stop'] and v['stand'] == 'open' and not r['stop']

    def stuurder() -> None:
        while leeft():
            try:
                i, d = uit.get(timeout=0.5)
            except queue.Empty:
                continue
            data, mis = V._dicht(v, x, i, d), 0
            while leeft():
                try:
                    c = _post(v, 'put', x, i, data).status_code
                    if c == 200:
                        break
                    if c == 404:
                        t['stop'] = True
                    elif c == 429:
                        time.sleep(0.02)
                        continue
                except requests.RequestException:
                    pass
                mis += 1
                if mis > 25:
                    t['stop'] = True
                time.sleep(min(1, 0.1 * mis))

    def haler() -> None:
        while leeft():
            with cv:
                i = st['in']
                st['in'] += 1
            mis = 0
            while leeft():
                if t['eind'] is not None and i >= t['eind']:
                    return
                with cv:
                    weg, st['weg'] = st['weg'][:60], st['weg'][60:]
                try:
                    a = _post(v, 'get', x, i, weg=','.join(map(str, weg)))
                    if a.status_code == 200 and a.content:
                        d = V._openen(v, x, i, a.content)
                        with cv:
                            st['klaar'][i] = d
                            st['weg'].append(i)
                            cv.notify_all()
                            while leeft() and i - st['af'] > 12:
                                cv.wait(0.5)
                        break
                    if a.status_code == 404:
                        t['stop'] = True
                    elif a.status_code != 204:
                        mis += 1
                except requests.RequestException:
                    with cv:
                        st['weg'] = weg + st['weg']
                    mis += 1
                except (ApiFout, ValueError):
                    t['stop'] = True
                if mis > 25:
                    t['stop'] = True
                if mis:
                    time.sleep(min(1, 0.1 * mis))

    def schrijver() -> None:
        while leeft():
            with cv:
                while leeft() and st['af'] not in st['klaar']:
                    if t['eind'] is not None and st['af'] >= t['eind']:
                        t['stop'] = True
                        return
                    cv.wait(0.3)
                d = st['klaar'].pop(st['af'], None)
                if d is None:
                    return
                st['af'] += 1
                cv.notify_all()
            try:
                sok.sendall(d)
                r['in'] += len(d)
            except OSError:
                t['stop'] = True
    n = 0
    try:
        sok.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        V._stuur(v, {'t': 'tun', 'x': x, 'a': 'open', **({'net': 1} if r.get('net') else {})})   # net: meerdere verbindingen naar apparaten (h_netweb)
        tot = time.time() + 20
        with v['cv']:
            while not t['open'] and t['eind'] is None and v['stand'] == 'open' and time.time() < tot:
                v['cv'].wait(0.5)
        if not t['open']:
            r['fout'] = t['fout'] or ('De doorgang naar het netwerk kwam niet tot stand.' if r.get('net') else 'De server neemt geen RDP-verbinding aan.')
            return
        r['fout'], r['verb'] = '', r['verb'] + 1
        dr = [threading.Thread(target=f, daemon=True) for f in [stuurder] * 4 + [haler] * 4 + [schrijver]]
        for w in dr:
            w.start()
        sok.settimeout(1)
        while leeft():
            try:
                d = sok.recv(BLOK)
            except TimeoutError:
                continue
            if not d:
                break
            v['gebruikt'] = time.time()
            r['uit'] += len(d)
            uit.put((n, d))
            n += 1
        for _ in range(60):
            if not leeft() or uit.empty():
                break
            time.sleep(0.02)
    except (OSError, ApiFout):
        pass
    finally:
        if t['open']:
            r['verb'] -= 1
        t['stop'] = True
        try:
            sok.close()
        except OSError:
            pass
        if v['stand'] == 'open':
            try:
                V._stuur(v, {'t': 'tun', 'x': x, 'a': 'dicht'})
            except ApiFout:
                pass
            time.sleep(0.4)
            V._wis(v, {'id': x})
        v['tun'].pop(x, None)


def _luister(v: dict, r: dict) -> None:
    r['sok'].settimeout(1)
    while not r['stop'] and v['stand'] == 'open':
        try:
            sok, _ = r['sok'].accept()
        except TimeoutError:
            if r['proc'] is not None and r['proc'].poll() is not None and not r['verb']:
                break
            continue
        except OSError:
            break
        if len(v['tun']) >= 4:
            sok.close()
            continue
        threading.Thread(target=_verbinding, args=(v, r, sok), daemon=True, name='rdp').start()
    r['stop'] = True
    try:
        r['sok'].close()
    except OSError:
        pass
    if r['proc'] is not None and r['proc'].poll() is None:
        r['proc'].terminate()
    if r['bestand']:
        try:
            os.unlink(r['bestand'])
        except OSError:
            pass
    V._verslag(v, f"extern bureaublad (RDP) gesloten na {max(1, round((time.time() - r['begin']) / 60))} min")


@api('con.rdp.info')
def con_rdp_info(c: Ctx, b: dict) -> dict:
    """{id}: staat RDP aan op deze computer, en wie is er aangemeld?"""
    _, v = V._v(c, b)
    r = V._doe(v, {'a': 'rdp'}, 40)
    v['server'] = bool(r.get('server'))
    return r


# ---------------------------------------------------------------- roterende wachtwoorden uit IT Glue (v2.83)
# Alleen wachtwoorden die IT Glue zelf roteert (include=rotatable_password), alleen van de klant van deze server, alleen bij servers. De lijst bevat
# nooit het wachtwoord; dat wordt pas bij Verbinden opgehaald en gaat via stdin naar het RDP-venster: nooit naar de interface, opdrachtregel,
# schijf of het logboek. IT Glue legt de opvraging vast.
def _organisatie(s: dict) -> tuple[dict | None, str, dict]:
    from . import h_itglue as I, h_rmm as R
    d = next((x for x in R._apparaten() if x['uid'] == s['uid']), None) or R._vorm(R._req('GET', f"/api/v2/device/{s['uid']}"))
    namen = [d.get('site') or '']
    try:
        bedr = R._bedrijf(d['siteUid'], d['site'])
        namen.insert(0, (bedr or {}).get('name') or '')
    except ApiFout:
        pass
    namen = list(dict.fromkeys(x for x in namen if x))
    for n in namen:
        o = I._organisatie(n)
        if o:
            return o, n, d
    orgs = [{'id': o['id'], 'name': (o.get('attributes') or {}).get('name') or ''} for o in I._alle('/organizations')]   # andere schrijfwijze: alleen bij precies een treffer
    for n in namen:
        l = [o for o in orgs if R.zelfde_naam(o['name'], n)]
        if len(l) == 1:
            return l[0], n, d
    return None, namen[0] if namen else '', d


BS = '\\'


def _kale_naam(u: str) -> str:
    """'DOMEIN<bs>naam', 'naam@domein.local' en 'naam' -> 'naam' (kleine letters)."""
    u = str(u or '').strip().lower()
    return u.split(BS)[-1].split('@')[0].strip()


def _ingelogd(dev: dict, host: str) -> tuple[str, str]:
    """(domein, gebruikersnaam) van de laatst ingelogde gebruiker volgens Datto RMM, bijv. ('DOMEIN', 'beheerder').
    Domein gelijk aan de computernaam of WORKGROUP = lokaal account: '.'."""
    u = str((dev or {}).get('user') or '').strip()
    dom = u.split(BS)[0].strip() if BS in u else str((dev or {}).get('domain') or '').strip()
    if dom and dom.lower() in ('workgroup', host.lower(), host.split('.')[0].lower()):
        dom = '.'
    return dom, _kale_naam(u)


def _aanmeldnaam(user: str, dom: str) -> str:
    """Naam voor het RDP-venster: met een domein of @ ongewijzigd, anders DOMEIN<bs>naam (of .<bs>naam bij een lokaal account)."""
    user = str(user or '').strip()
    if not user or BS in user or '@' in user or not dom:
        return user
    return dom + BS + user


def _is_roterend(x: dict, inbegrepen: set) -> bool:
    for bron in (x.get('relationships') or {}, x.get('attributes') or {}):
        for k, w in bron.items():
            if re.search(r'rotat', k, re.I):
                w = w.get('data') if isinstance(w, dict) and 'data' in w else w
                if w and not (isinstance(w, dict) and 'data' not in w and set(w) <= {'links', 'meta'}):
                    return True
    return str(x.get('id')) in inbegrepen


def _kort(x: dict) -> dict:
    a = x.get('attributes') or {}
    return {'id': str(x['id']), 'name': str(a.get('name') or ''), 'user': str(a.get('username') or ''), 'category': str(a.get('password-category-name') or ''), 'resource': str(a.get('cached-resource-name') or ''),
            'updated': str(a.get('password-updated-at') or a.get('updated-at') or '')[:16].replace('T', ' ')}


_GELOGD: set = set()


def _lijst(org: str) -> tuple[list[dict], set]:
    """Alle wachtwoordnamen van de klant (nooit de wachtwoorden) en welke daarvan roteren."""
    from . import h_itglue as I
    from concurrent.futures import ThreadPoolExecutor
    alles, inb, met_rel, pag = [], set(), False, 1
    while pag <= 20:
        d = I._req('GET', f'/organizations/{int(org)}/relationships/passwords', params={'include': 'rotatable_password', 'page[size]': 200, 'page[number]': pag})
        for y in d.get('included') or []:
            if re.search(r'rotat', str(y.get('type')), re.I):
                ya = y.get('attributes') or {}
                inb |= {str(ya[k]) for k in ('password-id', 'password_id') if ya.get(k)}
        for x in d.get('data') or []:
            if str((x.get('attributes') or {}).get('organization-id') or org) == str(org):
                alles.append(x)
                met_rel = met_rel or any(re.search(r'rotat', k, re.I) for k in (x.get('relationships') or {}))
        if not ((d.get('meta') or {}).get('next-page') or (d.get('links') or {}).get('next')):
            break
        pag += 1
    rot = {str(x['id']) for x in alles if _is_roterend(x, inb)}
    if alles and not rot and not met_rel:   # de lijst zegt niets over rotatie: per wachtwoord navragen (uitdrukkelijk zonder het wachtwoord)
        def een(x: dict) -> str:
            try:
                e = I._req('GET', f"/organizations/{int(org)}/relationships/passwords/{x['id']}", params={'include': 'rotatable_password', 'show_password': 'false'})
                if 'velden' not in _GELOGD:
                    _GELOGD.add('velden')
                    q = e.get('data') or {}
                    log.info('IT Glue-wachtwoord: velden %s, relaties %s, included %s', sorted(q.get('attributes') or {}), sorted(q.get('relationships') or {}), sorted({str(z.get('type')) for z in e.get('included') or []}))
                if _is_roterend(e.get('data') or {}, set()) or any(re.search(r'rotat', str(z.get('type')), re.I) for z in e.get('included') or []):
                    return str(x['id'])
            except ApiFout:
                pass
            return ''
        kand = [x for x in alles if (x.get('attributes') or {}).get('username')][:60]
        with ThreadPoolExecutor(4) as ex:
            rot = {y for y in ex.map(een, kand) if y}
    log.info('IT Glue-wachtwoorden: %s in de lijst, %s roterend, relatie in lijst %s', len(alles), len(rot), met_rel)
    return [_kort(x) for x in alles], rot


@api('con.rdp.wachtwoorden')
def con_rdp_wachtwoorden(c: Ctx, b: dict) -> dict:
    """{id}: roterende wachtwoorden van deze klant in IT Glue (zonder het wachtwoord zelf), en altijd de reden als er niets is."""
    from . import h_itglue as I
    from .h_backup import GEDEELD
    from .rechten import is_directie
    s, v = V._v(c, b)
    if not v.get('server'):
        return {'items': [], 'reason': ''}
    if not I._sleutel():
        return {'items': [], 'reason': 'IT Glue is niet gekoppeld (Instellingen).'}
    org, naam, dev = _organisatie(s)
    if not org:
        return {'items': [], 'reason': f"Geen IT Glue-organisatie gevonden met de naam '{naam}'. Maak de naam in IT Glue gelijk aan die in Autotask of Datto."}
    host = str(s['info'].get('host') or s['device']).lower()
    dom, wie = _ingelogd(dev, host)
    alles, rot = _lijst(str(org['id']))
    aan = {str(x) for x in (_aangewezen(60).get(str(org['id'])) or [])}
    l = [dict(x) for x in alles if x['id'] in rot or x['id'] in aan]
    for x in l:
        x['login'] = _aanmeldnaam(x['user'], dom)
        x['match'] = (bool(wie) and _kale_naam(x['user']) == wie) or (bool(host) and host in f"{x['name']} {x['resource']}".lower())
        x['chosen'] = x['id'] not in rot
    l.sort(key=lambda x: (not x['match'], x['name'].lower()))
    v['ww'] = {x['id']: {**x, 'org': str(org['id'])} for x in l}
    d = is_directie(c.staat)
    v['wworg'] = (str(org['id']), {x['id'] for x in alles})
    reden = '' if l else (f"IT Glue geeft geen wachtwoorden van {org['name']} terug. Waarschijnlijk mist de API-sleutel 'Password Access' (Account > Settings > API Keys)." if not alles
                          else f"IT Glue geeft {len(alles)} wachtwoord(en) van {org['name']}, maar meldt bij geen daarvan dat het roteert.")
    gekozen = {y['id'] for y in l}
    bijna = [x for x in alles if wie and _kale_naam(x['user']) == wie and x['id'] not in gekozen]
    if bijna:   # wel een wachtwoord voor de ingelogde gebruiker, maar IT Glue meldt geen rotatie: nooit zomaar tonen (Keeper is leidend)
        reden = (reden + ' ' if reden else '') + (f"Er staat wel een IT Glue-wachtwoord voor {wie} ('{bijna[0]['name']}'), maar IT Glue meldt niet dat het roteert. "
                                                  + ('Is het een roterend serverwachtwoord, wijs het dan aan met de link hieronder.' if is_directie(c.staat) else 'De directie kan het aanwijzen.'))
    return {'items': l[:100], 'reason': reden, 'org': org['name'], 'directie': d, 'all': [{k: x[k] for k in ('id', 'name', 'user', 'category', 'resource')} for x in alles if x['user']][:500] if d else []}


def _aangewezen(ttl: int) -> dict:
    """Door de directie aangewezen IT Glue-wachtwoorden per organisatie: {orgId: [ids]}. Gedeelde opslag bewaart tekst (JSON)."""
    from .h_backup import GEDEELD
    try:
        d = json.loads(GEDEELD.lees_raw('rdp-itglue', ttl) or '{}')
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


@api('con.rdp.aanwijzen')
def con_rdp_aanwijzen(c: Ctx, b: dict) -> dict:
    """{id, ids}: (directie) welke IT Glue-wachtwoorden van deze klant bij RDP te kiezen zijn, voor als IT Glue de rotatie niet meldt."""
    from .h_backup import GEDEELD
    from .rechten import is_directie
    _, v = V._v(c, b)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie wijst wachtwoorden aan.')
    org, mag = v.get('wworg') or ('', set())
    if not org:
        raise ApiFout('Controleer eerst opnieuw.')
    d = _aangewezen(0)
    d[org] = sorted({str(x) for x in b.get('ids') or []} & mag)
    GEDEELD.schrijf_raw('rdp-itglue', json.dumps({k: v for k, v in d.items() if v}, separators=(',', ':')) or None)
    return {'n': len(d[org])}


def _geheim(v: dict, i: str) -> str:
    """Het actuele wachtwoord, pas op het moment van verbinden (het kan intussen geroteerd zijn)."""
    from . import h_itglue as I
    x = (v.get('ww') or {}).get(i)
    if not x or not v.get('server'):
        raise ApiFout('Kies het wachtwoord opnieuw.')
    d = I._req('GET', f"/organizations/{int(x['org'])}/relationships/passwords/{int(i)}", params={'show_password': 'true'})
    w = ((d.get('data') or {}).get('attributes') or {}).get('password')
    if not w:
        raise ApiFout("IT Glue geeft het wachtwoord niet vrij. Zet bij de API-sleutel in IT Glue (Account > Settings > API Keys) 'Password Access' aan.")
    return str(w)


def _mac_klembord(w: str) -> None:
    """Mac: Windows App neemt geen wachtwoord aan. Plakken (Cmd+V); na 45 seconden weer van het klembord, als het er nog op staat."""
    subprocess.run(['/usr/bin/pbcopy'], input=w.encode(), timeout=10, check=False)

    def weg() -> None:
        try:
            if subprocess.run(['/usr/bin/pbpaste'], capture_output=True, timeout=10).stdout == w.encode():
                subprocess.run(['/usr/bin/pbcopy'], input=b'', timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
    t = threading.Timer(45, weg)
    t.daemon = True
    t.start()


@api('con.rdp.start')
def con_rdp_start(c: Ctx, b: dict) -> dict:
    """{id, user?, klembord, vol, app: justdata | windows}"""
    s, v = V._v(c, b)
    V._wacht_open(v)
    r = v.get('rdp')
    if r and not r['stop']:
        raise ApiFout('Er staat al een extern bureaublad open op deze computer.')
    user = re.sub(r'[\r\n"\x00]', '', str(b.get('user') or '')).strip()[:200]
    x_ = (v.get('ww') or {}).get(str(b.get('ww'))) if b.get('ww') else None
    geheim = _geheim(v, str(b['ww'])) if b.get('ww') else ''
    if x_ and not user:
        user = re.sub(r'[\r\n"\x00]', '', x_.get('login') or x_['user']).strip()[:200]
    naam = re.sub(r'[^\w .\-]', '', str(s['info'].get('host') or s['device']))[:60] or 'Server'
    sok = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == 'nt':
        sok.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sok.bind(('127.0.0.1', 0))
    sok.listen(4)
    poort = sok.getsockname()[1]
    r = v['rdp'] = {'sok': sok, 'stop': False, 'proc': None, 'bestand': '', 'in': 0, 'uit': 0, 'verb': 0, 'fout': '', 'begin': time.time()}
    klem, vol = bool(b.get('klembord', True)), bool(b.get('vol'))
    try:
        if os.name == 'nt' and (geheim or b.get('app') != 'windows'):
            ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
            cmd = [ps, '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', str(_map() / 'rdp.ps1'), '-poort', str(poort), '-naam', naam, '-klembord', '1' if klem else '0', '-vol', '1' if vol else '0',
                   '-ikoon', str(_map() / 'icoon.ico' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'assets' / 'icoon.ico')]
            r['proc'] = subprocess.Popen(cmd + (['-gebruiker', user] if user else []) + (['-aanmelden', '1'] if geheim else []), creationflags=0x08000000, stdin=subprocess.PIPE if geheim else subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if geheim:   # via stdin: niet zichtbaar in de opdrachtregel of de omgeving
                r['proc'].stdin.write(base64.b64encode(geheim.encode()) + b'\n')
                r['proc'].stdin.close()
        else:
            regels = [f'full address:s:127.0.0.1:{poort}', 'prompt for credentials:i:1', 'authentication level:i:0', 'enablecredsspsupport:i:1', f'redirectclipboard:i:{int(klem)}', 'redirectprinters:i:0', 'drivestoredirect:s:', 'audiomode:i:2',
                      f'screen mode id:i:{2 if vol else 1}', 'smart sizing:i:1', 'dynamic resolution:i:1', 'session bpp:i:16', 'connection type:i:2', 'disable wallpaper:i:1'] + ([f'username:s:{user}'] if user else [])
            fd, r['bestand'] = tempfile.mkstemp(prefix=f'{naam} ', suffix='.rdp')
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\r\n') as f:
                f.write('\n'.join(regels) + '\n')
            if os.name == 'nt':
                r['proc'] = subprocess.Popen([os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'mstsc.exe'), r['bestand']], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif subprocess.run(['/usr/bin/open', r['bestand']], capture_output=True, timeout=20).returncode:
                raise ApiFout('Er is geen RDP-app op deze Mac. Installeer "Windows App" uit de App Store en probeer het opnieuw.')
            elif geheim:
                _mac_klembord(geheim)
    except (OSError, subprocess.SubprocessError, ApiFout) as e:
        r['stop'] = True
        sok.close()
        raise e if isinstance(e, ApiFout) else ApiFout('Het RDP-venster kon niet gestart worden.') from None
    V._verslag(v, f'extern bureaublad (RDP) geopend{f" als {user}" if user else ""}' + (f" met het roterende IT Glue-wachtwoord '{x_['name']}'" if x_ else ''))
    geheim = ''
    threading.Thread(target=_luister, args=(v, r), daemon=True, name='rdp-luister').start()
    return {'started': True, 'copied': bool(x_) and sys.platform == 'darwin'}


@api('con.rdp.stand')
def con_rdp_stand(c: Ctx, b: dict) -> dict:
    s = H._sessie(c, b)
    s['gezien'] = time.time()
    r = (s.get('best') or {}).get('rdp')
    return {'open': bool(r and not r['stop']), 'verbonden': bool(r and r['verb'] > 0), 'in': r['in'] if r else 0, 'uit': r['uit'] if r else 0, 'fout': r['fout'] if r else '', 'mac': sys.platform == 'darwin'}


@api('con.rdp.tonen')
def con_rdp_tonen(c: Ctx, b: dict) -> dict:
    """{id}: het RDP-venster terughalen (geminimaliseerd, achter andere vensters of buiten beeld)."""
    s = H._sessie(c, b)
    r = (s.get('best') or {}).get('rdp')
    if not r or r['stop'] or r['proc'] is None:
        raise ApiFout('Er is geen extern bureaublad open.')
    from . import venster_win
    if not venster_win.proces_tonen(r['proc'].pid):
        raise ApiFout('Het RDP-venster is nog aan het openen. Probeer het zo nog eens.')
    return {}


@api('con.rdp.stop')
def con_rdp_stop(c: Ctx, b: dict) -> dict:
    s = H._sessie(c, b)
    r = (s.get('best') or {}).get('rdp')
    if r:
        r['stop'] = True
    return {}
