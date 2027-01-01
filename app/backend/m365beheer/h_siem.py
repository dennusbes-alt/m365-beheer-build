"""Kaseya SIEM en SaaS Alerts (v2.97): meldingen over Microsoft 365-accounts, SOC-meldingen (managed SOC van Kaseya SIEM, via
RocketCyber), ruis onderdrukken en Fortify (Microsoft 365-instellingen volgens de Secure Score) gekoppeld aan Secure Score.
Startscherm > Bewaking > Kaseya SIEM; iedereen met een Justdata-login. Koppelen alleen de app-beheerder (gedeeld 'kaseya-siem').

Alleen de OFFICIELE API's (keuze Justdata: het meest stabiel):
- SaaS Alerts partner-API (ook voor Kaseya SIEM, zelfde platform): basis https://us-central1-the-byway-248217.cloudfunctions.net/reportApi/api/v1,
  header `api_key`. GET /reports/events (customerId, alertStatus low|medium|critical, start, end, from, size, timeSort),
  GET /customers, GET /reports/users?customerId=, GET /reports/alert-recommended-actions. De API is (vrijwel) alleen lezen.
- RocketCyber (SOC van Kaseya SIEM): https://api-<us|eu>.rocketcyber.com/v3, header `Authorization: Bearer <RocketCyber API key>`;
  GET /account, GET /incidents (status open|resolved, accountId, createdAt 'van|tot', page, pageSize <= 1000).
- Onderdrukkingsregels van de SOC zijn alleen te lezen (GET /v3/suppression/rules, zie h_siemsoc); maken of wijzigen kan niet via de API.
- NIET via de API (bestaat niet): onderdrukkingen maken, Fortify (Apply/Dismiss), meldingen afsluiten in het portaal. De app legt het
  afhandelen zelf vast ('siem-afhandeling') en op het Autotask-ticket, houdt een register van onderdrukkingen ('siem-onderdrukking',
  met einddatum, reden en ticket) en geeft voor het portaal een ingevulde stap-voor-stap-instructie met directe link. Fortify-acties
  worden vastgelegd in 'fortify-register' en daarna via Microsoft (Secure Score) gecontroleerd.
- Toegestane landen/IP's (whitelists) kunnen via de API alleen in hun geheel VERVANGEN worden en niet gelezen: de app schrijft ze
  daarom niet (zou bestaande instellingen van een klant kunnen wissen).
Veldnamen van meldingen, klanten en SOC-incidenten zijn niet openbaar gedocumenteerd: `_v` probeert meerdere namen en de eerste
opvraging logt de velden ('Kaseya SIEM-event: velden'). NIET getest met een echte koppeling.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

from .clients import ApiFout, Draden as ThreadPoolExecutor
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
from .rechten import eis_beheerder, is_beheerder, is_directie

log = logging.getLogger('m365beheer')
_S = requests.Session()
_CACHE: dict = {}
_GELOGD: set = set()
_lock = threading.Lock()

SA_BASIS = 'https://us-central1-the-byway-248217.cloudfunctions.net/reportApi/api/v1'
PLATFORMS = {
    'ksiem': {'naam': 'Kaseya SIEM', 'portal': 'https://manage.kaseyasiem.com', 'soc': True},
    'saas': {'naam': 'SaaS Alerts', 'portal': 'https://manage.saasalerts.com', 'soc': False},
}
ERNST_NL = {'critical': 'Kritiek', 'medium': 'Middel', 'low': 'Laag'}
UITKOMST = {'legitiem': 'Legitiem (de gebruiker zelf, verwacht)', 'opgelost': 'Opgelost (maatregel genomen)',
            'fout': 'Vals alarm', 'ruis': 'Ruis (onderdrukt of bekend)', 'soc': 'Afgehandeld door de SOC'}


# ---------------------------------------------------------------- koppeling
def _koppeling() -> dict:
    w = GEDEELD.lees_raw('kaseya-siem', 300)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {k: v for k, v in (d.get('platforms') or {}).items() if k in PLATFORMS and v.get('apiKey')}


def _gedeeld(titel: str, vers: bool = False):
    w = GEDEELD.lees_raw(titel, 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        if vers:   # voor een wijziging: nooit met een lege stand alles van iedereen overschrijven
            raise ApiFout('De gedeelde gegevens hiervan zijn beschadigd. Er is niets gewijzigd; meld dit bij de beheerder van de app.') from None
        return {}


def _bewaar(titel: str, d) -> None:
    GEDEELD.schrijf_raw(titel, json.dumps(d, ensure_ascii=False))


def _req(sl: dict, pad: str, params: dict | None = None, methode: str = 'GET', body=None, timeout: float = 60):
    url = (sl.get('base') or SA_BASIS).rstrip('/') + '/' + pad.lstrip('/')
    for poging in range(3):
        try:
            r = _S.request(methode, url, params=params, json=body, timeout=timeout,
                           headers={'api_key': sl['apiKey'], 'Accept': 'application/json'})
        except requests.RequestException as e:
            if poging < 2:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'Kaseya SIEM / SaaS Alerts is niet bereikbaar ({str(e)[:120]}).') from e
        if r.status_code in (429, 502, 503) and poging < 2:
            time.sleep(2 + poging * 3)
            continue
        break
    if r.status_code in (401, 403):
        raise ApiFout('De API-sleutel wordt geweigerd (verkeerd, verlopen of ingetrokken). Maak een nieuwe in het portaal: Settings > API > Show Api Key.', r.status_code)
    if r.status_code >= 400:
        raise ApiFout(f'SaaS Alerts-API {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _rc_basis(sl: dict) -> str:
    return f"https://api-{'eu' if (sl.get('rcRegion') or 'eu') == 'eu' else 'us'}.rocketcyber.com/v3"


def _rc(sl: dict, pad: str, params: dict | None = None, timeout: float = 60):
    for poging in range(3):
        try:
            r = _S.get(_rc_basis(sl) + pad, params=params, timeout=timeout,
                       headers={'Authorization': f"Bearer {sl['rcKey']}", 'Accept': 'application/json'})
        except requests.RequestException as e:
            if poging < 2:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'De SOC (RocketCyber) is niet bereikbaar ({str(e)[:120]}).') from e
        if r.status_code in (429, 502, 503) and poging < 2:
            time.sleep(2 + poging * 3)
            continue
        break
    if r.status_code in (401, 403):
        raise ApiFout('De RocketCyber API-sleutel wordt geweigerd. Maak een nieuwe in Kaseya SIEM: Settings > API > Show RocketCyber Api Key '
                      '(en controleer de regio EU/US).', r.status_code)
    if r.status_code >= 400:
        raise ApiFout(f'RocketCyber {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _lijst(d) -> list[dict]:
    """Antwoorden komen als lijst, {data|events|items|results|customers|incidents: [...]} of Elasticsearch-vorm (hits.hits[]._source)."""
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if not isinstance(d, dict):
        return []
    h = d.get('hits')
    if isinstance(h, dict) and isinstance(h.get('hits'), list):
        return [{**(x.get('_source') or {}), '_id': x.get('_id')} for x in h['hits'] if isinstance(x, dict)]
    for k in ('data', 'events', 'items', 'results', 'customers', 'incidents', 'users', 'records', 'content'):
        if isinstance(d.get(k), list):
            return [x for x in d[k] if isinstance(x, dict)]
        if isinstance(d.get(k), dict):
            sub = _lijst(d[k])
            if sub:
                return sub
    return []


def _log_velden(soort: str, d) -> None:
    if soort not in _GELOGD and isinstance(d, dict) and d:
        _GELOGD.add(soort)
        log.info('Kaseya SIEM-%s: velden %s', soort, sorted(d.keys()))


def _v(d: dict, *namen, standaard=None):
    for n in namen:
        w = d
        for deel in n.split('.'):
            w = w.get(deel) if isinstance(w, dict) else None
        if w not in (None, '', [], {}):
            return w
    return standaard


def _tijd(w) -> tuple[str, str]:
    """(ISO voor sorteren, dd-mm-jjjj uu:mm lokaal)."""
    try:
        if isinstance(w, dict):
            w = w.get('_seconds') or w.get('seconds') or w.get('$date')
        if isinstance(w, (int, float)):
            d = datetime.fromtimestamp(w / 1000 if w > 1e11 else w, tz=timezone.utc)
        else:
            d = datetime.fromisoformat(str(w).replace('Z', '+00:00'))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
        d = d.astimezone()
        return d.isoformat(timespec='seconds'), d.strftime('%d-%m-%Y %H:%M')
    except (TypeError, ValueError, OSError):
        return '', str(w or '')[:16]


def vergeet() -> None:
    _CACHE.clear()


def _wie(c: Ctx) -> str:
    try:
        a = c.staat.auth.account or {}
        return str(a.get('name') or a.get('username') or 'onbekend')
    except Exception:  # noqa: BLE001
        return 'onbekend'


@api('siem.status')
def siem_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    k = _koppeling()
    return {'platforms': {p: {'name': PLATFORMS[p]['naam'], 'configured': p in k, 'portal': (k.get(p) or {}).get('portal') or PLATFORMS[p]['portal'],
                              'soc': bool((k.get(p) or {}).get('rcKey')), 'rcRegion': (k.get(p) or {}).get('rcRegion') or 'eu',
                              'base': (k.get(p) or {}).get('base') or ''} for p in PLATFORMS},
            'configured': bool(k), 'problem': '' if k else GEDEELD.fout, 'admin': is_beheerder(c.staat), 'directie': is_directie(c.staat)}


@api('siem.keys.set')
def siem_keys_set(c: Ctx, b: dict) -> dict:
    """{platform: ksiem|saas, apiKey, base?, portal?, rcKey?, rcRegion: eu|us, rcAccount?}: eerst testen, dan gedeeld opslaan.
    Een leeg veld bij een bestaande koppeling = de bekende waarde houden."""
    _zet_auth(c)
    eis_beheerder(c)
    p = b.get('platform')
    if p not in PLATFORMS:
        raise ApiFout('Kies Kaseya SIEM of SaaS Alerts.')
    alles = _gedeeld('kaseya-siem', True)
    oud = (alles.get('platforms') or {}).get(p) or {}
    sl = {'apiKey': str(b.get('apiKey') or '').strip() or oud.get('apiKey', ''),
          'base': str(b.get('base') or '').strip().rstrip('/') or oud.get('base', ''),
          'portal': str(b.get('portal') or '').strip().rstrip('/') or oud.get('portal') or PLATFORMS[p]['portal'],
          'rcKey': str(b.get('rcKey') or '').strip() or (oud.get('rcKey', '') if b.get('rcKeep', True) else ''),
          'rcRegion': 'us' if (b.get('rcRegion') or oud.get('rcRegion')) == 'us' else 'eu',
          'rcAccount': str(b.get('rcAccount') or '').strip() or oud.get('rcAccount', '')}
    if len(sl['apiKey']) < 16:
        raise ApiFout('Vul de API-sleutel in (portaal: Settings > API > vink "Agree to the API Policy" aan > Show Api Key).')
    for u in (sl['base'], sl['portal']):
        if u and not re.fullmatch(r'https://[a-z0-9.-]+\.[a-z]{2,}(/[\w./-]*)?', u, re.I):
            raise ApiFout(f'Geen geldig adres: {u}')
    klanten = _lijst(_req(sl, '/customers', timeout=40))   # controleren voordat het wordt opgeslagen
    _req(sl, '/reports/events', {'size': 1, 'timeSort': 'desc'}, timeout=40)
    soc = None
    if sl['rcKey']:
        acc = _rc(sl, '/account', {'accountId': sl['rcAccount']} if sl['rcAccount'] else None, timeout=40)
        soc = str(_v(acc if isinstance(acc, dict) else {}, 'name', 'accountName', 'data.name', standaard='') or 'gekoppeld')
    wijzig_vers('kaseya-siem', lambda d: d.setdefault('platforms', {}).__setitem__(p, sl), g=GEDEELD)   # vers: het controleren duurt even
    vergeet()
    c.L(f"{PLATFORMS[p]['naam']} gekoppeld (gedeeld){', met SOC' if soc else ''}.")
    return {'configured': True, 'customers': len(klanten), 'soc': soc}


@api('siem.keys.delete')
def siem_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    p = b.get('platform')
    if p not in PLATFORMS:
        raise ApiFout('Kies Kaseya SIEM of SaaS Alerts.')
    wijzig_vers('kaseya-siem', lambda d: (d.get('platforms') or {}).pop(p, None), g=GEDEELD)
    vergeet()
    c.L(f"{PLATFORMS[p]['naam']} ontkoppeld voor iedereen.")
    return {'configured': False}


# ---------------------------------------------------------------- klanten (platform -> Autotask-bedrijf -> Microsoft 365-tenant)
def _klanten_ruw(p: str, sl: dict) -> list[dict]:
    item = _CACHE.get(('klanten', p))
    if item and time.time() - item[0] < 1800:
        return item[1]
    uit = []
    for k in _lijst(_req(sl, '/customers')):
        _log_velden('klant', k)
        kid = str(_v(k, 'id', '_id', 'customerId', 'uid', standaard=''))
        if not kid:
            continue
        doms = _v(k, 'domains', 'domain', 'tenantDomains', 'm365.domains', 'microsoft.domains', standaard=[])
        doms = [doms] if isinstance(doms, str) else [str(x.get('name') if isinstance(x, dict) else x) for x in doms] if isinstance(doms, list) else []
        uit.append({'id': kid, 'name': str(_v(k, 'name', 'customerName', 'displayName', standaard=kid)),
                    'tenantId': str(_v(k, 'tenantId', 'microsoftTenantId', 'm365.tenantId', 'microsoft.tenantId', 'msTenantId', standaard='') or '').lower(),
                    'domains': [d.lower() for d in doms if d], 'platform': p})
    _CACHE[('klanten', p)] = (time.time(), uit)
    return uit


def _gdap_klanten(c: Ctx) -> list[dict]:
    """Microsoft 365-klanten uit het klantenoverzicht (tid, naam, domein)."""
    try:
        from .context import API
        r = API['customers'](c, {}) if 'customers' in API else {}
        return [{'tid': str(x.get('id') or x.get('tenantId') or '').lower(), 'name': x.get('name') or '', 'domain': str(x.get('domain') or '').lower()}
                for x in (r.get('customers') or []) if isinstance(x, dict)]
    except Exception as e:  # noqa: BLE001
        log.info('Kaseya SIEM: klantenoverzicht niet gelezen: %s', e)
        return []


def klanten(c: Ctx | None = None) -> list[dict]:
    """Alle klanten van de gekoppelde platforms met Autotask-bedrijf en Microsoft 365-tenant (handmatige koppeling gaat voor)."""
    from . import h_autotask as A
    from .h_rmm import zelfde_naam
    k = _koppeling()
    alle: list[dict] = []
    fouten: list[str] = []
    for p, sl in k.items():
        try:
            alle += _klanten_ruw(p, sl)
        except ApiFout as e:
            log.info('Kaseya SIEM: klanten van %s: %s', p, e)
            fouten.append(f"Klanten van {PLATFORMS[p]['naam']} konden niet worden opgehaald: {e}")
    _CACHE['klantfouten'] = fouten
    handmatig = _gedeeld('siem-koppeling')
    at_kl = A._klanten() if A._sleutel() is not None else {}   # tenantId -> {companyId, name?} of companyId
    tenants = _gdap_klanten(c) if c else []
    for x in alle:
        h = handmatig.get(f"{x['platform']}:{x['id']}") or {}
        t = None
        if h.get('tid'):
            t = next((y for y in tenants if y['tid'] == h['tid']), {'tid': h['tid'], 'name': h.get('tname', ''), 'domain': ''})
        if not t and x['tenantId']:
            t = next((y for y in tenants if y['tid'] == x['tenantId']), {'tid': x['tenantId'], 'name': '', 'domain': ''})
        if not t and x['domains']:
            t = next((y for y in tenants if y['domain'] and y['domain'] in x['domains']), None)
        if not t:
            t = next((y for y in tenants if y['name'] and zelfde_naam(y['name'], x['name'])), None)
        x['tid'] = (t or {}).get('tid', '')
        x['tenant'] = (t or {}).get('name', '')
        cid = h.get('companyId')
        if cid is None and x['tid']:
            w = at_kl.get(x['tid']) if isinstance(at_kl, dict) else None
            cid = (w.get('companyId') if isinstance(w, dict) else w)
        x['companyId'] = cid
        x['company'] = h.get('company') or ''
        x['manual'] = bool(h)
    return alle


def _klant_kaart(c: Ctx | None) -> dict:
    item = _CACHE.get('kaart')
    if item and time.time() - item[0] < (60 if _CACHE.get('klantfouten') else 600):   # niet compleet: snel opnieuw proberen
        return item[1]
    kaart = {f"{x['platform']}:{x['id']}": x for x in klanten(c)}
    _CACHE['kaart'] = (time.time(), kaart)
    return kaart


def _klantfouten() -> list[str]:
    """Waarom de klantenlijst niet compleet is (bijv. geweigerde sleutel); leeg als alles gelezen is."""
    return list(_CACHE.get('klantfouten') or ([GEDEELD.fout] if GEDEELD.fout and not _koppeling() else []))


@api('siem.klanten')
def siem_klanten(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if b.get('fresh'):
        vergeet()
    return {'customers': sorted(_klant_kaart(c).values(), key=lambda x: x['name'].lower()), 'errors': _klantfouten(),
            'tenants': _gdap_klanten(c) if b.get('withTenants') else []}


@api('siem.koppel')
def siem_koppel(c: Ctx, b: dict) -> dict:
    """{platform, customerId, tid?, tname?, companyId?, company?}: klant van het platform vast koppelen (of leegmaken)."""
    _zet_auth(c)
    if not (is_directie(c.staat) or is_beheerder(c.staat)):
        raise ApiFout('Alleen de directie kan klanten koppelen.')
    if b.get('platform') not in PLATFORMS or b.get('customerId') in (None, ''):
        raise ApiFout('Kies de klant van Kaseya SIEM of SaaS Alerts.')
    sleutel = f"{b['platform']}:{b['customerId']}"
    w = {k: b.get(k) for k in ('tid', 'tname', 'companyId', 'company') if b.get(k) not in (None, '')}
    wijzig_vers('siem-koppeling', lambda d: d.__setitem__(sleutel, w) if w else d.pop(sleutel, None), g=GEDEELD)
    _CACHE.pop('kaart', None)
    c.L(f"Kaseya SIEM: klant {b.get('name') or b.get('customerId')} gekoppeld aan {b.get('tname') or b.get('company') or '(niets)'}.")
    return {}


# ---------------------------------------------------------------- meldingen (events)
# Uitleg in gewone taal per soort melding (sleutelwoorden in eventType of omschrijving): wat het is en wat je doet
UITLEG = [
    (r'outside.*(own|approved).*location|outside.own.location|buiten.*locatie|outside approved', 'Aanmelding buiten de goedgekeurde landen',
     'Iemand meldde zich aan vanuit een land dat niet op de lijst van toegestane landen van deze klant staat.',
     'Vraag de gebruiker of hij/zij daar is (vakantie, zakenreis). Zo ja: legitiem, en bij herhaling tijdelijk onderdrukken tot de terugkeerdatum. '
     'Zo nee: wachtwoord resetten, sessies intrekken (Microsoft 365 beheer > gebruiker) en MFA-methodes controleren.'),
    (r'multiple.login.diff.ip|cross.ip|different ip', 'Aanmeldingen vanaf verschillende IP-adressen',
     'Het account was kort na elkaar vanaf meerdere IP-adressen of locaties actief (mogelijk "impossible travel").',
     'Controleer of het VPN, een mobiel netwerk of thuis/kantoor is. Twijfel: sessies intrekken en wachtwoord resetten.'),
    (r'login\.failure\.3|failure.*3|authentication failure|login\.failure|aanmeld.*mislukt', 'Mislukte aanmeldingen',
     'Er werd meerdere keren met een verkeerd wachtwoord of zonder MFA geprobeerd aan te melden.',
     'Kijk of het de gebruiker zelf is (oud wachtwoord op telefoon). Veel pogingen vanaf onbekende IP\'s = aanval: wachtwoord laten wijzigen, MFA controleren.'),
    (r'account.locks|locked', 'Account geblokkeerd', 'Het account is (tijdelijk) geblokkeerd door te veel mislukte pogingen.',
     'Neem contact op met de gebruiker; ontgrendel pas als duidelijk is wie de pogingen deed.'),
    (r'oauth|consent|granted.permission', 'App kreeg toegang (OAuth)', 'Een gebruiker of beheerder gaf een app toegang tot gegevens in Microsoft 365.',
     'Controleer of de app bekend en nodig is (Microsoft 365 beheer > Apps). Onbekend of verdacht: toestemming intrekken en de app blokkeren.'),
    (r'file.sharing.external|external share|extern.*del', 'Bestand extern gedeeld', 'Een bestand of map is gedeeld met iemand buiten de organisatie.',
     'Controleer met de gebruiker of dit de bedoeling was. Gevoelige gegevens: delen intrekken.'),
    (r'new.device|nieuw apparaat', 'Nieuw apparaat', 'Het account werd gebruikt vanaf een apparaat dat nog niet bekend was.',
     'Meestal een nieuwe telefoon of laptop. Onbekend voor de gebruiker: sessies intrekken en wachtwoord resetten.'),
    (r'password.reset|wachtwoord', 'Wachtwoord gewijzigd of gereset', 'Het wachtwoord van het account is gewijzigd of gereset.',
     'Controleer dat de gebruiker of een collega van Justdata dit deed.'),
    (r'admin|promoted|role', 'Beheerrechten gewijzigd', 'Een account kreeg beheerrechten of een beheerrol is gewijzigd.',
     'Controleer of dit een bekende wijziging is (ticket). Onbekend: direct terugdraaien en de L2 waarschuwen.'),
    (r'security.(group|policy)|policy.changes|mfa|conditional', 'Beveiligingsinstelling gewijzigd',
     'Een beveiligingsgroep, beleid (bijv. MFA of voorwaardelijke toegang) of mailregel is gewijzigd.',
     'Controleer of dit gepland was. Onbekend: terugdraaien en onderzoeken wie het deed.'),
    (r'inbox.rule|forward|mail.rule|doorsturen', 'Mailregel of doorsturen', 'Er is een regel gemaakt die mail verplaatst, verwijdert of doorstuurt.',
     'Doorsturen naar buiten of verbergen van mail is een bekend teken van een overgenomen account: regel verwijderen, wachtwoord resetten, sessies intrekken.'),
    (r'domain.access|unable.refresh.token|token', 'Koppeling of token', 'SaaS Alerts kon gegevens van deze klant niet (meer) ophalen of zag een toegangspoging.',
     'Controleer in het portaal of de koppeling met Microsoft 365 nog werkt.'),
    (r'login\.success|authentication success', 'Geslaagde aanmelding', 'Een aanmelding die volgens de regels opvalt (bijv. ongebruikelijk).',
     'Controleer locatie en apparaat; bekend = legitiem.'),
]


def uitleg(soort: str, oms: str) -> dict:
    t = f'{soort} {oms}'.lower()
    for patroon, titel, wat, doen in UITLEG:
        if re.search(patroon, t):
            return {'title': titel, 'what': wat, 'todo': doen}
    return {'title': '', 'what': 'Melding van het platform over activiteit in Microsoft 365 die volgens de regels opvalt.',
            'todo': 'Lees de omschrijving, controleer met de gebruiker of het verwacht was en handel af met de juiste uitkomst.'}


def _vorm_event(p: str, e: dict) -> dict:
    _log_velden('event', e)
    eid = str(_v(e, 'id', '_id', 'eventId', 'uid', standaard='') or '')
    soort = str(_v(e, 'eventType', 'jointType', 'type', 'alertType', standaard='') or '')   # jointType = de code van de regel; type = de ruwe naam
    oms = str(_v(e, 'jointDesc', 'description', 'desc', 'alertDescription', 'title', standaard='') or '')
    extra = str(_v(e, 'jointDescAdditional', 'details', 'additionalInfo', 'message', standaard='') or '')
    ernst = str(_v(e, 'alertStatus', 'severity', 'status', standaard='medium') or 'medium').lower()
    iso, tekst = _tijd(_v(e, 'time', 'timestamp', 'date', 'createdAt', 'eventTime', '@timestamp', standaard=''))
    land = _v(e, 'location.country', 'location.countryName', 'country', 'geo.country', 'ipLocation.country', standaard='')
    stad = _v(e, 'location.city', 'city', 'geo.city', 'ipLocation.city', standaard='')
    return {'key': f'{p}:{eid}', 'id': eid, 'platform': p, 'severity': ernst if ernst in ERNST_NL else 'medium', 'type': soort, 'rawType': str(_v(e, 'type', standaard='') or ''), 'desc': oms or soort or 'Melding',
            'extra': extra[:2000], 'time': iso, 'timeText': tekst,
            'user': str(_v(e, 'user.name', 'user.email', 'userEmail', 'user.id', 'userName', 'account', 'user', standaard='') or ''),
            'ip': str(_v(e, 'ip', 'ipAddress', 'sourceIp', 'location.ip', 'ipLocation.ip', standaard='') or ''),
            'country': str(land or ''), 'city': str(stad or ''),
            'customerId': str(_v(e, 'customer.id', 'customerId', 'organization.id', 'organizationId', 'orgId', standaard='') or ''),
            'customer': str(_v(e, 'customer.name', 'customerName', 'organization.name', 'organizationName', 'orgName', standaard='') or ''),
            'product': str(_v(e, 'product.type', 'product.name', 'product', 'application', 'app', standaard='') or ''),
            'explain': uitleg(soort, oms)}


PER_PAGINA = 1000
MAX_PAGINAS = 5   # per ernst; daarboven een melding dat de lijst niet compleet is


def _events_ruw(sl: dict, params: dict) -> tuple[list[dict], bool]:
    """Alle pagina's van /reports/events (from telt door). Geeft (meldingen, afgekapt)."""
    uit: list[dict] = []
    for n in range(MAX_PAGINAS):
        try:
            deel = _lijst(_req(sl, '/reports/events', {**params, 'size': PER_PAGINA, 'from': n * PER_PAGINA}))
        except ApiFout as e:
            if not n:
                raise
            log.info('Kaseya SIEM: pagina %d van de meldingen: %s', n + 1, e)
            return uit, True   # wat al binnen is tonen, met de melding dat het niet alles is
        uit += deel
        if len(deel) < PER_PAGINA:
            return uit, False
    return uit, True


