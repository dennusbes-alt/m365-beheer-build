"""Kennis: automatische kennisopbouw in IT Glue en bekende oplossingen in gewone taal (v2.42).

Kennisopbouw (automatisch, op de achtergrond)
- Wordt een ticket via de app afgerond (status Complete / Ready to Invoice / afgerond) met een oplossing, dan beoordeelt de AI of
  dat een echte oplossing met goede inhoud is. NIET voor service requests en wijzigingen (alleen incidenten/problemen).
- Staat een vergelijkbare oplossing al in IT Glue (sterke treffer bij de klant of de interne kennis), dan niet nog eens.
- Geschikt: de AI maakt er een nette werkinstructie van (titel, probleem, oplossing in stappen, trefwoorden, zonder
  wachtwoorden of persoonsgegevens) en die gaat als 'Werkinstructie (M365 beheer)' naar IT Glue bij de klant met dezelfde naam.
- Alles wordt gelogd: logboek van de app en gedeeld 'kennis-log' (laatste 300; zichtbaar in Servicedesk > Instellingen).
- Haak: h_autotask.NA_STATUS (PATCH Tickets met status; de oplossing komt mee uit dezelfde aanroep of uit het ticket).

Bekende oplossing (`adv.kennis`): het volledige IT Glue-document bij een ticket, door de AI uitgelegd als stappen voor dit ticket
(alleen op basis van dat document). Zonder AI: de tekst van het document.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_beheerder

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_BEZIG: set = set()
GEEN_KENNIS = re.compile(r'service\s*request|serviceverzoek|verzoek|change|wijziging', re.I)


# ---------------------------------------------------------------- logboek
def _log(vers: bool = False) -> list:
    w = GEDEELD.lees_raw('kennis-log', 0 if vers else 60)
    try:
        return json.loads(w) if w else []
    except ValueError:
        return []


def _noteer(regel: dict) -> None:
    log.info('Kennisopbouw ticket %s: %s (%s)', regel.get('ticket'), regel.get('result'), regel.get('reason'))
    with _lock:
        lijst = [regel] + [x for x in _log(True) if x.get('ticketId') != regel.get('ticketId')]
        try:
            GEDEELD.schrijf_raw('kennis-log', json.dumps(lijst[:300], separators=(',', ':')))
            GEDEELD.cache.pop('raw:kennis-log', None)
        except Exception as e:  # noqa: BLE001
            log.info('Kennis-log bewaren: %s', e)


KENNIS_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['geschikt', 'reden', 'titel', 'probleem', 'oplossing', 'trefwoorden'],
    'properties': {
        'geschikt': {'type': 'boolean', 'description': 'Alleen true als dit een echte, herbruikbare technische oplossing is met genoeg inhoud '
                                                       '(wat was het probleem, wat is er gedaan). False bij: alleen "opgelost", "gebeld", "gedaan", '
                                                       'doorverwezen, administratief, vraag zonder oplossing, of te klantspecifiek om te hergebruiken.'},
        'reden': {'type': 'string', 'description': 'Korte reden van de beoordeling (één zin).'},
        'titel': {'type': 'string', 'description': 'Korte titel van de werkinstructie, het probleem in gewone woorden (max 80 tekens).'},
        'probleem': {'type': 'string', 'description': 'Het probleem/de klacht zoals de gebruiker het ervaart (1-3 zinnen).'},
        'oplossing': {'type': 'string', 'description': 'De oplossing als genummerde stappen, concreet en herhaalbaar. Geen wachtwoorden, '
                                                       'geen persoonsnamen of e-mailadressen.'},
        'trefwoorden': {'type': 'string', 'description': 'Komma-gescheiden zoekwoorden (5-10).'},
    }}


NALEES_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['goedgekeurd', 'opmerkingen', 'titel', 'probleem', 'oplossing', 'trefwoorden'],
    'properties': {
        'goedgekeurd': {'type': 'boolean', 'description': 'Alleen true als de werkinstructie inhoudelijk klopt, duidelijk en volledig genoeg is om '
                                                          'zonder voorkennis te volgen, en echt een oplossing biedt.'},
        'opmerkingen': {'type': 'string', 'description': 'Wat er mis is of ontbreekt (bij afkeuren), of kort wat er verbeterd is.'},
        'titel': {'type': 'string', 'description': 'Titel zonder spel- of taalfouten.'},
        'probleem': {'type': 'string', 'description': 'Probleem, gecorrigeerd op spelling en duidelijkheid (zelfde inhoud).'},
        'oplossing': {'type': 'string', 'description': 'Oplossing in genummerde stappen, gecorrigeerd op spelling, taal en duidelijkheid; niets verzinnen.'},
        'trefwoorden': {'type': 'string', 'description': 'Komma-gescheiden zoekwoorden.'},
    }}


def nalezen(titel: str, probleem: str, oplossing: str, trefwoorden: str = '', context: str = '') -> dict:
    """Tweede, strenge controle vóór IT Glue: inhoud, duidelijkheid, spelfouten en of het echt een oplossing is.
    Geeft het nagelezen (verbeterde) document terug met 'goedgekeurd'."""
    from . import h_advies as AD
    prompt = ('Lees deze werkinstructie voor de kennisbank (IT Glue) streng na als eindredacteur van een IT-servicedesk.\n'
              '1. Klopt de inhoud en is het logisch? 2. Is het duidelijk en volledig genoeg om zonder voorkennis te volgen? '
              '3. Biedt het echt een oplossing (niet alleen "opgelost" of "doorgezet")? 4. Verbeter spel- en taalfouten en onduidelijke zinnen, '
              'zonder inhoud toe te voegen die er niet staat. Geen wachtwoorden of persoonsgegevens.\n\n'
              f'Titel: {AD.schoon(titel, 300)}\nProbleem: {AD.schoon(probleem, 1500)}\nOplossing:\n{AD.schoon(oplossing, 4000)}\nTrefwoorden: {AD.schoon(trefwoorden, 300)}'
              + (f'\n\nAchtergrond (ticket):\n{AD.schoon(context, 1500)}' if context else ''))
    return AD._vraag(prompt, NALEES_SCHEMA, 'medium', 4000)


def _soort_label(at, waarde) -> str:
    return next((str(p.get('label') or '') for p in at.picklists('Tickets').get('ticketType', []) if str(p.get('value')) == str(waarde)), '')


def verwerk(at, ticket_id: int, oplossing: str = '') -> dict:
    """Beoordeel een afgerond ticket en zet een goede oplossing in IT Glue. Geeft de logregel terug."""
    from . import h_advies as AD
    from . import h_itglue as IG
    t = at.req('GET', f'Tickets/{int(ticket_id)}').get('item') or {}
    regel = {'at': datetime.now().isoformat(timespec='minutes'), 'ticketId': int(ticket_id), 'ticket': t.get('ticketNumber') or str(ticket_id),
             'title': t.get('title') or '', 'company': '', 'result': 'overgeslagen', 'reason': '', 'url': ''}
    if not t:
        regel['reason'] = 'ticket niet gevonden'
        return regel
    soort = _soort_label(at, t.get('ticketType'))
    if GEEN_KENNIS.search(soort):
        regel['reason'] = f'{soort}: geen kennisopbouw voor service requests en wijzigingen'
        return regel
    oplossing = (oplossing or t.get('resolution') or '').strip()
    if len(re.sub(r'\W+', '', oplossing)) < 40:
        regel['reason'] = 'geen of te korte oplossing in het ticket'
        return regel
    if t.get('companyID') is not None:
        regel['company'] = (at.req('GET', f"Companies/{t['companyID']}").get('item') or {}).get('companyName') or ''
    if IG._sleutel() is None:
        regel['reason'] = 'IT Glue is niet gekoppeld'
        return regel
    if not AD.beschikbaar():
        regel['reason'] = 'AI niet beschikbaar (beoordeling vereist AI)'
        return regel
    bekend = IG.zoeken(f"{t.get('title')} {t.get('title')} {t.get('description') or ''} {oplossing}", regel['company'], 1, 9.0, onderwerp=t.get('title') or '')
    if bekend:
        regel.update(result='bestaat al', reason=f"vergelijkbaar in IT Glue: {bekend[0]['title']}", url=bekend[0].get('url') or '')
        return regel
    klant = f" bij klant {regel['company']}" if regel['company'] else ''
    prompt = (f"Afgerond servicedeskticket{klant}.\n\n"
              f"Onderwerp: {AD.schoon(t.get('title') or '', 300)}\n\nVraag/probleem:\n{AD.schoon(t.get('description') or '')}\n\n"
              f"Oplossing zoals de medewerker die noteerde:\n{AD.schoon(oplossing)}\n\n"
              'Beoordeel streng of dit een echte, herbruikbare oplossing is voor de kennisbank (IT Glue). Zo ja: schrijf een nette '
              'werkinstructie in het Nederlands die een collega de volgende keer direct kan volgen.')
    try:
        a = AD._vraag(prompt, KENNIS_SCHEMA, 'low', 3000)
    except ApiFout as e:
        regel['reason'] = f'AI-beoordeling mislukt: {str(e)[:120]}'
        return regel
    if not a.get('geschikt'):
        regel['reason'] = f"geen goede oplossing: {a.get('reden') or ''}"[:200]
        return regel
    if not regel['company']:
        regel['reason'] = 'ticket zonder klant'
        return regel
    try:   # altijd nalezen op inhoud, duidelijkheid en spelling; alleen goedgekeurd gaat naar IT Glue (in de verbeterde versie)
        n = nalezen(a['titel'], a['probleem'], a['oplossing'], a['trefwoorden'], f"{t.get('title')}\n{t.get('description') or ''}")
    except ApiFout as e:
        regel['reason'] = f'nalezen mislukt: {str(e)[:120]}'
        return regel
    if not n.get('goedgekeurd'):
        regel.update(result='afgekeurd bij nalezen', reason=(n.get('opmerkingen') or '')[:300])
        return regel
    a = {**a, 'titel': n['titel'] or a['titel'], 'probleem': n['probleem'] or a['probleem'], 'oplossing': n['oplossing'] or a['oplossing'],
         'trefwoorden': n['trefwoorden'] or a['trefwoorden']}
    try:
        r = IG.vastleggen(regel['company'], a['titel'][:200], a['probleem'], a['oplossing'], f"{regel['ticket']} {t.get('title') or ''}"[:250], a['trefwoorden'])
    except ApiFout as e:
        regel['reason'] = f'niet vastgelegd: {str(e)[:160]}'
        return regel
    regel.update(result='vastgelegd', reason=f"{a.get('reden') or ''} Nagelezen: {n.get('opmerkingen') or 'goed'}"[:300], url=r.get('url') or '', doc=a['titel'][:200])
    return regel


def _na_status(at, ticket_id, status, body=None) -> None:
    """Haak (PATCH Tickets met status): bij een eindstatus op de achtergrond de kennisopbouw."""
    from . import h_autotask as A
    try:
        eind = {str(v) for v in A.eindstatussen(at).values() if v is not None} | {str(v) for v in A._klaar(at, 'Tickets')}
    except ApiFout:
        return
    if str(status) not in eind or int(ticket_id) in _BEZIG:
        return
    if any(x.get('ticketId') == int(ticket_id) and x.get('result') == 'vastgelegd' for x in _log()):
        return
    oplossing = str((body or {}).get('resolution') or '')
    _BEZIG.add(int(ticket_id))

    def werk():
        try:
            _noteer(verwerk(at, int(ticket_id), oplossing))
        except Exception as e:  # noqa: BLE001
            log.info('Kennisopbouw ticket %s: fout %s', ticket_id, e)
        finally:
            _BEZIG.discard(int(ticket_id))
    threading.Thread(target=achtergrond_fn(werk), daemon=True).start()


@api('kennis.log')
def kennis_log(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_beheerder(c.staat):
        raise ApiFout('Alleen de app-beheerder ziet het logboek van de kennisopbouw.')
    lijst = _log()
    return {'entries': lijst[:150], 'saved': sum(1 for x in lijst if x.get('result') == 'vastgelegd')}


# ---------------------------------------------------------------- bekende oplossing in gewone taal
UITLEG_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['past', 'samenvatting', 'stappen', 'controle', 'letOp'],
    'properties': {
        'past': {'type': 'boolean', 'description': 'Past dit document echt bij het probleem in het ticket?'},
        'samenvatting': {'type': 'string', 'description': 'Wat is de oplossing, in 1-2 zinnen gewone taal.'},
        'stappen': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Genummerde stappen voor dit ticket, alleen uit het document.'},
        'controle': {'type': 'string', 'description': 'Hoe weet je dat het werkt?'},
        'letOp': {'type': 'string', 'description': 'Waarschuwing of klantspecifieke info uit het document (leeg als niets).'},
    }}


@api('adv.kennis')
def adv_kennis(c: Ctx, b: dict) -> dict:
    """{docId, title, description, company}: een IT Glue-document als stappenplan voor dit ticket."""
    from . import h_advies as AD
    from . import h_itglue as IG
    _zet_auth(c)
    doc = next((d for d in (IG._INDEX.get('docs') or []) if str(d['id']) == str(b.get('docId'))), None)
    if not doc:
        raise ApiFout('Dit IT Glue-document is niet (meer) gevonden. Vernieuw de suggesties.')
    tekst = re.sub(r'\s+\n', '\n', re.sub(r'[ \t]+', ' ', doc.get('text') or '')).strip()
    uit = {'doc': {'id': doc['id'], 'title': doc['title'], 'org': doc['org'], 'url': doc.get('url') or '', 'updated': doc.get('updated') or ''}, 'text': tekst[:4000], 'ai': None}
    if AD.beschikbaar():
        prompt = (f"Ticket{f' bij klant ' + str(b.get('company')) if b.get('company') else ''}.\nOnderwerp: {AD.schoon(str(b.get('title') or ''), 300)}\n"
                  f"Beschrijving:\n{AD.schoon(str(b.get('description') or ''), 1500)}\n\n"
                  f"Ons IT Glue-document '{doc['title']}' ({doc['org']}):\n{AD.schoon(tekst, 5000)}\n\n"
                  'Leg uit hoe de medewerker dit ticket oplost met dit document, in gewone taal en concrete stappen. Gebruik ALLEEN wat in het '
                  'document staat; verzin niets. Past het document niet bij dit probleem, zet past op false.')
        try:
            uit['ai'] = AD._vraag(prompt, UITLEG_SCHEMA, 'low', 3000)
        except ApiFout as e:
            uit['aiError'] = str(e)
    c.L(f"Bekende oplossing uit IT Glue bekeken: {doc['title']}.")
    return uit


def _registreer() -> None:
    from . import h_autotask as A
    if _na_status not in A.NA_STATUS:
        A.NA_STATUS.append(_na_status)


_registreer()
