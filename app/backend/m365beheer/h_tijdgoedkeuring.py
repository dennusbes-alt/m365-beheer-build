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
# Keuze Justdata (05-12-2026, v2.114): goedkeuren gebeurt weer in de app (Servicedesk > Tijd goedkeuren, met bulkacties), niet in
# Autotask (geen API om timesheets in te dienen/goed te keuren). Goedgekeurde/ingediende weken liggen vast in de app en Facturatie
# keurt alleen goedgekeurde uren goed. (02-12-2026 was het even 'Autotask leidend'; zet AUTOTASK_LEIDEND = True om terug te gaan.)
# Schoon begin: weken voor 'since' tellen nergens mee.
AUTOTASK_LEIDEND = False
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


def _wijzig(fn):
    """Stand vers lezen, fn(stand) en bewaren met versiecontrole: dienen twee collega's tegelijk hun week in, dan blijft allebei staan
    (bij een botsing draait fn nog een keer op de nieuwe stand)."""
    from .h_afwijkingen import muteer
    grens = week_van(datetime.now() - timedelta(days=400))

    def doe(d):
        d.setdefault('weeks', {})
        uit = fn(d)
        d['weeks'] = {k: v for k, v in d['weeks'].items() if k.split('@')[1] >= grens}
        return uit
    with _lock:
        return muteer('tijd-goedkeuring', doe)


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


def mijn_rol(ik: dict):
    """Rol-sleutel van de ingelogde medewerker: bij een gedeeld servicedesk-account de eigen rol (een rij per collega), anders None.
    Indienen, intrekken, status, slot en meldingen gebruiken zo dezelfde sleutel als de goedkeurder (audit B1)."""
    return ik.get('role') if ik.get('shared') and ik.get('role') not in (None, '') else None


def rij_rol(at, rid, rol_id):
    """Rol-sleutel van een tijdregel: None bij een gewone medewerker; bij een gedeeld account de rol van de collega, of 'overig'
    (een rol die bij geen collega hoort). Zelfde indeling als in het overzicht van de goedkeurder (_tellen)."""
    if rid is None:
        return None
    try:
        rollen = _gedeeld(at).get(int(rid))
    except ApiFout:
        return None
    if not rollen:
        return None
    return rol_id if rol_id in {m['roleId'] for m in rollen} else 'overig'


def status(rid, week: str, rol=None) -> str:
    if rid is None:
        return 'concept'
    if int(rid) in instellingen()['free']:
        return 'vrij'
    w = _stand()['weeks'].get(f'{_rk(rid, rol)}@{week}')
    return (w or {}).get('status') or 'concept'


def slot(rid, datum, rol=None) -> str:
    """Lege tekst = mag gewijzigd worden; anders de reden waarom niet (week ingediend of goedgekeurd).
    rol: bij een gedeeld account de rol van de collega (mijn_rol / rij_rol), anders None."""
    if AUTOTASK_LEIDEND or rid is None or not datum or not ingericht():
        return ''
    wk = week_van(datum)
    s = status(rid, wk, rol)
    if s == 'ingediend':
        return f'Week {int(wk[6:])} is ingediend ter goedkeuring. Trek de week in (Timesheet) om nog iets te wijzigen.'
    if s == 'goedgekeurd':
        return f'Week {int(wk[6:])} is al goedgekeurd. Vraag de goedkeurder de week af te keuren als er iets moet worden aangepast.'
    return ''


def eis_open(rid, datum, rol=None) -> None:
    r = slot(rid, datum, rol)
    if r:
        raise ApiFout(r)


def eis_open_voor(ik: dict, datum) -> None:
    """Weekcontrole voor tijd op naam van de ingelogde medewerker, in elke boekroute (audit B2)."""
    eis_open(ik.get('id'), datum, mijn_rol(ik))


def _in_set(w: dict, tid) -> bool:
    """Hoort deze tijdregel bij wat is goedgekeurd? Een regel die na het goedkeuren in de week is gekomen niet: die wacht (audit B2).
    Zonder regelnummer of zonder vastgelegde set (oude goedkeuring) telt alleen de weekstatus."""
    if tid is None or not str(tid).isdigit() or w.get('ids') is None:
        return True
    return int(tid) in {int(i) for i in w['ids']}


