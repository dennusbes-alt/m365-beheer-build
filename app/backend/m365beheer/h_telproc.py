"""Vaste procedure bij nieuwe medewerker / uit dienst: eerst Microsoft 365, dan telefonie (v2.130 en v2.132, 'tel.proc.').
Sinds v2.135 ook voor klanten met een server en (als aanbod) voor alle andere klanten: zie h_svproc. Dit bestand bewaart en bewaakt ze allemaal.

Geldt alleen voor de klant(en) in KLANTEN (SHA-256 van het eerste woord van de bedrijfsnaam: geen klantnamen in de code). Bij alle andere
klanten geeft `info` {active: False} en verandert er niets.

- Stap 1 is altijd Microsoft 365 (sleutel 'm365'). Die stap is pas af als de app bij de klant zelf ziet dat het klopt (`m365_stand`, alleen
  lezen): nieuw = account, aanmelden aan, licentie en postvak; uit dienst = geblokkeerd, licenties weg, gedeeld postvak, naam met _Archief_.
  Na user.create / offboard controleert de app vanzelf (`volg`). Klopt het niet, dan kan het alleen met een reden, die op het ticket komt.
- Een ticket dat volgens het onderwerp hierover gaat (`verwacht`) kan niet worden afgerond zonder procedure of een reden waarom het niet hoeft.
- Uit dienst: de extensie wordt NIET opgezegd maar hernoemd naar VRIJ, de webgebruiker gaat weg. De extensie komt op de lijst met vrije
  extensies; eind van de maand loopt de directie die na en zegt op wat te veel is.
- Nieuw: eerst een vrije extensie hergebruiken; alleen als er geen is een nieuw abonnement bestellen in het telefonieportaal.
- De app stuurt het portaal niet aan (geen API): hij leidt de medewerker stap voor stap, onthoudt per ticket wie wat heeft gedaan, mailt de
  e-simgegevens, legt een bestelling vast op het contract en laat het ticket pas afronden als alle stappen klaar zijn.
- Gedeeld 'telefonie-werkwijze': {runs: [...], vrij: [...], product}. De confirmatiecode van de e-sim wordt nergens bewaard of gelogd.
"""
from __future__ import annotations

import base64
import calendar
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from datetime import date, datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
SLEUTEL = 'telefonie-werkwijze'
KLANTEN = {'8badfb14dc04ca12c35b02195af90ed60e0e52804c97499ebb1bc553482e1a6b'}
VRIJ = 'VRIJ Niet opgezegd'
PORTAAL = 'https://kubus.justdata.nl'
MAX_PDF = 2_500_000
ARCHIEF = '_Archief_'
WACHT = (0, 15, 30, 45, 60, 90, 120, 180)   # s tussen twee controles: Microsoft doet er soms minuten over
TITEL = (('uit', re.compile(r'uit ?dienst|off-?boarding|laatste werkdag', re.I)),
         ('nieuw', re.compile(r'nieuwe? (medewerker|collega|werknemer|gebruiker)|\bin ?dienst\b|on-?boarding|eerste werkdag', re.I)))
_lock = threading.Lock()
_VOLGT: set = set()   # procedures waarvan de app Microsoft 365 nu controleert


def _schoon(naam: str) -> str:
    """Naam zonder de archieftekst die er bij uit dienst voor komt te staan."""
    return re.sub(r'\s+', ' ', re.sub(r'^\s*_?archief_?\s*', '', str(naam or ''), flags=re.I)).strip()


def _lijkt_op(a: str, b: str) -> bool:
    """Zelfde voornaam of achternaam: genoeg om te zien dat het niet om iemand anders gaat."""
    w = lambda x: {y for y in re.findall(r'\w+', _schoon(x).lower()) if len(y) > 2 and y not in ('van', 'den', 'der', 'het')}  # noqa: E731
    return bool(w(a) & w(b))


def soort_van_titel(titel: str) -> str:
    return next((s for s, p in TITEL if p.search(str(titel or ''))), '')


def geldt(naam: str) -> bool:
    """Hoort deze klant bij de vaste werkwijze? (op het eerste woord van de naam, dus ook '<klant> B.V.')"""
    w = re.split(r'[^a-z0-9]+', str(naam or '').strip().lower())
    return bool(w and w[0]) and hashlib.sha256(w[0].encode()).hexdigest() in KLANTEN


