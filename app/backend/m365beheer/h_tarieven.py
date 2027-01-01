"""Uurtarieven in Autotask (v2.79, besluit Justdata 01-12-2026). Eén plek voor rollen, contracten en tijdregels.

Bij Justdata zijn de Autotask-rollen per persoon (rolnaam = naam van de medewerker; ook op gedeelde resources laat de rol zien wie
het werk deed). Regel: Level 2 (de L2-groep in Beheer > Instellingen > inrichting) = EUR 127,50, iedereen anders = EUR 75 (Level 1),
de rol 'Level I Engineer' = EUR 75 (Level 2 die Level 1-werk boekt). Dezelfde tarieven staan als ContractRates op elk Time & Materials-
contract (een contracttarief gaat in Autotask voor het roltarief). Recurring Service- en Block Hour-contracten kennen geen ContractRates.
"""
from __future__ import annotations

import logging
import re
import time

from .clients import ApiFout

log = logging.getLogger('m365beheer')
_C: dict = {}
EIGEN_TARIEF = re.compile(r'after\s*hours|emergency|spoed|nood|avond|weekend|toeslag', re.I)   # contracten met eigen (hogere) tarieven


def _norm(s) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()


EXTRA_L2: dict = {'res': set(), 'rol': set()}   # zelftest-plan: groepen die nog worden opgeslagen


def rol_tarieven(at, vers: bool = False) -> dict:
    """{roleID: {'rate': 75|127.5, 'niveau': 'l1'|'l2', 'name', 'now'}} voor alle actieve rollen (10 min onthouden)."""
    item = _C.get('rt')
    if item and not vers and time.time() - item[0] < 600:
        return item[1]
    from .h_prijzen import TARIEF_VAST
    from .h_sdniveau import inrichting
    from . import h_autotask as A
    rollen = [r for r in at.query('Roles', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'name', 'hourlyRate', 'isActive'], 500) if r.get('isActive')]
    nr = A.niveau_rollen(at)
    l1rol, l2rol = (nr.get('l1') or {}).get('id'), (nr.get('l2') or {}).get('id')
    leden = [str(x).split(':') for x in inrichting().get('l2') or []]
    l2_res = {int(d[0]) for d in leden if d[0].isdigit()} | EXTRA_L2['res']
    l2_rol_ids = {int(d[1]) for d in leden if len(d) > 1 and d[1].isdigit()} | {int(x) for x in inrichting().get('l2Rollen') or []} | EXTRA_L2['rol']
    namen = set()
    if l2_res:
        for r in at.query('Resources', [{'op': 'in', 'field': 'id', 'value': sorted(l2_res)}], ['id', 'firstName', 'lastName'], 200):
            v, a = _norm(r.get('firstName')), _norm(r.get('lastName'))
            namen |= {v, f'{v} {a}'.strip()} - {''}
    uit = {}
    for r in rollen:
        n = _norm(r.get('name'))
        l2 = r['id'] == l2rol or (r['id'] != l1rol and (r['id'] in l2_rol_ids or n in namen or any(n.startswith(x + ' ') for x in namen if ' ' not in x)))
        niv = 'l2' if l2 else 'l1'
        uit[r['id']] = {'rate': TARIEF_VAST[niv], 'niveau': niv, 'name': r.get('name') or '', 'now': float(r.get('hourlyRate') or 0)}
    _C['rt'] = (time.time(), uit)
    return uit


def backup(at) -> int:
    """Oude roltarieven en contracttarieven bewaren (GEDEELD 'tarieven-backup', alleen de eerste keer per dag) zodat alles terug kan."""
    import json
    from datetime import datetime
    from .h_backup import GEDEELD
    dag = datetime.now().strftime('%Y-%m-%d')
    try:
        oud = json.loads(GEDEELD.lees_raw('tarieven-backup', 0) or '{}')
    except ValueError:
        oud = {}
    if oud.get('dag') == dag:
        return 0
    rollen = {r['id']: r.get('hourlyRate') for r in at.query('Roles', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'hourlyRate'], 500)}
    contracten = {}
    for c in tm_contracten(at):
        try:
            contracten[c['id']] = {x['roleID']: x.get('contractHourlyRate') for x in at.query('ContractRates', [{'op': 'eq', 'field': 'contractID', 'value': c['id']}],
                                                                                              ['roleID', 'contractHourlyRate'], 1000)}
        except ApiFout:
            pass
    GEDEELD.schrijf_raw('tarieven-backup', json.dumps({'dag': dag, 'rollen': rollen, 'contracten': contracten}))
    return len(rollen) + sum(len(v) for v in contracten.values())


