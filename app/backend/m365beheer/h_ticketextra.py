"""Ticketvenster en bedrijfsvenster: geschiedenis van het ticket, het apparaat op het ticket en de waarschuwing van Autotask bij de klant.

Volgens de Autotask REST-documentatie (01-2027):
- TicketHistory: alleen opvragen, met precies een filter (ticketID eq); doorbladeren werkt daar niet goed, dus een pagina van 500. Velden action,
  date, detail, resourceID. De acties heten 'Status Changed', 'Queue Changed', 'Primary Resource Changed', ...; de opbouw van 'detail' staat niet
  in de documentatie: herkennen wat kan, anders de tekst van Autotask tonen.
- Tickets.configurationItemID: het apparaat (ConfigurationItem) moet van hetzelfde bedrijf zijn als het ticket; bij een RMA-ticket vast.
- CompanyAlerts: alertText (8000 tekens), alertTypeID en companyID; een per soort per bedrijf. Schrijven gaat via het bedrijf (Companies/{id}/Alerts),
  met terugval op CompanyAlerts als Autotask dat pad niet kent.
NIET getest met een echte Autotask.
"""
from __future__ import annotations

import logging
import re
import time

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import alleen_administratie

log = logging.getLogger('m365beheer')
_WAARSCH: dict = {}   # bedrijf -> (tijd, lijst)
TTL = 300


def vergeet() -> None:
    _WAARSCH.clear()


# ---------------------------------------------------------------- geschiedenis
ACTIE = {
    'created': 'Ticket aangemaakt', 'deleted': 'Ticket verwijderd', 'edited': 'Ticket bewerkt', 'status changed': 'Status gewijzigd', 'queue changed': 'Wachtrij gewijzigd',
    'primary resource changed': 'Behandelaar gewijzigd', 'primary resource role changed': 'Rol van de behandelaar gewijzigd', 'secondary resources changed': 'Extra medewerkers gewijzigd',
    'priority changed': 'Prioriteit gewijzigd', 'title changed': 'Onderwerp gewijzigd', 'description changed': 'Beschrijving gewijzigd', 'resolution changed': 'Oplossing gewijzigd',
    'due date changed': 'Deadline gewijzigd', 'contact changed': 'Contactpersoon gewijzigd', 'organization changed': 'Klant gewijzigd', 'contract changed': 'Contract gewijzigd',
    'device changed': 'Apparaat gewijzigd', 'location changed': 'Locatie gewijzigd', 'ticket type changed': 'Soort gewijzigd', 'ticket category changed': 'Categorie gewijzigd',
    'issue type changed': 'Onderwerpsoort gewijzigd', 'sub-issue changed': 'Onderwerpsoort gewijzigd', 'work type changed': 'Werksoort gewijzigd', 'source changed': 'Bron gewijzigd',
    'service level agreement changed': 'SLA gewijzigd', 'has met service level agreement changed': 'SLA gehaald: gewijzigd', 'complete date': 'Afronddatum gewijzigd', 'completed by': 'Afgerond door',
    'estimated hours changed': 'Geschatte uren gewijzigd', 'external id changed': 'Extern nummer gewijzigd', 'opportunity changed': 'Verkoopkans gewijzigd',
    'problem ticket number changed': 'Gekoppeld probleem gewijzigd', 'project association': 'Aan een project gekoppeld', 'project disassociation': 'Van een project losgemaakt',
    'ticket merged': 'Ticket samengevoegd', 'ticket absorbed': 'Ander ticket hierin opgenomen', 'checklist item completed': 'Punt op de checklist afgevinkt',
    'checklist item uncompleted': 'Vinkje op de checklist weggehaald', 'checklist item deleted': 'Punt van de checklist verwijderd', 'last customer notification date': 'Klant bericht gestuurd',
    'is visible in client portal changed': 'Zichtbaarheid in de klantportal gewijzigd', 'resolved date changed': 'Oplosdatum gewijzigd',
    'first response date/time changed': 'Eerste reactie gewijzigd', 'first response target date/time changed': 'Doel voor de eerste reactie gewijzigd',
}
SOORT = (('resource', 'wie'), ('status', 'status'), ('queue', 'queue'))


