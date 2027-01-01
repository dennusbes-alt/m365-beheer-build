"""Licentie of abonnement regelen (v2.144): één knop bij een ticket in plaats van losse Pax8-, IPOne- en abonnementsknoppen.

De medewerker kiest de situatie (nieuwe medewerker, medewerker weg, telefoon of tablet, iets extra); de app stelt voor wat er moet gebeuren,
in gewone taal en al aangevinkt. 'Regelen' gebruikt de bestaande verwerking:
- licentie (Pax8) of telefonie (IPOne) bestellen/opzeggen = een aanvraag bij de directie (lic.aanvragen; het ticket wacht);
- pakket (service bundle) of abonnement (telefoonbeheer e.d.) = direct op het standaardcontract (abo.wijzig);
- een vrije licentie in Microsoft 365 = niets bestellen, alleen een regel in de notitie.
Daarna één notitie op het ticket met wat er geregeld is.
"""
from __future__ import annotations

import logging
import re

from .context import API, ApiFout, Ctx, api
from .h_autotask import _zet_auth

log = logging.getLogger('m365beheer')

SITUATIES = {'nieuw': 'Nieuwe medewerker', 'weg': 'Medewerker gaat weg', 'toestel': 'Telefoon of tablet beheren', 'extra': 'Iemand heeft iets extra nodig'}


def situatie_van(titel: str, beschrijving: str = '') -> str:
    """Situatie uit het ticket raden (alleen een voorkeuze; de medewerker kan altijd een andere kiezen)."""
    t = f'{titel} {beschrijving[:400]}'.lower()
    if re.search(r'uit dienst|vertrek|vertrekt|laatste werkdag|offboard|account (opheffen|verwijderen|blokkeren)|gaat weg|niet meer in dienst|ontslag', t):
        return 'weg'
    if re.search(r'nieuwe? (medewerker|collega|gebruiker|werknemer|stagiair)|in dienst|indiensttreding|onboard|start (maandag|dinsdag|woensdag|donderdag|vrijdag|per|op)|begint (maandag|per|op)', t):
        return 'nieuw'
    if re.search(r'\b(telefoon|tablet|iphone|ipad|samsung|android|smartphone|toestel)\b', t) and not re.search(r'vaste telefo|telefonie|nummer', t):
        return 'toestel'
    return 'extra'


def hoofdlicentie(licenties: list[dict]) -> dict | None:
    """De licentie die de meeste collega's bij deze klant hebben (de gewone werkplek-licentie)."""
    kand = [x for x in licenties if (x.get('used') or x.get('qty') or 0) > 0]
    if not kand:
        return None
    return max(kand, key=lambda x: ((x.get('used') if x.get('used') is not None else x.get('qty') or 0), x.get('qty') or 0))


def _tekst_collegas(x: dict) -> str:
    used = x.get('used')
    if used is None:
        return f"De klant heeft er {x.get('qty') or 0}."
    return f"{used} collega{'' if used == 1 else '’s'} bij deze klant {'heeft' if used == 1 else 'hebben'} deze."


