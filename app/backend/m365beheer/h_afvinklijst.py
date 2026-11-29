"""Afvinklijst bij een nieuwe medewerker of uit dienst melden (v2.43, 'lijst.').

- Na 'user.create' of 'offboard' bij een klant (aangeroepen door server.py, op de achtergrond): ticket (het ticket van de lopende
  werkregistratie, anders een nieuw ticket 'Nieuwe medewerker: X' / 'Uit dienst: X' op jouw naam, dat meteen de werksessie wordt),
  met de stappen als Autotask-checklist (Tickets/{id}/ChecklistItems, terugval TicketChecklistItems) én leesbaar in de
  beschrijving (blok tussen vaste markeringen), en dezelfde lijst in IT Glue bij de klant (eigen type
  'Afvinklijst medewerker (Justdata beheer)'). Wat de app zelf al deed staat direct afgevinkt.
- Afvinken in de app (`lijst.vink`) werkt Autotask, de beschrijving en IT Glue bij. Afvinken in Autotask zelf komt mee bij het
  openen van de lijst in de app en elke 15 minuten (achtergrond) voor open lijsten.
- Stand gedeeld in 'afvinklijsten' (per ticket). Geen namen van medewerkers in de code; de lijststappen zijn algemeen.
NIET getest met een echte Autotask/IT Glue (ChecklistItems-URL, isCompleted, PATCH van de beschrijving).
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from datetime import datetime

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
TYPE = 'Afvinklijst medewerker (Justdata beheer)'
BEGIN, EIND = '=== AFVINKLIJST ===', '=== EINDE AFVINKLIJST ==='
_lock = threading.Lock()
_TYPE: dict = {}
_SYNC: dict = {'gestart': False}

# (sleutel, tekst); de sleutel bepaalt wat de app al automatisch heeft gedaan
NIEUW = [('account', 'Account aangemaakt in Microsoft 365'), ('licentie', 'Licentie(s) toegewezen'), ('groepen', 'Groepen en Teams toegevoegd'),
         ('postvakken', 'Toegang tot gedeelde postvakken'), ('mappen', 'SharePoint-mappen en bestanden toegang gegeven'),
         ('mfa', 'MFA ingesteld en getest met de medewerker'), ('apparaat', 'Laptop/pc klaargezet (Intune/Autopilot) en ingeschreven'),
         ('rmm', 'Apparaat zichtbaar in Datto RMM'), ('backup', 'Back-up (SaaS Protection) actief voor de nieuwe gebruiker'),
         ('autotask', 'Contactpersoon aangemaakt in Autotask'), ('itglue', 'Gegevens bijgewerkt in IT Glue'),
         ('overdracht', 'Inloggegevens veilig overgedragen en eerste aanmelding gecontroleerd')]
UIT = [('blokkeren', 'Aanmelden geblokkeerd'), ('sessies', 'Alle sessies afgemeld en wachtwoord gewijzigd'), ('groepen', 'Uit groepen en Teams verwijderd'),
       ('postvak', 'Postvak omgezet naar gedeeld postvak / toegang geregeld'), ('doorsturen', 'Automatisch antwoord of doorsturen ingesteld (indien gewenst)'),
       ('onedrive', 'OneDrive-bestanden overgedragen of bewaard'), ('licentie', 'Licentie(s) verwijderd (en opgezegd indien niet meer nodig)'),
       ('mfa', 'MFA-methoden verwijderd'), ('apparaten', 'Apparaten ingeleverd, gewist of opnieuw ingericht'),
       ('backup', 'Back-up van de gebruiker behouden of gestopt volgens afspraak'), ('autotask', 'Contactpersoon in Autotask op inactief'),
       ('itglue', 'IT Glue bijgewerkt (accounts, apparaten, wachtwoorden)')]


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('afvinklijsten', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _bewaar(d: dict) -> None:
    # afgeronde lijsten na 90 dagen opruimen
    grens = datetime.now().timestamp() - 90 * 86400
    d = {k: v for k, v in d.items() if not (all(i['done'] for i in v['items']) and datetime.fromisoformat(v['at']).timestamp() < grens)}
    GEDEELD.schrijf_raw('afvinklijsten', json.dumps(d, separators=(',', ':')))


def _gedaan_nieuw(b: dict, res: dict) -> set:
    g = {'account'}
    if b.get('skus') or b.get('licenses'):
        g.add('licentie')
    if b.get('groups'):
        g.add('groepen')
    if b.get('sharedRights') or b.get('shared'):
        g.add('postvakken')
    return g


def _gedaan_uit(b: dict) -> set:
    g = set()
    if b.get('block'):
        g.add('blokkeren')
    if b.get('block') or b.get('revoke'):
        g.add('sessies')
    if b.get('groups'):
        g.add('groepen')
    if b.get('shared'):
        g.add('postvak')
    if b.get('licenses'):
        g.add('licentie')
    return g


def _tekstblok(l: dict) -> str:
    kop = {'nieuw': 'NIEUWE MEDEWERKER', 'uit': 'UIT DIENST'}[l['soort']]
    regels = [BEGIN, f"{kop}: {l['medewerker']} ({sum(1 for i in l['items'] if i['done'])}/{len(l['items'])} gedaan)"]
    regels += [f"[{'x' if i['done'] else ' '}] {i['tekst']}" for i in l['items']]
    return '\n'.join(regels + [EIND])


def _beschrijving(at, l: dict) -> None:
    t = at.req('GET', f"Tickets/{l['ticketId']}").get('item') or {}
    oud = str(t.get('description') or '')
    oud = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(EIND), '', oud, flags=re.S).strip()
    nieuw = (_tekstblok(l) + ('\n\n' + oud if oud else ''))[:7900]   # bovenaan: direct zichtbaar in het ticket
    at.req('PATCH', 'Tickets', {'id': l['ticketId'], 'description': nieuw})


def _ig_type() -> str:
    from . import h_itglue as IG
    if _TYPE.get('id'):
        return _TYPE['id']
    for t in IG._alle('/flexible_asset_types'):
        if (t.get('attributes') or {}).get('name') == TYPE:
            _TYPE['id'] = t['id']
            return t['id']
    velden = [('Titel', 'Text', True, True), ('Medewerker', 'Text', True, True), ('Soort', 'Text', True, True), ('Ticket', 'Text', False, True),
              ('Status', 'Text', False, True), ('Afvinklijst', 'Textbox', True, False)]
    body = {'data': {'type': 'flexible_asset_types', 'attributes': {'name': TYPE, 'description': 'Afvinklijst nieuwe medewerker / uit dienst (Justdata beheer), '
                                                                     'gesynchroniseerd met het Autotask-ticket.', 'icon': 'check-square', 'show-in-menu': True, 'enabled': True},
                     'relationships': {'flexible_asset_fields': {'data': [
                         {'type': 'flexible_asset_fields', 'attributes': {'order': i + 1, 'name': n, 'kind': k, 'required': req, 'show-in-list': lijst, 'use-for-title': i == 0}}
                         for i, (n, k, req, lijst) in enumerate(velden)]}}}}
    _TYPE['id'] = (IG._req('POST', '/flexible_asset_types', body=body).get('data') or {}).get('id')
    return _TYPE['id']


def _itglue(l: dict) -> None:
    from . import h_itglue as IG
    if IG._sleutel() is None:
        return
    klaar = sum(1 for i in l['items'] if i['done'])
    traits = {'titel': f"{'Nieuwe medewerker' if l['soort'] == 'nieuw' else 'Uit dienst'}: {l['medewerker']}"[:250], 'medewerker': l['medewerker'][:250],
              'soort': 'Nieuwe medewerker' if l['soort'] == 'nieuw' else 'Uit dienst', 'ticket': l.get('ticketNumber') or '',
              'status': f"{klaar}/{len(l['items'])} gedaan" + (' (afgerond)' if klaar == len(l['items']) else ''),
              'afvinklijst': '<ul>' + ''.join(f"<li>{'&#9745;' if i['done'] else '&#9744;'} {html.escape(i['tekst'])}</li>" for i in l['items']) + '</ul>'}
    if l.get('igId'):
        try:
            IG._req('PATCH', f"/flexible_assets/{l['igId']}", body={'data': {'type': 'flexible-assets', 'attributes': {'traits': traits}}})
            return
        except ApiFout as e:
            if e.status not in (404,):
                raise
    org = IG._organisatie(l['org']) if l.get('org') else None
    if not org:
        log.info('Afvinklijst: geen IT Glue-organisatie voor %s', l.get('org'))
        return
    r = IG._req('POST', '/flexible_assets', body={'data': {'type': 'flexible-assets', 'attributes': {
        'organization-id': org['id'], 'flexible-asset-type-id': _ig_type(), 'traits': traits}}})
    l['igId'] = (r.get('data') or {}).get('id')
    l['igUrl'] = ((r.get('data') or {}).get('attributes') or {}).get('resource-url') or ''


def _post_item(at, tid: int, body: dict) -> int | None:
    try:
        r = at.req('POST', f'Tickets/{tid}/ChecklistItems', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        r = at.req('POST', 'TicketChecklistItems', body)
    return (r or {}).get('itemId')


def _intern(at) -> int | None:
    """Zichtbaarheid 'alleen intern' van ticketnotities (op label), anders None (dan de standaard uit de instellingen)."""
    try:
        for p in at.picklists('TicketNotes').get('publish', []):
            if __import__('re').search(r'internal only|alleen intern|^internal$', str(p.get('label') or ''), __import__('re').I):
                return int(p['value'])
    except (ApiFout, TypeError, ValueError):
        pass
    return None


def inlog_notitie(at, ticket_id: int, inlog: dict, inst: dict) -> None:
    """Inloggegevens van de nieuwe gebruiker als interne notitie op het ticket (om te kopiëren naar de klant). Nooit in het logboek."""
    from . import h_autotask as A
    regels = ['Inloggegevens nieuwe medewerker (intern; kopieer dit naar de klant):', '',
              f"Naam: {inlog.get('naam') or ''}",
              f"Gebruikersnaam: {inlog.get('upn') or ''}",
              f"E-mailadres: {inlog.get('upn') or ''}"]
    if inlog.get('password'):
        regels.append(f"Tijdelijk wachtwoord: {inlog['password']}")
        regels.append('Bij de eerste aanmelding moet het wachtwoord worden gewijzigd.' if inlog.get('force') else 'Wachtwoord hoeft bij de eerste aanmelding niet gewijzigd te worden.')
    regels += ['', 'Aanmelden: https://www.office.com (of in Outlook / Teams met het e-mailadres hierboven).']
    if inlog.get('licenses'):
        regels.append(f"Licentie(s) toegewezen: {inlog['licenses']}")
    vis = _intern(at)
    A._notitie(at, int(ticket_id), f"Inloggegevens: {inlog.get('naam') or inlog.get('upn')}", '\n'.join(regels), {**inst, **({'publish': vis} if vis else {})})


def maak(staat, tid: str, soort: str, medewerker: str, gedaan: set, inlog: dict | None = None) -> dict | None:
    """Afvinklijst aanmaken (ticket + checklist + beschrijving + IT Glue)."""
    from . import h_autotask as A
    klant = (A._klanten().get(tid) or {})
    if klant.get('companyId') in (None, ''):
        log.info('Afvinklijst %s: klant niet gekoppeld aan een Autotask-bedrijf; geen ticket', medewerker)
        return None
    at = A._at()
    t_obj = staat.tenants.get(tid)
    s = A._sessie(tid, t_obj.naam if t_obj else '')
    ik, inst = A._ik(at), A._instellingen()
    ticket = s.get('ticket')
    if not ticket:   # nieuw ticket, en meteen de werksessie: de tijd van deze klus komt erop
        titel = f"{'Nieuwe medewerker' if soort == 'nieuw' else 'Uit dienst'}: {medewerker}"
        ticket = A._nieuw_ticket(at, int(klant['companyId']), titel, titel, ik, inst)
        with A._wl:
            s['ticket'], s['mode'] = {'id': ticket['id'], 'number': ticket.get('number', ''), 'title': ticket.get('title', ''),
                                      'assignedResourceroleID': ticket.get('assignedResourceroleID')}, 'ticket'
    if inlog:
        try:
            inlog_notitie(at, int(ticket['id']), inlog, inst)
            log.info('Inloggegevens van %s als interne notitie op ticket %s', inlog.get('upn'), ticket.get('number', ''))
        except ApiFout as e:
            log.info('Inloggegevens niet op het ticket gezet (%s)', str(e)[:160])
    sjabloon = NIEUW if soort == 'nieuw' else UIT
    l = {'ticketId': int(ticket['id']), 'ticketNumber': ticket.get('number', ''), 'tid': tid, 'soort': soort, 'medewerker': medewerker,
         'company': klant.get('name') or '', 'org': (t_obj.naam if t_obj else '') or klant.get('name') or '', 'at': datetime.now().isoformat(timespec='minutes'),
         'items': [{'key': k, 'tekst': tekst, 'done': k in gedaan, 'atId': None} for k, tekst in sjabloon]}
    for n, i in enumerate(l['items']):
        try:
            i['atId'] = _post_item(at, l['ticketId'], {'ticketID': l['ticketId'], 'itemName': i['tekst'][:255], 'isCompleted': i['done'], 'position': n + 1,
                                                       'isImportant': False})
        except ApiFout as e:
            log.info('Afvinklijst: checklistregel niet in Autotask (%s)', e)
    try:
        _beschrijving(at, l)
    except ApiFout as e:
        log.info('Afvinklijst: beschrijving niet bijgewerkt (%s)', e)
    try:
        _itglue(l)
    except ApiFout as e:
        log.info('Afvinklijst: IT Glue niet bijgewerkt (%s)', e)
    with _lock:
        d = _stand(True)
        d[str(l['ticketId'])] = l
        _bewaar(d)
    log.info('Afvinklijst %s voor %s op ticket %s (%s/%s al gedaan)', soort, medewerker, l['ticketNumber'], len(gedaan), len(l['items']))
    _start_sync()
    return l


def na_actie(staat, tid: str, actie: str, body: dict, data: dict, c=None) -> None:
    """Vanuit server.py na een geslaagde actie: bij nieuwe gebruiker of uit dienst de afvinklijst (achtergrond)."""
    inlog = None
    if actie == 'user.create':
        soort, naam, gedaan = 'nieuw', str(body.get('name') or (data or {}).get('upn') or ''), _gedaan_nieuw(body, data or {})
        upn = str((data or {}).get('upn') or (f"{body.get('alias')}@{body.get('domain')}" if body.get('alias') and body.get('domain') else '')).lower()
        skus = [x for x in (body.get('skus') or ([body['sku']] if body.get('sku') else [])) if x]
        inlog = {'naam': str(body.get('name') or ''), 'upn': upn, 'password': str(body.get('password') or ''), 'force': bool(body.get('force')),
                 'licenses': len(skus)}
    elif actie == 'offboard' and not (data or {}).get('confirm'):
        soort, naam, gedaan = 'uit', '', _gedaan_uit(body)
        try:
            u = c.g.get(f"/users/{body['id']}?$select=displayName,userPrincipalName") if c is not None else {}
            naam = (u or {}).get('displayName') or (u or {}).get('userPrincipalName') or str(body.get('id'))
        except Exception:  # noqa: BLE001
            naam = str(body.get('name') or body.get('id') or 'medewerker')
    else:
        return

    def werk():
        try:
            maak(staat, tid, soort, naam, gedaan, inlog)
        except Exception as e:  # noqa: BLE001
            log.info('Afvinklijst %s %s: %s', soort, naam, e)
    threading.Thread(target=achtergrond_fn(werk), daemon=True).start()


def _sync_een(at, l: dict) -> bool:
    """Afgevinkt in Autotask zelf: overnemen. Geeft True als er iets veranderde."""
    try:
        r = at.query('TicketChecklistItems', [{'op': 'eq', 'field': 'ticketID', 'value': l['ticketId']}], ['id', 'itemName', 'isCompleted'], 100)
    except ApiFout:
        return False
    per_id = {x['id']: bool(x.get('isCompleted')) for x in r}
    anders = False
    for i in l['items']:
        if i.get('atId') in per_id and per_id[i['atId']] != i['done']:
            i['done'] = per_id[i['atId']]
            anders = True
    if anders:
        try:
            _beschrijving(at, l)
            _itglue(l)
        except ApiFout as e:
            log.info('Afvinklijst sync: %s', e)
    return anders


def _start_sync() -> None:
    if _SYNC['gestart']:
        return
    _SYNC['gestart'] = True

    def lus():
        from . import h_autotask as A
        while True:
            time.sleep(900)
            try:
                at = A._at()
                with _lock:
                    d = _stand()
                gewijzigd = {k for k, l in d.items() if not all(i['done'] for i in l['items']) and _sync_een(at, l)}
                anders = bool(gewijzigd)
                if anders:
                    with _lock:   # alleen de gewijzigde lijsten over de verse stand heen
                        vers = _stand(True)
                        vers.update({k: v for k, v in d.items() if k in gewijzigd})
                        _bewaar(vers)
            except Exception as e:  # noqa: BLE001
                log.info('Afvinklijst sync: %s', e)
    threading.Thread(target=achtergrond_fn(lus), daemon=True).start()


@api('lijst.ticket')
def lijst_ticket(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    with _lock:
        d = _stand()
    l = d.get(str(int(b['ticketId'])))
    if not l:
        return {'list': None}
    if _sync_een(A._at(), l):
        with _lock:
            d2 = _stand(True)
            d2[str(l['ticketId'])] = l
            _bewaar(d2)
    return {'list': l}


@api('lijst.vink')
def lijst_vink(c: Ctx, b: dict) -> dict:
    """{ticketId, index, done}: één stap (on)afvinken; Autotask, beschrijving en IT Glue gaan mee."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    with _lock:
        d = _stand(True)
        l = d.get(str(int(b['ticketId'])))
        if not l:
            raise ApiFout('Geen afvinklijst bij dit ticket.')
        i = l['items'][int(b['index'])]
        i['done'] = bool(b.get('done'))
        _bewaar(d)
    if i.get('atId'):
        try:
            at.req('PATCH', f"Tickets/{l['ticketId']}/ChecklistItems", {'id': i['atId'], 'isCompleted': i['done']})
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'TicketChecklistItems', {'id': i['atId'], 'isCompleted': i['done']})
    fout = []
    for stap, fn in (('beschrijving', lambda: _beschrijving(at, l)), ('IT Glue', lambda: _itglue(l))):
        try:
            fn()
        except ApiFout as e:
            fout.append(f'{stap}: {str(e)[:100]}')
    with _lock:
        d = _stand(True)
        d[str(l['ticketId'])] = l
        _bewaar(d)
    c.L(f"Afvinklijst {l['medewerker']}: '{i['tekst']}' {'afgevinkt' if i['done'] else 'weer open'}.")
    return {'list': l, 'errors': fout}


def heeft_lijst(ticket_ids) -> set:
    try:
        d = _stand()
    except Exception:  # noqa: BLE001
        return set()
    return {int(k) for k in d if int(k) in set(ticket_ids)}
