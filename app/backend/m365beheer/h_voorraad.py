"""Voorraad (startscherm > Voorraad): producten (Autotask Products: merk, product, inkoop- en verkoopprijs), aantallen op
voorraad, producten op tickets (TicketCharges) en een bestellijst.

- Producten staan in Autotask (Products), zodat ze op tickets en in de facturatie terechtkomen. Toevoegen en wijzigen: sales en de
  app-beheerder. Verplicht bij Autotask: name, isActive, isSerialized, productBillingCodeID (een Material Cost Code;
  `_codeveld` valt terug op chargeBillingCodeID als Autotask dat veld kent).
- Aantallen staan sinds v2.116.11 in Autotask Inventory (h_inventaris.py): de app is het invoerscherm, Autotask de administratie.
  De bestellijst (aanvragen van collega's) staat in de app (gedeeld 'voorraad'); 'besteld' maakt een inkooporder in Autotask,
  'binnen' ontvangt die (Autotask boekt bij). Iedereen mag aantallen bijwerken en een bestelling als binnen melden.
- Product op een ticket: POST Tickets/{id}/Charges (productID, aantal, prijs; isBillableToCompany) en 1 eraf van de voorraad.
  Niet op voorraad of bestaat niet: de medewerker zet het op de bestellijst (gekoppeld aan het ticket). Sales bestelt en zet
  'besteld'; wie het binnen meldt, zet het op voorraad en (bij een bestelling voor een ticket) direct op dat ticket.
NIET getest met een echte Autotask (chargeType/costType-waarden, child-URL Charges, Material Cost Code).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from . import h_inventaris as INV
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth
from .rechten import is_sales, is_voorraadbeheer  # noqa: F401

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_CACHE: dict = {}
VELDEN = ['id', 'name', 'manufacturerName', 'manufacturerProductName', 'sku', 'unitCost', 'unitPrice', 'description', 'isActive']


def _codeveld(at) -> str:
    """Naam van het Material Cost Code-veld bij Products: productBillingCodeID (REST), anders chargeBillingCodeID."""
    v = INV.velden(at, 'Products')
    if 'productBillingCodeID' in v or not v:
        return 'productBillingCodeID'
    return 'chargeBillingCodeID' if 'chargeBillingCodeID' in v else 'productBillingCodeID'


# Stand van een bestelling (`status`): open (te bestellen), besteld, binnen; of gestopt met een reden: geannuleerd, retour, beschadigd.
# 'binnen' is niet 'geleverd': `deliveredAt`/`deliveredBy` zegt wanneer de klant het kreeg (vr.geleverd in h_bestelproces).
# `deliver` = deze bestelling is van na de invoering van die stap; alleen dan wacht Facturatie op de levering (oude bestellingen niet).
LOPEND = ('open', 'besteld')
GESTOPT = ('geannuleerd', 'retour', 'beschadigd')


class _Stand(dict):
    """De bestellijst zoals gelezen; bij een verse lezing met `versie` = (eTag, ruwe tekst), zodat _bewaar kan samenvoegen."""
    versie = None
    fout = ''   # niet leeg = de gedeelde opslag was niet te lezen (de lijst is dan leeg omdat hij onbekend is, niet omdat er niets loopt)


def _vorm_stand(w) -> _Stand:
    try:
        d = json.loads(w) if w else {}
        if not isinstance(d, dict):
            raise ValueError('geen object')
    except ValueError:   # nooit als lege lijst verder: de eerstvolgende wijziging zou dan alle bestellingen overschrijven
        raise ApiFout('De bestellijst in de gedeelde opslag is beschadigd en kan niet gelezen worden. Er is niets gewijzigd.') from None
    # priceOpen (v2.124.3): binnen gemeld zonder prijs {productId: {name, by, at, tickets: [ticketId]}}; sales/administratie vult hem later in
    return _Stand({'orders': d.get('orders') or [], 'hidden': d.get('hidden') or [], 'priceOpen': d.get('priceOpen') or {},
                   'customPrice': d.get('customPrice') or {}, 'min': d.get('min') or {}})   # v2.126.3: ticketregels met een bewust afwijkende prijs {chargeId: prijs}   # aantallen: Autotask Inventory (INV.stand)


def _stand(vers: bool = False) -> dict:
    if not vers:
        w = GEDEELD.lees_raw('voorraad', 30)
        d = _vorm_stand(w)
        if w is None and getattr(GEDEELD, 'fout', ''):
            d.fout = str(GEDEELD.fout)
        return d
    if not hasattr(GEDEELD, 'lees_vers_tag'):   # eenvoudige opslag zonder versies (tests)
        return _vorm_stand(GEDEELD.lees_raw('voorraad', 0))
    w, tag = GEDEELD.lees_vers_tag('voorraad')
    d = _vorm_stand(w)
    d.versie = (tag, w)
    return d


def _snoei(d: dict) -> dict:
    grens = datetime.now().timestamp() - 120 * 86400   # binnengekomen (en gestopte) bestellingen 4 maanden bewaren
    klaar = lambda o: max(_ts(o.get('receivedAt')), _ts(o.get('deliveredAt')), _ts(o.get('stoppedAt')))  # noqa: E731
    d['orders'] = [o for o in d['orders'] if o.get('status') in LOPEND or te_leveren(o) or open_afwijkingen(o) or o.get('poCheck') or klaar(o) >= grens]
    return {k: v for k, v in d.items() if k != 'stock'}   # oude app-aantallen niet meer bewaren


def _bewaar(d: dict) -> None:
    """Bewaren. Gelezen met _stand(True)? Dan met versiecontrole: wijzigde een collega (andere app) de bestellijst intussen, dan
    worden beide wijzigingen samengevoegd (per bestelling: wat deze app wijzigde gaat voor, de rest van de collega blijft) en
    opnieuw geschreven. Zo gaat er nooit een bestelling of wijziging van een collega verloren (v2.160)."""
    versie = getattr(d, 'versie', None)
    if not versie or not versie[0]:
        GEDEELD.schrijf_raw('voorraad', json.dumps(_snoei(d), separators=(',', ':')))
        _CACHE.clear()
        return
    tag, ruw = versie
    basis = dict(_vorm_stand(ruw))
    mijn = dict(d)
    for poging in range(6):
        try:
            GEDEELD.schrijf_als('voorraad', json.dumps(_snoei(mijn), separators=(',', ':')), tag)
            break
        except Botsing:
            log.info('Bestellijst: tegelijk gewijzigd door een collega; samenvoegen (%s)', poging + 1)
            hun_w, tag = GEDEELD.lees_vers_tag('voorraad')
            hun = dict(_vorm_stand(hun_w))
            mijn = _samenvoegen(basis, mijn, hun)
            basis = hun
            time.sleep(0.2 * (poging + 1))
    else:
        raise ApiFout('De bestellijst werd steeds tegelijk door een collega gewijzigd. Ververs en probeer het opnieuw.')
    if mijn is not d:
        d.clear()
        d.update(mijn)
    d.versie = None   # nieuwe versie onbekend: wie nog eens wil schrijven, leest eerst vers
    _CACHE.clear()


_GEEN = object()


def _samenvoegen(basis: dict, mijn: dict, hun: dict) -> dict:
    """Drieweg samenvoegen: basis = wat deze app las, mijn = met de wijzigingen van deze app, hun = wat er nu staat (collega)."""
    uit = dict(hun)
    for k in set(basis) | set(mijn):
        b, m = basis.get(k, _GEEN), mijn.get(k, _GEEN)
        if k == 'orders':
            uit[k] = _orders_samen(basis.get(k) or [], mijn.get(k) or [], hun.get(k) or [])
        elif m == b:
            continue   # niet door deze app gewijzigd: die van de collega houden
        elif isinstance(m, dict):
            bb, h = (b if isinstance(b, dict) else {}), dict(hun.get(k) or {})
            for kk in set(bb) | set(m):
                if m.get(kk, _GEEN) != bb.get(kk, _GEEN):
                    if kk in m:
                        h[kk] = m[kk]
                    else:
                        h.pop(kk, None)
            uit[k] = h
        elif isinstance(m, list):
            bb = b if isinstance(b, list) else []
            weg = [x for x in bb if x not in m]
            h = [x for x in (hun.get(k) or []) if x not in weg]
            uit[k] = h + [x for x in m if x not in bb and x not in h]
        elif m is _GEEN:
            uit.pop(k, None)
        else:
            uit[k] = m
    return uit


def _orders_samen(basis: list, mijn: list, hun: list) -> list:
    bi, mi = {o['id']: o for o in basis}, {o['id']: o for o in mijn}
    hi = {o['id'] for o in hun}
    uit = []
    for o in hun:
        i = o['id']
        if i in bi and i not in mi:
            continue   # door deze app weggehaald
        uit.append(mi[i] if i in mi and mi[i] != bi.get(i) else o)   # door deze app gewijzigd = die van deze app
    uit += [o for o in mijn if o['id'] not in bi and o['id'] not in hi]   # door deze app toegevoegd
    return uit


def hist(o: dict, wat: str, tekst: str = '', wie: str = '', doc: str = '') -> None:
    """v2.160: historie per bestelling (wat er gebeurde, wanneer, door wie of door welk document); laatste 30 regels.
    wat: aangevraagd, akkoord, besteld, terug, verwerkt, levering, binnen, deellevering, geleverd, gekoppeld, gewijzigd, afwijking, opgelost,
    geannuleerd, retour, beschadigd, ongedaan, notitie."""
    x = {'at': datetime.now().isoformat(timespec='minutes'), 'what': wat, 'text': str(tekst or '')[:200], 'by': str(wie or '')[:80], 'doc': str(doc or '')[:20]}
    o['history'] = ((o.get('history') or []) + [{k: v for k, v in x.items() if v}])[-30:]


def _ts(s) -> float:
    try:
        return datetime.fromisoformat(str(s)).timestamp()
    except (TypeError, ValueError):
        return 0


def _eis_beheer(c: Ctx) -> None:
    if not is_voorraadbeheer(c.staat):
        raise ApiFout('Producten en prijzen wijzigen doen sales en de app-beheerder.')


def _wie() -> dict:
    from . import h_autotask as A
    try:
        ik = A.ik_namens(A._at())
        return {'id': ik['id'], 'name': ik['name']}
    except ApiFout:
        a = A._AUTH.get('auth')
        return {'id': None, 'name': str(((a.account or {}) if a else {}).get('name') or '')}


def _materiaalcode(at) -> int | None:
    """Material Cost Code voor nieuwe producten (verplicht in Autotask): de code van bestaande producten, anders de eerste
    actieve BillingCode van dat soort (voorkeur hardware/materiaal in de naam)."""
    if 'mat' in _CACHE:
        return _CACHE['mat']
    w = None
    veld = _codeveld(at)
    try:
        p = at.query('Products', [{'op': 'exist', 'field': veld}], ['id', veld], 1)
        w = p[0].get(veld) if p else None
    except ApiFout as e:
        log.info('Material Cost Code van bestaande producten: %s', e)
    if w is None:
        soort = next((p['value'] for p in at.picklists('BillingCodes').get('useType', []) if re.search(r'material|materia', str(p.get('label') or ''), re.I)), None)
        if soort is not None:
            codes = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': soort}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name'], 50)
            codes.sort(key=lambda x: 0 if re.search(r'hardware|materia|product', str(x.get('name') or ''), re.I) else 1)
            w = codes[0]['id'] if codes else None
    if w is not None:   # niets gevonden: niet onthouden, zodat een later aangemaakte code wel gevonden wordt
        _CACHE['mat'] = w
    return w


def producten(at, vers: bool = False) -> list[dict]:
    item = _CACHE.get('prod')
    if item and not vers and time.time() - item[0] < 60:
        return item[1]
    r = at.query('Products', [{'op': 'eq', 'field': 'isActive', 'value': True}], VELDEN, 3000, 3000)
    uit = [{'id': p['id'], 'brand': p.get('manufacturerName') or '', 'name': p.get('name') or '', 'model': p.get('manufacturerProductName') or '',
            'sku': p.get('sku') or '', 'cost': float(p.get('unitCost') or 0), 'price': float(p.get('unitPrice') or 0),
            'description': p.get('description') or ''} for p in r
           # systeemproducten van Autotask ('Equipment', 'None', zonder merk/prijs) zijn niet te verwijderen en voor niemand nuttig: niet tonen
           if not (str(p.get('name') or '').strip().lower() in ('equipment', 'none', '') and not p.get('manufacturerName') and not p.get('unitPrice'))]
    uit.sort(key=lambda p: (p['brand'].lower(), p['name'].lower()))
    _CACHE['prod'] = (time.time(), uit)
    return uit


def _vorm_order(o: dict) -> dict:
    sleutel, label, kleur = stand(o)
    return {'state': sleutel, 'stateLabel': label, 'stateColor': kleur, 'late': te_laat(o), 'toDeliver': te_leveren(o),
            'canDeliver': kan_leveren(o), 'openDeviations': open_afwijkingen(o)} | {k: o.get(k) for k in ('id', 'at', 'by', 'brand', 'name', 'qty', 'note', 'ticketId', 'ticketNumber', 'ticketTitle', 'company', 'productId',
                                  'status', 'orderedAt', 'orderedBy', 'supplier', 'supplierId', 'receivedAt', 'receivedBy', 'charged', 'contactId',
                                  'poId', 'poNumber', 'poItemId', 'poError', 'cost', 'supplierRef', 'delivery', 'docs', 'stage', 'stageAt', 'codes',
                                  'kenmerk', 'expected', 'shipRef', 'partOf', 'orderRefs', 'projectId', 'projectName', 'taskId', 'taskTitle', 'companyId',
                                  'quoteNumber', 'opportunityId', 'source', 'price', 'offerId', 'quoteLine', 'chargeError', 'history', 'deliver', 'deliveredAt',
                                  'deliveredBy', 'wanted', 'responsible', 'responsibleKey', 'approval', 'approvedAt', 'approvedBy', 'deviations', 'partly', 'stoppedAt',
                                  'stoppedBy', 'stopReason', 'poCheck', 'chargeId', 'fromStock')}


STAP_LABEL = {'bevestigd': 'bevestigd door de leverancier', 'verzonden': 'verzonden, onderweg', 'afhaalpunt': 'ligt klaar bij het afhaalpunt',
              'bezorgd': 'bezorgd, nog binnen melden'}


def _dag(s) -> str:
    """Datum als JJJJ-MM-DD, of '' als er geen leesbare datum staat."""
    m = re.match(r'(\d{4}-\d{2}-\d{2})', str(s or ''))
    return m.group(1) if m else ''


def _dag_nl(s) -> str:
    d = _dag(s)
    return f'{d[8:10]}-{d[5:7]}-{d[:4]}' if d else ''


def verwacht(o: dict) -> str:
    """Wanneer het er zou moeten zijn: de dag van de vervoerder, anders die van de leverancier. Zelf een latere datum ingevuld = die."""
    lev, exp = _dag((o.get('delivery') or {}).get('date')), _dag(o.get('expected'))
    return max(lev, exp) if o.get('expectedHand') and exp else lev or exp


def te_laat(o: dict, vandaag: str = '') -> str:
    """Waarom deze bestelling te laat is, in gewone taal; '' = niet te laat. Bezorgd volgens de vervoerder is niet te laat (nog binnen melden)."""
    vandaag = vandaag or f'{datetime.now():%Y-%m-%d}'
    if o.get('status') == 'besteld' and o.get('stage') != 'bezorgd' and (o.get('delivery') or {}).get('status') != 'bezorgd':
        d = verwacht(o)
        if d and d < vandaag:
            return f'verwacht op {_dag_nl(d)}, nog niet binnen'
    w = _dag(o.get('wanted'))
    if w and w < vandaag and (o.get('status') in LOPEND or te_leveren(o)):
        return f'de klant wilde het op {_dag_nl(w)} hebben'
    return ''


def open_afwijkingen(o: dict) -> list[dict]:
    return [x for x in o.get('deviations') or [] if not x.get('solvedAt')]


def kan_leveren(o: dict) -> bool:
    """Binnen, voor een klant (ticket of project) en nog niet als geleverd gemeld."""
    return o.get('status') == 'binnen' and bool(o.get('ticketId') or o.get('projectId')) and not o.get('deliveredAt')


def te_leveren(o: dict) -> bool:
    """Moet nog naar de klant. Alleen bestellingen van na de invoering (`deliver`); oudere gaan zoals voorheen."""
    return bool(o.get('deliver')) and kan_leveren(o)


def _gefactureerd() -> tuple[set, set]:
    """(verwerkt, op nul gezet): regels uit Facturatie ('p<id>' = product op een ticket, 'q<id>' = op een project). De app is daarin leidend."""
    item = _CACHE.get('fact')
    if item and time.time() - item[0] < 60:
        return item[1]
    try:
        from .h_facturatie import _stand as _fa
        f = _fa()
        uit = ({str(i) for v in f['verwerkt'] for i in v.get('ids') or []}, {str(v.get('id')) for v in f['nul']})
    except Exception as e:  # noqa: BLE001 - dan alleen 'Geleverd', nooit een gok
        log.info('Bestellingen: facturatie niet gelezen: %s', str(e)[:120])
        uit = (set(), set())
    _CACHE['fact'] = (time.time(), uit)
    return uit


def in_exact() -> set:
    """Regels ('p<id>' product op een ticket, 'q<id>' op een project) die in de app op Verwerkt in Exact staan. Autotask weet dat pas bij de
    maandelijkse Approve & Post (isBilled), dus daar alleen kun je niet op afgaan. Niet te lezen = fout (nooit 'dan maar niets')."""
    from .h_facturatie import _stand as _fa
    return {str(i) for v in _fa(True)['verwerkt'] for i in v.get('ids') or []}


def _eis_niet_in_exact(sleutel: str, wat: str) -> None:
    if sleutel in in_exact():
        raise ApiFout(f'Dit product staat al als verwerkt in Exact in Facturatie en kan niet meer {wat}. Komt er iets bij, zet dat dan als aparte regel '
                      'neer. Klopt de factuur niet, laat de administratie hem dan eerst terugzetten.')


def factuurregel(o: dict) -> str:
    """Sleutel van deze bestelling in Facturatie, '' als niet bekend is welke regel het is (oudere bestellingen)."""
    return f"{'p' if o.get('ticketId') else 'q'}{int(o['chargeId'])}" if o.get('chargeId') and o.get('charged') else ''


def stand(o: dict) -> tuple[str, str, str]:
    """(sleutel, label, kleur): de ene plek waar de stand van een bestelling wordt bepaald. Sleutels: akkoord, aangevraagd, besteld, deels,
    binnen, geleverd, factureerbaar, gefactureerd, afwijking, geannuleerd, retour, beschadigd."""
    s = o.get('status')
    if s in GESTOPT:
        return s, {'geannuleerd': 'Geannuleerd', 'retour': 'Retour', 'beschadigd': 'Beschadigd'}[s], 'r' if s == 'beschadigd' else 'mu'
    label, kleur = _basis_status(o)
    if open_afwijkingen(o):
        return 'afwijking', f'Afwijking nalopen: {label[:1].lower() + label[1:]}', 'r'
    if s == 'open':
        return ('akkoord' if o.get('approval') == 'wacht' else 'aangevraagd'), label, kleur
    if s == 'besteld':
        return ('deels' if o.get('partly') else 'besteld'), label, kleur
    regel = factuurregel(o)
    gedaan, nul = _gefactureerd() if regel else (set(), set())
    if regel and regel in gedaan:
        return 'gefactureerd', 'Geleverd en gefactureerd' if o.get('deliveredAt') else 'Gefactureerd', 'g'
    if s == 'binnen' and o.get('deliveredAt') and not (o.get('chargeError') and not o.get('charged')):
        if regel and regel in nul:
            return 'geleverd', 'Geleverd, wordt niet in rekening gebracht', 'g'
        return ('factureerbaar', 'Geleverd, klaar voor facturatie', 'g') if regel else ('geleverd', label, kleur)
    return str(s or ''), label, kleur


def order_status(o: dict) -> tuple[str, str]:
    """(label, kleur) van een bestelling in gewone taal, voor het ticket (v2.121.4)."""
    return stand(o)[1:]


def _basis_status(o: dict) -> tuple[str, str]:
    s = o.get('status')
    if s == 'open' and o.get('approval') == 'wacht':
        return 'Wacht op akkoord van de klant', 'o'
    if s == 'open':
        return 'Nog te bestellen (sales)', 'o'
    if s == 'besteld':
        return ('Deels binnen, de rest is ' if o.get('partly') else 'Besteld, ') + STAP_LABEL.get(o.get('stage') or '', 'onderweg'), 'o' if o.get('partly') else 'b'
    if s == 'binnen':
        waar = 'het ticket' if o.get('ticketId') else 'het project' if o.get('projectId') else ''
        if o.get('chargeError') and not o.get('charged'):   # audit C2
            return f'Binnen, maar nog niet op {waar} gezet', 'o'
        if o.get('deliveredAt'):
            return 'Geleverd aan de klant', 'g'
        if te_leveren(o):
            return 'Binnen, nog leveren aan de klant', 'b'
        return 'Binnen' + (f', op {waar} gezet' if waar and o.get('charged') else ', op voorraad' if not waar else ''), 'g'
    return str(s or ''), 'mu'


def voor_tickets() -> dict:
    """{ticketId: {open, ordered, received, label}}: bestellingen per ticket voor chips in ticketlijsten en het ticketvenster (v2.121.4)."""
    uit: dict = {}
    for o in _stand()['orders']:
        try:
            tid = int(o.get('ticketId'))
        except (TypeError, ValueError):
            continue
        if o.get('status') in GESTOPT:
            continue   # geannuleerd, retour of beschadigd: loopt niet meer
        d = uit.setdefault(tid, {'open': 0, 'ordered': 0, 'received': 0, 'delivered': 0, 'toDeliver': 0, 'late': 0})
        d['toDeliver'] += te_leveren(o)
        d['late'] += bool(te_laat(o))
        k = {'open': 'open', 'besteld': 'ordered', 'binnen': 'received'}.get(o.get('status'))
        if k:
            d[k] += 1
        if o.get('status') == 'besteld' and o.get('stage') == 'bezorgd':
            d['delivered'] += 1
    for d in uit.values():
        delen = [f"{d['open']} te bestellen" if d['open'] else '',
                 f"{d['delivered']} bezorgd, binnen melden" if d['delivered'] else '',
                 f"{d['ordered'] - d['delivered']} besteld, onderweg" if d['ordered'] - d['delivered'] else '',
                 f"{d['toDeliver']} binnen, nog leveren" if d['toDeliver'] else '',
                 f"{d['late']} te laat" if d['late'] else '']
        d['label'] = ' · '.join(x for x in delen if x) or 'bestelling binnen'
        d['busy'] = bool(d['open'] or d['ordered'])
    return uit


@api('vr.overzicht')
def vr_overzicht(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    try:
        herstel_alles(at)
    except Exception as e:  # noqa: BLE001
        log.info('Voorraad: achtergrondherstel niet gestart: %s', e)
    st = _stand(bool(b.get('fresh')))
    voorraad, fout = {}, ''
    try:
        voorraad = INV.stand(at, bool(b.get('fresh')))
    except ApiFout as e:
        fout = f'Voorraad uit Autotask niet gelezen: {str(e)[:200]}'
    if getattr(st, 'fout', ''):
        fout = '; '.join(x for x in (fout, f'Bestellijst niet gelezen (gedeelde opslag): {st.fout[:200]}') if x)
    prods = [{**p, 'stock': voorraad.get(str(p['id']), 0), 'min': int(st['min'].get(str(p['id'])) or 0)} for p in producten(at, bool(b.get('fresh'))) if p['id'] not in st['hidden']]
    if not fout and _minimum_aanvullen(prods):   # v2.142: onder de minimumvoorraad = vanzelf op de bestellijst
        st = _stand(True)
    try:   # v2.123.7: bestellingen uit een offerte met het verkeerde product herstellen (eenmalig per 10 min)
        from .h_bestelproces import herstel_offerte_bestellingen
        if herstel_offerte_bestellingen({p['id']: p for p in prods}):
            st = _stand(True)
    except Exception as e:  # noqa: BLE001
        log.info('Bestellijst herstellen: %s', str(e)[:160])
    orders = sorted((_vorm_order(o) for o in st['orders']), key=lambda o: ({'open': 0, 'besteld': 1}.get(o['status'], 2), o.get('at') or ''))
    open_ = [o for o in orders if o['status'] == 'open']
    from .rechten import is_directie
    docs = {}
    try:   # v2.116.20: pakbonnen, facturen en verzendmails bij de bestelling (soort, nummer, datum) voor het bestelproces
        from .h_pakbon import _lees
        nodig = {i for o in orders for i in o.get('docs') or []}
        docs = {x['id']: {'id': x['id'], 'kind': x.get('kind'), 'number': x.get('number') or '', 'received': x.get('received') or '',
                          'supplier': x.get('supplierMatch') or x.get('supplier') or ''} for x in _lees()['docs'] if x.get('id') in nodig}
    except Exception as e:  # noqa: BLE001
        log.info('Documenten bij bestellingen: %s', e)
    try:   # v2.161: wie er kijkt (filter 'Alleen mijn acties': aangevraagd of besteld door mij)
        ik = _wie()['name']
    except Exception:  # noqa: BLE001
        ik = ''
    return {'products': prods, 'orders': orders, 'docs': docs, 'canEdit': is_voorraadbeheer(c.staat), 'canReset': is_directie(c.staat), 'stockError': fout, 'me': ik,
            'priceOpen': st.get('priceOpen') or {}, 'canPrice': mag_prijs(c),
            'totals': {'products': len(prods), 'inStock': sum(1 for p in prods if p['stock'] > 0), 'units': sum(max(0, p['stock']) for p in prods),
                       'value': round(sum(max(0, p['stock']) * p['cost'] for p in prods), 2), 'toOrder': len(open_),
                       'ordered': sum(1 for o in orders if o['status'] == 'besteld'), 'late': sum(1 for o in orders if o['late']),
                       'toDeliver': sum(1 for o in orders if o['toDeliver']), 'deviations': sum(1 for o in orders if o['openDeviations']),
                       'delivered': sum(1 for o in orders if o['status'] == 'besteld' and o.get('stage') == 'bezorgd')}}



def _minimum_aanvullen(prods: list) -> int:
    """v2.142: producten met een minimumvoorraad die eronder zitten en nog niet op de bestellijst of onderweg zijn, komen er vanzelf op
    (aangevuld tot het minimum). Geen e-mail: sales ziet het in de werklijst. Geeft het aantal nieuwe bestellingen."""
    laag = [p for p in prods if p.get('min', 0) > 0 and p['stock'] < p['min']]
    if not laag:
        return 0
    nieuw = 0
    with _lock:
        st = _stand(True)
        voor = [o for o in st['orders'] if o.get('status') in ('open', 'besteld') and not o.get('ticketId') and not o.get('projectId')]
        for p in laag:
            if any(o.get('productId') == p['id'] and o['status'] == 'open' for o in voor):
                continue   # staat al op de bestellijst
            komt = sum(int(o.get('qty') or 0) for o in voor if o.get('productId') == p['id'])   # al onderweg voor de voorraad
            tekort = p['min'] - max(0, p['stock']) - komt
            if tekort <= 0:
                continue
            st['orders'].append({'id': uuid.uuid4().hex[:10], 'at': datetime.now().isoformat(timespec='minutes'), 'by': 'Automatisch (minimumvoorraad)',
                                 'brand': p.get('brand') or '', 'name': p['name'], 'qty': tekort, 'productId': p['id'],
                                 'note': f"Nog {max(0, p['stock'])} op voorraad{f' en {komt} onderweg' if komt else ''}, minimum is {p['min']}.", 'status': 'open', 'source': 'minimum',
                                 'ticketId': None, 'ticketNumber': None, 'ticketTitle': None, 'company': '', 'charged': False, 'contactId': None, 'deliver': True})
            nieuw += 1
        if nieuw:
            _bewaar(st)
    if nieuw:
        log.info('Voorraad: %d product(en) onder het minimum op de bestellijst gezet.', nieuw)
    return nieuw


@api('vr.min')
def vr_min(c: Ctx, b: dict) -> dict:
    """v2.142 {id, min}: minimumvoorraad van een product (0 = geen). Zakt de voorraad eronder, dan komt het vanzelf op de bestellijst."""
    _zet_auth(c)
    _eis_beheer(c)
    pid, mn = int(b['id']), max(0, min(999, int(b.get('min') or 0)))
    with _lock:
        st = _stand(True)
        if mn:
            st['min'][str(pid)] = mn
        else:
            st['min'].pop(str(pid), None)
        _bewaar(st)
    c.L(f"Minimumvoorraad {'op ' + str(mn) if mn else 'uit'} gezet.")
    return {'id': pid, 'min': mn}


@api('vr.product.opslaan')
def vr_product_opslaan(c: Ctx, b: dict) -> dict:
    """Product toevoegen of wijzigen (merk, product, type/artikelnummer, inkoop- en verkoopprijs), optioneel met aantal op voorraad."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    at = A._at()
    pid = nieuw_product(at, b) if not b.get('id') else int(b['id'])
    if b.get('id'):
        body = {'id': pid, 'name': str(b.get('name') or '').strip()[:1000], 'manufacturerName': str(b.get('brand') or '').strip()[:100] or None,
                'manufacturerProductName': str(b.get('model') or '').strip()[:50] or None, 'sku': str(b.get('sku') or '').strip()[:50] or None,
                'unitCost': round(float(b.get('cost') or 0), 2), 'unitPrice': round(float(b.get('price') or 0), 2),
                'description': str(b.get('description') or '').strip()[:2000] or None}
        if not body['name']:
            raise ApiFout('Vul de productnaam in.')
        oud = next((x for x in producten(at) if x['id'] == pid), None)
        at.req('PATCH', 'Products', body)
        if oud:
            n, ff = charges_bijwerken(at, pid, oud, {'brand': body['manufacturerName'] or '', 'name': body['name'], 'price': body['unitPrice'], 'cost': body['unitCost']})
            if n:
                c.L(f'Ook bijgewerkt op {n} ticketregel(s) die nog niet gefactureerd zijn.')
            for f in ff[:3]:
                c.L(f'Niet bijgewerkt op een ticket: {f}')
        if body['unitPrice'] > 0 and str(pid) in (_stand().get('priceOpen') or {}):
            _, ff = prijs_doorzetten(at, pid, body['unitPrice'], body['unitCost'])
            _prijs_klaar(pid, ff)
            for f in ff[:3]:
                c.L(f'FOUT: prijs niet op het ticket gezet: {f}')
    fout = ''
    if b.get('stock') not in (None, ''):
        try:
            INV.zet(at, pid, int(b['stock']), 'Telling (Justdata beheer)')
        except ApiFout as e:   # het product staat er al: geen fout op het geheel, anders maakt iemand het nog eens aan
            fout = f"Het product is {'gewijzigd' if b.get('id') else 'toegevoegd'}, maar het aantal op voorraad is niet aangepast: {str(e)[:200]}"
            c.L(f'Let op: {fout}')
    _CACHE.pop('prod', None)
    c.L(f"Product {'gewijzigd' if b.get('id') else 'toegevoegd'}: {(str(b.get('brand') or '') + ' ' + str(b.get('name') or '')).strip()}.")
    return {'id': pid, 'stockError': fout}


