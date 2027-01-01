"""Patchbeheer: bijhouden per computer en server (v2.170).

- Meten met het Datto-component 'Justdata Patchbeheer' (server/datto/Justdata-patchbeheer.ps1, Mode=controle, alleen lezen): patchniveau, wat er
  mist, wat er is geinstalleerd of mislukt, of er een herstart wacht. De Datto-API geeft dat niet: van een server kent die alleen 'Windows Server
  2022', zonder patchniveau. Vanzelf: servers elke dag, computers buiten Intune elke week, en computers die achterlopen elke drie dagen.
- Servers gaan altijd via Datto RMM. Nu bijwerken, herstart plannen en intrekken: hetzelfde component met Mode=installeren / herstart / annuleer.
  Het script weigert die standen op een gewone computer. Nooit een herstart zonder gekozen tijdstip, en nooit als dat tijdstip al voorbij is.
- Terugdraaien (Mode=terugdraaien, ook op computers): de update met dat KB-nummer verwijderen en tegenhouden, zodat Windows hem niet opnieuw installeert;
  vrijgeven laat hem weer toe. Staat een computer uit, dan blijft de opdracht klaarstaan (`rij`) tot hij online is. Bij klanten zonder Datto kan het alleen
  met de update-ring van de app (`wu.ring`), dus voor alle computers in Intune tegelijk.
- Historie: bij elk ophalen wordt vastgelegd wanneer een computer de maandelijkse update kreeg (`hist`) en per klant hoeveel er bij zijn (`dag`).
- Bewaard in een versleuteld bestand op de Justdata-site (niet in de gedeelde lijst: die leest elke app helemaal in). Schrijven met If-Match:
  twee apps overschrijven elkaar nooit. Vorm: {pc: {uid: {at, r, loop, acts}}, hist: {sleutel: {m: {release: datum}, z}}, dag: {org: {datum: [..4]}}}.
"""
from __future__ import annotations

import base64
import gzip
import json
import logging
import re
import threading
import time
import zlib
from datetime import date, datetime, timedelta
from urllib.parse import quote

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
COMPONENT = re.compile(r'justdata[\s-]*patchbeheer', re.I)
SCRIPT = 'Justdata-patchbeheer.ps1'
PAD = 'Justdata beheer/Patchbeheer/stand.bin'
TUSSEN = 1.2           # seconden tussen twee opdrachten: Datto staat 100 schrijfacties per minuut toe
WACHT, KEREN = 20, 45  # uitslagen ophalen: een kwartier lang elke 20 s; daarna kijkt de planner elke 20 minuten
SERVER_UREN, PC_DAGEN, ACHTER_DAGEN = 20, 7, 3
MAX_KEER = 250
GELDIG = 14            # dagen: een oudere meting telt niet meer voor de beoordeling
GEWOON = 16            # dagen: zo lang mag een gewone uitrol duren
# Windows Server: naam en einde van de ondersteuning door Microsoft
SERVERS = {7601: ('Windows Server 2008 R2', '2020-01-14'), 9200: ('Windows Server 2012', '2023-10-10'), 9600: ('Windows Server 2012 R2', '2023-10-10'), 14393: ('Windows Server 2016', '2027-01-12'),
           17763: ('Windows Server 2019', '2029-01-09'), 20348: ('Windows Server 2022', '2031-10-14'), 26100: ('Windows Server 2025', '2034-11-14')}
WAT = {'controle': 'Controle', 'installeren': 'Updates installeren', 'herstart': 'Herstart plannen', 'annuleer': 'Geplande herstart intrekken', 'terugdraaien': 'Update terugdraaien', 'vrijgeven': 'Update vrijgeven'}
RIJ_DAGEN = 30         # zo lang blijft een opdracht klaarstaan voor een computer die uit staat
_OPSLAG: dict = {'t': 0.0, 'doc': None, 'fout': ''}
_LOOP: dict = {'bezig': False, 'tekst': ''}
_slot, _volg = threading.Lock(), threading.Lock()
_WEK = threading.Event()


def vergeet() -> None:
    _OPSLAG.update(t=0.0, doc=None, fout='')


def nu() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M')


# ---------------------------------------------------------------- opslag
def _bestand_lees() -> tuple[dict, str]:
    from .clients import GB
    from .h_baselinebestand import _fernet, _sp
    g, site = _sp()
    kop = {'Authorization': 'Bearer ' + g._token()}
    url = f"{GB}/sites/{site}/drive/root:/{quote(PAD)}"
    r = g.s.get(url + '?$select=id,eTag', headers=kop, timeout=60)   # eerst de versie, dan de inhoud: wijzigt er tussendoor iets, dan weigert het schrijven
    if r.status_code == 404:
        return {}, ''
    if r.status_code >= 400:
        raise ApiFout(f'De stand van patchbeheer is niet te lezen ({r.status_code}).', r.status_code)
    tag = str(r.json().get('eTag') or '')
    r = g.s.get(url + ':/content', headers=kop, timeout=90)
    if r.status_code >= 400:
        raise ApiFout(f'De stand van patchbeheer is niet te lezen ({r.status_code}).', r.status_code)
    try:
        return json.loads(gzip.decompress(_fernet().decrypt(r.content))), tag
    except Exception as e:  # noqa: BLE001
        raise ApiFout('De stand van patchbeheer kon niet worden gelezen of ontsleuteld.') from e


