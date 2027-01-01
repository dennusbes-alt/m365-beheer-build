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
from .clients import Draden as ThreadPoolExecutor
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
    from .h_servicedesk import _mijn
    lijst = _mijn(at, ik)
    return [{k: t.get(k) for k in ('id', 'number', 'title', 'company', 'companyId', 'status', 'priority', 'overdue', 'waiting', 'due', 'created', 'age',
                                    'isNew', 'longRunning', 'license', 'orders', 'offers','kind', 'type', 'url', 'dueAt', 'lastActivity', 'createdAt', 'hours', 'contact')} for t in lijst]


def _vandaag(c, at, ik):
    """Dagplanning (v2.116.8): wat ik vandaag al geboekt heb (tijdlijn) en mijn contracturen."""
    from . import h_timesheet as H
    nu = datetime.now().astimezone()
    van = nu.replace(hour=0, minute=0, second=0, microsecond=0)
    tot = van + timedelta(days=1)
    regels = [x for x in H.ophalen(at, ik, van.astimezone(timezone.utc), tot.astimezone(timezone.utc))
              if x.get('start') and van <= (_t(x['start']) or van - timedelta(days=1)) < tot]
    return {'entries': [{k: x.get(k) for k in ('id', 'start', 'end', 'hours', 'title', 'ref', 'company', 'kind')} for x in regels],
            'hours': round(sum(float(x.get('hours') or 0) for x in regels), 2), 'norm': H.norm(c.staat)}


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
    from .h_projecten import KLAAR, _klaar_projecten
    from .h_management import _in
    from .h_autotask import mijn_varianten
    per = {}
    for f in mijn_varianten(at, ik):   # v2.123.3: eigen resource met elke rol, gedeelde resource met mijn rol
        for x in at.query('Tasks', f + [{'op': 'noteq', 'field': 'status', 'value': KLAAR}],
                          ['id', 'title', 'projectID', 'status', 'endDateTime', 'startDateTime', 'estimatedHours', 'remainingHours'], 300):
            per.setdefault(x.get('id'), x)
    r = list(per.values())
    pr = {x['id']: x for x in _in(at, 'Projects', {x.get('projectID') for x in r} - {None}, ['id', 'projectName', 'projectNumber', 'companyID', 'status'])}
    # audit B9: open taken van afgesloten (of 'ten onrechte' weggehaalde) projecten tellen niet meer, zoals in Capaciteit
    dicht = {str(v) for v in _klaar_projecten(at)}
    r = [x for x in r if str((pr.get(x.get('projectID')) or {}).get('status')) not in dicht]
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


_JOBS: dict = {}          # per medewerker: lopende ophaalactie {parts, pending, started}
_SLOT = __import__('threading').Lock()
VERS_SEC = 45             # jonger: direct het bekende antwoord
OUD_SEC = 1800            # tot 30 min: direct het bekende antwoord tonen en op de achtergrond verversen


def _sales(c) -> dict:
    """Voor sales en directie: open kansen (te laat / binnenkort sluiten), pipeline en definitief zonder project."""
    from .context import API
    from .rechten import is_sales
    if not is_sales(c.staat):
        return {}
    r = API['sa.overzicht'](c, {})
    vandaag = datetime.now().strftime('%Y-%m-%d')
    over14 = (datetime.now() + timedelta(days=14)).strftime('%Y-%m-%d')
    open_ = [o for o in r.get('opportunities') or [] if not o.get('final')]
    kort = lambda o: {k: o.get(k) for k in ('id', 'title', 'company', 'companyId', 'owner', 'amount', 'monthly', 'probability', 'close', 'stageLabel')}  # noqa: E731
    return {'totals': r.get('totals') or {}, 'late': [kort(o) for o in open_ if o.get('close') and o['close'] < vandaag],
            'soon': [kort(o) for o in open_ if o.get('close') and vandaag <= o['close'] <= over14],
            'open': [kort(o) for o in sorted(open_, key=lambda o: -(o.get('amount') or 0))[:12]],
            'noProject': [kort(o) for o in r.get('opportunities') or [] if o.get('final') and not o.get('project')][:8]}


def _tellers(uit: dict) -> dict:
    t = uit.get('tickets') or []
    return {'tickets': len(t), 'late': sum(1 for x in t if x.get('overdue')), 'waiting': sum(1 for x in t if x.get('waiting')),
            'todos': len(uit.get('todos') or []), 'todosLate': sum(1 for x in uit.get('todos') or [] if x.get('late')),
            'callsToday': sum(1 for x in uit.get('calls') or [] if x.get('today')), 'tasks': len(uit.get('tasks') or []),
            'tasksLate': sum(1 for x in uit.get('tasks') or [] if x.get('late'))}


