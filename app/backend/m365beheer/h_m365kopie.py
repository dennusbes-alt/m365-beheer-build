"""OneDrive en SharePoint van tenant naar tenant (v2.90): bestanden kopiëren en synchroniseren tot de overstap.

Werkt vanuit de DOELklant. Twee tijdelijke apps (h_migapp):
- 'Justdata migratie bron (alleen lezen)': multi-tenant, in de doeltenant geregistreerd; een globale beheerder van de BRON geeft via de
  toestemmingslink alleen leesrechten (Files.Read.All, Sites.Read.All, User.Read.All). Werkt dus ook als de bron geen klant van Justdata is.
- 'Justdata migratie (tijdelijk)' in het doel: schrijven (Files.ReadWrite.All, Sites.ReadWrite.All).
Kopiëren: per OneDrive (gebruiker -> gebruiker) of per documentbibliotheek (site/bibliotheek -> site/bibliotheek, eventueel in een map).
Mappen (ook lege), bestandsnamen en datums (gemaakt/gewijzigd) blijven. Synchroniseren = opnieuw draaien: alleen nieuwe en gewijzigde bestanden
(nieuwer of andere grootte) gaan over; niets wordt in het doel verwijderd. Optie: elk uur vanzelf opnieuw tot je stopt (overstapmoment).
Niet mee: versiegeschiedenis, delen/machtigingen, opmerkingen. Het kopiëren loopt via deze computer: laat de app openstaan.
NIET getest met echte tenants.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from . import h_migapp as M
from .clients import ApiFout
from .context import Ctx, api
from .h_crosstenant import tenant_id

log = logging.getLogger('m365beheer')
_JOBS: dict = {}
_BRONTOK: dict = {}   # (doeltenant, brontenant) -> (AppToken, app, keyId, tijd) voor de controle en de lijsten (alleen geheugen)


def _bron_tid(c: Ctx, b: dict) -> tuple[str, str]:
    s = b.get('source') or {}
    tid = str(s.get('id') or '') or tenant_id(s.get('domain'))
    if tid == c.t.id:
        raise ApiFout('Bron en doel zijn dezelfde tenant.')
    k = next((k for k in (c.staat.klanten or []) if k.get('id') == tid), None)
    return tid, (k or {}).get('name') or s.get('name') or s.get('domain') or tid


def _brontoken(c: Ctx, tid: str, vers: bool = False) -> M.AppToken | None:
    """Token van de lees-app in de bron (alleen als die app bestaat). None als er nog geen app is."""
    app = M.app_zoek(c, bron=True)
    if not app:
        return None
    sl = (c.t.id, tid)
    oud = _BRONTOK.get(sl)
    if oud and not vers and oud[1]['id'] == app['id'] and time.time() - oud[3] < 36 * 3600:   # het geheim geldt 2 dagen; de app kan langer open staan
        return oud[0]
    geheim, key = M.geheim_maak(c, app, dagen=2)
    tok = M.AppToken(tid, app['appId'], geheim)
    _BRONTOK[sl] = (tok, app, key, time.time())
    if oud and oud[1]['id'] == app['id']:
        M.geheim_weg(c.g, app, oud[2])
    return tok


def _brontoken_nodig(c: Ctx, tid: str) -> M.AppToken:
    tok = _brontoken(c, tid)
    if not tok:
        raise ApiFout('Maak eerst de lees-app voor de bron aan (stap 1).')
    return tok


@api('fk.status')
def fk_status(c: Ctx, b: dict) -> dict:
    """{source}: stand van beide apps en de toestemming in bron en doel."""
    tid, naam = _bron_tid(c, b)
    doel = M.status(c)
    bapp = M.app_zoek(c, bron=True)
    bron = {'app': bool(bapp), 'appId': (bapp or {}).get('appId') or '', 'consented': [], 'missing': list(M.BRON_BESTANDEN), 'error': '',
            'consentUrl': M.toestemmingslink(tid, bapp['appId']) if bapp else ''}
    if bapp:
        try:
            tok = _brontoken(c, tid)
            for _ in range(3):
                try:
                    rollen = tok.rollen()
                    break
                except ApiFout as e:
                    if 'toestemming' in str(e):
                        raise
                    time.sleep(4)   # nieuw geheim: even wachten
            else:
                rollen = tok.rollen()
            bron['consented'] = [r for r in M.BRON_BESTANDEN if r in rollen]
            bron['missing'] = [r for r in M.BRON_BESTANDEN if r not in rollen]
        except ApiFout as e:
            bron['error'] = str(e)[:250]
    job = _JOBS.get(c.t.id)
    return {'source': {'id': tid, 'name': naam}, 'target': {'id': c.t.id, 'name': c.t.naam}, 'doel': doel, 'bron': bron, 'job': _uit(job) if job else None}


@api('fk.app')
def fk_app(c: Ctx, b: dict) -> dict:
    """{bron: bool, remove?}: lees-app voor de bron of schrijf-app voor het doel aanmaken of verwijderen."""
    bron = bool(b.get('bron'))
    if b.get('remove'):
        M.app_weg(c, bron)
        for k in [k for k in _BRONTOK if k[0] == c.t.id]:
            _BRONTOK.pop(k, None)
        return {}
    app = M.app_maak(c, bron)
    return {'appId': app['appId']}


def _koppel(bron: list[dict], doel: list[dict], sleutel) -> dict:
    """Voorstel: zelfde naam vóór de @ of dezelfde weergavenaam."""
    per = {}
    for d in doel:
        for k in sleutel(d):
            per.setdefault(k, d)
    uit = {}
    for s in bron:
        m = next((per[k] for k in sleutel(s) if k in per), None)
        if m:
            uit[s['id']] = m['id']
    return uit


@api('fk.sources')
def fk_sources(c: Ctx, b: dict) -> dict:
    """{source}: gebruikers (OneDrive) en sites van bron en doel, met een voorstel voor de koppeling."""
    tid, _ = _bron_tid(c, b)
    tok = _brontoken_nodig(c, tid)
    bu = M.alle(tok, '/users?$select=id,displayName,userPrincipalName,mail,accountEnabled&$top=999')
    bs = M.alle(tok, '/sites/getAllSites?$select=id,displayName,webUrl,name&$top=999')
    du = c.g.all('/users?$select=id,displayName,userPrincipalName,mail&$top=999')
    ds = c.g.all('/sites?search=*&$select=id,displayName,webUrl,name&$top=999')
    lokaal = lambda u: [str(u.get('userPrincipalName') or '').split('@')[0].lower(), str(u.get('mail') or '').split('@')[0].lower(), str(u.get('displayName') or '').lower()]  # noqa: E731
    gebruikers = [{'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or '', 'enabled': u.get('accountEnabled', True)} for u in bu
                  if '#EXT#' not in str(u.get('userPrincipalName'))]
    doelg = [{'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or ''} for u in du if '#EXT#' not in str(u.get('userPrincipalName'))]
    sites = [{'id': s['id'], 'name': s.get('displayName') or s.get('name') or '', 'url': s.get('webUrl') or ''} for s in bs
             if s.get('webUrl') and '-my.sharepoint.com' not in s['webUrl'] and not re.search(r'/(portals|search)(/|$)', s['webUrl'], re.I)]
    doels = [{'id': s['id'], 'name': s.get('displayName') or s.get('name') or '', 'url': s.get('webUrl') or ''} for s in ds if s.get('webUrl') and '-my.sharepoint.com' not in s['webUrl']]
    return {'users': sorted(gebruikers, key=lambda x: x['name'].lower()), 'targetUsers': sorted(doelg, key=lambda x: x['name'].lower()),
            'sites': sorted(sites, key=lambda x: x['name'].lower()), 'targetSites': sorted(doels, key=lambda x: x['name'].lower()),
            'userMap': _koppel(bu, du, lokaal),
            'siteMap': _koppel(bs, ds, lambda s: [str(s.get('displayName') or s.get('name') or '').lower()])}


@api('fk.libraries')
def fk_libraries(c: Ctx, b: dict) -> dict:
    """{source, side: bron|doel, siteId}: documentbibliotheken van een site."""
    sid = str(b.get('siteId') or '')
    if not sid:
        raise ApiFout('Kies eerst een site.')
    if b.get('side') == 'bron':
        tid, _ = _bron_tid(c, b)
        l = M.alle(_brontoken_nodig(c, tid), f'/sites/{sid}/drives?$select=id,name,driveType')
    else:
        l = c.g.all(f'/sites/{sid}/drives?$select=id,name,driveType')
    return {'libraries': [{'id': d['id'], 'name': d.get('name') or ''} for d in l if d.get('driveType') in (None, 'documentLibrary')]}


# ---------------------------------------------------------------- kopiëren
def _veilig(n: str) -> str:
    return re.sub(r'["*:<>?/\\|]', '_', n).strip().rstrip('.') or '_'


def _uit(job: dict) -> dict:
    with job['lk']:
        tot = {k: sum(x[k] for x in job['items']) for k in ('files', 'done', 'skipped', 'failed', 'bytes')}
        return {k: job[k] for k in ('state', 'started', 'ended', 'items', 'errors', 'current', 'round', 'repeat', 'next')} | {'totals': tot}


def _lijst(tok, drive: str, stop, start: str = 'root') -> tuple[list[dict], list[str]]:
    """Alle bestanden (met pad) en alle mappen van een drive, map voor map."""
    bestanden, mappen = [], []
    rij = [(start or 'root', '')]
    while rij and not stop():
        iid, pad = rij.pop()
        url = f'/drives/{drive}/items/{iid}/children?$top=999&$select=id,name,size,file,folder,package,fileSystemInfo'
        for x in M.alle(tok, url):
            p = f"{pad}/{_veilig(x['name'])}" if pad else _veilig(x['name'])
            if 'folder' in x or ('package' in x and 'file' not in x):
                mappen.append(p)
                rij.append((x['id'], p))
            elif 'file' in x:
                fsi = x.get('fileSystemInfo') or {}
                bestanden.append({'id': x['id'], 'pad': p, 'size': int(x.get('size') or 0), 'mtime': fsi.get('lastModifiedDateTime'), 'ctime': fsi.get('createdDateTime')})
    return bestanden, mappen


def _tijd(s) -> float:
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _een(job: dict, it: dict, bdrive: str, ddrive: str, f: dict) -> None:
    if job['stop']:
        return
    pad = '/'.join(x for x in [it.get('folder', '').strip('/'), f['pad']] if x)
    try:
        r = M.graph(job['doel'], 'GET', f"{M.pad_url(ddrive, pad)}?$select=size,fileSystemInfo")
        if r.status_code == 200:
            d = r.json()
            if int(d.get('size') or -1) == f['size'] and _tijd((d.get('fileSystemInfo') or {}).get('lastModifiedDateTime')) >= _tijd(f['mtime']) - 2:
                with job['lk']:
                    it['skipped'] += 1
                return
        bron = M.graph(job['bron'], 'GET', f"/drives/{bdrive}/items/{f['id']}/content", stream=True, allow_redirects=True)
        if bron.status_code >= 400:
            raise ApiFout(f'Bron {bron.status_code}: {bron.text[:120]}')
        klein = f['size'] < 50 * 1024 * 1024
        n = M.upload(job['doel'], ddrive, pad, bron.content if klein else None, None if klein else bron.iter_content(M.STUK), f['size'], f['mtime'], f['ctime'], stop=lambda: job['stop'])
        with job['lk']:
            it['done'] += 1
            it['bytes'] += n
    except (ApiFout, requests.RequestException, KeyError, ValueError) as e:
        with job['lk']:
            it['failed'] += 1
            if len(job['errors']) < 500:
                job['errors'].append({'source': it['label'], 'file': f['pad'], 'error': str(e)[:200]})


def _drive(tok, it_soort: str, ident: str) -> str:
    if it_soort == 'onedrive':
        r = M.graph(tok, 'GET', f'/users/{urllib.parse.quote(ident)}/drive?$select=id')
        if r.status_code == 404:
            raise ApiFout(f'{ident} heeft (nog) geen OneDrive. Laat de gebruiker één keer inloggen bij OneDrive of zet hem klaar (Gebruikers > OneDrive).')
        if r.status_code >= 400:
            raise ApiFout(f'OneDrive van {ident}: {r.status_code} {r.text[:120]}')
        return r.json()['id']
    return ident


def _ronde(job: dict) -> None:
    for it in job['items']:
        if job['stop']:
            return
        with job['lk']:
            job['current'] = it['label']
            it.update(state='bezig', files=0, done=0, skipped=0, failed=0, bytes=0)
        try:
            bdrive = _drive(job['bron'], it['kind'], it['src'])
            ddrive = _drive(job['doel'], it['kind'], it['dst'])
            bestanden, mappen = _lijst(job['bron'], bdrive, lambda: job['stop'])
            with job['lk']:
                it['files'] = len(bestanden)
            for m in mappen:   # ook lege mappen
                pad = '/'.join(x for x in [it.get('folder', '').strip('/'), m] if x)
                ouder, _, naam = pad.rpartition('/')
                url = f"{M.pad_url(ddrive, ouder)}:/children" if ouder else f'/drives/{ddrive}/root/children'
                try:
                    r = M.graph(job['doel'], 'POST', url, json={'name': naam, 'folder': {}, '@microsoft.graph.conflictBehavior': 'fail'})
                    reden = '' if r.status_code < 400 or r.status_code == 409 else f'{r.status_code} {r.text[:120]}'   # 409: bestaat al
                except ApiFout as e:
                    reden = str(e)
                if reden:
                    with job['lk']:
                        it['failed'] += 1
                        if len(job['errors']) < 500:
                            job['errors'].append({'source': it['label'], 'file': m, 'error': f'Map maken lukte niet: {reden}'})
            with ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(lambda f: _een(job, it, bdrive, ddrive, f), bestanden))
            it['state'] = 'gestopt' if job['stop'] else ('klaar' if not it['failed'] else 'klaar met fouten')
        except Exception as e:  # noqa: BLE001
            with job['lk']:
                it['state'] = 'fout'
                job['errors'].append({'source': it['label'], 'file': '', 'error': str(e)[:300]})


def _draai(job: dict) -> None:
    from .clients import achtergrond
    try:
        with achtergrond():
            while not job['stop']:
                with job['lk']:
                    job['round'] += 1
                    job['errors'] = []   # fouten horen bij deze ronde; wat nu wel lukt, hoort niet meer als fout in de lijst
                _ronde(job)
                if not job['repeat'] or job['stop']:
                    break
                with job['lk']:
                    job['state'], job['current'] = 'wacht', ''
                    job['next'] = datetime.fromtimestamp(time.time() + job['repeat'] * 60).strftime('%H:%M')
                tot = time.time() + job['repeat'] * 60
                while time.time() < tot and not job['stop']:
                    time.sleep(2)
                with job['lk']:
                    job['state'], job['next'] = 'bezig', ''
    finally:
        with job['lk']:
            job['state'] = 'gestopt' if job['stop'] else 'klaar'
            job['ended'] = datetime.now().strftime('%d-%m %H:%M')
            job['current'] = ''
        for app, key, tok in job['opruimen']:
            M.geheim_weg(job['g'], app, key)
            tok.wis()


@api('fk.start')
def fk_start(c: Ctx, b: dict) -> dict:
    """{source, items: [{kind: onedrive|site, src, dst, label, folder?}], repeat: minuten (0 = één keer)}"""
    tid, naam = _bron_tid(c, b)
    oud = _JOBS.get(c.t.id)
    if oud and oud['state'] in ('bezig', 'wacht'):
        raise ApiFout('Er loopt al een kopieeropdracht bij deze klant. Stop die eerst.')
    items = []
    for x in b.get('items') or []:
        if x.get('kind') in ('onedrive', 'site') and x.get('src') and x.get('dst'):
            items.append({'kind': x['kind'], 'src': str(x['src']), 'dst': str(x['dst']), 'label': str(x.get('label') or x['src'])[:140],
                          'folder': '/'.join(_veilig(p) for p in str(x.get('folder') or '').split('/') if p.strip()),
                          'state': 'wacht', 'files': 0, 'done': 0, 'skipped': 0, 'failed': 0, 'bytes': 0})
    if not items:
        raise ApiFout('Kies minimaal één OneDrive of bibliotheek met een doel.')
    dapp, bapp = M.app_zoek(c), M.app_zoek(c, bron=True)
    if not dapp or not bapp:
        raise ApiFout('Maak eerst beide tijdelijke apps aan (stap 1 en 2).')
    opruimen = []
    try:
        g1, k1 = M.geheim_maak(c, bapp)
        opruimen.append((bapp, k1, None))
        btok = M.token_klaar(tid, bapp['appId'], g1, ('Files.Read.All',))
        g2, k2 = M.geheim_maak(c, dapp)
        opruimen.append((dapp, k2, None))
        dtok = M.token_klaar(c.t.id, dapp['appId'], g2, ('Files.ReadWrite.All',))
    except Exception:
        for app, key, _ in opruimen:
            M.geheim_weg(c.g, app, key)
        raise
    job = {'bron': btok, 'doel': dtok, 'items': items, 'errors': [], 'state': 'bezig', 'stop': False, 'round': 0, 'repeat': max(0, min(1440, int(b.get('repeat') or 0))),
           'next': '', 'started': datetime.now().strftime('%d-%m %H:%M'), 'ended': '', 'current': '', 'lk': threading.Lock(), 'g': c.g,
           'opruimen': [(bapp, k1, btok), (dapp, k2, dtok)]}
    _JOBS[c.t.id] = job
    threading.Thread(target=_draai, args=(job,), daemon=True, name='m365-kopie').start()
    c.L(f'OneDrive/SharePoint van {naam} naar {c.t.naam}: kopiëren gestart ({len(items)} onderdelen' + (f", elke {job['repeat']} min opnieuw" if job['repeat'] else '') + ').')
    return {'job': _uit(job)}


@api('fk.job')
def fk_job(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    return {'job': _uit(job) if job else None}


@api('fk.stop')
def fk_stop(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    if job and job['state'] in ('bezig', 'wacht'):
        job['stop'] = True
        c.L('OneDrive/SharePoint-kopie wordt gestopt.')
    return {}
