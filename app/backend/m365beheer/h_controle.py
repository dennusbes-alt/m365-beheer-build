"""Scherm Controle (v2.170), uit het adviesrapport:

- Tickets zonder uren (5.4.5, 5.5.6): `ctl.zonderuren`, `ctl.zonderuren.ok`, `ctl.zonderuren.melden`.
- Kwaliteitscontrole op afgeronde tickets (5.2.4, 5.2.5): `kwc.*`; klopt er iets niet, dan heropent de app het ticket en maakt een afwijking.
- Overdracht van een ticket (5.2.4, 5.4.7): `overdracht_eis` / `overdracht_notitie`, gebruikt bij het toewijzen.
- Periodieke controles (5.7.11): `ctl.periodiek`, `ctl.vink`.
- Wie mag wat (5.7.8): `ctl.rechten`. Maandafsluiting (5.5.10): `fa.maand*`.
Afwijkingen staan in h_afwijkingen, het logboek in h_logboek."""
from __future__ import annotations

import calendar
import hashlib
import logging
import random
import re
import time
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_afwijkingen import lees, melden, muteer
from .h_backup import _zet_auth
from .rechten import is_directie, is_facturatie

log = logging.getLogger('m365beheer')
_CACHE: dict = {}


def _wie(c: Ctx) -> str:
    from .h_declaratie import mijn_naam
    return mijn_naam(c.staat)


def _nu() -> str:
    return datetime.now().isoformat(timespec='minutes')


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------------------------------------------------------------- afgeronde tickets met hun uren
def _afgerond_ophalen(dagen: int) -> dict:
    """Afgeronde tickets (Complete en Ready to Invoice) van de laatste dagen met hun uren. In de testmodus vervangen."""
    from . import h_autotask as A
    from .h_management import _in
    from .h_sdniveau import inrichting, is_levering
    from .h_servicedesk import afgerond_statussen
    at = A._at()
    van = _iso(datetime.now() - timedelta(days=dagen))
    velden = ['id', 'ticketNumber', 'title', 'companyID', 'completedDate', 'lastActivityDate', 'status', 'queueID', 'assignedResourceID', 'assignedResourceRoleID',
              'completedByResourceID', 'resolution']
    rijen = at.query('Tickets', [{'op': 'in', 'field': 'status', 'value': sorted(afgerond_statussen(at), key=str)}, {'op': 'gte', 'field': 'lastActivityDate', 'value': van}], velden, 500, 5000)
    rijen = [t for t in rijen if str(t.get('completedDate') or t.get('lastActivityDate') or '') >= van and not is_levering(t)]
    uren: dict = {}
    ids = [t['id'] for t in rijen]
    for n in range(0, len(ids), 200):
        for x in at.query('TimeEntries', [{'op': 'in', 'field': 'ticketID', 'value': ids[n:n + 200]}], ['id', 'ticketID', 'hoursWorked'], 500, 10000):
            uren[x['ticketID']] = round(uren.get(x['ticketID'], 0) + float(x.get('hoursWorked') or 0), 2)
    namen = {x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() for x in
             _in(at, 'Resources', {t.get(v) for t in rijen for v in ('assignedResourceID', 'completedByResourceID')}, ['id', 'firstName', 'lastName'])}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in rijen}, ['id', 'companyName'])}
    mw = {m['key']: m['name'] for m in A.medewerkers(at)}
    gedeeld = {m['id'] for m in A.medewerkers(at) if m.get('shared')}
    mon = str(inrichting().get('monQueue') or '')
    uit = []
    for t in rijen:
        rid = t.get('assignedResourceID') or t.get('completedByResourceID')
        sleutel = f'{rid}:{A.rol_van(t)}' if rid in gedeeld and A.rol_van(t) else str(rid or '')
        uit.append({'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'companyId': t.get('companyID'), 'company': bedr.get(t.get('companyID'), ''),
                    'eigenaar': sleutel, 'behandelaar': mw.get(sleutel) or namen.get(rid, ''), 'at': str(t.get('completedDate') or t.get('lastActivityDate') or ''),
                    'uren': uren.get(t['id'], 0), 'geenTijd': bool(re.search(r'Afgerond zonder tijd:', str(t.get('resolution') or ''))),
                    'oplossing': len(str(t.get('resolution') or '').strip()) >= 5, 'monitoring': bool(mon and str(t.get('queueID')) == mon)})
    return {'items': uit}


def _afgerond(dagen: int, vers: bool = False) -> list[dict]:
    k = _CACHE.get(('af', dagen))
    if not k or vers or time.time() - k[0] > 300:
        k = (time.time(), _afgerond_ophalen(dagen)['items'])
        _CACHE[('af', dagen)] = k
    return k[1]


ZU = 'tickets-zonder-uren'


