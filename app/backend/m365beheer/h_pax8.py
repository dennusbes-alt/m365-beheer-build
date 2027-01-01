"""Pax8: actuele inkoop- en verkoopprijzen van licenties (maand en jaar), gekoppeld aan de Autotask-diensten, en wat er per
klant in Pax8 loopt naast het Autotask-contract. Bestellen, wijzigen en opzeggen in Pax8: h_pax8inkoop (v2.122, alleen PAX8_INKOOP).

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
from .clients import Draden as ThreadPoolExecutor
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
TERMEN = {'month': 'Maand-maand (maandelijks opzegbaar)', 'year': 'Maand-jaar (jaarcontract, maandelijks gefactureerd)', 'yearUpfront': 'Jaar-jaar (jaarcontract, jaarlijks vooraf)'}
KORT = {'month': 'maand-maand', 'year': 'maand-jaar', 'yearUpfront': 'jaar-jaar'}
STANDAARD = {'autoServices': True, 'autoContracts': False, 'verkoop': 'srp', 'marge': 25}


class GeenAntwoord(ApiFout):
    """Pax8 gaf geen antwoord op een bestelling of een nieuw bedrijf: misschien is het wel verwerkt. Nooit vanzelf herhalen (dubbele bestelling)."""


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
    eenmalig = methode == 'POST' and (params or {}).get('isMock') != 'true'   # bestellen en bedrijf aanmaken: nooit twee keer versturen
    vorige = 0
    for poging in range(4):
        try:
            r = _S.request(methode, API_URL + pad, params=params, json=body, timeout=60,
                           headers={'Authorization': 'Bearer ' + _token(sl, vers=vorige == 401), 'Accept': 'application/json', 'Content-Type': 'application/json'})
            vorige = r.status_code
        except requests.RequestException as e:
            from .h_autotask import _nooit_verstuurd
            if eenmalig and not _nooit_verstuurd(e):
                raise GeenAntwoord(f'Pax8 gaf geen antwoord ({type(e).__name__}). Misschien is het wel verwerkt: kijk dit eerst na in Pax8 voordat je het opnieuw doet.') from e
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
    if eenmalig and r.status_code in (502, 503, 504):
        raise GeenAntwoord(f'Pax8 gaf geen antwoord ({r.status_code}). Misschien is het wel verwerkt: kijk dit eerst na in Pax8 voordat je het opnieuw doet.', r.status_code)
    if r.status_code >= 400:
        raise ApiFout(f'Pax8 {r.status_code}: {r.text[:1500]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _alle(pad: str, params: dict | None = None, max_pag: int = 60) -> list[dict]:
    """Alle pagina's: eerst pagina 0 (geeft totalPages), daarna de rest tegelijk (max. 6; Pax8 staat 1000 aanroepen per minuut toe)."""
    def pagina(n: int) -> list[dict]:
        j = _req('GET', pad, params={**(params or {}), 'page': n, 'size': 200})
        return (j.get('content') or []) if isinstance(j, dict) else []
    j = _req('GET', pad, params={**(params or {}), 'page': 0, 'size': 200})
    uit = (j.get('content') or []) if isinstance(j, dict) else []
    tot = min(int(((j.get('page') or {}).get('totalPages') if isinstance(j, dict) else 0) or 0), max_pag)
    if tot > 1 and uit:
        with ThreadPoolExecutor(max_workers=min(6, tot - 1)) as ex:
            for rij in ex.map(pagina, range(1, tot)):
                uit += rij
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


def _wijzig(fn) -> dict:
    """Koppelingen vers lezen, met fn(k) aanpassen en wegschrijven; was een collega net eerder, dan opnieuw. Geeft de nieuwe stand."""
    from .h_afwijkingen import muteer

    def doe(k: dict) -> dict:
        k.setdefault('services', {})
        k.setdefault('companies', {})
        k['settings'] = {**STANDAARD, **(k.get('settings') or {})}
        fn(k)
        return k
    with _lock:
        return muteer('pax8-koppeling', doe)


def koppel_bedrijf(at_id, pax8_id) -> None:
    """Autotask-bedrijf <-> Pax8-bedrijf (pax8_id leeg = ontkoppelen). Een Pax8-bedrijf hoort bij een Autotask-bedrijf: een oudere koppeling
    gaat eraf, anders komen licenties van deze klant op het contract van het andere bedrijf."""
    a = str(int(at_id))

    def doe(k: dict) -> None:
        for oud in [x for x, p in k['companies'].items() if x == a or (pax8_id and p == str(pax8_id))]:
            k['companies'].pop(oud)
        if pax8_id:
            k['companies'][a] = str(pax8_id)
    _wijzig(doe)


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


_JAAR = re.compile(r'(1|one|een)[- ]?(year|yr|jaar)|annual|yearly|12[- ]?(month|maand|m\b)|\bp1y\b|\b1y\b|jaar', re.I)


_MEERJARIG = re.compile(r'\b([2-9])[- ]?(?:year|yr|jaar|y\b)|\bp([2-9])y\b|\b(24|36|48|60)[- ]?(?:month|maand|m\b)', re.I)


