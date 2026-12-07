"""Eén klant, drie systemen: Autotask-bedrijf <-> Microsoft 365-tenant (GDAP) <-> Pax8-bedrijf.

Opslag blijft zoals het was (gedeeld, zodat alle onderdelen het al gebruiken):
- 'autotask-klanten'  {tenantId: {companyId, name, tenant}}  (Microsoft 365 -> Autotask)
- 'pax8-koppeling'.companies {autotaskId: pax8Id}           (Autotask -> Pax8)

`klant(...)` geeft bij elk van de drie de andere twee (`companyId`, `tid`, `pax8Id` + namen). `koppel_alles` vult ontbrekende
koppelingen automatisch aan: Pax8 -> Autotask (website, naam), Microsoft 365 -> Autotask (domein = website, naam, of via het Pax8-bedrijf
met hetzelfde domein/dezelfde naam dat al aan Autotask hangt). Alleen unieke treffers; bestaande (handmatige) koppelingen blijven staan.
Draait op de achtergrond na het ophalen van het klantenoverzicht en daarna elke 30 minuten.
"""
from __future__ import annotations

import json
import logging
import threading
import time

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_AUTO: dict = {'at': 0.0, 'busy': False, 'result': None}


def _dom(w) -> str:
    from .h_pax8inkoop import _domein
    return _domein(w)


_LIJST: dict = {'l': []}


def _vul(c: Ctx) -> None:
    """Klantenoverzicht nog niet in de staat (net ingelogd, testmodus): via de gewone opvraging."""
    if not (getattr(c.staat, 'klanten', None) or []):
        try:
            from .context import API
            _LIJST['l'] = (API['customers'](c, {}) or {}).get('customers') or []
        except Exception:   # noqa: BLE001
            pass


def _m365(staat) -> list[dict]:
    return [k for k in (getattr(staat, 'klanten', None) or _LIJST['l'] or []) if not k.get('own')]


def _at_per_tid() -> dict:
    from .h_autotask import _klanten
    return {t: k for t, k in _klanten().items() if isinstance(k, dict) and k.get('companyId') is not None}


def _pax8_per_at() -> dict:
    try:
        from . import h_pax8 as P
        return {str(a): str(p) for a, p in P._koppeling()['companies'].items()}   # noqa: SLF001
    except Exception:   # noqa: BLE001 - Pax8 niet gekoppeld
        return {}


def _pax8_lijst() -> list[dict]:
    try:
        from .h_pax8inkoop import _bedrijven_alle
        return [x for x in _bedrijven_alle() if str(x.get('status')) != 'Deleted']
    except Exception:   # noqa: BLE001
        return []


def klant(staat, companyId=None, tid: str = '', pax8Id: str = '', naam: str = '') -> dict:
    """{companyId, company, tid, tenant, pax8Id, pax8Name}: wat de app over deze klant weet, vanuit elk van de drie systemen."""
    per_tid = _at_per_tid()
    p_per_at = _pax8_per_at()
    at_per_p = {p: a for a, p in p_per_at.items()}
    cid = None if companyId in (None, '') else int(companyId)
    if cid is None and tid and tid in per_tid:
        cid = int(per_tid[tid]['companyId'])
    if cid is None and pax8Id and str(pax8Id) in at_per_p:
        cid = int(at_per_p[str(pax8Id)])
    if not tid and cid is not None:
        tid = next((t for t, k in per_tid.items() if int(k['companyId']) == cid), '')
    if not pax8Id and cid is not None:
        pax8Id = p_per_at.get(str(cid), '')
    m = next((k for k in _m365(staat) if k['id'] == tid), None) if tid else None
    if not tid and (naam or pax8Id):   # nog geen koppeling: op naam / Pax8-website zoeken (alleen uniek)
        m = _zoek_tenant(staat, naam, next((x for x in _pax8_lijst() if x['id'] == pax8Id), None) if pax8Id else None)
        tid = m['id'] if m else ''
    p8 = next((x for x in _pax8_lijst() if x['id'] == pax8Id), None) if pax8Id else None
    at_naam = next((k.get('name') for k in per_tid.values() if cid is not None and int(k['companyId']) == cid and k.get('name')), '')
    return {'companyId': cid, 'company': at_naam or naam, 'tid': tid or '', 'tenant': (m or {}).get('name') or '',
            'domain': (m or {}).get('domain') or '', 'pax8Id': pax8Id or '', 'pax8Name': (p8 or {}).get('name') or ''}


