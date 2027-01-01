"""Tickets samenvoegen (merge) en problems (ITIL), via de Autotask REST-API (v2.85).

Samenvoegen: de REST-API van Autotask kent GEEN merge-actie (alleen de webinterface). De app doet daarom wat Autotask zelf doet
(help 'Merging tickets'), met wat de API toestaat:
- alleen tickets van hetzelfde bedrijf, nooit Problem-tickets, maximaal 25 tegelijk. Change requests en service requests mogen wel
  (v2.129.4): de beperking van Autotask geldt alleen voor hun eigen merge-scherm;
- een ticket op een vaste prijs-contract blijft altijd bestaan (anders raakt de prijsafspraak los van het werk); twee met elk een
  eigen vaste prijs kunnen niet samen;
- tijdregels gaan naar het blijvende ticket (PATCH ticketID); weigert Autotask dat (bijv. al gefactureerd), dan blijven ze op het
  oude ticket staan (ze worden gewoon gefactureerd) en dat staat in de notitie;
- notities en de omschrijving komen als interne notitie op het blijvende ticket ('Samengevoegd: T...'), bijlagen tot 6 MB gaan mee,
  de contactpersoon wordt extra contactpersoon;
- het samengevoegde ticket krijgt een notitie met het blijvende ticketnummer en de status Complete; het blijvende ticket een notitie
  met de samengevoegde nummers.
Problems (help 'Working with problem and incident tickets'): een problem is een ticket met ticketType Problem; een incident hoort
bij hooguit één problem via problemTicketID. 'Maak er een problem van' = Autotask's 'Mark as Incident & Associate with a New
Problem': nieuw Problem-ticket (titel/omschrijving/bedrijf van het incident, in de L2-queue) en de incidenten eraan gekoppeld.
Afronden van een problem kan met al zijn open incidenten tegelijk (zoals Autotask vraagt).
"""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger(__name__)
MAX_SAMEN = 25
MAX_BIJLAGE = 6 * 1024 * 1024
_VELDEN = ['id', 'ticketNumber', 'title', 'description', 'companyID', 'contactID', 'ticketType', 'status', 'priority', 'queueID',
           'assignedResourceID', 'problemTicketID', 'createDate', 'contractID']
_CACHE: dict = {}


def _probleem_van(t: dict):
    """Het gekoppelde problem. Autotask schrijft het veld in antwoorden als problemTicketId; met alleen problemTicketID leek elk ticket ongekoppeld."""
    w = t.get('problemTicketId')
    return w if w is not None else t.get('problemTicketID')


def _soort(at, soort: str):
    """Waarde van het tickettype (incident / problem / change / service) uit de picklist."""
    from .h_servicedesk import SOORTEN
    return next((p['value'] for p in at.picklists('Tickets').get('ticketType', []) if re.search(SOORTEN[soort], str(p.get('label') or ''), re.I)), None)


def _is(at, t: dict, soort: str) -> bool:
    w = _soort(at, soort)
    return w is not None and str(t.get('ticketType')) == str(w)


def _haal(at, ids) -> dict:
    ids = sorted({int(i) for i in ids})
    if not ids:
        return {}
    return {t['id']: t for t in at.query('Tickets', [{'op': 'in', 'field': 'id', 'value': ids}], _VELDEN, len(ids) + 5, len(ids) + 5)}


def _klaar(at) -> set:
    from . import h_autotask as A
    return A._klaar(at, 'Tickets')


def _intern(at, tid: int, titel: str, tekst: str) -> None:
    """Interne notitie (nooit zichtbaar voor de klant)."""
    from .h_inlog import _post
    _post(at, {'id': tid}, titel, tekst)


def _wis(*companies) -> None:
    from . import h_autotask as A
    from .h_servicedesk import _CACHE as SC
    from .h_sdniveau import _CACHE as NC
    for cid in companies:
        if cid is not None:
            try:
                A.lijst_wissen(cid, ('t',))
            except Exception:  # noqa: BLE001
                pass
    SC.clear()
    for k in [k for k in NC if isinstance(k, tuple) and k and k[0] == 'q']:
        NC.pop(k, None)
    _CACHE.clear()