def regels(sit: str, lic: list[dict], bundels: list[dict], tel: dict, abos: list[dict]) -> list[dict]:
    """Het voorstel: elke regel {key, title, why, state, checked, action}. state: vrij | bestellen | contract | eraf.
    Los van Autotask/Pax8 te testen: alle gegevens komen als argument binnen."""
    uit = []
    h = hoofdlicentie(lic)
    if sit == 'nieuw':
        if h:
            vrij = (h.get('free') or 0) > 0
            uit.append({'key': 'licentie', 'title': h['product'], 'state': 'vrij' if vrij else 'bestellen', 'checked': True,
                        'why': f"Voor e-mail, Office en Teams. {_tekst_collegas(h)} "
                               + (f"Er {'is' if h['free'] == 1 else 'zijn'} er nog {h['free']} vrij: er hoeft niets besteld te worden." if vrij
                                  else 'Er is er geen meer vrij: de directie bestelt er een bij.'),
                        'action': None if vrij else {'kind': 'aanvraag', 'product': h['product'], 'qty': 1,
                                                     **({'serviceId': h['serviceId'], 'productId': h.get('productId'), 'term': h.get('term'), 'termLabel': h.get('short')} if h.get('serviceId') else {})}})
        else:
            uit.append({'key': 'licentie', 'title': 'Microsoft 365-licentie', 'state': 'bestellen', 'checked': True, 'choose': True,
                        'why': 'Van deze klant is niet te zien welke licentie de collega’s hebben. Kies hieronder de licentie.', 'action': {'kind': 'aanvraag', 'product': '', 'qty': 1}})
        for b in bundels:
            uit.append({'key': f"pakket-{b['id']}", 'title': f"{b['name']}: 1 gebruiker erbij", 'state': 'contract', 'checked': True,
                        'why': 'Beveiliging en support door Justdata. Elke medewerker van deze klant zit hierin' + (f" (nu {b['units']})" if b.get('units') else '') + '.',
                        'action': {'kind': 'abo', 'type': 'pakket', 'itemId': b['id'], 'qty': 1}})
        v = (tel.get('suggest') or {}).get('vast')
        if v and tel.get('customerKnown') and v.get('count'):
            uit.append({'key': 'telefonie', 'title': f"Vaste telefonie: {v.get('name') or 'toestel op de centrale'}", 'state': 'bestellen', 'checked': True,
                        'why': f"{v.get('why') or 'De klant heeft dit al'}. Vink uit als het niet nodig is.", 'action': {'kind': 'telefonie', 'iponeKey': v['key'], 'qty': 1}})
    elif sit == 'weg':
        if h:
            eind = h.get('until') or ''
            uit.append({'key': 'licentie', 'title': h['product'], 'state': 'eraf', 'checked': True,
                        'why': f'{eind} Tot die tijd kan een nieuwe collega hem gebruiken.' if eind else 'De directie zegt hem op in Pax8.',
                        'action': {'kind': 'aanvraag', 'product': h['product'], 'qty': -1,
                                   **({'serviceId': h['serviceId'], 'productId': h.get('productId'), 'term': h.get('term'), 'termLabel': h.get('short')} if h.get('serviceId') else {}),
                                   'subscription': {k: h.get(k) for k in ('key', 'source', 'product', 'productId', 'term', 'short', 'qty', 'end', 'serviceId', 'until')}}})
        for b in bundels:
            uit.append({'key': f"pakket-{b['id']}", 'title': f"{b['name']}: 1 gebruiker eraf", 'state': 'eraf', 'checked': True,
                        'why': 'Stopt per vandaag op het contract.', 'action': {'kind': 'abo', 'type': 'pakket', 'itemId': b['id'], 'qty': -1}})
        v = (tel.get('suggest') or {}).get('vast')
        if v and tel.get('customerKnown') and v.get('count'):
            uit.append({'key': 'telefonie', 'title': f"Vaste telefonie: {v.get('name') or 'toestel'}", 'state': 'eraf', 'checked': False,
                        'why': 'Opzeggen, tenzij het nummer blijft bestaan (bijv. voor een opvolger). Vink aan om op te zeggen.',
                        'action': {'kind': 'telefonie', 'iponeKey': v['key'], 'qty': -1}})
    elif sit == 'toestel':
        for a in abos:
            if a['key'] in ('intune', 'intune-tablet'):
                uit.append({'key': a['key'], 'title': f"{a['name']}: 1 erbij", 'state': 'contract', 'checked': a['key'] == 'intune',
                            'why': 'Wij beveiligen het toestel en kunnen het wissen bij verlies. Staat direct op het contract; er hoeft niets besteld te worden.',
                            'action': {'kind': 'abo', 'type': 'abonnement', 'key': a['key'], 'qty': 1}})
    return uit


def _bundels(company_id: int, klant: str) -> list[dict]:
    """Pakketten (service bundles) op het standaardcontract, met het aantal gebruikers."""
    from . import h_autotask as A
    from .h_abonnementen import standaard_contract
    from .h_bedrijf import _eenheden
    from .h_management import _in
    at = A._at()
    con = standaard_contract(at, company_id, klant, maken=False)
    if not con:
        return []
    cb = at.query('ContractServiceBundles', [{'op': 'eq', 'field': 'contractID', 'value': con['id']}], ['serviceBundleID'], 50)
    if not cb:
        return []
    namen = {x['id']: x.get('name') or '' for x in _in(at, 'ServiceBundles', {x['serviceBundleID'] for x in cb if x.get('serviceBundleID')}, ['id', 'name'])}
    eenh = _eenheden(at, con['id'])
    return [{'id': x['serviceBundleID'], 'name': namen.get(x['serviceBundleID']) or f"Pakket {x['serviceBundleID']}", 'units': eenh.get(('b', x['serviceBundleID']))}
            for x in cb if x.get('serviceBundleID')]


