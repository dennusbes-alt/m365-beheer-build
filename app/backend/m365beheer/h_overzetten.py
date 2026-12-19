"""Overzetten (v2.163, de Inforcer-functie 'Deploy'): bestaande policies en apps van een klant aanvinken en bij een of meer andere klanten
zetten, zonder er eerst een baseline van te maken. Zelfde engine als vastleggen en de back-up (h_baselinebeleid + h_beleidsoorten).

- `bl.oz.lijst {tid}`: alles wat bij de bronklant staat, per groep en soort (met wat niet kan en waarom).
- `bl.oz.bekijk {tid, kind, id}`: de tenant-onafhankelijke vorm (zoals hij wordt overgezet) met meldingen.
- `bl.oz.voorbeeld {source, items: [{kind, id}], tids, conflict}` (klus): per doelklant per item nieuw / gelijk / bijwerken / overslaan /
  als kopie / kan niet (licentie, soort), zonder iets te wijzigen.
- `bl.oz.start {source, items, tids, conflict, assign, groups, noBreakglass}` (klus, 2 klanten tegelijk): zetten in een vaste volgorde
  (filters, locaties en sterktes, apps, labels eerst; voorwaardelijke toegang als laatste en altijd eerst alleen rapporteren, met noodaccount
  en GDAP-beheerders uitgesloten). Bestaat iets met dezelfde naam: `conflict` bijwerken | overslaan | kopie ('Naam (kopie)').
  Elke doelklant krijgt een regel in de historie.
De bron wordt één keer gelezen en 30 minuten onthouden (`_BRON`), ook als meerdere doelklanten tegelijk lopen.
"""
from __future__ import annotations

import copy
import logging
import threading
import time

from . import h_baselinebeleid as BL
from . import h_baselineregels as B
from . import h_baselines as H
from . import h_beleiduitleg as U
from . import h_beleidsoorten as X
from . import h_m365standaard as M
from . import klussen
from .clients import ApiFout, Draden
from .context import Ctx, api

log = logging.getLogger('m365beheer')
BRON_SEC = 30 * 60
CONFLICT = {'overslaan': 'Overslaan', 'bijwerken': 'Bijwerken', 'kopie': 'Als kopie aanmaken'}
_BRON: dict = {}            # (bron-tid, kind, id) -> (tijd, item of {'error'})
_bron_lk = threading.Lock()
_bron_bezig: dict = {}      # bron-tid -> Lock (één lezer tegelijk per bron)


def _kies(b: dict) -> list[tuple[str, str]]:
    uit = []
    for p in b.get('items') or []:
        k, i = str(p.get('kind') or ''), str(p.get('id') or '')
        if k in BL.SOORTEN and i and (k, i) not in uit:
            uit.append((k, i))
    return uit


def bron_items(c: Ctx, tid: str, gekozen: list[tuple[str, str]], vers: bool = False) -> list[dict]:
    """De gekozen policies van de bronklant in neutrale vorm (onthouden). Een policy die niet te lezen is: {'kind','id','name','error'}."""
    with _bron_lk:
        lk = _bron_bezig.setdefault(tid, threading.Lock())
    with lk:
        nu = time.time()
        with _bron_lk:
            klaar = {(k, i): v for (t, k, i), (tm, v) in _BRON.items() if t == tid and nu - tm < BRON_SEC and not vers}
        nodig = [p for p in gekozen if p not in klaar]
        if nodig:
            k = H._ctx_klant(c, tid, H._naam(c, tid))
            lijsten: dict[str, list] = {}

            def een(p):
                soort, pid = p
                try:
                    if soort not in lijsten:
                        lijsten[soort] = BL.lijst(k, soort)
                    x = next((x for x in lijsten[soort] if x.get('id') == pid), None)
                    if not x:
                        return p, {'kind': soort, 'id': pid, 'name': '', 'error': 'Bestaat niet (meer) bij de bronklant.'}
                    it = BL.neutraal(k, soort, BL.vol(k, soort, x))
                    it['id'] = pid
                    return p, it
                except Exception as e:  # noqa: BLE001 - één policy mag de rest niet tegenhouden
                    return p, {'kind': soort, 'id': pid, 'name': '', 'error': str(e)[:300]}
            # eerst per soort de lijst (één keer), dan de policies tegelijk
            for soort in sorted({s for s, _ in nodig}):
                try:
                    lijsten[soort] = BL.lijst(k, soort)
                except Exception as e:  # noqa: BLE001
                    lijsten[soort] = []
                    log.info('Overzetten: %s lezen bij de bron: %s', soort, e)
            with Draden(max_workers=4) as ex:
                for p, it in ex.map(een, nodig):
                    klaar[p] = it
                    if not it.get('error'):
                        with _bron_lk:
                            _BRON[(tid, p[0], p[1])] = (nu, it)
    return [klaar[p] for p in gekozen if p in klaar]