# ================================================================ samenvoegen
def _vaste(at, tickets) -> dict:
    """{ticket-id: contractnaam} van de tickets op een vaste prijs-contract."""
    per = {t['id']: t.get('contractID') for t in tickets if t.get('contractID')}
    if not per:
        return {}
    from .h_contracten import soort
    from .h_management import _in
    vast = str(soort(at, 'fixed'))
    con = {x['id']: x.get('contractName') or 'vaste prijs' for x in _in(at, 'Contracts', set(per.values()), ['id', 'contractName', 'contractType']) if str(x.get('contractType')) == vast}
    return {i: con[k] for i, k in per.items() if k in con}


@api('sd.merge.kandidaten')
def sd_merge_kandidaten(c: Ctx, b: dict) -> dict:
    """{id}: open tickets van hetzelfde bedrijf om mee samen te voegen of als incident aan een problem te koppelen, plus de open problems.
    {ids}: alleen welke van deze tickets een vaste prijs hebben (`fixed`: {id: contractnaam})."""
    from . import h_autotask as A
    from .h_servicedesk import _tickets
    _zet_auth(c)
    at = A._at()
    if b.get('ids'):
        return {'fixed': _vaste(at, _haal(at, b['ids']).values())}
    t = at.req('GET', f"Tickets/{int(b['id'])}").get('item') or {}
    if not t:
        raise ApiFout('Ticket niet gevonden.')
    lijst = [x for x in _tickets(at, [{'op': 'eq', 'field': 'companyID', 'value': t.get('companyID')}], 300) if x['id'] != t['id']]
    try:
        vast = _vaste(at, _haal(at, [t['id'], *(x['id'] for x in lijst)]).values())
    except ApiFout as e:   # bij het samenvoegen zelf wordt het opnieuw (streng) gecontroleerd
        log.info('Samenvoegen: vaste prijs niet op te vragen (%s)', str(e)[:120])
        vast = {}
    return {'tickets': lijst, 'fixed': vast, 'problems': open_problemen(at), 'self': {'kind': _kind(at, t), 'problemId': _probleem_van(t)}}


def _kind(at, t: dict) -> str:
    from .h_servicedesk import soort_van
    lab = next((p['label'] for p in at.picklists('Tickets').get('ticketType', []) if str(p['value']) == str(t.get('ticketType'))), '')
    return soort_van(lab)


