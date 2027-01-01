"""Standaard-SLA (v2.121): de SLA die de app als contractdocument maakt (h_contractdocs_tekst, SLA 1.0) is de SLA van Justdata,
in de app én in Autotask.

Wat de Autotask REST API wel en niet kan (officiële documentatie, gecontroleerd 06-12-2026):
- Een SLA zelf (normen per prioriteit, kalender) aanmaken of wijzigen kan NIET via de API: dat is eenmalig handwerk in
  Autotask > Admin > Features & Settings > Service Desk (Tickets) > Service Level Agreements. `INSTRUCTIE` zegt precies wat je invult.
- Wel: Contracts.serviceLevelAgreementID en Tickets.serviceLevelAgreementID (picklist, schrijfbaar). Een ticket krijgt de SLA van
  (1) het apparaat, (2) de contractdienst/-bundel, (3) het contract, (4) de ticketcategorie.
- Wel: werktijden van Justdata (InternalLocationWithBusinessHours, de standaardlocatie) en feestdagen (HolidaySets + Holidays).

In de app:
- `sla.status`: de normen uit de SLA (NORMEN), de SLA's uit Autotask, de gekozen standaard (of herkend op naam), hoeveel lopende
  contracten en open tickets nog een andere SLA hebben, en de werktijden/feestdagen in Autotask naast die uit de SLA.
- `sla.kies` (directie): de standaard-SLA vastleggen (GEDEELD 'sla-standaard').
- Elk contract dat de app aanmaakt krijgt de standaard-SLA: haak `voor_post` in `h_autotask.VOOR_POST` (POST Contracts zonder
  serviceLevelAgreementID). Geldt dus voor alle plekken (samensteller, vaste prijs, T&M, Diensten, licenties, kopie, ...).
- `sla.toepassen` (directie): bestaande lopende contracten en open tickets op de standaard-SLA (eerst tellen, dan doen). Langlopende
  tickets (bewust buiten de SLA, h_sdniveau) worden overgeslagen.
- `sla.werktijden` (directie): ma-vr 08:30-17:00 (Europe/Amsterdam) op de standaardlocatie en de feestdagenset 'Nederland (SLA Justdata)'
  met de algemeen erkende feestdagen (Algemene termijnenwet) voor dit en volgend jaar.
NIET getest met een echte Autotask: tijden in InternalLocationWithBusinessHours (datum + tijd), timeZoneID-label, HolidaySets.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .h_licenties import _mail
from .rechten import is_directie

log = logging.getLogger('m365beheer')
TITEL = 'sla-standaard'
HERKEN = re.compile(r'justdata|standaard|managed', re.I)
SLA_NAAM = 'Justdata SLA 1.0'
VERSIE = re.compile(r'\bsla\s*1(\.\d+)?\b', re.I)
FEESTSET = 'Nederland (SLA Justdata)'

# De normen uit de SLA (artikel 2, 3, 4, 5, 10): kantooruren ma-vr 08:30-17:00, een werkdag = 8,5 kantooruur
WERKTIJD = {'van': '08:30', 'tot': '17:00', 'dagen': ['ma', 'di', 'wo', 'do', 'vr'], 'tz': 'Europe/Amsterdam', 'werkdagUren': 8.5}
NORMEN = [
    {'p': 'P1', 'naam': 'Kritiek', 'autotask': 'Critical', 'respons': 0.5, 'responsTekst': '30 minuten', 'herstel': 4, 'herstelTekst': '4 kantooruren',
     'voortgang': 'iedere 60 minuten', 'wat': 'Kritieke dienst uitgevallen, essentieel proces ligt stil zonder bruikbaar alternatief, of ernstig actief beveiligingsincident.'},
    {'p': 'P2', 'naam': 'Hoog', 'autotask': 'High', 'respons': 2, 'responsTekst': '2 kantooruren', 'herstel': 8, 'herstelTekst': '8 kantooruren',
     'voortgang': 'iedere 4 kantooruren', 'wat': 'Belangrijke dienst ernstig beperkt, meerdere gebruikers ernstig gehinderd of essentieel proces gedeeltelijk verstoord.'},
    {'p': 'P3', 'naam': 'Normaal', 'autotask': 'Medium', 'respons': 4, 'responsTekst': '4 kantooruren', 'herstel': 25.5, 'herstelTekst': '3 werkdagen',
     'voortgang': 'iedere werkdag', 'wat': 'Beperkte verstoring. Het werk kan grotendeels doorgaan.'},
    {'p': 'P4', 'naam': 'Laag', 'autotask': 'Low', 'respons': 8.5, 'responsTekst': '1 werkdag', 'herstel': 42.5, 'herstelTekst': '5 werkdagen (alleen incidenten)',
     'voortgang': 'bij statuswijziging', 'wat': 'Geringe impact of vraag zonder directe verstoring. Een verzoek wordt apart ingepland.'},
]
OVERIG = [
    ('P1 op locatie', 'Aankomst binnen 4 kantooruren nadat vaststaat dat interventie ter plaatse nodig is (loopt parallel aan herstel).'),
    ('P1 buiten kantooruren', 'Betaalde calamiteitendienst (EUR 127,50 per uur), alleen P1, op basis van beschikbaarheid en na akkoord. De reguliere klok telt alleen kantooruren.'),
    ('Klok stilzetten', 'Herstel en aankomst mogen pauzeren bij aantoonbare blokkade door de klant of een derde (wachtstatussen); respons en updates blijven gelden.'),
    ('Escalatie', '1 Servicedesk (triage, regie), 2 Technisch specialist (P1 direct na triage), 3 Directie Justdata (dreigende overschrijding, aanhoudend P1).'),
    ('Managementdoelen', '95% respons, 98% P1-respons, 90% streefherstel, 95% updates (indicatief).'),
    ('Tarieven', 'Regulier meerwerk EUR 96,25 per uur; calamiteiteninzet EUR 127,50 per uur; projecten en wijzigingen als aparte opdracht.'),
    ('Gepland onderhoud', 'Minimaal 5 werkdagen vooraf aankondigen.'),
]
# Eenmalig in Autotask in te vullen (de API kan geen SLA aanmaken)
INSTRUCTIE = [
    'Autotask > Admin > Features & Settings > Service Desk (Tickets) > Service Level Agreements > New.',
    "Naam: 'Justdata SLA 1.0' (de app herkent hem dan vanzelf). Business hours: de standaardlocatie van Justdata (zet de knop 'Werktijden en feestdagen' hieronder die op ma-vr 08:30-17:00 met de Nederlandse feestdagen).",
    'Per prioriteit (Critical = P1, High = P2, Medium = P3, Low = P4) de doelen invullen in uren binnen kantoortijd:',
    'Critical: First Response 0,5 uur · Resolution Plan 4 uur · Resolved 4 uur',
    'High: First Response 2 uur · Resolution Plan 8 uur · Resolved 8 uur',
    'Medium: First Response 4 uur · Resolution Plan 25,5 uur (3 werkdagen) · Resolved 25,5 uur',
    'Low: First Response 8,5 uur (1 werkdag) · Resolution Plan 42,5 uur · Resolved 42,5 uur (5 werkdagen)',
    "Ticketstatussen: zet bij 'Waiting Customer' en de wachtstatussen voor leverancier/derde 'SLA-klok pauzeren' aan (artikel 4.2: opschorting bij blokkade).",
    "Opslaan, dan hier op 'Vernieuwen' en de SLA kiezen als standaard. Daarna 'Op alle lopende contracten en open tickets zetten'.",
]
FEESTNAMEN = ['Nieuwjaarsdag', 'Tweede paasdag', 'Koningsdag', 'Bevrijdingsdag', 'Hemelvaartsdag', 'Tweede pinksterdag', 'Eerste kerstdag', 'Tweede kerstdag']


def _pasen(j: int) -> date:
    a, b, c = j % 19, j // 100, j % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    maand = (h + l_ - 7 * m + 114) // 31
    dag = (h + l_ - 7 * m + 114) % 31 + 1
    return date(j, maand, dag)


def feestdagen(j: int) -> list[tuple[str, date]]:
    """Algemeen erkende feestdagen (Algemene termijnenwet art. 3) die op een werkdag kunnen vallen."""
    p = _pasen(j)
    koning = date(j, 4, 27)
    if koning.weekday() == 6:   # valt Koningsdag op zondag, dan zaterdag ervoor
        koning = date(j, 4, 26)
    return [('Nieuwjaarsdag', date(j, 1, 1)), ('Tweede paasdag', p + timedelta(days=1)), ('Koningsdag', koning), ('Bevrijdingsdag', date(j, 5, 5)),
            ('Hemelvaartsdag', p + timedelta(days=39)), ('Tweede pinksterdag', p + timedelta(days=50)), ('Eerste kerstdag', date(j, 12, 25)),
            ('Tweede kerstdag', date(j, 12, 26))]


def _at():
    from . import h_autotask as A
    return A._at()


def _getal(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def instelling(vers: bool = False) -> dict:
    try:
        d = json.loads(GEDEELD.lees_raw(TITEL, 0 if vers else 300) or '{}')
    except (ValueError, ApiFout):
        d = {}
    return d if isinstance(d, dict) else {}


def slas(at, vers: bool = False) -> list[dict]:
    """De SLA's die Autotask kent (picklist serviceLevelAgreementID van Contracts)."""
    if vers:
        at.picklist_cache.pop('Contracts', None)
    return [{'id': _getal(p['value']), 'name': str(p.get('label') or '')} for p in at.picklists('Contracts').get('serviceLevelAgreementID', [])
            if _getal(p.get('value')) is not None]


