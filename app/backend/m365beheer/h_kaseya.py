"""Kaseya-producten (Kaseya 365 User, losse Datto RMM / EDR, SaaS Alerts, BullPhish ID, RocketCyber SOC, ...): wat Justdata bij
Kaseya afneemt, met inkoopprijs, en in welke pakketten het zit. Kaseya heeft geen openbare API voor prijzen/facturen: de directie
beheert de lijst in de app (Instellingen > Kaseya-producten; gedeeld 'kaseya-producten').

- Per product: naam, eenheid (gebruiker / server / apparaat / organisatie), inkoop en verkoop per maand, wat erin zit, en in welke
  pakketten (Basis / Extra Veilig / Extra Veilig++) het valt. Voorstel (`VOORSTEL`) afgeleid van wat de pakketten nu aanbieden
  (h_prijzen.INBEGREPEN): Basis = Kaseya 365 User; Extra Veilig(++) = Kaseya 365 User + de extra producten.
- Elk product is een Autotask-dienst 'Kaseya - <naam>' (unitCost = inkoop, unitPrice = verkoop): los op een contract te zetten
  (Time & Materials / losse diensten, bijv. alleen Datto RMM + EDR), en onder de Service Bundle van de pakketten waar het in zit
  (`pakketten_bijwerken`), zodat de inkoop per pakket zichtbaar is.
- Samenstellen: `kosten(level, users, servers)` = Kaseya-inkoop per maand van het pakket (marge in de samensteller).
- Kaseya-factuur inlezen (`ks.factuur`): de Excel-export van de factuur (XML Spreadsheet 2003, werkblad 'Details'). Regels
  'Invoice' = wat Justdata betaalt (product, aantal, tarief, totaal); regels 'Usage' = verbruik per klant (License Usage).
  Daaruit: productenlijst + inkoopprijs (tarief per eenheid) automatisch bijgewerkt, eigen kosten van Justdata (MSP Enablement,
  support) apart, en kosten per klant (verbruik x tarief van hetzelfde product, anders het gemiddelde tarief van de categorie).
  Alleen de samenvatting wordt gedeeld bewaard ('kaseya-factuur'), niet het bestand.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
EENHEDEN = {'gebruiker': 'per gebruiker', 'server': 'per server', 'apparaat': 'per apparaat', 'organisatie': 'per organisatie'}
PAKKETTEN = {'none': 'Basis', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++'}
VOORSTEL = [
    {'name': 'Kaseya 365 User', 'unit': 'gebruiker', 'packages': ['none', 'extra', 'extraPlus'],
     'includes': 'Datto RMM (monitoring, updates, remote ondersteuning), Datto AV, Datto EDR, ransomware detection'},
    {'name': 'SaaS Alerts', 'unit': 'gebruiker', 'packages': ['extra', 'extraPlus'], 'includes': 'Bewaking Microsoft 365-accounts (verdachte aanmeldingen)'},
    {'name': 'BullPhish ID', 'unit': 'gebruiker', 'packages': ['extra', 'extraPlus'], 'includes': 'Security awareness training en phishingsimulaties'},
    {'name': 'Datto EDR server', 'unit': 'server', 'packages': ['extra', 'extraPlus'], 'includes': 'Endpoint Detection and Response op servers'},
    {'name': 'VulScan', 'unit': 'organisatie', 'packages': ['extra', 'extraPlus'], 'includes': 'Vulnerability scanner'},
    {'name': 'RocketCyber Managed SOC', 'unit': 'gebruiker', 'packages': ['extraPlus'], 'includes': 'Managed SOC (gebruikers en servers)'},
    {'name': 'Passly', 'unit': 'gebruiker', 'packages': ['extraPlus'], 'includes': 'Password manager'},
    {'name': 'Datto RMM', 'unit': 'apparaat', 'packages': [], 'includes': 'Los: monitoring en beheer per apparaat (klanten zonder pakket)'},
    {'name': 'Datto EDR', 'unit': 'apparaat', 'packages': [], 'includes': 'Los: Endpoint Detection and Response per apparaat (klanten zonder pakket)'},
]


def producten(vers: bool = False) -> list[dict]:
    w = GEDEELD.lees_raw('kaseya-producten', 0 if vers else 120)
    try:
        lijst = json.loads(w) if w else None
    except ValueError:
        lijst = None
    if lijst is None:   # nog niet ingericht: het voorstel (nog zonder prijzen en zonder Autotask-dienst)
        return [{**p, 'id': f'v{i}', 'cost': None, 'price': None, 'serviceId': None, 'suggested': True} for i, p in enumerate(VOORSTEL)]
    return lijst


def dienstnaam(p: dict) -> str:
    return f"Kaseya - {p['name']}"[:150]


def service_ids() -> dict:
    """{serviceId: product} van de Kaseya-producten met een Autotask-dienst."""
    return {int(p['serviceId']): p for p in producten() if p.get('serviceId')}


def kosten(level: str, users: int, servers: int) -> dict:
    """Kaseya-inkoop per maand van een pakket: {total, lines: [{name, qty, cost, amount}], missing: [namen zonder inkoopprijs]}."""
    lines, missing = [], []
    for p in producten():
        if level not in (p.get('packages') or []):
            continue
        qty = {'gebruiker': users, 'server': servers, 'organisatie': 1, 'apparaat': users}.get(p.get('unit'), users)
        if not qty:
            continue
        if p.get('cost') in (None, ''):
            missing.append(p['name'])
            continue
        lines.append({'name': p['name'], 'qty': qty, 'cost': float(p['cost']), 'amount': round(float(p['cost']) * qty, 2)})
    return {'total': round(sum(x['amount'] for x in lines), 2), 'lines': lines, 'missing': missing}


@api('ks.lijst')
def ks_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    lijst = producten()
    return {'products': lijst, 'units': EENHEDEN, 'packages': PAKKETTEN, 'suggested': any(p.get('suggested') for p in lijst), 'canEdit': is_directie(c.staat)}


@api('ks.opslaan')
def ks_opslaan(c: Ctx, b: dict) -> dict:
    """{products: [...]}: lijst opslaan (directie). Elk product krijgt/houdt een Autotask-dienst 'Kaseya - naam' met inkoop en verkoop."""
    from . import h_autotask as A
    from .h_prijzen import _dienst
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Kaseya-producten beheren doet de directie.')
    at = A._at()
    uit, fouten, cache = [], [], {}
    for x in b.get('products') or []:
        naam = str(x.get('name') or '').strip()
        if len(naam) < 2:
            continue
        p = {'id': x.get('id') if x.get('id') and not str(x.get('id')).startswith('v') else uuid.uuid4().hex[:8], 'name': naam[:100],
             'unit': x.get('unit') if x.get('unit') in EENHEDEN else 'gebruiker', 'packages': [k for k in (x.get('packages') or []) if k in PAKKETTEN],
             'includes': str(x.get('includes') or '')[:400], 'cost': _getal(x.get('cost')), 'price': _getal(x.get('price')), 'serviceId': x.get('serviceId')}
        try:
            if not p['serviceId']:
                p['serviceId'] = _dienst(at, {'name': dienstnaam(p), 'price': p['price'] or 0, 'unit': p['unit']}, cache)
            body = {'id': int(p['serviceId']), 'name': dienstnaam(p)}
            if p['cost'] is not None:
                body['unitCost'] = p['cost']
            if p['price'] is not None:
                body['unitPrice'] = p['price']
            at.req('PATCH', 'Services', body)
        except ApiFout as e:
            fouten.append(f'{naam}: {str(e)[:120]}')
        uit.append(p)
    with _lock:
        GEDEELD.schrijf_raw('kaseya-producten', json.dumps(uit, separators=(',', ':')))
    c.L(f'Kaseya-producten opgeslagen ({len(uit)}).')
    return {'products': uit, 'errors': fouten}


def _getal(w):
    try:
        return None if w in (None, '') else round(float(str(w).replace(',', '.')), 4)
    except ValueError:
        return None


def pakketten_bijwerken(at) -> dict:
    """Kaseya-diensten onder de Service Bundles van de pakketten waar ze in zitten (ServiceBundleServices)."""
    from .h_contracten import _post_kind
    from .h_prijzen import pakketten
    bundels = {x['level']: x['id'] for x in pakketten(at) if x.get('level')}
    n, fouten = 0, []
    for level, bid in bundels.items():
        try:
            al = {x.get('serviceID') for x in at.query('ServiceBundleServices', [{'op': 'eq', 'field': 'serviceBundleID', 'value': bid}], ['serviceID'], 200)}
        except ApiFout:
            al = set()
        for p in producten():
            if level in (p.get('packages') or []) and p.get('serviceId') and int(p['serviceId']) not in al:
                try:
                    _post_kind(at, 'ServiceBundles', bid, 'Services', 'ServiceBundleServices', {'serviceBundleID': bid, 'serviceID': int(p['serviceId'])})
                    n += 1
                except ApiFout as e:
                    fouten.append(f"{PAKKETTEN[level]} / {p['name']}: {str(e)[:100]}")
    return {'added': n, 'errors': fouten}


@api('ks.pakketten')
def ks_pakketten(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Dit doet de directie.')
    r = pakketten_bijwerken(A._at())
    c.L(f"Kaseya-diensten onder de pakketten gezet: {r['added']} toegevoegd.")
    return r


@api('ks.contract')
def ks_contract(c: Ctx, b: dict) -> dict:
    """{contractId, productId, qty}: Kaseya-product los op een contract (of aantal +/-), directie."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Contracten aanpassen doet de directie.')
    p = next((x for x in producten() if x['id'] == b.get('productId')), None)
    if not p or not p.get('serviceId'):
        raise ApiFout('Dit Kaseya-product heeft nog geen Autotask-dienst; sla de Kaseya-producten eerst op (Instellingen).')
    qty = int(b.get('qty') or 0)
    if not qty:
        raise ApiFout('Vul het aantal in.')
    wat = contract_aanpassen(A._at(), int(b['contractId']), 'service', int(p['serviceId']), qty)
    c.L(f"Kaseya {p['name']} {'+' if qty > 0 else ''}{qty} op het contract ({wat}).")
    return {'result': wat}


