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
NIEUW = [('aanvraag', 'Aanvraag gecontroleerd: bevoegde aanvrager, datum in dienst en alle gegevens compleet'), ('account', 'Account aangemaakt in Microsoft 365'), ('licentie', 'Licentie(s) toegewezen'), ('groepen', 'Groepen en Teams toegevoegd'),
         ('postvakken', 'Toegang tot gedeelde postvakken'), ('mappen', 'SharePoint-mappen en bestanden toegang gegeven'),
         ('mfa', 'MFA ingesteld en getest met de medewerker'), ('apparaat', 'Laptop/pc klaargezet (Intune/Autopilot) en ingeschreven'),
         ('rmm', 'Apparaat zichtbaar in Datto RMM'), ('backup', 'Back-up (SaaS Protection) actief voor de nieuwe gebruiker'),
         ('autotask', 'Contactpersoon aangemaakt in Autotask'), ('itglue', 'Gegevens bijgewerkt in IT Glue'),
         ('overdracht', 'Inloggegevens veilig overgedragen en eerste aanmelding gecontroleerd'),
         ('contract', 'Licentie en diensten verwerkt op het contract (Ready to Invoice)'), ('klant', 'Eindcontrole gedaan en klant geïnformeerd')]
UIT = [('aanvraag', 'Aanvraag gecontroleerd: bevoegde aanvrager, datum uit dienst en instructies voor postvak en bestanden'), ('blokkeren', 'Aanmelden geblokkeerd'), ('sessies', 'Alle sessies afgemeld en wachtwoord gewijzigd'), ('groepen', 'Uit groepen en Teams verwijderd'),
       ('postvak', 'Postvak omgezet naar gedeeld postvak / toegang geregeld'), ('doorsturen', 'Automatisch antwoord of doorsturen ingesteld (indien gewenst)'),
       ('onedrive', 'OneDrive-bestanden overgedragen of bewaard'), ('licentie', 'Licentie(s) verwijderd (en opgezegd indien niet meer nodig)'),
       ('mfa', 'MFA-methoden verwijderd'), ('apparaten', 'Apparaten ingeleverd, gewist of opnieuw ingericht'),
       ('backup', 'Back-up van de gebruiker behouden of gestopt volgens afspraak'), ('autotask', 'Contactpersoon in Autotask op inactief'),
       ('itglue', 'IT Glue bijgewerkt (accounts, apparaten, wachtwoorden)'),
       ('contract', 'Licentie en diensten verwerkt op het contract (Ready to Invoice)'), ('klant', 'Eindcontrole gedaan en klant geïnformeerd')]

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
    if isinstance(res.get('gedaan'), list):   # M6: user.create zegt zelf wat helemaal gelukt is
        return set(res['gedaan'])
    if res.get('problems'):   # oude vorm met problemen: alleen het account
        return {'account'}
    g = {'account'}
    if b.get('skus') or b.get('licenses'):
        g.add('licentie')
    if b.get('groups'):
        g.add('groepen')
    if b.get('shared'):
        g.add('postvakken')
    return g


def _gedaan_uit(b: dict, res: dict | None = None) -> set:
    """M6: alleen wat echt gelukt is. Samengestelde stappen ('sessies afgemeld en wachtwoord gewijzigd', 'licenties verwijderd en opgezegd')
    vinkt de app niet zelf af: het tweede deel doet de app niet bij uit dienst."""
    if isinstance((res or {}).get('gedaan'), list):
        return set(res['gedaan'])
    g = set()
    if b.get('block'):
        g.add('blokkeren')
    if b.get('groups'):
        g.add('groepen')
    if b.get('shared'):
        g.add('postvak')
    return g


def _tekstblok(l: dict) -> str:
    kop = {'nieuw': 'NIEUWE MEDEWERKER', 'uit': 'UIT DIENST'}[l['soort']]
    regels = [BEGIN, f"{kop}: {l['medewerker']} ({sum(1 for i in l['items'] if i['done'])}/{len(l['items'])} gedaan)"]
    from .h_inuit import regels as _aanvraag
    regels += _aanvraag(l)
    regels += [f"[{'-' if i.get('nvt') else 'x' if i['done'] else ' '}] {i['tekst']}" + (f" (n.v.t.: {i['nvt']})" if i.get('nvt') else '') for i in l['items']]
    return '\n'.join(regels + [EIND])


