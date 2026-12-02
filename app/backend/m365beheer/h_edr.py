"""Datto EDR (voorheen Infocyte): meldingen (alerts) bekijken en afhandelen, en respons-acties op apparaten (isoleren,
isolatie opheffen en de andere respons-extensies van de eigen EDR-omgeving). Startscherm > Bewaking > Datto EDR; iedereen met
een Justdata-login (L1 en L2) ziet alles en mag alle acties doen. Koppelen (instance-URL + API-token) alleen de app-beheerder,
gedeeld via de verborgen SharePoint-lijst ('datto-edr').

API (geen openbare officiële documentatie; afgeleid van de InfocyteHUNTAPI-module en een open-source client):
- basis https://<omgeving>.infocyte.com, alles onder /api/, header `Authorization: <token>` (zonder 'Bearer').
- LoopBack-filters: GET /api/Alerts?filter={"where":{...},"order":"createdOn DESC","limit":..,"skip":..}; /api/Alertsarchive
  (ouder dan 30 dagen), /api/Agents, /api/extensions, /api/Addresses, /api/usertasks/{id}, /api/Version.
- Respons-acties: POST /api/targets/scan {target, targetGroup:{id}, options:{..., extensions:[{id, args, order}]}} met de
  extensie (bijv. 'Host Isolation' / 'Host Isolation Restore').
- Een melding afhandelen (archiveren) is niet gedocumenteerd: de app probeert de varianten in `_ARCHIVEER` en onthoudt de
  werkende; welke paden de omgeving kent staat in het logboek ('Datto EDR swagger: ...').
NIET getest met een echte Datto EDR-omgeving: veldnamen worden bij de eerste opvraging gelogd ('Datto EDR-alert: velden').

Koppeling met Datto RMM: op computernaam (hostname, hoofdletterongevoelig). Vanuit een melding naar het apparaat in Datto RMM
(meekijken, componenten, bedrijf) en vanuit Datto RMM naar de meldingen/isolatie in EDR (`edr.apparaat`).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')
_S = requests.Session()
_CACHE: dict = {}
_GELOGD: set = set()
_WERKT: dict = {}          # werkende variant per soort (bijv. archiveren)
_lock = threading.Lock()
ISOLEER = 'Host Isolation'
HERSTEL = 'Host Isolation Restore'
ERNST = ['critical', 'high', 'medium', 'low', 'info']
ERNST_NL = {'critical': 'Kritiek', 'severe': 'Kritiek', 'high': 'Hoog', 'medium': 'Middel', 'low': 'Laag', 'info': 'Info', 'informational': 'Info'}


# ---------------------------------------------------------------- koppeling
def _sleutels() -> dict | None:
    w = GEDEELD.lees_raw('datto-edr', 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if d and d.get('url') and d.get('token') else None


def _url(u: str) -> str:
    u = str(u or '').strip().rstrip('/')
    u = re.sub(r'/(api|explorer)(/.*)?$', '', u, flags=re.I)
    if not u.startswith('http'):
        u = 'https://' + u
    if not re.fullmatch(r'https://[a-z0-9.-]+\.[a-z]{2,}', u, re.I):
        raise ApiFout('Vul de adresbalk van je Datto EDR-omgeving in, bijvoorbeeld https://jouwbedrijf.infocyte.com.')
    return u


def _req(methode: str, pad: str, sl: dict | None = None, params: dict | None = None, body=None, timeout: float = 60, pogingen: int = 3):
    sl = sl or _sleutels()
    if not sl:
        raise ApiFout('Datto EDR is nog niet gekoppeld (Instellingen > Datto EDR).')
    for poging in range(pogingen):
        try:
            r = _S.request(methode, sl['url'] + pad, params=params, json=body, timeout=timeout,
                           headers={'Authorization': sl['token'], 'Accept': 'application/json'})
        except requests.RequestException as e:
            if poging < pogingen - 1:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'Datto EDR is niet bereikbaar ({str(e)[:120]}).') from e
        if r.status_code == 429 and poging < pogingen - 1:
            time.sleep(2 + poging * 2)
            continue
        break
    if r.status_code in (401, 403):
        raise ApiFout('Datto EDR weigert het API-token (verlopen, ingetrokken of te weinig rechten; een token geldt een jaar).', r.status_code)
    if r.status_code >= 400:
        raise ApiFout(f'Datto EDR {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _flt(**kw) -> dict:
    return {'filter': json.dumps({k: v for k, v in kw.items() if v is not None})}


def _log_velden(soort: str, d) -> None:
    if soort not in _GELOGD and isinstance(d, dict) and d:
        _GELOGD.add(soort)
        log.info('Datto EDR-%s: velden %s', soort, sorted(d.keys()))


def _swagger() -> set:
    """Welke API-paden de omgeving kent (1 uur onthouden); paden rond alerts/extensies worden één keer gelogd."""
    item = _CACHE.get('swagger')
    if item and time.time() - item[0] < 3600:
        return item[1]
    paden: set = set()
    try:
        sw = _req('GET', '/explorer/swagger.json')
        paden = set((sw or {}).get('paths') or {})
        if 'swagger' not in _GELOGD:
            _GELOGD.add('swagger')
            log.info('Datto EDR swagger: %d paden; alerts/isolatie: %s', len(paden),
                     sorted(p for p in paden if re.search(r'alert|isolat|suppress|comment|extension|scan', p, re.I))[:80])
    except ApiFout as e:
        log.info('Datto EDR swagger niet gelezen: %s', e)
    _CACHE['swagger'] = (time.time(), paden)
    return paden


@api('edr.status')
def edr_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    sl = _sleutels()
    return {'configured': bool(sl), 'url': sl['url'] if sl else '', 'admin': is_beheerder(c.staat)}


@api('edr.keys.set')
def edr_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    sl = {'url': _url(b.get('url')), 'token': str(b.get('token') or '').strip()}
    if len(sl['token']) < 20:
        raise ApiFout('Vul het API-token in (Datto EDR > profiel > Admin > Users & Tokens > API Tokens).')
    v = _req('GET', '/api/Version', sl)   # controleren voordat het wordt opgeslagen
    _req('GET', '/api/Alerts', sl, params=_flt(limit=1))
    GEDEELD.schrijf_raw('datto-edr', json.dumps(sl))
    vergeet()
    c.L('Datto EDR gekoppeld (gedeeld).')
    return {'configured': True, 'version': v if isinstance(v, (str, int, float)) else (v or {}).get('version', '')}


@api('edr.keys.delete')
def edr_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    GEDEELD.schrijf_raw('datto-edr', None)
    vergeet()
    return {'configured': False}


def vergeet() -> None:
    _CACHE.clear()
    _WERKT.clear()


# ---------------------------------------------------------------- vorm van meldingen en apparaten
def _v(d: dict, *namen, standaard=None):
    for n in namen:
        w = d.get(n) if '.' not in n else _diep(d, n)
        if w not in (None, ''):
            return w
    return standaard


def _diep(d: dict, pad: str):
    for deel in pad.split('.'):
        d = d.get(deel) if isinstance(d, dict) else None
    return d


def _ernst(a: dict) -> str:
    s = str(_v(a, 'severity', 'severityName', 'threatLevel', 'level', standaard='')).strip().lower()
    if s in ERNST_NL:
        return 'critical' if s == 'severe' else ('info' if s == 'informational' else s)
    try:   # getal (threatScore / severity 0-10 of 1-5)
        n = float(_v(a, 'threatScore', 'score', 'severity', standaard=0))
        return 'critical' if n >= 9 else 'high' if n >= 7 else 'medium' if n >= 4 else 'low' if n > 0 else 'info'
    except (TypeError, ValueError):
        return 'medium'


def _tijd(w) -> str:
    try:
        if isinstance(w, (int, float)):
            d = datetime.fromtimestamp(w / 1000 if w > 1e11 else w, tz=timezone.utc)
        else:
            d = datetime.fromisoformat(str(w).replace('Z', '+00:00'))
        return d.astimezone().strftime('%d-%m-%Y %H:%M')
    except (TypeError, ValueError, OSError):
        return str(w or '')[:16]


def _vorm_alert(a: dict) -> dict:
    host = str(_v(a, 'hostname', 'hostName', 'host', 'agentHostname', 'target.hostname', standaard='') or '')
    sev = _ernst(a)
    return {'id': str(_v(a, 'id', standaard='')), 'name': str(_v(a, 'name', 'threatName', 'title', 'ruleName', 'flagName', 'description', standaard='Melding')),
            'severity': sev, 'severityLabel': ERNST_NL.get(sev, sev), 'hostname': host,
            'org': str(_v(a, 'organizationName', 'organization.name', 'orgName', 'customerName', standaard='') or ''),
            'location': str(_v(a, 'locationName', 'location.name', 'targetGroupName', 'targetGroup.name', standaard='') or ''),
            'type': str(_v(a, 'type', 'alertType', 'objectType', 'category', standaard='') or ''),
            'path': str(_v(a, 'path', 'filePath', 'fileName', 'file.path', 'processPath', standaard='') or ''),
            'process': str(_v(a, 'processName', 'process', 'commandLine', 'commandline', standaard='') or ''),
            'user': str(_v(a, 'username', 'user', 'accountName', standaard='') or ''),
            'sha1': str(_v(a, 'sha1', 'fileRepId', 'hash', standaard='') or ''),
            'score': _v(a, 'threatScore', 'score', standaard=None),
            'flag': str(_v(a, 'flagName', 'flagname', standaard='') or ''),
            'created': _tijd(_v(a, 'createdOn', 'created', 'createdAt', 'timestamp')), 'createdRaw': str(_v(a, 'createdOn', 'created', 'createdAt', standaard='')),
            'archived': bool(_v(a, 'archived', standaard=False)), 'agentId': str(_v(a, 'agentId', 'hostId', 'targetId', standaard='') or ''),
            'locationId': str(_v(a, 'locationId', 'location.id', standaard='') or ''),
            'targetGroupId': str(_v(a, 'targetGroupId', 'targetId', standaard='') or ''),
            'description': str(_v(a, 'description', 'details', 'summary', standaard='') or '')[:4000]}


def _lic_soort(t: str) -> str | None:
    t = str(t or '').lower()
    if re.search(r'antivirus|\bav\b|datto ?av|\bepp\b|anti-virus', t):
        return 'av'
    if re.search(r'\bedr\b|detection|hunt|response|ransom|defender', t):
        return 'edr'
    return None


def lic_van(g: dict) -> dict:
    """Welke van de twee licenties (EDR en AV) een agent heeft: {'edr': True/False/None, 'av': ...}; None = niet af te leiden.
    Zoekt velden met 'licen' in de naam (ook in data/eppData), anders AV via dattoAvEnabled. De echte vorm wordt gelogd."""
    uit: dict = {'edr': None, 'av': None}
    gevonden = []

    def zoek(d, diepte=0):
        if not isinstance(d, dict) or diepte > 2:
            return
        for k, w in d.items():
            if re.search(r'licen', str(k), re.I):
                gevonden.append((k, w))
            elif isinstance(w, dict):
                zoek(w, diepte + 1)
    zoek(g)
    for k, w in gevonden:
        if isinstance(w, bool):   # bijv. edrLicensed / avLicense: true
            s = _lic_soort(k)
            if s:
                uit[s] = w
        elif isinstance(w, (list, tuple)):   # bijv. licenses: ['EDR', 'AV'] of [{type: 'EDR'}]
            namen = [str(x if not isinstance(x, dict) else _v(x, 'type', 'name', 'product', 'licenseType', 'application', standaard='')) for x in w]
            soorten = {_lic_soort(n) for n in namen} - {None}
            uit = {'edr': 'edr' in soorten, 'av': 'av' in soorten}
        elif isinstance(w, dict):   # bijv. licenses: {edr: true, av: false}
            for kk, ww in w.items():
                s = _lic_soort(kk)
                if s and isinstance(ww, (bool, int)):
                    uit[s] = bool(ww)
        elif isinstance(w, str) and w:   # bijv. license: 'EDR, AV' of 'Unlicensed'
            if re.search(r'unlicen|none|geen', w, re.I):
                uit = {'edr': False, 'av': False}
            else:
                soorten = {_lic_soort(x) for x in re.split(r'[,;/+&]| and ', w)} - {None}
                if soorten:
                    uit = {'edr': 'edr' in soorten, 'av': 'av' in soorten}
    if uit['av'] is None and isinstance(g.get('dattoAvEnabled'), bool):
        uit['av'] = g['dattoAvEnabled']
    # Echte omgeving (02-12-2026) heeft geen licentieveld op de agent: een 'authorized' agent verbruikt de EDR-licentie (Infocyte-model)
    if uit['edr'] is None and isinstance(g.get('authorized'), bool):
        uit['edr'] = g['authorized']
    if gevonden and 'licentie' not in _GELOGD:
        _GELOGD.add('licentie')
        log.info('Datto EDR-agent licentievelden: %s', [(k, str(w)[:120]) for k, w in gevonden][:6])
    return uit


def _vorm_agent(g: dict) -> dict:
    return {'id': str(_v(g, 'id', standaard='')), 'hostname': str(_v(g, 'hostname', 'hostName', 'name', standaard='') or ''),
            'licenses': lic_van(g),
            'ip': str(_v(g, 'ipstring', 'ip', 'ipAddress', standaard='') or ''), 'os': str(_v(g, 'osVersion', 'os', 'operatingSystem', standaard='') or ''),
            'active': bool(_v(g, 'active', standaard=True)), 'lastSeen': _tijd(_v(g, 'heartbeat', 'lastSeen', 'lastCheckIn', standaard='')),
            'isolated': bool(_v(g, 'isolated', 'isIsolated', 'networkIsolated', 'hostIsolated', standaard=False)),
            'version': str(_v(g, 'version', 'agentVersion', standaard='') or ''),
            'targetGroupId': str(_v(g, 'targetGroupId', 'targetId', standaard='') or ''),
            'locationId': str(_v(g, 'locationId', 'location.id', standaard='') or ''),
            'org': str(_v(g, 'organizationName', 'organization.name', standaard='') or ''),
            'location': str(_v(g, 'locationName', 'location.name', 'targetGroupName', standaard='') or '')}


def _alle(pad: str, where: dict | None, order: str | None, max_: int = 5000, timeout: float = 60, pogingen: int = 3) -> list[dict]:
    uit, skip, gezien = [], 0, set()
    while skip < max_:
        j = _req('GET', pad, params=_flt(where=where or None, order=order, limit=1000, skip=skip), timeout=timeout, pogingen=pogingen)
        rij = j if isinstance(j, list) else (j.get('data') or j.get('items') or []) if isinstance(j, dict) else []
        nieuw = [x for x in rij if not isinstance(x, dict) or x.get('id') is None or x['id'] not in gezien]
        if rij and not nieuw:   # de API negeert skip en geeft steeds dezelfde lijst: klaar
            break
        gezien |= {x['id'] for x in nieuw if isinstance(x, dict) and x.get('id') is not None}
        uit += nieuw
        if len(rij) < 1000:
            break
        skip += 1000
    return uit


def _alerts(archief: bool = False, vers: bool = False) -> list[dict]:
    sleutel = ('alerts', archief)
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < 45:
        return item[1]
    if archief:   # afgehandeld: de laatste 30 dagen gearchiveerd (actuele tabel)
        ruw = _alle('/api/Alerts', {'archived': True, 'createdOn': {'gte': (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()}}, 'createdOn DESC', 2000)
    else:
        ruw = _alle('/api/Alerts', {'archived': False}, 'createdOn DESC', 5000)
    if ruw:
        _log_velden('alert', ruw[0])
    uit = [_vorm_alert(a) for a in ruw]
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _agents(vers: bool = False) -> list[dict]:
    item = _CACHE.get('agents')
    if item and not vers and time.time() - item[0] < 300:
        return item[1]
    ruw = _alle('/api/Agents', None, None, 20000)
    if ruw:
        _log_velden('agent', ruw[0])
        if 'agent-lic' not in _GELOGD:   # één keer: hoe de licenties er in deze omgeving uitzien (geen namen, alleen tellingen en vorm)
            _GELOGD.add('agent-lic')
            tel = lambda k: {str(w): sum(1 for g in ruw if g.get(k) is w) for w in (True, False, None)}  # noqa: E731
            vorm = {k: (sorted(ruw[0][k].keys())[:30] if isinstance(ruw[0].get(k), dict) else type(ruw[0].get(k)).__name__) for k in ('data', 'eppData', 'rwdInfo')}
            log.info('Datto EDR-agents (%d): authorized %s, dattoAvEnabled %s; vorm %s', len(ruw), tel('authorized'), tel('dattoAvEnabled'), vorm)
    uit = [_vorm_agent(g) for g in ruw]
    _CACHE['agents'] = (time.time(), uit)
    return uit


def _locaties() -> dict:
    """id -> naam van de locaties (bij Justdata = de klanten, onder de standaard RMM-organisatie) en doelgroepen (10 min)."""
    item = _CACHE.get('loc')
    if item and time.time() - item[0] < 600:
        return item[1]
    uit: dict = {}
    for pad in ('/api/Locations', '/api/locations', '/api/targets'):
        try:
            r = _req('GET', pad, params=_flt(limit=1000))
        except ApiFout:
            continue
        r = r if isinstance(r, list) else (r.get('data') or [])
        if r:
            _log_velden(f'locatie {pad}', r[0])
        for x in r:
            if x.get('id') is not None and x.get('name'):
                uit.setdefault(str(x['id']), str(x['name']))
    _CACHE['loc'] = (time.time(), uit)
    return uit


def _klant(x: dict, rmm: dict | None, loc: dict) -> str:
    """De klant van een melding of apparaat: de EDR-locatie (zo werkt Justdata), anders de doelgroep, de Datto RMM-site of de organisatie."""
    return (x.get('location') or loc.get(x.get('locationId') or '') or loc.get(x.get('targetGroupId') or '') or (rmm or {}).get('site') or x.get('org') or 'Zonder klant')


def _host(n: str) -> str:
    return str(n or '').strip().lower().split('.')[0]   # 'PC01.domein.local' = 'pc01'


def _rmm_kaart() -> dict:
    """hostname -> Datto RMM-apparaat (uid, naam, site), leeg als Datto RMM niet gekoppeld is."""
    from . import h_rmm
    try:
        if not h_rmm._sleutels():
            return {}
        return {_host(d['name']): {'uid': d['uid'], 'name': d['name'], 'site': d['site'], 'siteUid': d['siteUid'], 'online': d['online']} for d in h_rmm._apparaten()}
    except ApiFout as e:
        log.info('Datto EDR: Datto RMM-apparaten niet opgehaald: %s', e)
        return {}


# ---------------------------------------------------------------- meldingen
@api('edr.alerts')
def edr_alerts(c: Ctx, b: dict) -> dict:
    """Open meldingen (of afgehandeld: archived), met tellers per ernst en klant en de koppeling naar het Datto RMM-apparaat."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'alerts': []}
    archief = bool(b.get('archived'))
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_a = ex.submit(_alerts, archief, bool(b.get('fresh')))
        f_g = ex.submit(lambda: _agents(False))
        f_r = ex.submit(_rmm_kaart)
        f_l = ex.submit(_locaties)
        lijst = f_a.result()
        loc = f_l.result()
        try:
            agents = f_g.result()
        except ApiFout as e:
            log.info('Datto EDR-agents: %s', e)
            agents = []
        rmm = f_r.result()
    per_host = {_host(g['hostname']): g for g in agents}
    uit = []
    for a in lijst:
        g = per_host.get(_host(a['hostname'])) or {}
        r = rmm.get(_host(a['hostname']))
        uit.append({**a, 'isolated': g.get('isolated', False), 'agentOnline': g.get('active'),
                    'org': _klant({**g, **{k: v for k, v in a.items() if v}}, r, loc), 'rmm': r})
    tel = {k: sum(1 for a in uit if a['severity'] == k) for k in ERNST}
    return {'configured': True, 'alerts': uit, 'counts': {**tel, 'total': len(uit), 'isolated': sum(1 for g in agents if g['isolated']),
                                                          'hosts': len({_host(a['hostname']) for a in uit})},
            'orgs': sorted({a['org'] for a in uit if a['org']}), 'at': datetime.now().strftime('%H:%M'), 'url': _sleutels()['url']}