def _bestand_schrijf(doc: dict, tag: str) -> None:
    from .clients import GB
    from .h_baselinebestand import _fernet, _sp
    g, site = _sp()
    data = _fernet().encrypt(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(',', ':')).encode()))
    kop = {'Authorization': 'Bearer ' + g._token(), 'Content-Type': 'application/octet-stream', **({'If-Match': tag} if tag else {})}
    r = g.s.put(f"{GB}/sites/{site}/drive/root:/{quote(PAD)}:/content", data=data, headers=kop, timeout=120)
    if r.status_code >= 400:
        raise ApiFout(f'De stand van patchbeheer kon niet worden bewaard ({r.status_code}).', r.status_code)


def doc(max_oud: float = 300) -> dict:
    """De bekende stand; niet te lezen = wat we al hadden (het overzicht moet altijd werken)."""
    if _OPSLAG['doc'] is None or time.time() - _OPSLAG['t'] > max_oud:
        with _slot:
            if _OPSLAG['doc'] is None or time.time() - _OPSLAG['t'] > max_oud:
                try:
                    _OPSLAG.update(doc=_bestand_lees()[0], fout='')
                except Exception as e:  # noqa: BLE001
                    _OPSLAG['fout'] = str(e)[:200]
                    log.info('Patchbeheer, stand lezen: %s', str(e)[:160])
                _OPSLAG['t'] = time.time()
    return _OPSLAG['doc'] or {}


def wijzig(fn) -> None:
    """Vers lezen, wijzigen en terugschrijven; was een collega net eerder, dan opnieuw."""
    with _slot:
        for poging in range(6):
            d, tag = _bestand_lees()
            fn(d)
            try:
                _bestand_schrijf(d, tag)
            except ApiFout as e:
                if e.status in (409, 412, 423) and poging < 5:
                    time.sleep(.5 + poging)
                    continue
                raise
            _OPSLAG.update(doc=d, t=time.time(), fout='')
            return


# ---------------------------------------------------------------- uitslag van het component
def _rijen(x, velden: tuple, maximaal: int) -> list[dict]:
    uit = []
    for r in x if isinstance(x, list) else []:
        d = (str(r).split('\t') + [''] * len(velden))[:len(velden)]
        uit.append({k: v.strip()[:110] for k, v in zip(velden, d)})
    return uit[:maximaal]


def lees_uitslag(tekst: str) -> dict | None:
    """De regel 'PATCHC|...' uit de uitvoer. Komt van een computer van een klant: dus begrensd uitpakken en alles nalopen."""
    m = re.search(r'PATCHC\|([A-Za-z0-9+/=]+)', str(tekst or ''))
    if not m:
        return None
    try:
        r = json.loads(zlib.decompressobj(31).decompress(base64.b64decode(m[1]), 200_000))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(r, dict) or not re.fullmatch(r'\d{4,5}\.\d{1,6}', str(r.get('build') or '')):
        return None
    au = r.get('au') if isinstance(r.get('au'), dict) else {}

    def tijd(k):
        return str(r.get(k) or '')[:16] if re.match(r'\d{4}-\d\d-\d\d', str(r.get(k) or '')) else ''
    return {'build': r['build'], 'os': re.sub(r'^Microsoft\s+', '', str(r.get('os') or ''))[:60], 'server': r.get('server') is True, 'dc': r.get('dc') is True, 'boot': tijd('boot'), 'scan': tijd('scan'),
            'free': r['free'] if isinstance(r.get('free'), (int, float)) else None, 'reboot': r.get('reboot') is True, 'off': au.get('off') is True or str(r.get('dienst')).lower() == 'disabled',
            'wsus': str(au.get('wsus') or '')[:80], 'fout': str(r.get('fout') or '')[:160], 'n': r['n'] if isinstance(r.get('n'), int) else None,
            'done': _rijen(r.get('done'), ('date', 'kb', 'title'), 12), 'failed': _rijen(r.get('failed'), ('date', 'kb', 'title', 'code'), 5),
            'hidden': [str(k)[:8] for k in r.get('hidden') or [] if re.fullmatch(r'\d{6,8}', str(k))][:10] if isinstance(r.get('hidden'), list) else [],
            'missing': [{**x, 'dl': x['dl'] == '1'} for x in _rijen(r.get('missing'), ('kb', 'title', 'kind', 'date', 'dl'), 15)]}


def _actietekst(t: str, mode: str) -> tuple[bool, str]:
    """Wat er van een opdracht terechtkwam, in gewone taal."""
    f = re.search(r'FOUT:\s*(.+)', t)
    i = re.search(r'INSTALLATIE=(\d+)/(\d+)', t)
    h = re.search(r'HERSTART=(\S+)', t)
    delen = []
    if i:
        a, b = int(i[1]), int(i[2])
        delen.append('Er stonden geen beveiligingsupdates open.' if not b else f"{a} van {b} update{'' if b == 1 else 's'} geïnstalleerd.")
    if h:
        m = re.fullmatch(r'(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)', h[1])
        delen.append(f'Herstart gepland op {m[3]}-{m[2]}-{m[1]} om {m[4]}.' if m else {'nee': 'Nog niet herstart: plan zelf een herstart.', 'voorbij': 'Niet herstart: het gekozen tijdstip was al voorbij. Plan een nieuw moment.',
                     'al': 'Er stond al een herstart gepland.', 'nietnodig': 'Een herstart is niet nodig.'}.get(h[1], ''))
    w = re.search(r'TERUG=(\d+)/(\d+)', t)
    if w and not f:
        delen.insert(0, 'De update is verwijderd. Na de herstart is hij echt weg en houdt de app hem tegen.' if int(w[1]) else 'De update stond er niet op en wordt tegengehouden.')
    if 'VRIJ=' in t and not f:
        delen.append('De update mag weer worden geïnstalleerd; dat gebeurt op het volgende patchmoment.')
    if 'INGETROKKEN' in t:
        delen.append('De geplande herstart is ingetrokken.')
    if f:
        delen.append(f[1].strip()[:200])
    ok = not f and bool(i is None or int(i[1]) == int(i[2])) and bool(delen or mode == 'controle')
    return ok, ' '.join(x for x in delen if x) or ('' if ok else 'De opdracht gaf geen uitslag.')


