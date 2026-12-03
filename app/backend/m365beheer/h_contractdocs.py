"""Contractdocumenten voor een nieuwe klant (Sales): geheimhoudingsovereenkomst (NDA), verwerkersovereenkomst en SLA.

- `sa.docs.lees`: opgeslagen gegevens van de klant, anders voorgevuld uit Autotask (bedrijf, primaire contactpersoon, kans,
  standaardcontract en de contractsamenstelling: pakket en aantallen) plus de instellingen van Justdata en wat er nog ontbreekt.
- `sa.docs.maken`: bewaart de gegevens en maakt de gekozen documenten als PDF en/of Word in Downloads/Contractdocumenten/<klant>,
  optioneel ook als bijlage bij de kans (of het bedrijf) in Autotask. Ontbreekt er iets, dan alleen als 'concept' (met [invullen]).
- `sa.docs.instellingen`: gegevens van Justdata (adres, KvK, ondertekenaar, incidentcontacten, tarieven, algemene voorwaarden);
  alleen de directie. Persoonsnamen staan nooit in de code (openbare bouwrepository), alleen in deze gedeelde instellingen.
- `sa.docs.getekend`: per document bijhouden dat de getekende versie binnen is.
Gedeeld (verborgen SharePoint-lijst): 'contractdocs-instellingen' en per klant 'contractdocs:<companyId>'.
Rechten: valt onder 'sa.' (sales = directie)."""
from __future__ import annotations

import base64
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .h_contractdocs_tekst import DOCUMENTEN, PAKKETTEN, SUBVERWERKERS, datum_nl, standaard_subverwerkers
from .rechten import is_directie, is_sales

log = logging.getLogger('m365beheer')

INSTELLINGEN = 'contractdocs-instellingen'
STANDAARD_J = {
    'naam': 'Justdata B.V.', 'handelsnaam': 'Justdata ICT', 'adres': 'Kolkweg 20-01', 'postcode': '8243 PN', 'plaats': 'Lelystad', 'kvk': '65368630',
    'ondertekenaar': '', 'functie': 'Directeur', 'contacten': [],
    'servicedeskTel': '0320-767676', 'servicedeskMail': 'support@justdata.nl', 'escalatieTel': '0320-760809', 'calamiteitTel': '',
    'openingstijden': 'maandag tot en met vrijdag van 08:30 tot 17:00 uur', 'werkdagUren': '8 uur en 30 minuten', 'p1LocatieUren': 'vier',
    'tariefRegulier': 96.25, 'tariefCalamiteit': 127.50,
    'avTitel': 'Algemene voorwaarden voor ICT-dienstverleners (B2B)', 'avDatum': '2023-01-01', 'avGeheimArtikelen': '25 en artikel 26',
    'slaVersie': '1.0', 'meldtermijnUren': 24,
}
LOCATIES = ('Nederland en de Europese Economische Ruimte (EER); beheer op afstand vanuit Nederland. Voor diensten van Microsoft en Kaseya gelden de '
            'door die partijen vastgelegde datacenterlocaties. Doorgifte buiten de EER alleen met een geldige grond volgens artikel 5.')

# Verplichte velden: (veld, label, documenten waarvoor nodig)
VERPLICHT_K = [('naam', 'Statutaire naam van de klant', 'nda vwo sla'), ('kort', 'Korte naam (hierna ...)', 'nda vwo sla'),
               ('adres', 'Adres van de klant', 'nda vwo sla'), ('postcode', 'Postcode van de klant', 'nda vwo sla'), ('plaats', 'Plaats van de klant', 'nda vwo sla'),
               ('kvk', 'KvK-nummer van de klant', 'nda vwo sla'), ('ondertekenaar', 'Ondertekenaar namens de klant', 'nda vwo sla'),
               ('functie', 'Functie en bevoegdheid van de ondertekenaar', 'nda vwo sla'), ('ingangsdatum', 'Ingangsdatum', 'nda vwo sla'),
               ('contacten', 'Minstens een incidentcontact van de klant (naam en telefoon)', 'vwo sla'), ('subverwerkers', 'Subverwerkers', 'vwo')]
