"""To-do's (Autotask ToDos): terugbelverzoeken en losse vragen zonder ticket, voor een collega (bijv. directie).

- Aanmaken (`sd.todo.nieuw`): ToDo in Autotask voor de gekozen medewerker. Is die iemand anders dan de maker, dan krijgt hij een
  e-mail in Justdata-stijl met een knop 'Afgehandeld'. De tijd van formulier openen tot opslaan wordt intern onder Justdata geboekt
  (intern ticket op naam van de maker, per kwartier naar boven, daarna afgesloten).
- De knop in de e-mail werkt zonder inloggen: een ondertekende link (HMAC-SHA256, 30 dagen geldig) naar
  https://<server>/todo/afhandelen.php. Die pagina vraagt eerst om een bevestiging (POST), zodat linkscanners in e-mail niets afsluiten.
  De server bewaart alleen 'afgehandeld' (id, tijd, notitie) en heeft geen Autotask-sleutels: de app (elke collega met de app open)
  haalt die afhandelingen op (`sd.todo.melding`, elke minuut), sluit de ToDo in Autotask af en bevestigt het aan de server.
- Het geheim staat in GEDEELD 'todo-geheim' en op de server buiten de webroot. De eerste keer stelt de app het in (alleen als de
  server nog geen geheim heeft).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from . import UPDATE_BASIS

log = logging.getLogger('m365beheer')
SERVER = UPDATE_BASIS.rsplit('/updates', 1)[0] + '/todo/'
GELDIG_DAGEN = 30
_lock = threading.Lock()
_STAND: dict = {'sync': 0.0}
_CACHE: dict = {}


# ---------------------------------------------------------------- geheim en server
def _geheim(maken: bool = False) -> str:
    w = GEDEELD.lees_raw('todo-geheim', 300 if not maken else 0)
    if w or not maken:
        return w or ''
    with _lock:
        w = GEDEELD.lees_raw('todo-geheim', 0)
        if w:
            return w
        nieuw = secrets.token_hex(32)
        r = _post({'actie': 'init', 'geheim': nieuw}, ondertekend=False)
        if not r.get('ok'):
            raise ApiFout('De to-do-server heeft al een ander geheim. Laat de app-beheerder het geheim op de server resetten.')
        GEDEELD.schrijf_raw('todo-geheim', nieuw)
        log.info('To-do-geheim ingesteld op de server')
        return nieuw


def _teken(geheim: str, tekst: str) -> str:
    return hmac.new(geheim.encode(), tekst.encode('utf-8'), hashlib.sha256).hexdigest()


def _post(body: dict, ondertekend: bool = True) -> dict:
    data = json.dumps({**body, 'ts': int(time.time())}, separators=(',', ':'))
    h = {'Content-Type': 'application/json', 'Cache-Control': 'no-cache'}
    if ondertekend:
        g = _geheim()
        if not g:
            return {'ok': False, 'fout': 'geen geheim'}
        h['X-Handtekening'] = _teken(g, data)
    try:
        r = requests.post(SERVER + 'api.php', data=data.encode('utf-8'), headers=h, timeout=15)
        return r.json() if r.content else {'ok': False}
    except (requests.RequestException, ValueError) as e:
        log.info('To-do-server: %s', type(e).__name__)
        return {'ok': False, 'fout': type(e).__name__}


def link(geheim: str, todo_id: int, titel: str, voor: str) -> str:
    exp = int(time.time()) + GELDIG_DAGEN * 86400
    titel = titel[:120]
    s = _teken(geheim, f'{todo_id}|{exp}|{titel}|{voor}')
    return SERVER + 'afhandelen.php?' + urlencode({'i': todo_id, 'e': exp, 't': titel, 'v': voor, 's': s})


# ---------------------------------------------------------------- Autotask
def _soorten(at) -> list[dict]:
    return at.picklists('CompanyToDos').get('actionType') or []


def _soort_kiezen(at, soort: str):
    pl = _soorten(at)
    woorden = {'bellen': ('call', 'bel', 'phone', 'telefoon'), 'vraag': ('general', 'algemeen', 'to-do', 'todo', 'task', 'taak')}.get(soort, ())
    for w in woorden:
        for p in pl:
            if w in str(p.get('label') or '').lower():
                return p['value']
    d = next((p['value'] for p in pl if p.get('default')), None)
    return d if d is not None else (pl[0]['value'] if pl else None)


def _medewerkers(at) -> list[dict]:
    item = _CACHE.get('res')
    if item and time.time() - item[0] < 600:
        return item[1]
    from .h_autotask import medewerkers
    gezien, lijst = set(), []
    for m in medewerkers(at):   # actief, geen API-gebruikers; een gedeelde resource één keer (to-do gaat naar de resource)
        if m['id'] in gezien:
            continue
        gezien.add(m['id'])
        lijst.append({'id': m['id'], 'name': m['name'].split(' (')[0] if m['shared'] else m['name'], 'email': m['email']})
    _CACHE['res'] = (time.time(), lijst)
    return lijst


def _vorm(t: dict, namen: dict, bedr: dict, contacten: dict) -> dict:
    return {'id': t['id'], 'text': t.get('activityDescription') or '', 'type': t.get('actionType'),
            'for': t.get('assignedToResourceID'), 'forName': namen.get(t.get('assignedToResourceID'), ''),
            'by': t.get('creatorResourceID'), 'byName': namen.get(t.get('creatorResourceID'), ''),
            'company': bedr.get(t.get('companyID'), ''), 'companyId': t.get('companyID'), 'contact': contacten.get(t.get('contactID'), {}),
            'ticketId': t.get('ticketID'), 'start': t.get('startDateTime') or '', 'created': t.get('createDateTime') or '',
            'done': t.get('completedDate') or ''}


VELDEN = ['id', 'activityDescription', 'actionType', 'assignedToResourceID', 'creatorResourceID', 'companyID', 'contactID', 'ticketID',
          'startDateTime', 'endDateTime', 'createDateTime', 'completedDate']


def _verrijk(at, todos: list[dict]) -> list[dict]:
    from .h_management import _in
    namen = {r['id']: r['name'] for r in _medewerkers(at)}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in todos}, ['id', 'companyName'])}
    cs = _in(at, 'Contacts', {t.get('contactID') for t in todos if t.get('contactID')},
             ['id', 'firstName', 'lastName', 'mobilePhone', 'phone', 'emailAddress'])
    contacten = {x['id']: {'name': f"{x.get('firstName', '')} {x.get('lastName', '')}".strip(), 'mobile': x.get('mobilePhone') or '',
                           'phone': x.get('phone') or '', 'email': x.get('emailAddress') or ''} for x in cs}
    return [_vorm(t, namen, bedr, contacten) for t in todos]


def _gemaakt_lees() -> dict:
    """{resourceId: [{id, at}]}: to-do's die via de app zijn gemaakt. Autotask vult creatorResourceID niet altijd in als de
    API-gebruiker de to-do aanmaakt; daarom houdt de app zelf bij wie hem maakte (gedeeld, 45 dagen)."""
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw('todo-gemaakt', 60) or '{}')
    except (ValueError, ApiFout):
        return {}


def _gemaakt_bewaar(rid: int, tid: int) -> None:
    from .h_backup import GEDEELD
    try:
        d = json.loads(GEDEELD.lees_raw('todo-gemaakt', 0) or '{}')
    except ValueError:
        d = {}
    grens = time.time() - 45 * 86400
    lijst = [x for x in d.get(str(rid), []) if x.get('at', 0) > grens and x.get('id') != tid] + [{'id': int(tid), 'at': time.time()}]
    d[str(rid)] = lijst[-300:]
    GEDEELD.schrijf_raw('todo-gemaakt', json.dumps(d, separators=(',', ':')))


def _nu() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')


def afsluiten(at, todo_id: int, notitie: str, wie: str) -> None:
    t = at.req('GET', f'CompanyToDos/{int(todo_id)}').get('item') or {}
    if not t:
        raise ApiFout('Deze to-do bestaat niet meer in Autotask.', 404)
    if t.get('completedDate'):
        return
    regel = f"\n\nAfgehandeld {datetime.now():%d-%m-%Y %H:%M} door {wie}" + (f": {notitie}" if notitie else '.')
    body = {'id': int(todo_id), 'completedDate': _nu(), 'activityDescription': ((t.get('activityDescription') or '') + regel)[:32000]}

    def stuur(b_):
        try:   # Autotask REST: To-Do's zijn een child van Companies (entiteit CompanyToDos)
            at.req('PATCH', f"Companies/{t.get('companyID')}/ToDos", b_)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'CompanyToDos', b_)
    try:
        stuur(body)
    except ApiFout as e:
        # Autotask controleert de hele to-do: is de contactpersoon intussen gedeactiveerd of verwijderd, dan weigert hij elke wijziging
        # ('Reference value on field: contactID of type: Contact does not exist or is invalid'). Dan de contactpersoon leegmaken.
        if not (t.get('contactID') and re.search(r'contactid', str(e), re.I)):
            raise
        log.info('To-do %s: contactpersoon %s ongeldig, leeggemaakt bij afhandelen', todo_id, t.get('contactID'))
        stuur({**body, 'contactID': None, 'activityDescription': (body['activityDescription'] + ' (De contactpersoon bestaat niet meer in Autotask.)')[:32000]})


def _sync(at) -> int:
    """Afhandelingen via de e-mailknop ophalen en in Autotask verwerken (hooguit eens per minuut)."""
    if time.time() - _STAND['sync'] < 55 or not _geheim():
        return 0
    _STAND['sync'] = time.time()
    r = _post({'actie': 'klaar'})
    klaar = r.get('klaar') or {}
    verwerkt = []
    for i, x in klaar.items():
        try:
            afsluiten(at, int(i), str(x.get('notitie') or '')[:500], 'e-mail (knop Afgehandeld)')
            verwerkt.append(int(i))
        except ApiFout as e:
            log.info('To-do %s uit e-mail afsluiten: %s', i, e)
            if e.status == 404:
                verwerkt.append(int(i))
    if verwerkt:
        _post({'actie': 'bevestigd', 'ids': verwerkt})
        _CACHE.pop('mijn', None)
        log.info('%d to-do(s) afgehandeld via e-mail', len(verwerkt))
    return len(verwerkt)


# ---------------------------------------------------------------- API
@api('sd.todo.opties')
def todo_opties(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    return {'resources': [{'id': r['id'], 'name': r['name']} for r in _medewerkers(at) if r['id'] != ik['id']] , 'me': {'id': ik['id'], 'name': ik['name']},
            'types': _soorten(at), 'started': time.time()}


@api('sd.todo.lijst')
def todo_lijst(c: Ctx, b: dict) -> dict:
    """Open to-do's voor mij, en to-do's die ik voor anderen heb gemaakt (open, en afgehandeld in de laatste 14 dagen)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    _sync(at)
    sinds = (datetime.now(timezone.utc) - timedelta(days=14)).strftime('%Y-%m-%dT%H:%M:%SZ')
    voor = at.query('CompanyToDos', [{'op': 'eq', 'field': 'assignedToResourceID', 'value': ik['id']}, {'op': 'notExist', 'field': 'completedDate'}], VELDEN, 200)
    try:   # v2.161: ook wat ik zelf de laatste 14 dagen afhandelde (tabblad Afgerond > voor mij)
        klaar = at.query('CompanyToDos', [{'op': 'eq', 'field': 'assignedToResourceID', 'value': ik['id']}, {'op': 'gte', 'field': 'completedDate', 'value': sinds}],
                         VELDEN, 200)
    except ApiFout as e:
        log.info("To-do's voor mij afgehandeld: %s", e)
        klaar = []
    try:
        door = at.query('CompanyToDos', [{'op': 'eq', 'field': 'creatorResourceID', 'value': ik['id']}, {'op': 'noteq', 'field': 'assignedToResourceID', 'value': ik['id']},
                                  {'op': 'gte', 'field': 'createDateTime', 'value': sinds}], VELDEN, 200)
    except ApiFout as e:
        log.info("To-do's door mij (creatorResourceID): %s", e)
        door = []
    try:   # eerder via de app gemaakt: de omschrijving eindigt op 'Aangemaakt door <naam>.' (oud: '... via Justdata beheer.')
        door += at.query('CompanyToDos', [{'op': 'contains', 'field': 'activityDescription', 'value': f"Aangemaakt door {ik['name']}"},
                                          {'op': 'gte', 'field': 'createDateTime', 'value': sinds}], VELDEN, 200)
    except ApiFout as e:
        log.info("To-do's door mij (omschrijving): %s", e)
    ids = [x['id'] for x in _gemaakt_lees().get(str(ik['id']), [])]   # zelf bijgehouden: ook als Autotask de maker niet invult
    door = list({t['id']: t for t in door}.values())
    al = {t['id'] for t in door}
    for i in range(0, len(ids), 200):
        blok = [x for x in ids[i:i + 200] if x not in al]
        if blok:
            try:
                door += at.query('CompanyToDos', [{'op': 'in', 'field': 'id', 'value': blok}], VELDEN, 200)
            except ApiFout as e:
                log.info("To-do's door mij (ids): %s", e)
    door = [t for t in door if t.get('assignedToResourceID') != ik['id']]
    al_voor = {t['id'] for t in voor}
    klaar = [t for t in klaar if t['id'] not in al_voor and t.get('completedDate')]
    alles = _verrijk(at, voor + klaar + door)
    for x in alles:
        if not x['byName'] and x['for'] != ik['id']:
            x['byName'] = ik['name']
    mijn = [x for x in alles if x['for'] == ik['id'] and not x['done']]
    mijn_klaar = [x for x in alles if x['for'] == ik['id'] and x['done']]
    return {'mine': sorted(mijn, key=lambda x: x['start']), 'mineDone': sorted(mijn_klaar, key=lambda x: x['done'], reverse=True),
            'byMe': sorted([x for x in alles if x['for'] != ik['id']], key=lambda x: x['created'], reverse=True), 'me': ik['name']}


