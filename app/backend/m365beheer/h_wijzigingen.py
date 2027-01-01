"""Maandwijzigingen voor Exact: elke wijziging in wat een klant maandelijks afneemt (licenties, telefonie, pakketten,
abonnementen/diensten) die nog in Exact moet worden verwerkt.

Bij Justdata betekent 'Ready to Invoice' in Autotask: afgerond, met een abonnements-, licentie-, telefonie- of pakketwijziging die nog in
Exact moet. De app legt die wijzigingen vast en laat ze in Facturatie > Maandwijzigingen afvinken:
- Elke aanpassing van een contract via de app (`h_licenties.contract_aanpassen`: licentie afronden, bedrijfsvenster +/-, Kaseya-diensten,
  Pax8 gelijkzetten, licentievergelijking, Kaseya-controle) wordt hier vanzelf geregistreerd (`registreer`), met het ticket erbij als dat
  bekend is (`ticket_context`). Een nieuw samengesteld contract telt als abonnementswijziging (`los`).
- Afronden als 'Ready to Invoice' kan alleen met een opgegeven wijziging (h_licenties.afronden_controleren): die wordt een licentie- of
  telefonieaanvraag die de directie in Pax8/IPOne en op het contract verwerkt; dan komt hij hier.
- Afvinken (`lic.mw.exact`, directie/facturatie): verwerkt in Exact (wie, wanneer, eventueel opmerking). Zijn alle wijzigingen van een
  ticket verwerkt en staat er geen aanvraag meer open, dan gaat het ticket van Ready to Invoice naar Complete.
Gedeeld 'maandwijzigingen' = {items: [...], migrated}; verwerkte wijzigingen ouder dan 400 dagen worden opgeruimd.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
SLEUTEL = 'maandwijzigingen'
SOORTEN = {'licentie': 'Licentie', 'telefonie': 'Telefonie', 'pakket': 'Pakket', 'abonnement': 'Abonnement/dienst', 'contract': 'Nieuw contract'}
_lock = threading.Lock()
_RTI_LOCK = threading.Lock()
MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']
_REG = threading.local()
_NAMEN: dict = {}


def _mag_afvinken(c: Ctx) -> bool:
    from .rechten import is_facturatie
    return is_directie(c.staat) or is_facturatie(c.staat)


def _lees(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(SLEUTEL, 0 if vers else 30)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault('items', [])
    return d


def _opschonen(d: dict) -> None:
    grens = datetime.now().timestamp() - 400 * 86400
    d['items'] = [x for x in d['items'] if not x.get('exact') or (x.get('ts') or 0) > grens]


def _wijzig(fn):
    """De gedeelde lijst vers lezen, met fn(d) aanpassen en wegschrijven. Legt een collega op hetzelfde moment iets vast, dan blijft dat
    staan (anders kwam die wijziging nooit in Exact)."""
    from .h_afwijkingen import muteer

    def doe(d: dict):
        d.setdefault('items', [])
        uit = fn(d)
        _opschonen(d)
        return uit
    with _lock:
        return muteer(SLEUTEL, doe)


def _schrijf(d: dict) -> None:
    _opschonen(d)
    GEDEELD.schrijf_raw(SLEUTEL, json.dumps(d, ensure_ascii=False, separators=(',', ':')))


def soort_van(naam: str, kind: str = 'service', prijs_vast=None) -> str:
    n = str(naam or '')
    if kind == 'bundle':
        return 'pakket'
    try:   # eigen abonnementen (Intune-beheer, Secudoc) eerst: 'Intune' in de naam is geen Microsoft-licentie
        from .h_abonnementen import is_abonnement
        if is_abonnement(n):
            return 'abonnement'
    except Exception:  # noqa: BLE001
        pass
    if prijs_vast == 0 or re.search(r'ipone|telefon|voip|\bsim\b|mobiel|toestel|nummer', n, re.I):
        return 'telefonie'
    if re.search(r'microsoft|365|exchange|office|teams|entra|intune|defender|copilot|visio|project|power ?bi|maand-maand|maand-jaar|jaar-jaar|jaarcommitment', n, re.I):
        return 'licentie'
    return 'abonnement'


@contextmanager
def ticket_context(**info):
    """Contractwijzigingen binnen dit blok horen bij dit ticket/deze aanvraag (of: uit=True = niet registreren)."""
    oud = getattr(_REG, 'info', None)
    _REG.info = {**(oud or {}), **info, 'n': 0}
    try:
        yield _REG.info
    finally:
        _REG.info = oud


def _bedrijfsnaam(at, cid) -> str:
    if cid in (None, ''):
        return ''
    if cid not in _NAMEN:
        try:
            _NAMEN[cid] = str((at.req('GET', f'Companies/{int(cid)}').get('item') or {}).get('companyName') or '')
        except ApiFout:
            return ''
    return _NAMEN[cid]


def _ik_naam(at) -> str:
    try:
        from . import h_autotask as A
        return str(A.ik_namens(at).get('name') or '')
    except Exception:  # noqa: BLE001
        return ''


def per_ticket() -> dict:
    """{ticketId: aantal maandwijzigingen}: een ticket met een geregistreerde licentie-/abonnementswijziging rondt af als Ready to Invoice. Faalt nooit."""
    uit: dict = {}
    try:
        for y in _lees(False).get('items', []):
            if str(y.get('ticketId') or '').isdigit():
                uit[int(y['ticketId'])] = uit.get(int(y['ticketId']), 0) + 1
    except Exception:  # noqa: BLE001
        pass
    return uit


def toevoegen(x: dict) -> dict:
    nu = datetime.now()
    e = {'id': uuid.uuid4().hex[:10], 'ts': nu.timestamp(), 'at': nu.strftime('%Y-%m-%d %H:%M'), 'month': nu.strftime('%Y-%m'), 'exact': None, **x}
    _wijzig(lambda d: d['items'].append(e))
    return e


def rti_ticket(at, company_id, company: str, tekst: str) -> tuple:
    """Wijziging zonder ticket (bedrijfsvenster, nieuw contract uit Sales, beginstand met Exact, licentieaanvraag zonder ticket): die komt op
    een ticket op Ready to Invoice van deze klant voor deze maand (een per klant per maand, notitie per wijziging), zodat ELKE wijziging in
    de Ready to Invoice-bak staat. Staat alles in Exact, dan gaat dat ticket vanzelf naar Complete (_ticket_klaar). Geeft (id, nummer)."""
    from . import h_autotask as A
    if company_id in (None, ''):
        return None, ''
    try:
        st = A.eindstatussen(at).get('invoice')
        if st is None:
            return None, ''
        nu = datetime.now()
        sleutel = f'{int(company_id)}@{nu:%Y-%m}'
        inst = A._instellingen()
        with _RTI_LOCK:
            bekend = (_lees(True).get('rti') or {}).get(sleutel)
            if bekend:
                try:
                    t = at.req('GET', f"Tickets/{int(bekend['id'])}").get('item') or {}
                    if str(t.get('status')) == str(st):
                        A._notitie(at, int(bekend['id']), 'Abonnementswijziging (Exact)', tekst, inst)
                        return int(bekend['id']), bekend.get('number') or ''
                except ApiFout as e:
                    log.info('Ready to Invoice-ticket %s: %s', bekend.get('id'), e)
            ik = A.ik_namens(at)
            titel = f"Abonnementswijzigingen {MAANDEN[nu.month - 1]} {nu.year}: verwerken in Exact"
            oms = ('Wijzigingen in wat deze klant per maand afneemt (licenties, abonnementen, pakketten, telefonie, nieuwe contracten). '
                   'Verwerken in Exact via Facturatie > Abonnementswijzigingen; daarna gaat dit ticket vanzelf naar Complete.\n\n' + tekst)
            t = A._nieuw_ticket(at, int(company_id), titel[:250], oms[:7900], ik, inst)
            try:
                at.req('PATCH', 'Tickets', {'id': t['id'], 'status': st, 'resolution': 'Abonnementswijziging, te verwerken in Exact.'})
            except ApiFout as e:
                log.info('Ticket %s op Ready to Invoice: %s', t.get('number'), e)

            def onthoud(d: dict) -> None:
                d.setdefault('rti', {})[sleutel] = {'id': t['id'], 'number': t.get('number') or ''}
                d['rti'] = dict(list(d['rti'].items())[-400:])
            _wijzig(onthoud)
            log.info('Ready to Invoice-ticket %s voor abonnementswijzigingen van %s', t.get('number'), company or company_id)
            return t['id'], t.get('number') or ''
    except Exception as e:  # noqa: BLE001 - de wijziging zelf telt; het ticket is een hulpmiddel
        log.info('Ready to Invoice-ticket voor wijziging: %s', e)
        return None, ''


def registreer(at, con: dict, kind: str, naam_item: str, qty: int, prijs, wat: str, prijs_vast=None) -> None:
    """Aangeroepen door contract_aanpassen na een geslaagde wijziging. Faalt nooit."""
    info = getattr(_REG, 'info', None) or {}
    if info.get('uit'):
        return
    try:
        cid = con.get('companyID')
        soort = info.get('kind') or soort_van(naam_item, kind, prijs_vast)
        if kind == 'bundle':
            soort = 'pakket'
        tid, tnr = info.get('ticketId'), info.get('ticketNumber') or ''
        if not tid:   # zonder ticket: op het Ready to Invoice-ticket van deze klant voor deze maand
            tid, tnr = rti_ticket(at, cid, _bedrijfsnaam(at, cid), f"{int(qty):+d} {naam_item} op contract '{con.get('contractName') or ''}' ({wat})"
                                  + (f" door {info.get('by')}" if info.get('by') else '') + '.')
        toevoegen({'companyId': cid, 'company': _bedrijfsnaam(at, cid), 'kind': soort, 'item': str(naam_item)[:150], 'qty': int(qty),
                   'price': prijs, 'contractId': con.get('id'), 'contract': str(con.get('contractName') or '')[:150], 'result': wat,
                   'ticketId': tid, 'ticketNumber': tnr, 'requestId': info.get('aanvraag'),
                   'forWho': info.get('forWho') or '', 'by': info.get('by') or _ik_naam(at), 'source': info.get('source') or 'contract'})
        info['n'] = info.get('n', 0) + 1
    except Exception as e:  # noqa: BLE001
        log.info('Maandwijziging vastleggen: %s', e)


def los(at, company_id, company: str, kind: str, tekst: str, qty: int = 0, ticket_id=None, ticket_number: str = '', contract: str = '',
        source: str = 'app', by: str = '') -> None:
    """Wijziging zonder contractregel (bijv. nieuw contract, of een aanvraag afgerond zonder contractwijziging). Faalt nooit."""
    try:
        if not ticket_id:
            ticket_id, ticket_number = rti_ticket(at, company_id, company, str(tekst)[:3000])
        toevoegen({'companyId': company_id, 'company': company or _bedrijfsnaam(at, company_id), 'kind': kind, 'item': str(tekst)[:200], 'qty': int(qty or 0),
                   'contract': contract, 'ticketId': ticket_id, 'ticketNumber': ticket_number, 'by': by or _ik_naam(at), 'source': source})
    except Exception as e:  # noqa: BLE001
        log.info('Maandwijziging vastleggen: %s', e)


def _migreren(d: dict) -> bool:
    """Eenmalig: afgeronde licentie-/telefonieaanvragen van de laatste 2 maanden (van voor deze versie) als wijziging overnemen."""
    if d.get('migrated'):
        return False
    from .h_licenties import alle, is_tel
    grens = datetime.now().timestamp() - 62 * 86400
    for o in alle():
        if o.get('status') == 'afgerond' and (o.get('doneTs') or 0) > grens:
            ts = o['doneTs']
            d['items'].append({'id': uuid.uuid4().hex[:10], 'ts': ts, 'at': o.get('doneAt') or '', 'month': datetime.fromtimestamp(ts).strftime('%Y-%m'), 'exact': None,
                               'companyId': o.get('companyId'), 'company': o.get('company') or '', 'kind': 'telefonie' if is_tel(o) else 'licentie',
                               'item': o.get('product') or '', 'qty': o.get('qty') or 0, 'result': o.get('result') or '', 'contract': '',
                               'ticketId': o.get('ticketId'), 'ticketNumber': o.get('ticketNumber') or '', 'requestId': o.get('id'), 'forWho': o.get('forWho') or '',
                               'by': o.get('doneBy') or '', 'source': 'aanvraag'})
    d['migrated'] = True
    return True


def _rti_tickets(at) -> list[dict]:
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicedesk import _link
    st = A.eindstatussen(at).get('invoice')
    if st is None:
        return []
    t = at.query('Tickets', [{'op': 'eq', 'field': 'status', 'value': st}], ['id', 'ticketNumber', 'title', 'companyID', 'lastActivityDate', 'completedDate', 'assignedResourceID'], 500)
    namen = {y['id']: y.get('companyName') or '' for y in _in(at, 'Companies', {y.get('companyID') for y in t}, ['id', 'companyName'])}
    return [{'id': y['id'], 'number': y.get('ticketNumber') or '', 'title': y.get('title') or '', 'companyId': y.get('companyID'), 'company': namen.get(y.get('companyID'), ''),
             'date': str(y.get('completedDate') or y.get('lastActivityDate') or '')[:10], 'url': _link(at, y['id'])} for y in t]


LIC_REGEL = re.compile(r'licen|abonnement|pax8|ipone|telefoni|simkaart|mobiel abonnement|business (basic|standard|premium)|microsoft 365|office 365|'
                       r'exchange online|\b[ef][135]\b|intune|secudoc|copilot|teams (phone|premium)|entra id p|defender|\bbesteld|\bopgezegd|bestellen|opzeggen|'
                       r'pakket|maand-maand|maand-jaar|jaar-jaar|jaarcontract', re.I)
_UIT_TICKET: dict = {}   # (ticket-id's) -> (tijd, {ticketId: [regels]})


def _schone_regels(tekst: str) -> list[str]:
    uit = []
    for r in re.split(r'[\r\n]+', str(tekst or '')):
        r = re.sub(r'\s+', ' ', r).strip(' -*•\t')
        if 6 <= len(r) and LIC_REGEL.search(r) and not re.match(r'(?i)(van|from|aan|to|cc|verzonden|sent|onderwerp|subject)\s*:', r):
            uit.append(r[:220])
    return uit


def uit_ticket(at, ids: list[int]) -> dict:
    """v2.110.4: wat er in het ticket zelf over licenties/abonnementen staat (notities, tijdregels, beschrijving en oplossing), voor tickets
    op Ready to Invoice waarvan (nog) geen wijziging in de app is vastgelegd. Zo zie je ook bij oudere tickets wat er is gewijzigd. 5 min onthouden."""
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    sleutel = tuple(ids)
    item = _UIT_TICKET.get(sleutel)
    if item and time.time() - item[0] < 300:
        return item[1]
    regels: dict = {i: [] for i in ids}

    def zet(tid, tekst, bron_):
        for r in _schone_regels(tekst):
            if tid in regels and r not in [x['text'] for x in regels[tid]]:
                regels[tid].append({'text': r, 'src': bron_})
    for i in range(0, len(ids), 200):
        blok = ids[i:i + 200]
        try:
            for t in at.query('Tickets', [{'op': 'in', 'field': 'id', 'value': blok}], ['id', 'description', 'resolution'], 500):
                zet(t['id'], t.get('resolution'), 'oplossing')
                zet(t['id'], t.get('description'), 'beschrijving')
        except ApiFout as e:
            log.info('Ready to Invoice: tickets lezen: %s', e)
        try:
            for n in sorted(at.query('TicketNotes', [{'op': 'in', 'field': 'ticketID', 'value': blok}], ['ticketID', 'title', 'description', 'createDateTime'], 2000, 2000),
                            key=lambda n: str(n.get('createDateTime') or '')):
                if str(n.get('title') or '').startswith('(verwijderd)'):
                    continue
                zet(n.get('ticketID'), f"{n.get('title') or ''}\n{n.get('description') or ''}", 'notitie')
        except ApiFout as e:
            log.info('Ready to Invoice: notities lezen: %s', e)
        try:
            for x in at.query('TimeEntries', [{'op': 'in', 'field': 'ticketID', 'value': blok}], ['ticketID', 'summaryNotes', 'dateWorked'], 2000, 2000):
                zet(x.get('ticketID'), x.get('summaryNotes'), 'tijdregel')
        except ApiFout as e:
            log.info('Ready to Invoice: tijdregels lezen: %s', e)
    uit = {k: v[:10] for k, v in regels.items()}
    _UIT_TICKET.clear()
    _UIT_TICKET[sleutel] = (time.time(), uit)
    return uit


def _ticket_klaar(at, ids: set, items: list) -> tuple[int, list, list]:
    """Tickets op Ready to Invoice waarvan alle wijzigingen in Exact staan, geen aanvraag meer openstaat en niets meer in Facturatie
    openstaat (uren, producten, vaste prijs; audit C7) -> Complete. Geeft (aantal, fouten, tickets die op Ready to Invoice blijven)."""
    from . import h_autotask as A
    from .h_facturatie import tickets_met_open_facturatie
    from .h_licenties import open_aanvragen
    st_c, st_i = A.eindstatussen(at).get('complete'), A.eindstatussen(at).get('invoice')
    open_t = {int(x['ticketId']) for x in open_aanvragen() if x.get('ticketId')}
    ok, fout, blijft = 0, [], []
    vrij = [tid for tid in ids if not (tid in open_t or any(x.get('ticketId') == tid and not x.get('exact') for x in items))]
    open_f = tickets_met_open_facturatie() if vrij else set()
    if open_f is None and vrij:
        fout.append('Facturatie kon niet worden nagekeken; de tickets blijven op Ready to Invoice (probeer het zo opnieuw)')
    for tid in vrij:
        try:
            t = at.req('GET', f'Tickets/{tid}').get('item') or {}
            if str(t.get('status')) != str(st_i) or st_c is None:
                continue
            if open_f is None or int(tid) in open_f:   # uren/producten nog in Facturatie: 'Verwerkt in Exact' zet hem op Complete
                blijft.append(str(t.get('ticketNumber') or tid))
                continue
            at.req('PATCH', 'Tickets', {'id': tid, 'status': st_c})
            ok += 1
        except ApiFout as e:
            fout.append(f'{tid}: {str(e)[:120]}')
    return ok, fout, blijft


HERSTEL_VERGELIJKING = ('2026-12-06 11:50', '2026-12-06 11:57')   # 'Alles gelijk aan Pax8' van v2.117.1 (zie herstel_vergelijking)


def herstel_vergelijking(at) -> dict:
    """Eenmalig (v2.117.2): 'Alles gelijk aan Pax8' in de licentievergelijking registreerde op 6-12-2026 elke correctie als
    abonnementswijziging voor Exact en maakte per klant een Ready to Invoice-ticket. Dat was een historische correctie (staat al in
    Exact). Hier: die wijzigingen weg uit de lijst (naar het correctielogboek van de licentievergelijking, zodat de Autotask-aanpassing
    daar terug te draaien is), de 'rti'-verwijzingen weg en die tickets met een notitie op Complete. Alleen regels uit dat tijdvak, met
    bron 'contract', niet in Exact, op een ticket dat in die maand door de app als Ready to Invoice-ticket is gemaakt. Faalt nooit."""
    from . import h_autotask as A
    uit = {'removed': 0, 'tickets': 0}
    try:
        with _lock:
            d = _lees(True)
            if d.get('herstel_lic_20261206'):
                return uit
            van, tot = HERSTEL_VERGELIJKING
            rti = {int(v['id']): k for k, v in (d.get('rti') or {}).items() if k.endswith('@2026-12') and v.get('id')}
            weg = [x for x in d['items'] if x.get('source') == 'contract' and not x.get('exact') and van <= str(x.get('at') or '') <= tot
                   and x.get('ticketId') and int(x['ticketId']) in rti]
            tickets = {int(x['ticketId']) for x in weg}
            # alleen tickets waar NIETS anders op staat dan deze regels
            tickets = {t for t in tickets if not any(int(y.get('ticketId') or 0) == t and y not in weg for y in d['items'])}
            weg = [x for x in weg if int(x['ticketId']) in tickets]
            ids = {x['id'] for x in weg}
            d['items'] = [x for x in d['items'] if x['id'] not in ids]
            for t in tickets:
                d['rti'].pop(rti[t], None)
            d['herstel_lic_20261206'] = {'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'removed': len(weg), 'tickets': sorted(tickets)}
            _schrijf(d)
        uit['removed'] = len(weg)
        if weg:   # in het correctielogboek: daar is de Autotask-aanpassing terug te draaien
            from .h_licentievergelijk import CORRECTIES, _lock as lv_lock, _runs
            run = {'id': 'herstel-20261206', 'at': weg[0].get('at') or '', 'by': weg[0].get('by') or '',
                   'title': "Alles gelijk aan Pax8 (6-12-2026): stond ten onrechte bij Abonnementswijzigingen (Exact)",
                   'changes': [{'id': x['id'], 'companyId': x.get('companyId'), 'company': x.get('company') or '', 'contractId': x.get('contractId'),
                                'serviceId': None, 'service': x.get('item') or '', 'name': x.get('item') or '', 'delta': int(x.get('qty') or 0), 'undone': False}
                               for x in weg]}
            with lv_lock:
                lijst = [r for r in _runs(True) if r.get('id') != run['id']] + [run]
                GEDEELD.schrijf_raw(CORRECTIES, json.dumps(lijst[-60:], ensure_ascii=False, separators=(',', ':')))
        st_c, st_i = A.eindstatussen(at).get('complete'), A.eindstatussen(at).get('invoice')
        inst = A._instellingen()
        for tid in sorted(tickets):
            try:
                t = at.req('GET', f'Tickets/{tid}').get('item') or {}
                if st_c is None or str(t.get('status')) != str(st_i):
                    continue
                A._notitie(at, tid, 'Ten onrechte aangemaakt',
                           'Dit ticket is automatisch aangemaakt door de licentievergelijking (Alles gelijk aan Pax8). Dat was een historische '
                           'correctie van Autotask; deze licenties staan al in Exact. Er hoeft niets in Exact te gebeuren.', inst)
                at.req('PATCH', 'Tickets', {'id': tid, 'status': st_c, 'resolution': 'Ten onrechte aangemaakt door de licentievergelijking; niets te verwerken in Exact.'})
                uit['tickets'] += 1
            except ApiFout as e:
                log.info('Herstel licentievergelijking: ticket %s: %s', tid, e)
        log.info('Herstel licentievergelijking 6-12-2026: %s wijziging(en) weg, %s ticket(s) op Complete', uit['removed'], uit['tickets'])
    except Exception as e:  # noqa: BLE001
        log.info('Herstel licentievergelijking: %s', e)
    return uit


def tickets_met_open_wijziging() -> set:
    """Ticket-id's met een maandwijziging die nog niet in Exact staat of een licentieaanvraag die nog openstaat. Zulke tickets blijven op
    Ready to Invoice (ook als Facturatie de uren van dat ticket verwerkt): pas als de wijziging in Exact staat, gaat het naar Complete."""
    from .h_licenties import open_aanvragen
    uit = {int(x['ticketId']) for x in open_aanvragen() if x.get('ticketId')}
    try:
        uit |= {int(x['ticketId']) for x in _lees(False).get('items', []) if x.get('ticketId') and not x.get('exact')}
    except Exception as e:  # noqa: BLE001 - liever een ticket te veel open dan de factuur tegenhouden
        log.info('Maandwijzigingen lezen voor facturatie: %s', e)
    return uit


# ---------------------------------------------------------------- API
@api('lic.mw.lijst')
def lic_mw_lijst(c: Ctx, b: dict) -> dict:
    """{month?: 'JJJJ-MM' | 'open' (alles wat nog niet in Exact staat, standaard)}: wijzigingen per klant + tickets op Ready to Invoice."""
    from . import h_autotask as A
    from .h_licenties import open_aanvragen, is_tel, alle as alle_aanvragen
    _zet_auth(c)
    herstel = {}
    if _mag_afvinken(c) and not _lees(False).get('herstel_lic_20261206'):
        try:
            herstel = herstel_vergelijking(A._at())
            b = {**b, 'fresh': True}
        except ApiFout as e:
            log.info('Herstel licentievergelijking: %s', e)
    with _lock:
        d = _lees(bool(b.get('fresh')))
        if not d.get('migrated'):
            d = _lees(True)
            if _migreren(d):
                _schrijf(d)
    maand = str(b.get('month') or 'open')
    items = [x for x in d['items'] if not x.get('exact')] if maand == 'open' else [x for x in d['items'] if x.get('month') == maand]
    rti, fout = [], ''
    try:
        at = A._at()
        rti = _rti_tickets(at)
    except ApiFout as e:
        at, fout = None, str(e)[:200]
    alle_items = d['items']
    aanvr = open_aanvragen()
    alle_aanvr = alle_aanvragen()
    for t in rti:
        eigen = [x for x in alle_items if str(x.get('ticketId')) == str(t['id'])]
        t['changes'] = len(eigen)
        t['changesOpen'] = sum(1 for x in eigen if not x.get('exact'))
        t['requestsOpen'] = [{'id': x['id'], 'text': f"{x.get('qty', 0):+d} {x.get('product')}", 'status': x.get('status'), 'tel': is_tel(x)}
                             for x in aanvr if str(x.get('ticketId')) == str(t['id'])]
        # v2.110.4: per ticket precies wat er besteld/opgezegd/gewijzigd is (eis gebruiker: bij Ready to Invoice de licentie echt zien)
        det = [{'kind': x.get('kind') or '', 'qty': x.get('qty') or 0, 'text': str(x.get('item') or ''), 'forWho': x.get('forWho') or '',
                'contract': x.get('contract') or '', 'by': x.get('by') or '', 'at': x.get('at') or '', 'state': 'exact' if x.get('exact') else 'open'} for x in eigen]
        gezien = {str(x.get('requestId')) for x in eigen if x.get('requestId')}
        for x in alle_aanvr:
            if str(x.get('ticketId')) != str(t['id']) or (x.get('status') == 'afgerond' and str(x.get('id')) in gezien):
                continue
            det.append({'kind': 'telefonie' if is_tel(x) else 'licentie', 'qty': x.get('qty') or 0,
                        'text': str(x.get('product') or '') + (f" ({x['termLabel']})" if x.get('termLabel') and '(' not in str(x.get('product')) else ''),
                        'forWho': x.get('forWho') or '', 'contract': x.get('result') or '', 'by': x.get('doneBy') or x.get('by') or '',
                        'at': x.get('doneAt') or x.get('at') or '', 'until': x.get('until') or '',
                        'state': {'open': 'requested', 'opgepakt': 'picked'}.get(x.get('status'), 'done')})
        t['details'] = det
    zonder = [t['id'] for t in rti if not t['details']]
    if at is not None and zonder:
        try:
            gevonden = uit_ticket(at, zonder)
        except Exception as e:  # noqa: BLE001 - hulpinformatie
            log.info('Ready to Invoice: uit het ticket lezen: %s', e)
            gevonden = {}
        for t in rti:
            if not t['details']:
                t['fromTicket'] = gevonden.get(t['id']) or []
    klanten: dict = {}
    for x in sorted(items, key=lambda x: x.get('ts') or 0):
        k = klanten.setdefault(str(x.get('companyId')), {'id': x.get('companyId'), 'name': x.get('company') or '', 'items': [], 'open': 0})
        k['items'].append(x)
        k['open'] += 0 if x.get('exact') else 1
    # aanvragen die de directie nog moet verwerken (Pax8/IPOne + contract): komen daarna als wijziging
    wacht = [{'id': x['id'], 'company': x.get('company') or '', 'companyId': x.get('companyId'), 'text': f"{x.get('qty', 0):+d} {x.get('product')}",
              'kind': 'telefonie' if is_tel(x) else 'licentie', 'status': x.get('status'), 'ticketId': x.get('ticketId'), 'ticketNumber': x.get('ticketNumber') or '',
              'by': x.get('by') or '', 'at': x.get('at') or '', 'atClose': bool(x.get('atClose'))} for x in aanvr]
    nu = datetime.now()
    maanden = [f'{nu.year - (nu.month - 1 - i < 0)}-{(nu.month - 1 - i) % 12 + 1:02d}' for i in range(0, 12)]
    return {'month': maand, 'months': maanden, 'customers': sorted(klanten.values(), key=lambda k: k['name'].lower()), 'readyToInvoice': sorted(rti, key=lambda t: (t['company'].lower(), t['date'])),
            'rtiError': fout, 'pending': wacht, 'kinds': SOORTEN, 'canCheck': _mag_afvinken(c), 'repaired': herstel,
            'totals': {'open': sum(1 for x in alle_items if not x.get('exact')), 'shown': len(items),
                       'rtiWithout': sum(1 for t in rti if not t['changes'] and not t['requestsOpen'])}}


@api('lic.mw.exact')
def lic_mw_exact(c: Ctx, b: dict) -> dict:
    """{ids, done: bool, note?, closeTickets?: bool (standaard ja)}: verwerkt in Exact (of terugzetten)."""
    from . import h_autotask as A
    _zet_auth(c)
    if not _mag_afvinken(c):
        raise ApiFout('Afvinken voor Exact doet de directie.')
    ids = {str(x) for x in (b.get('ids') or [])}
    if not ids:
        raise ApiFout('Kies minstens een wijziging.')
    at = A._at()
    wie = _ik_naam(at)

    def vink(d: dict) -> tuple:
        tickets, n = set(), 0
        for x in d['items']:
            if x['id'] in ids:
                x['exact'] = {'by': wie, 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'note': str(b.get('note') or '')[:300]} if b.get('done', True) else None
                n += 1
                if x.get('ticketId'):
                    tickets.add(int(x['ticketId']))
        if not n:
            raise ApiFout('Deze wijzigingen staan niet meer in de lijst. Ververs het scherm.')
        return tickets, n, list(d['items'])
    tickets, n, items = _wijzig(vink)
    ok, fout, blijft = (0, [], [])
    if b.get('done', True) and b.get('closeTickets', True) and tickets:
        ok, fout, blijft = _ticket_klaar(at, tickets, items)
    c.L(f"Maandwijzigingen: {n} {'verwerkt in Exact' if b.get('done', True) else 'teruggezet'}" + (f'; {ok} ticket(s) van Ready to Invoice naar Complete' if ok else '')
        + (f"; blijft op Ready to Invoice (nog open in Facturatie): {', '.join(blijft)}" if blijft else '') + '.')
    return {'changed': n, 'closed': ok, 'errors': fout, 'kept': blijft}


@api('lic.mw.nieuw')
def lic_mw_nieuw(c: Ctx, b: dict) -> dict:
    """{companyId, company, kind, text, qty?, ticketId?, ticketNumber?}: wijziging zelf vastleggen (bijv. buiten de app gewijzigd)."""
    from . import h_autotask as A
    _zet_auth(c)
    if not _mag_afvinken(c):
        raise ApiFout('Wijzigingen zelf vastleggen doet de directie.')
    if b.get('kind') not in SOORTEN:
        raise ApiFout('Kies de soort wijziging.')
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 3 or b.get('companyId') in (None, ''):
        raise ApiFout('Vul de klant en de wijziging in.')
    try:
        aantal = int(b.get('qty') or 0)
    except (TypeError, ValueError):
        raise ApiFout('Vul het aantal in als heel getal (bijv. 1 of -1).') from None
    at = A._at()
    e = toevoegen({'companyId': int(b['companyId']), 'company': str(b.get('company') or '') or _bedrijfsnaam(at, b['companyId']), 'kind': b['kind'], 'item': tekst[:200],
                   'qty': aantal, 'contract': '', 'ticketId': int(b['ticketId']) if b.get('ticketId') else None,
                   'ticketNumber': str(b.get('ticketNumber') or ''), 'by': _ik_naam(at), 'source': 'handmatig'})
    c.L(f"Maandwijziging vastgelegd: {tekst} ({e['company']}).")
    return {'item': e}


@api('lic.mw.weg')
def lic_mw_weg(c: Ctx, b: dict) -> dict:
    """{id}: verkeerd vastgelegde wijziging weghalen (directie)."""
    _zet_auth(c)
    if not _mag_afvinken(c):
        raise ApiFout('Alleen de directie haalt een wijziging weg.')

    def weg(d: dict) -> None:
        d['items'] = [x for x in d['items'] if x['id'] != str(b.get('id'))]
    _wijzig(weg)
    return {}


@api('lic.mw.geen')
def lic_mw_geen(c: Ctx, b: dict) -> dict:
    """{ids}: tickets op Ready to Invoice zonder wijziging (er hoefde niets in Exact) -> Complete."""
    from .h_licenties import lic_rti_klaar
    return lic_rti_klaar(c, b)