def _zoek_alert(aid: str) -> dict | None:
    for archief in (False, True):
        a = next((x for x in _alerts(archief) if x['id'] == str(aid)), None)
        if a:
            return a
    try:
        ruw = _req('GET', f'/api/Alerts/{aid}')
        return _vorm_alert(ruw) if ruw else None
    except ApiFout:
        return None


def _tickets_bij(host: str, naam: str) -> list[dict]:
    """Open Autotask-tickets die bij deze melding horen (Datto EDR maakt die zelf aan): de computernaam staat in het onderwerp."""
    from . import h_autotask as A
    if not host or A._sleutel() is None:
        return []
    try:
        at = A._at()
        klaar = A._klaar(at, 'Tickets')
        f = [{'op': 'contains', 'field': 'title', 'value': host}] + [{'op': 'noteq', 'field': 'status', 'value': k} for k in sorted(klaar)]
        r = at.query('Tickets', f, ['id', 'ticketNumber', 'title', 'status', 'companyID', 'createDate'], 20)
        st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
        woorden = {w for w in re.findall(r'[a-z0-9]{4,}', naam.lower())}
        uit = [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                'companyId': t.get('companyID'), 'created': str(t.get('createDate') or '')[:10],
                'match': bool(woorden & set(re.findall(r'[a-z0-9]{4,}', str(t.get('title') or '').lower())))} for t in r]
        return sorted(uit, key=lambda t: (not t['match'], t['created']), reverse=False)
    except ApiFout as e:
        log.info('Datto EDR: tickets bij %s: %s', host, e)
        return []


