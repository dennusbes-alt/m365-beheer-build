"""Tijdgoedkeuring per week (Servicedesk > Timesheet en Tijd goedkeuren).

Werkwijze Justdata: een medewerker boekt zijn tijd, dient de week in en een vaste goedkeurder keurt de week goed of af.
Pas daarna mag de tijd verder: Approve & Post in Autotask (en de Facturatie in de app keurt alleen goedgekeurde uren goed).
Wie wie goedkeurt staat in de inrichting (gedeeld 'tijd-goedkeurders', alleen Autotask-resource-id's, geen namen in de code):
- `default`: de goedkeurder voor iedereen (bij Justdata de directeur-eigenaar die de servicedesk leidt);
- `rules`: uitzonderingen {resourceId: goedkeurder} (bijv. de directeur keurt een paar collega's en de standaard-goedkeurder zelf);
- `free`: wie geen goedkeuring nodig heeft (de directeur).

Autotask heeft GEEN API om een timesheet in te dienen of goed te keuren (alleen in het scherm Timesheets). De goedkeuring staat
daarom in de app (gedeeld 'tijd-goedkeuring'); de app blokkeert wijzigen van ingediende/goedgekeurde weken, en Approve & Post
(Billing Approval) gebeurt pas op goedgekeurde weken. Regels die in Autotask al 'Approved & Posted' zijn (BillingItem of
billingApprovalDateTime) zijn nergens meer te wijzigen: de app toont ze met een slotje en legt uit waarom.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
# Keuze Justdata (02-12-2026): indienen en goedkeuren gebeurt in Autotask zelf (Timesheets). De app vergrendelt dan niets en houdt
# Facturatie niet tegen (Autotask kan niet laten zien of een timesheet is ingediend of goedgekeurd: geen API, geen veld op TimeEntries).
# De app herinnert, toont de uren per week en opent Autotask. Schoon begin: weken voor 'since' tellen nergens mee.
AUTOTASK_LEIDEND = True
_lock = threading.Lock()
STATUS = {'concept': 'Nog niet ingediend', 'ingediend': 'Ingediend, wacht op goedkeuring', 'goedgekeurd': 'Goedgekeurd', 'afgekeurd': 'Afgekeurd: aanpassen en opnieuw indienen',
          'vrij': 'Geen goedkeuring nodig'}


# ---------------------------------------------------------------- weken
def week_van(d) -> str:
    """'JJJJ-Www' (ISO-week) van een datum, datetime of ISO-tekst."""
    if isinstance(d, str):
        d = datetime.fromisoformat(d.replace('Z', '+00:00'))
    if isinstance(d, datetime):
        d = (d if d.tzinfo is None else d.astimezone()).date()
    j, w, _ = d.isocalendar()
    return f'{j}-W{w:02d}'


def week_grenzen(week: str) -> tuple[datetime, datetime]:
    """Maandag 00:00 (lokale tijd) t/m de maandag erna, als tijdzone-bewuste datetimes."""
    j, w = int(week[:4]), int(week[6:8])
    ma = date.fromisocalendar(j, w, 1)
    van = datetime(ma.year, ma.month, ma.day).astimezone()
    return van, van + timedelta(days=7)


def _week_ok(week: str) -> str:
    w = str(week or '')
    if len(w) != 8 or w[4:6] != '-W' or not w[:4].isdigit() or not w[6:].isdigit():
        raise ApiFout('Onbekende week.')
    return w


# ---------------------------------------------------------------- opslag
def instellingen() -> dict:
    w = GEDEELD.lees_raw('tijd-goedkeurders', 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'default': d.get('default'), 'rules': {str(k): v for k, v in (d.get('rules') or {}).items()}, 'free': [int(x) for x in d.get('free') or []],
            'since': d.get('since') or '',   # eerste week met tijdgoedkeuring: eerdere weken tellen nooit als 'niet ingediend'
            'hidden': [int(x) for x in d.get('hidden') or []]}   # niet in het urenoverzicht (bijv. een gedeelde servicedesk-resource)


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('tijd-goedkeuring', 0 if vers else 20)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    d.setdefault('weeks', {})
    return d


def _bewaar(d: dict) -> None:
    grens = week_van(datetime.now() - timedelta(days=400))
    d['weeks'] = {k: v for k, v in d['weeks'].items() if k.split('@')[1] >= grens}
    GEDEELD.schrijf_raw('tijd-goedkeuring', json.dumps(d))


def goedkeurder_van(rid) -> int | None:
    """Autotask-resource die de tijd van rid goedkeurt; None = geen goedkeuring nodig of nog niet ingericht."""
    i = instellingen()
    if rid is None or int(rid) in i['free']:
        return None
    g = i['rules'].get(str(int(rid)), i['default'])
    return int(g) if g not in (None, '') else None


def ingericht() -> bool:
    i = instellingen()
    return bool(i['default'] or i['rules'])


def status(rid, week: str) -> str:
    if rid is None:
        return 'concept'
    if int(rid) in instellingen()['free']:
        return 'vrij'
    w = _stand()['weeks'].get(f'{int(rid)}@{week}')
    return (w or {}).get('status') or 'concept'


def slot(rid, datum) -> str:
    """Lege tekst = mag gewijzigd worden; anders de reden waarom niet (week ingediend of goedgekeurd)."""
    if AUTOTASK_LEIDEND or rid is None or not datum or not ingericht():
        return ''
    wk = week_van(datum)
    s = status(rid, wk)
    if s == 'ingediend':
        return f'Week {int(wk[6:])} is ingediend ter goedkeuring. Trek de week in (Timesheet) om nog iets te wijzigen.'
    if s == 'goedgekeurd':
        return f'Week {int(wk[6:])} is al goedgekeurd. Vraag de goedkeurder de week af te keuren als er iets moet worden aangepast.'
    return ''


def eis_open(rid, datum) -> None:
    r = slot(rid, datum)
    if r:
        raise ApiFout(r)


def goedgekeurd(rid, datum) -> bool:
    """Voor Facturatie / Approve & Post: tijd mag verder als de week is goedgekeurd of de medewerker geen goedkeuring nodig heeft.
    Zolang de goedkeuring niet is ingericht, blijft alles zoals het was (True)."""
    if AUTOTASK_LEIDEND or not ingericht() or rid is None or not datum:
        return True
    wk = week_van(datum)
    if wk < (instellingen()['since'] or ''):   # schoon begin: oudere weken tellen niet
        return True
    return status(rid, wk) in ('goedgekeurd', 'vrij')


def geboekt(at, ids) -> set:
    """Tijdregels die in Autotask al 'Approved & Posted' zijn (er is een BillingItem): die zijn niet meer te wijzigen of te verwijderen."""
    ids = [int(i) for i in ids if str(i).isdigit()]
    uit: set = set()
    for i in range(0, len(ids), 400):
        try:
            r = at.query('BillingItems', [{'op': 'in', 'field': 'timeEntryID', 'value': ids[i:i + 400]}], ['timeEntryID'], 5000)
            uit |= {x['timeEntryID'] for x in r if x.get('timeEntryID')}
        except ApiFout as e:
            log.info('BillingItems (geboekte tijd): %s', str(e)[:160])
    return uit


POSTED = ('Deze tijdregel is in Autotask al goedgekeurd en geboekt (Approved & Posted) en kan daardoor niet meer worden gewijzigd of verwijderd. '
          'Moet hij toch anders, laat de directie hem in Autotask terugzetten (Contracts > Approve and Post > Posted Items > Unpost) of boek een correctieregel.')


def eis_niet_geboekt(at, x: dict) -> None:
    """Voor wijzigen/verwijderen: duidelijke melding in plaats van de Autotask-fout 'may not be edited if already Approved & Posted'."""
    if x.get('billingApprovalDateTime') or (x.get('id') and geboekt(at, [x['id']])):
        raise ApiFout(POSTED)


# ---------------------------------------------------------------- weekoverzicht
def _week_regels(at, rid: int, week: str, rol=None) -> list[dict]:
    """Tijdregels van een medewerker in een week. Bij een gedeelde resource (bijv. 'Servicedesk' met een rol per collega):
    rol = alleen die collega; rol 'overig' = de regels met een rol die bij geen collega hoort."""
    from .h_timesheet import ophalen
    van, tot = week_grenzen(week)
    ik = {'id': rid, 'shared': True, 'role': int(rol)} if rol not in (None, '', 'overig') else {'id': rid}
    regels = ophalen(at, ik, van.astimezone(timezone.utc), tot.astimezone(timezone.utc))
    if rol == 'overig':
        eigen = {m['roleId'] for m in _gedeeld(at).get(rid, [])}
        regels = [e for e in regels if e.get('roleId') not in eigen]
    return regels


LANG = 10   # uur: een tijdregel die zo lang is, is verdacht


def _gedeeld(at) -> dict:
    """Gedeelde resources: {resourceId: [rol-rijen uit medewerkers()]} (een rol per collega)."""
    from .h_autotask import medewerkers
    uit: dict = {}
    for m in medewerkers(at):
        if m.get('shared'):
            uit.setdefault(m['id'], []).append(m)
    return uit


def _samenvatting(regels: list[dict], week: str) -> dict:
    van, _ = week_grenzen(week)
    dagen = [0.0] * 7
    for e in regels:
        d = (datetime.fromisoformat(e['start'].replace('Z', '+00:00')).astimezone().date() - van.date()).days
        if 0 <= d < 7:
            dagen[d] += e['hours']
    return {'hours': round(sum(dagen), 2), 'days': [round(x, 2) for x in dagen], 'count': len(regels)}


def _namen(at) -> dict:
    from .h_autotask import echte_resources
    return {r['id']: r for r in echte_resources(at)}


@api('tg.mijn')
def tg_mijn(c: Ctx, b: dict) -> dict:
    """{week?}: status van mijn week, wie hem goedkeurt en de laatste weken die nog openstaan."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    week = _week_ok(b.get('week') or week_van(datetime.now()))
    st = _stand(bool(b.get('fresh')))
    w = st['weeks'].get(f"{ik['id']}@{week}") or {}
    g = goedkeurder_van(ik['id'])
    namen = _namen(at) if g else {}
    s = status(ik['id'], week)
    open_ = []   # vorige weken die nog niet zijn ingediend of zijn afgekeurd (laatste 6 weken)
    if ingericht() and s != 'vrij':
        for n in range(1, 7):
            wk = week_van(datetime.now() - timedelta(weeks=n))
            if wk < instellingen()['since']:
                break
            sw = status(ik['id'], wk)
            if sw in ('concept', 'afgekeurd'):
                open_.append({'week': wk, 'status': sw})
    if AUTOTASK_LEIDEND:
        regels = _week_regels(at, ik['id'], week)
        return {'week': week, 'mode': 'autotask', 'setup': ingericht(), 'needsApproval': bool(g), 'approver': (namen.get(g) or {}).get('name') or '' if g else '',
                **_samenvatting(regels, week), 'autotaskUrl': getattr(at, 'web', '') or ''}
    return {'week': week, 'status': s, 'label': STATUS[s], 'setup': ingericht(), 'approver': (namen.get(g) or {}).get('name') or '' if g else '',
            'needsApproval': bool(g), 'submittedAt': w.get('submittedAt'), 'approvedBy': w.get('approvedBy'), 'approvedAt': w.get('approvedAt'),
            'reason': w.get('reason') or '', 'hours': w.get('hours'), 'openWeeks': open_}