# ---------------------------------------------------------------- beoordelen
def _oud(at: str) -> float:
    try:
        return (datetime.now() - datetime.strptime(str(at)[:16], '%Y-%m-%d %H:%M')).total_seconds() / 86400
    except ValueError:
        return 9999


def meting(uid: str) -> dict | None:
    """De laatste meting van deze computer: {at, r}, mits nog geldig."""
    x = ((_OPSLAG['doc'] or {}).get('pc') or {}).get(uid) if uid else None
    return x if x and x.get('r') and _oud(x['at']) <= GELDIG else None


def _nl(d: str) -> str:
    return '-'.join(reversed(str(d)[:10].split('-')))


def versie(d: dict) -> None:
    """Patchniveau en herstart uit de meting overnemen, als die nieuwer is dan wat Intune of Datto meldt."""
    m = meting(d['uid'])
    if not m:
        return
    b, u = (int(x) for x in m['r']['build'].split('.'))
    if len(d['v']) < 4 or (b, u) > (d['v'][2], d['v'][3]):
        d['v'] = (10, 0, b, u)
    if m['r']['reboot'] and _oud(m['at']) <= 2:
        d['reboot'] = True


def veilig(r: dict) -> list[dict]:
    return [x for x in r['missing'] if x['kind'] == 'security']


def kort(d: dict) -> dict | None:
    """Wat het overzicht van een meting laat zien."""
    m = meting(d['uid'])
    if not m:
        return None
    r, sec = m['r'], veilig(m['r'])
    return {'at': m['at'], 'sec': len(sec), 'other': sum(1 for x in r['missing'] if x['kind'] in ('other', 'upgrade')), 'drivers': sum(1 for x in r['missing'] if x['kind'] == 'driver'), 'failed': len(r['failed']),
            'free': r['free'], 'boot': r['boot'], 'dc': r['dc'], 'last': max((x['date'] for x in r['done']), default=''), 'since': min((x['date'] for x in sec if x['date']), default='')}


def tegengehouden(uid: str) -> dict:
    """{kb: {at, by, why}}: updates die hier bewust worden tegengehouden (door de app, of op de computer zelf verborgen)."""
    x = ((_OPSLAG['doc'] or {}).get('pc') or {}).get(uid) or {} if uid else {}
    return {**{k: {'at': '', 'by': '', 'why': ''} for k in (x.get('r') or {}).get('hidden') or []}, **(x.get('held') or {})}


def beoordeel_held(d: dict, upd: dict | None) -> None:
    """Loopt hij achter omdat wij de nieuwste update bewust tegenhouden, dan is dat geen achterstand."""
    h = tegengehouden(d['uid'])
    d['held'] = sorted(h)
    kbs = {re.sub(r'\D', '', k) for k in (upd or {}).get('kb') or []}
    mis = next((k for k in h if k in kbs), '') if not d['server'] else ''
    if d['status'] in ('behind', 'plan', 'reboot') and mis:
        x = h[mis]
        d['status'], d['reason'] = 'held', f"KB{mis} wordt tegengehouden{' sinds ' + _nl(x['at']) if x['at'] else ''}{': ' + x['why'] if x['why'] else ''}."


def beoordeel_server(d: dict) -> None:
    """Een server staat niet in de updatecatalogus van Intune: hier telt wat Windows Update op de server zelf zegt."""
    m = meting(d['uid'])
    build = d['v'][2] if len(d['v']) > 2 else int((re.search(r'10\.0\.(\d{5})', d.get('osText') or '') or [0, 0])[1])
    info = SERVERS.get(build)
    jaar = re.search(r'server\s+(2008 r2|2012 r2|2008|2012|2016|2019|2022|2025)', d.get('osText') or '', re.I)
    if jaar:   # de naam gaat voor: Server 2025 en Windows 11 24H2 delen een buildnummer
        info = next((x for x in SERVERS.values() if x[0].lower() == f'windows server {jaar[1].lower()}'), info)
    if info:
        d['release'], d['eos'] = info
        if info[1] < date.today().isoformat():
            d['status'], d['reason'] = 'old', f'{info[0]} krijgt sinds {_nl(info[1])} geen gewone updates meer. Plan vervanging of een upgrade.'
            return
    if not m:
        if d['status'] == 'unknown' or len(d['v']) >= 4:
            d['status'], d['reason'] = 'unknown', 'Nog niet gecontroleerd. Dat gebeurt vanzelf zodra de server online is.' if d['uid'] else 'Deze server staat niet in Datto RMM, dus de app kan hem niet controleren.'
        return
    r, sec = m['r'], veilig(m['r'])
    wanneer = f"Gecontroleerd op {_nl(m['at'])} om {m['at'][11:]}."
    d['build'] = '.'.join(str(x) for x in d['v'][2:4])
    if r['fout']:
        d['status'], d['reason'] = 'unknown', f"Windows Update op de server geeft een fout: {r['fout']} {wanneer}"
    elif d['reboot']:
        d['status'], d['reason'] = 'reboot', f'Updates staan klaar en wachten op een herstart. {wanneer}'
    elif sec:
        oudste = min((x['date'] for x in sec if x['date']), default='')
        d['status'], d['reason'] = 'behind', f"Mist {len(sec)} beveiligingsupdate{'' if len(sec) == 1 else 's'}{f', de oudste van {_nl(oudste)}' if oudste else ''}."
    else:
        d['status'], d['reason'] = 'ok', f'Alle beveiligingsupdates staan erop. {wanneer}'


