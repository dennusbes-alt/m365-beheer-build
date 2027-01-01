"""Ticketvenster: één ticket overzichtelijk openen, bewerken en corrigeren.

- `sd.ticket.detail`: alle gegevens, notities (tijdlijn) en tijdregels van het ticket, plus de lopende registratie (h_ticketlog).
- `sd.ticket.wijzig`: onderwerp, beschrijving, status, prioriteit, soort, queue, toewijzen (ook als er al iemand op staat),
  klant (met contactpersoon; contract en locatie gaan mee naar de nieuwe klant) en contactpersoon.
- Fouten herstellen: notities bewerken of verwijderen (`sd.notitie.wijzig`, `sd.notitie.weg`) en tijdregels bewerken of verwijderen
  (`sd.tijd.wijzig`, `sd.tijd.weg`). Eigen tijdregels altijd; die van collega's alleen voor de directie. Autotask kan een notitie niet
  altijd verwijderen via de API: dan wordt hij leeggemaakt met de titel '(verwijderd) ...' en in de app verborgen.
- `sd.contact.mail`: de contactpersoon per e-mail informeren (ook als notitie op het ticket).
Elke wijziging komt via h_ticketlog als tekst + tijd in het ticket.
"""
from __future__ import annotations

import logging
import re
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
WEG = '(verwijderd)'



def _mw(tid) -> int:
    from .h_wijzigingen import per_ticket
    return per_ticket().get(int(tid), 0)