def standaard_id(at) -> int | None:
    """De gekozen standaard-SLA, alleen als Autotask hem (nog) kent."""
    sid = _getal(instelling().get('slaId'))
    return sid if sid is not None and any(x['id'] == sid for x in slas(at)) else None


def voor_post(at, pad: str, body: dict) -> dict:
    """Haak voor h_autotask.req: elk nieuw contract krijgt de standaard-SLA (tenzij de aanroeper zelf een SLA meegeeft)."""
    if pad != 'Contracts' or not isinstance(body, dict) or body.get('serviceLevelAgreementID') is not None:
        return body
    try:
        sid = standaard_id(at)
    except Exception as e:  # noqa: BLE001 - een contract maken mag nooit mislukken door de SLA-instelling
        log.info('Standaard-SLA bij nieuw contract: %s', e)
        return body
    return {**body, 'serviceLevelAgreementID': sid} if sid is not None else body


def _actieve_contracten(at) -> list[dict]:
    st = at.picklists('Contracts').get('status', [])
    actief = [_getal(p['value']) for p in st if re.search(r'^\s*active|actief', str(p.get('label') or ''), re.I)] or [1]
    return at.query('Contracts', [{'op': 'in', 'field': 'status', 'value': actief}], ['id', 'contractName', 'companyID', 'serviceLevelAgreementID', 'endDate'], 5000)