def _jaren(tekst) -> int:
    """Aantal jaren van een meerjarig contract in een termijntekst ('3-Year', 'monthly:3-year', '36 month'), anders 0."""
    m = _MEERJARIG.search(str(tekst or ''))
    return (int(m[1] or m[2]) if m[1] or m[2] else int(m[3]) // 12) if m else 0


def _termijn(p: dict) -> str:
    """Termijn van een prijs of abonnement: 'month' (maand-maand), 'year' (maand-jaar), 'yearUpfront' (jaar-jaar). Alles daarbuiten
    (proef, eenmalig, activatie, 2- en 3-jarig) als 'betaalperiode:verbintenis': daar bestaat geen Autotask-dienst voor."""
    bt = str(p.get('billingTerm') or '').strip().lower()
    ct = str(p.get('commitmentTerm') or '').strip().lower()
    mnd = p.get('commitmentTermInMonths')
    try:
        jaren = _jaren(ct) or (int(mnd) // 12 if mnd is not None and int(mnd) >= 24 else 0)
    except (TypeError, ValueError):
        jaren = 0
    if jaren:
        return f'{bt}:{jaren}-year'
    if bt in ('annual', 'annually', 'yearly', '1-year', 'year'):
        return 'yearUpfront'
    if bt in ('monthly', 'month'):
        try:
            if mnd is not None and int(mnd) >= 12:
                return 'year'
        except (TypeError, ValueError):
            pass
        if _JAAR.search(ct):
            return 'year'
        return 'month'
    return f'{bt}:{ct}'


def termijn_soort(term: str) -> str:
    """'gewoon' (maand-maand, maand-jaar, jaar-jaar: eigen Autotask-dienst), 'proef', 'eenmalig' (ook activatie) of 'lang' (2-/3-jarig of onbekend:
    die zet de app niet zelf op een contract)."""
    if term in TERMEN:
        return 'gewoon'
    bt = str(term or '').split(':')[0].strip().lower()
    return 'proef' if bt == 'trial' else 'eenmalig' if bt in ('one-time', 'onetime', 'activation') else 'lang'


def termijn_naam(term: str) -> str:
    """Korte Nederlandse naam van elke termijn, ook proef, eenmalig en meerjarig."""
    if term in KORT:
        return KORT[term]
    s = termijn_soort(term)
    return s if s != 'lang' else f'{_jaren(term)}-jarig contract' if _jaren(term) else 'onbekende termijn'


_SUB_GELOGD: dict = {}


def _commitment_termen(pid: str) -> dict:
    """{commitmentId: termijntekst} van een product (GET /products/{id}/dependencies), 12 uur onthouden."""
    sleutel = ('dep', pid)
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 43200:
        return item[1]
    uit = {}
    try:
        j = _req('GET', f'/products/{pid}/dependencies') or {}
        for x in (j.get('commitmentDependencies') or []) if isinstance(j, dict) else []:
            if x.get('id'):
                uit[str(x['id'])] = str(x.get('term') or '')
    except ApiFout as e:
        log.info('Pax8-verbintenissen van %s: %s', pid, e)
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def sub_termijn(x: dict) -> str:
    """Termijn van een Pax8-abonnement, robuust: commitmentTerm als tekst of object (term / name / id), anders de verbintenis bij
    het product (dependencies), anders de looptijd (start - einde van de verbintenis >= 300 dagen = jaarcontract)."""
    bt = x.get('billingTerm')
    ct = x.get('commitmentTerm')
    if ct in (None, '', {}) and x.get('commitment') not in (None, '', {}):   # echte API (07-12-2026): veld 'commitment' i.p.v. commitmentTerm
        ct = x.get('commitment')
        if not isinstance(ct, dict) and not re.search(r'year|month|jaar|maand|\d', str(ct), re.I):
            ct = {'id': ct}   # alleen een id: de termijn staat bij het product (dependencies)
    tekst = ''
    cid = ''
    if isinstance(ct, dict):
        tekst = str(ct.get('term') or ct.get('name') or ct.get('commitmentTerm') or '')
        cid = str(ct.get('id') or '')
        if not tekst and ct.get('termInMonths'):
            tekst = f"{ct.get('termInMonths')} month"
    elif ct:
        tekst = str(ct)
    if not tekst and (x.get('commitmentTermId') or cid) and x.get('productId'):
        tekst = _commitment_termen(str(x['productId'])).get(str(x.get('commitmentTermId') or cid), '')
    if not tekst:   # looptijd van de verbintenis
        from datetime import date
        eind = str(((ct.get('endDate') if isinstance(ct, dict) else None) or x.get('commitmentEndDate') or x.get('endDate') or ''))[:10]
        begin = str(x.get('startDate') or x.get('billingStart') or x.get('createdDate') or '')[:10]
        try:
            if eind and begin and (date.fromisoformat(eind) - date.fromisoformat(begin)).days >= 300:
                tekst = '1-Year'
        except ValueError:
            pass
    t = _termijn({'billingTerm': bt, 'commitmentTerm': tekst})
    if not tekst and t == 'month' and x.get('productId'):   # geen termijn in de lijst: de prijs van het abonnement vergelijken met de Pax8-prijzen
        try:
            pr = prijzen(str(x['productId']))
            qty = float(x.get('quantity') or 0) or 1.0
            kand = []
            for w in (x.get('partnerCost'), x.get('price')):
                if w in (None, ''):
                    continue
                for per_stuk in (float(w), float(w) / qty):
                    for term, r in pr.items():
                        for veld in ('buyMonth', 'sellMonth', 'buy', 'sell'):
                            if r.get(veld):
                                kand.append((abs(per_stuk - float(r[veld])) / float(r[veld]), term))
            if kand:
                afw, beste = min(kand)
                if afw < 0.02:
                    t = beste
        except (ApiFout, TypeError, ValueError, ZeroDivisionError):
            pass
    sleutel = (str(bt), type(ct).__name__, str(sorted(ct.keys())) if isinstance(ct, dict) else str(ct)[:30])
    if len(_SUB_GELOGD) < 12 and sleutel not in _SUB_GELOGD:   # hoe Pax8 de termijn teruggeeft (zonder namen of aantallen)
        _SUB_GELOGD[sleutel] = t
        log.info('Pax8-abonnement termijn: billingTerm=%r commitmentTerm=%s -> %s; velden %s', bt,
                 (ct if not isinstance(ct, dict) else {k: ct.get(k) for k in ct if k not in ('id',)}), t, sorted(x.keys()))
    return t



def _plus_maanden(d, n: int):
    from datetime import date as _d
    import calendar
    m = d.month - 1 + n
    j, m = d.year + m // 12, m % 12 + 1
    return _d(j, m, min(d.day, calendar.monthrange(j, m)[1]))


def _maanden_termijn(x: dict) -> int:
    t = sub_termijn(x)
    bt = str(x.get('billingTerm') or '')
    if bt == '3-Year':
        return 36
    if bt == '2-Year':
        return 24
    if _jaren(t):
        return 12 * _jaren(t)
    return 12 if t in ('year', 'yearUpfront') else 1


def termijn_einde(x: dict) -> tuple[str, bool]:
    """Einde van de lopende termijn van een abonnement: (JJJJ-MM-DD, berekend). De echte API geeft 'commitment' {term, endDate}
    (soms 'commitmentTerm'); een verlopen einddatum = automatisch verlengd, dan doorrekenen. Zonder einddatum: berekend uit de
    startdatum (jaarlicentie per jaar, maandlicentie per maand). Leeg als er niets bekend is."""
    from datetime import date as _d
    ct = x.get('commitmentTerm') if isinstance(x.get('commitmentTerm'), dict) else None
    ct = ct or (x.get('commitment') if isinstance(x.get('commitment'), dict) else None) or {}
    vandaag = _d.today()
    if str(x.get('billingTerm') or '') == 'Trial' and x.get('endDate'):   # een proef verlengt niet: gewoon de einddatum uit Pax8
        return str(x['endDate'])[:10], False
    n = _maanden_termijn(x)
    e = str(ct.get('endDate') or x.get('commitmentEndDate') or '')[:10]
    berekend = False
    if not e:
        e = str(x.get('startDate') or x.get('billingStart') or x.get('createdDate') or '')[:10]
        berekend = True
        if not e:
            return '', False
    try:
        d = _d.fromisoformat(e)
    except ValueError:
        return '', False
    if berekend:
        d = _plus_maanden(d, n)
    stappen = 0
    while d <= vandaag and stappen < 600:   # automatisch verlengd: volgende termijn
        d = _plus_maanden(d, n)
        berekend, stappen = True, stappen + 1
    return d.isoformat(), berekend


def loopt_af(x: dict) -> str:
    """Opgezegd maar nog actief: de datum waarop het abonnement stopt (JJJJ-MM-DD), anders ''. Pax8 zet bij een (geplande)
    opzegging `endDate`; status is dan PendingCancel of nog Active met een einddatum in de toekomst."""
    from datetime import date as _d
    st = str(x.get('status') or '')
    if st in ('Cancelled', 'Converted') or str(x.get('billingTerm') or '') == 'Trial':
        return ''
    e = str(x.get('endDate') or '')[:10]
    if st == 'PendingCancel':
        return e or termijn_einde(x)[0]
    return e if e and e >= _d.today().isoformat() else ''


def laatste_verlenging(x: dict) -> str:
    """Begin van de lopende termijn (einde min één termijn): Microsoft laat minderen/opzeggen toe tot 7 dagen daarna."""
    from datetime import date as _d
    e, _ = termijn_einde(x)
    if not e:
        return ''
    return _plus_maanden(_d.fromisoformat(e), -_maanden_termijn(x)).isoformat()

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


def per_jaar(term: str) -> bool:
    """Jaar-jaar (jaarcontract, jaarlijks vooraf) wordt per jaar gefactureerd: in Autotask een jaarprijs en periode 'Yearly' (keuze Justdata)."""
    return term == 'yearUpfront'


def _verkoop_jaar(pr: dict, inst: dict) -> float | None:
    if inst.get('verkoop') == 'marge' and pr.get('buy') is not None:
        return round(float(pr['buy']) * (1 + float(inst.get('marge') or 0) / 100), 2)
    return None if pr.get('sell') is None else round(float(pr['sell']), 2)


def at_prijzen(pr: dict, term: str, inst: dict) -> tuple:
    """(inkoop, verkoop) zoals ze op de Autotask-dienst horen: per jaar bij jaar-jaar, anders per maand."""
    if not pr:
        return None, None
    if per_jaar(term):
        return (None if pr.get('buy') is None else round(float(pr['buy']), 2)), _verkoop_jaar(pr, inst)
    return (None if pr.get('buyMonth') is None else round(float(pr['buyMonth']), 2)), _verkoop(pr, inst)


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
    from .h_pax8inkoop import _sku
    return {'products': [{'id': x.get('id'), 'name': x.get('name') or '', 'vendor': x.get('vendorName') or '', 'sku': _sku(x)}
                         for x in ((j.get('content') or []) if isinstance(j, dict) else [])]}


# ---------------------------------------------------------------- diensten koppelen
_RUIS = {'microsoft', 'ms', '365', 'm365', 'o365', 'office', 'per', 'licentie', 'licenties', 'license', 'gebruiker', 'user', 'jaarcommitment', 'maandelijks', 'opzegbaar',
         'new', 'commerce', 'experience', 'billing', 'billed', 'paid', 'commit', 'term',
         'nce', 'annual', 'monthly', 'jaar', 'maand', 'commitment', 'jaarlijks', 'vooraf', 'betaald', 'month', 'year', 'yearly', 'de', 'het', 'een', 'and', 'en', 'for', 'voor', 'with', 'met'}


def _woorden(t: str) -> set:
    return {w for w in re.findall(r'[a-z0-9+]+', str(t).lower()) if w not in _RUIS}


def _term_uit_naam(n: str) -> str | None:
    """Termijn uit een dienstnaam; bij twijfel (bijv. alleen 'Annual') geen keuze."""
    n = n.lower()
    if re.search(r'jaar-jaar|vooraf|upfront|annual(ly)? (billing|billed|paid)|paid annually|billed annually|jaarlijks (betaald|gefactureerd)', n):
        return 'yearUpfront'
    if re.search(r'maand-jaar|jaarcommitment|annual.{0,30}month|month.{0,30}annual|monthly billing|paid monthly|billed monthly.{0,20}(annual|year)', n):
        return 'year'
    if re.search(r'maand-maand|opzegbaar|monthly|maandelijks|month', n) and not re.search(r'annual|year|jaar', n):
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


def termijnen_vooraf(subs: list[dict]) -> None:
    """Wat sub_termijn per product nodig kan hebben (verbintenissen en prijzen) alvast tegelijk ophalen. Zonder dit vroeg de app per
    product na elkaar de prijzen op (bij Justdata 39-50 s voor het klantenoverzicht)."""
    dep, prijs = set(), set()
    for x in subs:
        pid = str(x.get('productId') or '')
        if not pid or x.get('status') in ('Cancelled', 'Converted'):
            continue
        ct = x.get('commitmentTerm') or x.get('commitment')
        tekst = str((ct.get('term') or ct.get('name') or '') if isinstance(ct, dict) else (ct or ''))
        if re.search(r'year|month|jaar|maand', tekst, re.I):
            continue
        if ct or x.get('commitmentTermId'):
            dep.add(pid)
        if str(x.get('billingTerm') or '').lower() in ('monthly', 'month', ''):
            prijs.add(pid)
    taken = [lambda p=p: _commitment_termen(p) for p in dep] + [lambda p=p: prijzen(p) for p in prijs if not _CACHE.get(('prijs', p))]
    if not taken:
        return
    t0 = time.time()

    def doe(fn):
        try:
            fn()
        except (ApiFout, TypeError, ValueError):
            pass
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(doe, taken))
    log.info('Pax8: termijngegevens van %d producten tegelijk opgehaald in %.1f s', len(dep | prijs), time.time() - t0)


def _alle_abonnementen() -> list[dict]:
    """Alle lopende Pax8-abonnementen van alle klanten (uit _alle_subs, direct): welke producten en termijnen Justdata echt afneemt."""
    item = _CACHE.get('abo_alle')
    if item and time.time() - item[0] < 60:   # afgeleid van de gedeelde lijst (die zelf direct antwoordt en ververst)
        return item[1]
    try:   # dezelfde lijst als het Pax8-scherm (één ophaalactie, bekend = direct, op de achtergrond verversen)
        from .h_pax8inkoop import _alle_subs
        r = [x for x in _alle_subs() if str(x.get('status') or '') not in ('Cancelled', 'Converted')]
    except ApiFout:
        r = _alle('/subscriptions', {'status': 'Active'}, 60)
        termijnen_vooraf(r)
    uit = []
    for x in r:
        t = sub_termijn(x)
        uit.append({'productId': x.get('productId'), 'product': x.get('productName') or '', 'qty': int(x.get('quantity') or 0), 'term': t, 'companyId': x.get('companyId')})
    _CACHE['abo_alle'] = (time.time(), uit)
    return uit


_AT_DIENSTEN: dict = {}


def _at_diensten(at, vers: bool = False) -> list[dict]:
    if _AT_DIENSTEN.get('at') and not vers and time.time() - _AT_DIENSTEN['at'] < 300:
        return _AT_DIENSTEN['lijst']
    lijst = at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitCost', 'unitPrice'], 2000, 2000)
    _AT_DIENSTEN.update(at=time.time(), lijst=lijst)
    return lijst


APP_NAAM = re.compile(r'\((maand-maand|maand-jaar|jaar-jaar|jaarcommitment(, jaarlijks vooraf)?|maandelijks opzegbaar)\)\s*$', re.I)


def app_dienst(naam: str) -> bool:
    """Licentiedienst volgens de afspraak ('<product> (maand-maand)' / '(maand-jaar)' / '(jaar-jaar)', of uit het offertemodel)."""
    return bool(APP_NAAM.search(str(naam or '')))


def _dienst_voorstel(product: str, term: str, diensten: list[dict], bezet: set) -> dict | None:
    """Autotask-dienst met dezelfde naam als het Pax8-product en dezelfde termijn in de naam (anders geen voorstel)."""
    pw = _woorden(product)
    best = None
    for d in diensten:
        if d['id'] in bezet or not app_dienst(d.get('name')):
            continue
        dw = _woorden(d.get('name') or '')
        if pw and pw <= dw and len(dw - pw) <= 2 and _term_uit_naam(d.get('name') or '') == term:
            if not best or len(dw) < len(_woorden(best.get('name') or '')):
                best = d
    return best


@api('px.licenties')
def px_licenties(c: Ctx, b: dict) -> dict:
    """Pax8-producten die Justdata afneemt (uit alle abonnementen + zelf toegevoegd + gekoppeld), per termijn (maand-maand,
    maand-jaar, jaar-jaar) de inkoop- en verkoopprijs, het aantal bij klanten en de gekoppelde Autotask-dienst (of een voorstel)."""
    from . import h_autotask as A
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'products': []}
    at = A._at()
    k = _koppeling()
    inst = k['settings']
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_s = ex.submit(_alle_abonnementen)
        f_d = ex.submit(_at_diensten, at, bool(b.get('fresh')))
        try:
            subs = f_s.result()
        except ApiFout as e:
            subs = []
            log.info('Pax8-abonnementen: %s', e)
        diensten = f_d.result()
    per_id = {d['id']: d for d in diensten}
    producten: dict = {}
    for x in subs:
        p = producten.setdefault(x['productId'], {'id': x['productId'], 'name': x['product'], 'qty': {}, 'klanten': {}})
        p['qty'][x['term']] = p['qty'].get(x['term'], 0) + x['qty']
        p['klanten'].setdefault(x['term'], set()).add(x['companyId'])
    for m in k['services'].values():
        producten.setdefault(m['productId'], {'id': m['productId'], 'name': m.get('productName') or '', 'qty': {}, 'klanten': {}})
    for x in k.get('extraProducts') or []:
        producten.setdefault(x['id'], {'id': x['id'], 'name': x.get('name') or '', 'qty': {}, 'klanten': {}})
    gekoppeld: dict = {}
    for sid, m in k['services'].items():
        gekoppeld.setdefault((m['productId'], m['term']), []).append(int(sid))
    bezet = {int(sid) for sid in k['services']}

    def maak(p):
        try:
            pr = prijzen(p['id'])
        except ApiFout as e:
            return {**p, 'error': str(e)[:140], 'terms': []}
        rijen = []
        for t in ('month', 'year', 'yearUpfront'):
            if t not in pr and not p['qty'].get(t) and not gekoppeld.get((p['id'], t)):
                continue
            x = pr.get(t) or {}
            inkoop, verkoop = at_prijzen(x, t, inst)   # jaar-jaar: per jaar (zo staat het ook in Autotask)
            sids = gekoppeld.get((p['id'], t), [])
            dienst = per_id.get(sids[0]) if sids else None
            voorstel = None if dienst else _dienst_voorstel(p['name'], t, diensten, bezet)
            verschil = bool(dienst and x) and ((inkoop is not None and abs(float(dienst.get('unitCost') or 0) - inkoop) > 0.005)
                                                or (verkoop is not None and abs(float(dienst.get('unitPrice') or 0) - verkoop) > 0.005))
            rijen.append({'term': t, 'label': TERMEN[t], 'short': KORT[t], 'found': bool(x), 'buy': inkoop, 'sell': verkoop,
                          'perYear': per_jaar(t), 'buyMonth': None if x.get('buyMonth') is None else round(float(x['buyMonth']), 2),
                          'sellMonth': _verkoop(x, inst) if x else None,
                          'qty': p['qty'].get(t, 0), 'customers': len(p['klanten'].get(t, set())),
                          'service': {'id': dienst['id'], 'name': dienst.get('name') or '', 'cost': dienst.get('unitCost'), 'price': dienst.get('unitPrice')} if dienst else None,
                          'suggest': {'id': voorstel['id'], 'name': voorstel.get('name') or ''} if voorstel else None, 'differs': verschil})
        return {'id': p['id'], 'name': p['name'], 'terms': rijen, 'total': sum(p['qty'].values()), 'extra': any(x['id'] == p['id'] for x in k.get('extraProducts') or [])}
    with ThreadPoolExecutor(max_workers=6) as ex:
        lijst = list(ex.map(maak, producten.values()))
    lijst.sort(key=lambda p: (-p['total'], p['name'].lower()))
    licentie_diensten = [{'id': d['id'], 'name': d.get('name') or ''} for d in diensten if app_dienst(d.get('name')) or d['id'] in bezet]   # alleen logische opties
    return {'configured': True, 'products': lijst, 'services': sorted(licentie_diensten, key=lambda d: d['name'].lower()), 'settings': inst, 'terms': TERMEN,
            'canEdit': is_directie(c.staat), 'lastSync': GEDEELD.lees_raw('pax8-sync', 600) or ''}


