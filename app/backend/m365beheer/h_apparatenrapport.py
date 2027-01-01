"""Management > Apparaten: overzicht en PDF-rapportage van alle apparaten, per organisatie te filteren (ook als PDF voor de klant).

- Datto RMM (h_rmm, alle sites in één keer): beschermd met Datto AV/EDR (product met 'Datto' en actief), ander/geen antivirus, en
  patchstatus via de Datto-updatepolicy (FullyPatched = gepatcht; ApprovedPending/InstallError/RebootRequired = achter;
  NoPolicy = geen updatepolicy; NoData = onbekend). Alleen werkplekken en servers (geen netwerkapparaten of printers).
- Intune (per klant via GDAP, h_compliance._apparaten): compliant / niet compliant / overig, en up-to-date (nieuwste patchniveau in de
  tenant) / updates achter / niet meer ondersteund. Ophalen als achtergrondklus, 4 klanten tegelijk.
- Organisatie = Autotask-bedrijf (Datto-site en tenant gekoppeld via de klantkoppeling), anders de site- of tenantnaam.
Alles alleen in het geheugen (15 minuten). Alleen voor de directie (poortwachter 'mg.').
"""
from __future__ import annotations

import logging
import re
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api

log = logging.getLogger('m365beheer')
_JOB: dict = {'bezig': False, 'start': 0.0, 'eind': 0.0, 'totaal': 0, 'klaar': 0, 'datto': None, 'dattoFout': '', 'intune': {}, 'fouten': {}}
_lock = threading.Lock()
VERS = 900

AV_TEKST = {'datto': 'Beschermd (Datto AV/EDR)', 'verouderd': 'Datto AV/EDR, niet actueel', 'ander': 'Ander antivirus', 'geen': 'Niet beschermd'}
PATCH_TEKST = {'ok': 'Volledig gepatcht', 'achter': 'Updates achter', 'geen': 'Geen updatepolicy', 'onbekend': 'Onbekend'}
COMP_TEKST = {'ok': 'Compliant', 'nee': 'Niet compliant', 'overig': 'Overig'}
UPD_TEKST = {'ok': 'Up-to-date', 'behind': 'Updates achter', 'unsupported': 'Niet meer ondersteund', 'unknown': 'Onbekend'}


def _av(d: dict) -> str:
    prod, st = str(d.get('av') or '').lower(), str(d.get('avStatus') or '').lower()
    actief = st.startswith('running') or st in ('', 'unknown') and bool(prod)
    if 'datto' in prod or 'edr' in prod or 'infocyte' in prod:
        if 'notuptodate' in st.replace(' ', ''):
            return 'verouderd'
        return 'datto' if actief and 'notrunning' not in st.replace(' ', '') else 'geen'
    if prod and actief and 'notrunning' not in st.replace(' ', '') and 'notdetected' not in st.replace(' ', ''):
        return 'ander'
    return 'geen'


def _patch(d: dict) -> str:
    p = str(d.get('patch') or '').lower().replace(' ', '')
    if p in ('fullypatched', 'uptodate'):
        return 'ok'
    if p in ('nopolicy',):
        return 'geen'
    if p in ('approvedpending', 'installerror', 'rebootrequired', 'notapproved'):
        return 'achter'
    return 'onbekend'


def _telt(d: dict) -> bool:
    t, os_ = str(d.get('type') or '').lower(), str(d.get('os') or '').lower()
    if re.search(r'network|printer|esx|vmware|switch|router|firewall|snmp', t):
        return False
    return bool(os_) or re.search(r'desktop|laptop|server|workstation', t) is not None


def _datto() -> list[dict]:
    from . import h_rmm as R
    if not R._sleutels():
        raise ApiFout('Datto RMM is niet gekoppeld.')
    uit = []
    for d in R._apparaten(True):
        if not _telt(d):
            continue
        b = None
        try:
            b = R._bedrijf(d['siteUid'], d['site'])
        except Exception:  # noqa: BLE001
            b = None
        uit.append({'name': d['name'], 'site': d['site'], 'user': d['user'], 'os': d['os'], 'online': d['online'], 'last': R._laatst(d['lastSeen']),
                    'avProduct': d['av'], 'avStatus': d['avStatus'], 'patchStatus': d['patch'], 'av': _av(d), 'patchState': _patch(d),
                    'org': f"c{b['id']}" if b else f"s{d['siteUid']}", 'orgName': (b or {}).get('name') or d['site'], 'reboot': d.get('reboot')})
    return uit