@api('lic.regelen.voorstel')
def lic_regelen_voorstel(c: Ctx, b: dict) -> dict:
    """{companyId, company, title?, description?, email?, situation?}: voorkeuze en het voorstel per situatie.
    Elk onderdeel los: als Pax8, Microsoft 365, IPOne of Autotask niet te lezen is, komt de rest gewoon."""
    from .clients import Draden as ThreadPoolExecutor
    from .h_abonnementen import lijst as abo_lijst
    from .h_ipone import catalogus
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Dit ticket heeft geen klant.')
    cid, naam = int(b['companyId']), str(b.get('company') or '')
    sit = str(b.get('situation') or '') or situatie_van(str(b.get('title') or ''), str(b.get('description') or ''))
    if sit not in SITUATIES:
        sit = 'extra'
    meld = []

    def los(naam_, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - elk onderdeel los
            log.info('Licentie regelen (%s): %s', naam_, e)
            meld.append({'licenties': 'De licenties van de klant zijn nu niet te lezen.', 'pakket': 'Het contract is nu niet te lezen.',
                         'telefonie': 'De telefonie van de klant is nu niet te lezen.'}.get(naam_, str(e)[:120]))
            return None
    with ThreadPoolExecutor(max_workers=3) as ex:
        fl = ex.submit(los, 'licenties', lambda: API['lic.klant'](c, {'companyId': cid, 'company': naam, 'email': str(b.get('email') or '')}))
        fb = ex.submit(los, 'pakket', lambda: _bundels(cid, naam))
        ft = ex.submit(los, 'telefonie', lambda: API['tel.keuze'](c, {'companyId': cid, 'company': naam}))
        lk, bun, tel = fl.result() or {}, fb.result() or [], ft.result() or {}
    namen = {x['key']: x['name'] for x in catalogus()}
    for v in (tel.get('suggest') or {}).values():
        v['name'] = namen.get(v.get('key'), '')
    meld += lk.get('messages') or []
    lic = lk.get('licenses') or []
    return {'situation': sit, 'situations': SITUATIES, 'items': regels(sit, lic, bun, tel, abo_lijst()),
            'licenses': [{k: x.get(k) for k in ('key', 'source', 'product', 'productId', 'term', 'short', 'qty', 'used', 'free', 'end', 'serviceId', 'until')} for x in lic],
            'messages': meld}


@api('lic.regelen')
def lic_regelen(c: Ctx, b: dict) -> dict:
    """{ticketId, ticketNumber?, companyId, company, situation, forWho?, note?, items: [{title, state, action}]}: alles in één keer.
    Per onderdeel de uitkomst; een fout bij het ene houdt het andere niet tegen. Daarna één notitie op het ticket."""
    from . import h_autotask as A
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Dit ticket heeft geen klant.')
    items = [x for x in b.get('items') or [] if isinstance(x, dict)]
    if not items:
        raise ApiFout('Vink minstens één onderdeel aan.')
    basis = {'companyId': b['companyId'], 'company': str(b.get('company') or ''), 'companyName': str(b.get('company') or ''),
             'ticketId': b.get('ticketId'), 'ticketNumber': str(b.get('ticketNumber') or ''), 'forWho': str(b.get('forWho') or '').strip()[:120]}
    note = str(b.get('note') or '').strip()[:400]
    uit = []
    for x in items:
        a = x.get('action') or {}
        titel = str(x.get('title') or a.get('product') or '')[:150]
        try:
            if not a:   # vrije licentie: niets bestellen
                uit.append({'title': titel, 'ok': True, 'text': 'Vrij in Microsoft 365: niets besteld.'})
                continue
            if a.get('kind') in ('aanvraag', 'telefonie'):
                r = {**basis, 'qty': int(a.get('qty') or 0), 'note': note,
                     **({'soort': 'telefonie', 'iponeKey': a.get('iponeKey')} if a['kind'] == 'telefonie' else
                        {'product': a.get('product') or titel, **{k: a[k] for k in ('serviceId', 'productId', 'term', 'termLabel', 'subscription') if a.get(k)}})}
                if not r['ticketId']:
                    r.pop('ticketId')
                y = API['lic.aanvragen'](c, r)
                uit.append({'title': titel, 'ok': True, 'text': ('Aangevraagd bij de directie' if r['qty'] > 0 else 'Opzegging doorgegeven aan de directie')
                            + (f". {y['waitError']}" if (y or {}).get('waitError') else '.')})
            elif a.get('kind') == 'upgrade':   # v2.161.8: bestaande licentie upgraden = twee gekoppelde aanvragen (oude eraf, nieuwe erbij)
                van = a.get('from') if isinstance(a.get('from'), dict) else {}
                n = abs(int(a.get('qty') or 0))
                naar, oud = str(a.get('product') or '').strip(), str(van.get('product') or '').strip()
                if not n or not naar or not oud:
                    raise ApiFout('Kies van welke licentie naar welke licentie, en hoeveel.')
                up = {'from': oud, 'to': naar, 'qty': n}
                dienst = ('serviceId', 'productId', 'term', 'termLabel')
                erbij = {**basis, 'qty': n, 'note': note, 'product': naar, 'upgrade': up, **{k: a[k] for k in dienst if a.get(k)}}
                eraf = {**basis, 'qty': -n, 'note': note, 'product': oud, 'upgrade': up, **{k: van[k] for k in dienst if van.get(k)},
                        **({'subscription': van['subscription']} if isinstance(van.get('subscription'), dict) else {})}
                for r in (erbij, eraf):
                    if not r['ticketId']:
                        r.pop('ticketId')
                y = API['lic.aanvragen'](c, erbij)
                try:
                    API['lic.aanvragen'](c, eraf)
                except Exception as e:  # noqa: BLE001 - nooit een halve upgrade laten staan: opnieuw proberen zou dan dubbel bestellen
                    try:
                        API['lic.weg'](c, {'id': y['request']['id']})
                    except Exception as e2:  # noqa: BLE001
                        raise ApiFout(f"alleen {n}x {naar} erbij is aangevraagd, {oud} eraf niet ({str(e)[:80]}). Vraag alleen het opzeggen nog aan") from e2
                    raise ApiFout(f"er is niets aangevraagd ({str(e)[:120]}). Probeer het opnieuw") from e
                uit.append({'title': titel, 'ok': True, 'text': f"Upgrade aangevraagd bij de directie ({n}x {oud} naar {naar})"
                            + (f". {y['waitError']}" if (y or {}).get('waitError') else '.')})
            elif a.get('kind') == 'abo':
                if (a.get('type') or 'abonnement') == 'abonnement':
                    from .h_abonnementen import lijst as abo_lijst
                    if not any(z['key'] == a.get('key') for z in abo_lijst()):
                        raise ApiFout('Dit abonnement bestaat niet (meer); kies het opnieuw.')
                elif not a.get('itemId'):
                    raise ApiFout('Kies het pakket.')
                y = API['abo.wijzig'](c, {**basis, 'kind': a.get('type') or 'abonnement', 'key': a.get('key'), 'itemId': a.get('itemId'), 'qty': int(a.get('qty') or 0)})
                uit.append({'title': titel, 'ok': True, 'text': f"Op het contract: {(y or {}).get('result') or 'gedaan'}."})
            else:
                uit.append({'title': titel, 'ok': False, 'text': 'Onbekend onderdeel.'})
        except Exception as e:  # noqa: BLE001 - per onderdeel melden
            uit.append({'title': titel, 'ok': False, 'text': str(e)[:200]})
    if b.get('ticketId'):
        try:
            at = A._at()
            sit = SITUATIES.get(str(b.get('situation') or ''), 'Licenties en abonnementen')
            tekst = '\n'.join([f"LICENTIES EN ABONNEMENTEN: {sit.upper()}"] + ([f"Voor: {basis['forWho']}"] if basis['forWho'] else [])
                              + [f"- {r['title']}: {r['text'] if r['ok'] else 'NIET GELUKT: ' + r['text']}" for r in uit] + ([f"Opmerking: {note}"] if note else []))
            A._notitie(at, int(b['ticketId']), f'Licenties en abonnementen geregeld: {sit}'[:250], tekst, A._instellingen())
        except Exception as e:  # noqa: BLE001
            log.info('Notitie licentie regelen (ticket %s): %s', b.get('ticketId'), e)
    c.L(f"Licenties en abonnementen geregeld bij {basis['company'] or basis['companyId']}: " + '; '.join(f"{r['title']} ({'ok' if r['ok'] else 'fout'})" for r in uit))
    return {'results': uit, 'ok': sum(1 for r in uit if r['ok']), 'failed': sum(1 for r in uit if not r['ok'])}
