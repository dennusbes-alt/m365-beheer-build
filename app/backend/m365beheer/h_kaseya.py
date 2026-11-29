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
