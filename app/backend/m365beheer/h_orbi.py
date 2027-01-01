"""Netgear Orbi (Bewaking > Netwerk > Orbi): een Orbi-netwerk dat alleen in het pand zelf te bereiken is.

Route (zelfde opzet als h_pfsense): de app praat nooit rechtstreeks met de Orbi. Een Datto-job met het component 'Justdata Orbi'
(server/datto/Justdata-orbi.ps1) draait op een Windows-computer van de klant in hetzelfde netwerk. Verzoek en antwoord zijn
versleuteld; het beheerwachtwoord staat alleen op die computer.

- Uitlezen: SOAP van Netgear (DeviceInfo, DeviceConfig) plus de beheerpagina's DEV_device_info.htm (apparaten en status per satelliet)
  en LAN_lan.htm (vaste IP-adressen). Ontbreekt een onderdeel op dit model, dan blijft de rest werken (`missing`).
- Dataverbruik: de datameter van de Orbi (vandaag en gisteren), dus ook compleet als de app een tijd dicht was. Daggrens per Orbi
  (standaard 20 GB), waarschuwing in de bel en per mail bij 75, 90 en 100%.
- Waaraan: de Orbi houdt verbruik per apparaat niet betrouwbaar bij. Daarom meet de actie 'verbruik' op de Windows-computers van de klant
  het verbruik van vandaag per programma. Telefoons, tv's en andere apparaten zijn samen 'overige apparaten' (dagtotaal min computers).
- Vast IP-adres: daar heeft Netgear geen SOAP-functie voor; het script vult het eigen formulier van de Orbi in, alleen als dat formulier precies
  herkend wordt, en leest daarna de lijst terug. Pas dan meldt de app dat het gelukt is.
NIET getest met een echte Orbi: na de eerste verbinding het logboek bekijken ('Orbi-<soort>: velden').
"""
from __future__ import annotations

import html
import ipaddress
import json
import logging
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from cryptography.hazmat.primitives.asymmetric import rsa

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth
from .h_pfsense import _envelop, _fout_uit, _open, _pub_van
from .rechten import is_directie

log = logging.getLogger('m365beheer')
SLEUTEL = 'orbi'
COMPONENT = 'Justdata Orbi'
JOB_MAX = 15 * 60
ELKE = 30 * 60             # uitlezen zolang er ergens een app open is
ELKE_VOL = 15 * 60         # vaker zodra er veel data gebruikt is
METEN_ELKE = 3 * 3600      # computers van de klant meten
DREMPELS = (75, 90, 100)
GRENS_GB = 20.0
CLAIM = 4
SESSIE = 'A7D88AE69687E58D9A00'
UITVOER = None             # testmodus: vervangt de Datto-job (mock.py)
_lock = threading.Lock()
_STAAT: dict = {}
_STAND: dict = {}          # id -> laatste stand (apparaten); ook gedeeld als 'orbi-stand-<id>'
_BEZIG: dict = {}          # id -> {soort, tekst, start}
_FOUT: dict = {}
_CACHE: dict = {}
_GELOGD: set = set()


# ---------------------------------------------------------------- opslag
def _doc(vers: bool = False) -> dict:
    ruw = GEDEELD.lees_raw(SLEUTEL, 0) if vers else GEDEELD.lees_raw(SLEUTEL, 120)
    try:
        d = json.loads(ruw) if ruw else {}
    except ValueError:
        d = {}
    d.setdefault('orbis', [])
    return d


def _wijzig(fn):
    """Vers lezen, fn(alles) past aan, schrijven met versiecontrole (de app van een collega leest op de achtergrond ook uit en schrijft hier)."""
    with _lock:
        for poging in range(6):
            w, tag = GEDEELD.lees_vers_tag(SLEUTEL)
            try:
                d = json.loads(w) if w else {}
            except ValueError:
                d = {}
            d.setdefault('orbis', [])
            uit = fn(d)
            try:
                GEDEELD.schrijf_als(SLEUTEL, json.dumps(d), tag)
                return uit
            except Botsing:
                time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk; probeer het opnieuw.')


def _o(oid, vers: bool = False) -> dict:
    o = next((x for x in _doc(vers)['orbis'] if x['id'] == str(oid or '')), None)
    if not o:
        raise ApiFout('Deze Orbi staat niet (meer) in de app.')
    return o


def _zet(oid: str, **velden) -> dict:
    def fn(d):
        o = next((x for x in d['orbis'] if x['id'] == oid), None)
        if not o:
            raise ApiFout('Deze Orbi staat niet (meer) in de app.')
        o.update(velden)
        return o
    return _wijzig(fn)


def _stand(oid: str, gelezen: float = 0) -> dict:
    """Laatste stand; `gelezen` = readTs van de Orbi: las een collega hem later uit, dan die stand ophalen (hooguit eens per minuut)."""
    st = _STAND.get(oid)
    if st is None or (gelezen - float(st.get('ts') or 0) > 30 and time.time() - _CACHE.get(('stand', oid), 0) > 60):
        _CACHE[('stand', oid)] = time.time()
        try:
            st = json.loads(GEDEELD.lees_raw(f'orbi-stand-{oid}', 45) or '{}')
        except ValueError:
            st = {}
        _STAND[oid] = st
    return st


def _bewaar_stand(oid: str, st: dict) -> None:
    _STAND[oid] = st
    GEDEELD.schrijf_raw(f'orbi-stand-{oid}', json.dumps(st))