def goedgekeurd(rid, datum, tid=None) -> bool:
    """Voor Facturatie / Approve & Post: tijd mag verder als de week is goedgekeurd of de medewerker geen goedkeuring nodig heeft.
    Zolang de goedkeuring niet is ingericht, blijft alles zoals het was (True). Met tid (de tijdregel): alleen als die regel bij de
    goedgekeurde set hoort; een regel die er later bij kwam, wacht tot de week opnieuw is goedgekeurd."""
    if AUTOTASK_LEIDEND or not ingericht() or rid is None or not datum:
        return True
    wk = week_van(datum)
    if wk < (instellingen()['since'] or ''):   # schoon begin: oudere weken tellen niet
        return True
    s = status(rid, wk)
    if s == 'vrij':
        return True
    if s == 'goedgekeurd':
        return _in_set(_stand()['weeks'].get(f'{int(rid)}@{wk}') or {}, tid)
    # gedeeld account (een rij per collega/rol): goedgekeurd als alle beoordeelde rollen van die week zijn goedgekeurd
    rollen = [w for k, w in _stand()['weeks'].items() if k.startswith(f'{int(rid)}:') and k.endswith(f'@{wk}')]
    if not (bool(rollen) and all(w.get('status') == 'goedgekeurd' for w in rollen)):
        return False
    return any(_in_set(w, tid) for w in rollen)


def _oud_gedeeld_weg(st: dict, rid, wk: str) -> None:
    """Gedeeld account: een week die volgens de oude werking zonder rol is ingediend (die sloot het account voor alle collega's)
    vervalt; de rij per collega (rol) telt."""
    oud = st['weeks'].get(f'{int(rid)}@{wk}')
    if oud and oud.get('status') == 'ingediend':
        st['weeks'].pop(f'{int(rid)}@{wk}', None)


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
    rol = mijn_rol(ik)   # gedeeld account: mijn eigen rij (rol), zoals de goedkeurder hem ziet
    w = st['weeks'].get(f"{_rk(ik['id'], rol)}@{week}") or {}
    g = goedkeurder_van(ik['id'])
    namen = _namen(at) if g else {}
    s = status(ik['id'], week, rol)
    open_ = []   # vorige weken die nog niet zijn ingediend of zijn afgekeurd (laatste 6 weken)
    if ingericht() and s != 'vrij':
        for n in range(1, 7):
            wk = week_van(datetime.now() - timedelta(weeks=n))
            if wk < instellingen()['since']:
                break
            sw = status(ik['id'], wk, rol)
            if sw in ('concept', 'afgekeurd'):
                open_.append({'week': wk, 'status': sw})
    if AUTOTASK_LEIDEND:
        regels = _week_regels(at, ik['id'], week, rol)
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
    rol = mijn_rol(ik)   # gedeeld account: alleen mijn eigen regels (rol), onder dezelfde sleutel als de goedkeurder (audit B1)
    regels = _week_regels(at, ik['id'], week, rol)
    sv = _samenvatting(regels, week)

    def doe(st):
        sl = f"{_rk(ik['id'], rol)}@{week}"
        if (st['weeks'].get(sl) or {}).get('status') == 'goedgekeurd':
            raise ApiFout('Deze week is al goedgekeurd.')
        if rol is not None:
            _oud_gedeeld_weg(st, ik['id'], week)
        st['weeks'][sl] = {'status': 'ingediend', 'name': ik['name'], 'submittedAt': datetime.now().strftime('%Y-%m-%d %H:%M'), 'approver': g,
                           'hours': sv['hours'], 'ids': sorted(e['id'] for e in regels)}
    _wijzig(doe)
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
    rol = mijn_rol(ik)
    sl = f"{_rk(ik['id'], rol)}@{week}"   # gedeeld account: mijn eigen rij (rol)

    def doe(st):
        w = st['weeks'].get(sl) or {}
        if w.get('status') == 'goedgekeurd':
            raise ApiFout('Deze week is al goedgekeurd; vraag de goedkeurder hem af te keuren.')
        st['weeks'].pop(sl, None)
        if rol is not None:
            _oud_gedeeld_weg(st, ik['id'], week)
    _wijzig(doe)
    c.L(f"Week {int(week[6:])} ingetrokken.")
    return {'status': 'concept'}


def _mijn_mensen(at, ik_id: int) -> list[dict]:
    """De medewerkers waarvan ik de tijd goedkeur."""
    return [r for r in _namen(at).values() if goedkeurder_van(r['id']) == ik_id and r['id'] != ik_id]


