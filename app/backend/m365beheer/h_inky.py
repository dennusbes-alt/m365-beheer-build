"""E-mailbeveiliging > INKY (spamfilter voor inkomende mail): overzicht per klant (team), gemelde e-mails (reported mail)
afhandelen, observaties (berichten zoeken met alle acties), allow/block-lijsten, DMARC/DNS per beschermd domein en een
PDF-rapportage per klant of voor alle klanten.

INKY External API 1.16.0 (docs.eu.inkyphishfence.com, achter een login; op 1-1-2027 nagelopen tegen de OpenAPI-specificatie
en de handleidingen):
- basis https://api.eu.inkyphishfence.com (EU) of https://api.inkyphishfence.com (US); een sleutel werkt alleen in zijn regio.
- header `X-API-Key: inky_ext_...` (customer-issued sleutel, Settings > API Keys, op organisatieniveau, rechten 'Custom').
- /v1/me (sleutel, scope, rechten), /v1/teams (teams[], pagination.next_cursor).
- /beta/teams/{team}/statistics (+ /reasons, /result_categories): per dag, gesloten UTC-dagen, max 90 dagen, max 179 dagen terug,
  alleen per team (geen org-node).
- /beta/teams/{team}/messages: zoeken (since/until max 90 dagen, threat_level, sender, recipient, from_domain, delivery_target,
  result_category, reported, detail); een org-node zoekt in alle teams. Geen inhoud, geen verwijderen/vrijgeven via de API.
- /beta/reported_mail (records[], poll_from; zelfde eerste pagina binnen 60 s = POLLED_TOO_SOON), detail per team/record,
  :remediate (verdict safe|spam|phish), /beta/reported_mail:remediate en :dismiss (bulk, targets[{record_id}]),
  items/{item}:remediate, items/{item}/reports/{id}:review (status confirmed|rejected), items/{item}/actions (+ actions:apply).
- /beta/teams/{team}/allow_list en block_list (GET, POST, PATCH, DELETE), /beta/result_types.
- Bulk (:remediate/:dismiss) antwoordt ALTIJD 200; per record `result` als TEKST ('ok'|'denied'|'error') + `reason`.
- /beta/vips en /beta/teams/{team}/vips (+ :batch, sleutel `vips`): alleen per team, erft niet over.
- /beta/admins en /beta/teams/{team}/admins (viewer|analyst|policy_admin|super_admin); alleen e-mailaccounts zijn te wijzigen.
- /v1/usage (postvakken per team) en /beta/teams/{team}/billable_users.
- Onbekende query-parameters of velden in de body geven een 400. De rechten van een bestaande sleutel zijn in INKY aan te passen
  (Settings > API Keys > Edit permissions), de sleutel zelf blijft gelijk.
Kan NIET via de API: mail verwijderen of vrijgeven uit quarantaine, de inhoud lezen, een klant aanmaken. Beleid en banners ook niet; dat gaat via het INKY-venster (h_inkybeleid.py).
DMARC-monitoring van INKY zit NIET in de API: het DMARC-tabblad controleert daarom live de DNS-records (DMARC, SPF, DKIM, MX)
van de beschermde domeinen per team. Koppeling gedeeld ('inky' in de verborgen SharePoint-lijst), alleen de app-beheerder.
NIET getest met een echte INKY-sleutel: veldnamen worden bij de eerste opvraging gelogd ('INKY ...: velden').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import requests

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder, is_directie

log = logging.getLogger('m365beheer')
BASIS = {'eu': 'https://api.eu.inkyphishfence.com', 'us': 'https://api.inkyphishfence.com'}
CONSOLE = {'eu': 'https://app.eu.inkyphishfence.com', 'us': 'https://app.inkyphishfence.com'}
_S = requests.Session()
_S.mount('https://', requests.adapters.HTTPAdapter(pool_connections=2, pool_maxsize=12))
_CACHE: dict = {}
_GELOGD: set = set()
_lock = threading.Lock()

FOUTEN = {
    'INVALID_API_KEY': 'INKY weigert de API-sleutel (verkeerde regio EU/US, of de sleutel is ingetrokken).',
    'EXPIRED_API_KEY': 'De INKY API-sleutel is verlopen. Maak een nieuwe aan in INKY (Settings > API Keys).',
    'MISSING_API_KEY': 'Geen INKY API-sleutel meegestuurd.',
    'FORBIDDEN': 'De INKY API-sleutel heeft hiervoor geen recht.',
    'NOT_ENTITLED': 'INKY staat dit niet toe voor dit account: hiervoor is een actieve Kaseya-relatie nodig. Vraag het na bij INKY.',
    'NO_SUBSCRIPTION': 'Deze klant heeft geen actief INKY-abonnement.',
    'TEAM_SUSPENDED': 'Deze klant is geschorst in INKY: bekijken kan, wijzigen niet.',
    'NOT_FOUND': 'Niet (meer) gevonden in INKY, of buiten het bereik van de sleutel. Vernieuw de lijst.',
    'CONFLICT': 'Dit bestaat al of is al afgehandeld in INKY.',
    'DETECTION_DERIVED': 'Deze soort uitzondering kan alleen vanuit het bericht zelf: open de gemelde e-mail en kies "Blokkeren / toestaan".',
    'READ_ONLY_ENTRY': 'Deze regel is door INKY zelf aangemaakt en kan niet worden gewijzigd, alleen verwijderd.',
    'ROLE_NOT_GRANTABLE': 'Deze rol mag de API-sleutel hier niet geven of weghalen. Super Admin op het hoogste niveau regel je in de INKY-console.',
    'ROLE_NOT_PROVISIONED': 'Deze rol bestaat niet bij deze klant in INKY. Vraag INKY om hem aan te zetten.',
    'RATE_LIMITED': 'INKY is even te druk met verzoeken. Probeer het over een minuut opnieuw.',
    'POLLED_TOO_SOON': 'INKY geeft dezelfde lijst maar een keer per minuut. Probeer het zo opnieuw.',
    'SERVICE_OVERLOADED': 'INKY is tijdelijk overbelast. Probeer het over een paar minuten opnieuw.',
    'UPSTREAM_UNAVAILABLE': 'Een onderdeel van INKY is nu niet bereikbaar. Probeer het over een paar minuten opnieuw.',
    'INTERNAL_ERROR': 'INKY heeft een storing. Probeer het over een paar minuten opnieuw.',
}


# ---------------------------------------------------------------- koppeling
def _sleutels() -> dict | None:
    w = GEDEELD.lees_raw('inky', 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if d and d.get('key') and d.get('region') in BASIS else None


def _params(p: dict | None) -> list | None:
    """Query-parameters: lege weg, booleans als true/false, lijsten herhaald (reason=..&reason=..)."""
    if not p:
        return None
    uit = []
    for k, v in p.items():
        if v is None or v == '' or v == []:
            continue
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            uit.append((k, 'true' if x is True else 'false' if x is False else str(x)))
    return uit


def _p(x) -> str:
    """Deel van een pad (team, record, regel, e-mailadres) veilig in de URL; '$' van een organisatie mag blijven staan."""
    return quote(str(x or ''), safe='$')


WERKWOORD_NL = {'read': 'bekijken', 'create': 'toevoegen', 'modify': 'wijzigen', 'delete': 'verwijderen', 'execute': 'afhandelen'}
FAMILIE = {'reported_mail': 'Reported Mail', 'allow_list': 'Allow List', 'block_list': 'Block List', 'vip_list': 'VIP List', 'admins': 'Admins',
           'messages': 'Messages', 'statistics': 'Statistics', 'billable_users': 'Billable Users'}


def _recht(methode: str, pad: str) -> tuple[str, str]:
    """Welk recht hoort bij deze aanroep (voor de melding en het logboek)."""
    m = re.search(r'/(reported_mail|allow_list|block_list|vips|admins|messages|statistics|billable_users)\b', pad)
    if not m:
        return '', ''
    ns = {'vips': 'vip_list'}.get(m.group(1), m.group(1))
    if ns == 'reported_mail':
        return ns, 'execute' if methode != 'GET' or pad.endswith('/actions') else 'read'
    return ns, {'GET': 'read', 'POST': 'create', 'PATCH': 'modify', 'DELETE': 'delete'}.get(methode, 'read')


def _vinkje(ns: str, op: str) -> str:
    """Zoals het vinkje in de INKY-console heet."""
    naam = {'execute': 'remediate' if ns == 'reported_mail' else 'wildcard (*)'}.get(op, op)
    return f'{FAMILIE.get(ns, ns)} > {naam}'


def _geen_recht(ns: str, op: str, extra: str = '') -> str:
    return (f'De INKY-sleutel mag dit nog niet. Zet in INKY bij Settings > API Keys > Edit permissions het vinkje "{_vinkje(ns, op)}" aan{extra} '
            '(kan alleen een Super Admin; de sleutel zelf blijft gelijk). Na een minuut werkt het.')


def _req(methode: str, pad: str, params: dict | None = None, body=None, sl: dict | None = None):
    sl = sl or _sleutels()
    if not sl:
        raise ApiFout('INKY is nog niet gekoppeld (Instellingen > E-mailbeveiliging).')
    r = None
    for poging in range(4):
        try:
            r = _S.request(methode, BASIS[sl['region']] + pad, params=_params(params), json=body, timeout=60, allow_redirects=False,
                           headers={'X-API-Key': sl['key'], 'Accept': 'application/json'})
        except requests.RequestException as e:
            if poging < 3:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'INKY is niet bereikbaar ({type(e).__name__}).') from None
        code = ''
        if r.status_code >= 400:
            try:
                code = ((r.json() or {}).get('error') or {}).get('code') or ''
            except ValueError:
                pass
        if r.status_code == 429 and code != 'POLLED_TOO_SOON' and poging < 3:
            na = str(r.headers.get('Retry-After') or '')   # kan ook een datum zijn
            time.sleep(min(30, int(na) if na.isdigit() else 2 * (poging + 1)))
            continue
        if r.status_code in (500, 502, 503, 504) and code not in ('AUDIT_UNAVAILABLE',) and poging < 2:
            time.sleep(1.5 * (poging + 1))
            continue
        break
    if r.status_code >= 400:
        try:
            e = (r.json() or {}).get('error') or {}
        except ValueError:
            e = {}
        code = e.get('code') or ''
        if code == 'AUDIT_UNAVAILABLE':   # de wijziging is wel doorgevoerd
            return {}
        # Het pad zonder kenmerken (geen teams, adressen of id's in het logboek)
        log.info('INKY weigert %s %s: %s %s %s', methode, _kaal(pad), r.status_code, code, str(e.get('message') or '')[:200])
        tekst = FOUTEN.get(code) or f"INKY kon dit niet uitvoeren ({r.status_code}): {(e.get('message') or r.text or '')[:220]}"
        if code == 'FORBIDDEN':
            with _lock:
                _CACHE.pop('me', None)   # de rechten kunnen net zijn aangepast: knoppen opnieuw bepalen
            ns, op = _recht(methode, pad)
            m = re.search(r'\b(reported_mail|allow_list|block_list|vip_list|admins|messages|statistics|billable_users)\.(\w+)', str(e.get('message') or ''))
            if m:
                ns, op = m.groups()
            if ns:
                tekst = _geen_recht(ns, op)
        if code in ('VALIDATION_ERROR', 'BAD_REQUEST', 'INVALID_REQUEST_BODY') and e.get('message'):
            tekst = f"INKY accepteert dit niet: {str(e['message'])[:240]}"
        fout = ApiFout(tekst, r.status_code)
        fout.code = code
        fout.details = e.get('details') or {}
        na = str(r.headers.get('Retry-After') or '')
        fout.retry = int(na) if na.isdigit() else 0
        raise fout
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def _kaal(pad: str) -> str:
    """Pad zonder team, record, adres of regelnummer, voor het logboek."""
    pad = re.sub(r'/teams/[^/]+', '/teams/{team}', pad)
    return re.sub(r'/(reported_mail|items|reports|vips|admins|allow_list|block_list)/[^/:]+', r'/\1/{id}', pad)


def _velden(soort: str, d) -> None:
    if soort not in _GELOGD and isinstance(d, dict) and d:
        _GELOGD.add(soort)
        log.info('INKY %s: velden %s', soort, sorted(d.keys())[:60])


def _alles(pad: str, sleutel: str, params: dict | None = None, limiet: int = 999, max_: int = 5000) -> list[dict]:
    uit, cursor = [], None
    while len(uit) < max_:
        j = _req('GET', pad, {**(params or {}), 'limit': limiet, 'cursor': cursor})
        uit += j.get(sleutel) or []
        cursor = (j.get('pagination') or {}).get('next_cursor')
        if not cursor:
            break
    return uit


def _bewaar(k, ttl: float, fn):
    with _lock:
        item = _CACHE.get(k)
        if item and time.time() - item[0] < ttl:
            return item[1]
    w = fn()
    with _lock:
        _CACHE[k] = (time.time(), w)
    return w


def _me(vers: bool = False) -> dict:
    if vers:
        _CACHE.pop('me', None)
    return _bewaar('me', 300, lambda: _req('GET', '/v1/me'))


def _rechten() -> dict:
    """{'reported_mail': ['read', 'execute'], ...} uit /v1/me (namen zoals INKY ze geeft)."""
    p = (_me() or {}).get('permissions') or {}
    if isinstance(p, list):   # ['messages.read', ...]
        d: dict = {}
        for x in p:
            ns, _, v = str(x).partition('.')
            d.setdefault(ns, []).append(v)
        return d
    return {k: list(v) if isinstance(v, (list, tuple)) else [v] for k, v in p.items()}


def _mag(ns: str, *werkwoord: str) -> bool:
    r = _rechten().get(ns) or []
    return any(w in r for w in werkwoord)


def _eis(ns: str, op: str) -> None:
    """Vooraf controleren, zodat er nooit half werk gebeurt; net aangepaste rechten worden een keer vers opgehaald."""
    if _mag(ns, op):
        return
    _me(vers=True)
    if not _mag(ns, op):
        raise ApiFout(_geen_recht(ns, op), 403)


def _teams(vers: bool = False) -> list[dict]:
    if vers:
        _CACHE.pop('teams', None)

    def haal():
        ruw = _alles('/v1/teams', 'teams')
        if ruw:
            _velden('team', ruw[0])
        uit = []
        for t in ruw:
            tid = t.get('team_id') or t.get('teamid')
            if not tid:
                continue
            doms = [str(d.get('domain') if isinstance(d, dict) else d).lower() for d in (t.get('domains') or []) if d]
            uit.append({'id': str(tid), 'name': t.get('team_label') or t.get('label') or str(tid), 'kind': t.get('kind') or 'team',
                        'parent': t.get('parent_team_id') or t.get('parent_teamid'), 'disabled': bool(t.get('disabled')),
                        'domains': [d for d in doms if d and d != 'none'], 'created': t.get('created_at') or ''})
        return sorted(uit, key=lambda x: x['name'].lower())
    return _bewaar('teams', 900, haal)


def _klantteams() -> list[dict]:
    return [t for t in _teams() if t['kind'] != 'org' and not t['disabled']]


def _root() -> str:
    """Team-ID om in alle teams tegelijk te zoeken (org-node van de sleutel)."""
    me = _me() or {}
    tid = str(me.get('team_id') or me.get('teamid') or '')
    if tid:
        return tid
    org = next((t for t in _teams() if t['kind'] == 'org' and not t['parent']), None)
    return org['id'] if org else ''


def _teamnaam(tid) -> str:
    t = next((t for t in _teams() if t['id'] == str(tid)), None)
    if t and t['kind'] == 'org':
        return 'Alle klanten' if not t['parent'] or t['id'] == _root() else f"Alle klanten onder {t['name']}"
    return t['name'] if t else str(tid or '')


# ---------------------------------------------------------------- periode
def _dag(s, standaard: date) -> date:
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return standaard


def _periode(b: dict, standaard: int = 30) -> tuple[date, date]:
    vandaag = datetime.now(timezone.utc).date()
    tot = min(_dag(b.get('until'), vandaag), vandaag)
    van = _dag(b.get('since'), tot - timedelta(days=standaard - 1))
    if van > tot:
        van, tot = tot, van
    return van, tot


def _stat_periode(van: date, tot: date) -> tuple[date, date]:
    """Statistiek: alleen afgesloten dagen (t/m gisteren UTC), max 90 dagen, niet verder dan 179 dagen terug."""
    gisteren = datetime.now(timezone.utc).date() - timedelta(days=1)
    tot = min(tot, gisteren)
    van = max(van, gisteren - timedelta(days=178), tot - timedelta(days=89))
    return min(van, tot), tot


def _iso(d: date, eind: bool = False) -> str:
    if eind:
        nu = datetime.now(timezone.utc)
        if d >= nu.date():
            return nu.strftime('%Y-%m-%dT%H:%M:%SZ')
        return d.isoformat() + 'T23:59:59Z'
    return d.isoformat() + 'T00:00:00Z'


# ---------------------------------------------------------------- status en koppelen
@api('ik.status')
def ik_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    sl = _sleutels()
    uit = {'configured': bool(sl), 'admin': is_beheerder(c.staat), 'region': sl['region'] if sl else '',
           'console': CONSOLE[sl['region']] if sl else ''}
    if sl and b.get('details'):
        try:
            me = _me(vers=bool(b.get('fresh')))
            uit.update(perm=_rechten(), key=me.get('key_name') or me.get('key_prefix') or '', scope=me.get('scope_type') or '',
                       expires=me.get('expires_at') or '', rotated=me.get('status') == 'rotated',
                       missing=_mist(_rechten()), checks=_controles(_rechten()))
        except ApiFout as e:
            uit['error'] = str(e)
    return uit


NODIG = [('reported_mail', 'read', 'Gemelde e-mails bekijken'), ('reported_mail', 'execute', 'Gemelde e-mails afhandelen'),
         ('messages', 'read', 'Observaties (berichten zoeken)'), ('statistics', 'read', 'Statistiek per klant'),
         ('allow_list', 'read', 'Allow-lijst bekijken'), ('allow_list', 'create', 'Afzenders toestaan'), ('allow_list', 'modify', 'Uitzonderingen wijzigen of uitzetten'),
         ('allow_list', 'delete', 'Uitzonderingen verwijderen'), ('allow_list', 'execute', 'Alles toestaan voor een afzender (wildcard)'),
         ('block_list', 'read', 'Block-lijst bekijken'), ('block_list', 'create', 'Afzenders blokkeren'), ('block_list', 'modify', 'Blokkades wijzigen of uitzetten'),
         ('block_list', 'delete', 'Blokkades verwijderen'),
         ('vip_list', 'read', "VIP's bekijken"), ('vip_list', 'create', "VIP's toevoegen"), ('vip_list', 'modify', "VIP's wijzigen"), ('vip_list', 'delete', "VIP's verwijderen"),
         ('admins', 'read', 'Beheerders bekijken'), ('admins', 'create', 'Beheerders toevoegen'), ('admins', 'modify', 'Rol van beheerders wijzigen'), ('admins', 'delete', 'Beheerders verwijderen'),
         ('billable_users', 'read', 'Gebruikers die INKY factureert')]
OPTIONEEL = {('allow_list', 'execute')}   # bewust zwaar recht: alleen melden, niet als fout tellen


def _controles(perm: dict) -> list[dict]:
    return [{'key': f'{ns}.{op}', 'label': t, 'ok': op in (perm.get(ns) or []), 'optional': (ns, op) in OPTIONEEL, 'tick': _vinkje(ns, op)} for ns, op, t in NODIG]


def _mist(perm: dict) -> list[str]:
    return [x['label'] for x in _controles(perm) if not x['ok'] and not x['optional']]


@api('ik.keys.set')
def ik_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    sl = {'region': str(b.get('region') or 'eu').lower(), 'key': str(b.get('key') or '').strip()}
    if sl['region'] not in BASIS:
        raise ApiFout('Kies de regio EU of US.')
    if not sl['key'].startswith('inky_') or len(sl['key']) < 20:
        raise ApiFout('Vul de INKY API-sleutel in (begint met inky_ext_; INKY > Settings > API Keys).')
    try:
        me = _req('GET', '/v1/me', sl=sl)
    except ApiFout as e:
        if getattr(e, 'code', '') == 'INVALID_API_KEY':
            ander = 'us' if sl['region'] == 'eu' else 'eu'
            try:
                _req('GET', '/v1/me', sl={**sl, 'region': ander})
                raise ApiFout(f"Deze sleutel hoort bij de regio {ander.upper()}: kies {ander.upper()} en probeer opnieuw.") from None
            except ApiFout as e2:
                if 'hoort bij de regio' in str(e2):
                    raise
        raise
    _velden('me', me)
    GEDEELD.schrijf_raw('inky', json.dumps(sl))
    vergeet()
    c.L("INKY gekoppeld (gedeeld met alle Justdata-collega's).")
    return {'configured': True, 'scope': me.get('scope_type') or '', 'missing': _mist(_rechten())}


@api('ik.keys.delete')
def ik_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    GEDEELD.schrijf_raw('inky', None)
    vergeet()
    c.L('INKY-koppeling verwijderd (voor iedereen).')
    return {'configured': False}


def vergeet() -> None:
    with _lock:
        _CACHE.clear()
        _GEMELD.clear()
    _JOB.update(bezig=False, eind=0.0, teams=[], fout='', klaar=0, totaal=0, periode=None)


@api('ik.teams')
def ik_teams(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    t = _teams(vers=bool(b.get('fresh')))
    root = _root()
    return {'teams': [x for x in t if x['kind'] != 'org'], 'root': root, 'org': bool(root and next((x for x in t if x['id'] == root and x['kind'] == 'org'), None)),
            'perm': _rechten(), 'missing': _mist(_rechten()), 'directie': is_directie(c.staat)}


@api('ik.controle')
def ik_controle(c: Ctx, b: dict) -> dict:
    """Werkt alles? Leest elk onderdeel een keer echt (wijzigt niets) en zet het recht van de sleutel ernaast."""
    _zet_auth(c)
    perm = (_me(vers=True) or {}) and _rechten()
    team = next(iter(_klantteams()), None)
    nu = datetime.now(timezone.utc)
    gist = (nu.date() - timedelta(days=1)).isoformat()
    t = _p(team['id']) if team else ''
    proeven = [('Klanten', '', lambda: _req('GET', '/v1/teams', {'limit': 1})), ('Gebruik (postvakken)', '', lambda: _req('GET', '/v1/usage', {'limit': 1})),
               ('Gemelde e-mails', 'reported_mail', lambda: _req('GET', '/beta/reported_mail', {'limit': 1, 'updated_since': (nu - timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ')})),
               ('Allow-lijst', 'allow_list', lambda: _req('GET', '/beta/allow_list', {'limit': 1})), ('Block-lijst', 'block_list', lambda: _req('GET', '/beta/block_list', {'limit': 1})),
               ("VIP's", 'vip_list', lambda: _req('GET', '/beta/vips', {'limit': 1})), ('Beheerders', 'admins', lambda: _req('GET', '/beta/admins', {'limit': 1}))]
    if t:
        proeven += [('Observaties', 'messages', lambda: _req('GET', f'/beta/teams/{t}/messages', {'limit': 1, 'since': (nu - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')})),
                    ('Statistiek', 'statistics', lambda: _req('GET', f'/beta/teams/{t}/statistics', {'since': gist, 'until': gist})),
                    ('Gefactureerde gebruikers', 'billable_users', lambda: _req('GET', f'/beta/teams/{t}/billable_users', {'limit': 1}))]

    def doe(x):
        naam, ns, fn = x
        try:
            fn()
            return {'label': naam, 'ok': True, 'text': 'werkt'}
        except ApiFout as e:
            if getattr(e, 'code', '') == 'POLLED_TOO_SOON':   # net nog gelezen (twee keer geklikt, of een collega): het onderdeel werkt dus
                return {'label': naam, 'ok': True, 'text': 'werkt'}
            return {'label': naam, 'ok': False, 'text': str(e), 'ns': ns}
    with ThreadPoolExecutor(max_workers=4) as ex:
        lezen = list(ex.map(achtergrond_fn(doe), proeven))
    return {'reads': lezen, 'checks': _controles(perm), 'missing': _mist(perm)}


# ---------------------------------------------------------------- overzicht per klant (statistiek), achtergrondklus
_JOB: dict = {'bezig': False, 'eind': 0.0, 'teams': [], 'fout': '', 'klaar': 0, 'totaal': 0, 'periode': None}
_jl = threading.Lock()


def _stat_team(t: dict, van: date, tot: date) -> dict:
    p = {'since': van.isoformat(), 'until': tot.isoformat()}
    r = {'id': t['id'], 'name': t['name'], 'domains': t['domains'], 'neutral': 0, 'caution': 0, 'danger': 0, 'days': [], 'reasons': [], 'categories': {}}
    try:
        s = _req('GET', f"/beta/teams/{_p(t['id'])}/statistics", p)
        dagen = s.get('days') or []
        if dagen:
            _velden('statistiek-dag', dagen[0])
        for d in dagen:
            r['days'].append({'date': d.get('date'), 'neutral': int(d.get('neutral') or 0), 'caution': int(d.get('caution') or 0), 'danger': int(d.get('danger') or 0)})
        for k in ('neutral', 'caution', 'danger'):
            r[k] = sum(d[k] for d in r['days'])
        if r['caution'] or r['danger']:
            rs = _req('GET', f"/beta/teams/{_p(t['id'])}/statistics/reasons", p).get('reasons') or []
            som: dict = {}
            for x in rs:
                k = x.get('reason') or x.get('code') or '?'
                g = som.setdefault(k, {'code': k, 'label': _soort_nl(k, x.get('label')), 'count': 0})
                g['count'] += int(x.get('count') or 0)
            r['reasons'] = sorted(som.values(), key=lambda x: -x['count'])[:15]
    except ApiFout as e:
        r['error'] = str(e)[:200]
    r['total'] = r['neutral'] + r['caution'] + r['danger']
    return r


def _categorieen(tid: str, van: date, tot: date) -> dict:
    rs = _req('GET', f'/beta/teams/{_p(tid)}/statistics/result_categories', {'since': van.isoformat(), 'until': tot.isoformat()}).get('result_categories') or []
    uit: dict = {}
    for x in rs:
        k = x.get('result_category') or '?'
        uit[k] = uit.get(k, 0) + int(x.get('count') or 0)
    return uit


def _start(van: date, tot: date) -> None:
    with _jl:
        if _JOB['bezig']:
            return
        zelfde = _JOB['periode'] == (van, tot) and bool(_JOB['teams'])
        _JOB.update(bezig=True, fout='', klaar=0, totaal=0, periode=(van, tot))
        if not zelfde:
            _JOB['teams'] = []

    def alles():
        nieuw: list = []
        try:
            teams = _klantteams()
            with _jl:
                _JOB['totaal'] = len(teams)

            def een(t):
                r = _stat_team(t, van, tot)
                with _jl:
                    nieuw.append(r)
                    if not zelfde:
                        _JOB['teams'] = list(nieuw)
                    _JOB['klaar'] += 1
            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(achtergrond_fn(een), teams))
            with _jl:
                _JOB['teams'] = nieuw
        except Exception as e:  # noqa: BLE001
            with _jl:
                _JOB['fout'] = str(e)[:300]
            log.info('INKY-overzicht niet gelukt: %s', e)
        finally:
            with _jl:
                _JOB.update(bezig=False, eind=time.time())
    threading.Thread(target=achtergrond_fn(alles), daemon=True, name='inky').start()


@api('ik.overzicht')
def ik_overzicht(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not _sleutels():
        return {'configured': False, 'admin': is_beheerder(c.staat)}
    van, tot = _stat_periode(*_periode(b))
    with _jl:
        bezig, eind, per = _JOB['bezig'], _JOB['eind'], _JOB['periode']
    if not bezig and (b.get('fresh') or not eind or time.time() - eind > 900 or per != (van, tot)):
        if b.get('fresh'):
            _CACHE.pop('teams', None)
        _start(van, tot)
    with _jl:
        teams = sorted(_JOB['teams'], key=lambda t: (-t['danger'], -t['caution'], t['name'].lower()))
        return {'configured': True, 'admin': is_beheerder(c.staat), 'busy': _JOB['bezig'], 'done': _JOB['klaar'], 'total': _JOB['totaal'],
                'since': van.isoformat(), 'until': tot.isoformat(), 'error': _JOB['fout'], 'teams': teams,
                'at': datetime.fromtimestamp(_JOB['eind']).strftime('%H:%M') if _JOB['eind'] else '',
                'region': (_sleutels() or {}).get('region', ''), 'console': CONSOLE.get((_sleutels() or {}).get('region', 'eu'))}


# ---------------------------------------------------------------- gemelde e-mails (reported mail)
def _record(x: dict) -> dict:
    items = []
    for it in x.get('items') or []:
        items.append({'id': it.get('id'), 'messageId': it.get('rfc822_message_id') or '', 'sender': it.get('sender') or '', 'status': it.get('status') or '',
                      'direction': it.get('direction') or '', 'source': it.get('source_type') or '', 'comment': it.get('comment') or '',
                      'created': it.get('created_at') or '', 'reports': [{'id': r.get('id'), 'label': r.get('label') or '', 'status': r.get('status') or '',
                                                                          'by': r.get('contact_email') or '', 'comment': r.get('comment') or '',
                                                                          'at': r.get('reported_at') or '', 'reviewedBy': r.get('reviewed_by') or ''}
                                                                         for r in (it.get('reports') or [])]})
    tid = str(x.get('team_id') or '')
    return {'id': x.get('id'), 'teamId': tid, 'team': _teamnaam(tid), 'title': x.get('title') or '', 'status': x.get('status') or '',
            'severity': x.get('severity') or '', 'priority': x.get('priority') or '', 'route': x.get('queue_route') or '', 'type': x.get('record_type') or '',
            'resolution': x.get('resolution') or '', 'summary': x.get('resolution_summary') or '', 'details': x.get('details') or '',
            'assigned': x.get('assigned_to') or '', 'created': x.get('created_at') or '', 'updated': x.get('updated_at') or '',
            'resolved': x.get('resolved_at') or x.get('closed_at') or '', 'ticket': x.get('external_ticket') or None,
            'itemCount': int(x.get('item_count') or len(items)), 'items': items,
            'reporters': sorted({r['by'] for it in items for r in it['reports'] if r['by']}),
            'labels': sorted({r['label'] for it in items for r in it['reports'] if r['label']})}


@api('ik.gemeld')
def ik_gemeld(c: Ctx, b: dict) -> dict:
    """Gemelde e-mails in de periode (aangemaakt, of bijgewerkt incl. afgehandelde als 'closed' aan staat)."""
    _zet_auth(c)
    van, tot = _periode(b)
    dicht = bool(b.get('closed'))
    ruw = _gemeld_lijst(str(b.get('teamId') or ''), van, tot, dicht, vers=bool(b.get('fresh')))
    zoek, ernst = str(b.get('search') or '').strip().lower(), b.get('severity') or ''
    rs = [_record(x) for x in ruw if (not ernst or x.get('severity') == ernst) and (not zoek or zoek in str(x.get('title') or '').lower())]
    rs.sort(key=lambda r: r['created'], reverse=True)
    return {'records': rs, 'since': van.isoformat(), 'until': tot.isoformat(), 'canAct': _mag('reported_mail', 'execute'),
            'canBlock': _mag('block_list', 'create'), 'canAllow': _mag('allow_list', 'create'), 'canAllowAll': _mag('allow_list', 'execute'),
            'console': CONSOLE.get((_sleutels() or {}).get('region', 'eu'))}


# Gemelde e-mails: een keer de hele periode lezen, daarna alleen ophalen wat veranderd is (updated_since = poll_from), zoals INKY
# voorschrijft. Zo loopt de app nooit tegen 'POLLED_TOO_SOON' aan (zelfde lijst binnen 60 s; alle collega's delen een sleutel).
_GEMELD: dict = {}        # sleutel -> {at, vol, poll, recs: {id: ruw record}}
_gemeld_sloten: dict = {}
GEMELD_VERS = 45          # s: daarna bij openen vanzelf bijwerken
GEMELD_VOL = 1800         # s: daarna weer een volledige lijst


def _gemeld_lezen(pad: str, params: dict) -> tuple[list[dict], str]:
    uit, cursor, poll = [], None, ''
    for _ in range(60):
        try:
            j = _req('GET', pad, {**params, 'limit': 100, 'cursor': cursor})
        except ApiFout as e:
            if getattr(e, 'code', '') != 'POLLED_TOO_SOON' or cursor is not None:
                raise
            time.sleep(min(60, (getattr(e, 'retry', 0) or 20) + 1))
            j = _req('GET', pad, {**params, 'limit': 100})
        rs = j.get('records') or []
        if rs and not uit:
            _velden('gemelde e-mail', rs[0])
        uit += rs
        poll = j.get('poll_from') or poll
        cursor = (j.get('pagination') or {}).get('next_cursor')
        if not cursor:
            break
    return uit, poll


def _gemeld_lijst(tid: str, van: date, tot: date, dicht: bool, vers: bool = False) -> list[dict]:
    pad = f'/beta/teams/{_p(tid)}/reported_mail' if tid else '/beta/reported_mail'
    k = (pad, van, tot, dicht)
    with _lock:
        slot = _gemeld_sloten.setdefault(k, threading.Lock())
    with slot:   # gelijktijdige verzoeken wachten op een ophaalactie
        nu = time.time()
        d = _GEMELD.get(k)
        if d and nu - d['at'] < (3 if vers else GEMELD_VERS):
            pass
        elif d and d['poll'] and nu - d['vol'] < GEMELD_VOL:
            rs, poll = _gemeld_lezen(pad, {'updated_since': d['poll']})
            for x in rs:
                d['recs'][x.get('id')] = x
            d.update(at=nu, poll=poll or d['poll'])
        else:
            p = {'updated_since' if dicht else 'created_since': _iso(van), 'created_until': _iso(tot, eind=True)}
            rs, poll = _gemeld_lezen(pad, p)
            d = {'at': nu, 'vol': nu, 'poll': poll, 'recs': {x.get('id'): x for x in rs}}
            with _lock:
                _GEMELD[k] = d
    a, z = van.isoformat(), tot.isoformat()
    uit = []
    for x in list(d['recs'].values()):
        gemaakt, bij = str(x.get('created_at') or '')[:10], str(x.get('updated_at') or x.get('created_at') or '')[:10]
        if gemaakt > z or (bij if dicht else gemaakt) < a:
            continue
        if not dicht and _dicht(x):
            continue
        uit.append(x)
    return uit


def _dicht(x: dict) -> bool:
    """Klaar: record gesloten, of geen enkel bericht meer open (zo meldt INKY het bij bijwerken)."""
    its = x.get('items') or []
    return x.get('status') == 'closed' or (bool(its) and all(i.get('status') != 'open' for i in its) and int(x.get('item_count') or len(its)) <= len(its))


def _gemeld_bijwerken(recs: dict) -> None:
    """Afgehandelde records direct in de lijsten verwerken: {id: nieuw record, of None = gesloten}."""
    with _lock:
        lijsten = [d['recs'] for d in _GEMELD.values()]
    for lijst in lijsten:
        for rid, nieuw in recs.items():
            if rid not in lijst:
                continue
            if nieuw:
                lijst[rid] = {**lijst[rid], **nieuw}
            else:
                oud = lijst[rid]
                lijst[rid] = {**oud, 'status': 'closed', 'items': [{**i, 'status': 'resolved'} for i in (oud.get('items') or [])]}


VERDICT_NL = {'safe': 'veilig', 'spam': 'spam', 'phish': 'phishing'}


@api('ik.gemeld.actie')
def ik_gemeld_actie(c: Ctx, b: dict) -> dict:
    """Gemelde e-mail afhandelen: oordeel (veilig/spam/phishing) voor het hele record of één bericht, melding van een gebruiker
    bevestigen/afwijzen, of zonder oordeel sluiten (dismiss). Meerdere records tegelijk via targets."""
    _zet_auth(c)
    soort = b.get('soort')
    verdict = b.get('verdict')
    if soort in ('remediate', 'item') and verdict not in VERDICT_NL:
        raise ApiFout('Kies veilig, spam of phishing.')
    if soort not in ('remediate', 'item', 'review', 'dismiss'):
        raise ApiFout('Onbekende actie.')
    _eis('reported_mail', 'execute')
    targets = [t for t in (b.get('targets') or []) if t.get('id')]
    if soort == 'dismiss' or (soort == 'remediate' and len(targets) > 1):
        return _gemeld_bulk(c, soort, verdict, targets)
    tid, rid = str(b.get('teamId') or ''), str(b.get('id') or (targets[0]['id'] if targets else ''))
    if not tid or not rid:
        raise ApiFout('Kies een gemelde e-mail.')
    basis = f'/beta/teams/{_p(tid)}/reported_mail/{_p(rid)}'
    try:
        if soort == 'remediate':
            j = _req('POST', f'{basis}:remediate', body={'verdict': verdict})
            msg = f"Afgehandeld als {VERDICT_NL[verdict]}: {_aantal(j.get('reports_confirmed'), 'melding')} bevestigd, {j.get('reports_rejected') or 0} afgewezen."
        elif soort == 'item':
            j = _req('POST', f"{basis}/items/{_p(b['itemId'])}:remediate", body={'verdict': verdict})
            msg = f"Bericht afgehandeld als {VERDICT_NL[verdict]}{'; de hele melding is nu klaar' if j.get('record_closed') else '; er staan nog andere berichten open in deze melding'}."
        else:
            st = b.get('status')
            if st not in ('confirmed', 'rejected'):
                raise ApiFout('Kies bevestigen of afwijzen.')
            j = {'record': _req('POST', f"{basis}/items/{_p(b['itemId'])}/reports/{_p(b['reportId'])}:review", body={'status': st})}
            msg = f"Melding van de medewerker {'bevestigd' if st == 'confirmed' else 'afgewezen'}. Kies nog een oordeel om het bericht af te handelen."
    except ApiFout as e:
        if getattr(e, 'code', '') != 'CONFLICT':
            raise
        # Iemand anders was eerder (collega of de INKY-console): geen fout, wel de actuele stand tonen
        j, msg = {}, 'Deze melding was al afgehandeld (door een collega of in de INKY-console). De lijst is bijgewerkt.'
    rec = j.get('record') if isinstance(j.get('record'), dict) and (j.get('record') or {}).get('id') else None
    if rec is None:   # ook als INKY alleen het auditlog niet kon schrijven: de wijziging zelf is gedaan
        try:
            rec = _req('GET', basis)
        except ApiFout:
            rec = None
    _gemeld_bijwerken({rid: rec or (None if soort == 'remediate' else {})})
    c.L(f'INKY ({_teamnaam(tid)}): {msg}')
    return {'ok': 1, 'message': msg, 'record': _record(rec) if rec and rec.get('id') else None, 'closed': [rid] if (rec and _dicht(rec)) or soort == 'remediate' else []}


def _aantal(n, woord: str) -> str:
    n = int(n or 0)
    return f"{n} {woord}{'' if n == 1 else 'en'}"


REDEN_NL = [(re.compile(r'already', re.I), 'was al afgehandeld'), (re.compile(r'not on this record', re.I), 'dit bericht hoort niet meer bij de melding'),
            (re.compile(r'not found|unknown|scope', re.I), 'niet (meer) gevonden in INKY')]


def _reden_nl(t) -> str:
    return next((nl for re_, nl in REDEN_NL if re_.search(str(t or ''))), str(t or '') or 'INKY gaf geen reden')


def _gemeld_bulk(c: Ctx, soort: str, verdict, targets: list[dict]) -> dict:
    """Veel tegelijk (200 per keer). INKY antwoordt altijd 200; de uitkomst staat per record in `result` (tekst) en `reason`."""
    uniek = {str(t['id']): t for t in targets}
    if not uniek:
        raise ApiFout('Kies minstens een gemelde e-mail.')
    ids = list(uniek)
    ok, al, fouten, dicht, half = 0, 0, [], [], []
    for i in range(0, len(ids), 200):
        deel = ids[i:i + 200]
        body = {'targets': [{'record_id': x, **({'item_ids': uniek[x]['itemIds']} if uniek[x].get('itemIds') else {})} for x in deel]}
        if soort == 'remediate':
            body['verdict'] = verdict
        try:
            j = _req('POST', f"/beta/reported_mail:{'remediate' if soort == 'remediate' else 'dismiss'}", body=body)
        except ApiFout as e:
            if not ok and not al:
                raise
            fouten += [{'id': x, 'reason': str(e)} for x in deel]
            continue
        rs = [x for x in (j.get('results') or []) if isinstance(x, dict)]
        gezien = {str(x.get('record_id')): x for x in rs}
        for x in deel:
            r = gezien.get(x) or {'result': 'ok'}
            if str(r.get('result')) != 'ok':
                fouten.append({'id': x, 'reason': 'niet gevonden in INKY of buiten het bereik van de sleutel' if r.get('result') == 'denied' else _reden_nl(r.get('reason'))})
                continue
            if r.get('reason') == 'already-resolved':
                al += 1
            else:
                ok += 1
            (half if r.get('record_closed') is False else dicht).append(x)
    _gemeld_bijwerken({x: None for x in dicht})
    wat = f'afgehandeld als {VERDICT_NL[verdict]}' if soort == 'remediate' else 'gesloten zonder oordeel'
    msg = f"{ok} gemelde e-mail{'' if ok == 1 else 's'} {wat}{f', {al} waren al afgehandeld' if al else ''}{f', {len(fouten)} niet gelukt' if fouten else ''}."
    c.L(f'INKY: {msg}')
    return {'ok': ok, 'already': al, 'errors': [f"{uniek[f['id']].get('title') or f['id']}: {f['reason']}" for f in fouten][:20], 'failed': [f['id'] for f in fouten],
            'closed': dicht, 'message': msg}


SOORT_NL = {'blocked_sender': 'Geblokkeerde afzender', 'phishing_content': 'Phishing', 'spam_content': 'Spam', 'graymail': 'Nieuwsbrief / reclame',
            'potential_sender_risk': 'Waarschuwing over de afzender', '*': 'Alles (geen enkele controle meer)', 'first_time_sender': 'Eerste keer deze afzender',
            'spoofed_VIP': 'Doet zich voor als een VIP', 'possible_spoofed_VIP': 'Doet zich mogelijk voor als een VIP', 'spoofed_known_sender': 'Doet zich voor als een bekende afzender', 'unauthenticated_known_external_sender': 'Doet zich mogelijk voor als een bekende afzender', 'possible_spoofed_known_sender': 'Doet zich mogelijk voor als een bekende afzender', 'suspicious_URL': 'Verdachte link',
            'suspicious_sender': 'Verdachte afzender', 'newly_registered_domain': 'Net geregistreerd domein', 'qr_code': 'QR-code',
            'unsigned_sensitive_content': 'Gevoelige inhoud (geld, wachtwoord)', 'similar_to_reported_phish': 'Lijkt op eerder gemelde phishing',
            'similar_to_reported_spam': 'Lijkt op eerder gemelde spam', 'brand_impersonation': 'Nagemaakt merk', 'confusable_domain': 'Domein lijkt op een bekend domein',
            'spoofed_internal_sender': 'Doet zich voor als interne afzender', 'spoofed_internal_sender_recognized': 'Dienst verstuurt namens de klant (niet goed ingesteld)',
            'protected_file': 'Beveiligd bestand', 'macro_enabled_document': "Document met macro's", 'bad_attachment': 'Schadelijke bijlage',
            'phishing_site': 'Phishingsite', 'misleading_link': 'Misleidende link', 'misleading_replyto': 'Afwijkend antwoordadres',
            'free_web_host_URL': 'Link naar gratis webhosting', 'released_from_quarantine': 'Vrijgegeven uit quarantaine', 'phone_scam': 'Telefonische oplichting',
            'reply_bait': 'Lokt een antwoord uit', 'advance_fee_scam': 'Voorschotfraude', 'bitcoin_blackmail_scam': 'Afpersing met crypto', 'executable_file': 'Uitvoerbaar bestand',
            'burst_detected': 'Ineens veel mail', 'abused_service': 'Misbruikte dienst', 'blocked_sender_location': 'Afzender uit een geblokkeerd land'}


def _soort_nl(code, label='') -> str:
    """Reden of soort in het Nederlands; onbekend = zoals INKY hem noemt. (De _alt-vorm is dezelfde soort met andere velden.)"""
    k = str(code or '')
    return SOORT_NL.get(k) or SOORT_NL.get(k.removesuffix('_alt')) or label or k


def _crit_tekst(crit: dict) -> str:
    """Op welke mail de regel slaat, in gewone taal. Lege velden = geen beperking."""
    nl = {'from_email': 'van {}', 'sender_email': 'van {}', 'sender': 'van {}', 'from_domain': 'van iedereen @{}', 'sender_domain': 'van iedereen @{}',
          'domain': 'van domein {}', 'sender_ip': 'vanaf IP {}', 'received_via_email': 'doorgestuurd via {}', 'received_via_domain': 'doorgestuurd via {}',
          'replyto_email': 'met antwoordadres {}', 'replyto_domain': 'met antwoorddomein {}', 'display_name': 'met de naam "{}"', 'email_address': 'en adres {}',
          'url_domain': 'met een link naar {}', 'full_url': 'met de link {}', 'filename': 'met bijlage {}', 'sha256_hash': 'met bijlage (kenmerk) {}'}
    return ', '.join(nl.get(k, k + ' {}').format(str(v)[:90]) for k, v in (crit or {}).items() if v not in (None, '') and not isinstance(v, bool))


@api('ik.gemeld.voorstellen')
def ik_gemeld_voorstellen(c: Ctx, b: dict) -> dict:
    """Allow/block-regels die INKY voorstelt voor een gemeld bericht (actions), met 'bestaat al'."""
    _zet_auth(c)
    _eis('reported_mail', 'execute')
    try:
        j = _req('GET', f"/beta/teams/{_p(b['teamId'])}/reported_mail/{_p(b['id'])}/items/{_p(b['itemId'])}/actions")
    except ApiFout as e:
        if getattr(e, 'code', '') != 'NOT_FOUND':
            raise
        return {'actions': [], 'expired': True, 'text': 'INKY heeft de analyse van dit bericht niet meer, dus er zijn geen kant-en-klare regels. Je kunt hieronder zelf een regel maken.'}
    acts = j.get('actions') or []
    if acts:
        _velden('voorgestelde actie', acts[0])
    label = {}
    try:
        label = {r['code']: r['label'] for r in _soorten()}
    except ApiFout:
        pass
    uit = []
    for a in acts:
        crit, t, allow = a.get('criteria') or {}, a.get('result_type') or '', a.get('list') == 'allow'
        recht = ('allow_list' if allow else 'block_list', 'create')
        mag = _mag(*recht) and (not a.get('privileged') or _mag('allow_list', 'execute'))
        domein = bool(crit.get('from_domain') or crit.get('sender_domain') or crit.get('received_via_domain')) and not (crit.get('from_email') or crit.get('sender_email'))
        soort = label.get(t) or SOORT_NL.get(t) or t
        waar = _crit_tekst(crit) or str(a.get('description') or '')
        nl = f"{'Niet meer markeren als' if allow else 'Altijd markeren als'} {soort}: mail {waar}"
        if t == 'blocked_sender':
            nl = f'Blokkeren: mail {waar}'
        elif allow and a.get('privileged'):
            nl = f'Alles toestaan: mail {waar}'
        if a.get('if_authenticated'):
            nl += ' (alleen als de afzender echt is)'
        if a.get('if_unauthenticated'):
            nl += ' (alleen als de afzender niet echt blijkt)'
        wie = a.get('existing_entry') or {}
        uit.append({'id': a.get('action_id'), 'list': a.get('list'), 'type': t, 'text': nl, 'original': a.get('description') or '', 'exists': bool(a.get('already_exists')),
                    'by': wie.get('added_by') or '', 'privileged': bool(a.get('privileged')), 'wide': domein, 'criteria': crit, 'allowed': mag,
                    'why': '' if mag else _geen_recht('allow_list' if allow else 'block_list', 'execute' if a.get('privileged') and _mag(*recht) else 'create')})
    uit.sort(key=lambda a: (a['list'] != 'block', a['exists'], a['privileged'], a['wide']))   # smalste regel eerst
    return {'actions': uit, 'expired': False, 'text': ''}


@api('ik.gemeld.toepassen')
def ik_gemeld_toepassen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis('reported_mail', 'execute')
    try:
        j = _req('POST', f"/beta/teams/{_p(b['teamId'])}/reported_mail/{_p(b['id'])}/items/{_p(b['itemId'])}/actions:apply", body={'action_id': str(b['actionId'])})
    except ApiFout as e:
        if getattr(e, 'code', '') == 'CONFLICT':
            return {'exists': True, 'message': 'Deze regel bestond al, dus het is al geregeld.'}
        if getattr(e, 'code', '') == 'FORBIDDEN' and b.get('list') in ('allow', 'block'):
            raise ApiFout(_geen_recht(f"{b['list']}_list", 'create'), 403) from None
        if getattr(e, 'code', '') == 'NOT_FOUND':
            raise ApiFout('Dit voorstel is verlopen. Open "Blokkeren / toestaan" opnieuw, of maak zelf een regel.') from None
        raise
    lijst = 'allow-lijst' if j.get('list', b.get('list')) == 'allow' else 'block-lijst'
    c.L(f"INKY ({_teamnaam(b['teamId'])}): regel toegevoegd aan de {lijst} vanuit een gemelde e-mail.")
    _vergeet_lijst()
    return {'list': j.get('list'), 'entryId': j.get('entry_id'), 'message': f'Regel toegevoegd aan de {lijst}.'}


def _vergeet_lijst() -> None:
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] in ('lijst', 'vips', 'admins')]:
            _CACHE.pop(k, None)


# ---------------------------------------------------------------- observaties (berichten)
def _bericht(m: dict, tid_standaard: str = '') -> dict:
    s = m.get('sender') or {}
    tid = str(m.get('team_id') or tid_standaard)
    rep = m.get('reports') or m.get('user_reports') or {}
    uit = {'teamId': tid, 'team': _teamnaam(tid), 'mailbox': m.get('mailbox') or '', 'messageId': m.get('rfc822_message_id') or '',
           'received': m.get('received_at') or '', 'subject': m.get('subject') or '',
           'from': s.get('email') if isinstance(s, dict) else str(s), 'fromName': s.get('display_name') if isinstance(s, dict) else '',
           'fromDomain': s.get('domain') if isinstance(s, dict) else '', 'to': m.get('recipients') or [],
           'threat': m.get('threat_level') or 'neutral', 'reasons': [{'code': r.get('code'), 'label': _soort_nl(r.get('code'), r.get('label'))} for r in (m.get('reasons') or []) if isinstance(r, dict)],
           'delivery': m.get('delivery_target') or '', 'category': m.get('result_category') or '', 'direction': m.get('direction') or '',
           'brands': m.get('impersonated_brands') or [], 'sensitive': m.get('sensitive_categories') or [],
           'attachments': bool(m.get('has_attachments')), 'links': int(m.get('link_count') or m.get('total_links') or 0),
           'reports': {'open': int(rep.get('open') or 0), 'confirmed': int(rep.get('confirmed') or 0), 'rejected': int(rep.get('rejected') or 0)} if isinstance(rep, dict) else {}}
    if 'links' in m or 'attachments' in m or 'sender_ip' in m:
        uit['detail'] = {
            'links': [{'url': x.get('url'), 'domain': x.get('domain')} for x in (m.get('links') or []) if isinstance(x, dict)][:100],
            'attachments': [{'name': x.get('filename'), 'type': x.get('content_type'), 'size': x.get('size'), 'sha256': x.get('sha256')} for x in (m.get('attachments') or []) if isinstance(x, dict)],
            'replyTo': [x.get('email') for x in (m.get('reply_to') or []) if isinstance(x, dict)],
            'cc': [x.get('email') for x in (m.get('cc') or []) if isinstance(x, dict)],
            'ip': m.get('sender_ip') or '', 'country': m.get('sender_country_name') or m.get('sender_country_code') or '', 'helo': m.get('helo') or '',
            'envelopeFrom': m.get('envelope_from') or '', 'known': m.get('known_external_sender'), 'origin': m.get('origin') or '',
            'signals': {k: v for k, v in (m.get('provider_signals') or {}).items() if v is not None}}
    return uit


@api('ik.berichten')
def ik_berichten(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    van, tot = _periode(b, 7)
    van = max(van, tot - timedelta(days=89))
    tid = b.get('teamId') or _root()
    if not tid:
        raise ApiFout('Kies een klant.')
    p = {'since': _iso(van), 'until': _iso(tot, eind=True), 'limit': min(100, int(b.get('limit') or 100)), 'cursor': b.get('cursor') or None}
    for k in ('threat_level', 'sender', 'recipient', 'from_domain', 'delivery_target', 'result_category', 'rfc822_message_id', 'reason', 'brand', 'sensitive_category'):
        v = str(b.get(k) or '').strip()
        if v:
            p[k] = v
    for k, wat in (('sender', 'de afzender'), ('recipient', 'de ontvanger')):
        if p.get(k) and '@' not in p[k]:
            raise ApiFout(f"Vul bij {wat} het hele e-mailadres in. Zoeken op een domein kan bij 'Afzenderdomein'.")
    if p.get('from_domain'):
        p['from_domain'] = p['from_domain'].lower().split('@')[-1]
    if b.get('reported') is not None and b.get('reported') != '':
        p['reported'] = bool(b['reported'])
    if b.get('detail'):
        p['detail'] = True
    j = _req('GET', f'/beta/teams/{_p(tid)}/messages', p)
    ms = j.get('messages') or []
    if ms:
        _velden('bericht' + (' (detail)' if b.get('detail') else ''), ms[0])
    return {'messages': [_bericht(m, tid if b.get('teamId') else '') for m in ms], 'next': (j.get('pagination') or {}).get('next_cursor'),
            'since': van.isoformat(), 'until': tot.isoformat()}


@api('ik.bericht')
def ik_bericht(c: Ctx, b: dict) -> dict:
    """Details van één bericht (koppen, links, bijlagen, afzender-IP): opnieuw zoeken op Message-ID met detail=true."""
    _zet_auth(c)
    try:
        t = datetime.fromisoformat(str(b['received']).replace('Z', '+00:00'))
    except (KeyError, ValueError):
        t = datetime.now(timezone.utc)
    nu = datetime.now(timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    # Vanuit een gemelde e-mail is alleen bekend wanneer hij gemeld is: dan ruimer terugzoeken
    terug, door = (timedelta(days=45), timedelta(days=1)) if b.get('wide') else (timedelta(hours=1), timedelta(hours=1))
    if not b.get('messageId'):
        raise ApiFout('Dit bericht heeft geen Message-ID, dus INKY kan het niet terugvinden.')
    vorm = '%Y-%m-%dT%H:%M:%SZ'
    p = {'since': max(nu - timedelta(days=89), t - terug).strftime(vorm), 'until': min(nu, t + door).strftime(vorm),
         'rfc822_message_id': b['messageId'], 'detail': True, 'limit': 25}
    if b.get('mailbox'):
        p['recipient'] = b['mailbox']
    pad = f"/beta/teams/{_p(b['teamId'])}/messages"
    ms = _req('GET', pad, p).get('messages') or []
    if not ms and p.pop('recipient', None):   # doorgestuurd of alias: zonder ontvanger
        ms = _req('GET', pad, p).get('messages') or []
    if not ms:
        raise ApiFout('Het bericht is niet (meer) gevonden in INKY.')
    return {'message': _bericht(ms[0], b['teamId']), 'copies': len(ms)}


# ---------------------------------------------------------------- allow/block-lijsten
BLOK_SOORTEN = ('blocked_sender', 'phishing_content', 'spam_content', 'graymail', 'potential_sender_risk')
BLOK_VELDEN = ['from_email', 'from_domain', 'sender_ip']
VELD_NL = {'sender': 'E-mailadres of domein', 'domain': 'Domein', 'from_email': 'E-mailadres', 'from_domain': 'Domein', 'sender_ip': 'IP-adres',
           'observed_domain': 'Domein van de afzender', 'confused_with_domain': 'Lijkt op domein', 'target_domain': 'Domein waar de link naartoe gaat',
           'visible_domain': 'Domein dat zichtbaar is', 'replyto_domain': 'Domein van het antwoordadres', 'sender_domain': 'Domein van de afzender',
           'top_level_domain': 'Extensie (bijv. xyz)', 'display_name': 'Weergavenaam', 'email_address': 'E-mailadres', 'url_domain': 'Domein van de link',
           'full_url': 'Volledige link', 'first_from_address': 'Eerste afzenderadres', 'second_from_address': 'Tweede afzenderadres',
           'replyto_email': 'Antwoordadres', 'sender_address': 'Adres van de afzender', 'sha256_hash': 'SHA-256 van de bijlage', 'filename': 'Bestandsnaam'}


def _soorten() -> list[dict]:
    """Soorten detectie met de velden die je mag invullen (writable_fields van INKY). Lukt dat niet: alleen blokkeren."""
    def haal():
        uit = []
        for r in _req('GET', '/beta/result_types').get('result_types') or []:
            code, w = r.get('code'), r.get('writable_fields') or {}
            uit.append({'code': code, 'label': _soort_nl(code, r.get('label')), 'original': r.get('label') or '', 'description': r.get('description') or '',
                        'lists': r.get('lists') or [], 'shape': r.get('shape') or '', 'allow': list(w.get('allow') or []), 'block': list(w.get('block') or [])})
        for r in uit:   # zelfde naam, andere velden (bijv. link of afzender): in de naam zetten
            if sum(1 for x in uit if x['label'] == r['label']) > 1 or r['code'].endswith('_alt'):
                r['label'] += {'sender': ' (per afzender)', 'url': ' (per link)', 'attachment': ' (per bijlage)', 'domain_pair': ' (per domein)', 'address_pair': ' (per adres)',
                               'display_name': ' (per naam)'}.get(r['shape'], '')
        return uit
    return _bewaar('soorten', 3600, haal)


@api('ik.soorten')
def ik_soorten(c: Ctx, b: dict) -> dict:
    """Soorten regels waarvoor je zelf iets kunt toevoegen, per lijst met de in te vullen velden."""
    _zet_auth(c)
    try:
        rs = _soorten()
    except ApiFout as e:
        log.info('INKY: soorten niet op te halen (%s); alleen blokkeren beschikbaar', e)
        rs = [{'code': k, 'label': SOORT_NL[k], 'original': '', 'description': '', 'lists': ['block'], 'shape': '', 'allow': [], 'block': BLOK_VELDEN} for k in BLOK_SOORTEN]
    return {'types': [{**r, 'lists': [x for x in ('allow', 'block') if r[x]]} for r in rs if r['allow'] or r['block']], 'fields': VELD_NL,
            'wildcard': _mag('allow_list', 'execute'),
            'reasons': sorted(({'code': r['code'], 'label': r['label']} for r in rs if r['code'] != '*'), key=lambda r: r['label'].lower())}


_GEEN_CRIT = ('id', 'team_id', 'shape', 'result_type', 'result_type_label', 'enabled', 'inherited', 'user_email', 'updated_at', 'updated_by', 'index', 'criteria')


def _regel(x: dict, soort: str) -> dict:
    crit = {k: v for k, v in x.items() if k not in _GEEN_CRIT and v not in (None, '', False)}
    wat = ' + '.join(str(v) for k, v in crit.items() if not isinstance(v, bool)) or x.get('shape') or ''
    tid = str(x.get('team_id') or '')
    code = x.get('result_type') or ''
    return {'id': x.get('id'), 'teamId': tid, 'team': _teamnaam(tid), 'org': tid.startswith('$'), 'list': soort, 'what': wat, 'shape': x.get('shape') or '',
            'type': code, 'typeLabel': _soort_nl(code, x.get('result_type_label')), 'enabled': x.get('enabled', True) is not False,
            'inherited': bool(x.get('inherited')), 'user': x.get('user_email') or '', 'updated': x.get('updated_at') or '', 'by': x.get('updated_by') or '',
            'criteria': crit}


@api('ik.lijst')
def ik_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    pad = f"/beta/teams/{_p(b['teamId'])}/{soort}_list" if b.get('teamId') else f'/beta/{soort}_list'
    k = ('lijst', pad)
    if b.get('fresh'):
        with _lock:
            _CACHE.pop(k, None)
    ruw = _bewaar(k, 300, lambda: _alles(pad, f'{soort}_list'))
    if ruw:
        _velden(f'{soort}-regel', ruw[0])
    return {'entries': [_regel(x, soort) for x in ruw], 'canAdd': _mag(f'{soort}_list', 'create'), 'canEdit': _mag(f'{soort}_list', 'modify'), 'canDelete': _mag(f'{soort}_list', 'delete'),
            'root': _root()}


_MAIL = re.compile(r"[^@\s<>,;]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", re.I)
_DOM = re.compile(r'(?=.{3,255}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+', re.I)


def _is_ip(w: str) -> bool:
    import ipaddress
    try:
        ipaddress.ip_address(w)
        return True
    except ValueError:
        return False


def _veld_goed(veld: str, w: str) -> str:
    """Waarde opschonen en vooraf controleren (INKY keurt anders het hele verzoek af). Geeft de waarde terug of een duidelijke fout."""
    w = str(w or '').strip()
    if veld in ('display_name', 'full_url', 'filename'):
        return w
    w = w.lower()
    adres, dom = _MAIL.fullmatch(w), _DOM.fullmatch(w.lstrip('@')) and not _is_ip(w)
    if veld in ('from_email', 'email_address', 'first_from_address', 'second_from_address', 'replyto_email', 'sender_address', 'user_email') and not adres:
        raise ApiFout(f"'{w}' is geen geldig e-mailadres.")
    if veld == 'sender' and not adres:
        if not dom:
            raise ApiFout(f"'{w}' is geen geldig e-mailadres of domein.")
        return w.lstrip('@')
    if veld in ('from_domain', 'domain', 'observed_domain', 'confused_with_domain', 'target_domain', 'visible_domain', 'replyto_domain', 'sender_domain', 'url_domain'):
        if not dom:
            raise ApiFout(f"'{w}' is geen geldig domein (bijv. leverancier.nl).")
        return w.lstrip('@')
    if veld == 'sender_ip' and not _is_ip(w):
        raise ApiFout(f"'{w}' is geen geldig IP-adres (een los adres, geen reeks).")
    return w.lstrip('.') if veld == 'top_level_domain' else w


def _blok_veld(w: str) -> str:
    w = str(w or '').strip()
    return 'sender_ip' if _is_ip(w) else 'from_email' if '@' in w.lstrip('@') else 'from_domain'


@api('ik.lijst.nieuw')
def ik_lijst_nieuw(c: Ctx, b: dict) -> dict:
    """Regel(s) toevoegen bij een klant of bij alle klanten tegelijk (organisatieniveau). `value`: een of meer waarden (elk op een
    regel), of `criteria` {veld: waarde} voor soorten die meer velden vragen."""
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    tid = str(b.get('teamId') or '')
    if not tid:
        raise ApiFout('Kies de klant waarvoor de regel geldt.')
    type_ = b.get('type') or ('blocked_sender' if soort == 'block' else '')
    if not type_:
        raise ApiFout('Kies waarvoor de uitzondering geldt (soort detectie).')
    _eis(f'{soort}_list', 'create')
    if type_ == '*':
        _eis('allow_list', 'execute')
    if soort == 'block':
        if type_ not in BLOK_SOORTEN:
            raise ApiFout('Deze soort kan niet op de block-lijst.')
        velden = BLOK_VELDEN
    else:
        velden = next((r['allow'] for r in _soorten() if r['code'] == type_), None)
        if not velden:
            raise ApiFout(FOUTEN['DETECTION_DERIVED'])
    basis: dict = {'result_type': type_}
    if b.get('authenticated') and soort == 'allow':
        basis['if_authenticated'] = True
    if b.get('unauthenticated') and soort == 'block':
        basis['if_unauthenticated'] = True
    if b.get('enabled') is False:
        basis['enabled'] = False
    if b.get('user'):
        if tid.startswith('$'):
            raise ApiFout('Een regel voor een medewerker kan alleen bij een klant, niet voor alle klanten tegelijk.')
        basis['user_email'] = _veld_goed('user_email', b['user'])
    crit = {k: v for k, v in (b.get('criteria') or {}).items() if k in velden and str(v or '').strip()}
    rijen: list[dict] = []
    if crit:
        rijen = [{k: _veld_goed(k, v) for k, v in crit.items()}]
    else:
        waarden = list(dict.fromkeys(w.strip() for w in re.split(r'[\n;,]+', str(b.get('value') or '')) if w.strip()))
        if not waarden:
            raise ApiFout('Vul een e-mailadres, domein of IP-adres in.')
        if soort == 'allow' and velden[0] not in ('sender', 'domain'):
            raise ApiFout('Vul voor deze soort de losse velden in.')
        for w in waarden:
            veld = (b.get('field') if b.get('field') in BLOK_VELDEN else _blok_veld(w)) if soort == 'block' else velden[0]
            rijen.append({veld: _veld_goed(veld, w)})
    for r in rijen:
        r.update(basis)
        dom = r.get('sender') or r.get('domain') or ''
        if b.get('subdomains') and soort == 'allow' and dom and '@' not in dom:
            r['include_subdomains'] = True
    pad = f'/beta/teams/{_p(tid)}/{soort}_list'
    gedaan, bestond, fouten, entry = 0, 0, [], None
    tekst = lambda r: _crit_tekst({k: v for k, v in r.items() if k in velden})  # noqa: E731
    if len(rijen) == 1:
        try:
            j = _req('POST', pad, body=rijen[0])
            gedaan, entry = 1, (_regel({'team_id': tid, **j}, soort) if isinstance(j, dict) and j.get('id') else None)
        except ApiFout as e:
            if getattr(e, 'code', '') != 'CONFLICT':
                raise
            bestond = 1
    else:
        for i in range(0, len(rijen), 500):
            j = _req('POST', f'{pad}:batch', body={'entries': rijen[i:i + 500]})
            s = j.get('summary') or {}
            gedaan += int(s.get('created') or len(j.get('created') or []))
            bestond += int(s.get('conflicts') or len(j.get('conflicts') or []))
            fouten += [f"{tekst(rijen[i + int(x.get('index') or 0)])}: {x.get('reason') or 'geweigerd'}" for x in (j.get('errors') or [])]
    _vergeet_lijst()
    wat = 'toegestaan' if soort == 'allow' else 'geblokkeerd'
    eerste = tekst(rijen[0]) if len(rijen) == 1 else f'{gedaan} regels'
    if len(rijen) == 1:
        msg = f'Deze regel stond al op de lijst: mail {eerste}.' if bestond else f"Mail {eerste} is nu {wat} bij {_teamnaam(tid)}."
    else:
        msg = f"{gedaan} regel{'' if gedaan == 1 else 's'} toegevoegd{f', {bestond} stonden er al' if bestond else ''}{f', {len(fouten)} geweigerd' if fouten else ''}."
    if gedaan:
        c.L(f'INKY ({_teamnaam(tid)}): {eerste} {wat} ({SOORT_NL.get(type_, type_)}).')
    return {'entry': entry, 'created': gedaan, 'exists': bestond, 'errors': fouten[:20], 'message': msg}


@api('ik.lijst.wijzig')
def ik_lijst_wijzig(c: Ctx, b: dict) -> dict:
    """Regel aan/uit zetten, aanpassen (`set`: waarde, medewerker, alleen-echt, subdomeinen) of verwijderen."""
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    pad = f"/beta/teams/{_p(b['teamId'])}/{soort}_list/{_p(b['id'])}"
    wie, wat = _teamnaam(b['teamId']), b.get('what') or 'regel'
    _eis(f'{soort}_list', 'delete' if b.get('delete') else 'modify')
    if b.get('delete'):
        try:
            _req('DELETE', pad)
        except ApiFout as e:
            if getattr(e, 'code', '') != 'NOT_FOUND':   # al weg = ook goed
                raise
        msg = f'Regel verwijderd van de {soort}-lijst: {wat}.'
    else:
        body: dict = {}
        if 'enabled' in b:
            body['enabled'] = bool(b.get('enabled'))
        mag = {'include_subdomains', 'if_authenticated'} if soort == 'allow' else {'if_unauthenticated'}
        for k, v in (b.get('set') or {}).items():
            if k in mag:
                body[k] = bool(v)
            elif k == 'user_email':
                body[k] = _veld_goed(k, v) if str(v or '').strip() else None   # null = weer voor de hele klant
            elif k in VELD_NL and str(v or '').strip():
                body[k] = _veld_goed(k, v)
        if not body:
            raise ApiFout('Er is niets gewijzigd.')
        _req('PATCH', pad, body=body)
        msg = f"Regel {'aangezet' if body.get('enabled') else 'uitgezet'}: {wat}." if set(body) == {'enabled'} else f'Regel gewijzigd: {wat}.'
    c.L(f'INKY ({wie}): {msg}')
    _vergeet_lijst()
    return {'message': msg}


# ---------------------------------------------------------------- VIP's (beschermde namen)
@api('ik.vips')
def ik_vips(c: Ctx, b: dict) -> dict:
    """Beschermde namen (directie, financien): INKY waarschuwt als iemand anders met die naam mailt. Geldt per klant, erft niet."""
    _zet_auth(c)
    pad = f"/beta/teams/{_p(b['teamId'])}/vips" if b.get('teamId') else '/beta/vips'
    k = ('vips', pad)
    if b.get('fresh'):
        with _lock:
            _CACHE.pop(k, None)
    ruw = _bewaar(k, 300, lambda: _alles(pad, 'vips'))
    return {'vips': [{'id': x.get('id'), 'teamId': str(x.get('team_id') or ''), 'team': _teamnaam(x.get('team_id')), 'first': x.get('first_name') or '', 'last': x.get('last_name') or '',
                      'email': x.get('email') or '', 'updated': x.get('updated_at') or '', 'by': x.get('updated_by') or ''} for x in ruw],
            'canAdd': _mag('vip_list', 'create'), 'canEdit': _mag('vip_list', 'modify'), 'canDelete': _mag('vip_list', 'delete')}


def _vip(x: dict) -> dict:
    v, a = str(x.get('first') or '').strip(), str(x.get('last') or '').strip()
    if not v or not a:
        raise ApiFout(f"Vul bij elke VIP een voor- en achternaam in{' (' + str(x.get('email')) + ')' if x.get('email') else ''}.")
    return {'first_name': v, 'last_name': a, 'email': _veld_goed('user_email', x.get('email'))}


@api('ik.vip.opslaan')
def ik_vip_opslaan(c: Ctx, b: dict) -> dict:
    """{teamId, id?, first, last, email} of {teamId, items: [...]} (meerdere tegelijk, max. 500)."""
    _zet_auth(c)
    tid = str(b.get('teamId') or '')
    if not tid or tid.startswith('$'):
        raise ApiFout("Kies een klant: VIP's gelden in INKY altijd per klant.")
    pad, wie = f'/beta/teams/{_p(tid)}/vips', _teamnaam(tid)
    _eis('vip_list', 'modify' if b.get('id') else 'create')
    items = b.get('items') or [b]
    fouten: list[str] = []
    if b.get('id'):
        try:
            _req('PATCH', f"{pad}/{_p(b['id'])}", body=_vip(b))
        except ApiFout as e:
            if getattr(e, 'code', '') == 'CONFLICT':
                raise ApiFout('Deze naam met dit adres staat al op de VIP-lijst van deze klant.') from None
            raise
        msg = f"VIP gewijzigd: {b.get('first')} {b.get('last')}."
    elif len(items) == 1:
        v = _vip(items[0])
        try:
            _req('POST', pad, body=v)
            msg = f"VIP toegevoegd: {v['first_name']} {v['last_name']}."
        except ApiFout as e:
            if getattr(e, 'code', '') != 'CONFLICT':
                raise
            msg = f"{v['first_name']} {v['last_name']} stond al op de VIP-lijst."
    else:
        rijen = [_vip(x) for x in items][:500]
        j = _req('POST', f'{pad}:batch', body={'vips': rijen})
        s = j.get('summary') or {}
        fouten = [f"{rijen[int(x.get('index') or 0)]['email']}: {x.get('reason') or 'geweigerd'}" for x in (j.get('errors') or [])]
        msg = f"{s.get('created', 0)} VIP's toegevoegd{', ' + str(s['conflicts']) + ' stonden er al' if s.get('conflicts') else ''}{f', {len(fouten)} geweigerd' if fouten else ''}."
    c.L(f'INKY ({wie}): {msg}')
    _vergeet_lijst()
    return {'message': msg, 'errors': fouten[:20]}


@api('ik.vip.weg')
def ik_vip_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis('vip_list', 'delete')
    try:
        _req('DELETE', f"/beta/teams/{_p(b['teamId'])}/vips/{_p(b['id'])}")
    except ApiFout as e:
        if getattr(e, 'code', '') != 'NOT_FOUND':
            raise
    msg = f"VIP verwijderd: {b.get('name') or ''}".strip() + '.'
    c.L(f"INKY ({_teamnaam(b['teamId'])}): {msg}")
    _vergeet_lijst()
    return {'message': msg}


# ---------------------------------------------------------------- beheerders van INKY
ROLLEN = {'viewer': 'Alleen bekijken', 'analyst': 'Meldingen beoordelen', 'policy_admin': 'Beleid beheren', 'super_admin': 'Volledig beheer'}


@api('ik.admins')
def ik_admins(c: Ctx, b: dict) -> dict:
    """Wie kan er in de INKY-console? Zonder klant: waar is elke toegang gegeven. Met klant: wie kan er bij deze klant (incl. overgenomen)."""
    _zet_auth(c)
    tid = str(b.get('teamId') or '')
    pad = f'/beta/teams/{_p(tid)}/admins' if tid else '/beta/admins'
    k = ('admins', pad)
    if b.get('fresh'):
        with _lock:
            _CACHE.pop(k, None)
    uit = []
    for x in _bewaar(k, 300, lambda: _alles(pad, 'admins')):
        pr = x.get('principal') or {}
        mail = pr.get('email') or ''
        naam = mail or (f"Kaseya One-rol: {pr.get('k1_role')}" if pr.get('type') == 'k1_role' else f"Groep uit Microsoft/Google: {pr.get('group_id')}")
        for g in x.get('scope_grants') or []:
            gt = str(g.get('team_id') or '')
            for r in g.get('roles') or []:
                uit.append({'who': naam, 'email': mail, 'teamId': gt, 'team': _teamnaam(gt), 'role': r, 'roleLabel': ROLLEN.get(r, r), 'inherited': bool(tid) and gt != tid,
                            'editable': bool(mail) and not (r == 'super_admin' and gt == _root())})
    dir_ = is_directie(c.staat)
    return {'admins': sorted(uit, key=lambda a: (a['team'] != 'Alle klanten', a['team'].lower(), a['who'])), 'roles': ROLLEN, 'root': _root(), 'directie': dir_,
            'canAdd': dir_ and _mag('admins', 'create'), 'canEdit': dir_ and _mag('admins', 'modify'), 'canDelete': dir_ and _mag('admins', 'delete')}


@api('ik.admin.opslaan')
def ik_admin_opslaan(c: Ctx, b: dict) -> dict:
    """{teamId, email, role, nieuw}: toegang tot de INKY-console geven of de rol wijzigen. Alleen directie."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan beheerders van INKY toevoegen of wijzigen.', 403)
    tid, rol = str(b.get('teamId') or ''), b.get('role')
    if not tid or rol not in ROLLEN:
        raise ApiFout('Kies de klant en de rol.')
    mail = _veld_goed('user_email', b.get('email'))
    pad = f'/beta/teams/{_p(tid)}/admins'
    _eis('admins', 'create' if b.get('nieuw') else 'modify')
    try:
        if b.get('nieuw'):
            _req('POST', pad, body={'principal': {'type': 'email', 'email': mail}, 'roles': [rol]})
        else:
            _req('PATCH', f'{pad}/{_p(mail)}', body={'roles': [rol]})
    except ApiFout as e:
        if getattr(e, 'code', '') == 'CONFLICT':
            raise ApiFout(f'{mail} heeft hier al toegang. Wijzig de rol in de lijst.') from None
        raise
    msg = f"{mail}: {ROLLEN[rol].lower()} bij {_teamnaam(tid)}."
    c.L(f'INKY-beheerder {msg}')
    _vergeet_lijst()
    return {'message': msg}


