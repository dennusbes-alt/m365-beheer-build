"""Pakbonnen, facturen en verzendberichten automatisch inlezen (v2.116.15, Voorraad).

- Postvak: `pakbonBox` in de e-mailinstellingen (Beheer > Instellingen > E-mail). Leveranciers sturen pakbonnen/facturen
  daarheen, of je stuurt ze door. Een bewaker (gestart vanuit meld.lijst, net als de antwoord-mail) leest elke ELKE seconden de
  nieuwe mail (app-token, Mail.Read; laatste 3 dagen) en verwerkt elk bericht precies een keer (hash van het bericht-id eerst in
  'pakbonnen'.seen, vers gelezen vóór schrijven). Handmatig uploaden kan ook (`vr.pb.upload`).
- Uitlezen: per mail een AI-vraag (h_advies._vraag, structured output MAIL_SCHEMA) met de tekst van de mail en de PDF's/foto's als
  document. Uitkomst: documenten (pakbon, factuur, orderbevestiging) met regels, en/of een zending (PostNL, DHL e.d.: vervoerder,
  status, leverdatum, tijdvak, track & trace, wat belangrijk is).
- Koppelen (`koppel`, puur rekenwerk): leverancier op naam (Autotask-leveranciers), per regel een bestaand product (artikelnummer,
  anders naam) en een open/bestelde bestelling (zelfde product of naam, zelfde orderreferentie, zelfde leverancier). Zo maakt een
  factuur na de pakbon van dezelfde order geen dubbele bestellingen.
- Alles zeker (AI zeker, aantal, en elke regel aan een bestaand product of bestelling gekoppeld, leverancier bekend) = direct
  verwerkt. Anders 'Te controleren' in Voorraad: de medewerker loopt de regels na, corrigeert en verwerkt (`vr.pb.verwerk`).
- Verwerken: elke regel komt als 'besteld' (onderweg) op de bestellijst (bestaande bestelling bijgewerkt of nieuwe; nieuw product
  wordt eerst in Autotask aangemaakt), met een inkooporder in Autotask bij de leverancier (zoals vr.besteld). Ongedaan maken haalt
  de nieuwe bestellingen weg en zet gekoppelde terug (de inkooporder blijft in Autotask).
- Verzendmail (PostNL, DHL e.d.): leverdatum/status/track & trace gaan als `delivery` op de bestellingen. Zit er een pakbon/factuur in
  dezelfde mail, dan gaat de levering mee met die bestellingen. Zelfde track & trace als eerder = alleen de levering bijwerken (nooit
  dubbel). Alleen een verzendmail met producten = zoals een pakbon (koppel(zending=True)): bestaande bestelling koppelen, anders nieuwe
  bestelling 'besteld' ZONDER product (product + prijzen bij Binnen), dus zonder leverancier/prijs toch automatisch. Lijkt een regel op
  een bestelling maar niet zeker, dan te controleren (geen dubbele bestelling). Zonder producten: op orderreferentie, anders voorstel.
- v2.116.18: meerdere berichten over één bestelling (bevestigd, verzonden, onderweg, bezorgd, factuur) komen bij DEZELFDE bestelling:
  track & trace (`codes`), orderreferenties (`orderRefs`), dubbele documenten (`_zelfde_doc`), leverstand (`stage`, alleen vooruit)
  en `herkoppel` na elk verwerken. Zie CLAUDE.md (v2.116.18).
- v2.160 (mens beslist bij twijfel): elke regel en elk document krijgt een zekerheid (`conf`: hoog / midden / laag) met het anker
  waarop het steunt (`anchor`): ordernummer of leveringsnummer van de leverancier, ons inkoopordernummer (PO), track & trace of ons
  ticketnummer (T2026...). Alleen HOOG (hard anker + product en aantal kloppen) wordt automatisch verwerkt; midden en laag gaan naar
  'Te controleren' met een voorstel (`vr.pb.bevestig` = voorstel in een klik). Uitzondering (keuze Justdata): verzendmail zonder nummer bij
  de enige open inkooporder van die leverancier zet alleen de leverstatus (midden, `statusOnly`).
  Dubbel: SHA-256 per bijlage (`sha`), vingerafdrukken van opgeruimde documenten 365 dagen in GEDEELD 'pakbon-register'. Schrijven naar
  'pakbonnen' gaat met versiecontrole (`GEDEELD.schrijf_als`, eTag): een mail en een document worden door precies een app geclaimd
  (`claims`, `busy`). Een fout bij uitlezen wordt een document 'fout' met Opnieuw proberen (`vr.pb.opnieuw`), nooit stil kwijt.
  Deellevering: een levering geldt alleen voor de regels van die zending; Ongedaan maken zet ook de levering terug (`prevDelivery`).
  Historie per bestelling (`history` in GEDEELD 'voorraad', h_voorraad.hist) en een notitie per zending op het ticket of project.
NIET getest met een echte mailbox en echte pakbonnen: na de eerste mails het logboek bekijken ('Pakbon: ...').
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth

log = logging.getLogger('m365beheer')
ELKE = 180
MAX_DOCS = 150
MAX_PDF = 10 * 1024 * 1024
MAX_SEEN = 2000          # gelezen mails (hash): ruim genoeg voor 14 dagen postvak
TERUG_DAGEN = 14         # zo ver kijkt de bewaker terug (app een paar dagen dicht = niets kwijt)
MAX_NIEUW = 200          # max. nieuwe berichten per keer doorlezen (oudste eerst, 10 per ronde verwerkt)
REGISTER_DAGEN = 365     # vingerafdrukken van opgeruimde documenten
REGISTER_MAX = 12000
CLAIM_MIN = 30           # een claim (mail of document) vervalt na zoveel minuten (app gecrasht of gesloten)
_STAND = {'gestart': False, 'pauze': 0.0, 'laatst': 0.0, 'staat': None}
_IK = uuid.uuid4().hex[:8]   # deze app (voor claims: welke app verwerkt een mail of document)
_lk = threading.RLock()
ZEKER = {'laag': 0, 'midden': 1, 'hoog': 2}
TICKET_RE = re.compile(r'\bT\d{8}\.\d{4}\b', re.I)
ANKER_NL = {'order': 'ordernummer van de leverancier', 'levering': 'leveringsnummer', 'po': 'ons inkoopordernummer', 'tt': 'track & trace',
            'ticket': 'ticketnummer', 'po1': 'enige open inkooporder bij deze leverancier'}
PO_RE = re.compile(r'\b(?:PO|P\.O\.|inkoop\s*order|inkooporder|purchase\s*order|uw\s+(?:order|bestel|referentie|kenmerk)\w*)\s*(?:nr\.?|nummer|number|no\.?)?\s*[:#.\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,24})', re.I)
SOORTEN = ['pakbon', 'factuur', 'orderbevestiging', 'orderoverzicht', 'zending', 'anders']
ZENDSTATUS = ['aangemeld', 'onderweg', 'vandaag', 'bezorgd', 'afhaalpunt', 'vertraagd', 'onbekend']
# v2.116.18: hoe ver een zending is (hoger = verder). Een later bericht over DEZELFDE zending zet de status nooit terug
# (bijv. 'verzonden' van de webshop dat na 'bezorgd' van PostNL binnenkomt). Vertraagd = even ver als 'vandaag'.
RANG = {'onbekend': 0, 'aangemeld': 1, 'onderweg': 2, 'vertraagd': 3, 'vandaag': 3, 'afhaalpunt': 4, 'bezorgd': 5}
# leverstand van een bestelling (los van de bestelstatus open/besteld/binnen): alleen vooruit, behalve bij een ander pakket
STAP = {'besteld': 0, 'bevestigd': 1, 'verzonden': 2, 'afhaalpunt': 3, 'bezorgd': 4}

REGEL = {'type': 'object', 'additionalProperties': False,
         'required': ['merk', 'product', 'type', 'artikelnummer', 'aantal', 'besteld', 'nogTeLeveren', 'verwachteDatum', 'stukprijs', 'prijsBekend', 'zeker', 'twijfel'],
         'properties': {'merk': {'type': 'string'}, 'product': {'type': 'string', 'description': 'productnaam zoals op het document, zonder merk'},
                        'type': {'type': 'string', 'description': 'type/modelnummer van de fabrikant'},
                        'artikelnummer': {'type': 'string', 'description': 'artikelnummer/SKU van de leverancier of fabrikant'},
                        'aantal': {'type': 'number', 'description': 'aantal IN DIT document/deze levering (pakbon: kolom "deze levering", leeg = 0; orderoverzicht: nog te leveren)'},
                        'besteld': {'type': 'number', 'description': 'totaal besteld aantal als het document dat noemt, anders 0'},
                        'nogTeLeveren': {'type': 'number', 'description': 'aantal dat nog geleverd moet worden (nalevering/backorder), anders 0'},
                        'verwachteDatum': {'type': 'string', 'description': 'verwachte leverdatum van deze regel JJJJ-MM-DD of leeg'},
                        'stukprijs': {'type': 'number', 'description': 'prijs per stuk excl. btw (0 als onbekend)'},
                        'prijsBekend': {'type': 'boolean'}, 'zeker': {'type': 'boolean', 'description': 'false als iets onleesbaar of dubbelzinnig is'},
                        'twijfel': {'type': 'string', 'description': 'kort wat onduidelijk is, anders leeg'}}}
MAIL_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['documenten', 'zending'],
    'properties': {
        'documenten': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['bestand', 'soort', 'leverancier', 'documentnummer', 'orderreferentie', 'leveringsnummer', 'kenmerk', 'ticketnummer', 'vervoerder', 'afhalen', 'datum', 'regels',
                         'aantalRegels', 'totaalAantal', 'opmerking'],
            'properties': {'bestand': {'type': 'string'}, 'soort': {'type': 'string', 'enum': SOORTEN},
                           'leverancier': {'type': 'string', 'description': 'het bedrijf dat levert/factureert (niet Justdata)'},
                           'documentnummer': {'type': 'string'}, 'orderreferentie': {'type': 'string', 'description': 'ordernummer/bestelnummer van de leverancier (nooit het klant- of debiteurnummer)'},
                           'leveringsnummer': {'type': 'string', 'description': 'leverings-/zendingsnummer op een pakbon (bijv. L123456), anders leeg'},
                           'kenmerk': {'type': 'string', 'description': 'referentie van Justdata zelf ("uw kenmerk", "uw referentie", "uw ordernummer", inkoopordernummer/PO, projectnaam) of leeg'},
                           'ticketnummer': {'type': 'string', 'description': 'ticketnummer van Justdata als dat ergens op het document of in de mail staat (vorm T20261201.0012), anders leeg'},
                           'vervoerder': {'type': 'string', 'description': 'vervoerder/expediteur op het document (PostNL, DHL ...) of leeg'},
                           'afhalen': {'type': 'boolean', 'description': 'true als de levering wordt afgehaald bij de leverancier (expediteur "Afhaal", "afhalen")'},
                           'datum': {'type': 'string', 'description': 'JJJJ-MM-DD of leeg'}, 'regels': {'type': 'array', 'items': REGEL},
                           'aantalRegels': {'type': 'number', 'description': 'hoeveel productregels er op het HELE document staan (alle pagina’s, zonder verzendkosten/korting/btw), apart nageteld'},
                           'totaalAantal': {'type': 'number', 'description': 'totaal aantal stuks als het document zelf een totaal noemt (bijv. "totaal 6 st."), anders 0'},
                           'opmerking': {'type': 'string', 'description': 'alleen iets belangrijks (bijv. deellevering, nalevering), anders leeg'}}}},
        'zending': {'type': 'object', 'additionalProperties': False,
                    'required': ['isZending', 'vervoerder', 'trackcode', 'trackUrl', 'status', 'leverdatum', 'tijdvak', 'afzender', 'orderreferentie', 'referenties', 'postcode', 'producten', 'belangrijk'],
                    'properties': {'isZending': {'type': 'boolean', 'description': 'true als dit een verzend-/bezorgbericht is (PostNL, DHL, DPD, UPS, GLS e.d.)'},
                                   'vervoerder': {'type': 'string'}, 'trackcode': {'type': 'string'}, 'trackUrl': {'type': 'string', 'description': 'https-link naar de track & trace of leeg'},
                                   'status': {'type': 'string', 'enum': ZENDSTATUS}, 'leverdatum': {'type': 'string', 'description': 'verwachte of werkelijke leverdatum JJJJ-MM-DD of leeg'},
                                   'tijdvak': {'type': 'string', 'description': 'bijv. 10:00-12:00 of leeg'}, 'afzender': {'type': 'string', 'description': 'webshop/leverancier die verstuurt'},
                                   'orderreferentie': {'type': 'string'},
                                   'referenties': {'type': 'array', 'items': {'type': 'string'}, 'description': 'alle order-, leverings- en zendingsnummers in het bericht (niet de track & trace-code, niet het klantnummer)'},
                                   'postcode': {'type': 'string', 'description': 'postcode van het afleveradres of leeg'}, 'producten': {'type': 'array', 'items': REGEL, 'description': 'producten die in deze zending zitten, als het bericht ze noemt (webshops doen dat vaak); anders leeg'},
                                   'belangrijk': {'type': 'string', 'description': 'max. één zin, alleen als het ertoe doet (handtekening nodig, ophalen bij afhaalpunt X vóór datum, vertraging); anders leeg'}}}}}
SYSTEEM = ('Je leest inkoopdocumenten en verzendberichten voor een IT-bedrijf (Justdata). Neem alleen over wat er echt staat; verzin niets. '
           'Regels zijn de geleverde/bestelde producten (geen verzendkosten, kortingen, btw of subtotalen). Neem ELKE productregel over, van alle '
           'pagina’s, ook als hetzelfde product meer keer voorkomt (dan als aparte regels); sla nooit een regel over. Bij twijfel: zeker=false met een korte reden. '
           'Prijzen excl. btw. Datums als JJJJ-MM-DD. Alles in het Nederlands. Track & trace-code precies zoals in de mail (zonder spaties); '
           'staat hij alleen in de volglink, haal hem daaruit. Vervoerder met de gangbare naam (PostNL, DHL, DPD, UPS, GLS, FedEx, TNT, Budbee, Trunkrs e.d.). '
           'Verzendplatforms (Sendcloud, MyParcel, Shipmondo, Paazl e.d.) zijn geen vervoerder: neem de echte vervoerder (bijv. carrier=postnl in de link). '
           'Webshops versturen vaak onder een andere (merk)naam dan op de pakbon: neem als afzender de naam in het bericht. Het "ordernummer" in een '
           'verzendbericht is vaak het leveringsnummer van de pakbon: zet alle nummers in referenties. '
           'Klantnummer/debiteurnummer is voor elke bestelling gelijk: nooit als orderreferentie of referentie. '
           'Pakbon met kolommen als "deze levering / besteld / nog te leveren": aantal = deze levering (leeg = 0), besteld en nogTeLeveren apart. '
           'Een overzicht van openstaande orders (orderoverzicht, backorderlijst, leverbetrouwbaarheid) is soort orderoverzicht, met ÉÉN document per '
           'ordernummer en per regel aantal = nog te leveren en de verwachte datum. Relatieve datums (vandaag, morgen, dinsdag) reken je om met de '
           'datum van de mail. Een doorgestuurde mail (FW/Doorst.): lees het oorspronkelijke bericht.')


# ---------------------------------------------------------------- opslag
def _vorm(w) -> dict:
    try:
        d = json.loads(w) if isinstance(w, str) and w else (w if isinstance(w, dict) else {})
        if not isinstance(d, dict):
            raise ValueError('geen object')
    except ValueError:   # nooit als lege lijst verder: de eerstvolgende mail zou dan alles overschrijven
        raise ApiFout('De lijst met pakbonnen in de gedeelde opslag is beschadigd en kan niet gelezen worden. Er is niets gewijzigd.') from None
    return {'docs': d.get('docs') or [], 'seen': d.get('seen') or [], 'claims': d.get('claims') or {}}


def _lees(vers: bool = False) -> dict:
    return _vorm(GEDEELD.lees_raw('pakbonnen', 0 if vers else 30))


def _lees_tag() -> tuple[dict, str]:
    if not hasattr(GEDEELD, 'lees_vers_tag'):   # eenvoudige opslag zonder versies (tests)
        return _lees(True), ''
    w, tag = GEDEELD.lees_vers_tag('pakbonnen')
    return _vorm(w), tag


def _schrijf(d: dict, tag: str | None = None) -> None:
    """Bewaren (met versiecontrole als tag bekend is: Botsing = een collega schreef er net tussendoor). Wat wegvalt (ouder dan 90 dagen,
    of meer dan MAX_DOCS) gaat met zijn vingerafdruk naar het register (365 dagen), zodat het later nog als dubbel herkend wordt."""
    grens = (datetime.now() - timedelta(days=90)).isoformat()
    # wat nog iemand moet doen (controleren, niet uitgelezen) valt nooit weg door het maximum; de rest: de nieuwste
    moet = lambda x: x.get('status') == 'controle' or (x.get('status') == 'fout' and not x.get('hidden') and (x.get('received') or '') >= grens)  # noqa: E731
    ruimte = max(0, MAX_DOCS - sum(1 for x in d['docs'] if moet(x)))
    klaar = [x['id'] for x in d['docs'] if not moet(x) and (x.get('received') or '') >= grens]
    mee = set(klaar[-ruimte:] if ruimte else [])
    docs = [x for x in d['docs'] if moet(x) or x['id'] in mee]
    houd = {x['id'] for x in docs}
    weg = [x for x in d['docs'] if x['id'] not in houd]
    oud = (datetime.now() - timedelta(minutes=CLAIM_MIN * 48)).isoformat(timespec='minutes')
    claims = {k: v for k, v in (d.get('claims') or {}).items() if str((v or {}).get('at') or '') >= oud}
    w = json.dumps({'docs': docs, 'seen': d['seen'][-MAX_SEEN:], 'claims': claims}, separators=(',', ':'))
    if not tag:
        GEDEELD.schrijf_raw('pakbonnen', w)
    else:
        GEDEELD.schrijf_als('pakbonnen', w, tag)
    if weg:
        try:
            _register_bij(weg)
        except Exception as e:  # noqa: BLE001 - het register is een extra vangnet; de documenten zelf zijn bewaard
            log.info('Pakbon: register bijwerken lukte niet: %s', str(e)[:160])


def _wijzig(fn):
    """Pakbonnen lezen (vers, met versie), fn(st) laten wijzigen en alleen bewaren als niemand er tussendoor aan zat. Botsing = opnieuw
    (max. 6 keer). fn geeft False = niets bewaren; anders wordt de uitkomst van fn teruggegeven."""
    with _lk:
        for poging in range(6):
            st, tag = _lees_tag()
            uit = fn(st)
            if uit is False:
                return False
            try:
                _schrijf(st, tag)
                return uit
            except Botsing:
                log.info('Pakbon: tegelijk gewijzigd door een andere app; opnieuw (%s)', poging + 1)
                time.sleep(0.2 + random.random() * 0.6 * (poging + 1))
    raise ApiFout('De lijst met pakbonnen werd steeds tegelijk door een collega gewijzigd. Probeer het zo opnieuw.')


def _hash(s: str) -> str:
    return hashlib.sha1(str(s).encode()).hexdigest()[:16]


def _sha(b64: str) -> str:
    """Vingerafdruk van een bijlage (SHA-256 van de bytes): dezelfde pdf in een nieuwe mail of als upload = hetzelfde document."""
    try:
        ruw = base64.b64decode(str(b64 or '') + '=' * (-len(str(b64 or '')) % 4))
    except (ValueError, TypeError):
        ruw = str(b64 or '').encode()
    return hashlib.sha256(ruw).hexdigest()[:24]


def _naam_kort(s) -> str:
    t = re.sub(r'\b(b\.?\s?v\.?|n\.?\s?v\.?|gmbh|ltd|inc|bv|nv|holding|groep|group|nederland|benelux)\b', ' ', str(s or '').lower())
    return re.sub(r'[^a-z0-9]', '', t)[:24]


def _doc_sleutel(d: dict) -> str:
    """Leverancier + soort + documentnummer als vingerafdruk (leeg als er geen nummer of leverancier is: dan niet herkenbaar)."""
    nr = re.sub(r'[^A-Z0-9]', '', str(d.get('number') or '').upper())
    lev = _naam_kort(d.get('supplier'))
    if len(nr) < 3 or not lev or d.get('kind') in (None, 'anders', 'zending', 'orderoverzicht'):
        return ''
    return _hash(f"{d.get('kind')}|{lev}|{nr}")[:12]


def _register() -> dict:
    w = GEDEELD.lees_raw('pakbon-register', 300)
    try:
        r = json.loads(w) if isinstance(w, str) and w else {}
    except ValueError:
        r = {}
    return {'a': r.get('a') or {}, 'd': r.get('d') or {}, 'm': r.get('m') or {}}


def _register_bij(docs: list) -> None:
    """Vingerafdrukken van opgeruimde documenten (alleen wat echt iets deed: verwerkt of te controleren) bewaren: 'jjmmdd' per hash."""
    nieuw = []
    for x in docs:
        if x.get('status') not in ('verwerkt', 'controle'):
            continue
        dag = re.sub(r'[^0-9]', '', str(x.get('received') or ''))[2:8] or datetime.now().strftime('%y%m%d')
        for soort, h in (('a', x.get('sha')), ('d', _doc_sleutel(x)), ('m', x.get('imid'))):
            if h:
                nieuw.append((soort, str(h)[:12], dag))
    if not nieuw:
        return
    w, tag = GEDEELD.lees_vers_tag('pakbon-register') if hasattr(GEDEELD, 'lees_vers_tag') else (GEDEELD.lees_raw('pakbon-register', 0), '')
    try:
        r = json.loads(w) if isinstance(w, str) and w else {}
    except ValueError:
        r = {}
    r = {k: dict(r.get(k) or {}) for k in ('a', 'd', 'm')}
    for soort, h, dag in nieuw:
        r[soort][h] = dag
    grens = (datetime.now() - timedelta(days=REGISTER_DAGEN)).strftime('%y%m%d')
    for k in r:
        houd = sorted(((h, d) for h, d in r[k].items() if d >= grens), key=lambda t: t[1])[-REGISTER_MAX:]
        r[k] = dict(houd)
    try:
        if not tag:
            raise Botsing('geen versie', 412)
        GEDEELD.schrijf_als('pakbon-register', json.dumps(r, separators=(',', ':')), tag)
    except Botsing:
        GEDEELD.schrijf_raw('pakbon-register', json.dumps(r, separators=(',', ':')))   # zeldzaam: het register is alleen aanvullend


def _in_register(soort: str, h: str) -> str:
    """'jjmmdd' als deze vingerafdruk in het register staat, anders ''."""
    if not h:
        return ''
    try:
        return str(_register()[soort].get(str(h)[:12]) or '')
    except Exception:  # noqa: BLE001
        return ''


def _dag_nl(jjmmdd: str) -> str:
    return f"{jjmmdd[4:6]}-{jjmmdd[2:4]}-20{jjmmdd[:2]}" if len(jjmmdd or '') == 6 else ''


# ---------------------------------------------------------------- mailbox
def start(staat=None) -> None:
    if staat is not None:
        _STAND['staat'] = staat   # v2.160: automatisch verwerkt komt in het activiteitenlog van deze app
    with _lk:
        if _STAND['gestart']:
            return
        _STAND['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='pakbonnen').start()


def _activiteit(tekst: str) -> None:
    st = _STAND.get('staat')
    try:
        if st is not None:
            st.activiteit.add('-', 'Pakbonnenpostvak', tekst)
    except Exception:  # noqa: BLE001
        pass


def _lus() -> None:
    time.sleep(45)
    while True:
        try:
            if time.time() >= _STAND['pauze']:
                controleer()
        except Exception as e:  # noqa: BLE001
            log.info('Pakbon: %s', str(e)[:300])
            _STAND['pauze'] = time.time() + 900
        time.sleep(ELKE)


def _box() -> str:
    from .h_mail import instellingen
    return instellingen().get('pakbonBox') or ''


def _graph_get(pad: str, params: dict | None = None, tekst: bool = False) -> dict:
    from .h_servicecall import _S, _app_token
    h = {'Authorization': 'Bearer ' + _app_token()}
    if tekst:
        h['Prefer'] = 'outlook.body-content-type="text"'
    if pad.startswith('https://') and not pad.startswith('https://graph.microsoft.com/'):
        raise ApiFout('Onverwacht adres bij het lezen van het postvak.')
    r = _S.get(pad if pad.startswith('https://') else 'https://graph.microsoft.com/v1.0' + pad, params=params, timeout=60, headers=h)
    try:
        d = r.json() if r.content else {}
    except ValueError:   # een foutpagina in plaats van een antwoord
        d = None
    if r.status_code >= 400:
        uitleg = (d.get('error') or {}).get('message', '') if isinstance(d, dict) and isinstance(d.get('error'), dict) else ''
        raise ApiFout(f'Pakbonnenpostvak lezen: {r.status_code} {uitleg}'[:240], r.status_code)
    if not isinstance(d, dict):
        raise ApiFout('Pakbonnenpostvak lezen: Microsoft gaf een onleesbaar antwoord. Probeer het zo opnieuw.')
    return d


def controleer() -> int:
    """Nieuwe mail in het pakbonnenpostvak uitlezen. Geeft het aantal verwerkte berichten."""
    from . import h_advies as AD
    from . import h_autotask as A
    from .h_servicecall import _geheim
    box = _box()
    if not box or A._sleutel() is None or not _geheim() or not AD._sleutel():   # noqa: SLF001
        return 0
    _STAND['laatst'] = time.time()
    nieuw = _nieuwe_berichten(box)
    n = 0
    for m in reversed(nieuw[-10:]):   # oudste eerst, max. 10 per ronde (de rest volgende ronde: blijft ongelezen, dus niets kwijt)
        claim = _claim_mail(m)
        if claim == 'kopie':
            log.info('Pakbon: %s is een kopie van een al gelezen mail; overgeslagen', (m.get('subject') or '')[:60])
            continue
        if claim != 'ok':
            continue   # al gelezen, of een andere app (collega) leest hem
        try:
            if _lees_mail(box, m):
                n += 1
        finally:
            _klaar_mail(m)
    if n:
        log.info('Pakbon: %s bericht(en) uitgelezen uit het pakbonnenpostvak', n)
    return n


def _kop_mail(box: str, m: dict) -> dict:
    van = ((m.get('from') or {}).get('emailAddress') or {})
    return {'source': 'mail', 'box': box, 'messageId': m['id'], 'from': van.get('address') or '', 'fromName': van.get('name') or '',
            'subject': m.get('subject') or '', 'received': str(m.get('receivedDateTime') or '')[:19],
            'imid': _hash('imid:' + str(m.get('internetMessageId')))[:12] if m.get('internetMessageId') else ''}


def _lees_mail(box: str, m: dict) -> bool:
    """Een geclaimde mail uitlezen. Elke fout (ook onverwachte) wordt een document 'fout' met de reden: nooit stil kwijt, en met
    Opnieuw proberen (vr.pb.opnieuw) later nog uit te lezen."""
    kop = _kop_mail(box, m)
    try:
        tekst = ((_graph_get(f"/users/{box}/messages/{m['id']}", {'$select': 'body'}, tekst=True).get('body') or {}).get('content') or '')
        bijlagen = _bijlagen(box, m['id']) if m.get('hasAttachments') else []
        lees_bericht(kop, tekst, bijlagen)
        return True
    except Exception as e:  # noqa: BLE001
        log.info('Pakbon: bericht %s niet uitgelezen: %s', (m.get('subject') or '')[:60], str(e)[:300])
        reden = str(e) if isinstance(e, ApiFout) else f'{type(e).__name__}: {e}'
        try:
            _bewaar_doc({'id': uuid.uuid4().hex[:10], **kop, 'status': 'fout', 'error': reden[:300], 'kind': 'anders', 'lines': [], 'retry': True})
        except Exception as e2:  # noqa: BLE001
            log.info('Pakbon: fout-document bewaren lukte niet (%s); de mail wordt vrijgegeven voor een volgende ronde', str(e2)[:160])
            _vrijgeven_mail(m)
        return False


def _nieuwe_berichten(box: str) -> list[dict]:
    """Nieuwe mail van nieuw naar oud: pagina's van 25 doorlezen tot een hele pagina al gelezen is (max. TERUG_DAGEN dagen en
    MAX_NIEUW berichten). Zo raakt er niets kwijt bij veel mail tegelijk of als de app een paar dagen dicht was. Zonder de tekst
    (die wordt per nieuw bericht opgehaald)."""
    sinds = (datetime.now(timezone.utc) - timedelta(days=TERUG_DAGEN)).strftime('%Y-%m-%dT%H:%M:%SZ')
    st = _lees(True)
    half = {h for h, v in st['claims'].items() if _half_gelezen(v)}   # app gesloten tijdens het uitlezen: opnieuw
    seen = set(st['seen']) - half
    r = _graph_get(f'/users/{box}/mailFolders/inbox/messages', {
        '$filter': f'receivedDateTime ge {sinds}', '$select': 'id,internetMessageId,subject,from,receivedDateTime,hasAttachments', '$top': '25',
        '$orderby': 'receivedDateTime desc'})
    uit: list = []
    for _ in range(MAX_NIEUW // 25 + 1):
        nieuw = [m for m in r.get('value') or [] if _hash(m['id']) not in seen]
        uit += nieuw
        half -= {_hash(m['id']) for m in r.get('value') or []}
        if (not nieuw and not half) or len(uit) >= MAX_NIEUW or not r.get('@odata.nextLink'):
            break
        r = _graph_get(r['@odata.nextLink'])
    return uit[:MAX_NIEUW]


def _half_gelezen(v: dict | None) -> bool:
    """Claim op een mail waarvan het uitlezen nooit is afgerond (`reading`) en die ouder is dan CLAIM_MIN: de app is toen gesloten of gecrasht."""
    grens = (datetime.now() - timedelta(minutes=CLAIM_MIN)).isoformat(timespec='minutes')
    return bool((v or {}).get('reading')) and str((v or {}).get('at') or '') < grens


def _klaar_mail(m: dict) -> None:
    """Uitlezen afgerond (gelukt, of als fout-document bewaard): de claim hoeft niet meer."""
    h = _hash(m['id'])

    def fn(st):
        return bool(st['claims'].pop(h, None))
    try:
        _wijzig(fn)
    except Exception as e:  # noqa: BLE001 - dan wordt de mail later nog eens gelezen; dubbele documenten worden herkend
        log.info('Pakbon: claim op gelezen mail weghalen lukte niet: %s', str(e)[:160])


def _claim_mail(m: dict) -> str:
    """Een mail claimen met versiecontrole: precies een app (collega) leest hem. 'ok', 'kopie' (zelfde internetMessageId als een
    gelezen mail) of '' (al gelezen of geclaimd door een andere app)."""
    h = _hash(m['id'])
    hi = _hash('imid:' + str(m.get('internetMessageId') or '')) if m.get('internetMessageId') else ''
    nu = datetime.now().isoformat(timespec='minutes')
    oud = bool(hi and _in_register('m', hi))   # al eens gelezen, maar uit de lijst gelezen mails opgeruimd

    def fn(st):
        if h in st['seen']:
            if not _half_gelezen(st['claims'].get(h)):
                return False
            st['claims'][h] = {'by': _IK, 'at': nu, 'reading': True}
            return 'ok'
        st['seen'].append(h)
        if oud or (hi and hi in st['seen']):
            return 'kopie'
        if hi:
            st['seen'].append(hi)
        st['claims'][h] = {'by': _IK, 'at': nu, 'reading': True}
        return 'ok'
    uit = _wijzig(fn)
    if uit != 'ok':
        return uit or ''
    # controle achteraf: staat onze claim er echt? (als de versiecontrole van SharePoint niet zou werken, wint de laatste schrijver)
    return 'ok' if (_lees(True)['claims'].get(h) or {}).get('by') == _IK else ''


def _vrijgeven_mail(m: dict) -> None:
    """Claim terugdraaien (alleen als zelfs het fout-document niet bewaard kon worden): volgende ronde opnieuw."""
    h = _hash(m['id'])
    hi = _hash('imid:' + str(m.get('internetMessageId') or '')) if m.get('internetMessageId') else ''

    def fn(st):
        st['seen'] = [x for x in st['seen'] if x not in (h, hi)]
        st['claims'].pop(h, None)
        return True
    try:
        _wijzig(fn)
    except Exception as e:  # noqa: BLE001
        log.info('Pakbon: mail vrijgeven lukte niet: %s', str(e)[:160])


def _bijlagen(box: str, mid: str) -> list[dict]:
    """PDF's en foto's van een bericht: [{id, name, type, data(base64)}] (max. 5, elk max. 10 MB)."""
    lijst = _graph_get(f'/users/{box}/messages/{mid}/attachments', {'$select': 'id,name,contentType,size,isInline'}).get('value') or []
    uit = []
    for a in lijst:
        naam = str(a.get('name') or '')
        soort = str(a.get('contentType') or '').lower()
        pdf = soort == 'application/pdf' or naam.lower().endswith('.pdf')
        foto = soort in ('image/jpeg', 'image/png') and not a.get('isInline') and not _sierplaatje(naam, int(a.get('size') or 0))
        if not (pdf or foto) or int(a.get('size') or 0) > MAX_PDF:
            continue
        x = _graph_get(f'/users/{box}/messages/{mid}/attachments/{a["id"]}')
        if x.get('contentBytes'):
            uit.append({'id': a['id'], 'name': naam, 'type': 'application/pdf' if pdf else soort, 'data': x['contentBytes']})
        if len(uit) >= 5:
            break
    return uit


def _sierplaatje(naam: str, grootte: int) -> bool:
    """Logo, handtekening of plaatje uit de mailopmaak (bijv. van Inky/Outlook als bijlage meegestuurd): geen pakbon."""
    return bool(re.search(r'inline|signature|handtekening|logo|banner|^image0\d*\.|^outlook-|^~wrd', naam or '', re.I)) or 0 < grootte < 20_000


# ---------------------------------------------------------------- uitlezen
def _getal(v) -> int:
    try:
        return max(0, int(round(float(v or 0))))
    except (TypeError, ValueError):
        return 0


def _regels(lijst: list) -> list[dict]:
    uit = []
    for i, x in enumerate(lijst or []):
        r = {'i': i, 'brand': str(x.get('merk') or '').strip(), 'name': str(x.get('product') or '').strip(), 'model': str(x.get('type') or '').strip(),
             'sku': str(x.get('artikelnummer') or '').strip(), 'qty': _getal(x.get('aantal')),
             'cost': round(float(x.get('stukprijs') or 0), 2) if x.get('prijsBekend') else None, 'sure': bool(x.get('zeker')), 'doubt': x.get('twijfel') or ''}
        besteld, rest = _getal(x.get('besteld')), _getal(x.get('nogTeLeveren'))
        if besteld:
            r['ordered'] = besteld
        if rest:
            r['left'] = rest
        if re.match(r'^\d{4}-\d{2}-\d{2}$', str(x.get('verwachteDatum') or '')):
            r['expected'] = x['verwachteDatum']
        if r['qty'] == 0 and (besteld or rest):   # v2.116.19: staat op de pakbon maar zit niet in deze levering
            r['notInShipment'] = True
        uit.append(r)
    return [r for r in uit if r['name'] or r['sku'] or r['model']]   # v2.118.1: ook een regel met alleen een typenummer telt


def lees_bericht(kop: dict, tekst: str, bijlagen: list[dict]) -> list[dict]:
    """Eén mail of upload uitlezen (AI), koppelen en bewaren. Geeft de gemaakte documenten."""
    from .h_advies import _vraag
    kop = {**kop, 'ticketRefs': _tickets(kop.get('subject'), tekst)}
    if kop.get('source') == 'upload' and bijlagen:
        eerder = _bekend_bestand(bijlagen)
        if eerder:   # precies hetzelfde bestand al eerder ingelezen of ontvangen: niets opnieuw (geen AI-vraag)
            doc = {'id': uuid.uuid4().hex[:10], **kop, 'kind': 'anders', 'status': 'dubbel', 'lines': [], 'mergedInto': eerder.get('id') or '',
                   'sha': _sha(bijlagen[0].get('data')), 'note': f"Dit bestand is al eerder ingelezen of ontvangen ({_tijd(eerder.get('received')) or 'eerder'}): niets opnieuw gedaan."}
            _bewaar_doc(doc)
            return [doc]
    inhoud: list = []
    for b in bijlagen:
        if b['type'] == 'application/pdf':
            inhoud.append({'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': b['data']}, 'title': b['name'][:200]})
        else:
            inhoud.append({'type': 'image', 'source': {'type': 'base64', 'media_type': b['type'], 'data': b['data']}})
    namen = ', '.join(b['name'] for b in bijlagen) or 'geen'
    inhoud.append({'type': 'text', 'text': (f"Mail van: {kop.get('fromName') or ''} <{kop.get('from') or ''}>\nOnderwerp: {kop.get('subject') or ''}\n"
                                            f"Datum van de mail: {_datum_nl(kop.get('received'), kop.get('source') == 'mail')}\n"
                                            f"Bijlagen: {namen}\n\nTekst van de mail:\n{re.sub(r'\n{3,}', '\n\n', tekst or '')[:12000]}\n\n"
                                            'Lees per bijlage het document uit (soort "anders" voor algemene voorwaarden, reclame e.d.), en of de mail '
                                            'zelf een verzend-/bezorgbericht is. Staat een pakbon of factuur alleen in de mailtekst, geef die dan als document met bestand "mailtekst".')})
    if not bijlagen and not (tekst or '').strip():
        raise ApiFout('Leeg bericht.')
    r = _vraag(inhoud, MAIL_SCHEMA, effort='low', max_tokens=16000, systeem=SYSTEEM)
    return verwerk_uitkomst(kop, r, bijlagen)


def _tickets(*teksten) -> list[str]:
    """Ticketnummers van Justdata (T20261201.0012) in onderwerp, mailtekst of kenmerk."""
    return sorted({m.upper() for t in teksten for m in TICKET_RE.findall(str(t or ''))})[:8]


def _eigen_refs(*teksten) -> list[str]:
    """Onze eigen referenties op een document (kenmerk, 'uw ordernummer', inkoopordernummer): het geheel en losse nummers erin."""
    uit = []
    for t in teksten:
        t = str(t or '').strip()
        if not t:
            continue
        for x in [t, *re.split(r'[\s,;:/()]+', t), *(m.group(1) for m in PO_RE.finditer(t))]:
            if _ref(x) and re.search(r'\d', x) and x not in uit:
                uit.append(x[:40])
    return uit[:10]


def _bekend_bestand(bijlagen: list[dict]) -> dict | None:
    """Zijn ALLE bijlagen al bekend (zelfde vingerafdruk in de lijst of in het register)? Dan het eerdere document (of {received})."""
    docs = _lees(True)['docs']
    gevonden = None
    for b in bijlagen:
        h = _sha(b.get('data'))
        x = next((x for x in reversed(docs) if x.get('sha') == h and x.get('status') in ('verwerkt', 'controle')), None)
        if not x:
            dag = _in_register('a', h)
            x = {'id': '', 'received': f"20{dag[:2]}-{dag[2:4]}-{dag[4:6]}"} if dag else None
        if not x:
            return None
        gevonden = gevonden or x
    return gevonden


def _datum_nl(s, utc: bool = True) -> str:
    """'2026-11-29T14:05:00' (UTC uit Graph) -> 'zondag 29-11-2026 15:05 (2026-11-29)' in Nederlandse tijd, voor relatieve datums."""
    try:
        t = datetime.fromisoformat(str(s or '')[:19])
        if utc:
            t = t.replace(tzinfo=timezone.utc).astimezone()
    except ValueError:
        t = datetime.now()
    dagen = ['maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag']
    return f"{dagen[t.weekday()]} {t:%d-%m-%Y %H:%M} ({t:%Y-%m-%d})"


def _schone_url(url: str) -> str:
    """Volglink uitpakken: Microsoft Safe Links (url=...) en andere doorsturers met de echte link als parameter. Links van
    beveiligingsdiensten zonder leesbare bestemming (Inky e.d.) vallen weg: liever geen link dan een link die nergens heen gaat."""
    from urllib.parse import parse_qs, unquote, urlparse
    url = str(url or '').strip()
    for _ in range(3):
        if not url.startswith('https://'):
            return ''
        u = urlparse(url)
        q = parse_qs(u.query)
        doel = next((q[k][0] for k in ('url', 'u', 'target', 'redirect', 'dest') if q.get(k) and unquote(q[k][0]).startswith('http')), '')
        if doel and re.search(r'safelinks|protection\.outlook|urldefense|mimecast|inky|proofpoint|barracuda', u.netloc, re.I):
            url = unquote(doel)
            continue
        break
    return '' if re.search(r'(^|\.)(inky\.(com|net)|mimecast\.com|urldefense\.com|proofpoint\.com)$', urlparse(url).netloc, re.I) else url


def volglink(carrier: str, code: str, postcode: str = '') -> str:
    """Volglink van de vervoerder zelf als de mail er geen (bruikbare) gaf. Alleen waar de opbouw vast staat."""
    from urllib.parse import quote
    if not code:
        return ''
    pc = re.sub(r'\s', '', postcode or '').upper()
    return {'PostNL': f"https://jouw.postnl.nl/track-and-trace/{quote(code)}-NL-{quote(pc)}" if re.match(r'^\d{4}[A-Z]{2}$', pc) else '',
            'DHL': f"https://www.dhl.com/nl-nl/home/tracking.html?tracking-id={quote(code)}",
            'UPS': f"https://www.ups.com/track?tracknum={quote(code)}",
            'DPD': f"https://www.dpdgroup.com/nl/mydpd/my-parcels/track?parcelNumber={quote(code)}",
            'GLS': f"https://gls-group.com/NL/nl/volg-je-pakket?match={quote(code)}"}.get(carrier, '')


def _levering(z: dict, regels: list, ontvangen: str) -> dict:
    ruw = str(z.get('trackUrl') or '')
    url = _schone_url(ruw)
    code = _code(z.get('trackcode')) or _code_uit_url(url) or _code_uit_url(ruw)
    carrier = vervoerder(z.get('vervoerder'), url)
    if carrier == 'Sendcloud':   # verzendplatform, geen vervoerder: de echte staat meestal in de link (carrier=postnl)
        m = re.search(r'carrier=([a-z_]+)', url or ruw, re.I)
        carrier = vervoerder(m.group(1), '') if m else ''
    url = url or volglink(carrier, code, z.get('postcode') or '')
    return {'carrier': carrier, 'code': code, 'url': url,
            'status': z.get('status') if z.get('status') in RANG else 'onbekend', 'date': z.get('leverdatum') or '', 'window': z.get('tijdvak') or '',
            'important': (z.get('belangrijk') or '')[:200], 'products': [f"{r['qty']}x {(r['brand'] + ' ' + r['name']).strip()}" for r in regels][:10],
            'at': ontvangen or datetime.now().isoformat(timespec='minutes')}


def _uniek(lijst) -> list[str]:
    """Referenties zonder lege en dubbele (vergeleken als _ref), in volgorde."""
    uit, gezien = [], set()
    for x in lijst or []:
        x = str(x or '').strip()[:40]
        if _ref(x) and _ref(x) not in gezien:
            gezien.add(_ref(x))
            uit.append(x)
    return uit


def _levering_pakbon(d: dict, ontvangen: str) -> dict:
    """Levering volgens de pakbon zelf (v2.116.19): expediteur bekend = verzonden met die vervoerder; afhalen = klaar bij de leverancier."""
    nu = ontvangen or datetime.now().isoformat(timespec='minutes')
    if d.get('afhalen'):
        return {'carrier': '', 'code': '', 'url': '', 'status': 'afhaalpunt', 'date': '', 'window': '', 'pickup': True,
                'important': f"Klaar om af te halen bij {d.get('leverancier') or 'de leverancier'}"[:200], 'products': [], 'at': nu}
    return {'carrier': vervoerder(d.get('vervoerder')), 'code': '', 'url': '', 'status': 'aangemeld', 'date': '', 'window': '',
            'important': '', 'products': [], 'at': nu}


def _vervang_overzicht(doc: dict) -> None:
    """Een nieuwer orderoverzicht van dezelfde order vervangt een ouder dat nog te controleren staat (geen stapel dagelijkse lijsten)."""
    nr = _ref(doc.get('orderRef') or doc.get('number'))
    if not nr:
        return

    def fn(st):
        n = 0
        for x in st['docs']:
            if x.get('kind') == 'orderoverzicht' and x.get('status') == 'controle' and _ref(x.get('orderRef') or x.get('number')) == nr:
                x.update(status='dubbel', mergedInto=doc['id'], note='Vervangen door een nieuwer orderoverzicht van deze order.')
                n += 1
        return n or False
    _wijzig(fn)


def verwerk_uitkomst(kop: dict, r: dict, bijlagen: list[dict] | None = None) -> list[dict]:
    """Uitkomst van de AI koppelen en bewaren. Documenten ÉÉN VOOR ÉÉN: koppelen, (automatisch) verwerken en bewaren, pas dan het
    volgende. Zo ziet een factuur in dezelfde mail de bestellingen die de pakbon net maakte (nooit dubbel)."""
    bijlagen = bijlagen or []
    gemaakt = []
    at = _at()
    z = r.get('zending') or {}
    lev = _levering(z, _regels(z.get('producten')), kop.get('received') or '') if z.get('isZending') else None
    for d in r.get('documenten') or []:
        if d.get('soort') not in ('pakbon', 'factuur', 'orderbevestiging', 'orderoverzicht') or not d.get('regels'):
            continue
        bijl = next((b for b in bijlagen if b['name'] == d.get('bestand')), None)
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'attachmentId': (bijl or {}).get('id'), 'file': d.get('bestand') or '', 'kind': d['soort'],
               'supplier': d.get('leverancier') or '', 'number': d.get('documentnummer') or '', 'orderRef': d.get('orderreferentie') or '',
               'shipRef': d.get('leveringsnummer') or '', 'kenmerk': str(d.get('kenmerk') or '')[:80],
               'date': d.get('datum') or '', 'note': d.get('opmerking') or '', 'status': 'controle',
               'lines': _regels(d['regels']), 'sha': _sha(bijl['data']) if bijl else '',
               'ticketRefs': _tickets(*(kop.get('ticketRefs') or []), d.get('ticketnummer'), d.get('kenmerk')),
               'ourRefs': _eigen_refs(d.get('kenmerk')),
               'expectedLines': _getal(d.get('aantalRegels')), 'expectedQty': _getal(d.get('totaalAantal'))}
        doc['droppedLines'] = len(d['regels']) - len(doc['lines'])   # regels zonder naam/artikelnummer/type: nalopen, niet stil weglaten
        if doc['kind'] == 'pakbon' and not _ref(doc['shipRef']) and _ref(doc['number']) and not _zelfde_ref(doc['number'], doc['orderRef']):
            doc['shipRef'] = doc['number']   # geen apart leveringsnummer: het pakbonnummer is dan het nummer van deze levering
        doc['refs'] = _uniek([doc['orderRef'], doc['number'], doc['shipRef']])
        if lev:   # pakbon/factuur in dezelfde mail als het verzendbericht: de levering gaat mee met die bestellingen
            doc['delivery'] = lev
        elif doc['kind'] == 'pakbon' and kop.get('source') == 'mail' and (d.get('afhalen') or d.get('vervoerder')):
            doc['delivery'] = _levering_pakbon(d, kop.get('received') or '')
        if doc['kind'] == 'orderoverzicht':   # dagelijks overzicht: nooit 'dubbel', wel een ouder overzicht van die order vervangen
            _vervang_overzicht(doc)
            doc = koppel_doc(at, doc)
            _afronden(at, doc)
            gemaakt.append(doc)
            continue
        eerder = _zelfde_doc(doc)
        if eerder:   # hetzelfde document nog eens (doorgestuurd, herinnering, kopie): niets dubbel doen
            doc.update(status='dubbel', mergedInto=eerder['id'], note=f"Zelfde {SOORT_NL.get(doc['kind'], doc['kind'])} als eerder ontvangen ({_tijd(eerder.get('received'))}): niets opnieuw gedaan.")
            if lev and eerder.get('orderIds'):
                _zet_levering(set(eerder['orderIds']) - set(eerder.get('backorder') or []), lev, doc['id'], doc.setdefault('prevDelivery', {}))
        elif _in_register('a', doc['sha']) or _in_register('d', _doc_sleutel(doc)):
            dag = _in_register('a', doc['sha']) or _in_register('d', _doc_sleutel(doc))
            doc.update(status='dubbel', note=f"Zelfde {SOORT_NL.get(doc['kind'], doc['kind'])} als eerder ontvangen ({_dag_nl(dag)}, al opgeruimd uit de lijst): niets opnieuw gedaan.")
        else:
            doc = koppel_doc(at, doc)
        _afronden(at, doc)
        gemaakt.append(doc)
    if lev and not gemaakt:
        regels = _regels(z.get('producten'))
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'kind': 'zending', 'status': 'controle', 'lines': regels,
               'supplier': z.get('afzender') or '', 'orderRef': z.get('orderreferentie') or '', 'delivery': lev,
               'refs': _uniek([z.get('orderreferentie'), *(z.get('referenties') or [])])}
        doc = koppel_zending(at, doc)
        _afronden(at, doc)
        gemaakt.append(doc)
    if not gemaakt:   # niets bruikbaars (bijv. nieuwsbrief): bewaren als 'genegeerd' zodat zichtbaar is dat hij gelezen is
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'kind': 'anders', 'status': 'genegeerd', 'lines': [], 'note': 'Geen pakbon, factuur of verzendbericht gevonden.'}
        _bewaar_doc(doc)
        gemaakt.append(doc)
    return gemaakt


def _afronden(at, doc: dict) -> None:
    """Zeker (hoog) = direct verwerken; daarna bewaren en openstaande documenten van dezelfde bestelling opnieuw bekijken."""
    if doc['status'] == 'auto':
        try:
            verwerk(at, doc, doc['lines'], None, 'Automatisch (pakbonnenpostvak)')
            _activiteit(f"{SOORT_NL.get(doc['kind'], doc['kind']).capitalize()} {doc.get('number') or ''} van {doc.get('supplierMatch') or doc.get('supplier') or 'leverancier'} "
                        f"automatisch verwerkt ({_anker_tekst(doc)}): {len(doc.get('created') or [])} nieuw, {len(doc.get('linked') or [])} bestelling(en) bijgewerkt.")
        except Exception as e:  # noqa: BLE001 - elke fout: nalopen in plaats van stil kwijt
            log.info('Pakbon: automatisch verwerken lukte niet (%s); te controleren', e)
            if doc.get('status') == 'verwerkt':   # de bestellijst is al bijgewerkt: nooit terug naar controleren (anders dubbel)
                doc['error'] = f"Verwerkt, maar daarna ging iets mis: {str(e)[:160]}"
            else:
                doc['status'], doc['error'] = 'controle', str(e)[:200]
                doc.setdefault('confidence', {})['why'] = f"Automatisch verwerken lukte niet: {str(e)[:160]}"
    elif doc['status'] == 'verwerkt' and doc.get('kind') == 'zending' and not doc.get('lines'):
        _activiteit(f"Verzendbericht {(doc.get('delivery') or {}).get('carrier') or ''} automatisch bij {len(doc.get('orderIds') or [])} bestelling(en) gezet ({_anker_tekst(doc)}).".replace('  ', ' '))
    _bewaar_doc(doc)
    log.info('Pakbon: %s %s van %s (%s regels, track & trace %s) -> %s', doc['kind'], doc.get('number') or '', doc.get('supplier') or doc.get('from'),
             len(doc['lines']), (doc.get('delivery') or {}).get('code') or '-', doc['status'])
    if doc['status'] == 'verwerkt':
        _na_verwerken(doc)


def _bewaar_doc(doc: dict) -> None:
    doc.pop('busy', None)

    def fn(st):
        st['docs'] = [x for x in st['docs'] if x['id'] != doc['id']] + [doc]
        return True
    _wijzig(fn)


def _anker_tekst(doc: dict) -> str:
    a = (doc.get('confidence') or {}).get('anchor') or []
    return ', '.join(ANKER_NL.get(x, x) for x in a) or 'zonder nummer'


def _at():
    from . import h_autotask as A
    return A._at()   # noqa: SLF001


# ---------------------------------------------------------------- koppelen (puur rekenwerk + Autotask-lijsten)
_STOP = {'de', 'het', 'een', 'en', 'met', 'voor', 'van', 'incl', 'excl', 'stuk', 'st', 'x', '-'}


def _woorden(s: str) -> set:
    return {w for w in re.findall(r'[a-z0-9]+', str(s or '').lower()) if w not in _STOP and len(w) > 1}


def _lijkt(a: str, b: str) -> float:
    wa, wb = _woorden(a), _woorden(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def _zelfde_ref(a: str, b: str) -> bool:
    a, b = re.sub(r'[^a-z0-9]', '', str(a or '').lower()), re.sub(r'[^a-z0-9]', '', str(b or '').lower())
    return len(a) >= 4 and a == b


# ---------------------------------------------------------------- zendingen herkennen (v2.116.18)
SOORT_NL = {'pakbon': 'pakbon', 'factuur': 'factuur', 'orderbevestiging': 'orderbevestiging', 'zending': 'verzendbericht'}
VERVOERDERS = [('postnl', 'PostNL'), ('dhl', 'DHL'), ('dpd', 'DPD'), ('ups', 'UPS'), ('gls', 'GLS'), ('fedex', 'FedEx'), ('tnt', 'TNT'),
               ('budbee', 'Budbee'), ('trunkrs', 'Trunkrs'), ('bpost', 'bpost'), ('homerr', 'Homerr'), ('cycloon', 'Cycloon'), ('sendcloud', 'Sendcloud')]


def _code(s) -> str:
    """Track & trace-code vergelijkbaar maken: alleen hoofdletters en cijfers (spaties, streepjes weg). Minder dan 6 tekens = geen code."""
    c = re.sub(r'[^A-Z0-9]', '', str(s or '').upper())
    return c if len(c) >= 6 else ''


def _ref(s) -> str:
    """Order-/documentnummer vergelijkbaar (zoals _zelfde_ref: minimaal 4 tekens)."""
    c = re.sub(r'[^a-z0-9]', '', str(s or '').lower())
    return c if len(c) >= 4 else ''


def _code_uit_url(url: str) -> str:
    m = re.search(r'[?&#/](?:barcode|tracking[-_]?(?:number|code|id)?|track(?:ing)?nr|tracknumber|awb|parcelnumber|shipmentnumber|code)[=/]([A-Za-z0-9-]{8,40})', url or '', re.I)
    return _code(m.group(1)) if m else ''


def _is_vervoerder(naam: str) -> bool:
    t = str(naam or '').lower()
    return any(re.search(rf'\b{k}', t) for k, _ in VERVOERDERS)


def vervoerder(naam: str, url: str = '') -> str:
    """Vaste schrijfwijze (PostNL, DHL, ...), herkend aan de naam of de volglink; anders de naam zoals in de mail."""
    t = f"{naam or ''} {url or ''}".lower()
    for sleutel, net in VERVOERDERS:
        if re.search(rf'\b{sleutel}', t) or f'{sleutel}.' in t:
            return net
    return str(naam or '').strip()[:40]


def _tijd(s) -> str:
    s = str(s or '')[:16]
    return f"{s[8:10]}-{s[5:7]} {s[11:16]}".strip() if len(s) >= 10 else s


def _zelfde_doc(doc: dict) -> dict | None:
    """Hetzelfde document al eerder ontvangen? Zelfde soort + documentnummer + leverancier (niet: genegeerd/fout/dubbel)."""
    from .h_rmm import zelfde_naam
    nummer = lambda s: re.sub(r'[^A-Z0-9]', '', str(s or '').upper())   # noqa: E731  (documentnummers zijn soms kort, bijv. OB-1)
    nr = nummer(doc.get('number'))
    docs = _lees(True)['docs']
    if doc.get('sha'):   # precies hetzelfde bestand (ook een herinnering met dezelfde bijlage)
        x = next((x for x in reversed(docs) if x['id'] != doc['id'] and x.get('sha') == doc['sha'] and x.get('kind') == doc.get('kind')
                  and x.get('status') not in ('genegeerd', 'fout', 'dubbel')), None)
        if x:
            return x
    if len(nr) < 3:
        return None
    for x in reversed(docs):
        if x['id'] == doc['id'] or x.get('kind') != doc.get('kind') or x.get('status') in ('genegeerd', 'fout', 'dubbel'):
            continue
        if nummer(x.get('number')) == nr and (not x.get('supplier') or not doc.get('supplier') or zelfde_naam(x['supplier'], doc['supplier'])):
            return x
    return None


def _combineer(oud: dict | None, nieuw: dict) -> dict:
    """Twee berichten over een levering samenvoegen. Ander pakket (andere code) = het nieuwste bericht. Zelfde zending: de verste status
    wint (nooit terug), bij gelijke stand het nieuwste bericht; lege velden worden aangevuld uit het andere bericht."""
    if not oud:
        return dict(nieuw)
    co, cn = _code(oud.get('code')), _code(nieuw.get('code'))
    if co and cn and co != cn:
        return dict(nieuw) if str(nieuw.get('at') or '') >= str(oud.get('at') or '') else dict(oud)
    ro, rn = RANG.get(oud.get('status'), 0), RANG.get(nieuw.get('status'), 0)
    eerst, ander = (nieuw, oud) if rn > ro or (rn == ro and str(nieuw.get('at') or '') >= str(oud.get('at') or '')) else (oud, nieuw)
    uit = {**{k: v for k, v in ander.items() if v not in (None, '', [])}, **{k: v for k, v in eerst.items() if v not in (None, '', [])}}
    uit.setdefault('status', 'onbekend')
    if eerst.get('status') == 'bezorgd':   # bezorgd: verwachte datum/tijdvak/waarschuwing van een eerder bericht zijn niet meer van belang
        uit['important'] = eerst.get('important') or ''
        uit['window'] = eerst.get('window') or ''
    return uit


def order_refs(o: dict) -> list[str]:
    """Alle nummers waaronder een bestelling bekend is: orderreferentie, inkooporder, ordernummers, pakbon-/factuur-/leveringsnummers."""
    return [x for x in (o.get('supplierRef'), o.get('poNumber'), o.get('shipRef'), *(o.get('orderRefs') or []), *(o.get('docRefs') or [])) if x]


def _stap_van(status: str) -> str | None:
    return {'bezorgd': 'bezorgd', 'afhaalpunt': 'afhaalpunt', 'aangemeld': 'verzonden', 'onderweg': 'verzonden', 'vandaag': 'verzonden',
            'vertraagd': 'verzonden'}.get(status)


def zet_stap(o: dict, stap: str | None, opnieuw: bool = False) -> None:
    """Leverstand van een bestelling alleen vooruit (opnieuw=True bij een ander pakket)."""
    if stap and (opnieuw or STAP.get(stap, 0) > STAP.get(o.get('stage') or 'besteld', 0)):
        o['stage'] = stap
        o['stageAt'] = datetime.now().isoformat(timespec='minutes')


def _ordernaam(o: dict) -> str:
    return f"{o.get('qty')}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}"


def _product_van(ln: dict, producten: list, zending: bool) -> tuple:
    """(product, zeker): op artikelnummer/type (zeker), anders op naam (>= 0,75; niet bij een verzendmail)."""
    naam = f"{ln.get('brand') or ''} {ln.get('name') or ''}"
    sku = re.sub(r'\s', '', str(ln.get('sku') or '')).lower()
    mdl = re.sub(r'\s', '', str(ln.get('model') or '')).lower()
    if sku or mdl:
        p = next((x for x in producten if (sku and sku in (re.sub(r'\s', '', x.get('sku') or '').lower(), re.sub(r'\s', '', x.get('model') or '').lower()))
                  or (mdl and mdl == re.sub(r'\s', '', x.get('model') or '').lower())), None)
        if p:
            return p, True
    kand = sorted(((_lijkt(naam, f"{x.get('brand') or ''} {x.get('name') or ''}"), x) for x in producten), key=lambda t: -t[0])
    if kand and kand[0][0] >= 0.75 and not zending:   # verzendmail: geen gok op naam; bij Binnen wordt het product gekozen
        return kand[0][1], False
    return None, False


def _kandidaat(ln: dict, p: dict | None, o: dict, doc: dict, refs: list, code: str, zending: bool) -> tuple | None:
    """Hoe goed past bestelling o bij regel ln: (score, gelijkenis van de naam, ankers) of None. Score >= 3 = genoeg om voor te stellen.
    Ankers (v2.160) = harde nummers die document en bestelling verbinden: 'order' (ordernummer/documentnummer van de leverancier),
    'po' (ons inkoopordernummer), 'tt' (track & trace), 'ticket' (ons ticketnummer op het document)."""
    from .h_rmm import zelfde_naam
    if o.get('status') not in ('open', 'besteld', 'binnen'):
        return None
    soort = doc.get('kind')
    overzicht = soort == 'orderoverzicht'
    naam = f"{ln.get('brand') or ''} {ln.get('name') or ''}"
    sim = _lijkt(naam, f"{o.get('brand') or ''} {o.get('name') or ''}")
    ander_product = bool(p and o.get('productId') and int(o['productId']) != int(p['id']))
    s = 0
    if p and o.get('productId') and int(o['productId']) == int(p['id']):
        s += 3
    elif sim >= 0.6:
        s += 2
    if s == 0:
        return None
    ref_ok = any(_zelfde_ref(r, x) for r in refs if r for x in order_refs(o))
    po_ok = bool(o.get('poNumber')) and any(_zelfde_ref(t, o['poNumber']) for t in doc.get('ourRefs') or [])
    tk_ok = bool(o.get('ticketNumber')) and str(o['ticketNumber']).upper() in (doc.get('ticketRefs') or [])
    # andere orderreferentie dan waar deze bestelling al bij hoort = een andere bestelling (bijv. hetzelfde product nog eens besteld)
    if doc.get('orderRef') and o.get('orderRefs') and not (ref_ok or po_ok):
        return None
    # deellevering: deze regel is al met een andere levering (ander leveringsnummer) verzonden; de rest staat op een eigen regel
    if soort == 'pakbon' and doc.get('shipRef') and o.get('shipRef') and _ref(o['shipRef']) != _ref(doc['shipRef']):
        return None
    if overzicht and (o.get('shipRef') or o.get('status') == 'binnen'):
        return None   # orderoverzicht = wat nog moet komen: niet wat al verzonden of binnen is
    code_ok = bool(code) and code in (o.get('codes') or [])
    if o.get('status') == 'binnen' and not (ref_ok or code_ok or po_ok):
        return None   # al binnen: alleen bij zekerheid (zelfde order of zending), bijv. de factuur die na de levering komt
    if soort in ('orderbevestiging', 'orderoverzicht', 'pakbon') and not o.get('shipRef') and STAP.get(o.get('stage') or 'besteld', 0) < STAP['verzonden']:
        s += 1   # bevestiging/overzicht/nieuwe pakbon hoort bij wat nog niet verzonden is (bij een deellevering: de rest)
    if ref_ok:
        s += 3
    if po_ok:
        s += 3
    if code_ok:
        s += 4
    if tk_ok:
        s += 3
    if doc.get('supplierId') and o.get('supplierId') == doc['supplierId']:
        s += 1
    elif zending and doc.get('supplier') and o.get('supplier') and zelfde_naam(o['supplier'], doc['supplier']):
        s += 1
    if int(o.get('qty') or 0) == ln['qty']:
        s += 1
    if ander_product:   # v2.118.1: ander product op de bestelling (bijv. EliteBook 840 vs 860): nooit zeker, hooguit 'hoort het daarbij?'
        s = min(s, 2)
    ankers = []
    if ref_ok:
        ankers.append('po' if o.get('poNumber') and any(_zelfde_ref(r, o['poNumber']) for r in refs if r) else 'order')
    if po_ok and 'po' not in ankers:
        ankers.append('po')
    if code_ok:
        ankers.append('tt')
    if tk_ok:
        ankers.append('ticket')
    return s, sim, ankers


def koppel(doc: dict, producten: list, orders: list, leveranciers: list, zending: bool = False) -> dict:
    """Leverancier, product en bestelling per regel voorstellen, en wat onzeker is markeren. Zet doc['status'] op 'auto' als
    alles zeker is (zekerheid HOOG), anders 'controle'.
    v2.160: elke regel krijgt `conf` (hoog / midden / laag) en `anchor` (lijst ankers); het document `confidence` {level, anchor, why}
    en `confirmable` (midden zonder twijfelpunten: voorstel in een klik te bevestigen). Hoog = hard anker (ordernummer, PO, track &
    trace of ticketnummer) en het product klopt. Midden = product klopt zonder anker, of een nieuwe bestelling (stond niet op de
    bestellijst). Laag = alleen op naam, of er is iets te controleren (redenen).
    v2.118.1 (meerdere producten in één document): bestellingen worden over ALLE regels tegelijk verdeeld (beste paren eerst, niet
    de eerste regel die toevallig lijkt); een regel met meer stuks dan één bestelling (bijv. 3 Yealinks op de pakbon, 3 bestellingen
    van 1 voor drie tickets) wordt over die bestellingen verdeeld (deelregels, `splitOf`); wat overblijft is 'meer geleverd dan
    besteld' (te controleren, nooit stil). Een bestelling met een ander product is nooit zeker."""
    from .h_rmm import zelfde_naam
    lev = next((x for x in leveranciers if x['name'] and doc.get('supplier') and zelfde_naam(x['name'], doc['supplier'])), None)
    doc['supplierId'] = (lev or {}).get('id')
    doc['supplierMatch'] = (lev or {}).get('name') or ''
    refs = [doc.get('orderRef'), doc.get('number'), doc.get('shipRef'), *(doc.get('refs') or [])]
    code = _code((doc.get('delivery') or {}).get('code'))
    soort = doc.get('kind')
    zending = zending or soort == 'orderoverzicht'   # alleen wat nog geleverd moet worden; nooit producten aanmaken (zoals een verzendmail)
    alles_zeker = (bool(lev) or zending) and bool(doc['lines'])   # verzendmail: leverancier niet nodig (geen prijzen, geen inkooporder)

    # 1. per regel: product en alle bestellingen die passen
    info = []
    for ln in doc['lines']:
        p, p_zeker = _product_van(ln, producten, zending)
        kand = []
        for o in orders:
            k = _kandidaat(ln, p, o, doc, refs, code, zending)
            if k:
                kand.append((k[0], k[1], o, k[2]))
        info.append((ln, p, p_zeker, kand))

    # 2. verdelen over alle regels tegelijk: eerst regels die in deze levering zitten, dan hoogste score, dan best lijkende naam,
    #    bij gelijke stand de oudste bestelling (stabiel sorteren)
    paren = [(not ln.get('notInShipment'), s, sim, li, o) for li, (ln, _, _, kand) in enumerate(info) for s, sim, o, _a in kand if s >= 3]
    paren.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    gebruikt: set = set()
    toegewezen: dict = {li: [] for li in range(len(info))}
    over = {li: int(info[li][0]['qty'] or 0) for li in range(len(info))}
    for _, s, sim, li, o in paren:
        if o['id'] in gebruikt:
            continue
        ln, p = info[li][0], info[li][1]
        if toegewezen[li]:
            # nog een bestelling bij dezelfde regel alleen als er stuks over zijn én het zeker hetzelfde product is
            if over[li] <= 0 or ln.get('notInShipment'):
                continue
            if not ((p and o.get('productId') and int(o['productId']) == int(p['id'])) or sim >= 0.9):
                continue
        toegewezen[li].append(o)
        gebruikt.add(o['id'])
        over[li] -= int(o.get('qty') or 0)

    # bestellingen van dezelfde order die nog open staan en bij geen regel horen (vervangen product, of nog niet geleverd)
    zelfde_order = [o for o in orders if o['id'] not in gebruikt and o.get('status') in ('open', 'besteld')
                    and any(_zelfde_ref(r, x) for r in refs if r for x in order_refs(o))] if any(_ref(r) for r in refs) else []

    # 3. per regel de uitkomst (een regel over meerdere bestellingen wordt in deelregels gesplitst)
    volgende = max([int(ln['i']) for ln in doc['lines']] + [-1]) + 1
    uit = []
    for li, (ln, p, p_zeker, kand) in enumerate(info):
        eigen = toegewezen[li]
        bijna = None
        if not eigen:
            vrij = [(s, sim, o) for s, sim, o, _a in kand if o['id'] not in gebruikt]
            bijna = max(vrij, key=lambda t: (t[0], t[1]))[2] if vrij else None
        ln['productId'] = (p or {}).get('id')
        ln['productName'] = f"{(p or {}).get('brand') or ''} {(p or {}).get('name') or ''}".strip()
        q = int(ln['qty'] or 0)
        if ln.get('notInShipment'):
            # v2.116.19: op de pakbon maar niet in deze levering. Staat hij al op de bestellijst, dan niets; anders als 'nog te leveren'
            ln.update(action='overslaan' if eigen else 'nalevering', orderId=None, orderText='', orderDone=False)
            ln['reasons'] = [f"lijkt op bestelling '{_ordernaam(bijna)}': hoort het daarbij?"] if bijna else []
            ln['conf'] = 'laag' if ln['reasons'] else 'hoog' if eigen else 'midden'
            ln['anchor'] = []
            alles_zeker = alles_zeker and not ln['reasons']
            uit.append(ln)
            continue
        if len(eigen) <= 1 and (not eigen or q <= int(eigen[0].get('qty') or 0) or q <= 0):
            delen = [(ln, eigen[0] if eigen else None, False)]
        else:   # verdelen: elke bestelling haar deel, de rest = meer dan besteld
            delen, rest = [], q
            for o in eigen:
                n = min(int(o.get('qty') or 0), rest)
                if n <= 0:
                    break
                delen.append(({**ln, 'qty': n}, o, False))
                rest -= n
            if rest > 0:
                delen.append(({**ln, 'qty': rest}, None, True))
            if len(delen) > 1:
                for n, (x, _, _) in enumerate(delen):
                    x.pop('left', None) if n < len(delen) - 1 else None   # 'nog te leveren' hoort bij het laatste deel
                    x.pop('ordered', None)
                    x['splitOf'] = ln.get('splitOf', ln['i'])
                    x['i'] = ln['i'] if n == 0 else volgende + n - 1
                volgende += len(delen) - 1
            else:
                delen = [(ln, delen[0][1] if delen else None, delen[0][2] if delen else False)]
        for x, best, extra in delen:
            x['orderId'] = (best or {}).get('id')
            x['orderText'] = f"{_ordernaam(best)} ({best.get('status')})" if best else ''
            x['orderDone'] = bool(best and best.get('status') == 'binnen')
            x['action'] = 'order' if best else ('nieuw' if x['qty'] > 0 else 'overslaan')
            if extra:
                x['extra'] = True
            elif best:   # eerder 'meer dan besteld', inmiddels staat er een bestelling voor
                x.pop('extra', None)
            redenen = []
            if not x.get('sure'):
                redenen.append(x.get('doubt') or 'de AI twijfelt')
            if x['qty'] <= 0:
                redenen.append('aantal onbekend')
            if not (x.get('name') or '').strip():
                redenen.append('geen productnaam')
            if x.get('extra'):
                redenen.append(f"{x['qty']} meer dan op de bestellijst staat: echt extra geleverd (nieuwe bestelling) of overslaan?")
            if bijna and not best:
                redenen.append(f"lijkt op bestelling '{_ordernaam(bijna)}': hoort het daarbij?")
            elif not best and not x.get('extra') and zelfde_order and soort != 'orderoverzicht':
                redenen.append(f"staat niet op deze order; nog open van dezelfde order: {', '.join(_ordernaam(o) for o in zelfde_order[:3])}. "
                               'Vervangen door de leverancier (kies die bestelling) of echt extra?')
            if zending:
                pass   # nieuw = bestelling zonder product; prijzen en product bij Binnen (zoals Iets laten bestellen)
            elif not best and not p:
                redenen.append('nieuw product: controleer de gegevens en vul de verkoopprijs in')
            elif not best and not p_zeker:
                redenen.append(f"product op naam gevonden ({x['productName']}): klopt dat?")
            if x.get('cost') is None and not best and not zending:
                redenen.append('inkoopprijs onbekend')
            x['reasons'] = redenen
            if redenen:
                alles_zeker = False
            ank, sim_b = next(((a, sm) for _s, sm, o2, a in kand if best and o2['id'] == best['id']), ([], 0.0))
            prod_ok = bool(best) and ((p is not None and best.get('productId') and int(best['productId']) == int(p['id'])) or sim_b >= 0.9)
            x['anchor'] = ank
            if redenen:
                x['conf'] = 'laag'
            elif best:
                x['conf'] = 'hoog' if ank and prod_ok else 'midden' if (ank or prod_ok) else 'laag'
            else:
                x['conf'] = 'midden'   # nieuwe bestelling (stond niet op de bestellijst): altijd even laten bevestigen
            if not p and x.get('cost') is not None:
                x['price'] = round(x['cost'] * 1.25, 2)   # voorstel verkoopprijs (25% marge), te wijzigen bij controleren
            uit.append(x)
    doc['lines'] = uit
    if not lev and not zending:
        doc['supplierReason'] = f"leverancier '{doc.get('supplier') or '?'}' niet gevonden in Autotask: kies of maak hem aan"

    # 4. volledig? (v2.118.1) het document noemt meer regels/stuks dan uitgelezen, of regels zonder naam: altijd nalopen
    origineel = {ln.get('splitOf', ln['i']) for ln in uit}
    waarom = []
    if int(doc.get('expectedLines') or 0) > len(origineel):
        waarom.append(f"Op het document staan {doc['expectedLines']} productregels, er zijn er {len(origineel)} uitgelezen")
    stuks = sum(int(ln['qty'] or 0) for ln in uit if not ln.get('notInShipment'))
    if int(doc.get('expectedQty') or 0) and int(doc['expectedQty']) != stuks:
        waarom.append(f"het document noemt {doc['expectedQty']} stuks in totaal, de regels samen {stuks}")
    if int(doc.get('droppedLines') or 0):
        waarom.append(f"{doc['droppedLines']} regel(s) zonder productnaam of artikelnummer")
    doc['countReason'] = ('; '.join(waarom) + ': open de bijlage en vul aan wat mist.') if waarom else ''
    if waarom:
        alles_zeker = False
    niveau = min((ln.get('conf') or 'laag' for ln in uit), key=lambda n: ZEKER[n], default='laag')
    if doc.get('countReason') or doc.get('supplierReason'):
        niveau = 'laag'
    doc['confidence'] = {'level': niveau, 'anchor': sorted({a for ln in uit for a in ln.get('anchor') or []}), 'why': _waarom(uit, niveau, doc)}
    doc['confirmable'] = alles_zeker and niveau == 'midden'

    # 5. wat van dezelfde order nog op de bestellijst staat en niet in deze levering zit (alleen ter info: niets vergeten)
    doc['notInDoc'] = []
    if soort in ('pakbon', 'zending') and any(_ref(r) for r in refs):
        doc['notInDoc'] = [_ordernaam(o) for o in orders if o['id'] not in gebruikt and o.get('status') == 'besteld'
                           and any(_zelfde_ref(r, x) for r in refs if r for x in order_refs(o))][:10]
    doc['status'] = 'auto' if alles_zeker and niveau == 'hoog' else 'controle'
    return doc


