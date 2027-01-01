"""Gedeeld voor migraties die als app schrijven (v2.90): Google Drive, OneDrive/SharePoint van tenant naar tenant en PST-import.

Microsoft laat GDAP-beheerders niet in OneDrive of in postvakken van gebruikers schrijven. Daarom één tijdelijke app per klant,
'Justdata migratie (tijdelijk)', met toepassingsrechten voor bestanden, sites, gebruikers, mail, agenda en contacten. Toestemming voor
rechten van Microsoft Graph geeft een globale beheerder van de klant (link). Voor OneDrive/SharePoint van tenant naar tenant komt er een
tweede, multi-tenant app 'Justdata migratie bron (alleen lezen)' bij, die in de BRONtenant alleen leesrechten krijgt (toestemmingslink).
Geheimen worden per migratie gemaakt, alleen in het geheugen gebruikt en na afloop verwijderd. Na de migratie: apps verwijderen (knop).
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import requests

from .clients import ApiFout
from .context import Ctx

log = logging.getLogger('m365beheer')
GRAPH_APP = '00000003-0000-0000-c000-000000000000'
DOEL = 'Justdata migratie (tijdelijk)'
OUDE_NAMEN = ('Justdata Drive-migratie',)
BRON = 'Justdata migratie bron (alleen lezen)'
DOEL_ROLLEN = ('Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All', 'Mail.ReadWrite', 'Calendars.ReadWrite', 'Contacts.ReadWrite')
BRON_BESTANDEN = ('Files.Read.All', 'Sites.Read.All', 'User.Read.All')
BRON_ROLLEN = BRON_BESTANDEN + ('Mail.Read', 'Calendars.Read', 'Contacts.Read')   # ook postvakken kopiëren (h_postvakkopie)
STUK = 10 * 1024 * 1024   # veelvoud van 320 KiB (eis van OneDrive)
S = requests.Session()
S.mount('https://', requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=64))
_lk = threading.Lock()


def _graph_rollen(c: Ctx) -> tuple[str, dict]:
    g = c.g.all(f"/servicePrincipals?$filter=appId eq '{GRAPH_APP}'&$select=id,appRoles")[0]
    return g['id'], {r.get('value'): r['id'] for r in g.get('appRoles') or []}


def sp_maak(g, app_id: str, pogingen: int = 12) -> str:
    """Service principal (Enterprise-app) voor een app-ID; bestaat hij al, dan die. Een net aangemaakte app is pas na een paar seconden
    overal bekend ('does not reference a valid application object'): dan even wachten en opnieuw (getest met een echte tenant)."""
    laatste = None
    for poging in range(pogingen):
        l = g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
        if l:
            return l[0]['id']
        try:
            return g.post('/servicePrincipals', {'appId': app_id})['id']
        except ApiFout as e:
            laatste = e
            t = str(e).lower()
            if 'valid application' not in t and 'does not exist' not in t and 'not found' not in t and e.status not in (400, 404):
                raise
            if poging + 1 < pogingen:
                time.sleep(min(10, 2 + poging * 2))
    raise laatste or ApiFout('De Enterprise-app kon niet worden aangemaakt.')


def na_aanmaak(fn):
    """Iets doen met een net aangemaakt object (app, service principal): Microsoft kent het de eerste seconden nog niet overal
    ('does not exist or one of its queried reference-property objects are not present'). Dan even wachten en opnieuw."""
    laatste = None
    for poging in range(12):
        try:
            return fn()
        except ApiFout as e:
            t = str(e).lower()
            if not any(w in t for w in ('does not exist', 'not present', 'valid application', 'valid reference')) and e.status != 404:
                raise
            laatste = e
            time.sleep(min(10, 2 + poging * 2))
    raise laatste


def app_zoek(c: Ctx, bron: bool = False) -> dict | None:
    namen = (BRON,) if bron else (DOEL, *OUDE_NAMEN)
    for n in namen:
        l = c.g.all(f"/applications?$filter=displayName eq '{n}'&$select=id,appId,displayName,requiredResourceAccess")
        if l:
            return l[0]
    return None


def toestemming(c: Ctx, app_id: str) -> list[str]:
    """Welke toepassingsrechten van Graph deze app in DEZE tenant heeft."""
    sp = c.g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
    if not sp:
        return []
    gid, rollen = _graph_rollen(c)
    naam = {v: k for k, v in rollen.items()}
    return [naam.get(x.get('appRoleId')) for x in c.g.all(f"/servicePrincipals/{sp[0]['id']}/appRoleAssignments") if x.get('resourceId') == gid]


def app_maak(c: Ctx, bron: bool = False) -> dict:
    """Migratie-app aanmaken of aanvullen (ontbrekende rechten erbij) en zelf proberen toestemming te geven (lukt meestal niet via GDAP)."""
    gid, rollen = _graph_rollen(c)
    nodig = BRON_ROLLEN if bron else DOEL_ROLLEN
    rra = [{'resourceAppId': GRAPH_APP, 'resourceAccess': [{'id': rollen[r], 'type': 'Role'} for r in nodig]}]
    app = app_zoek(c, bron)
    if not app:
        app = c.g.post('/applications', {'displayName': BRON if bron else DOEL, 'signInAudience': 'AzureADMultipleOrgs' if bron else 'AzureADMyOrg',
                                          'web': {'redirectUris': ['https://office.com']}, 'requiredResourceAccess': rra,
                                          'notes': 'Tijdelijk voor een migratie. Na de migratie verwijderen.'})
        c.L(f"Tijdelijke app '{BRON if bron else DOEL}' aangemaakt.")
    else:
        heeft = {x['id'] for b in app.get('requiredResourceAccess') or [] if b.get('resourceAppId') == GRAPH_APP for x in b.get('resourceAccess') or []}
        if any(rollen[r] not in heeft for r in nodig):
            c.g.patch(f"/applications/{app['id']}", {'requiredResourceAccess': rra})
            if app.get('displayName') in OUDE_NAMEN:
                c.g.patch(f"/applications/{app['id']}", {'displayName': DOEL})
    if not bron:
        sp = c.g.all(f"/servicePrincipals?$filter=appId eq '{app['appId']}'&$select=id")
        sp_id = sp[0]['id'] if sp else sp_maak(c.g, app['appId'])
        al = toestemming(c, app['appId'])
        for r in nodig:
            if r not in al:
                try:
                    na_aanmaak(lambda r=r: c.g.post(f'/servicePrincipals/{gid}/appRoleAssignedTo', {'principalId': sp_id, 'resourceId': gid, 'appRoleId': rollen[r]}))
                except ApiFout:
                    pass   # Graph-toepassingsrechten: alleen een globale beheerder (link)
    return app


def app_weg(c: Ctx, bron: bool = False) -> bool:
    app = app_zoek(c, bron)
    if app:
        c.g.delete(f"/applications/{app['id']}")
        c.L(f"Tijdelijke app '{app.get('displayName')}' verwijderd.")
    return bool(app)


def toestemmingslink(tid: str, app_id: str) -> str:
    return f'https://login.microsoftonline.com/{tid}/adminconsent?client_id={app_id}&redirect_uri=https://office.com'


def status(c: Ctx) -> dict:
    app = app_zoek(c)
    heeft = toestemming(c, app['appId']) if app else []
    return {'app': bool(app), 'appId': (app or {}).get('appId') or '', 'consented': [r for r in DOEL_ROLLEN if r in heeft], 'missing': [r for r in DOEL_ROLLEN if r not in heeft],
            'consentUrl': toestemmingslink(c.t.id, app['appId']) if app else ''}


# ---------------------------------------------------------------- tokens en geheimen
def _jwt_rollen(tok: str) -> list[str]:
    try:
        d = tok.split('.')[1]
        return json.loads(base64.urlsafe_b64decode(d + '=' * (-len(d) % 4))).get('roles') or []
    except (IndexError, ValueError):
        return []


class AppToken:
    """Token voor een app in een tenant (client credentials), vernieuwt zichzelf. Het geheim staat alleen hier in het geheugen."""

    def __init__(self, tid: str, app_id: str, geheim: str):
        self.tid, self.app_id, self._geheim = tid, app_id, geheim
        self._tok, self._tot = '', 0.0
        self._lk = threading.Lock()

    def __call__(self) -> str:
        with self._lk:
            if time.time() < self._tot - 300:
                return self._tok
            try:
                r = S.post(f'https://login.microsoftonline.com/{self.tid}/oauth2/v2.0/token',
                           data={'grant_type': 'client_credentials', 'client_id': self.app_id, 'client_secret': self._geheim, 'scope': 'https://graph.microsoft.com/.default'}, timeout=30)
            except requests.RequestException as e:
                raise ApiFout('Microsoft is even niet te bereiken om de migratie-app aan te melden.') from e
            if r.status_code != 200:
                try:
                    fout = str(r.json().get('error_description') or r.text)[:220]
                except (ValueError, AttributeError):   # geen JSON (storingspagina)
                    fout = r.text[:220]
                if 'AADSTS7000229' in fout or 'AADSTS650051' in fout or 'consent' in fout.lower() or 'AADSTS700016' in fout:
                    raise ApiFout('De migratie-app heeft in deze tenant (nog) geen toestemming. Laat een globale beheerder de toestemmingslink openen.')
                raise ApiFout(f'Aanmelden met de migratie-app lukte niet: {fout}')
            j = r.json()
            self._tok, self._tot = j['access_token'], time.time() + int(j.get('expires_in') or 3600)
            return self._tok

    def rollen(self) -> list[str]:
        return _jwt_rollen(self())

    def wis(self) -> None:
        self._geheim = ''


def geheim_maak(c: Ctx, app: dict, dagen: int = 7) -> tuple[str, str]:
    eind = (datetime.now(timezone.utc) + timedelta(days=dagen)).strftime('%Y-%m-%dT%H:%M:%SZ')
    r = c.g.post(f"/applications/{app['id']}/addPassword", {'passwordCredential': {'displayName': 'Migratie ' + datetime.now().strftime('%d-%m %H:%M'), 'endDateTime': eind}})
    return r.get('secretText') or '', r.get('keyId') or ''


def geheim_weg(g, app: dict, key_id: str) -> None:
    try:
        g.post(f"/applications/{app['id']}/removePassword", {'keyId': key_id})
    except Exception as e:  # noqa: BLE001
        log.info('Geheim migratie-app opruimen: %s', str(e)[:120])


def token_klaar(tid: str, app_id: str, geheim: str, nodig: tuple = ()) -> AppToken:
    """Een nieuw geheim is soms pas na een halve minuut bruikbaar; ook de toestemming kan net gegeven zijn."""
    t = AppToken(tid, app_id, geheim)
    laatste = None
    for _ in range(12):
        try:
            if not nodig or set(nodig) <= set(t.rollen()):
                return t
            laatste = ApiFout(f"De migratie-app mist in deze tenant nog: {', '.join(sorted(set(nodig) - set(t.rollen())))}. Laat een globale beheerder de toestemmingslink openen.")
            t._tot = 0   # noqa: SLF001 - nieuw token ophalen (rechten komen er na toestemming pas in)
        except ApiFout as e:
            laatste = e
        time.sleep(5)
    raise laatste or ApiFout('De migratie-app kon nog niet aanmelden.')


# ---------------------------------------------------------------- Graph met een app-token
def graph(tok, methode: str, url: str, **kw) -> requests.Response:
    """Graph-aanroep met app-token, met wachten bij 429/503 (Retry-After). Valt de verbinding weg, dan lezen en vervangen opnieuw proberen;
    aanmaken (POST) niet: het kan al gelukt zijn en zou dan dubbel komen."""
    h = dict(kw.pop('headers', None) or {})
    r = None
    for poging in range(8):
        h['Authorization'] = 'Bearer ' + tok()
        try:
            r = S.request(methode, url if url.startswith('http') else 'https://graph.microsoft.com/v1.0' + url, headers=h, timeout=(20, 300), **kw)
        except requests.RequestException as e:
            if methode == 'POST' or poging >= 4:
                raise ApiFout('De verbinding met Microsoft viel weg.') from e
            time.sleep(2 ** poging)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(90, int(r.headers.get('Retry-After') or 0) or 2 ** poging))
            continue
        return r
    return r


def alle(tok, url: str) -> list[dict]:
    uit: list = []
    while url:
        r = graph(tok, 'GET', url)
        if r.status_code >= 400:
            raise ApiFout(f'Graph {r.status_code}: {r.text[:200]}', r.status_code)
        j = r.json()
        uit += j.get('value') or []
        url = j.get('@odata.nextLink')
    return uit


def pad_url(drive: str, pad: str) -> str:
    return f'/drives/{drive}/root:/{urllib.parse.quote(pad)}'


def upload(tok, drive: str, pad: str, data: bytes | None, stroom, grootte: int, mtime: str | None, ctime: str | None = None, stop=lambda: False) -> int:
    """Bestand in OneDrive/SharePoint zetten (vervangen als het er al is). data = alles in het geheugen (klein), of stroom = iterator
    met stukken (groot). Datums blijven behouden. Geeft het aantal bytes."""
    fsi = {k: v for k, v in (('lastModifiedDateTime', mtime), ('createdDateTime', ctime)) if v}
    if data is not None and len(data) <= 4 * 1024 * 1024:
        u = graph(tok, 'PUT', f'{pad_url(drive, pad)}:/content', data=data, headers={'Content-Type': 'application/octet-stream'})
        if u.status_code >= 400:
            raise ApiFout(f'OneDrive {u.status_code}: {u.text[:160]}')
        if fsi:
            graph(tok, 'PATCH', f"/drives/{drive}/items/{u.json()['id']}", json={'fileSystemInfo': fsi})
        return len(data)
    s = graph(tok, 'POST', f'{pad_url(drive, pad)}:/createUploadSession', json={'item': {'@microsoft.graph.conflictBehavior': 'replace', **({'fileSystemInfo': fsi} if fsi else {})}})
    if s.status_code >= 400:
        raise ApiFout(f'OneDrive {s.status_code}: {s.text[:160]}')
    url = s.json()['uploadUrl']
    bron = iter([data]) if data is not None else stroom
    totaal = len(data) if data is not None else grootte
    n, buf = 0, b''

    def zend(deel: bytes) -> None:
        for poging in range(6):
            try:
                u = S.put(url, data=deel, headers={'Content-Range': f'bytes {n}-{n + len(deel) - 1}/{totaal}', 'Content-Length': str(len(deel))}, timeout=(20, 300))
                if u.status_code in (200, 201, 202):
                    return
            except requests.RequestException:
                pass
            time.sleep(2 ** poging)
        raise ApiFout('Uploaden mislukt (verbinding).')
    for blok in bron:
        buf += blok
        while len(buf) >= STUK:
            deel, buf = buf[:STUK], buf[STUK:]
            zend(deel)
            n += len(deel)
            if stop():
                S.delete(url, timeout=20)
                return n
    if buf:
        zend(buf)
        n += len(buf)
    return n