@api('px.dienst.nieuw')
def px_dienst_nieuw(c: Ctx, b: dict) -> dict:
    """{productId, productName, term}: Autotask-dienst '<product> (maand-maand)' e.d. aanmaken met de Pax8-prijzen en koppelen."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_directie(c)
    r = dienst_aanmaken(A._at(), str(b['productId']), str(b.get('productName') or ''), b.get('term'))
    c.L(f"Autotask-dienst {r['name']} aangemaakt en gekoppeld aan Pax8.")
    return r


def dienst_aanmaken(at, product_id: str, product_naam: str, term: str) -> dict:
    """Autotask-dienst '<product> (maand-maand|maand-jaar|jaar-jaar)' met de Pax8-prijzen, en koppelen."""
    from .h_prijzen import _dienst
    if term not in TERMEN:   # nooit een proef, eenmalig of meerjarig product als maand-jaar aanmaken
        raise ApiFout(f'Voor {termijn_naam(term)} maakt de app geen Autotask-dienst; kies maand-maand, maand-jaar of jaar-jaar.')
    b = {'productId': product_id, 'productName': product_naam}
    naam = f"{str(b.get('productName') or '').strip()} ({KORT[term]})"[:150]
    pr = prijzen(str(b['productId'])).get(term) or {}
    k0 = _koppeling()
    inkoop, verkoop = at_prijzen(pr, term, k0['settings'])
    if verkoop is None:   # anders komt de licentie voor EUR 0 op een contract
        raise ApiFout(f'Pax8 geeft geen verkoopprijs voor {product_naam or product_id} ({KORT[term]}); maak deze dienst zelf aan in Autotask en koppel hem.')
    sid = _dienst(at, {'name': naam, 'price': verkoop or 0, 'unit': 'licentie', 'period': 'year' if per_jaar(term) else 'month'}, {})
    if inkoop is not None:
        try:
            at.req('PATCH', 'Services', {'id': sid, 'unitCost': inkoop, **({'unitPrice': verkoop} if verkoop else {})})
        except ApiFout as e:
            log.info('Inkoop nieuwe dienst %s: %s', naam, e)
    _wijzig(lambda k: k['services'].update({str(sid): {'productId': str(b['productId']), 'productName': str(b.get('productName') or '')[:200], 'term': term}}))
    _AT_DIENSTEN.clear()
    log.info('Pax8: Autotask-dienst %s aangemaakt en gekoppeld', naam)
    return {'id': sid, 'name': naam}


@api('px.alles.aanmaken')
def px_alles_aanmaken(c: Ctx, b: dict) -> dict:
    """Voor elk Pax8-product in de lijst en elke termijn met een Pax8-prijs: ontbrekende Autotask-dienst '<product> (maand-maand)'
    e.d. aanmaken met de Pax8-prijzen en koppelen (directie). Bestaande koppelingen blijven."""
    _zet_auth(c)
    _eis_directie(c)
    lijst = px_licenties(c, {'fresh': True}).get('products') or []
    gemaakt, fouten = 0, []
    for prod in lijst:
        for t in prod['terms']:
            if t['service'] or not t['found']:
                continue
            try:
                if t.get('suggest'):
                    px_koppel(c, {'items': [{'serviceId': t['suggest']['id'], 'productId': prod['id'], 'productName': prod['name'], 'term': t['term']}]})
                else:
                    px_dienst_nieuw(c, {'productId': prod['id'], 'productName': prod['name'], 'term': t['term']})
                gemaakt += 1
            except ApiFout as e:
                fouten.append(f"{prod['name']} ({t['short']}): {str(e)[:100]}")
    c.L(f'Pax8: {gemaakt} Autotask-dienst(en) aangemaakt of gekoppeld.')
    return {'done': gemaakt, 'errors': fouten}


def _onzin(at) -> list[dict]:
    """Licentieachtige Autotask-diensten die niets met de afspraak te maken hebben: niet gekoppeld aan Pax8, niet volgens het
    naampatroon van de app, geen Kaseya-dienst, geen pakketonderdeel en op geen enkel lopend contract."""
    from .h_contracten import _actief
    from .h_kaseya import is_pakketonderdeel, service_ids
    k = _koppeling()
    bezet = {int(sid) for sid in k['services']} | set(service_ids())
    kand = [d for d in _at_diensten(at, True) if d['id'] not in bezet and _licentieachtig(d.get('name') or '')
            and not app_dienst(d.get('name')) and not is_pakketonderdeel(d.get('name')) and not str(d.get('name') or '').startswith('Kaseya - ')]
    if not kand:
        return []
    actief = {x['id'] for x in at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 5000, 5000)}
    gebruikt = set()
    for i in range(0, len(kand), 200):
        for x in at.query('ContractServices', [{'op': 'in', 'field': 'serviceID', 'value': [d['id'] for d in kand[i:i + 200]]}], ['serviceID', 'contractID'], 5000, 5000):
            if x.get('contractID') in actief:
                gebruikt.add(x.get('serviceID'))
    return [{'id': d['id'], 'name': d.get('name') or '', 'onContract': d['id'] in gebruikt} for d in kand]


@api('px.opruimen')
def px_opruimen(c: Ctx, b: dict) -> dict:
    """{doen?, ids?}: zonder 'doen' alleen de lijst (wat zou worden opgeruimd); met 'doen' de gekozen diensten op inactief in
    Autotask (omkeerbaar; Autotask kan diensten niet verwijderen). Diensten die nog op een lopend contract staan worden overgeslagen."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_directie(c)
    at = A._at()
    lijst = _onzin(at)
    if not b.get('doen'):
        return {'candidates': lijst}
    ids = {int(i) for i in b.get('ids') or []}
    n, fouten = 0, []
    for d in lijst:
        if d['id'] in ids and not d['onContract']:
            try:
                at.req('PATCH', 'Services', {'id': d['id'], 'isActive': False})
                n += 1
            except ApiFout as e:
                fouten.append(f"{d['name']}: {str(e)[:100]}")
    _AT_DIENSTEN.clear()
    c.L(f'{n} oude/onjuiste licentiedienst(en) in Autotask op inactief gezet.')
    return {'done': n, 'errors': fouten}


