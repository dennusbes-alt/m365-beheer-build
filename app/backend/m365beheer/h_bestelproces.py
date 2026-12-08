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
    from .h_voorraad import _stand, _vorm_order, producten
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    try:
        ch = at.query('ProjectCharges', [{'op': 'eq', 'field': 'projectID', 'value': pid}],
                      ['id', 'name', 'description', 'productID', 'unitQuantity', 'unitPrice', 'datePurchased', 'isBillableToCompany', 'isBilled'], 300)
    except ApiFout as e:
        log.info('ProjectCharges ophalen: %s', e)
        ch = []
    st = _stand()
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
                           'billed': bool(x.get('isBilled')), **k}
    return {'charges': [vorm(x, task=str(x.get('description') or '').removeprefix('Taak: ') if str(x.get('description') or '').startswith('Taak: ') else '') for x in ch]
            + [vorm(x, task='', ticketId=x.get('ticketID'), ticketNumber=tickets.get(x.get('ticketID'), '')) for x in tch],
            'orders': orders, 'opportunityId': kans, 'deliveryTicket': lever,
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
    ch = at.query('ProjectCharges', [{'op': 'eq', 'field': 'id', 'value': cid}], ['id', 'productID', 'unitQuantity', 'isBilled'], 1)
    if not ch:
        raise ApiFout('Niet gevonden op het project.')
    if ch[0].get('isBilled'):
        raise ApiFout('Dit product is al gefactureerd en kan niet meer van het project.')
    try:
        at.req('DELETE', f'Projects/{pid}/Charges/{cid}')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('DELETE', f'ProjectCharges/{cid}')
    if ch[0].get('productID'):
        INV.bijboeken(at, int(ch[0]['productID']), int(round(float(ch[0].get('unitQuantity') or 0))), reden=f'Terug van project {pid}')
    c.L('Product van het project gehaald en terug op voorraad.')
    return {}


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
        t = _ticket_info(at, int(b['ticketId']))
        nieuw = {'ticketId': t['id'], 'ticketNumber': t['number'], 'ticketTitle': t['title'], 'company': t['company']}
    elif soort == 'project':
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
        if o.get('status') == 'binnen':
            raise ApiFout('Deze bestelling is al binnen en uitgeleverd; koppel het product zo nodig direct op het ticket of project.')
        let_op = 'Het product stond al op de vorige bestemming; haal het daar zo nodig weg.' if o.get('charged') else ''
        for k in BESTEMMING:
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
    geleverd, lever_fout = [], []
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
                    ticket_product(at, int(ticket['id']), p, aantal, prijs)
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
                 'opportunityId': int(kans) if kans else None, 'source': 'offerte', 'status': 'open', 'charged': False}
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
        if gezet:
            _bewaar(st)
    if gezet:
        c.L(f"Offerte {nummer}: {len(gezet)} product(en) op de bestellijst in Voorraad.")
    return {'ordered': len(gezet), 'already': al, 'fromStock': geleverd, 'stockErrors': lever_fout}
