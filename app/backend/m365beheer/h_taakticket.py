"""Ticketacties bij een projecttaak (v2.116.20).

Licenties en telefonie aanvragen/opzeggen, abonnement of pakket +/-, nieuwe medewerker (Microsoft 365 + serveraccount), uit dienst
en voorraad/bestellen werken in de app op een ticket. Voor een projecttaak (bijv. 'Nieuwe klantomgeving: medewerkers aanmaken',
'Telefonie opleveren') maakt de app per taak één werkticket bij de klant van het project, gekoppeld aan het project in Autotask
(projectID), en voert de acties daarop uit. De tijd van die acties komt NIET op het werkticket maar op de projecttaak
(h_ticketlog.voeg leidt het om via `taak_van_ticket`). Producten gaan rechtstreeks op het project (h_bestelproces).
GEDEELD 'project-taaktickets' = {taskId: {ticketId, projectId, at}}.
NIET getest met een echte Autotask: projectID op een ticket (PATCH), en of Autotask een ticket aan een project koppelt zonder ticketCategory.
"""
from __future__ import annotations

import json
import logging
import threading
import time

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_KAART: dict = {'t': 0.0, 'ticket': {}}   # ticketId -> taskId (in het geheugen, 5 min)


def _lees(vers: bool = False) -> dict:
    try:
        w = GEDEELD.lees_raw('project-taaktickets', 0 if vers else 60)
        return json.loads(w) if w else {}
    except ValueError:
        return {}
    except ApiFout:
        if vers:   # voor een wijziging: niet te lezen is niet hetzelfde als leeg (gaf een tweede werkticket en een lege lijst)
            raise
        return {}


def taak_van_ticket(tid) -> int | None:
    """Projecttaak waar dit werkticket bij hoort (voor de tijdregistratie), anders None."""
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        return None
    if time.time() - _KAART['t'] > 300:
        try:
            d = _lees()
            _KAART['ticket'] = {int(v['ticketId']): int(k) for k, v in d.items() if isinstance(v, dict) and v.get('ticketId')}
        except Exception as e:  # noqa: BLE001
            log.info('Werktickets van projecttaken lezen: %s', e)
        _KAART['t'] = time.time()
    return _KAART['ticket'].get(tid)


@api('pr.taak.ticket')
def pr_taak_ticket(c: Ctx, b: dict) -> dict:
    """{projectId, taskId}: het werkticket van deze projecttaak (bestaat het nog niet of is het afgesloten, dan een nieuw), in dezelfde vorm
    als de ticketlijsten, zodat alle ticketacties erop werken."""
    from . import h_autotask as A
    from .h_bestelproces import project_info
    from .h_servicedesk import _tickets
    _zet_auth(c)
    at = A._at()
    pid, taak = int(b['projectId']), int(b['taskId'])
    with _lock:
        d = _lees(True)
        oud = (d.get(str(taak)) or {}).get('ticketId')
        if oud:
            r = _tickets(at, [{'op': 'eq', 'field': 'id', 'value': int(oud)}], 1)
            if r:
                return {'ticket': {**r[0], 'projectTask': {'projectId': pid, 'taskId': taak}}, 'created': False}
        p = project_info(at, pid, taak)
        if p.get('companyId') is None:
            raise ApiFout('Dit project heeft geen klant; ticketacties kunnen alleen bij een klantproject.')
        ik, inst = A._ik(at), A._instellingen()
        titel = f"{p['name']}: {p['taskTitle'] or 'projecttaak'}"[:250]
        t = A._nieuw_ticket(at, int(p['companyId']), titel,
                            f"Werkticket voor projecttaak '{p['taskTitle']}' van project {p['name']} {p.get('number') or ''}. Acties uit Justdata beheer "
                            f"(licenties, telefonie, medewerkers, voorraad) lopen via dit ticket; de tijd staat op de projecttaak.", ik, inst)
        tid = int(t.get('id') or t.get('itemId'))
        try:
            at.req('PATCH', 'Tickets', {'id': tid, 'projectID': pid})
        except ApiFout as e:
            log.info('Werkticket aan project koppelen: %s', str(e)[:150])
        _KAART['ticket'][tid] = taak
        from .h_afwijkingen import muteer
        muteer('project-taaktickets', lambda x: x.update({str(taak): {'ticketId': tid, 'projectId': pid, 'at': time.strftime('%Y-%m-%d %H:%M')}}))
    r = _tickets(at, [{'op': 'eq', 'field': 'id', 'value': tid}], 1)
    c.L(f"Werkticket voor projecttaak {p['taskTitle']} aangemaakt (acties lopen hierover, tijd op de taak).")
    return {'ticket': {**(r[0] if r else {'id': tid, 'title': titel, 'company': p['company'], 'companyId': p['companyId']}),
                       'projectTask': {'projectId': pid, 'taskId': taak}}, 'created': True}
