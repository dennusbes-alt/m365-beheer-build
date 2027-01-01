"""Contractdocumenten voor een nieuwe klant (Sales): geheimhoudingsovereenkomst (NDA), verwerkersovereenkomst en SLA.

- `sa.docs.lees`: opgeslagen gegevens van de klant, anders voorgevuld uit Autotask (bedrijf, primaire contactpersoon, kans,
  standaardcontract en de contractsamenstelling: pakket en aantallen) plus de instellingen van Justdata en wat er nog ontbreekt.
- `sa.docs.maken`: bewaart de gegevens en maakt de gekozen documenten als PDF en/of Word in Downloads/Contractdocumenten/<klant>,
  optioneel ook als bijlage bij de kans (of het bedrijf) in Autotask. Ontbreekt er iets, dan alleen als 'concept' (met [invullen]).
- `sa.docs.instellingen`: gegevens van Justdata (adres, KvK, ondertekenaar, incidentcontacten, tarieven, algemene voorwaarden);
  alleen de directie. Persoonsnamen staan nooit in de code (openbare bouwrepository), alleen in deze gedeelde instellingen.
- `sa.docs.getekend`: per document bijhouden dat de getekende versie binnen is.
- `sa.docs.overzicht`: alle klanten met contractdocumenten (index 'contractdocs-index' + Signify-enveloppen) met de stap waar ze staan.
- Versies (history, met id, bestanden, bijlagen in Autotask en een momentopname van de gegevens): `sa.docs.versie.open` (opnieuw
  neerzetten en openen), `sa.docs.versie.weg` (bestanden, bijlagen in Autotask en de regel weg), `sa.docs.mail` (PDF's per e-mail
  naar een contactpersoon van de klant, om zelf te laten tekenen), `sa.docs.wissen` (alles van een klant, directie).
Gedeeld (verborgen SharePoint-lijst): 'contractdocs-instellingen', 'contractdocs-index' en per klant 'contractdocs:<companyId>'.
Offerte per kans (v2.121.11): NDA, verwerkersovereenkomst en SLA horen bij de klant, de offerte bij een verkoopkans. Per kans staat de offerte
in rec['offertes'][kansId] = {offerte, signed, status}; historieregels en Signify-enveloppen dragen opportunityId. `bij_kans(rec, env, kans)`
geeft het beeld voor een kans. De oude offerte op bedrijfsniveau (data.offerte) hoort bij de kans uit de historie (`_eigenaar`) of, als hij
nog niet getekend/definitief is en bij geen kans hoort, bij de eerste kans die hem opent; daar wordt hij bij het opslaan naartoe gekopieerd.
Zonder kans (contractdocumenten vanuit het bedrijf) blijft alles zoals het was.
Rechten: valt onder 'sa.' (sales = directie)."""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from datetime import date, datetime
from pathlib import Path

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .h_contractdocs_tekst import DOCUMENTEN, PAKKETTEN, SUBVERWERKERS, datum_nl, standaard_subverwerkers
from .rechten import is_directie, is_sales

log = logging.getLogger('m365beheer')

INSTELLINGEN = 'contractdocs-instellingen'
INDEX = 'contractdocs-index'
STANDAARD_J = {
    'naam': 'Justdata B.V.', 'handelsnaam': 'Justdata ICT', 'adres': 'Kolkweg 20-01', 'postcode': '8243 PN', 'plaats': 'Lelystad', 'kvk': '65368630',
    'ondertekenaar': '', 'functie': 'Directeur', 'contacten': [],
    'ictContact': {'naam': '', 'rol': 'ICT-contact', 'tel': '', 'email': ''},   # standaard ICT-contact van klanten (meestal iemand van Justdata)
    'website': 'www.justdata.nl', 'email': 'info@justdata.nl', 'btw': 'NL856083690B01', 'iban': '',   # voettekst offerte (v2.104.13)
    'servicedeskTel': '0320-767676', 'servicedeskMail': 'support@justdata.nl', 'escalatieTel': '0320-760809', 'calamiteitTel': '',
    'openingstijden': 'maandag tot en met vrijdag van 08:30 tot 17:00 uur', 'werkdagUren': '8 uur en 30 minuten', 'p1LocatieUren': 'vier',
    'tariefRegulier': 96.25, 'tariefCalamiteit': 127.50,
    'avTitel': 'Algemene voorwaarden voor ICT-dienstverleners (B2B)', 'avDatum': '2023-01-01', 'avGeheimArtikelen': '25 en artikel 26',
    'slaVersie': '1.0', 'meldtermijnUren': 24,
}
LOCATIES = ('Nederland en de Europese Economische Ruimte (EER); beheer op afstand vanuit Nederland. Voor diensten van Microsoft en Kaseya gelden de '
            'door die partijen vastgelegde datacenterlocaties. Doorgifte buiten de EER alleen met een geldige grond volgens artikel 5.')

# Verplichte velden: (veld, label, documenten waarvoor nodig)
VERPLICHT_K = [('naam', 'Statutaire naam van de klant', 'offerte nda vwo sla'), ('kort', 'Korte naam (hierna ...)', 'nda vwo sla'),
               ('adres', 'Adres van de klant', 'nda vwo sla'), ('postcode', 'Postcode van de klant', 'nda vwo sla'), ('plaats', 'Plaats van de klant', 'nda vwo sla'),
               ('kvk', 'KvK-nummer van de klant', 'nda vwo sla'), ('ondertekenaar', 'Ondertekenaar namens de klant', 'offerte nda vwo sla'),
               ('functie', 'Functie en bevoegdheid van de ondertekenaar', 'nda vwo sla'), ('ingangsdatum', 'Ingangsdatum', 'nda vwo sla'),
               ('contacten', 'Minstens een incidentcontact van de klant (naam en telefoon)', 'vwo sla'), ('subverwerkers', 'Subverwerkers', 'vwo')]
VERPLICHT_J = [('naam', 'Naam van Justdata', 'offerte nda vwo sla'), ('adres', 'Adres van Justdata', 'offerte nda vwo sla'), ('kvk', 'KvK-nummer van Justdata', 'offerte nda vwo sla'),
               ('ondertekenaar', 'Ondertekenaar namens Justdata', 'offerte nda vwo sla'), ('functie', 'Functie van de ondertekenaar van Justdata', 'nda vwo sla'),
               ('contacten', 'Incidentcontacten van Justdata', 'vwo'), ('servicedeskTel', 'Telefoon servicedesk', 'sla'),
               ('servicedeskMail', 'E-mail servicedesk', 'sla'), ('tariefRegulier', 'Uurtarief regulier meerwerk', 'sla'),
               ('tariefCalamiteit', 'Uurtarief calamiteiteninzet', 'sla'), ('avDatum', 'Datum algemene voorwaarden', 'nda sla')]


def _json(titel: str, vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(titel, 0 if vers else 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


# ---------------------------------------------------------------- offerte per kans (v2.121.11)
def _okey(kans) -> str:
    try:
        return str(int(kans)) if kans not in (None, '', 0, '0') else ''
    except (TypeError, ValueError):
        return ''


def _eigenaar(rec: dict) -> str:
    """Bij welke kans hoort de oude offerte van het bedrijf (data.offerte)? Vastgelegd, anders de laatste offerteversie met een kans."""
    if rec.get('offerteKans'):
        return _okey(rec['offerteKans'])
    eigen = rec.get('offertes') or {}
    for h in rec.get('history') or []:   # nieuwste eerst; versies van kansen met een eigen offerte tellen niet
        o = _okey(h.get('opportunityId'))
        if 'offerte' in (h.get('docs') or []) and o and o not in eigen:
            return o
    return ''


def _heeft_regels(o) -> bool:
    return isinstance(o, dict) and any(str(r.get('naam') or '').strip() for r in o.get('regels') or [])


def _oude_hoort_bij(rec: dict, k: str) -> bool:
    """Mag kans k de oude offerte van het bedrijf gebruiken? Ja als hij bij k hoort, of als hij bij geen kans hoort en nog loopt
    (niet getekend, niet definitief): dan is hij voor de eerste kans die hem opent. Een afgeronde offerte zonder kans blijft historie."""
    lo = (rec.get('data') or {}).get('offerte')
    if not k or not _heeft_regels(lo):
        return False
    eig = _eigenaar(rec)
    if eig:
        return eig == k
    return not lo.get('contract') and not (rec.get('signed') or {}).get('offerte')


def _per_kans(rec: dict, k: str) -> dict | None:
    per = (rec.get('offertes') or {}).get(k)
    if per is not None:
        return per
    if _oude_hoort_bij(rec, k):
        return {'offerte': rec['data']['offerte'], 'signed': (rec.get('signed') or {}).get('offerte'),
                'status': list((rec.get('status') or {}).get('offerte') or [])}
    return None


def _hoort(opp, k: str, rec: dict) -> bool:
    """Hoort een offerteversie / -envelop (met deze kans) bij het beeld van kans k ('' = het bedrijf zonder kans)?"""
    o = _okey(opp)
    if k:
        return o == k or (not o and _oude_hoort_bij(rec, k))
    return not o or o == _eigenaar(rec) or o not in (rec.get('offertes') or {})


def _zonder_offerte(x: dict, k: str, rec: dict) -> dict | None:
    docs = x.get('docs') or []
    if 'offerte' not in docs or _hoort(x.get('opportunityId'), k, rec):
        return x
    rest = [d for d in docs if d != 'offerte']
    return {**x, 'docs': rest} if rest else None


def bij_kans(rec: dict, env: list[dict] | None, kans) -> tuple[dict, list[dict]]:
    """Beeld van de contractdocumenten voor een kans: de offerte (met akkoord, status, versies en enveloppen) van die kans; NDA,
    verwerkersovereenkomst en SLA van het bedrijf. Alleen lezen; rec zelf blijft ongewijzigd."""
    env = list(env or [])
    k = _okey(kans)
    if not k and not rec.get('offertes'):
        return rec, env
    v = dict(rec)
    data, signed, status = dict(rec.get('data') or {}), dict(rec.get('signed') or {}), dict(rec.get('status') or {})
    if k:
        per = _per_kans(rec, k)
        signed.pop('offerte', None)
        if per is None:
            data.pop('offerte', None)   # nog geen offerte bij deze kans: sa.docs.lees vult een voorstel in
            status['offerte'] = []
        else:
            data['offerte'] = per.get('offerte') or {}
            status['offerte'] = list(per.get('status') or [])
            if per.get('signed'):
                signed['offerte'] = per['signed']
        v['kansSaved'] = per is not None
    v.update(data=data, signed=signed, status=status)
    v['history'] = [y for y in (_zonder_offerte(h, k, rec) for h in rec.get('history') or []) if y is not None]
    return v, [y for y in (_zonder_offerte(e, k, rec) for e in env) if y is not None]


def offertes_per_kans(rec: dict) -> dict:
    """{kansId: offerte} voor alle kansen met een offerte bij dit bedrijf (ook de oude offerte als die bij een kans hoort)."""
    uit = {k: (p or {}).get('offerte') or {} for k, p in (rec.get('offertes') or {}).items()}
    eig = _eigenaar(rec)
    if eig and eig not in uit and _heeft_regels((rec.get('data') or {}).get('offerte')):
        uit[eig] = rec['data']['offerte']
    return uit


def instellingen() -> dict:
    return {**STANDAARD_J, **_json(INSTELLINGEN)}


def _leeg(w) -> bool:
    if isinstance(w, list):
        return not any((str(x.get('naam') or '').strip() and str(x.get('tel') or '').strip()) if isinstance(x, dict) else x for x in w)
    return w is None or str(w).strip() == '' or (isinstance(w, (int, float)) and w == 0 and not isinstance(w, bool))


def ontbreekt(k: dict, j: dict, docs: list[str]) -> list[dict]:
    uit = []
    for wie, lijst, bron in (('klant', VERPLICHT_K, k), ('justdata', VERPLICHT_J, j)):
        for veld, label, voor in lijst:
            nodig = [d for d in docs if d in voor.split()]
            if nodig and _leeg(bron.get(veld)):
                uit.append({'field': veld, 'label': label, 'who': wie, 'docs': nodig})
    if 'offerte' in docs and not any(str(r.get('naam') or '').strip() for r in ((k.get('offerte') or {}).get('regels') or [])):
        uit.append({'field': 'offerte', 'label': 'Minstens een regel in de offerte', 'who': 'klant', 'docs': ['offerte']})
    kvk = re.sub(r'\D', '', str(k.get('kvk') or ''))
    if k.get('kvk') and len(kvk) != 8:
        uit.append({'field': 'kvk', 'label': 'KvK-nummer van de klant heeft geen 8 cijfers', 'who': 'klant', 'docs': docs})
    return uit


def _kort(naam: str) -> str:
    n = re.sub(r'\b(b\.?\s?v\.?|n\.?\s?v\.?|v\.?\s?o\.?\s?f\.?|holding|stichting|vereniging)\b', '', str(naam or ''), flags=re.I)
    return re.sub(r'\s{2,}', ' ', n).strip(' ,.-') or str(naam or '')


def _eerste_volgende_maand() -> str:
    d = date.today()
    return (date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)).isoformat()


def _incidentcontacten(contacten: list, volledig) -> list:
    """Voorstel incidentcontacten van de klant (v2.103.4): de primaire contactpersoon (anders de eerste) plus het vaste ICT-contact uit de
    gegevens van Justdata (meestal iemand van Justdata). Niet meer zomaar de eerste twee contactpersonen uit Autotask."""
    uit = []
    eerst = next((c for c in contacten if volledig(c)), None)
    if eerst:
        uit.append({'naam': volledig(eerst), 'rol': str(eerst.get('title') or ''), 'tel': str(eerst.get('mobilePhone') or eerst.get('phone') or ''),
                    'email': str(eerst.get('emailAddress') or '')})
    ict = instellingen().get('ictContact') or {}
    if isinstance(ict, dict) and str(ict.get('naam') or '').strip():
        ict = {'naam': str(ict['naam']).strip(), 'rol': str(ict.get('rol') or 'ICT-contact'), 'tel': str(ict.get('tel') or ''), 'email': str(ict.get('email') or '')}
        if not any(x['naam'].lower() == ict['naam'].lower() or (ict['email'] and x['email'].lower() == ict['email'].lower()) for x in uit):
            uit.append(ict)
    return uit


def _voorvullen(at, cid: int, kans: dict | None) -> dict:
    """Wat Autotask al weet: bedrijf, contactpersonen, kans, standaardcontract en de samenstelling (pakket en aantallen)."""
    bedrijf = {}
    try:
        x = at.req('GET', f'Companies/{cid}')
        bedrijf = (x or {}).get('item') or {}
    except ApiFout as e:
        log.info('Contractdocumenten: bedrijf %s niet gelezen: %s', cid, e)
    naam = str(bedrijf.get('companyName') or '')
    contacten = []
    try:
        contacten = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': cid}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                             ['id', 'firstName', 'lastName', 'title', 'phone', 'mobilePhone', 'emailAddress', 'primaryContact'], 200)
    except ApiFout:
        pass
    contacten.sort(key=lambda c: not c.get('primaryContact'))
    eerst = contacten[0] if contacten else {}
    volledig = lambda c: ' '.join(p for p in (c.get('firstName'), c.get('lastName')) if p)   # noqa: E731
    contract = ''
    try:
        for c in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid}, {'op': 'eq', 'field': 'status', 'value': 1}],
                          ['id', 'contractName', 'isDefaultContract'], 50):
            if c.get('isDefaultContract') or not contract:
                contract = str(c.get('contractName') or '')
    except ApiFout:
        pass
    cfg, at_ = None, ''
    for v in _json('contract-samenstelling').values():
        if isinstance(v, dict) and str(v.get('company')) == str(cid) and str(v.get('at') or '') >= at_:
            cfg, at_ = v.get('cfg') or {}, str(v.get('at') or '')
    pakket = ('tm' if cfg.get('pakket') is False else (cfg.get('level') or 'none')) if cfg else ''
    omvang = ''
    if cfg:
        omvang = f"{cfg.get('users') or 0} gebruikers" + (f", {cfg.get('servers') or 0} server(s)" if cfg.get('hasServers') else '')
    return {
        'naam': naam, 'kort': _kort(naam), 'omschrijving': '',
        'adres': ', '.join(p for p in (str(bedrijf.get('address1') or '').strip(), str(bedrijf.get('address2') or '').strip()) if p),
        'postcode': str(bedrijf.get('postalCode') or '').strip(), 'plaats': str(bedrijf.get('city') or '').strip(), 'kvk': '',
        'ondertekenaar': volledig(eerst), 'functie': str(eerst.get('title') or ''), 'plaatsTeken': str(bedrijf.get('city') or '').strip(),
        'ingangsdatum': _eerste_volgende_maand(), 'documentdatum': date.today().isoformat(),
        'overeenkomst': (f"Offerte {kans['title']}" if kans and kans.get('title') else contract) or '',
        'pakket': pakket, 'omvang': omvang, 'addendum': False, 'addendumDatum': '',
        'contacten': _incidentcontacten(contacten, volledig),
        'subverwerkers': standaard_subverwerkers(cfg.get('level') if cfg else None, bool(cfg) and cfg.get('pakket') is not False),
        'extraSubverwerkers': [], 'locaties': LOCATIES, 'betrokkenen': 'Medewerkers en ingehuurde krachten', 'bijzondereGegevens': '',
        'exitDagen': 30, 'vestigingen': '', 'calamiteitenroute': '', 'afwijkingen': '',
        'backup': {'m365': True, 'retentieDagen': 365, 'rpoUren': 24, 'rtoUren': 8, 'frequentie': '', 'overig': ''},
        'nda': {'perSchending': 5000, 'perDag': 500, 'maximum': 50000, 'jaren': 3},
        'offerte': _offerte_voorstel(cid, cfg, eerst, kans),
        'website': str(bedrijf.get('webAddress') or ''), 'telefoon': str(bedrijf.get('phone') or ''),
        'beschikbareContacten': [{'naam': volledig(c), 'rol': str(c.get('title') or ''), 'tel': str(c.get('mobilePhone') or c.get('phone') or ''),
                                  'email': str(c.get('emailAddress') or ''), 'id': c.get('id'), 'primary': bool(c.get('primaryContact'))}
                                 for c in contacten if volledig(c)],
    }


