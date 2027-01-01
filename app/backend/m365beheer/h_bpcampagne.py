"""BullPhish ID campagneplanning (v2.122.4): per klant phishingtests en trainingen plannen (ontvangers en schema).

BullPhish ID heeft geen API: een campagne starten of wijzigen kan alleen in het BullPhish-portaal. De app is daarom de planning:
per klant welke campagnes er lopen, voor wie (alle medewerkers, een BullPhish-groep of gekozen medewerkers) en wanneer (eenmalig
of herhalend). Per ronde houdt de app bij of hij in BullPhish is ingericht ('ingericht'), waarschuwt als een ronde binnen 7 dagen
start en nog niet is ingericht, en koppelt de uitkomst uit de gebruikersrapporten (h_bullphish) aan de ronde: per ontvanger de status.
Gedeeld in GEDEELD 'bullphish-plan' {items: [...]}.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth

_lock = threading.Lock()
SLEUTEL = 'bullphish-plan'
HERHAAL = {'once': (0, 'Eenmalig'), 'month': (1, 'Elke maand'), 'quarter': (3, 'Elk kwartaal'), 'half': (6, 'Elk halfjaar'), 'year': (12, 'Elk jaar')}
SOORT = {'phishing': 'Phishingtest', 'training': 'Training'}
ADRES = re.compile(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$', re.I)
STOP = {'de', 'het', 'een', 'en', 'van', 'voor', 'the', 'a', 'an', 'of', 'to', 'and', 'campaign', 'campagne', 'training', 'phishing', 'test'}


def _vorm(w) -> list[dict]:
    try:
        return list((json.loads(w) if w else {}).get('items') or [])
    except (ValueError, AttributeError):   # nooit als lege planning verder: de eerstvolgende wijziging zou dan alles overschrijven
        raise ApiFout('De campagneplanning in de gedeelde opslag is beschadigd en kan niet gelezen worden. Er is niets gewijzigd.') from None


def _lees(vers: bool = False) -> list[dict]:
    w = GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60)
    if w is None and GEDEELD.fout:
        raise ApiFout(f'De campagneplanning kon niet worden gelezen: {GEDEELD.fout}')
    return _vorm(w)


def _wijzig(fn):
    """Planning vers lezen, fn(items) geeft (nieuwe items, uitkomst), en bewaren met versiecontrole: plande een collega er net tussendoor, dan
    opnieuw met zijn planning erbij."""
    with _lock:
        for poging in range(6):
            w, tag = GEDEELD.lees_vers_tag(SLEUTEL)
            items, uit = fn(_vorm(w))
            try:
                GEDEELD.schrijf_als(SLEUTEL, json.dumps({'items': items}), tag)
                return uit
            except Botsing:
                time.sleep(0.2 * (poging + 1))
    raise ApiFout('De planning werd steeds tegelijk door een collega gewijzigd. Probeer het zo opnieuw.')


def _plus_maanden(d: date, n: int) -> date:
    m = d.month - 1 + n
    j, m = d.year + m // 12, m % 12 + 1
    dag = min(d.day, [31, 29 if j % 4 == 0 and (j % 100 or j % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(j, m, dag)


def rondes(p: dict, tot: date) -> list[str]:
    """Alle startdata van de campagne tot en met 'tot' (eenmalig = één ronde; count > 0 = maximaal zoveel rondes)."""
    try:
        start = datetime.strptime(p.get('start') or '', '%Y-%m-%d').date()
    except ValueError:
        return []
    stap = HERHAAL.get(p.get('repeat') or 'once', HERHAAL['once'])[0]
    uit, n, d = [], 0, start
    while d <= tot and len(uit) < 60:
        uit.append(d.isoformat())
        n += 1
        if not stap or (p.get('count') and n >= int(p['count'])):
            break
        d = _plus_maanden(start, stap * n)
    return uit


def _woorden(t: str) -> set:
    return {w for w in re.findall(r'[a-z0-9]{3,}', str(t or '').lower()) if w not in STOP}


def _resultaten(p: dict, rapport: dict | None, data: list[str]) -> list[dict]:
    """Campagnes uit het laatste rapport van de klant die bij een ronde horen (zelfde soort, datum binnen -3 / +21 dagen; bij
    meerdere de beste naamovereenkomst). Per ontvanger de status."""
    if not rapport:
        return []
    camps = [c for c in rapport.get(p['kind']) or [] if c.get('date')]
    gebruikers = rapport.get('users') or []
    ontv = {str(x).lower() for x in ((p.get('recipients') or {}).get('users') or [])}
    pw = _woorden(p.get('name'))
    uit = []
    for rd in data:
        r = datetime.strptime(rd, '%Y-%m-%d').date()
        kandidaten = [c for c in camps if -3 <= (datetime.strptime(c['date'], '%Y-%m-%d').date() - r).days <= 21]
        if not kandidaten:
            continue
        c = max(kandidaten, key=lambda c: (len(pw & _woorden(c['name'])), -abs((datetime.strptime(c['date'], '%Y-%m-%d').date() - r).days)))
        sleutel = c['name'] + '|' + c['date']
        per = [{'email': g['email'], 'name': g['name'], 'status': (g.get('camps') or {}).get(p['kind'], {}).get(sleutel, '')}
               for g in gebruikers if (g.get('camps') or {}).get(p['kind'], {}).get(sleutel)]
        if ontv:
            per = [x for x in per if x['email'] in ontv] + [{'email': e, 'name': e, 'status': 'missing'} for e in sorted(ontv - {x['email'] for x in per})]
        uit.append({'round': rd, 'campaign': c['name'], 'date': c['date'], 'counts': c.get('counts') or {}, 'targets': c.get('targets') or 0,
                    'rate': c.get('rate'), 'clickRate': c.get('clickRate'), 'users': sorted(per, key=lambda x: x['name'].lower())})
    return uit


def verrijk(p: dict, rapport: dict | None = None) -> dict:
    vandaag = date.today()
    alle = rondes(p, vandaag + timedelta(days=400))
    voorbij = [d for d in alle if d <= vandaag.isoformat()]
    komend = [d for d in alle if d > vandaag.isoformat()]
    ingericht = set(p.get('setup') or [])
    volgende = komend[0] if komend else None
    actief = p.get('active', True)
    res = _resultaten(p, rapport, voorbij) if rapport else []
    gezien = {r['round'] for r in res}
    # D16: een ronde met resultaten is al gestart (dus ingericht): die hoort niet meer bij 'nog inrichten'
    open_ = [d for d in alle if d not in ingericht and d not in gezien and d <= (vandaag + timedelta(days=7)).isoformat() and d >= (vandaag - timedelta(days=14)).isoformat()]
    gemist = [d for d in voorbij if d not in gezien and d <= (vandaag - timedelta(days=10)).isoformat() and d >= (vandaag - timedelta(days=120)).isoformat()]
    return {**p, 'repeatLabel': HERHAAL.get(p.get('repeat') or 'once', HERHAAL['once'])[1], 'kindLabel': SOORT.get(p['kind'], p['kind']),
            'rounds': alle[:24], 'next': volgende, 'last': voorbij[-1] if voorbij else None, 'setupDue': open_ if actief else [],
            'notSeen': gemist if actief and rapport is not None else [], 'results': res, 'done': bool(alle) and not komend}


def per_klant(c: Ctx) -> dict:
    """{klantsleutel: [verrijkte campagnes]} voor het overzicht (zonder rapportkoppeling, licht)."""
    uit: dict = {}
    for p in _lees():
        uit.setdefault(str(p.get('key') or ''), []).append(verrijk(p))
    return uit


def _rapport(c: Ctx, key: str) -> dict | None:
    from .h_bullphish import _per_klant
    try:
        k = _per_klant(c).get(key)
    except Exception:  # noqa: BLE001 - zonder rapporten werkt de planning gewoon
        return None
    return (k or {}).get('latest')


def _ik(c: Ctx) -> str:
    try:
        return str((c.staat.auth.account or {}).get('username') or '')
    except Exception:  # noqa: BLE001
        return ''


@api('bp.plan.lijst')
def bp_plan_lijst(c: Ctx, b: dict) -> dict:
    """{key?}: campagnes (van één klant met uitkomst per ontvanger, anders alle)."""
    _zet_auth(c)
    key = str(b.get('key') or '')
    items = [p for p in _lees(bool(b.get('fresh'))) if not key or p.get('key') == key]
    rapport = _rapport(c, key) if key else None
    lijst = [verrijk(p, rapport) for p in items]
    lijst.sort(key=lambda p: (not p['setupDue'], p['next'] or '9999', p.get('company') or ''))
    return {'items': lijst, 'repeat': {k: v[1] for k, v in HERHAAL.items()}, 'kinds': SOORT,
            'recipients': [{'email': g['email'], 'name': g['name'], 'position': g.get('position') or ''} for g in (rapport or {}).get('users') or []]}


@api('bp.plan.opslaan')
def bp_plan_opslaan(c: Ctx, b: dict) -> dict:
    """{item: {id?, key, company, companyId?, tid?, kind, name, recipients {mode all|group|users, group, users[]}, start, time, repeat, count, note, active}}."""
    _zet_auth(c)
    x = dict(b.get('item') or {})
    key = str(x.get('key') or '').strip().lower()
    if not key:
        raise ApiFout('Kies de klant.')
    if x.get('kind') not in SOORT:
        raise ApiFout('Kies phishingtest of training.')
    naam = str(x.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de campagne een naam (bijvoorbeeld de phishing-kit of de cursus in BullPhish).')
    try:
        datetime.strptime(str(x.get('start') or ''), '%Y-%m-%d')
    except ValueError:
        raise ApiFout('Kies een startdatum.') from None
    if (x.get('repeat') or 'once') not in HERHAAL:
        raise ApiFout('Onbekend schema.')
    r = dict(x.get('recipients') or {})
    mode = r.get('mode') if r.get('mode') in ('all', 'group', 'users') else 'all'
    users = sorted({str(u).strip().lower() for u in r.get('users') or [] if ADRES.match(str(u).strip())})
    if mode == 'users' and not users:
        raise ApiFout('Kies minstens een ontvanger, of kies "alle medewerkers".')
    if mode == 'group' and not str(r.get('group') or '').strip():
        raise ApiFout('Vul de naam van de groep in BullPhish in.')
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')

    def fn(items):
        oud = next((p for p in items if p.get('id') == x.get('id')), None) if x.get('id') else None
        item = {**(oud or {'id': uuid.uuid4().hex[:12], 'createdBy': _ik(c), 'created': nu, 'setup': []}),
                'key': key, 'company': str(x.get('company') or key)[:160], 'companyId': x.get('companyId'), 'tid': x.get('tid') or '',
                'kind': x['kind'], 'name': naam[:160], 'recipients': {'mode': mode, 'group': str(r.get('group') or '').strip()[:120], 'users': users if mode == 'users' else []},
                'start': x['start'], 'time': str(x.get('time') or '09:00')[:5], 'repeat': x.get('repeat') or 'once',
                'count': max(0, min(int(x.get('count') or 0), 60)), 'note': str(x.get('note') or '')[:2000], 'active': x.get('active', True) is not False,
                'updatedBy': _ik(c), 'updated': nu}
        return [p for p in items if p.get('id') != item['id']] + [item], (item, oud)
    item, oud = _wijzig(fn)
    c.L(f"BullPhish ID: campagne '{naam}' voor {item['company']} {'bijgewerkt' if oud else 'gepland'} ({HERHAAL[item['repeat']][1].lower()}, vanaf {item['start']}).")
    return {'item': verrijk(item)}


@api('bp.plan.weg')
def bp_plan_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)

    def fn(items):
        weg = next((p for p in items if p.get('id') == b.get('id')), None)
        if not weg:
            raise ApiFout('Deze campagne bestaat niet meer.')
        return [p for p in items if p.get('id') != b.get('id')], weg
    weg = _wijzig(fn)
    c.L(f"BullPhish ID: campagne '{weg.get('name')}' voor {weg.get('company')} uit de planning gehaald (niet in BullPhish zelf).")
    return {}


@api('bp.plan.ingericht')
def bp_plan_ingericht(c: Ctx, b: dict) -> dict:
    """{id, rounds[], on}: rondes markeren als (niet) ingericht in BullPhish."""
    _zet_auth(c)

    def fn(items):
        p = next((p for p in items if p.get('id') == b.get('id')), None)
        if not p:
            raise ApiFout('Deze campagne bestaat niet meer.')
        s = set(p.get('setup') or [])
        for r in b.get('rounds') or []:
            (s.add if b.get('on', True) else s.discard)(str(r)[:10])
        p['setup'] = sorted(s)[-60:]
        return items, p
    return {'item': verrijk(_wijzig(fn))}
