"""Capaciteitsplanner (v2.116.9): per medewerker per week beschikbare uren tegenover wat er al op hem/haar ligt.

Beschikbaar  = contracturen (h_timesheet.norm per e-mailadres, anders 40) verdeeld over ma-vr, minus afwezigheid
               (vakantie, cursus, ziek; in de app ingevuld, gedeeld 'capaciteit-afwezig'). Deze week: alleen de resterende werkdagen.
Belasting    = verwacht ticketwerk (gemiddelde ticketuren per week over de laatste 8 weken, of een vaste instelling per persoon)
             + projecttaken: resterende uren (geschat - geboekt) gelijk verdeeld over de werkdagen tussen start en einde
               (te laat = alles in deze week; geen einde = binnen 2 weken)
             + service calls (gepland, niet afgerond).
Signalen: overboekt, taken zonder schatting/einddatum/behandelaar, ruimte. Niet toegewezen projecttaken krijgen een voorstel
(wie heeft in die weken de meeste ruimte; wie al aan het project werkt telt zwaarder). Toewijzen gaat via pr.taak.
`ophalen` haalt alle Autotask-gegevens op (los te vervangen in de testmodus); `bereken` is puur rekenwerk.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
HISTORIE_WEKEN = 8
_CACHE: dict = {}
_lk = threading.Lock()


def _t(s):
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _lees(sleutel: str) -> dict:
    try:
        return json.loads(GEDEELD.lees_raw(sleutel, 60) or '{}')
    except (ValueError, ApiFout):
        return {}


def _schrijf(sleutel: str, waarde: dict) -> None:
    GEDEELD.lees_raw(sleutel, 0)   # vers lezen vóór schrijven (v2.44.1)
    GEDEELD.schrijf_raw(sleutel, json.dumps(waarde))


# ---------------------------------------------------------------- ophalen (Autotask)
def _blokken(ids, n=400):
    ids = [i for i in dict.fromkeys(ids) if i is not None]
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def ophalen(at, van: datetime, tot: datetime) -> dict:
    from . import h_autotask as A
    from .h_management import _in
    res = A.echte_resources(at)
    klaar_taak = A._klaar(at, 'Tasks')   # noqa: SLF001
    taken = at.query('Tasks', [{'op': 'notIn', 'field': 'status', 'value': sorted(klaar_taak)}],
                     ['id', 'title', 'projectID', 'assignedResourceID', 'startDateTime', 'endDateTime', 'estimatedHours', 'status'], 3000, 5000)
    projecten = {p['id']: p for p in _in(at, 'Projects', [t.get('projectID') for t in taken], ['id', 'projectName', 'projectNumber', 'companyID', 'status', 'projectType'])}
    pl = at.picklists('Projects')
    sjabloon = {str(p['value']) for p in pl.get('projectType', []) if 'templ' in str(p.get('label') or '').lower()}
    klaar_proj = A._klaar(at, 'Projects')   # noqa: SLF001
    taken = [t for t in taken if (p := projecten.get(t.get('projectID'))) and str(p.get('projectType')) not in sjabloon and p.get('status') not in klaar_proj
             and not str(t.get('title') or '').startswith('(verwijderd)')]
    bedrijven = {b['id']: b.get('companyName') or '' for b in _in(at, 'Companies', [p.get('companyID') for p in projecten.values()], ['id', 'companyName'])}
    geboekt: dict = {}
    for blok in _blokken([t['id'] for t in taken]):
        for x in at.query('TimeEntries', [{'op': 'in', 'field': 'taskID', 'value': blok}], ['taskID', 'hoursWorked'], 10000, 20000):
            geboekt[x['taskID']] = geboekt.get(x['taskID'], 0) + float(x.get('hoursWorked') or 0)
    # service calls in de periode, met de medewerkers erop
    calls = at.query('ServiceCalls', [{'op': 'gte', 'field': 'startDateTime', 'value': _z(van)}, {'op': 'lt', 'field': 'startDateTime', 'value': _z(tot)}],
                     ['id', 'startDateTime', 'endDateTime', 'description', 'companyID', 'isComplete'], 1000)
    calls = [x for x in calls if not x.get('isComplete')]
    per_call: dict = {}
    if calls:
        sct = []
        for blok in _blokken([x['id'] for x in calls], 200):
            sct += at.query('ServiceCallTickets', [{'op': 'in', 'field': 'serviceCallID', 'value': blok}], ['id', 'serviceCallID'], 2000)
        call_van = {s['id']: s['serviceCallID'] for s in sct}
        for blok in _blokken(list(call_van), 200):
            for r in at.query('ServiceCallTicketResources', [{'op': 'in', 'field': 'serviceCallTicketID', 'value': blok}], ['serviceCallTicketID', 'resourceID'], 2000):
                per_call.setdefault(call_van.get(r['serviceCallTicketID']), set()).add(r.get('resourceID'))
    # ticketwerk van de laatste weken (verwacht reactief werk)
    sinds = datetime.now(timezone.utc) - timedelta(weeks=HISTORIE_WEKEN)
    tik: dict = {}
    for x in at.query('TimeEntries', [{'op': 'gte', 'field': 'dateWorked', 'value': _z(sinds)}, {'op': 'exist', 'field': 'ticketID'}], ['resourceID', 'hoursWorked'], 20000, 40000):
        tik[x.get('resourceID')] = tik.get(x.get('resourceID'), 0) + float(x.get('hoursWorked') or 0)
    # open tickets per behandelaar (alleen ter info)
    klaar_t = A._klaar(at, 'Tickets')   # noqa: SLF001
    open_t: dict = {}
    for x in at.query('Tickets', [{'op': 'notIn', 'field': 'status', 'value': sorted(klaar_t)}, {'op': 'exist', 'field': 'assignedResourceID'}], ['id', 'assignedResourceID'], 5000, 10000):
        open_t[x['assignedResourceID']] = open_t.get(x['assignedResourceID'], 0) + 1
    return {
        'resources': res,
        'tasks': [{'id': t['id'], 'title': t.get('title') or '', 'projectId': t.get('projectID'), 'project': (projecten.get(t.get('projectID')) or {}).get('projectName') or '',
                   'company': bedrijven.get((projecten.get(t.get('projectID')) or {}).get('companyID'), ''), 'assignedId': t.get('assignedResourceID'),
                   'start': t.get('startDateTime'), 'end': t.get('endDateTime'), 'estimated': t.get('estimatedHours'), 'worked': round(geboekt.get(t['id'], 0), 2)} for t in taken],
        'calls': [{'id': x['id'], 'start': x.get('startDateTime'), 'end': x.get('endDateTime'), 'text': (x.get('description') or '').split('\n')[0][:120],
                   'resources': sorted(r for r in per_call.get(x['id'], set()) if r)} for x in calls],
        'ticketHours': {str(k): round(v, 1) for k, v in tik.items() if k},
        'openTickets': {str(k): v for k, v in open_t.items() if k},
        **agendas(res, van, tot),
    }


# ---------------------------------------------------------------- Outlook-agenda's (Graph, app-token van de agendakoppeling)
WERKDAG = (8, 17)   # alleen afspraken binnen werktijd tellen (lokale tijd)


def _agenda(mail: str, van: datetime, tot: datetime) -> list[dict]:
    from urllib.parse import quote
    from .h_servicecall import _S, _app_token
    url = (f"https://graph.microsoft.com/v1.0/users/{quote(mail)}/calendarView?startDateTime={_z(van)}&endDateTime={_z(tot)}"
           "&$select=subject,start,end,showAs,isAllDay,sensitivity,categories,isCancelled&$top=250")
    uit = []
    while url and len(uit) < 2000:
        r = _S.get(url, timeout=30, headers={'Authorization': 'Bearer ' + _app_token(), 'Prefer': 'outlook.timezone="UTC"'})
        if r.status_code >= 400:
            raise ApiFout(f'{r.status_code} {((r.json() if r.content else {}).get("error") or {}).get("code", "")}')
        j = r.json()
        for e in j.get('value') or []:
            if e.get('isCancelled') or e.get('showAs') not in ('busy', 'oof'):
                continue
            if 'Service call' in (e.get('categories') or []):   # door de app gezet: telt al mee via Autotask
                continue
            uit.append({'start': (e.get('start') or {}).get('dateTime', '')[:19] + 'Z', 'end': (e.get('end') or {}).get('dateTime', '')[:19] + 'Z',
                        'subject': 'Privé' if e.get('sensitivity') in ('private', 'confidential') else (e.get('subject') or 'Bezet')[:120],
                        'oof': e.get('showAs') == 'oof', 'allDay': bool(e.get('isAllDay'))})
        url = j.get('@odata.nextLink')
    return uit


def agendas(res: list, van: datetime, tot: datetime) -> dict:
    """Bezet/afwezig uit de Outlook-agenda per medewerker (mailbox via de agendakoppeling, anders het e-mailadres van de resource)."""
    from concurrent.futures import ThreadPoolExecutor
    from .h_servicecall import _geheim, _koppeling
    if not _geheim():
        return {'agenda': {}, 'agendaError': 'Outlook-agenda\'s tellen nog niet mee: richt e-mail en agenda in (Instellingen > E-mail en Agenda, directie).'}
    kop = _koppeling()
    mails = {str(r['id']): kop.get(str(r['id'])) or r.get('email') or '' for r in res}
    uit, fout = {}, []

    def een(rid):
        try:
            return rid, _agenda(mails[rid], van, tot), None
        except Exception as e:   # noqa: BLE001 - één agenda mag de rest niet tegenhouden
            return rid, [], str(e)
    with ThreadPoolExecutor(4) as pool:
        for rid, items, f in pool.map(een, [k for k, v in mails.items() if v]):
            uit[rid] = items
            if f:
                fout.append(f)
    if fout:
        log.info('Capaciteit: %d agenda(\'s) niet gelezen: %s', len(fout), '; '.join(sorted(set(fout)))[:300])
    return {'agenda': uit, 'agendaError': f"{len(fout)} agenda('s) konden niet worden gelezen." if fout else '', 'agendaCount': len(uit) - len(fout)}


def _agenda_per_dag(items: list, dagen: set) -> dict:
    """{dag: {'oof': uren, 'busy': uren, 'list': [...]}} binnen werktijd, overlappende afspraken samengevoegd."""
    blokken: dict = {}
    for e in items:
        s, t = _t(e.get('start')), _t(e.get('end'))
        if not s or not t or t <= s:
            continue
        s, t = s.astimezone(), t.astimezone()
        if e.get('allDay'):   # hele dag: de datum telt, niet de tijd (UTC kan een dag verschuiven)
            s0, t0 = (_t(e['start']) + timedelta(hours=12)).date(), (_t(e['end']) + timedelta(hours=12)).date()   # middernacht in welke tijdzone dan ook
            d = s0
            while d < t0:
                if d in dagen:
                    blokken.setdefault(d, []).append((WERKDAG[0], WERKDAG[1], e))
                d += timedelta(days=1)
            continue
        d = s.date()
        while d <= t.date():
            if d in dagen:
                a = max(WERKDAG[0], (s.hour + s.minute / 60) if d == s.date() else 0)
                b = min(WERKDAG[1], (t.hour + t.minute / 60) if d == t.date() else 24)
                if b > a:
                    blokken.setdefault(d, []).append((a, b, e))
            d += timedelta(days=1)
    uit = {}
    for d, bl in blokken.items():
        x = {'oof': 0.0, 'busy': 0.0, 'list': []}
        for soort in ('oof', 'busy'):
            stukken = sorted((a, b) for a, b, e in bl if bool(e.get('oof')) == (soort == 'oof'))
            tot_u, eind = 0.0, -1.0
            for a, b in stukken:
                a = max(a, eind)
                if b > a:
                    tot_u += b - a
                    eind = b
            x[soort] = tot_u
        for a, b, e in sorted(bl, key=lambda y: y[0]):
            x['list'].append({'when': f"{('ma', 'di', 'wo', 'do', 'vr', 'za', 'zo')[d.weekday()]} {d:%d-%m}" + ('' if e.get('allDay') else f" {int(a):02d}:{int(round(a % 1 * 60)):02d}"),
                              'hours': round(b - a, 2), 'text': e.get('subject') or 'Bezet', 'oof': bool(e.get('oof')), 'allDay': bool(e.get('allDay'))})
        uit[d] = x
    return uit


# ---------------------------------------------------------------- rekenen
def _taken(n: int) -> str:
    return f"{n} projecttaak" if n == 1 else f"{n} projecttaken"


def _maandag(d: date) -> date:
    return d - timedelta(days=d.weekday())


def eerste_werkdag(d: date | None = None) -> date:
    """Vandaag, of in het weekend de maandag erna (de planning begint dan bij de volgende werkweek)."""
    d = d or date.today()
    return d + timedelta(days=7 - d.weekday()) if d.weekday() >= 5 else d


def _werkdagen(van: date, tot: date) -> list[date]:
    """Werkdagen in [van, tot] (inclusief)."""
    uit, d = [], van
    while d <= tot:
        if d.weekday() < 5:
            uit.append(d)
        d += timedelta(days=1)
    return uit


def norm_voor(email: str, uren_inst: dict) -> tuple[float, bool]:
    from .h_timesheet import UREN
    mail = str(email or '').strip().lower()
    if mail and mail in uren_inst:
        return float(uren_inst[mail]), True
    n = UREN.get(hashlib.sha256(mail.encode()).hexdigest()) if mail else None
    return (float(n), True) if n is not None else (40.0, False)


def bereken(raw: dict, weken: int, afwezig: dict, inst: dict, uren_inst: dict, vandaag: date | None = None) -> dict:
    vandaag = eerste_werkdag(vandaag)
    ma0 = _maandag(vandaag)
    wk = [ma0 + timedelta(weeks=i) for i in range(weken)]
    horizon = wk[-1] + timedelta(days=4)
    wk_van = {}
    for i, m in enumerate(wk):
        for d in range(5):
            wk_van[m + timedelta(days=d)] = i

    def week_index(d: date):
        return wk_van.get(d)
    mensen = []
    for r in raw['resources']:
        ri = inst.get(str(r['id'])) or {}
        if ri.get('exclude'):
            continue
        norm, bekend = norm_voor(r.get('email'), uren_inst)
        dag = norm / 5
        mensen.append({'id': r['id'], 'name': r['name'], 'email': r.get('email') or '', 'norm': norm, 'normKnown': bekend, 'day': dag,
                       'ticketAvg': round(float(raw['ticketHours'].get(str(r['id']), 0)) / HISTORIE_WEKEN, 1),
                       'ticketFixed': ri.get('ticketHours'), 'openTickets': raw['openTickets'].get(str(r['id']), 0),
                       'weeks': [{'cap': 0.0, 'absent': 0.0, 'tickets': 0.0, 'projects': 0.0, 'calls': 0.0, 'agenda': 0.0, 'tasks': [], 'callList': [], 'agendaList': [], 'absentList': []} for _ in wk]})
    per_id = {m['id']: m for m in mensen}
    # beschikbaarheid en afwezigheid
    for m in mensen:
        weg: dict = {}
        for a in afwezig.get(str(m['id'])) or []:
            try:
                a0, a1 = date.fromisoformat(a['from'][:10]), date.fromisoformat((a.get('to') or a['from'])[:10])
            except (KeyError, ValueError):
                continue
            for d in _werkdagen(max(a0, vandaag), min(a1, horizon)):
                weg[d] = min(m['day'], weg.get(d, 0) + (float(a['hours']) if a.get('hours') else m['day']))
                i = week_index(d)
                if i is not None and a not in m['weeks'][i]['absentList']:
                    m['weeks'][i]['absentList'].append({'id': a.get('id'), 'from': a['from'][:10], 'to': (a.get('to') or a['from'])[:10], 'reason': a.get('reason') or ''})
        # Outlook: 'afwezig' (oof) telt als afwezigheid, 'bezet' als afspraak (belasting) op de uren die nog over zijn
        ag = _agenda_per_dag((raw.get('agenda') or {}).get(str(m['id'])) or [], set(wk_van))
        bezet: dict = {}
        for d, x in ag.items():
            if d < vandaag:
                continue
            if x['oof']:
                weg[d] = min(m['day'], max(weg.get(d, 0), x['oof']))
            bezet[d] = min(x['busy'], max(0.0, m['day'] - weg.get(d, 0)))
            i = week_index(d)
            if i is not None:
                m['weeks'][i]['agendaList'] += x['list']
        m['weg'] = weg
        for i, ma in enumerate(wk):
            dagen = [d for d in _werkdagen(ma, ma + timedelta(days=4)) if d >= vandaag]
            w = m['weeks'][i]
            w['absent'] = round(sum(weg.get(d, 0) for d in dagen), 1)
            w['cap'] = round(max(0.0, len(dagen) * m['day'] - w['absent']), 1)
            per_week = float(m['ticketFixed']) if m['ticketFixed'] not in (None, '') else m['ticketAvg']
            deel = len(dagen) / 5 if dagen else 0
            beschikbaar_deel = (w['cap'] / (len(dagen) * m['day'])) if dagen and m['day'] else 0   # afwezig = ook minder ticketwerk
            w['tickets'] = round(per_week * deel * beschikbaar_deel, 1)
            w['agenda'] = round(sum(bezet.get(d, 0) for d in dagen), 1)
    # projecttaken
    taken_uit, zonder = [], {'estimate': [], 'end': [], 'assignee': []}
    for t in raw['tasks']:
        est = t.get('estimated')
        rest = max(0.0, float(est or 0) - float(t.get('worked') or 0)) if est not in (None, '') else None
        s = _t(t.get('start'))
        e = _t(t.get('end'))
        s_d = max((s.astimezone().date() if s else vandaag), vandaag)
        te_laat = bool(e and e.astimezone().date() < vandaag)
        if e and not te_laat:
            e_d = e.astimezone().date()
        else:
            e_d = vandaag + timedelta(days=13) if not e else vandaag
        if e_d < s_d:
            s_d = e_d
        dagen = _werkdagen(s_d, e_d) or [vandaag]
        info = {**t, 'remaining': rest, 'late': te_laat, 'from': dagen[0].isoformat(), 'to': dagen[-1].isoformat(), 'noEnd': not e,
                'weekIdx': sorted({week_index(d) for d in dagen if week_index(d) is not None})}
        if rest is None:
            zonder['estimate'].append(info)
        if not e:
            zonder['end'].append(info)
        m = per_id.get(t.get('assignedId'))
        if not t.get('assignedId'):
            zonder['assignee'].append(info)
        elif m and rest:
            hier = [d for d in dagen if m['weg'].get(d, 0) < m['day']] or dagen   # niet plannen op dagen dat iemand weg is
            per_dag = rest / len(hier)
            for d in hier:
                i = week_index(d)
                if i is None:
                    continue
                w = m['weeks'][i]
                w['projects'] += per_dag
                x = next((y for y in w['tasks'] if y['id'] == t['id']), None)
                if x:
                    x['hours'] += per_dag
                else:
                    w['tasks'].append({'id': t['id'], 'title': t['title'], 'project': t['project'], 'projectId': t['projectId'], 'company': t['company'], 'hours': per_dag, 'late': te_laat})
        taken_uit.append(info)
    # service calls
    for cl in raw['calls']:
        s, e = _t(cl.get('start')), _t(cl.get('end'))
        if not s:
            continue
        i = week_index(s.astimezone().date())
        if i is None:
            continue
        uur = max(0.25, ((e - s).total_seconds() / 3600) if e else 1)
        for rid in cl.get('resources') or []:
            m = per_id.get(rid)
            if m:
                m['weeks'][i]['calls'] += uur
                m['weeks'][i]['callList'].append({'id': cl['id'], 'when': f"{('ma', 'di', 'wo', 'do', 'vr', 'za', 'zo')[s.astimezone().weekday()]} {s.astimezone():%d-%m %H:%M}", 'hours': round(uur, 2), 'text': cl.get('text')})
    # totalen per cel
    for m in mensen:
        for w in m['weeks']:
            w['projects'] = round(w['projects'], 1)
            w['calls'] = round(w['calls'], 1)
            for x in w['tasks']:
                x['hours'] = round(x['hours'], 1)
            w['tasks'].sort(key=lambda x: -x['hours'])
            w['load'] = round(w['tickets'] + w['projects'] + w['calls'] + w['agenda'], 1)
            w['free'] = round(w['cap'] - w['load'], 1)
            w['pct'] = round(w['load'] * 100 / w['cap']) if w['cap'] else (None if not w['load'] else 999)
    # voorstel voor niet toegewezen taken: wie heeft in die weken de meeste ruimte (al in het project = voorrang)
    in_project: dict = {}
    for t in raw['tasks']:
        if t.get('assignedId'):
            in_project.setdefault(t['projectId'], set()).add(t['assignedId'])
    for info in zonder['assignee']:
        kandidaten = []
        for m in mensen:
            vrij = sum(max(0.0, m['weeks'][i]['free']) for i in info['weekIdx'])
            bonus = m['id'] in in_project.get(info['projectId'], set())
            kandidaten.append({'id': m['id'], 'name': m['name'], 'free': round(vrij, 1), 'inProject': bonus})
        kandidaten.sort(key=lambda k: (-(k['free'] + (8 if k['inProject'] else 0)), k['name']))
        info['suggest'] = kandidaten[:3]
    # teamtotalen en signalen
    team = []
    for i, ma in enumerate(wk):
        cap = sum(m['weeks'][i]['cap'] for m in mensen)
        load = sum(m['weeks'][i]['load'] for m in mensen)
        open_uren = sum((t['remaining'] or 0) / max(1, len(_werkdagen(date.fromisoformat(t['from']), date.fromisoformat(t['to'])))) * sum(
            1 for d in _werkdagen(date.fromisoformat(t['from']), date.fromisoformat(t['to'])) if week_index(d) == i) for t in zonder['assignee'])
        team.append({'week': ma.isocalendar()[1], 'monday': ma.isoformat(), 'label': f"wk {ma.isocalendar()[1]}", 'range': f"{ma:%d-%m} t/m {ma + timedelta(days=4):%d-%m}",
                     'cap': round(cap, 1), 'load': round(load, 1), 'free': round(cap - load, 1), 'unassigned': round(open_uren, 1),
                     'pct': round(load * 100 / cap) if cap else None})
    signalen = []
    for m in mensen:
        over = [(i, w) for i, w in enumerate(m['weeks']) if w['cap'] and w['pct'] and w['pct'] > 100]
        if over:
            i, w = max(over, key=lambda x: x[1]['pct'])
            signalen.append({'kind': 'over', 'level': 'r', 'resourceId': m['id'], 'week': i,
                             'text': f"{m['name']} is in {team[i]['label']} overboekt ({w['pct']}%, {abs(w['free'])} uur te veel). Verschuif of verdeel projecttaken."})
    for i, t in enumerate(team):
        if t['unassigned'] and t['unassigned'] > max(0, t['free']):
            signalen.append({'kind': 'team', 'level': 'r', 'week': i, 'text': f"{t['label']}: {t['unassigned']} uur niet toegewezen projectwerk, maar het team heeft maar {max(0, t['free'])} uur ruimte."})
    if zonder['assignee']:
        signalen.append({'kind': 'assignee', 'level': 'o', 'text': f"{_taken(len(zonder['assignee']))} zonder behandelaar. Hieronder staat per taak wie er ruimte voor heeft."})
    if zonder['estimate']:
        signalen.append({'kind': 'estimate', 'level': 'o', 'text': f"{_taken(len(zonder['estimate']))} zonder geschatte uren: die tellen niet mee in de planning. Vul een schatting in."})
    if zonder['end']:
        signalen.append({'kind': 'end', 'level': 'mu', 'text': f"{_taken(len(zonder['end']))} zonder einddatum: gerekend als 'binnen 2 weken'."})
    te_laat = [t for t in taken_uit if t['late']]
    if te_laat:
        signalen.append({'kind': 'late', 'level': 'r', 'text': f"{_taken(len(te_laat))} over de einddatum: het restant telt in deze week. Plan ze opnieuw in."})
    ruim = [m for m in mensen if m['weeks'][1 if len(m['weeks']) > 1 else 0]['cap'] and (m['weeks'][1 if len(m['weeks']) > 1 else 0]['pct'] or 0) < 60]
    if ruim:
        signalen.append({'kind': 'room', 'level': 'g', 'text': f"Volgende week ruimte bij: {', '.join(f'''{m['name']} ({m['weeks'][1 if len(m['weeks']) > 1 else 0]['free']} u)''' for m in ruim[:6])}."})
    zonder_norm = [m['name'] for m in mensen if not m['normKnown']]
    for m in mensen:
        m.pop('weg', None)
    return {'weeks': team, 'people': mensen, 'unassigned': sorted(zonder['assignee'], key=lambda t: (t['from'], -(t['remaining'] or 0))),
            'noEstimate': zonder['estimate'], 'late': te_laat, 'signals': signalen, 'assumedNorm': zonder_norm, 'historyWeeks': HISTORIE_WEKEN,
            'agendaError': raw.get('agendaError') or '', 'agendaCount': raw.get('agendaCount', 0)}


# ---------------------------------------------------------------- acties
def _mag_beheren(c: Ctx) -> bool:
    from .rechten import is_beheerder, is_directie
    return is_directie(c.staat) or is_beheerder(c.staat)


@api('cap.overzicht')
def cap_overzicht(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_timesheet import _uren
    _zet_auth(c)
    weken = max(2, min(12, int(b.get('weeks') or 6)))
    at = A._at()   # noqa: SLF001
    begin = time.time()
    sleutel = weken
    with _lk:
        item = _CACHE.get(sleutel)
    if not item or b.get('fresh') or time.time() - item[0] > 600:
        van = datetime.combine(_maandag(eerste_werkdag()), datetime.min.time()).astimezone()
        raw = ophalen(at, van, van + timedelta(weeks=weken))
        with _lk:
            _CACHE[sleutel] = (time.time(), raw)
        item = _CACHE[sleutel]
        log.info('Capaciteitsplanner opgehaald in %.1f s (%d taken, %d service calls)', time.time() - begin, len(raw['tasks']), len(raw['calls']))
    uit = bereken(item[1], weken, _lees('capaciteit-afwezig'), _lees('capaciteit-instellingen'), _uren())
    try:
        ik = A._ik(at)   # noqa: SLF001
        uit['me'] = ik.get('id')
    except ApiFout:
        uit['me'] = None
    uit['canManage'] = _mag_beheren(c)
    uit['at'] = datetime.fromtimestamp(item[0]).strftime('%H:%M')
    return uit


@api('cap.afwezig.set')
def cap_afwezig_set(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    rid = str(int(b['resourceId']))
    if not _mag_beheren(c) and str((A._ik(A._at()) or {}).get('id')) != rid:   # noqa: SLF001
        raise ApiFout('Je kunt alleen je eigen afwezigheid invullen (de directie kan dat voor iedereen).')
    van = str(b['from'])[:10]
    tot = str(b.get('to') or b['from'])[:10]
    date.fromisoformat(van), date.fromisoformat(tot)
    if tot < van:
        raise ApiFout('De einddatum ligt voor de begindatum.')
    alles = _lees('capaciteit-afwezig')
    vandaag = date.today().isoformat()
    lijst = [a for a in alles.get(rid) or [] if (a.get('to') or a.get('from') or '') >= vandaag]   # verleden opruimen
    uren = float(b['hours']) if b.get('hours') not in (None, '') else None
    lijst.append({'id': uuid.uuid4().hex[:10], 'from': van, 'to': tot, 'reason': str(b.get('reason') or 'Afwezig')[:60], 'hours': uren})
    alles[rid] = lijst
    _schrijf('capaciteit-afwezig', alles)
    c.L(f"Afwezigheid vastgelegd: {van} t/m {tot} ({b.get('reason') or 'afwezig'}).")
    return {'ok': True}


@api('cap.afwezig.weg')
def cap_afwezig_weg(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    rid = str(int(b['resourceId']))
    if not _mag_beheren(c) and str((A._ik(A._at()) or {}).get('id')) != rid:   # noqa: SLF001
        raise ApiFout('Je kunt alleen je eigen afwezigheid weghalen.')
    alles = _lees('capaciteit-afwezig')
    alles[rid] = [a for a in alles.get(rid) or [] if a.get('id') != b.get('id')]
    _schrijf('capaciteit-afwezig', alles)
    return {'ok': True}


@api('cap.instelling.set')
def cap_instelling_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not _mag_beheren(c):
        raise ApiFout('Alleen de directie kan dit instellen.')
    alles = _lees('capaciteit-instellingen')
    rid = str(int(b['resourceId']))
    x = dict(alles.get(rid) or {})
    if 'ticketHours' in b:
        x['ticketHours'] = float(b['ticketHours']) if b['ticketHours'] not in (None, '') else None
    if 'exclude' in b:
        x['exclude'] = bool(b['exclude'])
    alles[rid] = x
    _schrijf('capaciteit-instellingen', alles)
    return {'ok': True}