def _van_ticket(d: dict, ticket_id) -> list[tuple[str, dict]]:
    """M7: alle afvinklijsten op een ticket (een per medewerker), oudste eerst. Elke lijst kent zijn eigen sleutel ('key')."""
    t = int(ticket_id)
    uit = []
    for k, l in d.items():
        try:
            if int(l.get('ticketId') or 0) == t:
                l.setdefault('key', k)
                uit.append((k, l))
        except (TypeError, ValueError):
            continue
    return sorted(uit, key=lambda kl: str(kl[1].get('at') or ''))


def _zelfde(l: dict, soort: str, medewerker: str, email: str) -> bool:
    if l.get('soort') != soort:
        return False
    if email and l.get('email'):
        return str(l['email']).lower() == email.lower()
    a, z = str(l.get('medewerker') or '').lower().split(), str(medewerker or '').lower().split()
    if a == z:
        return True
    # uit het aanvraagformulier, nog zonder account: dezelfde voor- en achternaam is genoeg (tussenvoegsel of tweede naam verschilt soms)
    return bool(l.get('aanvraag') and a and z and a[0] == z[0] and a[-1] == z[-1])


def _beschrijving(at, l: dict, alle: list | None = None) -> None:
    """Afvinklijst bovenaan de ticketbeschrijving. M7: staan er meer medewerkers op een ticket, dan een blok per medewerker."""
    if alle is None:
        alle = [x for _, x in _van_ticket(_stand(), l['ticketId'])]
    alle = [l if x.get('key') == l.get('key') else x for x in alle]
    if not any(x.get('key') == l.get('key') for x in alle):
        alle.append(l)
    t = at.req('GET', f"Tickets/{l['ticketId']}").get('item') or {}
    oud = str(t.get('description') or '')
    oud = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(EIND), '', oud, flags=re.S).strip()
    blok = '\n\n'.join(_tekstblok(x) for x in alle)
    nieuw = (blok + ('\n\n' + oud if oud else ''))[:7900]   # bovenaan: direct zichtbaar in het ticket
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
              'afvinklijst': '<ul>' + ''.join(f"<li>{'&#8212;' if i.get('nvt') else '&#9745;' if i['done'] else '&#9744;'} {html.escape(i['tekst'])}{' (n.v.t.: ' + html.escape(i['nvt']) + ')' if i.get('nvt') else ''}</li>" for i in l['items']) + '</ul>'}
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


