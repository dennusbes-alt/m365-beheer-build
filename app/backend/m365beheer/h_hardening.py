"""Tenanthardening (v2.164, Microsoft 365 beheer > Compliance > Tenanthardening, voorvoegsel 'th.').

Werkstroom per klant: 1. onderwerpen kiezen (h_hardeningregels.ONDERWERPEN) -> 2. nulmeting (PDF) -> 3. keuzes (variabelen) -> 4. functioneel en
technisch ontwerp (PDF) -> 5. inrichten (klus, per onderwerp; voorwaardelijke toegang eerst alleen rapporteren, daarna aanzetten met noodaccount)
en handmatige stappen afvinken -> 6. eindmeting met opleverdocument en eindrapport (PDF).

Opslag: gedeeld (verborgen SharePoint-lijst) per klant in 'hardening-<eerste teken tenant-ID>' = {tid: {topics, vars, hand, nul, eind, docs, runs,
applied, project}}; vers lezen + schrijf_als met Botsing-retry. Metingen worden compact bewaard (status en tekst per regel).
Meten gebruikt dezelfde feiten en regels als Baselines (h_baselineregels.feiten/meet/zet); in de testmodus draait alles op de nep-tenants van
mock_baselines (via h_baselines._ctx_klant).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from . import h_baselineregels as B
from . import h_hardeningregels as HR
from . import klussen
from .clients import ApiFout
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
OPSLAG = 'hardening-'
GEWICHT = {'ok': 1.0, 'rapport': 0.5, 'afwijking': 0.0}
_MEET_CACHE: dict = {}   # (tid, sleutel van keuzes) -> (tijd, meting)
_CIJFERS: dict = {}   # tid -> aantallen uit de laatste meting (vastgelegd bij het afvinken van 'nagelopen')


# ------------------------------------------------------------------------------------------------ hulpjes
def _ik(c: Ctx) -> str:
    a = c.staat.auth.account or {}
    return str(a.get('name') or a.get('username') or '')


def _nu() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _klant(c: Ctx) -> Ctx:
    from . import h_baselines as BL   # via de module: de testmodus vervangt _ctx_klant
    k = BL._ctx_klant(c, c.tid, getattr(c.t, 'naam', '') or c.tid)
    if not getattr(k, 'L', None):
        k.L = c.L
    return k


# ------------------------------------------------------------------------------------------------ opslag
def _emmer(tid: str) -> str:
    t = (tid or '0')[:1].lower()
    return OPSLAG + (t if t in '0123456789abcdef' else '0')


def lees(c: Ctx, vers: bool = False) -> dict:
    from .h_backup import GEDEELD, _zet_auth
    _zet_auth(c)
    d = GEDEELD.lees_json(_emmer(c.tid), 0 if vers else 30)
    x = (d if isinstance(d, dict) else {}).get(c.tid)
    return x if isinstance(x, dict) else {}


def wijzig(c: Ctx, fn) -> dict:
    """fn(stand) past de stand van deze klant aan (vers gelezen); bij een botsing met een collega opnieuw."""
    from .h_backup import GEDEELD, Botsing, _zet_auth
    _zet_auth(c)
    titel = _emmer(c.tid)
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag(titel)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
        if not isinstance(d, dict):
            d = {}
        st = d.setdefault(c.tid, {})
        fn(st)
        st['name'] = getattr(c.t, 'naam', '') or st.get('name') or ''
        st['changed'] = _nu()
        try:
            GEDEELD.schrijf_als(titel, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return st
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega werkte tegelijk aan deze tenanthardening; probeer het opnieuw.')


def _keuzes(st: dict) -> tuple[list[str], dict]:
    topics = [t for t in st.get('topics') or [] if t in HR.PER_ONDERWERP]
    return topics, HR.schoon(st.get('vars') or {})


def _klantkeuzes(k: Ctx, topics: list[str], v: dict) -> dict:
    """Keuzes aangevuld met wat van de klant zelf afhangt: zonder Datto RMM telt het updatebeleid uit Intune."""
    if '_geen_datto' in v or not {'kwetsbaar', 'updates'} & set(topics):
        return v
    return {**v, '_geen_datto': HR.geen_datto(k)}


# ------------------------------------------------------------------------------------------------ meten
def meten(c: Ctx, topics: list[str], v: dict, vers: bool = True) -> dict:
    """Verse meting van de gekozen onderwerpen: per onderwerp de regels (status + uitleg), handmatige stappen, score en overzichten."""
    sleutel = (c.tid, json.dumps([topics, v], sort_keys=True, default=str))
    oud = _MEET_CACHE.get(sleutel)
    if oud and not vers and time.time() - oud[0] < 60:
        return oud[1]
    k = _klant(c)
    v = _klantkeuzes(k, topics, v)
    onderwerpen = [HR.PER_ONDERWERP[t] for t in topics]
    regels = {r['key']: r for o in onderwerpen for r in HR.regels_van(o, v)}
    nodig = set().union(*(r['bron'] for r in regels.values())) if regels else set()
    if any(t in topics for t in ('teams', 'copilot')):
        nodig.add('teams')
    if 'kwetsbaar' in topics or 'updates' in topics:
        nodig |= {'vuln', 'patch'}
    if 'archief' in topics or 'retentie' in topics:
        nodig.add('mbx')
    klussen.stap(k, 'Instellingen lezen bij Microsoft', 0.2)
    f = B.feiten(k, nodig)
    f['_v'] = v
    kan = HR.kan_extra(f)
    uitkomst = {}
    for r in regels.values():
        mist = B.licentie_mist(r, kan)
        if mist:
            uitkomst[r['key']] = ('lic', 'Niet in de licentie van de klant: ' + ', '.join(B.LIC_NL.get(x, x) for x in mist) + '.')
        else:
            uitkomst[r['key']] = B.meet(r, f)
    klussen.stap(k, 'Beoordelen', 0.8)
    st = {}
    try:
        st = lees(c)
    except ApiFout as e:
        log.info('Tenanthardening: stand niet te lezen: %s', e)
    hand_st = st.get('hand') or {}
    nu = _CIJFERS[c.tid] = HR.cijfers(f) or _CIJFERS.get(c.tid) or {}
    uit_t = []
    for o in onderwerpen:
        rr = []
        # v2.169.5: 'nagelopen' telt mee: de regels die een stap dekt zijn in orde, tot er iets bijkomt
        stappen = {h['k']: hand_st.get(f"{o['key']}:{h['k']}") or {} for h in o['hand']}
        geldt = {h['k']: HR.nagelopen(h, stappen[h['k']], nu) for h in o['hand'] if h['dekt']}
        door = {r: h['k'] for h in o['hand'] for r in h['dekt']}
        for r in HR.regels_van(o, v):
            s, x = uitkomst[r['key']]
            stap = door.get(r['key'])
            if s in ('afwijking', 'onbekend') and stap and stappen[stap].get('done'):
                wanneer = '-'.join(reversed(str(stappen[stap].get('at') or '')[:10].split('-')))
                if geldt[stap]:
                    s, x = 'ok', f'{x} Nagelopen op {wanneer}.'
                else:
                    x = f'{x} Na het nalopen op {wanneer} is er iets bijgekomen (of het is te lang geleden); loop de lijst opnieuw na.'
            rr.append({'k': r['key'], 't': r['title'], 's': s, 'x': x, 'what': r['what'], 'notice': r['notice'], 'product': r['product'],
                       'canFix': r['zet'] is not None and s not in ('lic',), 'manual': r.get('manual') or '', 'login': _vraagt_login(r)})
        hand = [{'k': h['k'], 't': h['t'], 'what': HR.hand_tekst(h, v), 'where': h['where'], 'measured': bool(h['dekt']),
                 **(stappen[h['k']] if geldt.get(h['k'], True) else {})} for h in o['hand']]
        uit_t.append({'k': o['key'], 't': o['title'], 'group': o['group'], 'r': rr, 'hand': hand, 's': _stand_onderwerp(rr), 'score': _score(rr)})
    alle = [x for t in uit_t for x in t['r']]
    m = {'at': _nu(), 'score': _score(alle), 'topics': uit_t, 'product': kan.get('product') or '', 'errors': f.get('_fout') or {},
         'review': _overzicht(f), 'kpi': _kpi(uit_t, f, kan)}
    _MEET_CACHE[sleutel] = (time.time(), m)
    return m


def _vraagt_login(r: dict) -> bool:
    from . import h_baselines as BL
    return BL._vraagt_login(r)


def _score(regels: list[dict]) -> int | None:
    """Gewogen percentage; None als er niets te meten viel (0% zou ten onrechte 'alles fout' betekenen)."""
    tel = [GEWICHT[x['s']] for x in regels if x['s'] in GEWICHT]
    return round(100 * sum(tel) / len(tel)) if tel else None


def pct(score: int | None) -> str:
    return '-' if score is None else f'{score}%'


def _stand_onderwerp(rr: list[dict]) -> str:
    st = [x['s'] for x in rr if x['s'] not in ('lic',)]
    if rr and not st:
        return 'lic'
    if not st or all(s == 'onbekend' for s in st):
        return 'onbekend'
    if any(s == 'afwijking' for s in st):
        return 'afwijking'
    if any(s == 'rapport' for s in st):
        return 'rapport'
    return 'ok'


def _overzicht(f: dict) -> dict:
    """Lijsten voor de rapporten: Teams, kwetsbaarheden, patchstatus, postvakken."""
    uit = {}
    if isinstance(f.get('teams'), list):
        t = f['teams']
        uit['teams'] = {'total': len(t), 'noOwner': sum(x['owners'] == 0 for x in t), 'oneOwner': sum(x['owners'] == 1 for x in t),
                        'public': sum(str(x['visibility']).lower() == 'public' for x in t), 'withGuests': sum(x['guests'] > 0 for x in t),
                        'list': [{'n': x['name'], 'o': x['owners'], 'g': x['guests'], 'v': x['visibility'], 'm': x['members']} for x in t[:150]]}
    if isinstance(f.get('vuln'), dict):
        uit['vuln'] = f['vuln']
    if isinstance(f.get('patch'), dict) and not f['patch'].get('absent'):
        uit['patch'] = f['patch']
    m = f.get('mbx')
    if isinstance(m, dict):
        mb = m.get('mailboxes') or []
        uit['mbx'] = {'total': len(mb), 'user': sum(x['type'] == 'Gebruiker' for x in mb), 'shared': sum(x['type'] == 'Gedeeld' for x in mb),
                      'archive': sum(bool(x['archive']) for x in mb), 'policy': sum(x['policy'] == HR.MRM_BELEID for x in mb)}
    return uit


def _kpi(topics: list[dict], f: dict, kan: dict) -> list[list[str]]:
    alle = [x for t in topics for x in t['r']]
    kpi = [['Onderwerpen in orde', f"{sum(t['s'] == 'ok' for t in topics)} van {len(topics)}"],
           ['Instellingen in orde', f"{sum(x['s'] == 'ok' for x in alle)} van {sum(x['s'] not in ('onbekend', 'lic') for x in alle)}"],
           ['Licentie', kan.get('product') or '-']]
    r = _overzicht(f)
    if 'mbx' in r:
        kpi.append(['Postvakken met online archief', f"{r['mbx']['archive']} van {r['mbx']['total']}"])
    if 'teams' in r:
        kpi.append(['Teams (zonder eigenaar)', f"{r['teams']['total']} ({r['teams']['noOwner']})"])
    v = r.get('vuln') or {}
    if v.get('available'):
        kpi.append(['Kwetsbaarheden kritiek / hoog', f"{v['count']['Critical']} / {v['count']['High']}"])
    p = r.get('patch') or {}
    if p.get('available'):
        kpi.append(['Apparaten bijgewerkt (Datto RMM)', f"{p['count']['ok']} van {p['total']}"])
    hand = [h for t in topics for h in t['hand']]
    if hand:
        kpi.append(['Handmatige stappen afgevinkt', f"{sum(bool(h.get('done')) for h in hand)} van {len(hand)}"])
    return kpi


def compact(m: dict, c: Ctx) -> dict:
    """Wat er van een meting bewaard wordt (nulmeting/eindmeting): genoeg om te vergelijken en de rapporten opnieuw te maken."""
    rv = m.get('review') or {}
    kort = {}
    if 'teams' in rv:
        kort['teams'] = {k: rv['teams'][k] for k in ('total', 'noOwner', 'oneOwner', 'public', 'withGuests')}
    if (rv.get('vuln') or {}).get('available'):
        kort['vuln'] = {'score': rv['vuln'].get('score'), 'count': rv['vuln']['count'], 'total': rv['vuln']['total']}
    if (rv.get('patch') or {}).get('available'):
        kort['patch'] = {'total': rv['patch']['total'], 'count': rv['patch']['count']}
    if 'mbx' in rv:
        kort['mbx'] = rv['mbx']
    return {'at': m['at'], 'by': _ik(c), 'score': m['score'], 'kpi': m['kpi'], 'product': m.get('product') or '', 'review': kort,
            'topics': [{'k': t['k'], 't': t['t'], 's': t['s'], 'score': t['score'],
                        'r': [{'k': x['k'], 't': x['t'][:120], 's': x['s'], 'x': x['x'][:220]} for x in t['r']]} for t in m['topics']]}


def vergelijk(basis: dict | None, nu: dict) -> dict:
    """Per regel wat er sinds de nulmeting veranderde."""
    rang = {'ok': 3, 'rapport': 2, 'afwijking': 0, 'onbekend': -1, 'lic': -1}
    oud = {(t['k'], x['k']): x['s'] for t in (basis or {}).get('topics') or [] for x in t.get('r') or []}
    oud_t = {t['k']: t for t in (basis or {}).get('topics') or []}
    beter, slechter, open_ = [], [], []
    gezien = set()
    for t in nu['topics']:
        for x in t['r']:
            if x['k'] in gezien:   # een instelling die bij meer onderwerpen hoort, maar één keer
                continue
            gezien.add(x['k'])
            was = oud.get((t['k'], x['k']))
            item = {'topic': t['t'], 't': x['t'], 'x': x['x'], 's': x['s'], 'was': was}
            if was is not None and rang.get(x['s'], -1) > rang.get(was, -1) and x['s'] not in ('onbekend', 'lic'):
                beter.append(item)
            elif was is not None and was not in ('onbekend', 'lic') and rang.get(x['s'], -1) < rang.get(was, -1):
                slechter.append(item)
            if x['s'] in ('afwijking', 'rapport'):
                open_.append(item)
    delen = [{'k': t['k'], 't': t['t'], 'was': (oud_t.get(t['k']) or {}).get('s'), 'scoreWas': (oud_t.get(t['k']) or {}).get('score'), 's': t['s'],
              'score': t['score']} for t in nu['topics']]
    return {'better': beter, 'worse': slechter, 'open': open_, 'topics': delen, 'scoreWas': (basis or {}).get('score'), 'at': (basis or {}).get('at'),
            'by': (basis or {}).get('by') or '', 'kpiWas': (basis or {}).get('kpi') or []}


# ------------------------------------------------------------------------------------------------ inrichten
def _noodaccounts(k: Ctx) -> list[str]:
    from . import h_m365standaard as M
    try:
        return [x['id'] for x in M._noodaccounts(M._gebruikers(k))]
    except Exception as e:  # noqa: BLE001
        log.info('Tenanthardening: noodaccounts niet te lezen: %s', e)
        return []


STAND_NL = {'ok': 'in orde', 'rapport': 'alleen rapporteren', 'afwijking': 'nog niet alles in orde', 'onbekend': 'niet te meten', 'lic': 'niet in de licentie'}


def inrichten_onderwerp(c: Ctx, topic: str, v: dict, alleen: list[str] | None = None) -> dict:
    """Eén onderwerp inrichten: wat niet in orde is (en de app kan zetten) goed zetten, daarna opnieuw meten."""
    k = _klant(c)
    v = _klantkeuzes(k, [topic], v)
    o = HR.PER_ONDERWERP[topic]
    regels = HR.regels_van(o, v)
    if alleen:
        regels = [r for r in regels if r['key'] in alleen]
    if any(r['key'] == 'asr_streng' for r in regels):
        regels = [r for r in regels if r['key'] != 'asr']
    klussen.stap(k, 'Kijken wat er nu staat', 0.1)
    m = meten(c, [topic], v)
    stand = {x['k']: x for t in m['topics'] for x in t['r']}
    from . import h_baselines as BL
    keus = {'mode': 'report', 'exclude': _noodaccounts(k) if any(r['key'].startswith('ca_') for r in regels) else [], 'noBreakglass': False, 'v': v}
    regels_doen = [r for r in regels if r['zet'] is not None and stand.get(r['key'], {}).get('s') not in ('ok', 'rapport', 'lic')]
    login_nodig = [r for r in regels_doen if BL._vraagt_login(r)] if regels_doen else []
    if login_nodig and BL._login_nodig(c, c.tid):
        regels_doen = [r for r in regels_doen if r not in login_nodig]
    else:
        login_nodig = []
    regels_out = []
    if any('authz' in r['bron'] for r in regels_doen):
        klussen.stap(k, 'Instellingen voor apps, tenants en gasten', 0.15)
    samen = B.zet_authz_samen(regels_doen, k, keus)
    for i, r in enumerate(regels_doen):
        klussen.stap(k, f"{r['title']} ({i + 1} van {len(regels_doen)})", 0.15 + 0.7 * i / max(1, len(regels_doen)))
        try:
            tekst = B.zet_of(samen, r, k, keus) or 'Ingesteld.'
            regels_out.append({'k': r['key'], 't': r['title'], 'ok': True, 'text': tekst})
            k.L(f"Tenanthardening {o['title']}: {r['title']}: {tekst}")
        except Exception as e:  # noqa: BLE001 - de rest gaat door
            regels_out.append({'k': r['key'], 't': r['title'], 'ok': False, 'text': str(e)[:400], 'login': isinstance(e, B.HC.RolOntbreekt)})
            log.info('Tenanthardening %s, %s: niet gelukt: %s', topic, r['key'], str(e)[:400])
            k.L(f"FOUT tenanthardening {o['title']}: {r['title']}: {e}")
    for r in login_nodig:
        regels_out.append({'k': r['key'], 't': r['title'], 'ok': False, 'login': True,
                           'text': 'hiervoor moet je inloggen met een beheerder van de klant (Global Administrator).'})
    for r in regels:
        if r['zet'] is None and stand.get(r['key'], {}).get('s') == 'afwijking':
            regels_out.append({'k': r['key'], 't': r['title'], 'ok': None, 'manual': True, 'text': r.get('manual') or 'Handmatig oplossen.'})
    if regels_doen:
        time.sleep(3)
    klussen.stap(k, 'Opnieuw meten', 0.9)
    gelukt = {x['k'] for x in regels_out if x['ok']}
    for sec in (8, 15, 25, 0):   # v2.169.4: Microsoft geeft soms nog even de oude stand door; dan vanzelf opnieuw meten
        na = meten(c, [topic], v)
        nt = na['topics'][0] if na['topics'] else {'s': 'onbekend', 'score': None, 'r': []}
        nog = {x['k']: x['x'] for x in nt['r'] if x['s'] == 'afwijking'}
        if not gelukt & set(nog) or not sec:
            break
        klussen.stap(k, 'Microsoft verwerkt de wijziging nog; zo opnieuw meten', 0.93)
        time.sleep(sec)
    problemen = []
    for x in regels_out:
        if x['ok'] is False:
            problemen.append(f"{x['t']}: {x['text']}")
        elif x['ok'] and x['k'] in nog:
            x['still'] = True
            problemen.append(f"{x['t']}: toegepast, maar Microsoft geeft nog de oude stand door ({nog[x['k']]}) Meet over een paar minuten opnieuw.")
    hand = [x['t'] for x in regels_out if x.get('manual')]
    return {'topic': topic, 'title': o['title'], 'rules': regels_out, 'state': nt['s'], 'score': nt['score'], 'problems': problemen,
            'login': any(x.get('login') for x in regels_out), 'scoreText': pct(nt['score']), 'stateText': STAND_NL.get(nt['s'], nt['s']),
            'doneText': f"{sum(x['ok'] is True for x in regels_out)} van {len(regels_doen) + len(login_nodig)}" if regels_doen or login_nodig else 'niets te doen',
            'manualText': ', '.join(hand),
            'after': [{'k': x['k'], 's': x['s'], 'x': x['x']} for x in nt['r']]}


# ------------------------------------------------------------------------------------------------ API
def _uit_stand(st: dict) -> dict:
    topics, v = _keuzes(st)
    kort = lambda x: {'at': x.get('at'), 'by': x.get('by') or '', 'score': x.get('score')} if x else None   # noqa: E731
    return {'topics': topics, 'vars': v, 'hand': st.get('hand') or {}, 'nul': kort(st.get('nul')), 'eind': kort(st.get('eind')),
            'docs': st.get('docs') or {}, 'runs': (st.get('runs') or [])[-8:], 'project': st.get('project'), 'ca': st.get('ca') or {},
            'applied': st.get('applied') or {}, 'changed': st.get('changed')}


@api('th.catalogus')
def th_catalogus(c: Ctx, b: dict) -> dict:
    """Alle onderwerpen met hun keuzes, regels en handmatige stappen (voor het scherm)."""
    uit = []
    for o in HR.ONDERWERPEN:
        alle_regels = []
        for x in o['rules']:
            k = x if isinstance(x, str) else x[0]
            r = HR.PER_SLEUTEL.get(k)
            if r:
                alle_regels.append({'k': k, 't': r['title'], 'what': r['what'], 'lic': [B.LIC_NL.get(y, y) for y in r['lic']], 'canFix': r['zet'] is not None,
                                    'cond': '' if isinstance(x, str) else HR.VOORWAARDE_NL.get(x[1], 'afhankelijk van een keuze')})
        uit.append({'k': o['key'], 'group': o['group'], 't': o['title'], 'short': o['short'], 'func': o['func'], 'notice': o['notice'], 'deps': o['deps'],
                    'vars': o['vars'], 'rules': alle_regels, 'hand': [{'k': h['k'], 't': h['t'], 'where': h['where']} for h in o['hand']]})
    return {'topics': uit, 'groups': HR.GROEPEN}


@api('th.stand')
def th_stand(c: Ctx, b: dict) -> dict:
    try:
        return _uit_stand(lees(c, bool(b.get('fresh'))))
    except ApiFout as e:
        return {**_uit_stand({}), 'error': str(e)}


@api('th.opslaan')
def th_opslaan(c: Ctx, b: dict) -> dict:
    """{topics?, vars?}: keuze van onderwerpen en/of keuzes opslaan (gedeeld met collega's)."""
    def fn(st):
        if 'topics' in b:
            st['topics'] = [t for t in b.get('topics') or [] if t in HR.PER_ONDERWERP]
        if 'vars' in b:
            st['vars'] = HR.schoon({**(st.get('vars') or {}), **(b.get('vars') or {})})
    st = wijzig(c, fn)
    if 'topics' in b:
        c.L(f"Tenanthardening: {len(st.get('topics') or [])} onderwerpen gekozen.")
    return _uit_stand(st)


@api('th.meten')
def th_meten(c: Ctx, b: dict) -> dict:
    """Live meting van de gekozen onderwerpen (verandert niets)."""
    st = lees(c)
    topics, v = _keuzes(st)
    if b.get('topics'):
        topics = [t for t in b['topics'] if t in HR.PER_ONDERWERP]
    if not topics:
        raise ApiFout('Kies eerst de onderwerpen.')
    from . import h_baselines as BL
    m = meten(c, topics, v, bool(b.get('fresh', True)))
    return {**m, 'loginNeeded': any(x['login'] for t in m['topics'] for x in t['r']) and BL._login_nodig(c, c.tid)}


@api('th.hand')
def th_hand(c: Ctx, b: dict) -> dict:
    """{topic, key, done, note}: handmatige stap afvinken (met wie en wanneer)."""
    sleutel = f"{b.get('topic')}:{b.get('key')}"
    stap = next((h for h in (HR.PER_ONDERWERP.get(b.get('topic')) or {'hand': []})['hand'] if h['k'] == b.get('key')), None)
    cijfers = {k: n for k, n in (_CIJFERS.get(c.tid) or {}).items() if stap and k in stap['dekt']}

    def fn(st):
        h = st.setdefault('hand', {})
        if b.get('done'):
            h[sleutel] = {'done': True, 'by': _ik(c), 'at': _nu(), 'note': str(b.get('note') or '')[:300], **({'cijfers': cijfers} if cijfers else {})}
        else:
            h.pop(sleutel, None)
    st = wijzig(c, fn)
    _MEET_CACHE.clear()
    return _uit_stand(st)


@api('th.inrichten')
def th_inrichten(c: Ctx, b: dict) -> dict:
    """{topics?, rules?}: klus die de gekozen (of alle) onderwerpen inricht, na elkaar. Voorwaardelijke toegang alleen rapporterend."""
    st = lees(c, True)
    topics, v = _keuzes(st)
    if b.get('topics'):
        topics = [t for t in b['topics'] if t in topics]
    if not topics:
        raise ApiFout('Kies eerst de onderwerpen.')
    alleen = [str(x) for x in b.get('rules') or []] or None
    door = _ik(c)

    def een(sub: Ctx, t: str) -> dict:
        r = inrichten_onderwerp(sub, t, v, alleen)
        try:
            def fn(s):
                ap = s.setdefault('applied', {})
                for x in r['rules']:
                    ap[x['k']] = {'at': _nu(), 'by': door, 'ok': x['ok'], 'text': x['text'][:300], **({'login': True} if x.get('login') else {})}
                runs = s.setdefault('runs', [])
                runs.append({'at': _nu(), 'by': door, 'topic': t, 'ok': sum(x['ok'] is True for x in r['rules']),
                             'fail': sum(x['ok'] is False for x in r['rules']), 'state': r['state']})
                s['runs'] = runs[-40:]
            wijzig(sub, fn)
        except ApiFout as e:
            sub.L(f'Tenanthardening: uitkomst niet opgeslagen: {e}')
        return r
    _MEET_CACHE.clear()
    return klussen.start(c, 'Tenanthardening inrichten', topics, een, lambda t: HR.PER_ONDERWERP[t]['title'], tegelijk=1)


@api('th.ca.aan')
def th_ca_aan(c: Ctx, b: dict) -> dict:
    """Voorwaardelijke toegang van 'Alleen rapporteren' naar 'Aan' (zelfde als Baselines: noodaccount eerst uitgesloten, Security Defaults uit)."""
    try:
        r = API['bl.aanzetten'](c, {'tid': c.tid, 'exclude': b.get('exclude') or [], 'noBreakglass': bool(b.get('noBreakglass'))})
    except ApiFout as e:
        if 'geen noodaccount gevonden' not in str(e):
            raise
        raise ApiFout('Er is geen noodaccount gevonden bij deze klant. Maak dat eerst aan, of zet dit beleid aan via Baselines: daar kun je zelf een '
                      'beheeraccount kiezen dat altijd kan blijven aanmelden.') from None
    door = _ik(c)
    wijzig(c, lambda s: s.__setitem__('ca', {'at': _nu(), 'by': door}))
    _MEET_CACHE.clear()
    return r or {}


@api('th.klantlogin')
def th_klantlogin(c: Ctx, b: dict) -> dict:
    return API['bl.klantlogin'](c, {'tid': c.tid})


@api('th.project')
def th_project(c: Ctx, b: dict) -> dict:
    """{projectId, name}: deze tenanthardening hoort bij een Autotask-project (kompas en documenten); leeg = loskoppelen."""
    pid = b.get('projectId')
    st = wijzig(c, lambda s: s.__setitem__('project', {'id': int(pid), 'name': str(b.get('name') or '')[:120]} if pid else None))
    return _uit_stand(st)


# ------------------------------------------------------------------------------------------------ documenten
def _pdf_maak(c: Ctx, soort: str, data: bytes) -> dict:
    from . import h_hardening_pdf as P
    from .h_rapport import _openen
    pad = P.opslaan(data, soort, getattr(c.t, 'naam', '') or 'klant')
    c.L(f'Tenanthardening: {P.TITEL[soort]} opgeslagen: {pad}')
    _openen(pad)
    door = _ik(c)
    try:
        wijzig(c, lambda s: s.setdefault('docs', {}).__setitem__(soort, {'at': _nu(), 'by': door, 'file': pad.name}))
    except ApiFout as e:
        log.info('Tenanthardening: document niet vastgelegd: %s', e)
    _project_bijlage(c, pad)
    return {'path': str(pad), 'file': pad.name}


def _project_bijlage(c: Ctx, pad) -> None:
    """Hoort de tenanthardening bij een project, dan gaat het document ook als bijlage in het Autotask-project (lukt dat niet: alleen loggen)."""
    try:
        st = lees(c)
        pid = (st.get('project') or {}).get('id')
        if not pid:
            return
        import base64

        from . import h_autotask as A
        at = A._at()
        body = {'title': pad.stem[:100], 'publish': 1, 'attachmentType': 'FILE_ATTACHMENT', 'fullPath': pad.name,
                'data': base64.b64encode(pad.read_bytes()).decode()}
        at.req('POST', f'Projects/{pid}/Attachments', body)
        c.L(f'Tenanthardening: {pad.name} als bijlage in het project gezet.')
    except Exception as e:  # noqa: BLE001
        log.info('Tenanthardening: bijlage in project niet gelukt: %s', e)


def _klaar_voor(c: Ctx) -> tuple[dict, list[str], dict]:
    st = lees(c, True)
    topics, v = _keuzes(st)
    if not topics:
        raise ApiFout('Kies eerst de onderwerpen.')
    return st, topics, _klantkeuzes(_klant(c), topics, v)


@api('th.nulmeting')
def th_nulmeting(c: Ctx, b: dict) -> dict:
    """Vers meten, vastleggen als nulmeting (vervangt een eerdere) en de PDF maken."""
    from . import h_hardening_pdf as P
    st, topics, v = _klaar_voor(c)
    m = meten(c, topics, v)
    kort = compact(m, c)
    wijzig(c, lambda s: s.__setitem__('nul', kort))
    uit = _pdf_maak(c, 'nul', P.nulmeting(getattr(c.t, 'naam', ''), m, v, topics, _ik(c)))
    return {**uit, 'score': m['score'], 'state': _uit_stand(lees(c, True))}


@api('th.ontwerp')
def th_ontwerp(c: Ctx, b: dict) -> dict:
    """{kind: fo|to}: functioneel of technisch ontwerp (PDF) uit de gekozen onderwerpen, keuzes en de nulmeting."""
    from . import h_hardening_pdf as P
    soort = b.get('kind') if b.get('kind') in ('fo', 'to') else 'fo'
    st, topics, v = _klaar_voor(c)
    data = P.ontwerp(soort, getattr(c.t, 'naam', ''), topics, v, st.get('nul'), _ik(c))
    return {**_pdf_maak(c, soort, data), 'state': _uit_stand(lees(c, True))}


@api('th.oplevering')
def th_oplevering(c: Ctx, b: dict) -> dict:
    """Eindmeting (vers) vastleggen en het opleverdocument maken (PDF)."""
    from . import h_hardening_pdf as P
    st, topics, v = _klaar_voor(c)
    m = meten(c, topics, v)
    kort = compact(m, c)
    wijzig(c, lambda s: s.__setitem__('eind', kort))
    st = lees(c, True)
    data = P.oplevering(getattr(c.t, 'naam', ''), m, v, topics, st, _ik(c))
    return {**_pdf_maak(c, 'opl', data), 'score': m['score'], 'state': _uit_stand(lees(c, True))}


@api('th.eindrapport')
def th_eindrapport(c: Ctx, b: dict) -> dict:
    """Eindrapport: vers meten (wordt de eindmeting) en vergelijken met de nulmeting (PDF)."""
    from . import h_hardening_pdf as P
    st, topics, v = _klaar_voor(c)
    m = meten(c, topics, v)
    kort = compact(m, c)
    wijzig(c, lambda s: s.__setitem__('eind', kort))
    verg = vergelijk(st.get('nul'), m)
    data = P.eindrapport(getattr(c.t, 'naam', ''), m, verg, v, topics, lees(c, True), _ik(c))
    return {**_pdf_maak(c, 'eind', data), 'score': m['score'], 'scoreWas': verg['scoreWas'], 'better': len(verg['better']),
            'worse': len(verg['worse']), 'open': len(verg['open']), 'state': _uit_stand(lees(c, True))}
