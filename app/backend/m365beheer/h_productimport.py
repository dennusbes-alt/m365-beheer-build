"""Producten importeren (v2.119): sales leest een pakbon, factuur, orderbevestiging of webshopbestelling in en maakt de producten die
er nog niet zijn in een keer aan in Autotask, in plaats van per stuk. Gebruikt in de offerte (Product / hardware > Importeren) en in
Voorraad (Producten importeren).

Werkwijze, zo opgezet dat er niets dubbel of verkeerd in Autotask komt:
  1. vr.import.lees  bestand (PDF, JPG, PNG, CSV, TXT, XLSX) of geplakte tekst (bijv. de bevestigingsmail van een webshop) -> AI leest
                     ALLE productregels uit (geen verzendkosten/korting/btw) en telt apart na hoeveel regels en stuks er op staan.
                     Elke regel wordt vergeleken met de producten in Autotask:
                       - zelfde artikelnummer of typenummer = 'bestaat' (wordt nooit opnieuw aangemaakt)
                       - lijkt sterk op een bestaand product = 'lijkt'  (sales kiest zelf: dat product of nieuw)
                       - anders 'nieuw' met een verkoopprijs uit de inkoop + marge
                     Waarschuwingen: regels geteld != regels gelezen, totaal stuks klopt niet, twijfel bij een regel, document al eens ingelezen.
  2. vr.import.maak  alleen wat sales bevestigt. Vlak voor het aanmaken wordt Autotask opnieuw gelezen: bestaat een product inmiddels
                     (collega, eerder document, dezelfde regel twee keer in dit document), dan wordt dat gebruikt in plaats van een
                     tweede. Per regel de uitkomst (productId of fout); een fout bij de ene regel houdt de rest niet tegen.
Voorraad: importeren maakt alleen producten (en zet ze zo nodig in de Autotask-voorraad met 0). Aantallen komen pas binnen via de
bestellijst / pakbonnen ('Binnen melden'), zodat de voorraad nooit dubbel wordt opgeteld. In de offerte worden de producten regels
met productId; bij akkoord gaan ze met dat productId naar de bestellijst, waardoor pakbon en levering er later vanzelf aan koppelen.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import re
import zipfile
from datetime import datetime
from xml.etree import ElementTree as ET

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
MAX_BESTAND = 10 * 1024 * 1024
MAX_REGELS = 300
SOORTEN = ['pakbon', 'factuur', 'orderbevestiging', 'webshopbestelling', 'offerte', 'prijslijst', 'anders']

REGEL = {'type': 'object', 'additionalProperties': False,
         'required': ['merk', 'product', 'type', 'artikelnummer', 'aantal', 'stukprijs', 'prijsBekend', 'zeker', 'twijfel'],
         'properties': {'merk': {'type': 'string', 'description': 'fabrikant/merk (bijv. HP, Lenovo, Ubiquiti), leeg als het er niet staat'},
                        'product': {'type': 'string', 'description': 'productnaam zoals op het document, zonder het merk ervoor'},
                        'type': {'type': 'string', 'description': 'type-/modelnummer van de fabrikant (MPN, bijv. 6F8T2EA), leeg als onbekend'},
                        'artikelnummer': {'type': 'string', 'description': 'artikelnummer/SKU van de leverancier of webshop, leeg als onbekend'},
                        'aantal': {'type': 'number', 'description': 'aantal op deze regel (1 als het document geen aantal noemt)'},
                        'stukprijs': {'type': 'number', 'description': 'prijs per stuk EXCL. btw (bij alleen een prijs incl. btw: delen door 1,21); 0 als onbekend'},
                        'prijsBekend': {'type': 'boolean'},
                        'zeker': {'type': 'boolean', 'description': 'false als iets onleesbaar of dubbelzinnig is'},
                        'twijfel': {'type': 'string', 'description': 'kort wat onduidelijk is, anders leeg'}}}
SCHEMA = {'type': 'object', 'additionalProperties': False,
          'required': ['soort', 'leverancier', 'documentnummer', 'datum', 'regels', 'aantalRegels', 'totaalAantal', 'opmerking'],
          'properties': {'soort': {'type': 'string', 'enum': SOORTEN},
                         'leverancier': {'type': 'string', 'description': 'het bedrijf/de webshop dat levert of factureert (niet Justdata)'},
                         'documentnummer': {'type': 'string', 'description': 'order-, factuur- of pakbonnummer, leeg als het er niet is'},
                         'datum': {'type': 'string', 'description': 'JJJJ-MM-DD of leeg'},
                         'regels': {'type': 'array', 'items': REGEL},
                         'aantalRegels': {'type': 'number', 'description': 'hoeveel productregels er op het HELE document staan (alle pagina’s, zonder verzendkosten/korting/btw), apart nageteld'},
                         'totaalAantal': {'type': 'number', 'description': 'totaal aantal stuks als het document zelf een totaal noemt, anders 0'},
                         'opmerking': {'type': 'string', 'description': 'alleen iets belangrijks voor het aanmaken van de producten, anders leeg'}}}
SYSTEEM = ('Je leest inkoopdocumenten (pakbon, factuur, orderbevestiging, webshopbestelling) voor een IT-bedrijf (Justdata) om de producten '
           'in de productcatalogus te zetten. Neem alleen over wat er echt staat; verzin niets (geen merk, type of prijs raden). Neem ELKE '
           'productregel over van alle pagina’s en sla er nooit een over; hetzelfde product op twee regels = twee regels. Geen verzendkosten, '
           'administratiekosten, kortingen, statiegeld/verwijderingsbijdrage, btw of subtotalen als product. Prijzen per stuk excl. btw. '
           'Merk apart van de productnaam. Type = het modelnummer van de fabrikant; artikelnummer = het nummer van de leverancier of webshop. '
           'Bij twijfel: zeker=false met een korte reden. Alles in het Nederlands.')


# ---------------------------------------------------------------- bestanden
def _xlsx_tekst(data: bytes) -> str:
    """Eerste werkblad van een .xlsx als tabtekst (zonder extra bibliotheek: een .xlsx is een zip met XML)."""
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        gedeeld = []
        if 'xl/sharedStrings.xml' in z.namelist():
            for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', ns):
                gedeeld.append(''.join(t.text or '' for t in si.iter('{%s}t' % ns['m'])))
        bladen = sorted(n for n in z.namelist() if re.match(r'xl/worksheets/sheet\d+\.xml$', n))
        if not bladen:
            raise ApiFout('Dit Excel-bestand heeft geen werkblad.')
        rijen = []
        for row in ET.fromstring(z.read(bladen[0])).iter('{%s}row' % ns['m']):
            cellen = []
            for cel in row.findall('m:c', ns):
                v = cel.find('m:v', ns)
                w = v.text if v is not None else ''.join(t.text or '' for t in cel.iter('{%s}t' % ns['m']))
                if cel.get('t') == 's' and w not in (None, ''):
                    w = gedeeld[int(w)] if int(w) < len(gedeeld) else ''
                ref = re.match(r'[A-Z]{1,3}', cel.get('r') or '')   # een leeg vak kan ontbreken: dan schuift de rest niet op
                if ref:
                    k = 0
                    for x in ref[0]:
                        k = k * 26 + ord(x) - 64
                    cellen += [''] * (min(k, 500) - 1 - len(cellen))
                cellen.append(' '.join(str(w or '').split()))
            if any(cellen):
                rijen.append('\t'.join(cellen))
    return '\n'.join(rijen[:2000])


def _inhoud(b: dict) -> tuple[list, str]:
    """Wat de AI krijgt + een vingerafdruk van het document (om dubbel inlezen te melden)."""
    tekst = str(b.get('text') or '').strip()
    naam = str(b.get('name') or '').strip()[:200]
    data = str(b.get('data') or '')
    if not data and not tekst:
        raise ApiFout('Kies een bestand of plak de tekst van de bestelling.')
    if data:
        if len(data) * 3 / 4 > MAX_BESTAND:
            raise ApiFout('Het bestand is groter dan 10 MB.')
        try:
            ruw = base64.b64decode(data, validate=False)
        except ValueError:
            raise ApiFout('Het bestand kon niet gelezen worden.') from None
        vinger = hashlib.sha1(ruw).hexdigest()[:16]
        laag = naam.lower()
        if laag.endswith('.pdf'):
            return [{'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': data}, 'title': naam}], vinger
        if re.search(r'\.(jpe?g|png)$', laag):
            soort = 'image/png' if laag.endswith('.png') else 'image/jpeg'
            return [{'type': 'image', 'source': {'type': 'base64', 'media_type': soort, 'data': data}}], vinger
        if laag.endswith('.xlsx'):
            try:
                tekst = _xlsx_tekst(ruw)
            except (zipfile.BadZipFile, ET.ParseError, KeyError):
                raise ApiFout('Dit Excel-bestand kon niet gelezen worden. Sla het op als CSV of .xlsx en probeer opnieuw.') from None
        elif re.search(r'\.(csv|txt|tsv|eml|html?)$', laag):
            for cod in ('utf-8-sig', 'cp1252', 'latin-1'):
                try:
                    tekst = ruw.decode(cod)
                    break
                except UnicodeDecodeError:
                    continue
            if laag.endswith(('.html', '.htm', '.eml')):
                tekst = re.sub(r'<[^>]+>', ' ', re.sub(r'(?is)<(script|style).*?</\1>', ' ', tekst))
        else:
            raise ApiFout('Kies een PDF, foto (JPG/PNG), Excel (XLSX) of CSV/TXT-bestand.')
    else:
        vinger = hashlib.sha1(re.sub(r'\s+', ' ', tekst).encode('utf-8')).hexdigest()[:16]
    tekst = re.sub(r'[ \t]+', ' ', re.sub(r'\n{3,}', '\n\n', tekst))
    if len(tekst.strip()) < 10:
        raise ApiFout('Er staat (bijna) geen tekst in. Kies een ander bestand of plak de tekst van de bestelling.')
    return [{'type': 'text', 'text': f"Document{(' ' + naam) if naam else ''}:\n<<<\n{tekst[:60000]}\n>>>"}], vinger


def _uitlezen(inhoud: list) -> dict:
    from .h_advies import _vraag
    inhoud = [*inhoud, {'type': 'text', 'text': 'Lees alle productregels uit dit document uit en tel apart na hoeveel productregels en stuks er op staan.'}]
    return _vraag(inhoud, SCHEMA, effort='low', max_tokens=16000, systeem=SYSTEEM)


# ---------------------------------------------------------------- vergelijken met Autotask
def _code(s) -> str:
    return re.sub(r'[^a-z0-9]', '', str(s or '').lower())


_STOP = {'de', 'het', 'een', 'en', 'met', 'voor', 'van', 'incl', 'excl', 'stuk', 'st', 'x', 'pc', 'stuks', 'zwart', 'black', 'wit', 'white'}


def _woorden(s: str) -> set:
    return {w for w in re.findall(r'[a-z0-9]+', str(s or '').lower()) if w not in _STOP and len(w) > 1}


def zelfde(r: dict, p: dict) -> bool:
    """Zelfde product: artikelnummer of typenummer gelijk (zonder spaties/streepjes; minimaal 4 tekens, zodat '1' of 'A' nooit telt)."""
    codes_r = {_code(r.get('sku')), _code(r.get('model'))} - {''}
    codes_p = {_code(p.get('sku')), _code(p.get('model'))} - {''}
    return any(len(c) >= 4 for c in codes_r & codes_p)


def _precies(r: dict, p: dict) -> bool:
    """Zelfde merk, naam, artikelnummer en typenummer: dat is geen nieuw product (ook als er geen nummers zijn om op te vergelijken)."""
    return bool(_code(r.get('name'))) and all(_code(r.get(k)) == _code(p.get(k)) for k in ('brand', 'name', 'sku', 'model'))


def _lijkt(r: dict, p: dict) -> float:
    """0..1: hoeveel van de woorden van de kortste naam in de andere staan; ander merk (beide ingevuld) = 0."""
    if r.get('brand') and p.get('brand') and _code(r['brand']) != _code(p['brand']):
        return 0.0
    wa, wb = _woorden(f"{r.get('name')} {r.get('model')}"), _woorden(f"{p.get('name')} {p.get('model')}")
    gedeeld = wa & wb
    if len(gedeeld) < 2 or not wa or not wb:
        return 0.0
    return len(gedeeld) / min(len(wa), len(wb))


def _marge() -> float:
    try:
        return float(json.loads(GEDEELD.lees_raw('product-import', 300) or '{}').get('marge', 25))
    except (ValueError, TypeError):
        return 25.0


def prijs_met_marge(kost, marge: float):
    return round(float(kost) * (1 + float(marge) / 100), 2) if kost not in (None, '') and float(kost) > 0 else None


def regels(r: dict) -> list[dict]:
    uit = []
    for i, x in enumerate((r.get('regels') or [])[:MAX_REGELS]):
        y = {'i': i, 'brand': str(x.get('merk') or '').strip()[:100], 'name': str(x.get('product') or '').strip(),
             'model': str(x.get('type') or '').strip()[:50], 'sku': str(x.get('artikelnummer') or '').strip()[:50],
             'qty': max(1, int(round(float(x.get('aantal') or 1)))),
             'cost': round(float(x.get('stukprijs') or 0), 2) if x.get('prijsBekend') and float(x.get('stukprijs') or 0) > 0 else None,
             'sure': bool(x.get('zeker')), 'doubt': str(x.get('twijfel') or '')[:200]}
        if not y['name'] and (y['model'] or y['sku']):
            y['name'] = y['model'] or y['sku']
        if y['name']:
            uit.append(y)
    return uit


def koppel(lijst: list[dict], producten: list[dict], marge: float) -> list[dict]:
    """Per regel: status bestaat / lijkt / nieuw, met voorstel. Dezelfde nieuwe regel twee keer in het document = één product (sameAs)."""
    eerder: list[dict] = []
    for r in lijst:
        p = next((p for p in producten if zelfde(r, p)), None)
        if p:
            r.update(status='bestaat', action='bestaand', productId=p['id'], match=_kort(p), price=p.get('price'),
                     costChanged=r['cost'] is not None and abs(float(p.get('cost') or 0) - r['cost']) >= 0.01, oldCost=p.get('cost'))
            continue
        kand = sorted(((round(_lijkt(r, p), 2), p) for p in producten), key=lambda t: -t[0])
        kand = [(s, p) for s, p in kand if s >= 0.75][:3]
        dubbel = next((e for e in eerder if zelfde(r, e) or (_code(r['brand']) == _code(e['brand']) and _code(r['name']) == _code(e['name']))), None)
        if dubbel:
            r['sameAs'] = dubbel['i']
        if kand:
            # nooit zelf kiezen tussen 'zelfde' en 'nieuw' als het niet zeker is: sales beslist (action leeg = nog kiezen)
            r.update(status='lijkt', action='', options=[{**_kort(p), 'score': s} for s, p in kand], price=prijs_met_marge(r['cost'], marge))
        else:
            r.update(status='nieuw', action='nieuw', price=prijs_met_marge(r['cost'], marge))
        eerder.append(r)
    return lijst


def _kort(p: dict) -> dict:
    return {'id': p['id'], 'name': f"{p.get('brand') or ''} {p.get('name') or ''}".strip(), 'model': p.get('model') or '', 'sku': p.get('sku') or '',
            'cost': p.get('cost'), 'price': p.get('price')}


# ---------------------------------------------------------------- acties
def _gezien() -> dict:
    try:
        return json.loads(GEDEELD.lees_raw('product-import', 60) or '{}')
    except ValueError:
        return {}


@api('vr.import.lees')
def vr_import_lees(c: Ctx, b: dict) -> dict:
    """{name, data(base64)} of {text}: document uitlezen en vergelijken met de producten in Autotask. Wijzigt niets."""
    from . import h_autotask as A
    from .h_voorraad import _eis_beheer, producten
    _zet_auth(c)
    _eis_beheer(c)
    inhoud, vinger = _inhoud(b)
    r = _uitlezen(inhoud)
    lijst = regels(r)
    if not lijst:
        raise ApiFout('Er zijn geen producten in dit document gevonden. Klopt het bestand? Plak anders de regels als tekst.')
    marge = float(b['marge']) if b.get('marge') not in (None, '') else _marge()
    lijst = koppel(lijst, producten(A._at(), True), marge)
    waarsch = []
    geteld = int(round(float(r.get('aantalRegels') or 0)))
    if geteld and geteld != len(lijst):
        waarsch.append(f"Op het document staan volgens de natelling {geteld} productregels, er zijn er {len(lijst)} gelezen. Controleer of er een regel ontbreekt of dubbel staat.")
    totaal = int(round(float(r.get('totaalAantal') or 0)))
    if totaal and totaal != sum(x['qty'] for x in lijst):
        waarsch.append(f"Het document noemt in totaal {totaal} stuks, de regels tellen op tot {sum(x['qty'] for x in lijst)}. Controleer de aantallen.")
    twijfel = sum(1 for x in lijst if not x['sure'])
    if twijfel:
        waarsch.append(f"Bij {twijfel} regel(s) was het document niet goed leesbaar: controleer die (geel).")
    eerder = (_gezien().get('docs') or {}).get(vinger)
    if eerder:
        waarsch.append(f"Dit document is al eens ingelezen ({eerder.get('at', '')[:16].replace('T', ' ')} door {eerder.get('by', '?')}). Producten die toen zijn aangemaakt, staan hieronder als 'bestaat al'.")
    log.info('Producten importeren: %s regels uit %s %s (%s bestaand, %s lijkt, %s nieuw)', len(lijst), r.get('soort'), r.get('documentnummer') or '',
             sum(1 for x in lijst if x['status'] == 'bestaat'), sum(1 for x in lijst if x['status'] == 'lijkt'), sum(1 for x in lijst if x['status'] == 'nieuw'))
    return {'doc': {'kind': r.get('soort') or 'anders', 'supplier': r.get('leverancier') or '', 'number': r.get('documentnummer') or '', 'date': r.get('datum') or '',
                    'note': r.get('opmerking') or '', 'key': vinger, 'name': str(b.get('name') or '')[:200]},
            'lines': lijst, 'warnings': waarsch, 'margin': marge}


@api('vr.import.maak')
def vr_import_maak(c: Ctx, b: dict) -> dict:
    """{items: [{i, action: bestaand|nieuw, productId?, brand, name, model, sku, cost, price, qty, updateCost?}], doc: {key, supplier, number}, marge}.
    Maakt alleen 'nieuw' aan (na een verse controle op dubbel) en werkt bij 'bestaand' desgewenst de inkoopprijs bij."""
    from . import h_autotask as A
    from . import h_inventaris as INV
    from .h_voorraad import _CACHE, _eis_beheer, _wie, nieuw_product, producten
    _zet_auth(c)
    _eis_beheer(c)
    items = [x for x in (b.get('items') or []) if x.get('action') in ('bestaand', 'nieuw')][:MAX_REGELS]
    if not items:
        raise ApiFout('Kies minstens één regel om toe te voegen.')
    for x in items:   # eerst alles controleren: liever niets dan half
        naam = str(x.get('name') or '').strip()
        if x['action'] == 'bestaand' and not str(x.get('productId') or '').strip():
            raise ApiFout(f"Kies bij '{naam or '?'}' welk bestaand product het is, of kies 'nieuw product'.")
        if x['action'] == 'nieuw':
            if not naam:
                raise ApiFout('Elke nieuwe regel heeft een productnaam nodig.')
            for k, l in (('cost', 'inkoopprijs'), ('price', 'verkoopprijs')):
                try:
                    if x.get(k) in (None, '') or float(x[k]) < 0:
                        raise ValueError
                except (TypeError, ValueError):
                    raise ApiFout(f"Vul bij '{naam}' een geldige {l} in (0 of meer).") from None
    at = A._at()
    alle = producten(at, True)   # vers: wat een collega net aanmaakte telt mee
    op_id = {int(p['id']): p for p in alle}
    gemaakt: list[dict] = []     # in deze ronde aangemaakt (dezelfde regel twee keer = één product)
    uit = []
    for x in items:
        res = {'i': x.get('i'), 'name': str(x.get('name') or '').strip()}
        try:
            if x['action'] == 'bestaand':
                pid = int(x['productId'])
                p = op_id.get(pid)
                if not p:
                    raise ApiFout('dit product staat niet (meer) actief in Autotask')
                if x.get('updateCost') and x.get('cost') not in (None, '') and abs(float(p.get('cost') or 0) - float(x['cost'])) >= 0.01:
                    at.req('PATCH', 'Products', {'id': pid, 'unitCost': round(float(x['cost']), 2)})
                    res['costUpdated'] = True
                res.update(productId=pid, product=_kort(p), existed=True)
            else:
                q = {'brand': str(x.get('brand') or '').strip(), 'name': str(x.get('name') or '').strip(), 'model': str(x.get('model') or '').strip(),
                     'sku': str(x.get('sku') or '').strip()}
                p = next((p for p in [*gemaakt, *alle] if zelfde(q, p)), None) \
                    or next((p for p in gemaakt if _code(p['brand']) == _code(q['brand']) and _code(p['name']) == _code(q['name'])), None) \
                    or next((p for p in alle if _precies(q, p)), None)   # bijv. net aangemaakt terwijl Autotask geen antwoord gaf
                if p:
                    res.update(productId=int(p['id']), product=_kort(p), existed=True, reused=True)
                else:
                    body = {**q, 'cost': round(float(x['cost']), 2), 'price': round(float(x['price']), 2),
                            'description': f"Geïmporteerd uit {(b.get('doc') or {}).get('kind') or 'document'} {(b.get('doc') or {}).get('number') or ''} "
                                           f"van {(b.get('doc') or {}).get('supplier') or 'onbekende leverancier'}".strip()}
                    pid = nieuw_product(at, body)
                    try:
                        INV.item_voor(at, pid)   # in de Autotask-voorraad met 0: binnen melden boekt er later op bij
                    except ApiFout as e:
                        log.info('Nieuw product %s in de voorraad zetten: %s', pid, e)
                    p = {'id': pid, **{k: body[k] for k in ('brand', 'name', 'model', 'sku', 'cost', 'price')}}
                    gemaakt.append(p)
                    res.update(productId=pid, product=_kort(p), created=True)
            res['qty'] = max(1, int(float(x.get('qty') or 1)))
            res['price'] = round(float(x['price']), 2) if x.get('price') not in (None, '') else (res['product'].get('price') or 0)
        except (ApiFout, ValueError, TypeError) as e:
            res['error'] = str(e)[:200]
        uit.append(res)
    _CACHE.pop('prod', None)
    try:   # vastleggen: welk document, door wie, en de laatst gebruikte marge (voor collega's)
        d = json.loads(GEDEELD.lees_raw('product-import', 0) or '{}')
        doc = b.get('doc') or {}
        if doc.get('key'):
            d.setdefault('docs', {})[str(doc['key'])[:16]] = {'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie()['name'],
                                                            'supplier': str(doc.get('supplier') or '')[:100], 'number': str(doc.get('number') or '')[:60],
                                                            'created': [r['productId'] for r in uit if r.get('created')]}
            d['docs'] = dict(sorted(d['docs'].items(), key=lambda kv: kv[1].get('at', ''))[-300:])
        if b.get('marge') not in (None, ''):
            d['marge'] = float(b['marge'])
        GEDEELD.schrijf_raw('product-import', json.dumps(d, separators=(',', ':')))
    except (ApiFout, ValueError, TypeError) as e:
        log.info('Productimport vastleggen: %s', e)
    nieuw = sum(1 for r in uit if r.get('created'))
    fout = [r for r in uit if r.get('error')]
    c.L(f"Producten geïmporteerd: {nieuw} nieuw in Autotask, {sum(1 for r in uit if r.get('existed'))} bestonden al"
        + (f", {len(fout)} niet gelukt ({'; '.join(r['name'] + ': ' + r['error'] for r in fout[:3])})" if fout else '') + '.')
    return {'results': uit, 'created': nieuw, 'errors': len(fout)}