def _events(p: str, sl: dict, dagen: int, vers: bool = False, laag: bool = False) -> list[dict]:
    sleutel = ('events', p, dagen, laag)
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < 90:
        return item[1]
    nu = datetime.now(timezone.utc)
    params = {'start': (nu - timedelta(days=dagen)).strftime('%Y-%m-%dT%H:%M:%S.000Z'), 'end': nu.strftime('%Y-%m-%dT%H:%M:%S.000Z'),
              'timeSort': 'desc'}
    uit, gezien, afgekapt = [], set(), []
    ernsten = ('critical', 'medium', 'low') if laag else ('critical', 'medium')   # 'low' is meestal ruis: alleen op verzoek
    for ernst in ernsten:
        alles_ineen = False
        try:
            ruw, meer = _events_ruw(sl, {**params, 'alertStatus': ernst})
        except ApiFout as e:
            if e.status == 400 and ernst == 'critical':   # filter niet geaccepteerd: alles in één keer
                ruw, meer = _events_ruw(sl, params)
                alles_ineen = True
            else:
                raise
        if meer:
            afgekapt.append('' if alles_ineen else ERNST_NL[ernst].lower())
        for e in ruw:
            x = _vorm_event(p, e)
            if x['key'] not in gezien and x['severity'] in ernsten:
                gezien.add(x['key'])
                uit.append(x)
        if alles_ineen:
            break
    _CACHE[('afgekapt', p, dagen, laag)] = afgekapt
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _afgekapt_tekst(p: str, dagen: int, laag: bool) -> list[str]:
    return [f"{PLATFORMS[p]['naam']}: niet alle meldingen{f' met ernst {e}' if e else ''} staan in de lijst (te veel voor deze periode); de oudste ontbreken. "
            'Kies een kortere periode om alles te zien.' for e in _CACHE.get(('afgekapt', p, dagen, laag)) or []]