def offerte_regels(cfg: dict) -> dict:
    """Regels voor de offerte uit een samenstelling (zelfde berekening als het contract, h_prijzen.bereken)."""
    from . import h_prijzen as P
    m, _ = P.model()
    calc = P.bereken(m, cfg or {})
    uit = []
    tel = {}
    for r in calc.get('lines') or []:
        key = str(r.get('key') or '')
        pre = ('B' if key.startswith('base') else 'V' if key.startswith('extra') else 'E' if key.startswith('dmarc')
               else 'M' if key.startswith('lic') else 'A' if key.startswith('abo') else 'D')
        tel[pre] = tel.get(pre, 0) + 1
        uit.append({'code': f'{pre}-{tel[pre]:03d}', 'naam': str(r.get('name') or ''), 'omschrijving': f"per {r['unit']}" if r.get('unit') and f"per {r['unit']}" not in str(r.get('name') or '') else '',
                    'aantal': r.get('qty') or 1, 'prijs': r.get('price') or 0, 'periode': 'jaar' if r.get('period') == 'year' else 'maand',
                    'key': key, 'unit': r.get('unit') or '', **{k: r[k] for k in ('serviceId', 'aboKey') if r.get(k)}})   # key/serviceId: voor 'definitief maken'
    if calc.get('setup'):
        uit.append({'code': 'S-001', 'naam': 'Eenmalige inrichting (setup)', 'omschrijving': 'Onboarding en inrichting van de omgeving',
                    'aantal': 1, 'prijs': calc['setup'], 'periode': 'eenmalig'})
    niveau = calc.get('level') or 'none'
    inbegrepen = []
    if (cfg or {}).get('pakket') is not False:
        for nv in dict.fromkeys(('none', niveau)):   # een hoger niveau bevat ook alles van Basis
            ib = P.INBEGREPEN.get(nv) or {}
            inbegrepen += (ib.get('org') or []) + (ib.get('user') or []) + ((ib.get('server') or []) if (cfg or {}).get('hasServers') else [])
        inbegrepen = list(dict.fromkeys(inbegrepen))
    return {'regels': uit, 'inbegrepen': inbegrepen, 'pakket': calc.get('levelName') if (cfg or {}).get('pakket') is not False else 'Geen pakket',
            'niveau': niveau if (cfg or {}).get('pakket') is not False else 'tm', 'gebruikers': int((cfg or {}).get('users') or 0) or None,
            'servers': int((cfg or {}).get('servers') or 0) if (cfg or {}).get('hasServers') else 0}


def _offerte_voorstel(cid: int, cfg: dict | None, contact: dict, kans: dict | None) -> dict:
    o = {'nummer': f"OF-{cid}-{date.today():%Y%m%d}", 'titel': 'Offerte systeembeheer', 'intro': '', 'geldigDagen': 30, 'looptijdMaanden': 12,
         'verlengen': True, 'email': str(contact.get('emailAddress') or ''), 'telefoon': str(contact.get('mobilePhone') or contact.get('phone') or ''),
         'regels': [], 'inbegrepen': [], 'opmerkingen': '', 'akkoord': None}
    if kans and kans.get('title'):
        o['titel'] = f"Offerte {kans['title']}"
    if cfg:
        try:
            o.update({k: v for k, v in offerte_regels(cfg).items() if k in ('regels', 'inbegrepen', 'niveau', 'gebruikers', 'servers')})
        except Exception as e:  # noqa: BLE001
            log.info('Offerte: regels uit de samenstelling niet berekend: %s', e)
    return o


NIEUWE_KANS = 999999999   # kijken als een kans die nog niet bestaat (sa.docs.lees {nieuw})


def _vrij_nummer(rec: dict, nummer: str) -> str:
    """v2.141: twee offertes op dezelfde dag voor dezelfde klant krijgen elk een eigen nummer (OF-..., OF-...-2)."""
    in_gebruik = {str(o.get('nummer') or '') for o in offertes_per_kans(rec).values()}
    lo = (rec.get('data') or {}).get('offerte') or {}
    if _heeft_regels(lo):
        in_gebruik.add(str(lo.get('nummer') or ''))
    uit, n = nummer, 2
    while uit in in_gebruik:
        uit, n = f'{nummer}-{n}', n + 1
    return uit


def _is_hardware(r: dict) -> bool:
    """Product dat geleverd wordt. v2.139: een productregel per maand of per jaar is een abonnement (contract), geen levering."""
    return str(r.get('code') or '')[:1].upper() == 'P' and r.get('periode') not in ('maand', 'jaar')


def _dienstnaam(naam: str, periode) -> str:
    """Naam van de Autotask-dienst: per jaar apart, want een dienst heeft in Autotask een vaste periode (anders wordt een jaarbedrag per maand
    gefactureerd of andersom)."""
    naam = str(naam or '').strip()
    return f'{naam[:138]} (per jaar)' if periode == 'jaar' and not re.search(r'jaar|year|annual', naam, re.I) else naam[:150]


def _abos_op_contract(at, cid: int, klant: str, nummer: str, regels: list[dict], o: dict, fouten: list) -> list[dict]:
    """v2.139: abonnementen uit een eenmalige opdracht op het standaard servicedeskcontract van de klant, tegen de offerteprijs (nooit op de
    vaste prijs). Komt vanzelf bij de maandwijzigingen voor Exact. Opnieuw definitief maken zet ze nooit dubbel (o['aboOpContract'])."""
    from .h_abonnementen import dienst_voor, op_standaard
    from .h_autotask import MogelijkVerwerkt
    from .h_prijzen import _dienst
    from .h_wijzigingen import ticket_context
    gedaan = dict(o.get('aboOpContract') or {})
    uit = []
    for i, r in enumerate(regels):
        naam, code, per = str(r.get('naam') or '').strip(), str(r.get('code') or ''), r.get('periode')
        sleutel = f'{code or i}|{naam}'
        if sleutel in gedaan:
            fouten.append(f'{naam}: stond al op het contract van de vorige keer, niet nog eens gezet')
            uit.append(gedaan[sleutel])
            continue
        if code[:1].upper() == 'T':
            fouten.append(f'{naam}: telefonie gaat via IPOne; vraag het aan via Servicedesk > Licenties (telefonie)')
            continue
        try:
            prijs, aantal = round(float(r.get('prijs') or 0), 2), float(r.get('aantal') or 0)
            if aantal < 1 or not aantal.is_integer():
                raise ApiFout('het aantal moet een heel getal zijn')
            if r.get('serviceId'):
                sid = int(r['serviceId'])
            elif r.get('aboKey') and per == 'maand':
                sid = dienst_voor(at, str(r['aboKey']))
            else:
                sid = _dienst(at, {'name': _dienstnaam(naam, per), 'price': prijs, 'unit': str(r.get('unit') or 'stuk'),
                                   **({'period': 'year'} if per == 'jaar' else {})}, {})
            with ticket_context(kind='licentie' if code[:1].upper() == 'M' else 'abonnement', source='offerte',
                                forWho=f"offerte {nummer}, per {'jaar vooraf' if per == 'jaar' else 'maand'}".replace('  ', ' ')):
                waar = op_standaard(at, int(cid), 'service', sid, int(aantal), prijs, klant)
            gedaan[sleutel] = {'name': naam, 'qty': int(aantal), 'price': prijs, 'period': per, 'where': waar}
            uit.append(gedaan[sleutel])
        except MogelijkVerwerkt as e:
            fouten.append(f'abonnement {naam} staat misschien al op het contract: {str(e)[:160]}. Kijk dat eerst na in het bedrijfsvenster voordat je het er zelf op zet')
        except (ApiFout, TypeError, ValueError) as e:
            fouten.append(f'abonnement {naam} staat NIET op het contract: {str(e)[:160]}. Zet het er zelf op in het bedrijfsvenster')
    o['aboOpContract'] = gedaan
    return uit


def _offerte_calc(o: dict, soort: str) -> tuple[dict, list[str]]:
    """Berekening (zoals h_prijzen.bereken) uit de regels van de offerte, met de prijzen en aantallen zoals de klant ze tekende.
    Pakketregels (B/V/E-codes of base./extra.-sleutels) vormen bij Full Service het pakket (Service Bundle); maand- en jaarregels zijn losse
    diensten; eenmalige regels tellen als setup op het contract."""
    from . import h_prijzen as P
    niveau = o.get('niveau') if o.get('niveau') in ('none', 'extra', 'extraPlus') else 'none'
    lines, setup, let_op = [], 0.0, []
    for i, r in enumerate(o.get('regels') or []):
        naam = str(r.get('naam') or '').strip()
        try:
            prijs, aantal = float(r.get('prijs') or 0), float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            continue
        if not naam or not prijs or not aantal:
            continue
        code = str(r.get('code') or '')[:1].upper()
        if _is_hardware(r):   # v2.109: hardware gaat niet op het contract (levering via Voorraad / vaste prijs-ticket)
            let_op.append(f'#P {naam}')   # v2.116.20: gaat bij definitief maken vanzelf op de bestellijst in Voorraad (uit_offerte)
            continue
        if code == 'L' and r.get('periode') == 'eenmalig':   # arbeid: op nacalculatie via tijdregels, niet als setup
            let_op.append(f'{naam}: arbeid wordt gefactureerd op de geboekte uren (tarief Level 1 / Level 2), niet via het contract')
            continue
        if code == 'T':   # telefonie (IPOne) wordt buiten Autotask gefactureerd
            let_op.append(f'{naam}: telefonie gaat via IPOne; vraag het aan via Servicedesk > Licenties (telefonie)')
            continue
        if r.get('periode') == 'eenmalig':
            setup += prijs * aantal
            continue
        eigen = r.get('serviceId') or (r.get('aboKey') and r.get('periode') != 'jaar')   # vaste dienst in Autotask (eigen abonnement: per maand)
        if code in ('A', 'P') and not eigen:
            naam = _dienstnaam(naam, r.get('periode'))
        key = str(r.get('key') or '') or {'B': f'base.r{i}', 'V': f'{niveau}.r{i}', 'E': f'dmarc.r{i}', 'M': f'lic.r{i}', 'A': f'abo.r{i}'}.get(code, f'los.r{i}')
        pakketregel = key.split('.')[0] in ('base', 'extra', 'extraPlus')
        if pakketregel and soort == 'tm':
            let_op.append(f'{naam} (pakket) niet op het contract: gekozen is Time & Materials')
            continue
        lines.append({'key': key, 'name': naam[:150], 'qty': int(aantal) if float(aantal).is_integer() else aantal, 'price': round(prijs, 2),
                      'unit': str(r.get('unit') or 'stuk'), 'amount': round(prijs * aantal, 2),
                      **({'period': 'year'} if r.get('periode') == 'jaar' else {}), **{k: r[k] for k in ('serviceId', 'aboKey') if eigen and r.get(k)}})
    calc = {'lines': lines, 'monthly': round(sum(x['amount'] for x in lines if x.get('period') != 'year'), 2),
            'yearly': round(sum(x['amount'] for x in lines if x.get('period') == 'year'), 2), 'setup': round(setup, 2),
            'countedUsers': int(o.get('gebruikers') or 0) or None, 'level': niveau if soort == 'full' else 'geen',
            'levelName': P.NIVEAUS.get(niveau, 'Geen pakket') if soort == 'full' else 'Geen pakket',
            'bundle': P.BUNDEL.get(niveau) if soort == 'full' else None, 'pakket': soort == 'full'}
    return calc, let_op


