"""Bestelproces (v2.116.20): één samenhangend proces in Voorraad, van aanvraag tot uitgeleverd.

Een bestelling (regel op de bestellijst in GEDEELD 'voorraad') hoort bij precies één bestemming:
- een ticket (product komt bij binnenkomst als TicketCharge op het ticket),
- een project of projecttaak, bijvoorbeeld voor een oplevering (product komt als ProjectCharge op het project, taak in de omschrijving),
- een offerte van Sales (hardware-regels van een definitieve offerte komen vanzelf op de bestellijst, met klant, offertenummer en kans),
- of los (voorraad).
Pakbonnen, facturen en verzendmails (h_pakbon) hangen aan dezelfde bestelling (`docs`, leverstand `stage`, track & trace `delivery`).
`vr.koppel` legt of wijzigt de bestemming achteraf; `vr.project*` zet producten van de voorraad direct op een project.
NIET getest met een echte Autotask: ProjectCharges (child-URL Projects/{id}/Charges, verplichte velden, chargeType/costType).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from . import h_inventaris as INV

log = logging.getLogger('m365beheer')

# velden van een bestelling die de bestemming vastleggen (worden samen gewist bij opnieuw koppelen)
BESTEMMING = ('ticketId', 'ticketNumber', 'ticketTitle', 'projectId', 'projectName', 'taskId', 'taskTitle', 'quoteNumber', 'opportunityId')


def project_info(at, pid: int, taak=None) -> dict:
    p = at.req('GET', f'Projects/{int(pid)}').get('item') or {}
    if not p:
        raise ApiFout('Project niet gevonden.')
    bedrijf = ''
    if p.get('companyID') is not None:
        try:
            bedrijf = (at.req('GET', f"Companies/{p['companyID']}").get('item') or {}).get('companyName') or ''
        except ApiFout:
            bedrijf = ''
    t = {}
    if taak:
        try:
            t = at.req('GET', f'Tasks/{int(taak)}').get('item') or {}
        except ApiFout:
            try:
                t = at.req('GET', f'Projects/{int(pid)}/Tasks/{int(taak)}').get('item') or {}
            except ApiFout:
                t = {}
    return {'id': p['id'], 'name': p.get('projectName') or '', 'number': p.get('projectNumber') or '', 'companyId': p.get('companyID'), 'company': bedrijf,
            'taskId': t.get('id') if t else (int(taak) if taak else None), 'taskTitle': (t.get('title') or '') if t else ''}


def _charge_post(at, pid: int, body: dict):
    from .h_voorraad import _materiaalcode

    def post(bd):
        try:
            return at.req('POST', f'Projects/{int(pid)}/Charges', bd)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            return at.req('POST', 'ProjectCharges', bd)
    try:
        from .h_onkosten import controleer
        body = controleer(at, 'ProjectCharges', body)
    except Exception as e:  # noqa: BLE001  (controle vooraf is een hulp; Autotask beslist)
        log.info('ProjectCharges vooraf controleren: %s', str(e)[:150])
    try:
        return post(body)
    except ApiFout as e:
        code = _materiaalcode(at) if 'billingcode' in str(e).lower() and not body.get('billingCodeID') else None
        if code is None:
            raise
        return post({**body, 'billingCodeID': code})


def project_product(at, pid: int, product: dict, aantal: float, prijs: float | None = None, voorraad: bool = True, taak: str = '') -> dict:
    """Product als kosten (ProjectCharge) op het project, factureerbaar aan de klant; taak in de omschrijving. Haalt het van de voorraad af."""
    from .h_voorraad import _pl_waarde
    naam = (f"{product.get('brand') or ''} {product.get('name') or ''}".strip() or 'Product')[:100]
    body = {'projectID': int(pid), 'productID': int(product['id']), 'name': naam, 'description': (f'Taak: {taak}' if taak else None),
            'unitQuantity': float(aantal), 'unitPrice': round(float(product.get('price') if prijs is None else prijs), 2),
            'unitCost': round(float(product.get('cost') or 0), 2), 'datePurchased': datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z'),
            'isBillableToCompany': True, 'chargeType': _pl_waarde(at, 'ProjectCharges', 'chargeType', r'operat|bill|customer|klant'),
            'costType': _pl_waarde(at, 'ProjectCharges', 'costType', r'bill|customer|operat|klant')}
    body = {k: v for k, v in body.items() if v is not None}
    r = _charge_post(at, pid, body)
    fout = ''
    if voorraad:
        try:
            INV.afboeken(at, int(product['id']), int(round(aantal)), f'Geleverd op project {pid}' + (f' ({taak})' if taak else ''))
        except ApiFout as e:
            fout = f'Op het project gezet, maar niet afgeboekt in de Autotask-voorraad: {str(e)[:160]}'
    return {'id': (r or {}).get('itemId'), 'amount': round(float(aantal) * body['unitPrice'], 2), 'stockError': fout}


@api('vr.project')
def vr_project(c: Ctx, b: dict) -> dict:
    """{projectId}: producten (ProjectCharges) op het project, bestellingen voor het project en de voorraadlijst om te kiezen."""
    from . import h_autotask as A
    from .h_voorraad import _gefactureerd, _stand, _vorm_order, producten
    _zet_auth(c)
    at = A._at()
    pid, fout = int(b['projectId']), ''
    try:
        ch = at.query('ProjectCharges', [{'op': 'eq', 'field': 'projectID', 'value': pid}],
                      ['id', 'name', 'description', 'productID', 'unitQuantity', 'unitPrice', 'datePurchased', 'isBillableToCompany', 'isBilled'], 300)
    except ApiFout as e:   # zeggen: een leeg lijstje lijkt op 'er staat nog niets op', en dan komt het product er dubbel op
        log.info('ProjectCharges ophalen: %s', e)
        ch, fout = [], f'De producten op dit project konden niet worden gelezen: {str(e)[:200]} Voeg nu niets toe; probeer het zo opnieuw.'
    st = _stand()
    if getattr(st, 'fout', ''):
        fout = ' '.join(x for x in (fout, f'De bestellijst is niet gelezen (gedeelde opslag): {st.fout[:200]}') if x)
    klaar = _gefactureerd()[0]
    try:
        voorraad = INV.stand(at)
    except ApiFout:
        voorraad = {}
    # v2.123.11: hardware uit de offerte van de kans van dit project (bestellijst + leverticket) hoort er ook bij
    kans, lever = _kans_van_project(at, pid)
    eigen = [o for o in st['orders'] if str(o.get('projectId')) == str(pid) or (kans and str(o.get('opportunityId')) == str(kans))]
    orders = [{**_vorm_order(o), 'viaQuote': bool(kans and str(o.get('projectId')) != str(pid))} for o in eigen]
    tickets = {int(o['ticketId']): (o.get('ticketNumber') or '') for o in eigen if o.get('ticketId') and str(o.get('projectId')) != str(pid)}
    if lever and lever.get('id'):
        tickets.setdefault(int(lever['id']), lever.get('ticketNumber') or '')
    tch = []
    if tickets:
        try:
            tch = at.query('TicketCharges', [{'op': 'in', 'field': 'ticketID', 'value': list(tickets)}],
                           ['id', 'ticketID', 'name', 'productID', 'unitQuantity', 'unitPrice', 'datePurchased', 'isBilled'], 300)
        except ApiFout as e:
            log.info('TicketCharges leverticket project %s: %s', pid, e)
    vorm = lambda x, **k: {'id': x['id'], 'name': x.get('name') or '', 'qty': float(x.get('unitQuantity') or 0), 'price': float(x.get('unitPrice') or 0),  # noqa: E731
                           'amount': round(float(x.get('unitQuantity') or 0) * float(x.get('unitPrice') or 0), 2), 'date': str(x.get('datePurchased') or '')[:10],
                           'billed': bool(x.get('isBilled')) or f"{'p' if 'ticketId' in k else 'q'}{x['id']}" in klaar, **k}
    return {'charges': [vorm(x, task=str(x.get('description') or '').removeprefix('Taak: ') if str(x.get('description') or '').startswith('Taak: ') else '') for x in ch]
            + [vorm(x, task='', ticketId=x.get('ticketID'), ticketNumber=tickets.get(x.get('ticketID'), '')) for x in tch],
            'orders': orders, 'opportunityId': kans, 'deliveryTicket': lever, 'error': fout,
            'products': [{**p, 'stock': voorraad.get(str(p['id']), 0)} for p in producten(at) if p['id'] not in st['hidden']]}


def _kans_van_project(at, pid: int) -> tuple:
    """(opportunityId, leverticket {id, ticketNumber, title} | None) van het project; fouten = (None, None)."""
    try:
        p = at.req('GET', f'Projects/{int(pid)}').get('item') or {}
    except ApiFout:
        return None, None
    kans, cid = p.get('opportunityID'), p.get('companyID')
    if not kans or cid is None:
        return kans, None
    try:
        from .h_contractdocs import _json, bij_kans
        rec, _ = bij_kans(_json(f'contractdocs:{int(cid)}'), None, kans)
        of = (rec.get('data') or {}).get('offerte') or {}
        return kans, of.get('leverTicket') or of.get('werkTicket')
    except Exception as e:  # noqa: BLE001
        log.info('Leverticket bij project %s: %s', pid, e)
        return kans, None


@api('vr.project.product')
def vr_project_product(c: Ctx, b: dict) -> dict:
    """{projectId, taskId?, productId, qty, price?, force?}: product van de voorraad op het project (of een taak ervan, bijv. een oplevering)."""
    from . import h_autotask as A
    from .h_voorraad import producten
    _zet_auth(c)
    at = A._at()
    p = next((x for x in producten(at) if x['id'] == int(b['productId'])), None)
    if not p:
        raise ApiFout('Product niet gevonden (ververs de lijst).')
    aantal = max(1, int(b.get('qty') or 1))
    op = INV.stand(at, True).get(str(p['id']), 0)
    if op < aantal and not b.get('force'):
        raise ApiFout(f"Er {'is' if op == 1 else 'zijn'} er nog {op} op voorraad. Zet de rest op de bestellijst, of voeg het toch toe als het er wel is.")
    info = project_info(at, int(b['projectId']), b.get('taskId'))
    r = project_product(at, info['id'], p, aantal, float(b['price']) if b.get('price') not in (None, '') else None, taak=info['taskTitle'])
    c.L(f"{aantal}x {p['brand']} {p['name']} op project {info['name']}" + (f" (taak {info['taskTitle']})" if info['taskTitle'] else '') + f" gezet (€ {r['amount']:.2f}).")
    return r


@api('vr.project.product.weg')
def vr_project_product_weg(c: Ctx, b: dict) -> dict:
    """{projectId, id}: product weer van het project (niet gefactureerd) en terug op voorraad."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid, cid = int(b['projectId']), int(b['id'])
    from .h_voorraad import _eis_niet_in_exact, los_van_regel, uit_bestelling
    ch = at.query('ProjectCharges', [{'op': 'eq', 'field': 'id', 'value': cid}], ['id', 'projectID', 'productID', 'unitQuantity', 'isBilled'], 1)
    if not ch or str(ch[0].get('projectID')) != str(pid):   # nooit een regel van een ander project raken
        raise ApiFout('Niet gevonden op het project.')
    if ch[0].get('isBilled'):
        raise ApiFout('Dit product is al gefactureerd en kan niet meer van het project.')
    _eis_niet_in_exact(f'q{cid}', 'van het project')
    try:
        at.req('DELETE', f'Projects/{pid}/Charges/{cid}')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('DELETE', f'ProjectCharges/{cid}')
    prod, fout = ch[0].get('productID'), ''
    van_bestelling = bool(prod) and uit_bestelling(cid, prod, 'projectId', pid)
    if prod and not van_bestelling:
        try:
            INV.bijboeken(at, int(prod), int(round(float(ch[0].get('unitQuantity') or 0))), reden=f'Terug van project {pid}')
        except ApiFout as e:   # de regel is al van het project: niet het geheel laten mislukken
            fout = f'Van het project gehaald, maar niet teruggeboekt in de Autotask-voorraad: {str(e)[:160]}'
    los_van_regel(cid, project_id=pid)
    c.L(fout or ('Product van het project gehaald' + (' (komt van een bestelling die nog loopt: voorraad ongewijzigd).' if van_bestelling else ' en terug op voorraad.')))
    return {'stock': not van_bestelling and not fout, 'stockError': fout}