def _past(r: dict, e: dict) -> bool:
    """Valt melding e onder onderdrukking r (zelfde platform/klant, gebruiker, soort, land/stad/IP, binnen de periode)?
    Meldingen die bij het onderdrukken zelf gekozen waren (r['keys']) horen er altijd bij, ook van vóór de begindatum."""
    if e.get('key') and e['key'] in (r.get('keys') or []):
        return True
    if r.get('platform') != e['platform'] or (r.get('customerId') and r['customerId'] != e['customerId']):
        return False
    dag = str(e.get('time') or '')[:10] or datetime.now().strftime('%Y-%m-%d')   # D9: de (lokale) dag van de melding telt, niet vandaag
    if (r.get('from') and dag < r['from']) or (r.get('until') and dag > r['until']):
        return False
    if r.get('user') and r['user'].lower() not in (e['user'] or '').lower():
        return False
    if r.get('type') and r['type'].lower() not in f"{e['type']} {e.get('rawType') or ''} {e['desc']}".lower():
        return False
    for veld in ('country', 'city', 'ip'):
        if r.get(veld) and str(r[veld]).lower() != str(e.get(veld) or '').lower():
            return False
    return True


def _soc_bij(e: dict, soc: list[dict]) -> dict | None:
    """SOC-melding die over deze melding gaat: zelfde klant, binnen 6 uur na de melding, en de gebruiker of de omschrijving komt
    in de SOC-melding voor. Alleen dan 'SOC onderzoekt dit'; de rest handelen we zelf af."""
    from .h_rmm import zelfde_naam
    if not soc or not e.get('time'):
        return None
    try:
        t = datetime.fromisoformat(e['time'])
    except ValueError:
        return None
    gebruiker = (e.get('user') or '').lower()
    kort = gebruiker.split('@')[0]
    woorden = {w for w in re.findall(r'[a-z]{5,}', (e.get('desc') or '').lower())}
    for i in soc:
        if i['platform'] != e['platform'] or not i.get('time') or not (e.get('customer') and i.get('customer') and zelfde_naam(i['customer'], e['customer'])):
            continue
        try:
            dt = (datetime.fromisoformat(i['time']) - t).total_seconds()
        except ValueError:
            continue
        if not -3600 <= dt <= 6 * 3600:
            continue
        tekst = f"{i['title']} {i['description']}".lower()
        if (gebruiker and (gebruiker in tekst or (len(kort) >= 4 and kort in tekst))) or len(woorden & set(re.findall(r'[a-z]{5,}', tekst))) >= 2:
            return {'key': i['key'], 'title': i['title'], 'status': i['status'], 'time': i['timeText']}
    return None