@api('edr.alert')
def edr_alert(c: Ctx, b: dict) -> dict:
    """Eén melding met alle velden, het apparaat (EDR-agent + Datto RMM + Autotask-bedrijf) en de Autotask-tickets erbij."""
    from . import h_rmm
    _zet_auth(c)
    aid = str(b['id'])
    a = _zoek_alert(aid)
    if not a:
        raise ApiFout('Deze melding is niet (meer) gevonden in Datto EDR.')
    try:
        ruw = _req('GET', f'/api/Alerts/{aid}')
    except ApiFout:
        ruw = {}
    velden = [{'k': k, 'v': (json.dumps(v, ensure_ascii=False)[:600] if isinstance(v, (dict, list)) else str(v)[:600])}
              for k, v in sorted((ruw or {}).items()) if v not in (None, '', [], {})]
    g = next((x for x in _agents() if _host(x['hostname']) == _host(a['hostname'])), None)
    r = _rmm_kaart().get(_host(a['hostname']))
    bedrijf = None
    if r:
        try:
            bedrijf = h_rmm._bedrijf(r['siteUid'], r['site'])
        except ApiFout:
            bedrijf = None
    return {'alert': a, 'fields': velden, 'agent': g, 'rmm': r, 'company': bedrijf, 'tickets': _tickets_bij(a['hostname'], a['name']),
            'actions': _respons_extensies(), 'url': _sleutels()['url']}


