"""Zoeken bovenin (v2.125): alles snel terugvinden, ook na even weg te zijn geweest.

- `zk.zoek {q, open?}`: tickets (`zoek_tickets`, ook voor sd.zoek: nummer; woorden over onderwerp, klant, contactpersoon en behandelaar),
  bedrijven, contactpersonen, projecten en bestellingen (bestellijst van de app: product, ticket, leverancier, track & trace).
  Elk resultaat heeft een datum (`ts`, ISO) zodat de interface op 'meest recent' kan sorteren, en tickets `open`. Max. 40 per soort.
- `zk.recent`: wat je recent opende (tickets, bedrijven, projecten), per medewerker in een lokaal bestand (localStorage is na een herstart
  leeg omdat de app steeds op een andere poort draait). Vastgelegd door `na_actie` (server.py) na sd.ticket.detail, bd.detail en pr.project.
  Daarnaast je open tickets (nieuwste activiteit eerst), zodat 'wat was ik ook alweer aan het doen' één klik is.
"""
from __future__ import annotations

import calendar
import logging
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
BESTAND = 'recent.json'
MAX_RECENT = 60
VOLG = {'sd.ticket.detail', 'bd.detail', 'pr.project'}
STOP = {'de', 'het', 'een', 'en', 'van', 'voor', 'op', 'in', 'met', 'bij', 'aan', 'te', 'is', 'niet'}


def _wie(staat) -> str:
    from .h_mail import afzender
    return (afzender(staat) or 'anoniem').lower()


# ---------------------------------------------------------------- recent geopend
def na_actie(staat, naam: str, body: dict, data: dict) -> None:
    """Na het openen van een ticket, bedrijf of project: bovenaan 'recent geopend' zetten. Faalt nooit."""
    try:
        if naam == 'sd.ticket.detail':
            t = data.get('ticket') or {}
            x = {'kind': 'ticket', 'id': t.get('id'), 'label': f"{t.get('number') or ''} {t.get('title') or ''}".strip(),
                 'sub': ' · '.join(v for v in (t.get('company'), t.get('status')) if v)}
        elif naam == 'bd.detail':
            b = data.get('company') or {}
            x = {'kind': 'company', 'id': b.get('id'), 'label': b.get('companyName') or b.get('name') or '', 'sub': b.get('type') or ''}
        elif naam == 'pr.project':
            p = data.get('project') or {}
            x = {'kind': 'project', 'id': p.get('id'), 'label': p.get('name') or '', 'sub': ' · '.join(v for v in (p.get('number'), p.get('company')) if v)}
        else:
            return
        if not x['id'] or not x['label']:
            return
        x['ts'] = time.time()
        from . import lokaal
        wie = _wie(staat)
        with _lock:
            d = lokaal.lees(BESTAND, {}) or {}
            lijst = [y for y in (d.get(wie) or []) if not (y.get('kind') == x['kind'] and str(y.get('id')) == str(x['id']))]
            d[wie] = ([x] + lijst)[:MAX_RECENT]
            lokaal.schrijf(BESTAND, d)
    except Exception as e:  # noqa: BLE001
        log.info('Recent geopend vastleggen: %s', str(e)[:120])


@api('zk.recent')
def zk_recent(c: Ctx, b: dict) -> dict:
    """Recent geopend (nieuwste eerst) en je open tickets (laatste activiteit eerst, uit de Mijn tickets-cache)."""
    from . import lokaal
    _zet_auth(c)
    d = lokaal.lees(BESTAND, {}) or {}
    recent = [{**y, 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(y.get('ts') or 0))} for y in (d.get(_wie(c.staat)) or [])]
    mijn = []
    if b.get('mine', True):
        try:
            from .context import API
            r = API['sd.mijn'](c, {}) or {}
            for t in (r.get('tickets') or [])[:200]:
                mijn.append({'kind': 'ticket', 'id': t['id'], 'label': f"{t.get('number') or ''} {t.get('title') or ''}".strip(),
                             'sub': ' · '.join(v for v in (t.get('company'), t.get('status'), 'te laat' if t.get('overdue') else '',
                                                           f"wacht: {t['waiting']}" if t.get('waiting') else '') if v),
                             'ts': t.get('lastActivity') or t.get('createdAt') or '', 'created': t.get('createdAt') or '', 'open': True,
                             'late': bool(t.get('overdue'))})
        except Exception as e:  # noqa: BLE001
            log.info('Zoeken: mijn tickets: %s', str(e)[:120])
    return {'recent': recent, 'mine': mijn}


