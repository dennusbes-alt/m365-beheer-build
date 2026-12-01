"""E-mailbeveiliging > INKY (spamfilter voor inkomende mail): overzicht per klant (team), gemelde e-mails (reported mail)
afhandelen, observaties (berichten zoeken met alle acties), allow/block-lijsten, DMARC/DNS per beschermd domein en een
PDF-rapportage per klant of voor alle klanten.

INKY External API 1.15.0 (docs.eu.inkyphishfence.com / docs.inkyphishfence.com, achter een login; afgeleid van de
OpenAPI-specificatie):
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

import requests

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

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
    'FORBIDDEN': 'De INKY API-sleutel heeft hiervoor geen recht. Maak een sleutel met de juiste rechten (Custom) aan.',
    'NOT_ENTITLED': 'INKY staat dit (beta) niet toe voor dit account: hiervoor is een actieve Kaseya-relatie nodig.',
    'NO_SUBSCRIPTION': 'Dit team heeft geen actief INKY-abonnement.',
    'TEAM_SUSPENDED': 'Dit team is geschorst in INKY.',
    'NOT_FOUND': 'Niet gevonden in INKY (of buiten het bereik van de sleutel).',
    'CONFLICT': 'Dit bestaat al of is al afgehandeld in INKY.',
    'DETECTION_DERIVED': 'Voor deze soort detectie kan geen uitzondering worden gemaakt.',
    'READ_ONLY_ENTRY': 'Deze regel is door INKY zelf aangemaakt en kan niet worden gewijzigd.',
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
            time.sleep(min(30, float(r.headers.get('Retry-After') or 2 * (poging + 1))))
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
        tekst = FOUTEN.get(code) or f"INKY {r.status_code}: {(e.get('message') or r.text or '')[:220]}"
        if code == 'FORBIDDEN' and e.get('message'):
            tekst += f" ({str(e['message'])[:160]})"
        if code in ('VALIDATION_ERROR', 'BAD_REQUEST') and e.get('message'):
            tekst = f"INKY: {str(e['message'])[:240]}"
        fout = ApiFout(tekst, r.status_code)
        fout.code = code
        fout.retry = float(r.headers.get('Retry-After') or 0)
        raise fout
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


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
    return _bewaar('me', 1800, lambda: _req('GET', '/v1/me'))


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
                        'parent': t.get('parent_teamid') or t.get('parent_team_id'), 'disabled': bool(t.get('disabled')),
                        'domains': [d for d in doms if d and d != 'none'], 'created': t.get('created_at') or ''})
        return sorted(uit, key=lambda x: x['name'].lower())
    return _bewaar('teams', 900, haal)


def _klantteams() -> list[dict]:
    return [t for t in _teams() if t['kind'] != 'org' and not t['disabled']]


def _root() -> str:
    """Team-ID om in alle teams tegelijk te zoeken (org-node van de sleutel)."""
    me = _me() or {}
    tid = str(me.get('teamid') or me.get('team_id') or '')
    if tid:
        return tid
    org = next((t for t in _teams() if t['kind'] == 'org' and not t['parent']), None)
    return org['id'] if org else ''


def _teamnaam(tid) -> str:
    return next((t['name'] for t in _teams() if t['id'] == str(tid)), str(tid or ''))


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
    uit = {'configured': bool(sl), 'admin': is_beheerder(c.staat), 'region': sl['region'] if sl else '', 'dmarcUrl': (sl or {}).get('dmarcUrl', '')}
    if sl and b.get('details'):
        try:
            me = _me(vers=bool(b.get('fresh')))
            uit.update(perm=_rechten(), key=me.get('key_name') or me.get('key_prefix') or '', scope=me.get('scope_type') or '',
                       expires=me.get('expires_at') or '', console=CONSOLE[sl['region']])
        except ApiFout as e:
            uit['error'] = str(e)
    return uit


NODIG = [('messages', 'read', 'Observaties (berichten zoeken)'), ('statistics', 'read', 'Statistiek per klant'),
         ('reported_mail', 'read', 'Gemelde e-mails bekijken'), ('reported_mail', 'execute', 'Gemelde e-mails afhandelen'),
         ('allow_list', 'read', 'Allow-lijst bekijken'), ('allow_list', 'create', 'Afzenders toestaan'),
         ('block_list', 'read', 'Block-lijst bekijken'), ('block_list', 'create', 'Afzenders blokkeren'),
         ('block_list', 'delete', 'Blokkades verwijderen'), ('allow_list', 'delete', 'Uitzonderingen verwijderen')]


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
    perm = _rechten()
    mist = [t for ns, w, t in NODIG if w not in (perm.get(ns) or []) and not (w == 'execute' and 'remediate' in (perm.get(ns) or []))]
    return {'configured': True, 'scope': me.get('scope_type') or '', 'missing': mist}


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
    _JOB.update(bezig=False, eind=0.0, teams=[], fout='', klaar=0, totaal=0, periode=None)


@api('ik.teams')
def ik_teams(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    t = _teams(vers=bool(b.get('fresh')))
    return {'teams': [x for x in t if x['kind'] != 'org'], 'root': _root(), 'perm': _rechten()}


# ---------------------------------------------------------------- overzicht per klant (statistiek), achtergrondklus
_JOB: dict = {'bezig': False, 'eind': 0.0, 'teams': [], 'fout': '', 'klaar': 0, 'totaal': 0, 'periode': None}
_jl = threading.Lock()


def _stat_team(t: dict, van: date, tot: date) -> dict:
    p = {'since': van.isoformat(), 'until': tot.isoformat()}
    r = {'id': t['id'], 'name': t['name'], 'domains': t['domains'], 'neutral': 0, 'caution': 0, 'danger': 0, 'days': [], 'reasons': [], 'categories': {}}
    try:
        s = _req('GET', f"/beta/teams/{t['id']}/statistics", p)
        dagen = s.get('days') or []
        if dagen:
            _velden('statistiek-dag', dagen[0])
        for d in dagen:
            r['days'].append({'date': d.get('date'), 'neutral': int(d.get('neutral') or 0), 'caution': int(d.get('caution') or 0), 'danger': int(d.get('danger') or 0)})
        for k in ('neutral', 'caution', 'danger'):
            r[k] = sum(d[k] for d in r['days'])
        if r['caution'] or r['danger']:
            rs = _req('GET', f"/beta/teams/{t['id']}/statistics/reasons", p).get('reasons') or []
            som: dict = {}
            for x in rs:
                k = x.get('reason') or x.get('code') or '?'
                g = som.setdefault(k, {'code': k, 'label': x.get('label') or k, 'count': 0})
                g['count'] += int(x.get('count') or 0)
            r['reasons'] = sorted(som.values(), key=lambda x: -x['count'])[:15]
    except ApiFout as e:
        r['error'] = str(e)[:200]
    r['total'] = r['neutral'] + r['caution'] + r['danger']
    return r


def _categorieen(tid: str, van: date, tot: date) -> dict:
    rs = _req('GET', f'/beta/teams/{tid}/statistics/result_categories', {'since': van.isoformat(), 'until': tot.isoformat()}).get('result_categories') or []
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
    p = {'severity': b.get('severity') or None, 'search': (b.get('search') or '').strip() or None}
    if b.get('closed'):
        p['updated_since'] = _iso(van)
    else:
        p.update(created_since=_iso(van), created_until=_iso(tot, eind=True))
    pad = f"/beta/teams/{b['teamId']}/reported_mail" if b.get('teamId') else '/beta/reported_mail'
    k = ('gemeld', pad, json.dumps(p, sort_keys=True))
    if b.get('fresh'):
        with _lock:
            oud = _CACHE.get(k)
            if oud and time.time() - oud[0] >= 60:
                _CACHE.pop(k, None)

    def haal():
        uit, cursor = [], None
        for _ in range(20):
            try:
                j = _req('GET', pad, {**p, 'limit': 100, 'cursor': cursor})
            except ApiFout as e:
                if getattr(e, 'code', '') == 'POLLED_TOO_SOON' and cursor is None:
                    time.sleep(min(60, getattr(e, 'retry', 0) or 20))
                    j = _req('GET', pad, {**p, 'limit': 100})
                else:
                    raise
            rs = j.get('records') or []
            if rs and not uit:
                _velden('gemelde e-mail', rs[0])
            uit += rs
            cursor = (j.get('pagination') or {}).get('next_cursor')
            if not cursor:
                break
        if b.get('closed'):
            uit = [x for x in uit if str(x.get('created_at') or x.get('updated_at') or '')[:10] <= tot.isoformat()]
        return uit
    ruw = _bewaar(k, 60, haal)
    rs = sorted((_record(x) for x in ruw), key=lambda r: r['created'], reverse=True)
    return {'records': rs, 'since': van.isoformat(), 'until': tot.isoformat(),
            'canAct': _mag('reported_mail', 'execute', 'remediate'), 'console': CONSOLE.get((_sleutels() or {}).get('region', 'eu'))}


@api('ik.gemeld.detail')
def ik_gemeld_detail(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'record': _record(_req('GET', f"/beta/teams/{b['teamId']}/reported_mail/{b['id']}"))}


def _vergeet_gemeld() -> None:
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'gemeld']:
            _CACHE.pop(k, None)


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
    if soort == 'remediate' and len(b.get('targets') or []) > 1 or soort == 'dismiss':
        targets = [{'record_id': t['id'], **({'item_ids': t['itemIds']} if t.get('itemIds') else {})} for t in (b.get('targets') or [])][:200]
        if not targets:
            raise ApiFout('Kies minstens één gemelde e-mail.')
        pad = '/beta/reported_mail:remediate' if soort == 'remediate' else '/beta/reported_mail:dismiss'
        j = _req('POST', pad, body={'targets': targets, **({'verdict': verdict} if soort == 'remediate' else {})})
        s = j.get('summary') or {}
        fouten = [f"{x.get('record_id')}: {((x.get('result') or {}).get('error') or {}).get('message') or (x.get('result') or {}).get('code') or x.get('result')}"
                  for x in (j.get('results') or []) if isinstance(x, dict) and str((x.get('result') or {}).get('status') or x.get('status') or 'ok') not in ('ok', 'success')]
        c.L(f"INKY: {s.get('ok', len(targets))} gemelde e-mail(s) {'afgehandeld als ' + VERDICT_NL[verdict] if soort == 'remediate' else 'gesloten zonder oordeel'}.")
        _vergeet_gemeld()
        return {'ok': s.get('ok', len(targets) - len(fouten)), 'denied': s.get('denied', 0), 'errors': fouten[:10]}
    tid, rid = b['teamId'], (b.get('id') or ((b.get('targets') or [{}])[0]).get('id'))
    if soort == 'remediate':
        j = _req('POST', f'/beta/teams/{tid}/reported_mail/{rid}:remediate', body={'verdict': verdict})
        msg = f"Gemelde e-mail afgehandeld als {VERDICT_NL[verdict]} ({j.get('items_resolved', 0)} bericht(en), {j.get('reports_confirmed', 0)} melding(en) bevestigd, {j.get('reports_rejected', 0)} afgewezen)."
    elif soort == 'item':
        j = _req('POST', f"/beta/teams/{tid}/reported_mail/{rid}/items/{b['itemId']}:remediate", body={'verdict': verdict})
        msg = f"Bericht afgehandeld als {VERDICT_NL[verdict]}{' en de melding is gesloten' if j.get('record_closed') else ''}."
    elif soort == 'review':
        st = b.get('status')
        if st not in ('confirmed', 'rejected'):
            raise ApiFout('Kies bevestigen of afwijzen.')
        j = {'record': _req('POST', f"/beta/teams/{tid}/reported_mail/{rid}/items/{b['itemId']}/reports/{int(b['reportId'])}:review", body={'status': st})}
        msg = f"Melding van de gebruiker {'bevestigd' if st == 'confirmed' else 'afgewezen'}."
    else:
        raise ApiFout('Onbekende actie.')
    c.L(f'INKY ({_teamnaam(tid)}): {msg}')
    _vergeet_gemeld()
    rec = j.get('record')
    return {'message': msg, 'record': _record(rec) if isinstance(rec, dict) and rec.get('id') else None}


@api('ik.gemeld.voorstellen')
def ik_gemeld_voorstellen(c: Ctx, b: dict) -> dict:
    """Allow/block-regels die INKY voorstelt voor één gemeld bericht (actions), met 'bestaat al'."""
    _zet_auth(c)
    j = _req('GET', f"/beta/teams/{b['teamId']}/reported_mail/{b['id']}/items/{b['itemId']}/actions")
    acts = j.get('actions') or []
    if acts:
        _velden('voorgestelde actie', acts[0])
    return {'actions': [{'id': a.get('action_id'), 'list': a.get('list'), 'type': a.get('result_type') or '', 'text': a.get('description') or '',
                         'exists': bool(a.get('already_exists')), 'privileged': bool(a.get('privileged')), 'criteria': a.get('criteria') or {}} for a in acts]}


@api('ik.gemeld.toepassen')
def ik_gemeld_toepassen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    j = _req('POST', f"/beta/teams/{b['teamId']}/reported_mail/{b['id']}/items/{b['itemId']}/actions:apply", body={'action_id': str(b['actionId'])})
    lijst = 'allow-lijst' if j.get('list') == 'allow' else 'block-lijst'
    c.L(f"INKY ({_teamnaam(b['teamId'])}): regel toegevoegd aan de {lijst} vanuit een gemelde e-mail.")
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'lijst']:
            _CACHE.pop(k, None)
    return {'list': j.get('list'), 'entryId': j.get('entry_id'), 'message': f'Regel toegevoegd aan de {lijst}.'}


# ---------------------------------------------------------------- observaties (berichten)
def _bericht(m: dict, tid_standaard: str = '') -> dict:
    s = m.get('sender') or {}
    tid = str(m.get('team_id') or tid_standaard)
    rep = m.get('reports') or m.get('user_reports') or {}
    uit = {'teamId': tid, 'team': _teamnaam(tid), 'mailbox': m.get('mailbox') or '', 'messageId': m.get('rfc822_message_id') or '',
           'received': m.get('received_at') or '', 'subject': m.get('subject') or '',
           'from': s.get('email') if isinstance(s, dict) else str(s), 'fromName': s.get('display_name') if isinstance(s, dict) else '',
           'fromDomain': s.get('domain') if isinstance(s, dict) else '', 'to': m.get('recipients') or [],
           'threat': m.get('threat_level') or 'neutral', 'reasons': [{'code': r.get('code'), 'label': r.get('label') or r.get('code')} for r in (m.get('reasons') or []) if isinstance(r, dict)],
           'delivery': m.get('delivery_target') or '', 'category': m.get('result_category') or '', 'direction': m.get('direction') or '',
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
            'signals': m.get('provider_signals') or {}}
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
    for k in ('threat_level', 'sender', 'recipient', 'from_domain', 'delivery_target', 'result_category', 'rfc822_message_id'):
        v = str(b.get(k) or '').strip()
        if v:
            p[k] = v
    if b.get('reason'):
        p['reason'] = b['reason']
    if b.get('reported') is not None and b.get('reported') != '':
        p['reported'] = bool(b['reported'])
    if b.get('detail'):
        p['detail'] = True
    j = _req('GET', f'/beta/teams/{tid}/messages', p)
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
    p = {'since': (t - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'until': min(datetime.now(timezone.utc), t + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
         'rfc822_message_id': b['messageId'], 'detail': True, 'limit': 25}
    if b.get('mailbox'):
        p['recipient'] = b['mailbox']
    ms = _req('GET', f"/beta/teams/{b['teamId']}/messages", p).get('messages') or []
    if not ms:
        raise ApiFout('Het bericht is niet (meer) gevonden in INKY.')
    return {'message': _bericht(ms[0], b['teamId'])}


# ---------------------------------------------------------------- allow/block-lijsten
@api('ik.soorten')
def ik_soorten(c: Ctx, b: dict) -> dict:
    """Uitzonderings-/blokkadesoorten (result types) met de Nederlandse uitleg van INKY's eigen labels."""
    _zet_auth(c)
    rs = _bewaar('soorten', 3600, lambda: _req('GET', '/beta/result_types').get('result_types') or [])
    return {'types': [{'code': r.get('code'), 'label': r.get('label') or r.get('code'), 'description': r.get('description') or '',
                       'lists': r.get('lists') or [], 'shape': r.get('shape') or ''} for r in rs]}