@api('sa.offerte.definitief')
def sa_offerte_definitief(c: Ctx, b: dict) -> dict:
    """Offerte definitief maken (v2.105): de klant is akkoord, dus maakt de app het contract in Autotask volgens de offerte:
    Full Service (Recurring Service met het pakket als Service Bundle + losse diensten) of Time & Materials (uurtje factuurtje, losse diensten op
    'Diensten - klant'). Het nieuwe contract komt op Ready to Invoice (Facturatie > Abonnementswijzigingen, Exact). Offerte op akkoord,
    optioneel de kans op gewonnen. b: {companyId, opportunityId?, kind: full|tm, start, months, default, won}"""
    from . import h_autotask as A
    from . import h_prijzen as P
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie maken een offerte definitief.')
    cid = int(b['companyId'])
    rec, _ = bij_kans(_json(f'contractdocs:{cid}', vers=True), [], b.get('opportunityId'))
    data = dict(rec.get('data') or {})
    o = dict(data.get('offerte') or {})
    if not any(str(r.get('naam') or '').strip() for r in o.get('regels') or []):
        raise ApiFout('De offerte heeft nog geen regels.')
    if o.get('contract') and not b.get('again'):
        raise ApiFout(f"Deze offerte is al definitief ({o['contract'].get('at')}): {', '.join(x['name'] for x in o['contract'].get('contracts') or [])}.")
    from .h_contractdocs_tekst import is_klus
    if b.get('kind') == 'klus' or (b.get('kind') in (None, '') and is_klus(o)):
        return _definitief_klus(c, b, cid, rec, data, o)
    soort = 'tm' if b.get('kind') == 'tm' else 'full'
    calc, let_op = _offerte_calc(o, soort)
    if soort == 'full' and not any(x['key'].split('.')[0] in ('base', 'extra', 'extraPlus') for x in calc['lines']):
        raise ApiFout('Er staat geen pakket in de offerte. Kies Time & Materials (uurtje factuurtje) of voeg het pakket toe in de offerte.')
    heeft_hw = any(x.startswith('#P ') for x in let_op)
    hw_fout: list[str] = []
    if heeft_hw and not (o.get('werkTicket') or o.get('werkProject')):   # v2.123.15: hardware altijd via een ticket of project, eerst maken
        from datetime import timezone
        _uitvoering_eisen(b)
        hwr = [r for r in o.get('regels') or [] if _is_hardware(r) and str(r.get('naam') or '').strip()]
        hw_fout = _uitvoering(c, A._at(), b, cid, str(data.get('naam') or ''), str(o.get('nummer') or ''), o, datetime.now(timezone.utc),
                              f"Levering en installatie volgens offerte {o.get('nummer') or ''} (akkoord klant).\n\n" + '\n'.join(f"- {r.get('aantal') or 1}x {r.get('naam')}" for r in hwr))
        data['offerte'] = o
        _bewaar(cid, data=data, kans=b.get('opportunityId'))
    at = A._at()
    cfg = dict(o.get('cfg') or {})
    cfg['users'] = int(o.get('gebruikers') or cfg.get('users') or 0) or None
    nummer = str(o.get('nummer') or '')
    uit = P.maak_contracten(c, at, cid, str(data.get('naam') or ''), calc, cfg, 'offerte', {
        'start': b.get('start') or data.get('ingangsdatum'), 'months': b.get('months') or o.get('looptijdMaanden') or 12,
        'default': b.get('default', True), 'name': ''}, herkomst=f"Volgens offerte {nummer} (akkoord klant).".replace('  ', ' '))
    fouten = list(uit.get('errors') or []) + [x for x in let_op if not x.startswith('#P ')]
    besteld = {'ordered': 0, 'already': 0}
    fouten += hw_fout
    if heeft_hw:   # hardware van de offerte: op de bestellijst, via het gekozen ticket of project
        besteld = _hardware_naar(c, cid, str(data.get('naam') or ''), nummer, b, [r for r in o.get('regels') or [] if _is_hardware(r)], o, fouten)
    ik = str((c.staat.auth.account or {}).get('name') or '')
    o['contract'] = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': ik, 'kind': soort,
                     'contracts': [{'id': x['id'], 'name': x['name'], 'kind': x.get('kind')} for x in uit.get('contracts') or []],
                     'monthly': calc['monthly'], 'yearly': calc['yearly'], 'setup': calc['setup'], 'errors': fouten[:20],
                     'workTicket': o.get('werkTicket'), 'project': o.get('werkProject'),
                     'via': 'project' if o.get('werkProject') else 'ticket' if o.get('werkTicket') else ''}
    data['offerte'] = o
    signed = None if (rec.get('signed') or {}).get('offerte') else ('offerte', {'at': datetime.now().strftime('%d-%m-%Y'), 'by': ik})
    namen = ', '.join(x['name'] for x in o['contract']['contracts'])
    _bewaar_na_contract(cid, data, b.get('opportunityId'), namen, signed=signed,
                        status=(['offerte'], {'at': datetime.now().isoformat(timespec='minutes'), 'by': _door(c), 'kind': 'notitie', 'via': 'handmatig',
                                              'note': 'Definitief: contract ' + namen}))
    gewonnen = None
    if b.get('won') and b.get('opportunityId'):
        try:
            from .h_sales import maak_definitief
            maak_definitief(at, int(b['opportunityId']))
            gewonnen = True
        except ApiFout as e:
            fouten.append(f'kans op gewonnen: {str(e)[:140]}')
            gewonnen = False
    c.L(f"Offerte {nummer} definitief: {', '.join(x['name'] for x in o['contract']['contracts'])}.")
    return {'contract': o['contract'], 'errors': fouten + list(besteld.get('stockErrors') or []), 'won': gewonnen, 'ordered': besteld['ordered'],
            'fromStock': besteld.get('fromStock') or []}


def _bewaar_na_contract(cid: int, data: dict, kans, namen: str, **extra) -> None:
    """Het contract staat al in Autotask: lukt bewaren niet, zeg dan duidelijk dat opnieuw proberen een tweede contract maakt."""
    try:
        _bewaar(cid, data=data, kans=kans, **extra)
    except ApiFout as e:
        raise ApiFout(f'Het contract is gemaakt in Autotask ({namen}), maar de app kon dat niet bij de offerte bewaren: {str(e)[:160]} '
                      'Maak de offerte niet nog eens definitief; kijk het contract na in Autotask.', e.status) from e