@api('sd.merge')
def sd_merge(c: Ctx, b: dict) -> dict:
    """{targetId, ids}: tickets (ids) samenvoegen in het blijvende ticket (targetId)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    doel_id = int(b['targetId'])
    bron_ids = [int(i) for i in dict.fromkeys(b.get('ids') or []) if int(i) != doel_id]
    if not bron_ids:
        raise ApiFout('Kies minstens één ander ticket om samen te voegen.')
    if len(bron_ids) > MAX_SAMEN:
        raise ApiFout(f'Maximaal {MAX_SAMEN} tickets tegelijk samenvoegen (zoals in Autotask).')
    alle = _haal(at, bron_ids + [doel_id])
    doel = alle.get(doel_id)
    if not doel:
        raise ApiFout('Het blijvende ticket is niet gevonden.')
    bronnen = [alle[i] for i in bron_ids if i in alle]
    if len(bronnen) != len(bron_ids):
        raise ApiFout('Niet alle tickets zijn gevonden; vernieuw en probeer het opnieuw.')
    for t in [doel] + bronnen:
        if _is(at, t, 'problem'):
            raise ApiFout(f"{t.get('ticketNumber')} is een problem; koppel het andere ticket daar als incident aan in plaats van samenvoegen.")
    andere = [t for t in bronnen if t.get('companyID') != doel.get('companyID')]
    if andere:
        raise ApiFout(f"Alleen tickets van hetzelfde bedrijf kunnen worden samengevoegd ({', '.join(t.get('ticketNumber') or '' for t in andere)} hoort bij een ander bedrijf).")
    vast = _vaste(at, [doel, *bronnen])
    if len(vast) > 1:
        raise ApiFout(f"{' en '.join(sorted(t.get('ticketNumber') or '' for t in [doel, *bronnen] if t['id'] in vast))} hebben elk een eigen vaste prijs; die kunnen niet worden samengevoegd.")
    if vast and doel_id not in vast:
        raise ApiFout(f"{alle[next(iter(vast))].get('ticketNumber')} heeft een vaste prijs en moet blijven bestaan. Kies dat ticket als het ticket dat blijft.")
    klaar = _klaar(at)
    complete = A.eindstatussen(at, A._instellingen())['complete']
    if complete is None:
        raise ApiFout('Autotask kent geen status Complete; samenvoegen kan niet.')
    verslag, fouten, gedaan_ = [], [], []
    for t in bronnen:
        try:
            verslag.append(_voeg_samen(at, t, doel, complete, klaar, fouten))
            gedaan_.append(t)
        except ApiFout as e:
            fouten.append(f"{t.get('ticketNumber') or t['id']}: {str(e)[:160]}")
    if not verslag:
        raise ApiFout('Samenvoegen lukte niet: ' + '; '.join(fouten)[:400])
    bronnen = gedaan_
    nummers = ', '.join(sorted(v['number'] for v in verslag))
    regels = [f"{len(verslag)} ticket(s) samengevoegd in dit ticket: {nummers}."]
    for v in verslag:
        regels.append(f"- {v['number']} {v['title']}: {v['notes']} notitie(s), {v['times']} tijdregel(s), {v['files']} bijlage(n) overgenomen"
                      + (f"; {v['timesKept']} tijdregel(s) bleven op {v['number']} (Autotask stond verplaatsen niet toe)" if v['timesKept'] else '')
                      + (f"; {v['filesKept']} bijlage(n) niet overgenomen (te groot of geweigerd)" if v['filesKept'] else '')
                      + (f"; {v['number']} kon niet op Complete worden gezet, sluit dat ticket zelf af" if v['stillOpen'] else '') + '.')
    if vast and any(v['times'] for v in verslag):
        regels.append('Let op: tijd die al op het andere ticket was geboekt, houdt zijn eigen contract en valt niet vanzelf onder de vaste prijs.')
    _noot(at, doel_id, f'Tickets samengevoegd: {nummers}', '\n'.join(regels), fouten, doel.get('ticketNumber') or '')
    _wis(doel.get('companyID'))
    from .h_ticketlog import los, _klok_sleutel
    for t in bronnen:   # samengevoegd = klaar: geen concept of koppeling meer op het oude ticket in de app
        try:
            los(_klok_sleutel('ticket', t['id']), True)
        except Exception:  # noqa: BLE001
            pass
    c.L(f"{len(verslag)} ticket(s) samengevoegd in {doel.get('ticketNumber')}: {nummers}.")
    _meld(c, fouten)
    return {'target': {'id': doel_id, 'number': doel.get('ticketNumber') or ''}, 'merged': verslag, 'errors': fouten}


def _voeg_samen(at, t: dict, doel: dict, complete, klaar: set, fouten: list[str]) -> dict:
    tid, did = int(t['id']), int(doel['id'])
    nr, dnr = t.get('ticketNumber') or str(tid), doel.get('ticketNumber') or str(did)
    from .h_ticket import WEG
    with ThreadPoolExecutor(max_workers=3) as ex:
        fn = ex.submit(at.query, 'TicketNotes', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], None, 500)
        ft = ex.submit(at.query, 'TimeEntries', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], ['id', 'billingApprovalDateTime'], 500)
        fb = ex.submit(_bijlagen, at, tid)
        notities, tijden, bijlagen = fn.result(), ft.result(), fb.result()
    # 1. notities en omschrijving als één interne notitie op het blijvende ticket (nieuwste onderaan, zoals een tijdlijn)
    eigen = [n for n in notities if not str(n.get('title') or '').startswith(WEG) and not re.search(r'^(merge|samengevoegd|tickets samengevoegd)', str(n.get('title') or ''), re.I)]
    eigen.sort(key=lambda n: n.get('createDateTime') or '')
    delen = [f"Samengevoegd ticket {nr}: {t.get('title') or ''}", '', 'Omschrijving:', (t.get('description') or '(geen omschrijving)').strip()]
    for n in eigen:
        delen += ['', f"--- {str(n.get('createDateTime') or '')[:16].replace('T', ' ')} · {n.get('title') or 'Notitie'}", (n.get('description') or '').strip()]
    tekst = '\n'.join(delen)
    if len(tekst) > 30000:
        tekst = tekst[:29900] + f'\n\n(ingekort; de volledige notities staan op {nr})'
    _intern(at, did, f'Samengevoegd: {nr} {t.get("title") or ""}'[:250], tekst)
    # 2. tijdregels verplaatsen (gefactureerde/goedgekeurde niet)
    weg, bleef = 0, 0
    for x in tijden:
        if x.get('billingApprovalDateTime'):
            bleef += 1
            continue
        try:
            at.req('PATCH', 'TimeEntries', {'id': x['id'], 'ticketID': did})
            weg += 1
        except ApiFout as e:
            log.info('Samenvoegen: tijdregel %s niet verplaatst (%s)', x['id'], str(e)[:120])
            bleef += 1
    # 3. bijlagen (tot 6 MB per bestand)
    mee, niet = 0, 0
    for a in bijlagen:
        if _kopieer_bijlage(at, tid, did, a):
            mee += 1
        else:
            niet += 1
    # 4. contactpersoon als extra contactpersoon
    if t.get('contactID') and t.get('contactID') != doel.get('contactID'):
        try:
            at.req('POST', f'Tickets/{did}/AdditionalContacts', {'ticketID': did, 'contactID': int(t['contactID'])})
        except ApiFout as e:
            log.info('Samenvoegen: extra contactpersoon niet toegevoegd (%s)', str(e)[:120])
    # 5. het samengevoegde ticket: notitie en Complete
    _noot(at, tid, f'Samengevoegd in {dnr}', f"Dit ticket is samengevoegd in {dnr} ({doel.get('title') or ''}). Werk verder in {dnr}."
            + (f"\n{bleef} tijdregel(s) staan nog op dit ticket (gefactureerd of door Autotask niet te verplaatsen)." if bleef else ''), fouten, nr)
    open_ = False
    if str(t.get('status')) not in {str(k) for k in klaar}:
        try:
            at.req('PATCH', 'Tickets', {'id': tid, 'status': complete})
        except ApiFout as e:   # alles is al overgenomen: niet afbreken, wel duidelijk melden (bijv. een change die nog op goedkeuring wacht)
            log.info('Samenvoegen: %s niet op Complete (%s)', nr, str(e)[:200])
            open_ = True
    return {'stillOpen': open_, 'id': tid, 'number': nr, 'title': t.get('title') or '', 'notes': len(eigen), 'times': weg, 'timesKept': bleef, 'files': mee, 'filesKept': niet}


def _bijlagen(at, tid: int) -> list[dict]:
    try:
        return [a for a in at.query('TicketAttachments', [{'op': 'eq', 'field': 'parentID', 'value': tid}], ['id', 'title', 'fullPath', 'fileSize', 'attachmentType', 'publish'], 100)
                if str(a.get('attachmentType') or 'FILE_ATTACHMENT').upper() == 'FILE_ATTACHMENT']
    except ApiFout as e:
        log.info('Samenvoegen: bijlagen niet op te vragen (%s)', str(e)[:120])
        return []


def _kopieer_bijlage(at, van: int, naar: int, a: dict) -> bool:
    if (a.get('fileSize') or 0) > MAX_BIJLAGE:
        return False
    try:
        x = at.req('GET', f"Tickets/{van}/Attachments/{int(a['id'])}")
        item = (x.get('items') or [x.get('item') or {}])[0] if isinstance(x, dict) else {}
        if not item.get('data'):
            return False
        body = {'attachmentType': 'FILE_ATTACHMENT', 'title': str(a.get('title') or a.get('fullPath') or 'bijlage')[:255], 'fullPath': str(a.get('fullPath') or a.get('title') or 'bijlage')[:255],
                'data': item['data'], 'publish': a.get('publish') or 1}
        at.req('POST', f'Tickets/{naar}/Attachments', body)
        return True
    except ApiFout as e:
        log.info('Samenvoegen: bijlage %s niet gekopieerd (%s)', a.get('id'), str(e)[:120])
        return False


# ================================================================ problems
def open_problemen(at, vers: bool = False) -> list[dict]:
    """Alle open problems met het aantal (open) incidenten. 60 s onthouden."""
    item = _CACHE.get('problems')
    if item and not vers and time.time() - item[0] < 60:
        return item[1]
    w = _soort(at, 'problem')
    if w is None:
        return []
    from .h_servicedesk import _tickets
    lijst = _tickets(at, [{'op': 'eq', 'field': 'ticketType', 'value': w}], 200)
    tel_open: dict = {}
    if lijst:
        klaar = _klaar(at)
        ids = [t['id'] for t in lijst]
        for i in range(0, len(ids), 200):
            for x in at.query('Tickets', [{'op': 'in', 'field': 'problemTicketID', 'value': ids[i:i + 200]}] + [{'op': 'noteq', 'field': 'status', 'value': k} for k in klaar],
                              ['id', 'problemTicketID', 'companyID'], 2000, 2000):
                tel_open.setdefault(_probleem_van(x), []).append(x)
    uit = [{**t, 'incidentsOpen': len(tel_open.get(t['id'], [])), 'companies': len({x.get('companyID') for x in tel_open.get(t['id'], [])})} for t in lijst]
    uit.sort(key=lambda t: (-t['incidentsOpen'], -(t.get('hours') or 0)))
    _CACHE['problems'] = (time.time(), uit)
    return uit


@api('sd.problem.lijst')
def sd_problem_lijst(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    return {'problems': open_problemen(A._at(), bool(b.get('fresh')))}


def _noot(at, tid: int, titel: str, tekst: str, fouten: list[str], nr: str = '') -> None:
    """Interne notitie na een geslaagde wijziging: lukt die niet, dan een melding en gewoon verder."""
    try:
        _intern(at, tid, titel, tekst)
    except ApiFout as e:
        log.info('Notitie op %s: %s', nr or tid, str(e)[:160])
        fouten.append(f'notitie op {nr or tid}: {str(e)[:120]}')


def _koppelbaar(at, problem_id: int | None, tickets: list[dict]) -> None:
    """Alles eerst controleren: er wordt niets gewijzigd als een van de tickets hier niet bij kan."""
    for t in tickets:
        if t['id'] == problem_id:
            continue
        if _is(at, t, 'problem'):
            raise ApiFout(f"{t.get('ticketNumber')} is zelf een problem. Ontkoppel eerst zijn incidenten of maak er in Autotask een incident van.")
        if _is(at, t, 'change'):
            raise ApiFout(f"{t.get('ticketNumber')} is een change request; die hoort niet als incident bij een problem.")


def _koppel(at, problem_id: int, tickets: list[dict], fouten: list[str]) -> list[dict]:
    """Geeft de gekoppelde tickets terug; wat Autotask weigerde komt met ticketnummer in fouten."""
    inc = _soort(at, 'incident')
    gedaan = []
    for t in tickets:
        if t['id'] == problem_id:
            continue
        body = {'id': t['id'], 'problemTicketID': problem_id}
        if inc is not None and str(t.get('ticketType')) != str(inc):
            body['ticketType'] = inc   # zoals Autotask: 'Mark as Incident & Associate'
        try:
            at.req('PATCH', 'Tickets', body)
            gedaan.append(t)
        except ApiFout as e:
            fouten.append(f"{t.get('ticketNumber') or t['id']}: {str(e)[:160]}")
    return gedaan


def _nrs(tickets: list[dict]) -> list[str]:
    return [t.get('ticketNumber') or str(t['id']) for t in tickets]


def _meld(c: Ctx, fouten: list[str]) -> None:
    if fouten:
        c.L('FOUT: niet gelukt: ' + '; '.join(fouten)[:500])


@api('sd.problem.nieuw')
def sd_problem_nieuw(c: Ctx, b: dict) -> dict:
    """{ids, title?, description?}: nieuw problem maken van één of meer incidenten (eerste = bron voor bedrijf en omschrijving)."""
    from . import h_autotask as A
    from .h_sdniveau import inrichting
    _zet_auth(c)
    at = A._at()
    ids = [int(i) for i in dict.fromkeys(b.get('ids') or [])]
    if not ids:
        raise ApiFout('Kies minstens één ticket.')
    alle = _haal(at, ids)
    tickets = [alle[i] for i in ids if i in alle]
    if not tickets:
        raise ApiFout('Ticket niet gevonden.')
    al = [t for t in tickets if _probleem_van(t) and not b.get('move')]
    if al:
        raise ApiFout(f"{', '.join(t.get('ticketNumber') or '' for t in al)} hoort al bij een problem. Een incident hoort bij hooguit één problem; kies 'verplaatsen' om het aan het nieuwe problem te hangen.", 409)
    w = _soort(at, 'problem')
    if w is None:
        raise ApiFout('Autotask kent geen tickettype Problem.')
    _koppelbaar(at, None, tickets)   # vóór het aanmaken: anders blijft er een leeg problem achter
    eerste = tickets[0]
    titel = str(b.get('title') or '').strip() or f"Problem: {eerste.get('title') or ''}"
    oms = str(b.get('description') or '').strip() or (f"Problem bij {', '.join(t.get('ticketNumber') or '' for t in tickets)}.\n\n" + (eerste.get('description') or ''))
    inst = dict(A._instellingen())
    l2 = inrichting().get('l2Queue')
    if l2:
        inst['queueID'] = l2   # problems zijn werk voor de tweede lijn
    ik = A._ik(at)
    nieuw = A._nieuw_ticket(at, int(eerste['companyID']), titel[:250], oms, ik, inst, eerste.get('contactID'), zelf=False, soort='problem')
    fouten: list[str] = []
    try:   # het soort ging al mee bij het aanmaken; hier nog de prioriteit van het incident
        at.req('PATCH', 'Tickets', {'id': nieuw['id'], 'ticketType': w, **({'priority': eerste['priority']} if eerste.get('priority') else {})})
    except ApiFout as e:
        fouten.append(f"prioriteit van {nieuw.get('number')}: {str(e)[:120]}")
    gekoppeld = _koppel(at, nieuw['id'], tickets, fouten)
    gedaan = _nrs(gekoppeld)
    _noot(at, nieuw['id'], 'Problem aangemaakt', f"Problem aangemaakt vanuit {', '.join(_nrs(tickets))} door {ik.get('name') or 'Justdata beheer'}.", fouten, nieuw.get('number') or '')
    for t in gekoppeld:
        _noot(at, t['id'], f"Gekoppeld aan problem {nieuw.get('number')}", f"Dit incident hoort bij problem {nieuw.get('number')} ({titel}). De oorzaak wordt daar opgelost.",
              fouten, t.get('ticketNumber') or '')
    _wis(*{t.get('companyID') for t in tickets})
    c.L(f"Problem {nieuw.get('number')} aangemaakt met {len(gedaan)} incident(en): {', '.join(gedaan)}.")
    _meld(c, fouten)
    return {'problem': {'id': nieuw['id'], 'number': nieuw.get('number') or '', 'title': titel}, 'linked': gedaan, 'errors': fouten}


@api('sd.problem.koppel')
def sd_problem_koppel(c: Ctx, b: dict) -> dict:
    """{problemId, ids, move?}: tickets als incident aan een bestaand problem koppelen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['problemId'])
    ids = [int(i) for i in dict.fromkeys(b.get('ids') or []) if int(i) != pid]
    alle = _haal(at, ids + [pid])
    p = alle.get(pid)
    if not p or not _is(at, p, 'problem'):
        raise ApiFout('Het gekozen ticket is geen problem.')
    tickets = [alle[i] for i in ids if i in alle]
    ander = [t for t in tickets if _probleem_van(t) and int(_probleem_van(t)) != pid and not b.get('move')]
    if ander:
        raise ApiFout(f"{', '.join(t.get('ticketNumber') or '' for t in ander)} hoort al bij een ander problem. Kies 'verplaatsen' om het hierheen te verhuizen.", 409)
    tickets = [t for t in tickets if not _probleem_van(t) or int(_probleem_van(t)) != pid]
    _koppelbaar(at, pid, tickets)
    fouten: list[str] = []
    gekoppeld = _koppel(at, pid, tickets, fouten)
    gedaan = _nrs(gekoppeld)
    if tickets and not gedaan:
        raise ApiFout('Koppelen lukte niet: ' + '; '.join(fouten)[:400])
    for t in gekoppeld:
        _noot(at, t['id'], f"Gekoppeld aan problem {p.get('ticketNumber')}", f"Dit incident hoort bij problem {p.get('ticketNumber')} ({p.get('title') or ''}).", fouten, t.get('ticketNumber') or '')
    if gedaan:
        _noot(at, pid, 'Incident(en) gekoppeld', f"Gekoppeld als incident: {', '.join(gedaan)}.", fouten, p.get('ticketNumber') or '')
    _wis(p.get('companyID'), *{t.get('companyID') for t in tickets})
    c.L(f"{len(gedaan)} incident(en) gekoppeld aan problem {p.get('ticketNumber')}.")
    _meld(c, fouten)
    return {'linked': gedaan, 'problem': {'id': pid, 'number': p.get('ticketNumber') or ''}, 'errors': fouten}