@api('ctl.zonderuren')
def ctl_zonderuren(c: Ctx, b: dict) -> dict:
    """{dagen? (30), fresh?}: afgeronde tickets waar geen minuut tijd op staat en geen reden is vastgelegd."""
    _zet_auth(c)
    dagen = max(7, min(int(b.get('dagen') or 30), 120))
    alle = _afgerond(dagen, bool(b.get('fresh')))
    ok = lees(ZU)
    from .h_afwijkingen import open_voor
    leeg = [t for t in alle if not t['uren'] and not t['geenTijd'] and str(t['id']) not in ok]
    alles = is_facturatie(c.staat) or mag_kwaliteit(c)
    if not alles:   # anderen zien alleen hun eigen tickets
        from .h_afwijkingen import _ik_sleutel
        mij = _ik_sleutel()
        leeg = [t for t in leeg if t['eigenaar'] in mij]
    afw = open_voor([t['id'] for t in leeg])
    return {'items': sorted([{**t, 'gemeld': t['id'] in afw} for t in leeg], key=lambda t: t['at'], reverse=True), 'afgerond': len(alle),
            'metReden': sum(1 for t in alle if not t['uren'] and (t['geenTijd'] or str(t['id']) in ok)), 'dagen': dagen, 'alles': alles}


@api('ctl.stand')
def ctl_stand(c: Ctx, b: dict) -> dict:
    """Welke onderdelen van Controle deze medewerker ziet."""
    _zet_auth(c)
    return {'kwaliteit': mag_kwaliteit(c), 'directie': is_directie(c.staat), 'facturatie': is_facturatie(c.staat)}


@api('ctl.zonderuren.ok')
def ctl_zonderuren_ok(c: Ctx, b: dict) -> dict:
    """{ids, reden}: het klopt dat hier geen tijd op staat."""
    from .h_afsluiten import GEEN_TIJD
    _zet_auth(c)
    ids, reden = [str(int(x)) for x in b.get('ids') or []], str(b.get('reden') or '')
    if not ids:
        raise ApiFout('Kies een of meer tickets.')
    if reden not in GEEN_TIJD or reden == 'geboekt':
        raise ApiFout('Kies waarom er geen tijd bij hoort.')
    wie = _wie(c)

    def doe(d):
        grens = (datetime.now() - timedelta(days=200)).isoformat()
        for k in [k for k, v in d.items() if str((v or {}).get('at') or '') < grens]:
            d.pop(k)
        for i in ids:
            d[i] = {'reden': reden, 'wie': wie, 'at': _nu()}
    muteer(ZU, doe)
    c.L(f"{len(ids)} ticket(s) zonder uren nagekeken: {GEEN_TIJD[reden].lower()}.")
    return {'ok': len(ids)}


@api('ctl.zonderuren.melden')
def ctl_zonderuren_melden(c: Ctx, b: dict) -> dict:
    """{ids}: de behandelaar moet de tijd nog boeken: per ticket een afwijking op zijn naam (met melding in de app)."""
    _zet_auth(c)
    ids = {int(x) for x in b.get('ids') or []}
    rij = [t for d in (30, 60, 90, 120, 7, 14) if ('af', d) in _CACHE for t in _CACHE[('af', d)][1] if t['id'] in ids] or [t for t in _afgerond(120) if t['id'] in ids]
    rij = list({t['id']: t for t in rij}.values())
    if not rij:
        raise ApiFout('Deze tickets staan niet (meer) in de lijst. Ververs het overzicht.')
    for t in rij:
        melden(bron='zonderuren', sleutel=str(t['id']), klant=t['company'], ticket_id=t['id'], tekst=f"Op ticket {t['number']} ({t['title'][:120]}) staat nog geen tijd.",
               eigenaar={'key': t['eigenaar'], 'name': t['behandelaar']} if t['eigenaar'] else None, oorzaak='Uren ontbreken of kloppen niet', door=_wie(c))
    c.L(f"{len(rij)} ticket(s) zonder uren teruggelegd bij de behandelaar: {', '.join(t['number'] for t in rij)[:300]}.")
    return {'ok': len(rij)}


# ---------------------------------------------------------------- ticket heropenen
def _bezig_status(at):
    return next((p['value'] for p in at.picklists('Tickets').get('status', []) if re.search(r'in progress|in behandeling|bezig', str(p.get('label') or ''), re.I)), None)


