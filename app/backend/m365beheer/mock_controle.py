"""Testmodus voor het scherm Controle (v2.170): afgeronde tickets, afwijkingen, een steekproef en het logboek in het geheugen. De echte
handlers van h_controle, h_afwijkingen en h_logboek draaien hierop; alleen Autotask en SharePoint zijn nagebootst."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import h_afwijkingen as W, h_autotask as A, h_controle as C, h_logboek as L
from .context import API
from .h_backup import GEDEELD

MENSEN = [{'key': '30', 'id': 30, 'roleId': None, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl', 'shared': False},
          {'key': '31', 'id': 31, 'roleId': None, 'name': 'Tweede Lijn A', 'email': 'tweede@voorbeeld.nl', 'shared': False},
          {'key': '33:1', 'id': 33, 'roleId': 1, 'name': 'Servicedesk C', 'email': 'servicedesk@voorbeeld.nl', 'shared': True},
          {'key': '33:2', 'id': 33, 'roleId': 2, 'name': 'Servicedesk D', 'email': 'servicedesk@voorbeeld.nl', 'shared': True}]
LOG: list = []


def _dag(n: float, uur: int = 10) -> str:
    return (datetime.now() - timedelta(days=n)).replace(hour=uur, minute=15, second=0, microsecond=0).isoformat(timespec='minutes')


def _tickets(dagen: int) -> dict:
    t = lambda i, titel, klant, wie, dag, uren=0, **x: {  # noqa: E731
        'id': i, 'number': f'T20261220.{i:04d}', 'title': titel, 'companyId': 101, 'company': klant, 'eigenaar': wie, 'behandelaar': next(m['name'] for m in MENSEN if m['key'] == wie),
        'at': _dag(dag) + 'Z', 'uren': uren, 'geenTijd': False, 'oplossing': True, 'monitoring': False, **x}
    alle = [t(1401, 'Server start niet meer na stroomstoring', 'Bakkerij De Korenaar', '30', 2, 1.5), t(1402, 'Mailbox vol: archief aanzetten', 'Advocatenkantoor De Wit', '31', 3, 0.5),
            t(1403, 'Laptop nieuwe medewerker klaarzetten', 'Installatiebedrijf Bos', '33:1', 4), t(1405, 'Scanner mailt niet meer naar Outlook', 'Bakkerij De Korenaar', '33:2', 5, oplossing=False),
            t(1406, 'Teams-licentie toevoegen voor stagiair', 'Adviesbureau Meijer', '30', 6), t(1407, 'Wifi valt weg in vergaderruimte', 'Installatiebedrijf Bos', '33:1', 8, 0.75),
            t(1408, 'Reclamemail', 'Stichting Zorgpunt', '33:2', 9, geenTijd=True), t(1409, 'Back-up NAS controleren', 'Advocatenkantoor De Wit', '31', 12, 0.25),
            t(1410, 'Datto: schijf bijna vol op SRV-APP01', 'Bakkerij De Korenaar', '33:1', 1, monitoring=True), t(1411, 'Oude printer vervangen', 'Stichting Zorgpunt', '33:2', 40)]
    return {'items': [x for x in alle if x['at'][:10] >= _dag(dagen)[:10]]}


class _At:
    """De nep-Autotask, aangevuld met tickets op mijn naam en de uren die ik erop heb (voor de overdracht)."""
    def __init__(self, at):
        self._at = at

    def __getattr__(self, n):
        return getattr(self._at, n)

    def query(self, ent, filters, velden=None, max_=500, limiet=2000):
        ids = next((f['value'] for f in filters if f['op'] == 'in'), [])
        if ent == 'Tickets':
            return [{'id': i, 'ticketNumber': f'T20261129.{i:04d}', 'title': 'Ticket op jouw naam', 'assignedResourceID': 30, 'assignedResourceRoleID': 1} for i in ids if 401 <= i <= 410 or i == 103]
        if ent == 'TimeEntries':
            return [{'id': 1, 'ticketID': i, 'hoursWorked': 1.5} for i in ids if i == 401]
        return self._at.query(ent, filters, velden, max_, limiet)


def _zaai() -> None:
    a = lambda i, **x: {'id': i, 'bron': 'handmatig', 'sleutel': '', 'klant': '', 'ticketId': None, 'eigenaar': None, 'oorzaak': '', 'status': 'open', 'door': 'Administratie Test', 'at': _dag(1),   # noqa: E731
                        'verloop': [], **x}
    GEDEELD.schrijf_raw('afwijkingen', json.dumps({'items': [
        a('a1', klant='Bakkerij De Korenaar', tekst='Op de factuur staan 3 uur, op het ticket staat 1 uur', bron='facturatie', ticketId=101, at=_dag(9)),
        a('a2', klant='Installatiebedrijf Bos', tekst='Er zijn 2 laptops geleverd, besteld waren er 3', bron='bestelling', ticketId=102, eigenaar={'key': '30', 'name': 'Beheerder Test'}, oorzaak='Levering klopt niet'),
        a('a3', klant='Advocatenkantoor De Wit', tekst='Licentie stond dubbel op het contract', bron='licentie', eigenaar={'key': '31', 'name': 'Tweede Lijn A'}, oorzaak='Aantal klopt niet',
          status='opgelost', oplossing='Aantal op het contract met 1 verlaagd', opgelostDoor='Tweede Lijn A', opgelostAt=_dag(0), verloop=[{'at': _dag(0), 'wie': 'Tweede Lijn A', 'wat': 'Opgelost: aantal verlaagd'}])]}))
    GEDEELD.schrijf_raw('kwaliteitscontrole', json.dumps({'items': [
        {'ticketId': 1409, 'number': 'T20261220.1409', 'title': 'Back-up NAS controleren', 'company': 'Advocatenkantoor De Wit', 'behandelaar': 'Tweede Lijn A', 'eigenaar': '31', 'uren': 0.25,
         'afgerond': _dag(12)[:10], 'at': _dag(10), 'door': 'Beheerder Test', 'uitkomst': 'goed', 'wie': 'Beheerder Test', 'op': _dag(10), 'tekst': '', 'punten': {k: 'ja' for k, _, _ in C.PUNTEN}}]}))
    r = lambda dag, soort, actie, wie, tekst, reden='': LOG.append({'id': str(len(LOG) + 1), 'at': _dag(dag).replace('T', ' '), 'soort': soort, 'actie': actie, 'wie': wie, 'tekst': tekst, 'reden': reden})   # noqa: E731
    r(1, 'factuur', 'Factuur goedgekeurd of ingetrokken', 'Beheerder Test', 'Factuur Bakkerij De Korenaar (Totaal) goedgekeurd (€ 412,61 incl. btw).')
    r(3, 'tijd', 'Besluit ingetrokken', 'Beheerder Test', 'Tijdgoedkeuring ingetrokken: Servicedesk C week 51.', 'Donderdag stond op de verkeerde klant')
    r(6, 'contract', 'Aantal op contract', 'Beheerder Test', 'Installatiebedrijf Bos: Extra Veilig van 11 naar 12.')
    r(20, 'rechten', 'Goedkeurders gewijzigd', 'Beheerder Test', 'Tijdgoedkeuring: goedkeurder gewijzigd.')


def _feiten(c, b):
    i = int(b['ticketId'])
    t = next((x for x in _tickets(120)['items'] if x['id'] == i), {})
    return {'oplossing': 'Voeding vervangen en de server opnieuw gestart. Back-up daarna gecontroleerd.' if t.get('oplossing', True) else '', 'beschrijving': '', 'uren': t.get('uren', 0),
            'contract': i != 1407, 'open': ['To-do: klant terugbellen over de levering'] if i == 1402 else []}


def _triage(oud):
    def f(c, b):
        over = []
        if b.get('resourceId'):
            rid, _, rol = str(b['resourceId']).partition(':')
            over = C.overdracht_eis(A._at(), b.get('ids') or [], int(rid), rol, b.get('overdracht') if isinstance(b.get('overdracht'), dict) else None)
        uit = oud(c, b)
        if over:
            c.L(f"(testmodus) overdrachtsnotitie op {', '.join(t['ticketNumber'] for t in over)}.")
        return uit
    return f


def _detail(oud):
    """Het ticketvenster laat zien wat er via de nep-Autotask is gewijzigd en welke notities erbij kwamen."""
    def f(c, b):
        d, at = oud(c, b), A._at()
        t, w = d['ticket'], at.tickets.get(int(b['id'])) or {}
        for veld, lijst, k, naam in (('status', 'statuses', 'statusId', 'status'), ('priority', 'priorities', 'priorityId', 'priority'), ('queueID', 'queues', 'queueId', 'queue')):
            if veld in w:
                t[k] = w[veld]
                t[naam] = next((x['label'] for x in d.get(lijst) or [] if str(x['value']) == str(w[veld])), t.get(naam))
        if w.get('assignedResourceID'):
            t['assignedId'] = w['assignedResourceID']
            t['assigned'] = next((r['name'] for r in d.get('resources') or [] if r['id'] == w['assignedResourceID']), '')
        t.update({k: w[v] for k, v in (('title', 'title'), ('description', 'description'), ('resolution', 'resolution')) if v in w})
        bekend = {n.get('id') for n in d.get('notes') or []}
        d['notes'] = [{'id': n['id'], 'title': n.get('title') or '', 'text': n.get('description') or '', 'by': 'Beheerder Test', 'mine': True, 'at': _dag(0), 'internal': True}
                      for n in at.erbij if str(n.get('ticketID')) == str(b['id']) and n['id'] not in bekend] + (d.get('notes') or [])
        return d
    return f


def _onthoud(at) -> None:
    """De nep-Autotask onthoudt wat er aan een ticket wijzigt, zodat te zien is dat het echt is doorgevoerd."""
    req, query = at.req, at.query
    at.erbij = []   # notities die in deze sessie op een ticket zijn gezet
    at.tickets = {t['id']: {'status': 5, 'ticketNumber': t['number'], 'title': t['title']} for t in _tickets(120)['items']}

    def req2(methode, pad, body=None):
        r = req(methode, pad, body)
        soort, _, nr = pad.partition('/')
        if methode == 'PATCH' and pad == 'Tickets':
            w = at.tickets.setdefault(int(body['id']), {})
            w.update({k: v for k, v in body.items() if k != 'id'})
        elif methode == 'POST' and soort == 'Tickets' and nr.endswith('/Notes'):
            at.erbij.append({**body, 'id': (r or {}).get('itemId') or 7000 + len(at.erbij), 'ticketID': int(nr.split('/')[0])})
        elif methode == 'GET' and soort == 'Tickets' and nr.isdigit() and int(nr) in at.tickets:
            return {'item': {**((r or {}).get('item') or {}), **at.tickets[int(nr)]}}
        return r

    def query2(ent, filters, velden=None, max_=500, limiet=2000):
        r = query(ent, filters, velden, max_, limiet)
        if ent == 'ResourceServiceDeskRoles' and not r:
            return [{'id': 1, 'resourceID': f['value'], 'roleID': 1, 'isActive': True, 'isDefault': True} for f in filters if f['field'] == 'resourceID']
        return r
    at.req, at.query = req2, query2


def zet() -> None:
    oud_mw, oud_res, eis = A.medewerkers, A.echte_resources, C.overdracht_eis
    A.medewerkers = lambda at: oud_mw(at) or [dict(m) for m in MENSEN]
    A.echte_resources = lambda at: oud_res(at) or [{'id': 30, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl'}, {'id': 31, 'name': 'Tweede Lijn A', 'email': 'tweede@voorbeeld.nl'},
                                                   {'id': 33, 'name': 'Servicedesk', 'email': 'servicedesk@voorbeeld.nl'}]
    C._afgerond_ophalen = _tickets
    C.overdracht_eis = lambda at, *r: eis(_At(at), *r)
    _onthoud(A._at())
    oud_meld = API['meld.lijst']
    API['meld.lijst'] = lambda c, b: {**(m := oud_meld(c, b)), 'items': [*W.melding(A._ik(A._at())), *C.melding(c), {
        'id': 'maand-test', 'kind': 'controle', 'title': 'Vorige maand nog niet afgesloten', 'text': 'Facturatie > Maand afsluiten laat zien wat er nog open staat.', 'at': '', 'go': 'facturatie'},
        *m['items']]}
    API['kwc.feiten'] = _feiten
    API['sd.triage'] = _triage(API['sd.triage'])
    API['sd.ticket.detail'] = _detail(API['sd.ticket.detail'])
    L.WACHT = 'logboek-wachtrij-testmodus.json'   # nooit de echte wachtrij
    L._schrijf = lambda staat, r: LOG.append({'id': str(len(LOG) + 1), **r})
    L._lees = lambda staat, dagen: [dict(r) for r in LOG if r['at'][:10] >= _dag(dagen)[:10]]
    _zaai()