def _t(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone()
    except (TypeError, ValueError):
        return None


def _fmt(v) -> str:
    d = _t(v)
    return d.strftime('%d-%m-%Y %H:%M') if d else ''


def _naam(x: dict) -> str:
    return f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip()


@api('sd.ticket.detail')
def detail(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicedesk import _link, soort_van
    from .h_ticketlog import stand
    from .h_licenties import voor_tickets
    from .h_voorraad import voor_tickets as _bestel
    from .h_offerteaanvraag import voor_tickets as _offer
    from .rechten import is_directie
    _zet_auth(c)
    at = A._at()
    tid = int(b['id'])
    ik = A.ik_namens(at)   # de administratie heeft geen Autotask-account: alleen lezen (handelingen blijven _ik vragen)
    lezen = bool(ik.get('namens'))
    mij = None if lezen else ik['id']

    def notities():
        return at.query('TicketNotes', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], None, 500)

    def tijden():
        return at.query('TimeEntries', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], None, 500)
    with ThreadPoolExecutor(max_workers=4) as ex:
        ft, fn, fz = ex.submit(lambda: at.req('GET', f'Tickets/{tid}').get('item') or {}), ex.submit(notities), ex.submit(tijden)
        t, ns, ts = ft.result(), fn.result(), fz.result()
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    res_ids = {t.get('assignedResourceID')} | {n.get('creatorResourceID') for n in ns} | {x.get('resourceID') for x in ts}
    con_ids = {t.get('contactID')} | {n.get('createdByContactID') for n in ns}
    with ThreadPoolExecutor(max_workers=3) as ex:
        fr = ex.submit(_in, at, 'Resources', {i for i in res_ids if i}, ['id', 'firstName', 'lastName'])
        fc = ex.submit(_in, at, 'Contacts', {i for i in con_ids if i}, ['id', 'firstName', 'lastName', 'emailAddress', 'phone', 'mobilePhone'])
        fb = ex.submit(_in, at, 'Companies', {t.get('companyID')} - {None}, ['id', 'companyName'])
        from .h_tijdgoedkeuring import geboekt as _geb, rij_rol as _rr, slot as _slot
        fg = ex.submit(_geb, at, [x['id'] for x in ts])
        mensen = {x['id']: _naam(x) for x in fr.result()}
        contacten = {x['id']: x for x in fc.result()}
        bedrijf = next(iter(fb.result()), {})
        geb = fg.result()
    pl = at.picklists('Tickets')
    lab = lambda veld, w: next((p['label'] for p in pl.get(veld, []) if str(p['value']) == str(w)), '')  # noqa: E731
    from .h_wachten import statussen as _ws
    wacht = {str(w['value']): k for k, w in _ws(at).items() if w}
    from .h_sdniveau import langlopend
    from .h_afvinklijst import heeft_lijst
    ct = contacten.get(t.get('contactID')) or {}
    directie = is_directie(c.staat)
    nlijst = []
    intern = A.intern_publish(at) if ns else None
    for n in ns:
        if str(n.get('title') or '').startswith(WEG):
            continue
        nlijst.append({'id': n['id'], 'title': n.get('title') or '', 'text': (n.get('description') or '').strip(), 'at': _fmt(n.get('createDateTime')),
                       'sort': n.get('createDateTime') or '', 'by': mensen.get(n.get('creatorResourceID')) or _naam(contacten.get(n.get('createdByContactID')) or {}) or 'Autotask',
                       'customer': bool(n.get('createdByContactID')), 'mine': bool(mij) and n.get('creatorResourceID') == mij, 'publish': n.get('publish'),
                       'internal': intern is not None and str(n.get('publish')) == str(intern)})
    tlijst = []
    for x in ts:
        s, e = _t(x.get('startDateTime')), _t(x.get('endDateTime'))
        tlijst.append({'id': x['id'], 'start': s.strftime('%d-%m-%Y %H:%M') if s else (x.get('dateWorked') or '')[:10], 'startIso': s.strftime('%Y-%m-%dT%H:%M') if s else '',
                       'end': e.strftime('%H:%M') if e else '', 'minutes': round(float(x.get('hoursWorked') or 0) * 60), 'text': (x.get('summaryNotes') or '').strip(),
                       'by': mensen.get(x.get('resourceID'), ''), 'mine': bool(mij) and x.get('resourceID') == mij, 'sort': x.get('startDateTime') or x.get('dateWorked') or '',
                       'approved': bool(x.get('billingApprovalDateTime')) or x['id'] in geb,
                       'lockReason': 'In Autotask goedgekeurd en geboekt (Approved & Posted)' if (x.get('billingApprovalDateTime') or x['id'] in geb)
                       else _slot(x.get('resourceID'), x.get('startDateTime') or x.get('dateWorked'), _rr(at, x.get('resourceID'), x.get('roleID'))),
                       'canEdit': ((bool(mij) and x.get('resourceID') == mij) or directie) and not x.get('billingApprovalDateTime') and x['id'] not in geb
                       and not _slot(x.get('resourceID'), x.get('startDateTime') or x.get('dateWorked'), _rr(at, x.get('resourceID'), x.get('roleID')))})
    nlijst.sort(key=lambda x: x['sort'], reverse=True)
    tlijst.sort(key=lambda x: x['sort'], reverse=True)
    typ = lab('ticketType', t.get('ticketType'))
    from .h_servicedesk import afgerond_statussen
    klaar_st = {str(x) for x in afgerond_statussen(at)}
    return {'ticket': {'id': tid, 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'description': t.get('description') or '',
                       'statusId': t.get('status'), 'status': lab('status', t.get('status')), 'priorityId': t.get('priority'), 'priority': lab('priority', t.get('priority')),
                       'type': typ, 'kind': soort_van(typ), 'queueId': t.get('queueID'), 'queue': lab('queueID', t.get('queueID')), 'monitoring': _is_monitoring(t.get('queueID')),
                       'companyId': t.get('companyID'), 'ciId': t.get('configurationItemID'), 'company': bedrijf.get('companyName') or '', 'contactId': t.get('contactID'),
                       'contact': {'name': _naam(ct), 'email': ct.get('emailAddress') or '', 'phone': ct.get('phone') or '', 'mobile': ct.get('mobilePhone') or ''} if ct else None,
                       'assignedId': t.get('assignedResourceID'), 'assignedRoleId': A.rol_van(t), 'assigned': mensen.get(t.get('assignedResourceID'), ''),
                       'created': _fmt(t.get('createDate')), 'due': _fmt(t.get('dueDateTime')), 'resolution': t.get('resolution') or '',
                       'waiting': wacht.get(str(t.get('status')), ''), 'longRunning': str(tid) in langlopend(), 'checklist': tid in heeft_lijst([tid]),
                       'url': _link(at, tid), 'license': voor_tickets().get(tid), 'monthChanges': _mw(tid), 'orders': _veilig(_bestel).get(tid), 'offers': _veilig(_offer).get(tid), 'hours': round(sum(x['minutes'] for x in tlijst) / 60, 2),
                       **_probleem(at, t)},
            'notes': nlijst, 'times': tlijst, 'session': stand(tid), 'me': {'id': mij, 'name': ik['name']}, 'readOnly': lezen, 'directie': directie, 'pax8': __import__('m365beheer.rechten', fromlist=['x']).is_pax8_inkoop(c.staat),
            # done = afgerond (Complete, Ready to Invoice): het venster stuurt die keuze naar de afrondstap (audit T1)
            'statuses': [{'value': p['value'], 'label': p['label'], 'done': str(p['value']) in klaar_st} for p in pl.get('status', []) if p.get('isActive', True)],
            'priorities': [{'value': p['value'], 'label': p['label']} for p in pl.get('priority', []) if p.get('isActive', True)],
            'queues': [{'value': p['value'], 'label': p['label']} for p in pl.get('queueID', []) if p.get('isActive', True)],
            'resources': _medewerkers(at)}


