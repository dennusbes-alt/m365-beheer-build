"""Facturatie (startscherm > Facturatie): alles wat Justdata zelf factureert, per klant goedkeuren, (deels) samenvoegen of los
factureren en afvinken zodra de factuur in Exact staat. Alleen voor wie facturen goedkeurt (rechten.FACTURATIE).

Wat er te factureren is (v2.124, afspraak Justdata; maandkeuze, standaard de vorige maand)
1. Producten voor klanten: TicketCharges en ProjectCharges met een product, factureerbaar en nog niet gefactureerd. Ook op een
   ticket onder een Full Service-contract (het toetsenbord wordt gefactureerd, de uren niet).
2. Tickets uurtje factuurtje: factureerbare tijdregels (isNonBillable = false) zonder contract of op een Time & Materials-contract.
   Tijd op Full Service / vaste prijs / blokuren valt erbuiten; tijd die bewust 'buiten het contract' is geboekt telt wel.
   Uren met een BillingItem (in Autotask al gefactureerd of via Approve & Post geboekt) vallen weg.
3. Tickets met een vaste prijs en 4. projecten met een vaste prijs: de mijlpaal van het Fixed Price-contract, PAS als het ticket of
   project waarop het werk loopt is afgerond (keuze Justdata: 'als het klaar is'). Tot dan staat hij onder 'Vaste prijs, loopt nog'.
   Verwerkt in Exact = mijlpaal op 'Billed' in Autotask.
5. Maandwijzigingen in licenties, abonnementen en pakketten: NIET hier (die factureert de app niet); apart tabblad
   'Abonnementswijzigingen (Exact)' (h_wijzigingen).
- Open posten blijven staan: wat in een eerdere maand (tot OVERLOOP maanden terug) niet is verwerkt, staat er ook in, gemarkeerd.
- Tarief: ingestelde L1/L2-tarieven (Servicedesk > Inrichting), anders het uurtarief van de rol in Autotask (Roles.hourlyRate).

Facturen per klant: de regels vallen in onderdelen (een ticket, een project, een los vaste prijs-contract). Standaard is er één
totaalfactuur per klant per maand; elk onderdeel kan naar een eigen factuur (los), of een paar samen en eentje los
('indeling' {klant@maand: {onderdeel: factuurnummer}}). Per factuur: goedkeuren (tijdregels krijgen Billing Approval in Autotask)
-> in Exact maken -> 'Verwerkt in Exact' (notitie op de tickets/projecten, Ready to Invoice-tickets op Complete, mijlpaal op
Billed) -> PDF-specificatie. Autotask heeft geen API voor 'Approve and Post'. De stand staat gedeeld ('facturatie').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
BTW = 0.21
OVERLOOP = 6   # maanden terug waarin niet-verwerkte uren en producten blijven staan (open posten)
_lock = threading.Lock()
_CACHE: dict = {}


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('facturatie', 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'verwerkt': d.get('verwerkt') or [], 'goedgekeurd': d.get('goedgekeurd') or {}, 'afgekeurd': d.get('afgekeurd') or {}, 'nul': d.get('nul') or [],
            'indeling': d.get('indeling') or {}}


def _bewaar(d: dict) -> None:
    grens = (datetime.now() - timedelta(days=400)).isoformat()
    d['verwerkt'] = [v for v in d['verwerkt'] if v.get('at', '') >= grens]   # ouder dan ruim een jaar valt buiten elke periode
    d['nul'] = [v for v in d.get('nul') or [] if v.get('at', '') >= grens][-500:]
    d['afgekeurd'] = {k: v for k, v in (d.get('afgekeurd') or {}).items() if v.get('at', '') >= grens}
    oud = (datetime.now() - timedelta(days=400)).strftime('%Y-%m')
    d['indeling'] = {k: v for k, v in (d.get('indeling') or {}).items() if k.split('@')[-1] >= oud}
    GEDEELD.schrijf_raw('facturatie', json.dumps(d, separators=(',', ':')))
    _CACHE.clear()


def _wie(c: Ctx) -> str:
    try:
        from . import h_autotask as A
        return A.ik_namens(A._at())['name']
    except ApiFout:
        return str((c.staat.auth.account or {}).get('name') or (c.staat.auth.account or {}).get('username') or '')


MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']


def periode(code: str | None = None) -> dict:
    """v2.124.2 (keuze gebruiker): geen maandkeuze meer. Facturatie toont alles wat nu openstaat om te factureren (geleverd product,
    afgeronde vaste prijs en uren zijn direct te factureren), van OVERLOOP maanden terug tot en met vandaag. 'code' blijft voor de
    sleutels van goedkeuring en indeling ('klant@open#n')."""
    nu = datetime.now()
    tot = datetime(nu.year, nu.month, nu.day) + timedelta(days=1)
    jv, mv = (nu.year, nu.month - OVERLOOP) if nu.month > OVERLOOP else (nu.year - 1, nu.month - OVERLOOP + 12)
    vanaf = datetime(jv, mv, 1).strftime('%Y-%m-%dT00:00:00Z')
    return {'code': 'open', 'label': f'openstaand t/m {nu:%d-%m-%Y}', 'van': vanaf, 'tot': tot.strftime('%Y-%m-%dT00:00:00Z'), 'vanaf': vanaf, 'lopend': True}


def _bereik(lines: list) -> str:
    """Periode van de regels op een factuur, bijv. '03-11-2026 t/m 28-11-2026'."""
    ds = sorted(l['date'] for l in lines if l.get('date'))
    if not ds:
        return datetime.now().strftime('%d-%m-%Y')
    f = lambda x: '-'.join(reversed(x[:10].split('-')))  # noqa: E731
    return f(ds[0]) if ds[0] == ds[-1] else f'{f(ds[0])} t/m {f(ds[-1])}'


def _maand_label(datum: str) -> str:
    try:
        return f"{MAANDEN[int(datum[5:7]) - 1]} {datum[:4]}"
    except (ValueError, IndexError):
        return ''


def _dragers(at, mijl: list, vaste: dict, vast_ticket: dict, vast_project: dict, tickets: dict, projecten: dict, tvelden: list, pvelden: list) -> None:
    """audit C1: bij welk ticket of project hoort een vaste prijs, als dat ticket/project niet zelf op het vaste prijs-contract staat
    (werkofferte met arbeid op nacalculatie of zonder arbeid). Eerst de markering in de mijlpaal ([ticket:id] / [project:id]), anders de
    werkofferte waaruit het contract kwam. Vult vast_ticket/vast_project aan en haalt ontbrekende tickets/projecten op."""
    from .h_contracten import drager_uit
    from .h_management import _in
    zonder = {m.get('contractID') for m in mijl if m.get('contractID') not in vast_ticket and m.get('contractID') not in vast_project}
    if not zonder:
        return
    gevonden: dict = {}
    for m in mijl:
        d = drager_uit(m.get('description'))
        if d and m.get('contractID') in zonder:
            gevonden.setdefault(m.get('contractID'), d)
    rest = zonder - set(gevonden)
    if rest:
        try:
            from .h_offerteaanvraag import _stand as offertes
            per_naam: dict = {}
            for o in offertes():
                if not isinstance(o, dict):
                    continue
                d = ('ticket', int(o['ticketId'])) if o.get('ticketId') else ('project', int(o['projectId'])) if o.get('projectId') else None
                if not d:
                    continue
                fc = (o.get('execution') or {}).get('fixedContractId')
                if fc in rest:
                    gevonden.setdefault(fc, d)
                if o.get('nr'):
                    per_naam[f"Vaste prijs - {o['nr']} "] = d   # zo heet het contract van een werkofferte (ook van vóór v2.159)
            for cid in rest - set(gevonden):
                naam = str((vaste.get(cid) or {}).get('contractName') or '')
                d = next((v for k, v in per_naam.items() if naam.startswith(k)), None)
                if d:
                    gevonden[cid] = d
        except Exception as e:  # noqa: BLE001 - dan blijft het zoals het was (factureerbaar, met waarschuwing)
            log.info('Facturatie: werkoffertes bij vaste prijs niet gelezen (%s)', e)
    t_nodig = {d[1] for d in gevonden.values() if d[0] == 'ticket'} - set(tickets)
    p_nodig = {d[1] for d in gevonden.values() if d[0] == 'project'} - set(projecten)
    if t_nodig:
        tickets.update({x['id']: x for x in _in(at, 'Tickets', t_nodig, tvelden)})
    if p_nodig:
        projecten.update({x['id']: x for x in _in(at, 'Projects', p_nodig, pvelden)})
    for cid, (soort, did) in gevonden.items():
        if soort == 'ticket' and did in tickets:
            vast_ticket.setdefault(cid, did)
        elif soort == 'project' and did in projecten:
            vast_project.setdefault(cid, did)


def tickets_met_open_facturatie() -> set | None:
    """audit C7: tickets waarvan in Facturatie nog iets openstaat (te factureren regels, wachtend op tijdgoedkeuring of afgekeurd).
    Zo'n ticket gaat niet vanuit de abonnementswijzigingen van Ready to Invoice naar Complete; dat doet 'Verwerkt in Exact'.
    None = Facturatie kon niet worden gelezen (dan liever niets afsluiten)."""
    try:
        d = overzicht(None, False)
    except Exception as e:  # noqa: BLE001
        log.info('Facturatie lezen voor het afsluiten van tickets: %s', e)
        return None
    if not isinstance(d.get('customers'), list):
        return None
    uit = {int(l['ticketId']) for k in d['customers'] for l in k.get('lines') or [] if str(l.get('ticketId') or '').isdigit()}
    uit |= {int(x['ticketId']) for x in (d.get('waiting') or []) + (d.get('rejected') or []) if str(x.get('ticketId') or '').isdigit()}
    return uit


def ophalen(van: str, tot: str) -> dict:
    """Ruwe gegevens uit Autotask voor [van, tot) (van = begin van de open posten; los te vervangen in de testmodus)."""
    from . import h_autotask as A
    from .h_management import _in
    from .clients import Draden as ThreadPoolExecutor
    at = A._at()
    begin = van
    eind = A.eindstatussen(at)

    def geboekt(ids: list) -> set | None:
        """Al via Autotask gefactureerd of geboekt (Approve and Post) = er is een BillingItem bij de tijdregel (met invoiceID =
        factuur gemaakt). Die uren zijn buiten deze lijst om afgehandeld en horen er niet in."""
        uit: set = set()
        try:
            haal = lambda i: at.query('BillingItems', [{'op': 'in', 'field': 'timeEntryID', 'value': ids[i:i + 400]}], ['timeEntryID', 'invoiceID'], 5000, 5000)  # noqa: E731
            with ThreadPoolExecutor(max_workers=3) as ex:
                for r in ex.map(haal, range(0, len(ids), 400)):
                    uit |= {x['timeEntryID'] for x in r if x.get('timeEntryID')}
            return uit
        except ApiFout as e:
            log.info('Facturatie: BillingItems niet opgehaald (%s); geboekte uren kunnen in de lijst staan', e)
            return None

    def kosten():
        """Producten op tickets (TicketCharges): factureerbaar en nog niet gefactureerd. Ook bij een contract (alleen de uren
        vallen onder een contract, producten niet)."""
        try:
            return at.query('TicketCharges', [{'op': 'gte', 'field': 'datePurchased', 'value': begin}, {'op': 'lt', 'field': 'datePurchased', 'value': tot},
                                              {'op': 'eq', 'field': 'isBillableToCompany', 'value': True},
                                              {'op': 'eq', 'field': 'isBilled', 'value': False}],
                            ['id', 'ticketID', 'name', 'productID', 'unitQuantity', 'unitPrice', 'datePurchased'], 5000, 5000)
        except ApiFout as e:
            log.info('Facturatie: TicketCharges niet opgehaald (%s)', e)
            return []

    def projectkosten():
        """Producten op projecten (ProjectCharges, v2.118): bestellingen voor een project(taak), ook uit een offerte."""
        try:
            return at.query('ProjectCharges', [{'op': 'gte', 'field': 'datePurchased', 'value': begin}, {'op': 'lt', 'field': 'datePurchased', 'value': tot},
                                               {'op': 'eq', 'field': 'isBillableToCompany', 'value': True},
                                               {'op': 'eq', 'field': 'isBilled', 'value': False}],
                            ['id', 'projectID', 'name', 'productID', 'unitQuantity', 'unitPrice', 'datePurchased'], 5000, 5000)
        except ApiFout as e:
            log.info('Facturatie: ProjectCharges niet opgehaald (%s)', e)
            return []

    def mijlpalen():
        """Vaste prijs-contracten: alle mijlpalen die nog niet gefactureerd zijn (status niet 'billed'), tot ruim een jaar terug.
        Geen bovengrens op de vervaldatum: of hij gefactureerd mag worden hangt af van het afronden van het ticket/project."""
        try:
            vroeg = (datetime.fromisoformat(str(tot)[:10]) - timedelta(days=430)).strftime('%Y-%m-%d')
            r = at.query('ContractMilestones', [{'op': 'gte', 'field': 'dateDue', 'value': vroeg}],
                         ['id', 'contractID', 'title', 'amount', 'dateDue', 'status', 'description'], 2000)
            klaar = {str(p['value']) for p in at.picklists('ContractMilestones').get('status', []) if re.search(r'billed|gefactureerd|invoiced', str(p.get('label') or ''), re.I)
                     and not re.search(r'not|niet|ready', str(p.get('label') or ''), re.I)}
            return [m for m in r if str(m.get('status')) not in klaar and float(m.get('amount') or 0) > 0]
        except ApiFout as e:
            log.info('Facturatie: ContractMilestones niet opgehaald (%s)', e)
            return []
    with ThreadPoolExecutor(max_workers=5) as ex:
        f_kosten = ex.submit(kosten)
        f_pkosten = ex.submit(projectkosten)
        f_mijl = ex.submit(mijlpalen)
        f_tijd = ex.submit(at.query, 'TimeEntries', [{'op': 'gte', 'field': 'dateWorked', 'value': begin}, {'op': 'lt', 'field': 'dateWorked', 'value': tot},
                                                     {'op': 'eq', 'field': 'isNonBillable', 'value': False}],
                           ['id', 'ticketID', 'taskID', 'resourceID', 'roleID', 'dateWorked', 'hoursWorked', 'hoursToBill', 'summaryNotes', 'contractID'], 20000, 20000)

        def rti_lijst():   # hulp (Ready to Invoice-tickets): een storing hierin mag de facturatie niet tegenhouden
            if eind['invoice'] is None:
                return []
            try:
                return at.query('Tickets', [{'op': 'eq', 'field': 'status', 'value': eind['invoice']}], ['id', 'ticketNumber', 'title', 'companyID', 'status', 'completedDate'], 1000)
            except ApiFout as e:
                log.info('Facturatie: tickets op Ready to Invoice niet opgehaald (%s)', e)
                return []
        f_rti = ex.submit(rti_lijst)
        alle_tijd, rti = f_tijd.result(), f_rti.result()
        charges, mijl = [c for c in f_kosten.result() if c.get('productID')], f_mijl.result()   # alleen geleverde producten
        pcharges = [c for c in f_pkosten.result() if c.get('productID')]
    gb = geboekt([x['id'] for x in alle_tijd])
    tijd = [x for x in alle_tijd if not gb or x['id'] not in gb]
    al_geboekt = round(sum(float(x.get('hoursToBill') if x.get('hoursToBill') is not None else x.get('hoursWorked') or 0) for x in alle_tijd if gb and x['id'] in gb), 1)
    cpl = at.picklists('Contracts').get('contractType', [])
    tm = {p['value'] for p in cpl if re.search(r'time.*material|tijd.*materia|nacalculatie', str(p.get('label') or ''), re.I)} or {1}
    tvelden = ['id', 'ticketNumber', 'title', 'companyID', 'status', 'contractID', 'completedDate']
    pvelden = ['id', 'projectName', 'companyID', 'contractID', 'status', 'completedDateTime']
    with ThreadPoolExecutor(max_workers=5) as ex:
        f_c = ex.submit(_in, at, 'Contracts', {x.get('contractID') for x in tijd}, ['id', 'contractType', 'contractName'])
        f_t = ex.submit(_in, at, 'Tickets', {x.get('ticketID') for x in tijd} | {x.get('ticketID') for x in charges}, tvelden)
        f_mc = ex.submit(_in, at, 'Contracts', {m.get('contractID') for m in mijl}, ['id', 'contractName', 'companyID'])
        f_k = ex.submit(_in, at, 'Tasks', {x.get('taskID') for x in tijd}, ['id', 'title', 'projectID'])
        f_m = ex.submit(_in, at, 'Resources', {x.get('resourceID') for x in tijd}, ['id', 'firstName', 'lastName'])
        f_r = ex.submit(_in, at, 'Roles', {x.get('roleID') for x in tijd}, ['id', 'name', 'hourlyRate'])
        contracten = {x['id']: x for x in f_c.result()}
        tickets = {x['id']: x for x in f_t.result()}
        taken = {x['id']: x for x in f_k.result()}
        mensen = {x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() for x in f_m.result()}
        rollen = {x['id']: x for x in f_r.result()}
        vaste = {x['id']: x for x in f_mc.result()}
    tickets.update({t['id']: t for t in rti})
    vast_ticket: dict = {}    # vaste prijs-ticket per Fixed Price-contract (sa.vasteprijs / offerte via ticket)
    vast_project: dict = {}   # vaste prijs-project per Fixed Price-contract (offerte via project, sa.contract.vast)
    projecten: dict = {}
    if vaste:
        try:
            for t in at.query('Tickets', [{'op': 'in', 'field': 'contractID', 'value': list(vaste)}], tvelden, 2000):
                tickets.setdefault(t['id'], t)
                vast_ticket.setdefault(t.get('contractID'), t['id'])
        except ApiFout as e:
            log.info('Facturatie: tickets van vaste prijs-contracten niet opgehaald (%s)', e)
        try:
            for p in at.query('Projects', [{'op': 'in', 'field': 'contractID', 'value': list(vaste)}], pvelden, 2000):
                projecten[p['id']] = p
                vast_project.setdefault(p.get('contractID'), p['id'])
        except ApiFout as e:
            log.info('Facturatie: projecten van vaste prijs-contracten niet opgehaald (%s)', e)
    if vaste:
        try:   # audit C1; mislukt het, dan zoals vroeger (factureerbaar met de waarschuwing 'geen ticket of project')
            _dragers(at, mijl, vaste, vast_ticket, vast_project, tickets, projecten, tvelden, pvelden)
        except ApiFout as e:
            log.info('Facturatie: ticket/project bij vaste prijs niet gevonden (%s)', e)
    # contract van het ticket (tijdregels zonder eigen contractID): ook die moeten bekend zijn, anders zou tijd op een
    # Full Service-ticket alsnog gefactureerd worden
    extra = {t.get('contractID') for t in tickets.values() if t.get('contractID')} - set(contracten)
    if extra:
        contracten.update({x['id']: x for x in _in(at, 'Contracts', extra, ['id', 'contractType', 'contractName'])})
    nodig_p = ({t.get('projectID') for t in taken.values()} | {x.get('projectID') for x in pcharges}) - set(projecten)
    projecten.update({x['id']: x for x in _in(at, 'Projects', nodig_p, pvelden)})
    extra_p = {p.get('contractID') for p in projecten.values() if p.get('contractID')} - set(contracten)
    if extra_p:
        contracten.update({x['id']: x for x in _in(at, 'Contracts', extra_p, ['id', 'contractType', 'contractName'])})
    bedrijven = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in tickets.values()} | {p.get('companyID') for p in projecten.values()}
                                                                   | {v.get('companyID') for v in vaste.values()},
                                                                   ['id', 'companyName'])}
    from .h_servicedesk import _link
    try:
        from .h_tarieven import standaard_contracten
        gedekt = {k for k, v in standaard_contracten(at).items() if v['covered']}
    except ApiFout as e:
        log.info('Facturatie: standaardcontracten niet opgehaald (%s)', e)
        gedekt = set()
    try:
        klaar_p = {str(w) for w in A._klaar(at, 'Projects')}
    except ApiFout:
        klaar_p = {'5'}
    return {'gedekt': gedekt, 'tijd': tijd, 'rti': [t['id'] for t in rti], 'contracten': contracten, 'tm': tm, 'tickets': tickets, 'taken': taken, 'projecten': projecten,
            'bedrijven': bedrijven, 'mensen': mensen, 'rollen': rollen, 'link': lambda tid: _link(at, tid), 'eind': eind,
            'alGeboekt': al_geboekt, 'geboektBekend': gb is not None, 'charges': charges, 'pcharges': pcharges,
            'mijlpalen': [{**m, 'contract': vaste.get(m.get('contractID')) or {}, 'ticketId': vast_ticket.get(m.get('contractID')),
                           'projectId': vast_project.get(m.get('contractID'))} for m in mijl],
            'klaarP': klaar_p,
            # als tekst: Autotask geeft keuzelijstwaarden als '5' en de status van een ticket als 5 (anders stond elk ticket op 'nog open');
            # Ready to Invoice is ook afgerond (alleen nog factureren)
            'klaarT': {str(w) for w in A._klaar(at, 'Tickets') | ({A._instellingen()['statusKlaar']} if A._instellingen().get('statusKlaar') else set())
                       | ({eind['invoice']} if eind.get('invoice') is not None else set()) | ({eind['complete']} if eind.get('complete') is not None else set())}}


def _facturen(k: dict, indeling: dict, st: dict, code: str) -> list[dict]:
    """Facturen van één klant: onderdelen (groups) per factuurnummer; standaard alles op factuur 1 (totaalfactuur)."""
    per: dict = {}
    for g in k['groups']:
        per.setdefault(int(indeling.get(g['key']) or 1), []).append(g['key'])
    uit = []
    for n in sorted(per):
        sleutels = set(per[n])
        lines = [l for l in k['lines'] if l['group'] in sleutels]
        ids = sorted((l['id'] for l in lines), key=str)
        sub = round(sum(l['amount'] for l in lines), 2)
        tids = {l.get('ticketId') for l in lines if l.get('ticketId')}
        g = st['goedgekeurd'].get(f"{k['id']}@{code}#{n}") or (st['goedgekeurd'].get(f"{k['id']}@{code}") if n == 1 and len(per) == 1 else None)
        groepen = [x for x in k['groups'] if x['key'] in sleutels]
        uit.append({'n': n, 'groups': [x['key'] for x in groepen], 'lines': lines, 'ids': ids,
                    'label': ('Totaalfactuur' if len(per) == 1 and len(groepen) > 1 else groepen[0]['label'] if len(groepen) == 1 else f'Factuur {n} ({len(groepen)} onderdelen)'),
                    'tickets': sorted([t for t in k['tickets'] if t['id'] in tids], key=lambda t: t['number']),
                    'projects': sorted({l['projectId'] for l in lines if l.get('projectId')}),
                    'hours': round(sum(l['hours'] for l in lines), 2), 'subtotal': sub, 'vat': round(sub * BTW, 2), 'total': round(sub * (1 + BTW), 2),
                    'openLines': sum(1 for l in lines if l.get('open')), 'noRate': sum(1 for l in lines if not l['rate']),
                    'approved': _goedkeuring(g, ids, round(sub * (1 + BTW), 2))})
    return uit


def _goedkeuring(g: dict | None, ids: list, totaal: float) -> dict | None:
    """Stand van een goedkeuring. Vervalt als er regels bij of af zijn, of als het bedrag veranderde (uren, tarief of prijs; audit C3).
    atErrors = tijdregels die Autotask bij het goedkeuren weigerde (audit C6)."""
    if not g:
        return None
    regels = sorted(g.get('ids') or [], key=str) != ids
    was = g.get('total')
    bedrag = was is not None and abs(float(was) - totaal) >= 0.01
    return {'by': g.get('by'), 'at': g.get('at'), 'changed': regels or bedrag, 'linesChanged': regels, 'amountChanged': bedrag,
            'was': was, 'now': totaal, 'atErrors': len(g.get('atErrors') or []), 'atErrorText': (g.get('atErrors') or [])[:5]}


def overzicht(code: str | None, vers: bool = False) -> dict:
    """v2.124.3: bekend overzicht (< 15 min) direct, ouder dan 2 min op de achtergrond bijwerken (`refreshing`: de interface
    vraagt dan zo nog eens). Na goedkeuren/verwerken/indelen leegt `_bewaar` de cache, dan wordt het meteen opnieuw berekend."""
    p = periode(code)
    sleutel = ('ov', p['code'])
    from .snel import swr
    item = _CACHE.get(sleutel)
    oud = bool(item and not vers and time.time() - item[0] >= 120)
    res = swr(_CACHE, sleutel, lambda: _overzicht(p, vers), 120, 900, vers)
    return {**res, 'refreshing': True} if oud else res


def _overzicht(p: dict, vers: bool) -> dict:
    sleutel = ('ov', p['code'])
    from .h_sdniveau import inrichting, niveau
    r = ophalen(p['vanaf'], p['tot'])
    st = _stand(vers)
    gedaan = {str(i) for v in st['verwerkt'] for i in v.get('ids') or []}
    inr = inrichting()
    klanten: dict = {}
    afgekeurd: list = []   # afgekeurd en (nog) niet gecorrigeerd: niet op de factuur
    loopt: list = []       # vaste prijs waarvan het ticket/project nog niet is afgerond
    wachten: list = []     # tijdregels waarvan de week nog niet is goedgekeurd (tijdgoedkeuring): niet op de factuur, komen later vanzelf

    def klant(cid):
        return klanten.setdefault(cid, {'id': cid, 'name': r['bedrijven'].get(cid, f'Bedrijf {cid}'), 'lines': [], 'tickets': {}, 'groupMap': {}})
    klaar_t = {str(w) for w in (r.get('klaarT') or set())}
    klaar_p = {str(w) for w in (r.get('klaarP') or {'5'})}
    open_t = lambda t: bool(t and r.get('klaarT') is not None and str(t.get('status')) not in klaar_t)  # noqa: E731
    van_maand = p['van'][:10]

    def ticket_info(k, t):
        k['tickets'][t['id']] = k['tickets'].get(t['id']) or {'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '',
                                                              'rti': t['id'] in r['rti'], 'open': open_t(t), 'url': r['link'](t['id'])}

    def groep(k, sleutel, **info):
        g = k['groupMap'].setdefault(sleutel, {'key': sleutel, 'fixed': False, **info})
        return g

    def regel(k, l, sleutel, **info):
        l['group'] = sleutel
        l['earlier'] = bool(l.get('date')) and l['date'] < van_maand
        if l['earlier']:
            l['fromMonth'] = _maand_label(l['date'])
        g = groep(k, sleutel, **info)
        if l.get('kind') == 'fixed':
            g['fixed'] = True
        k['lines'].append(l)

    def t_groep(k, t):
        ticket_info(k, t)
        return f"T{t['id']}", {'kind': 'ticket', 'ticketId': t['id'], 'ref': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'open': open_t(t)}

    def p_groep(pr):
        return f"P{pr['id']}", {'kind': 'project', 'projectId': pr['id'], 'ref': pr.get('projectName') or '', 'title': f"Project {pr.get('projectName') or ''}",
                                'open': str(pr.get('status')) not in klaar_p}
    from .h_tarieven import is_na_uren, na_uren_tarief
    for x in r['tijd']:
        if str(x['id']) in gedaan:
            continue
        t = r['tickets'].get(x.get('ticketID'))
        taak = r['taken'].get(x.get('taskID'))
        proj = r['projecten'].get((taak or {}).get('projectID'))
        # tijdregel zonder contract: dan het contract van het ticket of van het project; maar een tijdregel zonder contract op een ticket
        # met een Full Service-contract is bewust 'buiten het contract' geboekt: factureren tegen het tarief per rol
        buiten = not x.get('contractID') and t and t.get('contractID')
        cid_con = None if buiten else (x.get('contractID') or (t or {}).get('contractID') or (proj or {}).get('contractID'))
        con = r['contracten'].get(cid_con)
        if cid_con and (not con or con.get('contractType') not in r['tm']):
            continue   # Full Service, vaste prijs, blokuren (of onbekend contract): uren vallen binnen het contract, nooit factureren
        cid = (t or {}).get('companyID') if t else (proj or {}).get('companyID')
        if cid in (None, ''):
            continue
        na_uren = is_na_uren(x.get('summaryNotes'))   # after hours / emergency: buiten elk contract, eigen tarief
        if not na_uren and not x.get('contractID') and t and not t.get('contractID') and cid in (r.get('gedekt') or set()):
            continue   # hele ticket zonder contract bij een Full Service-klant (vergeten): valt onder het contract, nooit factureren
        uren = float(x.get('hoursToBill') if x.get('hoursToBill') is not None else x.get('hoursWorked') or 0)
        notities = re.sub(r'\s+', ' ', str(x.get('summaryNotes') or '')).strip()[:500]
        ak = st['afgekeurd'].get(str(x['id']))
        gecorrigeerd = False
        if ak:
            if round(uren, 2) == ak.get('hours') and notities == ak.get('notes'):
                afgekeurd.append({**ak, 'id': x['id'], 'company': r['bedrijven'].get(cid, '')})
                continue
            gecorrigeerd = True   # de medewerker heeft tijd of omschrijving aangepast: terug in de lijst, gemarkeerd
        rol = r['rollen'].get(x.get('roleID')) or {}
        # niveau volgt de rol op de tijdregel (Level 2-medewerkers boeken ook als Level 1), anders de medewerker
        rn = str(rol.get('name') or '')
        n = 'l1' if re.search(r'(level|niveau|tier)\s*(1|i|one|een)\b|\bl1\b', rn, re.I) else 'l2' if re.search(r'(level|niveau|tier)\s*(2|ii|two|twee)\b|\bl2\b', rn, re.I) else niveau(x.get('resourceID'))
        tarief = (inr['tariefL1'] if n in ('l1', 'l1lead') else inr['tariefL2'] if n == 'l2' else None) or float(rol.get('hourlyRate') or 0)
        if na_uren:
            tarief = na_uren_tarief()
        if not _tijd_ok({'kind': 'hours', 'id': x['id'], 'resourceId': x.get('resourceID'), 'date': str(x.get('dateWorked') or '')[:10]}):
            wachten.append({'id': x['id'], 'companyId': cid, 'company': r['bedrijven'].get(cid, ''), 'date': str(x.get('dateWorked') or '')[:10],
                            'ticketId': x.get('ticketID'), 'ref': (t or {}).get('ticketNumber') or ((proj or {}).get('projectName') or ''),
                            'title': (t or {}).get('title') or (taak or {}).get('title') or '', 'employee': r['mensen'].get(x.get('resourceID'), ''),
                            'notes': notities, 'hours': round(uren, 2), 'amount': round(uren * tarief, 2)})
            continue
        k = klant(cid)
        sl, info = t_groep(k, t) if t else p_groep(proj)
        regel(k, {'id': x['id'], 'kind': 'hours', 'afterHours': na_uren, 'date': str(x.get('dateWorked') or '')[:10], 'ticketId': x.get('ticketID'),
                  'projectId': (proj or {}).get('id') if not t else None,
                  'ref': (t or {}).get('ticketNumber') or ((proj or {}).get('projectName') or ''), 'title': (t or {}).get('title') or (taak or {}).get('title') or '',
                  'employee': r['mensen'].get(x.get('resourceID'), ''), 'level': 'L1' if n in ('l1', 'l1lead') else 'L2' if n == 'l2' else '',
                  'role': rol.get('name') or '', 'notes': notities, 'resourceId': x.get('resourceID'),
                  'hours': round(uren, 2), 'rate': round(tarief, 2), 'amount': round(uren * tarief, 2),
                  'contract': (con or {}).get('contractName') or '', 'open': open_t(t) if t else False,
                  **({'corrected': True, 'rejectReason': ak.get('reason') or ''} if gecorrigeerd else {})}, sl, **info)
    for x in r.get('charges') or []:   # producten op tickets: verkoopprijs x aantal, ook op een contract
        lid = f"p{x['id']}"
        t = r['tickets'].get(x.get('ticketID'))
        if lid in gedaan or not t or t.get('companyID') in (None, ''):
            continue
        # ook bij een Full Service / Recurring Service-contract: het product (bijv. een toetsenbord) wordt gefactureerd, de uren niet
        con_t = (r['contracten'].get(t.get('contractID')) or {}).get('contractName') or '' if t.get('contractID') else ''
        k = klant(t['companyID'])
        sl, info = t_groep(k, t)
        regel(k, {'id': lid, 'kind': 'product', 'date': str(x.get('datePurchased') or '')[:10], 'ticketId': t['id'], 'ref': t.get('ticketNumber') or '',
                  'title': t.get('title') or '', 'employee': '', 'level': '', 'role': '', 'notes': f"Product: {x.get('name') or ''}",
                  'hours': 0, 'qty': float(x.get('unitQuantity') or 0), 'rate': round(float(x.get('unitPrice') or 0), 2),
                  'amount': round(float(x.get('unitQuantity') or 0) * float(x.get('unitPrice') or 0), 2), 'contract': con_t,
                  **({'productOnContract': True} if con_t else {}), 'open': open_t(t)}, sl, **info)
    for x in r.get('pcharges') or []:   # producten op projecten (v2.118): 'q<id>'
        lid = f"q{x['id']}"
        pr = (r.get('projecten') or {}).get(x.get('projectID')) or {}
        if lid in gedaan or pr.get('companyID') in (None, ''):
            continue
        k = klant(pr['companyID'])
        sl, info = p_groep(pr)
        regel(k, {'id': lid, 'kind': 'product', 'date': str(x.get('datePurchased') or '')[:10], 'ticketId': None, 'projectId': pr.get('id'),
                  'ref': pr.get('projectName') or '', 'title': f"Project {pr.get('projectName') or ''}", 'employee': '', 'level': '', 'role': '',
                  'notes': f"Product: {x.get('name') or ''}", 'hours': 0, 'qty': float(x.get('unitQuantity') or 0),
                  'rate': round(float(x.get('unitPrice') or 0), 2), 'amount': round(float(x.get('unitQuantity') or 0) * float(x.get('unitPrice') or 0), 2),
                  'contract': '', 'open': False}, sl, **info)
    for m in r.get('mijlpalen') or []:   # vaste prijs: alleen als het ticket of project is afgerond (vóór het einde van de maand)
        lid = f"m{m['id']}"
        cid = (m.get('contract') or {}).get('companyID')
        if lid in gedaan or cid in (None, ''):
            continue
        t = r['tickets'].get(m.get('ticketId')) if m.get('ticketId') else None
        pr = (r.get('projecten') or {}).get(m.get('projectId')) if m.get('projectId') and not t else None
        naam = (m.get('contract') or {}).get('contractName') or m.get('title') or 'Vaste prijs'
        bedrag = round(float(m.get('amount') or 0), 2)
        if t:
            klaar = str(t.get('status')) in klaar_t
            datum = str(t.get('completedDate') or '')[:10]
        elif pr:
            klaar = str(pr.get('status')) in klaar_p
            datum = str(pr.get('completedDateTime') or '')[:10]
        else:
            klaar, datum = True, ''   # geen ticket of project gevonden: factureerbaar, met waarschuwing (zelf controleren)
        if not klaar or (datum and datum >= p['tot'][:10]):
            loopt.append({'id': lid, 'companyId': cid, 'company': r['bedrijven'].get(cid, ''), 'amount': bedrag, 'contract': naam,
                          'kind': 'ticket' if t else 'project', 'ticketId': (t or {}).get('id'), 'projectId': (pr or {}).get('id'),
                          'ref': (t or {}).get('ticketNumber') or (pr or {}).get('projectName') or '', 'title': (t or {}).get('title') or (pr or {}).get('projectName') or naam,
                          'reason': 'afgerond na deze maand' if klaar else ('ticket loopt nog' if t else 'project loopt nog')})
            continue
        k = klant(cid)
        if t:
            sl, info = t_groep(k, t)
        elif pr:
            sl, info = p_groep(pr)
        else:
            sl, info = f"C{m.get('contractID')}", {'kind': 'contract', 'ref': 'Vaste prijs', 'title': naam, 'open': False}
        regel(k, {'id': lid, 'kind': 'fixed', 'date': datum or str(m.get('dateDue') or '')[:10], 'ticketId': (t or {}).get('id'), 'projectId': (pr or {}).get('id'),
                  'ref': (t or {}).get('ticketNumber') or (pr or {}).get('projectName') or 'Vaste prijs',
                  'title': (t or {}).get('title') or (pr or {}).get('projectName') or naam, 'employee': '', 'level': '', 'role': '',
                  'notes': f'Vaste prijs: {naam}', 'hours': 0, 'qty': 1, 'rate': bedrag, 'amount': bedrag, 'contract': naam, 'contractId': m.get('contractID'),
                  'open': False, **({} if (t or pr) else {'noCarrier': True})}, sl, **info)
    # Tickets op Ready to Invoice zonder uren (bijv. een licentiewijziging) horen hier NIET: die lopen via de abonnementswijzigingen.
    uit = []
    for k in klanten.values():
        k['lines'].sort(key=lambda l: (l['date'], l['ref']))
        tickets = sorted(k['tickets'].values(), key=lambda t: t['number'])
        groepen = []
        for g in k.pop('groupMap').values():
            ls = [l for l in k['lines'] if l['group'] == g['key']]
            prod = any(l['kind'] == 'product' for l in ls)
            uren = any(l['kind'] == 'hours' for l in ls)
            soort = (('Vaste prijs' + (' + uren' if uren else '') + (' + producten' if prod else '')) if g['fixed'] else 'Producten' if not uren
                     else 'Uurtje factuurtje' + (' + producten' if prod else ''))
            groepen.append({**g, 'type': soort, 'label': f"{g['ref'] or g['title']} · {soort.lower()}" if g['kind'] != 'contract' else f"{g['title']} · vaste prijs",
                            'lines': len(ls), 'hours': round(sum(l['hours'] for l in ls), 2), 'subtotal': round(sum(l['amount'] for l in ls), 2)})
        groepen.sort(key=lambda g: (g['kind'] != 'ticket', g['ref']))
        k2 = {**k, 'tickets': tickets, 'groups': groepen}
        facturen = _facturen(k2, st['indeling'].get(f"{k['id']}@{p['code']}") or {}, st, p['code'])
        sub = round(sum(l['amount'] for l in k['lines']), 2)
        alle_ok = all(f['approved'] and not f['approved']['changed'] for f in facturen)
        uit.append({**k2, 'invoices': facturen, 'hours': round(sum(l['hours'] for l in k['lines']), 2), 'subtotal': sub, 'vat': round(sub * BTW, 2),
                    'total': round(sub * (1 + BTW), 2), 'ids': sorted((l['id'] for l in k['lines']), key=str),
                    'noRate': sum(1 for l in k['lines'] if not l['rate']), 'openLines': sum(1 for l in k['lines'] if l.get('open')),
                    'earlierLines': sum(1 for l in k['lines'] if l.get('earlier')),
                    'approved': ({'by': facturen[0]['approved']['by'], 'at': facturen[0]['approved']['at'], 'changed': False} if alle_ok
                                 else {'by': '', 'at': '', 'changed': True, 'partial': True} if any(f['approved'] for f in facturen) else None)})
    uit.sort(key=lambda k: (-k['total'], k['name'].lower()))
    res = {'customers': uit, 'period': p, 'at': datetime.now().strftime('%H:%M'),
           'totals': {'customers': len(uit), 'subtotal': round(sum(k['subtotal'] for k in uit), 2), 'total': round(sum(k['total'] for k in uit), 2),
                      'hours': round(sum(k['hours'] for k in uit), 1), 'invoices': sum(len(k['invoices']) for k in uit),
                      'approved': sum(1 for k in uit for f in k['invoices'] if f['approved'] and not f['approved']['changed']),
                      'approvedCustomers': sum(1 for k in uit if all(f['approved'] and not f['approved']['changed'] for f in k['invoices'])),
                      'atErrors': sum(1 for k in uit for f in k['invoices'] if (f['approved'] or {}).get('atErrors')),
                      'products': round(sum(l['amount'] for k in uit for l in k['lines'] if l['kind'] == 'product'), 2),
                      'hoursAmount': round(sum(l['amount'] for k in uit for l in k['lines'] if l['kind'] == 'hours'), 2),
                      'fixed': round(sum(l['amount'] for k in uit for l in k['lines'] if l['kind'] == 'fixed'), 2),
                      'earlier': sum(k['earlierLines'] for k in uit),
                      'running': round(sum(x['amount'] for x in loopt), 2)},
           'running': sorted(loopt, key=lambda x: (x['company'].lower(), x['ref'])),
           'waiting': sorted(wachten, key=lambda x: (x['employee'], x['date'])),
           'history': [{k: v for k, v in b.items() if k not in ('ids',)} for b in sorted(st['verwerkt'], key=lambda b: b.get('at', ''), reverse=True)[:40]],
           'invoiceStatus': r['eind']['invoice'] is not None, 'postedHours': r.get('alGeboekt', 0), 'postedKnown': r.get('geboektBekend', True),
           'carryMonths': OVERLOOP,
           'rejected': sorted(afgekeurd, key=lambda a: (a.get('employee') or '', a.get('date') or '')),
           'writtenOff': list(reversed(st['nul']))[:100]}
    _CACHE[sleutel] = (time.time(), res)
    return res


def _tijd_ok(l: dict) -> bool:
    """Uren mogen pas verder (goedkeuren = Approve & Post) als de week van de medewerker is goedgekeurd (tijdgoedkeuring)."""
    from .h_tijdgoedkeuring import goedgekeurd
    if l.get('kind') in ('product', 'fixed') or not str(l.get('id')).isdigit():
        return True
    return goedgekeurd(l.get('resourceId'), l.get('date'), l.get('id'))   # alleen regels uit de goedgekeurde set (audit B2)


@api('fa.overzicht')
def fa_overzicht(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    # tijdregels die op de tijdgoedkeuring wachten staan al apart ('waiting') en nooit op een factuur
    return overzicht(b.get('period'), bool(b.get('fresh')))


def _klant(c: Ctx, b: dict) -> tuple[dict, dict]:
    d = overzicht(b.get('period'), False)
    k = next((x for x in d['customers'] if str(x['id']) == str(b.get('companyId'))), None)
    if not k:
        raise ApiFout('Deze klant staat niet (meer) in de lijst. Ververs het overzicht.')
    return d, k


def _gekozen(d: dict, b: dict) -> list[tuple[dict, dict]]:
    """(klant, factuur)-paren uit {invoices: [{companyId, n}]}, {companyId, n} of {companyIds} (= alle facturen van die klanten)."""
    per = {str(k['id']): k for k in d['customers']}
    paren = []
    if b.get('invoices'):
        for x in b['invoices']:
            k = per.get(str(x.get('companyId')))
            f = next((f for f in (k or {}).get('invoices') or [] if f['n'] == int(x.get('n') or 1)), None)
            if k and f:
                paren.append((k, f))
    elif b.get('companyIds') is not None:
        for cid in b['companyIds']:
            k = per.get(str(cid))
            paren += [(k, f) for f in (k or {}).get('invoices') or []]
    elif b.get('companyId') is not None:
        k = per.get(str(b['companyId']))
        if k:
            if b.get('n') is None:
                paren += [(k, f) for f in k['invoices']]
            else:
                f = next((f for f in k['invoices'] if f['n'] == int(b['n'])), None)
                paren += [(k, f)] if f else []
    if not paren:
        raise ApiFout('Deze factuur staat niet (meer) in de lijst. Ververs het overzicht.')
    return paren


@api('fa.indeling')
def fa_indeling(c: Ctx, b: dict) -> dict:
    """{period, companyId, mode: 'total'|'separate'} of {period, companyId, assign: {onderdeel: factuurnummer}}: wat samen op één
    factuur gaat. Een wijziging trekt de goedkeuringen van die klant in die maand in (de inhoud verandert)."""
    _zet_auth(c)
    d, k = _klant(c, b)
    code = d['period']['code']
    sleutels = [g['key'] for g in k['groups']]
    if b.get('mode') == 'separate':
        nieuw = {s: i + 1 for i, s in enumerate(sleutels)}
    elif b.get('mode') == 'total':
        nieuw = {}
    else:
        with _lock:
            oud = _stand(True)['indeling'].get(f"{k['id']}@{code}") or {}
        nieuw = {s: int(oud.get(s) or 1) for s in sleutels}
        for s, n in (b.get('assign') or {}).items():
            if s in nieuw:
                nieuw[s] = max(1, int(n or 1))
        volg = {n: i + 1 for i, n in enumerate(sorted(set(nieuw.values())))}   # nummers aaneengesloten vanaf 1
        nieuw = {s: volg[n] for s, n in nieuw.items()}
        if set(nieuw.values()) == {1}:
            nieuw = {}
    with _lock:
        st = _stand(True)
        if nieuw:
            st['indeling'][f"{k['id']}@{code}"] = nieuw
        else:
            st['indeling'].pop(f"{k['id']}@{code}", None)
        for s in [s for s in st['goedgekeurd'] if s == f"{k['id']}@{code}" or s.startswith(f"{k['id']}@{code}#")]:
            st['goedgekeurd'].pop(s)
        _bewaar(st)
    aantal = len(set(nieuw.values())) or 1
    c.L(f"Facturatie {k['name']}: " + ('één totaalfactuur.' if aantal == 1 else f'{aantal} facturen.'))
    return {'invoices': aantal}


@api('fa.goedkeuren')
def fa_goedkeuren(c: Ctx, b: dict) -> dict:
    """Goedkeuren (of intrekken, undo) van facturen: {companyId, n}, {invoices: [{companyId, n}]} of {companyIds} (alle facturen)."""
    _zet_auth(c)
    d = overzicht(b.get('period'), False)
    paren = _gekozen(d, b)
    wie, nu = _wie(c), datetime.now().isoformat(timespec='minutes')
    # Autotask: goedkeuring (Billing Approval) op de tijdregels; posten (Approve and Post) kan Autotask niet via de API
    from . import h_autotask as A
    from .h_tarieven import tijd_goedkeuren
    at = A._at()
    alle_tijd = [l for _, f in paren for l in f['lines'] if l.get('kind') == 'hours' and str(l['id']).isdigit()]
    tijd_ids = [l['id'] for l in alle_tijd]
    at_res = tijd_goedkeuren(at, tijd_ids, A.ik_namens(at), intrekken=bool(b.get('undo'))) if tijd_ids else {'ok': 0, 'errors': []}
    code = d['period']['code']
    with _lock:
        st = _stand(True)
        for k, f in paren:
            st['goedgekeurd'].pop(f"{k['id']}@{code}", None)   # oude sleutel (vóór v2.124)
            if b.get('undo'):
                st['goedgekeurd'].pop(f"{k['id']}@{code}#{f['n']}", None)
            else:   # audit C6: wat Autotask weigerde blijft bij de goedkeuring staan (oranje in de lijst, 'Opnieuw naar Autotask')
                mijn = {str(l['id']) for l in f['lines'] if l.get('kind') == 'hours'}
                fl = [e for e in at_res.get('errors') or [] if str(e).split(':', 1)[0] in mijn]
                st['goedgekeurd'][f"{k['id']}@{code}#{f['n']}"] = {'ids': f['ids'], 'by': wie, 'at': nu, 'total': f['total'], **({'atErrors': fl[:50]} if fl else {})}
        _bewaar(st)
    bedrag = sum(f['total'] for _, f in paren)
    namen = sorted({k['name'] for k, _ in paren})
    c.L(f"Facturatie: {len(paren)} factuur/facturen ({', '.join(namen)[:200]}) " + ('goedkeuring ingetrokken.' if b.get('undo') else f'goedgekeurd (€ {bedrag:.2f} incl. btw).'))
    if tijd_ids:
        c.L(f"Autotask: {at_res['ok']} tijdregel(s) " + ('goedkeuring ingetrokken' if b.get('undo') else 'goedgekeurd (klaar om te posten in Autotask: Approve and Post)')
            + (f"; {len(at_res['errors'])} niet gelukt" if at_res['errors'] else '') + '.')
    return {'ok': len(paren), 'autotask': at_res}


def _verwerk(c: Ctx, at, d: dict, k: dict, f: dict, ref: str, sluiten: bool) -> dict:
    """Eén factuur verwerkt in Exact: notitie op elk ticket en project, Ready to Invoice-tickets op Complete (open tickets blijven
    open, afgeronde blijven afgerond), vaste prijs-mijlpalen op Billed, regels uit de lijst (historie)."""
    from . import h_autotask as A
    from .h_wijzigingen import tickets_met_open_wijziging
    gesloten, fout = 0, []
    gesloten_nrs: list = []   # audit C8: voor de waarschuwing bij terugzetten
    vast_billed = 0
    compleet = A.eindstatussen(at)['complete']
    nog_wijz = tickets_met_open_wijziging()
    wie = _wie(c)
    kop = 'Gefactureerd in Exact' + (f' ({ref})' if ref else '')
    for t in f['tickets']:
        ls = [l for l in f['lines'] if l.get('ticketId') == t['id']]
        tekst = (f"Gefactureerd in Exact{(' - factuur ' + ref) if ref else ''} op {datetime.now():%d-%m-%Y} door {wie}.\n"
                 f"Periode: {_bereik(f['lines'])}. Op deze factuur: {sum(x['hours'] for x in ls):.2f} uur, EUR {sum(x['amount'] for x in ls):.2f} excl. btw.")
        try:
            A._notitie(at, int(t['id']), kop, tekst, A._instellingen())
        except ApiFout as e:
            fout.append(f"notitie {t.get('number') or t['id']}: {str(e)[:120]}")
        if sluiten and t.get('rti') and int(t['id']) not in nog_wijz:   # alleen Ready to Invoice -> Complete; wijziging nog open = blijft
            try:
                at.req('PATCH', 'Tickets', {'id': t['id'], 'status': compleet})
                gesloten += 1
                gesloten_nrs.append(str(t.get('number') or t['id']))
            except ApiFout as e:
                fout.append(f"{t.get('number') or t['id']}: {str(e)[:120]}")
    for pid in f.get('projects') or []:
        ls = [l for l in f['lines'] if l.get('projectId') == pid]
        tekst = (f"Gefactureerd in Exact{(' - factuur ' + ref) if ref else ''} op {datetime.now():%d-%m-%Y} door {wie}. Periode: {_bereik(f['lines'])}. "
                 f"Op deze factuur: {sum(x['hours'] for x in ls):.2f} uur, EUR {sum(x['amount'] for x in ls):.2f} excl. btw.")
        try:
            inst = A._instellingen()
            pl = at.picklists('ProjectNotes')
            body = {'projectID': int(pid), 'title': kop[:250], 'description': tekst, 'isAnnouncement': False,
                    'noteType': (pl.get('noteType') or [{'value': inst.get('noteType') or 1}])[0]['value'], 'publish': inst.get('publish') or 1}
            try:
                at.req('POST', f'Projects/{int(pid)}/Notes', body)
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                at.req('POST', 'ProjectNotes', body)
        except ApiFout as e:
            log.info('Facturatie: notitie op project %s niet gelukt (%s)', pid, e)
    vast = [l for l in f['lines'] if l.get('kind') == 'fixed']
    if vast:   # vaste prijs: mijlpaal in Autotask op 'Billed' (gefactureerd)
        try:
            billed = next((p['value'] for p in at.picklists('ContractMilestones').get('status', [])
                           if re.search(r'billed|gefactureerd|invoiced', str(p.get('label') or ''), re.I) and not re.search(r'not|niet|ready', str(p.get('label') or ''), re.I)), None)
        except ApiFout:
            billed = None
        for l in vast:
            if billed is None:
                fout.append('mijlpaalstatus Billed niet gevonden in Autotask: zet de vaste prijs daar zelf op gefactureerd')
                break
            mid = int(str(l['id'])[1:])
            try:
                try:
                    at.req('PATCH', f"Contracts/{int(l['contractId'])}/Milestones", {'id': mid, 'status': billed})
                except ApiFout:
                    at.req('PATCH', 'ContractMilestones', {'id': mid, 'status': billed})
                vast_billed += 1
            except (ApiFout, TypeError, ValueError) as e:
                fout.append(f"vaste prijs {l.get('ref')}: {str(e)[:120]}")
    with _lock:
        st = _stand(True)
        st['verwerkt'].append({'id': uuid.uuid4().hex[:10], 'company': k['id'], 'name': k['name'], 'invoice': f['n'], 'label': f['label'], 'groups': f['groups'],
                               'ids': f['ids'], 'tickets': [t['id'] for t in f['tickets']], 'projects': f.get('projects') or [],
                               'hours': f['hours'], 'total': f['total'], 'subtotal': f['subtotal'], 'ref': ref[:60], 'period': _bereik(f['lines']),
                               'periodCode': d['period']['code'], 'by': wie, 'at': datetime.now().isoformat(timespec='minutes'),
                               'fixed': vast_billed, 'closedTickets': gesloten_nrs})
        st['goedgekeurd'].pop(f"{k['id']}@{d['period']['code']}#{f['n']}", None)
        st['goedgekeurd'].pop(f"{k['id']}@{d['period']['code']}", None)
        _bewaar(st)
    c.L(f"Facturatie {k['name']} ({f['label']}): verwerkt in Exact (€ {f['total']:.2f})" + (f', {gesloten} ticket(s) op Complete' if gesloten else '') + '.')
    return {'closed': gesloten, 'errors': fout}


@api('fa.verwerkt')
def fa_verwerkt(c: Ctx, b: dict) -> dict:
    """Verwerkt in Exact: {companyId, n, ref} voor één factuur, of {invoices}/{companyIds} voor meerdere (alleen goedgekeurde;
    factuurnummer dan per factuur in 'refs' {"klant#n": nummer} of leeg)."""
    from . import h_autotask as A
    _zet_auth(c)
    d = overzicht(b.get('period'), False)
    paren = _gekozen(d, b)
    at = A._at()
    ok, gesloten, fout = 0, 0, []
    for k, f in paren:
        if not f['approved'] or f['approved']['changed']:
            fout.append(f"{k['name']} ({f['label']}): eerst goedkeuren" + (' (gewijzigd sinds de goedkeuring)' if f['approved'] else ''))
            continue
        ref = str((b.get('refs') or {}).get(f"{k['id']}#{f['n']}") or (b.get('ref') if len(paren) == 1 else '') or '').strip()
        try:
            r = _verwerk(c, at, d, k, f, ref, b.get('closeTickets', True))
            ok += 1
            gesloten += r['closed']
            fout += r['errors']
        except ApiFout as e:
            fout.append(f"{k['name']} ({f['label']}): {str(e)[:160]}")
    if not ok and len(paren) == 1 and fout:
        raise ApiFout(fout[0])
    return {'ok': ok, 'closed': gesloten, 'errors': fout}


@api('fa.terug')
def fa_terug(c: Ctx, b: dict) -> dict:
    """Een verwerkte factuur terugzetten (bijv. per ongeluk afgevinkt): de regels komen terug in de lijst. Een mijlpaal die al op
    Billed staat, blijft dat in Autotask (zet hem daar terug als dat nodig is)."""
    _zet_auth(c)
    with _lock:
        st = _stand(True)
        weg = [v for v in st['verwerkt'] if v.get('id') == b.get('id')]
        if not weg:
            raise ApiFout('Niet gevonden in de historie.')
        st['verwerkt'] = [v for v in st['verwerkt'] if v.get('id') != b.get('id')]
        _bewaar(st)
    c.L(f"Facturatie {weg[0].get('name')}: teruggezet in de lijst.")
    return {'fixed': weg[0].get('fixed', sum(1 for i in weg[0].get('ids') or [] if str(i).startswith('m'))), 'closedTickets': weg[0].get('closedTickets') or []}


@api('fa.pdf')
def fa_pdf(c: Ctx, b: dict) -> dict:
    """PDF-specificatie van één factuur ({companyId, n}); zonder n de hele klant (alle onderdelen)."""
    from .h_facturatie_pdf import maak_pdf
    from .h_rapport import _openen
    _zet_auth(c)
    d, k = _klant(c, b)
    if b.get('n') is not None:
        f = next((f for f in k['invoices'] if f['n'] == int(b['n'])), None)
        if not f:
            raise ApiFout('Deze factuur staat niet (meer) in de lijst. Ververs het overzicht.')
        doc = {**k, **{x: f[x] for x in ('lines', 'tickets', 'hours', 'subtotal', 'vat', 'total', 'approved')},
               'invoiceLabel': f['label'] if len(k['invoices']) > 1 else ''}
        extra = f"-{f['n']}" if len(k['invoices']) > 1 else ''
    else:
        doc, extra = k, ''
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    naam = re.sub(r'[^A-Za-z0-9 _.-]+', '', k['name']).strip().replace(' ', '-')[:60] or 'klant'
    dag = datetime.now().strftime('%Y-%m-%d')
    pad = map_ / f"Factuurspecificatie-{naam}-{dag}{extra}.pdf"
    n = 2
    while pad.exists():
        pad = pad.with_name(f"Factuurspecificatie-{naam}-{dag}{extra}-{n}.pdf")
        n += 1
    pad.write_bytes(maak_pdf(doc, _bereik(doc['lines']), _wie(c)))
    c.L(f'Factuurspecificatie opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}

# ---------------------------------------------------------------- Corrigeren (v2.77.3): niet factureren (€ 0) of afkeuren, per regel of in bulk
def _regels(b: dict) -> tuple[dict, list[dict]]:
    """De gekozen regels uit het overzicht van die maand (ids als getal of 'p..'), met de klant erbij."""
    d = overzicht(b.get('period'), False)
    gekozen = {str(i) for i in b.get('ids') or []}
    uit = [{**l, 'companyId': k['id'], 'company': k['name']} for k in d['customers'] for l in k['lines'] if str(l['id']) in gekozen]
    if not uit:
        raise ApiFout('Geen van deze regels staat (nog) in de lijst. Ververs het overzicht.')
    return d, uit


@api('fa.nul')
def fa_nul(c: Ctx, b: dict) -> dict:
    """{period, ids, reason}: niet factureren. Uren: in Autotask op niet-factureerbaar (isNonBillable; lukt dat niet, dan te
    factureren uren op 0). Producten: niet meer factureerbaar aan de klant. Terug te draaien via fa.nul.terug."""
    from . import h_autotask as A
    _zet_auth(c)
    d, regels = _regels(b)
    reden = str(b.get('reason') or '').strip()[:300]
    at = A._at()
    ok, fout, log_ = 0, [], []
    for l in regels:
        try:
            if l.get('kind') == 'fixed':
                raise ApiFout('een vaste prijs haal je niet weg met Niet factureren; pas het contract of de mijlpaal aan in Autotask')
            if l.get('kind') == 'product' and str(l['id']).startswith('q'):   # product op een project
                cid = int(str(l['id'])[1:])
                try:
                    at.req('PATCH', f"Projects/{int(l['projectId'])}/Charges", {'id': cid, 'isBillableToCompany': False})
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('PATCH', 'ProjectCharges', {'id': cid, 'isBillableToCompany': False})
                hoe = 'product'
            elif l.get('kind') == 'product':
                cid = int(str(l['id'])[1:])
                try:
                    at.req('PATCH', f"Tickets/{int(l['ticketId'])}/Charges", {'id': cid, 'isBillableToCompany': False})
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('PATCH', 'TicketCharges', {'id': cid, 'isBillableToCompany': False})
                hoe = 'product'
            else:
                try:
                    at.req('PATCH', 'TimeEntries', {'id': int(l['id']), 'isNonBillable': True})
                    hoe = 'nonbillable'
                except ApiFout as e:   # te factureren uren (hoursToBill) zijn alleen-lezen in Autotask: niet-factureerbaar is de enige weg
                    raise ApiFout(f'Autotask weigert deze tijdregel te wijzigen (meestal: de timesheet is al ingediend of de tijd is al geboekt). {str(e)[:160]}', e.status) from None
            ok += 1
            log_.append({'id': l['id'], 'how': hoe, 'ticketId': l.get('ticketId'), 'projectId': l.get('projectId'), 'company': l['company'], 'ref': l.get('ref'), 'title': l.get('title'),
                         'employee': l.get('employee'), 'hours': l.get('hours'), 'amount': l.get('amount'), 'reason': reden, 'by': _wie(c),
                         'at': datetime.now().isoformat(timespec='minutes'), 'period': d['period']['code']})
        except ApiFout as e:
            fout.append(f"{l.get('ref') or l['id']}: {str(e)[:160]}")
    with _lock:
        st = _stand(True)
        st['nul'].extend(log_)
        for x in log_:
            st['afgekeurd'].pop(str(x['id']), None)
        _bewaar(st)
    c.L(f'Facturatie: {ok} regel(s) niet gefactureerd (€ 0)' + (f'; {len(fout)} niet gelukt' if fout else '') + '.')
    return {'ok': ok, 'failed': len(fout), 'errors': fout}


@api('fa.nul.terug')
def fa_nul_terug(c: Ctx, b: dict) -> dict:
    """{id}: 'niet factureren' terugdraaien (weer factureerbaar)."""
    from . import h_autotask as A
    _zet_auth(c)
    with _lock:
        st = _stand(True)
        x = next((v for v in reversed(st['nul']) if str(v.get('id')) == str(b.get('id'))), None)
    if not x:
        raise ApiFout('Niet gevonden.')
    at = A._at()
    if x['how'] == 'product' and str(x['id']).startswith('q'):
        cid = int(str(x['id'])[1:])
        try:
            at.req('PATCH', f"Projects/{int(x['projectId'])}/Charges", {'id': cid, 'isBillableToCompany': True})
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'ProjectCharges', {'id': cid, 'isBillableToCompany': True})
    elif x['how'] == 'product':
        cid = int(str(x['id'])[1:])
        try:
            at.req('PATCH', f"Tickets/{int(x['ticketId'])}/Charges", {'id': cid, 'isBillableToCompany': True})
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'TicketCharges', {'id': cid, 'isBillableToCompany': True})
    elif x['how'] == 'zero':
        at.req('PATCH', 'TimeEntries', {'id': int(x['id']), 'hoursToBill': float(x.get('hours') or 0)})
    else:
        from .h_tarieven import weer_factureerbaar
        weer_factureerbaar(at, int(x['id']))
    with _lock:
        st = _stand(True)
        st['nul'] = [v for v in st['nul'] if str(v.get('id')) != str(x['id'])]
        _bewaar(st)
    c.L(f"Facturatie: {x.get('ref') or x['id']} weer factureerbaar.")
    return {}


@api('fa.afkeuren')
def fa_afkeuren(c: Ctx, b: dict) -> dict:
    """{period, ids, reason, mail}: afkeuren (inhoud onduidelijk of klopt niet). De regels gaan van de factuur af tot de medewerker
    tijd of omschrijving aanpast (dan komen ze vanzelf terug, gemarkeerd) of tot je het afkeuren intrekt. Met mail: elke medewerker
    krijgt een e-mail met zijn regels en de reden."""
    _zet_auth(c)
    d, regels = _regels(b)
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom (komt in de e-mail aan de medewerker).')
    regels = [l for l in regels if l.get('kind') == 'hours']
    if not regels:
        raise ApiFout('Alleen tijdregels kunnen worden afgekeurd (een product haal je eraf met Niet factureren).')
    nu = datetime.now().isoformat(timespec='minutes')
    wie = _wie(c)
    with _lock:
        st = _stand(True)
        for l in regels:
            st['afgekeurd'][str(l['id'])] = {'hours': l['hours'], 'notes': l.get('notes') or '', 'reason': reden[:500], 'by': wie, 'at': nu, 'date': l.get('date'),
                                             'ref': l.get('ref'), 'title': l.get('title'), 'employee': l.get('employee'), 'resourceId': l.get('resourceId'),
                                             'ticketId': l.get('ticketId'), 'amount': l.get('amount'), 'period': d['period']['code']}
        _bewaar(st)
    gemaild, mailfout = 0, []
    if b.get('mail', True):
        gemaild, mailfout = _mail_afgekeurd(c, regels, reden, d['period']['label'])
    c.L(f'Facturatie: {len(regels)} tijdregel(s) afgekeurd' + (f', {gemaild} medewerker(s) gemaild' if gemaild else '') + '.')
    return {'ok': len(regels), 'mailed': gemaild, 'mailErrors': mailfout}


def _mail_afgekeurd(c: Ctx, regels: list[dict], reden: str, maand: str) -> tuple[int, list[str]]:
    from . import h_autotask as A
    from .h_mail import afzender, opmaak, verstuur
    from .h_servicedesk import _link
    at = A._at()
    van = afzender(c.staat)
    per: dict = {}
    for l in regels:
        if l.get('resourceId'):
            per.setdefault(l['resourceId'], []).append(l)
    n, fout = 0, []
    for rid, ls in per.items():
        try:
            mail = str((at.req('GET', f'Resources/{int(rid)}').get('item') or {}).get('email') or '').strip()
            if not mail:
                raise ApiFout('geen e-mailadres in Autotask')
            tekst = '\n'.join(f"{x.get('date') or ''} · {x.get('ref') or ''} {x.get('title') or ''} · {x.get('hours')} uur: {x.get('notes') or '(geen omschrijving)'}" for x in ls)
            link = _link(at, ls[0]['ticketId']) if ls[0].get('ticketId') else ''
            html_ = opmaak(f'Tijdregistratie afgekeurd ({maand})', f'{len(ls)} tijdregel(s) van jou zijn afgekeurd voor de factuur van {maand}. '
                           'Pas de tijd of de omschrijving aan in Autotask of in Justdata beheer (Timesheet of het ticket); daarna komt de regel vanzelf terug in de facturatie.',
                           [('Reden', reden), ('Afgekeurd door', _wie(c))], tekst, ('Ticket openen', link) if len(ls) == 1 and link else None)
            verstuur(van, [mail], f'Tijdregistratie afgekeurd: {len(ls)} regel(s) ({maand})', html_)
            n += 1
        except ApiFout as e:
            fout.append(f"{ls[0].get('employee') or rid}: {str(e)[:120]}")
    return n, fout


@api('fa.afkeuren.terug')
def fa_afkeuren_terug(c: Ctx, b: dict) -> dict:
    """{ids}: afkeuren intrekken (de regels komen terug in de lijst)."""
    _zet_auth(c)
    with _lock:
        st = _stand(True)
        n = sum(1 for i in b.get('ids') or [] if st['afgekeurd'].pop(str(i), None))
        _bewaar(st)
    c.L(f'Facturatie: afkeuren ingetrokken voor {n} regel(s).')
    return {'ok': n}