def volgorde_server(d: dict) -> None:
    """Patchbeheer staat aan en de update is net uit: dan komt hij vanzelf op het volgende moment."""
    k = kort(d)
    if d['status'] != 'behind' or d['beheer'] not in ('datto', 'lokaal', 'intune') or not k:
        return
    try:
        dagen = (date.today() - date.fromisoformat(k['since'])).days
    except ValueError:
        dagen = 999
    wie = 'Datto' if d['beheer'] == 'datto' else 'Windows zelf'
    if dagen <= GEWOON:
        d['status'], d['reason'] = 'plan', f"{wie} installeert dit op het volgende patchmoment. {d['reason']}"
    else:
        d['reason'] += f' {wie} had dit al moeten doen: kijk waarom het niet lukt.'


# ---------------------------------------------------------------- opdrachten geven en uitslagen verwerken
def _starten(dev: list, mode: str, when: str, wie: str, kb: str = '') -> dict:
    """Opdrachten geven aan `dev` (uid, name). Eerst gedeeld vastleggen, dan pas starten: nooit twee keer hetzelfde."""
    from . import h_winupdates as W
    from .h_omgevingen import _quickjob
    comp, mis = W._component_stand(COMPONENT)
    if not comp:
        raise ApiFout("Het component 'Justdata Patchbeheer' staat nog niet klaar in Datto RMM. " + mis)
    mijn: list = []

    def claim(al):
        mijn.clear()
        for x in dev:
            r = al.setdefault('pc', {}).setdefault(x['uid'], {'at': ''})
            r['name'] = x['name']
            loop = r.get('loop')
            if loop and _oud(loop['at']) < .5:
                continue   # er loopt al iets
            r['loop'] = {'mode': mode, 'when': when, 'at': nu(), 'by': wie, 'job': '', **({'kb': kb} if kb else {})}
            mijn.append(x)
    wijzig(claim)
    jobs: dict = {}
    for i, x in enumerate(mijn):
        _LOOP['tekst'] = f'{WAT[mode]}: {i + 1} van {len(mijn)}'
        try:
            jobs[x['uid']] = (_quickjob(x['uid'], f"{'Patchcontrole' if mode == 'controle' else WAT[mode]} - {x['name']}", comp, {'Mode': mode, 'When': when, 'Update': f'KB{kb}' if kb else 'nee'})['uid'], '')
        except Exception as e:  # noqa: BLE001
            log.info('Patchbeheer, %s op %s: %s', mode, x['name'], str(e)[:160])
            jobs[x['uid']] = ('', str(e)[:200])
            if getattr(e, 'status', 0) in (403, 429):   # niet doorgaan: Datto blokkeert anders het adres
                break
        if i + 1 < len(mijn):
            time.sleep(TUSSEN)

    def zet(al):
        for x in mijn:
            r = al['pc'].get(x['uid'])
            if not r or not r.get('loop'):
                continue
            job, fout = jobs.get(x['uid'], ('', 'Niet gestart: Datto liet even niets meer toe.'))
            if job:
                r['loop']['job'] = job
            else:
                lp = r.pop('loop')
                if mode != 'controle':
                    _bij(r, lp, False, 'Datto: ' + fout)
    if mijn:
        wijzig(zet)
    _LOOP['tekst'] = ''
    return {'started': sum(1 for j, _ in jobs.values() if j), 'busy': len(dev) - len(mijn), 'errors': [f"{x['name']}: {jobs[x['uid']][1]}" for x in mijn if x['uid'] in jobs and not jobs[x['uid']][0]]}


def _bij(r: dict, lp: dict, ok: bool, tekst: str) -> None:
    r['acts'] = [{'at': lp['at'], 'by': lp.get('by') or '', 'mode': lp['mode'], 'when': lp.get('when') or '', **({'kb': lp['kb']} if lp.get('kb') else {}), 'ok': ok, 'text': tekst[:300]}, *(r.get('acts') or [])][:12]


def verwerken() -> int:
    """Uitslagen van lopende opdrachten ophalen; geeft hoeveel er nog lopen."""
    from .h_omgevingen import _resultaat
    open_ = {u: dict(r['loop']) for u, r in (doc(60).get('pc') or {}).items() if r.get('loop')}
    klaar, nog = {}, 0
    for uid, lp in open_.items():
        x, grens = None, 1.5 if lp['mode'] == 'controle' else 3
        if lp.get('job'):
            try:
                x = _resultaat(lp['job'], uid)
            except Exception as e:  # noqa: BLE001
                log.info('Patchbeheer, uitslag ophalen: %s', str(e)[:120])
            time.sleep(min(TUSSEN, .2))
        t = (x or {}).get('output') or ''
        if x and (x.get('ok') is not None or x.get('status') in ('completed', 'expired', 'failed')):
            klaar[uid] = (lp, lees_uitslag(t), *_actietekst(t, lp['mode']))
        elif _oud(lp['at']) > grens:
            klaar[uid] = (lp, None, False, 'Geen uitslag gekregen: de computer was waarschijnlijk uit.')
        else:
            nog += 1
    if klaar:
        def zet(al):
            for uid, (lp, r, ok, tekst) in klaar.items():
                x = (al.get('pc') or {}).get(uid)
                if not x or (x.get('loop') or {}).get('at') != lp['at']:
                    continue   # een collega was eerder
                x.pop('loop')
                if r:
                    x.update(at=nu(), r=r)
                    x.pop('mis', None)
                elif lp['mode'] == 'controle':
                    x['mis'] = {'at': nu(), 'text': tekst or 'De controle gaf geen uitslag.'}
                if lp['mode'] != 'controle':
                    _bij(x, lp, ok, tekst)
                if ok and lp['mode'] == 'terugdraaien' and lp['kb'] in (x.get('held') or {}):
                    x['held'][lp['kb']]['ok'] = True
                elif lp.get('kb') and lp['mode'] in ('terugdraaien', 'vrijgeven') and (ok or lp['mode'] == 'terugdraaien'):   # vrijgegeven, of het terugdraaien mislukte
                    (x.get('held') or {}).pop(lp['kb'], None)
                    if ok and x.get('r'):
                        x['r']['hidden'] = [k for k in x['r'].get('hidden') or [] if k != lp['kb']]
        wijzig(zet)
    return nog


