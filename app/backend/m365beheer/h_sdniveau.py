"""Servicedesk in twee niveaus (L1 servicedesk, L2 escalatie), sneller dan Autotask zelf.

- Inrichting (alleen app-beheerder): L1- en L2-queue uit Autotask, wie L1 is (met triageverantwoordelijken), wie L2 is,
  wie changes goedkeurt, tarieven per niveau en de doelen. Gedeeld via de verborgen SharePoint-lijst ('servicedesk-inrichting').
  Geen namen in de code: alles zijn Autotask-resource-id's.
- L1-queue: nieuwe en open tickets in de servicedeskqueue met snelle triage (toewijzen, prioriteit, in bulk) en escaleren naar L2
  (queue + notitie met de reden). Meldingen: `sd.melding` is een lichte opvraging die het scherm elke minuut doet.
- Changes: open change requests met de stemmen; goedkeuren/afkeuren in bulk via TicketChangeRequestApprovals (alleen 'create':
  Autotask laat een stem niet wijzigen via de API).
- Monitoring (app-beheerder en directie): KPI's van het L1/L2-model uit tickets en tijdregels.
Niets opslaan behalve de inrichting.
"""
from __future__ import annotations

import json
import logging
import re
import statistics
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder, is_directie, is_facturatie

log = logging.getLogger('m365beheer')

STANDAARD = {
    'l1Queue': None, 'l2Queue': None,
    'monQueue': None,                       # queue met monitoring-alerts (bijv. 'Monitoring'): apart in de L1-triage, lagere prioriteit
    'l1': [], 'l1Leads': [], 'l2': [], 'approvers': [],
    'l2Keuze': [],                          # Level 1 (standaard EUR 75) die ook als Level 2 mag boeken (EUR 127,50)
    'l2Rollen': [],                         # rollen (id) van Level 2-collega's zonder eigen resource (werken via een gedeelde resource)
    'tariefL1': 75.0, 'tariefL2': 127.5, 'tariefAfter': 127.5,   # after = after hours / emergency, buiten contract
       # uurtarief ex btw (afspraak Justdata): Level 1 support EUR 75, Level 2 support EUR 127,50
    'doelL1': 85,                           # % tickets afgehandeld door L1 (doel 80-90%)
    'triageMin': 15,                        # nieuw ticket moet binnen zoveel minuten opgepakt zijn
    'escalatieMax': 15,                     # % escalaties naar L2
    'doelDeadline': 90,                     # % afgeronde tickets binnen de deadline (dueDateTime)
    'doelReactieMin': 60,                   # eerste reactie binnen zoveel minuten
}
_CACHE: dict = {}
_HERKEN: dict = {}   # apart van _CACHE: blijft staan als lijsten na een wijziging worden geleegd


# Ook Romeinse cijfers ('Level I Support' / 'Level II Support', zo heten ze bij Justdata) en Tier 1/2
L1_NAAM = re.compile(r'(level|tier|niveau)\s*(1|i|one|een)\b|\bl1\b|eerste\s*lijn|1e\s*lijn|first\s*line', re.I)
MON_NAAM = re.compile(r'monitor|alert', re.I)
L2_NAAM = re.compile(r'(level|tier|niveau)\s*(2|ii|two|twee)\b|\bl2\b|tweede\s*lijn|2e\s*lijn|second\s*line|escalat', re.I)


def _herken() -> dict:
    """Wat Autotask zelf al weet (10 min onthouden): de queues 'Level 1 Support' / 'Level 2 Support' (op naam) en wie daarin
    zit (ResourceRoleQueues). Wordt gebruikt zolang de beheerder in de inrichting niets anders heeft gekozen."""
    item = _HERKEN.get('h')
    if item and time.time() - item[0] < 600:
        return item[1]
    uit: dict = {}
    try:
        from . import h_autotask as A
        if A._sleutel() is None:
            return {}
        at = A._at()
        qs = at.picklists('Tickets').get('queueID', [])
        l1 = next((q for q in qs if L1_NAAM.search(str(q.get('label') or ''))), None)
        l2 = next((q for q in qs if L2_NAAM.search(str(q.get('label') or ''))), None)
        mon = next((q for q in qs if MON_NAAM.search(str(q.get('label') or ''))), None)
        if mon:
            uit['monQueue'], uit['monQueueName'] = mon['value'], mon.get('label') or ''
        for sleutel, q in (('1', l1), ('2', l2)):
            if q:
                uit[f'l{sleutel}Queue'] = q['value']
                uit[f'l{sleutel}QueueName'] = q.get('label') or ''
                try:
                    leden = at.query('ResourceRoleQueues', [{'op': 'eq', 'field': 'queueID', 'value': q['value']}], ['resourceID', 'queueID'], 200)
                    uit[f'l{sleutel}Members'] = sorted({x['resourceID'] for x in leden if x.get('resourceID')})
                except ApiFout as e:
                    log.info('Leden van queue %s niet opgehaald: %s', q.get('label'), e)
    except ApiFout as e:
        log.info('Servicedesk-queues herkennen: %s', e)
    _HERKEN['h'] = (time.time(), uit)
    return uit