def _charges_weg(tid) -> None:
    """Ticketregels gewijzigd: eigen cache en het overzicht in het ticketvenster (oa.afname) direct bijwerken."""
    _CACHE.pop(('charges', int(tid)), None)
    try:
        from .h_offerteaanvraag import _TC
        _TC.pop(int(tid), None)
        _TC.pop(str(tid), None)
    except Exception:  # noqa: BLE001
        pass


def _charge_naam(p: dict) -> str:
    return (f"{p.get('brand') or ''} {p.get('name') or ''}".strip() or 'Product')[:100]


def _charge_patch(at, tid, body: dict) -> None:
    try:
        at.req('PATCH', f'Tickets/{int(tid)}/Charges', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('PATCH', 'TicketCharges', body)


def charges_bijwerken(at, pid: int, oud: dict, nieuw: dict) -> tuple[int, list[str]]:
    """v2.126.1: product in de voorraad gewijzigd (naam, merk, prijs): ook op de ticketregels die nog niet gefactureerd zijn.
    Alleen wat nog gelijk was aan de oude productgegevens (een bewust afwijkende prijs op een ticket blijft staan)."""
    oud_naam, nieuw_naam = _charge_naam(oud), _charge_naam(nieuw)
    op, np_ = round(float(oud.get('price') or 0), 2), round(float(nieuw.get('price') or 0), 2)
    oc, nc = round(float(oud.get('cost') or 0), 2), round(float(nieuw.get('cost') or 0), 2)
    if oud_naam == nieuw_naam and op == np_ and oc == nc:
        return 0, []
    try:
        ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'productID', 'value': int(pid)}, {'op': 'eq', 'field': 'isBilled', 'value': False}],
                      ['id', 'ticketID', 'name', 'unitPrice', 'unitCost', 'isBilled'], 500)
        klaar = in_exact() if ch else set()
        st = _stand()
        afgesproken = set(st.get('customPrice') or {}) | {str(o['chargeId']) for o in st['orders'] if o.get('ticketId') and o.get('chargeId') and o.get('price')}
    except ApiFout as e:
        return 0, [str(e)[:120]]
    n, fouten = 0, []
    for x in ch:
        if x.get('isBilled') or f"p{x['id']}" in klaar:   # al gefactureerd: blijft zoals het op de factuur staat
            continue
        body = {'id': x['id']}
        if str(x.get('name') or '') == oud_naam and oud_naam != nieuw_naam:
            body['name'] = nieuw_naam
        if round(float(x.get('unitPrice') or 0), 2) in (op, 0) and op != np_ and str(x['id']) not in afgesproken:
            body['unitPrice'] = np_
        if round(float(x.get('unitCost') or 0), 2) in (oc, 0) and oc != nc:
            body['unitCost'] = nc
        if len(body) == 1:
            continue
        try:
            _charge_patch(at, x['ticketID'], body)
            n += 1
            _CACHE.pop(('charges', int(x['ticketID'])), None)
        except ApiFout as e:
            fouten.append(f"ticket {x.get('ticketID')}: {str(e)[:120]}")
    return n, fouten


