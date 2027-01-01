"""Google Drive naar OneDrive / SharePoint (v2.89): bestandsmigratie vanuit de app.

Google: het serviceaccount met domeinbrede delegatie (zelfde als bij de Google Workspace-mailmigratie) met daarbij het bereik
https://www.googleapis.com/auth/drive.readonly (en voor de gebruikerslijst admin.directory.user.readonly). Het JSON-sleutelbestand
staat alleen in het geheugen van deze sessie; nooit op schijf of in een logboek.
Microsoft: GDAP-accounts mogen niet in OneDrive van gebruikers schrijven. Daarom maakt de app in de klant een tijdelijke app
'Justdata Drive-migratie' met de toepassingsrechten Files.ReadWrite.All en Sites.ReadWrite.All. Toestemming voor rechten van
Microsoft Graph mag alleen een globale beheerder van de klant geven: daarvoor de toestemmingslink. Het geheim van die app wordt per
migratie gemaakt, alleen in het geheugen gebruikt en na afloop weer verwijderd. Na de migratie: app verwijderen (knop).

Overzetten: Google Docs/Spreadsheets/Presentaties worden Word/Excel/PowerPoint, gewone bestanden 1-op-1, mappenstructuur blijft,
wijzigingsdatum blijft. Herhalen is veilig: wat er al staat met dezelfde grootte wordt overgeslagen (delta). Formulieren, Sites en
snelkoppelingen kunnen niet mee (staan in het verslag). Het overzetten loopt via deze computer: laat de app openstaan.
NIET getest met echte tenants of een echt Google-account.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from .clients import ApiFout
from . import h_migapp as M
from .context import Ctx, api

log = logging.getLogger('m365beheer')
GOOGLE_EXPORT = {
    'application/vnd.google-apps.document': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.docx'),
    'application/vnd.google-apps.spreadsheet': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.xlsx'),
    'application/vnd.google-apps.presentation': ('application/vnd.openxmlformats-officedocument.presentationml.presentation', '.pptx'),
    'application/vnd.google-apps.drawing': ('application/pdf', '.pdf'),
    'application/vnd.google-apps.jam': ('application/pdf', '.pdf'),
}
MAP = 'application/vnd.google-apps.folder'
STUK = 10 * 1024 * 1024   # veelvoud van 320 KiB (eis van OneDrive)
_SLEUTEL: dict = {}       # tenant -> serviceaccount (alleen geheugen)
_JOBS: dict = {}          # tenant -> job
_lk = threading.Lock()
_S = requests.Session()
_S.mount('https://', requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=32))


# ---------------------------------------------------------------- Google
def _jwt(sa: dict, onderwerp: str, bereik: str) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    b64 = lambda d: base64.urlsafe_b64encode(d).rstrip(b'=')  # noqa: E731
    nu = int(time.time())
    kop = b64(json.dumps({'alg': 'RS256', 'typ': 'JWT'}).encode())
    claim = b64(json.dumps({'iss': sa['client_email'], 'sub': onderwerp, 'scope': bereik, 'aud': 'https://oauth2.googleapis.com/token', 'iat': nu, 'exp': nu + 3600}).encode())
    sleutel = serialization.load_pem_private_key(sa['private_key'].encode(), password=None)
    sig = sleutel.sign(kop + b'.' + claim, padding.PKCS1v15(), hashes.SHA256())
    return (kop + b'.' + claim + b'.' + b64(sig)).decode()


class Google:
    def __init__(self, sa: dict, gebruiker: str, bereik: str = 'https://www.googleapis.com/auth/drive.readonly'):
        self.sa, self.gebruiker, self.bereik = sa, gebruiker, bereik
        self._tok, self._tot = '', 0.0

    def token(self) -> str:
        if time.time() < self._tot - 120:
            return self._tok
        try:
            bewijs = _jwt(self.sa, self.gebruiker, self.bereik)
        except (ValueError, TypeError, AttributeError) as e:   # geknipte of beschadigde sleutel
            raise ApiFout('De sleutel in dit bestand is niet leesbaar. Maak in Google een nieuwe JSON-sleutel voor het serviceaccount en kies dat bestand.') from e
        try:
            r = _S.post('https://oauth2.googleapis.com/token', data={'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': bewijs}, timeout=30)
        except requests.RequestException as e:
            raise ApiFout('Google is niet te bereiken. Controleer de internetverbinding en probeer het opnieuw.') from e
        if r.status_code != 200:
            try:
                fout = r.json().get('error_description') or r.text[:200]
            except (ValueError, AttributeError):
                fout = r.text[:200]
            if 'unauthorized_client' in r.text:
                raise ApiFout(f'Google weigert het serviceaccount voor {self.gebruiker}: voeg in de Google-beheerconsole (Beveiliging > API-beheer > Domeinbrede delegatie) '
                              f'bij client-ID {self.sa.get("client_id")} het bereik {self.bereik} toe.')
            raise ApiFout(f'Google: {fout}')
        j = r.json()
        self._tok, self._tot = j['access_token'], time.time() + int(j.get('expires_in') or 3600)
        return self._tok

    def get(self, url: str, stream: bool = False, **params):
        for poging in range(5):
            kop = {'Authorization': 'Bearer ' + self.token()}
            try:
                r = _S.get(url, params=params or None, headers=kop, timeout=(20, 300), stream=stream)
            except requests.RequestException as e:   # verbinding viel weg: opnieuw, anders stopt de hele bron op één hapering
                if poging == 4:
                    raise ApiFout('Google is niet te bereiken. Controleer de internetverbinding en probeer het opnieuw.') from e
                time.sleep(2 ** poging)
                continue
            if r.status_code in (429, 500, 502, 503) or (r.status_code == 403 and 'rateLimit' in r.text[:500]):
                time.sleep(min(30, 2 ** poging))
                continue
            if r.status_code >= 400:
                raise ApiFout(f'Google {r.status_code}: {r.text[:200]}', r.status_code)
            return r
        raise ApiFout('Google blijft te druk; probeer het later opnieuw.')

    def alle(self, **params) -> list[dict]:
        uit, tok = [], None
        while True:
            p = dict(params, pageSize=1000, fields='nextPageToken,files(id,name,mimeType,size,modifiedTime,parents,ownedByMe,shortcutDetails)')
            if tok:
                p['pageToken'] = tok
            j = self.get('https://www.googleapis.com/drive/v3/files', **p).json()
            uit += j.get('files') or []
            tok = j.get('nextPageToken')
            if not tok:
                return uit


# ---------------------------------------------------------------- Microsoft: gedeelde tijdelijke migratie-app (h_migapp)
@api('drive.status')
def drive_status(c: Ctx, b: dict) -> dict:
    sa = _SLEUTEL.get(c.t.id)
    job = _JOBS.get(c.t.id)
    return {**M.status(c), 'key': {'email': sa['client_email'], 'clientId': sa.get('client_id'), 'admin': sa.get('_admin', '')} if sa else None, 'job': _uit(job) if job else None}


@api('drive.app')
def drive_app(c: Ctx, b: dict) -> dict:
    """{remove?}: tijdelijke migratie-app aanmaken (en proberen toestemming te geven) of verwijderen. Gedeeld met de andere migraties."""
    if b.get('remove'):
        M.app_weg(c)
        return {}
    app = M.app_maak(c)
    st = M.status(c)
    return {'appId': app['appId'], 'needsConsent': bool(st['missing']), 'consentUrl': st['consentUrl']}


@api('drive.key')
def drive_key(c: Ctx, b: dict) -> dict:
    """{json, admin}: sleutelbestand van het Google-serviceaccount laden (alleen geheugen) en testen met het beheerdersadres."""
    try:
        sa = json.loads(str(b.get('json') or ''))
    except ValueError as e:
        raise ApiFout('Dit is geen JSON-sleutelbestand van Google.') from e
    if not isinstance(sa, dict) or sa.get('type') != 'service_account' or not sa.get('private_key') or not sa.get('client_email'):
        raise ApiFout('Dit is geen sleutel van een Google-serviceaccount (type service_account).')
    admin = str(b.get('admin') or '').strip().lower()
    if '@' not in admin:
        raise ApiFout('Vul het adres van een Google-beheerder in.')
    gg = Google(sa, admin)
    over = gg.get('https://www.googleapis.com/drive/v3/about', fields='user,storageQuota').json()
    sa['_admin'] = admin
    _SLEUTEL[c.t.id] = sa
    c.L(f"Google-serviceaccount geladen ({sa['client_email']}); alleen in het geheugen.")
    return {'ok': True, 'user': (over.get('user') or {}).get('emailAddress') or admin}


@api('drive.sources')
def drive_sources(c: Ctx, b: dict) -> dict:
    """Google-gebruikers (Admin SDK, als dat bereik er is) en gedeelde drives, met een voorstel voor het doel."""
    sa = _SLEUTEL.get(c.t.id)
    if not sa:
        raise ApiFout('Laad eerst het sleutelbestand van het Google-serviceaccount.')
    gebruikers, melding = [], ''
    try:
        ga = Google(sa, sa['_admin'], 'https://www.googleapis.com/auth/admin.directory.user.readonly')
        tok = None
        while True:
            j = ga.get('https://admin.googleapis.com/admin/directory/v1/users', customer='my_customer', maxResults=500, pageToken=tok or None, projection='basic').json()
            gebruikers += [{'mail': u['primaryEmail'].lower(), 'name': (u.get('name') or {}).get('fullName') or u['primaryEmail'], 'suspended': bool(u.get('suspended'))} for u in j.get('users') or []]
            tok = j.get('nextPageToken')
            if not tok:
                break
    except ApiFout as e:
        melding = f'De gebruikerslijst van Google kon niet worden opgehaald ({str(e)[:160]}). Vul de adressen zelf in.'
    drives = []
    try:
        gd = Google(sa, sa['_admin'])
        tok = None
        while True:
            j = gd.get('https://www.googleapis.com/drive/v3/drives', pageSize=100, useDomainAdminAccess='true', pageToken=tok or None).json()
            drives += [{'id': d['id'], 'name': d.get('name') or d['id']} for d in j.get('drives') or []]
            tok = j.get('nextPageToken')
            if not tok:
                break
    except ApiFout as e:
        log.info('Gedeelde drives ophalen: %s', str(e)[:160])
    m365 = {}
    for u in c.g.all('/users?$select=userPrincipalName,mail,displayName&$top=999'):
        for a in (u.get('mail'), u.get('userPrincipalName')):
            if a:
                m365[a.lower()] = u['userPrincipalName']
        m365.setdefault(u['userPrincipalName'].split('@')[0].lower(), u['userPrincipalName'])
    for g in gebruikers:
        g['target'] = m365.get(g['mail']) or m365.get(g['mail'].split('@')[0]) or ''
    return {'users': gebruikers, 'drives': drives, 'message': melding, 'm365': sorted(set(m365.values()))}


@api('drive.sites')
def drive_sites(c: Ctx, b: dict) -> dict:
    """SharePoint-sites en hun documentbibliotheken (doel voor gedeelde drives)."""
    q = str(b.get('q') or '*').replace('"', '')
    sites = c.g.all(f'/sites?search={urllib.parse.quote(q)}&$select=id,displayName,webUrl&$top=200')
    return {'sites': [{'id': s['id'], 'name': s.get('displayName') or s.get('webUrl'), 'url': s.get('webUrl')} for s in sites[:200]]}


@api('drive.libraries')
def drive_libraries(c: Ctx, b: dict) -> dict:
    if not b.get('siteId'):
        raise ApiFout('Kies eerst een site.')
    l = c.g.all(f"/sites/{b['siteId']}/drives?$select=id,name,webUrl")
    return {'libraries': [{'id': d['id'], 'name': d.get('name') or ''} for d in l]}


# ---------------------------------------------------------------- de migratie zelf
def _veilig(naam: str) -> str:
    n = re.sub(r'["*:<>?/\\|]', '_', naam).strip().rstrip('.')
    n = re.sub(r'^~\$', '_', n)
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d|\.lock|desktop\.ini|_vti_.*)', n) or not n:
        n = '_' + n
    return n[:200]


def _uit(job: dict) -> dict:
    with job['lk']:
        return {k: job[k] for k in ('state', 'started', 'ended', 'items', 'errors', 'current', 'message')} | {
            'totals': {k: sum(x[k] for x in job['items']) for k in ('files', 'done', 'skipped', 'failed', 'bytes')}}


def _graph(job: dict, methode: str, url: str, **kw):
    return M.graph(job['tok'], methode, url, **kw)


def _boom(gd: Google, it: dict) -> list[dict]:
    """Alle bestanden met hun pad (mappen opgebouwd uit de ouders)."""
    if it['kind'] == 'shared':
        alle = gd.alle(corpora='drive', driveId=it['google'], includeItemsFromAllDrives='true', supportsAllDrives='true', q='trashed=false')
        root = it['google']
    else:
        alle = gd.alle(q="'me' in owners and trashed=false")
        root = gd.get('https://www.googleapis.com/drive/v3/files/root', fields='id').json()['id']
    mappen = {f['id']: f for f in alle if f['mimeType'] == MAP}
    pad_cache: dict = {root: ''}

    def pad(fid: str, diepte: int = 0) -> str | None:
        if fid in pad_cache:
            return pad_cache[fid]
        m = mappen.get(fid)
        if not m or diepte > 60:
            return None
        ouder = (m.get('parents') or [None])[0]
        p = pad(ouder, diepte + 1) if ouder else None
        uit = None if p is None else (f'{p}/{_veilig(m["name"])}' if p else _veilig(m['name']))
        pad_cache[fid] = uit
        return uit
    bestanden = []
    for f in alle:
        if f['mimeType'] == MAP:
            continue
        ouder = (f.get('parents') or [None])[0]
        p = pad(ouder) if ouder else ''
        if p is None:
            p = 'Gedeeld met mij en losse bestanden'
        f['_pad'] = p
        bestanden.append(f)
    # Google staat twee bestanden met dezelfde naam in één map toe, OneDrive niet: zonder volgnummer overschreef het tweede het eerste.
    gezien: dict = {}
    for f in sorted(bestanden, key=lambda x: str(x.get('id') or '')):   # vaste volgorde: bij opnieuw starten dezelfde nummers
        stam, punt, ext = _doelnaam(f).rpartition('.')
        if not punt:
            stam, ext = ext, ''
        basis, n = stam, 1
        while (f['_pad'].lower(), (stam + punt + ext).lower()) in gezien:
            n += 1
            stam = f'{basis} ({n})'
        gezien[(f['_pad'].lower(), (stam + punt + ext).lower())] = True
        f['_naam'] = stam + punt + ext
    return bestanden


def _doelnaam(f: dict) -> str:
    """Naam in OneDrive: veilige tekens en bij Google-documenten de Office-extensie."""
    naam = _veilig(f['name'])
    ext = GOOGLE_EXPORT.get(f['mimeType'], ('', ''))[1]
    return naam if not ext or naam.lower().endswith(ext) else naam + ext


def _een(job: dict, it: dict, gd: Google, drive: str, f: dict) -> None:
    if job['stop']:
        return
    naam = f.get('_naam') or _doelnaam(f)
    mt = f['mimeType']
    if mt.startswith('application/vnd.google-apps.'):
        if mt not in GOOGLE_EXPORT:
            _fout(job, it, f, f"kan niet mee ({mt.split('.')[-1]})", overslaan=True)
            return
        doel_mt = GOOGLE_EXPORT[mt][0]
        bron_url = f"https://www.googleapis.com/drive/v3/files/{f['id']}/export"
        params = {'mimeType': doel_mt}
        grootte = None
    else:
        bron_url = f"https://www.googleapis.com/drive/v3/files/{f['id']}"
        params = {'alt': 'media', 'supportsAllDrives': 'true'}
        grootte = int(f.get('size') or 0)
    pad = '/'.join(x for x in [it.get('folder', '').strip('/'), f['_pad'], naam] if x)
    enc = urllib.parse.quote(pad)
    try:
        if grootte is not None:   # delta: staat er al met dezelfde grootte? overslaan
            r = _graph(job, 'GET', f'/drives/{drive}/root:/{enc}?$select=size')
            if r.status_code == 200 and int(r.json().get('size') or -1) == grootte:
                with job['lk']:
                    it['skipped'] += 1
                return
        r = gd.get(bron_url, stream=True, **params)
        klein = (grootte or 0) < 50 * 1024 * 1024
        n = M.upload(job['tok'], drive, pad, r.content if klein else None, None if klein else r.iter_content(M.STUK), grootte or 0, f.get('modifiedTime'),
                     stop=lambda: job['stop'])
        with job['lk']:
            it['done'] += 1
            it['bytes'] += n
    except (ApiFout, requests.RequestException, KeyError, ValueError) as e:
        _fout(job, it, f, str(e)[:200])


def _fout(job: dict, it: dict, f: dict, tekst: str, overslaan: bool = False) -> None:
    with job['lk']:
        it['skipped' if overslaan else 'failed'] += 1
        if len(job['errors']) < 500:
            job['errors'].append({'source': it['label'], 'file': f"{f.get('_pad', '')}/{f.get('name')}".strip('/'), 'error': tekst})


def _draai(job: dict) -> None:
    from .clients import achtergrond
    try:
        with achtergrond():
            for it in job['items']:
                if job['stop']:
                    break
                with job['lk']:
                    job['current'] = it['label']
                    it['state'] = 'bezig'
                try:
                    gd = Google(job['sa'], it['google'] if it['kind'] == 'user' else job['sa']['_admin'])
                    if it['kind'] == 'user':
                        r = _graph(job, 'GET', f"/users/{urllib.parse.quote(it['target'])}/drive?$select=id")
                        if r.status_code == 404:
                            raise ApiFout('OneDrive van deze gebruiker bestaat nog niet: laat de gebruiker één keer inloggen bij OneDrive of zet hem klaar (Gebruikers > OneDrive).')
                        if r.status_code >= 400:
                            raise ApiFout(f'OneDrive {r.status_code}: {r.text[:160]}')
                        drive = r.json()['id']
                    else:
                        drive = it['target']
                    lijst = _boom(gd, it)
                    with job['lk']:
                        it['files'] = len(lijst)
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        list(ex.map(lambda f: _een(job, it, gd, drive, f), lijst))
                    it['state'] = 'gestopt' if job['stop'] else ('klaar' if not it['failed'] else 'klaar met fouten')
                except Exception as e:  # noqa: BLE001
                    with job['lk']:
                        it['state'] = 'fout'
                        job['errors'].append({'source': it['label'], 'file': '', 'error': str(e)[:300]})
    finally:
        with job['lk']:
            job['state'] = 'gestopt' if job['stop'] else 'klaar'
            job['ended'] = datetime.now().strftime('%d-%m %H:%M')
            job['current'] = ''
        M.geheim_weg(job['ctxg'], job['app'], job['keyId'])   # het geheim van deze migratie weer weghalen
        job['tok'].wis()
        job['sa'] = None


@api('drive.start')
def drive_start(c: Ctx, b: dict) -> dict:
    """{items: [{kind: user|shared, google, label, target (upn of driveId), folder?}]}: migratie starten (achtergrond)."""
    sa = _SLEUTEL.get(c.t.id)
    if not sa:
        raise ApiFout('Laad eerst het sleutelbestand van het Google-serviceaccount.')
    oud = _JOBS.get(c.t.id)
    if oud and oud['state'] == 'bezig':
        raise ApiFout('Er loopt al een migratie bij deze klant.')
    app = M.app_zoek(c)
    if not app:
        raise ApiFout('Maak eerst de tijdelijke migratie-app aan (stap 2).')
    ontbreekt = [r for r in ('Files.ReadWrite.All', 'Sites.ReadWrite.All') if r not in M.toestemming(c, app['appId'])]
    if ontbreekt:
        raise ApiFout(f"De migratie-app heeft nog geen toestemming voor {', '.join(ontbreekt)}. Laat een globale beheerder van de klant de toestemmingslink openen.")
    items = []
    for x in b.get('items') or []:
        if x.get('kind') not in ('user', 'shared') or not x.get('google') or not x.get('target'):
            continue
        items.append({'kind': x['kind'], 'google': str(x['google']), 'target': str(x['target']), 'folder': _veilig(str(x.get('folder') or '')) if x.get('folder') else '',
                      'label': str(x.get('label') or x['google'])[:120], 'state': 'wacht', 'files': 0, 'done': 0, 'skipped': 0, 'failed': 0, 'bytes': 0})
    if not items:
        raise ApiFout('Kies minimaal één gebruiker of gedeelde drive met een doel.')
    geheim, key_id = M.geheim_maak(c, app)
    try:
        tok = M.token_klaar(c.t.id, app['appId'], geheim, ('Files.ReadWrite.All', 'Sites.ReadWrite.All'))
    except Exception:
        M.geheim_weg(c.g, app, key_id)
        raise
    job = {'tid': c.t.id, 'app': app, 'keyId': key_id, 'tok': tok, 'sa': dict(sa), 'items': items, 'errors': [], 'state': 'bezig', 'stop': False,
           'started': datetime.now().strftime('%d-%m %H:%M'), 'ended': '', 'current': '', 'message': '', 'lk': threading.Lock(), 'ctxg': c.g}
    _JOBS[c.t.id] = job
    threading.Thread(target=_draai, args=(job,), daemon=True, name='drive-migratie').start()
    c.L(f'Google Drive-migratie gestart: {len(items)} bron(nen).')
    return {'job': _uit(job)}


@api('drive.job')
def drive_job(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    return {'job': _uit(job) if job else None}


@api('drive.stop')
def drive_stop(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    if job and job['state'] == 'bezig':
        job['stop'] = True
        c.L('Google Drive-migratie wordt gestopt (lopende bestanden worden afgemaakt of afgebroken).')
    return {}