@api('tg.indienen')
def tg_indienen(c: Ctx, b: dict) -> dict:
    """{week}: mijn week indienen ter goedkeuring (ook opnieuw na afkeuren). Daarna kan ik de tijd in die week niet meer wijzigen."""
    from . import h_autotask as A
    _zet_auth(c)
    week = _week_ok(b.get('week'))
    at = A._at()
    ik = A._ik(at)
    g = goedkeurder_van(ik['id'])
    if not ingericht():
        raise ApiFout('Tijdgoedkeuring is nog niet ingericht (Instellingen > Tijdgoedkeuring).')
    if not g:
        raise ApiFout('Jouw tijd hoeft niet te worden goedgekeurd.')
    if week > week_van(datetime.now()):
        raise ApiFout('Een week in de toekomst kun je nog niet indienen.')
    regels = _week_regels(at, ik['id'], week)
    sv = _samenvatting(regels, week)
    with _lock:
        st = _stand(True)
        sl = f"{ik['id']}@{week}"
        if (st['weeks'].get(sl) or {}).get('status') == 'goedgekeurd':
            raise ApiFout('Deze week is al goedgekeurd.')
        st['weeks'][sl] = {'status': 'ingediend', 'name': ik['name'], 'submittedAt': datetime.now().strftime('%Y-%m-%d %H:%M'), 'approver': g,
                           'hours': sv['hours'], 'ids': sorted(e['id'] for e in regels)}
        _bewaar(st)
    c.L(f"Week {int(week[6:])} ingediend ter goedkeuring ({sv['hours']:.2f} uur).".replace('.', ',', 1))
    return {'status': 'ingediend', 'hours': sv['hours']}


