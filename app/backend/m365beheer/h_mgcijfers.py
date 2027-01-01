"""Management: financieel, medewerkers en klanten (v2.117). Alleen directie (poortwachter 'mg.').

Eén ophaalactie uit Autotask (alleen lezen) over de gekozen periode [van, tot) plus de even lange periode ervoor (vergelijking):
tijdregels, tickets, projecttaken, producten (Ticket/ProjectCharges), vaste-prijsmijlpalen, contracten met eenheden
(ContractServiceUnits / ContractServiceBundleUnits = terugkerende omzet en inkoop), geboekte regels (BillingItems), kansen.
`ophalen` haalt op, `bereken` rekent (los van Autotask, zodat de testmodus alleen `ophalen` vervangt).

Omzet = facturabele uren buiten contracten (tarief L1/L2 uit de inrichting, anders het roltarief) + producten (verkoop) +
terugkerende contractomzet (eenheden x prijs, naar rato per maand) + vaste-prijsmijlpalen. Inkoop = producten (inkoop) +
contracteenheden (cost). Personeelskosten = beschikbare uren x kostprijs per uur (instelling, per medewerker te overschrijven).
Toegevoegde waarde medewerker = geleverde waarde (facturabele uren + uren binnen contracten, tegen tarief) - kosten.
Instellingen in GEDEELD 'management-instellingen' {kostUur, kostPer: {rid: eur}, normPer: {rid: uren/week}, doelFact}.
NIET getest met een echte Autotask: veldnamen ContractServiceUnits/BundleUnits (price, cost), BillingItems (totalAmount, ourCost),
ProjectCharges, Tasks.completedDateTime.
"""
from __future__ import annotations

import json
import logging
import re
import statistics
import threading
import time
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout, Draden as ThreadPoolExecutor, achtergrond_fn
from .context import Ctx, api

log = logging.getLogger('m365beheer')
_JOBS: dict = {}          # (van, tot) -> {bezig, data, fout, eind}
_LOCK = threading.Lock()
VERS = 900                # 15 minuten hergebruiken (Vernieuwen haalt opnieuw op)
MAANDEN = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']
TV = ['id', 'ticketNumber', 'title', 'companyID', 'createDate', 'completedDate', 'status', 'queueID', 'assignedResourceID',
      'completedByResourceID', 'firstResponseDateTime', 'serviceLevelAgreementHasBeenMet', 'dueDateTime', 'priority', 'contractID']


# ---------------------------------------------------------------- instellingen
def instellingen(vers: bool = False) -> dict:
    from .h_backup import GEDEELD
    try:
        w = GEDEELD.lees_raw('management-instellingen', 0 if vers else 300)
        d = json.loads(w) if w else {}
    except (ValueError, ApiFout):
        d = {}
    return {'kostUur': d.get('kostUur'), 'kostPer': d.get('kostPer') or {}, 'normPer': d.get('normPer') or {}, 'doelFact': d.get('doelFact') or 70}


@api('mg.instellingen')
def mg_instellingen(c: Ctx, b: dict) -> dict:
    return instellingen()


@api('mg.instellingen.set')
def mg_instellingen_set(c: Ctx, b: dict) -> dict:
    from .h_afwijkingen import muteer
    getal = lambda v: None if v in (None, '') else round(float(str(v).replace(',', '.')), 2)  # noqa: E731

    def doe(oud: dict) -> dict:   # wat het scherm niet meestuurt blijft staan
        nieuw = {'kostUur': getal(b['kostUur'] if 'kostUur' in b else oud.get('kostUur')),
                 'kostPer': {str(k): getal(v) for k, v in (b.get('kostPer', oud.get('kostPer')) or {}).items() if getal(v) is not None},
                 'normPer': {str(k): getal(v) for k, v in (b.get('normPer', oud.get('normPer')) or {}).items() if getal(v) is not None},
                 'doelFact': getal(b.get('doelFact', oud.get('doelFact'))) or 70}
        oud.clear()
        oud.update(nieuw)
        return nieuw
    try:
        nieuw = muteer('management-instellingen', doe)
    except ValueError:
        raise ApiFout('Vul bedragen en uren als getal in.') from None
    with _LOCK:
        _JOBS.clear()   # opnieuw rekenen met de nieuwe kostprijzen
    c.L('Management-instellingen (kostprijzen, contracturen) bijgewerkt.')
    return nieuw