def _veilig(fn) -> dict:
    """Bestellingen/offertes per ticket uit de gedeelde lijsten; onbereikbaar = leeg, het ticket opent toch."""
    try:
        return fn() or {}
    except Exception as e:  # noqa: BLE001
        log.info('Lopende zaken per ticket: %s', str(e)[:160])
        return {}


def _probleem(at, t: dict) -> dict:
    """Problem waar dit incident bij hoort, of het aantal incidenten van dit problem (v2.85)."""
    from .h_problem import koppeling
    try:
        return koppeling(at, t)
    except ApiFout as e:
        log.info('Problemkoppeling ticket %s: %s', t.get('id'), str(e)[:120])
        return {}


def _medewerkers(at) -> list[dict]:
    from .h_autotask import medewerkers
    return [{'key': m['key'], 'id': m['id'], 'roleId': m['roleId'], 'name': m['name'], 'shared': m['shared']} for m in medewerkers(at)]


def _is_monitoring(queue) -> bool:
    """Monitoring-alerts (queue = monitoring-queue van de inrichting): tijd wordt tot op de minuut geboekt, niet per kwartier."""
    try:
        from .h_sdniveau import inrichting
        mq = inrichting().get('monQueue')
        return bool(mq) and str(queue) == str(mq)
    except Exception:  # noqa: BLE001
        return False


