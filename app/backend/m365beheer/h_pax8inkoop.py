"""Pax8-inkoop in de app (v2.122): licenties en andere Pax8-producten bestellen, wijzigen en opzeggen zonder in te loggen in Pax8.
Alleen voor `rechten.PAX8_INKOOP` (vier vaste personen, SHA-256 van het adres; geen namen in de code). Acties 'px.inkoop.*'.

Stappen zoals Pax8 ze eist (Partner API v1, devx.pax8.com):
1. Klant: een ACTIEF Pax8-bedrijf. Nieuw bedrijf = POST /companies met adres (land ISO-2), telefoon, website, de drie vlaggen en een
   contactpersoon die primair is voor Admin, Billing en Technical (anders blijft het bedrijf Inactive en kan er niet besteld worden).
   Koppeling Autotask-bedrijf <-> Pax8-bedrijf in 'pax8-koppeling'.companies (zelfde als h_pax8).
2. Product: GET /products (hele catalogus 12 uur in het geheugen, op de achtergrond geladen; zoeken via ?search tot hij er is).
3. Bestelopties per product, altijd vers: GET /products/{id}/pricing?companyId= (billingTerm, commitmentTerm, prijzen per staffel),
   /dependencies (verbintenissen met id: commitmentTermId bij requiresCommitment; afhankelijke producten) en /provision-details
   (velden die bij de bestelling horen, bijv. Microsoft: bestaande tenant of nieuwe .onmicrosoft.com-naam en de MCA-acceptatie).
4. Controleren: POST /orders?isMock=true (Pax8 valideert zonder te bestellen). 5. Bestellen: POST /orders (zelfde inhoud).
6. Daarna: abonnementen (GET /subscriptions) aantal wijzigen (PUT {quantity}), opzeggen (DELETE ?cancelDate=), historie.
   Microsoft NCE: binnen 7 dagen na bestellen/verlengen kan minderen of opzeggen nog; daarna pas per einde termijn (Pax8 weigert anders).
Elke bestelling, wijziging en opzegging komt in GEDEELD 'pax8-inkoop-log' (laatste 500) en in het activiteitenlog. Komt een bestelling
uit een licentieaanvraag, dan krijgt de aanvraag de bestelling erbij (`pax8Order`); afronden (contract in Autotask) blijft lic.afronden.
NIET getest met een echte Pax8-koppeling: veldnamen van provision-details/dependencies en het antwoord van /orders worden gelogd.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

from . import h_pax8 as P
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import PAX8_INKOOP_MELDING, is_directie, is_pax8_inkoop, is_sales

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_CAT: dict = {'items': None, 'at': 0.0, 'busy': False, 'error': ''}
_C: dict = {}
LOG_SLEUTEL = 'pax8-inkoop-log'
BILLING = ['Monthly', 'Annual', '2-Year', '3-Year', 'One-Time', 'Trial', 'Activation']
BILLING_NL = {'Monthly': 'per maand', 'Annual': 'per jaar vooraf', '2-Year': 'per 2 jaar', '3-Year': 'per 3 jaar', 'One-Time': 'eenmalig', 'Trial': 'proef',
              'Activation': 'activatie'}


def _eis(c: Ctx) -> None:
    _zet_auth(c)
    if not is_pax8_inkoop(c.staat):
        from .h_pax8contract import offer_vergunning   # sales na een definitieve offerte (sa.offerte.pax8): tijdelijk voor die klant
        if not (is_sales(c.staat) and offer_vergunning(c.staat)):
            raise ApiFout(PAX8_INKOOP_MELDING)
    if not P._sleutels():   # noqa: SLF001
        raise ApiFout('Pax8 is nog niet gekoppeld (Instellingen > Pax8).')


def eis_beheer(c: Ctx) -> None:
    """Aantallen wijzigen, minderen en opzeggen: nooit met de tijdelijke toegang van sales bij een offerte (die is alleen om te bestellen)."""
    from .h_pax8contract import offer_vergunning
    if offer_vergunning(c.staat) and not is_pax8_inkoop(c.staat):
        raise ApiFout(PAX8_INKOOP_MELDING)


def mag_bedrijf(staat) -> bool:
    """Pax8-bedrijf aanmaken (geen bestelling): inkoop, sales en directie (ook vanuit Sales en het bedrijfsvenster)."""
    return is_pax8_inkoop(staat) or is_sales(staat) or is_directie(staat)


def _eis_bedrijf(c: Ctx) -> None:
    _zet_auth(c)
    if not mag_bedrijf(c.staat):
        raise ApiFout('Een Pax8-bedrijf aanmaken is voor inkoop, sales en directie.')
    if not P._sleutels():   # noqa: SLF001
        raise ApiFout('Pax8 is nog niet gekoppeld (Instellingen > Pax8).')


def _ik(c: Ctx) -> tuple[str, str]:
    try:
        acc = c.staat.auth.account or {}
        return str(acc.get('name') or acc.get('username') or ''), str(acc.get('username') or '').lower()
    except Exception:  # noqa: BLE001
        return '', ''


def _fout(e: ApiFout) -> str:
    """Pax8-fout leesbaar: {message, details: [{message}]} uit de tekst halen."""
    t = str(e)
    try:
        j = json.loads(t[t.index('{'):])
        delen = [str(j.get('message') or '')] + [str(d.get('message') or '') for d in (j.get('details') or []) if isinstance(d, dict)]
        tekst = '; '.join(x for x in delen if x)
        if tekst:
            return f'Pax8: {tekst}'
    except (ValueError, AttributeError):
        pass
    berichten = re.findall(r'"message"\s*:\s*"([^"]+)"', t)   # afgekapte JSON: losse berichten eruit halen
    if berichten:
        return 'Pax8: ' + '; '.join(dict.fromkeys(berichten))
    return t


LANDCODE = {'NL': '31', 'BE': '32', 'DE': '49', 'LU': '352', 'FR': '33', 'GB': '44', 'UK': '44', 'ES': '34', 'IT': '39', 'AT': '43', 'CH': '41', 'DK': '45',
            'SE': '46', 'NO': '47', 'PL': '48', 'IE': '353', 'PT': '351', 'US': '1', 'CA': '1'}


def tel_varianten(nummer: str, land: str = 'NL') -> list[str]:
    """v2.161.13: Pax8 weigert telefoonnummers met spaties of streepjes ('Invalid phone number', ook bij +31 299 235 205). Geeft de schrijfwijzen
    om te proberen: internationaal zonder tekens (+31299235205) eerst, dan alleen cijfers met landcode, dan nationaal (0299235205), dan het origineel."""
    t = str(nummer or '').strip()
    t = re.split(r'(?i)\s*(?:toestel|tst\.?|ext\.?|x)\s*\d+$', t)[0]   # toestelnummer eraf
    cijfers = re.sub(r'\D', '', t)
    if not cijfers:
        return [t] if t else []
    lc = LANDCODE.get((land or 'NL').upper()[:2], '31')
    if t.startswith('+'):
        intl = cijfers
    elif cijfers.startswith('00'):
        intl = cijfers[2:]
    elif cijfers.startswith('0'):
        intl = lc + cijfers[1:]
    else:
        intl = cijfers if cijfers.startswith(lc) and len(cijfers) > 9 else lc + cijfers
    nationaal = '0' + intl[len(lc):] if intl.startswith(lc) else ''
    uit = ['+' + intl, intl, nationaal, t]
    return [x for i, x in enumerate(uit) if x and x not in uit[:i]]


VERTALING = [
    ('domain already exists', 'dit websiteadres (domein) staat al bij een ander bedrijf in Pax8'),
    ('website', 'het websiteadres wordt niet geaccepteerd'),
    ('phone', 'het telefoonnummer wordt niet geaccepteerd'),
    ('postal', 'de postcode wordt niet geaccepteerd'),
    ('email', 'het e-mailadres wordt niet geaccepteerd'),
]


def _fout_nl(e: ApiFout) -> str:
    t = _fout(e)
    laag = t.lower()
    for sleutel, nl in VERTALING:
        if sleutel in laag:
            return f'Pax8 weigert: {nl}. ({t.replace("Pax8: ", "")})'
    return t


def _logregel(c: Ctx, soort: str, tekst: str, extra: dict | None = None) -> None:
    """Gedeeld logboek. Faalt nooit: de actie in Pax8 is dan al gedaan en mag niet als mislukt op het scherm komen (dan bestelt iemand nog eens)."""
    from .h_afwijkingen import muteer
    naam, _ = _ik(c)

    def erbij(lijst: list) -> None:
        lijst.append({'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': naam, 'kind': soort, 'text': tekst[:500], **(extra or {})})
        del lijst[:-500]
    try:
        muteer(LOG_SLEUTEL, erbij, list)
    except Exception as e:  # noqa: BLE001
        log.warning('Pax8-logboek niet bijgewerkt: %s', e)
    c.L(tekst)


def _namen() -> dict:
    """{Pax8-bedrijf: naam} voor de melding na een wijziging; niet te lezen = zonder naam (de wijziging zelf is al gedaan)."""
    try:
        return {x['id']: x['name'] for x in _bedrijven_alle()}
    except ApiFout as e:
        log.info('Pax8-bedrijven voor de melding: %s', e)
        return {}


# ---------------------------------------------------------------- catalogus
def _sku(x: dict) -> str:
    """SKU leesbaar: bij Microsoft staat er JSON in vendorSku ('{"productId": "CFQ7TTC0LDPB", ...}'); dan de product-ID."""
    w = x.get('vendorSku') or x.get('sku') or ''
    if isinstance(w, str) and w.strip().startswith('{'):
        try:
            w = json.loads(w)
        except ValueError:
            return ''
    if isinstance(w, dict):
        return str(w.get('productId') or w.get('sku') or w.get('skuId') or '')
    return str(w)


def klant_gebruik(pax8_id: str) -> dict:
    """{productId: {qty, name, soorten: {soortlabel: aantal}}} van wat deze klant nu in Pax8 afneemt (lopende abonnementen)."""
    uit: dict = {}
    if not pax8_id:
        return uit
    for x in _alle_subs():
        if x.get('companyId') != pax8_id or (x.get('status') or '') in ('Cancelled', 'Converted', 'Inactive'):
            continue
        qty = int(float(x.get('quantity') or 0))
        d = uit.setdefault(str(x.get('productId')), {'qty': 0, 'name': x.get('productName') or '', 'soorten': {}})
        s = _soort(x, P.sub_termijn(x))['soort']
        d['qty'] += qty
        d['soorten'][s] = d['soorten'].get(s, 0) + qty
    return uit


def _soorten_lijst(s: dict) -> list:
    return sorted(([k, v] for k, v in s.items()), key=lambda kv: -kv[1])


def _laad_catalogus() -> None:
    try:
        r = P._alle('/products', {'sort': 'name'}, 80)   # noqa: SLF001
        if r:
            P._log_velden('product', r[0])   # noqa: SLF001
        _CAT.update(items=[{'id': x.get('id'), 'name': x.get('name') or '', 'vendor': x.get('vendorName') or '', 'sku': _sku(x),
                            'desc': (x.get('shortDescription') or '')[:240], 'commit': bool(x.get('requiresCommitment'))} for x in r if x.get('id')],
                    at=time.time(), error='')
        log.info('Pax8-inkoop: catalogus geladen (%d producten)', len(_CAT['items']))
    except ApiFout as e:
        _CAT['error'] = str(e)[:200]
    finally:
        _CAT['busy'] = False


def catalogus(wacht: bool = False) -> list | None:
    if _CAT['items'] is not None and time.time() - _CAT['at'] < 43200:
        return _CAT['items']
    if not _CAT['busy']:
        _CAT['busy'] = True
        if wacht:
            _laad_catalogus()
            return _CAT['items']
        threading.Thread(target=_laad_catalogus, daemon=True, name='pax8-catalogus').start()
    return _CAT['items']   # oude lijst (of None) tot de nieuwe binnen is


def _afgenomen() -> dict:
    """{productId: {qty, customers}} van wat Justdata nu afneemt (lopende abonnementen)."""
    uit: dict = {}
    for x in P._alle_abonnementen():   # noqa: SLF001
        d = uit.setdefault(str(x['productId']), {'qty': 0, 'customers': set()})
        d['qty'] += x['qty']
        d['customers'].add(x.get('companyId'))
    return {k: {'qty': v['qty'], 'customers': len(v['customers'])} for k, v in uit.items()}


@api('px.inkoop.catalogus')
def px_inkoop_catalogus(c: Ctx, b: dict) -> dict:
    """{q, vendor, alleenAfgenomen, alleenKlant, companyId}: producten zoeken. Max. 400 regels; leveranciers met aantallen voor het filter.
    Met companyId (Pax8-bedrijf): wat deze klant al afneemt staat bovenaan (meeste licenties eerst), met per termijn het aantal."""
    _eis(c)
    q = str(b.get('q') or '').strip().lower()
    cat = catalogus()
    bron = 'catalogus'
    if cat is None:   # catalogus wordt nog geladen: zoeken via Pax8 zelf
        bron = 'zoeken'
        cat = []
        if len(q) >= 2:
            j = P._req('GET', '/products', params={'search': q, 'page': 0, 'size': 100})   # noqa: SLF001
            cat = [{'id': x.get('id'), 'name': x.get('name') or '', 'vendor': x.get('vendorName') or '', 'sku': _sku(x),
                    'desc': (x.get('shortDescription') or '')[:240], 'commit': bool(x.get('requiresCommitment'))} for x in ((j.get('content') or []) if isinstance(j, dict) else [])]
    try:
        af = _afgenomen()
    except ApiFout:
        af = {}
    try:
        kg = klant_gebruik(str(b.get('companyId') or ''))
    except ApiFout:
        kg = {}
    bekend = {str(x['id']) for x in cat}
    for pid, k in kg.items():   # producten van de klant die (nog) niet in de geladen lijst staan
        if pid not in bekend:
            cat = cat + [{'id': pid, 'name': k['name'], 'vendor': '', 'sku': '', 'desc': '', 'commit': False}]
    woorden = q.split()
    lev = str(b.get('vendor') or '')
    rijen = []
    for x in cat:
        tekst = f"{x['name']} {x['vendor']} {x['sku']}".lower()
        if woorden and not all(w in tekst for w in woorden):
            continue
        a = af.get(str(x['id']))
        k = kg.get(str(x['id']))
        if b.get('alleenAfgenomen') and not a and not k:
            continue
        if b.get('alleenKlant') and not k:
            continue
        rijen.append({**x, 'ownQty': a['qty'] if a else 0, 'ownCustomers': a['customers'] if a else 0,
                      'customerQty': k['qty'] if k else 0, 'customerTerms': _soorten_lijst(k['soorten']) if k else []})
    leveranciers: dict = {}
    for x in rijen:
        leveranciers[x['vendor']] = leveranciers.get(x['vendor'], 0) + 1
    if lev:
        rijen = [x for x in rijen if x['vendor'] == lev]
    rijen.sort(key=lambda x: (-x['customerQty'], -x['ownCustomers'], x['name'].lower()))
    top = sorted(({'id': pid, 'name': next((y['name'] for y in cat if str(y['id']) == pid), k['name']), 'qty': k['qty'], 'terms': _soorten_lijst(k['soorten'])}
                  for pid, k in kg.items() if k['qty'] > 0), key=lambda x: -x['qty'])
    return {'products': rijen[:400], 'total': len(rijen), 'vendors': sorted(leveranciers.items(), key=lambda v: -v[1])[:60], 'source': bron, 'customerTop': top,
            'loading': bool(_CAT['busy']), 'error': _CAT['error']}




@api('px.inkoop.product')
def px_inkoop_product(c: Ctx, b: dict) -> dict:
    """{productId, companyId (Pax8)}: alles wat nodig is om te bestellen, altijd vers uit Pax8."""
    _eis(c)
    pid = str(b['productId'])
    cid = str(b.get('companyId') or '')
    uit: dict = {'productId': pid}
    try:
        p = P._req('GET', f'/products/{pid}') or {}   # noqa: SLF001
        uit.update(name=p.get('name') or '', vendor=p.get('vendorName') or '', sku=_sku(p),
                   desc=p.get('shortDescription') or '', requiresCommitment=bool(p.get('requiresCommitment')))
    except ApiFout:
        x = next((y for y in (catalogus() or []) if str(y['id']) == pid), {})
        uit.update(name=x.get('name') or '', vendor=x.get('vendor') or '', sku=x.get('sku') or '', desc=x.get('desc') or '', requiresCommitment=bool(x.get('commit')))
    pr = P._req('GET', f'/products/{pid}/pricing', params={'companyId': cid} if cid else None) or {}   # noqa: SLF001
    prijzen = (pr.get('content') or []) if isinstance(pr, dict) else (pr or [])
    if prijzen:
        P._log_velden('inkoop-prijs', prijzen[0])   # noqa: SLF001
    try:
        dep = P._req('GET', f'/products/{pid}/dependencies') or {}   # noqa: SLF001
    except ApiFout:
        dep = {}
    verbintenissen = [{'id': x.get('id'), 'term': str(x.get('term') or ''), 'autoRenew': x.get('autoRenew'), 'up': x.get('allowForQuantityIncrease'),
                       'down': x.get('allowForQuantityDecrease'), 'earlyCancel': x.get('allowForEarlyCancellation'), 'fee': x.get('cancellationFeeApplied')}
                      for x in (dep.get('commitmentDependencies') or []) if isinstance(dep, dict)]
    if verbintenissen:
        P._log_velden('inkoop-verbintenis', (dep.get('commitmentDependencies') or [{}])[0])   # noqa: SLF001
    afh = [{'name': g.get('name') or '', 'products': [{'id': y.get('id'), 'name': y.get('name') or ''} for y in (g.get('products') or [])]}
           for g in ((dep.get('productDependencies') or []) if isinstance(dep, dict) else [])]
    inst = P._koppeling()['settings']   # noqa: SLF001
    opties = []
    for i, x in enumerate(prijzen):
        rates = sorted(x.get('rates') or [], key=lambda r: float(r.get('startQuantityRange') or 0))
        commit = str(x.get('commitmentTerm') or '')
        match = next((v for v in verbintenissen if v['term'].strip().lower() == commit.strip().lower()), None)
        if not match and commit and verbintenissen:   # '1-Year' vs '1 Year' e.d.
            norm = lambda s: ''.join(ch for ch in s.lower() if ch.isalnum())   # noqa: E731
            match = next((v for v in verbintenissen if norm(v['term']) == norm(commit)), None)
        buy = rates[0].get('partnerBuyRate') if rates else None
        sell = rates[0].get('suggestedRetailPrice') if rates else None
        if inst.get('verkoop') == 'marge' and buy is not None:
            sell = round(float(buy) * (1 + float(inst.get('marge') or 0) / 100), 2)
        opties.append({'key': f'o{i}', 'billingTerm': x.get('billingTerm') or 'Monthly', 'commitmentTerm': commit, 'months': x.get('commitmentTermInMonths'),
                       'label': _soort({'billingTerm': x.get('billingTerm') or 'Monthly', 'commitmentTerm': {'term': commit, 'termInMonths': x.get('commitmentTermInMonths')}},
                                       P._termijn({'billingTerm': x.get('billingTerm'), 'commitmentTerm': commit}))['soort'],   # noqa: SLF001
                       'billingLabel': BILLING_NL.get(x.get('billingTerm') or '', x.get('billingTerm') or ''),
                       'commitmentTermId': match['id'] if match else None, 'rules': match, 'unit': x.get('unitOfMeasurement') or '', 'type': x.get('type') or '',
                       'buy': buy, 'sell': sell, 'chargeType': rates[0].get('chargeType') if rates else '',
                       'tiers': [{'from': r.get('startQuantityRange'), 'to': r.get('endQuantityRange'), 'buy': r.get('partnerBuyRate'), 'sell': r.get('suggestedRetailPrice')} for r in rates]})
    try:
        pv = P._req('GET', f'/products/{pid}/provision-details') or {}   # noqa: SLF001
    except ApiFout:
        pv = {}
    velden = [_veld_nl({'key': x.get('key'), 'label': x.get('label') or x.get('key'), 'description': x.get('description') or '', 'type': x.get('valueType') or 'Input',
                        'options': x.get('possibleValues') or []}) for x in ((pv.get('content') or []) if isinstance(pv, dict) else []) if x.get('key')]
    if velden:
        log.info('Pax8-inkoop: provisioning-velden %s: %s', uit.get('name'), [v['key'] for v in velden])
    try:
        heeft = (klant_gebruik(cid).get(pid) or {}).get('soorten') or {}
    except ApiFout:
        heeft = {}
    for o in opties:   # wat de klant van dit product al per termijn afneemt
        o['customerQty'] = heeft.get(o['label'], 0)
    standaard, herkomst = _voorinvullen(c, b, velden)
    nodig, proef = _wat_nodig(cid, pid, opties, velden, standaard, bool(uit.get('requiresCommitment')))
    for v in velden:
        v['optional'] = v['key'] not in nodig
    uit.update(options=opties, commitments=verbintenissen, dependencies=afh, provisioning=velden, defaults=standaard, sources=herkomst,
               customerTerms=_soorten_lijst(heeft), check=proef)
    return uit


# Bij een bestaande klant (al Microsoft-abonnementen in Pax8) kent Pax8 de tenant en het akkoord al; dit hoeft dan niet opnieuw.
NIET_BIJ_BESTAAND = {'mpn', 'tenant', 'bestaat', 'domein', 'kvk', 'gdap', 'mca_voornaam', 'mca_achternaam', 'mca_mail', 'mca_tel', 'mca_datum'}


def _wat_nodig(cid: str, pid: str, opties: list, velden: list, standaard: dict, commit: bool) -> tuple[set, str]:
    """Welke gegevens Pax8 echt nodig heeft: een proefbestelling (isMock) met alleen wat de app al weet.
    Lukt die, dan hoeft er niets ingevuld te worden; weigert Pax8, dan alleen de velden die Pax8 noemt. 10 min onthouden."""
    if not velden:
        return set(), 'geen'
    sleutels = {v['key'] for v in velden}
    try:
        bestaand = bool(klant_gebruik(cid)) if cid else False
    except ApiFout:
        bestaand = False
    regel = {v['key'] for v in velden if not (bestaand and (v.get('kind') in NIET_BIJ_BESTAAND or v.get('info')))} - {k for k, w in standaard.items() if w}
    regel = {k for k in regel if not next((v for v in velden if v['key'] == k and v.get('info')), None)}
    if not cid or not opties:
        return regel, 'regel'
    item = _C.get(('nodig', cid, pid))
    if item and time.time() - item[0] < 600 and item[1][0] <= sleutels:
        return item[1]
    o = next((x for x in opties if x.get('commitmentTermId')), None) if commit else None
    o = o or opties[0]
    lijn = {'productId': pid, 'lineItemNumber': 1, 'quantity': 1, 'billingTerm': o.get('billingTerm') or 'Monthly'}
    if o.get('commitmentTermId'):
        lijn['commitmentTermId'] = str(o['commitmentTermId'])
    pd = [{'key': k, 'values': [str(w)]} for k, w in standaard.items() if w not in (None, '') and k in sleutels]
    if pd:
        lijn['provisioningDetails'] = pd
    try:
        P._req('POST', '/orders', params={'isMock': 'true'}, body={'companyId': cid, 'orderedBy': 'Pax8 Partner', 'lineItems': [lijn]})   # noqa: SLF001
        uit = (set(), 'ok')
    except ApiFout as e:
        t = str(e).lower()
        log.info('Pax8-inkoop: proefbestelling zonder extra gegevens geweigerd: %s', _fout(e)[:400])
        genoemd = {v['key'] for v in velden if v['key'].lower() in t or (len(v.get('pax8Label') or '') > 6 and v['pax8Label'].lower() in t)}
        genoemd -= {k for k, w in standaard.items() if w}
        uit = (genoemd, 'velden') if genoemd else (regel, 'regel')
    _C[('nodig', cid, pid)] = (time.time(), uit)
    return uit


PROV_SLEUTEL = 'pax8-provisioning'   # {companies: {pax8CompanyId: {key: waarde}}, partner: {key: waarde}}
_LINK = re.compile(r'<a\b[^>]*href\s*=\s*["\']?([^"\'\s>]+)["\']?[^>]*>(.*?)</a\s*>', re.I | re.S)

# Soorten velden die Pax8 vraagt, herkend op sleutel + label (Pax8 noemt ze per product anders).
# soort: (Nederlandse titel, uitleg, partnerbreed = voor elke klant dezelfde waarde)
SOORTEN = {
    'mpn': ('Partner-ID van Justdata (PLA / MPN ID)', 'Het Partner Location ID van Justdata bij Microsoft. Dit is voor elke klant hetzelfde; de app onthoudt het na de eerste bestelling.', True),
    'tenant': ('Microsoft-tenant van de klant (Tenant ID)', 'De Microsoft 365-omgeving van de klant waar de licenties in komen. Bij een bestaande klant vult de app dit zelf in.', False),
    'bestaat': ('Heeft de klant al Microsoft 365?', 'Bij een bestaande klant: ja. Alleen bij een gloednieuwe klant zonder Microsoft-omgeving maakt Pax8 een nieuwe tenant aan.', False),
    'domein': ('Naam voor de nieuwe tenant (.onmicrosoft.com)', 'Alleen bij een nieuwe klant zonder Microsoft-omgeving: het voorvoegsel van het nieuwe onmicrosoft.com-domein.', False),
    'kvk': ('KvK-nummer van de klant (Company Registration Number)', 'Microsoft vraagt het inschrijvingsnummer van het bedrijf; in Nederland is dat het KvK-nummer (8 cijfers). Na de eerste bestelling onthoudt de app het per klant.', False),
    'gdap': ('Beheerrechten (GDAP) via Pax8', 'Moet Pax8 een GDAP-relatie (beheerrechten op de tenant) voor de klant aanvragen? Justdata regelt GDAP zelf in deze app (klantenoverzicht > GDAP), dus meestal is dat niet nodig. Bij twijfel: neem dezelfde keuze als bij de vorige bestelling.', False),
    'mca_voornaam': ('Voornaam contactpersoon (Microsoft-klantovereenkomst)', 'Wie bij de klant akkoord gaat met de Microsoft Customer Agreement; meestal de contactpersoon van de klant.', False),
    'mca_achternaam': ('Achternaam contactpersoon (Microsoft-klantovereenkomst)', 'Wie bij de klant akkoord gaat met de Microsoft Customer Agreement.', False),
    'mca_mail': ('E-mailadres contactpersoon (Microsoft-klantovereenkomst)', 'E-mailadres van wie akkoord gaat met de Microsoft Customer Agreement.', False),
    'mca_tel': ('Telefoonnummer contactpersoon (Microsoft-klantovereenkomst)', 'Telefoonnummer van wie akkoord gaat met de Microsoft Customer Agreement.', False),
    'mca_datum': ('Datum van akkoord (Microsoft-klantovereenkomst)', 'De datum waarop de klant akkoord ging; standaard vandaag.', False),
    'onderwijs': ('Soort onderwijsklant', 'Onderwijslicenties (Education) mogen alleen naar onderwijsklanten; Microsoft controleert dat. Kies wat de klant is. '
                  'Bij twijfel: een school of opleiding is een onderwijsinstelling. De app onthoudt de keuze per klant.', False),
    'ct_voornaam': ('Voornaam contactpersoon bij de klant', 'Microsoft gebruikt deze contactpersoon voor de controle (bijv. of de klant recht heeft op onderwijslicenties). '
                    'De app vult de (primaire) contactpersoon van de klant in.', False),
    'ct_achternaam': ('Achternaam contactpersoon bij de klant', 'Zie hierboven: de contactpersoon bij de klant voor Microsoft.', False),
    'ct_mail': ('E-mailadres contactpersoon bij de klant', 'Het zakelijke e-mailadres van de contactpersoon; Microsoft kan daar een controle-e-mail naartoe sturen.', False),
    'ct_tel': ('Telefoonnummer contactpersoon bij de klant', 'Telefoonnummer van de contactpersoon bij de klant.', False),
}

# Keuzes bij 'Soort onderwijsklant' in gewone taal (waarde naar Pax8 blijft de Engelse tekst).
ONDERWIJS_NL = (('board', 'Schoolbestuur of administratiekantoor van het onderwijs'), ('administrative', 'Schoolbestuur of administratiekantoor van het onderwijs'),
                ('institution', 'Onderwijsinstelling (school, hogeschool, universiteit, opleiding)'), ('librar', 'Openbare bibliotheek'),
                ('museum', 'Museum'), ('hospital', 'Academisch ziekenhuis'), ('non-profit', 'Non-profit onderwijsorganisatie'))


def _veld_soort(key: str, label: str) -> str:
    k, l = key.lower(), label.lower()
    t = f'{k} {l}'
    if 'mpn' in t or 'pla id' in t or 'partner network' in t or 'partnerid' in k:
        return 'mpn'
    if 'gdap' in t or 'granular' in t:
        return 'gdap'
    if 'registration' in t or 'kvk' in t or 'chamber' in t:
        return 'kvk'
    if 'tenant' in t:
        return 'tenant'
    if 'domain' in t or 'prefix' in t:
        return 'domein'
    if 'exist' in k or 'have a microsoft' in l or 'microsoft account' in l:
        return 'bestaat'
    if 'mca' in t or 'accept' in t:
        if 'first' in t:
            return 'mca_voornaam'
        if 'last' in t:
            return 'mca_achternaam'
        if 'mail' in t:
            return 'mca_mail'
        if 'phone' in t:
            return 'mca_tel'
        if 'date' in t:
            return 'mca_datum'
    if 'education' in t or 'categor' in t or 'academic' in t:
        return 'onderwijs'
    if 'contact' in t or 'first name' in t or 'last name' in t:   # bijv. 'Microsoft Contact First Name' bij onderwijslicenties
        if 'first' in t:
            return 'ct_voornaam'
        if 'last' in t:
            return 'ct_achternaam'
        if 'mail' in t:
            return 'ct_mail'
        if 'phone' in t:
            return 'ct_tel'
    return ''


def _tekst_zonder_html(t: str) -> tuple[str, list]:
    """Pax8 stuurt uitleg met losse HTML (<a href=...>, <br>): maak er leesbare tekst + aparte links van."""
    links = [{'url': u.strip(), 'text': re.sub(r'<[^>]+>', '', x).strip() or u.strip()} for u, x in _LINK.findall(t or '')]
    t = _LINK.sub(lambda m: re.sub(r'<[^>]+>', '', m.group(2)).strip(), t or '')
    t = re.sub(r'<br\s*/?>', ' ', t, flags=re.I)
    t = re.sub(r'<[^>]*>?', '', t)
    t = re.sub(r'https?://\S+', '', t) if links else t
    t = re.sub(r'\s+', ' ', t).replace(' .', '.').strip(' .:-') + ('.' if t.strip() else '')
    gezien, uniek = set(), []
    for x in links:
        if x['url'].startswith('http') and x['url'] not in gezien:
            gezien.add(x['url'])
            uniek.append(x)
    return t, uniek


def _veld_nl(v: dict) -> dict:
    """Voeg een Nederlandse titel en uitleg toe; de (opgeschoonde) tekst van Pax8 blijft beschikbaar als toelichting."""
    soort = _veld_soort(str(v['key']), str(v['label']))
    lab, _ = _tekst_zonder_html(str(v['label']))
    oms, links = _tekst_zonder_html(str(v.get('description') or ''))
    l2, links2 = _tekst_zonder_html(str(v['label']))
    v.update(kind=soort, pax8Label=lab.rstrip('.'), pax8Text=oms, links=links + [x for x in links2 if x not in links])
    if soort in SOORTEN:
        v['title'], v['help'], v['partner'] = SOORTEN[soort]
    else:
        v['title'], v['help'], v['partner'] = lab.rstrip('.'), '', False
    v['options'] = [str(o) for o in v.get('options') or []]
    # Pax8 zet soms een hele HTML-tekst (bijv. uitleg over GDAP of opzegbeleid) als keuzewaarde: leesbaar maken, waarde blijft gelijk.
    labels, extra = [], []
    for o in v['options']:
        tekst, lk = _tekst_zonder_html(o)
        labels.append(tekst or o)
        extra += lk
    if soort == 'onderwijs':
        labels = [next((nl for w, nl in ONDERWIJS_NL if w in o.lower()), lb) for o, lb in zip(v['options'], labels)]
    v['optionLabels'] = labels
    v['links'] = [x for x in v['links'] + [x for x in extra if x not in v['links']] if '${' not in x['url'] and '{' not in x['url']]
    v['info'] = len(v['options']) == 1 and len(labels[0]) > 80   # akkoord/gelezen-veld: één lange tekst
    return v


def _prov_stand() -> dict:
    try:
        d = json.loads(GEDEELD.lees_raw(PROV_SLEUTEL, 300) or '{}')
    except Exception:   # noqa: BLE001
        d = {}
    d.setdefault('companies', {})
    d.setdefault('partner', {})
    return d


def _prov_onthouden(cid: str, lines: list) -> None:
    """Na een geslaagde bestelling: ingevulde gegevens per klant (en partnerbrede zoals het MPN ID) onthouden voor de volgende keer."""
    waarden: dict = {}
    for x in lines or []:
        for k, w in (x.get('provisioning') or {}).items():
            if w not in (None, '', []):
                waarden[str(k)] = w if isinstance(w, str) else str(w[0] if isinstance(w, list) else w)
    if not waarden:
        return
    try:
        with P._lock:   # noqa: SLF001
            d = json.loads(GEDEELD.lees_raw(PROV_SLEUTEL, 0) or '{}')
            d.setdefault('companies', {}).setdefault(cid, {}).update(waarden)
            for k, w in waarden.items():
                if _veld_soort(k, '') == 'mpn':
                    d.setdefault('partner', {})[k] = w
            GEDEELD.schrijf_raw(PROV_SLEUTEL, json.dumps(d, separators=(',', ':')))
    except Exception as e:   # noqa: BLE001
        log.warning('Pax8-inkoop: gegevens niet onthouden: %s', e)


def _uit_orders(orders: list) -> dict:
    """{key: waarde} uit provisioningDetails van bestellingen (nieuwste eerst wint)."""
    uit: dict = {}
    for o in orders:
        for r in o.get('lineItems') or []:
            for pd in r.get('provisioningDetails') or []:
                k, w = pd.get('key'), pd.get('values')
                w = (w[0] if isinstance(w, list) and w else w) if w not in (None, '', []) else None
                if k and w not in (None, '') and k not in uit:
                    uit[str(k)] = str(w)
    return uit


def _vorige_waarden(cid: str) -> dict:
    """Wat bij eerdere bestellingen van deze klant is ingevuld (zoals Pax8 zelf ook doet), 10 min onthouden."""
    if not cid:
        return {}
    item = _C.get(('prov', cid))
    if item and time.time() - item[0] < 600:
        return item[1]
    try:
        j = P._req('GET', '/orders', params={'companyId': cid, 'page': 0, 'size': 50, 'sort': 'createdDate,desc'}) or {}   # noqa: SLF001
        orders = (j.get('content') or []) if isinstance(j, dict) else []
        orders = [o for o in orders if str(o.get('companyId') or cid) == cid]
    except ApiFout:
        orders = []
    try:
        orders += [o for o in _recente_orders() if str(o.get('companyId') or '') == cid and o not in orders]
    except ApiFout:
        pass
    orders.sort(key=lambda o: str(o.get('createdDate') or ''), reverse=True)
    uit = _uit_orders(orders)
    _C[('prov', cid)] = (time.time(), uit)
    return uit


def _recente_orders() -> list:
    """Nieuwste ~1200 bestellingen van alle klanten (ruw, met provisioningDetails), 15 min onthouden."""
    item = _C.get('orders_ruw')
    if item and time.time() - item[0] < 900:
        return item[1]
    r = _nieuwste_orders(6)
    _C['orders_ruw'] = (time.time(), r)
    return r


def _partner_waarden() -> dict:
    """Partnerbrede gegevens (MPN/PLA ID) uit de recente bestellingen van alle klanten, 1 uur onthouden."""
    item = _C.get('prov_partner')
    if item and time.time() - item[0] < 3600:
        return item[1]
    try:
        alle = _uit_orders(_recente_orders())
    except ApiFout:
        alle = {}
    uit = {k: w for k, w in alle.items() if _veld_soort(k, '') == 'mpn'}
    _C['prov_partner'] = (time.time(), uit)
    return uit


def _tenant_van(c: Ctx, b: dict, cid: str) -> str:
    """Tenant-ID via de centrale klantkoppeling (Autotask <-> Microsoft 365 <-> Pax8), anders via domein of naam."""
    try:
        from .h_koppel import klant
        t = klant(c.staat, b.get('autotaskCompanyId'), '', cid, str(b.get('companyName') or ''))['tid']
        if t:
            return t
    except Exception as e:   # noqa: BLE001
        log.info('Pax8-inkoop: klantkoppeling: %s', e)
    at_id = b.get('autotaskCompanyId')
    if at_id not in (None, ''):
        from .h_autotask import _klanten
        for t, k in _klanten().items():   # tenantId -> {companyId, name}
            if isinstance(k, dict) and str(k.get('companyId')) == str(at_id):
                return t
    px = next((x for x in _bedrijven_alle() if x['id'] == cid), {})
    naam = str(b.get('companyName') or px.get('name') or '')
    if not at_id and px:   # automatisch gekoppeld Autotask-bedrijf
        at_px = {v: kk for kk, v in P._koppeling()['companies'].items()}.get(cid)   # noqa: SLF001
        if at_px:
            from .h_autotask import _klanten
            for t, k in _klanten().items():
                if isinstance(k, dict) and str(k.get('companyId')) == str(at_px):
                    return t
    if not naam:
        return ''
    web = _domein(px.get('website'))
    try:
        from .h_rmm import zelfde_naam
        from .context import API
        lijst = getattr(c.staat, 'klanten', None) or (API['customers'](c, {}) or {}).get('customers') or []   # GDAP-klantenoverzicht
        for k in lijst:
            kn = str(k.get('name') or k.get('displayName') or '')
            t = k.get('tenantId') or k.get('id')
            if t and web and web in {_domein(k.get('domain'))} | {_domein(x) for x in (k.get('domains') or [])}:
                return str(t)
            if kn and t and zelfde_naam(kn, naam):
                return str(t)
    except Exception as e:   # noqa: BLE001
        log.info("Pax8-inkoop: tenant op naam niet gevonden: %s", e)
    return ''


def _voorinvullen(c: Ctx, b: dict, velden: list) -> tuple[dict, dict]:
    """Alles wat de app al weet invullen, met de herkomst per veld (getoond in het bestelvenster)."""
    cid = str(b.get('companyId') or '')
    uit = _standaard_velden(c, b, velden)
    herkomst = {k: 'koppeling' for k in uit}
    if 'mca2020EffectiveDate' in uit:
        herkomst['mca2020EffectiveDate'] = 'vandaag'
    stand = _prov_stand()
    eerder = {**(stand['companies'].get(cid) or {})}
    for k, w in _vorige_waarden(cid).items():
        eerder.setdefault(k, w)
    partner = {**_partner_waarden(), **stand['partner']}
    tid = ''
    for v in velden:
        k, soort = v['key'], v.get('kind')
        if soort in ('mca_datum',):
            continue
        if k in eerder and soort not in ('mca_datum',) and (not v['options'] or eerder[k] in v['options']):
            if k not in uit or soort in ('kvk', 'gdap', 'mpn'):
                uit[k], herkomst[k] = eerder[k], 'vorige'
        if soort == 'mpn' and not uit.get(k):
            w = partner.get(k) or next((w for kk, w in partner.items() if _veld_soort(kk, '') == 'mpn'), '')
            if w:
                uit[k], herkomst[k] = w, 'partner'
        if soort in ('mca_voornaam', 'mca_achternaam', 'mca_mail', 'mca_tel', 'ct_voornaam', 'ct_achternaam', 'ct_mail', 'ct_tel') and not uit.get(k):
            pc = b.get('contact') or _primair_contact(b)
            w = pc.get({'voornaam': 'firstName', 'achternaam': 'lastName', 'mail': 'email', 'tel': 'phone'}[soort.split('_')[1]])
            if w:
                uit[k], herkomst[k] = w, 'contact'
        if soort == 'tenant' and not uit.get(k):
            tid = tid or _tenant_van(c, b, cid)
            if tid:
                uit[k], herkomst[k] = tid, 'koppeling'
    # bestaande klant: 'heeft al Microsoft' = ja als er een tenant bekend is
    if any(uit.get(v['key']) for v in velden if v.get('kind') == 'tenant'):
        for v in velden:
            if v.get('kind') == 'bestaat' and not uit.get(v['key']):
                ja = next((o for o in v['options'] if o.lower().startswith('yes')), '')
                if ja:
                    uit[v['key']], herkomst[v['key']] = ja, 'koppeling'
    return uit, herkomst


def _primair_contact(b: dict) -> dict:
    """Primaire contactpersoon van het (gekoppelde) Autotask-bedrijf: voor de Microsoft-klantovereenkomst (MCA)."""
    at_id = b.get('autotaskCompanyId')
    if at_id in (None, ''):
        at_id = {v: kk for kk, v in P._koppeling()['companies'].items()}.get(str(b.get('companyId') or ''))   # noqa: SLF001
    if at_id in (None, ''):
        return {}
    item = _C.get(('prim', str(at_id)))
    if item and time.time() - item[0] < 1800:
        return item[1]
    try:
        from .h_autotask import _at
        r = _at().query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': int(at_id)}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                        ['id', 'firstName', 'lastName', 'emailAddress', 'phone', 'mobilePhone', 'primaryContact'], 100, 200)
    except Exception:   # noqa: BLE001
        r = []
    p = next((x for x in r if x.get('primaryContact') and x.get('emailAddress')), None) or next((x for x in r if x.get('emailAddress')), None) or {}
    uit = {'firstName': p.get('firstName') or '', 'lastName': p.get('lastName') or '', 'email': p.get('emailAddress') or '',
           'phone': p.get('phone') or p.get('mobilePhone') or ''} if p else {}
    _C[('prim', str(at_id))] = (time.time(), uit)
    return uit


def _standaard_velden(c: Ctx, b: dict, velden: list) -> dict:
    """Voorinvullen: Microsoft-tenant van de gekoppelde klant, en de MCA-acceptatie (contactpersoon die gekozen is)."""
    keys = {v['key'] for v in velden}
    uit: dict = {}
    at_id = b.get('autotaskCompanyId')
    tid = ''
    if at_id not in (None, ''):
        from .h_autotask import _klanten
        for t, k in _klanten().items():   # tenantId -> {companyId, name}
            if isinstance(k, dict) and str(k.get('companyId')) == str(at_id):
                tid = t
                break
    if tid:
        if 'msTenantId' in keys:
            uit['msTenantId'] = tid
        ja = next((o for v in velden if v['key'] == 'msCustExists' for o in v['options'] if o.lower().startswith('yes')), '')
        if ja:
            uit['msCustExists'] = ja
    if 'mca2020EffectiveDate' in keys:
        uit['mca2020EffectiveDate'] = date.today().isoformat()
    ct = b.get('contact') or _primair_contact(b)
    for veld, bron in (('mca2020FirstName', 'firstName'), ('mca2020LastName', 'lastName'), ('mca2020Email', 'email'), ('mca2020PhoneNumber', 'phone')):
        if veld in keys and ct.get(bron):
            uit[veld] = str(ct[bron])
    return uit


# ---------------------------------------------------------------- klanten (Pax8-bedrijven)
def _bedrijven_alle(vers: bool = False) -> list[dict]:
    def haal():
        r = P._alle('/companies', {'sort': 'name'}, 40)   # noqa: SLF001
        return [{'id': x.get('id'), 'name': x.get('name') or '', 'status': x.get('status') or 'Active', 'externalId': str(x.get('externalId') or ''),
                 'website': x.get('website') or '', 'city': (x.get('address') or {}).get('city') or '', 'approval': bool(x.get('orderApprovalRequired'))} for x in r]
    return [dict(x) for x in _vers_of_bekend('bedr', haal, vers, 900, 24 * 3600)]   # kopie: px.inkoop.start vult er tellers in


# ---------------------------------------------------------------- Pax8-bedrijven automatisch aan Autotask koppelen
_AUTO: dict = {'at': 0.0, 'busy': False, 'result': None}


def _at_bedrijven() -> list[dict]:
    """Alle actieve Autotask-bedrijven (id, naam, website), 1 uur onthouden."""
    item = _C.get('at_bedr')
    if item and time.time() - item[0] < 3600:
        return item[1]
    from .h_autotask import _at
    r = _at().query('Companies', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'companyName', 'webAddress'], 500, 6000)
    uit = [{'id': int(x['id']), 'name': str(x.get('companyName') or ''), 'web': _domein(x.get('webAddress'))} for x in r if x.get('id') is not None]
    _C['at_bedr'] = (time.time(), uit)
    return uit


def auto_koppelen(vers: bool = False) -> dict:
    """Pax8-bedrijven zonder koppeling aan een Autotask-bedrijf koppelen: eerst op website (domein), dan op naam. Alleen een unieke
    treffer telt; bestaande koppelingen blijven staan. Geeft {linked: [...], open: [...]}."""
    from .h_rmm import zelfde_naam
    at = _at_bedrijven()
    bedr = [x for x in _bedrijven_alle(vers) if str(x.get('status')) != 'Deleted']
    with P._lock:   # noqa: SLF001
        k = P._koppeling(True)   # noqa: SLF001
        al = set(k['companies'].values())
        bezet = {int(a) for a in k['companies'] if str(a).lstrip('-').isdigit()}
        nieuw, open_ = [], []
        for x in bedr:
            if x['id'] in al or (x.get('externalId') or '').isdigit():
                continue
            d = _domein(x.get('website'))
            kand = [a for a in at if d and a['web'] and a['web'] == d and a['id'] not in bezet]
            if len(kand) != 1:
                kand = [a for a in at if a['id'] not in bezet and zelfde_naam(a['name'], x['name'])]
            if len(kand) > 1:   # meerdere: alleen precies dezelfde naam
                kand = [a for a in kand if a['name'].strip().lower() == x['name'].strip().lower()]
            if len(kand) == 1:
                k['companies'][str(kand[0]['id'])] = str(x['id'])
                bezet.add(kand[0]['id'])
                nieuw.append({'pax8': x['name'], 'autotask': kand[0]['name'], 'autotaskId': kand[0]['id']})
            else:
                open_.append({'id': x['id'], 'name': x['name'], 'candidates': [{'id': a['id'], 'name': a['name']} for a in kand[:5]]})
    if nieuw:
        def erbij(stand: dict) -> None:   # wat een collega intussen koppelde blijft staan
            for x in nieuw:
                pid = k['companies'][str(x['autotaskId'])]
                if str(x['autotaskId']) not in stand['companies'] and pid not in stand['companies'].values():
                    stand['companies'][str(x['autotaskId'])] = pid
        P._wijzig(erbij)   # noqa: SLF001
        log.info('Pax8: %d bedrijven automatisch aan Autotask gekoppeld (%d nog open)', len(nieuw), len(open_))
    _AUTO.update(at=time.time(), result={'linked': nieuw, 'open': open_})
    return _AUTO['result']


def _auto_koppelen_achter() -> None:
    if _AUTO['busy'] or time.time() - _AUTO['at'] < 1800:
        return
    _AUTO['busy'] = True

    def doe():
        try:
            auto_koppelen()
        except Exception as e:   # noqa: BLE001
            log.info('Pax8 automatisch koppelen: %s', e)
        finally:
            _AUTO['busy'] = False
    threading.Thread(target=doe, daemon=True, name='pax8-koppelen').start()


@api('px.inkoop.koppel.auto')
def px_inkoop_koppel_auto(c: Ctx, b: dict) -> dict:
    """Nu automatisch koppelen (knop bij 'Niet gekoppeld')."""
    _eis_bedrijf(c)
    _C.pop('at_bedr', None)
    r = auto_koppelen(True)
    return {**r, 'count': len(r['linked'])}


@api('px.inkoop.start')
def px_inkoop_start(c: Ctx, b: dict) -> dict:
    """Pax8-bedrijven met hun Autotask-koppeling en abonnementstellers; start ook het laden van de catalogus."""
    _eis(c)
    catalogus()
    try:
        from .h_pax8opzeggen import uitvoeren_achter
        uitvoeren_achter()   # geplande verlagingen (na de verlenging) uitvoeren
    except Exception as e:   # noqa: BLE001
        log.info('Pax8 gepland: %s', e)
    _auto_koppelen_achter()   # ongekoppelde Pax8-bedrijven op de achtergrond aan Autotask koppelen (eens per half uur)
    k = P._koppeling()   # noqa: SLF001
    omgekeerd = {v: kk for kk, v in k['companies'].items()}
    from .clients import Draden
    with Draden(max_workers=2) as ex:
        f_abo = ex.submit(P._alle_abonnementen)   # noqa: SLF001
        bedr = _bedrijven_alle(bool(b.get('fresh')))
        try:
            abo = f_abo.result()
        except ApiFout:
            abo = []
    per: dict = {}
    for x in abo:
        d = per.setdefault(x.get('companyId'), {'subs': 0, 'qty': 0})
        d['subs'] += 1
        d['qty'] += x['qty']
    for x in bedr:
        at_id = omgekeerd.get(x['id']) or (x['externalId'] if x['externalId'].isdigit() else '')
        x.update(autotaskId=int(at_id) if str(at_id).isdigit() else None, **per.get(x['id'], {'subs': 0, 'qty': 0}))
    naam, mail = _ik(c)
    return {'companies': bedr, 'me': {'name': naam, 'email': mail}, 'catalogLoading': bool(_CAT['busy']), 'catalogCount': len(_CAT['items'] or [])}


@api('px.inkoop.bedrijf.voorstel')
def px_inkoop_bedrijf_voorstel(c: Ctx, b: dict) -> dict:
    """{autotaskCompanyId}: gegevens uit Autotask om een Pax8-bedrijf aan te maken, plus de contactpersonen om uit te kiezen."""
    _eis_bedrijf(c)
    from .h_autotask import _at
    at = _at()
    cid = int(b['autotaskCompanyId'])
    co = at.req('GET', f'Companies/{cid}').get('item') or {}
    if not co:
        raise ApiFout('Dit bedrijf is niet gevonden in Autotask. Vul de gegevens hieronder zelf in.')
    try:
        cts = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': cid}, {'op': 'eq', 'field': 'isActive', 'value': 1}], limiet=200)
    except (ApiFout, AttributeError, TypeError):
        cts = []
    web = str(co.get('webAddress') or '').replace('https://', '').replace('http://', '').strip('/')
    return {'company': {'name': co.get('companyName') or '', 'street': co.get('address1') or '', 'street2': co.get('address2') or '', 'city': co.get('city') or '',
                        'postalCode': co.get('postalCode') or '', 'stateOrProvince': co.get('state') or '', 'country': 'NL', 'phone': co.get('phone') or '',
                        'website': web, 'externalId': str(cid)},
            'contacts': [{'id': x.get('id'), 'firstName': x.get('firstName') or '', 'lastName': x.get('lastName') or '', 'email': x.get('emailAddress') or '',
                          'phone': x.get('phone') or x.get('mobilePhone') or '', 'primary': bool(x.get('primaryContact'))} for x in cts]}


@api('px.inkoop.bedrijf.stand')
def px_inkoop_bedrijf_stand(c: Ctx, b: dict) -> dict:
    """{autotaskCompanyId, name}: staat dit Autotask-bedrijf al in Pax8 (koppeling, externalId of dezelfde naam)? Voor het bedrijfsvenster en Sales."""
    _zet_auth(c)
    if not mag_bedrijf(c.staat) or not P._sleutels():   # noqa: SLF001
        return {'allowed': False}
    cid = str(int(b['autotaskCompanyId'])) if str(b.get('autotaskCompanyId') or '').lstrip('-').isdigit() else ''
    k = P._koppeling()   # noqa: SLF001
    bedr = _bedrijven_alle()
    pid = k['companies'].get(cid) if cid else None
    x = next((y for y in bedr if pid and y['id'] == pid), None) or next((y for y in bedr if cid and y['externalId'] == cid), None)
    if not x and b.get('name'):
        from .h_rmm import zelfde_naam
        x = next((y for y in bedr if zelfde_naam(y['name'], str(b['name']))), None)
        if x:
            return {'allowed': True, 'linked': None, 'match': x, 'canOrder': is_pax8_inkoop(c.staat)}
    return {'allowed': True, 'linked': x, 'canOrder': is_pax8_inkoop(c.staat)}


@api('px.inkoop.bedrijf.koppel')
def px_inkoop_bedrijf_koppel(c: Ctx, b: dict) -> dict:
    """{autotaskCompanyId, pax8Id}: bestaand Pax8-bedrijf aan het Autotask-bedrijf koppelen."""
    _eis_bedrijf(c)
    if not b.get('pax8Id') or b.get('autotaskCompanyId') in (None, ''):
        raise ApiFout('Kies het Pax8-bedrijf en het Autotask-bedrijf.')
    P.koppel_bedrijf(b['autotaskCompanyId'], b['pax8Id'])
    return {'ok': True}


GRATIS_MAIL = ('gmail.', 'hotmail.', 'outlook.', 'live.', 'icloud.', 'yahoo.', 'ziggo.', 'kpnmail.', 'kpnplanet.', 'planet.nl', 'xs4all.', 'home.nl', 'casema.', 'upcmail.', 'msn.')


def _domein(w: str) -> str:
    w = str(w or '').strip().lower()
    for x in ('https://', 'http://'):
        if w.startswith(x):
            w = w[len(x):]
    w = w.split('/')[0].strip()
    return w[4:] if w.startswith('www.') else w


def _website(co: dict, ct: dict) -> str:
    """Pax8 eist een website en accepteert elk domein maar een keer. Leeg = het domein van het e-mailadres van de contactpersoon
    (behalve gratis mail), anders een unieke plaatshouder op naam (voorheen 'n.v.t.': dat gaf bij het tweede bedrijf 'domain already exists')."""
    w = _domein(co.get('website'))
    if w and '.' in w:
        return w
    mail = str(ct.get('email') or '').split('@')[-1].lower().strip()
    if mail and '.' in mail and not any(mail.startswith(g) or g in mail for g in GRATIS_MAIL):
        return mail
    slug = re.sub(r'[^a-z0-9]+', '-', str(co.get('name') or 'klant').lower()).strip('-')[:40] or 'klant'
    return f"{slug}-{str(co.get('externalId') or int(time.time()) % 100000)}.geen-website.nl"


def _bedrijf_met_domein(website: str) -> dict | None:
    d = _domein(website)
    if not d:
        return None
    for x in _bedrijven_alle(True):
        if _domein(x.get('website')) == d:
            return x
    return None


def _post_bedrijf(body: dict, tel_bedrijf: str, tel_contact: str, land: str) -> dict:
    """POST /companies; weigert Pax8 het telefoonnummer, dan de volgende schrijfwijze (tel_varianten) voor bedrijf en contactpersoon. Een geweigerde
    aanvraag maakt niets aan, dus opnieuw proberen is veilig."""
    vb, vc = tel_varianten(tel_bedrijf, land), tel_varianten(tel_contact, land)
    laatste = None
    for i in range(max(len(vb), len(vc), 1)):
        body['phone'] = vb[min(i, len(vb) - 1)] if vb else str(tel_bedrijf).strip()
        body['contacts'][0]['phone'] = vc[min(i, len(vc) - 1)] if vc else str(tel_contact).strip()
        try:
            r = P._req('POST', '/companies', body=body) or {}   # noqa: SLF001
            if i:
                log.info('Pax8-bedrijf: telefoonnummer geaccepteerd in schrijfwijze %d', i + 1)
            return r
        except ApiFout as e:
            if 'phone' not in str(e).lower():
                raise
            laatste = e
            log.info('Pax8-bedrijf: telefoonnummer geweigerd in schrijfwijze %d, volgende proberen', i + 1)
    raise laatste


@api('px.inkoop.bedrijf.nieuw')
def px_inkoop_bedrijf_nieuw(c: Ctx, b: dict) -> dict:
    """{autotaskCompanyId?, company: {...}, contact: {firstName, lastName, email, phone}}: Pax8-bedrijf aanmaken (direct actief: de contactpersoon is
    primair voor Admin, Billing en Technical) en koppelen aan het Autotask-bedrijf."""
    _eis_bedrijf(c)
    co = b.get('company') or {}
    ct = b.get('contact') or {}
    for veld, l in (('name', 'naam'), ('street', 'adres'), ('city', 'plaats'), ('postalCode', 'postcode'), ('phone', 'telefoon')):
        if not str(co.get(veld) or '').strip():
            raise ApiFout(f'Vul de {l} van het bedrijf in (verplicht bij Pax8).')
    for veld, l in (('firstName', 'voornaam'), ('lastName', 'achternaam'), ('email', 'e-mailadres'), ('phone', 'telefoon')):
        if not str(ct.get(veld) or '').strip():
            raise ApiFout(f'Vul de {l} van de contactpersoon in (Pax8 activeert het bedrijf pas met een contactpersoon).')
    land = str(co.get('country') or 'NL').strip().upper()[:2]
    body = {'name': str(co['name']).strip(), 'address': {'street': co['street'].strip(), 'street2': str(co.get('street2') or '').strip() or None, 'city': co['city'].strip(),
                                                          'stateOrProvince': str(co.get('stateOrProvince') or '').strip() or None, 'postalCode': co['postalCode'].strip(), 'country': land},
            'phone': str(co['phone']).strip(), 'website': _website(co, ct), 'billOnBehalfOfEnabled': bool(co.get('billOnBehalfOf', False)),
            'selfServiceAllowed': False, 'orderApprovalRequired': False,
            'contacts': [{'firstName': ct['firstName'].strip(), 'lastName': ct['lastName'].strip(), 'email': ct['email'].strip(), 'phone': str(ct['phone']).strip(),
                          'types': [{'type': t, 'primary': True} for t in ('Admin', 'Billing', 'Technical')]}]}
    if co.get('externalId'):
        body['externalId'] = str(co['externalId'])
    try:
        r = _post_bedrijf(body, co['phone'], ct['phone'], land)
    except ApiFout as e:
        if 'domain already exists' not in str(e).lower():
            raise ApiFout(_fout_nl(e)) from e
        # Het domein staat al in Pax8: dan is dit bedrijf er (meestal) al. Zoek het op en koppel het, in plaats van een fout.
        bestaand = _bedrijf_met_domein(body['website'])
        if bestaand and str(bestaand.get('status')) != 'Deleted':
            if b.get('autotaskCompanyId') not in (None, ''):
                P.koppel_bedrijf(b['autotaskCompanyId'], bestaand['id'])
            _logregel(c, 'bedrijf', f"Pax8: {body['name']} bestond al in Pax8 als {bestaand['name']}; gekoppeld.", {'companyId': bestaand['id']})
            return {'id': bestaand['id'], 'status': bestaand.get('status') or '', 'name': bestaand['name'], 'existing': True}
        if bestaand:
            raise ApiFout(f"Het websiteadres {body['website']} hoort in Pax8 bij het verwijderde bedrijf {bestaand['name']}. Pax8 laat het domein daardoor niet opnieuw "
                          'gebruiken: vul een ander websiteadres in (bijv. met www. ervoor) of vraag Pax8 support het oude bedrijf vrij te geven.') from e
        raise ApiFout(f"Het websiteadres {body['website']} staat al in Pax8 (bij een bedrijf dat de app niet kan zien). Vul een ander websiteadres in of vraag Pax8 support welk bedrijf het is.") from e
    pid = r.get('id')
    if pid and b.get('autotaskCompanyId') not in (None, ''):
        P.koppel_bedrijf(b['autotaskCompanyId'], pid)
    _C.pop('bedr', None)
    P._CACHE.pop('bedrijven', None)   # noqa: SLF001
    _logregel(c, 'bedrijf', f"Pax8: bedrijf {body['name']} aangemaakt ({r.get('status') or 'status onbekend'}).", {'companyId': pid})
    return {'id': pid, 'status': r.get('status') or '', 'name': body['name']}


# ---------------------------------------------------------------- bestellen
def _regels(b: dict) -> list[dict]:
    uit = []
    for i, x in enumerate(b.get('lines') or [], 1):
        qty = int(float(x.get('quantity') or 0))
        if qty < 1:
            raise ApiFout('Elk product moet een aantal van minimaal 1 hebben.')
        r = {'productId': str(x['productId']), 'lineItemNumber': i, 'quantity': qty, 'billingTerm': str(x.get('billingTerm') or 'Monthly')}
        if r['billingTerm'] not in BILLING:
            raise ApiFout(f"Onbekende factureringstermijn: {r['billingTerm']}.")
        if x.get('commitmentTermId'):
            r['commitmentTermId'] = str(x['commitmentTermId'])
        if x.get('parentSubscriptionId'):
            r['parentSubscriptionId'] = str(x['parentSubscriptionId'])
        if x.get('parentLineItemNumber'):
            r['parentLineItemNumber'] = int(x['parentLineItemNumber'])
        pd = [{'key': str(k), 'values': v if isinstance(v, list) else [str(v)]} for k, v in (x.get('provisioning') or {}).items() if v not in (None, '', [])]
        if pd:
            r['provisioningDetails'] = pd
        uit.append(r)
    if not uit:
        raise ApiFout('Kies minstens één product.')
    return uit


def _order_body(c: Ctx, b: dict) -> dict:
    if not b.get('companyId'):
        raise ApiFout('Kies eerst de klant (Pax8-bedrijf).')
    bedr = next((x for x in _bedrijven_alle() if x['id'] == b['companyId']), None)
    if bedr and str(bedr.get('status')) != 'Active':
        raise ApiFout(f"Het Pax8-bedrijf {bedr['name']} is nog niet actief ({bedr.get('status')}): Pax8 vraagt eerst een contactpersoon voor Admin, Billing en Technical.")
    from .h_pax8contract import offer_controle
    offer_controle(c, b)
    _, mail = _ik(c)
    body = {'companyId': str(b['companyId']), 'orderedBy': 'Pax8 Partner', 'lineItems': _regels(b)}
    if mail:
        body['orderedByUserEmail'] = mail
    return body


@api('px.inkoop.controleer')
def px_inkoop_controleer(c: Ctx, b: dict) -> dict:
    """Proefbestelling (isMock=true): Pax8 controleert alles zonder te bestellen."""
    _eis(c)
    body = _order_body(c, b)
    try:
        r = P._req('POST', '/orders', params={'isMock': 'true'}, body=body) or {}   # noqa: SLF001
    except ApiFout as e:
        return {'ok': False, 'error': _fout(e)}
    P._log_velden('order-proef', r)   # noqa: SLF001
    return {'ok': True}


@api('px.inkoop.bestel')
def px_inkoop_bestel(c: Ctx, b: dict) -> dict:
    """{companyId, companyName, lines, requestId?, confirm}: eerst nog een keer controleren (isMock), dan echt bestellen in Pax8."""
    _eis(c)
    if not b.get('confirm'):
        raise ApiFout('Bevestig de bestelling.')
    body = _order_body(c, b)
    rid = str(b.get('requestId') or '')
    if rid:   # audit C4: zelfde controle als bij ophogen/opzeggen, en vastgehouden tot de bestelling klaar is (ook bij twee collega's tegelijk)
        _aanvraag_reserveer(rid, _ik(c)[0])
    onzeker = False
    begin = datetime.now(timezone.utc)
    try:
        try:
            P._req('POST', '/orders', params={'isMock': 'true'}, body=body)   # noqa: SLF001
        except ApiFout as e:
            raise ApiFout(f'Niet besteld: {_fout(e)}') from e
        try:
            r = P._req('POST', '/orders', body=body) or {}   # noqa: SLF001
        except ApiFout as e:
            if not isinstance(e, P.GeenAntwoord) and e.status < 500:
                raise ApiFout(f'Niet besteld: {_fout(e)}') from e
            r = _bestelling_terugzoeken(body, begin)   # geen antwoord: staat hij er toch, dan is het gewoon gelukt
            if not r:
                onzeker = True
                klant = str(b.get('companyName') or '')
                _logregel(c, 'bestelling', f'Pax8: bestelling voor {klant} zonder antwoord van Pax8; niet zeker of hij geplaatst is.', {'companyId': body['companyId'], 'company': klant})
                raise ApiFout('Pax8 gaf geen antwoord op de bestelling. Het is niet zeker of hij geplaatst is: kijk eerst bij Bestelhistorie (Vernieuwen) of in Pax8. '
                              'Bestel pas opnieuw als hij daar over een paar minuten niet staat, anders krijgt de klant dubbele licenties.') from e
    except Exception:
        if rid and not onzeker:   # onzeker: de aanvraag blijft 10 minuten vastgehouden
            _aanvraag_los(rid)
        raise
    P._log_velden('order', r)   # noqa: SLF001
    _prov_onthouden(body['companyId'], b.get('lines') or [])
    _C.pop(('prov', body['companyId']), None)
    oid = r.get('id') or ''
    namen = {str(x['productId']): str(x.get('name') or '') for x in b.get('lines') or []}
    wat = ', '.join(f"{x['quantity']}x {namen.get(x['productId']) or x['productId']}" for x in body['lineItems'])
    aanvraag = ''
    if rid:   # audit C4: direct vastleggen dat deze aanvraag besteld is, zodat hij nooit twee keer besteld wordt
        try:
            aanvraag = _aanvraag_bijwerken(c, rid, oid, wat)
        except Exception as e:  # noqa: BLE001 - de bestelling is gelukt; de aanvraag blijft 10 minuten vastgehouden
            log.warning('Pax8: aanvraag %s na bestellen bijwerken: %s', rid, e)
    klant = str(b.get('companyName') or '')
    _logregel(c, 'bestelling', f"Pax8: besteld voor {klant}: {wat}.", {'orderId': oid, 'companyId': body['companyId'], 'company': klant,
                                                                          'lines': [{'product': namen.get(x['productId']) or '', **{k: x[k] for k in ('productId', 'quantity', 'billingTerm')}} for x in body['lineItems']]})
    for k in ('abo_alle',):
        P._CACHE.pop(k, None)   # noqa: SLF001
    P._CACHE.pop(('abo', body['companyId']), None)   # noqa: SLF001
    _C.pop('subs', None)
    _C.pop('orders', None)
    from .h_pax8contract import verwerken
    naam_ik, _ = _ik(c)
    if b.get('offer'):   # vanuit Sales na een goedgekeurde offerte: het contract is bij 'definitief' al volgens de offerte gemaakt
        contract = f"Contract: de licenties staan al op het contract volgens offerte {b['offer'].get('number') or ''}.".replace('  ', ' ')
    else:
        contract = verwerken(body['companyId'], [{'productId': x.get('productId'), 'productName': x.get('name'), 'billingTerm': x.get('billingTerm'),
                                                  'termLabel': x.get('termLabel'), 'delta': int(x.get('quantity') or 0)} for x in b.get('lines') or []],
                             {'ticketId': b.get('ticketId'), 'ticketNumber': b.get('ticketNumber')}, door=naam_ik, bron='pax8-bestelling')
    klaar = bool(contract) and 'niet aangepast' not in contract
    if aanvraag and klaar:   # contract al bijgewerkt: afronden in Licenties past het niet nog eens aan (audit C9)
        try:
            aanvraag = _aanvraag_bijwerken(c, rid, oid, wat, contract) or aanvraag
        except ApiFout as e:
            log.warning('Pax8: contract bij aanvraag %s niet vastgelegd: %s', rid, e)
            contract += ' Let op: dit staat nog niet bij de licentieaanvraag. Kies bij het afronden daarvan geen dienst of pakket, anders komt het er dubbel op.'
    _ticket_notitie(b, 'Besteld in Pax8', f"Besteld in Pax8 voor {klant}: {wat}." + (f" Bestelnummer {oid}." if oid else '') + (f"\n{contract}" if contract else ''))
    if contract:
        c.L(contract)
    return {'orderId': oid, 'what': wat, 'contract': contract, 'contractDone': klaar, 'request': aanvraag, 'ticketId': b.get('ticketId') or None}


def _bestelling_terugzoeken(body: dict, begin: datetime) -> dict:
    """De bestelling die net zonder antwoord bleef opzoeken: zelfde klant, zelfde producten en aantallen, geplaatst na `begin`. Niet gevonden = {}."""
    zelfde = lambda regels: sorted((str(x.get('productId')), int(float(x.get('quantity') or 0))) for x in regels or [])   # noqa: E731
    for i in range(3):
        time.sleep(3)
        try:
            j = P._req('GET', '/orders', params={'companyId': body['companyId'], 'page': 0, 'size': 50, 'sort': 'createdDate,desc'})   # noqa: SLF001
        except ApiFout as e:
            log.info('Pax8: bestelling terugzoeken: %s', e)
            continue
        for o in (j.get('content') or []) if isinstance(j, dict) else []:
            try:
                op = datetime.fromisoformat(str(o.get('createdDate') or '').replace('Z', '+00:00'))
            except ValueError:
                continue
            op = op if op.tzinfo else op.replace(tzinfo=timezone.utc)
            if str(o.get('companyId')) == body['companyId'] and op >= begin - timedelta(minutes=2) and zelfde(o.get('lineItems')) == zelfde(body['lineItems']):
                log.info('Pax8: bestelling zonder antwoord staat er toch (%s)', o.get('id'))
                return o
    return {}


def _ticket_notitie(b: dict, titel: str, tekst: str) -> None:
    """Vanuit een ticket (directie bestelt zelf): de actie als notitie op het ticket. Tijd en omschrijving regelt de ticketregistratie."""
    if not b.get('ticketId'):
        return
    try:
        from . import h_autotask as A
        A._notitie(A._at(), int(b['ticketId']), titel, tekst, A._instellingen())   # noqa: SLF001
    except Exception as e:   # noqa: BLE001 - de bestelling zelf is gelukt
        log.info('Pax8: notitie op ticket %s mislukt: %s', b.get('ticketId'), e)


def _aanvraag_vrij(rid: str) -> None:
    """v2.135: een aanvraag wordt maar een keer in Pax8 verwerkt (ook als twee collega's tegelijk klikken)."""
    from . import h_licenties as L
    o = next((x for x in L._stand(True) if x.get('id') == rid), None)   # noqa: SLF001
    if not o or o.get('status') == 'afgerond' or o.get('pax8Order'):
        raise ApiFout('Deze aanvraag is al verwerkt of ingetrokken (misschien door een collega). Vernieuw de lijst.')
    if _bezig(o):
        raise ApiFout(f"Deze aanvraag wordt nu in Pax8 besteld door {o['pax8Busy'].get('by') or 'een collega'}. Vernieuw de lijst over een minuut.")


def _bezig(o: dict) -> bool:
    """Wordt de aanvraag nu besteld (hooguit 10 minuten vastgehouden, daarna vervalt het vanzelf)?"""
    x = o.get('pax8Busy') or {}
    return bool(x) and time.time() - float(x.get('ts') or 0) < 600


def _aanvraag_reserveer(rid: str, wie: str) -> None:
    """audit C4: de aanvraag vasthouden zolang de bestelling loopt; een tweede klik (of een collega) krijgt een melding."""
    from . import h_licenties as L

    def doe(lijst: list) -> None:
        o = next((x for x in lijst if x.get('id') == rid), None)
        if not o or o.get('status') == 'afgerond' or o.get('pax8Order'):
            raise ApiFout('Deze aanvraag is al besteld of ingetrokken (misschien door een collega). Vernieuw de lijst.')
        if _bezig(o):
            raise ApiFout(f"Deze aanvraag wordt nu in Pax8 besteld door {o['pax8Busy'].get('by') or 'een collega'}. Vernieuw de lijst over een minuut.")
        o['pax8Busy'] = {'ts': time.time(), 'by': wie}
    L._wijzig(doe)   # noqa: SLF001


def _aanvraag_los(rid: str) -> None:
    from . import h_licenties as L
    try:
        L._wijzig(lambda lijst: [x.pop('pax8Busy', None) for x in lijst if x.get('id') == rid])   # noqa: SLF001
    except Exception as e:  # noqa: BLE001 - vervalt na 10 minuten vanzelf
        log.info('Pax8: aanvraag %s vrijgeven: %s', rid, e)


def _aanvraag_bijwerken(c: Ctx, rid: str, oid: str, wat: str, contract: str = '', meer: bool = False) -> str:
    from . import h_licenties as L
    naam, _ = _ik(c)

    def doe(lijst: list) -> str:
        nonlocal wat, contract
        wat, contract = wat0, contract0   # bij opnieuw proberen (een collega was net eerder) weer van voren af aan
        o = next((x for x in lijst if x.get('id') == rid), None)
        if not o:
            return ''
        if meer:   # er volgt nog een abonnement voor deze aanvraag: onthouden, de aanvraag is nog niet klaar
            o['pax8Deels'] = [*(o.get('pax8Deels') or []), {'what': wat, 'contract': contract}]
            return rid
        eerder = o.pop('pax8Deels', None) or []
        if eerder:
            wat = ' '.join([*(y['what'] for y in eerder), wat])
            contract = ' '.join([*(y['contract'] for y in eerder if y['contract']), contract]).strip()
        o['pax8Order'] = {'id': oid, 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': naam, 'what': wat}
        o.pop('pax8Busy', None)
        if contract and 'niet aangepast' not in contract:   # contract al bijgewerkt bij het bestellen: lic.afronden doet het niet nog eens
            o['pax8Contract'] = contract
        if o.get('status') == 'open':
            o.update(status='opgepakt', pickedBy=naam, pickedAt=datetime.now().strftime('%Y-%m-%d %H:%M'))
        return rid
    wat0, contract0 = wat, contract
    return L._wijzig(doe)   # noqa: SLF001


AANVRAAG_LET_OP = 'Let op: dit is in Pax8 gelukt, maar de licentieaanvraag kon niet worden bijgewerkt. Voer de aanvraag niet nog eens uit.'


def _aanvraag_na(c: Ctx, rid: str, wat: str, contract: str = '', meer: bool = False) -> str:
    """De aanvraag bijwerken na een gelukte wijziging in Pax8. Lukt dat niet, dan een waarschuwing en geen fout (anders gaat iemand het
    opnieuw doen)."""
    try:
        _aanvraag_bijwerken(c, rid, '', wat, contract, meer)
        return ''
    except ApiFout as e:
        log.warning('Pax8: aanvraag %s niet bijgewerkt: %s', rid, e)
        return AANVRAAG_LET_OP


# ---------------------------------------------------------------- abonnementen
def _sub(x: dict, namen: dict) -> dict:
    ct = x.get('commitmentTerm') if isinstance(x.get('commitmentTerm'), dict) else (x.get('commitment') if isinstance(x.get('commitment'), dict) else {})
    t = P.sub_termijn(x)
    eind, berekend = P.termijn_einde(x)
    start = str(x.get('startDate') or x.get('billingStart') or x.get('createdDate') or '')[:10]
    return {'id': x.get('id'), 'companyId': x.get('companyId'), 'company': namen.get(x.get('companyId'), ''), 'productId': x.get('productId'),
            'product': x.get('productName') or '', 'qty': int(float(x.get('quantity') or 0)), 'status': x.get('status') or '', 'billingTerm': x.get('billingTerm') or '',
            'term': t, 'termLabel': _soort(x, t)['soort'], 'commitment': str((ct or {}).get('term') or (x.get('commitmentTerm') if isinstance(x.get('commitmentTerm'), str) else '') or ''),
            'commitmentEnd': eind, 'endEstimated': berekend, 'start': start, 'endingOn': P.loopt_af(x), 'price': x.get('price'), 'cost': x.get('partnerCost'),
            'monthCost': round(float(x.get('partnerCost') or 0) * int(float(x.get('quantity') or 0)) / (12 if x.get('billingTerm') == 'Annual' else 1), 2) if x.get('partnerCost') is not None else None,
            'nceWindow': _binnen_7_dagen(x), 'vendorId': str(x.get('vendorSubscriptionId') or '')}


def _binnen_7_dagen(x: dict) -> bool:
    """Microsoft NCE: binnen 7 dagen na bestellen of verlengen mag minderen/opzeggen nog (start of begin van de lopende termijn;
    een gewone wijziging in Pax8 of de factuurdatum opent het venster niet opnieuw)."""
    for veld in ('startDate', '_verlengd'):
        s = str(x.get(veld) or '')[:10] if veld != '_verlengd' else P.laatste_verlenging(x)
        try:
            if s and date.today() - date.fromisoformat(s) <= timedelta(days=7):
                return True
        except ValueError:
            continue
    return False


@api('px.inkoop.abonnementen')
def px_inkoop_abonnementen(c: Ctx, b: dict) -> dict:
    """Alle abonnementen (ook opgezegd als `cancelled`), met bedrijfsnamen. 5 minuten onthouden."""
    _eis(c)
    r = _alle_subs(bool(b.get('fresh')))
    namen = {x['id']: x['name'] for x in _bedrijven_alle()}
    subs = [_sub(x, namen) for x in r]
    if not b.get('cancelled'):
        subs = [x for x in subs if x['status'] not in ('Cancelled', 'Converted')]
    if b.get('companyId'):
        subs = [x for x in subs if x['companyId'] == b['companyId']]
    return {'subscriptions': subs}


def _sub_vers(sid: str) -> dict:
    try:
        return P._req('GET', f'/subscriptions/{sid}') or {}   # noqa: SLF001
    except ApiFout as e:
        raise ApiFout(_fout(e)) from e


@api('px.inkoop.wijzig')
def px_inkoop_wijzig(c: Ctx, b: dict) -> dict:
    """{id, quantity | delta, requestId?, requestMore?: er volgen nog abonnementen voor dezelfde aanvraag}: aantal van een abonnement aanpassen (direct; Pax8 kent geen wijziging in de toekomst).
    delta (bijv. 1) telt op bij het aantal dat Pax8 nu geeft: zo overschrijf je nooit een wijziging van een collega."""
    _eis(c)
    eis_beheer(c)
    sid = str(b['id'])
    if b.get('requestId'):
        _aanvraag_vrij(str(b['requestId']))
    oud = _sub_vers(sid)
    nieuw = int(float(oud.get('quantity') or 0)) + int(b['delta']) if b.get('delta') else int(float(b.get('quantity') or 0))
    if nieuw < 1:
        raise ApiFout('Minimaal 1. Wil je alles opzeggen, gebruik dan Opzeggen.')
    if nieuw > int(float(oud.get('quantity') or 0)) and (P.loopt_af(oud) or str(oud.get('status') or '') in ('Cancelled', 'Converted')):
        raise ApiFout('Dit abonnement is opgezegd en kan niet worden opgehoogd. Bestel de licentie nieuw.')
    try:
        r = P._req('PUT', f'/subscriptions/{sid}', body={'quantity': nieuw}) or {}   # noqa: SLF001
    except ApiFout as e:
        r = {}
        if 0 < e.status < 500 or nieuw == int(float(oud.get('quantity') or 0)) or int(float(_sub_vers(sid).get('quantity') or 0)) != nieuw:   # geen antwoord, maar wel gewijzigd = gelukt
            raise ApiFout(_fout(e)) from e
    _C.pop('subs', None)
    P._CACHE.pop('abo_alle', None)   # noqa: SLF001
    P._CACHE.pop(('abo', oud.get('companyId')), None)   # noqa: SLF001
    namen = _namen()
    klant = namen.get(oud.get('companyId'), '')
    tekst = f"Pax8: {oud.get('productName') or 'abonnement'} bij {klant} van {int(float(oud.get('quantity') or 0))} naar {nieuw}."
    from .h_pax8contract import verwerken
    naam_ik, _ = _ik(c)
    contract = verwerken(str(oud.get('companyId') or ''), [{'productId': oud.get('productId'), 'productName': oud.get('productName'), 'term': P.sub_termijn(oud),
                                                           'delta': nieuw - int(float(oud.get('quantity') or 0))}],
                         {'ticketId': b.get('ticketId'), 'ticketNumber': b.get('ticketNumber')}, door=naam_ik, bron='pax8-wijziging')
    if contract:
        tekst += f' {contract}'
    _logregel(c, 'wijziging', tekst, {'subscriptionId': sid, 'companyId': oud.get('companyId'), 'company': klant, 'from': oud.get('quantity'), 'to': nieuw})
    _ticket_notitie(b, 'Pax8-abonnement aangepast', tekst)
    if b.get('requestId'):
        tekst = ' '.join(x for x in (tekst, _aanvraag_na(c, str(b['requestId']), tekst, contract, bool(b.get('requestMore')))) if x)
    return {'subscription': _sub({**oud, **r}, namen), 'what': tekst, 'contract': contract}


@api('px.inkoop.opzeggen')
def px_inkoop_opzeggen(c: Ctx, b: dict) -> dict:
    """{id, when: 'nu'|'einde'|'JJJJ-MM-DD', confirm}: abonnement opzeggen (DELETE, optioneel met cancelDate)."""
    _eis(c)
    eis_beheer(c)
    if not b.get('confirm'):
        raise ApiFout('Bevestig het opzeggen.')
    sid = str(b['id'])
    oud = _sub_vers(sid)
    if P.loopt_af(oud):
        raise ApiFout(f"Dit abonnement is al opgezegd en loopt af op {'-'.join(reversed(P.loopt_af(oud).split('-')))}.")
    if str(oud.get('status') or '') in ('Cancelled', 'Converted'):   # tweede klik of een collega: niet nog eens van het contract af
        raise ApiFout('Dit abonnement is al opgezegd en gestopt in Pax8.')
    wanneer = str(b.get('when') or 'nu')
    params = None
    if wanneer == 'einde':
        eind, _ = P.termijn_einde(oud)
        if not eind:
            raise ApiFout('Pax8 geeft geen einddatum van de termijn; kies een datum.')
        wanneer = eind
        ruw_eind = str(((oud.get('commitmentTerm') if isinstance(oud.get('commitmentTerm'), dict) else None)
                        or (oud.get('commitment') if isinstance(oud.get('commitment'), dict) else None) or {}).get('endDate') or '')
        if ruw_eind[:10] == eind and 'T' in ruw_eind:   # precies de einddatum zoals Pax8 hem kent (NCE: alleen die datum mag)
            params = {'cancelDate': ruw_eind}
    if wanneer != 'nu' and not params:
        try:
            d = date.fromisoformat(wanneer[:10])
        except ValueError as e:
            raise ApiFout('Ongeldige datum.') from e
        if d < date.today():
            raise ApiFout('Die datum is al geweest. Kies vandaag of later, of Per direct.')
        params = {'cancelDate': datetime(d.year, d.month, d.day, tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    try:
        P._req('DELETE', f'/subscriptions/{sid}', params=params)   # noqa: SLF001
    except ApiFout as e:   # na een time-out probeert de app het nog eens; een weigering kan dan betekenen dat de eerste poging gelukt was
        if not _opzegging_controleren(sid, wanneer, 1, str(oud.get('endDate') or '')[:10])[0]:
            raise ApiFout(_fout(e)) from e
    eind_vooraf = str(oud.get('endDate') or '')[:10]
    bevestigd, pax8_eind = _opzegging_controleren(sid, wanneer, vooraf=eind_vooraf)
    _C.pop('subs', None)
    P._CACHE.pop('abo_alle', None)   # noqa: SLF001
    P._CACHE.pop(('abo', oud.get('companyId')), None)   # noqa: SLF001
    namen = _namen()
    klant = namen.get(oud.get('companyId'), '')
    tekst = (f"Pax8: {oud.get('productName') or 'abonnement'} ({int(float(oud.get('quantity') or 0))}) bij {klant} opgezegd "
             f"{'per direct' if wanneer == 'nu' else 'per ' + '-'.join(reversed(wanneer[:10].split('-')))}.")
    tekst += (f" Gecontroleerd in Pax8: {'stopt' if wanneer == 'nu' else 'loopt af op'} {'-'.join(reversed(pax8_eind.split('-'))) if pax8_eind else 'vandaag'}."
              if bevestigd else ' LET OP: Pax8 liet de opzegging nog niet zien; de app controleert het opnieuw (Pax8 > Abonnementen > Loopt af).')
    _opzegging_bewaren(oud, klant, wanneer, bevestigd, pax8_eind, b.get('ticketId'), _ik(c)[0], eind_vooraf)
    from .h_pax8contract import verwerken
    naam_ik, _ = _ik(c)
    contract = verwerken(str(oud.get('companyId') or ''), [{'productId': oud.get('productId'), 'productName': oud.get('productName'), 'term': P.sub_termijn(oud),
                                                           'delta': -int(float(oud.get('quantity') or 0))}],
                         {'ticketId': b.get('ticketId'), 'ticketNumber': b.get('ticketNumber')}, None if wanneer == 'nu' else wanneer[:10], naam_ik, 'pax8-opzegging')
    if contract:
        tekst += f' {contract}'
    _logregel(c, 'opzegging', tekst, {'subscriptionId': sid, 'companyId': oud.get('companyId'), 'company': klant, 'date': wanneer})
    _ticket_notitie(b, 'Pax8-abonnement opgezegd', tekst)
    return {'cancelled': True, 'date': wanneer, 'what': tekst, 'confirmed': bevestigd, 'endDate': pax8_eind, 'contract': contract}


OPZEG_SLEUTEL = 'pax8-opzeggingen'   # opzeggingen via de app, met de controle in Pax8


def _opzegging_controleren(sid: str, wanneer: str, pogingen: int = 4, vooraf: str = '') -> tuple[bool, str]:
    """Na DELETE (Pax8 antwoordt alleen 204): lees het abonnement terug. Bevestigd = opgezegd (Cancelled/PendingCancel) of een einddatum
    (endDate) op de gevraagde dag. Een einddatum die er voor het opzeggen al stond (vooraf) bewijst niets bij 'per direct'. Geeft (bevestigd, einddatum volgens Pax8)."""
    for i in range(pogingen):
        try:
            x = _sub_vers(sid)
        except ApiFout:
            x = {}
        st = str(x.get('status') or '')
        e = str(x.get('endDate') or '')[:10]
        if st == 'Cancelled' or (wanneer == 'nu' and st == 'PendingCancel'):
            return True, e
        if e and ((wanneer == 'nu' and e != vooraf) or (wanneer != 'nu' and _dagen_verschil(e, wanneer[:10]) <= 1) or st == 'PendingCancel'):
            return True, e
        if i < pogingen - 1:
            time.sleep(1.5)
    log.warning('Pax8-opzegging %s (%s) nog niet zichtbaar in Pax8', sid, wanneer)
    return False, ''


def _dagen_verschil(a: str, b: str) -> int:
    try:
        return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
    except ValueError:
        return 99


def _opzegging_bewaren(oud: dict, klant: str, wanneer: str, bevestigd: bool, eind: str, ticket, door: str, vooraf: str = '') -> None:
    try:
        with _lock:
            lijst = json.loads(GEDEELD.lees_raw(OPZEG_SLEUTEL, 0) or '[]')
            lijst.append({'id': str(oud.get('id')), 'companyId': oud.get('companyId'), 'company': klant, 'product': oud.get('productName') or '',
                          'qty': int(float(oud.get('quantity') or 0)), 'date': wanneer[:10] if wanneer != 'nu' else date.today().isoformat(),
                          'confirmed': bevestigd, 'pax8End': eind, 'now': wanneer == 'nu', 'before': vooraf, 'by': door, 'ticketId': ticket or None, 'at': datetime.now().strftime('%Y-%m-%d %H:%M')})
            GEDEELD.schrijf_raw(OPZEG_SLEUTEL, json.dumps(lijst[-400:]))
    except Exception as e:   # noqa: BLE001
        log.info('Pax8-opzegging bewaren: %s', e)


def opzeggingen_nacontroleren() -> int:
    """Nog niet bevestigde opzeggingen opnieuw in Pax8 nalezen (achtergrond, vanuit de Pax8-taken)."""
    try:
        lijst = json.loads(GEDEELD.lees_raw(OPZEG_SLEUTEL, 300) or '[]')
    except ValueError:
        return 0
    open_ = [x for x in lijst if not x.get('confirmed') and not x.get('missing')]
    if not open_:
        return 0
    n = 0
    uit = {}
    for x in open_[-30:]:
        ok, e = _opzegging_controleren(x['id'], 'nu' if x.get('now') else x.get('date') or 'nu', 1, x.get('before') or '')
        uit[(x['id'], x.get('at'))] = (ok, e)
        n += ok
    with _lock:
        lijst = json.loads(GEDEELD.lees_raw(OPZEG_SLEUTEL, 0) or '[]')
        for x in lijst:
            r = uit.get((x['id'], x.get('at')))
            if r:
                x['checkedAt'] = datetime.now().strftime('%Y-%m-%d %H:%M')
                if r[0]:
                    x.update(confirmed=True, pax8End=r[1])
        GEDEELD.schrijf_raw(OPZEG_SLEUTEL, json.dumps(lijst[-400:]))
    return n


@api('px.inkoop.historie')
def px_inkoop_historie(c: Ctx, b: dict) -> dict:
    _eis(c)
    try:
        r = P._req('GET', f"/subscriptions/{b['id']}/history") or {}   # noqa: SLF001
    except ApiFout as e:
        raise ApiFout(_fout(e)) from e
    rij = (r.get('content') or []) if isinstance(r, dict) else (r or [])
    return {'history': [{'date': str(x.get('updatedDate') or x.get('createdDate') or x.get('startDate') or '')[:10], 'qty': x.get('quantity'), 'status': x.get('status'),
                         'billingTerm': x.get('billingTerm'), 'price': x.get('price'), 'cost': x.get('partnerCost'), 'product': x.get('productName') or ''} for x in rij]}


# ---------------------------------------------------------------- bestellingen en logboek
@api('px.inkoop.bestellingen')
def px_inkoop_bestellingen(c: Ctx, b: dict) -> dict:
    """Bestellingen uit Pax8 (laatste 600) met klant- en productnamen, plus het eigen logboek (wie deed wat in de app)."""
    _eis(c)
    item = _C.get('orders')
    if item and not b.get('fresh') and time.time() - item[0] < 300:
        r = item[1]
    else:
        r = _nieuwste_orders()
        _C['orders'] = (time.time(), r)
    namen = {x['id']: x['name'] for x in _bedrijven_alle()}
    prod = {str(x['id']): x['name'] for x in (catalogus() or [])}
    try:
        eigen = json.loads(GEDEELD.lees_raw(LOG_SLEUTEL, 60) or '[]')
    except ValueError:
        eigen = []
    via_app = {x.get('orderId'): x for x in eigen if x.get('orderId')}
    orders = []
    for x in r:
        regels = [{'product': prod.get(str(y.get('productId')), str(y.get('productId') or '')), 'qty': y.get('quantity'), 'billingTerm': y.get('billingTerm') or ''}
                  for y in (x.get('lineItems') or [])]
        app = via_app.get(x.get('id'))
        if app and app.get('lines'):
            for reg, a in zip(regels, app['lines']):
                reg['product'] = a.get('product') or reg['product']
        door = (app or {}).get('by') or x.get('orderedByUserEmail') or x.get('orderedBy') or ''
        orders.append({'id': x.get('id'), 'date': str(x.get('createdDate') or '')[:10], 'at': str(x.get('createdDate') or '')[:16].replace('T', ' '),
                       'companyId': x.get('companyId'), 'company': namen.get(x.get('companyId'), ''),
                       'by': door, 'byKind': 'app' if app else _soort_besteller(door), 'lines': regels,
                       'what': ', '.join(f"{y['qty']}x {y['product']}" for y in regels), 'viaApp': bool(app)})
    orders.sort(key=lambda o: o.get('at') or '', reverse=True)
    return {'orders': orders, 'log': list(reversed(eigen))[:300], 'pages': (_C.get('orders_info') or {})}


SYSTEEM = {'systemadmin', 'system', 'system admin', 'pax8', 'pax8 system', 'automation', 'api'}


def _soort_besteller(door: str) -> str:
    """'persoon' (e-mailadres of naam van een medewerker) of 'systeem' (Pax8 zelf: systemadmin, automatisch, koppeling)."""
    w = (door or '').strip().lower()
    if not w or w in SYSTEEM or w.startswith('system') or 'pax8' in w and '@' not in w:
        return 'systeem'
    return 'persoon'


def _nieuwste_orders(n_pag: int = 6) -> list[dict]:
    """De nieuwste bestellingen (max. n_pag x 200). Pax8 geeft /orders standaard oudste eerst: vraag aflopend op datum en
    val terug op de laatste pagina's als Pax8 de sortering negeert. Eerder haalde de app de oudste 600 (alles uit 2024)."""
    j = P._req('GET', '/orders', params={'page': 0, 'size': 200, 'sort': 'createdDate,desc'})   # noqa: SLF001
    eerste = (j.get('content') or []) if isinstance(j, dict) else []
    tot = int(((j.get('page') or {}).get('totalPages') if isinstance(j, dict) else 0) or 0)
    datums = [str(x.get('createdDate') or '') for x in eerste if x.get('createdDate')]
    aflopend = len(datums) < 2 or datums[0] >= datums[-1]
    if tot <= 1:
        paginas = []
    elif aflopend:
        paginas = list(range(1, min(tot, n_pag)))
    else:   # sortering genegeerd: oudste eerst, dus de laatste pagina's ophalen
        eerste = []
        paginas = list(range(max(0, tot - n_pag), tot))
    _C['orders_info'] = {'total': tot, 'sorted': aflopend}
    log.info('Pax8-bestellingen: %s pagina(s), %s', tot, 'aflopend gesorteerd' if aflopend else 'oudste eerst (laatste pagina\'s opgehaald)')
    uit = list(eerste)
    if paginas:
        def pagina(n: int) -> list[dict]:
            r = P._req('GET', '/orders', params={'page': n, 'size': 200, 'sort': 'createdDate,desc' if aflopend else None})   # noqa: SLF001
            return (r.get('content') or []) if isinstance(r, dict) else []
        with ThreadPoolExecutor(max_workers=min(6, len(paginas))) as ex:
            for rij in ex.map(pagina, paginas):
                uit += rij
    gezien, schoon = set(), []
    for x in uit:
        if x.get('id') in gezien:
            continue
        gezien.add(x.get('id'))
        schoon.append(x)
    return schoon


# ---------------------------------------------------------------- klantenoverzicht (alle licenties per klant, verschil met vorige maand)
STAND_SLEUTEL = 'pax8-maandstand'
LOOPTIJD_NL = {'maand': 'maand', '1j': '1 jaar', '2j': '2 jaar', '3j': '3 jaar', 'geen': 'geen'}
BETALING_NL = {'Monthly': 'maand', 'Annual': 'jaar', '2-Year': '2 jaar', '3-Year': '3 jaar', 'One-Time': 'eenmalig', 'Trial': 'proef', 'Activation': 'activatie'}


def _vers_of_bekend(sleutel: str, haal, vers: bool, ttl: int, oud: int = 6 * 3600):
    """Jonger dan ttl = direct; tot `oud` = direct het bekende antwoord en op de achtergrond verversen; anders (of `vers`) live ophalen.
    Gelijktijdige ophaalacties voor dezelfde sleutel worden er één."""
    item = _C.get(sleutel)
    leeftijd = time.time() - item[0] if item else None
    if item and not vers and leeftijd < ttl:
        return item[1]
    slot = _C.setdefault('slot:' + sleutel, threading.Lock())

    def ophalen():
        with slot:
            nu = _C.get(sleutel)
            if nu and nu is not item and time.time() - nu[0] < ttl:   # net door een ander opgehaald
                return nu[1]
            t0 = time.time()
            w = haal()
            _C[sleutel] = (time.time(), w)
            if time.time() - t0 > 1:
                log.info('Pax8 %s opgehaald in %.1f s', sleutel, time.time() - t0)
            return w
    if item and not vers and leeftijd < oud:
        if not slot.locked():
            def achter():
                from .clients import achtergrond
                try:
                    with achtergrond():
                        ophalen()
                except Exception as e:  # noqa: BLE001
                    log.info('Pax8 %s verversen: %s', sleutel, e)
            threading.Thread(target=achter, daemon=True, name=f'pax8-{sleutel}').start()
        return item[1]
    return ophalen()


def _alle_subs(vers: bool = False) -> list[dict]:
    """Alle Pax8-abonnementen (alle statussen, ruw), 5 minuten actueel, tot 6 uur direct + verversen; gedeeld met px.inkoop.abonnementen."""
    def haal():
        r = P._alle('/subscriptions', {}, 80)   # noqa: SLF001
        P.termijnen_vooraf(r)
        return r
    return _vers_of_bekend('subs', haal, vers, 300)


def opwarmen(staat) -> None:
    """Na inloggen (alleen Pax8-inkoop): bedrijven, abonnementen en catalogus alvast ophalen, zodat het Pax8-scherm direct gevuld is."""
    if not is_pax8_inkoop(staat) or not P._sleutels():   # noqa: SLF001
        return
    t0 = time.time()
    catalogus()
    from .clients import Draden
    with Draden(max_workers=2) as ex:   # bedrijven en abonnementen tegelijk
        f = ex.submit(_alle_subs)
        _bedrijven_alle()
        f.result()
    P._alle_abonnementen()   # noqa: SLF001  (uit dezelfde lijst, geen extra ophaalactie)
    try:   # het abonnementenscherm en het overzicht 'wat er nog gaat gebeuren' ook alvast
        from .h_pax8opzeggen import uitvoeren_achter
        uitvoeren_achter()
    except Exception:   # noqa: BLE001
        pass
    log.info('Pax8-inkoop vooraf geladen in %.1f s', time.time() - t0)


def _looptijd(x: dict, term: str) -> str:
    """Verbintenis van een abonnement: maand, 1j, 2j, 3j of geen (eenmalig/proef)."""
    ct = x.get('commitmentTerm')
    tekst = str((ct.get('term') or ct.get('name') or '') if isinstance(ct, dict) else (ct or '')).lower()
    if not tekst and ':' in term:   # echte API: de verbintenis staat in 'commitment'; sub_termijn heeft hem dan al bepaald ('monthly:3-year')
        tekst = term.split(':', 1)[1]
    maanden = (ct.get('termInMonths') if isinstance(ct, dict) else None) or 0
    try:
        maanden = int(maanden)
    except (TypeError, ValueError):
        maanden = 0
    if '3' in tekst and 'year' in tekst or maanden == 36:
        return '3j'
    if '2' in tekst and 'year' in tekst or maanden == 24:
        return '2j'
    if 'year' in tekst or 'annual' in tekst or maanden == 12 or term in ('year', 'yearUpfront'):
        return '1j'
    if x.get('billingTerm') in ('One-Time', 'Trial', 'Activation'):
        return 'geen'
    return 'maand'


def _soort(x: dict, term: str) -> dict:
    lt = _looptijd(x, term)
    bt = x.get('billingTerm') or ('Annual' if term == 'yearUpfront' else 'Monthly')
    betaal = BETALING_NL.get(bt, str(bt).lower())
    label = BETALING_NL.get(bt, bt) if lt == 'geen' else f"{'jaar' if lt == '1j' else LOOPTIJD_NL[lt]}-{betaal}"
    return {'looptijd': lt, 'looptijdLabel': LOOPTIJD_NL[lt], 'betaling': bt, 'betalingLabel': 'per ' + betaal if betaal not in ('eenmalig', 'proef', 'activatie') else betaal,
            'soort': label}


def _maand_eerder(m: str) -> str:
    j, mm = int(m[:4]), int(m[5:7])
    return f'{j - 1}-12' if mm == 1 else f'{j}-{mm - 1:02d}'


def _standen() -> dict:
    try:
        return json.loads(GEDEELD.lees_raw(STAND_SLEUTEL, 300) or '{}')
    except ValueError:
        return {}


def _stand_bewaren(nu: dict) -> None:
    """Stand van deze maand (laatst gezien = eind van de maand) gedeeld bewaren; hooguit eens per 30 minuten, 15 maanden terug."""
    m = date.today().strftime('%Y-%m')
    if time.time() - _C.get('stand_at', 0) < 1800:
        return
    _C['stand_at'] = time.time()
    with _lock:
        try:
            d = json.loads(GEDEELD.lees_raw(STAND_SLEUTEL, 0) or '{}')
        except (ValueError, ApiFout):
            return   # niet vers te lezen: niets overschrijven
        d[m] = {'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'c': nu}
        for k in sorted(d)[:-15]:
            d.pop(k, None)
        GEDEELD.schrijf_raw(STAND_SLEUTEL, json.dumps(d, separators=(',', ':')))


@api('px.inkoop.klanten')
def px_inkoop_klanten(c: Ctx, b: dict) -> dict:
    """Alle Pax8-klanten met alle licenties die ze afnemen, verdeeld naar looptijd en betaalperiode, met het verschil met vorige maand.
    Vorige maand = de bewaarde stand van vorige maand (GEDEELD 'pax8-maandstand', bijgewerkt bij elk overzicht); is die er nog niet,
    dan geschat uit de abonnementen zelf (nieuw deze maand = erbij, deze maand opgezegd = eraf; aantalwijzigingen dan niet zichtbaar)."""
    _eis(c)
    ruw = _alle_subs(bool(b.get('fresh')))
    bedr = _bedrijven_alle(bool(b.get('fresh')))
    namen = {x['id']: x['name'] for x in bedr}
    k = P._koppeling()   # noqa: SLF001
    omgekeerd = {v: kk for kk, v in k['companies'].items()}
    deze = date.today().strftime('%Y-%m')
    vorige = _maand_eerder(deze)
    standen = _standen()
    oud = (standen.get(vorige) or {}).get('c')
    if oud is None:   # oudere maand als er geen stand van vorige maand is
        eerder = [m for m in sorted(standen) if m < deze]
        oud = (standen.get(eerder[-1]) or {}).get('c') if eerder else None
        basis = eerder[-1] if eerder else ''
    else:
        basis = vorige
    geschat = oud is None
    regels: list[dict] = []
    nu: dict = {}
    schat: dict = {}
    for x in ruw:
        st = x.get('status') or ''
        term = P.sub_termijn(x)
        s = _soort(x, term)
        sleutel = f"{x.get('productId')}|{s['looptijd']}|{s['betaling']}"
        qty = int(float(x.get('quantity') or 0))
        cid = x.get('companyId')
        start = str(x.get('startDate') or x.get('createdDate') or '')[:7]
        eind = str(x.get('endDate') or x.get('cancelledDate') or '')[:7]
        actief = st not in ('Cancelled', 'Converted', 'Inactive', 'Deleted')
        if geschat:   # schatting stand vorige maand
            was = (st in ('Cancelled', 'Converted') and eind == deze) or (actief and start and start < deze)
            if was:
                schat.setdefault(cid, {})[sleutel] = schat.get(cid, {}).get(sleutel, 0) + qty
        if not actief:
            continue
        nu.setdefault(cid, {})[sleutel] = nu.get(cid, {}).get(sleutel, 0) + qty
        kost = x.get('partnerCost')
        prijs = x.get('price')
        per = 12 if x.get('billingTerm') == 'Annual' else 36 if x.get('billingTerm') == '3-Year' else 24 if x.get('billingTerm') == '2-Year' else 1
        regels.append({'id': x.get('id'), 'companyId': cid, 'company': namen.get(cid, ''), 'productId': x.get('productId'), 'product': x.get('productName') or '',
                       'qty': qty, 'status': st, 'key': sleutel, **s, 'term': term, 'start': str(x.get('startDate') or '')[:10],
                       **dict(zip(('commitmentEnd', 'endEstimated'), P.termijn_einde(x))),
                       'cancelDate': (af := P.loopt_af(x)), 'endingOn': af,
                       'cost': kost, 'price': prijs, 'nceWindow': _binnen_7_dagen(x),
                       'monthCost': round(float(kost) * qty / per, 2) if kost not in (None, '') else None,
                       'monthPrice': round(float(prijs) * qty / per, 2) if prijs not in (None, '') else None})
    if geschat:
        oud = schat
    if not b.get('noSave'):   # op de achtergrond: het overzicht wacht nooit op SharePoint
        def bewaar(nu=nu):
            try:
                _stand_bewaren(nu)
            except Exception as e:   # noqa: BLE001
                log.info('Pax8-maandstand niet bewaard: %s', e)
        threading.Thread(target=bewaar, daemon=True, name='pax8-stand').start()
    # verschil per regel (product + looptijd + betaling) en per klant
    for r in regels:
        voor = (oud.get(r['companyId']) or {}).get(r['key'], 0)
        r['prev'] = voor
    klanten = []
    alle_cids = set(nu) | {cid for cid in oud if any(oud[cid].values())}
    weg_regels = []
    for cid in alle_cids:
        nu_c, oud_c = nu.get(cid) or {}, oud.get(cid) or {}
        for sl, q in oud_c.items():   # helemaal weg sinds vorige maand
            if q and sl not in nu_c:
                pid, lt, bt = sl.split('|')
                naam = next((y.get('productName') for y in ruw if str(y.get('productId')) == pid and y.get('productName')), '') or pid
                weg_regels.append({'id': f'weg-{cid}-{sl}', 'companyId': cid, 'company': namen.get(cid, ''), 'productId': pid, 'product': naam, 'qty': 0, 'prev': q,
                                   'status': 'Weg', 'key': sl, 'looptijd': lt, 'looptijdLabel': LOOPTIJD_NL.get(lt, lt), 'betaling': bt,
                                   'betalingLabel': 'per ' + BETALING_NL.get(bt, bt), 'soort': f"{'jaar' if lt == '1j' else LOOPTIJD_NL.get(lt, lt)}-{BETALING_NL.get(bt, bt)}",
                                   'gone': True, 'monthCost': 0, 'monthPrice': 0})
        mijn = [r for r in regels if r['companyId'] == cid]
        tot, voor = sum(nu_c.values()), sum(oud_c.values())
        at_id = omgekeerd.get(cid) or next((x['externalId'] for x in bedr if x['id'] == cid and x['externalId'].isdigit()), '')
        status = next((x['status'] for x in bedr if x['id'] == cid), '')
        per_soort: dict = {}
        for r in mijn:
            per_soort[r['soort']] = per_soort.get(r['soort'], 0) + r['qty']
        klanten.append({'id': cid, 'name': namen.get(cid, '') or '(onbekend bedrijf)', 'status': status, 'autotaskId': int(at_id) if str(at_id).isdigit() else None,
                        'qty': tot, 'prev': voor, 'diff': tot - voor, 'products': len({r['productId'] for r in mijn}), 'subs': len(mijn),
                        'monthCost': round(sum(r['monthCost'] or 0 for r in mijn), 2), 'monthPrice': round(sum(r['monthPrice'] or 0 for r in mijn), 2),
                        'perSoort': per_soort, 'changed': sum(1 for sl in set(nu_c) | set(oud_c) if nu_c.get(sl, 0) != oud_c.get(sl, 0)),
                        'pendingCancel': sum(1 for r in mijn if r['status'] == 'PendingCancel')})
    klanten.sort(key=lambda x: x['name'].lower())
    return {'customers': klanten, 'lines': regels + weg_regels, 'month': deze, 'base': basis, 'estimated': geschat,
            'baseAt': (standen.get(basis) or {}).get('at', '') if basis else ''}
