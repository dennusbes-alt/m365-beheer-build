"""Klanttevredenheid (Beheer > Klanttevredenheid, alleen directie, v2.173): wat doen we voor de klant, en weet de klant dat?

Per klant: welke rapportages gelden en over welke periode iets is verstuurd (of nog niet), het jaarlijkse gesprek met cijfers, een
verbeterplan met nulmeting en meting na afloop, en de stand van de blokuren. Poortwachter 'mg.' (server.py), dus alleen de directie.

Opslag (GEDEELD): 'klant-tevreden' {ids: [...]} en per klant 'klant-tevreden-<bedrijf>':
{companyId, company, parts: {onderdeel: 'ja'|'nee'}, freq: 'K'|'M'|'H'|'J'|'geen', why, kids: bool, sent: [...], talks: [...], plans: [...]}.

Wat geldt voor een klant: vanzelf uit de koppelingen (toepassing), met de hand te wijzigen. Onbekend (koppeling stil) telt als geldend:
bij het versturen valt een onderdeel zonder gegevens toch weg (h_klantrapportage.maak).
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
INDEX, VOOR = 'klant-tevreden', 'klant-tevreden-'
BEGIN = datetime(2026, 10, 1)   # periodes van daarvoor zijn nooit bijgehouden: niet als 'niet verstuurd' tonen
FREQ = {'M': 'Elke maand', 'K': 'Elk kwartaal', 'H': 'Elk halfjaar', 'J': 'Elk jaar', 'geen': 'Geen rapportage'}
VRAGEN = [('bereik', 'Bereikbaarheid', 'U krijgt ons makkelijk te pakken.'), ('snel', 'Snelheid', 'Wij lossen vragen snel genoeg op.'),
          ('kwaliteit', 'Kwaliteit van de oplossing', 'Het is in één keer goed opgelost.'), ('uitleg', 'Uitleg en communicatie', 'U weet waar u aan toe bent.'),
          ('vriendelijk', 'Vriendelijkheid', 'U wordt prettig geholpen.'), ('meedenken', 'Meedenken', 'Wij komen zelf met ideeën en verbeteringen.'),
          ('afspraken', 'Afspraken nakomen', 'Wij doen wat wij beloven.'), ('prijs', 'Prijs en kwaliteit', 'U krijgt waar voor uw geld.')]
OPEN = [('good', 'Wat gaat er goed?'), ('better', 'Wat kan er beter?'), ('wishes', 'Wensen en plannen van de klant'), ('agreements', 'Afspraken')]
SOORT_GESPREK = {'jaar': 'Jaargesprek', 'kwartaal': 'Kwartaalgesprek', 'tussen': 'Tussentijds gesprek', 'klacht': 'Gesprek na een klacht'}
VORM = {'teams': 'Via Teams', 'bezoek': 'Op locatie', 'telefoon': 'Telefonisch'}
# (sleutel, naam, eenheid, hoger is beter)
METING = [('open', 'Openstaande vragen', '', False), ('leadDagen', 'Helft van de vragen opgelost binnen', ' uur', False), ('within1', 'Binnen een dag opgelost', '%', True),
          ('response', 'Eerste reactie (middelste)', ' uur', False), ('created', 'Nieuwe vragen per maand', '', None), ('late', 'Projecten over de einddatum', '', False),
          ('backup', 'Back-ups in orde', '%', True), ('av', 'Computers met bescherming', '%', True), ('patch', 'Computers bijgewerkt', '%', True),
          ('dmarc', 'E-mail echt en veilig', '%', True), ('click', 'Klikt op nep-phishing', '%', False), ('blok', 'Blokuren over', ' uur', None),
          ('grade', 'Rapportcijfer van de klant', '', True)]
_TOEP: dict = {}
_lk = threading.Lock()


# ---------------------------------------------------------------- opslag
def _ids() -> list[int]:
    from .h_afwijkingen import lees
    return [int(x) for x in lees(INDEX, ttl=60).get('ids') or []]


def klant(comp: int, vers: bool = False) -> dict:
    from .h_afwijkingen import lees
    d = lees(f'{VOOR}{int(comp)}', ttl=0 if vers else 60)
    return {'companyId': int(comp), 'company': '', 'parts': {}, 'sent': [], 'talks': [], 'plans': [], **d}


def _wijzig(comp: int, naam: str, fn):
    from .h_afwijkingen import muteer
    comp = int(comp)

    def doe(d):
        d['companyId'] = comp
        if naam:
            d['company'] = naam[:120]
        for k, leeg in (('parts', {}), ('sent', []), ('talks', []), ('plans', [])):
            if not isinstance(d.get(k), type(leeg)):
                d[k] = leeg
        return fn(d)
    uit = muteer(f'{VOOR}{comp}', doe)
    if comp not in _ids():
        muteer(INDEX, lambda d: d.__setitem__('ids', sorted({*(d.get('ids') or []), comp})))
    return uit


def zonder_uitgezet(comp: int, delen: list[str]) -> list[str]:
    """Onderdelen die iemand bij deze klant heeft uitgezet gaan nooit mee."""
    uit = {k for k, v in klant(comp)['parts'].items() if v == 'nee'}
    over = [k for k in delen if k not in uit]
    if delen and not over:
        raise ApiFout('Deze onderdelen staan bij deze klant uit (Klanttevredenheid > Rapportages). Er is niets verstuurd.')
    return over


def verstuurd(comp: int, naam: str, p: dict, delen: list[str], titel: str, aan: list[str], door: str, hoe: str) -> None:
    """hoe: 'auto' (planning), 'los' of 'zelf' (gegeven zonder de app)."""
    regel = {'id': 's' + uuid.uuid4().hex[:10], 'period': p['key'], 'label': p['label'], 'van': p['van'].strftime('%Y-%m-%d'), 'tot': p['tot'].strftime('%Y-%m-%d'), 'parts': delen,
             'title': titel[:200], 'to': aan[:5], 'at': datetime.now().isoformat(timespec='minutes'), 'by': door[:80], 'how': hoe}
    _wijzig(comp, naam, lambda d: d.update(sent=([regel] + d['sent'])[:150]))


# ---------------------------------------------------------------- onderliggende organisaties
def organisatie(comp: int) -> dict:
    """{ids, kids: [{id, name}], on}: telt vanzelf mee als er een klantdashboard voor deze organisatie is, anders naar keuze."""
    from . import h_autotask as A
    from .h_klantdashboard import _onderdelen, _stand
    from .h_klantrapportage import _bewaar
    comp = int(comp)

    def haal():
        at = A._at()
        d = next((x for x in _stand() if x.get('parentId') is not None and int(x['parentId']) == comp), None)
        if d:
            return True, [x for x in _onderdelen(at, d) if x['id'] != comp]
        r = at.query('Companies', [{'op': 'eq', 'field': 'parentCompanyID', 'value': comp}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'companyName'], 200)
        return False, [{'id': x['id'], 'name': x.get('companyName') or ''} for x in r]
    vanzelf, kids = _bewaar(('org', comp), haal)
    keuze = klant(comp).get('kids')
    aan = bool(kids) and (vanzelf if keuze is None else bool(keuze))
    return {'ids': [comp] + ([x['id'] for x in kids] if aan else []), 'kids': kids, 'on': aan}


# ---------------------------------------------------------------- wat geldt voor welke klant
def _bron_contracten() -> dict:
    """{'contract': bedrijven met een vast contract, 'blokuren': met blokuren}"""
    from . import h_autotask as A
    from .h_blokuren import klanten_met
    from .h_contracten import _actief
    at = A._at()
    vast = [p['value'] for p in at.picklists('Contracts').get('contractType', []) if re.search(r'recurring|abonnement|block|blok', str(p.get('label') or ''), re.I)]
    r = at.query('Contracts', [{'op': 'in', 'field': 'contractType', 'value': vast}, {'op': 'eq', 'field': 'status', 'value': _actief(at)},
                               {'op': 'gte', 'field': 'endDate', 'value': f'{date.today()}T00:00:00Z'}], ['id', 'companyID', 'endDate'], 5000, 5000) if vast else []
    return {'contract': {x.get('companyID') for x in r}, 'blokuren': klanten_met(at)}


def _bron_projecten() -> set:
    from . import h_autotask as A
    at = A._at()
    grens = (date.today() - timedelta(days=400)).isoformat()
    r = at.query('Projects', [{'op': 'gte', 'field': 'startDateTime', 'value': f'{grens}T00:00:00Z'}], ['id', 'companyID', 'status', 'startDateTime'], 5000, 5000)
    return {x.get('companyID') for x in r if x.get('companyID') is not None}


def _bron_namen(c: Ctx, actie: str, lijst: str, *velden) -> list[tuple]:
    r = API[actie](c, {})
    if r.get('configured') is False:
        return []
    uit = [(x.get('companyId'), next((x[v] for v in velden if x.get(v)), '')) for x in r.get(lijst) or []]
    if not uit and (r.get('busy') or r.get('loading') or r.get('refreshing')):
        raise ApiFout('wordt nog opgehaald')
    return uit


def _bron_backup(c: Ctx) -> list[tuple]:
    return [(None, n) for _, n in _bron_namen(c, 'bk.overzicht', 'customers', 'name')]


def _bron_apparaten() -> list[tuple]:
    from .h_apparatenrapport import _datto
    from .h_klantrapportage import _bewaar
    from .h_rmm import _sleutels
    if not _sleutels():
        return []
    return list({(int(d['org'][1:]) if re.fullmatch(r'c\d+', str(d['org'])) else None, d['orgName']) for d in _bewaar(('datto',), _datto)})


def _bron_m365() -> set:
    from . import h_autotask as A
    return {int(v['companyId']) for v in (A._klanten() or {}).values() if isinstance(v, dict) and v.get('companyId') is not None}


def toepassing(c: Ctx, vers: bool = False) -> dict:
    """{bron: set(id's) | {'ids', 'namen'} | None (niet te bepalen)}; een half uur onthouden, mislukte bronnen twee minuten."""
    nu = time.time()
    with _lk:
        item = _TOEP.get('t')
    if item and not vers and nu - item[0] < (1800 if all(v is not None for v in item[1].values()) else 120):
        return item[1]
    bronnen = {'_contract': _bron_contracten, 'projecten': _bron_projecten, 'apparaten': _bron_apparaten, 'm365': _bron_m365, 'backup': lambda: _bron_backup(c),
               'bullphish': lambda: _bron_namen(c, 'bp.overzicht', 'customers', 'name'), 'email': lambda: _bron_namen(c, 'dm.overzicht', 'orgs', 'name')}

    def een(k):
        try:
            return k, bronnen[k]()
        except Exception as e:  # noqa: BLE001 - een koppeling die stil is: dan is het niet bekend
            log.info('Klanttevredenheid, bron %s: %s', k, str(e)[:160])
            return k, None
    with ThreadPoolExecutor(max_workers=3) as ex:
        r = dict(ex.map(een, bronnen))
    uit = {k: ({'ids': {i for i, _ in v if i is not None}, 'namen': [n for i, n in v if i is None and n]} if isinstance(v, list) else v) for k, v in r.items()}
    con = uit.pop('_contract')
    uit['contract'], uit['blokuren'] = (con['contract'], con['blokuren']) if con else (None, None)
    with _lk:
        _TOEP['t'] = (nu, uit)
    return uit


def _in_bron(b, ids, naam: str) -> bool | None:
    if b is None:
        return None
    if isinstance(b, set):
        return bool(b & set(ids))
    from .h_klantrapportage import _zelfde
    return bool(b['ids'] & set(ids)) or any(_zelfde(n, naam) for n in b['namen'])


def geldt(d: dict, naam: str, t: dict, ids=None) -> list[dict]:
    """Per onderdeel: {key, label, on, auto (True/False/None = niet te bepalen), choice}"""
    from .h_klantrapportage import ONDERDELEN
    ids = ids or [d['companyId']]
    uit = []
    for o in ONDERDELEN:
        k = o['key']
        if k == 'tickets':
            auto = True
        elif k == 'beveiliging':   # antivirus/updates horen bij de computers, DMARC bij het domein
            x = [_in_bron(t.get(b), ids, naam) for b in ('apparaten', 'email')]
            auto = True if True in x else None if None in x else False
        else:
            auto = _in_bron(t.get(k), ids, naam)
        keuze = d['parts'].get(k)
        uit.append({'key': k, 'label': o['label'], 'auto': auto, 'choice': keuze or '', 'on': keuze != 'nee' if keuze else auto is not False})
    return uit


# ---------------------------------------------------------------- wel of niet verstuurd
def _sleutel_van_label() -> dict:
    from .h_klantrapportage import periodes
    return {p['label']: p['key'] for ps in periodes().values() for p in ps}


def verzendingen(d: dict, plannen: list[dict], labels: dict | None = None) -> list[dict]:
    """Verzendlijst, aangevuld met wat de planning verstuurde voordat deze lijst bestond."""
    from .h_klantrapportage import bundels, periode
    uit = list(d['sent'])
    oud = [(pl, h) for pl in plannen if int(pl.get('companyId') or -1) == d['companyId'] for h in pl.get('history') or []]
    if oud:
        labels, bu = labels or _sleutel_van_label(), {b['id']: b['parts'] for b in bundels()}
        bekend = {x['period'] for x in uit if x['how'] == 'auto'}
        for pl, h in oud:
            key = labels.get(h.get('period'))
            if key and key not in bekend:
                p = periode(key)
                uit.append({'id': '', 'period': key, 'label': p['label'], 'van': p['van'].strftime('%Y-%m-%d'), 'tot': p['tot'].strftime('%Y-%m-%d'),
                            'parts': bu.get(pl.get('bundleId')) or pl.get('parts') or [], 'title': pl.get('title') or 'Automatische rapportage', 'to': h.get('to') or [],
                            'at': _iso_dag(h.get('at')), 'by': pl.get('by') or '', 'how': 'auto'})
    return sorted(uit, key=lambda x: x['at'], reverse=True)


def _iso_dag(s) -> str:
    m = re.match(r'(\d\d)-(\d\d)-(\d{4})(?: (\d\d:\d\d))?', str(s or ''))
    return f"{m[3]}-{m[2]}-{m[1]}T{m[4] or '00:00'}" if m else str(s or '')


def stand_periode(p: dict, delen: list[str], sent: list[dict]) -> dict:
    """Welke geldende onderdelen zijn over deze hele periode verstuurd? Drie maandrapporten dekken samen ook een kwartaal."""
    maanden = []
    for i in range(len(p['months'])):
        m = p['van'].month - 1 + i
        maanden.append((f"{p['van'].year + m // 12}-{m % 12 + 1:02d}-01", f"{p['van'].year + (m + 1) // 12}-{(m + 1) % 12 + 1:02d}-01"))
    wel = [k for k in delen if all(any(k in s['parts'] and s['van'] <= a and s['tot'] >= z for s in sent) for a, z in maanden)]
    raakt = [s for s in sent if s['van'] < maanden[-1][1] and s['tot'] > maanden[0][0]]
    laatste = max((s['at'] for s in raakt), default='')
    st = 'ok' if delen and len(wel) == len(delen) else 'deels' if raakt else 'oud' if p['tot'] <= BEGIN else 'niet'
    return {'key': p['key'], 'label': p['label'], 'short': p['short'], 'state': st, 'missing': [k for k in delen if k not in wel] if st == 'deels' else [], 'at': laatste}


def _gesprekken(d: dict) -> dict:
    jaar, nu = str(date.today().year), datetime.now().isoformat(timespec='minutes')
    gehouden = sorted((t for t in d['talks'] if t['status'] == 'gehouden'), key=lambda t: t['date'], reverse=True)
    gepland = sorted((t for t in d['talks'] if t['status'] == 'gepland'), key=lambda t: t['date'])
    cijfer = next((t for t in gehouden if t.get('grade')), None)
    return {'last': gehouden[0]['date'] if gehouden else '', 'next': gepland[0]['date'] if gepland else '', 'overdue': bool(gepland and gepland[0]['date'] < nu),
            'thisYear': any(t['date'][:4] == jaar for t in gehouden), 'grade': cijfer['grade'] if cijfer else None, 'nps': next((t['nps'] for t in gehouden if t.get('nps') is not None), None)}


def rij(d: dict, naam: str, t: dict, plannen: list[dict], labels: dict | None = None) -> dict:
    from .h_klantrapportage import _huidig, _volgende, _vorige, SOORTEN
    ids = [d['companyId']]
    try:   # alleen als het al bekend is: geen opvraging per klant voor de lijst
        from .h_klantrapportage import _CACHE as K
        if ('org', d['companyId']) in K:
            ids = organisatie(d['companyId'])['ids']
    except Exception:  # noqa: BLE001
        pass
    delen = geldt(d, naam, t, ids)
    aan = [x['key'] for x in delen if x['on']]
    contract = _in_bron(t.get('contract'), ids, naam)
    pl = [x for x in plannen if int(x.get('companyId') or -1) == d['companyId'] and x.get('active', True)]
    freq = d.get('freq') or (pl[0]['kind'] if pl else 'K' if contract is not False else 'geen')
    sent = verzendingen(d, plannen, labels)
    periodes = []
    if freq in SOORTEN:
        p = _vorige(_huidig(freq))
        for _ in range(4):
            periodes.append(stand_periode(p, aan, sent))
            p = _vorige(p)
    plan = [x for x in d['plans'] if x['status'] != 'klaar']
    g = _gesprekken(d)
    status = periodes[0]['state'] if periodes else 'geen'
    return {'id': d['companyId'], 'name': naam or d['company'], 'contract': contract, 'blok': _in_bron(t.get('blokuren'), ids, naam), 'freq': freq, 'freqAuto': not d.get('freq'), 'why': d.get('why') or '',
            'parts': aan, 'status': 'gepland' if status == 'niet' and any(x['kind'] == freq and x.get('lastPeriod') != periodes[0]['key'] for x in pl) else status, 'periods': periodes,
            'auto': [{'kind': x['kind'], 'next': _volgende(x), 'error': x.get('lastError') or ''} for x in pl], 'lastSent': sent[0]['at'] if sent else '', 'lastSentLabel': sent[0]['label'] if sent else '',
            'talk': g, 'plans': len(plan), 'measure': any(_meten_nodig(x) for x in plan), 'late': sum(1 for x in plan for y in x['points'] if y['status'] != 'klaar' and y.get('due') and y['due'] < date.today().isoformat())}


def _meten_nodig(pl: dict) -> bool:
    return pl['status'] != 'klaar' and not pl.get('na') and bool(pl.get('nul')) and (pl.get('measure') or '9999') <= date.today().isoformat()


def _rijen(c: Ctx, vers: bool = False) -> tuple[list[dict], dict, str]:
    from .h_klantrapport import mg_kwartalen
    from .h_klantrapportage import plannen
    k = mg_kwartalen(c, {})
    if not k.get('configured'):
        return [], {}, 'Autotask is niet gekoppeld.'
    t, pls, labels = toepassing(c, vers), plannen(vers), _sleutel_van_label()
    bekend = {int(x['id']): x['name'] for x in k['companies']}
    eigen = {i: klant(i) for i in _ids()}
    for i, d in eigen.items():
        bekend.setdefault(i, d['company'] or f'Bedrijf {i}')
    return [rij(eigen.get(i) or klant_leeg(i), n, t, pls, labels) for i, n in bekend.items()], t, ''


def klant_leeg(comp: int) -> dict:
    return {'companyId': int(comp), 'company': '', 'parts': {}, 'sent': [], 'talks': [], 'plans': []}


# ---------------------------------------------------------------- API: lezen
@api('mg.kt.overzicht')
def mg_kt_overzicht(c: Ctx, b: dict) -> dict:
    """Alle klanten met hun stand; klanten zonder vast contract en zonder iets vastgelegd staan op 'other'."""
    from .h_klantrapportage import ONDERDELEN
    rs, t, fout = _rijen(c, bool(b.get('fresh')))
    if fout:
        return {'configured': False, 'error': fout, 'rows': []}
    for r in rs:
        r['other'] = r['contract'] is False and r['freqAuto'] and not (r['lastSent'] or r['talk']['last'] or r['talk']['next'] or r['plans'] or r['auto'])
    rs.sort(key=lambda r: (r['other'], {'niet': 0, 'deels': 1, 'gepland': 2, 'ok': 3}.get(r['status'], 4), r['name'].lower()))
    mee = [r for r in rs if not r['other']]
    moet = [r for r in mee if r['periods']]
    cijfers = [r['talk']['grade'] for r in mee if r['talk']['grade']]
    nps = [r['talk']['nps'] for r in mee if r['talk']['nps'] is not None]
    namen = {'apparaten': 'de computers', 'backup': 'de back-ups', 'bullphish': 'BullPhish ID', 'email': 'de e-mailbeveiliging', 'projecten': 'de projecten', 'contract': 'de contracten', 'm365': 'Microsoft 365'}
    return {'configured': True, 'rows': rs, 'parts': ONDERDELEN, 'freqs': FREQ, 'unknown': [namen[k] for k, v in t.items() if v is None and k in namen],
            'kpi': {'customers': len(mee), 'due': len(moet), 'sent': sum(1 for r in moet if r['status'] == 'ok'), 'partial': sum(1 for r in moet if r['status'] == 'deels'),
                    'missing': sum(1 for r in moet if r['status'] in ('niet', 'gepland')), 'talked': sum(1 for r in mee if r['talk']['thisYear']), 'planned': sum(1 for r in mee if r['talk']['next']),
                    'grade': round(sum(cijfers) / len(cijfers), 1) if cijfers else None, 'grades': len(cijfers),
                    'nps': round((sum(1 for n in nps if n >= 9) - sum(1 for n in nps if n <= 6)) * 100 / len(nps)) if nps else None, 'plans': sum(r['plans'] for r in mee), 'year': date.today().year}}


@api('mg.kt.klant')
def mg_kt_klant(c: Ctx, b: dict) -> dict:
    """{companyId, company, fresh}: alles van één klant. Blokuren los (mg.kt.blokuren), want die vragen tijd aan Autotask."""
    from .h_klantrapportage import plannen, _volgende
    comp, naam = int(b['companyId']), str(b.get('company') or '')
    d = klant(comp, bool(b.get('fresh')))
    naam = naam or d['company']
    t, pls = toepassing(c), plannen(bool(b.get('fresh')))
    try:
        org = organisatie(comp)
    except ApiFout as e:
        log.info('Klanttevredenheid onderliggende organisaties: %s', str(e)[:160])
        org = {'ids': [comp], 'kids': [], 'on': False}
    eigen = [{**x, 'next': _volgende(x)} for x in pls if int(x.get('companyId') or -1) == comp]
    return {'id': comp, 'name': naam, 'row': rij(d, naam, t, pls), 'parts': geldt(d, naam, t, org['ids']), 'sent': verzendingen(d, pls)[:60], 'talks': sorted(d['talks'], key=lambda x: x['date'], reverse=True),
            'plans': d['plans'], 'auto': eigen, 'org': org, 'questions': [{'key': k, 'label': l, 'hint': h} for k, l, h in VRAGEN], 'open': [{'key': k, 'label': l} for k, l in OPEN],
            'talkKinds': SOORT_GESPREK, 'talkForms': VORM, 'freqs': FREQ, 'metrics': [{'key': k, 'label': l, 'unit': u, 'up': up} for k, l, u, up in METING]}


@api('mg.kt.blokuren')
def mg_kt_blokuren(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_blokuren import WARN, lopend
    return {'items': lopend(A._at(), organisatie(int(b['companyId']))['ids']), 'warn': WARN}


# ---------------------------------------------------------------- API: instellen
@api('mg.kt.instellen')
def mg_kt_instellen(c: Ctx, b: dict) -> dict:
    """{companyId, company, parts?: {key: 'ja'|'nee'|''}, freq?: ''|M|K|H|J|geen, why?, kids?: bool}"""
    from .h_klantrapportage import SLEUTELS
    freq = b.get('freq')
    if freq and freq not in FREQ:
        raise ApiFout('Kies hoe vaak deze klant een rapport krijgt.')

    def doe(d):
        for k, v in (b.get('parts') or {}).items():
            if k in SLEUTELS:
                d['parts'].pop(k, None)
                if v in ('ja', 'nee'):
                    d['parts'][k] = v
        if freq is not None:
            d.pop('freq', None)
            if freq:
                d['freq'] = freq
            d['why'] = str(b.get('why') or '').strip()[:300] if freq == 'geen' else ''
        if b.get('kids') is not None:
            d['kids'] = bool(b['kids'])
    _wijzig(int(b['companyId']), str(b.get('company') or ''), doe)
    return {'ok': True}


@api('mg.kt.verzonden.weg')
def mg_kt_verzonden_weg(c: Ctx, b: dict) -> dict:
    """{companyId, id}: een met de hand gezette regel (zelf gegeven) weghalen. Wat de app verstuurde blijft altijd staan."""
    def doe(d):
        x = next((s for s in d['sent'] if s['id'] == b.get('id')), None)
        if not x or x['how'] != 'zelf':
            raise ApiFout('Alleen een regel die je zelf hebt toegevoegd kan weg.')
        d['sent'].remove(x)
    _wijzig(int(b['companyId']), '', doe)
    return {'ok': True}


# ---------------------------------------------------------------- gesprekken
def _cijfer(v, laag: int, hoog: int, heel: bool = True):
    if v in (None, ''):
        return None
    try:
        g = float(str(v).replace(',', '.'))
    except ValueError:
        raise ApiFout('Een cijfer is geen getal.') from None
    if not laag <= g <= hoog:
        raise ApiFout(f'Een cijfer ligt tussen {laag} en {hoog}.')
    return int(g) if heel or g == int(g) else round(g, 1)


@api('mg.kt.gesprek')
def mg_kt_gesprek(c: Ctx, b: dict) -> dict:
    """{companyId, company, talk: {id?, soort, form, date (lokaal JJJJ-MM-DDTUU:MM), minutes, with, to, place, status, answers, grade, nps, good, better, wishes, agreements}, invite?: bool}

    invite: afspraak in de agenda van wie dit doet, met uitnodiging aan de klant (bij Teams met deelnamelink). Bestaat de afspraak al,
    dan wordt hij aangepast."""
    from .h_klantrapportage import _adressen, _wie
    from .h_mail import afzender
    g = b.get('talk') or {}
    try:
        start = datetime.fromisoformat(str(g.get('date') or '')[:16])
    except ValueError:
        raise ApiFout('Kies een datum en tijd voor het gesprek.') from None
    status = 'gehouden' if g.get('status') == 'gehouden' else 'gepland'
    if status == 'gehouden' and start > datetime.now() + timedelta(hours=1):
        raise ApiFout('Dit gesprek moet nog plaatsvinden. Kies de juiste datum of laat het op gepland staan.')
    form = g.get('form') if g.get('form') in VORM else 'teams'
    comp, naam, tid = int(b['companyId']), str(b.get('company') or ''), str(g.get('id') or '') or 'g' + uuid.uuid4().hex[:10]
    oud = next((x for x in klant(comp, True)['talks'] if x['id'] == tid), {})
    item = {**oud, 'id': tid, 'soort': g.get('soort') if g.get('soort') in SOORT_GESPREK else 'jaar', 'form': form, 'date': start.isoformat(timespec='minutes'), 'minutes': max(15, min(int(g.get('minutes') or 60), 480)),
            'with': str(g.get('with') or '').strip()[:200], 'to': _adressen(g.get('to'))[:10], 'place': str(g.get('place') or '').strip()[:200], 'status': status, 'who': str(g.get('who') or oud.get('who') or _wie(c))[:120],
            'answers': {k: w for k, _, _ in VRAGEN if (w := _cijfer((g.get('answers') or {}).get(k), 1, 5))}, 'grade': _cijfer(g.get('grade'), 1, 10, False), 'nps': _cijfer(g.get('nps'), 0, 10),
            **{k: str(g.get(k) or '').strip()[:4000] for k, _ in OPEN}, 'by': oud.get('by') or _wie(c), 'changed': datetime.now().isoformat(timespec='minutes')}
    if b.get('invite'):
        if status != 'gepland':
            raise ApiFout('Uitnodigen kan alleen voor een gesprek dat nog moet komen.')
        if start < datetime.now():
            raise ApiFout('De datum van het gesprek is al voorbij.')
        if not item['to']:
            raise ApiFout('Vul het e-mailadres van de klant in om uit te nodigen.')
        item.update(_uitnodigen(item, naam, item.get('mailbox') or afzender(c.staat), _wie(c)))
    try:
        _wijzig(comp, naam, lambda d: d.update(talks=[x for x in d['talks'] if x['id'] != tid] + [item]))
    except ApiFout as e:
        if b.get('invite'):   # de uitnodiging is al weg
            raise ApiFout(f'De uitnodiging is verstuurd, maar het gesprek is niet bewaard ({str(e)[:120]}). Voeg het hier opnieuw toe zonder uitnodiging.') from None
        raise
    c.L(f"{SOORT_GESPREK[item['soort']]} met {naam or 'de klant'} {'vastgelegd' if status == 'gehouden' else 'ingepland'}.")
    return {'id': tid, 'invited': bool(b.get('invite'))}


def _uitnodigen(g: dict, naam: str, mail: str, wie: str) -> dict:
    from .h_servicecall import _graph
    if not mail:
        raise ApiFout('Je e-mailadres is onbekend; log opnieuw in.')
    a = datetime.fromisoformat(g['date']).astimezone()
    z = a + timedelta(minutes=g['minutes'])
    from datetime import timezone as tz
    t = lambda x: {'dateTime': x.astimezone(tz.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'}  # noqa: E731
    punten = '\n'.join(f'- {x}' for x in ('Wat gaat er goed en wat kan er beter in onze samenwerking?', 'Wat hebben wij het afgelopen jaar voor u gedaan?', 'Uw plannen en wensen voor dit jaar', 'Afspraken en eventuele verbeterpunten'))
    body = {'subject': f"{SOORT_GESPREK[g['soort']]} {naam} en Justdata"[:250],
            'body': {'contentType': 'text', 'content': f'Wij nemen graag samen met u door hoe de samenwerking gaat.\n\nOp de agenda:\n{punten}\n\nMet vriendelijke groet,\n{wie}\nJustdata'},
            'start': t(a), 'end': t(z), 'location': {'displayName': g['place'] or {'teams': 'Microsoft Teams', 'telefoon': 'Telefonisch'}.get(g['form'], naam)},
            'attendees': [{'emailAddress': {'address': x}, 'type': 'required'} for x in g['to']], 'showAs': 'busy', 'isReminderOn': True, 'reminderMinutesBeforeStart': 30, 'categories': ['Klantgesprek'],
            **({'isOnlineMeeting': True, 'onlineMeetingProvider': 'teamsForBusiness'} if g['form'] == 'teams' else {})}
    if g.get('eventId'):
        try:
            r = _graph('PATCH', f"/users/{mail}/events/{g['eventId']}", body)
        except ApiFout as e:   # in Outlook verwijderd: nieuwe afspraak
            if e.status != 404:
                raise
            r = _graph('POST', f'/users/{mail}/events', body)
    else:
        r = _graph('POST', f'/users/{mail}/events', body)
    return {'eventId': r.get('id') or g.get('eventId') or '', 'mailbox': mail, 'joinUrl': (r.get('onlineMeeting') or {}).get('joinUrl') or '', 'invitedAt': datetime.now().isoformat(timespec='minutes')}


@api('mg.kt.gesprek.weg')
def mg_kt_gesprek_weg(c: Ctx, b: dict) -> dict:
    """{companyId, id, cancel?: bool}: gesprek weghalen; cancel = ook de afspraak afzeggen bij de klant."""
    comp = int(b['companyId'])
    g = next((x for x in klant(comp, True)['talks'] if x['id'] == b.get('id')), None)
    if not g:
        raise ApiFout('Dit gesprek bestaat niet meer.')
    if b.get('cancel') and g.get('eventId'):
        from .h_servicecall import _graph
        try:
            _graph('POST', f"/users/{g['mailbox']}/events/{g['eventId']}/cancel", {'comment': 'Deze afspraak gaat niet door. Wij nemen contact met u op voor een nieuwe afspraak.'})
        except ApiFout as e:
            if e.status != 404:
                raise
    _wijzig(comp, '', lambda d: d.update(talks=[x for x in d['talks'] if x['id'] != g['id']]))
    return {'ok': True}


# ---------------------------------------------------------------- verbeterplan
@api('mg.kt.plan')
def mg_kt_plan(c: Ctx, b: dict) -> dict:
    """{companyId, company, plan: {id?, name, reason, status: loopt|klaar, measure (JJJJ-MM-DD), points: [{id?, text, goal, owner, due, status: open|bezig|klaar, result}]}}"""
    from .h_klantrapportage import _wie
    g = b.get('plan') or {}
    naam = str(g.get('name') or '').strip()[:120]
    punten = []
    for x in g.get('points') or []:
        if str(x.get('text') or '').strip():
            punten.append({'id': str(x.get('id') or '') or 'v' + uuid.uuid4().hex[:8], 'text': str(x['text']).strip()[:300], 'goal': str(x.get('goal') or '').strip()[:300], 'owner': str(x.get('owner') or '').strip()[:80],
                           'due': _dag(x.get('due')), 'status': x.get('status') if x.get('status') in ('open', 'bezig', 'klaar') else 'open', 'result': str(x.get('result') or '').strip()[:600]})
    if not naam or not punten:
        raise ApiFout('Geef het plan een naam en minstens één verbeterpunt.')
    comp, pid = int(b['companyId']), str(g.get('id') or '') or 'v' + uuid.uuid4().hex[:10]
    meten = _dag(g.get('measure')) or (date.today() + timedelta(days=91)).isoformat()

    def doe(d):
        oud = next((x for x in d['plans'] if x['id'] == pid), None)
        item = {**(oud or {'created': datetime.now().isoformat(timespec='minutes'), 'by': _wie(c)}), 'id': pid, 'name': naam, 'reason': str(g.get('reason') or '').strip()[:2000],
                'status': 'klaar' if g.get('status') == 'klaar' else 'loopt', 'measure': meten, 'points': punten[:30]}
        d['plans'] = [x if x['id'] != pid else item for x in d['plans']] if oud else [item] + d['plans']
        return oud is None
    nieuw = _wijzig(comp, str(b.get('company') or ''), doe)
    c.L(f"Verbeterplan '{naam}' bewaard.")
    return {'id': pid, 'new': nieuw}


def _dag(v) -> str:
    try:
        return date.fromisoformat(str(v or '')[:10]).isoformat()
    except ValueError:
        return ''


@api('mg.kt.plan.weg')
def mg_kt_plan_weg(c: Ctx, b: dict) -> dict:
    _wijzig(int(b['companyId']), '', lambda d: d.update(plans=[x for x in d['plans'] if x['id'] != b.get('id')]))
    return {'ok': True}


def meet(c: Ctx, comp: int, naam: str) -> dict:
    """De cijfers van de afgelopen drie maanden, alleen van wat voor deze klant geldt."""
    from .h_klantrapportage import rapport
    vandaag = date.today()
    van = vandaag - timedelta(days=90)
    d = klant(comp)
    delen = [x['key'] for x in geldt(d, naam, toepassing(c)) if x['on'] and x['key'] != 'm365']
    r = rapport(c, comp, f'V-{van:%Y%m%d}-{vandaag:%Y%m%d}', delen, True, naam)
    x = r['parts']
    if x.get('tickets', {}).get('error'):
        raise ApiFout(f"De meting is niet gelukt: {x['tickets']['none']}")
    w = lambda k, *pad: _pak(x.get(k), pad)  # noqa: E731
    kpi = {'open': w('tickets', 'kpi', 'open'), 'leadDagen': w('tickets', 'kpi', 'leadMedian'), 'within1': w('tickets', 'kpi', 'within1'), 'response': w('tickets', 'kpi', 'firstResponse'),
           'created': round(w('tickets', 'kpi', 'created') / 3, 1) if w('tickets', 'kpi', 'created') is not None else None, 'late': w('projecten', 'kpi', 'late') if w('projecten', 'projects') else None,
           'backup': w('backup', 'kpi', 'pct'), 'av': w('beveiliging', 'av', 'protectedPct'), 'patch': w('beveiliging', 'patch', 'okPct'), 'dmarc': w('beveiliging', 'email', 'pct'),
           'click': w('bullphish', 'kpi', 'clickRate'), 'blok': w('blokuren', 'kpi', 'left'), 'grade': _gesprekken(d)['grade']}
    for k in ('leadDagen', 'response'):
        kpi[k] = round(kpi[k], 1) if kpi[k] is not None else None
    return {'at': datetime.now().isoformat(timespec='minutes'), 'period': r['period']['label'], 'kpi': {k: v for k, v in kpi.items() if v is not None},
            'missing': [r['labels'][k] for k in r['order'] if x[k].get('error')]}


def _pak(d, pad):
    for k in pad:
        d = d.get(k) if isinstance(d, dict) else None
    return d


@api('mg.kt.meten')
def mg_kt_meten(c: Ctx, b: dict) -> dict:
    """{companyId, company, planId, kind: 'nul'|'na'}"""
    soort = 'na' if b.get('kind') == 'na' else 'nul'
    comp, naam = int(b['companyId']), str(b.get('company') or '')
    pl = next((x for x in klant(comp, True)['plans'] if x['id'] == b.get('planId')), None)
    if not pl:
        raise ApiFout('Dit verbeterplan bestaat niet meer.')
    if soort == 'na' and not pl.get('nul'):
        raise ApiFout('Doe eerst de nulmeting; zonder beginstand is er niets te vergelijken.')
    m = meet(c, comp, naam)
    _leg_vast(comp, naam, pl['id'], soort, m)
    c.L(f"{'Nulmeting' if soort == 'nul' else 'Meting na afloop'} bij '{pl['name']}' gedaan.")
    return m


def _leg_vast(comp: int, naam: str, pid: str, soort: str, m: dict) -> None:
    def doe(d):
        for x in d['plans']:
            if x['id'] == pid:
                x[soort] = m
                x.pop('claim', None)
    _wijzig(comp, naam, doe)


# ---------------------------------------------------------------- pdf en mailen
def _document(c: Ctx, b: dict) -> tuple[bytes, str, str]:
    """{companyId, company, kind: 'gesprek'|'plan'|'verbetering', id} -> (pdf, bestandsnaam, titel)"""
    from . import h_tevredenheid_pdf as P
    from .h_klantrapportage import _wie
    comp = int(b['companyId'])
    d, soort = klant(comp, True), str(b.get('kind') or '')
    naam = str(b.get('company') or '') or d['company'] or f'Bedrijf {comp}'
    x = next((x for x in d['talks' if soort == 'gesprek' else 'plans'] if x['id'] == b.get('id')), None)
    if not x:
        raise ApiFout('Dit is niet meer te vinden. Ververs het scherm.')
    if soort == 'gesprek':
        if x['status'] != 'gehouden':
            raise ApiFout('Leg het gesprek eerst vast; daarna is er een verslag.')
        vorig = next((t for t in sorted(d['talks'], key=lambda t: t['date'], reverse=True) if t['status'] == 'gehouden' and t['date'] < x['date'] and t.get('grade')), None)
        pdf, titel = P.gesprek(naam, x, vorig, _wie(c)), 'Gespreksverslag'
    elif soort == 'verbetering':
        if not x.get('nul') or not x.get('na'):
            raise ApiFout('Voor dit rapport zijn een nulmeting en een meting na afloop nodig.')
        pdf, titel = P.plan(naam, x, _wie(c), True), 'Verbeterrapport'
    else:
        pdf, titel = P.plan(naam, x, _wie(c), False), 'Verbeterplan'
    schoon = re.sub(r'[^\w\- ]+', '', naam).strip().replace(' ', '-')[:60] or 'Klant'
    return pdf, f'{titel}-{schoon}-{date.today():%Y-%m-%d}', titel


@api('mg.kt.pdf')
def mg_kt_pdf(c: Ctx, b: dict) -> dict:
    from pathlib import Path
    from .h_rapport import _openen
    pdf, basis, titel = _document(c, b)
    map_ = Path.home() / 'Downloads'
    map_ = map_ if map_.is_dir() else Path.home()
    pad, n = map_ / f'{basis}.pdf', 2
    while pad.exists():
        pad, n = map_ / f'{basis}-{n}.pdf', n + 1
    pad.write_bytes(pdf)
    c.L(f'{titel} opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad), 'name': pad.name}


@api('mg.kt.mail')
def mg_kt_mail(c: Ctx, b: dict) -> dict:
    """{companyId, company, kind, id, to, cc, contactName, message, test}: verslag, plan of verbeterrapport naar de klant."""
    import base64
    from . import h_mail as M
    from .h_klantrapportage import _adressen, _wie, mail_html
    test, ik = bool(b.get('test')), M.afzender(c.staat)
    aan = [ik] if test else _adressen(b.get('to'))
    if not ik or not aan:
        raise ApiFout('Vul een e-mailadres van de contactpersoon in.' if ik else 'Je e-mailadres is onbekend; log opnieuw in.')
    pdf, basis, titel = _document(c, b)
    naam = str(b.get('company') or '')
    standaard = {'Gespreksverslag': 'Bedankt voor het gesprek. In de bijlage vindt u een kort verslag met de afspraken die wij hebben gemaakt.',
                 'Verbeterplan': 'In de bijlage vindt u het verbeterplan: wat wij gaan verbeteren, wie dat doet en wanneer het klaar is.',
                 'Verbeterrapport': 'In de bijlage leest u wat er van het verbeterplan is gekomen, met de cijfers van voor en na.'}[titel]
    html_ = mail_html({'company': naam, 'contactName': b.get('contactName') or '', 'message': str(b.get('message') or '').strip()[:2000] or standaard},
                      {'label': f'{date.today():%d-%m-%Y}'}, titel, [titel], [], _wie(c))
    M.verstuur(ik, aan, f"{'[PROEF] ' if test else ''}{titel} {naam}".strip(), html_, cc=[] if test else _adressen(b.get('cc')), antwoord=ik,
               bijlagen=[{'name': f'{basis}.pdf', 'type': 'application/pdf', 'data': base64.b64encode(pdf).decode()}])
    if not test:
        veld = 'talks' if b.get('kind') == 'gesprek' else 'plans'

        def doe(d):
            for x in d[veld]:
                if x['id'] == b.get('id'):
                    x['mailed'] = ([{'at': datetime.now().isoformat(timespec='minutes'), 'to': aan[:5], 'what': titel}] + (x.get('mailed') or []))[:10]
        try:
            _wijzig(int(b['companyId']), naam, doe)
        except ApiFout as e:
            log.info('Klanttevredenheid: verzonden, niet vastgelegd: %s', str(e)[:160])
            c.L('FOUT: de e-mail is verstuurd, maar dat kon niet worden vastgelegd. Stuur hem niet opnieuw.')
    return {'to': aan, 'title': titel}


# ---------------------------------------------------------------- vanzelf meten en meldingen
def controleer(staat) -> int:
    """Meting na afloop op de afgesproken datum (planner van de klantrapportages). Eén app per plan, hooguit één poging per dag."""
    n = 0
    vandaag = date.today().isoformat()
    for comp in _ids():
        d = klant(comp)
        for pl in d['plans']:
            if not _meten_nodig(pl) or str(pl.get('claim') or '')[:10] == vandaag:
                continue
            merk, mijn = f'{vandaag} {uuid.uuid4().hex[:6]}', []

            def claim(x, pid=pl['id'], merk=merk, mijn=mijn):
                mijn.clear()
                for p in x['plans']:
                    if p['id'] == pid and _meten_nodig(p) and str(p.get('claim') or '')[:10] != vandaag:
                        p['claim'] = merk
                        mijn.append(1)
            _wijzig(comp, '', claim)
            if not mijn:
                continue
            try:
                _leg_vast(comp, '', pl['id'], 'na', meet(Ctx(staat, 'mg.kt.auto'), comp, d['company']))
                n += 1
            except Exception as e:  # noqa: BLE001
                log.info('Klanttevredenheid, meting bij bedrijf %s: %s', comp, str(e)[:200])
    return n


_MELD: dict = {}


def melding(c: Ctx) -> list[dict]:
    """Voor de directie, rustig: rapporten die na dag 15 nog niet weg zijn (één melding), gesprekken vandaag en morgen, en wat af is om te bespreken."""
    from .rechten import is_directie
    if not is_directie(c.staat):
        return []
    if _MELD.get('t', 0) > time.time() - 1800:
        return _MELD['r']
    uit, nu = [], datetime.now()
    eigen = [klant(i) for i in _ids()]
    morgen = (nu + timedelta(days=1)).date().isoformat()
    for d in eigen:
        for g in d['talks']:
            if g['status'] == 'gepland' and nu.date().isoformat() <= g['date'][:10] <= morgen and g['date'] > nu.isoformat():
                dag = 'Morgen' if g['date'][:10] == morgen else 'Vandaag'
                uit.append({'id': f"kt-g-{g['id']}-{g['date']}", 'kind': 'klant', 'title': f"{dag} {g['date'][11:16]}: gesprek met {d['company']}", 'text': f"{SOORT_GESPREK[g['soort']]}, {VORM[g['form']].lower()}", 'at': '', 'go': 'tevredenheid', 'companyId': d['companyId']})
        for p in d['plans']:
            if p['status'] != 'klaar' and p.get('na'):
                uit.append({'id': f"kt-m-{p['id']}", 'kind': 'klant', 'title': f"Verbeterplan gemeten: {d['company']}", 'text': 'Het rapport met de cijfers van voor en na staat klaar.', 'at': '', 'go': 'tevredenheid', 'companyId': d['companyId']})
    if nu.day >= 15:
        rs, _, fout = _rijen(c)
        mis = [r for r in rs if r['status'] == 'niet' and r['contract'] and not fout]
        if mis:
            uit.append({'id': f'kt-r-{nu:%Y-%m}', 'kind': 'klant', 'title': f"{len(mis)} {'klant heeft' if len(mis) == 1 else 'klanten hebben'} nog geen rapport gekregen", 'text': 'Over de laatst afgelopen periode is nog niets verstuurd.', 'at': '', 'go': 'tevredenheid'})
    _MELD.update(t=time.time(), r=uit)
    return uit
