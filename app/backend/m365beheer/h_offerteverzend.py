"""Werkofferte naar de klant sturen (v2.120): per e-mail of ter ondertekening via Signify, net als de contractdocumenten.

- `oa.verzend.opties {id}`: contactpersonen van de klant (Autotask), stand Signify, standaardteksten en alle verzendingen.
- `oa.versturen {id, via: mail|signify, to: {name, email, contactId, mobile, saveContact}, message, justdataSigns, replaces}`:
  de PDF (bij Signify met onzichtbare ankers en parafen, h_offerteaanvraag_pdf) gaat naar de gekozen persoon. Elke verzending
  komt in `o['sends']` (id, via, to, at, by, documentId, status, reminders) en de historie; de eerste verzending zet de offerte
  op 'verstuurd' (notitie in Autotask, mail aan de aanvrager). De verstuurde PDF komt ook als bijlage bij de kans (anders de
  klant) in Autotask. `replaces` = opnieuw versturen: een lopende Signify-envelop wordt ingetrokken, een e-mail vervalt.
- Signify-enveloppen staan in de gedeelde lijst van h_signify ('signify-documenten', met offerId), zodat de bewaker de status
  volgt en de getekende versie + bewijs als bijlage in Autotask zet (`_archiveren`). `signify_bijgewerkt(rec)` (vanuit
  h_signify) zet de stand op de offerte: getekend -> `o['signed']` en actiepunt 'akkoord uitvoeren' (uitvoeren vraagt de
  rechten van een medewerker, dus één klik in de app), geweigerd -> `o['signRejected']`; sales en de aanvrager krijgen mail.
- `oa.verzend.herinneren {id, sendId}` (Signify via sa.sign.herinneren, e-mail = opnieuw met de PDF en een herinnering),
  `oa.verzend.intrekken {id, sendId, message}` (Signify-envelop intrekken; geen lopende verzending meer = terug naar
  'in_behandeling'), `oa.verzending {id, fresh}` (stand, met fresh eerst bij Signify ophalen).
NIET getest met een echte Signify-omgeving (zelfde API-aanroepen als de contractdocumenten).
"""
from __future__ import annotations

import base64
import logging
import re
import threading
import uuid
from datetime import datetime

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
VIA_NL = {'mail': 'per e-mail', 'signify': 'via Signify', 'handmatig': 'zelf verstuurd'}


def _oa():
    from . import h_offerteaanvraag as OA
    return OA


def _pdf(o: dict, signify: bool = False, paraaf: tuple = ()) -> tuple[str, bytes]:
    OA = _oa()
    from .h_offerteaanvraag_pdf import maak_pdf
    veilig = re.sub(r'[^\w\- ]+', '', str(o.get('company') or 'klant')).strip().replace(' ', '-') or 'klant'
    return f"Offerte-{o['nr']}-{veilig}.pdf", maak_pdf(o, OA.totalen(o), False, anker=signify, paraaf=paraaf)


def _contacten(cid) -> list[dict]:
    from . import h_autotask as A
    try:
        cs = A._at().query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': int(cid)}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                           ['id', 'firstName', 'lastName', 'title', 'emailAddress', 'primaryContact'], 200)
    except (ApiFout, TypeError, ValueError) as e:
        log.info('Offerte versturen: contactpersonen: %s', e)
        return []
    uit = [{'id': c.get('id'), 'naam': f"{c.get('firstName') or ''} {c.get('lastName') or ''}".strip(), 'rol': str(c.get('title') or ''),
            'email': str(c.get('emailAddress') or ''), 'primary': bool(c.get('primaryContact'))} for c in cs]
    uit = [x for x in uit if x['naam']]
    uit.sort(key=lambda x: (not x['primary'], x['naam'].lower()))
    return uit


