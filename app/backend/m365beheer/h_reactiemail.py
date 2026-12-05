"""Reactie van de klant -> e-mail aan de behandelaar van het ticket (met de inhoud), in zijn eigen mailbox.

Elke draaiende app met een Justdata-login (meld.lijst start de bewaker) kijkt elke 2 minuten naar nieuwe notities van een
contactpersoon (createdByContactID, laatste 3 uur) op tickets met een behandelaar. Per notitie precies één mail: het notitie-id
gaat eerst in de gedeelde lijst ('reactie-mails', vers gelezen vóór schrijven), daarna wordt gemaild. Afzender = het
servicedeskpostvak uit de e-mailinstellingen (klantCc), anders de behandelaar zelf. Sinds v2.107: kenmerk [JD#R<ticket>] in het
onderwerp en antwoordadres = het antwoordpostvak (h_mailantwoord): een antwoord van de behandelaar gaat dan als mail van hem naar
de klant (niet meer naar het servicedeskpostvak, waar Autotask het als 'Customer Note Added' zag).
Vereist Mail.Send (Instellingen > E-mail > Nu inrichten).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .h_backup import GEDEELD

log = logging.getLogger('m365beheer')
ELKE = 120
_STAND = {'gestart': False, 'pauze': 0.0}
_lk = threading.Lock()


def start() -> None:
    with _lk:
        if _STAND['gestart']:
            return
        _STAND['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='reactiemail').start()


def _lus() -> None:
    time.sleep(20)
    while True:
        try:
            if time.time() >= _STAND['pauze']:
                controleer()
        except Exception as e:  # noqa: BLE001
            log.info('Reactiemail: %s', e)
            _STAND['pauze'] = time.time() + 600
        time.sleep(ELKE)


def _gezien(vers: bool) -> dict:
    w = GEDEELD.lees_raw('reactie-mails', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def controleer() -> int:
    from . import h_autotask as A
    from . import h_mail as M
    from .h_servicecall import _geheim
    if A._sleutel() is None or not _geheim():   # alleen gestart vanuit meld.lijst (Justdata-login, poortwachter 'meld.')
        return 0
    at = A._at()
    sinds = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%SZ')
    notities = at.query('TicketNotes', [{'op': 'gte', 'field': 'createDateTime', 'value': sinds}, {'op': 'exist', 'field': 'createdByContactID'}],
                        ['id', 'ticketID', 'title', 'description', 'createDateTime', 'createdByContactID'], 200)
    gezien = _gezien(False)
    nieuw = [n for n in notities if str(n['id']) not in gezien]
    if not nieuw:
        return 0
    with _lk:   # eerst vastleggen (vers gelezen), dan mailen: zo mailt maar één app per notitie
        gezien = _gezien(True)
        nieuw = [n for n in nieuw if str(n['id']) not in gezien]
        if not nieuw:
            return 0
        grens = time.time() - 3 * 86400
        gezien = {k: v for k, v in gezien.items() if v > grens}
        for n in nieuw:
            gezien[str(n['id'])] = time.time()
        GEDEELD.schrijf_raw('reactie-mails', json.dumps(gezien, separators=(',', ':')))
    from .h_mailantwoord import antwoordbox, kenmerk
    inst = M.instellingen()
    box = antwoordbox()
    klaar = A._klaar(at, 'Tickets')
    from .h_servicedesk import _link
    n_mail = 0
    for n in nieuw:
        try:
            t = at.req('GET', f"Tickets/{n['ticketID']}").get('item') or {}
            if not t.get('assignedResourceID') or t.get('status') in klaar:
                continue
            r = at.req('GET', f"Resources/{t['assignedResourceID']}").get('item') or {}
            naar = str(r.get('email') or '').strip()
            if not naar:
                continue
            ct = at.req('GET', f"Contacts/{n['createdByContactID']}").get('item') or {}
            wie = f"{ct.get('firstName') or ''} {ct.get('lastName') or ''}".strip() or 'de klant'
            bedrijf = ''
            if t.get('companyID') is not None:
                bedrijf = (at.req('GET', f"Companies/{t['companyID']}").get('item') or {}).get('companyName') or ''
            link = _link(at, t['id'])
            inhoud = M.opmaak(f"Reactie op {t.get('ticketNumber')}", f"Beste {r.get('firstName') or ''},".strip(),
                              [('Ticket', f"{t.get('ticketNumber')} - {t.get('title') or ''}"), ('Klant', bedrijf), ('Van', wie + (f" ({ct.get('emailAddress')})" if ct.get('emailAddress') else ''))],
                              (n.get('description') or n.get('title') or '').strip()[:8000], ('Ticket openen in Autotask', link) if link else None,
                              ('Antwoord gewoon op deze mail (ook vanaf je telefoon): je antwoord gaat als e-mail van jou naar ' + wie +
                               ' en komt als notitie in het ticket.') if box else
                              'Automatisch bericht van Justdata beheer: de klant heeft gereageerd op een ticket dat op jouw naam staat. '
                              'Reageer via Justdata beheer of Autotask (antwoorden op deze mail komen niet bij de klant).')
            van = inst.get('klantCc') or naar
            M.verstuur(van, [naar], f"Reactie van {wie} op {t.get('ticketNumber')} - {t.get('title') or ''} {kenmerk('R', t['id'])}", inhoud, None,
                       box or naar)
            n_mail += 1
        except ApiFout as e:
            log.info('Reactiemail notitie %s: %s', n.get('id'), e)
            if e.status in (401, 403):
                _STAND['pauze'] = time.time() + 1800
                break
    if n_mail:
        log.info('Reactiemail: %d behandelaar(s) gemaild', n_mail)
    return n_mail