def _waarom(regels: list, niveau: str, doc: dict) -> str:
    """Waarom deze zekerheid, in gewone taal (voor de lijst en het controlevenster)."""
    if niveau == 'hoog':
        a = sorted({a for ln in regels for a in ln.get('anchor') or []})
        return 'Zeker: ' + ', '.join(ANKER_NL.get(x, x) for x in a) + ' en product kloppen.' if a else 'Zeker.'
    if doc.get('supplierReason') or doc.get('countReason'):
        return doc.get('supplierReason') or doc.get('countReason')
    twijfel = [ln for ln in regels if ln.get('reasons')]
    if twijfel:
        return f"Twijfel bij {len(twijfel)} regel(s): loop ze na."
    naam = [ln for ln in regels if ln.get('action') == 'order' and ln.get('conf') == 'laag']
    if naam:
        return f"{len(naam)} regel(s) alleen op productnaam gekoppeld: geen ordernummer, inkoopordernummer, track & trace of ticketnummer gevonden."
    delen = []
    nieuw = [ln for ln in regels if ln.get('action') in ('nieuw', 'nalevering')]
    if nieuw:
        delen.append(f"{len(nieuw)} regel(s) staan nog niet op de bestellijst: wordt een nieuwe bestelling")
    zonder = [ln for ln in regels if ln.get('action') == 'order' and not ln.get('anchor')]
    if zonder:
        delen.append(f"{len(zonder)} regel(s) gekoppeld op product, zonder ordernummer, inkoopordernummer, track & trace of ticketnummer")
    return ('; '.join(delen) + '. Klopt het voorstel? Bevestig het.') if delen else 'Controleer het voorstel.'


