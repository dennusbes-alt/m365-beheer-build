"""Pax8: actuele inkoop- en verkoopprijzen van licenties (maand en jaar), gekoppeld aan de Autotask-diensten, en wat er per
klant in Pax8 loopt naast het Autotask-contract. De app bestelt NIETS in Pax8 (keuze Justdata): bestellen blijft handwerk in Pax8.

- Koppeling (alleen app-beheerder): client ID + secret uit Pax8 > Integrations > API credentials; gedeeld 'pax8'.
  Token: POST https://api.pax8.com/v1/token (terugval https://token-manager.pax8.com/oauth/token), client_credentials,
  audience https://api.pax8.com, 1 dag geldig. API https://api.pax8.com/v1, pagina's (page vanaf 0, size max 200),
  antwoord {content, page}. Limiet 1000 aanroepen per minuut.
- Prijzen: GET /products/{id}/pricing -> per termijn (`_termijn`): 'month' = maandelijks opzegbaar, 'year' = jaarcommitment
  (maandelijks betaald), 'yearUpfront' = jaarcommitment jaarlijks vooraf. Inkoop = partnerBuyRate, adviesprijs =
  suggestedRetailPrice (eerste staffel). 6 uur onthouden.
- Diensten (Autotask Services) <-> Pax8-product + termijn: gedeeld 'pax8-koppeling' {services: {serviceId: {productId, productName,
  term}}, companies: {autotaskCompanyId: pax8CompanyId}, settings}. Voorstel op naam (`_voorstel`). Bijwerken (`bijwerken`):
  Services unitCost/unitPrice; optioneel ook de prijs op lopende contracten (ContractServices adjustedPrice). Automatisch
  één keer per dag (`auto_bijwerken`, gedeelde tijdstempel 'pax8-sync', zodat niet iedere collega het doet).
- Verkoopprijs: adviesprijs van Pax8 (standaard) of inkoop + marge % (instelling).
NIET getest met een echte Pax8-koppeling: veldnamen worden bij de eerste opvraging gelogd ('Pax8-...: velden').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder, is_directie

log = logging.getLogger('m365beheer')
API_URL = 'https://api.pax8.com/v1'
TOKEN_URLS = ('https://api.pax8.com/v1/token', 'https://token-manager.pax8.com/oauth/token')
_S = requests.Session()
_TOKEN: dict = {}
_CACHE: dict = {}
_GELOGD: set = set()
_lock = threading.Lock()
TERMEN = {'month': 'Maandelijks opzegbaar', 'year': 'Jaarcommitment (maandelijks betaald)', 'yearUpfront': 'Jaarcommitment (jaarlijks vooraf)'}
STANDAARD = {'autoServices': True, 'autoContracts': False, 'verkoop': 'srp', 'marge': 25}


# ---------------------------------------------------------------- koppeling en verzoeken
def _sleutels() -> dict | None:
    w = GEDEELD.lees_raw('pax8', 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if d and d.get('id') and d.get('secret') else None


def _token(sl: dict, vers: bool = False) -> str:
    with _lock:
        if not vers and _TOKEN.get('id') == sl['id'] and _TOKEN.get('tot', 0) > time.time() + 300:
            return _TOKEN['token']
        laatste = ''
        for url in TOKEN_URLS:
            try:
                r = _S.post(url, json={'client_id': sl['id'], 'client_secret': sl['secret'], 'audience': 'https://api.pax8.com', 'grant_type': 'client_credentials'},
                            headers={'accept': 'application/json'}, timeout=30)
            except requests.RequestException as e:
                laatste = str(e)[:120]
                continue
            if r.status_code < 300:
                j = r.json()
                _TOKEN.update(id=sl['id'], token=j['access_token'], tot=time.time() + int(j.get('expires_in') or 86400))
                return _TOKEN['token']
            laatste = f'{r.status_code}: {r.text[:160]}'
            if r.status_code in (400, 401, 403):
                break
        raise ApiFout(f'Pax8 weigert de API-sleutel ({laatste}). Controleer client ID en secret (Pax8 > Integrations > API credentials).')


def _req(methode: str, pad: str, params: dict | None = None, body=None, sl: dict | None = None):
    sl = sl or _sleutels()
    if not sl:
        raise ApiFout('Pax8 is nog niet gekoppeld (Instellingen > Pax8).')
    vorige = 0
    for poging in range(4):
        try:
            r = _S.request(methode, API_URL + pad, params=params, json=body, timeout=60,
                           headers={'Authorization': 'Bearer ' + _token(sl, vers=vorige == 401), 'Accept': 'application/json', 'Content-Type': 'application/json'})
            vorige = r.status_code
        except requests.RequestException as e:
            if poging < 3:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'Pax8 is niet bereikbaar ({str(e)[:100]}).') from e
        if r.status_code == 401 and poging == 0:
            continue
        if r.status_code == 429 and poging < 3:
            time.sleep(3 + poging * 3)
            continue
        break
    if r.status_code >= 400:
        raise ApiFout(f'Pax8 {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _alle(pad: str, params: dict | None = None, max_pag: int = 60) -> list[dict]:
    uit, pagina = [], 0
    while pagina < max_pag:
        j = _req('GET', pad, params={**(params or {}), 'page': pagina, 'size': 200})
        rij = (j.get('content') or []) if isinstance(j, dict) else []
        uit += rij
        tot = ((j.get('page') or {}).get('totalPages') if isinstance(j, dict) else 0) or 0
        pagina += 1
        if pagina >= tot or not rij:
            break
    return uit


def _log_velden(soort: str, d) -> None:
    if soort not in _GELOGD and isinstance(d, dict) and d:
        _GELOGD.add(soort)
        log.info('Pax8-%s: velden %s', soort, sorted(d.keys()))


def _koppeling(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('pax8-koppeling', 0 if vers else 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    d.setdefault('services', {})
    d.setdefault('companies', {})
    d['settings'] = {**STANDAARD, **(d.get('settings') or {})}
    return d


def _bewaar(d: dict) -> None:
    GEDEELD.schrijf_raw('pax8-koppeling', json.dumps(d, separators=(',', ':')))


@api('px.status')
def px_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    k = _koppeling() if _sleutels() else {'settings': STANDAARD, 'services': {}}
    return {'configured': bool(_sleutels()), 'admin': is_beheerder(c.staat), 'canEdit': is_directie(c.staat), 'settings': k['settings'],
            'mapped': len(k.get('services') or {}), 'lastSync': GEDEELD.lees_raw('pax8-sync', 600) or ''}


@api('px.keys.set')
def px_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    sl = {'id': str(b.get('id') or '').strip(), 'secret': str(b.get('secret') or '').strip()}
    if not sl['id'] or not sl['secret']:
        raise ApiFout('Vul client ID en client secret in.')
    _token(sl, vers=True)
    _req('GET', '/companies', params={'page': 0, 'size': 1}, sl=sl)
    GEDEELD.schrijf_raw('pax8', json.dumps(sl))
    vergeet()
    c.L('Pax8 gekoppeld (gedeeld).')
    return {'configured': True}


@api('px.keys.delete')
def px_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    GEDEELD.schrijf_raw('pax8', None)
    vergeet()
    return {'configured': False}


def vergeet() -> None:
    _TOKEN.clear()
    _CACHE.clear()


# ---------------------------------------------------------------- producten en prijzen
def _catalogus() -> list[dict]:
    """Microsoft-producten in Pax8 (12 uur onthouden): voor voorstellen op naam."""
    item = _CACHE.get('cat')
    if item and time.time() - item[0] < 43200:
        return item[1]
    r = _alle('/products', {'vendorName': 'Microsoft', 'sort': 'name'}, 40)
    if r:
        _log_velden('product', r[0])
    uit = [{'id': x.get('id'), 'name': x.get('name') or '', 'vendor': x.get('vendorName') or '', 'sku': x.get('vendorSku') or x.get('sku') or ''} for x in r]
    _CACHE['cat'] = (time.time(), uit)
    return uit


def _termijn(p: dict) -> str:
    bt = str(p.get('billingTerm') or '')
    ct = str(p.get('commitmentTerm') or '').lower()
    mnd = p.get('commitmentTermInMonths')
    if bt == 'Annual':
        return 'yearUpfront'
    if bt == 'Monthly':
        if mnd == 12 or re.search(r'1[- ]?year|annual|12', ct):
            return 'year'
        if not ct or mnd in (None, 0, 1) or 'month' in ct:
            return 'month'
    return f'{bt}:{ct}'


def prijzen(pid: str, vers: bool = False) -> dict:
    """{termijn: {buy, sell, perMonth: bool}} van een product (6 uur onthouden)."""
    sleutel = ('prijs', pid)
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < 21600:
        return item[1]
    j = _req('GET', f'/products/{pid}/pricing')
    rij = (j.get('content') or []) if isinstance(j, dict) else (j or [])
    if rij:
        _log_velden('prijs', rij[0])
    uit: dict = {}
    for p in rij:
        rates = sorted(p.get('rates') or [], key=lambda r: float(r.get('startQuantityRange') or 0))
        if not rates:
            continue
        r0 = rates[0]
        t = _termijn(p)
        buy, sell = r0.get('partnerBuyRate'), r0.get('suggestedRetailPrice')
        if t == 'yearUpfront':   # per jaar: ook per maand tonen
            uit[t] = {'buy': buy, 'sell': sell, 'buyMonth': round(float(buy or 0) / 12, 4), 'sellMonth': round(float(sell or 0) / 12, 4)}
        elif t not in uit:
            uit[t] = {'buy': buy, 'sell': sell, 'buyMonth': buy, 'sellMonth': sell}
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _verkoop(pr: dict, inst: dict) -> float | None:
    if inst.get('verkoop') == 'marge' and pr.get('buyMonth') is not None:
        return round(float(pr['buyMonth']) * (1 + float(inst.get('marge') or 0) / 100), 2)
    return None if pr.get('sellMonth') is None else round(float(pr['sellMonth']), 2)


@api('px.producten')
def px_producten(c: Ctx, b: dict) -> dict:
    """Zoeken in alle Pax8-producten (ook andere leveranciers) om een dienst te koppelen."""
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    if len(q) < 2:
        return {'products': []}
    j = _req('GET', '/products', params={'search': q, 'page': 0, 'size': 50})
    return {'products': [{'id': x.get('id'), 'name': x.get('name') or '', 'vendor': x.get('vendorName') or '', 'sku': x.get('vendorSku') or x.get('sku') or ''}
                         for x in (j.get('content') or [])]}


# ---------------------------------------------------------------- diensten koppelen
_RUIS = {'microsoft', 'ms', '365', 'm365', 'o365', 'office', 'per', 'licentie', 'licenties', 'license', 'gebruiker', 'user', 'jaarcommitment', 'maandelijks', 'opzegbaar',
         'nce', 'annual', 'monthly', 'jaar', 'maand', 'commitment', 'jaarlijks', 'vooraf', 'betaald', 'month', 'year', 'yearly', 'de', 'het', 'een', 'and', 'en', 'for', 'voor', 'with', 'met'}


def _woorden(t: str) -> set:
    return {w for w in re.findall(r'[a-z0-9+]+', str(t).lower()) if w not in _RUIS}


def _term_uit_naam(n: str) -> str | None:
    n = n.lower()
    if re.search(r'vooraf|upfront|jaarlijks betaald|per jaar', n):
        return 'yearUpfront'
    if re.search(r'jaar|annual|year|1y|12 m', n):
        return 'year'
    if re.search(r'maand|monthly|month|opzegbaar|flex', n):
        return 'month'
    return None


def _voorstel(naam: str, cat: list[dict]) -> dict | None:
    """Pax8-product met dezelfde betekenisvolle woorden als de dienstnaam (alle woorden van het product in de dienst en
    andersom); bij twijfel geen voorstel."""
    w = _woorden(naam)
    if not w:
        return None
    best, score = None, 0.0
    for p in cat:
        pw = _woorden(p['name'])
        if not pw:
            continue
        gedeeld = len(w & pw)
        s = gedeeld / max(len(w | pw), 1)
        if pw <= w and w <= pw:
            s += 1
        if s > score:
            best, score = p, s
    return best if best and score >= 1 else None


def _licentieachtig(n: str) -> bool:
    return bool(re.search(r'microsoft|365|exchange|teams|copilot|defender|entra|intune|visio|project|power ?bi|windows|azure|office|onedrive|sharepoint', n, re.I))


@api('px.diensten')
def px_diensten(c: Ctx, b: dict) -> dict:
    """Autotask-diensten met hun Pax8-koppeling (of voorstel), Pax8-prijzen voor die termijn en wat er nu in Autotask staat."""
    from . import h_autotask as A
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'services': []}
    at = A._at()
    k = _koppeling()
    inst = k['settings']
    srv = at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitCost', 'unitPrice'], 2000, 2000)
    try:
        cat = _catalogus()
    except ApiFout as e:
        log.info('Pax8-catalogus: %s', e)
        cat = []
    rijen = []
    for s in srv:
        m = k['services'].get(str(s['id']))
        voorstel = None
        if not m and _licentieachtig(s.get('name') or ''):
            p = _voorstel(s.get('name') or '', cat)
            if p:
                voorstel = {'productId': p['id'], 'productName': p['name'], 'term': _term_uit_naam(s.get('name') or '') or 'year'}
        if not m and not voorstel and not b.get('all'):
            continue
        rijen.append({'id': s['id'], 'name': s.get('name') or '', 'cost': s.get('unitCost'), 'price': s.get('unitPrice'), 'map': m, 'suggest': voorstel})

    def met_prijs(r):
        x = r['map'] or r['suggest']
        if not x:
            return r
        try:
            pr = prijzen(x['productId']).get(x['term']) or {}
        except ApiFout as e:
            return {**r, 'pax8Error': str(e)[:120]}
        verkoop = _verkoop(pr, inst) if pr else None
        inkoop = None if pr.get('buyMonth') is None else round(float(pr['buyMonth']), 2)
        verschil = bool(pr) and ((inkoop is not None and abs(float(r['cost'] or 0) - inkoop) > 0.005) or (verkoop is not None and abs(float(r['price'] or 0) - verkoop) > 0.005))
        return {**r, 'pax8': {'buy': inkoop, 'sell': verkoop, 'srp': pr.get('sellMonth'), 'found': bool(pr),
                              'terms': sorted(prijzen(x['productId']).keys())}, 'differs': verschil}
    with ThreadPoolExecutor(max_workers=6) as ex:
        rijen = list(ex.map(met_prijs, rijen))
    rijen.sort(key=lambda r: (not r['map'], not r.get('differs'), r['name'].lower()))
    return {'configured': True, 'services': rijen, 'settings': inst, 'terms': TERMEN, 'canEdit': is_directie(c.staat), 'lastSync': GEDEELD.lees_raw('pax8-sync', 600) or ''}


def _eis_directie(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Pax8-koppelingen en prijzen beheren doet de directie.')


@api('px.koppel')
def px_koppel(c: Ctx, b: dict) -> dict:
    """{items: [{serviceId, productId|null, productName, term}]}: dienst aan een Pax8-product + termijn koppelen (null = ontkoppelen)."""
    _zet_auth(c)
    _eis_directie(c)
    with _lock:
        k = _koppeling(True)
        for x in b.get('items') or []:
            sid = str(int(x['serviceId']))
            if not x.get('productId'):
                k['services'].pop(sid, None)
            else:
                k['services'][sid] = {'productId': str(x['productId']), 'productName': str(x.get('productName') or '')[:200],
                                      'term': x.get('term') if x.get('term') in TERMEN else 'year'}
        _bewaar(k)
    c.L(f"Pax8: {len(b.get('items') or [])} dienst(en) gekoppeld/bijgewerkt.")
    return {'mapped': len(k['services'])}


@api('px.instellingen')
def px_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    with _lock:
        k = _koppeling(True)
        s = b.get('settings') or {}
        k['settings'] = {'autoServices': bool(s.get('autoServices', True)), 'autoContracts': bool(s.get('autoContracts', False)),
                         'verkoop': 'marge' if s.get('verkoop') == 'marge' else 'srp', 'marge': max(0.0, float(s.get('marge') or 0))}
        _bewaar(k)
    c.L('Pax8-instellingen opgeslagen.')
    return {'settings': k['settings']}


def bijwerken(at, contracten: bool = False, ids: list | None = None) -> dict:
    """Inkoop- en verkoopprijs van de gekoppelde Autotask-diensten gelijk aan Pax8; optioneel ook de prijs op lopende contracten."""
    k = _koppeling()
    inst = k['settings']
    doel = {sid: m for sid, m in k['services'].items() if not ids or int(sid) in {int(i) for i in ids}}
    if not doel:
        return {'services': 0, 'contracts': 0, 'errors': []}
    srv = {str(s['id']): s for s in at.query('Services', [{'op': 'in', 'field': 'id', 'value': [int(i) for i in doel][:500]}], ['id', 'name', 'unitCost', 'unitPrice'], 500)}
    fouten, n_srv, n_con = [], 0, 0
    nieuw: dict = {}
    for sid, m in doel.items():
        try:
            pr = prijzen(m['productId'], vers=True).get(m['term'])
        except ApiFout as e:
            fouten.append(f"{m.get('productName')}: {str(e)[:100]}")
            continue
        if not pr:
            fouten.append(f"{m.get('productName')}: geen Pax8-prijs voor {TERMEN.get(m['term'], m['term'])}")
            continue
        inkoop = round(float(pr.get('buyMonth') or 0), 2)
        verkoop = _verkoop(pr, inst)
        nieuw[int(sid)] = verkoop
        s = srv.get(sid) or {}
        if abs(float(s.get('unitCost') or 0) - inkoop) > 0.005 or (verkoop is not None and abs(float(s.get('unitPrice') or 0) - verkoop) > 0.005):
            try:
                at.req('PATCH', 'Services', {'id': int(sid), 'unitCost': inkoop, **({'unitPrice': verkoop} if verkoop is not None else {})})
                n_srv += 1
            except ApiFout as e:
                fouten.append(f"{s.get('name') or sid}: {str(e)[:100]}")
    if contracten and nieuw:
        from .h_contracten import _actief
        try:
            actief = {x['id'] for x in at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 5000, 5000)}
            cs = at.query('ContractServices', [{'op': 'in', 'field': 'serviceID', 'value': list(nieuw)[:500]}], ['id', 'contractID', 'serviceID', 'adjustedPrice'], 5000, 5000)
        except ApiFout as e:
            cs, actief = [], set()
            fouten.append(f'contracten: {str(e)[:100]}')
        for x in cs:
            prijs = nieuw.get(x.get('serviceID'))
            if prijs is None or x.get('contractID') not in actief or abs(float(x.get('adjustedPrice') or 0) - prijs) <= 0.005:
                continue
            try:
                try:
                    at.req('PATCH', f"Contracts/{x['contractID']}/Services", {'id': x['id'], 'adjustedPrice': prijs})
                except ApiFout:
                    at.req('PATCH', 'ContractServices', {'id': x['id'], 'adjustedPrice': prijs})
                n_con += 1
            except ApiFout as e:
                fouten.append(f"contract {x['contractID']}: {str(e)[:100]}")
    GEDEELD.schrijf_raw('pax8-sync', datetime.now().strftime('%d-%m-%Y %H:%M'))
    log.info('Pax8 prijzen bijgewerkt: %d dienst(en), %d contractregel(s), %d fout(en)', n_srv, n_con, len(fouten))
    return {'services': n_srv, 'contracts': n_con, 'errors': fouten[:30]}


@api('px.bijwerken')
def px_bijwerken(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    _eis_directie(c)
    r = bijwerken(A._at(), bool(b.get('contracts')), b.get('ids'))
    c.L(f"Pax8-prijzen overgenomen: {r['services']} dienst(en)" + (f", {r['contracts']} contractregel(s)" if b.get('contracts') else '') + '.')
    return r


def auto_bijwerken() -> None:
    """Eén keer per dag (gedeeld): prijzen van gekoppelde diensten (en zo ingesteld ook lopende contracten) gelijk aan Pax8."""
    from . import h_autotask as A
    if not _sleutels() or A._sleutel() is None:
        return
    k = _koppeling()
    if not k['settings'].get('autoServices') or not k['services']:
        return
    laatst = GEDEELD.lees_raw('pax8-sync', 600) or ''
    try:
        if laatst and (datetime.now() - datetime.strptime(laatst, '%d-%m-%Y %H:%M')).total_seconds() < 86400:
            return
    except ValueError:
        pass
    try:
        bijwerken(A._at(), bool(k['settings'].get('autoContracts')))
    except Exception as e:  # noqa: BLE001
        log.info('Pax8 automatisch bijwerken: %s', e)


# ---------------------------------------------------------------- per klant: Pax8-abonnementen naast het Autotask-contract
def _bedrijven() -> list[dict]:
    item = _CACHE.get('bedrijven')
    if item and time.time() - item[0] < 1800:
        return item[1]
    r = _alle('/companies', {'status': 'Active', 'sort': 'name'}, 40)
    if r:
        _log_velden('bedrijf', r[0])
    uit = [{'id': x.get('id'), 'name': x.get('name') or '', 'website': x.get('website') or '', 'externalId': x.get('externalId') or ''} for x in r]
    _CACHE['bedrijven'] = (time.time(), uit)
    return uit


def pax8_bedrijf(at_id: int, naam: str) -> dict | None:
    from .h_rmm import zelfde_naam
    k = _koppeling()
    pid = k['companies'].get(str(at_id))
    lijst = _bedrijven()
    if pid:
        return next((x for x in lijst if x['id'] == pid), {'id': pid, 'name': naam})
    kand = [x for x in lijst if str(x.get('externalId')) == str(at_id)] or [x for x in lijst if zelfde_naam(x['name'], naam)]
    return kand[0] if len(kand) == 1 else None


def abonnementen(pax8_id: str) -> list[dict]:
    sleutel = ('abo', pax8_id)
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 300:
        return item[1]
    r = _alle('/subscriptions', {'companyId': pax8_id}, 10)
    if r:
        _log_velden('abonnement', r[0])
    uit = []
    for x in r:
        if str(x.get('status') or '') in ('Cancelled', 'Converted'):
            continue
        ct = x.get('commitmentTerm') or {}
        t = _termijn({'billingTerm': x.get('billingTerm'), 'commitmentTerm': ct.get('term') if isinstance(ct, dict) else ct})
        uit.append({'id': x.get('id'), 'productId': x.get('productId'), 'product': x.get('productName') or '', 'qty': int(x.get('quantity') or 0),
                    'term': t, 'termLabel': TERMEN.get(t, t), 'price': x.get('price'), 'cost': x.get('partnerCost'), 'status': x.get('status') or '',
                    'end': str((ct or {}).get('endDate') or x.get('endDate') or '')[:10] if isinstance(ct, dict) else str(x.get('endDate') or '')[:10]})
    _CACHE[sleutel] = (time.time(), uit)
    return uit


@api('px.klant')
def px_klant(c: Ctx, b: dict) -> dict:
    """{companyId (Autotask), companyName}: Pax8-abonnementen van de klant naast de aantallen op het standaardcontract."""
    from . import h_autotask as A
    from .h_bedrijf import _eenheden
    from .h_contracten import _actief
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False}
    at = A._at()
    cid_at = int(b['companyId'])
    p8 = pax8_bedrijf(cid_at, str(b.get('companyName') or ''))
    if not p8:
        return {'configured': True, 'company': None, 'candidates': [x for x in _bedrijven() if _woorden(x['name']) & _woorden(str(b.get('companyName') or ''))][:10]}
    subs = abonnementen(p8['id'])
    k = _koppeling()
    per_product: dict = {}
    for sid, m in k['services'].items():
        per_product.setdefault((m['productId'], m['term']), []).append(int(sid))
    contracten = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid_at}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                          ['id', 'contractName', 'isDefaultContract'], 50)
    contracten.sort(key=lambda x: not x.get('isDefaultContract'))
    kid = int(b['contractId']) if b.get('contractId') else (contracten[0]['id'] if contracten else None)
    eenh = _eenheden(at, kid) if kid else {}
    namen = {int(sid): m.get('productName') for sid, m in k['services'].items()}
    rijen = []
    gezien = set()
    for s in subs:
        sids = per_product.get((s['productId'], s['term']), [])
        sid = next((x for x in sids if ('s', x) in eenh), sids[0] if sids else None)
        op = eenh.get(('s', sid)) if sid else None
        gezien.add(sid)
        rijen.append({**s, 'serviceId': sid, 'contractQty': op or 0, 'delta': s['qty'] - (op or 0) if sid else None, 'mapped': bool(sid)})
    for (s_, sid), units in eenh.items():   # op het contract, gekoppeld aan Pax8, maar geen abonnement in Pax8
        if s_ == 's' and sid in namen and sid not in gezien and units:
            rijen.append({'id': f'c{sid}', 'product': namen[sid], 'qty': 0, 'term': k['services'][str(sid)]['term'], 'termLabel': TERMEN.get(k['services'][str(sid)]['term'], ''),
                          'serviceId': sid, 'contractQty': units, 'delta': -units, 'mapped': True, 'status': 'niet in Pax8'})
    return {'configured': True, 'company': p8, 'subscriptions': rijen, 'contracts': [{'id': x['id'], 'name': x.get('contractName') or '', 'default': bool(x.get('isDefaultContract'))} for x in contracten],
            'contractId': kid, 'differences': sum(1 for r in rijen if r.get('delta')), 'canEdit': is_directie(c.staat)}


@api('px.klant.koppel')
def px_klant_koppel(c: Ctx, b: dict) -> dict:
    """{companyId (Autotask), pax8Id}: klant handmatig aan het Pax8-bedrijf koppelen."""
    _zet_auth(c)
    _eis_directie(c)
    with _lock:
        k = _koppeling(True)
        if b.get('pax8Id'):
            k['companies'][str(int(b['companyId']))] = str(b['pax8Id'])
        else:
            k['companies'].pop(str(int(b['companyId'])), None)
        _bewaar(k)
    return {}


@api('px.gelijkzetten')
def px_gelijkzetten(c: Ctx, b: dict) -> dict:
    """{contractId, items: [{serviceId, delta}]}: aantallen op het Autotask-contract gelijk aan Pax8 (directie)."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    _zet_auth(c)
    _eis_directie(c)
    at = A._at()
    ok, fouten = 0, []
    for x in b.get('items') or []:
        if not x.get('serviceId') or not int(x.get('delta') or 0):
            continue
        try:
            contract_aanpassen(at, int(b['contractId']), 'service', int(x['serviceId']), int(x['delta']))
            ok += 1
        except ApiFout as e:
            fouten.append(f"{x.get('name') or x['serviceId']}: {str(e)[:120]}")
    _CACHE.clear()
    c.L(f'Contract gelijkgezet aan Pax8: {ok} dienst(en) aangepast' + (f', {len(fouten)} niet' if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten}


# ---------------------------------------------------------------- voor licentie afronden en het samenstellen van contracten
def voor_diensten(service_ids: list[int], pax8_company: str | None = None) -> dict:
    """{serviceId: {productName, term, termLabel, buy, sell, pax8Qty}} voor gekoppelde diensten (snel: gebruikt de caches)."""
    if not _sleutels():
        return {}
    k = _koppeling()
    inst = k['settings']
    subs = abonnementen(pax8_company) if pax8_company else []
    producten = {k['services'][str(s)]['productId'] for s in service_ids if str(s) in k['services']}
    with ThreadPoolExecutor(max_workers=6) as ex:   # prijzen alvast tegelijk (meestal al in het geheugen)
        list(ex.map(lambda pid: _probeer(lambda: prijzen(pid)), producten))
    uit = {}
    for sid in service_ids:
        m = k['services'].get(str(sid))
        if not m:
            continue
        try:
            pr = prijzen(m['productId']).get(m['term']) or {}
        except ApiFout:
            pr = {}
        uit[int(sid)] = {'productName': m.get('productName'), 'term': m['term'], 'termLabel': TERMEN.get(m['term'], m['term']),
                         'buy': None if pr.get('buyMonth') is None else round(float(pr['buyMonth']), 2), 'sell': _verkoop(pr, inst) if pr else None,
                         'pax8Qty': sum(s['qty'] for s in subs if s['productId'] == m['productId'] and s['term'] == m['term']) if subs else None}
    return uit


def licentieprijzen(m: dict) -> dict:
    """Offertemodel met de Microsoft 365-licentieprijzen van Pax8 (verkoop per maand, jaar- en maandtermijn) als die bekend zijn.
    Gebruikt alleen wat al in het geheugen staat; ontbreekt het, dan wordt het op de achtergrond opgehaald."""
    if not _sleutels():
        return m
    try:
        cat = _CACHE.get('cat', (0, []))[1]
        if not cat:
            threading.Thread(target=lambda: _probeer(_catalogus), daemon=True).start()
            return m
        k = _koppeling()
        inst = k['settings']
        uit = json.loads(json.dumps(m))
        paren = [(lic, _voorstel(lic['name'], cat)) for lic in (uit.get('m365Licenses') or {}).values()]
        nodig = {p['id'] for _, p in paren if p and ('prijs', p['id']) not in _CACHE}
        if nodig:   # een paar opvragingen tegelijk (eens per 6 uur)
            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(lambda pid: _probeer(lambda: prijzen(pid)), nodig))
        for lic, p in paren:
            if not p or ('prijs', p['id']) not in _CACHE:
                continue
            pr = _CACHE[('prijs', p['id'])][1]
            if pr.get('year') and _verkoop(pr['year'], inst) is not None:
                lic['yearly']['perMonth'] = _verkoop(pr['year'], inst)
                lic['yearly']['perYear'] = round(lic['yearly']['perMonth'] * 12, 2)
            if pr.get('month') and _verkoop(pr['month'], inst) is not None:
                lic['flexible']['perMonth'] = _verkoop(pr['month'], inst)
            if pr.get('yearUpfront') and _verkoop(pr['yearUpfront'], inst) is not None:   # jaarcontract, jaarlijks vooraf betaald (goedkoopst)
                pm = _verkoop(pr['yearUpfront'], inst)
                lic['upfront'] = {'perMonth': pm, 'perYear': round(pm * 12, 2)}
            lic['pax8'] = p['name']
        return uit
    except Exception as e:  # noqa: BLE001 - prijzen van Pax8 zijn een aanvulling
        log.info('Pax8-prijzen in het offertemodel: %s', e)
        return m


def opwarmen() -> None:
    """Na inloggen: catalogus en licentieprijzen alvast ophalen (dan staan de prijzen direct klaar)."""
    if not _sleutels():
        return
    _probeer(_catalogus)
    _probeer(lambda: licentieprijzen(__import__('m365beheer.h_prijzen', fromlist=['x']).model()[0]))


def _probeer(fn) -> None:
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        log.info('Pax8 op de achtergrond: %s', e)
