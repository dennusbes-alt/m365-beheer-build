"""Klantomgevingen en Datto RMM-jobs vanuit een ticket.

- Per klant (Autotask-bedrijf), gedeeld 'klant-omgevingen': servergebruikers (domeincontroller = Datto-apparaat, AD-domein,
  standaard voorbeeldgebruiker) en computerinstallatie (lijst Datto-componenten die na elkaar op een gekozen apparaat draaien,
  bijv. Coligo, Office en een printerscript). Instellen alleen in Instellingen (directie).
- Algemeen (gedeeld 'rmm-componenten'): het Datto-component 'AD-gebruiker kopieren' (script in Scripts/Datto/), dat de app
  met variabelen start op de domeincontroller: TemplateUser, FirstName, LastName, SamAccountName, Password, UpnSuffix,
  DisplayName, ChangeAtLogon. Het wachtwoord gaat als variabele mee: Datto toont jobvariabelen in de jobgeschiedenis, daarom
  altijd 'wachtwoord wijzigen bij eerste aanmelding' en een tijdelijk wachtwoord.
- Datto RMM API: GET /api/v2/account/components, PUT /api/v2/device/{uid}/quickjob {jobName, jobComponent{componentUid, variables}},
  GET /api/v2/job/{uid}, GET /api/v2/job/{uid}/results/{deviceUid} (+ /stdout, /stderr).
NIET getest met een echte Datto-omgeving: controleer bij de eerste job de vorm van de resultaten (logboek 'Datto-job').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
from .rechten import eis_beheerder

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
class _Jobs(dict):
    """jobUid -> {device, ticketId, wat, door, notitie, t0}. D4: een job met ticket volgt de app zelf op de achtergrond tot hij klaar is,
    zodat de uitkomst ook op het ticket komt als het statusvenster dicht is (zolang de app openstaat, tot 4 uur)."""

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if isinstance(v, dict) and v.get('ticketId'):
            v.setdefault('t0', time.time())
            _volg()


_JOBS: dict[str, dict] = _Jobs()
_VOLG_LOCK = threading.Lock()
_volger: dict = {'draad': None}
VOLG_SEC, VOLG_MAX = 45, 4 * 3600
_CACHE: dict = {}


# ---------------------------------------------------------------- gedeelde instellingen
def omgevingen(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('klant-omgevingen', 0 if vers else 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def componenten_inst(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('rmm-componenten', 0 if vers else 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def auto_servers() -> dict:
    """Domeincontrollers automatisch uit Datto RMM (10 min onthouden): per site de server met 'DC' in de naam; heeft een klant maar
    één server, dan is dat de domeincontroller (alles-in-één). Bedrijf = Autotask-koppeling van de site (anders op naam).
    Domein: het Datto-veld 'domain' als dat een volledige naam is; anders leeg = het script bepaalt het op de DC zelf (Get-ADDomain)."""
    item = _CACHE.get('auto')
    if item and time.time() - item[0] < 600:
        return item[1]
    from . import h_rmm as R
    uit: dict = {}
    try:
        if R._sleutels() is None:
            return {}
        per_site: dict = {}
        for d in R._apparaten():
            if re.search(r'server', f"{d.get('type') or ''} {d.get('os') or ''}", re.I):
                per_site.setdefault(d.get('siteUid') or d.get('site'), []).append(d)
        for su, lijst in per_site.items():
            dcs = sorted([d for d in lijst if re.search(r'dc', d.get('name') or '', re.I)], key=lambda d: (not d.get('online'), d.get('name') or ''))
            kies = dcs[0] if dcs else (lijst[0] if len(lijst) == 1 else None)
            if not kies:
                continue
            bd = R._bedrijf(kies.get('siteUid') or '', kies.get('site') or '')
            if not bd:
                continue
            dom = str(kies.get('domain') or '').strip().lower()
            uit[str(bd['id'])] = {'deviceUid': kies['uid'], 'deviceName': kies['name'], 'domain': dom if '.' in dom else '', 'template': '', 'auto': True,
                                  'reason': 'server met DC in de naam' if dcs else 'enige server van de klant (alles-in-één)'}
        log.info('Domeincontrollers automatisch herkend: %d klant(en)', len(uit))
    except Exception as e:  # noqa: BLE001
        log.info('Domeincontrollers herkennen: %s', e)
    _CACHE['auto'] = (time.time(), uit)
    return uit


def voor_bedrijf(company) -> dict:
    """Instellingen van de klant; zonder handmatig ingestelde domeincontroller de automatisch herkende uit Datto RMM."""
    o = dict(omgevingen().get(str(company)) or {})
    if not (o.get('server') or {}).get('deviceUid'):
        a = auto_servers().get(str(company))
        if a:
            o['server'] = a
    return o


@api('omg.lijst')
def omg_lijst(c: Ctx, b: dict) -> dict:
    """Licht: welke bedrijven hebben servergebruikers en/of computerinstallatie (voor de knoppen bij een ticket)."""
    _zet_auth(c)
    _ad = ad_component()
    o = {k: dict(v) for k, v in omgevingen().items()}
    for k, a in auto_servers().items():   # automatisch herkende domeincontrollers (handmatige instelling gaat voor)
        if not (o.get(k, {}).get('server') or {}).get('deviceUid'):
            o.setdefault(k, {})['server'] = a
    return {'server': [k for k, v in o.items() if (v.get('server') or {}).get('deviceUid')],
            'detail': {k: {'domain': (v.get('server') or {}).get('domain', ''), 'template': (v.get('server') or {}).get('template', ''),
                           'dc': (v.get('server') or {}).get('deviceName', ''), 'sync': bool((v.get('server') or {}).get('sync')),
                           'auto': bool((v.get('server') or {}).get('auto')), 'reason': (v.get('server') or {}).get('reason', ''),
                           'install': [x['name'] for x in (v.get('install') or {}).get('components') or [] if x.get('uid') != _ad],
                           'installLabel': (v.get('install') or {}).get('label') or 'Computerinstallatie'} for k, v in o.items()},
            'install': [k for k, v in o.items() if [x for x in (v.get('install') or {}).get('components') or [] if x.get('uid') != _ad]],
            'adComponent': bool(ad_component())}


@api('omg.instellingen')
def omg_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    return {'customers': omgevingen(True), 'components': componenten_inst(True)}


@api('omg.opslaan')
def omg_opslaan(c: Ctx, b: dict) -> dict:
    """{companyId, name, server?: {deviceUid, deviceName, domain, template}, install?: {components: [{uid, name}]}} of {remove: true}."""
    _zet_auth(c)
    eis_beheerder(c)
    cid = str(int(b['companyId']))

    def zet(d: dict) -> dict:
        if b.get('remove'):
            d.pop(cid, None)
        else:
            x = d.get(cid) or {}
            x['name'] = str(b.get('name') or x.get('name') or '')[:120]
            if 'server' in b:
                s = b.get('server') or {}
                dom = str(s.get('domain') or '').strip().lower()
                if s.get('deviceUid') and dom and not re.fullmatch(r'[a-z0-9-]+(\.[a-z0-9-]+)+', dom):
                    raise ApiFout('Dit is geen volledig AD-domein. Vul het in als klant.local, of laat het leeg: dan bepaalt de server het zelf.')
                x['server'] = {'deviceUid': str(s.get('deviceUid') or ''), 'deviceName': str(s.get('deviceName') or '')[:100], 'domain': dom,
                               'template': str(s.get('template') or '').strip()[:64], 'sync': bool(s.get('sync'))} if s.get('deviceUid') else {}
            if 'install' in b:
                comps = [{'uid': str(k['uid']), 'name': str(k.get('name') or '')[:120]} for k in ((b.get('install') or {}).get('components') or []) if k.get('uid')]
                x['install'] = {'components': comps, 'label': str((b.get('install') or {}).get('label') or 'Computerinstallatie')[:60]} if comps else {}
            d[cid] = x
        return d
    with _lock:
        d = wijzig_vers('klant-omgevingen', zet, g=GEDEELD)
    c.L('Klantomgeving opgeslagen.')
    return {'customers': d}


@api('omg.componenten.set')
def omg_componenten_set(c: Ctx, b: dict) -> dict:
    """{adKopie: {uid, name}}: het Datto-component voor 'AD-gebruiker kopieren'."""
    _zet_auth(c)
    eis_beheerder(c)
    k = b.get('adKopie') or {}
    w = {'uid': str(k['uid']), 'name': str(k.get('name') or '')} if k.get('uid') else None

    def zet(d: dict) -> dict:
        d['adKopie'] = w
        return d
    d = wijzig_vers('rmm-componenten', zet, g=GEDEELD)
    c.L('Datto-componenten opgeslagen.')
    return {'components': d}


@api('rmm.componenten')
def rmm_componenten(c: Ctx, b: dict) -> dict:
    """Alle componenten uit de Datto-ComStore van het account (naam, uid, variabelen)."""
    from . import h_rmm as R
    _zet_auth(c)
    eis_beheerder(c)
    item = _CACHE.get('comp')
    if item and time.time() - item[0] < 300 and not b.get('fresh'):
        return item[1]
    ruw = R._alles('/api/v2/account/components', 'components', 20)
    if ruw:
        R._log_velden('component', ruw[0])
    uit = {'components': sorted([{'uid': x.get('uid') or x.get('componentUid') or '', 'name': x.get('name') or '', 'description': (x.get('description') or '')[:200],
                                  'variables': [v.get('name') for v in (x.get('variables') or []) if v.get('name')]} for x in ruw], key=lambda x: x['name'].lower())}
    _CACHE['comp'] = (time.time(), uit)
    return uit


@api('rmm.siteapparaten')
def rmm_siteapparaten(c: Ctx, b: dict) -> dict:
    """Apparaten van een bedrijf (Datto-site gekoppeld aan het Autotask-bedrijf, anders op naam), voor het kiezen van de DC of een pc."""
    from . import h_rmm as R
    _zet_auth(c)
    company, naam = b.get('companyId'), str(b.get('companyName') or '')
    if not R._sleutels():
        return {'configured': False, 'devices': []}
    lijst = R._apparaten(bool(b.get('fresh')))
    # Alleen de sites van dit bedrijf zoeken: de koppeling in Datto, anders de naam. Geen Autotask-aanvragen (was 26 s: per Datto-klant een).
    sites = {s_['uid']: s_ for s_ in R._sites().values() if s_.get('uid')}
    cid = None if company in (None, '') else int(company)
    nr = lambda s_: s_.get('autotaskCompanyId', s_.get('psaCompanyId'))  # noqa: E731
    mijn = {u for u, s_ in sites.items() if cid is not None and nr(s_) not in (None, '') and int(nr(s_)) == cid}
    gekoppeld = [d for d in lijst if d['siteUid'] in mijn]
    if not gekoppeld and naam:   # geen koppeling in Datto: op naam (ook bij een andere schrijfwijze, zie h_rmm.zelfde_naam)
        namen = {d['site'] for d in lijst if nr(sites.get(d['siteUid']) or {}) in (None, '')}
        goed = {n for n in namen if R.zelfde_naam(naam, n)}
        gekoppeld = [d for d in lijst if d['site'] in goed]
    gekoppeld.sort(key=lambda d: (not re.search(r'server', str(d.get('type') or '') + str(d.get('os') or ''), re.I) if b.get('servers') else False,
                                  not d['online'], d['name'].lower()))
    return {'devices': [{k: d.get(k) for k in ('uid', 'name', 'site', 'siteUid', 'os', 'online', 'user', 'ip', 'extIp', 'av', 'avStatus', 'patch', 'reboot', 'description', 'domain', 'portal')}
                        | {'type': d.get('type') or '', 'lastSeen': R._laatst(d['lastSeen'])} for d in gekoppeld[:2000]]}


# ---------------------------------------------------------------- jobs
def _quickjob(device_uid: str, naam: str, comp_uid: str, variabelen: dict) -> dict:
    from . import h_rmm as R
    body = {'jobName': naam[:120], 'jobComponent': {'componentUid': comp_uid, 'variables': [{'name': k, 'value': str(v)} for k, v in variabelen.items()]}}
    r = R._req('PUT', f'/api/v2/device/{device_uid}/quickjob', json=body)
    job = r.get('job') if isinstance(r, dict) else None
    job = job or r
    uid = (job or {}).get('uid') or (job or {}).get('jobUid')
    if not uid:
        log.info('Datto-job antwoord zonder uid: %s', str(r)[:300])
        raise ApiFout('Datto RMM heeft de job niet gestart (geen job-id terug).')
    log.info('Datto-job gestart: %s op %s (%s)', naam, device_uid, uid)
    return {'uid': uid, 'name': naam}


MAX_PC, MAX_COMP, MAX_JOBS = 100, 10, 200   # per keer starten


def reeks(taken: list, start, naam) -> tuple[list, list[str]]:
    """Veel opdrachten een voor een bij Datto RMM starten: start(taak) -> uitkomst, naam(taak) voor de foutregel. Een fout houdt de rest niet tegen,
    behalve als Datto niets meer toelaat (403/429) of drie keer achter elkaar niet te bereiken is: dan stoppen en zeggen hoeveel er niet gestart zijn."""
    from .h_rmm import WEG
    uit, fouten, weg = [], [], 0
    for i, t in enumerate(taken):
        try:
            uit.append(start(t))
            weg = 0
        except ApiFout as e:
            if not i and 'ComStore' in str(e):   # het component bestaat niet: dat geldt voor allemaal
                raise
            fouten.append(f'{naam(t)}: {str(e)[:150]}')
            weg = weg + 1 if e.status == WEG else 0
            if e.status in (403, 429) or weg >= 3:
                over = len(taken) - i - 1
                if over:
                    fouten.append(f"gestopt, {over} opdracht(en) niet gestart: Datto RMM {'is niet bereikbaar' if weg else 'laat nu niets meer toe'}. Probeer die over een paar minuten opnieuw")
                break
    return uit, fouten


def _niet_te_veel(n: int) -> None:
    if n > MAX_PC:
        raise ApiFout(f'Kies hooguit {MAX_PC} computers per keer (nu {n}). Er is nog niets gestart.')


def _notitie(ticket_id, titel: str, tekst: str) -> None:
    from . import h_autotask as A
    try:
        A._notitie(A._at(), int(ticket_id), titel, tekst, A._instellingen())
    except ApiFout as e:
        log.info('Notitie bij Datto-job: %s', e)


def _comp_uid(sleutel: str, patroon: str, vers: bool = False) -> str:
    """uid van een component op naam: gevonden = 10 min onthouden, niet gevonden maar 30 s (net aangemaakt in de ComStore moet snel werken).
    vers: de lijst opnieuw bij Datto ophalen (voor een actie die anders zou weigeren)."""
    item = _CACHE.get(sleutel)
    if item and not (vers and not item[1]) and time.time() - item[0] < (600 if item[1] else 30):
        return item[1]
    uid = ''
    try:
        uid = next((x['uid'] for x in _componentenlijst(vers) if re.search(patroon, x['name'], re.I)), '')
    except Exception as e:  # noqa: BLE001
        log.info('Datto-component zoeken (%s): %s', sleutel, e)
    _CACHE[sleutel] = (time.time(), uid)
    return uid


def ad_component(vers: bool = False) -> str:
    """uid van het component 'AD-gebruiker kopieren': gekozen in Instellingen, anders automatisch op naam in de ComStore."""
    comp = (componenten_inst().get('adKopie') or {}).get('uid')
    if comp:
        return comp
    return _comp_uid('adcomp', r'ad[- ]?gebruiker\s*kopi', vers)


@api('omg.servergebruiker')
def omg_servergebruiker(c: Ctx, b: dict) -> dict:
    """{companyId, ticketId?, ticketNumber?, template, firstName, lastName, sam, password, displayName?}: AD-gebruiker als kopie maken op de DC."""
    from . import h_autotask as A
    _zet_auth(c)
    o = voor_bedrijf(b.get('companyId'))
    s = o.get('server') or {}
    if not s.get('deviceUid'):
        raise ApiFout('Voor deze klant is geen domeincontroller ingesteld (Instellingen > Datto RMM > Klantomgevingen).')
    comp = ad_component() or ad_component(vers=True)
    if not comp:
        raise ApiFout("Het Datto-component 'AD-gebruiker kopieren' staat nog niet in de Datto ComStore. Maak het eenmalig aan met het script "
                      "AD-gebruiker-kopieren.ps1 (of kies het bij Instellingen > Datto RMM).")
    voor, achter = str(b.get('firstName') or '').strip(), str(b.get('lastName') or '').strip()
    sam = str(b.get('sam') or '').strip()
    tpl = str(b.get('template') or s.get('template') or '').strip()
    pw = str(b.get('password') or '')
    if not voor or not achter:
        raise ApiFout('Vul voornaam en achternaam in.')
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,20}', sam):
        raise ApiFout('De gebruikersnaam (sAMAccountName) mag maximaal 20 tekens zijn: letters, cijfers, punt, streepje of liggend streepje.')
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', tpl):
        raise ApiFout('Vul de voorbeeldgebruiker in (de gebruiker waarvan een kopie wordt gemaakt).')
    if len(pw) < 10:
        raise ApiFout('Het tijdelijke wachtwoord moet minimaal 10 tekens zijn.')
    weergave = str(b.get('displayName') or f'{voor} {achter}').strip()
    wie = ''
    try:
        wie = A._ik(A._at())['name']
    except ApiFout:
        pass
    job = _quickjob(s['deviceUid'], f"Servergebruiker {sam} (kopie van {tpl})" + (f" - {b.get('ticketNumber')}" if b.get('ticketNumber') else ''), comp,
                    {'TemplateUser': tpl, 'FirstName': voor, 'LastName': achter, 'SamAccountName': sam, 'Password': pw, 'UpnSuffix': s.get('domain') or 'auto',
                     'DisplayName': weergave, 'ChangeAtLogon': 'true'})
    _JOBS[job['uid']] = {'device': s['deviceUid'], 'ticketId': b.get('ticketId'), 'wat': f"Servergebruiker {sam}{('@' + s['domain']) if s.get('domain') else ''} (kopie van {tpl}) op {s.get('deviceName')}",
                         'door': wie, 'notitie': False}
    from .h_inlog import nieuw_server
    inlog = nieuw_server(b.get('ticketId'), str(b.get('ticketNumber') or ''), weergave, sam, pw, s.get('domain') or '', str(s.get('deviceName') or ''), tpl)
    if b.get('procRun'):   # stap van de vaste procedure op het ticket: die volgt de job tot hij klaar is
        from .h_svproc import server_gestart
        server_gestart(c, str(b['procRun']), b.get('ticketId'), sam, job['uid'], s['deviceUid'], str(s.get('deviceName') or ''))
    c.L(f"Servergebruiker {sam} aangevraagd op {s.get('deviceName')} (Datto-job).")
    return {'job': job, 'device': s.get('deviceName'), 'domain': s.get('domain') or 'domein van de server', 'inlog': inlog}


def uit_component(vers: bool = False) -> str:
    """uid van het component 'AD-gebruiker uitschakelen' (op naam in de ComStore, 10 min onthouden)."""
    return _comp_uid('aduit', r'ad[- ]?gebruiker\s*uitschakel|disable\s*ad\s*user', vers)


# ---------------------------------------------------------------- AD-gebruikers als keuzelijst (v2.67)
_ADL: dict = {}   # companyId -> {'t', 'users', 'dc'} (bekende lijst) en/of 'job': {'uid', 'device', 'start'} (lopende ophaling)
AD_LIJST_TTL = 6 * 3600   # v2.87: daarna direct de bekende lijst en op de achtergrond verversen (was: 30 min, daarna minutenlang wachten)
AD_JOB_MAX = 600


def _ad_gedeeld(cid: str) -> dict | None:
    """Lijst uit de gedeelde opslag van Justdata (één collega haalt op, iedereen heeft hem direct, ook na een herstart)."""
    try:
        w = GEDEELD.lees_raw(f'ad-gebruikers-{cid}', 600)
        d = json.loads(w) if w else None
        return d if isinstance(d, dict) and isinstance(d.get('users'), list) else None
    except (ValueError, ApiFout):
        return None


def _ad_bewaar(cid: str, users: list, dc: str) -> None:
    with _lock:
        x = _ADL.setdefault(cid, {})
        x.update(t=time.time(), users=users, dc=dc)
        x.pop('job', None)
    try:
        GEDEELD.schrijf_raw(f'ad-gebruikers-{cid}', json.dumps({'t': time.time(), 'users': users, 'dc': dc}, ensure_ascii=False, separators=(',', ':')))
    except ApiFout as e:
        log.info('AD-gebruikers gedeeld bewaren: %s', str(e)[:120])


def _ad_job_klaar(cid: str, s: dict) -> dict | None:
    """Kijkt of de lopende Datto-job klaar is; zo ja: lijst bewaren. Geeft {'users'} of {'error'} of None (nog bezig)."""
    with _lock:
        job = (_ADL.get(cid) or {}).get('job')
    if not job:
        return None
    if time.time() - job['start'] > AD_JOB_MAX:
        with _lock:
            (_ADL.get(cid) or {}).pop('job', None)
        return {'error': f"{s.get('deviceName')} gaf binnen 10 minuten geen antwoord (offline of Datto-agent bezig)."}
    r = _resultaat(job['uid'], job['device'])
    if not (r['ok'] is not None or r['status'] in ('completed', 'expired', 'failed')):
        return None
    try:
        tekst = _stdout_volledig(job['uid'], job['device'])
    except ApiFout:
        tekst = r['output']
    users = _ad_regels(tekst)
    if not users and (r['ok'] is False or 'FOUT' in tekst):
        with _lock:
            (_ADL.get(cid) or {}).pop('job', None)
        fout = next((l for l in tekst.splitlines() if l.startswith('FOUT')), 'de job is niet gelukt')
        return {'error': f"Gebruikers ophalen op {s.get('deviceName')} lukte niet: {fout[:200]}"}
    _ad_bewaar(cid, users, s.get('deviceName') or '')
    log.info('AD-gebruikers van %s: %d (via %s)', cid, len(users), s.get('deviceName'))
    return {'users': users}


def _ad_start(cid: str, s: dict, achtergrond: bool) -> str:
    """Start de Datto-job (als er nog geen loopt). Achtergrond: een eigen draad kijkt tot hij klaar is en bewaart de lijst,
    ook als niemand meer kijkt. Geeft '' of de reden waarom het niet kan."""
    comp = lijst_component()
    if not comp:
        return "Het Datto-component 'AD-gebruikers lijst' staat nog niet in de Datto ComStore (script server/datto/AD-gebruikers-lijst.ps1)."
    with _lock:
        x = _ADL.setdefault(cid, {})
        if x.get('job') and time.time() - x['job']['start'] < AD_JOB_MAX:
            return ''
        x['job'] = {'uid': '', 'device': s['deviceUid'], 'start': time.time()}
    try:
        job = _quickjob(s['deviceUid'], 'AD-gebruikers lijst (alleen lezen)', comp, {})
    except Exception:   # wat er ook misgaat: geen job laten staan die er niet is (dat blokkeert de lijst 10 minuten)
        with _lock:
            _ADL[cid].pop('job', None)
        raise
    with _lock:
        _ADL[cid]['job']['uid'] = job['uid']
    if achtergrond:
        def volg() -> None:
            from .clients import achtergrond as _achter
            try:
                with _achter():
                    while True:
                        time.sleep(5)
                        if _ad_job_klaar(cid, s) is not None:
                            return
            except Exception as e:  # noqa: BLE001
                log.info('AD-gebruikers op de achtergrond (%s): %s', cid, str(e)[:160])
                with _lock:
                    (_ADL.get(cid) or {}).pop('job', None)
        threading.Thread(target=volg, daemon=True, name=f'ad-{cid}').start()
    return ''


def lijst_component(vers: bool = False) -> str:
    """uid van het component 'AD-gebruikers lijst' (op naam in de ComStore, 10 min onthouden)."""
    return _comp_uid('adlijst', r'ad[- ]?gebruikers\s*(lijst|ophalen|overzicht)', vers)


def _stdout_volledig(job_uid: str, device_uid: str) -> str:
    from . import h_rmm as R
    t = R._req('GET', f'/api/v2/job/{job_uid}/results/{device_uid}/stdout')
    regels = t if isinstance(t, list) else (t.get('items') or t.get('stdout') or [])
    return '\n'.join(str(x.get('stdData') or x.get('data') or x) if isinstance(x, dict) else str(x) for x in regels)


def _ad_regels(tekst: str) -> list[dict]:
    uit, gezien = [], set()
    for r in str(tekst or '').splitlines():
        if not r.startswith('ADU|'):
            continue
        d = (r[4:].split('|') + [''] * 6)[:6]
        sam = d[0].strip()
        if not sam or sam.lower() in gezien:
            continue
        gezien.add(sam.lower())
        uit.append({'sam': sam, 'name': d[1].strip() or sam, 'upn': d[2].strip(), 'ou': d[3].strip(), 'last': d[4].strip(), 'title': d[5].strip()})
    return sorted(uit, key=lambda x: x['name'].lower())


@api('omg.adusers')
def omg_adusers(c: Ctx, b: dict) -> dict:
    """{companyId, fresh?, vooraf?}: echte AD-gebruikers (ingeschakeld, in de eigen OU's; geen systeem-, test- of serviceaccounts) van de
    domeincontroller van de klant, via een Datto-job. v2.87: de lijst staat gedeeld (alle collega's, ook na een herstart) en komt altijd direct;
    is hij ouder dan 6 uur, dan wordt hij op de achtergrond ververst. Alleen als er nog nooit een lijst was: {busy} (de interface vraagt
    elke paar seconden opnieuw). vooraf: alvast ophalen (bij het openen van een ticket), nooit wachten."""
    _zet_auth(c)
    cid = str(b.get('companyId') or '')
    s = (voor_bedrijf(cid).get('server') or {}) if cid else {}
    if not s.get('deviceUid'):
        return {'available': False, 'reason': 'Voor deze klant is geen domeincontroller bekend.'}
    with _lock:
        x = dict(_ADL.get(cid) or {})
    if x.get('users') is None:   # niets in het geheugen: misschien al gedeeld door een collega
        g = _ad_gedeeld(cid)
        if g:
            with _lock:
                _ADL.setdefault(cid, {}).update(t=float(g.get('t') or 0), users=g['users'], dc=g.get('dc') or s.get('deviceName'))
            x = dict(_ADL[cid])
    if x.get('job') and x['job'].get('uid'):   # loopt er een ophaling (door deze app)? Dan kijken of hij klaar is
        r = _ad_job_klaar(cid, s)
        if r and r.get('error') and x.get('users') is None:
            return {'available': True, 'error': r['error']}
        with _lock:
            x = dict(_ADL.get(cid) or {})
    oud = x.get('users') is not None and time.time() - float(x.get('t') or 0) > AD_LIJST_TTL
    if x.get('users') is not None and not b.get('fresh'):
        if oud and not x.get('job'):
            try:
                _ad_start(cid, s, achtergrond=True)
            except ApiFout as e:
                log.info('AD-gebruikers verversen (%s): %s', cid, str(e)[:120])
        return {'available': True, 'users': x['users'], 'dc': x.get('dc') or s.get('deviceName'), 'at': datetime.fromtimestamp(float(x.get('t') or 0)).strftime('%d-%m %H:%M'),
                'refreshing': bool((_ADL.get(cid) or {}).get('job'))}
    # geen lijst (of 'opnieuw ophalen'): job starten
    if not x.get('job'):
        reden = _ad_start(cid, s, achtergrond=bool(b.get('vooraf')) or x.get('users') is not None)
        if reden:
            return {'available': False, 'reason': reden}
    if b.get('vooraf'):
        return {'available': True, 'started': True}
    if x.get('users') is not None:   # opnieuw ophalen gevraagd: de bekende lijst blijft zichtbaar
        return {'available': True, 'users': x['users'], 'dc': x.get('dc') or s.get('deviceName'), 'at': datetime.fromtimestamp(float(x.get('t') or 0)).strftime('%d-%m %H:%M'), 'refreshing': True}
    job = (_ADL.get(cid) or {}).get('job') or {}
    return {'available': True, 'busy': True, 'dc': s.get('deviceName'), 'since': int(time.time() - job.get('start', time.time()))}


def _bekende_gebruikers(cid: str) -> set[str]:
    """Gebruikersnamen uit de laatst opgehaalde lijst van deze klant; leeg = niet bekend."""
    with _lock:
        users = (_ADL.get(cid) or {}).get('users')
    if users is None:
        users = (_ad_gedeeld(cid) or {}).get('users')
    return {u['sam'].lower() for u in users or []}


@api('omg.serveruitschakelen')
def omg_serveruitschakelen(c: Ctx, b: dict) -> dict:
    """{companyId, ticketId?, ticketNumber?, sam, name?, resetPassword?, removeGroups?}: AD-account van een medewerker die uit dienst
    gaat uitschakelen op de domeincontroller (Datto-job 'AD-gebruiker uitschakelen'; niet verwijderen, dus terug te draaien)."""
    _zet_auth(c)
    o = voor_bedrijf(b.get('companyId'))
    s = o.get('server') or {}
    if not s.get('deviceUid'):
        raise ApiFout('Voor deze klant is geen domeincontroller ingesteld (Instellingen > Datto RMM > Klantomgevingen).')
    comp = uit_component() or uit_component(vers=True)
    if not comp:
        raise ApiFout("Het Datto-component 'AD-gebruiker uitschakelen' staat nog niet in de Datto ComStore. Maak het eenmalig aan met het script "
                      "AD-gebruiker-uitschakelen.ps1 (server/datto).")
    sam = str(b.get('sam') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,20}', sam):
        raise ApiFout('Vul de gebruikersnaam op de server in (sAMAccountName, maximaal 20 tekens: letters, cijfers, punt, streepje).')
    bekend = _bekende_gebruikers(str(b.get('companyId') or ''))   # meteen weten in plaats van na een paar minuten van de server
    if bekend and sam.lower() not in bekend and not b.get('zeker'):
        raise ApiFout(f"{sam} staat niet in de lijst met actieve gebruikers van {s.get('deviceName') or 'de server'}. Kies het account uit de lijst. Staat de medewerker er niet in, "
                      'dan is er geen serveraccount of is het al uitgeschakeld.')
    nr = str(b.get('ticketNumber') or '').strip()
    oms = f"Uit dienst {time.strftime('%d-%m-%Y')}" + (f' (ticket {nr})' if nr else '')
    job = _quickjob(s['deviceUid'], f"Uit dienst: AD-account {sam} uitschakelen" + (f' - {nr}' if nr else ''), comp,
                    {'SamAccountName': sam, 'Description': oms, 'ResetPassword': 'false' if b.get('resetPassword') is False else 'true',
                     'RemoveGroups': 'true' if b.get('removeGroups') else 'false'})
    _JOBS[job['uid']] = {'device': s['deviceUid'], 'ticketId': b.get('ticketId'), 'wat': f"AD-account {sam} uitgeschakeld op {s.get('deviceName')}", 'door': _wie(), 'notitie': False}
    if b.get('procRun'):
        from .h_svproc import server_gestart
        server_gestart(c, str(b['procRun']), b.get('ticketId'), sam, job['uid'], s['deviceUid'], str(s.get('deviceName') or ''))
    c.L(f"AD-account {sam} uitschakelen aangevraagd op {s.get('deviceName')} (Datto-job).")
    return {'job': job, 'device': s.get('deviceName')}


@api('omg.installatie')
def omg_installatie(c: Ctx, b: dict) -> dict:
    """{companyId, deviceUid, deviceName, ticketId?, ticketNumber?, components?: [uid]}: de installatiecomponenten van de klant op een pc."""
    from . import h_autotask as A
    _zet_auth(c)
    o = voor_bedrijf(b.get('companyId'))
    comps = (o.get('install') or {}).get('components') or []
    if b.get('components'):
        comps = [k for k in comps if k['uid'] in set(b['components'])]
    elif b.get('componentNames') is not None:   # interface: aangevinkte onderdelen op naam
        comps = [k for k in comps if k['name'] in set(b['componentNames'])]
    if not comps:
        raise ApiFout('Voor deze klant is geen computerinstallatie ingesteld (Instellingen > Datto RMM > Klantomgevingen).')
    if not b.get('deviceUid'):
        raise ApiFout('Kies het apparaat.')
    wie = ''
    try:
        wie = A._ik(A._at())['name']
    except ApiFout:
        pass

    def start(k: dict) -> dict:   # Datto zet quickjobs per apparaat in de wachtrij: ze draaien na elkaar
        j = _quickjob(b['deviceUid'], f"{k['name']} - {b.get('deviceName') or ''}" + (f" - {b.get('ticketNumber')}" if b.get('ticketNumber') else ''), k['uid'], {})
        _JOBS[j['uid']] = {'device': b['deviceUid'], 'ticketId': b.get('ticketId'), 'wat': f"{k['name']} op {b.get('deviceName')}", 'door': wie, 'notitie': False}
        return {**j, 'component': k['name']}
    jobs, fouten = reeks(comps, start, lambda k: k['name'])
    if b.get('ticketId') and jobs:
        _notitie(b['ticketId'], f"Computerinstallatie gestart - {wie}",
                 f"Datto RMM-jobs gestart op {b.get('deviceName')}:\n" + '\n'.join(f"- {j['component']}" for j in jobs) + ('\n\nNiet gestart:\n' + '\n'.join(fouten) if fouten else ''))
    c.L(f"Computerinstallatie op {b.get('deviceName')}: {len(jobs)} job(s) gestart.")
    return {'jobs': jobs, 'errors': fouten}


UITSLAG_WACHT = 90   # zo lang mag Datto na 'completed' nog over de uitslag doen; daarna is de uitkomst onbekend
_LEEG: dict[str, float] = {}
ONBEKEND = 'Onbekend of dit is gelukt: Datto RMM geeft geen uitkomst. Kijk in Datto RMM.'


def _resultaat(job_uid: str, device_uid: str) -> dict:
    from . import h_rmm as R
    j = R._req('GET', f'/api/v2/job/{job_uid}')
    status = str((j.get('job') or j).get('status') or '').lower()
    uit = {'status': status, 'ok': None, 'output': ''}
    try:
        r = R._req('GET', f'/api/v2/job/{job_uid}/results/{device_uid}')
        if r and not _CACHE.get('res-log'):
            _CACHE['res-log'] = True
            log.info('Datto-job resultaat (velden): %s', sorted(r.keys()) if isinstance(r, dict) else type(r))
        comps = r.get('componentResults') or []
        dep = str(r.get('jobDeploymentStatus') or '').lower()
        if comps:
            cs = [str(x.get('componentStatus') or '').lower() for x in comps]
            if all(s for s in cs):
                uit['ok'] = all(s in ('success', 'succeeded', 'completed', 'ok') for s in cs)
        if dep in ('success', 'succeeded'):
            uit['ok'] = True if uit['ok'] is None else uit['ok']
        elif dep in ('failure', 'failed', 'error', 'expired', 'retired'):   # retired = ingetrokken: niet uitgevoerd
            uit['ok'] = False
        if status in ('completed', 'expired', 'failed') or uit['ok'] is not None:
            for soort in ('stdout', 'stderr'):
                try:
                    t = R._req('GET', f'/api/v2/job/{job_uid}/results/{device_uid}/{soort}')
                    regels = t if isinstance(t, list) else (t.get('items') or t.get(soort) or [])
                    tekst = '\n'.join(str(x.get('stdData') or x.get('data') or x) if isinstance(x, dict) else str(x) for x in regels).strip()
                    if tekst:
                        uit['output'] += (f'[{soort}]\n' if soort == 'stderr' else '') + tekst[-3000:] + '\n'
                except ApiFout:
                    pass
    except ApiFout as e:
        if e.status != 404:   # 404 = nog geen resultaat: de job wacht op het apparaat
            log.info('Datto-jobresultaat %s: %s', job_uid, e)
            uit['status'] = 'active'   # de uitslag was nu niet te lezen: later opnieuw kijken, niet 'klaar' noemen
    if uit['status'] == 'completed' and uit['ok'] is None and not uit['output']:   # Datto loopt soms voor op de uitslag
        if time.time() - _LEEG.setdefault(job_uid, time.time()) < UITSLAG_WACHT:
            uit['status'] = 'active'
    return uit


@api('omg.job')
def omg_job(c: Ctx, b: dict) -> dict:
    """{jobs: [{uid}]}: status per job; bij een afgeronde job met ticket komt de uitkomst eenmalig als notitie op het ticket."""
    _zet_auth(c)
    uit = []
    for j in (b.get('jobs') or [])[:60]:
        info = _JOBS.get(j.get('uid')) or {'device': j.get('device')}
        if not info.get('device'):
            continue
        r = _resultaat(j['uid'], info['device'])
        klaar = _klaar(r)
        _bijzonder(info, r)
        if klaar:
            _uitkomst_op_ticket(info, r)
        uit.append({'uid': j['uid'], **r, 'output': _zonder_geheim(r['output']), 'done': klaar, 'unknown': klaar and r['ok'] is None})
    return {'jobs': uit}


def _klaar(r: dict) -> bool:
    return r['ok'] is not None or r['status'] in ('completed', 'expired', 'failed')


def _bijzonder(info: dict, r: dict) -> None:
    if info.get('soort') == 'justdata' and 'ACCOUNT ONTBREEKT' in (r['output'] or ''):
        r['missing'] = True   # het lokale account bestaat niet: de interface vraagt of het moet worden aangemaakt
        info['wat'] = f"Lokaal account justdata bestaat niet op {info.get('name') or 'de computer'} (nog niet aangemaakt)"


def _uitkomst_op_ticket(info: dict, r: dict) -> None:
    """Eenmalig de uitkomst als notitie op het ticket: door het statusvenster of door het volgen op de achtergrond, wie het eerst is."""
    if not info.get('ticketId'):
        return
    with _VOLG_LOCK:
        if info.get('notitie'):
            return
        info['notitie'] = True
    try:
        gelukt = r['ok']   # None: de job is klaar, maar Datto geeft geen uitkomst
        uitkomst = _leesbaar(_zonder_geheim(r['output']))
        _notitie(info['ticketId'], (info['wat'] if gelukt else f"{'Uitkomst onbekend' if gelukt is None else 'Niet gelukt'}: {info['wat']}")[:250],
                 (f"{info['wat']}." if gelukt else f"Datto RMM geeft geen uitkomst van deze job. Controleer in Datto RMM of dit is gelukt: {info['wat']}." if gelukt is None
                  else f"Dit is niet gelukt: {info['wat']}.")
                 + f"\nUitgevoerd op de computer via Datto RMM door {info.get('door') or 'Justdata beheer'} op {datetime.now():%d-%m-%Y} om {datetime.now():%H:%M}."
                 + (f"\n\nWat er is gebeurd:\n{uitkomst[-2500:]}" if uitkomst else ''))
    except Exception:
        info['notitie'] = False   # volgende ronde opnieuw
        raise


def _volg() -> None:
    """Start het volgen op de achtergrond (een draad voor alle jobs; stopt vanzelf als er niets meer te volgen is)."""
    with _VOLG_LOCK:
        if _volger['draad'] is not None:
            return
        _volger['draad'] = t = threading.Thread(target=_volg_lus, daemon=True, name='datto-jobs-volgen')
    t.start()


def _volg_lus() -> None:
    from .clients import achtergrond
    while True:
        time.sleep(VOLG_SEC)
        with _VOLG_LOCK:
            open_ = [(k, v) for k, v in list(_JOBS.items())
                     if v.get('ticketId') and not v.get('notitie') and v.get('device') and time.time() - v.get('t0', 0) < VOLG_MAX]
            if not open_:
                _volger['draad'] = None
                return
        for k, info in open_:
            try:
                with achtergrond():
                    r = _resultaat(k, info['device'])
                    if _klaar(r):
                        _bijzonder(info, r)
                        _uitkomst_op_ticket(info, r)
            except Exception as e:  # noqa: BLE001
                log.info('Datto-job %s volgen: %s', k, str(e)[:200])


def _leesbaar(t: str) -> str:
    """Uitvoer van een Datto-script voor de tijdlijn: zonder technische regels (KLAAR, [stderr], Datto-metadata, None)."""
    uit = []
    for r in str(t or '').splitlines():
        x = r.strip()
        if not x or x in ('KLAAR', '[stderr]', 'None') or x.startswith("{'componentUid'") or x.startswith('{"componentUid"') or "'stdData'" in x:
            continue
        uit.append('- ' + x[5:].strip() if x.startswith('FOUT:') else '- ' + x)
    return '\n'.join(uit)


def _zonder_geheim(t: str) -> str:
    return re.sub(r'(?i)(password|wachtwoord)\s*[:=]\s*\S+', r'\1: ****', t or '')


def tenant_van(staat, company_id=None, naam: str = '', email: str = '', tid: str = '') -> dict | None:
    """Microsoft 365-klant (uit het klantenoverzicht) bij een Autotask-bedrijf: koppeling, anders unieke naam, anders e-maildomein."""
    from . import h_autotask as A
    from .h_rmm import zelfde_naam
    klanten = [k for k in (getattr(staat, 'klanten', None) or [])]
    per_id = {k['id']: k for k in klanten}
    if tid:
        return per_id.get(tid)
    eigen = next((k for k in klanten if k.get('own')), None)
    if company_id not in (None, ''):
        for t, k in A._klanten().items():
            if k.get('companyId') is not None and int(k['companyId']) == int(company_id):
                if t in per_id:
                    return per_id[t]
        if str(company_id) == '0' and eigen:   # Autotask-bedrijf 0 = Justdata zelf = de eigen tenant (geen GDAP)
            return eigen
    if naam and eigen:
        from .h_rmm import naam_woorden as _nw
        if _nw(naam) == {'justdata'}:   # 'Justdata' / 'Justdata B.V.' = eigen tenant (geen GDAP), ook met een andere weergavenaam
            return eigen
    if naam:
        l = [k for k in klanten if zelfde_naam(naam, k.get('name') or '')]
        if len(l) == 1:
            return l[0]
        if len(l) > 1:   # meerdere treffers ('Justdata' past ook in 'Justdata test'): precies dezelfde naam gaat voor, daarna de eigen tenant
            from .h_rmm import naam_woorden
            gelijk = [k for k in l if naam_woorden(k.get('name') or '') == naam_woorden(naam)]
            if len(gelijk) == 1:
                return gelijk[0]
            if eigen in l:
                return eigen
    if '@' in (email or ''):
        dom = email.split('@')[1].lower()
        l = [k for k in klanten if not k.get('own') and str(k.get('domain') or '').lower() == dom]
        if len(l) == 1:
            return l[0]
    try:   # centrale klantkoppeling: via het Pax8-bedrijf (zelfde website/naam) van dit Autotask-bedrijf
        from .h_koppel import klant
        if company_id not in (None, ''):
            r = klant(staat, company_id, naam=naam)
            if r.get('tid') in per_id:
                return per_id[r['tid']]
    except Exception:  # noqa: BLE001
        pass
    return None


def graph_stil(staat, tid: str):
    """Graph bij een klant zonder ooit een browserlogin te openen (achtergrondcontrole)."""
    from .clients import Graph
    return Graph(lambda: staat.auth.token(tid, 'graph', interactief=False))


_M365: dict = {}


@api('omg.m365')
def omg_m365(c: Ctx, b: dict) -> dict:
    """{companyId?, company?, email?, device?, tid?}: kan de app hier naartoe? Voor knoppen die anders een foutmelding zouden geven:
    tenant (gevonden), access, user/device (True/False/None = niet te controleren) en de reden in gewone taal. 10 min onthouden."""
    _zet_auth(c)
    if not (getattr(c.staat, 'klanten', None) or []):
        return {'tid': None, 'loading': True, 'reason': 'Het klantenoverzicht van Microsoft 365 wordt nog opgehaald.'}
    mail, dev = str(b.get('email') or '').strip().lower(), str(b.get('device') or '').strip()
    k = tenant_van(c.staat, b.get('companyId'), str(b.get('company') or ''), mail, str(b.get('tid') or ''))
    naam = str(b.get('company') or 'Dit bedrijf')
    if not k and str(b.get('companyId')) == '0':   # het eigen bedrijf in Autotask
        from .rechten import EIGEN_M365_MELDING, mag_eigen_m365
        if not mag_eigen_m365(c.staat):
            return {'tid': None, 'reason': EIGEN_M365_MELDING}
    if not k:
        return {'tid': None, 'reason': f'{naam} staat niet in Microsoft 365 beheer (geen GDAP-relatie), of is nog niet gekoppeld.'}
    uit = {'tid': k['id'], 'name': k.get('name') or '', 'access': k.get('access') is not False, 'user': None, 'device': None, 'reason': ''}
    if k.get('access') is False:
        uit['reason'] = f"Geen toegang tot Microsoft 365 van {uit['name']} (GDAP)."
        return uit
    if not mail and not dev:
        return uit
    sl = (k['id'], mail, dev.lower())
    item = _M365.get(sl)
    if item and time.time() - item[0] < 600 and not b.get('fresh'):
        return {**uit, **item[1]}
    extra: dict = {}
    from urllib.parse import quote
    try:
        g = graph_stil(c.staat, k['id'])
        if mail:
            q = mail.replace("'", "''")
            r = g.get(f"/users?$filter={quote(f"userPrincipalName eq '{q}' or mail eq '{q}' or proxyAddresses/any(p:p eq 'smtp:{q}')")}&$select=id,userPrincipalName&$top=1")
            extra['user'] = bool((r or {}).get('value'))
            if not extra['user']:
                extra['reason'] = f"{mail} bestaat niet (meer) in Microsoft 365 van {uit['name']}."
        if dev:
            q = dev.replace("'", "''")
            r = g.get(f"/devices?$filter={quote(f"displayName eq '{q}'")}&$select=id&$top=1")
            extra['device'] = bool((r or {}).get('value'))
            if not extra['device']:
                extra['reason'] = f"{dev} staat niet in Microsoft 365 van {uit['name']}."
        _M365[sl] = (time.time(), extra)
    except Exception as e:  # noqa: BLE001 - niet te controleren: de knop blijft gewoon bruikbaar
        log.info('Microsoft 365-controle %s: %s', uit['name'], str(e)[:160])
        _M365[sl] = (time.time() - 540, {})   # over een minuut opnieuw proberen
    return {**uit, **extra}


# ---------------------------------------------------------------- willekeurig component uitvoeren, computers hernoemen
def _componentenlijst(vers: bool = False) -> list[dict]:
    from . import h_rmm as R
    item = _CACHE.get('comp')
    if item and time.time() - item[0] < 300 and not vers:
        return item[1]['components']
    ruw = R._alles('/api/v2/account/components', 'components', 20)
    uit = {'components': sorted([{'uid': x.get('uid') or x.get('componentUid') or '', 'name': x.get('name') or '', 'description': (x.get('description') or '')[:200],
                                  'variables': [v.get('name') for v in (x.get('variables') or []) if v.get('name')]} for x in ruw], key=lambda x: x['name'].lower())}
    _CACHE['comp'] = (time.time(), uit)
    return uit['components']


@api('rmm.componenten.lijst')
def rmm_componenten_lijst(c: Ctx, b: dict) -> dict:
    """Componenten uit de Datto ComStore voor iedereen (uitvoeren op een computer); het AD-component staat er niet bij."""
    _zet_auth(c)
    ad = ad_component()
    return {'components': [x for x in _componentenlijst(bool(b.get('fresh'))) if x['uid'] != ad]}


def _wie() -> str:
    from . import h_autotask as A
    try:
        return A._ik(A._at())['name']
    except ApiFout:
        return ''


@api('rmm.job.start')
def rmm_job_start(c: Ctx, b: dict) -> dict:
    """{devices: [{uid, name}], components: [{uid, name}], variables?: {naam: waarde}, ticketId?, ticketNumber?}: per apparaat elk
    component als quickjob (Datto zet ze per apparaat in de wachtrij: ze draaien na elkaar). Uitkomst als notitie op het ticket."""
    _zet_auth(c)
    apparaten = [d for d in (b.get('devices') or []) if d.get('uid')]
    comps = [k for k in (b.get('components') or []) if k.get('uid')]
    if not apparaten:
        raise ApiFout('Kies minstens één computer.')
    if not comps:
        raise ApiFout('Kies minstens één component.')
    _niet_te_veel(len(apparaten))
    if len(comps) > MAX_COMP:
        raise ApiFout(f'Kies hooguit {MAX_COMP} componenten per keer (nu {len(comps)}). Er is nog niets gestart.')
    if len(apparaten) * len(comps) > MAX_JOBS:
        raise ApiFout(f'Dit zijn {len(apparaten) * len(comps)} opdrachten ({len(apparaten)} computers, {len(comps)} componenten). Start er hooguit {MAX_JOBS} per keer: '
                      'kies minder computers of componenten. Er is nog niets gestart.')
    var = {str(k): str(v) for k, v in (b.get('variables') or {}).items() if str(k).strip() and str(v).strip()}   # leeg = standaardwaarde van het component
    per_comp: dict = {k['uid']: var for k in comps}
    if var:   # Datto weigert een variabele die het component niet kent: elk component krijgt alleen zijn eigen variabelen
        bekend = {x['uid']: {str(v).lower() for v in x['variables']} for x in _componentenlijst()}
        per_comp = {u: {k: v for k, v in var.items() if k.lower() in bekend[u]} if u in bekend else var for u in per_comp}
    wie = _wie()

    def start(t: tuple) -> dict:
        d, k = t
        j = _quickjob(d['uid'], f"{k['name']} - {d.get('name') or ''}" + (f" - {b.get('ticketNumber')}" if b.get('ticketNumber') else ''), k['uid'], per_comp[k['uid']])
        _JOBS[j['uid']] = {'device': d['uid'], 'ticketId': b.get('ticketId'), 'wat': f"{k['name']} op {d.get('name')}", 'door': wie, 'notitie': False}
        return {**j, 'component': f"{k['name']} op {d.get('name')}", 'device': d['uid']}
    jobs, fouten = reeks([(d, k) for d in apparaten for k in comps], start, lambda t: f"{t[1]['name']} op {t[0].get('name')}")
    if b.get('ticketId') and jobs:
        _notitie(b['ticketId'], f"Datto-jobs gestart - {wie}",
                 'Datto RMM-jobs gestart:\n' + '\n'.join(f"- {j['component']}" for j in jobs) + ('\n\nNiet gestart:\n' + '\n'.join(fouten) if fouten else ''))
    c.L(f"Datto: {', '.join(k['name'] for k in comps)} gestart op {len(apparaten)} computer(s) ({len(jobs)} job(s)).")
    return {'jobs': jobs, 'errors': fouten}


def justdata_component(vers: bool = False) -> str:
    """uid van het component 'Lokaal account justdata' (op naam in de ComStore, 10 min onthouden)."""
    return _comp_uid('justdata', r'lokaal\s*account\s*justdata|justdata\s*(wachtwoord|account|beheeraccount)', vers)


@api('rmm.justdata')
def rmm_justdata(c: Ctx, b: dict) -> dict:
    """{items: [{uid, name}], password, create?, ticketId?}: wachtwoord van het lokale beheeraccount 'justdata' opnieuw instellen
    (component 'Lokaal account justdata'). Bestaat het account niet, dan meldt de job dat (omg.job: missing) en kan de interface
    het met create=true laten aanmaken. Het wachtwoord gaat alleen als jobvariabele naar Datto en komt nooit in een logboek."""
    _zet_auth(c)
    comp = justdata_component() or justdata_component(vers=True)   # net aangemaakt in de ComStore? lijst opnieuw ophalen
    if not comp:
        raise ApiFout("Het Datto-component 'Lokaal account justdata' staat nog niet in de ComStore. Maak het eenmalig aan met het script "
                      "Lokaal-account-justdata.ps1 (server/datto) met de variabelen Password en CreateIfMissing.")
    pw = str(b.get('password') or '')
    if len(pw) < 12:
        raise ApiFout('Het wachtwoord moet minimaal 12 tekens zijn.')
    items = [x for x in (b.get('items') or []) if x.get('uid')]
    if not items:
        raise ApiFout('Kies minstens één computer.')
    _niet_te_veel(len(items))
    maak = bool(b.get('create'))
    wie = _wie()

    def start(x: dict) -> dict:
        j = _quickjob(x['uid'], f"{'Account justdata aanmaken' if maak else 'Wachtwoord justdata resetten'} - {x.get('name') or ''}", comp,
                      {'Password': pw, 'CreateIfMissing': 'true' if maak else 'false'})
        wat = f"Lokaal account justdata {'aangemaakt' if maak else 'wachtwoord opnieuw ingesteld'} op {x.get('name')}"
        _JOBS[j['uid']] = {'device': x['uid'], 'ticketId': b.get('ticketId'), 'wat': wat, 'door': wie, 'notitie': False, 'soort': 'justdata', 'name': x.get('name')}
        return {**j, 'component': f"{x.get('name')}: {'account aanmaken' if maak else 'wachtwoord resetten'}", 'device': x['uid'], 'deviceName': x.get('name')}
    jobs, fouten = reeks(items, start, lambda x: x.get('name'))
    c.L(f"Lokaal account justdata: {'aanmaken' if maak else 'wachtwoord resetten'} gestart op {len(jobs)} computer(s).")
    return {'jobs': jobs, 'errors': fouten}


def hernoem_component(vers: bool = False) -> str:
    """uid van het component 'Computer hernoemen' (op naam in de ComStore, 10 min onthouden)."""
    return _comp_uid('hernoem', r'computer\s*hernoem|rename\s*computer', vers)


@api('rmm.hernoemen')
def rmm_hernoemen(c: Ctx, b: dict) -> dict:
    """{items: [{uid, name, newName}], domainUser?, domainPassword?, ticketId?}: computers hernoemen via het component
    'Computer hernoemen' (zonder herstart; de gebruiker herstart zelf)."""
    _zet_auth(c)
    comp = hernoem_component() or hernoem_component(vers=True)
    if not comp:
        raise ApiFout("Het Datto-component 'Computer hernoemen' staat nog niet in de ComStore. Maak het eenmalig aan met het script Computer-hernoemen.ps1.")
    items = [x for x in (b.get('items') or []) if x.get('uid') and str(x.get('newName') or '').strip()]
    if not items:
        raise ApiFout('Vul bij minstens één computer de nieuwe naam in.')
    _niet_te_veel(len(items))
    namen = [str(x['newName']).strip().upper() for x in items]
    for n in namen:
        if len(n) > 15 or not re.fullmatch(r'[A-Z0-9-]+', n) or n.isdigit() or n.startswith('-'):
            raise ApiFout(f"'{n}' is geen geldige computernaam: maximaal 15 tekens, letters, cijfers en streepje, niet alleen cijfers.")
    if len(set(namen)) != len(namen):
        raise ApiFout('Twee computers krijgen dezelfde naam.')
    var = {'NewName': ''}
    if str(b.get('domainUser') or '').strip():
        if not b.get('domainPassword'):
            raise ApiFout('Vul ook het wachtwoord van het domeinaccount in.')
        var.update(DomainUser=str(b['domainUser']).strip(), DomainPassword=str(b['domainPassword']))
    wie = _wie()

    def start(t: tuple) -> dict:
        x, n = t
        j = _quickjob(x['uid'], f"Hernoemen {x.get('name') or ''} -> {n}", comp, {**var, 'NewName': n})
        _JOBS[j['uid']] = {'device': x['uid'], 'ticketId': b.get('ticketId'), 'wat': f"Hernoemen {x.get('name')} naar {n}", 'door': wie, 'notitie': False}
        return {**j, 'component': f"{x.get('name')} -> {n}", 'device': x['uid']}
    jobs, fouten = reeks(list(zip(items, namen)), start, lambda t: t[0].get('name'))
    c.L(f"Hernoemen gestart voor {len(jobs)} computer(s)" + (': ' + ', '.join(j['component'] for j in jobs) if jobs else '') + '.')
    return {'jobs': jobs, 'errors': fouten}