def _orders() -> list:
    from .h_voorraad import GESTOPT, _stand
    return [o for o in _stand(True)['orders'] if o.get('status') not in GESTOPT]   # geannuleerd, retour of beschadigd: daar hoort geen document meer bij


def koppel_doc(at, doc: dict) -> dict:
    from . import h_inventaris as INV
    from .h_voorraad import producten
    try:
        lev = INV.leveranciers(at)
    except ApiFout:
        lev = []
    return koppel(doc, producten(at), _orders(), lev, doc.get('kind') == 'zending')


def koppel_zending(at, doc: dict) -> dict:
    """Verzendmail zonder pakbon/factuur.
    1. Zelfde track & trace als een eerder bericht: alleen de levering bijwerken (nooit dubbele bestellingen).
    2. Producten in de mail: zoals een pakbon (bestaande bestelling koppelen, anders nieuwe bestelling 'besteld' zonder product;
       product en prijzen bij Binnen). Alles zeker = automatisch.
    3. Geen producten: bestellingen op orderreferentie (zeker), anders voorstel op afzender (te controleren)."""
    from .h_rmm import zelfde_naam
    d = doc['delivery']
    code = _code(d.get('code'))
    nu = datetime.now().isoformat(timespec='minutes')
    alle = _orders()
    if code:
        # 1a. bestellingen die deze code al kennen (ook als ze al binnen zijn): alleen de status bijwerken
        ids = {o['id'] for o in alle if code in (o.get('codes') or []) or _code((o.get('delivery') or {}).get('code')) == code}
        # 1b. eerder verwerkte berichten met deze code (niet wat bij een deellevering nog moet komen: `backorder`)
        docs = _lees(True)['docs']
        ids |= {i for x in docs if x.get('status') == 'verwerkt' and _code((x.get('delivery') or {}).get('code')) == code
                for i in (x.get('orderIds') or []) if i not in (x.get('backorder') or [])}
        ids &= {o['id'] for o in alle}
        if ids:
            _zet_levering(ids, d, doc['id'], doc.setdefault('prevDelivery', {}))
            doc.update(orderIds=sorted(ids), lines=[], status='verwerkt', processedAt=nu, processedBy='Automatisch', statusUpdate=True,
                       confidence={'level': 'hoog', 'anchor': ['tt'], 'why': 'Bekende track & trace: alleen de leverstatus bijgewerkt.'},
                       note=f"Statusupdate van een bekende zending ({d.get('carrier') or 'vervoerder'} {code}).")
            return doc
    # 2. orderreferentie of leveringsnummer (bijv. Sendcloud noemt het leveringsnummer van de pakbon 'ordernummer') = zeker;
    #    past het ordernummer bij een deellevering (een deel al verzonden, de rest nog niet) of alleen ons ticketnummer: voorstel
    voorstel = None
    if not doc['lines']:
        ids, via = _op_ref(alle, doc)
        if ids and via in ('levering', 'order', 'po'):
            _zet_levering(ids, d, doc['id'], doc.setdefault('prevDelivery', {}))
            doc.update(orderIds=sorted(ids), status='verwerkt', processedAt=nu, processedBy='Automatisch',
                       confidence={'level': 'hoog', 'anchor': [via], 'why': f"Zeker: {ANKER_NL.get(via, via)} in de mail."},
                       note=f"Hoort bij bestelling {', '.join(doc.get('refs') or [doc.get('orderRef') or ''])}.".replace(' .', '.'))
            return doc   # _afronden -> herkoppel lost daarna een eerder bericht met dezelfde code op dat nog te controleren stond
        if ids:
            voorstel = (ids, via)
    if code:
        # 1c. een eerder bericht over deze zending staat nog te controleren: dat bericht bijwerken, geen tweede om na te lopen
        docs = _lees(True)['docs']
        open_ = next((x for x in reversed(docs) if x.get('status') == 'controle' and x['id'] != doc['id'] and _code((x.get('delivery') or {}).get('code')) == code), None)
        if open_:
            open_['delivery'] = _combineer(open_.get('delivery'), d)
            if doc['lines'] and not open_.get('lines'):   # nu wel met producten: opnieuw koppelen
                open_ = koppel_doc(at, {**open_, 'lines': doc['lines'], 'kind': open_.get('kind') or 'zending'})
                if open_['status'] == 'auto':
                    _afronden(at, open_)
                else:
                    _bewaar_doc(open_)
            else:
                _bewaar_doc(open_)
            doc.update(status='dubbel', mergedInto=open_['id'], lines=[], statusUpdate=True,
                       note=f"Zelfde zending als een bericht dat nog te controleren staat; de status is daar bijgewerkt ({d.get('carrier') or ''} {code}).".replace('  ', ' '))
            return doc
    if doc['lines']:
        return koppel_doc(at, doc)
    if voorstel:
        ids, via = voorstel
        doc.update(orderIds=sorted(ids), confirmable=True, confidence={
            'level': 'midden', 'anchor': ['ticket' if via == 'ticket' else 'order'],
            'why': ('Ons ticketnummer staat in de mail: voorstel = de bestellingen van dat ticket die nog onderweg zijn. Klopt het? Bevestig het.'
                    if via == 'ticket' else 'Het ordernummer past bij een deellevering: een deel is al verzonden. Voorstel = wat nog moest komen. Klopt het? Bevestig het.')})
        return doc
    ids = set()
    namen = [x for x in (doc.get('supplier'), doc.get('fromName')) if x and not _is_vervoerder(x)]
    if namen:   # voorstel (te controleren): openstaande bestellingen van die afzender
        van = [o for o in alle if o.get('status') == 'besteld' and o.get('supplier') and any(zelfde_naam(o['supplier'], n) for n in namen)]
        ids = {o['id'] for o in van} if len(van) <= 3 else set()
        # v2.121.11: precies één openstaande bestelling (één inkooporder) bij deze leverancier, besteld vóór de mail en nog zonder
        # ander pakket: dan is het zeker genoeg om alleen de leverstatus automatisch bij te werken (voorraad verandert niet).
        if van and len({o.get('poId') or o.get('poNumber') or o.get('supplierRef') or o['id'] for o in van}) == 1:
            ander = any(_code((o.get('delivery') or {}).get('code')) not in ('', code) for o in van)
            ontv = str(doc.get('received') or '')
            voor_mail = all(str(o.get('orderedAt') or '')[:16] <= ontv[:16] or not ontv for o in van)
            if not ander and voor_mail:   # keuze Justdata (v2.160): zo blijft het automatisch, zichtbaar als 'automatisch via mail'
                ids = {o['id'] for o in van}
                _zet_levering(ids, d, doc['id'], doc.setdefault('prevDelivery', {}))
                doc.update(orderIds=sorted(ids), status='verwerkt', processedAt=nu, processedBy='Automatisch', statusUpdate=True, statusOnly=True,
                           confidence={'level': 'midden', 'anchor': ['po1'], 'why': 'Geen nummer in de mail; enige openstaande inkooporder bij deze leverancier: alleen de leverstatus bijgewerkt.'},
                           note=f"Enige openstaande bestelling bij {van[0]['supplier']}: leverstatus automatisch bijgewerkt"
                                f"{f' ({code})' if code else ''}.")
                return doc
    doc['orderIds'] = sorted(ids)
    doc['confidence'] = {'level': 'laag', 'anchor': [], 'why': 'Geen ordernummer, track & trace of ticketnummer in de mail: '
                         + ('voorstel op afzender, kies de bestelling(en).' if ids else 'kies de bestelling(en) waar deze zending bij hoort.')}
    return doc


