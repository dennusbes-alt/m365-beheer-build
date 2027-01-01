"""Timesheet (startscherm > Timesheet): je eigen Autotask-tijdregels per dag of week als blokken in een schema.

- Tickets, projecttaken en algemene tijd (interne codes, BillingCodes useType 3) naar het schema slepen = tijdregel aanmaken.
- Blokken verschuiven of langer/korter maken = PATCH startDateTime/endDateTime/hoursWorked; omschrijving wijzigen.
- Verwijderen alleen als Autotask het toestaat (via de API aangemaakt en timesheet nog niet ingediend); anders een melding.
Autotask-regels: algemene tijd zonder ticket/taak moet niet-factureerbaar zijn en heeft internalBillingCodeID; wijzigen kan niet
meer als de timesheet is ingediend/goedgekeurd of de regel gefactureerd is. Tijden in UTC naar Autotask, in de interface lokaal.
"""
from __future__ import annotations

import re
import json
import hashlib
import logging
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
VELDEN = ['id', 'ticketID', 'taskID', 'startDateTime', 'endDateTime', 'dateWorked', 'hoursWorked', 'summaryNotes', 'internalBillingCodeID',
          'isNonBillable', 'roleID', 'billingApprovalDateTime', 'resourceID']


def _utc(s: str) -> datetime:
    d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    return (d if d.tzinfo else d.astimezone()).astimezone(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _codes(at) -> list[dict]:
    """Interne codes voor algemene tijd (Regular (Internal) Time), 30 min onthouden."""
    item = _CACHE.get('codes')
    if item and time.time() - item[0] < 1800:
        return item[1]
    r = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': 3}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name'], 300)
    uit = sorted([{'id': x['id'], 'name': x.get('name') or ''} for x in r], key=lambda x: x['name'].lower())
    _CACHE['codes'] = (time.time(), uit)
    return uit


def ophalen(at, ik: dict, van: datetime, tot: datetime) -> list[dict]:
    """Mijn tijdregels in [van, tot) met titels erbij (los te vervangen in de testmodus)."""
    from .h_management import _in
    from .h_servicedesk import _link
    from .h_autotask import tijd_filter
    r = at.query('TimeEntries', tijd_filter(ik) + [{'op': 'gte', 'field': 'dateWorked', 'value': _iso(van - timedelta(days=1))},
                                 {'op': 'lt', 'field': 'dateWorked', 'value': _iso(tot + timedelta(days=1))}], VELDEN, 2000, 2000)
    tickets = {x['id']: x for x in _in(at, 'Tickets', {x.get('ticketID') for x in r}, ['id', 'ticketNumber', 'title', 'companyID'])}
    taken = {x['id']: x for x in _in(at, 'Tasks', {x.get('taskID') for x in r}, ['id', 'title', 'projectID'])}
    proj = {x['id']: x for x in _in(at, 'Projects', {t.get('projectID') for t in taken.values()}, ['id', 'projectName', 'companyID'])}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in tickets.values()} | {p.get('companyID') for p in proj.values()},
                                                              ['id', 'companyName'])}
    codes = {c['id']: c['name'] for c in _codes(at)}
    from .h_tijdgoedkeuring import geboekt, mijn_rol, slot
    geb = geboekt(at, [x['id'] for x in r])   # al Approved & Posted in Autotask
    rol = mijn_rol(ik)   # gedeeld account: de week van deze collega (rol), zoals de goedkeurder hem vastlegt
    uit = []
    for x in r:
        if not x.get('startDateTime'):
            # Zonder begintijd (bijv. alleen uren op een dag): om 08:00 lokale tijd neerzetten zodat het zichtbaar is
            d = _utc(x['dateWorked']).astimezone()
            start = d.replace(hour=8, minute=0)
            eind = start + timedelta(hours=float(x.get('hoursWorked') or 0.25))
        else:
            start = _utc(x['startDateTime'])
            eind = _utc(x['endDateTime']) if x.get('endDateTime') else start + timedelta(hours=float(x.get('hoursWorked') or 0.25))
        if not (van <= start.astimezone(timezone.utc) < tot):
            continue
        t, tk = tickets.get(x.get('ticketID')), taken.get(x.get('taskID'))
        p = proj.get((tk or {}).get('projectID'))
        soort = 'ticket' if t else 'taak' if tk else 'algemeen'
        uit.append({'id': x['id'], 'roleId': x.get('roleID'), 'kind': soort, 'start': _iso(start), 'end': _iso(eind), 'hours': float(x.get('hoursWorked') or 0),
                    'notes': x.get('summaryNotes') or '', 'locked': bool(x.get('billingApprovalDateTime')) or x['id'] in geb or bool(slot(x.get('resourceID'), _iso(start), rol)),
                    'lockReason': 'In Autotask goedgekeurd en geboekt (Approved & Posted)' if (x.get('billingApprovalDateTime') or x['id'] in geb)
                    else slot(x.get('resourceID'), _iso(start), rol),
                    'refId': x.get('ticketID') or x.get('taskID') or x.get('internalBillingCodeID'),
                    'title': (t or {}).get('title') or (tk or {}).get('title') or codes.get(x.get('internalBillingCodeID'), 'Algemene tijd'),
                    'ref': (t or {}).get('ticketNumber') or ((p or {}).get('projectName') or ''),
                    'company': bedr.get((t or {}).get('companyID') or (p or {}).get('companyID'), ''),
                    'url': _link(at, t['id']) if t else '', 'projectId': (tk or {}).get('projectID')})
    return sorted(uit, key=lambda e: e['start'])