def _start(c, at, ik, sleutel, achter: bool = False):
    """Alle onderdelen tegelijk op de achtergrond; elk onderdeel komt in de stand zodra het klaar is (het scherm vult zich vanzelf)."""
    import threading
    delen = {'tickets': lambda: _tickets(at, ik), 'todos': lambda: _todos(c, at, ik), 'calls': lambda: _servicecalls(at, ik), 'tasks': lambda: _taken(at, ik),
             'licenses': lambda: _licenties(c, ik), 'today': lambda: _vandaag(c, at, ik), 'orders': lambda: _bestellingen(c, ik),
             'klant': lambda: __import__('m365beheer.h_klantdashboard', fromlist=['x']).op_mijn_dag(c),
             'offers': lambda: __import__('m365beheer.h_offerteaanvraag', fromlist=['x']).voor_mijn_dag(c), 'sales': lambda: _sales(c)}
    job = {'parts': {}, 'errors': {}, 'pending': set(delen), 'started': time.time()}
    _JOBS[sleutel] = job

    def een(k, f):
        from .clients import achtergrond
        try:
            with (achtergrond() if achter else __import__('contextlib').nullcontext()):   # eerste keer openen: voorrang; bijwerken: achtergrond
                job['parts'][k] = f()
        except Exception as e:  # noqa: BLE001 - één onderdeel mag de rest niet tegenhouden
            log.info('Mijn dag %s: %s', k, e)
            job['parts'][k] = {} if k in ('licenses', 'orders', 'offers', 'sales') else []
            job['errors'][k] = str(e)[:160]
        finally:
            job['pending'].discard(k)
            if not job['pending']:
                uit = {'me': ik['name'], 'at': datetime.now().strftime('%H:%M'), 'errors': dict(job['errors']), **job['parts']}
                uit['counts'] = _tellers(uit)
                uit['focusDefault'] = _focus(c)
                _CACHE[sleutel] = (time.time(), uit)
                _JOBS.pop(sleutel, None)
                log.info('Mijn dag klaar in %.1f s', time.time() - job['started'])
    for k, f in delen.items():   # Autotask zelf begrenst gelijktijdige verzoeken (AT_SLOT); SharePoint-onderdelen wachten daar niet op
        threading.Thread(target=een, args=(k, f), daemon=True, name=f'mijndag-{k}').start()
    return job


def _focus(c) -> str:
    """Standaardindeling van Mijn dag: 'sales' voor wie sales invoert (rechten), anders 'servicedesk'. De medewerker kan zelf wisselen."""
    try:
        from .rechten import mag_sales_invoeren
        return 'sales' if mag_sales_invoeren(c.staat) else 'servicedesk'
    except Exception:   # noqa: BLE001
        return 'servicedesk'


@api('dash.mijn')
def dash_mijn(c: Ctx, b: dict) -> dict:
    """Direct antwoord: het bekende overzicht (tot 30 min oud) of wat al binnen is; `pending` = onderdelen die nog komen
    (de interface vraagt dan na een moment opnieuw)."""
    from . import h_autotask as A
    _zet_auth(c)
    if A._sleutel() is None:
        from .h_backup import GEDEELD
        return {'configured': False, 'problem': GEDEELD.fout}
    at = A._at()
    try:
        ik = A._ik(at)
    except ApiFout as e:   # login zonder Autotask-account: geen storing, maar uitleg
        if 'geen Autotask-medewerker gekoppeld' not in str(e):
            raise
        return {'configured': False, 'problem': f'Mijn dag toont je eigen werk uit Autotask. {e}'}
    sleutel = ik.get('key') or ik['id']   # per persoon (ook bij een gedeelde servicedesk-resource)
    item = _CACHE.get(sleutel)
    leeftijd = time.time() - item[0] if item else None
    if item and not b.get('fresh') and leeftijd < VERS_SEC and sleutel not in _JOBS:
        return item[1]
    with _SLOT:
        job = _JOBS.get(sleutel)
        if job is None and (b.get('fresh') or not item or leeftijd >= VERS_SEC):
            from .clients import is_achtergrond
            job = _start(c, at, ik, sleutel, achter=bool(item) or (is_achtergrond() and not b.get('warm')))   # opwarmen na inloggen = wat je zo meteen ziet: voorrang
    if job is None:
        return _CACHE[sleutel][1]
    oud = item[1] if item and leeftijd < OUD_SEC else {}
    deadline = time.time() + (0.25 if oud else 1.2)   # even wachten: snelle onderdelen meteen mee
    while job['pending'] and time.time() < deadline:
        time.sleep(0.05)
    if not job['pending'] and sleutel in _CACHE and _CACHE[sleutel][0] >= job['started']:
        return _CACHE[sleutel][1]
    uit = {'me': ik['name'], 'at': oud.get('at') or datetime.now().strftime('%H:%M'), 'errors': dict(job['errors'])}
    # audit T11: 'today' (geboekt vandaag) hoort er ook bij, anders stond het tijdens verversen even op 0 u
    for k in ('tickets', 'todos', 'calls', 'tasks', 'licenses', 'today', 'orders', 'klant', 'offers', 'sales'):
        if k in job['parts']:
            uit[k] = job['parts'][k]
        elif k in oud:
            uit[k] = oud[k]
    uit['counts'] = _tellers(uit)
    uit['focusDefault'] = _focus(c)
    uit['pending'] = sorted(k for k in job['pending'] if k not in oud)   # nog leeg op het scherm
    uit['refreshing'] = bool(job['pending'])
    return uit