def _verzonden(o: dict) -> bool:
    return (o.get('status') == 'binnen' or bool(o.get('shipRef')) or STAP.get(o.get('stage') or 'besteld', 0) >= STAP['verzonden']
            or bool(_code((o.get('delivery') or {}).get('code'))))


def _op_ref(alle: list, doc: dict) -> tuple[set, str]:
    """Bestellingen (besteld of binnen) die een van de nummers van het bericht kennen, en waarop: (ids, 'levering' | 'order' |
    'po' | 'deels' | 'ticket' | ''). Bij een leveringsnummer alleen de regels van DIE levering. Bij een ordernummer waarvan een deel
    al verzonden is en de rest niet (deellevering): 'deels' met alleen wat nog moest komen (voorstel, niet automatisch). Alleen ons
    ticketnummer: 'ticket' met de bestellingen van dat ticket die nog niet verzonden zijn (voorstel)."""
    refs = [x for x in (doc.get('orderRef'), *(doc.get('refs') or []), *(doc.get('ourRefs') or [])) if _ref(x)]
    kand = [o for o in alle if o.get('status') in ('besteld', 'binnen')]
    if refs:
        via_levering = {o['id'] for o in kand if o.get('shipRef') and any(_zelfde_ref(r, o['shipRef']) for r in refs)}
        if via_levering:
            return via_levering, 'levering'
        oo = [o for o in kand if any(_zelfde_ref(r, x) for r in refs for x in order_refs(o))]
        if oo:
            via = 'po' if all(o.get('poNumber') and any(_zelfde_ref(r, o['poNumber']) for r in refs) for o in oo) else 'order'
            weg = {o['id'] for o in oo if _verzonden(o)}
            nog = {o['id'] for o in oo} - weg
            if weg and nog:
                return nog, 'deels'
            return {o['id'] for o in oo}, via
    tk = set(doc.get('ticketRefs') or [])
    if tk:
        oo = {o['id'] for o in kand if o.get('status') == 'besteld' and str(o.get('ticketNumber') or '').upper() in tk and not _verzonden(o)}
        if oo:
            return oo, 'ticket'
    return set(), ''