# Geen eigen actie meer (audit X2): het meldingencentrum (meld.lijst) roept dit elke minuut aan.
def todo_melding(c: Ctx, b: dict) -> dict:
    """Licht (elke minuut): aantal open to-do's voor mij + afhandelingen uit e-mail verwerken."""
    from . import h_autotask as A
    _zet_auth(c)
    if A._sleutel() is None:
        return {'todos': []}
    item = _CACHE.get('mijn')
    if item and time.time() - item[0] < 25:
        return item[1]
    at = A._at()
    try:
        ik = A._ik(at)
    except ApiFout:
        return {'todos': []}
    try:
        _sync(at)
    except Exception as e:  # noqa: BLE001
        log.info('To-do-sync: %s', e)
    voor = at.query('CompanyToDos', [{'op': 'eq', 'field': 'assignedToResourceID', 'value': ik['id']}, {'op': 'notExist', 'field': 'completedDate'}],
                    ['id', 'activityDescription', 'createDateTime', 'creatorResourceID'], 100)
    namen = {r['id']: r['name'] for r in _medewerkers(at)}
    uit = {'todos': [{'id': t['id'], 'text': (t.get('activityDescription') or '').split('\n')[0][:120], 'by': namen.get(t.get('creatorResourceID'), '')}
                     for t in voor]}
    _CACHE['mijn'] = (time.time(), uit)
    return uit