def nieuw_product(at, b: dict) -> int:
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Vul de productnaam in.')
    code = _materiaalcode(at)
    if code is None:
        raise ApiFout('Autotask heeft geen Material Cost Code (nodig voor producten). Maak er een aan in Autotask (Admin > Billing Codes).')
    body = {'name': naam[:1000], 'manufacturerName': str(b.get('brand') or '').strip()[:100] or None,
            'manufacturerProductName': str(b.get('model') or '').strip()[:50] or None, 'sku': str(b.get('sku') or '').strip()[:50] or None,
            'unitCost': round(float(b.get('cost') or 0), 2), 'unitPrice': round(float(b.get('price') or 0), 2), 'isActive': True, 'isSerialized': False,
            _codeveld(at): code, 'description': str(b.get('description') or '').strip()[:2000] or None}
    r = at.req('POST', 'Products', {k: v for k, v in body.items() if v is not None})
    pid = (r or {}).get('itemId')
    if not pid:
        raise ApiFout('Autotask gaf geen productnummer terug.')
    _CACHE.pop('prod', None)
    return int(pid)


@api('vr.product.weg')
def vr_product_weg(c: Ctx, b: dict) -> dict:
    """Autotask kan producten niet verwijderen: inactief zetten (verdwijnt uit de lijst)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    verberg = False
    try:
        A._at().req('PATCH', 'Products', {'id': int(b['id']), 'isActive': False})
    except ApiFout as e:
        if 'system product' not in str(e).lower():   # systeemproducten zijn in Autotask niet te wijzigen: alleen hier verbergen
            raise
        verberg = True
    if verberg:
        with _lock:
            st = _stand(True)
            st['hidden'] = sorted(set(st['hidden']) | {int(b['id'])})
            _bewaar(st)
    _CACHE.pop('prod', None)
    c.L('Product uit de voorraadlijst gehaald (inactief in Autotask).')
    return {}


@api('vr.voorraad')
def vr_voorraad(c: Ctx, b: dict) -> dict:
    """Aantal op voorraad bijwerken: {id, delta} (+1/-1) of {id, stock} (vast aantal). Iedereen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['id'])
    reden = str(b.get('reason') or '').strip()[:100]
    if b.get('stock') is not None:
        nu = INV.zet(at, pid, int(b['stock']), reden or 'Telling (Justdata beheer)')
    elif int(b.get('delta') or 0) > 0:
        nu = INV.bijboeken(at, pid, int(b['delta']), reden=reden or 'Bijgeboekt (Justdata beheer)')
    else:
        nu = INV.afboeken(at, pid, -int(b.get('delta') or 0), reden or 'Afgeboekt (Justdata beheer)')
    c.L(f"Voorraad in Autotask bijgewerkt: nu {nu}.")
    return {'stock': nu}


# ---------------------------------------------------------------- product op een ticket
def _pl_waarde(at, ent: str, veld: str, patroon: str):
    lijst = at.picklists(ent).get(veld, [])
    return next((p['value'] for p in lijst if re.search(patroon, str(p.get('label') or ''), re.I)),
                next((p['value'] for p in lijst if p.get('default')), lijst[0]['value'] if lijst else None))


def ticket_product(at, ticket_id: int, product: dict, aantal: float, prijs: float | None = None, voorraad: bool = True) -> dict:
    """Product als kosten (TicketCharge) op het ticket; factureerbaar aan de klant. Haalt het van de voorraad af."""
    body = {'ticketID': int(ticket_id), 'productID': int(product['id']), 'name': (f"{product.get('brand') or ''} {product.get('name') or ''}".strip() or 'Product')[:100],
            'unitQuantity': float(aantal), 'unitPrice': round(float(product.get('price') if prijs is None else prijs), 2), 'unitCost': round(float(product.get('cost') or 0), 2),
            'datePurchased': datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z'), 'isBillableToCompany': True,
            'chargeType': _pl_waarde(at, 'TicketCharges', 'chargeType', r'operat|bill|customer|klant'),
            'costType': _pl_waarde(at, 'TicketCharges', 'costType', r'bill|customer|operat|klant')}
    body = {k: v for k, v in body.items() if v is not None}
    r = _charge_post(at, ticket_id, body)
    fout = ''
    if voorraad:   # geleverd uit de voorraad: in Autotask afboeken met het ticket als reden
        try:
            INV.afboeken(at, int(product['id']), int(round(aantal)), f'Geleverd op ticket {ticket_id}')
        except ApiFout as e:
            fout = f'Op het ticket gezet, maar niet afgeboekt in de Autotask-voorraad: {str(e)[:160]}'
            log.info('Afboeken na levering op ticket %s: %s', ticket_id, e)
    _CACHE.pop(('charges', int(ticket_id)), None)
    return {'id': (r or {}).get('itemId'), 'amount': round(float(aantal) * body['unitPrice'], 2), 'stockError': fout}


def ticket_kosten(at, ticket_id: int, naam: str, aantal: float, prijs: float, kostprijs: float) -> dict:
    """Losse kosten op het ticket zonder product (bijv. een kabel die een medewerker zelf kocht): TicketCharge op de Material Cost Code,
    factureerbaar aan de klant. Niets van de voorraad (v2.85, declaraties)."""
    code = _materiaalcode(at)
    body = {'ticketID': int(ticket_id), 'name': str(naam or 'Kosten').strip()[:100], 'unitQuantity': float(aantal), 'unitPrice': round(float(prijs), 2),
            'unitCost': round(float(kostprijs), 2), 'datePurchased': datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z'),
            'isBillableToCompany': True, 'billingCodeID': code,
            'chargeType': _pl_waarde(at, 'TicketCharges', 'chargeType', r'operat|bill|customer|klant'),
            'costType': _pl_waarde(at, 'TicketCharges', 'costType', r'bill|customer|operat|klant')}
    body = {k: v for k, v in body.items() if v is not None}
    r = _charge_post(at, ticket_id, body)
    _CACHE.pop(('charges', int(ticket_id)), None)
    return {'id': (r or {}).get('itemId'), 'amount': round(float(aantal) * body['unitPrice'], 2)}


def _charge_post(at, ticket_id, body: dict):
    """TicketCharge aanmaken (child-URL, terugval TicketCharges). Vraagt Autotask om een billing code, dan opnieuw met de
    Material Cost Code."""
    def post(bd):
        try:
            return at.req('POST', f'Tickets/{int(ticket_id)}/Charges', bd)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            return at.req('POST', 'TicketCharges', bd)
    from .h_onkosten import controleer
    body = controleer(at, 'TicketCharges', body)   # vooraf: bestaande velden, verplichte velden, actieve keuzes (anders niets aangemaakt)
    if not body.get('productID') and not body.get('billingCodeID'):   # Autotask: een charge heeft een product of een Material Cost Code
        code = _materiaalcode(at)
        if code is None:
            raise ApiFout('Autotask heeft geen Material Cost Code (nodig voor kosten zonder product). Maak er een aan in Autotask (Admin > Billing Codes).')
        body['billingCodeID'] = code
    try:
        return post(body)
    except ApiFout as e:
        code = _materiaalcode(at) if 'billingcode' in str(e).lower() and not body.get('billingCodeID') else None
        if code is None:
            raise
        log.info('TicketCharge vroeg om een billing code (%s); opnieuw met de Material Cost Code', str(e)[:150])
        return post({**body, 'billingCodeID': code})


def toewijzen(at, ticket_id, product: dict, contact_id, aantal: int = 1, company=None) -> int:
    """Product aan een gebruiker (contactpersoon) van het bedrijf toewijzen: per stuk een Configuration Item in Autotask
    (companyID, productID, contactID, installDate, actief). Zo is te zien welke medewerker van de klant welk apparaat heeft."""
    if not contact_id:
        return 0
    if company is None and ticket_id:
        company = (at.req('GET', f'Tickets/{int(ticket_id)}').get('item') or {}).get('companyID')
    if company is None:
        return 0
    n = 0
    for _ in range(max(1, min(int(aantal or 1), 25))):
        body = {'companyID': int(company), 'productID': int(product['id']), 'contactID': int(contact_id), 'isActive': True,
                'installDate': datetime.now(timezone.utc).strftime('%Y-%m-%dT00:00:00Z'),
                'referenceTitle': f"{product.get('brand') or ''} {product.get('name') or ''}".strip()[:200] or None}
        try:
            at.req('POST', 'ConfigurationItems', {k: v for k, v in body.items() if v is not None})
            n += 1
        except ApiFout as e:
            log.info('Configuration Item aanmaken: %s', e)
            raise ApiFout(f'Toewijzen aan de gebruiker is niet gelukt (Configuration Item): {str(e)[:160]}') from None
    return n


def _contactnaam(at, cid) -> str:
    try:
        x = at.req('GET', f'Contacts/{int(cid)}').get('item') or {}
        return f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip()
    except ApiFout:
        return ''


def _ticket_info(at, tid: int) -> dict:
    t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    naam = ''
    if t.get('companyID') is not None:
        naam = (at.req('GET', f"Companies/{t['companyID']}").get('item') or {}).get('companyName') or ''
    return {'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': naam, 'contractID': t.get('contractID')}