@api('vr.koppel')
def vr_koppel(c: Ctx, b: dict) -> dict:
    """{id, kind: ticket|project|offerte|los, ticketId?, projectId?, taskId?, quoteNumber?, opportunityId?, company?}: bestemming van een
    bestelling vastleggen of wijzigen. Staat het product al op de vorige bestemming (charged), dan blijft dat zo (melding)."""
    from . import h_autotask as A
    from .h_voorraad import _lock, _stand, _bewaar, _ticket_info, _vorm_order
    _zet_auth(c)
    at = A._at()
    soort = str(b.get('kind') or 'los')
    nieuw: dict = {}
    if soort == 'ticket':
        if not b.get('ticketId'):
            raise ApiFout('Kies het ticket waar deze bestelling bij hoort.')
        t = _ticket_info(at, int(b['ticketId']))
        nieuw = {'ticketId': t['id'], 'ticketNumber': t['number'], 'ticketTitle': t['title'], 'company': t['company']}
    elif soort == 'project':
        if not b.get('projectId'):
            raise ApiFout('Kies het project waar deze bestelling bij hoort.')
        p = project_info(at, int(b['projectId']), b.get('taskId'))
        nieuw = {'projectId': p['id'], 'projectName': p['name'], 'taskId': p['taskId'], 'taskTitle': p['taskTitle'], 'company': p['company'],
                 'companyId': p['companyId']}
    elif soort == 'offerte':
        nieuw = {'quoteNumber': str(b.get('quoteNumber') or '')[:40], 'opportunityId': int(b['opportunityId']) if b.get('opportunityId') else None,
                 'company': str(b.get('company') or '')[:100], 'companyId': int(b['companyId']) if b.get('companyId') not in (None, '') else None}
    with _lock:
        st = _stand(True)
        o = next((x for x in st['orders'] if x['id'] == b.get('id')), None)
        if not o:
            raise ApiFout('Bestelling niet gevonden.')
        if o.get('status') not in ('open', 'besteld'):
            raise ApiFout('Deze bestelling loopt niet meer.' if o.get('status') != 'binnen' else 'Deze bestelling is al binnen en uitgeleverd; koppel het product zo nodig direct op het ticket of project.')
        let_op = 'Het product stond al op de vorige bestemming; haal het daar zo nodig weg.' if o.get('charged') else ''
        for k in (*BESTEMMING, 'chargeId', 'company', 'companyId'):   # ook de klant: anders blijft de vorige klant erbij staan
            o.pop(k, None)
        o.update({k: v for k, v in nieuw.items() if v not in (None, '')})
        o['charged'] = False
        o['source'] = soort
        _bewaar(st)
        uit = _vorm_order(o)
    doel = {'ticket': f"ticket {nieuw.get('ticketNumber')}", 'project': f"project {nieuw.get('projectName')}" + (f" (taak {nieuw.get('taskTitle')})" if nieuw.get('taskTitle') else ''),
            'offerte': f"offerte {nieuw.get('quoteNumber') or ''}".strip()}.get(soort, 'de voorraad (los)')
    c.L(f"Bestelling {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()} gekoppeld aan {doel}.")
    return {'order': uit, 'warning': let_op}


