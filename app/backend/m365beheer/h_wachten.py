"""Wachtstatussen op tickets: wachten op leverancier (product besteld), wachten op derde partij (bijv. Microsoft support) en
wachten op collega (bijv. licentieaanvraag bij de directie). Met hervatten terug naar de vorige status.

- De statussen komen uit de Autotask-picklist (herkend op naam, Engels of Nederlands). Bestaan ze niet, dan geeft de app een
  melding: ze moeten in Autotask zelf worden aangemaakt (Admin > Service Desk > Ticket Statuses). Of de SLA-klok bij een status
  stilstaat, stel je ook in Autotask in; de app telt wachtende tickets niet als 'over de deadline'.
- Bij wachten onthoudt de app de vorige status (gedeeld, 'servicedesk-wachten'), zodat hervatten precies teruggaat. Op het ticket
  komt een notitie met de reden en wie het deed.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
_lock = threading.Lock()

SOORTEN = {
    'leverancier': ('Wachten op leverancier', r'vendor|supplier|leverancier|material|materiaal'),
    'derde': ('Wachten op derde partij', r'third|derde|3rd|external|extern'),
    'collega': ('Wachten op collega', r'colleague|collega|co-worker|intern'),
}


def statussen(at) -> dict:
    """{soort: {'value', 'label'} | None} uit de ticketstatus-picklist."""
    pl = at.picklists('Tickets').get('status', [])
    uit = {}
    for soort, (_, patroon) in SOORTEN.items():
        p = next((p for p in pl if re.search(r'wait|wacht', str(p.get('label') or ''), re.I) and re.search(patroon, str(p.get('label') or ''), re.I)), None)
        uit[soort] = {'value': p['value'], 'label': p['label']} if p else None
    return uit


def soort_van(at, status) -> str:
    for soort, s in statussen(at).items():
        if s and str(s['value']) == str(status):
            return soort
    return ''


def _stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('servicedesk-wachten', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def wacht(at, tid: int, soort: str, reden: str, ik: dict, inst: dict) -> str:
    """Ticket op een wachtstatus zetten (vorige status onthouden + notitie). Geeft het label terug."""
    from . import h_autotask as A
    st = statussen(at).get(soort)
    naam = SOORTEN[soort][0]
    if not st:
        raise ApiFout(f"De status '{naam}' bestaat nog niet in Autotask. Maak hem aan in Autotask (Admin > Service Desk > Ticket Statuses, "
                      f"bijv. 'Waiting {'Vendor' if soort == 'leverancier' else 'Third Party' if soort == 'derde' else 'Colleague'}') en stel daar in dat de SLA stilstaat.")
    t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    with _lock:
        d = _stand(True)
        vorige = t.get('status')
        if str(vorige) == str(st['value']) or soort_van(at, vorige):   # al aan het wachten: de oorspronkelijke status bewaren
            vorige = (d.get(str(tid)) or {}).get('vorige', vorige if not soort_van(at, vorige) else None)
        at.req('PATCH', 'Tickets', {'id': int(tid), 'status': st['value']})
        d[str(tid)] = {'soort': soort, 'vorige': vorige, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': ik['name'], 'reden': reden[:300]}
        GEDEELD.schrijf_raw('servicedesk-wachten', json.dumps(d))
        GEDEELD.cache.pop('raw:servicedesk-wachten', None)
    try:
        A._notitie(at, int(tid), f"{st['label']} - {ik['name']}", f"{naam}." + (f"\nReden: {reden}" if reden else ''), inst)
    except ApiFout as e:
        log.info('Notitie bij wachten (ticket %s): %s', tid, e)
    return st['label']


def hervat(at, tid: int, notitie: str, ik: dict, inst: dict) -> str:
    """Terug naar de status van voor het wachten (anders 'In Progress'); notitie op het ticket. Geeft het label terug."""
    from . import h_autotask as A
    with _lock:
        d = _stand(True)
        oud = d.pop(str(tid), None) or {}
        pl = at.picklists('Tickets').get('status', [])
        vorige = oud.get('vorige')
        nieuw = {p['value'] for p in pl if re.fullmatch(r'\s*(new|nieuw)\s*', str(p.get('label') or ''), re.I)}
        if vorige is None or soort_van(at, vorige) or vorige in A._klaar(at, 'Tickets') or vorige in nieuw:   # hervatten = ermee verder: In Progress
            vorige = inst.get('status') or next((p['value'] for p in pl if re.search(r'in progress|in behandeling|bezig', str(p.get('label') or ''), re.I)), None)
        if vorige is None:
            raise ApiFout('Er is geen status om naar terug te gaan (In Progress) gevonden in Autotask.')
        at.req('PATCH', 'Tickets', {'id': int(tid), 'status': vorige})
        GEDEELD.schrijf_raw('servicedesk-wachten', json.dumps(d))
        GEDEELD.cache.pop('raw:servicedesk-wachten', None)
    label = next((p['label'] for p in pl if str(p['value']) == str(vorige)), str(vorige))
    try:
        A._notitie(at, int(tid), f"Hervat - {ik['name']}", (notitie or 'Het wachten is voorbij; het ticket wordt weer opgepakt.') +
                   (f"\n(Wachtte sinds {oud['at']}: {SOORTEN.get(oud.get('soort'), ('',))[0].lower()}.)" if oud.get('at') else ''), inst)
    except ApiFout as e:
        log.info('Notitie bij hervatten (ticket %s): %s', tid, e)
    return label


@api('sd.wacht.opties')
def sd_wacht_opties(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    if A._sleutel() is None:
        return {'statuses': {}, 'waiting': {}}
    return {'statuses': statussen(A._at()), 'waiting': _stand(), 'names': {k: v[0] for k, v in SOORTEN.items()}}


@api('sd.wacht')
def sd_wacht(c: Ctx, b: dict) -> dict:
    """{id, soort: leverancier|derde, reden}: ticket laten wachten (SLA staat stil als dat in Autotask zo is ingesteld)."""
    from . import h_autotask as A
    _zet_auth(c)
    soort = str(b.get('soort') or '')
    if soort not in SOORTEN:
        raise ApiFout('Kies waarop het ticket wacht.')
    at = A._at()
    label = wacht(at, int(b['id']), soort, str(b.get('reden') or '').strip(), A._ik(at), A._instellingen())
    _wis()
    c.L(f"Ticket op '{label}' gezet.")
    return {'status': label}


@api('sd.hervat')
def sd_hervat(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    label = hervat(at, int(b['id']), str(b.get('note') or '').strip(), A._ik(at), A._instellingen())
    _wis()
    c.L(f'Ticket hervat ({label}).')
    return {'status': label}


def _wis() -> None:
    try:
        from .h_servicedesk import _CACHE as C1
        from .h_sdniveau import _CACHE as C2
        C1.clear()
        C2.clear()
    except ImportError:
        pass