def heropen(at, ticket_id: int, reden: str, wie: str) -> dict:
    """Afgerond ticket weer op In Progress, met de reden als interne notitie."""
    from . import h_autotask as A
    from .h_servicedesk import caches_legen, is_afgerond
    t = at.req('GET', f'Tickets/{int(ticket_id)}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    if not is_afgerond(at, t.get('status')):
        raise ApiFout('Dit ticket is niet afgerond.')
    st = _bezig_status(at)
    if st is None:
        raise ApiFout("De status 'In Progress' bestaat niet in Autotask.")
    at.req('PATCH', 'Tickets', {'id': t['id'], 'status': int(st)})
    try:
        A._notitie(at, t['id'], 'Ticket heropend', f'Heropend door {wie}.\nReden: {reden}', A._instellingen(), publish=A.intern_publish(at))
    except ApiFout as e:
        log.info('Notitie bij heropenen van %s: %s', ticket_id, e)
    caches_legen()
    _CACHE.clear()
    return t


@api('sd.heropenen')
def sd_heropenen(c: Ctx, b: dict) -> dict:
    """{id, reden}"""
    from . import h_autotask as A
    _zet_auth(c)
    reden = str(b.get('reden') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom het ticket weer open moet.')
    t = heropen(A._at(), int(b['id']), reden[:1000], _wie(c))
    c.L(f"Ticket {t.get('ticketNumber')} heropend: {reden[:300]}")
    return {}


# ---------------------------------------------------------------- kwaliteitscontrole (lijst B)
KWC = 'kwaliteitscontrole'
PUNTEN = [('uitgevoerd', 'De werkzaamheden zijn uitgevoerd', False), ('vastgelegd', 'Wat er is gedaan en de oplossing staan duidelijk in het ticket', False),
          ('uren', 'De uren zijn volledig en kloppen', True), ('contract', 'Klant, contract en soort ticket kloppen', False),
          ('acties', 'Er staan geen acties meer open', False), ('klant', 'De klant heeft het bevestigd of is geïnformeerd', True)]


def _eis_kwaliteit(c: Ctx) -> None:
    if not mag_kwaliteit(c):
        raise ApiFout('De kwaliteitscontrole is voor de directie en de verantwoordelijken van Level 1.', 403)


def mag_kwaliteit(c: Ctx) -> bool:
    from . import h_autotask as A
    from .h_sdniveau import inrichting
    if is_directie(c.staat):
        return True
    try:
        return A._ik(A._at())['id'] in (inrichting().get('l1Leads') or [])
    except ApiFout:
        return False


@api('kwc.lijst')
def kwc_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_kwaliteit(c)
    items = lees(KWC, ttl=0 if b.get('fresh') else 30).get('items') or []
    grens = (datetime.now() - timedelta(days=90)).isoformat()
    klaar = [i for i in items if i.get('uitkomst') and str(i.get('op') or '') >= grens]
    fout: dict = {}
    for i in klaar:
        for k, v in (i.get('punten') or {}).items():
            if v == 'nee':
                fout[k] = fout.get(k, 0) + 1
    items = sorted(items, key=lambda i: str(i.get('op') or i.get('at') or ''), reverse=True)
    items.sort(key=lambda i: bool(i.get('uitkomst')))   # eerst wat nog beoordeeld moet worden
    return {'items': items,
            'punten': [{'key': k, 'tekst': t, 'nvt': n} for k, t, n in PUNTEN],
            'stand': {'gecontroleerd': len(klaar), 'goed': sum(1 for i in klaar if i['uitkomst'] == 'goed'), 'fout': sorted(({'key': k, 'n': n} for k, n in fout.items()), key=lambda x: -x['n'])}}


def _snoei(d: dict) -> list[dict]:
    grens = (datetime.now() - timedelta(days=400)).isoformat()
    d['items'] = [i for i in d.get('items') or [] if str(i.get('op') or i.get('at') or '') >= grens]
    return d['items']


def _rij(t: dict, wie: str) -> dict:
    return {**{k: t[k] for k in ('number', 'title', 'company', 'behandelaar', 'eigenaar', 'uren')}, 'ticketId': t['id'], 'afgerond': t['at'][:10], 'at': _nu(), 'door': wie}


@api('kwc.steekproef')
def kwc_steekproef(c: Ctx, b: dict) -> dict:
    """{aantal (5), dagen (14)}: willekeurige afgeronde tickets, verdeeld over de behandelaars, die nog niet eerder gecontroleerd zijn."""
    _zet_auth(c)
    _eis_kwaliteit(c)
    n, dagen = max(1, min(int(b.get('aantal') or 5), 25)), max(7, min(int(b.get('dagen') or 14), 90))
    al = {i.get('ticketId') for i in lees(KWC, ttl=0).get('items') or []}
    from .h_afwijkingen import _ik_sleutel
    mij = _ik_sleutel()
    kan = [t for t in _afgerond(dagen, True) if t['id'] not in al and not t['monitoring'] and t['eigenaar'] not in mij]
    if not kan:
        raise ApiFout(f'Er zijn geen afgeronde tickets van de laatste {dagen} dagen die nog niet zijn gecontroleerd.')
    random.shuffle(kan)
    per: dict = {}
    for t in kan:
        per.setdefault(t['eigenaar'], []).append(t)
    gekozen = []
    while len(gekozen) < n and any(per.values()):
        for k in list(per):
            if per[k] and len(gekozen) < n:
                gekozen.append(per[k].pop())
    wie = _wie(c)
    muteer(KWC, lambda d: _snoei(d).extend(_rij(t, wie) for t in gekozen))
    c.L(f'Steekproef kwaliteitscontrole: {len(gekozen)} ticket(s) klaargezet.')
    return {'aantal': len(gekozen)}


@api('kwc.weg')
def kwc_weg(c: Ctx, b: dict) -> dict:
    """{ticketId}: een nog niet beoordeeld ticket uit de steekproef halen."""
    _zet_auth(c)
    _eis_kwaliteit(c)
    muteer(KWC, lambda d: d.update(items=[i for i in d.get('items') or [] if i.get('uitkomst') or i.get('ticketId') != int(b['ticketId'])]))
    return {}


@api('kwc.feiten')
def kwc_feiten(c: Ctx, b: dict) -> dict:
    """{ticketId}: wat de app zelf al kan nakijken: uren, oplossing, open acties en de afvinklijst."""
    from . import h_autotask as A
    from .h_afsluiten import lijst_open, open_punten
    _zet_auth(c)
    _eis_kwaliteit(c)
    at, tid = A._at(), int(b['ticketId'])
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}
    if not t:
        raise ApiFout('Dit ticket bestaat niet meer in Autotask.')
    uren = sum(float(x.get('hoursWorked') or 0) for x in at.query('TimeEntries', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], ['id', 'hoursWorked'], 500))
    return {'oplossing': str(t.get('resolution') or '').strip()[:3000], 'beschrijving': str(t.get('description') or '').strip()[:1500], 'uren': round(uren, 2),
            'contract': bool(t.get('contractID')), 'open': open_punten(at, [tid]).get(tid, []) + [str(i.get('tekst') or i.get('key')) for _, i in lijst_open(tid)]}


