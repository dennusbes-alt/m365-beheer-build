"""Management > Licenties: per klant en per licentie Pax8, Microsoft 365 en Autotask (de app) naast elkaar, met de verschillen.

Bronnen (alles in een keer, nooit een aanvraag per klant naar Autotask of Pax8):
- Pax8: alle lopende abonnementen van alle klanten (`h_pax8._alle_abonnementen`), per product en termijn (maand-maand / maand-jaar / jaar-jaar).
- Microsoft 365: ingekocht en toegewezen per licentie (de klus van het licentieoverzicht, `adm.start`/`adm.status`, per klant via GDAP).
- Autotask (wat de app registreert): eenheden van de aan Pax8 gekoppelde diensten op lopende contracten (ContractServiceUnits van vandaag).
Klanten worden gekoppeld via de Autotask-klantkoppeling (tenant -> bedrijf) en de Pax8-koppeling (`pax8_bedrijf`). Licenties worden
gekoppeld op het Pax8-product; Microsoft-licenties en Autotask-diensten met een andere naam via `h_licnaam` (SKU-code, genormaliseerde naam, handmatige koppeling).

Corrigeren (directie): per licentie en termijn het goede aantal kiezen. Autotask wordt automatisch aangepast (`contract_aanpassen` op het
contract waar de dienst al op staat, anders het standaardcontract; ontbreekt de dienst, dan wordt hij aangemaakt en gekoppeld).
Pax8 doet de directie zelf: de app zet het op de takenlijst 'In Pax8 aanpassen' (gedeeld 'licentie-pax8-taken') met een knop Gedaan.
Microsoft 365 volgt Pax8 vanzelf (Pax8 levert de licenties aan Microsoft).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import date, datetime

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_STAND: dict = {'bezig': False, 'at': '', 'fout': '', 'data': None, 'stap': ''}
TERM_KORT = {'month': 'maand-maand', 'year': 'maand-jaar', 'yearUpfront': 'jaar-jaar', '': 'termijn onbekend'}


def _eis(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie ziet en corrigeert de licentievergelijking.')


def _dag(s) -> str:
    return str(s or '')[:10]


def _soort_contract(label: str) -> str:
    """'full' (Recurring Service: hier mogen licenties op), 'tm' (Time & Materials: Autotask staat er GEEN diensten op), 'other' (vaste prijs, blokuren)."""
    if re.search(r'time|material|t\s*&\s*m|nacalc', label, re.I):
        return 'tm'
    if re.search(r'fixed|vaste\s*prijs|block|blok|retainer|per\s*ticket', label, re.I):
        return 'other'
    return 'full' if re.search(r'recurring|service|dienst|terugkerend', label, re.I) else 'other'


# ---------------------------------------------------------------- ophalen (Pax8 + Autotask), op de achtergrond
def _ophalen() -> dict:
    """Pax8-abonnementen en Autotask-eenheden van alle klanten (los te vervangen in de testmodus)."""
    from . import h_autotask as A
    from . import h_pax8 as P
    from .h_contracten import _actief
    from .h_management import _in, alle_bedrijven
    at = A._at()
    _STAND['stap'] = 'Pax8-abonnementen ophalen...'
    p8_bedrijven = P._bedrijven() if P._sleutels() else []
    p8_abos = P._alle_abonnementen() if P._sleutels() else []
    k = P._koppeling()
    _STAND['stap'] = 'Pax8-prijzen ophalen...'
    prijzen: dict = {}
    inst = k.get('settings') or {}

    def prijs(pid):
        try:
            pr = P.prijzen(str(pid))
            return pid, {t: {'buy': (v or {}).get('buyMonth'), 'sell': P._verkoop(v, inst) if v else None,   # per maand (jaar-jaar omgerekend, voor de maandtotalen)
                             'buyYear': (v or {}).get('buy') if P.per_jaar(t) else None} for t, v in pr.items()}
        except Exception as e:  # noqa: BLE001 - prijzen zijn een aanvulling
            log.info('Pax8-prijs %s: %s', pid, str(e)[:120])
            return pid, {}
    from .clients import Draden
    with Draden(max_workers=4) as ex:
        for pid, pr in ex.map(prijs, sorted({s['productId'] for s in p8_abos if s.get('productId')})):
            prijzen[pid] = pr
    _STAND['stap'] = 'Contracten in Autotask ophalen...'
    diensten = {int(sid): m for sid, m in k['services'].items()}
    # v2.117.1: licentiediensten in Autotask die niet aan een Pax8-product gekoppeld zijn (andere naam): ook meetellen, op naam herkend
    from .h_kaseya import is_pakketonderdeel
    los = {int(x['id']): x.get('name') or '' for x in P._at_diensten(at)
           if int(x['id']) not in diensten and P._licentieachtig(x.get('name') or '') and not is_pakketonderdeel(x.get('name') or '')
           and not re.search(r'kaseya|datto|inky|backup|back-up|pakket|basis|extra veilig|beheer|support|uur|hour', x.get('name') or '', re.I)}
    eenheden: list[dict] = []
    ids = sorted(set(diensten) | set(los))
    vandaag = date.today().isoformat()
    for i in range(0, len(ids), 200):
        for u in at.query('ContractServiceUnits', [{'op': 'in', 'field': 'serviceID', 'value': ids[i:i + 200]}], ['contractID', 'serviceID', 'units', 'startDate', 'endDate'], 20000, 20000):
            if _dag(u.get('startDate')) <= vandaag <= (_dag(u.get('endDate')) or '9999') and int(u.get('units') or 0):
                eenheden.append(u)
    contracten = {x['id']: x for x in _in(at, 'Contracts', {u['contractID'] for u in eenheden}, ['id', 'companyID', 'contractName', 'status', 'isDefaultContract'])}
    actief = str(_actief(at))
    _STAND['stap'] = 'Lopende contracten ophalen...'
    typ = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    lopend = at.query('Contracts', [{'op': 'eq', 'field': 'status', 'value': _actief(at)}], ['id', 'companyID', 'contractName', 'isDefaultContract', 'contractType'], 10000, 10000)
    per_klant: dict = {}
    for x in lopend:
        per_klant.setdefault(x.get('companyID'), []).append({'id': x['id'], 'name': x.get('contractName') or '', 'default': bool(x.get('isDefaultContract')),
                                                             'kind': _soort_contract(typ.get(str(x.get('contractType')), ''))})
    bedrijven = alle_bedrijven(at)
    return {'p8Companies': p8_bedrijven, 'p8Subs': p8_abos, 'services': diensten,
            'looseServices': los,
            'units': [{**u, 'companyId': contracten[u['contractID']]['companyID'], 'contract': contracten[u['contractID']].get('contractName') or ''}
                      for u in eenheden if u['contractID'] in contracten and str(contracten[u['contractID']].get('status')) == actief],
            'atCompanies': {int(k_): v for k_, v in bedrijven.items()}, 'pax8': bool(P._sleutels()), 'contracts': per_klant, 'prices': prijzen}


def _start(c: Ctx, vers: bool) -> None:
    with _lock:
        if _STAND['bezig']:
            return
        _STAND.update(bezig=True, fout='', stap='Starten...')

    def werk():
        from .clients import achtergrond
        begin = time.time()
        try:
            with achtergrond():
                if vers:
                    from . import h_pax8 as P
                    P._CACHE.pop('abo_alle', None)
                    P._CACHE.pop('bedrijven', None)
                d = _ophalen()
            _STAND.update(data=d, at=datetime.now().strftime('%d-%m-%Y %H:%M'))
            log.info('Licentievergelijking: Pax8 en Autotask in %.0f s', time.time() - begin)
        except Exception as e:  # noqa: BLE001
            log.info('Licentievergelijking: %s', e)
            _STAND['fout'] = str(e)[:300]
        finally:
            _STAND.update(bezig=False, stap='')
    threading.Thread(target=werk, daemon=True, name='licentievergelijking').start()
    try:   # Microsoft 365: zelfde klus als het licentieoverzicht (alle klanten via GDAP)
        st = API['adm.status'](c, {})
        if vers or not st.get('klanten'):
            API['adm.start'](c, {})
    except Exception as e:  # noqa: BLE001
        log.info('Licentievergelijking (Microsoft): %s', e)


# ---------------------------------------------------------------- vergelijken
def _taken() -> list:
    w = GEDEELD.lees_raw('licentie-pax8-taken', 30)
    try:
        return json.loads(w) if w else []
    except ValueError:
        return []


def _deel(a: dict, u: dict) -> None:
    """Eenheden per (contract, dienst) bijhouden: staat een licentie op meer dan een contract of dienst, dan moet verlagen per deel
    (anders weigert Autotask: 'would result in a negative Service quantity')."""
    sleutel = f"{u['contractID']}:{u['serviceID']}"
    d = a.setdefault('parts', {}).setdefault(sleutel, {'contractId': u['contractID'], 'serviceId': u['serviceID'], 'qty': 0, 'contract': u.get('contract') or ''})
    d['qty'] += int(u['units'] or 0)


def _vergelijk(c: Ctx) -> list[dict]:
    from . import h_autotask as A
    from .h_rmm import zelfde_naam
    d = _STAND['data'] or {}
    ms = {k['id']: k for k in (API['adm.status'](c, {}).get('klanten') or [])}
    tenant_bij = {}   # Autotask-bedrijf -> tenant (klantkoppeling)
    for tid, kk in A._klanten().items():
        if kk.get('companyId') not in (None, ''):
            tenant_bij[int(kk['companyId'])] = tid
    at_namen = d.get('atCompanies') or {}
    p8_namen = {x['id']: x['name'] for x in d.get('p8Companies') or []}
    from . import h_pax8 as P
    p8_koppel = P._koppeling()['companies']
    from . import h_licnaam as LN
    klanten: dict = {}

    def klant(cid: int) -> dict:
        if cid not in klanten:
            naam = at_namen.get(cid) or ''
            tid = tenant_bij.get(cid)
            if not tid and naam:   # geen klantkoppeling: Microsoft-klant met dezelfde naam (uniek)
                kand = [k for k in ms.values() if zelfde_naam(naam, k.get('name') or '')]
                tid = kand[0]['id'] if len(kand) == 1 else None
            klanten[cid] = {'id': cid, 'name': naam or f'Bedrijf {cid}', 'tenantId': tid, 'pax8Id': None, 'products': {}}
        return klanten[cid]
    # Pax8-bedrijf -> Autotask-bedrijf (koppeling, externalId, dezelfde naam)
    p8_naar_at = {str(v): int(k_) for k_, v in p8_koppel.items()}
    for x in d.get('p8Companies') or []:
        if x['id'] in p8_naar_at:
            continue
        if str(x.get('externalId') or '').isdigit() and int(x['externalId']) in at_namen:
            p8_naar_at[x['id']] = int(x['externalId'])
            continue
        kand = [i for i, n in at_namen.items() if zelfde_naam(n, x['name'])]
        if len(kand) == 1:
            p8_naar_at[x['id']] = kand[0]

    def product(k: dict, key: str, naam: str) -> dict:
        return k['products'].setdefault(key, {'key': key, 'name': naam, 'pax8': {}, 'pax8Total': 0, 'at': {}, 'atTotal': 0, 'ms': None})
    zonder_klant = []
    for s in d.get('p8Subs') or []:
        cid = p8_naar_at.get(s.get('companyId'))
        if cid is None:
            zonder_klant.append(p8_namen.get(s.get('companyId'), s.get('companyId')))
            continue
        k = klant(cid)
        k['pax8Id'] = s.get('companyId')
        p = product(k, f"p:{s['productId']}", re.sub(r'\s*\((?:nce|new commerce)[^)]*\)', '', re.sub(r'\s*\[[^\]]*\]', '', s['product']), flags=re.I).strip())
        t = s.get('term') or ''
        p['pax8Total'] += int(s['qty'] or 0)
        if P.termijn_soort(t) != 'gewoon':   # proef, eenmalig en 2-/3-jarig: wel tonen, nooit gelijkzetten op het contract
            p.setdefault('anders', {})[t] = p.setdefault('anders', {}).get(t, 0) + int(s['qty'] or 0)
            continue
        p['pax8'][t] = p['pax8'].get(t, 0) + int(s['qty'] or 0)
    los_units: dict = {}
    for u in d.get('units') or []:
        m = (d.get('services') or {}).get(u['serviceID']) or {}
        if not m:
            if u['serviceID'] in (d.get('looseServices') or {}):
                los_units.setdefault(int(u['companyId']), []).append(u)
            continue
        k = klant(int(u['companyId']))
        p = product(k, f"p:{m['productId']}", m.get('productName') or '')
        t = m.get('term') or ''
        a = p['at'].setdefault(t, {'qty': 0, 'serviceId': u['serviceID'], 'contractId': u['contractID'], 'contract': u.get('contract') or ''})
        a['qty'] += int(u['units'] or 0)
        _deel(a, u)
        p['atTotal'] += int(u['units'] or 0)
    # Autotask-diensten met een andere naam dan het Pax8-product: per klant op naam koppelen (handmatige koppeling gaat voor)
    hand = LN.handmatig()
    for cid, lijst in los_units.items():
        k = klant(cid)
        namen = d.get('looseServices') or {}
        doelen = [{'id': p['key'], 'key': LN.sleutel(p['name'])} for p in k['products'].values() if p['key'].startswith('p:')]
        bronnen = [{'id': sid, 'key': LN.sleutel(namen[sid]), 'hand': 'n:' + LN.sleutel(namen[sid])} for sid in {u['serviceID'] for u in lijst}]
        paar = LN.koppel(bronnen, doelen, {b: f'p:{v_}' for b, v_ in hand.items()})
        for u in lijst:
            naam = namen[u['serviceID']]
            pk = paar.get(u['serviceID'])
            p = k['products'][pk] if pk else product(k, f"at:{LN.sleutel(naam) or u['serviceID']}", re.sub(r'\s*\((maand-maand|maand-jaar|jaar-jaar)\)\s*$', '', naam))
            if not pk:
                p['hand'] = 'n:' + LN.sleutel(naam)
            t = P._term_uit_naam(naam) or (next(iter(p['pax8'])) if len(p['pax8']) == 1 else '')
            a = p['at'].setdefault(t, {'qty': 0, 'serviceId': u['serviceID'], 'contractId': u['contractID'], 'contract': u.get('contract') or '', 'service': naam})
            a['qty'] += int(u['units'] or 0)
            _deel(a, u)
            p['atTotal'] += int(u['units'] or 0)
            p.setdefault('atNames', set()).add(naam)
    # Microsoft 365 per klant: ingekochte (betaalde) licenties, gekoppeld op de naam aan het Pax8-product
    al_tenant = {k['tenantId'] for k in klanten.values()} | {tid for cid, tid in tenant_bij.items() if cid in klanten}
    for tid, m in ms.items():   # Microsoft-klanten die (nog) niet in Pax8 of Autotask voorkomen: ook tonen (bedrijf via koppeling of unieke naam)
        if tid in al_tenant or m.get('own'):
            continue
        cid = next((c_ for c_, t_ in tenant_bij.items() if t_ == tid), None)
        if cid is None:
            kand = [i for i, n in at_namen.items() if zelfde_naam(n, m.get('name') or '')]
            cid = kand[0] if len(kand) == 1 else None
        if cid is not None:
            klant(cid)['tenantId'] = tid
    for k in list(klanten.values()):
        m = ms.get(k['tenantId']) if k['tenantId'] else None
        k['msState'] = 'geen' if not k['tenantId'] else 'laden' if not m or m.get('loading') else 'fout' if not m.get('ok') else 'ok'
        k['msError'] = (m or {}).get('error') or ''
        if k['msState'] != 'ok':
            continue
        skus = [s for s in m.get('skus') or [] if s.get('paid') and (s.get('bought') or s.get('assigned'))]
        doelen = [{'id': p['key'], 'key': LN.sleutel(p['name'])} for p in k['products'].values()]
        bronnen = [{'id': s['sku'], 'key': LN.ms_sleutel(s.get('part'), s['name']), 'hand': 'ms:' + str(s.get('part') or '').upper()} for s in skus]
        paar = LN.koppel(bronnen, doelen, {b: f'p:{v_}' for b, v_ in LN.handmatig().items()})
        for s in skus:
            key = paar.get(s['sku']) or f"ms:{s['sku']}"
            p = product(k, key, s['name'])
            if key.startswith('ms:'):
                p['hand'] = 'ms:' + str(s.get('part') or '').upper()
            else:
                p.setdefault('msNames', set()).add(s['name'])
            o = p['ms'] or {}
            wie = [{'name': u.get('name') or u.get('upn') or '', 'upn': u.get('upn') or '', 'use': u.get('use'), 'days': u.get('days')}
                   for u in s.get('users') or [] if u.get('use') in ('uit', 'ongebruikt')]
            p['ms'] = {'bought': o.get('bought', 0) + int(s['bought']), 'assigned': o.get('assigned', 0) + int(s['assigned']),
                       'free': o.get('free', 0) + int(s['free']), 'name': s['name'], 'disabled': o.get('disabled', 0) + int(s.get('uit') or 0),
                       'unused': o.get('unused', 0) + int(s.get('ongebruikt') or 0), 'inactive': o.get('inactive', 0) + int(s.get('inactief') or 0),
                       'active': o.get('active', 0) + int(s.get('actief') or 0) + int(s.get('nieuw') or 0),
                       'renew': min([x for x in (o.get('renew'), str(s.get('renew') or '')[:10]) if x], default=''),
                       'trial': o.get('trial') or bool(s.get('trial')), 'warning': o.get('warning') or s.get('status') in ('Warning', 'Suspended', 'LockedOut'),
                       'who': (o.get('who') or []) + wie}
    # verschillen per licentie
    open_taken = {(t['companyId'], t['key'], t.get('term') or ''): t for t in _taken() if not t.get('done')}
    uit = []
    for k in klanten.values():
        rijen = []
        for p in k['products'].values():
            terms = sorted(set(p['pax8']) | set(p['at']), key=lambda t: list(TERM_KORT).index(t) if t in TERM_KORT else 9)
            regels = [{'term': t, 'short': TERM_KORT.get(t, t), 'pax8': p['pax8'].get(t, 0), 'at': (p['at'].get(t) or {}).get('qty', 0),
                       'serviceId': (p['at'].get(t) or {}).get('serviceId'), 'contractId': (p['at'].get(t) or {}).get('contractId'),
                       'parts': list(((p['at'].get(t) or {}).get('parts') or {}).values()),
                       'contract': (p['at'].get(t) or {}).get('contract') or '', 'pax8Task': open_taken.get((k['id'], p['key'], t))} for t in terms]
            verschil = []
            lang = any(P.termijn_soort(t) == 'lang' for t in p.get('anders') or {})
            for r in regels:
                if r['pax8'] != r['at']:
                    verschil.append({'kind': 'pax8-at', 'text': f"{r['short']}: Pax8 {r['pax8']}, Autotask {r['at']}"})
                    if lang:   # de regel kan bij het meerjarige contract horen: de app weet dat niet, dus nooit vanzelf aanpassen
                        r['manual'] = True
            for t, n in (p.get('anders') or {}).items():
                verschil.append({'kind': 'zelf', 'text': f"{P.termijn_naam(t)}: {n} in Pax8; controleer het contract zelf, de app past dit niet aan"} if P.termijn_soort(t) == 'lang'
                                else {'kind': 'anders', 'text': f"{P.termijn_naam(t)}: {n} in Pax8, hoort niet op het contract"})
            if p['ms'] is not None and p['key'].startswith('p:') and p['ms']['bought'] != p['pax8Total']:
                verschil.append({'kind': 'pax8-ms', 'text': f"Microsoft {p['ms']['bought']} ingekocht, Pax8 {p['pax8Total']}"})
            if p['ms'] is not None and p['key'].startswith('ms:'):
                verschil.append({'kind': 'alleen-ms', 'text': f"Alleen in Microsoft ({p['ms']['bought']}): niet via Pax8 en niet in Autotask"})
            if p['key'].startswith('at:'):
                verschil.append({'kind': 'alleen-at', 'text': f"Alleen in Autotask ({p['atTotal']}): geen Pax8-product met deze naam gevonden"
                                 + (f", wel in Microsoft ({p['ms']['bought']})" if p['ms'] else '')})
            if p['ms'] and p['ms']['assigned'] > p['ms']['bought']:
                verschil.append({'kind': 'tekort', 'text': f"{p['ms']['assigned'] - p['ms']['bought']} meer toegewezen dan ingekocht"})
            if p['ms'] and p['ms']['free'] > 0:
                verschil.append({'kind': 'vrij', 'text': f"{p['ms']['free']} vrij in Microsoft (niet toegewezen)"})
            pr = (d.get('prices') or {}).get(p['key'][2:]) or {}
            kost = round(sum(n * float((pr.get(t) or {}).get('buy') or 0) for t, n in p['pax8'].items()), 2)
            verkoop = round(sum(n * float((pr.get(t) or {}).get('sell') or 0) for t, n in p['pax8'].items()), 2)
            kost_jaar = round(sum(n * float((pr.get(t) or {}).get('buyYear') or 0) for t, n in p['pax8'].items() if t == 'yearUpfront'), 2)   # jaar-jaar: per jaar vooraf
            ms_ = p['ms'] or {}
            # betaald in Pax8, maar niet (echt) gebruikt in Microsoft: vrij + uitgeschakelde gebruikers + 90 dagen niet aangemeld
            verspild = min(p['pax8Total'], int(ms_.get('free', 0)) + int(ms_.get('disabled', 0)) + int(ms_.get('unused', 0))) if ms_ and p['pax8Total'] else 0
            per_stuk = kost / p['pax8Total'] if p['pax8Total'] else 0
            if verspild:
                verschil.append({'kind': 'ongebruikt', 'text': f"{verspild} betaald in Pax8 maar niet gebruikt ({ms_.get('free', 0)} vrij, {ms_.get('disabled', 0)} uitgeschakeld, "
                                                                  f"{ms_.get('unused', 0)} > 90 dagen niet aangemeld)" + (f", € {verspild * per_stuk:.2f} p/m" if per_stuk else '')})
            vandaag = date.today()
            verlengt = ms_.get('renew') or ''
            dagen = (date.fromisoformat(verlengt) - vandaag).days if verlengt else None
            jaar = any(t_ in ('year', 'yearUpfront') for t_ in p['pax8'])
            if dagen is not None and 0 <= dagen <= 45 and jaar:
                verschil.append({'kind': 'verlenging', 'text': f"Jaarlicentie verlengt over {dagen} dag(en) ({'-'.join(reversed(verlengt.split('-')))}): nu nog aanpassen"})
            if ms_.get('trial'):
                verschil.append({'kind': 'proef', 'text': 'Proefabonnement in Microsoft'})
            if ms_.get('warning'):
                verschil.append({'kind': 'waarschuwing', 'text': 'Microsoft meldt een waarschuwing of blokkade op dit abonnement (betaling/verlenging)'})
            echt = [v for v in verschil if v['kind'] not in ('vrij', 'ongebruikt', 'verlenging', 'proef', 'anders')]
            namen = sorted(n for n in (p.get('msNames') or set()) | (p.get('atNames') or set()) if LN.sleutel(n) != LN.sleutel(p['name']))
            rijen.append({**{x: p[x] for x in ('key', 'name', 'pax8Total', 'atTotal', 'ms')}, 'terms': regels, 'issues': verschil, 'ok': not echt,
                          'hand': p.get('hand'), 'otherNames': namen,
                          'pax8Product': p['key'][2:] if p['key'].startswith('p:') else None, 'cost': kost, 'sell': verkoop, 'waste': verspild,
                          'wasteCost': round(verspild * per_stuk, 2), 'renewDays': dagen if jaar else None, 'renew': verlengt, 'costYear': kost_jaar})
        rijen.sort(key=lambda r: (r['ok'], r['name'].lower()))
        if not rijen:
            continue
        cons = (d.get('contracts') or {}).get(k['id']) or []
        rec = [x for x in cons if x['kind'] == 'full']
        op = {t_['contractId'] for r in rijen for t_ in r['terms'] if t_.get('contractId')}
        voorstel = next((x['id'] for x in rec if x['id'] in op), None) or next((x['id'] for x in rec if x['default']), None) \
            or (rec[0]['id'] if len(rec) == 1 else None)
        uit.append({**{x: k[x] for x in ('id', 'name', 'tenantId', 'pax8Id')}, 'pax8Name': p8_namen.get(k['pax8Id'], ''),
                    'pax8Products': [{'id': r['pax8Product'], 'name': r['name']} for r in rijen if r['pax8Product']],
                    'contracts': cons, 'contractProposal': voorstel, 'hasTm': any(x['kind'] == 'tm' for x in cons), 'msState': k.get('msState', 'geen'),
                    'msError': k.get('msError', ''), 'products': rijen, 'issues': sum(1 for r in rijen if not r['ok']),
                    'atDiff': sum(1 for r in rijen for t in r['terms'] if t['pax8'] != t['at'] and not t.get('manual')), 'pax8Diff': sum(1 for r in rijen for i in r['issues'] if i['kind'] == 'pax8-ms'),
                    'onlyMs': sum(1 for r in rijen for i in r['issues'] if i['kind'] == 'alleen-ms'),
                    'onlyAt': sum(1 for r in rijen for i in r['issues'] if i['kind'] == 'alleen-at'),
                    'shortage': sum(max(0, (r['ms'] or {}).get('assigned', 0) - (r['ms'] or {}).get('bought', 0)) for r in rijen),
                    'waste': sum(r['waste'] for r in rijen), 'wasteCost': round(sum(r['wasteCost'] for r in rijen), 2),
                    'cost': round(sum(r['cost'] for r in rijen), 2), 'sell': round(sum(r['sell'] for r in rijen), 2),
                    'pax8Licenses': sum(r['pax8Total'] for r in rijen), 'msAssigned': sum((r['ms'] or {}).get('assigned', 0) for r in rijen),
                    'msBought': sum((r['ms'] or {}).get('bought', 0) for r in rijen),
                    'renewSoon': min([r['renewDays'] for r in rijen if r['renewDays'] is not None and 0 <= r['renewDays'] <= 45], default=None),
                    'needsContract': bool(voorstel is None and any(t['pax8'] != t['at'] and not t['contractId'] and not t.get('manual') for r in rijen for t in r['terms']))})
    uit.sort(key=lambda k: (not k['issues'], k['name'].lower()))
    _STAND['zonderKlant'] = sorted({str(x) for x in zonder_klant})
    return uit


@api('mg.lic.vergelijk')
def mg_lic_vergelijk(c: Ctx, b: dict) -> dict:
    """{fresh?}: de vergelijking (start het ophalen als het nog niet is gebeurd). Vult zich terwijl Microsoft per klant binnenkomt."""
    _zet_auth(c)
    _eis(c)
    if b.get('fresh') or (_STAND['data'] is None and not _STAND['bezig']):
        _start(c, bool(b.get('fresh')))
    ms = API['adm.status'](c, {})
    klanten = _vergelijk(c) if _STAND['data'] else []
    return {'busy': _STAND['bezig'], 'step': _STAND['stap'], 'error': _STAND['fout'], 'at': _STAND['at'], 'customers': klanten,
            'pax8': (_STAND['data'] or {}).get('pax8', True), 'unmatchedPax8': _STAND.get('zonderKlant', []),
            'microsoft': {'busy': ms.get('bezig'), 'done': ms.get('klaar'), 'total': ms.get('totaal')},
            'tasks': [t for t in _taken() if not t.get('done')][:200],
            'totals': {'customers': len(klanten), 'withIssues': sum(1 for k in klanten if k['issues']), 'atDiff': sum(k['atDiff'] for k in klanten),
                       'pax8Diff': sum(k['pax8Diff'] for k in klanten), 'pax8': sum(p['pax8Total'] for k in klanten for p in k['products']),
                       'at': sum(p['atTotal'] for k in klanten for p in k['products']),
                       'ms': sum((p['ms'] or {}).get('bought', 0) for k in klanten for p in k['products']),
                       'msPax8': sum((p['ms'] or {}).get('bought', 0) for k in klanten for p in k['products'] if p['pax8Product']),
                       'msAssigned': sum(k['msAssigned'] for k in klanten),
                       'onlyMs': sum(1 for k in klanten if k['onlyMs']), 'onlyMsLicenses': sum((p['ms'] or {}).get('bought', 0) for k in klanten for p in k['products'] if p['key'].startswith('ms:')),
                       'onlyAt': sum(1 for k in klanten if k['onlyAt']), 'onlyAtLicenses': sum(p['atTotal'] for k in klanten for p in k['products'] if p['key'].startswith('at:')),
                       'shortage': sum(k['shortage'] for k in klanten), 'shortageCustomers': sum(1 for k in klanten if k['shortage']),
                       'waste': sum(k['waste'] for k in klanten), 'wasteCost': round(sum(k['wasteCost'] for k in klanten), 2), 'wasteCustomers': sum(1 for k in klanten if k['waste']),
                       'needsContract': sum(1 for k in klanten if k['needsContract']), 'renewSoon': sum(1 for k in klanten if k['renewSoon'] is not None),
                       'msError': sum(1 for k in klanten if k['msState'] == 'fout'), 'noMs': sum(1 for k in klanten if k['msState'] == 'geen'),
                       'cost': round(sum(k['cost'] for k in klanten), 2), 'sell': round(sum(k['sell'] for k in klanten), 2),
                       'atCustomers': sum(1 for k in klanten if k['atDiff'])}}


# ---------------------------------------------------------------- corrigeren
def _doelcontract(at, company: int, klant: str, keuze: dict | None, regels: list) -> int:
    """Het Recurring Service-contract waar de licenties op komen, volgens de keuze van de directie:
    - {'mode': 'contract', 'id'}: een bestaand contract. Is het Time & Materials, dan op 'Diensten - klant' ernaast (Autotask staat geen
      diensten op T&M toe: 'Unable to create a ContractService with a contractID that is not of type Recurring Service').
    - {'mode': 'tm'}: klant is uurtje factuurtje: Time & Materials-contract (bestaand of nieuw, met de tarieven) + de licenties op het
      Recurring Service-contract 'Diensten - klant' ernaast (bestaand of nieuw).
    - {'mode': 'full'}: het Full Service-contract ontbrak of stond niet goed: nieuw 'Full Service - klant' (standaardcontract) en de licenties daarop.
    Geen keuze: het enige of standaard Recurring Service-contract; anders een melding dat de directie moet kiezen."""
    from .h_contracten import _actief, _post_kind, buiten_uren_codes, enig_standaard
    from .h_prijzen import _contract, diensten_contract, tm_contract
    from datetime import timezone
    typ = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                 ['id', 'contractName', 'isDefaultContract', 'contractType'], 50)
    for x in r:
        x['kind'] = _soort_contract(typ.get(str(x.get('contractType')), ''))
    mode = (keuze or {}).get('mode')
    if mode == 'contract':
        x = next((y for y in r if str(y['id']) == str(keuze.get('id'))), None)
        if not x:
            raise ApiFout('Het gekozen contract loopt niet (meer). Ververs het overzicht.')
        if x['kind'] == 'tm':
            cid = diensten_contract(at, company, klant)
            regels.append(f"licenties op 'Diensten - {klant}' naast Time & Materials")
            return cid
        if x['kind'] != 'full':
            raise ApiFout(f"'{x.get('contractName')}' is geen Recurring Service-contract (vaste prijs of blokuren): daar horen geen licenties op.")
        return x['id']
    if mode == 'tm':
        if not any(y['kind'] == 'tm' for y in r):
            tm_contract(at, company, klant, standaard=not any(y.get('isDefaultContract') for y in r))
            regels.append(f"Time & Materials-contract aangemaakt voor {klant}")
        cid = diensten_contract(at, company, klant)
        regels.append(f"licenties op 'Diensten - {klant}' (losse licenties naast Time & Materials)")
        return cid
    if mode == 'full':
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        naam = f'Full Service - {klant}'.strip(' -')
        if any(y.get('contractName') == naam for y in r):
            naam = f"{naam} (vanaf {datetime.now():%d-%m-%Y})"
        cid = _contract(at, company, naam, 'full', start, 12, True, 0, 'Full Service-contract (aangemaakt vanuit Management > Licenties). Licenties en diensten via de app.')
        for code in buiten_uren_codes(at):
            try:
                _post_kind(at, 'Contracts', cid, 'ExclusionBillingCodes', 'ContractExclusionBillingCodes', {'contractID': cid, 'billingCodeID': code['id']})
            except ApiFout as e:
                log.info('Uitsluiting %s: %s', code['name'], e)
        enig_standaard(at, company, cid)
        regels.append(f"contract '{naam}' aangemaakt (standaardcontract)")
        return cid
    rec = [y for y in r if y['kind'] == 'full']
    rec.sort(key=lambda y: not y.get('isDefaultContract'))
    if len(rec) == 1 or (rec and rec[0].get('isDefaultContract')):
        return rec[0]['id']
    raise ApiFout('kies eerst waar de licenties in Autotask komen (uurtje factuurtje met losse licenties, of Full Service-contract aanmaken)')


@api('mg.lic.naam')
def mg_lic_naam(c: Ctx, b: dict) -> dict:
    """Directie: een licentie uit Microsoft of Autotask met een andere naam vast koppelen aan een Pax8-product (voor alle klanten).
    {source: 'ms:<SKU-code>' | 'n:<naamsleutel>', productId (leeg = koppeling weghalen)}"""
    from . import h_licnaam as LN
    _eis(c)
    _zet_auth(c)
    bron = str(b.get('source') or '')
    if not re.match(r'^(ms|n):.+', bron):
        raise ApiFout('Onbekende licentie.')
    LN.handmatig_zet(bron, str(b.get('productId') or '') or None)
    c.L(f"Licentienaam {bron[3:] if bron.startswith('ms:') else bron[2:]} {'gekoppeld aan Pax8-product' if b.get('productId') else 'losgekoppeld'}")
    return {'ok': True}


@api('mg.lic.corrigeer')
def mg_lic_corrigeer(c: Ctx, b: dict) -> dict:
    """{companyId, company, contract?: {mode: contract|tm|full, id?}, items: [{key, name, pax8Product, term, target, at, pax8, serviceId?, contractId?}]}
    (directie). Autotask wordt gelijk gezet aan target (automatisch); wijkt Pax8 af van target, dan komt er een taak 'In Pax8 aanpassen'."""
    from . import h_autotask as A
    from . import h_pax8 as P
    from .h_licenties import contract_aanpassen
    from .h_wijzigingen import ticket_context
    _zet_auth(c)
    _eis(c)
    at = A._at()
    company = int(b['companyId'])
    klantnaam = str(b.get('company') or '')
    regels, fouten, taken, contractregels = [], [], [], []
    doel = None
    eigen_run = '_run' not in b
    run = b.get('_run') if not eigen_run else _nieuwe_run(A._ik(at).get('name') or '', 'Licentievergelijking: ' + klantnaam)
    mislukt: set = set()   # licenties (key) waarbij verlagen niet lukte: dan ook niets toevoegen (anders dubbel op het contract)
    items = [x for x in b.get('items') or [] if isinstance(x, dict)]
    if _STAND['data'] and any('parts' not in x and _int(x.get('target'), 0) < _int(x.get('at')) for x in items):
        try:   # vanuit het scherm: de verdeling over contracten/diensten uit de vergelijking halen
            k = next((k for k in _vergelijk(c) if k['id'] == company), None) or {}
            delen = {(p['key'], t['term']): t.get('parts') or [] for p in k.get('products') or [] for t in p['terms']}
            for x in items:
                x.setdefault('parts', delen.get((x.get('key'), x.get('term') or ''), []))
        except Exception as e:  # noqa: BLE001 - dan het ene contract uit het scherm
            log.info('Licentievergelijking: verdeling over contracten: %s', e)
    # eerst verlagen, dan verhogen: lukt verlagen niet (bijv. andere termijn), dan wordt dezelfde licentie NIET elders toegevoegd
    items.sort(key=lambda x: _int(x.get('target'), 0) - _int(x.get('at'), 0))
    for x in items:
        try:
            target = int(x['target'])
        except (TypeError, ValueError, KeyError):
            continue
        if target < 0:
            continue
        delta = target - int(x.get('at') or 0)
        term = x.get('term') or ''
        naam = f"{x.get('name') or ''} ({TERM_KORT.get(term) or P.termijn_naam(term)})"
        if term and P.termijn_soort(term) != 'gewoon':
            fouten.append(f'{naam}: niet aangepast, deze termijn zet de app niet op een contract; controleer het zelf')
            continue
        if eigen_run and x.get('pax8Product') and _int(x.get('pax8')) != target:   # per licentie, niet alleen voor de laatste
            taken.append({'id': uuid.uuid4().hex[:10], 'companyId': company, 'company': klantnaam, 'key': x.get('key'), 'name': x.get('name') or '', 'term': term,
                          'short': TERM_KORT.get(term, ''), 'from': _int(x.get('pax8')), 'to': target, 'by': A._ik(at)['name'],
                          'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'done': False})
        if delta > 0 and x.get('key') in mislukt:
            fouten.append(f"{naam}: niet toegevoegd, want het verlagen van dezelfde licentie (andere termijn of contract) lukte niet; anders staat hij dubbel op het contract")
            delta = 0
        if delta:
            try:
                # Gelijkzetten is een historische correctie: wat de klant afneemt staat al in Exact. Dus NOOIT een abonnementswijziging
                # voor Exact en nooit een Ready to Invoice-ticket (eis Justdata, zelfde als de beginstand).
                with ticket_context(uit=True, source='licentievergelijking'):
                    if delta < 0:
                        wijzig = _verlagen(at, x, -delta)
                    else:
                        sid = x.get('serviceId')
                        if not sid:   # dienst voor dit product en deze termijn: gekoppeld, anders aanmaken
                            k = P._koppeling()
                            sid = next((int(s) for s, m in k['services'].items() if m.get('productId') == x.get('pax8Product') and m.get('term') == term), None)
                            if not sid:
                                if not x.get('pax8Product'):
                                    raise ApiFout('geen Pax8-product: kan geen Autotask-dienst kiezen')
                                sid = P.dienst_aanmaken(at, str(x['pax8Product']), str(x.get('name') or ''), term)['id']
                        if x.get('contractId'):   # staat al op een contract: daar het aantal aanpassen
                            kid = x['contractId']
                        else:
                            if doel is None:
                                doel = _doelcontract(at, company, klantnaam, b.get('contract'), contractregels)
                            kid = doel
                        contract_aanpassen(at, int(kid), 'service', int(sid), delta)
                        wijzig = [(int(kid), int(sid), delta)]
                for kid, sid, d_ in wijzig:
                    run['changes'].append({'id': uuid.uuid4().hex[:8], 'companyId': company, 'company': klantnaam, 'contractId': kid, 'serviceId': sid,
                                           'name': naam, 'delta': d_, 'undone': False})
                regels.append(f"{naam}: Autotask {int(x.get('at') or 0)} -> {target}")
            except ApiFout as e:
                if delta < 0:
                    mislukt.add(x.get('key'))
                fouten.append(f"{naam}: {str(e)[:160]}")
    from .h_afwijkingen import muteer
    if eigen_run and not _bewaar_run(run):   # de contracten zijn al aangepast: melden, niet als fout (anders wordt het nog een keer gedaan)
        fouten.append('de correctie is uitgevoerd maar niet vastgelegd: terugdraaien via de app kan voor deze keer niet')
    if taken:
        def erbij(lijst):
            open_ = {(t['companyId'], t['key'], t['term']): t for t in lijst if not t.get('done')}
            for t in taken:   # zelfde licentie al op de lijst: bijwerken
                if (t['companyId'], t['key'], t['term']) in open_:
                    open_[(t['companyId'], t['key'], t['term'])].update(to=t['to'], by=t['by'], at=t['at'])
                else:
                    lijst.append(t)
            grens = datetime.now().timestamp() - 120 * 86400
            lijst[:] = [t for t in lijst if not t.get('done') or (t.get('doneTs') or 0) > grens]
        try:
            with _lock:
                muteer('licentie-pax8-taken', erbij, list)
        except ApiFout as e:
            log.info('Pax8-taken vastleggen: %s', str(e)[:160])
            fouten.append(f"niet op de takenlijst gekomen, doe dit zelf in Pax8: {', '.join(t['name'] + ' ' + t['short'] + ' naar ' + str(t['to']) for t in taken)}")
    if regels:   # vers ophalen bij de volgende vergelijking (Autotask is veranderd)
        _STAND['data'] = None
        P._CACHE.clear()
    c.L(f"Licenties {klantnaam} gecorrigeerd: " + ('; '.join(contractregels + regels) if regels else 'Autotask klopte al') + (f"; {len(taken)} taak/taken voor Pax8" if taken else '')
        + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'autotask': regels, 'contract': contractregels, 'pax8Tasks': len(taken), 'errors': fouten, 'runId': run['id']}


def _int(v, standaard: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return standaard


def _verlagen(at, x: dict, n: int) -> list[tuple]:
    """n eenheden eraf, verdeeld over de contracten/diensten waar deze licentie op staat (grootste eerst). Geeft [(contract, dienst, -m)].
    Lukt een deel niet, dan worden de al gedane delen teruggezet: alles of niets."""
    from .h_licenties import contract_aanpassen
    delen = [d for d in (x.get('parts') or []) if _int(d.get('qty')) > 0]
    if not delen and x.get('contractId') and x.get('serviceId'):
        delen = [{'contractId': x['contractId'], 'serviceId': x['serviceId'], 'qty': _int(x.get('at'))}]
    if sum(_int(d['qty']) for d in delen) < n:
        raise ApiFout(f'er staan maar {sum(_int(d["qty"]) for d in delen)} op de contracten; kan er geen {n} af halen')
    gedaan, rest = [], n
    try:
        for d in sorted(delen, key=lambda d: -_int(d['qty'])):
            m = min(rest, _int(d['qty']))
            if m <= 0:
                continue
            contract_aanpassen(at, int(d['contractId']), 'service', int(d['serviceId']), -m)
            gedaan.append((int(d['contractId']), int(d['serviceId']), -m))
            rest -= m
            if not rest:
                break
    except ApiFout:
        for kid, sid, m in gedaan:   # terugzetten wat al gelukt was
            try:
                contract_aanpassen(at, kid, 'service', sid, -m)
            except ApiFout as e:
                log.info('Terugzetten na mislukt verlagen (contract %s, dienst %s): %s', kid, sid, e)
        raise
    return gedaan


# ---------------------------------------------------------------- logboek van correcties (terugdraaien mogelijk)
CORRECTIES = 'licentie-correcties'


def _nieuwe_run(by: str, titel: str) -> dict:
    return {'id': uuid.uuid4().hex[:10], 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': by, 'title': titel, 'changes': []}


def _runs(vers: bool = False) -> list:
    w = GEDEELD.lees_raw(CORRECTIES, 0 if vers else 30)
    try:
        d = json.loads(w) if w else []
    except ValueError:
        d = []
    return d if isinstance(d, list) else []


def _bewaar_run(run: dict) -> bool:
    """False = niet vastgelegd (geen fout: de contracten zijn dan al aangepast)."""
    if not run.get('changes'):
        return True
    from .h_afwijkingen import muteer

    def doe(lijst):
        lijst[:] = [*(r for r in lijst if r.get('id') != run['id']), run][-60:]
    try:
        with _lock:
            muteer(CORRECTIES, doe, list)
        return True
    except ApiFout as e:
        log.info('Licentiecorrectie %s vastleggen: %s', run['id'], str(e)[:160])
        return False


@api('mg.lic.correcties')
def mg_lic_correcties(c: Ctx, b: dict) -> dict:
    """De laatste correcties van Autotask (gelijkzetten), nieuwste eerst, met wat er nog terug te draaien is (directie)."""
    _zet_auth(c)
    _eis(c)
    return {'runs': list(reversed(_runs(bool(b.get('fresh')))))[:30]}


@api('mg.lic.terugdraaien')
def mg_lic_terugdraaien(c: Ctx, b: dict) -> dict:
    """{runId, ids?}: een correctie (of een deel) in Autotask terugdraaien: per regel het tegenovergestelde aantal op hetzelfde contract.
    Nooit een abonnementswijziging voor Exact (directie)."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    from .h_wijzigingen import ticket_context
    _zet_auth(c)
    _eis(c)
    at = A._at()
    ids = {str(i) for i in b.get('ids') or []}
    ok, fouten = [], []
    with _lock:
        lijst = _runs(True)
    run = next((r for r in lijst if r.get('id') == b.get('runId')), None)
    if not run:
        raise ApiFout('Deze correctie bestaat niet (meer).')
    for ch in run['changes']:
        if ch.get('undone') or (ids and ch['id'] not in ids):
            continue
        try:
            sid = ch.get('serviceId') or _dienst_op_naam(at, int(ch['contractId']), ch.get('service') or ch.get('name') or '')
            with ticket_context(uit=True, source='terugdraaien'):
                contract_aanpassen(at, int(ch['contractId']), 'service', int(sid), -int(ch['delta']))
            ch.update(undone=True, undoneBy=A._ik(at).get('name') or '', undoneAt=datetime.now().strftime('%Y-%m-%d %H:%M'), serviceId=int(sid))
            ok.append(f"{ch.get('company')}: {ch.get('name')} {-int(ch['delta']):+d}")
        except (ApiFout, ValueError, TypeError) as e:
            fouten.append(f"{ch.get('company')}: {ch.get('name')}: {str(e)[:160]}")
    from .h_afwijkingen import muteer
    terug = {ch['id']: ch for ch in run['changes'] if ch.get('undone')}

    def doe(lijst):
        for r in lijst:
            if r.get('id') == run['id']:
                r['changes'] = [terug.get(ch.get('id'), ch) for ch in r.get('changes') or []]
    if ok:
        try:
            with _lock:
                muteer(CORRECTIES, doe, list)
        except ApiFout as e:   # de contracten zijn al teruggezet: nog een keer terugdraaien zou ze verder verlagen of verhogen
            log.info('Terugdraaien %s vastleggen: %s', run['id'], str(e)[:160])
            fouten.append('wel teruggedraaid in Autotask, maar de app kon dat niet vastleggen: draai deze correctie niet nog een keer terug')
    if ok:
        _STAND['data'] = None
        from . import h_pax8 as P
        P._CACHE.clear()
    c.L(f"Licentiecorrectie teruggedraaid ({run.get('at')}): {len(ok)} regel(s)" + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'done': ok, 'errors': fouten, 'run': run}


