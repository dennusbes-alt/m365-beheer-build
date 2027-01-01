"""Contracten vanuit Sales (snelle invoer, sales en de app-beheerder; 'sa.'-poort is_sales).

- Vaste prijs-ticket (`sa.vasteprijs`): bijv. 'Nieuwe computer' = product(en) uit de voorraad (TicketCharges, gewoon
  gefactureerd) + installatie voor een vaste prijs. De app maakt een Fixed Price-contract (nooit het standaardcontract), een
  mijlpaal (ContractMilestones) met de vaste prijs en een ticket op dat contract (uren vallen dan niet apart op de factuur).
- Vaste prijs voor een project (`sa.contract.vast` met opportunityId), bijv. een afgesproken migratieprijs: Fixed Price-contract
  + mijlpaal; het project van de kans krijgt dat contract (nu als het project er al is, anders bij pr.vankans). Koppeling
  kans -> contract gedeeld als 'sales-contracten'.
- Full Service (`sa.contract.full`): Recurring Service-contract (contractType 7) als standaardcontract van de klant, met de dienst
  (ContractServices, maandprijs als adjustedPrice) en after hours / emergency uitgesloten (ContractExclusionBillingCodes voor
  de werktype-codes met die naam). Alles valt eronder behalve die codes.
Verplicht bij Contracts (docs): companyID (actieve Customer), contractName, contractType, startDate < endDate, status,
timeReportingRequiresStartAndStopTimes; niet-recurring ook estimatedCost/Hours/Revenue; recurring ook contractPeriodType, setupFee.
NIET getest met een echte Autotask (picklistwaarden contractType/status/periode, child-URL's Milestones/Services).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_sales

log = logging.getLogger('m365beheer')
BUITEN_UREN = re.compile(r'after.?hours|emergency|spoed|nood|buiten\s*(kantoor|werk)?\s*(uren|tijd)', re.I)


def _eis(c: Ctx) -> None:
    if not is_sales(c.staat):
        raise ApiFout('Contracten maken doen sales en de app-beheerder.')


def _iso(d: datetime) -> str:
    return d.strftime('%Y-%m-%dT00:00:00Z')


def _pl(at, ent: str, veld: str) -> list[dict]:
    return at.picklists(ent).get(veld, [])


def _label(at, ent: str, veld: str, patroon: str, standaard=None):
    from .h_sales import getal
    return getal(next((p['value'] for p in _pl(at, ent, veld) if re.search(patroon, str(p.get('label') or ''), re.I)), standaard))


def soort(at, wat: str):
    if wat == 'fixed':
        w = _label(at, 'Contracts', 'contractType', r'fixed|vaste')
    else:
        w = _label(at, 'Contracts', 'contractType', r'recurring|terugkerend', 7)
    if w is None:
        raise ApiFout("Autotask kent het contracttype 'Fixed Price' niet.")
    return w


def _actief(at):
    st = _pl(at, 'Contracts', 'status')
    from .h_sales import getal
    return getal(next((p['value'] for p in st if re.fullmatch(r'\s*(active|actief)\s*', str(p.get('label') or ''), re.I)),
                      next((p['value'] for p in st if p.get('default')), 1)))


def _post_kind(at, ouder: str, oid: int, kind: str, los: str, body: dict) -> dict:
    try:
        return at.req('POST', f'{ouder}/{oid}/{kind}', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        return at.req('POST', los, body)


def eis_klant(at, company: int) -> None:
    """Autotask maakt alleen contracten voor een actief bedrijf van het type Customer. Vooraf controleren, met een duidelijke melding;
    de app wijzigt het bedrijfstype hier nooit zelf. Niet te lezen = doorgaan (Autotask beslist)."""
    try:
        x = (at.req('GET', f'Companies/{int(company)}') or {}).get('item') or {}
        soorten = {str(p.get('value')): str(p.get('label') or '') for p in at.picklists('Companies').get('companyType', [])}
    except ApiFout as e:
        log.info('Bedrijf %s controleren voor een contract: %s', company, str(e)[:120])
        return
    naam, soort_ = x.get('companyName') or 'Dit bedrijf', soorten.get(str(x.get('companyType')), '')
    if x and x.get('isActive') in (False, 0):
        raise ApiFout(f'{naam} staat in Autotask op inactief. Maak het bedrijf eerst actief; er is nog niets aangemaakt.')
    if int(company) and soort_ and not re.search(r'customer|klant', soort_, re.I):   # bedrijf 0 = Justdata zelf
        raise ApiFout(f"{naam} is in Autotask nog geen klant ({soort_}), en dan kan er geen contract komen. "
                      + ('Maak de prospect eerst klant (Sales, bij de kans).' if re.search(r'prospect|lead', soort_, re.I) else 'Zet het bedrijfstype eerst op Customer.')
                      + ' Er is nog niets aangemaakt.')


_LOS: dict = {}   # vaste prijs-contracten waarvan het ticket niet lukte: bij opnieuw proberen hergebruiken, nooit een tweede


def vast_contract(at, company: int, naam: str, bedrag: float, uren: float, start: datetime | None = None, maanden: int = 3,
                  omschrijving: str = '', kans: int | None = None, drager: tuple | None = None) -> dict:
    """Fixed Price-contract met één mijlpaal (de vaste prijs). Nooit het standaardcontract.
    drager = ('ticket'|'project', id, nummer of naam): waar het werk loopt. Dat komt in de omschrijving van de mijlpaal, zodat
    Facturatie de vaste prijs pas na afronden toont, ook als dat ticket of project zelf op Time & Materials staat (audit C1)."""
    if bedrag <= 0:
        raise ApiFout('Vul de vaste prijs in.')
    eis_klant(at, company)
    start = start or datetime.now(timezone.utc)
    body = {'companyID': int(company), 'contractName': naam[:100], 'contractType': soort(at, 'fixed'), 'status': _actief(at),
            'startDate': _iso(start), 'endDate': _iso(start + timedelta(days=31 * max(1, maanden))), 'isDefaultContract': False,
            'timeReportingRequiresStartAndStopTimes': 0, 'estimatedHours': round(float(uren or 0), 2), 'estimatedRevenue': round(float(bedrag), 2),
            'estimatedCost': 0, 'description': omschrijving[:2000] or None}
    body = {k: v for k, v in body.items() if v is not None}
    try:
        r = at.req('POST', 'Contracts', {**body, **({'opportunityID': int(kans)} if kans else {})})
    except ApiFout as e:
        if not kans or 'opportunity' not in str(e).lower():
            raise
        r = at.req('POST', 'Contracts', body)
    cid = (r or {}).get('itemId')
    if not cid:
        raise ApiFout('Autotask gaf geen contractnummer terug.')
    if kans:
        from .h_afwijkingen import muteer
        try:
            muteer('sales-contracten', lambda k: k.update({str(int(kans)): {'contractId': cid, 'at': datetime.now().isoformat(timespec='minutes')}}))
        except ApiFout as e:   # het contract is er al: de app vindt het ook terug via de kans of de titel (vast_van_kans)
            log.info('Vaste prijs-contract %s bij kans %s niet onthouden: %s', cid, kans, e)
    from .h_prijzen import tarieven_op_contract
    tarieven_op_contract(at, int(cid))   # tarief per rol (L2 127,50, overige 75), zoals op elk contract waar Autotask dat toestaat
    mijl = {'contractID': cid, 'title': naam[:100], 'amount': round(float(bedrag), 2), 'dateDue': _iso(start), 'isInitialPayment': True,
            # 'Ready to Bill' (niet 'Not Ready to Bill' en zeker niet 'Billed': dan zou Facturatie hem nooit tonen)
            'status': _label(at, 'ContractMilestones', 'status', r'^(?!.*(not|niet|billed\b|gefactureerd)).*(ready|klaar)', None)}
    if drager:
        mijl['description'] = drager_tekst(*drager)
    code = _code(at, r'milestone|mijlpaal')
    if code:
        mijl['billingCodeID'] = code
    if mijl['status'] is None:
        lijst = [x for x in _pl(at, 'ContractMilestones', 'status') if not re.search(r'^billed|gefactureerd|invoiced', str(x.get('label') or ''), re.I)]
        mijl['status'] = lijst[0]['value'] if lijst else 1
    fout = None
    try:
        _post_kind(at, 'Contracts', cid, 'Milestones', 'ContractMilestones', mijl)
    except ApiFout as e:
        fout = str(e)[:200]
        log.info('Mijlpaal bij vaste prijs-contract: %s', e)
    return {'id': cid, 'name': naam, 'milestoneError': fout}


DRAGER = re.compile(r'\[(ticket|project):(\d+)\]')


def drager_tekst(soort: str, did, ref: str = '') -> str:
    """Omschrijving van een vaste prijs-mijlpaal met het ticket/project waar het werk loopt (audit C1): leesbaar in Autotask en
    met een vaste markering [ticket:id] / [project:id] voor Facturatie."""
    wat = 'het ticket' if soort == 'ticket' else 'het project'
    return f"Vaste prijs: te factureren als {wat}{f' {ref}' if ref else ''} is afgerond. [{soort}:{int(did)}]"[:500]


def drager_uit(tekst) -> tuple[str, int] | None:
    m = DRAGER.search(str(tekst or ''))
    return (m.group(1), int(m.group(2))) if m else None


def _code(at, patroon: str) -> int | None:
    """Eerste actieve BillingCode van een soort (useType-label), bijv. Milestone."""
    st = next((p['value'] for p in at.picklists('BillingCodes').get('useType', []) if re.search(patroon, str(p.get('label') or ''), re.I)), None)
    if st is None:
        return None
    try:
        r = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': st}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id'], 1)
    except ApiFout:
        return None
    return r[0]['id'] if r else None


def buiten_uren_codes(at) -> list[dict]:
    """Werktype-codes (BillingCodes) voor after hours / emergency: vallen buiten het Full Service-contract."""
    wt = next((p['value'] for p in at.picklists('BillingCodes').get('useType', []) if re.search(r'work\s*type|werksoort|werktype', str(p.get('label') or ''), re.I)), 1)
    r = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': wt}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name'], 500)
    return [{'id': x['id'], 'name': x.get('name') or ''} for x in r if BUITEN_UREN.search(str(x.get('name') or ''))]


def _koppelingen(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('sales-contracten', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def contract_van_kans(kid: int) -> int | None:
    return (_koppelingen().get(str(kid)) or {}).get('contractId')


def enig_standaard(at, company: int, cid: int, fouten: list | None = None) -> list[str]:
    """Dit contract is het enige standaardcontract van de klant: bij andere actieve contracten gaat het vinkje eraf. Geeft hun namen terug."""
    from . import h_tarieven
    h_tarieven._SC.clear()
    af = []
    try:
        for x in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company)}, {'op': 'eq', 'field': 'isDefaultContract', 'value': True}],
                          ['id', 'contractName', 'isDefaultContract'], 50):
            if x['id'] != cid:
                at.req('PATCH', 'Contracts', {'id': x['id'], 'isDefaultContract': False})
                af.append(x.get('contractName') or str(x['id']))
        k = (at.req('GET', f'Contracts/{int(cid)}') or {}).get('item') or {}
        if not k.get('isDefaultContract'):
            at.req('PATCH', 'Contracts', {'id': cid, 'isDefaultContract': True})
    except ApiFout as e:
        log.info('Standaardcontract: %s', e)
        if fouten is not None:
            fouten.append(f'standaardcontract: {str(e)[:140]}')
    return af


def vast_van_kans(at, kid: int) -> dict:
    """Vaste prijs-contract dat al bij deze saleskans hoort (linked), ook als het ergens anders in de app of in Autotask is gemaakt:
    via de koppeling van de app, de kans op het contract, of dezelfde titel. others = overige actieve vaste prijs-contracten van de klant."""
    kans = (at.req('GET', f'Opportunities/{int(kid)}') or {}).get('item') or {}
    vast = contract_van_kans(int(kid))
    if kans.get('companyID') is None:
        return {'linked': {'id': vast, 'name': 'Vaste prijs', 'amount': 0, 'start': ''} if vast else None, 'others': []}
    r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': kans['companyID']}, {'op': 'eq', 'field': 'status', 'value': _actief(at)},
                               {'op': 'eq', 'field': 'contractType', 'value': soort(at, 'fixed')}],
                 ['id', 'contractName', 'estimatedRevenue', 'opportunityID', 'startDate'], 200)
    vorm = lambda x: {'id': x['id'], 'name': x.get('contractName') or '', 'amount': float(x.get('estimatedRevenue') or 0), 'start': str(x.get('startDate') or '')[:10]}  # noqa: E731
    titel = str(kans.get('title') or '').strip().lower()
    hit = next((x for x in r if x['id'] == vast), None) or next((x for x in r if x.get('opportunityID') == int(kid)), None) \
        or next((x for x in r if len(titel) >= 4 and str(x.get('contractName') or '').strip().lower() in (titel, f'vaste prijs - {titel}')), None)
    return {'linked': vorm(hit) if hit else ({'id': vast, 'name': 'Vaste prijs', 'amount': 0, 'start': ''} if vast else None),
            'others': [vorm(x) for x in r if x is not hit]}


@api('sa.contract.opties')
def sa_contract_opties(c: Ctx, b: dict) -> dict:
    """Keuzes voor de snelle invoer: diensten (voor Full Service), after hours-codes, en de contracten van de klant."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    uit: dict = {'services': [], 'excluded': [], 'contracts': []}
    try:
        uit['services'] = [{'id': s['id'], 'name': s.get('name') or '', 'price': float(s.get('unitPrice') or 0)}
                           for s in at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice'], 500)]
        uit['services'].sort(key=lambda s: (0 if re.search(r'full|beheer|managed', s['name'], re.I) else 1, s['name'].lower()))
    except ApiFout as e:
        log.info('Services ophalen: %s', e)
    try:
        uit['excluded'] = buiten_uren_codes(at)
    except ApiFout as e:
        log.info('After hours-codes ophalen: %s', e)
    if b.get('companyId'):
        types = {str(p['value']): p['label'] for p in _pl(at, 'Contracts', 'contractType')}
        r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(b['companyId'])}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                     ['id', 'contractName', 'contractType', 'startDate', 'endDate', 'isDefaultContract', 'estimatedRevenue'], 100)
        uit['contracts'] = [{'id': x['id'], 'name': x.get('contractName') or '', 'type': types.get(str(x.get('contractType')), ''),
                             'start': str(x.get('startDate') or '')[:10], 'end': str(x.get('endDate') or '')[:10], 'default': bool(x.get('isDefaultContract')),
                             'amount': float(x.get('estimatedRevenue') or 0)} for x in r]
        uit['defaultContract'] = next((x['name'] for x in uit['contracts'] if x['default']), '')
        uit['fullService'] = any(re.search(r'recurring', x['type'], re.I) and x['default'] for x in uit['contracts'])
    if b.get('opportunityId'):
        uit['projectContract'] = (vast_van_kans(at, int(b['opportunityId']))['linked'] or {}).get('id')
    from .h_sdniveau import inrichting
    inr = inrichting()
    uit['rate'] = inr.get('tariefL2') or inr.get('tariefL1')
    # v2.124.4: installatie tegen het Level 1- of Level 2-tarief (inrichting, anders het uurtarief van de rol in Autotask)
    uit['rateL1'], uit['rateL2'] = inr.get('tariefL1'), inr.get('tariefL2')
    if not uit['rateL1'] or not uit['rateL2']:
        try:
            from .h_prijzen import _rollen_l1_l2
            from . import h_autotask as _A
            rollen = _rollen_l1_l2(_A._at())
            uit['rateL1'] = uit['rateL1'] or (rollen.get('l1') or {}).get('hourlyRate')
            uit['rateL2'] = uit['rateL2'] or (rollen.get('l2') or {}).get('hourlyRate')
        except Exception as e:  # noqa: BLE001
            log.info('Tarieven L1/L2: %s', str(e)[:120])
    return uit