def _regel(x: dict, soort: str) -> dict:
    crit = {k: v for k, v in x.items() if k in ('sender', 'domain', 'from_email', 'from_domain', 'sender_ip', 'url', 'display_name', 'attachment',
                                                'recipient', 'sender_domain', 'recipient_domain', 'include_subdomains', 'if_authenticated', 'if_unauthenticated') and v not in (None, '')}
    wat = x.get('from_email') or x.get('sender') or x.get('from_domain') or x.get('domain') or x.get('sender_ip') or x.get('url') or x.get('display_name') or ''
    if not wat:
        wat = ', '.join(f'{k}: {v}' for k, v in crit.items() if not isinstance(v, bool)) or x.get('shape') or ''
    tid = str(x.get('team_id') or '')
    return {'id': x.get('id'), 'teamId': tid, 'team': _teamnaam(tid), 'list': soort, 'what': str(wat), 'shape': x.get('shape') or '',
            'type': x.get('result_type') or '', 'typeLabel': x.get('result_type_label') or x.get('result_type') or '', 'enabled': x.get('enabled', True) is not False,
            'inherited': bool(x.get('inherited')), 'user': x.get('user_email') or '', 'updated': x.get('updated_at') or '', 'by': x.get('updated_by') or '',
            'criteria': crit}