def volgen(keren: int = KEREN) -> None:
    def loop():
        if not _volg.acquire(blocking=False):
            return
        try:
            _LOOP['bezig'] = True
            for _ in range(keren):
                _WEK.clear()
                if not verwerken() and not _WEK.is_set():
                    break
                _WEK.wait(WACHT)
            from . import h_winupdates as W   # de dagstand met de nieuwe metingen bijwerken
            orgs, upd, _ = W._organisaties('')
            if orgs and W._JOB['eind']:
                _vastleggen(orgs, upd)
        except Exception as e:  # noqa: BLE001
            log.warning('Patchbeheer, uitslagen volgen: %s', str(e)[:200])
        finally:
            _LOOP.update(bezig=False, tekst='')
            _volg.release()
    _WEK.set()
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='patchvolgen').start()


def stand() -> dict:
    lopend = [u for u, r in ((_OPSLAG['doc'] or {}).get('pc') or {}).items() if r.get('loop')]
    return {'busy': _LOOP['bezig'] and bool(lopend or _LOOP['tekst']), 'n': len(lopend), 'text': _LOOP['tekst'], 'error': _OPSLAG['fout']}


# ---------------------------------------------------------------- historie en vanzelf controleren
def _vastleggen(orgs: list, upd: dict | None) -> None:
    vandaag, rel, kbs = date.today().isoformat(), (upd or {}).get('release') or '', {re.sub(r'\D', '', k) for k in (upd or {}).get('kb') or []}
    weg, oudste = (date.today() - timedelta(days=90)).isoformat(), (date.today() - timedelta(days=400)).isoformat()

    def zet(al):
        h, dag, pc = al.setdefault('hist', {}), al.setdefault('dag', {}), al.setdefault('pc', {})
        for o in orgs:
            for d in o['devices']:
                x = h.setdefault(d['uid'] or d['id'], {'m': {}})
                if rel and d['status'] == 'ok' and rel not in x['m']:
                    exact = next((y['date'] for y in ((pc.get(d['uid']) or {}).get('r') or {}).get('done') or [] if y['kb'] and y['kb'] in kbs and y['date'] >= rel), '')
                    x['m'][rel] = exact or (vandaag if x.get('nok') == rel else '<' + vandaag)   # '<' = uiterlijk: we zagen hem nog niet zonder
                elif rel and d['status'] in ('behind', 'plan', 'reboot'):
                    x['nok'] = rel
                x['z'] = vandaag
                x['m'] = {k: v for k, v in x['m'].items() if k >= oudste}
            pcs, srv = [d for d in o['devices'] if not d['server'] and d['status'] != 'unknown'], [d for d in o['devices'] if d['server'] and d['status'] != 'unknown']
            r = dag.setdefault(o['key'], {})
            r[vandaag] = [sum(1 for d in pcs if d['status'] == 'ok'), len(pcs), sum(1 for d in srv if d['status'] == 'ok'), len(srv)]
            dag[o['key']] = {k: v for k, v in r.items() if k >= weg}
        for k in [k for k, x in h.items() if x.get('z', '') < weg]:
            h.pop(k)
        for k in [k for k, x in pc.items() if not x.get('loop') and not x.get('rij') and not x.get('held') and _oud(x.get('at') or x.get('mis', {}).get('at') or '') > 90]:
            pc.pop(k)
        for k in [k for k, x in dag.items() if not x or max(x) < weg]:
            dag.pop(k)
        al['d'] = vandaag
    wijzig(zet)


def _aan_de_beurt(orgs: list) -> list:
    al = doc().get('pc') or {}
    uit = []
    for o in orgs:
        for d in o['devices']:
            if not d['uid'] or not d['online'] or d['owner'] == 'personal':
                continue
            x = al.get(d['uid']) or {}
            oud = min(_oud(x.get('at') or ''), _oud((x.get('mis') or {}).get('at') or ''))   # mislukt telt ook: niet elk uur opnieuw
            if x.get('loop'):
                continue
            if d['server'] and oud > SERVER_UREN / 24 or not d['server'] and (not d['iid'] and oud > PC_DAGEN or d['status'] in ('behind', 'reboot') and oud > ACHTER_DAGEN):
                uit.append((not d['server'], -oud, d))
    return [d for _, _, d in sorted(uit, key=lambda x: x[:2])][:MAX_KEER]


