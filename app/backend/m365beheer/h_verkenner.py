"""Verkenner van de Justdata console (v2.82): mappen en bestanden op een computer bekijken en beheren, uploaden en downloaden.

Werkt via de bestaande console (h_console): de app start over het versleutelde console-kanaal `console/verkenner.ps1` naast de PowerShell van
de console; in Datto hoeft daarvoor niets te veranderen. De verkenner heeft een eigen sessie en eigen sleutels op het doorgeefluik. Bestanden
gaan in versleutelde stukken van 1 MB, vier tegelijk. Windows Verkenner (Finder) komt er nooit aan te pas: slepen en kiezen gebeurt in het
venster van de app, downloads schrijft de app zelf naar Downloads. Werkt daardoor hetzelfde op Windows en Mac (de computer zelf is Windows).
Alles wat wijzigt of het apparaat verlaat staat in het verslag op het ticket; nooit inhoud of bestandsnamen in het logboek.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import ntpath
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

import requests

from . import h_console as H
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
STUK = 1048576
WIJZIGT = {'mkdir', 'naam', 'weg', 'kopie', 'zet', 'zip', 'unzip'}
LEEST = {'start': 60, 'ls': 60, 'info': 80, 'zoek': 60, 'lees': 60, 'bestaat': 60, 'mkpad': 60}


def _script() -> str:
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'console' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent / 'console'
    return (basis / 'verkenner.ps1').read_text(encoding='utf-8-sig').replace('\r\n', '\n')


# ---------------------------------------------------------------- eigen kanaal
def _start(s: dict) -> dict:
    with s['bestlk']:
        v = s.get('best')
        if v and v['stand'] != 'klaar':
            return v
        if s['stand'] != 'open':
            raise ApiFout('De computer is nog niet verbonden.')
        tot = time.time() + 12   # net verbonden (eerste prompt is onderweg) of een korte opdracht: even wachten
        while s.get('psbezig') and s['stand'] == 'open' and time.time() < tot:
            s['gezien'] = time.time()
            time.sleep(0.1)
        if s.get('psbezig'):
            raise ApiFout('Er loopt nog een opdracht in PowerShell. Wacht tot die klaar is (of stop hem), dan kan de verkenner starten.')
        sid, td = secrets.token_hex(16), secrets.token_hex(32)
        v = {'sid': sid, 'token': secrets.token_hex(32), 'relay': s['relay'], 'http': requests.Session(), 'kan': H.Kanaal(sid), 'stand': 'wacht', 'fout': '', 'begin': time.time(),
             'gestuurd': 0.0, 'gebruikt': time.time(), 'wakker': time.time(), 'act': {}, 'x': {}, 'tun': {}, 'zend': threading.RLock(), 'cv': threading.Condition(), 'sem': threading.Semaphore(2), 's': s}
        v['http'].mount('https://', requests.adapters.HTTPAdapter(pool_connections=2, pool_maxsize=48))
        H._aanmelden(v, hashlib.sha256(td.encode()).hexdigest())
        code = ("$global:jdV = [PowerShell]::Create(); [void]$global:jdV.AddScript((@'\n" + _script().replace("\n'@", "\n'JD@") + "\n'@).Replace(\"'JD@\", \"'@\"))\n"
                + ''.join(f"[void]$global:jdV.AddArgument('{w}')\n" for w in (v['relay'], sid, td, v['kan'].boot.hex(), H._b64(v['kan'].pub)))
                + '[void]$global:jdV.BeginInvoke()')
        try:
            s['psbezig'] = True
            H._stuur(s, {'t': 'run', 's': 'ps', 'x': code})
        except ApiFout:
            s['psbezig'] = False
            raise
        s['best'] = v
        threading.Thread(target=_lus, args=(v,), daemon=True, name='verkenner').start()
        return v


def _stuur(v: dict, o: dict) -> None:
    with v['zend']:
        if v['stand'] != 'open':
            raise ApiFout(v['fout'] or 'De verkenner is niet (meer) verbonden.')
        n, m = v['kan'].dicht(o)
        for poging in range(6):
            try:
                r = H._post(v, 'send', q=n, m=m)
                if r.status_code == 200:
                    v['gestuurd'] = time.time()
                    return
                if r.status_code == 404:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.3 * (poging + 1))
    _einde(v, 'De verbinding met de computer is weg.')
    raise ApiFout('De verbinding met de computer is weg.')


def _einde(v: dict, reden: str) -> None:
    with v['cv']:
        if v['stand'] == 'klaar':
            return
        v['stand'], v['fout'] = 'klaar', reden
        for x in v['x'].values():
            if x['stand'] in ('wacht', 'bezig'):
                x.update(stand='fout', fout=reden)
        v['cv'].notify_all()
    try:
        H._post(v, 'end')
    except requests.RequestException:
        pass


def sluit(s: dict) -> None:
    v = s.get('best')
    if v and v['stand'] != 'klaar':
        if v.get('rdp'):
            v['rdp']['stop'] = True
        try:
            if v['stand'] == 'open':
                for x in list(v['x'].values()):   # halve bestanden op de computer opruimen
                    if x['stand'] in ('wacht', 'bezig'):
                        _stuur(v, {'t': 'xstop', 'x': x['id']})
                _stuur(v, {'t': 'bye'})
        except ApiFout:
            pass
        time.sleep(0.3)
        _einde(v, 'De console is gesloten.')


def _lus(v: dict) -> None:
    n, fout = 0, 0
    while v['stand'] != 'klaar':
        nu = time.time()
        if v['s']['stand'] != 'open':
            return _einde(v, 'De console is gesloten.')
        if v['stand'] == 'wacht' and nu - v['begin'] > 45:
            return _einde(v, 'De verkenner is op de computer niet gestart. Een virusscanner of beleid op de computer kan het tegenhouden.')
        if v['stand'] == 'open' and nu - v['gestuurd'] > 20:
            try:
                _stuur(v, {'t': 'ping'})
            except ApiFout:
                return None
        # de console zelf stopt na 15 minuten zonder opdracht: in gebruik houden zolang de verkenner gebruikt wordt
        if nu - v['wakker'] > 300 and (nu - v['gebruikt'] < 900 or any(x['stand'] == 'bezig' for x in v['x'].values())) and not v['s'].get('psbezig'):
            v['wakker'] = nu
            try:
                v['s']['psbezig'] = True
                H._stuur(v['s'], {'t': 'run', 's': 'ps', 'x': '$null'})
            except ApiFout:
                return _einde(v, 'De console is gesloten.')
        try:
            r = H._post(v, 'recv', n=n, w=1 if v['stand'] == 'wacht' else 8)
            if r.status_code == 404:
                return _einde(v, 'De computer heeft de verkenner gesloten.')
            if r.status_code != 200:
                raise requests.RequestException()
            fout = 0
            for m in (r.json() or {}).get('m') or []:
                q = int(m['q'])
                if q < n:
                    continue
                if q > n:
                    break
                n += 1
                if q == 0:
                    v['kan'].handdruk(str(m['m']))
                    with v['cv']:
                        v['stand'] = 'open'
                        v['cv'].notify_all()
                    continue
                for o in v['kan'].open(q, str(m['m'])):
                    _bericht(v, o)
        except (requests.RequestException, OSError):
            fout += 1
            if fout > 12:
                return _einde(v, 'Het doorgeefluik is niet bereikbaar.')
            time.sleep(min(5, 0.5 * fout))
        except Exception as e:  # noqa: BLE001 - klopt er iets niet: meteen stoppen
            return _einde(v, str(e) if isinstance(e, ApiFout) else 'Een bericht klopte niet (beveiliging); de verkenner is gestopt.')
        if v['stand'] == 'wacht':
            time.sleep(0.15)
    return None


def _bericht(v: dict, o: dict) -> None:
    with v['cv']:
        if o.get('t') == 'r':
            a = v['act'].get(str(o.get('id')))
            if a is not None:
                n, i = min(int(o['n']), 2000), int(o['i'])
                a['deel'][i] = str(o['x'])
                if len(a['deel']) >= n:
                    t = ''.join(a['deel'][j] for j in range(n))
                    if o.get('z'):
                        import io
                        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(t, validate=True))) as z:
                            b = z.read(80_000_001)
                        if len(b) > 80_000_000:
                            raise ApiFout('Het antwoord van de computer is te groot.')
                        t = b.decode('utf-8')
                    a['uit'] = json.loads(t)
        elif o.get('t') == 'tun':
            from .h_rdp import bericht
            bericht(v, o)
        elif o.get('t') == 'x':
            x = v['x'].get(str(o.get('id')))
            if x and x['stand'] in ('wacht', 'bezig'):
                if o.get('fout'):
                    x.update(stand='fout', fout=str(o['fout'])[:300])
                elif x['soort'] == 'neer':
                    if 'groot' in o:
                        g = int(o['groot'])
                        x.update(groot=g, n=-(-g // STUK))
                else:
                    if 'n' in o:
                        x.update(open=True, pad=str(o.get('p') or x['pad']))
                    if 'af' in o:
                        x['af'] = min(x['groot'], int(o['af']) * STUK)
                    if o.get('klaar'):
                        x.update(stand='klaar', af=x['groot'], pad=str(o.get('p') or x['pad']), eind=time.time())
                        _verslag(v, f"geüpload: {x['pad']} ({x['groot']} bytes)")
        v['cv'].notify_all()


def _verslag(v: dict, tekst: str) -> None:
    v['s']['opdrachten'].append((time.time(), 'best', tekst[:1500]))


def _wacht_open(v: dict, sec: float = 50) -> None:
    tot = time.time() + sec
    with v['cv']:
        while v['stand'] == 'wacht' and time.time() < tot:
            v['s']['gezien'] = time.time()
            v['cv'].wait(0.5)
    if v['stand'] != 'open':
        raise ApiFout(v['fout'] or 'De verkenner is nog niet gestart.')


def _doe(v: dict, o: dict, sec: float) -> dict:
    _wacht_open(v)
    v['gebruikt'] = time.time()
    i = secrets.token_hex(6)
    a = v['act'][i] = {'deel': {}, 'uit': None, 'a': o.get('a')}
    try:
        _stuur(v, {'t': 'act', 'id': i, 'o': json.dumps(o, ensure_ascii=False)})
        tot = time.time() + sec
        with v['cv']:
            while a['uit'] is None and v['stand'] == 'open' and time.time() < tot and not a.get('stop'):
                v['gebruikt'] = time.time()
                v['cv'].wait(1)
        if a['uit'] is None:
            if v['stand'] == 'open':
                _stuur(v, {'t': 'stop', 'id': i})
            raise ApiFout(v['fout'] or ('Gestopt.' if a.get('stop') else 'De computer antwoordde niet op tijd.'))
    finally:
        v['act'].pop(i, None)
    r = a['uit']
    if not isinstance(r, dict) or not r.get('ok'):
        raise ApiFout(str((r or {}).get('fout') or 'Dat is niet gelukt.')[:400])
    return r


def _v(c: Ctx, b: dict) -> tuple[dict, dict]:
    s = H._sessie(c, b)
    return s, _start(s)


# ---------------------------------------------------------------- acties
def _regels(t: str, map_: bool = False) -> list:
    uit = []
    for r in (t or '').split('\n'):
        d = r.split('\t')
        if len(d) >= 5:
            x = {'n': d[0], 'm': d[1] == '1', 'g': int(d[2]), 't': int(d[3]), 'a': int(d[4])}
            if map_ and len(d) > 5:
                x['p'] = d[5]
            uit.append(x)
    return uit


@api('con.best')
def con_best(c: Ctx, b: dict) -> dict:
    """{id, a, ...}: bladeren en bestandsacties (zie verkenner.ps1)."""
    a = str(b.get('a') or '')
    if a not in WIJZIGT and a not in LEEST:
        raise ApiFout('Onbekende actie.')
    s, v = _v(c, b)
    l = [str(x) for x in b.get('l') or []][:5000]
    o = {'a': a, 'p': str(b.get('p') or ''), 'naam': str(b.get('naam') or ''), 'q': str(b.get('q') or '')[:200], 'l': l}
    r = _doe(v, o, LEEST.get(a, 7000))
    if a in WIJZIGT:
        namen = ', '.join(ntpath.basename(x.rstrip('\\')) for x in l[:15]) + (f' en {len(l) - 15} andere' if len(l) > 15 else '')
        van = ntpath.dirname(l[0].rstrip('\\')) if l else ''
        tekst = {'mkdir': f"nieuwe map: {r.get('p')}", 'naam': f"hernoemd: {o['p']} -> {o['naam']}", 'weg': f"verwijderd uit {van}: {namen}", 'kopie': f"gekopieerd van {van} naar {o['p']}: {namen}",
                 'zet': f"verplaatst van {van} naar {o['p']}: {namen}", 'zip': f"ingepakt: {r.get('p')} ({namen})", 'unzip': f"uitgepakt: {o['p']} -> {r.get('p')}"}[a]
        _verslag(v, tekst + (f" ({len(r['f'])} niet gelukt)" if r.get('f') else ''))
    elif a == 'lees':
        _verslag(v, f"bekeken: {o['p']}")
    if a in ('ls', 'zoek'):
        r['l'] = _regels(r.get('l') or '', a == 'zoek')
    return r


@api('con.best.stopactie')
def con_best_stop(c: Ctx, b: dict) -> dict:
    """Lopende lange acties (kopiëren, inpakken, zoeken, verwijderen) stoppen."""
    s = H._sessie(c, b)
    v = s.get('best')
    if v:
        with v['cv']:
            for a in v['act'].values():
                a['stop'] = True
            v['cv'].notify_all()
    return {}


# ---------------------------------------------------------------- overdracht
def _uit(x: dict) -> dict:
    nu = x.get('eind') or time.time()
    d = {k: x.get(k) for k in ('id', 'soort', 'naam', 'pad', 'groot', 'af', 'stand', 'fout')}
    d['snel'] = int(x['af'] / max(0.5, nu - x['begin'])) if x.get('begin') and x['af'] else 0
    d['lokaal'] = bool(x.get('lokaal')) and x['stand'] == 'klaar'
    return d


@api('con.best.stand')
def con_best_stand(c: Ctx, b: dict) -> dict:
    s = H._sessie(c, b)
    v = s.get('best')
    if not v:
        return {'x': [], 'state': ''}
    s['gezien'] = time.time()
    with v['cv']:
        return {'x': [_uit(x) for x in v['x'].values()], 'state': v['stand'], 'error': v['fout']}


def _nieuw(v: dict, soort: str, naam: str, pad: str, groot: int) -> dict:
    x = {'id': secrets.token_hex(8), 'soort': soort, 'naam': naam, 'pad': pad, 'groot': groot, 'n': None, 'af': 0, 'stand': 'wacht', 'fout': '', 'begin': 0.0, 'lk': threading.Lock()}
    with v['cv']:
        oud = [k for k, y in v['x'].items() if y['stand'] not in ('wacht', 'bezig')]
        for k in oud[:max(0, len(v['x']) - 300)]:
            v['x'].pop(k)
        v['x'][x['id']] = x
    return x


def _kop(v: dict, a: str, x: str, i: int) -> dict:
    return {'X-Console': f"{a}.{v['sid']}.{v['token']}.a.{x}.{i}", 'Content-Type': 'application/octet-stream'}


def _wis(v: dict, x: dict) -> None:
    try:
        v['http'].post(v['relay'], headers=_kop(v, 'wis', x['id'], 0), data=b'', timeout=20)
    except requests.RequestException:
        pass


def _mac_kop(x: str, i: int) -> bytes:
    return x.encode() + i.to_bytes(8, 'big')


def _dicht(v: dict, x: str, i: int, d: bytes) -> bytes:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    p, iv = padding.PKCS7(128).padder(), os.urandom(16)
    e = Cipher(algorithms.AES(v['kan'].k['app-fenc']), modes.CBC(iv)).encryptor()
    ct = iv + e.update(p.update(d) + p.finalize()) + e.finalize()
    return ct + H._mac(v['kan'].k['app-fmac'], _mac_kop(x, i) + ct)


def _openen(v: dict, x: str, i: int, d: bytes) -> bytes:
    import hmac
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if len(d) < 64 or not hmac.compare_digest(d[-32:], H._mac(v['kan'].k['dev-fmac'], _mac_kop(x, i) + d[:-32])):
        raise ApiFout('Een stuk van het bestand klopte niet (beveiliging).')
    e, u = Cipher(algorithms.AES(v['kan'].k['dev-fenc']), modes.CBC(d[:16])).decryptor(), padding.PKCS7(128).unpadder()
    return u.update(e.update(d[16:-32]) + e.finalize()) + u.finalize()


@api('con.best.op')
def con_best_op(c: Ctx, b: dict) -> dict:
    """{id, dir, rel, groot, tijd, mode: '' | over | beide}: upload beginnen. Daarna elk stuk van 1 MB via con.best.stuk."""
    s, v = _v(c, b)
    rel = [d for d in re.split(r'[\\/]+', unicodedata.normalize('NFC', str(b.get('rel') or ''))) if d]   # Mac geeft losse accenten: altijd samengevoegd
    if not rel or any(d in ('.', '..') or re.search(r'[:*?"<>|\x00-\x1f]', d) or d != d.rstrip(' .') for d in rel):
        raise ApiFout('De naam bevat tekens die Windows niet toestaat (\\ / : * ? " < > |), of eindigt op een punt of spatie.')
    if any(re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', d) for d in rel):
        raise ApiFout('Deze naam is gereserveerd door Windows.')
    groot = int(b.get('groot') or 0)
    _wacht_open(v)
    x = _nieuw(v, 'op', rel[-1], ntpath.join(str(b.get('dir') or ''), *rel), groot)
    x.update(n=-(-groot // STUK), begin=time.time(), stand='bezig')
    _stuur(v, {'t': 'xfer', 'a': 'op', 'x': x['id'], 'p': x['pad'], 'groot': groot, 'mode': str(b.get('mode') or ''), 'tijd': str(int(b.get('tijd') or 0))})
    tot = time.time() + 40
    with v['cv']:
        while not x.get('open') and x['stand'] == 'bezig' and time.time() < tot:
            v['cv'].wait(1)
    if x['stand'] not in ('bezig', 'klaar') or not (x.get('open') or x['stand'] == 'klaar'):
        if x['stand'] == 'bezig':
            x.update(stand='fout', fout='De computer antwoordde niet op tijd.')
        raise ApiFout(x['fout'] or 'Uploaden is niet gestart.')
    return {'x': x['id'], 'n': x['n']}


@api('con.best.stuk')
def con_best_stuk(c: Ctx, b: dict) -> dict:
    """{id, x, i, d: base64}"""
    s = H._sessie(c, b)
    v = s.get('best') or {}
    x = (v.get('x') or {}).get(str(b.get('x')))
    if not x or x['soort'] != 'op':
        raise ApiFout('Deze upload is niet meer bekend.')
    i, d = int(b.get('i')), base64.b64decode(str(b.get('d') or ''))
    if not 0 <= i < x['n'] or len(d) != min(STUK, x['groot'] - i * STUK):
        raise ApiFout('Het bestand is tijdens het uploaden veranderd.')
    v['gebruikt'] = s['gezien'] = time.time()
    data, mis, tot = _dicht(v, x['id'], i, d), 0, time.time() + 600
    while True:
        if x['stand'] != 'bezig':
            raise ApiFout(x['fout'] or 'De upload is gestopt.')
        try:
            r = v['http'].post(v['relay'], headers=_kop(v, 'put', x['id'], i), data=data, timeout=90)
            if r.status_code == 200:
                return {}
            if r.status_code == 404:
                _einde(v, 'De verbinding met de computer is weg.')
                continue
            if r.status_code == 429 and time.time() < tot:
                s['gezien'] = time.time()
                time.sleep(0.12)
                continue
        except requests.RequestException:
            pass
        mis += 1
        if mis > 10:
            x.update(stand='fout', fout='De verbinding is te slecht; de upload is gestopt.')
        time.sleep(min(3, 0.3 * mis))


def lokale_naam(n: str) -> str:
    """Veilige bestandsnaam op deze computer (de naam komt van een ander apparaat)."""
    n = unicodedata.normalize('NFC', n).replace('\x00', '')
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f‪-‮⁦-⁩]', '_', n).strip().rstrip('. ') or 'bestand'
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', n):
        n = '_' + n
    st, ext = os.path.splitext(n.lstrip('.') or 'bestand')
    return st[:150] + ext[:20]


def _vrij(map_: Path, naam: str) -> Path:
    st, ext = os.path.splitext(naam)
    for i in range(1, 10000):
        p = map_ / (naam if i == 1 else f'{st} ({i}){ext}')
        if not p.exists():
            return p
    raise ApiFout('Geen vrije naam gevonden in Downloads.')


def _merk(p: Path) -> None:
    """Komt van een ander apparaat: zelfde waarschuwing als een download uit de browser (Windows en Mac)."""
    try:
        if os.name == 'nt':
            with open(str(p) + ':Zone.Identifier', 'w', encoding='ascii') as f:
                f.write('[ZoneTransfer]\r\nZoneId=3\r\n')
        elif sys.platform == 'darwin':
            subprocess.run(['/usr/bin/xattr', '-w', 'com.apple.quarantine', f'0081;{int(time.time()):x};Justdata beheer;', str(p)], timeout=10, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


@api('con.best.neer')
def con_best_neer(c: Ctx, b: dict) -> dict:
    """{id, l: paden, zip: bool, naam}: downloaden naar Downloads. Mappen of 'als zip' worden eerst op de computer ingepakt."""
    s, v = _v(c, b)
    l = [str(x) for x in b.get('l') or []][:2000]
    if not l:
        raise ApiFout('Kies eerst wat je wilt downloaden.')
    _wacht_open(v)
    ids = []
    if b.get('zip'):
        x = _nieuw(v, 'neer', lokale_naam(str(b.get('naam') or ntpath.basename(l[0].rstrip('\\')) or 'bestanden') + '.zip'), ', '.join(l[:3]), 0)
        x['inpak'] = l
        ids.append(x['id'])
    else:
        for p in l:
            x = _nieuw(v, 'neer', lokale_naam(ntpath.basename(p)), p, 0)
            ids.append(x['id'])
    for i in ids:
        threading.Thread(target=_neer, args=(v, v['x'][i]), daemon=True, name='verkenner-neer').start()
    return {'x': ids}


def _neer(v: dict, x: dict) -> None:
    deel = None
    f = None
    try:
        with v['sem']:
            if x['stand'] != 'wacht':
                return
            x['stand'] = 'bezig'
            pad, temp = x['pad'], False
            if x.get('inpak'):
                x['fase'] = 'inpakken'
                r = _doe(v, {'a': 'ziptemp', 'l': x['inpak']}, 7000)
                pad, temp = r['p'], True
                if r.get('overN'):
                    x['fout'] = f"{r['overN']} bestand(en) overgeslagen (in gebruik of geen toegang)"
            x['begin'] = time.time()
            _stuur(v, {'t': 'xfer', 'a': 'neer', 'x': x['id'], 'p': pad, 'temp': temp})
            tot = time.time() + 40
            with v['cv']:
                while x['n'] is None and x['stand'] == 'bezig' and time.time() < tot:
                    v['cv'].wait(1)
            if x['stand'] != 'bezig':
                return
            if x['n'] is None:
                raise ApiFout('De computer antwoordde niet op tijd.')
            map_ = Path.home() / 'Downloads'
            map_.mkdir(parents=True, exist_ok=True)
            import shutil
            if shutil.disk_usage(map_).free < x['groot'] + 200_000_000:
                raise ApiFout('Er is te weinig ruimte op deze computer.')
            deel = map_ / f".{x['id']}.jddeel"
            f = open(deel, 'xb')
            st = {'v': 0, 'weg': []}

            def werker() -> None:
                while x['stand'] == 'bezig':
                    with x['lk']:
                        i = st['v']
                        if i >= x['n']:
                            return
                        st['v'] += 1
                    mis, sinds = 0, time.time()
                    while x['stand'] == 'bezig':
                        with x['lk']:
                            weg, st['weg'] = st['weg'][:60], st['weg'][60:]
                        try:
                            r = v['http'].post(v['relay'], headers={**_kop(v, 'get', x['id'], i), **({'X-Weg': ','.join(map(str, weg))} if weg else {})}, data=b'', timeout=90)
                            if r.status_code == 200 and r.content:
                                d = _openen(v, x['id'], i, r.content)
                                if len(d) != min(STUK, x['groot'] - i * STUK):
                                    raise ApiFout('Een stuk van het bestand had de verkeerde grootte.')
                                with x['lk']:
                                    f.seek(i * STUK)
                                    f.write(d)
                                    x['af'] += len(d)
                                    st['weg'].append(i)
                                v['gebruikt'] = time.time()
                                break
                            if r.status_code == 404:
                                _einde(v, 'De verbinding met de computer is weg.')
                                return
                            if r.status_code != 204:
                                mis += 1
                            if time.time() - sinds > 300:
                                raise ApiFout('Er kwam 5 minuten niets binnen; de download is gestopt.')
                        except requests.RequestException:
                            with x['lk']:
                                st['weg'] = weg + st['weg']
                            mis += 1
                        except (ApiFout, OSError, ValueError) as e:
                            x.update(stand='fout', fout=str(e)[:200])
                            return
                        if mis:
                            if mis > 15:
                                x.update(stand='fout', fout='De verbinding is te slecht; de download is gestopt.')
                                return
                            time.sleep(min(3, 0.3 * mis))
            t = [threading.Thread(target=werker, daemon=True) for _ in range(min(4, x['n'] or 0))]
            for w in t:
                w.start()
            for w in t:
                w.join()
            f.close()
            f = None
            if x['stand'] == 'bezig':
                if x['af'] != x['groot'] or deel.stat().st_size != x['groot']:
                    raise ApiFout('Het bestand is niet compleet binnengekomen.')
                doel = _vrij(map_, x['naam'])
                os.replace(deel, doel)
                _merk(doel)
                x.update(stand='klaar', lokaal=str(doel), naam=doel.name, eind=time.time())
                _verslag(v, f"gedownload: {', '.join(x['inpak'][:10]) if x.get('inpak') else x['pad']} ({x['groot']} bytes)")
    except (ApiFout, OSError) as e:
        if x['stand'] in ('wacht', 'bezig'):
            x.update(stand='fout', fout=str(e)[:200])
    finally:
        if f:
            f.close()
        if x['stand'] != 'klaar':
            if deel:
                try:
                    deel.unlink()
                except OSError:
                    pass
            if v['stand'] == 'open' and x['begin']:
                try:
                    _stuur(v, {'t': 'xstop', 'x': x['id']})
                except ApiFout:
                    pass
        if v['stand'] == 'open':
            _wis(v, x)


@api('con.best.stop')
def con_best_xstop(c: Ctx, b: dict) -> dict:
    """{id, x}: overdracht stoppen."""
    s = H._sessie(c, b)
    v = s.get('best') or {}
    x = (v.get('x') or {}).get(str(b.get('x')))
    if x and x['stand'] in ('wacht', 'bezig'):
        x.update(stand='gestopt', eind=time.time())
        with v['cv']:
            for a in v['act'].values():
                if a['a'] == 'ziptemp' and x.get('inpak'):
                    a['stop'] = True
            v['cv'].notify_all()
        if x['soort'] == 'op':
            _stuur(v, {'t': 'xstop', 'x': x['id']})
            _wis(v, x)
    return {}


@api('con.best.tonen')
def con_best_tonen(c: Ctx, b: dict) -> dict:
    """{id, x}: het gedownloade bestand aanwijzen in Verkenner of Finder (alleen als je daarop klikt; los proces, de app wacht er nooit op)."""
    s = H._sessie(c, b)
    x = ((s.get('best') or {}).get('x') or {}).get(str(b.get('x')))
    p = x and x.get('lokaal')
    if not p or not os.path.exists(p):
        raise ApiFout('Het bestand staat niet meer in Downloads.')
    if sys.platform == 'darwin':
        subprocess.Popen(['/usr/bin/open', '-R', p], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os.name == 'nt':
        subprocess.Popen(f'explorer.exe /select,"{p}"', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return {}