@api('vr.ticket')
def vr_ticket(c: Ctx, b: dict) -> dict:
    """Producten (kosten) die al op het ticket staan, plus de voorraadlijst om te kiezen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid = int(b['ticketId'])
    hersteld, fout = [], ''
    try:
        hersteld = herstel_ticket(at, tid)
    except Exception as e:  # noqa: BLE001 - herstel mag het venster nooit blokkeren
        log.info('Voorraad: automatisch herstel ticket %s mislukt: %s', tid, e)
    try:
        ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': tid}],
                      ['id', 'name', 'productID', 'unitQuantity', 'unitPrice', 'unitCost', 'datePurchased', 'isBillableToCompany', 'isBilled'], 200)
    except ApiFout as e:   # zeggen: een leeg lijstje lijkt op 'er staat nog niets op', en dan komt het product er dubbel op
        log.info('TicketCharges ophalen: %s', e)
        ch, fout = [], f'De producten op dit ticket konden niet worden gelezen: {str(e)[:200]} Voeg nu niets toe; probeer het zo opnieuw.'
    st = _stand()
    if getattr(st, 'fout', ''):
        fout = ' '.join(x for x in (fout, f'De bestellijst is niet gelezen (gedeelde opslag): {st.fout[:200]}') if x)
    klaar = _gefactureerd()[0]
    try:
        voorraad = INV.stand(at)
    except ApiFout:
        voorraad = {}
    open_ = [_vorm_order(o) for o in st['orders'] if str(o.get('ticketId')) == str(tid) and o.get('status') in LOPEND]
    alle_p = {p['id']: p for p in producten(at)}

    def verouderd(x) -> dict | None:   # naam of prijs wijkt af van het product in de voorraad (bijv. product achteraf gecorrigeerd)
        p = alle_p.get(x.get('productID'))
        if not p or x.get('isBilled') or f"p{x['id']}" in klaar:
            return None
        if str(x.get('name') or '') != _charge_naam(p) or round(float(x.get('unitPrice') or 0), 2) != round(float(p.get('price') or 0), 2):
            return {'name': _charge_naam(p), 'price': round(float(p.get('price') or 0), 2)}
        return None
    return {'charges': [{'id': x['id'], 'name': x.get('name') or '', 'qty': float(x.get('unitQuantity') or 0), 'price': float(x.get('unitPrice') or 0),
                         'amount': round(float(x.get('unitQuantity') or 0) * float(x.get('unitPrice') or 0), 2), 'date': str(x.get('datePurchased') or '')[:10],
                         'billable': x.get('isBillableToCompany') is not False, 'billed': bool(x.get('isBilled')) or f"p{x['id']}" in klaar, 'productId': x.get('productID'),
                         'current': verouderd(x)} for x in ch],
            'products': [{**p, 'stock': voorraad.get(str(p['id']), 0)} for p in producten(at) if p['id'] not in st['hidden']], 'orders': open_,
            # v2.126: lopende bestellingen die (nog) niet bij dit ticket horen, om alsnog te koppelen
            'linkable': [_vorm_order(o) for o in st['orders'] if o.get('status') in ('open', 'besteld') and str(o.get('ticketId')) != str(tid)],
            'repaired': hersteld, 'error': fout,
            'companyId': _bedrijf_van(at, tid) if b.get('companyId') in (None, '') else b['companyId']}


def _bedrijf_van(at, tid: int):
    try:
        return (at.req('GET', f'Tickets/{int(tid)}').get('item') or {}).get('companyID')
    except ApiFout:
        return None


@api('vr.ticket.product')
def vr_ticket_product(c: Ctx, b: dict) -> dict:
    """{ticketId, productId, qty, price?}: product van de voorraad op het ticket."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    p = next((x for x in producten(at) if x['id'] == int(b['productId'])), None)
    if not p:
        raise ApiFout('Product niet gevonden (ververs de lijst).')
    aantal = max(1, int(b.get('qty') or 1))
    op = INV.stand(at, True).get(str(p['id']), 0)
    if op < aantal and not b.get('force'):
        raise ApiFout(f"Er {'is' if op == 1 else 'zijn'} er nog {op} op voorraad. Zet de rest op de bestellijst, of voeg het toch toe als het er wel is.")
    r = ticket_product(at, int(b['ticketId']), p, aantal, float(b['price']) if b.get('price') not in (None, '') else None)
    if b.get('price') not in (None, '') and round(float(b['price']), 2) != round(float(p.get('price') or 0), 2) and r.get('id'):
        try:
            with _lock:   # bewust andere prijs voor deze klant: het automatisch herstel laat die staan
                st = _stand(True)
                st['customPrice'][str(r['id'])] = round(float(b['price']), 2)
                _bewaar(st)
        except ApiFout as e:   # het product staat al op het ticket: geen fout op het geheel, anders komt het er dubbel op
            r['priceError'] = f'De afwijkende prijs is niet vastgelegd en kan vanzelf teruggaan naar de voorraadprijs: {str(e)[:160]}'
            c.L(f"Let op: {r['priceError']}")
    wie = ''
    if b.get('contactId'):
        try:
            toewijzen(at, int(b['ticketId']), p, int(b['contactId']), aantal)
            wie = _contactnaam(at, b['contactId'])
        except ApiFout as e:
            r['assignError'] = str(e)
    c.L(f"{aantal}x {p['brand']} {p['name']} op ticket {b.get('ticketNumber') or b['ticketId']} gezet (€ {r['amount']:.2f})" + (f", toegewezen aan {wie}" if wie else '') + '.')
    return {**r, 'assigned': wie}


@api('vr.ticket.product.weg')
def vr_ticket_product_weg(c: Ctx, b: dict) -> dict:
    """Product weer van het ticket (alleen als het nog niet gefactureerd is) en terug op voorraad."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid, cid = int(b['ticketId']), int(b['id'])
    ch = _regel_van_ticket(at, tid, cid, ['productID', 'unitQuantity', 'isBilled'])
    if ch.get('isBilled'):
        raise ApiFout('Dit product is al gefactureerd en kan niet meer van het ticket.')
    _eis_niet_in_exact(f'p{cid}', 'van het ticket')
    try:
        at.req('DELETE', f'Tickets/{tid}/Charges/{cid}')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('DELETE', f'TicketCharges/{cid}')
    pid = ch.get('productID')
    van_bestelling, fout = bool(pid) and uit_bestelling(cid, pid, 'ticketId', tid), ''
    if pid and not van_bestelling:
        try:
            INV.bijboeken(at, int(pid), int(round(float(ch.get('unitQuantity') or 0))), reden=f'Terug van ticket {tid}')
        except ApiFout as e:   # de regel is al van het ticket: niet het geheel laten mislukken
            fout = f'Van het ticket gehaald, maar niet teruggeboekt in de Autotask-voorraad: {str(e)[:160]}'
    los_van_regel(cid, tid)
    _charges_weg(tid)
    c.L(fout or ('Product van het ticket gehaald' + (' (komt van een bestelling die nog loopt: voorraad ongewijzigd).' if van_bestelling else ' en terug op voorraad.')))
    return {'stock': not van_bestelling and not fout, 'stockError': fout}


def _regel_van_ticket(at, tid: int, cid: int, velden: list) -> dict:
    """De ticketregel zelf, alleen als hij echt op dit ticket staat (een verkeerd nummer mag nooit een regel van een ander ticket raken)."""
    ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'id', 'value': int(cid)}], ['id', 'ticketID', *velden], 1)
    if not ch or str(ch[0].get('ticketID')) != str(tid):
        raise ApiFout('Niet gevonden op het ticket.')
    return ch[0]


def uit_bestelling(cid: int, pid, veld: str, doel) -> bool:
    """Hoort deze regel bij een bestelling die nog loopt? Dan is er niets van de voorraad afgegaan en hoeft er niets terug. Is bekend welke regel
    bij welke bestelling hoort (chargeId), dan telt alleen dat."""
    eigen = [o for o in _stand()['orders'] if str(o.get(veld)) == str(doel) and str(o.get('productId')) == str(pid)]
    vast = [o for o in eigen if str(o.get('chargeId') or '') == str(cid)]
    if vast:
        return any(o.get('status') in LOPEND for o in vast)
    return any(o.get('status') in LOPEND and not o.get('chargeId') for o in eigen)


def los_van_regel(cid: int, ticket_id=None, project_id=None) -> None:
    """Een product is van het ticket of project gehaald: hoorde het bij een binnengekomen bestelling, dan ligt het weer op voorraad en hoeft
    het niet meer naar de klant. Lukt het bijwerken van de bestellijst niet, dan blijft alleen de stand van de bestelling oud."""
    hoort = lambda o: str(o.get('chargeId') or '') == str(cid) and (  # noqa: E731
        str(o.get('ticketId') or '') == str(ticket_id) if ticket_id else str(o.get('projectId') or '') == str(project_id))
    try:
        if not any(hoort(o) for o in _stand()['orders']):
            return
        with _lock:
            st = _stand(True)
            for o in st['orders']:
                if hoort(o):
                    o['chargeId'] = None
                    if o.get('status') == 'binnen':
                        o.update(charged=False, deliver=False, deliveredAt=None, deliveredBy=None)
                        hist(o, 'notitie', f"van het {'ticket' if ticket_id else 'project'} gehaald, ligt weer op voorraad", _wie()['name'])
            _bewaar(st)
    except ApiFout as e:
        log.info('Bestelling bij weggehaalde regel %s niet bijgewerkt: %s', cid, e)


@api('vr.ticket.product.bijwerken')
def vr_ticket_product_bijwerken(c: Ctx, b: dict) -> dict:
    """{ticketId, id}: naam en prijs van een ticketregel gelijk maken aan het product in de voorraad (niet als het gefactureerd is)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid, cid = int(b['ticketId']), int(b['id'])
    ch = _regel_van_ticket(at, tid, cid, ['productID', 'isBilled', 'name'])
    if not ch.get('productID'):
        raise ApiFout('Deze regel is geen product uit de voorraad.')
    if ch.get('isBilled'):
        raise ApiFout('Deze regel is al gefactureerd en kan niet meer gewijzigd worden.')
    _eis_niet_in_exact(f'p{cid}', 'gewijzigd worden')
    p = next((x for x in producten(at, True) if x['id'] == int(ch['productID'])), None)
    if not p:
        raise ApiFout('Het product staat niet (meer) in de voorraad.')
    _charge_patch(at, tid, {'id': cid, 'name': _charge_naam(p), 'unitPrice': round(float(p.get('price') or 0), 2), 'unitCost': round(float(p.get('cost') or 0), 2)})
    _charges_weg(tid)
    c.L(f"Ticketregel bijgewerkt: {ch.get('name') or ''} -> {_charge_naam(p)} (€ {float(p.get('price') or 0):.2f}).")
    return {}


# ---------------------------------------------------------------- bestellijst
@api('vr.bestellen')
def vr_bestellen(c: Ctx, b: dict) -> dict:
    """Iedereen: iets op de bestellijst zetten (niet op voorraad of bestaat nog niet), optioneel voor een ticket."""
    from . import h_autotask as A
    _zet_auth(c)
    naam = str(b.get('name') or '').strip()
    if not naam and not b.get('productId'):
        raise ApiFout('Vul in wat er besteld moet worden.')
    p = None
    if b.get('productId'):
        p = next((x for x in producten(A._at()) if x['id'] == int(b['productId'])), None)
    t = None
    if b.get('ticketId'):
        try:
            t = _ticket_info(A._at(), int(b['ticketId']))
        except ApiFout:
            t = {'id': int(b['ticketId']), 'number': str(b.get('ticketNumber') or ''), 'title': '', 'company': str(b.get('company') or '')}
    pr = None
    if b.get('projectId') and not t:   # v2.116.20: voor een project of projecttaak (bijv. een oplevering)
        from .h_bestelproces import project_info
        try:
            pr = project_info(A._at(), int(b['projectId']), b.get('taskId'))
        except ApiFout:
            pr = {'id': int(b['projectId']), 'name': str(b.get('projectName') or ''), 'taskId': int(b['taskId']) if b.get('taskId') else None,
                  'taskTitle': str(b.get('taskTitle') or ''), 'company': str(b.get('company') or ''), 'companyId': None}
    o = {'id': uuid.uuid4().hex[:10], 'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie()['name'],
         'brand': (p or {}).get('brand') or str(b.get('brand') or '').strip()[:100], 'name': (p or {}).get('name') or naam[:200],
         'qty': max(1, int(b.get('qty') or 1)), 'note': str(b.get('note') or '').strip()[:500], 'productId': (p or {}).get('id'),
         'ticketId': (t or {}).get('id'), 'ticketNumber': (t or {}).get('number'), 'ticketTitle': (t or {}).get('title'),
         'company': (t or {}).get('company') or str(b.get('company') or '')[:100], 'status': 'open', 'charged': bool(b.get('charged')),
         'contactId': int(b['contactId']) if b.get('contactId') else None, 'deliver': True}
    if o['charged'] and b.get('chargeId'):   # het product staat al op het ticket (vaste prijs): deze regel wacht in Facturatie op de levering
        o['chargeId'] = int(b['chargeId'])
    from .h_bestelproces import verantwoordelijke
    o.update({k: v for k, v in {'wanted': _dag(b.get('wanted')), **verantwoordelijke(b)}.items() if v})
    if b.get('approval') and b.get('status') != 'besteld':   # klant moet nog akkoord geven: pas daarna bestellen (vr.akkoord)
        o['approval'] = 'wacht'
    if t and b.get('wait') is False:
        o['noWait'] = True
    if pr:
        o.update(projectId=pr['id'], projectName=pr['name'], taskId=pr.get('taskId'), taskTitle=pr.get('taskTitle'), company=pr.get('company') or o['company'],
                 companyId=pr.get('companyId'), source='project')
    elif t:
        o['source'] = 'ticket'
    elif b.get('quoteNumber'):
        o.update(quoteNumber=str(b['quoteNumber'])[:40], opportunityId=int(b['opportunityId']) if b.get('opportunityId') else None, source='offerte')
    al = b.get('status') == 'besteld'   # al besteld (bijv. vanuit het vaste prijs-ticket): meteen onderweg, geen bestelaanvraag aan sales
    if al:
        o.update(status='besteld', orderedAt=o['at'], orderedBy=o['by'], supplier=str(b.get('supplier') or '')[:100] or None)
    hist(o, 'besteld' if al else 'aangevraagd', ('al besteld' + (f" bij {o['supplier']}" if o.get('supplier') else '')) if al else
         (f"voor ticket {o['ticketNumber']}" if o.get('ticketNumber') else f"voor project {o['projectName']}" if o.get('projectName') else ''), o['by'])
    with _lock:
        st = _stand(True)
        st['orders'].append(o)
        _bewaar(st)
    wat = f"{o['qty']}x {(o['brand'] + ' ' + o['name']).strip()}" + (f" (ticket {o['ticketNumber']})" if o['ticketNumber'] else '')
    c.L(f"Al besteld, onderweg: {wat}." if al else f"Op de bestellijst: {wat}.")
    if al:
        return {'order': _vorm_order(o), 'mail': None, 'waitError': ''}
    if o.get('approval') == 'wacht':   # sales krijgt de mail zodra de klant akkoord is
        c.L('Wacht op akkoord van de klant; daarna kan het besteld worden.')
        return {'order': _vorm_order(o), 'mail': None, 'waitError': '', 'waitsForApproval': True}
    # v2.121.5: de ticketstatus volgt de bestelling vanzelf (h_wachten.bijwerken): te bestellen = wachten op collega (sales),
    # besteld = wachten op leverancier, binnen = weer In Progress. Vinkje uit = deze bestelling verandert de status niet.
    return {'order': _vorm_order(o), 'mail': _bestelmail(c, o), 'waitError': ''}


@api('vr.bestelmail')
def vr_bestelmail(c: Ctx, b: dict) -> dict:
    """De melding van een bestelling (opnieuw) mailen, bijv. nadat het adres of het recht is ingesteld."""
    _zet_auth(c)
    o = next((x for x in _stand()['orders'] if x['id'] == b.get('id')), None)
    if not o:
        raise ApiFout('Deze bestelling staat niet meer op de lijst.')
    fout = _bestelmail(c, o)
    if fout:
        raise ApiFout(fout)
    c.L('Bestelmelding verstuurd.')
    return {}