def _intune_klant(staat, k: dict) -> dict:
    from .context import Ctx as _Ctx
    from .h_automatisering import _klant_openen
    from .h_compliance import _apparaten
    t = _klant_openen(staat, k['id'], k['name'])
    cx = _Ctx(staat, 'mg.apparaten', t.id)
    r = _apparaten(cx)
    if not r.get('intune'):
        raise ApiFout('Intune niet beschikbaar: ' + (r.get('intuneError') or 'geen licentie of geen rechten')[:150])
    uit = []
    for d in r['devices']:
        if not d.get('intune'):
            continue
        comp = str(d.get('comp') or '').lower()
        uit.append({'name': d['name'], 'user': d.get('user') or '', 'os': f"{d.get('os', '')} {d.get('osv', '')}".strip(), 'release': d.get('release') or '',
                    'last': str(d.get('last') or '')[:10], 'comp': 'ok' if comp == 'compliant' else 'nee' if comp in ('noncompliant', 'error', 'conflict') else 'overig',
                    'compRaw': d.get('comp') or '', 'upd': d.get('status') or 'unknown', 'reason': d.get('reason') or '', 'bitlocker': d.get('bitlocker') or ''})
    return {'devices': uit}


def _org_van_tenant(tid: str, naam: str) -> tuple[str, str]:
    try:
        from . import h_autotask as A
        kl = A._klanten().get(tid)
        if kl and kl.get('companyId') is not None:
            return f"c{kl['companyId']}", kl.get('name') or naam
    except Exception:  # noqa: BLE001
        pass
    return f"t{tid}", naam


@api('mg.apparaten.start')
def mg_apparaten_start(c: Ctx, b: dict) -> dict:
    """{customers: [{id, name}], intune: bool}: Datto en (optioneel) Intune op de achtergrond ophalen."""
    from .h_backup import _zet_auth
    _zet_auth(c)
    klanten = [k for k in (b.get('customers') or []) if k.get('id') and k.get('access', True)] if b.get('intune', True) else []
    with _lock:
        if _JOB['bezig']:
            return _status()
        _JOB.update(bezig=True, start=time.time(), eind=0.0, totaal=len(klanten), klaar=0, datto=None, dattoFout='', intune={}, fouten={})
    staat = c.staat

    def datto():
        try:
            _JOB['datto'] = _datto()
        except Exception as e:  # noqa: BLE001
            _JOB['dattoFout'] = str(e)[:200]
            _JOB['datto'] = []

    def een(k):
        try:
            r = _intune_klant(staat, k)
            org, naam = _org_van_tenant(k['id'], k['name'])
            _JOB['intune'][k['id']] = {'name': k['name'], 'org': org, 'orgName': naam, **r}
        except Exception as e:  # noqa: BLE001
            _JOB['fouten'][k['name']] = str(e)[:160]
        finally:
            _JOB['klaar'] += 1

    def alles():
        try:
            with ThreadPoolExecutor(max_workers=5, thread_name_prefix='mgapp') as ex:
                f = ex.submit(achtergrond_fn(datto))
                list(ex.map(achtergrond_fn(een), klanten))
                f.result()
        finally:
            _JOB['bezig'] = False
            _JOB['eind'] = time.time()
            log.info('Apparatenoverzicht: Datto %d, Intune %d klant(en), %d fout(en)', len(_JOB['datto'] or []), len(_JOB['intune']), len(_JOB['fouten']))
    threading.Thread(target=alles, daemon=True, name='mg-apparaten').start()
    return _status()


def _tel(lijst: list, veld: str, sleutels) -> dict:
    return {s: sum(1 for d in lijst if d[veld] == s) for s in sleutels}


def samenvatting() -> dict:
    """Per organisatie (en totaal): Datto- en Intune-cijfers, plus de apparaten met een probleem."""
    orgs: dict[str, dict] = {}
    for d in _JOB['datto'] or []:
        o = orgs.setdefault(d['org'], {'key': d['org'], 'name': d['orgName'], 'datto': [], 'intune': []})
        o['datto'].append(d)
    for t in _JOB['intune'].values():
        o = orgs.setdefault(t['org'], {'key': t['org'], 'name': t['orgName'], 'datto': [], 'intune': []})
        o['intune'] += t['devices']
    uit = []
    alle_d, alle_i = [], []
    for o in orgs.values():
        alle_d += o['datto']
        alle_i += o['intune']
        uit.append(_cijfers(o))
    uit.sort(key=lambda o: o['name'].lower())
    totaal = _cijfers({'key': '', 'name': 'Alle organisaties', 'datto': alle_d, 'intune': alle_i})
    return {'orgs': uit, 'total': totaal}


