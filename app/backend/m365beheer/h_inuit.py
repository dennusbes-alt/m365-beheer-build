"""Aanvraag en bewaking van in en uit dienst (v2.170, adviesrapport 5.8). Hoort bij h_afvinklijst ('lijst.').

- lijst.aanvraag: het aanvraagformulier op een ticket. Maakt de afvinklijst meteen, dus nog voordat er een account is, of vult een
  bestaande lijst aan. Vaste velden per soort (VELDEN); wat niet van toepassing is vul je zo in. Alles ingevuld = stap 'aanvraag' af.
- lijst.overzicht: alle lopende aanvragen met verantwoordelijke, datum, voortgang, open stappen, waar het op wacht en afwijkingen.
- melding(): de verantwoordelijke krijgt bericht als de datum nadert, vandaag is of voorbij is en er nog stappen open staan.
- Heeft de klant een beheerde e-mailhandtekening (INKY), dan vraagt het formulier ook alles wat daarin staat: functie, 06-nummer, vast nummer, foto ...
  (h_handtekening.gevraagd_bij; bewaard als l['ht']). Zonder die gegevens blijft de stap 'aanvraag' open. lijst.vraag maakt er een bericht voor de klant van.
De app voert op de datum zelf niets uit: dat blijft een handeling van de medewerker."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
# (sleutel, label, voorbeeld)
VELDEN = {
    'nieuw': [('functie', 'Functie en afdeling', 'Bijv. planner, afdeling Logistiek'), ('referentie', 'Zelfde inrichting als collega', 'Naam van de collega, of n.v.t.'),
              ('licenties', 'Licenties', 'Bijv. Business Premium'), ('rechten', 'Toegang tot groepen, postvakken en bestanden', 'Bijv. zelfde als collega, plus postvak info@'),
              ('hardware', 'Apparatuur', 'Bijv. nieuwe laptop met dock, of n.v.t.'), ('aanvrager', 'Aangevraagd door (bevoegd)', 'Naam van de contactpersoon')],
    'uit': [('postvak', 'Wat moet er met het postvak gebeuren', 'Bijv. gedeeld postvak, toegang voor de leidinggevende'), ('bestanden', 'Wie krijgt de bestanden (OneDrive)', 'Naam van de collega, of bewaren'),
            ('licenties', 'Licenties', 'Bijv. vrijgeven en opzeggen'), ('hardware', 'Apparatuur die terugkomt', 'Bijv. laptop en telefoon, of n.v.t.'),
            ('aanvrager', 'Aangevraagd door (bevoegd)', 'Naam van de contactpersoon')]}
# velden voor de e-mailhandtekening: veld in de handtekening -> (sleutel, label, voorbeeld)
HT = {'afdeling': ('ht_afdeling', 'Afdeling', 'Bijv. Logistiek'), 'mobiel': ('ht_mobiel', '06-nummer voor de handtekening', 'Bijv. 06 12345678, of n.v.t.'),
      'vast': ('ht_vast', 'Vast nummer voor de handtekening', 'Bijv. 020 1234567, of n.v.t.'), 'linkedin': ('ht_linkedin', 'LinkedIn-pagina van de medewerker', 'https://www.linkedin.com/in/..., of n.v.t.'),
      'werkdagen': ('ht_werkdagen', 'Werkdagen voor de handtekening', 'Bijv. ma, di en do, of n.v.t.'),
      'foto': ('ht_foto', 'Pasfoto voor de handtekening', 'Bijv. ontvangen per e-mail, of n.v.t.')}
HT_STAP = ('handtekening', 'E-mailhandtekening: functie, telefoonnummers en eventueel werkdagen en foto staan in Microsoft 365, en de handtekening klopt in een proefmail')
# zo vraagt de app het aan de klant (lijst.vraag); wat hier niet staat zoekt Justdata zelf uit
VRAAG = {'functie': 'Functie', 'referentie': 'Van welke collega mogen we de rechten en inrichting overnemen?', 'rechten': 'Welke groepen, gedeelde postvakken en mappen zijn nodig?',
         'hardware': 'Is er een laptop, telefoon of andere apparatuur nodig?', 'ht_afdeling': 'Afdeling', 'ht_mobiel': '06-nummer (zakelijk, komt in de e-mailhandtekening; laat het weten als er geen is)',
         'ht_vast': 'Vast of direct telefoonnummer (komt in de e-mailhandtekening)', 'ht_linkedin': 'Link naar de LinkedIn-pagina (voor de e-mailhandtekening)',
         'ht_werkdagen': 'Op welke dagen werkt de medewerker? (komt in de e-mailhandtekening; laat het weten als dat er niet bij hoeft)',
         'ht_foto': 'Een pasfoto voor de e-mailhandtekening (als bijlage bij uw antwoord)',
         'postvak': 'Wat moet er met het postvak gebeuren, en wie krijgt er toegang?', 'bestanden': 'Wie krijgt de bestanden van de medewerker?'}
LATER = {'volgt', 'volgt nog', 'onbekend', 'nog onbekend', 'nog niet bekend', 'nnb', 'n.n.b.', 'tbd', '?'}


def velden(soort: str, ht: list | None = None) -> list[tuple]:
    """De velden van het formulier; ht = wat er in de beheerde handtekening van deze klant staat (None = geen handtekening)."""
    if soort != 'nieuw' or ht is None:
        return VELDEN[soort]
    return [('functie', 'Functie (komt zo in de handtekening)' if 'functie' in ht else 'Functie', 'Bijv. planner'),
            *(HT[v] for v in HT if v in ht or v == 'afdeling'), *VELDEN['nieuw'][1:]]


def _ht(staat, tid: str, company: str) -> tuple[dict | None, str]:
    """(beheerde handtekening van deze klant, melding als dat niet te bepalen was)."""
    from .h_handtekening import gevraagd_bij
    try:
        return gevraagd_bij(staat, tid, company), ''
    except Exception as e:  # noqa: BLE001 - INKY of de gedeelde opslag hapert: het formulier moet gewoon werken
        log.info('In dienst, handtekening: %s', e)
        return None, 'De app kon nu niet nagaan of deze klant een beheerde e-mailhandtekening heeft. Vraag voor de zekerheid functie, 06-nummer en vast nummer na.'


def _datum(s) -> date | None:
    try:
        return date.fromisoformat(str(s or '')[:10])
    except ValueError:
        return None


def _leeg(w) -> bool:
    """Niet ingevuld, of nog niet bekend ('volgt'): dan moet iemand er nog achteraan."""
    return str(w or '').strip().lower().rstrip('.') in {'', *(x.rstrip('.') for x in LATER)}


def ontbreekt(l: dict) -> list[str]:
    """Labels van wat er in de aanvraag nog niet is ingevuld."""
    a = l.get('aanvraag') or {}
    mist = [label for k, label, _ in velden(l['soort'], l.get('ht')) if _leeg(a.get(k))]
    if not _datum(l.get('datum')):
        mist.insert(0, 'Datum in dienst' if l['soort'] == 'nieuw' else 'Datum uit dienst')
    if not (l.get('wie') or {}).get('name'):
        mist.append('Verantwoordelijke')
    return mist


def regels(l: dict) -> list[str]:
    """De aanvraag als tekstregels (ticketbeschrijving)."""
    uit = []
    if _datum(l.get('datum')):
        uit.append(('In dienst' if l['soort'] == 'nieuw' else 'Uit dienst') + f": {_datum(l['datum']).strftime('%d-%m-%Y')}" + (f" {l['tijd']}" if l.get('tijd') else ''))
    if (l.get('wie') or {}).get('name'):
        uit.append(f"Verantwoordelijk: {l['wie']['name']}")
    return uit + [f'{label}: {(l.get("aanvraag") or {})[k]}' for k, label, _ in velden(l['soort'], l.get('ht')) if (l.get('aanvraag') or {}).get(k)]


def _tenant_van(company_id) -> str:
    from . import h_autotask as A
    return next((t for t, k in A._klanten().items() if str((k or {}).get('companyId')) == str(company_id)), '')


def _bedrijf(at, company_id) -> str:
    from .h_management import _in
    try:
        return next((x.get('companyName') or '' for x in _in(at, 'Companies', {company_id}, ['id', 'companyName'])), '') if company_id is not None else ''
    except ApiFout:
        return ''


def _nummer(w, vorm: str) -> str:
    """Telefoonnummer in de schrijfwijze van de handtekening; wat geen nummer is (n.v.t., 'volgt') blijft zoals het is."""
    from .h_handtekening import tel_net
    return tel_net(w, vorm)[0] or str(w or '')


def account(l: dict) -> dict:
    """Wat uit de aanvraag zo in het nieuwe Microsoft 365-account kan."""
    a = l.get('aanvraag') or {}
    w = {k: '' if _leeg(a.get(v)) or str(a.get(v)).strip().lower().replace('.', '') in ('nvt', 'geen', 'nee') else str(a[v]).strip() for k, v in
         (('title', 'functie'), ('dept', 'ht_afdeling'), ('mobile', 'ht_mobiel'), ('phone', 'ht_vast'), ('days', 'ht_werkdagen'))}
    return {**w, 'title': w['title'][:128], 'dept': w['dept'][:64]} if any(w.values()) else {}


@api('lijst.handtekening')
def lijst_handtekening(c: Ctx, b: dict) -> dict:
    """{companyId?, company?, tid?, ticketId?}: bij het aanmaken van een account: wat er in de beheerde handtekening van deze klant staat (ht, of None)
    en wat er op dit ticket al voor de nieuwe medewerker(s) is ingevuld."""
    from . import h_afvinklijst as L
    _zet_auth(c)
    tid = str(b.get('tid') or '') or (_tenant_van(b['companyId']) if b.get('companyId') is not None else '')
    ht, fout = _ht(c.staat, tid, str(b.get('company') or ''))
    lijsten = [x for _, x in L._van_ticket(L._stand(), int(b['ticketId']))] if b.get('ticketId') else []
    return {'ht': ht, 'melding': fout, 'aanvragen': [{'medewerker': l['medewerker'], **account(l)} for l in lijsten if l.get('soort') == 'nieuw' and l.get('aanvraag')]}


@api('lijst.vraag')
def lijst_vraag(c: Ctx, b: dict) -> dict:
    """{ticketId, key}: wat er in deze aanvraag nog ontbreekt als kant-en-klaar bericht aan de klant. Er gaat niets weg: versturen doet de medewerker zelf."""
    from . import h_afvinklijst as L
    _zet_auth(c)
    l = next((x for _, x in L._van_ticket(L._stand(), int(b['ticketId'])) if x.get('key') == str(b.get('key') or '')), None)
    if not l or l.get('soort') not in VELDEN:
        raise ApiFout('Deze aanvraag is niet gevonden. Open de afvinklijst opnieuw.')
    a = l.get('aanvraag') or {}
    vragen = [VRAAG[k] for k, _, _ in velden(l['soort'], l.get('ht')) if k in VRAAG and _leeg(a.get(k))]
    nieuw = l['soort'] == 'nieuw'
    if not _datum(l.get('datum')):
        vragen.insert(0, 'Datum in dienst' if nieuw else 'Laatste werkdag, en vanaf welk tijdstip het account dicht mag')
    if not vragen:
        return {'text': '', 'mist': ontbreekt(l)}
    kop = (f"Om alles voor {l['medewerker']} op tijd klaar te zetten, hebben we nog een paar gegevens nodig:" if nieuw
           else f"Om het vertrek van {l['medewerker']} goed af te handelen, hebben we nog een paar gegevens nodig:")
    return {'text': kop + '\n\n' + '\n'.join(f'- {v}' for v in vragen) + '\n\nU kunt gewoon op deze e-mail antwoorden.', 'mist': ontbreekt(l)}


@api('lijst.velden')
def lijst_velden(c: Ctx, b: dict) -> dict:
    """{companyId?, company?}: de velden van het formulier en de collega's die verantwoordelijk kunnen zijn. Heeft de klant een beheerde
    handtekening, dan staan de gegevens daarvoor er ook bij (ht)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    ht, melding_ = _ht(c.staat, _tenant_van(b['companyId']) if b.get('companyId') is not None else '', str(b.get('company') or '')) if b.get('companyId') is not None or b.get('company') else (None, '')
    return {'velden': {s: [{'k': k, 'label': lab, 'vb': vb} for k, lab, vb in velden(s, ht['velden'] if ht else None)] for s in VELDEN},
            'ht': ht, 'htMelding': melding_,
            'people': [{'key': str(m['key']), 'name': m['name']} for m in A.medewerkers(at)], 'me': str(ik.get('key') or ik['id'])}


