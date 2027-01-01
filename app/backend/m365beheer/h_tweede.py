"""Tweede behandelaars (Autotask: secondary resources) op tickets (v2.77).

Autotask: TicketSecondaryResources (ticketID, resourceID, roleID), child van Tickets: GET/POST Tickets/{id}/SecondaryResources,
DELETE Tickets/{id}/SecondaryResources/{itemId}; terugval op de losse entiteit TicketSecondaryResources.
Rol = het niveau van de medewerker (Level 2 voor Level 2-medewerkers, anders Level 1), zodat het tarief klopt; weigert Autotask die
rol op deze queue, dan de andere rollen van de medewerker (nooit Level 2 voor een Level 1-medewerker).
"""
from __future__ import annotations

import logging
from .clients import Draden as ThreadPoolExecutor

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')


def _lijst_ruw(at, tid: int) -> list[dict]:
    try:
        return at.query('TicketSecondaryResources', [{'op': 'eq', 'field': 'ticketID', 'value': int(tid)}], None, 100)
    except ApiFout as e:
        log.info('Tweede behandelaars ophalen (ticket %s): %s', tid, str(e)[:160])
        r = at.req('GET', f'Tickets/{int(tid)}/SecondaryResources')
        return (r or {}).get('items') or []


def lijst(at, tid: int) -> list[dict]:
    from . import h_autotask as A
    ruw = _lijst_ruw(at, tid)
    namen = {m['id']: m['name'].split(' (')[0] if m.get('shared') else m['name'] for m in A.medewerkers(at)}
    nr = A.niveau_rollen(at)
    rolnaam = {(nr.get(k) or {}).get('id'): (nr.get(k) or {}).get('name') or ('Level 1' if k == 'l1' else 'Level 2') for k in ('l1', 'l2')}
    return [{'id': x.get('id'), 'resourceId': x.get('resourceID'), 'roleId': x.get('roleID'), 'name': namen.get(x.get('resourceID')) or f"Medewerker {x.get('resourceID')}",
             'role': rolnaam.get(x.get('roleID')) or ''} for x in ruw]


def voor_tickets(at, ids: list[int]) -> dict:
    """{ticketId: [resourceId, ...]} voor lijsten (bijv. 'meewerkend' tonen), in blokken van 200."""
    uit: dict = {}
    ids = [int(i) for i in ids if i]
    for i in range(0, len(ids), 200):
        try:
            for x in at.query('TicketSecondaryResources', [{'op': 'in', 'field': 'ticketID', 'value': ids[i:i + 200]}], ['ticketID', 'resourceID'], 2000):
                uit.setdefault(x.get('ticketID'), []).append(x.get('resourceID'))
        except ApiFout as e:
            log.info('Tweede behandelaars (lijst): %s', str(e)[:160])
            break
    return uit


def toevoegen(at, tid: int, rid: int, rol=None) -> dict:
    from . import h_autotask as A
    t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
    if t.get('assignedResourceID') == int(rid) and not rol:
        raise ApiFout('Deze medewerker is al de behandelaar van dit ticket.')
    bestaand = _lijst_ruw(at, tid)
    if any(x.get('resourceID') == int(rid) for x in bestaand):
        return {'already': True}
    info = A.mijn_niveau(at, {'id': int(rid)})
    nr = A.niveau_rollen(at)
    eerst = [int(rol)] if rol else []
    niv = (nr.get('l2' if info['l2'] else 'l1') or {}).get('id')
    l2 = (nr.get('l2') or {}).get('id')
    rollen = eerst + ([niv] if niv else []) + [r for r in A.rollen_voor(at, int(rid), 'ticket', t.get('queueID')) if info['l2'] or r != l2]

    def doe(r):
        body = {'ticketID': int(tid), 'resourceID': int(rid), 'roleID': int(r)}
        try:
            return at.req('POST', f'Tickets/{int(tid)}/SecondaryResources', body)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            return at.req('POST', 'TicketSecondaryResources', body)
    r = A.met_rol(doe, rollen)
    return {'id': (r or {}).get('itemId')}


def weghalen(at, tid: int, item: int) -> None:
    try:
        at.req('DELETE', f'Tickets/{int(tid)}/SecondaryResources/{int(item)}')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        try:
            at.req('DELETE', f'TicketSecondaryResources/{int(item)}')
        except ApiFout as x:
            if x.status != 404:   # 404 = al weg
                raise


@api('sd.tweede')
def sd_tweede(c: Ctx, b: dict) -> dict:
    """{id}: tweede behandelaars van een ticket."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    return {'items': lijst(at, int(b['id'])), 'me': A._ik(at)['id']}


@api('sd.tweede.add')
def sd_tweede_add(c: Ctx, b: dict) -> dict:
    """{ids | id, resourceId? (standaard ik), roleId?}: als tweede behandelaar toevoegen (ook meerdere tickets tegelijk)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    rid = int(str(b.get('resourceId') or ik['id']).split(':')[0])
    rol = b.get('roleId') or (str(b.get('resourceId')).split(':')[1] if ':' in str(b.get('resourceId') or '') else None)
    ids = [int(i) for i in (b.get('ids') or [b.get('id')]) if i]

    def een(tid):
        try:
            r = toevoegen(at, tid, rid, rol)
            return {'id': tid, 'ok': True, 'already': bool(r.get('already'))}
        except ApiFout as e:
            return {'id': tid, 'ok': False, 'error': str(e)[:300]}
    with ThreadPoolExecutor(max_workers=2) as ex:
        uit = list(ex.map(een, ids))
    wie = 'jij' if rid == ik['id'] else 'de collega'
    ok = [x for x in uit if x['ok']]
    c.L(f'Tweede behandelaar ({wie}) toegevoegd aan {len(ok)} ticket(s).' if ok else 'Tweede behandelaar toevoegen niet gelukt.')
    return {'results': uit, 'ok': len(ok), 'failed': len(uit) - len(ok), 'items': lijst(at, ids[0]) if len(ids) == 1 else None}


@api('sd.tweede.weg')
def sd_tweede_weg(c: Ctx, b: dict) -> dict:
    """{id, itemId}: tweede behandelaar van het ticket halen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    weghalen(at, int(b['id']), int(b['itemId']))
    c.L('Tweede behandelaar van het ticket gehaald.')
    return {'items': lijst(at, int(b['id']))}
