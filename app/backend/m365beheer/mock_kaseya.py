"""Testmodus: strenge nagebootste antwoorden van Datto RMM (meldingen, software, Patch Now), Autotask (geschiedenis, apparaten, waarschuwingen),
RocketCyber (onderdrukkingen, agents), Datto BCDR en Pax8 (conceptfactuur). De echte handlers draaien hierop, ook in de tests. Verkeerde paden,
parameters of een body die er niet hoort, geven dezelfde foutcodes als de echte API. Elke functie geeft (code, antwoord), of None als het pad
hier niet bij hoort."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

NU = datetime.now(timezone.utc)
iso = lambda **k: (NU - timedelta(**k)).strftime('%Y-%m-%dT%H:%M:%SZ')   # noqa: E731
FOUT = lambda code, tekst='fout': (code, {'error': tekst})   # noqa: E731


def pagina(rijen: list, sleutel: str, p: dict, hoogste: int) -> tuple:
    """Paginering van Datto RMM: page vanaf 0, max met een bovengrens, nextPageUrl zolang er meer is."""
    try:
        n, m = int(p.get('page') or 0), int(p.get('max') or hoogste)
    except (TypeError, ValueError):
        return FOUT(400)
    if set(p) - {'page', 'max', 'muted'} or n < 0 or not 0 < m <= hoogste:
        return FOUT(400, 'ongeldige paginering')
    deel = rijen[n * m:(n + 1) * m]
    return 200, {'pageDetails': {'count': len(deel), 'totalCount': len(rijen), 'prevPageUrl': None, 'nextPageUrl': f'x?page={n + 1}' if (n + 1) * m < len(rijen) else None}, sleutel: deel}


# ---------------------------------------------------------------- Datto RMM
class Rmm:
    def __init__(self, apparaten: list, meldingen: list | None = None, max_meldingen: int = 100):
        self.dev = apparaten   # lijst met uid, hostname, siteName, siteUid, operatingSystem, online
        self.max = max_meldingen
        self.meld = meldingen if meldingen is not None else self._voorbeeld()
        self.patch: list = []
        self.beleid = lambda uid: []
        self.software = {}

    def _bron(self, d: dict) -> dict:
        return {'deviceUid': d['uid'], 'deviceName': d['hostname'], 'siteUid': d.get('siteUid') or 's-1', 'siteName': d.get('siteName') or ''}

    def _voorbeeld(self) -> list:
        ctx = [('Critical', {'@class': 'perf_disk_usage_ctx', 'diskName': 'C:', 'totalVolume': 256, 'freeSpace': 7.5, 'unitOfMeasure': 'FREE', 'diskNameDesignation': 'Windows'}, 'T20261128.0104'),
               ('High', {'@class': 'srvc_status_ctx', 'processName': 'Print Spooler', 'status': 'STOPPED'}, None),
               ('High', {'@class': 'antivirus_ctx', 'productName': 'Windows Defender', 'status': 'RUNNINGNOTUPTODATE'}, None),
               ('Moderate', {'@class': 'eventlog_ctx', 'logName': 'System', 'source': 'disk', 'code': '7', 'type': 'Error', 'description': 'The device has a bad block.', 'triggerCount': 4}, None),
               ('Low', {'@class': 'comp_script_ctx', 'samples': {'Status': 'Back-up van Veeam is 3 dagen oud'}}, None),
               ('Information', {'@class': 'onbekend_ctx', 'iets': 1}, None)]
        return [{'alertUid': f'al-{i + 1}', 'priority': p, 'diagnostics': 'Nagebootste uitvoer van de controle.' if i == 4 else None, 'resolved': False, 'resolvedBy': None, 'resolvedOn': None, 'muted': False,
                 'ticketNumber': t, 'timestamp': iso(hours=3 * i + 1), 'alertMonitorInfo': {'sendsEmails': False, 'createsTicket': bool(t)}, 'alertContext': c, 'alertSourceInfo': self._bron(self.dev[i % min(3, len(self.dev))]),
                 'responseActions': [{'actionTime': iso(hours=1), 'actionType': 'TICKET_CREATION_ERROR', 'description': ''}] if i == 1 else [], 'autoresolveMins': 0} for i, (p, c, t) in enumerate(ctx)]

    def antwoord(self, m: str, pad: str, params=None, json=None):
        p, d = dict(params or {}), None
        if pad.startswith('/api/v2/alert/'):
            deel = pad[len('/api/v2/alert/'):].split('/')
            a = next((x for x in self.meld if x['alertUid'] == deel[0]), None)
            if m == 'GET' and len(deel) == 1:
                return (200, dict(a)) if a else FOUT(404)
            if m == 'POST' and deel[1:] == ['resolve']:
                if json is not None or p:
                    return FOUT(400, 'geen body')
                if not a:
                    return FOUT(404)
                if a.get('weiger'):
                    return FOUT(a['weiger'])
                if a['resolved']:
                    return FOUT(409)
                if not a.get('blijft'):
                    a.update(resolved=True, resolvedOn=iso())
                return 200, None
            return FOUT(405)
        if pad == '/api/v2/account/alerts/open' and m == 'GET':
            return pagina([a for a in self.meld if not a['resolved']], 'alerts', p, self.max)
        x = re.fullmatch(r'/api/v2/(audit/)?device/([^/]+)/(alerts/open|software|patch-now|policies/patch-management)', pad)
        if not x or bool(x[1]) != (x[3] == 'software'):
            return None
        d = next((y for y in self.dev if y['uid'] == x[2]), None)
        if not d:
            return FOUT(404)
        if x[3] == 'alerts/open':
            return pagina([a for a in self.meld if not a['resolved'] and a['alertSourceInfo']['deviceUid'] == d['uid']], 'alerts', p, self.max) if m == 'GET' else FOUT(405)
        if x[3] == 'software':
            if d.get('deviceClass', 'device') != 'device':
                return FOUT(400)
            s = self.software.get(d['uid'], [{'name': n, 'version': v} for n, v in (('Microsoft 365 Apps voor bedrijven - nl-nl', '16.0.18324.20194'), ('Google Chrome', '131.0.6778.205'), ('7-Zip 24.08 (x64)', '24.08'), ('Datto RMM', '4.4.2230'), ('Adobe Acrobat (64-bit)', '24.005.20320'))])
            return pagina(s, 'software', p, 250) if m == 'GET' else FOUT(405)
        if x[3] == 'policies/patch-management':
            b = self.beleid(d['uid'])
            return None if b is None else pagina(b, 'policies', p, 250)
        if m != 'PUT':
            return FOUT(405)
        if set(json or {}) != {'policyUid'} or not json['policyUid']:
            return FOUT(400)
        b = next((y for y in self.beleid(d['uid']) or [] if y.get('policyUid') == json['policyUid']), None)
        if 'windows' not in d.get('operatingSystem', '').lower() or not b or not b.get('enabled') or (b.get('approval') or {}).get('auditOnly'):
            return FOUT(422)
        self.patch.append((d['uid'], json['policyUid']))
        return 200, {'timestamp': iso(), 'status': 200, 'message': 'Patch Now initiated', 'path': pad}


# ---------------------------------------------------------------- Autotask
class Autotask:
    CI = {'id', 'referenceTitle', 'serialNumber', 'productID', 'contactID', 'companyID', 'isActive', 'rmmDeviceAuditHostname', 'rmmDeviceAuditLastUser'}
    TYPES = [{'value': '1', 'label': 'Company Detail Alert', 'isActive': True}, {'value': '2', 'label': 'New Ticket Alert', 'isActive': True}, {'value': '3', 'label': 'Ticket Detail Alert', 'isActive': True}]

    def __init__(self, kind_pad: bool = True):
        self.kind_pad = kind_pad   # False: deze zone kent Companies/{id}/Alerts niet
        self.ci = [{'id': 7001, 'companyID': 101, 'referenceTitle': 'KOR-LT-001', 'serialNumber': 'SN-TEST-1', 'productID': None, 'contactID': 501, 'isActive': True, 'rmmDeviceAuditHostname': 'KOR-LT-001', 'rmmDeviceAuditLastUser': 'testgebruiker'},
                   {'id': 7002, 'companyID': 101, 'referenceTitle': None, 'serialNumber': '', 'productID': None, 'contactID': None, 'isActive': True, 'rmmDeviceAuditHostname': 'KOR-SRV-01', 'rmmDeviceAuditLastUser': None},
                   {'id': 7003, 'companyID': 101, 'referenceTitle': 'Oude laptop', 'serialNumber': '', 'productID': None, 'contactID': None, 'isActive': False},
                   {'id': 7004, 'companyID': 102, 'referenceTitle': 'Andere klant', 'serialNumber': '', 'productID': None, 'contactID': None, 'isActive': True}]
        self.op_ticket: dict = {}     # ticket-id -> configurationItemID
        self.alerts = [{'id': 1, 'companyID': 101, 'alertTypeID': 3, 'alertText': 'Bel altijd eerst de contactpersoon voordat je iets herstart.'}]
        self.hist = lambda tid: [
            {'id': 1, 'ticketID': tid, 'action': 'Created', 'date': iso(days=2), 'detail': '', 'resourceID': None},
            {'id': 2, 'ticketID': tid, 'action': 'Primary Resource Changed', 'date': iso(days=1, hours=5), 'detail': 'Changed from "None" to "Servicedesk Test"', 'resourceID': 30},
            {'id': 3, 'ticketID': tid, 'action': 'Status Changed', 'date': iso(days=1, hours=4), 'detail': 'Changed from "New" to "In Progress"', 'resourceID': 30},
            {'id': 4, 'ticketID': tid, 'action': 'Queue Changed', 'date': iso(hours=3), 'detail': 'Changed from "Level I Support" to "Level II Support"', 'resourceID': 30}]

    def antwoord(self, m: str, pad: str, body=None, ticket: dict | None = None):
        b, pad = body or {}, pad.strip('/')
        if pad in ('TicketHistory/query', 'ConfigurationItems/query', 'CompanyAlerts/query') and m == 'POST':
            f = b.get('filter')
            if set(b) - {'filter', 'MaxRecords', 'IncludeFields'} or not isinstance(f, list) or not f or any(set(x) != {'op', 'field', 'value'} for x in f) or not 0 < int(b.get('MaxRecords') or 500) <= 500:
                return 500, {'errors': ['Ongeldige zoekvraag.']}
            if pad.startswith('TicketHistory'):
                if len(f) != 1 or f[0]['op'] != 'eq' or f[0]['field'] != 'ticketID':
                    return 500, {'errors': ['TicketHistory query must contain exactly one filter: ticketID eq.']}
                return 200, {'items': self.hist(f[0]['value']), 'pageDetails': {'nextPageUrl': None}}
            rijen, velden = (self.ci, self.CI) if pad.startswith('Conf') else (self.alerts, {'id', 'companyID', 'alertTypeID', 'alertText'})
            if any(x['field'] not in velden or x['op'] != 'eq' for x in f) or set(b.get('IncludeFields') or []) - velden:
                return 500, {'errors': ['Unable to find field on the entity.']}
            return 200, {'items': [dict(r) for r in rijen if all(r.get(x['field']) == x['value'] for x in f)], 'pageDetails': {'nextPageUrl': None}}
        if pad == 'CompanyAlerts/entityInformation/fields' and m == 'GET':
            return 200, {'fields': [{'name': 'alertTypeID', 'isPickList': True, 'picklistValues': self.TYPES}]}
        x = re.fullmatch(r'ConfigurationItems/(\d+)', pad)
        if x and m == 'GET':
            return 200, {'item': next((dict(r) for r in self.ci if r['id'] == int(x[1])), None)}
        if pad == 'Tickets' and m == 'PATCH' and 'configurationItemID' in b:
            ci = next((r for r in self.ci if r['id'] == b['configurationItemID']), None)
            bedrijf = b.get('companyID', (ticket or {}).get('companyID'))
            if b['configurationItemID'] is not None and (not ci or ci['companyID'] != bedrijf):
                return 500, {'errors': ['The configurationItemID must belong to the ticket company.']}
            self.op_ticket[int(b['id'])] = b['configurationItemID']
            return 200, {'itemId': b['id']}
        x = re.fullmatch(r'(?:Companies/(\d+)/Alerts|CompanyAlerts)(?:/(\d+))?', pad)
        if not x or m not in ('POST', 'PATCH', 'DELETE'):
            return None
        if x[1] and not self.kind_pad:
            return 404, {}
        if m == 'DELETE':
            r = next((r for r in self.alerts if x[2] and r['id'] == int(x[2])), None)
            if not r or body is not None:
                return 404, {}
            self.alerts.remove(r)
            return 200, {'itemId': r['id']}
        if x[2] or not str(b.get('alertText') or '').strip() or len(b['alertText']) > 8000:
            return 500, {'errors': ['alertText is required.']}
        if m == 'PATCH':
            r = next((r for r in self.alerts if r['id'] == b.get('id')), None)
            if not r or set(b) - {'id', 'alertText'}:
                return 500, {'errors': ['alertTypeID and companyID cannot be changed.']}
            r['alertText'] = b['alertText']
            return 200, {'itemId': r['id']}
        if set(b) != {'companyID', 'alertTypeID', 'alertText'} or b['alertTypeID'] not in (1, 2, 3) or any(r['companyID'] == b['companyID'] and r['alertTypeID'] == b['alertTypeID'] for r in self.alerts):
            return 500, {'errors': ['There can be only one instance of any companyID/alertTypeID combination.']}
        self.alerts.append({'id': max([r['id'] for r in self.alerts] or [0]) + 1, **b})
        return 200, {'itemId': self.alerts[-1]['id']}


# ---------------------------------------------------------------- RocketCyber
RC_REGELS = [{'id': 41, 'ruleName': 'Aanmelding buiten Nederland', 'status': 'active', 'accountId': 11, 'accountName': 'Testklant A', 'stopDate': iso(days=-12), 'modifiedBy': 'soc@voorbeeld.nl', 'updatedAt': iso(days=2), 'description': 'Medewerker is op reis.'},
             {'id': 42, 'ruleName': 'Bekend beheerprogramma', 'status': 'active', 'accountId': 12, 'accountName': 'Testklant B', 'stopDate': None, 'modifiedBy': 'soc@voorbeeld.nl', 'updatedAt': iso(days=40), 'processName': 'beheer.exe'},
             {'id': 40, 'ruleName': 'Oude regel', 'status': 'expired', 'accountId': 11, 'accountName': 'Testklant A', 'stopDate': iso(days=30), 'modifiedBy': 'soc@voorbeeld.nl', 'updatedAt': iso(days=90)}]
RC_AGENTS = [{'id': f'ag-{i}', 'customerId': 11 + i % 2, 'accountPath': ['Justdata', f"Testklant {'AB'[i % 2]}"], 'hostname': f'TEST-PC-{i:02d}', 'ipv4Address': f'192.0.2.{i}', 'family': 'Windows', 'edition': 'Pro', 'agentVersion': '1.2.3',
              'connectivity': ('online', 'online', 'offline', 'isolated')[i % 4], 'lastConnected': iso(hours=i)} for i in range(1, 9)]


def rc(pad: str, params=None, regels=None, agents=None, per_pagina: int = 5):
    q = dict(params or {})
    try:
        n = int(q.get('page') or 1)
    except ValueError:
        return FOUT(400)
    if pad == '/suppression/rules':
        size = int(q.get('pageSize') or 1000)
        if set(q) - {'config', 'page', 'pageSize', 'sort', 'status', 'ruleId', 'ruleName', 'accountId', 'stopDate', 'modifiedBy', 'updatedAt'} or q.get('status') not in (None, 'active', 'expired') or not 0 < size <= 1000 or n < 1:
            return FOUT(400)
        r = [x for x in (RC_REGELS if regels is None else regels) if q.get('status') in (None, x['status'])]
    elif pad == '/agents':
        if set(q) - {'id', 'hostname', 'ip', 'created', 'os', 'version', 'connectivity', 'sort', 'page', 'accountId', 'config'} or n < 1:
            return FOUT(400)
        r, size = RC_AGENTS if agents is None else agents, per_pagina
    else:
        return None
    deel = r[(n - 1) * size:n * size]
    return 200, {'totalCount': len(r), 'currentPage': n, 'totalPages': -(-len(r) // size), 'dataCount': len(deel), 'data': deel}


# ---------------------------------------------------------------- Datto BCDR
BCDR_MELD = [{'type': 'Device Not Seen Alert', 'threshold': 60, 'unit': 'Minutes', 'dateTriggered': '2026-12-30T19:00:16+00:00', 'dateSent': '2026-12-30T19:01:00+00:00'},
             {'type': 'Something New Alert', 'threshold': 5, 'unit': 'Widgets', 'dateTriggered': '2026-12-31T08:00:00+00:00', 'dateSent': None}]
BCDR_VM = [{'restoreId': 9, 'assetId': 12345, 'cpuCount': 2, 'ramSize': 4096, 'socketCount': 1, 'timezone': 'Europe/Amsterdam', 'networkName': None, 'storageBus': 'virtio', 'modelType': 'e1000', 'macAddress': ''}]


def bcdr(pad: str, params=None, meld=None, vms=None):
    x = re.fullmatch(r'/bcdr/device/([^/]+)/(alert|vm-restores|asset)', pad)
    if not x:
        return None
    q = dict(params or {})
    if set(q) - ({'_page'} if x[2] == 'alert' else {'_page', '_perPage'}) or int(q.get('_page') or 1) < 1:
        return 400, {'code': '400', 'message': 'onbekende parameter'}
    if x[2] == 'asset':
        return 200, [{'name': 'SRV-TEST-01', 'assetId': 12345, 'isArchived': False}]
    r = (BCDR_MELD if meld is None else meld) if x[2] == 'alert' else (BCDR_VM if vms is None else vms)
    n, per = int(q.get('_page') or 1), int(q.get('_perPage') or 25)
    return 200, {'pagination': {'page': n, 'perPage': per, 'totalPages': max(1, -(-len(r) // per)), 'count': len(r)}, 'items': r[(n - 1) * per:n * per]}


# ---------------------------------------------------------------- Pax8
def concept_regel(bedrijf: str, naam: str, pid: str, product: str, aantal, kosten: float, soort: str = 'subscription') -> dict:
    return {'id': f'{bedrijf}-{pid}-{soort}', 'type': soort, 'companyId': bedrijf, 'companyName': naam, 'quantity': aantal, 'productId': pid or None, 'productName': product, 'price': kosten, 'cost': kosten, 'costTotal': kosten, 'currencyCode': 'EUR', 'chargeType': 'Per Unit'}


def pax8(m: str, pad: str, params=None, regels=()):
    if pad != '/invoices/draftItems':
        return None
    q = dict(params or {})
    if m != 'GET' or set(q) - {'page', 'size', 'monthOffset', 'companyId'} or str(q.get('monthOffset', 1)) not in ('0', '1') or not 1 <= int(q.get('size') or 10) <= 200:
        return FOUT(400)
    n, s, r = int(q.get('page') or 0), int(q.get('size') or 10), list(regels)
    return 200, {'content': r[n * s:(n + 1) * s], 'page': {'size': s, 'totalElements': len(r), 'totalPages': -(-len(r) // s), 'number': n}}


# ---------------------------------------------------------------- in de testmodus zetten
def of_fout(r, dienst: str):
    """(code, antwoord) zoals de clients het doorgeven: 4xx/5xx wordt een ApiFout met status."""
    from .clients import ApiFout
    if r[0] >= 400:
        raise ApiFout(f'{dienst}: {"; ".join(r[1].get("errors") or [str(r[0]) + " (testmodus)"])}', r[0])
    return r[1] if r[1] is not None else {}


def zet(apparaten: list, nep_at, picklists: dict | None = None) -> None:
    """Achteraan in de keten van nagebootste antwoorden; wat hier niet bij hoort, gaat door naar de vorige."""
    from . import h_backup, h_pax8, h_rmm, h_siem
    from .context import API
    rmm, at = Rmm(apparaten), Autotask()
    oud_rmm, oud_req, oud_query, oud_pl = h_rmm._req, nep_at.req, nep_at.query, nep_at.picklists
    rmm.beleid = lambda uid: oud_rmm('GET', f'/api/v2/device/{uid}/policies/patch-management', params={'max': 250, 'page': 0}).get('policies') or []

    def rmm_req(methode, pad, sl=None, **kw):
        r = None if pad.endswith('/policies/patch-management') else rmm.antwoord(methode, pad, kw.get('params'), kw.get('json'))
        if r is None:
            return oud_rmm(methode, pad, sl, **kw)
        time.sleep(0.05)
        return of_fout(r, 'Datto RMM')
    h_rmm._req = rmm_req

    def ticket(i):
        return (oud_req('GET', f'Tickets/{i}') or {}).get('item') or {}

    def at_req(methode, pad, body=None):
        if methode == 'PATCH' and pad.strip('/') == 'Tickets' and 'configurationItemID' in (body or {}):
            r = of_fout(at.antwoord(methode, pad, body, ticket(body['id'])), 'Autotask')
            rest = {k: v for k, v in body.items() if k != 'configurationItemID'}
            return oud_req(methode, pad, rest) if len(rest) > 1 else r
        r = at.antwoord(methode, pad, body)
        if r is not None:
            return of_fout(r, 'Autotask')
        uit = oud_req(methode, pad, body)
        x = re.fullmatch(r'Tickets/(\d+)', pad.strip('/'))
        if methode == 'GET' and x and (uit or {}).get('item'):
            uit = {**uit, 'item': {**uit['item'], 'configurationItemID': at.op_ticket.get(int(x[1]))}}
        return uit
    nep_at.req = at_req
    def op_nummer(filters):   # Tickets op ticketnummer: in de testmodus is het volgnummer het ticket-id
        x = re.fullmatch(r'T\d{8}\.0*(\d+)', str(filters[0].get('value'))) if filters and filters[0].get('field') == 'ticketNumber' and filters[0].get('op') == 'eq' else None
        return [{'id': int(x[1]), 'ticketNumber': filters[0]['value']}] if x else None
    nep_at.query = lambda ent, filters, velden=None, max_=500, limiet=2000: (
        op_nummer(filters) if ent == 'Tickets' and op_nummer(filters) else
        of_fout(at.antwoord('POST', f'{ent}/query', {'filter': filters, 'MaxRecords': min(max_, 500), **({'IncludeFields': velden} if velden else {})}), 'Autotask')['items'] if ent in ('ConfigurationItems', 'CompanyAlerts')
        else oud_query(ent, filters, velden, max_, limiet))
    nep_at.picklists = lambda ent: {'alertTypeID': at.TYPES} if ent == 'CompanyAlerts' else oud_pl(ent)
    detail = API['sd.ticket.detail']

    def met_ci(c, b):
        d = detail(c, b)
        d['ticket'] = {**d['ticket'], 'ciId': at.op_ticket.get(int(d['ticket']['id']))}
        return d
    API['sd.ticket.detail'] = met_ci
    oud_rc = h_siem._rc
    h_siem._rc = lambda sl, pad, params=None, timeout=60: oud_rc(sl, pad, params, timeout) if rc(pad, params) is None else of_fout(rc(pad, params), 'RocketCyber')
    oud_bk = h_backup._datto_get

    def datto_get(pad, params=None, sleutels=None):
        r = bcdr(pad, params)
        return oud_bk(pad, params, sleutels) if r is None else of_fout(r, 'Datto')
    h_backup._datto_get = datto_get
    oud_bo = API['bk.overzicht']

    def met_serie(c, b):   # de nagebootste BCDR-rijen hebben nog geen serienummer
        r = oud_bo(c, b)
        for x in [i for k in r.get('customers') or [] for i in k.get('items') or []] + list(r.get('items') or []):
            if x.get('source') == 'Datto BCDR':
                x.setdefault('serial', 'TESTSERIE01')
        return r
    API['bk.overzicht'] = met_serie
    oud_px = h_pax8._req

    def px_req(methode, pad, params=None, body=None, sl=None):
        if pad != '/invoices/draftItems':
            return oud_px(methode, pad, params, body, sl)
        regels = []
        from .h_licentievergelijk import _STAND
        d = _STAND['data'] or {}
        if d.get('p8Subs'):   # zelfde klanten als in de licentievergelijking van de testmodus
            namen = {x['id']: x['name'] for x in d.get('p8Companies') or []}
            regels = [concept_regel(s['companyId'], namen.get(s['companyId'], ''), s['productId'], s.get('productName') or s.get('name') or 'Product', int(s.get('quantity') or 1) + (i == 0), 10.0 * int(s.get('quantity') or 1)) for i, s in enumerate(d['p8Subs'])]
            return of_fout(pax8(methode, pad, params, regels), 'Pax8')
        bedrijven = {x['id']: x.get('name') or '' for x in (oud_px('GET', '/companies', {'page': 0, 'size': 200}) or {}).get('content') or []}
        for i, s in enumerate((oud_px('GET', '/subscriptions', {'page': 0, 'size': 200}) or {}).get('content') or []):
            regels.append(concept_regel(s['companyId'], bedrijven.get(s['companyId'], ''), s['productId'], s.get('productName') or 'Product', int(s.get('quantity') or 1) + (i == 0), 10.0 * int(s.get('quantity') or 1)))
        return of_fout(pax8(methode, pad, params, regels), 'Pax8')
    h_pax8._req = px_req
