"""Baselines (v2.162, Beveiliging > Baselines): standaardinrichtingen voor alle klanten meten, toewijzen en uitrollen (vervangt Inforcer).

- Een baseline = een set regels met een gewicht (1-3). Soorten:
  - pakket: Basis, Extra Veilig en Extra Veilig++ (zelfde namen als de offerte);
  - norm: NIS2, NEN 7510 en het IBP-normenkader (h_baselinenormen; met normverwijzing per regel en organisatorische punten om per klant af
    te vinken, die niet in de technische score tellen);
  - eigen: zelf samengesteld uit de catalogus en/of vastgelegd bij een voorbeeldklant. Vastgelegde policies (voorwaardelijke toegang,
    Intune-instellingen, naleving, profielen, beheersjablonen; h_baselinebeleid) zijn regels 'pol:<baseline>:<soort>:<naam>'; de inhoud staat
    versleuteld in SharePoint (h_baselinebestand, sjablonen/<baseline>.bin), de rest gedeeld in 'baselines'.eigen.
- Elke regel heeft een licentie-eis: wat de licentie van de klant niet kan, is 'niet in licentie' en telt niet mee in de score.
- Toewijzen gaat handmatig per klant (gedeeld 'baselines': {toewijzing: {tid: {baselines, name, by, at}}, geaccepteerd: {tid: {regel:
  {reason, by, at}}}, eigen: {...}, handmatig: {tid: {baseline: {punt: {done, note, by, at}}}}}). Een geaccepteerde afwijking telt als in orde.
- Metingen gedeeld per klant, compact (alleen de stand per regel), verdeeld over 16 items 'baselines-metingen-<0..f>'.
- Score per baseline: gewogen ok=1, rapport=0,5, afwijking=0, geaccepteerd=1; niet in licentie en onbekend tellen niet mee.
- Uitrollen en herstellen: altijd met een klik (per klant of in bulk), eerst een voorbeeld; nooit automatisch (keuze Justdata: te
  foutgevoelig). Voorwaardelijke toegang begint altijd als 'Alleen rapporteren' (dat blokkeert niemand, dus ook zonder noodaccount) en sluit het
  noodaccount en de GDAP-beheerders uit; pas bij het aanzetten (`bl.aanzetten`) is een noodaccount of een bewuste keuze nodig. Na 7 dagen toont `bl.rapportcheck` wie geblokkeerd zou
  worden; `bl.aanzetten` zet het aan (en Security Defaults uit). Afwijkingen geven GEEN tickets (keuze Justdata).
NIET getest met een echte klant.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from . import h_baselinebeleid as BL
from . import h_baselinenormen as N
from . import h_baselineregels as B
from . import h_m365standaard as M
from . import klussen
from .clients import ApiFout, Draden
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth

log = logging.getLogger('m365beheer')
OPSLAG = 'baselines'
METING = 'baselines-metingen-'
WAARDE = {'ok': 1.0, 'geaccepteerd': 1.0, 'rapport': 0.5, 'afwijking': 0.0}
KORT = {'ok': 'o', 'afwijking': 'a', 'rapport': 'r', 'onbekend': 'u'}
LANG = {v: k for k, v in KORT.items()}
# Afwijkingen die echt aandacht vragen (rood in het overzicht en de historie; geen tickets)
ERNSTIG = {'ca_mfa', 'ca_admin', 'ca_legacy', 'sd', 'ual', 'sp_anoniem', 'od_anoniem', 'doorsturen', 'ga_aantal', 'consent'}

# ------------------------------------------------------------------------------------------------ pakketten
_BASIS = {
    'sd': 3, 'ca_mfa': 3, 'ca_admin': 3, 'ca_legacy': 3, 'authenticator': 2, 'nood': 3, 'ga_aantal': 2,
    'consent': 3, 'apps_maken': 2, 'tenants_maken': 1, 'gast_uitnodigen': 1,
    'ual': 3, 'postvakaudit': 2, 'doorsturen': 3, 'bijlagen': 2, 'extern_label': 1, 'dkim': 2, 'modern_auth': 2, 'mailtips': 1,
    'zap_spam': 1, 'zap_phish': 2, 'hc_spam': 1, 'hc_phish': 2, 'spf': 2, 'dmarc': 2,
    'sp_anoniem_verloop': 2, 'sp_linktype': 2,
    'in_office': 1, 'in_edge': 1, 'in_onedrive': 2, 'in_officebeleid': 1, 'in_bitlocker': 3,
}
_VEILIG = {
    **_BASIS,
    'wachtwoord': 1, 'gast_rechten': 1, 'uitgaand': 2, 'phish_actie': 2, 'bulk': 1, 'spoof': 2, 'opslag_owa': 1,
    'phish_drempel': 2, 'postvakintel': 1, 'imitatie': 2, 'safelinks': 3, 'safeattach': 3, 'atp_bestanden': 2,
    'sp_anoniem': 2, 'od_anoniem': 2, 'sp_doordelen': 1, 'sp_gast_verloop': 1,
    'in_hello': 2, 'in_edgebeleid': 1, 'naleving': 2, 'asr': 2, 'antivirus': 2,
}
_PLUS = {k: v for k, v in _VEILIG.items() if k != 'asr'} | {
    'asr_streng': 3, 'ca_apparaat': 3, 'ca_beheersessie': 2, 'sms_uit': 2, 'smtp_auth': 2, 'groepen_prive': 1, 'bitlocker_zelf': 1,
}
INGEBOUWD = [
    {'id': 'basis', 'name': 'Basis', 'kind': 'pakket', 'builtin': True, 'rules': _BASIS,
     'desc': 'De basis voor elke klant: MFA, geen toestemming aan vreemde apps, auditlog, mailbeveiliging, veilig delen en de standaardinrichting van '
             'Windows-computers. Werkt ook met Business Basic en Standard.'},
    {'id': 'veilig', 'name': 'Extra Veilig', 'kind': 'pakket', 'builtin': True, 'rules': _VEILIG,
     'desc': 'Basis plus Defender for Office (Safe Links, Safe Attachments, imitatiebescherming), strengere spam- en phishinginstellingen, '
             'geen anonieme links, gasten beperkt, Windows Hello, naleving, ASR-regels en Defender Antivirus.'},
    {'id': 'plus', 'name': 'Extra Veilig++', 'kind': 'pakket', 'builtin': True, 'rules': _PLUS,
     'desc': 'Extra Veilig plus alleen beheerde computers, beheerders vaker aanmelden, geen sms voor MFA, geen SMTP-aanmelding, privé groepen '
             'en strenge ASR-regels. Vooral voor Business Premium.'},
]


def _gewicht(k: str) -> int:
    return _PLUS.get(k) or _VEILIG.get(k) or 2


# ------------------------------------------------------------------------------------------------ regels (catalogus + vastgelegde policies)
_POL: dict[str, dict] = {}   # 'pol:...' -> regel; gevuld door baselines(c)


def R(key: str) -> dict | None:
    return B.PER_SLEUTEL.get(key) or _POL.get(key)


def _is_ca(r: dict) -> bool:
    return r['key'].startswith('ca_') or (r.get('pol') or {}).get('kind') == 'ca'


def _pol_regel(bid: str, e: dict, p: dict) -> dict:
    soort = p['kind']
    titel, product, lic, kort = BL.SOORTEN[soort]
    merkt = ("Nieuw beleid komt eerst als 'Alleen rapporteren'; noodaccount en Justdata-beheerders zijn altijd uitgezonderd." if soort == 'ca' else
             'Geldt voor de apparaten en gebruikers waaraan het in de voorbeeldklant was toegewezen (groepen op naam).' if soort in ('sc', 'cp', 'dc', 'gp')
             else 'Nodig voor het beleid dat deze locatie gebruikt.')
    return {'key': p['key'], 'product': product, 'title': f"{titel}: {p['name']}",
            'what': f"Zelfde {kort} als in de voorbeeldklant{(' (' + e['source'] + ')') if e.get('source') else ''}, uit de baseline '{e['name']}'.",
            'notice': merkt, 'lic': list(lic), 'bron': [], 'meet': None, 'manual': '',
            'zet': None if p.get('skip') else (lambda k, keus, _bid=bid, _key=p['key']: BL.zet(k, _sjabloon(_bid)[_key], keus)),
            'pol': {'bid': bid, 'kind': soort, 'name': p['name'], 'warn': p.get('warn') or [], 'skip': p.get('skip') or ''}}


def baselines(c: Ctx | None = None, d: dict | None = None) -> list[dict]:
    """Alle baselines: pakketten, normenkaders en (met c of d) de eigen baselines."""
    bekend = set(B.PER_SLEUTEL)
    uit = [{**b, 'rules': {k: v for k, v in b['rules'].items() if k in bekend}} for b in INGEBOUWD]
    uit += [{**n, 'rules': {k: v for k, v in n['rules'].items() if k in bekend}} for n in N.normen(_gewicht)]
    if c is not None or d is not None:
        d = d if d is not None else _lees(c)
        for bid, e in sorted((d.get('eigen') or {}).items(), key=lambda x: str(x[1].get('name') or '').lower()):
            regels = {k: int(v) for k, v in (e.get('rules') or {}).items() if k in bekend}
            for p in e.get('policies') or []:
                _POL[p['key']] = _pol_regel(bid, e, p)
                regels[p['key']] = int(p.get('weight') or 2)
            uit.append({'id': bid, 'name': e.get('name') or 'Eigen baseline', 'kind': 'eigen', 'builtin': False, 'desc': e.get('desc') or '',
                        'rules': regels, 'policies': e.get('policies') or [], 'source': e.get('source') or '', 'by': e.get('by') or '',
                        'at': e.get('at') or ''})
    return uit


def _baseline(c: Ctx | None, bid: str, d: dict | None = None) -> dict:
    b = next((x for x in baselines(c, d) if x['id'] == bid), None)
    if not b:
        raise ApiFout('Deze baseline bestaat niet (meer).')
    return b


# ------------------------------------------------------------------------------------------------ opslag
def _lees(c: Ctx) -> dict:
    _zet_auth(c)
    d = GEDEELD.lees_json(OPSLAG, 60)
    return d if isinstance(d, dict) else {}


def _wijzig(c: Ctx, fn) -> dict:
    """Vers lezen, wijzigen en alleen schrijven als niemand er tussendoor iets aan veranderde (anders opnieuw)."""
    _zet_auth(c)
    for poging in range(5):
        w, tag = GEDEELD.lees_vers_tag(OPSLAG)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
        for k in ('toewijzing', 'geaccepteerd', 'eigen', 'handmatig'):
            d.setdefault(k, {})
        fn(d)
        try:
            GEDEELD.schrijf_als(OPSLAG, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return d
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde de baselines tegelijk; probeer het opnieuw.')


def _emmer(tid: str) -> str:
    t = (tid or '0')[:1].lower()
    return METING + (t if t in '0123456789abcdef' else '0')


def _metingen(c: Ctx) -> dict:
    _zet_auth(c)
    uit: dict = {}
    for t in '0123456789abcdef':
        d = GEDEELD.lees_json(METING + t, 120)
        if isinstance(d, dict):
            uit.update(d)
    return uit


def _bewaar_meting(c: Ctx, tid: str, naam: str, f: dict, stand: dict[str, str]) -> dict:
    k = f.get('kan') or {}
    m = {'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'name': naam, 'product': k.get('product') or '',
         'lic': sorted(x for x in ('p1', 'intune', 'mdo', 'exo', 'spo') if k.get(x)), 's': {r: KORT.get(s, 'u') for r, s in stand.items()}}
    titel = _emmer(tid)
    _zet_auth(c)
    for poging in range(5):
        w, tag = GEDEELD.lees_vers_tag(titel)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
        oud = (d.get(tid) or {}).get('s') or {}
        m['s'] = {**oud, **m['s']}   # regels die nu niet gemeten zijn, houden hun vorige stand
        d[tid] = m
        try:
            GEDEELD.schrijf_als(titel, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return m
        except Botsing:
            time.sleep(0.3 * (poging + 1))
    log.info('Baseline-meting %s niet opgeslagen (te veel gelijktijdige wijzigingen)', naam)
    return m


# ------------------------------------------------------------------------------------------------ vastgelegde policies (bestanden)
_SJABLONEN: dict = {}   # bid -> (versie, {key: item})
_sj_lk = threading.Lock()
_VERSIE: dict = {}      # bid -> versie uit 'baselines'.eigen (gezet door _laad)


def _sjabloon(bid: str) -> dict:
    from . import h_baselinebestand as F
    v = _VERSIE.get(bid, '')
    with _sj_lk:
        x = _SJABLONEN.get(bid)
        if x and x[0] == v:
            return x[1]
    d = F.lees(f'sjablonen/{bid}.bin') or {}
    with _sj_lk:
        _SJABLONEN[bid] = (v, d)
    return d


def _laad(c: Ctx, d: dict | None = None) -> dict:
    """Leest de gedeelde stand en registreert de policy-regels van eigen baselines (nodig vóór R() op 'pol:'-sleutels)."""
    d = d if d is not None else _lees(c)
    for bid, e in (d.get('eigen') or {}).items():
        _VERSIE[bid] = str(e.get('v') or '')
    baselines(c, d)
    return d


# ------------------------------------------------------------------------------------------------ score
def _kan_uit(m: dict) -> dict:
    lic = set(m.get('lic') or [])
    return {'p1': 'p1' in lic, 'geen_p1': 'p1' not in lic, 'intune': 'intune' in lic, 'mdo': 'mdo' in lic, 'exo': 'exo' in lic, 'spo': 'spo' in lic}


def status_regel(key: str, stand: str, kan: dict, geacc: dict) -> str:
    regel = R(key)
    if not regel:
        return 'onbekend'
    if B.licentie_mist(regel, kan):
        return 'nvt'
    if stand in ('afwijking', 'rapport') and key in geacc:
        return 'geaccepteerd'
    return stand


def score(b: dict, stand: dict[str, str], kan: dict, geacc: dict) -> dict:
    tel = {'ok': 0, 'afwijking': 0, 'rapport': 0, 'geaccepteerd': 0, 'nvt': 0, 'onbekend': 0}
    som = tot = 0.0
    for key, gewicht in b['rules'].items():
        s = status_regel(key, stand.get(key, 'onbekend'), kan, geacc)
        tel[s] = tel.get(s, 0) + 1
        if s in WAARDE:
            som += gewicht * WAARDE[s]
            tot += gewicht
    return {'score': round(100 * som / tot) if tot else None, 'counts': tel}


def _org(b: dict, hand: dict) -> dict | None:
    """Organisatorische punten van een normenkader: hoeveel afgevinkt."""
    if not b.get('manual'):
        return None
    per = hand.get(b['id']) or {}
    return {'done': sum(1 for p in b['manual'] if (per.get(p['key']) or {}).get('done')), 'total': len(b['manual'])}


def _regel_uit(r: dict) -> dict:
    pol = r.get('pol') or {}
    return {'key': r['key'], 'product': r['product'], 'title': r['title'], 'what': r['what'], 'notice': r['notice'], 'lic': r['lic'],
            'licText': [B.LIC_NL.get(x, x) for x in r['lic']], 'canFix': r['zet'] is not None, 'manual': r['manual'] or pol.get('skip') or '',
            'ca': _is_ca(r), 'policy': pol.get('kind') or '', 'warn': pol.get('warn') or [], 'serious': r['key'] in ERNSTIG}


# ------------------------------------------------------------------------------------------------ meten
def _ctx_klant(c: Ctx, tid: str, naam: str) -> Ctx:
    """Verbinding met een (andere) klant, zonder browserlogin; de voortgang en het logboek gaan naar de klus."""
    if tid == c.tid:
        return c
    from .h_automatisering import _klant_openen
    k = Ctx(c.staat, 'bl', _klant_openen(c.staat, tid, naam).id)
    k._stap = getattr(c, '_stap', None)
    k.log = c.log
    return k


_NAMEN: dict = {}   # tid -> naam (uit het klantenoverzicht van de interface; ook als staat.klanten nog niet geladen is)


def _klanten(c: Ctx, b: dict | None = None) -> list[dict]:
    lijst = [k for k in (b or {}).get('customers') or [] if isinstance(k, dict) and k.get('id')] or list(c.staat.klanten or [])
    for k in lijst:
        _NAMEN[str(k['id'])] = str(k.get('name') or k['id'])
    return lijst


def _naam(c: Ctx, tid: str) -> str:
    return next((str(k.get('name') or '') for k in c.staat.klanten or [] if k.get('id') == tid), '') or _NAMEN.get(tid) or tid


def _toegewezen_sleutels(c: Ctx, d: dict, tid: str) -> list[str]:
    toe = (d.get('toewijzing') or {}).get(tid) or {}
    alle = {x['id']: x for x in baselines(c, d)}
    return sorted({r for bid in toe.get('baselines') or [] if bid in alle for r in alle[bid]['rules']})


def _meten(k: Ctx, sleutels: list[str], extra: set | None = None) -> tuple[dict, dict]:
    """(feiten, {regel: (status, tekst)}) voor deze regels bij deze klant (catalogusregels en vastgelegde policies)."""
    regels = [R(s) for s in sleutels if R(s)]
    vast = [r for r in regels if not r.get('pol')]
    pol = [r for r in regels if r.get('pol')]
    nodig = {b for r in vast for b in r['bron']} | (extra or set())
    f = B.feiten(k, nodig)
    uit: dict = {}
    for r in vast:
        uit[r['key']] = ('onbekend', 'Niet in de licentie van deze klant.') if B.licentie_mist(r, f['kan']) else B.meet(r, f)
    if pol:
        stand = BL.Stand(k)
        for r in pol:
            if B.licentie_mist(r, f['kan']):
                uit[r['key']] = ('onbekend', 'Niet in de licentie van deze klant.')
                continue
            try:
                item = _sjabloon(r['pol']['bid']).get(r['key'])
            except ApiFout as e:
                item, uit[r['key']] = None, ('onbekend', f'De vastgelegde policy kon niet worden gelezen: {e}')
            if item:
                uit[r['key']] = BL.meet(stand, item)
            elif r['key'] not in uit:
                uit[r['key']] = ('onbekend', 'De vastgelegde policy ontbreekt; leg hem opnieuw vast.')
    return f, uit


def meet_klant(c: Ctx, tid: str, sleutels: list[str] | None = None) -> dict:
    """Meet de regels (standaard: die van de toegewezen baselines, anders alle catalogusregels) bij één klant en bewaart de stand."""
    naam = _naam(c, tid)
    k = _ctx_klant(c, tid, naam)
    d = _laad(c)
    if sleutels is None:
        sleutels = _toegewezen_sleutels(c, d, tid) or [r['key'] for r in B.REGELS]
    klussen.stap(k, 'Instellingen lezen', 0.2)
    f, uit = _meten(k, sleutels)
    _net_bevestigd(tid, uit)
    klussen.stap(k, 'Beoordelen', 0.8)
    m = _bewaar_meting(c, tid, naam, f, {s: v[0] for s, v in uit.items()})
    return {'tid': tid, 'name': naam, 'f': f, 'uit': uit, 'meting': m}


# ------------------------------------------------------------------------------------------------ endpoints: catalogus en overzicht
@api('bl.catalogus')
def bl_catalogus(c: Ctx, b: dict) -> dict:
    _laad(c)
    bls = baselines(c)
    pol = [_regel_uit(r) for r in _POL.values() if any(r['key'] in x['rules'] for x in bls)]
    return {'rules': [_regel_uit(r) for r in B.REGELS] + pol, 'baselines': bls, 'products': B.PRODUCTEN, 'licenses': B.LIC_NL,
            'policyKinds': {k: v[0] for k, v in BL.SOORTEN.items()}}


@api('bl.overzicht')
def bl_overzicht(c: Ctx, b: dict) -> dict:
    d = _laad(c)
    toe, acc, hand = d.get('toewijzing') or {}, d.get('geaccepteerd') or {}, d.get('handmatig') or {}
    met = _metingen(c)
    alle = {x['id']: x for x in baselines(c, d)}
    try:
        from .h_baselinebewaking import overzicht_nacht
        nacht = overzicht_nacht(c)
    except Exception as e:  # noqa: BLE001 - bewaking is een extraatje in het overzicht
        log.info('Baselines: nachtstand lezen: %s', e)
        nacht = {}
    klanten = []
    for kl in _klanten(c, b):
        tid = kl.get('id')
        if not tid:
            continue
        t = toe.get(tid) or {}
        m = met.get(tid) or {}
        stand = {r: LANG.get(s, 'onbekend') for r, s in (m.get('s') or {}).items()}
        kan = _kan_uit(m)
        per = []
        for bid in t.get('baselines') or []:
            if bid in alle:
                per.append({'id': bid, 'name': alle[bid]['name'], 'kind': alle[bid]['kind'],
                            **(score(alle[bid], stand, kan, acc.get(tid) or {}) if m else {'score': None, 'counts': {}}),
                            'org': _org(alle[bid], hand.get(tid) or {})})
        afw = sorted({r for bid in t.get('baselines') or [] if bid in alle for r in alle[bid]['rules']
                      if status_regel(r, stand.get(r, 'onbekend'), kan, acc.get(tid) or {}) in ('afwijking', 'rapport')}) if m else []
        n = nacht.get(tid) or {}
        klanten.append({'id': tid, 'name': kl.get('name') or tid, 'domain': kl.get('domain') or '', 'access': bool(kl.get('access', True)),
                        'baselines': per, 'measured': m.get('at') or '', 'product': m.get('product') or '', 'deviations': afw,
                        'serious': [r for r in afw if r in ERNSTIG and stand.get(r) == 'afwijking'],
                        'report': [r for r in afw if stand.get(r) == 'rapport'], 'assignedBy': t.get('by') or '', 'assignedAt': t.get('at') or '',
                        'backup': n.get('backup') or '', 'drift': n.get('new') or [], 'changes': n.get('changes') or 0})
    klanten.sort(key=lambda x: x['name'].lower())
    return {'customers': klanten, 'baselines': [{'id': x['id'], 'name': x['name'], 'kind': x['kind']} for x in alle.values()]}


def _wie(c: Ctx) -> str:
    a = getattr(c.staat, 'auth', None)
    return (getattr(a, 'naam', '') or str(((getattr(a, 'account', None) or {}).get('username')) or '') or 'onbekend')[:80]


def _nu() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@api('bl.toewijzen')
def bl_toewijzen(c: Ctx, b: dict) -> dict:
    """{tids: [...], baselines: [...], mode: 'set'|'add'|'remove'}: baselines handmatig per klant."""
    tids = [str(x) for x in b.get('tids') or [] if x]
    ids = [str(x) for x in b.get('baselines') or [] if x]
    d0 = _laad(c)
    for bid in ids:
        _baseline(c, bid, d0)
    if not tids:
        raise ApiFout('Kies een of meer klanten.')
    modus = b.get('mode') or 'set'

    def wijzig(d):
        for tid in tids:
            oud = (d['toewijzing'].get(tid) or {}).get('baselines') or []
            nieuw = ids if modus == 'set' else sorted(set(oud) | set(ids)) if modus == 'add' else [x for x in oud if x not in ids]
            if nieuw:
                d['toewijzing'][tid] = {'baselines': nieuw, 'name': _naam(c, tid), 'by': _wie(c), 'at': _nu()}
            else:
                d['toewijzing'].pop(tid, None)
    _wijzig(c, wijzig)
    namen = ', '.join(_baseline(c, x, d0)['name'] for x in ids) or 'geen'
    c.L(f"Baselines {'toegewezen' if modus != 'remove' else 'weggehaald'} bij {len(tids)} klant(en): {namen}.")
    return {'ok': True}


@api('bl.accepteer')
def bl_accepteer(c: Ctx, b: dict) -> dict:
    """Een afwijking bewust accepteren (telt dan als in orde), met reden; of weer opheffen (remove)."""
    _laad(c)
    tid, key = str(b.get('tid') or ''), str(b.get('key') or '')
    if not tid or not R(key):
        raise ApiFout('Onbekende klant of regel.')
    reden = str(b.get('reason') or '').strip()
    if not b.get('remove') and len(reden) < 5:
        raise ApiFout('Geef een reden (bijvoorbeeld: klant gebruikt een scanner die SMTP AUTH nodig heeft).')

    def wijzig(d):
        per = d['geaccepteerd'].setdefault(tid, {})
        if b.get('remove'):
            per.pop(key, None)
        else:
            per[key] = {'reason': reden[:300], 'by': _wie(c), 'at': _nu()}
        if not per:
            d['geaccepteerd'].pop(tid, None)
    _wijzig(c, wijzig)
    c.L(f"{_naam(c, tid)}: '{R(key)['title']}' {'weer als afwijking' if b.get('remove') else 'geaccepteerd: ' + reden}.")
    return {'ok': True}


@api('bl.handmatig')
def bl_handmatig(c: Ctx, b: dict) -> dict:
    """Organisatorisch punt van een normenkader afvinken: {tid, baseline, key, done, note}."""
    tid, bid, key = str(b.get('tid') or ''), str(b.get('baseline') or ''), str(b.get('key') or '')
    norm = next((x for x in baselines() if x['id'] == bid and x.get('manual')), None)
    if not tid or not norm or not any(p['key'] == key for p in norm['manual']):
        raise ApiFout('Onbekend punt.')

    item = {'done': bool(b.get('done')), 'note': str(b.get('note') or '')[:300], 'by': _wie(c), 'at': _nu()}

    def wijzig(d):
        d['handmatig'].setdefault(tid, {}).setdefault(bid, {})[key] = item
    _wijzig(c, wijzig)
    titel = next(p['title'] for p in norm['manual'] if p['key'] == key)
    c.L(f"{_naam(c, tid)}, {norm['name']}: '{titel}' {'afgevinkt' if b.get('done') else 'weer open'}.")
    return {'ok': True, 'item': item}


@api('bl.meten')
def bl_meten(c: Ctx, b: dict) -> dict:
    """Meten als achtergrondklus over de gekozen klanten (standaard: alle klanten met een baseline)."""
    toe = _laad(c).get('toewijzing') or {}
    tids = [str(x) for x in b.get('tids') or [] if x] or list(toe)
    if not tids:
        raise ApiFout('Er zijn nog geen klanten met een baseline. Wijs eerst baselines toe.')

    def een(sub: Ctx, tid: str) -> dict:
        r = meet_klant(sub, tid)
        afw = sum(1 for s, _ in r['uit'].values() if s in ('afwijking', 'rapport'))
        return {'tid': tid, 'deviations': afw, 'product': r['meting'].get('product')}
    return klussen.start(c, 'Baselines meten', tids, een, lambda t: _naam(c, t), tegelijk=4)


@api('bl.klant')
def bl_klant(c: Ctx, b: dict) -> dict:
    """Alle regels van de toegewezen baselines (of een gekozen baseline) bij één klant, live gemeten, met uitleg."""
    tid = str(b.get('tid') or c.tid or '')
    d = _laad(c)
    acc = (d.get('geaccepteerd') or {}).get(tid) or {}
    hand = (d.get('handmatig') or {}).get(tid) or {}
    toe = ((d.get('toewijzing') or {}).get(tid) or {}).get('baselines') or []
    ids = [str(b['baseline'])] if b.get('baseline') else toe
    bls = [_baseline(c, x, d) for x in ids]
    sleutels = sorted({r for x in bls for r in x['rules']}) or [r['key'] for r in B.REGELS]
    r = meet_klant(c, tid, sleutels)
    k = r['f']['kan']
    log.info('Baseline gemeten: %s', '; '.join(f'{x}={s} ({t[:110]})' for x, (s, t) in r['uit'].items() if s != 'ok' and not B.licentie_mist(R(x), k)) or 'alles in orde')
    regels = []
    login = _login_nodig(c, tid)
    for key in sleutels:
        regel = R(key)
        if not regel or key not in r['uit']:
            continue
        s, tekst = r['uit'][key]
        st = status_regel(key, s, k, acc)
        regels.append({**_regel_uit(regel), 'status': st, 'text': tekst if st != 'nvt' else
                       f"Niet in de licentie van deze klant (nodig: {', '.join(B.LIC_NL.get(x, x) for x in B.licentie_mist(regel, k))}).",
                       'login': login and st == 'afwijking' and _vraagt_login(regel),
                       'applied': _toegepast(tid, key, st), 'accepted': acc.get(key), 'weight': max((x['rules'].get(key, 0) for x in bls), default=1),
                       'baselines': [x['id'] for x in bls if key in x['rules']],
                       'refs': {x['id']: x['refs'][key] for x in bls if key in (x.get('refs') or {})}})
    stand = {x['key']: (x['status'] if x['status'] not in ('nvt', 'geaccepteerd') else r['uit'][x['key']][0]) for x in regels}
    handmatig = [{'baseline': x['id'], 'baselineName': x['name'],
                  'items': [{**p, **{k2: v for k2, v in ((hand.get(x['id']) or {}).get(p['key']) or {}).items()}} for p in x['manual']]}
                 for x in bls if x.get('manual')]
    return {'tid': tid, 'name': r['name'], 'product': k.get('product'), 'license': {x: bool(k.get(x)) for x in ('p1', 'intune', 'mdo', 'exo', 'spo')},
            'assigned': toe, 'baselines': [{'id': x['id'], 'name': x['name'], 'kind': x['kind'], **score(x, stand, k, acc), 'org': _org(x, hand)} for x in bls],
            'rules': regels, 'errors': r['f'].get('_fout') or {}, 'breakglass': M._noodaccounts(r['f'].get('users') or []) if r['f'].get('users') else None,
            'premiumAdds': _premium_extra(bls, k), 'manual': handmatig}


def _premium_extra(bls: list[dict], k: dict) -> list[str]:
    """Wat Business Premium bij deze klant zou toevoegen (regels die nu niet in de licentie zitten)."""
    uit = set()
    for x in bls:
        for key in x['rules']:
            r = R(key)
            if r and B.licentie_mist(r, k) and not set(B.licentie_mist(r, k)) - {'p1', 'intune', 'mdo'}:
                uit.add(r['title'])
    return sorted(uit)


# ------------------------------------------------------------------------------------------------ eigen baselines
def _nieuw_id() -> str:
    return 'eb' + uuid.uuid4().hex[:10]


def _pol_sleutel(bid: str, soort: str, naam: str) -> str:
    return f"pol:{bid}:{soort}:{hashlib.sha1(naam.encode('utf-8')).hexdigest()[:10]}"


def _rechten_eigen(c: Ctx) -> None:
    from .rechten import is_justdata
    if not is_justdata(c.staat):
        raise ApiFout('Eigen baselines zijn alleen beschikbaar met een Justdata-login.')


@api('bl.eigen.opslaan')
def bl_eigen_opslaan(c: Ctx, b: dict) -> dict:
    """{id?, name, desc, rules: {regel: gewicht}, policies?: {sleutel: gewicht}}: eigen baseline maken of wijzigen. Policies die niet meer in
    'policies' staan, gaan eruit (alleen als 'policies' is meegegeven)."""
    _rechten_eigen(c)
    naam = str(b.get('name') or '').strip()[:80]
    if len(naam) < 2:
        raise ApiFout('Geef de baseline een naam.')
    if naam.lower() in {x['name'].lower() for x in INGEBOUWD} | {n['name'].lower() for n in N.normen(_gewicht)}:
        raise ApiFout('Deze naam is al in gebruik door een ingebouwde baseline.')
    regels = {str(k): max(1, min(3, int(v or 1))) for k, v in (b.get('rules') or {}).items() if k in B.PER_SLEUTEL}
    bid = str(b.get('id') or '') or _nieuw_id()
    pols = b.get('policies')

    def wijzig(d):
        e = d['eigen'].get(bid)
        if b.get('id') and not e:
            raise ApiFout('Deze baseline bestaat niet (meer).')
        e = e or {'by': _wie(c), 'at': _nu(), 'policies': [], 'v': ''}
        if any(x.get('name', '').lower() == naam.lower() for i, x in d['eigen'].items() if i != bid):
            raise ApiFout('Er is al een eigen baseline met deze naam.')
        e.update({'name': naam, 'desc': str(b.get('desc') or '')[:500], 'rules': regels, 'changedBy': _wie(c), 'changedAt': _nu()})
        if isinstance(pols, dict):
            e['policies'] = [{**p, 'weight': max(1, min(3, int(pols[p['key']] or 2)))} for p in e.get('policies') or [] if p['key'] in pols]
        if not e['rules'] and not e['policies']:
            raise ApiFout('Kies minstens één onderdeel.')
        d['eigen'][bid] = e
    _wijzig(c, wijzig)
    c.L(f"Eigen baseline '{naam}' opgeslagen ({len(regels)} onderdelen uit de catalogus).")
    return {'id': bid}


@api('bl.eigen.weg')
def bl_eigen_weg(c: Ctx, b: dict) -> dict:
    _rechten_eigen(c)
    bid = str(b.get('id') or '')
    naam = {}

    def wijzig(d):
        e = d['eigen'].pop(bid, None)
        if not e:
            raise ApiFout('Deze baseline bestaat niet (meer).')
        naam['n'] = e.get('name')
        for tid, t in list(d['toewijzing'].items()):
            t['baselines'] = [x for x in t.get('baselines') or [] if x != bid]
            if not t['baselines']:
                d['toewijzing'].pop(tid)
    _wijzig(c, wijzig)
    try:
        from . import h_baselinebestand as F
        F.weg(f'sjablonen/{bid}.bin')
    except Exception as e:  # noqa: BLE001 - het bestand opruimen is een extraatje
        log.info('Baseline-sjabloon verwijderen: %s', e)
    for k in [k for k in _POL if k.startswith(f'pol:{bid}:')]:
        _POL.pop(k, None)
    c.L(f"Eigen baseline '{naam.get('n')}' verwijderd (ook bij de klanten weggehaald).")
    return {'ok': True}


@api('bl.vastleggen.lijst')
def bl_vastleggen_lijst(c: Ctx, b: dict) -> dict:
    """Wat er bij een voorbeeldklant vast te leggen is: de catalogusregels met hun stand (wat in orde is, kan mee) en alle policies."""
    _rechten_eigen(c)
    tid = str(b.get('tid') or '')
    if not tid:
        raise ApiFout('Kies een voorbeeldklant.')
    k = _ctx_klant(c, tid, _naam(c, tid))
    f, uit = _meten(k, [r['key'] for r in B.REGELS])
    regels = [{'key': r['key'], 'title': r['title'], 'product': r['product'], 'status': 'nvt' if B.licentie_mist(r, f['kan']) else uit[r['key']][0],
               'text': uit[r['key']][1], 'weight': _gewicht(r['key'])} for r in B.REGELS]
    return {'tid': tid, 'name': _naam(c, tid), 'product': f['kan'].get('product') or '', 'rules': regels,
            'policies': BL.beschikbaar(k, f['kan']), 'kinds': {k2: v[0] for k2, v in BL.SOORTEN.items()}}


@api('bl.vastleggen')
def bl_vastleggen(c: Ctx, b: dict) -> dict:
    """{tid, id?, name, desc, rules: {regel: gewicht}, policies: [{kind, id}]}: baseline vastleggen uit een voorbeeldklant (klus).
    Met id: de gekozen policies komen bij die eigen baseline (zelfde soort en naam = vervangen)."""
    _rechten_eigen(c)
    tid = str(b.get('tid') or '')
    gekozen = [(str(p.get('kind')), str(p.get('id'))) for p in b.get('policies') or [] if p.get('kind') in BL.SOORTEN and p.get('id')]
    if not tid or (not gekozen and not b.get('rules')):
        raise ApiFout('Kies een voorbeeldklant en wat je wilt vastleggen.')
    bron = _naam(c, tid)

    def een(sub: Ctx, _t: str) -> dict:
        from . import h_baselinebestand as F
        k = _ctx_klant(sub, tid, bron)
        bid = str(b.get('id') or '') or _nieuw_id()
        items, fouten = {}, []

        def leg(p):
            try:
                return BL.vastleggen(k, p[0], p[1]), None
            except Exception as e:  # noqa: BLE001 - één policy mag de rest niet tegenhouden
                return None, f'{BL.SOORTEN[p[0]][0]}: {str(e)[:200]}'
        with Draden(max_workers=4) as ex:
            for i, (it, fout) in enumerate(ex.map(leg, gekozen)):
                klussen.stap(k, f'Vastleggen {i + 1} van {len(gekozen)}', 0.1 + 0.7 * i / max(1, len(gekozen)))
                if fout:
                    fouten.append(fout)
                elif it:
                    items[_pol_sleutel(bid, it['kind'], it['name'] + (f"|{it['sub']}" if it.get('sub') else ''))] = it
        klussen.stap(k, 'Opslaan', 0.9)
        bestaand = (F.lees(f'sjablonen/{bid}.bin') or {}) if b.get('id') else {}
        alle = {**bestaand, **items}
        versie = uuid.uuid4().hex[:8]
        F.schrijf(f'sjablonen/{bid}.bin', alle)
        meta = [{'key': key, 'kind': it['kind'], 'name': it['name'], 'fp': it['fp'], 'warn': it.get('warn') or [], 'skip': it.get('skip') or '',
                 'weight': 3 if it['kind'] == 'ca' else 2} for key, it in items.items()]

        def wijzig(d):
            e = d['eigen'].get(bid)
            if b.get('id') and not e:
                raise ApiFout('Deze baseline bestaat niet (meer).')
            if not e:
                naam = str(b.get('name') or '').strip()[:80] or f'Zoals {bron}'
                e = {'name': naam, 'desc': str(b.get('desc') or '')[:500], 'rules': {}, 'policies': [], 'by': _wie(c), 'at': _nu(), 'source': bron}
            e['rules'] = {**(e.get('rules') or {}), **{str(r): max(1, min(3, int(w or 1))) for r, w in (b.get('rules') or {}).items() if r in B.PER_SLEUTEL}}
            nieuw = {m['key'] for m in meta}
            weight = {p['key']: p.get('weight') for p in e.get('policies') or []}
            e['policies'] = [p for p in e.get('policies') or [] if p['key'] not in nieuw] + [{**m, 'weight': weight.get(m['key']) or m['weight']} for m in meta]
            e['v'], e['changedBy'], e['changedAt'] = versie, _wie(c), _nu()
            d['eigen'][bid] = e
        _wijzig(c, wijzig)
        _VERSIE[bid] = versie
        with _sj_lk:
            _SJABLONEN[bid] = (versie, alle)
        k.L(f"Baseline vastgelegd uit {bron}: {len(items)} policies, {len(b.get('rules') or {})} onderdelen uit de catalogus.")
        for fout in fouten:
            k.L('FOUT ' + fout)
        if fouten and not items and not b.get('rules'):
            raise ApiFout('; '.join(fouten)[:400])
        waarsch = sorted({w for it in items.values() for w in it.get('warn') or []})
        return {'id': bid, 'n': f'{len(items)} policies', 'warnText': ' '.join(waarsch)[:400], 'problems': fouten}
    return klussen.start(c, 'Baseline vastleggen', [tid], een, lambda t: bron, tegelijk=1)


INHOUD = ('body', 'assign', 'acties', 'defs', 'locs', 'rules', 'apps', 'appnames', 'filters')


@api('bl.beleid')
def bl_beleid(c: Ctx, b: dict) -> dict:
    """Inhoud van een vastgelegde policy (zoals in de baseline), om te bekijken."""
    _laad(c)
    r = R(str(b.get('key') or ''))
    if not r or not r.get('pol'):
        raise ApiFout('Onbekende policy.')
    it = _sjabloon(r['pol']['bid']).get(r['key'])
    if not it:
        raise ApiFout('De vastgelegde policy ontbreekt; leg hem opnieuw vast.')
    return {'title': r['title'], 'kind': it['kind'], 'name': it['name'], 'content': {k: v for k, v in it.items() if k in INHOUD},
            'warn': it.get('warn') or [], 'skip': it.get('skip') or ''}


# ------------------------------------------------------------------------------------------------ uitrollen en herstellen
def _plan_klant(c: Ctx, tid: str, sleutels: list[str]) -> dict:
    """Wat er bij deze klant zou veranderen (live gemeten): te zetten, handmatig, al goed, niet in licentie."""
    r = meet_klant(c, tid, sleutels)
    k, f = r['f']['kan'], r['f']
    nood = M._noodaccounts(f.get('users') or []) if 'users' in f else None
    plan = {'change': [], 'manual': [], 'ok': [], 'nvt': [], 'unknown': [], 'report': [], 'login': []}
    login = _login_nodig(c, tid)
    for key in sleutels:
        regel = R(key)
        if not regel or key not in r['uit']:
            continue
        s, tekst = r['uit'][key]
        if B.licentie_mist(regel, k):
            plan['nvt'].append(key)
        elif s == 'ok':
            plan['ok'].append(key)
        elif s == 'rapport':
            plan['report'].append(key)
        elif regel['zet'] is None:
            plan['manual'].append({'key': key, 'text': tekst, 'how': regel['manual'] or (regel.get('pol') or {}).get('skip') or ''})
        elif s == 'onbekend' and key not in ('naleving', 'asr', 'asr_streng', 'antivirus') and not regel.get('pol'):
            plan['unknown'].append({'key': key, 'text': tekst})
        else:
            plan['login' if login and _vraagt_login(regel) else 'change'].append({'key': key, 'text': tekst})
    return {'tid': tid, 'name': r['name'], 'product': k.get('product'), 'plan': plan,
            'breakglass': nood, 'sd': f.get('sd'), 'p1': bool(k.get('p1'))}


def _sleutels_per_klant(c: Ctx, b: dict, tids: list[str], alleen_zet: bool) -> dict[str, list[str]]:
    """{tid: regels}: de gekozen regels voor alle klanten, of (assigned) per klant de regels van de toegewezen baselines."""
    d = _laad(c)
    if b.get('assigned'):
        acc = d.get('geaccepteerd') or {}   # bewust geaccepteerde afwijkingen blijven zoals ze zijn
        uit = {t: [s for s in _toegewezen_sleutels(c, d, t) if R(s) and s not in (acc.get(t) or {}) and (not alleen_zet or R(s)['zet'] is not None)]
               for t in tids}
        return {t: s for t, s in uit.items() if s}
    sleutels = [s for s in b.get('rules') or [] if R(s) and (not alleen_zet or R(s)['zet'] is not None)]
    return {t: sleutels for t in tids} if sleutels else {}


@api('bl.voorbeeld')
def bl_voorbeeld(c: Ctx, b: dict) -> dict:
    """Stap 'Bevestigen' van uitrollen/herstellen: per klant live meten wat er zou veranderen (verandert zelf niets).
    {tids, rules} of {tids, assigned: true} (per klant de toegewezen baselines)."""
    tids = [str(x) for x in b.get('tids') or [] if x]
    per = _sleutels_per_klant(c, b, tids, False)
    if not tids or not per:
        raise ApiFout('Kies klanten en onderdelen (of klanten met een baseline).')

    def plan(sub, t):
        s = per.get(t) or []
        if any(_is_ca(R(x)) for x in s):
            s = sorted(set(s) | {'nood'})   # noodaccount altijd mee bekijken bij voorwaardelijke toegang
        return _plan_klant(sub, t, s)
    return klussen.start(c, 'Baselines: wat verandert er', [t for t in tids if t in per], plan, lambda t: _naam(c, t), tegelijk=4)


# v2.163.2: wat er vandaag is toegepast maar (nog) niet goed gemeten is: (klant, regel) -> {at, ts, text, error, login}. Alleen in het geheugen.
_TOEGEPAST: dict = {}
NAKIJKEN = (3, 6, 10)   # seconden tussen de controles na het toepassen: Microsoft geeft soms nog even de oude stand
WACHT = {'ual': 'Microsoft doet er tot een uur over voordat het auditlog als aan wordt gemeld.'}


_BEVESTIGD: dict = {}   # (tid, regel) -> (tijd, stand, tekst): net na het toepassen door Microsoft bevestigd
BEVESTIGD_SEC = 600


def _net_bevestigd(tid: str, uit: dict) -> None:
    """Microsoft werkt met meerdere kopieën: een andere kopie kan vlak na een bevestigde wijziging nog even de oude stand geven. Dan telt de
    bevestiging (10 minuten), zodat een punt niet terugspringt in de score en de lijst."""
    for key, (s, _) in list(uit.items()):
        b = _BEVESTIGD.get((tid, key))
        if not b:
            continue
        if time.time() - b[0] > BEVESTIGD_SEC:
            _BEVESTIGD.pop((tid, key), None)
        elif s == 'afwijking' or (s == 'rapport' and b[1] == 'ok'):
            uit[key] = (b[1], b[2])


def vergeet_bevestigd(tid: str) -> None:
    """Na terugzetten van een back-up telt alleen nog wat er echt gemeten wordt."""
    for x in [x for x in _BEVESTIGD if x[0] == tid]:
        _BEVESTIGD.pop(x, None)


def _nakijken(k: Ctx, sleutels: list[str], goed: tuple = ('ok', 'rapport')) -> dict:
    """De net toegepaste regels opnieuw meten tot alles goed staat (of de tijd om is). Geeft {regel: (stand, tekst)} van de laatste meting."""
    uit: dict = {}
    nog = [s for s in sleutels if s not in WACHT]
    for i, sec in enumerate(NAKIJKEN):
        if not nog:
            break
        klussen.stap(k, f"Controleren of het bij Microsoft goed staat{f' ({i + 1}e keer)' if i else ''}", 0.9)
        time.sleep(sec)
        try:
            uit.update(_meten(k, nog)[1])
        except Exception as e:  # noqa: BLE001 - de laatste meting hierna telt
            log.info('Baseline nakijken: %s', e)
            continue
        nog = [s for s in nog if uit.get(s, ('onbekend',))[0] not in goed]
    return uit


def _gegroepeerd(paren: list[tuple[str, str]]) -> list[str]:
    """Meldingen (titel, tekst) met dezelfde tekst samen op één regel: 'titel, titel: tekst'."""
    per: dict = {}
    for titel, tekst in paren:
        per.setdefault(tekst, []).append(titel)
    return [f"{', '.join(titels)}: {tekst}" for tekst, titels in per.items()]


def _toegepast(tid: str, key: str, stand: str) -> dict | None:
    """Voor het klantscherm: is deze regel vandaag al toegepast, en waarom staat hij dan nog open?"""
    t = _TOEGEPAST.get((tid, key))
    if not t or stand not in ('afwijking', 'onbekend') or time.time() - t['ts'] > 86400:
        _TOEGEPAST.pop((tid, key), None)
        return None
    return {x: t[x] for x in ('at', 'text', 'error', 'login')}


@api('bl.klantlogin')
def bl_klantlogin(c: Ctx, b: dict) -> dict:
    """Inloggen (browser) met een beheeraccount van de klant, voor instellingen waar de GDAP-rol voor ontbreekt. Alleen in het geheugen, deze sessie."""
    tid = str(b.get('tid') or c.tid)
    wie = c.staat.auth.login_klant(tid, B.HC.GRAPH_HOST)
    c.L(f'Baselines: ingelogd met het klantaccount {wie} (alleen deze sessie).')
    return {'account': wie}


_ROL_AUTHZ = {'Privileged Role Administrator', 'Global Administrator'}


def _vraagt_login(regel: dict) -> bool:
    """Regels op het autorisatiebeleid van Entra ID: daarvoor eist Microsoft een rol die niet in de GDAP-relaties van de app zit."""
    return regel['zet'] is not None and ('authz' in (regel.get('bron') or []) or (regel.get('pol') or {}).get('kind') == 'azp')


def _login_nodig(c: Ctx, tid: str) -> bool:
    """Kan het Justdata-account het autorisatiebeleid van deze klant niet wijzigen, en is er nog niet ingelogd met een beheerder van de klant?
    Zonder bekende rollen: False (dan wordt het gewoon geprobeerd)."""
    rollen = next((x.get('roles') for x in getattr(c.staat, 'klanten', None) or [] if x.get('id') == tid), None)
    return bool(rollen) and not _ROL_AUTHZ & set(rollen) and B.HC.klant_graph(_ctx_klant(c, tid, _naam(c, tid))) is None


def _uitrollen_klant(c: Ctx, tid: str, sleutels: list[str], keus: dict) -> dict:
    naam = _naam(c, tid)
    k = _ctx_klant(c, tid, naam)
    _laad(c)
    klussen.stap(k, 'Huidige stand lezen', 0.05)
    regels = [R(s) for s in sleutels if R(s)]
    f, uit = _meten(k, sleutels, {'users', 'sd'} if any(_is_ca(r) for r in regels) else set())
    kan = f['kan']
    nood = M._noodaccounts(f.get('users') or []) if f.get('users') is not None else []
    uitsluiten = [x['id'] for x in nood]
    if keus.get('exclude', {}).get(tid):
        uitsluiten = sorted(set(uitsluiten) | {str(x) for x in keus['exclude'][tid]})
    # voorwaardelijke toegang altijd eerst alleen rapporteren: dat blokkeert niemand en kan dus ook zonder noodaccount
    regelkeus = {'mode': 'report', 'exclude': uitsluiten, 'noBreakglass': bool(keus.get('noBreakglass'))}
    gedaan, fouten, paren = [], [], []
    te_doen = [r for r in regels if not B.licentie_mist(r, kan) and r['zet'] is not None and uit.get(r['key'], ('onbekend',))[0] not in ('ok', 'rapport')]
    if any(r['key'] == 'asr_streng' for r in te_doen):   # streng omvat standaard: anders zet de een de ander terug
        te_doen = [r for r in te_doen if r['key'] != 'asr']
    # wat alleen een beheerder van de klant mag: niet laten mislukken maar melden (het klantvenster heeft er een eigen knop voor)
    login = [r for r in te_doen if _vraagt_login(r)]
    if login and _login_nodig(c, tid):
        te_doen = [r for r in te_doen if r not in login]
    else:
        login = []
    te_doen.sort(key=lambda r: 0 if (r.get('pol') or {}).get('kind') == 'loc' else 1)   # locaties vóór het beleid dat ze gebruikt
    for r in te_doen:   # een nieuwe poging telt op zichzelf, niet op een eerdere bevestiging
        _BEVESTIGD.pop((tid, r['key']), None)
    toegepast: dict = {}
    samen = B.zet_authz_samen(te_doen, k, regelkeus)
    for i, r in enumerate(te_doen):
        klussen.stap(k, r['title'][:80], 0.1 + 0.75 * i / max(1, len(te_doen)))
        try:
            tekst = B.zet_of(samen, r, k, regelkeus) or 'toegepast'
            toegepast[r['key']] = tekst
            gedaan.append(f"{r['title']}: {tekst}")
            log.info('Baseline toepassen: %s: %s', r['key'], tekst[:200])
        except Exception as e:  # noqa: BLE001 - de rest gaat door
            paren.append((r['title'], str(e)[:400]))
            fouten.append(f"{r['title']}: {str(e)[:400]}")
            _TOEGEPAST[tid, r['key']] = {'at': _nu(), 'ts': time.time(), 'text': str(e)[:400], 'error': True, 'login': isinstance(e, B.HC.RolOntbreekt)}
            log.warning('Baseline toepassen mislukt: %s: %s', r['key'], str(e)[:300])
    for regel in gedaan:
        k.L(regel)
    for regel in fouten:
        k.L('FOUT ' + regel)
    k.t.weg('readiness-feiten', 'compliance-gebruikers', 'securescore', 'cstd.stand:nen', 'cstd.stand:nis2')
    na = _nakijken(k, list(toegepast))
    for key, (stand, waarom) in na.items():
        if stand in ('ok', 'rapport'):
            _BEVESTIGD[tid, key] = (time.time(), stand, waarom)
    klussen.stap(k, 'Opnieuw meten', 0.97)
    try:
        na = {**na, **meet_klant(c, tid, sleutels)['uit']}
    except Exception as e:  # noqa: BLE001 - dan telt wat bij het nakijken is gemeten
        log.info('Baseline opnieuw meten na uitrollen: %s', e)
    # alleen wat Microsoft na het toepassen ook echt goed teruggeeft is 'in orde'; de rest wordt gemeld met de reden
    bevestigd, open_, rapport = [], [], 0
    for key, tekst in toegepast.items():
        stand, waarom = na.get(key) or ('onbekend', 'De stand kon daarna niet worden gelezen.')
        log.info('Baseline na toepassen: %s = %s%s', key, stand, '' if stand in ('ok', 'rapport') else f' ({waarom[:200]})')
        if stand in ('ok', 'rapport'):
            bevestigd.append(key)
            rapport += stand == 'rapport'
            _TOEGEPAST.pop((tid, key), None)
            continue
        uitleg = WACHT.get(key) or 'Microsoft geeft nog niet de nieuwe stand terug.'
        _TOEGEPAST[tid, key] = {'at': _nu(), 'ts': time.time(), 'text': uitleg, 'error': False, 'login': False}
        open_.append(f"{R(key)['title']}: toegepast, maar nog niet bevestigd. {uitleg} Nu gemeten: {waarom[:200]}")
    for regel in open_:
        k.L('LET OP ' + regel)
    inlog = [f"{', '.join(r['title'] for r in login)}: nog niet gedaan, dit mag alleen een beheerder van de klant. Open de klant en klik op 'Inloggen en herstellen'."] if login else []
    if login:
        k.L('LET OP ' + inlog[0])
        log.info('Baseline wacht op aanmelding bij de klant: %s', ', '.join(r['key'] for r in login))
    try:
        from .h_baselinebewaking import gebeurtenis
        if gedaan:
            gebeurtenis(c, tid, 'herstel', f"{len(gedaan)} onderdeel/onderdelen ingericht of hersteld door {_wie(c)}", gedaan[:40])
    except Exception as e:  # noqa: BLE001
        log.info('Baseline-historie bijwerken: %s', e)
    if fouten and not gedaan:
        raise ApiFout('; '.join(_gegroepeerd(paren))[:700])
    return {'tid': tid, 'done': gedaan, 'errors': fouten, 'confirmed': bevestigd, 'open': open_, 'report': rapport,
            'n': (f"{len(bevestigd)} van {len(te_doen)} onderdelen, gecontroleerd bij Microsoft"
                  + (f' (waarvan {rapport} alleen rapporteren: zet die later aan via Aanmeldingen controleren)' if rapport else '')) if gedaan else 'niets (alles was al in orde)' if not te_doen and not login else 'niets',
            'login': [r['key'] for r in login], 'problems': _gegroepeerd(paren) + open_ + inlog}


@api('bl.uitrollen')
def bl_uitrollen(c: Ctx, b: dict) -> dict:
    """{tids, rules | assigned, exclude: {tid: [userId]}}: per klant de regels die afwijken goed zetten (2 klanten tegelijk).
    assigned = per klant alle afwijkingen van de toegewezen baselines herstellen (de bulkknop 'Afwijkingen herstellen').
    Voorwaardelijke toegang komt altijd als 'Alleen rapporteren'; aanzetten gaat apart (bl.aanzetten) na de controle van de aanmeldingen."""
    tids = [str(x) for x in b.get('tids') or [] if x]
    per = _sleutels_per_klant(c, b, tids, True)
    if not tids or not per:
        raise ApiFout('Kies klanten en onderdelen die de app kan inrichten.')
    keus = {'noBreakglass': bool(b.get('noBreakglass')), 'exclude': b.get('exclude') or {}}
    wat = 'afwijkingen van de toegewezen baselines' if b.get('assigned') else f"{len(next(iter(per.values())))} onderdelen"
    c.L(f"Baselines {'herstellen' if b.get('assigned') else 'uitrollen'} bij {len(per)} klant(en): {wat} (voorwaardelijke toegang eerst alleen rapporteren).")
    return klussen.start(c, 'Baselines herstellen' if b.get('assigned') else 'Baselines uitrollen', [t for t in tids if t in per],
                         lambda sub, t: _uitrollen_klant(sub, t, per[t], keus), lambda t: _naam(c, t), tegelijk=2)


# ------------------------------------------------------------------------------------------------ voorwaardelijke toegang aanzetten
_RAPPORT = ('reportOnlyFailure', 'reportOnlyInterrupted')


def _ca_namen() -> dict[str, str]:
    """Naam -> regel voor al het beleid dat de app via baselines zet (Justdata-beleid en vastgelegde policies)."""
    uit = {nm: s for s, nm in B.CA_NAAM.items()}
    uit.update({r['pol']['name']: k for k, r in _POL.items() if r['pol']['kind'] == 'ca'})
    return uit


def _eigen_rapport(c: Ctx) -> list[dict]:
    beleid = M._ca_beleid(c)
    if beleid is None:
        raise ApiFout('Voorwaardelijke toegang is bij deze klant niet beschikbaar (Entra ID P1 nodig).')
    namen = _ca_namen()
    return [p for p in beleid if p.get('displayName') in namen]


@api('bl.rapportcheck')
def bl_rapportcheck(c: Ctx, b: dict) -> dict:
    """Wie zou de afgelopen 7 dagen geblokkeerd of extra gevraagd zijn door het baselinebeleid dat nog alleen rapporteert?"""
    tid = str(b.get('tid') or c.tid)
    _laad(c)
    k = _ctx_klant(c, tid, _naam(c, tid))
    beleid = _eigen_rapport(k)
    rapport = {p['id']: p for p in beleid if p.get('state') == 'enabledForReportingButNotEnforced'}
    if not rapport:
        return {'policies': [], 'users': [], 'days': 7}
    van = (datetime.now(timezone.utc) - timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        aanm, url = [], (f"/auditLogs/signIns?$filter=createdDateTime ge {van}&$top=999"
                         '&$select=userPrincipalName,userDisplayName,appDisplayName,clientAppUsed,createdDateTime,appliedConditionalAccessPolicies')
        while url and len(aanm) < 30000:   # grote klanten: hooguit 30.000 aanmeldingen (nieuwste eerst)
            r = k.g.get(url)
            aanm.extend(r.get('value') or [])
            url = r.get('@odata.nextLink')
    except ApiFout as e:
        raise ApiFout(f'De aanmeldingen konden niet worden gelezen (Entra ID P1 en de rol Reports Reader of Security Reader nodig): {e}') from e
    per: dict = {}
    for a in aanm:
        for p in a.get('appliedConditionalAccessPolicies') or []:
            if p.get('id') in rapport and p.get('result') in _RAPPORT:
                upn = str(a.get('userPrincipalName') or '')
                x = per.setdefault((upn, p['id']), {'upn': upn, 'name': a.get('userDisplayName') or '', 'policy': rapport[p['id']]['displayName'],
                                                    'policyId': p['id'], 'count': 0, 'apps': set(), 'clients': set(), 'last': ''})
                x['count'] += 1
                x['apps'].add(str(a.get('appDisplayName') or ''))
                x['clients'].add(str(a.get('clientAppUsed') or ''))
                x['last'] = max(x['last'], str(a.get('createdDateTime') or ''))
    gebruikers = sorted(({**x, 'apps': sorted(x['apps'] - {''})[:6], 'clients': sorted(x['clients'] - {''})[:4]} for x in per.values()),
                        key=lambda x: (-x['count'], x['upn']))
    namen = _ca_namen()
    users = M._gebruikers(k)
    try:
        ga = {x.get('id') for x in B._ga(k)}
    except ApiFout:
        ga = set()
    pols = []
    for p in rapport.values():
        sinds = str(p.get('modifiedDateTime') or p.get('createdDateTime') or '')
        n = sum(1 for g in gebruikers if g['policyId'] == p['id'])
        pols.append({'id': p['id'], 'name': p['displayName'], 'since': sinds, 'affected': n, 'key': namen.get(p['displayName'], '')})
    return {'policies': pols, 'users': gebruikers[:500], 'days': 7, 'signIns': len(aanm), 'breakglass': M._noodaccounts(users),
            'admins': sorted(({'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or ''} for u in users if u.get('id') in ga),
                             key=lambda x: x['name'].lower())}


def _uitsluiten_erbij(k: Ctx, p: dict, ids: list[str]) -> bool:
    """Het noodaccount alsnog uitsluiten in beleid dat zonder noodaccount is aangemaakt (vóór het aanzetten)."""
    cnd = copy.deepcopy(p.get('conditions') or {})
    u = cnd.setdefault('users', {})
    mist = [i for i in ids if i not in (u.get('excludeUsers') or [])]
    if not mist:
        return False
    u['excludeUsers'] = [*(u.get('excludeUsers') or []), *mist]
    M._ca_post(k, p['id'], {'conditions': cnd})
    return True


@api('bl.aanzetten')
def bl_aanzetten(c: Ctx, b: dict) -> dict:
    """Baselinebeleid voor voorwaardelijke toegang van 'Alleen rapporteren' naar 'Aan' (gekozen ids, of alles). Security Defaults gaat
    daarbij uit (kan niet naast voorwaardelijke toegang), maar alleen als 'MFA voor alle gebruikers' daarna aan staat. Het noodaccount (gevonden
    op naam, of `exclude`: [userId]) wordt eerst uitgesloten; is er geen, dan alleen verder met `noBreakglass` (bewuste keuze)."""
    tid = str(b.get('tid') or c.tid)
    _laad(c)
    k = _ctx_klant(c, tid, _naam(c, tid))
    beleid = _eigen_rapport(k)
    ids = {str(x) for x in b.get('ids') or []}
    aan = [p for p in beleid if p.get('state') == 'enabledForReportingButNotEnforced' and (not ids or p['id'] in ids)]
    if not aan:
        raise ApiFout('Er is geen baselinebeleid dat nog alleen rapporteert.')
    nood = list(dict.fromkeys([x['id'] for x in M._noodaccounts(M._gebruikers(k))] + [str(x) for x in b.get('exclude') or []]))
    if not nood and not b.get('noBreakglass'):
        raise ApiFout('Er is geen noodaccount gevonden. Kies welk beheeraccount altijd kan blijven aanmelden, of bevestig dat je zonder noodaccount aanzet.')
    mfa_naam = B.CA_NAAM['ca_mfa']
    mfa_na = any(p.get('displayName') == mfa_naam and (p.get('state') == 'enabled' or p in aan) for p in beleid)
    sd_aan = M._security_defaults(k)
    if sd_aan:
        if not mfa_na:
            raise ApiFout(f"Security Defaults staat aan. Dat moet uit om voorwaardelijke toegang aan te zetten, maar dan moet '{mfa_naam}' ook aan; kies dat beleid erbij.")
    for p in aan:   # eerst de uitzondering, dan pas aanzetten
        if _uitsluiten_erbij(k, p, nood):
            k.L(f"{p['displayName']}: noodaccount uitgesloten.")
    if sd_aan:
        k.g.patch(M.SD_PAD, {'isEnabled': False})
        k.L('Security Defaults uitgezet (MFA loopt nu via voorwaardelijke toegang).')
    for p in aan:
        M._ca_post(k, p['id'], {'state': 'enabled'})
        k.L(f"{p['displayName']}: staat nu aan.")
    k.t.weg('cstd.stand:nen', 'cstd.stand:nis2', 'readiness-feiten')
    try:
        namen = _ca_namen()
        keys = [namen[p['displayName']] for p in aan if namen.get(p['displayName'])]
        for s, (stand, tekst) in _nakijken(k, keys, ('ok',)).items():
            if stand == 'ok':
                _BEVESTIGD[tid, s] = (time.time(), stand, tekst)
        meet_klant(c, tid, sorted({s for s in B.CA_NAAM} | {namen[p['displayName']] for p in aan if namen.get(p['displayName'], '').startswith('pol:')}) + ['sd'])
    except Exception as e:  # noqa: BLE001
        log.info('Baseline opnieuw meten na aanzetten: %s', e)
    return {'enabled': len(aan)}

