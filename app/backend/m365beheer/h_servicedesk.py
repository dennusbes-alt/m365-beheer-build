"""Servicedesk (startscherm > Servicedesk): snel een ticket maken, je eigen open tickets met oplossingen uit IT Glue,
en voor de eerste lijn: tickets van de tweede lijn die met bestaande kennis zelf op te pakken zijn.

- Snel ticket: klant, contactpersoon (kiezen, aanmaken of geen), onderwerp, beschrijving. Het ticket staat op jouw naam
  en de ticketregistratie (timer) begint; de tijd komt in Autotask bij boeken of afronden (minimaal een kwartier).
- Mijn tickets: open tickets op jouw naam, met per ticket de best passende kennisdocumenten uit IT Glue.
- Eerste lijn: open tickets van de tweede lijn (instelbaar, alleen de app-beheerder) en tickets zonder behandelaar
  waarvoor IT Glue een passende oplossing heeft.
Alleen lezen uit Autotask, behalve het ticket en de tijdregel die je zelf aanmaakt. Niets opslaan.
"""
from __future__ import annotations

import logging
import re
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timezone

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_tarieven import buiten_keuze, buiten_label
from .h_backup import _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')

_TV = ['id', 'ticketNumber', 'title', 'description', 'status', 'priority', 'companyID', 'contactID', 'assignedResourceID', 'ticketType',
       'createDate', 'lastActivityDate', 'dueDateTime', 'queueID', 'problemTicketID', 'assignedResourceRoleID', 'source']
_CACHE: dict = {}
VERS = 60


def caches_legen() -> None:
    """Na elke ticketwijziging beide lijsten legen: Mijn tickets (hier) en de queues/bel (h_sdniveau), zodat geen lijst nog even
    het oude beeld toont en twee collega's niet hetzelfde ticket oppakken (audit T12)."""
    _CACHE.clear()
    try:
        from .h_sdniveau import _CACHE as C2
        C2.clear()
    except ImportError:
        pass