@api('sd.todo.nieuw')
def todo_nieuw(c: Ctx, b: dict) -> dict:
    """{for, kind (bellen|vraag), text, companyId?, contactId?, phone?, caller?, ticketId?, when?, started}: ToDo in Autotask, e-mail aan de ontvanger,
    en de tijd sinds 'started' (formulier geopend) intern geboekt."""
    from . import h_autotask as A
    from . import h_mail as M
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    inst = A._instellingen()
    voor = int(b.get('for') or 0)
    ontvanger = next((r for r in _medewerkers(at) if r['id'] == voor), None)
    if not ontvanger:
        raise ApiFout('Kies voor wie de to-do is.')
    tekst = str(b.get('text') or '').strip()
    soort = 'bellen' if b.get('kind') == 'bellen' else 'vraag'
    beller, tel = str(b.get('caller') or '').strip(), str(b.get('phone') or '').strip()
    if not tekst and not beller:
        raise ApiFout('Vul in wat er moet gebeuren (of wie er teruggebeld moet worden).')
    kop = ('Terugbellen' if soort == 'bellen' else 'Vraag') + (f': {beller}' if beller else '') + (f' ({tel})' if tel else '')
    omschrijving = kop + (f'\n{tekst}' if tekst else '') + f'\n\nAangemaakt door {ik["name"]}.'
    company = int(b['companyId']) if b.get('companyId') not in (None, '') else int(inst.get('internCompanyID') or 0)
    try:
        start = datetime.fromisoformat(str(b['when']).replace('Z', '+00:00')).astimezone(timezone.utc) if b.get('when') else datetime.now(timezone.utc)
    except ValueError:
        start = datetime.now(timezone.utc)
    start = start.replace(microsecond=0, second=0)
    body = {'assignedToResourceID': voor, 'companyID': company, 'actionType': _soort_kiezen(at, soort), 'activityDescription': omschrijving[:32000],
            'startDateTime': start.strftime('%Y-%m-%dT%H:%M:%SZ'), 'endDateTime': (start + timedelta(minutes=15)).strftime('%Y-%m-%dT%H:%M:%SZ')}
    if b.get('contactId'):
        body['contactID'] = int(b['contactId'])
    if b.get('ticketId'):
        body['ticketID'] = int(b['ticketId'])
    try:   # Autotask REST: To-Do's zijn een child van Companies (entiteit CompanyToDos)
        r = at.req('POST', f'Companies/{company}/ToDos', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        r = at.req('POST', 'CompanyToDos', body)
    tid = r.get('itemId') if isinstance(r, dict) else None
    if not tid:
        raise ApiFout('Autotask gaf geen nummer terug voor de to-do.')
    _CACHE.pop('mijn', None)
    try:
        _gemaakt_bewaar(ik['id'], int(tid))
    except Exception as e:  # noqa: BLE001
        log.info('To-do bijhouden voor de maker: %s', e)
    c.L(f"To-do voor {ontvanger['name']}: {kop}.")

    # e-mail aan de ontvanger (niet als je hem voor jezelf maakt)
    mail = ''
    if voor != ik['id']:
        mail = _mail(c, at, M, tid, kop, tekst, ontvanger, ik, b, company, start)

    # tijd van formulier openen tot nu intern onder Justdata boeken
    geboekt = 0
    try:
        if b.get('ticketId'):   # bij een ticket: de tijd komt in de ticketregistratie van dat ticket (server: h_ticketlog)
            from .h_ticketlog import geopend
            if b.get('started'):
                geopend(int(b['ticketId']))
        else:
            geboekt = _intern_boeken(at, ik, inst, float(b.get('started') or 0), kop, ontvanger['name'], tekst)
    except Exception as e:  # noqa: BLE001 - de to-do zelf staat er al
        log.info('Interne tijd voor to-do niet geboekt: %s', e)
        mail = (mail + ' ' if mail else '') + f'De interne tijd is niet geboekt: {str(e)[:150]}'
    return {'id': tid, 'mail': mail, 'minutes': geboekt}


def _mail(c: Ctx, at, M, tid: int, kop: str, tekst: str, ontvanger: dict, ik: dict, b: dict, company: int, start: datetime) -> str:
    if not ontvanger.get('email'):
        return f"Er is geen e-mail verstuurd: {ontvanger['name']} heeft geen e-mailadres in Autotask."
    try:
        geheim = _geheim(maken=True)
    except ApiFout as e:
        return f'Er is geen e-mail verstuurd: {e}'
    regels = [('Voor', ontvanger['name']), ('Van', ik['name']), ('Soort', 'Terugbelverzoek' if b.get('kind') == 'bellen' else 'Vraag')]
    if b.get('caller'):
        regels.append(('Wie', str(b['caller'])))
    if b.get('phone'):
        regels.append(('Telefoon', str(b['phone'])))
    if b.get('companyName'):
        regels.append(('Klant', str(b['companyName'])))
    if b.get('ticketNumber'):
        regels.append(('Ticket', str(b['ticketNumber'])))
    regels.append(('Wanneer', start.astimezone().strftime('%d-%m-%Y %H:%M')))
    url = link(geheim, tid, kop, ontvanger['name'])
    inhoud = M.opmaak(f'To-do voor jou: {kop}', f"{ik['name']} heeft een to-do voor je aangemaakt in Autotask.", regels, tekst,
                      ('Afgehandeld', url),
                      'Al gedaan (bijv. onderweg teruggebeld)? Klik op Afgehandeld: inloggen is niet nodig. Je kunt hem ook afsluiten in Justdata beheer > Servicedesk > To-do\'s.')
    try:
        M.verstuur(M.afzender(c.staat), [ontvanger['email']], f'To-do: {kop}', inhoud)
        return ''
    except Exception as e:  # noqa: BLE001
        log.info('To-do-mail niet verstuurd: %s', e)
        return f'Er is geen e-mail verstuurd: {str(e)[:200]}'


def _intern_boeken(at, ik: dict, inst: dict, gestart: float, kop: str, voor: str, tekst: str) -> int:
    from . import h_autotask as A
    if not gestart or gestart > time.time():
        gestart = time.time() - 60
    minuten = A._afgerond((time.time() - min(gestart, time.time())) / 60)
    if minuten > 120:   # formulier lang open laten staan telt niet als werk
        minuten = 15
    titel = f"To-do aangemaakt voor {voor}: {kop}"[:250]
    oms = f"Interne tijd voor het aannemen en vastleggen van een to-do voor {voor}.\n\n{kop}" + (f"\n{tekst}" if tekst else '')
    from .h_tijdgoedkeuring import eis_open_voor
    eis_open_voor(ik, datetime.now(timezone.utc))   # audit B2: eerst de week, dan pas het interne ticket
    ticket = A._nieuw_ticket(at, int(inst.get('internCompanyID') or 0), titel, oms[:7900], ik, inst)
    A._tijdregel(at, ticket, ik, minuten, oms, inst, start=datetime.fromtimestamp(time.time() - minuten * 60, timezone.utc).replace(microsecond=0))
    try:
        at.req('PATCH', 'Tickets', {'id': ticket['id'], 'status': inst.get('statusKlaar') or min(A._klaar(at, 'Tickets'))})
    except ApiFout as e:
        log.info('Intern to-do-ticket afsluiten: %s', e)
    return minuten


@api('sd.todo.klaar')
def todo_klaar(c: Ctx, b: dict) -> dict:
    """{id, note}: to-do afsluiten in de app. De e-maillink toont daarna 'al afgehandeld'."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    afsluiten(at, int(b['id']), str(b.get('note') or '').strip()[:500], ik['name'])
    _post({'actie': 'gesloten', 'ids': [int(b['id'])]})
    _CACHE.pop('mijn', None)
    c.L('To-do afgehandeld.')
    return {}


def vergeet() -> None:
    _CACHE.clear()
    _STAND['sync'] = 0.0


@api('sd.ticket.open')
def ticket_open(c: Ctx, b: dict) -> dict:
    """{ticketId}: wat er bij dit ticket nog moet gebeuren: open to-do's (CompanyToDos met dit ticket) en geplande service calls."""
    from . import h_autotask as A
    from .h_servicecall import sc_lijst
    _zet_auth(c)
    at = A._at()
    tid = int(b['ticketId'])
    try:
        todos = _verrijk(at, at.query('CompanyToDos', [{'op': 'eq', 'field': 'ticketID', 'value': tid}, {'op': 'notExist', 'field': 'completedDate'}], VELDEN, 100))
    except ApiFout as e:
        log.info("Open to-do's bij ticket: %s", e)
        todos = []
    try:
        calls = [x for x in sc_lijst(c, {'ticketId': tid})['calls'] if not x['done']]
    except ApiFout as e:
        log.info('Service calls bij ticket: %s', e)
        calls = []
    return {'todos': sorted(todos, key=lambda t: t['start'] or t['created']), 'calls': calls}
