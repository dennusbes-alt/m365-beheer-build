"""Management > Licenties: de conceptfactuur van Pax8 naast het aantal op de contracten in Autotask. Alleen lezen; er wordt niets aangepast.

GET /v1/invoices/draftItems (monthOffset 0 = deze maand, 1 = volgende maand; page, size <= 200). Pax8 zegt erbij: momentopname, de echte factuur kan
afwijken en verbruik achteraf staat er niet in. quantity telt alleen bij regels van het soort 'subscription'; prorate, credits en eenmalige kosten
tellen alleen mee in het bedrag. NIET getest met een echte Pax8.
"""
from __future__ import annotations

import time
from collections import defaultdict

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

_CACHE: dict = {}
SOORT = {'subscription': 'abonnement', 'prorate': 'deel van een maand', 'rebate': 'korting', 'payment-credit': 'tegoed (betaling)', 'one-time': 'eenmalig', 'service-charge': 'kosten', 'service-credit': 'tegoed',
         'invoice-credit': 'tegoed (factuur)'}


def vergeet() -> None:
    _CACHE.clear()


def _getal(w) -> float:
    try:
        return float(w)
    except (TypeError, ValueError):
        return 0.0


def _regels(maand: int, vers: bool) -> tuple[float, list[dict]]:
    from . import h_pax8 as P
    item = _CACHE.get(maand)
    if not item or vers or time.time() - item[0] > 900:
        try:
            r = P._alle('/invoices/draftItems', {'monthOffset': maand})
        except ApiFout as e:
            if e.status == 404:
                raise ApiFout('Pax8 heeft voor deze maand geen conceptfactuur klaarstaan.', 404) from None
            if e.status in (401, 403):
                raise ApiFout('Deze Pax8-koppeling geeft de conceptfactuur niet. Controleer de rechten van de koppeling in Pax8.', e.status) from None
            raise
        if r:
            P._log_velden('conceptfactuur', r[0])
        item = _CACHE[maand] = (time.time(), r)
    return item


@api('mg.lic.concept')
def concept(c: Ctx, b: dict) -> dict:
    """{month: 0|1, fresh}: per klant en product het aantal en bedrag op de conceptfactuur, naast het aantal op het contract."""
    from . import h_licentievergelijk as L
    _zet_auth(c)
    L._eis(c)
    maand = 0 if str(b.get('month')) == '0' else 1
    t, regels = _regels(maand, bool(b.get('fresh')))
    klaar = bool(L._STAND['data'])
    klanten = {k['pax8Id']: k for k in (L._vergelijk(c) if klaar else []) if k.get('pax8Id')}
    per: dict = defaultdict(lambda: {'name': '', 'products': {}})
    valuta = set()
    for x in regels:
        k = per[str(x.get('companyId') or '')]
        k['name'] = k['name'] or str(x.get('companyName') or '')
        pid = str(x.get('productId') or '')
        soort = str(x.get('type') or '')
        naam = str(x.get('productName') or x.get('description') or x.get('sku') or 'Overig')
        p = k['products'].setdefault(pid or f'{soort}|{naam}', {'productId': pid, 'name': naam, 'qty': 0, 'cost': 0.0, 'kinds': [], 'sub': False})
        if soort == 'subscription':
            p['sub'] = True
            p['qty'] += _getal(x.get('quantity'))
        p['cost'] += _getal(x.get('costTotal'))
        nl = SOORT.get(soort, soort or 'onbekend')
        if nl not in p['kinds']:
            p['kinds'].append(nl)
        if x.get('currencyCode'):
            valuta.add(str(x['currencyCode']))
    uit = []
    for cid, k in per.items():
        at = klanten.get(cid)
        op = {p['key']: p for p in (at or {}).get('products') or []}
        rijen = []
        for p in k['products'].values():
            v = op.get(f"p:{p['productId']}") if p['productId'] else None
            aantal = int(p['qty']) if p['qty'] == int(p['qty']) else round(p['qty'], 2)
            contract = None if not at else (v or {}).get('atTotal', 0) if p['sub'] else None
            rijen.append({**{s: p[s] for s in ('productId', 'name', 'kinds')}, 'qty': aantal if p['sub'] else None, 'contract': contract, 'cost': round(p['cost'], 2),
                          'diff': contract is not None and contract != aantal})
        rijen.sort(key=lambda r: (not r['diff'], r['name'].lower()))
        uit.append({'pax8Id': cid, 'id': (at or {}).get('id'), 'name': (at or {}).get('name') or k['name'] or 'Onbekende klant', 'matched': bool(at), 'products': rijen,
                    'cost': round(sum(r['cost'] for r in rijen), 2), 'diffs': sum(r['diff'] for r in rijen)})
    return {'month': maand, 'at': time.strftime('%d-%m %H:%M', time.localtime(t)), 'ready': klaar, 'customers': sorted(uit, key=lambda k: (not k['diffs'], k['name'].lower())),
            'total': round(sum(k['cost'] for k in uit), 2), 'currency': valuta.pop() if len(valuta) == 1 else '', 'mixed': len(valuta) > 1, 'lines': len(regels)}
