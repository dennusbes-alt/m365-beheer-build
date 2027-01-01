"""Antwoorden via e-mail (v2.107): onderweg op je telefoon reageren, en toch komt alles in Autotask.

- Elke mail die de app over een ticket stuurt (klantreactie aan de behandelaar, vraag aan een collega) krijgt een kenmerk in het
  onderwerp ([JD#R<ticket>] of [JD#C<ticket>-<vraag>]) en als antwoordadres het antwoordpostvak uit de e-mailinstellingen
  (`antwoordBox`, een gedeeld postvak dat Autotask NIET zelf verwerkt). Zonder dat postvak gaat een antwoord gewoon terug naar
  de afzender en komt het niet in het ticket.
- Deze bewaker (gestart vanuit meld.lijst, net als de reactiemail) leest elke minuut de nieuwe mail in dat postvak (app-token,
  Mail.Read) en verwerkt elk bericht precies een keer (bericht-id eerst in de gedeelde lijst 'mail-antwoorden', vers gelezen):
  * R (reactie op een klant): de afzender moet een Justdata-medewerker zijn. De tekst gaat als e-mail naar de contactpersoon van
    het ticket, vanuit het postvak van die medewerker (zoals 'Contactpersoon informeren'), plus een notitie 'E-mail aan ...' op
    het ticket. Zo is het geen 'Customer Note Added' meer: het is jouw bericht aan de klant.
  * C (gesprek met een collega): notitie 'Reactie van <naam>' op het ticket, mail aan de andere deelnemers. Antwoordt een collega,
    dan gaat het ticket op 'Collega heeft geantwoord' (status in Autotask; bestaat die niet, dan terug naar de status van voor het
    wachten). Antwoordt de vrager weer, dan wacht het ticket opnieuw op de collega.
- Alleen het nieuwe deel van de mail telt (Graph uniqueBody als tekst), zonder handtekeningregels zoals 'Verzonden vanaf mijn iPhone'.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
ELKE = 60
KENMERK = re.compile(r'\[JD#([RC])(\d+)(?:-([a-z0-9]+))?\]', re.I)
_STAND = {'gestart': False, 'pauze': 0.0}
_lk = threading.Lock()
# Status 'Collega heeft geantwoord' (of vergelijkbaar) in Autotask
GEANTWOORD = re.compile(r'(collega|colleague|coworker|co-worker).*(geantwoord|gereageerd|antwoord|respon|repl|answer)|'
                        r'(geantwoord|gereageerd|respon|repl|answer).*(collega|colleague)', re.I)


def kenmerk(soort: str, ticket_id: int, vraag: str = '') -> str:
    return f"[JD#{soort}{int(ticket_id)}{'-' + vraag if vraag else ''}]"


def antwoordbox() -> str:
    from . import h_mail as M
    return M.instellingen().get('antwoordBox') or ''


# ---------------------------------------------------------------- collega-vragen (gedeeld)
def vragen(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('collega-vragen', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def vraag_bewaren(v: dict) -> str:
    """Nieuwe vraag {ticketId, ticketNumber, title, from: {id, name, mail}, to: [{id, name, mail}], text} -> vraag-id."""
    from .h_afwijkingen import muteer
    grens, vid = time.time() - 120 * 86400, secrets.token_hex(3)

    def doe(d):
        for k in [k for k, x in d.items() if (x or {}).get('ts', 0) <= grens]:
            d.pop(k)
        d[vid] = {**v, 'ts': time.time(), 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
    with _lk:
        muteer('collega-vragen', doe)
    return vid


# ---------------------------------------------------------------- bewaker
def start() -> None:
    with _lk:
        if _STAND['gestart']:
            return
        _STAND['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='mailantwoord').start()


def _lus() -> None:
    time.sleep(15)
    while True:
        try:
            if time.time() >= _STAND['pauze']:
                controleer()
        except Exception as e:  # noqa: BLE001
            log.info('Antwoorden via e-mail: %s', e)
            _STAND['pauze'] = time.time() + 600
        time.sleep(ELKE)


def _gezien(vers: bool) -> dict:
    w = GEDEELD.lees_raw('mail-antwoorden', 0 if vers else 30)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _berichten(box: str) -> list[dict]:
    """Nieuwe mail in het antwoordpostvak (laatste 2 dagen), alleen het nieuwe deel als tekst."""
    from .h_servicecall import _S, _app_token
    sinds = (datetime.now(timezone.utc) - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    r = _S.get(f'https://graph.microsoft.com/v1.0/users/{box}/mailFolders/inbox/messages', timeout=30,
               params={'$filter': f'receivedDateTime ge {sinds}', '$select': 'id,subject,from,uniqueBody,receivedDateTime', '$top': '50',
                       '$orderby': 'receivedDateTime desc'},
               headers={'Authorization': 'Bearer ' + _app_token(), 'Prefer': 'outlook.body-content-type="text"'})
    if r.status_code >= 400:
        raise ApiFout(f'Antwoordpostvak lezen: {r.status_code} {(r.json().get("error") or {}).get("message", "") if r.content else ""}'[:240], r.status_code)
    return r.json().get('value') or []


AFSLUITERS = re.compile(r'^\s*(verzonden (vanaf|met|vanuit) .*|sent from .*|get outlook for .*|outlook voor (ios|android).*|download outlook.*)\s*$', re.I)
CITAAT = re.compile(r'^\s*(-{2,}\s*(oorspronkelijk|original) .*|_{8,}|(van|from)\s*:.*|op .{5,80} (schreef|heeft .* geschreven).*:|on .{5,80} wrote:)\s*$', re.I)


def schoon(tekst: str) -> str:
    """Alleen wat de medewerker zelf schreef: stopt bij een citaat, zonder 'Verzonden vanaf mijn iPhone' e.d."""
    uit = []
    for regel in (tekst or '').replace('\r', '').split('\n'):
        if CITAAT.match(regel):
            break
        if AFSLUITERS.match(regel):
            continue
        uit.append(regel.rstrip())
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(uit)).strip()


def collegas(at) -> list[dict]:
    """Medewerkers om in te schakelen, met hun mailadres: bij een gedeelde servicedesk-resource (rol per collega) het Microsoft-
    adres uit de medewerkerskoppeling (tabblad Autotask), anders het adres van de resource. [{key, id, roleId, name, mail}]"""
    from . import h_autotask as A
    koppel = A._medewerkers()
    terug: dict = {}
    for mail, k in koppel.items():
        terug.setdefault((int(k['id']), k.get('roleId')), mail)
        terug.setdefault((int(k['id']), None), mail)
    uit = []
    for m in A.medewerkers(at):
        mail = terug.get((m['id'], m.get('roleId'))) if m.get('shared') else (m.get('email') or terug.get((m['id'], None)))
        if mail:
            uit.append({'key': m['key'], 'id': m['id'], 'roleId': m.get('roleId'), 'name': m['name'], 'mail': mail.lower()})
    return uit


def _resource(at, adres: str) -> dict | None:
    """Afzender -> medewerker: eerst de medewerkerskoppeling (Microsoft-login), anders de resource met dat e-mailadres."""
    from . import h_autotask as A
    adres = (adres or '').strip().lower()
    if not adres:
        return None
    k = A._medewerkers().get(adres)
    if k:
        naam = next((m['name'] for m in collegas(at) if m['mail'] == adres), '') or k.get('name') or adres
        return {'id': int(k['id']), 'roleId': k.get('roleId'), 'name': naam.split(' (')[0], 'mail': adres}
    try:
        r = at.query('Resources', [{'op': 'eq', 'field': 'email', 'value': adres}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                     ['id', 'firstName', 'lastName', 'email'], 5)
    except ApiFout:
        r = []
    if not r:
        return None
    x = r[0]
    return {'id': x['id'], 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(), 'mail': adres}


def controleer() -> int:
    from . import h_autotask as A
    from .h_servicecall import _geheim
    box = antwoordbox()
    if not box or A._sleutel() is None or not _geheim():
        return 0
    try:
        berichten = _berichten(box)
    except ApiFout as e:
        if e.status in (401, 403, 404):
            _STAND['pauze'] = time.time() + 1800
            log.info('Antwoordpostvak %s niet te lezen (Mail.Read nodig, Instellingen > E-mail > Nu inrichten): %s', box, e)
            return 0
        raise
    met = [m for m in berichten if KENMERK.search(m.get('subject') or '')]
    gezien = _gezien(False)
    nieuw = [m for m in met if m['id'] not in gezien]
    if not nieuw:
        return 0
    with _lk:   # eerst vastleggen (vers gelezen), dan verwerken: maar één app per bericht
        gezien = _gezien(True)
        nieuw = [m for m in nieuw if m['id'] not in gezien]
        if not nieuw:
            return 0
        grens = time.time() - 4 * 86400
        gezien = {k: v for k, v in gezien.items() if v > grens}
        for m in nieuw:
            gezien[m['id']] = time.time()
        GEDEELD.schrijf_raw('mail-antwoorden', json.dumps(gezien, separators=(',', ':')))
    at = A._at()
    n = 0
    for m in sorted(nieuw, key=lambda m: m.get('receivedDateTime') or ''):
        try:
            verwerk(at, m)
            n += 1
        except ApiFout as e:
            log.info('Antwoord via e-mail (%s) niet verwerkt: %s', (m.get('subject') or '')[:80], e)
            _fout_melden(m, str(e))
    if n:
        log.info('Antwoorden via e-mail: %d verwerkt', n)
    return n


def _fout_melden(m: dict, fout: str) -> None:
    """De afzender laten weten dat zijn antwoord niet is aangekomen (anders denkt hij dat de klant het heeft)."""
    from . import h_mail as M
    van = ((m.get('from') or {}).get('emailAddress') or {}).get('address') or ''
    box = antwoordbox()
    if not van or not box:
        return
    try:
        M.verstuur(box, [van], f"Niet verwerkt: {m.get('subject') or ''}"[:250],
                   M.opmaak('Je antwoord is niet verwerkt', 'Je antwoord via e-mail kon niet in Autotask worden gezet.',
                            [('Onderwerp', m.get('subject') or ''), ('Reden', fout[:300])], '',
                            None, 'Reageer in Autotask. Dit is een automatisch bericht.'))
    except ApiFout as e:
        log.info('Foutmelding antwoord via e-mail: %s', e)


def verwerk(at, m: dict) -> str:
    from . import h_autotask as A
    k = KENMERK.search(m.get('subject') or '')
    soort, tid, vid = k.group(1).upper(), int(k.group(2)), (k.group(3) or '').lower()
    van = ((m.get('from') or {}).get('emailAddress') or {}).get('address') or ''
    wie = _resource(at, van)
    if not wie:
        raise ApiFout(f'{van or "De afzender"} is geen medewerker in Autotask; alleen Justdata-medewerkers kunnen zo antwoorden.')
    tekst = schoon(((m.get('uniqueBody') or {}).get('content')) or '')
    if len(tekst) < 2:
        raise ApiFout('Het antwoord was leeg (alleen een citaat of handtekening).')
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}
    if not t:
        raise ApiFout(f'Ticket {tid} niet gevonden.')
    inst = A._instellingen()
    if soort == 'R':
        from .h_servicedesk import klant_mailen
        uit = klant_mailen(at, t, wie, wie['mail'], tekst, inst, ' (antwoord via e-mail)')
        _wis_caches()
        log.info('Antwoord via e-mail van %s op %s: %s', wie['name'], t.get('ticketNumber'), uit)
        return uit
    return _collega_antwoord(at, t, vid, wie, tekst, inst)


def _wis_caches() -> None:
    try:
        from .h_servicedesk import _CACHE as SDC
        SDC.clear()
        from .h_sdniveau import _CACHE as NC
        NC.clear()
    except Exception:  # noqa: BLE001
        pass


def _collega_antwoord(at, t: dict, vid: str, wie: dict, tekst: str, inst: dict) -> str:
    from . import h_autotask as A
    from . import h_wachten as W
    v = vragen(True).get(vid)
    if not v or int(v.get('ticketId') or 0) != int(t['id']):
        raise ApiFout('Deze vraag aan een collega is niet (meer) bekend.')
    A._notitie(at, t['id'], f"Reactie van {wie['name']} (via e-mail)", tekst, intern(at, inst))
    deelnemers = [v['from']] + list(v.get('to') or [])
    anderen = [p for p in deelnemers if p.get('mail') and p['mail'].lower() != wie['mail'].lower()]
    vrager = str(v['from'].get('mail') or '').lower() == wie['mail'].lower()
    if vrager:   # de vrager reageert weer: het ticket wacht opnieuw op de collega
        try:
            W.wacht(at, t['id'], 'collega', 'Nieuwe vraag aan de collega (via e-mail)', wie, inst)
        except ApiFout as e:
            log.info('Wachten op collega na antwoord van de vrager: %s', e)
    else:
        status = geantwoord_status(at)
        if status:
            with W._lock:
                d = W._stand(True)
                d.pop(str(t['id']), None)
                at.req('PATCH', 'Tickets', {'id': t['id'], 'status': status['value']})
                GEDEELD.schrijf_raw('servicedesk-wachten', json.dumps(d))
        elif W.soort_van(at, t.get('status')):
            try:
                W.hervat(at, t['id'], f"{wie['name']} heeft geantwoord (via e-mail).", wie, inst)
            except ApiFout as e:
                log.info('Hervatten na antwoord collega: %s', e)
    if anderen:
        from .h_servicedesk import _link
        mail_gesprek(t, vid, wie, anderen, tekst, eerste=False, link=_link(at, t['id']))
    _wis_caches()
    return f"reactie van {wie['name']} in het ticket"


def intern(at, inst: dict) -> dict:
    """Instellingen voor een notitie die alleen intern zichtbaar is (overleg tussen collega's)."""
    from .h_afvinklijst import _intern
    p = _intern(at)
    return {**inst, 'publish': p} if p is not None else inst


def geantwoord_status(at) -> dict | None:
    pl = at.picklists('Tickets').get('status', [])
    p = next((p for p in pl if GEANTWOORD.search(str(p.get('label') or ''))), None)
    return {'value': p['value'], 'label': p['label']} if p else None


def mail_gesprek(t: dict, vid: str, van: dict, aan: list[dict], tekst: str, eerste: bool = True, link: str = '') -> None:
    """Mail tussen collega's over een ticket, vanuit het postvak van de afzender; antwoorden komen via het antwoordpostvak in het ticket."""
    from . import h_mail as M
    box = antwoordbox()
    titel = (f"{van['name']} vraagt je hulp bij {t.get('ticketNumber')}" if eerste else f"{van['name']} reageerde op {t.get('ticketNumber')}")
    voet = ('Antwoord gewoon op deze mail (ook vanaf je telefoon): je antwoord komt als notitie in het ticket en de status wordt bijgewerkt.'
            if box else 'Antwoorden via e-mail komen niet in het ticket (er is geen antwoordpostvak ingesteld): reageer in het ticket in Autotask.')
    inhoud = M.opmaak(titel, 'Hoi,', [('Ticket', f"{t.get('ticketNumber')} - {t.get('title') or ''}"), ('Van', van['name'])], tekst,
                      ('Ticket openen in Autotask', link) if link else None, voet)
    M.verstuur(van['mail'], [p['mail'] for p in aan], f"{'Vraag over' if eerste else 'RE:'} {t.get('ticketNumber')} - {t.get('title') or ''} {kenmerk('C', t['id'], vid)}",
               inhoud, None, box or van['mail'])


# ---------------------------------------------------------------- collega inschakelen vanuit een ticket
@api('sd.collega.opties')
def sd_collega_opties(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from . import h_wachten as W
    from .h_mail import afzender
    _zet_auth(c)
    at = A._at()
    ik = afzender(c.staat)
    st = W.statussen(at)
    return {'colleagues': [m for m in collegas(at) if m['mail'] != ik], 'replyBox': antwoordbox(),
            'waitStatus': (st.get('collega') or {}).get('label') or '', 'answeredStatus': (geantwoord_status(at) or {}).get('label') or ''}


@api('sd.collega')
def sd_collega(c: Ctx, b: dict) -> dict:
    """Collega('s) inschakelen bij een ticket: interne notitie, e-mail aan de collega('s) vanuit jouw postvak (antwoorden komen via
    het antwoordpostvak in het ticket) en optioneel het ticket op 'Wachten op collega'."""
    from . import h_autotask as A
    from . import h_wachten as W
    from .h_mail import afzender
    from .h_servicedesk import _CACHE as SDC, _link
    _zet_auth(c)
    tekst = str(b.get('message') or '').strip()
    if len(tekst) < 3:
        raise ApiFout('Schrijf wat je de collega wilt vragen.')
    at = A._at()
    lijst = {m['key']: m for m in collegas(at)}
    aan = [lijst[str(k)] for k in b.get('colleagues') or [] if str(k) in lijst]
    if not aan:
        raise ApiFout('Kies minstens een collega (met een e-mailadres).')
    t = at.req('GET', f"Tickets/{int(b['id'])}").get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    me = A._ik(at)
    ik = {'id': me['id'], 'name': me['name'], 'mail': afzender(c.staat)}
    inst = A._instellingen()
    namen = ', '.join(m['name'] for m in aan)
    vid = vraag_bewaren({'ticketId': t['id'], 'ticketNumber': t.get('ticketNumber'), 'title': t.get('title'), 'from': ik,
                         'to': [{'id': m['id'], 'name': m['name'], 'mail': m['mail']} for m in aan], 'text': tekst[:2000]})
    gedaan = []
    mail_gesprek(t, vid, ik, aan, tekst, eerste=True, link=_link(at, t['id']))
    gedaan.append(f'{namen} gemaild')
    try:
        A._notitie(at, t['id'], f"Vraag aan {namen} - {me['name']}", tekst, intern(at, inst))
        gedaan.append('notitie op het ticket')
    except ApiFout as e:
        log.info('Notitie bij collega inschakelen: %s', e)
        c.L(f'FOUT: de collega is gemaild, maar de vraag staat niet als notitie op het ticket: {str(e)[:160]} Stuur de mail niet opnieuw.')
    if b.get('wait'):
        try:
            gedaan.append(f"status {W.wacht(at, t['id'], 'collega', f'Vraag aan {namen}', me, inst)}")
        except ApiFout as e:
            gedaan.append(f'niet op wachten gezet: {e}')
    SDC.clear()
    c.L(f"Ticket {t.get('ticketNumber')}: collega ingeschakeld ({', '.join(gedaan)}).")
    return {'done': gedaan, 'replyBox': antwoordbox()}