def _lees(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        if vers:   # voor een wijziging: nooit met een lege stand de procedures van iedereen overschrijven
            raise ApiFout('De lopende procedures zijn niet te lezen. Er is niets gewijzigd; meld dit bij de beheerder van de app.') from None
        d = {}
    d.setdefault('runs', [])
    d.setdefault('vrij', [])
    d.setdefault('verwacht', {})
    return d


def _schrijf(d: dict) -> None:
    grens = datetime.now().timestamp() - 400 * 86400
    d['runs'] = [r for r in d['runs'] if r['status'] == 'open' or r.get('ts', 0) > grens]
    d['vrij'] = [v for v in d['vrij'] if v['status'] == 'vrij' or v.get('ts', 0) > grens]
    d['verwacht'] = {k: v for k, v in d.get('verwacht', {}).items() if v.get('ts', 0) > grens}
    GEDEELD.schrijf_raw(SLEUTEL, json.dumps(d, separators=(',', ':')))


# ---------------------------------------------------------------- Het abonnement
def abonnement(company_id, company: str, d: dict | None = None) -> dict | None:
    """Welk abonnement bestellen: vastgezet door de directie, anders wat de klant het meest heeft (laatst ingelezen factuur en contract)."""
    from . import h_ipone as IP
    try:
        cat = {x['key']: x for x in IP.catalogus()}
        vast = (d or _lees()).get('product')
        if vast and vast in cat:
            return {'key': vast, 'name': cat[vast]['name'], 'why': 'Vastgezet door de directie', 'sure': True}
        v = IP.voorstel(company_id, company)
        s = (v.get('suggest') or {}).get('mobiel')
        if not s:
            return None
        if not s.get('count'):
            return {'key': s['key'], 'name': cat[s['key']]['name'], 'why': 'Meest gekozen bij onze klanten; van deze klant is nog geen factuur ingelezen', 'sure': False}
        try:
            op = json.loads(GEDEELD.lees_raw('ipone-klanten', 600) or '{}').get('at') or ''
        except ValueError:
            op = ''
        return {'key': s['key'], 'name': cat[s['key']]['name'], 'sure': True,
                'why': 'Het meest gebruikte abonnement bij deze klant' + (f' (factuur ingelezen op {op})' if op else '')}
    except Exception as e:  # noqa: BLE001 - zonder voorstel kiest de directie
        log.info('Telefonie-werkwijze, abonnement: %s', str(e)[:160])
        return None


# ---------------------------------------------------------------- De stappen
def _m365_stap(r: dict) -> dict:
    naam = r['naam'] or 'de medewerker'
    if r['soort'] == 'uit':
        return {'key': 'm365', 'deel': 'm365', 'titel': f'Zet {naam} uit dienst in Microsoft 365',
                'uitleg': ['Klik op de knop hieronder. De app opent het juiste scherm, met de medewerker en de vaste keuzes voor deze klant al ingevuld.',
                           'Controleer daar de medewerker en klik op Uit dienst melden.', 'Daarna controleert de app het resultaat en gaat telefonie open.'],
                'let_op': 'Sla deze stap niet over: zonder blokkering kan de medewerker nog bij e-mail en bestanden.'}
    return {'key': 'm365', 'deel': 'm365', 'titel': f'Maak {naam} aan in Microsoft 365',
            'uitleg': ['Klik op de knop hieronder. De app vraagt eerst of er een licentie vrij is en opent dan het scherm Nieuwe gebruiker, al ingevuld.',
                       'Kies daar de licentie en de groepen, en klik op Gebruiker aanmaken.',
                       'Daarna controleert de app of het e-mailadres werkt en gaat telefonie open. De webgebruiker voor telefonie heeft dat e-mailadres nodig.']}


def stappen(r: dict, abo: dict | None) -> list[dict]:
    """Microsoft 365 en daarna telefonie. Procedures die al klaar waren voordat Microsoft 365 erbij hoorde, houden hun oude stappen."""
    if (r.get('variant') or 'tel') != 'tel':
        from .h_svproc import stappen as sv
        return sv(r)
    tel = [{**s, 'deel': 'tel'} for s in _tel_stappen(r, abo)]
    return tel if r.get('status') != 'open' and 'm365' not in (r.get('klaar') or {}) else [_m365_stap(r), *tel]


def _tel_stappen(r: dict, abo: dict | None) -> list[dict]:
    """De stappen van deze medewerker, in volgorde. waar = het pad in het portaal; kopieer = teksten om over te nemen; velden = invullen
    voordat de stap af kan; keuze = eerst een vraag beantwoorden."""
    naam = r['naam'] or 'de medewerker'
    v = r.get('velden') or {}
    ext = v.get('ext') or ''
    if r['soort'] == 'uit':
        return [
            {'key': 'hernoemen', 'titel': f'Hernoem de extensie van {naam}', 'waar': ['Extensies'],
             'uitleg': [f'Zoek de extensie op de naam {naam} en open hem.', 'Noteer hieronder het extensienummer en het mobiele nummer.',
                        'Vervang de naam door de tekst hieronder en sla op.'],
             'kopieer': [{'label': 'Nieuwe naam van de extensie', 'tekst': VRIJ}], 'velden': ['ext', 'nummer'],
             'let_op': 'Zeg het abonnement niet op en verwijder de extensie niet: een nieuwe medewerker kan hem morgen al nodig hebben.'},
            {'key': 'webgebruiker', 'titel': f'Verwijder de webgebruiker van {naam}', 'waar': ['Gebruikers'],
             'uitleg': [f'Zoek {naam}' + (f" ({r['email']})" if r.get('email') else '') + ' op en verwijder deze gebruiker.',
                        'Alleen de webgebruiker gaat weg; de extensie blijft bestaan.']},
            {'key': 'controle', 'titel': 'Controleer het resultaat', 'waar': ['Extensies'],
             'uitleg': [f"Extensie {ext or ''} heet nu precies '{VRIJ}'.".replace('  ', ' '), f'{naam} staat niet meer bij Gebruikers.', 'Er is niets opgezegd: dat doet de directie eind van de maand.']},
        ]
    uit = [{'key': 'zoek', 'titel': 'Kijk eerst of er een extensie vrij is', 'waar': ['Extensies'], 'keuze': 'bron',
            'uitleg': [f"Zoek bij Extensies op 'VRIJ'. Een vrije extensie heet '{VRIJ}'.", 'Vul het nummer in als je er een vindt. Zijn er meer vrij, neem dan de eerste.'],
            'kopieer': [{'label': 'Zoektekst', 'tekst': 'VRIJ'}]}]
    web = {'key': 'webgebruiker', 'titel': f'Maak een webgebruiker aan voor {naam}', 'velden': ['email'],
           'kopieer': [{'label': 'Naam', 'tekst': naam}, {'label': 'E-mailadres', 'tekst': r.get('email') or ''}]}
    esim_mail = {'key': 'versturen', 'titel': 'Verstuur de e-sim: PDF met QR-code en confirmatiecode', 'waar': ['Mobiel', 'e-sim van dit nummer'], 'actie': 'mail',
                 'uitleg': ['Download de PDF met de QR-code van de e-sim.', 'Kopieer de confirmatiecode.', 'Verstuur ze samen: zonder de confirmatiecode werkt de QR-code niet.']}
    reach = {'key': 'reach', 'titel': 'Kopieer het Reach-profiel van een collega', 'waar': ['Reach-profiel'], 'velden': ['voorbeeld'],
             'uitleg': [f'Kies een collega met hetzelfde werk als {naam}.', f'Kopieer het Reach-profiel van die collega naar {naam}.']}
    if r.get('bron') == 'vrij':
        uit += [
            {'key': 'hernoemen', 'titel': f'Hernoem extensie {ext} naar {naam}', 'waar': ['Extensies', f'extensie {ext}'],
             'uitleg': [f"Open extensie {ext} en vervang '{VRIJ}' door de naam van de nieuwe medewerker."], 'kopieer': [{'label': 'Nieuwe naam van de extensie', 'tekst': naam}]},
            {**web, 'waar': ['Gebruikers', 'Nieuwe gebruiker'],
             'uitleg': [f'Maak de gebruiker aan en koppel hem aan extensie {ext}.', 'Gebruik het nieuwe e-mailadres van de medewerker.', 'Zet het vinkje aan om een welkomstmail te sturen.']},
            reach,
            {'key': 'esim', 'titel': 'Is de e-sim nog bekend?', 'waar': ['Mobiel', 'Vervang e-sim', 'KPN'], 'keuze': 'esim',
             'uitleg': ['Bekend = je hebt de PDF met QR-code en de confirmatiecode van dit nummer nog.',
                        'Niet bekend of twijfel? Geef een nieuwe uit: Mobiel, zoek het nummer, kies Vervang e-sim en selecteer KPN.']},
            esim_mail]
    elif r.get('bron') == 'nieuw':
        an = (abo or {}).get('name') or ''
        uit += [
            {'key': 'bestellen', 'titel': 'Start de bestelling', 'waar': ['Bestellen (bovenaan)', 'Mobiel', 'Portfolio: Vast mobiel'],
             'uitleg': ['Klik bovenaan op Bestellen en kies Mobiel.', 'Kies als portfolio Vast mobiel.',
                        f'Kies het abonnement {an}.' if an else 'Vraag de directie welk abonnement het moet zijn; dat staat nog niet vast.'],
             'kopieer': [{'label': 'Abonnement', 'tekst': an}] if an else [], 'abonnement': True},
            {'key': 'extensie', 'titel': f'Maak in de bestelling een extensie aan voor {naam}', 'waar': ['Bestellen', 'Extensie'], 'velden': ['ext'],
             'uitleg': ['Maak een nieuwe extensie aan op naam van de medewerker.'], 'kopieer': [{'label': 'Naam van de extensie', 'tekst': naam}]},
            {'key': 'nummer', 'titel': 'Koppel een mobiel nummer', 'waar': ['Bestellen', 'Mobiel nummer'], 'velden': ['nummer'],
             'uitleg': ['Kies een mobiel nummer en koppel het aan de extensie.']},
            {**web, 'waar': ['Bestellen', 'Webgebruiker'],
             'uitleg': ['Maak in dezelfde bestelling meteen de webgebruiker aan.', 'Gebruik het nieuwe e-mailadres van de medewerker.', 'Zet het vinkje aan om een welkomstmail te sturen.']},
            {'key': 'afronden', 'titel': 'Rond de bestelling af', 'waar': ['Bestellen', 'Bevestigen'], 'actie': 'contract',
             'uitleg': ['Controleer abonnement, naam, nummer en e-mailadres en plaats de bestelling.',
                        'Klik daarna hieronder op Besteld: de app zet het abonnement op het contract en bij de maandwijzigingen voor Exact.']},
            reach, esim_mail]
    return uit


def _beeld(r: dict, abo: dict | None) -> dict:
    """Werkwijze voor de interface: stappen met wie/wanneer, en welke stap nu aan de beurt is."""
    st = stappen(r, abo)
    for s in st:
        s['klaar'] = (r.get('klaar') or {}).get(s['key'])
    nu = next((s['key'] for s in st if not s['klaar']), None)
    from .h_svproc import server_beeld, stand_fasen, stand_server, van
    naast, nu = (stand_server(r, st, nu) if nu == 'server' else ('', nu))   # de server werkt zelf: intussen mag de volgende stap
    vast = r['soort'] == 'uit' or bool(r.get('bron')) or van(r) != 'tel'
    m, sv, t = r.get('m365') or {}, r.get('server') or {}, datetime.now().timestamp()
    return {**r, 'variant': van(r), 'fasen': stand_fasen(r, st, naast, nu), 'server': server_beeld(sv, t) if sv else None, 'm365': {**m, 'bezig': (m.get('bezig') or 0) > datetime.now().timestamp() - 300} if m else None,
            'stappen': st, 'nu': nu, 'naast': naast, 'compleet': vast, 'gedaan': sum(1 for s in st if s['klaar'])}


def _run(d: dict, rid: str, ticket_id=None) -> dict:
    r = next((x for x in d['runs'] if x['id'] == rid and (ticket_id in (None, '') or x['ticketId'] == int(ticket_id))), None)
    if not r:
        raise ApiFout('Deze procedure bestaat niet meer. Open het ticket opnieuw.')
    if r['status'] != 'open':
        raise ApiFout('Deze procedure is al afgerond.')
    return r


def _ik(c: Ctx) -> str:
    from . import h_autotask as A
    try:
        return A._ik(A._at())['name']
    except Exception:  # noqa: BLE001 - zonder medewerker telt het e-mailadres van de login
        return str((c.staat.auth.account or {}).get('username') or '')


def _nu() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M')


def _zelfde(a: str, b: str) -> bool:
    n = lambda s: re.sub(r'\D', '', str(s or ''))  # noqa: E731
    return bool(n(a)) and n(a) == n(b)


# ---------------------------------------------------------------- Openen en starten
@api('tel.proc.info')
def info(c: Ctx, b: dict) -> dict:
    """{companyId, company, ticketId?, title?, kort?}: geldt de procedure, wat loopt er op dit ticket, welke extensies zijn volgens de app vrij."""
    from .h_svproc import fasen, synct, variant, wat
    v_ = variant(b.get('company'))
    if b.get('kort'):
        return {'active': bool(v_), 'variant': v_}
    tid = int(b['ticketId']) if b.get('ticketId') else None
    soort = soort_van_titel(b.get('title')) if tid else ''
    if not v_ and not tid:
        return {'active': False}
    _zet_auth(c)
    if not v_:   # gewone klant: de korte procedure aanbieden als het ticket erover gaat, nooit verplicht
        d = _lees(bool(b.get('fresh')))
        runs = [_beeld(r, None) for r in d['runs'] if r['ticketId'] == tid and r['status'] != 'gestopt']
        if not soort and not runs:
            return {'active': False}
        return {'active': True, 'variant': 'm365', 'vast': False, 'wat': wat('m365'), 'expects': soort, 'skipped': (d['verwacht'].get(str(tid)) or {}).get('niet') or '', 'runs': runs, 'pool': [],
                'fasen': {s: fasen('m365', s) for s in ('nieuw', 'uit')}}
    d = _lees(bool(b.get('fresh')))
    abo = abonnement(b.get('companyId'), str(b.get('company') or ''), d) if v_ == 'tel' else None
    sync = v_ == 'server' and synct(b.get('companyId'))
    v = d['verwacht'].get(str(tid)) if tid else None
    if soort and not v and not any(r['ticketId'] == tid for r in d['runs']):   # onthouden: dit ticket kan niet af zonder procedure
        try:
            with _lock:
                d2 = _lees(True)
                d2['verwacht'].setdefault(str(tid), {'ts': datetime.now().timestamp(), 'soort': soort})
                _schrijf(d2)
        except Exception as e:  # noqa: BLE001 - het ticket moet altijd opengaan
            log.info('Procedure verwacht op ticket: %s', str(e)[:160])
    return {'active': True, 'variant': v_, 'vast': True, 'wat': wat(v_), 'fasen': {s: fasen(v_, s, sync) for s in ('nieuw', 'uit')}, 'expects': '' if (v or {}).get('niet') else soort or (v or {}).get('soort', ''), 'skipped': (v or {}).get('niet') or '', 'portal': PORTAAL, 'free': VRIJ, 'product': abo, 'canSet': is_directie(c.staat),
            'runs': [_beeld(r, abo) for r in d['runs'] if tid and r['ticketId'] == tid and r['status'] != 'gestopt'],
            'pool': [v for v in d['vrij'] if v['status'] == 'vrij']}


def begin(soort: str, ticket_id, nummer: str, company_id, company: str, naam: str, email: str = '', by: str = '', run_id: str = '', kort: bool = False) -> dict | None:
    """Werkwijze klaarzetten op het ticket. Loopt er al een voor dezelfde medewerker, dan die (alleen leeg e-mailadres aanvullen)."""
    naam, email = _schoon(naam)[:100], str(email or '').strip()[:120]
    from .h_svproc import synct, variant
    v_ = variant(company) or ('m365' if kort else '')
    if not ticket_id or not (v_ or run_id):
        return None
    with _lock:
        d = _lees(True)
        def zelfde(r):   # ook als Microsoft 365 de naam net anders schrijft (tussenvoegsel): zelfde adres, of zelfde voor- en achternaam
            a, z = r['naam'].lower().split(), naam.lower().split()
            return (email and r.get('email', '').lower() == email.lower()) or (a and z and a[0] == z[0] and a[-1] == z[-1])
        al = next((r for r in d['runs'] if run_id and r['id'] == run_id and r['soort'] == soort and r['status'] == 'open' and _lijkt_op(r['naam'], naam)), None)
        al = al or next((r for r in d['runs'] if r['ticketId'] == int(ticket_id) and r['soort'] == soort and r['status'] != 'gestopt' and zelfde(r)), None)
        if al:
            if email and al['status'] == 'open' and email != al.get('email') and (not al.get('email') or 'm365' not in al['klaar']):
                al['email'] = email
                _schrijf(d)
            return al
        if not v_:
            return None
        r = {'id': uuid.uuid4().hex[:10], 'variant': v_, 'sync': v_ == 'server' and synct(company_id), 'ts': datetime.now().timestamp(), 'at': _nu(), 'by': by, 'soort': soort, 'ticketId': int(ticket_id), 'ticketNumber': nummer or '',
             'companyId': company_id, 'company': str(company or '')[:100], 'naam': naam, 'email': email, 'bron': '', 'esim': '', 'velden': {}, 'klaar': {}, 'status': 'open'}
        d['runs'].append(r)
        _schrijf(d)
    log.info('Procedure (%s) gestart op ticket %s', soort, nummer or ticket_id)
    return r


@api('tel.proc.start')
def start(c: Ctx, b: dict) -> dict:
    """{soort: nieuw|uit, ticketId, ticketNumber, companyId, company, naam, email}"""
    _zet_auth(c)
    from .h_svproc import variant, wat
    v_ = variant(b.get('company'))
    if not v_ and not b.get('kort'):
        raise ApiFout('Voor deze klant geldt geen vaste procedure.')
    if b.get('soort') not in ('nieuw', 'uit'):
        raise ApiFout('Kies nieuwe medewerker of uit dienst.')
    if len(str(b.get('naam') or '').strip()) < 3:
        raise ApiFout('Vul de voor- en achternaam van de medewerker in.')
    if not b.get('ticketId'):
        raise ApiFout('Open dit vanuit een ticket, zodat alle stappen worden vastgelegd.')
    if b.get('email') and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', str(b['email']).strip()):
        raise ApiFout('Dit e-mailadres klopt niet.')
    r = begin(b['soort'], b['ticketId'], str(b.get('ticketNumber') or ''), b.get('companyId'), b['company'], b['naam'], b.get('email') or '', _ik(c), kort=bool(b.get('kort')))
    c.L(f"Procedure {'nieuwe medewerker' if r['soort'] == 'nieuw' else 'uit dienst'} gestart voor {r['naam']}: {wat(r.get('variant') or 'tel')}.")
    return {'run': _beeld(r, abonnement(r['companyId'], r['company']))}


# ---------------------------------------------------------------- Stap 1: Microsoft 365 controleren bij de klant
def _postvak(cx, upn: str) -> dict | None:
    try:
        return cx.x.een('Get-Mailbox', Identity=upn) or None
    except ApiFout as e:
        if e.status == 404 or re.search(r"couldn.?t be found|could not be found|ObjectNotFound|niet (worden )?gevonden", str(e), re.I):
            return None
        raise


def m365_stand(staat, r: dict, email: str = '') -> dict:
    """Wat staat er nu echt in Microsoft 365? {ok, punten: [{ok, tekst}], email}. Alleen lezen."""
    from .h_omgevingen import tenant_van
    from .h_winupdates import _open
    email = (email or r.get('email') or '').strip()
    k = tenant_van(staat, r['companyId'], r['company'], email)
    if not k:
        raise ApiFout('Deze klant is niet gevonden in Microsoft 365 beheer. Wacht tot het klantenoverzicht is geladen en probeer het opnieuw.')
    cx = _open(staat, k['id'], k.get('name') or r['company'])
    q = lambda s: s.replace("'", "''")  # noqa: E731
    waar = (f"userPrincipalName eq '{q(email)}' or mail eq '{q(email)}'" if email else f"displayName eq '{q(r['naam'])}' or displayName eq '{q(ARCHIEF + ' ' + r['naam'])}'")
    l = cx.g.all(f'/users?$filter={waar}&$select=id,displayName,userPrincipalName,mail,accountEnabled,assignedLicenses')
    if len(l) != 1:
        return {'ok': False, 'email': '', 'punten': [{'ok': False, 'tekst': (f"Er {'zijn meerdere accounts' if l else 'is geen account'} gevonden met {'het adres ' + email if email else 'de naam ' + r['naam']}."
                                                                             + (' Vul het e-mailadres in.' if not email else ''))}]}
    u = l[0]
    upn, pv = u['userPrincipalName'], _postvak(cx, u['userPrincipalName'])
    p = [{'ok': True, 'tekst': f'Account gevonden: {upn}'}]
    if not _lijkt_op(u.get('displayName') or '', r['naam']):
        p = [{'ok': False, 'tekst': f"Het adres {upn} is van {u.get('displayName')}, niet van {r['naam']}."}]
    lic = bool(u.get('assignedLicenses'))

    def punt(goed: bool, wel: str, niet: str) -> None:
        p.append({'ok': bool(goed), 'tekst': wel if goed else niet})
    if r['soort'] == 'uit':
        punt(not u.get('accountEnabled'), 'Aanmelden is geblokkeerd', 'Aanmelden is nog niet geblokkeerd')
        eigen = (r.get('variant') or 'tel') == 'tel'   # gedeeld postvak en _Archief_ zijn afspraken met die klant
        if eigen:
            punt(pv and pv.get('RecipientTypeDetails') == 'SharedMailbox', 'Het postvak is een gedeeld postvak', 'Het postvak is nog geen gedeeld postvak' if pv else 'Er is geen postvak gevonden')
        punt(not lic, 'De licenties zijn verwijderd', 'Er staan nog licenties op het account')
        if eigen:
            punt(str(u.get('displayName') or '').lower().startswith(ARCHIEF.lower()), f'{ARCHIEF} staat voor de naam', f'{ARCHIEF} staat nog niet voor de naam')
    else:
        punt(u.get('accountEnabled'), 'De medewerker kan aanmelden', 'Aanmelden staat uit')
        punt(lic, 'Er is een licentie toegewezen', 'Er is nog geen licentie toegewezen')
        punt(pv, 'Het postvak en e-mailadres werken', 'Het postvak bestaat nog niet. Na het toewijzen van de licentie duurt dat meestal enkele minuten')
    return {'ok': all(x['ok'] for x in p), 'punten': p, 'email': str((pv or {}).get('PrimarySmtpAddress') or u.get('mail') or upn)}


def _m365_bewaar(rid: str, **w) -> None:
    with _lock:
        d = _lees(True)
        r = next((x for x in d['runs'] if x['id'] == rid and x['status'] == 'open' and 'm365' not in x['klaar']), None)
        if r:
            r['m365'] = {**(r.get('m365') or {}), **w}
            _schrijf(d)


def _controleer(c: Ctx, staat, r: dict, email: str = '', bezig: float = 0) -> dict | None:
    """Een keer controleren en vastleggen. Alles goed = stap 1 af (geeft het antwoord van de stap), anders None."""
    try:
        x = m365_stand(staat, r, email)
    except Exception as e:  # noqa: BLE001 - de medewerker ziet waarom het niet kon
        log.info('Procedure, Microsoft 365 controleren: %s', str(e)[:200])
        _m365_bewaar(r['id'], punten=[], fout=f'De app kon het niet controleren: {str(e)[:200]}', at=_nu(), bezig=bezig)
        return None
    if not x['ok']:
        _m365_bewaar(r['id'], punten=x['punten'], fout='', at=_nu(), bezig=bezig)
        return None
    return _rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'm365'}, {'email': x['email'], 'm365': {'punten': x['punten'], 'fout': '', 'at': _nu(), 'bezig': 0}})