def rollen_rechtzetten(at, toepassen: bool) -> list[str]:
    """Uurtarief van elke actieve rol volgens de regel. Geeft de wijzigingen (of het plan) terug."""
    regels = []
    for rid, x in sorted(rol_tarieven(at, True).items(), key=lambda kv: kv[1]['name'].lower()):
        if abs(x['now'] - x['rate']) <= 0.004:
            continue
        if toepassen:
            at.req('PATCH', 'Roles', {'id': rid, 'hourlyRate': x['rate']})
            na = float(((at.req('GET', f'Roles/{rid}') or {}).get('item') or {}).get('hourlyRate') or 0)
            if abs(na - x['rate']) > 0.004:
                raise ApiFout(f"{x['name']}: tarief bleef {na}")
        regels.append(f"{x['name']} ({x['niveau'].upper()}): {x['now']} -> {x['rate']}")
    _C.pop('rt', None)
    return regels


def contract_tarieven(at, cid: int, toepassen: bool = True) -> list[str]:
    """ContractRates op een (Time & Materials-)contract gelijkzetten aan de roltarieven: ontbrekende rollen erbij, afwijkende bijgewerkt."""
    doel = rol_tarieven(at)
    try:
        bestaand = {x['roleID']: x for x in at.query('ContractRates', [{'op': 'eq', 'field': 'contractID', 'value': int(cid)}], ['id', 'roleID', 'contractHourlyRate'], 1000)}
    except ApiFout as e:
        log.info('ContractRates contract %s: %s', cid, e)
        bestaand = {}
    regels = []
    for rid, x in doel.items():
        b = bestaand.get(rid)
        if b and abs(float(b.get('contractHourlyRate') or 0) - x['rate']) <= 0.004:
            continue
        if toepassen:
            if b:
                try:
                    at.req('PATCH', f'Contracts/{int(cid)}/Rates', {'id': b['id'], 'contractHourlyRate': x['rate']})
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('PATCH', 'ContractRates', {'id': b['id'], 'contractHourlyRate': x['rate']})
            else:
                from .h_contracten import _post_kind
                _post_kind(at, 'Contracts', int(cid), 'Rates', 'ContractRates', {'contractID': int(cid), 'roleID': rid, 'contractHourlyRate': x['rate']})
        regels.append(f"{x['name']}: {(b or {}).get('contractHourlyRate', '-')} -> {x['rate']}")
    return regels