def _rk(rid, rol=None) -> str:
    """Rij-sleutel: resource, of 'resource:rol' bij een gedeeld account (een rij per collega). Opslag: '<rij>@<week>'."""
    return f'{int(rid)}:{rol}' if rol not in (None, '') else str(int(rid))


def _rol_ok(rol):
    if rol in (None, '', 'null'):
        return None
    return 'overig' if rol == 'overig' else int(rol)


def _ruw(at, rids: list, van: datetime, streng: bool = False) -> list[dict]:
    """Alle tijdregels van deze medewerkers vanaf van (een opvraging voor iedereen samen). streng: een fout niet stil overslaan
    (bij goedkeuren legt de app vast welke regels zijn goedgekeurd; een lege set zou in Facturatie alles laten wachten)."""
    try:
        return at.query('TimeEntries', [{'op': 'in', 'field': 'resourceID', 'value': list(rids)},
                                        {'op': 'gte', 'field': 'dateWorked', 'value': van.strftime('%Y-%m-%dT%H:%M:%SZ')}],
                        ['id', 'resourceID', 'roleID', 'dateWorked', 'startDateTime', 'hoursWorked', 'isNonBillable'], 20000, 20000)
    except ApiFout as e:
        if streng:
            raise ApiFout(f'Autotask gaf de tijdregels van die week niet terug; er is niets goedgekeurd. Probeer het opnieuw. ({str(e)[:160]})') from None
        log.info('Uren per week: %s', e)
        return []


def _tellen(at, rids, weken, streng: bool = False) -> dict:
    """{((resourceId, rol), week): {hours, billable, days, long, ids}}; rol None, of bij een gedeeld account de rol (of 'overig')."""
    weken = set(weken)
    cel: dict = {}
    if not rids or not weken:
        return cel
    van = week_grenzen(min(weken))[0].astimezone(timezone.utc)
    gedeeld = _gedeeld(at)
    for x in _ruw(at, sorted(set(rids)), van, streng):
        moment = x.get('startDateTime') or x.get('dateWorked')
        if not moment:
            continue
        wk = week_van(moment)
        if wk not in weken:
            continue
        rol = None
        if x.get('resourceID') in gedeeld:   # gedeelde resource: per collega (rol) apart
            rol = x.get('roleID') if x.get('roleID') in {m['roleId'] for m in gedeeld[x['resourceID']]} else 'overig'
        c = cel.setdefault(((x['resourceID'], rol), wk), {'hours': 0.0, 'billable': 0.0, 'days': set(), 'long': 0, 'ids': []})
        h = float(x.get('hoursWorked') or 0)
        c['hours'] += h
        c['long'] += 1 if h >= LANG else 0
        c['billable'] += h if x.get('isNonBillable') is False else 0
        c['days'].add(str(moment)[:10])
        c['ids'].append(x['id'])
    return cel


def _mag_besluiten(c: Ctx, ik: dict, rid: int, rol=None) -> bool:
    """De goedkeurder van deze medewerker, of de directie; nooit je eigen week."""
    if int(rid) == ik['id'] and (not ik.get('shared') or rol in (None, ik.get('role'))):
        return False
    return goedkeurder_van(rid) == ik['id'] or is_directie(c.staat)


