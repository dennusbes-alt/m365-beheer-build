"""Schermaccount (v2.129.0): een login met alleen een dashboard voor op de tv in de zaak (tv.data).

- Alleen lezen, via de gedeelde Autotask-koppeling: het account heeft zelf geen Autotask-medewerker, geen GDAP en geen licentie nodig.
- Er lopen klanten langs: nooit klantnamen, onderwerpen, contactpersonen of bedragen, en geen alarmkleuren. Wel alles wat het team nodig
  heeft: drukte, wachtrij (alleen ticketnummers), wie waarmee bezig is, de planning van vandaag, trend, service en back-ups.
- Antwoordt direct met de laatst bekende stand; bijwerken gebeurt op de achtergrond (VERS per onderdeel).
"""
from __future__ import annotations

import logging
import re
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone

from .clients import achtergrond_fn
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
VERS = {'nu': 60, 'trend': 900, 'planning': 240}
DAGEN = 10                          # werkdagen in de trend
_STAND: dict = {}                   # onderdeel -> (tijd, gegevens)
_BEZIG: set = set()
_FOUT: dict = {}
_lock = threading.Lock()
VELDEN = ['id', 'ticketNumber', 'title', 'createDate', 'completedDate', 'status', 'queueID', 'assignedResourceID', 'assignedResourceRoleID',
          'completedByResourceID', 'firstResponseDateTime', 'serviceLevelAgreementHasBeenMet', 'dueDateTime', 'priority', 'ticketType']


def _middernacht(d: datetime | None = None) -> datetime:
    return (d or datetime.now().astimezone()).astimezone().replace(hour=0, minute=0, second=0, microsecond=0)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _tijd(s) -> datetime | None:
    from .h_servicedesk import _tijd as t
    return t(s)


def _teller(naam: str) -> str:
    """Autotask-prioriteit in gewoon Nederlands, zonder 'Critical' op een scherm in de zaak."""
    n = naam.lower()
    return 'met voorrang' if re.search(r'crit|high|hoog|urgent', n) else 'kan gepland' if re.search(r'low|laag', n) else 'normaal'


# ---------------------------------------------------------------- ophalen (los van het rekenen; de testmodus vervangt alleen dit)
def ophalen_tickets(van: datetime, open_ook: bool) -> dict:
    from . import h_autotask as A
    from .h_sdniveau import inrichting, is_levering
    at = A._at()
    sinds = lambda veld: [{'op': 'gte', 'field': veld, 'value': _iso(van)}]  # noqa: E731
    klaar = {str(k) for k in A._klaar(at, 'Tickets')}
    uit = {'nieuw': at.query('Tickets', sinds('createDate'), VELDEN, 5000, 5000), 'af': at.query('Tickets', sinds('completedDate'), VELDEN, 5000, 5000), 'open': []}
    if open_ook:
        uit['open'] = at.query('Tickets', [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], VELDEN, 3000, 3000)
    uit = {k: [t for t in v if not is_levering(t)] for k, v in uit.items()}
    pl = at.picklists('Tickets')
    lab = lambda veld: {str(p['value']): p.get('label') or '' for p in pl.get(veld, [])}  # noqa: E731
    i = inrichting()
    return {**uit, 'status': lab('status'), 'priority': lab('priority'), 'type': lab('ticketType'), 'monQueue': i.get('monQueue'), 'mensen': _mensen(at)}


def _mensen(at) -> dict:
    """sleutel ('12' of '12:34' bij een gedeelde resource met een rol per collega) -> naam zoals op het scherm."""
    from . import h_autotask as A
    return {m['key']: (m.get('roleName') if m.get('shared') else m['name']) or m['name'] for m in A.medewerkers(at)}