@api('siem.meldingen')
def siem_meldingen(c: Ctx, b: dict) -> dict:
    """{days: 1-30, fresh}: meldingen (kritiek en middel) van alle gekoppelde platforms, met afhandeling, onderdrukking en klant."""
    _zet_auth(c)
    k = _koppeling()
    if not k:
        return {'configured': False, 'events': [], 'error': GEDEELD.fout}
    dagen = max(1, min(int(b.get('days') or 7), 30))
    fouten, alle = [], []
    with ThreadPoolExecutor(max_workers=3) as ex:
        taken = {p: ex.submit(_events, p, sl, dagen, bool(b.get('fresh')), bool(b.get('low'))) for p, sl in k.items()}
        f_k = ex.submit(_klant_kaart, c)
        for p, f in taken.items():
            try:
                alle += f.result()
                fouten += _afgekapt_tekst(p, dagen, bool(b.get('low')))
            except ApiFout as e:
                fouten.append(f"{PLATFORMS[p]['naam']}: {e}")
        try:
            kaart = f_k.result()
        except ApiFout:
            kaart = {}
    afh = _gedeeld('siem-afhandeling').get('ev') or {}
    alle_regels = _gedeeld('siem-onderdrukking').get('rules') or []
    regels = [r for r in alle_regels if not r.get('removed')]
    door_regel = {(str(r.get('at')), str(r.get('reason'))): r for r in alle_regels}
    soc = []
    for p, sl in k.items():
        if sl.get('rcKey'):
            for status in ('open', 'resolved'):
                try:
                    soc += _incidenten(p, sl, status)
                except ApiFout as e:
                    log.info('Kaseya SIEM: SOC bij meldingen: %s', e)
    for e in alle:
        kl = kaart.get(f"{e['platform']}:{e['customerId']}") or next(
            (x for x in kaart.values() if x['platform'] == e['platform'] and e['customer'] and x['name'] == e['customer']), None) or {}
        e['customer'] = e['customer'] or kl.get('name', '')
        e['customerId'] = e['customerId'] or kl.get('id', '')
        e['companyId'], e['tid'] = kl.get('companyId'), kl.get('tid', '')
        e['handled'] = afh.get(e['key'])
        # Tot v2.169 werden meldingen bij het onderdrukken ook als 'ruis' afgehandeld: die volgen nu de onderdrukking zelf
        # (staan onder Onderdrukt, en zijn na opheffen weer open).
        h = e['handled'] or {}
        oud = door_regel.get((str(h.get('at')), str(h.get('note') or '')[:500])) if h.get('outcome') == 'ruis' else None
        if oud:
            e['handled'] = None
        e['soc'] = _soc_bij(e, soc)   # alleen als de SOC er echt een onderzoek van maakte; anders zelf afhandelen (ook bij Kaseya SIEM)
        r = next((r for r in regels if _past(r, e)), None) or (oud if oud and not oud.get('removed') else None)
        e['suppressed'] = {'id': r['id'], 'reason': r.get('reason', ''), 'until': r.get('until', '')} if r else None
    alle.sort(key=lambda e: e['time'], reverse=True)
    open_ = [e for e in alle if not e['handled'] and not e['suppressed']]
    return {'configured': True, 'events': alle, 'errors': fouten, 'at': datetime.now().strftime('%H:%M'),
            'counts': {'open': len(open_), 'critical': sum(1 for e in open_ if e['severity'] == 'critical'),
                       'medium': sum(1 for e in open_ if e['severity'] == 'medium'), 'low': sum(1 for e in open_ if e['severity'] == 'low'), 'handled': sum(1 for e in alle if e['handled']),
                       'suppressed': sum(1 for e in alle if e['suppressed'] and not e['handled']),
                       'customers': len({e['customer'] for e in open_ if e['customer']}),
                       'self': sum(1 for e in open_ if not e['soc']), 'selfCritical': sum(1 for e in open_ if not e['soc'] and e['severity'] == 'critical')},
            'platforms': {p: {'name': PLATFORMS[p]['naam'], 'portal': k[p].get('portal') or PLATFORMS[p]['portal']} for p in k}}


