"""UniFi (Ubiquiti): netwerken van alle klanten inzichtelijk. Startscherm > Bewaking > Netwerk (UniFi), iedereen met een
Justdata-login; koppelen (API-sleutel) alleen de app-beheerder, gedeeld via de verborgen SharePoint-lijst ('unifi').

Site Manager API (https://developer.ui.com/site-manager-api, OpenAPI v1.0.0), basis https://api.ui.com, header X-API-Key:
- GET /v1/hosts (consoles), /v1/sites (sites met statistics: aantallen apparaten/clients, gateway, ISP, wanUptime, internetIssues),
  /v1/devices (per host de apparaten met status, firmware, updateAvailable); paginering via nextToken.
- GET /v1/isp-metrics/{5m|1h}?duration=24h|7d|30d: per site latency, packet loss, uptime/downtime, download/upload.
- Connector /v1/connector/consoles/{hostId}/<pad>: stuurt door naar de console (firmware >= 5.0.3, max. 100 verzoeken per
  minuut per console, 25 s, 10 MB). Daarmee de UniFi Network Integration API (https://developer.ui.com/network):
  network/integration/v1/sites, sites/{id}/devices (+ /{id} en /statistics/latest), clients, networks, wifi/broadcasts, wans,
  vpn/servers, vpn/site-to-site-tunnels, firewall/policies; acties POST devices/{id}/actions {action: RESTART} en
  devices/{id}/interfaces/ports/{idx}/actions {action: POWER_CYCLE}. De OpenAPI van de Network-app noemt als basis
  .../proxy/network/integration; de Site Manager-documentatie .../network/integration: `_net` probeert beide en onthoudt de werkende.
- Een niet-organisatie-sleutel ziet alleen consoles van de eigenaar van de sleutel; een organisatiesleutel alle consoles.

Klant per site: eigen toewijzing (gedeeld 'unifi-toewijzing' {hostId|siteId: {companyId, companyName}}), anders het Autotask-bedrijf
met dezelfde naam als de site (omschrijving) of de console (`h_rmm.zelfde_naam`).
NIET getest met een echte UniFi-sleutel: veldnamen worden bij de eerste opvraging gelogd ('UniFi-...: velden').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

from .clients import ApiFout, Draden as ThreadPoolExecutor
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')
BASIS = 'https://api.ui.com'
_S = requests.Session()
_CACHE: dict = {}
_GELOGD: set = set()
_PAD: dict = {}            # hostId -> werkend voorvoegsel van de connector
_lock = threading.Lock()
_bezig = threading.Lock()


# ---------------------------------------------------------------- koppeling
def _sleutel() -> str | None:
    w = GEDEELD.lees_raw('unifi', 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return (d or {}).get('key') or None


def _req(methode: str, pad: str, key: str | None = None, params: dict | None = None, body=None, timeout: float = 40, pogingen: int = 3):
    key = key or _sleutel()
    if not key:
        raise ApiFout('UniFi is nog niet gekoppeld (Instellingen > UniFi).')
    r = None
    for poging in range(pogingen):
        try:
            r = _S.request(methode, BASIS + pad, params=params, json=body, timeout=timeout,
                           headers={'X-API-Key': key, 'Accept': 'application/json'})
        except requests.RequestException as e:
            if poging < pogingen - 1:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'UniFi is niet bereikbaar ({str(e)[:120]}).') from e
        if r.status_code in (429, 502, 503) and poging < pogingen - 1:
            time.sleep(float(r.headers.get('Retry-After') or 2 + poging * 3))
            continue
        break
    if r.status_code == 401:
        raise ApiFout('UniFi weigert de API-sleutel (ingetrokken of onjuist). Maak een nieuwe in unifi.ui.com > API.', 401)
    if r.status_code == 403:
        raise ApiFout('UniFi: deze API-sleutel mag dit niet (alleen consoles van de eigenaar van de sleutel, of te weinig rechten).', 403)
    if r.status_code >= 400:
        melding = ''
        try:
            j = r.json()
            melding = j.get('message') or j.get('error') or ''
        except ValueError:
            melding = r.text[:160]
        raise ApiFout(f'UniFi {r.status_code}: {str(melding)[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _alle(pad: str, key: str | None = None, params: dict | None = None, max_pag: int = 50) -> list:
    uit, token = [], None
    for _ in range(max_pag):
        p = {**(params or {}), 'pageSize': 500}
        if token:
            p['nextToken'] = token
        j = _req('GET', pad, key, params=p)
        uit += j.get('data') or []
        token = j.get('nextToken')
        if not token:
            break
    return uit


def _log_velden(soort: str, d) -> None:
    if soort not in _GELOGD and isinstance(d, dict) and d:
        _GELOGD.add(soort)
        log.info('UniFi-%s: velden %s', soort, sorted(d.keys())[:60])


def vergeet() -> None:
    _CACHE.clear()
    _PAD.clear()


@api('un.status')
def un_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'configured': bool(_sleutel()), 'admin': is_beheerder(c.staat)}


@api('un.keys.set')
def un_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    key = str(b.get('key') or '').strip()
    if len(key) < 20:
        raise ApiFout('Vul de API-sleutel in (unifi.ui.com > API > Create API Key).')
    j = _req('GET', '/v1/hosts', key, params={'pageSize': 1})   # eerst controleren, dan opslaan
    GEDEELD.schrijf_raw('unifi', json.dumps({'key': key}))
    vergeet()
    c.L('UniFi gekoppeld.')
    return {'ok': True, 'hosts': len(j.get('data') or [])}


@api('un.keys.delete')
def un_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    GEDEELD.schrijf_raw('unifi', '')
    vergeet()
    c.L('UniFi ontkoppeld.')
    return {'ok': True}


# ---------------------------------------------------------------- basisgegevens (alle consoles en sites)
def _cache(k, ttl, fn):
    with _lock:
        item = _CACHE.get(k)
        if item and time.time() - item[0] < ttl:
            return item[1]
    w = fn()
    with _lock:
        _CACHE[k] = (time.time(), w)
    return w


def _naam_host(h: dict) -> str:
    rs = h.get('reportedState') or {}
    return str(rs.get('name') or rs.get('hostname') or (h.get('userData') or {}).get('name') or h.get('ipAddress') or h.get('id') or '')


def _basis(vers: bool = False) -> dict:
    """Consoles, sites en apparaten (90 s onthouden; gelijktijdige verzoeken wachten op één ophaalactie)."""
    if vers:
        _CACHE.pop('basis', None)

    def ophalen():
        with _bezig:
            item = _CACHE.get('basis')
            if item and time.time() - item[0] < 90:
                return item[1]
            with ThreadPoolExecutor(3) as ex:
                fh, fs, fd = ex.submit(_alle, '/v1/hosts'), ex.submit(_alle, '/v1/sites'), ex.submit(_alle, '/v1/devices')
                hosts, sites, devs = fh.result(), fs.result(), fd.result()
            if hosts:
                _log_velden('host', hosts[0])
                _log_velden('host-reportedState', hosts[0].get('reportedState') or {})
            if sites:
                _log_velden('site', sites[0])
                _log_velden('site-statistics', (sites[0].get('statistics') or {}))
            return {'hosts': hosts, 'sites': sites, 'devices': devs, 't': time.time()}
    return _cache('basis', 90, ophalen)


def _isp(duur: str = '24h') -> dict:
    """ISP-metingen per site: {siteId: {latency, maxLatency, loss, uptime, downtime, down, up, isp, punten:[...]}}."""
    def ophalen():
        soort = '5m' if duur == '24h' else '1h'
        try:
            j = _req('GET', f'/v1/isp-metrics/{soort}', params={'duration': duur}, timeout=60)
        except ApiFout as e:
            log.info('UniFi ISP-metingen (%s): %s', duur, e)
            return {}
        uit = {}
        for s in j.get('data') or []:
            punten = []
            for p in s.get('periods') or []:
                w = ((p.get('data') or {}).get('wan')) or {}
                _log_velden('isp-wan', w)
                punten.append({'t': p.get('metricTime'), 'lat': w.get('avgLatency'), 'max': w.get('maxLatency'), 'loss': w.get('packetLoss'),
                               'up': w.get('uptime'), 'down': w.get('downtime'), 'dl': w.get('download_kbps'), 'ul': w.get('upload_kbps'),
                               'isp': w.get('ispName')})
            if not punten:
                continue
            gem = lambda k: round(sum(x[k] or 0 for x in punten) / max(1, sum(1 for x in punten if x[k] is not None)), 1)  # noqa: E731
            uit[str(s.get('siteId'))] = {'latency': gem('lat'), 'maxLatency': max((x['max'] or 0) for x in punten), 'loss': gem('loss'),
                                         'uptime': gem('up'), 'downtime': sum((x['down'] or 0) for x in punten),
                                         'isp': next((x['isp'] for x in reversed(punten) if x['isp']), ''), 'points': punten[-200:]}
        return uit
    return _cache(('isp', duur), 600, ophalen)


# ---------------------------------------------------------------- klant per site
def _toewijzing() -> dict:
    w = GEDEELD.lees_raw('unifi-toewijzing', 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _bedrijven() -> dict:
    try:
        from . import h_autotask, h_management
        return h_management.alle_bedrijven(h_autotask._at())
    except Exception as e:  # noqa: BLE001
        log.info('UniFi: Autotask-bedrijven niet opgehaald: %s', e)
        return {}


def _klant_bij(naam_site: str, naam_host: str, bedr: dict) -> tuple:
    from .h_rmm import zelfde_naam
    for n in (naam_site, naam_host):
        if not n or re.fullmatch(r'(default|standaard|unifi.*|udm.*|cloud ?key.*)', n.strip(), re.I):
            continue
        exact = next((i for i, x in bedr.items() if str(x).strip().lower() == n.strip().lower()), None)
        if exact is not None:
            return exact, bedr[exact]
        hits = [i for i, x in bedr.items() if zelfde_naam(str(x), n)]
        if len(hits) == 1:
            return hits[0], bedr[hits[0]]
    return None, ''


_UPD = re.compile(r'update|available|outdated', re.I)


def _apparaat(d: dict, host: dict) -> dict:
    _log_velden('device', d)
    upd = d.get('updateAvailable')
    return {'id': d.get('id') or d.get('mac'), 'mac': d.get('mac') or '', 'name': d.get('name') or d.get('model') or '', 'model': d.get('model') or '',
            'short': d.get('shortname') or '', 'ip': d.get('ip') or '', 'line': d.get('productLine') or '', 'status': str(d.get('status') or '').lower(),
            'version': d.get('version') or '', 'update': bool(upd) or (str(d.get('firmwareStatus') or '').lower() not in ('', 'uptodate') and bool(_UPD.search(str(d.get('firmwareStatus'))))),
            'updateTo': upd if isinstance(upd, str) else '', 'console': bool(d.get('isConsole')), 'since': d.get('startupTime') or '',
            'host': host.get('id'), 'hostName': _naam_host(host)}


def _sites(vers: bool = False) -> list[dict]:
    bs = _basis(vers)
    hosts = {h.get('id'): h for h in bs['hosts']}
    devs_host = {}
    for blok in bs['devices']:
        h = hosts.get(blok.get('hostId')) or {'id': blok.get('hostId'), 'reportedState': {'name': blok.get('hostName')}}
        devs_host[blok.get('hostId')] = [_apparaat(d, h) for d in blok.get('devices') or []]
    sites_per_host: dict = {}
    for s in bs['sites']:
        sites_per_host.setdefault(s.get('hostId'), []).append(s)
    isp = _isp('24h')
    toew = _toewijzing()
    bedr = _bedrijven()
    uit = []
    for s in bs['sites']:
        h = hosts.get(s.get('hostId')) or {}
        meta, st = s.get('meta') or {}, s.get('statistics') or {}
        n = st.get('counts') or {}
        hnaam = _naam_host(h)
        desc = str(meta.get('desc') or meta.get('name') or '')
        naam = desc if desc and desc.lower() not in ('default', 'standaard') else hnaam or desc
        key = f"{s.get('hostId')}|{s.get('siteId')}"
        t = toew.get(key)
        cid, cnaam = (t.get('companyId'), t.get('companyName')) if t else _klant_bij(naam, hnaam, bedr)
        eigen = len(sites_per_host.get(s.get('hostId')) or []) == 1    # apparatenlijst per host = per site als de console één site heeft
        gw = st.get('gateway') or {}
        rs = h.get('reportedState') or {}
        uit.append({
            'key': key, 'hostId': s.get('hostId'), 'siteId': s.get('siteId'), 'localName': meta.get('name') or 'default', 'name': naam,
            'host': hnaam, 'hostIp': h.get('ipAddress') or rs.get('ip') or '', 'hostType': h.get('type') or '', 'hostVersion': rs.get('version') or '',
            'hostOnline': str(rs.get('state') or 'connected').lower() in ('connected', 'online', ''), 'timezone': meta.get('timezone') or '',
            'companyId': cid, 'company': cnaam or '', 'assigned': bool(t),
            'counts': {'devices': n.get('totalDevice', 0), 'offline': n.get('offlineDevice', 0), 'offlineGateway': n.get('offlineGatewayDevice', 0),
                       'offlineWifi': n.get('offlineWifiDevice', 0), 'offlineWired': n.get('offlineWiredDevice', 0), 'updates': n.get('pendingUpdateDevice', 0),
                       'wifiClients': n.get('wifiClient', 0), 'wiredClients': n.get('wiredClient', 0), 'guests': n.get('guestClient', 0),
                       'critical': n.get('criticalNotification', 0), 'gateways': n.get('gatewayDevice', 0), 'wifiDevices': n.get('wifiDevice', 0),
                       'wiredDevices': n.get('wiredDevice', 0), 'wans': n.get('wanConfiguration', 0), 'lans': n.get('lanConfiguration', 0),
                       'ssids': n.get('wifiConfiguration', 0)},
            'gateway': {'model': gw.get('shortname') or '', 'ips': gw.get('ipsMode') or '', 'inspection': gw.get('inspectionState') or '',
                        'rules': (gw.get('ipsSignature') or {}).get('rulesCount')},
            'isp': (st.get('ispInfo') or {}).get('name') or (isp.get(str(s.get('siteId'))) or {}).get('isp') or '',
            'wanUptime': (st.get('percentages') or {}).get('wanUptime'),
            'issues': [str(x.get('type') if isinstance(x, dict) else x) for x in st.get('internetIssues') or []][:10],
            'metrics': {k: v for k, v in (isp.get(str(s.get('siteId'))) or {}).items() if k != 'points'},
            'devices': devs_host.get(s.get('hostId')) if eigen else None,
            'permission': s.get('permission') or '', 'owner': bool(s.get('isOwner')),
        })
    for x in uit:
        x['state'], x['reasons'] = _beoordeel(x)
    return uit


def _mv(n: int, een: str, meer: str) -> str:
    return f'{n} {een if n == 1 else meer}'


def _nl(v) -> str:
    return f'{v:g}'.replace('.', ',')


def _beoordeel(x: dict) -> tuple:
    """err/warn/ok + redenen in gewone taal."""
    n, m, r = x['counts'], x['metrics'] or {}, []
    if not x['hostOnline']:
        r.append(('err', 'console niet verbonden met UniFi'))
    if n['offlineGateway']:
        r.append(('err', 'gateway (router) offline'))
    if n['offline'] and n['offline'] > n['offlineGateway']:
        r.append(('warn', _mv(n['offline'] - n['offlineGateway'], 'apparaat', 'apparaten') + ' offline'))
    if x['wanUptime'] is not None and x['wanUptime'] < 99:
        r.append(('err' if x['wanUptime'] < 95 else 'warn', f"internet {_nl(x['wanUptime'])}% beschikbaar (24 uur)"))
    if m.get('loss') and m['loss'] >= 1:
        r.append(('warn', f"pakketverlies {_nl(m['loss'])}%"))
    if m.get('latency') and m['latency'] >= 60:
        r.append(('warn', f"hoge vertraging ({_nl(m['latency'])} ms)"))
    if x['issues']:
        r.append(('warn', 'internetstoringen gemeld'))
    if n['critical']:
        r.append(('warn', _mv(n['critical'], 'kritieke melding', 'kritieke meldingen')))
    if n['updates']:
        r.append(('info', _mv(n['updates'], 'firmware-update', 'firmware-updates') + ' klaar'))
    st = 'err' if any(k == 'err' for k, _ in r) else 'warn' if any(k == 'warn' for k, _ in r) else 'ok'
    return st, [t for _, t in r]


@api('un.overzicht')
def un_overzicht(c: Ctx, b: dict) -> dict:
    """Alle sites, gegroepeerd per klant, met tellers en aandachtspunten."""
    _zet_auth(c)
    if not _sleutel():
        return {'configured': False, 'admin': is_beheerder(c.staat)}
    sites = _sites(bool(b.get('fresh')))
    klanten: dict = {}
    for s in sites:
        k = str(s['companyId']) if s['companyId'] is not None else f"site:{s['key']}"
        g = klanten.setdefault(k, {'id': k, 'companyId': s['companyId'], 'name': s['company'] or s['name'], 'linked': s['companyId'] is not None, 'sites': []})
        g['sites'].append(s)
    lijst = []
    volg = {'err': 0, 'warn': 1, 'ok': 2}
    for g in klanten.values():
        som = lambda k: sum(x['counts'][k] for x in g['sites'])  # noqa: E731
        g.update(devices=som('devices'), offline=som('offline'), updates=som('updates'), clients=som('wifiClients') + som('wiredClients'),
                 state=min((x['state'] for x in g['sites']), key=lambda s: volg[s]))
        g['sites'].sort(key=lambda x: (volg[x['state']], x['name'].lower()))
        lijst.append(g)
    lijst.sort(key=lambda g: (volg[g['state']], g['name'].lower()))
    tel = lambda k: sum(s['counts'][k] for s in sites)  # noqa: E731
    return {'configured': True, 'admin': is_beheerder(c.staat), 'customers': lijst, 'at': datetime.now().strftime('%H:%M'),
            'totals': {'customers': len(lijst), 'sites': len(sites), 'devices': tel('devices'), 'offline': tel('offline'), 'updates': tel('updates'),
                       'clients': tel('wifiClients') + tel('wiredClients'), 'problems': sum(1 for s in sites if s['state'] == 'err'),
                       'attention': sum(1 for s in sites if s['state'] == 'warn'), 'unlinked': sum(1 for g in lijst if not g['linked']),
                       'consoles': len({s['hostId'] for s in sites})}}


@api('un.klant')
def un_klant(c: Ctx, b: dict) -> dict:
    """Sites van één Autotask-bedrijf (bedrijfsvenster)."""
    _zet_auth(c)
    if not _sleutel():
        return {'configured': False, 'sites': []}
    cid = b.get('companyId')
    try:
        sites = [s for s in _sites() if s['companyId'] is not None and str(s['companyId']) == str(cid)]
    except ApiFout as e:
        return {'configured': True, 'sites': [], 'error': str(e)}
    return {'configured': True, 'sites': sites}


@api('un.toewijzen')
def un_toewijzen(c: Ctx, b: dict) -> dict:
    """Site aan een Autotask-bedrijf koppelen (of de koppeling opheffen: companyId leeg)."""
    _zet_auth(c)
    key = str(b.get('key') or '')
    if '|' not in key:
        raise ApiFout('Onbekende site.')
    alles = GEDEELD.lees_json('unifi-toewijzing', 0) or {}   # altijd vers lezen voor schrijven
    if b.get('companyId') is None or b.get('companyId') == '':
        alles.pop(key, None)
    else:
        alles[key] = {'companyId': b.get('companyId'), 'companyName': str(b.get('companyName') or ''), 'by': (c.staat.auth.account or {}).get('username', ''),
                      'at': datetime.now().isoformat(timespec='seconds')}
    GEDEELD.schrijf_raw('unifi-toewijzing', json.dumps(alles))
    c.L(f"UniFi-site gekoppeld aan {b.get('companyName')}." if key in alles else 'UniFi-site ontkoppeld van het bedrijf.')
    return {'ok': True}


# ---------------------------------------------------------------- details per site (via de connector)
def _net(host: str, pad: str, methode: str = 'GET', params: dict | None = None, body=None):
    """Network Integration API van één console via de cloud-connector."""
    varianten = [_PAD[host]] if host in _PAD else ['network/integration', 'proxy/network/integration']
    laatste = None
    for v in varianten:
        try:
            j = _req(methode, f'/v1/connector/consoles/{host}/{v}/{pad.lstrip("/")}', params=params, body=body, timeout=30, pogingen=2)
            _PAD[host] = v
            return j
        except ApiFout as e:
            laatste = e
            if getattr(e, 'status', None) not in (404, 400) and '404' not in str(e):
                raise
    raise laatste or ApiFout('UniFi-console niet bereikbaar.')


def _pagina(host: str, pad: str, max_n: int = 2000) -> list:
    uit, off = [], 0
    while off < max_n:
        j = _net(host, pad, params={'offset': off, 'limit': 200})
        d = j.get('data') if isinstance(j, dict) else j
        d = d or []
        uit += d
        tot = j.get('totalCount') if isinstance(j, dict) else None
        off += 200
        if len(d) < 200 or (tot is not None and off >= tot):
            break
    return uit


def _lokale_site(host: str, naam: str) -> dict:
    sites = _cache(('lsites', host), 600, lambda: _pagina(host, 'v1/sites'))
    if sites:
        _log_velden('lokale site', sites[0])
    return next((s for s in sites if str(s.get('internalReference') or '') == naam), None) or (sites[0] if len(sites) == 1 else
            next((s for s in sites if str(s.get('name') or '').lower() == naam.lower()), None) or {})


def _veilig(fn, standaard):
    try:
        return fn()
    except ApiFout as e:
        log.info('UniFi-detail: %s', e)
        return standaard


@api('un.site')
def un_site(c: Ctx, b: dict) -> dict:
    """Alles van één site: apparaten (met poorten, radio's en belasting), clients, netwerken, wifi, WAN, VPN en firewall,
    plus de internetverbinding over 24 uur en 7 dagen. 60 s onthouden."""
    _zet_auth(c)
    key = str(b.get('key') or '')
    site = next((s for s in _sites() if s['key'] == key), None)
    if not site:
        raise ApiFout('Deze site staat niet (meer) in UniFi.')
    k = ('site', key)
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 60 and not b.get('fresh'):
        return item[1]
    host = site['hostId']
    uit = {'site': site, 'connector': True, 'error': ''}
    try:
        ls = _lokale_site(host, site['localName'])
    except ApiFout as e:
        ls = {}
        uit.update(connector=False, error=f'De console geeft geen details via de UniFi-cloud ({e}). Firmware 5.0.3 of hoger is nodig, en een sleutel van de organisatie.')
    lid = ls.get('id')
    if lid:
        p = f'v1/sites/{lid}'
        with ThreadPoolExecutor(6) as ex:
            f = {n: ex.submit(_veilig, fn, []) for n, fn in {
                'devices': lambda: _pagina(host, f'{p}/devices', 500), 'clients': lambda: _pagina(host, f'{p}/clients', 3000),
                'networks': lambda: _pagina(host, f'{p}/networks', 500), 'wifi': lambda: _pagina(host, f'{p}/wifi/broadcasts', 200),
                'wans': lambda: _pagina(host, f'{p}/wans', 50), 'vpn': lambda: _pagina(host, f'{p}/vpn/servers', 50),
                'tunnels': lambda: _pagina(host, f'{p}/vpn/site-to-site-tunnels', 50), 'firewall': lambda: _pagina(host, f'{p}/firewall/policies', 1000)}.items()}
            ruw = {n: x.result() for n, x in f.items()}
        devs = ruw['devices']
        if devs:
            _log_velden('netwerk-apparaat', devs[0])

        def detail(d):   # poorten/radio's/uplink + laatste statistieken (CPU, geheugen, uptime, doorvoer)
            dd = _veilig(lambda: _net(host, f"{p}/devices/{d.get('id')}"), {}) or {}
            st = _veilig(lambda: _net(host, f"{p}/devices/{d.get('id')}/statistics/latest"), {}) or {}
            return dd, st
        with ThreadPoolExecutor(4) as ex:
            details = list(ex.map(detail, devs[:60]))
        namen = {d.get('id'): d.get('name') for d in devs}
        apparaten = []
        for i, d in enumerate(devs):
            dd, st = details[i] if i < len(details) else ({}, {})
            intf = (dd.get('interfaces') or {}) if isinstance(dd.get('interfaces'), dict) else {}
            poorten = [{'idx': x.get('idx'), 'state': x.get('state'), 'speed': x.get('speedMbps'), 'max': x.get('maxSpeedMbps'), 'connector': x.get('connector'),
                        'poe': (x.get('poe') or {}).get('state') if x.get('poe') else None, 'poeOn': bool((x.get('poe') or {}).get('enabled'))}
                       for x in intf.get('ports') or []]
            radios = [{'ghz': x.get('frequencyGHz'), 'channel': x.get('channel'), 'width': x.get('channelWidthMHz'), 'standard': x.get('wlanStandard')}
                      for x in intf.get('radios') or []]
            up = (dd.get('uplink') or {}).get('deviceId')
            apparaten.append({'id': d.get('id'), 'name': d.get('name') or d.get('model'), 'model': d.get('model') or '', 'ip': d.get('ipAddress') or '',
                              'mac': d.get('macAddress') or '', 'state': str(d.get('state') or '').upper(), 'version': d.get('firmwareVersion') or '',
                              'updatable': bool(d.get('firmwareUpdatable')), 'features': d.get('features') if isinstance(d.get('features'), list) else list((dd.get('features') or {}).keys()),
                              'ports': poorten, 'radios': radios, 'uplink': namen.get(up, '') if up else '', 'uplinkId': up,
                              'cpu': st.get('cpuUtilizationPct'), 'mem': st.get('memoryUtilizationPct'), 'uptime': st.get('uptimeSec'),
                              'rx': (st.get('uplink') or {}).get('rxRateBps'), 'tx': (st.get('uplink') or {}).get('txRateBps'),
                              'adopted': dd.get('adoptedAt') or '', 'lastSeen': st.get('lastHeartbeatAt') or ''})
        cl = ruw['clients']
        if cl:
            _log_velden('client', cl[0])
        clients = [{'id': x.get('id'), 'name': x.get('name') or x.get('hostname') or x.get('macAddress') or '', 'ip': x.get('ipAddress') or '',
                    'mac': x.get('macAddress') or '', 'type': str(x.get('type') or '').upper(), 'since': x.get('connectedAt') or '',
                    'guest': str(((x.get('access') or {}).get('type')) or '').upper() == 'GUEST', 'uplink': namen.get(x.get('uplinkDeviceId'), '')}
                   for x in cl]
        if ruw['networks']:
            _log_velden('netwerk', ruw['networks'][0])
        if ruw['wifi']:
            _log_velden('wifi', ruw['wifi'][0])
        netwerken = [{'name': x.get('name'), 'vlan': x.get('vlanId'), 'enabled': x.get('enabled', True), 'default': bool(x.get('default')),
                      'management': x.get('management') or '', 'subnet': x.get('ipSubnet') or (x.get('ipv4Configuration') or {}).get('hostIpAddress') or ''}
                     for x in ruw['networks']]

        def beveiliging(w):
            s = w.get('securityConfiguration') or {}
            return s.get('type') or w.get('security') or ''
        wifi = [{'name': x.get('name'), 'enabled': x.get('enabled', True), 'security': beveiliging(x), 'type': x.get('type') or '',
                 'network': ((x.get('network') or {}).get('name') if isinstance(x.get('network'), dict) else '') or '',
                 'hidden': bool(x.get('hideName') or x.get('hidden')), 'bands': x.get('broadcastingFrequenciesGHz') or [],
                 'guest': bool(x.get('clientIsolationEnabled') or re.search(r'gast|guest', str(x.get('name')), re.I))}
                for x in ruw['wifi']]
        uit.update(devices=apparaten, clients=clients, networks=netwerken, wifi=wifi,
                   wans=[{'name': x.get('name'), 'id': x.get('id')} for x in ruw['wans']],
                   vpn=[{'name': x.get('name'), 'type': x.get('type') or '', 'enabled': x.get('enabled', True)} for x in ruw['vpn']],
                   tunnels=[{'name': x.get('name'), 'type': x.get('type') or '', 'enabled': x.get('enabled', True)} for x in ruw['tunnels']],
                   firewall=len(ruw['firewall']), localSiteId=lid)
    else:
        uit.update(devices=[{'id': d['id'], 'name': d['name'], 'model': d['model'], 'ip': d['ip'], 'mac': d['mac'], 'state': d['status'].upper(),
                             'version': d['version'], 'updatable': d['update'], 'ports': [], 'radios': [], 'basic': True}
                            for d in site.get('devices') or []], clients=[], networks=[], wifi=[], wans=[], vpn=[], tunnels=[], firewall=None)
    for duur in ('24h', '7d'):
        m = _isp(duur).get(str(site['siteId'])) or {}
        uit[f'isp{duur}'] = m
    uit['url'] = f"https://unifi.ui.com/consoles/{host}/network/default/dashboard"
    _CACHE[k] = (time.time(), uit)
    return uit


@api('un.device.restart')
def un_device_restart(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site = next((s for s in _sites() if s['key'] == str(b.get('key') or '')), None)
    if not site:
        raise ApiFout('Deze site staat niet (meer) in UniFi.')
    lid = b.get('localSiteId') or _lokale_site(site['hostId'], site['localName']).get('id')
    _net(site['hostId'], f"v1/sites/{lid}/devices/{b.get('deviceId')}/actions", 'POST', body={'action': 'RESTART'})
    _CACHE.pop(('site', site['key']), None)
    c.L(f"UniFi: {b.get('name') or 'apparaat'} bij {site['company'] or site['name']} wordt herstart.")
    return {'ok': True}


@api('un.port.cycle')
def un_port_cycle(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site = next((s for s in _sites() if s['key'] == str(b.get('key') or '')), None)
    if not site:
        raise ApiFout('Deze site staat niet (meer) in UniFi.')
    lid = b.get('localSiteId') or _lokale_site(site['hostId'], site['localName']).get('id')
    _net(site['hostId'], f"v1/sites/{lid}/devices/{b.get('deviceId')}/interfaces/ports/{int(b.get('port'))}/actions", 'POST', body={'action': 'POWER_CYCLE'})
    c.L(f"UniFi: PoE van poort {b.get('port')} op {b.get('name') or 'switch'} bij {site['company'] or site['name']} uit en weer aan gezet.")
    return {'ok': True}


# ---------------------------------------------------------------- netwerkrapport voor de klant
@api('un.pdf')
def un_pdf(c: Ctx, b: dict) -> dict:
    """Netwerkrapport (PDF) van een klant: alle sites, internetverbinding, apparaten, wifi en netwerken."""
    from .h_rapport import _openen
    from .h_unifi_pdf import maak_pdf
    _zet_auth(c)
    keys = [str(k) for k in b.get('keys') or []]
    if not keys:
        raise ApiFout('Kies de sites voor het rapport.')
    details = [un_site(c, {'key': k}) for k in keys]
    klant = str(b.get('company') or details[0]['site']['company'] or details[0]['site']['name'])
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-') or 'klant'
    pad = map_ / f'Netwerkrapport-{veilig}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = map_ / f'Netwerkrapport-{veilig}-{datetime.now():%Y-%m-%d}-{n}.pdf'
        n += 1
    pad.write_bytes(maak_pdf(klant, details, bool(b.get('clients'))))
    c.L(f'Netwerkrapport opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