@api('kwc.beoordeel')
def kwc_beoordeel(c: Ctx, b: dict) -> dict:
    """{ticketId, punten: {key: 'ja'|'nee'|'nvt'}, tekst, heropenen}: in orde, of terug naar de behandelaar (afwijking op zijn naam en
    zo nodig het ticket weer open)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_kwaliteit(c)
    tid, wie, tekst = int(b['ticketId']), _wie(c), str(b.get('tekst') or '').strip()
    punten = {k: str((b.get('punten') or {}).get(k) or '') for k, _, _ in PUNTEN}
    for k, naam, nvt in PUNTEN:
        if punten[k] not in (('ja', 'nee', 'nvt') if nvt else ('ja', 'nee')):
            raise ApiFout(f"Kies nog een antwoord bij '{naam}'.")
    nee = [naam for k, naam, _ in PUNTEN if punten[k] == 'nee']
    if nee and len(tekst) < 5:
        raise ApiFout('Schrijf kort wat er niet klopt, dan weet de behandelaar wat er moet gebeuren.')
    rij = next((i for i in lees(KWC, ttl=0).get('items') or [] if i.get('ticketId') == tid and not i.get('uitkomst')), None)
    if not rij:
        raise ApiFout('Dit ticket is al beoordeeld, of staat niet meer in de steekproef. Ververs het overzicht.')
    from .h_afwijkingen import _ik_sleutel
    if rij.get('eigenaar') in _ik_sleutel():
        raise ApiFout('Dit is je eigen ticket. Laat een collega de controle doen.')
    weer_open = False
    if nee and b.get('heropenen'):
        at = A._at()
        from .h_servicedesk import is_afgerond
        if is_afgerond(at, (at.req('GET', f'Tickets/{tid}').get('item') or {}).get('status')):   # een collega kan hem al heropend hebben
            heropen(at, tid, f"Kwaliteitscontrole: {tekst}", wie)
            weer_open = True

    def doe(d):
        i = next((i for i in d.get('items') or [] if i.get('ticketId') == tid and not i.get('uitkomst')), None)
        if i:
            i.update(punten=punten, tekst=tekst[:1000], uitkomst='onjuist' if nee else 'goed', wie=wie, op=_nu(), heropend=weer_open)
    muteer(KWC, doe)
    if nee:
        melden(bron='kwaliteit', sleutel=str(tid), klant=rij['company'], ticket_id=tid, door=wie, tekst=f"Ticket {rij['number']}: {tekst}",
               eigenaar={'key': rij['eigenaar'], 'name': rij['behandelaar']} if rij.get('eigenaar') else None)
    c.L(f"Kwaliteitscontrole ticket {rij['number']}: {'niet in orde, terug naar ' + (rij['behandelaar'] or 'de behandelaar') if nee else 'in orde'}"
        + (' en heropend' if weer_open else '') + (f'. {tekst[:300]}' if tekst else '.'))
    return {'uitkomst': 'onjuist' if nee else 'goed'}


# ---------------------------------------------------------------- overdracht (lijst C)
class OverdrachtFout(ApiFout):
    """Mijn ticket gaat naar een ander: de interface vraagt eerst wat er is gedaan en of de uren erop staan."""
    overdracht: dict = {}


def overdracht_eis(at, ids, naar_id: int, naar_rol, gegeven: dict | None) -> list[dict]:
    """Tickets die op mijn naam staan en naar iemand anders gaan. Zonder ingevulde overdracht een OverdrachtFout. Geeft de tickets terug
    waar een overdrachtsnotitie op moet. Alleen je eigen tickets: wie tickets verdeelt hoeft niets in te vullen."""
    from . import h_autotask as A
    try:
        ik = A._ik(at)
    except ApiFout:
        return []
    zelfde = lambda rid, rol: rid == ik['id'] and (not ik.get('shared') or not rol or str(rol) == str(ik.get('role')))  # noqa: E731
    if zelfde(int(naar_id), naar_rol):
        return []
    mijn = []
    ids = [int(x) for x in ids]
    for n in range(0, len(ids), 200):
        for t in at.query('Tickets', [{'op': 'in', 'field': 'id', 'value': ids[n:n + 200]}], ['id', 'ticketNumber', 'title', 'assignedResourceID', 'assignedResourceRoleID'], 200):
            if t.get('assignedResourceID') and zelfde(t['assignedResourceID'], A.rol_van(t)):
                mijn.append(t)
    if not mijn:
        return []
    g = gegeven or {}
    if len(str(g.get('tekst') or '').strip()) >= 10 and g.get('uren'):
        return mijn
    uren: dict = {}
    try:
        for x in at.query('TimeEntries', [{'op': 'in', 'field': 'ticketID', 'value': [t['id'] for t in mijn][:200]}, {'op': 'eq', 'field': 'resourceID', 'value': ik['id']}],
                          ['id', 'ticketID', 'hoursWorked'], 500):
            uren[x['ticketID']] = uren.get(x['ticketID'], 0) + float(x.get('hoursWorked') or 0)
    except ApiFout as e:
        log.info('Uren voor overdracht: %s', e)
    if gegeven is not None:
        raise ApiFout('Schrijf wat er is gedaan en wat er nog moet gebeuren (minstens 10 tekens).' if len(str(g.get('tekst') or '').strip()) < 10
                      else 'Boek eerst je uren, of vink aan dat ze er al op staan.')
    f = OverdrachtFout('Dit ticket staat op jouw naam. Vul eerst de overdracht in.')
    f.overdracht = {'tickets': [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'uren': round(uren.get(t['id'], 0), 2)} for t in mijn]}
    raise f


def overdracht_notitie(c: Ctx, at, tickets: list[dict], naar: str, gegeven: dict | None) -> None:
    from . import h_autotask as A
    tekst = str((gegeven or {}).get('tekst') or '').strip()
    for t in tickets:
        try:
            A._notitie(at, t['id'], f'Overgedragen aan {naar}', f"Overgedragen door {_wie(c)} aan {naar}.\n\n{tekst}", A._instellingen(), publish=A.intern_publish(at))
        except ApiFout as e:
            log.info('Overdrachtsnotitie op %s: %s', t.get('ticketNumber'), e)
            c.L(f"FOUT: ticket {t.get('ticketNumber')} is overgedragen, maar de notitie plaatsen lukte niet: {str(e)[:160]}")


# ---------------------------------------------------------------- periodieke controles (lijst F)
PER = 'periodieke-controles'
RITME = {'dag': ('elke werkdag', 1), 'week': ('elke week', 7), 'maand': ('elke maand', 31), 'kwartaal': ('elk kwartaal', 92)}
CONTROLES = [
    ('fouten', 'dag', 'Mislukte acties en overdrachten nakijken', "Instellingen > Werkt alles? laat zien wat er bij collega's misging.", {'tab': 'instellingen', 'deel': 'werkt'}),
    ('afwijkingen', 'week', 'Open afwijkingen doornemen', 'Heeft elke afwijking een eigenaar en gaat het vooruit?', {'tab': 'controle', 'sub': 'afwijkingen'}),
    ('kwaliteit', 'week', 'Steekproef van afgeronde tickets', 'Maak een steekproef en beoordeel de tickets.', {'tab': 'controle', 'sub': 'kwaliteit'}),
    ('zonderuren', 'week', 'Tickets zonder uren nakijken', 'Is er tijd vergeten, of hoort er geen tijd bij?', {'tab': 'controle', 'sub': 'zonderuren'}),
    ('financieel', 'maand', 'Licenties en contracten vergelijken', 'Klopt wat we inkopen (Pax8, Kaseya) met wat er op de contracten staat? Management > Licenties.', {'tab': 'management'}),
    ('maand', 'maand', 'Vorige maand financieel afsluiten', 'Facturatie > Maand afsluiten.', {'tab': 'facturatie', 'deel': 'maand'}),
    ('rechten', 'kwartaal', 'Nalopen wie wat mag', 'Klopt de lijst nog? Ook doen als iemand een andere functie krijgt of weggaat.', {'tab': 'controle', 'sub': 'rechten'}),
    ('koppelingen', 'kwartaal', 'Alle koppelingen testen', 'Instellingen > Werkt alles? test elk product in een keer.', {'tab': 'instellingen', 'deel': 'werkt'}),
    ('procedures', 'kwartaal', 'Procedures en documentatie bijwerken', 'Kloppen de werkwijzen in Documentatie nog?', {'tab': 'documentatie'}),
]


def periodiek() -> list[dict]:
    d, nu, uit = lees(PER, ttl=60), datetime.now(), []
    for k, ritme, titel, uitleg, naar in CONTROLES:
        x = d.get(k) or {}
        laatst = datetime.fromisoformat(x['at']) if x.get('at') else None
        dagen = RITME[ritme][1]
        if ritme == 'dag':   # in het weekend hoeft het niet
            toen = laatst.date() if laatst else None
            op_tijd = toen == nu.date() or (nu.weekday() >= 5 and toen is not None and (nu.date() - toen).days <= 2)
        else:
            op_tijd = bool(laatst and (nu - laatst).days < dagen)
        uit.append({'key': k, 'titel': titel, 'uitleg': uitleg, 'ritme': RITME[ritme][0], 'soort': ritme, 'naar': naar, 'at': x.get('at') or '', 'wie': x.get('wie') or '',
                    'opmerking': x.get('opmerking') or '', 'nodig': not op_tijd, 'historie': x.get('historie') or []})
    return uit


@api('ctl.periodiek')
def ctl_periodiek(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if b.get('fresh'):
        lees(PER, ttl=0)
    return {'items': periodiek(), 'mag': is_directie(c.staat)}


@api('ctl.vink')
def ctl_vink(c: Ctx, b: dict) -> dict:
    """{key, opmerking?}: deze controle is nu gedaan."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Periodieke controles vinkt de directie af.', 403)
    rij = next((x for x in CONTROLES if x[0] == b.get('key')), None)
    if not rij:
        raise ApiFout('Onbekende controle.')
    wie, opm = _wie(c), str(b.get('opmerking') or '').strip()[:500]

    def doe(d):
        x = d.get(rij[0]) or {}
        d[rij[0]] = {'at': _nu(), 'wie': wie, 'opmerking': opm, 'historie': [{'at': _nu(), 'wie': wie, 'opmerking': opm}, *(x.get('historie') or [])][:12]}
    muteer(PER, doe)
    c.L(f"Controle gedaan: {rij[2]}{'. ' + opm if opm else ''}.")
    return {}


