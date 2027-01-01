"""Datto EDR (voorheen Infocyte): meldingen (alerts) bekijken en afhandelen, en respons-acties op apparaten (isoleren,
isolatie opheffen en de andere respons-extensies van de eigen EDR-omgeving). Startscherm > Bewaking > Datto EDR; iedereen met
een Justdata-login (L1 en L2) ziet alles en mag alle acties doen. Koppelen (instance-URL + API-token) alleen de app-beheerder,
gedeeld via de verborgen SharePoint-lijst ('datto-edr').

API ('Pulse API', openbare OpenAPI-specificatie; de omgeving serveert hem ook op /explorer/openapi.json):
- basis https://<omgeving>.infocyte.com, alles onder /api/, header `Authorization: <token>` (zonder 'Bearer').
- LoopBack-filters: GET /api/Alerts?filter={"where":{...},"order":"createdOn DESC","limit":..,"skip":..}; /api/Agents,
  /api/extensions, /api/QuarantinedFiles, /api/ExtensionResponseDetails, /api/Alerts/{id}/comments.
- Respons-acties: POST /api/Agents/toggleIsolation (isoleren/opheffen) en POST /api/ExtensionResponses/execute (andere
  extensies); quarantaine POST /api/QuarantinedFiles/createRestoreFileJobs|createDeleteFileJobs?where=...; afhandelen
  POST /api/Alerts/archive|unarchive?where=... (varianten in `_ARCHIVEER`, werkende onthouden en gelogd).
- /api/targets/scan en /api/Addresses (oude InfocyteHUNTAPI) bestaan niet meer.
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
TOGGLE = {'toggle-isoleren': ISOLEER, 'toggle-opheffen': HERSTEL}   # isoleren/opheffen zonder extensie (Agents/toggleIsolation)
ERNST = ['critical', 'high', 'medium', 'low', 'info', 'suppressed']
ERNST_NL = {'critical': 'Kritiek', 'severe': 'Kritiek', 'high': 'Hoog', 'medium': 'Middel', 'low': 'Laag', 'info': 'Info', 'informational': 'Info',
            'suppressed': 'Onderdrukt'}


def actienaam(naam) -> str:
    """Vaste naam voor isoleren en opheffen. Datto hernoemt extensies (december 2026: 'Host Isolation [Win/Linux]'); op de exacte naam
    vergelijken liet de knoppen Isoleren en Isolatie opheffen verdwijnen. Andere namen blijven zoals Datto ze geeft."""
    vol = str(naam or '').strip()
    kaal = re.sub(r'\s+', ' ', re.sub(r'[\[(][^\])]*[\])]', ' ', vol)).strip().lower()
    if re.fullmatch(r'(host|device|endpoint|agent) isolation|isolate (host|device|endpoint|agent)', kaal):
        return ISOLEER
    if re.fullmatch(r'(host|device|endpoint|agent) isolation (restore|release|removal)|(restore|release|undo) (host |device |endpoint |agent )?isolation', kaal):
        return HERSTEL
    return vol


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
    if r.status_code == 401:
        raise ApiFout('Datto EDR weigert het API-token: het is verlopen of ingetrokken (een token geldt een jaar). De app-beheerder zet een nieuw token bij Instellingen > Datto EDR.', 401)
    if r.status_code == 403:
        raise ApiFout('Het API-token van Datto EDR mag deze actie niet. Het token zelf werkt wel: laat de app-beheerder een token gebruiken van een gebruiker met genoeg rechten in Datto EDR.', 403)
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
        try:
            sw = _req('GET', '/explorer/openapi.json', pogingen=1)
        except ApiFout:
            sw = _req('GET', '/explorer/swagger.json')
        paden = {re.sub(r'^/api(?=/)', '', p) for p in ((sw or {}).get('paths') or {})}
        if 'swagger' not in _GELOGD:
            _GELOGD.add('swagger')
            log.info('Datto EDR swagger: %d paden; respons/quarantaine: %s', len(paden),
                     sorted(p for p in paden if re.search(r'isolat|ExtensionResponses/execute|quarant|Alerts/(archive|unarchive)|scan$', p, re.I))[:60])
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
    if a.get('suppressed') is True or s == 'suppressed':   # Datto EDR: 'Suppressed' (onderdrukt door een regel)
        return 'suppressed'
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


def _plat(d, pad: str = '', uit: dict | None = None, diepte: int = 0) -> dict:
    """Geneste velden plat maken: {'data.file.path': 'C:\\...'}; lijsten met index. Begrensd (200 sleutels, diepte 5)."""
    uit = {} if uit is None else uit
    if len(uit) >= 200 or diepte > 5:
        return uit
    if isinstance(d, str) and d[:1] in '{[' and diepte:
        try:
            d = json.loads(d)
        except ValueError:
            pass
    if isinstance(d, dict):
        for k, w in d.items():
            _plat(w, f'{pad}.{k}' if pad else str(k), uit, diepte + 1)
    elif isinstance(d, list):
        for i, w in enumerate(d[:20]):
            _plat(w, f'{pad}.{i}', uit, diepte + 1)
    elif d not in (None, '') and pad:
        uit[pad] = d
    return uit


def _zoek(plat: dict, patroon: str, niet: str = r'(^|\.)(id|.*Id)$') -> str:
    """Eerste waarde waarvan de (laatste) sleutelnaam op het patroon lijkt, bijv. r'threat|malware' -> 'TR/W32.Agent'."""
    for k, w in plat.items():
        laatste = k.split('.')[-1]
        if re.search(patroon, laatste, re.I) and not re.search(niet, laatste) and isinstance(w, (str, int, float)) and str(w).strip():
            return str(w).strip()
    return ''


def _vorm_alert(a: dict) -> dict:
    from . import h_edruitleg as U
    host = str(_v(a, 'hostname', 'hostName', 'host', 'agentHostname', 'target.hostname', standaard='') or '')
    sev = _ernst(a)
    p = _plat({k: a.get(k) for k in ('data', 'responseData', 'search') if a.get(k) not in (None, '', [], {})})
    if p and 'alert-data' not in _GELOGD:   # één keer: welke sleutels de omgeving in data/responseData zet (geen waarden, behalve actiewoorden)
        _GELOGD.add('alert-data')
        log.info('Datto EDR-alert data/responseData: sleutels %s; acties %s', sorted(p)[:200],
                 {k: str(w)[:60] for k, w in p.items() if re.search(r'action|status|result|quarant|disposition|response|success', k, re.I)})
    naam = str(_v(a, 'name', 'threatName', 'title', 'ruleName', 'flagName', standaard='') or '')
    dreiging_naam = str(_v(a, 'threatName', 'malwareName', 'detectionName', standaard='') or _zoek(p, r'^(threat|malware|detection|virus|infection|signature)(_?name)?$') or '')   # niet 'detectionEngine': dat is de naam van de scanner
    from .h_edrduiding import RAPPORT, soort_bron
    rapport = next((x for x in (dreiging_naam, str(_v(a, 'flagName', standaard='') or '')) if x.strip().lower() in RAPPORT), '')   # 'Good', 'Low Risk': hoe Datto het bestand kent, geen dreiging
    if dreiging_naam.strip().lower() in RAPPORT:
        dreiging_naam = ''
    pad = str(_v(a, 'path', 'filePath', 'file.path', 'processPath', standaard='') or _zoek(p, r'^(path|filepath|file_path|fullpath|filename|file|imagepath|objectpath)$') or '')
    proces = str(_v(a, 'processName', 'process', 'commandLine', 'commandline', standaard='') or _zoek(p, r'^(process|processname|commandline|cmdline|parentprocess)$') or '')
    gebruiker = str(_v(a, 'username', 'user', 'accountName', standaard='') or _zoek(p, r'^(user|username|account|accountname|owner)$') or '')
    sha = str(_v(a, 'sha1', 'sha256', 'hash', standaard='') or _zoek(p, r'^sha1$') or _zoek(p, r'^sha256$') or _zoek(p, r'^(hash|filehash|md5)$') or a.get('fileRepId') or '')
    bron_naam = str(_v(a, 'sourceName', 'source', standaard='') or '')
    if not dreiging_naam and naam and re.match(r'^[A-Z]{2,8}/', naam):
        dreiging_naam = naam
    uit = {'id': str(_v(a, 'id', standaard='')), 'name': naam or str(a.get('description') or 'Melding')[:140],
           'severity': sev, 'severityLabel': ERNST_NL.get(sev, sev), 'hostname': host,
           'org': str(_v(a, 'organizationName', 'organization.name', 'orgName', 'customerName', standaard='') or ''),
           'location': str(_v(a, 'locationName', 'location.name', 'targetGroupName', 'targetGroup.name', standaard='') or ''),
           'type': str(_v(a, 'type', 'alertType', 'objectType', 'category', standaard='') or ''),
           'path': pad, 'process': proces, 'user': gebruiker, 'sha1': sha,
           'score': _v(a, 'threatScore', 'score', standaard=None),
           'flag': str(_v(a, 'flagName', 'flagname', standaard='') or ''),
           'created': _tijd(_v(a, 'createdOn', 'created', 'createdAt', 'eventTime', 'timestamp')), 'createdRaw': str(_v(a, 'createdOn', 'created', 'createdAt', standaard='')),
           # eventTime = wanneer het op de computer gebeurde; createdOn = wanneer Datto EDR de melding maakte (kan later zijn, bijv. na een scan)
           'event': _tijd(_v(a, 'eventTime', 'data.eventTime', standaard='')) if _v(a, 'eventTime', 'data.eventTime', standaard='') else '',
           'archived': bool(_v(a, 'archived', standaard=False)), 'agentId': str(_v(a, 'agentId', 'hostId', standaard='') or ''),
           'locationId': str(_v(a, 'locationId', 'location.id', standaard='') or ''),
           'targetGroupId': str(_v(a, 'targetGroupId', 'targetId', standaard='') or ''),
           'ip': str(a.get('ip') or ''), 'source': bron_naam, 'sourceType': str(a.get('sourceType') or ''), 'signal': str(a.get('signal') or ''),
           'threat': dreiging_naam, 'mitre': U.mitre(str(a.get('mitreTactic') or ''), str(a.get('mitreId') or '')),
           'avRatio': str(a.get('avRatio') or '') if a.get('avRatio') not in (None, '', 0) else '',
           'signed': a.get('signed') if isinstance(a.get('signed'), bool) else None,
           'ruleId': str(_v(a, 'ruleId', 'data.ruleId', standaard='') or ''), 'scanId': str(a.get('scanId') or ''), 'itemId': str(a.get('itemId') or ''),
           'description': str(_v(a, 'description', 'details', 'summary', standaard='') or '')[:4000]}
    uit['uitkomst'] = U.uitkomst(a)
    uit['dreiging'] = U.dreiging(dreiging_naam)
    uit['plek'] = U.plek(pad)
    uit['bron'] = U.bron(bron_naam, uit['type'])
    uit['rule'] = str(_v(a, 'ruleName', 'data.ruleName', standaard='') or (bron_naam if uit['ruleId'] else '') or '')
    uit['rated'] = RAPPORT.get(rapport.strip().lower(), '')
    if uit['flag'].strip().lower() in RAPPORT:
        uit['flag'] = ''
    uit['kind'] = soort_bron(uit)   # 'av': een exclusion helpt; anders is een onderdrukkingsregel in Datto EDR nodig
    av_naam = _zoek(p, r'^avthreatname$') or ''
    if uit['kind'] == 'dns':   # daar staat het geblokkeerde adres in, en er is geen bestand om in quarantaine te zetten
        uit['site'] = str(_zoek(p, r'^(url|domain)$') or av_naam)[:200]
        if uit['uitkomst']['code'] in ('quarantaine', 'verwijderd', ''):
            uit['uitkomst'] = {'code': 'geblokkeerd', 'label': 'Website geblokkeerd', 'kleur': 'g', 'bron': 'Datto', 'mislukt': False}
    elif av_naam and not dreiging_naam and av_naam.strip().lower() not in RAPPORT and not uit['ruleId']:
        uit['threat'], uit['dreiging'] = av_naam, U.dreiging(av_naam)
        uit['kind'] = soort_bron(uit)
    return uit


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
    from .h_edropruim import dagen_stil
    return {'id': str(_v(g, 'id', standaard='')), 'hostname': str(_v(g, 'hostname', 'hostName', 'name', standaard='') or ''),
            'licenses': lic_van(g),
            'ip': str(_v(g, 'ipstring', 'ip', 'ipAddress', standaard='') or ''), 'os': str(_v(g, 'osVersion', 'os', 'operatingSystem', standaard='') or ''),
            'active': bool(_v(g, 'active', standaard=True)), 'lastSeen': _tijd(_v(g, 'heartbeat', 'lastSeen', 'lastCheckIn', standaard='')),
            'seenDays': dagen_stil(_v(g, 'heartbeat', 'lastSeen', 'lastCheckIn', standaard=None)), 'marked': g.get('markedForUninstall') is True,
            'rmmUid': str((g.get('data') or {}).get('rmmUid') or '') if isinstance(g.get('data'), dict) else '',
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
    from . import h_edrduiding as D
    for a, r in zip(uit, ruw):
        try:
            a['oordeel'] = D.kort(a, r)
        except Exception as e:  # noqa: BLE001  (de lijst moet altijd te zien zijn)
            log.info('EDR-duiding in de lijst: %s: %s', type(e).__name__, str(e)[:120])
            a['oordeel'] = None
    uit = D.samen(uit)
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


class Agenten:
    """De agent bij een computernaam. Dezelfde naam komt vaker voor (andere klant, of een oude agent na herinstallatie): daarom eerst op agent-id."""

    def __init__(self, agents: list[dict]):
        self.per_id = {g['id']: g for g in agents if g.get('id')}
        self.per_naam: dict = {}
        for g in agents:
            self.per_naam.setdefault(_host(g.get('hostname')), []).append(g)

    def dubbel(self, host) -> bool:
        return len(self.per_naam.get(_host(host)) or []) > 1

    def toon(self, host, aid='', rmm_uid='') -> dict | None:
        """Om te laten zien: op id, anders op naam (bij een dubbele naam degene die het laatst is gezien)."""
        if aid and str(aid) in self.per_id:
            return self.per_id[str(aid)]
        rij = self.per_naam.get(_host(host)) or []
        if rmm_uid:
            rij = [g for g in rij if g.get('rmmUid') == rmm_uid] or rij
        return min(rij, key=lambda g: (not g.get('active'), g['seenDays'] if g.get('seenDays') is not None else 99999)) if rij else None

    def strikt(self, host, aid='', loc='') -> tuple[dict | None, str]:
        """Voor een actie: (agent, '') of (None, reden). Gokt nooit tussen computers met dezelfde naam."""
        if aid and str(aid) in self.per_id:
            return self.per_id[str(aid)], ''
        rij = self.per_naam.get(_host(host)) or []
        if len(rij) > 1 and loc:
            rij = [g for g in rij if g.get('locationId') == loc] or rij
        if len(rij) > 1:
            return None, (f'{host} staat {len(rij)} keer in Datto EDR. Om niet de verkeerde computer te raken start de app niets: open de juiste bij '
                          'Datto EDR > Per klant en apparaat en doe het daar.')
        if not rij:
            return None, f'{host} heeft geen agent in Datto EDR (of de agent is verwijderd); een respons-actie kan dan niet.'
        if loc and rij[0].get('locationId') and rij[0]['locationId'] != loc:
            return None, f'De agent van deze melding staat niet meer in Datto EDR. Er is wel een computer met de naam {host} bij een andere klant; daar doet de app niets.'
        return rij[0], ''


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
    zoek = Agenten(agents)
    try:
        dos = _dossier()
    except ApiFout as e:
        log.info('Datto EDR-dossier: %s', e)
        dos = {'alerts': {}, 'acties': []}
    qk = _q_kaart()
    lopend: dict = {}
    for x in dos['acties']:
        if x.get('state') == 'bezig':
            lopend[_host(x.get('host'))] = lopend.get(_host(x.get('host')), 0) + 1
    uit = []
    for a in lijst:
        g = zoek.toon(a['hostname'], a.get('agentId')) or {}
        r = rmm.get(_host(a['hostname']))
        x = dos['alerts'].get(a['id'])
        a = _met_pc(a, x)
        uit.append({**_met_dossier_uitkomst(a, x, qk), 'isolated': g.get('isolated', False), 'agentOnline': g.get('active'),
                    'org': _klant({**g, **{k: v for k, v in a.items() if v}}, r, loc), 'rmm': r, 'dossier': _kort_dossier(x)})
    tel = {k: sum(1 for a in uit if a['severity'] == k) for k in ERNST}
    return {'configured': True, 'alerts': uit, 'counts': {**tel, 'total': len(uit), 'isolated': sum(1 for g in agents if g['isolated']),
                                                          'hosts': len({_host(a['hostname']) for a in uit}), 'running': sum(lopend.values()),
                                                          'todo': sum(1 for a in uit if not (a.get('uitkomst') or {}).get('code'))},
            'running': lopend, 'orgs': sorted({a['org'] for a in uit if a['org']}), 'at': datetime.now().strftime('%H:%M'), 'url': _sleutels()['url']}


def _met_pc(a: dict, x: dict | None) -> dict:
    """Is de computer al gecontroleerd, dan telt dat mee in het oordeel in de lijst (en dus ook bij samen afhandelen)."""
    from . import h_edrduiding as D
    pc = ((x or {}).get('pc') or {}).get('data')
    return {**a, 'oordeel': D.kort(a, None, pc, set(a['oordeel'].get('gezien') or ()))} if pc and a.get('oordeel') else a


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
    g = Agenten(_agents()).toon(a['hostname'], a.get('agentId'))
    r = _rmm_kaart().get(_host(a['hostname']))
    bedrijf = None
    if r:
        try:
            bedrijf = h_rmm._bedrijf(r['siteUid'], r['site'])
        except ApiFout:
            bedrijf = None
    from . import h_edruitleg as U
    try:
        dos = _dossier()
    except ApiFout:
        dos = {'alerts': {}, 'acties': []}
    acties = _acties_bijwerken([x for x in dos['acties'] if aid in (x.get('alertIds') or []) or (_host(x.get('host')) == _host(a['hostname']) and x.get('at', '') >= _iso_min(a))])
    if any(x.get('kind') == 'isolatie' for x in acties):
        g = Agenten(_agents()).toon(a['hostname'], (g or {}).get('id')) or g
    acties += _edr_taken(a, g, {x.get('task') for x in acties})
    try:
        dos = _dossier()   # de stand van zojuist afgeronde acties telt meteen mee
    except ApiFout:
        pass
    a = _met_dossier_uitkomst(a, dos['alerts'].get(aid), _q_kaart())
    q, q_fout = _quarantaine_van(g, a)
    andere = sum(1 for x in _alerts() if _host(x['hostname']) == _host(a['hostname']) and x['id'] != a['id'])
    return {'alert': a, 'fields': velden, 'agent': g, 'rmm': r, 'company': bedrijf, 'tickets': _tickets_bij(a['hostname'], f"{a['name']} {a.get('rule') or ''}"),
            'actions': _respons_extensies(), 'url': _sleutels()['url'], 'dossier': dos['alerts'].get(aid) or {},
            'acties': [{**y, 'uitleg': uitleg_uitvoer(y.get('extension'), y.get('output'), y.get('state'))} for y in acties],
            'quarantine': q, 'quarantineError': q_fout, 'quarantineReady': Q.gereed(), 'others': andere, 'advies': U.advies(a, g, acties, q, andere + 1),
            'evidenceHint': _bewijs_uitleg(acties), 'comments': _opmerkingen(aid)}


# Archiveren (afhandelen) is niet gedocumenteerd: varianten, de werkende wordt onthouden
_ARCHIVEER = [
    ('archive-where', lambda aid, aan: ('POST', f'/api/Alerts/{"archive" if aan else "unarchive"}', None)),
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
            if naam == 'archive-where':   # officieel: POST /api/Alerts/archive?where={"id":..} zonder body (204)
                _req('POST', pad, params={'where': json.dumps({'id': aid})})
            elif naam == 'update':   # LoopBack updateAll: ?where={"id":..} met body {archived}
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
    Datto EDR), optioneel met de Autotask-tickets erbij (oplossing = de notitie, tijd op jouw naam, Complete). undo = terugzetten.
    alleenAi: een hele groep 'dit was het AI-programma' in een keer; de server kijkt zelf opnieuw en laat alles staan wat er niet eenduidig bij hoort."""
    from .context import API
    _zet_auth(c)
    alle_ids = list(dict.fromkeys(str(i) for i in (b.get('ids') or []) if str(i)))
    ids = alle_ids[:500]
    if not ids:
        raise ApiFout('Kies de meldingen.')
    terug = bool(b.get('undo'))
    apart = 0
    if b.get('alleenAi') and not terug:
        dos_nu = _dossier()['alerts']
        goed = {a['id'] for a in _alerts(False, True) if (_met_pc(a, dos_nu.get(a['id'])).get('oordeel') or {}).get('code') == 'ai'}
        apart = sum(1 for i in ids if i not in goed)
        ids = [i for i in ids if i in goed]
        if not ids:
            raise ApiFout('Geen van deze meldingen hoort nog zeker genoeg bij het AI-programma. Ververs de lijst en bekijk ze los.')
    notitie = str(b.get('note') or '').strip()
    reden = str(b.get('reason') or '') if not terug else ''
    ok, fouten = [], []
    teruggezet = 0
    if b.get('restore') and not terug:   # vals alarm: eerst de bestanden van deze meldingen terug uit quarantaine
        try:
            teruggezet, q_fout = _terugzetten_voor(c, ids)
            fouten += q_fout
        except ApiFout as e:
            fouten.append(f'terugzetten uit quarantaine: {e}')

    def een(aid):
        try:
            _archiveer(aid, not terug)
            return aid, None
        except ApiFout as e:
            return aid, str(e)[:200]
    def rond(rij):
        with ThreadPoolExecutor(max_workers=4) as ex:
            for aid, fout in ex.map(een, rij):
                (niet.append(f'{aid}: {fout}') if fout else ok.append(aid))
    niet: list[str] = []
    rond(ids[:4])
    if ok or len(ids) <= 4:
        rond(ids[4:])
    else:   # de eerste vier lukken geen van alle: dan niet nog honderden keren proberen
        niet.append(f'de andere {len(ids) - 4} zijn niet geprobeerd')
    fouten += niet[:5] + ([f'en nog {len(niet) - 5} andere'] if len(niet) > 5 else [])
    if len(alle_ids) > 500:
        fouten.append(f'{len(alle_ids) - 500} meldingen staan nog open: de app doet er 500 per keer. Doe het daarna nog een keer')
    _CACHE.pop(('alerts', False), None)
    _CACHE.pop(('alerts', True), None)
    if ok:
        wie = _wie(c)

        def doe(d):
            for aid in ok:
                x = _dos(d, aid)
                if terug:
                    x.update({'status': 'bezig', 'by': wie, 'reason': '', 'handledBy': '', 'handledAt': '', 'handledNote': ''})
                    _geschiedenis(x, wie, 'weer opengezet')
                else:
                    x.update({'status': 'afgehandeld', 'reason': REDEN.get(reden, reden)[:80] if reden else 'Afgehandeld', 'handledBy': wie,
                              'handledAt': _nu(), 'handledNote': notitie[:2000 if len(ok) <= 10 else 400]})   # bij honderden tegelijk kort houden: het dossier is een gedeeld item
                    _geschiedenis(x, wie, 'afgehandeld' + (f" ({REDEN.get(reden, reden)})" if reden else ''))
        try:
            _dossier_schrijf(doe)
        except ApiFout as e:
            log.info('Datto EDR: afhandeling niet in het dossier: %s', e)
        tekst = f'Weer opengezet door {wie}.' if terug else (f"Afgehandeld door {wie}: {REDEN.get(reden, reden) if reden else 'afgehandeld'}." + (f' {notitie}' if notitie else ''))
        with ThreadPoolExecutor(max_workers=4) as ex:   # ook zichtbaar in Datto EDR zelf (opmerking bij de melding)
            list(ex.map(lambda aid: _opmerking(aid, tekst), ok[:25]))
    tickets, dicht = {}, []
    sluit = [int(t) for t in (b.get('closeTickets') or []) if str(t).isdigit()]
    if sluit and not terug and ok:
        tekst = notitie or 'Melding van Datto EDR beoordeeld en afgehandeld.'
        try:
            r = API['sd.afsluiten'](c, {'items': [{'id': t, 'text': tekst, 'minutes': int(b.get('minutes') or 15), 'end': b.get('end') or 'complete'} for t in sluit]})
        except ApiFout as e:   # D3: de meldingen zijn al afgehandeld; het ticket is dan een deelresultaat (melden), geen fout van het geheel
            r = {'results': [{'id': t, 'ok': False, 'error': str(e)[:200]} for t in sluit]}
        res = r.get('results') or []
        dicht = [x.get('id') for x in res if x.get('ok')]
        tickets = {'ok': len(dicht), 'failed': sum(1 for x in res if not x.get('ok')),
                   'errors': [f"Ticket {x.get('number') or x.get('id')}: {x.get('error') or 'niet afgerond'}" for x in res if not x.get('ok')][:10]}
    wat = 'teruggezet (weer open)' if terug else 'afgehandeld'
    c.L(f'Datto EDR: {len(ok)} melding(en) {wat}' + (f" ({REDEN.get(reden, reden)})" if reden else '')
        + (f', terugzetten van {teruggezet} bestand(en) uit quarantaine aangevraagd' if teruggezet else '') + (f', {len(ids) - len(ok)} niet' if len(ids) > len(ok) else '') + (f', {apart} apart gehouden' if apart else '')
        + (f". Notitie: {notitie[:300].rstrip('.')}" if notitie else '') + '.')
    return {'ok': len(ok), 'errors': fouten, 'tickets': tickets, 'ticketId': b.get('ticketId'), 'restored': teruggezet, 'apart': apart,
            'closedTickets': dicht}   # D3: deze tickets zijn net afgerond: geen nieuwe timer of registratie erop (h_ticketlog.na_actie)