def _tijd(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _link(at, tid) -> str:
    web = getattr(at, 'web', '')
    return f'{web}/Mvc/ServiceDesk/TicketDetail.mvc?ticketId={tid}' if web else ''


SOORTEN = {'incident': r'incident|storing', 'service': r'service\s*request|serviceverzoek', 'change': r'change|wijziging', 'problem': r'problem|probleem'}


def soort_van(label: str) -> str:
    return next((k for k, p in SOORTEN.items() if re.search(p, label or '', re.I)), '')


@api('sd.soort')
def sd_soort(c: Ctx, b: dict) -> dict:
    """{ids, soort: incident|service|change}: tickettype wijzigen (Incident, Service Request, Wijziging/Change Request)."""
    from . import h_autotask as A
    _zet_auth(c)
    if b.get('soort') not in SOORTEN:
        raise ApiFout('Kies Incident, Service Request of Wijziging.')
    at = A._at()
    w = next((p['value'] for p in at.picklists('Tickets').get('ticketType', []) if re.search(SOORTEN[b['soort']], str(p.get('label') or ''), re.I)), None)
    if w is None:
        raise ApiFout('Autotask kent dit tickettype niet.')
    ids = [int(i) for i in (b.get('ids') or [b.get('id')]) if i]
    fout = []
    for i in ids:
        try:
            at.req('PATCH', 'Tickets', {'id': i, 'ticketType': w})
        except ApiFout as e:
            fout.append(f'{i}: {str(e)[:120]}')
    caches_legen()
    naam = {'incident': 'Incident', 'service': 'Service Request', 'change': 'Wijziging', 'problem': 'Probleem'}[b['soort']]
    c.L(f'{len(ids) - len(fout)} ticket(s) op {naam} gezet.')
    return {'ok': len(ids) - len(fout), 'errors': fout}


def _is_mon(queue) -> bool:
    from .h_ticket import _is_monitoring
    return _is_monitoring(queue)


_ROLLEN: dict = {'t': 0.0, 'n': {}}


def _rolnamen(at, ids: set) -> dict:
    """Namen van Autotask-rollen, 6 uur onthouden: alleen onbekende rollen worden opgevraagd (snelheid L1/L2, v2.104.4)."""
    import time
    from .h_management import _in
    if time.time() - _ROLLEN['t'] > 6 * 3600:
        _ROLLEN.update(t=time.time(), n={})
    nieuw = {i for i in ids if i and i not in _ROLLEN['n']}
    if nieuw:
        for x in _in(at, 'Roles', nieuw, ['id', 'name']):
            _ROLLEN['n'][x['id']] = (x.get('name') or '').strip()
        for i in nieuw:
            _ROLLEN['n'].setdefault(i, '')
    return dict(_ROLLEN['n'])


def afgerond_statussen(at) -> set:
    """Eén definitie van 'afgerond' voor alle lijsten, tellers en meldingen (v2.159, audit T1/T2): Complete (picklist en de instelling
    statusKlaar) plus de statussen voor de administratie (bijv. 'Ready to Invoice', 'Te factureren'): daar heeft de servicedesk niets
    meer mee te maken. Waarden zoals de picklist ze geeft."""
    from . import h_autotask as A
    inst = A._instellingen()
    klaar = set(A._klaar(at, 'Tickets')) | ({inst['statusKlaar']} if inst.get('statusKlaar') else set())
    klaar |= {p['value'] for p in at.picklists('Tickets').get('status', []) if re.search(r'invoic|factur|billing|bill\b', str(p.get('label') or ''), re.I)}
    return klaar


def is_afgerond(at, status) -> bool:
    """Is deze status afgerond (zie afgerond_statussen)? Getal of tekst, zoals Autotask het geeft."""
    return status not in (None, '') and str(status) in {str(x) for x in afgerond_statussen(at)}


def weiger_eindstatus(at, status) -> None:
    """Audit T1: een ticket gaat alleen via de afrondstap naar Afgerond of Ready to Invoice (oplossing, tijd en bij Ready to Invoice
    welke licentie of telefonie wijzigde). Een losse statuskeuze met een eindstatus wordt geweigerd; er wordt dan niets gewijzigd."""
    if is_afgerond(at, status):
        raise ApiFout("Afronden gaat via de afrondstap (knop Afronden, of 'Is het ticket klaar?' bij Tijd boeken): daar vul je de oplossing in "
                      'en bij Ready to Invoice welke licentie of telefonie wijzigde. Er is niets gewijzigd.')


def _tickets(at, filters: list, max_: int = 500) -> list[dict]:
    """Open tickets (status niet afgerond) met namen erbij."""
    from . import h_autotask as A
    klaar = afgerond_statussen(at)
    r = at.query('Tickets', filters + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], _TV, max_, max_)
    from .h_management import _in
    with ThreadPoolExecutor(max_workers=4) as ex:   # bedrijven, medewerkers, contactpersonen en rollen tegelijk (v2.87: contact erbij, zoeken op contactpersoon)
        f_b = ex.submit(_in, at, 'Companies', {t.get('companyID') for t in r}, ['id', 'companyName'])
        f_m = ex.submit(_in, at, 'Resources', {t.get('assignedResourceID') for t in r}, ['id', 'firstName', 'lastName'])
        f_c = ex.submit(_in, at, 'Contacts', {t.get('contactID') for t in r}, ['id', 'firstName', 'lastName', 'emailAddress'])
        f_r = ex.submit(_rolnamen, at, {t.get('assignedResourceRoleID') for t in r})   # v2.104.3: filteren per rol (gedeelde servicedesk-resource)
        bedrijven = {x['id']: x.get('companyName') or '' for x in f_b.result()}
        mensen = {m['id']: f"{m.get('firstName') or ''} {m.get('lastName') or ''}".strip() for m in f_m.result()}
        try:
            contacten = {x['id']: x for x in f_c.result()}
        except ApiFout as e:
            log.info('Contactpersonen bij tickets: %s', str(e)[:120])
            contacten = {}
        try:
            rolnamen = f_r.result()
        except ApiFout:
            rolnamen = {}
    try:   # resources met een servicedeskrol per collega: behandelaar = 'Resource (rol)' en per rol te filteren
        gedeeld = {m['id'] for m in A.medewerkers(at) if m.get('shared')}
    except ApiFout:
        gedeeld = set()
    pl = at.picklists('Tickets')
    lab = lambda veld: {str(p['value']): p['label'] for p in pl.get(veld, [])}  # noqa: E731
    st, pr, qu, ts, bron = lab('status'), lab('priority'), lab('queueID'), lab('ticketType'), lab('source')
    nu = datetime.now(timezone.utc)
    from .h_sdniveau import langlopend, is_levering
    lang = langlopend()
    from .h_afvinklijst import heeft_lijst
    lijsten = heeft_lijst([t['id'] for t in r])
    from .h_licenties import voor_tickets
    lic = voor_tickets()
    from .h_wijzigingen import per_ticket
    mw = per_ticket()
    from .h_voorraad import voor_tickets as _bestel
    from .h_offerteaanvraag import voor_tickets as _offer
    try:
        bestel, offer = _bestel(), _offer()
    except Exception as e:  # noqa: BLE001  (gedeelde lijst onbereikbaar: lijst toch tonen)
        log.info('Bestellingen/offertes per ticket: %s', str(e)[:160])
        bestel, offer = {}, {}
    from .h_wachten import statussen as _wachtstatussen
    wacht = {str(w['value']): k for k, w in _wachtstatussen(at).items() if w}   # wachten op leverancier/derde/collega: niet 'te laat'
    uit = []

    def iso(v):
        x = _tijd(v)
        return x.isoformat() if x else ''
    for t in r:
        c = _tijd(t.get('createDate'))
        rid, rol = t.get('assignedResourceID'), t.get('assignedResourceRoleID')
        rolnaam = rolnamen.get(rol, '') if rid else ''
        naam = mensen.get(rid, '')
        lev = is_levering(t)
        uit.append({'longRunning': str(t['id']) in lang, 'delivery': lev, 'queueId': t.get('queueID'), 'queue': qu.get(str(t.get('queueID')), ''), 'statusId': t.get('status'), 'priorityId': t.get('priority'),
                    'isNew': bool(re.fullmatch(r'\s*(new|nieuw)\s*', st.get(str(t.get('status')), ''), re.I)), 'unassigned': not t.get('assignedResourceID'),
                    'escalated': bool(re.search(r'escal|geëscal|geescal', st.get(str(t.get('status')), ''), re.I)),
                    'monitoring': _is_mon(t.get('queueID')),
                    'hours': round((nu - c).total_seconds() / 3600, 1) if c else None,
                    'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'description': re.sub(r'\n\s*\n+', '\n', (t.get('description') or '').strip())[:1500],   # lege regels (mailhandtekeningen) eruit
                    'company': bedrijven.get(t.get('companyID'), ''), 'companyId': t.get('companyID'), 'status': st.get(str(t.get('status')), ''),
                    'priority': pr.get(str(t.get('priority')), ''), 'assigned': f'{naam} ({rolnaam})' if rid in gedeeld and rolnaam else naam,
                    'assignedName': naam, 'assignedRoleId': rol if rid else None, 'assignedRole': rolnaam,
                    'assignedKey': (f'{rid}:{rol}' if rid in gedeeld and rol else str(rid)) if rid else '',
                    'createdAt': iso(t.get('createDate')), 'lastActivity': iso(t.get('lastActivityDate')), 'dueAt': iso(t.get('dueDateTime')),
                    'source': bron.get(str(t.get('source')), ''),
                    'assignedId': t.get('assignedResourceID'), 'age': (nu - c).days if c else None,
                    'created': c.astimezone().strftime('%d-%m-%Y') if c else '', 'due': (_tijd(t.get('dueDateTime')) or nu).astimezone().strftime('%d-%m-%Y')
                    if t.get('dueDateTime') else '', 'overdue': bool(t.get('dueDateTime') and _tijd(t['dueDateTime']) < nu) and str(t['id']) not in lang and str(t.get('status')) not in wacht and not lev,
                    'waiting': wacht.get(str(t.get('status')), ''), 'license': lic.get(t['id']), 'monthChanges': mw.get(t['id'], 0),
                    'orders': bestel.get(t['id']), 'offers': offer.get(t['id']),
                    'url': _link(at, t['id']), 'type': ts.get(str(t.get('ticketType')), ''), 'kind': soort_van(ts.get(str(t.get('ticketType')), '')), 'checklist': t['id'] in lijsten, 'problemId': t.get('problemTicketID'),
                    'contact': f"{(contacten.get(t.get('contactID')) or {}).get('firstName') or ''} {(contacten.get(t.get('contactID')) or {}).get('lastName') or ''}".strip(),
                    'contactId': t.get('contactID'), 'contactEmail': (contacten.get(t.get('contactID')) or {}).get('emailAddress') or ''})
    uit.sort(key=lambda x: (not x['overdue'], -(x['age'] or 0)))
    return uit