# Archiveren (afhandelen) is niet gedocumenteerd: varianten, de werkende wordt onthouden
_ARCHIVEER = [
    ('patch', lambda aid, aan: ('PATCH', f'/api/Alerts/{aid}', {'archived': aan})),
    ('archive', lambda aid, aan: ('POST', f'/api/Alerts/{aid}/{"archive" if aan else "unarchive"}', {})),
    ('put', lambda aid, aan: ('PUT', f'/api/Alerts/{aid}', {'id': aid, 'archived': aan})),
    ('update', lambda aid, aan: ('POST', '/api/Alerts/update', None)),
]


def _archiveer(aid: str, aan: bool = True) -> None:
    volgorde = sorted(_ARCHIVEER, key=lambda v: v[0] != _WERKT.get('archief'))
    fouten = []
    for naam, maak in volgorde:
        m, pad, body = maak(aid, aan)
        try:
            if naam == 'update':   # LoopBack updateAll: ?where={"id":..} met body {archived}
                _req('POST', pad, params={'where': json.dumps({'id': aid})}, body={'archived': aan})
            else:
                _req(m, pad, body=body)
            if _WERKT.get('archief') != naam:
                _WERKT['archief'] = naam
                log.info('Datto EDR: melding archiveren werkt via %s %s', m, pad.replace(aid, '{id}'))
            return
        except ApiFout as e:
            fouten.append(f'{naam}: {e.status or ""}')
            if e.status in (401, 403):
                raise
    log.info('Datto EDR: archiveren van %s mislukt (%s)', aid, ', '.join(fouten))
    raise ApiFout('Datto EDR liet het afhandelen van deze melding niet toe via de API. Handel hem af in Datto EDR (knop Openen in Datto EDR); '
                  'het logboek bevat welke paden de omgeving kent.')


