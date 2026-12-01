"""Extern bureaublad (RDP) naar een server via de Justdata console (v2.82), zonder Agent Browser en zonder open poorten.

De app luistert alleen op 127.0.0.1 en stuurt het RDP-verkeer versleuteld (eigen sleutels van de verkenner, h_verkenner) via het doorgeefluik naar
de computer, die het aan zijn eigen RDP-poort geeft. Andere adressen zijn niet mogelijk. Windows: venster in Justdata-stijl (console/rdp.ps1,
eigen proces) of de gewone RDP-app; Mac: Windows App / Microsoft Remote Desktop. Inloggegevens typt de medewerker in dat venster: de app ziet ze
niet. Verloop staat in het verslag op het ticket.
"""
from __future__ import annotations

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
        V._stuur(v, {'t': 'tun', 'x': x, 'a': 'open'})
        tot = time.time() + 20
        with v['cv']:
            while not t['open'] and t['eind'] is None and v['stand'] == 'open' and time.time() < tot:
                v['cv'].wait(0.5)
        if not t['open']:
            r['fout'] = t['fout'] or 'De server neemt geen RDP-verbinding aan.'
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
    return V._doe(v, {'a': 'rdp'}, 40)


@api('con.rdp.start')
def con_rdp_start(c: Ctx, b: dict) -> dict:
    """{id, user?, klembord, vol, app: justdata | windows}"""
    s, v = V._v(c, b)
    V._wacht_open(v)
    r = v.get('rdp')
    if r and not r['stop']:
        raise ApiFout('Er staat al een extern bureaublad open op deze computer.')
    user = re.sub(r'[\r\n"\x00]', '', str(b.get('user') or '')).strip()[:200]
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
        if os.name == 'nt' and b.get('app') != 'windows':
            ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
            cmd = [ps, '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', str(_map() / 'rdp.ps1'), '-poort', str(poort), '-naam', naam, '-klembord', '1' if klem else '0', '-vol', '1' if vol else '0',
                   '-ikoon', str(_map() / 'icoon.ico' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'assets' / 'icoon.ico')]
            r['proc'] = subprocess.Popen(cmd + (['-gebruiker', user] if user else []), creationflags=0x08000000, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    except (OSError, subprocess.SubprocessError, ApiFout) as e:
        r['stop'] = True
        sok.close()
        raise e if isinstance(e, ApiFout) else ApiFout('Het RDP-venster kon niet gestart worden.') from None
    V._verslag(v, f'extern bureaublad (RDP) geopend{f" als {user}" if user else ""}')
    threading.Thread(target=_luister, args=(v, r), daemon=True, name='rdp-luister').start()
    return {'started': True}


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