def _met_kennis(tickets: list[dict], n: int = 3) -> list[dict]:
    from .h_itglue import _sleutel, index_achtergrond, zoeken
    if _sleutel() is None:
        return tickets
    if not index_achtergrond():   # IT Glue-kennis wordt nog geladen: tickets nu al tonen, suggesties bij de volgende keer
        for t in tickets:
            t['knowledgeLoading'] = True
        return tickets
    for t in tickets:
        t['knowledge'] = zoeken(f"{t['title']} {t['title']} {t['description']}", t['company'], n, onderwerp=t['title'])
    return tickets


def _opties(c: Ctx) -> dict:
    from . import h_autotask as A
    from .h_itglue import _sleutel
    gekoppeld = A._sleutel() is not None
    from .h_advies import beschikbaar_snel
    ai, ai_bezig = beschikbaar_snel()
    uit = {'configured': gekoppeld, 'admin': is_beheerder(c.staat), 'itglue': _sleutel() is not None, 'ai': ai, 'aiPending': ai_bezig, 'me': None, 'error': ''}
    if not gekoppeld:
        return uit
    from .h_sdniveau import rol_info
    uit['rol'] = rol_info(c)
    try:
        ik = A._ik(A._at())
        uit['me'] = {'id': ik['id'], 'name': ik['name']}
    except ApiFout as e:
        uit['error'] = str(e)
    inst = A._instellingen()
    uit['secondLine'] = inst.get('tweedeLijn') or []
    gezien: dict = {}
    for v in A._klanten().values():
        if v.get('companyId') is not None:
            gezien.setdefault(int(v['companyId']), {'id': int(v['companyId']), 'name': v.get('name') or v.get('tenant') or f"Bedrijf {v['companyId']}"})
    uit['companies'] = sorted(gezien.values(), key=lambda x: x['name'].lower())
    return uit