@api('tg.lijst')
def tg_lijst(c: Ctx, b: dict) -> dict:
    """Voor de goedkeurder (en de directie): per medewerker per week de uren en de stand van de goedkeuring.
    {weeks: 4|8|12, all: directie ziet iedereen}."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    mensen = _mijn_mensen(at, ik['id'])
    directie = is_directie(c.staat)
    if b.get('count'):   # alleen de teller voor het tabblad (geen Autotask-opvraging van uren)
        wacht = 0
        for k, w in _stand()['weeks'].items():
            rij = k.split('@')[0]
            rid, rol = int(rij.split(':')[0]), (_rol_ok(rij.split(':', 1)[1]) if ':' in rij else None)
            if w.get('status') == 'ingediend' and _mag_besluiten(c, ik, rid, rol):   # per rij (rol), zoals de lijst zelf
                wacht += 1
        return {'isApprover': bool(mensen) or directie, 'canSetup': directie, 'waitingCount': wacht, 'setup': ingericht()}
    alle = directie and (bool(b.get('all')) or not mensen)
    verborgen = set(instellingen()['hidden'])
    lijst = [r for r in (_namen(at).values() if alle else mensen) if r['id'] not in verborgen]
    n = max(4, min(12, int(b.get('weeks') or 4)))
    res = _overzicht(c, at, ik, lijst, directie, n, _stand(bool(b.get('fresh'))))
    if AUTOTASK_LEIDEND:
        res['mode'] = 'autotask'
    wacht = sum(1 for p in res['people'] if p['canDecide'] for w in p['weeks'] if w['status'] == 'ingediend')
    return {**res, 'isApprover': bool(mensen) or alle, 'all': alle, 'hiddenCount': len(verborgen), 'me': ik['name'], 'waitingCount': wacht}


def _overzicht(c: Ctx, at, ik: dict, mensen: list, directie: bool, n_weken: int, st: dict) -> dict:
    """Uren per medewerker per week (deze en de vorige weken) met de stand van de goedkeuring per week.
    Ook weken voor het schone begin (alleen ter inzage; die tellen niet voor de goedkeuring)."""
    deze = week_van(datetime.now())
    sinds = instellingen()['since'] or deze
    weken = [week_van(datetime.now() - timedelta(weeks=n)) for n in range(n_weken - 1, -1, -1)]
    cel = _tellen(at, [m['id'] for m in mensen], weken)
    from .h_timesheet import UREN, _uren
    import hashlib
    eigen = _uren()
    gedeeld = _gedeeld(at) if mensen else {}
    op_naam = {r['name'].strip().lower(): r for r in _namen(at).values()}

    def norm_van(mail):
        mail = (mail or '').lower()
        return eigen.get(mail) if mail in eigen else UREN.get(hashlib.sha256(mail.encode()).hexdigest())

    def week_info(m, rol, w, vrij):
        x = cel.get(((m['id'], rol), w))
        d = st['weeks'].get(f'{_rk(m["id"], rol)}@{w}') or {}
        s = 'vrij' if vrij else (d.get('status') or 'concept')
        ids = sorted(x['ids']) if x else []
        return {'week': w, 'hours': round(x['hours'], 2) if x else 0, 'billable': round(x['billable'], 2) if x else 0,
                'days': len(x['days']) if x else 0, 'long': x['long'] if x else 0, 'current': w == deze, 'beforeStart': w < sinds,
                'status': s, 'by': d.get('approvedBy') or d.get('rejectedBy') or '', 'at': d.get('approvedAt') or d.get('rejectedAt') or '',
                'reason': d.get('reason') or '', 'submittedAt': d.get('submittedAt') or '', 'decidedHours': d.get('hours'),
                'changed': s in ('ingediend', 'goedgekeurd') and d.get('ids') is not None and ids != sorted(d.get('ids') or [])}

    def rij(m, rol, naam, norm, via=''):
        vrij = goedkeurder_van(m['id']) is None and ingericht()
        return {'id': m['id'], 'role': rol, 'key': _rk(m['id'], rol), 'name': naam, 'via': via, 'norm': norm, 'free': vrij,
                'canDecide': _mag_besluiten(c, ik, m['id'], rol), 'weeks': [week_info(m, rol, w, vrij) for w in weken]}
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
    return {'mode': 'app', 'people': rijen, 'weeks': weken, 'setup': ingericht(), 'canSetup': directie,
            'autotaskUrl': getattr(at, 'web', '') or '', 'since': sinds, 'current': deze}


@api('tg.week')
def tg_week(c: Ctx, b: dict) -> dict:
    """{resourceId, role?, week}: de tijdregels van die week (goedkeurder, directie of de medewerker zelf), met per dag het totaal
    en de stand van de goedkeuring."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    rid, week, rol = int(b['resourceId']), _week_ok(b.get('week')), _rol_ok(b.get('role'))
    if rid != ik['id'] and goedkeurder_van(rid) != ik['id'] and not is_directie(c.staat):
        raise ApiFout('Je keurt de tijd van deze medewerker niet goed.')
    regels = _week_regels(at, rid, week, rol)
    w = _stand()['weeks'].get(f'{_rk(rid, rol)}@{week}') or {}
    s = 'vrij' if goedkeurder_van(rid) is None and ingericht() else (w.get('status') or 'concept')
    gewijzigd = s in ('ingediend', 'goedgekeurd') and w.get('ids') is not None and sorted(e['id'] for e in regels) != sorted(w['ids'])
    return {'entries': regels, **_samenvatting(regels, week), 'status': s, 'label': STATUS.get(s, s), 'changed': gewijzigd,
            'by': w.get('approvedBy') or w.get('rejectedBy') or '', 'at': w.get('approvedAt') or w.get('rejectedAt') or '', 'reason': w.get('reason') or '',
            'submittedAt': w.get('submittedAt') or '', 'canDecide': _mag_besluiten(c, ik, rid, rol) and week <= week_van(datetime.now()),
            'beforeStart': week < (instellingen()['since'] or ''), 'from': week_grenzen(week)[0].strftime('%Y-%m-%d')}


