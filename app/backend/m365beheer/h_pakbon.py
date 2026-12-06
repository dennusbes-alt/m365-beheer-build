"""Pakbonnen, facturen en verzendberichten automatisch inlezen (v2.116.15, Voorraad).

- Postvak: `pakbonBox` in de e-mailinstellingen (Servicedesk > Instellingen > E-mail). Leveranciers sturen pakbonnen/facturen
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
NIET getest met een echte mailbox en echte pakbonnen: na de eerste mails het logboek bekijken ('Pakbon: ...').
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
ELKE = 180
MAX_DOCS = 150
MAX_PDF = 10 * 1024 * 1024
_STAND = {'gestart': False, 'pauze': 0.0, 'laatst': 0.0}
_lk = threading.Lock()
SOORTEN = ['pakbon', 'factuur', 'orderbevestiging', 'zending', 'anders']
ZENDSTATUS = ['aangemeld', 'onderweg', 'vandaag', 'bezorgd', 'afhaalpunt', 'vertraagd', 'onbekend']
# v2.116.18: hoe ver een zending is (hoger = verder). Een later bericht over DEZELFDE zending zet de status nooit terug
# (bijv. 'verzonden' van de webshop dat na 'bezorgd' van PostNL binnenkomt). Vertraagd = even ver als 'vandaag'.
RANG = {'onbekend': 0, 'aangemeld': 1, 'onderweg': 2, 'vertraagd': 3, 'vandaag': 3, 'afhaalpunt': 4, 'bezorgd': 5}
# leverstand van een bestelling (los van de bestelstatus open/besteld/binnen): alleen vooruit, behalve bij een ander pakket
STAP = {'besteld': 0, 'bevestigd': 1, 'verzonden': 2, 'afhaalpunt': 3, 'bezorgd': 4}

REGEL = {'type': 'object', 'additionalProperties': False,
         'required': ['merk', 'product', 'type', 'artikelnummer', 'aantal', 'stukprijs', 'prijsBekend', 'zeker', 'twijfel'],
         'properties': {'merk': {'type': 'string'}, 'product': {'type': 'string', 'description': 'productnaam zoals op het document, zonder merk'},
                        'type': {'type': 'string', 'description': 'type/modelnummer van de fabrikant'},
                        'artikelnummer': {'type': 'string', 'description': 'artikelnummer/SKU van de leverancier of fabrikant'},
                        'aantal': {'type': 'number'}, 'stukprijs': {'type': 'number', 'description': 'prijs per stuk excl. btw (0 als onbekend)'},
                        'prijsBekend': {'type': 'boolean'}, 'zeker': {'type': 'boolean', 'description': 'false als iets onleesbaar of dubbelzinnig is'},
                        'twijfel': {'type': 'string', 'description': 'kort wat onduidelijk is, anders leeg'}}}
MAIL_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['documenten', 'zending'],
    'properties': {
        'documenten': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['bestand', 'soort', 'leverancier', 'documentnummer', 'orderreferentie', 'datum', 'regels', 'opmerking'],
            'properties': {'bestand': {'type': 'string'}, 'soort': {'type': 'string', 'enum': SOORTEN},
                           'leverancier': {'type': 'string', 'description': 'het bedrijf dat levert/factureert (niet Justdata)'},
                           'documentnummer': {'type': 'string'}, 'orderreferentie': {'type': 'string', 'description': 'ordernummer/bestelnummer/referentie'},
                           'datum': {'type': 'string', 'description': 'JJJJ-MM-DD of leeg'}, 'regels': {'type': 'array', 'items': REGEL},
                           'opmerking': {'type': 'string', 'description': 'alleen iets belangrijks (bijv. deellevering, nalevering), anders leeg'}}}},
        'zending': {'type': 'object', 'additionalProperties': False,
                    'required': ['isZending', 'vervoerder', 'trackcode', 'trackUrl', 'status', 'leverdatum', 'tijdvak', 'afzender', 'orderreferentie', 'producten', 'belangrijk'],
                    'properties': {'isZending': {'type': 'boolean', 'description': 'true als dit een verzend-/bezorgbericht is (PostNL, DHL, DPD, UPS, GLS e.d.)'},
                                   'vervoerder': {'type': 'string'}, 'trackcode': {'type': 'string'}, 'trackUrl': {'type': 'string', 'description': 'https-link naar de track & trace of leeg'},
                                   'status': {'type': 'string', 'enum': ZENDSTATUS}, 'leverdatum': {'type': 'string', 'description': 'verwachte of werkelijke leverdatum JJJJ-MM-DD of leeg'},
                                   'tijdvak': {'type': 'string', 'description': 'bijv. 10:00-12:00 of leeg'}, 'afzender': {'type': 'string', 'description': 'webshop/leverancier die verstuurt'},
                                   'orderreferentie': {'type': 'string'}, 'producten': {'type': 'array', 'items': REGEL, 'description': 'producten die in deze zending zitten, als het bericht ze noemt (webshops doen dat vaak); anders leeg'},
                                   'belangrijk': {'type': 'string', 'description': 'max. één zin, alleen als het ertoe doet (handtekening nodig, ophalen bij afhaalpunt X vóór datum, vertraging); anders leeg'}}}}}
SYSTEEM = ('Je leest inkoopdocumenten en verzendberichten voor een IT-bedrijf (Justdata). Neem alleen over wat er echt staat; verzin niets. '
           'Regels zijn de geleverde/bestelde producten (geen verzendkosten, kortingen, btw of subtotalen). Bij twijfel: zeker=false met een korte reden. '
           'Prijzen excl. btw. Datums als JJJJ-MM-DD. Alles in het Nederlands. Track & trace-code precies zoals in de mail (zonder spaties); '
           'staat hij alleen in de volglink, haal hem daaruit. Vervoerder met de gangbare naam (PostNL, DHL, DPD, UPS, GLS, FedEx, TNT, Budbee, Trunkrs e.d.).')


# ---------------------------------------------------------------- opslag
def _lees(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('pakbonnen', 0 if vers else 30)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'docs': d.get('docs') or [], 'seen': d.get('seen') or []}


def _schrijf(d: dict) -> None:
    grens = (datetime.now() - timedelta(days=90)).isoformat()
    docs = [x for x in d['docs'] if x.get('status') == 'controle' or (x.get('received') or '') >= grens]
    d = {'docs': docs[-MAX_DOCS:], 'seen': d['seen'][-1500:]}
    GEDEELD.schrijf_raw('pakbonnen', json.dumps(d, separators=(',', ':')))


def _hash(s: str) -> str:
    return hashlib.sha1(str(s).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- mailbox
def start() -> None:
    with _lk:
        if _STAND['gestart']:
            return
        _STAND['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='pakbonnen').start()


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
    r = _S.get('https://graph.microsoft.com/v1.0' + pad, params=params, timeout=60, headers=h)
    if r.status_code >= 400:
        raise ApiFout(f'Pakbonnenpostvak lezen: {r.status_code} {(r.json().get("error") or {}).get("message", "") if r.content else ""}'[:240], r.status_code)
    return r.json()


def controleer() -> int:
    """Nieuwe mail in het pakbonnenpostvak uitlezen. Geeft het aantal verwerkte berichten."""
    from . import h_advies as AD
    from . import h_autotask as A
    from .h_servicecall import _geheim
    box = _box()
    if not box or A._sleutel() is None or not _geheim() or not AD._sleutel():   # noqa: SLF001
        return 0
    _STAND['laatst'] = time.time()
    sinds = (datetime.now(timezone.utc) - timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%SZ')
    berichten = _graph_get(f'/users/{box}/mailFolders/inbox/messages', {
        '$filter': f'receivedDateTime ge {sinds}', '$select': 'id,subject,from,receivedDateTime,hasAttachments,body', '$top': '30',
        '$orderby': 'receivedDateTime desc'}, tekst=True).get('value') or []
    st = _lees(True)
    nieuw = [m for m in berichten if _hash(m['id']) not in set(st['seen'])]
    n = 0
    for m in reversed(nieuw[:10]):   # oudste eerst, max. 10 per ronde
        st = _lees(True)
        h = _hash(m['id'])
        if h in st['seen']:
            continue
        st['seen'].append(h)   # eerst claimen: een andere app (collega) pakt hem dan niet ook
        _schrijf(st)
        try:
            bijlagen = _bijlagen(box, m['id']) if m.get('hasAttachments') else []
            van = ((m.get('from') or {}).get('emailAddress') or {})
            lees_bericht({'source': 'mail', 'box': box, 'messageId': m['id'], 'from': van.get('address') or '', 'fromName': van.get('name') or '',
                          'subject': m.get('subject') or '', 'received': str(m.get('receivedDateTime') or '')[:19]},
                         ((m.get('body') or {}).get('content') or ''), bijlagen)
            n += 1
        except ApiFout as e:
            log.info('Pakbon: bericht %s niet uitgelezen: %s', (m.get('subject') or '')[:60], e)
            _bewaar_doc({'id': uuid.uuid4().hex[:10], 'source': 'mail', 'box': box, 'messageId': m['id'], 'subject': m.get('subject') or '',
                         'from': ((m.get('from') or {}).get('emailAddress') or {}).get('address') or '', 'received': str(m.get('receivedDateTime') or '')[:19],
                         'status': 'fout', 'error': str(e)[:300], 'kind': 'anders', 'lines': []})
    if n:
        log.info('Pakbon: %s bericht(en) uitgelezen uit het pakbonnenpostvak', n)
    return n


def _bijlagen(box: str, mid: str) -> list[dict]:
    """PDF's en foto's van een bericht: [{id, name, type, data(base64)}] (max. 5, elk max. 10 MB)."""
    lijst = _graph_get(f'/users/{box}/messages/{mid}/attachments', {'$select': 'id,name,contentType,size,isInline'}).get('value') or []
    uit = []
    for a in lijst:
        naam = str(a.get('name') or '')
        soort = str(a.get('contentType') or '').lower()
        pdf = soort == 'application/pdf' or naam.lower().endswith('.pdf')
        foto = soort in ('image/jpeg', 'image/png') and not a.get('isInline')
        if not (pdf or foto) or int(a.get('size') or 0) > MAX_PDF:
            continue
        x = _graph_get(f'/users/{box}/messages/{mid}/attachments/{a["id"]}')
        if x.get('contentBytes'):
            uit.append({'id': a['id'], 'name': naam, 'type': 'application/pdf' if pdf else soort, 'data': x['contentBytes']})
        if len(uit) >= 5:
            break
    return uit


# ---------------------------------------------------------------- uitlezen
def _regels(lijst: list) -> list[dict]:
    uit = []
    for i, x in enumerate(lijst or []):
        try:
            n = max(0, int(round(float(x.get('aantal') or 0))))
        except (TypeError, ValueError):
            n = 0
        uit.append({'i': i, 'brand': str(x.get('merk') or '').strip(), 'name': str(x.get('product') or '').strip(), 'model': str(x.get('type') or '').strip(),
                    'sku': str(x.get('artikelnummer') or '').strip(), 'qty': n,
                    'cost': round(float(x.get('stukprijs') or 0), 2) if x.get('prijsBekend') else None, 'sure': bool(x.get('zeker')), 'doubt': x.get('twijfel') or ''})
    return [r for r in uit if r['name'] or r['sku']]


def lees_bericht(kop: dict, tekst: str, bijlagen: list[dict]) -> list[dict]:
    """Eén mail of upload uitlezen (AI), koppelen en bewaren. Geeft de gemaakte documenten."""
    from .h_advies import _vraag
    inhoud: list = []
    for b in bijlagen:
        if b['type'] == 'application/pdf':
            inhoud.append({'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': b['data']}, 'title': b['name'][:200]})
        else:
            inhoud.append({'type': 'image', 'source': {'type': 'base64', 'media_type': b['type'], 'data': b['data']}})
    namen = ', '.join(b['name'] for b in bijlagen) or 'geen'
    inhoud.append({'type': 'text', 'text': (f"Mail van: {kop.get('fromName') or ''} <{kop.get('from') or ''}>\nOnderwerp: {kop.get('subject') or ''}\n"
                                            f"Bijlagen: {namen}\n\nTekst van de mail:\n{re.sub(r'\n{3,}', '\n\n', tekst or '')[:12000]}\n\n"
                                            'Lees per bijlage het document uit (soort "anders" voor algemene voorwaarden, reclame e.d.), en of de mail '
                                            'zelf een verzend-/bezorgbericht is. Staat een pakbon of factuur alleen in de mailtekst, geef die dan als document met bestand "mailtekst".')})
    if not bijlagen and not (tekst or '').strip():
        raise ApiFout('Leeg bericht.')
    r = _vraag(inhoud, MAIL_SCHEMA, effort='low', max_tokens=16000, systeem=SYSTEEM)
    return verwerk_uitkomst(kop, r, bijlagen)


def _levering(z: dict, regels: list, ontvangen: str) -> dict:
    url = z.get('trackUrl') if str(z.get('trackUrl') or '').startswith('https://') else ''
    code = _code(z.get('trackcode')) or _code_uit_url(url)
    return {'carrier': vervoerder(z.get('vervoerder'), url), 'code': code, 'url': url,
            'status': z.get('status') if z.get('status') in RANG else 'onbekend', 'date': z.get('leverdatum') or '', 'window': z.get('tijdvak') or '',
            'important': (z.get('belangrijk') or '')[:200], 'products': [f"{r['qty']}x {(r['brand'] + ' ' + r['name']).strip()}" for r in regels][:10],
            'at': ontvangen or datetime.now().isoformat(timespec='minutes')}


def verwerk_uitkomst(kop: dict, r: dict, bijlagen: list[dict] | None = None) -> list[dict]:
    """Uitkomst van de AI koppelen en bewaren. Documenten ÉÉN VOOR ÉÉN: koppelen, (automatisch) verwerken en bewaren, pas dan het
    volgende. Zo ziet een factuur in dezelfde mail de bestellingen die de pakbon net maakte (nooit dubbel)."""
    bijlagen = bijlagen or []
    gemaakt = []
    at = _at()
    z = r.get('zending') or {}
    lev = _levering(z, _regels(z.get('producten')), kop.get('received') or '') if z.get('isZending') else None
    for d in r.get('documenten') or []:
        if d.get('soort') not in ('pakbon', 'factuur', 'orderbevestiging') or not d.get('regels'):
            continue
        bijl = next((b for b in bijlagen if b['name'] == d.get('bestand')), None)
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'attachmentId': (bijl or {}).get('id'), 'file': d.get('bestand') or '', 'kind': d['soort'],
               'supplier': d.get('leverancier') or '', 'number': d.get('documentnummer') or '', 'orderRef': d.get('orderreferentie') or '',
               'date': d.get('datum') or '', 'note': d.get('opmerking') or '', 'status': 'controle',
               'lines': _regels(d['regels'])}
        if lev:   # pakbon/factuur in dezelfde mail als het verzendbericht: de levering gaat mee met die bestellingen
            doc['delivery'] = lev
        eerder = _zelfde_doc(doc)
        if eerder:   # hetzelfde document nog eens (doorgestuurd, herinnering, kopie): niets dubbel doen
            doc.update(status='dubbel', mergedInto=eerder['id'], note=f"Zelfde {SOORT_NL.get(doc['kind'], doc['kind'])} als eerder ontvangen ({_tijd(eerder.get('received'))}): niets opnieuw gedaan.")
            if lev and eerder.get('orderIds'):
                _zet_levering(set(eerder['orderIds']), lev, doc['id'])
        else:
            doc = koppel_doc(at, doc)
        _afronden(at, doc)
        gemaakt.append(doc)
    if lev and not gemaakt:
        regels = _regels(z.get('producten'))
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'kind': 'zending', 'status': 'controle', 'lines': regels,
               'supplier': z.get('afzender') or '', 'orderRef': z.get('orderreferentie') or '', 'delivery': lev}
        doc = koppel_zending(at, doc)
        _afronden(at, doc)
        gemaakt.append(doc)
    if not gemaakt:   # niets bruikbaars (bijv. nieuwsbrief): bewaren als 'genegeerd' zodat zichtbaar is dat hij gelezen is
        doc = {'id': uuid.uuid4().hex[:10], **kop, 'kind': 'anders', 'status': 'genegeerd', 'lines': [], 'note': 'Geen pakbon, factuur of verzendbericht gevonden.'}
        _bewaar_doc(doc)
        gemaakt.append(doc)
    return gemaakt


def _afronden(at, doc: dict) -> None:
    """Zeker = direct verwerken; daarna bewaren en openstaande documenten van dezelfde bestelling opnieuw bekijken."""
    if doc['status'] == 'auto':
        try:
            verwerk(at, doc, doc['lines'], None, 'Automatisch (pakbonnenpostvak)')
        except ApiFout as e:
            log.info('Pakbon: automatisch verwerken lukte niet (%s); te controleren', e)
            doc['status'], doc['error'] = 'controle', str(e)[:200]
    _bewaar_doc(doc)
    log.info('Pakbon: %s %s van %s (%s regels, track & trace %s) -> %s', doc['kind'], doc.get('number') or '', doc.get('supplier') or doc.get('from'),
             len(doc['lines']), (doc.get('delivery') or {}).get('code') or '-', doc['status'])
    if doc['status'] == 'verwerkt':
        herkoppel(at, doc)


def _bewaar_doc(doc: dict) -> None:
    with _lk:
        st = _lees(True)
        st['docs'] = [x for x in st['docs'] if x['id'] != doc['id']] + [doc]
        _schrijf(st)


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
    if len(nr) < 3:
        return None
    for x in reversed(_lees(True)['docs']):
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


def _stap_van(status: str) -> str | None:
    return {'bezorgd': 'bezorgd', 'afhaalpunt': 'afhaalpunt', 'aangemeld': 'verzonden', 'onderweg': 'verzonden', 'vandaag': 'verzonden',
            'vertraagd': 'verzonden'}.get(status)


def zet_stap(o: dict, stap: str | None, opnieuw: bool = False) -> None:
    """Leverstand van een bestelling alleen vooruit (opnieuw=True bij een ander pakket)."""
    if stap and (opnieuw or STAP.get(stap, 0) > STAP.get(o.get('stage') or 'besteld', 0)):
        o['stage'] = stap
        o['stageAt'] = datetime.now().isoformat(timespec='minutes')


def koppel(doc: dict, producten: list, orders: list, leveranciers: list, zending: bool = False) -> dict:
    """Leverancier, product en bestelling per regel voorstellen, en wat onzeker is markeren. Zet doc['status'] op 'auto' als
    alles zeker is, anders 'controle'."""
    from .h_rmm import zelfde_naam
    lev = next((x for x in leveranciers if x['name'] and doc.get('supplier') and zelfde_naam(x['name'], doc['supplier'])), None)
    doc['supplierId'] = (lev or {}).get('id')
    doc['supplierMatch'] = (lev or {}).get('name') or ''
    refs = [doc.get('orderRef'), doc.get('number')]
    code = _code((doc.get('delivery') or {}).get('code'))
    bezet: set = set()
    alles_zeker = (bool(lev) or zending) and bool(doc['lines'])   # verzendmail: leverancier niet nodig (geen prijzen, geen inkooporder)
    for ln in doc['lines']:
        naam = f"{ln.get('brand') or ''} {ln.get('name') or ''}"
        p = None
        sku = re.sub(r'\s', '', str(ln.get('sku') or '')).lower()
        mdl = re.sub(r'\s', '', str(ln.get('model') or '')).lower()
        if sku or mdl:
            p = next((x for x in producten if (sku and sku in (re.sub(r'\s', '', x.get('sku') or '').lower(), re.sub(r'\s', '', x.get('model') or '').lower()))
                      or (mdl and mdl == re.sub(r'\s', '', x.get('model') or '').lower())), None)
        p_zeker = bool(p)
        if not p:
            kand = sorted(((_lijkt(naam, f"{x.get('brand') or ''} {x.get('name') or ''}"), x) for x in producten), key=lambda t: -t[0])
            if kand and kand[0][0] >= 0.75 and not zending:   # verzendmail: geen gok op naam; bij Binnen wordt het product gekozen
                p = kand[0][1]
        best, score = None, 0
        for o in orders:
            if o['id'] in bezet or o.get('status') not in ('open', 'besteld', 'binnen'):
                continue
            s = 0
            if p and o.get('productId') == p['id']:
                s += 3
            elif _lijkt(naam, f"{o.get('brand') or ''} {o.get('name') or ''}") >= 0.6:
                s += 2
            if s == 0:
                continue
            o_refs = [o.get('supplierRef'), o.get('poNumber'), *(o.get('orderRefs') or [])]
            ref_ok = any(_zelfde_ref(r, x) for r in refs if r for x in o_refs if x)
            # andere orderreferentie dan waar deze bestelling al bij hoort = een andere bestelling (bijv. hetzelfde product nog eens besteld)
            if doc.get('orderRef') and o.get('orderRefs') and not ref_ok:
                continue
            code_ok = bool(code) and code in (o.get('codes') or [])
            if o.get('status') == 'binnen' and not (ref_ok or code_ok):
                continue   # al binnen: alleen bij zekerheid (zelfde order of zending), bijv. de factuur die na de levering komt
            if ref_ok:
                s += 3
            if code_ok:
                s += 4
            if doc.get('supplierId') and o.get('supplierId') == doc['supplierId']:
                s += 1
            elif zending and doc.get('supplier') and o.get('supplier') and zelfde_naam(o['supplier'], doc['supplier']):
                s += 1
            if int(o.get('qty') or 0) == ln['qty']:
                s += 1
            if s > score:
                best, score = o, s
        bijna = None
        if best and score >= 3:
            bezet.add(best['id'])
        else:
            bijna, best = best, None   # lijkt op een bestelling maar niet zeker: nalopen i.p.v. een dubbele bestelling
        ln['productId'] = (p or {}).get('id')
        ln['productName'] = f"{(p or {}).get('brand') or ''} {(p or {}).get('name') or ''}".strip()
        ln['orderId'] = (best or {}).get('id')
        ln['orderText'] = f"{best.get('qty')}x {(str(best.get('brand') or '') + ' ' + str(best.get('name') or '')).strip()} ({best.get('status')})" if best else ''
        ln['orderDone'] = bool(best and best.get('status') == 'binnen')
        ln['action'] = 'order' if best else ('nieuw' if ln['qty'] > 0 else 'overslaan')
        redenen = []
        if not ln.get('sure'):
            redenen.append(ln.get('doubt') or 'de AI twijfelt')
        if ln['qty'] <= 0:
            redenen.append('aantal onbekend')
        if not (ln.get('name') or '').strip():
            redenen.append('geen productnaam')
        if bijna:
            redenen.append(f"lijkt op bestelling '{bijna.get('qty')}x {(str(bijna.get('brand') or '') + ' ' + str(bijna.get('name') or '')).strip()}': hoort het daarbij?")
        if zending:
            pass   # nieuw = bestelling zonder product; prijzen en product bij Binnen (zoals Iets laten bestellen)
        elif not best and not p:
            redenen.append('nieuw product: controleer de gegevens en vul de verkoopprijs in')
        elif not best and not p_zeker:
            redenen.append(f"product op naam gevonden ({ln['productName']}): klopt dat?")
        if ln.get('cost') is None and not best and not zending:
            redenen.append('inkoopprijs onbekend')
        ln['reasons'] = redenen
        if redenen:
            alles_zeker = False
        if not p and ln.get('cost') is not None:
            ln['price'] = round(ln['cost'] * 1.25, 2)   # voorstel verkoopprijs (25% marge), te wijzigen bij controleren
    if not lev and not zending:
        doc['supplierReason'] = f"leverancier '{doc.get('supplier') or '?'}' niet gevonden in Autotask: kies of maak hem aan"
    doc['status'] = 'auto' if alles_zeker else 'controle'
    return doc


def _orders() -> list:
    from .h_voorraad import _stand
    return _stand(True)['orders']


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
        # 1b. eerder verwerkte berichten met deze code
        docs = _lees(True)['docs']
        ids |= {i for x in docs if x.get('status') == 'verwerkt' and _code((x.get('delivery') or {}).get('code')) == code for i in (x.get('orderIds') or [])}
        ids &= {o['id'] for o in alle}
        if ids:
            _zet_levering(ids, d, doc['id'])
            doc.update(orderIds=sorted(ids), lines=[], status='verwerkt', processedAt=nu, processedBy='Automatisch', statusUpdate=True,
                       note=f"Statusupdate van een bekende zending ({d.get('carrier') or 'vervoerder'} {code}).")
            return doc
        # 1c. een eerder bericht over deze zending staat nog te controleren: dat bericht bijwerken, geen tweede om na te lopen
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
    orders = [o for o in alle if o.get('status') in ('besteld', 'binnen')]
    ids, zeker = set(), False
    if doc.get('orderRef'):
        ids = {o['id'] for o in orders if any(_zelfde_ref(doc['orderRef'], x) for x in (o.get('supplierRef'), o.get('poNumber'), *(o.get('orderRefs') or [])) if x)}
        zeker = bool(ids)
    orders = [o for o in orders if o.get('status') == 'besteld']
    if not ids and doc.get('supplier'):   # voorstel: openstaande bestellingen van die afzender
        van = [o for o in orders if o.get('supplier') and zelfde_naam(o['supplier'], doc['supplier'])]
        ids = {o['id'] for o in van} if len(van) <= 3 else set()
    doc['orderIds'] = sorted(ids)
    if zeker:
        _zet_levering(ids, d, doc['id'])
        doc.update(status='verwerkt', processedAt=datetime.now().isoformat(timespec='minutes'), processedBy='Automatisch')
    return doc


def _zet_levering(ids, d: dict, docid: str) -> int:
    from .h_voorraad import _bewaar, _lock, _stand
    """Levering bij bestellingen zetten: samengevoegd met wat er al stond (verste status wint, nooit terug), code onthouden
    (`codes`, voor latere berichten van de vervoerder) en de leverstand bijwerken."""
    n = 0
    code = _code(d.get('code'))
    with _lock:
        st = _stand(True)
        for o in st['orders']:
            if o['id'] not in ids:
                continue
            oud = o.get('delivery')
            ander_pakket = bool(code and oud and _code(oud.get('code')) and _code(oud.get('code')) != code and str(d.get('at') or '') >= str(oud.get('at') or ''))
            nieuw = _combineer(oud, {**d, 'docId': docid})
            if code and code not in (o.get('codes') or []):
                o['codes'] = (o.get('codes') or []) + [code]
            if nieuw != oud:
                o['delivery'] = nieuw
                n += 1
            if o.get('status') != 'binnen':
                zet_stap(o, _stap_van(o['delivery'].get('status')), ander_pakket)
        _bewaar(st)
    return n


# ---------------------------------------------------------------- verwerken
def verwerk(at, doc: dict, regels: list, nieuwe_lev: dict | None, wie: str) -> dict:
    """Regels als 'besteld' op de bestellijst, met inkooporder in Autotask. regels: [{i, action, orderId, productId, brand, name, model,
    sku, qty, cost, price}]."""
    from . import h_autotask as A
    from . import h_inventaris as INV
    from .h_voorraad import _bewaar, _lock, _stand, nieuw_product, producten
    lev_id, lev_naam = doc.get('supplierId'), doc.get('supplierMatch') or doc.get('supplier') or ''
    if nieuwe_lev and str(nieuwe_lev.get('name') or '').strip():
        ik = A._ik(at)   # noqa: SLF001
        lev = INV.leverancier_nieuw(at, nieuwe_lev['name'], nieuwe_lev.get('phone') or '', ik)
        lev_id, lev_naam = lev['id'], lev['name']
    elif lev_id:
        lev_naam = next((x['name'] for x in INV.leveranciers(at) if x['id'] == lev_id), lev_naam)
    nu = datetime.now().isoformat(timespec='minutes')
    ref = doc.get('orderRef') or doc.get('number') or ''
    plan, fouten = [], []
    for r in regels:
        if r.get('action') == 'overslaan' or int(r.get('qty') or 0) <= 0:
            continue
        pid = int(r['productId']) if r.get('productId') else None
        if not pid and r.get('action') == 'nieuw':   # bestaat het product inmiddels (bijv. net aangemaakt vanuit een ander bericht)? dan dat
            pid = _bestaand_product(producten(at, True), r)
        if not pid and r.get('action') == 'nieuw' and doc.get('kind') != 'zending':
            try:
                pid = nieuw_product(at, {'brand': r.get('brand'), 'name': r.get('name'), 'model': r.get('model'), 'sku': r.get('sku'),
                                         'cost': r.get('cost'), 'price': r.get('price') if r.get('price') not in (None, '') else r.get('cost')})
            except ApiFout as e:
                fouten.append(f"{r.get('name')}: product niet aangemaakt ({str(e)[:120]})")
        plan.append({**r, 'productId': pid})
    if not plan:
        raise ApiFout('Er is niets te verwerken (alle regels overgeslagen of zonder aantal).')
    gemaakt, gekoppeld, po_regels = [], [], []
    stap = 'bevestigd' if doc.get('kind') == 'orderbevestiging' else 'verzonden' if doc.get('kind') == 'pakbon' and doc.get('source') == 'mail' else None
    with _lock:
        st = _stand(True)
        per_id = {o['id']: o for o in st['orders']}
        for r in plan:
            kost = float(r['cost']) if r.get('cost') not in (None, '') else None
            o = per_id.get(r.get('orderId')) if r.get('action') == 'order' else None
            if o and o.get('status') == 'binnen':   # al binnen (bijv. factuur na de levering): alleen het document en de prijs erbij
                vorig = {k: o.get(k) for k in ('cost', 'orderRefs', 'supplierRef', 'docs')}
                o.update(cost=o.get('cost') if o.get('cost') is not None else kost, supplierRef=o.get('supplierRef') or ref)
                if doc.get('orderRef'):
                    o['orderRefs'] = sorted(set(o.get('orderRefs') or []) | {doc['orderRef']})
                o['docs'] = (o.get('docs') or []) + [doc['id']]
                gekoppeld.append({'id': o['id'], 'prev': vorig})
            elif o:
                vorig = {k: o.get(k) for k in ('status', 'orderedAt', 'orderedBy', 'supplier', 'supplierId', 'cost', 'supplierRef', 'productId', 'orderRefs', 'stage', 'stageAt')}
                if doc.get('orderRef'):
                    o['orderRefs'] = sorted(set(o.get('orderRefs') or []) | {doc['orderRef']})
                zet_stap(o, stap)
                if o.get('status') == 'open':
                    o.update(status='besteld', orderedAt=nu, orderedBy=wie)
                    if r.get('productId'):
                        po_regels.append((o, r))
                o.update(supplier=lev_naam or o.get('supplier'), supplierId=lev_id or o.get('supplierId'), supplierRef=ref or o.get('supplierRef'),
                         productId=r.get('productId') or o.get('productId'), cost=kost if kost is not None else o.get('cost'))
                o.setdefault('docs', []).append(doc['id'])
                gekoppeld.append({'id': o['id'], 'prev': vorig})
            else:
                o = {'id': uuid.uuid4().hex[:10], 'at': nu, 'by': wie, 'brand': str(r.get('brand') or '')[:100], 'name': str(r.get('name') or '')[:200],
                     'qty': int(r['qty']), 'note': (f"Uit verzendbericht {(doc.get('delivery') or {}).get('carrier') or ''}".strip() if doc.get('kind') == 'zending'
                              else f"Uit {doc.get('kind')} {doc.get('number') or ''}".strip()), 'productId': r.get('productId'),
                     'status': 'besteld', 'orderedAt': nu, 'orderedBy': wie, 'supplier': lev_naam, 'supplierId': lev_id, 'supplierRef': ref,
                     'cost': kost, 'charged': False, 'docs': [doc['id']], 'orderRefs': [doc['orderRef']] if doc.get('orderRef') else []}
                zet_stap(o, stap)
                st['orders'].append(o)
                gemaakt.append(o['id'])
                if r.get('productId'):
                    po_regels.append((o, r))
        _bewaar(st)
    po_fout = ''
    if po_regels and lev_id:   # inkooporder in Autotask (zoals vr.besteld); lukt het niet, dan meldt 'binnen' gewoon bijboeken
        try:
            po = INV.inkooporder(at, lev_id, [{'productId': r['productId'], 'qty': int(r['qty']), 'cost': float(r.get('cost') or 0), 'ticketId': o.get('ticketId'),
                                               'memo': f"{doc.get('kind')} {doc.get('number') or ''} ({ref})".strip()} for o, r in po_regels],
                                 A._ik(at), f"Uit {doc.get('kind')} {doc.get('number') or ''} van {lev_naam}, verwerkt door {wie}")   # noqa: SLF001
            with _lock:
                st = _stand(True)
                for o in st['orders']:
                    if any(o['id'] == x['id'] for x, _ in po_regels) and po['items'].get(o.get('productId')):
                        o.update(poId=po['id'], poNumber=po['number'], poItemId=po['items'][o['productId']], poError=None)
                _bewaar(st)
        except ApiFout as e:
            po_fout = str(e)[:200]
            log.info('Pakbon: inkooporder lukte niet: %s', e)
    elif po_regels and doc.get('kind') != 'zending':
        po_fout = 'geen leverancier: geen inkooporder in Autotask'
    doc.update(status='verwerkt', processedAt=nu, processedBy=wie, created=gemaakt, linked=gekoppeld, poError=po_fout, errors=fouten,
               lines=[{**ln, **next((r for r in regels if r.get('i') == ln['i']), {})} for ln in doc['lines']]
               + [r for r in regels if r.get('i') not in {ln['i'] for ln in doc['lines']}], supplierId=lev_id, supplierMatch=lev_naam)
    ids = set(gemaakt) | {x['id'] for x in gekoppeld}
    doc['orderIds'] = sorted(ids)
    if doc.get('delivery') and ids:   # verzendgegevens (leverdatum, track & trace) bij de bestellingen
        _zet_levering(ids, doc['delivery'], doc['id'])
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


def herkoppel(at, klaar: dict) -> int:
    """Na verwerken: openstaande documenten van dezelfde bestelling (zelfde orderreferentie, documentnummer of track & trace) opnieuw
    vergelijken. Zijn ze nu helemaal zeker (alles aan bestaande bestellingen gekoppeld), dan worden ze vanzelf verwerkt; zo staat een
    factuur naast een al nagelopen pakbon niet nog eens te controleren. Nooit iets nieuws aanmaken vanuit hier."""
    refs = {_ref(klaar.get('orderRef')), _ref(klaar.get('number'))} - {''}
    code = _code((klaar.get('delivery') or {}).get('code'))
    n = 0
    for x in [x for x in _lees(True)['docs'] if x.get('status') == 'controle' and x['id'] != klaar['id']]:
        x_code = _code((x.get('delivery') or {}).get('code'))
        if not ((refs & ({_ref(x.get('orderRef')), _ref(x.get('number'))} - {''})) or (code and x_code == code)):
            continue
        try:
            if x.get('kind') == 'zending' and not x.get('lines'):
                y = koppel_zending(at, dict(x))
            else:
                y = koppel_doc(at, {**x, 'lines': [dict(ln) for ln in x.get('lines') or []]})
                if y['status'] == 'auto' and all(ln.get('action') == 'order' for ln in y['lines'] if ln.get('qty', 0) > 0):
                    y = verwerk(at, y, y['lines'], None, 'Automatisch (zelfde bestelling)')
                else:
                    continue
            if y.get('status') in ('verwerkt', 'dubbel'):
                _bewaar_doc(y)
                n += 1
                log.info('Pakbon: %s %s hoort bij dezelfde bestelling en is vanzelf afgehandeld', y.get('kind'), y.get('number') or '')
        except ApiFout as e:
            log.info('Pakbon: opnieuw koppelen lukte niet: %s', e)
    return n


# ---------------------------------------------------------------- acties
def _doc(did: str) -> dict:
    d = next((x for x in _lees(True)['docs'] if x['id'] == did), None)
    if not d:
        raise ApiFout('Dit document staat niet (meer) in de lijst.')
    return d


def _eis_verwerken(c: Ctx) -> None:
    from .rechten import is_sales
    if not is_sales(c.staat):
        raise ApiFout('Verwerken op de bestellijst doen sales en de directie (zij bestellen).')


@api('vr.pb.lijst')
def vr_pb_lijst(c: Ctx, b: dict) -> dict:
    from .h_servicecall import _geheim
    from .rechten import is_sales
    _zet_auth(c)
    start()
    st = _lees(bool(b.get('fresh')))
    docs = sorted(st['docs'], key=lambda x: (x.get('status') != 'controle', ''.join(chr(255 - ord(ch)) for ch in str(x.get('received') or ''))))
    licht = [{k: v for k, v in x.items() if k not in ('lines',)} | {'lineCount': len(x.get('lines') or []),
             'unsure': sum(1 for ln in x.get('lines') or [] if ln.get('reasons'))} for x in docs[:60]]
    return {'docs': licht, 'toCheck': sum(1 for x in docs if x.get('status') == 'controle'), 'box': _box(), 'mailReady': bool(_geheim()),
            'canProcess': is_sales(c.staat), 'lastCheck': datetime.fromtimestamp(_STAND['laatst']).strftime('%H:%M') if _STAND['laatst'] else ''}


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
    from .h_voorraad import _wie
    _zet_auth(c)
    _eis_verwerken(c)
    d = _doc(str(b.get('id')))
    if d.get('status') == 'verwerkt':
        raise ApiFout('Dit document is al verwerkt.')
    wie = _wie()['name'] or 'Justdata beheer'
    if d.get('kind') == 'zending' and not b.get('lines'):
        ids = [str(x) for x in b.get('orderIds') or []]
        if not ids:
            raise ApiFout('Vink de bestelling(en) aan waar deze zending bij hoort.')
        _zet_levering(set(ids), d['delivery'], d['id'])
        d.update(status='verwerkt', orderIds=ids, processedAt=datetime.now().isoformat(timespec='minutes'), processedBy=wie)
        _bewaar_doc(d)
        herkoppel(_at(), d)
        c.L(f"Levering ({d['delivery'].get('carrier') or 'zending'}) bij {len(ids)} bestelling(en) gezet.")
        return {'doc': d}
    if b.get('supplierId'):
        d['supplierId'], d['supplierMatch'] = int(b['supplierId']), str(b.get('supplierName') or '')
    regels = [{**r, 'i': int(r['i'])} for r in b.get('lines') or []]
    d = verwerk(_at(), d, regels, b.get('newSupplier'), wie)
    extra = {str(x) for x in b.get('orderIds') or []} - set(d.get('orderIds') or [])
    if d.get('kind') == 'zending' and extra:   # verzendmail: ook aangevinkte bestaande bestellingen krijgen de levering
        _zet_levering(extra, d['delivery'], d['id'])
        d['orderIds'] = sorted(set(d.get('orderIds') or []) | extra)
    _bewaar_doc(d)
    herkoppel(_at(), d)
    c.L(f"{'Verzendbericht' if d['kind'] == 'zending' else d['kind'].capitalize()} {d.get('number') or ''} verwerkt: {len(d.get('created') or [])} nieuw besteld, {len(d.get('linked') or [])} bestaande bestelling(en) bijgewerkt"
        + (f"; let op: {d['poError']}" if d.get('poError') else '') + '.')
    return {'doc': d}


@api('vr.pb.negeer')
def vr_pb_negeer(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    d = _doc(str(b.get('id')))
    if d.get('status') == 'verwerkt':
        raise ApiFout('Al verwerkt: gebruik Ongedaan maken.')
    d['status'] = 'controle' if b.get('undo') else 'genegeerd'
    _bewaar_doc(d)
    return {}


@api('vr.pb.ongedaan')
def vr_pb_ongedaan(c: Ctx, b: dict) -> dict:
    """Verwerking terugdraaien: nieuwe bestellingen weg (als ze nog niet binnen zijn), gekoppelde terug naar hoe ze waren."""
    from .h_voorraad import _bewaar, _lock, _stand
    _zet_auth(c)
    _eis_verwerken(c)
    d = _doc(str(b.get('id')))
    if d.get('status') != 'verwerkt':
        raise ApiFout('Dit document is niet verwerkt.')
    with _lock:
        st = _stand(True)
        binnen = [o for o in st['orders'] if o['id'] in (d.get('created') or []) and o.get('status') == 'binnen']
        if binnen:
            raise ApiFout(f"{len(binnen)} bestelling(en) uit dit document zijn al binnen gemeld; die kunnen niet meer terug.")
        st['orders'] = [o for o in st['orders'] if o['id'] not in (d.get('created') or [])]
        for x in d.get('linked') or []:
            o = next((o for o in st['orders'] if o['id'] == x['id']), None)
            if o and (o.get('status') != 'binnen' or set(x['prev']) <= {'cost', 'orderRefs', 'supplierRef', 'docs'}):
                o.update(x['prev'])
                o['docs'] = [i for i in o.get('docs') or [] if i != d['id']]
        if d.get('kind') == 'zending':
            for o in st['orders']:
                if (o.get('delivery') or {}).get('docId') == d['id']:
                    o.pop('delivery', None)
        _bewaar(st)
    d.update(status='controle', created=[], linked=[])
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
    base64.b64decode(data[:64] + '=' * (-len(data[:64]) % 4), validate=False)
    docs = lees_bericht({'source': 'upload', 'from': '', 'fromName': _wie()['name'], 'subject': naam, 'received': datetime.now().isoformat(timespec='seconds')},
                        '', [{'id': None, 'name': naam, 'type': soort, 'data': data}])
    c.L(f"Ingelezen: {naam} ({', '.join(d['kind'] for d in docs)}).")
    return {'docs': [{'id': d['id'], 'kind': d['kind'], 'status': d['status']} for d in docs]}


@api('vr.pb.nu')
def vr_pb_nu(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not _box():
        raise ApiFout('Er is nog geen pakbonnenpostvak ingesteld (Servicedesk > Instellingen > E-mail).')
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
    x = _graph_get(f"/users/{d['box']}/messages/{d['messageId']}/attachments/{d['attachmentId']}")
    naam = re.sub(r'[^\w.\- ]+', '', d.get('file') or 'document.pdf') or 'document.pdf'
    pad = Path(tempfile.gettempdir()) / f"justdata-{d['id']}-{naam}"
    pad.write_bytes(base64.b64decode(x.get('contentBytes') or ''))
    _openen(pad)
    return {}


def te_controleren() -> int:
    try:
        return sum(1 for x in _lees()['docs'] if x.get('status') == 'controle')
    except Exception:  # noqa: BLE001
        return 0