def _zoek_event(sleutel: str) -> dict | None:
    for k_, v in list(_CACHE.items()):
        if isinstance(k_, tuple) and k_[0] == 'events':
            x = next((e for e in v[1] if e['key'] == sleutel), None)
            if x:
                return x
    return None


def _tickets_bij(company_id, woorden: list[str]) -> list[dict]:
    """Open Autotask-tickets van de klant die bij de melding passen (SaaS Alerts/SIEM maakt via de PSA-koppeling zelf tickets)."""
    from . import h_autotask as A
    if company_id in (None, '') or A._sleutel() is None:
        return []
    try:
        at = A._at()
        klaar = A._klaar(at, 'Tickets')
        f = [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}] + [{'op': 'noteq', 'field': 'status', 'value': k} for k in sorted(klaar)]
        r = at.query('Tickets', f, ['id', 'ticketNumber', 'title', 'status', 'createDate'], 100)
        st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
        sleutels = [w.lower() for w in woorden if w and len(w) >= 4] + ['saas alert', 'kaseya', 'siem', 'rocketcyber', 'soc ']
        uit = [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                'created': str(t.get('createDate') or '')[:10]} for t in r
               if any(s in str(t.get('title') or '').lower() for s in sleutels)]
        return sorted(uit, key=lambda t: t['created'], reverse=True)[:15]
    except ApiFout as e:
        log.info('Kaseya SIEM: tickets bij bedrijf %s: %s', company_id, e)
        return []


@api('siem.melding')
def siem_melding(c: Ctx, b: dict) -> dict:
    """{key}: één melding met uitleg, onderdrukkingen die erop lijken en open tickets van de klant die erbij passen."""
    _zet_auth(c)
    e = _zoek_event(str(b.get('key') or ''))
    if not e:
        raise ApiFout('Deze melding is niet (meer) gevonden; vernieuw de lijst.')
    gebruiker = e['user'].split('@')[0] if e['user'] else ''
    sl = _koppeling().get(e['platform']) or {}
    return {'event': e, 'tickets': _tickets_bij(e.get('companyId'), [gebruiker, e['user'], e['desc'][:40]]),
            'portal': sl.get('portal') or PLATFORMS[e['platform']]['portal'], 'outcomes': UITKOMST}


def _afhandelen_vastleggen(soort: str, sleutels: list[str], w: dict | None) -> None:
    with _lock:
        alles = _gedeeld('siem-afhandeling', True)
        deel = alles.setdefault(soort, {})
        for s in sleutels:
            if w is None:
                deel.pop(s, None)
            else:
                deel[s] = w
        grens = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
        alles[soort] = {k: v for k, v in deel.items() if str(v.get('at', ''))[:10] >= grens}
        _bewaar('siem-afhandeling', alles)