VERPLICHT_J = [('naam', 'Naam van Justdata', 'nda vwo sla'), ('adres', 'Adres van Justdata', 'nda vwo sla'), ('kvk', 'KvK-nummer van Justdata', 'nda vwo sla'),
               ('ondertekenaar', 'Ondertekenaar namens Justdata', 'nda vwo sla'), ('functie', 'Functie van de ondertekenaar van Justdata', 'nda vwo sla'),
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
        'contacten': [{'naam': volledig(c), 'rol': str(c.get('title') or ''), 'tel': str(c.get('mobilePhone') or c.get('phone') or ''),
                       'email': str(c.get('emailAddress') or '')} for c in contacten[:2] if volledig(c)],
        'subverwerkers': standaard_subverwerkers(cfg.get('level') if cfg else None, bool(cfg) and cfg.get('pakket') is not False),
        'extraSubverwerkers': [], 'locaties': LOCATIES, 'betrokkenen': 'Medewerkers en ingehuurde krachten', 'bijzondereGegevens': '',
        'exitDagen': 30, 'vestigingen': '', 'calamiteitenroute': '', 'afwijkingen': '',
        'backup': {'m365': True, 'retentieDagen': 365, 'rpoUren': 24, 'rtoUren': 8, 'frequentie': '', 'overig': ''},
        'nda': {'perSchending': 5000, 'perDag': 500, 'maximum': 50000, 'jaren': 3},
        'website': str(bedrijf.get('webAddress') or ''), 'telefoon': str(bedrijf.get('phone') or ''),
        'beschikbareContacten': [{'naam': volledig(c), 'rol': str(c.get('title') or ''), 'tel': str(c.get('mobilePhone') or c.get('phone') or ''),
                                  'email': str(c.get('emailAddress') or '')} for c in contacten if volledig(c)],
    }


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
    opgeslagen = _json(f'contractdocs:{cid}')
    vers = _voorvullen(at, cid, kans)
    data = {**vers, **(opgeslagen.get('data') or {})} if opgeslagen.get('data') else vers
    data['beschikbareContacten'] = vers['beschikbareContacten']   # altijd actueel uit Autotask
    data['documentdatum'] = date.today().isoformat() if not opgeslagen.get('data') else data.get('documentdatum') or date.today().isoformat()
    j = instellingen()
    return {'data': data, 'autotask': {k: vers[k] for k in ('naam', 'adres', 'postcode', 'plaats', 'ondertekenaar', 'functie', 'pakket', 'omvang', 'overeenkomst')},
            'settings': j, 'canSettings': is_directie(c.staat), 'subprocessors': SUBVERWERKERS, 'packages': PAKKETTEN,
            'missing': ontbreekt(data, j, list(DOCUMENTEN)), 'history': opgeslagen.get('history') or [], 'signed': opgeslagen.get('signed') or {},
            'saved': bool(opgeslagen.get('data')), 'docs': [{'key': k, 'name': v[0]} for k, v in DOCUMENTEN.items()]}


def _schoon(data: dict) -> dict:
    d = {k: v for k, v in (data or {}).items() if k not in ('beschikbareContacten',)}
    d['contacten'] = [x for x in d.get('contacten') or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()]
    d['subverwerkers'] = [s for s in d.get('subverwerkers') or [] if any(s == x['key'] for x in SUBVERWERKERS)]
    return d


def _bewaar(cid: int, data: dict | None = None, history: dict | None = None, signed: tuple | None = None) -> dict:
    d = _json(f'contractdocs:{cid}', vers=True)
    if data is not None:
        d['data'] = _schoon(data)
    if history:
        d['history'] = ([history] + (d.get('history') or []))[:30]
    if signed:
        s = d.setdefault('signed', {})
        if signed[1]:
            s[signed[0]] = signed[1]
        else:
            s.pop(signed[0], None)
    GEDEELD.schrijf_raw(f'contractdocs:{cid}', json.dumps(d, ensure_ascii=False, separators=(',', ':')))
    return d