def keuzes(at) -> list[dict]:
    """De licenties zoals ze nu in Autotask staan: per Pax8-product de gekoppelde (actieve) diensten per termijn, met prijzen.
    Gebruikt door licentie aanvragen, licentie afronden, contract samenstellen (Sales) en het bedrijfsvenster."""
    if not _sleutels():
        return []
    k = _koppeling()
    actief = {d['id']: d for d in _at_diensten(at)}
    per: dict = {}
    for sid, m in k['services'].items():
        d = actief.get(int(sid))
        if not d:   # dienst verwijderd of inactief in Autotask
            continue
        per.setdefault(m['productId'], {'productId': m['productId'], 'name': m.get('productName') or '', 'terms': []})['terms'].append(
            {'term': m['term'], 'label': TERMEN.get(m['term'], m['term']), 'short': KORT.get(m['term'], m['term']), 'serviceId': d['id'],
             'serviceName': d.get('name') or '', 'sell': d.get('unitPrice'), 'buy': d.get('unitCost'), 'perYear': per_jaar(m['term'])})
    volgorde = {'month': 0, 'year': 1, 'yearUpfront': 2}
    for p in per.values():
        p['terms'].sort(key=lambda t: volgorde.get(t['term'], 9))
    return sorted(per.values(), key=lambda p: p['name'].lower())