def _bestelmail(c: Ctx, o: dict) -> str:
    """Melding aan sales per e-mail. Geeft '' als hij verstuurd is, anders waarom niet (de bestelling staat dan wel op de lijst)."""
    from . import h_mail as M
    naar = M.instellingen().get('bestelTo')
    van = M.afzender(c.staat)
    if not naar:
        log.info('Bestelmail niet verstuurd: geen adres ingesteld')
        return 'Er is geen e-mail verstuurd: er is nog geen adres ingesteld (Beheer > Instellingen > E-mail > Bestelmeldingen naar).'
    wat = (str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()
    link = ''
    if o.get('ticketId'):
        try:
            from . import h_autotask as A
            from .h_servicedesk import _link
            link = _link(A._at(), o['ticketId'])
        except Exception:  # noqa: BLE001
            link = ''
    inhoud = M.opmaak('Aanvraag voor een bestelling', f"{o.get('by') or 'Een collega'} vraagt om het volgende te bestellen.",
                      [('Wat', wat), ('Aantal', str(o.get('qty') or 1)), ('Voor ticket', o.get('ticketNumber') or ''), ('Klant', o.get('company') or ''),
                       ('Gewenst door de klant op', _dag_nl(o.get('wanted'))), ('Verantwoordelijk', o.get('responsible') or ''),
                       ('Aangevraagd', str(o.get('at') or '').replace('T', ' ')), ('Product bekend', 'ja' if o.get('productId') else 'nee, nieuw product')],
                      o.get('note') or '', ('Ticket openen in Autotask', link) if link else None,
                      'Zet de bestelling in Justdata beheer > Voorraad op Besteld; wie hem ontvangt, meldt hem daar als binnen.')

    try:
        M.verstuur(van, [naar], f"Bestelaanvraag: {o.get('qty') or 1}x {wat}" + (f" ({o['ticketNumber']})" if o.get('ticketNumber') else ''), inhoud)
        return ''
    except Exception as e:  # noqa: BLE001 - de bestelling zelf is al opgeslagen
        log.info('Bestelmail niet verstuurd: %s', e)
        return f'Er is geen e-mail verstuurd: {str(e)[:200]}'


@api('vr.leveranciers')
def vr_leveranciers(c: Ctx, b: dict) -> dict:
    """Leveranciers in Autotask (bedrijven van het soort Vendor), voor de inkooporder."""
    from . import h_autotask as A
    _zet_auth(c)
    return {'suppliers': INV.leveranciers(A._at(), bool(b.get('fresh')))}


@api('vr.besteld')
def vr_besteld(c: Ctx, b: dict) -> dict:
    """Sales: bestellingen op 'besteld' zetten. {ids, supplierId | newSupplier {name, phone}, costs {orderId: inkoop},
    newProducts {orderId: {brand, name, model, sku, cost, price}}}: één inkooporder in Autotask bij die leverancier met een regel per
    product naar de voorraadlocatie (nieuwe producten worden eerst aangemaakt). expected = verwachte leverdatum (optioneel). Wacht een
    bestelling nog op akkoord van de klant, dan wordt er niets besteld. Lukt de inkooporder niet, dan toch 'besteld' met
    de reden erbij (binnenmelden boekt dan gewoon bij). undo: terug naar te bestellen (de inkooporder blijft in Autotask)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    ids = set(b.get('ids') or [])
    wie = _wie()['name']
    if b.get('undo'):
        with _lock:
            st = _stand(True)
            n = 0
            for o in st['orders']:
                if o['id'] in ids and o.get('status') == 'besteld':
                    o.update(status='open', orderedAt=None, orderedBy=None)
                    hist(o, 'terug', 'terug naar te bestellen', wie)
                    n += 1
            _bewaar(st)
        c.L(f"{n} bestelling(en) terug naar te bestellen (een inkooporder in Autotask blijft staan: annuleer die daar zo nodig).")
        return {'count': n}
    at = A._at()
    wacht = [f"{o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}" for o in _stand(True)['orders']
             if o['id'] in ids and o.get('status') == 'open' and o.get('approval') == 'wacht']
    if wacht:   # vóór er een leverancier, product of inkooporder in Autotask komt
        raise ApiFout(f"Wacht nog op akkoord van de klant: {', '.join(wacht)}. Meld eerst 'Klant is akkoord' bij de bestelling.")
    lev = None
    if b.get('newSupplier'):
        lev = INV.leverancier_nieuw(at, b['newSupplier'].get('name'), b['newSupplier'].get('phone'), A.ik_namens(at))
        c.L(f"Leverancier {lev['name']} aangemaakt in Autotask.")
    elif b.get('supplierId'):
        lev = next((x for x in INV.leveranciers(at) if x['id'] == int(b['supplierId'])), None) or {'id': int(b['supplierId']), 'name': str(b.get('supplier') or '')}
    kosten = {k: v for k, v in (b.get('costs') or {}).items() if v not in (None, '')}
    nieuw = b.get('newProducts') or {}
    st0 = _stand(True)
    kies = [o for o in st0['orders'] if o['id'] in ids and o.get('status') == 'open']
    prods = {p['id']: p for p in producten(at)}
    pid_van, prod_fout = {}, {}
    for o in kies:   # nieuwe producten eerst in Autotask (nodig voor de inkooporder)
        pid = o.get('productId')
        if not pid and nieuw.get(o['id']):
            x = {**{'brand': o.get('brand'), 'name': o.get('name')}, **nieuw[o['id']]}
            try:
                pid = nieuw_product(at, x)
                c.L(f"Nieuw product aangemaakt: {(str(x.get('brand') or '') + ' ' + str(x.get('name') or '')).strip()}.")
            except ApiFout as e:   # één product dat niet lukt houdt de rest van de bestelling niet tegen
                prod_fout[o['id']] = f'product niet aangemaakt in Autotask: {str(e)[:150]}'
                c.L(f"Let op: {(str(x.get('brand') or '') + ' ' + str(x.get('name') or '')).strip()}: {prod_fout[o['id']]}.")
        pid_van[o['id']] = int(pid) if pid else None
    if any(v and v not in prods for v in pid_van.values()):
        prods = {p['id']: p for p in producten(at, True)}
    po, po_fout = None, ''
    regels = [{'productId': pid_van[o['id']], 'qty': int(o.get('qty') or 1),
               'cost': float(kosten.get(o['id'], (prods.get(pid_van[o['id']]) or {}).get('cost') or 0)), 'ticketId': o.get('ticketId'),
               'memo': ' '.join(x for x in [f"Aangevraagd door {o.get('by')}" if o.get('by') else '', f"ticket {o['ticketNumber']}" if o.get('ticketNumber') else '', o.get('note') or ''] if x)}
              for o in kies if pid_van.get(o['id'])]
    regel_van = [o['id'] for o in kies if pid_van.get(o['id'])]   # zelfde volgorde als regels: elke bestelling haar eigen inkoopregel
    if lev and regels:
        try:
            po = INV.inkooporder(at, lev['id'], regels, A.ik_namens(at), f'Besteld via Justdata beheer door {wie}')
        except ApiFout as e:
            po_fout = str(e)[:200]
            log.info('Inkooporder aanmaken: %s', e)
    elif regels and not lev:
        po_fout = 'geen leverancier gekozen'
    zonder = [o for o in kies if not pid_van.get(o['id'])]
    with _lock:
        st = _stand(True)
        n = 0
        for o in st['orders']:
            if o['id'] in ids and o.get('status') == 'open':
                pid = pid_van.get(o['id'])
                o.update(status='besteld', orderedAt=datetime.now().isoformat(timespec='minutes'), orderedBy=wie,
                         supplier=(lev or {}).get('name') or str(b.get('supplier') or '')[:100] or o.get('supplier'), supplierId=(lev or {}).get('id'),
                         productId=pid or o.get('productId'), cost=float(kosten[o['id']]) if o['id'] in kosten else o.get('cost'))
                if _dag(b.get('expected')):
                    o.update(expected=_dag(b['expected']), expectedHand=True)
                if not o.get('cost') and pid and (prods.get(pid) or {}).get('cost'):   # de prijs die op de inkooporder staat: om later mee te vergelijken
                    o['cost'] = float(prods[pid]['cost'])
                item = _po_item(po, regel_van, o['id'], pid) if po and pid else 0
                if item:
                    o.update(poId=po['id'], poNumber=po['number'], poItemId=item, poError=None)
                else:
                    o['poError'] = prod_fout.get(o['id']) or po_fout or ('nieuw product zonder gegevens: geen inkoopregel' if not pid else 'geen inkoopregel')
                hist(o, 'besteld', ' '.join(x for x in [f"bij {o['supplier']}" if o.get('supplier') else '', f"inkooporder {o['poNumber']}" if o.get('poNumber') else ''] if x), wie)
                n += 1
        _bewaar(st)
    c.L(f"{n} bestelling(en) op besteld gezet" + (f", inkooporder {po['number']} in Autotask bij {lev['name']}" if po else '') + '.')
    return {'count': n, 'po': po, 'poError': po_fout, 'withoutProduct': len(zonder)}


def _po_item(po: dict, volgorde: list, oid: str, pid) -> int:
    """Inkoopregel van DEZE bestelling: per positie (twee bestellingen met hetzelfde product = twee regels), anders op product."""
    lijst = po.get('lijst') or []
    if oid in volgorde and volgorde.index(oid) < len(lijst) and lijst[volgorde.index(oid)]:
        return int(lijst[volgorde.index(oid)])
    return int((po.get('items') or {}).get(pid) or 0)


@api('vr.binnen.alles')
def vr_binnen_alles(c: Ctx, b: dict) -> dict:
    """Een hele levering (pakbon/verzendmail met meerdere producten) in één keer binnen melden: {items: [{id, qty}], resume}.
    Per bestelling hetzelfde als vr.binnen (voorraad, inkooporder ontvangen, op ticket/project). Bestellingen zonder product
    moeten eerst los (product en prijzen kiezen); een fout bij één houdt de rest niet tegen."""
    items = [x for x in b.get('items') or [] if isinstance(x, dict) and x.get('id')]
    if not items:
        raise ApiFout('Kies wat er binnen is.')
    st = {o['id']: o for o in _stand(True)['orders']}
    ok, fouten = [], []
    for x in items:
        o = st.get(str(x['id']))
        naam_ = f"{(o or {}).get('qty') or ''}x {(str((o or {}).get('brand') or '') + ' ' + str((o or {}).get('name') or '')).strip()}"
        if not o or o.get('status') not in LOPEND:
            fouten.append(f"{naam_}: staat niet (meer) open")
            continue
        if not o.get('productId'):
            fouten.append(f"{naam_}: nieuw product, meld deze los binnen (product en prijzen kiezen)")
            continue
        try:
            r = vr_binnen(c, {'id': o['id'], 'qty': int(x.get('qty') or o.get('qty') or 1), 'resume': bool(b.get('resume'))})
            ok.append({'id': o['id'], **r})
        except ApiFout as e:
            fouten.append(f"{naam_}: {str(e)[:150]}")
    c.L(f"Levering binnen gemeld: {len(ok)} van {len(items)} bestelling(en)" + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten}


_BEZIG: set = set()   # bestellingen die deze app nu binnen meldt of op een ticket zet: nooit twee keer tegelijk


@contextmanager
def _een_tegelijk(oid: str):
    with _lock:
        if oid in _BEZIG:
            raise ApiFout('Deze bestelling wordt al verwerkt. Wacht even en vernieuw de lijst.')
        _BEZIG.add(oid)
    try:
        yield
    finally:
        with _lock:
            _BEZIG.discard(oid)


def _regel_onthouden(oid: str, cid) -> str:
    """Het product staat op het ticket of project: dat bij de bestelling vastleggen. Lukt dat niet, dan de melding (nooit 'niet op het ticket
    gezet', want dan zet iemand het er nog een keer op)."""
    try:
        with _lock:
            st = _stand(True)
            for x in st['orders']:
                if x['id'] == oid:
                    x.update(charged=True, chargeId=cid)   # chargeId: welke regel Facturatie laat wachten tot het geleverd is
                    x.pop('chargeError', None)
            _bewaar(st)
        return ''
    except ApiFout as e:
        log.info('Bestelling %s: regel %s niet vastgelegd: %s', oid, cid, e)
        return f'het product staat erop, maar dat is niet bij de bestelling vastgelegd ({str(e)[:160]}). Zet het er niet nog eens op'


@api('vr.binnen')
def vr_binnen(c: Ctx, b: dict) -> dict:
    with _een_tegelijk(str(b.get('id') or '')):
        return _binnen(c, b)


def _binnen(c: Ctx, b: dict) -> dict:
    """Iedereen: bestelling is binnen. Bestaat het product nog niet, dan wordt het aangemaakt (prijzen invullen).
    Op voorraad; was het besteld voor een ticket, dan direct op dat ticket (en weer van de voorraad).
    Meer binnen dan besteld wordt nooit vanzelf verwerkt: kies met extra='voorraad' (het meerdere op voorraad) of 'klant' (alles op het ticket
    of project); het komt als afwijking bij de bestelling. delivered = meteen ook geleverd aan de klant."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    st0 = _stand(True)
    o = next((x for x in st0['orders'] if x['id'] == b.get('id')), None)
    if not o or o.get('status') not in LOPEND:
        raise ApiFout('Deze bestelling staat niet (meer) open.')
    if o.get('status') == 'open' and o.get('approval') == 'wacht':
        raise ApiFout("De klant moet nog akkoord geven. Meld eerst 'Klant is akkoord' bij de bestelling.")
    from .h_bestelproces import euro, meld_afwijkingen, nieuwe_afwijking, prijs_wijkt
    aantal = max(1, int(b.get('qty') or o.get('qty') or 1))
    gevraagd = int(o.get('qty') or 0)
    meer = aantal - gevraagd if 0 < gevraagd < aantal and not b.get('fromStock') else 0
    naar_klant = bool(o.get('ticketId') or o.get('projectId'))
    if meer:
        if b.get('extra') not in ('voorraad', 'klant'):
            raise ApiFout(f'Er zijn er {aantal} gemeld, maar er zijn er {gevraagd} besteld. Tel het nog eens na. Klopt het, kies dan wat er met de '
                          f'{meer} extra moet gebeuren.')
        if b['extra'] == 'klant' and o.get('charged'):
            raise ApiFout(f'Het product staat al {gevraagd}x op het ticket of project. Zet de {meer} extra op voorraad en pas daarna zo nodig het aantal op het ticket aan.')
    op_voorraad = meer if b.get('extra') == 'voorraad' and naar_klant else 0   # dit deel gaat niet naar de klant
    ontvangen_n, aantal = aantal, aantal - op_voorraad
    pid = int(b['productId']) if b.get('productId') else o.get('productId')
    if not pid:
        pid = nieuw_product(at, {'brand': b.get('brand', o.get('brand')), 'name': b.get('name') or o.get('name'), 'model': b.get('model'), 'sku': b.get('sku'),
                                 'cost': b.get('cost') if b.get('cost') not in (None, '') else o.get('cost'), 'price': b.get('price')})
        with _lock:   # direct vastleggen: mislukt hierna iets, dan maakt een nieuwe poging geen tweede product aan
            st = _stand(True)
            for x in st['orders']:
                if x['id'] == o['id']:
                    x['productId'] = int(pid)
            _bewaar(st)
    p = next((x for x in producten(at, True) if x['id'] == int(pid)), None) or {'id': int(pid), 'brand': o.get('brand'), 'name': o.get('name'),
                                                                                 'cost': float(b.get('cost') or 0), 'price': float(b.get('price') or 0)}
    al_op_ticket = bool(o.get('charged'))   # product stond al op het ticket (vaste prijs-ticket): niet nog eens op het ticket
    kost = float(b['cost']) if b.get('cost') not in (None, '') else o.get('cost')
    # ontvangen in Autotask: op de inkooporder (Autotask boekt zelf bij), anders gewoon bijboeken op de voorraadlocatie
    ontv_fout = ''
    uit_voorraad = bool(b.get('fromStock'))
    nu = next((x for x in _stand(True)['orders'] if x['id'] == o['id']), None)   # een collega kan hem net binnen hebben gemeld: niet nog eens bijboeken
    if not nu or nu.get('status') not in LOPEND or int(nu.get('qty') or 0) != gevraagd:
        raise ApiFout('Deze bestelling is net door een collega gewijzigd of binnen gemeld. Vernieuw de lijst.')
    if uit_voorraad:
        # v2.123.8: lag al op voorraad (niets besteld): niet bijboeken; staat er in Autotask te weinig (voorraad nog niet ingevoerd),
        # dan alleen het tekort bijboeken, zodat de voorraad na levering op het ticket klopt en nooit negatief wordt
        try:
            heb = int(INV.stand(at, True).get(str(int(pid)), 0) or 0)
        except ApiFout:
            heb = 0
        tekort = max(0, aantal - heb)
        if tekort:
            INV.bijboeken(at, int(pid), tekort, kost, 'Lag al op voorraad (nog niet ingevoerd)')
            c.L(f"Voorraad aangevuld met {tekort} (lag er al, stond nog niet in de voorraad).")
    elif o.get('poItemId'):
        ontv_fout = INV.ontvangen(at, int(o['poItemId']), ontvangen_n - meer, int(pid), kost, f"Inkooporder {o.get('poNumber') or ''}".strip())
        if meer:   # op de inkooporder staan er minder: wat er extra is los bijboeken
            INV.bijboeken(at, int(pid), meer, kost, f"Meer geleverd dan besteld op inkooporder {o.get('poNumber') or ''}".strip())
    else:
        INV.bijboeken(at, int(pid), ontvangen_n, kost, 'Binnen (Justdata beheer)')
    if ontv_fout:
        c.L(f"Let op: {ontv_fout}.")
    if al_op_ticket and o.get('ticketId'):   # stond al op het ticket: meteen geleverd, dus weer afboeken
        try:
            INV.afboeken(at, int(pid), aantal, f"Geleverd op ticket {o.get('ticketNumber') or o['ticketId']}")
        except ApiFout as e:
            c.L(f"Let op: niet afgeboekt in Autotask ({e}).")
    rest_id, afwijkingen = None, []
    with _lock:
        st = _stand(True)
        for x in list(st['orders']):
            if x['id'] == o['id']:
                totaal = int(x.get('qty') or 0)
                if 0 < aantal < totaal:
                    # v2.116.19: deels binnen: de rest blijft als eigen regel op de bestellijst staan (ging eerst verloren)
                    rest = {k: v for k, v in x.items() if k not in ('delivery', 'codes', 'shipRef', 'stage', 'stageAt', 'receivedAt', 'receivedBy', 'deviations')}
                    rest.update(id=uuid.uuid4().hex[:10], qty=totaal - aantal, partOf=x.get('partOf') or x['id'], productId=int(pid),
                                note=f"Rest van een deellevering ({aantal} van {totaal} binnen)", partly=True)
                    hist(rest, 'deellevering', f"{aantal} van {totaal} binnen; deze {totaal - aantal} komen nog", _wie()['name'])
                    if x.get('stage') in ('bevestigd',):
                        rest['stage'], rest['stageAt'] = x['stage'], x.get('stageAt')
                    st['orders'].append(rest)
                    rest_id = rest['id']
                x.update(status='binnen', receivedAt=datetime.now().isoformat(timespec='minutes'), receivedBy=_wie()['name'], productId=int(pid), qty=aantal)
                hist(x, 'binnen', 'uit voorraad' if uit_voorraad else f"{aantal} stuks binnen", _wie()['name'])
                if uit_voorraad:
                    x['fromStock'] = True
                if naar_klant and (uit_voorraad or b.get('delivered')):   # van de plank naar de klant, of meteen afgeleverd
                    x.update(deliveredAt=x['receivedAt'], deliveredBy=x['receivedBy'])
                    hist(x, 'geleverd', 'uit de voorraad aan de klant' if uit_voorraad else 'direct bij de klant', x['receivedBy'])
                if meer:
                    afwijkingen.append(nieuwe_afwijking(x, 'aantal', f'{ontvangen_n} binnen, {gevraagd} besteld; '
                                                        + (f'{meer} extra op voorraad gezet' if op_voorraad or not naar_klant else 'alles voor de klant geboekt'), x['receivedBy']))
                if prijs_wijkt(b.get('cost'), x.get('cost')) and not uit_voorraad:
                    afwijkingen.append(nieuwe_afwijking(x, 'prijs', f"Inkoopprijs bij binnenkomst {euro(b['cost'])}, op de bestelling {euro(x['cost'])}", x['receivedBy']))
                wortel = x.get('partOf') or x['id']
                for y in st['orders']:   # wat uit dezelfde bestelling nog onderweg is: 'deels binnen'
                    if y is not x and y.get('status') == 'besteld' and (y.get('partOf') == wortel or y['id'] == wortel):
                        y['partly'] = True
        try:
            _bewaar(st)
        except ApiFout as e:
            raise ApiFout(f"De Autotask-voorraad is al bijgewerkt ({ontvangen_n}x), maar de bestelling kon niet op binnen worden gezet: {str(e)[:200]} "
                          'Controleer eerst het aantal op voorraad voordat je hem opnieuw binnen meldt.', e.status) from None
    meld_afwijkingen(o, afwijkingen)
    if rest_id:
        c.L(f"Deels binnen: {aantal} op voorraad, de rest blijft op de bestellijst staan.")
    op_ticket = None
    niet_op = ''   # audit C2: op voorraad gezet, maar niet op het ticket/project: zeggen en laten staan tot het lukt
    niet_vast = ''   # wel op het ticket/project, maar niet bij de bestelling vastgelegd
    if o.get('ticketId') and b.get('toTicket', True) and not al_op_ticket:
        try:
            op_ticket = ticket_product(at, int(o['ticketId']), p, aantal, o.get('price'))   # v2.118: offerteprijs (offerteaanvraag) gaat voor
            niet_vast = _regel_onthouden(o['id'], op_ticket.get('id'))
        except ApiFout as e:
            log.info('Binnengekomen product op ticket zetten: %s', e)
            c.L(f"Let op: op voorraad gezet, maar NIET op ticket {o.get('ticketNumber')} gezet ({e}).")
            niet_op = f"NIET op ticket {o.get('ticketNumber') or o['ticketId']} gezet ({str(e)[:200]})"
    op_project = None
    if o.get('projectId') and not o.get('ticketId') and b.get('toTicket', True) and not al_op_ticket:   # v2.116.20: bestelling voor een project(taak)
        from .h_bestelproces import project_product
        try:
            op_project = project_product(at, int(o['projectId']), p, aantal, o.get('price'), taak=o.get('taskTitle') or '')
            niet_vast = _regel_onthouden(o['id'], op_project.get('id'))
        except ApiFout as e:
            log.info('Binnengekomen product op project zetten: %s', e)
            c.L(f"Let op: op voorraad gezet, maar NIET op project {o.get('projectName') or o['projectId']} gezet ({e}).")
            niet_op = f"NIET op project {o.get('projectName') or o['projectId']} gezet ({str(e)[:200]})"
    if niet_op:   # bestelling houdt de fout vast: staat bij 'Jij bent aan zet' met 'Alsnog op ticket zetten' (vr.opticket)
        with _lock:
            st = _stand(True)
            for x in st['orders']:
                if x['id'] == o['id']:
                    x['chargeError'] = niet_op
            _bewaar(st)
    if niet_vast:
        c.L(f'Let op: {niet_vast}.')
    if not float(p.get('price') or 0) and not (o.get('price') and (op_ticket or op_project)):
        # v2.124.3: binnen gemeld zonder verkoopprijs (wie het binnen meldt weet die vaak niet): markeren voor sales/administratie.
        # Zodra de prijs is ingevuld (vr.prijs) krijgen de tickets waar het al zonder prijs op staat de prijs ook.
        prijs_open_markeren(int(pid), (str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip(), o.get('ticketId') if op_ticket else None)
        c.L('Prijs nog niet bekend: sales/administratie krijgt een melding om hem in te vullen.')
    if o.get('contactId') and o.get('ticketId') and (op_ticket or al_op_ticket):   # binnen = uitgeleverd: aan de gebruiker toewijzen
        try:
            toewijzen(at, int(o['ticketId']), p, int(o['contactId']), aantal)
            c.L(f"Toegewezen aan {_contactnaam(at, o['contactId'])} (Configuration Item).")
        except ApiFout as e:
            c.L(f"Let op: {e}")
    c.L(f"{'Uit voorraad' if uit_voorraad else 'Binnen'}: {aantal}x {(str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip()}" + (f", op ticket {o.get('ticketNumber')} gezet" if op_ticket else f", stond al op ticket {o.get('ticketNumber')}" if al_op_ticket else
                                                                           (f", op project {o.get('projectName') or o['projectId']} gezet" + (f" (taak {o['taskTitle']})" if o.get('taskTitle') else '')) if op_project else ', op voorraad') + '.')
    hervat = ''
    if o.get('ticketId') and b.get('resume'):   # ticket wachtte op dit product: weer oppakken
        from .h_wachten import hervat as _hervat, soort_van
        try:
            t = at.req('GET', f"Tickets/{int(o['ticketId'])}").get('item') or {}
            from .h_wachten import gewenst
            if soort_van(at, t.get('status')) and int(o['ticketId']) not in gewenst():   # loopt er nog iets anders, dan regelt h_wachten de status
                hervat = _hervat(at, int(o['ticketId']), f"Product binnen: {aantal}x {(str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip()}. Het ticket kan weer verder.",
                                 A.ik_namens(at), A._instellingen())
        except ApiFout as e:
            log.info('Ticket hervatten na binnenkomst: %s', e)
    if (o.get('ticketId') or o.get('projectId')) and not hervat and not uit_voorraad:   # v2.160: 'Binnen' als notitie (hervatten zet er zelf een)
        from .h_pakbon import notitie_binnen
        notitie_binnen(o, aantal, (str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip(), _wie()['name'],
                       'op het ticket gezet' if op_ticket else 'stond al op het ticket' if al_op_ticket else 'op het project gezet' if op_project else 'op voorraad')
    return {'productId': pid, 'ticket': bool(op_ticket) or al_op_ticket, 'project': bool(op_project), 'resumed': hervat, 'chargeError': niet_op, 'linkError': niet_vast,
            'deviations': [x['text'] for x in afwijkingen], 'extraStock': op_voorraad, 'delivered': naar_klant and bool(uit_voorraad or b.get('delivered'))}


def _staat_er_al(at, o: dict) -> int | None:
    """Staat dit product sinds het binnen melden al op het ticket of project (bijv. Autotask gaf geen antwoord maar maakte de regel wel aan, of een
    collega zette het er zelf op)? Dan die regel: nooit een tweede. Regels die al bij een andere bestelling horen tellen niet mee."""
    ent, veld, doel = ('TicketCharges', 'ticketID', 'ticketId') if o.get('ticketId') else ('ProjectCharges', 'projectID', 'projectId')
    ch = at.query(ent, [{'op': 'eq', 'field': veld, 'value': int(o[doel])}, {'op': 'eq', 'field': 'productID', 'value': int(o['productId'])}],
                  ['id', 'unitQuantity', 'datePurchased'], 100)
    bezet = {str(x.get('chargeId')) for x in _stand()['orders'] if x.get('chargeId') and x['id'] != o['id']
             and bool(x.get('ticketId')) == bool(o.get('ticketId'))}
    try:   # receivedAt is plaatselijke tijd op de minuut, Autotask geeft UTC
        vanaf = datetime.fromisoformat(str(o.get('receivedAt'))).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M')
    except (TypeError, ValueError):
        return None
    for x in ch:
        d = str(x.get('datePurchased') or '')
        na = d[:10] >= vanaf[:10] if d[10:19] in ('', 'T00:00:00') else d[:16] >= vanaf   # alleen een datum bewaard: dan op de dag
        if na and str(x['id']) not in bezet and int(round(float(x.get('unitQuantity') or 0))) == int(o.get('qty') or 1):
            return int(x['id'])
    return None


@api('vr.opticket')
def vr_opticket(c: Ctx, b: dict) -> dict:
    """audit C2: een binnengemelde bestelling die niet op het ticket of project kwam, alsnog daarop zetten (zelfde als bij binnen melden;
    de voorraad gaat er dan weer af). Iedereen die binnen mag melden."""
    with _een_tegelijk(str(b.get('id') or '')):
        return _opticket(c, b)


def _opticket(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    o = next((x for x in _stand(True)['orders'] if x['id'] == b.get('id')), None)
    if not o or o.get('status') != 'binnen':
        raise ApiFout('Deze bestelling is niet (meer) binnengemeld. Vernieuw de lijst.')
    if o.get('charged'):
        raise ApiFout('Deze bestelling staat al op het ticket of project.')
    if not o.get('productId') or not (o.get('ticketId') or o.get('projectId')):
        raise ApiFout('Deze bestelling hoort niet bij een ticket of project.')
    p = next((x for x in producten(at, True) if x['id'] == int(o['productId'])), None) or {
        'id': int(o['productId']), 'brand': o.get('brand'), 'name': o.get('name'), 'cost': float(o.get('cost') or 0), 'price': float(o.get('price') or 0)}
    aantal = max(1, int(o.get('qty') or 1))
    waar = f"ticket {o.get('ticketNumber') or o['ticketId']}" if o.get('ticketId') else f"project {o.get('projectName') or o['projectId']}"
    al = _staat_er_al(at, o)
    if al:
        fout = _regel_onthouden(o['id'], al)
        if fout:
            raise ApiFout(f'Op {waar}: {fout}.')
        c.L(f"{aantal}x {(str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip()} stond al op {waar}: gekoppeld, niet nog eens erop gezet.")
        return {'where': waar, 'already': True, 'stockError': 'Controleer of het ook van de voorraad is afgeboekt.'}
    if o.get('ticketId'):
        r = ticket_product(at, int(o['ticketId']), p, aantal, o.get('price'))
    else:
        from .h_bestelproces import project_product
        r = project_product(at, int(o['projectId']), p, aantal, o.get('price'), taak=o.get('taskTitle') or '')
    fout = _regel_onthouden(o['id'], r.get('id'))
    if fout:
        raise ApiFout(f'Op {waar}: {fout}.')
    if not float(o.get('price') or 0) and not float(p.get('price') or 0):   # zoals bij binnen melden: de prijs komt er later vanzelf op
        prijs_open_markeren(int(o['productId']), (str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip(), o.get('ticketId'))
    if o.get('contactId') and o.get('ticketId'):   # zoals bij binnen melden: uitgeleverd = aan de gebruiker toewijzen
        try:
            toewijzen(at, int(o['ticketId']), p, int(o['contactId']), aantal)
        except ApiFout as e:
            c.L(f"Let op: {e}")
    c.L(f"Alsnog op {waar} gezet: {aantal}x {(str(p.get('brand') or '') + ' ' + str(p.get('name') or '')).strip()}.")
    return {'where': waar, 'already': False, 'stockError': r.get('stockError') or ''}


@api('vr.bestelling.weg')
def vr_bestelling_weg(c: Ctx, b: dict) -> dict:
    """{id, reason}: bestelling annuleren. De regel met zijn historie blijft bewaard (zie vr.bestelling.stop in h_bestelproces)."""
    from .h_bestelproces import vr_bestelling_stop
    return vr_bestelling_stop(c, {**b, 'kind': 'geannuleerd'})


def te_bestellen() -> int:
    """Aantal open bestellingen (voor de melding bij sales)."""
    try:
        return sum(1 for o in _stand()['orders'] if o.get('status') == 'open' and o.get('approval') != 'wacht')
    except Exception:  # noqa: BLE001
        return 0


def vergeet() -> None:
    _CACHE.clear()


# ---------------------------------------------------------------- bulk: toevoegen, wijzigen, verwijderen (sales + directie)
def _sleutel(x: dict) -> tuple:
    return (re.sub(r'\s+', ' ', str(x.get('brand') or '').strip().lower()), re.sub(r'\s+', ' ', str(x.get('name') or '').strip().lower()))


@api('vr.product.bulknieuw')
def vr_product_bulknieuw(c: Ctx, b: dict) -> dict:
    """{items: [{brand, name, model, sku, cost, price, stock}]}: voorraad in bulk invoeren. Bestaat het product al (zelfde artikelnummer,
    of zelfde merk + naam), dan wordt het aantal bijgeboekt (en ingevulde prijzen bijgewerkt); anders wordt het product aangemaakt.
    Aantallen gaan in Autotask Inventory op de voorraadlocatie. mode 'set' = aantal is de telling (vervangt), standaard erbij."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    at = A._at()
    items = [x for x in (b.get('items') or []) if str(x.get('name') or '').strip() or str(x.get('sku') or '').strip()][:500]
    if not items:
        raise ApiFout('Vul minstens één product in (naam of artikelnummer).')
    alle = producten(at, True)
    op_sku = {p['sku'].strip().lower(): p for p in alle if p.get('sku')}
    op_naam = {_sleutel(p): p for p in alle}
    zet_mode = b.get('mode') == 'set'
    nieuw, bij, fouten = 0, 0, []
    for x in items:
        naam = (str(x.get('brand') or '') + ' ' + str(x.get('name') or x.get('sku') or '')).strip()
        try:
            p = op_sku.get(str(x.get('sku') or '').strip().lower()) if str(x.get('sku') or '').strip() else None
            p = p or op_naam.get(_sleutel(x))
            if p:
                body = {'id': p['id']}
                for k, veld in (('cost', 'unitCost'), ('price', 'unitPrice')):
                    if x.get(k) not in (None, ''):
                        body[veld] = round(float(x[k]), 2)
                if len(body) > 1:
                    at.req('PATCH', 'Products', body)
                pid = p['id']
            else:
                if not str(x.get('name') or '').strip():
                    raise ApiFout('onbekend artikelnummer en geen naam')
                pid = nieuw_product(at, x)
                nieuw += 1
                q = {'id': pid, 'brand': x.get('brand') or '', 'name': x.get('name') or '', 'sku': x.get('sku') or ''}
                op_naam[_sleutel(q)] = q
                if q['sku']:
                    op_sku[q['sku'].strip().lower()] = q
            n = int(float(x.get('stock') or 0))
            if zet_mode:
                INV.zet(at, pid, max(0, n), 'Telling (Justdata beheer)')
                bij += 1
            elif n > 0:
                INV.bijboeken(at, pid, n, float(x['cost']) if x.get('cost') not in (None, '') else None, 'Voorraad ingevoerd (Justdata beheer)')
                bij += 1
            elif p is None:
                INV.item_voor(at, pid)   # ook zonder aantal in de Autotask-voorraad zetten
        except (ApiFout, ValueError) as e2:
            fouten.append(f"{naam or '?'}: {str(e2)[:140]}")
    _CACHE.pop('prod', None)
    c.L(f"Voorraad in bulk: {nieuw} nieuw product(en), {bij} aantal(len) in Autotask bijgewerkt" + (f", {len(fouten)} niet" if fouten else '') + '.')
    return {'ok': len(items) - len(fouten), 'created': nieuw, 'stocked': bij, 'errors': fouten}


def _per_stuk(c, at, items: list) -> dict:
    from .clients import Draden as ThreadPoolExecutor
    prods = {p['id']: p for p in producten(at, True)}
    velden = {'brand': ('manufacturerName', 100), 'name': ('name', 100), 'model': ('manufacturerProductName', 100), 'sku': ('sku', 50)}
    ok, fouten, voorraad = [], [], {}

    def een(x):
        i = int(x['id'])
        body = {'id': i}
        for k, (veld, maxl) in velden.items():
            if k in x and x[k] is not None:
                if k == 'name' and not str(x[k]).strip():
                    raise ApiFout('naam mag niet leeg zijn')
                body[veld] = str(x[k]).strip()[:maxl]
        for k, veld in (('cost', 'unitCost'), ('price', 'unitPrice')):
            if x.get(k) not in (None, ''):
                body[veld] = round(float(x[k]), 2)
        if len(body) > 1:
            at.req('PATCH', 'Products', body)
    taken = [x for x in items[:500] if x.get('id')]
    for x in taken:
        if x.get('stock') not in (None, ''):
            voorraad[str(int(x['id']))] = max(0, int(x['stock']))
    with ThreadPoolExecutor(max_workers=2) as ex:   # Autotask: max. 2 tegelijk per app (AT_SLOT)
        for x, f in [(x, ex.submit(een, x)) for x in taken]:
            try:
                f.result()
                ok.append(x['id'])
            except (ApiFout, ValueError) as e:
                fouten.append(f"{(prods.get(int(x['id'])) or {}).get('name') or x['id']}: {str(e)[:120]}")
    for k, n in voorraad.items():
        try:
            INV.zet(at, int(k), n, 'Telling (Justdata beheer)')
        except ApiFout as e:
            fouten.append(f"{(prods.get(int(k)) or {}).get('name') or k}: voorraad {str(e)[:120]}")
    _CACHE.pop('prod', None)
    c.L(f"{len(ok)} product(en) per stuk bijgewerkt" + (f", {len(fouten)} niet" if fouten else '') + '.')
    return {'ok': len(ok), 'errors': fouten}


def mag_prijs(c: Ctx) -> bool:
    """Prijzen invullen: sales (incl. directie/app-beheerder) en de administratie."""
    from .rechten import is_administratie
    return is_voorraadbeheer(c.staat) or is_administratie(c.staat)


def prijs_open_markeren(pid: int, naam: str, ticket_id=None) -> None:
    with _lock:
        st = _stand(True)
        po = st.setdefault('priceOpen', {})
        x = po.setdefault(str(pid), {'name': naam, 'by': _wie()['name'], 'at': datetime.now().isoformat(timespec='minutes'), 'tickets': []})
        if ticket_id and int(ticket_id) not in x['tickets']:
            x['tickets'].append(int(ticket_id))
        _bewaar(st)


def prijs_doorzetten(at, pid: int, prijs: float, kost: float | None) -> tuple[int, list[str]]:
    """Nieuwe prijs ook op de tickets waar het product nog zonder prijs (0) en niet gefactureerd op staat."""
    st = _stand(True)
    x = (st.get('priceOpen') or {}).get(str(pid))
    bijgewerkt, fouten = 0, []
    if not x:
        return 0, []
    klaar = _gefactureerd()[0]
    for tid in x.get('tickets') or []:
        try:
            ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': int(tid)}, {'op': 'eq', 'field': 'productID', 'value': int(pid)}],
                          ['id', 'unitPrice', 'unitCost', 'isBilled'], 50)
            for c_ in ch:
                if c_.get('isBilled') or float(c_.get('unitPrice') or 0):
                    continue
                if f"p{c_['id']}" in klaar:   # niet stil: dit product is voor niets de deur uit
                    fouten.append(f'op ticket {tid} is het product al zonder prijs verwerkt in Exact: factureer het daar apart')
                    continue
                body = {'id': c_['id'], 'unitPrice': round(float(prijs), 2)}
                if kost is not None and not float(c_.get('unitCost') or 0):
                    body['unitCost'] = round(float(kost), 2)
                _charge_patch(at, tid, body)
                bijgewerkt += 1
            _CACHE.pop(('charges', int(tid)), None)
        except ApiFout as e:
            fouten.append(f'ticket {tid}: {str(e)[:120]}')
    return bijgewerkt, fouten


def _prijs_klaar(pid: int, fouten: list[str] | None = None) -> None:
    """Prijs is ingevuld: van de lijst 'prijs ontbreekt'. Tickets waar het doorzetten mislukte (fouten van prijs_doorzetten) blijven staan,
    anders wordt het product daar voor € 0 gefactureerd zonder dat iemand het ziet."""
    with _lock:
        st = _stand(True)
        x = (st.get('priceOpen') or {}).get(str(pid))
        if x is None:
            return
        over = [t for t in x.get('tickets') or [] if any(f.startswith(f'ticket {t}:') for f in fouten or [])]
        if over:
            x['tickets'] = over
        else:
            st['priceOpen'].pop(str(pid))
        _bewaar(st)


@api('vr.prijs')
def vr_prijs(c: Ctx, b: dict) -> dict:
    """{productId, cost?, price}: prijs van een product invullen (sales en administratie), ook op de tickets waar het zonder prijs op staat."""
    from . import h_autotask as A
    _zet_auth(c)
    if not mag_prijs(c):
        raise ApiFout('Prijzen invullen doen sales en de administratie.')
    pid = int(b.get('productId') or 0)
    if not pid or b.get('price') in (None, ''):
        raise ApiFout('Vul de verkoopprijs in.')
    at = A._at()
    prijs = float(b['price'])
    kost = float(b['cost']) if b.get('cost') not in (None, '') else None
    body = {'id': pid, 'unitPrice': round(prijs, 2)}
    if kost is not None:
        body['unitCost'] = round(kost, 2)
    at.req('PATCH', 'Products', body)
    _CACHE.pop('prod', None)
    n, fouten = prijs_doorzetten(at, pid, prijs, kost)
    _prijs_klaar(pid, fouten)
    c.L(f"Prijs ingevuld: {b.get('name') or pid}" + (f", ook op {n} ticketregel(s) gezet" if n else '') + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'charges': n, 'errors': fouten}


@api('vr.product.bulkwijzig')
def vr_product_bulkwijzig(c: Ctx, b: dict) -> dict:
    """{ids, brand?, cost?, price?, pricePct?, stock?}: alleen de ingevulde velden voor alle gekozen producten.
    pricePct = verkoopprijs = inkoop x (1 + pct/100) per product."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    at = A._at()
    if b.get('items'):   # per stuk: {id, brand?, name?, model?, sku?, cost?, price?, stock?} (alleen wat gewijzigd is)
        return _per_stuk(c, at, b['items'])
    ids = [int(i) for i in (b.get('ids') or [])][:500]
    if not ids:
        raise ApiFout('Kies de producten.')
    prods = {p['id']: p for p in producten(at, True)}
    ok, fouten = 0, []
    for i in ids:
        body = {'id': i}
        if str(b.get('brand') or '').strip():
            body['manufacturerName'] = str(b['brand']).strip()[:100]
        if b.get('cost') not in (None, ''):
            body['unitCost'] = round(float(b['cost']), 2)
        if b.get('price') not in (None, ''):
            body['unitPrice'] = round(float(b['price']), 2)
        elif b.get('pricePct') not in (None, ''):
            kost = body.get('unitCost', (prods.get(i) or {}).get('cost') or 0)
            body['unitPrice'] = round(float(kost) * (1 + float(b['pricePct']) / 100), 2)
        try:
            if len(body) > 1:
                at.req('PATCH', 'Products', body)
            ok += 1
        except ApiFout as e:
            fouten.append(f"{(prods.get(i) or {}).get('name') or i}: {str(e)[:120]}")
    if b.get('stock') not in (None, ''):
        for i in ids:
            try:
                INV.zet(at, i, int(b['stock']), 'Telling (Justdata beheer)')
            except ApiFout as e:
                fouten.append(f"{(prods.get(i) or {}).get('name') or i}: voorraad {str(e)[:120]}")
    _CACHE.pop('prod', None)
    c.L(f"{ok} product(en) bijgewerkt" + (f", {len(fouten)} niet" if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten}


@api('vr.product.bulkweg')
def vr_product_bulkweg(c: Ctx, b: dict) -> dict:
    """{ids}: meerdere producten uit de voorraadlijst (Autotask: inactief; systeemproducten alleen verborgen)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_beheer(c)
    at = A._at()
    ids = [int(i) for i in (b.get('ids') or [])][:500]
    verberg, ok, fouten = [], 0, []
    for i in ids:
        try:
            at.req('PATCH', 'Products', {'id': i, 'isActive': False})
            ok += 1
        except ApiFout as e:
            if 'system product' in str(e).lower():
                verberg.append(i)
                ok += 1
            else:
                fouten.append(f'{i}: {str(e)[:120]}')
    if verberg:
        with _lock:
            st = _stand(True)
            st['hidden'] = sorted(set(st['hidden']) | set(verberg))
            _bewaar(st)
    _CACHE.pop('prod', None)
    c.L(f"{ok} product(en) uit de voorraadlijst gehaald" + (f", {len(fouten)} niet" if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten}


# ---------------------------------------------------------------- Autotask-voorraad opschonen (eenmalig, directie)
@api('vr.at.inventaris')
def vr_at_inventaris(c: Ctx, b: dict) -> dict:
    """Alle voorraadregels (InventoryItems) die nu in Autotask staan, alle locaties: om te controleren vóór het leegmaken."""
    from . import h_autotask as A
    from .rechten import is_directie
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan de Autotask-voorraad opschonen.')
    lijst = INV.alle_items(A._at())
    return {'items': lijst, 'units': sum(max(0, x['onHand']) for x in lijst)}


@api('vr.at.leegmaken')
def vr_at_leegmaken(c: Ctx, b: dict) -> dict:
    """{ids, confirm: 'VERWIJDER'}: de gekozen voorraadregels in Autotask verwijderen (producten blijven bestaan). Niet terug te draaien."""
    from . import h_autotask as A
    from .rechten import is_directie
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan de Autotask-voorraad opschonen.')
    if str(b.get('confirm') or '') != 'VERWIJDER':
        raise ApiFout('Typ VERWIJDER om te bevestigen.')
    ids = [int(i) for i in (b.get('ids') or [])]
    if not ids:
        raise ApiFout('Kies wat er weg moet.')
    r = INV.leegmaken(A._at(), ids)
    c.L(f"Autotask-voorraad opgeschoond: {r['deleted']} regel(s) verwijderd" + (f", {r['zeroed']} op 0 gezet (Autotask weigerde verwijderen)" if r['zeroed'] else '')
        + (f", {len(r['errors'])} fout" if r['errors'] else '') + '.')
    return r


# ---------------------------------------------------------------- v2.126: corrigeren op het ticket (verkeerd aantal, bestelling vergeten te koppelen)
@api('vr.ticket.product.aantal')
def vr_ticket_product_aantal(c: Ctx, b: dict) -> dict:
    """{ticketId, id, qty}: aantal van een product op het ticket wijzigen (niet als het al gefactureerd is).
    Hoort het product bij een bestelling voor dit ticket, dan verandert de voorraad niet (het komt van de bestelling); anders
    gaat het verschil van de voorraad af of er weer bij."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid, cid, n = int(b['ticketId']), int(b['id']), int(b.get('qty') or 0)
    if n < 1:
        raise ApiFout('Het aantal moet minstens 1 zijn (gebruik anders weghalen).')
    ch = _regel_van_ticket(at, tid, cid, ['productID', 'unitQuantity', 'isBilled', 'name'])
    if ch.get('isBilled'):
        raise ApiFout('Dit product is al gefactureerd; het aantal kan niet meer gewijzigd worden.')
    oud = int(round(float(ch.get('unitQuantity') or 0)))
    if oud == n:
        return {'qty': n, 'stockError': ''}
    _eis_niet_in_exact(f'p{cid}', 'gewijzigd worden')   # het meerdere zou anders nooit op een factuur komen
    _charge_patch(at, tid, {'id': cid, 'unitQuantity': float(n)})
    pid = ch.get('productID')
    van_bestelling = pid and any(str(o.get('ticketId')) == str(tid) and str(o.get('productId')) == str(pid) and o.get('status') not in GESTOPT
                                 for o in _stand()['orders'])
    fout = ''
    if pid and not van_bestelling:
        try:
            if n > oud:
                INV.afboeken(at, int(pid), n - oud, f'Geleverd op ticket {tid} (aantal gecorrigeerd)')
            else:
                INV.bijboeken(at, int(pid), oud - n, reden=f'Terug van ticket {tid} (aantal gecorrigeerd)')
        except ApiFout as e:
            fout = f'Aantal aangepast, maar de Autotask-voorraad niet: {str(e)[:160]}'
    _charges_weg(tid)
    c.L(f"Aantal van {ch.get('name') or 'product'} op ticket {b.get('ticketNumber') or tid} gewijzigd: {oud} -> {n}"
        + (' (komt van de bestelling, voorraad ongewijzigd)' if van_bestelling else '') + '.')
    return {'qty': n, 'stockError': fout}


@api('vr.bestelling.koppel')
def vr_bestelling_koppel(c: Ctx, b: dict) -> dict:
    """{ticketId, orderId, charge?: bool, qty?}: een bestelling die al loopt (aangevraagd of onderweg) aan dit ticket koppelen.
    charge = het product ook op het ticket zetten (qty, standaard het aantal van de bestelling; niet van de voorraad).
    Als het binnen is, komt het dan niet nog een keer op het ticket. Het ticket gaat op wachten op leverancier."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid = int(b['ticketId'])
    t = _ticket_info(at, tid)
    with _lock:
        st = _stand(True)
        o = next((x for x in st['orders'] if x['id'] == b.get('orderId')), None)
        if not o:
            raise ApiFout('Deze bestelling staat niet meer op de lijst (ververs).')
        if o.get('status') not in ('open', 'besteld'):
            raise ApiFout('Deze bestelling is al binnen; zet het product gewoon uit de voorraad op het ticket.')
        vorige = o.get('ticketNumber') if str(o.get('ticketId') or '') not in ('', str(tid)) else ''
        p = next((x for x in producten(at) if o.get('productId') and x['id'] == int(o['productId'])), None)
        charge = bool(b.get('charge')) and p is not None
        o.update(ticketId=tid, ticketNumber=t['number'], ticketTitle=t['title'], charged=charge or (bool(o.get('charged')) and not vorige))
        if vorige:
            o.pop('chargeId', None)   # de regel op het vorige ticket hoort hier niet meer bij
        hist(o, 'gekoppeld', f"aan ticket {t['number']}" + (f" (was {vorige})" if vorige else ''), _wie()['name'])
        _bewaar(st)
    r, al = None, False
    if charge:
        regel_id = None
        try:   # staat dit product al op het ticket, dan niet nog eens (het aantal pas je daar aan)
            op = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': tid}, {'op': 'eq', 'field': 'productID', 'value': int(p['id'])}], ['id'], 1)
            al, regel_id = bool(op), op[0]['id'] if op else None
        except ApiFout:
            al = False
        if not al:
            n = max(1, int(b.get('qty') or o.get('qty') or 1))
            try:
                r = ticket_product(at, tid, p, n, voorraad=False)
                regel_id = r.get('id')
            except A.MogelijkVerwerkt:
                raise   # staat er misschien al op: eerst nakijken, niet vanzelf nog eens
            except ApiFout as e:   # anders denkt de app dat het er al op staat en wordt het nooit gefactureerd
                with _lock:
                    st = _stand(True)
                    for x in st['orders']:
                        if x['id'] == b.get('orderId'):
                            x['charged'] = False
                    _bewaar(st)
                raise ApiFout(f'De bestelling is gekoppeld, maar het product kon niet op het ticket: {str(e)[:200]} Bij binnenkomst probeert de app het opnieuw.', e.status) from None
        if regel_id:
            with _lock:
                st = _stand(True)
                for x in st['orders']:
                    if x['id'] == b.get('orderId'):
                        x['chargeId'] = regel_id
                _bewaar(st)
    try:
        from .h_wachten import wacht as _wacht
        _wacht(at, tid, 'leverancier', f"Wacht op {o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}", A.ik_namens(at), A._instellingen())
    except ApiFout as e:
        log.info('Ticket %s op wachten na koppelen bestelling: %s', tid, e)
    c.L(f"Bestelling {o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()} gekoppeld aan ticket {t['number']}"
        + (f' (was bij {vorige})' if vorige else '') + (f", {int(b.get('qty') or o.get('qty') or 1)}x op het ticket gezet" if r else '')
        + (' (product stond al op het ticket: niet dubbel gezet)' if al else '') + '.')
    return {'previous': vorige, 'charge': r, 'alreadyOnTicket': al}


# ---------------------------------------------------------------- v2.126.3: automatisch herstel (ticket en voorraad altijd gelijk)
_HERSTEL = {'bezig': False, 'laatst': 0.0}


def _echte_order(o: dict) -> bool:
    return bool(o.get('supplier') or o.get('poNumber') or o.get('poId') or o.get('supplierId'))


def herstel_ticket(at, tid: int, notitie: bool = True) -> list[str]:
    """Zet producten en bestellingen van een ticket recht, zonder dat iemand iets hoeft te doen:
    1. dubbel ingevoerde bestelling: 'al besteld' zonder leverancier/inkooporder terwijl er een echte bestelling van hetzelfde product
       voor dit ticket loopt -> weg (er is niets besteld, dus niets af te zeggen);
    2. hetzelfde product meer dan eens op het ticket en samen meer dan er via de bestellingen voor dit ticket kwam en komt -> de regels die te
       veel zijn eraf (alleen als het precies uitkomt en niets gefactureerd is; geen voorraadmutatie, het komt van de bestelling). Alleen bij
       bestellingen van voor de leverstap (zonder `deliver`): sindsdien staat bij de bestelling welke regel erbij hoort, en is een tweede regel
       bewust (bijv. een uit de voorraad en een besteld). Die weghalen = nooit gefactureerd; het venster waarschuwt er wel voor;
    3. naam of prijs van een ticketregel wijkt af van het product in de voorraad -> gelijk gemaakt (niet bij een bewust andere prijs).
    Geeft de herstelde punten terug; die komen ook als notitie op het ticket."""
    tid = int(tid)
    uit: list[str] = []
    # 1. dubbele 'al besteld'-bestellingen
    with _lock:
        st = _stand(True)
        voor = [o for o in st['orders'] if str(o.get('ticketId')) == str(tid) and o.get('status') in ('open', 'besteld')]
        weg = []
        for o in voor:
            if o.get('status') != 'besteld' or _echte_order(o) or not o.get('productId'):
                continue
            if any(x is not o and _echte_order(x) and str(x.get('productId')) == str(o['productId']) for x in voor):
                weg.append(o['id'])
                uit.append(f"Dubbele bestelling {o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()} weggehaald "
                           '(was als al besteld ingevoerd zonder leverancier; de echte bestelling loopt).')
        if weg:
            st['orders'] = [o for o in st['orders'] if o['id'] not in weg]
            _bewaar(st)
        voor = [o for o in voor if o['id'] not in weg]
        lopend = list(voor)
        vast = {str(o['chargeId']) for o in st['orders'] if o.get('chargeId') and str(o.get('ticketId')) == str(tid)}
        voor += [o for o in st['orders'] if str(o.get('ticketId')) == str(tid) and o.get('status') == 'binnen']   # kwam ook via een bestelling
        eigen = st.get('customPrice') or {}
        offerte = {(str(o.get('productId')), round(float(o['price']), 2)) for o in st['orders']   # afgesproken prijs van een bestelling (offerte)
                   if str(o.get('ticketId')) == str(tid) and o.get('productId') and o.get('price')}
    try:
        ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': tid}],
                      ['id', 'name', 'productID', 'unitQuantity', 'unitPrice', 'unitCost', 'isBilled', 'datePurchased'], 200)
        klaar = in_exact() if ch else set()
        ch = [x for x in ch if f"p{x['id']}" not in klaar]   # al verwerkt in Exact: blijft zoals het op de factuur staat
    except ApiFout:
        ch = []
    # 2. te veel op het ticket t.o.v. wat er via bestellingen voor dit ticket komt
    per: dict = {}
    for x in ch:
        if x.get('productID'):
            per.setdefault(int(x['productID']), []).append(x)
    for pid, regels in per.items():
        komt = sum(int(o.get('qty') or 0) for o in voor if str(o.get('productId')) == str(pid))
        loopt = [o for o in lopend if str(o.get('productId')) == str(pid)]
        if len(regels) < 2 or not loopt or any(r.get('isBilled') or str(r['id']) in vast for r in regels) or any(o.get('deliver') for o in loopt):
            continue
        totaal = sum(int(round(float(r.get('unitQuantity') or 0))) for r in regels)
        if totaal <= komt:
            continue
        nieuwste_eerst = sorted(regels, key=lambda r: (str(r.get('datePurchased') or ''), r['id']), reverse=True)
        te_veel, eraf = totaal - komt, []
        for r in nieuwste_eerst:   # alleen hele regels die precies het teveel vormen
            q = int(round(float(r.get('unitQuantity') or 0)))
            if q <= te_veel - sum(int(round(float(e.get('unitQuantity') or 0))) for e in eraf):
                eraf.append(r)
            if sum(int(round(float(e.get('unitQuantity') or 0))) for e in eraf) == te_veel:
                break
        if sum(int(round(float(e.get('unitQuantity') or 0))) for e in eraf) != te_veel or len(eraf) >= len(regels):
            continue
        for r in eraf:
            try:
                try:
                    at.req('DELETE', f"Tickets/{tid}/Charges/{r['id']}")
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('DELETE', f"TicketCharges/{r['id']}")
                uit.append(f"{int(round(float(r.get('unitQuantity') or 0)))}x {r.get('name') or 'product'} stond dubbel op het ticket: weggehaald "
                           f"(er komen er {komt} via de bestelling).")
                ch = [x for x in ch if x['id'] != r['id']]
            except ApiFout as e:
                log.info('Herstel ticket %s: dubbele regel %s niet weg: %s', tid, r['id'], e)
    # 3. naam/prijs gelijk aan de voorraad
    prods = {p['id']: p for p in producten(at)}
    for x in ch:
        p = prods.get(x.get('productID'))
        if not p or x.get('isBilled'):
            continue
        body = {'id': x['id']}
        if str(x.get('name') or '') != _charge_naam(p):
            body['name'] = _charge_naam(p)
        prijs = round(float(p.get('price') or 0), 2)
        nu = round(float(x.get('unitPrice') or 0), 2)
        if str(x['id']) not in eigen and (str(x.get('productID')), nu) not in offerte and prijs > 0 and round(float(x.get('unitPrice') or 0), 2) != prijs:
            body['unitPrice'] = prijs
            body['unitCost'] = round(float(p.get('cost') or 0), 2)
        if len(body) == 1:
            continue
        try:
            _charge_patch(at, tid, body)
            uit.append(f"{x.get('name') or 'Product'} bijgewerkt naar de voorraad: {_charge_naam(p)}"
                       + (f" (€ {prijs:.2f} per stuk)" if 'unitPrice' in body else '') + '.')
        except ApiFout as e:
            log.info('Herstel ticket %s: regel %s niet bijgewerkt: %s', tid, x['id'], e)
    if uit:
        _charges_weg(tid)
        log.info('Voorraad: ticket %s automatisch hersteld: %s', tid, ' | '.join(uit))
        if notitie:
            try:
                from . import h_autotask as A
                A._notitie(at, tid, 'Producten automatisch rechtgezet', 'De app heeft producten en bestellingen van dit ticket rechtgezet:\n- ' + '\n- '.join(uit), A._instellingen())
            except Exception as e:  # noqa: BLE001
                log.info('Herstelnotitie ticket %s: %s', tid, str(e)[:120])
    return uit


def herstel_alles(at) -> None:
    """Op de achtergrond (hooguit eens per 30 min): alle tickets met een lopende bestelling nalopen."""
    if _HERSTEL['bezig'] or time.time() - _HERSTEL['laatst'] < 1800:
        return
    _HERSTEL['bezig'] = True

    def doe():
        try:
            tids = sorted({int(o['ticketId']) for o in _stand(True)['orders'] if o.get('ticketId') and o.get('status') in ('open', 'besteld')})
            for t_ in tids:
                try:
                    herstel_ticket(at, t_)
                except Exception as e:  # noqa: BLE001
                    log.info('Herstel ticket %s: %s', t_, e)
        finally:
            _HERSTEL['bezig'], _HERSTEL['laatst'] = False, time.time()
    threading.Thread(target=doe, daemon=True, name='voorraad-herstel').start()