@api('ik.lijst')
def ik_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    pad = f"/beta/teams/{b['teamId']}/{soort}_list" if b.get('teamId') else f'/beta/{soort}_list'
    k = ('lijst', pad)
    if b.get('fresh'):
        with _lock:
            _CACHE.pop(k, None)
    ruw = _bewaar(k, 300, lambda: _alles(pad, f'{soort}_list'))
    if ruw:
        _velden(f'{soort}-regel', ruw[0])
    return {'entries': [_regel(x, soort) for x in ruw], 'canEdit': _mag(f'{soort}_list', 'create')}


@api('ik.lijst.nieuw')
def ik_lijst_nieuw(c: Ctx, b: dict) -> dict:
    """Afzender/domein/IP blokkeren of toestaan bij één klant (team)."""
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    tid = b.get('teamId')
    if not tid:
        raise ApiFout('Kies de klant waarvoor de regel geldt.')
    waarde = str(b.get('value') or '').strip().lower()
    veld = b.get('field')
    if not waarde:
        raise ApiFout('Vul een e-mailadres, domein of IP-adres in.')
    if soort == 'block':
        if veld not in ('from_email', 'from_domain', 'sender_ip'):
            veld = 'sender_ip' if re.fullmatch(r'[0-9a-f:.]+', waarde) and ('.' in waarde or ':' in waarde) and not re.search(r'[g-z]', waarde) else 'from_email' if '@' in waarde else 'from_domain'
        body = {'result_type': b.get('type') or 'blocked_sender', veld: waarde}
    else:
        if veld not in ('sender', 'domain'):
            veld = 'sender' if '@' in waarde else 'domain'
        if not b.get('type'):
            raise ApiFout('Kies waarvoor de uitzondering geldt (soort detectie).')
        body = {'result_type': b['type'], veld: waarde}
        if b.get('authenticated'):
            body['if_authenticated'] = True
    if b.get('user'):
        body['user_email'] = str(b['user']).strip().lower()
    j = _req('POST', f'/beta/teams/{tid}/{soort}_list', body=body)
    c.L(f"INKY ({_teamnaam(tid)}): {waarde} {'toegestaan' if soort == 'allow' else 'geblokkeerd'} ({body['result_type']}).")
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'lijst']:
            _CACHE.pop(k, None)
    return {'entry': _regel(j, soort) if isinstance(j, dict) and j.get('id') else None}