def _actie(w) -> str:
    t = ' '.join(str(w or '').split())
    k = t.lower().rstrip('.')
    if k in ACTIE:
        return ACTIE[k]
    if k.startswith('change request:'):
        return 'Wijzigingsverzoek: ' + t.split(':', 1)[1].strip()
    return next((nl for en, nl in ACTIE.items() if k.startswith(en)), '') or t or 'Gewijzigd'


def _uitleg(w) -> str:
    """'Changed from A to B' en varianten als 'A -> B'; anders de tekst van Autotask."""
    t = ' '.join(re.sub(r'<[^>]+>', ' ', str(w or '')).split())
    m = re.search(r'\bfrom:?\s+(.*?)\s+to:?\s+(.*)$', t, re.I)
    if not m:
        return t[:600]
    oud, nieuw = (re.sub(r'^["\'\[]+|["\'\]]+\.?$', '', x).strip() or 'leeg' for x in m.groups())
    leeg = lambda x: 'leeg' if x.lower() in ('none', 'null', '(none)', 'blank', 'empty', 'unassigned') else x   # noqa: E731
    return f'van {leeg(oud)} naar {leeg(nieuw)}'[:600]


@api('sd.ticket.historie')
def historie(c: Ctx, b: dict) -> dict:
    """{id}: wie wijzigde wanneer wat op dit ticket (uit Autotask, nieuwste eerst)."""
    from . import h_autotask as A
    from .h_management import _in
    from .h_ticket import _fmt, _naam
    _zet_auth(c)
    at = A._at()
    j = at.req('POST', 'TicketHistory/query', {'filter': [{'op': 'eq', 'field': 'ticketID', 'value': int(b['id'])}], 'MaxRecords': 500})
    ruw = j.get('items') if isinstance(j, dict) else None
    if not isinstance(ruw, list):
        raise ApiFout('Autotask gaf geen geschiedenis van dit ticket. Probeer het opnieuw.')
    mensen = {}
    try:
        mensen = {x['id']: _naam(x) for x in _in(at, 'Resources', {x.get('resourceID') for x in ruw if x.get('resourceID')}, ['id', 'firstName', 'lastName'])}
    except ApiFout as e:
        log.info('Namen bij de ticketgeschiedenis: %s', str(e)[:120])
    rijen = []
    for x in sorted(ruw, key=lambda x: (str(x.get('date') or ''), x.get('id') or 0), reverse=True):
        a = str(x.get('action') or '').lower()
        rijen.append({'id': x.get('id'), 'at': _fmt(x.get('date')), 'by': mensen.get(x.get('resourceID')) or ('Onbekende medewerker' if x.get('resourceID') else 'Autotask'),
                      'what': _actie(x.get('action')), 'detail': _uitleg(x.get('detail')), 'kind': next((nl for en, nl in SOORT if en in a), 'anders')})
    return {'items': rijen, 'more': len(ruw) >= 500}


# ---------------------------------------------------------------- apparaat op het ticket
CI_VELDEN = ['id', 'referenceTitle', 'serialNumber', 'productID', 'contactID', 'companyID', 'isActive', 'rmmDeviceAuditHostname', 'rmmDeviceAuditLastUser']


def _ci_vorm(at, cis: list[dict]) -> list[dict]:
    from .h_management import _in
    from .h_ticket import _naam

    def namen(ent, veld, velden, maak):
        try:
            return {x['id']: maak(x) for x in _in(at, ent, {x.get(veld) for x in cis if x.get(veld)}, velden)}
        except ApiFout as e:
            log.info('Apparaten: %s niet te lezen: %s', ent, str(e)[:100])
            return {}
    prod = namen('Products', 'productID', ['id', 'name'], lambda x: str(x.get('name') or ''))
    wie = namen('Contacts', 'contactID', ['id', 'firstName', 'lastName', 'emailAddress'], _naam)
    return [{'id': x['id'], 'name': str(x.get('referenceTitle') or x.get('rmmDeviceAuditHostname') or '').strip() or prod.get(x.get('productID')) or f"Apparaat {x['id']}", 'product': prod.get(x.get('productID'), ''),
             'serial': str(x.get('serialNumber') or '').strip(), 'contact': wie.get(x.get('contactID'), ''), 'user': str(x.get('rmmDeviceAuditLastUser') or ''), 'contactId': x.get('contactID'), 'active': x.get('isActive') is not False} for x in cis]