@api('lijst.aanvraag')
def lijst_aanvraag(c: Ctx, b: dict) -> dict:
    """{ticketId, key?, soort, medewerker, email?, datum, tijd?, wie, velden{}}: aanvraag vastleggen; maakt of vult de afvinklijst."""
    from . import h_afvinklijst as L
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    soort = b.get('soort')
    naam, email = ' '.join(str(b.get('medewerker') or '').split())[:120], str(b.get('email') or '').strip()[:160]
    if soort not in VELDEN:
        raise ApiFout('Kies of het om in dienst of uit dienst gaat.')
    if len(naam) < 2:
        raise ApiFout('Vul de naam van de medewerker in.')
    if not _datum(b.get('datum')):
        raise ApiFout('Vul de datum in.')
    if soort == 'uit' and '@' not in email:
        raise ApiFout('Vul het e-mailadres (account) in van de medewerker die uit dienst gaat.')
    wie = next((m for m in A.medewerkers(at) if str(m['key']) == str(b.get('wie') or '')), None)
    if not wie:
        raise ApiFout('Kies wie er verantwoordelijk is voor deze aanvraag.')
    t = at.req('GET', f"Tickets/{int(b['ticketId'])}").get('item') or {}
    if not t.get('id'):
        raise ApiFout('Het ticket is niet gevonden in Autotask.')
    tid, in_ = _tenant_van(t.get('companyID')), b.get('velden') or {}
    ht = None
    if soort == 'nieuw':
        h, fout_ = _ht(c.staat, tid, str(b.get('company') or '') or _bedrijf(at, t.get('companyID')))
        ht = h['velden'] if h else [v for v, x in HT.items() if x[0] in in_] + ['functie'] if fout_ and any(k.startswith('ht_') for k in in_) else None
        in_ = {**in_, **{k: _nummer(in_.get(k), (h or {}).get('tel') or 'int') for k in ('ht_mobiel', 'ht_vast') if in_.get(k)}}
    zet = {'datum': str(b['datum'])[:10], 'tijd': str(b.get('tijd') or '')[:5], 'wie': {'key': str(wie['key']), 'name': wie['name']},
           'aanvraag': {k: str(in_.get(k) or '').strip()[:500] for k, _, _ in velden(soort, ht)}, **({'ht': ht} if ht is not None else {})}
    l = L.van_aanvraag(c, at, t, soort, naam, email, zet, str(b.get('key') or ''), tid)
    c.L(f"Aanvraag {'nieuwe medewerker' if soort == 'nieuw' else 'uit dienst'} vastgelegd voor {naam}" + (f", nog in te vullen: {', '.join(ontbreekt(l))}." if ontbreekt(l) else '.'))
    return {'list': l, 'lists': [x for _, x in L._van_ticket(L._stand(), t['id'])], 'mist': ontbreekt(l)}


