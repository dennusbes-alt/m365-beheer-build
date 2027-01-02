"""Klantdashboards: één overzicht voor een organisatie met al haar onderdelen (bijv. een scholenkoepel met scholen als aparte
Autotask-bedrijven).

- Inrichting (directie, Instellingen > Klantdashboards; gedeeld 'klantdashboards'): naam, hoofdbedrijf, onderdelen = de
  Autotask-bedrijven met dat hoofdbedrijf als parent (parentCompanyID) en/of waarvan de naam begint met een voorvoegsel
  (bijv. 'CBS '), plus losse bedrijven; kijkers = e-mailadressen van collega's die het mogen zien (de directie ziet alles).
  Geen klant- of persoonsnamen in de code: alles staat in de gedeelde lijst.
- `kd.data`: open tickets van alle onderdelen, gesplitst in nieuw (status New), lopend (binnen de SLA) en langlopend (buiten de SLA,
  h_sdniveau), met te laat; en het blokurencontract (Block Hours, actief): ingekocht = ContractBlocks.hours van de blokken die nu
  lopen, gebruikt = TimeEntries op dat contract binnen die periode (hoursToBill, anders hoursWorked), beschikbaar = het verschil.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from .clients import Draden as ThreadPoolExecutor
from datetime import date, datetime, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lk = threading.Lock()
_CACHE: dict = {}
_BEZIG: set = set()      # dashboards die nu op de achtergrond worden bijgewerkt
VERS_SEC = 60            # jonger: direct het bekende antwoord
OUD_SEC = 1800           # tot 30 min: direct het bekende antwoord en op de achtergrond bijwerken
DEEL_SEC = 600           # blokuren: 10 min onthouden
DELEN_SEC = 3600         # welke bedrijven bij het dashboard horen verandert zelden: 1 uur


def _stand(vers: bool = False) -> list:
    w = GEDEELD.lees_raw('klantdashboards', 0 if vers else 120)
    try:
        return json.loads(w) if w else []
    except ValueError:
        return []


def _mag(c: Ctx, d: dict) -> bool:
    from .h_mail import afzender
    return is_directie(c.staat) or (afzender(c.staat) or '').lower() in {str(m).lower() for m in d.get('viewers') or []}


@api('kd.lijst')
def kd_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    zicht = [d for d in _stand() if _mag(c, d)]
    for d in zicht[:3]:   # alvast ophalen, zodat het dashboard direct staat als je het opent
        if d['id'] not in _CACHE:
            _ververs(c, d)
    return {'dashboards': [{'id': d['id'], 'name': d.get('name') or '', 'parentId': d.get('parentId'), 'prefix': d.get('prefix') or '', 'extra': d.get('extra') or []} for d in zicht],
            'canEdit': is_directie(c.staat),
            'all': _stand() if is_directie(c.staat) else []}


@api('kd.opslaan')
def kd_opslaan(c: Ctx, b: dict) -> dict:
    """{id?, name, parentId?, parentName?, prefix?, extra?: [{id, name}], viewers?: [mail]} of {id, remove: true}. Alleen de directie."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Klantdashboards inrichten kan alleen de directie.')
    with _lk:
        lijst = _stand(True)
        if b.get('remove'):
            lijst = [d for d in lijst if d['id'] != b.get('id')]
        else:
            naam = str(b.get('name') or '').strip()
            if len(naam) < 2:
                raise ApiFout('Geef het dashboard een naam.')
            if b.get('parentId') in (None, '') and not str(b.get('prefix') or '').strip() and not b.get('extra'):
                raise ApiFout('Kies het hoofdbedrijf, een voorvoegsel of losse bedrijven.')
            d = next((x for x in lijst if x['id'] == b.get('id')), None) or {'id': uuid.uuid4().hex[:8]}
            d.update(name=naam[:80], parentId=int(b['parentId']) if b.get('parentId') not in (None, '') else None, parentName=str(b.get('parentName') or '')[:120],
                     prefix=str(b.get('prefix') or '').strip()[:40], extra=[{'id': int(x['id']), 'name': str(x.get('name') or '')[:120]} for x in (b.get('extra') or []) if x.get('id') is not None],
                     viewers=sorted({str(m).strip().lower() for m in (b.get('viewers') or []) if '@' in str(m)}),
                     pinned=sorted({str(m).strip().lower() for m in (b.get('pinned') or []) if '@' in str(m)}))
            if d not in lijst:
                lijst.append(d)
        GEDEELD.schrijf_raw('klantdashboards', json.dumps(lijst, separators=(',', ':')))
    _CACHE.clear()
    c.L('Klantdashboards bijgewerkt.')
    return {'all': lijst}