@api('tg.intrekken')
def tg_intrekken(c: Ctx, b: dict) -> dict:
    """{week}: ingediende (nog niet goedgekeurde) week terughalen om iets aan te passen."""
    from . import h_autotask as A
    _zet_auth(c)
    week = _week_ok(b.get('week'))
    at = A._at()
    ik = A._ik(at)
    with _lock:
        st = _stand(True)
        w = st['weeks'].get(f"{ik['id']}@{week}") or {}
        if w.get('status') == 'goedgekeurd':
            raise ApiFout('Deze week is al goedgekeurd; vraag de goedkeurder hem af te keuren.')
        st['weeks'].pop(f"{ik['id']}@{week}", None)
        _bewaar(st)
    c.L(f"Week {int(week[6:])} ingetrokken.")
    return {'status': 'concept'}


def _mijn_mensen(at, ik_id: int) -> list[dict]:
    """De medewerkers waarvan ik de tijd goedkeur."""
    return [r for r in _namen(at).values() if goedkeurder_van(r['id']) == ik_id and r['id'] != ik_id]


@api('tg.lijst')
def tg_lijst(c: Ctx, b: dict) -> dict:
    """Voor de goedkeurder: ingediende weken van mijn mensen (wachten op mij) en wie de afgelopen weken nog niet heeft ingediend."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    mensen = _mijn_mensen(at, ik['id'])
    if AUTOTASK_LEIDEND:
        # directie: ook iedereen (alle echte medewerkers); aantal weken 4-12
        alle = bool(b.get('all')) and is_directie(c.staat)
        verborgen = set(instellingen()['hidden'])
        lijst = [r for r in _namen(at).values() if r['id'] not in verborgen] if alle else [r for r in mensen if r['id'] not in verborgen]
        return {**_overzicht(at, lijst, is_directie(c.staat), max(4, min(12, int(b.get('weeks') or 4)))), 'isApprover': bool(mensen) or alle, 'all': alle,
                'hiddenCount': len(verborgen)}
    st = _stand(bool(b.get('fresh')))
    deze = week_van(datetime.now())
    wacht, laat, klaar = [], [], []
    for r in mensen:
        for k, w in st['weeks'].items():
            rid, wk = k.split('@')
            if int(rid) != r['id']:
                continue
            item = {'resourceId': r['id'], 'name': r['name'], 'week': wk, **{x: w.get(x) for x in ('status', 'submittedAt', 'hours', 'approvedBy', 'approvedAt', 'reason')}}
            (wacht if w.get('status') == 'ingediend' else klaar if w.get('status') == 'goedgekeurd' and wk >= week_van(datetime.now() - timedelta(weeks=6)) else []).append(item)
        for n in range(1, 5):
            wk = week_van(datetime.now() - timedelta(weeks=n))
            if instellingen()['since'] <= wk < deze and status(r['id'], wk) in ('concept', 'afgekeurd'):
                laat.append({'resourceId': r['id'], 'name': r['name'], 'week': wk, 'status': status(r['id'], wk)})
    wacht.sort(key=lambda x: (x['week'], x['name']))
    laat.sort(key=lambda x: (x['week'], x['name']))
    klaar.sort(key=lambda x: (x['week'], x['name']), reverse=True)
    return {'waiting': wacht, 'late': laat, 'done': klaar[:40], 'people': [{'id': r['id'], 'name': r['name']} for r in mensen], 'setup': ingericht(),
            'isApprover': bool(mensen), 'canSetup': is_directie(c.staat)}


def _overzicht(at, mensen: list, directie: bool, n_weken: int = 4) -> dict:
    """Uren per medewerker per week (deze en de vorige weken), met factureerbaar en aantal dagen; een opvraging voor iedereen samen.
    Ook weken voor het schone begin (alleen ter inzage; die tellen niet voor de goedkeuring)."""
    deze = week_van(datetime.now())
    sinds = instellingen()['since'] or deze
    weken = [week_van(datetime.now() - timedelta(weeks=n)) for n in range(n_weken - 1, -1, -1)]
    uren: dict = {}
    fact: dict = {}
    dagen: dict = {}
    lang: dict = {}   # tijdregels van 10 uur of meer (vrijwel altijd een vergissing)
    if mensen and weken:
        van = week_grenzen(weken[0])[0].astimezone(timezone.utc)
        try:
            r = at.query('TimeEntries', [{'op': 'in', 'field': 'resourceID', 'value': [m['id'] for m in mensen]},
                                         {'op': 'gte', 'field': 'dateWorked', 'value': van.strftime('%Y-%m-%dT%H:%M:%SZ')}],
                         ['id', 'resourceID', 'roleID', 'dateWorked', 'startDateTime', 'hoursWorked', 'isNonBillable'], 20000, 20000)
        except ApiFout as e:
            log.info('Uren per week: %s', e)
            r = []
        gedeeld = _gedeeld(at)
        for x in r:
            wk = week_van(x.get('startDateTime') or x.get('dateWorked'))
            rol = None
            if x['resourceID'] in gedeeld:   # gedeelde resource: per collega (rol) apart tellen
                rol = x.get('roleID') if x.get('roleID') in {m['roleId'] for m in gedeeld[x['resourceID']]} else 'overig'
            k = ((x['resourceID'], rol), wk)
            uren[k] = uren.get(k, 0) + float(x.get('hoursWorked') or 0)
            if float(x.get('hoursWorked') or 0) >= LANG:
                lang[k] = lang.get(k, 0) + 1
            if x.get('isNonBillable') is False:
                fact[k] = fact.get(k, 0) + float(x.get('hoursWorked') or 0)
            dagen.setdefault(k, set()).add(str(x.get('startDateTime') or x.get('dateWorked') or '')[:10])
    from .h_timesheet import UREN, _uren
    import hashlib
    eigen = _uren()
    gedeeld = _gedeeld(at) if mensen else {}
    op_naam = {r['name'].strip().lower(): r for r in _namen(at).values()}

    def norm_van(mail):
        mail = (mail or '').lower()
        return eigen.get(mail) if mail in eigen else UREN.get(hashlib.sha256(mail.encode()).hexdigest())

    def rij(m, rol, naam, norm, via=''):
        k = (m['id'], rol)
        return {'id': m['id'], 'role': rol, 'key': f"{m['id']}:{rol}" if rol else str(m['id']), 'name': naam, 'via': via, 'norm': norm,
                'free': goedkeurder_van(m['id']) is None,
                'weeks': [{'week': w, 'hours': round(uren.get((k, w), 0), 2), 'billable': round(fact.get((k, w), 0), 2),
                           'days': len(dagen.get((k, w)) or ()), 'long': lang.get((k, w), 0), 'current': w == deze, 'beforeStart': w < sinds} for w in weken]}
    rijen = []
    for m in mensen:
        if m['id'] not in gedeeld:
            rijen.append(rij(m, None, m['name'], norm_van(m.get('email'))))
            continue
        # gedeeld account: een regel per collega (rol); contracturen van de echte medewerker met dezelfde naam als de rol
        for g in gedeeld[m['id']]:
            naam = g.get('roleName') or g['name']
            echt = op_naam.get(naam.strip().lower())
            rijen.append(rij(m, g['roleId'], naam, norm_van(echt.get('email')) if echt else None, m['name']))
        rest = rij(m, 'overig', f"{m['name']} (zonder collega)", None, m['name'])
        if any(w['hours'] for w in rest['weeks']):
            rijen.append(rest)
    rijen.sort(key=lambda x: (x['name'].lower(), x['via']))
    return {'mode': 'autotask', 'people': rijen, 'weeks': weken, 'setup': ingericht(), 'isApprover': bool(mensen), 'canSetup': directie,
            'autotaskUrl': getattr(at, 'web', '') or '', 'since': sinds}


@api('tg.week')
def tg_week(c: Ctx, b: dict) -> dict:
    """{resourceId, week}: de tijdregels van die week (goedkeurder of de medewerker zelf), met per dag het totaal."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    rid, week = int(b['resourceId']), _week_ok(b.get('week'))
    if rid != ik['id'] and goedkeurder_van(rid) != ik['id'] and not is_directie(c.staat):
        raise ApiFout('Je keurt de tijd van deze medewerker niet goed.')
    regels = _week_regels(at, rid, week, b.get('role'))
    w = _stand()['weeks'].get(f'{rid}@{week}') or {}
    gewijzigd = bool(w.get('ids')) and sorted(e['id'] for e in regels) != sorted(w['ids'])
    return {'entries': regels, **_samenvatting(regels, week), 'status': status(rid, week), 'changed': gewijzigd, 'from': week_grenzen(week)[0].strftime('%Y-%m-%d')}


