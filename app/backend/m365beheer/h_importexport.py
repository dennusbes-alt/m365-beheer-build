"""Exports van Dark Web ID en BullPhish ID inlezen (v2.99), voor de historie van voor de koppelingen.

- Dark Web ID: 'Compromise List' per organisatie (CSV uit Dark Web ID: Organizations > organisatie > Export). Kolommen o.a. Record
  Number, Date Added, Date Found, Monitored Value, Email, Password (gemaskeerd), persoonsgegevens, Compromise Type, Source, Origin.
  Bewaard wordt alleen wat nodig is om op te volgen (e-mail, gemaskeerd wachtwoord, bron, datums, soort lek) en van de overige
  persoonsgegevens alleen WELKE soort er gelekt is (bijv. 'telefoon, geboortedatum'), nooit de waarden zelf.
- BullPhish ID: gebruikersrapporten '<Organisatie>_<van>_<tot>_Training.csv' en '..._Phishing.csv' (Reporting > User report).
  Training en phishing van dezelfde organisatie en periode worden samen een rapport.
Opslag: gedeelde lijst (GEDEELD), per organisatie een item 'darkweb-import:<sleutel>' / 'bullphish-import:<sleutel>' (zlib + base64),
met een index 'darkweb-import' / 'bullphish-import'. Organisatie -> Autotask-bedrijf op naam (handmatig te wijzigen bij het inlezen).
Geen klant- of persoonsnamen in de code: alles komt uit de bestanden.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import logging
import re
import threading
import time
import zlib
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, Botsing, _zet_auth
from .rechten import is_beheerder, is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$', re.I)

# persoonsgegevens in een Compromise List: alleen de soort wordt bewaard
PII = [('First Name', 'naam'), ('Last Name', 'naam'), ('Address 1', 'adres'), ('City', 'woonplaats'), ('Zip', 'postcode'),
       ('Phone', 'telefoon'), ('SSN', 'BSN'), ("Mother's Maiden Name", 'meisjesnaam moeder'), ('Date of Birth', 'geboortedatum'),
       ("Driver's License Number", 'rijbewijsnummer'), ('User ID', 'gebruikersnaam'), ('Card Number', 'creditcard'),
       ('Bank Account', 'bankrekening'), ('Bank Password', 'bankwachtwoord'), ('PayPal UID', 'PayPal'), ('Medical ID', 'medisch ID'),
       ('Passport Number', 'paspoortnummer')]


# ---------------------------------------------------------------- opslag
def pak(d) -> str:
    return 'z:' + base64.b64encode(zlib.compress(json.dumps(d, separators=(',', ':')).encode('utf-8'), 9)).decode('ascii')


def uitpak(w: str | None):
    if not w:
        return None
    try:
        if w.startswith('z:'):
            return json.loads(zlib.decompress(base64.b64decode(w[2:])).decode('utf-8'))
        return json.loads(w)
    except (ValueError, zlib.error):
        return None


def sleutel(naam: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', str(naam or '').lower()).strip('-')[:60] or 'onbekend'


def alle(soort: str, ttl: int = 300) -> list[dict]:
    """Alle ingelezen organisaties van een soort ('darkweb' of 'bullphish')."""
    idx = uitpak(GEDEELD.lees_raw(f'{soort}-import', ttl)) or {}
    uit = []
    for k in idx.get('keys') or []:
        d = uitpak(GEDEELD.lees_raw(f'{soort}-import:{k}', ttl))
        if d:
            uit.append(d)
    return uit


KAPOT = 'Wat er eerder is ingelezen, is niet te lezen. Er is niets overschreven; meld dit bij de beheerder van de app.'


def _index(soort: str, fn) -> None:
    """Lijst met ingelezen organisaties vers aanpassen: fn(sleutels) -> nieuwe sleutels. Was een collega net eerder, dan opnieuw."""
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag(f'{soort}-import')
        idx = uitpak(w) if w else {}
        if not isinstance(idx, dict):
            raise ApiFout(KAPOT)
        try:
            GEDEELD.schrijf_als(f'{soort}-import', pak({'keys': fn(list(idx.get('keys') or []))}), tag)
            return
        except Botsing:
            time.sleep(0.3 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk. Probeer het opnieuw.')


def _eerder(soort: str, k: str) -> dict:
    """Wat er van deze organisatie al is ingelezen (vers). Niet leesbaar = stoppen: het wordt aangevuld, nooit overschreven."""
    w = GEDEELD.lees_raw(f'{soort}-import:{k}', 0)
    d = uitpak(w) if w else {}
    if not isinstance(d, dict):
        raise ApiFout(KAPOT)
    return d


def _bewaar(soort: str, k: str, d: dict) -> None:
    with _lock:
        GEDEELD.schrijf_raw(f'{soort}-import:{k}', pak(d))
        _index(soort, lambda keys: list(dict.fromkeys(keys + [k])))


# ---------------------------------------------------------------- bedrijf op naam
def bedrijf_op_naam(naam: str) -> dict | None:
    """Autotask-bedrijf met (bijna) dezelfde naam; alleen een unieke treffer."""
    from . import h_autotask as A
    from .h_management import alle_bedrijven
    from .h_rmm import zelfde_naam
    if A._sleutel() is None or not naam:
        return None
    try:
        lijst = alle_bedrijven(A._at())
    except ApiFout:
        return None
    laag = naam.strip().lower()
    r = [(i, n) for i, n in lijst.items() if (n or '').strip().lower() == laag]
    if len(r) != 1:
        r = [(i, n) for i, n in lijst.items() if zelfde_naam(naam, n or '')]
    return {'id': r[0][0], 'name': r[0][1]} if len(r) == 1 else None


# ---------------------------------------------------------------- herkennen en lezen
def _iso(w: str) -> str:
    w = str(w or '').strip()
    for f in ('%m/%d/%y', '%m/%d/%Y', '%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(w[:10], f).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return ''


def herken(naam: str, tekst: str) -> dict:
    """{kind: darkweb|bullphish|?, org, from, to, part}"""
    kop = tekst.lstrip('﻿')[:600].lower()
    basis = re.sub(r'\.(csv|txt)$', '', naam.rsplit('/', 1)[-1].rsplit('\\', 1)[-1], flags=re.I)
    if 'record number' in kop and 'monitored value' in kop:
        m = re.match(r'(.+?)\s+compromise list', basis, re.I)
        return {'kind': 'darkweb', 'org': (m.group(1) if m else basis).strip()}
    if kop.startswith('name,email') or ('name' in kop and 'email' in kop and 'position' in kop):
        m = re.match(r'(.+?)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_(training|phishing)', basis, re.I)
        if m:
            return {'kind': 'bullphish', 'org': m.group(1).replace('_', ' ').strip(), 'from': m.group(2), 'to': m.group(3), 'part': m.group(4).lower()}
        deel = 'phishing' if 'phish' in basis.lower() else 'training' if 'train' in basis.lower() else ''
        return {'kind': 'bullphish', 'org': re.sub(r'[_]+', ' ', basis).strip(), 'from': '', 'to': '', 'part': deel}
    return {'kind': '?', 'org': basis}


def lees_dwid(tekst: str) -> list[dict]:
    """Compromise List -> unieke records (op Record Number), zonder de waarden van persoonsgegevens."""
    uit, gezien = [], set()
    for r in csv.DictReader(io.StringIO(tekst.lstrip('﻿'))):
        rid = str(r.get('Record Number') or '').strip()
        mail = str(r.get('Email') or '').strip().lower()
        waarde = mail or str(r.get('Monitored Value') or '').strip()
        if not rid or not waarde or rid in gezien:
            continue
        gezien.add(rid)
        pii = sorted({nl for k, nl in PII if str(r.get(k) or '').strip() not in ('', '-', 'NULL', 'null')})
        ww = str(r.get('Password') or '').strip()
        uit.append({'id': rid, 'value': waarde, 'email': mail if EMAIL.match(mail) else '', 'monitored': str(r.get('Monitored Value') or '').strip(),
                    'type': str(r.get('Monitored Type') or '').strip(), 'password': ww, 'added': _iso(r.get('Date Added')),
                    'found': _iso(r.get('Date Found')), 'compromise': str(r.get('Compromise Type') or '').strip(),
                    'source': str(r.get('Source') or '').strip(), 'origin': str(r.get('Origin') or '').strip(), 'pii': pii,
                    'status': str(r.get('Status') or '').strip()})
    return uit


# ---------------------------------------------------------------- API
def _eis(c: Ctx) -> None:
    if not (is_beheerder(c.staat) or is_directie(c.staat)):
        raise ApiFout('Exports inlezen mag de app-beheerder of de directie.')


def _bestanden(b: dict) -> list[dict]:
    uit = []
    for f in (b.get('files') or [])[:60]:
        tekst = str(f.get('text') or '')
        if len(tekst) > 5_000_000:
            raise ApiFout(f"{f.get('name')}: bestand is te groot.")
        uit.append({'name': str(f.get('name') or 'bestand.csv'), 'text': tekst, **herken(str(f.get('name') or ''), tekst)})
    if not uit:
        raise ApiFout('Kies een of meer CSV-bestanden.')
    return uit


@api('dw.import.voorbeeld')
def import_voorbeeld(c: Ctx, b: dict) -> dict:
    """{files: [{name, text}]}: wat er in de bestanden staat en bij welk Autotask-bedrijf het hoort (nog niets opgeslagen)."""
    from .h_bullphish import lees_csv, rapport
    _zet_auth(c)
    _eis(c)
    orgs: dict = {}
    for f in _bestanden(b):
        if f['kind'] == '?':
            orgs.setdefault(('?', f['name']), {'kind': '?', 'org': f['name'], 'files': [f['name']]})
            continue
        o = orgs.setdefault((f['kind'], f['org'].lower()), {'kind': f['kind'], 'org': f['org'], 'key': sleutel(f['org']), 'files': [], 'records': 0,
                                                             'people': set(), 'periods': set(), 'users': 0, 'parts': set()})
        o['files'].append(f['name'])
        if f['kind'] == 'darkweb':
            rec = lees_dwid(f['text'])
            o['records'] += len(rec)
            o['people'] |= {x['email'] for x in rec if x['email']}
            o['passwords'] = o.get('passwords', 0) + sum(1 for x in rec if x['password'])
            o['periods'] |= {x['added'] for x in rec if x['added']}
        else:
            r = rapport(lees_csv(f['text'], f.get('part') or ''))
            o['users'] = max(o['users'], len(r['users']))
            o['parts'].add(f.get('part') or '?')
            if f.get('from'):
                o['periods'].add(f"{f['from']} t/m {f['to']}")
    uit = []
    for o in orgs.values():
        if o['kind'] != '?':
            match = bedrijf_op_naam(o['org'])
            per = sorted(o['periods'])
            o.update({'people': len(o['people']), 'parts': sorted(o['parts']), 'company': match,
                      'period': (f"{per[0]} t/m {per[-1]}" if o['kind'] == 'darkweb' and per else ', '.join(per))})
            o.pop('periods', None)
        uit.append(o)
    uit.sort(key=lambda o: (o['kind'], o['org'].lower()))
    return {'orgs': uit}


@api('dw.import')
def import_uitvoeren(c: Ctx, b: dict) -> dict:
    """{files, companies: {'<soort>:<sleutel>': companyId | null}}: inlezen en gedeeld bewaren. Opnieuw inlezen vult aan (records
    op Record Number, BullPhish-rapporten op periode) en overschrijft niets dubbel."""
    from . import h_bullphish as BP
    from . import h_darkweb as DW
    _zet_auth(c)
    _eis(c)
    keuze = b.get('companies') or {}
    groepen: dict = {}
    for f in _bestanden(b):
        if f['kind'] != '?':
            groepen.setdefault((f['kind'], sleutel(f['org'])), []).append(f)
    namen = {}
    try:
        from . import h_autotask as A
        from .h_management import alle_bedrijven
        namen = alle_bedrijven(A._at()) if A._sleutel() is not None else {}
    except ApiFout:
        namen = {}
    ik = getattr(getattr(c.staat, 'auth', None), 'account', None) or {}
    wie = str(ik.get('name') or ik.get('username') or '')
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    uit = []
    for (soort, k), files in groepen.items():
        org = files[0]['org']
        cid = keuze.get(f'{soort}:{k}', 'auto')
        if cid == 'auto':
            m = bedrijf_op_naam(org)
            cid = m['id'] if m else None
        cid = int(cid) if cid not in (None, '', 'null') and str(cid).lstrip('-').isdigit() else None
        bedrijf = namen.get(cid, '') if cid is not None else ''
        if soort == 'darkweb':
            oud = _eerder(soort, k)
            rec = {x['id']: x for x in oud.get('records') or []}
            nieuw = 0
            for f in files:
                for x in lees_dwid(f['text']):
                    nieuw += x['id'] not in rec
                    rec[x['id']] = x
            d = {'org': org, 'key': k, 'companyId': cid, 'company': bedrijf, 'records': sorted(rec.values(), key=lambda x: x['added'], reverse=True),
                 'importedAt': nu, 'by': wie}
            _bewaar('darkweb', k, d)
            uit.append({'kind': soort, 'org': org, 'records': len(rec), 'new': nieuw, 'company': bedrijf})
        else:
            oud = _eerder(soort, k)
            rapporten = {r['periodKey']: r for r in oud.get('reports') or []}
            per: dict = {}
            for f in files:
                per.setdefault((f.get('from') or '', f.get('to') or ''), []).append(f)
            for (van, tot), fs in per.items():
                secties = [s for f in fs for s in BP.lees_csv(f['text'], f.get('part') or '')]
                r = BP.rapport(secties)
                r['parts'] = sorted({f.get('part') or '?' for f in fs})
                r['period'] = {'from': van, 'to': tot}
                r['periodKey'] = f'{van}_{tot}'
                if r['periodKey'] in rapporten:   # al eerder ingelezen: het andere deel (training/phishing) aanvullen
                    vorig = rapporten[r['periodKey']]
                    if set(vorig.get('parts') or []) - set(r['parts']) and vorig.get('_secties'):
                        secties = vorig['_secties'] + secties
                        r = {**BP.rapport(secties), 'parts': sorted(set(vorig['parts']) | set(r['parts'])), 'period': r['period'], 'periodKey': r['periodKey']}
                r['_secties'] = secties
                rapporten[r['periodKey']] = r
            d = {'org': org, 'key': k, 'companyId': cid, 'company': bedrijf, 'reports': sorted(rapporten.values(), key=lambda r: r['periodKey'], reverse=True),
                 'importedAt': nu, 'by': wie}
            _bewaar('bullphish', k, d)
            uit.append({'kind': soort, 'org': org, 'reports': len(rapporten), 'users': max((len(r['users']) for r in rapporten.values()), default=0),
                        'company': bedrijf})
    DW._CACHE.clear()
    BP._CACHE.clear()
    c.L(f'Exports ingelezen: {len(uit)} organisatie(s) (Dark Web ID / BullPhish ID).')
    return {'done': uit}


@api('dw.import.lijst')
def import_lijst(c: Ctx, b: dict) -> dict:
    """Wat er al is ingelezen (per soort en organisatie)."""
    _zet_auth(c)
    uit = []
    for soort in ('darkweb', 'bullphish'):
        for d in alle(soort, 60):
            uit.append({'kind': soort, 'org': d.get('org'), 'key': d.get('key'), 'company': d.get('company') or '', 'companyId': d.get('companyId'),
                        'count': len(d.get('records') or d.get('reports') or []), 'importedAt': d.get('importedAt', ''), 'by': d.get('by', '')})
    return {'items': uit, 'canImport': is_beheerder(c.staat) or is_directie(c.staat)}


@api('dw.import.weg')
def import_weg(c: Ctx, b: dict) -> dict:
    """{kind, key}: een ingelezen organisatie weer verwijderen."""
    from . import h_bullphish as BP
    from . import h_darkweb as DW
    _zet_auth(c)
    _eis(c)
    soort, k = str(b.get('kind') or ''), sleutel(b.get('key') or '')
    if soort not in ('darkweb', 'bullphish'):
        raise ApiFout('Onbekende soort.')
    with _lock:
        _index(soort, lambda keys: [x for x in keys if x != k])
        GEDEELD.schrijf_raw(f'{soort}-import:{k}', None)
    DW._CACHE.clear()
    BP._CACHE.clear()
    return {'ok': True}