def _volgorde(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda it: (X.volgorde(it['kind']), it.get('name') or ''))


def _titel(it: dict) -> str:
    t = BL.SOORTEN.get(it['kind'], ('?',))[0]
    n = it.get('name') or it.get('id')
    return (t if n == t else f"{t}: {n}") + (f" ({it['sub']})" if it.get('sub') else '')


def _lic_mist(soort: str, kan: dict) -> bool:
    return not all(kan.get(x) for x in BL.SOORTEN[soort][2])


@api('bl.oz.lijst')
def bl_oz_lijst(c: Ctx, b: dict) -> dict:
    H._rechten_eigen(c)
    tid = str(b.get('tid') or '')
    if not tid:
        raise ApiFout('Kies een bronklant.')
    k = H._ctx_klant(c, tid, H._naam(c, tid))
    f = B.feiten(k, set())
    items = BL.beschikbaar(k, f['kan'])
    soorten = {s: {'title': v[0], 'product': v[1], 'group': X.GROEP.get(s, v[1]), 'order': X.volgorde(s)} for s, v in BL.SOORTEN.items()}
    niet = [{'kind': s, 'title': v[0], 'need': ', '.join(B.LIC_NL.get(x, x) for x in v[2])} for s, v in BL.SOORTEN.items() if _lic_mist(s, f['kan'])]
    return {'tid': tid, 'name': H._naam(c, tid), 'product': f['kan'].get('product') or '', 'items': items, 'kinds': soorten, 'groups': X.GROEPEN,
            'unavailable': niet, 'conflicts': [{'value': k2, 'label': v} for k2, v in CONFLICT.items()]}


@api('bl.oz.bekijk')
def bl_oz_bekijk(c: Ctx, b: dict) -> dict:
    H._rechten_eigen(c)
    tid, soort, pid = str(b.get('tid') or ''), str(b.get('kind') or ''), str(b.get('id') or '')
    if soort not in BL.SOORTEN or not tid or not pid:
        raise ApiFout('Onbekende policy.')
    it = bron_items(c, tid, [(soort, pid)], vers=bool(b.get('fresh')))[0]
    if it.get('error'):
        raise ApiFout(it['error'])
    namen = U.labels_sc(H._ctx_klant(c, tid, H._naam(c, tid)), pid) if soort == 'sc' else {}
    return {'title': _titel(it), 'kind': soort, 'name': it['name'], 'content': {k: v for k, v in it.items() if k in H.INHOUD},
            'warn': it.get('warn') or [], 'skip': it.get('skip') or '', 'explain': U.uitleg(it, namen)}