def _eigen_besluit(at, ik: dict, items: list) -> list[tuple[int, str]]:
    uit = []
    for x in items:
        rid, wk = int(x['resourceId']), _week_ok(x.get('week'))
        if goedkeurder_van(rid) != ik['id']:
            raise ApiFout('Je keurt de tijd van deze medewerker niet goed.')
        uit.append((rid, wk))
    return uit


@api('tg.goedkeuren')
def tg_goedkeuren(c: Ctx, b: dict) -> dict:
    """{items: [{resourceId, week}]}: weken goedkeuren. Daarna mag de tijd geboekt worden (Approve & Post)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    paren = _eigen_besluit(at, ik, b.get('items') or [])
    namen = _namen(at)
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    klaar = []
    for rid, wk in paren:
        regels = _week_regels(at, rid, wk)
        sv = _samenvatting(regels, wk)
        with _lock:
            st = _stand(True)
            w = st['weeks'].get(f'{rid}@{wk}') or {'name': (namen.get(rid) or {}).get('name') or ''}
            w.update(status='goedgekeurd', approvedBy=ik['name'], approvedAt=nu, approver=ik['id'], hours=sv['hours'], ids=sorted(e['id'] for e in regels), reason='')
            w.setdefault('submittedAt', '')
            st['weeks'][f'{rid}@{wk}'] = w
            _bewaar(st)
        klaar.append(f"{w.get('name') or rid} week {int(wk[6:])}")
    c.L('Tijd goedgekeurd: ' + ', '.join(klaar) + '.')
    return {'ok': len(klaar)}


@api('tg.afkeuren')
def tg_afkeuren(c: Ctx, b: dict) -> dict:
    """{resourceId, week, reason}: week afkeuren (ook een al goedgekeurde): de medewerker past aan en dient opnieuw in; hij krijgt een mail."""
    from . import h_autotask as A
    from .h_mail import afzender, opmaak, verstuur
    _zet_auth(c)
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 3:
        raise ApiFout('Schrijf kort wat er moet worden aangepast.')
    at = A._at()
    ik = A._ik(at)
    (rid, wk), = _eigen_besluit(at, ik, [b])
    with _lock:
        st = _stand(True)
        w = st['weeks'].get(f'{rid}@{wk}') or {}
        w.update(status='afgekeurd', reason=reden[:500], rejectedBy=ik['name'], rejectedAt=datetime.now().strftime('%Y-%m-%d %H:%M'))
        st['weeks'][f'{rid}@{wk}'] = w
        _bewaar(st)
    mail = ''
    r = _namen(at).get(rid) or {}
    try:
        if r.get('email'):
            verstuur(afzender(c.staat), [r['email']], f"Timesheet week {int(wk[6:])}: graag aanpassen",
                     opmaak(f"Week {int(wk[6:])} afgekeurd", f"{ik['name']} heeft je timesheet van week {int(wk[6:])} afgekeurd. Pas je tijd aan in Justdata beheer "
                            '(Servicedesk > Timesheet) en dien de week opnieuw in.', tekst=reden))
    except ApiFout as e:
        mail = str(e)[:200]
    c.L(f"Tijd afgekeurd: {r.get('name') or rid} week {int(wk[6:])} ({reden[:120]}).")
    return {'mailError': mail}


@api('tg.instellingen')
def tg_instellingen(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    from .h_timesheet import UREN, _uren
    import hashlib
    eigen = _uren()
    def norm(r):
        mail = (r.get('email') or '').lower()
        return eigen.get(mail) if mail in eigen else UREN.get(hashlib.sha256(mail.encode()).hexdigest())
    return {**instellingen(), 'people': [{'id': r['id'], 'name': r['name'], 'hours': norm(r), 'hasMail': bool(r.get('email'))}
                                         for r in sorted(_namen(at).values(), key=lambda r: r['name'].lower())],
            'canEdit': is_directie(c.staat)}


@api('tg.instellingen.set')
def tg_instellingen_set(c: Ctx, b: dict) -> dict:
    """{default, rules: {resourceId: goedkeurder}, free: [resourceId]} (directie)."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie stelt de tijdgoedkeuring in.')
    d = {'default': int(b['default']) if str(b.get('default') or '').isdigit() else None,
         'rules': {str(int(k)): int(v) for k, v in (b.get('rules') or {}).items() if str(k).isdigit() and str(v).isdigit() and int(k) != int(v)},
         'free': sorted({int(x) for x in b.get('free') or [] if str(x).isdigit()}),
         'since': week_van(datetime.now()) if b.get('restart') else (instellingen()['since'] or week_van(datetime.now())),
         'hidden': sorted({int(x) for x in (b['hidden'] if 'hidden' in b else instellingen()['hidden']) or [] if str(x).isdigit()})}
    if isinstance(b.get('hours'), dict):   # contracturen per medewerker (resourceId -> uren; leeg = standaard), gedeeld met de Timesheet
        from . import h_autotask as A
        namen = _namen(A._at())
        w = GEDEELD.lees_raw('timesheet-uren', 0)
        uren = json.loads(w) if w else {}
        for rid, u in b['hours'].items():
            mail = ((namen.get(int(rid)) or {}).get('email') or '').strip().lower() if str(rid).isdigit() else ''
            if not mail:
                continue
            if u in (None, ''):
                uren.pop(mail, None)
            elif 0 <= float(u) <= 60:
                uren[mail] = float(u)
        GEDEELD.schrijf_raw('timesheet-uren', json.dumps(uren))
    if b.get('restart'):   # schoon beginnen: de oude stand van de app (ingediend/goedgekeurd in de app) vervalt
        GEDEELD.schrijf_raw('tijd-goedkeuring', json.dumps({'weeks': {}}))
    GEDEELD.schrijf_raw('tijd-goedkeurders', json.dumps(d))
    c.L('Tijdgoedkeuring ingesteld.')
    return instellingen()


