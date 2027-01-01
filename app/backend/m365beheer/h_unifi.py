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

import ipaddress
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
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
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
            log.info('UniFi %s: %s', methode, str(e)[:200])
            na = '' if methode == 'GET' else ' Het is niet zeker of de wijziging is doorgevoerd: kijk dat eerst na.'
            if isinstance(e, requests.Timeout):
                raise ApiFout(f'UniFi antwoordt niet op tijd (time-out).{na}', 408) from e
            raise ApiFout(f'UniFi is niet bereikbaar.{na}') from e
        if r.status_code in (429, 502, 503) and poging < pogingen - 1:
            wacht = str(r.headers.get('Retry-After') or '')   # kan ook een datum zijn
            time.sleep(min(float(wacht), 30) if wacht.replace('.', '', 1).isdigit() else 2 + poging * 3)
            continue
        break
    if r.status_code == 401:
        raise ApiFout('UniFi weigert de API-sleutel (ingetrokken of onjuist). Maak een nieuwe in unifi.ui.com > API.', 401)
    if r.status_code == 403:
        raise ApiFout('UniFi: deze API-sleutel mag dit niet (alleen consoles van de eigenaar van de sleutel, of te weinig rechten).', 403)
    if r.status_code == 429:
        raise ApiFout('UniFi krijgt te veel aanvragen tegelijk. Wacht een minuut en probeer het opnieuw.', 429)
    if r.status_code >= 400:
        melding = ''
        try:
            j = r.json()
            melding = (j.get('message') or j.get('error') or (j.get('meta') or {}).get('msg') or '') if isinstance(j, dict) else j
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


def _uren(punten: list, nu: float = 0) -> list:
    """De laatste 24 uur per uur, oudste eerst: 0 niets gemeten, 1 goed, 2 matig (verlies, vertraging of even weg), 3 geen internet."""
    nu = nu or time.time()
    uit: list = [[] for _ in range(24)]
    for p in punten:
        i = 23 - int((nu - _tijd(p['t'])) // 3600)
        if 0 <= i < 24:
            uit[i].append(p)

    def stand(l: list) -> int:
        op = [p['up'] for p in l if p['up'] is not None]
        if not l or not op:
            return 1 if any(p['lat'] for p in l) else 0
        gem = sum(op) / len(op)
        lat = [p['lat'] for p in l if p['lat'] is not None]
        loss = [p['loss'] or 0 for p in l]
        return 3 if gem < 50 else 2 if gem < 99 or sum(loss) / len(loss) >= 2 or (lat and sum(lat) / len(lat) >= 100) else 1
    return [stand(l) for l in uit]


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
                                         'isp': next((x['isp'] for x in reversed(punten) if x['isp']), ''), 'points': punten[-300:],
                                         **({'hours': _uren(punten)} if duur == '24h' else {})}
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
        eigen = len(sites_per_host.get(s.get('hostId')) or []) == 1    # apparatenlijst per host = per site als de console één site heeft
        # v2.127.1: een console met meerdere sites (bijv. een oude eigen UniFi-server/inform-adres met sites van veel klanten) zegt
        # niets over de klant: dan alleen op naam van de site koppelen, nooit op naam van de console
        weinig = len(sites_per_host.get(s.get('hostId')) or []) <= 3   # eigen console van één klant met een paar locaties
        cid, cnaam = (t.get('companyId'), t.get('companyName')) if t else _klant_bij(naam if (weinig or naam != hnaam) else '', hnaam if weinig else '', bedr)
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
            'permission': s.get('permission') or '', 'owner': bool(s.get('isOwner')), 'multi': len(sites_per_host.get(s.get('hostId')) or []) > 3,
            'siblings': len(sites_per_host.get(s.get('hostId')) or []),
        })
    ongebruikt = GEDEELD.lees_json('unifi-niet-gebruik', 120) or {}
    for x in uit:
        x['unused'] = x['key'] in ongebruikt
    _sinds_wanneer(uit, hosts)
    for x in uit:
        x['state'], x['reasons'], s = _beoordeel(x)
        x['since'] = datetime.fromtimestamp(s).strftime('%d-%m-%Y %H:%M') if s else ''
        x.pop('downSince', None)
    return uit


def _mv(n: int, een: str, meer: str) -> str:
    return f'{n} {een if n == 1 else meer}'


def _nl(v) -> str:
    return f'{v:g}'.replace('.', ',')


LANG = 7 * 86400
VOLG = {'err': 0, 'warn': 1, 'ok': 2, 'rust': 3}