def _cijfers(o: dict) -> dict:
    d, i = o['datto'], o['intune']
    av = _tel(d, 'av', AV_TEKST)
    pa = _tel(d, 'patchState', PATCH_TEKST)
    co = _tel(i, 'comp', COMP_TEKST)
    up = _tel(i, 'upd', UPD_TEKST)
    pct = lambda a, n: round(a * 100 / n) if n else None  # noqa: E731
    return {'key': o['key'], 'name': o['name'],
            'datto': {'total': len(d), 'av': av, 'patch': pa, 'protectedPct': pct(av['datto'], len(d)), 'patchedPct': pct(pa['ok'], len(d)),
                      'devices': sorted(d, key=lambda x: (x['av'] == 'datto' and x['patchState'] == 'ok', x['name'].lower()))},
            'intune': {'total': len(i), 'comp': co, 'upd': up, 'compliantPct': pct(co['ok'], len(i)), 'upToDatePct': pct(up['ok'], len(i)),
                       'devices': sorted(i, key=lambda x: (x['comp'] == 'ok' and x['upd'] == 'ok', x['name'].lower()))}}


def _status() -> dict:
    return {'busy': _JOB['bezig'], 'total': _JOB['totaal'], 'done': _JOB['klaar'], 'dattoError': _JOB['dattoFout'], 'errors': _JOB['fouten'],
            'at': datetime.fromtimestamp(_JOB['eind']).strftime('%d-%m-%Y %H:%M') if _JOB['eind'] else '', 'ready': bool(_JOB['eind']) and not _JOB['bezig']}


@api('mg.apparaten.status')
def mg_apparaten_status(c: Ctx, b: dict) -> dict:
    s = _status()
    if _JOB['datto'] is not None or _JOB['intune']:
        sv = samenvatting()
        # in de lijst geen apparaten per organisatie meesturen (alleen bij het kiezen van een organisatie)
        kies = b.get('org')
        s['orgs'] = [{**o, 'datto': {k: v for k, v in o['datto'].items() if k != 'devices'}, 'intune': {k: v for k, v in o['intune'].items() if k != 'devices'}}
                     for o in sv['orgs']]
        s['totalStats'] = sv['total'] if not kies else None
        if kies:
            s['org'] = next((o for o in sv['orgs'] if o['key'] == kies), None)
        else:
            s['org'] = {**sv['total'], 'datto': {k: v for k, v in sv['total']['datto'].items() if k != 'devices'},
                        'intune': {k: v for k, v in sv['total']['intune'].items() if k != 'devices'}}
    s['stale'] = bool(_JOB['eind']) and time.time() - _JOB['eind'] > VERS
    return s


@api('mg.apparaten.pdf')
def mg_apparaten_pdf(c: Ctx, b: dict) -> dict:
    """{org?: key (leeg = alle organisaties), datto: bool, intune: bool, devices: bool}: PDF in Downloads en openen."""
    from pathlib import Path
    from .h_rapport import _openen
    from .h_apparatenrapport_pdf import maak_pdf
    if _JOB['bezig'] or not _JOB['eind']:
        raise ApiFout('Haal eerst het overzicht op (of wacht tot het klaar is).')
    sv = samenvatting()
    org = next((o for o in sv['orgs'] if o['key'] == b.get('org')), None) if b.get('org') else None
    if b.get('org') and not org:   # nooit stilzwijgend het rapport van alle klanten samen
        raise ApiFout('Deze klant staat niet (meer) in het overzicht. Kies de klant opnieuw.')
    data = org or sv['total']
    per_org = [] if org else sv['orgs']
    if not (b.get('datto', True) or b.get('intune', True)):
        raise ApiFout('Kies Datto, Intune of allebei.')
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    naam = re.sub(r'[^\w\- ]', '', data['name']).strip().replace(' ', '-') or 'Alle'
    pad = map_ / f'Apparatenrapportage-{naam}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = pad.with_name(f'Apparatenrapportage-{naam}-{datetime.now():%Y-%m-%d}-{n}.pdf')
        n += 1
    pad.write_bytes(maak_pdf(data, per_org, bool(b.get('datto', True)), bool(b.get('intune', True)), bool(b.get('devices', True)),
                             datetime.fromtimestamp(_JOB['eind'])))
    c.L(f'Apparatenrapportage opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