def is_pakketonderdeel(naam: str) -> bool:
    """Diensten die alleen onderdeel van een pakket zijn (bijv. 'Basis pakket - per gebruiker'): niet los kiezen."""
    return bool(re.match(r'^\s*(basis pakket|extra veilig(\+\+)?)\s*-\s*per\b', str(naam or ''), re.I))



# ---------------------------------------------------------------- Kaseya-factuur (Excel-export) inlezen
INTERN = re.compile(r'msp enablement|services, education|support', re.I)   # eigen kosten van Justdata, niet door te belasten
_NS = '{urn:schemas-microsoft-com:office:spreadsheet}'


def _getal_tekst(w) -> float:
    try:
        return float(str(w or '').strip().replace(',', '') or 0)
    except ValueError:
        return 0.0


def factuur_regels(tekst: str) -> list[dict]:
    """Regels van het werkblad 'Details' (of het eerste werkblad met een kolom 'Product Item'). Tolerant voor losse '&'."""
    import xml.etree.ElementTree as ET
    tekst = re.sub(r'&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', '&amp;', tekst)
    try:
        root = ET.fromstring(tekst.encode('utf-8'))
    except ET.ParseError as e:
        raise ApiFout(f'Dit is geen Kaseya-factuur in Excel-formaat (XML Spreadsheet): {e}') from e
    bladen = list(root.iter(_NS + 'Worksheet'))
    bladen.sort(key=lambda w: w.get(_NS + 'Name') != 'Details')
    for ws in bladen:
        rijen = []
        for r in ws.iter(_NS + 'Row'):
            rij = []
            for c in r.findall(_NS + 'Cell'):
                idx = c.get(_NS + 'Index')
                if idx:
                    while len(rij) < int(idx) - 1:
                        rij.append('')
                d = c.find(_NS + 'Data')
                rij.append(re.sub(r'\s+', ' ', (d.text or '')).strip() if d is not None else '')
            rijen.append(rij)
        if rijen and 'Product Item' in rijen[0]:
            kop = rijen[0]
            return [dict(zip(kop, r + [''] * (len(kop) - len(r)))) for r in rijen[1:] if any(r)]
    raise ApiFout("In dit bestand staat geen werkblad met de kolom 'Product Item' (Kaseya-factuur, tabblad Details).")


