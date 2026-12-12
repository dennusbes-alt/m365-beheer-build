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

# alleen bij klanten met een vaste telefonie-werkwijze (h_telproc); vinkt zichzelf af als die werkwijze klaar is
TELEFONIE = ('telefonie', 'Telefonie geregeld volgens de vaste procedure (bovenaan in het ticket)')
# alleen bij klanten met de wachtwoordmanager (h_wachtwoord, MyGlue)
MYGLUE_NIEUW = ('myglue', 'MyGlue: medewerker uitgenodigd en in de juiste afdelingen (groepen)')
MYGLUE_UIT = ('myglue', 'MyGlue: medewerker uit de groepen en het MyGlue-account verwijderd')
SERVERKLANT = ('telefonie', 'Serveraccount en thuiswerken (VPN) geregeld volgens de vaste procedure (bovenaan in het ticket)')   # zelfde sleutel: vinkt zichzelf af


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
    body = {'data': {'type': 'flexible_asset_types', 'attributes': {'name': TYPE, 'description': 'Afvinklijst nieuwe medewerker / uit dienst, '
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


def maak(staat, tid: str, soort: str, medewerker: str, gedaan: set, email: str = '', c=None, run_id: str = '') -> dict | None:
    """Afvinklijst aanmaken (ticket + checklist + beschrijving + IT Glue)."""
    from . import h_autotask as A
    klant = (A._klanten().get(tid) or {})
    t_obj = staat.tenants.get(tid)
    s = A._sessie(tid, t_obj.naam if t_obj else '')
    if s.get('mode') == 'auto' and not s.get('ticket'):
        A._auto_ticket(tid)   # eerst het automatische ticket, anders komen er twee
    from . import h_inlog
    with A._auto_lock:
        ticket = s.get('ticket') or h_inlog._ticket_voor(tid, None)
        if not ticket and klant.get('companyId') in (None, ''):
            log.info('Afvinklijst %s: klant niet gekoppeld aan een Autotask-bedrijf; geen ticket', medewerker)
            return None
        at = A._at()
        if not ticket:   # nieuw ticket, en meteen de werksessie: de tijd van deze klus komt erop
            ik, inst = A._ik(at), A._instellingen()
            titel = f"{'Nieuwe medewerker' if soort == 'nieuw' else 'Uit dienst'}: {medewerker}"
            ticket = A._nieuw_ticket(at, int(klant['companyId']), titel, titel, ik, inst)
            with A._wl:
                s['ticket'], s['mode'] = {'id': ticket['id'], 'number': ticket.get('number', ''), 'title': ticket.get('title', ''),
                                          'assignedResourceroleID': ticket.get('assignedResourceroleID')}, 'ticket'
    doel = h_inlog._ticket_voor(tid, None)
    if doel:
        h_inlog.lever(tid, doel)
    if ticket.get('soort') == 'taak':   # een projecttaak heeft geen checklist
        return None
    sjabloon = NIEUW if soort == 'nieuw' else UIT
    try:   # klant met een vaste telefonie-werkwijze: stap erbij en de werkwijze klaarzetten op dit ticket
        from . import h_telproc
        run = h_telproc.begin(soort, ticket['id'], ticket.get('number', ''), klant.get('companyId'), klant.get('name') or '', medewerker, email, run_id=run_id)
        if run:
            if c is not None and run['status'] == 'open' and 'm365' not in run['klaar']:   # stap 1 is net gedaan: zelf controleren of het klopt
                threading.Thread(target=achtergrond_fn(lambda: h_telproc.volg(c, staat, run['id'], email)), daemon=True, name='procedure').start()
            if (run.get('variant') or 'tel') != 'm365':
                sjabloon = [*sjabloon, SERVERKLANT if run.get('variant') == 'server' else TELEFONIE]
            if not h_telproc.open_op_ticket(ticket['id']):   # was al helemaal geregeld
                gedaan = gedaan | {'telefonie'}
    except Exception as e:  # noqa: BLE001
        log.info('Afvinklijst, telefonie-werkwijze: %s', e)
    try:   # klant met de wachtwoordmanager: MyGlue-stap erbij
        from .h_wachtwoord import klant_bij
        if klant_bij(tid, (t_obj.naam if t_obj else '') or klant.get('name') or '')[0]:
            sjabloon = [*sjabloon, MYGLUE_NIEUW if soort == 'nieuw' else MYGLUE_UIT]
    except Exception as e:  # noqa: BLE001
        log.info('Afvinklijst, wachtwoordmanager: %s', e)
    l = {'ticketId': int(ticket['id']), 'ticketNumber': ticket.get('number', ''), 'tid': tid, 'soort': soort, 'medewerker': medewerker,
         'email': email, 'company': klant.get('name') or '', 'org': (t_obj.naam if t_obj else '') or klant.get('name') or '', 'at': datetime.now().isoformat(timespec='minutes'),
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


def h_schoon(naam) -> str:
    from .h_telproc import _schoon   # na uit dienst staat _Archief_ voor de naam
    return _schoon(naam)


def na_actie(staat, tid: str, actie: str, body: dict, data: dict, c=None) -> None:
    """Vanuit server.py na een geslaagde actie: bij nieuwe gebruiker of uit dienst de afvinklijst (achtergrond)."""
    if actie == 'user.create':
        email = str((data or {}).get('upn') or '')
        soort, naam, gedaan = 'nieuw', str(body.get('name') or (data or {}).get('upn') or ''), _gedaan_nieuw(body, data or {})
    elif actie == 'offboard' and not (data or {}).get('confirm'):
        email = ''
        soort, naam, gedaan = 'uit', '', _gedaan_uit(body)
        try:
            u = c.g.get(f"/users/{body['id']}?$select=displayName,userPrincipalName") if c is not None else {}
            email = str((u or {}).get('userPrincipalName') or '')
            naam = h_schoon((u or {}).get('displayName')) or (u or {}).get('userPrincipalName') or str(body.get('id'))
        except Exception:  # noqa: BLE001
            naam = str(body.get('name') or body.get('id') or 'medewerker')
    else:
        return

    def werk():
        try:
            maak(staat, tid, soort, naam, gedaan, email, c, str(body.get('procRun') or ''))
        except Exception as e:  # noqa: BLE001
            log.info('Afvinklijst %s %s: %s', soort, naam, e)
        if body.get('procRun') and c is not None:   # ook als de afvinklijst niet lukte moet de procedure verder kunnen (doet niets als het al loopt of klaar is)
            from . import h_telproc
            h_telproc.volg_als(c, staat, str(body['procRun']), naam, email)
    threading.Thread(target=achtergrond_fn(werk), daemon=True).start()


def _sync_een(at, l: dict) -> bool:
    """Afgevinkt in Autotask zelf: overnemen. Geeft True als er iets veranderde."""
    try:
        r = at.query('TicketChecklistItems', [{'op': 'eq', 'field': 'ticketID', 'value': l['ticketId']}], ['id', 'itemName', 'isCompleted'], 100)
    except ApiFout:
        return False
    per_id = {x['id']: bool(x.get('isCompleted')) for x in r}
    anders = False
    mg = next((i for i in l['items'] if i['key'] == 'myglue' and not i['done']), None)
    if mg and l.get('soort') == 'nieuw' and l.get('email'):
        try:   # uitnodiging geaccepteerd: groepen bijwerken en afvinken
            from .h_wachtwoord import myglue_bijwerken
            if myglue_bijwerken(l.get('tid') or '', l.get('org') or l.get('company') or '', l['email']):
                mg['done'] = anders = True
                if mg.get('atId'):
                    at.req('PATCH', 'TicketChecklistItems', {'id': mg['atId'], 'isCompleted': True})
        except Exception as e:  # noqa: BLE001
            log.info('Afvinklijst MyGlue: %s', e)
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
        if i['key'] == 'telefonie' and b.get('done') and not b.get('vanzelf'):
            from .h_telproc import eis_klaar
            eis_klaar(l['ticketId'])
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


def vink_sleutel(c: Ctx, ticket_id, sleutel: str) -> None:
    """Een stap afvinken op sleutel (bijv. telefonie klaar); geen lijst of al afgevinkt = niets doen."""
    l = _stand().get(str(int(ticket_id)))
    if not l or (sleutel == 'telefonie' and __import__('m365beheer.h_telproc', fromlist=['x']).open_op_ticket(ticket_id)):
        return   # twee medewerkers op een ticket: pas afvinken als de telefonie van allebei klaar is
    n = next((n for n, i in enumerate(l['items']) if i['key'] == sleutel and not i['done']), None)
    if n is not None:
        lijst_vink(c, {'ticketId': ticket_id, 'index': n, 'done': True, 'vanzelf': True})


def heeft_lijst(ticket_ids) -> set:
    try:
        d = _stand()
    except Exception:  # noqa: BLE001
        return set()
    return {int(k) for k in d if int(k) in set(ticket_ids)}