@api('px.keuze')
def px_keuze(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'products': []}
    return {'configured': True, 'products': keuzes(A._at())}


@api('px.product.toevoegen')
def px_product_toevoegen(c: Ctx, b: dict) -> dict:
    """{id, name, remove?}: Pax8-product in de lijst zetten (ook zonder lopende abonnementen), of eruit halen."""
    _zet_auth(c)
    _eis_directie(c)

    def zet(k: dict) -> None:
        lijst = [x for x in k.get('extraProducts') or [] if x['id'] != str(b['id'])]
        if not b.get('remove'):
            lijst.append({'id': str(b['id']), 'name': str(b.get('name') or '')[:200]})
        k['extraProducts'] = lijst
    _wijzig(zet)
    gemaakt, fouten = [], []
    if not b.get('remove'):   # meteen per termijn een Autotask-dienst, zodat hij overal te kiezen is
        from . import h_autotask as A
        at = A._at()
        al = {m['term'] for m in _koppeling()['services'].values() if m['productId'] == str(b['id'])}
        for t in [t for t in ('month', 'year', 'yearUpfront') if t in prijzen(str(b['id'])) and t not in al]:
            try:
                gemaakt.append(dienst_aanmaken(at, str(b['id']), str(b.get('name') or ''), t)['name'])
            except ApiFout as e:
                log.info('Pax8-product toevoegen, dienst %s: %s', t, e)
                fouten.append(f'{KORT[t]}: {str(e)[:120]}')
    return {'created': gemaakt, 'errors': fouten}