def _open_tickets(at) -> list[dict]:
    from .h_autotask import _klaar, eindstatussen
    # afgerond = Complete, Ready to Invoice (afgerond, wacht op de administratie) en andere eindstatussen (bijv. 'Autocompleted by RMM'):
    # die tickets nooit aanraken, anders gaan meldingen/workflowregels van Autotask af op al afgeronde tickets
    klaar = set(_klaar(at, 'Tickets')) | {v for v in eindstatussen(at).values() if v is not None}
    klaar |= {p['value'] for p in at.picklists('Tickets').get('status', [])
              if re.search(r'invoic|factur|autocomplet|resolved|opgelost', str(p.get('label') or ''), re.I)}
    klaar = sorted(klaar, key=str)
    return at.query('Tickets', [{'op': 'notIn', 'field': 'status', 'value': klaar}], ['id', 'ticketNumber', 'serviceLevelAgreementID', 'contractID', 'companyID'], 5000)


def _langlopend() -> set:
    try:
        return {str(k) for k in json.loads(GEDEELD.lees_raw('servicedesk-langlopend', 60) or '{}')}
    except (ValueError, ApiFout):
        return set()


@api('sla.status')
def sla_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    at = _at()
    lijst = slas(at, bool(b.get('fresh')))
    inst = instelling(bool(b.get('fresh')))
    sid = _getal(inst.get('slaId'))
    voorstel = None
    if sid is None or not any(x['id'] == sid for x in lijst):
        # eerst de SLA volgens de instructie ('Justdata SLA 1.0'), dan andere SLA 1.x, pas daarna oudere Justdata/standaard-SLA's
        kand = sorted((x for x in lijst if HERKEN.search(x['name']) or VERSIE.search(x['name'])),
                      key=lambda x: (x['name'].strip().lower() != SLA_NAAM.lower(), not VERSIE.search(x['name'])))
        voorstel = (kand or [None])[0]
    uit = {'normen': NORMEN, 'werktijd': WERKTIJD, 'overig': OVERIG, 'instructie': INSTRUCTIE, 'slas': lijst, 'chosen': inst if sid is not None else None,
           'known': sid is not None and any(x['id'] == sid for x in lijst), 'suggest': voorstel, 'canEdit': is_directie(c.staat)}
    if b.get('counts') and sid is not None:
        try:
            k = _actieve_contracten(at)
            uit['contracts'] = {'total': len(k), 'other': sum(1 for x in k if _getal(x.get('serviceLevelAgreementID')) != sid)}
            weg = _langlopend()
            t = [x for x in _open_tickets(at) if str(x['id']) not in weg]
            uit['tickets'] = {'total': len(t), 'other': sum(1 for x in t if _getal(x.get('serviceLevelAgreementID')) != sid)}
        except ApiFout as e:
            uit['countError'] = str(e)
    try:
        uit['hours'] = _werktijden_lezen(at)
    except ApiFout as e:
        uit['hoursError'] = str(e)
    return uit