def _zoek_tenant(staat, naam: str, p8: dict | None) -> dict | None:
    from .h_rmm import zelfde_naam
    lijst = _m365(staat)
    web = _dom((p8 or {}).get('website'))
    if web:
        l = [k for k in lijst if web in {_dom(k.get('domain'))} | {_dom(d) for d in (k.get('domains') or [])}]
        if len(l) == 1:
            return l[0]
    for n in [naam, (p8 or {}).get('name') or '']:
        if n:
            l = [k for k in lijst if zelfde_naam(n, k.get('name') or '')]
            if len(l) > 1:
                l = [k for k in l if str(k.get('name') or '').strip().lower() == n.strip().lower()]
            if len(l) == 1:
                return l[0]
    return None


def koppel_alles(staat, vers: bool = False) -> dict:
    """Ontbrekende koppelingen automatisch aanvullen. Geeft {linked: [...], open: {m365: [...], pax8: [...]}}."""
    from .h_rmm import zelfde_naam
    nieuw, open_m = [], []
    px = {'linked': [], 'open': []}
    try:
        from .h_pax8inkoop import auto_koppelen
        px = auto_koppelen(vers)
        nieuw += [{'soort': 'pax8', 'van': x['pax8'], 'naar': x['autotask']} for x in px.get('linked') or []]
    except Exception as e:   # noqa: BLE001 - zonder Pax8 gaat de rest door
        log.info('Koppelen Pax8 -> Autotask: %s', e)
    lijst = _m365(staat)
    if lijst:
        from .h_autotask import _klanten
        from .h_pax8inkoop import _at_bedrijven
        at = _at_bedrijven()
        p_per_at = _pax8_per_at()
        at_per_p = {p: int(a) for a, p in p_per_at.items() if a.lstrip('-').isdigit()}
        pax8 = _pax8_lijst()
        with _lock:
            alle = _klanten() if not vers else json.loads(GEDEELD.lees_raw('autotask-klanten', 0) or '{}')
            bezet = {int(k['companyId']) for k in alle.values() if isinstance(k, dict) and k.get('companyId') is not None}
            erbij = 0
            for k in lijst:
                if isinstance(alle.get(k['id']), dict) and alle[k['id']].get('companyId') is not None:
                    continue
                doms = {_dom(k.get('domain'))} | {_dom(d) for d in (k.get('domains') or [])}
                doms.discard('')
                kand = [a for a in at if a['web'] and a['web'] in doms and a['id'] not in bezet]
                hoe = 'website'
                if len(kand) != 1:   # via Pax8: zelfde domein of naam, en dat Pax8-bedrijf hangt al aan Autotask
                    p = [x for x in pax8 if x['id'] in at_per_p and (_dom(x.get('website')) in doms or zelfde_naam(x['name'], k.get('name') or ''))]
                    ids = {at_per_p[x['id']] for x in p} - bezet
                    kand = [a for a in at if a['id'] in ids] if len(ids) == 1 else []
                    hoe = 'Pax8'
                if len(kand) != 1:
                    kand = [a for a in at if a['id'] not in bezet and zelfde_naam(a['name'], k.get('name') or '')]
                    if len(kand) > 1:
                        kand = [a for a in kand if a['name'].strip().lower() == str(k.get('name') or '').strip().lower()]
                    hoe = 'naam'
                if len(kand) == 1:
                    a = kand[0]
                    alle[k['id']] = {'companyId': a['id'], 'name': a['name'], 'tenant': k.get('name') or '', 'auto': hoe}
                    bezet.add(a['id'])
                    erbij += 1
                    nieuw.append({'soort': 'm365', 'van': k.get('name') or k['id'], 'naar': a['name'], 'hoe': hoe})
                else:
                    open_m.append({'tid': k['id'], 'name': k.get('name') or '', 'domain': k.get('domain') or '',
                                   'candidates': [{'id': a['id'], 'name': a['name']} for a in kand[:5]]})
            if erbij:
                GEDEELD.schrijf_raw('autotask-klanten', json.dumps(alle))
                log.info('Klantkoppeling: %d Microsoft 365-klanten automatisch aan Autotask gekoppeld (%d nog open)', erbij, len(open_m))
    _AUTO.update(at=time.time(), result={'linked': nieuw, 'open': {'m365': open_m, 'pax8': px.get('open') or []}})
    return _AUTO['result']


def koppel_achter(staat) -> None:
    """Op de achtergrond, hooguit eens per 30 minuten (na het klantenoverzicht en bij het opwarmen)."""
    from .rechten import is_justdata
    if _AUTO['busy'] or time.time() - _AUTO['at'] < 1800 or not is_justdata(staat):
        return
    _AUTO['busy'] = True

    def doe():
        try:
            from .clients import achtergrond
            with achtergrond():
                koppel_alles(staat)
        except Exception as e:   # noqa: BLE001
            log.info('Klantkoppeling automatisch: %s', e)
        finally:
            _AUTO['busy'] = False
    threading.Thread(target=doe, daemon=True, name='klantkoppeling').start()