def ophalen_planning() -> list[dict]:
    from . import h_autotask as A
    at = A._at()
    van = _middernacht()
    calls = at.query('ServiceCalls', [{'op': 'gte', 'field': 'startDateTime', 'value': _iso(van)}, {'op': 'lt', 'field': 'startDateTime', 'value': _iso(van + timedelta(days=1))}],
                     ['id', 'startDateTime', 'endDateTime', 'isComplete'], 300)
    if not calls:
        return []
    sct = at.query('ServiceCallTickets', [{'op': 'in', 'field': 'serviceCallID', 'value': [x['id'] for x in calls][:200]}], ['id', 'serviceCallID', 'ticketID'], 500)
    res = at.query('ServiceCallTicketResources', [{'op': 'in', 'field': 'serviceCallTicketID', 'value': [x['id'] for x in sct][:200]}],
                   ['serviceCallTicketID', 'resourceID', 'roleID'], 500) if sct else []
    from .h_management import _in
    nr = {x['id']: x.get('ticketNumber') or '' for x in _in(at, 'Tickets', {x.get('ticketID') for x in sct} - {None}, ['id', 'ticketNumber'])}
    mensen = _mensen(at)
    uit = []
    for cl in calls:
        mijn = [s for s in sct if s.get('serviceCallID') == cl['id']]
        wie = sorted({mensen.get(f"{r.get('resourceID')}:{r.get('roleID')}") or mensen.get(str(r.get('resourceID'))) or '' for r in res if r.get('serviceCallTicketID') in {s['id'] for s in mijn}} - {''})
        uit.append({'start': cl.get('startDateTime'), 'end': cl.get('endDateTime'), 'done': bool(cl.get('isComplete')), 'who': wie,
                    'number': next((nr[s['ticketID']] for s in mijn if nr.get(s.get('ticketID'))), '')})
    return uit


# ---------------------------------------------------------------- rekenen
def _wie(t: dict, mensen: dict, af: bool = False) -> str:
    rid, rol = t.get('assignedResourceID'), t.get('assignedResourceRoleID')
    if af and t.get('completedByResourceID') and t['completedByResourceID'] != rid:
        rid, rol = t['completedByResourceID'], None
    return mensen.get(f'{rid}:{rol}') or mensen.get(str(rid)) or '' if rid else ''