def inrichting() -> dict:
    w = GEDEELD.lees_raw('servicedesk-inrichting', 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    uit = {**STANDAARD, **d}
    for k in ('tariefL1', 'tariefL2', 'tariefAfter'):   # niet (meer) ingevuld: de afgesproken tarieven
        if uit.get(k) in (None, '', 0):
            uit[k] = STANDAARD[k]
    for k in ('l1', 'l1Leads', 'l2', 'approvers', 'l2Keuze', 'l2Rollen'):
        uit[k] = [int(x) for x in uit.get(k) or [] if str(x).lstrip('-').isdigit()]
    # Niet ingesteld: overnemen uit Autotask (queues op naam, leden uit de queue)
    h = _herken() if not (uit['l1Queue'] and uit['l2Queue'] and uit['monQueue'] and (uit['l1'] or uit['l1Leads']) and uit['l2']) else {}
    uit['auto'] = []
    if not uit['monQueue'] and h.get('monQueue') and h['monQueue'] not in (uit['l1Queue'], uit['l2Queue']):
        uit['monQueue'] = h['monQueue']
        uit['auto'].append(f"monitoring-queue: {h.get('monQueueName')}")
    for n in ('1', '2'):
        if not uit[f'l{n}Queue'] and h.get(f'l{n}Queue'):
            uit[f'l{n}Queue'] = h[f'l{n}Queue']
            uit['auto'].append(f"queue L{n}: {h.get(f'l{n}QueueName')}")
    # Wie in beide queues zit, is een specialist die ook bij L1 meekijkt: die telt als L2
    if not uit['l2'] and h.get('l2Members'):
        uit['l2'] = [x for x in h['l2Members'] if x not in uit['l1Leads'] and x not in uit['l1']]
        uit['auto'].append('medewerkers L2 uit de queue')
    if not uit['l1'] and not uit['l1Leads'] and h.get('l1Members'):
        uit['l1'] = [x for x in h['l1Members'] if x not in uit['l2']]
        uit['auto'].append('medewerkers L1 uit de queue')
    return uit


def niveau(rid) -> str:
    """'l1lead', 'l1', 'l2' of '' voor een Autotask-resource."""
    i = inrichting()
    if rid in i['l1Leads']:
        return 'l1lead'
    if rid in i['l1']:
        return 'l1'
    if rid in i['l2']:
        return 'l2'
    return ''


def rol_info(c: Ctx) -> dict:
    """Wat deze medewerker in de servicedesk mag en ziet."""
    from . import h_autotask as A
    i = inrichting()
    uit = {'niveau': '', 'monitor': is_beheerder(c.staat) or is_directie(c.staat), 'billing': is_facturatie(c.staat),
           'changes': is_beheerder(c.staat), 'ingericht': bool(i['l1Queue'] and i['l2Queue'])}
    try:
        ik = A._ik(A._at())
        uit['niveau'] = niveau(ik['id'])
        uit['changes'] = uit['changes'] or ik['id'] in i['approvers']
    except ApiFout:
        pass
    return uit


# ---------------------------------------------------------------- langlopende tickets (buiten SLA)
def langlopend(vers: bool = False) -> dict:
    """Ticket-id's (als tekst) die langlopend zijn (bijv. een reparatie die weken duurt): nooit een incident, buiten de SLA,
    en ze tellen niet mee in de SLA-cijfers, doorlooptijd en 'over de deadline'. Gedeeld via de verborgen SharePoint-lijst."""
    w = GEDEELD.lees_raw('servicedesk-langlopend', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


@api('sd.langlopend')
def sd_langlopend(c: Ctx, b: dict) -> dict:
    """Tickets als langlopend markeren (of terugzetten). In Autotask: tickettype Service Request (nooit Incident) en de SLA eraf,
    plus een notitie met de reden. Iedereen mag dit (triage)."""
    from . import h_autotask as A
    _zet_auth(c)
    ids = [int(x) for x in b.get('ids') or []]
    if not ids:
        raise ApiFout('Kies minstens één ticket.')
    aan = bool(b.get('on', True))
    reden = str(b.get('reason') or '').strip()
    at = A._at()
    ik = A._ik(at)
    inst = A._instellingen()
    sr = _ticketsoort(at, r'service\s*request|serviceverzoek|verzoek')
    st = langlopend(True)
    fouten, let = [], []
    nrs = {t['id']: t.get('ticketNumber') or str(t['id']) for t in at.query('Tickets', [{'op': 'in', 'field': 'id', 'value': ids}], ['id', 'ticketNumber'], 500)}
    for tid in ids:
        try:
            if aan:
                body = {'id': tid}
                if sr is not None:
                    body['ticketType'] = sr
                at.req('PATCH', 'Tickets', body)
                try:   # SLA eraf; weigert Autotask dat (bijv. SLA vanuit het contract), dan blijft alleen de uitsluiting in de app
                    at.req('PATCH', 'Tickets', {'id': tid, 'serviceLevelAgreementID': None})
                except ApiFout as e:
                    log.info('SLA van ticket %s niet verwijderd: %s', tid, e)
                st[str(tid)] = {'by': ik['name'], 'at': datetime.now().isoformat(timespec='minutes'), 'reason': reden[:300]}
                titel, tekst = f"Langlopend ticket (buiten SLA) - {ik['name']}", 'Gemarkeerd als langlopend: geen incident, valt buiten de SLA.' + (f'\nReden: {reden}' if reden else '')
            else:
                st.pop(str(tid), None)
                titel, tekst = f"Niet meer langlopend - {ik['name']}", 'Ticket telt weer mee in de servicedeskcijfers. Controleer zo nodig de SLA in Autotask.'
        except ApiFout as e:
            fouten.append(f'{nrs.get(tid, tid)}: {str(e)[:150]}')
            continue
        try:   # de wijziging zelf staat er al
            A._notitie(at, tid, titel, tekst, inst)
        except ApiFout as e:
            let.append(f'{nrs.get(tid, tid)}: {str(e)[:150]}')
    GEDEELD.schrijf_raw('servicedesk-langlopend', json.dumps(st))
    _wis_beide()
    from .h_servicedesk import _CACHE as SDC
    SDC.clear()
    c.L(f"{len(ids) - len(fouten)} ticket(s) {'als langlopend gemarkeerd (buiten SLA)' if aan else 'weer normaal'}.")
    if let:
        c.L('FOUT: wel bijgewerkt, maar zonder notitie in Autotask: ' + '; '.join(let[:3]))
    if fouten and len(fouten) == len(ids):
        raise ApiFout('Niet gelukt bij: ' + '; '.join(fouten[:3]))
    return {'ok': len(ids) - len(fouten), 'errors': fouten}


# ---------------------------------------------------------------- inrichting
@api('sd.inrichting')
def sd_inrichting(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    eis_beheerder(c)
    at = A._at()
    pl = at.picklists('Tickets')
    return {'settings': inrichting(), 'queues': pl.get('queueID', []), 'resources': A.echte_resources(at)}


@api('sd.inrichting.set')
def sd_inrichting_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    s = b.get('settings') or {}
    nieuw = {k: s.get(k, STANDAARD[k]) for k in STANDAARD}
    try:
        for k in ('tariefL1', 'tariefL2', 'tariefAfter'):
            nieuw[k] = float(str(nieuw[k]).replace(',', '.')) if nieuw[k] not in (None, '') else None
        for k in ('doelL1', 'triageMin', 'escalatieMax', 'doelDeadline', 'doelReactieMin'):
            nieuw[k] = round(float(str(nieuw[k]).replace(',', '.'))) if nieuw[k] not in (None, '') else STANDAARD[k]
    except ValueError:
        raise ApiFout('Vul bij de tarieven en doelen alleen getallen in.') from None
    if nieuw['l1Queue'] and nieuw['l1Queue'] == nieuw['l2Queue']:
        raise ApiFout('Kies voor L1 en L2 een verschillende queue.')
    if nieuw['monQueue'] and nieuw['monQueue'] in (nieuw['l1Queue'], nieuw['l2Queue']):
        raise ApiFout('De monitoring-queue moet een andere queue zijn dan L1 en L2.')
    GEDEELD.schrijf_raw('servicedesk-inrichting', json.dumps(nieuw))
    _CACHE.clear()
    c.L('Inrichting servicedesk (L1/L2) opgeslagen voor iedereen.')
    return {'settings': inrichting()}


# ---------------------------------------------------------------- queues en triage
LEVERING = re.compile(r'^\s*Levering hardware offerte\b', re.I)


def is_levering(t: dict) -> bool:
    """v2.123.15: hardwareticket uit een offerte (tot v2.123.14 door de app gemaakt): geen servicedeskwerk, dus niet in de queue,
    triage, Monitoring, SLA en klantcijfers. In Voorraad en met zoeken blijft het te vinden.
    v2.137.1: ook een ticket 'Uitvoering offerte ...' waarvan het werk via een project loopt (h_uitvoering)."""
    from .h_uitvoering import via_project
    return bool(LEVERING.match(str((t or {}).get('title') or ''))) or via_project(t)


def _queue_tickets(queue, max_: int = 300) -> list[dict]:
    from . import h_autotask as A
    from .h_servicedesk import _tickets
    if not queue:
        return []
    return [t for t in _tickets(A._at(), [{'op': 'eq', 'field': 'queueID', 'value': int(queue)}], max_) if not t.get('delivery')]


def _sorteer_triage(lijst: list[dict]) -> list[dict]:
    """Eerst nieuw en niet toegewezen, dan over de deadline, dan hoogste prioriteit, dan oudste."""
    hoog = lambda t: bool(re.search(r'crit|high|hoog|urgent|p1|p2', str(t.get('priority')), re.I))  # noqa: E731
    # Langlopende tickets (reparaties e.d.) achteraan: die vragen geen triage
    # Echte tickets (van klanten) altijd vóór monitoring-alerts: die eerst toewijzen
    return sorted(lijst, key=lambda t: (bool(t.get('monitoring')), bool(t.get('longRunning')), not (t.get('isNew') or t.get('unassigned') or t.get('escalated')), not t.get('overdue'), not hoog(t), -(t.get('hours') or 0)))


@api('sd.queue')
def sd_queue(c: Ctx, b: dict) -> dict:
    """De L1- of L2-queue. Voor triage: tellers en de tickets in de juiste volgorde."""
    _zet_auth(c)
    i = inrichting()
    welke = 'l2' if b.get('level') == 'l2' else 'l1'
    q = i['l2Queue'] if welke == 'l2' else i['l1Queue']
    if not q:
        return {'needSetup': True, 'tickets': []}
    sleutel = ('q', welke)
    mq = i.get('monQueue') if welke == 'l1' else None

    def ophalen():
        if mq:   # L1-triage: echte tickets en monitoring-alerts tegelijk ophalen, alerts gemarkeerd
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_t, f_m = ex.submit(_queue_tickets, q), ex.submit(_queue_tickets, mq)
                echt, alerts = f_t.result(), f_m.result()
            return _sorteer_triage([{**t, 'monitoring': False} for t in echt] + [{**t, 'monitoring': True} for t in alerts])
        return _sorteer_triage(_queue_tickets(q))
    # v2.124.3: live verversen (elke 45 s) en openen wachten nooit meer op Autotask als er een beeld is van < 10 min:
    # dat komt direct, bijwerken gebeurt op de achtergrond (was gemiddeld 4,6 s, soms 21 s). Na een wijziging: fresh.
    from .snel import swr
    lijst = swr(_CACHE, sleutel, ophalen, 20, 600, bool(b.get('fresh')))
    grens = i['triageMin'] / 60
    echt = [t for t in lijst if not t.get('monitoring')]
    mon = [t for t in lijst if t.get('monitoring')]
    tel = {'open': len(echt), 'new': sum(1 for t in echt if t.get('isNew')), 'unassigned': sum(1 for t in echt if t.get('unassigned')),
           'escalated': sum(1 for t in echt if t.get('escalated')),
           'overdue': sum(1 for t in echt if t.get('overdue')),
           'triageLate': sum(1 for t in echt if (t.get('isNew') or t.get('unassigned')) and (t.get('hours') or 0) > grens and not t.get('waiting') and not t.get('longRunning')),
           'monitoring': len(mon), 'monitoringOpen': sum(1 for t in mon if t.get('isNew') or t.get('unassigned'))}
    return {'tickets': lijst, 'counts': tel, 'level': welke, 'triageMin': i['triageMin'], 'at': datetime.now().strftime('%H:%M'),
            'members': _leden(welke), 'hidden': verborgen(), 'problems': _problemen()}


def _problemen() -> list[dict]:
    """Open problems (alle queues) met het aantal open incidenten, voor het dashboard (v2.85)."""
    from . import h_autotask as A
    from .h_problem import open_problemen
    try:
        return open_problemen(A._at())
    except ApiFout as e:
        log.info('Problems voor het dashboard: %s', str(e)[:120])
        return []


def te_verdelen(t: dict, verb: dict | None = None) -> bool:
    """'Nieuw / te verdelen' in de L1-queue: één regel voor de bel (sd.melding) en de tegel in het dashboard (audit T7).
    Echte tickets (geen monitoring-alert, niet langlopend, geen verborgen bedrijf) die nieuw zijn (status New), nog geen
    behandelaar hebben of nog op Escalated staan. De interface (QueueDashboard.jsx) gebruikt dezelfde regel."""
    if t.get('monitoring') or t.get('longRunning'):
        return False
    if verb and t.get('companyId') is not None and str(t.get('companyId')) in verb:
        return False
    return bool(t.get('isNew') or t.get('unassigned') or t.get('escalated'))


def verborgen() -> dict:
    """Bedrijven die niet (meer) in het dashboard horen, bijv. een verkocht bedrijf: {companyId: naam} (GEDEELD 'dashboard-verborgen')."""
    try:
        w = GEDEELD.lees_raw('dashboard-verborgen', 300)
        return json.loads(w) if w else {}
    except (ValueError, ApiFout):
        return {}


@api('sd.verberg')
def sd_verberg(c: Ctx, b: dict) -> dict:
    """{companyId, name, on}: een bedrijf in het L1/L2-dashboard verbergen of weer tonen (voor iedereen)."""
    _zet_auth(c)
    cid = str(b.get('companyId') or '').strip()
    if not cid:
        raise ApiFout('Geen bedrijf opgegeven.')
    w = GEDEELD.lees_raw('dashboard-verborgen', 0)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    if b.get('on', True):
        d[cid] = str(b.get('name') or cid)[:120]
    else:
        d.pop(cid, None)
    GEDEELD.schrijf_raw('dashboard-verborgen', json.dumps(d, ensure_ascii=False))
    c.L(f"{b.get('name') or cid} {'verborgen in' if b.get('on', True) else 'weer zichtbaar in'} het servicedeskdashboard.")
    return {'hidden': d}


def _leden(welke: str) -> list[dict]:
    """Medewerkers van een niveau (voor 'toewijzen aan'), met namen uit Autotask (10 min onthouden)."""
    from . import h_autotask as A
    i = inrichting()
    ids = (i['l1Leads'] + i['l1']) if welke == 'l1' else i['l2']
    if not ids:
        return []
    sleutel = ('leden', tuple(ids))
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 600:
        return item[1]
    # per rol bij een gedeelde resource (bijv. Servicedesk met een rol per collega); geen API-gebruikers of inactieve accounts
    uit = [{'id': m['key'], 'name': m['name'], 'lead': m['id'] in i['l1Leads']} for m in A.medewerkers(A._at()) if m['id'] in set(ids)]
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _rol(at, rid: int):
    r = at.query('ResourceServiceDeskRoles', [{'op': 'eq', 'field': 'resourceID', 'value': rid}, {'op': 'eq', 'field': 'isActive', 'value': True}], None, 50)
    return next((x['roleID'] for x in r if x.get('isDefault')), r[0]['roleID'] if r else None)


def _parallel(fn, items, n: int = 4) -> list:
    with ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(fn, items))


@api('sd.triage')
def sd_triage(c: Ctx, b: dict) -> dict:
    """Eén of meer tickets in één keer: toewijzen, prioriteit, status (bijv. In Progress)."""
    from . import h_autotask as A
    _zet_auth(c)
    ids = [int(x) for x in b.get('ids') or []]
    if not ids:
        raise ApiFout('Kies minstens één ticket.')
    at = A._at()
    patch: dict = {}
    rid, rol = None, None
    if b.get('resourceId'):   # 'resource' of 'resource:rol' (gedeelde servicedesk-resource met een rol per collega)
        deel = str(b['resourceId']).split(':')
        rid, rol = int(deel[0]), (int(deel[1]) if len(deel) > 1 and deel[1] else None)
    for k, veld in (('priority', 'priority'), ('status', 'status')):
        if b.get(k) not in (None, ''):
            patch[veld] = int(b[k])
    if not patch and not rid:
        raise ApiFout('Kies wat je wilt wijzigen.')
    over, gegeven = [], b.get('overdracht') if isinstance(b.get('overdracht'), dict) else None
    if rid:   # staat het ticket op jouw naam en gaat het naar een ander: eerst een overdracht (adviesrapport 5.2.4)
        from .h_controle import overdracht_eis
        over = overdracht_eis(at, ids, rid, rol, gegeven)

    def een(tid):
        try:
            if rid:
                A.wijs_ticket_toe(at, tid, rid, patch, rol)
            else:
                at.req('PATCH', 'Tickets', {'id': tid, **patch})
            return {'id': tid, 'ok': True}
        except ApiFout as e:
            return {'id': tid, 'ok': False, 'error': str(e)[:200]}
    res = _parallel(een, ids)
    _wis_beide()
    from .h_servicedesk import _CACHE as SDC
    SDC.clear()
    ok = sum(1 for r in res if r['ok'])
    if over:
        from .h_controle import overdracht_notitie
        goed = {r['id'] for r in res if r['ok']}
        naar = next((m['name'] for m in A.medewerkers(at) if m['key'] == str(b['resourceId'])), None) or next((m['name'] for m in A.medewerkers(at) if m['id'] == rid), 'een collega')
        overdracht_notitie(c, at, [t for t in over if t['id'] in goed], naar, gegeven)
    c.L(f'Tickets verdelen: {ok} ticket(s) bijgewerkt' + (f', {len(res) - ok} niet gelukt' if ok < len(res) else '') + '.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


def escalatie_status(at):
    """Statuswaarde 'Escalated' / 'Geëscaleerd' uit de Autotask-picklist (None als die er niet is)."""
    return next((p['value'] for p in at.picklists('Tickets').get('status', []) if re.search(r'escal|geëscal|geescal', str(p.get('label') or ''), re.I)), None)


@api('sd.snel')
def sd_snel(c: Ctx, b: dict) -> dict:
    """Voor de snelle acties bij elk ticket (Oppakken, Toewijzen, Escaleren): wie ben ik, medewerkers L1 en L2, queues en statussen."""
    from . import h_autotask as A
    _zet_auth(c)
    i = inrichting()
    at = A._at()
    try:
        ik = A._ik(at)
        me = {'id': ik['id'], 'name': ik['name']}
    except ApiFout:
        me = None
    st = at.picklists('Tickets').get('status', [])
    bezig = next((p['value'] for p in st if re.search(r'in progress|in behandeling|bezig', str(p.get('label') or ''), re.I)), None)
    return {'me': me, 'l1Queue': i.get('l1Queue'), 'l2Queue': i.get('l2Queue'), 'l1': _leden('l1') if i.get('l1Queue') else [],
            'l2': _leden('l2') if i.get('l2Queue') else [], 'inProgress': bezig, 'escalated': escalatie_status(at)}


def _wis_beide() -> None:
    """Queues/bel (hier) én Mijn tickets legen na een ticketwijziging (audit T12)."""
    from .h_servicedesk import caches_legen
    caches_legen()


@api('sd.escaleren')
def sd_escaleren(c: Ctx, b: dict) -> dict:
    """Naar L2: queue wijzigen, notitie met de reden (wat L1 al geprobeerd heeft) en optioneel direct aan een L2-collega."""
    from . import h_autotask as A
    _zet_auth(c)
    i = inrichting()
    if not i['l2Queue']:
        raise ApiFout('De L2-queue is nog niet ingericht (Servicedesk > Inrichting).')
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 10:
        raise ApiFout('Schrijf kort waarom het naar L2 moet en wat je al hebt geprobeerd.')
    ids = [int(x) for x in b.get('ids') or []]
    at = A._at()
    ik = A._ik(at)
    inst = A._instellingen()
    patch = {'queueID': int(i['l2Queue'])}
    st_esc = escalatie_status(at)
    if st_esc is not None:   # status 'Escalated': L2 ziet het onder 'Op te pakken'
        patch['status'] = st_esc
    rid, rol = None, None
    if b.get('resourceId'):   # 'resource' of 'resource:rol' (gedeelde servicedesk-resource met een rol per collega)
        deel = str(b['resourceId']).split(':')
        rid, rol = int(deel[0]), (int(deel[1]) if len(deel) > 1 and deel[1] else None)
    if b.get('roleId'):
        rol = int(b['roleId'])

    def een(tid):
        try:
            if rid:
                A.wijs_ticket_toe(at, tid, rid, patch, rol)
            else:
                try:   # nog niemand bij L2: behandelaar eraf, dan staat het bij L2 als 'op te pakken'
                    at.req('PATCH', 'Tickets', {'id': tid, **patch, 'assignedResourceID': None, 'assignedResourceRoleID': None})
                except ApiFout:
                    at.req('PATCH', 'Tickets', {'id': tid, **patch})
        except ApiFout as e:
            return {'id': tid, 'ok': False, 'error': str(e)[:200]}
        try:   # het ticket staat al bij L2: geen notitie is een waarschuwing, geen mislukte escalatie
            A._notitie(at, tid, f"Escalatie naar L2 door {ik['name']}", reden, inst)
        except ApiFout as e:
            return {'id': tid, 'ok': True, 'warning': str(e)[:200]}
        return {'id': tid, 'ok': True}
    res = _parallel(een, ids)
    _wis_beide()
    ok = sum(1 for r in res if r['ok'])
    c.L(f'{ok} ticket(s) geëscaleerd naar L2.')
    zonder = [r['warning'] for r in res if r.get('warning')]
    if zonder:
        c.L(f'FOUT: {len(zonder)} ticket(s) staan wel bij L2, maar de notitie met de reden is niet geplaatst: {zonder[0]} Zet de reden zelf in het ticket.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


@api('sd.terugnaarl1')
def sd_terug(c: Ctx, b: dict) -> dict:
    """L2 zet een ticket terug naar de servicedesk (bijv. met instructie), met notitie."""
    from . import h_autotask as A
    _zet_auth(c)
    i = inrichting()
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 5:
        raise ApiFout('Schrijf de instructie voor de servicedesk.')
    if i.get('l1Queue') in (None, ''):
        raise ApiFout('De L1-queue is nog niet ingericht (Instellingen > Servicedesk); er is niets gewijzigd.')
    at = A._at()
    ik = A._ik(at)
    tid = int(b['id'])
    patch = {'id': tid, 'queueID': int(i['l1Queue'])}
    # audit T4: niet meer 'Escalated' laten staan (telde in L1 als nieuw en opnieuw escaleren kon niet). Met behandelaar = In Progress,
    # zonder behandelaar = New (dan pakt L1 het op). Andere statussen (bijv. wachten) blijven zoals ze zijn.
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}
    st_esc = escalatie_status(at)
    if st_esc is not None and str(t.get('status')) == str(st_esc):
        pl = at.picklists('Tickets').get('status', [])
        patroon = r'in progress|in behandeling|bezig' if t.get('assignedResourceID') else r'^\s*(new|nieuw)\s*$'
        nieuw = next((p['value'] for p in pl if re.search(patroon, str(p.get('label') or ''), re.I)), None)
        if nieuw is not None:
            patch['status'] = nieuw
    at.req('PATCH', 'Tickets', patch)
    A._notitie(at, tid, f"Terug naar de servicedesk ({ik['name']})", tekst, A._instellingen())
    _wis_beide()
    c.L('Ticket teruggezet naar de servicedesk (L1).')
    return {}


@api('sd.melding')
def sd_melding(c: Ctx, b: dict) -> dict:
    """Lichte opvraging voor meldingen (elke minuut): nieuwe/niet toegewezen tickets in de L1-queue en tickets die net aan jou
    zijn toegewezen. Alleen id/nummer/onderwerp/klant/tijd."""
    from . import h_autotask as A
    _zet_auth(c)
    i = inrichting()
    if A._sleutel() is None:
        return {'tickets': [], 'mine': []}
    if not i['l1Queue']:
        return {'tickets': [], 'mine': [], **_bestellingen(c)}
    item = _CACHE.get('melding')
    if item and time.time() - item[0] < (50 if A.DRUK['pct'] < 40 else 170):
        return {**item[1], **_bestellingen(c)}
    if item and time.time() - item[0] < 900:
        # v2.108: nooit laten wachten (elke minuut, 2-25 s): het bekende direct, bijwerken op de achtergrond
        if not _MELD_BEZIG.is_set():
            _MELD_BEZIG.set()

            def werk():
                try:
                    _melding_bereken(c, i)
                except Exception as e:  # noqa: BLE001 - volgende ronde opnieuw
                    log.info('Ticketmeldingen bijwerken niet gelukt: %s', str(e)[:160])
                finally:
                    _MELD_BEZIG.clear()
            threading.Thread(target=achtergrond_fn(werk), daemon=True, name='sd-melding').start()
        return {**item[1], **_bestellingen(c)}
    try:
        return _melding_bereken(c, i)
    except ApiFout as e:
        # v2.124.3: geen verbinding (bijv. internet even weg): stil, de bel probeert het over een minuut opnieuw (was een FOUT met traceback)
        log.info('Ticketmeldingen: %s', str(e)[:160])
        return {**(item[1] if item else {'tickets': [], 'mine': []}), **_bestellingen(c)}


_MELD_BEZIG = threading.Event()


def _melding_bereken(c: Ctx, i: dict) -> dict:
    from . import h_autotask as A
    at = A._at()
    from .h_servicedesk import afgerond_statussen
    klaar = afgerond_statussen(at)   # zelfde 'afgerond' als de ticketlijsten, ook Ready to Invoice (audit T2)
    velden = ['id', 'ticketNumber', 'title', 'companyID', 'createDate', 'status', 'assignedResourceID', 'priority']
    def mijn_recent():
        try:
            ik = A._ik(at)
            recent = (datetime.now(timezone.utc) - timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M:%SZ')
            return A.mijn_tickets(at, ik, [{'op': 'gte', 'field': 'lastActivityDate', 'value': recent}]
                                  + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], velden, 50, False)
        except ApiFout:
            return []
    # Nieuwe tickets = precies wat de L1-queue als 'nieuw of nog niemand' toont (zelfde lijst als sd.queue, zonder monitoring-alerts
    # en langlopende tickets); eerder telde dit een eigen opvraging (14 dagen, alleen zonder behandelaar) en kon het afwijken.
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_mijn = ex.submit(mijn_recent)
        q = _CACHE.get(('q', 'l1'))
        lijst = q[1] if q and time.time() - q[0] < 45 else _queue_tickets(i['l1Queue'])
        verb = verborgen()
        nieuw = [t for t in lijst if te_verdelen(t, verb)]   # zelfde regel als de tegel 'Nieuw / te verdelen' (audit T7)
        mijn = f_mijn.result()
    from .h_management import _in
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in mijn}, ['id', 'companyName'])}
    vorm = lambda t: {'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': bedr.get(t.get('companyID'), ''),  # noqa: E731
                      'created': t.get('createDate') or ''}
    q_vorm = lambda t: {'id': t['id'], 'number': t['number'], 'title': t['title'], 'company': t['company'], 'priority': t.get('priority') or '',  # noqa: E731
                        'isNew': t.get('isNew'), 'unassigned': t.get('unassigned'), 'hours': t.get('hours'), 'contact': t.get('contact') or ''}
    uit = {'tickets': [q_vorm(t) for t in sorted(nieuw, key=lambda t: t.get('hours') or 0)], 'mine': [vorm(t) for t in mijn],
           'lead': False}
    try:   # audit T8: alleen de verdelers (triage) krijgen bel, toast en Windows-melding; zijn er geen verdelers, dan alle L1-leden
        niv = niveau(A._ik(at)['id'])
        uit['lead'] = niv == 'l1lead' or (niv == 'l1' and not i.get('l1Leads'))
    except ApiFout:
        pass
    _CACHE['melding'] = (time.time(), uit)
    return {**uit, **_bestellingen(c)}


