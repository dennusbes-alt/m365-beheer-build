"""Jaarlijks alignement (NIS2, ISO 27001, AVG) per klant (v2.150, Management > Jaarlijks alignement, alleen directie).

Belofte in de pakketten Extra Veilig en Extra Veilig++: 'Jaarlijks alignement t.b.v. NIS2, ISO, AVG'. De app maakt daar per klant
per jaar een vaste ronde van:

  1. Technische meting in Microsoft 365 (h_readiness) per kader: profiel 'nis2' (bestond al), 'iso' (ISO 27002:2022-nummering,
     dezelfde maatregelen als NEN 7510-2) en 'avg' (AVG art. 5, 25 en 32). Momentopname met score per categorie.
  2. Organisatorische vragenlijst per kader (ja / deels / nee / n.v.t. + toelichting), in te vullen met de klant (gesprek).
  3. Bewijs uit onze diensten: back-up, beveiliging (AV/EDR/patch/SOC), awareness (BullPhish) uit h_klantrapportage.
  4. Verbeterplan: automatisch uit wat niet in orde is (technisch en organisatorisch), aan te passen (wie, wanneer, prioriteit).
  5. Rapport per kader en een totaalrapport (PDF, h_alignement_pdf), versturen naar de klant met de PDF's als bijlage.

Overzicht voor het management: welke klanten het alignement hebben (pakket uit Autotask of handmatig), in welke maand het
moet, de stand van dit jaar (te plannen / bezig / klaar / verstuurd / te laat), scores per kader en het verschil met vorig jaar.

Opslag: GEDEELD 'alignement' = {companyId: {name, frameworks[], month, manual, years: {JJJJ: ronde}}}, altijd vers lezen onder slot.
Ronde = {status, measurements: {kader: snapshot}, answers: {kader: {vraag: {a, note, by, at}}}, actions: [...], evidence, sent, at, by}.
Pure functies: `vragen_van`, `score_org`, `totaal`, `acties_voorstel`, `stand_van`, `samenvatting` (testbaar zonder Autotask/Graph).
NIET getest met echte klanten: pakketherkenning via ContractServiceBundles (bundelnamen uit h_prijzen.BUNDEL).
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import time
from datetime import date, datetime

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
SLEUTEL = 'alignement'
_lock = threading.Lock()
_CACHE: dict = {}
STATUS = {'gepland': 'Te plannen', 'bezig': 'Bezig', 'klaar': 'Klaar om te versturen', 'verstuurd': 'Verstuurd'}
ANTWOORD = {'ja': 1.0, 'deels': 0.5, 'nee': 0.0}
MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']
PAKKET_MET = ('Extra Veilig', 'Extra Veilig++')   # pakketten waarin het alignement is beloofd (h_prijzen.BUNDEL)

KADERS = {
    'nis2': {'name': 'NIS2', 'long': 'NIS2 (Cyberbeveiligingswet)', 'profile': 'nis2',
             'intro': 'De Europese NIS2-richtlijn (in Nederland de Cyberbeveiligingswet) verplicht organisaties in belangrijke sectoren hun '
                      'netwerk- en informatiesystemen passend te beveiligen (zorgplicht, artikel 21), incidenten te melden (artikel 23) en het bestuur '
                      'verantwoordelijk te maken (artikel 20). Ook leveranciers van zulke organisaties krijgen deze eisen via hun opdrachtgevers.'},
    'iso': {'name': 'ISO 27001', 'long': 'ISO/IEC 27001:2022', 'profile': 'iso',
            'intro': 'ISO 27001 is de internationale norm voor een managementsysteem voor informatiebeveiliging (ISMS): risico\'s in kaart brengen, '
                     'maatregelen kiezen (bijlage A, uitgewerkt in ISO 27002:2022) en dat jaarlijks evalueren en verbeteren.'},
    'avg': {'name': 'AVG', 'long': 'AVG (Algemene verordening gegevensbescherming)', 'profile': 'avg',
            'intro': 'De AVG regelt hoe organisaties met persoonsgegevens omgaan: rechtmatig, met een doel, niet langer dan nodig en passend beveiligd '
                     '(artikel 32). Datalekken moeten binnen 72 uur bij de Autoriteit Persoonsgegevens worden gemeld.'},
}

# Organisatorische vragen per kader: (sleutel, onderwerp, vraag, verwijzing, gewicht). Generiek, geen klantgegevens.
VRAGEN = {
    'nis2': [
        ('bestuur', 'Bestuur', 'Is het bestuur aantoonbaar verantwoordelijk voor cyberbeveiliging en heeft het een training gevolgd?', 'art. 20', 3),
        ('risico', 'Risicobeheer', 'Is er een actuele risicoanalyse en een vastgesteld informatiebeveiligingsbeleid?', 'art. 21 lid 2a', 3),
        ('incident', 'Incidenten', 'Is er een procedure voor incidentbehandeling (wie doet wat, escalatie, vastleggen)?', 'art. 21 lid 2b', 3),
        ('melden', 'Meldplicht', 'Weet de organisatie wanneer en hoe een significant incident gemeld moet worden (24 uur waarschuwing, 72 uur melding, eindrapport binnen een maand)?', 'art. 23', 3),
        ('continuiteit', 'Bedrijfscontinuïteit', 'Is er een continuïteitsplan met back-up, herstel en een geteste uitwijkprocedure?', 'art. 21 lid 2c', 2),
        ('keten', 'Toeleveringsketen', 'Zijn de belangrijkste leveranciers en hun beveiligingsafspraken in kaart gebracht?', 'art. 21 lid 2d', 2),
        ('ontwikkeling', 'Aanschaf en onderhoud', 'Wordt bij aanschaf en onderhoud van systemen op beveiliging gelet (inclusief kwetsbaarheden en updates)?', 'art. 21 lid 2e', 1),
        ('effectiviteit', 'Effectiviteit', 'Wordt de effectiviteit van de maatregelen periodiek getoetst (bijv. pentest, audit, deze jaarronde)?', 'art. 21 lid 2f', 2),
        ('hygiene', 'Cyberhygiëne', 'Krijgen medewerkers regelmatig awareness-training en oefenen zij met phishing?', 'art. 21 lid 2g', 2),
        ('crypto', 'Cryptografie', 'Is vastgelegd waar versleuteling wordt gebruikt (laptops, e-mail, verbindingen)?', 'art. 21 lid 2h', 1),
        ('hr', 'Personeel en toegang', 'Is er een in- en uitdienstprocedure en worden toegangsrechten periodiek gecontroleerd?', 'art. 21 lid 2i', 2),
        ('mfa', 'Authenticatie', 'Is meerstapsverificatie verplicht voor alle medewerkers en beheerders, ook bij externe toegang?', 'art. 21 lid 2j', 2),
    ],
    'iso': [
        ('context', 'Context', 'Zijn de belanghebbenden, eisen en de reikwijdte (scope) van het ISMS vastgelegd?', '4.1 - 4.3', 2),
        ('leiderschap', 'Leiderschap', 'Heeft de directie een informatiebeveiligingsbeleid vastgesteld en rollen en verantwoordelijkheden belegd?', '5.1 - 5.3', 3),
        ('risico', 'Risicobeoordeling', 'Is er een risicobeoordeling en een risicobehandelplan dat dit jaar is bijgewerkt?', '6.1, 8.2', 3),
        ('soa', 'Verklaring van toepasselijkheid', 'Is er een verklaring van toepasselijkheid (welke maatregelen uit bijlage A wel of niet)?', '6.1.3 d', 2),
        ('doelen', 'Doelstellingen', 'Zijn er meetbare doelstellingen voor informatiebeveiliging?', '6.2', 1),
        ('competentie', 'Competentie en bewustzijn', 'Zijn medewerkers getraind en bewust van het beleid en hun rol?', '7.2 - 7.3', 2),
        ('documentatie', 'Documentatie', 'Zijn beleid, procedures en registraties actueel, beheerd en vindbaar?', '7.5', 1),
        ('leveranciers', 'Leveranciers', 'Zijn er afspraken over informatiebeveiliging met leveranciers (en worden die bewaakt)?', 'A 5.19 - 5.22', 2),
        ('incident', 'Incidenten', 'Worden beveiligingsincidenten gemeld, behandeld en geëvalueerd?', 'A 5.24 - 5.28', 2),
        ('continuiteit', 'Continuïteit', 'Is de continuïteit van informatiebeveiliging bij een calamiteit geregeld en getest?', 'A 5.29 - 5.30', 2),
        ('audit', 'Interne audit', 'Is er dit jaar een interne audit van het ISMS uitgevoerd?', '9.2', 2),
        ('review', 'Directiebeoordeling', 'Heeft de directie het ISMS dit jaar beoordeeld (managementreview)?', '9.3', 2),
        ('verbetering', 'Verbetering', 'Worden afwijkingen vastgelegd en opgevolgd met corrigerende maatregelen?', '10.1 - 10.2', 1),
    ],
    'avg': [
        ('register', 'Verwerkingsregister', 'Is er een actueel register van verwerkingen (welke gegevens, waarom, hoe lang, met wie gedeeld)?', 'art. 30', 3),
        ('grondslag', 'Grondslag en doel', 'Heeft elke verwerking een grondslag en een duidelijk doel?', 'art. 5 en 6', 2),
        ('privacyverklaring', 'Informeren', 'Is er een actuele privacyverklaring voor klanten en medewerkers?', 'art. 12 - 14', 1),
        ('verwerkers', 'Verwerkersovereenkomsten', 'Zijn er verwerkersovereenkomsten met alle leveranciers die persoonsgegevens verwerken?', 'art. 28', 3),
        ('dpia', 'DPIA', 'Is voor risicovolle verwerkingen een gegevensbeschermingseffectbeoordeling (DPIA) gedaan?', 'art. 35', 1),
        ('datalek', 'Datalekken', 'Is er een datalekprocedure (melden binnen 72 uur) en een register van datalekken?', 'art. 33 - 34', 3),
        ('rechten', 'Rechten van betrokkenen', 'Is geregeld hoe verzoeken om inzage, correctie en verwijdering worden afgehandeld (binnen een maand)?', 'art. 15 - 22', 2),
        ('bewaartermijn', 'Bewaartermijnen', 'Zijn bewaartermijnen vastgesteld en worden gegevens daarna verwijderd?', 'art. 5 lid 1e', 2),
        ('fg', 'Functionaris', 'Is bekend of een functionaris gegevensbescherming verplicht is en, zo ja, is die aangesteld?', 'art. 37', 1),
        ('awareness', 'Bewustzijn', 'Weten medewerkers hoe zij zorgvuldig met persoonsgegevens omgaan?', 'art. 39 en 32 lid 4', 2),
        ('bydesign', 'Privacy by design', 'Wordt bij nieuwe systemen en werkwijzen vooraf naar privacy gekeken?', 'art. 25', 1),
    ],
}

# Technische profielen voor h_readiness: gewicht + verwijzing (NIS2 zit al in h_projectwerk).
ISO = {'mfa_reg': (3, 'A 8.5'), 'mfa_enf': (3, 'A 8.5'), 'legacy': (2, 'A 8.5'), 'admins_mfa': (3, 'A 8.2'), 'ga': (1, 'A 8.2'), 'breakglass': (1, 'A 5.18'),
       'admin_apart': (1, 'A 8.2'), 'consent': (1, 'A 5.23'), 'apps': (1, 'A 8.2'), 'inactief': (2, 'A 5.18'), 'gasten': (1, 'A 5.18'), 'intune': (2, 'A 8.1'),
       'cpol': (2, 'A 8.1'), 'bitlocker': (3, 'A 8.24'), 'os': (3, 'A 8.8'), 'patch': (2, 'A 8.8'), 'stale': (1, 'A 5.9'), 'spf': (2, 'A 5.14'), 'dkim': (2, 'A 5.14'),
       'dmarc': (2, 'A 5.14'), 'extern': (1, 'A 5.14'), 'forward': (2, 'A 5.14'), 'bijlagen': (2, 'A 8.7'), 'sp': (3, 'A 5.14'), 'od': (2, 'A 5.14'),
       'linktype': (1, 'A 5.10'), 'openbaar': (1, 'A 5.15'), 'labels': (2, 'A 5.12'), 'ual': (3, 'A 8.15'), 'mbaudit': (2, 'A 8.15')}
AVG = {'mfa_reg': (3, 'art. 32'), 'mfa_enf': (3, 'art. 32'), 'legacy': (2, 'art. 32'), 'admins_mfa': (2, 'art. 32'), 'inactief': (2, 'art. 32'),
       'gasten': (2, 'art. 32'), 'intune': (1, 'art. 32'), 'bitlocker': (3, 'art. 32 lid 1a'), 'os': (2, 'art. 32'), 'patch': (2, 'art. 32'),
       'forward': (3, 'art. 32 / 5 lid 1f'), 'extern': (1, 'art. 32'), 'sp': (3, 'art. 5 lid 1f'), 'od': (3, 'art. 5 lid 1f'), 'linktype': (2, 'art. 25'),
       'openbaar': (2, 'art. 25'), 'labels': (2, 'art. 25 en 32'), 'ual': (2, 'art. 32 lid 1d'), 'mbaudit': (2, 'art. 32 lid 1d'), 'dmarc': (1, 'art. 32')}


def _profielen() -> None:
    from . import h_projectwerk  # noqa: F401  (zet het NIS2-profiel)
    from . import h_readiness as R
    for x in R.CONTROLES:
        for naam, tabel in (('iso', ISO), ('avg', AVG)):
            if x[0] in tabel and naam not in x[5]:
                x[5][naam] = tabel[x[0]]


_profielen()


# ---------------------------------------------------------------- pure functies
def vragen_van(kader: str, antwoorden: dict | None = None) -> list[dict]:
    a = antwoorden or {}
    return [{'key': k, 'topic': t, 'question': v, 'ref': r, 'weight': w, 'answer': (a.get(k) or {}).get('a', ''),
             'note': (a.get(k) or {}).get('note', ''), 'by': (a.get(k) or {}).get('by', ''), 'at': (a.get(k) or {}).get('at')} for k, t, v, r, w in VRAGEN[kader]]


def score_org(kader: str, antwoorden: dict | None) -> int | None:
    """Gewogen score van de beantwoorde vragen (n.v.t. en leeg tellen niet). None = nog niets beantwoord."""
    tot = beh = 0.0
    for k, _t, _v, _r, w in VRAGEN[kader]:
        x = ((antwoorden or {}).get(k) or {}).get('a')
        if x in ANTWOORD:
            tot += w
            beh += w * ANTWOORD[x]
    return round(beh / tot * 100) if tot else None


def totaal(tech: int | None, org: int | None) -> int | None:
    """Kaderscore: techniek en organisatie even zwaar; één van beide bekend = die."""
    d = [x for x in (tech, org) if x is not None]
    return round(sum(d) / len(d)) if d else None


def acties_voorstel(kader: str, meting: dict | None, antwoorden: dict | None) -> list[dict]:
    """Verbeterpunten uit de meting (err/warn) en de vragenlijst (nee/deels). Sleutel 'kader:t:<key>' / 'kader:o:<key>'."""
    uit = []
    for x in (meting or {}).get('checks') or []:
        if x.get('status') in ('err', 'warn'):
            uit.append({'key': f"{kader}:t:{x['key']}", 'framework': kader, 'text': x['title'] + (f": {x['text']}" if x.get('text') else ''),
                        'ref': x.get('ref') or '', 'prio': 'hoog' if x['status'] == 'err' else 'midden', 'owner': 'justdata', 'source': 'meting'})
    for v in vragen_van(kader, antwoorden):
        if v['answer'] in ('nee', 'deels'):
            uit.append({'key': f"{kader}:o:{v['key']}", 'framework': kader, 'text': f"{v['topic']}: {v['question']}" + (f" ({v['note']})" if v['note'] else ''),
                        'ref': v['ref'], 'prio': 'hoog' if v['answer'] == 'nee' and v['weight'] >= 3 else 'midden', 'owner': 'klant', 'source': 'vragenlijst'})
    return uit


def acties_samenvoegen(bestaand: list[dict], voorstel: list[dict]) -> list[dict]:
    """Nieuwe voorstellen erbij; wat iemand aanpaste (eigenaar, datum, status, tekst) blijft. Opgeloste voorstellen die nog open
    stonden worden 'opgelost (meting)' zodat het verbeterplan klopt met de laatste stand."""
    per = {a['key']: a for a in bestaand if a.get('key')}
    nu_keys = {a['key'] for a in voorstel}
    for a in voorstel:
        if a['key'] not in per:
            per[a['key']] = {**a, 'status': 'open', 'due': ''}
    for k, a in per.items():
        if a.get('source') in ('meting', 'vragenlijst') and k not in nu_keys and a.get('status') == 'open':
            a['status'] = 'opgelost'
        elif k in nu_keys:   # kaders en verwijzing volgen de laatste stand
            v = next(x for x in voorstel if x['key'] == k)
            a['frameworks'], a['ref'], a['framework'] = v.get('frameworks') or [], v.get('ref') or '', v.get('framework') or ''
    eigen = [a for a in bestaand if not a.get('key')]
    return list(per.values()) + eigen


def deadline(maand: int, jaar: int) -> date:
    return date(jaar, max(1, min(12, int(maand or 12))), 28)


def stand_van(ronde: dict | None, maand: int, jaar: int, vandaag: date) -> str:
    """Status voor het overzicht: verstuurd / klaar / bezig / gepland / telaat."""
    st = (ronde or {}).get('status') or 'gepland'
    if st == 'verstuurd':
        return 'verstuurd'
    if vandaag > deadline(maand, jaar):
        return 'telaat'
    return st


def kader_scores(ronde: dict, kader: str) -> dict:
    m = (ronde.get('measurements') or {}).get(kader)
    tech = m.get('score') if m else None
    org = score_org(kader, (ronde.get('answers') or {}).get(kader))
    return {'tech': tech, 'org': org, 'total': totaal(tech, org)}


def samenvatting(naam: str, jaar: int, kaders: list[str], ronde: dict, vorig: dict | None) -> list[str]:
    """Zinnen in gewone taal voor de managementsamenvatting (klant en intern)."""
    z = [f"Dit is het jaarlijkse alignement {jaar} van {naam} voor {', '.join(KADERS[k]['name'] for k in kaders)}."]
    for k in kaders:
        s = kader_scores(ronde, k)
        if s['total'] is None:
            z.append(f"{KADERS[k]['name']}: nog niet beoordeeld.")
            continue
        t = f"{KADERS[k]['name']}: {s['total']}% in orde"
        if vorig:
            v = kader_scores(vorig, k)['total']
            if v is not None:
                t += f" ({'+' if s['total'] >= v else ''}{s['total'] - v} punten t.o.v. vorig jaar)"
        z.append(t + '.')
    open_ = [a for a in ronde.get('actions') or [] if a.get('status') == 'open' and (not a.get('frameworks') or set(a['frameworks']) & set(kaders))]
    hoog = [a for a in open_ if a.get('prio') == 'hoog']
    if open_:
        z.append(f"Er staan {len(open_)} verbeterpunten open, waarvan {len(hoog)} met hoge prioriteit. Die staan in het verbeterplan, met wie het oppakt.")
    else:
        z.append('Er staan geen verbeterpunten open.')
    return z


# ---------------------------------------------------------------- opslag
def _alles(vers: bool = False) -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60) or '{}')
    except ValueError:
        raise ApiFout('De gegevens van het alignement zijn nu niet te lezen. Probeer het over een minuut opnieuw.') from None


def _bewaar(cid: str, fn) -> dict:
    from .h_afwijkingen import muteer

    def doe(alles):
        x = alles.setdefault(str(cid), {})
        fn(x)
        return x
    with _lock:
        return muteer(SLEUTEL, doe)


def _ik(c: Ctx) -> str:
    try:
        from . import h_autotask as A
        return A._ik(A._at()).get('name') or ''
    except Exception:  # noqa: BLE001
        from .h_mail import afzender
        return afzender(c.staat) or ''


def _eis(c: Ctx) -> None:
    from .rechten import is_directie
    if not is_directie(c.staat):
        raise ApiFout('Het jaarlijks alignement is alleen voor de directie.')


# ---------------------------------------------------------------- welke klanten hebben het in hun pakket
def met_pakket() -> list[dict]:
    """Bedrijven met Extra Veilig of Extra Veilig++ op een actief contract (1 uur onthouden). Fout = lege lijst."""
    c = _CACHE.get('pakket')
    if c and time.time() - c[0] < 3600:
        return c[1]
    uit: list[dict] = []
    try:
        from . import h_autotask as A
        from .h_management import _in
        at = A._at()
        bundels = [b for b in at.query('ServiceBundles', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name'], 500)
                   if str(b.get('name') or '').strip().lower() in {n.lower() for n in PAKKET_MET}]
        if bundels:
            cb = at.query('ContractServiceBundles', [{'op': 'in', 'field': 'serviceBundleID', 'value': [b['id'] for b in bundels]}], ['contractID', 'serviceBundleID'], 2000)
            naam_b = {b['id']: b['name'] for b in bundels}
            contracten = _in(at, 'Contracts', {x['contractID'] for x in cb}, ['id', 'companyID', 'status', 'endDate'])
            actief = {x['id']: x for x in contracten if str(x.get('status')) in ('1', 'True', 'true')}
            per: dict = {}
            for x in cb:
                k = actief.get(x['contractID'])
                if k:
                    per[k['companyID']] = naam_b.get(x['serviceBundleID'])
            namen = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', set(per), ['id', 'companyName'])}
            uit = [{'companyId': cid, 'name': namen.get(cid) or f'Bedrijf {cid}', 'package': p} for cid, p in per.items()]
    except Exception as e:  # noqa: BLE001
        log.info('Jaarlijks alignement: pakketten niet te lezen: %s', e)
    _CACHE['pakket'] = (time.time(), uit)
    return uit


# ---------------------------------------------------------------- API
def _ronde(x: dict, jaar: int) -> dict:
    return (x.get('years') or {}).get(str(jaar)) or {}


@api('mg.al.overzicht')
def mg_al_overzicht(c: Ctx, b: dict) -> dict:
    _eis(c)
    jaar = int(b.get('year') or date.today().year)
    alles = _alles(bool(b.get('vers')))
    pakket = {str(p['companyId']): p for p in met_pakket()}
    vandaag = date.today()
    klanten = []
    for cid, x in alles.items():
        if not x.get('frameworks'):
            continue
        r, v = _ronde(x, jaar), _ronde(x, jaar - 1)
        maand = int(x.get('month') or 12)
        klanten.append({'companyId': cid, 'name': x.get('name') or '', 'frameworks': x['frameworks'], 'month': maand, 'package': (pakket.get(cid) or {}).get('package'),
                        'state': stand_van(r, maand, jaar, vandaag), 'due': deadline(maand, jaar).isoformat(),
                        'scores': {k: kader_scores(r, k)['total'] for k in x['frameworks']},
                        'prev': {k: kader_scores(v, k)['total'] for k in x['frameworks']} if v else {},
                        'open': sum(1 for a in r.get('actions') or [] if a.get('status') == 'open'),
                        'sent': (r.get('sent') or {}).get('at')})
    zonder = [p for cid, p in pakket.items() if not (alles.get(cid) or {}).get('frameworks')]
    klanten.sort(key=lambda k: ({'telaat': 0, 'gepland': 1, 'bezig': 2, 'klaar': 3, 'verstuurd': 4}.get(k['state'], 9), k['month'], k['name'].lower()))
    tel = {s: sum(1 for k in klanten if k['state'] == s) for s in ('telaat', 'gepland', 'bezig', 'klaar', 'verstuurd')}
    return {'year': jaar, 'customers': klanten, 'withoutSetup': zonder, 'counts': tel, 'frameworks': {k: v['name'] for k, v in KADERS.items()}}


@api('mg.al.inrichten')
def mg_al_inrichten(c: Ctx, b: dict) -> dict:
    """{companyId, name, frameworks: [nis2|iso|avg], month}: klant opnemen of wijzigen. Lege kaders = uit het overzicht."""
    _eis(c)
    kaders = [k for k in b.get('frameworks') or [] if k in KADERS]
    maand = int(b.get('month') or 12)
    if not 1 <= maand <= 12:
        raise ApiFout('Kies een maand.')
    x = _bewaar(str(b['companyId']), lambda x: x.update(name=str(b.get('name') or x.get('name') or ''), frameworks=kaders, month=maand))
    c.L(f"Jaarlijks alignement {x['name']}: {', '.join(KADERS[k]['name'] for k in kaders) or 'uit'}, in {MAANDEN[maand - 1]}.")
    return {}


@api('mg.al.klant')
def mg_al_klant(c: Ctx, b: dict) -> dict:
    _eis(c)
    cid, jaar = str(b['companyId']), int(b.get('year') or date.today().year)
    x = _alles(True).get(cid) or {}
    r, v = _ronde(x, jaar), _ronde(x, jaar - 1)
    kaders = x.get('frameworks') or []
    per = {}
    for k in kaders:
        per[k] = {'name': KADERS[k]['name'], 'long': KADERS[k]['long'], 'intro': KADERS[k]['intro'], 'scores': kader_scores(r, k),
                  'prev': kader_scores(v, k) if v else None, 'measurement': (r.get('measurements') or {}).get(k),
                  'questions': vragen_van(k, (r.get('answers') or {}).get(k))}
    return {'companyId': cid, 'name': x.get('name') or '', 'year': jaar, 'month': x.get('month') or 12, 'frameworks': kaders, 'status': r.get('status') or 'gepland',
            'perFramework': per, 'actions': r.get('actions') or [], 'evidence': r.get('evidence') or {}, 'sent': r.get('sent'),
            'summary': samenvatting(x.get('name') or '', jaar, kaders, r, v or None) if kaders else [],
            'years': sorted((x.get('years') or {}).keys(), reverse=True)}


def _zet_ronde(c: Ctx, cid: str, jaar: int, fn, status: bool = False) -> dict:
    ik = _ik(c)

    def zet(x):
        r = x.setdefault('years', {}).setdefault(str(jaar), {})
        was = r.get('status')
        fn(r, x)
        if was in (None, 'gepland') and r.get('status') in (None, 'gepland') and not status:   # er is aan gewerkt (zelf op 'Te plannen' zetten mag)
            r['status'] = 'bezig'
        r['at'], r['by'] = time.time(), ik
    return _bewaar(cid, zet)


def plan_voorstel(kaders: list[str], metingen: dict, antwoorden: dict) -> list[dict]:
    """Voorstellen voor alle kaders; dezelfde technische maatregel (die in meerdere kaders meetelt) is één punt met alle kaders."""
    uit: list[dict] = []
    tech: dict = {}
    for k in kaders:
        for a in acties_voorstel(k, (metingen or {}).get(k), (antwoorden or {}).get(k)):
            if a['source'] != 'meting':
                uit.append({**a, 'frameworks': [k]})
                continue
            sleutel = 't:' + a['key'].split(':t:', 1)[1]
            x = tech.get(sleutel)
            if not x:
                tech[sleutel] = {**a, 'key': sleutel, 'framework': '', 'frameworks': [k], 'ref': f"{KADERS[k]['name']} {a['ref']}".strip()}
            else:
                x['frameworks'].append(k)
                x['ref'] = '; '.join(filter(None, [x['ref'], f"{KADERS[k]['name']} {a['ref']}".strip()]))
                if a['prio'] == 'hoog':
                    x['prio'] = 'hoog'
    for x in tech.values():
        if len(x['frameworks']) == 1:
            x['framework'] = x['frameworks'][0]
    return list(tech.values()) + uit


def _plan_bijwerken(r: dict, kaders: list[str]) -> None:
    r['actions'] = acties_samenvoegen(r.get('actions') or [], plan_voorstel(kaders, r.get('measurements') or {}, r.get('answers') or {}))


@api('mg.al.meten')
def mg_al_meten(c: Ctx, b: dict) -> dict:
    """{companyId, year}: technische meting in Microsoft 365 voor alle kaders van de klant + bewijs uit de diensten."""
    _eis(c)
    from .h_projectwerk import _meet
    cid, jaar = str(b['companyId']), int(b.get('year') or date.today().year)
    x = _alles(True).get(cid) or {}
    kaders = x.get('frameworks') or []
    if not kaders:
        raise ApiFout('Kies eerst de kaders voor deze klant.')
    metingen, fouten, tenant = {}, [], ''
    for k in kaders:
        try:
            rp, _f, tenant = _meet(c, KADERS[k]['profile'], int(cid) if cid.lstrip('-').isdigit() else None, x.get('name') or '')
        except ApiFout as e:
            fouten.append(str(e))
            break
        metingen[k] = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'tenant': tenant, 'score': rp.get('score'), 'categories': rp.get('categories') or [],
                       'checks': [{'key': y['key'], 'title': y['title'], 'status': y['status'], 'text': str(y.get('text') or '')[:300], 'ref': y.get('ref') or '',
                                   'category': y['category']} for y in rp.get('checks') or []]}
    bewijs = bewijs_ophalen(c, int(cid) if cid.lstrip('-').isdigit() else 0, x.get('name') or '', jaar)

    def zet(r, _x):
        r.setdefault('measurements', {}).update(metingen)
        r['evidence'] = bewijs
        _plan_bijwerken(r, kaders)
    _zet_ronde(c, cid, jaar, zet)
    if metingen:
        c.L(f"Jaarlijks alignement {x.get('name')}: meting {', '.join(f'{KADERS[k]['name']} ' + (f'{m['score']}%' if m['score'] is not None else 'zonder score') for k, m in metingen.items())}.")
    return {'errors': fouten, **mg_al_klant(c, {'companyId': cid, 'year': jaar})}


def bewijs_ophalen(c: Ctx, cid: int, naam: str, jaar: int) -> dict:
    """Bewijs uit onze diensten (klantrapportage-onderdelen over het afgelopen jaar). Elk onderdeel los; fout = 'none'."""
    from . import h_klantrapportage as KR
    p = KR.periode(f'J-{jaar - 1}' if date.today().month < 3 else f'J-{jaar}')
    uit = {}
    for deel, titel in (('backup', 'Back-up'), ('beveiliging', 'Beveiliging van werkplekken en servers'), ('bullphish', 'Security awareness')):
        try:
            d = KR.VERZAMEL[deel](c, cid, naam, p, False)
            uit[deel] = {'title': titel, 'summary': d.get('summary') or [], 'none': d.get('none') or ''}
        except Exception as e:  # noqa: BLE001
            uit[deel] = {'title': titel, 'summary': [], 'none': f'Niet op te halen ({str(e)[:120]}).'}
    return uit


@api('mg.al.antwoord')
def mg_al_antwoord(c: Ctx, b: dict) -> dict:
    """{companyId, year, framework, answers: {vraag: {a, note}}}: vragenlijst opslaan (meerdere tegelijk)."""
    _eis(c)
    cid, jaar, k = str(b['companyId']), int(b.get('year') or date.today().year), str(b['framework'])
    if k not in KADERS:
        raise ApiFout('Onbekend kader.')
    geldig = {v[0] for v in VRAGEN[k]}
    ik = _ik(c)

    def zet(r, x):
        a = r.setdefault('answers', {}).setdefault(k, {})
        for q, w in (b.get('answers') or {}).items():
            if q in geldig and (w.get('a') in (*ANTWOORD, 'nvt', '')):
                a[q] = {'a': w.get('a') or '', 'note': str(w.get('note') or '')[:600], 'by': ik, 'at': time.time()}
        _plan_bijwerken(r, x.get('frameworks') or [])
    _zet_ronde(c, cid, jaar, zet)
    return mg_al_klant(c, {'companyId': cid, 'year': jaar})


@api('mg.al.actie')
def mg_al_actie(c: Ctx, b: dict) -> dict:
    """{companyId, year, action: {key?, id?, text, owner, due, prio, status, framework}, delete?}: verbeterpunt toevoegen/wijzigen."""
    _eis(c)
    cid, jaar, a = str(b['companyId']), int(b.get('year') or date.today().year), dict(b.get('action') or {})
    ident = a.get('key') or a.get('id')

    def zet(r, _x):
        lijst = r.setdefault('actions', [])
        bestaand = next((x for x in lijst if (x.get('key') or x.get('id')) == ident), None) if ident else None
        if b.get('delete'):
            if bestaand:
                lijst.remove(bestaand)
            return
        velden = {k: a[k] for k in ('text', 'owner', 'due', 'prio', 'status', 'framework') if k in a}
        if bestaand:
            bestaand.update(velden)
        else:
            if not str(a.get('text') or '').strip():
                raise ApiFout('Vul in wat er moet gebeuren.')
            lijst.append({'id': f'e{int(time.time() * 1000)}', 'source': 'eigen', 'status': 'open', 'prio': 'midden', 'owner': 'justdata', 'due': '', **velden})
    _zet_ronde(c, cid, jaar, zet)
    return mg_al_klant(c, {'companyId': cid, 'year': jaar})


@api('mg.al.status')
def mg_al_status(c: Ctx, b: dict) -> dict:
    _eis(c)
    st = str(b.get('status') or '')
    if st not in STATUS:
        raise ApiFout('Onbekende status.')
    cid, jaar = str(b['companyId']), int(b.get('year') or date.today().year)
    _zet_ronde(c, cid, jaar, lambda r, _x: r.update(status=st), True)
    return mg_al_klant(c, {'companyId': cid, 'year': jaar})


def _pdfs(c: Ctx, cid: str, jaar: int, delen: list[str]) -> list[tuple[str, bytes]]:
    from . import h_alignement_pdf as P
    d = mg_al_klant(c, {'companyId': cid, 'year': jaar})
    if not d['frameworks']:
        raise ApiFout('Deze klant heeft nog geen kaders.')
    door = _ik(c)
    uit = []
    naam = ''.join(ch if ch.isalnum() or ch in ' -' else '' for ch in d['name']).strip().replace(' ', '-') or 'klant'
    if 'totaal' in delen:
        uit.append((f'Jaarlijks-alignement-{jaar}-{naam}.pdf', P.maak_pdf(d, None, door)))
    for k in d['frameworks']:
        if k in delen:
            uit.append((f"Alignement-{KADERS[k]['name'].replace(' ', '')}-{jaar}-{naam}.pdf", P.maak_pdf(d, k, door)))
    if not uit:
        raise ApiFout('Kies minstens één rapport.')
    return uit


@api('mg.al.pdf')
def mg_al_pdf(c: Ctx, b: dict) -> dict:
    """{companyId, year, part: totaal|nis2|iso|avg}: PDF in Downloads en openen."""
    _eis(c)
    from pathlib import Path
    from .h_rapport import _openen
    naam, pdf = _pdfs(c, str(b['companyId']), int(b.get('year') or date.today().year), [str(b.get('part') or 'totaal')])[0]
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    basis = naam[:-4]
    pad, n = map_ / naam, 2
    while pad.exists():
        pad, n = map_ / f'{basis}-{n}.pdf', n + 1
    pad.write_bytes(pdf)
    c.L(f'Jaarlijks alignement opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad), 'name': pad.name}


@api('mg.al.versturen')
def mg_al_versturen(c: Ctx, b: dict) -> dict:
    """{companyId, year, parts[], to[], cc[], message, test?}: rapporten mailen aan de klant (PDF's als bijlage)."""
    _eis(c)
    from . import h_mail as M
    cid, jaar = str(b['companyId']), int(b.get('year') or date.today().year)
    aan = [M.afzender(c.staat)] if b.get('test') else [a for a in b.get('to') or [] if a]
    if not aan or not aan[0]:
        raise ApiFout('Kies minstens één ontvanger.')
    bestanden = _pdfs(c, cid, jaar, list(b.get('parts') or ['totaal']))
    if sum(len(p) for _n, p in bestanden) > 2_800_000:
        raise ApiFout('De rapporten zijn samen te groot om te mailen (meer dan 2,8 MB). Stuur ze in delen.')
    d = mg_al_klant(c, {'companyId': cid, 'year': jaar})
    inst = M.instellingen()
    van = M.afzender(c.staat)
    door = _ik(c)
    tekst = str(b.get('message') or '').strip() or (
        f"Hierbij ontvangt u het jaarlijkse alignement {jaar} voor {', '.join(KADERS[k]['name'] for k in d['frameworks'])}. "
        'In het rapport leest u hoe uw organisatie ervoor staat, wat er het afgelopen jaar is verbeterd en welke verbeterpunten er nog zijn, met wie ze oppakt.')
    regels = [(KADERS[k]['name'], f"{d['perFramework'][k]['scores']['total']}% in orde" if d['perFramework'][k]['scores']['total'] is not None else 'nog niet beoordeeld')
              for k in d['frameworks']]
    open_ = sum(1 for a in d['actions'] if a.get('status') == 'open')
    regels.append(('Open verbeterpunten', str(open_)))
    inhoud = M.opmaak(f"Jaarlijks alignement {jaar}", tekst, regels,
                      tekst=f'Wilt u het rapport samen doornemen? Laat het ons weten, dan plannen we een afspraak.\n\nMet vriendelijke groet,\n{door}\nJustdata')
    onderwerp = f"{'[PROEF] ' if b.get('test') else ''}Jaarlijks alignement {jaar} - {d['name']}"
    M.verstuur(van, aan, onderwerp, inhoud, cc=[] if b.get('test') else [x for x in b.get('cc') or [] if x], antwoord=inst.get('klantCc') or '',
               bijlagen=[{'name': n, 'type': 'application/pdf', 'data': base64.b64encode(p).decode()} for n, p in bestanden])
    if not b.get('test'):
        try:
            _zet_ronde(c, cid, jaar, lambda r, _x: r.update(status='verstuurd', sent={'at': time.time(), 'by': door, 'to': aan, 'parts': [n for n, _p in bestanden]}))
        except ApiFout as e:   # de mail is al weg: geen fout, anders krijgt de klant hem nog een keer
            log.info('Alignement %s verstuurd, vastleggen lukte niet: %s', cid, str(e)[:160])
            c.L("FOUT: de rapporten zijn verstuurd, maar de app kon dat niet vastleggen. Stuur ze niet opnieuw; zet de status zelf op 'Verstuurd'.")
        c.L(f"Jaarlijks alignement {jaar} verstuurd aan {d['name']} ({len(bestanden)} rapport(en)).")
    return {'sent': True, 'files': [n for n, _p in bestanden]}