def _eigen_besluit(c: Ctx, ik: dict, items: list) -> list[tuple[int, object, str]]:
    """[(resourceId, rol, week)] waarover ik mag beslissen; anders een duidelijke fout."""
    uit, deze = [], week_van(datetime.now())
    for x in items or []:
        rid, wk, rol = int(x['resourceId']), _week_ok(x.get('week')), _rol_ok(x.get('role'))
        if not _mag_besluiten(c, ik, rid, rol):
            raise ApiFout('Je eigen week keur je niet zelf goed.' if rid == ik['id'] else 'Je keurt de tijd van deze medewerker niet goed.')
        if wk > deze:
            raise ApiFout('Een week in de toekomst kun je nog niet goedkeuren.')
        if (rid, rol, wk) not in uit:
            uit.append((rid, rol, wk))
    if not uit:
        raise ApiFout('Kies eerst een of meer weken.')
    return uit


def _wie_naam(at, rid: int, rol) -> str:
    """Naam voor meldingen/log: medewerker, of bij een gedeeld account de collega (rol)."""
    if rol not in (None, 'overig'):
        for g in _gedeeld(at).get(rid, []):
            if g['roleId'] == rol:
                return g.get('roleName') or g['name']
    return (_namen(at).get(rid) or {}).get('name') or str(rid)


def _kort(paren: list) -> str:
    per: dict = {}
    for naam, wk in paren:
        per.setdefault(naam, []).append(int(wk[6:]))
    return '; '.join(f"{n} week {', '.join(str(w) for w in sorted(ws))}" for n, ws in per.items())