def _eis_directie(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Pax8-koppelingen en prijzen beheren doet de directie.')


@api('px.koppel')
def px_koppel(c: Ctx, b: dict) -> dict:
    """{items: [{serviceId, productId|null, productName, term}]}: dienst aan een Pax8-product + termijn koppelen (null = ontkoppelen)."""
    _zet_auth(c)
    _eis_directie(c)

    def zet(k: dict) -> None:
        for x in b.get('items') or []:
            if x.get('productId') and x.get('term') not in TERMEN:
                raise ApiFout(f"{termijn_naam(x.get('term') or '')} hoort niet bij een Autotask-dienst; kies maand-maand, maand-jaar of jaar-jaar.")
            sid = str(int(x['serviceId']))
            if not x.get('productId'):
                k['services'].pop(sid, None)
            else:
                for oud, m in list(k['services'].items()):   # één dienst per product + termijn
                    if oud != sid and m['productId'] == str(x['productId']) and m['term'] == x.get('term'):
                        k['services'].pop(oud, None)
                k['services'][sid] = {'productId': str(x['productId']), 'productName': str(x.get('productName') or '')[:200],
                                      'term': x['term']}
    k = _wijzig(zet)
    c.L(f"Pax8: {len(b.get('items') or [])} dienst(en) gekoppeld/bijgewerkt.")
    return {'mapped': len(k['services'])}


@api('px.instellingen')
def px_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    s = b.get('settings') or {}
    try:
        marge = max(0.0, float(str(s.get('marge') or 0).replace(',', '.')))
    except ValueError as e:
        raise ApiFout('Vul bij de marge een getal in (procenten).') from e
    nieuw = {'autoServices': bool(s.get('autoServices', True)), 'autoContracts': bool(s.get('autoContracts', False)),
             'verkoop': 'marge' if s.get('verkoop') == 'marge' else 'srp', 'marge': marge}
    k = _wijzig(lambda k: k.update(settings=nieuw))
    c.L('Pax8-instellingen opgeslagen.')
    return {'settings': k['settings']}


_PERIODE_GEMELD: set = set()
GEZET = 'pax8-contractprijs'   # {contractregel: [prijs die de app zette, prijs die Autotask toen liet lezen]}


def _gezet(vers: bool = False) -> dict:
    try:
        return json.loads(GEDEELD.lees_raw(GEZET, 0 if vers else 300) or '{}')
    except ValueError:
        return {}


def bijwerken(at, contracten: bool = False, ids: list | None = None, vanzelf: bool = False) -> dict:
    """Inkoop- en verkoopprijs van de gekoppelde Autotask-diensten gelijk aan Pax8; optioneel ook de prijs op lopende contracten.
    vanzelf = de dagelijkse ronde: een contractprijs die de app al zo zette, zet hij niet elke dag opnieuw (Autotask geeft de
    aangepaste prijs van een contractregel niet terug, dus dat is niet na te lezen)."""
    k = _koppeling()
    inst = k['settings']
    doel = {sid: m for sid, m in k['services'].items() if not ids or int(sid) in {int(i) for i in ids}}
    if not doel:
        return {'services': 0, 'contracts': 0, 'errors': [], 'notes': []}
    srv = {str(s['id']): s for s in at.query('Services', [{'op': 'in', 'field': 'id', 'value': [int(i) for i in doel][:500]}], ['id', 'name', 'unitCost', 'unitPrice', 'periodType'], 500)}
    from .h_contracten import _label
    jaarlijks = _label(at, 'Services', 'periodType', r'year|annual|jaar')
    fouten, let_op, n_srv, n_con = [], [], 0, 0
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
        inkoop, verkoop = at_prijzen(pr, m['term'], inst)   # jaar-jaar: jaarprijs
        nieuw[int(sid)] = verkoop
        s = srv.get(sid) or {}
        if s and per_jaar(m['term']) and jaarlijks is not None and str(s.get('periodType')) != str(jaarlijks):
            # de periode van een bestaande dienst is in Autotask niet te wijzigen: melden, niet elke dag opnieuw proberen
            let_op.append(f"{s.get('name') or sid}: jaarprijs, maar de periode in Autotask is niet Yearly (alleen in Autotask te herstellen met een nieuwe dienst)")
            if sid not in _PERIODE_GEMELD:
                _PERIODE_GEMELD.add(sid)
                log.info('Pax8-prijzen, let op: %s', let_op[-1])
        if (inkoop is not None and abs(float(s.get('unitCost') or 0) - inkoop) > 0.005) or (verkoop is not None and abs(float(s.get('unitPrice') or 0) - verkoop) > 0.005):
            try:
                at.req('PATCH', 'Services', {'id': int(sid), **({'unitCost': inkoop} if inkoop is not None else {}), **({'unitPrice': verkoop} if verkoop is not None else {})})
                n_srv += 1
            except ApiFout as e:
                fouten.append(f"{s.get('name') or sid}: {str(e)[:100]}")
    if contracten and nieuw:
        from .h_contracten import _actief
        try:
            actief = {x['id'] for x in at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 5000, 5000)}
            cs = at.query('ContractServices', [{'op': 'in', 'field': 'serviceID', 'value': list(nieuw)[:500]}], ['id', 'contractID', 'serviceID', 'unitPrice'], 5000, 5000)   # adjustedPrice niet op te vragen
        except ApiFout as e:
            cs, actief = [], set()
            fouten.append(f'contracten: {str(e)[:100]}')
        al, gezet = _gezet(), {}
        for x in cs:
            prijs = nieuw.get(x.get('serviceID'))
            gelezen = float(x.get('adjustedPrice') if x.get('adjustedPrice') is not None else (x.get('unitPrice') or 0))
            if prijs is None or x.get('contractID') not in actief or abs(gelezen - prijs) <= 0.005:
                continue
            if vanzelf and al.get(str(x['id'])) == [round(prijs, 2), round(gelezen, 2)]:   # al zo gezet, en sindsdien is er niets veranderd
                continue
            try:
                try:
                    at.req('PATCH', f"Contracts/{x['contractID']}/Services", {'id': x['id'], 'adjustedPrice': prijs})
                except ApiFout as e:
                    try:
                        at.req('PATCH', 'ContractServices', {'id': x['id'], 'adjustedPrice': prijs})
                    except ApiFout:
                        raise e from None   # de eerste melding zegt wat er echt mis is
                gezet[str(x['id'])] = [round(prijs, 2), round(gelezen, 2)]
                n_con += 1
            except ApiFout as e:
                fouten.append(f"contractregel {x['id']} (contract {x['contractID']}): {str(e)[:100]}")
        if gezet:
            with _lock:
                GEDEELD.schrijf_raw(GEZET, json.dumps({**_gezet(True), **gezet}))
    if not ids:   # alleen een volledige update telt als de dagelijkse Pax8-sync (de jaar-jaar-controle werkt een deel bij)
        GEDEELD.schrijf_raw('pax8-sync', datetime.now().strftime('%d-%m-%Y %H:%M'))
    log.info('Pax8 prijzen bijgewerkt: %d dienst(en), %d contractregel(s), %d fout(en)', n_srv, n_con, len(fouten))
    for f in fouten[:30]:   # product of contractnummer met de reden; geen klantnamen
        log.warning('Pax8 prijzen bijwerken: %s', f)
    return {'services': n_srv, 'contracts': n_con, 'errors': fouten[:30], 'notes': let_op}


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
    jaar = [int(s) for s, m in k['services'].items() if per_jaar(m.get('term'))]
    vandaag = datetime.now().strftime('%d-%m-%Y')
    if jaar and (GEDEELD.lees_raw('pax8-jaarprijs', 600) or '')[:10] != vandaag:
        # Elke dag (v2.93.1): jaar-jaar-diensten horen met een jaarprijs en periode Yearly in Autotask, en de prijs op ALLE lopende
        # contracten (ook als 'contracten bijwerken' uit staat). Zo worden ook contracten rechtgezet die eerder (of door een oudere
        # app-versie van een collega) met de maandprijs zijn aangemaakt of gesynchroniseerd. Alleen verschillen worden aangepast.
        try:
            r = bijwerken(A._at(), True, jaar, vanzelf=True)
            GEDEELD.schrijf_raw('pax8-jaarprijs', datetime.now().strftime('%d-%m-%Y %H:%M'))
            log.info('Pax8 jaar-jaar naar jaarprijs: %s', r)
        except Exception as e:  # noqa: BLE001 - volgende keer opnieuw
            log.info('Pax8 jaar-jaar naar jaarprijs: %s', e)
    if not k['settings'].get('autoServices'):
        return
    laatst = GEDEELD.lees_raw('pax8-sync', 600) or ''
    try:
        if laatst and (datetime.now() - datetime.strptime(laatst, '%d-%m-%Y %H:%M')).total_seconds() < 86400:
            return
    except ValueError:
        pass
    try:
        at = A._at()
        nieuw_aanmaken(at)
        bijwerken(at, bool(k['settings'].get('autoContracts')), vanzelf=True)
    except Exception as e:  # noqa: BLE001
        log.info('Pax8 automatisch bijwerken: %s', e)