def volg(c: Ctx, staat, rid: str, email: str = '') -> None:
    """Na aanmaken of uit dienst melden in de app: controleren tot het klopt (hooguit ongeveer 9 minuten). Draait op de achtergrond."""
    with _lock:
        if rid in _VOLGT:
            return
        _VOLGT.add(rid)
    try:
        _volg(c, staat, rid, email)
    finally:
        _VOLGT.discard(rid)


def volg_als(c: Ctx, staat, rid: str, naam: str, email: str) -> None:
    """Als volg, maar alleen als de procedure echt over deze medewerker gaat ('Nog een gebruiker' kan een ander zijn)."""
    r = next((x for x in _lees(True)['runs'] if x['id'] == rid), None)
    if r and _lijkt_op(r['naam'], naam):
        volg(c, staat, rid, email)


def _volg(c: Ctx, staat, rid: str, email: str) -> None:
    for n, s in enumerate(WACHT):
        if not n:
            _m365_bewaar(rid, bezig=datetime.now().timestamp())
        time.sleep(s)
        r = next((x for x in _lees(True)['runs'] if x['id'] == rid), None)
        if not r or r['status'] != 'open' or 'm365' in r['klaar']:
            return
        try:
            if _controleer(c, staat, r, email, bezig=0 if n == len(WACHT) - 1 else datetime.now().timestamp()):
                return
        except ApiFout as e:   # een collega was net eerder
            log.info('Procedure, stap Microsoft 365: %s', str(e)[:160])
            return