@api('ik.lijst.wijzig')
def ik_lijst_wijzig(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    soort = 'allow' if b.get('list') == 'allow' else 'block'
    pad = f"/beta/teams/{b['teamId']}/{soort}_list/{b['id']}"
    if b.get('delete'):
        _req('DELETE', pad)
        c.L(f"INKY ({_teamnaam(b['teamId'])}): regel verwijderd van de {soort}-lijst ({b.get('what') or b['id']}).")
    else:
        _req('PATCH', pad, body={'enabled': bool(b.get('enabled'))})
        c.L(f"INKY ({_teamnaam(b['teamId'])}): regel {'aangezet' if b.get('enabled') else 'uitgezet'} op de {soort}-lijst ({b.get('what') or b['id']}).")
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'lijst']:
            _CACHE.pop(k, None)
    return {}


# ---------------------------------------------------------------- DMARC/DNS per beschermd domein (live)
def _dns_domein(dom: str) -> dict:
    from .h_domeinen import _dns
    dmarc = [x for x in _dns(f'_dmarc.{dom}', 'TXT') if x.lower().startswith('v=dmarc1')]
    spf = [x for x in _dns(dom, 'TXT') if x.lower().startswith('v=spf1')]
    mx = _dns(dom, 'MX')
    dkim = [x for s in ('selector1', 'selector2') for x in _dns(f'{s}._domainkey.{dom}', 'CNAME') if x != '?']
    tags = dict(re.findall(r'(\w+)\s*=\s*([^;]+)', dmarc[0])) if dmarc else {}
    p = (tags.get('p') or 'missing').strip().lower()
    rua = [x.strip().replace('mailto:', '') for x in (tags.get('rua') or '').split(',') if x.strip()]
    problemen = []
    if '?' in mx:
        problemen.append(('info', 'DNS kon niet worden opgevraagd.'))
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
    if not dkim and '?' not in mx:
        problemen.append(('warn', 'Geen DKIM van Microsoft 365 gevonden (selector1/selector2).'))
    via_inky = any('inky' in m.lower() for m in mx)
    if mx and '?' not in mx and not via_inky:
        problemen.append(('info', 'MX wijst niet naar INKY: INKY filtert dan via de Microsoft 365-koppeling (API), niet via MX. Dat is normaal bij INKY voor Microsoft 365.'))
    status = 'err' if any(e == 'err' for e, _ in problemen) else 'warn' if any(e == 'warn' for e, _ in problemen) else 'ok'
    return {'domain': dom, 'dmarc': dmarc[0] if dmarc else '', 'policy': p, 'pct': (tags.get('pct') or '').strip(), 'rua': rua,
            'spf': spf[0] if spf else '', 'mx': [m for m in mx if m != '?'], 'dkim': bool(dkim), 'viaInky': via_inky, 'status': status,
            'problems': [{'level': e, 'text': t} for e, t in problemen]}


