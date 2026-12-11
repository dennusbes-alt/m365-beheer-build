"""Project is project, ticket is ticket (v2.137.1).

Een ticket 'Uitvoering offerte <nr>' waarvan het werk via een project loopt, is geen servicedeskwerk: het komt nergens in een ticketlijst en telt
nergens mee (zelfde regel als de hardwaretickets, zie h_sdniveau.is_levering). Het blijft te vinden met zoeken en bij het verkooptraject.
Zonder project is het een gewoon ticket. Bij twijfel (Autotask onbereikbaar) blijft het ticket zichtbaar: liever dubbel dan werk kwijt.
"""
from __future__ import annotations

import logging
import re
import time

log = logging.getLogger('m365beheer')
TITEL = re.compile(r'^\s*Uitvoering offerte\s+(\S+)', re.I)
_VIA: dict = {}        # ticket -> (tot wanneer geldig, loopt via een project)
_PROJECTEN: dict = {}  # bedrijf -> (wanneer gelezen, projecten)
JA_SEC, NEE_SEC, MIS_SEC = 24 * 3600, 300, 60


def vergeet() -> None:
    """Na het maken van een project: opnieuw kijken."""
    _VIA.clear()
    _PROJECTEN.clear()


def _projecten(at, cid: int) -> list[dict]:
    x = _PROJECTEN.get(cid)
    if not x or time.time() - x[0] > NEE_SEC:
        x = _PROJECTEN[cid] = (time.time(), at.query('Projects', [{'op': 'eq', 'field': 'companyID', 'value': cid}],
                                                     ['id', 'projectName', 'description', 'opportunityID', 'projectType'], 500))
    return x[1]


def _kansen(cid: int, tid: int, nummer: str) -> tuple[set, bool]:
    """(kansen waar deze offerte of dit werkticket bij hoort, of de app al een project bij het werkticket kent)."""
    from .h_backup import GEDEELD
    from .h_contractdocs import offertes_per_kans
    rec = GEDEELD.lees_json(f'contractdocs:{cid}') or {}
    kansen, bekend = set(), False
    for kans, o in offertes_per_kans(rec).items():
        eigen = str((o.get('werkTicket') or {}).get('id') or '') == str(tid)
        if eigen or str(o.get('nummer') or '').lower() == nummer:
            kansen.add(str(kans))
            bekend = bekend or (eigen and bool(o.get('werkProject')))
    return kansen, bekend


def _zoek(at, t: dict, nummer: str) -> bool:
    tid = int(t['id'])
    cid = t.get('companyID')
    if cid is None:
        cid = ((at.req('GET', f'Tickets/{tid}') or {}).get('item') or {}).get('companyID')
    if cid is None:
        return False
    cid = int(cid)
    kansen, bekend = _kansen(cid, tid, nummer)
    if bekend:
        return True
    heel = re.compile(re.escape(nummer) + r'(?!\d)', re.I)   # OF-51 is niet OF-513
    return any(str(p.get('opportunityID') or '') in kansen or heel.search(f"{p.get('projectName') or ''}\n{p.get('description') or ''}") for p in _projecten(at, cid))


def via_project(t: dict) -> bool:
    m = TITEL.match(str((t or {}).get('title') or ''))
    if not m or t.get('id') is None:
        return False
    x = _VIA.get(t['id'])
    if x and time.time() < x[0]:
        return x[1]
    from . import h_autotask as A
    try:
        ja = _zoek(A._at(), t, m[1].lower())   # noqa: SLF001
        _VIA[t['id']] = (time.time() + (JA_SEC if ja else NEE_SEC), ja)
    except Exception as e:  # noqa: BLE001 - een ticketlijst mag hier nooit op stuklopen
        log.info('Loopt ticket %s via een project: %s', t['id'], str(e)[:160])
        ja = bool(x and x[1])
        _VIA[t['id']] = (time.time() + MIS_SEC, ja)
    return ja