# ---------------------------------------------------------------- zoeken
def _woorden(q: str) -> list[str]:
    w = [x for x in re.split(r'\s+', q.strip()) if x]
    zinvol = [x for x in w if x.lower() not in STOP and len(x) >= 2]
    return (zinvol or w)[:4]


def _iso(v) -> str:
    """Autotask-datum zoals hij is (UTC, met Z): de interface rekent hem om naar lokale tijd."""
    s = str(v or '')
    return s if not s or s.endswith('Z') or '+' in s[10:] else s + 'Z'


TV = ['id', 'ticketNumber', 'title', 'status', 'companyID', 'createDate', 'lastActivityDate', 'contactID', 'assignedResourceID']
NUMMER = re.compile(r'(?<![0-9])[tT]?([0-9]{8}[.][0-9]{1,4})(?![0-9])')
GENOEG = 40


def _plat(s) -> str:
    return ''.join(x for x in unicodedata.normalize('NFD', str(s or '').lower()) if not unicodedata.combining(x))


def _dag(dagen: int) -> str:
    return time.strftime('%Y-%m-%dT00:00:00Z', time.gmtime(time.time() - dagen * 86400))


def _klaar_statussen(at) -> set:
    """Alles wat voor de medewerker 'afgerond' is: Complete, Ready to Invoice, gesloten, geannuleerd."""
    from . import h_autotask as A
    klaar = set(A._klaar(at, 'Tickets'))
    try:
        e = A.eindstatussen(at, A._instellingen())
        klaar |= {x for x in (e.get('complete'), e.get('invoice')) if x is not None}
    except Exception:  # noqa: BLE001
        pass
    klaar |= {p['value'] for p in at.picklists('Tickets').get('status', [])
              if re.search(r'invoic|factur|billing|closed|gesloten|cancel|geannuleerd', str(p.get('label') or ''), re.I)}
    return klaar


def _nieuwste(at, filters: list, klaar: set, alleen_open: bool = False, ouder: bool = True) -> list[dict]:
    """De nieuwste tickets bij deze filters. Autotask geeft altijd de OUDSTE eerst en kent geen sortering: met alleen een maximum krijg je
    bij een gewoon woord uitsluitend oude tickets. Daarom apart: alle open tickets, de laatste 45 dagen en het jaar daarvoor; nog ouder
    alleen als dat weinig oplevert."""
    vragen = [filters + [{'op': 'noteq', 'field': 'status', 'value': w} for w in sorted(klaar, key=str)]]
    if not alleen_open:
        vragen += [filters + [{'op': 'gte', 'field': 'createDate', 'value': _dag(45)}],
                   filters + [{'op': 'gte', 'field': 'createDate', 'value': _dag(400)}, {'op': 'lt', 'field': 'createDate', 'value': _dag(45)}]]
    with ThreadPoolExecutor(max_workers=3) as ex:
        delen = [f.result() for f in [ex.submit(at.query, 'Tickets', v, TV, 500, 500) for v in vragen]]
    uit = {t['id']: t for d in delen for t in d}
    if ouder and not alleen_open and len(uit) < GENOEG:
        uit.update({t['id']: t for t in at.query('Tickets', filters + [{'op': 'lt', 'field': 'createDate', 'value': _dag(400)}], TV, 500, 500)})
    return list(uit.values())


def _contacten(at, q: str, woorden: list[str]) -> list[dict]:
    if '@' in q:
        f = [{'op': 'contains', 'field': 'emailAddress', 'value': q}]
    elif re.fullmatch(r'[0-9 +()-]{6,}', q):
        f = [{'op': 'or', 'items': [{'op': 'contains', 'field': v, 'value': re.sub('[^0-9]', '', q)[-8:]} for v in ('phone', 'mobilePhone')]}]
    else:
        velden = ('firstName', 'lastName', 'emailAddress') if len(woorden) == 1 else ('firstName', 'lastName')
        f = [{'op': 'or', 'items': [{'op': 'contains', 'field': v, 'value': w} for w in woorden for v in velden]}]
    r = at.query('Contacts', f + [{'op': 'eq', 'field': 'isActive', 'value': 1}],
                 ['id', 'firstName', 'lastName', 'emailAddress', 'phone', 'mobilePhone', 'companyID', 'lastActivityDate', 'createDate'], 500, 500)

    def raak(x):   # meeste woorden in de naam eerst, dan het laatst actief
        n = _plat(f"{x.get('firstName') or ''} {x.get('lastName') or ''}")
        return sum(_plat(w) in n for w in woorden), str(x.get('lastActivityDate') or x.get('createDate') or '')
    return sorted(r, key=raak, reverse=True)


