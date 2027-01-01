"""Losse Kaseya-diensten: wat een klant zonder pakket (of naast het pakket) los kan afnemen. Vaste lijst (keuze Justdata):
Datto RMM (losse agent), Datto EDR (antivirus en EDR), Inky (e-mailbeveiliging) en Alleen back-up (Microsoft 365 / SaaS of endpoint).
In de pakketten Basis / Extra Veilig / Extra Veilig++ zit Kaseya al (Kaseya 365); daar hoort deze lijst niet bij.

- Instellingen > Kaseya (directie): per dienst inkoop en verkoop per eenheid per maand; opslaan maakt/werkt de Autotask-dienst bij
  (vaste naam, unitCost/unitPrice). Gedeeld 'kaseya-los' {key: {cost, price, serviceId}}.
- Bedrijfsvenster > Contracten > 'Kaseya-diensten' (`ks.contract`): aanvinken welke diensten de klant krijgt, aantal per dienst.
  Het aantal wordt voorgesteld uit de andere koppelingen (`ks.telling`): Datto RMM-apparaten van de site, Datto EDR-agents van de
  locatie, Datto SaaS Protection-gebruikers en Datto Endpoint/BCDR-agents uit het back-upoverzicht, en voor Inky de Microsoft-
  postvaklicenties van de klant in Pax8. Op het contract = verschil met wat er nu staat. Zonder contract eerst Time & Materials.
- Kaseya-factuur inlezen (`ks.factuur`, Instellingen > Kaseya en Management > Contractcontrole): inkoop per product en verbruik per
  klant (`factuur_samenvatting`); inkoop van losse diensten kan aan een factuurregel gekoppeld worden (`ks.factuur.koppel`).
"""
from __future__ import annotations

import json
import logging
import re
import threading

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
        fouten, cache, wijzig = [], {}, {}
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
            wijzig[p['key']] = {k: r.get(k) for k in ('cost', 'price', 'serviceId')}
        _bijwerken(wijzig)
    c.L('Losse Kaseya-diensten opgeslagen.')
    return {'products': producten(), 'errors': fouten}


def _bijwerken(wijzig: dict) -> None:
    """{dienst: {veld: waarde}} in de gedeelde lijst zetten; wat een collega intussen aan andere velden wijzigde blijft staan."""
    from .h_afwijkingen import muteer

    def doe(d: dict) -> None:
        for k, v in wijzig.items():
            d.setdefault(k, {}).update(v)
    muteer('kaseya-los', doe)


def _getal(w):
    try:
        return None if w in (None, '') else round(float(str(w).replace(',', '.')), 4)
    except ValueError:
        return None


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
        try:   # alleen wie echt beschermd is: 'unprotected' staat wel in Datto, maar heeft geen back-up
            gebruikers += sum(1 for s in h_backup.bk_saas_seats(c, {'id': sid}).get('seats') or [] if s.get('typeLabel') == 'Gebruiker' and s.get('status') != 'unprotected')
        except ApiFout as e:
            log.info('Kaseya-telling SaaS %s: %s', sid, e)
            return {'qty': None, 'note': f'gebruikers in Datto SaaS Protection niet te tellen: {str(e)[:80]}'}, eind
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
        from .h_bedrijf import _eenheden
        # niet te lezen = een melding, nooit 0: het scherm trekt dit af van de telling en zou anders alles nog eens voorstellen
        for (s_, sid), n in _eenheden(A._at(), int(b['contractId']), True).items():
            if s_ == 's' and sid in service_ids():
                op[service_ids()[sid]['key']] = n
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
            except A.MogelijkVerwerkt:   # geen antwoord: nooit daarnaast nog eens op het dienstencontract zetten
                raise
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


def _soort(item: str, cat: str, billing: str) -> str:
    """Soort factuurregel: intern (eigen kosten Justdata), user (Kaseya 365 User-plaatsen), endpoint (Kaseya 365 Endpoint-plaatsen),
    verbruik (eenmalig, bijv. opslag of archief) of overig (los product; per klant als er verbruik per klant is, anders algemeen)."""
    if INTERN.search(cat):
        return 'intern'
    if 'ONE-TIME' in billing and 'MONTHLY' not in billing:
        return 'verbruik'
    if re.search(r'kaseya 365 user', cat, re.I):
        return 'user'
    if re.search(r'kaseya 365 endpoint', cat, re.I):
        return 'endpoint'
    return 'overig'