# ---------------------------------------------------------------- wie mag wat
@api('ctl.rechten')
def ctl_rechten(c: Ctx, b: dict) -> dict:
    """Per medewerker wat de app toestaat (uit rechten.py en de gedeelde instellingen), met combinaties die aandacht vragen."""
    from . import h_autotask as A, rechten as R
    from .h_declaratie import instellingen as adm
    from .h_sdniveau import inrichting
    from .h_tijdgoedkeuring import goedkeurder_van, instellingen as tg
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Wie wat mag ziet alleen de directie.', 403)
    at, i, t = A._at(), inrichting(), tg()
    h = lambda m: hashlib.sha256(m.encode('utf-8')).hexdigest()  # noqa: E731
    adressen: dict[str, dict] = {}
    for m in A.echte_resources(at):
        if m.get('email'):
            adressen[m['email'].lower()] = {'naam': m['name'], 'id': m['id']}
    for mail, x in (A._medewerkers() or {}).items():
        oud = adressen.get(mail.lower())
        adressen[mail.lower()] = {'naam': (oud or {}).get('naam') or str((x or {}).get('name') or mail), 'id': (x or {}).get('id') or (oud or {}).get('id')}
    administratie = {a.lower() for a in adm()['administratie']}
    for a in administratie:
        adressen.setdefault(a, {'naam': a, 'id': None})
    keurders = {int(x) for x in [t.get('default'), *(t.get('rules') or {}).values()] if str(x or '').isdigit()}
    uit = []
    for mail, x in adressen.items():
        k, rid = h(mail), x['id']
        r = {'directie': k in R.DIRECTIE, 'facturatie': k in R.FACTURATIE or mail in administratie, 'sales': k in R.SALES_INZIEN, 'pax8': k in R.PAX8_INKOOP,
             'administratie': mail in administratie, 'tijd': rid in keurders, 'changes': k in R.BEHEERDERS or rid in (i.get('approvers') or []),
             'kwaliteit': k in R.DIRECTIE or rid in (i.get('l1Leads') or []), 'l1': rid in (i.get('l1') or []) + (i.get('l1Leads') or []), 'l2': rid in (i.get('l2') or [])}
        let = []
        if r['tijd'] and goedkeurder_van(rid) == rid:
            let.append('Keurt de eigen uren goed.')
        if r['tijd'] and r['facturatie']:
            let.append('Keurt uren goed en ook facturen.')
        uit.append({'naam': x['naam'], 'mail': mail, **r, 'let': let})
    bekend = {h(m) for m in adressen}
    los = (R.DIRECTIE | R.PAX8_INKOOP | R.SALES_INVOEREN) - bekend
    uit.sort(key=lambda r: (not r['directie'], not r['administratie'], r['naam'].lower()))
    return {'mensen': uit, 'onbekend': len(los), 'tijdIngericht': bool(t.get('default') or t.get('rules'))}