@api('sa.docs.opslaan')
def sa_docs_opslaan(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _bewaar(int(b['companyId']), b.get('data') or {})
    return {'missing': ontbreekt(_schoon(b.get('data') or {}), instellingen(), list(DOCUMENTEN))}


@api('sa.docs.instellingen')
def sa_docs_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie wijzigt de gegevens van Justdata in de contractdocumenten.')
    nieuw = {k: v for k, v in (b.get('settings') or {}).items() if k in STANDAARD_J}
    nieuw['contacten'] = [x for x in nieuw.get('contacten') or [] if isinstance(x, dict) and str(x.get('naam') or '').strip()]
    for k in ('tariefRegulier', 'tariefCalamiteit', 'meldtermijnUren'):
        if k in nieuw:
            try:
                nieuw[k] = float(str(nieuw[k]).replace(',', '.'))
            except ValueError:
                raise ApiFout(f'{k}: vul een getal in.')  # noqa: B904
    huidig = _json(INSTELLINGEN, vers=True)
    GEDEELD.schrijf_raw(INSTELLINGEN, json.dumps({**huidig, **nieuw}, ensure_ascii=False, separators=(',', ':')))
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


def _bijlage(at, cid: int, kid: int | None, naam: str, data: bytes) -> None:
    body = {'attachmentType': 'FILE_ATTACHMENT', 'title': naam[:255], 'fullPath': naam, 'data': base64.b64encode(data).decode(), 'publish': 1}
    paden = ([(f'Opportunities/{kid}/Attachments', 'OpportunityAttachments', kid)] if kid else []) + [(f'Companies/{cid}/Attachments', 'CompanyAttachments', cid)]
    laatste = None
    for kind, los, ouder in paden:
        try:
            at.req('POST', kind, body)
            return
        except ApiFout as e:
            laatste = e
            if e.status in (404, 405):
                try:
                    at.req('POST', los, {**body, 'parentID': ouder})
                    return
                except ApiFout as e2:
                    laatste = e2
    if laatste:
        raise laatste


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
        elif m['field'] != 'subverwerkers':
            doel[m['field']] = f"[invullen: {m['label'].lower()}]"
    _bewaar(cid, data)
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
    if b.get('attach') and bijlagen:
        at = A._at()
        kid = int(b['opportunityId']) if b.get('opportunityId') else None
        for naam, inhoud in bijlagen:
            try:
                _bijlage(at, cid, kid, naam, inhoud)
            except ApiFout as e:
                fout_bijlage = str(e)
                log.info('Contractdocument %s niet als bijlage in Autotask: %s', naam, e)
    door = ''
    try:
        door = str((c.staat.auth.account or {}).get('name') or (c.staat.auth.account or {}).get('username') or '')
    except Exception:  # noqa: BLE001
        pass
    _bewaar(cid, history={'at': datetime.now().isoformat(timespec='minutes'), 'by': door, 'docs': docs, 'formats': vormen,
                          'concept': bool(concept and mist), 'attached': bool(b.get('attach') and bijlagen and not fout_bijlage)})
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
    d = _bewaar(int(b['companyId']), signed=(key, waarde))
    return {'signed': d.get('signed') or {}}


@api('sa.docs.map')
def sa_docs_map(c: Ctx, b: dict) -> dict:
    from .h_rapport import _openen
    _zet_auth(c)
    m = _map(str(b.get('name') or 'klant'))
    if OPENEN:
        _openen(m)
    return {'folder': str(m)}


def voorbeeld(k: dict, j: dict | None = None) -> dict:
    """Voor tests: alle drie de documenten als blokken."""
    jj = {**STANDAARD_J, **(j or {})}
    return {key: f(k, jj) for key, (_, f) in DOCUMENTEN.items()}


__all__ = ['datum_nl']
