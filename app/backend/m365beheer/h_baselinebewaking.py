"""Baseline-bewaking (v2.162 fase 3): dagelijkse back-up van de inrichting, wijzigingshistorie en afwijkingen.

- Eén keer per dag, na 01:00, doet de eerste app met Justdata-login die openstaat de nachtronde (geclaimd in gedeeld 'baselines-nacht', zodat
  maar één app het doet). Per klant met een baseline: meten (nieuwe afwijkingen = was in orde, nu niet), back-up van alle policies
  (h_baselinebeleid.lees_alles) en de tenantinstellingen die de regels lezen, verschillen met de vorige back-up, wie het wijzigde
  (auditlogboek van Entra en Intune) en een regel in de historie. Een nieuwe Global Administrator is altijd een ernstige gebeurtenis.
- Back-ups: SharePoint 'Justdata beheer/Baselines/backup/<tid>/<JJJJ-MM-DD>.bin' (versleuteld); de laatste 30 plus de eerste van elke maand
  (12 maanden). Historie: 'historie/<tid>.bin', laatste 500 gebeurtenissen.
- Afwijkingen geven GEEN tickets en worden NIET automatisch hersteld (keuze Justdata): ze staan in het overzicht, de historie en één
  samenvattende melding in de bel. Herstellen gaat met een klik (bl.uitrollen assigned, of een policy terugzetten uit een back-up).
NIET getest met een echte klant (vooral de auditlogboeken: velden targetResources/initiatedBy en Intune auditEvents/actor).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from . import h_baselinebeleid as BL
from . import h_baselinebestand as F
from . import h_baselines as H
from . import klussen
from .clients import ApiFout, Draden
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth

log = logging.getLogger('m365beheer')
NACHT = 'baselines-nacht'
UUR = 1                 # vanaf 01:00
ELKE = 15 * 60          # elke 15 minuten kijken
BEWAAR_DAGEN = 30
BEWAAR_MAANDEN = 12
MAX_HISTORIE = 500
INSTELLINGEN = {'sd': 'Security Defaults', 'authz': 'Autorisatiebeleid (gasten, apps, toestemming)', 'authm': 'Aanmeldmethoden',
                'ga': 'Global Administrators', 'dom': 'Domeinen', 'exo': 'Exchange en Defender', 'sp': 'SharePoint en OneDrive', 'mail': 'SPF, DKIM en DMARC'}
_PLANNER = {'staat': None, 'gestart': False}
_lk = threading.Lock()
_hist_lk = threading.Lock()


# ------------------------------------------------------------------------------------------------ gedeelde nachtstand
def _nacht(c: Ctx | None = None, vers: bool = False) -> dict:
    if c is not None:
        _zet_auth(c)
    if vers:
        w, _t = GEDEELD.lees_vers_tag(NACHT)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
    else:
        d = GEDEELD.lees_json(NACHT, 120)
    return d if isinstance(d, dict) else {}


def _nacht_wijzig(fn) -> dict | None:
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag(NACHT)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
        d.setdefault('results', {})
        if fn(d) is False:
            return None
        try:
            GEDEELD.schrijf_als(NACHT, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return d
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    return None


def overzicht_nacht(c: Ctx) -> dict:
    return (_nacht(c).get('results') or {})


# ------------------------------------------------------------------------------------------------ historie
def _hist_lees(tid: str) -> list[dict]:
    return F.lees(f'historie/{tid}.bin') or []


def gebeurtenissen(c: Ctx, tid: str, nieuw: list[dict]) -> None:
    """Gebeurtenissen vooraan in de historie van een klant (nieuwste eerst, max. MAX_HISTORIE)."""
    if not nieuw:
        return
    _zet_auth(c)
    with _hist_lk:
        oud = _hist_lees(tid)
        F.schrijf(f'historie/{tid}.bin', (nieuw + oud)[:MAX_HISTORIE])


def gebeurtenis(c: Ctx, tid: str, soort: str, tekst: str, details: list[str] | None = None, ernstig: bool = False, wie: str = '') -> None:
    gebeurtenissen(c, tid, [{'id': uuid.uuid4().hex[:10], 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'kind': soort,
                             'text': tekst, 'details': (details or [])[:60], 'serious': ernstig, 'who': wie}])


# ------------------------------------------------------------------------------------------------ back-up en verschillen
def _hash(x) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


_VLUCHTIG = {'modifiedDateTime', 'lastModifiedDateTime', 'version', 'deviceStatusOverview', 'settingCount', 'isAssigned'}


def _kern(obj: dict) -> str:
    return _hash({k: v for k, v in obj.items() if k not in _VLUCHTIG})


def _index(back: dict) -> dict:
    """{(soort, id): (naam, hash)} van de policies in een back-up."""
    uit = {}
    for soort, lijst in (back.get('policies') or {}).items():
        if isinstance(lijst, list):
            for o in lijst:
                if o.get('id'):
                    uit[(soort, o['id'])] = (BL.naam(soort, o), _kern(o))
    return uit


def _verschillen(oud: dict, nieuw: dict) -> list[dict]:
    a, b = _index(oud), _index(nieuw)
    uit = []
    for k in b.keys() - a.keys():
        uit.append({'kind': k[0], 'id': k[1], 'name': b[k][0], 'change': 'nieuw'})
    for k in a.keys() - b.keys():
        uit.append({'kind': k[0], 'id': k[1], 'name': a[k][0], 'change': 'verwijderd'})
    for k in a.keys() & b.keys():
        if a[k][1] != b[k][1]:
            uit.append({'kind': k[0], 'id': k[1], 'name': b[k][0], 'change': 'gewijzigd'})
    so, sn = oud.get('settings') or {}, nieuw.get('settings') or {}
    for k, titel in INSTELLINGEN.items():
        if k in so and k in sn and so[k] is not None and sn[k] is not None and _hash(so[k]) != _hash(sn[k]):
            uit.append({'kind': 'instelling', 'id': k, 'name': titel, 'change': 'gewijzigd'})
    return uit


def _nieuwe_ga(oud: dict, nieuw: dict) -> list[str]:
    a = {x.get('id') for x in (oud.get('settings') or {}).get('ga') or []}
    if not a:
        return []
    return [x.get('userPrincipalName') or x.get('displayName') or x.get('id') for x in (nieuw.get('settings') or {}).get('ga') or [] if x.get('id') not in a]


def _wie_wijzigde(k: Ctx, sinds: str, ids: set) -> dict[str, str]:
    """{object-id: wie} uit de auditlogboeken van Entra (voorwaardelijke toegang, rollen) en Intune; leeg als dat niet lukt."""
    uit: dict[str, str] = {}
    try:
        for a in k.g.all(f"/auditLogs/directoryAudits?$filter=activityDateTime ge {sinds}&$top=500")[:2000]:
            wie = ((a.get('initiatedBy') or {}).get('user') or {}).get('userPrincipalName') or ((a.get('initiatedBy') or {}).get('app') or {}).get('displayName') or ''
            for t in a.get('targetResources') or []:
                if t.get('id') in ids and wie:
                    uit.setdefault(t['id'], wie)
    except Exception as e:  # noqa: BLE001 - wie het deed is een extraatje
        log.info('Baseline-bewaking: auditlog Entra: %s', str(e)[:160])
    try:
        for a in k.g.all(f"{BL.DM}/auditEvents?$filter=activityDateTime ge {sinds}&$top=500")[:2000]:
            wie = (a.get('actor') or {}).get('userPrincipalName') or (a.get('actor') or {}).get('applicationDisplayName') or ''
            for t in a.get('resources') or []:
                if t.get('resourceId') in ids and wie:
                    uit.setdefault(t['resourceId'], wie)
    except Exception as e:  # noqa: BLE001
        log.info('Baseline-bewaking: auditlog Intune: %s', str(e)[:160])
    return uit


def _opruimen(tid: str, namen: list[str]) -> None:
    """De laatste BEWAAR_DAGEN back-ups plus de eerste van elke maand (BEWAAR_MAANDEN) houden."""
    datums = sorted(n[:-4] for n in namen if n.endswith('.bin'))
    houd = set(datums[-BEWAAR_DAGEN:])
    maanden: dict[str, str] = {}
    for d in datums:
        maanden.setdefault(d[:7], d)
    houd |= set(sorted(maanden.values())[-BEWAAR_MAANDEN:])
    for d in datums:
        if d not in houd:
            try:
                F.weg(f'backup/{tid}/{d}.bin')
            except Exception as e:  # noqa: BLE001
                log.info('Baseline-back-up opruimen: %s', e)


def _titel(key: str) -> str:
    r = H.R(key)
    return r['title'] if r else key


def klant_ronde(c: Ctx, tid: str, vorige: dict | None) -> dict:
    """Meten + back-up + verschillen + historie voor één klant. vorige = de vorige meting ({s: {...}}) uit de gedeelde metingen."""
    naam = H._naam(c, tid)
    k = H._ctx_klant(c, tid, naam)
    d = H._laad(c)
    sleutels = H._toegewezen_sleutels(c, d, tid)
    klussen.stap(k, 'Meten', 0.1)
    f, uit = H._meten(k, sleutels, set(INSTELLINGEN))
    stand = {s: v[0] for s, v in uit.items()}
    H._bewaar_meting(c, tid, naam, f, stand)
    oud = {r: H.LANG.get(s, 'onbekend') for r, s in ((vorige or {}).get('s') or {}).items()}
    acc = (d.get('geaccepteerd') or {}).get(tid) or {}
    nieuw_afw = sorted(r for r in sleutels if oud.get(r) == 'ok' and stand.get(r) == 'afwijking' and r not in acc)
    hersteld = sorted(r for r in sleutels if oud.get(r) == 'afwijking' and stand.get(r) == 'ok')
    klussen.stap(k, 'Back-up maken', 0.4)
    nu = datetime.now(timezone.utc)
    back = {'at': nu.isoformat(timespec='seconds'), 'name': naam, 'product': f['kan'].get('product') or '',
            'kan': {x: bool(f['kan'].get(x)) for x in ('p1', 'intune', 'mdo', 'exo', 'spo')},
            'policies': BL.lees_alles(k, f['kan']), 'settings': {x: f.get(x) for x in INSTELLINGEN}}
    vandaag = nu.astimezone().date().isoformat()
    namen = F.lijst(f'backup/{tid}')
    eerder = sorted(n[:-4] for n in namen if n.endswith('.bin') and n[:-4] < vandaag)
    F.schrijf(f'backup/{tid}/{vandaag}.bin', back)
    klussen.stap(k, 'Vergelijken met de vorige back-up', 0.8)
    wijz, ga = [], []
    if eerder:
        vorig = F.lees(f'backup/{tid}/{eerder[-1]}.bin') or {}
        wijz = _verschillen(vorig, back)
        ga = _nieuwe_ga(vorig, back)
        if wijz:
            sinds = (datetime.fromisoformat(vorig.get('at')) if vorig.get('at') else nu - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            wie = _wie_wijzigde(k, sinds, {w['id'] for w in wijz})
            for w in wijz:
                w['who'] = wie.get(w['id'], '')
    _opruimen(tid, namen + [f'{vandaag}.bin'])
    ev = []
    t = nu.isoformat(timespec='seconds')
    if ga:
        ev.append({'id': uuid.uuid4().hex[:10], 'at': t, 'kind': 'ga', 'serious': True, 'who': '',
                   'text': f"Nieuwe Global Administrator: {', '.join(ga)}", 'details': []})
    if nieuw_afw:
        ernst = [r for r in nieuw_afw if r in H.ERNSTIG]
        ev.append({'id': uuid.uuid4().hex[:10], 'at': t, 'kind': 'afwijking', 'serious': bool(ernst), 'who': '', 'keys': nieuw_afw,
                   'text': f"{len(nieuw_afw)} nieuwe afwijking(en) van de baseline", 'details': [_titel(r) + ': ' + uit[r][1] for r in nieuw_afw]})
    if hersteld:
        ev.append({'id': uuid.uuid4().hex[:10], 'at': t, 'kind': 'hersteld', 'serious': False, 'who': '', 'keys': hersteld,
                   'text': f"{len(hersteld)} afwijking(en) weer in orde", 'details': [_titel(r) for r in hersteld]})
    if wijz:
        soort = {**{s: v[3] for s, v in BL.SOORTEN.items()}, 'instelling': 'instelling'}
        ev.append({'id': uuid.uuid4().hex[:10], 'at': t, 'kind': 'wijziging', 'serious': False, 'who': '', 'changes': wijz[:80],
                   'text': f"{len(wijz)} wijziging(en) in de inrichting sinds de vorige back-up",
                   'details': [f"{soort.get(w['kind'], w['kind'])} '{w['name']}' {w['change']}{(' door ' + w['who']) if w.get('who') else ''}" for w in wijz[:60]]})
    gebeurtenissen(c, tid, ev)
    k.L(f"Baseline-bewaking {naam}: back-up gemaakt, {len(nieuw_afw)} nieuwe afwijking(en), {len(wijz)} wijziging(en).")
    return {'backup': vandaag, 'new': nieuw_afw, 'fixed': hersteld, 'changes': len(wijz), 'serious': bool(ga) or any(r in H.ERNSTIG for r in nieuw_afw),
            'ga': ga, 'at': t}


def _ronde(c: Ctx, tids: list[str]) -> dict:
    met = H._metingen(c)
    uit: dict = {}

    def een(tid):
        try:
            return tid, klant_ronde(c, tid, met.get(tid))
        except Exception as e:  # noqa: BLE001 - één klant mag de rest niet tegenhouden
            log.info('Baseline-bewaking %s: %s', H._naam(c, tid), str(e)[:200])
            return tid, {'error': str(e)[:200], 'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    with Draden(max_workers=3) as ex:
        for tid, r in ex.map(een, tids):
            uit[tid] = r
    return uit


def _bewaar(uit: dict) -> None:
    def zet(d):
        d['results'].update(uit)
        d['checked'] = datetime.now(timezone.utc).isoformat(timespec='seconds')   # laatste controle, ook als die met 'Nu' gestart is
    _nacht_wijzig(zet)


# ------------------------------------------------------------------------------------------------ planner
def start(staat) -> None:
    _PLANNER['staat'] = staat
    with _lk:
        if _PLANNER['gestart']:
            return
        _PLANNER['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='baseline-bewaking').start()


def _lus() -> None:
    time.sleep(120)
    while True:
        try:
            controleer()
        except Exception as e:  # noqa: BLE001
            log.info('Baseline-bewaking planner: %s', e)
        time.sleep(ELKE)


def controleer() -> int:
    from .clients import achtergrond
    from .rechten import is_justdata
    staat = _PLANNER['staat']
    if not staat or not is_justdata(staat):
        return 0
    nu = datetime.now()
    if nu.hour < UUR:
        return 0
    c = Ctx(staat, 'bl-nacht', '')
    vandaag = nu.date().isoformat()
    if _nacht(c, True).get('date') == vandaag:
        return 0
    claim = uuid.uuid4().hex[:10]

    def neem(d):
        if d.get('date') == vandaag:
            return False
        d.update({'date': vandaag, 'claim': claim, 'by': H._wie(c), 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'running': True})
    if not _nacht_wijzig(neem):
        return 0
    tids = sorted((H._laad(c).get('toewijzing') or {}).keys())
    log.info('Baseline-bewaking: nachtronde voor %s klant(en)', len(tids))
    with achtergrond():
        uit = _ronde(c, tids)

    def klaar(d):
        d['results'].update(uit)
        if d.get('claim') == claim:
            d['running'], d['done'] = False, datetime.now(timezone.utc).isoformat(timespec='seconds')
    _nacht_wijzig(klaar)
    return len(tids)


def melding() -> list[dict]:
    """Bel: één samenvatting van de laatste nachtronde (nieuwe afwijkingen, nieuwe Global Admins), 24 uur zichtbaar. Geen tickets."""
    d = GEDEELD.lees_json(NACHT, 300)
    if not isinstance(d, dict) or not d.get('done'):
        return []
    try:
        if datetime.now(timezone.utc) - datetime.fromisoformat(d['done']) > timedelta(hours=24):
            return []
    except ValueError:
        return []
    res = d.get('results') or {}
    nieuw = {t: r for t, r in res.items() if r.get('new') or r.get('ga')}
    if not nieuw:
        return []
    ernstig = [t for t, r in nieuw.items() if r.get('serious')]
    namen = [H._NAMEN.get(t) or t for t in (ernstig or list(nieuw))][:3]
    return [{'id': f"bl-nacht-{d.get('date')}", 'kind': 'baseline', 'go': 'baselines', 'urgent': bool(ernstig), 'at': d['done'],
             'title': f"Baselines: {len(nieuw)} klant(en) met nieuwe afwijkingen" + (f", {len(ernstig)} ernstig" if ernstig else ''),
             'text': ', '.join(namen) + (' en meer' if len(nieuw) > 3 else '') + ' · bekijk en herstel in Baselines'}]


# ------------------------------------------------------------------------------------------------ endpoints
@api('bl.nacht.status')
def bl_nacht_status(c: Ctx, b: dict) -> dict:
    d = _nacht(c)
    res = d.get('results') or {}
    return {'date': d.get('date') or '', 'by': d.get('by') or '', 'at': d.get('at') or '', 'done': d.get('done') or '', 'running': bool(d.get('running')),
            'checked': d.get('checked') or d.get('done') or '',
            'customers': len(res), 'errors': sum(1 for r in res.values() if r.get('error')),
            'withNew': sum(1 for r in res.values() if r.get('new') or r.get('ga')), 'hourFrom': UUR}


@api('bl.nacht.nu')
def bl_nacht_nu(c: Ctx, b: dict) -> dict:
    """Nu een back-up en controle doen (zelfde als de nachtronde) voor de gekozen klanten, standaard alle klanten met een baseline."""
    toe = H._laad(c).get('toewijzing') or {}
    tids = [str(x) for x in b.get('tids') or [] if x in toe] or sorted(toe)
    if not tids:
        raise ApiFout('Er zijn nog geen klanten met een baseline.')
    met = H._metingen(c)

    def een(sub: Ctx, tid: str) -> dict:
        r = klant_ronde(sub, tid, met.get(tid))
        _bewaar({tid: r})
        return {'tid': tid, 'n': f"{len(r['new'])} nieuwe afwijking(en), {r['changes']} wijziging(en)", 'serious': r['serious']}
    return klussen.start(c, 'Baselines: back-up en controle', tids, een, lambda t: H._naam(c, t), tegelijk=3)


@api('bl.historie')
def bl_historie(c: Ctx, b: dict) -> dict:
    tid = str(b.get('tid') or '')
    if not tid:
        raise ApiFout('Kies een klant.')
    _zet_auth(c)
    return {'tid': tid, 'name': H._naam(c, tid), 'events': _hist_lees(tid)}


@api('bl.backups')
def bl_backups(c: Ctx, b: dict) -> dict:
    tid = str(b.get('tid') or '')
    _zet_auth(c)
    return {'tid': tid, 'dates': sorted((n[:-4] for n in F.lijst(f'backup/{tid}') if n.endswith('.bin')), reverse=True)}


def _back(c: Ctx, tid: str, datum: str) -> dict:
    _zet_auth(c)
    try:
        date.fromisoformat(datum)
    except ValueError as e:
        raise ApiFout('Onbekende datum.') from e
    back = F.lees(f'backup/{tid}/{datum}.bin')
    if not back:
        raise ApiFout('Deze back-up bestaat niet (meer).')
    return back


@api('bl.backup')
def bl_backup(c: Ctx, b: dict) -> dict:
    """Inhoud van een back-up: alle policies per soort en de instellingen."""
    tid, datum = str(b.get('tid') or ''), str(b.get('date') or '')
    back = _back(c, tid, datum)
    items = []
    for soort, lijst in (back.get('policies') or {}).items():
        if isinstance(lijst, dict):
            items.append({'kind': soort, 'kindText': BL.SOORTEN.get(soort, (soort,))[0], 'id': '', 'name': '', 'error': lijst.get('_fout') or 'niet gelezen'})
            continue
        for o in lijst:
            items.append({'kind': soort, 'kindText': BL.SOORTEN[soort][0], 'id': o.get('id'), 'name': BL.naam(soort, o), 'state': o.get('state') or '',
                          'modified': o.get('modifiedDateTime') or o.get('lastModifiedDateTime') or ''})
    return {'tid': tid, 'date': datum, 'at': back.get('at'), 'product': back.get('product') or '', 'policies': items,
            'settings': [{'key': k, 'title': t, 'present': (back.get('settings') or {}).get(k) is not None} for k, t in INSTELLINGEN.items()]}


def _zoek(back: dict, soort: str, oid: str) -> dict:
    o = next((o for o in (back.get('policies') or {}).get(soort) or [] if isinstance(o, dict) and o.get('id') == oid), None)
    if not o:
        raise ApiFout('Dit onderdeel staat niet in deze back-up.')
    return o


@api('bl.backup.object')
def bl_backup_object(c: Ctx, b: dict) -> dict:
    """Eén policy uit een back-up naast de huidige stand (live): wat is er anders."""
    tid, soort, oid = str(b.get('tid') or ''), str(b.get('kind') or ''), str(b.get('id') or '')
    if soort not in BL.SOORTEN:
        raise ApiFout('Onbekende soort.')
    o = _zoek(_back(c, tid, str(b.get('date') or '')), soort, oid)
    k = H._ctx_klant(c, tid, H._naam(c, tid))
    nu = next((x for x in BL.lijst(k, soort) if x.get('id') == oid), None)
    if nu is None:
        nu = next((x for x in BL.lijst(k, soort) if BL.naam(soort, x) == BL.naam(soort, o)), None)
    nu_vol = BL._schoon(BL.vol(k, soort, nu)) if nu else None
    schoon = lambda x: BL._sorteer({k2: v for k2, v in x.items() if k2 not in _VLUCHTIG and k2 not in ('assignments',)})  # noqa: E731
    dif = BL.verschillen(schoon(o), schoon(nu_vol)) if nu_vol else []
    return {'name': BL.naam(soort, o), 'kindText': BL.SOORTEN[soort][0], 'backup': o, 'current': nu_vol, 'exists': nu_vol is not None,
            'same': bool(nu_vol) and not dif, 'diff': dif}


@api('bl.herstel')
def bl_herstel(c: Ctx, b: dict) -> dict:
    """Een policy terugzetten zoals in de back-up (bestaat hij niet meer, dan opnieuw aangemaakt). Voorwaardelijke toegang krijgt de status uit de
    back-up; staat die op 'Aan', dan eerst bevestigen in de interface."""
    tid, soort, oid = str(b.get('tid') or ''), str(b.get('kind') or ''), str(b.get('id') or '')
    if soort not in BL.SOORTEN:
        raise ApiFout('Onbekende soort.')
    datum = str(b.get('date') or '')
    o = _zoek(_back(c, tid, datum), soort, oid)
    k = H._ctx_klant(c, tid, H._naam(c, tid))
    tekst = BL.herstel(k, soort, o)
    H.vergeet_bevestigd(tid)
    titel = f"{BL.SOORTEN[soort][0]} '{BL.naam(soort, o)}'"
    k.L(f"{titel} teruggezet uit de back-up van {datum}: {tekst}.")
    try:
        gebeurtenis(c, tid, 'teruggezet', f"{titel} teruggezet uit de back-up van {datum}", [tekst], wie=H._wie(c))
    except Exception as e:  # noqa: BLE001
        log.info('Baseline-historie: %s', e)
    return {'text': tekst}


@api('bl.backup.export')
def bl_backup_export(c: Ctx, b: dict) -> dict:
    """Back-up als JSON in Downloads (voor een eigen archief of om naar te kijken)."""
    from pathlib import Path
    tid, datum = str(b.get('tid') or ''), str(b.get('date') or '')
    back = _back(c, tid, datum)
    naam = ''.join(ch for ch in H._naam(c, tid) if ch.isalnum() or ch in ' -_').strip().replace(' ', '-')[:60] or 'klant'
    map_ = Path.home() / 'Downloads'
    pad = (map_ if map_.is_dir() else Path.home()) / f'Baseline-backup-{naam}-{datum}.json'
    pad.write_text(json.dumps(back, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'path': str(pad)}


@api('bl.nacht.klanten')
def bl_nacht_klanten(c: Ctx, b: dict) -> dict:
    """Uitslag van de laatste controle per klant (voor het overzicht)."""
    res = overzicht_nacht(c)
    return {'results': [{'tid': t, 'name': H._naam(c, t), **{k: v for k, v in r.items() if k != 'ga'}, 'gaText': ', '.join(r.get('ga') or [])}
                        for t, r in sorted(res.items(), key=lambda x: H._naam(c, x[0]).lower())]}

