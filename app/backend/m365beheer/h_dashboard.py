"""Mijn dag (startpagina, persoonlijk dashboard): alles wat de ingelogde medewerker moet opvolgen, op één plek.

`dash.mijn` verzamelt tegelijk (elk onderdeel los: faalt er één, dan de rest gewoon):
- tickets op jouw naam (te laat / wacht / nieuw), to-do's voor jou (verlopen = start voorbij), jouw service calls (vandaag en de
  komende 7 dagen), jouw open projecttaken (te laat = einddatum voorbij), licentieaanvragen (directie: op te pakken en door jou
  opgepakt; iedereen: eigen aanvragen), bestellingen (bestellers/sales: te bestellen; door jou besteld en nog niet binnen gemeld;
  jouw aanvragen die onderweg zijn) en tickets die al 5+ werkdagen wachten.
45 seconden onthouden per medewerker.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}


def _t(s):
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _tickets(at, ik):
    from .h_servicedesk import _tickets as T
    lijst = T(at, [{'op': 'eq', 'field': 'assignedResourceID', 'value': ik['id']}])
    return [{k: t.get(k) for k in ('id', 'number', 'title', 'company', 'companyId', 'status', 'priority', 'overdue', 'waiting', 'due', 'created', 'age',
                                    'isNew', 'longRunning', 'license', 'kind', 'type', 'url')} for t in lijst]


def _todos(c, at, ik):
    from .h_todo import VELDEN, _verrijk
    voor = at.query('CompanyToDos', [{'op': 'eq', 'field': 'assignedToResourceID', 'value': ik['id']}, {'op': 'notExist', 'field': 'completedDate'}], VELDEN, 200)
    nu = datetime.now(timezone.utc)
    uit = []
    for x in _verrijk(at, voor):
        st = _t(x.get('start'))
        uit.append({**x, 'late': bool(st and st < nu - timedelta(hours=1)), 'when': st.astimezone().strftime('%d-%m %H:%M') if st else ''})
    return sorted(uit, key=lambda x: x.get('start') or '')


def _servicecalls(at, ik):
    nu = datetime.now(timezone.utc)
    begin = nu.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    calls = at.query('ServiceCalls', [{'op': 'gte', 'field': 'startDateTime', 'value': _z(begin)}, {'op': 'lte', 'field': 'startDateTime', 'value': _z(nu + timedelta(days=7))}],
                     ['id', 'startDateTime', 'endDateTime', 'description', 'isComplete', 'companyID'], 300)
    calls = [x for x in calls if not x.get('isComplete')]
    if not calls:
        return []
    sct = at.query('ServiceCallTickets', [{'op': 'in', 'field': 'serviceCallID', 'value': [x['id'] for x in calls][:200]}], ['id', 'serviceCallID', 'ticketID'], 500)
    if not sct:
        return []
    res = at.query('ServiceCallTicketResources', [{'op': 'in', 'field': 'serviceCallTicketID', 'value': [x['id'] for x in sct][:200]}], ['serviceCallTicketID', 'resourceID'], 500)
    mijn = {r['serviceCallTicketID'] for r in res if r.get('resourceID') == ik['id']}
    per = {x['id']: x for x in calls}
    from .h_management import _in
    tids = {s.get('ticketID') for s in sct if s['id'] in mijn}
    tk = {x['id']: x for x in _in(at, 'Tickets', tids - {None}, ['id', 'ticketNumber', 'title', 'companyID'])}
    bd = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {x.get('companyID') for x in tk.values()} - {None}, ['id', 'companyName'])}
    uit = []
    for s in sct:
        if s['id'] not in mijn:
            continue
        cl = per.get(s['serviceCallID']) or {}
        st, en = _t(cl.get('startDateTime')), _t(cl.get('endDateTime'))
        t = tk.get(s.get('ticketID')) or {}
        uit.append({'id': cl.get('id'), 'start': st.isoformat() if st else '', 'day': st.astimezone().strftime('%a %d-%m') if st else '',
                    'from': st.astimezone().strftime('%H:%M') if st else '', 'to': en.astimezone().strftime('%H:%M') if en else '',
                    'today': bool(st and st.astimezone().date() == datetime.now().date()), 'past': bool(en and en < nu),
                    'text': (cl.get('description') or '').split('\n')[0][:160], 'ticketId': s.get('ticketID'), 'number': t.get('ticketNumber') or '',
                    'title': t.get('title') or '', 'company': bd.get(t.get('companyID'), '')})
    return sorted(uit, key=lambda x: x['start'])


def _taken(at, ik):
    from .h_projecten import KLAAR
    from .h_management import _in
    r = at.query('Tasks', [{'op': 'eq', 'field': 'assignedResourceID', 'value': ik['id']}, {'op': 'noteq', 'field': 'status', 'value': KLAAR}],
                 ['id', 'title', 'projectID', 'status', 'endDateTime', 'startDateTime', 'estimatedHours', 'remainingHours'], 300)
    pr = {x['id']: x for x in _in(at, 'Projects', {x.get('projectID') for x in r} - {None}, ['id', 'projectName', 'projectNumber', 'companyID', 'status'])}
    bd = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {p.get('companyID') for p in pr.values()} - {None}, ['id', 'companyName'])}
    st = {str(p['value']): p['label'] for p in at.picklists('Tasks').get('status', [])}
    nu = datetime.now(timezone.utc)
    uit = []
    for x in r:
        p = pr.get(x.get('projectID')) or {}
        eind = _t(x.get('endDateTime'))
        uit.append({'id': x['id'], 'title': x.get('title') or '', 'projectId': x.get('projectID'), 'project': p.get('projectName') or '', 'number': p.get('projectNumber') or '',
                    'company': bd.get(p.get('companyID'), ''), 'status': st.get(str(x.get('status')), ''), 'end': eind.astimezone().strftime('%d-%m-%Y') if eind else '',
                    'late': bool(eind and eind < nu), 'soon': bool(eind and nu <= eind <= nu + timedelta(days=3)), 'sort': x.get('endDateTime') or '9999'})
    return sorted(uit, key=lambda x: (not x['late'], x['sort']))


def _licenties(c, ik):
    from .h_licenties import alle
    from .h_mail import afzender
    from .rechten import is_directie
    mail, dir_ = afzender(c.staat), is_directie(c.staat)
    vorm = lambda x: {k: x.get(k) for k in ('id', 'product', 'qty', 'company', 'by', 'at', 'status', 'pickedBy', 'pickedAt', 'ticketId', 'ticketNumber', 'newUser')}  # noqa: E731
    lijst = alle()
    return {'toPick': [vorm(x) for x in lijst if dir_ and x.get('status') == 'open'],
            'mine': [vorm(x) for x in lijst if x.get('status') == 'opgepakt' and x.get('pickedMail') == mail],
            'requested': [vorm(x) for x in lijst if x.get('byMail') == mail and x.get('status') in ('open', 'opgepakt')],
            'createUser': [vorm(x) for x in lijst if x.get('byMail') == mail and x.get('status') == 'afgerond' and x.get('newUser') and not x.get('userCreated') and (x.get('qty') or 0) > 0]}


def _bestellingen(c, ik):
    from .h_voorraad import _stand, _vorm_order
    from .rechten import is_besteller, is_sales
    st = _stand()
    orders = [_vorm_order(o) for o in st['orders']]
    mag = is_besteller(c.staat) or is_sales(c.staat)
    return {'toOrder': [o for o in orders if mag and o['status'] == 'open'],
            'orderedByMe': [o for o in orders if o['status'] == 'besteld' and o.get('orderedBy') == ik['name']],
            'mine': [o for o in orders if o.get('by') == ik['name'] and o['status'] in ('open', 'besteld')]}


@api('dash.mijn')
def dash_mijn(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    if A._sleutel() is None:
        return {'configured': False}
    at = A._at()
    ik = A._ik(at)
    sleutel = ik['id']
    item = _CACHE.get(sleutel)
    if item and not b.get('fresh') and time.time() - item[0] < 45:
        return item[1]
    delen = {'tickets': lambda: _tickets(at, ik), 'todos': lambda: _todos(c, at, ik), 'calls': lambda: _servicecalls(at, ik), 'tasks': lambda: _taken(at, ik),
             'licenses': lambda: _licenties(c, ik), 'orders': lambda: _bestellingen(c, ik), 'klant': lambda: __import__('m365beheer.h_klantdashboard', fromlist=['x']).op_mijn_dag(c)}
    uit: dict = {'me': ik['name'], 'at': datetime.now().strftime('%H:%M'), 'errors': {}}
    with ThreadPoolExecutor(max_workers=3) as ex:   # Autotask: max. 3 tegelijk per API-gebruiker
        fut = {k: ex.submit(f) for k, f in delen.items()}
        for k, f in fut.items():
            try:
                uit[k] = f.result()
            except Exception as e:  # noqa: BLE001 - één onderdeel mag de rest niet tegenhouden
                log.info('Mijn dag %s: %s', k, e)
                uit[k] = {} if k in ('licenses', 'orders') else []
                uit['errors'][k] = str(e)[:160]
    t = uit.get('tickets') or []
    uit['counts'] = {'tickets': len(t), 'late': sum(1 for x in t if x.get('overdue')), 'waiting': sum(1 for x in t if x.get('waiting')),
                     'todos': len(uit.get('todos') or []), 'todosLate': sum(1 for x in uit.get('todos') or [] if x.get('late')),
                     'callsToday': sum(1 for x in uit.get('calls') or [] if x.get('today')), 'tasks': len(uit.get('tasks') or []),
                     'tasksLate': sum(1 for x in uit.get('tasks') or [] if x.get('late'))}
    _CACHE[sleutel] = (time.time(), uit)
    return uit