def _zet_levering(ids, d: dict, docid: str, vorige: dict | None = None) -> int:
    """Levering bij bestellingen zetten: samengevoegd met wat er al stond (verste status wint, nooit terug), code onthouden
    (`codes`, voor latere berichten van de vervoerder) en de leverstand bijwerken. vorige (v2.160): hierin komt per bestelling de
    stand van vóór dit bericht (voor Ongedaan maken). Elke zending komt een keer als notitie op het ticket of project."""
    from .h_voorraad import _bewaar, _lock, _stand, hist
    n = 0
    code = _code(d.get('code'))
    melden = []
    with _lock:
        st = _stand(True)
        for o in st['orders']:
            if o['id'] not in ids:
                continue
            oud = o.get('delivery')
            if vorige is not None and o['id'] not in vorige:
                vorige[o['id']] = {k: o.get(k) for k in ('delivery', 'codes', 'stage', 'stageAt')}
            ander_pakket = bool(code and oud and _code(oud.get('code')) and _code(oud.get('code')) != code and str(d.get('at') or '') >= str(oud.get('at') or ''))
            nieuw = _combineer(oud, {**d, 'docId': docid})
            if code and code not in (o.get('codes') or []):
                o['codes'] = (o.get('codes') or []) + [code]
            if nieuw != oud:
                o['delivery'] = nieuw
                n += 1
                hist(o, 'levering', _lev_tekst(nieuw), 'handmatig' if docid == 'handmatig' else '', '' if docid == 'handmatig' else docid)
            if o.get('status') != 'binnen':
                zet_stap(o, _stap_van(o['delivery'].get('status')), ander_pakket)
                sleutel = 'onderweg:' + (code or docid)
                if (o.get('ticketId') or o.get('projectId')) and (code or nieuw.get('carrier')) and sleutel not in (o.get('notified') or []):
                    o['notified'] = ((o.get('notified') or []) + [sleutel])[-10:]
                    melden.append({'ticketId': o.get('ticketId'), 'projectId': o.get('projectId'), 'taskId': o.get('taskId'),
                                   'product': _ordernaam(o), 'delivery': nieuw})
        _bewaar(st)
    if melden:
        _notities(melden)
    return n


