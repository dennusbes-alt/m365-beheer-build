"""Signify (signifyapp.com, contractmanagement en digitaal ondertekenen): de contractdocumenten van een klant (NDA,
verwerkersovereenkomst, SLA uit h_contractdocs) als één envelop ter ondertekening aanbieden, de voortgang volgen en de
getekende versie plus het bewijsrapport in Autotask zetten.

- API v2 (https://portal.signifyapp.com/integration-api/v2, alleen met een Enterprise-abonnement). Alles POST met JSON;
  antwoord {status: SUCCESS | VALIDATION_WARNING | ERROR, statusMessage, ...}. Token: /authenticate {clientId, clientSecret}
  -> accessToken (secondsBeforeTokenExpiration), daarna 'Authorization: Bearer'. 429 = wachten (Retry-After).
- Koppeling (directie, gedeeld 'signify' = {id, secret}): Signify-portal > API Credentials (client ID + secret, eerst SAVE).
  Instellingen (gedeeld 'signify-instellingen', `STANDAARD`): e-mail van de ondertekenaar van Justdata (naam komt uit de
  contractdocumenten), volgorde, herinneringen, vervaldatum, kopie-ontvangers, standaardbericht.
- Versturen (`sa.sign.versturen`, sales = directie): de PDF's worden gemaakt zoals bij 'Documenten maken', maar met
  onzichtbare ankers boven de handtekeninglijnen (h_contractdocs_pdf.ANKER). /create-document-with-multiple (alle documenten in
  één envelop) en /set-document-details met shareAutomatically: ondertekenaars (klant en eventueel Justdata) met een
  SIGNATURE-veld per bestand via autoPlacementText op het anker, kopie-ontvangers als RECEIVE_SIGNED_COPY. Weigert Signify de
  automatische plaatsing, dan opnieuw zonder velden (de ondertekenaar zet de handtekening dan zelf); weigert het de extra
  details (taal, herinneringen), dan zonder. Lukt delen niet, dan blijft het een concept in Signify (status DRAFT, melding).
- Volgen: gedeeld 'signify-documenten' {documentId: {...}}. `controleren()` (achtergrond, vanuit meld.lijst, eens per 3 min)
  vraagt /get-documents-status voor alles wat nog loopt. FINISHED -> /download-document en /download-evidence-report, als
  bijlage bij de kans (anders het bedrijf) in Autotask, documenten op 'getekend' in de contractdocumenten. Eerst geclaimd
  (vers gelezen) zodat twee apps het niet dubbel doen. REJECTED/CANCELED -> stand + reden. Meldingen in de bel voor sales.
- Intrekken (/recall-document), verwijderen (/delete-document, alleen concept/ingetrokken/geweigerd), getekende versie
  downloaden naar Downloads/Contractdocumenten/<klant>.
NIET getest met een echte Signify-omgeving: autoPlacementText/-Alignment (waar het veld precies komt), veldmaten, de
taalcode in workflowLanguage. Alles wat Signify terugmeldt staat in het logboek ('Signify ...').
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie, is_sales

log = logging.getLogger('m365beheer')
API_URL = 'https://portal.signifyapp.com/integration-api/v2'
PORTAAL = 'https://portal.signifyapp.com'
SLEUTEL, INST, DOCS = 'signify', 'signify-instellingen', 'signify-documenten'
STANDAARD = {
    'justdataMail': '',          # e-mailadres van de ondertekenaar van Justdata (naam: contractdocumenten > gegevens van Justdata)
    'justdataTekent': True,      # Justdata tekent ook digitaal
    'paraaf': True,              # elke pagina parafeert iedere ondertekenaar (vakjes rechtsonder)
    'volgorde': 'klant',         # 'klant' = eerst de klant, dan Justdata; 'justdata' = eerst Justdata; 'tegelijk'
    'herinnering': 'EVERY2DAYS', # EVERYDAY, EVERY2DAYS, EVERYWEEK, NEVER
    'herinneringMax': 5,
    'verloopDagen': 30,          # 0 = geen vervaldatum
    'kopie': '',                 # e-mailadressen (komma's) die een getekende kopie krijgen
    'bericht': ('Beste {naam},\n\nHierbij ontvangt u de contractdocumenten van Justdata ter ondertekening: {documenten}. '
                'U kunt ze digitaal ondertekenen via de knop in deze e-mail.\n\nHeeft u vragen, neem dan gerust contact met ons op.'),
    'taal': 'nl',
}
VOLGORDES = {'klant': 'Eerst de klant, daarna Justdata', 'justdata': 'Eerst Justdata, daarna de klant', 'tegelijk': 'Tegelijk (in willekeurige volgorde)'}
HERINNERINGEN = {'EVERYDAY': 'Elke dag', 'EVERY2DAYS': 'Om de dag', 'EVERYWEEK': 'Elke week', 'NEVER': 'Geen herinneringen'}
STATUS_NL = {'DRAFT': 'concept (nog niet verstuurd)', 'SHARED': 'verstuurd, wacht op ondertekening', 'FINISHED': 'ondertekend', 'CANCELED': 'ingetrokken',
             'REJECTED': 'geweigerd', 'IMPORTED': 'geïmporteerd'}
ONTV_NL = {'PENDING': 'nog niet aan de beurt', 'PENDING_ON_USER': 'moet nog tekenen', 'FINISHED': 'getekend', 'REJECTED': 'geweigerd',
           'NO_ACTION_REQUIRED': 'geen actie nodig', 'NO_ACTION_REQUIRED_INTERRUPTED': 'gestopt'}
LOPEND = ('DRAFT', 'SHARED')
VELD = {'width': 200, 'height': 60}   # handtekeningveld (maten zoals in de voorbeelden van Signify)
PARAAF_VELD = {'width': 86, 'height': 32}   # paraaf = klein handtekeningveld (Signify kent geen apart paraaftype), op elk anker (ALL)
ELKE = 180
OPENEN = True          # testmodus: geen Verkenner openen
_S = requests.Session()
_TOKEN: dict = {}
_lock = threading.Lock()
# deze mogen zonder gevolgen nog een keer; al het andere (aanmaken, versturen, herinneren) nooit vanzelf herhalen
HERHAALBAAR = re.compile(r'^(get-|filter-|download-)')
_STAND = {'gestart': False, 'laatst': 0.0, 'bezig': False}


class GeenAntwoord(ApiFout):
    """Signify gaf geen antwoord op aanmaken of versturen: misschien is het wel gelukt. Nooit vanzelf herhalen (dan krijgt de klant het dubbel)."""


# ---------------------------------------------------------------- koppeling en verzoeken
def _sleutels() -> dict | None:
    w = GEDEELD.lees_raw(SLEUTEL, 300)
    try:
        d = json.loads(w) if w else None
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get('id') and d.get('secret') else None


def gekoppeld() -> bool:
    return bool(_sleutels())


def instellingen() -> dict:
    w = GEDEELD.lees_raw(INST, 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {**STANDAARD, **(d if isinstance(d, dict) else {})}


def _token(sl: dict, vers: bool = False) -> str:
    with _lock:
        if not vers and _TOKEN.get('id') == sl['id'] and _TOKEN.get('tot', 0) > time.time() + 120:
            return _TOKEN['token']
        try:
            r = _S.post(f'{API_URL}/authenticate', json={'clientId': sl['id'], 'clientSecret': sl['secret']},
                        headers={'Content-Type': 'application/json', 'X-Language': 'en'}, timeout=30)
        except requests.RequestException as e:
            raise ApiFout(f'Signify is niet bereikbaar ({str(e)[:100]}).') from e
        try:
            j = r.json()
        except ValueError:
            j = {}
        if r.status_code >= 400 or j.get('status') != 'SUCCESS' or not j.get('accessToken'):
            log.info('Signify authenticate: %s %s', r.status_code, (j.get('statusMessage') or r.text)[:200])
            raise ApiFout('Signify weigert de API-gegevens (' + str(j.get('statusMessage') or r.status_code) + '). Controleer client ID en client secret '
                          '(Signify-portal > API Credentials; vergeet niet op SAVE te drukken) en of het account een Enterprise-abonnement heeft.')
        _TOKEN.update(id=sl['id'], token=j['accessToken'], tot=time.time() + int(j.get('secondsBeforeTokenExpiration') or 3600))
        return _TOKEN['token']


def _req(op: str, body: dict, sl: dict | None = None, timeout: int = 90) -> dict:
    """POST naar een operatie; geeft het antwoord bij SUCCESS, anders ApiFout met de melding van Signify."""
    sl = sl or _sleutels()
    if not sl:
        raise ApiFout('Signify is nog niet gekoppeld (Instellingen > Signify).')
    r = None
    for poging in range(4):
        try:
            r = _S.post(f'{API_URL}/{op}', json=body, timeout=timeout,
                        headers={'Authorization': 'Bearer ' + _token(sl, vers=poging > 0 and r is not None and r.status_code == 401),
                                 'Content-Type': 'application/json', 'X-Language': 'en'})
        except requests.RequestException as e:
            from .h_autotask import _nooit_verstuurd
            if not HERHAALBAAR.match(op) and not _nooit_verstuurd(e):
                raise GeenAntwoord(f'Signify gaf geen antwoord ({type(e).__name__}). Misschien is het wel gelukt: kijk dat eerst na in Signify '
                                   'voordat je het opnieuw doet.') from e
            if poging < 2:
                time.sleep(1 + poging)
                continue
            raise ApiFout(f'Signify is niet bereikbaar ({str(e)[:100]}).') from e
        if r.status_code == 401 and poging == 0:
            continue
        if r.status_code == 429 and poging < 3:
            try:
                wacht = min(30, int(r.headers.get('Retry-After') or 5))
            except ValueError:
                wacht = 5
            time.sleep(wacht)
            continue
        break
    if r.status_code in (502, 503, 504) and not HERHAALBAAR.match(op):
        raise GeenAntwoord(f'Signify gaf geen antwoord ({r.status_code}). Misschien is het wel gelukt: kijk dat eerst na in Signify voordat je het opnieuw doet.',
                           r.status_code)
    try:
        j = r.json() if r.content else {}
    except ValueError:
        j = {}
    if r.status_code >= 400 or (isinstance(j, dict) and j.get('status') not in (None, 'SUCCESS')):
        melding = (j.get('statusMessage') if isinstance(j, dict) else '') or r.text[:200] or str(r.status_code)
        log.info('Signify %s: %s %s %s', op, r.status_code, (j.get('statusCode') if isinstance(j, dict) else '') or '', melding[:300])
        raise ApiFout(f'Signify: {melding}', r.status_code)
    return j if isinstance(j, dict) else {}


# ---------------------------------------------------------------- opslag van verstuurde enveloppen
def _alle(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(DOCS, 0 if vers else 30)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def _bijwerken(did, fn) -> dict:
    """Vers lezen, één envelop aanpassen (fn(rec) -> rec of None = weg) en met versie terugschrijven. Was een collega net eerder, dan
    opnieuw (fn kan dus vaker lopen): zo verwerken twee apps dezelfde getekende envelop niet allebei."""
    from .h_afwijkingen import muteer

    def doe(d: dict) -> dict:
        rec = d.get(str(did))
        nieuw = fn(dict(rec) if isinstance(rec, dict) else None)
        if nieuw is None:
            d.pop(str(did), None)
        else:
            d[str(did)] = nieuw
        grens = (datetime.now() - timedelta(days=800)).isoformat()   # heel oude afgeronde enveloppen opruimen
        for k in [k for k, v in d.items() if not isinstance(v, dict) or (v.get('status') not in LOPEND and str(v.get('sentAt') or '') < grens)]:
            d.pop(k)
        return nieuw or {}
    return muteer(DOCS, doe)


def _gebeurtenis(rec: dict, tekst: str, at: str | None = None) -> dict:
    """Regel in de tijdlijn (historie) van een envelop; dubbele regels worden overgeslagen."""
    ev = rec.setdefault('events', [])
    if not any(e.get('text') == tekst for e in ev[-6:]):
        ev.append({'at': at or datetime.now().isoformat(timespec='seconds'), 'text': tekst})
        rec['events'] = ev[-40:]
    return rec


def _wie(c: Ctx) -> str:
    try:
        a = c.staat.auth.account or {}
        return str(a.get('name') or a.get('username') or '')
    except Exception:  # noqa: BLE001
        return ''


def _mail_ok(m: str) -> bool:
    return bool(re.fullmatch(r'[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}', str(m or '').strip(), re.I))


# ---------------------------------------------------------------- instellingen en koppeling
@api('sa.sign.status')
def sa_sign_status(c: Ctx, b: dict) -> dict:
    from .h_contractdocs import instellingen as cd_inst
    _zet_auth(c)
    j = cd_inst()
    return {'configured': gekoppeld(), 'canEdit': is_directie(c.staat), 'settings': instellingen(), 'orders': VOLGORDES, 'reminders': HERINNERINGEN,
            'justdataName': j.get('ondertekenaar') or '', 'justdataFunction': j.get('functie') or '', 'portal': PORTAAL}


@api('sa.sign.keys.set')
def sa_sign_keys_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie koppelt Signify.')
    sl = {'id': str(b.get('id') or '').strip(), 'secret': str(b.get('secret') or '').strip()}
    if not sl['id'] or not sl['secret']:
        raise ApiFout('Vul client ID en client secret in.')
    _token(sl, vers=True)
    _req('filter-documents', {'page': 0, 'size': 1}, sl=sl)   # bewijst dat de API (Enterprise) bruikbaar is
    GEDEELD.schrijf_raw(SLEUTEL, json.dumps(sl))
    _TOKEN.clear()
    c.L('Signify gekoppeld (gedeeld).')
    return {'configured': True}


@api('sa.sign.keys.delete')
def sa_sign_keys_delete(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie ontkoppelt Signify.')
    GEDEELD.schrijf_raw(SLEUTEL, None)
    _TOKEN.clear()
    c.L('Signify ontkoppeld.')
    return {'configured': False}


@api('sa.sign.instellingen')
def sa_sign_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie wijzigt de Signify-instellingen.')
    nieuw = {k: v for k, v in (b.get('settings') or {}).items() if k in STANDAARD}
    if nieuw.get('justdataMail') and not _mail_ok(nieuw['justdataMail']):
        raise ApiFout('Het e-mailadres van de ondertekenaar van Justdata klopt niet.')
    if 'kopie' in nieuw:
        lijst = [m.strip() for m in re.split(r'[,;\s]+', str(nieuw['kopie'] or '')) if m.strip()]
        fout = [m for m in lijst if not _mail_ok(m)]
        if fout:
            raise ApiFout(f"Geen geldig e-mailadres: {', '.join(fout)}")
        nieuw['kopie'] = ', '.join(lijst)
    if nieuw.get('volgorde') not in (None, *VOLGORDES):
        raise ApiFout('Onbekende volgorde.')
    if nieuw.get('herinnering') not in (None, *HERINNERINGEN):
        raise ApiFout('Onbekende herinnering.')
    for k, lo, hi in (('herinneringMax', 0, 30), ('verloopDagen', 0, 365)):
        if k in nieuw:
            try:
                nieuw[k] = max(lo, min(hi, int(nieuw[k] or 0)))
            except (TypeError, ValueError):
                raise ApiFout('Vul een getal in.')  # noqa: B904
    from .h_afwijkingen import muteer
    muteer(INST, lambda d: d.update(nieuw))
    c.L('Signify-instellingen bijgewerkt.')
    return {'settings': instellingen()}


# ---------------------------------------------------------------- versturen
def _ontvangers(klant: dict, justdata: dict | None, kopie: list[str], n_bestanden: int, volgorde: str, met_velden, paraaf: bool = False) -> list[dict]:
    """met_velden: True = handtekening (en paraaf als `paraaf`), 'teken' = alleen handtekening, False = geen velden."""
    from .h_contractdocs_pdf import ANKER, PARAAF

    def velden(anker: str, wie: str) -> list[dict]:
        if not met_velden:
            return []
        uit = [{'fileNumber': i + 1, 'type': 'SIGNATURE', 'required': True, 'autoPlacementText': anker, 'autoPlacementAlignment': 'LEFT_TOP',
                'autoPlacementMatch': 'LAST', **VELD} for i in range(n_bestanden)]
        if paraaf and met_velden is True:
            uit += [{'fileNumber': i + 1, 'type': 'SIGNATURE', 'required': True, 'autoPlacementText': PARAAF[wie], 'autoPlacementAlignment': 'LEFT_TOP',
                     'autoPlacementMatch': 'ALL', **PARAAF_VELD} for i in range(n_bestanden)]
        return uit
    k = {'name': klant['name'], 'email': klant['email'], 'role': 'SIGNER', 'recipientContactType': 'EMAIL', 'possibleSignatureTypes': ['BASIC'],
         'recipientCode': 'klant', 'fields': velden(ANKER[1], 'klant')}
    if klant.get('mobile'):
        k['mobileNumber'] = klant['mobile']
    rij = [k]
    if justdata:
        jd = {'name': justdata['name'], 'email': justdata['email'], 'role': 'SIGNER', 'recipientContactType': 'EMAIL', 'possibleSignatureTypes': ['BASIC'],
              'recipientCode': 'justdata', 'fields': velden(ANKER[0], 'justdata')}
        rij = [jd, k] if volgorde == 'justdata' else [k, jd]
    rij += [{'name': m, 'email': m, 'role': 'RECEIVE_SIGNED_COPY', 'recipientContactType': 'EMAIL', 'recipientCode': f'kopie{i + 1}'} for i, m in enumerate(kopie)]
    if volgorde != 'tegelijk':
        for i, x in enumerate(r for r in rij if r['role'] == 'SIGNER'):
            x['orderNumber'] = i + 1
        for x in rij:
            if x['role'] != 'SIGNER':
                x['orderNumber'] = len([r for r in rij if r['role'] == 'SIGNER']) + 1
    return rij


def _toch_verstuurd(did: int) -> dict:
    """Geen antwoord op het versturen: bij Signify nakijken of de envelop toch de deur uit is (anders stuurt iemand hem nog een keer)."""
    try:
        stand = str((_status_ophalen([did]).get(str(did)) or {}).get('documentStatus') or '')
    except ApiFout as e:
        raise ApiFout(f'Signify gaf geen antwoord bij het versturen en is nu niet na te kijken ({str(e)[:120]}). Kijk eerst in Signify of de envelop is '
                      'verstuurd voordat je het opnieuw doet.') from e
    if stand in ('', 'DRAFT'):
        raise ApiFout('Signify gaf geen antwoord bij het versturen. De envelop staat als concept in Signify en is niet verstuurd: verwijder hem hier en verstuur opnieuw.')
    return {'documentStatus': stand}


def _delen(did: int) -> dict:
    try:
        return _req('share-document', {'documentId': did})
    except GeenAntwoord:
        return _toch_verstuurd(did)


def _trek_in(did: int, reden: str) -> None:
    """Envelop intrekken. Staat hij niet meer in Signify (daar verwijderd), dan valt er niets meer in te trekken: geen fout."""
    try:
        _req('recall-document', {'documentId': did, 'message': reden[:500]})
    except ApiFout as e:
        if 'not found' not in str(e).lower():
            raise


def _details(did: int, ontv_fn, inst: dict, bericht: str, klant_naam: str) -> tuple[dict, list[str]]:
    """set-document-details met terugval: eerst alles, dan zonder extra's, dan zonder automatische veldplaatsing."""
    extra = {'messageForRecipients': bericht[:2000], 'tags': ['Justdata', klant_naam[:60]]}
    if inst.get('herinnering') and inst['herinnering'] != 'NEVER':
        extra.update(remindersFrequencyType=inst['herinnering'], remindersMaxCount=int(inst.get('herinneringMax') or 5))
    if int(inst.get('verloopDagen') or 0) > 0:
        extra['expirationDate'] = (datetime.now(timezone.utc) + timedelta(days=int(inst['verloopDagen']))).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    if inst.get('taal'):
        extra['workflowLanguage'] = inst['taal']
    kaal = {'messageForRecipients': extra['messageForRecipients']}
    pogingen = [('alles', True, extra), ('zonder extra details', True, kaal), ('zonder paraaf', 'teken', kaal),
                ('zonder automatische handtekeningvelden', False, kaal)]
    opmerkingen, laatste = [], None
    for naam, velden, details in pogingen:
        body = {'documentId': did, 'workflowType': 'PARALLEL' if inst.get('volgorde') == 'tegelijk' else 'SERIAL', 'recipients': ontv_fn(velden),
                'additionalDetails': details, 'shareAutomatically': True}
        try:
            r = _req('set-document-details', body)
            if naam != 'alles':
                log.info('Signify: details gelukt %s (eerder: %s)', naam, laatste)
                opmerkingen.append('De handtekeningvelden konden niet automatisch worden geplaatst; de ondertekenaar plaatst de handtekening zelf.'
                                   if not velden else 'Signify nam de parafen per pagina niet over; alleen de handtekening staat klaar.' if velden == 'teken'
                                   else 'Herinneringen/vervaldatum/taal zijn niet overgenomen door Signify (standaard van het account).')
            return r, opmerkingen
        except GeenAntwoord:
            return _toch_verstuurd(did), opmerkingen
        except ApiFout as e:
            laatste = str(e)
            if e.status in (401, 403) or 'not found' in laatste.lower():
                raise
    raise ApiFout(f'{laatste}. Het document staat als concept in Signify; maak het daar af of verwijder het hier.')