def rij_geven(datto: list) -> int:
    """Opdrachten die klaarstonden voor computers die uit waren, alsnog geven nu ze online zijn."""
    online = {x['uid']: x['name'] for x in datto or [] if x['online']}
    al = doc(60).get('pc') or {}
    if not any(r.get('rij') for r in al.values()):
        return 0
    groepen: dict = {}

    def pak(d):
        groepen.clear()
        for uid, r in (d.get('pc') or {}).items():
            q = r.get('rij')
            if q and _oud(q['at']) > RIJ_DAGEN:
                lp = r.pop('rij')
                _bij(r, lp, False, f'Niet uitgevoerd: de computer was {RIJ_DAGEN} dagen niet online.')
                if lp['mode'] == 'terugdraaien':
                    (r.get('held') or {}).pop(lp['kb'], None)
            elif q and uid in online and not r.get('loop'):
                r.pop('rij')
                groepen.setdefault((q['mode'], q['when'], q['by'], q['kb']), []).append({'uid': uid, 'name': online[uid]})
    wijzig(pak)
    n = 0
    for (mode, when, wie, kb), dev in groepen.items():
        n += _starten(dev, mode, when, wie, kb)['started']
    return n


def na_ophalen(staat) -> None:
    """Na het ophalen van alle klanten: historie vastleggen en (directie) controleren wie er aan de beurt is."""
    from . import h_winupdates as W
    if not W._JOB['eind'] and not W._JOB['intune'] and not W._JOB['datto']:
        return

    def loop():
        try:
            doc(0)
            orgs, upd, _ = W._organisaties('')
            _vastleggen(orgs, upd)
            if not is_directie(staat) or not W._component(COMPONENT):
                return
            if rij_geven(W._JOB['datto']):
                volgen()
            if W._doc().get('auto') is False:
                return
            dev = _aan_de_beurt(orgs)
            if dev:
                _LOOP['bezig'] = True
                r = _starten(dev, 'controle', 'nee', '')
                log.info('Patchcontrole vanzelf gestart op %d computer(s)', r['started'])
            volgen()
        except Exception as e:  # noqa: BLE001
            log.info('Patchbeheer bijhouden: %s', str(e)[:200])
            if not _volg.locked():
                _LOOP.update(bezig=False, tekst='')
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='patchstand').start()


def planner_stap(staat) -> None:
    """Elke 20 minuten (h_wulokaal.planner): uitslagen die later kwamen, en een keer per dag de stand van alle klanten ophalen."""
    from . import h_winupdates as W
    if not is_directie(staat):
        return
    al = doc()
    gegeven = rij_geven(W._datto()) if any(r.get('rij') for r in (al.get('pc') or {}).values()) else 0
    if gegeven or any(r.get('loop') for r in (al.get('pc') or {}).values()):
        volgen(KEREN if gegeven else 3)
    vandaag = date.today().isoformat()
    klanten = [{'id': k['id'], 'name': k.get('name') or k.get('naam') or '', 'access': k.get('access') is not False} for k in getattr(staat, 'klanten', None) or [] if k.get('id')]
    if al.get('d') == vandaag or al.get('claim') == vandaag or not klanten or W._JOB['bezig'] or _OPSLAG['fout'] or datetime.now().hour < 7:
        return
    mijn = []

    def claim(x):
        mijn.clear()
        if x.get('claim') != vandaag:
            x['claim'] = vandaag
            mijn.append(1)
    wijzig(claim)
    if mijn:
        log.info('Patchbeheer: dagelijkse stand van %d klant(en) ophalen', len(klanten))
        W.ophalen(staat, klanten)


# ---------------------------------------------------------------- voor het scherm
def _kies(ids) -> list:
    from . import h_winupdates as W
    ids = {str(i) for i in ids or []}
    return [{**d, 'org': o['name']} for o in W._organisaties('')[0] for d in o['devices'] if d['id'] in ids]


@api('wu.controle')
def controle(c: Ctx, b: dict) -> dict:
    """{ids}: nu op deze computers en servers kijken wat er mist (alleen lezen)."""
    _zet_auth(c)
    dev = _kies(b.get('ids'))
    kan = [d for d in dev if d['uid'] and d['online'] and d['owner'] != 'personal']
    if not kan:
        raise ApiFout('Deze computer staat uit, of staat niet in Datto RMM. Controleren kan dan niet.' if len(dev) < 2 else 'Geen van deze computers staat nu aan en in Datto RMM. Controleren kan dan niet.')
    from .h_omgevingen import _wie
    _LOOP['bezig'] = True
    try:
        r = _starten(kan[:100], 'controle', 'nee', _wie() or '')
    finally:
        _LOOP['bezig'] = _volg.locked()
    if r['errors'] and not r['started']:
        raise ApiFout('De controle is niet gestart. ' + r['errors'][0])
    volgen()
    c.L(f"Patchcontrole gestart op {r['started']} computer(s).")
    return {**r, 'skipped': len(dev) - len(kan[:100])}