@api('sd.ticket.wijzig')
def wijzig(c: Ctx, b: dict) -> dict:
    """{id, title?, description?, status?, priority?, soort?, queueId?, assignedId?, companyId?, contactId? (null = geen), resolution?}"""
    from . import h_autotask as A
    from .h_servicedesk import SOORTEN
    _zet_auth(c)
    at = A._at()
    tid = int(b['id'])
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    pl = at.picklists('Tickets')
    lab = lambda veld, w: next((p['label'] for p in pl.get(veld, []) if str(p['value']) == str(w)), str(w or '-'))  # noqa: E731
    body, wat = {}, []
    if 'title' in b and str(b['title'] or '').strip() != (t.get('title') or ''):
        if not str(b['title'] or '').strip():
            raise ApiFout('Het onderwerp mag niet leeg zijn.')
        body['title'] = str(b['title']).strip()[:255]
        wat.append(f"onderwerp gewijzigd naar '{body['title']}'")
    if 'description' in b and str(b['description'] or '').strip() != (t.get('description') or '').strip():
        body['description'] = str(b['description'] or '').strip()[:8000]
        wat.append('beschrijving bijgewerkt')
    if 'resolution' in b and str(b['resolution'] or '').strip() != (t.get('resolution') or '').strip():
        body['resolution'] = str(b['resolution'] or '').strip()[:7900]
        wat.append('oplossing bijgewerkt')
    if b.get('status') not in (None, '') and str(b['status']) != str(t.get('status')):
        from .h_servicedesk import weiger_eindstatus
        weiger_eindstatus(at, b['status'])   # afronden gaat via de afrondstap: oplossing, tijd, wijziging (audit T1)
    for veld, sleutel, naam in (('status', 'status', 'status'), ('priority', 'priority', 'prioriteit'), ('queueID', 'queueId', 'queue')):
        if b.get(sleutel) not in (None, '') and str(b[sleutel]) != str(t.get(veld)):
            body[veld] = int(b[sleutel])
            wat.append(f"{naam}: {lab(veld, t.get(veld))} -> {lab(veld, b[sleutel])}")
    if b.get('soort') in SOORTEN:
        w = next((p['value'] for p in pl.get('ticketType', []) if re.search(SOORTEN[b['soort']], str(p.get('label') or ''), re.I)), None)
        if w is not None and str(w) != str(t.get('ticketType')):
            body['ticketType'] = w
            wat.append(f"soort: {lab('ticketType', t.get('ticketType'))} -> {lab('ticketType', w)}")
    from .h_autotask import _heeft_bedrijf
    if _heeft_bedrijf(b) and int(b['companyId']) != t.get('companyID'):
        nieuw = int(b['companyId'])
        oud_naam = _bedrijfnaam(at, t.get('companyID'))
        body.update({'companyID': nieuw, 'contactID': int(b['contactId']) if b.get('contactId') else None, 'companyLocationID': None})
        contract = _standaardcontract(at, nieuw)
        body['contractID'] = contract
        wat.append(f"klant gewijzigd: {oud_naam} -> {_bedrijfnaam(at, nieuw)}" + ('' if contract else ' (geen standaardcontract bij de nieuwe klant)'))
        if t.get('configurationItemID'):   # het apparaat hoort bij de oude klant: Autotask weigert de wijziging anders
            body['configurationItemID'] = None
            wat.append('het gekoppelde apparaat van de vorige klant is losgemaakt')
        if body['contactID']:
            wat.append(f"contactpersoon: {_contactnaam(at, body['contactID'])}")
        A.lijst_wissen(t.get('companyID'), ('t',))
        A.lijst_wissen(nieuw, ('t',))
    elif 'contactId' in b and (int(b['contactId']) if b.get('contactId') else None) != t.get('contactID'):
        body['contactID'] = int(b['contactId']) if b.get('contactId') else None
        wat.append(f"contactpersoon: {_contactnaam(at, body['contactID']) if body['contactID'] else 'geen'}")
    rol = int(b['roleId']) if b.get('roleId') not in (None, '') else None
    from .h_autotask import rol_van
    toewijzen = b.get('assignedId') not in (None, '') and (int(b['assignedId']) != t.get('assignedResourceID') or (rol and rol != rol_van(t)))
    if not body and not toewijzen:
        return {'changed': False}
    over, gegeven = [], b.get('overdracht') if isinstance(b.get('overdracht'), dict) else None
    if toewijzen:   # staat het ticket op jouw naam: eerst een overdracht invullen
        from .h_controle import overdracht_eis
        over = overdracht_eis(at, [tid], int(b['assignedId']), rol, gegeven)
    try:
        if toewijzen:
            rid = int(b['assignedId'])
            was = _resnaam(at, t.get('assignedResourceID')) if t.get('assignedResourceID') else ''
            A.wijs_ticket_toe(at, tid, rid, {**body, **({'queueID': body.get('queueID')} if body.get('queueID') else {})}, rol)
            mw = next((m for m in A.medewerkers(at) if m['id'] == rid and (not rol or m['roleId'] == rol)), None)
            wat.append(f"toegewezen aan {mw['name'] if mw else _resnaam(at, rid)}" + (f" (was {was})" if was else ''))
            if over:
                from .h_controle import overdracht_notitie
                overdracht_notitie(c, at, over, mw['name'] if mw else _resnaam(at, rid), gegeven)
        else:
            at.req('PATCH', 'Tickets', {'id': tid, **body})
    except ApiFout as e:
        if 'contract' in str(e).lower() and 'contractID' in body:   # contract niet geldig: zonder contract opnieuw
            body['contractID'] = None
            at.req('PATCH', 'Tickets', {'id': tid, **body})
        else:
            raise
    from .h_servicedesk import caches_legen
    caches_legen()   # Mijn tickets én queues/bel (audit T12)
    zin = '; '.join(wat)
    c.L(f"Ticket {t.get('ticketNumber')}: {zin[0].upper() + zin[1:] if zin else 'bijgewerkt'}.")
    return {'changed': True, 'what': wat}


