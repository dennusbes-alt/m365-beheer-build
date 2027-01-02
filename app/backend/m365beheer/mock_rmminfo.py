"""Testmodus: de extra gegevens van Datto RMM (h_rmminfo). Zo streng als de openbare beschrijving; verzonnen gegevens."""
from __future__ import annotations

import time

from .clients import ApiFout

GB = 1073741824
VARS: dict = {}
SITE: dict = {}   # aangepaste klantinstellingen
PROXY: dict = {}
ACC = [{'id': 90, 'name': 'JustdataNaam', 'value': 'Justdata', 'masked': False}]


def _ms(dagen: float) -> int:
    return int((time.time() - dagen * 86400) * 1000)


def _vul(dev: list) -> None:
    for i, d in enumerate(dev):
        d.setdefault('extIpAddress', f"203.0.113.{10 + sum(map(ord, d.get('siteUid') or 'x')) % 200}")
        d.setdefault('intIpAddress', f'192.168.{1 + i % 4}.{20 + i % 200}')
        d.setdefault('creationDate', _ms(3 if d['hostname'] in ('KOR-PC-RECEPTIE', 'LAPTOP-BEHEER') else 200 + i * 7))
        d.setdefault('lastReboot', _ms(i % 20))
        d.setdefault('lastAuditDate', _ms(0.4))
        d.setdefault('displayVersion', '4.4.2310.2310')
        d.setdefault('deviceClass', 'device')
        d.setdefault('siteId', 1)
        d.setdefault('id', 9000 + i)