@api('sa.sign.versturen')
def sa_sign_versturen(c: Ctx, b: dict) -> dict:
    from . import h_contractdocs as CD
    from .h_contractdocs_pdf import maak_pdf
    from .h_contractdocs_tekst import DOCUMENTEN
    _zet_auth(c)
    if not gekoppeld():
        raise ApiFout('Signify is nog niet gekoppeld (Instellingen > Signify).')
    cid = int(b['companyId'])
    kid = int(b['opportunityId']) if b.get('opportunityId') else None
    docs = [d for d in (b.get('docs') or []) if d in DOCUMENTEN]
    if not docs:
        raise ApiFout('Kies minstens een document.')
    inst = instellingen()
    data = CD._schoon(b.get('data') or {})
    j = CD.instellingen()
    mist = CD.ontbreekt(data, j, docs)
    if mist:
        raise ApiFout('Nog niet compleet: ' + '; '.join(m['label'] for m in mist) + '. Een concept kan niet ter ondertekening.')
    s = b.get('signer') or {}
    klant = {'name': str(s.get('name') or data.get('ondertekenaar') or '').strip(), 'email': str(s.get('email') or '').strip(), 'mobile': str(s.get('mobile') or '').strip()}
    if s.get('contactId'):
        klant['contactId'] = int(s['contactId'])
    if not klant['name'] or not _mail_ok(klant['email']):
        raise ApiFout('Vul naam en een geldig e-mailadres in van de ondertekenaar van de klant.')
    justdata = None
    if b.get('justdataSigns', inst.get('justdataTekent')):
        jn, jm = str(j.get('ondertekenaar') or '').strip(), str(inst.get('justdataMail') or '').strip()
        if not jn or not _mail_ok(jm):
            raise ApiFout('Justdata tekent mee, maar de naam (contractdocumenten > gegevens van Justdata) of het e-mailadres '
                          '(Instellingen > Signify) van de ondertekenaar ontbreekt.')
        if jm.lower() == klant['email'].lower():
            raise ApiFout('De ondertekenaar van de klant en van Justdata hebben hetzelfde e-mailadres.')
        justdata = {'name': jn, 'email': jm}
    kopie = [m.strip() for m in re.split(r'[,;\s]+', str(inst.get('kopie') or '')) if _mail_ok(m.strip())]
    kopie = [m for m in kopie if m.lower() not in {klant['email'].lower(), (justdata or {}).get('email', '').lower()}]
    CD._bewaar(cid, data, kans=kid, scherm=True)
    k, jj = dict(data), dict(j)
    klantnaam = k.get('naam') or b.get('company') or f'klant {cid}'
    bestanden, namen = [], []
    stempel = date.today().isoformat()
    paraaf = ('justdata', 'klant') if justdata else ('klant',)   # v2.104.13: altijd parafen op elke pagina behalve de laatste (handtekening)
    for i, key in enumerate(docs):
        doc = DOCUMENTEN[key][1](k, jj)
        naam = re.sub(r'[\\/:*?"<>|]+', '_', f"{doc['bestand']} {stempel}")
        bestanden.append({'fileNumber': i + 1, 'fileName': f'{naam}.pdf', 'extension': 'pdf', 'fileBase64': base64.b64encode(maak_pdf(doc, jj, anker=True, paraaf=paraaf)).decode()})
        namen.append(DOCUMENTEN[key][0])
    titel = (f"{namen[0]} - {k.get('kort') or klantnaam}" if len(docs) == 1 else f"Contractdocumenten {k.get('kort') or klantnaam}")[:300]
    nieuw = _req('create-document-with-multiple', {'documentName': titel, 'files': bestanden})
    did = int(nieuw.get('documentId') or 0)
    if not did:
        raise ApiFout('Signify gaf geen document-id terug.')
    bericht = str(b.get('message') or inst.get('bericht') or '').replace('{naam}', klant['name']).replace('{documenten}', ', '.join(namen)).replace('{klant}', klantnaam)
    rec = {'documentId': did, 'companyId': cid, 'company': klantnaam, 'opportunityId': kid, 'docs': docs, 'title': titel, 'sentBy': _wie(c),
           'sentAt': datetime.now().isoformat(timespec='seconds'), 'signer': klant, 'justdata': justdata, 'copy': kopie, 'status': 'DRAFT', 'recipients': [],
           'events': [{'at': datetime.now().isoformat(timespec='seconds'), 'text': f"Envelop aangemaakt door {_wie(c) or 'Justdata'}"}]}
    _bijwerken(did, lambda _: rec)   # eerst vastleggen: ook als delen mislukt staat het concept hier (verwijderen kan)
    opmerkingen = []
    try:
        r, opmerkingen = _details(did, lambda velden: _ontvangers(klant, justdata, kopie, len(bestanden), inst.get('volgorde') or 'klant', velden, bool(paraaf)),
                                  inst, bericht, klantnaam)
        status = r.get('documentStatus') or 'SHARED'
        if status == 'DRAFT':   # niet automatisch gedeeld: alsnog delen
            r = _delen(did)
            status = r.get('documentStatus') or 'SHARED'
    except ApiFout as e:
        fout = str(e)[:400]
        _bijwerken(did, lambda x: _gebeurtenis({**(x or rec), 'status': 'DRAFT', 'error': fout}, f'Versturen mislukt: {fout[:160]}'))
        CD._bewaar(cid, history={'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie(c), 'docs': docs, 'formats': ['signify'], 'concept': True, 'attached': False},
                   kans=kid)
        raise
    ontv = [{'id': x.get('id'), 'name': x.get('name'), 'email': x.get('email'), 'role': x.get('role'), 'status': x.get('status'), 'order': x.get('orderNumber')}
            for x in (r.get('recipients') or [])]
    wie_t = klant['name'] + (f" en {justdata['name']}" if justdata else '')
    try:   # de envelop is de deur uit: vanaf hier geen foutmelding meer, anders verstuurt iemand hem nog een keer
        _bijwerken(did, lambda x: _gebeurtenis({**(x or rec), 'status': status, 'recipients': ontv, 'error': '', 'notes': opmerkingen,
                                                'checkedAt': datetime.now().isoformat(timespec='seconds')}, f"Verstuurd ter ondertekening naar {wie_t}"))
    except ApiFout as e:
        log.info('Signify %s verstuurd, stand niet bewaard: %s', did, e)
        opmerkingen.append('De envelop is verstuurd, maar de stand kon net niet worden bewaard; die komt vanzelf goed. Verstuur hem niet nog eens.')
    if s.get('saveContact'):
        try:
            from . import h_autotask as A
            CD._contact_mail(A._at(), cid, {'name': klant['name'], 'email': klant['email'], 'contactId': s.get('contactId')})
        except ApiFout as e:
            log.info('Signify: contactpersoon bijwerken: %s', e)
    try:
        CD._bewaar(cid, history={'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie(c), 'docs': docs, 'formats': ['signify'], 'concept': False,
                                 'attached': False, 'signify': did}, kans=kid)
    except ApiFout as e:
        log.info('Signify %s verstuurd, historie niet bewaard: %s', did, e)
        opmerkingen.append('De envelop is verstuurd, maar staat nog niet in de lijst met versies van deze klant.')
    if b.get('replaces'):   # opnieuw versturen (v2.104.13): de oude envelop intrekken zodat er maar één te tekenen is
        oud = int(b['replaces'])
        try:
            if (_alle(vers=True).get(str(oud)) or {}).get('status') == 'SHARED':
                _trek_in(oud, 'Vervangen door een nieuwe versie die u net heeft ontvangen.')
            _bijwerken(oud, lambda r: _gebeurtenis({**r, 'status': 'CANCELED' if r.get('status') == 'SHARED' else r.get('status'), 'replacedBy': did},
                                                   f"Vervangen door een nieuwe envelop ({_wie(c) or 'Justdata'})") if r else None)
        except ApiFout as e:
            opmerkingen.append(f'De oude envelop kon niet worden ingetrokken: {e}. Trek die zelf in (Sales > Contractdocumenten).')
    wie = klant['name'] + (f" en {justdata['name']}" if justdata else '')
    c.L(f"Signify: {', '.join(namen)} voor {klantnaam} ter ondertekening verstuurd naar {wie}.")
    return {'documentId': did, 'status': status, 'statusText': STATUS_NL.get(status, status), 'notes': opmerkingen, 'title': titel}


# ---------------------------------------------------------------- overzicht, status, intrekken, verwijderen, downloaden
def _vorm(rec: dict) -> dict:
    ontv = rec.get('recipients') or []
    if not rec.get('events'):   # oudere enveloppen: tijdlijn afleiden uit wat bekend is
        ev = [{'at': rec.get('sentAt') or '', 'text': 'Verstuurd ter ondertekening' + (f" door {rec['sentBy']}" if rec.get('sentBy') else '')}]
        ev += [{'at': o.get('at') or '', 'text': f"{o.get('name')} heeft getekend" if o.get('status') == 'FINISHED' else f"{o.get('name')} weigerde"}
               for o in ontv if o.get('status') in ('FINISHED', 'REJECTED') and o.get('role') != 'RECEIVE_SIGNED_COPY']
        if rec.get('status') == 'CANCELED':
            ev.append({'at': rec.get('checkedAt') or '', 'text': 'Ingetrokken' + (f": {rec['cancelReason']}" if rec.get('cancelReason') else '')})
        if rec.get('archived'):
            ev.append({'at': rec['archived'].get('at') or '', 'text': 'Getekende versie en bewijs als bijlage in Autotask'})
        rec = {**rec, 'events': sorted(ev, key=lambda e: str(e.get('at') or ''))}
    return {**rec, 'statusText': STATUS_NL.get(rec.get('status'), rec.get('status') or ''),
            'recipients': [{**x, 'statusText': ONTV_NL.get(x.get('status'), x.get('status') or '')} for x in ontv]}


def _status_ophalen(ids: list[int]) -> dict:
    uit = {}
    for i in range(0, len(ids), 50):
        r = _req('get-documents-status', {'documentIds': ids[i:i + 50]})
        for x in r.get('documentsStatus') or []:
            if isinstance(x, dict):
                uit[str(x.get('documentId'))] = x
    return uit


def _verwerk_status(stand: dict) -> list[str]:
    """Statussen in de gedeelde lijst zetten; geeft de ids die net klaar (FINISHED) zijn."""
    klaar = []
    for did, x in stand.items():
        nieuw = x.get('documentStatus')
        ontv = [{'id': y.get('id'), 'name': y.get('name'), 'email': y.get('email'), 'status': y.get('status'), 'message': y.get('message') or '',
                 'at': y.get('actionTime') or ''} for y in (x.get('recipientsStatus') or [])]

        def zet(rec, nieuw=nieuw, ontv=ontv, x=x):
            if not rec:
                return None
            oud = {str(o.get('id')): o for o in rec.get('recipients') or []}
            for o in ontv:   # rol en volgorde uit de eerdere details bewaren
                o.update({k: v for k, v in (oud.get(str(o['id'])) or {}).items() if k in ('role', 'order') and v is not None})
                was = (oud.get(str(o['id'])) or {}).get('status')
                if o.get('role') != 'RECEIVE_SIGNED_COPY' and o.get('status') != was:
                    if o.get('status') == 'FINISHED':
                        _gebeurtenis(rec, f"{o.get('name')} heeft getekend", o.get('at') or None)
                    elif o.get('status') == 'REJECTED':
                        _gebeurtenis(rec, f"{o.get('name')} weigerde" + (f": {o.get('message')}" if o.get('message') else ''), o.get('at') or None)
                    elif o.get('status') == 'PENDING_ON_USER':
                        _gebeurtenis(rec, f"{o.get('name')} is aan de beurt om te tekenen")
            if nieuw and nieuw != rec.get('status'):
                if nieuw == 'FINISHED':
                    _gebeurtenis(rec, 'Alles getekend: Go')
                elif nieuw == 'CANCELED':
                    _gebeurtenis(rec, 'Ingetrokken')
                elif nieuw == 'EXPIRED':
                    _gebeurtenis(rec, 'Verlopen zonder alle handtekeningen')
            rec.update(status=nieuw or rec.get('status'), recipients=ontv or rec.get('recipients') or [], changedAt=x.get('documentStatusChangeTime') or rec.get('changedAt'),
                       checkedAt=datetime.now().isoformat(timespec='seconds'))
            weiger = next((o for o in ontv if o.get('status') == 'REJECTED'), None)
            if weiger:
                rec['rejectedBy'], rec['rejectReason'] = weiger.get('name') or '', weiger.get('message') or ''
            return rec
        rec = _bijwerken(did, zet)
        _naar_offerte(rec)
        if rec and rec.get('status') == 'FINISHED' and not rec.get('archived'):
            klaar.append(did)
    return klaar


def _naar_offerte(rec: dict | None) -> None:
    """Envelop van een werkofferte (offerId): stand ook op de offerte zetten (h_offerteverzend)."""
    if rec and rec.get('offerId'):
        try:
            from .h_offerteverzend import signify_bijgewerkt
            signify_bijgewerkt(rec)
        except Exception as e:  # noqa: BLE001 - de envelop zelf is bijgewerkt
            log.info('Signify %s: stand op de offerte zetten: %s', rec.get('documentId'), e)


def _archiveren(did: str, wie: str = 'app') -> dict:
    """Getekende documenten en bewijsrapport als bijlage in Autotask; documenten 'getekend' in de contractdocumenten."""
    from . import h_autotask as A
    from . import h_contractdocs as CD
    import uuid
    nu, mijn = datetime.now(), uuid.uuid4().hex[:8]

    def claim(rec):
        if not rec or rec.get('archived'):
            return rec
        bezig = rec.get('archiving') or {}
        if bezig and str(bezig.get('at') or '') > (nu - timedelta(minutes=10)).isoformat():
            return rec
        rec['archiving'] = {'by': wie, 'at': nu.isoformat(timespec='seconds'), 'id': mijn}
        return rec
    rec = _bijwerken(did, claim)
    if not rec or rec.get('archived') or (rec.get('archiving') or {}).get('id') != mijn:
        return rec
    fouten = []
    bestanden = []
    try:
        for x in _req('download-document', {'documentId': int(did)}, timeout=180).get('documents') or []:
            if x.get('base64'):
                naam = str(x.get('fileName') or f'document {did}.pdf')
                if not naam.lower().endswith('.pdf'):
                    naam += '.pdf'
                bestanden.append((re.sub(r'\.pdf$', ' (getekend).pdf', naam, flags=re.I), base64.b64decode(x['base64'])))
        if not bestanden:   # niets ontvangen is niet verwerkt: later opnieuw
            raise ApiFout('Signify gaf het getekende document nog niet terug. De app probeert het vanzelf opnieuw.')
        bewijs = _req('download-evidence-report', {'documentId': int(did)}, timeout=180)
        if bewijs.get('base64'):
            bestanden.append((f"Bewijs van ondertekening - {str(rec.get('company') or '').rstrip('. ')}.pdf", base64.b64decode(bewijs['base64'])))
    except ApiFout as e:
        fout = str(e)[:300]
        _bijwerken(did, lambda r: {**r, 'archiving': None, 'archiveError': fout} if r else None)
        raise
    try:
        at = A._at()
        for naam, inhoud in bestanden:
            try:
                CD._bijlage(at, int(rec['companyId']), rec.get('opportunityId'), naam, inhoud)
            except ApiFout as e:
                fouten.append(f'{naam}: {e}')
    except ApiFout as e:
        fouten.append(str(e))
    getekend_door = ', '.join(o.get('name') or '' for o in rec.get('recipients') or [] if o.get('status') == 'FINISHED' and o.get('name'))
    from .h_contractdocs_itglue import _getekend_door, opslaan_achtergrond
    opslaan_achtergrond(f's:{did}', str(rec.get('company') or ''), bestanden, 'getekend', _getekend_door(rec))   # ook in IT Glue
    for key in rec.get('docs') or []:
        try:
            CD._bewaar(int(rec['companyId']), signed=(key, {'at': nu.strftime('%d-%m-%Y'), 'by': f"Signify ({getekend_door})" if getekend_door else 'Signify',
                                                           'signify': int(did)}), kans=rec.get('opportunityId'))
        except Exception as e:  # noqa: BLE001
            fouten.append(str(e)[:120])
    if fouten:
        log.info('Signify %s: getekend, maar niet alles in Autotask: %s', did, '; '.join(fouten)[:400])
    else:
        log.info('Signify %s: getekend, %d bestand(en) als bijlage in Autotask (%s).', did, len(bestanden), rec.get('company'))
    return _bijwerken(did, lambda r: _gebeurtenis({**r, 'archiving': None, 'archived': {'at': nu.isoformat(timespec='seconds'), 'files': [n for n, _ in bestanden],
                                                                                        'errors': fouten}, 'finishedAt': r.get('finishedAt') or nu.isoformat(timespec='seconds')},
                                                   'Getekende versie en bewijs als bijlage in Autotask' if not fouten else 'Getekend; niet alles kwam in Autotask') if r else None)


def controleren(wie: str = 'app', alles: bool = False) -> dict:
    """Status van alles wat loopt bijwerken en getekende enveloppen verwerken."""
    if not gekoppeld():
        return {'checked': 0, 'finished': 0}
    d = _alle(vers=True)
    ids = [int(k) for k, v in d.items() if v.get('status') in LOPEND or (alles and v.get('status') == 'FINISHED' and not v.get('archived'))]
    klaar = _verwerk_status(_status_ophalen(ids)) if ids else []
    klaar += [k for k, v in d.items() if v.get('status') == 'FINISHED' and not v.get('archived') and k not in klaar]
    n = 0
    for did in klaar:
        try:
            if (_archiveren(did, wie) or {}).get('archived'):
                n += 1
        except ApiFout as e:
            log.info('Signify %s: getekend, verwerken mislukt: %s', did, e)
    _STAND['laatst'] = time.time()
    return {'checked': len(ids), 'finished': n}


def start() -> None:
    """Bewaker (vanuit meld.lijst, dus alleen met Justdata-login): eens per 3 minuten."""
    with _lock:
        if _STAND['gestart']:
            return
        _STAND['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='signify').start()
    from .h_contractdocs_itglue import inhalen
    inhalen()


def _lus() -> None:
    time.sleep(30)
    while True:
        try:
            if gekoppeld() and any(v.get('status') in LOPEND or (v.get('status') == 'FINISHED' and not v.get('archived')) for v in _alle().values()):
                controleren()
        except Exception as e:  # noqa: BLE001
            log.info('Signify bewaker: %s', e)
        time.sleep(ELKE)


@api('sa.sign.lijst')
def sa_sign_lijst(c: Ctx, b: dict) -> dict:
    """Enveloppen van een klant (companyId) of alle; met vers=true eerst de status bij Signify ophalen."""
    _zet_auth(c)
    if not gekoppeld():
        return {'configured': False, 'items': []}
    cid = b.get('companyId')
    if b.get('fresh'):
        try:
            controleren(_wie(c), alles=True)
        except ApiFout as e:
            log.info('Signify vernieuwen: %s', e)
    items = [_vorm(v) for v in _alle(vers=bool(b.get('fresh'))).values() if cid in (None, '') or str(v.get('companyId')) == str(cid)]
    items.sort(key=lambda x: str(x.get('sentAt') or ''), reverse=True)
    from .rechten import is_directie
    return {'configured': True, 'items': items, 'portal': PORTAAL, 'canForce': is_directie(c.staat)}


HERINNER = ('send-reminder', 'remind-recipients', 'resend-notification')   # niet openbaar gedocumenteerd: geprobeerd, werkende onthouden
_HERINNER: dict = {}


@api('sa.sign.herinneren')
def sa_sign_herinneren(c: Ctx, b: dict) -> dict:
    """Herinnering aan wie nog moet tekenen (v2.104.13). Eerst via Signify (de API documenteert geen herinnering: varianten in
    HERINNER, de werkende wordt onthouden en gelogd). Lukt dat niet, dan een eigen e-mail namens de medewerker aan iedere ondertekenaar
    die nog aan de beurt is, met de vraag de e-mail van Signify te openen (de link naar het tekenen zit alleen in die mail)."""
    from . import h_contractdocs as CD
    from . import h_mail as M
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie sturen herinneringen.')
    did = int(b['documentId'])
    rec = _alle(vers=True).get(str(did)) or {}
    if rec.get('status') != 'SHARED':
        raise ApiFout('Deze envelop wacht niet (meer) op een handtekening.')
    wacht = [o for o in rec.get('recipients') or [] if o.get('status') == 'PENDING_ON_USER' and o.get('role') != 'RECEIVE_SIGNED_COPY'] or \
        ([rec['signer']] if rec.get('signer') and not any(o.get('status') == 'FINISHED' and o.get('email') == rec['signer'].get('email') for o in rec.get('recipients') or []) else [])
    via = ''
    for ep in ([_HERINNER['ep']] if _HERINNER.get('ep') else []) + [e for e in HERINNER if e != _HERINNER.get('ep')]:
        try:
            _req(ep, {'documentId': did})
            _HERINNER['ep'] = ep
            via = 'signify'
            log.info('Signify herinnering via %s gelukt', ep)
            break
        except GeenAntwoord:   # misschien al verstuurd: dan niet ook nog een eigen e-mail erachteraan
            raise ApiFout('Signify gaf geen antwoord; de herinnering is misschien wel verstuurd. Kijk het na in de Signify-portal voordat je er nog een stuurt.') from None
        except ApiFout as e:
            log.info('Signify herinnering via %s: %s', ep, str(e)[:200])
    if not via:
        if not wacht:
            raise ApiFout('Signify stuurt geen herinnering via de API en de app weet niet wie nog moet tekenen. Stuur de herinnering vanuit de Signify-portal.')
        van = M.afzender(c.staat)
        wacht = [o for o in wacht if _mail_ok(o.get('email'))]
        if not wacht:
            raise ApiFout('Er is geen herinnering gestuurd: van de ondertekenaar is geen geldig e-mailadres bekend. Stuur de herinnering vanuit de Signify-portal.')
        for o in wacht:
            datum = '-'.join(reversed(str(rec.get('sentAt') or '')[:10].split('-')))
            tekst = (f"Beste {str(o.get('name') or '').split(' ')[0] or 'relatie'},\n\nOp {datum} "
                     f"stuurden we je via Signify '{rec.get('title')}' ter ondertekening. We hebben je handtekening nog niet ontvangen.\n\n"
                     f"Je vindt de uitnodiging in je mailbox: een e-mail van Signify (kijk ook bij ongewenste e-mail). Via de knop in die e-mail "
                     f"kun je de documenten lezen en digitaal ondertekenen. Kun je de e-mail niet vinden, laat het ons weten, dan sturen we hem opnieuw.\n\n"
                     f"Met vriendelijke groet,\n{_wie(c)}\nJustdata")
            M.verstuur(van, [o['email']], f"Herinnering: {rec.get('title')} ter ondertekening", M.opmaak('Herinnering', f"{rec.get('title')} wacht op je handtekening.", tekst=tekst))
        via = 'mail'
    namen = ', '.join(o.get('name') or o.get('email') or '' for o in wacht) or 'de ondertekenaar'
    try:
        _bijwerken(did, lambda r: _gebeurtenis({**r, 'reminders': [*(r.get('reminders') or []), {'at': datetime.now().isoformat(timespec='seconds'), 'by': _wie(c), 'via': via}]},
                                               f"Herinnering aan {namen} ({'via Signify' if via == 'signify' else 'per e-mail'}) door {_wie(c) or 'Justdata'}") if r else None)
    except ApiFout as e:   # de herinnering is de deur uit
        raise ApiFout(f'De herinnering aan {namen} is verstuurd, maar de app kon dat niet vastleggen: {str(e)[:160]} Stuur hem niet nog eens.', e.status) from e
    try:
        if rec.get('companyId'):
            CD._bewaar(int(rec['companyId']), status=(rec.get('docs') or [], {'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie(c), 'kind': 'herinnerd',
                                                                              'via': 'signify', 'note': f"aan {namen}" + ('' if via == 'signify' else ' (eigen e-mail)')}),
                       kans=rec.get('opportunityId'))
    except Exception as e:  # noqa: BLE001
        log.info('Signify herinnering in de historie: %s', e)
    c.L(f"Signify: herinnering voor '{rec.get('title')}' aan {namen}.")
    return {'ok': True, 'via': via, 'to': namen}


@api('sa.sign.intrekken')
def sa_sign_intrekken(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    did = int(b['documentId'])
    reden = str(b.get('message') or '').strip() or 'Ingetrokken door Justdata.'
    if (_alle(vers=True).get(str(did)) or {}).get('status') == 'FINISHED':
        raise ApiFout('Dit document is al getekend en kan niet meer worden ingetrokken.')
    _trek_in(did, reden)
    rec = _bijwerken(did, lambda r: _gebeurtenis({**r, 'status': 'CANCELED', 'canceledBy': _wie(c), 'cancelReason': reden, 'checkedAt': datetime.now().isoformat(timespec='seconds')},
                                                 f"Ingetrokken door {_wie(c) or 'Justdata'}: {reden}") if r else None)
    _naar_offerte(rec)
    c.L(f'Signify: document {did} ingetrokken.')
    return {'ok': True}


def weghalen(c: Ctx, did: int, reden: str = '', force: bool = False) -> dict:
    """Envelop weghalen uit de app EN uit Signify. Nog verstuurd (wacht op ondertekening): eerst intrekken, zodat de ondertekenaar
    bericht krijgt en niet meer kan tekenen. Getekend: alleen met force (directie); de getekende versie in Autotask blijft staan."""
    rec = _alle(vers=True).get(str(did)) or {}
    if rec.get('status') == 'FINISHED' and not force:
        raise ApiFout('Dit document is getekend: dat is het bewijs van de afspraken en blijft bewaard. Alleen de directie kan het toch weghalen.')
    reden = reden or 'Ingetrokken door Justdata; er volgt zo nodig een nieuwe versie.'
    if rec.get('status') == 'SHARED':
        _trek_in(did, reden)
    try:
        _req('delete-document', {'documentId': did, 'message': reden[:500]})
    except ApiFout as e:
        if 'not found' not in str(e).lower() and 'deleted' not in str(e).lower():
            raise
    _bijwerken(did, lambda r: None)
    try:
        from . import h_contractdocs as CD
        if rec.get('companyId'):
            CD._bewaar(int(rec['companyId']), history={'at': datetime.now().isoformat(timespec='minutes'), 'by': _wie(c), 'docs': rec.get('docs') or [],
                                                       'formats': ['signify-weg'], 'concept': False, 'attached': False,
                                                       'removed': {'title': rec.get('title'), 'status': rec.get('status'), 'reason': reden}},
                       kans=rec.get('opportunityId'))
    except Exception as e:  # noqa: BLE001 - historie is extra
        log.info('Signify weghalen: historie bijwerken: %s', e)
    c.L(f"Signify: '{rec.get('title') or did}' weggehaald (ook in Signify).")
    return {'ok': True, 'was': rec.get('status')}


@api('sa.sign.verwijderen')
def sa_sign_verwijderen(c: Ctx, b: dict) -> dict:
    from .rechten import is_directie
    _zet_auth(c)
    force = bool(b.get('force'))
    if force and not is_directie(c.staat):
        raise ApiFout('Alleen de directie haalt een getekend document weg.')
    return weghalen(c, int(b['documentId']), str(b.get('message') or '').strip(), force)


def _schrijf(map_, naam: str, inhoud: bytes) -> str:
    """Bestand wegschrijven; staat hetzelfde bestand nog open in een PDF-lezer, dan onder een andere naam."""
    try:
        (map_ / naam).write_bytes(inhoud)
    except PermissionError:
        naam = re.sub(r'(\.\w+)?$', lambda m: f' {datetime.now():%H%M%S}{m[0]}', naam, count=1)
        (map_ / naam).write_bytes(inhoud)
    return naam


@api('sa.sign.downloaden')
def sa_sign_downloaden(c: Ctx, b: dict) -> dict:
    from .h_contractdocs import _map
    from .h_rapport import _openen
    _zet_auth(c)
    did = int(b['documentId'])
    rec = _alle().get(str(did)) or {}
    map_ = _map(str(rec.get('company') or 'klant'))
    namen = []
    for x in _req('download-document', {'documentId': did}, timeout=180).get('documents') or []:
        if x.get('base64'):
            naam = re.sub(r'[\\/:*?"<>|]+', '_', str(x.get('fileName') or f'document {did}.pdf'))
            if rec.get('status') == 'FINISHED':
                naam = re.sub(r'(\.pdf)?$', ' (getekend).pdf', naam, count=1, flags=re.I)
            namen.append(_schrijf(map_, naam, base64.b64decode(x['base64'])))
    if not namen:
        raise ApiFout('Signify gaf geen document terug. Probeer het later opnieuw of open het in Signify.')
    if rec.get('status') == 'FINISHED':
        bewijs = _req('download-evidence-report', {'documentId': did}, timeout=180)
        if bewijs.get('base64'):
            namen.append(_schrijf(map_, f'Bewijs van ondertekening {did}.pdf', base64.b64decode(bewijs['base64'])))
    if OPENEN:
        _openen(map_)
    return {'folder': str(map_), 'files': namen}


@api('sa.sign.verwerken')
def sa_sign_verwerken(c: Ctx, b: dict) -> dict:
    """Getekend document (opnieuw) in Autotask zetten, bijv. na een fout."""
    _zet_auth(c)
    did = str(int(b['documentId']))
    was = _alle(vers=True).get(did)
    if not was:
        raise ApiFout('Deze envelop staat niet (meer) in de app.')
    if was.get('status') != 'FINISHED':   # nooit een document als 'getekend' bewaren dat nog niet getekend is
        raise ApiFout('Dit document is nog niet door iedereen getekend. Klik op Vernieuwen om de stand op te halen.')
    _bijwerken(did, lambda r: {**r, 'archived': None, 'archiving': None} if r else None)
    rec = _archiveren(did, _wie(c))
    return {'item': _vorm(rec) if rec else None}


# ---------------------------------------------------------------- meldingen (bel) voor sales
def meldingen(staat) -> list[dict]:
    if not is_sales(staat) or not gekoppeld():
        return []
    start()
    grens = (datetime.now() - timedelta(days=7)).isoformat()
    uit = []
    for v in _alle().values():
        did = v.get('documentId')
        if v.get('status') == 'FINISHED' and str(v.get('finishedAt') or v.get('checkedAt') or '') >= grens:
            fout = (v.get('archived') or {}).get('errors')
            uit.append({'id': f'sign-af-{did}', 'kind': 'signify', 'go': 'bedrijf', 'companyId': v.get('companyId'), 'at': v.get('finishedAt') or '',
                        'title': f"Ondertekend: {v.get('title')}", 'text': ('Getekend door ' + ', '.join(o.get('name') or '' for o in v.get('recipients') or [] if o.get('status') == 'FINISHED'))
                        + ('; staat als bijlage in Autotask' if v.get('archived') and not fout else '; nog niet (helemaal) in Autotask, zie het bedrijf')})
        elif v.get('status') == 'REJECTED' and str(v.get('checkedAt') or '') >= grens:
            uit.append({'id': f'sign-weg-{did}', 'kind': 'signify', 'go': 'bedrijf', 'companyId': v.get('companyId'), 'at': v.get('checkedAt') or '', 'urgent': True,
                        'title': f"Geweigerd: {v.get('title')}", 'text': f"{v.get('rejectedBy') or 'De ondertekenaar'}: {v.get('rejectReason') or 'geen reden opgegeven'}"})
        elif v.get('status') == 'DRAFT' and v.get('error') and str(v.get('sentAt') or '') >= grens:
            uit.append({'id': f'sign-concept-{did}', 'kind': 'signify', 'go': 'bedrijf', 'companyId': v.get('companyId'), 'at': v.get('sentAt') or '', 'urgent': True,
                        'title': f"Niet verstuurd: {v.get('title')}", 'text': v.get('error')[:200]})
    return uit
