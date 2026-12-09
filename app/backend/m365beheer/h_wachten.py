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
    'klant': ('Wachten op de klant', r'customer|klant|client'),
}


def statussen(at) -> dict:
    """{soort: {'value', 'label'} | None} uit de ticketstatus-picklist. Ontbreekt de eigen status, dan: leverancier -> derde partij,
    bij leverancier/derde anders een algemene wachtstatus (wait/wacht/on hold/pending, niet die van de klant). None = geen
    passende status: dan zet wacht() alleen een notitie (geen fout)."""
    pl = at.picklists('Tickets').get('status', [])
    uit = {}
    for soort, (_, patroon) in SOORTEN.items():
        p = next((p for p in pl if re.search(r'wait|wacht', str(p.get('label') or ''), re.I) and re.search(patroon, str(p.get('label') or ''), re.I)), None)
        uit[soort] = {'value': p['value'], 'label': p['label']} if p else None
    alg = next((p for p in pl if re.search(r'wait|wacht|on ?hold|pending', str(p.get('label') or ''), re.I)
                and not re.search(SOORTEN['klant'][1], str(p.get('label') or ''), re.I)), None)
    if not uit['leverancier'] and uit['derde']:
        uit['leverancier'] = uit['derde']
    for soort in ('leverancier', 'derde'):   # collega niet: die moet herkenbaar blijven (licentieaanvragen hervatten)
        if not uit[soort] and alg:
            uit[soort] = {'value': alg['value'], 'label': alg['label']}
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


def doel(at, soort: str) -> dict | None:
    return statussen(at).get(soort)


def wacht(at, tid: int, soort: str, reden: str, ik: dict, inst: dict) -> str:
    """Ticket op een wachtstatus zetten (vorige status onthouden + notitie). Geeft het label terug.
    Is er in Autotask geen passende wachtstatus, dan blijft de status zoals hij is en komt alleen de notitie op het ticket
    (geen fout: het ticket, de bestelling of de aanvraag is gewoon gelukt)."""
    from . import h_autotask as A
    st = doel(at, soort)
    naam = SOORTEN[soort][0]
    if not st:
        log.info("Wachten ticket %s: geen wachtstatus in Autotask ('%s'); alleen een notitie.", tid, naam)
        try:
            A._notitie(at, int(tid), f"{naam} - {ik['name']}", f"{naam}." + (f"\nReden: {reden}" if reden else ''), inst)
        except ApiFout as e:
            log.info('Notitie bij wachten (ticket %s): %s', tid, e)
        return f'{naam.lower()} (als notitie; status ongewijzigd)'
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


# ---------------------------------------------------------------- automatisch (v2.121.5)
# Wat buiten het ticket loopt bepaalt de status: een bestelling onderweg = wachten op leverancier (bestaat die status niet: derde
# partij), iets wat een collega nog moet doen (sales bestellen, offerte maken/goedkeuren/versturen, licentieaanvraag bij de
# directie) = wachten op collega, een offerte bij de klant = wachten op de klant. Is alles klaar, dan gaat het ticket terug naar
# In Progress, maar alleen als het nog op de door de app gezette wachtstatus staat. De app past de status alleen aan als de
# gewenste stand verandert: zet een medewerker hem zelf anders, dan blijft dat zo tot er weer iets verandert (bijv. besteld -> binnen).
AUTO = 'servicedesk-autowacht'   # gedeeld: {ticketId: {soort, status (waarde), at}}
PRIO = {'leverancier': 3, 'klant': 2, 'collega': 1}
_auto = {'timer': None, 'laatst': 0.0}
_auto_lk = threading.Lock()
_auto_run = threading.Lock()


def gewenst() -> dict:
    """{ticketId: (soort, reden)} uit bestellingen, offerteaanvragen en licentieaanvragen."""
    from .h_licenties import _stand as lic_stand
    from .h_offerteaanvraag import _stand as oa_stand
    from .h_voorraad import _stand as vr_stand
    per: dict = {}

    def zet(tid, soort, reden):
        try:
            tid = int(tid)
        except (TypeError, ValueError):
            return
        oud = per.get(tid)
        if not oud or PRIO[soort] > PRIO[oud[0]]:
            per[tid] = (soort, [reden])
        elif oud[0] == soort:
            oud[1].append(reden)
    for o in vr_stand()['orders']:
        if o.get('noWait'):
            continue
        wat = f"{o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}"
        if o.get('status') == 'open':
            zet(o.get('ticketId'), 'collega', f'{wat}: sales moet het nog bestellen')
        elif o.get('status') == 'besteld':
            zet(o.get('ticketId'), 'leverancier', f"{wat}: besteld" + (f" bij {o['supplier']}" if o.get('supplier') else '') + ', onderweg')
    for o in oa_stand():
        s, nr = o.get('status'), f"Offerte {o.get('nr') or ''}".strip()
        if s in ('aangevraagd', 'in_behandeling'):
            zet(o.get('ticketId'), 'collega', f'{nr}: sales maakt de offerte')
        elif s == 'ter_goedkeuring':
            zet(o.get('ticketId'), 'collega', f'{nr}: wacht op interne goedkeuring')
        elif s == 'goedgekeurd':
            zet(o.get('ticketId'), 'collega', f'{nr}: sales stuurt hem naar de klant')
        elif s == 'verstuurd':
            zet(o.get('ticketId'), 'klant', f'{nr}: bij de klant, wacht op akkoord')
        elif s == 'in_uitvoering':
            zet(o.get('ticketId'), 'collega', f'{nr}: akkoord, sales zet het in gang')
    for x in lic_stand():
        if x.get('status') in ('open', 'opgepakt'):
            zet(x.get('ticketId'), 'collega', f"Licentieaanvraag {x.get('qty', 0):+d} {x.get('product') or ''}: bij de directie")
    return {tid: (s, '; '.join(dict.fromkeys(r))) for tid, (s, r) in per.items()}