# ---------------------------------------------------------------- maandafsluiting (lijst E)
MAAND = 'facturatie-maanden'
MND_BEGIN = '2027-01'   # vanaf deze maand herinnert de app eraan
STAPPEN = [('uren', 'Alle uren zijn goedgekeurd', 'Weken van medewerkers die nog op goedkeuring wachten komen niet op de factuur.'),
           ('zonderuren', 'Tickets zonder uren zijn nagekeken', 'Controle > Tickets zonder uren.'),
           ('afwijkingen', 'Er staan geen afwijkingen meer open', 'Controle > Afwijkingen. Hersteld en nog eens gecontroleerd.'),
           ('indeling', 'De factuurindeling per klant klopt', 'Een totaalfactuur of onderdelen los, zoals met de klant is afgesproken.'),
           ('goedkeuren', 'Alle facturen zijn goedgekeurd', 'Goedkeuren zet de tijdregels in Autotask op Billing Approval.'),
           ('exact', 'Alle facturen staan in Exact en zijn afgevinkt', 'Met het factuurnummer erbij.'),
           ('wijzigingen', 'De abonnementswijzigingen zijn verwerkt in Exact', 'Facturatie > Abonnementswijzigingen.'),
           ('post', 'Approve & Post is gedaan in Autotask', 'Alleen voor wat hier als verwerkt staat. Dit kan Autotask niet via de app.')]