def reken_nu(r: dict) -> dict:
    nu = datetime.now(timezone.utc)
    mon = r.get('monQueue')
    alert = lambda t: bool(mon) and t.get('queueID') == mon  # noqa: E731
    st = lambda t: r['status'].get(str(t.get('status')), '')  # noqa: E731
    open_ = [t for t in r['open'] if not alert(t)]
    wacht = [t for t in open_ if re.search(r'wait|wacht|hold', st(t), re.I)]
    actief = [t for t in open_ if t not in wacht]
    vrij = sorted([t for t in actief if not t.get('assignedResourceID')], key=lambda t: (0 if _teller(r['priority'].get(str(t.get('priority')), '')) == 'met voorrang' else 1, str(t.get('createDate') or '')))
    einde = _middernacht() + timedelta(days=1)
    vandaag = [t for t in actief if (d := _tijd(t.get('dueDateTime'))) and d < einde]
    af = [t for t in r['af'] if not alert(t)]
    team: dict = {}

    def p(naam):
        return team.setdefault(naam, {'name': naam, 'open': 0, 'busy': 0, 'waiting': 0, 'done': 0})
    for t in open_:
        if naam := _wie(t, r['mensen']):
            x = p(naam)
            x['open'] += 1
            x['waiting'] += t in wacht
            x['busy'] += bool(re.search(r'progress|behandeling|bezig', st(t), re.I))
    for t in af:
        if naam := _wie(t, r['mensen'], True):
            p(naam)['done'] += 1
    rij = []
    for t in vrij[:8]:
        d = _tijd(t.get('createDate'))
        rij.append({'number': t.get('ticketNumber') or '', 'prio': _teller(r['priority'].get(str(t.get('priority')), '')), 'kind': _soort(r['type'].get(str(t.get('ticketType')), '')),
                    'minutes': int((nu - d).total_seconds() // 60) if d else None})
    return {'open': len(open_), 'active': len(actief), 'waiting': len(wacht), 'free': len(vrij), 'today': len(vandaag),
            'created': sum(1 for t in r['nieuw'] if not alert(t)), 'resolved': len(af), 'queue': rij,
            'team': sorted(team.values(), key=lambda x: (-x['done'], -x['open'], x['name'].lower()))[:12],
            'monitoring': {'open': sum(1 for t in r['open'] if alert(t)), 'resolved': sum(1 for t in r['af'] if alert(t))}}


def _soort(label: str) -> str:
    n = label.lower()
    return 'wijziging' if 'change' in n or 'wijzig' in n else 'aanvraag' if 'service' in n or 'verzoek' in n or 'request' in n else 'vraag of storing'


def _werkdagen(n: int) -> list:
    d, uit = _middernacht(), []
    while len(uit) < n:
        if d.weekday() < 5:
            uit.append(d)
        d = _middernacht(d - timedelta(hours=12))
    return uit[::-1]


def reken_trend(r: dict) -> dict:
    mon = r.get('monQueue')
    nieuw = [t for t in r['nieuw'] if not mon or t.get('queueID') != mon]
    af = [t for t in r['af'] if not mon or t.get('queueID') != mon]
    dag = lambda s: (d.astimezone().date() if (d := _tijd(s)) else None)  # noqa: E731
    DAG = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo']
    dagen = [{'label': f'{DAG[d.weekday()]} {d.day}', 'created': sum(1 for t in nieuw if dag(t.get('createDate')) == d.date()),
              'resolved': sum(1 for t in af if dag(t.get('completedDate')) == d.date())} for d in _werkdagen(DAGEN)]

    def uren(t, a, b):
        x, y = _tijd(t.get(a)), _tijd(t.get(b))
        return (y - x).total_seconds() / 3600 if x and y and y >= x else None
    reactie = [u for t in nieuw if (u := uren(t, 'createDate', 'firstResponseDateTime')) is not None]
    op = [u for t in af if (u := uren(t, 'createDate', 'completedDate')) is not None]
    sla = [bool(t['serviceLevelAgreementHasBeenMet']) for t in af if t.get('serviceLevelAgreementHasBeenMet') is not None]
    ma = _middernacht() - timedelta(days=datetime.now().weekday())
    return {'days': dagen, 'responseMin': round(statistics.median(reactie) * 60) if reactie else None, 'sameDayPct': round(100 * sum(1 for u in op if u <= 24) / len(op)) if op else None,
            'slaPct': round(100 * sum(sla) / len(sla)) if sla else None, 'weekResolved': sum(1 for t in af if (d := _tijd(t.get('completedDate'))) and d >= ma)}


def reken_planning(calls: list[dict]) -> dict:
    nu = datetime.now(timezone.utc)
    uit = []
    for x in calls:
        a, b = _tijd(x['start']), _tijd(x['end'])
        if a:
            uit.append({'from': a.astimezone().strftime('%H:%M'), 'to': b.astimezone().strftime('%H:%M') if b else '', 'who': ', '.join(x['who']), 'number': x['number'],
                        'state': 'klaar' if x['done'] or (b and b < nu) else 'nu' if a <= nu else 'straks', '_s': a})
    uit.sort(key=lambda x: x.pop('_s'))
    return {'calls': uit}


def _backup(c: Ctx) -> dict | None:
    try:
        d = API['bk.overzicht'](c, {})
        tel = {'ok': 0, 'all': 0}
        for k in d.get('customers') or []:
            for s, n in (k.get('counts') or {}).items():
                if s in ('ok', 'warn', 'err'):
                    tel['all'] += n
                    tel['ok'] += n if s == 'ok' else 0
        return {**tel, 'at': d.get('at') or ''} if tel['all'] else None
    except Exception as e:  # noqa: BLE001 - het scherm gaat altijd door
        log.info('Schermdashboard, back-up: %s', e)
        return None


HALEN = {'nu': lambda: reken_nu(ophalen_tickets(_middernacht(), True)), 'trend': lambda: reken_trend(ophalen_tickets(_werkdagen(DAGEN)[0], False)),
         'planning': lambda: reken_planning(ophalen_planning())}


def _ververs(deel: str) -> None:
    with _lock:
        if deel in _BEZIG or time.time() - _STAND.get(deel, (0, None))[0] < VERS[deel] or time.time() - _FOUT.get(deel, (0, ''))[0] < 30:
            return
        _BEZIG.add(deel)

    def run():
        try:
            d = HALEN[deel]()
            _STAND[deel] = (time.time(), d)
            _FOUT.pop(deel, None)
        except Exception as e:  # noqa: BLE001
            _FOUT[deel] = (time.time(), str(e)[:300])
            log.info('Schermdashboard, %s: %s', deel, str(e)[:300])
        finally:
            _BEZIG.discard(deel)
    threading.Thread(target=achtergrond_fn(run), daemon=True, name=f'tv-{deel}').start()


@api('tv.data')
def tv_data(c: Ctx, b: dict) -> dict:
    """Alles voor het scherm in een keer: de laatst bekende stand, verversen loopt op de achtergrond."""
    from . import __version__
    from .auth import AANMELD_TEKST
    _zet_auth(c)
    for d in VERS:
        _ververs(d)
    fouten = [x[1] for x in _FOUT.values()]
    vers = _STAND.get('nu', (0, None))[0]
    return {**{k: _STAND.get(k, (0, None))[1] for k in VERS}, 'backup': _backup(c), 'at': datetime.fromtimestamp(vers).strftime('%H:%M') if vers else '',
            'age': int(time.time() - vers) if vers else None, 'problem': fouten[0] if fouten else '', 'relogin': any(AANMELD_TEKST in f for f in fouten),
            'version': __version__}


def vergeet() -> None:
    _STAND.clear()
    _FOUT.clear()
