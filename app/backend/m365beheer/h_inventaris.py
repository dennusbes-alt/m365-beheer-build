"""Voorraad in Autotask Inventory (v2.116.11). Keuze Justdata: de app is het invoerscherm, Autotask is de administratie. Alles wat
de app met voorraad doet staat dus ook in Autotask, zodat inkoop, voorraad, levering op tickets en facturatie overal kloppen.

- Eén voorraadlocatie (InventoryLocations): de standaardlocatie, anders 'Justdata voorraad' (wordt aangemaakt). Per product een
  InventoryItem (productID, inventoryLocationID, quantityMinimum/-Maximum). Aantal op voorraad = quantityOnHand van dat item.
- Bijboeken/afboeken: eerst InventoryStockedItemsAdd / InventoryStockedItemsRemove (zo legt Autotask een mutatie vast), lukt dat
  niet dan PATCH quantityOnHand op het InventoryItem. De werkende manier wordt onthouden en gelogd ('Autotask-voorraad: ...').
- Inkoop: bestelling op 'besteld' = PurchaseOrder bij de leverancier (Companies van het soort Vendor) met een regel per product naar
  de voorraadlocatie; 'binnen' = PurchaseOrderItemReceiving (Autotask boekt dan zelf bij op de locatie). Lukt de inkooporder niet,
  dan gewoon bijboeken (de app meldt waarom).
- Levering op een ticket: TicketCharge (h_voorraad.ticket_product) + afboeken met het ticketnummer als reden.
NIET getest met een echte Autotask: veldnamen van InventoryStockedItemsAdd/-Remove, verplichte velden van PurchaseOrders en de
child-URL's van PurchaseOrderItems/Receiving. De eerste opvraging logt de velden ('Autotask-velden <entiteit>').
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone

from .clients import ApiFout

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_CACHE: dict = {}
LOCATIENAAM = 'Justdata voorraad'


def _nu() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def velden(at, ent: str) -> dict:
    """{veldnaam: veldinfo} van een entiteit (1 uur onthouden); de eerste keer gelogd met verplichte velden."""
    k = ('velden', ent)
    if k in _CACHE:
        return _CACHE[k]
    try:
        lijst = at.req('GET', f'{ent}/entityInformation/fields').get('fields') or []
    except ApiFout as e:
        log.info('Autotask-velden %s niet opgehaald: %s', ent, e)
        lijst = []
    uit = {f['name']: f for f in lijst if f.get('name')}
    if uit:
        log.info('Autotask-velden %s: %s (verplicht: %s)', ent, sorted(uit), sorted(n for n, f in uit.items() if f.get('isRequired')))
    _CACHE[k] = uit
    return uit


VEILIG = {'InventoryItems': ['id', 'productID', 'inventoryLocationID', 'quantityOnHand', 'quantityMinimum', 'quantityMaximum'],
          'InventoryLocations': ['id', 'locationName', 'isActive']}


def inc(at, ent: str, gewenst: list[str]) -> list[str]:
    """Alleen velden opvragen die Autotask bij deze entiteit kent (een onbekend veld laat de hele opvraging mislukken,
    bijv. 'Unable to find onOrder in the InventoryItem Entity'). Zonder veldenlijst: de veilige basisvelden."""
    v = velden(at, ent)
    if not v:
        return [x for x in gewenst if x in VEILIG.get(ent, gewenst)]
    return [x for x in gewenst if x in v]


def _eerste(x: dict, *namen) -> float:
    for n in namen:
        if x.get(n) is not None:
            return float(x[n] or 0)
    return 0.0


def _pl(at, ent: str, veld: str, patroon: str, standaard: bool = True):
    lijst = at.picklists(ent).get(veld, [])
    w = next((p['value'] for p in lijst if re.search(patroon, str(p.get('label') or ''), re.I)), None)
    if w is None and standaard:
        w = next((p['value'] for p in lijst if p.get('default')), lijst[0]['value'] if lijst else None)
    return w


# ---------------------------------------------------------------- locatie en items
def locatie(at) -> int:
    """Id van de voorraadlocatie: standaardlocatie of 'Justdata voorraad'; bestaat er geen, dan aanmaken."""
    if 'loc' in _CACHE:
        return _CACHE['loc']
    with _lock:
        if 'loc' in _CACHE:
            return _CACHE['loc']
        locs = at.query('InventoryLocations', [{'op': 'eq', 'field': 'isActive', 'value': True}], inc(at, 'InventoryLocations', ['id', 'locationName', 'isDefault', 'isActive']), 100)
        loc = next((x for x in locs if str(x.get('locationName') or '').strip().lower() == LOCATIENAAM.lower()), None) \
            or next((x for x in locs if x.get('isDefault')), None) or (locs[0] if len(locs) == 1 else None)
        if loc:
            lid = int(loc['id'])
        else:
            r = at.req('POST', 'InventoryLocations', {'locationName': LOCATIENAAM, 'isActive': True, 'isDefault': True})
            lid = int((r or {}).get('itemId') or 0)
            if not lid:
                raise ApiFout('Autotask gaf geen voorraadlocatie terug.')
            log.info('Autotask-voorraad: locatie %s aangemaakt (%s)', LOCATIENAAM, lid)
        _CACHE['loc'] = lid
        return lid


def _ITEMVELDEN(at) -> list[str]:  # noqa: N802
    return inc(at, 'InventoryItems', ['id', 'productID', 'inventoryLocationID', 'quantityOnHand', 'quantityMinimum', 'quantityMaximum',
                                      'quantityOnOrder', 'quantityReserved', 'onOrder', 'reserved'])


def _vorm_item(x: dict) -> dict:
    return {'id': int(x['id']), 'productId': int(x['productID']), 'onHand': int(round(float(x.get('quantityOnHand') or 0))),
            'min': int(round(float(x.get('quantityMinimum') or 0))), 'max': int(round(float(x.get('quantityMaximum') or 0))),
            'onOrder': int(round(_eerste(x, 'quantityOnOrder', 'onOrder'))), 'reserved': int(round(_eerste(x, 'quantityReserved', 'reserved')))}


def items(at, vers: bool = False) -> dict:
    """{productId: item} op de voorraadlocatie (30 s onthouden)."""
    oud = _CACHE.get('items')
    if oud and not vers and time.time() - oud[0] < 30:
        return oud[1]
    lid = locatie(at)
    r = at.query('InventoryItems', [{'op': 'eq', 'field': 'inventoryLocationID', 'value': lid}],
                 _ITEMVELDEN(at), 5000, 5000)
    uit = {}
    for x in r:
        if x.get('productID') is not None:
            uit[int(x['productID'])] = _vorm_item(x)
    _CACHE['items'] = (time.time(), uit)
    return uit


def stand(at, vers: bool = False) -> dict:
    """{productId (str): aantal op voorraad} zoals de app het gewend is."""
    return {str(p): i['onHand'] for p, i in items(at, vers).items()}


def item_voor(at, pid: int, minimum: int | None = None) -> dict:
    """InventoryItem van het product op de locatie; bestaat het nog niet, dan aanmaken (0 op voorraad)."""
    pid = int(pid)
    it = items(at).get(pid) or items(at, True).get(pid)
    if it:
        return it
    lid = locatie(at)
    mn = max(0, int(minimum or 0))
    fout = None
    for mx in (max(mn, 0), max(mn, 1), max(mn, 100)):   # sommige omgevingen eisen maximum > 0
        try:
            # quantityOnHand is verplicht bij aanmaken (echte Autotask: 'Missing Required Field: quantityOnHand'); bijboeken gaat daarna
            # via InventoryStockedItemsAdd, zodat Autotask de mutatie (met inkoopprijs) vastlegt
            r = at.req('POST', 'InventoryItems', {'productID': pid, 'inventoryLocationID': lid, 'quantityOnHand': 0, 'quantityMinimum': mn, 'quantityMaximum': mx})
            iid = int((r or {}).get('itemId') or 0)
            if iid:
                it = {'id': iid, 'productId': pid, 'onHand': 0, 'min': mn, 'max': mx, 'onOrder': 0, 'reserved': 0}
                with _lock:
                    oud = _CACHE.get('items')
                    if oud:
                        oud[1][pid] = it
                return it
        except ApiFout as e:
            fout = e
            if 'maximum' not in str(e).lower():
                break
    raise ApiFout(f'Product niet in de Autotask-voorraad gezet: {str(fout)[:200]}')


def _schoon(at, ent: str, body: dict) -> dict:
    """Lege waarden weg, en velden die Autotask bij deze entiteit niet kent (als de veldenlijst bekend is)."""
    v = velden(at, ent)
    return {k: w for k, w in body.items() if w is not None and (not v or k in v)}


def _bij_patch(at, it: dict, nieuw: int) -> None:
    at.req('PATCH', 'InventoryItems', {'id': it['id'], 'quantityOnHand': max(0, int(nieuw))})


def bijboeken(at, pid: int, n: int, kost: float | None = None, reden: str = '') -> int:
    """n stuks erbij op de voorraadlocatie. Geeft het nieuwe aantal."""
    n = int(n)
    if n <= 0:
        return items(at).get(int(pid), {}).get('onHand', 0)
    it = item_voor(at, pid)
    if _CACHE.get('add') != 'patch':
        body = {'inventoryItemID': it['id'], 'quantity': n, 'unitCost': round(float(kost), 2) if kost is not None else None,
                'referenceNumber': reden[:50] or None}
        try:
            at.req('POST', 'InventoryStockedItemsAdd', _schoon(at, 'InventoryStockedItemsAdd', body))
            if _CACHE.get('add') != 'add':
                _CACHE['add'] = 'add'
                log.info('Autotask-voorraad: bijboeken via InventoryStockedItemsAdd werkt')
            return _na(at, pid, it['onHand'] + n)
        except ApiFout as e:
            log.info('Autotask-voorraad: InventoryStockedItemsAdd gaf %s; terugval op quantityOnHand', str(e)[:300])
            velden(at, 'InventoryStockedItemsAdd')
            _CACHE['add'] = 'patch'
    _bij_patch(at, it, it['onHand'] + n)
    return _na(at, pid, it['onHand'] + n)


def afboeken(at, pid: int, n: int, reden: str = '') -> int:
    """n stuks eraf (geleverd op een ticket, kapot, correctie). Nooit onder 0: dan wat er is."""
    n = int(n)
    it = item_voor(at, pid)
    n = min(n, it['onHand']) if it['onHand'] >= 0 else n
    if n <= 0:
        return it['onHand']
    if _CACHE.get('af') != 'patch':
        body = {'inventoryItemID': it['id'], 'quantity': n, 'reason': reden[:100] or None}
        try:
            at.req('POST', 'InventoryStockedItemsRemove', _schoon(at, 'InventoryStockedItemsRemove', body))
            if _CACHE.get('af') != 'remove':
                _CACHE['af'] = 'remove'
                log.info('Autotask-voorraad: afboeken via InventoryStockedItemsRemove werkt')
            return _na(at, pid, it['onHand'] - n)
        except ApiFout as e:
            log.info('Autotask-voorraad: InventoryStockedItemsRemove gaf %s; terugval op quantityOnHand', str(e)[:300])
            velden(at, 'InventoryStockedItemsRemove')
            _CACHE['af'] = 'patch'
    _bij_patch(at, it, it['onHand'] - n)
    return _na(at, pid, it['onHand'] - n)


def zet(at, pid: int, aantal: int, reden: str = 'Telling') -> int:
    """Vast aantal (telling/correctie): het verschil bij- of afboeken."""
    nu = item_voor(at, pid)['onHand']
    aantal = max(0, int(aantal))
    if aantal > nu:
        return bijboeken(at, pid, aantal - nu, reden=reden)
    if aantal < nu:
        return afboeken(at, pid, nu - aantal, reden)
    return nu


def _na(at, pid: int, verwacht: int) -> int:
    """Na een mutatie het echte aantal uit Autotask lezen (bijwerken in het geheugen)."""
    try:
        r = at.query('InventoryItems', [{'op': 'eq', 'field': 'productID', 'value': int(pid)}, {'op': 'eq', 'field': 'inventoryLocationID', 'value': locatie(at)}],
                     _ITEMVELDEN(at), 1)
    except ApiFout:
        r = []
    it = _vorm_item(r[0]) if r and r[0].get('productID') is not None else None
    with _lock:
        oud = _CACHE.get('items')
        if oud and it:
            oud[1][int(pid)] = it
        elif oud and int(pid) in oud[1]:
            oud[1][int(pid)]['onHand'] = max(0, verwacht)
    if it and it['onHand'] != max(0, verwacht):
        log.info('Autotask-voorraad: product %s staat op %s, verwacht %s', pid, it['onHand'], verwacht)
    return it['onHand'] if it else max(0, verwacht)


# ---------------------------------------------------------------- alles leegmaken (eenmalig, directie)
def alle_items(at) -> list[dict]:
    """Alle InventoryItems in Autotask (alle locaties), met productnaam en locatie."""
    r = at.query('InventoryItems', [{'op': 'exist', 'field': 'id'}], ['id', 'productID', 'inventoryLocationID', 'quantityOnHand'], 5000, 5000)
    pids = sorted({int(x['productID']) for x in r if x.get('productID') is not None})
    namen, locs = {}, {}
    for i in range(0, len(pids), 200):
        for p in at.query('Products', [{'op': 'in', 'field': 'id', 'value': pids[i:i + 200]}], ['id', 'name', 'manufacturerName'], 200):
            namen[int(p['id'])] = f"{p.get('manufacturerName') or ''} {p.get('name') or ''}".strip()
    try:
        for x in at.query('InventoryLocations', [{'op': 'exist', 'field': 'id'}], inc(at, 'InventoryLocations', ['id', 'locationName']), 200):
            locs[int(x['id'])] = x.get('locationName') or ''
    except ApiFout:
        pass
    return [{'id': int(x['id']), 'productId': x.get('productID'), 'product': namen.get(int(x.get('productID') or 0), f"product {x.get('productID')}"),
             'location': locs.get(int(x.get('inventoryLocationID') or 0), ''), 'onHand': int(round(float(x.get('quantityOnHand') or 0)))} for x in r]


def leegmaken(at, ids: list[int]) -> dict:
    """De gekozen InventoryItems verwijderen. Weigert Autotask verwijderen (bijv. door historie), dan eerst op 0 en opnieuw;
    lukt het dan nog niet, dan staat het item op 0 en wordt het gemeld."""
    alle = {x['id']: x for x in alle_items(at)}
    weg, nul, fouten = 0, 0, []
    for iid in ids:
        x = alle.get(int(iid))
        if not x:
            continue
        try:
            at.req('DELETE', f'InventoryItems/{int(iid)}')
            weg += 1
            continue
        except ApiFout as e:
            eerste = str(e)
        try:
            if x['onHand'] > 0:
                try:
                    at.req('POST', 'InventoryStockedItemsRemove', {'inventoryItemID': int(iid), 'quantity': x['onHand'], 'reason': 'Voorraad opnieuw ingevoerd'})
                except ApiFout:
                    at.req('PATCH', 'InventoryItems', {'id': int(iid), 'quantityOnHand': 0})
            try:
                at.req('DELETE', f'InventoryItems/{int(iid)}')
                weg += 1
            except ApiFout:
                nul += 1
        except ApiFout as e2:
            fouten.append(f"{x['product']}: {str(e2)[:150]} ({eerste[:100]})")
    _CACHE.pop('items', None)
    log.info('Autotask-voorraad leegmaken: %s verwijderd, %s op 0, %s fout', weg, nul, len(fouten))
    return {'deleted': weg, 'zeroed': nul, 'errors': fouten}


# ---------------------------------------------------------------- inkoop: leveranciers en inkooporders
def leveranciers(at, vers: bool = False) -> list[dict]:
    oud = _CACHE.get('lev')
    if oud and not vers and time.time() - oud[0] < 600:
        return oud[1]
    soort = _pl(at, 'Companies', 'companyType', r'vendor|leverancier', standaard=False)
    r = at.query('Companies', [{'op': 'eq', 'field': 'companyType', 'value': soort}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                 ['id', 'companyName'], 2000, 2000) if soort is not None else []
    uit = sorted(({'id': int(x['id']), 'name': x.get('companyName') or ''} for x in r), key=lambda x: x['name'].lower())
    _CACHE['lev'] = (time.time(), uit)
    return uit


def leverancier_nieuw(at, naam: str, telefoon: str, ik: dict) -> dict:
    soort = _pl(at, 'Companies', 'companyType', r'vendor|leverancier', standaard=False)
    if soort is None:
        raise ApiFout('Autotask kent geen bedrijfssoort Vendor (leverancier).')
    naam = str(naam or '').strip()
    if not naam:
        raise ApiFout('Vul de naam van de leverancier in.')
    body = {'companyName': naam[:100], 'companyType': soort, 'ownerResourceID': ik.get('id'), 'phone': str(telefoon or '').strip()[:25] or '-', 'isActive': True}
    r = at.req('POST', 'Companies', {k: v for k, v in body.items() if v is not None})
    _CACHE.pop('lev', None)
    return {'id': int((r or {}).get('itemId') or 0), 'name': naam}


def _intern(at) -> dict:
    if 'intern' not in _CACHE:
        try:
            _CACHE['intern'] = at.req('GET', 'Companies/0').get('item') or {}
        except ApiFout:
            _CACHE['intern'] = {}
    return _CACHE['intern']


def inkooporder(at, leverancier_id: int, regels: list[dict], ik: dict, referentie: str = '') -> dict:
    """PurchaseOrder met regels [{productId, qty, cost, ticketId?}] naar de voorraadlocatie. Geeft {id, number, items: {productId: itemId}}."""
    lid = locatie(at)
    v = velden(at, 'PurchaseOrders')
    j = _intern(at)
    # Autotask eist dat een inkooporder met status New wordt aangemaakt ('PurchaseOrder needs to be created with a status of New');
    # pas na het toevoegen van de regels zetten we hem op Submitted (ingediend bij de leverancier).
    body = {'vendorID': int(leverancier_id), 'status': _pl(at, 'PurchaseOrders', 'status', r'^\s*new\s*$|^nieuw'),
            'purchaseForCompanyID': 0 if 'purchaseForCompanyID' in v else None,
            'shippingType': _pl(at, 'PurchaseOrders', 'shippingType', r'.') if 'shippingType' in v else None,
            'shipToName': (j.get('companyName') or 'Justdata')[:100], 'shipToAddress1': (j.get('address1') or '-')[:128],
            'shipToCity': (j.get('city') or '-')[:30], 'shipToPostalCode': (j.get('postalCode') or '-')[:10],
            'generalMemo': referentie[:4000] or None, 'externalPONumber': None}
    if v:   # alleen velden die Autotask kent
        body = {k: w for k, w in body.items() if k in v}
    r = at.req('POST', 'PurchaseOrders', {k: w for k, w in body.items() if w is not None})
    po = int((r or {}).get('itemId') or 0)
    if not po:
        raise ApiFout('Autotask gaf geen inkooporder terug.')
    uit, lijst = {}, []   # lijst: itemId per regel, in volgorde (twee regels met hetzelfde product = twee items)
    for x in regels:
        it = item_voor(at, int(x['productId']))
        rb = {'orderID': po, 'productID': int(x['productId']), 'inventoryLocationID': lid, 'quantity': int(x['qty']),
              'unitCost': round(float(x.get('cost') or 0), 2), 'ticketID': int(x['ticketId']) if x.get('ticketId') else None,
              'memo': (x.get('memo') or '')[:4000] or None}
        rb = {k: w for k, w in rb.items() if w is not None}
        try:
            ri = at.req('POST', f'PurchaseOrders/{po}/Items', rb)
        except ApiFout as e:
            if e.status not in (404, 405):
                if 'ticket' in str(e).lower() and 'ticketID' in rb:
                    rb.pop('ticketID')
                    ri = at.req('POST', f'PurchaseOrders/{po}/Items', rb)
                else:
                    raise
            else:
                ri = at.req('POST', 'PurchaseOrderItems', rb)
        uit[int(x['productId'])] = int((ri or {}).get('itemId') or 0)
        lijst.append(int((ri or {}).get('itemId') or 0))
        _ = it
    ingediend = _pl(at, 'PurchaseOrders', 'status', r'submit|ingediend|besteld', standaard=False)
    if ingediend is not None:
        try:
            at.req('PATCH', 'PurchaseOrders', {'id': po, 'status': ingediend, 'submitDateTime': _nu()})
        except ApiFout as e:
            try:
                at.req('PATCH', 'PurchaseOrders', {'id': po, 'status': ingediend})
            except ApiFout:
                log.info('Autotask-inkooporder %s blijft op New (indienen gaf: %s)', po, str(e)[:300])
    nummer = ''
    try:
        nummer = str((at.req('GET', f'PurchaseOrders/{po}').get('item') or {}).get('purchaseOrderNumber') or po)
    except ApiFout:
        nummer = str(po)
    _CACHE.pop('items', None)
    log.info('Autotask-inkooporder %s aangemaakt (%s regels)', nummer, len(uit))
    return {'id': po, 'number': nummer, 'items': uit, 'lijst': lijst}


def ontvangen(at, po_item_id: int, n: int, pid: int, kost: float | None = None, reden: str = '') -> str:
    """Inkoopregel ontvangen: Autotask boekt dan zelf bij op de locatie. Geeft '' of waarom het via gewoon bijboeken ging."""
    body = {'purchaseOrderItemID': int(po_item_id), 'quantityNowReceiving': int(n), 'receiveDate': _nu()}
    try:
        try:
            at.req('POST', f'PurchaseOrderItems/{int(po_item_id)}/Receiving', body)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('POST', 'PurchaseOrderItemReceiving', body)
        _na(at, pid, items(at).get(int(pid), {}).get('onHand', 0) + int(n))
        return ''
    except ApiFout as e:
        log.info('Autotask-inkoop ontvangen gaf %s; bijboeken zonder inkooporder', str(e)[:300])
        velden(at, 'PurchaseOrderItemReceiving')
        bijboeken(at, pid, n, kost, reden)
        return f'ontvangen op de inkooporder lukte niet ({str(e)[:120]}); wel op voorraad geboekt'


def vergeet() -> None:
    _CACHE.clear()