@api('sa.contract.vast')
def sa_contract_vast(c: Ctx, b: dict) -> dict:
    """Vaste prijs-contract voor een klant, optioneel gekoppeld aan (het project van) een saleskans."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    company = int(b.get('companyId') or 0)
    if not company:
        raise ApiFout('Kies de klant.')
    naam = str(b.get('name') or 'Vaste prijs').strip()
    from .h_bedrijf import _bedrag
    b.update(amount=_bedrag(b.get('amount'), 'Vaste prijs'), hours=_bedrag(b.get('hours'), 'Geschatte uren'))
    if b.get('opportunityId'):
        al = vast_van_kans(at, int(b['opportunityId']))['linked']
        if al:
            raise ApiFout(f"Bij deze kans is al een vaste prijs vastgelegd ({al['name']}).")
    con = vast_contract(at, company, naam, float(b.get('amount') or 0), float(b.get('hours') or 0),
                        datetime.fromisoformat(str(b['start'])[:10]).replace(tzinfo=timezone.utc) if b.get('start') else None,
                        int(b.get('months') or 3), str(b.get('description') or ''), kans=int(b['opportunityId']) if b.get('opportunityId') else None)
    project, fouten = None, []
    if con.get('milestoneError'):   # zonder mijlpaal komt de vaste prijs nooit in Facturatie
        fouten.append(f"de mijlpaal met de vaste prijs staat er nog niet op (voeg die toe in Autotask): {con['milestoneError']}")
    if b.get('opportunityId'):
        kid = int(b['opportunityId'])
        try:
            p = at.query('Projects', [{'op': 'eq', 'field': 'opportunityID', 'value': kid}], ['id', 'projectName'], 1)
            if p:
                at.req('PATCH', 'Projects', {'id': p[0]['id'], 'contractID': con['id']})
                project = p[0].get('projectName')
        except ApiFout as e:   # het contract is er al: geen fout die tot een tweede contract leidt
            fouten.append(f'het project is nog niet aan dit contract gekoppeld: {str(e)[:160]}')
    c.L(f"Vaste prijs-contract '{naam}' aangemaakt (€ {float(b.get('amount') or 0):.2f})" + (f", gekoppeld aan project {project}" if project else
                                                                                                ', wordt gekoppeld aan het project van de kans' if b.get('opportunityId') else '') + '.')
    return {'contract': con, 'project': project, 'errors': fouten}


@api('sa.vasteprijs')
def sa_vasteprijs(c: Ctx, b: dict) -> dict:
    """Vaste prijs-ticket: {companyId, contactId?, title, description?, hours, amount, assign: 'queue'|'me',
    products: [{productId? | new: {brand, name, model, sku, cost, price}, qty, status: 'voorraad'|'bestellen'|'besteld', orderId?, supplier?}]}.
    - new: product bestaat nog niet (sales schiet het vaak als eerste in): eerst aanmaken in Autotask.
    - status: 'voorraad' = uit de voorraad (te weinig = rest op de bestellijst); 'bestellen' = op de bestellijst; 'besteld' = al besteld (onderweg).
    - orderId: een bestaande bestelling (open of onderweg) wordt aan dit ticket gekoppeld (niet nog eens besteld).
    Het product komt altijd op het ticket (charge). Is er iets te bestellen of onderweg, dan wacht het ticket op de leverancier."""
    from . import h_autotask as A
    from . import h_voorraad as V
    _zet_auth(c)   # v2.124.5: iedere medewerker (geen _eis): geen onnodig werk naar de directie
    at = A._at()
    company = int(b.get('companyId') or 0)
    titel = str(b.get('title') or '').strip()
    if not company or not titel:
        raise ApiFout('Kies de klant en vul het onderwerp in (bijv. Nieuwe computer).')
    bedrag = float(b.get('amount') or 0)
    if bedrag > 0:
        eis_klant(at, company)   # vóór het aanmaken van producten
    regels = [x for x in (b.get('products') or []) if x.get('productId') or x.get('new') or x.get('orderId')]
    for x in regels:   # nieuwe producten eerst aanmaken
        if x.get('new') and not x.get('productId'):
            if not str((x['new'] or {}).get('name') or '').strip():
                raise ApiFout('Vul de naam van het nieuwe product in.')
            x['productId'] = V.nieuw_product(at, x['new'])
            V._CACHE.pop('prod', None)
            c.L(f"Nieuw product aangemaakt: {(str(x['new'].get('brand') or '') + ' ' + str(x['new'].get('name') or '')).strip()}.")
    prods = {p['id']: p for p in V.producten(at, any(x.get('new') for x in regels))}
    st0 = V._stand(True)
    from . import h_inventaris as INV
    voorraad, orders = INV.stand(at, True), {o['id']: o for o in st0['orders']}
    for x in regels:
        if x.get('orderId') and x['orderId'] not in orders:
            raise ApiFout('Een gekozen bestelling staat niet meer op de lijst (ververs).')
        if x.get('productId') and int(x['productId']) not in prods:
            raise ApiFout('Een gekozen product bestaat niet meer (ververs de lijst).')
    bestaand = None
    if b.get('ticketId'):   # v2.126.9: een binnengekomen ticket (verzoek) wordt alsnog een vaste prijs-ticket
        bestaand = (at.req('GET', f"Tickets/{int(b['ticketId'])}").get('item') or {})
        if not bestaand:
            raise ApiFout('Ticket niet gevonden in Autotask.')
        if int(bestaand.get('companyID') or 0) != company:
            raise ApiFout('Het ticket hoort bij een andere klant.')
        if bedrag <= 0:
            raise ApiFout('Vul de vaste prijs in.')
        oud_con = bestaand.get('contractID')
        if oud_con:
            try:
                oc = at.req('GET', f'Contracts/{int(oud_con)}').get('item') or {}
                if int(oc.get('contractType') or 0) == 3:   # 3 = Fixed Price
                    raise ApiFout(f"Dit ticket staat al op een vaste prijs-contract ({oc.get('contractName') or oud_con}). Pas daar het bedrag aan.")
            except ApiFout as e:
                if 'vaste prijs-contract' in str(e):
                    raise
    ik, inst = A._ik(at), A._instellingen()
    sleutel = (company, titel, bedrag, float(b.get('hours') or 0), str(b.get('ticketId') or ''))
    con = _LOS.get(sleutel) or (vast_contract(at, company, f'Vaste prijs - {titel}'[:100], bedrag, float(b.get('hours') or 0), omschrijving=str(b.get('description') or ''))
                                if bedrag > 0 else None)
    if con:
        _LOS[sleutel] = con   # tot het ticket er is
    niv = {'l1': ', Level 1-tarief', 'l2': ', Level 2-tarief'}.get(str(b.get('level') or ''), '')
    oms = (str(b.get('description') or '').strip() or titel) + (f"\n\nVaste prijs: € {bedrag:.2f} ({float(b.get('hours') or 0):g} uur{niv})" if con else '')
    if bestaand:
        t = {'id': int(bestaand['id']), 'number': bestaand.get('ticketNumber') or ''}
        try:
            at.req('PATCH', 'Tickets', {'id': t['id'], 'contractID': int(con['id'])})
        except ApiFout as e:
            raise ApiFout(f"Het vaste prijs-contract is gemaakt ({con.get('name') or con['id']}), maar kon niet aan het ticket worden gekoppeld: {str(e)[:200]}") from e
        try:
            A._notitie(at, t['id'], 'Vaste prijs afgesproken', oms + ('\n\nEerder geboekte tijd blijft op het vorige contract staan.' if bestaand.get('contractID') else ''), inst)
        except ApiFout as e:
            log.info('Notitie vaste prijs: %s', e)
    else:
        t = A._nieuw_ticket(at, company, titel[:250], oms, ik, inst, int(b['contactId']) if b.get('contactId') else None,
                            contract=con['id'] if con else None, zelf=b.get('assign') == 'me')
    _LOS.pop(sleutel, None)
    besteld, onderweg, gekoppeld, fouten = [], [], [], []
    wachten = False
    for x in regels:
        n = max(1, int(x.get('qty') or 1))
        o = orders.get(x.get('orderId')) if x.get('orderId') else None
        pid = int(x['productId']) if x.get('productId') else (o or {}).get('productId')
        p = prods.get(int(pid)) if pid else None
        regel_id = None
        if p:
            try:
                regel_id = V.ticket_product(at, t['id'], p, n, voorraad=(x.get('status') or 'voorraad') == 'voorraad' and not o).get('id')
            except ApiFout as e:
                fouten.append(f"{p['name']}: {str(e)[:120]}")
                continue
        if o:   # bestaande bestelling (open of onderweg) voor dit ticket
            with V._lock:
                st = V._stand(True)
                oo = next((y for y in st['orders'] if y['id'] == o['id']), None)
                if oo:
                    oo.update(ticketId=t['id'], ticketNumber=t['number'], ticketTitle=titel, charged=bool(p) or oo.get('charged'), **({'chargeId': regel_id} if regel_id else {}))
                    if x.get('contactId'):
                        oo['contactId'] = int(x['contactId'])
                    V._bewaar(st)
            gekoppeld.append(f"{(o.get('brand', '') + ' ' + o.get('name', '')).strip()} ({'onderweg' if o.get('status') == 'besteld' else 'te bestellen'})")
            wachten = wachten or o.get('status') in ('open', 'besteld')
            continue
        status = x.get('status') or 'voorraad'
        tekort = n if status in ('bestellen', 'besteld') else max(0, n - max(0, voorraad.get(str(p['id']), 0)))
        if x.get('contactId') and n - tekort > 0:   # wat uit de voorraad komt: meteen aan de gebruiker toewijzen
            try:
                V.toewijzen(at, t['id'], p, int(x['contactId']), n - tekort, company)
            except ApiFout as e:
                fouten.append(str(e)[:160])
        if not tekort:
            continue
        V.vr_bestellen(c, {'productId': p['id'], 'qty': tekort, 'ticketId': t['id'], 'ticketNumber': t['number'], 'contactId': x.get('contactId'),
                           'note': 'Voor vaste prijs-ticket (product staat al op het ticket)', 'charged': True, 'chargeId': regel_id,
                           'status': 'besteld' if status == 'besteld' else None, 'supplier': x.get('supplier')})
        wachten = True
        if status == 'besteld':   # sales heeft het al besteld: meteen 'onderweg' (zonder bestelaanvraag)
            onderweg.append(p['name'])
        else:
            besteld.append(p['name'])
    if wachten:
        try:
            from .h_wachten import wacht as _wacht
            _wacht(at, t['id'], 'leverancier', 'Wacht op producten: ' + ', '.join(besteld + onderweg + gekoppeld), ik, inst)
        except ApiFout as e:
            fouten.append(f'ticket op wachten: {str(e)[:120]}')
    diensten = _vp_diensten(c, at, company, b, t, fouten)
    A.lijst_wissen(company)
    c.L(f"Vaste prijs-ticket {t['number']} {'omgezet naar vaste prijs' if bestaand else 'aangemaakt'}: {titel}" + (f" (€ {bedrag:.2f} vast)" if con else '') + (f", {len(regels)} product(en)" if regels else '')
        + (f", op het contract: {'; '.join(diensten)}" if diensten else '') + '.')
    from .h_servicedesk import _link
    return {'ticket': {**t, 'url': _link(at, t['id'])}, 'contract': con, 'ordered': besteld, 'onTheWay': onderweg, 'linked': gekoppeld, 'services': diensten,
            'errors': fouten}


@api('sa.vp.opties')
def sa_vp_opties(c: Ctx, b: dict) -> dict:
    """Contracten, diensten en pakketten van de klant voor het vaste prijs-ticket (iedere medewerker; alleen lezen)."""
    from .h_licenties import opties
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    return opties(c, {'companyId': b['companyId']})


def _vp_diensten(c: Ctx, at, company: int, b: dict, t: dict, fouten: list) -> list[str]:
    """Licenties/diensten (bijv. 2x tabletbeheer) en pakketten maandelijks op het contract van de klant (nooit op de vaste prijs).
    contractId: gekozen contract, 'nieuw-tm' (klant heeft er geen) of leeg = het standaardcontract. Weigert een Time & Materials-contract
    een dienst, dan op 'Diensten - klant' (zoals bij licenties en Kaseya). Notitie op het ticket met wat er is bijgekomen."""
    from .h_autotask import MogelijkVerwerkt
    from .h_licenties import contract_aanpassen
    from .h_prijzen import diensten_contract, tm_contract
    items = [x for x in (b.get('services') or []) if x.get('id') and int(x.get('qty') or 0)]
    if not items:
        return []
    klant = ''
    try:
        klant = (at.req('GET', f'Companies/{company}').get('item') or {}).get('companyName') or ''
    except ApiFout:
        pass
    keuze = b.get('serviceContractId')
    try:
        if str(keuze) == 'nieuw-tm':
            cid = tm_contract(at, company, klant)
        elif keuze:
            cid = int(keuze)
        else:
            r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'isDefaultContract', 'value': True},
                                       {'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 1)
            cid = r[0]['id'] if r else tm_contract(at, company, klant)
    except ApiFout as e:
        fouten.append(f'contract voor de licenties: {str(e)[:140]}')
        return []
    uit, dc = [], None
    from . import h_autotask as A
    from .h_wijzigingen import ticket_context
    try:
        wie = A._ik(at).get('name') or ''
    except Exception:  # noqa: BLE001
        wie = ''
    for x in items:
        soort = 'bundle' if x.get('kind') == 'bundle' else 'service'
        n = int(x['qty'])
        naam = str(x.get('name') or x['id'])
        # maandwijziging bij DIT ticket (Facturatie > Maandwijzigingen en de samenvatting in het ticket), niet op een los Ready to Invoice-ticket
        with ticket_context(ticketId=t['id'], ticketNumber=t.get('number') or '', by=wie, source='vaste prijs-ticket',
                            kind='pakket' if soort == 'bundle' else None):
            try:
                try:
                    wat = contract_aanpassen(at, cid if dc is None else dc, soort, int(x['id']), n)
                except ApiFout as e:
                    if dc is not None or soort == 'bundle' or isinstance(e, MogelijkVerwerkt):   # geen antwoord: kan al gelukt zijn
                        raise
                    con = at.req('GET', f'Contracts/{cid}').get('item') or {}
                    typ = next((str(q.get('label') or '') for q in at.picklists('Contracts').get('contractType', []) if str(q['value']) == str(con.get('contractType'))), '')
                    if not re.search(r'time|material|t\s*&\s*m', typ, re.I):
                        raise
                    dc = diensten_contract(at, company, klant)
                    log.info('Vaste prijs %s: T&M weigerde de dienst (%s), op het dienstencontract', naam, str(e)[:80])
                    wat = contract_aanpassen(at, dc, soort, int(x['id']), n) + f" op 'Diensten - {klant}'"
                uit.append(f"{n}x {naam} ({wat})")
            except ApiFout as e:
                fouten.append(f'{naam}: {str(e)[:140]}')
    if uit:
        try:
            A._notitie(at, t['id'], 'Licenties/diensten op het contract', 'Maandelijks op het contract van de klant gezet:\n' + '\n'.join(uit), A._instellingen())
        except Exception as e:  # noqa: BLE001
            log.info('Notitie licenties vaste prijs: %s', str(e)[:120])
    return uit


# ---------------------------------------------------------------- nieuw Full Service-contract voor alle Recurring Service-klanten
# Keuze Justdata (02-12-2026): bestaande contracten blijven zoals ze zijn. Elke klant waarvan het huidige standaard-servicedeskcontract
# een lopend Recurring Service-contract is, krijgt
# een nieuw, leeg Full Service-contract (geen pakket, licenties of losse diensten: die zet de directie er zelf op via de app). Het
# nieuwe contract wordt het standaardcontract, zodat nieuwe tickets en tijd daarop komen (Autotask haalt het standaard-vinkje dan zelf
# van het oude contract; verder blijft het oude contract ongewijzigd). After hours/emergency staan buiten het contract.
_FS_MARK = 'Full Service (Justdata beheer, vanaf'


def _recurring_klanten(at) -> dict:
    from .h_management import _in
    typ = soort(at, 'full')
    r = at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}, {'op': 'eq', 'field': 'contractType', 'value': typ}],
                 ['id', 'companyID', 'contractName', 'isDefaultContract', 'startDate', 'endDate', 'description'], 2000, 2000)
    per: dict = {}
    for x in r:
        if x.get('companyID') in (None, 0):   # intern bedrijf (Justdata) telt niet
            continue
        per.setdefault(x['companyID'], []).append(x)
    # alleen klanten waarvan het HUIDIGE standaard-servicedeskcontract (isDefaultContract) een Recurring Service-contract is;
    # een klant die al een nieuw contract van de app heeft, blijft zichtbaar (als 'al gedaan')
    per = {k: v for k, v in per.items() if any(x.get('isDefaultContract') or _FS_MARK in str(x.get('description') or '') for x in v)}
    namen = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', set(per), ['id', 'companyName', 'isActive'])}
    return {k: {'id': k, 'name': namen.get(k, str(k)), 'contracts': v} for k, v in per.items()}


@api('bd.fullservice.nieuw')
def bd_fullservice_nieuw(c: Ctx, b: dict) -> dict:
    """{apply?: bool, companyIds?: [..]} (directie). Zonder apply: lijst van klanten met een lopend Recurring Service-contract en of ze al een
    nieuw Full Service-contract van de app hebben. Met apply: per gekozen klant een nieuw, leeg Full Service-contract als standaardcontract."""
    from . import h_autotask as A
    from .h_prijzen import _contract
    from .rechten import is_directie
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie maakt contracten aan.')
    at = A._at()
    klanten = _recurring_klanten(at)
    rijen = []
    for k in sorted(klanten.values(), key=lambda k: k['name'].lower()):
        al = next((x for x in k['contracts'] if _FS_MARK in str(x.get('description') or '')), None)
        rijen.append({'id': k['id'], 'name': k['name'], 'done': bool(al), 'newContract': (al or {}).get('contractName') or '',
                      'contracts': [{'id': x['id'], 'name': x.get('contractName') or '', 'default': bool(x.get('isDefaultContract'))} for x in k['contracts'] if x is not al]})
    if not b.get('apply'):
        return {'customers': rijen}
    kies = {int(i) for i in b.get('companyIds') or [] if str(i).isdigit()}
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    vandaag = datetime.now().strftime('%d-%m-%Y')
    codes = buiten_uren_codes(at)
    klaar, fouten = [], []
    for r in rijen:
        if r['id'] not in kies or r['done']:
            continue
        naam = f"Full Service - {r['name']}".strip(' -')
        if any(x['name'] == naam for x in r['contracts']):
            naam = f"{naam} (vanaf {vandaag})"
        try:
            cid = _contract(at, r['id'], naam, 'full', start, 12, True, 0, f"{_FS_MARK} {vandaag}). Pakket, licenties en diensten worden via de app toegevoegd.")
        except ApiFout as e:
            fouten.append(f"{r['name']}: {str(e)[:160]}")
            continue
        for code in codes:
            try:
                _post_kind(at, 'Contracts', cid, 'ExclusionBillingCodes', 'ContractExclusionBillingCodes', {'contractID': cid, 'billingCodeID': code['id']})
            except ApiFout as e:
                log.info('Uitsluiting %s op contract %s: %s', code['name'], cid, e)
        let_op: list = []
        enig_standaard(at, r['id'], cid, let_op)   # Autotask zet het vinkje meestal zelf om; zo niet, dan alleen dat vinkje van de oude contracten (verder niets)
        fouten += [f"{r['name']}: {x}" for x in let_op]
        klaar.append({'id': r['id'], 'name': r['name'], 'contractId': cid, 'contract': naam})
    from . import h_tarieven
    h_tarieven._SC.clear()
    c.L(f"Nieuw Full Service-contract aangemaakt voor {len(klaar)} klant(en)" + (f"; {len(fouten)} niet gelukt" if fouten else '') + '.')
    return {'created': klaar, 'errors': fouten}


@api('sa.vp.dienst')
def sa_vp_dienst(c: Ctx, b: dict) -> dict:
    """v2.126: licenties/diensten van een (vaste prijs-)ticket achteraf corrigeren: {ticketId, services: [{id, kind, qty (+/-), name}],
    serviceContractId?}. Zelfde werkwijze als bij het aanmaken (contract van de klant, maandwijziging bij dit ticket, notitie)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    t = at.req('GET', f"Tickets/{int(b['ticketId'])}").get('item') or {}
    if not t or t.get('companyID') is None:
        raise ApiFout('Ticket niet gevonden.')
    fouten: list = []
    uit = _vp_diensten(c, at, int(t['companyID']), b, {'id': t['id'], 'number': t.get('ticketNumber') or ''}, fouten)
    if not uit and fouten:
        raise ApiFout('; '.join(fouten))
    c.L(f"Licenties/diensten bij ticket {t.get('ticketNumber') or t['id']} gecorrigeerd: {'; '.join(uit)}" + (f" (niet gelukt: {'; '.join(fouten)})" if fouten else '') + '.')
    return {'services': uit, 'errors': fouten}