# ---------------------------------------------------------------- herstel: te vroeg goedgekeurde tijd
@api('tg.herstel')
def tg_herstel(c: Ctx, b: dict) -> dict:
    """{days?: 120, apply?: bool} (directie). Vindt tijdregels die al op 'goedgekeurd voor facturatie' staan (billingApprovalDateTime of een
    BillingItem) terwijl de week nog niet is goedgekeurd. Met apply: wat de app zelf heeft goedgekeurd en nog niet in Autotask is geboekt
    (geen BillingItem) wordt teruggezet, zodat de medewerker het weer kan wijzigen. Echt geboekte regels (BillingItem) kan alleen Autotask
    terugzetten (Unpost): die staan in de lijst met uitleg."""
    from . import h_autotask as A
    from .h_tarieven import tijd_goedkeuren
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan dit herstellen.')
    at = A._at()
    dagen = max(7, min(int(b.get('days') or 120), 400))
    sinds = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT00:00:00Z')
    r = at.query('TimeEntries', [{'op': 'gte', 'field': 'dateWorked', 'value': sinds}, {'op': 'exist', 'field': 'billingApprovalDateTime'}],
                 ['id', 'resourceID', 'dateWorked', 'startDateTime', 'hoursWorked', 'ticketID', 'taskID', 'summaryNotes', 'billingApprovalDateTime'], 10000, 10000)
    geb = geboekt(at, [x['id'] for x in r])
    namen = _namen(at)
    terug, vast = [], []
    for x in r:
        d = x.get('startDateTime') or x.get('dateWorked')
        if not AUTOTASK_LEIDEND and goedgekeurd(x.get('resourceID'), d) and ingericht():
            continue   # week is in de app goedgekeurd: dan klopt het (bij Autotask leidend: alles tonen, de directie beslist)
        item = {'id': x['id'], 'name': (namen.get(x.get('resourceID')) or {}).get('name') or str(x.get('resourceID')), 'date': str(d or '')[:10],
                'hours': float(x.get('hoursWorked') or 0), 'notes': str(x.get('summaryNotes') or '')[:120]}
        (vast if x['id'] in geb else terug).append(item)
    res = {'reset': terug, 'posted': vast, 'applied': False}
    if b.get('apply') and terug:
        uit = tijd_goedkeuren(at, [x['id'] for x in terug], A._ik(at), intrekken=True)
        res.update(applied=True, ok=uit['ok'], errors=uit['errors'])
        c.L(f"Herstel tijdgoedkeuring: {uit['ok']} tijdregel(s) teruggezet naar niet goedgekeurd" + (f", {len(uit['errors'])} niet gelukt" if uit['errors'] else '') + '.')
    return res