@api('sd.opties')
def sd_opties(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return _opties(c)


@api('sd.bedrijven')
def sd_bedrijven(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    if len(q) < 2:
        return {'companies': []}
    r = A._at().query('Companies', [{'op': 'contains', 'field': 'companyName', 'value': q}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                      ['id', 'companyName'], 30)
    return {'companies': sorted([{'id': x['id'], 'name': x.get('companyName') or ''} for x in r], key=lambda x: x['name'].lower())}


@api('sd.zoek')
def sd_zoek(c: Ctx, b: dict) -> dict:
    """Zoekbalk bovenin: tickets op nummer, onderwerp of contactpersoon (ook afgeronde) en Autotask-bedrijven, max. 8 per soort."""
    from . import h_autotask as A
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    if len(q) < 3 or A._sleutel() is None:
        return {'tickets': [], 'companies': []}
    at = A._at()
    from .h_zoeken import NUMMER, zoek_tickets
    nummer = NUMMER.search(q)

    def tickets():
        """Zelfde zoekmachine als de zoekbalk bovenin: open en nieuwste tickets eerst (Autotask geeft zelf de oudste eerst)."""
        fout: list = []
        z = zoek_tickets(at, q, fouten=fout)
        st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
        return [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                 'company': z['names'].get(t.get('companyID'), ''), 'contact': z['contacts'].get(t.get('contactID'), ''),
                 'assigned': z['staff'].get(t.get('assignedResourceID'), ''), 'url': _link(at, t['id'])} for t in z['tickets'][:15]]

    def bedrijven():
        if nummer:
            return []
        r = at.query('Companies', [{'op': 'contains', 'field': 'companyName', 'value': q}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                     ['id', 'companyName'], 8)
        return [{'id': x['id'], 'name': x.get('companyName') or ''} for x in r]
    with ThreadPoolExecutor(max_workers=2) as ex:
        ft, fb = ex.submit(tickets), ex.submit(bedrijven)
        uit = {'tickets': [], 'companies': []}
        for k, f in (('tickets', ft), ('companies', fb)):
            try:
                uit[k] = f.result()
            except ApiFout as e:
                log.info('Zoeken in Autotask (%s): %s', k, e)
    return uit


@api('sd.ticket')
def sd_ticket(c: Ctx, b: dict) -> dict:
    """Snel ticket: aanmaken op jouw naam en de ticketregistratie starten (de tijd wordt geboekt bij boeken of afronden)."""
    from . import h_autotask as A
    _zet_auth(c)
    from .h_autotask import _heeft_bedrijf
    company = int(b['companyId']) if _heeft_bedrijf(b) else None
    titel, omschrijving = str(b.get('title') or '').strip(), str(b.get('description') or '').strip()
    if company is None:
        raise ApiFout('Kies de klant.')
    if not titel:
        raise ApiFout('Vul het onderwerp in.')
    at = A._at()
    ik, inst = A._ik(at), A._instellingen()
    t = A._nieuw_ticket(at, company, titel[:250], omschrijving or titel, ik, inst, int(b['contactId']) if b.get('contactId') else None,
                        soort=b['soort'] if b.get('soort') in SOORTEN else None)   # de gekozen soort gaat altijd mee, ook Incident
    # audit T5: hier wordt nog niets in Autotask geboekt; de registratie (concept) begint en wordt bij boeken of afronden één tijdregel
    gestart = True
    try:   # begin van de ticketregistratie (latere acties binnen 20 minuten komen in dezelfde tijdregel)
        from .h_ticketlog import geopend, voeg
        if b.get('started'):
            geopend(t['id'])
        voeg(t['id'], f'Ticket aangemaakt en de vraag vastgelegd: {titel}'[:500], nummer=t.get('number') or '', wacht=True)
    except Exception as e:  # noqa: BLE001
        gestart = False
        log.info('Ticketregistratie starten bij nieuw ticket: %s', e)
        c.L(f'Let op: de ticketregistratie kon niet worden gestart ({e}); boek de tijd zelf bij het ticket.')
    _CACHE.pop(('mijn', ik.get('key') or ik['id']), None)
    c.L(f"Ticket {t['number']} aangemaakt bij {b.get('companyName') or 'de klant'}: {titel}" + (' (registratie gestart; de tijd boek je bij afronden).' if gestart else '.'))
    # 'booked' blijft bestaan voor oudere schermen, maar betekent nu: registratie gestart (er staat nog geen tijd in Autotask)
    return {'ticket': {**t, 'url': _link(at, t['id'])}, 'booked': gestart, 'registration': gestart}


def _mijn(at, ik: dict) -> list[dict]:
    """v2.123.3: alle open tickets die van mij zijn (eigen resource met elke rol, gedeelde resource met mijn rol, en waar ik meewerk)."""
    from . import h_autotask as A
    inst = A._instellingen()
    klaar = A._klaar(at, 'Tickets') | ({inst['statusKlaar']} if inst.get('statusKlaar') else set())
    klaar |= {p['value'] for p in at.picklists('Tickets').get('status', []) if re.search(r'invoic|factur|billing|bill\b', str(p.get('label') or ''), re.I)}
    ids = A.mijn_tickets(at, ik, [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], ['id'])
    mee = {t['id'] for t in ids if t.get('_meewerken')}
    alle = sorted(t['id'] for t in ids if t.get('id') is not None)
    uit = []
    for i in range(0, len(alle), 400):
        uit += _tickets(at, [{'op': 'in', 'field': 'id', 'value': alle[i:i + 400]}])
    for t in uit:
        if t.get('id') in mee:
            t['meewerken'] = True
    return uit


@api('sd.mijn')
def sd_mijn(c: Ctx, b: dict) -> dict:
    """Open tickets op jouw naam, met oplossingen uit IT Glue."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    s = ('mijn', ik.get('key') or ik['id'])

    def ophalen():
        begin = time.time()
        lijst = _met_kennis(_mijn(at, ik))
        log.info('Servicedesk mijn tickets: %d in %.1f s', len(lijst), time.time() - begin)
        return {'tickets': lijst, 'me': ik['name'], 'at': datetime.now().strftime('%H:%M')}
    # v2.124.3: bekend beeld (< 10 min) direct, bijwerken op de achtergrond (duurde 10-17 s)
    from .snel import swr
    return swr(_CACHE, s, ophalen, VERS, 600, bool(b.get('fresh')))


@api('sd.eerstelijn')
def sd_eerstelijn(c: Ctx, b: dict) -> dict:
    """Tickets van de tweede lijn (en zonder behandelaar) waarvoor IT Glue een oplossing heeft: de eerste lijn kan ze oppakken."""
    from . import h_autotask as A
    from .h_itglue import _sleutel
    _zet_auth(c)
    tweede = [int(x) for x in A._instellingen().get('tweedeLijn') or []]
    if not tweede:
        return {'needSetup': True, 'tickets': [], 'itglue': _sleutel() is not None}
    s = ('eerste', tuple(tweede))
    item = _CACHE.get(s)
    if item and not b.get('fresh') and time.time() - item[0] < VERS * 3:
        return _met_triage(item[1])
    at = A._at()
    with ThreadPoolExecutor(max_workers=2) as ex:
        a = ex.submit(achtergrond_fn(_tickets), at, [{'op': 'in', 'field': 'assignedResourceID', 'value': tweede}])
        z = ex.submit(achtergrond_fn(_tickets), at, [{'op': 'notExist', 'field': 'assignedResourceID'}], 200)
        lijst = a.result()
        try:
            lijst += [dict(t, unassigned=True) for t in z.result()]
        except ApiFout as e:
            log.info('Tickets zonder behandelaar: %s', e)
    lijst = _met_kennis(lijst)
    uit = {'tickets': lijst, 'checked': len(lijst), 'itglue': _sleutel() is not None, 'at': datetime.now().strftime('%H:%M')}
    _CACHE[s] = (time.time(), uit)
    return _met_triage(uit)


_TRIAGE: dict = {}


def _met_triage(uit: dict) -> dict:
    """AI-beoordeling 'kan de eerste lijn dit?' op de achtergrond; het scherm vraagt na een paar seconden opnieuw."""
    from .h_advies import beschikbaar, triage
    lijst = uit['tickets']
    if not lijst or not beschikbaar():
        return {**uit, 'ai': False, 'tickets': _sorteer([t for t in lijst if t.get('knowledge')])}
    s = tuple(sorted(t['id'] for t in lijst))
    job = _TRIAGE.get(s)
    if job is None or (job.done() and job.exception() is not None and time.time() - getattr(job, 't', 0) > 120):
        from .clients import ACHTER_POOL
        job = _TRIAGE[s] = ACHTER_POOL.submit(achtergrond_fn(triage), lijst)
        job.t = time.time()
    if not job.done():
        return {**uit, 'ai': True, 'triageBusy': True, 'tickets': _sorteer([t for t in lijst if t.get('knowledge')])}
    try:
        oordeel = job.result()
    except Exception as e:  # noqa: BLE001
        return {**uit, 'ai': True, 'triageError': str(e)[:200], 'tickets': _sorteer([t for t in lijst if t.get('knowledge')])}
    met = [{**t, 'triage': oordeel.get(t['id'])} for t in lijst]
    return {**uit, 'ai': True, 'tickets': _sorteer([t for t in met if t.get('knowledge') or (t.get('triage') or {}).get('eersteLijn')])}


def _sorteer(lijst: list[dict]) -> list[dict]:
    return sorted(lijst, key=lambda t: (-(bool((t.get('triage') or {}).get('eersteLijn')) + bool(t.get('knowledge'))),
                                        -max([k['score'] for k in t.get('knowledge') or []] or [0])))


# ---------------------------------------------------------------- acties op een ticket (tijd boeken, notitie, status)
def _ticket(at, tid: int) -> dict:
    t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    return t


@api('sd.statussen')
def sd_statussen(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    klaar = {str(x) for x in afgerond_statussen(at)}   # ook Ready to Invoice: afronden gaat via de afrondstap (audit T1)
    pl = at.picklists('Tickets')
    return {'statuses': [{'value': p['value'], 'label': p['label'], 'done': str(p['value']) in klaar} for p in pl.get('status', [])],
            'priorities': [{'value': p['value'], 'label': p['label']} for p in pl.get('priority', [])], 'end': A.eindstatussen(at)}


def al_beschreven(at, t: dict) -> str:
    """Wat er al in het ticket staat (feedback: bij afronden of tijd boeken niet nog eens hetzelfde typen): de oplossing, anders
    de nieuwste notitie, anders de beschrijving; anders 'Afgehandeld: <onderwerp>'."""
    if len(str(t.get('resolution') or '').strip()) >= 5:
        return str(t['resolution']).strip()
    try:
        n = at.query('TicketNotes', [{'op': 'eq', 'field': 'ticketID', 'value': t['id']}], ['id', 'title', 'description', 'createDateTime'], 200)
        n = [x for x in n if len(str(x.get('description') or '').strip()) >= 5 and not str(x.get('title') or '').startswith('(verwijderd)')]
        if n:
            x = max(n, key=lambda x: str(x.get('createDateTime') or ''))
            return re.sub(r'\n{3,}', '\n\n', str(x['description']).strip())
    except ApiFout as e:
        log.info('Notities voor de omschrijving niet opgehaald: %s', e)
    if len(str(t.get('description') or '').strip()) >= 5:
        return str(t['description']).strip()[:2000]
    return f"Afgehandeld: {t.get('title') or 'ticket'}"


@api('sd.afsluiten')
def sd_afsluiten(c: Ctx, b: dict) -> dict:
    """Meerdere tickets in één keer afronden. Per ticket: oplossing (in het ticket), tijd op jouw naam (met de oplossing als
    omschrijving) en de eindstatus: 'complete' (incident) of 'invoice' (Ready to Invoice: licentiewijziging, voor de factuur)."""
    from . import h_autotask as A
    _zet_auth(c)
    items = [x for x in (b.get('items') or []) if isinstance(x, dict)]
    if not items:
        raise ApiFout('Kies minstens één ticket.')
    for x in items:
        # oplossing leeg = wat al in het ticket staat (al_beschreven); 0 minuten = geen tijd (bijv. een mededeling)
        if not 0 <= int(x.get('minutes') or 0) <= 960:
            raise ApiFout('Vul bij elk ticket de tijd in (0 tot 960 minuten).')
        x['_start'] = _start_lokaal(x.get('start'), int(x.get('minutes') or 0))
        if x.get('end') not in ('complete', 'invoice'):
            raise ApiFout('Kies bij elk ticket Complete of Ready to Invoice.')
    at = A._at()
    ik, inst = A._ik(at), A._instellingen()
    eind = A.eindstatussen(at, inst)
    for soort in {x['end'] for x in items}:
        if eind.get(soort) is None:
            raise ApiFout("De status 'Ready to Invoice' bestaat niet in Autotask." if soort == 'invoice' else 'Er is geen afgeronde status gevonden in Autotask.')

    from .h_afsluiten import na_afronden, open_punten, punten_eis, zonder_tijd
    open_ = open_punten(at, [x['id'] for x in items if not x.get('toch')])

    def een(x):
        """Eén ticket; een ticket dat nog niet klaar is houdt de andere niet tegen. Is de tijd al geboekt, dan zegt de melding dat erbij."""
        nr, geboekt = str(x.get('number') or ''), False
        try:
            from .h_telproc import eis_klaar
            eis_klaar(x['id'], ('contract',) if x['end'] == 'invoice' else ())   # vaste werkwijze en afvinklijst: eerst alle stappen klaar
            punten_eis(open_.get(int(x['id'])), x.get('toch'))
            geen = '' if int(x.get('minutes') or 0) else zonder_tijd(at, x['id'], x.get('reden'))
            if x['end'] == 'invoice':   # welke licentie/telefonie? anders geen Ready to Invoice
                from .h_licenties import afronden_controleren
                x['_changes'] = afronden_controleren(x['id'], x.get('changes'))
            t = _ticket(at, x['id'])
            nr = t.get('ticketNumber') or nr
            tekst = str(x.get('text') or '').strip()
            if len(tekst) < 5:
                tekst = al_beschreven(at, t)
            niv = x.get('niveau') if x.get('niveau') in ('l1', 'l2') else None
            if int(x.get('minutes') or 0):   # audit B2: eerst de week controleren (vóór opnemen, boeken en afronden)
                from .h_tijdgoedkeuring import eis_open_voor
                eis_open_voor(ik, x.get('_start') or datetime.now(timezone.utc))
            let: list[str] = []
            if int(x.get('minutes') or 0):   # geen tijd: alleen afronden; een concept-registratie vervalt dan hieronder
                if x.get('_start') is not None:   # achteraf: losse tijdregel op die datum/tijd
                    r = A._tijdregel(at, {'id': t['id'], 'assignedResourceroleID': t.get('assignedResourceRoleID') or t.get('assignedResourceroleID')}, ik, int(x['minutes']),
                                     tekst[:31000], inst, start=x['_start'], niveau=niv, buiten=buiten_keuze(x.get('outside')))
                    let += [r['let']] if (r or {}).get('let') else []
                else:
                    _handmatig(at, t, ik, int(x['minutes']), tekst, inst, niv, buiten=buiten_keuze(x.get('outside')), let=let)
                geboekt = True
                for w in let:
                    c.L(f'FOUT: ticket {nr}: {w}')
            at.req('PATCH', 'Tickets', {'id': t['id'], 'status': eind[x['end']], 'resolution': (tekst[:7700] + (f'\n\n{geen}' if geen else ''))[:7900]})
            from .h_ticketlog import los, klok_reset
            los(str(int(t['id'])), True)   # afgerond: nergens meer 'je werkt aan'
            klok_reset('ticket', t['id'])   # en de timer weg, ook bij afronden zonder tijd of met tijd achteraf (audit T3)
            wijz = []
            if x.get('_changes'):
                from .h_licenties import afronden_vastleggen
                try:
                    wijz = afronden_vastleggen(c, at, t['id'], x['_changes'])
                except Exception as e:  # noqa: BLE001 - het ticket is al afgerond
                    log.info('Wijziging vastleggen %s: %s', nr, e)
                    c.L(f'FOUT: ticket {nr} is afgerond, maar de wijziging vastleggen lukte niet: {str(e)[:200]}')
            na_afronden(c, t['id'], x['end'])
            return {'id': x['id'], 'number': nr, 'ok': True, 'end': x['end'], 'changes': wijz}
        except Exception as e:  # noqa: BLE001 - één ticket houdt de rest niet tegen
            log.info('Ticket %s afronden: %s', nr or x['id'], e)
            tekst_ = str(e) if isinstance(e, ApiFout) else f'onverwachte fout ({type(e).__name__})'
            if geboekt:
                tekst_ = f"de tijd is geboekt, maar afronden lukte niet: {tekst_} Rond het ticket zo nog af en kies daarbij 'Geen tijd'"
            return {'id': x['id'], 'number': nr, 'ok': False, 'booked': geboekt, 'error': f"Ticket {nr or x['id']}: {tekst_}"[:600], 'toch': bool(getattr(e, 'toch', False))}
    with ThreadPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(een, items))
    caches_legen()
    goed = [r for r in res if r['ok']]
    if goed:
        n_inv = sum(1 for r in goed if r['end'] == 'invoice')
        c.L(f"{len(goed)} ticket(s) afgerond ({len(goed) - n_inv} Complete, {n_inv} Ready to Invoice), met oplossing"
            + (' en tijd' if any(int(x.get('minutes') or 0) for x in items) else '') + ': '
            + ', '.join(r['number'] for r in goed if r['number']) + '.')
    return {'results': res, 'ok': len(goed), 'failed': len(res) - len(goed)}


@api('sd.tijd')
def sd_tijd(c: Ctx, b: dict) -> dict:
    """Tijd boeken op een ticket (op jouw naam), met omschrijving; optioneel ook als notitie en/of een nieuwe status."""
    from . import h_autotask as A
    _zet_auth(c)
    minuten, tekst = int(b.get('minutes') or 0), str(b.get('text') or '').strip()
    if minuten <= 0 or minuten > 960:
        raise ApiFout('Vul de tijd in minuten in (1 tot 960).')
    start = _start_lokaal(b.get('start'), minuten)   # achteraf boeken: datum + begintijd (lokale tijd), anders tot nu
    at = A._at()
    ik, inst = A._ik(at), A._instellingen()
    t = _ticket(at, b['id'])
    from .h_tijdgoedkeuring import eis_open_voor
    eis_open_voor(ik, start or datetime.now(timezone.utc))   # audit B2: geen tijd in een ingediende/goedgekeurde week (vóór opnemen en boeken)
    eind_keuze = b.get('end') if b.get('end') in ('complete', 'invoice') else None
    st = None
    if eind_keuze:   # eerst controleren, zodat er bij een ontbrekende status ook geen tijd geboekt wordt
        from .h_afsluiten import eis
        eis(at, t['id'], eind_keuze, b.get('toch'))
        st = A.eindstatussen(at, inst).get(eind_keuze)
        if st is None:
            raise ApiFout("De status 'Ready to Invoice' bestaat niet in Autotask; er is niets geboekt." if eind_keuze == 'invoice' else 'Er is geen afgeronde status gevonden in Autotask; er is niets geboekt.')
    elif b.get('status') not in (None, ''):   # 'Status daarna' mag geen eindstatus zijn (audit T1); controleren vóór het boeken
        weiger_eindstatus(at, b['status'])
    wijz = []
    if eind_keuze == 'invoice':   # welke licentie/telefonie is er gewijzigd? (vóór het boeken)
        from .h_licenties import afronden_controleren
        wijz = afronden_controleren(t['id'], b.get('changes'))
    if len(tekst) < 5:   # niets ingevuld: wat al in het ticket staat (niet nog eens typen)
        tekst = al_beschreven(at, t)
    niv = b.get('niveau') if b.get('niveau') in ('l1', 'l2') else None
    let: list[str] = []   # de tijd staat er: wat daarna niet lukt is een waarschuwing, geen fout (anders boekt iemand hem nog een keer)

    def daarna(wat: str, doe):
        try:
            return doe()
        except Exception as e:  # noqa: BLE001
            log.info('Na tijd boeken op ticket %s: %s: %s', t.get('ticketNumber'), wat, e)
            let.append(f"{wat} lukte niet: {str(e)[:200] if isinstance(e, ApiFout) else type(e).__name__}")
            return None
    if start is not None:   # losse tijdregel op die datum; een lopende registratie (vandaag) blijft gewoon doorlopen
        r_ = A._tijdregel(at, {'id': t['id'], 'assignedResourceroleID': t.get('assignedResourceRoleID') or t.get('assignedResourceroleID')}, ik, minuten,
                     tekst[:31000], inst, start=start, niveau=niv, buiten=buiten_keuze(b.get('outside')))
        if (r_ or {}).get('let'):
            let.append(r_['let'])
        samen = 0
    else:
        samen = _handmatig(at, t, ik, minuten, tekst, inst, niv, buiten=buiten_keuze(b.get('outside')), let=let)
    wanneer = f" op {start.astimezone().strftime('%d-%m-%Y %H:%M')}" if start is not None else ''
    gedaan = [f'{minuten} minuten geboekt{wanneer}' + buiten_label(b.get('outside')) + (' als Level 1' if niv == 'l1' else ' als Level 2' if niv == 'l2' else '') + (f' (inclusief de lopende registratie van {samen} min)' if samen else '')]
    if b.get('klok') or start is None or eind_keuze:   # geboekt (of afgerond, ook achteraf: audit T3): de timer van dit ticket begint opnieuw
        from .h_ticketlog import klok_reset
        daarna('de timer terugzetten', lambda: klok_reset('ticket', t['id']))
    if b.get('note') and daarna('de notitie', lambda: A._notitie(at, t['id'], f"Werkzaamheden {ik['name']}", tekst, inst) or True):
        gedaan.append('notitie toegevoegd')
    if eind_keuze is None and b.get('status') not in (None, '', t.get('status')) \
            and daarna('de status wijzigen', lambda: (at.req('PATCH', 'Tickets', {'id': t['id'], 'status': int(b['status'])}), True)[1]):
        gedaan.append('status gewijzigd')
    if b.get('notify') and str(b.get('message') or '').strip():
        bericht = daarna('de contactpersoon informeren', lambda: _contact_informeren(c, at, t, ik, str(b['message']).strip(), inst))
        if bericht:
            gedaan.append(bericht)
    if eind_keuze:   # zelfde keuze als in de timesheet: Afgerond (Complete) of Afgerond + licentie/telefonie gewijzigd (Ready to Invoice)
        oplossing = str(b.get('resolution') or '').strip() or tekst
        if daarna("afronden (doe dat zo nog via Afronden, met 'Geen tijd')",
                  lambda: (at.req('PATCH', 'Tickets', {'id': t['id'], 'status': st, 'resolution': oplossing[:7900]}), True)[1]):
            from .h_ticketlog import los
            daarna('de registratie afsluiten', lambda: los(str(int(t['id'])), True))
            gedaan.append('afgerond (licentie/telefonie gewijzigd, Ready to Invoice)' if eind_keuze == 'invoice' else 'afgerond')
            from .h_afsluiten import na_afronden
            na_afronden(c, t['id'], eind_keuze)
            if wijz:
                from .h_licenties import afronden_vastleggen
                regels = daarna('de wijziging vastleggen', lambda: afronden_vastleggen(c, at, t['id'], wijz))
                if regels is not None:
                    gedaan.append('wijziging vastgelegd: ' + '; '.join(regels))
    caches_legen()
    c.L(f"Ticket {t.get('ticketNumber')}: {', '.join(gedaan)}.")
    for r in let:
        c.L(f"FOUT: de tijd op {t.get('ticketNumber') or 'het ticket'} is geboekt (niet opnieuw boeken), maar {r}")
    return {'done': gedaan, 'warnings': let}


def _start_lokaal(waarde, minuten: int):
    """'JJJJ-MM-DDTHH:MM' (lokale tijd van de pc) -> UTC-datetime; leeg = None (dan tot nu). Niet in de toekomst, niet ouder dan een jaar."""
    from datetime import timedelta
    if not waarde:
        return None
    try:
        s = datetime.fromisoformat(str(waarde)[:16])
    except ValueError:
        raise ApiFout('Ongeldige datum of tijd.') from None
    s = (s.replace(tzinfo=None).astimezone() if s.tzinfo is None else s).astimezone(timezone.utc)
    nu = datetime.now(timezone.utc)
    if s + timedelta(minutes=minuten) > nu + timedelta(minutes=5):
        raise ApiFout('De tijd ligt (deels) in de toekomst: kies een eerder begin of minder minuten.')
    if s < nu - timedelta(days=366):
        raise ApiFout('Tijd boeken kan tot een jaar terug.')
    return s


def _handmatig(at, t: dict, ik: dict, minuten: int, tekst: str, inst: dict, niveau: str | None = None, buiten=False, let: list | None = None) -> int:
    """Handmatige tijdregel. Loopt er een ticketregistratie (acties in de app), dan wordt die opgenomen: één tijdregel vanaf het
    begin van de sessie, met jouw omschrijving + de acties. Nooit dubbel. Geeft de minuten van de opgenomen sessie terug (0 = geen).
    Lukt boeken niet, dan komen de acties terug in de registratie. let: lijst waar een waarschuwing ná het boeken bij komt."""
    from . import h_autotask as A
    from .h_ticketlog import opnemen, terugzetten
    s = opnemen(t['id'])
    start = None
    if s and s.get('text'):   # het concept (handelingen) komt in de omschrijving; de tijdregel eindigt nu
        tekst = f"{tekst}\n\n{s['text']}"
    elif s and s.get('after'):   # app-tijdregel bleef staan: de handmatige begint erna
        start = s['after']
    if not niveau and s and s.get('niveau'):   # bijv. een sessie met licentiewerk: Level 1
        niveau = s['niveau']
    if not niveau:   # gekozen in de registratiebalk voordat er een sessie liep
        from .h_ticketlog import _NIVEAU_KEUZE
        niveau = _NIVEAU_KEUZE.get(str(int(t['id'])))
    try:
        r = A._tijdregel(at, {'id': t['id'], 'assignedResourceroleID': t.get('assignedResourceRoleID') or t.get('assignedResourceroleID')}, ik, minuten,
                         tekst[:31000], inst, start=start, niveau=niveau, buiten=buiten)
    except Exception:
        terugzetten(s)
        raise
    if let is not None and (r or {}).get('let'):
        let.append(r['let'])
    from .h_ticketlog import klok_reset
    klok_reset('ticket', t['id'])   # geboekt: de timer van dit ticket begint opnieuw
    return int(s['minutes']) if s and s.get('start') else 0


def _contact_informeren(c: Ctx, at, t: dict, ik: dict, bericht: str, inst: dict) -> str:
    """Bericht aan de contactpersoon van het ticket: e-mail namens de medewerker (servicedeskpostvak als antwoordadres, zodat antwoorden
    via Autotask in het ticket komen) en dezelfde tekst als notitie op het ticket: de communicatie blijft centraal.
    Bewust GEEN kopie naar het servicedeskpostvak: de e-mailverwerking van Autotask zag die kopie als klantreactie (status 'Customer
    Note Added' / dubbele tickets). De notitie op het ticket is het verslag."""
    from . import h_mail as M
    return klant_mailen(at, t, ik, M.afzender(c.staat), bericht, inst)


def klant_mailen(at, t: dict, ik: dict, van: str, bericht: str, inst: dict, extra: str = '') -> str:
    """Bericht aan de contactpersoon van het ticket vanuit het postvak `van` + notitie 'E-mail aan ...' (zie _contact_informeren).
    Ook gebruikt voor antwoorden via e-mail (h_mailantwoord)."""
    from . import h_autotask as A
    from . import h_mail as M
    if not t.get('contactID'):
        raise ApiFout('Dit ticket heeft nog geen contactpersoon. Kies er een of maak hem aan.')
    ct = at.req('GET', f"Contacts/{t['contactID']}").get('item') or {}
    adres = str(ct.get('emailAddress') or '').strip()
    naam = f"{ct.get('firstName') or ''} {ct.get('lastName') or ''}".strip()
    if not adres:
        raise ApiFout(f'{naam or "De contactpersoon"} heeft geen e-mailadres in Autotask.')
    s = M.instellingen()
    inhoud = M.opmaak(f"Update over uw melding {t.get('ticketNumber')}", f"Beste {ct.get('firstName') or naam or 'relatie'},",
                      [('Melding', t.get('title') or ''), ('Ticketnummer', t.get('ticketNumber') or ''), ('Behandeld door', ik['name'])], bericht,
                      None, 'U kunt op deze e-mail antwoorden; uw reactie komt bij uw melding terecht. Met vriendelijke groet, Justdata')
    M.verstuur(van, [adres], f"{t.get('ticketNumber')} - {t.get('title') or ''}", inhoud, None, s.get('klantCc') or '')
    try:
        A._notitie(at, t['id'], f"E-mail aan {naam or adres} - {ik['name']}{extra}", bericht, inst)
    except ApiFout as e:
        log.info('Notitie bij klantbericht: %s', e)
        return f'{naam or adres} per e-mail geïnformeerd, maar het bericht staat NIET als notitie op het ticket ({str(e)[:160]}); stuur de e-mail niet opnieuw'
    return f'{naam or adres} per e-mail geïnformeerd'


@api('sd.contact')
def sd_contact(c: Ctx, b: dict) -> dict:
    """Contactpersoon en klant bij een ticket: telefoon, mobiel, e-mail, adres en locatie."""
    from . import h_autotask as A
    from .clients import Draden as ThreadPoolExecutor
    _zet_auth(c)
    at = A._at()
    t = at.req('GET', f"Tickets/{int(b['id'])}").get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')

    def een(ent, i):
        if i is None:
            return {}
        try:
            return at.req('GET', f'{ent}/{i}').get('item') or {}
        except ApiFout as e:
            log.info('Contactgegevens %s: %s', ent, str(e)[:120])
            return {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_c, f_b = ex.submit(een, 'Contacts', t.get('contactID')), ex.submit(een, 'Companies', t.get('companyID'))
        ct, bd = f_c.result(), f_b.result()
        loc = een('CompanyLocations', t.get('companyLocationID') if t.get('companyLocationID') is not None else ct.get('companyLocationID'))
    s = lambda d, *k: next((str(d[x]).strip() for x in k if d.get(x) not in (None, '')), '')  # noqa: E731
    adres = lambda d: ', '.join(x for x in (s(d, 'address1', 'addressLine'), s(d, 'address2', 'addressLine1'),  # noqa: E731
                                            f"{s(d, 'postalCode', 'zipCode')} {s(d, 'city')}".strip()) if x)
    toestel = f" (toestel {s(ct, 'extension')})" if s(ct, 'extension') else ''
    return {'contact': {'name': f"{s(ct, 'firstName')} {s(ct, 'lastName')}".strip(), 'title': s(ct, 'title'), 'email': s(ct, 'emailAddress'),
                        'email2': s(ct, 'emailAddress2'), 'mobile': s(ct, 'mobilePhone'), 'phone': s(ct, 'phone') + (toestel if s(ct, 'phone') else ''),
                        'phone2': s(ct, 'alternatePhone'), 'address': adres(ct), 'room': s(ct, 'roomNumber')} if ct else None,
            'company': {'name': s(bd, 'companyName'), 'phone': s(bd, 'phone'), 'web': s(bd, 'webAddress'), 'address': adres(bd)},
            'location': {'name': s(loc, 'name'), 'phone': s(loc, 'phone'), 'address': adres(loc), 'room': s(loc, 'roomNumber')} if loc else None}


@api('sd.notitie')
def sd_notitie(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    tekst = str(b.get('text') or '').strip()
    if not tekst:
        raise ApiFout('Schrijf de notitie.')
    at = A._at()
    t = _ticket(at, b['id'])
    publish = None
    if b.get('internal'):   # alleen voor Justdata: niet zichtbaar voor de klant (portal, meldingen aan de contactpersoon)
        publish = A.intern_publish(at)
        if not publish:
            raise ApiFout("Autotask heeft geen zichtbaarheid 'Internal Only' voor notities; de notitie is niet geplaatst.")
    A._notitie(at, t['id'], str(b.get('title') or 'Notitie')[:250], tekst, A._instellingen(), publish=publish)
    c.L(f"{'Interne notitie' if publish else 'Notitie'} toegevoegd aan ticket {t.get('ticketNumber')}.")
    return {'internal': bool(publish)}


@api('sd.status')
def sd_status(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    t = _ticket(at, b['id'])
    weiger_eindstatus(at, b['status'])   # afronden via de afrondstap (audit T1)
    at.req('PATCH', 'Tickets', {'id': t['id'], 'status': int(b['status'])})
    caches_legen()
    lab = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    c.L(f"Status gewijzigd: {lab.get(str(t.get('status')), '-')} -> {lab.get(str(b['status']), b['status'])}.")
    return {}


@api('sd.tweedelijn.set')
def sd_tweedelijn_set(c: Ctx, b: dict) -> dict:
    """Wie hoort bij de tweede lijn (Autotask-resources). Alleen de app-beheerder."""
    from .h_afwijkingen import muteer
    eis_beheerder(c)
    _zet_auth(c)
    ids = [int(x) for x in b.get('ids') or []]
    muteer('autotask-instellingen', lambda d: d.update(tweedeLijn=ids))   # alleen dit onderdeel; de rest blijft zoals een collega het zette
    _CACHE.clear()
    c.L(f'Tweede lijn ingesteld ({len(ids)} medewerker(s)).')
    return {}


@api('sd.resources')
def sd_resources(c: Ctx, b: dict) -> dict:
    """Actieve Autotask-medewerkers om de tweede lijn uit te kiezen (alleen de app-beheerder)."""
    from .context import API
    eis_beheerder(c)
    return API['at.medewerkers'](c, b)