def tm_contracten(at) -> list[dict]:
    """Alle actieve Time & Materials-contracten (contractType op label)."""
    from .h_contracten import _actief
    tm = {p['value'] for p in at.picklists('Contracts').get('contractType', []) if re.search(r'time\s*(and|&)\s*material|t\s*&\s*m|nacalculatie|fixed\s*price|vaste\s*prijs', str(p.get('label') or ''), re.I)}
    if not tm:
        return []
    uit = []
    for t in tm:
        uit += at.query('Contracts', [{'op': 'eq', 'field': 'contractType', 'value': t}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                        ['id', 'contractName', 'companyID'], 2000, 5000)
    return uit


def alle_contracten_rechtzetten(at, toepassen: bool) -> list[str]:
    regels = []
    for c in tm_contracten(at):
        if EIGEN_TARIEF.search(str(c.get('contractName') or '')):
            regels.append(f"{c.get('contractName')}: overgeslagen (eigen tarieven)")
            continue
        try:
            r = contract_tarieven(at, c['id'], toepassen)
            if r:
                regels.append(f"{c.get('contractName')}: {len(r)} tarief/tarieven" + ('' if toepassen else ' (plan)'))
        except ApiFout as e:
            regels.append(f"{c.get('contractName')}: FOUT {str(e)[:120]}")
    return regels


# ---------------------------------------------------------------- facturatie -> Autotask
def tijd_goedkeuren(at, ids: list[int], ik: dict, intrekken: bool = False) -> dict:
    """Goedkeuring (Billing Approval) op tijdregels in Autotask: BillingItemApprovalLevels + billingApprovalDateTime/ResourceID op de
    tijdregel. Posten (Approve and Post) kan Autotask niet via de API: dat blijft één klik in Autotask. Intrekken = beide velden leeg."""
    from .clients import Draden as ThreadPoolExecutor
    from datetime import datetime, timezone
    nu = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')

    def een(i):
        try:
            if intrekken:
                at.req('PATCH', 'TimeEntries', {'id': int(i), 'billingApprovalDateTime': None, 'billingApprovalResourceID': None})
            else:
                try:   # één goedkeuringsniveau per tijdregel: bij 'opnieuw' staat het er al
                    al = at.query('BillingItemApprovalLevels', [{'op': 'eq', 'field': 'timeEntryID', 'value': int(i)}], ['id', 'approvalLevel'], 5, 5)
                except ApiFout:
                    al = []
                try:
                    if not al:
                        at.req('POST', 'BillingItemApprovalLevels', {'timeEntryID': int(i), 'approvalResourceID': int(ik['id']), 'approvalLevel': 1, 'approvalDateTime': nu})
                except ApiFout as e:
                    log.info('Goedkeuringsniveau tijdregel %s: %s', i, str(e)[:160])
                at.req('PATCH', 'TimeEntries', {'id': int(i), 'billingApprovalDateTime': nu, 'billingApprovalResourceID': int(ik['id'])})
            return None
        except ApiFout as e:
            log.info('Tijdregel %s %s: %s', i, 'goedkeuring intrekken' if intrekken else 'goedkeuren', str(e)[:300])
            return f'{i}: {str(e)[:160]}'
    with ThreadPoolExecutor(max_workers=2) as ex:
        fouten = [f for f in ex.map(een, [i for i in ids if str(i).isdigit()]) if f]
    return {'ok': len([i for i in ids if str(i).isdigit()]) - len(fouten), 'errors': fouten}


# ---------------------------------------------------------------- contract op ticket en tijd (Full Service = onder contract, nooit facturatie)
_SC: dict = {}
COVERED = re.compile(r'recurring|terugkerend|full\s*service|block|blok|retainer', re.I)


def standaard_contracten(at) -> dict:
    """{companyID: {id, name, type, covered}}: het actieve standaardcontract per klant (10 min). covered = uren vallen onder het contract
    (Recurring Service / Full Service, Block Hours, Retainer): nooit uurtje-factuurtje."""
    item = _SC.get('d')
    if item and time.time() - item[0] < 600:
        return item[1]
    from .h_contracten import _actief
    labels = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    uit = {}
    for c in at.query('Contracts', [{'op': 'eq', 'field': 'isDefaultContract', 'value': True}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                      ['id', 'companyID', 'contractType', 'contractName'], 5000, 10000):
        lab = labels.get(str(c.get('contractType')), '')
        uit[c.get('companyID')] = {'id': c['id'], 'name': c.get('contractName') or '', 'type': lab, 'covered': bool(COVERED.search(lab))}
    _SC['d'] = (time.time(), uit)
    return uit


def contract_voor_ticket(at, tid: int, ticket: dict | None = None) -> int | None:
    """Contract van het ticket; heeft het ticket er geen, dan het standaardcontract van de klant (en dat komt ook op het ticket)."""
    t = ticket if ticket and 'contractID' in ticket and 'companyID' in ticket else ((at.req('GET', f'Tickets/{int(tid)}') or {}).get('item') or {})
    if t.get('contractID'):
        return int(t['contractID'])
    std = standaard_contracten(at).get(t.get('companyID'))
    if not std:
        return None
    try:
        at.req('PATCH', 'Tickets', {'id': int(tid), 'contractID': std['id']})
        log.info('Ticket %s had geen contract: standaardcontract %s gezet', tid, std['name'])
    except ApiFout as e:
        log.info('Contract op ticket %s zetten: %s', tid, e)
    return std['id']


def contracten_rechtzetten(at, toepassen: bool, dagen: int = 120) -> list[str]:
    """Open tickets en nog niet geboekte tijdregels zonder contract bij klanten met een standaardcontract dat de uren dekt (Full Service):
    het contract erop, zodat Autotask ze onder het contract wegboekt (Approve and Post: niet gefactureerd)."""
    from datetime import datetime, timedelta, timezone
    from . import h_autotask as A
    std = {k: v for k, v in standaard_contracten(at).items() if v['covered']}
    if not std:
        return ['geen klanten met een Full Service-standaardcontract']
    klaar = A._klaar(at, 'Tickets')
    regels = []
    tickets = at.query('Tickets', [{'op': 'notExist', 'field': 'contractID'}, {'op': 'in', 'field': 'companyID', 'value': list(std)[:500]}],
                       ['id', 'ticketNumber', 'companyID', 'status'], 5000, 10000)
    zonder = {t['id'] for t in tickets}   # alleen tijd op deze tickets is 'vergeten'; zonder contract op een ticket MET contract = bewust buiten contract
    for t in tickets:
        if str(t.get('status')) in {str(x) for x in klaar}:
            continue
        if toepassen:
            at.req('PATCH', 'Tickets', {'id': t['id'], 'contractID': std[t['companyID']]['id']})
        regels.append(f"ticket {t.get('ticketNumber')}: {std[t['companyID']]['name']}")
    sinds = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT00:00:00Z')
    tijd = at.query('TimeEntries', [{'op': 'notExist', 'field': 'contractID'}, {'op': 'gte', 'field': 'dateWorked', 'value': sinds}, {'op': 'exist', 'field': 'ticketID'}],
                    ['id', 'ticketID'], 10000, 20000)
    if tijd:
        from .h_management import _in
        tk = {x['id']: x for x in _in(at, 'Tickets', {x['ticketID'] for x in tijd}, ['id', 'companyID', 'ticketNumber'])}
        try:
            geboekt = {x['timeEntryID'] for x in at.query('BillingItems', [{'op': 'in', 'field': 'timeEntryID', 'value': [x['id'] for x in tijd][:500]}], ['timeEntryID'], 5000)}
        except ApiFout:
            geboekt = set()
        for x in tijd:
            t = tk.get(x['ticketID']) or {}
            c = std.get(t.get('companyID'))
            if not c or x['id'] in geboekt or x['ticketID'] not in zonder:
                continue
            if toepassen:
                try:
                    at.req('PATCH', 'TimeEntries', {'id': x['id'], 'contractID': c['id']})
                except ApiFout as e:
                    regels.append(f"tijdregel {x['id']} ({t.get('ticketNumber')}): FOUT {str(e)[:100]}")
                    continue
            regels.append(f"tijdregel {x['id']} ({t.get('ticketNumber')}): {c['name']}")
    return regels


def buiten_contract_klaar(at, entry_id: int) -> None:
    """Buiten het contract (keuze Justdata): de tijdregel heeft GEEN contract (Autotask factureert hem dan tegen het tarief van de rol).
    Vult Autotask zelf het contract van het ticket in, dan wordt het leeggemaakt en gecontroleerd."""
    e = (at.req('GET', f'TimeEntries/{int(entry_id)}') or {}).get('item') or {}
    if e.get('contractID'):
        at.req('PATCH', 'TimeEntries', {'id': int(entry_id), 'contractID': None})
        e = (at.req('GET', f'TimeEntries/{int(entry_id)}') or {}).get('item') or {}
        if e.get('contractID'):
            raise ApiFout('Autotask zet het contract van het ticket op deze tijdregel; buiten het contract boeken lukt zo niet.')


def weer_factureerbaar(at, entry_id: int) -> None:
    """isNonBillable terug op False. Autotask negeerde dat in de zelftest; tweede poging met showOnInvoice, daarna een duidelijke melding."""
    at.req('PATCH', 'TimeEntries', {'id': int(entry_id), 'isNonBillable': False})
    e = (at.req('GET', f'TimeEntries/{int(entry_id)}') or {}).get('item') or {}
    if not e.get('isNonBillable'):
        return
    at.req('PATCH', 'TimeEntries', {'id': int(entry_id), 'isNonBillable': False, 'showOnInvoice': True})
    e = (at.req('GET', f'TimeEntries/{int(entry_id)}') or {}).get('item') or {}
    if e.get('isNonBillable'):
        log.info('Tijdregel %s blijft niet-factureerbaar: %s', entry_id, {k: e.get(k) for k in ('isNonBillable', 'showOnInvoice', 'billingCodeID', 'contractID', 'roleID', 'billingApprovalDateTime')})
        raise ApiFout(f"Autotask zet tijdregel {entry_id} niet terug op factureerbaar (werksoort {e.get('billingCodeID')}, contract {e.get('contractID')}). "
                      'Zet het in Autotask zelf terug of boek de tijd opnieuw.')


# ---------------------------------------------------------------- after hours / emergency (v2.80)
# Valt buiten elk contract en kost EUR 127,50 (instelbaar: inrichting 'tariefAfter'). De tijdregel krijgt het werktype after hours uit
# Autotask (staat als uitsluiting op Full Service-contracten: Autotask haalt hem dan zelf van het contract, of zet hem op het
# uitsluitingscontract), de rol Level II als dat bij de medewerker mag, en de omschrijving begint met NA_UREN (herkenning in Facturatie).
NA_UREN = 'After hours / emergency: '


def na_uren_tekst(t: str) -> str:
    return t if str(t or '').startswith(NA_UREN) else NA_UREN + str(t or '')


def is_na_uren(t) -> bool:
    return str(t or '').strip().startswith(NA_UREN.strip())


def na_uren_code(at) -> int | None:
    item = _C.get('nu')
    if item and time.time() - item[0] < 1800:
        return item[1]
    from .h_contracten import buiten_uren_codes
    try:
        codes = buiten_uren_codes(at)
    except ApiFout as e:
        log.info('After hours-werktype: %s', e)
        return None
    code = next((x['id'] for x in codes if re.search(r'after', x['name'], re.I)), codes[0]['id'] if codes else None)
    _C['nu'] = (time.time(), code)
    return code


def na_uren_tarief() -> float:
    from .h_sdniveau import inrichting
    return float(inrichting().get('tariefAfter') or 127.5)


def na_uren_post(at, body: dict, ik: dict, gewoon) -> dict:
    """Level 1-medewerker: eerst met de rol Level II (EUR 127,50 in Autotask), behalve op een gedeelde resource (daar zegt de rol wie het
    werk deed). Weigert Autotask dat, dan de eigen rol. Level 2 heeft zijn eigen rol al op dat tarief."""
    from . import h_autotask as A
    try:
        gedeeld = any(m['id'] == ik['id'] and m['shared'] for m in A.medewerkers(at))
        rol = (A.niveau_rollen(at).get('l2') or {}).get('id')
        if rol and not gedeeld and not A.mijn_niveau(at, ik)['l2']:
            return at.req('POST', 'TimeEntries', {**body, 'roleID': rol})
    except ApiFout as e:
        if not A.ROLFOUT.search(str(e)):
            raise
        log.info('After hours met rol Level II niet toegestaan: %s', str(e)[:160])
    return gewoon(body)


def na_uren_klaar(at, entry_id: int) -> None:
    """Staat de tijdregel toch nog onder een contract dat de uren dekt (Full Service), dan eraf; een uitsluitingscontract blijft staan."""
    e = (at.req('GET', f'TimeEntries/{int(entry_id)}') or {}).get('item') or {}
    cid = e.get('contractID')
    if cid and any(c['id'] == cid and c['covered'] for c in standaard_contracten(at).values()):
        buiten_contract_klaar(at, entry_id)


def buiten_keuze(w):
    """Waarde uit de interface: 'after' = after hours / emergency, True = buiten het contract, anders False."""
    return 'after' if w == 'after' else bool(w)


def buiten_label(w) -> str:
    k = buiten_keuze(w)
    return f' als after hours / emergency (€ {na_uren_tarief():.2f} per uur, buiten het contract)'.replace('.', ',', 1) if k == 'after' else ' buiten het contract (wordt gefactureerd)' if k else ''