def _dmarc_link(tid: str) -> str:
    """Directe link naar de DMARC-pagina van een team in de INKY-console. Sjabloon uit een voorbeeldadres dat de beheerder
    eenmalig plakt (Instellingen); zonder sjabloon de console zelf."""
    sl = _sleutels() or {}
    sj = sl.get('dmarcUrl') or ''
    if sj:
        from urllib.parse import quote
        return sj.replace('{team}', quote(str(tid), safe='')).replace('{team_raw}', str(tid).lstrip('$'))
    return CONSOLE.get(sl.get('region', 'eu'), '')


@api('ik.dmarc.link')
def ik_dmarc_link(c: Ctx, b: dict) -> dict:
    """{url}: voorbeeldadres van de DMARC-pagina van één klant in de INKY-console (uit de adresbalk). De app zoekt welk team-ID
    erin staat en maakt er een sjabloon van, zodat elke klant direct op zijn eigen DMARC-pagina opent. Leeg = weghalen."""
    _zet_auth(c)
    eis_beheerder(c)
    sl = _sleutels()
    if not sl:
        raise ApiFout('Koppel eerst INKY.')
    url = str(b.get('url') or '').strip()
    if url:
        from urllib.parse import quote, unquote
        if not re.match(r'^https://app(\.eu)?\.inkyphishfence\.com/', url):
            raise ApiFout('Plak het adres uit de INKY-console (begint met https://app.eu.inkyphishfence.com/).')
        sj = ''
        for t in sorted(_teams(), key=lambda x: -len(x['id'])):
            for vorm, plek in ((quote(t['id'], safe=''), '{team}'), (t['id'], '{team}'), (t['id'].lstrip('$'), '{team_raw}')):
                if vorm and vorm in url:
                    sj = url.replace(vorm, plek)
                    break
            if sj:
                break
        if not sj and unquote(url) != url:
            return ik_dmarc_link(c, {'url': unquote(url)})
        if not sj:
            raise ApiFout('In dit adres staat geen team-ID van een klant. Open in INKY de DMARC-pagina van één klant en kopieer dan het adres.')
        sl['dmarcUrl'] = sj
    else:
        sl.pop('dmarcUrl', None)
    GEDEELD.schrijf_raw('inky', json.dumps(sl))
    c.L('INKY: directe link naar de DMARC-pagina per klant ' + ('ingesteld.' if url else 'weggehaald.'))
    return {'template': sl.get('dmarcUrl') or ''}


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
    sj = bool((_sleutels() or {}).get('dmarcUrl'))
    return {'teams': [{**t, 'link': _dmarc_link(t['id'])} for t in uit], 'direct': sj, 'at': datetime.now().strftime('%H:%M')}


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
            dns = ik_dmarc(c, {'teamId': tid})['teams'][0]['domains']
        except (ApiFout, IndexError):
            dns = []
    naam = teams[0]['name'] if tid else 'Alle klanten'
    pad = _bestandsnaam(naam)
    pad = pad.with_name(re.sub(r'^NEN7510-rapport', 'INKY-rapport', pad.name))
    pad.write_bytes(maak_pdf(naam, stats, cats, gemeld, gevaar, dns, (van, tot), (svan, stot), bool(tid)))
    c.L(f'INKY-rapport opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
