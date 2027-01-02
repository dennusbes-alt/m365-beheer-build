"""Windows-updates: wie regelt de updates van een computer? Patchbeheer van Datto RMM is leidend.

- Datto-patchbeheer actief = Datto installeert volgens het eigen beleid. De app stuurt daar nooit Intune overheen: Datto raadt bij
  patchbeheer aan de automatische updates van Windows uit te zetten (NoAutoUpdate) en updates uit te stellen, en dat botst met Intune.
- De apparatenlijst van Datto geeft per computer patchStatus (NoPolicy, NoData, RebootRequired, InstallError, ApprovedPending,
  FullyPatched) en aantallen. Het beleid zelf (sinds 29-10-2026: GET /v2/device/{uid}/policies/patch-management) en de updates
  (GET /v2/device/{uid}/patches) gaan per computer, dus rustig aan op de achtergrond: Datto staat per account 600 aanvragen per
  minuut toe en blokkeert het IP-adres bij doorgaan na een 429.
- Updates goedkeuren kan niet via de API. Het beleid nu laten draaien wel (sinds 12-2026: PUT /v2/device/{uid}/patch-now, h_rmmmeldingen). Een
  update forceren die niet is goedgekeurd, gaat via het component (h_winupdates).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta

from .clients import ApiFout, Draden as ThreadPoolExecutor, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
TTL = 12 * 3600
TUSSEN = 0.3          # seconden tussen twee aanvragen: hooguit 200 per minuut
_BELEID: dict = {}    # uid -> (tijd, [samenvatting])
_W11: dict = {}       # uid -> (tijd, upgrade naar Windows 11 staat al goedgekeurd)
_LOOP: dict = {'bezig': False, 'klaar': 0, 'totaal': 0, 'fout': ''}
_SITE: dict = {}       # uid -> organisatie in Datto
_ANDERE: dict = {}     # organisatie -> beleid, als alle gelezen computers daar hetzelfde beeld geven: niets installeren
_SLOT = threading.Lock()
_TEL = threading.Lock()
_LAATST = [0.0]
SNEL = 0.15           # als iemand erop wacht (kort, voor een klant): hooguit 400 per minuut
_VOOR = [0]           # zoveel mensen wachten er nu op beleid; het rustige lezen op de achtergrond laat dan voorgaan
_GELOGD: set = set()
DAGEN = {'mon': 'ma', 'tue': 'di', 'wed': 'wo', 'thu': 'do', 'fri': 'vr', 'sat': 'za', 'sun': 'zo'}


def vergeet() -> None:
    _BELEID.clear()
    _SITE.clear()
    _ANDERE.clear()
    _W11.clear()
    _LOOP.update(klaar=0, totaal=0, fout='')


def _vraag(pad: str, **params) -> dict:
    from . import h_rmm as R
    with _SLOT:
        wacht = _LAATST[0] + (SNEL if _VOOR[0] else TUSSEN) - time.time()
        if wacht > 0:
            time.sleep(wacht)
        _LAATST[0] = time.time()
    return R._req('GET', pad, params={'max': 250, 'page': 0, **params}) or {}


# ---------------------------------------------------------------- beleid
def _moment(s: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s.get('startDate') or '')[:19])   # in het echt '2025-08-07 06:41:38'
    except ValueError:
        return None


def _voorbij(s: dict) -> bool:
    """Eenmalig gepland en dat moment is geweest: dit beleid installeert niets meer."""
    d = _moment(s)
    return 'once' in str(s.get('scheduleType') or '').lower() and bool(d) and d < datetime.now() - timedelta(days=2)


def _wanneer(s: dict) -> str:
    """Schema in gewone taal. De waarden van Datto zijn niet gedocumenteerd: wat onbekend is, blijft weg."""
    t = str(s.get('scheduleType') or '').lower()
    if 'once' in t:
        d = _moment(s)
        return f'eenmalig op {d:%d-%m-%Y %H:%M}' if d else 'eenmalig'
    uit = next((nl for en, nl in (('dai', 'dagelijks'), ('week', 'wekelijks'), ('month', 'maandelijks'), ('year', 'jaarlijks')) if en in t), '')
    dagen = [nl for en, nl in DAGEN.items() if en in str(s.get('daysOfWeek') or '').lower()]
    if 0 < len(dagen) < 7:
        uit = (uit or 'wekelijks') + ' op ' + ', '.join(dagen)
    m = re.search(r'[T ](\d\d:\d\d)', str(s.get('startDate') or ''))
    return uit + (f' vanaf {m[1]}' if m and uit else '')


WAT = {'severity': 'ernst', 'category': 'soort', 'title': 'naam', 'kb number': 'KB-nummer', 'release date': 'datum van uitgave', 'type': 'type', 'description': 'omschrijving'}


def _filter(f: dict | None) -> str:
    """Goedkeur- of weigerregel van Datto als korte tekst."""
    d = [f"{WAT.get(str((k.get('property') or {}).get('term') or '').lower(), (k.get('property') or {}).get('term') or '')} {k.get('restriction') or ''} {k.get('value') or ''}".strip() for k in (f or {}).get('criteria') or []]
    return '; '.join(x for x in d if x)[:300]


def _regels(p: dict) -> list[str]:
    """Wat dit patchbeleid doet, in gewone taal."""
    ap, rb = p.get('approval') or {}, p.get('rebootBehavior') or {}
    uit = []
    if ap.get('auditOnly'):
        uit.append('Controleert alleen welke updates ontbreken en installeert niets')
    elif ap.get('windowsUpdate'):
        uit.append('Windows Update haalt de updates zelf op')
    elif ap.get('allPatches'):
        uit.append('Installeert alle updates')
    else:
        goed, niet = _filter(ap.get('approvalFilter')), _filter(ap.get('denialFilter'))
        uit += ([f'Installeert vanzelf: {goed}'] if goed else []) + ([f'Slaat over: {niet}'] if niet else [])
        if not goed:
            uit.append('Installeert alleen updates die in Datto zijn goedgekeurd')
    if ap.get('approvedPatchesCount') is not None:
        uit.append(f"{ap['approvedPatchesCount']} updates goedgekeurd, {ap.get('notApprovedPatchesCount') or 0} niet")
    if rb.get('forceReboot'):
        uit.append('Start de computer na het installeren opnieuw' + (f"; de gebruiker mag {rb['numberOfDismissals']} keer uitstellen" if rb.get('numberOfDismissals') else ''))
    elif rb.get('shutdown'):
        uit.append('Zet de computer na het installeren uit')
    else:
        uit.append('Start de computer niet gedwongen opnieuw')
    if (p.get('power') or {}).get('wakeAllTargetedDevices'):
        uit.append('Maakt slapende computers wakker')
    return uit


def _kort(p: dict) -> dict:
    ap, s, rb = p.get('approval') or {}, p.get('schedule') or {}, p.get('rebootBehavior') or {}
    soort = f"{s.get('scheduleType')}/{ap.get('auditOnly')}/{p.get('enabled')}"
    if soort not in _GELOGD and len(_GELOGD) < 15:   # elke soort schema een keer, om de waarden te kunnen nakijken
        _GELOGD.add(soort)
        log.info('Datto-patchbeleid: schema %s, goedkeuring %s', s, {k: ap.get(k) for k in ('allPatches', 'windowsUpdate', 'auditOnly')})
    return {'uid': str(p.get('policyUid') or ''), 'name': p.get('policyName') or 'Patchbeleid', 'on': p.get('enabled') is not False, 'audit': bool(ap.get('auditOnly')) or 'audit' in str(s.get('scheduleType') or '').lower(),
            'past': _voorbij(s), 'when': _wanneer(s), 'reboot': bool(rb.get('forceReboot')), 'site': ((p.get('ownerSite') or {}).get('name') or ''), 'rules': _regels(p)}


def _ophalen(uid: str) -> list[dict]:
    r = [_kort(p) for p in _vraag(f'/api/v2/device/{uid}/policies/patch-management').get('policies') or []]
    _BELEID[uid] = (time.time(), r)
    return r


def _bekend(uid: str) -> list[dict] | None:
    x = _BELEID.get(uid)
    return x[1] if x and time.time() - x[0] < TTL else None


def haal(uids: list, maximaal: int = 60, seconden: float = 0, stap=None) -> None:
    """Beleid van een paar computers nu ophalen (voor het venster Toepassen). Lukt het niet, dan telt de patchstatus.
    seconden: hooguit zo lang bezig blijven; Datto staat maar een paar aanvragen per seconde toe. stap(klaar, totaal): voortgang."""
    eind = time.time() + seconden if seconden else 0
    rij = [u for u in dict.fromkeys(uids) if u and _bekend(u) is None][:maximaal]
    if not rij:
        return
    stoppen, klaar = [], []

    def een(u: str) -> None:
        if stoppen or eind and time.time() > eind:
            return
        try:
            _ophalen(u)
        except ApiFout as e:
            log.info('Datto-patchbeleid: %s', str(e)[:120])
            if e.status in (401, 403, 429):
                stoppen.append(e.status)
        klaar.append(u)
        if stap:
            stap(len(klaar), len(rij))
    with _TEL:
        _VOOR[0] += 1
    try:
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix='wuhaal') as ex:
            list(ex.map(een, rij))
    finally:
        with _TEL:
            _VOOR[0] -= 1


def verrijken(datto: list) -> None:
    """Na het ophalen van het overzicht: op de achtergrond het beleid per computer lezen (o.a. 'alleen controleren' herkennen)."""
    rij = sorted((x for x in datto or [] if heeft(x['patchRaw']) and _bekend(x['uid']) is None), key=lambda x: (x['server'], x['patch'] == 'ok'))
    gezien: dict = {}
    for x in rij:   # van elke klant eerst een paar computers: daarmee is het beeld per klant snel bekend
        gezien[x['org']] = x['_nr'] = gezien.get(x['org'], -1) + 1
    rij.sort(key=lambda x: x['_nr'] if x['_nr'] < 3 else 3)
    if _LOOP['bezig'] or not rij:
        return
    _LOOP.update(bezig=True, klaar=0, totaal=len(rij), fout='')

    def alles():
        mis = 0
        try:
            for x in rij:
                while _VOOR[0] and _LOOP['totaal']:   # iemand wacht op het beleid van zijn eigen klant: die eerst
                    time.sleep(0.5)
                if not _LOOP['totaal']:   # afgemeld
                    return
                try:
                    _ophalen(x['uid'])
                    mis = 0
                except ApiFout as e:
                    mis += 1
                    if e.status == 429:
                        time.sleep(65)   # doorgaan na een 429 levert een blokkade op
                    if e.status in (401, 403) or mis >= 4:
                        _LOOP['fout'] = 'Het patchbeleid is niet te lezen met deze Datto-koppeling; de app gaat uit van de patchstatus.'
                        log.info('Datto-patchbeleid gestopt: %s', str(e)[:160])
                        return
                _LOOP['klaar'] += 1
        except Exception as e:  # noqa: BLE001
            log.info('Datto-patchbeleid: %s', str(e)[:160])
        finally:
            _LOOP['bezig'] = False
    threading.Thread(target=achtergrond_fn(alles), daemon=True, name='wupatch').start()


def stand() -> dict:
    return {'busy': _LOOP['bezig'], 'done': _LOOP['klaar'], 'total': _LOOP['totaal'], 'error': _LOOP['fout']}


# ---------------------------------------------------------------- wie regelt het
def heeft(status: str) -> bool:
    """Er is volgens Datto een patchbeleid op deze computer gericht."""
    return str(status or '').lower().replace(' ', '') not in ('', 'nopolicy')


def _werkt(p: dict) -> bool:
    return p['on'] and not p['audit'] and not p['past']


def sites(datto: list) -> None:
    _SITE.clear()
    _SITE.update({x['uid']: x['org'] for x in datto})
    per: dict = {}
    for u, o in _SITE.items():
        b = _bekend(u)
        if b:
            per.setdefault(o, []).append(b)
    _ANDERE.clear()
    _ANDERE.update({o: l[0] for o, l in per.items() if not any(_werkt(p) for b in l for p in b)})


def onzeker(d: dict) -> bool:
    """Er is een beleid in Datto, maar van deze computer is nog niet gelezen welk."""
    return bool(d['uid']) and heeft(d.get('patchRaw')) and _bekend(d['uid']) is None


def _beleid(uid: str) -> list[dict] | None:
    """Beleid van deze computer; nog niet gelezen = dat van andere computers van dezelfde klant, als die allemaal alleen controleren."""
    b = _bekend(uid)
    return b if b is not None else _ANDERE.get(_SITE.get(uid))


def alleen_controle(b: list | None) -> bool:
    return bool(b) and not any(_werkt(p) for p in b) and any(p['on'] and p['audit'] for p in b)


def _actief(uid: str, status: str) -> bool:
    if not uid or not heeft(status):
        return False
    b = _beleid(uid)
    return any(_werkt(p) for p in b) if b else True   # beleid onbekend: voorzichtig, Datto is leidend


def configs(g) -> list[dict]:
    return g.all('https://graph.microsoft.com/beta/deviceManagement/deviceConfigurations?$expand=assignments')


def meerv(n: int, een: str = 'update', meer: str = 'updates') -> str:
    return f'{n} {een if n == 1 else meer}'


def mooi(naam: str) -> str:
    '''Naam van een Intune-beleid zonder de technische staart (id en type) die sommige hulpmiddelen erachter zetten.'''
    return re.sub(r'\s*([0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|#microsoft\.graph\.\w+)', '', str(naam), flags=re.I).strip() or 'Update-ring'


def bepaal(d: dict, ring: list | None, blind: bool = False) -> None:
    """beheer: datto / intune / geen / prive / onbekend, met uitleg; dubbel = Datto en Intune allebei."""
    st = str(d.get('patchRaw') or '').lower().replace(' ', '')
    d['dubbel'] = False
    raakt = [] if ring is None or not d['iid'] else d.get('rings') or []   # ringen die deze computer echt raken
    b = _beleid(d['uid']) or [] if d['uid'] and heeft(st) else []
    d['audit'] = alleen_controle(b)
    mee = ' Datto controleert alleen.' if d['audit'] else ''
    if _actief(d['uid'], st):
        d['beheer'] = 'datto'
        klaar, niet = d.get('patchPend') or 0, d.get('patchNot') or 0
        mist = d['status'] in ('behind', 'reboot')
        t = {'approvedpending': f"{meerv(klaar)} {'wacht' if klaar == 1 else 'wachten'} op het volgende patchmoment." if klaar else 'Er staan goedgekeurde updates klaar voor het volgende patchmoment.',
             'installerror': 'Datto kon een update niet installeren: kijk in Datto wat er misging.', 'rebootrequired': 'Updates staan erop, wacht op een herstart.',
             'nodata': 'Datto heeft geen patchgegevens van deze computer: controleer dat in Datto.',
             'fullypatched': 'Datto ziet geen ontbrekende updates, Microsoft wel: waarschijnlijk uitgesteld of niet goedgekeurd in het beleid.' if mist else ''}.get(st, '')
        if niet and mist:
            t += f" {meerv(niet)} niet goedgekeurd."
        if raakt:
            d['dubbel'] = True
            t += f" Let op: deze computer krijgt ook updates via Intune ({', '.join(mooi(x) for x in raakt[:2])})."
        d['beheerWhy'] = t.strip()
        return
    lok = d.get('lokaal') or {}
    if d['owner'] == 'personal':
        d['beheer'], d['beheerWhy'] = 'prive', 'Privéapparaat.'
        return
    if raakt:
        d['beheer'], d['beheerWhy'] = 'intune', f"Via {', '.join(mooi(x) for x in raakt[:2])}.{mee}"
        return
    if lok.get('mode') == 'aan' and lok.get('home'):
        from .h_wulokaal import home_tekst
        d['beheer'], d['beheerWhy'] = 'lokaal', home_tekst(lok)
        return
    if lok.get('mode') == 'aan' and (lok['s'] == 'ok' or lok.get('was')):
        d['beheer'], d['beheerWhy'] = 'lokaal', 'Windows installeert zelf volgens de instellingen van Justdata (ingesteld via Datto RMM).' + (' Een aanpassing staat klaar.' if lok['s'] in ('wacht', 'bezig') else f" Aanpassen lukte niet: {lok.get('text')}" if lok['s'] == 'fout' else '')
        return
    if d['iid'] and ring is None:
        d['beheer'], d['beheerWhy'] = 'onbekend', 'De update-instellingen in Intune zijn niet te lezen.' + mee
        return
    if blind and not d['server']:
        d['beheer'], d['beheerWhy'] = 'onbekend', ('Datto controleert alleen, dus Intune hoort dit te doen. Intune is bij deze klant niet te lezen.' if d['audit'] else 'Geen werkend patchbeleid in Datto; Intune is bij deze klant niet te lezen.')
        return
    d['beheer'] = 'geen'
    if lok.get('mode') == 'aan':
        d['beheerWhy'] = f"Instellen via Datto RMM lukte niet: {lok.get('text')}" if lok['s'] == 'fout' else 'Wordt nu ingesteld via Datto RMM.' if lok['s'] == 'bezig' else 'Staat klaar: wordt ingesteld zodra deze computer online is.'
        return
    if d['audit']:
        t = 'Datto controleert alleen en installeert niets'
    elif any(p['on'] and p['past'] for p in b):
        t = 'Het patchbeleid in Datto was eenmalig en is voorbij'
    else:
        t = 'Geen werkend patchbeleid in Datto' if d['uid'] else 'Niet in Datto'
    if d['server']:
        d['beheerWhy'] = t + '.'
    elif d['iid']:
        d['beheerWhy'] = t + (f", en hij valt buiten het updatebeleid in Intune ({', '.join(mooi(x) for x in ring[:2])})." if ring else ', en in Intune is geen updatebeleid ingesteld.')
    else:
        d['beheerWhy'] = t + ', en deze computer staat niet in Intune.'


def tekst(uid: str) -> str:
    """Beleid van deze computer in een regel, voor zover bekend."""
    return '; '.join(f"{p['name']}{' (' + p['when'] + ')' if p['when'] else ''}" for p in _bekend(uid) or [] if _werkt(p))


# ---------------------------------------------------------------- updates per computer
def _updates(uid: str, soort: str) -> list[dict]:
    return [{'title': p.get('title') or p.get('patchId') or '', 'kb': p.get('kbArticleId') or '', 'date': str(p.get('releaseDate') or '')[:10] if not str(p.get('releaseDate') or '').isdigit() else '',
             'cat': [str(c) for c in p.get('category') or []]} for p in _vraag(f'/api/v2/device/{uid}/patches', installStatus=soort).get('patches') or []]


def is_win11(p: dict) -> bool:
    """De upgrade naar Windows 11 zelf, niet een gewone update daarvan."""
    t = p['title'].lower()
    return 'windows 11' in t and 'cumulati' not in t and '.net' not in t and (any('upgrade' in c.lower() for c in p['cat']) or bool(re.search(r'\d\dh\d', t)))


def win11_via_beleid(uid: str) -> bool:
    """Staat de upgrade naar Windows 11 al goedgekeurd in het patchbeleid? Dan niet dubbel inplannen."""
    x = _W11.get(uid)
    if x and time.time() - x[0] < 900:
        return x[1]
    try:
        _W11[uid] = (time.time(), any(is_win11(p) for p in _updates(uid, 'APPROVED_PENDING')))
        return _W11[uid][1]
    except ApiFout as e:
        log.info('Datto-updates van een computer: %s', str(e)[:120])
        return False


@api('wu.patch')
def wu_patch(c: Ctx, b: dict) -> dict:
    """{id}: hoe de updates van deze computer geregeld zijn: beleid en openstaande updates in Datto (alleen lezen)."""
    _zet_auth(c)
    from . import h_winupdates as W
    uid = next((d['uid'] for o in W._organisaties('')[0] for d in o['devices'] if d['id'] == b.get('id')), None)
    if uid is None:
        raise ApiFout('Deze computer staat niet meer in het overzicht. Kies Vernieuwen.')
    if not uid:
        return {'datto': False}
    uit: dict = {'datto': True, 'error': '', 'uid': uid}
    for sleutel, fn in (('policies', lambda: _ophalen(uid)), ('pending', lambda: _updates(uid, 'APPROVED_PENDING')), ('denied', lambda: _updates(uid, 'NOT_APPROVED'))):
        try:
            uit[sleutel] = fn()
        except ApiFout as e:
            uit[sleutel] = []
            uit['error'] = str(e)[:200]
    # opnieuw beoordelen: het beleid kan nu pas bekend zijn
    d = next((d for o in W._organisaties('')[0] for d in o['devices'] if d['id'] == b.get('id')), {})
    return {**uit, 'beheer': d.get('beheer'), 'beheerWhy': d.get('beheerWhy')}