def _sends(o: dict) -> list[dict]:
    """Verzendingen met de actuele stand uit Signify (statusText, ontvangers, historie, archief)."""
    from . import h_signify as S
    alle = S._alle() if any(x.get('documentId') for x in o.get('sends') or []) else {}
    uit = []
    for x in reversed(o.get('sends') or []):
        y = dict(x)
        if x.get('documentId'):
            rec = alle.get(str(x['documentId']))
            if rec:
                v = S._vorm(rec)
                y.update(status=v.get('status'), statusText=v.get('statusText'), recipients=v.get('recipients') or [], events=v.get('events') or [],
                         archived=v.get('archived'), rejectedBy=v.get('rejectedBy'), rejectReason=v.get('rejectReason'), error=v.get('error') or '',
                         notes=v.get('notes') or [])
            else:
                y.setdefault('statusText', 'niet meer in Signify')
        else:
            y['statusText'] = {'verstuurd': 'verstuurd, wacht op reactie', 'akkoord': 'akkoord van de klant', 'vervangen': 'vervangen door een nieuwere verzending',
                               'ingetrokken': 'ingetrokken'}.get(x.get('status'), x.get('status') or '')
        uit.append(y)
    return uit


def _actief(x: dict) -> bool:
    return x.get('status') in ('verstuurd', 'SHARED', 'DRAFT')


@api('oa.verzend.opties')
def oa_verzend_opties(c: Ctx, b: dict) -> dict:
    from . import h_signify as S
    from .h_contractdocs import instellingen as cd_inst
    OA = _oa()
    _zet_auth(c)
    OA._eis_sales(c)
    o = OA._zoek(OA._stand(), b.get('id'))
    j = cd_inst()
    inst = S.instellingen()
    van = OA._mail(c)
    return {'contacts': _contacten(o.get('companyId')) if o.get('companyId') not in (None, '') else [],
            'contactId': o.get('contactId'), 'contactName': __import__('m365beheer.h_offerteaanvraag', fromlist=['x']).contact_naam(o.get('contactName')), 'from': van,
            'signify': {'configured': S.gekoppeld(), 'justdataSigns': bool(inst.get('justdataTekent')), 'justdataName': j.get('ondertekenaar') or '',
                        'justdataMail': inst.get('justdataMail') or '', 'order': S.VOLGORDES.get(inst.get('volgorde') or 'klant', '')},
            'mailText': _mailtekst(o, '{naam}', van, OA._ik(c)['name']), 'signText': _signtekst(o, '{naam}'),
            'sends': _sends(o)}


def _mailtekst(o: dict, naam: str, van: str, door: str, herinnering: bool = False) -> str:
    voor = str(naam or '').split(' ')[0] or 'relatie'
    if herinnering:
        return (f"Beste {voor},\n\nOnlangs stuurden we je onze offerte {o['nr']} ({o.get('title') or ''}). We hebben nog geen reactie ontvangen. "
                f"Voor het gemak sturen we de offerte nogmaals mee.\n\nGa je akkoord? Stuur de offerte dan ondertekend terug of laat het ons weten "
                f"door te antwoorden op deze e-mail. Heb je vragen, neem gerust contact op.\n\nMet vriendelijke groet,\n{door}\nJustdata")
    return (f"Beste {voor},\n\nIn de bijlage vind je onze offerte {o['nr']} voor {o.get('title') or 'de gevraagde werkzaamheden'}.\n\n"
            f"Ga je akkoord? Stuur de offerte dan ondertekend terug of laat het ons weten door te antwoorden op deze e-mail ({van}). "
            f"Heb je vragen, neem gerust contact op.\n\nMet vriendelijke groet,\n{door}\nJustdata")


def _signtekst(o: dict, naam: str) -> str:
    return (f"Beste {str(naam or '').split(' ')[0] or 'relatie'},\n\nHierbij ontvangt u onze offerte {o['nr']} ({o.get('title') or ''}) ter ondertekening. "
            f"U kunt de offerte digitaal ondertekenen via de knop in deze e-mail; daarmee gaat u akkoord en gaan wij voor u aan de slag.\n\n"
            f"Heeft u vragen, neem dan gerust contact met ons op.")


def _vind_send(o: dict, sid) -> dict:
    x = next((s for s in o.get('sends') or [] if s.get('id') == str(sid)), None)
    if not x:
        raise ApiFout('Deze verzending bestaat niet (meer).')
    return x