def _tijd(x) -> float:
    try:
        return datetime.fromisoformat(str(x).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _beoordeel(x: dict, nu: float = 0) -> tuple:
    """(stand, redenen, sinds). v2.136.0: de stand gaat alleen over 'doet dit netwerk het nu':
    err = nu geen verbinding, warn = werkt maar de internetverbinding is nu slecht, ok = werkt, rust = al langer dan een week uit, leeg of door
    iemand op 'niet in gebruik' gezet. Een los apparaat dat uit staat, oude internetmeldingen en updates zijn opmerkingen, geen storing."""
    nu = nu or time.time()
    n, m, r = x['counts'], x['metrics'] or {}, []
    clients = n['wifiClients'] + n['wiredClients']
    weg = not x['hostOnline'] or (n['devices'] > 0 and n['offline'] >= n['devices']) or (n['gateways'] > 0 and n['offlineGateway'] >= n['gateways'] and not clients)
    sinds = x.get('downSince') or 0
    if x.get('unused'):
        st = 'rust'
        r.append('op niet in gebruik gezet')
    elif not n['devices']:
        st = 'rust'
        r.append('geen apparaten in UniFi')
    elif weg:
        st = 'rust' if sinds and nu - sinds > LANG else 'err'
        r.append('de console heeft geen verbinding met UniFi' if not x['hostOnline'] else 'alle apparaten staan uit' if n['offline'] >= n['devices'] else 'de router heeft geen verbinding')
    else:
        st = 'ok'
        if n['gateways'] and x['wanUptime'] is not None and x['wanUptime'] < 99:
            st = 'warn'
            r.append(f"internet {_nl(x['wanUptime'])}% beschikbaar (24 uur)")
        if m.get('loss') and m['loss'] >= 2:
            st = 'warn'
            r.append(f"pakketverlies {_nl(m['loss'])}%")
        if m.get('latency') and m['latency'] >= 100:
            st = 'warn'
            r.append(f"hoge vertraging ({_nl(m['latency'])} ms)")
        if n['offline']:
            r.append(f"{n['offline']} van {_mv(n['devices'], 'apparaat', 'apparaten')} uit")
        if n['critical']:
            r.append(_mv(n['critical'], 'melding', 'meldingen') + ' in UniFi')
        if n['updates']:
            r.append(_mv(n['updates'], 'firmware-update', 'firmware-updates') + ' klaar')
    return st, r, sinds if weg else 0


def _sinds_wanneer(sites: list[dict], hosts: dict) -> None:
    """Sinds wanneer heeft een locatie geen verbinding? Uit UniFi (console), uit de internetmetingen van 7 dagen, anders wanneer de app het voor
    het eerst zag (gedeeld 'unifi-uit'). Zonder tijd blijft het een gewone storing: liever een keer te veel gemeld dan een uitval verstopt."""
    weg = {x['key']: x for x in sites if _beoordeel({**x, 'unused': False, 'downSince': 0})[0] == 'err'}
    gezien = GEDEELD.lees_json('unifi-uit', 120) or {}
    nu = time.time()
    metingen = _isp('7d') if any(x['counts']['gateways'] for x in weg.values()) else {}
    for k, x in weg.items():
        tijden = [float(gezien.get(k) or nu)]
        if not x['hostOnline'] and (t := _tijd((hosts.get(x['hostId']) or {}).get('lastConnectionStateChange'))):
            tijden.append(t)
        punten = (metingen.get(str(x['siteId'])) or {}).get('points') or []
        if punten:   # alleen als UniFi voor deze locatie echt metingen heeft
            op = [_tijd(y['t']) for y in punten if y.get('up')]
            tijden.append(max(op) if op else nu - LANG - 3600)
        x['downSince'] = min(tijden)
    bekend = {x['key'] for x in sites}
    if set(weg) - set(gezien) or (set(gezien) & bekend) - set(weg):
        try:
            vers = GEDEELD.lees_json('unifi-uit', 0) or {}
            GEDEELD.schrijf_raw('unifi-uit', json.dumps({k: vers.get(k) or gezien.get(k) or int(nu) for k in (set(vers) - bekend) | set(weg)}))
        except Exception as e:  # noqa: BLE001 - volgende keer opnieuw
            log.info('UniFi: uitval onthouden: %s', str(e)[:160])


@api('un.gebruik')
def un_gebruik(c: Ctx, b: dict) -> dict:
    """{key, unused}: een locatie op 'niet in gebruik' zetten (telt niet mee als storing) of weer in gebruik nemen. Verandert niets in UniFi."""
    _zet_auth(c)
    key = str(b.get('key') or '')
    if '|' not in key:
        raise ApiFout('Onbekende locatie.')

    def zet(alles):
        if b.get('unused'):
            alles[key] = {'by': (c.staat.auth.account or {}).get('username', ''), 'at': datetime.now().isoformat(timespec='seconds')}
        else:
            alles.pop(key, None)
    wijzig_vers('unifi-niet-gebruik', zet, g=GEDEELD)
    c.L('UniFi-locatie op niet in gebruik gezet.' if b.get('unused') else 'UniFi-locatie weer in gebruik genomen.')
    return {'ok': True}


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
    volg = VOLG
    for g in klanten.values():
        som = lambda k: sum(x['counts'][k] for x in g['sites'])  # noqa: E731
        g.update(devices=som('devices'), offline=som('offline'), updates=som('updates'), clients=som('wifiClients') + som('wiredClients'),
                 state=min((x['state'] for x in g['sites']), key=lambda s: volg[s]))
        g['sites'].sort(key=lambda x: (volg[x['state']], x['name'].lower()))
        lijst.append(g)
    lijst.sort(key=lambda g: g['name'].lower())   # op naam: het is een overzicht van netwerken, geen storingslijst
    tel = lambda k: sum(s['counts'][k] for s in sites)  # noqa: E731
    return {'configured': True, 'admin': is_beheerder(c.staat), 'customers': lijst, 'at': datetime.now().strftime('%H:%M'),
            'totals': {'customers': len(lijst), 'sites': len(sites), 'devices': tel('devices'), 'offline': tel('offline'), 'updates': tel('updates'),
                       'clients': tel('wifiClients') + tel('wiredClients'), 'problems': sum(1 for s in sites if s['state'] == 'err'),
                       'attention': sum(1 for s in sites if s['state'] == 'warn'), 'quiet': sum(1 for s in sites if s['state'] == 'rust'),
                       'working': sum(1 for s in sites if s['state'] in ('ok', 'warn')), 'unlinked': sum(1 for g in lijst if not g['linked']),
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
    weg = b.get('companyId') is None or b.get('companyId') == ''

    def zet(alles):
        if weg:
            alles.pop(key, None)
        else:
            alles[key] = {'companyId': b.get('companyId'), 'companyName': str(b.get('companyName') or ''), 'by': (c.staat.auth.account or {}).get('username', ''),
                          'at': datetime.now().isoformat(timespec='seconds')}
    wijzig_vers('unifi-toewijzing', zet, g=GEDEELD)   # altijd vers lezen voor schrijven
    c.L('UniFi-site ontkoppeld van het bedrijf.' if weg else f"UniFi-site gekoppeld aan {b.get('companyName')}.")
    return {'ok': True}


# ---------------------------------------------------------------- details per site (via de connector)
# v2.127.1 snelheid: een console mag 100 verzoeken per minuut via de cloud. Eerst alleen de lijsten (8 verzoeken tegelijk), daarna
# op de achtergrond per netwerk en per apparaat de details (poorten, radio's, uplink, adresbereik) en de belasting, rustig na elkaar
# (`_TEMPO`). Het scherm vraagt die aanvulling op met un.site.details. Werkt de connector niet (time-out, bijv. een eigen UniFi-server),
# dan 10 minuten niet opnieuw proberen (`_GEEN`).
_GEEN: dict = {}
_JOBS: dict = {}
_TEMPO = 0.8
SITE_VERS, SITE_OUD = 180, 900


def _is_timeout(e: ApiFout) -> bool:
    return getattr(e, 'status', 0) in (408, 504) or 'timeout' in str(e).lower() or 'time-out' in str(e).lower()


def _net(host: str, pad: str, methode: str = 'GET', params: dict | None = None, body=None):
    """Network Integration API van één console via de cloud-connector."""
    varianten = [_PAD[host]] if host in _PAD else ['network/integration', 'proxy/network/integration']
    laatste = None
    for v in varianten:
        try:
            j = _req(methode, f'/v1/connector/consoles/{host}/{v}/{pad.lstrip("/")}', params=params, body=body, timeout=28,
                     pogingen=2 if methode == 'GET' else 1)
            _PAD[host] = v
            return j
        except ApiFout as e:
            laatste = e
            if _is_timeout(e) or getattr(e, 'status', None) not in (404, 400):
                raise
    raise laatste or ApiFout('UniFi-console niet bereikbaar.')


def _pagina(host: str, pad: str, max_n: int = 2000) -> list:
    uit, off = [], 0
    while off < max_n:
        j = _net(host, pad, params={'offset': off, 'limit': 200})
        d = (j.get('data') if isinstance(j, dict) else j) or []
        uit += d
        tot = j.get('totalCount') if isinstance(j, dict) else None
        off += 200
        if len(d) < 200 or (tot is not None and off >= tot):
            break
    return uit


def _lokale_site(host: str, naam: str) -> dict:
    g = _GEEN.get(host)
    if g and time.time() - g[0] < 600:
        raise ApiFout(g[1], 408)
    try:
        sites = _cache(('lsites', host), 600, lambda: _pagina(host, 'v1/sites'))
    except ApiFout as e:
        if _is_timeout(e):
            _GEEN[host] = (time.time(), 'De console reageert niet via de UniFi-cloud (time-out)')
        raise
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


def soort_van(model: str, features) -> str:
    f = ' '.join(features if isinstance(features, list) else list(features or {})).lower()
    m = str(model or '').upper()
    if 'gateway' in f or 'routing' in f or re.match(r'(UDM|UCG|UXG|USG|UDR|UDW|UX\b|UX7|EFG|UCK)', m):
        return 'gateway'
    if 'switching' in f or re.match(r'(USW|US-|US |USL|ECS|USP)', m):
        return 'switch'
    if 'accesspoint' in f or re.match(r'(U6|U7|UAP|UAC|AC |U-|UWB|UMA|E7|NANO|BEAM|IW)', m):
        return 'ap'
    return 'overig'


def _dev_basis(d: dict) -> dict:
    feat = d.get('features') if isinstance(d.get('features'), list) else list((d.get('features') or {}).keys())
    return {'id': d.get('id'), 'name': d.get('name') or d.get('model'), 'model': d.get('model') or '', 'ip': d.get('ipAddress') or '',
            'mac': d.get('macAddress') or '', 'state': str(d.get('state') or '').upper(), 'version': d.get('firmwareVersion') or '',
            'updatable': bool(d.get('firmwareUpdatable')), 'features': feat, 'kind': soort_van(d.get('model'), feat)}


def _dev_detail(dd: dict, namen: dict) -> dict:
    intf = dd.get('interfaces') if isinstance(dd.get('interfaces'), dict) else {}
    poorten = [{'idx': x.get('idx'), 'state': x.get('state'), 'speed': x.get('speedMbps'), 'max': x.get('maxSpeedMbps'), 'connector': x.get('connector'),
                'poe': (x.get('poe') or {}).get('state') if x.get('poe') else None, 'poeOn': bool((x.get('poe') or {}).get('enabled'))}
               for x in intf.get('ports') or []]
    radios = [{'ghz': x.get('frequencyGHz'), 'channel': x.get('channel'), 'width': x.get('channelWidthMHz'), 'standard': x.get('wlanStandard')}
              for x in intf.get('radios') or []]
    up = (dd.get('uplink') or {}).get('deviceId')
    return {'ports': poorten, 'radios': radios, 'uplinkId': up, 'uplink': namen.get(up, '') if up else '', 'adopted': dd.get('adoptedAt') or '',
            'provisioned': dd.get('provisionedAt') or '', 'detail': True}


def _dev_stats(st: dict) -> dict:
    return {'cpu': st.get('cpuUtilizationPct'), 'mem': st.get('memoryUtilizationPct'), 'uptime': st.get('uptimeSec'),
            'rx': (st.get('uplink') or {}).get('rxRateBps'), 'tx': (st.get('uplink') or {}).get('txRateBps'), 'lastSeen': st.get('lastHeartbeatAt') or '',
            'load': st.get('loadAverage5Min'), 'stats': True}


def _net_detail(x: dict) -> dict:
    v4 = x.get('ipv4Configuration') or {}
    dh = v4.get('dhcpConfiguration') or {}
    rng = dh.get('ipAddressRange') or {}
    gw = v4.get('hostIpAddress') or ''
    subnet = gw
    if gw and v4.get('prefixLength'):
        try:
            subnet = str(ipaddress.ip_network(f"{gw}/{v4.get('prefixLength')}", strict=False))
        except ValueError:
            subnet = f"{gw}/{v4.get('prefixLength')}"
    return {'subnet': subnet, 'gatewayIp': gw, 'prefix': v4.get('prefixLength'),
            'dhcp': str(dh.get('mode') or '').upper(), 'dhcpStart': rng.get('start') or '', 'dhcpStop': rng.get('stop') or '',
            'dns': dh.get('dnsServerIpAddressesOverride') or [], 'lease': dh.get('leaseTimeSeconds'), 'domain': dh.get('domainName') or '',
            'relay': dh.get('dhcpServerIpAddresses') or [], 'internet': x.get('internetAccessEnabled'), 'isolation': x.get('isolationEnabled'),
            'detail': True}


def _job_start(key: str, host: str, lid: str, devs: list, nets: list, vers: bool = False, lname: str = 'default') -> dict:
    """Achtergrond: details van netwerken en apparaten, daarna de belasting (CPU/geheugen/uptime). 5 min geldig."""
    with _lock:
        j = _JOBS.get(key)
        if j and (j['bezig'] or (not vers and time.time() - j['t'] < 300)):
            return j
        j = {'bezig': True, 't': time.time(), 'dev': (j or {}).get('dev', {}), 'net': (j or {}).get('net', {}), 'stage': 'vlans',
             'todo': len(devs) * 2 + len(nets) + 5, 'done': 0, 'vlan': (j or {}).get('vlan'), 'vlanError': (j or {}).get('vlanError', '')}
        _JOBS[key] = j
    namen = {d.get('id'): d.get('name') for d in devs}
    p = f'v1/sites/{lid}'

    def stap(fn):
        t0 = time.time()
        try:
            return fn()
        except ApiFout as e:
            log.info('UniFi-detail %s: %s', key, e)
            return None
        finally:
            j['done'] += 1
            time.sleep(max(0.0, _TEMPO - (time.time() - t0)))

    def werk():
        from .clients import achtergrond
        try:
            with achtergrond():
                try:
                    j['vlan'] = _vlans_ophalen(host, lname or 'default', devs)
                    j['vlanError'] = ''
                except ApiFout as e:
                    log.info('UniFi-VLAN %s: %s', key, e)
                    j['vlanError'] = str(e)
                except Exception as e:  # noqa: BLE001
                    log.warning('UniFi-VLAN %s: %s', key, e, exc_info=True)
                    j['vlanError'] = 'VLAN per poort kon niet worden verwerkt (zie logboek).'
                j['done'] += 5
                j['stage'] = 'netwerken'
                for n in nets:
                    r = stap(lambda: _net(host, f"{p}/networks/{n.get('id')}"))
                    if r:
                        _log_velden('netwerk-detail', r)
                        j['net'][n.get('id')] = _net_detail(r)
                j['stage'] = 'apparaten'
                for d in sorted(devs, key=lambda d: soort_van(d.get('model'), d.get('features')) != 'switch'):
                    r = stap(lambda: _net(host, f"{p}/devices/{d.get('id')}"))
                    if r:
                        _log_velden('apparaat-detail', r)
                        j['dev'].setdefault(d.get('id'), {}).update(_dev_detail(r, namen))
                j['stage'] = 'belasting'
                for d in devs:
                    if str(d.get('state') or '').upper() != 'ONLINE':
                        j['done'] += 1
                        continue
                    r = stap(lambda: _net(host, f"{p}/devices/{d.get('id')}/statistics/latest"))
                    if r:
                        j['dev'].setdefault(d.get('id'), {}).update(_dev_stats(r))
        finally:
            j.update(bezig=False, t=time.time(), stage='klaar')
    threading.Thread(target=werk, daemon=True, name=f'unifi-{key[-8:]}').start()
    return j


# ---------------------------------------------------------------- VLAN's per poort (klassieke Network-API)
# De officiele Integration API kent geen VLAN per switchpoort en geen VLAN per client. De klassieke Network-API van de console wel:
# rest/networkconf (netwerken: _id, name, vlan), rest/portconf (poortprofielen), stat/device (port_table met native_networkconf_id,
# tagged_vlan_mgmt auto|block_all|custom, excluded_networkconf_ids, portconf_id, port_overrides) en stat/sta (clients met vlan,
# network, sw_mac, sw_port). Via de connector: /v1/connector/consoles/{host}/proxy/network/api/s/{site}/... NIET getest met een
# echte console: of de connector met een API-sleutel deze paden doorlaat. Lukt het niet, dan `vlanError` en blijft de rest werken.
_KLASSIEK_GEEN: dict = {}


def _klassiek(host: str, site: str, pad: str) -> list:
    g = _KLASSIEK_GEEN.get(host)
    if g and time.time() - g[0] < 1800:
        raise ApiFout(g[1])
    try:
        j = _req('GET', f'/v1/connector/consoles/{host}/proxy/network/api/s/{site}/{pad}', timeout=28, pogingen=2)
    except ApiFout as e:
        if getattr(e, 'status', 0) in (401, 403, 404, 405) or _is_timeout(e):
            _KLASSIEK_GEEN[host] = (time.time(), f'VLAN per poort niet beschikbaar via de UniFi-cloud ({e})')
        raise
    d = j.get('data') if isinstance(j, dict) else j
    return d if isinstance(d, list) else []


def _vlan_label(n: dict | None) -> dict:
    if not n:
        return {}
    v = n.get('vlan') if n.get('vlan_enabled', True) and n.get('vlan') not in (None, '') else (1 if n.get('purpose') in ('corporate', 'guest', None) else None)
    try:
        v = int(v) if v is not None else None
    except (TypeError, ValueError):
        v = None
    return {'vlan': v, 'name': n.get('name') or ''}


def _vlans_ophalen(host: str, lname: str, devs: list) -> dict:
    """Per apparaat-id: {poort-idx: {native, nativeName, tagged ('alle' | 'geen' | [vlan's]), profile, clients[]}} + vlan per client-MAC."""
    nets = _klassiek(host, lname, 'rest/networkconf')
    _log_velden('klassiek-netwerk', nets[0] if nets else {})
    time.sleep(_TEMPO)
    try:
        profielen = {x.get('_id'): x for x in _klassiek(host, lname, 'rest/portconf')}
    except ApiFout:
        profielen = {}
    time.sleep(_TEMPO)
    kdevs = _klassiek(host, lname, 'stat/device')
    if kdevs:
        _log_velden('klassiek-apparaat', kdevs[0])
        pt = next((x.get('port_table')[0] for x in kdevs if x.get('port_table')), None)
        _log_velden('klassiek-poort', pt or {})
    time.sleep(_TEMPO)
    try:
        sta = _klassiek(host, lname, 'stat/sta')
    except ApiFout:
        sta = []
    if sta:
        _log_velden('klassiek-client', sta[0])
    per_id = {n.get('_id'): n for n in nets}
    lan = [n for n in nets if n.get('purpose') in ('corporate', 'guest', 'vlan-only')]
    alle = sorted({x['vlan'] for x in (_vlan_label(n) for n in lan) if x.get('vlan')})
    mac_id = {str(d.get('macAddress') or '').lower(): d.get('id') for d in devs}
    op_poort: dict = {}
    client_vlan: dict = {}
    for c in sta:
        mac = str(c.get('mac') or '').lower()
        v = c.get('vlan')
        if v in (None, '') and c.get('network_id') in per_id:
            v = _vlan_label(per_id[c.get('network_id')]).get('vlan')
        client_vlan[mac] = {'vlan': v, 'network': c.get('network') or (per_id.get(c.get('network_id')) or {}).get('name') or '', **_sta_info(c, kdevs)}
        if c.get('sw_mac') and c.get('sw_port') is not None:
            op_poort.setdefault((str(c['sw_mac']).lower(), int(c['sw_port'])), []).append(c.get('name') or c.get('hostname') or c.get('mac'))
    uit: dict = {}
    for kd in kdevs:
        did = mac_id.get(str(kd.get('mac') or '').lower())
        if not did:
            continue
        over = {o.get('port_idx'): o for o in kd.get('port_overrides') or []}
        poorten = {}
        for pt in kd.get('port_table') or []:
            idx = pt.get('port_idx')
            x = {**pt, **{k: v for k, v in (over.get(idx) or {}).items() if v is not None}}
            prof = profielen.get(x.get('portconf_id')) or {}
            native = x.get('native_networkconf_id') or prof.get('native_networkconf_id')
            mgmt = x.get('tagged_vlan_mgmt') or prof.get('tagged_vlan_mgmt')
            fwd = x.get('forward') or prof.get('forward')
            if mgmt == 'block_all' or fwd in ('native', 'disabled'):
                tagged = 'geen'
            elif mgmt == 'custom' or fwd == 'customize':
                weg = set(x.get('excluded_networkconf_ids') or prof.get('excluded_networkconf_ids') or [])
                mee = x.get('tagged_networkconf_ids') or prof.get('tagged_networkconf_ids')
                ids = mee if mee else [n.get('_id') for n in lan if n.get('_id') not in weg]
                tagged = sorted({_vlan_label(per_id.get(i)).get('vlan') for i in ids if i != native and _vlan_label(per_id.get(i)).get('vlan')})
            elif mgmt == 'auto' or fwd == 'all':
                tagged = 'alle'
            else:
                tagged = ''
            nl = _vlan_label(per_id.get(native)) if native else ({'vlan': 1, 'name': next((n.get('name') for n in lan if n.get('attr_no_delete') or n.get('is_default')), 'Default')} if not prof else {})
            poorten[idx] = {'native': nl.get('vlan'), 'nativeName': nl.get('name') or '', 'tagged': tagged, 'profile': prof.get('name') or '',
                            'label': x.get('name') if x.get('name') and not re.fullmatch(r'Port \d+', str(x.get('name'))) else '',
                            'uplinkPort': bool(x.get('is_uplink')), 'clients': op_poort.get((str(kd.get('mac') or '').lower(), idx), [])[:6],
                            'allVlans': len(alle)}
        uit[did] = poorten
    time.sleep(_TEMPO)
    try:
        users = _users(host, lname)
    except ApiFout:
        users = {}
    netconf = [{'id': n.get('_id'), 'name': n.get('name') or '', 'vlan': _vlan_label(n).get('vlan'), 'subnet': n.get('ip_subnet') or ''} for n in lan]
    return {'ports': uit, 'clients': client_vlan, 'vlans': alle, 'users': users, 'netconf': netconf}


def _sta_info(c: dict, kdevs: list) -> dict:
    """Extra gegevens van een verbonden apparaat uit de klassieke API (stat/sta)."""
    namen = {str(d.get('mac') or '').lower(): d.get('name') or d.get('model') for d in kdevs}
    return {k: v for k, v in {
        'hostname': c.get('hostname') or '', 'vendor': c.get('oui') or '', 'ssid': c.get('essid') or '', 'signal': c.get('signal'), 'channel': c.get('channel'),
        'radio': c.get('radio_proto') or '', 'ap': namen.get(str(c.get('ap_mac') or '').lower(), ''), 'switch': namen.get(str(c.get('sw_mac') or '').lower(), ''),
        'port': c.get('sw_port'), 'uptime': c.get('uptime'), 'rxBytes': c.get('rx_bytes'), 'txBytes': c.get('tx_bytes'),
        'satisfaction': c.get('satisfaction'), 'networkId': c.get('network_id') or '', 'authorized': c.get('authorized'),
    }.items() if v not in (None, '')}


def _users(host: str, lname: str) -> dict:
    """Bekende apparaten (rest/user): naam, notitie, vast IP, geblokkeerd, lokale DNS. Per MAC."""
    lijst = _klassiek(host, lname, 'rest/user')
    if lijst:
        _log_velden('klassiek-user', lijst[0])
    uit = {}
    for u in lijst:
        mac = str(u.get('mac') or '').lower()
        if not mac:
            continue
        uit[mac] = {'userId': u.get('_id'), 'alias': u.get('name') or '', 'note': u.get('note') or '', 'fixed': bool(u.get('use_fixedip')),
                    'fixedIp': u.get('fixed_ip') or '', 'fixedNet': u.get('network_id') or '', 'blocked': bool(u.get('blocked')),
                    'dns': u.get('local_dns_record') or '' if u.get('local_dns_record_enabled') else '', 'hostname': u.get('hostname') or '',
                    'vendor': u.get('oui') or '', 'lastSeen': u.get('last_seen'), 'lastIp': u.get('last_ip') or ''}
    return uit


def _samenvoegen(uit: dict) -> dict:
    j = _JOBS.get(uit['site']['key']) or {}
    for d in uit.get('devices') or []:
        d.update((j.get('dev') or {}).get(d['id'], {}))
    for n in uit.get('networks') or []:
        n.update((j.get('net') or {}).get(n['id'], {}))
    vl = j.get('vlan') or {}
    for d in uit.get('devices') or []:
        pv = (vl.get('ports') or {}).get(d['id']) or {}
        if pv and d.get('ports'):
            d['ports'] = [{**p, **(pv.get(p.get('idx')) or {})} for p in d['ports']]
        elif pv and not d.get('ports'):
            d['vlanPorts'] = [{'idx': k, **v} for k, v in sorted(pv.items(), key=lambda x: x[0] or 0)]
    subnetten = []
    for n in uit.get('networks') or []:
        try:
            if n.get('subnet'):
                subnetten.append((ipaddress.ip_network(n['subnet'], strict=False), n))
        except ValueError:
            pass
    users = vl.get('users') or {}
    gezien = set()
    for c in uit.get('clients') or []:
        m = str(c.get('mac') or '').lower()
        gezien.add(m)
        c.update({k: v for k, v in ((vl.get('clients') or {}).get(m) or {}).items() if k not in ('vlan', 'network')})
        if m in users:
            c.update(users[m])
            if users[m]['alias']:
                c['name'] = users[m]['alias']
    if users:   # niet verbonden, maar wel met vast IP of geblokkeerd: hoort er compleet bij
        for m, u in users.items():
            if m not in gezien and (u['fixed'] or u['blocked']):
                uit.setdefault('clients', []).append({'id': f'u-{m}', 'name': u['alias'] or u['hostname'] or m, 'ip': u['fixedIp'] or u['lastIp'], 'mac': m,
                                                      'type': '', 'since': '', 'guest': False, 'uplink': '', 'offline': True, **u})
    uit['netconf'] = vl.get('netconf') or []
    uit['manage'] = bool(vl.get('users')) or bool(vl.get('netconf'))
    for c in uit.get('clients') or []:
        k = (vl.get('clients') or {}).get(str(c.get('mac') or '').lower())
        if k and k.get('vlan') is not None:
            c['vlan'], c['network'] = k['vlan'], k.get('network') or ''
            continue
        try:
            ip = ipaddress.ip_address(c.get('ip')) if c.get('ip') else None
        except ValueError:
            ip = None
        n = next((n for net, n in subnetten if ip and ip in net), None)
        if n:
            c['vlan'], c['network'] = n.get('vlan') if n.get('vlan') is not None else 1, n.get('name') or ''
    per_vlan: dict = {}
    for c in uit.get('clients') or []:
        if c.get('vlan') is not None:
            per_vlan[c['vlan']] = per_vlan.get(c['vlan'], 0) + 1
    for n in uit.get('networks') or []:
        n['clients'] = per_vlan.get(n.get('vlan') if n.get('vlan') is not None else 1, 0) if per_vlan else None
    uit['vlanError'] = j.get('vlanError', '')
    uit['vlanPorts'] = bool(vl.get('ports'))
    uit['detailsBusy'] = bool(j.get('bezig'))
    uit['progress'] = {'done': j.get('done', 0), 'todo': j.get('todo', 0), 'stage': j.get('stage', '')}
    return uit


def _site_vind(key: str) -> dict:
    site = next((s for s in _sites() if s['key'] == key), None)
    if not site:
        raise ApiFout('Deze site staat niet (meer) in UniFi.')
    return site


def _site_lijsten(site: dict) -> dict:
    """De lijsten van één site (8 verzoeken tegelijk); details komen daarna via de achtergrond."""
    host = site['hostId']
    uit = {'site': site, 'connector': True, 'error': ''}
    try:
        ls = _lokale_site(host, site['localName'])
    except ApiFout as e:
        ls = {}
        eigen = ' Dit lijkt een eigen UniFi-server (inform-adres) met sites van meerdere klanten.' if site.get('multi') else ''
        uit.update(connector=False, error=f'Van deze console zijn alleen de basisgegevens beschikbaar: {e}.{eigen} '
                                          'Details per apparaat vragen een console met UniFi OS (firmware 5.0.3 of hoger) die via de UniFi-cloud bereikbaar is.')
    lid = ls.get('id')
    if lid:
        p = f'v1/sites/{lid}'
        with ThreadPoolExecutor(8) as ex:
            f = {n: ex.submit(_veilig, fn, []) for n, fn in {
                'devices': lambda: _pagina(host, f'{p}/devices', 500), 'clients': lambda: _pagina(host, f'{p}/clients', 3000),
                'networks': lambda: _pagina(host, f'{p}/networks', 500), 'wifi': lambda: _pagina(host, f'{p}/wifi/broadcasts', 200),
                'wans': lambda: _pagina(host, f'{p}/wans', 50), 'vpn': lambda: _pagina(host, f'{p}/vpn/servers', 50),
                'tunnels': lambda: _pagina(host, f'{p}/vpn/site-to-site-tunnels', 50), 'firewall': lambda: _pagina(host, f'{p}/firewall/policies', 1000)}.items()}
            ruw = {n: x.result() for n, x in f.items()}
        devs = ruw['devices']
        if devs:
            _log_velden('netwerk-apparaat', devs[0])
        namen = {d.get('id'): d.get('name') for d in devs}
        cl = ruw['clients']
        if cl:
            _log_velden('client', cl[0])
        clients = [{'id': x.get('id'), 'name': x.get('name') or x.get('hostname') or x.get('macAddress') or '', 'ip': x.get('ipAddress') or '',
                    'mac': x.get('macAddress') or '', 'type': str(x.get('type') or '').upper(), 'since': x.get('connectedAt') or '',
                    'guest': str(((x.get('access') or {}).get('type')) or '').upper() == 'GUEST', 'uplink': namen.get(x.get('uplinkDeviceId'), ''),
                    'uplinkId': x.get('uplinkDeviceId')} for x in cl]
        per_dev: dict = {}
        for c in clients:
            if c['uplinkId']:
                per_dev[c['uplinkId']] = per_dev.get(c['uplinkId'], 0) + 1
        apparaten = [{**_dev_basis(d), 'clients': per_dev.get(d.get('id'), 0)} for d in devs]
        if ruw['networks']:
            _log_velden('netwerk', ruw['networks'][0])
        if ruw['wifi']:
            _log_velden('wifi', ruw['wifi'][0])
        netwerken = [{'id': x.get('id'), 'name': x.get('name'), 'vlan': x.get('vlanId'), 'enabled': x.get('enabled', True), 'default': bool(x.get('default')),
                      'management': x.get('management') or ''} for x in ruw['networks']]
        wifi = [{'id': x.get('id'), 'name': x.get('name'), 'enabled': x.get('enabled', True), 'security': (x.get('securityConfiguration') or {}).get('type') or '',
                 'type': x.get('type') or '', 'network': ((x.get('network') or {}).get('name') if isinstance(x.get('network'), dict) else '') or '',
                 'networkId': (x.get('network') or {}).get('networkId') if isinstance(x.get('network'), dict) else None,
                 'hidden': bool(x.get('hideName')), 'bands': x.get('broadcastingFrequenciesGHz') or [],
                 'guest': bool(x.get('clientIsolationEnabled') or re.search(r'gast|guest|free', str(x.get('name')), re.I))}
                for x in ruw['wifi']]
        for w in wifi:   # netwerknaam bij de wifi (de lijst geeft vaak alleen het id)
            if not w['network'] and w['networkId']:
                w['network'] = next((n['name'] for n in netwerken if n['id'] == w['networkId']), '')
        uit.update(devices=apparaten, clients=clients, networks=netwerken, wifi=wifi,
                   wans=[{'name': x.get('name'), 'id': x.get('id')} for x in ruw['wans']],
                   vpn=[{'name': x.get('name'), 'type': x.get('type') or '', 'enabled': x.get('enabled', True)} for x in ruw['vpn']],
                   tunnels=[{'name': x.get('name'), 'type': x.get('type') or '', 'enabled': x.get('enabled', True)} for x in ruw['tunnels']],
                   firewall=len(ruw['firewall']), localSiteId=lid, _ruw={'devs': devs, 'nets': ruw['networks']})
    else:
        uit.update(devices=[{'id': d['id'], 'name': d['name'], 'model': d['model'], 'ip': d['ip'], 'mac': d['mac'], 'state': d['status'].upper(),
                             'version': d['version'], 'updatable': d['update'], 'features': [], 'kind': soort_van(d['model'], []), 'basic': True}
                            for d in site.get('devices') or []], clients=[], networks=[], wifi=[], wans=[], vpn=[], tunnels=[], firewall=None)
    for duur in ('24h', '7d'):
        uit[f'isp{duur}'] = _isp(duur).get(str(site['siteId'])) or {}
    uit['url'] = f"https://unifi.ui.com/consoles/{host}/network/default/dashboard"
    uit['at'] = time.time()
    return uit


def _site_data(key: str, vers: bool = False) -> dict:
    """Stale-while-revalidate: tot 3 min direct, tot 15 min direct + op de achtergrond verversen."""
    k = ('site', key)
    item = _CACHE.get(k)
    leeftijd = time.time() - item[0] if item else 1e9
    if item and not vers and leeftijd < SITE_OUD:
        if leeftijd >= SITE_VERS and not item[1].get('_ververs'):
            item[1]['_ververs'] = True

            def ververs():
                from .clients import achtergrond
                try:
                    with achtergrond():
                        _CACHE[k] = (time.time(), _site_lijsten(_site_vind(key)))
                except Exception as e:  # noqa: BLE001
                    log.info('UniFi-site verversen: %s', e)
                    item[1]['_ververs'] = False
            threading.Thread(target=ververs, daemon=True).start()
        return item[1]
    d = _site_lijsten(_site_vind(key))
    _CACHE[k] = (time.time(), d)
    return d


def _naar_buiten(d: dict) -> dict:
    return _samenvoegen({k: (json.loads(json.dumps(v)) if isinstance(v, (list, dict)) else v) for k, v in d.items() if not k.startswith('_')})


@api('un.site')
def un_site(c: Ctx, b: dict) -> dict:
    """Alles van één site. Lijsten direct (onthouden), details van apparaten en netwerken vullen zich op de achtergrond aan."""
    _zet_auth(c)
    key = str(b.get('key') or '')
    d = _site_data(key, bool(b.get('fresh')))
    if d.get('localSiteId') and d.get('_ruw'):
        _job_start(key, d['site']['hostId'], d['localSiteId'], d['_ruw']['devs'], d['_ruw']['nets'], bool(b.get('fresh')), d['site'].get('localName') or 'default')
    return _naar_buiten(d)


@api('un.site.details')
def un_site_details(c: Ctx, b: dict) -> dict:
    """Wat de achtergrond al aan details heeft (apparaten en netwerken), voor het scherm dat zich aanvult."""
    _zet_auth(c)
    d = _CACHE.get(('site', str(b.get('key') or '')))
    if not d:
        return {'devices': [], 'networks': [], 'detailsBusy': False}
    u = _naar_buiten(d[1])
    return {'devices': u.get('devices') or [], 'networks': u.get('networks') or [], 'clients': u.get('clients') or [], 'detailsBusy': u['detailsBusy'],
            'progress': u['progress'], 'vlanError': u.get('vlanError', ''), 'vlanPorts': u.get('vlanPorts', False),
            'netconf': u.get('netconf') or [], 'manage': u.get('manage', False)}


def _site_lid(b: dict) -> tuple:
    site = _site_vind(str(b.get('key') or ''))
    lid = b.get('localSiteId') or _lokale_site(site['hostId'], site['localName']).get('id')
    if not lid:
        raise ApiFout('Deze console geeft geen details via de UniFi-cloud; wijzig dit in UniFi zelf.')
    return site, lid


@api('un.device.restart')
def un_device_restart(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    _net(site['hostId'], f"v1/sites/{lid}/devices/{b.get('deviceId')}/actions", 'POST', body={'action': 'RESTART'})
    c.L(f"UniFi: {b.get('name') or 'apparaat'} bij {site['company'] or site['name']} wordt herstart.")
    return {'ok': True}


@api('un.port.cycle')
def un_port_cycle(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    _net(site['hostId'], f"v1/sites/{lid}/devices/{b.get('deviceId')}/interfaces/ports/{int(b.get('port'))}/actions", 'POST', body={'action': 'POWER_CYCLE'})
    c.L(f"UniFi: PoE van poort {b.get('port')} op {b.get('name') or 'switch'} bij {site['company'] or site['name']} uit en weer aan gezet.")
    return {'ok': True}


# ---------------------------------------------------------------- wifi en netwerken inzien en wijzigen (keuze Justdata)
# Wifi-wachtwoorden worden nooit in de lijst of het logboek meegestuurd: alleen op verzoek per netwerk (un.wifi.lees, telt in de
# werkregistratie als 'wifi-wachtwoord ingezien'). Wijzigen = het volledige object lezen, de gekozen velden aanpassen en terugzetten
# (PUT verwacht het hele object). NIET getest met een echte console: of PUT alleen-lezen velden weigert.
_ALLEEN_LEZEN = ('id', 'metadata')


def _volledig(d) -> dict:
    """De huidige instellingen gaan met de wijziging weer in hun geheel terug: zonder die instellingen nooit iets terugzetten."""
    if not isinstance(d, dict) or not d.get('id'):
        raise ApiFout('UniFi gaf de huidige instellingen niet terug. Er is niets gewijzigd; probeer het opnieuw.')
    return d


def _getal(v, wat: str) -> int:
    try:
        return int(str(v).strip())
    except ValueError:
        raise ApiFout(f"{wat}: '{str(v)[:20]}' is geen getal.") from None


def _schoon(d: dict) -> dict:
    return {k: v for k, v in (d or {}).items() if k not in _ALLEEN_LEZEN}


@api('un.wifi.lees')
def un_wifi_lees(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    w = _volledig(_net(site['hostId'], f"v1/sites/{lid}/wifi/broadcasts/{b.get('id')}"))
    _log_velden('wifi-detail', w)
    sec = w.get('securityConfiguration') or {}
    wijzigen = b.get('doel') == 'wijzigen'   # D13: het wijzigvenster toont het wachtwoord niet: dan niet meesturen en niet als 'ingezien' vastleggen
    if not wijzigen:
        c.L(f"UniFi: wifi-wachtwoord van '{w.get('name')}' bij {site['company'] or site['name']} ingezien.")
    return {'id': w.get('id'), 'name': w.get('name'), 'enabled': w.get('enabled', True), 'security': sec.get('type') or '',
            'passphrase': '' if wijzigen else (sec.get('passphrase') or ''),
            'keys': [] if wijzigen else [k.get('passphrase') or k.get('key') for k in sec.get('presharedKeys') or [] if isinstance(k, dict)],
            'hidden': bool(w.get('hideName')), 'isolation': bool(w.get('clientIsolationEnabled')),
            'personal': 'PERSONAL' in str(sec.get('type') or '').upper()}


@api('un.wifi.opslaan')
def un_wifi_opslaan(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    pad = f"v1/sites/{lid}/wifi/broadcasts/{b.get('id')}"
    w = _volledig(_net(site['hostId'], pad))
    body = _schoon(w)
    wat = []
    if b.get('name') is not None and str(b['name']).strip() and str(b['name']).strip() != w.get('name'):
        body['name'] = str(b['name']).strip()[:32]
        wat.append(f"naam '{body['name']}'")
    if b.get('passphrase'):
        pw = str(b['passphrase'])
        if not 8 <= len(pw) <= 63:
            raise ApiFout('Een wifi-wachtwoord is 8 tot 63 tekens.')
        sec = dict(body.get('securityConfiguration') or {})
        if 'PERSONAL' not in str(sec.get('type') or '').upper():
            raise ApiFout('Dit wifi-netwerk heeft geen gewoon wachtwoord (open of enterprise); wijzig de beveiliging in UniFi.')
        sec['passphrase'] = pw
        body['securityConfiguration'] = sec
        wat.append('nieuw wachtwoord')
    for veld, sleutel, tekst in (('enabled', 'enabled', 'aan/uit'), ('hidden', 'hideName', 'verborgen'), ('isolation', 'clientIsolationEnabled', 'apparaten gescheiden')):
        if b.get(veld) is not None and bool(b[veld]) != bool(sleutel == 'enabled' if w.get(sleutel) is None else w[sleutel]):   # niet meegestuurd = de standaard
            body[sleutel] = bool(b[veld])
            wat.append(f"{tekst}: {'ja' if b[veld] else 'nee'}")
    if not wat:
        return {'ok': True, 'changed': False}
    _net(site['hostId'], pad, 'PUT', body=body)
    _CACHE.pop(('site', site['key']), None)
    c.L(f"UniFi: wifi '{w.get('name')}' bij {site['company'] or site['name']} gewijzigd ({', '.join(wat)}).")
    return {'ok': True, 'changed': True}


@api('un.net.lees')
def un_net_lees(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    n = _volledig(_net(site['hostId'], f"v1/sites/{lid}/networks/{b.get('id')}"))
    return {'id': n.get('id'), 'name': n.get('name'), 'vlan': n.get('vlanId'), 'enabled': n.get('enabled', True), 'default': bool(n.get('default')),
            'management': n.get('management') or '', **_net_detail(n)}


def _ip(v: str) -> str:
    v = str(v or '').strip()
    if v and not re.fullmatch(r'(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})', v) or any(int(x) > 255 for x in re.findall(r'\d+', v)):
        raise ApiFout(f"'{v}' is geen geldig IPv4-adres.")
    return v


@api('un.net.opslaan')
def un_net_opslaan(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    site, lid = _site_lid(b)
    pad = f"v1/sites/{lid}/networks/{b.get('id')}"
    n = _volledig(_net(site['hostId'], pad))
    body = _schoon(n)
    wat = []
    if b.get('name') and str(b['name']).strip() != n.get('name'):
        body['name'] = str(b['name']).strip()
        wat.append(f"naam '{body['name']}'")
    for veld, sleutel, tekst in (('enabled', 'enabled', 'aan'), ('internet', 'internetAccessEnabled', 'internettoegang'), ('isolation', 'isolationEnabled', 'geïsoleerd')):
        if b.get(veld) is not None and bool(b[veld]) != bool(sleutel != 'isolationEnabled' if n.get(sleutel) is None else n[sleutel]):   # niet meegestuurd = de standaard
            body[sleutel] = bool(b[veld])
            wat.append(f"{tekst}: {'ja' if b[veld] else 'nee'}")
    v4 = dict(body.get('ipv4Configuration') or {})
    if b.get('gatewayIp') and _ip(b['gatewayIp']) != v4.get('hostIpAddress'):
        v4['hostIpAddress'] = _ip(b['gatewayIp'])
        wat.append(f"gateway {v4['hostIpAddress']}")
    prefix, lease = _getal(b.get('prefix') or 0, 'Subnet'), _getal(b.get('lease') or 0, 'Leasetijd')
    if prefix and prefix != v4.get('prefixLength'):
        if not 8 <= prefix <= 30:
            raise ApiFout('Het subnet (prefix) moet tussen /8 en /30 liggen.')
        v4['prefixLength'] = prefix
        wat.append(f"subnet /{v4['prefixLength']}")
    dh = dict(v4.get('dhcpConfiguration') or {})
    if str(dh.get('mode') or '').upper() == 'SERVER':
        rng = dict(dh.get('ipAddressRange') or {})
        if b.get('dhcpStart') and _ip(b['dhcpStart']) != rng.get('start'):
            rng['start'] = _ip(b['dhcpStart'])
            wat.append(f"DHCP vanaf {rng['start']}")
        if b.get('dhcpStop') and _ip(b['dhcpStop']) != rng.get('stop'):
            rng['stop'] = _ip(b['dhcpStop'])
            wat.append(f"DHCP tot {rng['stop']}")
        if rng:
            dh['ipAddressRange'] = rng
        if b.get('dns') is not None:
            dns = [_ip(x) for x in re.split(r'[\s,;]+', str(b['dns'])) if x.strip()][:4]
            if dns != (dh.get('dnsServerIpAddressesOverride') or []):
                if dns:
                    dh['dnsServerIpAddressesOverride'] = dns
                else:
                    dh.pop('dnsServerIpAddressesOverride', None)
                wat.append(f"DNS {', '.join(dns) or 'automatisch'}")
        if lease and lease != round((dh.get('leaseTimeSeconds') or 0) / 3600):   # het scherm toont hele uren
            dh['leaseTimeSeconds'] = lease * 3600
            wat.append(f'leasetijd {lease} uur')
        v4['dhcpConfiguration'] = dh
    if v4:
        body['ipv4Configuration'] = v4
    if not wat:
        return {'ok': True, 'changed': False}
    _net(site['hostId'], pad, 'PUT', body=body)
    _CACHE.pop(('site', site['key']), None)
    with _lock:
        _JOBS.pop(site['key'], None)
    c.L(f"UniFi: netwerk '{n.get('name')}' bij {site['company'] or site['name']} gewijzigd ({', '.join(wat)}).")
    return {'ok': True, 'changed': True}


# ---------------------------------------------------------------- acties per verbonden apparaat (v2.127.3)
# Via de klassieke Network-API van de console (de Integration API kent alleen gasttoegang): rest/user/{id} (naam, notitie, vast IP
# use_fixedip/fixed_ip/network_id, lokale DNS local_dns_record), cmd/stamgr (block-sta, unblock-sta, kick-sta, forget-sta,
# authorize-guest, unauthorize-guest). Na een actie worden alleen de bekende apparaten (rest/user) opnieuw gelezen; _samenvoegen voegt
# die bij elke opvraging samen, dus de site-cache blijft staan. NIET getest met een echte console.
_MAC = re.compile(r'^[0-9a-f]{2}(:[0-9a-f]{2}){5}$')


def _klassiek_schrijf(host: str, lname: str, methode: str, pad: str, body) -> dict:
    r = _req(methode, f'/v1/connector/consoles/{host}/proxy/network/api/s/{lname}/{pad}', body=body, timeout=28, pogingen=1) or {}
    meta = (r.get('meta') or {}) if isinstance(r, dict) else {}
    if str(meta.get('rc') or 'ok').lower() != 'ok':   # de console weigert, ook al is het antwoord zelf een 200
        raise ApiFout(f"UniFi weigert dit ({str(meta.get('msg') or 'onbekende reden')[:120]}).")
    return r


def _ververs_users(site: dict) -> None:
    j = _JOBS.get(site['key'])
    if j and j.get('vlan') is not None:
        try:
            j['vlan']['users'] = _users(site['hostId'], site.get('localName') or 'default')
        except ApiFout as e:
            log.info('UniFi-users verversen: %s', e)


def _macs(b: dict) -> list:
    m = [str(x).strip().lower() for x in (b.get('macs') or ([b['mac']] if b.get('mac') else []))]
    if not m or any(not _MAC.match(x) for x in m):
        raise ApiFout('Kies een of meer apparaten (geldig MAC-adres).')
    return m[:200]


_ACTIES = {'block': ('block-sta', 'geblokkeerd'), 'unblock': ('unblock-sta', 'gedeblokkeerd'), 'reconnect': ('kick-sta', 'opnieuw laten verbinden'),
           'guest': ('authorize-guest', 'gasttoegang gegeven'), 'unguest': ('unauthorize-guest', 'gasttoegang ingetrokken')}


@api('un.client.actie')
def un_client_actie(c: Ctx, b: dict) -> dict:
    """Blokkeren, deblokkeren, opnieuw laten verbinden, vergeten, gasttoegang geven/intrekken; voor een of meer apparaten."""
    _zet_auth(c)
    site = _site_vind(str(b.get('key') or ''))
    macs, actie = _macs(b), str(b.get('action') or '')
    host, ln = site['hostId'], site.get('localName') or 'default'
    ok, fout = [], []
    if actie == 'forget':
        try:
            _klassiek_schrijf(host, ln, 'POST', 'cmd/stamgr', {'cmd': 'forget-sta', 'macs': macs})
            ok = macs
        except ApiFout as e:
            fout = [(m, str(e)) for m in macs]
        wat = 'vergeten (uit de lijst met bekende apparaten)'
    elif actie in _ACTIES:
        cmd, wat = _ACTIES[actie]
        for m in macs:
            body = {'cmd': cmd, 'mac': m}
            if actie == 'guest':
                body['minutes'] = max(10, min(int(b.get('minutes') or 480), 60 * 24 * 30))
            try:
                _klassiek_schrijf(host, ln, 'POST', 'cmd/stamgr', body)
                ok.append(m)
            except ApiFout as e:
                fout.append((m, str(e)))
            if len(macs) > 1:
                time.sleep(0.3)
    else:
        raise ApiFout('Onbekende actie.')
    namen = b.get('names') or {}
    if ok:
        c.L(f"UniFi bij {site['company'] or site['name']}: {', '.join(namen.get(m) or m for m in ok[:10])}{' en meer' if len(ok) > 10 else ''} {wat}.")
    _ververs_users(site)
    if fout and not ok:
        raise ApiFout(f'Lukt niet: {fout[0][1]}')
    return {'ok': len(ok), 'failed': [{'mac': m, 'error': e} for m, e in fout]}


def _user_id(site: dict, mac: str) -> str | None:
    host, ln = site['hostId'], site.get('localName') or 'default'
    u = _users(host, ln).get(mac)
    if u:
        return u['userId']
    r = _klassiek_schrijf(host, ln, 'POST', 'group/user', {'objects': [{'data': {'mac': mac}}]})   # nog niet bekend: aanmaken
    d = (r.get('data') or [{}])[0] if isinstance(r, dict) else {}
    return ((d.get('data') or [{}])[0].get('_id') if isinstance(d.get('data'), list) else d.get('_id')) or (_users(host, ln).get(mac) or {}).get('userId')


def _check_ip(ip: str, net: dict | None, site_data: dict | None, mac: str) -> None:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError as e:
        raise ApiFout(f"'{ip}' is geen geldig IP-adres.") from e
    if net and net.get('subnet'):
        n = ipaddress.ip_network(net['subnet'], strict=False)
        if a not in n:
            raise ApiFout(f"{ip} valt niet in het netwerk {net.get('name')} ({net['subnet']}).")
        if a in (n.network_address, n.broadcast_address) or str(a) == net['subnet'].split('/')[0]:
            raise ApiFout(f'{ip} is het netwerk- of gateway-adres.')
    for x in (site_data or {}).get('clients') or []:
        if x.get('mac') != mac and (x.get('fixedIp') == ip or (x.get('ip') == ip and not x.get('offline'))):
            raise ApiFout(f"{ip} is al in gebruik door {x.get('name') or x.get('mac')}.")


@api('un.client.opslaan')
def un_client_opslaan(c: Ctx, b: dict) -> dict:
    """Naam, notitie, vast IP-adres (aan/uit, netwerk) en lokale DNS-naam van een apparaat."""
    _zet_auth(c)
    site = _site_vind(str(b.get('key') or ''))
    mac = _macs(b)[0]
    data = _naar_buiten(_site_data(site['key']))   # gebruikers worden live samengevoegd (_samenvoegen), lijsten uit de cache
    netten = {n['id']: n for n in data.get('netconf') or []}
    body, wat = {}, []
    if b.get('name') is not None:
        body['name'] = str(b['name']).strip()[:64]
        wat.append(f"naam '{body['name']}'" if body['name'] else 'naam gewist')
    if b.get('note') is not None:
        body['note'] = str(b['note'])[:500]
        body['noted'] = bool(body['note'])
    if b.get('fixed') is not None:
        if b['fixed']:
            ip = str(b.get('fixedIp') or '').strip()
            net = netten.get(b.get('networkId')) if b.get('networkId') else None
            if not net:
                raise ApiFout('Kies het netwerk (VLAN) voor het vaste IP-adres.')
            _check_ip(ip, net, data, mac)
            body.update(use_fixedip=True, fixed_ip=ip, network_id=net['id'])
            wat.append(f"vast IP {ip} ({net['name']})")
        else:
            body['use_fixedip'] = False
            wat.append('vast IP uit')
    if b.get('dns') is not None:
        dns = str(b['dns']).strip().lower()
        if dns and not re.fullmatch(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*', dns):
            raise ApiFout(f"'{dns}' is geen geldige DNS-naam.")
        body.update(local_dns_record_enabled=bool(dns), local_dns_record=dns)
        wat.append(f'DNS-naam {dns}' if dns else 'DNS-naam uit')
    if not body:
        return {'ok': True, 'changed': False}
    uid = _user_id(site, mac)
    if not uid:
        raise ApiFout('Dit apparaat is (nog) niet bekend bij de console.')
    _klassiek_schrijf(site['hostId'], site.get('localName') or 'default', 'PUT', f'rest/user/{uid}', body)
    c.L(f"UniFi bij {site['company'] or site['name']}: {b.get('label') or mac} gewijzigd ({', '.join(wat) or 'notitie'}).")
    _ververs_users(site)
    return {'ok': True, 'changed': True}


@api('un.client.vastip')
def un_client_vastip(c: Ctx, b: dict) -> dict:
    """Bulk: het huidige IP-adres van elk gekozen apparaat vastzetten (in zijn eigen netwerk), of het vaste IP weghalen."""
    _zet_auth(c)
    site = _site_vind(str(b.get('key') or ''))
    macs = _macs(b)
    data = _naar_buiten(_site_data(site['key']))   # gebruikers worden live samengevoegd (_samenvoegen), lijsten uit de cache
    per_mac = {x.get('mac'): x for x in data.get('clients') or []}
    netten = data.get('netconf') or []
    host, ln = site['hostId'], site.get('localName') or 'default'
    ok, fout = [], []
    for m in macs:
        x = per_mac.get(m) or {}
        try:
            if b.get('off'):
                body = {'use_fixedip': False}
            else:
                ip = x.get('ip')
                if not ip:
                    raise ApiFout('geen huidig IP-adres')
                a = ipaddress.ip_address(ip)
                net = next((n for n in netten if n.get('id') == x.get('networkId')), None) or next(
                    (n for n in netten if n.get('subnet') and a in ipaddress.ip_network(n['subnet'], strict=False)), None)
                if not net:
                    raise ApiFout('netwerk niet gevonden')
                body = {'use_fixedip': True, 'fixed_ip': ip, 'network_id': net['id']}
            uid = _user_id(site, m)
            if not uid:
                raise ApiFout('niet bekend bij de console')
            _klassiek_schrijf(host, ln, 'PUT', f'rest/user/{uid}', body)
            ok.append(f"{x.get('name') or m}{'' if b.get('off') else ' = ' + body['fixed_ip']}")
        except (ApiFout, ValueError) as e:
            fout.append({'mac': m, 'name': x.get('name') or m, 'error': str(e)})
        time.sleep(0.3)
    if ok:
        c.L(f"UniFi bij {site['company'] or site['name']}: vast IP {'uit voor' if b.get('off') else 'vastgezet:'} {', '.join(ok[:15])}{' en meer' if len(ok) > 15 else ''}.")
    _ververs_users(site)
    if fout and not ok:
        raise ApiFout(f"Lukt niet: {fout[0]['error']}")
    return {'ok': len(ok), 'failed': fout}


# ---------------------------------------------------------------- automatische netwerkdocumentatie (IT Glue)
def voor_documentatie(c: Ctx, company_id, naam: str, wacht: float = 60) -> list[dict]:
    """UniFi-gegevens van een klant voor de automatische netwerkdocumentatie (h_docitglue/h_dochtml). Geeft NOOIT een fout:
    geen koppeling, geen UniFi bij deze klant of een console die niet antwoordt = lege lijst of alleen de basisgegevens.
    Klant = sites met dat Autotask-bedrijf (toewijzing of naam), anders sites met dezelfde naam. Wacht tot `wacht` s op de details
    (adresbereik, DHCP, poorten). Wifi-wachtwoorden gaan nooit mee (horen in IT Glue Passwords)."""
    try:
        _zet_auth(c)
        if not _sleutel():
            return []
        from .h_rmm import zelfde_naam
        sites = _sites()
        mijn = [x for x in sites if company_id is not None and x['companyId'] is not None and str(x['companyId']) == str(company_id)]
        if not mijn and naam:
            mijn = [x for x in sites if zelfde_naam(naam, x['company'] or x['name'])]
        uit = []
        for site in mijn[:10]:
            try:
                d = _site_data(site['key'])
                if d.get('localSiteId') and d.get('_ruw'):
                    _job_start(site['key'], site['hostId'], d['localSiteId'], d['_ruw']['devs'], d['_ruw']['nets'], lname=site.get('localName') or 'default')
                    eind = time.time() + wacht
                    while (_JOBS.get(site['key']) or {}).get('bezig') and time.time() < eind:
                        time.sleep(1)
                uit.append(_naar_buiten(d))
            except Exception as e:  # noqa: BLE001
                log.info('UniFi-documentatie %s: %s', site.get('name'), e)
                uit.append({'site': site, 'connector': False, 'error': str(e), 'devices': [], 'clients': [], 'networks': [], 'wifi': [], 'wans': [],
                            'vpn': [], 'tunnels': [], 'firewall': None})
        return uit
    except Exception as e:  # noqa: BLE001
        log.info('UniFi-documentatie %s: %s', naam, e)
        return []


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