@api('tg.goedkeuren')
def tg_goedkeuren(c: Ctx, b: dict) -> dict:
    """{items: [{resourceId, role?, week}]}: weken goedkeuren (ook zonder dat ze zijn ingediend, en opnieuw na een wijziging).
    Daarna ligt de week vast en mag de tijd geboekt worden (Facturatie / Approve & Post). Een opvraging voor alles samen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    trio = _eigen_besluit(c, ik, b.get('items'))
    cel = _tellen(at, [r for r, _, _ in trio], [w for _, _, w in trio], streng=True)
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')

    def doe(st):
        klaar, uren = [], 0.0
        for rid, rol, wk in trio:
            if goedkeurder_van(rid) is None and ingericht():
                continue   # geen goedkeuring nodig
            x = cel.get(((rid, rol), wk)) or {'hours': 0.0, 'ids': []}
            sl = f'{_rk(rid, rol)}@{wk}'
            w = st['weeks'].get(sl) or {}
            naam = _wie_naam(at, rid, rol)
            w.update(status='goedgekeurd', name=naam, approvedBy=ik['name'], approvedAt=nu, approver=ik['id'], hours=round(x['hours'], 2),
                     ids=sorted(x['ids']), reason='')
            w.setdefault('submittedAt', '')
            st['weeks'][sl] = w
            if rol is not None:
                _oud_gedeeld_weg(st, rid, wk)
            klaar.append((naam, wk))
            uren += x['hours']
        return klaar, uren
    klaar, uren = _wijzig(doe)
    if klaar:
        c.L(f"Tijd goedgekeurd ({len(klaar)} week/weken, {uren:.2f} uur): {_kort(klaar)}.".replace('.', ',', 1))
    return {'ok': len(klaar), 'hours': round(uren, 2)}


@api('tg.terugzetten')
def tg_terugzetten(c: Ctx, b: dict) -> dict:
    """{items: [{resourceId, role?, week}], reden}: goedkeuring of afkeuring intrekken. De week staat weer open: de medewerker kan wijzigen.
    De reden komt in het logboek (adviesrapport 5.7.8)."""
    from . import h_autotask as A
    _zet_auth(c)
    reden = str(b.get('reden') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom je het besluit intrekt. Dat komt in het logboek.')
    at = A._at()
    ik = A._ik(at)
    trio = _eigen_besluit(c, ik, b.get('items'))

    def doe(st):
        weg = []
        for rid, rol, wk in trio:
            w = st['weeks'].pop(f'{_rk(rid, rol)}@{wk}', None)
            if rol is not None:
                _oud_gedeeld_weg(st, rid, wk)
            if w is not None:
                weg.append((_wie_naam(at, rid, rol), wk))
        return weg
    weg = _wijzig(doe)
    if weg:
        c.L(f"Tijdgoedkeuring ingetrokken: {_kort(weg)}. Reden: {reden[:300]}")
    return {'ok': len(weg)}


@api('tg.afkeuren')
def tg_afkeuren(c: Ctx, b: dict) -> dict:
    """{items: [{resourceId, role?, week}] (of los resourceId/week), reason}: weken afkeuren (ook al goedgekeurde): de medewerker
    past aan en dient opnieuw in; hij krijgt een mail per afkeuring (alle weken samen) en een melding."""
    from . import h_autotask as A
    from .h_mail import afzender, opmaak, verstuur
    _zet_auth(c)
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 3:
        raise ApiFout('Schrijf kort wat er moet worden aangepast.')
    at = A._at()
    ik = A._ik(at)
    trio = _eigen_besluit(c, ik, b.get('items') or [b])
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    per: dict = {}   # (rid, rol) -> [weken]
    for rid, rol, wk in trio:
        per.setdefault((rid, rol), []).append(wk)

    def doe(st):
        for rid, rol, wk in trio:
            sl = f'{_rk(rid, rol)}@{wk}'
            w = st['weeks'].get(sl) or {}
            w.update(status='afgekeurd', name=_wie_naam(at, rid, rol), reason=reden[:500], rejectedBy=ik['name'], rejectedAt=nu)
            st['weeks'][sl] = w
            if rol is not None:
                _oud_gedeeld_weg(st, rid, wk)
    _wijzig(doe)
    fouten = []
    namen = _namen(at)
    op_naam = {r['name'].strip().lower(): r for r in namen.values()}
    for (rid, rol), weken in per.items():
        naam = _wie_naam(at, rid, rol)
        r = (op_naam.get(naam.strip().lower()) if rol not in (None, 'overig') else None) or namen.get(rid) or {}
        wtekst = ', '.join(str(int(w[6:])) for w in sorted(weken))
        try:
            if r.get('email'):
                verstuur(afzender(c.staat), [r['email']], f"Timesheet week {wtekst}: graag aanpassen",
                         opmaak(f"Week {wtekst} afgekeurd", f"{ik['name']} heeft je timesheet van week {wtekst} afgekeurd. Pas je tijd aan in Justdata beheer "
                                '(Servicedesk > Timesheet) en dien de week opnieuw in.', tekst=reden))
            else:
                fouten.append(f'{naam}: geen e-mailadres in Autotask')
        except ApiFout as e:
            fouten.append(f'{naam}: {str(e)[:160]}')
    c.L(f"Tijd afgekeurd: {_kort([(_wie_naam(at, r, ro), w) for r, ro, w in trio])} ({reden[:120]}).")
    return {'ok': len(trio), 'mailError': '; '.join(fouten)}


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
        if not AUTOTASK_LEIDEND and goedgekeurd(x.get('resourceID'), d, x.get('id')) and ingericht():
            continue   # week is in de app goedgekeurd: dan klopt het (bij Autotask leidend: alles tonen, de directie beslist)
        item = {'id': x['id'], 'name': (namen.get(x.get('resourceID')) or {}).get('name') or str(x.get('resourceID')), 'date': str(d or '')[:10],
                'hours': float(x.get('hoursWorked') or 0), 'notes': str(x.get('summaryNotes') or '')[:120]}
        (vast if x['id'] in geb else terug).append(item)
    res = {'reset': terug, 'posted': vast, 'applied': False}
    if b.get('apply') and terug:
        uit = tijd_goedkeuren(at, [x['id'] for x in terug], A.ik_namens(at), intrekken=True)
        res.update(applied=True, ok=uit['ok'], errors=uit['errors'])
        c.L(f"Herstel tijdgoedkeuring: {uit['ok']} tijdregel(s) teruggezet naar niet goedgekeurd" + (f", {len(uit['errors'])} niet gelukt" if uit['errors'] else '') + '.')
    return res