def nieuw_aanmaken(at) -> int:
    """Pax8-producten die bij klanten lopen maar nog geen Autotask-dienst hebben: voor die termijn de dienst aanmaken en koppelen."""
    k = _koppeling()
    gekoppeld = {(m['productId'], m['term']) for m in k['services'].values()}
    namen = {d.get('name') for d in _at_diensten(at, True)}
    n = 0
    gedaan = set()
    for x in _alle_abonnementen():
        sleutel = (x['productId'], x['term'])
        if sleutel in gekoppeld or sleutel in gedaan or x['term'] not in TERMEN:
            continue
        gedaan.add(sleutel)
        if f"{x['product']} ({KORT[x['term']]})"[:150] in namen:   # bestaat al (zelfde naam): alleen koppelen
            sid = next(d['id'] for d in _at_diensten(at) if d.get('name') == f"{x['product']} ({KORT[x['term']]})"[:150])
            _wijzig(lambda kk, sid=sid, x=x: kk['services'].update({str(sid): {'productId': x['productId'], 'productName': x['product'], 'term': x['term']}}))
        else:
            try:
                dienst_aanmaken(at, x['productId'], x['product'], x['term'])
            except ApiFout as e:
                log.info('Pax8: dienst voor %s (%s) niet aangemaakt: %s', x['product'], x['term'], e)
                continue
        n += 1
    if n:
        log.info('Pax8: %d nieuwe product/termijn(en) als Autotask-dienst aangemaakt of gekoppeld', n)
    return n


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


