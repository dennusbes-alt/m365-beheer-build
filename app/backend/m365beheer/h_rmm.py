"""Datto RMM (API v2): na een nieuwe klant uit Sales direct de site in Datto RMM aanmaken.

- Koppeling (alleen app-beheerder): platform-URL (bij Justdata: https://pinotage-api.centrastage.net), API key en API secret van een RMM-gebruiker
  (Setup > Users > Generate API Keys). Gedeeld via de verborgen SharePoint-lijst ('datto-rmm'), nooit in logboek of code.
- Token: POST {url}/auth/oauth/token, Basic public-client:public, grant_type=password, username=key, password=secret (100 uur geldig).
- Site: PUT {url}/api/v2/site {name, description, notes, onDemand, splashtopAutoInstall}; eerst controleren of de naam al bestaat
  (GET /api/v2/account/sites?siteName=..., terugval: alle sites per pagina van 250).
Rate limit: 600 opvragingen en 100 wijzigingen per minuut per account. NIET getest met een echte Datto RMM.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import requests

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder, is_sales

log = logging.getLogger('m365beheer')
PLATFORMS = ['pinotage', 'merlot', 'concord', 'vidal', 'zinfandel', 'syrah']
_TOKEN: dict = {}
_lock = threading.Lock()
_S = requests.Session()
# Datto staat per account 100 wijzigingen per minuut toe (alle collega's en consoles samen). Wie doorgaat krijgt 429 en daarna een tijdelijke
# blokkade (403). De eerste SCHRIJF_VRIJ in een minuut gaan direct, daarna een per SCHRIJF_TUSSEN seconden: een losse actie merkt daar niets van.
SCHRIJF_VRIJ, SCHRIJF_TUSSEN = 30, 1.0
_SCHRIJF: list[float] = []
_SCHRIJF_LOCK = threading.Lock()
WEG = 503   # status van ApiFout als Datto RMM zelf niet te bereiken is


def _schrijfrem() -> None:
    with _SCHRIJF_LOCK:
        nu = time.time()
        _SCHRIJF[:] = [t for t in _SCHRIJF if nu - 60 < t < nu + 60]
        plek = nu if len(_SCHRIJF) < SCHRIJF_VRIJ else max(nu, _SCHRIJF[-1] + SCHRIJF_TUSSEN)
        _SCHRIJF.append(plek)
    if plek > nu:
        time.sleep(plek - nu)


def _sleutels() -> dict | None:
    w = GEDEELD.lees_raw('datto-rmm', 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if d and d.get('url') and d.get('key') and d.get('secret') else None


def _url(u: str) -> str:
    u = str(u or '').strip().rstrip('/')
    if u.lower() in PLATFORMS:
        u = f'https://{u.lower()}-api.centrastage.net'
    if not re.fullmatch(r'https://[a-z]+-api\.centrastage\.net', u):
        raise ApiFout('Vul de API URL van Datto RMM in, bijvoorbeeld https://pinotage-api.centrastage.net (staat bij Setup > Users > API Keys).')
    return u


def _token(sl: dict, vers: bool = False) -> str:
    with _lock:
        if not vers and _TOKEN.get('key') == sl['key'] and _TOKEN.get('tot', 0) > time.time() + 300:
            return _TOKEN['token']
        try:
            r = _S.post(sl['url'] + '/auth/oauth/token', auth=('public-client', 'public'),
                        data={'grant_type': 'password', 'username': sl['key'], 'password': sl['secret']}, timeout=30)
        except requests.RequestException as e:   # nog niets verstuurd
            log.info('Datto RMM niet bereikbaar bij het aanmelden: %s', type(e).__name__)
            raise ApiFout('Datto RMM is nu niet bereikbaar. Controleer de internetverbinding en probeer het opnieuw.', WEG) from None
        if r.status_code in (400, 401):
            raise ApiFout('Datto RMM weigert de API key/secret (controleer of API-toegang aan staat en of de sleutels kloppen).', r.status_code)
        if r.status_code >= 400:
            raise ApiFout(f'Datto RMM-aanmelding mislukt ({r.status_code}).', r.status_code)
        try:
            j = r.json()
            _TOKEN.update(key=sl['key'], token=j['access_token'], tot=time.time() + int(j.get('expires_in') or 360000))
        except (ValueError, KeyError, TypeError):
            raise ApiFout('Datto RMM gaf een onleesbaar antwoord bij het aanmelden. Probeer het opnieuw.', WEG) from None
        return _TOKEN['token']


def _req(methode: str, pad: str, sl: dict | None = None, **kw):
    sl = sl or _sleutels()
    if not sl:
        raise ApiFout('Datto RMM is nog niet gekoppeld (Beheer > Instellingen).')
    lezen, storing = methode == 'GET', 0
    poging = 0
    while True:
        token = _token(sl, vers=poging > 0)
        if not lezen:
            _schrijfrem()
        try:
            r = _S.request(methode, sl['url'] + pad, headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}, timeout=60, **kw)
        except requests.RequestException as e:
            log.info('Datto RMM niet bereikbaar (%s %s): %s', methode, pad.split('?')[0], type(e).__name__)
            storing += 1
            if lezen and storing < 2:   # lezen mag nog een keer; een opdracht nooit vanzelf herhalen (die kan al aangekomen zijn)
                time.sleep(1)
                continue
            raise ApiFout('Datto RMM is nu niet bereikbaar. Controleer de internetverbinding en probeer het opnieuw.' if lezen else
                          'Datto RMM gaf geen antwoord. Kijk eerst in Datto RMM of de opdracht is aangekomen voordat je hem opnieuw geeft.', WEG) from None
        if r.status_code == 401 and poging == 0:
            poging += 1
            continue
        break
    if r.status_code == 429:
        raise ApiFout('Datto RMM: te veel aanvragen; probeer het over een minuut opnieuw.', 429)
    if r.status_code >= 400:
        raise ApiFout(f'Datto RMM {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        raise ApiFout('Datto RMM gaf een onleesbaar antwoord. Probeer het opnieuw.', WEG) from None


def _bestaat(naam: str, sl=None) -> dict | None:
    """Site met (vrijwel) dezelfde naam, om dubbele sites te voorkomen."""
    plat = re.sub(r'[^a-z0-9]', '', naam.lower())
    try:
        j = _req('GET', '/api/v2/account/sites', sl, params={'siteName': naam, 'max': 250})
        kandidaten = j.get('sites') or []
    except ApiFout:
        kandidaten, pagina = [], 0
        while pagina < 40:
            j = _req('GET', '/api/v2/account/sites', sl, params={'max': 250, 'page': pagina})
            kandidaten += j.get('sites') or []
            if not (j.get('pageDetails') or {}).get('nextPageUrl'):
                break
            pagina += 1
    return next((s for s in kandidaten if re.sub(r'[^a-z0-9]', '', str(s.get('name') or '').lower()) == plat), None)


@api('rmm.status')
def rmm_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    sl = _sleutels()
    return {'configured': bool(sl), 'url': sl['url'] if sl and is_beheerder(c.staat) else '', 'admin': is_beheerder(c.staat)}


@api('rmm.keys.set')
def rmm_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    sl = {'url': _url(b.get('url')), 'key': str(b.get('key') or '').strip(), 'secret': str(b.get('secret') or '').strip()}
    if not sl['key'] or not sl['secret']:
        raise ApiFout('Vul de API key en het API secret in.')
    _token(sl, vers=True)                      # controleren voordat het wordt opgeslagen
    _req('GET', '/api/v2/account', sl)
    GEDEELD.schrijf_raw('datto-rmm', json.dumps(sl))
    _APP_CACHE.clear()   # geen apparaten van een vorig account
    c.L('Datto RMM gekoppeld (gedeeld).')
    return {'configured': True}


@api('rmm.keys.delete')
def rmm_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    GEDEELD.schrijf_raw('datto-rmm', None)
    _TOKEN.clear()
    _APP_CACHE.clear()
    return {'configured': False}


@api('rmm.site.nieuw')
def rmm_site_nieuw(c: Ctx, b: dict) -> dict:
    """Site in Datto RMM voor een (nieuwe) klant. Sales en app-beheerder."""
    _zet_auth(c)
    if not (is_sales(c.staat) or is_beheerder(c.staat)):
        raise ApiFout('Alleen sales en de app-beheerder maken sites in Datto RMM.')
    naam = str(b.get('name') or '').strip()
    if len(naam) < 2:
        raise ApiFout('Geen klantnaam.')
    bestaand = _bestaat(naam)
    if bestaand:
        return {'exists': True, 'site': {'uid': bestaand.get('uid'), 'name': bestaand.get('name'), 'url': bestaand.get('portalUrl') or ''}}
    body = {'name': naam[:100], 'description': str(b.get('description') or '')[:500], 'notes': str(b.get('notes') or '')[:500],
            'onDemand': False, 'splashtopAutoInstall': bool(b.get('splashtop', False))}
    s = _req('PUT', '/api/v2/site', json=body)
    _site_erbij(s, naam)
    c.L(f'Site {naam} aangemaakt in Datto RMM.')
    return {'exists': False, 'site': {'uid': s.get('uid'), 'name': s.get('name') or naam, 'url': s.get('portalUrl') or ''}}


def vergeet() -> None:
    _TOKEN.clear()


# ================================================================ apparaten en meekijken (v2.39)
# Apparaten: GET /api/v2/account/devices (pagina's van 250, pageDetails.nextPageUrl), detail GET /api/v2/device/{uid}.
# Veldnamen van het Device-object staan in de openbare beschrijving (zie h_rmminfo); _v accepteert ook oudere namen. Bedrijf = Autotask-koppeling van de site (autotaskCompanyId/Name
# als die bestaat), anders Autotask-bedrijf met dezelfde naam als de site.
# Meekijken: web remote van Datto in een eigen venster van de app (VENSTER, gezet door main.py). Sluit de medewerker dat venster,
# dan is de sessie klaar: tijd = duur van de sessie, per kwartier naar boven (zoals alle tijd), omschrijving door de medewerker,
# daarna afronden (Complete / Ready to Invoice) of open laten. Zonder eigen venster (browser): handmatig 'Klaar met meekijken'.
VENSTER = None          # main.py: fn(url, titel, bij_sluiten) -> opent een venster
_SESSIES: dict = {}
_VENSTERS: dict = {}   # sessie-id -> meekijkvenster (om web remote opnieuw te openen)
_VELDEN_GELOGD: set = set()
_APP_CACHE: dict = {}


def _v(d: dict, *namen, standaard=None):
    for n in namen:
        w = d.get(n)
        if w not in (None, ''):
            return w
    return standaard


def _log_velden(soort: str, d: dict) -> None:
    if soort not in _VELDEN_GELOGD and d:
        _VELDEN_GELOGD.add(soort)
        log.info('Datto RMM-%s: velden %s', soort, sorted(d.keys()))


def _alles(pad: str, sleutel: str, max_pag: int = 60) -> list[dict]:
    uit, pagina = [], 0
    while pagina < max_pag:
        j = _req('GET', pad, params={'max': 250, 'page': pagina})
        uit += j.get(sleutel) or []
        if not (j.get('pageDetails') or {}).get('nextPageUrl'):
            break
        pagina += 1
    return uit


_DEV_SLOT = __import__('threading').Lock()


def _apparaten(vers: bool = False) -> list[dict]:
    """Alle apparaten. Tot 2 minuten oud: direct; tot 8 uur oud: direct en op de achtergrond verversen (v2.86: was een uur, daarna
    wachtte elke eerste klik 15-30 s op Datto); anders ophalen."""
    item = _APP_CACHE.get('dev')
    oud = time.time() - item[0] if item else None
    if item and not vers and oud < 40:   # v2.126.4: online/offline moet snel kloppen (scherm vraagt elke 30 s)
        return item[1]
    if item and not vers and oud < 8 * 3600:
        if not _APP_CACHE.get('devBezig'):
            _APP_CACHE['devBezig'] = True
            import threading
            threading.Thread(target=_apparaten_stil, daemon=True, name='apparaten').start()
        return item[1]
    with _DEV_SLOT:
        n = _APP_CACHE.get('dev')
        if n and n is not item:   # een ander verzoek haalde ze net op
            return n[1]
        ruw = _alles('/api/v2/account/devices', 'devices')
        if ruw:
            _log_velden('apparaat', ruw[0])
        uit = [_vorm(d) for d in ruw if d.get('deleted') is not True]   # in Datto verwijderd: niet meer tonen
        _APP_CACHE['dev'] = (time.time(), uit)
        return uit


def _apparaten_stil() -> None:
    from .clients import achtergrond
    try:
        with achtergrond():
            _apparaten(True)
    except Exception as e:  # noqa: BLE001
        log.info('Apparaten verversen: %s', str(e)[:120])
    finally:
        _APP_CACHE['devBezig'] = False


def _vorm(d: dict) -> dict:
    av = d.get('antivirus') if isinstance(d.get('antivirus'), dict) else {}
    pm = d.get('patchManagement') if isinstance(d.get('patchManagement'), dict) else {}
    soort = d.get('deviceType') if isinstance(d.get('deviceType'), dict) else {}
    return {'uid': _v(d, 'uid', 'deviceUid'), 'id': _v(d, 'id'), 'name': _v(d, 'hostname', 'deviceName', 'name', standaard=''),
            'description': _v(d, 'description', standaard=''), 'user': _v(d, 'lastLoggedInUser', 'lastUser', standaard=''),
            'site': _v(d, 'siteName', standaard=''), 'siteUid': _v(d, 'siteUid', standaard=''), 'online': bool(_v(d, 'online', standaard=False)),
            'lastSeen': _v(d, 'lastSeen', 'lastSeenDate', standaard=''), 'os': _v(d, 'operatingSystem', 'os', standaard=''),
            'type': soort.get('category') or soort.get('type') or _v(d, 'deviceClass', standaard=''), 'ip': _v(d, 'intIpAddress', 'internalIp', standaard=''),
            'extIp': _v(d, 'extIpAddress', 'externalIp', standaard=''), 'av': av.get('antivirusProduct') or av.get('antivirusStatus') or '',
            'avStatus': av.get('antivirusStatus') or '', 'patch': pm.get('patchStatus') or '', 'patchPend': pm.get('patchesApprovedPending') or 0, 'patchNot': pm.get('patchesNotApproved') or 0, 'reboot': bool(_v(d, 'rebootRequired', standaard=False)),
            'portal': _v(d, 'portalUrl', standaard=''), 'remote': _v(d, 'webRemoteUrl', 'remoteUrl', standaard=''), 'domain': _v(d, 'domain', standaard=''),
            'warranty': _v(d, 'warrantyDate', standaard=''), 'created': _v(d, 'creationDate', standaard=''),
            'patchIn': pm.get('patchesInstalled') or 0, 'cls': _v(d, 'deviceClass', standaard=''), 'rebooted': _v(d, 'lastReboot', standaard='')}


def _laatst(w) -> str:
    """lastSeen kan een epoch in milliseconden of een datum zijn."""
    try:
        if isinstance(w, (int, float)) or str(w).isdigit():
            from datetime import datetime
            return datetime.fromtimestamp(int(w) / 1000).strftime('%d-%m-%Y %H:%M')
    except (ValueError, OSError):
        pass
    return str(w or '')[:16].replace('T', ' ')


def _dagen_weg(d: dict) -> int | None:
    """Hoeveel dagen niet gezien (online = 0). Nooit gezien: vanaf het toevoegen aan Datto. None = Datto geeft geen datum."""
    from datetime import datetime, timezone
    if d['online']:
        return 0
    for w in (d['lastSeen'], d.get('created')):
        try:
            if isinstance(w, (int, float)) or str(w or '').isdigit():
                sec = int(w) / 1000
            elif w:
                t = datetime.fromisoformat(str(w).replace('Z', '+00:00'))
                sec = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
            else:
                continue
        except (ValueError, OSError, OverflowError):
            continue
        if sec > 0:
            return max(0, int((time.time() - sec) // 86400))
    return None


def _sites() -> dict:
    """Datto-sites. Tot 15 min oud: direct; tot 8 uur oud: direct en op de achtergrond verversen; anders ophalen."""
    item = _APP_CACHE.get('sites')
    if item and time.time() - item[0] < 900:
        return item[1]
    if item and time.time() - item[0] < 8 * 3600:
        if not _APP_CACHE.get('sitesBezig'):
            _APP_CACHE['sitesBezig'] = True
            import threading

            def stil() -> None:
                from .clients import achtergrond
                try:
                    with achtergrond():
                        _sites_ophalen()
                except Exception as e:  # noqa: BLE001
                    log.info('Sites verversen: %s', str(e)[:120])
                finally:
                    _APP_CACHE['sitesBezig'] = False
            threading.Thread(target=stil, daemon=True, name='sites').start()
        return item[1]
    return _sites_ophalen()


def _sites_ophalen() -> dict:
    ruw = _alles('/api/v2/account/sites', 'sites', 20)
    if ruw:
        _log_velden('site', ruw[0])
    uit = {s.get('uid'): s for s in ruw}
    _APP_CACHE['sites'] = (time.time(), uit)
    return uit


def vergeet_sites() -> None:
    """Na een wijziging van een site: de lijst de volgende keer vers ophalen."""
    _APP_CACHE.pop('sites', None)


def _site_erbij(s: dict, naam: str) -> None:
    """Een net gemaakte site meteen in de bekende lijst: Datto toont hem soms pas later, en de lijst wordt tot 8 uur onthouden."""
    item = _APP_CACHE.get('sites')
    if item and s.get('uid'):
        item[1][s['uid']] = {**s, 'name': s.get('name') or naam}


def site_van(uid: str) -> dict | None:
    """Een Datto-site uit de bekende lijst; staat hij er niet in, dan de lijst een keer vers ophalen."""
    return _sites().get(uid) or _sites_ophalen().get(uid)


_RUIS = {'bv', 'b', 'v', 'nv', 'vof', 'holding', 'groep', 'group', 'de', 'het', 'the'}


def naam_woorden(t: str) -> set[str]:
    """Betekenisvolle woorden van een bedrijfsnaam: & = en, zonder B.V./groep/lidwoorden, kleine letters."""
    t = re.sub(r'\band\b', ' en ', str(t or '').lower().replace('&', ' en ').replace('+', ' en '))
    return {w for w in re.findall(r'[a-z0-9]+', t) if w not in _RUIS}


def zelfde_naam(a: str, b: str) -> bool:
    """'Jansen en Zn' = 'Jansen & Zn Installatie', 'Bakker groep' = 'Bakker Groep B.V.': alle woorden van de kortste naam staan in de andere."""
    x, y = naam_woorden(a), naam_woorden(b)
    if not x or not y:
        return False
    # aan elkaar of los geschreven: 'Jansenzorg B.V.' = 'Jansen Zorg B.V.', 'BakkerTechniek' = 'Bakker techniek'
    za = ''.join(w for w in re.findall(r'[a-z0-9]+', re.sub(r'\band\b', ' en ', str(a or '').lower().replace('&', ' en '))) if w not in _RUIS)
    zb = ''.join(w for w in re.findall(r'[a-z0-9]+', re.sub(r'\band\b', ' en ', str(b or '').lower().replace('&', ' en '))) if w not in _RUIS)
    if za and za == zb:
        return True
    k, l_ = (x, y) if len(x) <= len(y) else (y, x)
    return k <= l_


def _bedrijf(site_uid: str, site_naam: str) -> dict | None:
    """Autotask-bedrijf bij een Datto-site (bedrijfstoewijzing in Datto RMM), anders op naam."""
    from . import h_autotask as A
    s = _sites().get(site_uid) or {}
    cid = s.get('autotaskCompanyId', s.get('psaCompanyId'))
    naam = _v(s, 'autotaskCompanyName', standaard='') or site_naam
    if cid not in (None, ''):   # 0 = intern bedrijf (bijv. Justdata)
        return {'id': int(cid), 'name': naam}
    sleutel = ('bedrijf', naam.lower())
    if sleutel in _APP_CACHE:
        return _APP_CACHE[sleutel]
    from .h_management import alle_bedrijven
    alle = alle_bedrijven(A._at())   # uit het geheugen: nooit een Autotask-aanvraag per klant
    laag = naam.strip().lower()
    r = [(i, n) for i, n in alle.items() if n.strip().lower() == laag] or [(i, n) for i, n in alle.items() if n.lower().startswith(laag[:30])]
    if len(r) != 1:   # andere schrijfwijze (bijv. 'Jansen en Zn' = 'Jansen & Zn Installatie')
        r = [(i, n) for i, n in alle.items() if zelfde_naam(naam, n)]
    b = {'id': r[0][0], 'name': r[0][1] or naam} if len(r) == 1 else None
    _APP_CACHE[sleutel] = b
    return b


@api('rmm.apparaten')
def rmm_apparaten(c: Ctx, b: dict) -> dict:
    """Zoeken op apparaatnaam, ingelogde gebruiker, omschrijving, site of IP; optioneel alleen één site."""
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'devices': []}
    q = str(b.get('q') or '').strip().lower()
    lijst = _apparaten(bool(b.get('fresh')))
    if b.get('siteUid'):
        lijst = [d for d in lijst if d['siteUid'] == b['siteUid']]
    if b.get('company'):   # vanuit een ticket: eerst de apparaten van die klant (site met dezelfde naam)
        plat = re.sub(r'[^a-z0-9]', '', str(b['company']).lower())[:12]
        van_klant = [d for d in lijst if plat and plat in re.sub(r'[^a-z0-9]', '', d['site'].lower())]
        lijst = van_klant or lijst
    if q:
        woorden = q.split()
        lijst = [d for d in lijst if all(w in f"{d['name']} {d['user']} {d['description']} {d['site']} {d['ip']} {d['extIp']}".lower() for w in woorden)]
    lijst = sorted(lijst, key=lambda d: (not d['online'], d['name'].lower()))
    max_ = 5000 if b.get('all') else 200   # tabblad Apparaten: alles (gegroepeerd per klant); kiezen vanuit een ticket: de eerste 200
    return {'configured': True, 'total': len(lijst), 'devices': [{**d, 'lastSeen': _laatst(d['lastSeen']), 'seenDays': _dagen_weg(d), 'created': _laatst(d.get('created'))[:10], 'warranty': _laatst(d.get('warranty'))[:10], 'rebooted': _laatst(d.get('rebooted'))} for d in lijst[:max_]],
            'cleanupSite': OPRUIM_SITE}


@api('rmm.apparaat')
def rmm_apparaat(c: Ctx, b: dict) -> dict:
    """Basisinformatie van één apparaat, met het Autotask-bedrijf (voor het ticket)."""
    _zet_auth(c)
    uid = str(b['uid'])
    try:
        ruw = _req('GET', f'/api/v2/device/{uid}')
        _log_velden('apparaat-detail', ruw)
        d = _vorm(ruw)
        item = _APP_CACHE.get('dev')   # v2.126.4: de lijst meteen dezelfde online-stand geven
        if item:
            for x in item[1]:
                if x['uid'] == uid:
                    x.update(online=d['online'], lastSeen=d['lastSeen'] or x['lastSeen'], user=d['user'] or x['user'])
    except ApiFout:
        d = next((x for x in _apparaten() if x['uid'] == uid), None)
        if not d:
            raise
    try:
        bedr = _bedrijf(d['siteUid'], d['site'])
    except ApiFout:
        bedr = None
    return {'device': {**d, 'lastSeen': _laatst(d['lastSeen'])}, 'company': bedr, 'window': VENSTER is not None}


def _remote_url(d: dict) -> str:
    if d.get('remote'):
        return d['remote']
    if d.get('portal'):
        return d['portal']
    sl = _sleutels() or {}
    return sl.get('url', '').replace('-api.', '.')   # portal van het platform, bijv. pinotage.centrastage.net


@api('rmm.ticket')
def rmm_ticket(c: Ctx, b: dict) -> dict:
    """Ticket voor het meekijken (bedrijf uit Datto RMM, contactpersoon, onderwerp, korte beschrijving). Geen kwartier vooraf:
    de tijd komt uit de sessie."""
    from . import h_autotask as A
    _zet_auth(c)
    from .h_autotask import _heeft_bedrijf
    titel = str(b.get('title') or '').strip()
    if not _heeft_bedrijf(b) or not titel:
        raise ApiFout('Kies het bedrijf en vul het onderwerp in.')
    at = A._at()
    t = A._nieuw_ticket(at, int(b['companyId']), titel[:250], str(b.get('description') or '').strip() or titel, A._ik(at), A._instellingen(),
                        int(b['contactId']) if b.get('contactId') else None)
    c.L(f"Ticket {t['number']} aangemaakt voor meekijken: {titel}.")
    return {'ticket': t}


@api('rmm.sessie.start')
def rmm_sessie_start(c: Ctx, b: dict) -> dict:
    """{uid, ticketId, ticketNumber, title, company}: web remote openen en de sessie starten."""
    import uuid
    from datetime import datetime
    _zet_auth(c)
    zonder = bool(b.get('noTicket')) and not b.get('ticketId')   # v2.170: mag iedereen; staat in het logboek (h_logboek.zonder_ticket)
    if not zonder and not b.get('ticketId'):
        raise ApiFout('Kies eerst het ticket (bestaand of nieuw).')
    d = next((x for x in _apparaten() if x['uid'] == str(b['uid'])), None) or {'uid': str(b['uid']), 'name': str(b.get('name') or 'apparaat')}
    sid = uuid.uuid4().hex[:10]
    s = {'id': sid, 'uid': d['uid'], 'device': d.get('name'), 'ticketId': None if zonder else int(b['ticketId']), 'ticketNumber': '' if zonder else str(b.get('ticketNumber') or ''), 'noTicket': zonder,
         'title': str(b.get('title') or ''), 'company': str(b.get('company') or ''), 'start': datetime.now().isoformat(timespec='seconds'), 'end': None,
         'window': VENSTER is not None}
    if not zonder:   # liep er al een timer op dit ticket? Dan blijft die altijd staan, ook bij een heel korte sessie
        from .h_ticketlog import klok_sec, _klok_sleutel
        s['klokVooraf'] = klok_sec(_klok_sleutel('ticket', int(b['ticketId']))) is not None
    try:   # altijd de actuele web remote-link van dit apparaat (webRemoteUrl), niet de algemene portal
        vers = _vorm(_req('GET', f"/api/v2/device/{d['uid']}"))
        d = {**d, 'remote': vers.get('remote') or d.get('remote'), 'portal': vers.get('portal') or d.get('portal')}
    except ApiFout as e:
        log.info('Meekijken: apparaat opnieuw ophalen mislukt (%s)', e)
    url = _remote_url(d)
    log.info('Meekijken: %s', 'web remote van het apparaat' if d.get('remote') else 'GEEN webRemoteUrl, apparaatpagina/portal gebruikt')
    s['url'] = url
    if b.get('browser'):   # keuze van de medewerker: in de eigen browser (sneller, Datto-login van de browser)
        s['window'] = False
    if VENSTER is not None and not b.get('browser'):
        def klaar() -> None:
            _VENSTERS.pop(sid, None)
            if s.get('naarBrowser'):   # venster dicht omdat de sessie naar de browser ging: sessie loopt door
                return
            if not s['end']:
                s['end'] = datetime.now().isoformat(timespec='seconds')
        _VENSTERS[sid] = VENSTER(url, f"Meekijken: {d.get('name')} ({s['company'] or 'Datto RMM'})", klaar)
    else:
        API['open.url'](c, {'url': url})
    _SESSIES[sid] = s   # pas als het venster of de browser echt open is: anders telt er een sessie die nooit is begonnen
    c.L(f"Meekijken gestart op {d.get('name')}" + (' zonder ticket.' if zonder else f" voor ticket {s['ticketNumber']}."))
    return {'session': s, 'url': url}


@api('rmm.sessie.opnieuw')
def rmm_sessie_opnieuw(c: Ctx, b: dict) -> dict:
    """Web remote van het apparaat opnieuw laden (bijv. na inloggen bij Datto op de startpagina beland)."""
    _zet_auth(c)
    s = _SESSIES.get(str(b.get('id')))
    if not s or not s.get('url'):
        raise ApiFout('Deze meekijksessie is niet (meer) bekend.')
    w = _VENSTERS.get(s['id'])
    if w is not None:
        try:
            w.load_url(s['url'])
            w.show()
            return {}
        except Exception as e:  # noqa: BLE001 - venster al dicht
            log.info('Meekijkvenster opnieuw laden: %s', e)
    API['open.url'](c, {'url': s['url']})
    return {}


@api('rmm.sessie.browser')
def rmm_sessie_browser(c: Ctx, b: dict) -> dict:
    """Lopende sessie verder in de eigen browser (Edge/Chrome): sneller dan het venster van de app. De tijd loopt door;
    afronden met 'Klaar' in de app."""
    _zet_auth(c)
    s = _SESSIES.get(str(b.get('id')))
    if not s or not s.get('url'):
        raise ApiFout('Deze meekijksessie is niet (meer) bekend.')
    s['naarBrowser'] = True
    s['window'] = False
    API['open.url'](c, {'url': s['url']})
    w = _VENSTERS.pop(s['id'], None)
    if w is not None:
        try:
            w.destroy()
        except Exception as e:  # noqa: BLE001 - al dicht
            log.info('Meekijkvenster sluiten: %s', e)
    return {'session': s}


def _afsluiten(c: Ctx, s: dict) -> dict:
    """Sessie klaar (Klaar in de balk of venster dicht). Tijd boeken gaat ALTIJD via de timer van het ticket (de enige tijdregistratie):
    de timer gaat op pauze en de medewerker boekt hem in de timerstrook. Korter dan een minuut, er liep vooraf geen timer en er is
    verder niets op het ticket gedaan (bijv. venster meteen dicht, niet bij Datto ingelogd): timer weg, er is niets te boeken
    (h_ticketlog.werk_einde, gelijk aan de console). Daarna is de sessie overal weg."""
    from datetime import datetime
    from .h_ticketlog import werk_einde
    if not s['end']:
        s['end'] = datetime.now().isoformat(timespec='seconds')
    _SESSIES.pop(s['id'], None)
    w = _VENSTERS.pop(s['id'], None)
    if w is not None:
        try:
            w.destroy()
        except Exception:  # noqa: BLE001 - al dicht
            pass
    sec = (datetime.fromisoformat(s['end']) - datetime.fromisoformat(s['start'])).total_seconds()
    timer = ''
    if s.get('ticketId') and not s.get('noTicket'):
        try:
            timer = werk_einde(c, s['ticketId'], sec, bool(s.get('klokVooraf')))
        except Exception as e:  # noqa: BLE001
            log.info('Meekijken klaar: timer %s: %s', s.get('ticketNumber'), e)
    c.L(f"Meekijken op {s.get('device')} klaar na {round(sec / 60)} min" + (f" (ticket {s['ticketNumber']}, tijd op de timer)." if timer == 'pauze' else '.'))
    return {'id': s['id'], 'device': s.get('device'), 'ticketNumber': s.get('ticketNumber') or '', 'noTicket': bool(s.get('noTicket')),
            'minutes': round(sec / 60, 1), 'timer': timer}


def _timerstand(s: dict) -> dict:
    """D7: wat de timer van het ticket echt telt (dat wordt geboekt) en of hij loopt: een actie op een ander ticket pauzeert hem."""
    if not s.get('ticketId') or s.get('noTicket'):
        return {}
    from .h_ticketlog import _K, _klok_sleutel, klok_sec
    k = _klok_sleutel('ticket', s['ticketId'])
    sec = klok_sec(k)
    return {'timerMin': round(sec / 60, 1) if sec is not None else None, 'timerLoopt': bool((_K.get(k) or {}).get('run'))}


@api('rmm.sessies')
def rmm_sessies(c: Ctx, b: dict) -> dict:
    """Lopende meekijksessies voor de balk onderin. Sessies waarvan het venster dicht is, worden hier afgesloten (timer op pauze) en
    eenmalig in 'klaar' teruggegeven. Bron is altijd de backend: na herladen van de interface klopt de balk dus vanzelf."""
    from datetime import datetime
    klaar = [_afsluiten(c, s) for s in list(_SESSIES.values()) if s['end']]
    nu = datetime.now()
    return {'items': [{**s, 'minutes': round((nu - datetime.fromisoformat(s['start'])).total_seconds() / 60, 1), **_timerstand(s)} for s in _SESSIES.values()],
            'klaar': klaar}


@api('rmm.sessie.stop')
def rmm_sessie_stop(c: Ctx, b: dict) -> dict:
    """Klaar met meekijken (knop in de balk): sessie weg, timer van het ticket op pauze."""
    s = _SESSIES.get(str(b.get('id')))
    if not s:
        return {'klaar': None}
    return {'klaar': _afsluiten(c, s)}


# ================================================================ bulkacties op apparaten (v2.52)
# De Datto RMM API (OpenAPI van het platform, /api/v3/api-docs/Datto-RMM) kent GEEN verwijderen van apparaten of sites.
# Wel: apparaat naar een andere site verplaatsen (PUT /v2/device/{uid}/site/{siteUid}) en een site aanmaken/bijwerken.
# 'Uit RMM halen' = naar de site 'Te verwijderen (Justdata beheer)' verplaatsen; daar verwijder je ze in de portal in één keer.
OPRUIM_SITE = 'Te verwijderen (Justdata beheer)'


@api('rmm.sites')
def rmm_sites(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'sites': sorted([{'uid': s.get('uid'), 'name': s.get('name') or '', 'devices': (s.get('devicesStatus') or {}).get('numberOfDevices')}
                             for s in _sites().values() if s.get('uid')], key=lambda x: x['name'].lower())}


def _verplaats(uids: list[str], site_uid: str, site_naam: str = '', mislukt: list | None = None) -> tuple[int, list[str]]:
    """Apparaten naar een andere site. De bekende lijst wordt ter plekke bijgewerkt (geen nieuwe opvraging per portie)."""
    ok, fouten, klaar = 0, [], False
    bekend = {d['uid']: d for d in (_APP_CACHE.get('dev') or (0, []))[1]}
    for u in uids:
        naam = (bekend.get(u) or {}).get('name') or u
        for poging in range(4):
            try:
                _req('PUT', f'/api/v2/device/{u}/site/{site_uid}')
                ok += 1
                if u in bekend:
                    log.info('Datto RMM: %s van site %s naar %s', naam, bekend[u]['site'], site_naam or site_uid)
                    bekend[u].update(siteUid=site_uid, site=site_naam or bekend[u]['site'])
                break
            except Exception as e:  # noqa: BLE001
                if getattr(e, 'status', 0) == 429 and poging < 3:   # Datto staat een beperkt aantal aanvragen per minuut toe
                    time.sleep(20)
                    continue
                fouten.append(f'{naam}: {str(e)[:120]}')
                if mislukt is not None:
                    mislukt.append(u)
                if getattr(e, 'status', 0) in (403, 429):   # Datto laat niets meer toe: doorgaan maakt de blokkade alleen langer
                    over = uids[uids.index(u) + 1:]
                    if over:
                        fouten.append(f'gestopt, {len(over)} apparaat/apparaten niet verplaatst: Datto RMM laat nu niets meer toe. Probeer die over een paar minuten opnieuw')
                        if mislukt is not None:
                            mislukt += over
                    klaar = True
                break
        if klaar:
            break
    if not bekend or not site_naam:
        _APP_CACHE.pop('dev', None)
    _APP_CACHE.pop('sites', None)
    return ok, fouten


@api('rmm.verplaatsen')
def rmm_verplaatsen(c: Ctx, b: dict) -> dict:
    """{uids, siteUid}: apparaten naar een andere klant (site) in Datto RMM."""
    _zet_auth(c)
    uids = [str(u) for u in (b.get('uids') or []) if u]
    if not uids or not b.get('siteUid'):
        raise ApiFout('Kies de apparaten en de klant (site).')
    site = site_van(str(b['siteUid']))
    if not site:
        raise ApiFout('Deze klant (site) bestaat niet meer in Datto RMM. Open het venster opnieuw en kies de klant.')
    ok, fouten = _verplaats(uids, str(b['siteUid']), site.get('name') or '')
    c.L(f"{ok} apparaat/apparaten verplaatst naar {site.get('name') or 'de site'} in Datto RMM" + (f'; {len(uids) - ok} niet' if len(uids) > ok else '') + '.')
    return {'ok': ok, 'errors': fouten}


def opruim_site() -> dict:
    net = _WEG.get('site')   # net gemaakt: Datto toont een nieuwe site soms pas later in de lijst (anders ontstaat er een dubbele)
    if net and time.time() - net[0] < 900:
        return net[1]
    s = next((x for x in _sites().values() if (x.get('name') or '').strip().lower() == OPRUIM_SITE.lower()), None)
    if s:
        return s
    s = _req('PUT', '/api/v2/site', json={'name': OPRUIM_SITE, 'description': 'Apparaten die uit Datto RMM weg moeten (verwijder ze hier in de portal).',
                                            'notes': '', 'onDemand': False, 'splashtopAutoInstall': False})
    _APP_CACHE.pop('sites', None)
    if (s or {}).get('uid'):
        _WEG['site'] = (time.time(), s)
    return s or {}


@api('rmm.opruimen')
def rmm_opruimen(c: Ctx, b: dict) -> dict:
    """{uids, multi?, more?, before?}: apparaten 'uit RMM halen': naar de site 'Te verwijderen (Justdata beheer)'; verwijderen kan alleen in de portal.
    De interface stuurt grote aantallen in porties (multi = er zijn er meer, dus de site openen en niet het ene apparaat)."""
    _zet_auth(c)
    if not (is_beheerder(c.staat) or is_sales(c.staat)):
        raise ApiFout('Apparaten uit Datto RMM halen kan alleen de directie of sales.')
    uids = [str(u) for u in (b.get('uids') or []) if u]
    if not uids:
        raise ApiFout('Kies de apparaten.')
    s = opruim_site()
    if not s.get('uid'):
        raise ApiFout('De site om op te ruimen kon niet worden aangemaakt in Datto RMM.')
    al = {d['uid']: {'siteUid': d['siteUid'], 'portalUrl': d['portal']} for d in (_APP_CACHE.get('dev') or (0, []))[1] if d['uid'] in uids}
    for u in [x for x in uids if x not in al][:50]:
        try:
            al[u] = _req('GET', f'/api/v2/device/{u}')
        except ApiFout:
            pass
    mislukt: list = []
    mee = [u for u in uids if str((al.get(u) or {}).get('siteUid') or '') != str(s['uid'])]   # wat er al staat hoeft niet verplaatst
    ok, fouten = _verplaats(mee, s['uid'], s.get('name') or OPRUIM_SITE, mislukt) if mee else (0, [])
    url = str((al.get(uids[0]) or {}).get('portalUrl') or '') if len(uids) == 1 and not b.get('multi') else ''
    url = url or str(s.get('portalUrl') or '')
    _WEG.update(url=url, w=None)
    if not b.get('more'):   # bij porties: alleen na de laatste een melding, met het totaal
        c.L(f'{int(b.get("before") or 0) + len(uids) - len(mislukt)} apparaat/apparaten klaar om definitief te verwijderen in Datto RMM.')
    return {'ok': ok + len(uids) - len(mee), 'errors': fouten, 'failed': mislukt, 'site': {'uid': s.get('uid'), 'name': s.get('name') or OPRUIM_SITE, 'url': url}, 'window': VENSTER is not None}


_WEG: dict = {'url': '', 'w': None, 'site': None}


@api('rmm.weg.open')
def rmm_weg_open(c: Ctx, b: dict) -> dict:
    """De Datto-pagina van het apparaat (of de opruimsite) in een venster van de app: daar verwijderen. Datto heeft er geen API voor."""
    _zet_auth(c)
    if not (is_beheerder(c.staat) or is_sales(c.staat)):
        raise ApiFout('Apparaten uit Datto RMM halen kan alleen de directie of sales.')
    if not _WEG['url'].startswith('https://'):
        raise ApiFout('Datto gaf geen adres van de pagina terug.')
    if VENSTER is None:
        return {'url': _WEG['url']}
    if _WEG['w'] is not None:   # het venster staat al open (achter de app of geminimaliseerd): naar voren halen
        try:
            _WEG['w'].restore()
            _WEG['w'].show()
        except Exception as e:  # noqa: BLE001 - venster al dicht
            log.info('Datto-venster naar voren halen: %s', e)
            _WEG['w'] = None
    if _WEG['w'] is None:
        def dicht() -> None:
            _WEG['w'] = None
        _WEG['w'] = VENSTER(_WEG['url'], 'Datto RMM: apparaat verwijderen', dicht)
    return {}


@api('rmm.weg.stand')
def rmm_weg_stand(c: Ctx, b: dict) -> dict:
    """{uids}: welke zijn nu echt weg uit Datto RMM?"""
    _zet_auth(c)
    weg = []
    uids = [str(x) for x in b.get('uids') or []]
    if len(uids) > 10:   # veel tegelijk: één keer de hele lijst in plaats van een vraag per apparaat
        er_nog = {d.get('uid') or d.get('deviceUid') for d in _alles('/api/v2/account/devices', 'devices') if d.get('deleted') is not True}
        weg = [u for u in uids if u not in er_nog] if er_nog else []
        uids = []
    for u in uids:
        try:
            if _req('GET', f'/api/v2/device/{u}').get('deleted') is True:
                weg.append(u)
        except ApiFout as e:
            if e.status == 404:
                weg.append(u)
            elif e.status in (403, 429, WEG):   # Datto laat niets meer toe of is weg: doorvragen maakt de blokkade alleen langer
                break
    if weg:
        _APP_CACHE.pop('dev', None)
        _APP_CACHE.pop('sites', None)
    return {'gone': weg}