def _eenheid(naam: str, cat: str) -> str:
    n = f'{naam} {cat}'.lower()
    if re.search(r'endpoint|device|apparaat|mdm|agent|backup.*license|bcdr|retention', n):
        return 'apparaat'
    if re.search(r'user|gebruiker|siem|saas|graphus|bullphish|passly', n):
        return 'gebruiker'
    return 'organisatie'


def factuur_samenvatting(regels: list[dict]) -> dict:
    """Producten (wat Justdata betaalt) en kosten per klant (verbruik x tarief)."""
    prod: dict = {}
    for d in regels:
        if d.get('Data Type') != 'Invoice' or not d.get('Product Item'):
            continue
        p = prod.setdefault(d['Product Item'], {'item': d['Product Item'], 'category': d.get('Category') or '', 'qty': 0.0, 'total': 0.0,
                                                'billing': set(), 'renewal': ''})
        p['qty'] += _getal_tekst(d.get('Billed Quantity'))
        p['total'] += _getal_tekst(d.get('Total (Pre-Tax)') or d.get('Monthly Fee'))
        if d.get('Billing Frequency'):
            p['billing'].add(d['Billing Frequency'])
        p['renewal'] = max(p['renewal'], d.get('Commitment Renewal Date') or '')
    for p in prod.values():
        p['rate'] = round(p['total'] / p['qty'], 4) if p['qty'] else 0.0
        p['billing'] = ', '.join(sorted(p['billing']))
        p['internal'] = bool(INTERN.search(p['category']))
        p['usage'] = 'ONE-TIME' in p['billing'] and 'MONTHLY' not in p['billing']   # verbruik (bijv. opslag per GB)
        p['qty'], p['total'] = round(p['qty'], 2), round(p['total'], 2)
    # gemiddeld tarief per categorie (maandelijkse, betaalde regels)
    per_cat: dict = {}
    for p in prod.values():
        if not p['usage'] and p['total'] > 0:
            c = per_cat.setdefault(p['category'], [0.0, 0.0])
            c[0] += p['total']
            c[1] += p['qty']
    klanten: dict = {}
    for d in regels:
        org = d.get('Organization (Client) Name') or ''
        if d.get('Data Type') != 'Usage' or not org:
            continue
        n = _getal_tekst(d.get('License Usage'))
        if not n:
            continue
        item = d.get('Product Item') or ''
        p = prod.get(item)
        if p and p['rate'] > 0:   # eigen tarief van dit product
            tarief = p['rate']
        else:
            c = per_cat.get(d.get('Category') or '')
            tarief = round(c[0] / c[1], 4) if c and c[1] else (p['rate'] if p else 0.0)
        k = klanten.setdefault(org, {'org': org, 'total': 0.0, 'items': {}})
        x = k['items'].setdefault(item, {'item': item, 'category': d.get('Category') or '', 'usage': 0.0, 'rate': tarief})
        x['usage'] += n
    for d in regels:   # factuurregels die al aan een klant gekoppeld zijn (bijv. een BCDR-toestel): het bedrag zelf
        org = d.get('Organization (Client) Name') or ''
        if d.get('Data Type') != 'Invoice' or not org or not d.get('Product Item'):
            continue
        k = klanten.setdefault(org, {'org': org, 'total': 0.0, 'items': {}})
        x = k['items'].setdefault(d['Product Item'] + ' ', {'item': d['Product Item'], 'category': d.get('Category') or '', 'usage': 0.0, 'rate': 0.0, 'fixed': 0.0})
        x['usage'] += _getal_tekst(d.get('Billed Quantity'))
        x['fixed'] = x.get('fixed', 0.0) + _getal_tekst(d.get('Total (Pre-Tax)'))
        x['rate'] = round(x['fixed'] / x['usage'], 4) if x['usage'] else 0.0
    for k in klanten.values():
        for x in k['items'].values():
            x['amount'] = round(x['fixed'], 2) if x.get('fixed') else round(x['usage'] * x['rate'], 2)
        k['items'] = sorted(k['items'].values(), key=lambda x: -x['amount'])
        k['total'] = round(sum(x['amount'] for x in k['items']), 2)
    eerste = next((d for d in regels if d.get('Invoice Number')), {})
    lijst = sorted(prod.values(), key=lambda p: (p['internal'], -p['total']))
    return {'invoice': eerste.get('Invoice Number') or '', 'date': eerste.get('Date') or '', 'period': f"{eerste.get('Service Period Start Date') or ''} - {eerste.get('Service Period End Date') or ''}",
            'total': round(sum(p['total'] for p in lijst), 2), 'internal': round(sum(p['total'] for p in lijst if p['internal']), 2),
            'products': lijst, 'customers': sorted(klanten.values(), key=lambda k: -k['total'])}


