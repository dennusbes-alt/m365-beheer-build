"""Eigen abonnementen van Justdata (v2.105): diensten die Justdata zelf per maand verkoopt, naast pakketten (Service Bundles),
Microsoft-licenties (Pax8), telefonie (IPOne) en Kaseya.

- Standaard: Telefoonbeheer (Intune) en Tabletbeheer (Intune) (v2.109, elk EUR 5 per toestel per maand), geen inkoop (Intune zit in Business Premium van de
  klant); Secudoc (beveiligd mailen), per gebruiker, inkoop EUR 25, verkoop EUR 30. De directie past prijzen aan of voegt abonnementen
  toe (Instellingen > Abonnementen; gedeeld 'abonnementen' {items: {key: {...}}}).
- Elk abonnement is in Autotask een dienst (Service) met dezelfde naam (`dienst_voor`: gekoppeld, anders op naam, anders aangemaakt
  met inkoop/verkoop). Ze staan overal waar abonnementen geregistreerd worden: samensteller (offerte en contract), afronden als
  wijziging (Ready to Invoice), bedrijfsvenster (contract +/-) en hier de beginstand per klant.
- Alles gaat naar het STANDAARD servicedeskcontract van de klant (`op_standaard`): Recurring Service (Full Service) of Time & Materials;
  staat Autotask geen dienst toe op T&M, dan op 'Diensten - klant' ernaast. Geen contract = eerst een Time & Materials-contract.
- Elke wijziging komt via `h_licenties.contract_aanpassen` -> `h_wijzigingen.registreer` bij de maandwijzigingen voor Exact
  (Ready to Invoice). De beginstand (huidige klanten en aantallen invoeren) telt standaard NIET als wijziging: die staat al in Exact.
NIET getest met een echte Autotask (ContractServiceUnits, dienst aanmaken met inkoop).
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
SLEUTEL = 'abonnementen'
STAND = 'abonnementen-stand'
EENHEDEN = {'apparaat': 'per telefoon/tablet', 'telefoon': 'per telefoon', 'tablet': 'per tablet', 'gebruiker': 'per gebruiker',
            'organisatie': 'per organisatie', 'stuk': 'per stuk'}
OUDE_NAMEN = {'intune': 'Telefoon- en tabletbeheer (Intune)'}   # v2.109: telefoon en tablet apart; de bestaande dienst krijgt de nieuwe naam
STANDAARD = [
    {'key': 'intune', 'name': 'Telefoonbeheer (Intune)', 'unit': 'telefoon', 'cost': 0.0, 'price': 5.0,
     'note': 'Beheer van een zakelijke telefoon met Intune, per telefoon per maand. Geen inkoop: Intune zit in Microsoft 365 Business Premium.'},
    {'key': 'intune-tablet', 'name': 'Tabletbeheer (Intune)', 'unit': 'tablet', 'cost': 0.0, 'price': 5.0,
     'note': 'Beheer van een tablet met Intune, per tablet per maand. Geen inkoop: Intune zit in Microsoft 365 Business Premium.'},
    {'key': 'secudoc', 'name': 'Secudoc (beveiligd mailen)', 'unit': 'gebruiker', 'cost': 25.0, 'price': 30.0,
     'note': 'Beveiligd mailen, per gebruiker per maand.'},
]
_lock = threading.Lock()


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault('items', {})
    return d


def lijst(vers: bool = False) -> list[dict]:
    """Alle abonnementen: de standaard met de aanpassingen van de directie, plus zelf toegevoegde; verborgen ('weg') niet."""
    try:
        eigen = _stand(vers)['items']
    except Exception as e:  # noqa: BLE001 - zonder gedeelde opslag de standaard
        log.info('Abonnementen lezen: %s', e)
        eigen = {}
    uit = []
    for s in STANDAARD:
        x = {**s, **(eigen.get(s['key']) or {}), 'key': s['key'], 'standard': True}
        if not x.get('weg'):
            uit.append(x)
    for k, v in eigen.items():
        if k not in {s['key'] for s in STANDAARD} and not v.get('weg') and v.get('name'):
            uit.append({**v, 'key': k, 'standard': False})
    for x in uit:
        x['cost'], x['price'] = float(x.get('cost') or 0), float(x.get('price') or 0)
        x['unitLabel'] = EENHEDEN.get(x.get('unit'), f"per {x.get('unit') or 'stuk'}")
    return uit


def product(key: str) -> dict:
    p = next((x for x in lijst() if x['key'] == str(key)), None)
    if not p:
        raise ApiFout('Dit abonnement bestaat niet (meer). Kijk bij Instellingen > Abonnementen.')
    return p


def _bewaar_item(key: str, waarden: dict) -> None:
    from .h_afwijkingen import muteer

    def doe(d: dict) -> None:
        items = d.setdefault('items', {})
        items[key] = {**(items.get(key) or {}), **waarden}
    with _lock:
        muteer(SLEUTEL, doe)


def dienst_voor(at, key: str) -> int:
    """Autotask-dienst van dit abonnement: gekoppeld id, anders op naam, anders aanmaken met verkoop- en inkoopprijs."""
    p = product(key)
    sid = p.get('serviceId')
    if sid:
        try:
            item = (at.req('GET', f'Services/{int(sid)}') or {}).get('item')
            if item:
                if OUDE_NAMEN.get(p['key']) and str(item.get('name') or '') == OUDE_NAMEN[p['key']]:
                    try:   # v2.109: 'Telefoon- en tabletbeheer' heet nu 'Telefoonbeheer' (tablets hebben een eigen abonnement)
                        at.req('PATCH', 'Services', {'id': int(sid), 'name': p['name'][:150]})
                    except ApiFout as e:
                        log.info('Abonnement %s: naam niet bijgewerkt: %s', p['name'], e)
                return int(sid)
        except ApiFout:
            pass
    r = at.query('Services', [{'op': 'eq', 'field': 'name', 'value': p['name'][:150]}], ['id'], 1)
    if r:
        sid = r[0]['id']
    else:
        from .h_prijzen import _dienst
        sid = _dienst(at, {'name': p['name'], 'price': p['price'], 'unit': p.get('unit') or 'stuk'}, {})
        try:
            at.req('PATCH', 'Services', {'id': sid, 'unitCost': p['cost'], 'unitPrice': p['price'],
                                         'description': f"Abonnement van Justdata, {p['unitLabel']} per maand. {p.get('note') or ''}"[:400]})
        except ApiFout as e:
            log.info('Abonnement %s: inkoop/omschrijving niet gezet: %s', p['name'], e)
        log.info('Autotask-dienst voor abonnement aangemaakt: %s', p['name'])
    _bewaar_item(p['key'], {'serviceId': int(sid)})
    return int(sid)


def service_ids() -> dict:
    """{serviceId: abonnement} van de abonnementen die al een Autotask-dienst hebben."""
    return {int(x['serviceId']): x for x in lijst() if x.get('serviceId')}


def is_abonnement(naam: str) -> bool:
    n = str(naam or '').strip().lower()
    return any(n == x['name'].lower() for x in lijst())


# ---------------------------------------------------------------- het standaard servicedeskcontract van de klant
def _type_label(at, waarde) -> str:
    return next((str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', []) if str(p.get('value')) == str(waarde)), '')


def standaard_contract(at, company_id: int, klant: str = '', maken: bool = True) -> dict:
    """Het standaardcontract (isDefaultContract) van de klant: Recurring Service of Time & Materials, nooit Fixed Price / blokuren.
    Geen standaardcontract: het enige actieve Recurring/T&M-contract. Helemaal niets: een nieuw Time & Materials-contract (maken=True)."""
    from .h_contracten import _actief
    r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                 ['id', 'contractName', 'contractType', 'isDefaultContract'], 100)
    bruikbaar = [x for x in r if not re.search(r'fixed|vaste\s*prijs|block|blok|retainer|per\s*ticket', _type_label(at, x.get('contractType')), re.I)]
    gekozen = next((x for x in bruikbaar if x.get('isDefaultContract')), None)
    if not gekozen:
        hoofd = [x for x in bruikbaar if not str(x.get('contractName') or '').lower().startswith('diensten -')]
        gekozen = hoofd[0] if len(hoofd) == 1 else None
    if gekozen:
        lab = _type_label(at, gekozen.get('contractType'))
        return {'id': gekozen['id'], 'name': gekozen.get('contractName') or '', 'tm': bool(re.search(r'time|material|t\s*&\s*m|nacalc', lab, re.I)), 'new': False}
    if not maken:
        return {}
    from .h_prijzen import tm_contract
    if not klant:
        klant = str((at.req('GET', f'Companies/{int(company_id)}').get('item') or {}).get('companyName') or '')
    cid = tm_contract(at, int(company_id), klant, True)
    return {'id': cid, 'name': f'Time & Materials - {klant}'.strip(' -'), 'tm': True, 'new': True}


def op_standaard(at, company_id: int, kind: str, item: int, qty: int, prijs_vast=None, klant: str = '') -> str:
    """+N/-N van een dienst (service) of pakket (bundle) op het standaardcontract van de klant. Een dienst die Autotask niet op Time &
    Materials toestaat, gaat naar 'Diensten - klant' ernaast (waar hij dan ook al staat). Geeft een regel tekst."""
    from .h_licenties import contract_aanpassen
    from .h_prijzen import diensten_contract
    from .h_autotask import MogelijkVerwerkt
    con = standaard_contract(at, company_id, klant)
    voor = f"nieuw Time & Materials-contract '{con['name']}' aangemaakt; " if con.get('new') else ''
    if con.get('tm') and kind != 'bundle':
        # staat de dienst al op 'Diensten - klant', dan daar bijwerken (anders telt een min niet)
        al = None
        try:
            dc_naam = f"Diensten - {klant or ''}".strip(' -')
            from .h_contracten import _actief
            dcs = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                           ['id', 'contractName'], 100)
            for dc in dcs:
                if str(dc.get('contractName') or '').lower().startswith('diensten -') and at.query(
                        'ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': dc['id']}, {'op': 'eq', 'field': 'serviceID', 'value': int(item)}], ['id'], 1):
                    al = dc
                    break
        except ApiFout as e:
            log.info('Diensten-contract zoeken: %s', e)
        if al:   # lukt het hier niet, dan de fout melden: niet alsnog op een ander contract zetten (dan kwam het er dubbel op)
            wat = contract_aanpassen(at, al['id'], kind, int(item), int(qty), prijs_vast)
            return f"{voor}'{al.get('contractName') or dc_naam}' ({wat})"
    try:
        wat = contract_aanpassen(at, con['id'], kind, int(item), int(qty), prijs_vast)
        return f"{voor}'{con['name']}' ({wat})"
    except ApiFout as e:
        if not (con.get('tm') and kind != 'bundle') or isinstance(e, MogelijkVerwerkt):   # geen antwoord: kan al gelukt zijn
            raise
        dc = diensten_contract(at, int(company_id), klant or str((at.req('GET', f'Companies/{int(company_id)}').get('item') or {}).get('companyName') or ''))
        wat = contract_aanpassen(at, dc, kind, int(item), int(qty), prijs_vast)
        log.info('Dienst %s niet op T&M (%s): op Diensten-contract', item, str(e)[:120])
        return f"{voor}'Diensten - {klant}' naast Time & Materials ({wat})"


def huidig_aantal(at, company_id: int, kind: str, item: int) -> int:
    """Huidig aantal eenheden van een dienst/pakket op alle actieve contracten van de klant (vandaag)."""
    from .h_bedrijf import _eenheden
    from .h_contracten import _actief
    ent, veld, s = ('ContractServiceBundles', 'serviceBundleID', 'b') if kind == 'bundle' else ('ContractServices', 'serviceID', 's')
    totaal = 0
    for con in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id'], 100):
        if at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': con['id']}, {'op': 'eq', 'field': veld, 'value': int(item)}], ['id'], 1):
            totaal += int(_eenheden(at, con['id'], True).get((s, int(item))) or 0)   # niet te lezen = fout, nooit 0 (dan kwam alles er dubbel op)
    return totaal


# ---------------------------------------------------------------- API
@api('abo.lijst')
def abo_lijst(c: Ctx, b: dict) -> dict:
    """De abonnementen (voor elke keuzelijst: samensteller, wijziging bij afronden, bedrijfsvenster)."""
    _zet_auth(c)
    return {'items': lijst(bool(b.get('fresh'))), 'units': EENHEDEN, 'canEdit': is_directie(c.staat)}


@api('abo.product.set')
def abo_product_set(c: Ctx, b: dict) -> dict:
    """{key?, name, unit, cost, price, note, weg?}: abonnement wijzigen of toevoegen (directie). Werkt de Autotask-dienst bij."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Abonnementen en prijzen beheert de directie.')
    key = str(b.get('key') or '').strip()
    if b.get('weg'):
        if not key:
            raise ApiFout('Kies het abonnement.')
        _bewaar_item(key, {'weg': True})
        c.L(f'Abonnement {key} verborgen.')
        return {'items': lijst(True)}
    naam = str(b.get('name') or '').strip()
    if len(naam) < 3:
        raise ApiFout('Vul de naam van het abonnement in.')
    try:
        kost, prijs = float(str(b.get('cost') or 0).replace(',', '.')), float(str(b.get('price') or 0).replace(',', '.'))
    except ValueError:
        raise ApiFout('Vul de prijzen in als getal, bijv. 30 of 4,50.') from None
    if prijs < 0 or kost < 0:
        raise ApiFout('Prijzen kunnen niet negatief zijn.')
    nieuw = not key
    if nieuw:
        key = re.sub(r'[^a-z0-9]+', '-', naam.lower()).strip('-')[:30] or 'abonnement'
    oud = next((x for x in lijst(True) if x['key'] == key), {})
    if nieuw and oud:   # anders kreeg het bestaande abonnement ongemerkt deze naam en prijs
        raise ApiFout(f"Er is al een abonnement '{oud['name']}'. Pas dat aan, of kies een andere naam.")
    _bewaar_item(key, {'name': naam[:150], 'unit': str(b.get('unit') or 'stuk')[:20], 'cost': round(kost, 2), 'price': round(prijs, 2),
                       'note': str(b.get('note') or '')[:300], 'weg': False})
    fout = ''
    try:   # Autotask-dienst meteen bijwerken (naam, verkoop, inkoop); bestaande contracten houden hun eigen prijs
        at = A._at()
        sid = oud.get('serviceId') or dienst_voor(at, key)
        at.req('PATCH', 'Services', {'id': int(sid), 'name': naam[:150], 'unitPrice': round(prijs, 2), 'unitCost': round(kost, 2)})
    except ApiFout as e:
        fout = str(e)[:200]
        log.info('Abonnement %s in Autotask bijwerken: %s', naam, e)
    c.L(f"Abonnement opgeslagen: {naam} (inkoop € {kost:.2f}, verkoop € {prijs:.2f})." + (f' Autotask: {fout}' if fout else ''))
    return {'items': lijst(True), 'autotaskError': fout}