@api('wu.server.doe')
def server_doe(c: Ctx, b: dict) -> dict:
    """{ids, mode: installeren|herstart|annuleer, when?: 'JJJJ-MM-DDTUU:MM' | ''}: servers bijwerken of een herstart plannen, via Datto RMM."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan servers bijwerken en herstarts plannen.')
    mode, when = str(b.get('mode') or ''), str(b.get('when') or '')
    if mode not in ('installeren', 'herstart', 'annuleer'):
        raise ApiFout('Kies wat er moet gebeuren.')
    _moment(when)
    if not when and mode == 'herstart':
        raise ApiFout('Kies wanneer de server opnieuw moet starten.')
    dev = _kies(b.get('ids'))
    if not dev or mode == 'installeren' and any(not d['server'] for d in dev):
        raise ApiFout('Installeren via deze knop kan alleen op servers.')
    uit = [d['name'] for d in dev if not d['uid'] or not d['online']]
    kan = [d for d in dev if d['uid'] and d['online']]
    if not kan:
        raise ApiFout(f"{', '.join(uit[:3])}: niet online in Datto RMM, dus er is niets gestart.")
    from .h_omgevingen import _wie
    _LOOP['bezig'] = True
    try:
        r = _starten(kan, mode, when if mode != 'annuleer' and when else 'nee', _wie() or str((c.staat.auth.account or {}).get('name') or ''))
    finally:
        _LOOP['bezig'] = _volg.locked()
    if r['errors'] and not r['started']:
        raise ApiFout('Er is niets gestart. ' + r['errors'][0])
    volgen()
    tekst = f"{WAT[mode]} op {', '.join(d['name'] for d in kan[:5])}{' en meer' if len(kan) > 5 else ''}"
    c.L(tekst + (f' (herstart {_nl(when)} {when[11:]})' if when and mode != 'annuleer' else '') + '.')
    return {**r, 'offline': uit}


def _moment(when: str) -> None:
    if not when:
        return
    try:
        t = datetime.strptime(when, '%Y-%m-%dT%H:%M')
    except ValueError:
        raise ApiFout('Het tijdstip voor de herstart klopt niet.') from None
    if t < datetime.now() + timedelta(minutes=5):
        raise ApiFout('Kies een tijdstip dat minstens vijf minuten in de toekomst ligt.')
    if t > datetime.now() + timedelta(days=14):
        raise ApiFout('Kies een tijdstip binnen twee weken.')


@api('wu.terug')
def terug(c: Ctx, b: dict) -> dict:
    """{ids, kb, mode: terugdraaien|vrijgeven, when?: herstart 'JJJJ-MM-DDTUU:MM', why}: een update van computers en servers halen en tegenhouden,
    of weer toelaten. Via Datto RMM; wie uit staat volgt vanzelf."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan updates terugdraaien.')
    from . import h_winupdates as W
    from .h_omgevingen import _wie
    mode, when, waarom = str(b.get('mode') or 'terugdraaien'), str(b.get('when') or ''), str(b.get('why') or '').strip()[:200]
    kb = re.sub(r'^KB', '', str(b.get('kb') or '').strip(), flags=re.I)
    if mode not in ('terugdraaien', 'vrijgeven'):
        raise ApiFout('Kies wat er moet gebeuren.')
    if not re.fullmatch(r'\d{6,8}', kb):
        raise ApiFout('Vul een geldig KB-nummer in, bijvoorbeeld KB5135566.')
    if mode == 'terugdraaien' and len(waarom) < 5:
        raise ApiFout('Schrijf kort op waarom je deze update terugdraait. Collega\'s zien dat terug.')
    _moment(when)
    comp, mis = W._component_stand(COMPONENT)
    if not comp:
        raise ApiFout("Het component 'Justdata Patchbeheer' staat nog niet klaar in Datto RMM. " + mis)
    alle = _kies(b.get('ids'))
    dev = [d for d in alle if d['uid'] and d['owner'] != 'personal'][:300]
    if not dev:
        raise ApiFout('Deze computers staan niet in Datto RMM. Terugdraaien kan dan alleen voor de hele klant tegelijk, via Intune.')
    wie, moment = _wie() or str((c.staat.auth.account or {}).get('name') or ''), when if when and mode == 'terugdraaien' else 'nee'
    straks = [d for d in dev if not d['online']]

    def zet(al):
        for d in dev:
            r = al.setdefault('pc', {}).setdefault(d['uid'], {'at': ''})
            r['name'] = d['name']
            r.pop('rij', None)   # een nieuwe opdracht vervangt wat nog klaarstond
            if mode == 'terugdraaien':
                r.setdefault('held', {})[kb] = {'at': nu(), 'by': wie, 'why': waarom}
            if not d['online']:
                r['rij'] = {'mode': mode, 'when': moment, 'by': wie, 'kb': kb, 'at': nu()}
    wijzig(zet)
    nu_ = [d for d in dev if d['online']]
    _LOOP['bezig'] = True
    try:
        r = _starten(nu_, mode, moment, wie, kb) if nu_ else {'started': 0, 'busy': 0, 'errors': []}
    finally:
        _LOOP['bezig'] = _volg.locked()
    volgen()
    c.L(f"{WAT[mode]}: KB{kb} op {len(dev)} computer(s) of server(s)" + (f' ({waarom})' if waarom else '') + '.')
    return {**r, 'waiting': len(straks), 'skipped': [d['name'] for d in alle if not d['uid'] or d['owner'] == 'personal']}


@api('wu.ring')
def ring(c: Ctx, b: dict) -> dict:
    """{key, what: pauze|terug|hervat}: de update-ring van de app bij deze klant pauzeren, de laatste maandupdate laten verwijderen, of hervatten.
    Geldt voor alle computers in die ring. Microsoft hervat zelf na 35 dagen."""
    from . import h_wubeheer as BH, h_winupdates as W
    from .h_intune import _probeer
    BH._eis(c)
    wat = str(b.get('what') or '')
    if wat not in ('pauze', 'terug', 'hervat'):
        raise ApiFout('Kies wat er moet gebeuren.')
    o = BH._org(str(b.get('key') or ''))
    if not o['tid']:
        raise ApiFout('Deze klant heeft geen Intune.')
    with BH._BIJ:
        cx = W._open(c.staat, o['tid'], o['name'])
        g = cx.g
        x = next((x for x in _probeer(cx, lambda: BH.PB.configs(g)) if BH._is_ring(x) and x.get('displayName') == BH.NAAM), None)
        if not x:
            raise ApiFout('Bij deze klant staat geen update-ring van deze app. Stel eerst patchbeheer via Intune in.')
        _probeer(cx, lambda: g.patch(f"{BH.PAD}/{x['id']}", {'@odata.type': x.get('@odata.type') or '#microsoft.graph.windowsUpdateForBusinessConfiguration',
                                                              'qualityUpdatesPaused': wat != 'hervat', 'qualityUpdatesWillBeRolledBack': wat == 'terug'}))
        na = next((y for y in BH.PB.configs(g) if y['id'] == x['id']), {})
        if bool(na.get('qualityUpdatesPaused')) != (wat != 'hervat') or wat == 'terug' and not na.get('qualityUpdatesWillBeRolledBack'):
            raise ApiFout('Microsoft heeft de wijziging niet overgenomen. Probeer het over een paar minuten opnieuw.')
        BH._opnieuw_lezen(cx, o['tid'])
    c.L({'pauze': 'Updates gepauzeerd', 'terug': 'Laatste maandupdate teruggedraaid', 'hervat': 'Updates hervat'}[wat] + f" via Intune bij {o['name']}.")
    return {'ok': True}