def _plan(k: Ctx, items: list[dict], kan: dict, conflict: str) -> list[dict]:
    """Per item wat er bij deze klant gebeurt (leest alleen)."""
    stand = BL.Stand(k)
    rij = []
    for it in _volgorde(items):
        r = {'kind': it['kind'], 'id': it.get('id'), 'name': it.get('name') or '', 'title': _titel(it), 'sub': it.get('sub') or ''}
        if not it.get('error'):
            u = U.uitleg(it)
            r['short'], r['impact'] = u['kort'], (u['merk'] or [''])[0]
        if it.get('error'):
            rij.append({**r, 'status': 'fout', 'text': f"Bij de bronklant niet te lezen: {it['error']}"})
            continue
        if it.get('skip'):
            rij.append({**r, 'status': 'kan niet', 'text': it['skip']})
            continue
        if _lic_mist(it['kind'], kan):
            nodig = ', '.join(B.LIC_NL.get(x, x) for x in BL.SOORTEN[it['kind']][2])
            rij.append({**r, 'status': 'kan niet', 'text': f'Niet in de licentie van deze klant (nodig: {nodig}).'})
            continue
        try:
            x = stand.zoek_item(it)
        except ApiFout as e:
            rij.append({**r, 'status': 'fout', 'text': f'Bij deze klant niet te lezen: {str(e)[:200]}'})
            continue
        if not x:
            rij.append({**r, 'status': 'nieuw', 'text': 'Wordt aangemaakt.' + (' Voorwaardelijke toegang komt eerst op alleen rapporteren.' if it['kind'] == 'ca' else '')})
            continue
        try:
            gelijk = stand.neutraal(it['kind'], x)['fp'] == it['fp']
        except Exception:  # noqa: BLE001 - vergelijken mislukt: dan als 'anders' behandelen
            gelijk = False
        standaard = it.get('default')
        if gelijk:
            rij.append({**r, 'status': 'gelijk', 'text': 'Bestaat al met dezelfde inhoud; er verandert niets.'})
        elif standaard or it['kind'] in ('amp', 'azp') or conflict == 'bijwerken':
            rij.append({**r, 'status': 'bijwerken', 'text': 'Bestaat al en wordt bijgewerkt naar de inhoud van de bronklant.'})
        elif conflict == 'kopie':
            rij.append({**r, 'status': 'kopie', 'text': f"Bestaat al; wordt aangemaakt als '{it['name']} (kopie)'."})
        else:
            rij.append({**r, 'status': 'overslaan', 'text': 'Bestaat al met andere inhoud; wordt overgeslagen.'})
    return rij


def _klant_kan(k: Ctx, met_users: bool) -> dict:
    return B.feiten(k, {'users'} if met_users else set())


def _tel(rij: list[dict]) -> str:
    t: dict[str, int] = {}
    for r in rij:
        t[r['status']] = t.get(r['status'], 0) + 1
    return ', '.join(f'{n} {s}' for s, n in sorted(t.items(), key=lambda x: -x[1])) or 'niets'


@api('bl.oz.voorbeeld')
def bl_oz_voorbeeld(c: Ctx, b: dict) -> dict:
    H._rechten_eigen(c)
    bron, gekozen = str(b.get('source') or ''), _kies(b)
    tids = [str(t) for t in b.get('tids') or [] if t and str(t) != bron]
    conflict = b.get('conflict') if b.get('conflict') in CONFLICT else 'overslaan'
    if not bron or not gekozen or not tids:
        raise ApiFout('Kies een bronklant, wat je wilt overzetten en een of meer doelklanten.')

    def een(sub: Ctx, tid: str) -> dict:
        klussen.stap(sub, 'Bronklant lezen', 0.05)
        items = bron_items(sub, bron, gekozen)
        k = H._ctx_klant(sub, tid, H._naam(c, tid))
        klussen.stap(k, 'Doelklant lezen', 0.4)
        f = _klant_kan(k, False)
        rij = _plan(k, items, f['kan'], conflict)
        return {'tid': tid, 'rows': rij, 'n': _tel(rij), 'problems': [f"{r['title']}: {r['text']}" for r in rij if r['status'] == 'fout']}
    return klussen.start(c, 'Overzetten: voorbeeld', tids, een, lambda t: H._naam(c, t), tegelijk=3)