HAND = {'indeling', 'post'}
# Zo staat een stap die nog niet klaar is in de melding en in het logboek
REST = {'uren': 'uren goedkeuren', 'zonderuren': 'tickets zonder uren nakijken', 'afwijkingen': 'open afwijkingen afhandelen', 'indeling': 'factuurindeling nakijken',
        'goedkeuren': 'facturen goedkeuren', 'exact': 'facturen verwerken in Exact', 'wijzigingen': 'abonnementswijzigingen verwerken in Exact', 'post': 'Approve & Post in Autotask'}


def _maand_ok(m) -> str:
    m = str(m or '')
    if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', m):
        raise ApiFout('Onbekende maand.')
    return m


def vorige_maand(nu: date | None = None) -> str:
    nu = nu or date.today()
    return f'{nu.year - 1}-12' if nu.month == 1 else f'{nu.year}-{nu.month - 1:02d}'


def _tellingen(c: Ctx, maand: str, vers: bool) -> dict[str, int | None]:
    """Wat de app zelf kan nakijken: aantal dat nog open staat (0 = klaar, None = niet op te halen)."""
    from . import h_facturatie as F
    from .context import API
    from .h_afwijkingen import alle
    jaar, mnd = int(maand[:4]), int(maand[5:7])
    eind = f'{maand}-{calendar.monthrange(jaar, mnd)[1]:02d}'
    uit: dict = {}

    def probeer(k, fn):
        try:
            uit[k] = fn()
        except Exception as e:  # noqa: BLE001
            log.info('Maandafsluiting (%s): %s', k, e)
            uit[k] = None
    d = F.overzicht('open', vers)
    tot = lambda l: str(l.get('date') or '')[:10] <= eind  # noqa: E731
    uit['uren'] = sum(1 for l in d.get('waiting') or [] if tot(l))
    fact = [f for k in d['customers'] for f in k['invoices'] if any(tot(l) for l in f['lines'])]
    goed = [f for f in fact if f['approved'] and not f['approved']['changed']]
    uit['goedkeuren'] = len(fact) - len(goed) + sum(1 for f in goed if f['approved'].get('atErrors'))
    uit['exact'] = len(fact)
    probeer('afwijkingen', lambda: sum(1 for a in alle(0) if a.get('status') != 'akkoord' and str(a.get('at') or '')[:10] <= eind))
    probeer('zonderuren', lambda: sum(1 for t in ctl_zonderuren(c, {'dagen': 60})['items'] if t['at'][:10] <= eind and not t['monitoring']))
    probeer('wijzigingen', lambda: sum(1 for x in API['lic.mw.lijst'](c, {'month': 'open'}).get('items') or [] if str(x.get('month') or '') <= maand))
    return uit