def _lev_tekst(d: dict) -> str:
    st = {'aangemeld': 'aangemeld', 'onderweg': 'onderweg', 'vertraagd': 'vertraagd', 'vandaag': 'wordt vandaag bezorgd', 'afhaalpunt': 'ligt bij het afhaalpunt',
          'bezorgd': 'bezorgd'}.get(d.get('status'), '')
    return ' '.join(x for x in [d.get('carrier') or '', d.get('code') or '', st, f"verwacht {d['date']}" if d.get('date') and d.get('status') != 'bezorgd' else ''] if x)[:200]


def _doel(m: dict) -> tuple:
    return ('ticket', int(m['ticketId'])) if m.get('ticketId') else ('taak', int(m['taskId'])) if m.get('taskId') else ('project', int(m['projectId']))


def _plaats(notities: list) -> None:
    """[(doel, titel, tekst)] als interne notitie plaatsen, op de achtergrond (een fout houdt niets tegen; staat in het logboek)."""
    from .clients import achtergrond_fn

    def run():
        from .h_inlog import _post
        from .h_projecten import _post_notitie
        try:
            at = _at()
        except Exception as e:  # noqa: BLE001
            log.info('Pakbon: notitie niet gezet (geen Autotask): %s', str(e)[:160])
            return
        for (soort, nr), titel, tekst in notities:
            try:
                if soort == 'project':
                    _post_notitie(at, nr, titel[:250], tekst)
                else:
                    _post(at, {'id': nr, **({'soort': 'taak'} if soort == 'taak' else {})}, titel[:250], tekst)
            except Exception as e:  # noqa: BLE001
                log.info('Pakbon: notitie op %s %s lukte niet: %s', soort, nr, str(e)[:160])
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='pakbon-notitie').start()


def _notities(melden: list) -> None:
    """Een interne notitie per zending op het ticket, de projecttaak of het project."""
    per: dict = {}
    for m in melden:
        per.setdefault(_doel(m), []).append(m)
    uit = []
    for doel, lijst in per.items():
        lev = lijst[0]['delivery']
        uit.append((doel, 'Onderweg: ' + ', '.join(m['product'] for m in lijst), '\n'.join([
            f"Onderweg: {', '.join(m['product'] for m in lijst)}.",
            f"Vervoerder: {lev.get('carrier') or 'onbekend'}" + (f", track & trace {lev['code']}" if lev.get('code') else '') + '.',
            *([f"Verwacht: {lev['date']}" + (f" ({lev['window']})" if lev.get('window') else '') + '.'] if lev.get('date') else []),
            *([f"Volgen: {lev['url']}"] if lev.get('url') else []),
            '(Automatisch uit het pakbonnenpostvak.)'])))
    _plaats(uit)


def notitie_binnen(o: dict, aantal: int, product: str, wie: str, waar: str) -> None:
    """v2.160: 'Binnen' als interne notitie op het ticket of project waarvoor het besteld was."""
    if not (o.get('ticketId') or o.get('projectId')):
        return
    wat = f"{aantal}x {product or o.get('name') or 'product'}"
    _plaats([(_doel(o), f"Binnen: {wat}", f"Binnen: {wat}, {waar}.\nGemeld door {wie or 'een collega'}.")])


# ---------------------------------------------------------------- verwerken
def _regels_controleren(regels: list, soort: str | None, orders: list) -> None:
    """v2.118.1: elke bestelling hoort bij hooguit één regel, en een regel heeft nooit meer stuks dan de bestelling (de rest moet zichtbaar
    een eigen regel zijn: nieuwe bestelling of overslaan), anders verdwijnt er iets of telt het dubbel. Wijzigt niets."""
    from .h_voorraad import GESTOPT
    if not any(r.get('action') == 'nalevering' or (r.get('action') != 'overslaan' and int(r.get('qty') or 0) > 0) for r in regels):
        raise ApiFout('Er is niets te verwerken (alle regels overgeslagen of zonder aantal).')
    alle_orders = {o['id']: o for o in orders}
    gezien: dict = {}
    for r in regels:
        if r.get('action') != 'order' or int(r.get('qty') or 0) <= 0:
            continue
        nr = int(r.get('i', 0)) + 1
        if r.get('orderId') in gezien:
            raise ApiFout(f"Regel {gezien[r['orderId']]} en regel {nr} staan bij dezelfde bestelling. Kies voor één van beide een andere bestelling of Nieuwe bestelling.")
        gezien[r.get('orderId')] = nr
        o = alle_orders.get(r.get('orderId'))
        if not o:
            raise ApiFout(f"Regel {nr}: de gekozen bestelling staat niet meer op de bestellijst. Open het document opnieuw.")
        if o.get('status') in GESTOPT:
            raise ApiFout(f"Regel {nr}: de gekozen bestelling is {o['status']}. Kies een andere bestelling, Nieuwe bestelling of Overslaan.")
        if soort in ('pakbon', 'factuur', 'zending') and int(r.get('qty') or 0) > int(o.get('qty') or 0):
            raise ApiFout(f"Regel {nr}: {r.get('qty')} stuks, maar de bestelling is {o.get('qty')} stuks. Splits de regel (knop 'Rest apart') "
                          'en kies voor de rest een andere bestelling, Nieuwe bestelling of Overslaan.')


def verwerk(at, doc: dict, regels: list, nieuwe_lev: dict | None, wie: str) -> dict:
    """Regels als 'besteld' op de bestellijst, met inkooporder in Autotask. regels: [{i, action, orderId, productId, brand, name, model,
    sku, qty, cost, price}]."""
    from . import h_autotask as A
    from . import h_inventaris as INV
    from .h_voorraad import _bewaar, _lock, _stand, hist, nieuw_product, producten
    from .h_bestelproces import euro, meld_afwijkingen, nieuwe_afwijking, prijs_wijkt
    _regels_controleren(regels, doc.get('kind'), _stand(True)['orders'])   # vóór een leverancier of product in Autotask komt
    lev_id, lev_naam = doc.get('supplierId'), doc.get('supplierMatch') or doc.get('supplier') or ''
    if nieuwe_lev and str(nieuwe_lev.get('name') or '').strip():
        ik = A.ik_namens(at)   # noqa: SLF001
        lev = INV.leverancier_nieuw(at, nieuwe_lev['name'], nieuwe_lev.get('phone') or '', ik)
        lev_id, lev_naam = lev['id'], lev['name']
    elif lev_id:
        lev_naam = next((x['name'] for x in INV.leveranciers(at) if x['id'] == lev_id), lev_naam)
    nu = datetime.now().isoformat(timespec='minutes')
    ref = doc.get('orderRef') or doc.get('number') or ''
    soort = doc.get('kind')
    zonder_product = soort in ('zending', 'orderoverzicht')   # geen product aanmaken: product en prijzen bij Binnen
    bron = {ln['i']: ln for ln in doc.get('lines') or []}
    plan, fouten = [], []
    for r in regels:
        r = {**{k: v for k, v in bron.get(r.get('i'), {}).items() if k in ('left', 'ordered', 'expected', 'notInShipment')}, **r}
        rest = int(r.get('left') or 0) if soort == 'pakbon' else 0
        if r.get('action') == 'nalevering':   # niet in deze levering: alleen een regel 'nog te leveren'
            if rest <= 0 and not r.get('ordered'):
                continue
            plan.append({**r, 'qty': 0, 'rest': rest or int(r.get('ordered') or 0), 'productId': int(r['productId']) if r.get('productId') else None})
            continue
        if r.get('action') == 'overslaan' or int(r.get('qty') or 0) <= 0:
            continue
        pid = int(r['productId']) if r.get('productId') else None
        if not pid and r.get('action') == 'nieuw':   # bestaat het product inmiddels (bijv. net aangemaakt vanuit een ander bericht)? dan dat
            pid = _bestaand_product(producten(at, True), r)
        if not pid and r.get('action') == 'nieuw' and not zonder_product:
            try:
                pid = nieuw_product(at, {'brand': r.get('brand'), 'name': r.get('name'), 'model': r.get('model'), 'sku': r.get('sku'),
                                         'cost': r.get('cost'), 'price': r.get('price') if r.get('price') not in (None, '') else r.get('cost')})
            except ApiFout as e:
                fouten.append(f"{r.get('name')}: product niet aangemaakt ({str(e)[:120]})")
        plan.append({**r, 'productId': pid, 'rest': rest})
    if not plan:
        raise ApiFout('Er is niets te verwerken (alle regels overgeslagen of zonder aantal).')
    gemaakt, gekoppeld, po_regels, nog_te_leveren, afwijkingen = [], [], [], set(), []
    stap = ('bevestigd' if soort in ('orderbevestiging', 'orderoverzicht') else 'verzonden' if soort == 'pakbon' and doc.get('source') == 'mail' else None)
    doc_refs = [x for x in (doc.get('number'), doc.get('shipRef')) if _ref(x)]
    naam_doc = f"{SOORT_NL.get(soort, soort)} {doc.get('number') or doc.get('orderRef') or ''}".strip()
    VELDEN = ('brand', 'name', 'status', 'orderedAt', 'orderedBy', 'supplier', 'supplierId', 'cost', 'supplierRef', 'productId', 'orderRefs', 'stage', 'stageAt', 'qty',
              'shipRef', 'docRefs', 'kenmerk', 'expected', 'approval')

    def kenmerken(o: dict) -> None:   # nummers en kenmerk van dit document bij de bestelling
        if doc.get('orderRef'):
            o['orderRefs'] = sorted(set(o.get('orderRefs') or []) | {doc['orderRef']})
        if doc_refs:
            o['docRefs'] = sorted(set(o.get('docRefs') or []) | set(doc_refs))[-12:]
        if doc.get('kenmerk') and not o.get('kenmerk'):
            o['kenmerk'] = doc['kenmerk']

    def rest_regel(basis: dict, aantal: int, r: dict) -> dict:
        """Wat nog geleverd moet worden als eigen regel op de bestellijst (zelfde order, zonder levering)."""
        x = {k: v for k, v in basis.items() if k not in ('delivery', 'codes', 'shipRef', 'stage', 'stageAt', 'poError', 'deviations')}
        x.update(id=uuid.uuid4().hex[:10], qty=int(aantal), docs=[doc['id']], at=nu, note=f"Nog te leveren uit {SOORT_NL.get(soort, soort)} {doc.get('number') or ''}".strip(),
                 partOf=basis.get('partOf') or basis['id'])
        if r.get('expected'):
            x['expected'] = r['expected']
        zet_stap(x, 'bevestigd')
        if basis.get('approval') == 'wacht':
            x['approval'] = 'ja'
        hist(x, 'deellevering', f"rest uit {naam_doc}: {int(aantal)} komen nog", wie, doc['id'])
        return x

    with _lock:
        st = _stand(True)
        per_id = {o['id']: o for o in st['orders']}
        for r in plan:
            kost = float(r['cost']) if r.get('cost') not in (None, '') else None
            o = per_id.get(r.get('orderId')) if r.get('action') == 'order' else None
            if o and not zonder_product and prijs_wijkt(kost, o.get('cost')):   # inkoopprijs op het document anders dan op de bestelling
                afwijkingen.append((o, nieuwe_afwijking(o, 'prijs', f"Inkoopprijs op {naam_doc} {euro(kost)}, op de bestelling {euro(o['cost'])}", wie, doc['id'])))
            if o and o.get('status') == 'binnen':   # al binnen (bijv. factuur na de levering): alleen het document en de prijs erbij
                vorig = {k: o.get(k) for k in ('cost', 'orderRefs', 'supplierRef', 'docs', 'docRefs', 'kenmerk')}
                o.update(cost=o.get('cost') if o.get('cost') is not None else kost, supplierRef=o.get('supplierRef') or ref)
                kenmerken(o)
                o['docs'] = (o.get('docs') or []) + [doc['id']]
                hist(o, 'verwerkt', f"{naam_doc} erbij (was al binnen)", wie, doc['id'])
                gekoppeld.append({'id': o['id'], 'prev': vorig})
            elif o:
                vorig = {k: o.get(k) for k in VELDEN}
                kenmerken(o)
                q = int(r.get('qty') or 0)
                if soort in ('pakbon', 'zending') and 0 < q < int(o.get('qty') or 0) and o.get('status') != 'binnen':
                    # v2.118.1: ook zonder 'nog te leveren' op de pakbon: minder geleverd dan besteld = de rest komt nog
                    # deellevering: deze regel wordt wat nu komt, de rest een eigen regel die nog geleverd moet worden
                    x = rest_regel(o, int(o['qty']) - q, r)
                    st['orders'].append(x)
                    gemaakt.append(x['id'])
                    nog_te_leveren.add(x['id'])
                    o['qty'] = q
                if soort == 'pakbon' and doc.get('shipRef'):
                    o['shipRef'] = doc['shipRef']
                if r.get('expected') and soort in ('orderbevestiging', 'orderoverzicht'):
                    o['expected'] = r['expected']
                zet_stap(o, stap)
                if o.get('status') == 'open':
                    if o.get('approval') == 'wacht':   # er is al besteld: wachten op akkoord heeft geen zin meer
                        o['approval'] = 'ja'
                    o.update(status='besteld', orderedAt=nu, orderedBy=wie)
                    if r.get('productId'):
                        po_regels.append((o, r, []))
                if not o.get('productId') and r.get('productId') and soort in ('pakbon', 'factuur') and str(r.get('name') or '').strip():
                    # bestelling zonder product (uit verzendmail/orderoverzicht): naam zoals op de pakbon (leverancier kan iets vervangen hebben)
                    o.update(brand=str(r.get('brand') or o.get('brand') or '')[:100], name=str(r['name'])[:200])
                o.update(supplier=lev_naam or o.get('supplier'), supplierId=lev_id or o.get('supplierId'), supplierRef=o.get('supplierRef') or ref,
                         productId=r.get('productId') or o.get('productId'), cost=kost if kost is not None else o.get('cost'))
                o.setdefault('docs', []).append(doc['id'])
                hist(o, 'verwerkt', f"{naam_doc} gekoppeld" + (f" ({', '.join(ANKER_NL.get(a, a) for a in r.get('anchor') or [])})" if r.get('anchor') else ''), wie, doc['id'])
                gekoppeld.append({'id': o['id'], 'prev': vorig})
            else:
                q, rest = int(r.get('qty') or 0), int(r.get('rest') or 0)
                o = {'id': uuid.uuid4().hex[:10], 'at': nu, 'by': wie, 'brand': str(r.get('brand') or '')[:100], 'name': str(r.get('name') or '')[:200],
                     'qty': q or rest, 'note': (f"Uit verzendbericht {(doc.get('delivery') or {}).get('carrier') or ''}".strip() if soort == 'zending'
                                                else f"Uit {SOORT_NL.get(soort, soort)} {doc.get('number') or doc.get('orderRef') or ''}".strip()),
                     'productId': r.get('productId'), 'status': 'besteld', 'orderedAt': nu, 'orderedBy': wie, 'supplier': lev_naam, 'supplierId': lev_id,
                     'supplierRef': ref, 'cost': kost, 'charged': False, 'docs': [doc['id']], 'orderRefs': [doc['orderRef']] if doc.get('orderRef') else [], 'deliver': True}
                kenmerken(o)
                if r.get('expected'):
                    o['expected'] = r['expected']
                extra = []
                if q:
                    if soort == 'pakbon' and doc.get('shipRef'):
                        o['shipRef'] = doc['shipRef']
                    zet_stap(o, stap)
                    if rest:   # nieuwe deellevering: ook de rest als eigen regel
                        x = rest_regel(o, rest, r)
                        st['orders'].append(x)
                        gemaakt.append(x['id'])
                        nog_te_leveren.add(x['id'])
                        extra.append(x['id'])
                else:   # alleen 'nog te leveren'
                    o['note'] = f"Nog te leveren uit {SOORT_NL.get(soort, soort)} {doc.get('number') or ''}".strip()
                    zet_stap(o, 'bevestigd')
                    nog_te_leveren.add(o['id'])
                hist(o, 'verwerkt', f"nieuw op de bestellijst uit {naam_doc}", wie, doc['id'])
                st['orders'].append(o)
                gemaakt.append(o['id'])
                if r.get('productId'):
                    po_regels.append((o, {**r, 'qty': q + rest if q else rest}, extra))
        _bewaar(st)
    # Vanaf hier staat het op de bestellijst: gaat er nu nog iets mis, dan nooit terug naar 'te controleren' (dat gaf alles dubbel)
    ids = set(gemaakt) | {x['id'] for x in gekoppeld}
    doc.update(status='verwerkt', processedAt=nu, processedBy=wie, created=gemaakt, linked=gekoppeld, errors=fouten, orderIds=sorted(ids),
               lines=[{**ln, **next((r for r in regels if r.get('i') == ln['i']), {})} for ln in doc['lines']]
               + [r for r in regels if r.get('i') not in {ln['i'] for ln in doc['lines']}], supplierId=lev_id, supplierMatch=lev_naam)
    if nog_te_leveren:
        doc['backorder'] = sorted(nog_te_leveren)
    for o, x in afwijkingen:
        meld_afwijkingen(o, [x])
    po_fout = ''
    if po_regels and lev_id:   # inkooporder in Autotask (zoals vr.besteld); lukt het niet, dan meldt 'binnen' gewoon bijboeken
        try:
            po = INV.inkooporder(at, lev_id, [{'productId': r['productId'], 'qty': int(r['qty']), 'cost': float(r.get('cost') or 0), 'ticketId': o.get('ticketId'),
                                               'memo': f"{soort} {doc.get('number') or ''} ({ref})".strip()} for o, r, _ in po_regels],
                                 A.ik_namens(at), f"Uit {soort} {doc.get('number') or ''} van {lev_naam}, verwerkt door {wie}")   # noqa: SLF001
            # elke bestelling haar eigen inkoopregel (op positie): twee regels met hetzelfde product (bijv. voor twee tickets) = twee items
            lijst = po.get('lijst') or []
            item_van = {}
            for n, (o, _, extra) in enumerate(po_regels):
                item = (lijst[n] if n < len(lijst) else 0) or (po.get('items') or {}).get(o.get('productId'))
                for i in [o['id'], *extra]:
                    item_van[i] = item
            with _lock:
                st = _stand(True)
                for o in st['orders']:
                    if item_van.get(o['id']):
                        o.update(poId=po['id'], poNumber=po['number'], poItemId=item_van[o['id']], poError=None)
                _bewaar(st)
        except ApiFout as e:
            po_fout = str(e)[:200]
            log.info('Pakbon: inkooporder lukte niet: %s', e)
    elif po_regels and not zonder_product:
        po_fout = 'geen leverancier: geen inkooporder in Autotask'
    doc['poError'] = po_fout
    if doc.get('delivery') and ids - nog_te_leveren:   # verzendgegevens (leverdatum, track & trace) bij de bestellingen, niet bij wat nog moet komen
        _zet_levering(ids - nog_te_leveren, doc['delivery'], doc['id'], doc.setdefault('prevDelivery', {}))
    try:
        producten(at, True)
    except ApiFout:
        pass
    return doc