@api('tel.proc.m365')
def m365(c: Ctx, b: dict) -> dict:
    """{id, ticketId, email?, reden?}: stap 1 laten controleren. reden = doorgaan terwijl de controle niet klopt (komt op het ticket)."""
    _zet_auth(c)
    email, reden = str(b.get('email') or '').strip(), re.sub(r'\s+', ' ', str(b.get('reden') or '')).strip()
    if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        raise ApiFout('Dit e-mailadres klopt niet.')
    r = _run(_lees(True), b['id'], b.get('ticketId'))
    if 'm365' in r['klaar']:
        raise ApiFout('Microsoft 365 is al gedaan. Het overzicht is bijgewerkt.')
    if reden:
        if not r.get('m365'):
            raise ApiFout('Laat de app eerst controleren wat er in Microsoft 365 staat.')
        if len(reden) < 10:
            raise ApiFout('Schrijf in een paar woorden waarom je toch doorgaat.')
        if r['soort'] == 'nieuw' and not (email or r.get('email')):
            raise ApiFout('Vul het nieuwe e-mailadres in: dat is nodig voor de volgende stap.')
        return _rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'm365'},
                             {'email': email or r.get('email') or '', 'm365': {**r['m365'], 'reden': reden[:300], 'bezig': 0}})
    uit = _controleer(c, c.staat, r, email)
    if uit:
        return {**uit, 'ok': True}
    d = _lees(True)
    return {'ok': False, 'run': _beeld(_run(d, b['id']), abonnement(r['companyId'], r['company'], d))}