@api('siem.afhandelen')
def siem_afhandelen(c: Ctx, b: dict) -> dict:
    """{keys, kind: ev|soc, outcome, note, ticketId?, closeTickets: [ids], minutes, end: complete|invoice, undo?}: meldingen
    afhandelen in de app (wie, wanneer, uitkomst, notitie), met notitie op het ticket en eventueel tickets afronden.
    Het platform zelf kent geen 'afgehandeld' via de API: het Autotask-ticket afronden is de echte afhandeling."""
    from . import h_autotask as A
    from .context import API
    _zet_auth(c)
    soort = 'soc' if b.get('kind') == 'soc' else 'ev'
    sleutels = [str(s) for s in (b.get('keys') or []) if str(s)]
    if not sleutels:
        raise ApiFout('Kies de meldingen.')
    if b.get('undo'):
        _afhandelen_vastleggen(soort, sleutels, None)
        c.L(f'Kaseya SIEM: {len(sleutels)} melding(en) weer open gezet.')
        return {'ok': len(sleutels)}
    uitkomst = b.get('outcome') if b.get('outcome') in UITKOMST else 'legitiem'
    notitie = str(b.get('note') or '').strip()
    if uitkomst in ('opgelost', 'fout') and len(notitie) < 5:
        raise ApiFout('Schrijf kort wat je hebt gecontroleerd of gedaan (dat komt bij de melding en op het ticket).')
    w = {'by': _wie(c), 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'outcome': uitkomst, 'note': notitie[:2000],
         'ticketId': b.get('ticketId')}
    _afhandelen_vastleggen(soort, sleutels, w)
    beschrijving = '\n'.join(f'- {x}' for x in (b.get('labels') or [])[:40])
    tekst = (f"Kaseya SIEM / SaaS Alerts: {len(sleutels)} melding(en) afgehandeld. Uitkomst: {UITKOMST[uitkomst]}."
             + (f'\n{notitie}' if notitie else '') + (f'\n\nMeldingen:\n{beschrijving}' if beschrijving else ''))
    tickets = {}
    if b.get('ticketId') and A._sleutel() is not None:
        try:
            API['sd.notitie'](c, {'id': int(b['ticketId']), 'title': 'Beveiligingsmelding afgehandeld', 'text': tekst})
        except ApiFout as e:
            tickets['noteError'] = str(e)[:200]
    sluit = [int(t) for t in (b.get('closeTickets') or []) if str(t).isdigit()]
    if sluit:
        try:
            r = API['sd.afsluiten'](c, {'items': [{'id': t, 'text': notitie or tekst, 'minutes': int(b.get('minutes') or 15), 'end': b.get('end') or 'complete'} for t in sluit]})
        except ApiFout as e:   # D10: de meldingen zijn wel afgehandeld; het afronden is dan een deelresultaat (oranje in het scherm)
            r = {'results': [{'id': t, 'ok': False, 'error': str(e)[:200]} for t in sluit]}
        res = r.get('results') or []
        tickets.update({'ok': sum(1 for x in res if x.get('ok')), 'failed': sum(1 for x in res if not x.get('ok')),
                        'errors': [f"Ticket {x.get('number') or x.get('id')}: {x.get('error') or 'niet afgerond'}" for x in res if not x.get('ok')][:10]})
    c.L(f'Kaseya SIEM: {len(sleutels)} melding(en) afgehandeld ({UITKOMST[uitkomst]})' + (f'. {notitie[:300]}' if notitie else '') + '.')
    return {'ok': len(sleutels), 'tickets': tickets}


# ---------------------------------------------------------------- SOC (managed SOC van Kaseya SIEM, via RocketCyber)
def _vorm_incident(p: str, i: dict) -> dict:
    _log_velden('soc-incident', i)
    iid = str(_v(i, 'id', 'incidentId', standaard=''))
    iso, tekst = _tijd(_v(i, 'createdAt', 'created', 'createdDate', standaard=''))
    iso_r, tekst_r = _tijd(_v(i, 'resolvedAt', 'resolved', standaard='')) if _v(i, 'resolvedAt', 'resolved') else ('', '')
    st = str(_v(i, 'status', 'state', standaard='open')).lower()
    return {'key': f'soc:{p}:{iid}', 'id': iid, 'platform': p, 'title': str(_v(i, 'title', 'name', standaard='SOC-melding')),
            'description': str(_v(i, 'description', 'summary', 'details', standaard='') or '')[:6000],
            'remediation': str(_v(i, 'remediation', 'recommendation', 'recommendations', standaard='') or '')[:6000],
            'status': 'resolved' if st in ('resolved', 'closed') else 'open', 'time': iso, 'timeText': tekst, 'resolvedText': tekst_r, 'resolved': iso_r,
            'customer': str(_v(i, 'accountName', 'account.name', 'customerName', 'organization', standaard='') or ''),
            'accountId': str(_v(i, 'accountId', 'account.id', standaard='') or ''),
            'events': _v(i, 'eventCount', 'events', standaard=0) if not isinstance(_v(i, 'events'), list) else len(_v(i, 'events')),
            'severity': str(_v(i, 'severity', 'priority', standaard='') or '').lower()}


def _incidenten_ruw(sl: dict, params: dict) -> tuple[list[dict], bool]:
    """Alle pagina's van /incidents. Geeft (incidenten, afgekapt)."""
    uit: list[dict] = []
    for n in range(1, MAX_PAGINAS + 1):
        d = _rc(sl, '/incidents', {**params, 'page': n})
        deel = _lijst(d)
        uit += deel
        try:
            paginas = int(d.get('totalPages') or 0) if isinstance(d, dict) else 0
        except (TypeError, ValueError):
            paginas = 0
        if not deel or (n >= paginas if paginas else len(deel) < params['pageSize']):
            return uit, False
    return uit, True


def _incidenten(p: str, sl: dict, status: str, vers: bool = False) -> list[dict]:
    sleutel = ('soc', p, status)
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < 90:
        return item[1]
    params = {'status': status, 'pageSize': PER_PAGINA}
    if status == 'resolved':
        params['resolvedAt'] = (datetime.now(timezone.utc) - timedelta(days=30)).strftime('%Y-%m-%d') + '|'
    if sl.get('rcAccount'):
        params['accountId'] = sl['rcAccount']
    try:
        ruw, meer = _incidenten_ruw(sl, params)
    except ApiFout as e:
        if e.status == 400 and sl.get('rcAccount'):   # account-ID is van de partner zelf: zonder filter alle klanten
            ruw, meer = _incidenten_ruw(sl, {k: v for k, v in params.items() if k != 'accountId'})
        else:
            raise
    _CACHE[('soc-afgekapt', p, status)] = meer
    uit = sorted((_vorm_incident(p, i) for i in ruw), key=lambda x: x['time'], reverse=True)
    _CACHE[sleutel] = (time.time(), uit)
    return uit


@api('siem.soc')
def siem_soc(c: Ctx, b: dict) -> dict:
    """{status: open|resolved, fresh}: SOC-meldingen (incidenten) met de afhandeling in de app."""
    from .h_rmm import zelfde_naam
    _zet_auth(c)
    k = {p: sl for p, sl in _koppeling().items() if sl.get('rcKey')}
    if not k:
        return {'configured': False, 'incidents': [], 'problem': '' if _koppeling() else GEDEELD.fout}
    status = 'resolved' if b.get('status') == 'resolved' else 'open'
    uit, fouten = [], []
    for p, sl in k.items():
        try:
            uit += _incidenten(p, sl, status, bool(b.get('fresh')))
            if _CACHE.get(('soc-afgekapt', p, status)):
                fouten.append(f"SOC ({PLATFORMS[p]['naam']}): er zijn meer SOC-meldingen dan de app ophaalt; kijk voor de rest in het portaal.")
        except ApiFout as e:
            fouten.append(f"SOC ({PLATFORMS[p]['naam']}): {e}")
    afh = _gedeeld('siem-afhandeling').get('soc') or {}
    try:
        kaart = _klant_kaart(c)
    except ApiFout:
        kaart = {}
    for i in uit:
        i['handled'] = afh.get(i['key'])
        kl = next((x for x in kaart.values() if i['customer'] and zelfde_naam(x['name'], i['customer'])), {})
        i['companyId'], i['tid'] = kl.get('companyId'), kl.get('tid', '')
    return {'configured': True, 'incidents': uit, 'errors': fouten, 'open': sum(1 for i in uit if i['status'] == 'open' and not i['handled'])}