def _onderdelen(at, d: dict, vers: bool = False) -> list[dict]:
    """Alle Autotask-bedrijven van het dashboard (hoofdbedrijf, onderliggende bedrijven, voorvoegsel, losse bedrijven); 10 min onthouden."""
    sleutel = ('delen', d['id'], d.get('parentId'), d.get('prefix'), tuple(x['id'] for x in d.get('extra') or []))
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < DELEN_SEC:
        return item[1]
    uit = _onderdelen_ophalen(at, d)
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _onderdelen_ophalen(at, d: dict) -> list[dict]:
    gevonden: dict = {}
    if d.get('parentId') is not None:
        for x in at.query('Companies', [{'op': 'eq', 'field': 'id', 'value': d['parentId']}], ['id', 'companyName'], 1):
            gevonden[x['id']] = x.get('companyName') or ''
        try:
            for x in at.query('Companies', [{'op': 'eq', 'field': 'parentCompanyID', 'value': d['parentId']}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                              ['id', 'companyName'], 500):
                gevonden[x['id']] = x.get('companyName') or ''
        except ApiFout as e:
            log.info('Onderliggende bedrijven: %s', e)
    if d.get('prefix'):
        for x in at.query('Companies', [{'op': 'beginsWith', 'field': 'companyName', 'value': d['prefix']}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                          ['id', 'companyName'], 500):
            gevonden[x['id']] = x.get('companyName') or ''
    for x in d.get('extra') or []:
        gevonden.setdefault(x['id'], x.get('name') or '')
    return sorted([{'id': k, 'name': v} for k, v in gevonden.items()], key=lambda x: x['name'].lower())


def _blokuren(at, ids: list[int], vers: bool = False) -> list[dict]:
    sleutel = ('blok', tuple(sorted(ids)))
    item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < DEEL_SEC:
        return item[1]
    uit = _blokuren_ophalen(at, ids)
    _CACHE[sleutel] = (time.time(), uit)
    return uit


def _blokuren_ophalen(at, ids: list[int]) -> list[dict]:
    """Alleen het lopende blokurencontract (Block Hours) per bedrijf: actief, looptijd rond vandaag, standaardcontract eerst.
    Oude jaren (ook als ze in Autotask nog actief staan) blijven weg. Met ingekocht / gebruikt / beschikbaar."""
    from .h_contracten import _actief
    typ = {str(p['value']): p['label'] for p in at.picklists('Contracts').get('contractType', [])}
    blok = {v for v, l in typ.items() if re.search(r'block|blok', l, re.I)}
    if not blok or not ids:
        return []
    k = at.query('Contracts', [{'op': 'in', 'field': 'companyID', 'value': ids[:200]}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                 ['id', 'contractName', 'contractType', 'companyID', 'startDate', 'endDate', 'isDefaultContract'], 200)
    vandaag = date.today().isoformat()
    uit = []
    per_bedrijf: dict = {}
    for x in [x for x in k if str(x.get('contractType')) in blok]:
        per_bedrijf.setdefault(x.get('companyID'), []).append(x)
    gekozen = []
    for lijst in per_bedrijf.values():
        nu = [x for x in lijst if str(x.get('startDate') or '')[:10] <= vandaag <= (str(x.get('endDate') or '')[:10] or '9999')]
        kandidaten = nu or [x for x in lijst if x.get('isDefaultContract')] or lijst
        beste = [x for x in kandidaten if x.get('isDefaultContract')] or kandidaten   # standaardcontract eerst
        gekozen.append(max(beste, key=lambda x: str(x.get('startDate') or '')))      # dan het meest recente
    for x in gekozen:
        try:
            blokken = at.query('ContractBlocks', [{'op': 'eq', 'field': 'contractID', 'value': x['id']}], None, 200)
        except ApiFout as e:
            log.info('ContractBlocks %s: %s', x['id'], e)
            blokken = []
        lopend = [b for b in blokken if str(b.get('dateBegin') or b.get('startDate') or '')[:10] <= vandaag <= (str(b.get('dateEnd') or b.get('endDate') or '')[:10] or '9999')]
        if not lopend:
            lopend = blokken
        ingekocht = round(sum(float(b.get('hours') or 0) for b in lopend), 2)
        begin = min([str(b.get('dateBegin') or b.get('startDate') or '')[:10] for b in lopend if b.get('dateBegin') or b.get('startDate')] or [str(x.get('startDate') or '')[:10]])
        eind = max([str(b.get('dateEnd') or b.get('endDate') or '')[:10] for b in lopend if b.get('dateEnd') or b.get('endDate')] or [str(x.get('endDate') or '')[:10]])
        gebruikt = 0.0
        try:
            f = [{'op': 'eq', 'field': 'contractID', 'value': x['id']}]
            if begin:
                f.append({'op': 'gte', 'field': 'dateWorked', 'value': f'{begin}T00:00:00Z'})
            for t in at.query('TimeEntries', f, ['id', 'hoursWorked', 'hoursToBill', 'dateWorked', 'isNonBillable'], 10000, 10000):
                if t.get('isNonBillable'):   # gaat in Autotask niet van de blokuren af
                    continue
                if eind and str(t.get('dateWorked') or '')[:10] > eind:
                    continue
                gebruikt += float(t.get('hoursToBill') if t.get('hoursToBill') is not None else (t.get('hoursWorked') or 0))
        except ApiFout as e:
            log.info('Uren op blokcontract %s: %s', x['id'], e)
        gebruikt = round(gebruikt, 2)
        uit.append({'id': x['id'], 'name': x.get('contractName') or '', 'from': begin, 'to': eind, 'bought': ingekocht, 'used': gebruikt, 'companyId': x.get('companyID'),
                    'left': round(ingekocht - gebruikt, 2), 'pct': round(gebruikt / ingekocht * 100) if ingekocht else None})
    return uit


@api('kd.data')
def kd_data(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    d = next((x for x in _stand() if x['id'] == b.get('id')), None)
    if not d:
        raise ApiFout('Dit dashboard bestaat niet (meer).')
    if not _mag(c, d):
        raise ApiFout('Je hebt geen toegang tot dit dashboard.')
    item = _CACHE.get(d['id'])
    leeftijd = time.time() - item[0] if item else None
    if item and not b.get('fresh') and leeftijd < VERS_SEC:
        return {**item[1], 'refreshing': d['id'] in _BEZIG}
    if item and leeftijd < OUD_SEC:   # direct tonen wat er is, de nieuwe stand komt op de achtergrond
        _ververs(c, d, bool(b.get('fresh')))
        return {**item[1], 'refreshing': True}
    if d['id'] in _BEZIG:   # wordt al uitgerekend (bijv. alvast door kd.lijst): daarop wachten in plaats van dubbel
        eind = time.time() + 45
        while d['id'] in _BEZIG and time.time() < eind:
            time.sleep(0.1)
        if d['id'] in _CACHE:
            return _CACHE[d['id']][1]
    return _bereken(c, d, bool(b.get('fresh')))


def _ververs(c: Ctx, d: dict, vers: bool = False) -> None:
    with _lk:
        if d['id'] in _BEZIG:
            return
        _BEZIG.add(d['id'])

    def werk():
        from .clients import achtergrond
        try:
            with achtergrond():
                _bereken(c, d, vers)
        except Exception as e:  # noqa: BLE001
            log.info('Klantdashboard %s bijwerken: %s', d.get('name'), e)
        finally:
            _BEZIG.discard(d['id'])
    threading.Thread(target=werk, daemon=True, name='klantdashboard').start()


def _bereken(c: Ctx, d: dict, vers: bool = False) -> dict:
    from . import h_autotask as A
    from .h_servicedesk import _tickets
    begin = time.time()
    at = A._at()
    delen = _onderdelen(at, d, vers)
    t_delen = time.time() - begin
    ids = [x['id'] for x in delen]
    if not ids:
        raise ApiFout('Er zijn (nog) geen Autotask-bedrijven bij dit dashboard gevonden.')
    tijden = {}

    def tickets():
        t0 = time.time()
        uit = []
        for i in range(0, len(ids), 100):
            uit += _tickets(at, [{'op': 'in', 'field': 'companyID', 'value': ids[i:i + 100]}], 500)
        tijden['tickets'] = time.time() - t0
        return uit

    def blokuren():
        t0 = time.time()
        r = _blokuren(at, ids, vers)
        tijden['blokuren'] = time.time() - t0
        return r
    with ThreadPoolExecutor(max_workers=2) as ex:
        ft, fb = ex.submit(tickets), ex.submit(blokuren)
        tk = [t for t in ft.result() if not t.get('delivery')]   # hardwaretickets: geen meldingen van de klant
        try:
            blok = fb.result()
        except ApiFout as e:
            log.info('Blokuren: %s', e)
            blok = []
    vorm = lambda t: {k: t.get(k) for k in ('id', 'number', 'title', 'company', 'status', 'priority', 'assigned', 'created', 'age', 'due', 'overdue', 'waiting', 'type')}  # noqa: E731
    nieuw = [vorm(t) for t in tk if t.get('isNew') and not t.get('longRunning')]
    lang = [vorm(t) for t in tk if t.get('longRunning')]
    lopend = [vorm(t) for t in tk if not t.get('isNew') and not t.get('longRunning')]
    per_school: dict = {}
    for t in tk:
        p = per_school.setdefault(t.get('company') or '', {'name': t.get('company') or '', 'open': 0, 'late': 0, 'long': 0})
        p['open'] += 1
        p['late'] += 1 if t.get('overdue') else 0
        p['long'] += 1 if t.get('longRunning') else 0
    uit = {'name': d.get('name'), 'companies': delen, 'new': nieuw, 'open': sorted(lopend, key=lambda t: (not t['overdue'], -(t['age'] or 0))),
           'long': sorted(lang, key=lambda t: -(t['age'] or 0)), 'blocks': blok, 'perCompany': sorted(per_school.values(), key=lambda x: -x['open']),
           # audit B13: te laat = nieuw + lopend over de deadline, net als per onderdeel en op Mijn dag (langlopend telt nooit als te laat)
           'counts': {'new': len(nieuw), 'open': len(lopend), 'late': sum(1 for t in nieuw + lopend if t['overdue']),
                      'lateNew': sum(1 for t in nieuw if t['overdue']), 'long': len(lang)},
           'at': datetime.now().strftime('%H:%M')}
    _CACHE[d['id']] = (time.time(), uit)
    log.info('Klantdashboard %s: %.1f s (onderdelen %.1f, tickets %.1f, blokuren %.1f; %d bedrijven, %d tickets)', d.get('name'), time.time() - begin, t_delen,
             tijden.get('tickets', 0), tijden.get('blokuren', 0), len(ids), len(tk))
    return uit


def op_mijn_dag(c: Ctx) -> list[dict]:
    """Klantdashboards die op de Mijn dag van deze medewerker staan ('Op Mijn dag tonen bij'), als korte samenvatting."""
    from .h_mail import afzender
    mail = (afzender(c.staat) or '').lower()
    uit = []
    for d in _stand():
        if mail and mail in {str(m).lower() for m in d.get('pinned') or []}:
            try:
                x = kd_data(c, {'id': d['id']})
                uit.append({'id': d['id'], 'name': x['name'], 'counts': x['counts'], 'blocks': x['blocks'],
                            'late': [t for t in x['new'] + x['open'] if t.get('overdue')][:5], 'new': x['new'][:5]})   # te laat: nieuw + lopend (B13)
            except ApiFout as e:
                uit.append({'id': d['id'], 'name': d.get('name') or '', 'error': str(e)[:160]})
    return uit
