"""Automatisch planningsvoorstel voor een project (v2.154).

Uit de taken (geschatte uren min geboekt), de fasen (op volgorde) en de vrije tijd van de medewerkers (capaciteitsplanner) rekent de app
een planning uit: per taak wie, welke dagen en hoeveel uur per dag. Een medewerker werkt nooit de hele dag aan één project: per dag
hooguit `maxPct` van zijn werkdag en `maxDag` uur aan dit project, en nooit meer dan zijn vrije tijd die dag (tickets, service calls,
agenda en andere projecten tellen dus mee). Fasen volgen elkaar op; binnen een fase werken verschillende mensen tegelijk.

- `voorstel(...)` is puur (testbaar), de rest haalt gegevens op en zet het resultaat in Autotask.
- Het concept (na slepen/aanpassen op het planbord) staat in de projectwerkmap ('planning'.'draft').
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
DATUM = re.compile(r'^\d{4}-\d{2}-\d{2}$')
STANDAARD_UREN = 2.0    # taak zonder schatting
MIN_BLOK = 0.5          # kleiner dan een half uur per dag plannen we niet
HORIZON = 260           # max. werkdagen vooruit (ruim een jaar)


def _d(s) -> date | None:
    try:
        return datetime.strptime(str(s)[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def werkdag(d: date) -> date:
    from .h_capaciteit import is_werkdag   # geen weekend en geen feestdag, net als de capaciteitsplanner
    while not is_werkdag(d):
        d += timedelta(days=1)
    return d


def volgende(d: date) -> date:
    return werkdag(d + timedelta(days=1))


def _r(x: float) -> float:
    return round(x * 4) / 4


def voorstel(taken: list[dict], fasen: list[dict], cap: dict, opties: dict | None = None) -> dict:
    """taken: [{id, title, phaseId, estimated, worked, done, assignedId, start, end, fixed?, hours?}]
    fasen: [{id, title}] op volgorde; cap: {persoon: {name, day, free: {datum: uur}}}; opties: start, maxPct, maxDag, lead, people.
    Geeft {tasks, phases, end, load, warnings}."""
    o = opties or {}
    pct = min(1.0, max(0.1, float(o.get('maxPct') or 0.5)))
    max_dag = min(8.0, max(0.5, float(o.get('maxDag') or 4)))
    start = werkdag(_d(o.get('start')) or date.today())
    lead = o.get('lead')
    gebruikt: dict = {}   # persoon -> datum -> uur aan dit project
    waarsch: list[str] = []

    def dagnorm(p) -> float:
        return float((cap.get(p) or {}).get('day') or 8.0)

    def ruimte(p, d: date) -> float:
        iso = d.isoformat()
        c = cap.get(p) or {}
        vrij = (c.get('free') or {}).get(iso)
        if vrij is None:   # buiten de horizon van de planner: uitgaan van 70% van de werkdag
            vrij = dagnorm(p) * 0.7
        grens = min(max(0.0, vrij), dagnorm(p) * pct, max_dag)
        return max(0.0, grens - (gebruikt.get(p, {}).get(iso) or 0.0))

    def neem(p, d: date, h: float):
        x = gebruikt.setdefault(p, {})
        x[d.isoformat()] = (x.get(d.isoformat()) or 0.0) + h

    def kies(begin: date):
        """Medewerker met de meeste ruimte in de komende 10 werkdagen (uit de mensen van het project, anders de projectleider)."""
        kandidaten = [p for p in (o.get('people') or []) if p is not None] or ([lead] if lead is not None else [])
        if not kandidaten:
            return None
        def score(p):
            d, s = begin, 0.0
            for _ in range(10):
                s += ruimte(p, d)
                d = volgende(d)
            return s
        return max(kandidaten, key=score)

    volgorde = [f.get('id') for f in fasen]
    zonder = [t for t in taken if t.get('phaseId') not in volgorde]
    groepen = [(f.get('id'), [t for t in taken if t.get('phaseId') == f.get('id')]) for f in fasen] + ([(None, zonder)] if zonder else [])
    uit_taken, uit_fasen = [], []
    cursor = start
    # vastgezette taken eerst: die bezetten hun dagen al
    for t in taken:
        if t.get('fixed') and not t.get('done') and _d(t.get('start')) and _d(t.get('end')) and t.get('assignedId') is not None:
            a, b = _d(t['start']), _d(t['end'])
            dagen = []
            d = werkdag(a)
            while d <= b:
                dagen.append(d)
                d = volgende(d)
            h = float(t.get('hours') or max(0.0, float(t.get('estimated') or 0) - float(t.get('worked') or 0)) or STANDAARD_UREN)
            per = _r(h / max(1, len(dagen))) or MIN_BLOK
            for d in dagen:
                neem(t['assignedId'], d, per)
    for fid, lijst in groepen:
        if not lijst:
            continue
        f_begin, f_eind = None, None
        for t in lijst:
            basis = {'id': t.get('id'), 'title': t.get('title') or '', 'phaseId': fid, 'person': t.get('assignedId'), 'done': bool(t.get('done'))}
            if t.get('done'):
                uit_taken.append({**basis, 'hours': 0, 'start': t.get('start') or '', 'end': t.get('end') or t.get('completed') or '', 'alloc': {}})
                continue
            if t.get('fixed') and _d(t.get('start')) and _d(t.get('end')):
                uit_taken.append({**basis, 'hours': float(t.get('hours') or t.get('estimated') or 0), 'start': t['start'][:10], 'end': t['end'][:10], 'alloc': {}, 'fixed': True})
                f_begin = min(filter(None, [f_begin, _d(t['start'])]))
                f_eind = max(filter(None, [f_eind, _d(t['end'])]))
                continue
            if t.get('hours') not in (None, ''):
                uren = float(t['hours'])
            else:
                est, wk = float(t.get('estimated') or 0), float(t.get('worked') or 0)
                if est <= 0:
                    uren = STANDAARD_UREN
                    waarsch.append(f"'{basis['title']}' heeft geen geschatte uren: gerekend met {STANDAARD_UREN:g} uur.")
                else:
                    uren = max(est - wk, MIN_BLOK)
                    if wk > est:
                        waarsch.append(f"'{basis['title']}': er is al meer tijd geboekt ({wk:g} u) dan geschat ({est:g} u); gerekend met een half uur.")
            uren = _r(max(uren, MIN_BLOK))
            p = t.get('assignedId') if t.get('assignedId') is not None else kies(cursor)
            if p is None:
                waarsch.append(f"'{basis['title']}' heeft nog niemand: kies een medewerker.")
            rest, d, alloc = uren, cursor, {}
            for _ in range(HORIZON):
                if rest <= 0.01:
                    break
                kan = _r(min(rest, ruimte(p, d)))
                if kan >= MIN_BLOK or (0 < rest < MIN_BLOK + 0.01 and kan >= rest):
                    kan = min(kan, rest)
                    alloc[d.isoformat()] = kan
                    neem(p, d, kan)
                    rest = _r(rest - kan)
                d = volgende(d)
            if rest > 0.01:
                waarsch.append(f"'{basis['title']}' past niet binnen een jaar met deze grenzen.")
            ds = sorted(alloc)
            a, b = (ds[0], ds[-1]) if ds else (cursor.isoformat(), cursor.isoformat())
            uit_taken.append({**basis, 'person': p, 'hours': uren, 'start': a, 'end': b, 'alloc': alloc})
            f_begin = min(filter(None, [f_begin, _d(a)]))
            f_eind = max(filter(None, [f_eind, _d(b)]))
        if f_begin:
            uit_fasen.append({'id': fid, 'start': f_begin.isoformat(), 'end': f_eind.isoformat()})
            if fid is not None:
                cursor = max(cursor, volgende(f_eind))
    # belasting per persoon per week (maandag): project-uren tegenover vrije tijd
    load: dict = {}
    for p, dagen in gebruikt.items():
        if p is None:
            continue
        for iso, h in dagen.items():
            d = _d(iso)
            ma = (d - timedelta(days=d.weekday())).isoformat()
            w = load.setdefault(str(p), {}).setdefault(ma, {'project': 0.0, 'free': 0.0})
            w['project'] = _r(w['project'] + h)
    for p in load:
        k = _sleutel_terug(cap, p)
        vrij = (cap.get(k) or {}).get('free') or {}
        for ma, w in load[p].items():
            d0 = _d(ma)
            w['free'] = _r(sum(max(0.0, vrij.get((d0 + timedelta(days=i)).isoformat(), dagnorm(k) * 0.7)) for i in range(5)
                               if werkdag(d0 + timedelta(days=i)) == d0 + timedelta(days=i)))
    eind = max((t['end'] for t in uit_taken if t.get('end') and not t.get('done')), default='')
    return {'tasks': uit_taken, 'phases': uit_fasen, 'end': eind, 'load': load, 'warnings': list(dict.fromkeys(waarsch))[:30],
            'settings': {'maxPct': pct, 'maxDag': max_dag, 'start': start.isoformat()}}


def _sleutel_terug(cap: dict, p: str):
    for k in cap:
        if str(k) == str(p):
            return k
    return p


def capaciteit(c: Ctx) -> dict:
    """{persoon: {name, day, free}} uit de capaciteitsplanner (12 weken); lukt dat niet, leeg (dan rekent voorstel met een vaste werkdag)."""
    try:
        from .h_capaciteit import _rekenen
        calc, _ = _rekenen(c, 12)
    except Exception as e:  # noqa: BLE001
        log.info('Planningsvoorstel: capaciteit niet beschikbaar (%s)', e)
        return {}
    uit = {}
    for m in calc.get('people') or []:
        uit[m['id']] = {'name': m.get('name') or '', 'day': float(m.get('day') or 8), 'free': {x['date']: float(x.get('free') or 0) for x in m.get('days') or []}}
    return uit


def _werk(pid: int, vers: bool = False) -> dict:
    from .h_projectwerk import lees
    return ((lees(pid, vers).get('planning') or {}).get('draft')) or {}


@api('pr.planvoorstel')
def pr_planvoorstel(c: Ctx, b: dict) -> dict:
    """{projectId, maxPct?, maxDag?, start?, tasks? (planbord: vastgezette taken en wijzigingen), fresh?}: voorstel + concept."""
    from .h_backup import _zet_auth
    _zet_auth(c)
    pid = int(b['projectId'])
    d = API['pr.project'](c, {'id': pid})
    p = d['project']
    concept = _werk(pid)
    cap = capaciteit(c)
    taken = d['tasks']
    if isinstance(b.get('tasks'), list):   # vanaf het planbord: eigen wijzigingen (wie, uren, vastgezet) gaan voor
        eigen = {str(t.get('id')): t for t in b['tasks'] if t.get('id') is not None}
        nieuw = [t for t in b['tasks'] if t.get('id') is None or str(t.get('id')).startswith('n')]
        taken = [{**t, **{k: v for k, v in (eigen.get(str(t['id'])) or {}).items() if k in ('assignedId', 'hours', 'fixed', 'start', 'end', 'phaseId', 'title')}}
                 for t in taken if not (eigen.get(str(t['id'])) or {}).get('removed')]
        taken += [{**t, 'done': False} for t in nieuw if not t.get('removed')]
    mensen = sorted({t['assignedId'] for t in d['tasks'] if t.get('assignedId') is not None} | ({p['leadId']} if p.get('leadId') else set()), key=str)
    start = b.get('start') or (p.get('start') if p.get('start') and p['start'] > date.today().isoformat() else '')
    v = voorstel(taken, d['phases'], cap, {'start': start, 'maxPct': b.get('maxPct') or concept.get('maxPct') or 0.5,
                                           'maxDag': b.get('maxDag') or concept.get('maxDag') or 4, 'lead': p.get('leadId'), 'people': mensen})
    namen = {m['id']: m['name'] for m in d.get('people') or []}
    namen.update({k: x['name'] for k, x in cap.items() if x.get('name')})
    for t in v['tasks']:
        t['personName'] = namen.get(t.get('person'), '') if t.get('person') is not None else ''
    return {'plan': v, 'draft': concept if not b.get('fresh') else {}, 'project': {k: p.get(k) for k in ('id', 'name', 'company', 'companyId', 'start', 'end', 'leadId')},
            'phases': d['phases'], 'people': [{'id': m['id'], 'name': m['name']} for m in d.get('people') or []], 'capacity': bool(cap),
            'free': {str(k): x['free'] for k, x in cap.items()}, 'days': {str(k): x['day'] for k, x in cap.items()}}


@api('pr.planvoorstel.bewaar')
def pr_planvoorstel_bewaar(c: Ctx, b: dict) -> dict:
    from .h_backup import _zet_auth
    from .h_projectwerk import wijzig
    _zet_auth(c)
    pid = int(b['projectId'])
    pl = b.get('plan') or {}
    concept = {'tasks': [{k: t.get(k) for k in ('id', 'title', 'phaseId', 'person', 'hours', 'start', 'end', 'fixed', 'removed', 'done')} for t in (pl.get('tasks') or [])][:800],
               'maxPct': pl.get('maxPct'), 'maxDag': pl.get('maxDag'), 'at': datetime.now().strftime('%Y-%m-%d %H:%M')}
    wijzig(pid, lambda st: st.setdefault('planning', {}).update(draft=concept))
    return {'at': concept['at']}


def wijzigingen(huidig: list[dict], plan: list[dict]) -> dict:
    """Wat er in Autotask moet veranderen: {patch: [...], new: [...], remove: [ids]} (puur, testbaar)."""
    bestaand = {str(t['id']): t for t in huidig}
    patch, nieuw, weg = [], [], []
    for t in plan:
        tid = t.get('id')
        if t.get('done'):
            continue
        if tid is None or str(tid).startswith('n'):
            if not t.get('removed'):
                nieuw.append(t)
            continue
        oud = bestaand.get(str(tid))
        if not oud:
            continue
        if t.get('removed'):
            weg.append(int(tid))
            continue
        body = {}
        if t.get('start') and t['start'] != oud.get('start'):
            body['start'] = t['start']
        if t.get('end') and t['end'] != oud.get('end'):
            body['end'] = t['end']
        if t.get('person') is not None and str(t['person']) != str(oud.get('assignedId')):
            body['assignedId'] = t['person']
        if t.get('hours') not in (None, '') and not oud.get('estimated'):
            body['estimated'] = t['hours']
        if body:
            patch.append({'id': int(tid), **body})
    return {'patch': patch, 'new': nieuw, 'remove': weg}


@api('pr.planvoorstel.toepassen')
def pr_planvoorstel_toepassen(c: Ctx, b: dict) -> dict:
    """{projectId, plan: {tasks, phases}}: datums, medewerkers en schattingen in Autotask; nieuwe taken aanmaken; weggehaalde taken verwijderen."""
    from .h_projectplanning import _fasen_bijwerken
    pid = int(b['projectId'])
    pl = b.get('plan') or {}
    for t in pl.get('tasks') or []:
        if not t.get('removed') and not t.get('done') and (not DATUM.match(str(t.get('start') or '')) or not DATUM.match(str(t.get('end') or '')) or t['end'] < t['start']):
            raise ApiFout(f"'{t.get('title')}' heeft geen geldige begin- en einddatum.")
    d = API['pr.project'](c, {'id': pid})
    w = wijzigingen(d['tasks'], pl.get('tasks') or [])
    fouten, n = [], 0
    for x in w['patch']:
        try:
            API['pr.taak'](c, {'projectId': pid, **x})
            n += 1
        except ApiFout as e:
            fouten.append(f"taak {x['id']}: {str(e)[:150]}")
    for t in w['new']:
        try:
            r = API['pr.taak.nieuw'](c, {'projectId': pid, 'title': t.get('title'), 'phaseId': t.get('phaseId'), 'estimated': t.get('hours'),
                                         'assignedId': t.get('person'), 'end': t.get('end')})
            if r.get('id') and t.get('start'):
                API['pr.taak'](c, {'projectId': pid, 'id': r['id'], 'start': t['start']})
            n += 1
        except ApiFout as e:
            fouten.append(f"nieuwe taak '{t.get('title')}': {str(e)[:150]}")
    if w['remove']:
        try:
            API['pr.taak.weg'](c, {'projectId': pid, 'ids': w['remove']})
        except ApiFout as e:
            fouten.append(f'weghalen: {str(e)[:150]}')
    fasen = [f for f in pl.get('phases') or [] if f.get('id') is not None and DATUM.match(str(f.get('start') or '')) and DATUM.match(str(f.get('end') or ''))]
    nf = 0
    try:
        nf = _fasen_bijwerken(pid, fasen)
    except ApiFout as e:
        fouten.append(f'fasen: {str(e)[:150]}')
    c.L(f'Planning van project {pid} in Autotask gezet: {n} taken, {len(w["remove"])} weggehaald, {nf} fasen.')
    return {'tasks': n, 'removed': len(w['remove']), 'phases': nf, 'errors': fouten}
