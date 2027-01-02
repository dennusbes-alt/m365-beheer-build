"""Justdata console (v2.81): een interactieve PowerShell en CMD (als SYSTEM) op een computer, in een venster van de app. Zonder Agent Browser.

Werking: `con.start` maakt per sessie een eigen sleutelpaar, meldt de sessie (ondertekend) aan bij het doorgeefluik (server/console/relay.php)
en start de Datto-job met het component 'Justdata console' (server/datto/Justdata-console.ps1). De computer maakt zelf verbinding naar buiten.
Alles daartussen is versleuteld en gewaarmerkt (ECDH P-256, AES-256-CBC + HMAC-SHA256, oplopende nummers): het doorgeefluik en Datto kunnen niets
lezen of opdracht geven. De computer bewijst zich met een eenmalige code die alleen via de Datto-job meegaat. De geheime sleutel blijft in het
geheugen van de app. Rechten: iedereen van Justdata behalve de administratie (mag(), v2.126.5). Altijd op een ticket
(directie mag zonder). Verslag (wie, apparaat, tijd, opdrachten; herkende wachtwoorden weg) als interne notitie op het ticket. Opdrachten en
uitvoer komen nooit in het logboek of op schijf.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime

import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
RELAY = 'https://m365admin.justsecure.nl/console/relay.php'
NAAM = re.compile(r'^\s*justdata\s*console\s*$', re.I)
WACHT_START = 600      # zo lang mag Datto over het starten van de job doen
JOB_EERST, JOB_TUSSEN = 30, 30   # tijdens het wachten kijken of de Datto-job al klaar of mislukt is (sec na de start, sec ertussen)
SERVER = 'het doorgeefluik (de server van Justdata waar de console over loopt)'
_S: dict[str, dict] = {}
_lk = threading.RLock()
_COMP: dict = {}

# wat op een wachtwoord of sleutel lijkt komt niet in het verslag (niet waterdicht: zie de tekst in het venster)
_GEHEIM = [(re.compile(r'(?i)((?:-|/|--)?(?:password|passwd|pwd|pass|wachtwoord|secret|token|api[-_]?key|apikey|clientsecret|credential)\s*[:=\s]\s*)(".*?"|\'.*?\'|\S+)'), r'\1***'),
           (re.compile(r'(?i)(ConvertTo-SecureString\s+(?:-String\s+)?)(".*?"|\'.*?\'|\S+)'), r'\1***'),
           (re.compile(r'(?i)(net\s+user\s+\S+\s+)(?!/)(".*?"|\S+)'), r'\1***'),
           (re.compile(r'(?i)((?:/p|/rp|-p):)(\S+)'), r'\1***'),
           (re.compile(r'(?i)((?:net\s+use\s+.*?\s)/user:\S+\s+)(\S+)'), r'\1***'),
           (re.compile(r'(?i)(bearer\s+)(\S+)'), r'\1***')]


def zonder_geheimen(t: str) -> str:
    for p, r in _GEHEIM:
        t = p.sub(r, t)
    return t


# ---------------------------------------------------------------- versleuteling (zelfde als in het component)
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _mac(k: bytes, d: bytes) -> bytes:
    return hmac.new(k, d, hashlib.sha256).digest()


def _pub(k) -> bytes:
    n = k.public_key().public_numbers()
    return n.x.to_bytes(32, 'big') + n.y.to_bytes(32, 'big')


class Kanaal:
    """Sleutels van een sessie, vanaf de kant van de app."""

    def __init__(self, sid: str):
        self.sid, self.boot = sid, secrets.token_bytes(32)
        self._priv = ec.generate_private_key(ec.SECP256R1())
        self.pub = _pub(self._priv)
        self.k: dict = {}
        self.uit = self.inn = 1

    def handdruk(self, m: str) -> None:
        o = json.loads(base64.b64decode(m, validate=True))
        pub, mac = base64.b64decode(o['pub'], validate=True), base64.b64decode(o['mac'], validate=True)
        bind = self.sid.encode() + pub + self.pub
        if len(pub) != 64 or not hmac.compare_digest(mac, _mac(self.boot, bind)):
            raise ApiFout('De computer kon zich niet bewijzen; de sessie is gestopt.')
        ander = ec.EllipticCurvePublicNumbers(int.from_bytes(pub[:32], 'big'), int.from_bytes(pub[32:], 'big'), ec.SECP256R1()).public_key()
        g = hashlib.sha256(self._priv.exchange(ec.ECDH(), ander)).digest()
        self.k = {n: _mac(g, n.encode() + bind) for n in ('app-enc', 'app-mac', 'dev-enc', 'dev-mac', 'app-fenc', 'app-fmac', 'dev-fenc', 'dev-fmac')}
        self._priv = None   # niet meer nodig

    def dicht(self, o: dict) -> tuple[int, str]:
        p = padding.PKCS7(128).padder()
        iv = os.urandom(16)
        e = Cipher(algorithms.AES(self.k['app-enc']), modes.CBC(iv)).encryptor()
        ct = e.update(p.update(json.dumps(o, ensure_ascii=False).encode()) + p.finalize()) + e.finalize()
        n = self.uit
        self.uit += 1
        return n, _b64(iv + ct + _mac(self.k['app-mac'], n.to_bytes(8, 'big') + iv + ct))

    def open(self, n: int, m: str) -> list[dict]:
        d = base64.b64decode(m, validate=True)
        iv, ct, mac = d[:16], d[16:-32], d[-32:]
        if n != self.inn or not hmac.compare_digest(mac, _mac(self.k['dev-mac'], n.to_bytes(8, 'big') + iv + ct)):
            raise ApiFout('Een bericht klopte niet (beveiliging); de sessie is gestopt.')
        self.inn += 1
        x = Cipher(algorithms.AES(self.k['dev-enc']), modes.CBC(iv)).decryptor()
        u = padding.PKCS7(128).unpadder()
        r = json.loads((u.update(x.update(ct) + x.finalize()) + u.finalize()).decode('utf-8'))
        return r if isinstance(r, list) else [r]


# ---------------------------------------------------------------- doorgeefluik
def _post(s: dict, a: str, **x):
    return s['http'].post(s['relay'], json={'a': a, 's': s['sid'], 't': s['token'], 'r': 'a', **x}, timeout=20)


def _aanmelden(s: dict, hd: str) -> None:
    from .h_todo import _geheim, _teken
    g = _geheim(maken=True) if 'maken' in _geheim.__code__.co_varnames else _geheim()
    if not g:
        raise ApiFout('Het geheim van de serverpagina is nog niet ingesteld (maak eerst één to-do aan).')
    data = json.dumps({'a': 'create', 's': s['sid'], 'ha': hashlib.sha256(s['token'].encode()).hexdigest(), 'hd': hd, 'ts': int(time.time())}, separators=(',', ':'))
    try:
        r = s['http'].post(s['relay'], data=data.encode(), headers={'Content-Type': 'application/json', 'X-Handtekening': _teken(g, data)}, timeout=20)
    except requests.RequestException as e:
        raise ApiFout(f'{SERVER[:1].upper()}{SERVER[1:]} is niet bereikbaar ({type(e).__name__}). Er is niets op de computer gestart. '
                      'Werkt internet hier wel? Dan ligt het aan die server, niet aan de computer van de klant.') from None
    if r.status_code == 429:
        raise ApiFout('Er zijn nu te veel consoles open. Sluit er eerst een.')
    if r.status_code != 200:
        raise ApiFout(f'{SERVER[:1].upper()}{SERVER[1:]} ' + ('geeft de pagina voor de console niet (HTTP 404)' if r.status_code == 404 else f'weigert de sessie (HTTP {r.status_code})')
                      + '. Er is niets op de computer gestart; het ligt niet aan de computer van de klant.')


def component(vers: bool = False) -> dict | None:
    from .h_omgevingen import _componentenlijst
    if _COMP.get('c') and not vers and time.time() - _COMP['t'] < 600:
        return _COMP['c']
    c = next((x for x in _componentenlijst(vers) if NAAM.match(x['name'])), None)
    _COMP.update(t=time.time(), c=c)
    return c


# ---------------------------------------------------------------- rechten
def mag(c: Ctx) -> bool:
    """v2.126.5 (keuze Justdata): iedereen met een Justdata-login gebruikt de console (PowerShell, CMD, bestanden, RDP, services, register,
    logboeken), behalve de administratie. Hangt niet meer af van een gedeelde instelling (die gaf collega's na de update nog geen toegang)."""
    from .rechten import is_administratie, is_justdata
    if is_directie(c.staat):
        return True
    return is_justdata(c.staat) and not is_administratie(c.staat)


def _eis(c: Ctx) -> None:
    if not mag(c):
        raise ApiFout('De console is er voor de servicedesk en de directie (niet voor de administratie).')


def _sessie(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis(c)
    s = _S.get(str(b.get('id')))
    if not s:
        raise ApiFout('Deze console is niet meer open.')
    return s


# ---------------------------------------------------------------- een sessie
def _erbij(s: dict, soort: str, shell: str = '', x: str = '', **extra) -> None:
    with s['cv']:
        s['nr'] += 1
        s['regels'].append({'n': s['nr'], 't': soort, 's': shell, 'x': x, **extra})
        s['teken'] += len(x)
        while s['teken'] > 2_000_000 and len(s['regels']) > 1:   # lange uitvoer: het oudste verdwijnt
            s['teken'] -= len(s['regels'].pop(0)['x'])
        s['cv'].notify_all()


def _stuur(s: dict, o: dict) -> None:
    with s['zend']:
        if s['stand'] != 'open':
            raise ApiFout('De console is niet (meer) verbonden.')
        n, m = s['kan'].dicht(o)
        for poging in range(6):   # hetzelfde bericht opnieuw mag altijd: het doorgeefluik bewaart elk nummer maar een keer
            try:
                r = _post(s, 'send', q=n, m=m)
                if r.status_code == 200:
                    s['gestuurd'] = time.time()
                    return
                if r.status_code == 404:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.3 * (poging + 1))
    _einde(s, 'de verbinding met de computer is weg')
    raise ApiFout('De verbinding met de computer is weg.')


def _einde(s: dict, reden: str) -> None:
    with _lk:
        if s['stand'] == 'klaar':
            return
        s['stand'] = 'klaar'
    s['einde'] = time.time()
    _erbij(s, 'einde', x=reden)
    try:
        _post(s, 'end')
    except requests.RequestException:
        pass
    s['kan'].k = {}
    s['kan']._priv = None
    s['verslag'] = threading.Thread(target=_verslag, args=(s, reden), daemon=True, name='console-verslag')
    s['verslag'].start()


def _job_einde(s: dict) -> str:
    """Tijdens het wachten: is de Datto-job al klaar zonder dat de computer zich meldde? Dan de oorzaak, anders '' (nog wachten)."""
    from .h_omgevingen import _resultaat
    if not s.get('job'):
        return ''
    try:
        r = _resultaat(s['job'], s['uid'])
    except ApiFout:   # Datto RMM nu niet te bereiken: gewoon blijven wachten
        return ''
    if r.get('status') == 'expired':
        return 'de Datto-job is verlopen: de computer was niet online'
    if r.get('ok') is None and r.get('status') not in ('completed', 'failed'):
        return ''
    m = re.search(r'FOUT:\s*([^\r\n]{1,200})', r.get('output') or '')
    if m and 'doorgeefluik' not in m[1]:
        return f'het component kon op de computer niet starten: {m[1].strip()}'
    code = re.search(r'HTTP (\d+)', m[1]) if m else None
    if code and code[1] != '0':
        return f'de computer bereikte {SERVER}, maar die weigerde de verbinding (HTTP {code[1]}). Het ligt niet aan de computer van de klant'
    if m or r.get('ok') is not False:
        return (f'Datto heeft het component op de computer uitgevoerd, maar de computer kreeg geen verbinding met {SERVER}. Meestal houdt de firewall, '
                'een webfilter of de beveiliging bij de klant dat tegen')
    return 'de Datto-job is mislukt voordat de computer zich meldde; de uitvoer staat in Datto RMM bij de job'


def _lus(s: dict) -> None:
    n, fout, kijk = 0, 0, s['begin'] + JOB_EERST
    while s['stand'] != 'klaar':
        nu = time.time()
        if nu - s['gezien'] > 60:   # het venster vraagt niets meer (app vastgelopen, venster weg)
            return _sluit(s, 'het venster is gesloten')
        if s['stand'] == 'wacht' and nu - s['begin'] > WACHT_START:
            return _einde(s, 'de computer heeft de job niet binnen 10 minuten gestart (offline of bezig met een andere job)')
        if s['stand'] == 'wacht' and fout:
            kijk = max(kijk, nu + 5)   # eerst moet het doorgeefluik hier weer antwoorden: de computer kan zich al gemeld hebben
        if s['stand'] == 'wacht' and nu >= kijk:
            kijk = time.time() + JOB_TUSSEN
            reden = _job_einde(s)
            if reden and s.get('jobklaar'):   # twee keer achter elkaar: er kon nog een bericht van de computer onderweg zijn
                return _einde(s, reden)
            s['jobklaar'] = bool(reden)
            if reden:
                kijk = time.time() + 5
        if s['stand'] == 'open' and nu - s['gestuurd'] > 20:
            try:
                _stuur(s, {'t': 'ping'})
            except ApiFout:
                return None
        try:
            r = _post(s, 'recv', n=n, w=1 if s['stand'] == 'wacht' else 8)
            if r.status_code == 404:
                return _einde(s, 'de computer heeft de sessie beëindigd')
            if r.status_code != 200:
                raise requests.RequestException()
            fout = 0
            for m in (r.json() or {}).get('m') or []:
                q = int(m['q'])
                if q < n:
                    continue
                if q > n:
                    break
                if q == 0:
                    s['kan'].handdruk(str(m['m']))
                    s['stand'], s['gestuurd'] = 'open', 0.0
                    s['open'] = time.time()
                else:
                    for o in s['kan'].open(q, str(m['m'])):
                        t = o.get('t')
                        if t == 'hallo':
                            s['info'] = {k: str(o.get(k) or '')[:120] for k in ('host', 'user', 'os', 'ps')}
                            _erbij(s, 'hallo', **s['info'])
                        elif t in ('out', 'prompt', 'klaar'):
                            if t == 'prompt':
                                s['psbezig'] = False
                            _erbij(s, t, 'cmd' if o.get('s') == 'cmd' else 'ps', str(o.get('x') or ''))
                        elif t == 'einde':
                            return _einde(s, str(o.get('x') or 'de computer heeft de sessie beëindigd'))
                n += 1
        except (requests.RequestException, OSError):
            fout += 1
            if fout > 12:
                return _einde(s, f'{SERVER} is niet meer bereikbaar vanaf deze pc. Controleer de internetverbinding hier; aan de computer van de klant ligt het niet')
            time.sleep(min(5, 0.5 * fout))
        except Exception as e:  # noqa: BLE001 - alles wat niet klopt: meteen stoppen
            return _einde(s, str(e) if isinstance(e, ApiFout) else 'een bericht klopte niet (beveiliging); de sessie is gestopt')
        if s['stand'] == 'wacht':
            time.sleep(0.4)
    return None


def _sluit(s: dict, reden: str) -> None:
    if s['stand'] == 'open':
        if s.get('best'):
            from .h_verkenner import sluit
            sluit(s)
        try:
            _stuur(s, {'t': 'bye'})
            time.sleep(0.6)   # de computer krijgt de tijd om het op te halen voordat de sessie op de server verdwijnt
        except ApiFout:
            pass
    _einde(s, reden)


def _verslag(s: dict, reden: str) -> None:
    """Interne notitie op het ticket: wie, welk apparaat, wanneer en welke opdrachten."""
    if not s.get('ticketId'):
        return
    from . import h_autotask as A
    from .h_afvinklijst import _intern
    tijd = lambda t: datetime.fromtimestamp(t).strftime('%H:%M:%S')  # noqa: E731
    regels = [f"Console geopend door {s['wie']} op {s['device']}" + (f" ({s['info'].get('host')}, als {s['info'].get('user')})" if s.get('info') else ''),
              f"{datetime.fromtimestamp(s['begin']):%d-%m-%Y} {tijd(s['begin'])} tot {tijd(s['einde'])}. Einde: {reden}.", '',
              'Uitgevoerde opdrachten en bestandsacties:' if s['opdrachten'] else 'Er zijn geen opdrachten uitgevoerd.']
    regels += [f"- {tijd(t)} {({'cmd': 'CMD', 'best': 'Bestanden', 'gcmd': 'CMD', 'gps': 'PowerShell'}).get(sh, 'PowerShell')}: {x if sh == 'best' else zonder_geheimen(x)}" for t, sh, x in s['opdrachten']]
    try:
        at = A._at()
        vis = _intern(at)
        A._notitie(at, int(s['ticketId']), f"Console op {s['device']}", '\n'.join(regels)[:30000], {**A._instellingen(), **({'publish': vis} if vis else {})})
        s['opdrachten'] = []
        s['verslagOk'] = True
    except Exception as e:  # noqa: BLE001 - nooit opdrachten loggen
        log.info('Console: verslag op ticket %s niet gelukt (%s)', s.get('ticketNumber'), type(e).__name__)
        s['verslagOk'] = False
        _erbij(s, 'melding', x='Het verslag kon niet als notitie op het ticket worden gezet. Zet zelf een notitie met wat je hebt gedaan.')
        try:   # D8: het venster is dan meestal al dicht: daarom ook in het meldingencentrum (bel bovenin)
            from .h_meldingen import app_melding
            app_melding(f"con-{s['id']}", f"Consoleverslag niet op ticket {s.get('ticketNumber') or s['ticketId']}",
                        f"Het verslag van de console op {s['device']} kon niet als notitie op het ticket worden gezet. Zet zelf een notitie met wat je hebt gedaan.",
                        s['ticketId'], urgent=True)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- acties
@api('con.status')
def con_status(c: Ctx, b: dict) -> dict:
    """Mag ik de console gebruiken, en is alles ingericht? (voor de knoppen: grijs met de reden)"""
    from . import h_rmm as R
    _zet_auth(c)
    if R._sleutels() is None:
        return {'allowed': False, 'ready': False, 'reason': 'Datto RMM is niet gekoppeld.', 'directie': is_directie(c.staat)}
    m = mag(c)
    try:
        comp = component(bool(b.get('fresh'))) if m else None
    except ApiFout as e:
        return {'allowed': m, 'ready': False, 'reason': str(e), 'directie': is_directie(c.staat)}
    mist = [v for v in ('ConsoleRelay', 'ConsoleSession', 'ConsoleToken', 'ConsoleBoot', 'ConsoleKey') if v not in (comp or {}).get('variables', [])]
    reden = ('De console is er voor de servicedesk en de directie.' if not m else "Het Datto-component 'Justdata console' bestaat nog niet." if not comp
             else f"Het component 'Justdata console' mist variabele(n): {', '.join(mist)}." if mist else '')
    return {'allowed': m, 'ready': not reden, 'reason': reden, 'directie': is_directie(c.staat)}


@api('con.script')
def con_script(c: Ctx, b: dict) -> dict:
    """Het script voor het Datto-component (om te kopiëren)."""
    import sys
    from pathlib import Path
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    return {'text': (basis / 'Justdata-console.ps1').read_text(encoding='utf-8-sig')}


@api('con.start')
def con_start(c: Ctx, b: dict) -> dict:
    """{uid, name, shell: 'ps'|'cmd', ticketId, ticketNumber, company} of {noTicket: true} (iedereen; staat in het logboek)."""
    from . import h_autotask as A
    from .h_omgevingen import _quickjob
    _zet_auth(c)
    _eis(c)
    uid = str(b.get('uid') or '')
    if not uid:
        raise ApiFout('Kies de computer.')
    if not b.get('ticketId') and not b.get('noTicket'):
        raise ApiFout('Kies eerst het ticket waar je aan werkt, of kies Zonder ticket.')
    with _lk:
        if sum(1 for s in _S.values() if s['stand'] != 'klaar') >= 4:
            raise ApiFout('Je hebt al vier consoles open. Sluit er eerst een.')
        if any(s['uid'] == uid and s['stand'] != 'klaar' for s in _S.values()):
            raise ApiFout('Op deze computer staat al een console open.')
    comp = component()
    if not comp:
        raise ApiFout("Het Datto-component 'Justdata console' bestaat nog niet. Maak het eenmalig aan met het script Justdata-console.ps1.")
    try:
        naam = A._ik(A._at())['name']
    except ApiFout:
        naam = str((c.staat.auth.account or {}).get('username') or '')
    sid = secrets.token_hex(16)
    s = {'id': secrets.token_hex(8), 'sid': sid, 'token': secrets.token_hex(32), 'relay': RELAY, 'http': requests.Session(), 'kan': Kanaal(sid), 'uid': uid, 'device': str(b.get('name') or 'computer')[:80],
         'ticketId': int(b['ticketId']) if b.get('ticketId') else None, 'ticketNumber': str(b.get('ticketNumber') or ''), 'company': str(b.get('company') or ''), 'wie': naam,
         'stand': 'wacht', 'begin': time.time(), 'gezien': time.time(), 'gestuurd': 0.0, 'regels': [], 'nr': 0, 'teken': 0, 'opdrachten': [], 'info': {},
         'cv': threading.Condition(), 'zend': threading.RLock(), 'bestlk': threading.Lock(), 'psbezig': True}
    if s['ticketId']:   # D7: liep er al een timer op dit ticket? Dan blijft die bij sluiten altijd staan (zoals bij meekijken)
        from .h_ticketlog import _klok_sleutel, klok_sec
        s['klokVooraf'] = klok_sec(_klok_sleutel('ticket', s['ticketId'])) is not None
    td = secrets.token_hex(32)
    _aanmelden(s, hashlib.sha256(td.encode()).hexdigest())
    try:
        job = _quickjob(uid, f"Justdata console - {naam}" + (f" - {s['ticketNumber']}" if s['ticketNumber'] else ''), comp['uid'],
                        {'ConsoleRelay': s['relay'], 'ConsoleSession': sid, 'ConsoleToken': td, 'ConsoleBoot': s['kan'].boot.hex(), 'ConsoleKey': _b64(s['kan'].pub)})
    except Exception:
        try:
            _post(s, 'end')
        except requests.RequestException:
            pass
        raise
    s['job'] = job.get('uid')
    _S[s['id']] = s
    threading.Thread(target=_lus, args=(s,), daemon=True, name='console').start()
    c.L(f"Console gestart op {s['device']}" + (f" voor ticket {s['ticketNumber']}." if s['ticketId'] else ' zonder ticket.'))
    return {'id': s['id'], 'ticketId': s['ticketId']}


@api('con.stroom')
def con_stroom(c: Ctx, b: dict) -> dict:
    """{id, na}: nieuwe regels vanaf nummer na (wacht hooguit 8 s tot er iets is)."""
    s = _sessie(c, b)
    na, tot = int(b.get('na') or 0), time.time() + 8
    with s['cv']:
        s['gezien'] = time.time()
        while s['nr'] <= na and s['stand'] != 'klaar' and time.time() < tot:
            stand = s['stand']
            s['cv'].wait(0.5)
            s['gezien'] = time.time()
            if s['stand'] != stand:
                break
        r = [x for x in s['regels'] if x['n'] > na]
        return {'lines': r, 'last': r[-1]['n'] if r else max(na, s['nr']), 'state': s['stand'], 'info': s['info'], 'since': round(time.time() - s['begin'])}


@api('con.invoer')
def con_invoer(c: Ctx, b: dict) -> dict:
    """{id, shell, text} opdracht, of {id, shell, open: true} om CMD te starten."""
    s = _sessie(c, b)
    shell = 'cmd' if b.get('shell') == 'cmd' else 'ps'
    tekst = str(b.get('text') or '').replace('\x00', '')
    if len(tekst) > 60000:
        raise ApiFout('De opdracht is te lang (maximaal 60.000 tekens).')
    if s['stand'] != 'open':   # niet verstuurd: dan ook niet als 'uitgevoerd' in het verslag op het ticket
        raise ApiFout('De console is niet (meer) verbonden.')
    if b.get('open'):
        _stuur(s, {'t': 'run', 's': 'cmd', 'x': '', 'start': True})
        return {}
    if tekst.strip():
        s['opdrachten'].append((time.time(), shell, tekst.strip()[:4000]))
    regels = [tekst] if shell == 'ps' else tekst.replace('\r\n', '\n').split('\n')
    if shell == 'ps' and tekst.strip():
        s['psbezig'] = True
    for r in regels:
        _stuur(s, {'t': 'run', 's': shell, 'x': r})
    return {}


@api('con.stop')
def con_stop(c: Ctx, b: dict) -> dict:
    """Ctrl+C: de lopende opdracht stoppen."""
    s = _sessie(c, b)
    _stuur(s, {'t': 'stop', 's': 'cmd' if b.get('shell') == 'cmd' else 'ps'})
    return {}


@api('con.sluit')
def con_sluit(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    s = _S.get(str(b.get('id')))
    if not s:
        return {}
    if s['stand'] != 'klaar':
        _sluit(s, 'het venster is gesloten')
    _S.pop(s['id'], None)
    t = s.get('verslag')
    if t is not None:
        t.join(6)   # D8: het verslag op het ticket is meestal binnen een paar seconden klaar; de uitkomst gaat mee in het antwoord
    timer = ''
    if s.get('ticketId'):   # D7: zelfde einde als meekijken: timer op pauze (of weg bij een heel korte sessie zonder ander werk)
        from .h_ticketlog import werk_einde
        try:
            timer = werk_einde(c, s['ticketId'], (s.get('einde') or time.time()) - s['begin'], bool(s.get('klokVooraf')))
        except Exception as e:  # noqa: BLE001
            log.info('Console klaar: timer %s: %s', s.get('ticketNumber'), e)
    c.L(f"Console op {s['device']} gesloten.")
    return {'timer': timer, 'ticketNumber': s.get('ticketNumber') or '', 'verslag': s.get('verslagOk'), 'device': s['device']}


def sluit_alles(reden: str = 'de app is afgesloten') -> None:
    """Afmelden of app dicht: alle consoles stoppen."""
    for s in list(_S.values()):
        if s['stand'] != 'klaar':
            _sluit(s, reden)
    for s in list(_S.values()):
        if s.get('verslag'):
            s['verslag'].join(6)   # het verslag moet op het ticket staan voordat de koppelingen weg zijn
    _S.clear()