@api('wu.pc')
def pc(c: Ctx, b: dict) -> dict:
    """{id}: alles wat is bijgehouden van een computer of server: laatste meting, historie per maand en opdrachten."""
    _zet_auth(c)
    from . import h_winupdates as W
    d = next(iter(_kies([b.get('id')])), None)
    if not d:
        raise ApiFout('Deze computer staat niet meer in het overzicht. Kies Vernieuwen.')
    al = doc(30)
    x = (al.get('pc') or {}).get(d['uid']) or {} if d['uid'] else {}
    h = ((al.get('hist') or {}).get(d['uid'] or d['id']) or {}).get('m') or {}
    namen = {r['release']: r['name'] for r in W._JOB['catalogus']}
    rondes = []
    try:
        for r in W._rondes():
            y = next((y for y in r.get('devices') or [] if y['id'] == d['id']), None)
            if y:
                rondes.append({'at': r.get('at') or '', 'by': r.get('by') or '', 'kind': r.get('kind') or 'update', 'version': r.get('version') or '', 'error': y.get('error') or ''})
    except Exception as e:  # noqa: BLE001
        log.info('Patchbeheer, rondes lezen: %s', str(e)[:120])
    return {'at': x.get('at') or '', 'r': x.get('r'), 'valid': bool(meting(d['uid'])), 'miss': x.get('mis'), 'loop': x.get('loop') and {k: x['loop'][k] for k in ('mode', 'when', 'at', 'by')}, 'acts': x.get('acts') or [], 'queue': x.get('rij'),
            'held': [{'kb': k, **v} for k, v in tegengehouden(d['uid']).items()],
            'history': [{'release': k, 'name': namen.get(k, ''), 'date': v.lstrip('<'), 'before': v.startswith('<')} for k, v in sorted(h.items(), reverse=True)][:13], 'rounds': rondes,
            'status': d['status'], 'reason': d['reason'], 'error': _OPSLAG['fout']}


@api('wu.klant')
def klant(c: Ctx, b: dict) -> dict:
    """{key}: verloop van een klant: per dag hoeveel computers en servers bij zijn, per maandupdate wie hem heeft, en de laatste opdrachten."""
    _zet_auth(c)
    from . import h_winupdates as W
    o = next((o for o in W._organisaties('')[0] if o['key'] == b.get('key')), None)
    al = doc(60)
    if not o:
        return {'days': [], 'months': [], 'acts': [], 'error': _OPSLAG['fout']}
    return {**verloop(o, al), 'error': _OPSLAG['fout']}


def trend(key: str) -> list:
    """Percentage bijgewerkte computers en servers van de laatste 14 dagen, voor het lijntje per klant."""
    r = ((_OPSLAG['doc'] or {}).get('dag') or {}).get(key) or {}
    return [round((v[0] + v[2]) * 100 / (v[1] + v[3])) for _, v in sorted(r.items())[-14:] if v[1] + v[3]]


def totaal() -> list:
    """Alle klanten samen per dag: [dag, computers bij, computers, servers bij, servers]. Wie op een dag niet gemeten is, telt mee met de dag ervoor."""
    per = ((_OPSLAG['doc'] or {}).get('dag') or {}).values()
    dagen = sorted({k for r in per for k in r})[-60:]
    uit = []
    for dag in dagen:
        som = [0, 0, 0, 0]
        for r in per:
            k = max((x for x in r if x <= dag), default='')
            som = [a + b for a, b in zip(som, r[k])] if k else som
        uit.append([dag, *som])
    return uit


def verloop(o: dict, al: dict) -> dict:
    h, sl = al.get('hist') or {}, [d['uid'] or d['id'] for d in o['devices']]
    per: dict = {}
    for k in sl:
        for rel, v in ((h.get(k) or {}).get('m') or {}).items():
            r = per.setdefault(rel, {'n': 0, 'dagen': []})
            r['n'] += 1
            if not v.startswith('<'):
                r['dagen'].append((date.fromisoformat(v) - date.fromisoformat(rel)).days)
    acts = [{**a, 'name': d['name']} for d in o['devices'] if d['uid'] for a in ((al.get('pc') or {}).get(d['uid']) or {}).get('acts') or []]
    return {'days': [[k, *v] for k, v in sorted(((al.get('dag') or {}).get(o['key']) or {}).items())],
            'months': [{'release': k, 'n': v['n'], 'total': len(sl), 'days': round(sum(v['dagen']) / len(v['dagen'])) if v['dagen'] else None} for k, v in sorted(per.items(), reverse=True)][:6],
            'acts': sorted(acts, key=lambda a: a['at'], reverse=True)[:25]}