@api('bl.oz.start')
def bl_oz_start(c: Ctx, b: dict) -> dict:
    H._rechten_eigen(c)
    bron, gekozen = str(b.get('source') or ''), _kies(b)
    tids = [str(t) for t in b.get('tids') or [] if t and str(t) != bron]
    conflict = b.get('conflict') if b.get('conflict') in CONFLICT else 'overslaan'
    if not bron or not gekozen or not tids:
        raise ApiFout('Kies een bronklant, wat je wilt overzetten en een of meer doelklanten.')
    bron_naam = H._naam(c, bron)
    wie = H._wie(c)
    opties = {'assign': b.get('assign') is not False, 'groups': b.get('groups') is not False}

    def een(sub: Ctx, tid: str) -> dict:
        klussen.stap(sub, 'Bronklant lezen', 0.03)
        items = bron_items(sub, bron, gekozen)
        naam = H._naam(c, tid)
        k = H._ctx_klant(sub, tid, naam)
        klussen.stap(k, 'Doelklant lezen', 0.1)
        met_ca = any(it['kind'] == 'ca' for it in items)
        f = _klant_kan(k, met_ca)
        plan = {(r['kind'], r['id']): r for r in _plan(k, items, f['kan'], conflict)}
        nood = [x['id'] for x in M._noodaccounts(f.get('users') or [])] if met_ca and f.get('users') is not None else []
        keus = {**opties, 'mode': 'report', 'exclude': nood}
        rij, gedaan, fouten = [], [], []
        te_doen = [it for it in _volgorde(items)]
        for i, it in enumerate(te_doen):
            r = plan.get((it['kind'], it.get('id'))) or {'title': _titel(it), 'status': 'fout', 'text': 'Onbekend.'}
            klussen.stap(k, r['title'][:80], 0.15 + 0.8 * i / max(1, len(te_doen)))
            st = r['status']
            if st in ('kan niet', 'gelijk', 'overslaan', 'fout'):
                rij.append({**r, 'result': {'gelijk': 'niets te doen', 'overslaan': 'overgeslagen'}.get(st, st)})
                continue
            if it['kind'] == 'ca' and not nood and not b.get('noBreakglass'):
                rij.append({**r, 'result': 'overgeslagen', 'text': 'Geen noodaccount gevonden: voorwaardelijke toegang overgeslagen (maak eerst een noodaccount aan '
                                                                     "of kies 'zonder noodaccount')."})
                continue
            doel = it
            if st == 'kopie':
                doel = copy.deepcopy(it)
                doel['name'] = f"{it['name']} (kopie)"
            try:
                tekst = BL.zet(k, doel, keus)
                rij.append({**r, 'result': 'gelukt', 'text': tekst})
                gedaan.append(f"{_titel(doel)}: {tekst}")
            except Exception as e:  # noqa: BLE001 - de rest gaat door
                rij.append({**r, 'result': 'mislukt', 'text': str(e)[:400]})
                fouten.append(f"{_titel(doel)}: {str(e)[:300]}")
        for regel in gedaan:
            k.L(regel)
        for regel in fouten:
            k.L('FOUT ' + regel)
        if gedaan:
            try:
                from .h_baselinebewaking import gebeurtenis
                gebeurtenis(c, tid, 'overgezet', f"{len(gedaan)} policy/policies overgezet vanuit {bron_naam} door {wie}", gedaan[:60], wie=wie)
            except Exception as e:  # noqa: BLE001
                log.info('Historie bij overzetten: %s', e)
        if fouten and not gedaan:
            raise ApiFout('; '.join(fouten)[:400])
        return {'tid': tid, 'rows': rij, 'n': f'{len(gedaan)} gelukt' + (f', {len(fouten)} mislukt' if fouten else ''), 'problems': fouten,
                'problemsText': '; '.join(fouten)[:500]}
    c.L(f"Overzetten vanuit {bron_naam} naar {len(tids)} klant(en): {len(gekozen)} policy/policies (bestaand: {CONFLICT[conflict].lower()}).")
    return klussen.start(c, f'Overzetten vanuit {bron_naam}', tids, een, lambda t: H._naam(c, t), tegelijk=2)