def _ticket(at, tid: int) -> dict:
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    return t


@api('sd.ticket.extra')
def extra(c: Ctx, b: dict) -> dict:
    """{companyId, ciId}: waarschuwing van Autotask bij de klant en het gekoppelde apparaat. Elk onderdeel los: een fout houdt de rest niet tegen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    uit: dict = {'alerts': [], 'device': None, 'error': ''}
    if b.get('companyId') not in (None, ''):
        try:
            uit['alerts'] = _waarschuwingen(at, int(b['companyId']))
        except ApiFout as e:
            log.info('Waarschuwing bij de klant: %s', str(e)[:150])
            uit['error'] = 'De waarschuwing van Autotask bij deze klant is nu niet te lezen.'
    if b.get('ciId'):
        try:
            ci = at.req('GET', f"ConfigurationItems/{int(b['ciId'])}").get('item')
            uit['device'] = _ci_vorm(at, [ci])[0] if ci else None
        except ApiFout as e:
            log.info('Apparaat op het ticket: %s', str(e)[:150])
        uit['device'] = uit['device'] or {'id': int(b['ciId']), 'name': f"Apparaat {int(b['ciId'])} (gegevens niet te lezen)", 'serial': '', 'product': '', 'contact': '', 'active': True}
    return uit


@api('sd.ticket.apparaten')
def apparaten(c: Ctx, b: dict) -> dict:
    """{id}: apparaten (Configuration Items) van de klant van dit ticket om uit te kiezen; die van de contactpersoon eerst."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    t = _ticket(at, int(b['id']))
    if t.get('companyID') is None:
        raise ApiFout('Dit ticket heeft geen klant. Kies eerst de klant.')
    cis = at.query('ConfigurationItems', [{'op': 'eq', 'field': 'companyID', 'value': t['companyID']}, {'op': 'eq', 'field': 'isActive', 'value': True}], CI_VELDEN, 2000)
    rijen = _ci_vorm(at, cis)
    for r in rijen:
        r['own'] = bool(t.get('contactID')) and r['contactId'] == t['contactID']
    return {'items': sorted(rijen, key=lambda r: (not r['own'], r['name'].lower())), 'current': t.get('configurationItemID'), 'more': len(cis) >= 2000}


@api('sd.ticket.koppelapparaat')
def koppel_apparaat(c: Ctx, b: dict) -> dict:
    """{id, ciId | null}: apparaat op het ticket zetten of losmaken; daarna nagelezen in Autotask."""
    from . import h_autotask as A
    _zet_auth(c)
    if alleen_administratie(c.staat):
        raise ApiFout('Je kunt dit ticket alleen bekijken.', 403)
    at = A._at()
    A._ik(at)   # alleen wie een eigen Autotask-account heeft
    tid = int(b['id'])
    nieuw = int(b['ciId']) if b.get('ciId') not in (None, '') else None
    t = _ticket(at, tid)
    if t.get('configurationItemID') == nieuw:
        return {'changed': False}
    naam = ''
    if nieuw is not None:
        ci = at.req('GET', f'ConfigurationItems/{nieuw}').get('item') or {}
        if not ci:
            raise ApiFout('Dit apparaat staat niet meer in Autotask. Open de lijst opnieuw.')
        if ci.get('companyID') != t.get('companyID'):
            raise ApiFout('Dit apparaat hoort bij een andere klant dan het ticket. Kies een apparaat van de klant van dit ticket.')
        naam = _ci_vorm(at, [ci])[0]['name']
    at.req('PATCH', 'Tickets', {'id': tid, 'configurationItemID': nieuw})
    if _ticket(at, tid).get('configurationItemID') != nieuw:
        raise ApiFout('Autotask heeft het apparaat op dit ticket niet gewijzigd. Bij een RMA-ticket kan dat niet; doe het anders in Autotask zelf.')
    c.L(f"Ticket {t.get('ticketNumber') or tid}: {'apparaat ' + naam + ' gekoppeld' if nieuw is not None else 'apparaat losgemaakt'}.")
    return {'changed': True, 'name': naam}


# ---------------------------------------------------------------- waarschuwing van Autotask bij de klant
SOORTEN = ((r'new ticket|nieuw ticket', 'Bij een nieuw ticket'), (r'ticket', 'Bij een ticket'), (r'company|organi[sz]ation|account|bedrijf', 'Bij de klant'))


