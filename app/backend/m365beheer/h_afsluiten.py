"""Wanneer mag een ticket dicht (v2.170, adviesrapport 5.2.4, 5.4.7 en 5.8.6). Geen eigen acties; gebruikt door alle plekken die afronden.

- afvinklijst (nieuwe medewerker / uit dienst): alle stappen gedaan of bewust op 'niet van toepassing' met een reden. Hard: eerst oplossen.
- tijd: er staat tijd op het ticket, of er is een reden gekozen waarom dat niet nodig is (GEEN_TIJD). Hard: eerst kiezen.
- open punten (bestelling onderweg, licentieaanvraag, offerte, to-do): de medewerker ziet ze en kiest zelf of het ticket toch dicht mag.
Lukt het opvragen niet, dan houdt dat het afronden niet tegen (wel in het logboek)."""
from __future__ import annotations

import logging
from datetime import date

from .clients import ApiFout

log = logging.getLogger('m365beheer')
GEEN_TIJD = {'geboekt': 'De tijd staat al op dit ticket', 'mededeling': 'Mededeling, er hoefde niets te gebeuren', 'auto': 'Automatische melding, geen actie nodig',
             'dubbel': 'Dubbel ticket', 'ander': 'De tijd staat op een ander ticket of project', 'spam': 'Spam of reclame', 'ingetrokken': 'Aanvraag ingetrokken'}


class TochFout(ApiFout):
    """Er staat nog iets open; met 'toch' mag het ticket alsnog dicht (de interface vraagt het)."""
    toch = True


def lijst_open(ticket_id) -> list[tuple[str, dict]]:
    """[(medewerker, stap)] die nog open staan op de afvinklijst(en) van dit ticket."""
    from . import h_afvinklijst as L
    return [(l.get('medewerker') or '', i) for _, l in L._van_ticket(L._stand(), ticket_id) for i in l.get('items') or [] if not i.get('done')]


def lijst_eis(ticket_id, behalve=()) -> None:
    """Afvinklijst klaar? Wat in Autotask zelf is afgevinkt telt mee (wordt dan eerst opgehaald)."""
    def over():
        return [(w, i) for w, i in lijst_open(ticket_id) if i.get('key') not in behalve]
    try:
        if not over():
            return
        _bijhalen(ticket_id)
        rest = over()
    except ApiFout as e:
        log.info('Afvinklijst nakijken bij afronden van %s: %s', ticket_id, e)
        return
    if not rest:
        return
    wie = ' en '.join(dict.fromkeys(w for w, _ in rest if w))
    stappen = '; '.join(str(i.get('tekst') or i.get('key')) for _, i in rest[:3]) + (f' en nog {len(rest) - 3}' if len(rest) > 3 else '')
    raise ApiFout(f"De afvinklijst{f' van {wie}' if wie else ''} is nog niet klaar: {stappen}. Open 'Afvinklijst' in het ticket en vink af wat gedaan is, "
                  "of kies daar 'N.v.t.' met een reden.")


def _bijhalen(ticket_id) -> None:
    from . import h_afvinklijst as L
    from . import h_autotask as A
    try:
        at = A._at()
        lijsten = [l for _, l in L._van_ticket(L._stand(True), ticket_id)]
        anders = [l for l in lijsten if L._sync_een(at, l, lijsten)]
        for l in anders:
            L._bewaar_lijst(l)
    except Exception as e:  # noqa: BLE001
        log.info('Afvinklijst bijhalen uit Autotask voor %s: %s', ticket_id, e)


def heeft_tijd(at, ticket_id) -> bool:
    """Staat er al tijd op dit ticket? Niet op te vragen = ja (houdt het afronden niet tegen)."""
    try:
        return bool(at.query('TimeEntries', [{'op': 'eq', 'field': 'ticketID', 'value': int(ticket_id)}], ['id'], 1, 1))
    except ApiFout as e:
        log.info('Tijd nakijken op ticket %s: %s', ticket_id, e)
        return True


def zonder_tijd(at, ticket_id, reden: str) -> str:
    """Afronden met 0 minuten: geeft de regel voor in de oplossing ('' = de tijd staat er al)."""
    reden = str(reden or '')
    if reden in GEEN_TIJD and reden != 'geboekt':
        return f'Afgerond zonder tijd: {GEEN_TIJD[reden].lower()}.'
    if heeft_tijd(at, ticket_id):
        return ''
    raise ApiFout('Op dit ticket staat nog geen tijd. Boek de tijd, of kies bij Geen tijd waarom dat niet nodig is.')


def open_punten(at, ticket_ids) -> dict[int, list[str]]:
    """{ticketId: [wat er nog open staat]}: bestellingen, licentieaanvragen, offertes en to-do's."""
    ids = {int(x) for x in ticket_ids if str(x).isdigit()}
    uit: dict[int, list[str]] = {}
    try:
        from .h_wachten import gewenst
        for tid, (_, reden) in gewenst().items():
            if tid in ids:
                uit.setdefault(tid, []).append(reden)
    except Exception as e:  # noqa: BLE001
        log.info('Open punten (bestellingen en aanvragen): %s', e)
    try:
        l = sorted(ids)
        for n in range(0, len(l), 200):
            for t in at.query('CompanyToDos', [{'op': 'in', 'field': 'ticketID', 'value': l[n:n + 200]}, {'op': 'notExist', 'field': 'completedDate'}],
                              ['id', 'ticketID', 'activityDescription', 'startDateTime'], 200, 200):
                if str(t.get('startDateTime') or '')[:10] > date.today().isoformat():   # vervolgactie met een verantwoordelijke en een latere datum: die is geregeld
                    continue
                kop = str(t.get('activityDescription') or '').strip().split('\n')[0][:80]
                uit.setdefault(int(t['ticketID']), []).append(f'To-do: {kop}' if kop else 'To-do nog niet afgehandeld')
    except Exception as e:  # noqa: BLE001
        log.info("Open punten (to-do's): %s", e)
    return uit


def punten_eis(punten: list[str] | None, toch) -> None:
    if punten and not toch:
        raise TochFout('Op dit ticket staat nog open: ' + '; '.join(punten)[:400] + '.')


def eis(at, ticket_id, eind: str = '', toch=False) -> None:
    """Alles in een keer voor een ticket: procedure, afvinklijst en open punten. Ready to Invoice legt zelf de contractwijziging vast."""
    from .h_telproc import eis_klaar
    eis_klaar(ticket_id, ('contract',) if eind == 'invoice' else ())
    if not toch:
        punten_eis(open_punten(at, [ticket_id]).get(int(ticket_id)), toch)


def na_afronden(c, ticket_id, eind: str) -> None:
    """De wijziging is met Ready to Invoice vastgelegd: die stap op de afvinklijst afvinken. Mag het afronden nooit laten mislukken."""
    if eind != 'invoice':
        return
    try:
        from .h_afvinklijst import vink_sleutel
        for _ in lijst_open(ticket_id):
            if any(i.get('key') == 'contract' for _, i in lijst_open(ticket_id)):
                vink_sleutel(c, ticket_id, 'contract')
    except Exception as e:  # noqa: BLE001
        log.info('Afvinklijst na afronden van %s: %s', ticket_id, e)