@api('siem.soc.detail')
def siem_soc_detail(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    sleutel = str(b.get('key') or '')
    i = next((x for k_, v in list(_CACHE.items()) if isinstance(k_, tuple) and k_[0] == 'soc' for x in v[1] if x['key'] == sleutel), None)
    if not i:
        raise ApiFout('Deze SOC-melding is niet (meer) gevonden; vernieuw de lijst.')
    i = {**i, 'handled': (_gedeeld('siem-afhandeling').get('soc') or {}).get(sleutel)}
    try:
        kaart = _klant_kaart(c)
        from .h_rmm import zelfde_naam
        kl = next((x for x in kaart.values() if i['customer'] and zelfde_naam(x['name'], i['customer'])), {})
    except ApiFout:
        kl = {}
    return {'incident': i, 'tickets': _tickets_bij(kl.get('companyId'), [i['title'][:40]]), 'outcomes': UITKOMST,
            'portal': (_koppeling().get(i['platform']) or {}).get('portal') or PLATFORMS[i['platform']]['portal']}


def soc_open_kort() -> list[dict]:
    """Voor het meldingencentrum: open SOC-meldingen die nog niet zijn afgehandeld (hooguit eens per 5 minuten opgehaald)."""
    k = {p: sl for p, sl in _koppeling().items() if sl.get('rcKey')}
    uit = []
    afh = _gedeeld('siem-afhandeling').get('soc') or {}
    for p, sl in k.items():
        item = _CACHE.get(('soc', p, 'open'))
        if not item or time.time() - item[0] > 300:
            try:
                _incidenten(p, sl, 'open', True)
            except ApiFout:
                continue
        uit += [i for i in _CACHE[('soc', p, 'open')][1] if i['key'] not in afh]
    return uit


# ---------------------------------------------------------------- ruis onderdrukken (register + instructie voor het portaal)
def _instructie(r: dict, portal: str) -> list[str]:
    wie = r.get('user') or 'de gebruiker(s) van deze melding'
    crit = ', '.join(x for x in [f"land {r['country']}" if r.get('country') else '', f"stad {r['city']}" if r.get('city') else '',
                                  f"IP {r['ip']}" if r.get('ip') else ''] if x) or 'geen extra criteria'
    return [
        f'Open {portal} en log in.',
        'Ga naar Events > Critical (of Medium) en zoek de melding (filter op de organisatie '
        f"'{r.get('customer') or '?'}' en de gebruiker {wie}).",
        'Klik bij de melding op het belletje met de streep (Suppress).',
        f"Applies to: {'alleen deze gebruiker' if r.get('user') else 'de hele organisatie'} ({wie}).",
        f'Criteria: {crit}. Klik Next.',
        f"Datum: van {r.get('from') or 'vandaag'} tot en met {r.get('until') or '(geen einddatum: blijft altijd gelden; liever wel een einddatum)'}.",
        f"Reason: {r.get('reason') or ''}{(' - ticket ' + r['ticketNumber']) if r.get('ticketNumber') else ''}.",
        'Laat aangevinkt wat onderdrukt moet worden (melding, PSA-ticket en e-mail). Klik Create Suppression.',
        'Kom terug in de app en klik "In portaal gedaan". Bekijken en verlengen: Events > Suppression Rules.',
    ]


@api('siem.onderdruk')
def siem_onderdruk(c: Ctx, b: dict) -> dict:
    """{platform, customerId, customer, user?, type?, desc?, country?, city?, ip?, from?, until?, reason, ticketId?, ticketNumber?, keys?}:
    onderdrukking vastleggen in de app (de lijst toont die meldingen dan als ruis) en de stappen voor het portaal teruggeven."""
    _zet_auth(c)
    p = b.get('platform')
    if p not in PLATFORMS:
        raise ApiFout('Onbekend platform.')
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Vul de reden in (bijv. "Op vakantie in Spanje t/m 21-12, bevestigd door de gebruiker").')
    for veld in ('from', 'until'):
        if b.get(veld) and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(b[veld])):
            raise ApiFout('Datum als jjjj-mm-dd.')
    if not b.get('user') and not b.get('customerId'):
        raise ApiFout('Kies minstens de klant.')
    r = {'id': uuid.uuid4().hex[:10], 'platform': p, 'customerId': str(b.get('customerId') or ''), 'customer': str(b.get('customer') or ''),
         'user': str(b.get('user') or '').strip(), 'type': str(b.get('type') or '').strip(), 'desc': str(b.get('desc') or '')[:200],
         'country': str(b.get('country') or '').strip(), 'city': str(b.get('city') or '').strip(), 'ip': str(b.get('ip') or '').strip(),
         'from': b.get('from') or datetime.now().strftime('%Y-%m-%d'), 'until': b.get('until') or '', 'reason': reden[:500],
         'ticketId': b.get('ticketId'), 'ticketNumber': str(b.get('ticketNumber') or ''), 'by': _wie(c),
         'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'portalDone': False}
    # De gekozen meldingen horen bij de onderdrukking (en niet bij 'afgehandeld'): zo staan ze onder Onderdrukt en zijn ze na
    # opheffen weer open. Alleen bewaren wat de regel zelf niet al dekt, bijv. een melding van vóór de begindatum.
    bekend = {s: _zoek_event(s) for s in dict.fromkeys(str(k_) for k_ in (b.get('keys') or []) if str(k_))}
    los = [s for s, e in bekend.items() if not (e and _past(r, e))]
    if los:
        r['keys'] = los
    with _lock:
        alles = _gedeeld('siem-onderdrukking', True)
        grens = (datetime.now() - timedelta(days=45)).strftime('%Y-%m-%d')   # de lijst gaat hooguit 30 dagen terug
        for x in alles.get('rules') or []:
            if x.get('keys') and str(x.get('at', ''))[:10] < grens:
                x.pop('keys')
        alles.setdefault('rules', []).append(r)
        _bewaar('siem-onderdrukking', alles)
    sl = _koppeling().get(p) or {}
    portal = sl.get('portal') or PLATFORMS[p]['portal']
    stappen = _instructie(r, portal)
    notitiefout = ''
    if b.get('ticketId'):
        from .context import API
        try:
            API['sd.notitie'](c, {'id': int(b['ticketId']), 'title': 'Melding onderdrukt (ruis)',
                                  'text': f"Onderdrukt in {PLATFORMS[p]['naam']}: {r['desc'] or r['type']} voor {r['user'] or 'de organisatie'}"
                                          f"{(' (' + r['country'] + ')') if r['country'] else ''}, van {r['from']} tot {r['until'] or 'onbepaald'}. Reden: {reden}"})
        except ApiFout as e:
            log.info('Kaseya SIEM: notitie bij onderdrukking: %s', e)
            notitiefout = str(e)[:200]
    c.L(f"Kaseya SIEM: onderdrukking vastgelegd voor {r['user'] or r['customer']} ({r['desc'] or r['type']}), tot {r['until'] or 'onbepaald'}. Reden: {reden}")
    return {'rule': {k_: v for k_, v in r.items() if k_ != 'keys'}, 'steps': stappen, 'portal': portal, 'noteError': notitiefout}


@api('siem.onderdruk.lijst')
def siem_onderdruk_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    nu = datetime.now().strftime('%Y-%m-%d')
    regels = [{k_: v for k_, v in r.items() if k_ != 'keys'} for r in (_gedeeld('siem-onderdrukking', bool(b.get('fresh'))).get('rules') or [])
              if not r.get('removed')]
    k = _koppeling()
    for r in regels:
        r['active'] = (not r.get('from') or r['from'] <= nu) and (not r.get('until') or r['until'] >= nu)
        r['expired'] = bool(r.get('until') and r['until'] < nu)
        r['steps'] = _instructie(r, (k.get(r['platform']) or {}).get('portal') or PLATFORMS[r['platform']]['portal'])
    return {'rules': sorted(regels, key=lambda r: (not r['active'], r.get('until') or '9999'))}


@api('siem.onderdruk.wijzig')
def siem_onderdruk_wijzig(c: Ctx, b: dict) -> dict:
    """{id, portalDone?, until?, remove?}: 'in portaal gedaan', einddatum wijzigen of uit het register halen."""
    _zet_auth(c)
    with _lock:
        alles = _gedeeld('siem-onderdrukking', True)
        r = next((x for x in alles.get('rules') or [] if x['id'] == b.get('id')), None)
        if not r:
            raise ApiFout('Deze onderdrukking bestaat niet (meer).')
        if 'portalDone' in b:
            r['portalDone'] = bool(b['portalDone'])
        if b.get('until') is not None:
            if b['until'] and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(b['until'])):
                raise ApiFout('Datum als jjjj-mm-dd.')
            r['until'] = b['until']
        if b.get('remove'):
            r['removed'] = datetime.now().strftime('%Y-%m-%d %H:%M')
        grens = (datetime.now() - timedelta(days=180)).strftime('%Y-%m-%d')
        alles['rules'] = [x for x in alles['rules'] if not (x.get('removed') and x['removed'][:10] < grens)]
        _bewaar('siem-onderdrukking', alles)
    c.L(f"Kaseya SIEM: onderdrukking {r.get('user') or r.get('customer')} {'verwijderd' if b.get('remove') else 'bijgewerkt'}.")
    return {}


