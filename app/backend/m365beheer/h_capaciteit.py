"""Capaciteitsplanner (v2.116.10): per medewerker per DAG wat er beschikbaar is, wat er al ligt en wat er vrij is, en
'wanneer past dit?' (zoeken + direct inplannen).

Beschikbaar per dag = contracturen / 5 (h_timesheet-instelling of UREN, anders 40) min afwezigheid (in de app ingevuld,
                      gedeeld 'capaciteit-afwezig', of 'afwezig' in de Outlook-agenda).
Al gepland per dag  = verwacht ticketwerk (mediaan van de ticketuren per week over 8 weken, ontdubbeld, max. 80% van de
                      contracturen; of een vaste instelling) naar rato van de beschikbaarheid
                    + projecttaken: restant (geschat - geboekt) verdeeld over de werkdagen van start t/m einde (niet op dagen
                      dat iemand weg is); te laat = over de komende 5 werkdagen (inhalen), geen einde = komende 10 werkdagen
                    + service calls (Autotask, met tijd) + afspraken in de Outlook-agenda (bezet, binnen 08-17).
Vrij = beschikbaar - gepland. 'Gaten' per dag = tijden zonder afspraak/service call, om een blok (bijv. op locatie) te plannen.
`zoek` vindt per medewerker de eerste plek waar X uur past (verdeeld over dagen, of als één aaneengesloten blok).
Gedeelde accounts en accounts zonder enig werk staan standaard verborgen. Een gedeeld account met een servicedeskrol per collega
wordt per rol een eigen persoon (`personen`, id 'resource:rol', naam = rolnaam).
`ophalen` haalt alles uit Autotask/Outlook (los te vervangen in de testmodus); `bereken` en `zoek` zijn puur rekenwerk.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import statistics
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
HISTORIE_WEKEN = 8
WERKDAG = (8.0, 17.0)   # gaten en agenda-afspraken binnen deze tijden (lokale tijd)
INHALEN = 5             # te late taken: restant over zoveel werkdagen
ZONDER_EINDE = 10       # taken zonder einddatum: restant over zoveel werkdagen
DAGNAAM = ('ma', 'di', 'wo', 'do', 'vr', 'za', 'zo')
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


def _lees_vers(sleutel: str) -> dict:
    """Vers lezen om de wijziging op toe te passen (audit B6): wat een collega net opsloeg gaat nooit verloren.
    Lukt vers lezen niet, dan een fout (GEDEELD) en wordt er niets geschreven."""
    w = GEDEELD.lees_raw(sleutel, 0)
    try:
        return json.loads(w or '{}')
    except ValueError:
        raise ApiFout('De gedeelde gegevens zijn nu niet te lezen; er is niets opgeslagen. Probeer het opnieuw.') from None


_schrijf_lk = threading.Lock()   # lezen-wijzigen-schrijven binnen deze app na elkaar


def _schrijf(sleutel: str, waarde: dict) -> None:
    GEDEELD.schrijf_raw(sleutel, json.dumps(waarde))   # de aanroeper heeft vers gelezen (_lees_vers)


def _r(x: float) -> float:
    return round(x * 4) / 4   # op kwartieren


def _uur(h: float) -> str:
    m = int(round(h * 60))
    return f"{m // 60:02d}:{m % 60:02d}"


# ---------------------------------------------------------------- ophalen (Autotask)
def _blokken(ids, n=400):
    ids = [i for i in dict.fromkeys(ids) if i is not None]
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


GENERIEK = re.compile(r'\b(servicedesk|service desk|helpdesk|support|algemeen|gedeeld|shared|team)\b', re.I)


def gedeelde_accounts(res: list[dict]) -> set:
    """Resource-id's (als tekst) die een gedeeld account zijn, geen persoon: meerdere Microsoft-logins gekoppeld aan dezelfde
    Autotask-resource (tabblad Autotask > Medewerkers), of een algemene naam (bijv. 'Servicedesk Medewerker'). Meerdere
    servicedeskrollen zegt niets: echte medewerkers hebben vaak Level I en Level II (gaf in v2.116.10 verborgen collega's)."""
    from . import h_autotask as A
    logins: dict = {}
    for mail, x in (A._medewerkers() or {}).items():   # noqa: SLF001
        if isinstance(x, dict) and x.get('id') is not None:
            logins.setdefault(str(x['id']), set()).add(str(mail).lower())
    return {str(r['id']) for r in res if len(logins.get(str(r['id']), ())) > 1 or GENERIEK.search(str(r.get('name') or ''))}


def personen(res: list[dict], mw: list[dict], gedeeld: set, kop: dict):
    """v2.116.14: een gedeeld account met een servicedeskrol per collega (bijv. 'Servicedesk Medewerker' met een rol op naam
    van elke collega) wordt per rol een eigen persoon in de planning: id 'resource:rol', naam = de rolnaam, mailbox (agenda en
    contracturen) = de agendakoppeling van die rol. Geeft (personen, sleutel); sleutel(resourceID, rolID) zet een Autotask-regel om
    naar de persoon (gewone resource: het id als getal; rol die niet bij een collega hoort: het resource-id, dat dan niemand is)."""
    split: dict = {}
    for m in mw:
        if m.get('shared') and str(m['id']) in gedeeld and m.get('roleId') is not None:
            split.setdefault(m['id'], []).append(m)
    uit = []
    for r in res:
        rollen = split.get(r['id'])
        if not rollen:
            uit.append({**r, 'shared': str(r['id']) in gedeeld})
            continue
        for m in rollen:
            k = f"{r['id']}:{m['roleId']}"
            uit.append({'id': k, 'name': (m.get('roleName') or m['name']).strip(), 'email': str(kop.get(k) or '').strip().lower(), 'shared': False,
                        'resourceId': r['id'], 'roleId': m['roleId'], 'via': r['name']})
    rolset = {(rid, m['roleId']) for rid, l in split.items() for m in l}

    def sleutel(rid, rol=None):
        if rid in (None, ''):
            return None
        try:
            rid = int(rid)
        except (TypeError, ValueError):
            return None
        if rid in split:
            try:
                rol = int(rol)
            except (TypeError, ValueError):
                return rid
            return f"{rid}:{rol}" if (rid, rol) in rolset else rid
        return rid
    return uit, sleutel


def _rolveld(at, ent: str, *namen) -> str | None:
    """Naam van het rolveld zoals Autotask het bij deze entiteit kent (een onbekend veld laat de hele opvraging mislukken)."""
    from .h_inventaris import velden
    v = velden(at, ent)
    return next((n for n in namen if n in v), None)


def ophalen(at, van: datetime, tot: datetime) -> dict:
    """Alle velden met 'id': alleen dan kan Autotask.query dubbele regels uit de paginering weglaten (anders 1000+ uur per week)."""
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicecall import _koppeling
    res = A.echte_resources(at)
    gedeeld = gedeelde_accounts(res)
    try:
        kop = _koppeling()
    except Exception:  # noqa: BLE001 - zonder agendakoppeling gewoon zonder mailboxen per rol
        kop = {}
    mensen, sleutel = personen(res, A.medewerkers(at), gedeeld, kop)
    rol_taak = _rolveld(at, 'Tasks', 'assignedResourceRoleID', 'assignedResourceroleID')
    rol_tijd = _rolveld(at, 'TimeEntries', 'roleID')
    rol_ticket = _rolveld(at, 'Tickets', 'assignedResourceRoleID', 'assignedResourceroleID')
    rol_call = _rolveld(at, 'ServiceCallTicketResources', 'roleID')
    klaar_taak = A._klaar(at, 'Tasks')   # noqa: SLF001
    taken = at.query('Tasks', [{'op': 'notIn', 'field': 'status', 'value': sorted(klaar_taak)}],
                     ['id', 'title', 'projectID', 'assignedResourceID', 'startDateTime', 'endDateTime', 'estimatedHours', 'status'] + ([rol_taak] if rol_taak else []), 3000, 5000)
    projecten = {p['id']: p for p in _in(at, 'Projects', [t.get('projectID') for t in taken], ['id', 'projectName', 'projectNumber', 'companyID', 'status', 'projectType'])}
    pl = at.picklists('Projects')
    sjabloon = {str(p['value']) for p in pl.get('projectType', []) if 'templ' in str(p.get('label') or '').lower()}
    klaar_proj = A._klaar(at, 'Projects')   # noqa: SLF001
    taken = [t for t in taken if (p := projecten.get(t.get('projectID'))) and str(p.get('projectType')) not in sjabloon and p.get('status') not in klaar_proj
             and not str(t.get('title') or '').startswith('(verwijderd)')]
    bedrijven = {b['id']: b.get('companyName') or '' for b in _in(at, 'Companies', [p.get('companyID') for p in projecten.values()], ['id', 'companyName'])}
    geboekt: dict = {}
    for blok in _blokken([t['id'] for t in taken]):
        for x in at.query('TimeEntries', [{'op': 'in', 'field': 'taskID', 'value': blok}], ['id', 'taskID', 'hoursWorked'], 10000, 20000):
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
            for r in at.query('ServiceCallTicketResources', [{'op': 'in', 'field': 'serviceCallTicketID', 'value': blok}],
                              ['id', 'serviceCallTicketID', 'resourceID'] + ([rol_call] if rol_call else []), 2000):
                per_call.setdefault(call_van.get(r['serviceCallTicketID']), set()).add(sleutel(r.get('resourceID'), r.get(rol_call) if rol_call else None))
    # ticketwerk per medewerker per week (laatste 8 weken)
    sinds = datetime.combine(date.today() - timedelta(weeks=HISTORIE_WEKEN), datetime.min.time()).astimezone()
    tik: dict = {}
    for x in at.query('TimeEntries', [{'op': 'gte', 'field': 'dateWorked', 'value': _z(sinds)}, {'op': 'exist', 'field': 'ticketID'}],
                      ['id', 'resourceID', 'hoursWorked', 'dateWorked', 'ticketID'] + ([rol_tijd] if rol_tijd else []), 20000, 40000):
        d = _t(x.get('dateWorked'))
        if not x.get('ticketID') or not d or not x.get('resourceID'):
            continue
        wk = (date.today() - d.astimezone().date()).days // 7
        if 0 <= wk < HISTORIE_WEKEN:
            rij = tik.setdefault(str(sleutel(x['resourceID'], x.get(rol_tijd) if rol_tijd else None)), [0.0] * HISTORIE_WEKEN)
            rij[wk] += float(x.get('hoursWorked') or 0)
    klaar_t = A._klaar(at, 'Tickets')   # noqa: SLF001
    open_t: dict = {}
    from .h_sdniveau import is_levering
    for x in at.query('Tickets', [{'op': 'notIn', 'field': 'status', 'value': sorted(klaar_t)}, {'op': 'exist', 'field': 'assignedResourceID'}],
                      ['id', 'title', 'companyID', 'assignedResourceID'] + ([rol_ticket] if rol_ticket else []), 5000, 10000):
        if is_levering(x):   # hardware en projectwerk: geen ticketwerk
            continue
        k = str(sleutel(x['assignedResourceID'], x.get(rol_ticket) if rol_ticket else None))
        open_t[k] = open_t.get(k, 0) + 1
    return {
        'resources': mensen,
        'tasks': [{'id': t['id'], 'title': t.get('title') or '', 'projectId': t.get('projectID'), 'project': (projecten.get(t.get('projectID')) or {}).get('projectName') or '',
                   'company': bedrijven.get((projecten.get(t.get('projectID')) or {}).get('companyID'), ''),
                   'assignedId': sleutel(t.get('assignedResourceID'), t.get(rol_taak) if rol_taak else None),
                   'start': t.get('startDateTime'), 'end': t.get('endDateTime'), 'estimated': t.get('estimatedHours'), 'worked': round(geboekt.get(t['id'], 0), 2)} for t in taken],
        'calls': [{'id': x['id'], 'start': x.get('startDateTime'), 'end': x.get('endDateTime'), 'text': (x.get('description') or '').split('\n')[0][:120],
                   'resources': sorted((r for r in per_call.get(x['id'], set()) if r), key=str)} for x in calls],
        'ticketWeeks': {k: [round(v, 1) for v in w] for k, w in tik.items()},
        'openTickets': {k: v for k, v in open_t.items() if k and k != 'None'},
        **agendas(mensen, van, tot),
    }


# ---------------------------------------------------------------- Outlook-agenda's (Graph, app-token van de agendakoppeling)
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


def _mailbox(r: dict, kop: dict) -> str:
    return kop.get(str(r['id'])) or r.get('email') or ''


def agendas(res: list, van: datetime, tot: datetime) -> dict:
    """Bezet/afwezig uit de Outlook-agenda per medewerker (mailbox via de agendakoppeling, anders het e-mailadres van de resource)."""
    from concurrent.futures import ThreadPoolExecutor
    from .h_servicecall import _geheim, _koppeling
    if not _geheim():
        return {'agenda': {}, 'agendaError': 'Outlook-agenda\'s tellen nog niet mee: richt e-mail en agenda in (Instellingen > E-mail en Agenda, directie).'}
    kop = _koppeling()
    mails = {str(r['id']): _mailbox(r, kop) for r in res}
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


def _intervallen(items: list, dagen: set) -> dict:
    """{dag: [(van_uur, tot_uur, item)]} binnen werktijd; hele dag via de datum (middernacht in welke tijdzone dan ook)."""
    uit: dict = {}
    for e in items:
        s, t = _t(e.get('start')), _t(e.get('end'))
        if not s or not t or t <= s:
            continue
        if e.get('allDay'):
            d, t0 = (s + timedelta(hours=12)).date(), (t + timedelta(hours=12)).date()
            while d < t0:
                if d in dagen:
                    uit.setdefault(d, []).append((WERKDAG[0], WERKDAG[1], e))
                d += timedelta(days=1)
            continue
        s, t = s.astimezone(), t.astimezone()
        d = s.date()
        while d <= t.date():
            if d in dagen:
                a = max(WERKDAG[0], (s.hour + s.minute / 60) if d == s.date() else 0)
                b = min(WERKDAG[1], (t.hour + t.minute / 60) if d == t.date() else 24)
                if b > a:
                    uit.setdefault(d, []).append((a, b, e))
            d += timedelta(days=1)
    return uit


def _samen(stukken: list) -> list:
    """Overlappende (van, tot) samenvoegen."""
    uit: list = []
    for a, b in sorted(stukken):
        if uit and a <= uit[-1][1]:
            uit[-1][1] = max(uit[-1][1], b)
        else:
            uit.append([a, b])
    return uit


def _gaten(bezet: list) -> list:
    uit, t = [], WERKDAG[0]
    for a, b in _samen(bezet):
        if a > t:
            uit.append([t, a])
        t = max(t, b)
    if t < WERKDAG[1]:
        uit.append([t, WERKDAG[1]])
    return [g for g in uit if g[1] - g[0] >= 0.25]


# ---------------------------------------------------------------- rekenen
def _taken(n: int) -> str:
    return f"{n} projecttaak" if n == 1 else f"{n} projecttaken"


def _maandag(d: date) -> date:
    return d - timedelta(days=d.weekday())


_FEEST: dict = {}


def is_werkdag(d: date) -> bool:
    """Maandag t/m vrijdag, behalve de algemeen erkende feestdagen (zelfde lijst als de SLA)."""
    if d.year not in _FEEST:
        from .h_sla import feestdagen
        _FEEST[d.year] = {x for _, x in feestdagen(d.year)}
    return d.weekday() < 5 and d not in _FEEST[d.year]


def eerste_werkdag(d: date | None = None) -> date:
    """Vandaag, of in het weekend en op een feestdag de eerste werkdag erna."""
    d = d or date.today()
    while not is_werkdag(d):
        d += timedelta(days=1)
    return d


def _werkdagen(van: date, tot: date) -> list[date]:
    uit, d = [], van
    while d <= tot:
        if is_werkdag(d):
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


def _dagtekst(d: date) -> str:
    return f"{DAGNAAM[d.weekday()]} {d:%d-%m}"


def bereken(raw: dict, weken: int, afwezig: dict, inst: dict, uren_inst: dict, vandaag: date | None = None, nu: datetime | None = None) -> dict:
    nu = nu or datetime.now().astimezone()
    vandaag = eerste_werkdag(vandaag)
    ma0 = _maandag(vandaag)
    wk = [ma0 + timedelta(weeks=i) for i in range(weken)]
    dagen = [d for d in _werkdagen(ma0, wk[-1] + timedelta(days=4)) if d >= vandaag]
    dagset = set(dagen)
    wk_van = {d: (d - ma0).days // 7 for d in dagen}
    # vandaag na werktijd telt niet meer; tijdens de dag alleen de resterende uren
    rest_vandaag = 1.0
    if vandaag == nu.date():
        h = nu.hour + nu.minute / 60
        rest_vandaag = max(0.0, min(1.0, (WERKDAG[1] - max(h, WERKDAG[0])) / (WERKDAG[1] - WERKDAG[0])))
    mensen, verborgen = [], []
    for r in raw['resources']:
        ri = inst.get(str(r['id'])) or {}
        norm, bekend = norm_voor(r.get('email'), uren_inst)
        weken_t = raw.get('ticketWeeks', {}).get(str(r['id'])) or []
        nz = [x for x in weken_t if x > 0]
        mediaan = statistics.median(nz) if nz else 0.0
        plafond = round(norm * 0.8, 1)
        per_week = float(ri['ticketHours']) if ri.get('ticketHours') not in (None, '') else min(mediaan, plafond)
        m = {'id': r['id'], 'name': r['name'], 'email': r.get('email') or '', 'norm': norm, 'normKnown': bekend, 'day': norm / 5,
             'ticketWeek': round(per_week, 1), 'ticketFixed': ri.get('ticketHours'), 'ticketCapped': not ri.get('ticketHours') and mediaan > plafond,
             'ticketHistory': weken_t, 'openTickets': raw['openTickets'].get(str(r['id']), 0), 'shared': bool(r.get('shared')),
             'days': {d: {'date': d.isoformat(), 'label': _dagtekst(d), 'cap': 0.0, 'absent': 0.0, 'tickets': 0.0, 'projects': 0.0, 'calls': 0.0, 'agenda': 0.0,
                          'tasks': [], 'items': [], 'busy': []} for d in dagen}}
        if ri.get('exclude'):
            verborgen.append({'id': r['id'], 'name': r['name'], 'reason': 'uit de planning gehaald'})
            continue
        mensen.append(m)
    per_id = {m['id']: m for m in mensen}
    # 1. afwezigheid (app + Outlook 'afwezig') en agenda-afspraken
    for m in mensen:
        dg = m['days']
        for a in afwezig.get(str(m['id'])) or []:
            try:
                a0, a1 = date.fromisoformat(a['from'][:10]), date.fromisoformat((a.get('to') or a['from'])[:10])
            except (KeyError, ValueError):
                continue
            for d in _werkdagen(max(a0, vandaag), a1):
                if d in dg:
                    x = dg[d]
                    x['absent'] = min(m['day'], x['absent'] + (float(a['hours']) if a.get('hours') else m['day']))
                    x['items'].append({'kind': 'absent', 'text': a.get('reason') or 'Afwezig', 'id': a.get('id'), 'from': a['from'][:10], 'to': (a.get('to') or a['from'])[:10]})
        for d, bl in _intervallen((raw.get('agenda') or {}).get(str(m['id'])) or [], dagset).items():
            x = dg[d]
            oof = _samen([(a, b) for a, b, e in bl if e.get('oof')])
            if oof:
                x['absent'] = min(m['day'], max(x['absent'], sum(b - a for a, b in oof)))
            for a, b, e in sorted(bl, key=lambda y: y[0]):
                if not e.get('oof'):
                    x['busy'].append((a, b))
                x['items'].append({'kind': 'oof' if e.get('oof') else 'agenda', 'text': e.get('subject') or 'Bezet',
                                   'time': 'hele dag' if e.get('allDay') else f"{_uur(a)}-{_uur(b)}", 'hours': round(b - a, 2)})
    # 2. service calls (met tijd)
    for cl in raw['calls']:
        s, e = _t(cl.get('start')), _t(cl.get('end'))
        if not s:
            continue
        e = e or s + timedelta(hours=1)
        for d, bl in _intervallen([{'start': cl['start'], 'end': _z(e)}], dagset).items():
            for rid in cl.get('resources') or []:
                m = per_id.get(rid)
                if m:
                    for a, b, _ in bl:
                        m['days'][d]['busy'].append((a, b))
                        m['days'][d]['items'].append({'kind': 'call', 'text': cl.get('text') or 'Service call', 'time': f"{_uur(a)}-{_uur(b)}", 'hours': round(b - a, 2)})
                        m['days'][d]['calls'] += b - a
    # 3. beschikbaar, agenda en ticketwerk per dag
    for m in mensen:
        for d, x in m['days'].items():
            deel = rest_vandaag if d == vandaag else 1.0
            x['cap'] = max(0.0, (m['day'] - x['absent']) * deel)
            bezet = sum(b - a for a, b in _samen(x['busy']))
            x['agenda'] = max(0.0, bezet - x['calls'])
            x['tickets'] = m['ticketWeek'] / 5 * (x['cap'] / m['day'] if m['day'] else 0)
    # 4. projecttaken
    taken_uit, zonder = [], {'estimate': [], 'end': [], 'assignee': []}
    for t in raw['tasks']:
        est = t.get('estimated')
        rest = max(0.0, float(est or 0) - float(t.get('worked') or 0)) if est not in (None, '') else None
        s, e = _t(t.get('start')), _t(t.get('end'))
        te_laat = bool(e and e.astimezone().date() < vandaag)
        if te_laat:
            reeks = dagen[:INHALEN]
        elif not e:
            reeks = [d for d in dagen if not s or d >= s.astimezone().date()][:ZONDER_EINDE]
        else:
            s_d = max(s.astimezone().date() if s else vandaag, vandaag)
            reeks = [d for d in dagen if s_d <= d <= e.astimezone().date()] or [d for d in dagen if d <= e.astimezone().date()][-1:] or dagen[:1]
        info = {**t, 'remaining': rest, 'late': te_laat, 'noEnd': not e, 'from': reeks[0].isoformat() if reeks else '', 'to': reeks[-1].isoformat() if reeks else '',
                'endDate': e.astimezone().date().isoformat() if e else ''}
        if rest is None:
            zonder['estimate'].append(info)
        if not e:
            zonder['end'].append(info)
        m = per_id.get(t.get('assignedId'))
        if not t.get('assignedId'):
            zonder['assignee'].append(info)
        elif m and rest:
            hier = [d for d in reeks if m['days'][d]['cap'] > 0] or reeks
            per_dag = rest / len(hier) if hier else 0
            for d in hier:
                x = m['days'][d]
                x['projects'] += per_dag
                x['tasks'].append({'id': t['id'], 'title': t['title'], 'project': t['project'], 'projectId': t['projectId'], 'company': t['company'], 'hours': round(per_dag, 2), 'late': te_laat})
        taken_uit.append(info)
    # 5. totalen per dag en per week
    for m in mensen:
        for x in m['days'].values():
            x['load'] = x['tickets'] + x['projects'] + x['calls'] + x['agenda']
            x['free'] = x['cap'] - x['load']
            x['gaps'] = _gaten(x['busy'])
            if x['date'] == nu.date().isoformat():   # vandaag: alleen vanaf nu (op het volgende kwartier)
                h = (int((nu.hour + nu.minute / 60) * 4) + 1) / 4
                x['gaps'] = [[max(a, h), b] for a, b in x['gaps'] if b - max(a, h) >= 0.25]
            del x['busy']
            for k in ('cap', 'absent', 'tickets', 'projects', 'calls', 'agenda', 'load', 'free'):
                x[k] = round(x[k], 2)
        m['weeks'] = []
        for i, ma in enumerate(wk):
            ds = [x for d, x in m['days'].items() if wk_van[d] == i]
            w = {k: round(sum(x[k] for x in ds), 1) for k in ('cap', 'absent', 'tickets', 'projects', 'calls', 'agenda', 'load', 'free')}
            w['daysOff'] = sum(1 for x in ds if x['cap'] <= 0)
            m['weeks'].append(w)
        m['hasWork'] = bool(m['openTickets'] or any(m['ticketHistory']) or any(x['projects'] or x['calls'] for x in m['days'].values()))
        m['days'] = list(m['days'].values())
    # gedeelde accounts en accounts zonder werk: standaard verborgen (wel op te vragen)
    for m in mensen:
        ri = inst.get(str(m['id'])) or {}
        if ri.get('include'):   # door de directie bewust in de planning gezet
            m['hidden'] = ''
        else:
            m['hidden'] = 'gedeeld account, geen persoon' if m['shared'] else '' if m['hasWork'] else 'geen open tickets, taken of geboekte tijd'
    zichtbaar = [m for m in mensen if not m['hidden']]
    # team per week en per dag (alleen zichtbare mensen)
    team = []
    for i, ma in enumerate(wk):
        cap = sum(m['weeks'][i]['cap'] for m in zichtbaar)
        load = sum(m['weeks'][i]['load'] for m in zichtbaar)
        vrij = sum(max(0.0, m['weeks'][i]['free']) for m in zichtbaar)
        team.append({'week': ma.isocalendar()[1], 'monday': ma.isoformat(), 'label': f"wk {ma.isocalendar()[1]}", 'range': f"{ma:%d-%m} t/m {ma + timedelta(days=4):%d-%m}",
                     'cap': round(cap, 1), 'load': round(load, 1), 'free': round(vrij, 1)})
    teamdag = [{'date': d.isoformat(), 'label': _dagtekst(d), 'free': round(sum(max(0.0, m['days'][j]['free']) for m in zichtbaar), 1)} for j, d in enumerate(dagen)]
    # voorstel voor niet toegewezen taken
    in_project: dict = {}
    for t in raw['tasks']:
        if t.get('assignedId'):
            in_project.setdefault(t['projectId'], set()).add(t['assignedId'])
    for info in zonder['assignee']:
        info['inProject'] = sorted(in_project.get(info['projectId'], set()))
    # signalen (kort en concreet)
    signalen = []
    for m in zichtbaar:
        over = [w for w in m['weeks'][:2] if w['free'] < -2]
        if over:
            signalen.append({'kind': 'over', 'level': 'r', 'resourceId': m['id'],
                             'text': f"{m['name']}: {abs(round(min(w['free'] for w in over)))} uur meer werk dan tijd in de komende 2 weken."})
    te_laat = [t for t in taken_uit if t['late']]
    if te_laat:
        signalen.append({'kind': 'late', 'level': 'r', 'text': f"{_taken(len(te_laat))} over de einddatum (het restant is over de komende {INHALEN} werkdagen gezet). Geef ze een nieuwe einddatum."})
    if zonder['assignee']:
        signalen.append({'kind': 'assignee', 'level': 'o', 'text': f"{_taken(len(zonder['assignee']))} zonder behandelaar: plan ze hieronder in."})
    if zonder['estimate']:
        signalen.append({'kind': 'estimate', 'level': 'o', 'text': f"{_taken(len(zonder['estimate']))} zonder geschatte uren: tellen niet mee."})
    return {'weeks': team, 'days': teamdag, 'people': mensen, 'hidden': verborgen, 'unassigned': sorted(zonder['assignee'], key=lambda t: (t['from'], -(t['remaining'] or 0))),
            'noEstimate': zonder['estimate'], 'late': te_laat, 'signals': signalen, 'assumedNorm': [m['name'] for m in zichtbaar if not m['normKnown']],
            'historyWeeks': HISTORIE_WEKEN, 'workday': list(WERKDAG), 'agendaError': raw.get('agendaError') or '', 'agendaCount': raw.get('agendaCount', 0)}


# ---------------------------------------------------------------- wanneer past het?
def zoek(calc: dict, uren: float, mode: str = 'werk', mensen: list | None = None, van: str = '', tot: str = '', min_blok: float = 0.5) -> list[dict]:
    """Per medewerker de eerste plek waar `uren` past.
    mode 'werk': verdeeld over dagen (per dag wat er vrij is, min. `min_blok`), met tijden in de gaten van de agenda.
    mode 'blok': in één keer op één dag (bijv. op locatie / service call): een gat van die lengte én genoeg vrije uren."""
    uit = []
    for m in calc['people']:
        if mensen and m['id'] not in mensen:
            continue
        if not mensen and m.get('hidden'):
            continue
        dagen = [x for x in m['days'] if (not van or x['date'] >= van)]
        if mode == 'blok':
            opties = []
            for x in dagen:
                if x['free'] + 0.01 < uren:
                    continue
                g = next((g for g in x['gaps'] if g[1] - g[0] >= uren - 0.01), None)
                if g:
                    opties.append({'date': x['date'], 'label': x['label'], 'from': _uur(g[0]), 'to': _uur(g[0] + uren), 'free': x['free']})
                if len(opties) >= 3:
                    break
            if opties:
                uit.append({'id': m['id'], 'name': m['name'], 'start': opties[0]['date'], 'end': opties[0]['date'], 'slots': opties,
                            'fits': not tot or opties[0]['date'] <= tot})
            continue
        nodig, delen = uren, []
        for x in dagen:
            if nodig <= 0.01:
                break
            kan = _r(min(x['free'], nodig))
            if kan < min(min_blok, nodig) - 0.01:
                continue
            blokken, over = [], kan
            for a, b in x['gaps']:   # tijden: in de vrije stukken van de agenda
                if over <= 0.01:
                    break
                n = min(b - a, over)
                blokken.append([_uur(a), _uur(a + n)])
                over -= n
            delen.append({'date': x['date'], 'label': x['label'], 'hours': kan, 'blocks': blokken})
            nodig -= kan
        if nodig > 0.01:
            uit.append({'id': m['id'], 'name': m['name'], 'start': delen[0]['date'] if delen else '', 'end': '', 'parts': delen, 'fits': False,
                        'short': round(nodig, 2)})
            continue
        uit.append({'id': m['id'], 'name': m['name'], 'start': delen[0]['date'], 'end': delen[-1]['date'], 'parts': delen,
                    'fits': not tot or delen[-1]['date'] <= tot})
    uit.sort(key=lambda o: (not o['fits'], not o.get('end'), o.get('end') or '9999', o.get('start') or '9999', o['name']))
    return uit


# ---------------------------------------------------------------- acties
def _pid(x):
    """Persoon-id uit de interface: getal (resource) of 'resource:rol' (collega op een gedeeld account)."""
    s = str(x).strip()
    if ':' in s:
        a, b = s.split(':', 1)
        return f"{int(a)}:{int(b)}"
    return int(s)


def _ik_id(at):
    """Mijn persoon-id in de planner (op een gedeeld account: mijn rol)."""
    from . import h_autotask as A
    ik = A._ik(at) or {}   # noqa: SLF001
    if ik.get('shared') and ik.get('role') and ik.get('id') is not None:
        return f"{ik['id']}:{ik['role']}"
    return ik.get('id')


def _mag_beheren(c: Ctx) -> bool:
    from .rechten import is_beheerder, is_directie
    return is_directie(c.staat) or is_beheerder(c.staat)


def _rekenen(c: Ctx, weken: int, vers: bool = False) -> tuple[dict, float]:
    from . import h_autotask as A
    from .h_timesheet import _uren
    at = A._at()   # noqa: SLF001
    begin = time.time()
    with _lk:
        item = _CACHE.get(weken)
    if not item or vers or time.time() - item[0] > 600:
        van = datetime.combine(_maandag(eerste_werkdag()), datetime.min.time()).astimezone()
        raw = ophalen(at, van, van + timedelta(weeks=weken))
        with _lk:
            _CACHE[weken] = (time.time(), raw)
        item = _CACHE[weken]
        log.info('Capaciteitsplanner opgehaald in %.1f s (%d taken, %d service calls, %d agenda\'s)', time.time() - begin, len(raw['tasks']), len(raw['calls']), raw.get('agendaCount', 0))
    return bereken(item[1], weken, _lees('capaciteit-afwezig'), _lees('capaciteit-instellingen'), _uren()), item[0]


@api('cap.overzicht')
def cap_overzicht(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    weken = max(2, min(12, int(b.get('weeks') or 6)))
    uit, t = _rekenen(c, weken, bool(b.get('fresh')))
    try:
        uit['me'] = _ik_id(A._at())   # noqa: SLF001
    except ApiFout:
        uit['me'] = None
    uit['canManage'] = _mag_beheren(c)
    uit['at'] = datetime.fromtimestamp(t).strftime('%H:%M')
    return uit


@api('cap.zoek')
def cap_zoek(c: Ctx, b: dict) -> dict:
    """{hours, mode werk|blok, people[], from, until, weeks}: wie kan het wanneer doen."""
    _zet_auth(c)
    uren = float(b.get('hours') or 0)
    if uren <= 0 or uren > 400:
        raise ApiFout('Vul in hoeveel uur het werk kost.')
    weken = max(2, min(12, int(b.get('weeks') or 6)))
    calc, _ = _rekenen(c, weken)
    mode = 'blok' if b.get('mode') == 'blok' else 'werk'
    if mode == 'blok' and uren > WERKDAG[1] - WERKDAG[0]:
        raise ApiFout('Een aaneengesloten blok kan maximaal een werkdag zijn.')
    mensen = [_pid(x) for x in b.get('people') or []]
    return {'options': zoek(calc, uren, mode, mensen, str(b.get('from') or '')[:10], str(b.get('until') or '')[:10]), 'mode': mode, 'hours': uren,
            'lastDay': calc['days'][-1]['date'] if calc['days'] else ''}


@api('cap.reserveer')
def cap_reserveer(c: Ctx, b: dict) -> dict:
    """Tijd vastzetten in de Outlook-agenda van de medewerker: {resourceId, subject, blocks: [{date, from, to}], note}.
    Categorie 'Capaciteit' (telt daarna als bezet in de planner)."""
    from . import h_autotask as A
    from .h_servicecall import _graph, _koppeling
    _zet_auth(c)
    rid = _pid(b['resourceId'])
    at = A._at()   # noqa: SLF001
    if isinstance(rid, str):   # collega op een gedeeld account: de mailbox van zijn rol (Instellingen > Agenda)
        m = next((x for x in A.medewerkers(at) if x['key'] == rid), None)
        r = {'id': rid, 'name': (m or {}).get('roleName') or (m or {}).get('name') or rid, 'email': ''}
    else:
        r = next((x for x in A.echte_resources(at) if x['id'] == rid), None)
    if not r:
        raise ApiFout('Medewerker niet gevonden in Autotask.')
    mail = _mailbox(r, _koppeling())
    if not mail:
        raise ApiFout(f"Geen mailbox bekend voor {r['name']} (Instellingen > Agenda).")
    onderwerp = str(b.get('subject') or '').strip()[:200]
    if not onderwerp:
        raise ApiFout('Geef aan waarvoor de tijd is.')
    ik = A._ik(at)   # noqa: SLF001
    tijden = []
    for x in b.get('blocks') or []:   # eerst alles nakijken, dan pas in de agenda zetten
        try:
            s = datetime.fromisoformat(f"{str(x['date'])[:10]}T{x['from']}").astimezone()
            e = datetime.fromisoformat(f"{str(x['date'])[:10]}T{x['to']}").astimezone()
        except (KeyError, TypeError, ValueError):
            raise ApiFout('Een van de tijden klopt niet. Kies de tijden opnieuw.') from None
        if e > s:
            tijden.append((s, e))
    gemaakt, fout = 0, ''
    for s, e in tijden:
        try:
            _graph('POST', f'/users/{mail}/events', {
                'subject': onderwerp, 'showAs': 'busy', 'categories': ['Capaciteit'], 'isReminderOn': False,
                'body': {'contentType': 'text', 'content': f"Ingepland via de capaciteitsplanner door {ik.get('name')}.\n{b.get('note') or ''}".strip()},
                'start': {'dateTime': s.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'},
                'end': {'dateTime': e.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'}})
        except ApiFout as f:
            if not gemaakt:
                raise
            fout = f'{gemaakt} van de {len(tijden)} blokken staan in de agenda, daarna ging het mis ({str(f)[:160]}). Zet alleen de rest nog vast.'
            break
        gemaakt += 1
    if not gemaakt:
        raise ApiFout('Geen tijden om vast te zetten.')
    with _lk:
        _CACHE.clear()   # volgende keer de agenda opnieuw lezen
    c.L(f"Ingepland in de agenda van {r['name']}: {onderwerp} ({gemaakt} blok(ken)).")
    return {'ok': not fout, 'blocks': gemaakt, 'error': fout}


@api('cap.afwezig.set')
def cap_afwezig_set(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    rid = str(_pid(b['resourceId']))
    if not _mag_beheren(c) and str(_ik_id(A._at())) != rid:   # noqa: SLF001
        raise ApiFout('Je kunt alleen je eigen afwezigheid invullen (de directie kan dat voor iedereen).')
    van = str(b['from'])[:10]
    tot = str(b.get('to') or b['from'])[:10]
    date.fromisoformat(van), date.fromisoformat(tot)
    if tot < van:
        raise ApiFout('De einddatum ligt voor de begindatum.')
    vandaag = date.today().isoformat()
    uren = float(b['hours']) if b.get('hours') not in (None, '') else None
    with _schrijf_lk:
        alles = _lees_vers('capaciteit-afwezig')
        lijst = [a for a in alles.get(rid) or [] if (a.get('to') or a.get('from') or '') >= vandaag]   # verleden opruimen
        lijst.append({'id': uuid.uuid4().hex[:10], 'from': van, 'to': tot, 'reason': str(b.get('reason') or 'Afwezig')[:60], 'hours': uren})
        alles[rid] = lijst
        _schrijf('capaciteit-afwezig', alles)
    c.L(f"Afwezigheid vastgelegd: {van} t/m {tot} ({b.get('reason') or 'afwezig'}).")
    return {'ok': True}


@api('cap.afwezig.weg')
def cap_afwezig_weg(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    rid = str(_pid(b['resourceId']))
    if not _mag_beheren(c) and str(_ik_id(A._at())) != rid:   # noqa: SLF001
        raise ApiFout('Je kunt alleen je eigen afwezigheid weghalen.')
    with _schrijf_lk:
        alles = _lees_vers('capaciteit-afwezig')
        alles[rid] = [a for a in alles.get(rid) or [] if a.get('id') != b.get('id')]
        _schrijf('capaciteit-afwezig', alles)
    return {'ok': True}


@api('cap.instelling.set')
def cap_instelling_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not _mag_beheren(c):
        raise ApiFout('Alleen de directie kan dit instellen.')
    rid = str(_pid(b['resourceId']))
    with _schrijf_lk:
        alles = _lees_vers('capaciteit-instellingen')
        x = dict(alles.get(rid) or {})
        if 'ticketHours' in b:
            x['ticketHours'] = float(b['ticketHours']) if b['ticketHours'] not in (None, '') else None
        if 'exclude' in b:
            x['exclude'] = bool(b['exclude'])
            if x['exclude']:
                x['include'] = False
        if 'include' in b:
            x['include'] = bool(b['include'])
            if x['include']:
                x['exclude'] = False
        alles[rid] = x
        _schrijf('capaciteit-instellingen', alles)
    return {'ok': True}