def _definitief_klus(c: Ctx, b: dict, cid: int, rec: dict, data: dict, o: dict) -> dict:
    """v2.122.11: eenmalige opdracht (producten, werk, inrichting): GEEN contract met looptijd of verlenging en niet het standaardcontract.
    - Werk en eenmalige kosten (arbeid L, S/X): een vaste prijs-contract (Fixed Price, mijlpaal = het offertebedrag) met een werkticket
      'Uitvoering offerte <nr>' in de L1-queue; uren op dat ticket vallen onder de vaste prijs.
    - Abonnementen die bij een product horen (v2.139, klus_abo): op het standaardcontract van de klant, per maand of per jaar (_abos_op_contract).
    - Hardware (P): op de bestellijst met het leverticket (bij binnenkomst op het ticket tegen de offerteprijs, gefactureerd na levering)."""
    from datetime import timezone
    from . import h_autotask as A
    from .h_contracten import vast_contract
    from .h_contractdocs_tekst import klus_abo, klus_regels
    at = A._at()
    nummer = str(o.get('nummer') or '')
    klant = str(data.get('naam') or '')
    alle = klus_regels([r for r in o.get('regels') or [] if str(r.get('naam') or '').strip()])
    abos = [r for r in alle if klus_abo(r)]
    regels = [r for r in alle if not klus_abo(r)]
    werk = [r for r in regels if str(r.get('code') or '')[:1].upper() != 'P']
    hw = [r for r in regels if str(r.get('code') or '')[:1].upper() == 'P']

    def bedrag(r):
        try:
            return float(r.get('prijs') or 0) * float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            return 0.0
    werk_bedrag = round(sum(bedrag(r) for r in werk), 2)
    uren = round(sum(float(r.get('aantal') or 0) for r in werk if str(r.get('code') or '')[:1].upper() == 'L'), 2)
    fouten: list[str] = []
    contracten: list[dict] = []
    # v2.123.14/15: werk en hardware lopen via een ticket OF via een project, nooit allebei, altijd met iemand die het uitvoert;
    # geen losse hardwaretickets meer
    nodig = (werk_bedrag > 0 or bool(hw)) and not (o.get('werkTicket') or o.get('werkProject'))
    if nodig:
        _uitvoering_eisen(b)
    try:
        start = datetime.fromisoformat(str(b.get('start') or o.get('uitvoerdatum') or date.today().isoformat())[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        start = datetime.now(timezone.utc)
    oms = '\n'.join(f"- {r.get('aantal') or 1}x {r.get('naam')}" for r in werk + hw)
    if nodig:   # v2.123.15: eerst waar het via loopt; mislukt dat, dan stopt alles en is er nog niets gemaakt (niets zwevends)
        prijs = f'Vaste prijs werk: EUR {werk_bedrag:.2f}{f" ({uren:g} uur)" if uren else ""}. ' if werk_bedrag > 0 else ''
        fouten += _uitvoering(c, at, b, cid, klant, nummer, o, start, f'Eenmalige opdracht volgens offerte {nummer} (akkoord klant). {prijs}\n\n{oms}')
        data['offerte'] = o   # direct bewaren: opnieuw proberen gebruikt dit ticket/project, nooit een tweede
        _bewaar(cid, data=data, kans=b.get('opportunityId'))
    if werk_bedrag > 0 and not o.get('werkContract'):
        vc = vast_contract(at, cid, f"Offerte {nummer} - {klant}".strip(' -')[:100], werk_bedrag, uren, start, 3,
                           f"Eenmalige opdracht volgens offerte {nummer} (akkoord klant).\n" + '\n'.join(f"- {r.get('aantal') or 1}x {r.get('naam')}" for r in werk),
                           b.get('opportunityId'),
                           # audit C1: de mijlpaal onthoudt waar het werk loopt (ook als het koppelen hieronder mislukt)
                           drager=(('ticket', o['werkTicket']['id'], o['werkTicket'].get('ticketNumber') or '') if (o.get('werkTicket') or {}).get('id')
                                   else ('project', o['werkProject']['id'], o['werkProject'].get('name') or '') if (o.get('werkProject') or {}).get('id') else None))
        if vc.get('milestoneError'):
            fouten.append(f"mijlpaal vaste prijs: {vc['milestoneError']}")
        o['werkContract'] = {'id': vc['id'], 'name': vc['name']}
        data['offerte'] = o   # direct bewaren: opnieuw proberen maakt nooit een tweede contract
        _bewaar_na_contract(cid, data, b.get('opportunityId'), vc['name'])
        # het ticket of project op het vaste prijs-contract, zodat de uren eronder vallen
        doel = ('Tickets', o['werkTicket']['id']) if o.get('werkTicket') else ('Projects', o['werkProject']['id']) if o.get('werkProject') else None
        if doel:
            try:
                at.req('PATCH', doel[0], {'id': int(doel[1]), 'contractID': int(vc['id'])})
            except ApiFout as e:
                fouten.append(f"{'ticket' if doel[0] == 'Tickets' else 'project'} aan het vaste prijs-contract koppelen: {str(e)[:140]}")
    if o.get('werkContract'):
        contracten.append({**o['werkContract'], 'kind': 'fixed'})
    besteld = {'ordered': 0, 'already': 0}
    if hw:
        besteld = _hardware_naar(c, cid, klant, nummer, b, regels, o, fouten)
    op_contract = _abos_op_contract(at, cid, klant, nummer, abos, o, fouten) if abos else []
    if op_contract:   # direct bewaren: nog een keer proberen zet ze nooit dubbel op het contract
        data['offerte'] = o
        _bewaar(cid, data=data, kans=b.get('opportunityId'))
    ik = str((c.staat.auth.account or {}).get('name') or '')
    o['contract'] = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': ik, 'kind': 'klus', 'contracts': contracten,
                     'monthly': round(sum(bedrag(r) for r in abos if r['periode'] == 'maand'), 2),
                     'yearly': round(sum(bedrag(r) for r in abos if r['periode'] == 'jaar'), 2), 'abos': op_contract, 'setup': round(werk_bedrag + sum(bedrag(r) for r in hw), 2), 'errors': fouten[:20],
                     'workTicket': o.get('werkTicket'), 'project': o.get('werkProject'),
                     'via': 'project' if o.get('werkProject') else 'ticket' if o.get('werkTicket') else '',
                     'deliveryTicket': o.get('leverTicket') or (o.get('werkTicket') if hw and not o.get('werkProject') else None)}
    if not o.get('werkTicket') and not o.get('werkProject') and nodig:
        fouten.append('er is geen ticket of project gemaakt: koppel de hardware in Voorraad aan een ticket of project')
        o['contract']['errors'] = fouten[:20]
    data['offerte'] = o
    signed = None if (rec.get('signed') or {}).get('offerte') else ('offerte', {'at': datetime.now().strftime('%d-%m-%Y'), 'by': ik})
    wat = ', '.join([x['name'] for x in contracten] + ([f"{len(hw)} product(en) op de bestellijst"] if hw else [])) or 'geen regels met een bedrag'
    _bewaar(cid, data=data, signed=signed, kans=b.get('opportunityId'),
            status=(['offerte'], {'at': datetime.now().isoformat(timespec='minutes'), 'by': _door(c), 'kind': 'notitie', 'via': 'handmatig',
                                  'note': 'Definitief (eenmalige opdracht): ' + wat}))
    gewonnen = None
    if b.get('won') and b.get('opportunityId'):
        try:
            from .h_sales import maak_definitief
            maak_definitief(at, int(b['opportunityId']))
            gewonnen = True
        except ApiFout as e:
            fouten.append(f'kans op gewonnen: {str(e)[:140]}')
            gewonnen = False
    c.L(f"Offerte {nummer} definitief (eenmalige opdracht): {wat}.")
    return {'contract': o['contract'], 'errors': fouten + list(besteld.get('stockErrors') or []), 'won': gewonnen, 'ordered': besteld['ordered'],
            'fromStock': besteld.get('fromStock') or []}


def _uitvoering_eisen(b: dict) -> None:
    """v2.123.15: ticket OF project, altijd met wie het uitvoert (controle vooraf, voordat er iets in Autotask komt)."""
    via = str(b.get('via') or '')
    if via not in ('ticket', 'project'):
        raise ApiFout('Kies hoe het wordt uitgevoerd: via een ticket (klein werk) of via een project (groter werk). Hardware komt daar ook op.')
    if via == 'ticket' and not b.get('assignee'):
        raise ApiFout('Kies wie het ticket uitvoert.')
    if via == 'project' and not b.get('leadId'):
        raise ApiFout('Kies de projectleider: wie voert dit project uit?')
    if via == 'project' and not b.get('opportunityId'):
        raise ApiFout('Een project kan alleen bij een saleskans. Kies "via een ticket" of maak eerst een kans.')


def _uitvoering(c: Ctx, at, b: dict, cid: int, klant: str, nummer: str, o: dict, start, omschrijving: str, contract=None) -> list[str]:
    """Het ticket ('Uitvoering offerte <nr>', op naam van de uitvoerder) of het project (met projectleider) waar werk en hardware via lopen.
    Zet o['werkTicket'] of o['werkProject']; geeft fouten terug."""
    from . import h_autotask as A
    fouten: list[str] = []
    if str(b.get('via')) == 'ticket':
        try:
            t = A._nieuw_ticket(at, cid, f'Uitvoering offerte {nummer}'.strip(), omschrijving, A._ik(at), A._instellingen(),
                                contract=int(contract) if contract else None, zelf=False)
            o['werkTicket'] = {'id': t.get('id'), 'ticketNumber': t.get('number') or '', 'title': f'Uitvoering offerte {nummer}'.strip()}
            try:   # nooit een ticket zonder behandelaar
                A.wijs_ticket_toe(at, int(t['id']), int(b['assignee']))
                o['werkTicket']['assignee'] = next((m['name'] for m in A.echte_resources(at) if m['id'] == int(b['assignee'])), '')
            except (ApiFout, KeyError, TypeError, ValueError) as e:
                fouten.append(f'ticket toewijzen: {str(e)[:140]}')
        except ApiFout as e:
            raise ApiFout(f'Het ticket kon niet worden gemaakt ({str(e)[:160]}). Er is nog niets in Autotask gezet; probeer het opnieuw.')
    else:
        from .h_projecten import pr_vankans
        try:
            pr = pr_vankans(c, {'opportunityId': b['opportunityId'], 'leadId': b['leadId'], 'templateId': b.get('templateId') or None, 'plan': b.get('plan'),
                                'name': b.get('projectName') or f'Offerte {nummer} - {klant}'.strip(' -'), 'start': start.strftime('%Y-%m-%d'),
                                'end': b.get('end') or None, 'description': omschrijving})
            pj = (at.req('GET', f"Projects/{int(pr['id'])}") or {}).get('item') or {}
            o['werkProject'] = {'id': int(pr['id']), 'number': pj.get('projectNumber') or '', 'name': pj.get('projectName') or ''}
            fouten += [f'template: {x}' for x in pr.get('errors') or []]
        except ApiFout as e:
            raise ApiFout(f'Het project kon niet worden gemaakt ({str(e)[:160]}). Er is nog niets in Autotask gezet; probeer het opnieuw.')
    return fouten


def _hardware_naar(c: Ctx, cid: int, klant: str, nummer: str, b: dict, regels: list, o: dict, fouten: list) -> dict:
    """Hardware van de offerte op de bestellijst, met het ticket of project als bestemming (uit voorraad: direct daarop)."""
    from .h_bestelproces import uit_offerte
    try:
        if o.get('werkProject'):
            return uit_offerte(c, cid, klant, nummer, b.get('opportunityId'), regels, project=o['werkProject'], voorraad=b.get('fromStock') or [])
        return uit_offerte(c, cid, klant, nummer, b.get('opportunityId'), regels, ticket=o.get('werkTicket') or o.get('leverTicket'),
                           voorraad=b.get('fromStock') or [])
    except Exception as e:  # noqa: BLE001
        fouten.append(f'hardware op de bestellijst zetten: {str(e)[:140]}')
        return {'ordered': 0, 'already': 0}


def werk_naar_project(c: Ctx, at, cid: int, kans, pid: int) -> dict:
    """v2.123.14: project OF ticket. Wordt van een kans met een werkticket ('Uitvoering offerte ...') alsnog een project gemaakt, dan neemt het
    project het werk over: bestellingen die nog moeten komen gaan naar het project en het werkticket wordt gesloten met een notitie (geboekte tijd
    blijft er gewoon op staan). Staat er al hardware op het ticket, dan blijft het in Autotask open voor de facturatie; in de app is het
    daarna nergens meer als ticket te zien (h_uitvoering)."""
    from . import h_autotask as A
    rec, _ = bij_kans(_json(f'contractdocs:{int(cid)}', vers=True), [], kans)
    data = dict(rec.get('data') or {})
    o = dict(data.get('offerte') or {})
    t = o.get('werkTicket')
    if not t or not t.get('id') or (o.get('werkNaarProject') or {}).get('closed'):
        return {}
    tid = int(t['id'])
    pj = (at.req('GET', f'Projects/{int(pid)}') or {}).get('item') or {}
    proj = {'id': int(pid), 'number': pj.get('projectNumber') or '', 'name': pj.get('projectName') or ''}
    # bestellingen die nog niet binnen zijn: naar het project
    from .h_voorraad import _lock, _stand, _bewaar as v_bewaar
    verplaatst = 0
    with _lock:
        st = _stand(True)
        for x in st['orders']:
            if str(x.get('ticketId') or '') == str(tid) and not x.get('receivedAt') and not x.get('charged') and x.get('status') not in ('geannuleerd', 'retour', 'beschadigd'):
                for k in ('ticketId', 'ticketNumber', 'ticketTitle'):
                    x.pop(k, None)
                x.update(projectId=int(pid), projectName=proj['name'][:150])
                verplaatst += 1
        if verplaatst:
            v_bewaar(st)
    hw = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': tid}], ['id'], 5)
    pnaam = f"{proj['number']} {proj['name']}".strip()
    tekst = f"Het werk van offerte {o.get('nummer') or ''} loopt via project {pnaam}. Boek tijd en plan het werk daar.".replace('  ', ' ')
    closed, reden = False, ''
    if hw:
        reden = 'er staat al hardware op het ticket'
        tekst += f" Dit ticket blijft open omdat {reden}."
    inst = A._instellingen()
    try:
        A._notitie(at, tid, 'Werk loopt via het project', tekst, inst)
    except ApiFout as e:
        log.info('Notitie werkticket %s: %s', tid, e)
    if not hw:
        klaar = A.eindstatussen(at, inst).get('complete')
        try:
            at.req('PATCH', 'Tickets', {'id': tid, 'status': klaar, 'resolution': tekst[:3000]})
            closed = True
        except ApiFout as e:
            reden = f'sluiten lukte niet: {str(e)[:140]}'
    o['werkNaarProject'] = {'project': proj, 'closed': closed, 'reason': reden, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'moved': verplaatst}
    o['werkProject'] = proj
    from .h_uitvoering import vergeet
    vergeet()
    if o.get('contract'):
        o['contract'] = {**o['contract'], 'project': proj, 'via': 'project', 'workTicketClosed': closed}
        if (o['contract'].get('deliveryTicket') or {}).get('id') == tid and not hw:
            o['contract']['deliveryTicket'] = None
    data['offerte'] = o
    _bewaar(cid, data=data, kans=kans)
    c.L(f"Werkticket {t.get('ticketNumber') or tid}: werk loopt via project {pnaam}" + ('; ticket gesloten' if closed else f'; ticket blijft open ({reden})')
        + (f'; {verplaatst} bestelling(en) naar het project' if verplaatst else '') + '.')
    return {'ticket': t, 'closed': closed, 'reason': reden, 'moved': verplaatst, 'project': proj}


@api('sa.werk.naarproject')
def sa_werk_naarproject(c: Ctx, b: dict) -> dict:
    """{companyId, opportunityId}: het werkticket van een opdracht die ook een project heeft, laten overnemen door dat project."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie.')
    at = A._at()
    pr = at.query('Projects', [{'op': 'eq', 'field': 'opportunityID', 'value': int(b['opportunityId'])}], ['id'], 1)
    if not pr:
        raise ApiFout('Deze kans heeft (nog) geen project.')
    uit = werk_naar_project(c, at, int(b['companyId']), b['opportunityId'], int(pr[0]['id']))
    if not uit:
        raise ApiFout('Er is geen open werkticket om over te nemen.')
    return uit


def _leverticket(at, cid: int, nummer: str, o: dict) -> dict | None:
    """v2.118: één ticket 'Levering hardware offerte <nr>' waar de bestelde hardware bij binnenkomst op komt (TicketCharges tegen de
    offerteprijs), zodat Facturatie hem factureert. Bestaat het al (opnieuw definitief), dan dat ticket."""
    from . import h_autotask as A
    if o.get('leverTicket'):
        return o['leverTicket']
    titel = f'Levering hardware offerte {nummer}'.strip()
    try:
        bestaand = at.query('Tickets', [{'op': 'eq', 'field': 'companyID', 'value': int(cid)}, {'op': 'eq', 'field': 'title', 'value': titel}],
                            ['id', 'ticketNumber', 'title'], 1)
        if bestaand:
            o['leverTicket'] = bestaand[0]
            return bestaand[0]
        hw = [f"- {r.get('aantal') or 1}x {r.get('naam')}" for r in o.get('regels') or [] if str(r.get('code') or '')[:1].upper() == 'P']
        t = A._nieuw_ticket(at, int(cid), titel, 'Hardware uit de offerte (akkoord klant). Bij binnenkomst komt elk product op dit ticket '
                            'tegen de offerteprijs; rond het ticket af na levering, dan factureert Facturatie de producten.\n\n' + '\n'.join(hw),
                            A._ik(at), A._instellingen())
        o['leverTicket'] = {'id': t.get('id'), 'ticketNumber': t.get('number') or '', 'title': titel}
        return o['leverTicket']
    except ApiFout as e:
        log.info('Leverticket offerte %s: %s', nummer, e)
        return None


@api('sa.docs.offerte.regels')
def sa_docs_offerte_regels(c: Ctx, b: dict) -> dict:
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie maken offertes.')
    return offerte_regels(b.get('cfg') or {})


@api('sa.docs.lees')
def sa_docs_lees(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    cid = int(b['companyId'])
    at = A._at()
    kans = None
    if b.get('opportunityId'):
        try:
            kans = (at.req('GET', f"Opportunities/{int(b['opportunityId'])}") or {}).get('item')
        except ApiFout:
            kans = None
    rec = _json(f'contractdocs:{cid}')
    # v2.141 nieuw: offerte waar nog geen kans bij is (die komt er pas bij opslaan of versturen): leeg, of de lopende offerte zonder kans
    opgeslagen, env = bij_kans(rec, _enveloppen(cid), NIEUWE_KANS if b.get('nieuw') and not b.get('opportunityId') else b.get('opportunityId'))
    vers = _voorvullen(at, cid, kans)
    vers['offerte']['nummer'] = _vrij_nummer(rec, vers['offerte']['nummer'])
    data = {**vers, **(opgeslagen.get('data') or {})} if opgeslagen.get('data') else vers
    data['beschikbareContacten'] = vers['beschikbareContacten']   # altijd actueel uit Autotask
    data['documentdatum'] = date.today().isoformat() if not opgeslagen.get('data') else data.get('documentdatum') or date.today().isoformat()
    j = instellingen()
    return {'data': data, 'autotask': {k: vers[k] for k in ('naam', 'adres', 'postcode', 'plaats', 'ondertekenaar', 'functie', 'pakket', 'omvang', 'overeenkomst')},
            'settings': j, 'canSettings': is_directie(c.staat), 'subprocessors': SUBVERWERKERS, 'packages': PAKKETTEN,
            'missing': ontbreekt(data, j, list(DOCUMENTEN)), 'history': [_versie_uit(h) for h in opgeslagen.get('history') or []], 'signed': opgeslagen.get('signed') or {},
            'saved': bool(opgeslagen.get('kansSaved', opgeslagen.get('data'))), 'docs': [{'key': k, 'name': v[0]} for k, v in DOCUMENTEN.items()],
            'docState': doc_staat(opgeslagen, env)}


def _schoon(data: dict) -> dict:
    d = {k: v for k, v in (data or {}).items() if k not in ('beschikbareContacten',)}
    d['contacten'] = [x for x in d.get('contacten') or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()]
    d['subverwerkers'] = [s for s in d.get('subverwerkers') or [] if any(s == x['key'] for x in SUBVERWERKERS)]
    return d


def versie_id(h: dict) -> str:
    """Oude regels hebben nog geen id: vast id uit tijd, maker en documenten."""
    import hashlib
    return str(h.get('id') or hashlib.sha1(f"{h.get('at')}|{h.get('by')}|{','.join(h.get('docs') or [])}|{','.join(h.get('formats') or [])}".encode()).hexdigest()[:10])


def _index(cid: int, naam: str = '', kans=None, weg: bool = False, kans_als_leeg: bool = False) -> None:
    """Index van klanten met contractdocumenten (voor het overzicht in Sales). kans_als_leeg: alleen een kans zetten als er nog geen is
    (een offerte bij een latere kans, bijv. een upgrade, verplaatst NDA/VWO/SLA niet naar die kans)."""
    from .h_afwijkingen import muteer

    def doe(d: dict) -> None:
        if weg:
            d.pop(str(cid), None)
            return
        oud = d.get(str(cid)) or {}
        d[str(cid)] = {'company': naam or oud.get('company') or '',
                       'opportunityId': (oud.get('opportunityId') or kans) if kans_als_leeg else (kans or oud.get('opportunityId')),
                       'at': datetime.now().isoformat(timespec='minutes')}
    try:
        muteer(INDEX, doe)
    except Exception as e:  # noqa: BLE001 - de index is hulp, het document zelf is al bewaard
        log.info('Contractdocumenten-index bijwerken: %s', e)


def _bewaar(cid: int, data: dict | None = None, history: dict | None = None, signed: tuple | None = None, weg: str | None = None,
            kans=None, status: tuple | None = None, scherm: bool = False) -> dict:
    """status = (docs, {at, by, kind, via, note}): regel in de statushistorie per document (v2.104.13).
    Met kans (v2.121.11): de offerte, het akkoord en de status van de offerte gaan naar de opslag van die kans (rec['offertes']). De oude
    offerte van het bedrijf wordt alleen bijgewerkt als hij bij deze kans hoort (of er nog geen is), zodat contractdocumenten zonder kans
    (SLA: afgenomen diensten) hetzelfde blijven werken.
    scherm = de gegevens komen uit een geopend venster: wat er intussen al uitgevoerd is (contract, ticket, project) blijft zoals het
    bewaard is. Anders zou een ouder venster 'definitief' wissen en kwam er een tweede contract."""
    from .h_afwijkingen import muteer
    k = _okey(kans)

    def doe(d: dict) -> tuple[dict, bool]:   # kan opnieuw lopen als een collega net eerder schreef
        per = None
        spiegel = True   # ook op bedrijfsniveau bijwerken (zoals voor v2.121.11)
        if k and (data is not None and 'offerte' in data or signed and signed[0] == 'offerte' or status and 'offerte' in status[0]):
            if not d.get('offerteKans') and _eigenaar(d):   # eigenaar van de oude offerte vastleggen voordat er kansen bij komen
                d['offerteKans'] = int(_eigenaar(d))
            offs = d.setdefault('offertes', {})
            if k not in offs:   # eerste keer: de oude offerte die bij deze kans hoort meenemen (historie blijft compleet)
                oud = _per_kans(d, k)
                offs[k] = json.loads(json.dumps(oud)) if oud else {}
            per = offs[k]
            spiegel = _oude_hoort_bij(d, k) or not _heeft_regels((d.get('data') or {}).get('offerte'))
            if spiegel:
                d['offerteKans'] = int(k)
        if status:
            st = d.setdefault('status', {})
            for key in status[0]:
                if key == 'offerte' and per is not None:
                    per['status'] = ([*(per.get('status') or []), status[1]])[-50:]
                    if not spiegel:
                        continue
                st[key] = ([*(st.get(key) or []), status[1]])[-50:]
        if data is not None:
            nieuw = _schoon(data)
            had = (per if per is not None else d.get('data') or {}).get('offerte') or {}
            if scherm and had and isinstance(nieuw.get('offerte'), dict) and str(nieuw['offerte'].get('nummer') or '') == str(had.get('nummer') or ''):
                nieuw['offerte'] = {**{x: w for x, w in nieuw['offerte'].items() if x not in UITGEVOERD}, **{x: had[x] for x in UITGEVOERD if x in had}}
            if per is not None and 'offerte' in nieuw:
                per['offerte'] = nieuw['offerte']
                if not spiegel:   # offerte van een latere kans: de offerte van het bedrijf blijft staan
                    if 'offerte' in (d.get('data') or {}):
                        nieuw['offerte'] = d['data']['offerte']
                    else:
                        nieuw.pop('offerte', None)
            d['data'] = nieuw
        if history:
            history.setdefault('id', uuid.uuid4().hex[:10])
            if k and not history.get('opportunityId'):
                history['opportunityId'] = int(k)
            oud = d.get('history') or []
            for h in oud[8:]:   # momentopnamen alleen van de laatste 8 versies (grootte van de gedeelde opslag)
                h.pop('data', None)
            d['history'] = ([history] + oud)[:30]
        if weg:
            d['history'] = [h for h in d.get('history') or [] if versie_id(h) != weg]
        if signed:
            if signed[0] == 'offerte' and per is not None:
                if signed[1]:
                    per['signed'] = signed[1]
                else:
                    per.pop('signed', None)
            if signed[0] != 'offerte' or per is None or spiegel:
                s = d.setdefault('signed', {})
                if signed[1]:
                    s[signed[0]] = signed[1]
                else:
                    s.pop(signed[0], None)
        return d, per is not None
    d, apart = muteer(f'contractdocs:{cid}', doe)
    if data is not None or history:
        alleen_offerte = apart or bool(history and set(history.get('docs') or []) <= {'offerte'})
        _index(cid, str((d.get('data') or {}).get('naam') or ''), kans, kans_als_leeg=alleen_offerte)
    return d


@api('sa.docs.opslaan')
def sa_docs_opslaan(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _bewaar(int(b['companyId']), b.get('data') or {}, kans=b.get('opportunityId'), scherm=True)
    return {'missing': ontbreekt(_schoon(b.get('data') or {}), instellingen(), list(DOCUMENTEN))}


@api('sa.kans.bedrag')
def sa_kans_bedrag(c: Ctx, b: dict) -> dict:
    """{companyId, opportunityId}: v2.141 het bedrag van de kans volgt de offerte (eenmalig + per maand x 12 + per jaar), zoals bij een
    offerteaanvraag. Alleen als er regels met een bedrag zijn; verder blijft de kans zoals hij is."""
    from . import h_autotask as A
    from .h_contractdocs_tekst import is_klus, klus_regels, offerte_totalen
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie.')
    k = _okey(b.get('opportunityId'))
    o = offertes_per_kans(_json(f"contractdocs:{int(b['companyId'])}", vers=True)).get(k) or {}
    regels = [r for r in o.get('regels') or [] if str(r.get('naam') or '').strip()]
    t = offerte_totalen(klus_regels(regels) if is_klus(o) else regels)
    totaal = round(t['eenmalig'] + t['maand'] * 12 + t['jaar'], 2)
    if not k or not totaal:
        return {'amount': None}
    A._at().req('PATCH', 'Opportunities', {'id': int(k), 'amount': totaal, 'onetimeRevenue': t['eenmalig'] or None,
                                           'monthlyRevenue': round(t['maand'] + t['jaar'] / 12, 2) or None})
    from .h_sales import vergeet
    vergeet()
    return {'amount': totaal}


@api('sa.docs.instellingen')
def sa_docs_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie wijzigt de gegevens van Justdata in de contractdocumenten.')
    nieuw = {k: v for k, v in (b.get('settings') or {}).items() if k in STANDAARD_J}
    if 'contacten' in nieuw:
        nieuw['contacten'] = [x for x in nieuw['contacten'] or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()]
    for k in ('tariefRegulier', 'tariefCalamiteit', 'meldtermijnUren'):
        if k in nieuw:
            try:
                nieuw[k] = float(str(nieuw[k]).replace(',', '.'))
            except ValueError:
                raise ApiFout(f'{k}: vul een getal in.')  # noqa: B904
    from .h_afwijkingen import muteer
    muteer(INSTELLINGEN, lambda d: d.update(nieuw))
    c.L('Gegevens van Justdata voor de contractdocumenten bijgewerkt.')
    return {'settings': instellingen()}


OPENEN = True          # testmodus: geen Verkenner openen
BASIS = None           # testmodus: map in TEMP i.p.v. Downloads


def _map(klant: str) -> Path:
    basis = BASIS or Path.home() / 'Downloads'
    if not basis.is_dir():
        basis = Path.home()
    m = basis / 'Contractdocumenten' / (re.sub(r'[\\/:*?"<>|]+', '_', klant).strip() or 'klant')
    m.mkdir(parents=True, exist_ok=True)
    return m


def _bijlage(at, cid: int, kid: int | None, naam: str, data: bytes) -> dict | None:
    body = {'attachmentType': 'FILE_ATTACHMENT', 'title': naam[:255], 'fullPath': naam, 'data': base64.b64encode(data).decode(), 'publish': 1}
    paden = ([(f'Opportunities/{kid}/Attachments', 'OpportunityAttachments', kid)] if kid else []) + [(f'Companies/{cid}/Attachments', 'CompanyAttachments', cid)]
    laatste = None
    for kind, los, ouder in paden:
        try:
            x = at.req('POST', kind, body) or {}
            return {'path': kind, 'id': x.get('itemId') or x.get('id')}
        except ApiFout as e:
            laatste = e
            if e.status in (404, 405):
                try:
                    x = at.req('POST', los, {**body, 'parentID': ouder}) or {}
                    return {'path': los, 'id': x.get('itemId') or x.get('id')}
                except ApiFout as e2:
                    laatste = e2
    if laatste:
        raise laatste
    return None


@api('sa.docs.maken')
def sa_docs_maken(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_contractdocs_pdf import maak_docx, maak_pdf
    from .h_rapport import _openen
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie maken contractdocumenten.')
    cid = int(b['companyId'])
    docs = [d for d in (b.get('docs') or list(DOCUMENTEN)) if d in DOCUMENTEN]
    if not docs:
        raise ApiFout('Kies minstens een document.')
    vormen = [v for v in (b.get('formats') or ['pdf']) if v in ('pdf', 'docx')] or ['pdf']
    data = _schoon(b.get('data') or {})
    j = instellingen()
    mist = ontbreekt(data, j, docs)
    concept = bool(b.get('concept'))
    if mist and not concept:
        raise ApiFout('Nog niet compleet: ' + '; '.join(m['label'] for m in mist) + '. Vul dit aan of maak een concept.')
    k, jj = dict(data), dict(j)
    for m in mist:   # concept: open plekken zichtbaar maken
        doel = k if m['who'] == 'klant' else jj
        if m['field'] == 'contacten':
            doel['contacten'] = [{'naam': '[invullen: naam en telefoon]'}]
        elif m['field'] == 'offerte':   # het offerteblok blijft een dict; de PDF toont 'Nog geen regels'
            doel['offerte'] = dict(doel.get('offerte') or {}) if isinstance(doel.get('offerte'), dict) else {}
        elif m['field'] != 'subverwerkers':
            doel[m['field']] = f"[invullen: {m['label'].lower()}]"
    _bewaar(cid, data, kans=b.get('opportunityId'), scherm=True)
    map_ = _map(k.get('kort') or k.get('naam') or f'klant {cid}')
    stempel = datetime.now().strftime('%Y-%m-%d')
    gemaakt, bijlagen = [], []
    for key in docs:
        doc = DOCUMENTEN[key][1](k, jj)
        if concept and mist:
            doc['kop'] += ' · concept'
            doc['bestand'] += ' (concept)'
        basis = re.sub(r'[\\/:*?"<>|]+', '_', f"{doc['bestand']} {stempel}")
        for vorm in vormen:
            inhoud = maak_pdf(doc, jj) if vorm == 'pdf' else maak_docx(doc, jj)
            pad = map_ / f'{basis}.{vorm}'
            try:
                pad.write_bytes(inhoud)
            except PermissionError:
                pad = map_ / f"{basis} {datetime.now():%H%M%S}.{vorm}"   # staat nog open in Word/PDF-lezer
                pad.write_bytes(inhoud)
            gemaakt.append({'doc': key, 'format': vorm, 'path': str(pad), 'name': pad.name})
            if vorm == 'pdf' and not (concept and mist):   # een concept hoort niet bij de kans in Autotask
                bijlagen.append((pad.name, inhoud))
    fout_bijlage = ''
    bijlage_ids = []
    if b.get('attach') and bijlagen:
        at = A._at()
        kid = int(b['opportunityId']) if b.get('opportunityId') else None
        for naam, inhoud in bijlagen:
            try:
                x = _bijlage(at, cid, kid, naam, inhoud)
                if x and x.get('id'):
                    bijlage_ids.append({**x, 'name': naam})
            except ApiFout as e:
                fout_bijlage = str(e)
                log.info('Contractdocument %s niet als bijlage in Autotask: %s', naam, e)
    door = ''
    try:
        door = str((c.staat.auth.account or {}).get('name') or (c.staat.auth.account or {}).get('username') or '')
    except Exception:  # noqa: BLE001
        pass
    versie = {'at': datetime.now().isoformat(timespec='minutes'), 'by': door, 'docs': docs, 'formats': vormen,
                          'concept': bool(concept and mist), 'attached': bool(b.get('attach') and bijlagen and not fout_bijlage),
                          'files': [f['name'] for f in gemaakt], 'folder': str(map_), 'attachments': bijlage_ids, 'opportunityId': b.get('opportunityId'),
                          'data': data}
    _bewaar(cid, history=versie, kans=b.get('opportunityId'))
    if bijlagen and not (concept and mist):   # definitieve PDF's ook bij de klant in IT Glue (Contractdocumenten); fouten alleen in het logboek
        from .h_contractdocs_itglue import opslaan_achtergrond
        opslaan_achtergrond(f"v:{cid}:{versie['id']}", str(k.get('naam') or ''), bijlagen, 'gemaakt')
    if b.get('open', True) and OPENEN:
        _openen(map_)
    namen = ', '.join(DOCUMENTEN[d][0] for d in docs)
    c.L(f"Contractdocumenten voor {k.get('naam')}: {namen}{' (concept)' if concept and mist else ''}.")
    return {'files': gemaakt, 'folder': str(map_), 'concept': bool(concept and mist), 'missing': mist, 'attachError': fout_bijlage,
            'attached': bool(b.get('attach') and bijlagen and not fout_bijlage)}


@api('sa.docs.getekend')
def sa_docs_getekend(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie werken de contractdocumenten bij.')
    key = str(b.get('doc') or '')
    if key not in DOCUMENTEN:
        raise ApiFout('Onbekend document.')
    waarde = {'at': datetime.now().strftime('%d-%m-%Y'), 'by': str((c.staat.auth.account or {}).get('name') or '')} if b.get('signed') else None
    d = _bewaar(int(b['companyId']), signed=(key, waarde), kans=b.get('opportunityId'),
                status=([key], {'at': datetime.now().isoformat(timespec='minutes'), 'by': _door(c), 'kind': 'getekend' if waarde else 'open',
                                'via': 'handmatig', 'note': '' if waarde else 'Getekend weggehaald'}))
    return {'signed': bij_kans(d, [], b.get('opportunityId'))[0].get('signed') or {}}


STATUS_SOORT = {'verstuurd': 'Verstuurd', 'herinnerd': 'Herinnering gestuurd', 'getekend': 'Getekend ontvangen', 'geweigerd': 'Geweigerd door de klant',
                'open': 'Teruggezet naar open', 'notitie': 'Notitie'}
VIA = {'e-mail': 'per e-mail', 'post': 'per post', 'persoonlijk': 'persoonlijk overhandigd', 'handmatig': '', 'signify': 'via Signify', 'anders': ''}


@api('sa.docs.status')
def sa_docs_status(c: Ctx, b: dict) -> dict:
    """Status bijhouden van documenten die buiten Signify gingen (v2.104.13): verstuurd (per post, e-mail buiten de app, persoonlijk),
    herinnering gestuurd, getekend ontvangen, geweigerd, terug naar open of een notitie. Getekend zet ook het vinkje 'getekend'.
    {companyId, docs, kind, via, note, date?}"""
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie werken de contractdocumenten bij.')
    docs = [d for d in (b.get('docs') or ([b['doc']] if b.get('doc') else [])) if d in DOCUMENTEN]
    soort = str(b.get('kind') or '')
    if not docs or soort not in STATUS_SOORT:
        raise ApiFout('Kies een document en een status.')
    cid = int(b['companyId'])
    nu = datetime.now()
    dag = str(b.get('date') or '')[:10]
    if dag:
        try:
            date.fromisoformat(dag)
        except ValueError:
            raise ApiFout('Kies een geldige datum.') from None
    at = f"{dag}T{nu:%H:%M}" if dag else nu.isoformat(timespec='minutes')
    regel = {'at': at, 'by': _door(c), 'kind': soort, 'via': str(b.get('via') or 'handmatig')[:30], 'note': str(b.get('note') or '').strip()[:500]}
    kans = b.get('opportunityId')
    d = _bewaar(cid, status=(docs, regel), kans=kans)
    for key in docs:
        if soort == 'getekend':
            d = _bewaar(cid, signed=(key, {'at': datetime.fromisoformat(at).strftime('%d-%m-%Y'), 'by': regel['by'], 'via': regel['via']}), kans=kans)
        elif soort in ('open', 'geweigerd') and (bij_kans(d, [], kans)[0].get('signed') or {}).get(key):
            d = _bewaar(cid, signed=(key, None), kans=kans)
    c.L(f"Contractdocumenten {', '.join(DOCUMENTEN[k][0] for k in docs)}: {STATUS_SOORT[soort].lower()}{(' ' + VIA.get(regel['via'], '')) if VIA.get(regel['via']) else ''}.")
    v, env = bij_kans(d, _enveloppen(cid), kans)
    return {'signed': v.get('signed') or {}, 'docState': doc_staat(v, env)}


def _enveloppen(cid: int) -> list[dict]:
    try:
        from . import h_signify as SG
        if not SG.gekoppeld():
            return []
        # enveloppen van werkoffertes (offerId, h_offerteverzend) horen niet bij de contractdocumenten
        return sorted((SG._vorm(x) for x in SG._alle().values() if str(x.get('companyId')) == str(cid) and not x.get('offerId')),
                      key=lambda x: str(x.get('sentAt') or ''), reverse=True)
    except Exception as e:  # noqa: BLE001 - status is hulp
        log.info('Contractdocumenten: Signify-enveloppen lezen: %s', e)
        return []


SIGN_STAND = {'SHARED': ('wacht', 'Wacht op ondertekening (Signify)', 'b'), 'DRAFT': ('concept', 'Concept in Signify', 'o'),
              'REJECTED': ('geweigerd', 'Geweigerd', 'r'), 'CANCELED': ('ingetrokken', 'Ingetrokken', 'o'), 'EXPIRED': ('verlopen', 'Verlopen', 'o'),
              'FINISHED': ('getekend', 'Getekend (Signify)', 'g')}


def doc_staat(rec: dict, enveloppen: list[dict]) -> dict:
    """Per document de stand en de volledige historie (v2.104.13): gemaakt, verstuurd (Signify of e-mail), herinneringen, bekeken/getekend door
    wie (Signify, automatisch), handmatige status (buiten Signify), getekend. {doc: {state, label, color, at, via, envelope, timeline}}"""
    uit = {}
    signed = rec.get('signed') or {}
    for key, (naam, _) in DOCUMENTEN.items():
        tl, laatste = [], []   # laatste = (at, state, label, color, via, envelop)
        for h in rec.get('history') or []:
            if key not in (h.get('docs') or []):
                continue
            f = h.get('formats') or []
            at = str(h.get('at') or '')
            if 'signify-weg' in f:
                tl.append({'at': at, 'by': h.get('by') or '', 'text': f"Envelop '{(h.get('removed') or {}).get('title') or ''}' weggehaald", 'src': 'signify'})
            elif 'signify' in f:
                if h.get('concept'):
                    tl.append({'at': at, 'by': h.get('by') or '', 'text': 'Versturen via Signify mislukt (concept)', 'src': 'signify'})
            elif 'mail' in f:
                aan = (h.get('mailedTo') or {})
                tl.append({'at': at, 'by': h.get('by') or '', 'text': f"{'Herinnering' if h.get('reminder') else 'Verstuurd'} per e-mail aan {aan.get('name') or aan.get('email') or 'de klant'}", 'src': 'mail'})
                laatste.append((at, 'wacht', 'Per e-mail verstuurd, wacht op getekend exemplaar' if not h.get('reminder') else 'Herinnering verstuurd, wacht op getekend exemplaar', 'b', 'e-mail', None))
            else:
                tl.append({'at': at, 'by': h.get('by') or '', 'text': 'Concept gemaakt' if h.get('concept') else f"Gemaakt ({', '.join(x.upper() for x in f)})", 'src': 'app'})
                laatste.append((at, 'concept' if h.get('concept') else 'gemaakt', 'Alleen een concept' if h.get('concept') else 'Gemaakt, nog niet verstuurd', '' , '', None))
        for e in enveloppen:
            if key not in (e.get('docs') or []):
                continue
            for ev in e.get('events') or []:
                tl.append({'at': str(ev.get('at') or '')[:16], 'by': '', 'text': f"Signify: {ev.get('text')}", 'src': 'signify', 'envelope': e.get('documentId')})
            st = SIGN_STAND.get(e.get('status'))
            if st:
                wacht = [o.get('name') for o in e.get('recipients') or [] if o.get('status') == 'PENDING_ON_USER' and o.get('name')]
                label = st[1] + (f": {', '.join(wacht)} moet nog tekenen" if st[0] == 'wacht' and wacht else '')
                laatste.append((str(e.get('changedAt') or e.get('sentAt') or '')[:16], st[0], label, st[2], 'signify', e.get('documentId')))
        for r in (rec.get('status') or {}).get(key) or []:
            via = VIA.get(r.get('via') or '', '')
            tl.append({'at': str(r.get('at') or ''), 'by': r.get('by') or '', 'text': f"{STATUS_SOORT.get(r.get('kind'), r.get('kind'))}{(' ' + via) if via else ''}"
                       + (f": {r['note']}" if r.get('note') else ''), 'src': 'handmatig'})
            stand = {'verstuurd': ('wacht', f"Verstuurd{(' ' + via) if via else ''}, wacht op getekend exemplaar", 'b'),
                     'herinnerd': ('wacht', 'Herinnering gestuurd, wacht op getekend exemplaar', 'b'),
                     'geweigerd': ('geweigerd', 'Geweigerd door de klant', 'r'), 'getekend': ('getekend', 'Getekend', 'g')}.get(r.get('kind'))
            if stand:
                laatste.append((str(r.get('at') or ''), *stand, r.get('via') or '', None))
        tl.sort(key=lambda x: x['at'], reverse=True)
        laatste.sort(key=lambda x: x[0])
        if signed.get(key):
            s = signed[key]
            state = {'state': 'getekend', 'label': f"Getekend {s.get('at') or ''}".strip() + (f" ({s['by']})" if s.get('by') else ''), 'color': 'g',
                     'via': 'signify' if s.get('signify') else s.get('via') or 'handmatig', 'envelope': s.get('signify')}
        elif laatste:
            a = laatste[-1]
            state = {'state': a[1], 'label': a[2], 'color': a[3], 'via': a[4], 'envelope': a[5], 'at': a[0]}
        else:
            state = {'state': 'geen', 'label': 'Nog niet gemaakt', 'color': '', 'via': ''}
        # v2.110.3: op meer manieren verstuurd (bijv. per e-mail én via Signify)? Dan per verzendwijze de laatste stand, vanaf de laatst gemaakte versie;
        # ingetrokken of verlopen enveloppen tellen niet mee
        sinds = max((a[0] for a in laatste if a[1] in ('gemaakt', 'concept')), default='')
        per = {}
        for a in laatste:
            if a[0] >= sinds and a[1] not in ('gemaakt', 'concept') and a[4]:
                per[a[4]] = a
        kanalen = [{'via': a[4], 'state': a[1], 'label': a[2], 'color': a[3], 'at': a[0], 'envelope': a[5]}
                   for a in sorted(per.values(), key=lambda x: x[0]) if a[1] not in ('ingetrokken', 'verlopen')]
        if len(kanalen) > 1 and state['state'] != 'getekend':
            state['channels'] = kanalen
        if tl or state['state'] != 'geen':
            uit[key] = {**state, 'name': naam, 'timeline': tl[:60]}
    return uit


def afspraken(cid: int) -> dict | None:
    """Wat er in de contractdocumenten (offerte, NDA, verwerkersovereenkomst, SLA) van dit bedrijf is afgesproken, voor de automatische
    IT Glue-documentatie 'Afspraken en procedures'. None als er voor dit bedrijf nog niets is opgesteld. Alleen lezen."""
    from .h_contractdocs_tekst import PRIORITEITEN
    rec = _json(f'contractdocs:{cid}')
    data = rec.get('data') or {}
    if not data and not rec.get('signed') and not rec.get('history'):
        return None
    j = instellingen()
    staat = doc_staat(rec, _enveloppen(cid))
    docs = [{'key': k, 'name': n, 'state': (staat.get(k) or {}).get('state', 'geen'), 'label': (staat.get(k) or {}).get('label', 'Nog niet gemaakt')}
            for k, (n, _) in DOCUMENTEN.items()]
    heeft = {d['key'] for d in docs if d['state'] != 'geen'}
    pakket = PAKKETTEN.get(data.get('pakket')) if isinstance(PAKKETTEN, dict) else None
    uit = {'docs': docs, 'ingangsdatum': datum_nl(data['ingangsdatum']) if data.get('ingangsdatum') else '',
           'overeenkomst': data.get('overeenkomst') or '', 'pakket': (pakket.get('naam') if isinstance(pakket, dict) else pakket) or data.get('pakket') or '',
           'omvang': data.get('omvang') or '', 'contacten': [x for x in data.get('contacten') or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()],
           'vestigingen': data.get('vestigingen') or '', 'calamiteitenroute': data.get('calamiteitenroute') or '', 'afwijkingen': data.get('afwijkingen') or '',
           'bijzondereGegevens': data.get('bijzondereGegevens') or '', 'betrokkenen': data.get('betrokkenen') or ''}
    if 'sla' in heeft:
        uit['sla'] = {'servicedeskTel': j.get('servicedeskTel') or '', 'servicedeskMail': j.get('servicedeskMail') or '', 'escalatieTel': j.get('escalatieTel') or '',
                      'calamiteitTel': j.get('calamiteitTel') or '', 'openingstijden': j.get('openingstijden') or '', 'p1LocatieUren': j.get('p1LocatieUren') or '',
                      'tariefRegulier': j.get('tariefRegulier'), 'tariefCalamiteit': j.get('tariefCalamiteit'), 'versie': j.get('slaVersie') or '',
                      'prioriteiten': [list(r) for r in PRIORITEITEN]}
        b = data.get('backup') or {}
        if b:
            uit['backup'] = {'m365': bool(b.get('m365')), 'retentieDagen': b.get('retentieDagen'), 'rpoUren': b.get('rpoUren'), 'rtoUren': b.get('rtoUren'),
                             'frequentie': b.get('frequentie') or '', 'overig': b.get('overig') or ''}
    if 'vwo' in heeft:
        kies = set(data.get('subverwerkers') or [])
        namen = [s['naam'] for s in SUBVERWERKERS if s['key'] in kies]
        namen += [str(x.get('naam')).strip() for x in data.get('extraSubverwerkers') or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()]
        uit['vwo'] = {'meldtermijnUren': j.get('meldtermijnUren'), 'exitDagen': data.get('exitDagen'), 'subverwerkers': namen,
                      'locaties': data.get('locaties') or ''}
    if 'nda' in heeft:
        n = data.get('nda') or {}
        uit['nda'] = {'jaren': n.get('jaren'), 'perSchending': n.get('perSchending'), 'perDag': n.get('perDag'), 'maximum': n.get('maximum')}
    if 'sla' in heeft:   # v2.122.4: de werkafspraken uit de SLA zelf (zelfde tekst als het document dat de klant kreeg)
        try:
            uit['slaSecties'] = sla_secties(dict(data), j)
        except Exception as e:  # noqa: BLE001 - zonder deze hoofdstukken blijft de rest van het document gewoon staan
            log.info('Afspraken en procedures: SLA-hoofdstukken niet gelezen: %s', e)
    o = data.get('offerte') if isinstance(data.get('offerte'), dict) else {}
    if any(str(r.get('naam') or '').strip() for r in o.get('regels') or []):
        uit['offerte'] = offerte_overzicht(dict(data))
    return uit


# Hoofdstukken van de SLA die de servicedesk in IT Glue nodig heeft (juridische delen zoals rangorde en aansprakelijkheid niet)
SLA_IN_ITGLUE = ('1.3', '1.4', '2.1', '2.3', '2.4', '3.1', '3.3', '3.4', '4.1', '4.2', '5.1', '5.2', '5.3', '6.1', '6.2', '6.3', '6.4',
                 '7.1', '7.2', '7.3', '8.1', '8.2', '8.3', '8.4', '9.1', '9.2', '9.3', '10.1', '10.3', '10.4')


def sla_secties(k: dict, j: dict) -> list[dict]:
    """De SLA zoals hij voor deze klant wordt opgesteld, opgedeeld in hoofdstukken [{h1, kop, blokken}]; alleen de hoofdstukken uit
    SLA_IN_ITGLUE en de klantbijlagen A en B. Blokken: ('p', tekst), ('lijst', items), ('tabel', kolommen, rijen)."""
    from .h_contractdocs_tekst import sla
    doc = sla(k, j)
    uit, h1, huidig, bijlage = [], '', None, False
    for bl in doc.get('blokken') or []:
        if not isinstance(bl, tuple) or not bl:
            continue
        soort = bl[0]
        if soort == 'h1':
            h1 = str(bl[1])
            bijlage = h1.startswith('Bijlage')
            huidig = {'h1': h1, 'kop': h1, 'blokken': []} if bijlage else None
            if huidig:
                uit.append(huidig)
            continue
        if soort == 'h2':
            nr = str(bl[1]).split(' ', 1)[0]
            if bijlage:
                huidig = {'h1': h1, 'kop': str(bl[1]), 'blokken': []}
                uit.append(huidig)
            elif nr in SLA_IN_ITGLUE:
                huidig = {'h1': h1, 'kop': str(bl[1]), 'blokken': []}
                uit.append(huidig)
            else:
                huidig = None
            continue
        if soort in ('pagina', 'titel'):
            if h1.startswith('Vaststelling'):
                huidig = None
            continue
        if huidig is None:
            continue
        if soort in ('p', 'klein') and len(bl) > 1 and str(bl[1]).strip():
            huidig['blokken'].append(('p', str(bl[1]).strip()))
        elif soort == 'lijst' and len(bl) > 1:
            huidig['blokken'].append(('lijst', [str(x) for x in bl[1]]))
        elif soort == 'tabel' and len(bl) > 2:
            huidig['blokken'].append(('tabel', [str(x) for x in bl[1]], [[str(c) for c in r] for r in bl[2]]))
    return [s for s in uit if s['blokken'] and not s['h1'].startswith('Vaststelling')]


def offerte_overzicht(k: dict) -> dict:
    """Wat de klant volgens de (getekende) offerte afneemt: regels per groep met aantal en periode, en de uurtarieven L1/L2."""
    from .h_contractdocs_tekst import groep_van, tarieven
    o = k.get('offerte') or {}
    regels = []
    for r in o.get('regels') or []:
        if not str(r.get('naam') or '').strip():
            continue
        try:
            n = float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            n = 0.0
        regels.append([groep_van(r), str(r.get('naam') or ''), str(r.get('omschrijving') or ''), (str(int(n)) if n.is_integer() else str(n).replace('.', ',')),
                       {'maand': 'per maand', 'jaar': 'per jaar', 'eenmalig': 'eenmalig'}.get(r.get('periode') or 'maand', str(r.get('periode') or ''))])
    tr = tarieven(o)
    return {'nummer': o.get('nummer') or '', 'titel': o.get('titel') or 'Offerte', 'regels': regels, 'l1': tr.get('l1'), 'l2': tr.get('l2'),
            'definitief': ((o.get('contract') or {}).get('at') or '')}


@api('sa.docs.map')
def sa_docs_map(c: Ctx, b: dict) -> dict:
    from .h_rapport import _openen
    _zet_auth(c)
    m = _map(str(b.get('name') or 'klant'))
    if OPENEN:
        _openen(m)
    return {'folder': str(m)}


def _versie_uit(h: dict) -> dict:
    """Versie voor de interface: zonder de momentopname (alleen of die er is)."""
    f = h.get('formats') or []
    soort = 'weg' if 'signify-weg' in f else 'signify' if 'signify' in f else 'mail' if 'mail' in f else 'bestand'
    return {**{k: v for k, v in h.items() if k != 'data'}, 'id': versie_id(h), 'kind': soort, 'snapshot': bool(h.get('data'))}


def _door(c: Ctx) -> str:
    try:
        a = c.staat.auth.account or {}
        return str(a.get('name') or a.get('username') or '')
    except Exception:  # noqa: BLE001
        return ''


def _stap(rec: dict, enveloppen: list[dict]) -> tuple[str, str]:
    """Waar staat deze klant in het proces? (sleutel, tekst)"""
    signed = rec.get('signed') or {}
    if enveloppen and enveloppen[0].get('status') == 'FINISHED' or (signed and not any(e.get('status') == 'SHARED' for e in enveloppen)):
        return 'getekend', 'Getekend (Go)'
    if any(e.get('status') == 'SHARED' for e in enveloppen):
        return 'tekenen', 'Wacht op ondertekening'
    if enveloppen and enveloppen[0].get('status') in ('REJECTED', 'CANCELED'):
        return 'mislukt', 'Geweigerd of ingetrokken'
    hist = rec.get('history') or []
    if any('mail' in (h.get('formats') or []) for h in hist[:1]):
        return 'tekenen', 'Per e-mail verstuurd, wacht op getekend exemplaar'
    if any(not h.get('concept') for h in hist):
        return 'gemaakt', 'Gemaakt, nog niet verstuurd'
    if hist:
        return 'concept', 'Alleen een concept'
    return 'gegevens', 'Gegevens ingevuld'


NODIG = ('nda', 'vwo', 'sla')   # 'op orde' = deze drie getekend (de offerte hoort bij een kans, niet bij de vaste contractdocumenten)


def op_orde(cids: list | None = None) -> dict:
    """v2.120.1: per bedrijf of de contractdocumenten op orde zijn. {companyId: {state: ja|bezig|nee, text, signed, waiting, open[]}}.
    Bedrijven zonder contractdocumenten staan er niet in (= nee, nog niets gemaakt). Signify één keer gelezen voor alle bedrijven."""
    from . import h_signify as SG
    idx = _json(INDEX)
    env: dict = {}
    try:
        if SG.gekoppeld():
            for x in SG._alle().values():
                if not x.get('offerId'):
                    env.setdefault(str(x.get('companyId')), []).append(SG._vorm(x))
                    idx.setdefault(str(x.get('companyId')), {})
    except Exception as e:  # noqa: BLE001 - zonder Signify telt alleen wat in de app staat
        log.info('Contractdocumenten op orde (Signify): %s', e)
    namen = {'nda': 'NDA', 'vwo': 'verwerkersovereenkomst', 'sla': 'SLA'}
    uit = {}
    for cid in idx:
        if cids is not None and str(cid) not in {str(x) for x in cids}:
            continue
        try:
            rec = _json(f'contractdocs:{int(cid)}')
        except ValueError:
            continue
        st = doc_staat(rec, env.get(str(cid), [])) if rec or env.get(str(cid)) else {}
        getekend = [k for k in NODIG if (st.get(k) or {}).get('state') == 'getekend']
        wacht = [k for k in NODIG if (st.get(k) or {}).get('state') == 'wacht']
        rest = [namen[k] for k in NODIG if k not in getekend]
        if len(getekend) == len(NODIG):
            uit[int(cid)] = {'state': 'ja', 'text': 'Contractdocumenten op orde (NDA, verwerkersovereenkomst en SLA getekend)'}
        else:
            uit[int(cid)] = {'state': 'bezig' if wacht else 'nee', 'signed': len(getekend), 'waiting': len(wacht), 'open': rest,
                             'text': (f"Wacht op ondertekening ({len(getekend)} van {len(NODIG)} getekend)" if wacht
                                      else f"Niet op orde: {', '.join(rest)} nog niet getekend")}
    return uit


@api('sa.offertes.los')
def sa_offertes_los(c: Ctx, b: dict) -> dict:
    """v2.123.2: lopende offertes zonder kans (gemaakt met de oude losse Offerte-knop): regels, niet getekend, niet definitief en bij geen
    kans. Verkoopkansen toont ze met 'Verkooptraject maken'; de nieuwe kans neemt de offerte dan vanzelf over (_oude_hoort_bij)."""
    from .h_contractdocs_tekst import is_klus, klus_regels, offerte_totalen
    _zet_auth(c)
    if not is_sales(c.staat):
        return {'offers': []}
    uit = []
    for cid, i in _json(INDEX, vers=bool(b.get('fresh'))).items():
        try:
            rec = _json(f'contractdocs:{int(cid)}', vers=bool(b.get('fresh')))
        except ValueError:
            continue
        o = (rec.get('data') or {}).get('offerte')
        if not _heeft_regels(o) or o.get('contract') or (rec.get('signed') or {}).get('offerte') or _eigenaar(rec):
            continue
        regels = [r for r in o.get('regels') or [] if str(r.get('naam') or '').strip()]
        klus = is_klus(o)
        t = offerte_totalen(klus_regels(regels) if klus else regels)
        hist = [h for h in rec.get('history') or [] if 'offerte' in (h.get('docs') or [])]
        uit.append({'companyId': int(cid), 'company': (rec.get('data') or {}).get('naam') or i.get('company') or f'Bedrijf {cid}',
                    'nummer': o.get('nummer') or '', 'titel': o.get('titel') or '', 'soort': 'klus' if klus else 'contract', 'regels': len(regels),
                    'totals': t, 'made': bool(hist), 'last': str((hist[0] if hist else {}).get('at') or '')[:10]})
    uit.sort(key=lambda x: x['last'], reverse=True)
    return {'offers': uit}


@api('sa.docs.overzicht')
def sa_docs_overzicht(c: Ctx, b: dict) -> dict:
    """Alle klanten met contractdocumenten: stap in het proces, laatste versie, getekend, Signify-enveloppen."""
    from . import h_signify as SG
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie zien de contractdocumenten.')
    vers = bool(b.get('fresh'))
    from .h_contractdocs_itglue import inhalen
    inhalen()   # eens per sessie: wat nog niet in IT Glue staat
    idx = _json(INDEX, vers=vers)
    env = {}
    if SG.gekoppeld():
        if vers:
            try:
                SG.controleren(_door(c), alles=True)
            except ApiFout as e:
                log.info('Signify vernieuwen (overzicht): %s', e)
        for x in SG._alle(vers=vers).values():
            if x.get('offerId'):   # werkofferte (h_offerteverzend): eigen overzicht bij de offerte
                continue
            env.setdefault(str(x.get('companyId')), []).append(SG._vorm(x))
            idx.setdefault(str(x.get('companyId')), {'company': x.get('company') or '', 'opportunityId': x.get('opportunityId')})
    uit = []
    for cid, i in idx.items():
        try:
            rec = _json(f'contractdocs:{int(cid)}', vers=vers)
        except ValueError:
            continue
        e = sorted(env.get(cid, []), key=lambda x: str(x.get('sentAt') or ''), reverse=True)
        stap, tekst = _stap(rec, e)
        hist = [_versie_uit(h) for h in rec.get('history') or []]
        laatst = max([str(i.get('at') or '')] + [str(h.get('at') or '') for h in hist[:1]] + [str(x.get('changedAt') or x.get('sentAt') or '') for x in e[:1]])
        uit.append({'companyId': int(cid), 'company': (rec.get('data') or {}).get('naam') or i.get('company') or f'Bedrijf {cid}',
                    'opportunityId': i.get('opportunityId'), 'step': stap, 'stepText': tekst, 'last': laatst, 'versions': hist[:30],
                    'signed': rec.get('signed') or {}, 'envelopes': e, 'docState': doc_staat(rec, e), 'missing': len(ontbreekt(rec.get('data') or {}, instellingen(), list(DOCUMENTEN))) if rec.get('data') else None})
    uit.sort(key=lambda x: x['last'], reverse=True)
    tel = {}
    for x in uit:
        tel[x['step']] = tel.get(x['step'], 0) + 1
    return {'customers': uit, 'counts': tel, 'signify': SG.gekoppeld(), 'portal': SG.PORTAAL, 'docs': {k: v[0] for k, v in DOCUMENTEN.items()},
            'canWipe': is_directie(c.staat)}


def _versie(cid: int, vid: str) -> dict:
    rec = _json(f'contractdocs:{cid}', vers=True)
    h = next((h for h in rec.get('history') or [] if versie_id(h) == vid), None)
    if not h:
        raise ApiFout('Deze versie bestaat niet (meer); vernieuw het overzicht.')
    return h


@api('sa.offerte.definitief.terug')
def sa_offerte_definitief_terug(c: Ctx, b: dict) -> dict:
    """v2.123: 'Definitief' terugdraaien als het verkeerd ging (bijv. contract in plaats van een eenmalige opdracht). De offerte is daarna weer
    niet definitief en kan opnieuw definitief gemaakt worden. Met inactive: de contracten die de app toen maakte op Inactief (Autotask kan
    contracten niet verwijderen) en niet meer standaardcontract. Tickets en de bestellijst blijven staan (zelf nakijken).
    b: {companyId, opportunityId?, inactive}"""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie draaien een definitieve offerte terug.')
    cid = int(b['companyId'])
    rec, _ = bij_kans(_json(f'contractdocs:{cid}', vers=True), [], b.get('opportunityId'))
    data = dict(rec.get('data') or {})
    o = dict(data.get('offerte') or {})
    k = o.get('contract')
    if not k:
        raise ApiFout('Deze offerte is niet definitief.')
    if k.get('project'):
        raise ApiFout('Van deze opdracht is al een project gemaakt. Sluit eerst het project (Projecten > afsluiten) als het niet doorgaat.')
    fouten, uit = [], []
    if b.get('inactive'):
        at = A._at()
        inactief = next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)
        for x in k.get('contracts') or []:
            try:
                at.req('PATCH', 'Contracts', {'id': int(x['id']), 'status': inactief, 'isDefaultContract': False})
                uit.append(x.get('name') or str(x['id']))
            except (ApiFout, KeyError, ValueError) as e:
                fouten.append(f"{x.get('name') or x.get('id')}: {str(e)[:150]}")
    o['eerderDefinitief'] = ([{**k, 'undoneAt': datetime.now().strftime('%d-%m-%Y %H:%M'), 'undoneBy': str((c.staat.auth.account or {}).get('name') or '')}]
                             + list(o.get('eerderDefinitief') or []))[:10]
    o.pop('contract', None)
    data['offerte'] = o
    _bewaar(cid, data=data, kans=b.get('opportunityId'))
    fouten += [f"abonnement {x.get('name')} staat nog op {x.get('where')}; haal het er zelf af in het bedrijfsvenster als het niet doorgaat" for x in k.get('abos') or []]
    tickets = [t for t in (k.get('workTicket'), k.get('deliveryTicket')) if t]
    c.L(f"Definitieve offerte {o.get('nummer') or ''} teruggedraaid" + (f"; op inactief: {', '.join(uit)}" if uit else '') + '.')
    return {'inactive': uit, 'errors': fouten, 'tickets': tickets, 'ordered': bool(k.get('ordered') or tickets)}


UITGEVOERD = ('contract', 'werkContract', 'werkTicket', 'werkProject', 'leverTicket', 'aboOpContract', 'werkNaarProject', 'eerderDefinitief')


@api('sa.docs.versie.terug')
def sa_docs_versie_terug(c: Ctx, b: dict) -> dict:
    """v2.122.12: de offerte terugzetten naar een eerder gemaakte versie (momentopname bij 'Offerte maken' / e-mail). Alleen de offerte
    (regels, soort, looptijd, titel, ...) en de ingangsdatum; klantgegevens en de andere documenten blijven zoals ze nu zijn.
    b: {companyId, opportunityId?, id}"""
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie wijzigen een offerte.')
    cid = int(b['companyId'])
    h = _versie(cid, str(b.get('id') or ''))
    oud = (h.get('data') or {}).get('offerte')
    if not oud:
        raise ApiFout('Van deze versie zijn de offertegegevens niet bewaard.')
    rec, _ = bij_kans(_json(f'contractdocs:{cid}', vers=True), [], b.get('opportunityId'))
    data = dict(rec.get('data') or {})
    nu = dict(data.get('offerte') or {})
    # wat er al echt gebeurd is hoort bij nu, niet bij de momentopname: anders komt werk of een abonnement nog een keer op een contract
    data['offerte'] = {**{k: v for k, v in json.loads(json.dumps(oud)).items() if k not in UITGEVOERD}, **{k: nu[k] for k in UITGEVOERD if k in nu}}
    if (h.get('data') or {}).get('ingangsdatum'):
        data['ingangsdatum'] = h['data']['ingangsdatum']
    _bewaar(cid, data=data, kans=b.get('opportunityId'))
    c.L(f"Offerte teruggezet naar de versie van {str(h.get('at') or '')[:16].replace('T', ' ')}.")
    return {'data': data}


@api('sa.docs.versie.open')
def sa_docs_versie_open(c: Ctx, b: dict) -> dict:
    """Een versie openen: staan de bestanden nog op deze computer, dan de map; anders opnieuw maken uit de momentopname."""
    from .h_contractdocs_pdf import maak_docx, maak_pdf
    from .h_rapport import _openen
    _zet_auth(c)
    cid = int(b['companyId'])
    h = _versie(cid, str(b.get('id') or ''))
    map_ = Path(h['folder']) if h.get('folder') else _map(str(b.get('company') or f'klant {cid}'))
    aanwezig = [n for n in h.get('files') or [] if (map_ / n).is_file()]
    if aanwezig and len(aanwezig) == len(h.get('files') or []):
        if OPENEN:
            _openen(map_)
        return {'folder': str(map_), 'files': aanwezig, 'remade': False}
    # Niet op deze computer (bijv. een collega maakte ze): 1. de PDF's uit Autotask, 2. opnieuw uit de momentopname,
    # 3. (oude versie zonder momentopname) opnieuw met de huidige gegevens van de klant. Nooit een foutmelding.
    uit_at = _uit_autotask(h, map_ if h.get('folder') and map_.is_dir() else _map(str(b.get('company') or f'klant {cid}')))
    if uit_at:
        if OPENEN:
            _openen(uit_at[0])
        return {'folder': str(uit_at[0]), 'files': uit_at[1], 'remade': False, 'source': 'autotask'}
    bron = 'snapshot'
    data = h.get('data')
    if not data:
        data, bron = _json(f'contractdocs:{cid}', vers=True).get('data') or {}, 'current'
    if not data:
        from . import h_autotask as A
        try:
            data = _voorvullen(A._at(), cid, None)
        except Exception as e:  # noqa: BLE001
            log.info('Contractdocumenten versie openen: voorvullen %s: %s', cid, e)
            data = {'naam': str(b.get('company') or '')}
    k, jj = dict(data), instellingen()
    map_ = _map(k.get('kort') or k.get('naam') or f'klant {cid}')
    gemaakt = []
    for key in h.get('docs') or []:
        if key not in DOCUMENTEN:
            continue
        try:
            doc = DOCUMENTEN[key][1](k, jj)
            if h.get('concept'):
                doc['kop'] += ' · concept'
                doc['bestand'] += ' (concept)'
            basis = re.sub(r'[\\/:*?"<>|]+', '_', f"{doc['bestand']} {str(h.get('at') or '')[:10]}")
            for vorm in [v for v in (h.get('formats') or ['pdf']) if v in ('pdf', 'docx')] or ['pdf']:
                inhoud = maak_pdf(doc, jj) if vorm == 'pdf' else maak_docx(doc, jj)
                pad = map_ / f'{basis}.{vorm}'
                try:
                    pad.write_bytes(inhoud)
                except PermissionError:
                    pad = map_ / f"{basis} {datetime.now():%H%M%S}.{vorm}"   # staat nog open in Word/PDF-lezer
                    pad.write_bytes(inhoud)
                gemaakt.append(pad.name)
        except Exception as e:  # noqa: BLE001 - liever de andere documenten dan een foutmelding
            log.info('Contractdocument %s opnieuw maken (%s): %s', key, cid, e)
    if OPENEN:
        _openen(map_)
    return {'folder': str(map_), 'files': gemaakt, 'remade': True, 'source': bron}


def _uit_autotask(h: dict, map_: Path) -> tuple[Path, list[str]] | None:
    """PDF's van deze versie uit Autotask halen (de app plaatste ze als bijlage bij de kans of het bedrijf). None = lukt niet."""
    if not h.get('attachments'):
        return None
    from . import h_autotask as A
    try:
        at = A._at()
    except Exception as e:  # noqa: BLE001
        log.info('Contractdocumenten uit Autotask: %s', e)
        return None
    namen = []
    for x in h['attachments']:
        try:
            r = at.req('GET', f"{str(x.get('path') or '')}/{int(x['id'])}")
            item = (r.get('items') or [r.get('item') or {}])[0] if isinstance(r, dict) else {}
            if not item.get('data'):
                continue
            naam = re.sub(r'[\\/:*?"<>|]+', '_', str(x.get('name') or item.get('fullPath') or item.get('title') or f"bijlage {x['id']}.pdf"))[:150]
            (map_ / naam).write_bytes(base64.b64decode(item['data']))
            namen.append(naam)
        except (ApiFout, OSError, TypeError, ValueError) as e:
            log.info('Contractdocument %s uit Autotask: %s', x.get('name') or x.get('id'), e)
    return (map_, namen) if namen else None


def _bijlage_weg(at, cid: int, x: dict) -> None:
    """Bijlage die de app zelf plaatste weer weghalen (zelfde pad als bij het plaatsen: Opportunities/{id}/Attachments of los)."""
    at.req('DELETE', f"{str(x.get('path') or '')}/{int(x['id'])}")


@api('sa.docs.versie.weg')
def sa_docs_versie_weg(c: Ctx, b: dict) -> dict:
    """Verkeerde versie weghalen: de bestanden op deze computer, de bijlagen in Autotask (als de app ze plaatste) en de regel in de historie.
    Een Signify-envelop haal je weg in het blok Signify (daar wordt hij ook in Signify verwijderd)."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie halen contractdocumenten weg.')
    cid = int(b['companyId'])
    vid = str(b.get('id') or '')
    h = _versie(cid, vid)
    gedaan, fouten = [], []
    rest = _json(f'contractdocs:{cid}', vers=True).get('history') or []
    gedeeld = {(str(x.get('folder') or ''), n) for x in rest if versie_id(x) != vid for n in x.get('files') or []}
    if h.get('folder'):
        for n in h.get('files') or []:
            pad = Path(h['folder']) / n
            if (str(h['folder']), n) in gedeeld:
                continue   # zelfde bestand hoort ook bij een andere versie (zelfde dag): laten staan
            try:
                if pad.is_file():
                    pad.unlink()
                    gedaan.append(n)
            except OSError as e:
                fouten.append(f'{n}: {e.strerror or e} (staat het bestand nog open?)')
    if h.get('attachments'):
        at = A._at()
        for x in h['attachments']:
            try:
                _bijlage_weg(at, cid, x)
                gedaan.append(f"bijlage {x.get('name') or x.get('id')} in Autotask")
            except (ApiFout, TypeError, ValueError) as e:
                fouten.append(f"bijlage {x.get('name') or x.get('id')}: {str(e)[:150]}")
    elif h.get('attached'):
        fouten.append('De PDF\'s staan als bijlage in Autotask, maar deze oude versie weet niet welke: haal ze zo nodig in Autotask weg.')
    _bewaar(cid, weg=vid)
    c.L(f"Contractdocumenten: versie van {str(h.get('at') or '')[:16].replace('T', ' ')} weggehaald" + (f" ({', '.join(gedaan)})" if gedaan else '') + '.')
    return {'removed': gedaan, 'errors': fouten}


def _mailtekst(c: Ctx, naam: str, namen: list, klant: str, van: str, herinnering: bool) -> str:
    wie, wat = naam.split(' ')[0] or 'relatie', ', '.join(namen).lower()
    if herinnering:
        return (f"Beste {wie},\n\nEnige tijd geleden stuurden we je de {wat} voor {klant}. "
                f"We hebben het getekende exemplaar nog niet ontvangen. Voor het gemak sturen we de documenten nogmaals mee. Wil je ze ondertekenen en "
                f"terugsturen naar {van}? Heb je vragen, laat het ons gerust weten.\n\nMet vriendelijke groet,\n{_door(c)}\nJustdata")
    return (f"Beste {wie},\n\nIn de bijlage vind je de {wat} voor {klant}. "
            f"Wil je de documenten ondertekenen en getekend terugsturen naar {van}?\n\nMet vriendelijke groet,\n{_door(c)}\nJustdata")


@api('sa.docs.mail')
def sa_docs_mail(c: Ctx, b: dict) -> dict:
    """PDF's maken en per e-mail naar een contactpersoon van de klant sturen (om zelf te laten tekenen), namens de medewerker.
    {companyId, opportunityId?, docs, data, to: {name, email, contactId?}, message, saveContact}"""
    from . import h_autotask as A
    from . import h_mail as M
    from .h_contractdocs_pdf import maak_pdf
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales en de directie versturen contractdocumenten.')
    cid = int(b['companyId'])
    docs = [d for d in (b.get('docs') or []) if d in DOCUMENTEN]
    if not docs:
        raise ApiFout('Kies minstens een document.')
    data = _schoon(b.get('data') or {})
    if b.get('preview'):   # alleen de standaardtekst, voor het voorbeeld in het venster
        return {'text': _mailtekst(c, '{naam}', [DOCUMENTEN[d][0] for d in docs], data.get('kort') or data.get('naam') or '', M.afzender(c.staat), bool(b.get('reminder')))}
    j = instellingen()
    mist = ontbreekt(data, j, docs)
    if mist:
        raise ApiFout('Nog niet compleet: ' + '; '.join(m['label'] for m in mist) + '.')
    aan = b.get('to') or {}
    mail = str(aan.get('email') or '').strip()
    if not M.ADRES.match(mail):
        raise ApiFout('Vul een geldig e-mailadres van de contactpersoon in.')
    van = M.afzender(c.staat)
    _bewaar(cid, data, kans=b.get('opportunityId'), scherm=True)
    k = dict(data)
    bijlagen, namen, bestanden = [], [], []
    for key in docs:
        doc = DOCUMENTEN[key][1](k, j)
        naam = re.sub(r'[\\/:*?"<>|]+', '_', f"{doc['bestand']} {date.today().isoformat()}") + '.pdf'
        inhoud = maak_pdf(doc, j)
        bijlagen.append({'name': naam, 'type': 'application/pdf', 'data': base64.b64encode(inhoud).decode()})
        namen.append(DOCUMENTEN[key][0])
        bestanden.append(naam)
    klant = k.get('kort') or k.get('naam') or ''
    herinnering = bool(b.get('reminder'))
    soort = 'De offerte' if docs == ['offerte'] else 'Contractdocumenten'
    tekst = str(b.get('message') or '').strip() or _mailtekst(c, str(aan.get('name') or ''), namen, klant, van, herinnering)
    html_ = M.opmaak(f"{soort} {klant}", ('Herinnering, ter ondertekening: ' if herinnering else 'Ter ondertekening: ') + ', '.join(namen) + '.', tekst=tekst)
    M.verstuur(van, [mail], f"{'Herinnering: ' if herinnering else ''}{soort} {klant} ter ondertekening", html_, bijlagen=bijlagen)
    if b.get('saveContact'):
        try:
            _contact_mail(A._at(), cid, aan)
        except ApiFout as e:
            log.info('Contactpersoon bijwerken na mailen contractdocumenten: %s', e)
    _bewaar(cid, history={'at': datetime.now().isoformat(timespec='minutes'), 'by': _door(c), 'docs': docs, 'formats': ['mail'], 'concept': False,
                          'attached': False, 'mailedTo': {'name': str(aan.get('name') or ''), 'email': mail}, 'files': bestanden, 'data': data,
                          'reminder': herinnering},
            kans=b.get('opportunityId'),
            status=(docs, {'at': datetime.now().isoformat(timespec='minutes'), 'by': _door(c), 'kind': 'herinnerd' if herinnering else 'verstuurd',
                           'via': 'e-mail', 'note': f"aan {aan.get('name') or ''} <{mail}>".strip()}))
    c.L(f"Contractdocumenten ({', '.join(namen)}) voor {k.get('naam')} per e-mail naar {aan.get('name') or mail} gestuurd.")
    return {'sent': True, 'to': mail}


def _contact_mail(at, cid: int, aan: dict) -> dict | None:
    """E-mailadres bij een bestaande contactpersoon zetten (als die er nog geen had) of een nieuwe contactpersoon aanmaken."""
    mail = str(aan.get('email') or '').strip()
    if aan.get('contactId'):
        x = (at.req('GET', f"Contacts/{int(aan['contactId'])}") or {}).get('item') or {}
        if not str(x.get('emailAddress') or '').strip():
            try:
                at.req('PATCH', f'Companies/{cid}/Contacts', {'id': int(aan['contactId']), 'emailAddress': mail})
            except ApiFout:
                at.req('PATCH', 'Contacts', {'id': int(aan['contactId']), 'emailAddress': mail})
        return x
    delen = str(aan.get('name') or '').strip().split(' ', 1)
    if len(delen) < 2:
        return None
    return _nieuw_contact(at, cid, delen, mail)


def _nieuw_contact(at, cid: int, delen: list, mail: str) -> dict:
    body = {'companyID': cid, 'firstName': delen[0][:50], 'lastName': delen[1][:50], 'emailAddress': mail, 'isActive': 1}
    try:
        return at.req('POST', f'Companies/{cid}/Contacts', body) or {}
    except ApiFout as e:
        if e.status in (404, 405):
            return at.req('POST', 'Contacts', body) or {}
        raise


@api('sa.docs.wissen')
def sa_docs_wissen(c: Ctx, b: dict) -> dict:
    """Alles van een klant weghalen uit de contractdocumenten (directie): gegevens, versies, 'getekend'-vinkjes en de index.
    Signify-enveloppen die nog niet getekend zijn, worden ook in Signify verwijderd (verstuurde eerst ingetrokken)."""
    from . import h_signify as SG
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie haalt alle contractdocumenten van een klant weg.')
    cid = int(b['companyId'])
    fouten, gedaan = [], 0
    if SG.gekoppeld():
        for x in list(SG._alle(vers=True).values()):
            if str(x.get('companyId')) == str(cid) and x.get('status') != 'FINISHED':
                try:
                    SG.weghalen(c, int(x['documentId']), 'Contractdocumenten opnieuw opgesteld door Justdata.')
                    gedaan += 1
                except ApiFout as e:
                    fouten.append(f"Signify {x.get('title')}: {str(e)[:150]}")
    GEDEELD.schrijf_raw(f'contractdocs:{cid}', json.dumps({}, separators=(',', ':')))
    _index(cid, weg=True)
    c.L(f'Contractdocumenten van bedrijf {cid} weggehaald' + (f' ({gedaan} envelop(pen) ook uit Signify)' if gedaan else '') + '.')
    return {'envelopes': gedaan, 'errors': fouten}


def voorbeeld(k: dict, j: dict | None = None) -> dict:
    """Voor tests: alle drie de documenten als blokken."""
    jj = {**STANDAARD_J, **(j or {})}
    return {key: f(k, jj) for key, (_, f) in DOCUMENTEN.items()}


__all__ = ['datum_nl']