@api('tel.proc.niet')
def niet(c: Ctx, b: dict) -> dict:
    """{ticketId, reden}: dit ticket gaat niet over in of uit dienst; afronden kan dan zonder procedure."""
    _zet_auth(c)
    reden = re.sub(r'\s+', ' ', str(b.get('reden') or '')).strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom de procedure hier niet nodig is.')
    with _lock:
        d = _lees(True)
        d['verwacht'][str(int(b['ticketId']))] = {'ts': datetime.now().timestamp(), 'soort': '', 'niet': reden[:200], 'by': _ik(c)}
        _schrijf(d)
    c.L(f'Procedure in dienst / uit dienst is niet nodig: {reden}')
    return {'ok': True}


# ---------------------------------------------------------------- Een stap afronden
def _velden(r: dict, s: dict, b: dict) -> None:
    """Verplichte velden van de stap controleren en in de werkwijze zetten."""
    w = b.get('velden') or {}
    v = r.setdefault('velden', {})
    for k in s.get('velden') or []:
        x = re.sub(r'\s+', ' ', str(w.get(k) or '')).strip()[:120]
        if k == 'ext' and not re.fullmatch(r'\d{2,6}', x):
            raise ApiFout('Vul het extensienummer in (alleen cijfers, bijvoorbeeld 214).')
        if k == 'nummer' and not 9 <= len(re.sub(r'\D', '', x)) <= 15:
            raise ApiFout('Vul het mobiele nummer in, bijvoorbeeld 06 12345678.')
        if k == 'voorbeeld' and len(x) < 3:
            raise ApiFout('Vul in van welke collega je het Reach-profiel hebt gekopieerd.')
        if k == 'email':
            if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', x):
                raise ApiFout('Vul het nieuwe e-mailadres van de medewerker in.')
            r['email'] = x
            continue
        v[k] = x


def _pool(d: dict, r: dict, key: str, terug: bool, by: str) -> None:
    """De lijst met vrije extensies volgt het hernoemen: uit dienst = erbij, nieuwe medewerker op een vrije extensie = eraf."""
    if key != 'hernoemen':
        return
    if r['soort'] == 'uit':
        if terug:
            d['vrij'] = [v for v in d['vrij'] if not (v.get('run') == r['id'] and v['status'] == 'vrij')]
            return
        d['vrij'] = [v for v in d['vrij'] if not (v['status'] == 'vrij' and _zelfde(v['ext'], r['velden']['ext']))]
        d['vrij'].append({'id': uuid.uuid4().hex[:10], 'run': r['id'], 'ts': datetime.now().timestamp(), 'since': date.today().isoformat(), 'ext': r['velden']['ext'],
                          'nummer': r['velden']['nummer'], 'van': r['naam'], 'ticketId': r['ticketId'], 'ticketNumber': r['ticketNumber'], 'companyId': r['companyId'],
                          'company': r['company'], 'by': by, 'status': 'vrij'})
        return
    for v in d['vrij']:
        if terug and v.get('voorRun') == r['id'] and v['status'] == 'gebruikt':
            v.update(status='vrij', voor='', voorRun='')
        elif not terug and v['status'] == 'vrij' and _zelfde(v['ext'], r['velden'].get('ext')):
            v.update(status='gebruikt', voor=r['naam'], voorRun=r['id'], ts=datetime.now().timestamp(), op=date.today().isoformat())


def _klaar(c: Ctx, r: dict, st: list[dict]) -> None:
    """Alles gedaan: samenvatting als interne notitie op het ticket en de stap op de afvinklijst afvinken. Mag het afronden nooit laten mislukken."""
    from . import h_autotask as A
    v = r['velden']
    m = r.get('m365') or {}
    ms = [f"Microsoft 365, niet volledig volgens de controle. Reden: {m['reden']}"] if m.get('reden') else ['Microsoft 365 gecontroleerd: ' + '; '.join(x['tekst'] for x in m.get('punten') or []) + '.'] if m.get('punten') else []
    from .h_svproc import samenvatting, van
    regels = [f"Medewerker: {r['naam']}" + (f" ({r['email']})" if r.get('email') else '')]
    if van(r) != 'tel':
        regels += [*ms, *samenvatting(r)]
    else:
        regels += [f"Extensie: {v.get('ext', '')}", f"Mobiel nummer: {v.get('nummer', '')}", *ms]
    if van(r) != 'tel':
        pass
    elif r['soort'] == 'uit':
        regels.append(f"De extensie heet nu '{VRIJ}' en is NIET opgezegd; de directie loopt de vrije extensies eind van de maand na.")
    else:
        regels.append('Bestaande vrije extensie hergebruikt, niets besteld.' if r['bron'] == 'vrij' else 'Nieuw abonnement besteld' + (f": {r['abonnement']}." if r.get('abonnement') else '.'))
        regels.append(f"Reach-profiel gekopieerd van: {v.get('voorbeeld', '')}")
        if r.get('verstuurd'):
            regels.append(f"E-sim verstuurd: {r['verstuurd']}")
    regels += ['', 'Stappen:'] + [f"[x] {s['titel']} ({r['klaar'][s['key']]['by']}, {r['klaar'][s['key']]['at']})" for s in st]
    try:
        A._notitie(A._at(), r['ticketId'], f"Procedure {'nieuwe medewerker' if r['soort'] == 'nieuw' else 'uit dienst'} uitgevoerd: {r['naam']}"[:250], '\n'.join(regels), A._instellingen())
    except Exception as e:  # noqa: BLE001
        log.info('Telefonie-werkwijze, notitie: %s', str(e)[:160])
    try:
        from .h_afvinklijst import vink_sleutel
        vink_sleutel(c, r['ticketId'], 'telefonie')
    except Exception as e:  # noqa: BLE001
        log.info('Telefonie-werkwijze, afvinklijst: %s', str(e)[:160])