def _onthouden(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(AUTO, 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def plan(wacht_sec: float = 3.0) -> None:
    """Na een wijziging (bestelling, offerte, licentie) en periodiek: op de achtergrond bijwerken (samengevoegd)."""
    with _auto_lk:
        if _auto['timer'] is not None:
            return
        t = threading.Timer(wacht_sec, _draai)
        t.daemon = True
        _auto['timer'] = t
    t.start()


def periodiek() -> None:
    """Vanuit de meldingen (elke minuut): hooguit eens per 2 minuten (pakbonnen en Signify wijzigen de stand ook)."""
    import time
    if time.time() - _auto['laatst'] > 120:
        _auto['laatst'] = time.time()
        plan(1.0)


def _draai() -> None:
    with _auto_lk:
        _auto['timer'] = None
    if not _auto_run.acquire(blocking=False):
        plan(10.0)
        return
    try:
        bijwerken()
    except Exception as e:  # noqa: BLE001 - nooit een actie of de meldingen hinderen
        log.info('Automatische wachtstatus: %s', str(e)[:300])
    finally:
        _auto_run.release()


def bijwerken() -> list[str]:
    """Tickets waarvan de gewenste stand veranderde bijwerken. Geeft regels terug (voor het logboek en de test)."""
    from . import h_autotask as A
    if A._sleutel() is None:
        return []
    wil = gewenst()
    onth = _onthouden()
    opnieuw = {k for k, v in onth.items() if v.get('skip') == 'geen status'}   # eerder geen status: opnieuw proberen zodra die er is
    werk = [(tid, s) for tid, s in wil.items() if (onth.get(str(tid)) or {}).get('soort') != s[0] or str(tid) in opnieuw]
    werk += [(int(k), None) for k in onth if int(k) not in wil]
    if not werk:
        return []
    at = A._at()
    werk = [(tid, w) for tid, w in werk if not (w and str(tid) in opnieuw and (onth[str(tid)].get('soort') == w[0]) and not doel(at, w[0]))]
    if not werk:
        return []
    ik, inst = A.ik_namens(at), A._instellingen()
    auto_ik = {**ik, 'name': f"{ik.get('name') or 'Justdata beheer'} (automatisch)"}
    e = A.eindstatussen(at, inst)
    klaar = {str(x) for x in A._klaar(at, 'Tickets') | {e.get('complete'), e.get('invoice')} if x is not None}
    uit, nieuw, weg = [], {}, []
    for tid, w in werk[:40]:   # per ronde begrensd (eerste keer kunnen het er veel zijn); de rest volgt de volgende ronde
        try:
            t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
        except ApiFout as fout:
            log.info('Automatische wachtstatus ticket %s: %s', tid, fout)
            continue
        if not t or str(t.get('status')) in klaar:   # afgerond: nooit aanraken
            if w:
                nieuw[str(tid)] = {'soort': w[0], 'status': None, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'skip': 'afgerond'}
            else:
                weg.append(str(tid))
            continue
        if w is None:   # niets meer buiten het ticket: hervatten als het nog op onze wachtstatus staat
            o = onth.get(str(tid)) or {}
            if o.get('status') is not None and str(t.get('status')) == str(o['status']):
                try:
                    label = hervat(at, int(tid), 'Alles wat buiten het ticket liep (bestelling, offerte of licentie) is klaar: het ticket kan weer verder.', auto_ik, inst)
                    uit.append(f"Ticket {t.get('ticketNumber')}: hervat ({label})")
                except ApiFout as fout:
                    log.info('Automatisch hervatten ticket %s: %s', tid, fout)
                    continue
            weg.append(str(tid))
            continue
        soort, reden = w
        d_st = doel(at, soort)
        if not d_st:   # geen wachtstatus in Autotask: stil overslaan (één keer per stand, dus geen herhaalde notities)
            nieuw[str(tid)] = {'soort': soort, 'status': None, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'skip': 'geen status'}
            continue
        if str(t.get('status')) != str(d_st['value']):
            try:
                wacht(at, int(tid), soort, reden, auto_ik, inst)
                uit.append(f"Ticket {t.get('ticketNumber')}: {d_st['label']} ({reden})")
            except ApiFout as fout:
                log.info('Automatische wachtstatus ticket %s: %s', tid, fout)
                continue
        nieuw[str(tid)] = {'soort': soort, 'status': d_st['value'], 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
    with _lock:
        d = _onthouden(True)
        d.update(nieuw)
        for k in weg:
            d.pop(k, None)
        GEDEELD.schrijf_raw(AUTO, json.dumps(d))
    for r in uit:
        log.info('Automatische wachtstatus: %s', r)
    if uit:
        _wis()
    return uit