def _bijlage_autotask(o: dict, naam: str, data: bytes) -> None:
    def werk():
        from . import h_autotask as A
        from .h_contractdocs import _bijlage
        try:
            _bijlage(A._at(), int(o['companyId']), int(o['opportunityId']) if o.get('opportunityId') else None, naam, data)
        except Exception as e:  # noqa: BLE001 - de verzending zelf is gelukt
            log.info('Offerte %s: PDF als bijlage in Autotask: %s', o.get('nr'), e)
    if o.get('companyId') not in (None, ''):
        threading.Thread(target=werk, daemon=True, name='offerte-bijlage').start()


@api('oa.versturen')
def oa_versturen(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from . import h_mail as M
    from . import h_signify as S
    from .h_contractdocs import _contact_mail
    from .h_contractdocs import instellingen as cd_inst
    OA = _oa()
    _zet_auth(c)
    OA._eis_sales(c)
    ik = OA._ik(c)
    via = b.get('via')
    if via not in ('mail', 'signify'):
        raise ApiFout('Kies per e-mail of via Signify.')
    aan = b.get('to') or {}
    klant = {'name': str(aan.get('name') or '').strip()[:120], 'email': str(aan.get('email') or '').strip()[:200]}
    if aan.get('contactId'):
        klant['contactId'] = int(aan['contactId'])
    if not klant['name'] or not M.ADRES.match(klant['email']):
        raise ApiFout('Kies de contactpersoon van de klant (naam en een geldig e-mailadres).')
    o = OA._zoek(OA._stand(True), b.get('id'))
    if o['status'] not in ('in_behandeling', 'verstuurd') or o.get('execution'):
        raise ApiFout(f"De offerte staat op '{OA.STATUS.get(o['status'])}' en kan nu niet naar de klant.")
    OA._controleer(o)   # regels, prijzen en bij arbeid de keuze vaste prijs/nacalculatie
    van = M.afzender(c.staat)
    nu = datetime.now().isoformat(timespec='seconds')
    send = {'id': uuid.uuid4().hex[:10], 'via': via, 'to': klant, 'at': nu, 'by': ik['name'], 'status': 'verstuurd', 'reminders': []}
    opmerkingen: list[str] = []
    bericht = str(b.get('message') or '').strip()
    if str(b.get('own') or '').strip():   # eigen bericht van sales: terug te lezen bij de verzending
        send['message'] = str(b['own']).strip()[:2000]
    if via == 'mail':
        naam, data = _pdf(o)
        tekst = bericht.replace('{naam}', klant['name'].split(' ')[0]) if bericht else _mailtekst(o, klant['name'], van, ik['name'])
        M.verstuur(van, [klant['email']], f"Offerte {o['nr']}: {o.get('title') or ''}"[:200],
                   M.opmaak(f"Offerte {o['nr']}", str(o.get('title') or ''), tekst=tekst),
                   bijlagen=[{'name': naam, 'type': 'application/pdf', 'data': base64.b64encode(data).decode()}])
        send['file'] = naam
    else:
        if not S.gekoppeld():
            raise ApiFout('Signify is nog niet gekoppeld (Instellingen > Signify).')
        inst = S.instellingen()
        j = cd_inst()
        justdata = None
        if b.get('justdataSigns', inst.get('justdataTekent')):
            jn, jm = str(j.get('ondertekenaar') or '').strip(), str(inst.get('justdataMail') or '').strip()
            if not jn or not S._mail_ok(jm):
                raise ApiFout('Justdata tekent mee, maar de naam (Contractdocumenten > gegevens van Justdata) of het e-mailadres (Instellingen > Signify) '
                              'van de ondertekenaar ontbreekt. Zet het vinkje uit of vul het aan.')
            if jm.lower() == klant['email'].lower():
                raise ApiFout('De ondertekenaar van de klant en van Justdata hebben hetzelfde e-mailadres.')
            justdata = {'name': jn, 'email': jm}
        if aan.get('mobile'):
            klant['mobile'] = str(aan['mobile']).strip()[:30]
        kopie = [m.strip() for m in re.split(r'[,;\s]+', str(inst.get('kopie') or '')) if S._mail_ok(m.strip())]
        kopie = [m for m in kopie if m.lower() not in {klant['email'].lower(), (justdata or {}).get('email', '').lower()}]
        paraaf = ('justdata', 'klant') if justdata else ('klant',)
        naam, data = _pdf(o, True, paraaf)
        titel = f"Offerte {o['nr']} - {o.get('company') or ''}"[:300]
        nieuw = S._req('create-document-with-multiple', {'documentName': titel, 'files': [{'fileNumber': 1, 'fileName': naam, 'extension': 'pdf',
                                                                                             'fileBase64': base64.b64encode(data).decode()}]})
        did = int(nieuw.get('documentId') or 0)
        if not did:
            raise ApiFout('Signify gaf geen document-id terug.')
        rec = {'documentId': did, 'companyId': o.get('companyId'), 'company': o.get('company') or '', 'opportunityId': o.get('opportunityId'), 'docs': [],
               'offerId': o['id'], 'offerNr': o['nr'], 'title': titel, 'sentBy': ik['name'], 'sentAt': nu, 'signer': klant, 'justdata': justdata,
               'copy': kopie, 'status': 'DRAFT', 'recipients': [], 'events': [{'at': nu, 'text': f"Envelop aangemaakt door {ik['name']}"}]}
        S._bijwerken(did, lambda _: rec)
        tekst = (bericht or _signtekst(o, klant['name'])).replace('{naam}', klant['name'].split(' ')[0])
        try:
            r, opmerkingen = S._details(did, lambda velden: S._ontvangers(klant, justdata, kopie, 1, inst.get('volgorde') or 'klant', velden, True),
                                        inst, tekst, str(o.get('company') or ''))
            status = r.get('documentStatus') or 'SHARED'
            if status == 'DRAFT':
                r = S._delen(did)
                status = r.get('documentStatus') or 'SHARED'
        except ApiFout as e:
            fout = str(e)[:400]
            S._bijwerken(did, lambda x: S._gebeurtenis({**(x or rec), 'status': 'DRAFT', 'error': fout}, f'Versturen mislukt: {fout[:160]}'))
            raise
        ontv = [{'id': x.get('id'), 'name': x.get('name'), 'email': x.get('email'), 'role': x.get('role'), 'status': x.get('status'), 'order': x.get('orderNumber')}
                for x in (r.get('recipients') or [])]
        try:   # de envelop is verstuurd: een fout bij bewaren mag niet op 'niet verstuurd' lijken
            S._bijwerken(did, lambda x: S._gebeurtenis({**(x or rec), 'status': status, 'recipients': ontv, 'error': '', 'notes': opmerkingen,
                                                        'checkedAt': datetime.now().isoformat(timespec='seconds')},
                                                       f"Verstuurd ter ondertekening naar {klant['name']}" + (f" en {justdata['name']}" if justdata else '')))
        except ApiFout as e:
            log.info('Offerte %s: envelop %s verstuurd, stand niet bewaard: %s', o.get('nr'), did, e)
        send.update(documentId=did, status=status, file=naam, justdata=(justdata or {}).get('name') or '')
    # vervangen: oude verzending intrekken / laten vervallen
    vervangen = None
    if b.get('replaces'):
        try:
            oud = _vind_send(o, b['replaces'])
            if oud.get('documentId') and (S._alle(vers=True).get(str(oud['documentId'])) or {}).get('status') == 'SHARED':
                S._trek_in(int(oud['documentId']), 'Vervangen door een nieuwe versie van de offerte die u net heeft ontvangen.')
                S._bijwerken(oud['documentId'], lambda r: S._gebeurtenis({**r, 'status': 'CANCELED', 'replacedBy': send.get('documentId')},
                                                                         f"Vervangen door een nieuwe verzending ({ik['name']})") if r else None)
            vervangen = oud   # pas als intrekken echt lukte: anders loopt de oude nog en moet je hem zelf kunnen intrekken
        except ApiFout as e:
            opmerkingen.append(f'De vorige verzending kon niet worden ingetrokken: {e}. Trek die zelf in.')
    if aan.get('saveContact') and o.get('companyId') not in (None, ''):
        try:
            _contact_mail(A._at(), int(o['companyId']), {'name': klant['name'], 'email': klant['email'], 'contactId': klant.get('contactId')})
        except ApiFout as e:
            log.info('Offerte versturen: contactpersoon bijwerken: %s', e)
    eerste = False
    try:
        with OA._lock:
            lijst = OA._stand(True)
            x = OA._zoek(lijst, o['id'])
            if vervangen:
                for s in x.get('sends') or []:
                    if s.get('id') == vervangen['id'] and _actief(s):
                        s['status'] = 'vervangen' if s.get('via') == 'mail' else 'CANCELED'
                        s['replacedBy'] = send['id']
            x.setdefault('sends', []).append(send)
            x.pop('signRejected', None)
            eerste = x['status'] != 'verstuurd'
            x['sent'] = {'at': OA._nu(), 'by': ik['name'], 'to': f"{klant['name']} <{klant['email']}>", 'via': via}
            if klant.get('contactId') and not x.get('contactId'):
                x['contactId'], x['contactName'] = klant['contactId'], klant['name']
            OA._historie(x, ik, 'verstuurd', f"{'Opnieuw naar' if vervangen else 'Naar'} de klant gestuurd {VIA_NL[via]}: {klant['name']} <{klant['email']}>"
                                             + (' (ter ondertekening)' if via == 'signify' else ''))
            OA._bewaar(lijst)
            o = x
    except ApiFout as e:
        raise ApiFout(f"De offerte is {VIA_NL[via]} naar {klant['name']} gestuurd, maar de app kon dat niet vastleggen: {str(e)[:160]} "
                      'Verstuur hem niet nog eens; ververs het venster.', e.status) from e
    _bijlage_autotask(o, f"Offerte {o['nr']} verstuurd {datetime.now():%Y-%m-%d}.pdf", data)
    OA._notitie(o, f"Offerte {o['nr']} naar de klant", f"Offerte {VIA_NL[via]} naar {klant['name']} ({klant['email']}) gestuurd door {ik['name']}"
                + ('; de klant kan digitaal ondertekenen.' if via == 'signify' else '; wacht op akkoord van de klant.'))
    if eerste:
        OA._mail_sturen(c, [o.get('byMail')], 'Offerte bij de klant',
                        f"De offerte voor je aanvraag is {VIA_NL[via]} naar {klant['name']} ({o.get('company')}) gestuurd. Je hoort het zodra de klant akkoord is.", o)
    c.L(f"Offerte {o['nr']} {VIA_NL[via]} naar {klant['name']} <{klant['email']}> gestuurd.")
    return {'request': OA._vorm(c, o, ik['mail']), 'send': send, 'sends': _sends(o), 'notes': opmerkingen}


@api('oa.verzending')
def oa_verzending(c: Ctx, b: dict) -> dict:
    from . import h_signify as S
    OA = _oa()
    _zet_auth(c)
    o = OA._zoek(OA._stand(), b.get('id'))
    ids = [int(x['documentId']) for x in o.get('sends') or [] if x.get('documentId')]
    fout = ''
    if b.get('fresh') and ids and S.gekoppeld():
        try:
            klaar = S._verwerk_status(S._status_ophalen(ids))
            for did in klaar:
                try:
                    S._archiveren(did, OA._ik(c)['name'])
                except ApiFout as e:
                    log.info('Offerte: getekende envelop %s verwerken: %s', did, e)
        except ApiFout as e:
            fout = str(e)[:300]
        o = OA._zoek(OA._stand(True), b.get('id'))
    return {'sends': _sends(o), 'request': OA._vorm(c, o, OA._mail(c)), 'error': fout, 'signifyConfigured': S.gekoppeld(), 'portal': S.PORTAAL}


@api('oa.verzend.herinneren')
def oa_verzend_herinneren(c: Ctx, b: dict) -> dict:
    from . import h_mail as M
    OA = _oa()
    _zet_auth(c)
    OA._eis_sales(c)
    ik = OA._ik(c)
    o = OA._zoek(OA._stand(True), b.get('id'))
    s = _vind_send(o, b.get('sendId'))
    if o['status'] != 'verstuurd' or not _actief(s):
        raise ApiFout('Deze verzending wacht niet (meer) op de klant.')
    if not s.get('documentId') and not M.ADRES.match(str((s.get('to') or {}).get('email') or '')):
        raise ApiFout('Deze offerte is buiten de app verstuurd: de app weet het e-mailadres niet. Verstuur hem opnieuw per e-mail of via Signify.')
    if s.get('documentId'):
        r = API['sa.sign.herinneren'](c, {'documentId': int(s['documentId'])})
        hoe = 'via Signify' if r.get('via') == 'signify' else 'per e-mail (met verwijzing naar de mail van Signify)'
        aan = r.get('to') or s['to']['name']
    else:
        van = M.afzender(c.staat)
        naam, data = _pdf(o)
        M.verstuur(van, [s['to']['email']], f"Herinnering: offerte {o['nr']}: {o.get('title') or ''}"[:200],
                   M.opmaak(f"Offerte {o['nr']}", 'Herinnering', tekst=str(b.get('message') or '').strip() or _mailtekst(o, s['to']['name'], van, ik['name'], True)),
                   bijlagen=[{'name': naam, 'type': 'application/pdf', 'data': base64.b64encode(data).decode()}])
        hoe, aan = 'per e-mail (met de offerte)', s['to']['name']
    try:
        with OA._lock:
            lijst = OA._stand(True)
            x = OA._zoek(lijst, o['id'])
            y = _vind_send(x, s['id'])
            y.setdefault('reminders', []).append({'at': datetime.now().isoformat(timespec='seconds'), 'by': ik['name'], 'how': hoe})
            OA._historie(x, ik, x['status'], f"Herinnering aan {aan} {hoe}")
            OA._bewaar(lijst)
            o = x
    except ApiFout as e:   # de herinnering is de deur uit
        raise ApiFout(f'De herinnering aan {aan} is verstuurd, maar de app kon dat niet vastleggen: {str(e)[:160]} Stuur hem niet nog eens.', e.status) from e
    c.L(f"Offerte {o['nr']}: herinnering aan {aan} {hoe}.")
    return {'request': OA._vorm(c, o, ik['mail']), 'sends': _sends(o), 'to': aan, 'how': hoe}


@api('oa.verzend.intrekken')
def oa_verzend_intrekken(c: Ctx, b: dict) -> dict:
    from . import h_signify as S
    OA = _oa()
    _zet_auth(c)
    OA._eis_sales(c)
    ik = OA._ik(c)
    o = OA._zoek(OA._stand(True), b.get('id'))
    s = _vind_send(o, b.get('sendId'))
    if not _actief(s):
        raise ApiFout('Deze verzending loopt niet meer.')
    reden = str(b.get('message') or '').strip() or 'Ingetrokken door Justdata.'
    if s.get('documentId'):   # direct (niet via sa.sign.intrekken), anders zet signify_bijgewerkt de offerte ook nog eens terug
        did = int(s['documentId'])
        stand = (S._alle(vers=True).get(str(did)) or {}).get('status')
        if stand == 'FINISHED':
            raise ApiFout('De klant heeft deze offerte al getekend; intrekken kan niet meer. Ververs het venster.')
        if stand != 'CANCELED':   # al ingetrokken, maar toen niet bij de offerte bewaard: alleen dat nog
            S._trek_in(did, reden)
        S._bijwerken(did, lambda r: S._gebeurtenis({**r, 'status': 'CANCELED', 'canceledBy': ik['name'], 'cancelReason': reden,
                                                    'checkedAt': datetime.now().isoformat(timespec='seconds')}, f"Ingetrokken door {ik['name']}: {reden}") if r else None)
    with OA._lock:
        lijst = OA._stand(True)
        x = OA._zoek(lijst, o['id'])
        y = _vind_send(x, s['id'])
        y.update(status='CANCELED' if y.get('documentId') else 'ingetrokken', canceled={'at': OA._nu(), 'by': ik['name'], 'reason': reden})
        nog = any(_actief(z) for z in x.get('sends') or [])
        OA._historie(x, ik, x['status'] if nog or x['status'] != 'verstuurd' else 'in_behandeling',
                     f"Verzending aan {s['to']['name']} ({VIA_NL.get(s.get('via'), '')}) ingetrokken: {reden}" + ('' if nog else '. Klaar om opnieuw te versturen.'))
        OA._bewaar(lijst)
        o = x
    c.L(f"Offerte {o['nr']}: verzending aan {s['to']['name']} ingetrokken.")
    return {'request': OA._vorm(c, o, ik['mail']), 'sends': _sends(o)}


# ---------------------------------------------------------------- vanuit de Signify-bewaker
def signify_bijgewerkt(rec: dict) -> None:
    """Stand van een offerte-envelop op de offerte zetten (idempotent): getekend, geweigerd, ingetrokken of verlopen."""
    if not rec or not rec.get('offerId'):
        return
    OA = _oa()
    status = rec.get('status')
    did = str(rec.get('documentId'))
    melding = None
    with OA._lock:
        lijst = OA._stand(True)
        o = next((x for x in lijst if x.get('id') == str(rec['offerId'])), None)
        if not o:
            return
        s = next((x for x in o.get('sends') or [] if str(x.get('documentId')) == did), None)
        if not s or (s.get('status') == status and (status != 'FINISHED' or o.get('signed'))):
            return
        if s.get('status') in ('CANCELED',) and status == 'CANCELED':
            return
        s['status'] = status
        wie = {'name': 'Signify', 'id': None, 'mail': ''}
        tekenaars = ', '.join(x.get('name') or '' for x in rec.get('recipients') or [] if x.get('status') == 'FINISHED' and x.get('role') != 'RECEIVE_SIGNED_COPY')
        if status == 'FINISHED' and not o.get('signed') and o['status'] == 'verstuurd':
            o['signed'] = {'at': OA._nu(), 'by': tekenaars or (rec.get('signer') or {}).get('name') or 'de klant', 'documentId': rec.get('documentId'),
                           'signer': (rec.get('signer') or {}).get('name') or ''}
            OA._historie(o, wie, o['status'], f"Digitaal ondertekend via Signify door {o['signed']['by']}. Leg het akkoord vast om de offerte uit te voeren.")
            melding = ('Offerte ondertekend', f"{o['signed']['by']} ({o.get('company')}) heeft offerte {o['nr']} digitaal ondertekend via Signify. "
                       f"Open de offerte en klik op 'Akkoord uitvoeren' om alles in gang te zetten.")
        elif status == 'REJECTED' and o['status'] == 'verstuurd':
            o['signRejected'] = {'at': OA._nu(), 'by': rec.get('rejectedBy') or '', 'reason': rec.get('rejectReason') or ''}
            OA._historie(o, wie, o['status'], f"Ondertekening geweigerd in Signify door {rec.get('rejectedBy') or 'de klant'}"
                         + (f": {rec.get('rejectReason')}" if rec.get('rejectReason') else ''))
            melding = ('Offerte geweigerd', f"{rec.get('rejectedBy') or 'De klant'} ({o.get('company')}) weigerde offerte {o['nr']} in Signify"
                       + (f": {rec.get('rejectReason')}" if rec.get('rejectReason') else '') + '. Pas de offerte aan en verstuur opnieuw, of leg vast dat de klant afziet.')
        elif status in ('EXPIRED', 'CANCELED') and o['status'] == 'verstuurd':
            nog = any(_actief(z) for z in o.get('sends') or [])
            OA._historie(o, wie, 'verstuurd' if nog else 'in_behandeling', ('Signify-envelop verlopen zonder handtekening.' if status == 'EXPIRED' else
                         f"Signify-envelop ingetrokken{(' door ' + rec['canceledBy']) if rec.get('canceledBy') else ''}.")
                         + ('' if nog else ' Geen lopende verzending meer: klaar om opnieuw te versturen.'))
        OA._bewaar(lijst)
    if melding:
        _melden(o, *melding)


def _melden(o: dict, titel: str, tekst: str) -> None:
    from . import h_mail as M
    OA = _oa()
    aan = [a for a in {o.get('salesMail'), o.get('byMail')} if a]
    van = next((a for a in aan if a), '')
    OA._notitie(o, f"Offerte {o['nr']}: {titel.lower()}", tekst)
    if not van:
        return
    try:
        M.verstuur(van, aan, f"{titel}: {o['nr']} {o.get('title') or ''}"[:200], M.opmaak(titel, tekst, tekst='Open Justdata beheer > Sales > Offerteaanvragen.'))
    except Exception as e:  # noqa: BLE001
        log.info('Offerte %s: melding %s niet gemaild: %s', o.get('nr'), titel, e)