# ---------------------------------------------------------------- dossier: status, notities en gevolgde acties (v2.155)
# Gedeeld (iedereen bij Justdata ziet hetzelfde): GEDEELD 'edr-dossier' = {'alerts': {id: {...}}, 'acties': [...]}.
# alerts[id] = {status: nieuw|bezig|afgehandeld, by, at, notes: [{by, at, t}], reason, handledBy, handledAt, history: [{by, at, t}]}
# acties = [{id, at, by, host, agentId, alertIds, extension, extId, args, task, state: bezig|klaar|mislukt|onbekend, status, message, done, output}]
DOSSIER = 'edr-dossier'
REDEN = {'opgelost': 'Opgelost (dreiging weg of in quarantaine)', 'valsalarm': 'Vals alarm (onterecht)', 'geaccepteerd': 'Bekend en geaccepteerd',
         'dubbel': 'Dubbele melding (zelfde voorval)', 'anders': 'Anders'}


def _wie(c: Ctx) -> str:
    a = getattr(c.staat, 'auth', None)
    return (getattr(a, 'naam', '') or str(((getattr(a, 'account', None) or {}).get('username')) or '') or 'onbekend')[:80]


def _nu() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M')


def _dossier(vers: bool = False) -> dict:
    d = GEDEELD.lees_json(DOSSIER, 0 if vers else 20, {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault('alerts', {})
    d.setdefault('acties', [])
    for x in d['acties']:   # eerder vastgelegd met de nieuwe Datto-naam: ook als isoleren/opheffen herkennen
        if isinstance(x, dict) and x.get('extension'):
            x['extension'] = actienaam(x['extension'])
    return Q.gelijk(d)


def _dossier_schrijf(fn) -> dict:
    """Vers lezen, wijzigen en terugschrijven (anders overschrijf je wat een collega net vastlegde). Ruimt oud op."""
    with _lock:
        d = _dossier(True)
        fn(d)
        grens = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
        d['alerts'] = {k: v for k, v in d['alerts'].items() if str(v.get('at') or '9') >= grens}
        if len(d['alerts']) > 3000:
            d['alerts'] = dict(sorted(d['alerts'].items(), key=lambda kv: str(kv[1].get('at') or ''))[-3000:])
        d['acties'] = [x for x in d['acties'] if str(x.get('at') or '9') >= grens][-500:]
        GEDEELD.schrijf_raw(DOSSIER, d)
        return d


def _dos(d: dict, aid: str) -> dict:
    return d['alerts'].setdefault(str(aid), {'status': 'nieuw', 'notes': [], 'history': [], 'at': _nu()})


def _geschiedenis(x: dict, wie: str, tekst: str) -> None:
    x.setdefault('history', []).append({'by': wie, 'at': _nu(), 't': tekst[:300]})
    x['history'] = x['history'][-40:]
    x['at'] = _nu()


Q_EIGEN = {'code': 'quarantaine', 'label': 'In quarantaine gezet', 'kleur': 'g', 'bron': 'Justdata beheer', 'mislukt': False}
Q_UIT = {'teruggezet': {'code': 'teruggezet', 'label': 'Teruggezet uit quarantaine', 'kleur': 'b', 'bron': 'Justdata beheer', 'mislukt': False},
         'verwijderd': {'code': 'verwijderd', 'label': 'Verwijderd uit quarantaine', 'kleur': 'g', 'bron': 'Justdata beheer', 'mislukt': False}}


Q_STAAT_UIT = {
    'in quarantaine': {'code': 'quarantaine', 'label': 'In quarantaine gezet', 'kleur': 'g', 'bron': 'Datto AV', 'mislukt': False},
    'teruggezet': Q_UIT['teruggezet'], 'verwijderd': Q_UIT['verwijderd'],
    'terugzetten aangevraagd': {'code': 'teruggezet', 'label': 'Terugzetten aangevraagd (wacht op de agent)', 'kleur': 'b', 'bron': 'Datto EDR', 'mislukt': False},
    'verwijderen aangevraagd': {'code': 'verwijderd', 'label': 'Verwijderen aangevraagd (wacht op de agent)', 'kleur': 'b', 'bron': 'Datto EDR', 'mislukt': False}}


def _q_kaart() -> dict:
    """{alertId: stand} uit de quarantainelijst van Datto EDR (QuarantinedFiles heeft alertId): zo is per melding zeker of het
    bestand in quarantaine staat, is teruggezet of verwijderd. 60 s onthouden; leeg als de omgeving het niet geeft."""
    item = _CACHE.get('q-kaart')
    if item and time.time() - item[0] < 60:
        return item[1]
    kaart: dict = {}
    pad = _q_pad()
    if pad:
        try:
            r = _req('GET', pad, params=_flt(order='createdOn DESC', limit=1000), timeout=30, pogingen=1)
            for x in r if isinstance(r, list) else []:
                if isinstance(x, dict) and x.get('alertId') and str(x['alertId']) not in kaart:
                    kaart[str(x['alertId'])] = _q_staat(str(x.get('status') or ''))
        except ApiFout as e:
            log.info('Datto EDR: quarantainelijst: %s', e)
    _CACHE['q-kaart'] = (time.time(), kaart)
    return kaart


def _met_dossier_uitkomst(a: dict, x: dict | None, qk: dict | None = None) -> dict:
    """Wat er met het bestand van de melding is gebeurd: eerst de quarantainelijst van Datto EDR (zeker), dan wat via de app is
    gedaan (teruggezet/verwijderd), anders wat Datto bij de detectie meldde."""
    staat = (qk or {}).get(a.get('id'))
    q = (x or {}).get('q')
    u = None
    if q == 'opgesloten':   # zelf in quarantaine gezet (h_edrq), na wat Datto deed
        u = Q_EIGEN
    elif staat in Q_STAAT_UIT:
        u = Q_STAAT_UIT[staat]
        if staat == 'in quarantaine' and q in Q_UIT:   # via de app gevraagd, de agent heeft het nog niet gedaan
            u = Q_STAAT_UIT['terugzetten aangevraagd' if q == 'teruggezet' else 'verwijderen aangevraagd']
    elif q in Q_UIT:
        u = Q_UIT[q]
    return {**a, 'uitkomst': u, 'uitkomstDatto': a.get('uitkomst')} if u else a


def _q_markeer(c: Ctx, host: str, paden: set, alert_ids: list[str], wat: str) -> None:
    """Meldingen waarvan het bestand (zelfde pad op hetzelfde apparaat) uit quarantaine is teruggezet/verwijderd: dat in het dossier."""
    paden = {str(p).lower() for p in paden if p}
    ids = set(alert_ids)
    for a in _alerts() + _alerts(True):
        if _host(a.get('hostname')) == _host(host) and str(a.get('path') or '').lower() in paden:
            ids.add(a['id'])
    if not ids:
        return
    wie = _wie(c)

    def doe(d):
        for aid in ids:
            x = _dos(d, aid)
            x['q'] = wat
            _geschiedenis(x, wie, f'bestand {wat} uit quarantaine')
    try:
        _dossier_schrijf(doe)
    except ApiFout as e:
        log.info('Datto EDR: quarantainestand niet in het dossier: %s', e)


def _kort_dossier(x: dict | None) -> dict | None:
    if not x:
        return None
    return {'status': x.get('status') or 'nieuw', 'by': x.get('by') or '', 'notes': len(x.get('notes') or []), 'reason': x.get('reason') or '',
            'handledBy': x.get('handledBy') or '', 'handledAt': x.get('handledAt') or '', 'last': (x.get('notes') or [{}])[-1].get('t', '')[:140], 'q': x.get('q') or ''}


@api('edr.notitie')
def edr_notitie(c: Ctx, b: dict) -> dict:
    """{ids, text}: notitie bij een of meer meldingen (gedeeld, met naam en tijd)."""
    _zet_auth(c)
    ids = [str(i) for i in (b.get('ids') or [b.get('id')]) if i][:200]
    tekst = str(b.get('text') or '').strip()
    if not ids or len(tekst) < 2:
        raise ApiFout('Schrijf de notitie.')
    wie = _wie(c)

    def doe(d):
        for aid in ids:
            x = _dos(d, aid)
            x.setdefault('notes', []).append({'by': wie, 'at': _nu(), 't': tekst[:2000]})
            x['at'] = _nu()
    _dossier_schrijf(doe)
    in_edr = sum(1 for aid in ids[:25] if _opmerking(aid, f'{wie}: {tekst}'))
    c.L(f'Datto EDR: notitie bij {len(ids)} melding(en): {tekst[:200]}')
    return {'ok': len(ids), 'inEdr': in_edr}


@api('edr.oppakken')
def edr_oppakken(c: Ctx, b: dict) -> dict:
    """{ids, los?}: 'Ik pak dit op' (status in behandeling op jouw naam) of loslaten (weer nieuw)."""
    _zet_auth(c)
    ids = [str(i) for i in (b.get('ids') or [b.get('id')]) if i][:500]
    wie = _wie(c)
    los = bool(b.get('los'))

    def doe(d):
        for aid in ids:
            x = _dos(d, aid)
            x['status'], x['by'] = ('nieuw', '') if los else ('bezig', wie)
            _geschiedenis(x, wie, 'losgelaten' if los else 'opgepakt')
    _dossier_schrijf(doe)
    return {'ok': len(ids), 'by': '' if los else wie}


def _actie_vastleggen(c: Ctx, host: str, agent: dict | None, e: dict, args: dict, taak: str, alert_ids: list[str], ticket, soort: str = 'task') -> dict:
    x = {'id': f'{int(time.time() * 1000):x}', 'at': _nu(), 'by': _wie(c), 'host': host, 'agentId': (agent or {}).get('id') or '',
         'alertIds': alert_ids[:50], 'extension': e['name'], 'extId': e['id'], 'args': args, 'task': taak, 'kind': soort, 'state': 'bezig' if taak else 'onbekend',
         'status': '' if taak else 'gestart (Datto EDR gaf geen taaknummer terug: volg het in Datto EDR > Tasks)', 'message': '', 'done': '', 'ticketId': ticket, 'check': time.time()}

    def doe(d):
        d['acties'].append(x)
        for aid in alert_ids:
            y = _dos(d, aid)
            if y.get('status') == 'nieuw':
                y['status'], y['by'] = 'bezig', x['by']
            _geschiedenis(y, x['by'], f"respons-actie {e['name']} gestart")
        Q.registreer(d, x)
    try:
        _dossier_schrijf(doe)
    except ApiFout as fout:   # de actie loopt al in Datto EDR; alleen het vastleggen in de app mislukte
        log.info('Datto EDR: actie niet vastgelegd in het dossier: %s', fout)
    return x


def _iso_min(a: dict) -> str:
    """'12-12-2026 08:11' -> '2026-12-12 08:11' (zelfde vorm als 'at' in het dossier), voor vergelijken."""
    m = re.match(r'(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2})', str(a.get('created') or ''))
    return f'{m[3]}-{m[2]}-{m[1]} {m[4]}:{m[5]}' if m else ''


STATUS_NL = {r'complet|success|finish|done': 'voltooid', r'running|progress|started|active|processing': 'bezig op het apparaat',
             r'queue|pending|waiting|scheduled|created|new': 'wacht op de agent (start bij de volgende check-in)', r'fail|error': 'mislukt',
             r'cancel|abort': 'geannuleerd', r'timeout|timed out|expired': 'verlopen (agent niet bereikbaar)'}


def _staat(status: str, klaar: bool, fout: str) -> str:
    t = f'{status} {fout}'.lower()
    if re.search(r'fail|error|cancel|timeout|timed out|abort', t):
        return 'mislukt'
    if klaar or re.search(r'complet|success|done|finished|ended', t):
        return 'klaar'
    return 'bezig'


def _taak(tid: str) -> dict:
    """Status van een taak in Datto EDR (usertask): {state, status, message, done, output, link, progress}."""
    t = None
    for pad in (f'/api/usertasks/{tid}', f'/api/userTasks/{tid}', f'/api/UserTasks/{tid}'):
        try:
            t = _req('GET', pad, timeout=20, pogingen=1) or {}
            break
        except ApiFout as e:
            if e.status not in (400, 404, 422, 500):
                raise
    if t is None:
        return {'state': 'onbekend', 'status': 'taak niet gevonden in Datto EDR', 'message': '', 'done': '', 'output': '', 'link': ''}
    _log_velden('taak', t)
    p = _plat(t)
    status = str(_v(t, 'status', 'state', standaard='') or '')
    klaar = _v(t, 'endedOn', 'completedOn', 'endedAt', 'completed', standaard=None)
    fout = str(_v(t, 'error', 'errorMessage', 'failureReason', standaard='') or '')
    melding = str(_v(t, 'message', 'statusMessage', standaard='') or fout)[:500]
    uitvoer = '\n'.join(str(w)[:2000] for k, w in p.items() if re.search(r'(^|\.)(output|log|stdout|result|results|messages?)(\.\d+)?$', k, re.I) and isinstance(w, str))[:6000]
    link = next((str(w) for k, w in p.items() if isinstance(w, str) and re.match(r'https?://', w) and re.search(r'link|url|download|location|evidence|recovery', k, re.I)), '')
    voortgang = _v(t, 'progress', 'percentComplete', standaard=None)
    nl = next((w for k, w in STATUS_NL.items() if re.search(k, status, re.I)), status)
    return {'state': _staat(status, bool(klaar) and klaar is not False, fout), 'status': nl + (f' ({voortgang}%)' if voortgang not in (None, '', 100) and not klaar else ''),
            'message': melding, 'done': _tijd(klaar) if klaar and klaar is not True else '', 'output': uitvoer, 'link': link}


def _acties_bijwerken(acties: list[dict], max_: int = 8) -> list[dict]:
    """Lopende acties bij Datto EDR nagaan (hooguit eens per 6 s per actie) en de nieuwe stand in het dossier zetten."""
    nu = time.time()
    te_doen = [x for x in acties if x.get('state') == 'bezig' and x.get('task') and nu - float(x.get('check') or 0) > 6][:max_]
    if not te_doen:
        return acties
    nieuw: dict = {}
    for x in te_doen:
        try:
            st = _actie_status(x)
        except ApiFout as e:
            log.info('Datto EDR: actie %s (%s): %s', x['task'], x.get('kind'), e)
            continue
        if x.get('extension') in Q.EIGEN:
            st = Q.controle(st)
        st['check'] = nu
        if st['state'] == 'bezig' and nu - _sec(x.get('at')) > 36 * 3600:
            st['state'], st['status'] = 'onbekend', (st['status'] or '') + ' (na 36 uur nog niet klaar: kijk in Datto EDR bij Tasks)'
        x.update(st)
        nieuw[x['id']] = st
    gewijzigd = {k: v for k, v in nieuw.items() if v['state'] != 'bezig' or v.get('kind')}
    if gewijzigd:
        def doe(d):
            for y in d['acties']:
                if y.get('id') in gewijzigd:
                    y.update(gewijzigd[y['id']])
            Q.gelijk(d)
        try:
            _dossier_schrijf(doe)
        except ApiFout as e:
            log.info('Datto EDR: actiestand niet bewaard: %s', e)
    return acties


def _sec(at) -> float:
    try:
        return datetime.strptime(str(at)[:16], '%Y-%m-%d %H:%M').timestamp()
    except ValueError:
        return time.time()


Q_GEEN = ('De quarantaine is via de API van deze Datto EDR-omgeving niet op te vragen. Bekijk en beheer hem in Datto EDR > Respond '
          '(Quarantined files: terugzetten of verwijderen); leg daarna een notitie vast bij de melding.')
Q_PADEN = ('/api/QuarantinedFiles', '/api/Quarantine', '/api/quarantine', '/api/QuarantinedFiles', '/api/quarantinedFiles', '/api/Quarantines', '/api/quarantines')


def _q_pad() -> str | None:
    """Het API-pad van de quarantainelijst: uit swagger, anders proberen (werkende onthouden, niets gevonden = 1 uur niet opnieuw)."""
    item = _CACHE.get('q-pad')
    if item and time.time() - item[0] < item[2]:
        return item[1]
    # alleen lijstpaden (laatste deel met 'quarant'); nooit /count, /createRestoreFileJobs e.d. Bekende paden eerst.
    kandidaten = list(Q_PADEN) + [p if p.startswith('/api') else '/api' + p for p in sorted(_swagger()) if re.search(r'/[^/]*quarant[^/]*$', p, re.I) and '{' not in p]
    gevonden, storing = None, False
    for pad in dict.fromkeys(kandidaten):
        try:
            r = _req('GET', pad, params=_flt(limit=1), timeout=20, pogingen=2)
            if isinstance(r, list) or (isinstance(r, dict) and not set(r) <= {'count'}):
                gevonden = pad
                log.info('Datto EDR: quarantaine via %s', pad)
                break
        except ApiFout as e:
            if e.status not in (400, 404, 405):
                log.info('Datto EDR: quarantaine %s: %s', pad, e)
                storing = True   # Datto even niet bereikbaar: zo weer proberen
                break
    if not gevonden and not storing:
        log.info('Datto EDR: geen quarantaine-API gevonden (geprobeerd: %s)', ', '.join(dict.fromkeys(kandidaten)))
    _CACHE['q-pad'] = (time.time(), gevonden, 30 if storing else 3600)
    return gevonden


def _q_staat(status: str) -> str:
    t = str(status or '').lower()
    if 'restor' in t:
        return 'terugzetten aangevraagd' if re.search(r'pend|queue|job|request', t) else 'teruggezet'
    if 'delet' in t:
        return 'verwijderen aangevraagd' if re.search(r'pend|queue|job|request', t) else 'verwijderd'
    return 'in quarantaine' if (not t or 'quarant' in t) else status


def _vorm_q(x: dict) -> dict:
    _log_velden('quarantaine', x)
    p = _plat(x)
    pad = str(_v(x, 'path', 'filePath', 'originalPath', 'file.path', standaard='') or _zoek(p, r'^(path|filepath|originalpath|fullpath|filename)$') or '')
    status = str(_v(x, 'status', 'state', standaard='') or '')
    moment = _v(x, 'quarantinedOn', 'createdOn', 'createdAt', 'date', standaard=None)
    return {'id': str(_v(x, 'id', 'quarantineId', 'itemId', standaard='')), 'path': pad, 'name': pad.rsplit('\\', 1)[-1] if pad else str(x.get('name') or ''),
            'threat': str(_v(x, 'threatName', 'malwareName', 'detectionName', 'name', standaard='') or ''), 'sha': str(_v(x, 'sha256', 'sha1', 'hash', standaard='') or ''),
            'at': _tijd(moment) if moment else '',
            'state': _q_staat(status), 'alertId': str(x.get('alertId') or ''), 'alertName': str(x.get('alertName') or ''),
            'agentId': str(_v(x, 'agentId', 'hostId', standaard='') or ''), 'hostname': str(_v(x, 'hostname', 'hostName', standaard='') or ''), 'alertMatch': False}


def _quarantaine_van(g: dict | None, a: dict | None = None) -> tuple[list[dict], str]:
    """Alles wat op het apparaat in quarantaine staat: zelf opgesloten (h_edrq, id 'jd:...') en door Datto AV."""
    eigen = Q.lijst_van((g or {}).get('hostname') or (a or {}).get('hostname') or '', a, (g or {}).get('id') or '')
    datto, fout = _quarantaine_datto(g, a)
    return sorted(eigen + datto, key=lambda x: not x.get('alertMatch')), '' if eigen else fout


def _quarantaine_datto(g: dict | None, a: dict | None = None) -> tuple[list[dict], str]:
    """Bestanden in quarantaine op het apparaat (Datto AV): [{id, path, threat, at, state, alertMatch}] en een uitleg als het niet op te vragen is.
    alertMatch = hoort bij de melding (zelfde pad of hash)."""
    if not g and not a:
        return [], ''
    sleutel = ('q', (g or {}).get('id') or _host((a or {}).get('hostname')))
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 30:
        lijst = item[1]
    else:
        pad = _q_pad()
        if not pad:
            return [], Q_GEEN
        try:
            ruw = _req('GET', pad, params=_flt(where={'agentId': g['id']} if g and g.get('id') else None, limit=500), timeout=30, pogingen=2)
        except ApiFout as e:
            return [], f'Quarantaine niet opgehaald: {e}'
        ruw = ruw if isinstance(ruw, list) else (ruw or {}).get('items') or (ruw or {}).get('data') or []
        host = _host((g or {}).get('hostname') or (a or {}).get('hostname'))
        lijst = [_vorm_q(x) for x in ruw if isinstance(x, dict)]
        lijst = [x for x in lijst if (g and x['agentId'] == g.get('id')) or (x['hostname'] and _host(x['hostname']) == host and not (g and x['agentId']))
                 or (not x['agentId'] and not x['hostname'])]
        lijst = [x for x in lijst if x['state'] not in ('teruggezet', 'verwijderd')]
        _CACHE[sleutel] = (time.time(), lijst)
    if a:
        pad_a, sha_a = str(a.get('path') or '').lower(), str(a.get('sha1') or '').lower()
        lijst = [{**x, 'alertMatch': bool(x.get('alertId') == a.get('id') or (pad_a and x['path'].lower() == pad_a) or (sha_a and x['sha'].lower() == sha_a))} for x in lijst]
        lijst.sort(key=lambda x: not x['alertMatch'])
    return lijst, ''


def _q_actie(items: list[dict], actie: str) -> tuple[int, list[str]]:
    """Bestanden in quarantaine terugzetten ('restore') of definitief verwijderen ('delete'). Geeft (gelukt, fouten).
    Probeert de vormen die Datto EDR kan hebben (eerst wat swagger noemt); de werkende wordt onthouden en gelogd."""
    pad = _q_pad()
    if not pad:
        return 0, [Q_GEEN]
    ids = [str(x['id']) for x in items if x.get('id')]
    sw = [p if p.startswith('/api') else '/api' + p for p in _swagger() if re.search(r'quarant', p, re.I) and re.search(actie, p, re.I)]
    job = 'createRestoreFileJobs' if actie == 'restore' else 'createDeleteFileJobs'
    varianten = [('POST', f'{pad}/{job}', ('where', {'id': {'inq': ids}} if len(ids) > 1 else {'id': ids[0]}))] + [('POST', p, {'ids': ids}) for p in sw if '{' not in p and job not in p] + [
        ('POST', f'{pad}/{actie}', {'ids': ids}), ('POST', f'{pad}/{actie}', {'where': {'id': {'inq': ids}}}),
        ('POST', f'{pad}/{{id}}/{actie}', None)] + ([('DELETE', f'{pad}/{{id}}', None)] if actie == 'delete' else [])
    voorkeur = _CACHE.get(('q-variant', actie))
    if voorkeur:
        varianten.sort(key=lambda v: (v[0], v[1]) != voorkeur)
    laatste = ''
    for methode, p, body in varianten:
        try:
            if isinstance(body, tuple):   # LoopBack: ?where={...} zonder body (createRestoreFileJobs / createDeleteFileJobs)
                _req(methode, p, params={'where': json.dumps(body[1])}, pogingen=1)
            elif '{id}' in p:
                for i in ids:
                    _req(methode, p.replace('{id}', i), body={}, pogingen=1)
            else:
                _req(methode, p, body=body, pogingen=1)
        except ApiFout as e:
            laatste = str(e)
            if e.status in (400, 404, 405, 422):
                continue
            return 0, [f'Datto EDR weigerde het: {e}']
        if _CACHE.get(('q-variant', actie)) != (methode, p):
            _CACHE[('q-variant', actie)] = (methode, p)
            log.info('Datto EDR: quarantaine %s werkt via %s %s', actie, methode, p)
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'q']:
            _CACHE.pop(k, None)
        return len(ids), []
    log.info('Datto EDR: quarantaine %s: geen werkende vorm (laatste: %s)', actie, laatste[:200])
    return 0, [('Terugzetten' if actie == 'restore' else 'Verwijderen') + ' uit quarantaine kan (nog) niet via de API van deze Datto EDR-omgeving: '
               'doe het in Datto EDR > Respond (Quarantined files) en leg het vast als notitie.']


def _terugzetten_voor(c: Ctx, ids: list[str]) -> tuple[int, list[str]]:
    """Vals alarm: de bestanden in quarantaine die bij deze meldingen horen (zelfde apparaat en pad of hash) terugzetten."""
    zoek = Agenten(_agents())
    items, fouten = [], []
    for aid in ids:
        a = _zoek_alert(aid)
        if not a:
            continue
        g, reden = zoek.strikt(a['hostname'], a.get('agentId'), a.get('locationId'))
        if not g and zoek.dubbel(a['hostname']):
            fouten.append(reden)
            continue
        q, fout = _quarantaine_van(g, a)
        if fout:
            fouten.append(fout)
        items += [x for x in q if x.get('alertMatch')]
    if not items:
        return 0, fouten[:1]
    uniek = list({x['id']: x for x in items}.values())
    eigen = [x['id'] for x in uniek if x.get('own') and x.get('canRestore')]
    uniek = [x for x in uniek if not x.get('own')]
    n_eigen, f_eigen = Q.terug(c, eigen, ids) if eigen else (0, [])
    n, f = _q_actie(uniek, 'restore') if uniek else (0, [])
    if n:
        for k in [k for k in list(_CACHE) if k == 'q-kaart' or (isinstance(k, tuple) and k[:1] == ('q',))]:
            _CACHE.pop(k, None)
        c.L(f'Datto EDR: {n} bestand(en) terugzetten uit quarantaine aangevraagd (vals alarm): ' + ', '.join(str(x.get('path') or x['id'])[:120] for x in uniek[:5]))
        for host in {_host(a['hostname']) for a in (_zoek_alert(i) for i in ids) if a}:
            _q_markeer(c, host, {x.get('path') for x in uniek}, ids if not eigen else [], 'teruggezet')
    return n + n_eigen, fouten[:1] + f + f_eigen


def _bewijs_uitleg(acties: list[dict]) -> str:
    ev = [x for x in acties if re.search(r'evidence|collect', x.get('extension', ''), re.I)]
    if not ev:
        return ''
    if any(x.get('link') for x in ev):
        return 'Het verzamelde bewijs staat achter de link "Resultaat openen" bij de actie.'
    return ('Het verzamelde bewijs (Evidence Collector) bewaart Datto EDR zelf: open Datto EDR > Tasks (of de melding) en kies de taak voor de uitkomst en '
            'de download. Zodra de taak klaar is staat hier de status en, als Datto die meegeeft, de uitvoer.')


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
        if 'ext-namen' not in _GELOGD:
            _GELOGD.add('ext-namen')
            log.info('Datto EDR-extensies: namen %s', sorted({f"{x.get('name')} ({_v(x, 'type', 'extensionType', standaard='')}{'' if x.get('active') is not False else ', niet actief'})"
                                                               for x in ruw if re.search(r'isolat|quarant|file|respon|action', f"{x.get('name')} {_v(x, 'type', 'extensionType', standaard='')}", re.I)})[:60])
    uit = []
    for x in ruw:
        soort = str(_v(x, 'type', 'extensionType', standaard='')).lower()
        if soort and 'response' not in soort and 'action' not in soort:
            continue
        if x.get('active') is False or x.get('deleted'):
            continue
        naam = actienaam(x.get('name'))
        args = _args(x) or list(Q.ARGS.get(str(x.get('name') or '').strip(), []))
        if not args and _doel(naam):   # de lijst geeft geen argumenten mee: dan de extensie zelf lezen
            args = _args_detail(str(x.get('id')))
        uit.append({'id': str(x.get('id')), 'name': naam, 'description': str(_v(x, 'description', 'summary', standaard='') or '')[:400],
                    'args': args, '_t': str(_v(x, 'updatedOn', 'updated', 'modifiedOn', 'createdOn', standaard='') or '')})
    # Datto EDR levert dezelfde extensie soms meerdere keren (per organisatie of oude + nieuwe versie): een keer tonen. De nieuwste
    # (met argumenten) wordt gebruikt; de andere id's blijven als terugval (alt) voor als Datto de eerste weigert.
    per_naam: dict = {}
    for e in sorted(uit, key=lambda e: (bool(e['args']), e['_t']), reverse=True):
        k = re.sub(r'\s+', ' ', e['name'].strip().lower())
        if k in per_naam:
            per_naam[k]['alt'].append(e['id'])
        else:
            per_naam[k] = {**e, 'alt': []}
    if len(per_naam) < len(uit):
        log.info('Datto EDR-extensies: %d dubbel samengevoegd', len(uit) - len(per_naam))
    # doel = werkt op een bestand of proces; kan = de naam van het argument daarvoor is bekend (anders zou de actie zonder bestand of proces draaien)
    uit = [{**{k: v for k, v in e.items() if k != '_t'}, 'doel': _doel(e['name']), 'kan': not _doel(e['name']) or bool(_doel_args(e, _doel(e['name'])))}
           for e in per_naam.values()]
    # isoleren en opheffen lopen via Agents/toggleIsolation en hebben geen extensie nodig: ook aanbieden als Datto de extensie niet (meer) zo levert
    ontbreekt = [(i, n) for i, n in TOGGLE.items() if not any(e['name'] == n for e in uit)]
    if ontbreekt and '/agents/toggleisolation' in {p.lower() for p in _swagger()}:
        log.info('Datto EDR: geen extensie voor %s; via Agents/toggleIsolation', ', '.join(n for _i, n in ontbreekt))
        uit += [{'id': i, 'name': n, 'description': '', 'args': [], 'alt': [], 'doel': '', 'kan': True} for i, n in ontbreekt]
    # isoleren en opheffen bovenaan, de rest op naam
    uit.sort(key=lambda e: (e['name'] not in (ISOLEER, HERSTEL), e['name'].lower()))
    _CACHE['ext'] = (time.time(), uit)
    return uit


def _args(x: dict) -> list[str]:
    """Namen van de argumenten van een extensie (als de omgeving ze meegeeft), voor het invulvenster."""
    a = _v(x, 'args', 'arguments', 'parameters', standaard=None)
    if isinstance(a, dict):
        return [str(k) for k in a][:10]
    if isinstance(a, list) and a:
        return [str(i.get('name') if isinstance(i, dict) else i) for i in a][:10]
    # anders uit de tekst van de extensie zelf: het kopje 'args:' (- naam:) of de plekken waar het script een argument leest
    tekst = str(_v(x, 'body', 'script', 'content', standaard='') or '')
    kop = re.search(r'^args:[ \t]*\r?\n((?:[ \t]*(?:#.*)?\r?\n|[ \t]*-[ \t].*\r?\n|[ \t]+.*\r?\n)*)', tekst, re.M)
    namen = re.findall(r'^[ \t]*-[ \t]+(\w+):[ \t]*\r?$', kop[1], re.M) if kop else []
    return list(dict.fromkeys(namen or re.findall(r'hunt\.arg(?:\.\w+)?\(\s*["\'](\w+)["\']', tekst)))[:10]


def _args_detail(eid: str) -> list[str]:
    """De argumenten van een extensie uit zijn eigen pagina (GET /api/extensions/{id}), alleen als de omgeving die route kent."""
    if '/extensions/{id}' not in {p.lower() for p in _swagger()}:
        return []
    try:
        d = _req('GET', f'/api/extensions/{eid}', timeout=20, pogingen=1)
    except ApiFout as e:
        log.info('Datto EDR-extensie %s niet gelezen: %s', eid, e)
        return []
    if isinstance(d, dict):
        _log_velden('extensie (een)', d)
        return _args(d)
    return []


def _doel(naam: str) -> str:
    """Waar een respons-actie op werkt: 'bestand', 'proces' of '' (het hele apparaat)."""
    if naam in (ISOLEER, HERSTEL):
        return ''
    if re.search(r'terminate|kill|(stop|beeindig|beëindig)\w*\s+proces', naam, re.I):
        return 'proces'
    return 'bestand' if re.search(r'delete|remove|verwijder|quarantin|restore|release|terugzet', naam, re.I) and re.search(r'file|bestand', naam, re.I) else ''


_DOEL_ARG = {'bestand': r'path|file|bestand', 'proces': r'process|proces|pid|path|image|name'}
_DOEL_LEEG = {'bestand': 'Vul het volledige pad van het bestand in.', 'proces': 'Vul het proces in dat moet stoppen.'}


def _doel_args(e: dict, doel: str) -> list[str]:
    return [k for k in e.get('args') or [] if re.search(_DOEL_ARG[doel], k, re.I)] if doel else []


def _geen_arg(e: dict, doel: str) -> str:
    return (f"Datto EDR vertelt de app niet hoe het {'pad van het bestand' if doel == 'bestand' else 'proces'} aan '{e['name']}' moet worden meegegeven. "
            f"De app start deze actie daarom niet: hij zou zonder {doel} draaien. Doe het in Datto EDR zelf bij de melding (Respond)"
            + (' of zet het bestand in quarantaine.' if doel == 'bestand' else ' of isoleer het apparaat.'))


def _mist_doel(e: dict, args: dict) -> str:
    """Waarom deze actie niet mag starten: argument onbekend of leeg ('' = mag)."""
    doel = e.get('doel') or _doel(e['name'])
    if not doel:
        return ''
    namen = _doel_args(e, doel)
    if not namen:
        return _geen_arg(e, doel)
    return '' if any(str(args.get(k) or '').strip() for k in namen) else _DOEL_LEEG[doel]


def _extensie(naam_of_id: str) -> dict | None:
    lijst = _respons_extensies()
    return next((e for e in lijst if e['id'] == str(naam_of_id)), None) or next((e for e in lijst if e['name'].lower() == actienaam(naam_of_id).lower()), None)


@api('edr.actie')
def edr_actie(c: Ctx, b: dict) -> dict:
    """{hostname, agentId?, extension (id of naam, bijv. 'Host Isolation'), args?, ticketId?, alertIds?}: respons-actie op een apparaat.
    Isoleren/opheffen via POST /api/Agents/toggleIsolation, andere acties via POST /api/ExtensionResponses/execute (de huidige
    'Pulse API'; /api/targets/scan en /api/Addresses bestaan niet meer). Iedereen bij Justdata (L1 en L2); de interface vraagt
    eerst om bevestiging. De actie komt met status in het gedeelde dossier (opvolgen) en als opmerking bij de melding in Datto EDR."""
    _zet_auth(c)
    host = str(b.get('hostname') or '').strip()
    if not host:
        raise ApiFout('Kies het apparaat.')
    e = _extensie(str(b.get('extension') or ''))
    if not e and str(b.get('extension') or '') in Q.EIGEN:
        raise ApiFout(Q.GEEN)
    if not e:
        raise ApiFout(f"De respons-actie '{b.get('extension')}' bestaat niet (of is niet actief) in deze Datto EDR-omgeving.")
    alert_ids = [str(i) for i in (b.get('alertIds') or []) if i][:50]
    melding = (_zoek_alert(alert_ids[0]) if alert_ids else None) or {}
    aid = str(b.get('agentId') or melding.get('agentId') or '')
    agent, reden = Agenten(_agents()).strikt(host, aid, melding.get('locationId'))
    if not agent or (aid and agent['id'] != aid):   # net opnieuw aangemeld: de lijst vers ophalen
        agent, reden = Agenten(_agents(vers=True)).strikt(host, aid, melding.get('locationId'))
    if not agent:
        raise ApiFout(reden)
    args = {str(k): v for k, v in (b.get('args') or {}).items() if str(v).strip()} if isinstance(b.get('args'), dict) else {}
    if e['name'] in Q.EIGEN:
        args['path'] = Q.controleer_pad(args.get('path'))
        eigen = next((x for x in Q.lijst_van(host, None, agent['id']) if x['path'].lower() == args['path'].lower()), None)
        if e['name'] == Q.Q_IN and eigen:
            raise ApiFout(f"{args['path']} staat al in de quarantainelijst: {eigen['state']}.")
        if e['name'] == Q.Q_UIT and eigen:   # met de bewaarde gegevens (controle op de inhoud)
            n, f = Q.terug(c, [eigen['id']], alert_ids)
            if not n:
                raise ApiFout(f[0] if f else 'Terugzetten is niet gelukt.')
            return {'task': '', 'kind': 'response', 'extension': e['name'], 'ticketId': b.get('ticketId'), 'uitleg': f"{args['path']} wordt teruggezet"}
    mist = _mist_doel(e, args)
    if mist:
        raise ApiFout(mist)
    soort, ref, e = _start_een_van(agent, e, args, alert_ids)
    _CACHE.pop('agents', None)
    rec = _actie_vastleggen(c, agent.get('hostname') or host, agent, e, args, ref, alert_ids, b.get('ticketId'), soort)
    uitleg = {ISOLEER: 'wordt geïsoleerd (alleen nog verbinding met Datto EDR, vanaf de volgende check-in van de agent)',
              HERSTEL: 'isolatie wordt opgeheven (bij de volgende check-in van de agent)',
              Q.Q_IN: 'bestand wordt in quarantaine gezet (bij de volgende check-in van de agent)'}.get(e['name'], f"respons-actie '{e['name']}' gestart")
    c.L(f'Datto EDR: {host} {uitleg}' + (f" (argumenten: {', '.join(f'{k}={v}' for k, v in args.items())})" if args else '') + '.')
    for aid in alert_ids[:5]:
        _opmerking(aid, f"Respons-actie '{e['name']}' gestart door {_wie(c)}" + (f" ({', '.join(f'{k}={v}' for k, v in args.items())})" if args else ''))
    return {'task': ref, 'kind': soort, 'extension': e['name'], 'ticketId': b.get('ticketId'), 'action': rec, 'uitleg': uitleg}


def _start_een_van(agent: dict, e: dict, args: dict, alert_ids: list[str]) -> tuple[str, str, dict]:
    """_start met de gekozen extensie; weigert Datto die, dan dezelfde extensie met een ander id (dubbele versies)."""
    try:
        soort, ref = _start(agent, e, args, alert_ids)
        return soort, ref, e
    except ApiFout:
        for alt in e.get('alt') or []:
            try:
                soort, ref = _start(agent, {**e, 'id': alt}, args, alert_ids)
                return soort, ref, {**e, 'id': alt}
            except ApiFout:
                continue
        raise


def _id_van(r) -> str:
    r = r[0] if isinstance(r, list) and r else r
    if not isinstance(r, dict):
        return ''
    direct = _v(r, 'id', 'responseId', 'extensionResponseId', 'queueId', 'userTaskId', 'scanTaskId', 'taskId', standaard='')
    if direct:
        return str(direct)
    # Agents/scan: {message, results: [...] | {...}, success}: het nummer van de taak zit in results
    plat = _plat(r)
    for patroon in (r'(^|\.)(usertaskid|scantaskid|taskid)$', r'(^|\.)(responseid|extensionresponseid|queueid|scanid)$', r'^results(\.0)?\.id$'):
        w = next((v for k, v in plat.items() if re.search(patroon, k, re.I) and v not in (None, '', [], {})), None)
        if w:
            return str(w)
    return ''


def _log_antwoord(code: str, r) -> None:
    """Vorm van het startantwoord een keer in het logboek (sleutels en korte waarden, geen tokens), om de status te kunnen volgen."""
    sleutel = 'start-' + code
    if sleutel in _GELOGD:
        return
    _GELOGD.add(sleutel)
    try:
        plat = _plat(r if isinstance(r, dict) else {'lijst': r})
        log.info('Datto EDR: antwoord %s: %s', code, {k: str(v)[:80] for k, v in list(plat.items())[:30]})
    except Exception:   # noqa: BLE001 - alleen logboek
        pass


def _start(agent: dict, e: dict, args: dict, alert_ids: list[str]) -> tuple[str, str]:
    """Start de actie; geeft (soort, verwijzing) om de status te volgen: 'isolatie' (agent-id), 'response' (ExtensionResponse-
    of wachtrij-id), 'task' (usertask) of 'zoek' (geen id terug: later opzoeken in ExtensionResponseDetails).
    Probeert de vormen in volgorde; de werkende wordt onthouden en gelogd."""
    aid = agent['id']
    pogingen: list = []
    if e['name'] in (ISOLEER, HERSTEL):
        aan = e['name'] == ISOLEER
        pogingen += [('isolatie', 'toggleIsolation ids', 'POST', '/api/Agents/toggleIsolation', {'ids': [aid], 'isolated': aan}),
                     ('isolatie', 'toggleIsolation id', 'POST', '/api/Agents/toggleIsolation', {'id': aid, 'isolated': aan})]
    eerste = alert_ids[0] if alert_ids else ''
    if eerste:
        pogingen.append(('response', 'execute alert+host', 'POST', '/api/ExtensionResponses/execute', {'extensionId': e['id'], 'alertId': eerste, 'hostId': aid, 'args': args}))
    pogingen += [('response', 'execute host', 'POST', '/api/ExtensionResponses/execute', {'extensionId': e['id'], 'hostId': aid, 'args': args}),
                 ('response', 'execute agent', 'POST', '/api/ExtensionResponses/execute', {'extensionId': e['id'], 'agentId': aid, 'args': args}),
                 ('task', 'Agents/scan', 'POST', '/api/Agents/scan', {'ids': [aid], 'options': {'extensions': [{'id': e['id'], 'args': args, 'order': 0}]}})]
    if e['id'] in TOGGLE:   # geen extensie: alleen via toggleIsolation
        pogingen = [p for p in pogingen if p[0] == 'isolatie']
    voorkeur = _WERKT.get(('actie', e['name'] in (ISOLEER, HERSTEL)))
    if voorkeur:
        pogingen.sort(key=lambda p: p[1] != voorkeur)
    fouten = []
    for soort, code, methode, pad, body in pogingen:
        try:
            r = _req(methode, pad, body=body, pogingen=1)
        except ApiFout as fout:
            fouten.append(f'{code}: {str(fout)[:120]}')
            if fout.status in (400, 404, 405, 422, 500):
                continue
            raise
        _log_antwoord(code, r)
        if _WERKT.get(('actie', e['name'] in (ISOLEER, HERSTEL))) != code:
            _WERKT[('actie', e['name'] in (ISOLEER, HERSTEL))] = code
            log.info('Datto EDR: respons-actie gestart via %s; antwoord-velden %s', code,
                     sorted((r[0] if isinstance(r, list) and r else r).keys()) if isinstance(r[0] if isinstance(r, list) and r else r, dict) else type(r).__name__)
        if soort == 'isolatie' or e['name'] in (ISOLEER, HERSTEL):
            return 'isolatie', aid + ('|1' if e['name'] == ISOLEER else '|0')
        ref = _id_van(r)
        if soort == 'task' or (isinstance(r, dict) and (r.get('userTaskId') or r.get('scanTaskId'))):
            return ('task', ref) if ref else ('zoek', f"{aid}|{e['id']}")
        return ('response', ref) if ref else ('zoek', f"{aid}|{e['id']}")
    log.info('Datto EDR: respons-actie %s op %s niet gestart: %s', e['name'], agent.get('hostname'), ' | '.join(fouten))
    raise ApiFout(f"Datto EDR weigerde de respons-actie '{e['name']}' ({fouten[-1] if fouten else 'onbekende fout'}). "
                  'Start hem in Datto EDR zelf (Respond) en leg het vast als notitie bij de melding.')


def uitleg_uitvoer(extensie: str, uitvoer: str, staat: str) -> list[str]:
    """Wat er is gebeurd, in gewone taal, uit de uitvoer van een respons-actie (Evidence Collector, proces stoppen, bestand verwijderen...)."""
    t = uitvoer or ''
    regels: list[str] = []
    naam = (extensie or '').lower()
    if extensie in Q.EIGEN:   # de uitkomst staat al bij de actie (h_edrq.controle)
        return ['Het bestand kan niets meer doen en is met Terugzetten weer terug te halen.'] if extensie == Q.Q_IN and staat == 'klaar' else []
    if staat == 'mislukt':
        fout = next((r.strip() for r in t.splitlines() if re.search(r'error|fail|denied|not found|exception|kan niet|mislukt', r, re.I)), '')
        regels.append('De actie is mislukt op het apparaat.' + (f' Reden volgens Datto EDR: {fout[:200]}' if fout else ''))
    if re.search(r'evidence|collect', naam):
        tellers = re.findall(r'(\d[\d.,]*)\s+([A-Za-z][A-Za-z .-]{2,30}?)(?=[,.;\n]|$)', t)
        if tellers:
            regels.append('Verzameld: ' + ', '.join(f'{n} {w.strip()}' for n, w in tellers[:8]) + '.')
        link = next(iter(re.findall(r'https?://[^\s"\'<>]+', t)), '')
        doel = next((r.strip() for r in t.splitlines() if re.search(r'upload|recovery|bucket|s3|blob|share|\\\\', r, re.I)), '')
        if link:
            regels.append('Het bewijspakket (zip) is geüpload naar het herstelpunt (recovery point) van Datto EDR; met "Resultaat openen" haal je het op.')
        elif doel:
            regels.append(f'Het bewijspakket is geüpload naar het herstelpunt van Datto EDR: {doel[:200]}. De bestanden zelf staan daar, niet in Datto EDR.')
        elif staat == 'klaar':
            regels.append('Klaar. Het bewijspakket gaat naar het herstelpunt (recovery point) dat in Datto EDR is ingesteld; de bestanden zelf staan daar.')
        if staat == 'klaar' and not tellers and not doel and not link:
            regels.append('Datto EDR gaf geen details terug; bekijk de volledige uitvoer hieronder.')
    elif re.search(r'terminate|kill', naam):
        if staat == 'klaar':
            regels.append('Het proces is gestopt op het apparaat.' if not re.search(r'not found|no process|niet gevonden', t, re.I)
                          else 'Het proces draaide niet (meer); er hoefde niets gestopt te worden.')
    elif re.search(r'delete|remove', naam):
        if staat == 'klaar':
            regels.append('Het bestand is verwijderd van het apparaat.' if not re.search(r'not found|does not exist|niet gevonden', t, re.I)
                          else 'Het bestand bestond niet (meer) op het apparaat.')
    elif re.search(r'reboot|restart', naam):
        if staat == 'klaar':
            regels.append('Het apparaat is (geforceerd) herstart.')
    elif staat == 'klaar':
        regels.append('De actie is uitgevoerd op het apparaat.')
    return regels


@api('edr.uitvoer.opslaan')
def edr_uitvoer_opslaan(c: Ctx, b: dict) -> dict:
    """{id (actie in het dossier) | task}: de volledige uitvoer (log) van een respons-actie als tekstbestand in Downloads."""
    from pathlib import Path
    _zet_auth(c)
    aid, tid = str(b.get('id') or ''), str(b.get('task') or '')
    x = next((y for y in reversed(_dossier().get('acties') or []) if (aid and y.get('id') == aid) or (tid and str(y.get('task')) == tid)), None)
    if not x:
        raise ApiFout('Deze actie staat niet (meer) in het overzicht.')
    try:
        st = _actie_status(x) if x.get('task') else {}
    except ApiFout:
        st = {}
    uit = st.get('output') or x.get('output') or ''
    if not uit:
        raise ApiFout('Datto EDR heeft (nog) geen uitvoer voor deze actie.')
    kop = [f"Respons-actie: {x.get('extension')}", f"Apparaat: {x.get('host')}", f"Gestart: {x.get('at')} door {x.get('by')}",
           f"Status: {st.get('status') or x.get('status') or x.get('state')}", '']
    map_ = Path.home() / 'Downloads'
    naam = re.sub(r'[^A-Za-z0-9 ._-]', '', f"Datto EDR {x.get('extension')} {x.get('host')} {str(x.get('at') or '').replace(':', '')}")[:90].strip()
    doel = (map_ if map_.is_dir() else Path.home()) / f'{naam}.txt'
    try:
        doel.write_text('\n'.join(kop) + uit, encoding='utf-8')
    except OSError as e:
        raise ApiFout(f'Opslaan in Downloads lukte niet: {e.strerror or type(e).__name__}.') from None
    c.L(f"Datto EDR: uitvoer van {x.get('extension')} op {x.get('host')} opgeslagen in Downloads.")
    return {'name': doel.name}


def _vorm_respons(r: dict, bron: str = 'app') -> dict:
    """ExtensionResponse(Detail) of wachtrij-item -> {state, status, message, done, output, link, by?, extension?}."""
    _log_velden('respons', r)
    status = str(r.get('status') or '')
    klaar = r.get('endedOn')
    succes = r.get('success')
    uit = r.get('outputString') or (json.dumps(r.get('output'), ensure_ascii=False) if r.get('output') not in (None, '', {}, []) else '')
    uit = str(uit or '')[:6000]
    if succes is False and klaar:
        staat = 'mislukt'
    elif klaar or succes is True:
        staat = 'klaar' if succes is not False else 'mislukt'
    else:
        staat = _staat(status, False, '')
    nl = next((w for k, w in STATUS_NL.items() if re.search(k, status, re.I)), status) if status else ('voltooid' if staat == 'klaar' else '')
    link = next(iter(re.findall(r'https?://[^\s"\'<>]+', uit)), '')
    x = {'state': staat, 'status': nl, 'message': '', 'done': _tijd(klaar) if klaar else '', 'output': uit, 'link': link}
    if bron == 'edr':
        x.update({'by': str(r.get('email') or 'Datto EDR'), 'extension': actienaam(r.get('extensionName') or r.get('responseName') or r.get('name') or 'Respons-actie'),
                  'at': _iso(r.get('createdOn') or r.get('startedOn')), 'origin': 'edr', 'id': 'edr-' + str(r.get('id') or ''), 'task': str(r.get('id') or ''),
                  'host': str(r.get('hostname') or ''), 'alertIds': [str(r['alertId'])] if r.get('alertId') else []})
    return x


def _iso(t) -> str:
    """Datto-tijd -> '2026-12-12 17:53' (lokale tijd, zoals 'at' in het dossier)."""
    s = _tijd(t)
    m = re.match(r'(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2})', s or '')
    return f'{m[3]}-{m[2]}-{m[1]} {m[4]}:{m[5]}' if m else (s or '')


def _actie_status(x: dict) -> dict:
    """Actuele stand van een gevolgde actie."""
    soort, ref = x.get('kind') or 'task', str(x.get('task') or '')
    if soort == 'isolatie':
        agent_id, wil = (ref.split('|') + ['1'])[:2]
        g = next((a for a in _agents(vers=True) if a['id'] == agent_id), None)
        if g and bool(g.get('isolated')) == (wil == '1'):
            return {'state': 'klaar', 'status': 'geïsoleerd' if wil == '1' else 'isolatie opgeheven', 'message': '', 'done': _nu(), 'output': '', 'link': ''}
        return {'state': 'bezig', 'status': 'wacht op de agent (gaat in bij de volgende check-in)', 'message': '' if g else 'agent niet gevonden', 'done': '', 'output': '', 'link': ''}
    if soort == 'response':
        for pad in (f'/api/ExtensionResponses/{ref}', f'/api/ExtensionResponseQueues/{ref}'):
            try:
                r = _req('GET', pad, timeout=20, pogingen=1)
            except ApiFout as e:
                if e.status in (400, 404):
                    continue
                raise
            if isinstance(r, dict) and r:
                st = _vorm_respons(r)
                if 'Queues' in pad and st['state'] == 'bezig':
                    st['status'] = 'in de wachtrij: wacht op de agent (bij de volgende check-in)'
                return st
        return {'state': 'bezig', 'status': 'nog niet zichtbaar in Datto EDR', 'message': '', 'done': '', 'output': '', 'link': ''}
    if soort == 'zoek' and x.get('extension') in (ISOLEER, HERSTEL):   # isoleren/opheffen: de stand van de agent zegt genoeg
        return _actie_status({**x, 'kind': 'isolatie', 'task': ref.split('|')[0] + ('|1' if x.get('extension') == ISOLEER else '|0')})
    if soort == 'zoek':   # Datto gaf geen id terug: zoek wat na de start op dit apparaat is aangemaakt
        gevonden = _zoek_gestart(x, *(ref.split('|') + [''])[:2])
        if gevonden:
            return gevonden
        wacht = time.time() - _sec(x.get('at'))
        return {'state': 'bezig', 'status': 'gestart, wacht op Datto EDR' + (' (de agent heeft hem nog niet opgepakt: staat het apparaat aan en online?)' if wacht > 900 else ''),
                'message': '', 'done': '', 'output': '', 'link': ''}
    return _taak(ref)


def _taak_paden() -> list[str]:
    """Paden voor taken/responses volgens swagger (een keer gelogd)."""
    paden = sorted(p for p in _swagger() if re.search(r'usertask|extensionrespons|responsedetail|scantask|hostscan', p, re.I) and '{' not in p)
    if 'taak-paden' not in _GELOGD:
        _GELOGD.add('taak-paden')
        log.info('Datto EDR taak/respons-paden: %s', paden[:40])
    return paden


def _zoek_gestart(x: dict, agent_id: str, ext_id: str) -> dict | None:
    """Een actie zonder nummer terugvinden: de nieuwste response/taak voor dit apparaat (en deze extensie) die niet eerder dan 3 minuten
    voor de start is aangemaakt. Probeert ExtensionResponseDetails/ExtensionResponses (hostId of agentId) en daarna usertasks."""
    vanaf = _sec(x.get('at')) - 180
    paden = _taak_paden()
    kandidaten = [p for p in ('/ExtensionResponseDetails', '/ExtensionResponses', '/ExtensionResponseQueueDetails') if not paden or p in paden] or ['/ExtensionResponseDetails']
    for pad in kandidaten:
        for veld in ('hostId', 'agentId'):
            where = {veld: agent_id, **({'extensionId': ext_id} if ext_id else {})}
            try:
                rr = _req('GET', '/api' + pad, params=_flt(where=where, order='createdOn DESC', limit=3), timeout=20, pogingen=1)
            except ApiFout:
                continue
            for r in rr if isinstance(rr, list) else []:
                if isinstance(r, dict) and _sec(_iso(r.get('createdOn') or r.get('startedOn'))) >= vanaf:
                    st = _vorm_respons(r)
                    if 'Queue' in pad and st['state'] == 'bezig':
                        st['status'] = 'in de wachtrij: wacht op de agent (bij de volgende check-in)'
                    return {**st, 'kind': 'response', 'task': str(r.get('id') or '')} if r.get('id') and 'Queue' not in pad else st
    for pad in [p for p in paden if re.search(r'usertask', p, re.I)] or ['/userTasks', '/usertasks']:
        try:
            rr = _req('GET', '/api' + pad, params=_flt(order='createdOn DESC', limit=15), timeout=20, pogingen=1)
        except ApiFout:
            continue
        for t in rr if isinstance(rr, list) else []:
            if not isinstance(t, dict) or _sec(_iso(t.get('createdOn'))) < vanaf:
                continue
            tekst = json.dumps(t, ensure_ascii=False, default=str).lower()
            if agent_id.lower() in tekst or (ext_id and ext_id.lower() in tekst) or str(x.get('extension') or '').lower() in tekst:
                tid = str(t.get('id') or '')
                if tid:
                    return {**_taak(tid), 'kind': 'task', 'task': tid}
    return None


def _edr_taken(a: dict | None, g: dict | None, bekend: set) -> list[dict]:
    """Respons-acties uit Datto EDR zelf (ook in de console gestart) voor deze melding of dit apparaat, plus wat nog in de
    wachtrij staat. 20 s onthouden. Leeg als de omgeving het niet geeft."""
    sleutel = ('edr-taken', (a or {}).get('id'), (g or {}).get('id'))
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 20:
        lijst = item[1]
    else:
        lijst, gezien = [], set()
        voorwaarden = ([{'alertId': a['id']}] if a else []) + ([{'hostId': g['id']}] if g else [])
        for w in voorwaarden:
            try:
                rr = _req('GET', '/api/ExtensionResponseDetails', params=_flt(where=w, order='createdOn DESC', limit=40), timeout=20, pogingen=1)
            except ApiFout as e:
                if e.status not in (400, 404):
                    log.info('Datto EDR: responses ophalen: %s', e)
                rr = []
            for r in rr if isinstance(rr, list) else []:
                if isinstance(r, dict) and r.get('id') not in gezien:
                    gezien.add(r.get('id'))
                    lijst.append(_vorm_respons(r, 'edr'))
        if g:
            try:
                qq = _req('GET', '/api/ExtensionResponseQueueDetails', params=_flt(where={'agentId': g['id']}, order='createdOn DESC', limit=20), timeout=20, pogingen=1)
            except ApiFout:
                qq = []
            for r in qq if isinstance(qq, list) else []:
                if isinstance(r, dict) and r.get('id') not in gezien and not r.get('endedOn'):
                    gezien.add(r.get('id'))
                    x = _vorm_respons(r, 'edr')
                    x.update({'state': 'bezig', 'status': 'in de wachtrij: wacht op de agent (bij de volgende check-in)'})
                    lijst.append(x)
        _CACHE[sleutel] = (time.time(), lijst)
    return [x for x in lijst if x['task'] not in bekend]


def _opmerking(aid: str, tekst: str) -> bool:
    """Opmerking bij de melding in Datto EDR zelf (zichtbaar in de console). Best effort: lukt het niet, dan alleen in de app."""
    waarde = f'[Justdata beheer] {tekst}'[:4000]
    for pad, body in ((f'/api/Alerts/{aid}/comments', {'value': waarde}), ('/api/UserComments', {'relatedId': aid, 'value': waarde})):
        try:
            _req('POST', pad, body=body, timeout=20, pogingen=1)
            return True
        except ApiFout as e:
            if e.status not in (400, 404, 405, 422):
                log.info('Datto EDR: opmerking bij %s: %s', aid, e)
                return False
    return False


def _opmerkingen(aid: str) -> list[dict]:
    """Opmerkingen bij de melding in Datto EDR (van collega's in de console); die van de app zelf staan al in het dossier."""
    for params in (_flt(include='author', order='createdOn ASC', limit=100), _flt(order='createdOn ASC', limit=100)):
        try:
            r = _req('GET', f'/api/Alerts/{aid}/comments', params=params, timeout=20, pogingen=1)
        except ApiFout as e:
            if e.status in (400, 500) and 'include' in params.get('filter', ''):
                continue
            return []
        uit = []
        for x in r if isinstance(r, list) else []:
            v = str(x.get('value') or '')
            if not v or v.startswith('[Justdata beheer]'):
                continue
            au = x.get('author') if isinstance(x.get('author'), dict) else {}
            uit.append({'at': _iso(x.get('createdOn')), 'by': str(au.get('email') or au.get('name') or ('Datto EDR (automatisch)' if x.get('autoGenerated') else 'Datto EDR-gebruiker')),
                        't': v[:2000]})
        return uit
    return []


@api('edr.taak')
def edr_taak(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    tid = str(b.get('id') or '')
    x = next((y for y in reversed(_dossier().get('acties') or []) if str(y.get('task')) == tid), None)
    try:
        st = _actie_status(x) if x else _taak(tid)
        if x and x.get('extension') in Q.EIGEN:
            st = Q.controle(st)
    except ApiFout as e:
        log.info('Datto EDR: status van %s: %s', tid, e)
        st = {'state': 'bezig', 'status': 'status nog niet op te vragen', 'message': '', 'done': '', 'output': '', 'link': ''}
    return {**st, 'done': st['state'] != 'bezig'}


@api('edr.apparaten')
def edr_apparaten(c: Ctx, b: dict) -> dict:
    """{fresh?, freshRmm?}: alle apparaten met een EDR-agent, per klant (EDR-locatie), met open meldingen, isolatie en het Datto
    RMM-apparaat. Voor het opruimen: seenDays (dagen stil), inRmm (None = Datto RMM gaf geen lijst) en elders (h_edropruim.keur)."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'devices': []}
    from . import h_edrbeleid
    from . import h_edropruim as O
    with ThreadPoolExecutor(max_workers=5) as ex:
        f_c = ex.submit(h_edrbeleid.licentie_stand, 5)
        f_g = ex.submit(_agents, bool(b.get('fresh')))
        f_a = ex.submit(_alerts)
        f_r = ex.submit(O.rmm_lijst, bool(b.get('freshRmm')))
        f_l = ex.submit(_locaties)
        agents, alerts, rmm_ruw, loc = f_g.result(), f_a.result(), f_r.result(), f_l.result()
    from .h_rmm import _dagen_weg
    rmm = {_host(d['name']): d for d in rmm_ruw or []}
    stand = O.keur(agents, rmm_ruw, lambda g: _klant(g, None, loc) if g.get('location') or loc.get(g.get('locationId') or '') else '')
    per: dict = {}
    for a in alerts:
        per.setdefault(_host(a['hostname']), []).append(a)
    uit = []
    for g in agents:
        h = _host(g['hostname'])
        open_ = per.get(h, [])
        s = stand[g['id']]
        r = s['rmm'] and {'uid': s['rmm']['uid'], 'name': s['rmm']['name'], 'site': s['rmm']['site'], 'siteUid': s['rmm']['siteUid'], 'online': s['rmm']['online'], 'seenDays': _dagen_weg(s['rmm'])}
        uit.append({**g, 'inRmm': s['inRmm'], 'elders': s['elders'], 'klant': _klant(g, r or rmm.get(h), loc), 'open': len(open_), 'worst': next((s for s in ERNST if any(a['severity'] == s for a in open_)), None), 'rmm': r})
    uit.sort(key=lambda x: (x['klant'].lower(), -x['open'], x['hostname'].lower()))
    return {'configured': True, 'devices': uit, 'licentie': f_c.result(), 'rmmOk': rmm_ruw is not None, 'at': datetime.now().strftime('%H:%M'),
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
    zoek = Agenten(_agents())
    aid, rmm_uid = str(b.get('agentId') or ''), str(b.get('rmmUid') or '')
    g = zoek.toon(host, aid, rmm_uid)
    # dezelfde naam komt vaker voor en het is niet zeker welke bedoeld is: wel tonen, geen acties
    dubbel = bool(g and zoek.dubbel(host) and g['id'] != aid and not (rmm_uid and g.get('rmmUid') == rmm_uid))

    def hier(eigenaar) -> bool:   # hoort bij deze agent, niet bij een andere met dezelfde naam
        return not (g and eigenaar and eigenaar != g['id'] and eigenaar in zoek.per_id)
    open_ = [a for a in _alerts() if _host(a['hostname']) == host and hier(a.get('agentId'))]
    r = _rmm_kaart().get(host)
    bedrijf = None
    if r and b.get('full'):
        try:
            bedrijf = h_rmm._bedrijf(r['siteUid'], r['site'])
        except ApiFout:
            bedrijf = None
    uit = {'configured': True, 'agent': g, 'duplicate': dubbel, 'alerts': open_[:50], 'open': len(open_), 'hostname': (g or {}).get('hostname') or b.get('hostname'),
           'worst': next((s for s in ERNST if any(a['severity'] == s for a in open_)), None), 'rmm': r, 'company': bedrijf,
           'klant': _klant(g or {}, r, _locaties()) if g or r else '', 'actions': _respons_extensies() if b.get('full') else [], 'url': _sleutels()['url']}
    if b.get('full'):   # acties en quarantaine van dit apparaat (opvolgen)
        from . import h_edrbeleid
        uit['licentie'] = h_edrbeleid.licentie_stand(5)
        try:
            dos = _dossier()
        except ApiFout:
            dos = {'alerts': {}, 'acties': []}
        acties = _acties_bijwerken([x for x in dos['acties'] if _host(x.get('host')) == host and hier(x.get('agentId'))])
        if any(x.get('kind') == 'isolatie' for x in acties):   # isolatie net in- of uitgegaan: de agent opnieuw (vers uit de cache van de controle)
            g = Agenten(_agents()).toon(host, (g or {}).get('id')) or g
            uit['agent'] = g
        acties = sorted(acties + _edr_taken(None, g, {x.get('task') for x in acties}), key=lambda x: (str(x.get('at') or ''), str(x.get('id') or '')), reverse=True)
        q, q_fout = _quarantaine_van(g, None)
        uit.update({'acties': [{**y, 'uitleg': uitleg_uitvoer(y.get('extension'), y.get('output'), y.get('state'))} for y in acties[:40]], 'quarantine': q, 'quarantineError': q_fout, 'quarantineReady': Q.gereed(),
                    'tickets': _tickets_bij(uit['hostname'], ''), 'dossiers': {a['id']: _kort_dossier(dos['alerts'].get(a['id'])) for a in open_[:50]},
                    'evidenceHint': _bewijs_uitleg(acties)})
    return uit


@api('edr.acties')
def edr_acties(c: Ctx, b: dict) -> dict:
    """Alle respons-acties die vanuit de app zijn gestart (gedeeld), nieuwste eerst, met live status van wat nog loopt."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'actions': []}
    dos = _dossier(bool(b.get('fresh')))
    acties = _acties_bijwerken(list(dos['acties']), max_=12)
    lijst = [{**x, 'uitleg': uitleg_uitvoer(x.get('extension'), x.get('output'), x.get('state'))} for x in reversed(acties)][:300]
    tel = {k: sum(1 for x in lijst if x.get('state') == k) for k in ('bezig', 'klaar', 'mislukt', 'onbekend')}
    iso = [g for g in _agents() if g.get('isolated')]
    return {'configured': True, 'actions': lijst, 'counts': tel, 'isolated': [{'hostname': g['hostname'], 'id': g['id'], 'lastSeen': g.get('lastSeen'),
            'since': next((x['at'] for x in lijst if _host(x.get('host')) == _host(g['hostname']) and x.get('extension') == ISOLEER), '')} for g in iso],
            'at': datetime.now().strftime('%H:%M'), 'url': _sleutels()['url']}


@api('edr.quarantaine.actie')
def edr_quarantaine_actie(c: Ctx, b: dict) -> dict:
    """{ids, action: restore|delete, hostname?, alertIds?}: bestand(en) uit quarantaine terugzetten of definitief verwijderen."""
    _zet_auth(c)
    wat = str(b.get('action') or '')
    if wat not in ('restore', 'delete'):
        raise ApiFout('Kies terugzetten of verwijderen.')
    ids = [str(i) for i in (b.get('ids') or []) if i][:100]
    if not ids:
        raise ApiFout('Kies het bestand.')
    eigen = [i for i in ids if i.startswith('jd:')]
    if eigen and wat == 'delete':
        raise ApiFout('Dit bestand is via Justdata beheer opgesloten en kan niets meer doen. Verwijderen uit deze quarantaine kan niet; terugzetten wel.')
    if eigen:
        n, fouten = Q.terug(c, eigen, [str(i) for i in (b.get('alertIds') or []) if i])
        return {'ok': n, 'errors': fouten, 'message': 'Terugzetten aangevraagd: de agent doet het bij de volgende check-in (meestal binnen enkele minuten) en controleert '
                'of het bestand echt terug is. De stand zie je bij Acties.' if n else (fouten or ['Niet gelukt.'])[0]}
    n, fouten = _q_actie([{'id': i} for i in ids], wat)
    host = str(b.get('hostname') or '')
    for k in [k for k in list(_CACHE) if k == 'q-kaart' or (isinstance(k, tuple) and k[:1] == ('q',))]:
        _CACHE.pop(k, None)   # stand van de quarantaine direct opnieuw opvragen
    if n and host:
        _q_markeer(c, host, set(b.get('paths') or []), [], 'teruggezet' if wat == 'restore' else 'verwijderd')
    if n:
        wie = _wie(c)
        tekst = f"{n} bestand(en) {'terugzetten uit quarantaine' if wat == 'restore' else 'definitief verwijderen uit quarantaine'} aangevraagd"
        c.L(f'Datto EDR: {host + ": " if host else ""}{tekst}.')
        alert_ids = [str(i) for i in (b.get('alertIds') or []) if i]

        def doe(d):
            d['acties'].append({'id': f'{int(time.time() * 1000):x}', 'at': _nu(), 'by': wie, 'host': host, 'agentId': '', 'alertIds': alert_ids,
                                'extension': 'Quarantaine: ' + ('terugzetten' if wat == 'restore' else 'verwijderen'), 'extId': '', 'args': {'ids': ids},
                                'task': '', 'state': 'klaar', 'status': 'aangevraagd bij Datto EDR (de agent voert het uit bij de volgende check-in)',
                                'message': tekst, 'done': _nu()})
            for aid in alert_ids:
                _geschiedenis(_dos(d, aid), wie, tekst)
        try:
            _dossier_schrijf(doe)
        except ApiFout as e:
            log.info('Datto EDR: quarantaine-actie niet in het dossier: %s', e)
    bericht = (fouten[0] if fouten and not n else
               f"{'Terugzetten' if wat == 'restore' else 'Verwijderen'} aangevraagd: Datto EDR doet het bij de volgende check-in van de agent "
               '(meestal binnen enkele minuten). De stand zie je bij de melding.' if n else '')
    return {'ok': n, 'errors': fouten, 'message': bericht}


BULK = {   # actie -> (extensie-naam (regex), niet (regex), omschrijving)
    'quarantaine': (r'quarantin', r'unquarantin|restore|release|herstel|terug', 'in quarantaine zetten'),
    'verwijderen': (r'delete|remove|verwijder', r'quarantin', 'bestand verwijderen'),
    'stoppen': (r'terminate|kill|stop process|proces', r'', 'proces stoppen'),
    'terugzetten': (r'restore file|release|terugzet', r'isolation', 'terugzetten uit quarantaine'),
}


def _bulk_ext(actie: str) -> tuple[dict | None, str]:
    """(extensie, '') of (None, reden): alleen een actie waarvan bekend is hoe het bestand of proces meegaat."""
    ja, nee, wat = BULK[actie]
    doel = 'proces' if actie == 'stoppen' else 'bestand'
    alle = [e for e in _respons_extensies() if re.search(ja, e['name'], re.I) and not (nee and re.search(nee, e['name'], re.I))
            and e['name'] not in (ISOLEER, HERSTEL)]
    e = next((e for e in alle if _doel_args(e, doel)), None)
    if e:
        return e, ''
    zonder = next((e for e in alle if _doel(e['name']) == doel), None)
    return None, _geen_arg(zonder, doel) if zonder else f"geen respons-actie voor '{wat}' actief in Datto EDR"


def _proces(tekst) -> str:
    """Het programma uit een opdrachtregel, zonder de argumenten (het pad mag spaties hebben)."""
    t = str(tekst or '').strip()
    m = re.match(r'"([^"]+)"', t) or re.match(r'(.+?\.(?:exe|com|scr|dll))(?=\s|$)', t, re.I)
    return m[1].strip() if m else t.split(' ')[0]


def _args_voor(e: dict, a: dict) -> dict:
    """Argumenten van de extensie vooringevuld uit de melding (pad, proces, hash), zoals de interface dat bij een losse actie doet."""
    v = {}
    proces = _doel(e['name']) == 'proces'
    for k in e.get('args') or []:
        if re.search(r'pid$', k, re.I):
            v[k] = a['process'] if str(a.get('process') or '').isdigit() else ''
        elif re.search(r'process|proces', k, re.I) or (proces and re.search(_DOEL_ARG['proces'], k, re.I)):
            v[k] = _proces(a.get('process'))
        elif re.search(r'path|file|bestand', k, re.I):
            v[k] = a.get('path') or ''
        elif re.search(r'hash|sha', k, re.I):
            v[k] = a.get('sha1') or ''
    return {k: w for k, w in v.items() if w}


@api('edr.bulk.opties')
def edr_bulk_opties(c: Ctx, b: dict) -> dict:
    """Welke bulk-acties deze Datto EDR-omgeving kan (quarantaine via de API, extensies voor de rest)."""
    _zet_auth(c)
    if not _sleutels():
        return {'actions': {}}
    uit = {}
    for k in BULK:
        e, reden = _bulk_ext(k)
        uit[k] = {'label': BULK[k][2], 'extension': e['name'] if e else '', 'reason': reden}
    uit['quarantaine']['setup'] = not uit['quarantaine']['extension']   # eerst inrichten (h_edrq)
    q = bool(_q_pad()) or Q.gereed()
    uit['terugzetten']['quarantine'] = q
    uit['verwijderen']['quarantine'] = q
    return {'actions': uit}


@api('edr.bulk')
def edr_bulk(c: Ctx, b: dict) -> dict:
    """{ids (meldingen), action: quarantaine|verwijderen|stoppen|terugzetten, ticketId?}: dezelfde actie op het bestand of proces van
    elke melding, per apparaat. Bestanden die al in quarantaine staan: terugzetten/verwijderen via de quarantaine (createRestore/
    DeleteFileJobs, in een keer); al in quarantaine bij 'quarantaine' = overslaan. De rest via de respons-extensie per melding
    (met het pad/proces van die melding), 4 tegelijk. Alles in het dossier (een keer schrijven) en als opmerking bij de melding."""
    _zet_auth(c)
    actie = str(b.get('action') or '')
    if actie not in BULK:
        raise ApiFout('Kies de actie.')
    ids = list(dict.fromkeys(str(i) for i in (b.get('ids') or []) if i))[:300]
    if not ids:
        raise ApiFout('Kies de meldingen.')
    wie, wat = _wie(c), BULK[actie][2]
    meldingen = [a for a in (_zoek_alert(i) for i in ids) if a]
    zoek = Agenten(_agents())
    ok, overgeslagen, fouten = [], [], []
    via_q: dict = {}        # quarantaine-id -> (item, melding)
    rest: list = []          # meldingen die via een extensie moeten
    eigen: dict = {}         # zelf opgesloten bestanden (h_edrq): id -> melding
    if actie in ('terugzetten', 'verwijderen', 'quarantaine'):
        for a in meldingen:
            g, reden = zoek.strikt(a['hostname'], a.get('agentId'), a.get('locationId'))
            if not g and zoek.dubbel(a['hostname']):
                overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': reden})
                continue
            q, _f = _quarantaine_van(g, a)
            treffer = [x for x in q if x.get('alertMatch')]
            if treffer and actie == 'quarantaine':
                overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': 'staat al in quarantaine'})
            elif treffer and actie == 'verwijderen' and all(x.get('own') for x in treffer):
                overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': 'is al opgesloten in quarantaine en kan niets meer doen'})
            elif treffer:
                for x in treffer:
                    if not x.get('own'):
                        via_q[x['id']] = (x, a)
                    elif actie == 'terugzetten' and x.get('canRestore'):
                        eigen[x['id']] = a
                    elif actie == 'terugzetten':
                        overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': x['state']})
            elif actie == 'terugzetten':
                rest.append(a)
            else:
                rest.append(a)
    else:
        rest = list(meldingen)
    for qid, a in eigen.items():
        n, f = Q.terug(c, [qid], [a['id']])
        if n:
            ok.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'how': 'quarantaine'})
        else:
            fouten += f[:1]
    # 1. quarantaine in een keer
    if via_q:
        n, f = _q_actie([x for x, _a in via_q.values()], 'restore' if actie == 'terugzetten' else 'delete')
        if n:
            per_host: dict = {}
            for x, a in via_q.values():
                per_host.setdefault(_host(a['hostname']), (a['hostname'], set(), []))
                per_host[_host(a['hostname'])][1].add(x.get('path'))
                per_host[_host(a['hostname'])][2].append(a['id'])
                ok.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'how': 'quarantaine'})
            for host, paden, aids in per_host.values():
                _q_markeer(c, host, paden, aids, 'teruggezet' if actie == 'terugzetten' else 'verwijderd')
        else:
            fouten += f[:1]
            rest += [a for _x, a in via_q.values() if actie == 'verwijderen']   # dan het bestand zelf verwijderen via de extensie
            if actie == 'terugzetten':
                overgeslagen += [{'id': a['id'], 'name': a.get('name'), 'why': (f or ['niet gelukt'])[0]} for _x, a in via_q.values()]
    # 2. de rest via de respons-extensie, per melding
    acties: list = []
    if rest:
        e, reden = _bulk_ext(actie)
        if not e and actie == 'quarantaine':
            raise ApiFout(Q.GEEN)
        if e and e['name'] == Q.Q_IN:   # hetzelfde bestand op hetzelfde apparaat maar een keer
            gezien: set = set()
            for a in list(rest):
                k = (a.get('agentId') or _host(a['hostname']), str(a.get('path') or '').lower())
                if k in gezien:
                    rest.remove(a)
                    overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': 'zelfde bestand als een andere gekozen melding'})
                gezien.add(k)
        if not e:
            if actie == 'terugzetten':
                reden = 'staat niet (meer) in quarantaine'
            overgeslagen += [{'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': reden} for a in rest]
        else:
            def een(a):
                agent, niet = zoek.strikt(a['hostname'], a.get('agentId'), a.get('locationId'))
                if not agent:
                    return a, None, None, niet
                if actie in ('quarantaine', 'verwijderen', 'terugzetten') and not a.get('path'):
                    return a, None, None, 'melding heeft geen bestandspad'
                args = _args_voor(e, a)
                if not any(args.get(k) for k in _doel_args(e, 'proces' if actie == 'stoppen' else 'bestand')):
                    return a, None, None, 'melding heeft geen proces' if actie == 'stoppen' else 'melding heeft geen bestandspad'
                if e['name'] in Q.EIGEN:
                    try:
                        args['path'] = Q.controleer_pad(args.get('path'))
                    except ApiFout as fout:
                        return a, None, None, str(fout)[:200]
                try:
                    soort, ref, e2 = _start_een_van(agent, e, args, [a['id']])
                    return a, (soort, ref, e2, args, agent), None, ''
                except ApiFout as fout:
                    return a, None, str(fout)[:200], ''
            with ThreadPoolExecutor(max_workers=4) as ex:
                for a, gelukt, fout, waarom in ex.map(een, rest):
                    if gelukt:
                        soort, ref, e2, args, agent = gelukt
                        ok.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'how': e2['name']})
                        acties.append({'id': f'{int(time.time() * 1000):x}{len(acties)}', 'at': _nu(), 'by': wie, 'host': agent.get('hostname') or a['hostname'],
                                       'agentId': agent.get('id') or '', 'alertIds': [a['id']], 'extension': e2['name'], 'extId': e2['id'], 'args': args,
                                       'task': ref, 'kind': soort, 'state': 'bezig' if ref else 'onbekend', 'status': '' if ref else 'gestart (geen taaknummer van Datto EDR)',
                                       'message': '', 'done': '', 'ticketId': b.get('ticketId'), 'check': time.time()})
                    elif waarom:
                        overgeslagen.append({'id': a['id'], 'name': a.get('name') or a.get('path'), 'why': waarom})
                    else:
                        fouten.append(f"{a.get('hostname')}: {fout}")
    if acties:
        def doe(d):
            d['acties'].extend(acties)
            for x in acties:
                for aid in x['alertIds']:
                    y = _dos(d, aid)
                    if y.get('status') in (None, '', 'nieuw'):
                        y['status'], y['by'] = 'bezig', wie
                    _geschiedenis(y, wie, f"respons-actie {x['extension']} gestart (in bulk)")
                Q.registreer(d, x)
        try:
            _dossier_schrijf(doe)
        except ApiFout as fout:
            log.info('Datto EDR: bulk-acties niet in het dossier: %s', fout)
    for x in ok[:25]:
        _opmerking(x['id'], f'{wat.capitalize()} aangevraagd door {wie} (in bulk vanuit Justdata beheer)')
    for k in [k for k in list(_CACHE) if k == 'q-kaart' or (isinstance(k, tuple) and k[:1] == ('q',))]:
        _CACHE.pop(k, None)
    hosts = sorted({_host(a['hostname']) for a in meldingen if any(o['id'] == a['id'] for o in ok)})
    c.L(f"Datto EDR: {wat} voor {len(ok)} melding(en)" + (f" op {', '.join(hosts[:5])}{' e.a.' if len(hosts) > 5 else ''}" if hosts else '') + ' (in bulk)'
        + (f'; {len(overgeslagen)} overgeslagen' if overgeslagen else '') + (f'; {len(fouten)} mislukt' if fouten else '') + '.')
    return {'ok': len(ok), 'done': ok, 'skipped': overgeslagen, 'errors': list(dict.fromkeys(fouten))[:10], 'label': wat,
            'tasks': [x['task'] for x in acties if x['task']]}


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


from . import h_edrq as Q  # noqa: E402 - onderaan: h_edrq gebruikt h_edr
