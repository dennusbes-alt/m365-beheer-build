"""Een apparaat in het netwerk van de klant beheren vanuit de netwerkscan (v2.174): webpagina, extern bureaublad en SSH, zonder VPN en zonder open poorten.

De pc van de medewerker zit niet in het netwerk van de klant. Daarom loopt alles versleuteld via de computer waar de console op open staat: een tunnel zoals bij
extern bureaublad (h_rdp._verbinding) met daarin meerdere verbindingen tegelijk (`Mux`, aan de andere kant JdMux in console/netwerk.cs).
- Webpagina: de app luistert op 127.0.0.1 als doorgeefluik (proxy) en opent Edge of Chrome in een eigen, tijdelijk venster dat daar doorheen gaat. Het adres blijft
  dus gewoon https://192.168.x.x. De app kijkt niet mee, bewaart niets en laat de waarschuwing over een eigen certificaat aan de browser.
- Alleen apparaten uit de laatste scan van deze console (v['netips']); alle andere adressen, ook internet, worden geweigerd.
- Dicht na sluiten van de console of 5 minuten zonder verbinding; een volgende klik opent hem opnieuw. Het tijdelijke browserprofiel gaat na afloop weg.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import h_console as H, h_rdp as R, h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api
from .h_netwerk import DIENST, _bekend, code

log = logging.getLogger('m365beheer')
RUIM = 1 << 20      # bytes onderweg per verbinding
STIL = 300          # seconden zonder verbinding: tunnel dicht


class Mux:
    """App-kant: meerdere verbindingen over een tunnel. Zelfde stukken als JdMux (soort, nummer, lengte, inhoud)."""

    def __init__(self, v: dict):
        self.v, self.k, self.nr, self.lk, self.cv = v, {}, 0, threading.Lock(), threading.Condition()
        self.r = {'stop': False, 'fout': '', 'verb': 0, 'in': 0, 'uit': 0, 'net': 1}
        self.sok, ander = socket.socketpair()
        self.laatst = time.time()
        threading.Thread(target=self._draai, args=(ander,), daemon=True, name='net-tunnel').start()
        threading.Thread(target=self._lees, daemon=True, name='net-lees').start()
        threading.Thread(target=self._wacht, daemon=True, name='net-wacht').start()

    @property
    def leeft(self) -> bool:
        return not self.r['stop'] and self.v['stand'] == 'open'

    def _draai(self, ander: socket.socket) -> None:
        try:
            R._verbinding(self.v, self.r, ander)
        finally:
            self.stop()

    def _wacht(self) -> None:
        while self.leeft:
            time.sleep(1)
            if self.k:
                self.laatst = time.time()
            elif time.time() - self.laatst > STIL:
                break
        self.stop()

    def stop(self) -> None:
        self.r['stop'] = True
        try:
            self.sok.close()
        except OSError:
            pass
        with self.cv:
            for k in self.k.values():
                k['dicht'] = True
            self.cv.notify_all()

    def _stuur(self, soort: int, nr: int, d: bytes = b'') -> None:
        try:
            with self.lk:
                self.sok.sendall(struct.pack('>BII', soort, nr, len(d)) + d)
        except OSError:
            self.stop()
            raise

    def _vol(self, n: int) -> bytes:
        b = bytearray()
        while len(b) < n:
            d = self.sok.recv(min(65536, n - len(b)))
            if not d:
                raise OSError('dicht')
            b += d
        return bytes(b)

    def _lees(self) -> None:
        try:
            while True:
                soort, nr, n = struct.unpack('>BII', self._vol(9))
                if n > RUIM:
                    raise OSError('te groot')
                d = self._vol(n)
                with self.cv:
                    k = self.k.get(nr)
                    if not k:
                        continue
                    if soort == 2:
                        k['in'].append(d)
                    elif soort == 3:
                        k['eind'], k['fout'] = True, d.decode('utf-8', 'replace')[:200]
                    elif soort == 4 and n == 4:
                        k['vrij'] += struct.unpack('>I', d)[0]
                    elif soort == 5:
                        k['open'] = True
                    self.cv.notify_all()
        except OSError:
            pass
        self.stop()

    def verbind(self, ip: str, poort: int) -> int:
        with self.cv:
            if len(self.k) >= 60:
                raise ApiFout('Er staan te veel verbindingen open.')
            self.nr += 1
            nr = self.nr
            k = self.k[nr] = {'open': False, 'eind': False, 'dicht': False, 'fout': '', 'vrij': RUIM, 'in': []}
        try:
            self._stuur(1, nr, f'{ip}:{poort}'.encode())
            tot = time.time() + 30
            with self.cv:
                while not k['open'] and not k['eind'] and not k['dicht'] and time.time() < tot:
                    self.cv.wait(0.5)
                if k['open']:
                    return nr
        except OSError:
            pass
        with self.cv:
            self.k.pop(nr, None)
        raise ApiFout(k['fout'] or self.r['fout'] or ('De verbinding met de computer van de klant is weg.' if not self.leeft else 'Het apparaat reageert niet.'))

    def pomp(self, nr: int, sok: socket.socket, eerst: bytes = b'', sluit: bool = False) -> None:
        """Alles heen en weer tot een van beide kanten stopt. sluit: gewone http-pagina, de browser hoort dat de verbinding na dit antwoord stopt."""
        k, kop = self.k[nr], b'' if sluit else None

        def heen() -> None:
            d = eerst
            try:
                while True:
                    if not d:
                        d = sok.recv(32768)
                        if not d:
                            break
                    with self.cv:
                        while k['vrij'] <= 0 and not k['dicht'] and not k['eind']:
                            self.cv.wait(1)
                        if k['dicht'] or k['eind']:
                            break
                        k['vrij'] -= len(d)
                    self._stuur(2, nr, d)
                    d = b''
            except OSError:
                pass
            with self.cv:
                k['dicht'] = True
                self.cv.notify_all()
        t = threading.Thread(target=heen, daemon=True, name='net-heen')
        t.start()
        try:
            while True:
                with self.cv:
                    while not k['in'] and not k['eind'] and not k['dicht']:
                        self.cv.wait(1)
                    if not k['in']:
                        break
                    l, k['in'] = k['in'], []
                for d in l:
                    n = len(d)
                    if kop is not None:
                        kop += d
                        d, kop = _sluitkop(kop)
                    if d:
                        sok.sendall(d)
                    self._stuur(4, nr, struct.pack('>I', n))
            if kop:
                sok.sendall(kop)
        except OSError:
            pass
        with self.cv:
            k['dicht'] = True
            self.cv.notify_all()
            self.k.pop(nr, None)
        try:
            self._stuur(3, nr)
        except OSError:
            pass
        for doe in (lambda: sok.shutdown(socket.SHUT_RDWR), sok.close):
            try:
                doe()
            except OSError:
                pass


def _sluitkop(b: bytes) -> tuple[bytes, bytes | None]:
    """(door te sturen, rest): zet 'Connection: close' in de kop van het antwoord; rest None = de kop is geweest."""
    i = b.find(b'\r\n\r\n')
    if not b.startswith(b'HTTP/'[:len(b)]) or i < 0 and len(b) > 65536:
        return b, None
    if i < 0:
        return b'', b
    if re.match(rb'HTTP/1\.\d 1(?!01)\d\d', b):   # tussenantwoord (100 Continue)
        d, rest = _sluitkop(b[i + 4:]) if b[i + 4:] else (b'', b'')
        return b[:i + 4] + d, rest
    return re.sub(rb'(?im)^(connection|keep-alive):[^\r\n]*\r\n', b'', b[:i + 2]) + b'Connection: close\r\n' + b[i + 2:], None


_lk = threading.Lock()


def _net(v: dict) -> dict:
    """Wat er voor deze console open staat; ruimt zichzelf op als de console sluit."""
    with _lk:
        n = v.get('net')
        if not n:
            n = v['net'] = {'mux': None, 'proxy': 0, 'luister': [], 'proc': [], 'map': '', 'web': set(), 'lk': threading.Lock()}
            threading.Thread(target=_opruimen, args=(v, n), daemon=True, name='net-op').start()
        return n


def _opruimen(v: dict, n: dict) -> None:
    while v['stand'] == 'open':
        time.sleep(1)
    for s in n['luister']:
        try:
            s.close()
        except OSError:
            pass
    if n['mux']:
        n['mux'].stop()
    for p in n['proc']:
        if p.poll() is None:
            p.terminate()
    if n['map']:
        for _ in range(10):   # de browser laat zijn bestanden soms pas na een paar tellen los
            time.sleep(1)
            shutil.rmtree(n['map'], ignore_errors=True)
            if not os.path.exists(n['map']):
                break


def _mux(v: dict) -> Mux:
    n = _net(v)
    with n['lk']:
        if not n['mux'] or not n['mux'].leeft:
            V._doe(v, {'a': 'netcode', 'cs': code()}, 60)
            n['mux'] = Mux(v)
        return n['mux']


def _luister(v: dict, doe) -> int:
    """Nieuwe poort op 127.0.0.1; doe(sok) draait per verbinding in een eigen thread."""
    n = _net(v)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == 'nt':
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    s.bind(('127.0.0.1', 0))
    s.listen(64)
    n['luister'].append(s)

    def een(sok: socket.socket) -> None:
        try:
            sok.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            doe(sok)
        except (OSError, ApiFout, ValueError, KeyError):
            pass
        finally:
            try:
                sok.close()
            except OSError:
                pass

    def lus() -> None:
        while v['stand'] == 'open':
            try:
                sok, _ = s.accept()
            except OSError:
                break
            threading.Thread(target=een, args=(sok,), daemon=True, name='net-verbinding').start()
    threading.Thread(target=lus, daemon=True, name='net-luister').start()
    return s.getsockname()[1]


# ---------------------------------------------------------------- webpagina
def _blad(sok: socket.socket, status: str, tekst: str) -> None:
    from html import escape
    b = (f'<!doctype html><meta charset="utf-8"><title>Justdata beheer</title><body style="font:16px Lato,Segoe UI,sans-serif;max-width:560px;margin:80px auto;color:#003f6b">'
         f'<h1 style="font-size:22px">Deze pagina is niet te openen</h1><p>{escape(tekst)}</p>').encode()
    sok.sendall(f'HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n'.encode() + b)
    try:   # eerst netjes afronden: anders ziet de browser de tekst niet
        sok.shutdown(socket.SHUT_WR)
        sok.settimeout(1)
        sok.recv(1024)
    except OSError:
        pass


def _kop(sok: socket.socket) -> tuple[bytes, bytes]:
    b = b''
    sok.settimeout(30)
    while b'\r\n\r\n' not in b:
        d = sok.recv(16384)
        if not d or len(b) > 131072:
            raise OSError('geen aanvraag')
        b += d
    sok.settimeout(None)
    i = b.index(b'\r\n\r\n') + 4
    return b[:i], b[i:]


def _proxy(v: dict, sok: socket.socket) -> None:
    kop, rest = _kop(sok)
    regel, _, velden = kop.partition(b'\r\n')
    m = re.fullmatch(rb'([A-Z]{3,10}) (?:http://)?(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?(/\S*)? HTTP/1\.[01]', regel)
    ip = m[2].decode() if m else ''
    if not m or ip not in (v.get('netips') or {}) or not 0 < int(m[3] or 80) < 65536:
        return _blad(sok, '403 Forbidden', 'Dit venster is alleen voor apparaten die in de netwerkscan zijn gevonden. Gebruik voor andere websites je gewone browser.')
    tunnel = m[1] == b'CONNECT'
    try:
        mux = _mux(v)
        nr = mux.verbind(ip, int(m[3] or (443 if tunnel else 80)))
    except ApiFout as e:
        return _blad(sok, '502 Bad Gateway', f'{ip}: {e}')
    if tunnel:
        sok.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
        return mux.pomp(nr, sok, rest)
    # gewone http-pagina: adres inkorten en een verbinding per aanvraag
    v2 = re.sub(rb'(?im)^(proxy-connection|connection|keep-alive|proxy-authorization):[^\r\n]*\r\n', b'', velden)
    regel = m[1] + b' ' + (m[4] or b'/') + b' HTTP/1.1\r\nConnection: close\r\n'
    return mux.pomp(nr, sok, regel + v2 + rest, True)


def browser() -> str:
    """Edge of Chrome op deze pc, of leeg."""
    if os.name == 'nt':
        for b in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            for p in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
                f = os.path.join(os.environ.get(b) or '-', p)
                if os.path.isfile(f):
                    return f
        return ''
    if sys.platform == 'darwin':
        return next((p for p in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge') if os.path.isfile(p)), '')
    return next((p for p in map(shutil.which, ('microsoft-edge', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser')) if p), '')


def _omgeving() -> dict:
    """Linux/PyInstaller: een programma buiten de app krijgt niet de bibliotheken van de app mee."""
    e = dict(os.environ)
    if getattr(sys, 'frozen', False) and sys.platform.startswith('linux'):
        e.pop('LD_LIBRARY_PATH', None)
        if e.get('LD_LIBRARY_PATH_ORIG'):
            e['LD_LIBRARY_PATH'] = e['LD_LIBRARY_PATH_ORIG']
    return e


def _tijdelijk() -> str:
    """Nieuw tijdelijk profiel. Bleef er een oud staan (app afgebroken terwijl een venster open was), dan gaat dat nu weg."""
    try:
        for f in Path(tempfile.gettempdir()).glob('jdnetweb*'):
            if f.is_dir() and time.time() - f.stat().st_mtime > 43200:
                shutil.rmtree(f, ignore_errors=True)
    except OSError:
        pass
    return tempfile.mkdtemp(prefix='jdnetweb')


def _poort(v: dict, b: dict, soort: tuple) -> tuple[str, int]:
    ip, p = _bekend(v, b), int(b.get('port') or 0)
    if DIENST.get(p, ('', ''))[1] not in soort:
        raise ApiFout('Deze dienst is niet vanuit de app te openen.')
    return ip, p


@api('con.netweb')
def con_netweb(c: Ctx, b: dict) -> dict:
    """{id, ip, port}: de webpagina van een apparaat openen in een eigen browservenster, via de computer van de klant."""
    _, v = V._v(c, b)
    ip, p = _poort(v, b, ('web', 'webs'))
    tls = DIENST[p][1] == 'webs'
    url = f"{'https' if tls else 'http'}://{ip}{'' if p in (80, 443) else f':{p}'}/"
    n, exe = _net(v), browser()
    _mux(v)   # eerst de weg open, dan pas een venster
    if exe:
        with n['lk']:
            if not n['proxy']:
                n['proxy'] = _luister(v, lambda s: _proxy(v, s))
                n['map'] = _tijdelijk()
        cmd = [exe, f"--user-data-dir={n['map']}", f"--proxy-server=http://127.0.0.1:{n['proxy']}", '--inprivate' if 'edge' in exe.lower() else '--incognito', '--no-first-run', '--no-default-browser-check', '--disable-sync', '--disable-background-networking', '--disable-component-update',
               '--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable,msEdgeSidebarV2', '--new-window', url]
        try:
            n['proc'].append(subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_omgeving()))
        except OSError:
            raise ApiFout('De browser kon niet gestart worden.') from None
    else:   # geen Edge of Chrome: gewone browser via een eigen poort; het adres is dan 127.0.0.1
        import webbrowser
        url = f"{'https' if tls else 'http'}://127.0.0.1:{_door(v, ip, p)}/"
        webbrowser.open(url)
    if (ip, p) not in n['web']:
        n['web'].add((ip, p))
        V._verslag(v, f"webpagina geopend van {v['netips'][ip]} ({ip}, poort {p})")
    return {'url': url, 'https': tls}


# ---------------------------------------------------------------- extern bureaublad en SSH naar een ander apparaat
def _door(v: dict, ip: str, p: int) -> int:
    def doe(sok: socket.socket) -> None:
        mux = _mux(v)
        mux.pomp(mux.verbind(ip, p), sok)
    return _luister(v, doe)


@api('con.netopen')
def con_netopen(c: Ctx, b: dict) -> dict:
    """{id, ip, port, user?}: extern bureaublad of SSH naar een apparaat, via de computer van de klant. Aanmelden doet de medewerker zelf in dat venster."""
    _, v = V._v(c, b)
    ip, p = _poort(v, b, ('rdp', 'ssh'))
    k, naam = DIENST[p][1], v['netips'][ip]
    user = str(b.get('user') or '').strip()
    if user and not re.fullmatch(r'[A-Za-z0-9_.@\\][A-Za-z0-9_.@\\\- ]{0,99}', user):
        raise ApiFout('Deze gebruikersnaam kan niet.')
    if k == 'ssh' and not user:
        raise ApiFout('Vul de gebruikersnaam voor SSH in, bijvoorbeeld admin.')
    n = _net(v)
    mux = _mux(v)
    nr = mux.verbind(ip, p)   # eerst proberen: dan is een fout hier te lezen en niet in een leeg venster
    with mux.cv:
        mux.k.pop(nr, None)
    mux._stuur(3, nr)
    poort = _door(v, ip, p)
    with n['lk']:
        if not n['map']:
            n['map'] = _tijdelijk()
    m, gestart = Path(n['map']), False
    try:
        if k == 'rdp':
            f = m / (re.sub(r'[^\w .\-]', '', naam)[:50].strip(' .') + f' {secrets.token_hex(2)}.rdp')
            f.write_text('\n'.join([f'full address:s:127.0.0.1:{poort}', 'prompt for credentials:i:1', 'authentication level:i:0', 'enablecredsspsupport:i:1', 'redirectclipboard:i:1', 'redirectprinters:i:0', 'drivestoredirect:s:', 'audiomode:i:2',
                                    'screen mode id:i:1', 'smart sizing:i:1', 'dynamic resolution:i:1', *([f'username:s:{user}'] if user else [])]) + '\n', encoding='utf-8', newline='\r\n')
            if os.name == 'nt':
                subprocess.Popen([os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'mstsc.exe'), str(f)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                gestart = True
            elif sys.platform == 'darwin':
                gestart = subprocess.run(['/usr/bin/open', str(f)], capture_output=True, timeout=20).returncode == 0
        else:
            ssh = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'OpenSSH', 'ssh.exe')
            if os.name == 'nt' and os.path.isfile(ssh):   # sleutel van het apparaat alleen voor deze sessie onthouden
                subprocess.Popen([ssh, '-p', str(poort), '-o', f'HostKeyAlias={ip}', '-o', f"UserKnownHostsFile=\"{(m / 'bekend').as_posix()}\"", '-o', 'StrictHostKeyChecking=accept-new', '-l', user, '127.0.0.1'], creationflags=0x00000010)
                gestart = True
    except (OSError, subprocess.SubprocessError) as e:
        log.info('Openen van %s lukte niet: %s', k, type(e).__name__)
    V._verslag(v, f"{'extern bureaublad' if k == 'rdp' else 'SSH'} geopend naar {naam} ({ip})" + (f' als {user}' if user else ''))
    return {'gestart': gestart, 'adres': f'127.0.0.1:{poort}', 'opdracht': f'ssh -p {poort} {user}@127.0.0.1' if k == 'ssh' else ''}


@api('con.netstand')
def con_netstand(c: Ctx, b: dict) -> dict:
    s = H._sessie(c, b)
    n = (s.get('best') or {}).get('net') or {}
    m = n.get('mux')
    return {'open': bool(m and m.leeft), 'verb': len(m.k) if m else 0, 'fout': m.r['fout'] if m else ''}