@api('edr.afhandelen')
def edr_afhandelen(c: Ctx, b: dict) -> dict:
    """{ids, note, closeTickets: [ticketId], minutes, end: complete|invoice, ticketId?, undo?}: meldingen afhandelen (archiveren in
    Datto EDR), optioneel met de Autotask-tickets erbij (oplossing = de notitie, tijd op jouw naam, Complete). undo = terugzetten."""
    from .context import API
    _zet_auth(c)
    ids = [str(i) for i in (b.get('ids') or []) if str(i)][:500]
    if not ids:
        raise ApiFout('Kies de meldingen.')
    terug = bool(b.get('undo'))
    notitie = str(b.get('note') or '').strip()
    ok, fouten = [], []

    def een(aid):
        try:
            _archiveer(aid, not terug)
            return aid, None
        except ApiFout as e:
            return aid, str(e)[:200]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for aid, fout in ex.map(een, ids):
            (fouten.append(f'{aid}: {fout}') if fout else ok.append(aid))
    _CACHE.pop(('alerts', False), None)
    _CACHE.pop(('alerts', True), None)
    tickets = {}
    sluit = [int(t) for t in (b.get('closeTickets') or []) if str(t).isdigit()]
    if sluit and not terug and ok:
        tekst = notitie or 'Melding van Datto EDR beoordeeld en afgehandeld.'
        r = API['sd.afsluiten'](c, {'items': [{'id': t, 'text': tekst, 'minutes': int(b.get('minutes') or 15), 'end': b.get('end') or 'complete'} for t in sluit]})
        tickets = {'ok': sum(1 for x in r.get('results', []) if x.get('ok')), 'failed': sum(1 for x in r.get('results', []) if not x.get('ok'))}
    wat = 'teruggezet (weer open)' if terug else 'afgehandeld'
    c.L(f'Datto EDR: {len(ok)} melding(en) {wat}' + (f'. Notitie: {notitie[:300]}' if notitie else '') + (f', {len(fouten)} niet' if fouten else '') + '.')
    return {'ok': len(ok), 'errors': fouten, 'tickets': tickets, 'ticketId': b.get('ticketId')}