@api('ik.admin.weg')
def ik_admin_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan beheerders van INKY verwijderen.', 403)
    _eis('admins', 'delete')
    mail = _veld_goed('user_email', b.get('email'))
    try:
        _req('DELETE', f"/beta/teams/{_p(b['teamId'])}/admins/{_p(mail)}")
    except ApiFout as e:
        if getattr(e, 'code', '') != 'NOT_FOUND':
            raise
    msg = f"Toegang van {mail} tot INKY weggehaald bij {_teamnaam(b['teamId'])}."
    c.L(msg)
    _vergeet_lijst()
    return {'message': msg}


# ---------------------------------------------------------------- gebruik: postvakken per klant en wie INKY factureert
SKU_NL = {'inky_pro': 'INKY Pro', 'inky_pro_k365': 'INKY Pro (Kaseya 365)'}


@api('ik.gebruik')
def ik_gebruik(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if b.get('fresh'):
        with _lock:
            _CACHE.pop('gebruik', None)

    def haal():
        uit, cursor, per = [], None, ''
        for _ in range(50):
            j = _req('GET', '/v1/usage', {'limit': 999, 'cursor': cursor})
            uit += j.get('teams') or []
            per = j.get('data_as_of') or per
            cursor = (j.get('pagination') or {}).get('next_cursor')
            if not cursor:
                break
        return uit, per
    ruw, per = _bewaar('gebruik', 900, haal)
    n = {str(x.get('team_id')): x for x in ruw}
    rijen = [{'teamId': t['id'], 'team': t['name'], 'domains': t['domains'], 'mailboxes': int((n.get(t['id']) or {}).get('billable_mailbox_count') or 0),
              'products': [SKU_NL.get(s, str(s).replace('_', ' ')) for s in ((n.get(t['id']) or {}).get('product_skus') or [])], 'known': t['id'] in n} for t in _klantteams()]
    return {'teams': sorted(rijen, key=lambda r: -r['mailboxes']), 'total': sum(r['mailboxes'] for r in rijen), 'asOf': per, 'canUsers': _mag('billable_users', 'read')}


NIET_NL = {'excluded': 'uitgesloten in INKY', 'not_in_include_group': 'niet in de INKY-groep', 'not_invoiced_sku': 'licentie telt niet mee', 'team_not_billed': 'klant wordt niet gefactureerd'}
WACHT_NL = {'day_not_complete': 'de telling van vandaag is nog niet klaar', 'no_usage_record': 'INKY heeft nog geen telling', 'no_team_record': 'INKY heeft nog geen telling',
            'rows_disagree_with_bill': 'de telling wijkt af van de factuur; INKY kijkt ernaar'}


@api('ik.gebruikers')
def ik_gebruikers(c: Ctx, b: dict) -> dict:
    """De gebruikers van een klant die INKY factureert (nachtelijke telling, of `live`)."""
    _zet_auth(c)
    _eis('billable_users', 'read')
    uit, cursor, kop = [], None, {}
    for _ in range(50):
        j = _req('GET', f"/beta/teams/{_p(b['teamId'])}/billable_users", {'as_of': 'live' if b.get('live') else None, 'limit': 999, 'cursor': cursor})
        kop = kop or j
        uit += j.get('users') or []
        cursor = (j.get('pagination') or {}).get('next_cursor')
        if not cursor:
            break
    return {'count': kop.get('billable_count'), 'date': kop.get('usage_date') or kop.get('read_at') or '', 'basis': kop.get('billing_basis_label') or '',
            'pending': '' if kop.get('final', True) else WACHT_NL.get(kop.get('pending_reason'), 'de telling is nog niet definitief'), 'ignored': kop.get('usage_ignored_reason') or '',
            'users': [{'email': u.get('email') or '', 'name': u.get('display_name') or '', 'billable': u.get('billable'), 'why': NIET_NL.get(u.get('not_billable_reason'), u.get('not_billable_reason') or '')}
                      for u in uit]}


@api('ik.klantbeeld')
def ik_klantbeeld(c: Ctx, b: dict) -> dict:
    """Extra statistiek van een klant: soorten uitkomst, nagemaakte merken en gevoelige onderwerpen."""
    _zet_auth(c)
    van, tot = _stat_periode(*_periode(b))
    t, p = _p(b['teamId']), {'since': van.isoformat(), 'until': tot.isoformat()}

    def tel(pad, lijst, veld):
        som: dict = {}
        try:
            for x in _req('GET', f'/beta/teams/{t}/statistics/{pad}', p).get(lijst) or []:
                k = x.get(veld)
                if k:
                    som[k] = som.get(k, 0) + int(x.get('count') or 0)
        except ApiFout as e:
            log.info('INKY-klantbeeld %s: %s', pad, e)
        return sorted(({'key': k, 'count': n} for k, n in som.items()), key=lambda x: -x['count'])[:12]
    with ThreadPoolExecutor(max_workers=3) as ex:
        f = [ex.submit(achtergrond_fn(tel), *a) for a in (('result_categories', 'result_categories', 'result_category'), ('impersonated_brands', 'impersonated_brands', 'impersonated_brand'),
                                                         ('sensitive_categories', 'sensitive_categories', 'sensitive_category'))]
        cats, merken, gevoelig = (x.result() for x in f)
    return {'categories': cats, 'brands': merken, 'sensitive': gevoelig}


# ---------------------------------------------------------------- DMARC/DNS per beschermd domein (live)
def _dns_domein(dom: str) -> dict:
    from .h_domeinen import _dns
    vragen = ((f'_dmarc.{dom}', 'TXT'), (dom, 'TXT'), (dom, 'MX'), (f'selector1._domainkey.{dom}', 'CNAME'), (f'selector2._domainkey.{dom}', 'CNAME'))
    w = []
    for naam, soort in vragen:
        w.append(_dns(naam, soort))
        if w[-1] == ['?']:   # v2.170: niet op te vragen is iets anders dan 'ontbreekt' (stond ook zo in het rapport voor de klant)
            return {'domain': dom, 'dmarc': '', 'policy': 'unknown', 'pct': '', 'rua': [], 'spf': '', 'mx': [], 'dkim': False, 'viaInky': False,
                    'status': 'unknown', 'problems': [{'level': 'unknown', 'text': 'DNS kon niet worden opgevraagd. Probeer het zo opnieuw.'}]}
    dmarc = [x for x in w[0] if x.lower().startswith('v=dmarc1')]
    spf = [x for x in w[1] if x.lower().startswith('v=spf1')]
    mx, dkim = w[2], w[3] + w[4]
    tags = dict(re.findall(r'(\w+)\s*=\s*([^;]+)', dmarc[0])) if dmarc else {}
    p = (tags.get('p') or 'missing').strip().lower()
    rua = [x.strip().replace('mailto:', '') for x in (tags.get('rua') or '').split(',') if x.strip()]
    problemen = []
    if not dmarc:
        problemen.append(('err', 'Geen DMARC-record: iedereen kan mail versturen uit naam van dit domein.'))
    elif p == 'none':
        problemen.append(('warn', 'DMARC staat op alleen monitoren (p=none): nepmail wordt nog niet tegengehouden.'))
    if dmarc and not rua:
        problemen.append(('warn', 'Geen rapportadres (rua) in het DMARC-record: er komen geen DMARC-rapporten binnen.'))
    if not spf:
        problemen.append(('err', 'Geen SPF-record.'))
    elif len(spf) > 1:
        problemen.append(('err', 'Meer dan één SPF-record: ontvangers negeren SPF dan.'))
    elif re.search(r'\+all\b', spf[0]):
        problemen.append(('err', 'SPF staat iedereen toe (+all).'))
    elif re.search(r'\?all\b', spf[0]) or not re.search(r'[~-]all\b', spf[0]):
        problemen.append(('warn', 'SPF eindigt niet met ~all of -all.'))
    if not dkim:
        problemen.append(('warn', 'Geen DKIM van Microsoft 365 gevonden (selector1/selector2).'))
    via_inky = any('inky' in m.lower() for m in mx)
    if mx and not via_inky:
        problemen.append(('info', 'MX wijst niet naar INKY: INKY filtert dan via de Microsoft 365-koppeling (API), niet via MX. Dat is normaal bij INKY voor Microsoft 365.'))
    status = 'err' if any(e == 'err' for e, _ in problemen) else 'warn' if any(e == 'warn' for e, _ in problemen) else 'ok'
    return {'domain': dom, 'dmarc': dmarc[0] if dmarc else '', 'policy': p, 'pct': (tags.get('pct') or '').strip(), 'rua': rua,
            'spf': spf[0] if spf else '', 'mx': mx, 'dkim': bool(dkim), 'viaInky': via_inky, 'status': status,
            'problems': [{'level': e, 'text': t} for e, t in problemen]}


def _dmarc_link() -> str:
    """De DMARC-pagina in de INKY-console. Een adres per klant bestaat niet (gezien 1-1-2027): INKY zet de gekozen klant niet in het adres,
    die kies je daar rechtsboven in de lijst. De app kopieert daarom de klantnaam."""
    basis = CONSOLE.get((_sleutels() or {}).get('region', 'eu'), '')
    return basis.rstrip('/') + '/dmarc-monitoring' if basis else ''


@api('ik.dmarc')
def ik_dmarc(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    teams = [t for t in _klantteams() if not b.get('teamId') or t['id'] == b['teamId']]
    if b.get('fresh'):
        with _lock:
            _CACHE.pop(('dns', b.get('teamId') or ''), None)

    def haal():
        # .onmicrosoft.com kan geen eigen DMARC/SPF hebben (beheert Microsoft): niet controleren
        doms = sorted({d for t in teams for d in t['domains'] if not d.endswith('.onmicrosoft.com')})
        with ThreadPoolExecutor(max_workers=8) as ex:
            r = dict(zip(doms, ex.map(achtergrond_fn(_dns_domein), doms)))
        return [{'id': t['id'], 'name': t['name'], 'domains': [r[d] for d in t['domains'] if d in r]} for t in teams]
    uit = _bewaar(('dns', b.get('teamId') or ''), 900, haal)
    if any(x['status'] == 'unknown' for t in uit for x in t['domains']):   # een storing niet een kwartier onthouden
        with _lock:
            _CACHE.pop(('dns', b.get('teamId') or ''), None)
    from . import h_dmarc as DM
    stand, easy = DM.bekend()

    def in_easy(dom: str) -> bool:   # een subdomein valt onder het hoofddomein
        return dom.lower() in easy or DM._hoofddomein(dom.lower()) in easy
    teams = [{**t, 'link': _dmarc_link(), 'easy': any(in_easy(x['domain']) for x in t['domains']), 'domains': [{**x, 'easy': in_easy(x['domain'])} for x in t['domains']]} for t in uit]
    return {'teams': teams, 'easydmarc': stand, 'at': datetime.now().strftime('%H:%M')}


# ---------------------------------------------------------------- rapport (PDF)
@api('ik.rapport')
def ik_rapport(c: Ctx, b: dict) -> dict:
    """PDF voor één klant (teamId) of alle klanten: statistiek, redenen, categorieën, gemelde e-mails en gevaarlijke berichten."""
    _zet_auth(c)
    from .h_inky_pdf import maak_pdf
    from .h_rapport import _bestandsnaam, _openen
    van, tot = _periode(b)
    svan, stot = _stat_periode(van, tot)
    tid = b.get('teamId') or ''
    teams = [t for t in _klantteams() if not tid or t['id'] == tid]
    if not teams:
        raise ApiFout('Klant niet gevonden in INKY.')
    with ThreadPoolExecutor(max_workers=6) as ex:
        stats = list(ex.map(achtergrond_fn(lambda t: _stat_team(t, svan, stot)), teams))
    cats: dict = {}
    gevaar: list = []
    if tid:
        try:
            cats = _categorieen(tid, svan, stot)
        except ApiFout:
            pass
        try:
            gevaar = ik_berichten(c, {'teamId': tid, 'since': max(van, tot - timedelta(days=89)).isoformat(), 'until': tot.isoformat(),
                                      'threat_level': 'danger', 'limit': 25})['messages']
        except ApiFout as e:
            log.info('INKY-rapport: gevaarlijke berichten niet opgehaald: %s', e)
    try:
        gemeld = ik_gemeld(c, {'teamId': tid or None, 'since': van.isoformat(), 'until': tot.isoformat()})['records']
    except ApiFout as e:
        log.info('INKY-rapport: gemelde e-mails niet opgehaald: %s', e)
        gemeld = None
    dns = []
    if tid and b.get('dns', True):
        try:
            alle = ik_dmarc(c, {'teamId': tid})['teams'][0]['domains']
            dns = [x for x in alle if x['status'] != 'unknown']
            if len(dns) < len(alle):
                c.L(f"Let op: van {len(alle) - len(dns)} domein(en) kon DNS niet worden opgevraagd; die staan niet in het rapport.")
        except (ApiFout, IndexError):
            dns = []
    naam = teams[0]['name'] if tid else 'Alle klanten'
    pad = _bestandsnaam(naam)
    pad = pad.with_name(re.sub(r'^NEN7510-rapport', 'INKY-rapport', pad.name))
    pad.write_bytes(maak_pdf(naam, stats, cats, gemeld, gevaar, dns, (van, tot), (svan, stot), bool(tid)))
    c.L(f'INKY-rapport opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