@api('koppel.klant')
def koppel_klant(c: Ctx, b: dict) -> dict:
    """{companyId? | tid? | pax8Id?, name?}: dezelfde klant in Autotask, Microsoft 365 en Pax8."""
    _zet_auth(c)
    _vul(c)
    return klant(c.staat, b.get('companyId'), str(b.get('tid') or ''), str(b.get('pax8Id') or ''), str(b.get('name') or ''))


@api('koppel.overzicht')
def koppel_overzicht(c: Ctx, b: dict) -> dict:
    """Alle klanten met hun koppeling in de drie systemen (voor Instellingen > Klantkoppelingen)."""
    _zet_auth(c)
    _vul(c)
    if b.get('auto'):
        from .h_pax8inkoop import _C
        _C.pop('at_bedr', None)
        koppel_alles(c.staat, True)
    per_tid = _at_per_tid()
    p_per_at = _pax8_per_at()
    pax8 = {x['id']: x for x in _pax8_lijst()}
    rijen, gezien_at, gezien_p = [], set(), set()
    for k in _m365(c.staat):
        a = per_tid.get(k['id'])
        cid = int(a['companyId']) if a else None
        pid = p_per_at.get(str(cid), '') if cid is not None else ''
        gezien_at.add(cid)
        gezien_p.add(pid)
        rijen.append({'tid': k['id'], 'tenant': k.get('name') or '', 'domain': k.get('domain') or '', 'companyId': cid,
                      'company': (a or {}).get('name') or '', 'auto': (a or {}).get('auto') or '', 'pax8Id': pid,
                      'pax8Name': (pax8.get(pid) or {}).get('name') or ''})
    for a, p in p_per_at.items():   # in Pax8 en Autotask, niet (of nog niet) in Microsoft 365
        if a.lstrip('-').isdigit() and int(a) not in gezien_at and p in pax8:
            rijen.append({'tid': '', 'tenant': '', 'domain': '', 'companyId': int(a), 'company': pax8[p]['name'], 'auto': '',
                          'pax8Id': p, 'pax8Name': pax8[p]['name']})
            gezien_p.add(p)
    for p, x in pax8.items():
        if p not in gezien_p:
            rijen.append({'tid': '', 'tenant': '', 'domain': '', 'companyId': None, 'company': '', 'auto': '', 'pax8Id': p, 'pax8Name': x['name']})
    rijen.sort(key=lambda r: (r['tenant'] or r['company'] or r['pax8Name']).lower())
    return {'rows': rijen, 'last': _AUTO['result'], 'at': _AUTO['at']}


@api('koppel.zet')
def koppel_zet(c: Ctx, b: dict) -> dict:
    """{companyId, companyName?, tid?, pax8Id?}: koppeling handmatig vastleggen (leeg tid/pax8Id = die koppeling weghalen met remove)."""
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies het Autotask-bedrijf.')
    cid = int(b['companyId'])
    if 'tid' in b:
        from .h_autotask import _klanten
        with _lock:
            alle = json.loads(GEDEELD.lees_raw('autotask-klanten', 0) or '{}')
            for t in [t for t, k in alle.items() if isinstance(k, dict) and k.get('companyId') is not None and int(k['companyId']) == cid]:
                alle.pop(t)
            if b.get('tid'):
                m = next((k for k in _m365(c.staat) if k['id'] == b['tid']), {})
                alle[str(b['tid'])] = {'companyId': cid, 'name': str(b.get('companyName') or ''), 'tenant': m.get('name') or ''}
            GEDEELD.schrijf_raw('autotask-klanten', json.dumps(alle))
        _klanten()
    if 'pax8Id' in b:
        from . import h_pax8 as P
        with P._lock:   # noqa: SLF001
            k = P._koppeling(True)   # noqa: SLF001
            for a in [a for a, p in k['companies'].items() if b.get('pax8Id') and p == str(b['pax8Id'])]:
                k['companies'].pop(a)
            if b.get('pax8Id'):
                k['companies'][str(cid)] = str(b['pax8Id'])
            else:
                k['companies'].pop(str(cid), None)
            P._bewaar(k)   # noqa: SLF001
    c.L(f"Klantkoppeling vastgelegd voor {b.get('companyName') or cid}.")
    return klant(c.staat, cid)