def _bestellingen(c: Ctx) -> dict:
    """Sales ziet in de bel hoeveel er besteld moet worden (bestellijst Voorraad)."""
    from .rechten import is_besteller
    if not is_besteller(c.staat):
        return {}
    from .h_voorraad import te_bestellen
    return {'orders': te_bestellen()}


# ---------------------------------------------------------------- changes
def _ticketsoort(at, label_re: str):
    return next((p['value'] for p in at.picklists('Tickets').get('ticketType', []) if re.search(label_re, str(p.get('label') or ''), re.I)), None)


@api('sd.changes')
def sd_changes(c: Ctx, b: dict) -> dict:
    """Open change requests die op een besluit wachten, met de stemmen die er al zijn."""
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicedesk import _link, _tijd
    _zet_auth(c)
    at = A._at()
    soort = _ticketsoort(at, r'change')
    if soort is None:
        return {'tickets': [], 'error': 'Autotask kent geen tickettype Change Request.'}
    pl = at.picklists('Tickets')
    lab = lambda veld: {str(p['value']): p['label'] for p in pl.get(veld, [])}  # noqa: E731
    cas = lab('changeApprovalStatus')
    from .h_servicedesk import afgerond_statussen
    klaar = afgerond_statussen(at)   # zelfde 'afgerond' als de ticketlijsten, ook Ready to Invoice (audit T2)
    open_ = at.query('Tickets', [{'op': 'eq', 'field': 'ticketType', 'value': soort}] + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar],
                     ['id', 'ticketNumber', 'title', 'description', 'companyID', 'createDate', 'status', 'priority', 'changeApprovalStatus',
                      'changeApprovalBoard', 'changeApprovalType', 'assignedResourceID', 'changeInfoField1', 'changeInfoField2', 'changeInfoField3',
                      'changeInfoField4', 'changeInfoField5'], 300)
    wacht = [t for t in open_ if not re.search(r'^approved$|^rejected$|goedgekeurd|afgekeurd', cas.get(str(t.get('changeApprovalStatus')), ''), re.I)]
    stemmen: dict = {}
    for i in range(0, len(wacht), 200):
        for s in at.query('TicketChangeRequestApprovals', [{'op': 'in', 'field': 'ticketID', 'value': [t['id'] for t in wacht[i:i + 200]]}], None, 500):
            stemmen.setdefault(s.get('ticketID'), []).append(s)
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in wacht}, ['id', 'companyName'])}
    mensen = {x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip()
              for x in _in(at, 'Resources', {s.get('resourceID') for l in stemmen.values() for s in l} | {t.get('assignedResourceID') for t in wacht},
                           ['id', 'firstName', 'lastName'])}
    try:
        ik = A._ik(at)['id']
    except ApiFout:
        ik = None
    st, pr = lab('status'), lab('priority')
    uit = []
    for t in wacht:
        c_ = _tijd(t.get('createDate'))
        s = stemmen.get(t['id'], [])
        mijn = next((x for x in s if x.get('resourceID') == ik), None)
        info = [t.get(f'changeInfoField{n}') for n in range(1, 6) if t.get(f'changeInfoField{n}')]
        uit.append({'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': bedr.get(t.get('companyID'), ''),
                    'description': re.sub(r'\n\s*\n+', '\n', (t.get('description') or '').strip())[:1500], 'info': info,
                    'status': st.get(str(t.get('status')), ''), 'priority': pr.get(str(t.get('priority')), ''),
                    'approval': cas.get(str(t.get('changeApprovalStatus')), ''), 'created': c_.astimezone().strftime('%d-%m-%Y') if c_ else '',
                    'assigned': mensen.get(t.get('assignedResourceID'), ''), 'url': _link(at, t['id']),
                    'votes': [{'name': mensen.get(x.get('resourceID'), 'contactpersoon' if x.get('contactID') else ''),
                               'vote': None if x.get('isApproved') is None else bool(x.get('isApproved')), 'note': x.get('approveRejectNote') or ''} for x in s],
                    'myVote': None if not mijn else mijn.get('isApproved'), 'iAmApprover': bool(mijn)})
    uit.sort(key=lambda t: (t['myVote'] is not None, t['created']))
    return {'tickets': uit}