def _rond_stap_af(c: Ctx, b: dict, extra: dict | None = None) -> dict:
    ik = _ik(c)
    with _lock:
        d = _lees(True)
        r = _run(d, b['id'], b.get('ticketId'))
        abo = abonnement(r['companyId'], r['company'], d) if (r.get('variant') or 'tel') == 'tel' else None
        beeld = _beeld(r, abo)
        if b.get('stap') not in (beeld['nu'], beeld['naast'] or beeld['nu']):
            raise ApiFout('Deze stap is al gedaan of nog niet aan de beurt (misschien door een collega). Het overzicht is bijgewerkt.')
        s = next(x for x in beeld['stappen'] if x['key'] == b['stap'])
        if s.get('keuze') == 'bron':
            if b.get('keuze') not in ('vrij', 'nieuw'):
                raise ApiFout('Kies of er een extensie vrij is.')
            r['bron'] = b['keuze']
            if r['bron'] == 'vrij':
                _velden(r, {'velden': ['ext', 'nummer']}, b)
        elif s.get('keuze') == 'esim':
            if b.get('keuze') not in ('bekend', 'vervangen'):
                raise ApiFout('Kies of de e-sim nog bekend is.')
            r['esim'] = b['keuze']
        _velden(r, s, b)
        r.update(extra or {})
        r['klaar'][s['key']] = {'by': ik, 'at': _nu()}
        _pool(d, r, s['key'], False, ik)
        na = _beeld(r, abo)
        if na['compleet'] and na['nu'] is None:
            r['status'], r['doneAt'] = 'klaar', _nu()
            na = _beeld(r, abo)
        _schrijf(d)
    from .h_svproc import wat
    c.L(f"{ {'m365': 'Microsoft 365', 'tel': 'Telefonie'}.get(s['deel'], 'Procedure')} {r['naam']}: {s['titel']}.")
    if r['status'] == 'klaar':
        _klaar(c, r, na['stappen'])
        c.L(f"{wat(r.get('variant') or 'tel')} voor {r['naam']}: helemaal geregeld.")
    return {'run': na}


@api('tel.proc.stap')
def stap(c: Ctx, b: dict) -> dict:
    """{id, ticketId, stap, velden?, keuze?, anders?}: stap afronden. Verzenden en bestellen hebben een eigen actie; 'anders' = zelf verstuurd."""
    _zet_auth(c)
    extra = None
    if b.get('stap') == 'versturen':
        hoe = str(b.get('anders') or '').strip()
        if len(hoe) < 5:
            raise ApiFout('Verstuur de e-sim via de app, of vul in hoe en aan wie je hem hebt gegeven.')
        extra = {'verstuurd': hoe[:200]}
    from .h_svproc import EIGEN_KNOP
    if b.get('stap') in EIGEN_KNOP:
        raise ApiFout(f"Gebruik de knoppen bij deze stap ({EIGEN_KNOP[b['stap']]}).")
    if b.get('stap') == 'm365':
        raise ApiFout('Laat de app controleren of Microsoft 365 klopt; dan gaat de volgende stap open.')
    if b.get('stap') == 'afronden':
        raise ApiFout("Gebruik de knop 'Besteld', dan komt het abonnement ook op het contract.")
    return _rond_stap_af(c, b, extra)


@api('tel.proc.terug')
def terug(c: Ctx, b: dict) -> dict:
    """{id, ticketId, stap}: terug naar deze stap (vergissing); deze en alle latere stappen staan weer open."""
    _zet_auth(c)
    with _lock:
        d = _lees(True)
        r = _run(d, b['id'], b.get('ticketId'))
        abo = abonnement(r['companyId'], r['company'], d)
        st = stappen(r, abo)
        n = next((i for i, s in enumerate(st) if s['key'] == b.get('stap')), None)
        if n is None:
            raise ApiFout('Deze stap bestaat niet.')
        if st[n]['key'] == 'm365':
            raise ApiFout('Microsoft 365 is al gecontroleerd. Klopt er iets niet, pas het dan aan in Microsoft 365 beheer.')
        if any(s['key'] == 'afronden' and r['klaar'].get('afronden') for s in st[n:]):
            raise ApiFout('De bestelling is al geplaatst en staat op het contract. Teruggaan tot voor de bestelling kan niet meer; overleg met de directie als het niet klopt.')
        for s in st[n:]:
            if r['klaar'].pop(s['key'], None):
                _pool(d, r, s['key'], True, '')
        for s in st[n:]:   # v2.135: uitkomst van de stappen bij serverklanten
            r.pop(s['key'], None) if s['key'] in ('server', 'thuis', 'vpn', 'gegevens') else None
        if st[n]['key'] == 'zoek':
            r['bron'], r['esim'], r['velden'] = '', '', {}
        _schrijf(d)
    c.L(f"Procedure {r['naam']}: terug naar '{st[n]['titel']}'.")
    return {'run': _beeld(r, abo)}


@api('tel.proc.stoppen')
def stoppen(c: Ctx, b: dict) -> dict:
    """{id, ticketId, reden}: werkwijze stoppen (bijv. medewerker komt toch niet). De reden komt op het ticket."""
    from . import h_autotask as A
    _zet_auth(c)
    reden = str(b.get('reden') or '').strip()
    if len(reden) < 5:
        raise ApiFout('Schrijf kort waarom de procedure niet verder hoeft.')
    with _lock:
        d = _lees(True)
        r = _run(d, b['id'], b.get('ticketId'))
        r.update(status='gestopt', doneAt=_nu(), reden=reden[:300])
        _schrijf(d)
    gedaan = [s['titel'] for s in stappen(r, None) if r['klaar'].get(s['key'])]
    try:
        A._notitie(A._at(), r['ticketId'], f"Procedure gestopt: {r['naam']}"[:250], f"Reden: {reden}\n" + ('Al gedaan: ' + '; '.join(gedaan) if gedaan else 'Er was nog niets gedaan.'), A._instellingen())
    except Exception as e:  # noqa: BLE001
        log.info('Telefonie-werkwijze, notitie: %s', str(e)[:160])
    c.L(f"Procedure voor {r['naam']} gestopt: {reden}")
    return {'ok': True}


