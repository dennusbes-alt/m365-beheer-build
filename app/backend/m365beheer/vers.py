"""Na een wijziging aan tickets (status, toewijzen, afronden, wachten, notitie, tijd, ...) is alles meteen actueel (v2.103.8).

Overzichten worden voor de snelheid kort onthouden (Mijn tickets, L1/L2-queue, meldingen, Mijn dag, klantdashboard, tickets per klant).
Zonder dit bleef een gewijzigde status daar tot een minuut (Mijn dag tot 30 min op de achtergrond) de oude. `tickets_gewijzigd()`
leegt die ticketlijsten; Mijn dag en het klantdashboard houden hun beeld (geen leeg scherm) maar tellen als verouderd, zodat de
volgende opvraging direct bijwerkt. Zware, zelden veranderende gegevens (KPI's, queue-leden, onderdelen van een dashboard) blijven.
Wordt aangeroepen vanuit server._raak bij elke actie in `TICKET_WIJZIGINGEN`.
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger('m365beheer')

# echte wijzigingen die tickets raken (zelfde lijst als TICKET_WIJZIGING in api.js); nooit leesacties die steeds draaien
TICKET_WIJZIGINGEN = {'sd.heropenen', 'sd.afsluiten', 'sd.contact.mail', 'sd.escaleren', 'sd.hervat', 'sd.langlopend', 'sd.merge', 'sd.notitie', 'sd.notitie.weg', 'sd.notitie.wijzig', 'sd.problem.afronden', 'sd.problem.koppel', 'sd.problem.los', 'sd.soort', 'sd.status', 'sd.terugnaarl1', 'sd.ticket', 'sd.ticket.wijzig', 'sd.tijd', 'sd.tijd.weg', 'sd.tijd.wijzig', 'sd.todo.klaar', 'sd.todo.nieuw', 'sd.triage', 'sd.tweede.add', 'sd.tweede.weg', 'sd.verberg', 'sd.wacht', 'sd.changes.stem', 'at.boek', 'lic.aanvragen', 'lic.regelen', 'lic.afronden', 'lic.oppakken', 'lic.weg', 'lijst.vink', 'sc.nieuw', 'sc.verwijder', 'sc.wijzig', 'vr.ticket.product', 'vr.ticket.product.weg', 'vr.bestellen', 'vr.besteld', 'vr.binnen', 'vr.bestelling.weg', 'vr.bestelling.stop', 'vr.geleverd', 'vr.akkoord', 'vr.afwijking.klaar', 'ts.ticket', 'ts.nieuw', 'ts.wijzig', 'ts.verwijder', 'rmm.ticket', 'rmm.sessie.boek', 'edr.afhandelen', 'pr.afsluiten', 'pr.taak', 'pr.taak.nieuw', 'pr.taak.weg'}


def tickets_gewijzigd() -> None:
    try:
        from . import h_servicedesk as SD
        SD._CACHE.clear()
    except Exception as e:  # noqa: BLE001 - verversen mag een actie nooit hinderen
        log.info('Verversen servicedesk: %s', e)
    try:
        from . import h_sdniveau as N
        for k in list(N._CACHE):
            if not (isinstance(k, tuple) and k and k[0] in ('kpi', 'leden')):
                N._CACHE.pop(k, None)
    except Exception as e:  # noqa: BLE001
        log.info('Verversen queues: %s', e)
    try:
        from . import h_meldingen as M
        M._CACHE.pop('lijst', None)
    except Exception as e:  # noqa: BLE001
        log.info('Verversen meldingen: %s', e)
    try:
        from . import h_autotask as A
        A.lijst_wissen(soorten=('t', 'p'))   # tickets en projecttaken per klant (ticketbalk, zoeken)
    except Exception as e:  # noqa: BLE001
        log.info('Verversen ticketlijsten: %s', e)
    for naam, vers_sec in (('h_dashboard', 'VERS_SEC'), ('h_klantdashboard', 'VERS_SEC')):
        try:
            import importlib
            m = importlib.import_module(f'.{naam}', __package__)
            grens = time.time() - getattr(m, vers_sec) - 1
            for k, item in list(m._CACHE.items()):
                if naam == 'h_klantdashboard' and isinstance(k, tuple):   # onderdelen/blokuren: veranderen niet door een ticket
                    continue
                if isinstance(item, tuple) and len(item) == 2 and item[0] > grens:
                    m._CACHE[k] = (grens, item[1])
        except Exception as e:  # noqa: BLE001
            log.info('Verversen %s: %s', naam, e)