def zet(R, dev: list) -> None:
    _vul(dev)
    oud = R._req
    VARS['s-1'] = [{'id': 1, 'name': 'KlantNummer', 'value': 'K-1001', 'masked': False}, {'id': 2, 'name': 'LicentieCode', 'value': '********', 'masked': True}]

    def req(m, pad, sl=None, **k):
        d = next((x for x in dev if pad.startswith('/api/v2/') and len(pad.split('/')) > 4 and x['uid'] in pad.split('/')), None)
        p = k.get('params') or {}
        if m == 'GET' and pad.startswith('/api/v2/audit/device/') and pad.count('/') == 5:
            a = oud(m, pad, sl, **k) or {}
            if a and d:
                a = {**a, 'osInfo': {'osName': d['operatingSystem'], 'osVersion': '10.0.26100', 'osArchitecture': '64-bit', 'osDisplayVersion': '24H2'}, 'baseBoard': {'manufacturer': 'Voorbeeld', 'product': 'X1'},
                     'videoBoards': [{'displayAdapter': 'Intel(R) UHD Graphics'}], 'displays': [{'instance': 'Scherm 1', 'screenWidth': 1920, 'screenHeight': 1080}],
                     'physicalMemory': [{'bank': 'BANK 0', 'size': 8 * GB, 'type': 'DDR4', 'speed': '3200 MHz', 'partNumber': 'M471'}],
                     'nics': [{'instance': 'Intel(R) Wi-Fi 6', 'ipv4': d.get('intIpAddress'), 'ipv6': 'fe80::1', 'macAddress': '02:00:5E:00:53:01', 'type': 'Wireless'}, {'instance': 'Ethernet', 'macAddress': '02:00:5E:00:53:02', 'type': 'Ethernet'}]}
                a['systemInfo'] = {**a.get('systemInfo', {}), 'totalCpuCores': 8}
                a['logicalDisks'] = a.get('logicalDisks', []) + [{'diskIdentifier': 'D:', 'description': 'Local Fixed Disk', 'size': 500 * GB, 'freespace': 410 * GB}]
            return a
        if m == 'GET' and pad == '/api/v2/account/sites':   # elke klant met apparaten heeft in het echt ook een site
            r = oud(m, pad, sl, **k) or {}
            er = {x.get('uid') for x in r.get('sites') or []}
            extra = {y['siteUid']: y.get('siteName') for y in dev if y.get('siteUid') and y['siteUid'] not in er}
            return {**r, 'sites': (r.get('sites') or []) + [{'uid': u, 'name': n} for u, n in extra.items()]} if not p.get('siteName') else r
        if m == 'GET' and pad.endswith('/patches') and p.get('installStatus') == 'INSTALLED':
            st, n = 'INSTALLED', 14
            return {'patches': [{'title': f'2026-{12 - i % 12:02d} Cumulatieve update voor Windows 11', 'kbArticleId': f'50{40000 + i}', 'releaseDate': _ms(20 + 30 * i), 'severity': 'CRITICAL' if i % 2 else 'IMPORTANT', 'type': 'SOFTWARE', 'installStatus': st} for i in range(n)], 'pageDetails': {}}
        if m == 'GET' and pad == '/api/v2/activity-logs':
            if not p.get('from'):
                raise ApiFout('Datto RMM 400: (testmodus) zonder from komt alleen het laatste kwartier', 400)
            x = next((y for y in dev if f'"{y["hostname"]}"' == p.get('searchQuery')), {})
            return {'activities': [{'id': str(i), 'entity': 'DEVICE', 'category': c, 'action': a, 'date': str(time.time() - i * 90000), 'deviceId': x.get('id'), 'hostname': x.get('hostname'), 'user': {'firstName': 'Servicedesk', 'lastName': 'A'}, 'details': t}
                                   for i, (c, a, t) in enumerate([('job', 'deployment', 'Job: Justdata console uitgevoerd'), ('device', 'move', 'Naar een andere site verplaatst'), ('remote', 'web_remote', 'Web remote gestart')])]}
        if m == 'GET' and pad.endswith('/alerts/resolved'):
            return {'alerts': [{'alertUid': 'op-1', 'priority': 'High', 'resolved': True, 'resolvedBy': 'Servicedesk A', 'resolvedOn': _ms(2), 'timestamp': _ms(3), 'alertContext': {'@class': 'perf_disk_usage_ctx', 'diskName': 'C:', 'totalVolume': 256, 'freeSpace': 8}, 'alertMonitorInfo': {}, 'alertSourceInfo': {}}], 'pageDetails': {}}
        if m == 'POST' and pad.endswith('/warranty') and d:
            d['warrantyDate'] = (k.get('json') or {}).get('warrantyDate')
            return {}
        if m == 'POST' and pad.endswith('/udf') and d:
            if not all(isinstance(w, str) for w in k['json'].values()):
                raise ApiFout('Datto RMM 400: (testmodus) eigen velden zijn tekst', 400)
            d.setdefault('udf', {}).update(k['json'])
            return {}
        if pad.startswith('/api/v2/account/variable'):
            if m == 'GET':
                return {'variables': ACC, 'pageDetails': {}}
            if m == 'PUT':
                ACC.append({'id': max([x['id'] for x in ACC], default=89) + 1, **k['json']})
                return {}
            x = next(y for y in ACC if str(y['id']) == pad.split('/')[-1])
            ACC.remove(x) if m == 'DELETE' else x.update(k['json'])
            return {}
        if pad.startswith('/api/v2/site/') and pad.count('/') == 4 and m in ('GET', 'POST'):
            u = pad.split('/')[4]
            if m == 'POST':
                if not (k.get('json') or {}).get('name'):
                    raise ApiFout('Datto RMM 400: (testmodus) name is verplicht', 400)
                SITE[u] = {**SITE.get(u, {}), **k['json']}
                return {}
            naam = next((y.get('siteName') for y in dev if y.get('siteUid') == u), None)
            return {'uid': u, 'name': naam, 'description': 'Hoofdvestiging', **SITE.get(u, {})} if naam else {}
        if pad.startswith('/api/v2/site/') and pad.endswith('/settings/proxy'):
            u = pad.split('/')[4]
            PROXY.pop(u, None) if m == 'DELETE' else PROXY.update({u: k['json']})
            return {}
        if pad.startswith('/api/v2/site/') and pad.count('/') >= 5:
            s, rest = pad.split('/')[4], pad.split('/')[5:]
            v = VARS.setdefault(s, [])
            if rest == ['settings']:
                return {'generalSettings': {'name': s, 'uid': s, 'description': SITE.get(s, {}).get('description', 'Hoofdvestiging'), 'onDemand': SITE.get(s, {}).get('onDemand', False)}, 'proxySettings': PROXY.get(s, {}), 'mailRecipients': [{'name': 'Servicedesk', 'email': 'servicedesk@voorbeeld.nl', 'receivesAlerts': True, 'receivesReports': False, 'receivesNewDevices': True}]}
            if rest == ['variables']:
                return {'variables': v, 'pageDetails': {}}
            if rest == ['filters']:
                return {'filters': [{'id': 1, 'name': 'Laptops buiten kantoor', 'description': 'Laptops met een ander publiek IP', 'type': 'site'}], 'pageDetails': {}}
            if rest == ['variable'] and m == 'PUT':
                v.append({'id': max([x['id'] for x in v], default=0) + 1, **k['json']})
                return {}
            if rest[0] == 'variable' and m in ('POST', 'DELETE'):
                x = next((y for y in v if str(y['id']) == rest[1]), None)
                if not x:
                    raise ApiFout('Datto RMM 404: (testmodus) variabele niet gevonden', 404)
                v.remove(x) if m == 'DELETE' else x.update(k['json'])
                return {}
        return oud(m, pad, sl, **k)
    R._req = req