def _bestaand_product(producten: list, r: dict) -> int | None:
    """Product dat al in Autotask staat met hetzelfde artikelnummer of type (dan nooit een tweede aanmaken)."""
    sku = re.sub(r'\s', '', str(r.get('sku') or '')).lower()
    mdl = re.sub(r'\s', '', str(r.get('model') or '')).lower()
    for x in producten:
        xs, xm = re.sub(r'\s', '', x.get('sku') or '').lower(), re.sub(r'\s', '', x.get('model') or '').lower()
        if (sku and sku in (xs, xm)) or (mdl and mdl == xm):
            return int(x['id'])
    return None


def _doc_refs(d: dict) -> set:
    return {_ref(x) for x in (d.get('orderRef'), d.get('number'), d.get('shipRef'), *(d.get('refs') or []))} - {''}


def herkoppel(at, klaar: dict) -> int:
    """Na verwerken: openstaande documenten van dezelfde bestelling (zelfde orderreferentie, documentnummer of track & trace) opnieuw
    vergelijken. Zijn ze nu helemaal zeker (alles aan bestaande bestellingen gekoppeld), dan worden ze vanzelf verwerkt; zo staat een
    factuur naast een al nagelopen pakbon niet nog eens te controleren. Nooit iets nieuws aanmaken vanuit hier."""
    refs = _doc_refs(klaar)
    code = _code((klaar.get('delivery') or {}).get('code'))
    n = 0
    grens = (datetime.now() - timedelta(minutes=CLAIM_MIN)).isoformat(timespec='minutes')
    for x in [x for x in _lees(True)['docs'] if x.get('status') == 'controle' and x['id'] != klaar['id']
              and str((x.get('busy') or {}).get('at') or '') < grens]:   # wat een collega nu verwerkt laten we met rust
        x_code = _code((x.get('delivery') or {}).get('code'))
        if not ((refs & _doc_refs(x)) or (code and x_code == code)):
            continue
        try:
            if x.get('kind') == 'zending' and not x.get('lines'):
                y = koppel_zending(at, dict(x))
            else:
                y = koppel_doc(at, {**x, 'lines': [dict(ln) for ln in x.get('lines') or []]})
                if y['status'] == 'auto' and all(ln.get('action') in ('order', 'overslaan') for ln in y['lines']):
                    _, token = _claim_doc(x['id'], 'Automatisch')   # een collega kan hem net openen en verwerken
                    try:
                        y = verwerk(at, y, y['lines'], None, 'Automatisch (zelfde bestelling)')
                    except Exception:
                        if y.get('status') == 'verwerkt':
                            _bewaar_doc(y)
                        else:
                            _los_doc(x['id'], token)
                        raise
                else:
                    continue
            if y.get('status') in ('verwerkt', 'dubbel'):
                _bewaar_doc(y)
                n += 1
                log.info('Pakbon: %s %s hoort bij dezelfde bestelling en is vanzelf afgehandeld', y.get('kind'), y.get('number') or '')
        except Exception as e:  # noqa: BLE001 - een ander document mag niet blijven hangen op deze
            log.info('Pakbon: opnieuw koppelen lukte niet: %s', str(e)[:200])
    return n


def _na_verwerken(d: dict) -> None:
    """`herkoppel` na een verwerkt document. Een extra: lukt het niet, dan is het document zelf gewoon verwerkt (geen foutmelding, anders
    doet iemand het nog eens)."""
    try:
        herkoppel(_at(), d)
    except Exception as e:  # noqa: BLE001
        log.info('Pakbon: andere documenten van deze bestelling nalopen lukte niet: %s', str(e)[:200])


# ---------------------------------------------------------------- acties
def _doc(did: str) -> dict:
    d = next((x for x in _lees(True)['docs'] if x['id'] == did), None)
    if not d:
        raise ApiFout('Dit document staat niet (meer) in de lijst.')
    return d


def _eis_verwerken(c: Ctx) -> None:
    from .rechten import is_sales, is_voorraadbeheer  # noqa: F401
    if not is_voorraadbeheer(c.staat):
        raise ApiFout('Verwerken op de bestellijst doen sales en de directie (zij bestellen).')


def _claim_doc(did: str, wie: str, statussen: tuple = ('controle',)) -> tuple[dict, str]:
    """Document claimen voor deze app (versiecontrole): een collega die hetzelfde document tegelijk wil verwerken krijgt een melding.
    Geeft (document, token). Een claim vervalt na CLAIM_MIN minuten (app gesloten of gecrasht)."""
    token = uuid.uuid4().hex[:12]
    nu = datetime.now()
    grens = (nu - timedelta(minutes=CLAIM_MIN)).isoformat(timespec='minutes')

    def fn(st):
        x = next((x for x in st['docs'] if x['id'] == did), None)
        if not x:
            raise ApiFout('Dit document staat niet (meer) in de lijst.')
        if x.get('status') == 'verwerkt':
            raise ApiFout('Dit document is al verwerkt.')
        if x.get('status') not in statussen:
            raise ApiFout("Dit document staat niet te controleren (meer). Zet het eerst terug met 'Toch controleren'.")
        bz = x.get('busy') or {}
        if bz.get('token') and str(bz.get('at') or '') >= grens:
            raise ApiFout(f"{bz.get('by') or 'Een collega'} is dit document net aan het verwerken. Ververs de lijst over een minuut.")
        x['busy'] = {'by': wie, 'at': nu.isoformat(timespec='minutes'), 'token': token}
        return dict(x)
    d = _wijzig(fn)
    if ((_doc(did).get('busy') or {}).get('token')) != token:   # controle achteraf: precies een app verwerkt het
        raise ApiFout('Een collega is dit document net aan het verwerken. Ververs de lijst over een minuut.')
    d.pop('busy', None)
    return d, token


def _los_doc(did: str, token: str) -> None:
    """Claim weghalen (verwerken lukte niet): het document staat weer gewoon te controleren."""
    def fn(st):
        x = next((x for x in st['docs'] if x['id'] == did), None)
        if not x or (x.get('busy') or {}).get('token') != token:
            return False
        x.pop('busy', None)
        return True
    try:
        _wijzig(fn)
    except Exception as e:  # noqa: BLE001 - de claim vervalt anders vanzelf na CLAIM_MIN minuten
        log.info('Pakbon: claim weghalen lukte niet: %s', str(e)[:160])


@api('vr.pb.lijst')
def vr_pb_lijst(c: Ctx, b: dict) -> dict:
    from .h_servicecall import _geheim
    from .rechten import is_sales, is_voorraadbeheer  # noqa: F401
    _zet_auth(c)
    start(c.staat)
    st = _lees(bool(b.get('fresh')))
    docs = sorted(st['docs'], key=lambda x: (x.get('status') != 'controle', ''.join(chr(255 - ord(ch)) for ch in str(x.get('received') or ''))))
    try:
        from .h_voorraad import _stand
        open_ids = {o['id'] for o in _stand(False)['orders'] if o.get('status') == 'besteld'}
    except Exception:  # noqa: BLE001
        open_ids = set()
    licht = [{k: v for k, v in x.items() if k not in ('lines',)} | {'lineCount': len({ln.get('splitOf', ln.get('i')) for ln in x.get('lines') or []}),
             'unsure': sum(1 for ln in x.get('lines') or [] if ln.get('reasons')) + (1 if x.get('countReason') else 0),
             'openOrders': len((set(x.get('orderIds') or []) - set(x.get('backorder') or [])) & open_ids) if x.get('status') == 'verwerkt' and x.get('kind') in ('pakbon', 'zending', 'factuur') else 0}
             for x in docs[:60]]
    for x in licht:   # een verlopen claim telt niet
        if x.get('busy') and str(x['busy'].get('at') or '') < (datetime.now() - timedelta(minutes=CLAIM_MIN)).isoformat(timespec='minutes'):
            x.pop('busy', None)
        elif x.get('busy'):
            x['busy'] = {'by': x['busy'].get('by'), 'at': x['busy'].get('at')}
        x['canRetry'] = x.get('status') == 'fout' and bool(x.get('messageId'))
    return {'docs': licht, 'toCheck': sum(1 for x in docs if x.get('status') == 'controle'), 'box': _box(), 'mailReady': bool(_geheim()),
            'errors': sum(1 for x in docs if x.get('status') == 'fout' and not x.get('hidden')),
            'canProcess': is_voorraadbeheer(c.staat), 'lastCheck': datetime.fromtimestamp(_STAND['laatst']).strftime('%H:%M') if _STAND['laatst'] else ''}


@api('vr.pb.doc')
def vr_pb_doc(c: Ctx, b: dict) -> dict:
    """Eén document om te controleren, met verse voorstellen en de keuzelijsten."""
    from . import h_inventaris as INV
    from .h_voorraad import _vorm_order, producten
    _zet_auth(c)
    at = _at()
    d = _doc(str(b.get('id')))
    if d.get('status') == 'controle' and (d.get('kind') != 'zending' or d.get('lines')):
        handmatig = {ln['i']: ln for ln in d['lines']}
        d = koppel_doc(at, {**d, 'lines': [dict(ln) for ln in d['lines']]})
        d['status'] = 'controle'
        for ln in d['lines']:   # eerdere keuzes van een collega niet overschrijven
            ln['price'] = handmatig.get(ln['i'], {}).get('price', ln.get('price'))
    try:
        lev = INV.leveranciers(at)
    except ApiFout:
        lev = []
    gekozen = {ln.get('orderId') for ln in d.get('lines') or []} | set(d.get('orderIds') or [])
    orders = [_vorm_order(o) | {'delivery': o.get('delivery')} for o in _orders() if o.get('status') in ('open', 'besteld') or o['id'] in gekozen]
    return {'doc': d, 'products': [{'id': p['id'], 'name': f"{p['brand']} {p['name']}".strip(), 'sku': p.get('sku') or '', 'cost': p.get('cost'), 'price': p.get('price')}
                                   for p in producten(at)], 'orders': orders, 'suppliers': lev}