@api('tel.proc.mail')
def mail(c: Ctx, b: dict) -> dict:
    """{id, ticketId, aan, code, pdf: {name, data}}: PDF met QR-code en confirmatiecode mailen, als medewerker; antwoorden gaan naar het servicedeskpostvak."""
    from .h_mail import afzender, instellingen, opmaak, verstuur
    _zet_auth(c)
    aan = [a.strip() for a in re.split(r'[;,]', str(b.get('aan') or '')) if a.strip()]
    if not aan or any(not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', a) for a in aan):
        raise ApiFout('Vul een geldig e-mailadres in.')
    code = str(b.get('code') or '').strip()
    if len(code) < 4:
        raise ApiFout('Vul de confirmatiecode in: zonder die code werkt de QR-code niet.')
    pdf = b.get('pdf') or {}
    try:
        ruw = base64.b64decode(str(pdf.get('data') or ''), validate=True)
    except ValueError:
        ruw = b''
    if not ruw.startswith(b'%PDF'):
        raise ApiFout('Kies de PDF met de QR-code die je hebt gedownload.')
    if len(ruw) > MAX_PDF:
        raise ApiFout('Deze PDF is te groot om te mailen.')
    d = _lees(True)
    r = _run(d, b['id'], b.get('ticketId'))
    if _beeld(r, None)['nu'] != 'versturen':
        raise ApiFout('De e-sim versturen is nog niet aan de beurt, of is al gedaan.')
    inst = instellingen()
    verstuur(afzender(c.staat), aan, (f"{r['ticketNumber']} - " if r['ticketNumber'] else '') + f"E-sim voor {r['naam']}",
             opmaak(f"E-sim voor {r['naam']}", 'In de bijlage zit de PDF met de QR-code. Scan de code met de telefoon van de medewerker en vul daarna de confirmatiecode in.',
                    [('Medewerker', r['naam']), ('Mobiel nummer', r['velden'].get('nummer', '')), ('Confirmatiecode', code)],
                    'De QR-code kan meestal maar een keer worden gebruikt. Scan hem daarom pas op de telefoon die de medewerker gaat gebruiken.'),
             antwoord=inst.get('klantCc') or '', bijlagen=[{'name': 'e-sim.pdf', 'type': 'application/pdf', 'data': base64.b64encode(ruw).decode()}])
    c.L(f"E-sim (PDF met QR-code en confirmatiecode) voor {r['naam']} gemaild aan {', '.join(aan)}.")
    return _rond_stap_af(c, {**b, 'stap': 'versturen'}, {'verstuurd': 'gemaild aan ' + ', '.join(aan)})


@api('tel.proc.besteld')
def besteld(c: Ctx, b: dict) -> dict:
    """{id, ticketId}: bestelling geplaatst: abonnement +1 op het contract (prijs 0) en bij de maandwijzigingen voor Exact, dan de stap af."""
    from . import h_autotask as A
    from .h_licenties import afronden_vastleggen
    _zet_auth(c)
    with _lock:   # eerst reserveren: twee keer klikken of een collega tegelijk mag nooit twee keer op het contract komen
        d = _lees(True)
        r = _run(d, b['id'], b.get('ticketId'))
        abo = abonnement(r['companyId'], r['company'], d)
        if _beeld(r, abo)['nu'] != 'afronden':
            raise ApiFout('De bestelling afronden is nog niet aan de beurt, of is al gedaan.')
        if not abo:
            raise ApiFout('Het abonnement staat nog niet vast. Laat de directie het kiezen (Servicedesk > Licenties > Vrije extensies).')
        if r.get('contractBezig') and datetime.now().timestamp() - r['contractBezig'] < 180:
            raise ApiFout('De bestelling wordt al vastgelegd. Wacht even en open het ticket opnieuw.')
        r['contractBezig'] = datetime.now().timestamp()
        _schrijf(d)
    regels = r.get('contract')
    try:
        if not regels:
            regels = afronden_vastleggen(c, A._at(), r['ticketId'], [{'soort': 'telefonie', 'iponeKey': abo['key'], 'product': abo['name'], 'qty': 1,
                                                                      'forWho': f"{r['naam']} ({r['velden'].get('nummer', '')})"}])
    except Exception:
        with _lock:
            d = _lees(True)
            _run(d, b['id']).pop('contractBezig', None)
            _schrijf(d)
        raise
    c.L('Vastgelegd: ' + '; '.join(regels or []) + '.')
    return {**_rond_stap_af(c, {**b, 'stap': 'afronden'}, {'contract': regels, 'abonnement': abo['name'], 'contractBezig': 0}), 'contract': regels}


# ---------------------------------------------------------------- Ticket afronden
def open_op_ticket(ticket_id, vers: bool = False) -> list[str]:
    try:
        return [r['naam'] for r in _lees(vers)['runs'] if r['status'] == 'open' and str(r['ticketId']) == str(ticket_id)]
    except Exception:  # noqa: BLE001 - een onbereikbare lijst houdt het afronden niet tegen
        return []


def _vergeten(ticket_id, vers: bool = False) -> str:
    """Ticket over in of uit dienst waarop de procedure nooit is gestart: 'nieuw' / 'uit', anders leeg."""
    try:
        d = _lees(vers)
    except Exception:  # noqa: BLE001
        return ''
    v = d['verwacht'].get(str(ticket_id)) or {}
    return v.get('soort', '') if not v.get('niet') and not any(str(r['ticketId']) == str(ticket_id) for r in d['runs']) else ''


def eis_klaar(ticket_id, behalve=()) -> None:
    """Een ticket met een lopende procedure, een waarop die nog moet beginnen, of een met open stappen op de afvinklijst, kan nog niet
    worden afgerond. behalve = stappen van de afvinklijst die tijdens het afronden zelf gebeuren ('contract', 'klant')."""
    procedure_klaar(ticket_id)
    from .h_afsluiten import lijst_eis
    lijst_eis(ticket_id, behalve)


def procedure_klaar(ticket_id) -> None:
    namen = open_op_ticket(ticket_id) and open_op_ticket(ticket_id, True)   # vers nakijken: een collega kan hem net hebben afgerond
    if namen:
        raise ApiFout(f"De procedure voor {' en '.join(namen)} is nog niet klaar. Open het ticket en doorloop bovenaan de laatste stappen, "
                      'of stop de procedure daar met een reden.')
    if _vergeten(ticket_id) and _vergeten(ticket_id, True):
        raise ApiFout('Dit ticket gaat over een medewerker in of uit dienst. Open het ticket en start bovenaan de procedure, '
                      'of geef daar aan waarom die niet nodig is.')


def eis_klaar_status(at, ticket_id, status) -> None:
    """Zelfde controle als de status met de hand op afgerond wordt gezet."""
    if status in (None, ''):
        return
    from . import h_autotask as A
    if str(status) in {str(x) for x in A.eindstatussen(at).values() if x is not None}:
        eis_klaar(ticket_id)


# ---------------------------------------------------------------- Overzicht vrije extensies (eind van de maand)
def maandeinde(vandaag: date | None = None) -> bool:
    """De laatste vijf dagen van de maand: vrije extensies nalopen."""
    v = vandaag or date.today()
    return calendar.monthrange(v.year, v.month)[1] - v.day < 5


@api('tel.proc.overzicht')
def overzicht(c: Ctx, b: dict) -> dict:
    """Vrije extensies, lopende werkwijzen en wat er deze maand is vrijgekomen, hergebruikt en opgezegd."""
    _zet_auth(c)
    d = _lees(bool(b.get('fresh')))
    mnd = date.today().isoformat()[:7]
    d['runs'] = [r for r in d['runs'] if (r.get('variant') or 'tel') == 'tel']   # dit overzicht gaat over telefonie
    laatste = max(d['runs'] + d['vrij'], key=lambda x: x.get('ts', 0), default=None)
    if not laatste:   # nog geen ticket met deze werkwijze: de klant uit de Autotask-koppeling
        from . import h_autotask as A
        laatste = next(({'companyId': k.get('companyId'), 'company': k['name']} for k in A._klanten().values() if geldt(k.get('name'))), None)
    abo = abonnement(laatste['companyId'], laatste['company'], d) if laatste else None
    vrij = sorted((v for v in d['vrij'] if v['status'] == 'vrij'), key=lambda v: v['since'])
    return {'free': vrij, 'used': [v for v in d['vrij'] if v['status'] == 'gebruikt' and str(v.get('op', '')).startswith(mnd)],
            'cancelled': [v for v in d['vrij'] if v['status'] == 'opgezegd' and str(v.get('op', '')).startswith(mnd)],
            'freed': sum(1 for v in d['vrij'] if v['since'].startswith(mnd)),
            'running': [{k: x[k] for k in ('id', 'soort', 'naam', 'ticketId', 'ticketNumber', 'by', 'at', 'gedaan')} | {'totaal': len(x['stappen']) if x['compleet'] else None}
                        for x in (_beeld(r, None) for r in d['runs'] if r['status'] == 'open')],
            'product': abo, 'fixed': d.get('product') or '', 'canManage': is_directie(c.staat), 'monthEnd': maandeinde(), 'portal': PORTAAL, 'name': VRIJ,
            'companyId': laatste['companyId'] if laatste else None, 'company': laatste['company'] if laatste else ''}


@api('tel.proc.vrij.nieuw')
def vrij_nieuw(c: Ctx, b: dict) -> dict:
    """{ext, nummer, companyId, company}: extensie die in het portaal al vrij staat maar nog niet in de app."""
    _zet_auth(c)
    if not geldt(b.get('company')):
        raise ApiFout('Kies de klant waarvoor deze werkwijze geldt.')
    r = {'velden': {}}
    _velden(r, {'velden': ['ext', 'nummer']}, {'velden': b})
    with _lock:
        d = _lees(True)
        if any(v['status'] == 'vrij' and _zelfde(v['ext'], r['velden']['ext']) for v in d['vrij']):
            raise ApiFout('Deze extensie staat al op de lijst.')
        d['vrij'].append({'id': uuid.uuid4().hex[:10], 'run': '', 'ts': datetime.now().timestamp(), 'since': date.today().isoformat(), **r['velden'], 'van': '', 'ticketId': None,
                          'ticketNumber': '', 'companyId': b.get('companyId'), 'company': str(b['company'])[:100], 'by': _ik(c), 'status': 'vrij'})
        _schrijf(d)
    c.L(f"Extensie {r['velden']['ext']} toegevoegd aan de vrije extensies.")
    return {'ok': True}


@api('tel.proc.vrij.weg')
def vrij_weg(c: Ctx, b: dict) -> dict:
    """{id}: staat ten onrechte op de lijst (in het portaal niet meer vrij)."""
    _zet_auth(c)
    with _lock:
        d = _lees(True)
        over = [v for v in d['vrij'] if not (v['id'] == b.get('id') and v['status'] == 'vrij')]
        if len(over) == len(d['vrij']):
            raise ApiFout('Deze extensie staat niet meer op de lijst met vrije extensies. Vernieuw het overzicht.')
        d['vrij'] = over
        _schrijf(d)
    c.L('Extensie van de lijst met vrije extensies gehaald.')
    return {'ok': True}


@api('tel.proc.opgezegd')
def opgezegd(c: Ctx, b: dict) -> dict:
    """Directie {ids, iponeKey?}: in het portaal opgezegd. Met iponeKey gaat het abonnement ook -N van het contract (en naar de maandwijzigingen)."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Opzeggen doet de directie.')
    ids, ik = set(b.get('ids') or []), _ik(c)
    with _lock:
        d = _lees(True)
        x = [v for v in d['vrij'] if v['id'] in ids and v['status'] == 'vrij']
        if not x:
            raise ApiFout('Deze extensies zijn niet meer vrij. Vernieuw het overzicht.')
        for v in x:
            v.update(status='opgezegd', op=date.today().isoformat(), opBy=ik, ts=datetime.now().timestamp())
        _schrijf(d)
    c.L(f"{len(x)} vrije extensie(s) opgezegd: {', '.join(v['ext'] for v in x)}.")
    fout = ''
    if b.get('iponeKey'):
        try:
            from .h_abonnementen import op_standaard
            from .h_ipone import dienst_voor
            from .h_wijzigingen import ticket_context
            at = A._at()
            for cid in {v['companyId'] for v in x}:
                van = [v for v in x if v['companyId'] == cid]
                with ticket_context(ticketId=None, ticketNumber='', forWho=', '.join(f"ext. {v['ext']}" for v in van)[:150], by=ik, source='telefonie', kind='telefonie'):
                    c.L('Contract bijgewerkt: ' + str(op_standaard(at, int(cid), 'service', dienst_voor(at, str(b['iponeKey'])), -len(van), 0, van[0]['company'])))
        except Exception as e:  # noqa: BLE001 - de opzegging zelf staat al vast
            fout = f'De opzegging is vastgelegd, maar het contract is niet aangepast: {str(e)[:200]}'
            log.info('Telefonie-werkwijze, contract bij opzeggen: %s', e)
    return {'ok': len(x), 'error': fout}


@api('tel.proc.abonnement')
def zet_abonnement(c: Ctx, b: dict) -> dict:
    """Directie {iponeKey | ''}: vast abonnement voor nieuwe bestellingen; leeg = automatisch het meest gebruikte."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Het vaste abonnement kiest de directie.')
    from .h_ipone import product
    key = str(b.get('iponeKey') or '')
    naam = product(key)['name'] if key else ''
    with _lock:
        d = _lees(True)
        d['product'] = key or None
        _schrijf(d)
    c.L(f'Abonnement voor nieuwe medewerkers: {naam}.' if naam else 'Abonnement voor nieuwe medewerkers: automatisch het meest gebruikte.')
    return {'ok': True}


def melding(c: Ctx) -> list[dict]:
    """Bel: eind van de maand herinnert de directie eraan de vrije extensies na te lopen."""
    if not maandeinde() or not is_directie(c.staat):
        return []
    n = [v for v in _lees()['vrij'] if v['status'] == 'vrij']
    if not n:
        return []
    return [{'id': f'tel-vrij-{date.today():%Y-%m}', 'kind': 'licentie', 'title': f"{len(n)} vrije extensie{'s' if len(n) != 1 else ''} bij {n[-1]['company']}: nalopen",
             'text': 'Eind van de maand: zeg op wat te veel is (Servicedesk > Licenties > Vrije extensies).', 'at': '', 'go': 'licenties', 'urgent': True}]
