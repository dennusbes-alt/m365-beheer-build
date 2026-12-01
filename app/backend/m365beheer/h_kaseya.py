"""Losse Kaseya-diensten: wat een klant zonder pakket (of naast het pakket) los kan afnemen. Vaste lijst (keuze Justdata):
Datto RMM (losse agent), Datto EDR (antivirus en EDR), Inky (e-mailbeveiliging) en Alleen back-up (Microsoft 365 / SaaS of endpoint).
In de pakketten Basis / Extra Veilig / Extra Veilig++ zit Kaseya al (Kaseya 365); daar hoort deze lijst niet bij.

- Instellingen > Kaseya (directie): per dienst inkoop en verkoop per eenheid per maand; opslaan maakt/werkt de Autotask-dienst bij
  (vaste naam, unitCost/unitPrice). Gedeeld 'kaseya-los' {key: {cost, price, serviceId}}.
- Bedrijfsvenster > Contracten > 'Kaseya-diensten' (`ks.contract`): aanvinken welke diensten de klant krijgt, aantal per dienst.
  Het aantal wordt voorgesteld uit de andere koppelingen (`ks.telling`): Datto RMM-apparaten van de site, Datto EDR-agents van de
  locatie, Datto SaaS Protection-gebruikers en Datto Endpoint/BCDR-agents uit het back-upoverzicht, en voor Inky de Microsoft-
  postvaklicenties van de klant in Pax8. Op het contract = verschil met wat er nu staat. Zonder contract eerst Time & Materials.
- Kaseya-factuur inlezen (`ks.factuur`) blijft in de backend bestaan, maar staat niet meer in de interface.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from .clients import Draden as ThreadPoolExecutor

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
EENHEDEN = {'gebruiker': 'per gebruiker', 'server': 'per server', 'apparaat': 'per apparaat', 'organisatie': 'per organisatie'}
PAKKETTEN = {'none': 'Basis', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++'}
# De losse diensten; 'group' bundelt de twee back-upsoorten tot een keuze in de interface
LOS = [
    {'key': 'rmm', 'name': 'Datto RMM - losse agent', 'unit': 'apparaat', 'group': 'Datto RMM',
     'includes': 'Monitoring, updates (patchbeheer) en remote ondersteuning per apparaat', 'source': 'Datto RMM: apparaten van de site'},
    {'key': 'edr', 'name': 'Datto EDR - antivirus en EDR', 'unit': 'apparaat', 'group': 'Datto EDR',
     'includes': 'Datto AV en Endpoint Detection and Response per apparaat', 'source': 'Datto EDR: agents van de locatie'},
    {'key': 'inky', 'name': 'Inky - e-mailbeveiliging', 'unit': 'gebruiker', 'group': 'Inky',
     'includes': 'Phishing- en e-mailbeveiliging per postvak', 'source': 'Pax8: Microsoft-licenties met postvak'},
    {'key': 'backup-saas', 'name': 'Alleen back-up - Microsoft 365 (SaaS)', 'unit': 'gebruiker', 'group': 'Alleen back-up',
     'includes': 'Back-up van Exchange, OneDrive, SharePoint en Teams per gebruiker (Datto SaaS Protection)', 'source': 'Datto SaaS Protection: gebruikers'},
    {'key': 'backup-endpoint', 'name': 'Alleen back-up - endpoint', 'unit': 'apparaat', 'group': 'Alleen back-up',
     'includes': 'Back-up van een computer of server (Datto Endpoint Backup / BCDR)', 'source': 'Datto Endpoint Backup / BCDR: agents'},
]
_POSTVAK = re.compile(r'business (basic|standard|premium)|office 365 e[135]|microsoft 365 e[35]|microsoft 365 f[13]|exchange online|\bf3\b|\be3\b|\be5\b', re.I)


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('kaseya-los', 0 if vers else 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def producten(vers: bool = False) -> list[dict]:
    """De losse diensten met prijzen en Autotask-dienst. 'packages' is altijd leeg (pakketten hebben Kaseya 365 zelf)."""
    st = _stand(vers)
    return [{**p, 'id': p['key'], 'packages': [], 'cost': (st.get(p['key']) or {}).get('cost'), 'price': (st.get(p['key']) or {}).get('price'),
             'serviceId': (st.get(p['key']) or {}).get('serviceId')} for p in LOS]


def dienstnaam(p: dict) -> str:
    return p['name'][:150]


def service_ids() -> dict:
    """{serviceId: product} van de losse Kaseya-diensten met een Autotask-dienst."""
    return {int(p['serviceId']): p for p in producten() if p.get('serviceId')}


def kosten(level: str, users: int, servers: int) -> dict:
    """Pakketten bevatten geen losse Kaseya-diensten: geen aparte Kaseya-inkoop in de samensteller."""
    return {'total': 0, 'lines': [], 'missing': []}


@api('ks.lijst')
def ks_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'products': producten(), 'units': EENHEDEN, 'canEdit': is_directie(c.staat)}


@api('ks.opslaan')
def ks_opslaan(c: Ctx, b: dict) -> dict:
    """{products: [{id, cost, price}]}: prijzen opslaan (directie); per dienst de Autotask-dienst aanmaken of bijwerken."""
    from . import h_autotask as A
    from .h_prijzen import _dienst
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Kaseya-diensten beheren doet de directie.')
    at = A._at()
    invoer = {str(x.get('id')): x for x in b.get('products') or []}
    with _lock:
        st = _stand(True)
        fouten, cache = [], {}
        for p in LOS:
            x = invoer.get(p['key'])
            if x is None:
                continue
            r = st.setdefault(p['key'], {})
            r['cost'], r['price'] = _getal(x.get('cost')), _getal(x.get('price'))
            try:
                if not r.get('serviceId'):
                    bestaand = at.query('Services', [{'op': 'eq', 'field': 'name', 'value': dienstnaam(p)}], ['id'], 1)
                    r['serviceId'] = bestaand[0]['id'] if bestaand else _dienst(at, {'name': dienstnaam(p), 'price': r['price'] or 0, 'unit': p['unit']}, cache)
                body = {'id': int(r['serviceId']), 'name': dienstnaam(p), 'isActive': True}
                if r['cost'] is not None:
                    body['unitCost'] = r['cost']
                if r['price'] is not None:
                    body['unitPrice'] = r['price']
                at.req('PATCH', 'Services', body)
            except ApiFout as e:
                fouten.append(f"{p['name']}: {str(e)[:120]}")
        GEDEELD.schrijf_raw('kaseya-los', json.dumps(st, separators=(',', ':')))
    c.L('Losse Kaseya-diensten opgeslagen.')
    return {'products': producten(), 'errors': fouten}


def _getal(w):
    try:
        return None if w in (None, '') else round(float(str(w).replace(',', '.')), 4)
    except ValueError:
        return None


def pakketten_bijwerken(at) -> dict:
    """Niet meer van toepassing: losse Kaseya-diensten horen niet onder de pakketten."""
    return {'added': 0, 'errors': []}


@api('ks.pakketten')
def ks_pakketten(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return pakketten_bijwerken(None)


# ---------------------------------------------------------------- aantallen per klant uit de andere koppelingen
def _tel_rmm(cid: int, naam: str) -> dict:
    from . import h_rmm
    from .h_rmm import zelfde_naam
    if not h_rmm._sleutels():
        return {'qty': None, 'note': 'Datto RMM niet gekoppeld'}
    sites = h_rmm._sites()
    hun = set()
    for uid, s in sites.items():
        at_id = s.get('autotaskCompanyId', s.get('psaCompanyId'))
        if (at_id not in (None, '') and str(at_id) == str(cid)) or (at_id in (None, '') and zelfde_naam(s.get('name') or '', naam)):
            hun.add(uid)
    if not hun:
        return {'qty': None, 'note': 'geen Datto RMM-site bij deze klant gevonden'}
    n = sum(1 for d in h_rmm._apparaten() if d.get('siteUid') in hun)
    return {'qty': n, 'note': f"{n} apparaat/apparaten in Datto RMM ({', '.join(sorted(str(sites[u].get('name') or '') for u in hun))})"}


def _tel_edr(naam: str) -> dict:
    from . import h_edr
    from .h_rmm import zelfde_naam
    if not h_edr._sleutels():
        return {'qty': None, 'note': 'Datto EDR niet gekoppeld'}
    loc, rmm = h_edr._locaties(), h_edr._rmm_kaart()
    n = sum(1 for g in h_edr._agents() if g.get('active') and zelfde_naam(h_edr._klant(g, rmm.get(h_edr._host(g.get('hostname'))), loc), naam))
    return {'qty': n or None, 'note': f'{n} actieve agent(s) in Datto EDR' if n else 'geen EDR-agents bij deze klant gevonden'}


def _tel_backup(c: Ctx, naam: str) -> tuple[dict, dict]:
    from . import h_backup
    from .h_rmm import zelfde_naam
    st = h_backup.bk_overzicht(c, {})
    if not st.get('configured'):
        leeg = {'qty': None, 'note': 'back-up niet gekoppeld'}
        return leeg, leeg
    items = [it for k in st.get('customers') or [] if zelfde_naam(k.get('name') or '', naam) for it in k.get('items') or []]
    if st.get('busy') and not items:
        bezig = {'qty': None, 'note': 'back-upoverzicht wordt nog opgehaald; probeer het zo opnieuw'}
        return bezig, bezig
    ep = [it for it in items if it.get('source') == 'Datto Endpoint Backup' or (it.get('source') == 'Datto BCDR' and it.get('kind') == 'Agent')]
    eind = {'qty': len(ep) or None, 'note': f'{len(ep)} agent(s) in Datto Endpoint Backup / BCDR' if ep else 'geen endpoint-back-up bij deze klant gevonden'}
    sids = sorted({str(it['saasId']) for it in items if it.get('saasId')})
    gebruikers = 0
    for sid in sids:
        try:
            gebruikers += (h_backup.bk_saas_seats(c, {'id': sid}).get('perType') or {}).get('Gebruiker', 0)
        except ApiFout as e:
            log.info('Kaseya-telling SaaS %s: %s', sid, e)
    saas = {'qty': gebruikers or None,
            'note': f'{gebruikers} gebruiker(s) in Datto SaaS Protection' if gebruikers else ('SaaS Protection gevonden, maar geen gebruikers geteld' if sids else 'geen SaaS-back-up bij deze klant gevonden')}
    return saas, eind


def _tel_inky(cid: int, naam: str) -> dict:
    from . import h_pax8
    if not h_pax8._sleutels():
        return {'qty': None, 'note': 'Pax8 niet gekoppeld'}
    pb = h_pax8.pax8_bedrijf(cid, naam)
    if not pb:
        return {'qty': None, 'note': 'klant niet gevonden in Pax8'}
    abo = [a for a in h_pax8.abonnementen(str(pb['id'])) if _POSTVAK.search(a.get('product') or '')]
    n = sum(a['qty'] for a in abo)
    return {'qty': n or None, 'note': f"{n} postvak(ken) volgens Pax8 ({', '.join(sorted({a['product'] for a in abo}))[:120]})" if n else 'geen Microsoft-postvaklicenties in Pax8'}


@api('ks.telling')
def ks_telling(c: Ctx, b: dict) -> dict:
    """{companyId, companyName, contractId?}: per losse dienst het aantal volgens de koppelingen en het aantal op het contract."""
    from . import h_autotask as A
    _zet_auth(c)
    cid, naam = int(b.get('companyId') or 0), str(b.get('companyName') or '').strip()

    def veilig(fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001  (een koppeling die faalt houdt de rest niet tegen)
            log.info('Kaseya-telling %s: %s', fn.__name__, e)
            return {'qty': None, 'note': f'niet gelukt: {str(e)[:80]}'}
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_rmm, f_edr, f_inky = ex.submit(veilig, _tel_rmm, cid, naam), ex.submit(veilig, _tel_edr, naam), ex.submit(veilig, _tel_inky, cid, naam)
        try:
            saas, eind = _tel_backup(c, naam)
        except Exception as e:  # noqa: BLE001
            log.info('Kaseya-telling back-up: %s', e)
            saas = eind = {'qty': None, 'note': f'niet gelukt: {str(e)[:80]}'}
        tel = {'rmm': f_rmm.result(), 'edr': f_edr.result(), 'inky': f_inky.result(), 'backup-saas': saas, 'backup-endpoint': eind}
    op = {}
    if b.get('contractId') not in (None, '', 'nieuw-tm'):
        try:
            from .h_bedrijf import _eenheden
            at = A._at()
            ids = {int(p['serviceId']): p['key'] for p in producten() if p.get('serviceId')}
            for cs in at.query('ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': int(b['contractId'])}], ['id', 'serviceID'], 200):
                if cs.get('serviceID') in ids:
                    op[ids[cs['serviceID']]] = _eenheden(at, cs['id'])
        except Exception as e:  # noqa: BLE001
            log.info('Kaseya-telling contract: %s', e)
    return {'counts': tel, 'onContract': op}


@api('ks.contract')
def ks_contract(c: Ctx, b: dict) -> dict:
    """{companyId, companyName, contractId | 'nieuw-tm', items: [{productId, qty}]} (of los productId + qty): losse Kaseya-diensten
    op een contract (aantal +/-), directie. Geen contract: eerst Time & Materials. Weigert T&M de dienst, dan op 'Diensten - klant'."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    from .h_prijzen import diensten_contract, tm_contract
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Contracten aanpassen doet de directie.')
    items = b.get('items') or ([{'productId': b.get('productId'), 'qty': b.get('qty')}] if b.get('productId') else [])
    prods = {p['id']: p for p in producten()}
    werk = []
    for x in items:
        p = prods.get(str(x.get('productId')))
        qty = int(x.get('qty') or 0)
        if not p or not qty:
            continue
        if not p.get('serviceId'):
            raise ApiFout(f"{p['name']} heeft nog geen Autotask-dienst; sla eerst de prijzen op (Instellingen > Kaseya).")
        werk.append((p, qty))
    if not werk:
        raise ApiFout('Vink minstens een dienst aan met een aantal.')
    at = A._at()
    klant = str(b.get('companyName') or '').strip()
    extra = ''
    if str(b.get('contractId')) == 'nieuw-tm':
        if b.get('companyId') in (None, ''):
            raise ApiFout('Kies de klant.')
        cid = tm_contract(at, int(b['companyId']), klant)
        extra = 'nieuw Time & Materials-contract aangemaakt; '
    elif b.get('contractId'):
        cid = int(b['contractId'])
    else:
        raise ApiFout('Kies het contract.')
    uit, fouten, dc = [], [], None
    for p, qty in werk:
        try:
            try:
                wat = contract_aanpassen(at, cid if dc is None else dc, 'service', int(p['serviceId']), qty)
            except ApiFout as e:
                if dc is not None:
                    raise
                con = at.req('GET', f'Contracts/{cid}').get('item') or {}
                typ = next((str(q.get('label') or '') for q in at.picklists('Contracts').get('contractType', []) if str(q['value']) == str(con.get('contractType'))), '')
                if not re.search(r'time|material|t\s*&\s*m', typ, re.I):
                    raise
                dc = diensten_contract(at, int(con.get('companyID') or b['companyId']), klant)   # T&M kent in Autotask geen diensten
                log.info('Kaseya %s: T&M weigerde de dienst (%s), op het dienstencontract gezet', p['name'], str(e)[:80])
                wat = contract_aanpassen(at, dc, 'service', int(p['serviceId']), qty) + f" op 'Diensten - {klant}'"
            uit.append(f"{p['name']} {'+' if qty > 0 else ''}{qty} ({wat})")
        except ApiFout as e:
            fouten.append(f"{p['name']}: {str(e)[:120]}")
    if uit:
        c.L(f"Losse Kaseya-diensten op het contract: {extra}{'; '.join(uit)}.")
    if fouten and not uit:
        raise ApiFout('; '.join(fouten))
    return {'result': extra + '; '.join(uit), 'errors': fouten}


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
