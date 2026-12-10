"""Windows-updates: zelf uitzoeken welke Windows 10-computers Windows 11 aankunnen, zonder dat iemand iets hoeft te doen.

Loopt na elke keer ophalen op de achtergrond (alleen met een directie-login; uit te zetten met wu.auto):
1. Computers in Datto RMM: het component 'Windows 11-upgrade' met Mode=controle. Dat leest alleen en verandert niets op de computer.
   Elke computer hooguit eens per 7 dagen (gedeeld bijgehouden, dus collega's starten niet dubbel).
2. Computers die alleen in Intune staan: staat de Eindpuntanalyse bij die klant uit, dan maakt de app hetzelfde profiel aan als de knop
   Start in het Intune-beheercentrum (Windows-statusbewaking, bereik Endpoint analytics, alle apparaten). Heeft de klant de bewaking zelf
   uitgeschakeld, dan blijft de app daar van af. De uitslag komt volgens Microsoft tot 24 uur na een herstart binnen.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, timedelta

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
PAD = 'https://graph.microsoft.com/beta/deviceManagement/deviceConfigurations'
NAAM = 'Justdata meting Windows-computers'
OPNIEUW = 7           # dagen
TUSSEN = 1.5          # seconden tussen twee opdrachten: Datto staat 100 schrijfacties per minuut toe
WACHT, KEREN = 45, 14   # uitslag ophalen: elke 45 s, ruim 10 minuten
_LOOP: dict = {'bezig': False, 'tekst': ''}


def stand() -> dict:
    return {'busy': _LOOP['bezig'], 'text': _LOOP['tekst']}


# ---------------------------------------------------------------- Intune
def _bewaking(configs: list) -> list[dict]:
    return [x for x in configs if 'windowshealthmonitoring' in str(x.get('@odata.type') or '').lower()]


def meting(configs, gemeten) -> str:
    """aan / uit / geweigerd (klant heeft het zelf uitgezet) / '' (niet te lezen)."""
    if isinstance(gemeten, dict) and gemeten:
        return 'aan'
    if not isinstance(configs, list):
        return ''
    b = [x for x in _bewaking(configs) if x.get('assignments')]
    if any(x.get('allowDeviceHealthMonitoring') == 'disabled' for x in b):
        return 'geweigerd'
    return 'aan' if any(x.get('allowDeviceHealthMonitoring') == 'enabled' and 'bootperformance' in str(x.get('configDeviceHealthMonitoringScope') or '').lower() for x in b) else 'uit'


def aanzetten(c: Ctx) -> str:
    """Meting aanzetten bij deze klant; geeft de stand terug. Leest eerst opnieuw, zodat er nooit iets dubbel komt."""
    from .h_intune import _probeer
    g = c.g
    configs = g.all(PAD + '?$expand=assignments')
    st = meting(configs, None)
    if st != 'uit':
        return st
    eigen = next((x for x in _bewaking(configs) if x.get('displayName') == NAAM), None)   # vorige keer niet afgemaakt

    def zet() -> None:
        p = eigen or g.post(PAD, {'@odata.type': '#microsoft.graph.windowsHealthMonitoringConfiguration', 'displayName': NAAM,
                                  'description': 'Gemaakt door Justdata beheer: laat Windows aan Intune melden of de computer Windows 11 aankan (Eindpuntanalyse).',
                                  'allowDeviceHealthMonitoring': 'enabled', 'configDeviceHealthMonitoringScope': 'bootPerformance'})
        try:
            g.post(f"{PAD}/{p['id']}/assign", {'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]})
        except ApiFout:
            if not eigen:   # niets half achterlaten
                g.delete(f"{PAD}/{p['id']}")
            raise
    _probeer(c, zet)
    return 'aan'


def _intune(staat, computers: list) -> None:
    from . import h_winupdates as W
    klanten = {d['tid'] for d in computers if d['iid'] and not d['check11'] and not d['uid']}
    al = W._doc(True).get('meting') or {}
    grens = (date.today() - timedelta(days=OPNIEUW)).isoformat()
    for tid in sorted(klanten):
        k = W._JOB['intune'].get(tid)
        if not k or k.get('meting') != 'uit' or (al.get(tid) or {}).get('at', '') > grens:
            continue
        _LOOP['tekst'] = f"Meting aanzetten in Intune: {k['name']}"
        r = {'at': date.today().isoformat(), 'error': ''}
        try:
            k['meting'] = aanzetten(W._open(staat, tid, k['name']))
            log.info('Windows 11-meting bij %s: %s', k['name'], k['meting'])
        except Exception as e:  # noqa: BLE001
            r['error'] = W._leesbaar(str(e))
            log.info('Windows 11-meting bij %s niet gelukt: %s', k['name'], str(e)[:250])
        W._doc_zetten(lambda doc, tid=tid, r=r: doc.setdefault('meting', {}).update({tid: r}))


# ---------------------------------------------------------------- Datto
def _ophalen(open_: dict) -> None:
    """Uitslagen van gestarte controles verwerken; wat klaar is gaat uit open_ ({uid: job})."""
    from . import h_win11 as W11
    from .h_omgevingen import _resultaat
    regels, nieuw = [], {}
    for uid, job in list(open_.items()):
        try:
            x = W11.uitkomst(_resultaat(job, uid))
        except Exception as e:  # noqa: BLE001
            log.info('Windows 11-controle ophalen: %s', str(e)[:120])
            continue
        if x:
            open_.pop(uid)
            regels.append({'id': uid, 'uid': uid})
            nieuw[uid] = x
        time.sleep(min(TUSSEN, .3))
    if regels:
        W11.onthoud(regels, nieuw)


def _datto(computers: list) -> None:
    from . import h_win11 as W11, h_winupdates as W
    from .h_omgevingen import _quickjob
    comp = W._component(W11.COMPONENT)
    if not comp:
        return
    vandaag, grens = date.today().isoformat(), (date.today() - timedelta(days=OPNIEUW)).isoformat()
    kan = {d['uid']: d for d in computers if d['check11']}
    doen: list = []
    open_: dict = {}

    def kies(doc):   # eerst vastleggen wie hem doet, dan pas starten
        al, klaar = doc.setdefault('w11auto', {}), doc.get('w11') or {}
        for uid in [u for u, x in al.items() if x.get('at', '') <= grens]:
            al.pop(uid)
        open_.update({u: x['job'] for u, x in al.items() if x.get('job') and u not in klaar})
        doen[:] = [u for u in kan if u not in al]
        al.update({u: {'at': vandaag} for u in doen})
    W._doc_zetten(kies)
    if open_:
        _ophalen(open_)
    jobs: dict = {}
    for i, uid in enumerate(doen):
        _LOOP['tekst'] = f'Windows 10-computers controleren via Datto: {i + 1} van {len(doen)}'
        try:
            jobs[uid] = _quickjob(uid, f"Windows 11-controle - {kan[uid]['name']}", comp, W11.variabelen({'kind': 'w11check'}))['uid']
        except Exception as e:  # noqa: BLE001
            log.info('Windows 11-controle van %s: %s', kan[uid]['name'], str(e)[:160])
            if getattr(e, 'status', 0) in (403, 429):   # niet doorgaan: Datto blokkeert anders het adres
                break
        time.sleep(TUSSEN)
    if doen:
        def zet(doc):
            al = doc.setdefault('w11auto', {})
            for uid in doen:
                if uid in jobs:
                    al[uid] = {'at': vandaag, 'job': jobs[uid]}
                else:
                    al.pop(uid, None)   # volgende keer opnieuw
        W._doc_zetten(zet)
        log.info('Windows 11-controle automatisch gestart op %d computer(s)', len(jobs))
    open_.update(jobs)
    for _ in range(KEREN):
        if not open_:
            break
        _LOOP['tekst'] = f'Wachten op de uitslag van {len(open_)} computer(s)'
        time.sleep(WACHT)
        _ophalen(open_)


def automatisch(staat) -> None:
    from . import h_winupdates as W
    if _LOOP['bezig'] or not is_directie(staat):
        return
    _LOOP.update(bezig=True, tekst='Windows 10-computers beoordelen')

    def loop():
        try:
            if W._doc(True).get('auto') is False:
                return
            pcs = [d for o in W._organisaties('')[0] for d in o['devices'] if d['w10'] and d['elig'] == 'onbekend' and not d['ltsc'] and not d['server'] and d['owner'] != 'personal']
            _datto(pcs)
            _intune(staat, pcs)
        except Exception as e:  # noqa: BLE001
            log.warning('Windows 11-meting: %s', str(e)[:200])
        finally:
            _LOOP.update(bezig=False, tekst='')
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='wumeting').start()


@api('wu.auto')
def wu_auto(c: Ctx, b: dict) -> dict:
    """{on}: automatisch controleren aan of uit, voor iedereen."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan dit.')
    from . import h_winupdates as W
    aan = bool(b.get('on'))
    W._doc_zetten(lambda doc: doc.update(auto=aan))
    if aan and W._JOB['eind']:
        automatisch(c.staat)
    return {'on': aan}
