"""DrayTek-routers van klanten, onder Bewaking > Netwerk > DrayTek.

De app praat rechtstreeks met het publieke IP-adres van de router. Die laat alleen het adres van Justdata toe, dus dit werkt op kantoor of
via de VPN. Lezen, binden en herstarten gaan via SSH (draytek_cli), back-up en firmware via de eigen beheerpagina (draytek_web), de
firmwarelijst komt van draytek.nl (draytek_fw). Firmware is ALTIJD een .all-bestand; .rst kan de app niet versturen.
Gedeeld in GEDEELD 'draytek': {dataKey, routers[], taken[], modellen{}}. Wachtwoorden staan er versleuteld in (Fernet) en gaan nooit naar
het scherm of het logboek. Back-ups staan versleuteld in SharePoint 'Justdata beheer/DrayTek/<id>/backups'.
Planning: elke open app op het netwerk van Justdata kijkt elke minuut; een app neemt een taak (claim) en de andere slaan hem over.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import secrets
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from cryptography.fernet import Fernet, InvalidToken

from . import draytek_cli as CLI, draytek_fw as FW, draytek_oud as OUD, draytek_web as WEB
from .clients import ApiFout, achtergrond
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
from .h_pfsense import _check_adres, _sp, _wie
from .rechten import is_directie

log = logging.getLogger('m365beheer')
MAP = 'Justdata beheer/DrayTek'
LEES_ELKE = 12 * 3600      # vanzelf uitlezen
BACKUP_ELKE = 7 * 86400    # vanzelf back-up, zodra het een keer met de hand gelukt is
VENSTER_UREN = 3           # een geplande taak mag tot zoveel uur na het tijdstip beginnen
TERUG = 12 * 60            # zo lang wachten op een herstart
OVER = 20                  # seconden tussen twee keer kijken of de router terug is
CLAIM = 4                  # seconden tussen claimen en controleren
VAST = 60 * 60             # een taak die zo lang 'bezig' is, hoort bij een gesloten app
_lock = threading.Lock()
_slot: dict[str, threading.Lock] = {}
_STAND: dict[str, dict] = {}
_BEZIG: dict[str, dict] = {}   # router-id -> {soort, tekst, at}
_FOUT: dict[str, str] = {}
_STAAT: dict = {}


# ---------------------------------------------------------------- gedeelde opslag
def _doc(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('draytek', 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return _heel(d)


def _heel(d: dict) -> dict:
    for k, v in (('routers', []), ('taken', []), ('modellen', {})):
        d.setdefault(k, v)
    return d


def _wijzig(fn):
    """Vers lezen, aanpassen, opslaan; schreef een collega tegelijk, dan opnieuw (fn kan dus vaker dan een keer draaien)."""
    with _lock:
        return wijzig_vers('draytek', lambda d: fn(_heel(d)), g=GEDEELD)


def _r(rid, vers: bool = False) -> dict:
    r = next((x for x in _doc(vers)['routers'] if x['id'] == str(rid or '')), None)
    if not r:
        raise ApiFout('Deze router staat niet (meer) in de app.')
    return r


def _zet(rid: str, **velden) -> None:
    def fn(d):
        for x in d['routers']:
            if x['id'] == rid:
                x.update(velden)
    _wijzig(fn)


def _zet_taak(tid: str, **velden) -> None:
    def fn(d):
        for x in d['taken']:
            if x['id'] == tid:
                x.update(velden)
    _wijzig(fn)


def _fernet() -> Fernet:
    d = _doc()
    if not d.get('dataKey'):
        _wijzig(lambda x: x.setdefault('dataKey', Fernet.generate_key().decode()) and None)
        d = _doc()
    return Fernet(d['dataKey'].encode())


def _ww(r: dict) -> str:
    try:
        return _fernet().decrypt(r['pw'].encode()).decode()
    except (InvalidToken, KeyError) as e:
        raise ApiFout('Het wachtwoord van deze router is niet te lezen. Vul het opnieuw in bij Gegevens wijzigen.') from e


def _eis_directie(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Dit mag alleen de directie: een router toevoegen, wijzigen, opnieuw vertrouwen of verwijderen, en een back-up downloaden.')


# ---------------------------------------------------------------- praten met een router
class _Bezig:
    """Een ding tegelijk per router, met tekst voor het scherm."""

    def __init__(self, rid: str, soort: str, tekst: str, wacht: float = 0):
        self.rid, self.soort, self.tekst, self.wacht = rid, soort, tekst, wacht

    def __enter__(self):
        with _lock:
            self.s = _slot.setdefault(self.rid, threading.Lock())
        if not self.s.acquire(timeout=self.wacht or .05):
            raise ApiFout(f"De app is al bezig met deze router: {(_BEZIG.get(self.rid) or {}).get('tekst') or 'even geduld'}")
        self.meld(self.tekst)
        return self

    def meld(self, t: str) -> None:
        _BEZIG[self.rid] = {'soort': self.soort, 'tekst': t, 'at': time.time()}

    def __exit__(self, *a):
        _BEZIG.pop(self.rid, None)
        self.s.release()


def _ssh(r: dict, regels: list[str], wacht: float = 25) -> list[str]:
    return CLI.opdrachten(r['host'], r['ssh'], r['user'], _ww(r), regels, r.get('pinSsh') or '', wacht)[0]


def _samenvatting(st: dict) -> dict:
    return {k: st.get(k) for k in ('model', 'version', 'name', 'uptime', 'wans')} | {
        'clients': len(st['clients']), 'bound': len((st.get('bind') or {}).get('items') or []), 'strict': bool((st.get('bind') or {}).get('strict')),
        'access': None if st.get('access') is None else len(st['access']), 'ts': time.time(), 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}


def _lees(r: dict) -> dict:
    """Alles uitlezen. Alleen aanroepen binnen _Bezig."""
    try:
        uit = dict(zip(CLI.LEES, _ssh(r, list(CLI.LEES.values()))))
        st = CLI.stand(uit)
        if not st['model'] or not st['version']:
            raise ApiFout('De router antwoordt, maar model en versie zijn niet te herkennen. De gebruiker moet de beheerder (admin) van de router zijn.')
    except ApiFout as e:
        _FOUT[r['id']] = str(e)
        raise
    if not r.get('pinWeb'):   # bij het toevoegen was de beheerpagina niet bereikbaar; de router zelf is net via zijn SSH-sleutel herkend
        try:
            r['pinWeb'] = WEB.certificaat(r['host'], r['web'])
            _zet(r['id'], pinWeb=r['pinWeb'])
        except ApiFout as e:
            log.info('DrayTek beheerpagina: %s', str(e)[:160])
    st.update(ts=time.time(), at=datetime.now().strftime('%d-%m-%Y %H:%M'))
    _STAND[r['id']] = st
    _FOUT.pop(r['id'], None)
    _zet(r['id'], sum=_samenvatting(st), error='')
    if st['missing']:
        log.info('DrayTek %s %s: niet te lezen: %s', st['model'], st['version'], ', '.join(st['missing']))
    return st


def _lees_achter(r: dict) -> None:
    if r['id'] in _BEZIG:
        return

    def run():
        with achtergrond():
            try:
                with _Bezig(r['id'], 'lezen', 'Router uitlezen...'):
                    _lees(r)
            except Exception as e:  # noqa: BLE001
                _FOUT.setdefault(r['id'], str(e)[:300] if isinstance(e, ApiFout) else 'Het uitlezen is niet gelukt door een fout in de app. Probeer Uitlezen; blijft dit zo, stuur dan het logboek mee.')
                log.info('DrayTek uitlezen: %s', str(e)[:160], exc_info=not isinstance(e, ApiFout))
    _BEZIG[r['id']] = {'soort': 'lezen', 'tekst': 'Router uitlezen...', 'at': time.time()}
    threading.Thread(target=run, daemon=True, name='dt-lezen').start()


# ---------------------------------------------------------------- oordeel
def _punten(r: dict, fw: dict, oud: dict | None = None) -> list[dict]:
    s, p = r.get('sum') or {}, []
    if not s:
        return [{'level': 'warn', 'text': 'Nog niet uitgelezen.'}]
    if fw['state'] in ('achter', 'ver'):
        p.append({'level': 'err' if fw['state'] == 'ver' else 'warn', 'text': f"Firmware {s['version']} loopt achter; nieuwste is {fw['latest']} van {fw['date']}.", 'soort': 'fw'})
    v = oud if oud is not None else OUD.oordeel(s.get('model') or '', s.get('version') or '', fw, False)
    o = r.get('offerte') or {}
    if v['nodig']:
        p.append({'level': 'err', 'text': 'Deze router kan niet verder worden bijgewerkt en moet worden vervangen. ' + (f"Offerteaanvraag {o['nr']} staat bij sales." if o.get('nr') else 'De app vraagt vanzelf een offerte aan.'), 'soort': 'oud'})
    elif fw['state'] == 'onbekend' and FW.lijst():
        p.append({'level': 'warn', 'text': 'Dit model staat niet meer in de firmwarelijst van DrayTek: waarschijnlijk geen beveiligingsupdates meer. Plan vervanging.', 'soort': 'fw'})
    for w in s.get('wans') or []:
        if w['enabled'] and not w['up']:
            p.append({'level': 'warn', 'text': f"WAN{w['n']} staat aan maar heeft geen verbinding."})
    if s.get('access') == 0:
        p.append({'level': 'warn', 'text': 'Geen lijst met toegestane beheeradressen gevonden: controleer of alleen Justdata bij het beheer kan.'})
    if not r.get('backupTs') or time.time() - r['backupTs'] > 30 * 86400:
        p.append({'level': 'info', 'text': f"Laatste back-up: {r.get('backupAt') or 'nog geen'}."})
    if time.time() - (s.get('ts') or 0) > 3 * 86400:
        p.append({'level': 'info', 'text': f"Laatst uitgelezen op {s.get('at')}."})
    return p


def _naar_buiten(r: dict, d: dict) -> dict:
    s = r.get('sum') or {}
    fw = FW.stand(s.get('model') or '', s.get('version') or '')
    serie = FW.model(s.get('model'))[0]
    oud = OUD.oordeel(s.get('model') or '', s.get('version') or '', fw, False)
    o = r.get('offerte') or {}
    return {k: r.get(k) for k in ('id', 'companyId', 'companyName', 'name', 'host', 'ssh', 'web', 'user', 'addedAt', 'addedBy', 'backupAt', 'fwAt', 'fwVan')} | {
        'vervang': oud, 'offerte': {k: o.get(k) for k in ('nr', 'id', 'ticketId', 'ticketNumber', 'at', 'mailFout')} if o.get('nr') else None, 'sum': s, 'fw': {**fw, 'app': not str(s.get('version') or '').startswith('5.'), 'proven': serie in d['modellen']}, 'points': _punten(r, fw, oud), 'error': _FOUT.get(r['id']) or '',
        'busy': _BEZIG.get(r['id']), 'task': next((_taak_uit(t) for t in d['taken'] if t['router'] == r['id'] and t['state'] in ('gepland', 'bezig')), None),
        'taskFailed': _laatste_fout(d['taken'], r['id'])}


def _laatste_fout(taken: list, rid: str) -> dict | None:
    """D11: de laatst afgelopen taak van deze router, als die mislukt is en nog niet als gezien is aangeklikt."""
    eigen = [t for t in taken if t['router'] == rid and t['state'] in ('klaar', 'fout')]
    if not eigen:
        return None
    t = max(eigen, key=lambda t: t.get('endAt') or t['at'])
    return _taak_uit(t) if t['state'] == 'fout' and not t.get('seen') else None


def _taak_uit(t: dict) -> dict:
    return {k: t.get(k) for k in ('id', 'router', 'soort', 'state', 'text', 'by', 'at', 'endAt')} | {'when': datetime.fromtimestamp(t['at']).strftime('%d-%m-%Y %H:%M')}


# ---------------------------------------------------------------- lezen
@api('dt.lijst')
def dt_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    start(c.staat)
    if b.get('fresh'):
        FW.lijst(True)
    _oud_vooraf()
    d = _doc(bool(b.get('fresh')))
    namen = {r['id']: f"{r['companyName']} - {r['name']}" for r in d['routers']}
    return {'routers': sorted((_naar_buiten(r, d) for r in d['routers']), key=lambda x: (x['companyName'].lower(), x['name'].lower())), 'directie': is_directie(c.staat),
            'tasks': [{**_taak_uit(t), 'name': namen.get(t['router'], '')} for t in sorted(d['taken'], key=lambda t: -t['at'])[:40]], 'fwList': bool(FW.lijst())}


@api('dt.status')
def dt_status(c: Ctx, b: dict) -> dict:
    """{id, vers}: laatste stand direct; ouder dan 10 minuten of bij vers wordt op de achtergrond opnieuw uitgelezen."""
    _zet_auth(c)
    r = _r(b.get('id'))
    st = _STAND.get(r['id'])
    if b.get('vers') or (r['id'] not in _FOUT and (not st or time.time() - st['ts'] > 600)):
        _FOUT.pop(r['id'], None)
        _lees_achter(r)
    return {'router': _naar_buiten(r, _doc()), 'stand': st}


# ---------------------------------------------------------------- toevoegen en wijzigen (directie)
def _poort(v, std: int) -> int:
    try:
        p = int(v or std)
    except ValueError as e:
        raise ApiFout('Een poort is een getal.') from e
    if not 1 <= p <= 65535:
        raise ApiFout('Ongeldige poort.')
    return p


@api('dt.toevoegen')
def dt_toevoegen(c: Ctx, b: dict) -> dict:
    """{companyId, companyName, name, host, ssh, web, user, password}: eerst echt verbinden, dan pas opslaan."""
    _zet_auth(c)
    _eis_directie(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    user, ww = str(b.get('user') or '').strip(), str(b.get('password') or '')
    if not user or not ww:
        raise ApiFout('Vul de gebruikersnaam en het wachtwoord van de router in.')
    host = _check_adres(b.get('host'))
    r = {'id': secrets.token_hex(6), 'companyId': int(b['companyId']), 'companyName': str(b.get('companyName') or ''), 'name': str(b.get('name') or 'Router').strip()[:60], 'host': host,
         'ssh': _poort(b.get('ssh'), 22), 'web': _poort(b.get('web'), 443), 'user': user, 'addedAt': datetime.now().strftime('%d-%m-%Y %H:%M'), 'addedBy': _wie(c)}
    if any(x['host'] == host and x['ssh'] == r['ssh'] for x in _doc(True)['routers']):
        raise ApiFout(f'{host} staat al in de app.')
    uit, r['pinSsh'] = CLI.opdrachten(host, r['ssh'], user, ww, [CLI.LEES['versie']])
    v = CLI.versie_lees(uit[0])
    if not v['model']:
        raise ApiFout('Inloggen lukte, maar dit lijkt geen DrayTek-router (geen antwoord op sys version).')
    try:
        r['pinWeb'] = WEB.certificaat(host, r['web'])
    except ApiFout as e:
        r['pinWeb'] = ''
        log.info('DrayTek toevoegen: beheerpagina niet bereikbaar: %s', str(e)[:120])
    r['pw'] = _fernet().encrypt(ww.encode()).decode()
    _wijzig(lambda d: d['routers'].append(r))
    c.L(f"DrayTek {v['model']} '{r['name']}' van {r['companyName']} toegevoegd.")
    _lees_achter(r)
    return {'id': r['id'], 'model': v['model'], 'version': v['version'], 'web': bool(r['pinWeb'])}


@api('dt.wijzig')
def dt_wijzig(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    r = dict(_r(b.get('id'), True))
    host = _check_adres(b.get('host') or r['host'])
    nieuw = {'name': str(b.get('name') or r['name']).strip()[:60], 'host': host, 'ssh': _poort(b.get('ssh'), r['ssh']), 'web': _poort(b.get('web'), r['web']), 'user': str(b.get('user') or r['user']).strip()}
    ww = str(b.get('password') or '')
    if host != r['host']:
        if not ww:   # anders gaat het bewaarde wachtwoord naar een adres dat nog niemand heeft gecontroleerd
            raise ApiFout('Vul bij een ander adres ook het wachtwoord van de router opnieuw in.')
        nieuw.update(pinSsh='', pinWeb='')
    if ww or any(nieuw[k] != r[k] for k in ('host', 'ssh', 'user')):
        _, vinger = CLI.opdrachten(host, nieuw['ssh'], nieuw['user'], ww or _ww(r), [CLI.LEES['versie']], nieuw.get('pinSsh', r.get('pinSsh') or ''))
        nieuw['pinSsh'] = vinger
    if ww:
        nieuw['pw'] = _fernet().encrypt(ww.encode()).decode()
    if not nieuw.get('pinWeb', r.get('pinWeb')) or nieuw['web'] != r['web']:
        try:
            nieuw['pinWeb'] = WEB.certificaat(host, nieuw['web'])
        except ApiFout:
            nieuw['pinWeb'] = ''
    _zet(r['id'], **nieuw)
    _FOUT.pop(r['id'], None)
    c.L(f"DrayTek '{nieuw['name']}' van {r['companyName']}: gegevens gewijzigd.")
    return {'ok': True}


@api('dt.weg')
def dt_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    r = _r(b.get('id'), True)

    def fn(d):
        d['routers'] = [x for x in d['routers'] if x['id'] != r['id']]
        d['taken'] = [t for t in d['taken'] if t['router'] != r['id']]
    _wijzig(fn)
    _STAND.pop(r['id'], None)
    _FOUT.pop(r['id'], None)
    c.L(f"DrayTek '{r['name']}' van {r['companyName']} uit de app gehaald (op de router is niets gewijzigd).")
    return {'ok': True}


@api('dt.vertrouw')
def dt_vertrouw(c: Ctx, b: dict) -> dict:
    """Na vervangen of een firmware-update kan de router een andere sleutel hebben. Alleen na controle door de directie; het wachtwoord
    wordt opnieuw ingevuld, zodat een bewaard wachtwoord nooit naar een onbekend apparaat gaat."""
    _zet_auth(c)
    _eis_directie(c)
    r = _r(b.get('id'), True)
    ww = str(b.get('password') or '')
    if not ww:
        raise ApiFout('Vul het wachtwoord van de router opnieuw in.')
    uit, vinger = CLI.opdrachten(r['host'], r['ssh'], r['user'], ww, [CLI.LEES['versie']])
    v = CLI.versie_lees(uit[0])
    if not v['model']:
        raise ApiFout('Dit lijkt geen DrayTek-router.')
    try:
        web = WEB.certificaat(r['host'], r['web'])
    except ApiFout:
        web = ''
    _zet(r['id'], pinSsh=vinger, pinWeb=web, pw=_fernet().encrypt(ww.encode()).decode())
    _FOUT.pop(r['id'], None)
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: opnieuw vertrouwd ({v['model']}).")
    _lees_achter(r)
    return {'ok': True}


# ---------------------------------------------------------------- IP aan MAC binden
def _ip(v) -> str:
    try:
        return str(ipaddress.IPv4Address(str(v or '').strip()))
    except ValueError as e:
        raise ApiFout(f"'{v}' is geen geldig IP-adres.") from e


def _mac(v) -> str:
    h = CLI.mac(v)
    if len(h) != 12 or h in ('000000000000', 'FFFFFFFFFFFF'):
        raise ApiFout(f"'{v}' is geen geldig MAC-adres.")
    return '-'.join(h[i:i + 2] for i in range(0, 12, 2)).lower()


def _bind_doen(r: dict, regels: list[str], stand: str = '') -> dict:
    """Uitvoeren, in het vaste geheugen zetten en nalezen wat er echt staat. stand: die moet de router daarna melden."""
    with _Bezig(r['id'], 'binden', 'IP aan MAC vastleggen...', 20):
        uit = _ssh(r, [*regels, 'sys commit', CLI.LEES['bind']])
        if any(CLI.onbekend(x) for x in uit[:len(regels)]) or CLI.onbekend(uit[-1]):
            raise ApiFout('Deze router kent de opdracht voor IP aan MAC binden niet. Doe het via de beheerpagina (LAN > Bind IP to MAC).')
        if not re.search(r'bind\s*mac', uit[-1], re.I):   # verbinding weg of te traag: een lege lijst is hier geen bewijs dat het gelukt is
            raise ApiFout('De router gaf de lijst na de wijziging niet terug. Het is niet zeker of het is gelukt: lees de router opnieuw uit en controleer het.')
        bind = CLI.bind_lees(uit[-1])
    mis = stand and ((re.search(r'turned\s+(ON|OFF)', uit[-1], re.I) and bind['on'] != (stand != 'uit')) or
                     (re.search(r'strict[^\n]{0,40}\b(ON|OFF)\b', uit[-1], re.I) and bind['strict'] != (stand == 'strikt')))
    st = _STAND.get(r['id'])
    if st:
        st['bind'] = bind
        _zet(r['id'], sum=_samenvatting(st) | {'ts': st['ts'], 'at': st['at']})
    if mis:
        raise ApiFout(f"De router heeft de stand niet overgenomen: IP aan MAC binden staat nu op {'strikt' if bind['strict'] else 'aan' if bind['on'] else 'uit'}.")
    return bind


@api('dt.bind')
def dt_bind(c: Ctx, b: dict) -> dict:
    """{id, items: [{ip, mac, comment}]}"""
    _zet_auth(c)
    r = _r(b.get('id'))
    items = [(_ip(x.get('ip')), _mac(x.get('mac')), re.sub(r'[^A-Za-z0-9_-]+', '-', str(x.get('comment') or '')).strip('-')[:15]) for x in (b.get('items') or [])[:100]]
    if not items:
        raise ApiFout('Kies minstens een apparaat.')
    if len({i for i, _, _ in items}) != len(items):
        raise ApiFout('Hetzelfde IP-adres staat er dubbel in.')
    nu = {x['ip']: x for x in ((_STAND.get(r['id']) or {}).get('bind') or {}).get('items') or []}
    for ip, m, _ in items:
        if ip in nu and CLI.mac(nu[ip]['mac']) != CLI.mac(m):
            raise ApiFout(f"{ip} is al vastgelegd voor {nu[ip]['mac']}. Haal die koppeling eerst weg.")
    bind = _bind_doen(r, [f'ip bindmac add {ip} {m} {k}'.strip() for ip, m, k in items])
    er = {(x['ip'], CLI.mac(x['mac'])) for x in bind['items']}
    mis = [ip for ip, m, _ in items if (ip, CLI.mac(m)) not in er]
    goed = [ip for ip, _, _ in items if ip not in mis]
    if goed:
        c.L(f"DrayTek '{r['name']}' van {r['companyName']}: IP aan MAC gebonden: {', '.join(goed)}.")
    if mis:
        raise ApiFout(f"De router heeft {', '.join(mis)} niet vastgelegd{' (de rest wel)' if goed else ''}.")
    return {'bind': bind}


@api('dt.bind.weg')
def dt_bind_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    r = _r(b.get('id'))
    ips = [_ip(x) for x in (b.get('ips') or [])[:100]]
    if not ips:
        raise ApiFout('Kies minstens een koppeling.')
    bind = _bind_doen(r, [f'ip bindmac del {ip}' for ip in ips])
    over = [x['ip'] for x in bind['items'] if x['ip'] in ips]
    if over:
        raise ApiFout(f"De router heeft {', '.join(over)} niet weggehaald.")
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: koppeling IP aan MAC weggehaald: {', '.join(ips)}.")
    return {'bind': bind}


@api('dt.bind.stand')
def dt_bind_stand(c: Ctx, b: dict) -> dict:
    """{id, stand: aan|uit|strikt, akkoord}. Strikt = alleen gebonden apparaten krijgen netwerk."""
    _zet_auth(c)
    r = _r(b.get('id'))
    regels = {'aan': ['ip bindmac strict_off', 'ip bindmac on'], 'uit': ['ip bindmac strict_off', 'ip bindmac off'], 'strikt': ['ip bindmac on', 'ip bindmac strict_on']}.get(b.get('stand'))
    if not regels:
        raise ApiFout('Onbekende stand.')
    if b['stand'] == 'strikt':
        with _Bezig(r['id'], 'lezen', 'Apparaten controleren...', 20):
            st = _lees(r)   # vers: wie zou er nu zonder netwerk komen?
        er = {(x['ip'], CLI.mac(x['mac'])) for x in (st.get('bind') or {}).get('items') or []}
        los = [f"{x['ip']} {x['host']}".strip() for x in st['clients'] if (x['ip'], CLI.mac(x['mac'])) not in er]
        if not er:
            raise ApiFout('Er is nog geen enkel apparaat gebonden. Met strikt zou niemand meer netwerk hebben.')
        if los and not b.get('akkoord'):
            return {'los': los}
    bind = _bind_doen(r, regels, b['stand'])
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: IP aan MAC binden staat op {b['stand']}.")
    return {'bind': bind}


# ---------------------------------------------------------------- back-up
def _backup(r: dict) -> str:
    """Alleen aanroepen binnen _Bezig."""
    from .h_declaratie import _upload
    data = WEB.backup(r, _ww(r))
    if len(data) < 500 or data[:200].lstrip().lower().startswith((b'<html', b'<!doctype')):
        raise ApiFout('De router gaf geen geldige back-up terug.')
    naam = f"config-{datetime.now():%Y%m%d-%H%M}.cfg"
    g, site = _sp()
    _upload(g, site, f"{MAP}/{r['id']}/backups/{naam}.bin", _fernet().encrypt(data))
    _zet(r['id'], backupAt=datetime.now().strftime('%d-%m-%Y %H:%M'), backupTs=time.time())
    return naam


@api('dt.backup')
def dt_backup(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    r = _r(b.get('id'))
    with _Bezig(r['id'], 'backup', 'Back-up maken...'):
        naam = _backup(r)
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: back-up gemaakt ({naam}).")
    return {'name': naam}


@api('dt.backups')
def dt_backups(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    r = _r(b.get('id'))
    g, site = _sp()
    try:
        x = g.get(f"/sites/{site}/drive/root:/{quote(f'{MAP}/{r['id']}/backups')}:/children?$select=name,size,createdDateTime&$top=200")
    except ApiFout as e:
        if e.status == 404:
            return {'items': []}
        raise
    return {'items': sorted(({'name': i['name'][:-4], 'size': i.get('size'), 'at': i.get('createdDateTime')} for i in x.get('value') or [] if i['name'].endswith('.bin')), key=lambda i: i['name'], reverse=True)}


@api('dt.backup.download')
def dt_backup_download(c: Ctx, b: dict) -> dict:
    """Naar Downloads; bevat wachtwoorden van de router en VPN, daarom alleen de directie."""
    from .clients import GB
    _zet_auth(c)
    _eis_directie(c)
    r = _r(b.get('id'))
    naam = str(b.get('name') or '')
    if not re.fullmatch(r'config-\d{8}-\d{4}\.cfg', naam):
        raise ApiFout('Ongeldige naam.')
    g, site = _sp()
    try:
        x = g.s.get(f"{GB}/sites/{site}/drive/root:/{quote(f'{MAP}/{r['id']}/backups/{naam}.bin')}:/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=60)
    except requests.RequestException as e:
        raise ApiFout('SharePoint is niet bereikbaar; de back-up is niet opgehaald. Probeer het opnieuw.') from e
    if x.status_code >= 400:
        raise ApiFout(f'De back-up is niet op te halen uit SharePoint ({x.status_code}).')
    try:
        data = _fernet().decrypt(x.content)
    except InvalidToken as e:
        raise ApiFout('De back-up kon niet worden ontsleuteld.') from e
    map_ = Path.home() / 'Downloads'
    doel = (map_ if map_.is_dir() else Path.home()) / f"{re.sub(r'[^A-Za-z0-9 ._-]', '', r['companyName'] + ' ' + r['name'])[:60].strip() or 'DrayTek'} {naam}"
    doel.write_bytes(data)
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: back-up {naam} opgeslagen in Downloads.")
    return {'name': doel.name}


@api('dt.web')
def dt_web(c: Ctx, b: dict) -> dict:
    """Beheerpagina in de browser (adres uit de opgeslagen gegevens, nooit uit de aanroep)."""
    r = _r(b.get('id'))
    url = f"https://{r['host']}:{r['web']}/"
    if _STAAT.get('mock') is None:
        webbrowser.open(url)
    return {'url': url}


# ---------------------------------------------------------------- herstarten en firmware
def _wacht_terug(r: dict, meld) -> dict:
    """Wacht tot de router echt opnieuw is opgestart en geeft de nieuwe stand."""
    meld('Router start opnieuw op...')
    time.sleep(OVER * 2)
    eind, fout = time.time() + TERUG, ''
    while time.time() < eind:
        if CLI.bereikbaar(r['host'], r['ssh']):
            try:
                return _lees(r)
            except CLI.SleutelAnders:
                raise
            except ApiFout as e:
                fout = str(e)
        time.sleep(OVER)
    raise ApiFout(f'De router is na {TERUG // 60} minuten nog niet terug. Controleer hem ter plaatse of bel de klant. {fout}'.strip())


def _herstart(r: dict, meld) -> str:
    v = (r.get('sum') or {}).get('version') or CLI.versie_lees(_ssh(r, [CLI.LEES['versie']])[0])['version']
    meld('Herstarten...')
    try:
        _ssh(r, [CLI.herstart_opdracht(v)], 6)
    except CLI.SleutelAnders:
        raise
    except ApiFout as e:
        if 'viel weg' not in str(e):   # wegvallen hoort bij een herstart
            raise
    st = _wacht_terug(r, meld)
    if st.get('uptime') is not None and st['uptime'] > TERUG + OVER * 4:
        raise ApiFout('De router reageert, maar is niet opnieuw gestart.')
    return 'Opnieuw gestart en weer bereikbaar.'


def _firmware(r: dict, meld, ver_ok: bool = False) -> str:
    """Lezen, het juiste .all-bestand ophalen en controleren, back-up, installeren, nalezen. Tot aan het versturen verandert er niets."""
    meld('Router uitlezen...')
    voor = _lees(r)
    fw = FW.stand(voor['model'], voor['version'])
    if fw['state'] == 'ok':
        return f"Had al de nieuwste firmware ({voor['version']})."
    if fw['state'] == 'onbekend':
        raise ApiFout('Voor dit model staat geen firmware in de lijst van DrayTek.')
    if fw['state'] == 'ver' and not ver_ok:
        raise ApiFout(f"Van {voor['version']} naar {fw['latest']} is een grote stap. Doe deze update overdag en onder toezicht (Nu bijwerken).")
    meld(f"Firmware {fw['latest']} ophalen bij draytek.nl...")
    f = FW.haal(voor['model'], voor['version'])
    meld('Back-up van de instellingen maken...')
    _backup(r)
    meld('Firmware installeren...')
    WEB.firmware(r, _ww(r), f, meld)
    try:
        na = _wacht_terug(r, meld)
    except CLI.SleutelAnders as e:
        raise ApiFout('De firmware is verstuurd en de router is terug, maar met een andere sleutel. Kies Opnieuw vertrouwen om de uitkomst te controleren.') from e
    if FW.versie(na['version']) != FW.versie(f['version']):
        raise ApiFout(f"De router draait nog op {na['version']}. De update is niet doorgevoerd.")
    weg = [f"WAN{w['n']}" for w in voor['wans'] if w['up'] and not any(x['n'] == w['n'] and x['up'] for x in na['wans'])]
    _wijzig(lambda d: d['modellen'].__setitem__(f['series'], datetime.now().strftime('%d-%m-%Y')))
    _zet(r['id'], fwAt=datetime.now().strftime('%d-%m-%Y %H:%M'), fwVan=voor['version'])
    return f"Bijgewerkt van {voor['version']} naar {na['version']}." + (f" Let op: {', '.join(weg)} had voor de update verbinding en nu niet." if weg else '')


def _uitvoeren(t: dict) -> None:
    """Een taak die deze app heeft geclaimd uitvoeren en de uitkomst vastleggen."""
    try:
        r = _r(t['router'])
        with _Bezig(r['id'], t['soort'], 'Voorbereiden...', 60) as z:
            tekst = _firmware(r, z.meld, bool(t.get('ver'))) if t['soort'] == 'firmware' else _herstart(r, z.meld)
        uit = {'state': 'klaar', 'text': tekst}
    except Exception as e:  # noqa: BLE001
        uit = {'state': 'fout', 'text': str(e)[:400] or type(e).__name__}
    log.info('DrayTek %s: %s: %s', t['soort'], uit['state'], uit['text'][:200])
    try:
        _zet_taak(t['id'], **uit, endAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
    except Exception as e:  # noqa: BLE001
        log.warning('DrayTek-uitkomst bewaren: %s', str(e)[:160])


def _claim(t: dict) -> bool:
    merk = secrets.token_hex(6)

    def fn(d):
        x = next((x for x in d['taken'] if x['id'] == t['id']), None)
        if not x or x['state'] != 'gepland':
            return False
        x.update(state='bezig', claim=merk, begin=time.time(), text='')
        return True
    if not _wijzig(fn):
        return False
    time.sleep(CLAIM)   # twee apps tegelijk: wie het laatst schreef, voert uit
    return any(x['id'] == t['id'] and x.get('claim') == merk for x in _doc(True)['taken'])


def _moment(v) -> float:
    try:
        t = datetime.strptime(str(v), '%Y-%m-%d %H:%M')
    except ValueError as e:
        raise ApiFout('Ongeldige datum of tijd.') from e
    if t < datetime.now() - timedelta(minutes=2) or t > datetime.now() + timedelta(days=90):
        raise ApiFout('Kies een moment tussen nu en over 90 dagen.')
    return t.timestamp()


def _kan_firmware(r: dict, d: dict, plannen: bool) -> str:
    """Leeg = kan; anders waarom niet."""
    s = r.get('sum') or {}
    if not s:
        return 'Nog niet uitgelezen.'
    fw = FW.stand(s['model'], s['version'])
    serie = FW.model(s['model'])[0]
    if fw['state'] == 'ok':
        return 'Heeft al de nieuwste firmware.'
    if fw['state'] == 'onbekend':
        return 'Geen firmware voor dit model in de lijst van DrayTek.'
    if s['version'].startswith('5.'):
        return 'DrayTek levert voor dit model geen .all-bestand. Werk hem bij via de beheerpagina.'
    if not r.get('pinWeb'):
        return 'De beheerpagina (https) was bij het toevoegen niet bereikbaar. Controleer de webpoort bij Gegevens wijzigen.'
    if plannen and fw['state'] == 'ver':
        return 'Loopt te ver achter om onbewaakt te doen. Kies Nu bijwerken.'
    if plannen and serie not in d['modellen']:
        return f'Nog nooit via de app gedaan bij een Vigor {serie}. Doe de eerste keer onder toezicht (Nu bijwerken); daarna kun je dit model plannen.'
    return ''


@api('dt.firmware.vooraf')
def dt_firmware_vooraf(c: Ctx, b: dict) -> dict:
    """{ids}: per router wat er gaat gebeuren. Leest alleen de lijst en het bestand bij draytek.nl, niets op de router."""
    _zet_auth(c)
    d, uit = _doc(), []
    for rid in (b.get('ids') or [])[:50]:
        r = _r(rid)
        s = r.get('sum') or {}
        x = {'id': r['id'], 'name': f"{r['companyName']} - {r['name']}", 'model': s.get('model') or '', 'van': s.get('version') or '', 'nu': _kan_firmware(r, d, False), 'plan': _kan_firmware(r, d, True)}
        if not x['nu']:
            fw = FW.stand(s['model'], s['version'])
            x.update(ver=fw['state'] == 'ver', notes=fw['notes'], date=fw['date'])
            try:
                f = FW.kies(s['model'], s['version'])
                x.update(naar=f['version'], file=f['file'])
            except ApiFout as e:
                x['nu'] = x['plan'] = str(e)
        uit.append(x)
    return {'items': uit}


@api('dt.taak')
def dt_taak(c: Ctx, b: dict) -> dict:
    """{ids, soort: firmware|herstart, at: 'JJJJ-MM-DD uu:mm' of leeg voor nu, ver: akkoord met een grote stap}"""
    _zet_auth(c)
    start(c.staat)
    soort, nu = b.get('soort'), not b.get('at')
    ids = list(dict.fromkeys(str(x) for x in (b.get('ids') or [])[:50]))
    if soort not in ('firmware', 'herstart') or not ids:
        raise ApiFout('Kies minstens een router.')
    if soort == 'firmware' and nu and len(ids) > 1:
        raise ApiFout('Firmware nu bijwerken gaat per router, zodat je erbij kunt blijven. Plannen kan wel met meerdere tegelijk.')
    at, d = time.time() if nu else _moment(b['at']), _doc(True)
    rs = [_r(i) for i in ids]
    for r in rs:
        why = _kan_firmware(r, d, not nu) if soort == 'firmware' else ''
        if why:
            raise ApiFout(f"{r['companyName']} - {r['name']}: {why}")
        if soort == 'firmware' and nu and FW.stand(r['sum']['model'], r['sum']['version'])['state'] == 'ver' and not b.get('ver'):
            raise ApiFout('Deze router loopt meer dan een versie achter. Bevestig eerst dat je de versienotities hebt gelezen.')
        if any(t['router'] == r['id'] and t['state'] == 'bezig' for t in d['taken']):
            raise ApiFout(f"{r['companyName']} - {r['name']}: er loopt al een taak.")
    nieuw = [{'id': secrets.token_hex(6), 'router': r['id'], 'soort': soort, 'at': at + i * 60 * (not nu), 'state': 'gepland', 'by': _wie(c), 'text': '', 'ver': bool(b.get('ver'))} for i, r in enumerate(rs)]

    def fn(doc):
        # een nieuwe planning vervangt de oude van dezelfde soort; uitkomsten blijven 90 dagen staan
        doc['taken'] = [t for t in doc['taken'] if not (t['state'] == 'gepland' and t['soort'] == soort and t['router'] in ids) and t['at'] > time.time() - 90 * 86400] + nieuw
    _wijzig(fn)
    wat = 'firmware-update' if soort == 'firmware' else 'herstart'
    for r in rs:
        c.L(f"DrayTek '{r['name']}' van {r['companyName']}: {wat} {'gestart' if nu else 'gepland op ' + datetime.fromtimestamp(at).strftime('%d-%m-%Y %H:%M')}.")
    if nu:
        def run():
            for t in nieuw:
                if _claim(t):
                    _uitvoeren(t)
        threading.Thread(target=run, daemon=True, name='dt-taak').start()
    return {'tasks': [t['id'] for t in nieuw]}


@api('dt.taak.weg')
def dt_taak_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)

    def fn(d):
        t = next((x for x in d['taken'] if x['id'] == str(b.get('id') or '')), None)
        if not t:
            raise ApiFout('Deze taak bestaat niet meer.')
        if t['state'] == 'bezig':
            raise ApiFout('Deze taak loopt al en kan niet meer worden gestopt.')
        if b.get('gezien') and t['state'] == 'fout':   # D11: gezien: blijft in de geschiedenis (Uitgevoerd), niet meer bovenaan
            t['seen'] = True
            return t
        d['taken'].remove(t)
        return t
    t = _wijzig(fn)
    if t['state'] == 'gepland':
        r = _r(t['router'])
        c.L(f"DrayTek '{r['name']}' van {r['companyName']}: geplande taak vervallen.")
    return {'ok': True}


# ---------------------------------------------------------------- aan vervanging toe: offerteaanvraag bij sales
AUTO = {'name': 'Justdata beheer (automatisch)', 'mail': '', 'id': None}
_OUD_BEZIG = threading.Lock()


def _oud_vooraf() -> None:
    """Levensduur en lekken op de achtergrond ophalen, zodat het scherm nooit op DrayTek of NVD wacht."""
    if not _OUD_BEZIG.acquire(blocking=False):
        return

    def run():
        try:
            for s in {((r.get('sum') or {}).get('model'), (r.get('sum') or {}).get('version')) for r in _doc()['routers']}:
                if all(s):
                    OUD.oordeel(*s, FW.stand(*s))
        except Exception as e:  # noqa: BLE001
            log.info('DrayTek-levensduur: %s', str(e)[:160])
        finally:
            _OUD_BEZIG.release()
    threading.Thread(target=run, daemon=True, name='dt-oud').start()


def _aanvraagtekst(rs: list[dict], oordelen: dict) -> tuple[str, str]:
    """(titel, omschrijving) voor sales, in gewone taal en met alles wat nodig is voor een passende offerte."""
    een = len(rs) == 1
    modellen = ', '.join(sorted({(r.get('sum') or {}).get('model') or 'DrayTek' for r in rs}))
    titel = f"{'Router' if een else f'{len(rs)} routers'} vervangen: {modellen}" + (f" ({rs[0]['name']})" if een else '')
    t = [f"De klant heeft {'een DrayTek-router' if een else f'{len(rs)} DrayTek-routers'} waarvoor geen verdere beveiligingsupdates meer komen. Bijwerken helpt niet meer: de laatste firmware staat er al op. "
         f"Graag een offerte voor {'een vervangende router' if een else 'vervangende routers'}, inclusief installatie."]
    for r in rs:
        s, v = r.get('sum') or {}, oordelen[r['id']]
        wans = [w for w in s.get('wans') or [] if w.get('enabled')]
        t += ['', f"{r['name']}: {s.get('model')}", f"- Firmware nu: {s.get('version')} (dit is de laatste versie)."]
        t += [f'- {x}' for x in v['redenen']]
        if v['nieuw']:
            t.append(f"- Opvolger volgens DrayTek: {v['nieuw']}.")
        if wans:
            t.append(f"- Internet: {len(wans)} aansluiting{'en' if len(wans) > 1 else ''} in gebruik ({', '.join(str(w.get('line') or 'WAN' + str(w.get('n'))) for w in wans)}).")
        if s.get('clients'):
            t.append(f"- Ongeveer {s['clients']} apparaten op het netwerk.")
        if re.search(r'(n|ac|ax)(plus|\+)?$', FW.model(s.get('model'))[1], re.I):
            t.append('- Deze router heeft ingebouwde wifi. Ga na of de nieuwe router ook wifi moet hebben, of dat er aparte accesspoints zijn.')
    t += ['', f"Voor de offerte: {'de nieuwe router' if een else 'de nieuwe routers'}, en arbeid voor het overzetten van de instellingen (internet, VPN, vaste IP-adressen en poorten), plaatsen en testen buiten kantooruren, en het veilig wissen van de oude apparatuur."]
    bron = sorted({b for r in rs for b in oordelen[r['id']]['bronnen']})
    if bron:
        t += ['', 'Bronnen: ' + ' , '.join(bron)]
    return titel[:150], '\n'.join(t)[:4000]


def _bestaande_aanvraag(OA, rs: list[dict]) -> dict | None:
    """Heeft een collega voor deze klant al een lopende aanvraag voor (een van) deze routers? Dan geen tweede."""
    zoek = re.compile('|'.join(['draytek', 'router'] + [re.escape(FW.model((r.get('sum') or {}).get('model'))[0]) for r in rs if (r.get('sum') or {}).get('model')]), re.I)
    return next((o for o in OA._stand(True) if o.get('status') in OA.OPEN and str(o.get('companyId')) == str(rs[0]['companyId']) and zoek.search(f"{o.get('title')} {o.get('need')}")), None)


def _offerte_maken(c, rs: list[dict], oordelen: dict, ik: dict) -> dict:
    """Een ticket en een offerteaanvraag voor een of meer routers van dezelfde klant. Elke stap wordt meteen onthouden: na een fout gaat hij verder
    waar hij was, zonder tweede ticket of tweede aanvraag."""
    from . import h_autotask as A, h_offerteaanvraag as OA
    from .h_servicedesk import SOORTEN
    titel, wat = _aanvraagtekst(rs, oordelen)
    nu = datetime.now().strftime('%d-%m-%Y %H:%M')
    o = _bestaande_aanvraag(OA, rs)
    fout = ''
    if not o:
        at = A._at()
        half = next((r['offerte'] for r in rs if (r.get('offerte') or {}).get('ticketId') and not r['offerte'].get('nr')), None)
        if half:
            t = {'id': half['ticketId'], 'number': half.get('ticketNumber') or ''}
        else:
            inst = A._instellingen()
            t = A._nieuw_ticket(at, int(rs[0]['companyId']), titel, wat, ik, inst, zelf=False)
            for r in rs:
                _zet(r['id'], offerte={'ticketId': t['id'], 'ticketNumber': t['number'], 'at': nu})
            try:
                soort = next((p['value'] for p in at.picklists('Tickets').get('ticketType', []) if re.search(SOORTEN['service'], str(p.get('label') or ''), re.I)), None)
                if soort is not None:
                    at.req('PATCH', 'Tickets', {'id': t['id'], 'ticketType': soort})
                from .h_wachten import wacht
                wacht(at, t['id'], 'collega', 'sales maakt een offerte voor een nieuwe router', ik, inst)   # niet in de triage van de eerste lijn
            except ApiFout as e:
                log.info('Ticket %s voor een routervervanging op wachten zetten: %s', t['number'], e)
        o = {'id': secrets.token_hex(5), 'at': OA._nu(), 'title': titel, 'need': wat, 'subjects': ['product', 'arbeid'], 'wanted': '', 'contactId': None, 'contactName': '',
             'ticketId': t['id'], 'ticketNumber': t['number'], 'ticketTitle': titel, 'companyId': rs[0]['companyId'], 'company': rs[0]['companyName']}
        fout = OA.vastleggen(c, o, ik, f"{'Een router' if len(rs) == 1 else 'Meer routers'} van {rs[0]['companyName']} {'kan' if len(rs) == 1 else 'kunnen'} niet verder worden bijgewerkt en {'is' if len(rs) == 1 else 'zijn'} aan vervanging toe.")
    for r in rs:
        _zet(r['id'], offerte={'id': o['id'], 'nr': o['nr'], 'ticketId': o.get('ticketId'), 'ticketNumber': o.get('ticketNumber') or '', 'at': nu, 'model': (r.get('sum') or {}).get('model'),
                               'mailFout': fout, 'mailAt': time.time()})
    log.info('DrayTek: offerteaanvraag %s voor %d router(s)%s', o['nr'], len(rs), f' (mail: {fout})' if fout else '')
    return o


def _claim_offerte() -> bool:
    merk = secrets.token_hex(6)

    def fn(d):
        if time.time() - (d.get('offerteClaim') or {}).get('ts', 0) < 900:
            return False
        d['offerteClaim'] = {'merk': merk, 'ts': time.time()}
        return True
    if not _wijzig(fn):
        return False
    time.sleep(CLAIM)   # twee apps tegelijk: wie het laatst schreef, doet het
    return (_doc(True).get('offerteClaim') or {}).get('merk') == merk


def _vervangen() -> int:
    """Routers die aan vervanging toe zijn en nog geen aanvraag hebben: per klant een aanvraag. Een keer per router, ook na intrekken of afwijzen."""
    from types import SimpleNamespace
    from .rechten import is_justdata
    staat = _STAAT.get('staat')
    if staat is None or not is_justdata(staat):
        return 0
    c = SimpleNamespace(staat=staat)
    d = _doc()
    _mail_opnieuw(c, d)
    groep: dict = {}
    oordelen = {}
    for r in d['routers']:
        s = r.get('sum') or {}
        if (r.get('offerte') or {}).get('nr') and r['offerte'].get('model') in (None, s.get('model')):   # ander model = de router is vervangen
            continue
        if not s.get('model') or time.time() - (s.get('ts') or 0) > 14 * 86400 or r.get('companyId') in (None, ''):
            continue
        v = OUD.oordeel(s['model'], s.get('version') or '', FW.stand(s['model'], s.get('version') or ''))
        if v['nodig']:
            oordelen[r['id']] = v
            groep.setdefault(str(r['companyId']), []).append(r['id'])
    if not groep or not _claim_offerte():
        return 0
    n = 0
    for ids in groep.values():
        vers = [r for r in _doc(True)['routers'] if r['id'] in ids and not ((r.get('offerte') or {}).get('nr') and r['offerte'].get('model') in (None, (r.get('sum') or {}).get('model')))]
        if not vers:
            continue
        try:
            _offerte_maken(c, vers, oordelen, AUTO)
            n += 1
        except Exception as e:  # noqa: BLE001
            log.info('DrayTek-offerteaanvraag: %s', str(e)[:200], exc_info=not isinstance(e, ApiFout))
    _wijzig(lambda x: x.pop('offerteClaim', None) and None)
    return n


def _mail_opnieuw(c, d: dict) -> None:
    """De aanvraag staat er, maar de mail aan sales lukte niet: elke zes uur opnieuw, zolang sales hem nog niet heeft opgepakt."""
    from . import h_offerteaanvraag as OA
    gehad = set()
    for r in d['routers']:
        o = r.get('offerte') or {}
        if not o.get('mailFout') or o['nr'] in gehad or time.time() - (o.get('mailAt') or 0) < 6 * 3600:
            continue
        gehad.add(o['nr'])
        zelfde = [x['id'] for x in d['routers'] if (x.get('offerte') or {}).get('nr') == o['nr']]
        for i in zelfde:
            _zet(i, offerte={**o, 'mailAt': time.time()})
        a = next((x for x in OA._stand() if x['id'] == o.get('id')), None)
        fout = OA.mail_sales(c, a, f"Een router van {a.get('company')} is aan vervanging toe.") if a and a['status'] == 'aangevraagd' else ''
        for i in zelfde:
            _zet(i, offerte={**o, 'mailAt': time.time(), 'mailFout': fout})


@api('dt.offerte')
def dt_offerte(c: Ctx, b: dict) -> dict:
    """{id}: met de hand een offerte voor een nieuwe router aanvragen, ook als hij nog net niet aan vervanging toe is."""
    _zet_auth(c)
    from . import h_offerteaanvraag as OA
    r = _r(b.get('id'), True)
    s = r.get('sum') or {}
    if not s.get('model'):
        raise ApiFout('Lees de router eerst uit: dan staan model en firmware in de aanvraag.')
    if (r.get('offerte') or {}).get('nr'):
        raise ApiFout(f"Voor deze router is al een offerte aangevraagd: {r['offerte']['nr']}.")
    fw = FW.stand(s['model'], s.get('version') or '')
    if fw['state'] in ('achter', 'ver'):
        raise ApiFout(f"Voor deze router is nog nieuwere firmware ({fw['latest']}). Werk hem eerst bij.")
    v = OUD.oordeel(s['model'], s.get('version') or '', fw)
    if not v['nodig']:
        v = {**v, 'redenen': ['Aangevraagd door een medewerker van Justdata.' + (f" DrayTek garandeert beveiligingsupdates tot {OUD.nl(v['eol'])}." if v['eol'] else '')]}
    if not _claim_offerte():
        raise ApiFout('Er wordt net een aanvraag gemaakt. Wacht een minuut en kijk of hij er al staat.')
    try:
        o = _offerte_maken(c, [_r(r['id'], True)], {r['id']: v}, OA._ik(c))
    finally:
        _wijzig(lambda x: x.pop('offerteClaim', None) and None)
    c.L(f"DrayTek '{r['name']}' van {r['companyName']}: offerte aangevraagd voor een nieuwe router ({o['nr']}).")
    return {'nr': o['nr'], 'ticketId': o.get('ticketId'), 'mailError': (_r(r['id'], True).get('offerte') or {}).get('mailFout') or ''}


# ---------------------------------------------------------------- planner
def _ronde() -> None:
    """Een keer kijken wat er moet gebeuren. Alleen routers die vanaf deze pc bereikbaar zijn."""
    nu = time.time()
    d = _doc(True)
    for t in d['taken']:
        if t['state'] == 'bezig' and nu - (t.get('begin') or nu) > VAST:
            _zet_taak(t['id'], state='fout', text='De app die hiermee bezig was, is gesloten. Lees de router opnieuw uit om te zien hoe hij ervoor staat.', endAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
        if t['state'] != 'gepland' or t['at'] > nu:
            continue
        if nu - t['at'] > VENSTER_UREN * 3600:   # gemist: zelfde tijd, eerstvolgende keer
            dagen = int((nu - t['at']) // 86400) + 1
            _zet_taak(t['id'], at=t['at'] + dagen * 86400, text='Vorige keer gemist: er stond geen app open op het netwerk van Justdata (kantoor of VPN).')
            continue
        r = next((x for x in d['routers'] if x['id'] == t['router']), None)
        if r and (t['soort'] != 'firmware' or WEB.VENSTER) and CLI.bereikbaar(r['host'], r['ssh']) and _claim(t):
            _uitvoeren(t)   # een voor een: nooit meerdere klanten tegelijk zonder internet
    for r in d['routers']:
        oud = nu - ((r.get('sum') or {}).get('ts') or 0) > LEES_ELKE and nu - (r.get('readTry') or 0) > LEES_ELKE / 4
        back = WEB.VENSTER and r.get('backupTs') and nu - r['backupTs'] > BACKUP_ELKE and nu - (r.get('backupTry') or 0) > 86400
        if not (oud or back) or r['id'] in _BEZIG or not CLI.bereikbaar(r['host'], r['ssh']):
            continue
        _zet(r['id'], **({'readTry': nu} if oud else {}), **({'backupTry': nu} if back else {}))
        try:
            with _Bezig(r['id'], 'lezen', 'Router uitlezen...'):
                if oud:
                    _lees(r)
                if back:
                    _backup(r)
        except Exception as e:  # noqa: BLE001
            log.info('DrayTek bijhouden: %s', str(e)[:160])


def start(staat) -> None:
    """Na inloggen of bij het openen van het scherm."""
    _STAAT['staat'] = staat
    if _STAAT.get('t') or _STAAT.get('mock'):
        return

    def lus():
        time.sleep(60)
        kijk = 0.0
        while True:
            try:
                if _STAAT.get('staat') is not None and _doc()['routers']:
                    with achtergrond():
                        _ronde()
                        if time.time() - kijk > 3600:
                            kijk = time.time()
                            _vervangen()
            except Exception as e:  # noqa: BLE001
                log.info('DrayTek-planner: %s', str(e)[:160])
            time.sleep(60)
    _STAAT['t'] = threading.Thread(target=lus, daemon=True, name='dt-planner')
    _STAAT['t'].start()


def vergeet() -> None:
    _STAND.clear()
    _FOUT.clear()
    _STAAT['staat'] = None


def melding() -> list[dict]:
    """Bel: routers met verouderde firmware, en geplande taken die mislukten."""
    d = _doc()
    namen = {r['id']: f"{r['companyName']} - {r['name']}" for r in d['routers']}
    uit = []
    achter = [(r, f) for r in d['routers'] if (r.get('sum') or {}).get('version') and (f := FW.stand(r['sum']['model'], r['sum']['version']))['state'] in ('achter', 'ver')
              and not any(t['router'] == r['id'] and t['soort'] == 'firmware' and t['state'] in ('gepland', 'bezig') for t in d['taken'])]
    if achter:
        sleutel = '-'.join(sorted(f"{r['id'][:4]}{f['latest']}" for r, f in achter))[:200]
        uit.append({'id': f'dt-fw-{sleutel}', 'kind': 'draytek', 'go': 'draytek', 'urgent': True, 'at': '', 'title': f"{len(achter)} DrayTek-router{'s' if len(achter) > 1 else ''} met verouderde firmware",
                    'text': f"{', '.join(namen[r['id']] for r, _ in achter[:3])}{' en meer' if len(achter) > 3 else ''} · bijwerken of inplannen"})
    weg = {}
    for r in d['routers']:
        o = r.get('offerte') or {}
        if o.get('nr') and time.time() - (o.get('mailAt') or 0) < 7 * 86400:
            weg.setdefault(o['nr'], []).append(namen[r['id']])
    for nr, wie in weg.items():
        uit.append({'id': f'dt-oud-{nr}', 'kind': 'draytek', 'go': 'draytek', 'urgent': False, 'at': '', 'title': f"DrayTek aan vervanging toe: offerte {nr} aangevraagd", 'text': ', '.join(wie[:3])})
    for t in d['taken']:
        if t['state'] == 'fout' and time.time() - t['at'] < 3 * 86400 and t['router'] in namen:
            uit.append({'id': f"dt-{t['id']}", 'kind': 'draytek', 'go': 'draytek', 'urgent': True, 'at': '', 'title': f"DrayTek {namen[t['router']]}: {'firmware' if t['soort'] == 'firmware' else 'herstart'} niet gelukt", 'text': t['text'][:160]})
    return uit
