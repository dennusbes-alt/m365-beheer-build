"""Telefonie via IPOne (vaste telefonie en mobiel): aanvragen, bestellen en registreren zoals Pax8-licenties.

- Een medewerker vraagt vanuit een ticket een IPOne-product aan (+N of -N); dat loopt via dezelfde aanvragenlijst als licenties
  (h_licenties, `soort: 'telefonie'`). De directie bestelt in het IPOne-portaal (geen API) en rondt af.
- Afronden zet het product als Autotask-dienst 'IPOne - <product>' op het contract van de klant (welk contract dan ook:
  Full Service, Time & Materials of 'Diensten - klant'), met prijs 0 op het contract: telefonie wordt buiten Autotask en buiten
  de app gefactureerd (keuze Justdata, geen dubbele facturatie via de Exact-koppeling). Inkoop en verkoop van IPOne staan wel op
  de dienst zelf (unitCost/unitPrice) en in de app, ter informatie.
- Catalogus: vaste lijst uit de IPOne-facturen van november 2026 (`STANDAARD`, alleen productnamen en prijzen) plus wat de directie
  later inleest of aanpast (gedeeld 'ipone-catalogus'). Koppeling product -> Autotask-dienst in gedeeld 'ipone-koppeling'.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
VOORVOEGSEL = 'IPOne - '
GROEPEN = ('Telefonie', 'Mobiel')   # keuze Justdata: alleen vaste telefonie en mobiel (geen internet, datakaarten, hardware)

# Uit de IPOne-facturen (inkoop en verkoop) van november 2026: artikelnummer, groep, naam, inkoop p/m, meest gebruikte verkoopprijs p/m
STANDAARD = json.loads('[{"key":"BUNDLE_1490","group":"Mobiel","name":"Koppeling vast mobiel","cost":0.0,"price":0.0,"n":90},{"key":"BUNDLE_3084","group":"Mobiel","name":"SMS Pack EU Unlimited (2023)","cost":0.0,"price":0.0,"n":85},{"key":"BUNDLE_5820","group":"Mobiel","name":"Shomi Custom","cost":0.0,"price":0.0,"n":46},{"key":"BUNDLE_3894","group":"Mobiel","name":"AI Connect Ultimate 2024 (VZ/KPN)","cost":12.5,"price":18.5,"n":36},{"key":"BUNDLE_2463","group":"Mobiel","name":"Datatarief start (zonder databundel) per MB 2022","cost":0.0,"price":0.0,"n":33},{"key":"BUNDLE_2856","group":"Mobiel","name":"Data Pack 1GB-B (Blue) BB (2022)","cost":0.0,"price":0.0,"n":30},{"key":"BUNDLE_1916","group":"Mobiel","name":"World Data (2021)","cost":0.0,"price":0.0,"n":28},{"key":"BUNDLE_140","group":"Mobiel","name":"Collega pakket","cost":0.0,"price":0.0,"n":26},{"key":"BUNDLE_17","group":"Mobiel","name":"SMS zonder bundel en buitenbundel per bericht","cost":0.0,"price":0.0,"n":24},{"key":"BUNDLE_1441","group":"Mobiel","name":"Datatarief start (zonder databundel) per MB","cost":0.0,"price":0.0,"n":23},{"key":"BUNDLE_1854","group":"Mobiel","name":"Vast mobiel start - 2021","cost":13.06,"price":15.35,"n":23},{"key":"BUNDLE_1859","group":"Mobiel","name":"Bellen naar NL onbeperkt add-on","cost":5.27,"price":5.0,"n":23},{"key":"BUNDLE_3837","group":"Mobiel","name":"Mobiel all-in 1 GB 2024 (VZKPN)*","cost":11.43,"price":14.0,"n":16},{"key":"BUNDLE_3897","group":"Mobiel","name":"AI Connect Ultimate 1 GB 2024 (VZ/KPN)","cost":15.5,"price":20.5,"n":14},{"key":"BUNDLE_2415","group":"Mobiel","name":"Data Pack 4GB-B (Blue) BB (2022)","cost":0.0,"price":0.0,"n":10},{"key":"BUNDLE_3030","group":"Mobiel","name":"Datatarief start (zonder databundel) per MB 2023","cost":0.0,"price":0.0,"n":9},{"key":"BUNDLE_2422","group":"Mobiel","name":"Bedrijfsbundel 2022-2024-2026","cost":0.0,"price":0.0,"n":7},{"key":"BUNDLE_3081","group":"Mobiel","name":"SMS zonder bundel en buitenbundel per bericht (2023)","cost":0.0,"price":0.0,"n":7},{"key":"BUNDLE_3048","group":"Mobiel","name":"GO! Vast-mobiel Contact gebruiker basis - PAYGO","cost":4.5,"price":6.0,"n":6},{"key":"BUNDLE_3840","group":"Mobiel","name":"Mobiel all-in 4 GB 2024 (VZKPN)*","cost":15.59,"price":18.0,"n":5},{"key":"BUNDLE_3033","group":"Mobiel","name":"GO! Bedrijfsbundel","cost":0.0,"price":0.0,"n":4},{"key":"BUNDLE_2418","group":"Mobiel","name":"Data Pack 12GB-B (Blue) BB (2022)","cost":0.0,"price":0.0,"n":4},{"key":"BUNDLE_1502","group":"Mobiel","name":"Data Pack 1000 (2020)","cost":7.25,"price":8.05,"n":4},{"key":"BUNDLE_2520","group":"Mobiel","name":"SMS Pack EU Unlimited (2022)","cost":0.0,"price":0.0,"n":3},{"key":"BUNDLE_7257","group":"Mobiel","name":"AI Connect Ultimate 15 GB 2026","cost":21.5,"price":28.5,"n":3},{"key":"BUNDLE_5276","group":"Mobiel","name":"Shomi Unlimited","cost":5.0,"price":7.5,"n":3},{"key":"BUNDLE_7131","group":"Mobiel","name":"Databundel 15 GB VSCT (2026)","cost":0.0,"price":0.0,"n":3},{"key":"BUNDLE_2592","group":"Mobiel","name":"Coligo ENGAGE (Coligo KPN-VZ)","cost":0.0,"price":0.0,"n":3},{"key":"BUNDLE_3900","group":"Mobiel","name":"AI Connect Ultimate 4 GB 2024 (VZ/KPN)","cost":18.7,"price":24.0,"n":2},{"key":"BUNDLE_3036","group":"Mobiel","name":"GO! Mobiel - onbeperkt","cost":12.5,"price":18.5,"n":2},{"key":"BUNDLE_3903","group":"Mobiel","name":"AI Connect Ultimate 12 GB 2024 (VZ/KPN)","cost":21.5,"price":28.5,"n":2},{"key":"BUNDLE_7155","group":"Mobiel","name":"Data Pack 15GB BB (Blue) (2026)","cost":0.0,"price":0.0,"n":2},{"key":"BUNDLE_2421","group":"Mobiel","name":"Data Pack 25GB-B (Blue) BB (2022)","cost":0.0,"price":0.0,"n":2},{"key":"BUNDLE_1098","group":"Mobiel","name":"EU bellen onbeperkt 2.0","cost":0.0,"price":0.0,"n":2},{"key":"BUNDLE_2591","group":"Mobiel","name":"Coligo MEETINGS (Coligo KPN-VZ)","cost":0.0,"price":0.0,"n":2},{"key":"BUNDLE_2401","group":"Mobiel","name":"AI Connect Ultimate 4 GB 2022 (bedrijfsbundel-variant) (KPN)","cost":26.31,"price":30.0,"n":2},{"key":"BUNDLE_3843","group":"Mobiel","name":"Mobiel all-in 12 GB 2024 (VZKPN)","cost":19.74,"price":22.0,"n":2},{"key":"BUNDLE_1479","group":"Mobiel","name":"Bellen naar EU onbeperkt 2020","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_2377","group":"Mobiel","name":"Mobiel all-in 4 GB 2022 (bedrijfsbundel-variant) (KPN)","cost":20.81,"price":21.7,"n":1},{"key":"BUNDLE_3027","group":"Mobiel","name":"GO! Mobiel - PAYGO","cost":4.68,"price":6.0,"n":1},{"key":"BUNDLE_5823","group":"Mobiel","name":"DialoX inbox user license","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_1445","group":"Mobiel","name":"Bedrijfsbundel 2020-2021","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_7146","group":"Mobiel","name":"Databundel 15 GB (2026)","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_3906","group":"Mobiel","name":"AI Connect Ultimate 25 GB 2024 (VZ/KPN)","cost":25.98,"price":32.0,"n":1},{"key":"BUNDLE_76","group":"Mobiel","name":"Koppeling vast mobiel","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_7182","group":"Mobiel","name":"Mobiel all-in 5 GB 2026*","cost":15.5,"price":18.5,"n":1},{"key":"BUNDLE_3846","group":"Mobiel","name":"Mobiel all-in 25 GB 2024 (VZKPN)","cost":22.5,"price":26.5,"n":1},{"key":"BUNDLE_7137","group":"Mobiel","name":"Data Pack 5GB (Blue) BB (2026)","cost":0.0,"price":0.0,"n":1},{"key":"BUNDLE_2580","group":"Mobiel","name":"AI Connect Professional 2022 (KPN)","cost":8.79,"price":11.0,"n":1},{"key":"BUNDLE_819","group":"Telefonie","name":"Vaste telefonie Oud - Vaste telefonie Coligo onbeperkt","cost":0.0,"price":0.0,"n":81},{"key":"BUNDLE_818","group":"Telefonie","name":"Vaste telefonie Oud - Gebruiker Coligo (bedrijfsbundel VTO)","cost":9.96,"price":12.1,"n":81},{"key":"BUNDLE_1899","group":"Telefonie","name":"Wachtrij","cost":0.0,"price":0.0,"n":57},{"key":"BUNDLE_1837","group":"Telefonie","name":"IVR","cost":0.0,"price":0.0,"n":34},{"key":"BUNDLE_791","group":"Telefonie","name":"Vaste telefonie Oud - Coligo gebruiker uitgebreid","cost":7.96,"price":10.45,"n":22},{"key":"BUNDLE_2229","group":"Telefonie","name":"Vaste telefonie GO! Contact gebruiker basis - PAYGO","cost":5.51,"price":6.25,"n":20},{"key":"PRODUCT_7","group":"Telefonie","name":"Geografisch nummer - Maandelijks","cost":0.0,"price":0.0,"n":15},{"key":"BUNDLE_3078","group":"Telefonie","name":"Vaste telefonie GO! Contact gebruiker uitgebreid - PAYGO","cost":6.75,"price":10.5,"n":13},{"key":"PRODUCT_16","group":"Telefonie","name":"Twinning","cost":0.0,"price":0.0,"n":10},{"key":"BUNDLE_3075","group":"Telefonie","name":"Vaste telefonie GO! Contact gebruiker uitgebreid - onbeperkt","cost":13.15,"price":18.0,"n":10},{"key":"BUNDLE_3099","group":"Telefonie","name":"Vaste telefonie Contact CRM RedCactus","cost":4.25,"price":5.0,"n":3},{"key":"PRODUCT_46","group":"Telefonie","name":"Geografisch nummer 10-blok","cost":0.0,"price":0.0,"n":3},{"key":"BUNDLE_817","group":"Telefonie","name":"Vaste telefonie Coligo onbeperkt bedrijfsbundel","cost":0.0,"price":0.0,"n":3},{"key":"BUNDLE_1303","group":"Telefonie","name":"Softphone voor Coligo MOBILE (gratis licentie)","cost":0.0,"price":0.0,"n":3},{"key":"PRODUCT_14","group":"Telefonie","name":"Gespreksopname","cost":22.5,"price":25.0,"n":2},{"key":"BUNDLE_345","group":"Telefonie","name":"SIP trunk Kanaal","cost":3.12,"price":4.5,"n":2},{"key":"BUNDLE_363","group":"Telefonie","name":"Nummer Belgi\\u00eb maandelijks","cost":4.31,"price":5.0,"n":1},{"key":"PRODUCT_61","group":"Telefonie","name":"Geografische internationale nummers portering los","cost":4.31,"price":5.0,"n":1}]')


def _soort(x: dict) -> str:
    """Indeling voor de keuzelijst, zodat een medewerker het juiste product vindt."""
    n = x['name'].lower()
    if x['group'] == 'Telefonie':
        if 'gebruiker' in n or 'crm' in n:
            return 'Vaste telefonie - gebruikers'
        if 'nummer' in n or 'sip' in n:
            return 'Vaste telefonie - nummers en lijnen'
        return 'Vaste telefonie - opties'
    if re.search(r'ai connect|all-in|vast mobiel start|go! mobiel|vast-mobiel|collega pakket|bedrijfsbundel|professional', n):
        return 'Mobiel - abonnementen'
    if re.search(r'data|sms|bellen|world', n):
        return 'Mobiel - bundels (data, bellen, sms)'
    return 'Mobiel - opties'


def _oud(x: dict) -> bool:
    """Oudere producten: alleen voor bestaande klanten (opzeggen of aantal aanpassen), niet meer voor nieuwe bestellingen."""
    if re.search(r'\boud\b', x['name'], re.I):
        return True
    jaren = [int(j) for j in re.findall(r'\b(20\d\d)\b', x['name'])]
    return bool(jaren) and max(jaren) < 2024


def _eigen() -> dict:
    w = GEDEELD.lees_raw('ipone-catalogus', 300)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def catalogus() -> list[dict]:
    """Standaardlijst + aanpassingen van de directie (prijzen, nieuwe producten, verborgen)."""
    eigen = _eigen()
    per = {x['key']: dict(x) for x in STANDAARD}
    for k, w in (eigen.get('products') or {}).items():
        per[k] = {**per.get(k, {'key': k, 'group': w.get('group') or 'Telefonie', 'name': k}), **{a: w[a] for a in ('name', 'group', 'cost', 'price', 'hidden') if a in w}}
    uit = []
    for x in per.values():
        if x.get('group') not in GROEPEN:
            continue
        uit.append({**x, 'kind': _soort(x), 'old': _oud(x)})
    uit.sort(key=lambda x: (x['kind'], x['old'], -(x.get('n') or 0), x['name'].lower()))
    return uit


def product(key: str) -> dict:
    p = next((x for x in catalogus() if x['key'] == key), None)
    if not p:
        raise ApiFout('Dit IPOne-product staat niet (meer) in de lijst.')
    return p


def dienstnaam(p: dict) -> str:
    return (VOORVOEGSEL + p['name'])[:150]


def _koppeling() -> dict:
    w = GEDEELD.lees_raw('ipone-koppeling', 300)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def dienst_voor(at, key: str) -> int:
    """Autotask-dienst bij dit IPOne-product: gekoppeld, anders op naam gevonden, anders aangemaakt (inkoop en verkoop van IPOne)."""
    from .h_prijzen import _dienst
    p = product(key)
    k = _koppeling()
    sid = k.get(key)
    if sid:
        try:
            if (at.req('GET', f'Services/{int(sid)}').get('item') or {}).get('id'):
                return int(sid)
        except ApiFout:
            pass
    naam = dienstnaam(p)
    gevonden = at.query('Services', [{'op': 'eq', 'field': 'name', 'value': naam}], ['id', 'isActive'], 5)
    if gevonden:
        sid = gevonden[0]['id']
        if gevonden[0].get('isActive') is False:
            try:
                at.req('PATCH', 'Services', {'id': sid, 'isActive': True})
            except ApiFout as e:
                log.info('IPOne-dienst %s activeren: %s', naam, e)
    else:
        sid = _dienst(at, {'name': naam, 'price': float(p.get('price') or 0), 'unit': 'stuk'}, {})
    try:
        at.req('PATCH', 'Services', {'id': sid, 'unitCost': float(p.get('cost') or 0), 'unitPrice': float(p.get('price') or 0)})
    except ApiFout as e:
        log.info('Prijzen IPOne-dienst %s: %s', naam, e)
    with _lock:
        wijzig_vers('ipone-koppeling', lambda k: k.__setitem__(key, int(sid)), g=GEDEELD)
    return int(sid)


def is_ipone_dienst(naam: str) -> bool:
    return str(naam or '').startswith(VOORVOEGSEL)


def _klantgebruik() -> dict:
    """{klantnaam: {artikelnummer: aantal}} uit de laatst ingelezen IPOne-verkoopfactuur (gedeeld, niet in de code)."""
    w = GEDEELD.lees_raw('ipone-klanten', 600)
    try:
        return (json.loads(w) if w else {}).get('customers') or {}
    except ValueError:
        return {}


def _op_contract(company_id) -> dict:
    """{artikelnummer: eenheden} van IPOne-diensten die al op een lopend contract van de klant staan."""
    if company_id in (None, ''):
        return {}
    try:
        from . import h_autotask as A
        from .h_bedrijf import _eenheden
        from .h_contracten import _actief
        at = A._at()
        cons = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 50)
        per_dienst = {int(v): k for k, v in _koppeling().items()}
        uit: dict = {}
        for con in cons:
            for (soort, sid), n in _eenheden(at, con['id']).items():
                if soort == 's' and sid in per_dienst and n:
                    uit[per_dienst[sid]] = uit.get(per_dienst[sid], 0) + n
        return uit
    except Exception as e:  # noqa: BLE001 - voorstel is een hulp, nooit een blokkade
        log.info('IPOne op contract: %s', str(e)[:160])
        return {}


def voorstel(company_id=None, company: str = '') -> dict:
    """Wat ligt het meest voor de hand bij deze klant: per hoofdsoort (vaste telefonie / mobiel) het abonnement dat de klant al het
    meest heeft (factuur van IPOne of contract), anders wat bij alle klanten het meest wordt afgenomen. Alleen producten met een
    prijs (geen gratis opties) en geen oude producten."""
    from .h_rmm import zelfde_naam
    cat = {x['key']: x for x in catalogus() if not x.get('hidden')}
    bij_klant: dict = {}
    if company:
        for naam, tel in _klantgebruik().items():
            if zelfde_naam(naam, company):
                for k, n in tel.items():
                    bij_klant[k] = bij_klant.get(k, 0) + n
    for k, n in _op_contract(company_id).items():
        bij_klant[k] = max(bij_klant.get(k, 0), n)
    uit = {}
    for hoofd, soorten in (('vast', ('Vaste telefonie - gebruikers',)), ('mobiel', ('Mobiel - abonnementen',))):
        kand = [x for x in cat.values() if x['kind'] in soorten and not x['old'] and (x.get('price') or 0) > 0]
        klant = sorted([x for x in kand if bij_klant.get(x['key'])], key=lambda x: -bij_klant[x['key']])
        if klant:
            uit[hoofd] = {'key': klant[0]['key'], 'why': f"{company or 'Deze klant'} heeft dit al {bij_klant[klant[0]['key']]}x", 'count': bij_klant[klant[0]['key']],
                          'also': [x['key'] for x in klant[1:3]]}
        elif kand:
            beste = max(kand, key=lambda x: x.get('n') or 0)
            uit[hoofd] = {'key': beste['key'], 'why': 'Meest gekozen bij onze klanten', 'count': 0, 'also': []}
    return {'suggest': uit, 'customerKnown': bool(bij_klant), 'atCustomer': bij_klant}


@api('tel.keuze')
def tel_keuze(c: Ctx, b: dict) -> dict:
    """{companyId?, company?}: de IPOne-producten om te kiezen (vaste telefonie en mobiel), gegroepeerd, met verkoopprijs p/m,
    en het voorstel voor deze klant (wat hij al het meest heeft)."""
    _zet_auth(c)
    v = voorstel(b.get('companyId'), str(b.get('company') or ''))
    return {'products': [{k: x.get(k) for k in ('key', 'group', 'kind', 'name', 'price', 'old')} | ({'cost': x.get('cost')} if is_directie(c.staat) else {})
                         | {'atCustomer': v['atCustomer'].get(x['key'], 0)} for x in catalogus() if not x.get('hidden')],
            'suggest': v['suggest'], 'customerKnown': v['customerKnown']}


@api('tel.catalogus')
def tel_catalogus(c: Ctx, b: dict) -> dict:
    """Directie: alle producten met inkoop, verkoop en de gekoppelde Autotask-dienst; laatste factuur die is ingelezen."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie beheert de IPOne-producten.')
    k = _koppeling()
    return {'products': [{**x, 'serviceId': k.get(x['key'])} for x in catalogus()], 'import': _eigen().get('import')}


