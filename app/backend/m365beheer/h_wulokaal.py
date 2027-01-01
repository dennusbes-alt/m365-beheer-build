"""Windows-updates: patchbeheer voor computers die niet in Intune zitten, ingesteld via Datto RMM.

Het component 'Windows-updatebeheer' (server/datto/Windows-updatebeheer.ps1) zet het updatebeleid van Windows zelf vast op de computer en
bewaart wat er stond (Mode=uit zet dat terug). Nodig omdat de Datto-API geen patchbeleid kan maken.

Stand per computer gedeeld in 'windows-updates' > lokaal {uid: {name, mode: aan|uit, s: wacht|bezig|ok|fout, set, job, at, text}}:
- wacht = klaargezet; `sturen` geeft de opdracht zodra de computer online is (na elk ophalen en elk uur, alleen met een directie-login).
- Windows Home negeert elk updatebeleid. Meldt het component dat, dan krijgt de regel 'home' en laat de app zelf elke week 'Windows-update forceren' draaien
  (`_home_geven`, zelfde component als Nu bijwerken, dus er hoeft niets nieuws in Datto): {last: laatste keer, hjob, hok, htext}. Wordt de computer Pro, dan volgt gewoon het beleid.
- Eerst wordt gedeeld vastgelegd wie een computer oppakt, dan pas gestart: collega's doen nooit hetzelfde werk dubbel.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta

from .clients import achtergrond_fn
from .rechten import is_directie

log = logging.getLogger('m365beheer')
COMPONENT = re.compile(r'windows[\s-]*updatebeheer', re.I)
SCRIPT = 'Windows-updatebeheer.ps1'
TUSSEN = 0.7          # seconden tussen twee opdrachten: Datto staat 100 schrijfacties per minuut toe
LOOP_SEC = 1200
WACHT = 60
HOME_DAGEN, HOME_OPNIEUW = 7, 1   # elke week; na een mislukte poging de volgende dag weer
_HOME = re.compile(r'windows home', re.I)
_BEZIG = threading.Lock()
_WEK = threading.Event()
_PLANNER: dict = {}


def nu() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M')


def home_omzetten(al: dict) -> dict:
    """Computers die eerder op Windows Home vastliepen, vallen nu onder de wekelijkse ronde."""
    for r in al.values():
        if r['s'] == 'fout' and r['mode'] == 'aan' and _HOME.search(r.get('text') or ''):
            r.update(s='ok', home=True, text='')
    return al


def zet_klaar(doc: dict, dev: list, modus: str, instel: str = '') -> None:
    """In de gedeelde stand: deze computers moeten (aan of uit)."""
    al = home_omzetten(doc.setdefault('lokaal', {}))
    for d in dev:
        oud = al.get(d['uid'])
        if oud and oud.get('home'):   # op de computer zelf staat niets ingesteld
            if modus == 'uit':
                al.pop(d['uid'])
            else:
                oud.update(set=instel)
            continue
        if modus == 'uit' and (not oud or oud['mode'] == 'aan' and oud['s'] == 'wacht' and not oud.get('was')):
            al.pop(d['uid'], None)   # er is op de computer nog nooit iets ingesteld
            continue
        if oud and oud['mode'] == modus and oud['s'] in ('ok', 'bezig') and (modus == 'uit' or oud.get('set') == instel):
            continue
        al[d['uid']] = {'name': d['name'], 'mode': modus, 's': 'wacht', 'set': instel or (oud or {}).get('set', ''), 'at': nu(), 'was': bool(oud and (oud.get('was') or oud['s'] in ('ok', 'bezig')))}


def uitkomst(x: dict) -> dict | None:
    """Uitvoer van het component -> {s, text}; None = nog bezig."""
    t = x.get('output') or ''
    if x.get('ok') is None and x.get('status') not in ('completed', 'expired', 'failed'):
        return None
    if 'KLAAR' in t and 'FOUT' not in t and ('INGESTELD=' in t or 'UITGEZET' in t):
        return {'s': 'ok', 'text': ''}
    if x.get('status') == 'expired' and not t:
        return {'s': 'wacht', 'text': ''}   # was toch niet online: later opnieuw
    m = re.search(r'FOUT:?\s*(.+)', t)
    if m and _HOME.search(m[1]):
        return {'s': 'ok', 'home': True, 'text': ''}
    return {'s': 'fout', 'text': (m[1].strip() if m else 'De Datto-job is mislukt.')[:220]}


def _ophalen() -> int:
    """Uitslagen van lopende opdrachten verwerken; geeft hoeveel er nog lopen."""
    from . import h_winupdates as W
    from .h_omgevingen import _resultaat
    nieuw, nog = {}, 0
    grens = (datetime.now() - timedelta(hours=24)).strftime('%Y-%m-%d %H:%M')
    for uid, r in list((W._doc(True).get('lokaal') or {}).items()):
        if r['s'] != 'bezig':
            continue
        x = None
        if r.get('job'):
            try:
                x = uitkomst(_resultaat(r['job'], uid))
            except Exception as e:  # noqa: BLE001
                log.info('Updatebeheer via Datto: uitslag van %s: %s', r['name'], str(e)[:120])
            time.sleep(.2)
        if not x and r['at'] < grens:   # app gestopt voor de opdracht weg was, of de uitslag komt niet meer
            x = {'s': 'wacht', 'text': ''}
        if x:
            nieuw[uid] = (r.get('job'), x)
        else:
            nog += 1
    if nieuw:
        def zet(doc):
            al = doc.get('lokaal') or {}
            for uid, (job, x) in nieuw.items():
                r = al.get(uid)
                if not r or r.get('job') != job or r['s'] != 'bezig':
                    continue   # intussen opnieuw ingesteld
                if r['mode'] == 'uit' and x['s'] == 'ok':
                    al.pop(uid)
                else:
                    r.update(x, at=nu())
        W._doc_zetten(zet)
    return nog


def _geven(datto: list) -> int:
    """Opdrachten geven aan computers die wachten en nu online zijn."""
    from . import h_winupdates as W
    from .h_omgevingen import _quickjob
    comp = W._component(COMPONENT)
    if not comp:
        return 0
    online = {x['uid'] for x in datto if x['online']}
    mijn: dict = {}

    def claim(doc):
        mijn.clear()
        for uid, r in (doc.get('lokaal') or {}).items():
            if r['s'] == 'wacht' and uid in online:
                r.update(s='bezig', job='', at=nu())
                mijn[uid] = dict(r)
    if not any(r['s'] == 'wacht' and u in online for u, r in (W._doc(True).get('lokaal') or {}).items()):
        return 0
    W._doc_zetten(claim)
    klaar: dict = {}
    stop = False
    for uid, r in mijn.items():
        if stop:
            klaar[uid] = {'s': 'wacht'}
            continue
        try:
            klaar[uid] = {'job': _quickjob(uid, f"Windows-updatebeheer {r['mode']} - {r['name']}", comp, {'Mode': r['mode'], 'Settings': r['set'] or 'nvt'})['uid']}
        except Exception as e:  # noqa: BLE001
            log.info('Updatebeheer via Datto bij %s: %s', r['name'], str(e)[:160])
            stop = getattr(e, 'status', 0) in (403, 429)   # niet doorgaan: Datto blokkeert anders het adres
            klaar[uid] = {'s': 'wacht'} if stop else {'s': 'fout', 'text': 'Datto: ' + str(e)[:200]}
        time.sleep(TUSSEN)

    def zet(doc):
        for uid, x in klaar.items():
            r = (doc.get('lokaal') or {}).get(uid)
            if r and r['s'] == 'bezig' and not r.get('job'):
                r.update(x)
    if klaar:
        W._doc_zetten(zet)
    log.info('Updatebeheer via Datto: %d opdracht(en) gegeven', sum(1 for x in klaar.values() if x.get('job')))
    return len(klaar)


def _home_aan_de_beurt(r: dict) -> bool:
    if not r.get('home') or r['mode'] != 'aan' or r.get('hjob'):
        return False
    grens = datetime.now() - timedelta(days=HOME_DAGEN if r.get('hok', True) else HOME_OPNIEUW)
    return (r.get('last') or '') < grens.strftime('%Y-%m-%d %H:%M')


def _home(datto: list) -> int:
    """Windows Home: uitslagen ophalen en de wekelijkse ronde starten bij wie online is. Geeft hoeveel er nog lopen."""
    from . import h_winupdates as W
    from .h_omgevingen import _quickjob, _resultaat
    per = {x['uid']: x for x in datto}
    al = W._doc(True).get('lokaal') or {}
    if not any(r.get('home') or r['s'] == 'fout' and _HOME.search(r.get('text') or '') for r in al.values()):
        return 0
    klaar, grens = {}, (datetime.now() - timedelta(hours=36)).strftime('%Y-%m-%d %H:%M')
    for uid, r in al.items():
        if not r.get('hjob'):
            continue
        x = None
        try:
            x = W._uitkomst(_resultaat(r['hjob'], uid)) if r['hjob'] != '?' else None
        except Exception as e:  # noqa: BLE001
            log.info('Windows Home: uitslag van %s: %s', r['name'], str(e)[:120])
        if x:
            klaar[uid] = (r['hjob'], x['jobOk'], x.get('text') or '')
            if x.get('build'):
                W._DATTO_BUILD[uid] = tuple(x['build'])
        elif (r.get('last') or '') < grens:
            klaar[uid] = (r['hjob'], False, 'Geen uitslag gekregen van Datto.')
    mijn: dict = {}
    comp = W._component()

    def zet(doc):
        mijn.clear()
        rijen = home_omzetten(doc.get('lokaal') or {})
        for uid, (job, ok, tekst) in klaar.items():
            if (rijen.get(uid) or {}).get('hjob') == job:
                rijen[uid].update(hjob='', hok=ok, htext=tekst)
        for uid, r in rijen.items():
            d = per.get(uid)
            if r.get('home') and d and re.search(r'\b(pro|enterprise|education)\b', d['os'], re.I):   # inmiddels overgezet: gewoon beleid
                for k in ('home', 'hjob', 'hok', 'htext', 'last'):
                    r.pop(k, None)
                r.update(s='wacht', at=nu())
            elif comp and d and d['online'] and _home_aan_de_beurt(r):
                r.update(hjob='?', last=nu())   # eerst gedeeld vastleggen, dan pas starten
                mijn[uid] = r['name']
    W._doc_zetten(zet)
    gestart: dict = {}
    for uid, naam in mijn.items():
        try:
            gestart[uid] = {'hjob': _quickjob(uid, f'Windows-updates (Windows Home) - {naam}', comp, {'RebootHours': '24'})['uid']}
        except Exception as e:  # noqa: BLE001
            log.info('Windows Home bij %s: %s', naam, str(e)[:160])
            gestart[uid] = {'hjob': '', 'hok': False, 'htext': 'Datto: ' + str(e)[:200]}
        time.sleep(TUSSEN)
    if gestart:
        W._doc_zetten(lambda doc: [doc['lokaal'][u].update(x) for u, x in gestart.items() if u in (doc.get('lokaal') or {})])
        log.info('Windows Home: wekelijkse updates gestart bij %d computer(s)', len(gestart))
    return sum(1 for x in gestart.values() if x['hjob'])


def home_tekst(r: dict) -> str:
    """Uitleg bij een computer met Windows Home."""
    t = 'Windows Home: de app installeert de beveiligingsupdates elke week via Datto RMM.'
    if r.get('hjob'):
        return t + ' Is nu bezig.'
    if not r.get('last'):
        return t + ' De eerste keer begint zodra de computer online is.'
    dag = '-'.join(reversed(r['last'][:10].split('-')))
    return t + (f" Laatst op {dag}" + (f": {r['htext']}" if r.get('htext') else '.') if r.get('hok', True) else f" Op {dag} lukte het niet: {r.get('htext')} Morgen probeert de app het opnieuw.")


def sturen(staat, datto: list | None = None, keren: int = 12) -> None:
    """Op de achtergrond: opdrachten geven en een kwartier lang de uitslagen volgen."""
    from . import h_winupdates as W

    def loop():
        if not _BEZIG.acquire(blocking=False):
            return
        try:
            for _ in range(keren):
                _WEK.clear()
                lijst = (datto if datto is not None else W._JOB['datto']) or []
                nog = _ophalen() + _geven(lijst)
                nog += _home(lijst)
                if not nog and not _WEK.is_set():
                    break
                _WEK.wait(WACHT)   # nieuwe opdrachten tussendoor gaan meteen mee
        except Exception as e:  # noqa: BLE001
            log.warning('Updatebeheer via Datto: %s', str(e)[:200])
        finally:
            _BEZIG.release()
    if is_directie(staat):
        _WEK.set()
        threading.Thread(target=achtergrond_fn(loop), daemon=True, name='wulokaal').start()


def planner(staat) -> None:
    """Elke 20 minuten: computers die nog wachten alsnog instellen zodra ze online zijn (doet niets zonder directie-login)."""
    _PLANNER['staat'] = staat
    if _PLANNER.get('gestart'):
        return
    _PLANNER['gestart'] = True

    def loop():
        from . import h_winupdates as W
        while True:
            time.sleep(LOOP_SEC)
            st = _PLANNER['staat']
            try:
                from . import h_patchstand as PS
                PS.planner_stap(st)
            except Exception as e:  # noqa: BLE001
                log.info('Patchbeheer bijhouden, planner: %s', str(e)[:160])
            try:
                if is_directie(st) and any(r['s'] in ('wacht', 'bezig') or r.get('hjob') or _home_aan_de_beurt(r)
                                           for r in home_omzetten(W._doc(True).get('lokaal') or {}).values()):
                    sturen(st, W._datto())
            except Exception as e:  # noqa: BLE001
                log.info('Updatebeheer via Datto, planner: %s', str(e)[:160])
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='wuplanner').start()