# ---------------------------------------------------------------- respons-acties (extensies)
def _respons_extensies() -> list[dict]:
    item = _CACHE.get('ext')
    if item and time.time() - item[0] < 600:
        return item[1]
    try:
        ruw = _alle('/api/extensions', None, None, 2000)
    except ApiFout as e:
        log.info('Datto EDR-extensies: %s', e)
        return []
    if ruw:
        _log_velden('extensie', ruw[0])
    uit = []
    for x in ruw:
        soort = str(_v(x, 'type', 'extensionType', standaard='')).lower()
        if soort and 'response' not in soort and 'action' not in soort:
            continue
        if x.get('active') is False:
            continue
        uit.append({'id': str(x.get('id')), 'name': str(x.get('name') or ''), 'description': str(_v(x, 'description', 'summary', standaard='') or '')[:400],
                    'args': _args(x)})
    # isoleren en opheffen bovenaan, de rest op naam
    uit.sort(key=lambda e: (e['name'] not in (ISOLEER, HERSTEL), e['name'].lower()))
    _CACHE['ext'] = (time.time(), uit)
    return uit


def _args(x: dict) -> list[str]:
    """Namen van de argumenten van een extensie (als de omgeving ze meegeeft), voor het invulvenster."""
    a = _v(x, 'args', 'arguments', 'parameters', standaard=None)
    if isinstance(a, dict):
        return [str(k) for k in a][:10]
    if isinstance(a, list):
        return [str(i.get('name') if isinstance(i, dict) else i) for i in a][:10]
    return []