def abonnementen(pax8_id: str, vers: bool = False) -> list[dict]:
    sleutel = ('abo', pax8_id)
    item = _CACHE.get(sleutel)
    if item and time.time() - item[0] < 300 and not (vers and time.time() - item[0] > 15):
        return item[1]
    r = _alle('/subscriptions', {'companyId': pax8_id}, 10)
    if r:
        _log_velden('abonnement', r[0])
    uit = []
    for x in r:
        if str(x.get('status') or '') in ('Cancelled', 'Converted'):
            continue
        t = sub_termijn(x)
        uit.append({'id': x.get('id'), 'vendorId': str(x.get('vendorSubscriptionId') or ''), 'productId': x.get('productId'), 'product': x.get('productName') or '', 'qty': int(x.get('quantity') or 0),
                    'term': t, 'termLabel': TERMEN.get(t) or termijn_naam(t), 'price': x.get('price'), 'cost': x.get('partnerCost'), 'status': x.get('status') or '',
                    'end': termijn_einde(x)[0], 'ending': loopt_af(x)})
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
        return {'configured': True, 'company': None, 'candidates': [x for x in _bedrijven() if _woorden(x['name']) & _woorden(str(b.get('companyName') or ''))][:10],
                'canEdit': is_directie(c.staat)}
    subs = abonnementen(p8['id'])
    k = _koppeling()
    per_product: dict = {}
    for sid, m in k['services'].items():
        per_product.setdefault((m['productId'], m['term']), []).append(int(sid))
    contracten = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid_at}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                          ['id', 'contractName', 'isDefaultContract'], 50)
    contracten.sort(key=lambda x: not x.get('isDefaultContract'))
    kid = int(b['contractId']) if b.get('contractId') else (contracten[0]['id'] if contracten else None)
    eenh = _eenheden(at, kid, True) if kid else {}
    namen = {int(sid): m.get('productName') for sid, m in k['services'].items()}
    rijen = []
    gezien = set()
    lang = {s['productId'] for s in subs if termijn_soort(s['term']) == 'lang'}   # 2-/3-jarig: de app weet niet welke regel daarbij hoort, dus nooit gelijkzetten
    for s in subs:
        sids = per_product.get((s['productId'], s['term']), [])
        sid = next((x for x in sids if ('s', x) in eenh), sids[0] if sids else None)
        op = eenh.get(('s', sid)) if sid else None
        eerste = sid not in gezien   # meer abonnementen van dezelfde licentie: samen naast de contractregel, het verschil een keer
        gezien.add(sid)
        samen = sum(y['qty'] for y in subs if (y['productId'], y['term']) == (s['productId'], s['term']))
        rijen.append({**s, 'serviceId': sid, 'contractQty': op or 0, 'mapped': bool(sid),
                      'delta': None if not sid or s['productId'] in lang else samen - (op or 0) if eerste else 0, 'together': samen,
                      'kind': termijn_soort(s['term'])})
    for (s_, sid), units in eenh.items():   # op het contract, gekoppeld aan Pax8, maar geen abonnement in Pax8
        if s_ == 's' and sid in namen and sid not in gezien and units:
            rijen.append({'id': f'c{sid}', 'product': namen[sid], 'qty': 0, 'term': k['services'][str(sid)]['term'], 'termLabel': TERMEN.get(k['services'][str(sid)]['term'], ''),
                          'serviceId': sid, 'contractQty': units, 'delta': None if k['services'][str(sid)]['productId'] in lang else -units, 'mapped': True,
                          'status': 'meerjarig in Pax8: zelf controleren' if k['services'][str(sid)]['productId'] in lang else 'niet in Pax8'})
    return {'configured': True, 'company': p8, 'subscriptions': rijen, 'contracts': [{'id': x['id'], 'name': x.get('contractName') or '', 'default': bool(x.get('isDefaultContract'))} for x in contracten],
            'contractId': kid, 'differences': sum(1 for r in rijen if r.get('delta')), 'canEdit': is_directie(c.staat)}


@api('px.klant.koppel')
def px_klant_koppel(c: Ctx, b: dict) -> dict:
    """{companyId (Autotask), pax8Id}: klant handmatig aan het Pax8-bedrijf koppelen."""
    _zet_auth(c)
    _eis_directie(c)
    koppel_bedrijf(b['companyId'], b.get('pax8Id'))
    return {}


@api('px.gelijkzetten')
def px_gelijkzetten(c: Ctx, b: dict) -> dict:
    """{contractId, items: [{serviceId, delta, from}]}: aantallen op het Autotask-contract gelijk aan Pax8 (directie). from = het aantal dat het
    scherm toonde: staat er intussen iets anders op het contract (tweede klik, collega), dan telt het verschil niet nog eens mee."""
    from . import h_autotask as A
    from .h_bedrijf import _eenheden
    from .h_licenties import contract_aanpassen
    from .h_wijzigingen import ticket_context
    _zet_auth(c)
    _eis_directie(c)
    if not b.get('contractId'):
        raise ApiFout('Deze klant heeft geen lopend contract in Autotask.')
    at = A._at()
    nu = _eenheden(at, int(b['contractId']), True)
    ok, fouten = 0, []
    for x in b.get('items') or []:
        if not x.get('serviceId') or not int(x.get('delta') or 0):
            continue
        staat = int(nu.get(('s', int(x['serviceId']))) or 0)
        if x.get('from') is not None and staat != int(x['from']):
            fouten.append(f"{x.get('name') or x['serviceId']}: staat intussen op {staat} in plaats van {int(x['from'])}; kijk het opnieuw na")
            continue
        try:
            with ticket_context(uit=True, source='pax8-gelijkzetten'):   # historische correctie: staat al in Exact, nooit naar Exact/Ready to Invoice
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
        uit[int(sid)] = {'productId': m['productId'], 'productName': m.get('productName'), 'term': m['term'], 'termLabel': TERMEN.get(m['term'], m['term']), 'short': KORT.get(m['term'], m['term']),
                         'buy': at_prijzen(pr, m['term'], inst)[0], 'sell': at_prijzen(pr, m['term'], inst)[1], 'perYear': per_jaar(m['term']),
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
            if pr.get('yearUpfront') and _verkoop_jaar(pr['yearUpfront'], inst) is not None:   # jaarcontract, jaarlijks vooraf betaald (goedkoopst)
                pj = _verkoop_jaar(pr['yearUpfront'], inst)
                lic['upfront'] = {'perYear': pj, 'perMonth': round(pj / 12, 2)}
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
    _probeer(lambda: __import__('m365beheer.h_pax8contract', fromlist=['x']).gepland_uitvoeren())   # opzeggingen per einde termijn: contract op de datum


def _probeer(fn) -> None:
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        log.info('Pax8 op de achtergrond: %s', e)