def _moment(l: dict, nu: datetime | None = None) -> str:
    """'' (geen datum), laat, vandaag, bijna (binnen 3 dagen) of gepland."""
    d, nu = _datum(l.get('datum')), nu or datetime.now()
    if not d:
        return ''
    if d < nu.date() or (d == nu.date() and l['soort'] == 'uit' and l.get('tijd') and l['tijd'] <= nu.strftime('%H:%M')):
        return 'laat'
    return 'vandaag' if d == nu.date() else 'bijna' if d <= nu.date() + timedelta(days=3) else 'gepland'


@api('lijst.overzicht')
def lijst_overzicht(c: Ctx, b: dict) -> dict:
    """Alle lopende aanvragen in en uit dienst (en wat de laatste 14 dagen klaar is)."""
    from . import h_afvinklijst as L
    from . import h_autotask as A
    from .h_management import _in
    from .h_servicedesk import afgerond_statussen
    _zet_auth(c)
    at, ik = A._at(), {}
    try:
        ik = A._ik(at)
    except ApiFout:
        pass
    grens = (datetime.now() - timedelta(days=14)).isoformat()
    lijsten = [(k, l) for k, l in L._stand(bool(b.get('fresh'))).items() if l.get('soort') in VELDEN and (any(not i['done'] for i in l['items']) or str(l.get('at') or '') > grens)]
    tickets, ruw, wacht, fout = {}, {}, {}, ''
    try:
        dicht = {str(x) for x in afgerond_statussen(at)}
        ruw = {t['id']: t for t in _in(at, 'Tickets', {l['ticketId'] for _, l in lijsten}, ['id', 'status', 'companyID'])}
        tickets = {i: str(t.get('status')) in dicht for i, t in ruw.items()}
    except ApiFout as e:
        fout = f'De stand van de tickets is niet opgehaald: {str(e)[:160]}'
    try:
        from .h_wachten import gewenst
        wacht = gewenst()
    except Exception as e:  # noqa: BLE001
        log.info('In en uit dienst, wachten op: %s', e)
    rijen = []
    for k, l in lijsten:
        open_ = [i['tekst'] for i in l['items'] if not i['done']]
        dicht_ = tickets.get(l['ticketId'])
        if dicht_ and str(l.get('at') or '') < grens:   # oude lijst op een afgerond ticket: geschiedenis, geen werk
            continue
        rijen.append({'key': l.get('key') or k, 'ticketId': l['ticketId'], 'number': l.get('ticketNumber') or '', 'companyId': (ruw.get(l['ticketId']) or {}).get('companyID'), 'company': l.get('company') or l.get('org') or '', 'soort': l['soort'],
                      'medewerker': l['medewerker'], 'datum': l.get('datum') or '', 'tijd': l.get('tijd') or '', 'moment': _moment(l) if open_ else 'klaar', 'wie': (l.get('wie') or {}).get('name') or '',
                      'mijn': bool(ik) and _van_mij(l, ik), 'gedaan': len(l['items']) - len(open_), 'totaal': len(l['items']), 'nvt': sum(1 for i in l['items'] if i.get('nvt')),
                      'open': open_, 'mist': ontbreekt(l) if open_ else [], 'wachtOp': (wacht.get(l['ticketId']) or ('', ''))[1], 'dicht': bool(dicht_ and open_)})
    volg = {'laat': 0, 'vandaag': 1, 'bijna': 2, '': 3, 'gepland': 4, 'klaar': 5}
    return {'rows': sorted(rijen, key=lambda r: (volg[r['moment']], r['datum'] or '9', r['medewerker'].lower())), 'error': fout}