def _woorden(t) -> set:
    import re
    return {w for w in re.findall(r'[a-z0-9]+', str(t or '').lower()) if len(w) > 1}


def past_bij(naam, p: dict | None) -> bool:
    """v2.123.7: hoort het gekoppelde product echt bij deze offerteregel? De productnaam (zonder merk) moet grotendeels in de regel staan.
    Een regel die gekopieerd of hernoemd is (bijv. drie regels met hetzelfde product maar een andere naam en prijs) houdt anders het
    verkeerde product, en dan staat op de bestellijst drie keer hetzelfde."""
    if not p:
        return False
    pw = _woorden(p.get('name')) - _woorden(p.get('brand'))
    if not pw:
        return True
    rw = _woorden(naam) - _woorden(p.get('brand'))
    samen = len(pw & rw)
    # driekwart van de productwoorden in de regel, of een ingekorte naam: driekwart van de regelwoorden in het product (min. 2)
    return samen >= max(1, -(-len(pw) * 3 // 4)) or (samen >= 2 and samen >= -(-len(rw) * 3 // 4))


_HERSTEL: dict = {'t': 0.0}


def herstel_offerte_bestellingen(prods: dict) -> int:
    """Open bestellingen uit een offerte waarvan het gekoppelde product niet bij de offerteregel past: naam uit de regel, geen product.
    Hooguit eens per 10 minuten (op de achtergrond vanuit vr.overzicht)."""
    import time
    if time.time() - _HERSTEL['t'] < 600:
        return 0
    _HERSTEL['t'] = time.time()
    from .h_voorraad import _lock, _stand, _bewaar
    from .h_contractdocs import _json, offertes_per_kans
    regels_van: dict = {}

    def regel(cid, nummer, lijn):
        if cid not in regels_van:
            rec = _json(f'contractdocs:{cid}')
            offs = list(offertes_per_kans(rec).values()) + [(rec.get('data') or {}).get('offerte') or {}]
            regels_van[cid] = {(str(o.get('nummer') or ''), str(r.get('code') or '')): r for o in offs for r in (o.get('regels') or [])}
        return regels_van[cid].get((str(nummer), str(lijn)))

    n = 0
    with _lock:
        st = _stand(True)
        for o in st['orders']:
            if o.get('source') != 'offerte' or o.get('status') != 'open' or not o.get('productId') or o.get('companyId') is None:
                continue
            try:
                r = regel(o['companyId'], o.get('quoteNumber'), o.get('quoteLine'))
            except Exception:  # noqa: BLE001 - herstel is een extra; nooit de lijst laten mislukken
                r = None
            if r and str(r.get('naam') or '').strip() and not past_bij(r['naam'], prods.get(o['productId'])):
                o.update(name=str(r['naam']).strip()[:200], brand='', productId=None)
                n += 1
        if n:
            _bewaar(st)
    if n:
        log.info('Bestellijst: %d bestelling(en) uit een offerte hersteld (product hoorde niet bij de offerteregel)', n)
    return n


def uit_offerte(c: Ctx, cid: int, klant: str, nummer: str, kans, regels: list[dict], ticket: dict | None = None, voorraad=None,
                project: dict | None = None) -> dict:
    """Hardware-regels (code P) van een definitieve offerte op de bestellijst: met klant, offertenummer en kans, zodat pakbon, verzendmail
    en binnenkomst bij die offerte horen. Regels die al op de lijst staan (zelfde offerte + regel) worden niet dubbel gezet.
    v2.118: met de offerteprijs ('price') en een leverticket als bestemming: zonder ticket kwam de hardware bij binnenkomst alleen op
    voorraad en werd hij nooit aan de klant gefactureerd."""
    import uuid
    from .h_voorraad import _lock, _stand, _bewaar, _wie, producten
    from . import h_autotask as A
    try:
        prods = {p['id']: p for p in producten(A._at())}
    except ApiFout:
        prods = {}
    # v2.123.8: regels die volgens de verkoper uit de voorraad komen (voorraad = codes) en een passend product + genoeg voorraad hebben:
    # direct op het leverticket (tegen de offerteprijs, afgeboekt), niet op de bestellijst
    geleverd, lever_fout, eigen_prijs = [], [], {}
    if voorraad and ((ticket and ticket.get('id')) or (project and project.get('id'))):
        from .h_voorraad import ticket_product
        from . import h_inventaris as INV
        at = A._at()
        try:
            stand = INV.stand(at, True)
        except ApiFout:
            stand = {}
        for i, r in enumerate(regels):
            code = str(r.get('code') or i)
            if code not in {str(x) for x in voorraad} or str(r.get('code') or '')[:1].upper() != 'P':
                continue
            p = prods.get(int(r['productId'])) if r.get('productId') else None
            if not p or not past_bij(r.get('naam'), p):
                continue
            try:
                aantal = max(1, int(round(float(r.get('aantal') or 1))))
                if int(stand.get(str(p['id']), 0) or 0) < aantal:
                    lever_fout.append(f"{r.get('naam')}: te weinig op voorraad, besteld")
                    continue
                prijs = float(r['prijs']) if float(r.get('prijs') or 0) > 0 else None
                if project and project.get('id'):   # v2.123.14: uitvoering via een project: hardware op het project
                    project_product(at, int(project['id']), p, aantal, prijs)
                else:
                    rr = ticket_product(at, int(ticket['id']), p, aantal, prijs)
                    if prijs and rr.get('id'):   # offerteprijs: het automatisch herstel zet hem anders terug op de voorraadprijs
                        eigen_prijs[str(rr['id'])] = round(prijs, 2)
                stand[str(p['id'])] = int(stand.get(str(p['id']), 0) or 0) - aantal
                geleverd.append({'code': code, 'name': str(r.get('naam') or '').strip(), 'qty': aantal})
            except (ApiFout, TypeError, ValueError) as e:
                lever_fout.append(f"{r.get('naam')}: niet uit de voorraad geleverd ({str(e)[:100]}), besteld")
        if geleverd:
            c.L(f"Offerte {nummer}: uit de voorraad op " + (f"project {project.get('name') or project['id']}" if project and project.get('id')
                else f"ticket {ticket.get('ticketNumber') or ticket['id']}") + ': '
                + ', '.join(f"{x['qty']}x {x['name']}" for x in geleverd) + '.')
        for x in lever_fout:
            c.L(f'Let op: {x}.')
    uit_lev = {x['code'] for x in geleverd}
    gezet, al = [], 0
    with _lock:
        st = _stand(True)
        bestaand = {(str(o.get('quoteNumber') or ''), str(o.get('quoteLine') or '')) for o in st['orders']}
        for i, r in enumerate(regels):
            if str(r.get('code') or '')[:1].upper() != 'P' or not str(r.get('naam') or '').strip():
                continue
            try:
                aantal = max(1, int(round(float(r.get('aantal') or 1))))
            except (TypeError, ValueError):
                aantal = 1
            sleutel = (nummer, str(r.get('code') or i))
            if sleutel[1] in uit_lev:
                continue   # al uit de voorraad op het leverticket gezet
            if sleutel in bestaand:
                al += 1
                continue
            p = prods.get(int(r['productId'])) if r.get('productId') else None
            if p and not past_bij(r.get('naam'), p):
                p = None   # v2.123.7: gekoppeld product hoort niet bij deze regel: de naam van de regel telt
            o = {'id': uuid.uuid4().hex[:10], 'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie()['name'],
                 'brand': (p or {}).get('brand') or '', 'name': (p or {}).get('name') or str(r['naam']).strip()[:200], 'qty': aantal,
                 'note': f"Offerte {nummer}".strip() + (f": {r['omschrijving']}" if r.get('omschrijving') else ''), 'productId': (p or {}).get('id'),
                 'company': klant[:100], 'companyId': cid, 'quoteNumber': nummer, 'quoteLine': sleutel[1],
                 'opportunityId': int(kans) if kans else None, 'source': 'offerte', 'status': 'open', 'charged': False, 'deliver': True}
            try:
                if float(r.get('prijs') or 0) > 0:
                    o['price'] = round(float(r['prijs']), 2)
            except (TypeError, ValueError):
                pass
            if project and project.get('id'):
                o.update(projectId=int(project['id']), projectName=(project.get('name') or '')[:150])
            elif ticket and ticket.get('id'):
                o.update(ticketId=int(ticket['id']), ticketNumber=ticket.get('ticketNumber') or '', ticketTitle=(ticket.get('title') or '')[:150])
            st['orders'].append(o)
            gezet.append(o)
        if eigen_prijs:
            st.setdefault('customPrice', {}).update(eigen_prijs)
        if gezet or eigen_prijs:
            _bewaar(st)
    if gezet:
        c.L(f"Offerte {nummer}: {len(gezet)} product(en) op de bestellijst in Voorraad.")
    return {'ordered': len(gezet), 'already': al, 'fromStock': geleverd, 'stockErrors': lever_fout}


# ---------------------------------------------------------------- levering, afwijkingen, annuleren en retour (v2.170)
# Ontvangen is niet geleverd. Van aanvraag tot factuur: wacht op akkoord > aangevraagd > besteld > deels binnen > binnen > geleverd aan de
# klant > klaar voor facturatie > gefactureerd, met daarnaast afwijking, geannuleerd, retour en beschadigd. De stand zelf wordt op een plek
# bepaald: h_voorraad.stand. Een regel met historie verdwijnt nooit meer: stoppen kan alleen met een reden.
NIET_ANNULEREN = 'De app kan een inkooporder in Autotask niet annuleren'


def _naam(o: dict) -> str:
    return f"{o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip() or 'product'}"


def verantwoordelijke(b: dict) -> dict:
    """{responsibleKey, responsible} uit de keuze in het formulier (sleutel uit h_autotask.medewerkers); leeg = niet ingevuld."""
    key = str(b.get('responsibleKey') or '').strip()
    if not key:
        return {}
    from . import h_autotask as A
    try:
        m = next((x for x in A.medewerkers(A._at()) if str(x['key']) == key), None)
    except ApiFout as e:   # lijst niet te lezen: de naam uit het formulier is goed genoeg
        log.info('Verantwoordelijke bij een bestelling: %s', e)
        m = {'name': str(b.get('responsible') or '')[:100]}
    if not m:
        raise ApiFout('Deze medewerker staat niet meer in Autotask. Kies een andere verantwoordelijke.')
    return {'responsibleKey': key, 'responsible': m['name']}


def euro(x) -> str:
    return '€ ' + f'{float(x):.2f}'.replace('.', ',')


def prijs_wijkt(nieuw, oud) -> bool:
    """Inkoopprijs anders dan op de bestelling? Afrondingen (tot 5 cent) tellen niet; ontbreekt een van de twee, dan is er niets te vergelijken."""
    try:
        a, b = float(nieuw), float(oud)
    except (TypeError, ValueError):
        return False
    return a > 0 and b > 0 and abs(a - b) > 0.05


def nieuwe_afwijking(o: dict, soort: str, tekst: str, wie: str = '', doc: str = '') -> dict:
    """Afwijking bij de bestelling vastleggen (aantal, prijs, beschadigd, credit). Binnen de lock aanroepen; daarna meld_afwijkingen()."""
    import uuid
    from .h_voorraad import hist
    al = next((x for x in o.get('deviations') or [] if x.get('kind') == soort and x.get('text') == tekst), None)
    if al:
        return al
    x = {'id': uuid.uuid4().hex[:8], 'kind': soort, 'text': tekst[:300], 'at': datetime.now().isoformat(timespec='minutes'), 'by': wie, **({'doc': doc} if doc else {})}
    o['deviations'] = (o.get('deviations') or []) + [x]
    hist(o, 'afwijking', tekst, wie, doc)
    return x


def meld_afwijkingen(o: dict, lijst: list) -> None:
    """Ook in het overzicht van alle afwijkingen (h_afwijkingen). Een storing daar houdt het bestellen niet tegen: bij de bestelling staat het al."""
    for x in lijst:
        try:
            from .h_afwijkingen import melden
        except ImportError:
            return
        try:
            melden(bron='bestelling', sleutel=f"{o['id']}:{x['id']}", klant=str(o.get('company') or ''), tekst=f"{_naam(o)}: {x['text']}",
                   ticket_id=int(o['ticketId']) if o.get('ticketId') else None)
        except Exception as e:  # noqa: BLE001
            log.info('Afwijking bij bestelling %s niet in het overzicht gezet: %s', o.get('id'), str(e)[:160])


def _zoek(st: dict, oid) -> dict:
    o = next((x for x in st['orders'] if x['id'] == oid), None)
    if not o:
        raise ApiFout('Deze bestelling staat niet meer op de lijst. Vernieuw het scherm.')
    return o


def _nu() -> str:
    return datetime.now().isoformat(timespec='minutes')


def _notitie(o: dict, titel: str, tekst: str, b: dict) -> None:
    """Interne notitie op het ticket of project. Niet als de actie vanuit datzelfde ticket kwam: dan zet h_ticketlog het er al op."""
    if not (o.get('ticketId') or o.get('projectId')) or (b.get('ticketId') and str(b['ticketId']) == str(o.get('ticketId'))):
        return
    try:
        from .h_pakbon import _doel, _plaats
        _plaats([(_doel(o), titel, tekst)])
    except Exception as e:  # noqa: BLE001 - de bestelling zelf is al bijgewerkt
        log.info('Notitie bij bestelling %s: %s', o.get('id'), str(e)[:160])


def _facturatie_bijwerken() -> None:
    """Facturatie meteen opnieuw laten berekenen (anders blijft een geleverd product daar nog minuten wachten)."""
    try:
        from .h_facturatie import vergeet
        vergeet()
    except Exception:  # noqa: BLE001
        pass


@api('vr.formulier')
def vr_formulier(c: Ctx, b: dict) -> dict:
    """Keuzes voor het bestelformulier: wie verantwoordelijk kan zijn, en wie er nu is ingelogd."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A.ik_namens(at)
    return {'people': [{'key': str(m['key']), 'name': m['name']} for m in A.medewerkers(at)], 'me': str(ik.get('key') or ik['id'])}


@api('vr.bestelcheck')
def vr_bestelcheck(c: Ctx, b: dict) -> dict:
    """{ticketId | projectId, productId?, brand?, name?}: vóór het aanvragen. duplicates = hetzelfde product is voor dit ticket of project al
    aangevraagd, besteld of binnen; stock = zoveel ligt er al op voorraad (van product). De gebruiker mag altijd doorgaan."""
    from . import h_autotask as A
    from .h_voorraad import _stand, order_status, producten
    _zet_auth(c)
    at = A._at()
    prods = producten(at)
    naam = f"{b.get('brand') or ''} {b.get('name') or ''}".strip()
    p = next((x for x in prods if b.get('productId') and x['id'] == int(b['productId'])), None)
    if not p and len(_woorden(naam)) > 1:   # vrije tekst: lijkt het op een product dat we al kennen?
        kand = [x for x in prods if _zelfde(naam, f"{x['brand']} {x['name']} {x.get('model') or ''}")]
        p = kand[0] if len(kand) == 1 else None
    tid, pid = str(b.get('ticketId') or ''), str(b.get('projectId') or '')
    dubbel = []
    for o in _stand()['orders']:
        hoort = (tid and str(o.get('ticketId') or '') == tid) or (pid and not tid and str(o.get('projectId') or '') == pid)
        if not hoort or o.get('status') not in ('open', 'besteld', 'binnen'):
            continue
        zelfde = (p and o.get('productId') and int(o['productId']) == p['id']) or (
            not (p and o.get('productId')) and _zelfde(naam or f"{p['brand']} {p['name']}", f"{o.get('brand') or ''} {o.get('name') or ''}"))
        if zelfde:
            dubbel.append({'id': o['id'], 'what': _naam(o), 'statusLabel': order_status(o)[0], 'by': o.get('by') or '', 'at': str(o.get('at') or '')[:10]})
    op, fout = 0, ''
    if p:
        try:
            op = max(0, int(INV.stand(at).get(str(p['id']), 0) or 0))
        except ApiFout as e:
            fout = f'De voorraad kon niet worden gelezen: {str(e)[:140]}'
    return {'duplicates': dubbel, 'stock': op, 'product': {'id': p['id'], 'name': f"{p['brand']} {p['name']}".strip()} if p else None, 'stockError': fout}


def _zelfde(a, b) -> bool:
    """Zijn twee productnamen waarschijnlijk hetzelfde product? Alle woorden van de kortste naam staan in de langste (minstens twee, tenzij gelijk)."""
    x, y = _woorden(a), _woorden(b)
    if not x or not y:
        return False
    kort, lang = (x, y) if len(x) <= len(y) else (y, x)
    return x == y or (len(kort) >= 2 and kort <= lang)


@api('vr.geleverd')
def vr_geleverd(c: Ctx, b: dict) -> dict:
    """{ids, undo?}: bestellingen die binnen zijn als geleverd aan de klant melden (meerdere tegelijk kan). Pas dan neemt Facturatie het product mee.
    undo = toch nog niet geleverd (niet meer als het al gefactureerd is). Iedereen. Wat niet kan staat in errors; de rest gaat door."""
    from .h_voorraad import _bewaar, _gefactureerd, _lock, _stand, _wie, factuurregel, hist
    _zet_auth(c)
    ids = [str(i) for i in b.get('ids') or []]
    if not ids:
        raise ApiFout('Kies wat er geleverd is.')
    wie, ok, fouten = _wie()['name'], [], []
    gedaan = _gefactureerd()[0]
    with _lock:
        st = _stand(True)
        per = {o['id']: o for o in st['orders']}
        for i in ids:
            o = per.get(i)
            if not o:
                fouten.append('een bestelling staat niet meer op de lijst')
            elif b.get('undo'):
                if not o.get('deliveredAt'):
                    fouten.append(f'{_naam(o)}: stond niet als geleverd')
                elif factuurregel(o) in gedaan:
                    fouten.append(f'{_naam(o)}: is al gefactureerd, dat kan niet meer terug')
                elif o.get('status') != 'binnen':
                    fouten.append(f'{_naam(o)}: staat op {o.get("status")}')
                else:
                    o.update(deliveredAt=None, deliveredBy=None)
                    hist(o, 'ongedaan', 'toch nog niet geleverd aan de klant', wie)
                    ok.append(dict(o))
            elif o.get('status') != 'binnen':
                fouten.append(f'{_naam(o)}: ' + ('is nog niet binnen gemeld' if o.get('status') in ('open', 'besteld') else f'staat op {o.get("status")}'))
            elif not (o.get('ticketId') or o.get('projectId')):
                fouten.append(f'{_naam(o)}: hoort bij geen ticket of project. Zet het uit de voorraad op een ticket, dan wordt het ook gefactureerd')
            elif o.get('deliveredAt'):
                fouten.append(f'{_naam(o)}: was al als geleverd gemeld door {o.get("deliveredBy") or "een collega"}')
            else:
                o.update(deliveredAt=_nu(), deliveredBy=wie)
                hist(o, 'geleverd', 'aan de klant', wie)
                ok.append(dict(o))
        if ok:
            _bewaar(st)
    if not ok:
        raise ApiFout('Niets bijgewerkt: ' + '; '.join(fouten) + '.')
    _facturatie_bijwerken()
    titel = 'Toch nog niet geleverd' if b.get('undo') else 'Geleverd aan de klant'
    for o in ok:
        _notitie(o, f'{titel}: {_naam(o)}', f"{titel}: {_naam(o)}.\nGemeld door {wie or 'een collega'}.", b)
    nog = [_naam(o) for o in ok if o.get('chargeError') and not o.get('charged')]
    c.L(f"{titel}: {', '.join(_naam(o) for o in ok)}." + (f" Niet gelukt: {'; '.join(fouten)}." if fouten else ''))
    return {'ok': [o['id'] for o in ok], 'errors': fouten,
            'warning': f"Staat nog niet op het ticket of project en wordt dus nog niet gefactureerd: {', '.join(nog)}." if nog and not b.get('undo') else ''}


@api('vr.akkoord')
def vr_akkoord(c: Ctx, b: dict) -> dict:
    """{id, ok: bool, note?}: antwoord van de klant op een aanvraag die op akkoord wachtte. Akkoord = sales krijgt de bestelmail; niet akkoord = geannuleerd."""
    from .h_voorraad import _bestelmail, _bewaar, _lock, _stand, _vorm_order, _wie, hist
    _zet_auth(c)
    wie, note = _wie()['name'], str(b.get('note') or '').strip()[:200]
    if not b.get('ok'):
        return vr_bestelling_stop(c, {**b, 'kind': 'geannuleerd', 'reason': 'Klant is niet akkoord' + (f': {note}' if note else '')})
    with _lock:
        st = _stand(True)
        o = _zoek(st, b.get('id'))
        if o.get('status') != 'open' or o.get('approval') != 'wacht':
            raise ApiFout('Deze bestelling wacht niet (meer) op akkoord.')
        o.update(approval='ja', approvedAt=_nu(), approvedBy=wie)
        hist(o, 'akkoord', 'klant is akkoord' + (f': {note}' if note else ''), wie)
        _bewaar(st)
        uit = dict(o)
    _notitie(uit, f'Klant akkoord: {_naam(uit)}', f"De klant is akkoord met {_naam(uit)}" + (f' ({note})' if note else '') + f".\nGemeld door {wie or 'een collega'}.", b)
    c.L(f'Klant akkoord: {_naam(uit)}. Sales kan het bestellen.')
    return {'order': _vorm_order(uit), 'mail': _bestelmail(c, uit)}


@api('vr.bestelling.gegevens')
def vr_bestelling_gegevens(c: Ctx, b: dict) -> dict:
    """{id, expected?, wanted?, responsibleKey?}: verwachte leverdatum, wanneer de klant het wil hebben en wie het opvolgt aanpassen.
    Alleen wat is meegegeven wijzigt; leeg = weghalen."""
    from .h_voorraad import GESTOPT, _bewaar, _dag, _dag_nl, _lock, _stand, _vorm_order, _wie, hist
    _zet_auth(c)
    wie = _wie()['name']
    for k in ('expected', 'wanted'):
        if b.get(k) and not _dag(b[k]):
            raise ApiFout('Vul een geldige datum in.')
    nieuw = verantwoordelijke(b) if b.get('responsibleKey') else {'responsibleKey': None, 'responsible': None} if 'responsibleKey' in b else {}
    with _lock:
        st = _stand(True)
        o = _zoek(st, b.get('id'))
        if o.get('status') in GESTOPT:
            raise ApiFout('Deze bestelling loopt niet meer.')
        wat = []
        for k, label in (('expected', 'verwachte leverdatum'), ('wanted', 'gewenst door de klant op')):
            if k in b and (_dag(b[k]) or None) != (_dag(o.get(k)) or None):
                o[k] = _dag(b[k]) or None
                if k == 'expected':
                    o['expectedHand'] = bool(o[k])
                wat.append(f"{label} {_dag_nl(o[k]) or 'weggehaald'}")
        if nieuw and (nieuw.get('responsibleKey') or None) != (o.get('responsibleKey') or None):
            o.update(nieuw)
            wat.append(f"verantwoordelijk: {nieuw.get('responsible') or 'niemand'}")
        if wat:
            hist(o, 'gewijzigd', ', '.join(wat), wie)
            _bewaar(st)
        uit = _vorm_order(o)
    c.L(f"Bestelling {_naam(uit)}: {', '.join(wat)}." if wat else 'Niets gewijzigd.')
    return {'order': uit, 'changed': wat}


@api('vr.afwijking.klaar')
def vr_afwijking_klaar(c: Ctx, b: dict) -> dict:
    """{id, solution}: de afwijking(en) bij een bestelling zijn nagelopen; hoe het is opgelost blijft in de historie staan."""
    from .h_voorraad import _bewaar, _lock, _stand, _wie, hist, open_afwijkingen
    _zet_auth(c)
    oplossing = str(b.get('solution') or '').strip()[:300]
    if not oplossing:
        raise ApiFout('Vul in hoe het is opgelost.')
    wie = _wie()['name']
    with _lock:
        st = _stand(True)
        o = _zoek(st, b.get('id'))
        lijst = [dict(x) for x in open_afwijkingen(o)]
        if not lijst:
            raise ApiFout('Bij deze bestelling staat geen afwijking meer open.')
        o['deviations'] = [x if x.get('solvedAt') else {**x, 'solvedAt': _nu(), 'solvedBy': wie, 'solution': oplossing} for x in o['deviations']]
        hist(o, 'opgelost', oplossing, wie)
        _bewaar(st)
        uit = dict(o)
    _notitie(uit, f'Afwijking opgelost: {_naam(uit)}', '\n'.join(x['text'] for x in lijst) + f"\nOplossing: {oplossing}\nDoor {wie or 'een collega'}.", b)
    c.L(f'Afwijking bij {_naam(uit)} opgelost: {oplossing}.')
    return {'solved': len(lijst)}


@api('vr.po.nagelopen')
def vr_po_nagelopen(c: Ctx, b: dict) -> dict:
    """{id}: de inkooporder van een gestopte bestelling is in Autotask nagelopen."""
    from .h_voorraad import _bewaar, _lock, _stand, _wie, hist
    _zet_auth(c)
    wie = _wie()['name']
    with _lock:
        st = _stand(True)
        o = _zoek(st, b.get('id'))
        if not o.get('poCheck'):
            raise ApiFout('Dit was al nagelopen.')
        o['poCheck'] = None
        hist(o, 'opgelost', f"inkooporder {o.get('poNumber') or ''} nagelopen in Autotask".replace('  ', ' '), wie)
        _bewaar(st)
    c.L(f'Inkooporder bij {_naam(o)} nagelopen.')
    return {}


def _regel_bij(at, o: dict) -> dict | None:
    """De product-regel op het ticket of project die bij deze bestelling hoort: het onthouden nummer, anders hetzelfde product (niet gefactureerd)."""
    ent, veld, doel = ('TicketCharges', 'ticketID', o.get('ticketId')) if o.get('ticketId') else ('ProjectCharges', 'projectID', o.get('projectId'))
    if not doel or not o.get('charged'):
        return None
    velden = ['id', 'productID', 'unitQuantity', 'unitPrice', 'isBilled']
    if o.get('chargeId'):
        ch = at.query(ent, [{'op': 'eq', 'field': 'id', 'value': int(o['chargeId'])}], velden, 1)
        if ch:
            return ch[0]
    if not o.get('productId'):
        return None
    ch = at.query(ent, [{'op': 'eq', 'field': veld, 'value': int(doel)}, {'op': 'eq', 'field': 'productID', 'value': int(o['productId'])}], velden, 50)
    open_ = [x for x in ch if not x.get('isBilled')]
    return next((x for x in open_ if int(round(float(x.get('unitQuantity') or 0))) == int(o.get('qty') or 0)), open_[0] if open_ else ch[0] if ch else None)


def _regel_aanpassen(at, o: dict, regel: dict, over: int) -> None:
    """Regel op het ticket/project op `over` stuks zetten, of weghalen bij 0."""
    ouder, los, doel = ('Tickets', 'TicketCharges', int(o['ticketId'])) if o.get('ticketId') else ('Projects', 'ProjectCharges', int(o['projectId']))

    def probeer(methode, kind, kaal, body=None):
        try:
            at.req(methode, kind, body)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req(methode, kaal, body)
    if over > 0:
        probeer('PATCH', f'{ouder}/{doel}/Charges', los, {'id': regel['id'], 'unitQuantity': float(over)})
    else:
        probeer('DELETE', f"{ouder}/{doel}/Charges/{regel['id']}", f"{los}/{regel['id']}")
    if o.get('ticketId'):
        from .h_voorraad import _charges_weg
        _charges_weg(doel)


@api('vr.bestelling.stop')
def vr_bestelling_stop(c: Ctx, b: dict) -> dict:
    """{id, kind: geannuleerd | retour | beschadigd, reason (verplicht), qty?, toStock?, reorder?}: een bestelling of een deel ervan stoppen.
    De regel met zijn historie blijft staan.
    - geannuleerd: nog niet binnen. Sales, wie het aanvroeg of wie verantwoordelijk is.
    - retour: was binnen (of beschadigd). Naar de leverancier, of met toStock terug op onze voorraad.
    - beschadigd: kapot aangekomen of kapot gevonden.
    Het product gaat van het ticket of project af, zodat het niet gefactureerd wordt; is dat al gebeurd, dan staat er een afwijking voor een
    creditfactuur. reorder = meteen opnieuw laten bestellen met dezelfde bestemming. {id, undo: true} zet een annulering terug.
    Een inkooporder in Autotask kan de app niet annuleren (die weg is er niet in de koppeling): die blijft als 'nalopen' staan."""
    import uuid
    from . import h_autotask as A
    from .h_voorraad import GESTOPT, LOPEND, _bestelmail, _bewaar, _gefactureerd, _lock, _stand, _wie, factuurregel, hist, is_voorraadbeheer
    _zet_auth(c)
    wie = _wie()['name']
    st0 = _stand(True)
    o = dict(_zoek(st0, b.get('id')))
    mag = is_voorraadbeheer(c.staat) or wie in (o.get('by'), o.get('responsible'))
    if b.get('undo'):
        if o.get('status') != 'geannuleerd':
            raise ApiFout('Alleen een geannuleerde bestelling kan terug op de lijst.')
        if not mag:
            raise ApiFout('Alleen sales of wie het aanvroeg kan het annuleren terugdraaien.')
        with _lock:
            st = _stand(True)
            x = _zoek(st, o['id'])
            x.update(status=x.get('prevStatus') or 'open', stoppedAt=None, stoppedBy=None, stopReason=None, poCheck=None)
            hist(x, 'ongedaan', 'annulering teruggedraaid', wie)
            _bewaar(st)
        c.L(f'Annulering van {_naam(o)} teruggedraaid.')
        return {'status': x['status']}
    soort, reden = str(b.get('kind') or ''), str(b.get('reason') or '').strip()[:300]
    if soort not in GESTOPT:
        raise ApiFout('Kies annuleren, retour of beschadigd.')
    if not reden:
        raise ApiFout('Vul de reden in; die blijft bij de bestelling staan.')
    was = o.get('status')
    if soort == 'geannuleerd':
        if was not in LOPEND:
            raise ApiFout('Deze bestelling is al binnen. Meld hem als retour of beschadigd.' if was == 'binnen' else 'Deze bestelling loopt niet meer.')
        if not mag:
            raise ApiFout('Alleen sales, wie het aanvroeg of wie verantwoordelijk is kan de bestelling annuleren.')
    elif soort == 'retour' and was not in ('binnen', 'beschadigd'):
        raise ApiFout('Retour kan pas als het product binnen is. Is het nog niet binnen, annuleer de bestelling dan.')
    elif soort == 'beschadigd' and was not in ('binnen', 'besteld'):
        raise ApiFout('Beschadigd melden kan alleen bij een bestelling die geleverd is of onderweg is.')
    totaal = max(1, int(o.get('qty') or 1))
    n = max(1, min(totaal, int(b.get('qty') or totaal)))
    terug = bool(b.get('toStock')) and soort == 'retour'
    if terug and was == 'beschadigd':
        raise ApiFout('Een beschadigd product gaat niet terug op voorraad. Stuur het terug naar de leverancier.')
    at = A._at()
    tekst, credit, prijs, regel_over, los = [], False, None, None, False
    waar = f"ticket {o.get('ticketNumber') or o['ticketId']}" if o.get('ticketId') else f"project {o.get('projectName') or o['projectId']}" if o.get('projectId') else ''
    # 1. Autotask eerst: weigert die, dan verandert er aan de bestelling niets
    if waar and o.get('charged') and was != 'beschadigd':
        regel = _regel_bij(at, o)
        if not regel:
            los = True
            tekst.append(f'Het product staat niet (meer) op {waar}; er hoefde daar niets af.')
        elif regel.get('isBilled') or factuurregel({**o, 'chargeId': regel['id']}) in _gefactureerd()[0]:
            credit = True
            tekst.append(f'Het product is al gefactureerd. Maak een creditfactuur in Exact; de regel op {waar} blijft staan.')
        else:
            stuks = int(round(float(regel.get('unitQuantity') or 0)))
            # wat andere bestellingen voor dezelfde regel nog brengen blijft staan (bijv. een dubbel ingevoerde bestelling weghalen)
            blijft = sum(int(x.get('qty') or 0) for x in st0['orders'] if x['id'] != o['id'] and x.get('status') not in GESTOPT and x.get('charged')
                         and str(x.get('productId')) == str(o.get('productId')) and str(x.get('ticketId') or '') == str(o.get('ticketId') or '')
                         and str(x.get('projectId') or '') == str(o.get('projectId') or '') and x.get('chargeId') in (None, '', regel['id']))
            regel_over = max(stuks - n, min(stuks, blijft), 0)
            if regel_over != stuks:
                _regel_aanpassen(at, o, regel, regel_over)
                tekst.append(f'{stuks - regel_over}x van {waar} gehaald, dus niet op de factuur.')
            prijs, los = regel.get('unitPrice'), True
    if was == 'binnen' and o.get('productId'):
        try:
            if terug and o.get('charged'):
                INV.bijboeken(at, int(o['productId']), n, o.get('cost'), f'Retour van {waar}'[:100])
                tekst.append(f'{n}x terug op voorraad.')
            elif not terug and not o.get('charged'):   # lag op de plank en gaat weg
                INV.afboeken(at, int(o['productId']), n, ('Retour naar de leverancier' if soort == 'retour' else 'Beschadigd') + f': {reden}'[:60])
                tekst.append(f'{n}x van de voorraad gehaald.')
        except ApiFout as e:   # het ticket klopt al; de voorraad is met de hand te herstellen
            tekst.append(f'Let op: de voorraad in Autotask is niet bijgewerkt ({str(e)[:120]}). Pas het aantal zelf aan.')
    # 2. de inkooporder
    order = f"Inkooporder {o.get('poNumber') or o.get('poId')}" if (o.get('poNumber') or o.get('poId')) else ''
    nalopen = bool(order) and was == 'besteld'
    lever = o.get('supplier') or 'de leverancier'
    if nalopen:
        tekst.append(f'{order} staat nog in Autotask. {NIET_ANNULEREN}: loop die daar zelf na en regel het met {lever}.')
    elif was == 'besteld':
        tekst.append(f'Zeg de bestelling ook af bij {lever}.' if soort == 'geannuleerd' else f'Regel vervanging of een creditnota met {lever}.')
    elif was in ('binnen', 'beschadigd') and not terug:
        tekst.append(f'Regel de retourzending, vervanging of creditnota met {lever}' + (f' ({order.lower()})' if order else '') + '.')
    # 3. de bestellijst
    nu, afw, vervanging = _nu(), [], None
    with _lock:
        st = _stand(True)
        x = _zoek(st, o['id'])
        if x.get('status') != was:
            raise ApiFout('Een collega heeft deze bestelling net gewijzigd. Vernieuw het scherm en kijk wat er nog moet gebeuren.')
        if n < totaal:   # een deel: eigen regel, de rest loopt gewoon door
            deel = {k: v for k, v in x.items() if k not in ('deviations',)}
            deel.update(id=uuid.uuid4().hex[:10], qty=n, partOf=x.get('partOf') or x['id'])
            x['qty'] = totaal - n
            hist(x, soort, f'{n} van {totaal}: {reden}', wie)
            st['orders'].append(deel)
            x = deel
        x.update(status=soort, prevStatus=was, stoppedAt=nu, stoppedBy=wie, stopReason=reden, poCheck=True if nalopen or x.get('poCheck') else None)
        if los:
            x.update(charged=False, chargeId=None)
        x.pop('chargeError', None)
        hist(x, soort, (f'{n} van {totaal}: ' if n < totaal else '') + reden + (' (terug op voorraad)' if terug else ''), wie)
        if credit:
            afw.append(nieuwe_afwijking(x, 'credit', f'{soort.capitalize()} na facturatie: creditfactuur nodig. {reden}', wie))
        elif soort == 'beschadigd':
            afw.append(nieuwe_afwijking(x, 'beschadigd', f'Beschadigd: {reden}', wie))
        if b.get('reorder') and soort != 'geannuleerd':
            vervanging = {k: x.get(k) for k in ('brand', 'name', 'productId', 'company', 'companyId', 'contactId', 'source', 'wanted', 'responsible', 'responsibleKey',
                                                'price', 'quoteNumber', 'opportunityId', *BESTEMMING) if x.get(k) not in (None, '')}
            vervanging.update(id=uuid.uuid4().hex[:10], at=nu, by=wie, qty=n, status='open', deliver=True, charged=credit, note=f'Vervanging ({soort}): {reden}'[:500])
            if credit:   # de klant heeft al betaald: de vervanging komt niet nog eens op het ticket
                vervanging['chargeId'] = x.get('chargeId')
            elif prijs and not vervanging.get('price') and float(prijs) > 0:
                vervanging['price'] = round(float(prijs), 2)
            hist(vervanging, 'aangevraagd', f'vervanging: {reden}', wie)
            st['orders'].append(vervanging)
        try:
            _bewaar(st)
        except ApiFout as e:
            raise ApiFout(f"De bestellijst kon niet worden bijgewerkt: {str(e)[:160]}" + (f" Dit is al wel gebeurd: {' '.join(tekst)}" if regel_over is not None else '')) from None
        x = dict(x)
    meld_afwijkingen(x, afw)
    _facturatie_bijwerken()
    titel = {'geannuleerd': 'Bestelling geannuleerd', 'retour': 'Retour', 'beschadigd': 'Beschadigd'}[soort]
    _notitie(x, f'{titel}: {_naam(x)}', f"{titel}: {_naam(x)}.\nReden: {reden}.\n" + '\n'.join(tekst) + f"\nDoor {wie or 'een collega'}.", b)
    mail = _bestelmail(c, vervanging) if vervanging else None
    c.L(f"{titel}: {_naam(x)}. Reden: {reden}. {' '.join(tekst)}" + (' Vervanging staat op de bestellijst.' if vervanging else ''))
    return {'id': x['id'], 'status': soort, 'messages': tekst, 'poCheck': nalopen, 'credit': credit, 'reordered': (vervanging or {}).get('id'), 'mail': mail}


def offerteprijzen() -> dict:
    """Voor Facturatie: {'p<id>' | 'q<id>': {quote, price, companyId}}: de afgesproken prijs per stuk van een regel op een ticket of project.
    Alleen als het vaststaat: de bestelling kwam rechtstreeks uit een goedgekeurde offerteregel (quoteLine) en weet zelf welke regel op het
    ticket of project van haar is (chargeId). Nooit op naam of product gokken; een vervanging of los gekoppelde bestelling telt niet mee."""
    from .h_voorraad import GESTOPT, _stand, factuurregel
    uit: dict = {}
    dubbel = set()
    for o in _stand()['orders']:
        regel = factuurregel(o)
        if (not regel or o.get('status') in GESTOPT or o.get('source') not in ('offerte', 'offerteaanvraag') or not o.get('quoteNumber')
                or o.get('quoteLine') in (None, '') or not float(o.get('price') or 0)):
            continue
        x = {'quote': str(o['quoteNumber']), 'price': round(float(o['price']), 2), 'companyId': o.get('companyId')}
        if regel in uit and uit[regel] != x:
            dubbel.add(regel)   # twee offerteregels op dezelfde regel: niet te zeggen welke prijs geldt
        uit[regel] = x
    return {k: v for k, v in uit.items() if k not in dubbel}


def nog_niet_geleverd(charges: list, pcharges: list, orders: list | None = None) -> dict:
    """Voor Facturatie: {'p<id>' | 'q<id>': {reason, expected, orderIds}} van producten die op een bestelling wachten. Alleen regels die echt bij
    een bestelling horen: uit de voorraad op een ticket gezet, of een bestelling van voor deze versie (zonder `deliver`), wacht nooit."""
    from .h_voorraad import GESTOPT, LOPEND, _dag_nl, _stand, te_leveren, verwacht
    if orders is None:
        st = _stand()
        if getattr(st, 'fout', ''):   # niet te lezen is niet hetzelfde als 'er loopt niets': Facturatie meldt het dan
            raise ApiFout(f'De bestellijst kon niet worden gelezen: {st.fout[:200]}')
        orders = st['orders']
    uit: dict = {}
    for lijst, veld, doel, pre in ((charges, 'ticketID', 'ticketId', 'p'), (pcharges, 'projectID', 'projectId', 'q')):
        per = {str(x['id']): x for x in lijst}
        mijn = [o for o in orders if o.get(doel) and o.get('charged') and (doel == 'ticketId' or not o.get('ticketId'))]
        bezet = {str(o['chargeId']) for o in mijn if o.get('chargeId') and str(o['chargeId']) in per}
        for o in mijn:
            s = o.get('status')
            if s in GESTOPT:
                reden = f'bestelling is {s}: haal het product van het {"ticket" if pre == "p" else "project"}'
            elif not o.get('deliver'):
                continue
            elif s in LOPEND:
                reden = 'nog niet binnen' + (f", verwacht {_dag_nl(verwacht(o))}" if verwacht(o) else '')
            elif te_leveren(o):
                reden = 'binnen, nog niet geleverd aan de klant'
            else:
                continue
            x = per.get(str(o.get('chargeId') or ''))
            if not x and o.get('productId'):   # regel niet onthouden (bijv. vaste prijs-ticket): hetzelfde product op hetzelfde ticket
                kand = [y for y in lijst if str(y.get(veld)) == str(o[doel]) and str(y.get('productID')) == str(o['productId']) and str(y['id']) not in bezet]
                x = next((y for y in kand if int(float(y.get('unitQuantity') or 0)) == int(o.get('qty') or 0)), kand[0] if kand else None)
            if not x:
                continue
            w = uit.setdefault(f"{pre}{x['id']}", {'reason': '', 'orderIds': [], 'expected': ''})
            if reden not in w['reason']:
                w['reason'] = '; '.join(r for r in (w['reason'], reden) if r)
            w['orderIds'].append(o['id'])
    return uit