@api('ks.factuur')
def ks_factuur(c: Ctx, b: dict) -> dict:
    """{name, data (tekst van het .xls-bestand)}: Kaseya-factuur inlezen (directie). Werkt de productenlijst en inkoopprijzen bij
    (ook de Autotask-diensten 'Kaseya - naam') en bewaart de samenvatting met de kosten per klant."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('De Kaseya-factuur inlezen doet de directie.')
    sam = factuur_samenvatting(factuur_regels(str(b.get('data') or '')))
    if not sam['products']:
        raise ApiFout('Geen factuurregels gevonden in dit bestand.')
    with _lock:
        oud = producten(True)
        handmatig = [p for p in oud if not p.get('suggested')]
        per_naam = {}
        for p in handmatig:
            for n in [p['name']] + list(p.get('invoiceItems') or []):
                per_naam[n.lower()] = p
        nieuw, bijgewerkt, toegevoegd = [], 0, 0
        gezien = set()
        for x in sam['products']:
            if x['internal'] or x['usage']:
                continue
            p = per_naam.get(x['item'].lower())
            if p is None:
                p = {'id': uuid.uuid4().hex[:8], 'name': x['item'][:100], 'unit': _eenheid(x['item'], x['category']), 'includes': x['category'],
                     'packages': ['none', 'extra', 'extraPlus'] if x['item'].strip().lower() == 'kaseya 365 user' else [], 'price': None, 'serviceId': None}
                toegevoegd += 1
            else:
                bijgewerkt += 1
            p.update(cost=round(x['rate'], 4), category=x['category'], invoiceQty=x['qty'], invoiceTotal=x['total'], billing=x['billing'], renewal=x['renewal'],
                     invoiceItems=sorted(set(p.get('invoiceItems') or []) | {x['item']}), onInvoice=True)
            if id(p) not in gezien:
                gezien.add(id(p))
                nieuw.append(p)
        for p in handmatig:   # niet op deze factuur: blijven staan (bijv. los verkocht), gemarkeerd
            if id(p) not in gezien:
                nieuw.append({**p, 'onInvoice': False})
        GEDEELD.schrijf_raw('kaseya-producten', json.dumps(nieuw, separators=(',', ':')))
        GEDEELD.schrijf_raw('kaseya-factuur', json.dumps({**sam, 'file': str(b.get('name') or '')[:120]}, separators=(',', ':')))
    fouten = []
    try:   # inkoopprijs in de bestaande Autotask-diensten
        at = A._at()
        for p in nieuw:
            if p.get('serviceId') and p.get('onInvoice'):
                try:
                    at.req('PATCH', 'Services', {'id': int(p['serviceId']), 'unitCost': p['cost']})
                except ApiFout as e:
                    fouten.append(f"{p['name']}: {str(e)[:100]}")
    except ApiFout as e:
        fouten.append(str(e)[:120])
    c.L(f"Kaseya-factuur {sam['invoice']} ingelezen: {bijgewerkt} product(en) bijgewerkt, {toegevoegd} nieuw; {len(sam['customers'])} klant(en) met verbruik.")
    return {'updated': bijgewerkt, 'added': toegevoegd, 'summary': sam, 'errors': fouten}


_BEDRIJVEN: dict = {}


@api('ks.klanten')
def ks_klanten(c: Ctx, b: dict) -> dict:
    """Kosten per klant uit de laatst ingelezen Kaseya-factuur, met het Autotask-bedrijf (op naam)."""
    import time as _t
    from . import h_autotask as A
    from .h_rmm import zelfde_naam
    _zet_auth(c)
    w = GEDEELD.lees_raw('kaseya-factuur', 120)
    sam = json.loads(w) if w else None
    if not sam:
        return {'summary': None}
    if not (_BEDRIJVEN.get('at') and _t.time() - _BEDRIJVEN['at'] < 3600):
        try:
            _BEDRIJVEN.update(at=_t.time(), lijst=A._at().query('Companies', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'companyName'], 5000, 5000))
        except ApiFout:
            _BEDRIJVEN.update(at=_t.time(), lijst=[])
    bedr = _BEDRIJVEN['lijst']
    for k in sam['customers']:
        m = [x for x in bedr if (x.get('companyName') or '').lower() == k['org'].lower()] or [x for x in bedr if zelfde_naam(k['org'], x.get('companyName') or '')]
        k['company'] = {'id': m[0]['id'], 'name': m[0].get('companyName') or ''} if len(m) == 1 else None
    return {'summary': sam, 'canEdit': is_directie(c.staat)}