@api('sla.kies')
def sla_kies(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kiest de standaard-SLA.')
    at = _at()
    sid = _getal(b.get('slaId'))
    x = next((s for s in slas(at, True) if s['id'] == sid), None)
    if not x:
        raise ApiFout('Deze SLA bestaat niet (meer) in Autotask; vernieuw de lijst.')
    from .h_afwijkingen import muteer
    nieuw = {'slaId': x['id'], 'slaName': x['name'], 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': _mail(c)}
    inst = muteer(TITEL, lambda d: d.update(nieuw) or d)
    c.L(f"Standaard-SLA: {x['name']}. Nieuwe contracten krijgen deze SLA.")
    return {'chosen': inst}


@api('sla.toepassen')
def sla_toepassen(c: Ctx, b: dict) -> dict:
    """{what: contracts|tickets|both, apply}: zonder apply alleen tellen; met apply PATCH serviceLevelAgreementID."""
    from .clients import Draden
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie zet de SLA op contracten en tickets.')
    at = _at()
    sid = standaard_id(at)
    if sid is None:
        raise ApiFout('Kies eerst de standaard-SLA (die moet in Autotask bestaan).')
    wat = b.get('what') or 'both'
    doel = []
    if wat in ('contracts', 'both'):
        doel += [('Contracts', x['id'], x.get('contractName') or '') for x in _actieve_contracten(at) if _getal(x.get('serviceLevelAgreementID')) != sid]
    if wat in ('tickets', 'both'):
        weg = _langlopend()
        doel += [('Tickets', x['id'], x.get('ticketNumber') or '') for x in _open_tickets(at) if _getal(x.get('serviceLevelAgreementID')) != sid and str(x['id']) not in weg]
    if not b.get('apply'):
        return {'contracts': sum(1 for d in doel if d[0] == 'Contracts'), 'tickets': sum(1 for d in doel if d[0] == 'Tickets')}
    fouten, ok = [], 0

    def een(d):
        try:
            at.req('PATCH', d[0], {'id': d[1], 'serviceLevelAgreementID': sid})
            return None
        except ApiFout as e:
            return f"{'contract' if d[0] == 'Contracts' else 'ticket'} {d[2] or d[1]}: {str(e)[:140]}"
    with Draden(max_workers=2) as ex:
        for f in ex.map(een, doel):
            if f:
                fouten.append(f)
            else:
                ok += 1
    c.L(f"Standaard-SLA gezet op {ok} contract(en)/ticket(s)" + (f", {len(fouten)} niet gelukt" if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten[:50], 'failed': len(fouten)}


# ---------------------------------------------------------------- werktijden en feestdagen (InternalLocationWithBusinessHours, HolidaySets)
DAGEN = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


def _locatie(at) -> dict | None:
    r = at.query('InternalLocationWithBusinessHours', [{'op': 'gte', 'field': 'id', 'value': 0}], None, 50)
    return next((x for x in r if x.get('isDefault')), r[0] if r else None)


def _uur(v) -> str:
    s = str(v or '')
    m = re.search(r'T(\d\d:\d\d)', s) or re.search(r'^(\d\d:\d\d)', s)
    return m.group(1) if m else ''


def _werktijden_lezen(at) -> dict:
    loc = _locatie(at)
    if not loc:
        return {'found': False}
    dagen = {d: [_uur(loc.get(f'{d}BusinessHoursStartTime')), _uur(loc.get(f'{d}BusinessHoursEndTime'))] for d in DAGEN}
    tz = {str(p['value']): p['label'] for p in at.picklists('InternalLocationWithBusinessHours').get('timeZoneID', [])}
    goed = all(dagen[d] == [WERKTIJD['van'], WERKTIJD['tot']] for d in DAGEN[:5]) and all(not dagen[d][0] for d in DAGEN[5:])
    feest = None
    if loc.get('holidaySetID'):
        try:
            feest = (at.req('GET', f"HolidaySets/{int(loc['holidaySetID'])}") or {}).get('item') or {}
        except ApiFout:
            feest = None
    return {'found': True, 'id': loc['id'], 'name': loc.get('name') or '', 'days': dagen, 'timeZone': tz.get(str(loc.get('timeZoneID')), str(loc.get('timeZoneID') or '')),
            'holidaySet': (feest or {}).get('holidaySetName') or '', 'ok': goed and bool(feest)}


@api('sla.werktijden')
def sla_werktijden(c: Ctx, b: dict) -> dict:
    """Werktijden van Justdata in Autotask volgens de SLA: ma-vr 08:30-17:00, weekend geen, feestdagenset met de Nederlandse feestdagen."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie wijzigt de werktijden in Autotask.')
    at = _at()
    loc = _locatie(at)
    if not loc:
        raise ApiFout('Autotask gaf geen standaardlocatie (InternalLocationWithBusinessHours). Recht nodig: Admin > Features & Settings > Your Organization.')
    stappen = []
    # feestdagenset: die de locatie al heeft (bijv. met eigen sluitingsdagen) wordt aangevuld, nooit vervangen;
    # zonder set: bestaand op naam, anders nieuw. Met dit en volgend jaar.
    setnaam = FEESTSET
    if loc.get('holidaySetID'):
        hid, sets = int(loc['holidaySetID']), [1]
        try:
            setnaam = ((at.req('GET', f'HolidaySets/{hid}') or {}).get('item') or {}).get('holidaySetName') or setnaam
        except ApiFout:
            pass
    else:
        sets = at.query('HolidaySets', [{'op': 'eq', 'field': 'holidaySetName', 'value': FEESTSET}], ['id', 'holidaySetName'], 5)
        hid = sets[0]['id'] if sets else (at.req('POST', 'HolidaySets', {'holidaySetName': FEESTSET, 'holidaySetDescription':
                                                                       'Algemeen erkende feestdagen (Algemene termijnenwet), servicevenster volgens de SLA van Justdata'}) or {}).get('itemId')
    if not hid:
        raise ApiFout('Autotask maakte de feestdagenset niet aan.')
    stappen.append(f"Feestdagenset '{setnaam}' {'aangevuld' if sets else 'aangemaakt'}")
    al = {str(x.get('holidayDate') or '')[:10] for x in at.query('Holidays', [{'op': 'eq', 'field': 'holidaySetID', 'value': int(hid)}], ['id', 'holidayDate'], 200)}
    nieuw = 0
    for j in (date.today().year, date.today().year + 1):
        for naam, d in feestdagen(j):
            if d.isoformat() not in al:
                at.req('POST', 'Holidays', {'holidaySetID': int(hid), 'holidayName': naam, 'holidayDate': f'{d.isoformat()}T00:00:00'})
                nieuw += 1
    stappen.append(f'{nieuw} feestdag(en) toegevoegd' if nieuw else 'Feestdagen stonden er al')
    # werktijden: tijden als datum + tijd (Autotask eist beide), weekend leeg
    body = {'id': loc['id'], 'holidaySetID': int(hid), 'noHoursOnHolidays': True}
    for d in DAGEN[:5]:
        body[f'{d}BusinessHoursStartTime'] = f"2000-01-01T{WERKTIJD['van']}:00"
        body[f'{d}BusinessHoursEndTime'] = f"2000-01-01T{WERKTIJD['tot']}:00"
    for d in DAGEN[5:]:
        body[f'{d}BusinessHoursStartTime'] = None
        body[f'{d}BusinessHoursEndTime'] = None
    tz = at.picklists('InternalLocationWithBusinessHours').get('timeZoneID', [])
    ams = next((p for p in tz if re.search(r'amsterdam', str(p.get('label') or ''), re.I)), None)
    if ams:
        body['timeZoneID'] = _getal(ams['value'])
    at.req('PATCH', 'InternalLocationWithBusinessHours', body)
    stappen.append(f"Werktijden ma-vr {WERKTIJD['van']}-{WERKTIJD['tot']}, weekend en feestdagen geen kantoortijd" + (f", tijdzone {ams['label']}" if ams else ''))
    c.L('Werktijden en feestdagen van Justdata in Autotask gezet volgens de SLA.')
    return {'steps': stappen, 'hours': _werktijden_lezen(at)}


def _registreer() -> None:
    from . import h_autotask as A
    if voor_post not in A.VOOR_POST:
        A.VOOR_POST.append(voor_post)


_registreer()
