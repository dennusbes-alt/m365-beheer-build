"""Advies voor de servicedesk: hoe los ik dit ticket op? In begrijpelijke taal, zodat de eerste lijn zelfstandig verder kan.

Bronnen per ticket:
- IT Glue: hoe het eerder bij ons is opgelost (h_itglue).
- Microsoft Learn: de best passende Microsoft-artikelen (openbare zoek-API, geen sleutel; alleen trefwoorden uit het onderwerp).
- AI (Claude, Anthropic): een stappenplan in gewone taal, plus de vraag of de eerste lijn dit kan oppakken. Gebruikt onderwerp,
  beschrijving (zonder e-mailadressen en telefoonnummers) en de titels uit IT Glue/Learn. Sleutel gedeeld via SharePoint;
  instellen alleen de app-beheerder. Antwoorden blijven alleen in het geheugen (1 uur per ticket).
Daarnaast: triage van alle open tickets van de tweede lijn in één AI-vraag, en een tekst voor de tijdregel opstellen.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')

MODEL = 'claude-opus-5-5'
LEARN = 'https://learn.microsoft.com/api/search'
_S = requests.Session()
_CACHE: dict = {}
_lock = threading.Lock()
_CLIENT: dict = {}

SYSTEEM = (
    'Je bent een ervaren servicedeskcollega bij Justdata, een Nederlandse IT-dienstverlener (MSP) voor het MKB. '
    'Onze omgeving: Microsoft 365 (Exchange Online, Teams, SharePoint, OneDrive, Entra ID), Intune, Windows, Autotask, IT Glue, '
    'Datto-back-ups en netwerkapparatuur bij klanten. Je helpt een eerstelijnsmedewerker die geen specialist is.\n'
    'Schrijf in eenvoudig, duidelijk Nederlands, zonder vakjargon (of leg het kort uit). Concreet: welke knop, welk scherm, welke vraag aan de klant. '
    'Geef alleen stappen die een eerstelijnsmedewerker veilig kan uitvoeren; zeg duidelijk wanneer het naar de tweede lijn moet. '
    'Verzin geen klantgegevens. Gebruik de kennis uit IT Glue als die past: daar staat hoe het bij onze klanten is ingericht.'
)


# ---------------------------------------------------------------- sleutel (alleen de app-beheerder)
def _sleutel() -> str | None:
    """De gedeelde sleutel (verborgen lijst), hooguit een minuut oud: koppelt de directie een nieuwe sleutel (bijv. met tegoed), dan
    werkt die binnen een minuut voor iedereen. Een andere sleutel dan bij de laatste controle = opnieuw testen."""
    import json as _j
    w = GEDEELD.lees_raw('backup-anthropic', 60)
    try:
        d = _j.loads(w) if w else None
        k = d['b'] if d else None
    except (ValueError, KeyError, TypeError):
        k = None
    if k and _WERKT.get('k') and _WERKT['k'] != k[-12:]:
        _WERKT.update(ok=None, t=0.0, reden='', k=k[-12:])   # nieuwe sleutel: vorige uitkomst ('geen tegoed') geldt niet meer
    return k or None


def _client():
    import anthropic
    k = _sleutel()
    if not k:
        raise ApiFout('AI-advies is nog niet ingesteld (Servicedesk > IT Glue en instellingen, alleen de app-beheerder).')
    if _CLIENT.get('k') != k:
        _CLIENT.update(k=k, c=anthropic.Anthropic(api_key=k, max_retries=2, timeout=120.0))
    return _CLIENT['c']


# Werkt de AI echt (sleutel geldig en tegoed)? Bij geen tegoed/ongeldige sleutel 5 minuten niet meer aanbieden,
# daarna één mini-controle (tegoed bijgekocht = binnen 5 minuten weer aan). Zo staat er nooit een AI-knop in beeld die niets doet.
_WERKT: dict = {'ok': None, 't': 0.0, 'reden': '', 'k': ''}
WACHT = 300


_TEST: dict = {'bezig': False}


def beschikbaar_snel() -> tuple[bool, bool]:
    """(werkt, onbekend): zonder te wachten. Nog niet getest = op de achtergrond testen (duurde 4-13 s bij het openen van Servicedesk)."""
    if not _sleutel():
        return False, False
    if _WERKT['ok'] or (_WERKT['ok'] is False and time.time() - _WERKT['t'] < WACHT):
        return bool(_WERKT['ok']), False
    if not _TEST['bezig']:
        _TEST['bezig'] = True

        def werk():
            try:
                beschikbaar()
            finally:
                _TEST['bezig'] = False
        threading.Thread(target=werk, daemon=True).start()
    return False, True


def beschikbaar() -> bool:
    if not _sleutel():
        return False
    if _WERKT['ok'] is False and time.time() - _WERKT['t'] < WACHT:
        return False
    if _WERKT['ok'] is None or (_WERKT['ok'] is False):
        k = (_sleutel() or '')[-12:]
        try:
            import anthropic
        except ImportError as e:   # anders gaf de regel hieronder zelf een fout (anthropic onbekend)
            _WERKT.update(ok=False, t=time.time(), reden=f'De AI-module ontbreekt in deze installatie ({e}).'[:200], k=k)
            return False
        try:
            _client().messages.create(model=MODEL, max_tokens=256, output_config={'effort': 'low'}, messages=[{'role': 'user', 'content': 'Antwoord alleen: OK'}])
            _WERKT.update(ok=True, t=time.time(), reden='', k=k)
        except anthropic.APIStatusError as e:
            _WERKT.update(ok=False, t=time.time(), reden=_uitleg(e), k=k)
        except Exception as e:  # noqa: BLE001 - geen verbinding: nu niet aanbieden, over een minuut opnieuw proberen
            _WERKT.update(ok=False, t=time.time() - WACHT + 60, reden=str(e)[:200], k=k)
    return bool(_WERKT['ok'])


@api('adv.status')
def adv_status(c: Ctx, b: dict) -> dict:
    """{fresh?}: werkt de AI? fresh = nu opnieuw testen (bijv. net tegoed gekocht of een nieuwe sleutel gekoppeld)."""
    _zet_auth(c)
    if b.get('fresh') and _WERKT['ok'] is not True:
        _WERKT.update(ok=None, t=0.0)
    return {'configured': _sleutel() is not None, 'available': beschikbaar(), 'problem': '' if _WERKT['ok'] else _WERKT['reden'],
            'admin': is_beheerder(c.staat), 'model': MODEL}


@api('adv.keys.set')
def adv_keys_set(c: Ctx, b: dict) -> dict:
    import anthropic
    eis_beheerder(c)
    _zet_auth(c)
    k = str(b.get('key') or '').strip()
    if not k.startswith('sk-ant-'):
        raise ApiFout('Dit lijkt geen Anthropic API-sleutel (begint met sk-ant-).')
    try:
        # Echte mini-vraag (fractie van een cent): zo blijkt ook direct of er tegoed op het account staat
        anthropic.Anthropic(api_key=k, max_retries=1, timeout=60.0).messages.create(
            model=MODEL, max_tokens=256, output_config={'effort': 'low'}, messages=[{'role': 'user', 'content': 'Antwoord alleen: OK'}])
    except anthropic.AuthenticationError:
        raise ApiFout('Anthropic weigert deze sleutel. Controleer of je hem volledig hebt gekopieerd.') from None
    except anthropic.APIStatusError as e:
        raise ApiFout(_uitleg(e)) from None
    except anthropic.APIError as e:
        raise ApiFout(f'De sleutel controleren lukte niet: {e}') from None
    GEDEELD.schrijf('anthropic', '', k)
    _CLIENT.clear()
    _WERKT.update(ok=True, t=time.time(), reden='')
    c.L("AI-advies (Anthropic) gekoppeld (gedeeld met alle Justdata-collega's).")
    return {}


@api('adv.keys.delete')
def adv_keys_delete(c: Ctx, b: dict) -> dict:
    eis_beheerder(c)
    _zet_auth(c)
    GEDEELD.schrijf('anthropic', '', None)
    _CLIENT.clear()
    _WERKT.update(ok=None, t=0.0, reden='')
    c.L('AI-advies (Anthropic) ontkoppeld (voor iedereen).')
    return {}


# ---------------------------------------------------------------- hulpjes
_MAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
_TEL = re.compile(r'(\+?\d[\d \-]{7,}\d)')


def schoon(t: str, n: int = 3000) -> str:
    """Ticketinhoud zonder e-mailadressen en telefoonnummers (die hoeven niet naar buiten)."""
    return _TEL.sub('[telefoon]', _MAIL.sub('[e-mail]', str(t or '')))[:n]


# Producten waar de servicedesk mee werkt: alleen artikelen daarover zijn bruikbaar (geen Azure Kubernetes, ontwikkelaarsdocumentatie e.d.)
PRODUCTEN = re.compile(r'microsoft 365|office|outlook|exchange|teams|sharepoint|onedrive|entra|azure active directory|intune|windows|defender|'
                       r'word|excel|powerpoint|purview|authenticator|edge|copilot|planner|forms|power automate', re.I)
PRODUCTWOORDEN = {'outlook', 'exchange', 'teams', 'sharepoint', 'onedrive', 'entra', 'intune', 'windows', 'defender', 'word', 'excel', 'powerpoint',
                  'office', 'authenticator', 'edge', 'copilot', 'planner', 'forms', 'mfa', 'vpn', 'printer', 'wifi', 'bitlocker', 'autopilot'}


def _zoekwoorden(onderwerp: str) -> list[str]:
    """Trefwoorden zonder namen: woorden met een hoofdletter midden in de zin (Sigrid, Mortier) vallen af, behalve productnamen."""
    from .h_itglue import woorden
    t = schoon(onderwerp, 300)
    namen = {w.lower() for i, w in enumerate(re.findall(r'[A-Za-zÀ-ÿ][\w\-]*', t)) if i > 0 and w[:1].isupper() and w.lower() not in PRODUCTWOORDEN}
    return [w for w in dict.fromkeys(woorden(t)) if w not in namen and not re.search(r'\d{3,}|@', w)]


def learn(onderwerp: str, n: int = 3, extra: str = '') -> list[dict]:
    """Microsoft Learn: alleen trefwoorden (geen namen, adressen of nummers), alleen Microsoft 365/Windows/Intune-artikelen,
    en alleen artikelen die echt woorden met het ticket gemeen hebben. Liever niets dan iets onzinnigs."""
    from .h_itglue import woorden
    ws = _zoekwoorden(onderwerp)
    if extra:   # zoekvraag van de AI (als die er is): die is meestal veel preciezer
        ws = list(dict.fromkeys(_zoekwoorden(extra) + ws))
    if not ws:
        return []
    q = ' '.join(ws[:8])
    if not PRODUCTWOORDEN & set(ws):
        q += ' Microsoft 365'
    try:
        r = _S.get(LEARN, params={'search': q, 'locale': 'nl-nl', '$top': 15}, timeout=15)
        r.raise_for_status()
        uit = []
        for x in r.json().get('results') or []:
            if not x.get('url'):
                continue
            prod = ' '.join(x.get('products') or [])
            tekst = f"{x.get('title') or ''} {x.get('description') or ''}"
            if prod and not PRODUCTEN.search(prod) and not PRODUCTEN.search(x.get('title') or ''):
                continue
            if not set(ws) & set(woorden(tekst)):
                continue
            uit.append({'title': x.get('title') or '', 'url': x['url'], 'description': (x.get('description') or '')[:300], 'products': x.get('products') or []})
            if len(uit) >= n:
                break
        return uit
    except (requests.exceptions.RequestException, ValueError) as e:
        log.info('Microsoft Learn: %s', e)
        return []


def _uitleg(e) -> str:
    """Foutmelding van Anthropic in gewone taal (en de echte melding in het logboek)."""
    try:
        ms = str(((e.body or {}).get('error') or {}).get('message') or e.message)
    except Exception:  # noqa: BLE001
        ms = str(e)
    log.info('AI-advies %s: %s', getattr(e, 'status_code', '?'), ms[:400])
    laag = ms.lower()
    if 'credit balance' in laag or 'billing' in laag:
        return ('Er staat geen tegoed op het Anthropic-account. Ga naar platform.claude.com > Settings > Billing, koop tegoed (minimaal $5) '
                'en zet eventueel automatisch bijkopen met een maandlimiet aan. Daarna werkt het direct.')
    if 'workspace' in laag:
        return 'Deze API-sleutel hoort niet bij een workspace. Maak in platform.claude.com een sleutel aan binnen een workspace (bijv. "Default") en stel die opnieuw in.'
    if getattr(e, 'status_code', 0) == 404 or 'model' in laag and 'not found' in laag:
        return f'Het AI-model is niet beschikbaar voor deze sleutel ({ms[:150]}).'
    return f'AI-advies mislukt ({getattr(e, "status_code", "?")}): {ms[:200]}'


def _vraag(prompt: str, schema: dict, effort: str = 'medium', max_tokens: int = 8000, systeem: str | None = None) -> dict:
    """Eén vraag aan Claude met een gegarandeerd JSON-antwoord (structured output). systeem = eigen rol (bijv. Mark), anders de servicedeskcollega."""
    import anthropic
    client = _client()
    try:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=max_tokens, system=systeem or SYSTEEM,
            betas=['server-side-fallback-2026-07-01'], fallbacks='default',
            output_config={'effort': effort, 'format': {'type': 'json_schema', 'schema': schema}},
            messages=[{'role': 'user', 'content': prompt}])
    except anthropic.RateLimitError:
        raise ApiFout('De AI is even druk (te veel vragen). Probeer het over een minuut opnieuw.') from None
    except anthropic.AuthenticationError:
        _WERKT.update(ok=False, t=time.time(), reden='De Anthropic-sleutel werkt niet meer.')
        raise ApiFout('De Anthropic-sleutel werkt niet meer. De app-beheerder moet een nieuwe instellen.') from None
    except anthropic.APIConnectionError:
        raise ApiFout('De AI is niet bereikbaar (geen verbinding).') from None
    except anthropic.APIStatusError as e:
        uitleg = _uitleg(e)
        if e.status_code in (400, 401, 402, 403):   # geen tegoed, ongeldige sleutel of workspace: niet meer aanbieden
            _WERKT.update(ok=False, t=time.time(), reden=uitleg)
        raise ApiFout(uitleg) from None
    _WERKT.update(ok=True, t=time.time(), reden='')
    if r.stop_reason == 'refusal':
        raise ApiFout('De AI wil hier geen advies over geven.')
    tekst = next((x.text for x in r.content if x.type == 'text'), '')
    try:
        return json.loads(tekst)
    except ValueError:
        raise ApiFout('Het AI-antwoord was onvolledig. Probeer het opnieuw.') from None


ADVIES_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['soort', 'samenvatting', 'eersteLijn', 'waarom', 'vragenAanKlant', 'oorzaken', 'stappen', 'controle', 'escalerenAls', 'tijdInschatting', 'uitleg', 'inDeApp'],
    'properties': {
        'soort': {'type': 'string', 'enum': ['storing', 'wens', 'vraag'], 'description': 'storing = iets werkte en werkt nu niet (incident); wens = iets nieuws of een wijziging; vraag = uitleg/hoe-vraag.'},
        'samenvatting': {'type': 'string', 'description': 'Wat is er aan de hand, in één of twee zinnen gewone taal.'},
        'oorzaken': {'type': 'array', 'description': 'Alleen bij een storing (anders leeg): de 2-4 meest waarschijnlijke oorzaken, de waarschijnlijkste eerst. Per oorzaak hoe je het '
                     'controleert en hoe je het oplost, zo concreet dat een eerstelijnsmedewerker het kan doen.',
                     'items': {'type': 'object', 'additionalProperties': False, 'required': ['oorzaak', 'controleren', 'oplossen'],
                               'properties': {'oorzaak': {'type': 'string', 'description': 'Mogelijke oorzaak, kort.'},
                                              'controleren': {'type': 'string', 'description': 'Hoe je ziet of dit het is: waar je kijkt (exact pad: scherm > tabblad > veld) of wat je de gebruiker laat doen.'},
                                              'oplossen': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Concrete stappen als dit de oorzaak is (zonder nummers ervoor).'}}}},
        'eersteLijn': {'type': 'boolean', 'description': 'Kan een eerstelijnsmedewerker dit veilig zelf oplossen?'},
        'waarom': {'type': 'string', 'description': 'Korte reden waarom wel/niet eerste lijn.'},
        'vragenAanKlant': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Wat je eerst aan de klant vraagt (0-4 vragen).'},
        'stappen': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Concrete stappen in gewone taal (3-10), in volgorde; ZONDER nummers ervoor (de app nummert zelf). '
                    'Bij een storing: eerst snel uitsluiten (bijv. opnieuw aanmelden, andere browser/apparaat, herstarten), dan de oorzaken langslopen.'},
        'controle': {'type': 'string', 'description': 'Hoe weet je dat het is opgelost?'},
        'escalerenAls': {'type': 'string', 'description': 'Wanneer doorzetten naar de tweede lijn.'},
        'tijdInschatting': {'type': 'integer', 'description': 'Geschatte tijd in minuten (veelvoud van 15).'},
        'uitleg': {'type': 'string', 'description': 'Waarom dit gebeurt en waarom de oplossing werkt, in 2-4 zinnen gewone taal, toegespitst op dit ticket.'},
        'inDeApp': {'type': 'array', 'description': 'De 0-4 functies van Justdata beheer (uit de meegegeven lijst) waarmee de medewerker dit direct in de app kan doen, het nuttigste eerst. '
                    'Alleen nummers uit de lijst; niets verzinnen.',
                    'items': {'type': 'object', 'additionalProperties': False, 'required': ['nr', 'waarom'],
                              'properties': {'nr': {'type': 'integer', 'description': 'Nummer van de functie uit de lijst.'},
                                             'waarom': {'type': 'string', 'description': 'Wat je daar doet voor dit ticket, max. 15 woorden.'}}}},
    }}


@api('adv.ticket')
def adv_ticket(c: Ctx, b: dict) -> dict:
    """Advies voor één ticket: IT Glue + Microsoft Learn + (als ingesteld) AI-stappenplan. Per ticket 30 dagen bewaard (ook op schijf)."""
    _zet_auth(c)
    tid, titel, tekst, klant = b.get('id'), str(b.get('title') or ''), str(b.get('description') or ''), str(b.get('company') or '')
    # functies van de app (uit functies.js, door de interface meegegeven): nummer | wat | waar, zodat de AI kan zeggen waar je het in de app doet
    functies = '\n'.join(f"{int(f.get('nr'))} | {str(f.get('l') or '')[:90]} | {str(f.get('w') or '')[:40]}" for f in (b.get('functions') or [])[:220]
                          if isinstance(f, dict) and str(f.get('nr', '')).isdigit())
    s = ('t2', tid, titel)
    if not b.get('fresh'):
        oud = _bewaard(s)
        if oud:
            return oud
    # hetzelfde ticket tegelijk (lijst + ticketvenster) = één AI-vraag; de rest wacht en krijgt hetzelfde antwoord
    with _lock:
        slot = _BEZIG.setdefault(s, threading.Lock())
    with slot:
        if not b.get('fresh'):
            oud = _bewaard(s)
            if oud:
                return oud
        uit = _advies_maken(titel, tekst, klant, functies)
        if uit.get('ai'):   # alleen een gelukt advies bewaren (anders volgende keer opnieuw proberen)
            _bewaar(s, uit)
        return uit


# AI-advies per ticket: blijft hetzelfde zolang het onderwerp gelijk is. Bewaard in het geheugen en op deze computer
# (advies-cache.json, 30 dagen, max. 400 tickets), zodat opnieuw openen (ook na herstarten) niet opnieuw de AI laat draaien.
# 'Opnieuw' in de interface (fresh) maakt altijd een nieuw advies.
ADVIES_BESTAND = 'advies-cache.json'
_ADVIES_DAGEN = 30
_BEZIG: dict = {}
_SCHIJF: dict = {'geladen': False}


def _sleutel_tekst(s: tuple) -> str:
    return f'{s[1]}|{s[2]}'


def _bewaard(s: tuple) -> dict | None:
    with _lock:
        item = _CACHE.get(s)
        if not item and not _SCHIJF['geladen']:
            from . import lokaal
            _SCHIJF['data'] = lokaal.lees(ADVIES_BESTAND, {}) or {}
            _SCHIJF['geladen'] = True
        if not item:
            x = (_SCHIJF.get('data') or {}).get(_sleutel_tekst(s))
            if isinstance(x, dict) and isinstance(x.get('uit'), dict):
                item = (float(x.get('at') or 0), x['uit'])
                _CACHE[s] = item
    if item and time.time() - item[0] < _ADVIES_DAGEN * 86400:
        return {**item[1], 'savedAt': time.strftime('%d-%m %H:%M', time.localtime(item[0]))}
    return None


def _bewaar(s: tuple, uit: dict) -> None:
    from . import lokaal
    nu = time.time()
    with _lock:
        _CACHE[s] = (nu, uit)
        if not _SCHIJF['geladen']:
            _SCHIJF['data'] = lokaal.lees(ADVIES_BESTAND, {}) or {}
            _SCHIJF['geladen'] = True
        d = _SCHIJF['data']
        d[_sleutel_tekst(s)] = {'at': nu, 'uit': uit}
        grens = nu - _ADVIES_DAGEN * 86400
        for k in [k for k, v in d.items() if float((v or {}).get('at') or 0) < grens]:
            d.pop(k, None)
        if len(d) > 400:
            for k, _ in sorted(d.items(), key=lambda kv: kv[1].get('at') or 0)[:len(d) - 400]:
                d.pop(k, None)
        kopie = dict(d)
    lokaal.schrijf(ADVIES_BESTAND, kopie)


def _advies_maken(titel: str, tekst: str, klant: str, functies: str) -> dict:
    from .h_itglue import zoeken
    kennis = zoeken(f'{titel} {titel} {tekst}', klant, 3, 5.0, onderwerp=titel)
    uit = {'itglue': kennis, 'ai': None, 'aiAvailable': False}
    if beschikbaar():
        uit['aiAvailable'] = True
        # Microsoft Learn alleen als bron voor de AI: de medewerker krijgt de uitleg in gewone taal, geen links om zelf te lezen
        bronnen = learn(titel, 3)
        from .h_itglue import _INDEX
        volledig = {str(d['id']): d.get('text') or '' for d in (_INDEX.get('docs') or []) if any(str(d['id']) == str(k['id']) for k in kennis[:2])}
        context = '\n'.join([f'- IT Glue: {k["title"]} ({k["org"]}):\n{schoon(volledig.get(str(k["id"])) or k["snippet"], 2500)}' for k in kennis]
                            + [f'- Microsoft-documentatie: {a["title"]}: {a["description"]}' for a in bronnen])
        prompt = (f'Ticket{f" bij klant {klant}" if klant else ""}.\n\nOnderwerp: {schoon(titel, 300)}\n\nBeschrijving:\n{schoon(tekst)}\n\n'
                  f'Achtergrond (onze IT Glue-documentatie en Microsoft-documentatie; gebruik alleen wat echt over dit probleem gaat):\n{context or "(geen)"}\n\n'
                  'Beschrijft een IT Glue-document dit probleem, volg dan die bekende oplossing (eigen kennis van Justdata gaat voor). '
                  'Maak een stappenplan voor een eerstelijnsmedewerker. Leg alles zelf uit in gewone taal, concreet voor dit ticket; '
                  'verwijs NIET naar artikelen of websites. Noem IT Glue alleen als daar klantspecifieke informatie staat die nodig is. Houd het kort en praktisch.\n\n'
                  'Is het een STORING (iets werkte en werkt niet meer): geef echt probleemoplossend advies. Begin met snel uitsluiten, geef dan per waarschijnlijke '
                  'oorzaak hoe je het controleert (exact waar je kijkt: welk beheercentrum, scherm, tabblad of instelling, of welke vraag/test bij de gebruiker) '
                  'en hoe je het oplost. Denk aan de gebruikelijke oorzaken in Microsoft 365, Intune en Windows (licentie, wachtwoord/MFA, '
                  'aanmeldblokkade, postvak vol, regels/doorsturen, synchronisatie, cache/profiel, updates, netwerk/DNS, rechten).\n\n'
                  + (f'Dit kan de medewerker direct in Justdata beheer doen (nummer | functie | waar):\n{functies}\n'
                     'Noem in de stappen waar het kan de functie van Justdata beheer in plaats van het Microsoft-beheercentrum, en zet de nuttigste in inDeApp.'
                     if functies else ''))
        try:
            uit['ai'] = _vraag(prompt, ADVIES_SCHEMA, 'medium')
        except ApiFout as e:
            log.info('AI-advies: %s', e)
            uit['aiAvailable'] = beschikbaar()
    return uit


TRIAGE_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['tickets'],
    'properties': {'tickets': {'type': 'array', 'items': {
        'type': 'object', 'additionalProperties': False, 'required': ['id', 'eersteLijn', 'reden', 'minuten'],
        'properties': {'id': {'type': 'integer'}, 'eersteLijn': {'type': 'boolean'},
                       'reden': {'type': 'string', 'description': 'Max. 15 woorden, gewone taal.'},
                       'minuten': {'type': 'integer', 'description': 'Geschatte tijd in minuten.'}}}}}}


def triage(tickets: list[dict]) -> dict[int, dict]:
    """Welke open tickets kan de eerste lijn oppakken? Eén AI-vraag voor alle tickets (alleen nummer, onderwerp, eerste regels)."""
    if not tickets or not beschikbaar():
        return {}
    s = ('triage', tuple(sorted(t['id'] for t in tickets)))
    with _lock:
        item = _CACHE.get(s)
    if item and time.time() - item[0] < 1800:
        return item[1]
    regels = [f"{t['id']} | {schoon(t['title'], 160)} | {schoon(t.get('description') or '', 200).replace(chr(10), ' ')}" for t in tickets[:250]]
    prompt = ('Hieronder open tickets (id | onderwerp | begin van de beschrijving). Geef per ticket aan of een eerstelijnsmedewerker '
              '(basiskennis Microsoft 365, Windows, wachtwoorden, printers, Outlook, Teams) het zelfstandig en veilig kan oppakken. '
              'Projecten, netwerk/firewall, servers, migraties, offertes en beveiligingsincidenten zijn tweede lijn.\n\n' + '\n'.join(regels))
    r = _vraag(prompt, TRIAGE_SCHEMA, 'low', 16000)
    uit = {int(x['id']): x for x in r.get('tickets') or []}
    with _lock:
        _CACHE[s] = (time.time(), uit)
    return uit


TIJD_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['tekst', 'opmerking'],
               'properties': {'tekst': {'type': 'string'}, 'opmerking': {'type': 'string'}}}


@api('adv.tijdtekst')
def adv_tijdtekst(c: Ctx, b: dict) -> dict:
    """Nette omschrijving voor een tijdregel, op basis van het ticket en de steekwoorden van de medewerker. Opmerkingen voor de
    medewerker zelf (bijv. 'controleer of ...') staan apart in `note` en nooit in de tekst (die komt op de factuur)."""
    _zet_auth(c)
    prompt = (f"Ticket: {schoon(b.get('title') or '', 300)}\nWat de medewerker deed (steekwoorden): {schoon(b.get('notes') or '', 1500)}\n\n"
              'Schrijf in "tekst" een korte, nette omschrijving voor de tijdregel in Autotask (2-5 zinnen, verleden tijd, zakelijk). '
              'De klant leest deze tekst op de factuur: alleen wat er gedaan is en het resultaat, geen aannames, geen feiten die niet in de '
              'steekwoorden staan. Zet in "tekst" NOOIT opmerkingen, waarschuwingen, vragen of tips voor de medewerker en niets als '
              '"Let op", "intern" of "niet voor de klant". Heb je een opmerking voor de medewerker (iets onduidelijks, iets wat ontbreekt), '
              'zet die dan kort in "opmerking"; anders laat je "opmerking" leeg.')
    r = _vraag(prompt, TIJD_SCHEMA, 'low', 2000)
    return {'text': r['tekst'].strip(), 'note': (r.get('opmerking') or '').strip()}


SCHRIJF_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['oordeel', 'inhoud', 'fouten', 'tips', 'tekst'],
    'properties': {
        'oordeel': {'type': 'string', 'enum': ['goed', 'kan beter', 'onduidelijk']},
        'inhoud': {'type': 'string'},
        'fouten': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['fout', 'goed'],
                                              'properties': {'fout': {'type': 'string'}, 'goed': {'type': 'string'}}}},
        'tips': {'type': 'array', 'items': {'type': 'string'}},
        'tekst': {'type': 'string'}}}
SCHRIJF_SOORT = {'klant': 'een bericht aan de klant (e-mail)', 'oplossing': 'de oplossing van een ticket, die de klant leest',
                 'notitie': "een notitie op een ticket (collega's en soms de klant lezen mee)", 'tijd': 'de omschrijving van een tijdregel (komt op de factuur)',
                 'ticket': 'de beschrijving van een nieuw ticket (wat is het probleem of de vraag)'}
_SCHRIJF_CACHE: dict[str, tuple[float, dict]] = {}


@api('adv.schrijfhulp')
def adv_schrijfhulp(c: Ctx, b: dict) -> dict:
    """{text, kind, title?}: leest de tekst van de medewerker na (v2.103.3, automatisch na een typpauze): oordeel over de inhoud,
    echte spel- en taalfouten met verbetering (klikbaar in de interface), korte tips en een verbeterde versie. 30 min per tekst onthouden."""
    _zet_auth(c)
    tekst = schoon(b.get('text') or '', 3000)
    if len(tekst.strip()) < 3:
        raise ApiFout('Er is nog geen tekst om na te lezen.')
    kind = str(b.get('kind') or '')
    soort = SCHRIJF_SOORT.get(kind, SCHRIJF_SOORT['notitie'])
    titel = schoon(b.get('title') or '', 300)
    sleutel = f'{kind}|{titel}|{tekst}'
    with _lock:
        oud = _SCHRIJF_CACHE.get(sleutel)
        if oud and time.time() - oud[0] < 1800:
            return oud[1]
    prompt = (f"Ticket: {titel or '-'}\nSoort tekst: {soort}\nTekst van de medewerker:\n<<<\n{tekst}\n>>>\n\n"
              'Lees deze tekst van een medewerker van een Nederlandse IT-servicedesk na, zoals een ervaren collega dat doet.\n'
              '1. "oordeel": goed (duidelijk en compleet genoeg voor dit doel), kan beter, of onduidelijk (de lezer begrijpt niet wat er aan de hand is of wat er gedaan is).\n'
              '2. "inhoud": een of twee korte zinnen over de INHOUD, direct aan de medewerker (je-vorm): is duidelijk wat het probleem was, wat er is gedaan '
              'en wat het resultaat of de volgende stap is? Wat mist er voor de lezer? Bij "goed" een korte bevestiging.\n'
              '3. "fouten": alleen echte spel-, taal- en typfouten volgens de Nederlandse spelling (Groene Boekje), elk met "fout" = het foute woord '
              'of stukje precies zoals het in de tekst staat (letterlijk overgenomen) en "goed" = de verbetering. Normale Nederlandse woorden, namen '
              'van personen en bedrijven, productnamen en gangbare IT-termen (Outlook, Teams, MFA, VPN, OneDrive, resetten, inloggen, e-mail) zijn GEEN fouten. '
              'Geen stijlvoorkeuren. Geen fouten = lege lijst.\n'
              '4. "tips": 0 tot 3 korte tips (een zin elk) waarmee de medewerker het de volgende keer zelf beter schrijft. Niets herhalen uit "fouten".\n'
              '5. "tekst": een verbeterde versie: nette, zakelijke en vriendelijke Nederlandse tekst, met de fouten verbeterd, afkortingen voluit, '
              'zonder persoonlijke oordelen over de klant en zonder feiten die er niet staan. Houd de lengte ongeveer gelijk. '
              'Is de tekst al goed, geef hem dan ongewijzigd terug.')
    r = _vraag(prompt, SCHRIJF_SCHEMA, 'low', 3000)
    fouten = [f for f in r.get('fouten') or [] if f.get('fout') and f['fout'] in tekst and f['fout'] != f.get('goed')][:12]
    uit = {'verdict': r['oordeel'], 'content': r['inhoud'].strip(), 'errors': fouten, 'tips': [t for t in r['tips'] if t.strip()][:3],
           'text': r['tekst'].strip()}
    with _lock:
        if len(_SCHRIJF_CACHE) > 200:
            _SCHRIJF_CACHE.clear()
        _SCHRIJF_CACHE[sleutel] = (time.time(), uit)
    return uit


def vergeet() -> None:
    with _lock:
        _CACHE.clear()
    _CLIENT.clear()
