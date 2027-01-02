"""Datto RMM: alles van een apparaat, en per klant het beleid en de dekking (v2.173).

Paden en velden uit de openbare beschrijving van Datto (https://merlot-api.centrastage.net/api/v3/api-docs/Datto-RMM):
- GET /v2/audit/device|printer|esxihost/{uid}: hardware, schijven, netwerk, schermen, toner, virtuele servers.
- GET /v2/device/{uid}/patches, /alerts/resolved en /v2/activity-logs (zonder 'from' alleen het laatste kwartier).
- GET /v2/site/{uid}/settings, /variables en /filters. Afgeschermde variabelen: de app geeft nooit een waarde door.
- POST /v2/device/{uid}/warranty {warrantyDate: jjjj-mm-dd of null}.
Datto staat 600 leesvragen per minuut per account toe: de audit wordt dus per geopend apparaat gelezen, nooit voor de hele lijst.

NIET in de koppeling van Datto: nieuwe apparaten goedkeuren (Device Approvals) en elk beleid behalve patchbeleid (monitoring, EDR-uitrol,
software, agent). Daarvoor opent rmm.pagina de Datto-pagina in een venster van de app. Het adres van die pagina's staat nergens beschreven: de
app klikt het menu-item zelf aan, en onthoudt het adres (gedeeld, 'datto-paginas') zodra iemand er een keer is geweest.
EDR-beleid komt uit Datto EDR zelf (h_edrbeleid): daar staat welk beleid op de locatie van de klant geldt.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from . import h_rmm as R
from .clients import ApiFout, Draden
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .h_rmmmeldingen import _lees_fout, _uid
from .rechten import alleen_administratie, is_directie

log = logging.getLogger('m365beheer')
_KLANT: dict = {}        # siteUid -> (tijd, antwoord)
_PAG: dict = {'w': None}
PAGINAS = 'datto-paginas'
AV = {'RunningAndUpToDate': 'actief en bijgewerkt', 'RunningAndNotUpToDate': 'actief, maar niet bijgewerkt', 'NotRunning': 'staat uit', 'NotDetected': 'niet gevonden'}
LOGSOORT = {'job': 'opdracht', 'device': 'apparaat', 'remote': 'meekijken', 'alert': 'melding', 'audit': 'controle', 'patch': 'updates', 'policy': 'beleid'}
SOORT = {'device': 'Computer', 'printer': 'Printer', 'esxihost': 'ESXi-host', 'rmmnetworkdevice': 'Netwerkapparaat'}


def vergeet() -> None:
    _KLANT.clear()


# ---------------------------------------------------------------- vormgeven
def _gb(n) -> str:
    """Bytes (kleine getallen: MB) als leesbare tekst."""
    try:
        b = float(n)
    except (TypeError, ValueError):
        return ''
    if b <= 0:
        return ''
    b = b if b >= 1e6 else b * 1048576
    for deel, een in ((1024 ** 4, 'TB'), (1024 ** 3, 'GB'), (1024 ** 2, 'MB')):
        if b >= deel:
            return f'{b / deel:.1f}'.replace('.0', '').replace('.', ',') + f' {een}'
    return ''


def _tijd(w, met_tijd: bool = True) -> str:
    """Datum van Datto: milliseconden, seconden (met decimalen) of een ISO-datum."""
    if w in (None, '', 0, '0'):
        return ''
    vorm = '%d-%m-%Y %H:%M' if met_tijd else '%d-%m-%Y'
    try:
        g = float(w)
        return datetime.fromtimestamp(g / 1000 if g > 1e11 else g).strftime(vorm)
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        t = datetime.fromisoformat(str(w).strip().replace('Z', '+00:00'))
        return (t.astimezone() if t.tzinfo else t).strftime(vorm if len(str(w)) > 10 else '%d-%m-%Y')
    except ValueError:
        return str(w)[:16]


def _stempel(w) -> float:
    try:
        g = float(w)
        return g / 1000 if g > 1e11 else g
    except (TypeError, ValueError):
        pass
    try:
        t = datetime.fromisoformat(str(w or '').replace('Z', '+00:00'))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _rij(*paren) -> list:
    return [[l, str(w)] for l, w in paren if w not in (None, '', [], 0)]


def _iso_dag(w) -> str:
    s = _stempel(w)
    return datetime.fromtimestamp(s).strftime('%Y-%m-%d') if s else ''


def _computer(a: dict) -> dict:
    s, o, bios, bb = a.get('systemInfo') or {}, a.get('osInfo') or {}, a.get('bios') or {}, a.get('baseBoard') or {}
    cpus = [str(p.get('name') or '').strip() for p in a.get('processors') or [] if p.get('name')]
    cpu = (f'{len(cpus)} x ' if len(cpus) > 1 else '') + cpus[0] if cpus else ''
    mem = [m for m in a.get('physicalMemory') or [] if m.get('size')]
    schijven = []
    for x in a.get('logicalDisks') or []:
        try:
            tot, vrij = float(x.get('size') or 0), float(x.get('freespace') or 0)
        except (TypeError, ValueError):
            continue
        if tot <= 0:
            continue
        schijven.append({'name': x.get('diskIdentifier') or x.get('description') or 'Schijf', 'kind': x.get('description') or '', 'size': _gb(tot), 'free': _gb(vrij) or '0 GB',
                         'used': max(0, min(100, round(100 - vrij * 100 / tot)))})
    return {
        'hardware': _rij(('Merk', s.get('manufacturer')), ('Model', s.get('model')), ('Serienummer', bios.get('serialNumber')), ('Processor', cpu), ('Kernen', s.get('totalCpuCores')),
                         ('Werkgeheugen', _gb(s.get('totalPhysicalMemory'))), ('Videokaart', ', '.join(dict.fromkeys(str(v.get('displayAdapter')) for v in a.get('videoBoards') or [] if v.get('displayAdapter')))),
                         ('Moederbord', ' '.join(str(w) for w in (bb.get('manufacturer'), bb.get('product')) if w)), ('BIOS', bios.get('smBiosVersion')), ('BIOS van', _tijd(bios.get('releaseDate'), False))),
        'os': _rij(('Systeem', o.get('osName')), ('Versie', ' · '.join(str(w) for w in (o.get('osDisplayVersion'), o.get('osVersion')) if w)), ('Soort', o.get('osArchitecture')),
                   ('.NET', s.get('dotNetVersion')), ('Aangemeld bij de controle', s.get('username'))),
        'memory': [{'name': m.get('bank') or m.get('module') or 'Module', 'size': _gb(m.get('size')), 'info': ' · '.join(str(w) for w in (m.get('type'), m.get('speed'), m.get('partNumber')) if w)} for m in mem],
        'disks': schijven,
        'nics': [{'name': n.get('instance') or n.get('type') or 'Netwerkkaart', 'ipv4': n.get('ipv4') or '', 'ipv6': n.get('ipv6') or '', 'mac': n.get('macAddress') or '', 'kind': n.get('type') or ''} for n in a.get('nics') or []],
        'screens': [{'name': x.get('instance') or 'Scherm', 'size': f"{x['screenWidth']} x {x['screenHeight']}" if x.get('screenWidth') and x.get('screenHeight') else ''} for x in a.get('displays') or []],
        'devices': [{'name': x.get('deviceName') or '', 'kind': x.get('deviceType') or '', 'info': ' · '.join(str(w) for w in (x.get('driverManufacturer'), x.get('driverVersion')) if w)} for x in a.get('attachedDevices') or [] if x.get('deviceName')],
        'mobile': [r for m in a.get('mobileInfo') or [] for r in _rij(('IMEI', m.get('imei')), ('Simkaart', m.get('iccid')), ('Nummer', m.get('number')), ('Provider', m.get('operator')))],
        'snmp': _snmp(a)}


def _snmp(a: dict) -> list:
    n = a.get('snmpInfo') or {}
    return _rij(('Naam', n.get('snmpName')), ('Omschrijving', n.get('snmpDescription')), ('Locatie', n.get('snmpLocation')), ('Contact', n.get('snmpContact')), ('Serienummer', n.get('snmpSerial')), ('Aan sinds', n.get('snmpUptime')))


def _printer(a: dict) -> dict:
    s = a.get('systemInfo') or {}
    toner = []
    for x in a.get('printerMarkerSupplies') or []:
        try:
            m, n = float(x.get('maxCapacity')), float(x.get('suppliesLevel'))
            pct = max(0, min(100, round(n * 100 / m))) if m > 0 and n >= 0 else None
        except (TypeError, ValueError):
            pct = None
        toner.append({'name': x.get('description') or 'Toner', 'pct': pct})
    return {'hardware': _rij(('Merk', s.get('manufacturer')), ('Model', s.get('model')), ("Afgedrukte pagina's", (a.get('printer') or {}).get('printedPageCount'))), 'toner': toner, 'nics': _computer(a)['nics'], 'snmp': _snmp(a)}


def _esxi(a: dict) -> dict:
    s = a.get('systemInfo') or {}
    cpus = a.get('processors') or []
    ds = []
    for x in a.get('datastores') or []:
        tot, vrij = float(x.get('size') or 0), float(x.get('freeSpace') or 0)
        ds.append({'name': x.get('datastoreName') or 'Opslag', 'kind': ' · '.join(str(w) for w in (x.get('fileSystem'), x.get('status')) if w), 'size': _gb(tot), 'free': _gb(vrij) or '0 GB', 'used': max(0, min(100, round(100 - vrij * 100 / tot))) if tot else 0})
    return {'hardware': _rij(('Merk', s.get('manufacturer')), ('Model', s.get('model')), ('Servicetag', s.get('serviceTag')), ('Processor', (f'{len(cpus)} x ' if len(cpus) > 1 else '') + str(cpus[0].get('name') or '') if cpus else ''),
                             ('Kernen', sum(int(p.get('numberOfCores') or 0) for p in cpus)), ('Snapshots', s.get('numberOfSnapshots'))),
            'disks': ds, 'nics': [{'name': n.get('name') or '', 'ipv4': n.get('ipv4') or '', 'ipv6': n.get('ipv6') or '', 'mac': n.get('macAddress') or '', 'kind': ' '.join(str(w) for w in (n.get('type'), n.get('speed')) if w)} for n in a.get('nics') or []],
            'guests': [{'name': g.get('guestName') or '', 'mem': _gb(g.get('memorySizeTotal')), 'snaps': g.get('numberOfSnapshots') or 0} for g in a.get('guests') or []]}


# ---------------------------------------------------------------- een apparaat
@api('rmm.info')
def rmm_info(c: Ctx, b: dict) -> dict:
    """{uid, fresh}: alle gegevens van een apparaat zoals Datto ze kent (hardware, schijven, netwerk, agent, garantie, eigen velden)."""
    from . import h_vervanging as V
    _zet_auth(c)
    uid = _uid(b.get('uid'))
    try:
        ruw = R._req('GET', f'/api/v2/device/{uid}') or {}
    except ApiFout as e:
        if e.status == 404:
            raise ApiFout('Dit apparaat staat niet meer in Datto RMM. Ververs de lijst.', 404) from None
        raise _lees_fout(e, 'het apparaat') from None
    d, kl = R._vorm(ruw), str(ruw.get('deviceClass') or 'device')
    uit: dict = {'kind': kl, 'note': '', 'hardware': [], 'agent': _rij(
        ('Soort in Datto', SOORT.get(kl) or d['type']), ('Agentversie', ruw.get('displayVersion') or ruw.get('cagVersion')), ('Laatst gezien', R._laatst(d['lastSeen'])), ('Laatst opgestart', _tijd(ruw.get('lastReboot'))),
        ('Laatste controle (audit)', _tijd(ruw.get('lastAuditDate'))), ('Toegevoegd aan Datto', _tijd(ruw.get('creationDate'), False)), ('Domein of werkgroep', d['domain']),
        ('Bewaking gepauzeerd', 'ja' if ruw.get('suspended') else ''), ('Software volgens beleid', {'compliant': 'ja', 'non_compliant': 'nee'}.get(str(ruw.get('softwareStatus') or '').lower().replace(' ', '_').replace('-', '_'), ''))),
        'warranty': _iso_dag(ruw.get('warrantyDate')), 'mayEdit': not alleen_administratie(c.staat), 'publicIp': d['extIp'], 'ip': d['ip'],
        'av': {'name': d['av'] if d['av'] != d['avStatus'] else '', 'state': AV.get(d['avStatus'], d['avStatus']), 'ok': d['avStatus'] == 'RunningAndUpToDate'},
        'patchCounts': {'installed': d['patchIn'], 'pending': d['patchPend'], 'denied': d['patchNot']}}
    velden = ruw.get('udf') if isinstance(ruw.get('udf'), dict) else {f"udf{x.get('number') or i}": x.get('value') for i, x in enumerate(ruw.get('udfs') or [], 1) if isinstance(x, dict)}
    uit['udf'] = [[int(re.sub(r'[^0-9]', '', k) or 0), str(w)] for k, w in sorted(velden.items(), key=lambda x: int(re.sub(r'[^0-9]', '', x[0]) or 0)) if w not in (None, '')]
    try:
        if kl in ('printer', 'esxihost'):
            a = R._req('GET', f'/api/v2/audit/{kl}/{uid}') or {}
            uit.update(_printer(a) if kl == 'printer' else _esxi(a))
        else:
            if b.get('fresh'):
                V._AUDIT.pop(uid, None)
            uit.update(_computer(V._audit(uid)))
    except ApiFout as e:
        if e.status not in (400, 404):
            raise _lees_fout(e, 'de hardwaregegevens') from None
    if not uit['hardware'] and not uit.get('disks'):
        uit['note'] = 'Datto heeft nog geen hardwaregegevens van dit apparaat. Die komen na de eerste controle (audit) door de agent.'
    return uit


@api('rmm.info.updates')
def rmm_info_updates(c: Ctx, b: dict) -> dict:
    """{uid}: patchbeleid, updates die klaarstaan, niet goedgekeurd zijn en al geinstalleerd zijn."""
    from . import h_wupatch as P
    _zet_auth(c)
    uid = _uid(b.get('uid'))
    uit: dict = {'error': ''}
    with Draden(max_workers=3) as ex:
        f = {'policies': ex.submit(P._ophalen, uid), 'pending': ex.submit(_patches, uid, 'APPROVED_PENDING'), 'denied': ex.submit(_patches, uid, 'NOT_APPROVED'), 'installed': ex.submit(_patches, uid, 'INSTALLED')}
        for k, x in f.items():
            try:
                uit[k] = x.result()
            except ApiFout as e:
                uit[k] = []
                uit['error'] = str(_lees_fout(e, 'de updates'))[:250]
    return uit


ZWAAR = {'CRITICAL': 'kritiek', 'IMPORTANT': 'belangrijk', 'MODERATE': 'gemiddeld', 'LOW': 'laag'}


def _patches(uid: str, soort: str) -> list[dict]:
    from . import h_wupatch as P
    r = P._vraag(f'/api/v2/device/{uid}/patches', installStatus=soort).get('patches') or []
    uit = [{'title': p.get('title') or p.get('patchId') or '', 'kb': p.get('kbArticleId') or '', 'date': _tijd(p.get('releaseDate'), False), 's': _stempel(p.get('releaseDate')),
            'level': ZWAAR.get(str(p.get('severity') or '').upper(), ''), 'driver': p.get('type') == 'DRIVER', 'reboot': bool(p.get('rebootRequired'))} for p in r]
    return sorted(uit, key=lambda p: -p['s'])


@api('rmm.info.log')
def rmm_info_log(c: Ctx, b: dict) -> dict:
    """{uid, days}: wat er de laatste tijd met dit apparaat is gebeurd: activiteiten in Datto en opgeloste meldingen."""
    from .h_rmmmeldingen import vorm as melding
    _zet_auth(c)
    uid = _uid(b.get('uid'))
    dagen = max(1, min(90, int(b.get('days') or 30)))
    d = R._req('GET', f'/api/v2/device/{uid}') or {}
    sinds = datetime.now(timezone.utc) - timedelta(days=dagen)
    uit, fout = [], ''

    def act() -> list:
        p = {'size': 200, 'order': 'desc', 'from': sinds.strftime('%Y-%m-%dT%H:%M:%SZ'), 'entities': 'device', 'siteIds': d.get('siteId')}
        try:
            r = R._req('GET', '/api/v2/activity-logs', params={**p, 'searchQuery': f'"{d.get("hostname")}"'})
        except ApiFout as e:
            if e.status != 400:
                raise
            r = R._req('GET', '/api/v2/activity-logs', params=p)   # de zoektaal van Datto werd niet geaccepteerd: zelf filteren
        rijen = []
        for x in r.get('activities') or []:
            if x.get('deviceId') not in (None, d.get('id')) or (x.get('deviceId') is None and str(x.get('hostname') or '').lower() != str(d.get('hostname') or '').lower()):
                continue
            u = x.get('user') or {}
            rijen.append({'s': _stempel(x.get('date')), 'at': _tijd(x.get('date')), 'kind': LOGSOORT.get(str(x.get('category') or '').lower(), str(x.get('category') or '').replace('_', ' ').lower()), 'text': _schoon(x.get('details') or x.get('action')),
                          'who': ' '.join(w for w in (u.get('firstName'), u.get('lastName')) if w) or u.get('userName') or ''})
        return rijen

    def opgelost() -> list:
        r = R._req('GET', f'/api/v2/device/{uid}/alerts/resolved', params={'max': 50, 'page': 0}).get('alerts') or []
        rijen = []
        for a in r:
            s = _stempel(a.get('resolvedOn') or a.get('timestamp'))
            if s >= sinds.timestamp():
                m = melding(a)
                rijen.append({'s': s, 'at': _tijd(s), 'kind': 'melding opgelost', 'text': ' - '.join(w for w in (m.get('kind'), m.get('text')) if w)[:300], 'who': a.get('resolvedBy') or ''})
        return rijen
    for fn in (act, opgelost):
        try:
            uit += fn()
        except ApiFout as e:
            fout = str(_lees_fout(e, 'het logboek'))[:250]
    return {'rows': sorted(uit, key=lambda x: -x['s'])[:200], 'days': dagen, 'error': fout}


def _schoon(t) -> str:
    """Platte tekst; waarden achter wachtwoord- of sleutelnamen worden weggelaten."""
    t = re.sub(r'<[^>]+>', ' ', str(t or ''))
    t = re.sub(r'(?i)\b(\w*(?:password|wachtwoord|secret|token|apikey|encryption)\w*)(["\']?\s*[:=]\s*)("[^"]*"|\'[^\']*\'|\S+)', r'\1\2***', t)
    return re.sub(r'\s+', ' ', t).strip()[:400]


@api('rmm.garantie')
def rmm_garantie(c: Ctx, b: dict) -> dict:
    """{uid, date, name}: einde van de garantie vastleggen in Datto (leeg = weghalen)."""
    _zet_auth(c)
    if alleen_administratie(c.staat):
        raise ApiFout('De administratie kan hier alleen kijken.', 403)
    uid, dag = _uid(b.get('uid')), str(b.get('date') or '').strip()
    if dag:
        try:
            if not 2000 <= datetime.strptime(dag, '%Y-%m-%d').year <= 2100:
                raise ValueError
        except ValueError:
            raise ApiFout('Kies een geldige datum.') from None
    R._req('POST', f'/api/v2/device/{uid}/warranty', json={'warrantyDate': dag or None})
    nu = _iso_dag((R._req('GET', f'/api/v2/device/{uid}') or {}).get('warrantyDate'))
    if nu != dag:
        raise ApiFout('Datto nam de garantiedatum aan, maar toont hem nog niet. Kijk over een minuut nog eens.')
    c.L(f"Garantie van {str(b.get('name') or 'het apparaat')[:60]}: {_tijd(dag, False) if dag else 'weggehaald'}.")
    return {'warranty': nu}


# ---------------------------------------------------------------- per klant: beleid en dekking
def _weg(d: dict) -> bool:
    """Al 90 dagen niet gezien: telt niet mee in de dekking, anders lijkt elke klant met oude computers onbeveiligd."""
    return not d['online'] and (R._dagen_weg(d) or 0) >= 90


def _server(d: dict) -> bool:
    return 'server' in f"{d['type']} {d['os']}".lower()


def _pc(d: dict) -> bool:
    """Computers en servers waar antivirus en patchbeleid op horen (geen printers, switches of ESXi)."""
    return bool(re.search(r'windows|mac ?os|darwin', d['os'], re.I)) and d.get('cls') in ('', 'device', 'unknown', None)


def _edr() -> dict | None:
    """Agents van Datto EDR per RMM-apparaat en per computernaam; None = niet gekoppeld of niet te lezen."""
    from . import h_edr as E
    try:
        if not E._sleutels():
            return None
        ag, loc = [a for a in E._agents() if a['active'] and not a['marked']], E._locaties()
    except ApiFout as e:
        log.info('Dekking EDR: %s', str(e)[:120])
        return None
    return {'uid': {a['rmmUid'] for a in ag if a['rmmUid']}, 'naam': {(E._host(a['hostname']), E._klant(a, None, loc)) for a in ag}, 'host': E._host}


def _heeft_edr(e: dict, d: dict, per_naam: dict) -> bool:
    if d['uid'] in e['uid']:
        return True
    return any(R.zelfde_naam(d['site'], k) for k in per_naam.get(e['host'](d['name']), ()))


def _telling(lijst: list, e: dict | None, per_naam: dict) -> dict:
    pcs = [d for d in lijst if _pc(d) and not _weg(d)]
    win = [d for d in pcs if 'windows' in d['os'].lower()]
    zonder = [d for d in pcs if e is not None and not _heeft_edr(e, d, per_naam)]
    return {'n': len(lijst), 'online': sum(d['online'] for d in lijst), 'servers': sum(_server(d) for d in lijst), 'pcs': len(pcs), 'win': len(win), 'old': sum(_weg(d) for d in lijst),
            'noPolicy': [d for d in win if d['patch'] in ('NoPolicy', '')], 'patchError': [d for d in win if d['patch'] == 'InstallError'],
            'av': [d for d in pcs if d['avStatus'] not in ('RunningAndUpToDate', '')], 'noEdr': zonder}


def _per_naam(e: dict | None) -> dict:
    uit: dict = {}
    for h, k in (e or {}).get('naam', ()):
        uit.setdefault(h, []).append(k)
    return uit


def _edr_beleid(c: Ctx) -> tuple[list, str]:
    from . import h_edr as E
    from .h_edrbeleid import edr_beleid_lijst
    try:
        if not E._sleutels():
            return [], 'Datto EDR is niet gekoppeld.'
        return edr_beleid_lijst(c, {}).get('groups') or [], ''
    except ApiFout as e:
        return [], str(e)[:200]


def _edr_van(groepen: list, naam: str) -> list[dict]:
    """Beleid uit Datto EDR dat voor deze klant geldt: op de eigen locatie, of voor alle locaties."""
    uit: dict = {}
    for g in groepen:
        eigen = not g.get('org') and R.zelfde_naam(naam, g['name'])
        if eigen or g.get('org'):
            for p in g['policies']:
                if p['enabled']:
                    uit.setdefault(p['id'], {'id': p['id'], 'name': p['name'], 'kind': p['type'], 'exclusions': p['exclusions'], 'scope': 'klant' if eigen else 'alle klanten'})
    return sorted(uit.values(), key=lambda p: (p['scope'] != 'klant', p['kind'], p['name'].lower()))


@api('rmm.veld')
def rmm_veld(c: Ctx, b: dict) -> dict:
    """{uid, name, n: 1-300, value}: een eigen veld (UDF) van een apparaat vullen of leegmaken. Velden die niet meegaan, houden in Datto hun waarde."""
    _mag_wijzigen(c)
    uid, n, w = _uid(b.get('uid')), b.get('n'), str(b.get('value') or '').strip()
    if not str(n).isdigit() or not 1 <= int(n) <= 300:
        raise ApiFout('Kies een eigen veld van 1 tot 300.')
    if len(w) > 255:
        raise ApiFout('Een eigen veld is hooguit 255 tekens.')
    R._req('POST', f'/api/v2/device/{uid}/udf', json={f'udf{int(n)}': w})
    c.L(f"Eigen veld {int(n)} van {str(b.get('name') or 'het apparaat')[:60]} {'gewijzigd' if w else 'leeggemaakt'} in Datto RMM.")
    return {'n': int(n), 'value': w}


@api('rmm.klanten')
def rmm_klanten(c: Ctx, b: dict) -> dict:
    """{fresh}: alle klanten (Datto-sites) met hun beleid en dekking in tellingen. Kost geen extra vragen aan Datto."""
    from . import h_wupatch as P
    _zet_auth(c)
    if not R._sleutels():
        return {'configured': False, 'sites': []}
    per: dict = {}
    for d in R._apparaten(bool(b.get('fresh'))):
        per.setdefault(d['siteUid'], []).append(d)
    with Draden(max_workers=2) as ex:
        f_e, f_b = ex.submit(_edr), ex.submit(_edr_beleid, c)
        e, (groepen, fout) = f_e.result(), f_b.result()
    pn, uit = _per_naam(e), []
    for uid, s in R._sites().items():
        if s.get('name') == R.OPRUIM_SITE:
            continue
        t = _telling(per.get(uid, []), e, pn)
        bekend = sorted({p['name'] for d in per.get(uid, []) for p in P._bekend(d['uid']) or [] if p['on']})
        uit.append({'uid': uid, 'name': s.get('name') or '', **{k: t[k] for k in ('n', 'online', 'servers', 'pcs', 'win', 'old')}, **{k: len(t[k]) for k in ('noPolicy', 'patchError', 'av', 'noEdr')},
                    'edr': [p['name'] for p in _edr_van(groepen, s.get('name') or '')], 'patch': bekend})
    return {'configured': True, 'sites': sorted(uit, key=lambda x: x['name'].lower()), 'edr': e is not None, 'edrError': fout, 'owner': is_directie(c.staat)}


@api('rmm.klant')
def rmm_klant(c: Ctx, b: dict) -> dict:
    """{siteUid, fresh}: beleid, dekking en instellingen van een klant in Datto, in gewone taal."""
    from . import h_wupatch as P
    _zet_auth(c)
    uid = _uid(b.get('siteUid'), 'klant')
    item = _KLANT.get(uid)
    if item and not b.get('fresh') and time.time() - item[0] < 300:
        return item[1]
    s = R.site_van(uid)
    if not s:
        raise ApiFout('Deze klant staat niet in Datto RMM. Ververs de lijst.')
    naam = s.get('name') or ''
    lijst = [d for d in R._apparaten(bool(b.get('fresh'))) if d['siteUid'] == uid]

    def lees(pad: str, sleutel: str | None = None):
        try:
            return (R._alles(f'/api/v2/site/{uid}/{pad}', sleutel, 10) if sleutel else R._req('GET', f'/api/v2/site/{uid}/{pad}') or {}), ''
        except ApiFout as e:
            return ([] if sleutel else {}), str(_lees_fout(e, 'de instellingen van deze klant'))[:200]
    win = [d for d in lijst if _pc(d) and not _weg(d) and 'windows' in d['os'].lower()]
    met = [d for d in win if d['patch'] not in ('NoPolicy', '')]
    with Draden(max_workers=6) as ex:
        f_s, f_v, f_f = ex.submit(lees, 'settings'), ex.submit(lees, 'variables', 'variables'), ex.submit(lees, 'filters', 'filters')
        f_e, f_b = ex.submit(_edr), ex.submit(_edr_beleid, c)
        f_p = ex.submit(P.haal, [d['uid'] for d in met], 40, 12)
        (inst, f1), (var, f2), (flt, f3), e, (groepen, edr_fout) = f_s.result(), f_v.result(), f_f.result(), f_e.result(), f_b.result()
        f_p.result()
    t = _telling(lijst, e, _per_naam(e))
    beleid: dict = {}
    gelezen = 0
    for d in met:
        r = P._bekend(d['uid'])
        gelezen += r is not None
        for p in r or []:
            beleid.setdefault(p['uid'] or p['name'], {**p, 'devices': []})['devices'].append(d['name'])
    kort = lambda l: [{'uid': d['uid'], 'name': d['name'], 'info': AV.get(d['avStatus'], d['avStatus']) or d['os']} for d in sorted(l, key=lambda d: d['name'].lower())]  # noqa: E731
    alg, prox = inst.get('generalSettings') or {}, inst.get('proxySettings') or s.get('proxySettings') or {}
    uit = {'uid': uid, 'name': naam, 'devices': t['n'], 'online': t['online'], 'pcs': t['pcs'], 'win': t['win'], 'servers': t['servers'], 'old': t['old'],
           'patch': sorted(beleid.values(), key=lambda p: (not p['on'], p['name'].lower())), 'patchRead': [gelezen, len(met)], 'noPolicy': kort(t['noPolicy']), 'patchError': kort(t['patchError']),
           'edr': _edr_van(groepen, naam), 'edrLinked': e is not None, 'edrError': edr_fout, 'noEdr': kort(t['noEdr']), 'av': kort(t['av']),
           'settings': _rij(('Omschrijving', alg.get('description') or s.get('description')), ('Notitie', s.get('notes')), ('Alleen op aanvraag (OnDemand)', 'ja' if alg.get('onDemand') or s.get('onDemand') else 'nee'),
                            ('Splashtop vanzelf installeren', 'ja' if s.get('splashtopAutoInstall') else 'nee'), ('Autotask-bedrijf', s.get('autotaskCompanyName') or 'niet gekoppeld'),
                            ('Proxy', f"{prox.get('host')}:{prox.get('port')}" if prox.get('host') else '')),
           'edit': {'name': naam, 'description': alg.get('description') or s.get('description') or '', 'notes': s.get('notes') or '', 'onDemand': bool(alg.get('onDemand') or s.get('onDemand')), 'splashtop': bool(s.get('splashtopAutoInstall')),
                    'proxy': {'host': prox.get('host') or '', 'port': prox.get('port') or '', 'type': prox.get('type') or 'http', 'username': prox.get('username') or ''}},
           'mayEdit': not alleen_administratie(c.staat), 'mail': [{'name': m.get('name') or '', 'email': m.get('email') or '', 'gets': [n for k, n in (('receivesAlerts', 'meldingen'), ('receivesReports', 'rapporten'), ('receivesNewDevices', 'nieuwe apparaten')) if m.get(k)]} for m in inst.get('mailRecipients') or []],
           'vars': [_var(v) for v in var],
           'filters': [{'name': f.get('name') or '', 'text': f.get('description') or ''} for f in flt], 'error': f1 or f2 or f3, 'at': time.strftime('%H:%M')}
    _KLANT[uid] = (time.time(), uit)
    return uit


def _mag_wijzigen(c: Ctx) -> None:
    _zet_auth(c)
    if alleen_administratie(c.staat):
        raise ApiFout('De administratie kan hier alleen kijken.', 403)


@api('rmm.klant.zet')
def rmm_klant_zet(c: Ctx, b: dict) -> dict:
    """{siteUid, description?, notes?, onDemand?, splashtop?, proxy?: {host, port, type, username, password} | {weg: true}}: instellingen van een klant (site).
    Alles wat niet meegaat, blijft zoals het nu in Datto staat. Het wachtwoord van de proxy wordt nergens bewaard of gelogd."""
    _mag_wijzigen(c)
    uid = _uid(b.get('siteUid'), 'klant')
    nu = R._req('GET', f'/api/v2/site/{uid}') or {}
    if not nu.get('name'):
        raise ApiFout('Deze klant staat niet in Datto RMM. Ververs de lijst.')
    was = {'name': nu['name'], 'description': nu.get('description') or '', 'notes': nu.get('notes') or '', 'onDemand': bool(nu.get('onDemand')), 'splashtopAutoInstall': bool(nu.get('splashtopAutoInstall'))}
    wil = {**was, **{k: str(b[k] or '').strip()[:1000] for k in ('description', 'notes') if k in b}, **({'onDemand': bool(b['onDemand'])} if 'onDemand' in b else {}), **({'splashtopAutoInstall': bool(b['splashtop'])} if 'splashtop' in b else {})}
    p = b.get('proxy') or {}
    if p and not p.get('weg'):
        host, poort = str(p.get('host') or '').strip(), str(p.get('port') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,253}', host) or not poort.isdigit() or not 1 <= int(poort) <= 65535 or p.get('type') not in ('http', 'socks4', 'socks5'):
            raise ApiFout('Vul bij de proxy een servernaam, een poort van 1 tot 65535 en een soort in.')
        p = {'host': host, 'port': int(poort), 'type': p['type'], **{k: str(p[k]) for k in ('username', 'password') if p.get(k)}}
    if wil != was:
        R._req('POST', f'/api/v2/site/{uid}', json=wil)
        namen = {'description': 'omschrijving', 'notes': 'notitie', 'onDemand': 'alleen op aanvraag', 'splashtopAutoInstall': 'Splashtop vanzelf installeren'}
        c.L(f"Datto RMM, {nu['name']}: {', '.join(n for k, n in namen.items() if wil[k] != was[k])} gewijzigd.")
    if p:
        R._req('DELETE' if p.get('weg') else 'POST', f'/api/v2/site/{uid}/settings/proxy', **({} if p.get('weg') else {'json': p}))
        c.L(f"Datto RMM, {nu['name']}: proxy {'weggehaald' if p.get('weg') else 'ingesteld'}.")
    _KLANT.pop(uid, None)
    R.vergeet_sites()
    return {}


def _account_recht(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Variabelen voor alle klanten zijn alleen voor de directie.', 403)


@api('rmm.variabelen')
def rmm_variabelen(c: Ctx, b: dict) -> dict:
    """Variabelen die bij alle klanten gelden (account), alleen directie. Afgeschermde waarden gaan nooit mee."""
    _zet_auth(c)
    _account_recht(c)
    return {'vars': [_var(v) for v in R._alles('/api/v2/account/variables', 'variables', 10)]}


def _var(v: dict) -> dict:
    return {'id': v.get('id'), 'name': v.get('name') or '', 'value': '' if v.get('masked') else str(v.get('value') or '')[:300], 'masked': bool(v.get('masked'))}


@api('rmm.variabele')
def rmm_variabele(c: Ctx, b: dict) -> dict:
    """{siteUid | account: true, id?, name, value, masked, weg?}: variabele van een klant (site) of van alle klanten toevoegen, wijzigen of weghalen. Waarden komen nooit in het logboek."""
    _mag_wijzigen(c)
    naam, vid = str(b.get('name') or '').strip(), b.get('id')
    if b.get('account'):
        _account_recht(c)
        uid, s, basis = '', {'name': 'alle klanten'}, '/api/v2/account'
    else:
        uid = _uid(b.get('siteUid'), 'klant')
        s, basis = R.site_van(uid), f'/api/v2/site/{uid}'
    if not s:
        raise ApiFout('Deze klant staat niet in Datto RMM. Ververs de lijst.')
    pad = basis + '/variable'
    nu = R._alles(basis + '/variables', 'variables', 10)
    oud = next((v for v in nu if vid is not None and str(v.get('id')) == str(vid)), None)
    if vid is not None and not oud:
        raise ApiFout('Deze variabele bestaat niet meer. Ververs het scherm.')
    if b.get('weg'):
        if not oud:
            raise ApiFout('Kies een variabele.')
        R._req('DELETE', f"{pad}/{oud['id']}")
        c.L(f"Variabele {oud.get('name')} bij {s.get('name')} weggehaald in Datto RMM.")
    else:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,99}', naam):
            raise ApiFout('De naam mag alleen letters, cijfers en _ bevatten en begint met een letter.')
        if any(str(v.get('name') or '').lower() == naam.lower() and v is not oud for v in nu):
            raise ApiFout(f'Er is al een variabele {naam} bij deze klant.')
        waarde = str(b.get('value') or '')
        if not waarde:
            raise ApiFout('Vul een waarde in.')
        if oud:
            R._req('POST', f"{pad}/{oud['id']}", json={'name': naam, 'value': waarde})
        else:
            R._req('PUT', pad, json={'name': naam, 'value': waarde, 'masked': bool(b.get('masked'))})
        c.L(f"Variabele {naam} bij {s.get('name')} {'gewijzigd' if oud else 'toegevoegd'} in Datto RMM.")
    _KLANT.pop(uid, None)
    return {}


@api('rmm.nieuw')
def rmm_nieuw(c: Ctx, b: dict) -> dict:
    """{fresh, days}: apparaten die kort geleden in Datto zijn gekomen, en of de goedkeurpagina al bekend is."""
    _zet_auth(c)
    if not R._sleutels():
        return {'configured': False, 'devices': []}
    grens = time.time() - max(1, min(60, int(b.get('days') or 14))) * 86400
    rij = sorted((d for d in R._apparaten(bool(b.get('fresh'))) if _stempel(d['created']) > grens), key=lambda d: -_stempel(d['created']))
    return {'configured': True, 'devices': [{'uid': d['uid'], 'name': d['name'], 'site': d['site'], 'user': d['user'], 'os': d['os'], 'online': d['online'], 'at': _tijd(d['created'])} for d in rij[:200]],
            'window': R.VENSTER is not None, 'known': bool(_paginas().get('goedkeuren'))}


# ---------------------------------------------------------------- pagina's van Datto zelf
SOORTEN = {'goedkeuren': ('Datto RMM: nieuwe apparaten goedkeuren', 'approv', ['device approvals', 'device approval', 'approvals']),
           'beleid': ('Datto RMM: beleid', 'polic', ['policies', 'all policies'])}
STAP = 2.0          # seconden tussen twee keer kijken


def _paginas() -> dict:
    import json
    try:
        r = json.loads(GEDEELD.lees_raw(PAGINAS) or '{}')
        return r if isinstance(r, dict) else {}
    except (ValueError, TypeError, ApiFout):
        return {}


def _datto(url: str) -> bool:
    u = urlsplit(str(url or ''))
    h = (u.hostname or '').lower()
    return u.scheme == 'https' and h.endswith(('.centrastage.net', '.rmm.datto.com')) or u.scheme == 'https' and h == 'rmm.datto.com'


def _portaal() -> str:
    """Startpagina van het eigen Datto-platform: zoals Datto die zelf bij apparaten en klanten meegeeft."""
    for w in [s.get('portalUrl') for s in R._sites().values()] + [d['portal'] for d in R._apparaten()[:20]]:
        if _datto(w):
            return f'https://{urlsplit(w).hostname}/'
    return str((R._sleutels() or {}).get('url') or '').replace('-api.', '.') + '/'


def _kaal(url: str) -> str:
    """Adres zonder zoekdeel (daar kan iets van de aanmelding in staan)."""
    u = urlsplit(url)
    return f'https://{u.hostname}{u.path}' + (f'#{u.fragment}' if u.fragment.startswith('/') and '=' not in u.fragment else '')


def _onthoud(soort: str, url: str) -> None:
    import json
    try:
        p = _paginas()
        if p.get(soort) != url:
            GEDEELD.schrijf_raw(PAGINAS, json.dumps({**p, soort: url}))
            log.info('Datto-pagina %s onthouden', soort)
    except ApiFout as e:
        log.info('Datto-pagina niet onthouden: %s', str(e)[:120])


# Alleen een link of menu-item met precies deze tekst: nooit een knop op de pagina zelf (zoals Approve)
_KLIK = """(function(t){var l=[].slice.call(document.querySelectorAll('a,[role="menuitem"],[role="link"],nav li,nav span'));
for(var i=0;i<l.length;i++){var x=(l[i].textContent||'').trim().toLowerCase();if(t.indexOf(x)>=0&&l[i].offsetParent!==null){l[i].click();return 1}}return 0})(%s)"""


def _meelopen(w, soort: str, leren: bool) -> None:
    """Zolang het venster open is: het juiste menu-item aanklikken na het aanmelden, en het adres van de pagina onthouden."""
    import json
    _, deel, teksten = SOORTEN[soort]
    kliks = 0
    while _PAG.get('w') is w:
        time.sleep(STAP)
        try:
            url = w.get_current_url() or ''
        except Exception:  # noqa: BLE001 - venster dicht
            return
        if not _datto(url) or re.search(r'login|signin|sso|oauth|auth', urlsplit(url).path, re.I):
            continue
        if deel in urlsplit(url).path.lower() + urlsplit(url).fragment.lower():
            if leren:
                _onthoud(soort, _kaal(url))
            return
        if kliks < 8:
            kliks += 1
            try:
                w.evaluate_js(_KLIK % json.dumps(teksten))
            except Exception as e:  # noqa: BLE001 - pagina nog aan het laden
                log.info('Datto-pagina %s: %s', soort, str(e)[:80])


@api('rmm.pagina')
def rmm_pagina(c: Ctx, b: dict) -> dict:
    """{soort: goedkeuren|beleid, siteUid?}: de pagina van Datto openen in een venster van de app. De medewerker kijkt en klikt daar zelf."""
    _zet_auth(c)
    soort = b.get('soort')
    if soort not in SOORTEN:
        raise ApiFout('Onbekende pagina.')
    bekend = _paginas().get(soort) or ''
    site = R.site_van(str(b['siteUid'])) if b.get('siteUid') else None
    url = str((site or {}).get('portalUrl') or '') if site else ''
    url = url if _datto(url) else bekend if _datto(bekend) else _portaal()
    if not _datto(url):
        raise ApiFout('Het adres van Datto RMM is niet bekend. Controleer de koppeling bij Instellingen.')
    if R.VENSTER is None:
        return {'url': url, 'window': False, 'known': _datto(bekend)}
    oud = _PAG.get('w')
    if oud is not None:
        try:
            oud.destroy()
        except Exception:  # noqa: BLE001 - al dicht
            pass

    def dicht() -> None:
        if _PAG.get('w') is w:
            _PAG['w'] = None
            _KLANT.clear()
            R._APP_CACHE.pop('dev', None)   # net goedgekeurde apparaten meteen in de lijst
    w = R.VENSTER(url, SOORTEN[soort][0], dicht)
    _PAG['w'] = w
    threading.Thread(target=_meelopen, args=(w, soort, not site), daemon=True, name='dattopagina').start()
    return {'window': True, 'known': _datto(bekend)}


@api('rmm.pagina.stand')
def rmm_pagina_stand(c: Ctx, b: dict) -> dict:
    """Staat het Datto-venster nog open?"""
    return {'open': _PAG.get('w') is not None}