def _bedrijven(at, woorden: list[str]) -> list[dict]:
    """Bedrijven met een van de woorden in de naam (nodig voor 'klantnaam printer'); volledige treffers eerst."""
    r = at.query('Companies', [{'op': 'or', 'items': [{'op': 'contains', 'field': 'companyName', 'value': w} for w in woorden]}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                 ['id', 'companyName', 'phone', 'city', 'lastActivityDate', 'createDate'], 200, 200)
    return sorted(r, key=lambda x: (sum(_plat(w) in _plat(x.get('companyName')) for w in woorden), str(x.get('lastActivityDate') or '')), reverse=True)


def zoek_tickets(at, q: str, alleen_open: bool = False, cts: list | None = None, bds: list | None = None, fouten: list | None = None) -> dict:
    """Tickets bij een zoekvraag: op (een deel van) het nummer, of alle woorden verspreid over onderwerp, klant, contactpersoon en
    behandelaar ('klantnaam printer'), en bij weinig treffers ook in de omschrijving. Best passend eerst."""
    from . import h_autotask as A
    from .h_management import _in
    fouten = fouten if fouten is not None else []
    woorden = _woorden(q)
    klaar = _klaar_statussen(at)
    m = NUMMER.search(q)

    def veilig(wat, fn):   # een onderdeel dat mislukt houdt de rest niet tegen, maar wordt wel gemeld
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            log.info('Zoeken (%s): %s', wat, str(e)[:160])
            if wat not in fouten:
                fouten.append(wat)
            return []

    if cts is None:
        cts = [] if m else veilig('contactpersonen', lambda: _contacten(at, q, woorden))
    if bds is None:
        bds = [] if m else veilig('bedrijven', lambda: _bedrijven(at, woorden))
    namen = {x['id']: x.get('companyName') or '' for x in bds}
    cnamen = {x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() for x in cts}
    mensen: dict = {}
    try:
        for w in A.medewerkers(at):
            mensen.setdefault(w['id'], str(w.get('name') or '').split(' (')[0])
    except Exception:  # noqa: BLE001
        pass
    tekst: set = set()   # alleen gevonden in de omschrijving
    if m:
        alle = veilig('tickets', lambda: at.query('Tickets', [{'op': 'eq', 'field': 'ticketNumber', 'value': 'T' + m.group(1)}], TV, 5, 5))
    else:
        # klanten, contactpersonen en behandelaars met een van de woorden in de naam; de overige woorden moeten in het onderwerp staan
        kb = list(namen)[:25]
        kc = [i for i in cnamen if '@' in q or any(_plat(w) in _plat(cnamen[i]) for w in woorden)][:100]
        km = [i for i, n in mensen.items() if any(_plat(w) in _plat(n) for w in woorden)][:10] if len(woorden) > 1 else []
        bekend = _plat(' '.join([namen[i] for i in kb] + [cnamen[i] for i in kc] + [mensen[i] for i in km] + ([q] if '@' in q else [])))
        rest = [w for w in woorden if _plat(w) not in bekend]
        taken = {'tickets': lambda: _nieuwste(at, [{'op': 'contains', 'field': 'title', 'value': w} for w in woorden], klaar, alleen_open)}
        via = [{'op': 'in', 'field': v, 'value': ids} for v, ids in (('companyID', kb), ('contactID', kc), ('assignedResourceID', km)) if ids]
        if via:
            via = via if len(via) == 1 else [{'op': 'or', 'items': via}]
            taken['tickets van de klant'] = lambda: _nieuwste(at, via + [{'op': 'contains', 'field': 'title', 'value': w} for w in rest], klaar, alleen_open, bool(rest))
        if re.fullmatch(r'[tT]?[0-9.]{3,13}', q):
            taken['ticketnummer'] = lambda: _nieuwste(at, [{'op': 'contains', 'field': 'ticketNumber', 'value': q.lstrip('tT')}], klaar, alleen_open)
        with ThreadPoolExecutor(max_workers=3) as ex:
            res = [f.result() for f in [ex.submit(veilig, k, fn) for k, fn in taken.items()]]
        uniek = {t['id']: t for r in res for t in r}
        if len(uniek) < 10 and '@' not in q and all(len(w) >= 3 for w in woorden):   # weinig gevonden: ook in de omschrijving, laatste half jaar
            try:
                r = at.query('Tickets', [{'op': 'contains', 'field': 'description', 'value': w} for w in woorden] + [{'op': 'gte', 'field': 'createDate', 'value': _dag(180)}], TV, 500, 500)
                tekst = {t['id'] for t in r} - set(uniek)
                uniek.update({t['id']: t for t in r if t['id'] in tekst})
            except Exception as e:  # noqa: BLE001  (extraatje: geen melding)
                log.info('Zoeken in de omschrijving: %s', str(e)[:160])
        alle = list(uniek.values())
    dicht = {str(x) for x in klaar}
    alle = [t for t in alle if t.get('ticketNumber') and not str(t.get('title') or '').startswith('Zelftest Justdata beheer')
            and not (alleen_open and str(t.get('status')) in dicht)]
    nu = time.time()

    def punten(t):   # onderwerp past helemaal, staat open en recent: bovenaan
        titel = _plat(f"{t.get('title') or ''} {t.get('ticketNumber') or ''}")
        p = (30 if all(_plat(w) in titel for w in woorden) else 0) + (20 if str(t.get('status')) not in dicht else 0) - (25 if t['id'] in tekst else 0)
        try:
            d = (nu - calendar.timegm(time.strptime(str(t.get('lastActivityDate') or t.get('createDate'))[:19], '%Y-%m-%dT%H:%M:%S'))) / 86400
        except (ValueError, TypeError, OverflowError):
            d = 9999
        return p + (25 if d <= 7 else 20 if d <= 30 else 12 if d <= 90 else 5 if d <= 365 else 0)

    alle.sort(key=lambda t: (punten(t), _iso(t.get('lastActivityDate') or t.get('createDate'))), reverse=True)
    alle = alle[:300]
    for doel, ent, veld, velden in ((namen, 'Companies', 'companyID', ['id', 'companyName']), (cnamen, 'Contacts', 'contactID', ['id', 'firstName', 'lastName'])):
        try:
            for x in _in(at, ent, [t.get(veld) for t in alle if t.get(veld) not in doel], velden):
                doel[x['id']] = (x.get('companyName') or '') if ent == 'Companies' else f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip()
        except Exception as e:  # noqa: BLE001
            log.info('Zoeken (namen): %s', str(e)[:120])

    def past(t):   # elk woord moet ergens staan ('jan printer': niet elk ticket van elke Jan)
        h = _plat(' '.join(str(v or '') for v in (t.get('title'), t.get('ticketNumber'), namen.get(t.get('companyID')), cnamen.get(t.get('contactID')),
                                                  mensen.get(t.get('assignedResourceID')))))
        return t['id'] in tekst or all(_plat(w) in h for w in woorden)
    if not m and '@' not in q:
        alle = [t for t in alle if past(t)]
    return {'tickets': alle, 'names': namen, 'contacts': cnamen, 'staff': mensen, 'done': dicht, 'text': tekst}


@api('zk.zoek')
def zk_zoek(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    uit = {'tickets': [], 'companies': [], 'contacts': [], 'projects': [], 'orders': [], 'q': q, 'failed': []}
    if len(q) < 2:
        return uit
    uit['orders'] = _bestellingen(q)
    if A._sleutel() is None:
        return uit
    at = A._at()
    woorden, nummer, fouten = _woorden(q), bool(NUMMER.search(q)), uit['failed']

    def projecten():
        f = [{'op': 'contains', 'field': 'projectName', 'value': w} for w in woorden]
        return at.query('Projects', f, ['id', 'projectName', 'projectNumber', 'companyID', 'status', 'startDateTime', 'endDateTime', 'lastActivityDateTime'], 500, 500)

    res: dict = {'contactpersonen': [], 'bedrijven': [], 'projecten': []}
    with ThreadPoolExecutor(max_workers=3) as ex:
        taken = {} if nummer else {'contactpersonen': ex.submit(_contacten, at, q, woorden), 'bedrijven': ex.submit(_bedrijven, at, woorden), 'projecten': ex.submit(projecten)}
        for k, fu in taken.items():
            try:
                res[k] = fu.result()
            except Exception as e:  # noqa: BLE001
                log.info('Zoeken (%s): %s', k, str(e)[:160])
                fouten.append(k)
    z = zoek_tickets(at, q, bool(b.get('open')), res['contactpersonen'], res['bedrijven'], fouten)
    namen, cnamen, mensen, klaar = z['names'], z['contacts'], z['staff'], z['done']
    # in de eigen groepen alleen wat helemaal past
    bds = [x for x in res['bedrijven'] if all(_plat(w) in _plat(x.get('companyName')) for w in woorden)][:40]
    los = '@' in q or bool(re.fullmatch(r'[0-9 +()-]{6,}', q))
    cts = [x for x in res['contactpersonen'] if los
           or all(_plat(w) in _plat(' '.join(str(v or '') for v in (x.get('firstName'), x.get('lastName'), x.get('emailAddress'), namen.get(x.get('companyID'))))) for w in woorden)][:40]
    prs = sorted(res['projecten'], key=lambda p: str(p.get('lastActivityDateTime') or p.get('startDateTime') or ''), reverse=True)[:40]
    try:
        nodig = {x.get('companyID') for x in cts} | {p.get('companyID') for p in prs}
        namen.update({x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', [i for i in nodig if i not in namen], ['id', 'companyName'])})
    except Exception as e:  # noqa: BLE001
        log.info('Zoeken (namen): %s', str(e)[:120])
    st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    pst = {str(p['value']): p['label'] for p in at.picklists('Projects').get('status', [])} if prs else {}
    uit['tickets'] = [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                       'open': str(t.get('status')) not in klaar, 'company': namen.get(t.get('companyID'), ''), 'contact': cnamen.get(t.get('contactID'), ''),
                       'assigned': mensen.get(t.get('assignedResourceID'), ''), 'created': _iso(t.get('createDate')),
                       'ts': _iso(t.get('lastActivityDate') or t.get('createDate')), 'inText': t['id'] in z['text']} for t in z['tickets'][:80]]
    uit['companies'] = [{'id': x['id'], 'name': x.get('companyName') or '', 'sub': ' · '.join(v for v in (x.get('city'), x.get('phone')) if v),
                         'ts': _iso(x.get('lastActivityDate') or x.get('createDate'))} for x in bds]
    uit['contacts'] = [{'id': x['id'], 'name': cnamen.get(x['id'], ''), 'companyId': x.get('companyID'), 'company': namen.get(x.get('companyID'), ''),
                        'sub': ' · '.join(v for v in (x.get('emailAddress'), x.get('mobilePhone') or x.get('phone')) if v),
                        'ts': _iso(x.get('lastActivityDate') or x.get('createDate'))} for x in cts]
    uit['projects'] = [{'id': p['id'], 'name': p.get('projectName') or '', 'number': p.get('projectNumber') or '', 'company': namen.get(p.get('companyID'), ''),
                        'status': pst.get(str(p.get('status')), ''), 'ts': _iso(p.get('lastActivityDateTime') or p.get('startDateTime'))} for p in prs]
    return uit


def _bestellingen(q: str) -> list[dict]:
    """Bestellijst van de app (geen Autotask): product, merk, ticket, klant, leverancier, inkooporder, track & trace."""
    try:
        from .h_voorraad import _stand, order_status
        w = [x.lower() for x in _woorden(q)]
        uit = []
        for o in _stand()['orders']:
            lev = o.get('delivery') or {}
            tekst = ' '.join(str(v or '') for v in (o.get('brand'), o.get('name'), o.get('ticketNumber'), o.get('ticketTitle'), o.get('company'),
                                                     o.get('supplier'), o.get('poNumber'), lev.get('code'), ' '.join(o.get('codes') or []))).lower()
            if all(x in tekst for x in w):
                lab, _ = order_status(o)
                uit.append({'id': o['id'], 'what': f"{o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}",
                            'status': o.get('status'), 'statusLabel': lab, 'ticketId': o.get('ticketId'), 'ticketNumber': o.get('ticketNumber') or '',
                            'company': o.get('company') or '', 'track': ' '.join(v for v in (lev.get('carrier'), lev.get('code')) if v), 'url': lev.get('url') or '',
                            'ts': str(o.get('orderedAt') or o.get('at') or '')})
        uit.sort(key=lambda x: x['ts'], reverse=True)
        return uit[:40]
    except Exception as e:  # noqa: BLE001
        log.info('Zoeken in bestellingen: %s', str(e)[:120])
        return []
