"""Testmodus voor de livetest (Instellingen > Werkt alles?): nep-Microsoft, nep-Autotask, nep-IT Glue en nep-agenda met een geheugen, achter de
ECHTE bewaking van h_livetest. Streng zoals het echte werk: onbekend pad of onbekende opdracht = fout, verwijderd = 404.
`zet()` staat achteraan in mock.py. Met NEP['voorbeeldfouten'] gaan een paar stappen bewust mis, zodat het scherm iets te laten zien heeft."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta

from . import h_livetest as LT
from .clients import ApiFout

BEHEERDER = 'beheerder@voorbeeld.nl'
DOMEIN = 'voorbeeld.onmicrosoft.com'
SITE = 'https://voorbeeld.sharepoint.com'
TICKET = 990001
_LK = threading.RLock()


def _niet(wat: str = 'Resource') -> ApiFout:
    return ApiFout(f'{wat} does not exist or one of its queried reference-property objects are not present.', 404)


class NepGraph:
    """Gebruikers, groepen, prullenbak, beheersjablonen en een map in het geheugen."""

    def __init__(self):
        self.users = {'u-beheer': {'id': 'u-beheer', 'displayName': 'Beheerder Test', 'userPrincipalName': BEHEERDER, 'mail': BEHEERDER, 'accountEnabled': True}}
        self.groepen, self.leden, self.weg, self.gp, self.mappen = {}, {}, {}, {}, {}
        self.log: list[tuple] = []
        self._token, self.s = (lambda: ''), None

    def req(self, m, path, body=None, headers=None):
        with _LK:
            r = self._req(m.upper(), LT._pad(path), body, str(path))
            self.log.append((m.upper(), LT._pad(path)))
            return json.loads(json.dumps(r))

    def get(self, pad):
        return self.req('GET', pad)

    def _user(self, k):
        u = next((u for u in self.users.values() if k.lower() in (u['id'].lower(), u['userPrincipalName'].lower())), None)
        if not u:
            raise _niet()
        return u

    def _req(self, m, p, b, heel):
        if p == '/$batch':
            uit = []
            for x in b['requests']:
                try:
                    uit.append({'id': x['id'], 'status': 200, 'body': self._req('GET', LT._pad(x['url'] if x['url'].startswith('/') else '/' + x['url']), None, x['url'])})
                except ApiFout as e:
                    uit.append({'id': x['id'], 'status': e.status or 400, 'body': {'error': {'message': str(e)}}})
            return {'responses': uit}
        if p == '/users':
            if m == 'POST':
                i = str(uuid.uuid4())
                self.users[i] = {**{k: v for k, v in b.items() if k != 'passwordProfile'}, 'id': i, 'assignedLicenses': []}
                return self.users[i]
            f = re.search(r"userPrincipalName eq '([^']*)'", heel)
            return {'value': [u for u in self.users.values() if not f or u['userPrincipalName'].lower() == f[1].lower()]}
        if g := re.match(r'^/users/([^/]+)$', p):
            u = self._user(g[1])
            if m == 'PATCH':
                u.update(b)
            elif m == 'DELETE':
                self.weg[u['id']] = self.users.pop(u['id'])
            return u if m == 'GET' else {}
        if re.match(r'^/users/[^/]+/revokeSignInSessions$', p):
            return {'value': True}
        if g := re.match(r'^/directory/deletedItems/([^/]+)(/restore)?$', p):
            if g[1] not in self.weg:
                raise _niet()
            if g[2]:
                u = self.users[g[1]] = self.weg.pop(g[1])
                return u
            return {} if m == 'DELETE' and self.weg.pop(g[1]) else self.weg[g[1]]
        if p == '/groups' and m == 'POST':
            i = str(uuid.uuid4())
            self.groepen[i], self.leden[i] = {**b, 'id': i}, []
            return self.groepen[i]
        if g := re.match(r'^/groups/([^/]+)(/.*)?$', p):
            if g[1] not in self.groepen:
                raise _niet()
            rest = g[2] or ''
            if rest == '/members':
                return {'value': [{'@odata.type': '#microsoft.graph.user', **self.users[i]} for i in self.leden[g[1]] if i in self.users]}
            if rest == '/members/$ref':
                self.leden[g[1]].append(b['@odata.id'].rsplit('/', 1)[-1])
                return {}
            if rest.startswith('/members/'):
                self.leden[g[1]].remove(rest.split('/')[2])
                return {}
            if rest == '' and m == 'PATCH':
                self.groepen[g[1]].update(b)
            elif rest == '' and m == 'DELETE':
                self.groepen.pop(g[1])
            elif rest:
                raise ApiFout(f'Resource not found for the segment {rest}', 400)
            return self.groepen.get(g[1], {})
        if g := re.match(r'^/deviceManagement/groupPolicyConfigurations(?:/([^/]+))?(/definitionValues)?$', p):
            if not g[1]:
                i = str(uuid.uuid4())
                self.gp[i] = {**b, 'id': i}
                return self.gp[i]
            if g[1] not in self.gp:
                raise _niet()
            if g[2]:
                return {'value': []}
            if m == 'PATCH':
                self.gp[g[1]].update(b)
            return self.gp.pop(g[1]) and {} if m == 'DELETE' else self.gp[g[1]]
        if p == '/sites/root':
            return {'id': 'site-1', 'webUrl': SITE}
        if p == '/sites/site-1/drive':
            return {'id': 'drive-1', 'webUrl': f'{SITE}/Gedeelde%20documenten'}
        if p == '/drives/drive-1/root/children' and m == 'POST':
            i = f'map-{len(self.mappen) + 1}-{uuid.uuid4().hex[:6]}'
            self.mappen[i] = {'id': i, 'name': b['name'], 'folder': {'childCount': 0}, 'sp': 100 + len(self.mappen), 'uniek': False, 'wie': []}
            return self.mappen[i]
        if g := re.match(r'^/drives/drive-1/items/([^/]+)$', p):
            if g[1] not in self.mappen:
                raise _niet()
            return self.mappen.pop(g[1]) and {} if m == 'DELETE' else self.mappen[g[1]]
        if p == '/subscribedSkus':
            return {'value': []}
        if p == '/organization':
            return {'value': [{'id': LT.PARTNER_TENANT, 'displayName': 'Justdata BV'}]}
        raise ApiFout(f'Testmodus: nep-Graph kent {m} {p} niet.', 400)


class NepExo:
    """Distributielijsten en gedeelde postvakken in het geheugen; fout bij een onbekende opdracht, zoals Exchange."""

    def __init__(self, graph: NepGraph):
        self.g, self.lijsten, self.postvakken, self.log = graph, {}, {}, []
        self.tenant_id, self.url, self._token, self.s, self.anker_domein = str(LT.PARTNER_TENANT), '', (lambda: ''), None, DOMEIN

    def een(self, cmdlet, **p):
        r = self.run(cmdlet, **p)
        return r[0] if r else None

    def _vind(self, d, k):
        k = str(k).split(':')[0].lower()
        if k not in d:
            raise ApiFout(f"The operation couldn't be performed because object '{k}' couldn't be found.", 404)
        return d[k]

    def run(self, cmdlet, **p):
        with _LK:
            self.log.append((cmdlet, dict(p)))
            return json.loads(json.dumps(self._run(cmdlet, p), default=str))

    def _run(self, c, p):
        i = p.get('Identity')
        if c == 'New-DistributionGroup':
            self.lijsten[p['PrimarySmtpAddress'].lower()] = {'DisplayName': p['DisplayName'], 'PrimarySmtpAddress': p['PrimarySmtpAddress'], 'leden': []}
            return [{'DisplayName': p['DisplayName']}]
        if c == 'New-Mailbox':
            oid = str(uuid.uuid4())
            self.g.users[oid] = {'id': oid, 'displayName': p['DisplayName'], 'userPrincipalName': p['PrimarySmtpAddress'], 'accountEnabled': False}
            self.postvakken[p['PrimarySmtpAddress'].lower()] = {'DisplayName': p['DisplayName'], 'PrimarySmtpAddress': p['PrimarySmtpAddress'], 'ExternalDirectoryObjectId': oid,
                                                                'vol': set(), 'als': set(), 'agenda': {}, 'ar': 'Disabled'}
            return [{'DisplayName': p['DisplayName'], 'ExternalDirectoryObjectId': oid}]
        if 'DistributionGroup' in c:
            l = self._vind(self.lijsten, i)
            if c == 'Get-DistributionGroup':
                return [l]
            if c == 'Set-DistributionGroup':
                l['DisplayName'] = p['DisplayName']
            elif c == 'Add-DistributionGroupMember':
                l['leden'].append(p['Member'])
            elif c == 'Remove-DistributionGroupMember':
                l['leden'].remove(p['Member'])
            elif c == 'Get-DistributionGroupMember':
                return [{'PrimarySmtpAddress': m, 'DisplayName': 'Lid', 'RecipientType': 'UserMailbox'} for m in l['leden']]
            elif c == 'Remove-DistributionGroup':
                self.lijsten.pop(i.lower())
            return []
        if c == 'Get-AcceptedDomain':
            return [{'DomainName': DOMEIN}]
        if c == 'Get-Recipient':
            return [{'PrimarySmtpAddress': i, 'DisplayName': 'Lid'}]
        v = self._vind(self.postvakken, i)
        if c == 'Get-Mailbox':
            return [{k: w for k, w in v.items() if k not in ('vol', 'als', 'agenda')}]
        if c == 'Set-Mailbox':
            v['DisplayName'] = self.g.users[v['ExternalDirectoryObjectId']]['displayName'] = p['DisplayName']
        elif c == 'Remove-Mailbox':
            self.postvakken.pop(i.lower())
            o = v['ExternalDirectoryObjectId']
            self.g.weg[o] = self.g.users.pop(o)
        elif c in ('Add-MailboxPermission', 'Remove-MailboxPermission'):
            (v['vol'].add if c[0] == 'A' else v['vol'].discard)(p['User'])
        elif c in ('Add-RecipientPermission', 'Remove-RecipientPermission'):
            (v['als'].add if c[0] == 'A' else v['als'].discard)(p['Trustee'])
        elif c == 'Get-MailboxPermission':
            return [{'User': 'NT AUTHORITY\\SELF', 'AccessRights': ['FullAccess', 'ReadPermission']}] + [{'User': u, 'AccessRights': ['FullAccess']} for u in v['vol']]
        elif c == 'Get-RecipientPermission':
            return [{'Trustee': u, 'AccessRights': ['SendAs']} for u in v['als']]
        elif c == 'Get-MailboxFolderStatistics':
            return [{'FolderType': 'Calendar', 'FolderPath': '/Agenda'}]
        elif c == 'Get-MailboxFolderPermission':
            l = [{'User': {'DisplayName': 'Default', 'UserType': 'Default'}, 'AccessRights': ['AvailabilityOnly']},
                 {'User': {'DisplayName': 'Anonymous', 'UserType': 'Anonymous'}, 'AccessRights': ['None']}]
            eigen = [{'User': u, 'AccessRights': [r]} for u, r in v['agenda'].items()]
            if p.get('User'):
                if p['User'] not in v['agenda']:
                    raise ApiFout('There is no existing permission entry found for user.', 404)
                return eigen
            return l + eigen
        elif c in ('Add-MailboxFolderPermission', 'Set-MailboxFolderPermission'):
            v['agenda'][p['User']] = p['AccessRights'][0]
        elif c == 'Remove-MailboxFolderPermission':
            v['agenda'].pop(p['User'])
        elif c == 'Set-MailboxAutoReplyConfiguration':
            if LT.NEP.get('voorbeeldfouten'):
                raise ApiFout("The mailbox is currently being moved. Please try again later. (ErrorMailboxMoveInProgress)", 503)
            v['ar'] = p['AutoReplyState']
        elif c == 'Get-MailboxAutoReplyConfiguration':
            return [{'AutoReplyState': v['ar'], 'InternalMessage': '', 'ExternalMessage': '', 'ExternalAudience': 'None'}]
        else:
            raise ApiFout(f"The term '{c}' is not recognized.", 400)
        return []


GRAPH = NepGraph()
EXO = NepExo(GRAPH)


def _schrijven(run, bewaker):
    """De echte TestTenant (met bewaking), op de nep-clients."""
    t = LT.TestTenant(LT.StilleAuth(run.staat.auth), str(LT.PARTNER_TENANT), bewaker, 'Justdata BV')
    t.graph, t.exo = GRAPH, EXO
    t.domeinen = [{'id': 'voorbeeld.nl', 'def': True, 'initial': False}, {'id': DOMEIN, 'def': False, 'initial': True}]
    t.standaard_domein = 'voorbeeld.nl'
    t.rechten_starten()
    t.exo_klaar.set()
    return t


class _LeesGraph:
    """De nep-Graph van de testklant beantwoordt get/all/batch elk apart (niet via req): hier alleen de leeskant daarvan."""

    def __init__(self, nep):
        self._nep = nep

    def __getattr__(self, k):
        if k in ('patch', 'delete', 'put', 'req'):
            raise LT.Geweigerd('Tegengehouden: alleen kijken.')
        return getattr(self._nep, k)

    def post(self, pad, body=None):
        if not LT.LEES_POST.match(LT._pad(pad)):
            raise LT.Geweigerd('Tegengehouden: alleen kijken.')
        return self._nep.post(pad, body)


def _lezen(run, bewaker):
    from .mock_exchange import NepKlant
    t = NepKlant('t-1111', 'Testomgeving')
    t.graph, t._bewaker = _LeesGraph(t.graph), bewaker
    t.exo = LT.VeiligeExchange(t.exo, bewaker)
    return t


# ---------------------------------------------------------------- voorbeelden van 'niet gelukt' en 'let op' bij kijken
def _roep(run, actie, fn, c, b):
    time.sleep(0.15)
    if LT.NEP.get('voorbeeldfouten'):
        if actie == 'ca.list':
            raise ApiFout('Insufficient privileges to complete the operation.', 403)
        if actie == 'edr.beleid.lijst':
            return {'policies': [{'guid': 'x', 'titel': 'Standaard'}]}
        if actie == 'siem.meldingen':
            raise ApiFout('Kaseya SIEM antwoordt niet (HTTP 503: upstream connect error).', 503)
        if actie == 'un.overzicht':
            raise TypeError("'NoneType' object is not iterable")
    return fn(c, b)


# ---------------------------------------------------------------- SharePoint-mappen
_LIJST = '11111111-2222-3333-4444-555555555555'


def _sp(c, site, methode, pad, json=None, params=None, **k):
    def v(rollen):
        return {'value': rollen}
    if pad == '/_api/web/lists':
        return v([{'Id': _LIJST, 'Title': 'Documenten', 'ItemCount': 3, 'HasUniqueRoleAssignments': False, 'RootFolder': {'ServerRelativeUrl': '/Gedeelde documenten'}}])
    if 'GetFolderByServerRelativePath' in pad:
        return v([{'Name': m['name'], 'ServerRelativeUrl': '/Gedeelde documenten/' + m['name'], 'ItemCount': 0,
                   'ListItemAllFields': {'Id': m['sp'], 'HasUniqueRoleAssignments': m['uniek']}} for m in GRAPH.mappen.values()])
    if 'roledefinitions' in pad.lower():
        return v([{'Id': 1000 + n, 'Name': naam, 'RoleTypeKind': n, 'Hidden': False} for n, naam in ((2, 'Lezen'), (3, 'Bijdragen'), (5, 'Volledig beheer'), (6, 'Bewerken'))])
    if 'ensureuser' in pad.lower():
        return {'Id': 7}
    g = re.search(r'items\((\d+)\)(.*)$', pad)
    m = next((m for m in GRAPH.mappen.values() if g and m['sp'] == int(g[1])), None)
    if not m:
        raise ApiFout('Item bestaat niet.', 404)
    rest = g[2].lower()
    if rest == '':
        return {'HasUniqueRoleAssignments': m['uniek']}
    if rest == '/roleassignments' and methode == 'GET':
        vast = [{'PrincipalId': 3, 'Member': {'Title': 'Leden', 'PrincipalType': 8, 'LoginName': 'Leden'}, 'RoleDefinitionBindings': [{'Name': 'Bewerken'}]}]
        return v(vast + [{'PrincipalId': 7, 'Member': {'Title': 'Beheerder Test', 'PrincipalType': 1, 'Email': BEHEERDER, 'LoginName': f'i:0#.f|membership|{BEHEERDER}'},
                          'RoleDefinitionBindings': [{'Name': 'Lezen'}]} for _ in m['wie']])
    if 'breakroleinheritance' in rest:
        m['uniek'] = True
    elif 'addroleassignment' in rest:
        m['wie'] = [7]
    elif 'deleteobject' in rest:
        m['wie'] = []
    elif 'resetroleinheritance' in rest:
        m['uniek'], m['wie'] = False, []
    else:
        raise ApiFout(f'Testmodus: nep-SharePoint kent {methode} {pad} niet.', 400)
    return {}


# ---------------------------------------------------------------- Autotask: alleen het interne testticket (de rest gaat door naar de gewone nep-Autotask)
class NepTicket:
    def __init__(self):
        self.t = {'id': TICKET, 'ticketNumber': 'T20261201.0001', 'title': '', 'companyID': 0, 'status': 5, 'description': '', 'queueID': None}
        self.rijen: dict[str, dict] = {k: {} for k in ('TimeEntries', 'TicketChecklistItems', 'TicketSecondaryResources', 'TicketNotes', 'ServiceCalls', 'ServiceCallTickets',
                                                       'ServiceCallTicketResources', 'BillingItemApprovalLevels')}
        self.n, self.log = 880000, []

    def _nieuw(self, ent, body):
        self.n += 1
        self.rijen[ent][self.n] = {**body, 'id': self.n}
        return {'itemId': self.n}

    def req(self, m, pad, b):
        """Antwoord, of None als het niet om het testticket gaat."""
        b = b or {}
        p = pad.strip('/')
        kind = {'Notes': 'TicketNotes', 'ChecklistItems': 'TicketChecklistItems', 'SecondaryResources': 'TicketSecondaryResources'}
        if p == f'Tickets/{TICKET}' and m == 'GET':
            return {'item': dict(self.t)}
        if p == 'Tickets' and m == 'PATCH' and b.get('id') == TICKET:
            self.t.update(b)
            return {'itemId': TICKET}
        g = re.match(rf'^Tickets/{TICKET}/(\w+)(?:/(\d+))?$', p)
        ent, nr = (kind.get(g[1]), g[2]) if g else (p.split('/')[0], p.split('/')[1] if re.match(r'^\w+/\d+$', p) else None)
        if g2 := re.match(r'^ServiceCalls/(\d+)/Tickets$', p):
            return self._nieuw('ServiceCallTickets', b) if int(g2[1]) in self.rijen['ServiceCalls'] else None
        if g2 := re.match(r'^ServiceCallTickets/(\d+)/Resources$', p):
            return self._nieuw('ServiceCallTicketResources', b) if int(g2[1]) in self.rijen['ServiceCallTickets'] else None
        if ent not in self.rijen:
            return None
        R = self.rijen[ent]
        if m == 'POST' and not nr:
            van_ons = g or b.get('ticketID') == TICKET or b.get('timeEntryID') in self.rijen['TimeEntries'] or str(b.get('description') or '').startswith(LT.PREFIX)
            return self._nieuw(ent, b) if van_ons else None
        i = int(nr or b.get('id') or 0)
        if i not in R:
            if i > 880000:
                raise ApiFout('Autotask: 404 niet gevonden', 404)
            return None
        if m == 'PATCH':
            R[i].update(b)
            return {'itemId': i}
        if m == 'DELETE':
            if ent == 'TicketNotes':   # zoals Autotask: notities zijn niet te verwijderen via de API
                raise ApiFout('Autotask: delete is not supported for this entity', 405)
            R.pop(i)
            return {}
        return {'item': dict(R[i])}

    def query(self, ent, filters):
        R = list(self.rijen.get(ent, {}).values())
        for f in filters:
            w = f.get('value')
            R = [x for x in R if (x.get(f['field']) in w if f['op'] == 'in' else str(x.get(f['field'])) == str(w))]
        return [dict(x) for x in R]


TICKETDATA = NepTicket()
# de app laat velden weg die niet in de veldenlijst staan (h_onkosten.controleer): een product op een ticket heeft deze ook nodig
EXTRA_VELDEN = {'TicketCharges': ['id', 'ticketID', 'productID', 'name', 'description', 'notes', 'unitCost', 'datePurchased', 'chargeType', 'costType', 'billingCodeID', 'status']}
_EVENTS: dict[str, dict] = {}
_DOCS: dict[str, dict] = {}


def zet() -> None:
    from . import h_autotask, h_itglue, h_servicecall, h_spmappen, h_zelftest, mock
    from .h_backup import GEDEELD
    LT.NEP.update(lezen=_lezen, schrijven=_schrijven, roep=_roep, bestand='livetest-testmodus.json', objecten='livetest-objecten-testmodus.json', pauze=0.05, voorbeeldfouten=True)

    sp_oud = h_spmappen._req
    h_spmappen._req = lambda c, site, methode, pad, json=None, params=None, **k: (
        _sp(c, site, methode, pad, json, params) if str(site).startswith(SITE) and '/sites/' not in str(site) else sp_oud(c, site, methode, pad, json=json, params=params, **k))

    at = h_autotask._at()
    TICKETDATA.t['title'] = h_zelftest.TITEL
    mock._RAW['zelftest'] = json.dumps({'ticketId': TICKET})
    req_oud, query_oud, pl_oud = at.req, at.query, at.picklists

    def req(methode, pad, body=None, **k):
        r = TICKETDATA.req(methode, pad, body)
        if r is not None:
            TICKETDATA.log.append((methode, pad))
            return r
        if methode == 'GET' and pad.endswith('/entityInformation'):
            return {'info': {k: True for k in ('canCreate', 'canUpdate', 'canDelete', 'canQuery')}}
        if methode == 'GET' and pad.endswith('/entityInformation/fields'):
            ent = pad.split('/')[0]
            return {'fields': [{'name': v, 'isReadOnly': False} for v in [*h_zelftest.VELDEN.get(ent, []), *EXTRA_VELDEN.get(ent, [])]]}
        return req_oud(methode, pad, body, **k)

    def query(ent, filters, velden=None, *a, **k):
        r = TICKETDATA.query(ent, filters or [])
        return r or query_oud(ent, filters, velden, *a, **k)

    def picklists(ent):
        pl = pl_oud(ent) or {}
        if ent == 'Tickets' and not pl.get('status'):
            return {**pl, 'status': [{'value': v, 'label': l, 'default': False, 'parent': None} for v, l in ((1, 'New'), (8, 'In Progress'), (9, 'Planned'), (5, 'Complete'), (12, 'Ready to Invoice'))]}
        return pl
    at.req, at.query, at.picklists = req, query, picklists

    ag_oud = h_servicecall._graph

    def agenda(methode, pad, body=None):
        if re.match(rf'^/users/{re.escape(BEHEERDER)}/events$', pad) and methode == 'POST':
            i = f'lt-{uuid.uuid4().hex[:10]}'
            _EVENTS[i] = {'id': i, **(body or {})}
            return {'id': i}
        g = re.match(r'^/users/[^/]+/events/(lt-\w+)', pad)
        if not g:
            return ag_oud(methode, pad, body)
        if g[1] not in _EVENTS:
            raise ApiFout('Outlook-agenda: 404', 404)
        if methode == 'PATCH':
            _EVENTS[g[1]].update(body)
        return _EVENTS.pop(g[1]) and {} if methode == 'DELETE' else dict(_EVENTS[g[1]])
    h_servicecall._graph = agenda

    ig_oud, alle_oud = h_itglue._req, h_itglue._alle

    def ig(methode, pad, params=None, body=None, sleutel=None):
        if re.match(r'^/organizations/3/relationships/documents$', pad) and methode == 'POST':
            i = str(770000 + len(_DOCS) + int(time.time()) % 1000)
            _DOCS[i] = {'id': i, 'attributes': {'name': body['data']['attributes']['name'], 'content': '', 'resource-url': ''}}
            return {'data': _DOCS[i]}
        g = re.match(r'^(?:/organizations/3/relationships)?/documents/(77\d+)(?:/relationships/sections(?:/(\d+))?|/publish)?$', pad)
        if not g:
            return ig_oud(methode, pad, params, body, sleutel)
        d = _DOCS.get(g[1])
        if not d:
            raise ApiFout('IT Glue: 404 niet gevonden', 404)
        a = (((body or {}).get('data') or {}).get('attributes') or {}) if isinstance((body or {}).get('data'), dict) else {}
        if 'sections' in pad:
            if methode == 'GET':
                return {'data': [{'id': '1', 'attributes': {'content': d['attributes']['content'], 'resource-type': 'Document::Text'}}] if d['attributes']['content'] else []}
            d['attributes']['content'] = a.get('content') or '' if methode != 'DELETE' else ''
            return {'data': {'id': '1'}}
        if methode == 'DELETE':
            _DOCS.pop(g[1])
            return {}
        if methode == 'PATCH':
            d['attributes'].update(a)
        return {'data': d}
    h_itglue._req = ig
    mock._IGM['folders'].setdefault('3', [{'id': '531', 'attributes': {'name': 'Procedures', 'parent-id': None, 'documents-count': 4}}])
    h_itglue._alle = lambda pad, params=None, max_=20000: (
        (ig('GET', pad).get('data') or []) if re.match(r'^/documents/77\d+', pad) else alle_oud(pad, params, max_))

    nu = datetime.now()
    GEDEELD.schrijf_raw('app-fouten', json.dumps([
        {'id': 'vb1', 'actie': 'rmm.software', 'melding': 'Datto RMM is te druk (503).', 'technisch': 'ApiFout 503 in h_rmm.py:212', 'status': 503, 'n': 7, 'wie': ['Servicedesk C', 'Stagiair E'],
         'eerst': (nu - timedelta(days=1)).isoformat(timespec='seconds'), 'laatst': (nu - timedelta(minutes=12)).isoformat(timespec='seconds'), 'versie': '2.169.5'},
        {'id': 'vb2', 'actie': 'group.members', 'melding': "'displayName'", 'technisch': 'KeyError in h_groepen.py:281', 'status': 0, 'n': 1, 'wie': ['Tweede Lijn A'],
         'eerst': (nu - timedelta(hours=3)).isoformat(timespec='seconds'), 'laatst': (nu - timedelta(hours=3)).isoformat(timespec='seconds'), 'versie': '2.169.4'}]))