@api('tel.product.set')
def tel_product_set(c: Ctx, b: dict) -> dict:
    """{key?, name, group, cost, price, hidden}: product aanpassen of toevoegen (directie). Werkt ook de Autotask-dienst bij als die er is."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie beheert de IPOne-producten.')
    naam = str(b.get('name') or '').strip()
    if len(naam) < 3:
        raise ApiFout('Vul de productnaam in zoals hij op de IPOne-factuur staat.')
    groep = 'Mobiel' if b.get('group') == 'Mobiel' else 'Telefonie'
    key = str(b.get('key') or '').strip() or 'EIGEN_' + re.sub(r'[^A-Za-z0-9]+', '_', naam)[:40].upper()
    w = {'name': naam[:140], 'group': groep, 'cost': _bedrag(b.get('cost'), 'de inkoop'), 'price': _bedrag(b.get('price'), 'de verkoop'), 'hidden': bool(b.get('hidden'))}
    with _lock:
        wijzig_vers('ipone-catalogus', lambda e: e.setdefault('products', {}).__setitem__(key, w), g=GEDEELD)
    sid, fout = _koppeling().get(key), ''
    if sid:
        try:
            at = A._at()
            at.req('PATCH', 'Services', {'id': int(sid), 'name': dienstnaam(w), 'unitCost': w['cost'], 'unitPrice': w['price']})
        except ApiFout as ex:
            log.info('IPOne-dienst bijwerken: %s', ex)
            fout = f'Het product is opgeslagen, maar de dienst in Autotask is niet bijgewerkt: {str(ex)[:200]}'
    c.L(f"IPOne-product opgeslagen: {naam}." + (' De dienst in Autotask is niet bijgewerkt.' if fout else ''))
    return {'key': key, 'error': fout}


def _getal(s) -> float:
    s = str(s or '').strip()
    if not s:
        return 0.0
    return float(s.replace('.', '').replace(',', '.')) if ',' in s else float(s)


def _bedrag(s, waarvan: str, laagst: float = 0) -> float:
    try:
        n = round(_getal(s), 2)
    except ValueError:
        n = float('nan')
    if not laagst <= n < 100000:   # ook nan en oneindig
        raise ApiFout(f'Het bedrag van {waarvan} klopt niet: {str(s)[:40]}. Er is niets gewijzigd.')
    return n


@api('tel.inlezen')
def tel_inlezen(c: Ctx, b: dict) -> dict:
    """{csv, name}: IPOne-export (inkoop- of verkoopfactuur, ';'-gescheiden) inlezen: prijzen bijwerken en nieuwe producten
    toevoegen (alleen vaste telefonie en mobiel, alleen maandelijkse regels). Verbruik en eenmalige kosten tellen niet mee."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie leest IPOne-facturen in.')
    tekst = str(b.get('csv') or '')
    if 'artikelnummer' not in tekst[:3000]:
        raise ApiFout('Dit lijkt geen IPOne-export: de kolom artikelnummer ontbreekt.')
    rijen = list(csv.DictReader(io.StringIO(tekst.lstrip('﻿')), delimiter=';'))
    # inkoop = factuur van IPOne aan Justdata (klantnaam is Justdata, productgroepen gevuld); verkoop = facturen van Justdata aan klanten
    inkoop = any(r.get('productgroep') in GROEPEN for r in rijen)
    bekend = {x['key']: x for x in catalogus()}
    tel: dict = {}
    for r in rijen:
        if r.get('Factuurtype') not in ('PERIODIC', 'PERIODICFIRST'):
            continue
        key = str(r.get('artikelnummer') or '').strip()
        if not key:
            continue
        if inkoop and r.get('productgroep') not in GROEPEN:
            continue
        if not inkoop and key not in bekend:
            continue   # verkoopfactuur kent geen productgroep: alleen bestaande producten bijwerken
        t = tel.setdefault(key, {'name': str(r.get('artikelnaam') or key).strip(), 'group': r.get('productgroep') or (bekend.get(key) or {}).get('group'), 'p': {}})
        p = _bedrag(r.get('stukprijs'), t['name'], -100000)   # creditregels mogen
        t['p'][p] = t['p'].get(p, 0) + 1
    if not tel:   # bijvoorbeeld alleen verbruik: dan niet de afname per klant leegmaken
        raise ApiFout('In dit bestand staan geen maandelijkse regels voor telefonie. Er is niets gewijzigd.')
    import_ = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'name': str(b.get('name') or '')[:120], 'kind': 'inkoop' if inkoop else 'verkoop', 'products': len(tel)}

    def bijwerken(e: dict) -> dict:
        nieuw = gewijzigd = 0
        prods = e.setdefault('products', {})
        for key, t in tel.items():
            prijs = max(t['p'].items(), key=lambda kv: kv[1])[0]
            oud = {**(bekend.get(key) or {}), **prods.get(key, {})}
            w = dict(prods.get(key) or {})
            if key not in bekend:
                w.update(name=t['name'][:140], group=t['group'] if t['group'] in GROEPEN else 'Telefonie')
                nieuw += 1
            veld = 'cost' if inkoop else 'price'
            if oud.get(veld) != prijs:
                w[veld] = prijs
                gewijzigd += key in bekend
            prods[key] = w
        e['import'] = {**import_, 'new': nieuw, 'changed': gewijzigd}
        return e['import']
    with _lock:
        if not inkoop:   # verkoopfactuur: per klant wat hij afneemt (voor het voorstel bij aanvragen); alleen in de gedeelde opslag
            per_klant: dict = {}
            for r in rijen:
                key = str(r.get('artikelnummer') or '').strip()
                if r.get('Factuurtype') in ('PERIODIC', 'PERIODICFIRST') and key in tel and r.get('klantnaam'):
                    k_ = per_klant.setdefault(str(r['klantnaam']).strip(), {})
                    k_[key] = k_.get(key, 0) + max(1, int(round(_bedrag(r.get('aantal'), f'het aantal {key}', -100000) or 1)))
            GEDEELD.schrijf_raw('ipone-klanten', json.dumps({'at': datetime.now().strftime('%d-%m-%Y'), 'customers': per_klant}))
        r = wijzig_vers('ipone-catalogus', bijwerken, g=GEDEELD)
    c.L(f"IPOne-{'inkoop' if inkoop else 'verkoop'}factuur ingelezen: {len(tel)} producten, {r['new']} nieuw, {r['changed']} prijs gewijzigd.")
    return r