def _dienst_op_naam(at, contract_id: int, naam: str) -> int:
    """Dienst-id op een contract bij de naam (voor regels uit het herstel, waar alleen de naam bekend is)."""
    schoon = re.sub(r'^[+-]?\d+\s+', '', str(naam or '')).strip().lower()
    cs = at.query('ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': int(contract_id)}], ['serviceID'], 500)
    ids = sorted({int(x['serviceID']) for x in cs if x.get('serviceID')})
    for x in at.query('Services', [{'op': 'in', 'field': 'id', 'value': ids}], ['id', 'name'], 500) if ids else []:
        if str(x.get('name') or '').strip().lower() == schoon:
            return int(x['id'])
    raise ApiFout(f"dienst '{naam}' niet gevonden op het contract")


@api('mg.lic.alles')
def mg_lic_alles(c: Ctx, b: dict) -> dict:
    """{companyIds?}: in Autotask alles gelijk aan Pax8 zetten voor alle (of de gekozen) klanten met verschillen (directie)."""
    _zet_auth(c)
    _eis(c)
    if not _STAND['data']:
        raise ApiFout('De vergelijking is nog niet opgehaald.')
    kies = {int(i) for i in b.get('companyIds') or [] if str(i).isdigit()}
    ok, fouten, keuze_nodig = 0, [], []  # ok = aantal klanten
    from . import h_autotask as A
    run = _nieuwe_run(A._ik(A._at()).get('name') or '', 'Licentievergelijking: alles gelijk aan Pax8')
    for k in _vergelijk(c):
        if kies and k['id'] not in kies:
            continue
        items = [{'key': p['key'], 'name': p['name'], 'pax8Product': p['pax8Product'], 'term': t['term'], 'target': t['pax8'], 'at': t['at'], 'pax8': t['pax8'],
                  'serviceId': t['serviceId'], 'contractId': t['contractId'], 'parts': t.get('parts') or []}
                 for p in k['products'] if p['pax8Product'] for t in p['terms'] if t['pax8'] != t['at'] and not t.get('manual')]
        if not items:
            continue
        nieuw = [x for x in items if not x['contractId']]
        keuze = {'mode': 'contract', 'id': k['contractProposal']} if k['contractProposal'] else ({'mode': b['mode']} if b.get('mode') in ('tm', 'full') else None)
        if nieuw and not keuze:
            keuze_nodig.append(k['name'])
            items = [x for x in items if x['contractId']]
            if not items:
                continue
        r = mg_lic_corrigeer(c, {'companyId': k['id'], 'company': k['name'], 'items': items, 'contract': keuze, '_run': run})
        ok += 1 if r['autotask'] else 0
        fouten += [f"{k['name']}: {f}" for f in r['errors']]
    if not _bewaar_run(run):
        fouten.append('de correctie is uitgevoerd maar niet vastgelegd: terugdraaien via de app kan voor deze keer niet')
    return {'ok': ok, 'errors': fouten, 'needsChoice': keuze_nodig, 'runId': run['id']}


@api('mg.lic.taak')
def mg_lic_taak(c: Ctx, b: dict) -> dict:
    """{id, done}: taak 'In Pax8 aanpassen' afvinken (of terugzetten)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    from .h_afwijkingen import muteer
    wie = A._ik(A._at())['name']

    def doe(lijst):
        t = next((x for x in lijst if x['id'] == b.get('id')), None)
        if not t:
            raise ApiFout('Deze taak bestaat niet meer.')
        t.update(done=bool(b.get('done', True)), doneBy=wie, doneTs=datetime.now().timestamp())
        return t
    with _lock:
        t = muteer('licentie-pax8-taken', doe, list)
    if t['done']:   # Pax8 is aangepast: bij de volgende vergelijking vers ophalen
        from . import h_pax8 as P
        P._CACHE.pop('abo_alle', None)
        _STAND['data'] = None
    c.L(f"Pax8-taak {'gedaan' if t['done'] else 'terug open'}: {t['company']} {t['name']} {t['short']} {t['from']} -> {t['to']}.")
    return {}