# ---------------------------------------------------------------- hulpjes
def _t(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _d(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _med(l):
    l = [x for x in l if x is not None]
    return round(statistics.median(l), 1) if l else None


def _pct(a, b):
    return round(a * 100 / b, 1) if b else None


def _nl(x, dec: int = 0) -> str:
    return f'{x:,.{dec}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _groei(nu, toen):
    return round((nu - toen) * 100 / abs(toen), 1) if toen else None


def periode(b: dict) -> tuple[date, date]:
    """[van, tot) als datums; {from, to} JJJJ-MM-DD (tot en met), anders {days}."""
    vandaag = date.today()
    if b.get('from'):
        try:
            van = date.fromisoformat(str(b['from'])[:10])
            tot = date.fromisoformat(str(b.get('to') or vandaag.isoformat())[:10]) + timedelta(days=1)
        except ValueError:
            raise ApiFout('Kies een geldige periode (van en tot).')
        if tot <= van:
            raise ApiFout('De einddatum ligt voor de begindatum.')
        if (tot - van).days > 400:
            raise ApiFout('Kies een periode van hooguit 13 maanden.')
        return van, tot
    dagen = max(7, min(400, int(b.get('days') or 30)))
    return vandaag - timedelta(days=dagen - 1), vandaag + timedelta(days=1)


def _maanden(van: date, tot: date) -> list[tuple[int, int]]:
    uit, d = [], date(van.year, van.month, 1)
    while d < tot:
        uit.append((d.year, d.month))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return uit


def _maand_grenzen(j: int, m: int) -> tuple[date, date]:
    return date(j, m, 1), date(j + (m == 12), m % 12 + 1, 1)


def _werkdagen(van: date, tot: date) -> int:
    tot = min(tot, date.today() + timedelta(days=1))
    n, d = 0, van
    while d < tot:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def _soort_contract(label: str) -> str:
    l = (label or '').lower()
    if re.search(r'recurring|service|abonnement', l):
        return 'terugkerend'
    if re.search(r'time|material|regie', l):
        return 'tm'
    if re.search(r'fixed|vaste', l):
        return 'vast'
    if re.search(r'block|blok|retainer', l):
        return 'blok'
    if re.search(r'per ticket|incident', l):
        return 'ticket'
    return 'overig'


SOORT_NL = {'terugkerend': 'Full Service / terugkerend', 'tm': 'Time & Materials', 'vast': 'Vaste prijs', 'blok': 'Blokuren',
            'ticket': 'Per ticket', 'overig': 'Overig', 'geen': 'Geen contract'}


# ---------------------------------------------------------------- ophalen (Autotask, alleen lezen)
def ophalen(van0: date, tot: date) -> dict:
    from . import h_autotask as A
    from .h_management import _in, alle_bedrijven
    from .h_sdniveau import _norm_mail, inrichting
    at = A._at()
    inst = A._instellingen()
    iso = lambda d: datetime.combine(d, datetime.min.time()).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')  # noqa: E731
    per = lambda veld: [{'op': 'gte', 'field': veld, 'value': iso(van0)}, {'op': 'lt', 'field': veld, 'value': iso(tot)}]  # noqa: E731
    klaar = A._klaar(at, 'Tickets')

    def veilig(fn, *a, standaard=None):
        try:
            return fn(*a)
        except ApiFout as e:
            log.info('Management cijfers: %s niet opgehaald: %s', a[0] if a else fn, str(e)[:160])
            return standaard
    q = at.query
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_tijd = ex.submit(q, 'TimeEntries', per('dateWorked'), ['id', 'resourceID', 'hoursWorked', 'hoursToBill', 'isNonBillable', 'ticketID', 'taskID',
                                                                   'roleID', 'contractID', 'dateWorked'], 40000, 40000)
        f_nieuw = ex.submit(q, 'Tickets', per('createDate'), TV, 15000, 15000)
        f_af = ex.submit(q, 'Tickets', per('completedDate'), TV, 15000, 15000)
        f_open = ex.submit(q, 'Tickets', [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], TV, 5000, 5000)
        f_tch = ex.submit(veilig, q, 'TicketCharges', per('datePurchased'), ['id', 'ticketID', 'name', 'productID', 'unitQuantity', 'unitPrice', 'unitCost', 'isBillableToCompany', 'datePurchased'], 10000, 10000, standaard=[])
        f_pch = ex.submit(veilig, q, 'ProjectCharges', per('datePurchased'), ['id', 'projectID', 'name', 'productID', 'unitQuantity', 'unitPrice', 'unitCost', 'isBillableToCompany', 'datePurchased'], 10000, 10000, standaard=[])
        f_mp = ex.submit(veilig, q, 'ContractMilestones', per('dateDue'), ['id', 'contractID', 'amount', 'dateDue', 'status', 'title'], 5000, 5000, standaard=[])
        f_con = ex.submit(veilig, q, 'Contracts', [{'op': 'gte', 'field': 'endDate', 'value': iso(van0)}],
                          ['id', 'companyID', 'contractName', 'contractType', 'status', 'startDate', 'endDate', 'isDefaultContract'], 10000, 10000, standaard=[])
        f_su = ex.submit(veilig, q, 'ContractServiceUnits', [{'op': 'gte', 'field': 'endDate', 'value': iso(van0)}], None, 40000, 40000, standaard=[])
        f_bu = ex.submit(veilig, q, 'ContractServiceBundleUnits', [{'op': 'gte', 'field': 'endDate', 'value': iso(van0)}], None, 20000, 20000, standaard=[])
        f_bi = ex.submit(veilig, q, 'BillingItems', per('itemDate'), ['id', 'companyID', 'itemDate', 'totalAmount', 'extendedPrice', 'ourCost', 'invoiceID', 'timeEntryID'],
                         40000, 40000, standaard=None)
        f_blk = ex.submit(veilig, q, 'ContractBlocks', per('datePurchased'), ['id', 'contractID', 'hours', 'hourlyRate', 'datePurchased', 'startDate', 'endDate'],
                          5000, 5000, standaard=[])
        f_taf = ex.submit(veilig, q, 'Tasks', per('completedDateTime'), ['id', 'projectID', 'assignedResourceID', 'completedDateTime', 'title'], 5000, 5000, standaard=[])
        tijd, nieuw, af, open_ = f_tijd.result(), f_nieuw.result(), f_af.result(), f_open.result()
        tch, pch, mp, con, su, bu, bi, taf, blk = (f.result() for f in (f_tch, f_pch, f_mp, f_con, f_su, f_bu, f_bi, f_taf, f_blk))
    tickets = {t['id']: t for t in nieuw + af + open_}
    los = _in(at, 'Tickets', {x.get('ticketID') for x in tijd + tch if x.get('ticketID') and x.get('ticketID') not in tickets}, ['id', 'companyID', 'contractID'])
    tickets.update({t['id']: t for t in los})
    taken = {t['id']: t for t in _in(at, 'Tasks', {x.get('taskID') for x in tijd if x.get('taskID')}, ['id', 'projectID', 'title'])}
    pids = {t.get('projectID') for t in taken.values()} | {x.get('projectID') for x in pch + taf}
    projecten = {p['id']: p for p in _in(at, 'Projects', pids, ['id', 'companyID', 'projectName'])}
    kontrakt = {k['id']: k for k in con}
    extra = {x.get('contractID') for x in tijd + mp + su + bu + blk} - set(kontrakt) - {None}
    kontrakt.update({k['id']: k for k in _in(at, 'Contracts', extra, ['id', 'companyID', 'contractName', 'contractType', 'status', 'startDate', 'endDate', 'isDefaultContract'])})
    # kansen
    from .h_sales import statussen
    st = veilig(statussen, at, standaard={}) or {}
    kv = ['id', 'title', 'companyID', 'ownerResourceID', 'amount', 'probability', 'status', 'closedDate', 'createDate', 'cost', 'stage', 'source', 'rating',
          'projectedCloseDate']
    kansen = []
    if st.get('active') is not None:
        kansen += [{**k, 'kind': 'open'} for k in veilig(q, 'Opportunities', [{'op': 'eq', 'field': 'status', 'value': st['active']}], kv, 2000, standaard=[]) or []]
    dicht = sorted(set(st.get('wonAll') or []) | set(st.get('lost') or []))
    if dicht:
        for k in veilig(q, 'Opportunities', [{'op': 'in', 'field': 'status', 'value': dicht}, *per('closedDate')], kv, 3000, standaard=[]) or []:
            kansen.append({**k, 'kind': 'won' if int(k.get('status') or 0) in set(st.get('wonAll') or []) else 'lost'})
    # v2.121.11 sales: ook kansen die in de periode zijn aangemaakt (instroom), wat hun stand nu ook is
    bekend = {k['id'] for k in kansen}
    for k in veilig(q, 'Opportunities', per('createDate'), kv, 3000, standaard=[]) or []:
        if k['id'] not in bekend:
            s_ = int(k.get('status') or 0)
            kansen.append({**k, 'kind': 'won' if s_ in set(st.get('wonAll') or []) else 'lost' if s_ in set(st.get('lost') or []) else
                           'open' if s_ == st.get('active') else 'anders'})
    # namen
    cids = ({t.get('companyID') for t in tickets.values()} | {p.get('companyID') for p in projecten.values()} | {k.get('companyID') for k in kontrakt.values()}
            | {k.get('companyID') for k in kansen} | {x.get('companyID') for x in bi or []})
    bedrijven = {b['id']: b for b in _in(at, 'Companies', cids, ['id', 'companyName', 'createDate', 'ownerResourceID'])}
    namen = alle_bedrijven(at) if not bedrijven else {}
    for k, v in namen.items():
        bedrijven.setdefault(k, {'id': k, 'companyName': v})
    echte = veilig(A.echte_resources, at, standaard=[]) or []
    rids = {x.get('resourceID') for x in tijd} | {t.get(v) for t in tickets.values() for v in ('assignedResourceID', 'completedByResourceID')} | {m['id'] for m in echte} \
        | {k.get('ownerResourceID') for k in kansen} | {b.get('ownerResourceID') for b in bedrijven.values()}
    res = {}
    for x in _in(at, 'Resources', rids, ['id', 'firstName', 'lastName', 'email']):
        res[x['id']] = {'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() or f"#{x['id']}", 'email': (x.get('email') or '').lower(),
                        'norm': _norm_mail(x.get('email'))}
    rollen = {}
    try:
        rollen = {r['id']: _f(r.get('hourlyRate')) for r in _in(at, 'Roles', {x.get('roleID') for x in tijd}, ['id', 'hourlyRate'])}
    except ApiFout as e:
        log.info('Management cijfers: rollen: %s', e)
    pl = at.picklists('Contracts')
    i = inrichting()
    extra_ = veilig(_extra, at, {'charges': tch + pch, 'eenheden': su + bu, 'kansen': kansen}, standaard={}) or {}
    return {'tijd': tijd, 'tickets': tickets, 'open': [t['id'] for t in open_], 'taken': taken, 'projecten': projecten, 'takenAf': taf,
            'charges': [{**x, 'kind': 'ticket'} for x in tch] + [{**x, 'kind': 'project'} for x in pch], 'mijlpalen': mp, 'blokken': blk,
            'contracten': kontrakt, 'eenheden': su + bu, 'billing': bi, 'kansen': kansen, 'bedrijven': bedrijven, 'res': res,
            'echte': [m['id'] for m in echte], 'rollen': rollen,
            'contractsoort': {str(p['value']): p.get('label') or '' for p in pl.get('contractType', [])},
            'i': {k: i.get(k) for k in ('tariefL1', 'tariefL2', 'l1', 'l2', 'l1Leads')}, 'intern': int(inst.get('internCompanyID') or 0),
            'web': getattr(at, 'web', ''), **extra_}


def _extra(at, r: dict) -> dict:
    """v2.121.11: namen en leveranciers van producten en diensten, keuzelijsten van kansen en de stand per kans (offertes),
    voor de financiele stromen en de salesrapportage. Elk onderdeel los: een fout laat de rest staan."""
    from .h_management import _in
    uit: dict = {'producten': {}, 'diensten': {}, 'bundels': {}, 'leveranciers': {}, 'kanslabels': {}, 'kansstand': {}}

    def stil(naam, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            log.info('Management cijfers (%s): %s', naam, str(e)[:160])
    pids = {x.get('productID') for x in r['charges'] if x.get('productID')}
    vids: set = set()

    def producten():
        for p in _in(at, 'Products', pids, ['id', 'name', 'manufacturerName', 'unitCost', 'unitPrice']):
            uit['producten'][p['id']] = {'name': p.get('name') or '', 'brand': p.get('manufacturerName') or ''}
        for pv in at.query('ProductVendors', [{'op': 'in', 'field': 'productID', 'value': sorted(pids)[:500]}], ['productID', 'vendorID', 'isDefault'], 3000) if pids else []:
            if pv.get('vendorID') and (pv.get('isDefault') or 'vendor' not in uit['producten'].get(pv['productID'], {})):
                uit['producten'].setdefault(pv['productID'], {})['vendor'] = pv['vendorID']
                vids.add(pv['vendorID'])

    def diensten():
        sids = {u.get('serviceID') for u in r['eenheden'] if u.get('serviceID')}
        for d in _in(at, 'Services', sids, ['id', 'name', 'vendorCompanyID', 'unitCost', 'unitPrice']):
            uit['diensten'][d['id']] = {'name': d.get('name') or '', 'vendor': d.get('vendorCompanyID')}
            if d.get('vendorCompanyID'):
                vids.add(d['vendorCompanyID'])
        bids = {u.get('serviceBundleID') for u in r['eenheden'] if u.get('serviceBundleID')}
        for d in _in(at, 'ServiceBundles', bids, ['id', 'name']):
            uit['bundels'][d['id']] = {'name': d.get('name') or ''}
        vids.update(u.get('vendorCompanyID') for u in r['eenheden'] if u.get('vendorCompanyID'))

    def labels():
        pl = at.picklists('Opportunities')
        uit['kanslabels'] = {veld: {str(p['value']): p.get('label') or '' for p in pl.get(veld, [])} for veld in ('stage', 'source', 'rating')}

    def stand_kansen():
        from .h_kansstand import stand
        ks = [{'id': k['id'], 'companyId': k.get('companyID'), 'final': k['kind'] != 'open'} for k in r['kansen'] if k.get('id')]
        uit['kansstand'] = {kid: {'next': (v.get('next') or {}).get('text') or '', 'wait': (v.get('next') or {}).get('wait') or '',
                                  'offer': next((x['label'] for x in v.get('items') or [] if x.get('doc') == 'offerte' or x.get('kind') == 'offerte'), '')}
                            for kid, v in stand(ks).items()}
    for naam, fn in (('producten', producten), ('diensten', diensten), ('kanslabels', labels), ('stand per kans', stand_kansen)):
        stil(naam, fn)

    def namen():
        for b in _in(at, 'Companies', vids - {None}, ['id', 'companyName']):
            uit['leveranciers'][b['id']] = b.get('companyName') or ''
    stil('leveranciers', namen)
    return uit


# ---------------------------------------------------------------- berekenen (geen Autotask hier)
def _periode_cijfers(r: dict, van: date, tot: date, inst: dict) -> dict:
    """Alle cijfers over [van, tot)."""
    i, intern = r['i'], r['intern']
    L1, L2 = set(i.get('l1') or []) | set(i.get('l1Leads') or []), set(i.get('l2') or [])
    t1, t2 = _f(i.get('tariefL1')) or 75.0, _f(i.get('tariefL2')) or 127.5
    in_p = lambda v: (dd := _d(v)) is not None and van <= dd < tot  # noqa: E731
    soort_k = {kid: _soort_contract(r['contractsoort'].get(str(k.get('contractType')), '')) for kid, k in r['contracten'].items()}
    kost_alg = _f(inst.get('kostUur'))
    kost = lambda rid: _f(inst['kostPer'].get(str(rid))) or kost_alg  # noqa: E731

    def niveau(rid):
        return 'L1' if rid in L1 else 'L2' if rid in L2 else ''

    def tarief(x):
        n = niveau(x.get('resourceID'))
        return t1 if n == 'L1' else t2 if n == 'L2' else (r['rollen'].get(x.get('roleID')) or t1)

    def bedrijf_tijd(x):
        if x.get('ticketID'):
            return (r['tickets'].get(x['ticketID']) or {}).get('companyID')
        p = r['projecten'].get((r['taken'].get(x.get('taskID')) or {}).get('projectID'))
        return p.get('companyID') if p else None

    geboekt_te = {b.get('timeEntryID') for b in (r['billing'] or []) if b.get('timeEntryID')}
    K: dict = {}   # per klant
    M: dict = {}   # per medewerker
    maanden = _maanden(van, tot)
    mkey = lambda d: f'{d.year}-{d.month:02d}'  # noqa: E731
    PM = {f'{j}-{m:02d}': {'hours': 0.0, 'revUren': 0.0, 'revProd': 0.0, 'revRec': 0.0, 'revVast': 0.0, 'costProd': 0.0, 'costRec': 0.0, 'staff': 0.0} for j, m in maanden}

    def klant(cid):
        b = r['bedrijven'].get(cid) or {}
        return K.setdefault(cid, {'id': cid, 'name': b.get('companyName') or f'Bedrijf {cid}', 'since': str(b.get('createDate') or '')[:10],
                                  'owner': (r['res'].get(b.get('ownerResourceID')) or {}).get('name', ''), 'revUren': 0.0, 'revProd': 0.0, 'revRec': 0.0,
                                  'revVast': 0.0, 'costProd': 0.0, 'costRec': 0.0, 'costLabor': 0.0, 'hours': 0.0, 'hoursBill': 0.0, 'hoursContract': 0.0,
                                  'hoursNonBill': 0.0, 'valueContract': 0.0, 'unbilled': 0.0, 'created': 0, 'completed': 0, 'open': 0, 'lead': [],
                                  'kinds': set(), 'mrr': 0.0, 'pipeline': 0.0, 'pipelineW': 0.0, 'won': 0.0, 'employees': {}})

    def mw(rid):
        x = r['res'].get(rid) or {}
        return M.setdefault(rid, {'id': rid, 'name': x.get('name') or f'#{rid}', 'level': niveau(rid), 'hours': 0.0, 'bill': 0.0, 'contract': 0.0, 'nonbill': 0.0,
                                  'internal': 0.0, 'project': 0.0, 'ticket': 0.0, 'rev': 0.0, 'valueContract': 0.0, 'resolved': 0, 'lead': [], 'first': [],
                                  'sla': [], 'customers': {}, 'tasksDone': 0, 'openNow': 0, 'overdueNow': 0, 'won': 0.0, 'wonN': 0, 'weeks': {}})

    # ---- tijd
    for x in r['tijd']:
        if not in_p(x.get('dateWorked')):
            continue
        rid, h = x.get('resourceID'), _f(x.get('hoursWorked'))
        cid = bedrijf_tijd(x)
        m = mw(rid)
        m['hours'] += h
        dd = _d(x.get('dateWorked'))
        wk = f'{dd.isocalendar()[0]}-W{dd.isocalendar()[1]:02d}'
        m['weeks'][wk] = m['weeks'].get(wk, 0) + h
        PM[mkey(dd)]['hours'] += h
        m['ticket' if x.get('ticketID') else 'project' if x.get('taskID') else 'internal'] += 0 if not (x.get('ticketID') or x.get('taskID')) else h
        if cid is None or cid == intern:
            m['internal'] += h
            continue
        k = klant(cid)
        k['hours'] += h
        k['costLabor'] += h * kost(rid)
        k['employees'][m['name']] = k['employees'].get(m['name'], 0) + h
        m['customers'][k['name']] = m['customers'].get(k['name'], 0) + h
        ks = soort_k.get(x.get('contractID')) or 'geen'
        bill = _f(x.get('hoursToBill')) if x.get('hoursToBill') is not None else h
        if x.get('isNonBillable'):
            k['hoursNonBill'] += h
            m['nonbill'] += h
        elif ks in ('terugkerend', 'vast', 'blok'):
            k['hoursContract'] += h
            k['valueContract'] += h * tarief(x)
            m['contract'] += h
            m['valueContract'] += h * tarief(x)
        else:
            w = bill * tarief(x)
            k['hoursBill'] += bill
            k['revUren'] += w
            m['bill'] += bill
            m['rev'] += w
            PM[mkey(dd)]['revUren'] += w
            if r['billing'] is not None and x.get('id') not in geboekt_te:
                k['unbilled'] += w
        if x.get('contractID'):
            k['kinds'].add(ks)

    # ---- producten en mijlpalen
    for x in r['charges']:
        if not in_p(x.get('datePurchased')) or x.get('isBillableToCompany') is False:
            continue
        cid = (r['tickets'].get(x.get('ticketID')) or {}).get('companyID') if x['kind'] == 'ticket' else (r['projecten'].get(x.get('projectID')) or {}).get('companyID')
        if cid is None or cid == intern:
            continue
        n = _f(x.get('unitQuantity')) or 1
        k = klant(cid)
        k['revProd'] += n * _f(x.get('unitPrice'))
        k['costProd'] += n * _f(x.get('unitCost'))
        mm = PM[mkey(_d(x.get('datePurchased')))]
        mm['revProd'] += n * _f(x.get('unitPrice'))
        mm['costProd'] += n * _f(x.get('unitCost'))
    for x in r['mijlpalen']:
        if not in_p(x.get('dateDue')):
            continue
        cid = (r['contracten'].get(x.get('contractID')) or {}).get('companyID')
        if cid is None or cid == intern:
            continue
        klant(cid)['revVast'] += _f(x.get('amount'))
        PM[mkey(_d(x.get('dateDue')))]['revVast'] += _f(x.get('amount'))
        klant(cid)['kinds'].add('vast')

    for x in r.get('blokken') or []:   # blokuren: ingekochte uren x uurtarief, op de aankoopdatum
        if not in_p(x.get('datePurchased')):
            continue
        cid = (r['contracten'].get(x.get('contractID')) or {}).get('companyID')
        if cid is None or cid == intern:
            continue
        w = _f(x.get('hours')) * _f(x.get('hourlyRate'))
        klant(cid)['revVast'] += w
        klant(cid)['kinds'].add('blok')
        PM[mkey(_d(x.get('datePurchased')))]['revVast'] += w

    # ---- terugkerend (contracteenheden, naar rato per maand)
    vandaag = date.today()
    for u in r['eenheden']:
        kd = r['contracten'].get(u.get('contractID')) or {}
        cid = kd.get('companyID')
        if cid is None or cid == intern:
            continue
        s, e = _d(u.get('startDate')) or date(2000, 1, 1), (_d(u.get('endDate')) or date(2999, 1, 1)) + timedelta(days=1)
        n = _f(u.get('units'))
        prijs, kostp = n * _f(u.get('price')), n * _f(u.get('cost'))
        k = None
        for j, m_ in maanden:
            a, b_ = _maand_grenzen(j, m_)
            lo, hi = max(a, van, s), min(b_, tot, e)
            if hi <= lo:
                continue
            deel = (hi - lo).days / (b_ - a).days
            k = k or klant(cid)
            k['revRec'] += prijs * deel
            k['costRec'] += kostp * deel
            PM[f'{j}-{m_:02d}']['revRec'] += prijs * deel
            PM[f'{j}-{m_:02d}']['costRec'] += kostp * deel
        if s <= vandaag < e:   # MRR = de stand van vandaag
            klant(cid)['mrr'] += prijs
        if k:
            k['kinds'].add(soort_k.get(u.get('contractID')) or 'terugkerend')

    # ---- tickets
    for t in r['tickets'].values():
        cid = t.get('companyID')
        intern_t = cid is None or cid == intern
        door = t.get('completedByResourceID') or t.get('assignedResourceID')
        if in_p(t.get('createDate')) and not intern_t:
            klant(cid)['created'] += 1
        if in_p(t.get('completedDate')):
            lt = (_t(t.get('completedDate')) - _t(t.get('createDate'))).total_seconds() / 3600 if _t(t.get('createDate')) else None
            fr = (_t(t.get('firstResponseDateTime')) - _t(t.get('createDate'))).total_seconds() / 3600 if _t(t.get('firstResponseDateTime')) and _t(t.get('createDate')) else None
            if not intern_t:
                k = klant(cid)
                k['completed'] += 1
                if lt is not None and lt >= 0:
                    k['lead'].append(lt)
            if door:
                m = mw(door)
                m['resolved'] += 1
                if lt is not None and lt >= 0:
                    m['lead'].append(lt)
                if fr is not None and fr >= 0:
                    m['first'].append(fr)
                if t.get('serviceLevelAgreementHasBeenMet') is not None:
                    m['sla'].append(bool(t['serviceLevelAgreementHasBeenMet']))
    nu = datetime.now(timezone.utc)
    for tid in r['open']:
        t = r['tickets'].get(tid) or {}
        if t.get('companyID') is not None and t.get('companyID') != intern:
            klant(t['companyID'])['open'] += 1
        if t.get('assignedResourceID'):
            m = mw(t['assignedResourceID'])
            m['openNow'] += 1
            if (_t(t.get('dueDateTime')) or nu) < nu:
                m['overdueNow'] += 1
    for x in r['takenAf']:
        if in_p(x.get('completedDateTime')) and x.get('assignedResourceID'):
            mw(x['assignedResourceID'])['tasksDone'] += 1

    # ---- kansen
    won = [k for k in r['kansen'] if k['kind'] == 'won' and in_p(k.get('closedDate'))]
    lost = [k for k in r['kansen'] if k['kind'] == 'lost' and in_p(k.get('closedDate'))]
    open_k = [k for k in r['kansen'] if k['kind'] == 'open']
    for k in open_k:
        if k.get('companyID') is not None:
            kk = klant(k['companyID'])
            kk['pipeline'] += _f(k.get('amount'))
            kk['pipelineW'] += _f(k.get('amount')) * _f(k.get('probability')) / 100
    for k in won:
        if k.get('companyID') is not None:
            klant(k['companyID'])['won'] += _f(k.get('amount'))
        if k.get('ownerResourceID'):
            m = mw(k['ownerResourceID'])
            m['won'] += _f(k.get('amount'))
            m['wonN'] += 1

    # ---- medewerkers afronden
    werkdagen = _werkdagen(van, tot)
    echte = set(r['echte'])
    medewerkers = []
    for rid, m in M.items():
        if echte and rid not in echte:
            continue
        norm = _f(inst['normPer'].get(str(rid))) or (r['res'].get(rid) or {}).get('norm') or 40.0
        beschikbaar = werkdagen * norm / 5
        klanturen = m['bill'] + m['contract'] + m['nonbill']
        waarde = m['rev'] + m['valueContract']
        kosten = beschikbaar * kost(rid)
        top = sorted(m['customers'].items(), key=lambda x: -x[1])[:3]
        medewerkers.append({
            'id': rid, 'name': m['name'], 'level': m['level'] or '-', 'norm': norm, 'available': round(beschikbaar, 1), 'hours': round(m['hours'], 1),
            'billable': round(m['bill'], 1), 'contract': round(m['contract'], 1), 'nonBillable': round(m['nonbill'], 1), 'internal': round(m['internal'], 1),
            'project': round(m['project'], 1), 'ticket': round(m['ticket'], 1),
            'occupancy': _pct(m['hours'], beschikbaar), 'billablePct': _pct(m['bill'], m['hours']), 'customerPct': _pct(klanturen, m['hours']),
            'productivity': _pct(klanturen, beschikbaar),
            'revenue': round(m['rev']), 'valueContract': round(m['valueContract']), 'value': round(waarde), 'cost': round(kosten),
            'added': round(waarde - kosten) if kosten else None, 'valuePerHour': round(waarde / m['hours'], 2) if m['hours'] else None,
            'roi': _pct(waarde, kosten),
            'resolved': m['resolved'], 'leadMedian': _med(m['lead']), 'firstMedian': _med(m['first']),
            'slaPct': _pct(sum(m['sla']), len(m['sla'])), 'customers': len(m['customers']), 'topCustomers': [{'name': n, 'hours': round(h, 1)} for n, h in top],
            'hoursPerTicket': round(m['ticket'] / m['resolved'], 2) if m['resolved'] else None, 'openNow': m['openNow'], 'overdueNow': m['overdueNow'],
            'tasksDone': m['tasksDone'], 'won': round(m['won']), 'wonN': m['wonN'],
            'weeks': [{'week': w, 'hours': round(h, 1)} for w, h in sorted(m['weeks'].items())][-60:]})
    medewerkers.sort(key=lambda x: -(x['value'] or 0))

    # ---- klanten afronden
    klanten = []
    for cid, k in K.items():
        omzet = k['revUren'] + k['revProd'] + k['revRec'] + k['revVast']
        inkoop = k['costProd'] + k['costRec']
        bruto = omzet - inkoop
        dekking = bruto - k['costLabor']
        soorten = sorted(k['kinds'] - {'geen'}) or ['geen']
        hoofd = next((s for s in ('terugkerend', 'blok', 'vast', 'tm', 'ticket', 'overig') if s in soorten), 'geen')
        klanten.append({
            'id': cid, 'name': k['name'], 'since': k['since'], 'owner': k['owner'], 'contract': SOORT_NL[hoofd], 'contractKind': hoofd,
            'revenue': round(omzet), 'revHours': round(k['revUren']), 'revProducts': round(k['revProd']), 'revRecurring': round(k['revRec']), 'revFixed': round(k['revVast']),
            'purchase': round(inkoop), 'gross': round(bruto), 'grossPct': _pct(bruto, omzet), 'laborCost': round(k['costLabor']),
            'margin': round(dekking) if kost_alg or inst['kostPer'] else None, 'marginPct': _pct(dekking, omzet) if kost_alg or inst['kostPer'] else None,
            'hours': round(k['hours'], 1), 'hoursBillable': round(k['hoursBill'], 1), 'hoursContract': round(k['hoursContract'], 1), 'hoursNonBillable': round(k['hoursNonBill'], 1),
            'valueContract': round(k['valueContract']), 'revPerHour': round(omzet / k['hours'], 2) if k['hours'] else None, 'unbilled': round(k['unbilled']),
            'mrr': round(k['mrr'], 2), 'arr': round(k['mrr'] * 12), 'created': k['created'], 'completed': k['completed'], 'open': k['open'],
            'leadMedian': _med(k['lead']), 'pipeline': round(k['pipeline']), 'pipelineWeighted': round(k['pipelineW']), 'won': round(k['won']),
            'employees': [{'name': n, 'hours': round(h, 1)} for n, h in sorted(k['employees'].items(), key=lambda x: -x[1])[:4]]})
    klanten = [k for k in klanten if k['revenue'] or k['hours'] or k['created'] or k['open'] or k['mrr'] or k['pipeline']]
    klanten.sort(key=lambda x: -x['revenue'])
    totaal = sum(k['revenue'] for k in klanten) or 0
    cum = 0
    for k in klanten:
        cum += k['revenue']
        k['share'] = _pct(k['revenue'], totaal)
        k['abc'] = 'A' if totaal and cum - k['revenue'] < totaal * 0.8 else 'B' if totaal and cum - k['revenue'] < totaal * 0.95 else 'C'

    # ---- financieel
    som = lambda veld: sum(k[veld] or 0 for k in klanten)  # noqa: E731
    personeel = sum(m['cost'] for m in medewerkers)
    for j, m_ in maanden:
        a, b_ = _maand_grenzen(j, m_)
        wd = _werkdagen(max(a, van), min(b_, tot))
        PM[f'{j}-{m_:02d}']['staff'] = sum((wd * x['norm'] / 5) * kost(x['id']) for x in medewerkers)
    maandlijst = []
    for j, m_ in maanden:
        x = PM[f'{j}-{m_:02d}']
        omz = x['revUren'] + x['revProd'] + x['revRec'] + x['revVast']
        maandlijst.append({'key': f'{j}-{m_:02d}', 'label': f'{MAANDEN[m_ - 1]} {str(j)[2:]}', 'revenue': round(omz), 'revHours': round(x['revUren']),
                           'revProducts': round(x['revProd']), 'revRecurring': round(x['revRec']), 'revFixed': round(x['revVast']),
                           'purchase': round(x['costProd'] + x['costRec']), 'staff': round(x['staff']), 'hours': round(x['hours'], 1),
                           'result': round(omz - x['costProd'] - x['costRec'] - x['staff']) if personeel else None})
    per_soort: dict = {}
    for k in klanten:
        per_soort[k['contract']] = per_soort.get(k['contract'], 0) + k['revenue']
    uren_tot = sum(m['hours'] for m in medewerkers)
    bill_tot = sum(m['billable'] for m in medewerkers)
    geboekt = [b for b in (r['billing'] or []) if in_p(b.get('itemDate'))]
    bedrag = lambda b: _f(b.get('totalAmount')) or _f(b.get('extendedPrice'))  # noqa: E731
    omzet_tot = som('revenue')
    inkoop_tot = som('purchase')
    fin = {
        'revenue': omzet_tot, 'revHours': som('revHours'), 'revProducts': som('revProducts'), 'revRecurring': som('revRecurring'), 'revFixed': som('revFixed'),
        'purchase': inkoop_tot, 'gross': omzet_tot - inkoop_tot, 'grossPct': _pct(omzet_tot - inkoop_tot, omzet_tot), 'staff': round(personeel) if personeel else None,
        'result': round(omzet_tot - inkoop_tot - personeel) if personeel else None, 'resultPct': _pct(omzet_tot - inkoop_tot - personeel, omzet_tot) if personeel else None,
        'mrr': round(som('mrr')), 'arr': round(som('mrr') * 12), 'contractCustomers': sum(1 for k in klanten if k['mrr']),
        'hours': round(uren_tot, 1), 'billableHours': round(bill_tot, 1), 'effectiveRate': round(som('revHours') / bill_tot, 2) if bill_tot else None,
        'unbilled': som('unbilled') if r['billing'] is not None else None,
        'posted': round(sum(bedrag(b) for b in geboekt)) if r['billing'] is not None else None,
        'invoiced': round(sum(bedrag(b) for b in geboekt if b.get('invoiceID'))) if r['billing'] is not None else None,
        'pipeline': round(sum(_f(k.get('amount')) for k in open_k)), 'pipelineWeighted': round(sum(_f(k.get('amount')) * _f(k.get('probability')) / 100 for k in open_k)),
        'pipelineN': len(open_k), 'won': round(sum(_f(k.get('amount')) for k in won)), 'wonN': len(won), 'lostN': len(lost),
        'lost': round(sum(_f(k.get('amount')) for k in lost)), 'winRate': _pct(len(won), len(won) + len(lost)),
        'top5Share': _pct(sum(k['revenue'] for k in klanten[:5]), omzet_tot), 'customers': len([k for k in klanten if k['revenue']]),
        'months': maandlijst, 'byKind': sorted(({'label': l, 'revenue': v} for l, v in per_soort.items() if v), key=lambda x: -x['revenue']),
        'wonList': sorted(({'title': k.get('title') or '', 'company': (r['bedrijven'].get(k.get('companyID')) or {}).get('companyName', ''),
                            'amount': round(_f(k.get('amount'))), 'date': str(k.get('closedDate') or '')[:10],
                            'owner': (r['res'].get(k.get('ownerResourceID')) or {}).get('name', '')} for k in won), key=lambda x: -x['amount']),
        'openList': sorted(({'title': k.get('title') or '', 'company': (r['bedrijven'].get(k.get('companyID')) or {}).get('companyName', ''),
                             'amount': round(_f(k.get('amount'))), 'probability': _f(k.get('probability')),
                             'owner': (r['res'].get(k.get('ownerResourceID')) or {}).get('name', '')} for k in open_k), key=lambda x: -x['amount'])}
    from .h_mgstromen import sales, stromen
    try:
        fin['streams'] = stromen(r, van, tot, inst)
    except Exception as e:  # noqa: BLE001 - de rest van Management moet altijd komen
        log.exception('Management: financiele stromen')
        fin['streams'] = {'error': str(e)[:200]}
    try:
        fin['sales'] = sales(r, van, tot)
    except Exception as e:  # noqa: BLE001
        log.exception('Management: salesrapportage')
        fin['sales'] = {'error': str(e)[:200]}
    return {'financial': fin, 'employees': medewerkers, 'customers': klanten, 'workdays': werkdagen}


def _punten(nu: dict, toen: dict, inst: dict) -> list[dict]:
    """Aandachtspunten met de betrokken klanten/medewerkers erbij (klikbaar in de interface)."""
    p = []
    f, fo = nu['financial'], toen['financial']
    kl, mw = nu['customers'], nu['employees']
    if not inst.get('kostUur') and not inst.get('kostPer'):
        p.append({'level': 'info', 'area': 'Instellingen', 'tab': 'instellingen', 'text': 'Kostprijs per uur nog niet ingesteld: marges, resultaat en toegevoegde waarde per medewerker zijn daardoor niet te berekenen.', 'items': []})
    verlies = [k for k in kl if k['margin'] is not None and k['margin'] < 0 and k['hours'] >= 2]
    if verlies:
        p.append({'level': 'err', 'area': 'Klanten', 'tab': 'klanten', 'filter': 'verlies', 'text': f'{len(verlies)} klant(en) kosten meer dan ze opleveren in deze periode.',
                  'items': [{'label': k['name'], 'sub': f"dekking EUR {_nl(k['margin'])} · {_nl(k['hours'], 1)} uur · {k['contract']}", 'customer': k['id']} for k in sorted(verlies, key=lambda x: x['margin'])[:12]]})
    contract = [k for k in kl if k['revRecurring'] and k['laborCost'] > k['revRecurring'] * 0.8 and k['hoursContract'] >= 2]
    if contract and (inst.get('kostUur') or inst.get('kostPer')):
        p.append({'level': 'warn', 'area': 'Contracten', 'tab': 'klanten', 'filter': 'contract', 'text': f'{len(contract)} contractklant(en) waar de uren (bijna) de contractomzet opeten.',
                  'items': [{'label': k['name'], 'sub': f"{_nl(k['hoursContract'], 1)} uur binnen contract (kosten EUR {_nl(k['laborCost'])}) · contractomzet EUR {_nl(k['revRecurring'])}", 'customer': k['id']} for k in contract[:12]]})
    if f['unbilled']:
        nog = [k for k in kl if k['unbilled'] > 0]
        p.append({'level': 'warn', 'area': 'Financieel', 'tab': 'financieel', 'text': f"EUR {_nl(f['unbilled'])} aan facturabele uren is nog niet geboekt in Autotask (Approve & Post).",
                  'items': [{'label': k['name'], 'sub': f"EUR {_nl(k['unbilled'])}", 'customer': k['id']} for k in sorted(nog, key=lambda x: -x['unbilled'])[:12]]})
    if f['revenue'] and fo['revenue'] and f['revenue'] < fo['revenue'] * 0.9:
        p.append({'level': 'warn', 'area': 'Financieel', 'tab': 'financieel', 'text': f"Omzet {_nl(abs(_groei(f['revenue'], fo['revenue'])))}% lager dan de vorige periode.", 'items': []})
    if f['top5Share'] and f['top5Share'] >= 50:
        p.append({'level': 'info', 'area': 'Klanten', 'tab': 'klanten', 'text': f"De 5 grootste klanten zijn samen {_nl(f['top5Share'])}% van de omzet (afhankelijkheid).",
                  'items': [{'label': k['name'], 'sub': f"{_nl(k['share'] or 0, 1)}% van de omzet", 'customer': k['id']} for k in kl[:5]]})
    daal = [(k, next((x for x in toen['customers'] if x['id'] == k['id']), None)) for k in kl]
    daal = [(k, o) for k, o in daal if o and o['revenue'] >= 1000 and k['revenue'] < o['revenue'] * 0.7]
    if daal:
        p.append({'level': 'info', 'area': 'Klanten', 'tab': 'klanten', 'text': f'{len(daal)} klant(en) met duidelijk minder omzet dan de vorige periode.',
                  'items': [{'label': k['name'], 'sub': f"EUR {_nl(o['revenue'])} -> EUR {_nl(k['revenue'])}", 'customer': k['id']} for k, o in daal[:12]]})
    laag = [m for m in mw if m['productivity'] is not None and m['available'] >= 16 and m['productivity'] < inst['doelFact'] * 0.8]
    if laag:
        p.append({'level': 'warn', 'area': 'Medewerkers', 'tab': 'medewerkers', 'text': f"{len(laag)} medewerker(s) duidelijk onder de norm van {_nl(inst['doelFact'])}% klantgebonden uren.",
                  'items': [{'label': m['name'], 'sub': f"{_nl(m['productivity'], 1)}% klantgebonden · {_nl(m['hours'], 1)} van {_nl(m['available'], 1)} uur geregistreerd", 'employee': m['id']} for m in laag]})
    weinig = [m for m in mw if m['occupancy'] is not None and m['available'] >= 16 and m['occupancy'] < 85]
    if weinig:
        p.append({'level': 'info', 'area': 'Medewerkers', 'tab': 'medewerkers', 'text': f'{len(weinig)} medewerker(s) registreren minder dan 85% van hun contracturen.',
                  'items': [{'label': m['name'], 'sub': f"{_nl(m['hours'], 1)} van {_nl(m['available'], 1)} uur ({_nl(m['occupancy'], 1)}%)", 'employee': m['id']} for m in weinig]})
    laat = [m for m in mw if m['overdueNow']]
    if laat:
        p.append({'level': 'warn', 'area': 'Medewerkers', 'tab': 'medewerkers', 'text': f"{sum(m['overdueNow'] for m in laat)} open ticket(s) over de deadline, verdeeld over {len(laat)} medewerker(s).",
                  'items': [{'label': m['name'], 'sub': f"{m['overdueNow']} te laat · {m['openNow']} open", 'employee': m['id']} for m in sorted(laat, key=lambda x: -x['overdueNow'])]})
    return sorted(p, key=lambda x: {'err': 0, 'warn': 1, 'info': 2}[x['level']])


def bereken(r: dict, van: date, tot: date) -> dict:
    inst = instellingen()
    lengte = tot - van
    nu = _periode_cijfers(r, van, tot, inst)
    toen = _periode_cijfers(r, van - lengte, van, inst)
    vorig_k = {k['id']: k for k in toen['customers']}
    vorig_m = {m['id']: m for m in toen['employees']}
    for k in nu['customers']:
        o = vorig_k.get(k['id'])
        k['prevRevenue'] = o['revenue'] if o else 0
        k['growth'] = _groei(k['revenue'], o['revenue']) if o else None
    for m in nu['employees']:
        o = vorig_m.get(m['id'])
        m['prevHours'] = o['hours'] if o else None
        m['prevValue'] = o['value'] if o else None
    vf = toen['financial']
    nu['financial']['prev'] = {k: vf.get(k) for k in ('revenue', 'revHours', 'revProducts', 'revRecurring', 'revFixed', 'purchase', 'gross', 'result', 'hours',
                                                      'billableHours', 'won', 'wonN', 'effectiveRate', 'customers')}
    return {**nu, 'points': _punten(nu, toen, inst), 'settings': inst, 'from': van.isoformat(), 'to': (tot - timedelta(days=1)).isoformat(),
            'prevFrom': (van - lengte).isoformat(), 'prevTo': (van - timedelta(days=1)).isoformat(), 'at': datetime.now().strftime('%d-%m-%Y %H:%M'),
            'web': r.get('web', ''), 'billing': r['billing'] is not None}


# ---------------------------------------------------------------- achtergrondklus en API
def _start(van: date, tot: date) -> None:
    sleutel = (van.isoformat(), tot.isoformat())
    with _LOCK:
        job = _JOBS.setdefault(sleutel, {'bezig': False, 'data': None, 'fout': '', 'eind': 0.0})
        if job['bezig']:
            return
        job.update(bezig=True, fout='')

    def run():
        begin = time.time()
        try:
            data = bereken(ophalen(van - (tot - van), tot), van, tot)
            with _LOCK:
                job['data'] = data
        except Exception as e:  # noqa: BLE001
            log.exception('Management cijfers')
            with _LOCK:
                job['fout'] = str(e)[:300]
        finally:
            with _LOCK:
                job.update(bezig=False, eind=time.time())
            log.info('Management cijfers %s - %s: %.0f s', van, tot, time.time() - begin)
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='mg-cijfers').start()


def stand(van: date, tot: date, vers: bool = False) -> dict:
    from . import h_autotask as A
    try:
        if not A._sleutel():
            return {'configured': False}
    except Exception:  # noqa: BLE001
        return {'configured': False}
    sleutel = (van.isoformat(), tot.isoformat())
    with _LOCK:
        job = _JOBS.get(sleutel)
        nodig = not job or (not job['bezig'] and (vers or time.time() - job['eind'] > VERS))
    if nodig:
        _start(van, tot)
    with _LOCK:
        job = _JOBS.get(sleutel) or {'bezig': True, 'fout': '', 'data': None}   # net gewist door nieuwe instellingen: de volgende keer opnieuw
        return {'configured': True, 'busy': job['bezig'], 'error': job['fout'], 'data': job['data']}


@api('mg.cijfers')
def mg_cijfers(c: Ctx, b: dict) -> dict:
    van, tot = periode(b)
    return stand(van, tot, bool(b.get('fresh')))


@api('mg.cijfers.pdf')
def mg_cijfers_pdf(c: Ctx, b: dict) -> dict:
    """{from, to, part: alles|financieel|medewerkers|klanten}: managementrapport als PDF (Downloads)."""
    from pathlib import Path
    from .h_mgcijfers_pdf import maak
    from .h_rapport import _openen
    van, tot = periode(b)
    s, einde = stand(van, tot), time.monotonic() + 120
    while not s.get('data') and s.get('busy') and time.monotonic() < einde:   # nog aan het ophalen: even wachten in plaats van een fout
        time.sleep(0.5)
        s = stand(van, tot)
    if not s.get('data'):
        raise ApiFout('De cijfers ophalen duurt langer dan twee minuten. Wacht tot ze op het scherm staan en maak dan het rapport.' if s.get('busy') else (s.get('error') or 'Geen cijfers.'))
    deel = b.get('part') if b.get('part') in ('financieel', 'medewerkers', 'klanten') else 'alles'
    overzicht = None
    if deel == 'alles':
        try:
            from .h_management import verzamel
            overzicht = verzamel(c, max(7, min(365, (tot - van).days)))
        except Exception as e:  # noqa: BLE001
            log.info('Managementrapport: operationeel overzicht: %s', e)
    titel = {'alles': 'Managementrapport', 'financieel': 'Financieel rapport', 'medewerkers': 'Medewerkersrapport', 'klanten': 'Klantenrapport'}[deel]
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    naam = f"{titel.replace(' ', '-')}-Justdata-{van:%Y%m%d}-{(tot - timedelta(days=1)):%Y%m%d}"
    pad, n = map_ / f'{naam}.pdf', 2
    while pad.exists():
        pad = map_ / f'{naam}-{n}.pdf'
        n += 1
    door = (c.staat.beheerder or {}).get('name') or ''
    pad.write_bytes(maak(s['data'], deel, titel, door, overzicht, b.get('employees') or None, b.get('customers') or None))
    c.L(f'{titel} opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