def _soort(label: str) -> str:
    return next((nl for p, nl in SOORTEN if re.search(p, label, re.I)), label or 'Waarschuwing')


def _types(at) -> list[dict]:
    return [{'id': int(p['value']), 'label': _soort(str(p.get('label') or ''))} for p in at.picklists('CompanyAlerts').get('alertTypeID', []) if str(p.get('value') or '').isdigit()]


def _ruw(at, cid: int) -> list[dict]:
    return at.query('CompanyAlerts', [{'op': 'eq', 'field': 'companyID', 'value': cid}], None, 50)


def _waarschuwingen(at, cid: int, vers: bool = False) -> list[dict]:
    x = _WAARSCH.get(cid)
    if x and not vers and time.time() - x[0] < TTL:
        return x[1]
    namen = {t['id']: t['label'] for t in _types(at)}
    uit = [{'id': r['id'], 'typeId': r.get('alertTypeID'), 'type': namen.get(r.get('alertTypeID'), 'Waarschuwing'), 'text': str(r.get('alertText') or '').strip()} for r in _ruw(at, cid)]
    uit = [r for r in uit if r['text']]
    if len(_WAARSCH) > 300:
        _WAARSCH.clear()
    _WAARSCH[cid] = (time.time(), uit)
    return uit


@api('bd.waarschuwing')
def waarschuwing(c: Ctx, b: dict) -> dict:
    """{companyId}: waarschuwingen van Autotask bij dit bedrijf, per soort."""
    from . import h_autotask as A
    from .rechten import is_directie
    _zet_auth(c)
    at = A._at()
    return {'alerts': _waarschuwingen(at, int(b['companyId']), vers=True), 'types': _types(at), 'canEdit': is_directie(c.staat)}


@api('bd.waarschuwing.opslaan')
def waarschuwing_opslaan(c: Ctx, b: dict) -> dict:
    """{companyId, typeId, text, was}: waarschuwing zetten, wijzigen of (leeg) weghalen. Zelfde recht als het bedrijf wijzigen."""
    from . import h_autotask as A
    from .h_bedrijf import _eis
    _zet_auth(c)
    _eis(c)
    at = A._at()
    cid, soort, tekst = int(b['companyId']), int(b['typeId']), str(b.get('text') or '').strip()
    if len(tekst) > 8000:
        raise ApiFout(f'De waarschuwing is te lang ({len(tekst)} tekens). Autotask bewaart er hooguit 8000.')
    naam = next((t['label'] for t in _types(at) if t['id'] == soort), None)
    if naam is None:
        raise ApiFout('Autotask kent deze soort waarschuwing niet. Open het bedrijf opnieuw.')

    def nu() -> dict | None:
        return next((r for r in _ruw(at, cid) if r.get('alertTypeID') == soort), None)

    def schrijf(methode: str, staart: str = '', body: dict | None = None) -> None:
        try:
            at.req(methode, f'Companies/{cid}/Alerts{staart}', body)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req(methode, f'CompanyAlerts{staart}', body)
    plat = lambda w: str(w or '').replace('\r\n', '\n').strip()   # noqa: E731
    oud = nu()
    if 'was' in b and plat(b.get('was')) != plat((oud or {}).get('alertText')):
        raise ApiFout('Iemand heeft deze waarschuwing intussen gewijzigd. Open het bedrijf opnieuw en kijk eerst wat er nu staat.')
    if plat(tekst) == plat((oud or {}).get('alertText')):
        return {'changed': False}
    try:
        if not tekst:
            schrijf('DELETE', f"/{oud['id']}")
        elif oud:
            schrijf('PATCH', '', {'id': oud['id'], 'alertText': tekst})
        else:
            schrijf('POST', '', {'companyID': cid, 'alertTypeID': soort, 'alertText': tekst})
    finally:
        _WAARSCH.pop(cid, None)
    if plat((nu() or {}).get('alertText')) != plat(tekst):
        raise ApiFout('Autotask heeft de waarschuwing niet overgenomen. Controleer het bedrijf in Autotask.')
    c.L(f"Waarschuwing in Autotask ({naam.lower()}) {'weggehaald' if not tekst else 'gewijzigd' if oud else 'toegevoegd'}.")
    return {'changed': True}