@api('ts.periode')
def ts_periode(c: Ctx, b: dict) -> dict:
    """Tijdregels van mij tussen from en to (ISO, lokale dag-grenzen worden door de interface meegegeven)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    van, tot = _utc(b['from']), _utc(b['to'])
    if (tot - van).days > 8:
        raise ApiFout('Maximaal een week tegelijk.')
    return {'entries': ophalen(at, ik, van, tot), 'me': ik['name'], 'norm': norm(c.staat)}


# Contracturen per week: instelling (gedeeld 'timesheet-uren', e-mailadres -> uren), anders deze standaard (SHA-256 van het adres,
# zoals in rechten.py). Onbekend = geen norm. Zaterdag en zondag zijn nooit verplicht (after hours).
UREN = {'62b36bcb8a45b1bbb8bcadef2283a06babcbfd2d59a13b83648aa503bbdef002': 40, 'b9ffabb8f0405dc58fb97ac8528e221baa343b85c169fcd9572ac620609c7be6': 40,
        '00dd8bbe1570115a1a577a8274c2909ea6914f59c39887b4b3705fdaff07c59d': 24,
        'be59ed5322b9d24d4cc99b4b6107027aa58bc9f5c58b2190ff46041c04b24ea1': 32,
        '4c44ed497afad05a857897144a53fecf251f79293003f171643f764acd1f7520': 24,}


def _uren() -> dict:
    from .h_backup import GEDEELD
    w = GEDEELD.lees_raw('timesheet-uren', 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def norm(staat) -> float | None:
    mail = str((staat.auth.account or {}).get('username') or '').strip().lower()
    u = _uren().get(mail)
    return u if u is not None else UREN.get(hashlib.sha256(mail.encode()).hexdigest())


@api('ts.uren')
def ts_uren(c: Ctx, b: dict) -> dict:
    from .rechten import eis_beheerder
    _zet_auth(c)
    eis_beheerder(c)
    return {'hours': _uren()}


@api('ts.uren.set')
def ts_uren_set(c: Ctx, b: dict) -> dict:
    """{mail, hours}: contracturen per week van een collega; hours leeg = terug naar de standaard."""
    from .rechten import eis_beheerder
    _zet_auth(c)
    eis_beheerder(c)
    mail = str(b.get('mail') or '').strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', mail):
        raise ApiFout('Vul een geldig e-mailadres in.')
    u = None
    if b.get('hours') not in (None, ''):
        try:
            u = float(str(b['hours']).replace(',', '.'))
        except ValueError:
            u = -1
        if not 0 <= u <= 60:
            raise ApiFout('Vul 0 tot 60 uur per week in.')
    from .h_afwijkingen import muteer

    def doe(d):
        if u is None:
            d.pop(mail, None)
        else:
            d[mail] = u
        return d
    d = muteer('timesheet-uren', doe)
    c.L('Contracturen opgeslagen.')
    return {'hours': d}


@api('ts.bronnen')
def ts_bronnen(c: Ctx, b: dict) -> dict:
    """Wat je naar het schema kunt slepen: je open tickets, tickets waar je recent aan werkte, je projecttaken en de interne codes."""
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicedesk import _link
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    sleutel = ('bronnen', ik['id'])
    item = _CACHE.get(sleutel)
    if item and not b.get('fresh') and time.time() - item[0] < 120:
        return item[1]
    klaar = A._klaar(at, 'Tickets')
    sinds = _iso(datetime.now(timezone.utc) - timedelta(days=14))
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_open = ex.submit(at.query, 'Tickets', [{'op': 'eq', 'field': 'assignedResourceID', 'value': ik['id']}] + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar],
                           ['id', 'ticketNumber', 'title', 'companyID', 'lastActivityDate'], 200)
        f_recent = ex.submit(at.query, 'TimeEntries', A.tijd_filter(ik) + [{'op': 'gte', 'field': 'dateWorked', 'value': sinds}],
                             ['ticketID', 'taskID'], 500)
        f_taken = ex.submit(at.query, 'Tasks', [{'op': 'eq', 'field': 'assignedResourceID', 'value': ik['id']}] + [{'op': 'noteq', 'field': 'status', 'value': w} for w in A._klaar(at, 'Tasks')],
                            ['id', 'title', 'projectID', 'status'], 200)
        f_codes = ex.submit(_codes, at)
        open_, recent, taken, codes = f_open.result(), f_recent.result(), f_taken.result(), f_codes.result()
    recent_ids = {x.get('ticketID') for x in recent} - {t['id'] for t in open_} - {None}
    recent_taak_ids = {x.get('taskID') for x in recent} - {t['id'] for t in taken} - {None}
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_rt = ex.submit(_in, at, 'Tickets', recent_ids, ['id', 'ticketNumber', 'title', 'companyID', 'lastActivityDate'])
        taken += _in(at, 'Tasks', recent_taak_ids, ['id', 'title', 'projectID', 'status'])
        recent_t = f_rt.result()
    proj = {x['id']: x for x in _in(at, 'Projects', {t.get('projectID') for t in taken}, ['id', 'projectName', 'companyID', 'status'])}
    from .h_projecten import _klaar_projecten
    dicht = {str(v) for v in _klaar_projecten(at)}   # audit B9: geen taken van afgesloten projecten, zoals in Capaciteit
    taken = [t for t in taken if str((proj.get(t.get('projectID')) or {}).get('status')) not in dicht]
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in open_ + recent_t} | {p.get('companyID') for p in proj.values()},
                                                              ['id', 'companyName'])}
    vorm = lambda t, mijn: {'kind': 'ticket', 'id': t['id'], 'ref': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': bedr.get(t.get('companyID'), ''), 'companyId': t.get('companyID'),  # noqa: E731
                            'mine': mijn, 'url': _link(at, t['id'])}
    uit = {'tickets': [vorm(t, True) for t in sorted(open_, key=lambda t: str(t.get('lastActivityDate')), reverse=True)]
           + [vorm(t, False) for t in sorted(recent_t, key=lambda t: str(t.get('lastActivityDate')), reverse=True)],
           'tasks': [{'kind': 'taak', 'id': t['id'], 'title': t.get('title') or '', 'ref': (proj.get(t.get('projectID')) or {}).get('projectName') or '',
                      'company': bedr.get((proj.get(t.get('projectID')) or {}).get('companyID'), '')} for t in taken],
           'codes': [{'kind': 'algemeen', 'id': x['id'], 'title': x['name'], 'ref': '', 'company': ''} for x in codes]}
    _CACHE[sleutel] = (time.time(), uit)
    return uit


@api('ts.projecten')
def ts_projecten(c: Ctx, b: dict) -> dict:
    """Open projecten zoeken (naam of nummer), met hun open taken: voor projecttijd op een taak die niet aan jou hangt."""
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    at = A._at()
    if b.get('projectId'):
        klaar = A._klaar(at, 'Tasks')
        t = at.query('Tasks', [{'op': 'eq', 'field': 'projectID', 'value': int(b['projectId'])}] + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar],
                     ['id', 'title', 'projectID'], 300)
        return {'tasks': [{'kind': 'taak', 'id': x['id'], 'title': x.get('title') or '', 'ref': b.get('projectName') or '', 'company': b.get('company') or ''} for x in t]}
    if len(q) < 2:
        return {'projects': []}
    klaar = A._klaar(at, 'Projects')
    p = at.query('Projects', [{'op': 'contains', 'field': 'projectName', 'value': q}] + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar],
                 ['id', 'projectName', 'projectNumber', 'companyID'], 30)
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {x.get('companyID') for x in p}, ['id', 'companyName'])}
    return {'projects': [{'id': x['id'], 'name': x.get('projectName') or '', 'number': x.get('projectNumber') or '', 'company': bedr.get(x.get('companyID'), '')} for x in p]}


def _tijden(b: dict) -> tuple[datetime, datetime, float]:
    try:
        start, eind = _utc(b.get('start')), _utc(b.get('end'))
    except ValueError:
        raise ApiFout('Vul een geldige begin- en eindtijd in.') from None
    if eind <= start:
        raise ApiFout('De eindtijd moet na de begintijd liggen.')
    uren = round((eind - start).total_seconds() / 3600, 2)
    if uren > 24:
        raise ApiFout('Een blok kan maximaal 24 uur zijn.')
    return start, eind, uren


def _wis(ik_id) -> None:
    for k in list(_CACHE):
        if k != 'codes':
            _CACHE.pop(k, None)


@api('ts.nieuw')
def ts_nieuw(c: Ctx, b: dict) -> dict:
    """Blok in het schema = tijdregel: op een ticket, een projecttaak of algemene tijd (interne code)."""
    from . import h_autotask as A
    _zet_auth(c)
    wijz = []
    if b.get('kind') in (None, 'ticket') and b.get('close'):
        from .h_afsluiten import eis
        eis(A._at(), b.get('refId'), b['close'], b.get('toch'))
    if b.get('kind') in (None, 'ticket') and b.get('close') == 'invoice':   # welke licentie/telefonie? (vóór het boeken)
        from .h_licenties import afronden_controleren
        wijz = afronden_controleren(b.get('refId'), b.get('changes'))
    at = A._at()
    ik = A._ik(at)
    start, eind, uren = _tijden(b)
    tekst = str(b.get('notes') or '').strip()
    soort = b.get('kind')
    from .h_tijdgoedkeuring import eis_open_voor
    eis_open_voor(ik, _iso(start))
    s_ = None
    if soort == 'ticket' and b.get('klok') and str(b.get('refId') or '').isdigit():
        # de timer van dit ticket zit in dit blok (audit B3): de lopende registratie opnemen, zoals bij boeken in het ticketvenster
        from .h_ticketlog import opnemen
        s_ = opnemen(int(b['refId']))
        if s_ and s_.get('text'):
            tekst = f"{tekst}\n\n{s_['text']}" if tekst else s_['text']
    from .h_tarieven import buiten_keuze, na_uren_code, na_uren_klaar, na_uren_post, na_uren_tekst
    buiten = buiten_keuze(b.get('outside'))
    na_uren = buiten == 'after' and soort in ('ticket', 'taak')
    if na_uren and len(tekst) >= 3:
        tekst = na_uren_tekst(tekst)
    body = {'resourceID': ik['id'], 'roleID': ik['role'], 'startDateTime': _iso(start), 'endDateTime': _iso(eind), 'hoursWorked': uren, 'summaryNotes': tekst[:31000]}
    if soort in ('ticket', 'taak'):
        if len(tekst) < 3:
            raise ApiFout('Schrijf kort wat je hebt gedaan (Autotask vraagt een omschrijving bij ticket- en projecttijd).')
        body['ticketID' if soort == 'ticket' else 'taskID'] = int(b['refId'])
        inst = A._instellingen()
        if inst.get('billingCodeID'):
            body['billingCodeID'] = inst['billingCodeID']
        if na_uren and na_uren_code(at):
            body['billingCodeID'] = na_uren_code(at)
    elif soort == 'algemeen':
        body.update(internalBillingCodeID=int(b['refId']), isNonBillable=True)   # rol = altijd de standaardrol van de medewerker
    else:
        raise ApiFout('Onbekende soort tijd.')
    try:
        niet = A.niveau_body(at, ik, body, b.get('niveau') if b.get('niveau') in ('l1', 'l2') else None) if soort == 'ticket' else set()
        if soort == 'ticket':
            try:
                from .h_tarieven import contract_voor_ticket
                cid_ = contract_voor_ticket(at, int(b['refId']))
                if buiten and not (na_uren and na_uren_code(at)):
                    body['contractID'] = None
                elif cid_:
                    body['contractID'] = cid_
            except ApiFout as e:
                log.info('Contract voor tijdregel (timesheet): %s', e)
        r = na_uren_post(at, body, ik, lambda b_: A.tijd_post(at, b_, None, niet)) if na_uren else A.tijd_post(at, body, None, niet)
    except Exception:
        if s_:   # niets kwijt: de opgenomen handelingen gaan terug naar de registratie van het ticket
            from .h_ticketlog import terugzetten
            terugzetten(s_)
        raise
    afgerond, waarschuwing = '', ''
    try:   # de tijd staat er al: hierna alleen nog waarschuwingen
        if na_uren and (r or {}).get('itemId'):
            na_uren_klaar(at, int(r['itemId']))
        elif soort == 'ticket' and b.get('outside') and (r or {}).get('itemId'):
            from .h_tarieven import buiten_contract_klaar
            buiten_contract_klaar(at, int(r['itemId']))
    except ApiFout as e:
        waarschuwing = f'De tijd is geboekt, maar buiten het contract zetten lukte niet: {str(e)[:200]}'
    if soort == 'ticket' and b.get('close') in ('complete', 'invoice'):
        # Ticket meteen afronden: Complete, of Ready to Invoice = afgerond met een licentie-/telefoniewijziging (de 'wijzigingen van de
        # maand'; er wordt niets extra gefactureerd). Oplossing = wat er gedaan is, tenzij apart ingevuld.
        # De tijd staat er dan al: een fout bij afronden is een waarschuwing, geen fout, zodat niemand opnieuw boekt (audit B5).
        try:
            st = A.eindstatussen(at, A._instellingen())['invoice' if b['close'] == 'invoice' else 'complete']
            if st is None:
                raise ApiFout('de eindstatus bestaat niet in Autotask; rond het ticket daar af')
            at.req('PATCH', 'Tickets', {'id': int(b['refId']), 'status': st, 'resolution': str(b.get('resolution') or tekst).strip()[:7900]})
            afgerond = b['close']
            from .h_servicedesk import _CACHE as SDC
            SDC.clear()
        except ApiFout as e:
            waarschuwing = f'De tijd is geboekt, maar afronden lukte niet: {str(e)[:200]}'
        if afgerond:
            from .h_afsluiten import na_afronden
            na_afronden(c, b['refId'], afgerond)
            from .h_ticketlog import klok_reset, los
            los(str(int(b['refId'])), True)   # afgerond: nergens meer 'je werkt aan' en de timer weg, zoals in het ticketvenster (audit B3)
            klok_reset('ticket', b['refId'])
            if wijz:
                try:
                    from .h_licenties import afronden_vastleggen
                    afronden_vastleggen(c, at, int(b['refId']), wijz)
                except ApiFout as e:
                    waarschuwing = f'De tijd is geboekt en het ticket afgerond, maar de wijziging vastleggen lukte niet: {str(e)[:200]}'
    _wis(ik['id'])
    if soort in ('ticket', 'taak') and b.get('klok'):   # de timer zit in dit blok (vanuit de timer, of het vinkje in de Timesheet): die begint opnieuw
        from .h_ticketlog import klok_reset
        klok_reset(soort, b['refId'])
    c.L(f"Tijd geboekt: {uren:.2f} uur ({soort})".replace('.', ',', 1) + ('; ticket afgerond als licentie-/telefoniewijziging (Ready to Invoice).' if afgerond == 'invoice'
                                                                         else '; ticket afgerond.' if afgerond else '.'))
    if waarschuwing:
        c.L(waarschuwing)
    return {'id': (r or {}).get('itemId'), 'closed': afgerond, 'warning': waarschuwing}


WEG = 'Deze tijdregel bestaat niet meer in Autotask (misschien al verwijderd). Vernieuw de timesheet.'


@api('ts.wijzig')
def ts_wijzig(c: Ctx, b: dict) -> dict:
    """Blok verschoven, langer/korter gemaakt of omschrijving aangepast."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    body: dict = {'id': int(b['id'])}
    if b.get('start') and b.get('end'):
        start, eind, uren = _tijden(b)
        body.update(startDateTime=_iso(start), endDateTime=_iso(eind), hoursWorked=uren)
    if 'notes' in b:
        body['summaryNotes'] = str(b.get('notes') or '').strip()[:31000]
    bestaand = at.req('GET', f"TimeEntries/{int(b['id'])}").get('item') or {}
    if not bestaand:
        raise ApiFout(WEG)
    if bestaand.get('resourceID') != ik['id']:
        raise ApiFout('Je kunt alleen je eigen tijdregels wijzigen.')
    from .h_tijdgoedkeuring import eis_niet_geboekt, eis_open, rij_rol
    eis_niet_geboekt(at, bestaand)
    rol = rij_rol(at, bestaand.get('resourceID'), bestaand.get('roleID'))   # gedeeld account: de week van deze collega (rol)
    eis_open(ik['id'], bestaand.get('startDateTime') or bestaand.get('dateWorked'), rol)
    if body.get('startDateTime'):
        eis_open(ik['id'], body['startDateTime'], rol)
    try:
        at.req('PATCH', 'TimeEntries', body)
    except A.MogelijkVerwerkt:   # geen antwoord is geen weigering
        raise
    except ApiFout as e:
        raise ApiFout(f'Autotask staat deze wijziging niet toe (is je timesheet al ingediend of goedgekeurd?): {str(e)[:200]}') from None
    _wis(ik['id'])
    return {}