def _patch_item(at, l: dict, body: dict) -> None:
    try:
        at.req('PATCH', f"Tickets/{l['ticketId']}/ChecklistItems", body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('PATCH', 'TicketChecklistItems', body)


def _deels_klaar(l: dict) -> list[int]:
    """M16: 'Alle sessies afgemeld en wachtwoord gewijzigd' is klaar als beide delen gedaan zijn (uit dienst + nieuw wachtwoord)."""
    deels = set(l.get('deels') or [])
    if {'sessies:afgemeld', 'sessies:wachtwoord'} <= deels:
        return [n for n, i in enumerate(l['items']) if i['key'] == 'sessies' and not i['done']]
    return []


def _bewaar_lijst(l: dict) -> None:
    with _lock:
        d = _stand(True)
        d[l['key']] = l
        _bewaar(d)


def _bijwerken(at, l: dict, gedaan: set, deels: list | None = None) -> dict:
    """M7/M11: dezelfde medewerker opnieuw op dit ticket (bijv. uit dienst opnieuw uitgevoerd na een fout): wat nu gelukt is erbij
    afvinken, nooit iets terug openzetten en niets dubbel aanmaken."""
    l['deels'] = sorted(set(l.get('deels') or []) | set(deels or []))
    nu = {n for n, i in enumerate(l['items']) if i['key'] in gedaan and not i['done']} | set(_deels_klaar(l))
    if not nu:   # niets nieuws af te vinken (bijv. alleen het eerste deel van een samengestelde stap): alleen de stand bewaren
        _bewaar_lijst(l)
        return l
    for n in sorted(nu):
        i = l['items'][n]
        i['done'] = True
        if i.get('atId'):
            try:
                _patch_item(at, l, {'id': i['atId'], 'isCompleted': True})
            except ApiFout as e:
                log.info('Afvinklijst: checklistregel niet bijgewerkt (%s)', e)
    for stap, fn in (('beschrijving', lambda: _beschrijving(at, l)), ('IT Glue', lambda: _itglue(l))):
        try:
            fn()
        except ApiFout as e:
            log.info('Afvinklijst %s niet bijgewerkt (%s)', stap, e)
    _bewaar_lijst(l)
    log.info('Afvinklijst %s voor %s op ticket %s bijgewerkt (%s erbij afgevinkt)', l['soort'], l['medewerker'], l.get('ticketNumber'), len(nu))
    return l


def maak(staat, tid: str, soort: str, medewerker: str, gedaan: set, email: str = '', c=None, run_id: str = '', deels: list | None = None) -> dict | None:
    """Afvinklijst aanmaken (ticket + checklist + beschrijving + IT Glue). M7: een lijst per medewerker op het ticket."""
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
        if not ticket:   # v2.170: er ligt al een aanvraag voor deze medewerker: dat ticket gebruiken
            ticket = _aanvraag_ticket(at, tid, soort, medewerker, email)
            if ticket:
                with A._wl:
                    s['ticket'], s['mode'] = ticket, 'ticket'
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
    with _lock:
        d = _stand(True)
    bestaand = _van_ticket(d, ticket['id'])
    zelf = next((x for _, x in bestaand if _zelfde(x, soort, medewerker, email)), None)
    if zelf:   # M7: deze medewerker heeft al een lijst op dit ticket: bijwerken in plaats van een tweede (of de andere overschrijven)
        if email and not zelf.get('email'):
            zelf['email'] = email
        if zelf.get('aanvraag') is not None and not zelf.get('extra'):   # lijst uit het aanvraagformulier: nu pas de stappen die bij deze klant horen
            erbij, gedaan = _extra_stappen(staat, tid, c, soort, ticket, klant, t_obj, medewerker, email, run_id, gedaan)
            _stappen_erbij(at, zelf, erbij, gedaan)
        return _bijwerken(at, zelf, gedaan, deels)
    erbij, gedaan = _extra_stappen(staat, tid, c, soort, ticket, klant, t_obj, medewerker, email, run_id, gedaan)
    l = {'tid': tid, 'soort': soort, 'medewerker': medewerker, 'email': email, 'company': klant.get('name') or '', 'extra': True,
         'org': (t_obj.naam if t_obj else '') or klant.get('name') or '', 'deels': sorted(set(deels or []))}
    return _aanmaken(at, l, ticket, bestaand, [*(NIEUW if soort == 'nieuw' else UIT), *erbij], gedaan)


def _aanvraag_ticket(at, tid: str, soort: str, medewerker: str, email: str) -> dict | None:
    for l in _stand(True).values():
        if l.get('aanvraag') is None or l.get('tid') != tid or not _zelfde(l, soort, medewerker, email) or any(i['done'] for i in l['items'] if i['key'] in ('account', 'blokkeren')):
            continue
        try:
            t = at.req('GET', f"Tickets/{l['ticketId']}").get('item') or {}
            from .h_servicedesk import afgerond_statussen
            if t.get('id') and str(t.get('status')) not in {str(x) for x in afgerond_statussen(at)}:
                return {'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'assignedResourceroleID': t.get('assignedResourceRoleID') or t.get('assignedResourceroleID')}
        except ApiFout as e:
            log.info('Afvinklijst: ticket van de aanvraag niet gevonden (%s)', e)
    return None


def _extra_stappen(staat, tid, c, soort, ticket, klant, t_obj, medewerker, email, run_id, gedaan) -> tuple[list, set]:
    """Stappen die alleen bij deze klant horen (vaste werkwijze, wachtwoordmanager) en de stappen die daardoor al klaar zijn."""
    sjabloon = []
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
    if soort == 'nieuw':   # klant met een beheerde e-mailhandtekening
        from .h_inuit import HT_STAP, _ht
        if _ht(staat, tid, (t_obj.naam if t_obj else '') or klant.get('name') or '')[0]:
            sjabloon = [*sjabloon, HT_STAP]
    return sjabloon, gedaan


def _stappen_erbij(at, l: dict, erbij: list, gedaan: set, klaar: bool = True) -> None:
    for k, tekst in erbij:
        if any(i['key'] == k for i in l['items']):
            continue
        i = {'key': k, 'tekst': tekst, 'done': k in gedaan, 'atId': None}
        try:
            i['atId'] = _post_item(at, l['ticketId'], {'ticketID': l['ticketId'], 'itemName': ((f"{l['medewerker']}: " if l.get('metNaam') else '') + tekst)[:255],
                                                       'isCompleted': i['done'], 'position': len(l['items']) + 1, 'isImportant': False})
        except ApiFout as e:
            log.info('Afvinklijst: checklistregel niet in Autotask (%s)', e)
        l['items'].append(i)
    l['extra'] = klaar


def van_aanvraag(c, at, t: dict, soort: str, medewerker: str, email: str, zet: dict, key: str, tid: str) -> dict:
    """Het aanvraagformulier (h_inuit): lijst op dit ticket maken, of de bestaande aanvullen."""
    from .h_inuit import HT_STAP, ontbreekt
    from .h_management import _in
    bestaand = _van_ticket(_stand(True), t['id'])
    l = next((x for _, x in bestaand if (key and x.get('key') == key) or (not key and _zelfde(x, soort, medewerker, email))), None)
    if l and l['soort'] != soort:
        raise ApiFout('Deze lijst is voor ' + ('in dienst' if l['soort'] == 'nieuw' else 'uit dienst') + '. Maak voor de andere aanvraag een nieuwe lijst.')
    if not l:
        naam = next((x.get('companyName') or '' for x in _in(at, 'Companies', {t['companyID']}, ['id', 'companyName'])), '') if t.get('companyID') is not None else ''
        l = {'tid': tid, 'soort': soort, 'medewerker': medewerker, 'email': email, 'company': naam, 'org': naam, 'deels': [], **zet}
        af = {'aanvraag'} if not ontbreekt(l) else set()
        return _aanmaken(at, l, {'id': t['id'], 'number': t.get('ticketNumber') or ''}, bestaand, [*(NIEUW if soort == 'nieuw' else UIT), *([HT_STAP] if zet.get('ht') is not None else [])], af)
    l.update({**zet, 'medewerker': medewerker, 'email': email or l.get('email') or ''})
    if zet.get('ht') is not None:   # de klant heeft (inmiddels) een beheerde handtekening
        _stappen_erbij(at, l, [HT_STAP], set(), klaar=bool(l.get('extra')))
    i = next((x for x in l['items'] if x['key'] == 'aanvraag'), None)
    if i and not i.get('nvt'):
        i['done'] = not ontbreekt(l)
        if i.get('atId'):
            try:
                _patch_item(at, l, {'id': i['atId'], 'isCompleted': i['done']})
            except ApiFout as e:
                log.info('Afvinklijst: aanvraag niet bijgewerkt in Autotask (%s)', e)
    _bewaar_lijst(l)
    for stap, fn in (('beschrijving', lambda: _beschrijving(at, l)), ('IT Glue', lambda: _itglue(l))):
        try:
            fn()
        except ApiFout as e:
            log.info('Afvinklijst %s niet bijgewerkt (%s)', stap, e)
    _bewaar_lijst(l)
    return l


def _aanmaken(at, l: dict, ticket: dict, bestaand: list, sjabloon: list, gedaan: set) -> dict:
    """De lijst op het ticket zetten: Autotask-checklist, ticketbeschrijving, IT Glue en de gedeelde stand."""
    medewerker, soort, d = l['medewerker'], l['soort'], _stand(True)
    sleutel, n = str(int(ticket['id'])), 1
    while sleutel in d:   # M7: tweede medewerker op hetzelfde ticket: eigen sleutel
        n += 1
        sleutel = f"{int(ticket['id'])}-{n}"
    l = {**l, 'key': sleutel, 'ticketId': int(ticket['id']), 'ticketNumber': ticket.get('number', ''), 'at': datetime.now().isoformat(timespec='minutes'), 'metNaam': bool(bestaand),
         'items': [{'key': k, 'tekst': tekst, 'done': k in gedaan, 'atId': None} for k, tekst in sjabloon]}
    for n_ in _deels_klaar(l):
        l['items'][n_]['done'] = True
    if bestaand:   # M7: in Autotask staan dan twee keer dezelfde regels: de naam van de medewerker ervoor, ook bij de eerdere lijst(en)
        for _, x in bestaand:
            if x.get('metNaam'):
                continue
            for i in x['items']:
                if i.get('atId'):
                    try:
                        _patch_item(at, x, {'id': i['atId'], 'itemName': f"{x['medewerker']}: {i['tekst']}"[:255]})
                    except ApiFout as e:
                        log.info('Afvinklijst: naam bij checklistregel niet gezet (%s)', e)
            x['metNaam'] = True
    for n_, i in enumerate(l['items']):
        try:
            i['atId'] = _post_item(at, l['ticketId'], {'ticketID': l['ticketId'], 'itemName': ((f"{medewerker}: " if bestaand else '') + i['tekst'])[:255],
                                                       'isCompleted': i['done'], 'position': len(bestaand) * 20 + n_ + 1, 'isImportant': False})
        except ApiFout as e:
            log.info('Afvinklijst: checklistregel niet in Autotask (%s)', e)
    try:
        _beschrijving(at, l, [x for _, x in bestaand] + [l])
    except ApiFout as e:
        log.info('Afvinklijst: beschrijving niet bijgewerkt (%s)', e)
    try:
        _itglue(l)
    except ApiFout as e:
        log.info('Afvinklijst: IT Glue niet bijgewerkt (%s)', e)
    with _lock:
        d = _stand(True)
        for _, x in bestaand:   # metNaam van de eerdere lijsten bewaren (zonder hun afvinkstand te overschrijven)
            if x['key'] in d:
                d[x['key']]['metNaam'] = True
        d[sleutel] = l
        _bewaar(d)
    log.info('Afvinklijst %s voor %s op ticket %s (%s/%s al gedaan%s)', soort, medewerker, l['ticketNumber'], sum(1 for i in l['items'] if i['done']), len(l['items']),
             f', {len(bestaand) + 1}e medewerker op dit ticket' if bestaand else '')
    _start_sync()
    return l


def h_schoon(naam) -> str:
    from .h_telproc import _schoon   # na uit dienst staat _Archief_ voor de naam
    return _schoon(naam)


def na_actie(staat, tid: str, actie: str, body: dict, data: dict, c=None) -> None:
    """Vanuit server.py na een geslaagde actie: bij nieuwe gebruiker of uit dienst de afvinklijst (achtergrond)."""
    deels: list = []
    if actie == 'user.create':
        email = str((data or {}).get('upn') or '')
        soort, naam, gedaan = 'nieuw', str(body.get('name') or (data or {}).get('upn') or ''), _gedaan_nieuw(body, data or {})
    elif actie == 'offboard' and not (data or {}).get('confirm'):
        email = ''
        soort, naam, gedaan = 'uit', '', _gedaan_uit(body, data or {})
        if (data or {}).get('afgemeld'):
            deels = ['sessies:afgemeld']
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
            maak(staat, tid, soort, naam, gedaan, email, c, str(body.get('procRun') or ''), deels)
        except Exception as e:  # noqa: BLE001
            log.info('Afvinklijst %s %s: %s', soort, naam, e)
        if body.get('procRun') and c is not None:   # ook als de afvinklijst niet lukte moet de procedure verder kunnen (doet niets als het al loopt of klaar is)
            from . import h_telproc
            h_telproc.volg_als(c, staat, str(body['procRun']), naam, email)
    threading.Thread(target=achtergrond_fn(werk), daemon=True).start()


# M16: stappen die de app later uitvoert vinken de afvinklijst van die medewerker af: actie -> (soort lijst, stap of deel van een stap)
VERVOLG = {'user.mfareset': ('uit', 'mfa'), 'user.password': ('uit', 'sessies:wachtwoord'),
           'spm.onboard': ('nieuw', 'mappen'), 'spm.zoals': ('nieuw', 'mappen'), 'spm.grant': ('nieuw', 'mappen')}


def _helemaal_gelukt(actie: str, data) -> bool:
    """Alleen afvinken als alles lukte: een map die niet lukte of een MFA-methode die bleef staan moet nog gedaan worden."""
    d = data if isinstance(data, dict) else {}
    if d.get('errors') or d.get('failed') or d.get('skipped'):
        return False
    return not (actie == 'spm.zoals' and not d.get('folders')) and not (actie == 'spm.onboard' and not d.get('done'))


def _wie_vervolg(c, actie: str, body: dict) -> list[str]:
    if actie == 'spm.onboard':
        return [str(body.get('upn') or '')]
    if actie == 'spm.zoals':
        return [str(body.get('toUpn') or '')]
    if actie == 'spm.grant':
        return [str(p.get('upn') or '') for p in body.get('principals') or [] if isinstance(p, dict)]
    u = c.g.get(f"/users/{body['id']}?$select=userPrincipalName") if c is not None and body.get('id') else {}
    return [str((u or {}).get('userPrincipalName') or '')]


def na_vervolg(staat, tid: str, actie: str, body: dict, data: dict, c=None) -> None:
    """M16 (vanuit server.py na een geslaagde actie): mappen gegeven, MFA-methoden verwijderd of nieuw wachtwoord bij een medewerker
    met een open afvinklijst bij deze klant: die stap afvinken (op de achtergrond)."""
    if actie not in VERVOLG or not _helemaal_gelukt(actie, data):
        return
    soort, wat = VERVOLG[actie]
    try:
        open_ = [l for l in _stand().values() if l.get('tid') == tid and l.get('soort') == soort and not all(i['done'] for i in l['items'])]
    except Exception:  # noqa: BLE001
        return
    if not open_:
        return

    def werk():
        try:
            mails = {m.lower() for m in _wie_vervolg(c, actie, body) if m}
            if not mails:
                return
            with _lock:
                d = _stand(True)
            for k, l in d.items():
                if l.get('tid') != tid or l.get('soort') != soort or str(l.get('email') or '').lower() not in mails:
                    continue
                l.setdefault('key', k)
                stap = wat.split(':')[0]
                if not any(i['key'] == stap and not i['done'] for i in l['items']):
                    continue
                deels = ['sessies:wachtwoord', *(['sessies:afgemeld'] if body.get('revoke') else [])] if wat.startswith('sessies:') else []
                gedaan = set() if deels else {wat}
                from . import h_autotask as A
                _bijwerken(A._at(), l, gedaan, deels)
        except Exception as e:  # noqa: BLE001
            log.info('Afvinklijst na %s: %s', actie, e)
    threading.Thread(target=achtergrond_fn(werk), daemon=True).start()


def _sync_een(at, l: dict, alle: list | None = None) -> bool:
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
            i.pop('nvt', None)
            anders = True
    if anders:
        try:
            _beschrijving(at, l, alle)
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
                for k, l in d.items():
                    l.setdefault('key', k)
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
    """{ticketId}: de afvinklijst(en) van dit ticket. M7: 'lists' = een per medewerker; 'list' = de eerste (oude vorm)."""
    from . import h_autotask as A
    _zet_auth(c)
    with _lock:
        d = _stand()
    lijsten = [l for _, l in _van_ticket(d, b['ticketId'])]
    if not lijsten:
        return {'list': None, 'lists': []}
    at = A._at()
    gewijzigd = [l for l in lijsten if _sync_een(at, l, lijsten)]
    if gewijzigd:
        with _lock:
            d2 = _stand(True)
            for l in gewijzigd:
                d2[l['key']] = l
            _bewaar(d2)
    return {'list': lijsten[0], 'lists': lijsten}


@api('lijst.vink')
def lijst_vink(c: Ctx, b: dict) -> dict:
    """{ticketId, index, done, key?, nvt?, rest?}: één stap (on)afvinken; Autotask, beschrijving en IT Glue gaan mee. key = welke medewerker (M7).
    nvt = reden waarom de stap niet van toepassing is (telt als klaar, staat er zo bij). rest = nvt geldt voor alle stappen die nog open staan."""
    nvt = str(b.get('nvt') or '').strip()[:200]
    if 'nvt' in b and len(nvt) < 3:
        raise ApiFout('Geef kort aan waarom deze stap niet van toepassing is.')
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    try:
        wie = A._ik(at).get('name') or ''
    except ApiFout:
        wie = ''
    with _lock:
        d = _stand(True)
        sleutel = str(b.get('key') or int(b['ticketId']))
        l = d.get(sleutel)
        if not l or int(l.get('ticketId') or 0) != int(b['ticketId']):
            raise ApiFout('Geen afvinklijst bij dit ticket.')
        l.setdefault('key', sleutel)
        doel = [x for x in l['items'] if not x['done'] and x['key'] != 'telefonie'] if nvt and b.get('rest') else [l['items'][int(b['index'])]]
        if any(x['key'] == 'telefonie' for x in doel) and (b.get('done') or nvt) and not b.get('vanzelf'):
            from .h_telproc import procedure_klaar
            procedure_klaar(l['ticketId'])
        for i in doel:
            i['done'] = bool(b.get('done') or nvt)
            i.pop('nvt', None)
            i.pop('door', None)
            if nvt:
                i['nvt'] = nvt
            if i['done'] and not b.get('vanzelf'):
                i['door'] = {'wie': wie, 'op': datetime.now().isoformat(timespec='minutes')}
        _bewaar(d)
    fout = []
    for i in doel:
        if i.get('atId'):
            try:
                _patch_item(at, l, {'id': i['atId'], 'isCompleted': i['done']})
            except ApiFout as e:   # in de app staat het al goed: melden, niet laten mislukken
                fout.append(f'checklist in Autotask: {str(e)[:100]}')
    for stap, fn in (('beschrijving', lambda: _beschrijving(at, l)), ('IT Glue', lambda: _itglue(l))):
        try:
            fn()
        except ApiFout as e:
            fout.append(f'{stap}: {str(e)[:100]}')
    _bewaar_lijst(l)
    wat = f"{len(doel)} stappen" if len(doel) > 1 else f"'{doel[0]['tekst']}'" if doel else 'niets meer open'
    c.L(f"Afvinklijst {l['medewerker']}: {wat} {f'niet van toepassing ({nvt})' if nvt else 'afgevinkt' if b.get('done') else 'weer open'}.")
    return {'list': l, 'lists': [x for _, x in _van_ticket(_stand(), l['ticketId'])], 'errors': fout}


def vink_sleutel(c: Ctx, ticket_id, sleutel: str, email: str = '') -> None:
    """Een stap afvinken op sleutel (bijv. telefonie klaar); geen lijst of al afgevinkt = niets doen.
    M7: met email alleen de lijst van die medewerker; telefonie bij alle medewerkers op het ticket; anders de eerste met die stap open."""
    lijsten = [l for _, l in _van_ticket(_stand(), ticket_id)]
    if not lijsten or (sleutel == 'telefonie' and __import__('m365beheer.h_telproc', fromlist=['x']).open_op_ticket(ticket_id)):
        return   # twee medewerkers op een ticket: pas afvinken als de telefonie van allebei klaar is
    if email:
        eigen = [l for l in lijsten if str(l.get('email') or '').lower() == email.lower()]
        lijsten = eigen or lijsten
    open_ = [l for l in lijsten if any(i['key'] == sleutel and not i['done'] for i in l['items'])]
    for l in (open_ if sleutel == 'telefonie' else open_[:1]):
        n = next(n for n, i in enumerate(l['items']) if i['key'] == sleutel and not i['done'])
        lijst_vink(c, {'ticketId': ticket_id, 'index': n, 'done': True, 'vanzelf': True, 'key': l['key']})


def heeft_lijst(ticket_ids) -> set:
    try:
        d = _stand()
    except Exception:  # noqa: BLE001
        return set()
    ids = {int(x) for x in ticket_ids}
    uit = set()
    for l in d.values():   # M7: meerdere lijsten per ticket mogelijk (sleutel 'ticket-2')
        try:
            if int(l.get('ticketId') or 0) in ids:
                uit.add(int(l['ticketId']))
        except (TypeError, ValueError):
            continue
    return uit