def _bedrijfnaam(at, i) -> str:
    if i is None:
        return '-'
    try:
        return (at.req('GET', f'Companies/{int(i)}').get('item') or {}).get('companyName') or str(i)
    except ApiFout:
        return str(i)


def _contactnaam(at, i) -> str:
    try:
        return _naam(at.req('GET', f'Contacts/{int(i)}').get('item') or {}) or str(i)
    except ApiFout:
        return str(i)


def _resnaam(at, i) -> str:
    if not i:
        return 'niemand'
    try:
        return _naam(at.req('GET', f'Resources/{int(i)}').get('item') or {}) or str(i)
    except ApiFout:
        return str(i)


def _standaardcontract(at, company: int):
    try:
        r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'isDefaultContract', 'value': True},
                                   {'op': 'eq', 'field': 'status', 'value': 1}], ['id'], 5)
        return r[0]['id'] if r else None
    except ApiFout:
        return None


# ---------------------------------------------------------------- notities en tijdregels corrigeren
@api('sd.notitie.wijzig')
def notitie_wijzig(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid, nid = int(b['ticketId']), int(b['noteId'])
    tekst = str(b.get('text') or '').strip()
    if not tekst:
        raise ApiFout('De notitie mag niet leeg zijn (verwijder hem anders).')
    body = {'id': nid, 'title': str(b.get('title') or 'Notitie').strip()[:250], 'description': tekst[:32000]}
    try:
        at.req('PATCH', f'Tickets/{tid}/Notes', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise ApiFout(f'Autotask laat deze notitie niet wijzigen ({str(e)[:200]}). Notities van klanten of van Autotask zelf zijn soms vergrendeld.') from None
        at.req('PATCH', 'TicketNotes', {**body, 'ticketID': tid})
    c.L(f"Notitie '{body['title']}' gecorrigeerd.")
    return {}


@api('sd.notitie.weg')
def notitie_weg(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tid, nid = int(b['ticketId']), int(b['noteId'])
    ik = A._ik(at)
    try:
        at.req('DELETE', f'Tickets/{tid}/Notes/{nid}')
        c.L('Notitie verwijderd.')
        return {'deleted': True}
    except ApiFout as e:
        log.info('Notitie %s verwijderen niet toegestaan (%s): leegmaken', nid, str(e)[:120])
    try:
        oud = at.req('GET', f'Tickets/{tid}/Notes/{nid}').get('item') or {}
    except ApiFout as e:
        if e.status != 404:
            raise
        oud = {}
    if not oud:   # al weg (bijv. het verwijderen was toch gelukt, maar het antwoord kwam niet)
        c.L('Notitie verwijderd.')
        return {'deleted': True}
    body = {'id': nid, 'title': f"{WEG} {oud.get('title') or 'Notitie'}"[:250],
            'description': f"Verwijderd door {ik['name']} op {datetime.now():%d-%m-%Y %H:%M} (vergissing)."}
    try:
        at.req('PATCH', f'Tickets/{tid}/Notes', body)
    except ApiFout as e:
        raise ApiFout(f'Autotask laat deze notitie niet verwijderen of wijzigen ({str(e)[:200]}).') from None
    c.L(f"Notitie '{oud.get('title') or ''}' verwijderd (leeggemaakt; Autotask staat echt verwijderen niet toe).")
    return {'deleted': False, 'hidden': True}


def _eigen_tijd(c: Ctx, at, x: dict, ik: dict) -> None:
    from .rechten import is_directie
    if not x:
        raise ApiFout('Tijdregel niet gevonden.')
    if x.get('resourceID') != ik['id'] and not is_directie(c.staat):
        raise ApiFout('Je kunt alleen je eigen tijdregels aanpassen (de directie kan alles).')
    from .h_tijdgoedkeuring import eis_niet_geboekt, eis_open, rij_rol
    eis_niet_geboekt(at, x)
    eis_open(x.get('resourceID'), x.get('startDateTime') or x.get('dateWorked'), rij_rol(at, x.get('resourceID'), x.get('roleID')))


@api('sd.tijd.wijzig')
def tijd_wijzig(c: Ctx, b: dict) -> dict:
    """{ticketId, timeId, minutes, text, start? ('YYYY-MM-DDTHH:MM' lokale tijd)}"""
    from . import h_autotask as A
    from .h_ticketlog import loskoppelen
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    x = at.req('GET', f"TimeEntries/{int(b['timeId'])}").get('item') or {}
    _eigen_tijd(c, at, x, ik)
    minuten = int(b.get('minutes') or 0)
    if not 0 < minuten <= 1440:
        raise ApiFout('Vul de tijd in minuten in.')
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 3:
        raise ApiFout('Vul de omschrijving in.')
    if b.get('start'):
        try:
            start = datetime.fromisoformat(str(b['start'])).astimezone()
        except ValueError:
            raise ApiFout('Vul een geldige begintijd in.') from None
        from .h_tijdgoedkeuring import eis_open, rij_rol   # ook de week waar de regel heen gaat moet nog open zijn
        eis_open(x.get('resourceID'), A._iso(start), rij_rol(at, x.get('resourceID'), x.get('roleID')))
    else:
        start = _t(x.get('startDateTime')) or _t(x.get('dateWorked')) or datetime.now().astimezone()
    loskoppelen(b.get('ticketId'), x['id'])
    at.req('PATCH', 'TimeEntries', {'id': x['id'], 'startDateTime': A._iso(start), 'endDateTime': A._iso(start + timedelta(minutes=minuten)),
                                     'hoursWorked': round(minuten / 60, 2), 'summaryNotes': tekst[:31000]})
    c.L(f"Tijdregel van {start:%d-%m %H:%M} gecorrigeerd naar {minuten} minuten.")
    return {}


@api('sd.tijd.weg')
def tijd_weg(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_ticketlog import loskoppelen
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    x = at.req('GET', f"TimeEntries/{int(b['timeId'])}").get('item') or {}
    _eigen_tijd(c, at, x, ik)
    loskoppelen(b.get('ticketId'), x['id'])
    try:
        at.req('DELETE', f"TimeEntries/{x['id']}")
    except A.MogelijkVerwerkt:   # geen antwoord is geen weigering
        raise
    except ApiFout as e:
        raise ApiFout(f'Autotask laat deze tijdregel niet verwijderen ({str(e)[:200]}). Zet hem anders op 1 minuut met een uitleg, of verwijder hem in Autotask.') from None
    c.L(f"Tijdregel van {round(float(x.get('hoursWorked') or 0) * 60)} minuten verwijderd.")
    return {}


@api('sd.contact.mail')
def contact_mail(c: Ctx, b: dict) -> dict:
    """{id, message}: de contactpersoon van het ticket per e-mail informeren (komt ook als notitie op het ticket)."""
    from . import h_autotask as A
    from .h_servicedesk import _contact_informeren, _ticket
    _zet_auth(c)
    bericht = str(b.get('message') or '').strip()
    if len(bericht) < 5:
        raise ApiFout('Schrijf het bericht aan de klant.')
    at = A._at()
    t = _ticket(at, b['id'])
    uit = _contact_informeren(c, at, t, A._ik(at), bericht, A._instellingen())
    from .h_ticketlog import _kort
    c.L(f"{uit[0].upper() + uit[1:]}: {_kort(bericht, 220)}")   # volledige tekst staat in de notitie 'E-mail aan ...'
    return {'done': uit}