def _klanten_stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(STAND, 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


@api('abo.stand')
def abo_stand(c: Ctx, b: dict) -> dict:
    """Ingevoerde klanten en aantallen per abonnement (Instellingen > Abonnementen)."""
    _zet_auth(c)
    d = _klanten_stand(bool(b.get('fresh')))
    rijen = sorted(({'companyId': int(k), **v} for k, v in d.items() if k.isdigit()), key=lambda x: str(x.get('company') or '').lower())
    return {'rows': rijen, 'items': lijst(), 'canEdit': is_directie(c.staat)}


@api('abo.stand.set')
def abo_stand_set(c: Ctx, b: dict) -> dict:
    """{rows: [{companyId, company, counts: {key: aantal}}]}: huidige aantallen per klant (directie). Per abonnement wordt het verschil
    met wat nu op de contracten staat op het standaardcontract gezet (erbij of eraf). Dit is de historische stand die al in Exact staat
    (eis Justdata): NOOIT naar Facturatie / Ready to Invoice, alleen naar het juiste contract."""
    from . import h_autotask as A
    from .h_afwijkingen import muteer
    from .h_wijzigingen import ticket_context
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('De huidige aantallen voert de directie in.')
    rows = [r for r in (b.get('rows') or []) if r.get('companyId') not in (None, '')]
    if not rows:
        raise ApiFout('Voeg minstens een klant toe.')
    at = A._at()
    ik = A._ik(at)
    items = {x['key']: x for x in lijst(True)}
    uit, fouten = [], []
    for r in rows[:200]:
        cid = int(r['companyId'])
        klant = str(r.get('company') or '')
        regels, gezet = [], {}
        for key, n in (r.get('counts') or {}).items():
            if key not in items:
                continue
            try:
                doel = max(0, int(n or 0))
            except (TypeError, ValueError):
                fouten.append(f"{klant or cid} · {items[key]['name']}: '{str(n)[:20]}' is geen aantal")
                continue
            try:
                sid = dienst_voor(at, key)
                nu = huidig_aantal(at, cid, 'service', sid)
                verschil = doel - nu
                if not verschil:
                    regels.append(f"{items[key]['name']}: {doel} (klopte al)")
                    gezet[key] = doel
                    continue
                with ticket_context(uit=True, source='beginstand', by=ik['name'], kind='abonnement'):   # al in Exact: niet registreren
                    wat = op_standaard(at, cid, 'service', sid, verschil, None, klant)
                regels.append(f"{items[key]['name']}: {nu} -> {doel} op {wat}")
                gezet[key] = doel
            except ApiFout as e:
                fouten.append(f"{klant or cid} · {items[key]['name']}: {str(e)[:160]}")
        uit.append({'companyId': cid, 'company': klant, 'result': regels})
        if not gezet:
            continue

        def noteer(d: dict, cid=cid, klant=klant, gezet=gezet) -> None:   # alleen wat echt op het contract staat
            oud = d.get(str(cid)) or {}
            d[str(cid)] = {'company': klant or oud.get('company') or '', 'counts': {**(oud.get('counts') or {}), **gezet},
                           'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': ik['name']}
        try:
            with _lock:
                muteer(STAND, noteer)
        except ApiFout as e:   # het contract klopt al; de rest van de klanten gaat door
            fouten.append(f'{klant or cid}: wel op het contract gezet, maar niet in dit overzicht bewaard ({str(e)[:100]})')
    c.L(f"Abonnementen: aantallen van {len(uit)} klant(en) in Autotask gezet" + (f"; {len(fouten)} niet gelukt" if fouten else '') + '.')
    return {'results': uit, 'errors': fouten}


@api('abo.wijzig')
def abo_wijzig(c: Ctx, b: dict) -> dict:
    """{companyId, company?, kind: abonnement|pakket|dienst, key?|itemId, qty (+N/-N), ticketId?, ticketNumber?, forWho?}:
    een abonnement, pakket of dienst erbij of eraf op het standaardcontract, direct verwerkt, met maandwijziging (Ready to Invoice)."""
    from . import h_autotask as A
    from .h_wijzigingen import ticket_context
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    try:
        n = int(b.get('qty') or 0)
    except (TypeError, ValueError):
        n = 0
    if not n:
        raise ApiFout('Vul het aantal in (bijv. 1 erbij of -1 eraf).')
    at = A._at()
    ik = A._ik(at)
    soort = str(b.get('kind') or 'abonnement')
    if soort == 'abonnement':
        item, k = dienst_voor(at, str(b.get('key') or '')), 'service'
    elif b.get('itemId'):
        item, k = int(b['itemId']), 'bundle' if soort == 'pakket' else 'service'
    else:
        raise ApiFout('Kies wat er bij of af gaat.')
    with ticket_context(ticketId=int(b['ticketId']) if b.get('ticketId') else None, ticketNumber=str(b.get('ticketNumber') or ''),
                        forWho=str(b.get('forWho') or '')[:120], by=ik['name'], source='app',
                        kind='pakket' if k == 'bundle' else 'abonnement' if soort == 'abonnement' else None):
        wat = op_standaard(at, int(b['companyId']), k, item, n, None, str(b.get('company') or ''))
    try:   # het contract is al aangepast: een fout hier mag niet lijken alsof het niet gelukt is
        naam = (at.req('GET', f"{'ServiceBundles' if k == 'bundle' else 'Services'}/{item}").get('item') or {}).get('name') or str(item)
    except ApiFout as e:
        log.info('Naam van dienst %s: %s', item, e)
        naam = str(b.get('name') or b.get('key') or item)
    if b.get('ticketId'):   # v2.110.4: wat er bij of af ging, duidelijk op het ticket (ook zichtbaar bij Ready to Invoice)
        soortnaam = 'Pakket' if k == 'bundle' else 'Abonnement' if soort == 'abonnement' else 'Dienst'
        actie = 'Erbij' if n > 0 else 'Eraf (opgezegd)'
        tekst = '\n'.join(x for x in [f"{soortnaam.upper()} - {actie.upper()} ({n:+d})", f"Wat: {naam}",
                                      f"Voor: {b['forWho']}" if b.get('forWho') else '', f"Klant: {b.get('company')}" if b.get('company') else '',
                                      f"Contract: {wat}", f"Status: direct verwerkt op het contract door {ik['name']}; komt bij de abonnementswijzigingen voor Exact."] if x)
        try:
            A._notitie(at, int(b['ticketId']), f"{soortnaam} {'erbij' if n > 0 else 'eraf'}: {n:+d} {naam}"[:250], tekst, A._instellingen())
        except ApiFout as e:
            log.info('Notitie abonnementswijziging (ticket %s): %s', b.get('ticketId'), e)
    c.L(f"{soort.capitalize()} {'erbij' if n > 0 else 'eraf'}: {n:+d} {naam}" + (f" voor {b['forWho']}" if b.get('forWho') else '') + f" bij {b.get('company') or b['companyId']}: {wat}.")
    return {'result': f"{n:+d} {naam}: {wat}"}