def _van_mij(l: dict, ik: dict) -> bool:
    w = l.get('wie') or {}
    return bool(w) and (str(w.get('key')) == str(ik.get('key') or ik.get('id')) or (w.get('name') or '-').lower() == str(ik.get('name') or '').lower())


def melding(ik: dict) -> list[dict]:
    from . import h_afvinklijst as L
    uit = []
    for k, l in L._stand().items():
        over = sum(1 for i in l['items'] if not i['done'])
        m = _moment(l) if l.get('soort') in VELDEN else ''
        if not over or m not in ('laat', 'vandaag', 'bijna') or not _van_mij(l, ik):
            continue
        d = _datum(l['datum'])
        if (date.today() - d).days > 30:
            continue
        wat = 'in dienst' if l['soort'] == 'nieuw' else 'uit dienst'
        wanneer = f"{'vandaag' if d == date.today() else d.strftime('%d-%m')}{' om ' + l['tijd'] if l.get('tijd') else ''}"
        uit.append({'id': f'inuit-{k}-{m}-{l["datum"]}', 'kind': 'inuit', 'title': f"{l['medewerker']} {'ging' if d < date.today() else 'gaat'} {wanneer} {wat}",
                    'text': f"{l.get('company') or ''}: nog {over} {'stap' if over == 1 else 'stappen'} open", 'at': '', 'ticketId': l['ticketId'], 'go': 'inuit', 'urgent': m != 'bijna'})
    return uit
