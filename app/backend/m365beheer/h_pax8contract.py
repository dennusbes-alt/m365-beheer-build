"""v2.122.5: Pax8-licenties altijd op het juiste Autotask-contract.

Na elke bestelling, aantalwijziging, opzegging en uitgevoerde geplande verlaging in Pax8 (Pax8-inkoop, opzegwizard, Sales vanuit een
goedgekeurde offerte) past de app het contract van de klant in Autotask aan, net als bij het afronden van een licentieaanvraag:
- de Autotask-dienst = de aan het Pax8-product + termijn gekoppelde dienst ('<product> (maand-maand|maand-jaar|jaar-jaar)'), en
  bestaat die nog niet, dan wordt hij aangemaakt en gekoppeld (h_pax8.dienst_aanmaken);
- het contract = het standaard-servicedeskcontract van de klant (Recurring Service of Time & Materials, nooit vaste prijs of blokuren),
  anders een Recurring Service-contract, anders Time & Materials; zonder contract een nieuw Time & Materials-contract. Weigert Autotask
  de dienst op Time & Materials, dan op 'Diensten - klant' (h_prijzen.diensten_contract);
- opzeggen/minderen = eenheden eraf op het contract waar de dienst echt op staat; blijft er 0 over, dan gaat de regel van het contract
  (DELETE ContractServices) en lukt dat niet, dan blijft hij op 0 staan. Een 'Diensten - klant'-contract zonder diensten gaat op inactief.
- opzeggen per einde termijn = de contractwijziging wordt bewaard (GEDEELD 'pax8-contract-gepland') en op de opzegdatum uitgevoerd
  (`gepland_uitvoeren`, vanuit de geplande Pax8-taken en het dagelijkse bijwerken), zodat de klant tot die datum betaalt.
Een fout hier maakt de Pax8-actie nooit ongedaan: de uitkomst komt als tekst terug (notitie, melding, logboek).
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import date, datetime

from . import h_pax8 as P
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD

log = logging.getLogger('m365beheer')
GEPLAND = 'pax8-contract-gepland'
NIET_OP = re.compile(r'fixed|vaste\s*prijs|block|blok|retainer|per\s*ticket', re.I)
TM = re.compile(r'time|material|t\s*&\s*m', re.I)


def term_van_regel(x: dict) -> str:
    """Termijn van een bestelregel: 'month', 'year' of 'yearUpfront'. Proef, eenmalig, activatie en 2-/3-jarig houden hun eigen termijn
    ('trial:', 'one-time:', 'monthly:3-year'): die komen nooit als betaalde maandlicentie op het contract."""
    if x.get('term'):
        return str(x['term'])
    bt = str(x.get('billingTerm') or '').strip().lower()
    lab = str(x.get('termLabel') or '').strip().lower()
    jaren = P._jaren(bt) or P._jaren(lab)   # noqa: SLF001
    if jaren:
        return f'{bt}:{jaren}-year'
    if bt in ('annual', 'yearly'):
        return 'yearUpfront'
    if bt in ('monthly', 'month') or (not bt and lab):
        return 'year' if re.match(r'(1\s*)?jaar', lab) or 'maand-jaar' in lab else 'month'
    return f'{bt}:'


def _buiten_contract(company, klant: str, regels: list[dict], ticket, door: str, bron: str, datum: str | None) -> tuple[list[dict], list[str]]:
    """(gewone regels, zinnen over de rest). Een proef hoort nergens op; eenmalige kosten en meerjarige contracten doet een mens zelf
    (die komen wel bij de maandwijzigingen, zodat de facturatie ze niet mist)."""
    gewoon, uit = [], []
    for r in regels:
        term, n = term_van_regel(r), int(r['delta'])
        soort, naam = P.termijn_soort(term), str(r.get('productName') or r.get('productId'))
        if soort == 'gewoon':
            gewoon.append(r)
        elif soort == 'proef':
            uit.append(f'{n:+d} {naam} is een proef en hoort niet op het contract')
        elif soort == 'eenmalig':
            uit.append(f'{n:+d} {naam} is eenmalig en hoort niet op het contract' + ('; factureer het zelf' if n > 0 else ''))
            if n > 0:
                _toch_melden(company, klant, [r], ticket, door, bron, 'eenmalige kosten, niet op het contract')
        else:
            op = f" per {'-'.join(reversed(datum[:10].split('-')))}" if datum else ''
            uit.append(f'{n:+d} {naam} ({P.termijn_naam(term)}): niet aangepast op het contract, doe dit zelf{op}')
            _toch_melden(company, klant, [r], ticket, door, bron, f'{P.termijn_naam(term)}, niet op het contract gezet{op}')
    return gewoon, uit


def autotask_bedrijf(pax8_id: str) -> tuple[int | None, str]:
    """Autotask-bedrijf bij een Pax8-bedrijf (koppeling, anders externalId) en de naam."""
    from .h_pax8inkoop import _bedrijven_alle
    k = P._koppeling()   # noqa: SLF001
    at_id = next((kk for kk, v in (k.get('companies') or {}).items() if v == pax8_id), None)
    bedr = next((x for x in _bedrijven_alle() if x['id'] == pax8_id), {}) or {}
    if at_id is None and str(bedr.get('externalId') or '').isdigit():
        at_id = bedr['externalId']
    return (int(at_id) if str(at_id).isdigit() else None), str(bedr.get('name') or '')


def dienst(at, product_id: str, product_naam: str, term: str) -> tuple[int, str]:
    """De Autotask-dienst voor dit Pax8-product + deze termijn (actief en gekoppeld), anders aanmaken en koppelen."""
    k = P._koppeling()   # noqa: SLF001
    kand = [int(s) for s, m in (k.get('services') or {}).items() if str(m.get('productId')) == str(product_id) and m.get('term') == term]
    if kand:
        actief = {x['id']: x for x in P._at_diensten(at)}   # noqa: SLF001
        for s in kand:
            if s in actief:
                return s, str(actief[s].get('name') or s)
    x = P.dienst_aanmaken(at, str(product_id), product_naam or str(product_id), term)
    return int(x['id']), x['name']


def _typen(at) -> dict:
    return {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}


def _contracten(at, company: int) -> list[dict]:
    from .h_contracten import _actief
    typ = _typen(at)
    lijst = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company)}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                     ['id', 'contractName', 'isDefaultContract', 'contractType'], 100)
    uit = []
    for x in lijst:
        lab = typ.get(str(x.get('contractType')), '')
        if NIET_OP.search(lab):
            continue
        uit.append({**x, 'tm': bool(TM.search(lab)), 'label': lab})
    return uit


def contract_voor(at, company: int, klant: str) -> tuple[int, bool, str, bool]:
    """(contractId, is Time & Materials, naam, nieuw aangemaakt): waar nieuwe licenties op horen."""
    lijst = _contracten(at, company)
    lijst.sort(key=lambda x: (not x.get('isDefaultContract'), x['tm'], str(x.get('contractName') or '').startswith('Diensten - '), str(x.get('contractName') or '')))
    if lijst:
        x = lijst[0]
        return int(x['id']), x['tm'], str(x.get('contractName') or x['id']), False
    from .h_prijzen import tm_contract
    cid = tm_contract(at, int(company), klant)
    return cid, True, f'Time & Materials - {klant}'.strip(' -'), True


def _waar_staat(at, company: int, sid: int) -> list[tuple[int, str, int]]:
    """Contracten (actief, licentiegeschikt) waar deze dienst nu met eenheden op staat: [(contractId, naam, eenheden)]."""
    from .h_bedrijf import _eenheden
    uit = []
    for x in _contracten(at, company):
        try:
            if not at.query('ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': x['id']}, {'op': 'eq', 'field': 'serviceID', 'value': sid}], ['id'], 1):
                continue
            n = int(_eenheden(at, x['id']).get(('s', sid)) or 0)
        except ApiFout:
            continue
        uit.append((int(x['id']), str(x.get('contractName') or x['id']), n))
    uit.sort(key=lambda t: -t[2])
    return uit


def _opruimen(at, cid: int, naam: str, sid: int) -> str:
    """Dienst staat op 0: regel van het contract halen (lukt dat niet, dan blijft hij op 0); leeg 'Diensten - klant'-contract inactief."""
    from .h_bedrijf import _eenheden
    tekst = ''
    try:
        r = at.query('ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': cid}, {'op': 'eq', 'field': 'serviceID', 'value': sid}], ['id'], 1)
    except ApiFout:
        r = []
    if r:
        fout = ''
        for pad in (f"Contracts/{cid}/Services/{r[0]['id']}", f"ContractServices/{r[0]['id']}"):
            try:
                at.req('DELETE', pad)
                tekst = 'regel van het contract gehaald'
                break
            except ApiFout as e:
                fout = str(e)[:120]
        if not tekst:
            log.info('Pax8-contract: dienst %s van contract %s halen lukt niet (%s); blijft op 0', sid, cid, fout)
            tekst = 'staat nu op 0 op het contract (Autotask laat de regel niet weghalen)'
    if naam.startswith('Diensten - '):
        try:
            over = {k: v for k, v in _eenheden(at, cid, True).items() if v}   # niet te lezen = niet op inactief zetten
            if not over:
                inactief = next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)
                at.req('PATCH', 'Contracts', {'id': cid, 'status': inactief, 'isDefaultContract': False})
                tekst += f"; contract '{naam}' heeft geen diensten meer en staat op inactief"
        except ApiFout as e:
            log.info('Pax8-contract: %s inactief zetten: %s', naam, e)
    return tekst


def aanpassen(at, company: int, klant: str, product_id: str, product_naam: str, term: str, delta: int) -> str:
    """+N/-N eenheden van de licentie op het juiste contract. Geeft een zin voor notitie en logboek; ApiFout als het niet lukt."""
    from .h_licenties import contract_aanpassen
    from .h_prijzen import diensten_contract
    sid, snaam = dienst(at, product_id, product_naam, term)
    if delta > 0:
        staat = _waar_staat(at, company, sid)
        if staat:   # staat hij al ergens op: daar bijtellen (zelfde regel, geen tweede)
            cid, cnaam, _ = staat[0]
            contract_aanpassen(at, cid, 'service', sid, delta)
            return f"+{delta} {snaam} op contract '{cnaam}'"
        cid, is_tm, cnaam, nieuw = contract_voor(at, company, klant)
        try:
            contract_aanpassen(at, cid, 'service', sid, delta)
            return f"+{delta} {snaam} op contract '{cnaam}'" + (' (nieuw Time & Materials-contract)' if nieuw else '')
        except ApiFout as e:
            from .h_autotask import MogelijkVerwerkt
            if not is_tm or isinstance(e, MogelijkVerwerkt):   # geen antwoord van Autotask: niet daarnaast op een tweede contract zetten
                raise
            dc = diensten_contract(at, int(company), klant)
            contract_aanpassen(at, dc, 'service', sid, delta)
            return f"+{delta} {snaam} op 'Diensten - {klant}' (naast Time & Materials)"
    staat = _waar_staat(at, company, sid)
    if not staat or not staat[0][2]:
        return f"{snaam} stond niet (meer) op een contract van {klant}: niets aangepast"
    rest, regels = -delta, []
    for cid, cnaam, n in staat:
        if rest <= 0 or n <= 0:
            continue
        af = min(n, rest)
        contract_aanpassen(at, cid, 'service', sid, -af)
        rest -= af
        regel = f"-{af} {snaam} op contract '{cnaam}'"
        if af == n:
            extra = _opruimen(at, cid, cnaam, sid)
            regel += f" ({extra})" if extra else ''
        regels.append(regel)
    if rest > 0:
        regels.append(f"{rest} stonden niet op het contract")
    return '; '.join(regels)


def verwerken(pax8_company: str, regels: list[dict], ticket: dict | None = None, datum: str | None = None, door: str = '', bron: str = 'pax8') -> str:
    """Contract in Autotask bijwerken na een Pax8-actie. regels: [{productId, productName, term|billingTerm+termLabel, delta}].
    datum (JJJJ-MM-DD) in de toekomst = bewaren en op die dag uitvoeren. Geeft de tekst ('Contract: ...'); faalt nooit."""
    from . import h_autotask as A
    from .h_wijzigingen import ticket_context
    regels = [r for r in regels or [] if int(r.get('delta') or 0)]
    if not regels:
        return ''
    try:
        company, klant = autotask_bedrijf(pax8_company)
        if company is None:
            tekst = 'Contract: niet aangepast, het Pax8-bedrijf is niet aan een Autotask-bedrijf gekoppeld (Pax8 > Klant kiezen > koppelen).'
            _toch_melden(None, klant, regels, ticket, door, bron, 'Pax8-bedrijf niet gekoppeld aan Autotask')
            return tekst
        regels, buiten = _buiten_contract(company, klant, regels, ticket, door, bron, datum)
        if not regels:
            return 'Contract: ' + '; '.join(buiten) + '.'
        if datum and datum[:10] > date.today().isoformat():
            from .h_afwijkingen import muteer

            def erbij(lijst: list) -> None:
                lijst.append({'key': uuid.uuid4().hex[:8], 'pax8': pax8_company, 'company': company, 'klant': klant, 'due': datum[:10], 'by': door,
                              'ticket': ticket or None, 'source': bron, 'lines': [{**{k: r.get(k) for k in ('productId', 'productName', 'delta')}, 'term': term_van_regel(r)} for r in regels],
                              'at': datetime.now().strftime('%Y-%m-%d %H:%M')})
                lijst[:] = [x for x in lijst if not x.get('done')] if len(lijst) > 400 else lijst
            muteer(GEPLAND, erbij, list)
            return (f"Contract: wordt op {'-'.join(reversed(datum[:10].split('-')))} aangepast in Autotask (de opzegdatum), tot die dag blijft de licentie op het contract."
                    + (f" {'; '.join(buiten)}." if buiten else ''))
        at = A._at()   # noqa: SLF001
        uit = list(buiten)
        t = ticket or {}
        with ticket_context(ticketId=t.get('ticketId'), ticketNumber=t.get('ticketNumber') or '', by=door, source=bron):
            for r in regels:
                try:
                    regel = aanpassen(at, company, klant, str(r.get('productId')), str(r.get('productName') or ''), term_van_regel(r), int(r['delta']))
                    uit.append(regel)
                    if 'niets aangepast' in regel:   # stond niet op een contract: toch melden, anders mist Exact het
                        _toch_melden(company, klant, [r], ticket, door, bron, 'stond niet op een contract in Autotask', at)
                except ApiFout as e:
                    uit.append(f"{r.get('productName') or r.get('productId')}: niet aangepast op het contract ({str(e)[:160]})")
                    _toch_melden(company, klant, [r], ticket, door, bron, f'niet op het contract gezet: {str(e)[:120]}', at)
        tekst = 'Contract: ' + '; '.join(uit) + '.'
        log.info('Pax8-contract %s: %s', klant, tekst)
        return tekst
    except Exception as e:  # noqa: BLE001 - de Pax8-actie zelf is gelukt
        log.info('Pax8-contract: %s', e)
        try:
            company, klant = autotask_bedrijf(pax8_company)
        except Exception:  # noqa: BLE001
            company, klant = None, ''
        _toch_melden(company, klant, regels, ticket, door, bron, f'contract niet aangepast: {str(e)[:120]}')
        return f'Contract: niet aangepast in Autotask ({str(e)[:160]}); pas het contract zelf aan. De wijziging staat wel bij de maandwijzigingen.'


def _toch_melden(company, klant: str, regels: list, ticket: dict | None, door: str, bron: str, reden: str, at=None) -> None:
    """Pax8-wijziging die NIET op het contract kwam toch in de maandwijzigingen (Exact) zetten, met de reden: de facturatie moet altijd
    kloppen. Met bedrijf: via h_wijzigingen.los (ticket of het Ready to Invoice-ticket van de maand). Faalt nooit."""
    from .h_wijzigingen import los, toevoegen
    t = ticket or {}
    for r in regels:
        try:
            n = int(r.get('delta') or 0)
            naam = str(r.get('productName') or r.get('productId') or 'Pax8-licentie')
            tekst = f"Pax8: {n:+d} {naam} ({P.termijn_naam(term_van_regel(r))}); LET OP {reden}: contract en Exact zelf controleren."
            if company is not None:
                if at is None:
                    from . import h_autotask as A
                    at = A._at()   # noqa: SLF001
                los(at, company, klant, 'licentie', tekst, n, t.get('ticketId'), t.get('ticketNumber') or '', '', bron, door)
            else:
                toevoegen({'companyId': None, 'company': klant or 'Pax8-klant (niet gekoppeld)', 'kind': 'licentie', 'item': tekst[:200], 'qty': n,
                           'contract': '', 'ticketId': t.get('ticketId'), 'ticketNumber': t.get('ticketNumber') or '', 'by': door, 'source': bron})
        except Exception as e:  # noqa: BLE001
            log.warning('Pax8-wijziging niet in de maandwijzigingen gezet: %s', e)


def _gepland(vers: bool = False) -> list:
    try:
        return json.loads(GEDEELD.lees_raw(GEPLAND, 0 if vers else 300) or '[]')
    except ValueError:
        return []


BEZET_SEC = 3600   # zo lang houdt een app een geplande wijziging vast


def pak(titel: str, key: str) -> str:
    """Een geplande wijziging vasthouden voor deze app. Elke open app voert ze uit; zonder dit haalden twee collega's die tegelijk beginnen
    dezelfde licenties allebei van het contract. Geeft 'ja', 'nee' (al gedaan of een collega is bezig) of 'onderbroken' (een app begon
    er eerder aan en maakte het niet af)."""
    from .h_afwijkingen import muteer

    def doe(lijst: list) -> str:
        y = next((y for y in lijst if y.get('key') == key), None)
        if not y or y.get('done'):
            return 'nee'
        eerder = float(y.get('busy') or 0)
        if eerder and time.time() - eerder < BEZET_SEC:
            return 'nee'
        y['busy'] = time.time()
        return 'onderbroken' if eerder else 'ja'
    return muteer(titel, doe, list)


def gepland_uitvoeren() -> int:
    """Contractwijzigingen van opzeggingen per einde termijn uitvoeren zodra de datum er is."""
    from .h_afwijkingen import muteer
    vandaag = date.today().isoformat()
    open_ = [x for x in _gepland(True) if not x.get('done') and (x.get('due') or '') <= vandaag]
    klaar = 0
    for x in open_:
        stand = pak(GEPLAND, x['key'])
        if stand == 'nee':
            continue
        if stand == 'ja':
            tekst = verwerken(x['pax8'], x.get('lines') or [], x.get('ticket'), None, x.get('by') or '', x.get('source') or 'pax8')
        else:   # niet nog eens eraf: misschien is het contract al aangepast
            tekst = 'Contract: niet zeker, de app is tijdens het aanpassen afgesloten; controleer het aantal op het contract zelf.'
            _toch_melden(x.get('company'), x.get('klant') or '', x.get('lines') or [], x.get('ticket'), x.get('by') or '', x.get('source') or 'pax8', 'aanpassen onderbroken')

        def af(lijst: list, key=x['key'], tekst=tekst) -> None:
            for y in lijst:
                if y.get('key') == key:
                    y.pop('busy', None)
                    y.update(done=True, result=tekst, doneAt=datetime.now().strftime('%Y-%m-%d %H:%M'))
        muteer(GEPLAND, af, list)
        if (x.get('ticket') or {}).get('ticketId'):
            try:
                from . import h_autotask as A
                A._notitie(A._at(), int(x['ticket']['ticketId']), 'Pax8: contract aangepast', tekst, A._instellingen())   # noqa: SLF001
            except Exception as e:  # noqa: BLE001
                log.info('Pax8-contract gepland: notitie: %s', e)
        klaar += 1
    return klaar


# ---------------------------------------------------------------- Sales: licenties bestellen na een goedgekeurde (definitieve) offerte
OFFER_SEC = 3 * 3600   # zo lang mag sales na het openen bestellen voor deze klant


def offerte_licenties(cid: int, kans) -> dict:
    """Offerte van het bedrijf (bij de kans) met de licentieregels; fout als hij nog niet definitief is."""
    from .h_contractdocs import _json, bij_kans
    rec, _ = bij_kans(_json(f'contractdocs:{int(cid)}', vers=True), [], kans)
    data = dict(rec.get('data') or {})
    o = dict(data.get('offerte') or {})
    if not o.get('contract'):
        raise ApiFout("De offerte is nog niet definitief. Maak hem eerst definitief (contract in Autotask); daarna bestel je hier de licenties.")
    k = P._koppeling()   # noqa: SLF001
    regels = []
    for r in o.get('regels') or []:
        key = str(r.get('key') or '')
        code = str(r.get('code') or '')[:1].upper()
        if not (key.startswith('lic.') or code == 'M') or r.get('periode') == 'eenmalig':
            continue
        try:
            n = int(float(r.get('aantal') or 0))
        except (TypeError, ValueError):
            n = 0
        m = (k.get('services') or {}).get(str(r.get('serviceId') or '')) or {}
        regels.append({'name': str(r.get('naam') or ''), 'qty': n, 'productId': m.get('productId') or '', 'productName': m.get('productName') or '',
                       'term': m.get('term') or ('yearUpfront' if r.get('periode') == 'jaar' else ''), 'termLabel': P.KORT.get(m.get('term'), '')})
    return {'number': str(o.get('nummer') or ''), 'company': str(data.get('naam') or ''), 'lines': regels, 'definitief': o['contract'].get('at') or ''}


def offer_vergunning(staat) -> dict | None:
    v = getattr(staat, 'px_offerte', None)
    if v and v.get('until', 0) > time.time():
        return v
    return None


@api('sa.offerte.pax8')
def sa_offerte_pax8(c: Ctx, b: dict) -> dict:
    """{companyId (Autotask), opportunityId?}: licenties uit de definitieve offerte en het Pax8-bedrijf van de klant. Geeft sales voor
    deze klant tijdelijk (3 uur) toegang tot bestellen in Pax8 (catalogus, bestelopties, controleren, bestellen)."""
    from .h_backup import _zet_auth
    from .h_pax8inkoop import _bedrijven_alle
    from .rechten import is_pax8_inkoop, is_sales
    _zet_auth(c)
    if not (is_sales(c.staat) or is_pax8_inkoop(c.staat)):
        raise ApiFout('Alleen sales, de directie en de inkoop bestellen licenties vanuit een offerte.')
    if not P._sleutels():   # noqa: SLF001
        raise ApiFout('Pax8 is nog niet gekoppeld (Instellingen > Pax8).')
    cid = int(b['companyId'])
    off = offerte_licenties(cid, b.get('opportunityId'))
    k = P._koppeling()   # noqa: SLF001
    pid = (k.get('companies') or {}).get(str(cid))
    bedr = next((x for x in _bedrijven_alle() if (pid and x['id'] == pid) or (not pid and x.get('externalId') == str(cid))), None)
    if not bedr:
        return {**off, 'company': None, 'missing': True}
    bedr = {**bedr, 'autotaskId': cid}
    c.staat.px_offerte = {'pax8Id': bedr['id'], 'autotaskId': cid, 'number': off['number'], 'opportunityId': b.get('opportunityId'), 'until': time.time() + OFFER_SEC}
    return {**off, 'pax8': bedr}


def offer_controle(c: Ctx, b: dict) -> None:
    """Bij controleren/bestellen: vanuit een offerte (b.offerte) of zonder inkooprechten alleen voor de klant van de geopende offerte.
    Zet b['offer'] (dan komt het contract niet nog eens bij, dat is bij 'definitief' al volgens de offerte gemaakt)."""
    from .rechten import is_pax8_inkoop
    v = offer_vergunning(c.staat)
    if b.get('offerte') or not is_pax8_inkoop(c.staat):
        if not v or str(b.get('companyId')) != str(v['pax8Id']):
            raise ApiFout('Bestellen vanuit Sales kan alleen voor de klant van de definitieve offerte (open hem opnieuw vanuit de offerte).')
        b['offer'] = {'number': v['number'], 'autotaskId': v['autotaskId']}