@api('sd.problem.los')
def sd_problem_los(c: Ctx, b: dict) -> dict:
    """{ids}: incidenten loskoppelen van hun problem."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    alle = _haal(at, b.get('ids') or [])
    gedaan, fouten = [], []
    for t in alle.values():
        if _probleem_van(t):
            try:
                at.req('PATCH', 'Tickets', {'id': t['id'], 'problemTicketID': None})
                gedaan.append(t.get('ticketNumber') or str(t['id']))
            except ApiFout as e:
                fouten.append(f"{t.get('ticketNumber') or t['id']}: {str(e)[:160]}")
    _wis(*{t.get('companyID') for t in alle.values()})
    if fouten and not gedaan:
        raise ApiFout('Loskoppelen lukte niet: ' + '; '.join(fouten)[:400])
    c.L(f"{len(gedaan)} incident(en) losgekoppeld van hun problem.")
    _meld(c, fouten)
    return {'unlinked': gedaan, 'errors': fouten}


@api('sd.problem.incidenten')
def sd_problem_incidenten(c: Ctx, b: dict) -> dict:
    """{id}: incidenten van een problem (open en afgerond)."""
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    pid = int(b['id'])
    r = at.query('Tickets', [{'op': 'eq', 'field': 'problemTicketID', 'value': pid}], ['id', 'ticketNumber', 'title', 'companyID', 'status', 'createDate', 'assignedResourceID'], 500, 500)
    klaar = {str(k) for k in _klaar(at)}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {t.get('companyID') for t in r}, ['id', 'companyName'])}
    st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    uit = [{'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'company': bedr.get(t.get('companyID'), ''),
            'status': st.get(str(t.get('status')), ''), 'done': str(t.get('status')) in klaar, 'created': str(t.get('createDate') or '')[:10]} for t in r]
    uit.sort(key=lambda x: (x['done'], x['number']))
    return {'incidents': uit}


@api('sd.problem.afronden')
def sd_problem_afronden(c: Ctx, b: dict) -> dict:
    """{id, incidents: bool, resolution}: problem afronden, desgewenst met al zijn open incidenten (zoals Autotask vraagt)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['id'])
    p = _haal(at, [pid]).get(pid)
    if not p or not _is(at, p, 'problem'):
        raise ApiFout('Dit ticket is geen problem.')
    oplossing = str(b.get('resolution') or '').strip()
    if not oplossing:
        raise ApiFout('Beschrijf de oplossing (komt ook bij de incidenten).')
    complete = A.eindstatussen(at, A._instellingen())['complete']
    klaar = {str(k) for k in _klaar(at)}
    if complete is None:
        raise ApiFout('Autotask kent geen status Complete; er is niets gewijzigd.')
    afgerond, fouten = [], []
    if b.get('incidents'):
        for t in at.query('Tickets', [{'op': 'eq', 'field': 'problemTicketID', 'value': pid}], ['id', 'ticketNumber', 'status', 'companyID'], 500, 500):
            if str(t.get('status')) in klaar:
                continue
            nr = t.get('ticketNumber') or str(t['id'])
            try:   # eerst afronden, dan pas de notitie: één ticket dat niet lukt houdt de rest niet tegen
                at.req('PATCH', 'Tickets', {'id': t['id'], 'status': complete, 'resolution': f"Opgelost via problem {p.get('ticketNumber')}: {oplossing}"[:7900]})
            except ApiFout as e:
                fouten.append(f'{nr}: {str(e)[:160]}')
                continue
            afgerond.append(nr)
            _noot(at, t['id'], f"Opgelost via problem {p.get('ticketNumber')}", oplossing, fouten, nr)
    dicht = True
    try:
        at.req('PATCH', 'Tickets', {'id': pid, 'status': complete, 'resolution': oplossing[:7900]})
    except ApiFout as e:
        if not afgerond:
            raise
        dicht = False
        fouten.append(f"problem {p.get('ticketNumber')}: {str(e)[:160]}")
    if dicht:
        _noot(at, pid, 'Problem afgerond', oplossing + (f"\n\nOok afgerond: {', '.join(afgerond)}." if afgerond else ''), fouten, p.get('ticketNumber') or '')
    _wis(p.get('companyID'))
    c.L(f"Problem {p.get('ticketNumber')} {'afgerond' if dicht else 'nog niet afgerond'}" + (f"; {len(afgerond)} incident(en) afgerond." if afgerond else '.'))
    _meld(c, fouten)
    return {'closed': afgerond, 'done': dicht, 'errors': fouten}


def koppeling(at, t: dict) -> dict:
    """Voor het ticketvenster: bij een incident het problem, bij een problem het aantal incidenten."""
    uit: dict = {}
    if _probleem_van(t):
        try:
            p = at.req('GET', f"Tickets/{int(_probleem_van(t))}").get('item') or {}
            uit['problem'] = {'id': p.get('id'), 'number': p.get('ticketNumber') or '', 'title': p.get('title') or ''}
        except ApiFout:
            uit['problem'] = {'id': _probleem_van(t), 'number': '', 'title': ''}
    if _is(at, t, 'problem'):
        klaar = {str(k) for k in _klaar(at)}
        r = at.query('Tickets', [{'op': 'eq', 'field': 'problemTicketID', 'value': int(t['id'])}], ['id', 'status'], 500, 500)
        uit['incidents'] = {'total': len(r), 'open': sum(1 for x in r if str(x.get('status')) not in klaar)}
    return uit

