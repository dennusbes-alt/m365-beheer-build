"""Zoeken bovenin (v2.125): alles snel terugvinden, ook na even weg te zijn geweest.

- `zk.zoek {q, soort?, open?}`: tickets (nummer; alle woorden in het onderwerp, in elke volgorde; via de klant; via de contactpersoon),
  bedrijven, contactpersonen, projecten en bestellingen (bestellijst van de app: product, ticket, leverancier, track & trace).
  Elk resultaat heeft een datum (`ts`, ISO) zodat de interface op 'meest recent' kan sorteren, en tickets `open`. Max. 40 per soort.
- `zk.recent`: wat je recent opende (tickets, bedrijven, projecten), per medewerker in een lokaal bestand (localStorage is na een herstart
  leeg omdat de app steeds op een andere poort draait). Vastgelegd door `na_actie` (server.py) na sd.ticket.detail, bd.detail en pr.project.
  Daarnaast je open tickets (nieuwste activiteit eerst), zodat 'wat was ik ook alweer aan het doen' één klik is.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .clients import ApiFout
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


@api('zk.zoek')
def zk_zoek(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    leeg = {'tickets': [], 'companies': [], 'contacts': [], 'projects': [], 'orders': [], 'q': q}
    if len(q) < 2:
        return leeg
    soort = str(b.get('soort') or 'alles')
    uit = dict(leeg)
    uit['orders'] = _bestellingen(q) if soort in ('alles', 'orders') else []
    if A._sleutel() is None:
        return uit
    at = A._at()
    woorden = _woorden(q)
    nummer = re.fullmatch(r'[tT]?\d{8}\.\d{1,4}', q)
    tv = ['id', 'ticketNumber', 'title', 'status', 'companyID', 'createDate', 'lastActivityDate', 'contactID', 'assignedResourceID']

    def contacten():
        if nummer:
            return []
        if '@' in q:
            f = [{'op': 'contains', 'field': 'emailAddress', 'value': q}]
        elif len(woorden) >= 2:
            f = [{'op': 'contains', 'field': 'firstName', 'value': woorden[0]}, {'op': 'contains', 'field': 'lastName', 'value': ' '.join(woorden[1:])}]
        elif re.fullmatch(r'[\d +()-]{6,}', q):
            f = [{'op': 'or', 'items': [{'op': 'contains', 'field': v, 'value': re.sub(r'\D', '', q)[-8:]} for v in ('phone', 'mobilePhone')]}]
        else:
            f = [{'op': 'or', 'items': [{'op': 'contains', 'field': v, 'value': q} for v in ('firstName', 'lastName', 'emailAddress')]}]
        return at.query('Contacts', f + [{'op': 'eq', 'field': 'isActive', 'value': 1}],
                        ['id', 'firstName', 'lastName', 'emailAddress', 'phone', 'mobilePhone', 'companyID', 'lastActivityDate', 'createDate'], 40, 40)

    def bedrijven():
        if nummer:
            return []
        f = [{'op': 'contains', 'field': 'companyName', 'value': w} for w in woorden] + [{'op': 'eq', 'field': 'isActive', 'value': True}]
        return at.query('Companies', f, ['id', 'companyName', 'phone', 'city', 'lastActivityDate', 'createDate'], 40, 40)

    def tickets_titel():
        if nummer:
            return at.query('Tickets', [{'op': 'eq', 'field': 'ticketNumber', 'value': q.upper() if q[0] in 'tT' else 'T' + q}], tv, 5, 5)
        return at.query('Tickets', [{'op': 'contains', 'field': 'title', 'value': w} for w in woorden], tv, 200, 400)

    def projecten():
        if nummer or soort not in ('alles', 'projects'):
            return []
        f = [{'op': 'contains', 'field': 'projectName', 'value': w} for w in woorden]
        return at.query('Projects', f, ['id', 'projectName', 'projectNumber', 'companyID', 'status', 'startDateTime', 'endDateTime', 'lastActivityDateTime'], 40, 40)

    taken = {'c': contacten, 'b': bedrijven, 't': tickets_titel, 'p': projecten}
    res: dict = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        f = {k: ex.submit(fn) for k, fn in taken.items()}
        for k, fu in f.items():
            try:
                res[k] = fu.result()
            except Exception as e:   # één onderdeel dat mislukt houdt de rest niet tegen
                log.info('Zoeken (%s): %s', k, str(e)[:160])
                res[k] = []
    cts, bds, tks, prs = res['c'], res['b'], res['t'], res['p']
    # tickets van gevonden klanten en contactpersonen (je weet het onderwerp niet altijd): de nieuwste
    extra = []
    try:
        if cts and soort in ('alles', 'tickets'):
            extra += at.query('Tickets', [{'op': 'in', 'field': 'contactID', 'value': [x['id'] for x in cts[:25]]}], tv, 200, 200)
        if bds and len(bds) <= 5 and soort in ('alles', 'tickets'):
            extra += at.query('Tickets', [{'op': 'in', 'field': 'companyID', 'value': [x['id'] for x in bds]},
                                          {'op': 'gte', 'field': 'createDate', 'value': time.strftime('%Y-%m-%dT00:00:00', time.gmtime(time.time() - 365 * 86400))}],
                              tv, 200, 300)
    except ApiFout as e:
        log.info('Zoeken (tickets via klant/contact): %s', str(e)[:160])
    gezien, alle = set(), []
    for t in tks + extra:
        if t.get('ticketNumber') and t['id'] not in gezien and not str(t.get('title') or '').startswith('Zelftest Justdata beheer'):
            gezien.add(t['id'])
            alle.append(t)
    klaar = {str(x) for x in A._klaar(at, 'Tickets')}
    try:
        e = A.eindstatussen(at, A._instellingen())
        klaar |= {str(x) for x in (e.get('complete'), e.get('invoice')) if x is not None}
    except Exception:  # noqa: BLE001
        pass
    if b.get('open'):
        alle = [t for t in alle if str(t.get('status')) not in klaar]
    # relevantie: titel met alle woorden > via klant/contact; daarbinnen nieuwste activiteit
    titelhit = {t['id'] for t in tks}
    alle.sort(key=lambda t: (t['id'] in titelhit, _iso(t.get('lastActivityDate') or t.get('createDate'))), reverse=True)
    alle = alle[:40]
    namen = {x['id']: x.get('companyName') or '' for x in bds}
    nodig = {t.get('companyID') for t in alle} | {x.get('companyID') for x in cts} | {p.get('companyID') for p in prs}
    try:
        namen.update({x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', [i for i in nodig if i not in namen], ['id', 'companyName'])})
    except ApiFout:
        pass
    cnamen = {x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() for x in cts}
    try:
        cnamen.update({x['id']: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip()
                       for x in _in(at, 'Contacts', [t.get('contactID') for t in alle if t.get('contactID') not in cnamen], ['id', 'firstName', 'lastName'])})
    except ApiFout:
        pass
    mensen = {}
    try:
        for m in A.medewerkers(at):
            mensen.setdefault(m['id'], str(m.get('name') or '').split(' (')[0])
    except Exception:  # noqa: BLE001
        pass
    st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    pst = {str(p['value']): p['label'] for p in at.picklists('Projects').get('status', [])} if prs else {}
    uit['tickets'] = [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                       'open': str(t.get('status')) not in klaar, 'company': namen.get(t.get('companyID'), ''), 'contact': cnamen.get(t.get('contactID'), ''),
                       'assigned': mensen.get(t.get('assignedResourceID'), ''), 'created': _iso(t.get('createDate')),
                       'ts': _iso(t.get('lastActivityDate') or t.get('createDate')), 'match': 'onderwerp' if t['id'] in titelhit else 'klant of contactpersoon'}
                      for t in alle] if soort in ('alles', 'tickets') else []
    uit['companies'] = [{'id': x['id'], 'name': x.get('companyName') or '', 'sub': ' · '.join(v for v in (x.get('city'), x.get('phone')) if v),
                         'ts': _iso(x.get('lastActivityDate') or x.get('createDate'))} for x in bds] if soort in ('alles', 'companies') else []
    uit['contacts'] = [{'id': x['id'], 'name': cnamen.get(x['id'], ''), 'companyId': x.get('companyID'), 'company': namen.get(x.get('companyID'), ''),
                        'sub': ' · '.join(v for v in (x.get('emailAddress'), x.get('mobilePhone') or x.get('phone')) if v),
                        'ts': _iso(x.get('lastActivityDate') or x.get('createDate'))} for x in cts] if soort in ('alles', 'contacts') else []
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