def _eis_directie(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Dit mag alleen de directie: een Orbi toevoegen, koppelen, wijzigen of weghalen.')


# ---------------------------------------------------------------- Datto
def component(vers: bool = False) -> str:
    item = _CACHE.get('comp')
    if item and not vers and time.time() - item[0] < (600 if item[1] else 60):
        return item[1]
    uid = ''
    try:
        from .h_omgevingen import _componentenlijst
        uid = next((x['uid'] for x in _componentenlijst(vers) if re.search(r'justdata\s*orbi', x['name'], re.I)), '')
    except Exception as e:  # noqa: BLE001
        log.info('Component %s zoeken: %s', COMPONENT, e)
    _CACHE['comp'] = (time.time(), uid)
    return uid


def _datto(o: dict, device: dict, soort: str, variabelen: dict) -> str:
    if UITVOER:
        return UITVOER(o, device, variabelen)
    from .h_omgevingen import _quickjob, _resultaat, _stdout_volledig
    comp = component()
    if not comp:
        raise ApiFout(f"Het Datto-component '{COMPONENT}' bestaat nog niet. Maak het eenmalig aan; het script kopieer je op het scherm van de Orbi.")
    j = _quickjob(device['uid'], f'Orbi: {soort} (Justdata beheer)', comp, variabelen)
    eind = time.time() + JOB_MAX
    while time.time() < eind:
        time.sleep(6)
        r = _resultaat(j['uid'], device['uid'])
        if r['ok'] is not None or r['status'] in ('completed', 'failed', 'expired'):
            tekst = _stdout_volledig(j['uid'], device['uid'])
            if r['ok'] is False and 'JDPF-' not in tekst:
                _CACHE.pop('comp', None)
                ruw = (r.get('output') or tekst or '').strip()
                raise ApiFout(_fout_uit(ruw) or f"De Datto-job op {device['name']} is mislukt. Bekijk de uitvoer in Datto RMM.")
            return tekst
    raise ApiFout(f"{device['name']} heeft na 15 minuten nog niet geantwoord. Staat die computer aan?")


def _antwoord(priv, tekst: str) -> dict:
    m = re.search(r'JDPF-RES:\s*(.*?)\s*JDPF-END', tekst or '', re.S)
    if not m:
        raise ApiFout(_fout_uit(tekst) or 'De computer gaf geen antwoord terug.')
    return json.loads(_open(priv, re.sub(r'\s+', '', m.group(1))))


def _init(o: dict) -> dict:
    tekst = _datto(o, {'uid': o['deviceUid'], 'name': o['deviceName']}, 'voorbereiden', {'Actie': 'init', 'Verzoek': ''})
    m = re.search(r'JDPF-PUB:([A-Za-z0-9+/=]+)\|([A-Za-z0-9+/=]+)', tekst or '')
    if not m:
        raise ApiFout(_fout_uit(tekst) or 'De computer gaf geen sleutel terug.')
    return _zet(o['id'], pub={'n': m.group(1), 'e': m.group(2)})


def _vraag(o: dict, soort: str, reqs: list, sleutel: str = '') -> dict:
    """Verzoeken uitvoeren op de computer ter plaatse. Geeft {results, mac, basis}."""
    if not o.get('pub'):
        raise ApiFout('De computer bij de klant is nog niet voorbereid. Koppel de Orbi opnieuw.')
    for marge in (2 * 3600, 26 * 3600):   # loopt de klok van de computer voor, dan is er nog niets uitgevoerd: opnieuw met ruimere tijd
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        v = {'t': o['address'], 'basis': o.get('basis') or '', 'reqs': reqs, 'pub': _pub_van(priv), 'nr': secrets.token_hex(12), 'exp': int(time.time()) + marge}
        if sleutel:
            v['k'] = sleutel
        try:
            tekst = _datto(o, {'uid': o['deviceUid'], 'name': o['deviceName']}, soort, {'Actie': 'run', 'Verzoek': _envelop(o['pub'], json.dumps(v).encode())})
        except ApiFout as e:
            if 'verzoek is verlopen' in str(e) and marge < 86400:
                continue
            raise
        if 'verzoek is verlopen' in _fout_uit(tekst) and marge < 86400:
            continue
        res = _antwoord(priv, tekst)
        if not res.get('ok'):
            raise ApiFout(res.get('err') or 'De Orbi gaf geen antwoord.')
        return res
    raise ApiFout(f"De klok van {o['deviceName']} staat verkeerd. Zet datum en tijd goed.")


# ---------------------------------------------------------------- antwoorden lezen
def _soap(dienst: str, methode: str, v: dict | None = None, **extra) -> dict:
    return {'soort': 'soap', 'd': dienst, 'm': methode, 'v': v or {}, **extra}


LEZEN = [('info', _soap('DeviceInfo:1', 'GetInfo')), ('systeem', _soap('DeviceInfo:1', 'GetSystemInfo')), ('uptime', _soap('DeviceInfo:1', 'GetSysUpTime')),
         ('apparaten', _soap('DeviceInfo:1', 'GetAttachDevice2')), ('satellieten', _soap('DeviceInfo:1', 'GetAllSatellites')),
         ('meterAan', _soap('DeviceConfig:1', 'GetTrafficMeterEnabled')), ('meter', _soap('DeviceConfig:1', 'GetTrafficMeterStatistics')),
         ('wan', _soap('WANIPConnection:1', 'GetInfo')), ('pagina', {'soort': 'web', 'p': '/DEV_device_info.htm?ts=1'}), ('lan', {'soort': 'web', 'p': '/LAN_lan.htm'})]


def _tag(x: str, naam: str) -> str:
    m = re.search(rf'<{naam}(?:\s[^>]*)?>(.*?)</{naam}>', x or '', re.S | re.I)
    return html.unescape(m.group(1)).strip() if m else ''


def _goed(r: dict | None) -> bool:
    return bool(r) and not r.get('e') and r.get('s') == 200 and bool(re.search(r'<ResponseCode>\s*0*[0-3]?\s*</ResponseCode>', r.get('b') or ''))


def _blokken(x: str, naam: str) -> list[dict]:
    uit = []
    for m in re.finditer(rf'<{naam}>(.*?)</{naam}>', x or '', re.S | re.I):
        uit.append({k: html.unescape(v).strip() for k, v in re.findall(r'<([A-Za-z0-9_]+)>([^<]*)</\1>', m.group(1))})
    if uit and naam not in _GELOGD:
        _GELOGD.add(naam)
        log.info('Orbi-%s: velden %s', naam, sorted(uit[0])[:60])
    return uit


def _mac(x) -> str:
    h = re.sub(r'[^0-9A-Fa-f]', '', str(x or '')).upper()
    return ':'.join(h[i:i + 2] for i in range(0, 12, 2)) if len(h) == 12 else ''


def _mb(x) -> float | None:
    """'1,234.50' of '812.40/101.55' (totaal/gemiddeld) -> MB"""
    t = str(x or '').split('/')[0].replace(',', '').strip()
    try:
        return float(t)
    except ValueError:
        return None


def _getal(x):
    m = re.search(r'-?\d+', str(x or ''))
    return int(m.group()) if m else None


def _pagina_lijst(tekst: str) -> list[dict] | None:
    """device=[{...}] uit DEV_device_info.htm; geen JavaScript uitvoeren, alleen JSON."""
    i = (tekst or '').find('device')
    j = (tekst or '').find('[', i) if i >= 0 else -1
    if j < 0:
        return None
    t = tekst[j:tekst.rfind(']') + 1]
    for poging in (t, re.sub(r',\s*([\]}])', r'\1', re.sub(r"'([^'\"]*)'", r'"\1"', re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', t)))):
        try:
            x = json.loads(poging, strict=False)
            lijst = [y for y in x if isinstance(y, dict)]
            if lijst and 'pagina' not in _GELOGD:
                _GELOGD.add('pagina')
                log.info('Orbi-pagina: velden %s', sorted(lijst[0])[:60])
            return lijst
        except ValueError:
            continue
    return None


def _naam(x) -> str:
    t = html.unescape(str(x or '')).strip()
    return '' if re.fullmatch(r'<?\$?unknown.*>?|-+|n/?a', t, re.I) else t


def _soort(contype: str) -> str:
    c = str(contype or '').lower()
    return 'kabel' if re.search(r'wired|ethernet|lan', c) else '5 GHz' if '5' in c else '6 GHz' if '6' in c else '2,4 GHz' if '2' in c else 'wifi' if 'wi' in c else c


BACKHAUL = {'good': ('ok', 'verbonden, goede verbinding'), 'fair': ('warn', 'verbonden, matige verbinding'), 'poor': ('warn', 'verbonden, zwakke verbinding'),
            'config sync': ('warn', 'instellingen worden overgenomen')}


def _vast(lan: str) -> dict | None:
    if not re.search(r'\barray_num\b', lan or ''):
        return None
    w = lambda n: (re.search(rf'\b{n}\s*=\s*["\']?([0-9.]+)', lan) or [None, ''])[1]  # noqa: E731
    items = []
    for n, t in re.findall(r'\bresevArray(\d+)\s*=\s*"([^"]*)"', lan):
        d = html.unescape(t).split(' ', 2)
        if len(d) >= 2 and _mac(d[1]):
            items.append({'ip': d[0], 'mac': _mac(d[1]), 'name': _naam(d[2]) if len(d) > 2 else ''})
    return {'items': items, 'ip': w('old_lanip') or w('lanip'), 'from': w('dhcp_start'), 'to': w('dhcp_end'), 'mask': w('lanmask') or w('old_lanmask') or '255.255.255.0'}


def vorm(res: dict, vorige: dict | None = None, nu: datetime | None = None) -> dict:
    """Ruwe antwoorden -> stand voor het scherm. Onderdelen die ontbreken blijven leeg en staan in `missing`."""
    nu = nu or datetime.now()
    r = dict(zip([k for k, _ in LEZEN], res.get('results') or []))
    b = lambda k: r[k]['b'] if _goed(r.get(k)) else ''  # noqa: E731
    web = lambda k: r[k]['b'] if r.get(k) and r[k].get('s') == 200 and not r[k].get('e') else ''  # noqa: E731
    st = {'at': nu.strftime('%d-%m-%Y %H:%M'), 'ts': nu.timestamp(), 'mac': _mac(res.get('mac'))}
    info = b('info')
    st['main'] = {'name': _naam(_tag(info, 'DeviceName')) or 'Orbi router', 'model': _tag(info, 'ModelName'), 'version': _tag(info, 'Firmwareversion'), 'serial': _tag(info, 'SerialNumber'),
                  'cpu': _getal(_tag(b('systeem'), 'NewCPUUtilization')), 'mem': _getal(_tag(b('systeem'), 'NewMemoryUtilization')), 'uptime': _tag(b('uptime'), 'SysUpTime') or _tag(b('uptime'), 'NewSysUpTime'),
                  'wanIp': _tag(b('wan'), 'NewExternalIPAddress'), 'state': 'ok'}
    pagina = _pagina_lijst(web('pagina'))
    sats: dict = {}
    for x in _blokken(b('satellieten'), 'satellite') if b('satellieten') else []:
        m = _mac(x.get('MAC'))
        if m and _getal(x.get('Hop')) != 0:
            sats[m] = {'mac': m, 'ip': x.get('IP') or '', 'name': _naam(x.get('DeviceName')) or _naam(x.get('ModelName')) or 'Satelliet', 'model': x.get('ModelName') or '', 'serial': x.get('SerialNumber') or '',
                       'version': x.get('FWVersion') or '', 'signal': _getal(x.get('SignalStrength')), 'via': x.get('BHConnType') or '', 'parent': _mac(x.get('ParentMac')), 'state': 'ok', 'text': 'verbonden'}
    clients: dict = {}
    for x in _blokken(b('apparaten'), 'Device') if b('apparaten') else []:
        m = _mac(x.get('MAC'))
        if m and m not in sats:
            clients[m] = {'mac': m, 'ip': x.get('IP') or '', 'name': _naam(x.get('NameUserSet') if _naam(x.get('NameUserSet')).lower() not in ('', 'true', 'false') else x.get('Name')), 'model': _naam(x.get('DeviceModel')), 'via': _soort(x.get('ConnectionType')),
                          'signal': _getal(x.get('SignalStrength')), 'speed': _getal(x.get('Linkspeed')), 'ssid': x.get('SSID') or '', 'apMac': _mac(x.get('ConnAPMAC')), 'blocked': str(x.get('AllowOrBlock') or '').lower() == 'block'}
    for x in pagina or []:
        m = _mac(x.get('mac'))
        if not m:
            continue
        if str(x.get('attachtype')) == '2':   # satelliet, met leesbare status van de verbinding met de hoofd-Orbi
            s = sats.setdefault(m, {'mac': m, 'ip': '', 'name': 'Satelliet', 'model': '', 'serial': '', 'version': '', 'signal': None, 'via': '', 'parent': ''})
            sta = str(x.get('backhaul_sta') or '').strip()
            s['state'], s['text'] = BACKHAUL.get(sta.lower(), ('err', 'geen verbinding met de hoofd-Orbi')) if sta or 'backhaul_sta' in x else (s.get('state') or 'ok', s.get('text') or 'verbonden')
            s.update(ip=x.get('ip') or s['ip'], name=_naam(x.get('name')) or s['name'], model=_naam(x.get('module_name') or x.get('model')) or s['model'], via=x.get('contype') or s['via'])
            clients.pop(m, None)
        elif m not in sats:
            k = clients.setdefault(m, {'mac': m, 'ip': '', 'name': '', 'model': '', 'via': '', 'signal': None, 'speed': None, 'ssid': '', 'apMac': '', 'blocked': False})
            k.update(ip=x.get('ip') or k['ip'], name=_naam(x.get('name')) or k['name'], model=_naam(x.get('devtype_name') or x.get('model')) or k['model'], via=_soort(x.get('contype')) or k['via'],
                     ap=_naam(x.get('conn_orbi_name')), apMac=_mac(x.get('conn_orbi_mac')) or k['apMac'])
    oud = {s['mac']: s for s in (vorige or {}).get('satellites') or []}
    if pagina is not None or b('satellieten'):
        for m, s in oud.items():   # een satelliet die uitvalt verdwijnt uit de lijst van de Orbi: hier blijft hij staan, met de melding erbij
            if m not in sats:
                sats[m] = {**s, 'state': 'err', 'text': 'niet meer gezien', 'since': s.get('since') or st['at']}
    else:
        sats = oud
    for s in sats.values():
        s['clients'] = sum(1 for k in clients.values() if k['apMac'] == s['mac'] or (k.get('ap') and k['ap'] == s['name']))
    for k in clients.values():
        s = sats.get(k['apMac']) or next((y for y in sats.values() if k.get('ap') and y['name'] == k['ap']), None)
        k['ap'] = s['name'] if s else st['main']['name']
    st['satellites'] = sorted(sats.values(), key=lambda s: s['name'].lower())
    heeft = bool(b('apparaten')) or pagina is not None
    st['clients'] = sorted(clients.values(), key=lambda k: (not k['name'], k['name'].lower(), k['ip'])) if heeft else (vorige or {}).get('clients') or []
    st['main']['clients'] = len(st['clients']) - sum(s['clients'] for s in st['satellites'])
    st['reserved'] = _vast(web('lan'))
    aan = _tag(b('meterAan'), 'NewTrafficMeterEnable')
    m = b('meter')
    paar = lambda n: (_mb(_tag(m, f'New{n}Download')), _mb(_tag(m, f'New{n}Upload')))  # noqa: E731
    dag = {n: {'down': p[0] or 0, 'up': p[1] or 0} for n in ('Today', 'Yesterday', 'Week', 'Month') if (p := paar(n)) and (p[0] is not None or p[1] is not None)}
    st['meter'] = {'on': aan == '1' if aan else (bool(dag) or None), 'today': dag.get('Today'), 'yesterday': dag.get('Yesterday'), 'month': dag.get('Month')}
    st['missing'] = [n for n, ok in (('satellieten', bool(b('satellieten')) or pagina is not None), ('apparaten', heeft), ('datameter', bool(dag)), ('vaste IP-adressen', st['reserved'] is not None)) if not ok]
    return st


def _gb(x: dict | None) -> float | None:
    return round((x['down'] + x['up']) / 1000, 2) if x else None


def _verwerk_verbruik(o: dict, st: dict) -> dict:
    """Dagtotalen bewaren (90 dagen). Gisteren wordt definitief zodra de Orbi hem zelf als 'gisteren' geeft."""
    dagen = dict(o.get('days') or {})
    nu = datetime.fromtimestamp(st['ts']).date()
    m = st['meter']
    if m['on'] is not False:
        if (g := _gb(m['yesterday'])) is not None and (nu - timedelta(days=1)).isoformat() >= str(o.get('meterSince') or o.get('linkedDay') or '')[:10]:
            dagen[(nu - timedelta(days=1)).isoformat()] = g
        if (v := _gb(m['today'])) is not None:
            dagen[nu.isoformat()] = v
    grens = (nu - timedelta(days=90)).isoformat()
    return {k: v for k, v in sorted(dagen.items()) if k >= grens}


def _vandaag(o: dict) -> float | None:
    return (o.get('days') or {}).get(date.today().isoformat())


def _pct(o: dict) -> int | None:
    v = _vandaag(o)
    return None if v is None else round(v / float(o.get('limitGb') or GRENS_GB) * 100)


# ---------------------------------------------------------------- taken op de achtergrond (een tegelijk per Orbi)
def _werk(oid: str, soort: str, tekst: str, fn) -> None:
    with _lock:
        if oid in _BEZIG:
            raise ApiFout(f"De app is al bezig met deze Orbi: {_BEZIG[oid]['tekst']}")
        _BEZIG[oid] = {'soort': soort, 'tekst': tekst, 'start': time.time()}

    def draai():
        from .clients import achtergrond
        try:
            with achtergrond():
                fn()
            if soort != 'meten':
                _FOUT.pop(oid, None)
        except Exception as e:  # noqa: BLE001
            _FOUT[oid] = {'soort': soort, 'tekst': str(e)[:400], 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
            log.info('Orbi (%s): %s', soort, str(e)[:300], exc_info=not isinstance(e, ApiFout))
        finally:
            _BEZIG.pop(oid, None)
    threading.Thread(target=draai, daemon=True, name=f'orbi-{soort}').start()


def _fase(oid: str, tekst: str) -> None:
    if oid in _BEZIG:
        _BEZIG[oid]['tekst'] = tekst


def _uitlezen(oid: str, sleutel: str = '') -> dict:
    o = _o(oid, True)
    res = _vraag(o, 'uitlezen', [q for _, q in LEZEN], sleutel)
    st = vorm(res, _stand(oid))
    nu = datetime.now()
    velden = {'days': _verwerk_verbruik(o, st), 'readTs': time.time(), 'readAt': st['at'], 'basis': res.get('basis') or o.get('basis') or '', 'mac': st['mac'] or o.get('mac') or '',
              'model': st['main']['model'] or o.get('model') or '', 'meterOn': st['meter']['on'],
              'sats': [{k: s.get(k) for k in ('mac', 'name', 'state', 'text', 'since')} for s in st['satellites']], 'nClients': len(st['clients'])}
    if sleutel or o.get('state') != 'gekoppeld':
        velden |= {'state': 'gekoppeld', 'linkedAt': nu.strftime('%d-%m-%Y %H:%M'), 'linkedDay': o.get('linkedDay') or nu.date().isoformat()}
    _bewaar_stand(oid, st)
    o = _zet(oid, **velden)
    _waarschuw(o)
    return o


def _waarschuw(o: dict) -> None:
    """Mail aan de servicedesk bij 75, 90 en 100% van de daggrens: per drempel een keer per dag (gedeeld, dus niet door elke app)."""
    p = _pct(o)
    if p is None:
        return
    over = max([x for x in DREMPELS if p >= x] or [0])
    dag = date.today().isoformat()
    eerder = o.get('warned') or {}
    if not over or (eerder.get('day') == dag and eerder.get('pct', 0) >= over):
        return
    try:
        from . import h_mail as M
        naar, van = M.instellingen()['klantCc'], M.afzender(_STAAT.get('staat'))
        if not naar or not van:
            return   # D16: nog geen adres: niet als gewaarschuwd onthouden, dan gaat de mail alsnog zodra het adres er is
        _zet(o['id'], warned={'day': dag, 'pct': over})
        v, g = _vandaag(o), float(o.get('limitGb') or GRENS_GB)
        n = lambda x: f'{x:.1f}'.replace('.', ',')  # noqa: E731
        regels = [('Klant', o['companyName']), ('Vandaag gebruikt', f'{n(v)} GB van {n(g)} GB ({p}%)'), ('Gemeten om', o.get('readAt') or '')]
        regels += [(x['name'], f"{n(x['gb'])} GB" + (f", vooral {x['apps'][0]['name']}" if x['apps'] else '')) for x in (_meting(o) or {}).get('computers', [])[:3]]
        M.verstuur(van, [naar], f"Internetbundel {o['companyName']}: {p}% van vandaag gebruikt",
                   M.opmaak(f'Internetbundel voor {p}% gebruikt', 'Zijn de GB\'s op, dan wordt het internet bij deze klant traag of stopt het. Kijk in de app onder Netwerk > Orbi waar de data naartoe gaat.', regels))
    except Exception as e:  # noqa: BLE001
        log.info('Orbi-waarschuwing mailen: %s', str(e)[:200])


# ---------------------------------------------------------------- waaraan: de Windows-computers meten
def _computers(o: dict) -> list[dict]:
    from .h_omgevingen import rmm_siteapparaten
    from types import SimpleNamespace
    lijst = rmm_siteapparaten(SimpleNamespace(staat=_STAAT.get('staat')), {'companyId': o['companyId'], 'companyName': o['companyName']})['devices']
    return [d for d in lijst if d.get('online') and 'windows' in str(d.get('os') or '').lower()][:40]


def _meten(oid: str) -> None:
    o = _o(oid, True)
    pcs = _computers(o)
    if not pcs:
        raise ApiFout('Er staat nu geen Windows-computer van deze klant aan in Datto RMM. Er valt niets te meten.')
    eigen = re.sub(r'[^0-9A-F]', '', str(o.get('mac') or '').upper())
    stop = datetime.now().strftime('%Y-%m-%d')

    def een(d):
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        p = _pub_van(priv)
        try:
            r = _antwoord(priv, _datto(o, d, 'dataverbruik meten', {'Actie': 'verbruik', 'Verzoek': f"{p['n']}|{p['e']}"}))
        except Exception as e:  # noqa: BLE001
            return {'name': d['name'], 'error': str(e)[:200], 'gb': None, 'apps': []}
        if eigen and r.get('gw') and r['gw'] != eigen:
            return {'name': d['name'], 'error': 'zit nu op een ander netwerk', 'gb': None, 'apps': []}
        heel = r.get('bron') == 'windows' or str(r.get('sinds') or '')[:10] == stop
        return {'name': d['name'], 'user': d.get('user') or '', 'gb': round((int(r.get('down') or 0) + int(r.get('up') or 0)) / 1e9, 3) if heel else None,
                'down': round(int(r.get('down') or 0) / 1e9, 3), 'up': round(int(r.get('up') or 0) / 1e9, 3), 'apps': [{'name': _programma(a['n']), 'gb': round((a['d'] + a['u']) / 1e9, 3)} for a in r.get('apps') or []][:10],
                'error': '' if heel else 'alleen het totaal sinds de laatste start is bekend'}
    with ThreadPoolExecutor(max_workers=4) as ex:
        uit = list(ex.map(een, pcs))
    uit.sort(key=lambda x: -(x['gb'] or 0))
    _zet(oid, usage={'day': stop, 'at': datetime.now().strftime('%H:%M'), 'ts': time.time(), 'total': _vandaag(_o(oid, True)), 'computers': uit})


PROGRAMMA = {'system': 'Windows en bestanden op het eigen netwerk', 'msedge.exe': 'Edge (websites)', 'chrome.exe': 'Chrome (websites)', 'firefox.exe': 'Firefox (websites)', 'onedrive.exe': 'OneDrive', 'ms-teams.exe': 'Teams', 'msteams': 'Teams',
             'outlook.exe': 'Outlook', 'olk.exe': 'Outlook', 'msedgewebview2.exe': 'Programma\'s met ingebouwde webpagina (o.a. Teams, Outlook)', 'wuauserv': 'Windows Update', 'dosvc': 'Windows Update', 'bits': 'Downloads op de achtergrond', 'spotify.exe': 'Spotify'}


def _programma(n: str) -> str:
    k = str(n or '').lower().strip()
    if k in PROGRAMMA:
        return PROGRAMMA[k]
    for s, t in (('teams', 'Teams'), ('onedrive', 'OneDrive'), ('windowsupdate', 'Windows Update'), ('deliveryoptimization', 'Windows Update'), ('spotify', 'Spotify'), ('netflix', 'Netflix'), ('outlook', 'Outlook')):
        if s in k:
            return t
    return re.sub(r'\.exe$', '', str(n), flags=re.I)[:60]


def _meting(o: dict) -> dict | None:
    u = o.get('usage')
    if not u or u.get('day') != date.today().isoformat():
        return None
    som = round(sum(x['gb'] or 0 for x in u['computers']), 3)
    apps: dict = {}
    for x in u['computers']:
        for a in x['apps']:
            apps[a['name']] = round(apps.get(a['name'], 0) + a['gb'], 3)
    tot = u.get('total')
    return {**u, 'sum': som, 'rest': None if tot is None else round(max(0.0, tot - som), 3), 'apps': sorted(({'name': k, 'gb': v} for k, v in apps.items()), key=lambda a: -a['gb'])[:10]}


# ---------------------------------------------------------------- wijzigen
def _herstart(oid: str) -> None:
    o = _o(oid, True)
    r = _vraag(o, 'herstarten', [_soap('DeviceConfig:1', 'ConfigurationStarted', {'NewSessionID': SESSIE}, stop=True), _soap('DeviceConfig:1', 'Reboot', weg=True)])['results']
    if not _goed(r[0]) or len(r) < 2 or not (_goed(r[1]) or (r[1].get('e') and not r[1].get('s'))):   # geen antwoord meer na Reboot = hij is al aan het herstarten
        raise ApiFout('De Orbi heeft de herstart niet aangenomen. Er is niets gebeurd. Herstart hem op de beheerpagina of haal de stroom er tien seconden af.')
    _zet(oid, rebootAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
    _fase(oid, 'Orbi herstart. De app kijkt over een paar minuten of alles terug is.')
    if not UITVOER:
        time.sleep(240)
    for poging in range(3):
        try:
            o = _uitlezen(oid)
            break
        except ApiFout:
            if poging == 2:
                raise ApiFout('De Orbi is herstart, maar de app krijgt daarna nog geen verbinding. Bel de klant of het internet weer werkt en kies daarna Uitlezen.') from None
            time.sleep(1 if UITVOER else 60)
    weg = [s['name'] for s in o.get('sats') or [] if s['state'] == 'err']
    if weg:
        raise ApiFout(f"De Orbi is herstart en werkt weer, maar deze satelliet is nog niet terug: {', '.join(weg)}. Kies over een paar minuten Uitlezen.")


def _ip_toets(o: dict, st: dict, mac: str, ip: str) -> None:
    v = st.get('reserved')
    if not v:
        raise ApiFout('De lijst met vaste IP-adressen is bij deze Orbi niet te lezen, dus de app wijzigt niets. Stel het in op de beheerpagina via Meekijken op een computer bij de klant.')
    try:
        a = ipaddress.IPv4Address(ip)
        net = ipaddress.IPv4Network(f"{v['ip'] or o['address']}/{v['mask']}", strict=False)
    except ValueError as e:
        raise ApiFout('Dit is geen geldig IP-adres.') from e
    if a not in net or a in (net.network_address, net.broadcast_address):
        raise ApiFout(f'Kies een adres in het netwerk van de klant ({net}).')
    if ip in (v['ip'], o['address']):
        raise ApiFout('Dit is het adres van de Orbi zelf.')
    ander = next((x for x in v['items'] if x['ip'] == ip and x['mac'] != mac), None)
    if ander:
        raise ApiFout(f"{ip} is al vast voor {ander['name'] or ander['mac']}.")
    for x in st.get('satellites') or []:
        if x.get('ip') == ip:
            raise ApiFout(f"{ip} is in gebruik door {x['name']}.")
    bezet = next((x for x in st.get('clients') or [] if x['ip'] == ip and x['mac'] != mac), None)
    if bezet:
        raise ApiFout(f"{ip} is nu in gebruik door {bezet['name'] or bezet['mac']}. Kies een ander adres.")


def _reserveer(oid: str, mac: str, ip: str, naam: str) -> None:
    """ip leeg = vast adres weghalen. Na afloop wordt de lijst van de Orbi opnieuw gelezen: alleen die telt."""
    o = _o(oid, True)
    v = (_stand(oid).get('reserved') or {}).get('items') or []
    weg = {'soort': 'form', 'p': '/LAN_lan.htm', 'eis': ['select_del', 'submit_flag'], 'v': {'submit_flag': 'reservation_del'}, 'zoek': mac, 'zoekveld': 'select_del', 'stop': True}
    d = ip.split('.')
    erbij = {'soort': 'form', 'p': '/reservation_add.htm', 'eis': ['rsv_mac', 'rsv_ip4', 'dv_name', 'reservation_ipaddr', 'submit_flag'], 'vlag': 'reservation_add', 'stop': True,
             'v': {'submit_flag': 'reservation_add', 'reservation_ipaddr': ip, 'duplicated_reservation': '', 'duplicated_num': '0', **({f'rsv_ip{i + 1}': x for i, x in enumerate(d)} if ip else {}), 'rsv_mac': mac, 'dv_name': naam}}
    stond = next((x for x in v if x['mac'] == mac), None)
    reqs = ([weg, {'soort': 'slaap', 'n': 5}] if stond else []) + ([erbij, {'soort': 'slaap', 'n': 8}] if ip else [])
    if not reqs:
        raise ApiFout('Dit apparaat heeft geen vast IP-adres.')
    res = _vraag(o, 'vast IP-adres', reqs + [{'soort': 'web', 'p': '/LAN_lan.htm'}])['results']
    fout = next((x['e'] for x in res if x.get('e')), '')
    na = _vast(res[-1]['b']) if not fout and len(res) == len(reqs) + 1 else None
    if na is None and not fout:
        fout = 'De app kon na de wijziging de lijst niet teruglezen.'
    if na is not None:
        st = _stand(oid)
        _bewaar_stand(oid, {**st, 'reserved': na})
        gelukt = any(x['mac'] == mac and x['ip'] == ip for x in na['items']) if ip else not any(x['mac'] == mac for x in na['items'])
        if gelukt:
            return
        fout = 'De Orbi heeft de wijziging niet overgenomen.'
    if ip and stond and len(res) > 1 and not res[0].get('e'):   # het oude adres is al weg, het nieuwe lukte niet: eerlijk zeggen
        fout += f" Het oude vaste adres {stond['ip']} is wel al weggehaald."
    raise ApiFout(fout + ' Controleer het op de beheerpagina via Meekijken op een computer bij de klant.')


def _meter_aan(oid: str) -> None:
    o = _o(oid, True)
    r = _vraag(o, 'datameter aanzetten', [_soap('DeviceConfig:1', 'ConfigurationStarted', {'NewSessionID': SESSIE}, stop=True), _soap('DeviceConfig:1', 'EnableTrafficMeter', {'NewTrafficMeterEnable': '1'}),
                                         _soap('DeviceConfig:1', 'ConfigurationFinished', {'NewStatus': 'ChangesApplied'})])['results']
    if len(r) < 2 or not _goed(r[1]):
        raise ApiFout('De Orbi heeft dit niet aangenomen. Zet de datameter (Traffic Meter) aan op de beheerpagina via Meekijken.')
    _zet(oid, meterSince=date.today().isoformat())
    _uitlezen(oid)


# ---------------------------------------------------------------- bewaker
def start(staat) -> None:
    _STAAT['staat'] = staat
    if _STAAT.get('lus') or not _doc()['orbis']:
        return
    _STAAT['lus'] = True
    threading.Thread(target=_lus, args=(staat,), daemon=True, name='orbi-bewaker').start()


def _lus(staat) -> None:
    from .clients import achtergrond
    time.sleep(60)
    while _STAAT.get('staat') is staat:
        try:
            with achtergrond():
                _ronde()
        except Exception as e:  # noqa: BLE001
            log.info('Orbi-bewaker: %s', str(e)[:200])
        time.sleep(120)


def _aan_de_beurt(o: dict, nu: float, uur: int) -> str:
    if o.get('state') != 'gekoppeld':
        return ''
    laatst = max(float(o.get('readTs') or 0), float(o.get('readTry') or 0))
    if nu - laatst > (ELKE_VOL if (_pct(o) or 0) >= 60 else ELKE) and 6 <= uur <= 23:
        return 'lezen'
    u = o.get('usage') or {}
    meten = max(float(u.get('ts') or 0), float(o.get('measureTry') or 0))
    if (_vandaag(o) or 0) >= .5 and nu - meten > METEN_ELKE and 8 <= uur <= 20:
        return 'meten'
    return ''


def _ronde() -> None:
    for o in _doc()['orbis']:
        if o['id'] in _BEZIG or not _aan_de_beurt(o, time.time(), datetime.now().hour):
            continue
        merk = secrets.token_hex(4)

        def claim(d, oid=o['id'], merk=merk):   # collega's hebben de app ook open: een leest, de rest niet
            x = next((y for y in d['orbis'] if y['id'] == oid), None)
            wat = _aan_de_beurt(x, time.time(), datetime.now().hour) if x else ''
            if wat:
                x['readTry' if wat == 'lezen' else 'measureTry'] = time.time()
                x['claim'] = merk
            return wat
        wat = _wijzig(claim)
        if not wat:
            continue
        time.sleep(CLAIM)
        if _o(o['id'], True).get('claim') != merk:
            continue
        if wat == 'lezen':
            _werk(o['id'], 'lezen', 'Orbi uitlezen...', lambda oid=o['id']: _uitlezen(oid))
        else:
            _werk(o['id'], 'meten', 'Dataverbruik op de computers meten...', lambda oid=o['id']: _meten(oid))


def vergeet() -> None:
    _STAND.clear()
    _CACHE.clear()
    _FOUT.clear()
    _STAAT.clear()


def melding() -> list[dict]:
    uit, dag = [], date.today().isoformat()
    for o in _doc()['orbis']:
        if o.get('state') != 'gekoppeld':
            continue
        p = _pct(o)
        over = max([x for x in DREMPELS if p is not None and p >= x] or [0])
        if over:
            v = f'{_vandaag(o):.1f}'.replace('.', ',')
            uit.append({'id': f"orbi-{o['id']}-{dag}-{over}", 'kind': 'orbi', 'go': 'orbi', 'urgent': over >= 90, 'at': '', 'title': f"{o['companyName']}: {p}% van de internetbundel gebruikt",
                        'text': f"{v} GB van {float(o.get('limitGb') or GRENS_GB):g} GB vandaag"})
        for s in o.get('sats') or []:
            if s['state'] == 'err':
                uit.append({'id': f"orbi-{o['id']}-{s['mac']}-{s.get('since') or dag}", 'kind': 'orbi', 'go': 'orbi', 'urgent': True, 'at': '', 'title': f"{o['companyName']}: Orbi '{s['name']}' heeft geen verbinding", 'text': s['text']})
    return uit


def _punten(o: dict, st: dict) -> list[dict]:
    p = []
    if o.get('state') != 'gekoppeld':
        return p
    pct = _pct(o)
    if pct is not None and pct >= 75:
        p.append({'level': 'err' if pct >= 90 else 'warn', 'text': f'Vandaag is {pct}% van de internetbundel gebruikt.'})
    for s in st.get('satellites') or []:
        if s['state'] != 'ok':
            p.append({'level': s['state'], 'text': f"{s['name']}: {s['text']}."})
    if (st.get('meter') or {}).get('on') is False:
        p.append({'level': 'warn', 'text': 'De datameter van de Orbi staat uit. Zonder datameter kan de app het verbruik niet volgen.', 'actie': 'meter'})
    elif 'datameter' in (st.get('missing') or []):
        p.append({'level': 'warn', 'text': 'Deze Orbi geeft geen dataverbruik door. Kijk op de beheerpagina of de datameter (Traffic Meter) aanstaat.', 'actie': 'meter'})
    if o.get('readTs') and time.time() - o['readTs'] > 3 * 3600:
        p.append({'level': 'warn', 'text': f"Laatst uitgelezen op {o.get('readAt')}. Staat {o['deviceName']} aan?"})
    return p


# ---------------------------------------------------------------- acties
def _uit(o: dict, detail: bool = False) -> dict:
    st = _stand(o['id'], float(o.get('readTs') or 0))
    d = {k: o.get(k) for k in ('id', 'companyId', 'companyName', 'name', 'address', 'deviceUid', 'deviceName', 'state', 'model', 'readAt', 'linkedAt', 'rebootAt', 'sats', 'nClients', 'meterOn')}
    d |= {'limitGb': float(o.get('limitGb') or GRENS_GB), 'today': _vandaag(o), 'pct': _pct(o), 'points': _punten(o, st), 'busy': ({**_BEZIG[o['id']], 'seconds': int(time.time() - _BEZIG[o['id']]['start'])} if o['id'] in _BEZIG else None), 'error': _FOUT.get(o['id'])}
    if detail:
        dagen = o.get('days') or {}
        reeks = [(date.today() - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
        d |= {'stand': st or None, 'days': [{'day': x, 'gb': dagen.get(x)} for x in reeks], 'usage': _meting(o)}
    return d


@api('ob.lijst')
def ob_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if b.get('fresh'):
        GEDEELD.lees_raw(SLEUTEL, 0)
    start(c.staat)
    return {'orbis': [_uit(o) for o in _doc()['orbis']], 'directie': is_directie(c.staat), 'component': bool(component(bool(b.get('fresh'))))}


@api('ob.status')
def ob_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return _uit(_o(b.get('id')), True)


@api('ob.script')
def ob_script(c: Ctx, b: dict) -> dict:
    """Het script voor het Datto-component (om te kopieren)."""
    import sys
    from pathlib import Path
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    return {'text': (basis / 'Justdata-orbi.ps1').read_text(encoding='utf-8-sig')}


def _prive_ip(t) -> str:
    try:
        a = ipaddress.IPv4Address(str(t or '').strip())
    except ValueError as e:
        raise ApiFout('Vul het lokale IP-adres van de Orbi in, bijvoorbeeld 192.168.1.1.') from e
    if not a.is_private or a.is_loopback:
        raise ApiFout('Dit is geen lokaal adres. De Orbi is alleen binnen het netwerk van de klant te bereiken.')
    return str(a)


def _limiet(x) -> float:
    try:
        g = float(str(x).replace(',', '.'))
    except ValueError as e:
        raise ApiFout('Vul de daggrens in GB in, bijvoorbeeld 20.') from e
    if not 0.5 <= g <= 10000:
        raise ApiFout('De daggrens moet tussen 0,5 en 10000 GB liggen.')
    return g


def _wachtwoord(b: dict) -> str:
    ww = str(b.get('password') or '')
    if not ww:
        raise ApiFout('Vul het beheerwachtwoord van de Orbi in.')
    return ww


def _koppelen(oid: str, ww: str) -> None:
    def fn():
        o = _init(_o(oid, True))
        _fase(oid, 'Inloggen op de Orbi en alles uitlezen...')
        _uitlezen(o['id'], ww)
        start(_STAAT.get('staat'))
    _werk(oid, 'koppelen', 'De computer bij de klant wordt voorbereid...', fn)


@api('ob.opslaan')
def ob_opslaan(c: Ctx, b: dict) -> dict:
    """{id?, companyId, companyName, name, address, deviceUid, deviceName, limitGb, password}: toevoegen of wijzigen. Het wachtwoord wordt niet bewaard in de app."""
    _zet_auth(c)
    _eis_directie(c)
    if b.get('companyId') in (None, '') or not b.get('deviceUid'):
        raise ApiFout('Kies de klant en een Windows-computer bij de klant.')
    velden = {'companyId': int(b['companyId']), 'companyName': str(b.get('companyName') or '')[:120], 'name': (str(b.get('name') or '').strip() or 'Orbi')[:60], 'address': _prive_ip(b.get('address')),
              'deviceUid': str(b['deviceUid']), 'deviceName': str(b.get('deviceName') or '')[:60], 'limitGb': _limiet(b.get('limitGb') or GRENS_GB)}
    _STAAT['staat'] = c.staat
    if b.get('id'):
        oud = _o(b['id'], True)
        anders = oud['address'] != velden['address'] or oud['deviceUid'] != velden['deviceUid']
        ww = _wachtwoord(b) if anders or oud.get('state') != 'gekoppeld' else str(b.get('password') or '')
        if ww and oud['id'] in _BEZIG:
            raise ApiFout('De app is nog bezig met deze Orbi. Wacht even en probeer het opnieuw.')
        if anders:
            velden |= {'state': 'nieuw', 'pub': None, 'basis': ''}
        _zet(oud['id'], **velden)
        oid = oud['id']
    else:
        ww = _wachtwoord(b)
        oid = secrets.token_hex(5)
        _wijzig(lambda d: d['orbis'].append({'id': oid, 'state': 'nieuw', **velden}))
    if ww:
        _koppelen(oid, ww)
    c.L(f"Orbi '{velden['name']}' van {velden['companyName']} {'gewijzigd' if b.get('id') else 'toegevoegd'}.")
    return {'id': oid}


@api('ob.weg')
def ob_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    o = _o(b.get('id'), True)
    _wijzig(lambda d: d.update(orbis=[x for x in d['orbis'] if x['id'] != o['id']]))
    _bewaar_stand(o['id'], {})
    _STAND.pop(o['id'], None)
    c.L(f"Orbi '{o['name']}' van {o['companyName']} uit de app gehaald.")
    return {'ok': True}


def _gekoppeld(b: dict) -> dict:
    o = _o(b.get('id'))
    if o.get('state') != 'gekoppeld':
        raise ApiFout('Deze Orbi is nog niet gekoppeld.')
    return o


@api('ob.lezen')
def ob_lezen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _STAAT['staat'] = c.staat
    o = _gekoppeld(b)
    _werk(o['id'], 'lezen', 'Orbi uitlezen...', lambda: _uitlezen(o['id']))
    return {'ok': True}


@api('ob.meten')
def ob_meten(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _STAAT['staat'] = c.staat
    o = _gekoppeld(b)

    def fn():
        try:
            _uitlezen(o['id'])   # dagtotaal en computers op hetzelfde moment, anders klopt 'overige apparaten' niet
        except ApiFout as e:
            log.info('Orbi uitlezen voor het meten: %s', e)
        _fase(o['id'], 'Dataverbruik op de computers meten...')
        _meten(o['id'])
    _werk(o['id'], 'meten', 'Dagtotaal van de Orbi ophalen...', fn)
    return {'ok': True}


@api('ob.herstart')
def ob_herstart(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _STAAT['staat'] = c.staat
    o = _gekoppeld(b)
    _werk(o['id'], 'herstart', 'Herstart sturen naar de Orbi...', lambda: _herstart(o['id']))
    c.L(f"Orbi '{o['name']}' van {o['companyName']} herstart.")
    return {'ok': True}


@api('ob.vast')
def ob_vast(c: Ctx, b: dict) -> dict:
    """{id, mac, ip, name}: vast IP-adres geven of wijzigen; {id, mac, remove: true}: weghalen."""
    _zet_auth(c)
    _STAAT['staat'] = c.staat
    o = _gekoppeld(b)
    mac = _mac(b.get('mac'))
    if not mac:
        raise ApiFout('Dit apparaat heeft geen geldig MAC-adres.')
    weg = bool(b.get('remove'))
    ip = '' if weg else str(b.get('ip') or '').strip()
    naam = re.sub(r'[^A-Za-z0-9 ._-]', '', str(b.get('name') or '')).strip()[:32] or 'apparaat'
    if not weg:
        _ip_toets(o, _stand(o['id']), mac, ip)
    _werk(o['id'], 'vast', 'Vast IP-adres weghalen...' if weg else f'Vast IP-adres {ip} instellen...', lambda: _reserveer(o['id'], mac, ip, naam))
    c.L(f"Orbi '{o['name']}' van {o['companyName']}: vast IP-adres van {naam} " + ('weggehaald.' if weg else f'ingesteld op {ip}.'))
    return {'ok': True}


@api('ob.meter')
def ob_meter(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _STAAT['staat'] = c.staat
    o = _gekoppeld(b)
    _werk(o['id'], 'meter', 'Datameter van de Orbi aanzetten...', lambda: _meter_aan(o['id']))
    c.L(f"Orbi '{o['name']}' van {o['companyName']}: datameter aangezet.")
    return {'ok': True}