def _doelgroep(host: str, agent: dict | None) -> str | None:
    if agent and agent.get('targetGroupId'):
        return agent['targetGroupId']
    try:
        r = _req('GET', '/api/Addresses', params=_flt(where={'hostname': {'ilike': host}}, fields=['targetId', 'hostname'], limit=5))
        r = r if isinstance(r, list) else []
        if r and r[0].get('targetId'):
            return str(r[0]['targetId'])
    except ApiFout as e:
        log.info('Datto EDR: doelgroep van %s: %s', host, e)
    return None


def _extensie(naam_of_id: str) -> dict | None:
    lijst = _respons_extensies()
    return next((e for e in lijst if e['id'] == str(naam_of_id)), None) or next((e for e in lijst if e['name'].lower() == str(naam_of_id).lower()), None)


@api('edr.actie')
def edr_actie(c: Ctx, b: dict) -> dict:
    """{hostname, extension (id of naam, bijv. 'Host Isolation'), args?, ticketId?}: respons-actie op een apparaat via
    POST /api/targets/scan. Iedereen bij Justdata (L1 en L2); de interface vraagt eerst om bevestiging."""
    _zet_auth(c)
    host = str(b.get('hostname') or '').strip()
    if not host:
        raise ApiFout('Kies het apparaat.')
    e = _extensie(str(b.get('extension') or ''))
    if not e:
        raise ApiFout(f"De respons-actie '{b.get('extension')}' bestaat niet (of is niet actief) in deze Datto EDR-omgeving.")
    agent = next((x for x in _agents() if _host(x['hostname']) == _host(host)), None)
    groep = _doelgroep(host, agent)
    if not groep:
        raise ApiFout(f'{host} is niet gevonden als apparaat in Datto EDR (geen doelgroep).')
    args = {str(k): v for k, v in (b.get('args') or {}).items() if str(v).strip()} if isinstance(b.get('args'), dict) else {}
    opties = {k: False for k in ('process', 'module', 'driver', 'memory', 'account', 'artifact', 'autostart', 'application', 'installed', 'hook', 'network', 'events')}
    opties['extensions'] = [{'id': e['id'], 'args': args, 'order': 0}]
    r = _req('POST', '/api/targets/scan', body={'target': (agent or {}).get('hostname') or host, 'targetGroup': {'id': groep}, 'options': opties})
    taak = str((r or {}).get('scanTaskId') or (r or {}).get('userTaskId') or (r or {}).get('id') or '')
    _CACHE.pop('agents', None)
    uitleg = {ISOLEER: 'geïsoleerd (alleen nog verbinding met Datto EDR, vanaf de volgende check-in van de agent)', HERSTEL: 'isolatie opgeheven'}.get(e['name'], f"respons-actie '{e['name']}' gestart")
    c.L(f'Datto EDR: {host} {uitleg}' + (f" (argumenten: {', '.join(f'{k}={v}' for k, v in args.items())})" if args else '') + '.')
    return {'task': taak, 'extension': e['name'], 'ticketId': b.get('ticketId')}