@api('vr.pb.verwerk')
def vr_pb_verwerk(c: Ctx, b: dict) -> dict:
    """Een te controleren document verwerken met de keuzes uit het controlevenster. Alleen status 'controle' (dubbel, genegeerd en
    fout eerst terugzetten met 'Toch controleren' of 'Opnieuw proberen'); het document wordt eerst geclaimd, zodat een collega het
    niet tegelijk verwerkt."""
    from .h_voorraad import _wie
    _zet_auth(c)
    _eis_verwerken(c)
    wie = _wie()['name'] or 'Justdata beheer'
    d, token = _claim_doc(str(b.get('id')), wie)
    try:
        if d.get('kind') == 'zending' and not b.get('lines'):
            ids = [str(x) for x in b.get('orderIds') or []]
            if not ids:
                raise ApiFout('Vink de bestelling(en) aan waar deze zending bij hoort.')
            _zet_levering(set(ids), d['delivery'], d['id'], d.setdefault('prevDelivery', {}))
            d.update(status='verwerkt', orderIds=ids, processedAt=datetime.now().isoformat(timespec='minutes'), processedBy=wie)
            _bewaar_doc(d)
            _na_verwerken(d)
            c.L(f"Levering ({d['delivery'].get('carrier') or 'zending'}) bij {len(ids)} bestelling(en) gezet.")
            return {'doc': d}
        if b.get('supplierId'):
            d['supplierId'], d['supplierMatch'] = int(b['supplierId']), str(b.get('supplierName') or '')
        regels = [{**r, 'i': int(r['i'])} for r in b.get('lines') or []]
        d = verwerk(_at(), d, regels, b.get('newSupplier'), wie)
        extra = {str(x) for x in b.get('orderIds') or []} - set(d.get('orderIds') or [])
        if d.get('kind') == 'zending' and extra:   # verzendmail: ook aangevinkte bestaande bestellingen krijgen de levering
            _zet_levering(extra, d['delivery'], d['id'], d.setdefault('prevDelivery', {}))
            d['orderIds'] = sorted(set(d.get('orderIds') or []) | extra)
    except Exception:
        if d.get('status') == 'verwerkt':   # al op de bestellijst gezet: zo bewaren (nooit nog eens verwerken = dubbel)
            _bewaar_doc(d)
        else:
            _los_doc(d['id'], token)
        raise
    _bewaar_doc(d)
    _na_verwerken(d)
    c.L(f"{'Verzendbericht' if d['kind'] == 'zending' else d['kind'].capitalize()} {d.get('number') or ''} verwerkt: {len(d.get('created') or [])} nieuw besteld, {len(d.get('linked') or [])} bestaande bestelling(en) bijgewerkt"
        + (f"; let op: {d['poError']}" if d.get('poError') else '') + '.')
    return {'doc': d}


@api('vr.pb.bevestig')
def vr_pb_bevestig(c: Ctx, b: dict) -> dict:
    """{id}: het voorstel van de app in een klik bevestigen (zekerheid midden, geen twijfelpunten). Het voorstel wordt vers opnieuw
    berekend; is er inmiddels twijfel, dan moet het document via Nalopen."""
    from .h_voorraad import _wie
    _zet_auth(c)
    _eis_verwerken(c)
    wie = _wie()['name'] or 'Justdata beheer'
    d, token = _claim_doc(str(b.get('id')), wie)
    at = _at()
    try:
        if d.get('kind') == 'zending' and not d.get('lines'):
            ids = set(d.get('orderIds') or [])
            if not ids or not d.get('confirmable'):
                raise ApiFout('Hier is geen voorstel om te bevestigen: open het bericht met Nalopen en kies de bestelling(en).')
            _zet_levering(ids, d['delivery'], d['id'], d.setdefault('prevDelivery', {}))
            d.update(status='verwerkt', processedAt=datetime.now().isoformat(timespec='minutes'), processedBy=wie, confirmed=True)
        else:
            y = koppel_doc(at, {**d, 'lines': [dict(ln) for ln in d.get('lines') or []]})
            if not (y.get('confirmable') or y.get('status') == 'auto'):
                raise ApiFout('Er is twijfel bij dit document (' + ((y.get('confidence') or {}).get('why') or 'zie Nalopen') + '): loop het na met Nalopen.')
            y['confirmed'] = True
            d = verwerk(at, y, y['lines'], None, wie)
    except Exception:
        if d.get('status') == 'verwerkt':
            _bewaar_doc(d)
        else:
            _los_doc(d['id'], token)
        raise
    _bewaar_doc(d)
    _na_verwerken(d)
    c.L(f"Voorstel bevestigd: {SOORT_NL.get(d['kind'], d['kind'])} {d.get('number') or ''}".strip() + f" ({len(d.get('created') or [])} nieuw, "
        f"{len(d.get('linked') or []) or len(d.get('orderIds') or [])} bestelling(en) bijgewerkt).")
    return {'doc': d}


@api('vr.pb.opnieuw')
def vr_pb_opnieuw(c: Ctx, b: dict) -> dict:
    """{id}: een mail die niet uitgelezen kon worden (status 'fout') opnieuw uit het postvak halen en uitlezen."""
    from .h_voorraad import _wie
    _zet_auth(c)
    _eis_verwerken(c)
    d0 = _doc(str(b.get('id')))
    if d0.get('status') != 'fout' or not d0.get('messageId'):
        raise ApiFout('Alleen een mail die niet uitgelezen kon worden, kan opnieuw. Een eigen bestand lees je opnieuw in met Inlezen.')
    d, token = _claim_doc(d0['id'], _wie()['name'] or 'Justdata beheer', ('fout',))
    box = d.get('box') or _box()
    try:
        m = _graph_get(f"/users/{box}/messages/{d['messageId']}", {'$select': 'id,internetMessageId,subject,from,receivedDateTime,hasAttachments'})
    except Exception as e:  # noqa: BLE001  (ook een onverwachte fout geeft de mail weer vrij)
        _los_doc(d['id'], token)
        raise ApiFout(f'De mail is niet meer te openen in het postvak ({e if isinstance(e, ApiFout) else type(e).__name__}).') from None
    ok = _lees_mail(box, m)   # lukt het weer niet, dan een nieuwe melding 'fout' met de nieuwe reden

    def weg(st):
        st['docs'] = [x for x in st['docs'] if x['id'] != d['id']]
        return True
    _wijzig(weg)
    c.L(f"Mail '{(d.get('subject') or '')[:60]}' opnieuw uitgelezen" + ('.' if ok else ': lukte weer niet (zie de reden in de lijst).'))
    return {'ok': ok}


@api('vr.pb.negeer')
def vr_pb_negeer(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_verwerken(c)
    did = str(b.get('id'))

    def fn(st):   # in een keer lezen en schrijven: een collega kan het document net verwerken
        d = next((x for x in st['docs'] if x['id'] == did), None)
        if not d:
            raise ApiFout('Dit document staat niet (meer) in de lijst.')
        if d.get('status') == 'verwerkt':
            raise ApiFout('Al verwerkt: gebruik Ongedaan maken.')
        bz = d.get('busy') or {}
        if bz and str(bz.get('at') or '') >= (datetime.now() - timedelta(minutes=CLAIM_MIN)).isoformat(timespec='minutes'):
            raise ApiFout(f"{bz.get('by') or 'Een collega'} is dit document net aan het verwerken. Ververs de lijst over een minuut.")
        d['status'] = 'controle' if b.get('undo') else 'genegeerd'
        return True
    _wijzig(fn)
    return {}


@api('vr.pb.verberg')
def vr_pb_verberg(c: Ctx, b: dict) -> dict:
    """{ids, undo?}: verwerkte of niet relevante berichten uit het postvakoverzicht halen (alleen weergave; bestellingen blijven zoals ze zijn)."""
    _zet_auth(c)
    _eis_verwerken(c)
    ids = {str(i) for i in b.get('ids') or ([b['id']] if b.get('id') else [])}

    def fn(st):   # alles in een keer: een keer schrijven, en de rest van het document blijft zoals een collega het net bewaarde
        raak = [x for x in st['docs'] if x['id'] in ids]
        if len(raak) != len(ids):
            raise ApiFout('Dit document staat niet (meer) in de lijst.')
        if any(x.get('status') == 'controle' for x in raak) and not b.get('undo'):
            raise ApiFout('Dit bericht moet nog gecontroleerd worden: loop het na of negeer het.')
        for x in raak:
            x['hidden'] = not b.get('undo')
        return True
    if ids:
        _wijzig(fn)
    return {}


@api('vr.pb.ongedaan')
def vr_pb_ongedaan(c: Ctx, b: dict) -> dict:
    """Verwerking terugdraaien: nieuwe bestellingen weg (als ze nog niet binnen zijn), gekoppelde terug naar hoe ze waren, en de
    levering (track & trace, leverstand) terug naar de stand van vóór dit document (v2.160: voor elke soort, niet alleen verzendmails).
    Is de levering daarna door een ander bericht bijgewerkt, dan blijft die staan."""
    from .h_voorraad import _bewaar, _lock, _stand, _wie, hist
    _zet_auth(c)
    _eis_verwerken(c)
    d = _doc(str(b.get('id')))
    if d.get('status') != 'verwerkt':
        raise ApiFout('Dit document is niet verwerkt.')
    wie = _wie()['name'] or 'Justdata beheer'
    naam_doc = f"{SOORT_NL.get(d.get('kind'), d.get('kind') or '')} {d.get('number') or ''}".strip()
    vorige = d.get('prevDelivery') or {}
    with _lock:
        st = _stand(True)
        binnen = [o for o in st['orders'] if o['id'] in (d.get('created') or []) and o.get('status') == 'binnen']
        if binnen:
            raise ApiFout(f"{len(binnen)} bestelling(en) uit dit document zijn al binnen gemeld; die kunnen niet meer terug.")
        per = {o['id']: o for o in st['orders']}
        gesplitst = [x for x in d.get('linked') or [] if 'qty' in x['prev'] and (per.get(x['id']) or {}).get('status') == 'binnen'
                     and x['prev']['qty'] != per[x['id']].get('qty')]
        if gesplitst:   # de rest zou van de bestellijst verdwijnen terwijl het eerste deel al binnen is
            raise ApiFout('Een deel van deze levering is al binnen gemeld. Ongedaan maken zou de rest die nog moet komen van de bestellijst halen; dat kan niet meer.')
        st['orders'] = [o for o in st['orders'] if o['id'] not in (d.get('created') or [])]
        for o in st['orders']:   # eerst de levering, daarna de gekoppelde velden (die hebben de leverstand van vóór het document)
            if (o.get('delivery') or {}).get('docId') != d['id']:
                continue
            if o['id'] in vorige:
                for k, v in vorige[o['id']].items():
                    if v is None:
                        o.pop(k, None)
                    else:
                        o[k] = v
            elif d.get('kind') == 'zending':   # ouder document zonder vastgelegde vorige stand
                o.pop('delivery', None)
            else:
                continue
            hist(o, 'ongedaan', f"levering uit {naam_doc} teruggezet", wie, d['id'])
        for x in d.get('linked') or []:
            o = next((o for o in st['orders'] if o['id'] == x['id']), None)
            if o and (o.get('status') in ('open', 'besteld') or set(x['prev']) <= {'cost', 'orderRefs', 'supplierRef', 'docs', 'docRefs', 'kenmerk'}):
                o.update(x['prev'])
                o['docs'] = [i for i in o.get('docs') or [] if i != d['id']]
                o['deviations'] = [y for y in o.get('deviations') or [] if y.get('doc') != d['id']]   # de prijs van dit document telt niet meer
                hist(o, 'ongedaan', f"{naam_doc} ongedaan gemaakt", wie, d['id'])
        _bewaar(st)
    d.update(status='controle', created=[], linked=[], prevDelivery={}, confirmed=False)
    _bewaar_doc(d)
    c.L('Verwerking ongedaan gemaakt' + (' (de inkooporder in Autotask blijft staan: annuleer die daar zo nodig).' if d.get('kind') != 'zending' else '.'))
    return {}


@api('vr.pb.upload')
def vr_pb_upload(c: Ctx, b: dict) -> dict:
    """{name, data (base64)}: een PDF of foto van een pakbon/factuur zelf inlezen."""
    from .h_voorraad import _wie
    _zet_auth(c)
    naam = str(b.get('name') or 'document.pdf')[:200]
    data = str(b.get('data') or '')
    if not data:
        raise ApiFout('Kies een bestand.')
    if len(data) * 3 / 4 > MAX_PDF:
        raise ApiFout('Het bestand is groter dan 10 MB.')
    soort = 'application/pdf' if naam.lower().endswith('.pdf') else 'image/png' if naam.lower().endswith('.png') else 'image/jpeg' if re.search(r'\.jpe?g$', naam, re.I) else ''
    if not soort:
        raise ApiFout('Alleen PDF, JPG of PNG.')
    try:
        base64.b64decode(data[:64] + '=' * (-len(data[:64]) % 4), validate=False)
    except ValueError:
        raise ApiFout('Het bestand kon niet gelezen worden. Kies het opnieuw.') from None
    docs = lees_bericht({'source': 'upload', 'from': '', 'fromName': _wie()['name'], 'subject': naam, 'received': datetime.now().isoformat(timespec='seconds')},
                        '', [{'id': None, 'name': naam, 'type': soort, 'data': data}])
    c.L(f"Ingelezen: {naam} ({', '.join(d['kind'] for d in docs)}).")
    return {'docs': [{'id': d['id'], 'kind': d['kind'], 'status': d['status']} for d in docs]}


@api('vr.pb.nu')
def vr_pb_nu(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not _box():
        raise ApiFout('Er is nog geen pakbonnenpostvak ingesteld (Beheer > Instellingen > E-mail).')
    return {'count': controleer()}


@api('vr.pb.pdf')
def vr_pb_pdf(c: Ctx, b: dict) -> dict:
    """De bijlage uit het postvak openen (tijdelijk bestand in de standaard-PDF-lezer)."""
    import tempfile
    from pathlib import Path
    from .h_rapport import _openen
    _zet_auth(c)
    d = _doc(str(b.get('id')))
    if not d.get('messageId') or not d.get('attachmentId'):
        raise ApiFout('Er is geen bijlage bij dit document (zelf ingelezen of uit de mailtekst).')
    try:
        x = _graph_get(f"/users/{d.get('box') or _box()}/messages/{d['messageId']}/attachments/{d['attachmentId']}")
    except ApiFout as e:
        if e.status != 404:
            raise
        raise ApiFout('De mail met deze bijlage staat niet meer in het postvak (verwijderd of verplaatst).', 404) from None
    try:
        ruw = base64.b64decode(x.get('contentBytes') or '')
    except ValueError:
        ruw = b''
    # de extensie volgt de inhoud, nooit de naam uit de mail: anders start een bijlage die zich als pdf voordoet als programma
    soort = '.pdf' if b'%PDF' in ruw[:1024] else '.png' if ruw[:4] == b'\x89PNG' else '.jpg' if ruw[:2] == b'\xff\xd8' else ''
    if not soort:
        raise ApiFout('Deze bijlage is leeg of geen PDF, JPG of PNG, en wordt daarom niet geopend.')
    naam = re.sub(r'[^\w\- ]+', '', Path(str(d.get('file') or 'document')).stem).strip()[:80] or 'document'
    pad = Path(tempfile.gettempdir()) / f"justdata-{d['id']}-{naam}{soort}"
    pad.write_bytes(ruw)
    _openen(pad)
    return {}


def te_controleren() -> tuple[int, int]:
    """(te controleren, met een fout) voor het meldingencentrum."""
    try:
        docs = _lees()['docs']
    except Exception:  # noqa: BLE001
        return 0, 0
    return (sum(1 for x in docs if x.get('status') == 'controle'),
            sum(1 for x in docs if x.get('status') == 'fout' and not x.get('hidden')))


@api('vr.tt.zet')
def vr_tt_zet(c: Ctx, b: dict) -> dict:
    """{orderId, code, carrier?, url?, postcode?}: track & trace met de hand bij een bestelling zetten (bijv. vanuit het ticket, als de
    verzendmail niet automatisch binnenkwam). Iedereen met een Justdata-login. Volglink: de opgegeven link, anders die van de vervoerder."""
    from .h_backup import _zet_auth
    from .h_voorraad import _stand, _vorm_order
    _zet_auth(c)
    oid = str(b.get('orderId') or '')
    o = next((x for x in _stand(True)['orders'] if x['id'] == oid), None)
    if not o:
        raise ApiFout('Bestelling niet gevonden (ververs het ticket).')
    ruw = str(b.get('url') or '').strip()
    url = _schone_url(ruw) if ruw.startswith('http') else ''
    code = _code(b.get('code')) or _code_uit_url(url)
    if not code and not url:
        raise ApiFout('Vul de track & trace-code of de volglink in.')
    carrier = vervoerder(str(b.get('carrier') or ''), url)
    d = {'carrier': carrier, 'code': code, 'url': url or volglink(carrier, code, str(b.get('postcode') or '')), 'status': 'onderweg',
         'date': '', 'window': '', 'important': '', 'at': datetime.now().isoformat(timespec='minutes'), 'manual': True}
    _zet_levering({oid}, d, 'handmatig')
    c.L(f"Track & trace bij {o.get('qty') or 1}x {o.get('name') or 'bestelling'}: {carrier or 'vervoerder'} {code}".strip() + '.')
    o = next((x for x in _stand(True)['orders'] if x['id'] == oid), o)
    return {'order': _vorm_order(o) | {'delivery': o.get('delivery')}}