@api('sd.changes.stem')
def sd_changes_stem(c: Ctx, b: dict) -> dict:
    """Goedkeuren of afkeuren in bulk. Autotask laat een stem alleen toevoegen (create), niet wijzigen: staat er al een lege
    stem van jou (lid van het change board), dan wordt die vervangen (verwijderen + toevoegen); lukt dat niet, dan een duidelijke
    melding met de link naar het ticket. NIET getest met een echte Autotask (child-URL en board-regels)."""
    from . import h_autotask as A
    from .h_servicedesk import _link
    _zet_auth(c)
    rol = rol_info(c)
    if not rol['changes']:
        raise ApiFout('Alleen de change-goedkeurders mogen changes goedkeuren of afkeuren.')
    ja = b.get('decision') == 'approve'
    noot = str(b.get('note') or '').strip()[:2000]
    if not ja and len(noot) < 5:
        raise ApiFout('Schrijf bij afkeuren kort waarom.')
    at = A._at()
    ik = A._ik(at)

    def een(tid):
        tid = int(tid)
        body = {'ticketID': tid, 'resourceID': ik['id'], 'isApproved': ja, 'approveRejectNote': noot or ('Goedgekeurd' if ja else '')}
        try:
            try:
                at.req('POST', f'Tickets/{tid}/ChangeRequestApprovals', body)
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                at.req('POST', 'TicketChangeRequestApprovals', body)
            return {'id': tid, 'ok': True}
        except ApiFout as e:
            # Al goedkeurder zonder stem: lege stem vervangen
            bestaand = at.query('TicketChangeRequestApprovals', [{'op': 'eq', 'field': 'ticketID', 'value': tid},
                                                                  {'op': 'eq', 'field': 'resourceID', 'value': ik['id']}], None, 5)
            if bestaand and bestaand[0].get('isApproved') is None:
                try:
                    at.req('DELETE', f"Tickets/{tid}/ChangeRequestApprovals/{bestaand[0]['id']}")
                    at.req('POST', f'Tickets/{tid}/ChangeRequestApprovals', body)
                    return {'id': tid, 'ok': True}
                except ApiFout as e2:
                    e = e2
            log.info('Change-stem op %s niet gelukt: %s', tid, e)
            return {'id': tid, 'ok': False, 'url': _link(at, tid),
                    'error': f'Autotask accepteert de stem niet via de API ({str(e)[:160]}). Stem in Autotask via de link.'}
    res = _parallel(een, b.get('ids') or [])
    ok = sum(1 for r in res if r['ok'])
    c.L(f"{ok} change(s) {'goedgekeurd' if ja else 'afgekeurd'}" + (f', {len(res) - ok} niet gelukt' if ok < len(res) else '') + '.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


# ---------------------------------------------------------------- monitoring (KPI's)
def _uren(a, b_):
    return (b_ - a).total_seconds() / 3600 if a and b_ else None


def _med(l):
    l = [x for x in l if x is not None]
    return round(statistics.median(l), 1) if l else None


def _gem(l):
    l = [x for x in l if x is not None]
    return round(sum(l) / len(l), 1) if l else None


def _pct(a, b_):
    return round(a * 100 / b_, 1) if b_ else None


def _periode(b: dict) -> tuple[datetime, datetime]:
    """[van, tot) als tijden met tijdzone. {from, to} = JJJJ-MM-DD (tot en met, lokale tijd), anders {days} terug vanaf nu."""
    nu = datetime.now().astimezone()
    if b.get('from'):
        try:
            van = datetime.strptime(str(b['from'])[:10], '%Y-%m-%d').astimezone()
            tot = datetime.strptime(str(b.get('to') or nu.strftime('%Y-%m-%d'))[:10], '%Y-%m-%d').astimezone() + timedelta(days=1)
        except ValueError:
            raise ApiFout('Kies een geldige periode (van en tot).')
        if tot <= van:
            raise ApiFout('De einddatum ligt voor de begindatum.')
        if (tot - van).days > 400:
            raise ApiFout('Kies een periode van hooguit een jaar.')
        return van, tot
    dagen = max(1, min(366, int(b.get('days') or 30)))
    return nu - timedelta(days=dagen), nu


def _werkdagen(van: datetime, tot: datetime) -> int:
    """Aantal werkdagen (ma-vr) in [van, tot), hooguit tot nu."""
    tot = min(tot, datetime.now().astimezone())
    d, n = van.astimezone().date(), 0
    while datetime.combine(d, datetime.min.time()).astimezone() < tot:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return max(n, 1)


def _norm_mail(mail: str):
    """Contracturen per week van een medewerker (zelfde bron als de timesheet), anders None."""
    import hashlib
    from . import h_timesheet as T
    mail = str(mail or '').strip().lower()
    if not mail:
        return None
    u = T._uren().get(mail)
    return u if u is not None else T.UREN.get(hashlib.sha256(mail.encode()).hexdigest())


TV = ['id', 'ticketNumber', 'title', 'companyID', 'createDate', 'completedDate', 'status', 'queueID', 'assignedResourceID',
      'completedByResourceID', 'firstResponseDateTime', 'serviceLevelAgreementHasBeenMet', 'dueDateTime', 'priority', 'ticketType']


def _kpi_ophalen(van: datetime, tot: datetime) -> dict:
    """Alles uit Autotask wat de monitoring nodig heeft (los van de berekening, zodat de testmodus alleen dit vervangt)."""
    from . import h_autotask as A
    from .h_management import _in
    at = A._at()
    iso = lambda d: d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')  # noqa: E731
    per = lambda veld: [{'op': 'gte', 'field': veld, 'value': iso(van)}, {'op': 'lt', 'field': veld, 'value': iso(tot)}]  # noqa: E731
    from .h_servicedesk import afgerond_statussen
    klaar = afgerond_statussen(at)   # zelfde 'afgerond' als de ticketlijsten, ook Ready to Invoice (audit T2)
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_nieuw = ex.submit(at.query, 'Tickets', per('createDate'), TV, 5000, 5000)
        f_af = ex.submit(at.query, 'Tickets', per('completedDate'), TV, 5000, 5000)
        f_open = ex.submit(at.query, 'Tickets', [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], TV, 3000, 3000)
        f_tijd = ex.submit(at.query, 'TimeEntries', per('dateWorked'),
                           ['id', 'resourceID', 'hoursWorked', 'hoursToBill', 'isNonBillable', 'ticketID', 'taskID', 'roleID', 'dateWorked'], 10000, 10000)
        nieuw, af, open_, tijd = f_nieuw.result(), f_af.result(), f_open.result(), f_tijd.result()
    nieuw, af, open_ = ([t for t in x if not is_levering(t)] for x in (nieuw, af, open_))   # hardwaretickets tellen niet mee
    bekend = {t['id'] for t in nieuw + af + open_}
    los = _in(at, 'Tickets', {x.get('ticketID') for x in tijd if x.get('ticketID') and x.get('ticketID') not in bekend}, ['id', 'companyID', 'queueID'])
    rids = {t.get(v) for t in nieuw + af + open_ for v in ('assignedResourceID', 'completedByResourceID')} | {x.get('resourceID') for x in tijd}
    res = {}
    for x in _in(at, 'Resources', rids, ['id', 'firstName', 'lastName', 'email']):
        res[x['id']] = {'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(), 'norm': _norm_mail(x.get('email'))}
    cids = {t.get('companyID') for t in nieuw + af + open_ + los}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', cids, ['id', 'companyName'])}
    rollen = {}
    try:
        rollen = {r['id']: float(r.get('hourlyRate') or 0) for r in _in(at, 'Roles', {x.get('roleID') for x in tijd}, ['id', 'hourlyRate'])}
    except ApiFout as e:
        log.info('Rollen/tarieven niet opgehaald: %s', e)
    pl = at.picklists('Tickets')
    lab = lambda veld: {str(p['value']): p.get('label') or '' for p in pl.get(veld, [])}  # noqa: E731
    from .h_wachten import statussen as _wachtstatussen
    wacht = {str(w['value']) for w in _wachtstatussen(at).values() if w}   # zelfde 'wacht' als de ticketlijsten (audit T9)
    return {'i': inrichting(), 'lang': set(langlopend()), 'klaar': {str(k) for k in klaar}, 'wacht': wacht, 'nieuw': nieuw, 'afgerond': af, 'open': open_, 'tijd': tijd,
            'los': {t['id']: t for t in los}, 'res': res, 'bedr': bedr, 'rollen': rollen, 'web': getattr(at, 'web', ''),
            'labels': {'status': lab('status'), 'priority': lab('priority'), 'type': lab('ticketType')}}


def _zelfde_q(a, b) -> bool:
    """Zelfde queue? Autotask en de inrichting geven een queue soms als getal, soms als tekst (audit T9)."""
    return a not in (None, '') and b not in (None, '') and str(a) == str(b)


def _kpi_berekenen(r: dict, van: datetime, tot: datetime) -> dict:
    """Alle cijfers uit de opgehaalde gegevens (geen Autotask hier)."""
    from .h_servicedesk import _tijd
    i, lang, labels = r['i'], r['lang'], r['labels']
    nu = datetime.now(timezone.utc)
    L1 = set(i['l1']) | set(i['l1Leads'])
    L2 = set(i['l2'])
    mon_q = i.get('monQueue')
    lvl = lambda rid: 'l1' if rid in L1 else 'l2' if rid in L2 else 'overig'  # noqa: E731
    naam = lambda rid: (r['res'].get(rid) or {}).get('name') or (f'#{rid}' if rid else '')  # noqa: E731
    telt = lambda t: str(t['id']) not in lang  # noqa: E731   langlopend: buiten SLA, deadline en doorlooptijd
    # audit T9: 'wacht' zoals de ticketlijsten (h_wachten.statussen); alleen zonder die lijst (oude testgegevens) op het label
    wacht = (lambda t: str(t.get('status')) in r['wacht']) if 'wacht' in r else \
        (lambda t: bool(re.search(r'wait|wacht', labels['status'].get(str(t.get('status')), ''), re.I)))  # noqa: E731
    is_alert = lambda t: bool(mon_q) and _zelfde_q(t.get('queueID'), mon_q)  # noqa: E731
    prio = lambda t: labels['priority'].get(str(t.get('priority')), '') or 'Onbekend'  # noqa: E731
    link = lambda tid: f"{r['web']}/Mvc/ServiceDesk/TicketDetail.mvc?ticketId={tid}" if r['web'] else ''  # noqa: E731

    def door(t):   # wie het ticket afhandelde: completedBy, anders de behandelaar
        return t.get('completedByResourceID') or t.get('assignedResourceID')

    def afgehandeld_niveau(t):
        rid = door(t)
        if rid in L1 or rid in L2:
            return lvl(rid)
        if _zelfde_q(t.get('queueID'), i['l2Queue']):
            return 'l2'
        if _zelfde_q(t.get('queueID'), i['l1Queue']):
            return 'l1'
        return 'overig'

    def op_tijd(t):   # True/False/None (geen deadline of langlopend)
        due, af = _tijd(t.get('dueDateTime')), _tijd(t.get('completedDate'))
        if not due or not af or not telt(t):
            return None
        return af <= due

    alerts_nieuw = [t for t in r['nieuw'] if is_alert(t)]
    alerts_af = [t for t in r['afgerond'] if is_alert(t)]
    nieuw = [t for t in r['nieuw'] if not is_alert(t)]
    afgerond = [t for t in r['afgerond'] if not is_alert(t)]
    open_ = [t for t in r['open'] if not is_alert(t)]
    open_ids = {t['id'] for t in open_}
    te_laat = lambda t: t['id'] in open_ids and telt(t) and not wacht(t) and (_tijd(t.get('dueDateTime')) or nu) < nu  # noqa: E731
    binnenkort = lambda t: telt(t) and not wacht(t) and nu <= (_tijd(t.get('dueDateTime')) or nu - timedelta(1)) < nu + timedelta(hours=24)  # noqa: E731

    per_niveau = {k: [t for t in afgerond if afgehandeld_niveau(t) == k] for k in ('l1', 'l2', 'overig')}
    geescaleerd = [t for t in nieuw if _zelfde_q(t.get('queueID'), i['l2Queue']) or afgehandeld_niveau(t) == 'l2']
    doorloop = {k: [_uren(_tijd(t.get('createDate')), _tijd(t.get('completedDate'))) for t in v if telt(t)] for k, v in per_niveau.items()}
    reactie_t = [t for t in afgerond + open_ if t.get('firstResponseDateTime') and telt(t) and (_tijd(t.get('createDate')) or nu) >= van]
    reactie = lambda l: [_uren(_tijd(t.get('createDate')), _tijd(t.get('firstResponseDateTime'))) for t in l]  # noqa: E731
    reactie_doel = (i.get('doelReactieMin') or 60) / 60
    sla = [bool(t.get('serviceLevelAgreementHasBeenMet')) for t in afgerond if t.get('serviceLevelAgreementHasBeenMet') is not None and telt(t)]
    deadline = [op_tijd(t) for t in afgerond]
    deadline = [x for x in deadline if x is not None]
    laat_uren = [_uren(_tijd(t.get('dueDateTime')), _tijd(t.get('completedDate'))) for t in afgerond if op_tijd(t) is False]

    # ---- uren (per medewerker en per niveau), tarief L1/L2 of het tarief van de rol
    tickets_alles = {t['id']: t for t in r['open'] + r['nieuw'] + r['afgerond']}
    tickets_alles.update({k: v for k, v in r['los'].items() if k not in tickets_alles})
    uren = {'l1': 0.0, 'l2': 0.0, 'overig': 0.0}
    factureerbaar = {'l1': 0.0, 'l2': 0.0, 'overig': 0.0}
    omzet = {'l1': 0.0, 'l2': 0.0, 'overig': 0.0}
    mu: dict = {}   # uren per medewerker
    ku: dict = {}   # uren per klant (alleen ticketuren)
    for x in r['tijd']:
        rid, h = x.get('resourceID'), float(x.get('hoursWorked') or 0)
        n = lvl(rid)
        uren[n] += h
        bill = 0.0 if x.get('isNonBillable') else float(x.get('hoursToBill') if x.get('hoursToBill') is not None else h)
        factureerbaar[n] += bill
        tarief = (i['tariefL1'] if n == 'l1' else i['tariefL2'] if n == 'l2' else None) or r['rollen'].get(x.get('roleID')) or 0
        omzet[n] += bill * tarief
        m = mu.setdefault(rid, {'hours': 0.0, 'billable': 0.0, 'tickets': 0.0, 'projects': 0.0, 'other': 0.0, 'revenue': 0.0})
        m['hours'] += h
        m['billable'] += bill
        m['revenue'] += bill * tarief
        m['tickets' if x.get('ticketID') else 'projects' if x.get('taskID') else 'other'] += h
        t = tickets_alles.get(x.get('ticketID'))
        if t and t.get('companyID') is not None:
            k = ku.setdefault(t['companyID'], [0.0, 0.0])
            k[0] += h
            k[1] += bill

    # ---- weken (ISO) in de periode
    wk_labels, d = [], van.astimezone()
    while d < tot:
        if _wk(d) not in wk_labels:
            wk_labels.append(_wk(d))
        d += timedelta(days=1)
    wk_labels = wk_labels[-60:]
    werkdagen = _werkdagen(van, tot)

    # ---- per medewerker
    mw: dict = {}

    def m_(rid):
        return mw.setdefault(rid, {'id': rid, 'name': naam(rid), 'level': lvl(rid), 'resolved': 0, 'open': 0, 'overdueOpen': 0, 'dueSoon': 0, 'waiting': 0,
                                   'onTime': 0, 'late': 0, 'slaMet': 0, 'slaTotal': 0, 'dl': [], 'fr': [], 'frGoal': 0, 'lateH': [], 'weeks': {}, 'klanten': {},
                                   'oldestDays': 0})
    for t in afgerond:
        rid = door(t)
        if not rid:
            continue
        m = m_(rid)
        m['resolved'] += 1
        ot = op_tijd(t)
        if ot is True:
            m['onTime'] += 1
        elif ot is False:
            m['late'] += 1
            m['lateH'].append(_uren(_tijd(t.get('dueDateTime')), _tijd(t.get('completedDate'))))
        if telt(t):
            m['dl'].append(_uren(_tijd(t.get('createDate')), _tijd(t.get('completedDate'))))
            if t.get('serviceLevelAgreementHasBeenMet') is not None:
                m['slaTotal'] += 1
                m['slaMet'] += bool(t.get('serviceLevelAgreementHasBeenMet'))
            if t.get('firstResponseDateTime'):
                fr = _uren(_tijd(t.get('createDate')), _tijd(t.get('firstResponseDateTime')))
                m['fr'].append(fr)
                m['frGoal'] += fr is not None and fr <= reactie_doel
        dt = _tijd(t.get('completedDate'))
        if dt:
            m['weeks'][_wk(dt)] = m['weeks'].get(_wk(dt), 0) + 1
        if t.get('companyID') is not None:
            m['klanten'][t['companyID']] = m['klanten'].get(t['companyID'], 0) + 1
    for t in open_:
        rid = t.get('assignedResourceID')
        if not rid:
            continue
        m = m_(rid)
        m['open'] += 1
        m['overdueOpen'] += te_laat(t)
        m['dueSoon'] += binnenkort(t)
        m['waiting'] += wacht(t)
        if telt(t):
            m['oldestDays'] = max(m['oldestDays'], (nu - (_tijd(t.get('createDate')) or nu)).days)
    for rid in mu:
        if rid:
            m_(rid)
    medewerkers = []
    for rid, m in mw.items():
        u = mu.get(rid) or {'hours': 0.0, 'billable': 0.0, 'tickets': 0.0, 'projects': 0.0, 'other': 0.0, 'revenue': 0.0}
        norm = (r['res'].get(rid) or {}).get('norm')
        beschikbaar = round(norm / 5 * werkdagen, 1) if norm else None
        tot_k = sum(m['klanten'].values())
        top = max(m['klanten'].items(), key=lambda kv: kv[1]) if tot_k else None
        medewerkers.append({
            'id': rid, 'name': m['name'], 'level': m['level'], 'resolved': m['resolved'], 'open': m['open'], 'overdueOpen': m['overdueOpen'],
            'dueSoon': m['dueSoon'], 'waiting': m['waiting'], 'oldestOpenDays': m['oldestDays'],
            'onTime': m['onTime'], 'late': m['late'], 'deadlinePct': _pct(m['onTime'], m['onTime'] + m['late']), 'lateMedianH': _med(m['lateH']),
            'slaPct': _pct(m['slaMet'], m['slaTotal']), 'firstResponseMedianH': _med(m['fr']), 'firstResponseGoalPct': _pct(m['frGoal'], len(m['fr'])),
            'medianHours': _med(m['dl']), 'perDay': round(m['resolved'] / werkdagen, 1),
            'hours': round(u['hours'], 1), 'billable': round(u['billable'], 1), 'billablePct': _pct(u['billable'], u['hours']),
            'ticketHours': round(u['tickets'], 1), 'projectHours': round(u['projects'], 1), 'otherHours': round(u['other'], 1), 'revenue': round(u['revenue'], 2),
            'hoursPerTicket': round(u['tickets'] / m['resolved'], 2) if m['resolved'] else None,
            'normWeek': norm, 'available': beschikbaar, 'utilizationPct': _pct(u['hours'], beschikbaar) if beschikbaar else None,
            'weeks': [m['weeks'].get(w, 0) for w in wk_labels],
            'topCompany': {'name': r['bedr'].get(top[0], ''), 'count': top[1], 'pct': round(top[1] * 100 / tot_k)} if top else None})
    medewerkers.sort(key=lambda m: ({'l1': 0, 'l2': 1, 'overig': 2}[m['level']], -m['resolved'], -m['hours']))

    # ---- per klant
    kl: dict = {}

    def k_(cid):
        return kl.setdefault(cid, {'id': cid, 'name': r['bedr'].get(cid, '') or f'#{cid}', 'created': 0, 'resolved': 0, 'open': 0, 'overdueOpen': 0,
                                   'onTime': 0, 'late': 0, 'slaMet': 0, 'slaTotal': 0, 'dl': [], 'l2': 0, 'alerts': 0, 'prio': {}})
    for t in nieuw:
        if t.get('companyID') is not None:
            k = k_(t['companyID'])
            k['created'] += 1
            k['l2'] += _zelfde_q(t.get('queueID'), i['l2Queue']) or afgehandeld_niveau(t) == 'l2'
            k['prio'][prio(t)] = k['prio'].get(prio(t), 0) + 1
    for t in alerts_nieuw:
        if t.get('companyID') is not None:
            k_(t['companyID'])['alerts'] += 1
    for t in afgerond:
        if t.get('companyID') is None:
            continue
        k = k_(t['companyID'])
        k['resolved'] += 1
        ot = op_tijd(t)
        k['onTime'] += ot is True
        k['late'] += ot is False
        if telt(t):
            k['dl'].append(_uren(_tijd(t.get('createDate')), _tijd(t.get('completedDate'))))
            if t.get('serviceLevelAgreementHasBeenMet') is not None:
                k['slaTotal'] += 1
                k['slaMet'] += bool(t.get('serviceLevelAgreementHasBeenMet'))
    for t in open_:
        if t.get('companyID') is not None:
            k = k_(t['companyID'])
            k['open'] += 1
            k['overdueOpen'] += te_laat(t)
    for cid in ku:
        k_(cid)
    totaal_nieuw = len(nieuw) or 1
    klanten = sorted([{'id': k['id'], 'name': k['name'], 'created': k['created'], 'share': round(k['created'] * 100 / totaal_nieuw, 1),
                       'resolved': k['resolved'], 'open': k['open'], 'overdueOpen': k['overdueOpen'], 'alerts': k['alerts'],
                       'deadlinePct': _pct(k['onTime'], k['onTime'] + k['late']), 'late': k['late'], 'slaPct': _pct(k['slaMet'], k['slaTotal']),
                       'medianHours': _med(k['dl']), 'escalated': k['l2'], 'hours': round((ku.get(k['id']) or [0, 0])[0], 1),
                       'billable': round((ku.get(k['id']) or [0, 0])[1], 1),
                       'priorities': sorted(k['prio'].items(), key=lambda kv: -kv[1])} for k in kl.values()],
                     key=lambda k: (-k['created'], -k['hours'], k['name'].lower()))

    # ---- per prioriteit
    pr: dict = {}
    for t in nieuw:
        pr.setdefault(prio(t), {'priority': prio(t), 'created': 0, 'resolved': 0, 'onTime': 0, 'late': 0, 'dl': [], 'open': 0})['created'] += 1
    for t in afgerond:
        p = pr.setdefault(prio(t), {'priority': prio(t), 'created': 0, 'resolved': 0, 'onTime': 0, 'late': 0, 'dl': [], 'open': 0})
        p['resolved'] += 1
        ot = op_tijd(t)
        p['onTime'] += ot is True
        p['late'] += ot is False
        if telt(t):
            p['dl'].append(_uren(_tijd(t.get('createDate')), _tijd(t.get('completedDate'))))
    for t in open_:
        pr.setdefault(prio(t), {'priority': prio(t), 'created': 0, 'resolved': 0, 'onTime': 0, 'late': 0, 'dl': [], 'open': 0})['open'] += 1
    prioriteiten = sorted([{'priority': p['priority'], 'created': p['created'], 'resolved': p['resolved'], 'open': p['open'],
                            'deadlinePct': _pct(p['onTime'], p['onTime'] + p['late']), 'late': p['late'], 'medianHours': _med(p['dl'])}
                           for p in pr.values()], key=lambda p: -(p['created'] + p['open']))

    # ---- drukte: binnengekomen per weekdag en per uur (lokale tijd)
    weekdag, uur = [0] * 7, [0] * 24
    for t in nieuw:
        d = _tijd(t.get('createDate'))
        if d:
            d = d.astimezone()
            weekdag[d.weekday()] += 1
            uur[d.hour] += 1

    # ---- per week
    weken = {w: {'week': w, 'created': 0, 'resolved': 0, 'l1': 0, 'onTime': 0, 'late': 0} for w in wk_labels}
    for t in nieuw:
        d = _tijd(t.get('createDate'))
        if d and _wk(d) in weken:
            weken[_wk(d)]['created'] += 1
    for t in afgerond:
        d = _tijd(t.get('completedDate'))
        if d and _wk(d) in weken:
            w = weken[_wk(d)]
            w['resolved'] += 1
            w['l1'] += afgehandeld_niveau(t) == 'l1'
            ot = op_tijd(t)
            w['onTime'] += ot is True
            w['late'] += ot is False
    trend = [{**w, 'l1Pct': _pct(w['l1'], w['resolved']), 'deadlinePct': _pct(w['onTime'], w['onTime'] + w['late'])} for w in weken.values()]

    # ---- ticketlijst om op te klikken (klant / medewerker / te laat): afgerond in de periode, nieuw in de periode en alles wat open is
    def kort(t):
        ot = op_tijd(t)
        return {'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'companyId': t.get('companyID'),
                'company': r['bedr'].get(t.get('companyID'), ''), 'by': door(t) if t.get('completedDate') else t.get('assignedResourceID'),
                'byName': naam(door(t) if t.get('completedDate') else t.get('assignedResourceID')),
                'status': labels['status'].get(str(t.get('status')), ''), 'priority': prio(t), 'created': t.get('createDate'), 'completed': t.get('completedDate'),
                'due': t.get('dueDateTime'), 'open': t['id'] in open_ids, 'onTime': ot, 'overdue': te_laat(t), 'waiting': t['id'] in open_ids and wacht(t),
                'longRunning': not telt(t), 'level': afgehandeld_niveau(t) if t.get('completedDate') else lvl(t.get('assignedResourceID')),
                'createdInPeriod': van <= (_tijd(t.get('createDate')) or nu) < tot, 'url': link(t['id'])}
    alle = {t['id']: t for t in nieuw + afgerond + open_}
    lijst = sorted((kort(t) for t in alle.values()), key=lambda x: str(x['created'] or ''), reverse=True)[:5000]

    l1_pct = _pct(len(per_niveau['l1']), len(per_niveau['l1']) + len(per_niveau['l2']))
    esc_pct = _pct(len(geescaleerd), len(nieuw))
    dl_pct = _pct(sum(deadline), len(deadline))
    rc = reactie(reactie_t)
    niet_toegewezen = [t for t in open_ if not t.get('assignedResourceID')]
    over = [t for t in open_ if te_laat(t)]
    oud = sorted([t for t in open_ if telt(t)], key=lambda t: str(t.get('createDate')))[:12]
    doelen = {'l1': i['doelL1'], 'escalation': i['escalatieMax'], 'triageMin': i['triageMin'],
              'deadline': i.get('doelDeadline') or 90, 'firstResponseMin': i.get('doelReactieMin') or 60}
    uit = {
        'days': max(1, round((tot - van).total_seconds() / 86400)), 'from': van.strftime('%Y-%m-%d'), 'to': (tot - timedelta(seconds=1)).strftime('%Y-%m-%d'),
        'workdays': werkdagen, 'at': datetime.now().strftime('%H:%M'), 'ingericht': bool(i['l1Queue'] and i['l2Queue'] and (L1 or L2)), 'goals': doelen,
        'kpi': {'created': len(nieuw), 'resolved': len(afgerond), 'open': len(open_), 'openL1': sum(1 for t in open_ if _zelfde_q(t.get('queueID'), i['l1Queue'])),
                'openL2': sum(1 for t in open_ if _zelfde_q(t.get('queueID'), i['l2Queue'])), 'unassigned': len(niet_toegewezen), 'overdue': len(over),
                'dueSoon': sum(1 for t in open_ if binnenkort(t)), 'waiting': sum(1 for t in open_ if wacht(t)),
                'l1Pct': l1_pct, 'l1Resolved': len(per_niveau['l1']), 'l2Resolved': len(per_niveau['l2']), 'otherResolved': len(per_niveau['overig']),
                'escalated': len(geescaleerd), 'escalationPct': esc_pct,
                'medianHoursL1': _med(doorloop['l1']), 'medianHoursL2': _med(doorloop['l2']), 'medianHours': _med([x for v in doorloop.values() for x in v]),
                'firstResponseMedianH': _med(rc), 'firstResponseAvgH': _gem(rc), 'firstResponseGoalPct': _pct(sum(1 for x in rc if x is not None and x <= reactie_doel), len(rc)),
                'slaPct': _pct(sum(sla), len(sla)), 'deadlinePct': dl_pct, 'onTime': sum(deadline), 'late': len(deadline) - sum(deadline),
                'lateMedianH': _med(laat_uren), 'noDeadline': sum(1 for t in afgerond if op_tijd(t) is None),
                'longRunning': sum(1 for t in open_ if not telt(t)), 'alertsCreated': len(alerts_nieuw), 'alertsResolved': len(alerts_af),
                'customers': sum(1 for k in klanten if k['created']), 'resolvedPerDay': round(len(afgerond) / werkdagen, 1),
                'hours': round(sum(uren.values()), 1), 'billable': round(sum(factureerbaar.values()), 1)},
        'hours': {k: round(v, 1) for k, v in uren.items()}, 'billable': {k: round(v, 1) for k, v in factureerbaar.items()},
        'revenue': {k: round(v, 2) for k, v in omzet.items()},
        'employees': medewerkers, 'customers': klanten, 'priorities': prioriteiten, 'weekday': weekdag, 'hourOfDay': uur,
        'trend': trend, 'weeks': wk_labels, 'tickets': lijst,
        'oldest': [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': r['bedr'].get(t.get('companyID'), ''),
                    'days': (nu - (_tijd(t.get('createDate')) or nu)).days, 'level': 'l2' if _zelfde_q(t.get('queueID'), i['l2Queue']) else 'l1' if _zelfde_q(t.get('queueID'), i['l1Queue']) else '',
                    'assigned': naam(t.get('assignedResourceID')), 'url': link(t['id'])} for t in oud],
    }
    # Signalen in gewone taal
    nl = lambda v: str(v).replace('.', ',')  # noqa: E731
    sig = []
    if dl_pct is not None and dl_pct < doelen['deadline']:
        sig.append(('warn', f"{nl(dl_pct)}% van de afgeronde tickets was op tijd klaar; doel is {doelen['deadline']}%."))
    onder = [m for m in medewerkers if m['level'] != 'overig' and m['deadlinePct'] is not None and m['onTime'] + m['late'] >= 5
             and m['deadlinePct'] < doelen['deadline'] - 10]
    if onder:
        sig.append(('warn', 'Deadlines duidelijk onder het doel: ' + ', '.join(f"{m['name']} {nl(m['deadlinePct'])}%" for m in sorted(onder, key=lambda m: m['deadlinePct'])) + '.'))
    achter = sorted([m for m in medewerkers if m['overdueOpen'] >= 3], key=lambda m: -m['overdueOpen'])
    if achter:
        sig.append(('err', 'Open tickets over de deadline per medewerker: ' + ', '.join(f"{m['name']} {m['overdueOpen']}" for m in achter) + '.'))
    if l1_pct is not None and l1_pct < i['doelL1']:
        sig.append(('warn', f"L1 handelt {nl(l1_pct)}% af; doel is {i['doelL1']}%."))
    if esc_pct is not None and esc_pct > i['escalatieMax']:
        sig.append(('warn', f"{nl(esc_pct)}% van de tickets gaat naar L2 (maximaal {i['escalatieMax']}%)."))
    fr_pct = uit['kpi']['firstResponseGoalPct']
    if fr_pct is not None and fr_pct < 80:
        sig.append(('warn', f"Maar {nl(fr_pct)}% van de tickets kreeg binnen {doelen['firstResponseMin']} minuten een eerste reactie."))
    if niet_toegewezen:
        sig.append(('err' if len(niet_toegewezen) > 5 else 'warn', f'{len(niet_toegewezen)} open ticket(s) zonder behandelaar.'))
    if over:
        sig.append(('err', f'{len(over)} open ticket(s) over de deadline.'))
    if klanten and klanten[0]['created'] >= 10 and klanten[0]['share'] >= 25:
        sig.append(('info', f"{klanten[0]['name']} is goed voor {nl(klanten[0]['share'])}% van alle nieuwe tickets ({klanten[0]['created']})."))
    if not uit['ingericht']:
        sig.append(('info', 'De L1/L2-inrichting is nog niet compleet (Instellingen > Servicedesk): niveaus en queues ontbreken.'))
    uit['signals'] = [{'level': a, 'text': t} for a, t in sig]
    return uit


@api('sd.kpi')
def sd_kpi(c: Ctx, b: dict) -> dict:
    """Servicedeskdoelen en productiviteit over een periode ({days} of {from, to}): deadlines, SLA, eerste reactie, doorlooptijd,
    L1/L2, per medewerker, per klant, per prioriteit, drukte en trend. 5 min onthouden."""
    _zet_auth(c)
    if not (is_beheerder(c.staat) or is_directie(c.staat)):
        raise ApiFout('Monitoring is alleen voor de app-beheerder en de directie.')
    van, tot = _periode(b)
    sleutel = ('kpi', van.strftime('%Y-%m-%d %H') if b.get('from') else int(b.get('days') or 30), tot.strftime('%Y-%m-%d') if b.get('from') else '')
    item = _CACHE.get(sleutel)
    if item and not b.get('fresh') and time.time() - item[0] < 300:
        return item[1]
    begin_t = time.time()
    ruw = _kpi_ophalen(van, tot)
    uit = _kpi_berekenen(ruw, van, tot)
    _CACHE[sleutel] = (time.time(), uit)
    log.info('Servicedesk-KPI %s t/m %s: %d nieuw, %d afgerond, %d tijdregels in %.1f s', uit['from'], uit['to'], len(ruw['nieuw']), len(ruw['afgerond']),
             len(ruw['tijd']), time.time() - begin_t)
    return uit


def _wk(d: datetime) -> str:
    j, w, _ = d.astimezone().isocalendar()
    return f'{j}-W{w:02d}'


@api('sd.tarieven')
def sd_tarieven(c: Ctx, b: dict) -> dict:
    """De uurtarieven van de app (inrichting) naast het uurtarief van de rollen Level 1/Level 2 in Autotask. Met {zetten: true}
    (app-beheerder) worden de rollen in Autotask op de tarieven van de app gezet, zodat Autotask zelf ook goed rekent."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    i = inrichting()
    rollen = A.niveau_rollen(at)
    uit, gedaan = [], []
    for k, label in (('l1', 'Level 1 support'), ('l2', 'Level 2 support')):
        rol = rollen.get(k) or {}
        app_t = float(i['tarief' + k.upper()])
        at_t = rol.get('hourlyRate')
        if b.get('zetten') and rol.get('id') and (at_t is None or abs(float(at_t) - app_t) > 0.005):
            eis_beheerder(c)
            at.req('PATCH', 'Roles', {'id': rol['id'], 'hourlyRate': app_t})
            gedaan.append(f"{rol.get('name')}: EUR {app_t:.2f}")
            at_t = app_t
        uit.append({'level': k, 'label': label, 'app': app_t, 'role': rol.get('name') or '', 'autotask': at_t,
                    'same': at_t is not None and abs(float(at_t) - app_t) < 0.005})
    if gedaan:
        A._NIV.clear()
        c.L('Uurtarief van de rollen in Autotask bijgewerkt: ' + ', '.join(gedaan) + '.')
    return {'rates': uit, 'done': gedaan}