def factuur_samenvatting(regels: list[dict]) -> dict:
    """Model van de Kaseya-factuur (Excel-export, tabblad Details):
    - 'Invoice'-regels = wat Justdata betaalt (Product Item, Billed Quantity, Total (Pre-Tax)); 'Usage'-regels = verbruik per klant.
    - Kaseya 365 User: plaatsen (commitment) op de factuur, verbruik per klant = gebruikers ('Kaseya 365 User SaaS Protection License').
    - Kaseya 365 Endpoint: alleen een totaal (geen verbruik per klant); per klant toegerekend via het aantal Datto RMM-apparaten.
    - Producten met verbruik per klant (bijv. SIEM, archief) = verbruik x tarief; regels met een klantnaam (bijv. BCDR) = het bedrag zelf.
    - Wat niet aan een klant toe te wijzen is = algemeen; eigen kosten (MSP Enablement, support) = intern."""
    prod: dict = {}
    for d in regels:
        if d.get('Data Type') != 'Invoice' or not d.get('Product Item'):
            continue
        p = prod.setdefault(d['Product Item'], {'item': d['Product Item'], 'category': d.get('Category') or '', 'qty': 0.0, 'total': 0.0,
                                                'billing': set(), 'renewal': '', 'org': ''})
        p['qty'] += _getal_tekst(d.get('Billed Quantity'))
        p['total'] += _getal_tekst(d.get('Total (Pre-Tax)') or d.get('Monthly Fee'))
        if d.get('Billing Frequency'):
            p['billing'].add(d['Billing Frequency'])
        if d.get('Organization (Client) Name'):
            p['org'] = d['Organization (Client) Name']
        p['renewal'] = max(p['renewal'], d.get('Commitment Renewal Date') or '')
    for p in prod.values():
        p['billing'] = ', '.join(sorted(p['billing']))
        p['rate'] = round(p['total'] / p['qty'], 4) if p['qty'] else 0.0
        p['qty'], p['total'] = round(p['qty'], 2), round(p['total'], 2)
        p['soort'] = _soort(p['item'], p['category'], p['billing'])
    pool = {s: {'seats': 0.0, 'total': 0.0} for s in ('user', 'endpoint')}
    for p in prod.values():
        if p['soort'] in pool:
            pool[p['soort']]['seats'] += p['qty']
            pool[p['soort']]['total'] += p['total']
    for v in pool.values():
        v['rate'] = round(v['total'] / v['seats'], 4) if v['seats'] else 0.0
        v['seats'], v['total'] = round(v['seats']), round(v['total'], 2)
    klanten: dict = {}
    per_klant_product: set = set()

    def klant(org):
        return klanten.setdefault(org, {'org': org, 'users': 0, 'endpointUsage': 0, 'items': []})
    for d in regels:
        org = d.get('Organization (Client) Name') or ''
        n = _getal_tekst(d.get('License Usage'))
        if d.get('Data Type') != 'Usage' or not org or not n:
            continue
        item, cat = d.get('Product Item') or '', d.get('Category') or ''
        eigen = prod.get(item)
        if eigen and eigen['rate'] > 0 and eigen['soort'] not in ('user', 'endpoint'):   # product met eigen tarief (SIEM, archief)
            klant(org)['items'].append({'item': item, 'qty': n, 'rate': eigen['rate'], 'amount': round(n * eigen['rate'], 2)})
            per_klant_product.add(item)
        elif re.search(r'kaseya 365 user', cat, re.I):
            klant(org)['users'] += int(n)
        elif re.search(r'kaseya 365 endpoint', cat, re.I):
            klant(org)['endpointUsage'] += int(n)
    for p in prod.values():   # regels die al aan een klant hangen (bijv. een BCDR-toestel)
        if p['org'] and p['soort'] != 'intern':
            klant(p['org'])['items'].append({'item': p['item'], 'qty': p['qty'], 'rate': p['rate'], 'amount': p['total']})
            p['soort'] = 'klant'
    for p in prod.values():
        if p['soort'] in ('overig', 'verbruik'):
            p['soort'] = 'perklant' if p['item'] in per_klant_product else 'algemeen'
    used = sum(k['users'] for k in klanten.values())
    pool['user'].update(used=used, unused=max(0, pool['user']['seats'] - used))
    for k in klanten.values():
        k['direct'] = round(sum(x['amount'] for x in k['items']), 2)
        k['userCost'] = round(k['users'] * pool['user']['rate'], 2)
    eerste = next((d for d in regels if d.get('Invoice Number')), {})
    lijst = sorted(prod.values(), key=lambda p: (p['soort'] == 'intern', -p['total']))
    return {'invoice': eerste.get('Invoice Number') or '', 'date': eerste.get('Date') or '',
            'period': f"{eerste.get('Service Period Start Date') or ''} - {eerste.get('Service Period End Date') or ''}",
            'total': round(sum(p['total'] for p in lijst), 2), 'internal': round(sum(p['total'] for p in lijst if p['soort'] == 'intern'), 2),
            'general': round(sum(p['total'] for p in lijst if p['soort'] == 'algemeen'), 2),
            'user': pool['user'], 'endpoint': pool['endpoint'], 'products': lijst,
            'customers': sorted(klanten.values(), key=lambda k: -(k['userCost'] + k['direct']))}