@api('fa.maand')
def fa_maand(c: Ctx, b: dict) -> dict:
    """{maand? ('JJJJ-MM', standaard vorige maand), fresh?}: de stappen met wat er nog openstaat."""
    _zet_auth(c)
    from .h_facturatie import MAANDEN
    maand = _maand_ok(b.get('maand') or vorige_maand())
    st = lees(MAAND, ttl=0 if b.get('fresh') else 30)
    x = st.get(maand) or {}
    dicht = x.get('dicht')
    tel = {} if dicht else _tellingen(c, maand, bool(b.get('fresh')))
    stappen = []
    for k, t, u in STAPPEN:
        v = (x.get('stappen') or {}).get(k)
        n = tel.get(k)
        stappen.append({'key': k, 'tekst': t, 'uitleg': u, 'hand': k in HAND, 'rest': REST[k], 'open': n, 'vink': v, 'klaar': bool(dicht) or (bool(v) if k in HAND else n == 0)})
    keuze, j, m = [], date.today().year, date.today().month
    for _ in range(12):
        code = f'{j}-{m:02d}'
        keuze.append({'code': code, 'label': f'{MAANDEN[m - 1]} {j}', 'dicht': bool((st.get(code) or {}).get('dicht'))})
        j, m = (j - 1, 12) if m == 1 else (j, m - 1)
    return {'maand': maand, 'label': f'{MAANDEN[int(maand[5:7]) - 1]} {maand[:4]}', 'stappen': stappen, 'dicht': dicht, 'maanden': keuze}


@api('fa.maand.vink')
def fa_maand_vink(c: Ctx, b: dict) -> dict:
    """{maand, key, aan}: een stap die je zelf nakijkt."""
    _zet_auth(c)
    maand, k, wie = _maand_ok(b.get('maand')), b.get('key'), _wie(c)
    if k not in HAND:
        raise ApiFout('Deze stap kijkt de app zelf na.')

    def doe(d):
        x = d.setdefault(maand, {})
        if x.get('dicht'):
            raise ApiFout('Deze maand is al afgesloten.')
        s = x.setdefault('stappen', {})
        if b.get('aan'):
            s[k] = {'wie': wie, 'at': _nu()}
        else:
            s.pop(k, None)
    muteer(MAAND, doe)
    return {}


@api('fa.maand.afsluiten')
def fa_maand_afsluiten(c: Ctx, b: dict) -> dict:
    """{maand, reden?}: staat er nog iets open, dan alleen met een reden."""
    _zet_auth(c)
    d = fa_maand(c, {'maand': b.get('maand'), 'fresh': True})
    if d['dicht']:
        raise ApiFout('Deze maand is al afgesloten.')
    if d['maand'] >= f'{date.today():%Y-%m}':
        raise ApiFout('Deze maand loopt nog. Je kunt hem afsluiten zodra hij voorbij is.')
    rest, reden = [s['rest'] for s in d['stappen'] if not s['klaar']], str(b.get('reden') or '').strip()
    if rest and len(reden) < 5:
        from .h_afsluiten import TochFout
        raise TochFout('Nog niet klaar: ' + '; '.join(rest) + '.')
    wie = _wie(c)
    muteer(MAAND, lambda st: st.setdefault(d['maand'], {}).update(dicht={'wie': wie, 'at': _nu(), 'reden': reden[:500], 'open': rest}))
    c.L(f"Facturatie {d['label']} afgesloten" + (f", terwijl nog openstond: {'; '.join(rest)}" if rest else '') + '.')
    return {}


@api('fa.maand.open')
def fa_maand_open(c: Ctx, b: dict) -> dict:
    """{maand, reden}: een afgesloten maand weer openen."""
    _zet_auth(c)
    maand, reden = _maand_ok(b.get('maand')), str(b.get('reden') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom de maand weer open moet.')
    muteer(MAAND, lambda st: (st.get(maand) or {}).pop('dicht', None))
    from .h_facturatie import MAANDEN
    c.L(f'Facturatie {MAANDEN[int(maand[5:7]) - 1]} {maand[:4]} heropend: {reden[:300]}')
    return {}


# ---------------------------------------------------------------- meldingen
def melding(c: Ctx) -> list[dict]:
    """Directie: periodieke controles die nodig zijn (een keer per week). Facturatie: vorige maand nog niet afgesloten (vanaf de 5e)."""
    uit, nu = [], datetime.now()
    if is_directie(c.staat):
        nodig = [x for x in periodiek() if x['nodig'] and x['soort'] != 'dag']
        if nodig:
            uit.append({'id': f'ctl-{nu:%G%V}', 'kind': 'controle', 'title': f'{len(nodig)} periodieke controle(s) te doen', 'text': '; '.join(x['titel'] for x in nodig)[:240], 'at': '', 'go': 'periodiek'})
    if is_facturatie(c.staat) and nu.day >= 5:
        m = vorige_maand()
        if m >= MND_BEGIN and not (lees(MAAND, ttl=300).get(m) or {}).get('dicht'):
            uit.append({'id': f'maand-{m}-{nu:%V}', 'kind': 'controle', 'title': 'Vorige maand nog niet afgesloten', 'text': 'Facturatie > Maand afsluiten laat zien wat er nog open staat.', 'at': '', 'go': 'facturatie'})
    return uit
