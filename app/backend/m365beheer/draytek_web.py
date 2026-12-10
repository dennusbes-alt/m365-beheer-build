"""Back-up en firmware van een DrayTek-router via zijn eigen beheerpagina, in een onzichtbaar venster van de app.

Voor deze twee bestaat geen opdracht via SSH. De app doet daarom wat een medewerker ook doet: inloggen, System Maintenance > Configuration
Backup > Backup, of System Maintenance > Firmware Upgrade > bestand kiezen > Upgrade > Restart. Het venster praat niet rechtstreeks met de
router maar via 'Tussenpost' op deze pc. Die
- controleert het certificaat van de router (vastgelegd bij het toevoegen);
- laat als upload ALLEEN het vooraf gecontroleerde .all-bestand door (naam en inhoud). Al het andere (.rst, een configuratie, herstel naar
  fabrieksinstellingen) wordt hier tegengehouden, wat er in de pagina ook gebeurt;
- vangt de back-up op.
Herkent de app de pagina niet, dan stopt hij zonder iets te versturen en staat in het logboek welke knoppen hij zag.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
import secrets
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import draytek_fw as FW
from .clients import ApiFout
from .draytek_cli import SleutelAnders

log = logging.getLogger('m365beheer')
VENSTER = None   # main.py: fn(url) -> onzichtbaar venster met evaluate_js en destroy
STAP = 1.0       # seconden tussen twee pogingen
GROOT = 200 * 1024
NIET_DOOR = {'connection', 'keep-alive', 'transfer-encoding', 'content-length', 'content-encoding', 'strict-transport-security', 'set-cookie', 'content-security-policy', 'x-frame-options', 'te', 'upgrade'}


_OUD: set = set()   # (host, poort) van oudere routers die de nieuwe vorm van heronderhandelen niet kennen


def _context(oud: bool = False) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE   # eigen certificaat van de router: in plaats daarvan de vastgelegde vingerafdruk
    try:
        c.minimum_version = ssl.TLSVersion.TLSv1
        c.set_ciphers('DEFAULT:@SECLEVEL=0')
    except (ValueError, ssl.SSLError):
        pass
    if oud:
        c.options |= ssl.OP_LEGACY_SERVER_CONNECT
    return c


def _verbind(host: str, poort: int, pin: str, wacht: float = 30) -> tuple[http.client.HTTPSConnection, str]:
    oud = (host, int(poort)) in _OUD
    v = http.client.HTTPSConnection(host, int(poort), timeout=wacht, context=_context(oud))
    try:
        v.connect()
    except ssl.SSLError as e:
        v.close()
        if not oud and 'LEGACY_RENEGOTIATION' in str(e).upper():   # o.a. Vigor 2860: alleen voor deze router toestaan
            _OUD.add((host, int(poort)))
            return _verbind(host, poort, pin, wacht)
        raise ApiFout(f'De beheerpagina van de router geeft geen beveiligde verbinding: {str(e)[:100]}') from e
    except OSError as e:
        raise ApiFout(f'De beheerpagina op {host}:{poort} is niet bereikbaar. Controleer of HTTPS aan staat bij System Maintenance > Management en of de poort klopt.') from e
    vinger = 'SHA256:' + hashlib.sha256(v.sock.getpeercert(True) or b'').hexdigest()
    if pin and pin != vinger:
        v.close()
        raise SleutelAnders('Het certificaat van de beheerpagina is anders dan vastgelegd. Dat kan na een firmware-update of vervanging. Controleer dat en kies dan Opnieuw vertrouwen.')
    return v, vinger


def certificaat(host: str, poort: int) -> str:
    v, vinger = _verbind(host, poort, '', 12)
    v.close()
    return vinger


class Tussenpost:
    """Kleine doorgever op deze pc (alleen localhost, met een eenmalige sleutel) tussen het venster en een router."""

    def __init__(self, host: str, poort: int, pin: str, fw: dict | None = None):
        self.host, self.poort, self.pin, self.fw = host, int(poort), pin, fw
        self.token = secrets.token_urlsafe(24)
        self.koek: dict = {}
        self.vangst: bytes | None = None   # de back-up
        self.verstuurd = 0.0               # firmware aangekomen bij de router
        self.bezig = False                 # firmware is onderweg
        self.fout = ''
        self.vraag = False                 # op de knop Backup geklikt: het eerstvolgende bestand is de back-up
        self.paden: list = []              # laatste aanvragen (pad, code, soort, grootte), voor het logboek
        post = self

        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.0'

            def log_message(self, *a):
                pass

            def do_GET(self):
                post.behandel(self)

            do_POST = do_GET
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.daemon_threads = True
        self.basis = f'http://localhost:{self.srv.server_address[1]}'
        threading.Thread(target=self.srv.serve_forever, daemon=True, name='draytek-post').start()

    def start_url(self) -> str:
        return f'{self.basis}/__jd/start?t={self.token}'

    def stop(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def _antwoord(self, h, code: int, data: bytes = b'', kop: list | None = None) -> None:
        h.send_response(code)
        for k, v in kop or []:
            h.send_header(k, v)
        h.send_header('Content-Length', str(len(data)))
        h.end_headers()
        if data:
            h.wfile.write(data)

    def _stop(self, h, tekst: str) -> None:
        self.fout = self.fout or tekst
        log.warning('DrayTek-tussenpost: %s', tekst)
        self._antwoord(h, 403, b'Tegengehouden door de Justdata-app')

    def behandel(self, h) -> None:
        try:
            self._behandel(h)
        except ApiFout as e:
            if not self.verstuurd:   # na het versturen is de router aan het herstarten: dan hoort dit erbij
                self.fout = self.fout or str(e)
            self._antwoord(h, 502)
        except (OSError, http.client.HTTPException) as e:
            log.info('DrayTek-tussenpost: %s %s: %s', h.command, h.path.split('?')[0], str(e)[:120])
            try:
                self._antwoord(h, 502)
            except OSError:
                pass

    def _behandel(self, h) -> None:
        koekjes = dict(x.strip().split('=', 1) for x in (h.headers.get('Cookie') or '').split(';') if '=' in x)
        if h.path.startswith('/__jd/start'):
            if not secrets.compare_digest(h.path.split('t=')[-1], self.token):
                return self._antwoord(h, 403)
            return self._antwoord(h, 302, b'', [('Set-Cookie', f'jdpost={self.token}; Path=/; HttpOnly; SameSite=Strict'), ('Location', '/')])
        if not secrets.compare_digest(koekjes.pop('jdpost', ''), self.token):
            return self._antwoord(h, 403)
        if h.path == '/__jd/fw':
            return self._antwoord(h, 200, self.fw['data'], [('Content-Type', 'application/octet-stream')]) if self.fw else self._antwoord(h, 404)
        body = h.rfile.read(int(h.headers.get('Content-Length') or 0)) if h.command == 'POST' else None
        upload = False
        if body is not None:
            if re.search(rb'sReboot(=|"\r\n\r\n)Default', body, re.I):
                return self._stop(h, 'Tegengehouden: terugzetten naar fabrieksinstellingen.')
            namen = [x.decode('utf-8', 'replace') for x in re.findall(rb'filename="([^"]*)"', body[:65536] + body[-65536:]) if x]
            if namen or len(body) > GROOT:
                f = self.fw
                if not f or namen != [f['file']] or f['data'] not in body:
                    return self._stop(h, f"Tegengehouden: upload van {', '.join(namen) or 'een onbekend bestand'}. Alleen het gecontroleerde .all-bestand mag naar de router.")
                FW.bewaak(f['file'], f['data'], f['series'], f['version'])
                upload = self.bezig = True
        try:
            self._door(h, body, koekjes, upload)
        finally:
            if upload:
                self.bezig = False

    def _door(self, h, body, koekjes: dict, upload: bool) -> None:
        eigen = f'https://{self.host}' + ('' if self.poort == 443 else f':{self.poort}')
        kop = {k: v for k, v in h.headers.items() if k.lower() in ('accept', 'accept-language', 'content-type', 'user-agent', 'x-requested-with')}
        for k in ('Referer', 'Origin'):
            if h.headers.get(k):
                kop[k] = h.headers[k].replace(self.basis, eigen)
        kop['Accept-Encoding'] = 'identity'
        kop['Connection'] = 'close'
        kk = {**koekjes, **self.koek}
        if kk:
            kop['Cookie'] = '; '.join(f'{k}={v}' for k, v in kk.items())
        v, _ = _verbind(self.host, self.poort, self.pin, 600 if upload else 40)
        try:
            v.request(h.command, h.path, body=body, headers=kop)
            try:
                r = v.getresponse()
                data = r.read()
            except (OSError, http.client.HTTPException):
                if not upload:
                    raise
                self.verstuurd = time.time()   # alles is verstuurd; sommige modellen herstarten meteen zonder antwoord
                return self._antwoord(h, 204)
        finally:
            v.close()
        uit = []
        for k, w in r.getheaders():
            if k.lower() == 'set-cookie':
                n, _, rest = w.partition('=')
                self.koek[n.strip()] = rest.split(';')[0]
                if 'httponly' not in w.lower():
                    uit.append(('Set-Cookie', f"{n.strip()}={rest.split(';')[0]}; Path=/"))
            elif k.lower() == 'location':
                uit.append((k, w.replace(eigen, '').replace(f'https://{self.host}', '') or '/'))
            elif k.lower() not in NIET_DOOR:
                uit.append((k, w))
        if upload:
            if r.status >= 400:
                self.fout = f'De router weigerde het firmwarebestand (code {r.status}).'
            else:
                self.verstuurd = time.time()
        cd, soort = (r.getheader('Content-Disposition') or '').lower(), (r.getheader('Content-Type') or '').lower().split(';')[0].strip()
        self.paden = self.paden[-30:] + [(h.command, h.path.split('?')[0][:60], r.status, soort, len(data))]
        bestand = self.vraag and not self.fw and not re.match(r'text/|image/|font/|application/(x-)?(javascript|json|xml|x-font|font)', soort or 'text/') and b'<html' not in data[:400].lower()
        if r.status == 200 and len(data) > 500 and (bestand or '.cfg' in cd or h.path.split('?')[0].lower().endswith('.cfg') or ('attachment' in cd and not self.fw)):
            self.vangst = data
            return self._antwoord(h, 204)
        self._antwoord(h, r.status, data, uit)


# Alle frames van de beheerpagina langs; elke aanroep doet een ding en geeft JSON terug
JS = r"""
(function () {
  var F = []; (function w(x) { try { x.document.body; F.push(x); } catch (e) { return; } for (var i = 0; i < x.frames.length; i++) w(x.frames[i]); })(window.top);
  function zicht(e) { return !!(e && e.getClientRects().length); }
  function alle(s) { var u = []; F.forEach(function (f) { try { Array.prototype.forEach.call(f.document.querySelectorAll(s), function (e) { u.push([f, e]); }); } catch (e) {} }); return u; }
  function tekst(e) { return String(e.value || e.textContent || '').replace(/\s+/g, ' ').trim(); }
  function knop(re) { return alle('input[type=button],input[type=submit],button,a.btn,a.button').filter(function (x) { return zicht(x[1]) && !x[1].disabled && re.test(tekst(x[1])); })[0]; }
  function link(re) { return alle('a,li,span,td,th,div,p,b,font,label,dt,dd,h1,h2,h3,h4').filter(function (x) {
    return re.test(tekst(x[1])) && !Array.prototype.some.call(x[1].children, function (c) { return re.test(tekst(c)); }); }); }
  function klik(x) { ['mouseover', 'mousedown', 'mouseup'].forEach(function (n) { x[1].dispatchEvent(new x[0].MouseEvent(n, { bubbles: true, cancelable: true, view: x[0] })); }); x[1].click(); }
  function zet(f, e, v) { e.value = v; ['input', 'change', 'keyup'].forEach(function (n) { e.dispatchEvent(new f.Event(n, { bubbles: true })); }); }
  function ja() { F.forEach(function (f) { try { f.confirm = function () { return true; }; f.alert = function (m) { window.top.__jdMeld = String(m); };
    f.open = function (u) { if (u && !/^(javascript|about):/i.test(u)) f.location.href = u; return f; };
    Array.prototype.forEach.call(f.document.querySelectorAll('[target=_blank],[target=_new]'), function (e) { e.removeAttribute('target'); }); } catch (e) {} }); }
  var A = __ARGS__, R = {};
  ja();
  if (A.doe === 'kijk') {
    R.login = alle('input[name=sSysPass],input[type=password]').some(function (x) { return zicht(x[1]); });
    R.code = alle('input').some(function (x) { return zicht(x[1]) && /valid|captcha|vcode|authcode/i.test(x[1].name + x[1].id); });
    var m = alle('#errmsg').filter(function (x) { return zicht(x[1]); })[0]; R.melding = m ? tekst(m[1]).slice(0, 160) : '';
    R.klaar = F.length > 1 || link(/^system maintenance$/i).length > 0;
    R.paneel = alle('input[type=file]').length; R.bestand = window.top.__jdBestand || ''; R.alert = window.top.__jdMeld || '';
    R.knoppen = alle('input[type=button],input[type=submit],button').filter(function (x) { return zicht(x[1]); }).map(function (x) { return tekst(x[1]).slice(0, 24); }).slice(0, 30);
    R.paginas = F.map(function (f) { return f.location.pathname; }).slice(0, 12);
  } else if (A.doe === 'login') {
    var u = alle('input[name=sUserName]').concat(alle('input[type=text]')).filter(function (x) { return zicht(x[1]); })[0];
    var p = alle('input[name=sSysPass]').concat(alle('input[type=password]')).filter(function (x) { return zicht(x[1]); })[0];
    var k = alle('[name=btnOk]').filter(function (x) { return zicht(x[1]); })[0] || knop(/^(log ?in|ok|sign in)$/i);
    R.ok = !!(u && p && k); if (R.ok) { zet(u[0], u[1], A.u); zet(p[0], p[1], A.p); k[1].click(); }
  } else if (A.doe === 'menu') {
    var re = new RegExp('^' + A.naam + '$', 'i'), l = link(re), z = l.filter(function (x) { return zicht(x[1]); })[0];
    var T = window.top, nu = Date.now(); if (T.__jdNaam !== A.naam) { T.__jdNaam = A.naam; T.__jdOpen = 0; T.__jdKeer = 0; }
    R.ok = false;
    if (z) { klik(z); R.ok = true; }
    else if (T.__jdKeer >= 3 && l.length) { klik(l[0]); R.ok = true; }   // staat er wel, maar het uitklappen is niet te zien
    else if (nu - T.__jdOpen > A.rust) { var s = link(/^system maintenance$/i); s = s.filter(function (x) { return zicht(x[1]); })[0] || s[0]; if (s) { T.__jdOpen = nu; T.__jdKeer++; klik(s); } }   // niet steeds klikken: dat klapt het menu weer dicht
  } else if (A.doe === 'bestand') {
    var b = alle('input[type=file]')[0]; R.ok = !!b && !!knop(/^upgrade$/i);
    if (R.ok && !window.top.__jdBestand) { window.top.__jdBestand = 'laden';
      window.top.fetch('/__jd/fw').then(function (r) { return r.blob(); }).then(function (d) {
        var t = new b[0].DataTransfer(); t.items.add(new b[0].File([d], A.naam, { type: 'application/octet-stream' })); b[1].files = t.files;
        b[1].dispatchEvent(new b[0].Event('change', { bubbles: true })); window.top.__jdBestand = b[1].files[0] && b[1].files[0].name === A.naam ? 'klaar' : 'fout';
      }).catch(function () { window.top.__jdBestand = 'fout'; }); }
  } else if (A.doe === 'knop') { var q = knop(new RegExp('^(' + A.naam + ')$', 'i')); R.ok = !!q; if (q) klik(q); }
  else if (A.doe === 'vorm') {   // voor het logboek: hoe is dit menu opgebouwd (geen ingevulde waarden)
    R.menu = alle('a,li,span,td,div,input[type=button],input[type=submit],button,input[type=file]').filter(function (x) { return x[1].type === 'file' || (tekst(x[1]).length < 60 && /backup|firmware|maintenance|upgrade/i.test(tekst(x[1]))); })
      .map(function (x) { var e = x[1]; return [x[0].location.pathname, e.tagName, e.id || e.className || '', tekst(e).slice(0, 30), zicht(e) ? 'zichtbaar' : 'verborgen', String(e.getAttribute('onclick') || e.getAttribute('href') || '').slice(0, 70)].join(' | '); }).slice(0, 25);
  }
  return JSON.stringify(R);
})()
"""


MENU_BACKUP, MENU_FW = r'(configuration|config) backup( */ *restore| and restore)?', r'firmware (upgrade|update)'


def _heeft(w, naam: str) -> bool:
    return any(re.fullmatch(naam, x, re.I) for x in _js(w, 'kijk').get('knoppen') or [])


def _js(w, doe: str, **a) -> dict:
    try:
        return json.loads(w.evaluate_js(JS.replace('__ARGS__', json.dumps({'doe': doe, **a}))) or '{}')
    except Exception as e:  # noqa: BLE001 - de pagina is net aan het laden
        log.debug('DrayTek-pagina: %s', type(e).__name__)
        return {}


def _tot(fn, wacht: float, post: Tussenpost):
    eind = time.time() + wacht
    while time.time() < eind:
        if post.fout:
            raise ApiFout(post.fout)
        r = fn()
        if r:
            return r
        time.sleep(STAP)
    return None


def _vreemd(w, post: Tussenpost, stap: str) -> ApiFout:
    k = _js(w, 'kijk')
    log.warning('DrayTek-pagina niet herkend bij %s: knoppen %s, paginas %s, melding %s', stap, k.get('knoppen'), k.get('paginas'), k.get('alert') or k.get('melding'))
    for x in _js(w, 'vorm').get('menu') or []:
        log.info('DrayTek-menu: %s', x)
    log.info('DrayTek-verkeer: %s', post.paden[-12:])
    return ApiFout(f"De beheerpagina van deze router werkt anders dan de app verwacht (bij {stap}). Er is niets gewijzigd.")


def _inloggen(w, post: Tussenpost, user: str, ww: str) -> None:
    k = _tot(lambda: (x := _js(w, 'kijk')) and (x.get('login') or x.get('klaar')) and x, 45, post)
    if not k:
        raise _vreemd(w, post, 'inloggen')
    if k.get('login'):
        if k.get('code'):
            raise ApiFout('Deze router vraagt bij het inloggen om een controlecode. De app vult die niet in. Zet de controlecode op de router uit (System Maintenance > Management) of doe dit via de beheerpagina.')
        if not _js(w, 'login', u=user, p=ww).get('ok'):
            raise _vreemd(w, post, 'inloggen')
        time.sleep(STAP * 2)
        k = _tot(lambda: (x := _js(w, 'kijk')) and ((x.get('klaar') and not x.get('login')) or x.get('melding')) and x, 45, post)
        if not k or k.get('melding'):
            raise ApiFout('Inloggen op de beheerpagina lukte niet' + (f": {k['melding']}" if k else '. Is er al iemand ingelogd op deze router?'))


def _sessie(r: dict, ww: str, werk, fw: dict | None = None):
    if VENSTER is None:
        raise ApiFout('Dit kan alleen in de app zelf, niet in een browser.')
    post = Tussenpost(r['host'], r['web'], r.get('pinWeb') or '', fw)
    w = None
    try:
        w = VENSTER(post.start_url())
        _inloggen(w, post, r['user'], ww)
        return werk(w, post)
    finally:
        if w is not None:
            try:
                w.destroy()
            except Exception:  # noqa: BLE001
                pass
        post.stop()


def backup(r: dict, ww: str) -> bytes:
    """Het configuratiebestand (.cfg) van de router."""
    def werk(w, post):
        if not _tot(lambda: _js(w, 'menu', naam=MENU_BACKUP, rust=STAP * 3000).get('ok'), 40, post):
            raise _vreemd(w, post, 'Configuration Backup')
        if not _tot(lambda: _js(w, 'kijk').get('knoppen') and _heeft(w, 'back ?up'), 30, post):
            raise _vreemd(w, post, 'de knop Backup')
        post.vraag = True
        if not _js(w, 'knop', naam='back ?up').get('ok'):
            raise _vreemd(w, post, 'de knop Backup')
        if not _tot(lambda: post.vangst, 60, post):
            raise _vreemd(w, post, 'het ophalen van de back-up')
        return post.vangst
    return _sessie(r, ww, werk)


def firmware(r: dict, ww: str, fw: dict, meld=lambda t: None) -> None:
    """Gecontroleerd .all-bestand installeren. Klaar = het bestand is door de router ontvangen en de herstart is gegeven."""
    FW.bewaak(fw['file'], fw['data'], fw['series'], fw['version'])

    def werk(w, post):
        if not _tot(lambda: _js(w, 'menu', naam=MENU_FW, rust=STAP * 3000).get('ok'), 40, post) or not _tot(lambda: _js(w, 'bestand', naam=fw['file']).get('ok'), 30, post):
            raise _vreemd(w, post, 'Firmware Upgrade')
        if _tot(lambda: (_js(w, 'kijk').get('bestand') or '') in ('klaar', 'fout') and _js(w, 'kijk')['bestand'], 60, post) != 'klaar':
            raise _vreemd(w, post, 'het kiezen van het bestand')
        meld('Firmware versturen naar de router...')
        if not _js(w, 'knop', naam='upgrade').get('ok'):
            raise _vreemd(w, post, 'Upgrade')
        if not _tot(lambda: post.bezig or post.verstuurd, 45, post):
            raise _vreemd(w, post, 'het versturen')
        if not _tot(lambda: post.verstuurd, 900, post):
            raise ApiFout('Het versturen van de firmware duurde te lang. Controleer de router voordat je het opnieuw probeert.')
        meld('Firmware ontvangen, router herstart...')
        _tot(lambda: _js(w, 'knop', naam='restart|reboot now').get('ok'), 90, post)   # geen knop: dan herstart de router vanzelf
        time.sleep(STAP * 5)
    _sessie(r, ww, werk, fw)
