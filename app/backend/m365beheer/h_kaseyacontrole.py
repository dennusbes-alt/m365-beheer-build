"""Management > Contractcontrole (directie): per klant wat op het contract staat naast wat de klant echt gebruikt en wat Kaseya rekent.

Bronnen (alles in een keer op de achtergrond, nooit een aanvraag per klant):
- Autotask: lopende contracten met diensten en pakketten (Service Bundles) en de aantallen van vandaag (ContractServiceUnits /
  ContractServiceBundleUnits). Pakket = bundel Basis / Extra Veilig / Extra Veilig++ (`h_prijzen.BUNDEL`); losse Kaseya-diensten =
  `h_kaseya.LOS`; licenties = diensten die aan Pax8 gekoppeld zijn.
- Werkelijk gebruik: Datto RMM-apparaten per site, actieve Datto EDR-agents, Microsoft-postvaklicenties in Pax8.
- Kaseya-factuur (`h_kaseya.factuur`, ingelezen in Instellingen > Kaseya): gebruikers (Kaseya 365 User) en direct toe te wijzen
  producten per klant; Kaseya 365 Endpoint wordt per klant toegerekend via het aantal Datto RMM-apparaten.

Per klant: omzet per maand (pakket en Kaseya-diensten apart van licenties), Kaseya-kosten, marge, het pakket (uit het contract, anders
een voorstel) en signalen met een voorstel om het aantal op het contract gelijk te zetten (`mg.kc.aanpassen`, `contract_aanpassen`).
Factuurklanten worden op naam aan het Autotask-bedrijf gekoppeld; anders handmatig (`mg.kc.koppel`, gedeeld 'kaseya-klantkoppeling').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_STAND: dict = {'bezig': False, 'at': '', 'fout': '', 'data': None, 'stap': '', 'begin': 0.0}
ZOEK_PAKKET = {'extraPlus': re.compile(r'siem|soc\b|rocketcyber|mdr', re.I), 'extra': re.compile(r'saas alerts|bullphish|graphus|vulscan|dark ?web', re.I)}
_POSTVAK = re.compile(r'business (basic|standard|premium)|office 365 e[135]|microsoft 365 e[35]|microsoft 365 f[13]|exchange online|\bf3\b|\be3\b|\be5\b', re.I)


def _dag(s) -> str:
    return str(s or '')[:10]


def _koppeling() -> dict:
    w = GEDEELD.lees_raw('kaseya-klantkoppeling', 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


# ---------------------------------------------------------------- ophalen (los te vervangen in de testmodus)
def _ophalen() -> dict:
    from . import h_autotask as A
    from .h_contracten import _actief
    from .h_management import _in, alle_bedrijven
    from .h_licentievergelijk import _soort_contract
    at = A._at()
    _STAND['stap'] = 'Lopende contracten ophalen...'
    typ = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    con = {x['id']: x for x in at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                                         ['id', 'companyID', 'contractName', 'isDefaultContract', 'contractType', 'endDate'], 10000, 10000)
           if not x.get('endDate') or _dag(x['endDate']) >= date.today().isoformat()}
    ids, vandaag = sorted(con), date.today().isoformat()
    regels, eenheden = [], {}
    _STAND['stap'] = 'Diensten en pakketten op de contracten ophalen...'
    for i in range(0, len(ids), 200):
        blok = [{'op': 'in', 'field': 'contractID', 'value': ids[i:i + 200]}]
        for ent, veld, soort in (('ContractServices', 'serviceID', 'service'), ('ContractServiceBundles', 'serviceBundleID', 'bundle')):
            # adjustedPrice is niet op te vragen (Autotask: 'Unable to find adjustedPrice')
            for x in at.query(ent, blok, ['id', 'contractID', veld, 'unitPrice'], 20000, 20000):
                regels.append({'contractId': x['contractID'], 'kind': soort, 'itemId': x.get(veld),
                               'price': x.get('adjustedPrice') if x.get('adjustedPrice') is not None else x.get('unitPrice')})
        for ent, veld, s in (('ContractServiceUnits', 'serviceID', 'service'), ('ContractServiceBundleUnits', 'serviceBundleID', 'bundle')):
            try:
                for u in at.query(ent, blok, ['contractID', veld, 'units', 'startDate', 'endDate'], 50000, 50000):
                    if _dag(u.get('startDate')) <= vandaag <= (_dag(u.get('endDate')) or '9999'):
                        k = (u['contractID'], s, u.get(veld))
                        eenheden[k] = eenheden.get(k, 0) + int(u.get('units') or 0)
            except ApiFout as e:
                log.info('Contractcontrole %s: %s', ent, str(e)[:120])
    namen = {('service', x['id']): x.get('name') or '' for x in _in(at, 'Services', {r['itemId'] for r in regels if r['kind'] == 'service'}, ['id', 'name'])}
    namen.update({('bundle', x['id']): x.get('name') or '' for x in _in(at, 'ServiceBundles', {r['itemId'] for r in regels if r['kind'] == 'bundle'}, ['id', 'name'])})
    for r in regels:
        k = con[r['contractId']]
        r.update(companyId=k.get('companyID'), contract=k.get('contractName') or '', contractKind=_soort_contract(typ.get(str(k.get('contractType')), '')),
                 name=namen.get((r['kind'], r['itemId'])) or f"{r['kind']} {r['itemId']}", units=eenheden.get((r['contractId'], r['kind'], r['itemId']), 0))
    bedrijven = {int(k): v for k, v in alle_bedrijven(at).items()}
    _STAND['stap'] = 'Datto RMM, Datto EDR en Pax8 tellen...'
    return {'lines': regels, 'companies': bedrijven, 'rmm': _tel_rmm(), 'edr': _tel_edr(), 'pax8': _tel_pax8()}


def _tel_rmm() -> dict:
    """{'sites': [{name, companyId, devices}]} of {} als Datto RMM niet gekoppeld is."""
    from . import h_rmm
    try:
        if not h_rmm._sleutels():
            return {}
        per_site: dict = {}
        for d in h_rmm._apparaten():
            per_site[d.get('siteUid')] = per_site.get(d.get('siteUid'), 0) + 1
        uit = []
        for uid, s in h_rmm._sites().items():
            at_id = s.get('autotaskCompanyId', s.get('psaCompanyId'))
            uit.append({'name': s.get('name') or '', 'companyId': int(at_id) if str(at_id or '').strip().lstrip('-').isdigit() else None, 'devices': per_site.get(uid, 0)})
        return {'sites': uit}
    except Exception as e:  # noqa: BLE001 - een koppeling die faalt houdt de rest niet tegen
        log.info('Contractcontrole Datto RMM: %s', e)
        return {'error': str(e)[:120]}


def _tel_edr() -> dict:
    from . import h_edr
    try:
        if not h_edr._sleutels():
            return {}
        loc, rmm = h_edr._locaties(), h_edr._rmm_kaart()
        per: dict = {}
        for g in h_edr._agents():
            if g.get('active'):
                n = h_edr._klant(g, rmm.get(h_edr._host(g.get('hostname'))), loc) or ''
                per[n] = per.get(n, 0) + 1
        return {'customers': per}
    except Exception as e:  # noqa: BLE001
        log.info('Contractcontrole Datto EDR: %s', e)
        return {'error': str(e)[:120]}


def _tel_pax8() -> dict:
    from . import h_pax8 as P
    try:
        if not P._sleutels():
            return {}
        namen = {x['id']: x['name'] for x in P._bedrijven()}
        at_bij = {v: int(k) for k, v in (P._koppeling().get('companies') or {}).items() if str(k).lstrip('-').isdigit()}
        per: dict = {}
        for a in P._alle_abonnementen():
            if _POSTVAK.search(a.get('product') or ''):
                x = per.setdefault(a.get('companyId'), {'name': namen.get(a.get('companyId'), ''), 'companyId': at_bij.get(a.get('companyId')), 'mailboxes': 0})
                x['mailboxes'] += int(a.get('qty') or 0)
        return {'customers': list(per.values())}
    except Exception as e:  # noqa: BLE001
        log.info('Contractcontrole Pax8: %s', e)
        return {'error': str(e)[:120]}


# ---------------------------------------------------------------- rekenen
def _koppel_namen(items: list, sleutel: str, kandidaten: dict, vast: dict | None = None) -> dict:
    """{companyId: [items]}: eerst een vaste koppeling of companyId in het item, dan exacte naam, dan een unieke gelijke naam."""
    from .h_rmm import zelfde_naam
    laag = {}
    for cid, n in kandidaten.items():
        laag.setdefault(n.strip().lower(), []).append(cid)
    uit: dict = {}
    for x in items:
        n = str(x.get(sleutel) or '')
        cid = (vast or {}).get(n) if vast else None
        if cid is None and x.get('companyId') is not None:
            cid = x['companyId']
        if cid is None:
            m = laag.get(n.strip().lower()) or [k for k, v in kandidaten.items() if zelfde_naam(n, v)]
            cid = m[0] if len(m) == 1 else None
        if cid is not None:
            uit.setdefault(int(cid), []).append(x)
    return uit


def bereken(d: dict, sam: dict | None) -> dict:
    from .h_kaseya import service_ids
    from .h_pax8 import _koppeling as p8_koppeling
    from .h_prijzen import BUNDEL, BUNDEL_OUD
    bundel_niveau = {v.lower(): k for k, v in BUNDEL.items()}
    for k, oud in BUNDEL_OUD.items():
        for n in oud:
            bundel_niveau[n.lower()] = k
    los = {int(sid): p for sid, p in service_ids().items()}
    try:
        lic = {int(s) for s in p8_koppeling().get('services') or {}}
    except Exception:  # noqa: BLE001
        lic = set()
    namen = d.get('companies') or {}
    per: dict = {}
    for r in d.get('lines') or []:
        if r.get('companyId') is None:
            continue
        if r['kind'] == 'bundle' and r['name'].strip().lower() in bundel_niveau:
            soort = 'pakket'
            r = {**r, 'level': bundel_niveau[r['name'].strip().lower()]}
        elif r['kind'] == 'service' and r['itemId'] in los:
            soort = 'kaseya'
            r = {**r, 'los': los[r['itemId']]['key']}
        elif r['kind'] == 'service' and r['itemId'] in lic:
            soort = 'licentie'
        else:
            soort = 'overig'
        prijs = float(r.get('price') or 0)
        per.setdefault(int(r['companyId']), []).append({**r, 'cat': soort, 'monthly': round(prijs * (r.get('units') or 0), 2)})
    # kandidaten = bedrijven met een lopend contract (+ die met Kaseya-verbruik, hieronder)
    kandidaten = {cid: namen.get(cid, f'Bedrijf {cid}') for cid in per}
    vast = {k: int(v) for k, v in _koppeling().items() if str(v).lstrip('-').isdigit()}
    fact = {}
    los_org = []
    if sam:
        alle = {int(k): v for k, v in namen.items()}
        fact_k = _koppel_namen(sam.get('customers') or [], 'org', alle, vast)
        gekoppeld = {id(x) for l in fact_k.values() for x in l}
        los_org = [x['org'] for x in sam.get('customers') or [] if id(x) not in gekoppeld]
        for cid, l in fact_k.items():
            fact[cid] = {'orgs': [x['org'] for x in l], 'users': sum(x['users'] for x in l), 'endpointUsage': sum(x['endpointUsage'] for x in l),
                         'items': [i for x in l for i in x['items']], 'direct': round(sum(x['direct'] for x in l), 2)}
            kandidaten.setdefault(cid, namen.get(cid, l[0]['org']))
    rmm = _koppel_namen((d.get('rmm') or {}).get('sites') or [], 'name', kandidaten)
    edr = _koppel_namen([{'name': n, 'n': v} for n, v in ((d.get('edr') or {}).get('customers') or {}).items()], 'name', kandidaten)
    p8 = _koppel_namen((d.get('pax8') or {}).get('customers') or [], 'name', kandidaten)
    for cid, l in rmm.items():
        kandidaten.setdefault(cid, namen.get(cid, l[0]['name']))
    u_rate = ((sam or {}).get('user') or {}).get('rate') or 0
    e_rate = ((sam or {}).get('endpoint') or {}).get('rate') or 0
    heeft = {'rmm': bool((d.get('rmm') or {}).get('sites')), 'edr': 'customers' in (d.get('edr') or {}), 'pax8': 'customers' in (d.get('pax8') or {}), 'invoice': bool(sam)}
    klanten, rmm_totaal = [], 0
    for cid, naam in kandidaten.items():
        regels = per.get(cid, [])
        f = fact.get(cid)
        apparaten = sum(x['devices'] for x in rmm[cid]) if heeft['rmm'] and cid in rmm else None   # niet gekoppeld = onbekend, geen 0
        agents = sum(x['n'] for x in edr[cid]) if heeft['edr'] and cid in edr else None
        postvak = sum(x['mailboxes'] for x in p8[cid]) if heeft['pax8'] and cid in p8 else None
        if not regels and not f and not apparaten:
            continue
        rmm_totaal += apparaten or 0
        pakket = [r for r in regels if r['cat'] == 'pakket']
        omzet = round(sum(r['monthly'] for r in regels), 2)
        omzet_k = round(sum(r['monthly'] for r in regels if r['cat'] in ('pakket', 'kaseya')), 2)
        kosten = None
        if sam:
            kosten = round((f['users'] * u_rate + f['direct'] if f else 0) + (apparaten or 0) * e_rate, 2)
        gebruikers_contract = sum(r['units'] for r in pakket)
        signalen = []

        def sig(niveau, tekst, actie=None, waarde=0.0):
            signalen.append({'level': niveau, 'text': tekst, 'action': actie, 'value': round(waarde, 2)})

        def zet_gelijk(rs, doel, bron):
            """Alle regels van hetzelfde product samen naast het aantal uit de bron; het verschil komt op de grootste regel, en geen regel gaat onder 0."""
            rs = sorted(rs, key=lambda r: -int(r['units'] or 0))
            samen = sum(int(r['units'] or 0) for r in rs)
            verschil = int(doel) - samen
            for r in rs:
                if not verschil:
                    return
                prijs = float(r.get('price') or 0)
                deel = verschil if verschil > 0 else -min(-verschil, max(int(r['units'] or 0), 0))
                if not deel:
                    continue
                staat = f"{samen} op het contract" + (f' ({len(rs)} regels samen)' if len(rs) > 1 else '')
                actie = {'contractId': r['contractId'], 'kind': r['kind'], 'itemId': r['itemId'], 'delta': deel, 'name': r['name']}
                if deel > 0:
                    sig('warn', f"{r['name']}: {staat}, {doel} volgens {bron}. Nog niet gefactureerd: +{deel} (€ {deel * prijs:.2f} per maand).", actie, deel * prijs)
                else:
                    sig('info', f"{r['name']}: {staat}, {doel} volgens {bron}. Mogelijk te veel gefactureerd ({deel}), of nog niet uitgerold; controleer het.", actie, deel * prijs)
                verschil -= deel
        # 1. pakket: gebruikers op het contract naast Kaseya (gebruikers) of Pax8 (postvakken)
        if pakket:
            doel, bron = (f['users'], 'de Kaseya-factuur (Kaseya 365 User)') if f and f['users'] else ((postvak, 'Pax8 (postvaklicenties)') if postvak else (None, ''))
            if doel is not None:
                zet_gelijk(pakket, doel, bron)
        # 2. losse Kaseya-diensten naast de koppelingen
        for los_id, aantal, bron, bekend in (('rmm', apparaten, 'Datto RMM', heeft['rmm']), ('edr', agents, 'Datto EDR', heeft['edr']),
                                             ('inky', postvak, 'Pax8 (postvaklicenties)', heeft['pax8'])):
            rs = [r for r in regels if r['cat'] == 'kaseya' and r.get('los') == los_id]
            if rs and aantal is not None:
                zet_gelijk(rs, aantal, bron)
            elif rs and bekend:   # de koppeling werkt, maar deze klant is er niet in gevonden: nooit voorstellen om alles eraf te halen
                sig('info', f"{rs[0]['name']}: {sum(int(r['units'] or 0) for r in rs)} op het contract; deze klant is niet gevonden in {bron}, het aantal is dus onbekend.")
        # 3. Kaseya-verbruik zonder pakket of Kaseya-dienst
        if not pakket and not any(r['cat'] == 'kaseya' for r in regels):
            wat = []
            if f and f['users']:
                wat.append(f"{f['users']} gebruiker(s) bij Kaseya")
            if apparaten:
                wat.append(f'{apparaten} apparaat/apparaten in Datto RMM')
            if wat:
                sig('err', f"Geen pakket of Kaseya-dienst op een contract, maar wel {' en '.join(wat)}" + (f' (Kaseya-kosten ca. € {kosten:.2f} per maand)' if kosten else '') + '.',
                    None, -(kosten or 0))
        # 4. marge
        if kosten is not None and kosten > 0 and omzet_k < kosten and (pakket or any(r['cat'] == 'kaseya' for r in regels)):
            sig('err', f'Kaseya-kosten (€ {kosten:.2f}) hoger dan de omzet van pakket en Kaseya-diensten (€ {omzet_k:.2f}) per maand.', None, omzet_k - kosten)
        # pakket: uit het contract, anders een voorstel uit wat er gebruikt wordt
        niveau = max((r['level'] for r in pakket), key=['none', 'extra', 'extraPlus'].index) if pakket else None
        voorstel = None
        if not pakket and f and f['users']:
            producten = ' '.join(i['item'] for i in f['items'])
            voorstel = next((k for k, rx in ZOEK_PAKKET.items() if rx.search(producten)), 'none')
        elif not pakket and apparaten:
            voorstel = 'none'
        klanten.append({'companyId': cid, 'name': naam, 'package': niveau, 'packageName': BUNDEL.get(niveau or '', ''),
                        'suggested': voorstel, 'suggestedName': BUNDEL.get(voorstel or '', ''),
                        'usersContract': gebruikers_contract if pakket else None, 'usersKaseya': f['users'] if f else None,
                        'mailboxes': postvak, 'devices': apparaten, 'agents': agents,
                        'revenue': omzet, 'revenueKaseya': omzet_k, 'revenueLicenses': round(sum(r['monthly'] for r in regels if r['cat'] == 'licentie'), 2),
                        'cost': kosten, 'margin': round(omzet_k - kosten, 2) if kosten is not None else None,
                        'kaseyaItems': (f or {}).get('items') or [], 'orgs': (f or {}).get('orgs') or [],
                        'lines': [{k: r.get(k) for k in ('contractId', 'contract', 'contractKind', 'kind', 'itemId', 'name', 'units', 'price', 'monthly', 'cat')} for r in regels],
                        'signals': signalen, 'worst': 'err' if any(s['level'] == 'err' for s in signalen) else 'warn' if any(s['level'] == 'warn' for s in signalen) else 'info' if signalen else 'ok',
                        'missed': round(sum(s['value'] for s in signalen if s['level'] == 'warn' and s['value'] > 0), 2)})
    orde = {'err': 0, 'warn': 1, 'info': 2, 'ok': 3}
    klanten.sort(key=lambda k: (orde[k['worst']], -(k['missed'] or 0), k['name'].lower()))
    alg = None
    if sam:
        e_seats = (sam.get('endpoint') or {}).get('seats') or 0
        alg = {'invoice': sam.get('invoice'), 'period': sam.get('period'), 'readAt': sam.get('readAt', ''), 'total': sam.get('total'),
               'internal': sam.get('internal'), 'general': sam.get('general'), 'user': sam.get('user'), 'endpoint': sam.get('endpoint'),
               'devices': rmm_totaal if heeft['rmm'] else None,
               'endpointDiff': (e_seats - rmm_totaal) if heeft['rmm'] and e_seats else None,
               'allocated': round(sum(k['cost'] or 0 for k in klanten), 2), 'unmatched': los_org}
    return {'customers': klanten, 'invoice': alg, 'sources': heeft,
            'totals': {'revenue': round(sum(k['revenue'] for k in klanten), 2), 'revenueKaseya': round(sum(k['revenueKaseya'] for k in klanten), 2),
                       'cost': round(sum(k['cost'] or 0 for k in klanten), 2) if sam else None, 'missed': round(sum(k['missed'] for k in klanten), 2),
                       'signals': sum(1 for k in klanten for s in k['signals'] if s['level'] in ('err', 'warn'))}}


# ---------------------------------------------------------------- achtergrond en acties
def _start() -> None:
    with _lock:
        if _STAND['bezig']:
            return
        _STAND.update(bezig=True, fout='', stap='Starten...', begin=time.time())

    def werk():
        from .clients import achtergrond
        try:
            with achtergrond():
                d = _ophalen()
            _STAND.update(data=d, at=datetime.now().strftime('%d-%m-%Y %H:%M'))
            log.info('Contractcontrole: opgehaald in %.0f s', time.time() - _STAND['begin'])
        except Exception as e:  # noqa: BLE001
            log.info('Contractcontrole: %s', e)
            _STAND['fout'] = str(e)[:300]
        finally:
            _STAND.update(bezig=False, stap='')
    threading.Thread(target=werk, daemon=True, name='contractcontrole').start()


def _eis(c: Ctx) -> None:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('De contractcontrole is voor de directie.')


@api('mg.kc.status')
def mg_kc_status(c: Ctx, b: dict) -> dict:
    """{vers}: stand van de contractcontrole. Haalt op de achtergrond op als er nog niets is (of bij vers)."""
    from .h_kaseya import factuur
    _eis(c)
    if b.get('vers') or (_STAND['data'] is None and not _STAND['fout']):
        _start()
    uit = {'busy': _STAND['bezig'], 'step': _STAND['stap'], 'at': _STAND['at'], 'error': _STAND['fout']}
    if _STAND['data'] is not None:
        uit['result'] = bereken(_STAND['data'], factuur())
    return uit


@api('mg.kc.aanpassen')
def mg_kc_aanpassen(c: Ctx, b: dict) -> dict:
    """{items: [{contractId, kind, itemId, delta}]}: aantallen op contracten aanpassen (vanaf vandaag), daarna opnieuw rekenen."""
    from . import h_autotask as A
    from .h_kaseya import factuur
    from .h_licenties import contract_aanpassen
    from .h_wijzigingen import ticket_context
    _eis(c)
    at = A._at()
    klaar, fouten = [], []
    for x in b.get('items') or []:
        try:
            delta = int(x['delta'])
            with ticket_context(uit=True, source='contractcontrole'):   # gelijkzetten met wat de klant al afneemt: nooit naar Exact/Ready to Invoice
                wat = contract_aanpassen(at, int(x['contractId']), 'bundle' if x.get('kind') == 'bundle' else 'service', int(x['itemId']), delta)
            klaar.append(f"{x.get('name') or 'dienst'} {'+' if delta > 0 else ''}{delta} ({wat})")
            for r in (_STAND['data'] or {}).get('lines') or []:   # direct zichtbaar, zonder alles opnieuw op te halen
                if r['contractId'] == int(x['contractId']) and r['kind'] == x.get('kind') and r['itemId'] == int(x['itemId']):
                    r['units'] = int(r.get('units') or 0) + delta
                    break
        except (ApiFout, KeyError, ValueError, TypeError) as e:
            fouten.append(f"{x.get('name') or 'dienst'}: {str(e)[:150]}")
    if klaar:
        c.L(f"Contractcontrole: {'; '.join(klaar)}.")
    if fouten and not klaar:
        raise ApiFout('; '.join(fouten))
    return {'done': klaar, 'errors': fouten, 'result': bereken(_STAND['data'], factuur()) if _STAND['data'] else None}


@api('mg.kc.koppel')
def mg_kc_koppel(c: Ctx, b: dict) -> dict:
    """{org, companyId|null}: klantnaam op de Kaseya-factuur vast aan een Autotask-bedrijf koppelen (of loskoppelen)."""
    from .h_kaseya import factuur
    _eis(c)
    org = str(b.get('org') or '').strip()
    if not org:
        raise ApiFout('Geen klantnaam.')
    los = b.get('companyId') in (None, '')
    cid = None if los else int(b['companyId'])
    from .h_afwijkingen import muteer
    with _lock:
        muteer('kaseya-klantkoppeling', lambda k: k.pop(org, None) if los else k.update({org: cid}))
    c.L(f"Kaseya-klant {'losgekoppeld' if los else 'gekoppeld'}: {org}.")
    return {'result': bereken(_STAND['data'], factuur()) if _STAND['data'] else None}