@api('ts.verwijder')
def ts_verwijder(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    bestaand = at.req('GET', f"TimeEntries/{int(b['id'])}").get('item') or {}
    if not bestaand:
        raise ApiFout(WEG)
    if bestaand.get('resourceID') != ik['id']:
        raise ApiFout('Je kunt alleen je eigen tijdregels verwijderen.')
    from .h_tijdgoedkeuring import eis_niet_geboekt, eis_open, rij_rol
    eis_niet_geboekt(at, bestaand)
    eis_open(ik['id'], bestaand.get('startDateTime') or bestaand.get('dateWorked'), rij_rol(at, bestaand.get('resourceID'), bestaand.get('roleID')))
    try:
        at.req('DELETE', f"TimeEntries/{int(b['id'])}")
    except A.MogelijkVerwerkt:
        raise
    except ApiFout as e:
        raise ApiFout('Autotask staat verwijderen niet toe (alleen regels die via de app zijn gemaakt en nog niet zijn ingediend). '
                      f'Verwijder deze regel in Autotask zelf. ({str(e)[:160]})') from None
    _wis(ik['id'])
    c.L('Tijdregel verwijderd.')
    return {}


def _staat_er(at, ticket_id: int, rid: int) -> bool:
    """Staat er al tijd van deze medewerker op dit (zojuist gemaakte) ticket?"""
    try:
        return bool(at.query('TimeEntries', [{'op': 'eq', 'field': 'ticketID', 'value': ticket_id}, {'op': 'eq', 'field': 'resourceID', 'value': rid}], ['id'], 5))
    except ApiFout:
        return False


@api('ts.ticket')
def ts_ticket(c: Ctx, b: dict) -> dict:
    """Vergeten ticket achteraf: ticket aanmaken (op jouw naam), de tijd als blok in het schema boeken en desgewenst direct
    afronden met oplossing: Complete of Ready to Invoice."""
    from . import h_autotask as A
    _zet_auth(c)
    titel = str(b.get('title') or '').strip()
    if len(titel) < 3 or b.get('companyId') in (None, ''):   # bedrijf 0 = Justdata (intern) is geldig
        raise ApiFout('Kies de klant en vul het onderwerp in.')
    tekst = str(b.get('notes') or '').strip()
    if len(tekst) < 3:
        raise ApiFout('Schrijf kort wat je hebt gedaan.')
    wijz = []
    if b.get('done') and b.get('endStatus') == 'invoice':
        from .h_licenties import afronden_controleren
        wijz = afronden_controleren(None, b.get('changes'))
    start, eind, uren = _tijden(b)
    at = A._at()
    ik = A._ik(at)
    from .h_tijdgoedkeuring import eis_open_voor
    eis_open_voor(ik, _iso(start))   # audit B2: eerst de week controleren, dan pas het ticket aanmaken
    inst = A._instellingen()
    t = A._nieuw_ticket(at, int(b['companyId']), titel[:250], str(b.get('description') or tekst)[:7900], ik, inst,
                        int(b['contactId']) if b.get('contactId') else None)
    body = {'resourceID': ik['id'], 'roleID': ik['role'], 'ticketID': t['id'], 'startDateTime': _iso(start), 'endDateTime': _iso(eind), 'hoursWorked': uren,
            'summaryNotes': tekst[:31000]}
    if inst.get('billingCodeID'):
        body['billingCodeID'] = inst['billingCodeID']
    kaart = {'id': t['id'], 'number': t.get('number') or ''}
    from .h_servicedesk import _CACHE as SDC
    SDC.clear()
    # Vanaf hier bestaat het ticket: een fout geeft het ticket terug in plaats van een foutmelding, zodat opnieuw proberen
    # alleen de tijd boekt en nooit een tweede ticket maakt (audit B5).
    try:
        try:
            at.req('POST', 'TimeEntries', body)
        except ApiFout as e:
            if not A.ROLFOUT.search(str(e)) or not t.get('assignedResourceroleID'):
                raise
            body['roleID'] = t['assignedResourceroleID']
            at.req('POST', 'TimeEntries', body)
    except ApiFout as e:
        if not (isinstance(e, A.MogelijkVerwerkt) and _staat_er(at, t['id'], ik['id'])):   # geen antwoord, maar de tijd staat er: niet nog eens laten boeken
            _wis(ik['id'])
            c.L(f"Ticket {t.get('number')} achteraf aangemaakt; de tijd boeken lukte niet: {str(e)[:200]}")
            return {'ticket': kaart, 'closed': '', 'timeError': str(e)[:300]}
    afgerond, waarschuwing = '', ''
    if b.get('done'):
        factuur = b.get('endStatus') == 'invoice'
        try:
            status = A.eindstatussen(at, inst)['invoice' if factuur else 'complete']
            if status is None:
                raise ApiFout('de eindstatus bestaat niet in Autotask; rond het ticket daar af')
            oplossing = str(b.get('resolution') or tekst).strip()[:7900]
            at.req('PATCH', 'Tickets', {'id': t['id'], 'status': status, 'resolution': oplossing})
            afgerond = 'invoice' if factuur else 'complete'
        except ApiFout as e:
            waarschuwing = f"Ticket {t.get('number')} en de tijd staan erin, maar afronden lukte niet: {str(e)[:200]}"
        if afgerond and wijz:
            try:
                from .h_licenties import afronden_vastleggen
                afronden_vastleggen(c, at, t['id'], wijz)
            except ApiFout as e:
                waarschuwing = f"Ticket {t.get('number')} is afgerond, maar de wijziging vastleggen lukte niet: {str(e)[:200]}"
    _wis(ik['id'])
    SDC.clear()
    c.L(f"Ticket {t.get('number')} achteraf aangemaakt ({uren:.2f} uur geboekt".replace('.', ',', 1)
        + (', afgerond: Ready to Invoice' if afgerond == 'invoice' else ', afgerond' if afgerond else '') + ').' + (f' {waarschuwing}' if waarschuwing else ''))
    return {'ticket': kaart, 'closed': afgerond, 'warning': waarschuwing}


def vergeet() -> None:
    _CACHE.clear()