def factuur() -> dict | None:
    """Laatst ingelezen Kaseya-factuur (samenvatting), of None."""
    w = GEDEELD.lees_raw('kaseya-factuur', 120)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if d and d.get('user') else None   # oude vorm (van voor v2.95) telt niet


def inkoop_van(sam: dict, bron: str):
    """Inkoopprijs per eenheid volgens de factuur: '@user' / '@endpoint' (gemiddeld tarief van de plaatsen) of een productnaam."""
    if bron in ('@user', '@endpoint'):
        return (sam.get(bron[1:]) or {}).get('rate') or None
    p = next((x for x in sam.get('products') or [] if x['item'] == bron), None)
    return p['rate'] if p else None


def inkoop_bijwerken(sam: dict) -> tuple[list, list]:
    """Inkoop van losse Kaseya-diensten die aan een factuurregel gekoppeld zijn (ook unitCost van de Autotask-dienst)."""
    from . import h_autotask as A
    fouten, bijgewerkt, at = [], [], None
    st, wijzig = _stand(True), {}
    for p in LOS:
        r = st.get(p['key']) or {}
        prijs = inkoop_van(sam, r['invoiceItem']) if r.get('invoiceItem') else None
        if prijs is None:
            continue
        r['cost'] = round(prijs, 4)
        wijzig[p['key']] = {'cost': r['cost']}
        bijgewerkt.append(p['name'])
        if r.get('serviceId'):
            try:
                at = at or A._at()
                at.req('PATCH', 'Services', {'id': int(r['serviceId']), 'unitCost': r['cost']})
            except ApiFout as e:
                fouten.append(f"{p['name']}: {str(e)[:100]}")
    if wijzig:
        _bijwerken(wijzig)
    return bijgewerkt, fouten


@api('ks.factuur')
def ks_factuur(c: Ctx, b: dict) -> dict:
    """{name, data (tekst van het .xls-bestand)}: Kaseya-factuur inlezen (directie). Bewaart de samenvatting (gedeeld 'kaseya-factuur')
    en werkt de inkoop bij van losse Kaseya-diensten die aan een factuurregel gekoppeld zijn."""
    from datetime import datetime
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('De Kaseya-factuur inlezen doet de directie.')
    sam = factuur_samenvatting(factuur_regels(str(b.get('data') or '')))
    if not sam['products']:
        raise ApiFout('Geen factuurregels gevonden in dit bestand.')
    sam.update(file=str(b.get('name') or '')[:120], readAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
    with _lock:
        GEDEELD.schrijf_raw('kaseya-factuur', json.dumps(sam, separators=(',', ':')))
        bijgewerkt, fouten = inkoop_bijwerken(sam)
    c.L(f"Kaseya-factuur {sam['invoice']} ingelezen ({len(sam['customers'])} klant(en) met verbruik)"
        + (f"; inkoop bijgewerkt: {', '.join(bijgewerkt)}" if bijgewerkt else '') + '.')
    return {'summary': sam, 'updated': bijgewerkt, 'errors': fouten}


@api('ks.factuur.lees')
def ks_factuur_lees(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    st = _stand()
    return {'summary': factuur(), 'canEdit': is_directie(c.staat),
            'links': {p['key']: (st.get(p['key']) or {}).get('invoiceItem') or '' for p in LOS}}


@api('ks.factuur.koppel')
def ks_factuur_koppel(c: Ctx, b: dict) -> dict:
    """{links: {losKey: factuurregel | '@user' | '@endpoint' | ''}}: van welke factuurregel de inkoop van een losse dienst komt (directie).
    Daarna direct bijwerken met de laatst ingelezen factuur."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Dit doet de directie.')
    with _lock:
        _bijwerken({p['key']: {'invoiceItem': str(b['links'][p['key']] or '')[:200]} for p in LOS if p['key'] in (b.get('links') or {})})
        sam = factuur()
        bijgewerkt, fouten = inkoop_bijwerken(sam) if sam else ([], [])
    c.L('Inkoop van losse Kaseya-diensten gekoppeld aan de Kaseya-factuur.')
    return {'updated': bijgewerkt, 'errors': fouten, 'products': producten()}