@api('edr.taak')
def edr_taak(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    t = _req('GET', f"/api/usertasks/{b['id']}") or {}
    _log_velden('taak', t)
    return {'status': str(_v(t, 'status', 'state', standaard='') or ''), 'done': bool(_v(t, 'endedOn', 'completedOn', standaard=None)),
            'message': str(_v(t, 'message', 'error', standaard='') or '')[:300]}


@api('edr.apparaten')
def edr_apparaten(c: Ctx, b: dict) -> dict:
    """Alle apparaten met een EDR-agent, per klant (EDR-locatie), met open meldingen, isolatie en het Datto RMM-apparaat."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'devices': []}
    if 'api' not in _GELOGD:   # de API-beschrijving van deze omgeving één keer op de achtergrond lezen en loggen (licentie-/policypaden)
        from . import h_edrbeleid
        threading.Thread(target=lambda: h_edrbeleid._doc(), daemon=True).start()
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_g = ex.submit(_agents, bool(b.get('fresh')))
        f_a = ex.submit(_alerts)
        f_r = ex.submit(_rmm_kaart)
        f_l = ex.submit(_locaties)
        agents, alerts, rmm, loc = f_g.result(), f_a.result(), f_r.result(), f_l.result()
    per: dict = {}
    for a in alerts:
        per.setdefault(_host(a['hostname']), []).append(a)
    uit = []
    for g in agents:
        h = _host(g['hostname'])
        open_ = per.get(h, [])
        r = rmm.get(h)
        uit.append({**g, 'klant': _klant(g, r, loc), 'open': len(open_), 'worst': next((s for s in ERNST if any(a['severity'] == s for a in open_)), None), 'rmm': r})
    uit.sort(key=lambda x: (x['klant'].lower(), -x['open'], x['hostname'].lower()))
    return {'configured': True, 'devices': uit, 'at': datetime.now().strftime('%H:%M'),
            'counts': {'devices': len(uit), 'klanten': len({x['klant'] for x in uit}), 'withAlerts': sum(1 for x in uit if x['open']),
                       'isolated': sum(1 for x in uit if x['isolated']), 'offline': sum(1 for x in uit if not x['active'])}}


@api('edr.apparaat')
def edr_apparaat(c: Ctx, b: dict) -> dict:
    """Eén computer in Datto EDR (ook vanuit Datto RMM): agent (actief, laatst gezien, geïsoleerd), klant, open meldingen,
    het Datto RMM-apparaat en het Autotask-bedrijf, en de respons-acties."""
    from . import h_rmm
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False}
    host = _host(b.get('hostname'))
    g = next((x for x in _agents() if _host(x['hostname']) == host), None)
    open_ = [a for a in _alerts() if _host(a['hostname']) == host]
    r = _rmm_kaart().get(host)
    bedrijf = None
    if r and b.get('full'):
        try:
            bedrijf = h_rmm._bedrijf(r['siteUid'], r['site'])
        except ApiFout:
            bedrijf = None
    return {'configured': True, 'agent': g, 'alerts': open_[:50], 'open': len(open_), 'hostname': (g or {}).get('hostname') or b.get('hostname'),
            'worst': next((s for s in ERNST if any(a['severity'] == s for a in open_)), None), 'rmm': r, 'company': bedrijf,
            'klant': _klant(g or {}, r, _locaties()) if g or r else '', 'actions': _respons_extensies() if b.get('full') else [], 'url': _sleutels()['url']}


@api('edr.in_tekst')
def edr_in_tekst(c: Ctx, b: dict) -> dict:
    """{text}: welke Datto EDR-apparaten (hostnamen) in de tekst van een ticket staan, met hun open meldingen en isolatie.
    Voor 'Openen in Datto EDR' vanuit een ticket (bijv. een ticket uit een EDR-melding). Licht: lijsten 5 min / 45 s onthouden."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'devices': []}
    tekst = str(b.get('text') or '')[:20000].upper()
    woorden = set(re.findall(r'[A-Z0-9][A-Z0-9._-]{2,}', tekst))
    korter = {w.split('.')[0] for w in woorden}
    try:
        agents = _agents()
        alerts = _alerts()
    except ApiFout as e:
        return {'configured': True, 'devices': [], 'error': str(e)[:200]}
    uit = []
    for g in agents:
        h = g['hostname'].upper()
        if len(h) >= 4 and (h in woorden or h.split('.')[0] in korter):
            open_ = [a for a in alerts if a['hostname'].upper().split('.')[0] == h.split('.')[0]]
            uit.append({'hostname': g['hostname'], 'isolated': g['isolated'], 'active': g['active'], 'os': g['os'],
                        'alerts': len(open_), 'worst': next((e for e in ERNST if any(a['severity'] == e for a in open_)), '')})
    try:   # staat het apparaat ook in Datto RMM? (anders is de knop grijs)
        from . import h_rmm as R
        namen = {str(d['name']).upper().split('.')[0] for d in R._apparaten()} if R._sleutels() else set()
        for x in uit:
            x['rmm'] = x['hostname'].upper().split('.')[0] in namen
    except Exception as e:  # noqa: BLE001 - niet te controleren: knop gewoon bruikbaar
        log.info('EDR/RMM: %s', e)
    return {'configured': True, 'devices': uit[:10]}

