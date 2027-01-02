"""Blokuren (v2.173): stand van een blokurencontract, onderdeel 'Blokuren' in de klantrapportage en een nieuw contract in een paar stappen.

Autotask: contract van het soort Block Hours met een of meer ContractBlocks (ingekochte uren met een tarief en een looptijd). Regels van
Autotask (developer-help ContractBlocks/Contracts): een blok valt binnen de looptijd van het contract, begin < einde, uren en tarief >= 0,
een blok is niet te verwijderen en na facturatie niet meer te wijzigen; ContractRates mogen niet op Block Hours. Zonder blok kan er geen
tijd op het contract, daarom maakt de app contract en blok altijd samen.
Gebruikt = TimeEntries op het contract (hoursToBill, anders hoursWorked), net als in het klantdashboard.

Geld (keuze eigenaar 2-1-2027): de ingekochte uren zijn een abonnement in Exact; daar maakt de app geen factuurregel van. Pas als de blokuren
OP zijn, komen de uren daarboven als uurtje factuurtje in Facturatie (`bron` + `verdeel`, gebruikt door h_facturatie). Tarief daarvan: het tarief
voor extra uren op het contract (overageBillingRate), anders het tarief van het blok, anders het gewone tarief per niveau.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
VERS = 300
WARN = 80   # vanaf dit percentage gebruikt: aandacht


def _dag(v) -> str:
    return str(v or '')[:10]


def _nl(d: str) -> str:
    return f'{d[8:10]}-{d[5:7]}-{d[:4]}' if len(d) >= 10 else d


def _uren(t: dict) -> float:
    return float(t.get('hoursToBill') if t.get('hoursToBill') is not None else (t.get('hoursWorked') or 0))


def soort(at) -> list:
    """De waarden van contractType die een blokurencontract zijn."""
    return [p['value'] for p in at.picklists('Contracts').get('contractType', []) if re.search(r'block|blok', str(p.get('label') or ''), re.I)]


def gefactureerd() -> dict:
    """{tijdregel: uren boven de blokuren die al op een factuur stonden}; die gaan niet nog eens van later bijgekochte uren af."""
    from .h_facturatie import _stand
    return {str(i): float(u or 0) for v in _stand()['verwerkt'] for i, u in (v.get('blok') or {}).items()}


def bron(at, ids) -> dict:
    """Alles wat nodig is om te bepalen welke uren boven de blokuren vallen: {contract: {blocks, lines, rate}}."""
    ids = sorted({int(i) for i in ids})
    if not ids:
        return {}
    uit = {i: {'blocks': [], 'lines': [], 'rate': 0.0} for i in ids}
    f = [{'op': 'in', 'field': 'contractID', 'value': ids}]
    for b in at.query('ContractBlocks', f, ['id', 'contractID', 'startDate', 'endDate', 'hours', 'hourlyRate'], 2000):
        k = uit.get(b.get('contractID'))
        if k:
            k['blocks'].append({'start': _dag(b.get('startDate')), 'end': _dag(b.get('endDate')), 'hours': float(b.get('hours') or 0)})
            k['rate'] = max(k['rate'], float(b.get('hourlyRate') or 0))
    begin = min([b['start'] for k in uit.values() for b in k['blocks'] if b['start']] or [''])
    if begin:
        f.append({'op': 'gte', 'field': 'dateWorked', 'value': f'{begin}T00:00:00Z'})
    for t in at.query('TimeEntries', f, ['id', 'contractID', 'dateWorked', 'hoursWorked', 'hoursToBill', 'isNonBillable'], 20000, 20000):
        if t.get('contractID') in uit and not t.get('isNonBillable'):
            uit[t['contractID']]['lines'].append({'id': t['id'], 'date': _dag(t.get('dateWorked')), 'hours': _uren(t)})
    try:
        for c in at.query('Contracts', [{'op': 'in', 'field': 'id', 'value': ids}], ['id', 'overageBillingRate'], 500):
            if float(c.get('overageBillingRate') or 0) > 0:
                uit[c['id']]['rate'] = float(c['overageBillingRate'])
    except ApiFout as e:
        log.info('Blokuren: tarief voor extra uren niet opgehaald (%s)', str(e)[:160])
    return uit


def verdeel(blokken: list[dict], regels: list[dict], vast: dict) -> tuple[dict, set]:
    """Uren op volgorde van datum van de blokken afhalen die op die dag lopen. Geeft ({tijdregel: uren boven de blokuren}, {tijdregels op
    een dag zonder lopend blok}); van die laatste is niet te zeggen of ze gefactureerd mogen worden."""
    rest = [dict(b) for b in sorted(blokken, key=lambda b: (b['end'] or '9999', b['start']))]
    over, zonder = {}, set()
    for r in sorted(regels, key=lambda r: (r['date'], r['id'])):
        nog = r['hours'] - vast.get(str(r['id']), 0)
        mag = [b for b in rest if b['start'] <= r['date'] <= (b['end'] or '9999')]
        if not mag:
            zonder.add(r['id'])
            continue
        for b in mag:
            n = min(max(nog, 0), b['hours'])
            b['hours'] -= n
            nog -= n
        if round(nog, 2) > 0:
            over[r['id']] = round(nog, 2)
    return over, zonder


def _contracten(at, ids: list[int]) -> list[dict]:
    soorten = soort(at)
    if not soorten or not ids:
        return []
    from .h_contracten import _actief
    actief = str(_actief(at))
    r = at.query('Contracts', [{'op': 'in', 'field': 'companyID', 'value': ids[:200]}, {'op': 'in', 'field': 'contractType', 'value': soorten}],
                 ['id', 'contractName', 'companyID', 'startDate', 'endDate', 'isDefaultContract', 'status'], 500)
    return [{'id': x['id'], 'name': x.get('contractName') or f"Contract {x['id']}", 'companyId': x.get('companyID'), 'start': _dag(x.get('startDate')),
             'end': _dag(x.get('endDate')), 'default': bool(x.get('isDefaultContract')), 'active': str(x.get('status')) == actief} for x in r]


def stand(at, k: dict, tot: date | None = None) -> dict:
    """Ingekocht, gebruikt en over op `tot` (exclusief; standaard nu), met het gebruik per maand en de regels zelf."""
    tot = tot or (date.today() + timedelta(days=1))
    peil = (tot - timedelta(days=1)).isoformat()
    blokken = [{'id': b.get('id'), 'start': _dag(b.get('startDate')) or k['start'], 'end': _dag(b.get('endDate')) or k['end'], 'hours': float(b.get('hours') or 0),
                'rate': float(b.get('hourlyRate') or 0)}
               for b in at.query('ContractBlocks', [{'op': 'eq', 'field': 'contractID', 'value': k['id']}], ['id', 'contractID', 'startDate', 'endDate', 'hours', 'hourlyRate'], 200)]
    lopend = [b for b in blokken if b['start'] <= peil and (not b['end'] or b['end'] >= peil)] or blokken
    begin = min([b['start'] for b in lopend if b['start']] or [k['start']])
    eind = max([b['end'] for b in lopend if b['end']] or [k['end']])
    f = [{'op': 'eq', 'field': 'contractID', 'value': k['id']}]
    if begin:
        f.append({'op': 'gte', 'field': 'dateWorked', 'value': f'{begin}T00:00:00Z'})
    regels = []
    for t in at.query('TimeEntries', f, ['id', 'ticketID', 'taskID', 'hoursWorked', 'hoursToBill', 'dateWorked', 'contractID', 'isNonBillable'], 10000, 10000):
        d = _dag(t.get('dateWorked'))
        if d and not t.get('isNonBillable') and d <= peil and (not eind or d <= eind):
            regels.append({'id': t.get('id'), 'ticketId': t.get('ticketID'), 'taskId': t.get('taskID'), 'date': d, 'hours': _uren(t)})
    gekocht, gebruikt = round(sum(b['hours'] for b in lopend), 2), round(sum(r['hours'] for r in regels), 2)
    maanden: dict = {}
    for r in regels:
        maanden[r['date'][:7]] = maanden.get(r['date'][:7], 0) + r['hours']
    try:
        al = gefactureerd()
    except ApiFout as e:
        log.info('Blokuren: al gefactureerde extra uren niet gelezen (%s)', str(e)[:160])
        al = {}
    apart = round(sum(al.get(str(r['id']), 0) for r in regels), 2)
    over = round(gekocht - gebruikt + apart, 2)
    op, rest = '', None
    try:   # bij dit tempo: pas zinnig na een paar weken
        dagen = (date.fromisoformat(peil) - date.fromisoformat(begin)).days + 1
        if gebruikt > 0 and dagen >= 21 and eind:
            tempo = gebruikt / dagen
            resterend = (date.fromisoformat(eind) - date.fromisoformat(peil)).days
            if over > 0 and over / tempo < resterend:
                op = (date.fromisoformat(peil) + timedelta(days=int(over / tempo))).isoformat()
            rest = round(over - tempo * max(0, resterend), 1)
    except ValueError:
        pass
    return {**k, 'from': begin, 'to': eind, 'bought': gekocht, 'used': gebruikt, 'left': over, 'billed': apart, 'pct': round((gebruikt - apart) * 100 / gekocht) if gekocht else None,
            'rate': max([b['rate'] for b in lopend] or [0]), 'blocks': lopend, 'months': maanden, 'lines': regels, 'runsOut': op, 'expectedLeft': rest}


def voor_klant(at, ids: list[int], van: date | None = None, tot: date | None = None) -> list[dict]:
    """Blokurencontracten van deze bedrijven die in de periode liepen (zonder periode: nu), met hun stand aan het eind daarvan."""
    nu = date.today()
    a, z = (van or nu).isoformat(), ((min(tot, nu + timedelta(days=1)) if tot else nu + timedelta(days=1)) - timedelta(days=1)).isoformat()
    uit = []
    for k in _contracten(at, ids):
        if k['start'] and k['start'] > z or k['end'] and k['end'] < a:
            continue
        if not k['active'] and not (k['end'] and k['end'] < nu.isoformat()):
            continue   # op inactief gezet vóór het einde: vervallen
        uit.append(stand(at, k, date.fromisoformat(z) + timedelta(days=1)))
    return sorted(uit, key=lambda x: (x['name'].lower(), x['from']))


# ---------------------------------------------------------------- onderdeel van de klantrapportage
def onderdeel(comp: int, ids: list[int], p: dict) -> dict:
    from . import h_autotask as A
    from .h_klantrapport import _blokken
    from .h_klantrapportage import KORT, MAANDEN, _nl as getal
    at = A._at()
    lijst = voor_klant(at, ids, p['van'].date(), p['tot'].date())
    lijst = [k for k in lijst if k['bought'] or k['used']]
    if not lijst:
        return {'none': 'Deze klant heeft in deze periode geen blokurencontract.'}
    van, tot = p['van'].date().isoformat(), p['tot'].date().isoformat()
    uur = lambda h: getal(h, 0 if h == int(h) else 2 if round(h * 10) != h * 10 else 1)  # noqa: E731
    per: dict = {}
    for k in lijst:
        k['usedPeriod'] = round(sum(r['hours'] for r in k['lines'] if van <= r['date'] < tot), 2)
        for r in k['lines']:
            if van <= r['date'] < tot:
                s = ('t', r['ticketId']) if r['ticketId'] else ('p', r['taskId'])
                x = per.setdefault(s, {'hours': 0.0, 'last': ''})
                x['hours'] += r['hours']
                x['last'] = max(x['last'], r['date'])
    tickets, taken, projecten = {}, {}, {}
    try:
        tickets = {t['id']: t for t in _blokken(at, 'Tickets', 'id', [i for s, i in per if s == 't'], [], ['id', 'ticketNumber', 'title'])}
        taken = {t['id']: t for t in _blokken(at, 'Tasks', 'id', [i for s, i in per if s == 'p'], [], ['id', 'projectID', 'title'])}
        projecten = {x['id']: x for x in _blokken(at, 'Projects', 'id', {t.get('projectID') for t in taken.values()}, [], ['id', 'projectName'])}
    except ApiFout as e:
        log.info('Blokuren: omschrijving bij de uren niet opgehaald (%s)', str(e)[:160])
    werk = []
    for (s, i), x in per.items():
        if s == 't':
            t = tickets.get(i) or {}
            ref, titel = t.get('ticketNumber') or 'Ticket', t.get('title') or ''
        else:
            t = taken.get(i) or {}
            ref, titel = 'Project', ' - '.join(y for y in ((projecten.get(t.get('projectID')) or {}).get('projectName') or '', t.get('title') or '') if y)
        werk.append({'ref': ref, 'title': titel, 'hours': round(x['hours'], 2), 'last': _nl(x['last'])})
    werk.sort(key=lambda w: -w['hours'])
    maanden: dict = {}
    for k in lijst:
        for m, h in k['months'].items():
            maanden[m] = maanden.get(m, 0) + h
    eerste = min(k['from'] for k in lijst if k['from'])[:7] if any(k['from'] for k in lijst) else min(maanden or [van[:7]])
    laatste = min(tot, (date.today() + timedelta(days=1)).isoformat())
    laatste = (date.fromisoformat(laatste) - timedelta(days=1)).isoformat()[:7]
    reeks, (j, m) = [], (int(eerste[:4]), int(eerste[5:7]))
    while f'{j}-{m:02d}' <= laatste and len(reeks) < 36:
        reeks.append({'label': f"{KORT[m - 1]}{f' {j % 100}' if eerste[:4] != laatste[:4] else ''}", 'hours': round(maanden.get(f'{j}-{m:02d}', 0), 2)})
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    gekocht, gebruikt = round(sum(k['bought'] for k in lijst), 2), round(sum(k['used'] for k in lijst), 2)
    apart = round(sum(k['billed'] for k in lijst), 2)
    over, in_p = round(gekocht - gebruikt + apart, 2), round(sum(k['usedPeriod'] for k in lijst), 2)
    kpi = {'bought': gekocht, 'used': gebruikt, 'left': over, 'pct': round(gebruikt * 100 / gekocht) if gekocht else None, 'usedPeriod': in_p, 'contracts': len(lijst)}
    z = [f"In {p['dit']} zijn {uur(in_p)} blokuren gebruikt.",
         f"Van de {uur(gekocht)} ingekochte uren zijn er {uur(gebruikt)} gebruikt" + (f"; er {'is' if over == 1 else 'zijn'} nog {uur(over)} uur beschikbaar." if over >= 0 else
                                                                                      f'. {uur(-over)} uur valt buiten de blokuren en factureren wij apart.')]
    if apart:
        z.append(f'{uur(apart)} uur boven de blokuren is al apart gefactureerd.')
    lopend = p['tot'] > datetime.now() - timedelta(days=45)   # een verwachting hoort niet in een rapport over lang geleden
    een = lijst[0] if len(lijst) == 1 else None
    if een and lopend and een['runsOut']:
        d = date.fromisoformat(een['runsOut'])
        z.append(f'Bij dit tempo zijn de uren rond {d.day} {MAANDEN[d.month - 1]} {d.year} op. Wij bespreken graag op tijd of u uren wilt bijkopen.')
    elif een and lopend and (een['expectedLeft'] or 0) >= 1 and een['to'] > date.today().isoformat():
        z.append(f"Bij dit tempo houdt u aan het eind van het contract ({_nl(een['to'])}) ongeveer {getal(een['expectedLeft'])} uur over.")
    weg = ('lines', 'months', 'blocks')
    return {'kpi': kpi, 'contracts': [{**{a: b for a, b in k.items() if a not in weg}, 'fromText': _nl(k['from']), 'toText': _nl(k['to'])} for k in lijst],
            'months': reeks, 'work': werk[:80], 'workMore': max(0, len(werk) - 80), 'summary': z}


# ---------------------------------------------------------------- nieuw contract en uren bijkopen
def _eis(c: Ctx) -> None:
    from .h_backup import _zet_auth
    from .rechten import is_directie
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie maakt contracten aan.')


def _getal(v, wat: str, leeg: float | None = None) -> float:
    s = str(v if v is not None else '').strip().replace('€', '').replace(' ', '')
    if not s:
        if leeg is not None:
            return leeg
        raise ApiFout(f'Vul in: {wat}.')
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        g = float(s)
    except ValueError:
        raise ApiFout(f'{wat[0].upper() + wat[1:]} is geen getal.') from None
    if g < 0 or g > 1_000_000 or g != g:
        raise ApiFout(f'{wat[0].upper() + wat[1:]} klopt niet.')
    return round(g, 2)


def _datum(v, wat: str) -> date:
    try:
        return date.fromisoformat(str(v or '')[:10])
    except ValueError:
        raise ApiFout(f'Kies {wat}.') from None


def _blok(at, cid: int, start: date, eind: date, uren: float, tarief: float, aankoop: date) -> int:
    from .h_contracten import _post_kind
    body = {'contractID': cid, 'datePurchased': f'{aankoop}T00:00:00Z', 'startDate': f'{start}T00:00:00Z', 'endDate': f'{eind}T00:00:00Z', 'hours': uren, 'hourlyRate': tarief}
    actief = next((p['value'] for p in at.picklists('ContractBlocks').get('status', []) if re.fullmatch(r'\s*(active|actief)\s*', str(p.get('label') or ''), re.I)), None)
    if actief is not None:
        body['status'] = actief
    bid = (_post_kind(at, 'Contracts', cid, 'Blocks', 'ContractBlocks', body) or {}).get('itemId')
    if not bid:
        raise ApiFout('Autotask gaf geen nummer van het urenblok terug.')
    return int(bid)


@api('bd.blok.opties')
def bd_blok_opties(c: Ctx, b: dict) -> dict:
    """{companyId}: de huidige blokurencontracten met hun stand en een voorstel voor het nieuwe contract."""
    from . import h_autotask as A
    _eis(c)
    at = A._at()
    comp = int(b['companyId'])
    nu = date.today()
    alle = [k for k in _contracten(at, [comp]) if k['active'] or k['end'] >= (nu - timedelta(days=120)).isoformat()]
    alle.sort(key=lambda k: k['end'], reverse=True)
    uit = []
    for k in alle[:6]:
        s = stand(at, k)
        uit.append({**{a: w for a, w in s.items() if a not in ('lines', 'months')}, 'running': k['active'] and k['start'] <= nu.isoformat() <= (k['end'] or '9999')})
    vorig = next((k for k in uit if k['running']), uit[0] if uit else None)
    jaar = nu.year + (1 if nu.month == 12 else 0)
    bezet = next((k for k in uit if k['active'] and k['start'] <= f'{jaar}-01-01' and k['end'] >= f'{jaar}-12-31'), None)
    return {'contracts': uit, 'suggest': {'name': f'Blokuren {jaar}', 'start': f'{jaar}-01-01', 'end': f'{jaar}-12-31',
                                          'hours': sum(x['hours'] for x in vorig['blocks'] if x['rate']) or vorig['bought'] if vorig else '', 'rate': (vorig or {}).get('rate') or '',
                                          'carry': max(0, vorig['left']) if vorig else 0, 'from': (vorig or {}).get('name') or '', 'fromId': (vorig or {}).get('id')},
            'already': (bezet or {}).get('name') or '', 'typeKnown': bool(soort(at)), 'today': nu.isoformat()}


@api('bd.blok.nieuw')
def bd_blok_nieuw(c: Ctx, b: dict) -> dict:
    """{companyId, company, name, start, end, hours, rate, carry?: resterende uren uit het vorige contract (tarief 0), default?, description?}"""
    from . import h_autotask as A
    from .h_contracten import _actief, eis_klant, enig_standaard
    _eis(c)
    comp = int(b['companyId'])
    naam = str(b.get('name') or '').strip()[:100]
    if not naam:
        raise ApiFout('Geef het contract een naam.')
    start, eind = _datum(b.get('start'), 'de begindatum'), _datum(b.get('end'), 'de einddatum')
    if eind <= start:
        raise ApiFout('De einddatum moet na de begindatum liggen.')
    uren, tarief, mee = _getal(b.get('hours'), 'het aantal uren'), _getal(b.get('rate'), 'het uurtarief'), _getal(b.get('carry'), 'de resterende uren', 0)
    if uren <= 0:
        raise ApiFout('Vul het aantal uren in.')
    at = A._at()
    soorten = soort(at)
    if not soorten:
        raise ApiFout("Autotask kent het contracttype 'Block Hours' niet. Er is niets aangemaakt.")
    eis_klant(at, comp)
    dubbel = next((k for k in _contracten(at, [comp]) if k['active'] and k['name'].lower() == naam.lower()), None)
    if dubbel:
        raise ApiFout(f"Deze klant heeft al een actief contract met de naam '{naam}'. Koop daar uren bij of kies een andere naam.")
    body = {'companyID': comp, 'contractName': naam, 'contractType': soorten[0], 'status': _actief(at), 'startDate': f'{start}T00:00:00Z', 'endDate': f'{eind}T00:00:00Z',
            'isDefaultContract': b.get('default', True) is not False, 'timeReportingRequiresStartAndStopTimes': 0, 'estimatedHours': round(uren + mee, 2),
            'estimatedRevenue': round(uren * tarief, 2), 'estimatedCost': 0,
            'description': (str(b.get('description') or '').strip() or f'Blokurencontract: {uren:g} uur'.replace('.', ',') + (f' + {mee:g} uur meegenomen'.replace('.', ',') if mee else '') + '.')[:2000]}
    cid = (at.req('POST', 'Contracts', body) or {}).get('itemId')
    if not cid:
        raise ApiFout('Autotask gaf geen contractnummer terug.')
    vandaag, let_op = date.today(), []
    try:
        _blok(at, int(cid), start, eind, uren, tarief, vandaag)
    except ApiFout as e:   # contract zonder uren: daar kan geen tijd op. Meteen op inactief, anders staat er een leeg standaardcontract
        try:
            at.req('PATCH', 'Contracts', {'id': int(cid), 'status': next(p['value'] for p in at.picklists('Contracts').get('status', []) if re.search(r'inactive|inactief', str(p.get('label') or ''), re.I)),
                                          'isDefaultContract': False})
            terug = ' Het lege contract is op inactief gezet; je kunt het opnieuw proberen.'
        except (ApiFout, StopIteration):
            terug = f" Het contract '{naam}' staat nu zonder uren in Autotask: zet het daar op inactief."
        raise ApiFout(f'De uren zijn niet op het contract gekomen: {str(e)[:200]}.{terug}') from None
    if mee > 0:
        try:
            _blok(at, int(cid), start, eind, mee, 0, vandaag)
        except ApiFout as e:
            let_op.append(f'De {mee:g} meegenomen uren zijn niet toegevoegd: {str(e)[:160]}')
    if body['isDefaultContract']:
        fouten: list = []
        enig_standaard(at, comp, int(cid), fouten)
        let_op += fouten
    from . import h_tarieven
    h_tarieven._SC.clear()
    _CACHE.clear()
    c.L(f"Blokurencontract '{naam}' aangemaakt: {uren:g} uur" + (f' en {mee:g} uur meegenomen' if mee else '') + '.')
    return {'contractId': int(cid), 'name': naam, 'amount': round(uren * tarief, 2), 'warnings': let_op}


@api('bd.blok.bij')
def bd_blok_bij(c: Ctx, b: dict) -> dict:
    """{companyId, company, contractId, hours, rate}: uren bijkopen op een bestaand contract (een extra blok tot het einde van het contract)."""
    from . import h_autotask as A
    _eis(c)
    uren, tarief = _getal(b.get('hours'), 'het aantal uren'), _getal(b.get('rate'), 'het uurtarief')
    if uren <= 0:
        raise ApiFout('Vul het aantal uren in.')
    at = A._at()
    k = next((x for x in _contracten(at, [int(b['companyId'])]) if x['id'] == int(b['contractId'])), None)
    if not k:
        raise ApiFout('Dit blokurencontract is niet gevonden bij deze klant.')
    vandaag = date.today()
    if not k['active'] or not k['end'] or k['end'] <= vandaag.isoformat():
        raise ApiFout('Dit contract is afgelopen. Maak een nieuw blokurencontract.')
    begin = max(k['start'], vandaag.replace(day=1).isoformat())
    s = stand(at, k)
    if s['blocks'] and s['from']:   # zelfde begin als de lopende uren: dan tellen ze overal bij elkaar op
        begin = s['from']
    _blok(at, k['id'], date.fromisoformat(begin), date.fromisoformat(s['to'] or k['end']), uren, tarief, vandaag)
    from . import h_facturatie
    h_facturatie.vergeet()   # uren die boven de blokuren vielen, kunnen nu weer binnen het contract vallen
    _CACHE.clear()
    c.L(f"{uren:g} uur bijgekocht op '{k['name']}'.")
    return {'ok': True, 'amount': round(uren * tarief, 2), 'left': round(s['left'] + uren, 2), 'warnings': []}


def lopend(at, ids: list[int]) -> list[dict]:
    """Lopende contracten met stand, 5 min onthouden (klantscherm)."""
    sl = tuple(sorted(ids))
    item = _CACHE.get(sl)
    if item and time.time() - item[0] < VERS:
        return item[1]
    r = [{a: w for a, w in k.items() if a not in ('lines', 'months')} for k in voor_klant(at, ids)]
    _CACHE[sl] = (time.time(), r)
    return r


def klanten_met(at, dagen: int = 120) -> set:
    """Bedrijven met een blokurencontract dat loopt of kort geleden afliep."""
    soorten = soort(at)
    if not soorten:
        return set()
    from .h_contracten import _actief
    grens = (date.today() - timedelta(days=dagen)).isoformat()
    return {x.get('companyID') for x in at.query('Contracts', [{'op': 'in', 'field': 'contractType', 'value': soorten}, {'op': 'eq', 'field': 'status', 'value': _actief(at)},
                                                               {'op': 'gte', 'field': 'endDate', 'value': f'{grens}T00:00:00Z'}], ['id', 'companyID', 'endDate'], 2000)}