# ---------------------------------------------------------------- Fortify en Secure Score
def fortify_url(platform: str, customer_id: str, pagina: str = 'actions') -> str:
    sl = _koppeling().get(platform) or {}
    basis = sl.get('portal') or PLATFORMS[platform]['portal']
    if pagina == 'actions' and customer_id:
        return f"{basis}/fortify/actions?{quote('fortifyActionsFilters[organizationIds][0]')}={quote(customer_id)}"
    return f'{basis}/fortify/{pagina}'


def _tenant_info(c: Ctx) -> tuple[str, str, list[str]]:
    tid = str(c.tid or '').lower()
    naam = ''
    doms: list[str] = []
    try:
        naam = c.t.naam or ''
    except Exception:  # noqa: BLE001
        pass
    item = _CACHE.get(('doms', tid))
    if item and time.time() - item[0] < 3600:
        doms = item[1]
    else:
        try:
            doms = [str(d.get('id') or '').lower() for d in c.g.all('/domains?$select=id')]
            _CACHE[('doms', tid)] = (time.time(), doms)
        except Exception as e:  # noqa: BLE001
            log.info('Kaseya SIEM: domeinen van de klant: %s', e)
    return tid, naam, doms


def klant_van_tenant(c: Ctx) -> dict | None:
    from .h_rmm import zelfde_naam
    tid, naam, doms = _tenant_info(c)
    kaart = _klant_kaart(c)
    for x in kaart.values():
        if x.get('tid') and x['tid'] == tid:
            return x
    for x in kaart.values():
        if (x['domains'] and set(x['domains']) & set(doms)) or (naam and zelfde_naam(x['name'], naam)):
            return x
    return None


@api('siem.fortify.klant')
def siem_fortify_klant(c: Ctx, b: dict) -> dict:
    """Bij de open Microsoft 365-klant (Secure Score): heeft de klant Kaseya SIEM of SaaS Alerts (dan Fortify), en wat is er via
    Fortify vastgelegd. Zonder platform = Fortify niet aanbieden (de directe acties van de app blijven)."""
    _zet_auth(c)
    if not _koppeling():
        return {'available': False, 'configured': False, 'problem': GEDEELD.fout}
    x = klant_van_tenant(c)
    reg = (_gedeeld('fortify-register').get(str(c.tid or '').lower()) or {})
    if not x:
        return {'available': False, 'configured': True, 'register': reg, 'problem': '; '.join(_klantfouten()),
                'canLink': is_directie(c.staat) or is_beheerder(c.staat)}
    return {'available': True, 'configured': True, 'platform': x['platform'], 'platformName': PLATFORMS[x['platform']]['naam'],
            'customerId': x['id'], 'customer': x['name'], 'actionsUrl': fortify_url(x['platform'], x['id']),
            'dashboardUrl': fortify_url(x['platform'], x['id'], 'dashboard'), 'templatesUrl': fortify_url(x['platform'], x['id'], 'templates'),
            'ongoingUrl': fortify_url(x['platform'], x['id'], 'ongoing'), 'completedUrl': fortify_url(x['platform'], x['id'], 'completed'),
            'snapshotsUrl': fortify_url(x['platform'], x['id'], 'snapshots'), 'register': reg}


@api('siem.fortify.log')
def siem_fortify_log(c: Ctx, b: dict) -> dict:
    """{items: [{id, title, gainPct}], how: apply|dismiss|template, note?, ticketId?, undo?}: vastleggen dat Secure Score-acties via
    Fortify zijn toegepast of bewust genegeerd (Fortify heeft geen API). De Secure Score van Microsoft bevestigt het daarna."""
    _zet_auth(c)
    tid = str(c.tid or '').lower()
    if not tid:
        raise ApiFout('Open eerst de klant.')
    items = [x for x in (b.get('items') or []) if isinstance(x, dict) and x.get('id')][:300]
    if not items:
        raise ApiFout('Kies de acties.')
    hoe = b.get('how') if b.get('how') in ('apply', 'dismiss', 'template') else 'apply'
    if hoe == 'dismiss' and len(str(b.get('note') or '').strip()) < 5:
        raise ApiFout('Schrijf waarom deze actie bewust niet wordt toegepast (bijv. de klant gebruikt een ander product).')
    wie = _wie(c)
    with _lock:
        alles = _gedeeld('fortify-register', True)
        reg = alles.setdefault(tid, {})
        for x in items:
            if b.get('undo'):
                reg.pop(x['id'], None)
            else:
                reg[x['id']] = {'how': hoe, 'by': wie, 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'title': str(x.get('title') or '')[:200],
                                'gainPct': x.get('gainPct'), 'note': str(b.get('note') or '')[:1000], 'ticketId': b.get('ticketId')}
        _bewaar('fortify-register', alles)
    if b.get('ticketId') and not b.get('undo'):
        from .context import API
        woord = {'apply': 'toegepast via Fortify', 'dismiss': 'bewust niet toegepast (Dismiss in Fortify)', 'template': 'toegepast via een Fortify-template'}[hoe]
        try:
            API['sd.notitie'](c, {'id': int(b['ticketId']), 'title': 'Secure Score via Fortify',
                                  'text': f"Secure Score-acties {woord}:\n" + '\n'.join(f"- {x.get('title')} (+{float(x.get('gainPct') or 0):.1f}%)" for x in items)
                                          + (f"\n\n{b['note']}" if b.get('note') else '') + '\n\nMicrosoft werkt de Secure Score binnen 24-48 uur bij.'})
        except (ApiFout, ValueError) as e:
            log.info('Kaseya SIEM: notitie bij Fortify: %s', e)
    c.L(f"Secure Score: {len(items)} actie(s) {'teruggezet' if b.get('undo') else {'apply': 'via Fortify toegepast', 'dismiss': 'in Fortify genegeerd', 'template': 'via Fortify-template'}[hoe]}"
        + ': ' + ', '.join(str(x.get('title'))[:60] for x in items[:8]) + '.')
    return {'register': alles.get(tid, {})}


@api('siem.fortify.overzicht')
def siem_fortify_overzicht(c: Ctx, b: dict) -> dict:
    """Per klant met Kaseya SIEM / SaaS Alerts: Microsoft 365-koppeling en wat er via Fortify is vastgelegd."""
    _zet_auth(c)
    reg = _gedeeld('fortify-register')
    uit = []
    for x in _klant_kaart(c).values():
        r = reg.get(x.get('tid') or '', {}) if x.get('tid') else {}
        uit.append({**x, 'platformName': PLATFORMS[x['platform']]['naam'], 'actionsUrl': fortify_url(x['platform'], x['id']),
                    'applied': sum(1 for v in r.values() if v['how'] in ('apply', 'template')), 'dismissed': sum(1 for v in r.values() if v['how'] == 'dismiss'),
                    'last': max((v['at'] for v in r.values()), default='')})
    return {'customers': sorted(uit, key=lambda x: (not x.get('tid'), x['name'].lower())), 'errors': _klantfouten(),
            'portals': {p: fortify_url(p, '', 'dashboard') for p in _koppeling()}}
