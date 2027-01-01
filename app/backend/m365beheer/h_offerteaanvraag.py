"""Offerteaanvragen (v2.118): een medewerker vraagt vanuit een ticket, project of projecttaak een offerte aan bij sales.

Rond proces, overal zichtbaar met duidelijke actiepunten:
  aangevraagd     medewerker (iedereen met Justdata-login), sales krijgt een bel + e-mail
  in_behandeling  sales heeft hem opgepakt en stelt de offerte samen (regels zoals in Sales: producten, licenties (Pax8),
                  abonnementen, telefonie (IPOne), arbeid L1/L2, eenmalige kosten) en kiest arbeid: vaste prijs of nacalculatie
                  en stuurt hem daarna meteen naar de klant (v2.140: geen interne goedkeuring meer, dat kostte alleen tijd)
  verstuurd       wacht op akkoord van de klant
  in_uitvoering   akkoord: alles volgt de facturatiebepalingen
                  - producten (P) naar de bestellijst met het ticket/project als bestemming en de offerteprijs
                  - licenties (M), abonnementen (A/D), telefonie (T) en pakketten (B/V/E) worden licentieaanvragen voor de directie
                    (die verwerkt ze op het contract en registreert de abonnementswijziging voor Exact, zoals elke aankoop)
                  - arbeid vaste prijs + eenmalige kosten: Fixed Price-contract met mijlpaal (uren worden dan niet nog eens gefactureerd)
                  - arbeid nacalculatie: ticket/project op het Time & Materials-contract van de klant (uren via Facturatie)
  afgerond / afgewezen (klant) / ingetrokken
Oude standen 'ter_goedkeuring' en 'goedgekeurd' (voor v2.140) leest `_stand` als 'in_behandeling'.
Gedeeld in GEDEELD 'offerte-aanvragen'. Het ticket of de projecttaak blijft de werkplek; bij een ticket kan er een project van worden gemaakt.
NIET getest met een echte Autotask: PATCH contractID op Tickets/Projects, Opportunity-velden, ProjectNotes.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_sales, is_verkoper

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
SLEUTEL = 'offerte-aanvragen'

STATUS = {
    'aangevraagd': 'Aangevraagd, wacht op sales',
    'in_behandeling': 'Sales maakt de offerte',
    'verstuurd': 'Bij de klant, wacht op akkoord',
    'in_uitvoering': 'Akkoord klant, wordt in gang gezet',
    'afgerond': 'Akkoord klant, afgerond (werk loopt in ticket/project)',
    'afgewezen': 'Klant heeft afgezien',
    'ingetrokken': 'Ingetrokken',
}
OPEN = ('aangevraagd', 'in_behandeling', 'verstuurd', 'in_uitvoering')
STAP = ['aangevraagd', 'in_behandeling', 'verstuurd', 'in_uitvoering', 'afgerond']
SOORT = {'P': 'product', 'M': 'licentie', 'A': 'abonnement', 'D': 'abonnement', 'T': 'telefonie', 'B': 'pakket', 'V': 'pakket', 'E': 'pakket',
         'L': 'arbeid', 'S': 'eenmalig', 'X': 'eenmalig'}
ONDERWERPEN = {'product': 'Producten / hardware', 'licentie': 'Licenties', 'abonnement': 'Abonnementen', 'telefonie': 'Telefonie',
               'pakket': 'Beheerpakket', 'arbeid': 'Arbeid', 'anders': 'Iets anders'}


# ---------------------------------------------------------------- opslag
def contact_naam(v) -> str:
    """v2.126.10: alleen de naam van de contactpersoon. Het ticket gaf soms het hele contact mee ({'name': ..., 'email': ...}),
    dat kwam letterlijk op de offerte ('T.a.v. {'name': ...}')."""
    if isinstance(v, dict):
        return str(v.get('name') or v.get('naam') or '').strip()[:120]
    t = str(v or '').strip()
    if t.startswith('{') and 'name' in t:
        import ast
        try:
            d = ast.literal_eval(t)
            if isinstance(d, dict):
                return str(d.get('name') or '').strip()[:120]
        except (ValueError, SyntaxError):
            import re
            m = re.search(r"['\"]name['\"]\s*:\s*['\"]([^'\"]*)", t)
            return m.group(1).strip()[:120] if m else ''
    return t[:120]


class _Lijst(list):
    """De aanvragen met de versie waarin ze gelezen zijn: `_bewaar` ziet daaraan of een collega tussendoor schreef."""
    tag = ''
    basis: dict = {}


def _plat(o) -> str:
    return json.dumps(o, separators=(',', ':'), sort_keys=True)


def _stand(vers: bool = False) -> list:
    w = GEDEELD.lees_raw(SLEUTEL, 0 if vers else 20)
    lijst = _Lijst()
    try:
        ruw = json.loads(w) if w else []
    except ValueError:
        if vers:   # nooit verder schrijven op een onleesbare lijst: dan waren alle aanvragen weg
            raise ApiFout('De offerteaanvragen zijn nu niet te lezen; er is niets gewijzigd. Probeer het opnieuw.') from None
        return lijst
    lijst.extend(x for x in ruw if isinstance(x, dict)) if isinstance(ruw, list) else None
    for o in lijst:   # v2.140: de interne goedkeuring is vervallen, die offertes mogen meteen naar de klant
        if o.get('status') in ('ter_goedkeuring', 'goedgekeurd'):
            o['status'] = 'in_behandeling'
    for o in lijst:   # oude offertes met het hele contact als naam
        if o.get('contactName') and not isinstance(o['contactName'], str) or str(o.get('contactName') or '').startswith('{'):
            o['contactName'] = contact_naam(o['contactName'])
    if vers:
        versie = (getattr(GEDEELD, 'versie', None) or {}).get(SLEUTEL)
        lijst.tag = versie[1] if versie and versie[0] == w else ''
        lijst.basis = {x.get('id'): _plat(x) for x in lijst}
    return lijst


def _bewaar(lijst: list) -> None:
    """Schrijven met versie. Was een collega net eerder, dan alleen onze eigen wijzigingen op zijn stand zetten; wijzigde hij dezelfde
    aanvraag, dan een melding (zo wordt een akkoord nooit door twee mensen tegelijk uitgevoerd)."""
    from .h_backup import Botsing
    grens = (datetime.now() - timedelta(days=400)).strftime('%Y-%m-%d')
    for poging in range(6):
        w = json.dumps([x for x in lijst if x.get('status') in OPEN or str(x.get('at') or '') >= grens], separators=(',', ':'))
        tag = getattr(lijst, 'tag', '')
        if not tag:
            GEDEELD.schrijf_raw(SLEUTEL, w)
            return
        try:
            GEDEELD.schrijf_als(SLEUTEL, w, tag)
            return
        except Botsing:
            time.sleep(0.3 * (poging + 1))
        nu = _stand(True)
        for x in lijst:
            oud = lijst.basis.get(x.get('id'))
            if oud == _plat(x):
                continue
            if oud is None:   # nieuwe aanvraag: nummer kan intussen vergeven zijn
                if any(y.get('nr') == x.get('nr') for y in nu):
                    x['nr'] = _volgend_nummer(nu)
                nu.append(x)
            elif nu.basis.get(x.get('id')) != oud:
                raise ApiFout('Een collega werkte deze offerte net ook bij. Ververs het venster en kijk eerst wat er is veranderd.')
            else:
                nu[next(i for i, y in enumerate(nu) if y.get('id') == x['id'])] = x
        lijst = nu
    raise ApiFout('Een collega wijzigde de offertes tegelijk. Probeer het opnieuw.')


def _zoek(lijst: list, oid) -> dict:
    o = next((x for x in lijst if x.get('id') == str(oid)), None)
    if not o:
        raise ApiFout('Deze offerteaanvraag bestaat niet meer.')
    return o


def _nu() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M')


def _mail(c: Ctx) -> str:
    from .h_mail import afzender
    return afzender(c.staat)


def _ik(c: Ctx) -> dict:
    from . import h_autotask as A
    try:
        ik = A._ik(A._at())
        return {'name': ik.get('name') or _mail(c), 'id': ik.get('id'), 'mail': _mail(c)}
    except ApiFout:
        return {'name': _mail(c), 'id': None, 'mail': _mail(c)}


def _historie(o: dict, ik: dict, status: str, tekst: str = '') -> None:
    o.setdefault('history', []).append({'at': _nu(), 'by': ik['name'], 'status': status, 'note': tekst[:600]})
    o['status'] = status
    o['statusAt'] = _nu()


def _eis_sales(c: Ctx) -> None:
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales maakt en verstuurt offertes.')


def soort_regel(r: dict) -> str:
    return SOORT.get(str(r.get('code') or '').strip()[:1].upper(), 'eenmalig' if r.get('periode') == 'eenmalig' else 'abonnement')


def _getal(v) -> float:
    try:
        return float(str(v or 0).replace(',', '.'))
    except ValueError:
        return 0.0   # een foute regel mag de lijst met alle offertes niet laten stoppen


def totalen(o: dict) -> dict:
    """Eenmalig, per maand en per jaar; arbeid apart (vaste prijs of schatting bij nacalculatie)."""
    q = o.get('quote') or {}
    t = {'eenmalig': 0.0, 'maand': 0.0, 'jaar': 0.0, 'arbeid': 0.0, 'producten': 0.0, 'vast': 0.0}
    for r in q.get('regels') or []:
        if not str(r.get('naam') or '').strip():
            continue
        bedrag = _getal(r.get('prijs')) * _getal(r.get('aantal'))
        s = soort_regel(r)
        if s == 'arbeid':
            t['arbeid'] += bedrag
            if q.get('labour') == 'vast':
                t['eenmalig'] += bedrag
                t['vast'] += bedrag
            continue
        per = r.get('periode') if r.get('periode') in ('maand', 'jaar', 'eenmalig') else 'maand'
        t[per] += bedrag
        if s == 'product':
            t['producten'] += bedrag
        elif s == 'eenmalig':
            t['vast'] += bedrag
    return {k: round(v, 2) for k, v in t.items()}


def _volgend_nummer(lijst: list) -> str:
    jaar = datetime.now().strftime('%Y')
    n = max([int(str(x.get('nr') or '').split('-')[-1]) for x in lijst if str(x.get('nr') or '').startswith(f'OA{jaar}-')] or [0])
    return f'OA{jaar}-{n + 1:03d}'


# ---------------------------------------------------------------- actiepunten: wie moet nu wat doen
def actiepunt(o: dict) -> dict:
    s = o.get('status')
    if s == 'aangevraagd':
        return {'who': 'sales', 'text': 'Sales: aanvraag oppakken'}
    if s == 'in_behandeling':
        return {'who': 'sales', 'text': 'Sales: offerte naar de klant sturen (e-mail of Signify)' if (o.get('quote') or {}).get('regels') else 'Sales: offerte maken en naar de klant sturen'}
    if s == 'verstuurd':
        if o.get('signed'):
            return {'who': 'sales', 'text': f"Sales: getekend via Signify door {o['signed'].get('by') or 'de klant'}, akkoord uitvoeren"}
        if o.get('signRejected'):
            return {'who': 'sales', 'text': 'Sales: klant weigerde te tekenen, offerte aanpassen en opnieuw versturen (of afgewezen vastleggen)'}
        return {'who': 'sales', 'text': 'Sales: wacht op de klant; herinneren of akkoord vastleggen'}
    if s == 'in_uitvoering':
        if (o.get('execution') or {}).get('errors'):
            return {'who': 'sales', 'text': 'Sales: bij het in gang zetten ging iets mis, controleren en afronden'}
        return {'who': '', 'text': 'Akkoord klant: bestellingen, licenties en contract worden in gang gezet'}
    return {'who': '', 'text': ''}


def _mag_actie(c: Ctx, o: dict, mail: str) -> bool:
    p = actiepunt(o)['who']
    # v2.123.10: sales-stappen zijn altijd van de verkoper (niet van de rest van de directie)
    return (p == 'sales' and is_verkoper(c.staat)) or (p == 'aanvrager' and (o.get('byMail') == mail or is_sales(c.staat)))


def _vorm(c: Ctx, o: dict, mail: str) -> dict:
    return {**o, 'statusLabel': STATUS.get(o.get('status'), o.get('status')), 'totals': totalen(o), 'next': actiepunt(o),
            'myAction': _mag_actie(c, o, mail), 'mine': o.get('byMail') == mail, 'step': STAP.index(o['status']) if o.get('status') in STAP else -1}


# ---------------------------------------------------------------- meldingen (bel + e-mail)
def _sales_mail() -> str:
    from .h_mail import instellingen
    return instellingen().get('bestelTo') or ''


def _ticketlink(o: dict) -> str:
    if not o.get('ticketId'):
        return ''
    try:
        from . import h_autotask as A
        from .h_servicedesk import _link
        return _link(A._at(), o['ticketId'])
    except Exception:  # noqa: BLE001
        return ''


def _waar(o: dict) -> str:
    if o.get('ticketNumber'):
        return f"ticket {o['ticketNumber']}" + (f" ({o.get('ticketTitle')})" if o.get('ticketTitle') else '')
    if o.get('projectName') or o.get('projectId'):
        return f"project {o.get('projectName') or o.get('projectId')}" + (f", taak {o['taskTitle']}" if o.get('taskTitle') else '')
    return ''


def _mail_sturen(c: Ctx, aan: list[str], titel: str, inleiding: str, o: dict, extra: str = '') -> str:
    from . import h_mail as M
    aan = [a for a in aan if a]
    if not aan:
        return 'geen ontvanger ingesteld'
    t = totalen(o)
    regels = [('Aanvraag', f"{o.get('nr')} - {o.get('title')}"), ('Klant', o.get('company') or ''), ('Gekoppeld aan', _waar(o)),
              ('Aangevraagd door', o.get('by') or ''), ('Status', STATUS.get(o.get('status'), '')),
              ('Eenmalig', f"EUR {t['eenmalig']:.2f}" if t['eenmalig'] else ''), ('Per maand', f"EUR {t['maand']:.2f}" if t['maand'] else '')]
    link = _ticketlink(o)
    try:
        M.verstuur(M.afzender(c.staat), aan, f"{titel}: {o.get('nr')} {o.get('title') or ''}"[:200],
                   M.opmaak(titel, inleiding, regels, extra or o.get('need') or '', ('Ticket openen in Autotask', link) if link else None,
                            'Open Justdata beheer > Sales > Offerteaanvragen (of Servicedesk > Offertes) voor de volgende stap.'))
        return ''
    except Exception as e:  # noqa: BLE001 - de aanvraag zelf staat al vast
        log.info('Offerteaanvraag-mail niet verstuurd: %s', e)
        return str(e)[:200]


def _notitie(o: dict, titel: str, tekst: str) -> None:
    """Notitie op het ticket (of de projecttaak / het project), zodat de stand ook in Autotask te volgen is."""
    from . import h_autotask as A
    try:
        at = A._at()
        if o.get('ticketId'):
            A._notitie(at, int(o['ticketId']), titel[:250], tekst, A._instellingen())
        elif o.get('taskId'):
            A._notitie(at, int(o['taskId']), titel[:250], tekst, A._instellingen(), soort='taak')
        elif o.get('projectId'):
            at.req('POST', f"Projects/{int(o['projectId'])}/Notes", {'projectID': int(o['projectId']), 'title': titel[:250], 'description': tekst,
                                                                     'noteType': 1, 'publish': 1})
    except Exception as e:  # noqa: BLE001
        log.info('Notitie offerteaanvraag %s: %s', o.get('nr'), e)


def meldingen(c: Ctx) -> list[dict]:
    """Voor het meldingencentrum: wat op jou wacht en wat er met je eigen aanvragen gebeurde (laatste 3 dagen)."""
    mail = _mail(c)
    grens = (datetime.now() - timedelta(days=3)).strftime('%Y-%m-%d %H:%M')
    uit = []
    for o in _stand():
        if o.get('status') in OPEN and _mag_actie(c, o, mail) and actiepunt(o)['who'] != 'aanvrager':
            uit.append({'id': f"oa-{o['id']}-{o['status']}", 'kind': 'offerte', 'title': actiepunt(o)['text'],
                        'text': f"{o.get('nr')} {o.get('title')} · {o.get('company')}", 'at': str(o.get('statusAt') or '')[11:16], 'go': 'offertes',
                        'offerId': o['id'], 'urgent': False})
        elif o.get('byMail') == mail and str(o.get('statusAt') or '') >= grens and (o.get('history') or [{}])[-1].get('by') != o.get('by') \
                and o.get('status') != 'aangevraagd':
            uit.append({'id': f"oa-{o['id']}-{o['status']}", 'kind': 'offerte', 'title': f"Je offerteaanvraag: {STATUS.get(o['status'], '')}",
                        'text': f"{o.get('nr')} {o.get('title')} · {o.get('company')}", 'at': str(o.get('statusAt') or '')[11:16], 'go': 'offertes',
                        'offerId': o['id'], 'ticketId': o.get('ticketId') if o.get('status') in ('in_uitvoering', 'afgerond') else None})
    return uit


def voor_tickets() -> dict:
    """{ticketId: [{id, nr, status, label}]} voor chips in ticketlijsten en het ticketvenster."""
    uit: dict = {}
    for o in _stand():
        if o.get('ticketId') and o.get('status') in OPEN:
            uit.setdefault(int(o['ticketId']), []).append({'id': o['id'], 'nr': o.get('nr'), 'status': o['status'], 'label': STATUS.get(o['status'])})
    return uit


def voor_mijn_dag(c: Ctx) -> dict:
    mail = _mail(c)
    lijst = [x for x in _stand() if x.get('status') in OPEN]
    eigen = [_vorm(c, x, mail) for x in lijst if x.get('byMail') == mail]
    actie = [_vorm(c, x, mail) for x in lijst if _mag_actie(c, x, mail) and x.get('byMail') != mail]
    return {'mine': eigen, 'todo': actie}


# ---------------------------------------------------------------- API
def _klaar_zonder_fout(o: dict) -> bool:
    e = o.get('execution') or {}
    return o.get('status') == 'in_uitvoering' and e and not e.get('busy') and not e.get('errors')


def _oude_afronden() -> list[dict]:
    """Van voor v2.120.1: uitgevoerde offertes zonder fouten stonden op 'in uitvoering' en wachtten op de medewerker; die zijn klaar."""
    with _lock:
        lijst = _stand(True)
        for o in lijst:
            if _klaar_zonder_fout(o):
                _historie(o, {'name': 'Justdata beheer'}, 'afgerond', 'Offerte afgerond: alles in gang gezet; het werk loopt verder in het ticket/project')
        _bewaar(lijst)
    return lijst


@api('oa.lijst')
def oa_lijst(c: Ctx, b: dict) -> dict:
    """{ticketId? | projectId? | id?}: alle aanvragen (iedereen ziet alles: overzicht), met actiepunt en of jij aan zet bent."""
    _zet_auth(c)
    mail = _mail(c)
    lijst = _stand(bool(b.get('fresh')))
    if any(_klaar_zonder_fout(x) for x in lijst):
        lijst = _oude_afronden()
    if b.get('ticketId'):
        lijst = [x for x in lijst if str(x.get('ticketId') or '') == str(b['ticketId'])]
    if b.get('projectId'):
        lijst = [x for x in lijst if str(x.get('projectId') or '') == str(b['projectId'])]
    if b.get('id'):
        lijst = [x for x in lijst if x.get('id') == str(b['id'])]
    uit = [_vorm(c, x, mail) for x in lijst]
    uit.sort(key=lambda x: (0 if x['myAction'] else 1, 0 if x['status'] in OPEN else 1, -(STAP.index(x['status']) if x['status'] in STAP else 9), x.get('at') or ''), reverse=False)
    tel = {s: sum(1 for x in uit if x['status'] == s) for s in STATUS}
    return {'requests': uit, 'counts': tel, 'myActions': sum(1 for x in uit if x['myAction'] and x['status'] in OPEN),
            'canSales': is_sales(c.staat), 'me': mail, 'statuses': STATUS, 'subjects': ONDERWERPEN}


def vastleggen(c, o: dict, ik: dict, inleiding: str = '') -> str:
    """Aanvraag opslaan met een nummer, notitie op het ticket en mail aan sales. Geeft de mailfout terug ('' = verstuurd).
    Ook voor aanvragen die de app zelf doet (verouderde router); c hoeft dan alleen 'staat' te hebben."""
    wat = o['need']
    o.update(by=ik['name'], byMail=ik['mail'], byId=ik['id'])
    _historie(o, ik, 'aangevraagd', wat)
    with _lock:
        lijst = _stand(True)
        o['nr'] = _volgend_nummer(lijst)
        lijst.append(o)
        _bewaar(lijst)
    _notitie(o, f"Offerte aangevraagd bij sales: {o['nr']} {o['title']}", f"{ik['name']} vraagt een offerte aan bij sales.\n\nWat is nodig:\n{wat}"
             + (f"\n\nGewenst: {o['wanted']}" if o.get('wanted') else '') + '\n\nDe stand is te volgen in Justdata beheer (ticketvenster of Servicedesk > Offertes).')
    return mail_sales(c, o, inleiding or f"{ik['name']} vraagt een offerte aan voor {o.get('company') or 'een klant'}.")


def mail_sales(c, o: dict, inleiding: str) -> str:
    return _mail_sturen(c, [_sales_mail()], 'Nieuwe offerteaanvraag', inleiding, o)


@api('oa.nieuw')
def oa_nieuw(c: Ctx, b: dict) -> dict:
    """{ticketId? | projectId?+taskId?, companyId, companyName, title, need, subjects[], wanted?, contactId?, contactName?}."""
    from . import h_autotask as A
    _zet_auth(c)
    titel, wat = str(b.get('title') or '').strip(), str(b.get('need') or '').strip()
    if len(titel) < 3:
        raise ApiFout('Geef de aanvraag een korte titel (bijv. "Wifi kantoor 1e verdieping").')
    if len(wat) < 10:
        raise ApiFout('Beschrijf wat er nodig is (wat, hoeveel, waar, wanneer), zodat sales een goede offerte kan maken.')
    at = A._at()
    o: dict = {'id': uuid.uuid4().hex[:10], 'at': _nu(), 'title': titel[:150], 'need': wat[:4000],
               'subjects': [s for s in (b.get('subjects') or []) if s in ONDERWERPEN], 'wanted': str(b.get('wanted') or '')[:10],
               'contactId': int(b['contactId']) if b.get('contactId') else None, 'contactName': contact_naam(b.get('contactName'))}
    if b.get('ticketId'):
        t = (at.req('GET', f"Tickets/{int(b['ticketId'])}") or {}).get('item') or {}
        if not t:
            raise ApiFout('Ticket niet gevonden.')
        o.update(ticketId=t['id'], ticketNumber=t.get('ticketNumber') or '', ticketTitle=(t.get('title') or '')[:150], companyId=t.get('companyID'))
        if not o['contactId'] and t.get('contactID'):
            o['contactId'] = t['contactID']
    elif b.get('projectId'):
        from .h_bestelproces import project_info
        p = project_info(at, int(b['projectId']), b.get('taskId'))
        o.update(projectId=p['id'], projectName=p['name'], projectNumber=p.get('number') or '', taskId=p.get('taskId'), taskTitle=p.get('taskTitle') or '',
                 companyId=p.get('companyId'), company=p.get('company') or '')
    else:
        raise ApiFout('Een offerteaanvraag hoort altijd bij een ticket of een project(taak): maak eerst een ticket.')
    if o.get('companyId') is None and b.get('companyId') not in (None, ''):
        o['companyId'] = int(b['companyId'])
    if not o.get('company'):
        o['company'] = str(b.get('companyName') or '')[:120]
        if not o['company'] and o.get('companyId') is not None:
            try:
                o['company'] = ((at.req('GET', f"Companies/{int(o['companyId'])}") or {}).get('item') or {}).get('companyName') or ''
            except ApiFout:
                pass
    ik = _ik(c)
    fout = vastleggen(c, o, ik)
    c.L(f"Offerte aangevraagd bij sales: {o['nr']} {titel} ({o.get('company') or ''}).")
    return {'request': _vorm(c, o, ik['mail']), 'mailError': fout}


@api('oa.oppakken')
def oa_oppakken(c: Ctx, b: dict) -> dict:
    """Sales pakt de aanvraag op; optioneel meteen een verkoopkans in Autotask (zichtbaar in de pipeline)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_sales(c)
    ik = _ik(c)
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] != 'aangevraagd' and not (o['status'] == 'in_behandeling' and b.get('force')):
            raise ApiFout(f"Deze aanvraag staat al op '{STATUS.get(o['status'])}'.")
        o.update(salesBy=ik['name'], salesMail=ik['mail'], salesId=ik['id'])
        _historie(o, ik, 'in_behandeling', 'Opgepakt door sales')
        if isinstance(b.get('regels'), list) or str(b.get('intro') or '').strip():   # v2.139: al ingevuld voor het oppakken: meteen mee bewaren
            o['quote'] = _quote(o, b, ik)
        _bewaar(lijst)
    kans_fout = ''
    if b.get('opportunity', True) and not o.get('opportunityId') and o.get('companyId') is not None:
        try:
            o2 = _kans_maken(A._at(), o, ik)
            with _lock:
                lijst = _stand(True)
                x = _zoek(lijst, o['id'])
                x['opportunityId'] = o2
                _bewaar(lijst)
                o = x
        except ApiFout as e:
            kans_fout = str(e)[:200]
            log.info('Kans bij offerteaanvraag: %s', e)
    if (o.get('quote') or {}).get('regels'):
        _kans_bedrag(A._at(), o)
    _notitie(o, f"Offerteaanvraag {o['nr']} opgepakt door sales", f"{ik['name']} maakt de offerte.")
    _mail_sturen(c, [o.get('byMail')], 'Offerteaanvraag opgepakt', f"{ik['name']} (sales) maakt de offerte voor je aanvraag.", o)
    c.L(f"Offerteaanvraag {o['nr']} opgepakt.")
    return {'request': _vorm(c, o, ik['mail']), 'opportunityError': kans_fout}


def _kans_maken(at, o: dict, ik: dict) -> int:
    from .h_sales import _pl, statussen
    st = statussen(at)
    stages = _pl(at, 'stage')
    body = {'title': f"{o['nr']} {o['title']}"[:128], 'companyID': int(o['companyId']), 'amount': 0, 'cost': 0, 'probability': 50,
            'projectedCloseDate': (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%dT00:00:00Z'),
            'stage': next((p['value'] for p in stages if p.get('default')), stages[0]['value'] if stages else 1),
            'ownerResourceID': ik['id'], 'status': st['active'], 'useQuoteTotals': False, 'startDate': datetime.now().strftime('%Y-%m-%dT00:00:00Z'),
            'description': f"Offerteaanvraag {o['nr']} vanuit {_waar(o)} door {o.get('by')}.\n\n{o.get('need') or ''}"[:7900]}
    if o.get('contactId'):
        body['contactID'] = int(o['contactId'])
    try:
        r = at.req('POST', 'Opportunities', body)
    except ApiFout as e:
        if 'description' not in str(e).lower():
            raise
        body.pop('description')
        r = at.req('POST', 'Opportunities', body)
    kid = (r or {}).get('itemId')
    if not kid:
        raise ApiFout('Autotask gaf geen kansnummer terug.')
    return int(kid)


def _kans_bedrag(at, o: dict) -> None:
    if not o.get('opportunityId'):
        return
    t = totalen(o)
    try:
        at.req('PATCH', 'Opportunities', {'id': int(o['opportunityId']), 'amount': round(t['eenmalig'] + t['maand'] * 12 + t['jaar'], 2),
                                          'onetimeRevenue': t['eenmalig'] or None, 'monthlyRevenue': (t['maand'] + t['jaar'] / 12) or None})
    except ApiFout as e:
        log.info('Bedrag kans %s: %s', o.get('opportunityId'), e)


def _quote(o: dict, b: dict, ik: dict) -> dict:
    """De ingevulde offerte zoals hij bewaard wordt. rev: telt op bij elke keer opslaan (het scherm ziet zo of het de nieuwste stand heeft)."""
    regels = [dict(r) for r in (b.get('regels') or []) if isinstance(r, dict) and str(r.get('naam') or '').strip()]
    for r in regels:
        for k, wat in (('aantal', 'aantal'), ('prijs', 'prijs')):
            if isinstance(r.get(k), str) and r[k].strip():
                try:
                    r[k] = float(r[k].strip().replace(',', '.'))
                except ValueError:
                    raise ApiFout(f"Vul bij '{r['naam']}' een geldig getal in als {wat}.") from None
    return {'regels': [{k: r.get(k) for k in ('code', 'naam', 'omschrijving', 'aantal', 'prijs', 'periode', 'productId', 'serviceId', 'iponeKey',
                                              'aboKey', 'unit', 'kost', 'abo', 'bij', 'eerst', 'productNaam', 'productOms') if r.get(k) not in (None, '')} for r in regels][:200],
            'labour': b.get('labour') if b.get('labour') in ('vast', 'nacalculatie') else '', 'intro': str(b.get('intro') or '')[:3000],
            'validDays': int(_getal(b.get('validDays'))) or 30, 'tarieven': b.get('tarieven') if isinstance(b.get('tarieven'), dict) else {},
            'savedAt': _nu(), 'savedBy': ik['name'], 'rev': int((o.get('quote') or {}).get('rev') or 0) + 1}


@api('oa.opslaan')
def oa_opslaan(c: Ctx, b: dict) -> dict:
    """Sales: {id, regels[], labour: vast|nacalculatie, intro, validDays, tarieven}. Alleen zolang hij niet bij de klant ligt."""
    _zet_auth(c)
    _eis_sales(c)
    ik = _ik(c)
    regels = [r for r in (b.get('regels') or []) if isinstance(r, dict) and str(r.get('naam') or '').strip()]
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        loopt = any(x.get('status') in ('verstuurd', 'SHARED', 'DRAFT') for x in o.get('sends') or [])
        if o['status'] == 'verstuurd' and o.get('signed'):
            raise ApiFout('De klant heeft deze offerte al ondertekend: leg het akkoord vast (Akkoord uitvoeren) in plaats van hem te wijzigen.')
        if o['status'] == 'verstuurd' and loopt:
            raise ApiFout('De offerte ligt nog bij de klant. Trek de verzending eerst in (Verzendingen) en pas hem dan aan.')
        if o['status'] not in ('aangevraagd', 'in_behandeling', 'verstuurd') or o.get('execution'):
            raise ApiFout(f"De offerte staat op '{STATUS.get(o['status'])}' en kan niet meer worden gewijzigd.")
        if o['status'] == 'aangevraagd':
            o.update(salesBy=ik['name'], salesMail=ik['mail'], salesId=ik['id'])
            _historie(o, ik, 'in_behandeling', 'Opgepakt door sales')
        o.pop('rejected', None)
        if o['status'] == 'verstuurd':   # na weigering door de klant of een ingetrokken verzending: aanpassen en opnieuw versturen
            o.pop('signRejected', None)
            o.pop('signed', None)
            _historie(o, ik, 'in_behandeling', 'Offerte aangepast: opnieuw naar de klant sturen')
        o['quote'] = _quote(o, b, ik)
        _bewaar(lijst)
    try:
        from . import h_autotask as A
        _kans_bedrag(A._at(), o)
    except ApiFout:
        pass
    c.L(f"Offerte {o['nr']} opgeslagen ({len(regels)} regels).")
    return {'request': _vorm(c, o, ik['mail'])}


def _controleer(o: dict) -> None:
    q = o.get('quote') or {}
    regels = q.get('regels') or []
    if not regels:
        raise ApiFout('De offerte heeft nog geen regels.')
    if any(soort_regel(r) == 'arbeid' for r in regels) and q.get('labour') not in ('vast', 'nacalculatie'):
        raise ApiFout('Kies voor de arbeid: vaste prijs of nacalculatie.')
    nul = [r['naam'] for r in regels if soort_regel(r) != 'arbeid' and not _getal(r.get('prijs')) and soort_regel(r) != 'pakket']
    if nul:
        raise ApiFout(f"Vul de prijs in bij: {', '.join(nul[:5])}.")


@api('oa.pdf')
def oa_pdf(c: Ctx, b: dict) -> dict:
    """Offerte als PDF (Downloads) en openen. Zolang hij nog niet compleet is (regels, prijzen, keuze arbeid) staat er 'concept' op."""
    from .h_offerteaanvraag_pdf import maak_pdf
    from .h_rapport import _openen
    from pathlib import Path
    import re
    _zet_auth(c)
    _eis_sales(c)
    o = _zoek(_stand(), b.get('id'))
    concept = False
    if o['status'] not in ('verstuurd', 'in_uitvoering', 'afgerond'):
        try:
            _controleer(o)
        except ApiFout:
            concept = True
    data = maak_pdf(o, totalen(o), concept)
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    veilig = re.sub(r'[^\w\- ]+', '', str(o.get('company') or 'klant')).strip().replace(' ', '-') or 'klant'
    pad = map_ / f"Offerte-{o['nr']}-{veilig}{'-concept' if concept else ''}.pdf"
    try:
        pad.write_bytes(data)
    except PermissionError:   # vorige PDF staat nog open in de PDF-lezer
        pad = pad.with_name(f'{pad.stem}-{datetime.now():%H%M%S}.pdf')
        pad.write_bytes(data)
    _openen(pad)
    c.L(f"Offerte {o['nr']} als PDF opgeslagen: {pad.name}.")
    return {'path': str(pad), 'concept': concept}


@api('oa.verstuurd')
def oa_verstuurd(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_sales(c)
    ik = _ik(c)
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] != 'in_behandeling':
            raise ApiFout(f"De offerte staat op '{STATUS.get(o['status'])}'.")
        _controleer(o)
        o['sent'] = {'at': _nu(), 'by': ik['name'], 'to': str(b.get('to') or '')[:200], 'via': 'handmatig'}
        o.setdefault('sends', []).append({'id': uuid.uuid4().hex[:10], 'via': 'handmatig', 'to': {'name': o['sent']['to'], 'email': ''},
                                          'at': datetime.now().isoformat(timespec='seconds'), 'by': ik['name'], 'status': 'verstuurd', 'reminders': []})
        _historie(o, ik, 'verstuurd', f"Naar de klant gestuurd{(' (' + o['sent']['to'] + ')') if o['sent']['to'] else ''}")
        _bewaar(lijst)
    _notitie(o, f"Offerte {o['nr']} naar de klant", f"Offerte verstuurd door {ik['name']}; wacht op akkoord van de klant.")
    _mail_sturen(c, [o.get('byMail')], 'Offerte bij de klant', f"De offerte voor je aanvraag is naar {o.get('company')} gestuurd. Je hoort het zodra de klant akkoord is.", o)
    c.L(f"Offerte {o['nr']} naar de klant gestuurd.")
    return {'request': _vorm(c, o, ik['mail'])}


@api('oa.reactie')
def oa_reactie(c: Ctx, b: dict) -> dict:
    """Sales legt de reactie van de klant vast: {id, ok, note, by (naam klant)}. Akkoord = uitvoeren volgens de facturatiebepalingen."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis_sales(c)
    ik = _ik(c)
    ok = bool(b.get('ok'))
    at = A._at()   # eerst kijken of Autotask er is: anders staat het akkoord vast zonder dat er iets in gang is gezet
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] != 'verstuurd' and not (ok and o['status'] == 'in_behandeling' and b.get('direct')):
            raise ApiFout('Leg de reactie van de klant vast nadat de offerte is verstuurd.')
        if o.get('execution'):
            raise ApiFout('Deze offerte is al uitgevoerd.')
        o['customer'] = {'at': _nu(), 'by': ik['name'], 'ok': ok, 'note': str(b.get('note') or '')[:600], 'who': str(b.get('who') or '')[:120]}
        if ok:
            o['execution'] = {'at': _nu(), 'by': ik['name'], 'busy': True}
            for x in o.get('sends') or []:   # e-mail/handmatig: de verzending is beantwoord (Signify houdt zijn eigen stand)
                if x.get('status') == 'verstuurd' and not x.get('documentId'):
                    x['status'] = 'akkoord'
        _historie(o, ik, 'in_uitvoering' if ok else 'afgewezen', ('Akkoord klant' if ok else 'Klant heeft afgezien') + (f": {b.get('note')}" if b.get('note') else ''))
        _bewaar(lijst)
    if not ok:
        if o.get('opportunityId'):
            try:
                from .h_sales import statussen
                verloren = sorted(statussen(at)['lost'])
                if verloren:
                    at.req('PATCH', 'Opportunities', {'id': int(o['opportunityId']), 'status': verloren[0]})
            except ApiFout as e:
                log.info('Kans op verloren: %s', e)
        _notitie(o, f"Offerte {o['nr']}: klant heeft afgezien", str(b.get('note') or ''))
        _mail_sturen(c, [o.get('byMail')], 'Klant heeft afgezien', f"{o.get('company')} gaat niet verder met de offerte.", o, str(b.get('note') or ''))
        c.L(f"Offerte {o['nr']}: klant heeft afgezien.")
        return {'request': _vorm(c, o, ik['mail'])}
    try:
        uit = uitvoeren(c, at, o, ik)
    except Exception as e:  # noqa: BLE001 - audit C10: als fout in de uitvoering vastleggen, dan verschijnt de afrondknop
        log.exception('Offerte %s uitvoeren', o.get('nr'))
        uit = {'steps': [], 'errors': [f"Uitvoeren afgebroken: {str(e)[:200]}"], 'contract': None, 'licenseRequests': o.get('licenseRequests') or []}
    try:
        with _lock:
            lijst = _stand(True)
            x = _zoek(lijst, o['id'])
            x['execution'] = {**uit, 'at': _nu(), 'by': ik['name']}
            if not uit['errors']:
                # Sales is klaar: het werk zelf loopt verder in het ticket of project van de medewerker.
                _historie(x, ik, 'afgerond', 'Offerte afgerond: alles in gang gezet; het werk loopt verder in het ticket/project')
            _bewaar(lijst)
            o = x
    except ApiFout as e:   # alles is al in gang gezet: laat zien wat, zodat niemand het nog een keer doet
        uit['errors'].append(f'De uitkomst kon niet bij de offerte worden bewaard ({str(e)[:140]}). Het akkoord is wel uitgevoerd; rond de offerte straks met de hand af.')
    _notitie(o, f"Offerte {o['nr']} akkoord: uitvoeren", '\n'.join([f"Akkoord van de klant ({o['customer'].get('who') or 'klant'}), vastgelegd door {ik['name']}.", ''] + uit['steps']
                                                                + ([''] + ['Let op: ' + f for f in uit['errors']] if uit['errors'] else [])))
    _mail_sturen(c, [o.get('byMail')], 'Akkoord klant: aan de slag', f"{o.get('company')} is akkoord met de offerte. Je kunt het werk inplannen.", o,
                 '\n'.join(uit['steps']))
    c.L(f"Offerte {o['nr']}: akkoord klant, {len(uit['steps'])} stap(pen) uitgevoerd" + (f", {len(uit['errors'])} fout(en)" if uit['errors'] else '') + '.')
    return {'request': _vorm(c, o, ik['mail']), 'steps': uit['steps'], 'errors': uit['errors']}


# ---------------------------------------------------------------- uitvoeren na akkoord (facturatiebepalingen)
def _contract_op_werkplek(at, o: dict, cid: int) -> None:
    if o.get('ticketId'):
        at.req('PATCH', 'Tickets', {'id': int(o['ticketId']), 'contractID': int(cid)})
    elif o.get('projectId'):
        at.req('PATCH', 'Projects', {'id': int(o['projectId']), 'contractID': int(cid)})


def _tm_contract(at, o: dict) -> tuple[int, str]:
    """Het actieve Time & Materials-contract van de klant, anders een nieuw (geen standaardcontract als de klant er al een heeft)."""
    import re
    from .h_contracten import _actief
    from .h_prijzen import tm_contract
    from .h_tarieven import standaard_contracten
    labels = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    for x in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': int(o['companyId'])}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                      ['id', 'contractName', 'contractType', 'isDefaultContract'], 100):
        if re.search(r'time.*material|tijd.*materia|nacalculatie', labels.get(str(x.get('contractType')), ''), re.I):
            return int(x['id']), x.get('contractName') or ''
    heeft_std = int(o['companyId']) in {int(k) for k in standaard_contracten(at) if k is not None}
    cid = tm_contract(at, int(o['companyId']), str(o.get('company') or ''), standaard=not heeft_std)
    return int(cid), f"Time & Materials - {o.get('company') or ''}"


def uitvoeren(c: Ctx, at, o: dict, ik: dict) -> dict:
    """Akkoord klant: elke regel gaat zijn eigen, factuurveilige weg. Fouten stoppen de rest niet; ze staan in de uitkomst."""
    q = o.get('quote') or {}
    regels = q.get('regels') or []
    stappen, fouten = [], []
    t = totalen(o)
    contract = None
    vast_id = None   # audit C1: het vaste prijs-contract, zodat Facturatie ook oudere offertes aan hun ticket/project koppelt
    # 1. arbeid en eenmalige kosten
    try:
        if t['vast'] > 0:
            from .h_contracten import vast_contract
            uren = sum(float(r.get('aantal') or 0) for r in regels if soort_regel(r) == 'arbeid') if q.get('labour') == 'vast' else 0
            # audit C1: de mijlpaal weet bij welk ticket/project hij hoort, ook als de uren op nacalculatie lopen (of er geen arbeid is)
            drager = (('ticket', o['ticketId'], o.get('ticketNumber') or '') if o.get('ticketId')
                      else ('project', o['projectId'], o.get('projectName') or '') if o.get('projectId') else None)
            v = vast_contract(at, int(o['companyId']), f"Vaste prijs - {o['nr']} {o['title']}"[:100], t['vast'], uren,
                              omschrijving=f"Offerte {o['nr']} ({_waar(o)}), akkoord klant {o['customer'].get('at')}.", kans=o.get('opportunityId'),
                              drager=drager)
            vast_id = v['id']
            stappen.append(f"Vaste prijs EUR {t['vast']:.2f}: contract '{v['name']}' met mijlpaal" + (f" (mijlpaal mislukt: {v['milestoneError']})" if v.get('milestoneError') else ''))
            if v.get('milestoneError'):
                fouten.append(f"Mijlpaal vaste prijs: {v['milestoneError']}")
            if q.get('labour') == 'vast':
                _contract_op_werkplek(at, o, v['id'])
                contract = {'id': v['id'], 'name': v['name'], 'kind': 'vast'}
                stappen.append('Uren op dit ticket/project vallen onder de vaste prijs (worden niet nog eens gefactureerd).')
        if q.get('labour') == 'nacalculatie' and any(soort_regel(r) == 'arbeid' for r in regels):
            cid, naam = _tm_contract(at, o)
            _contract_op_werkplek(at, o, cid)
            contract = {'id': cid, 'name': naam, 'kind': 'nacalculatie'}
            stappen.append(f"Arbeid op nacalculatie: ticket/project op '{naam}' (uren komen via Facturatie op de factuur).")
    except Exception as e:  # noqa: BLE001 - audit C10: elke fout komt in de uitkomst, de offerte blijft nooit 'bezig'
        fouten.append(f"Contract voor de arbeid: {str(e)[:200]}")
    # 2. producten naar de bestellijst (bestemming = ticket/project, prijs = offerteprijs)
    try:
        n = bestellen(o, [r for r in regels if soort_regel(r) == 'product'], ik)
        if n:
            stappen.append(f"{n} product(en) op de bestellijst in Voorraad (bij binnenkomst op {_waar(o)} tegen de offerteprijs).")
    except Exception as e:  # noqa: BLE001
        fouten.append(f"Bestellijst: {str(e)[:200]}")
    # 3. terugkerende zaken via licentieaanvragen (directie verwerkt ze op het contract, registratie voor Exact)
    for r in regels:
        s = soort_regel(r)
        if s not in ('licentie', 'abonnement', 'telefonie', 'pakket'):
            continue
        try:
            body = {'ticketId': o.get('ticketId'), 'ticketNumber': o.get('ticketNumber') or '', 'companyId': o['companyId'], 'companyName': o.get('company') or '',
                    'product': str(r.get('naam') or '')[:150], 'qty': max(1, int(round(float(r.get('aantal') or 1)))),
                    'note': f"Uit offerte {o['nr']} (akkoord klant); prijs EUR {float(r.get('prijs') or 0):.2f} per {r.get('periode') or 'maand'}",
                    'offerNr': o['nr'], 'offerPrice': float(r.get('prijs') or 0) if s != 'telefonie' else None}
            if s == 'telefonie' and r.get('iponeKey'):
                body.update(soort='telefonie', iponeKey=r['iponeKey'])
            elif r.get('serviceId'):
                body['serviceId'] = int(r['serviceId'])
            elif r.get('aboKey') and r.get('periode') != 'jaar':   # de vaste dienst is per maand
                from .h_abonnementen import dienst_voor
                body['serviceId'] = dienst_voor(at, str(r['aboKey']))
            uit = API['lic.aanvragen'](c, body)
            stappen.append(f"{ONDERWERPEN.get(s, s).rstrip('s')}: {body['qty']}x {body['product']} aangevraagd bij de directie (licentieaanvraag).")
            o.setdefault('licenseRequests', []).append((uit.get('request') or {}).get('id'))
        except Exception as e:  # noqa: BLE001
            fouten.append(f"{r.get('naam')}: {str(e)[:200]}")
    # 4. kans gewonnen
    if o.get('opportunityId'):
        try:
            from .h_sales import maak_definitief
            _kans_bedrag(at, o)
            maak_definitief(at, int(o['opportunityId']))
            stappen.append('Verkoopkans op gewonnen.')
        except Exception as e:  # noqa: BLE001 - audit C10
            fouten.append(f"Kans gewonnen: {str(e)[:160]}")
    return {'steps': stappen, 'errors': fouten, 'contract': contract, 'licenseRequests': o.get('licenseRequests') or [],
            **({'fixedContractId': vast_id} if vast_id else {})}


def bestellen(o: dict, regels: list[dict], ik: dict) -> int:
    from .h_voorraad import _bewaar as vr_bewaar, _lock as vr_lock, _stand as vr_stand
    if not regels:
        return 0
    n = 0
    with vr_lock:
        st = vr_stand(True)
        bestaand = {(str(x.get('quoteNumber') or ''), str(x.get('quoteLine') or '')) for x in st['orders']}
        for i, r in enumerate(regels):
            sleutel = (o['nr'], str(r.get('code') or i))
            if sleutel in bestaand:
                continue
            x = {'id': uuid.uuid4().hex[:10], 'at': datetime.now().isoformat(timespec='minutes'), 'by': o.get('by') or ik['name'],
                 'brand': '', 'name': str(r.get('naam') or '')[:200], 'qty': max(1, int(round(float(r.get('aantal') or 1)))),
                 'note': f"Offerte {o['nr']}" + (f": {r['omschrijving']}" if r.get('omschrijving') else ''),
                 'productId': int(r['productId']) if r.get('productId') else None, 'price': round(float(r.get('prijs') or 0), 2),
                 'company': str(o.get('company') or '')[:100], 'companyId': o.get('companyId'), 'quoteNumber': o['nr'], 'quoteLine': sleutel[1],
                 'offerId': o['id'], 'opportunityId': o.get('opportunityId'), 'source': 'offerteaanvraag', 'status': 'open', 'charged': False, 'deliver': True}
            for k in ('ticketId', 'ticketNumber', 'ticketTitle', 'projectId', 'projectName', 'taskId', 'taskTitle'):
                if o.get(k) not in (None, ''):
                    x[k] = o[k]
            st['orders'].append(x)
            n += 1
        if n:
            vr_bewaar(st)
    return n


@api('oa.afronden')
def oa_afronden(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    ik = _ik(c)
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] != 'in_uitvoering':
            raise ApiFout('Alleen een offerte waarvan het in gang zetten niet helemaal lukte, wordt nog met de hand afgerond.')
        if not is_sales(c.staat):
            raise ApiFout('Alleen sales rondt de offerte af; het werk zelf rond je af in het ticket of project.')
        _historie(o, ik, 'afgerond', str(b.get('note') or 'Gecontroleerd en afgerond door sales; het werk loopt verder in het ticket/project'))
        _bewaar(lijst)
    c.L(f"Offerteaanvraag {o['nr']} afgerond.")
    return {'request': _vorm(c, o, ik['mail'])}



def _sales_mensen() -> list[dict]:
    """v2.141.1: collega's die offertes mogen maken (sales/directie), herkend aan de hash van hun e-mailadres; verkoper eerst."""
    import hashlib
    from . import h_autotask as A
    from .rechten import SALES_INVOEREN, SALES_INZIEN
    h = lambda m: hashlib.sha256(str(m or '').strip().lower().encode('utf-8')).hexdigest()
    uit = [{'id': r['id'], 'name': r['name'], 'mail': r['email'], 'seller': h(r['email']) in SALES_INVOEREN}
           for r in A.echte_resources(A._at()) if r.get('email') and h(r['email']) in SALES_INZIEN]
    return sorted(uit, key=lambda x: (not x['seller'], x['name'].lower()))


@api('oa.sales.mensen')
def oa_sales_mensen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_sales(c)
    return {'people': _sales_mensen()}


@api('oa.overdragen')
def oa_overdragen(c: Ctx, b: dict) -> dict:
    """v2.141.1 {id, to}: per ongeluk of door de verkeerde opgepakt. to = 'open' zet de aanvraag terug op 'aangevraagd' (iedereen van sales
    kan hem weer oppakken), anders een resource-id: die collega maakt de offerte. Wat al ingevuld is (offerte, kans) blijft staan."""
    _zet_auth(c)
    _eis_sales(c)
    ik = _ik(c)
    naar = b.get('to')
    wie = None
    if naar != 'open':
        wie = next((m for m in _sales_mensen() if str(m['id']) == str(naar)), None)
        if not wie:
            raise ApiFout('Kies een collega van sales.')
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] not in ('aangevraagd', 'in_behandeling', 'verstuurd') or (naar == 'open' and o['status'] != 'in_behandeling'):
            raise ApiFout(f"Kan niet: de aanvraag staat op '{STATUS.get(o['status'])}'.")
        was = o.get('salesBy') or ''
        if naar == 'open':
            for k in ('salesBy', 'salesMail', 'salesId'):
                o.pop(k, None)
            _historie(o, ik, 'aangevraagd', f"Teruggezet naar open (was opgepakt door {was or 'onbekend'})")
        else:
            o.update(salesBy=wie['name'], salesMail=wie['mail'], salesId=wie['id'])
            _historie(o, ik, 'in_behandeling' if o['status'] == 'aangevraagd' else o['status'], f"Overgedragen aan {wie['name']}" + (f" (was {was})" if was else ''))
        _bewaar(lijst)
    if wie:
        _notitie(o, f"Offerteaanvraag {o['nr']} overgedragen", f"{wie['name']} maakt de offerte (overgedragen door {ik['name']}).")
        if wie['mail'] != ik['mail']:
            _mail_sturen(c, [wie['mail']], 'Offerteaanvraag aan jou overgedragen', f"{ik['name']} heeft de offerteaanvraag aan jou overgedragen.", o, str(b.get('note') or ''))
        c.L(f"Offerteaanvraag {o['nr']} overgedragen aan {wie['name']}.")
    else:
        c.L(f"Offerteaanvraag {o['nr']} teruggezet naar open.")
    return {'request': _vorm(c, o, ik['mail'])}

@api('oa.intrekken')
def oa_intrekken(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    ik = _ik(c)
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        if o['status'] in ('in_uitvoering', 'afgerond', 'afgewezen', 'ingetrokken'):
            raise ApiFout(f"Kan niet meer: de aanvraag staat op '{STATUS.get(o['status'])}'.")
        if o.get('byMail') != ik['mail'] and not is_sales(c.staat):
            raise ApiFout('Alleen de aanvrager of sales trekt een aanvraag in.')
        _historie(o, ik, 'ingetrokken', str(b.get('note') or ''))
        _bewaar(lijst)
    _notitie(o, f"Offerteaanvraag {o['nr']} ingetrokken", f"Ingetrokken door {ik['name']}. {b.get('note') or ''}")
    if o.get('salesMail') and o['salesMail'] != ik['mail']:
        _mail_sturen(c, [o['salesMail']], 'Offerteaanvraag ingetrokken', f"{ik['name']} heeft de aanvraag ingetrokken.", o, str(b.get('note') or ''))
    c.L(f"Offerteaanvraag {o['nr']} ingetrokken.")
    return {'request': _vorm(c, o, ik['mail'])}


@api('oa.notitie')
def oa_notitie(c: Ctx, b: dict) -> dict:
    """Vraag of antwoord tussen medewerker en sales, bewaard in de historie (en als notitie op het ticket)."""
    _zet_auth(c)
    ik = _ik(c)
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 2:
        raise ApiFout('Typ een bericht.')
    with _lock:
        lijst = _stand(True)
        o = _zoek(lijst, b.get('id'))
        o.setdefault('history', []).append({'at': _nu(), 'by': ik['name'], 'status': o['status'], 'note': tekst[:1000], 'kind': 'bericht'})
        _bewaar(lijst)
    ander = o.get('salesMail') if ik['mail'] == o.get('byMail') else o.get('byMail')
    if ander:
        _mail_sturen(c, [ander], 'Bericht over offerteaanvraag', f"{ik['name']} schreef:", o, tekst)
    c.L(f"Bericht bij offerteaanvraag {o['nr']}.")
    return {'request': _vorm(c, o, ik['mail'])}


@api('oa.project')
def oa_project(c: Ctx, b: dict) -> dict:
    """Van het ticket een project maken (langlopend of meerdere klussen): {id, name?, start?, end?, templateId?}. Het ticket blijft
    bestaan (producten en de offerte blijven daar gekoppeld); het contract van de arbeid komt ook op het project."""
    from . import h_autotask as A
    _zet_auth(c)
    ik = _ik(c)
    o = _zoek(_stand(True), b.get('id'))
    if not o.get('ticketId'):
        raise ApiFout('Deze aanvraag hoort al bij een project.')
    if o.get('projectId'):
        raise ApiFout(f"Er is al een project: {o.get('projectName')}.")
    if o.get('byMail') != ik['mail'] and not is_sales(c.staat):
        raise ApiFout('Alleen de aanvrager of sales maakt hier een project van.')
    r = API['pr.nieuw'](c, {'companyId': o['companyId'], 'name': str(b.get('name') or o['title'])[:100], 'kind': 'client', 'start': b.get('start'),
                            'end': b.get('end'), 'templateId': b.get('templateId'), 'plan': b.get('plan'),
                            'description': f"Vanuit ticket {o.get('ticketNumber')} en offerte {o['nr']}.\n\n{o.get('need') or ''}"})
    pid = r.get('id') or r.get('projectId')
    con = ((o.get('execution') or {}).get('contract') or {}).get('id')
    if pid and con:
        try:
            A._at().req('PATCH', 'Projects', {'id': int(pid), 'contractID': int(con)})
        except ApiFout as e:
            log.info('Contract op project %s: %s', pid, e)
    with _lock:
        lijst = _stand(True)
        x = _zoek(lijst, o['id'])
        x.update(projectId=pid, projectName=str(b.get('name') or o['title'])[:100])
        x.setdefault('history', []).append({'at': _nu(), 'by': ik['name'], 'status': x['status'], 'note': f"Project gemaakt van ticket {o.get('ticketNumber')}"})
        _bewaar(lijst)
    _notitie(o, f"Project gemaakt: {x['projectName']}", f"{ik['name']} heeft van dit ticket een project gemaakt (offerte {o['nr']}). Plan het werk verder in het project.")
    return {'request': _vorm(c, x, ik['mail']), 'projectId': pid}


VR_STATUS = {'open': 'Nog te bestellen (sales)', 'besteld': 'Besteld, onderweg', 'binnen': 'Binnen'}


@api('oa.afname')
def oa_afname(c: Ctx, b: dict) -> dict:
    """{ticketId | projectId}: alles wat de klant via dit ticket/project afneemt, op één plek met de stand en wie aan zet is:
    offerteaanvragen, bestellingen (Voorraad) en licentie-/telefonieaanvragen."""
    from .h_licenties import _stand as lic_stand, naam_soort
    from .h_voorraad import _stand as vr_stand
    _zet_auth(c)
    mail = _mail(c)
    tid, pid = str(b.get('ticketId') or ''), str(b.get('projectId') or '')

    def hoort(x):
        return (tid and str(x.get('ticketId') or '') == tid) or (pid and str(x.get('projectId') or '') == pid)
    offertes = [_vorm(c, x, mail) for x in _stand() if hoort(x)]
    orders = []
    from .h_voorraad import kan_leveren, open_afwijkingen, order_status, te_laat, te_leveren, verwacht
    dt = lambda v: (lambda s: f'{s[8:10]}-{s[5:7]}-{s[:4]}{" " + s[11:16] if len(s) > 11 else ""}' if len(s) >= 10 else s)(str(v or '').replace('T', ' '))  # noqa: E731
    for x in vr_stand()['orders']:
        if hoort(x):
            wat = (str(x.get('brand') or '') + ' ' + str(x.get('name') or '')).strip()
            lab, kl = order_status(x)
            lev = x.get('delivery') or {}
            orders.append({'id': x['id'], 'what': f"{x.get('qty') or 1}x {wat}", 'status': x.get('status'), 'statusLabel': lab, 'color': kl,
                           'by': x.get('by'), 'at': dt(x.get('at')), 'quote': x.get('quoteNumber') or '',
                           'price': x.get('price'), 'charged': bool(x.get('charged')) or x.get('status') == 'binnen',
                           'orderedBy': x.get('orderedBy') or '', 'orderedAt': dt(x.get('orderedAt')), 'supplier': x.get('supplier') or '',
                           'po': x.get('poNumber') or '', 'supplierRef': x.get('supplierRef') or x.get('kenmerk') or '',
                           'expected': dt(verwacht(x)), 'delivery': lev or None, 'receivedBy': x.get('receivedBy') or '', 'receivedAt': dt(x.get('receivedAt')),
                           'note': x.get('note') or '', 'contactId': x.get('contactId'), 'history': x.get('history') or [],
                           'wanted': dt(x.get('wanted')), 'responsible': x.get('responsible') or '', 'deliveredBy': x.get('deliveredBy') or '', 'deliveredAt': dt(x.get('deliveredAt')),
                           'late': te_laat(x), 'canDeliver': kan_leveren(x), 'toDeliver': te_leveren(x), 'deviations': [d.get('text') for d in open_afwijkingen(x)],
                           'reason': x.get('stopReason') or '', 'approval': x.get('approval') or '', 'poCheck': bool(x.get('poCheck')),
                           'next': 'Klant: akkoord geven' if x.get('status') == 'open' and x.get('approval') == 'wacht' else 'Sales: bestellen' if x.get('status') == 'open' else
                                   'Leveren aan de klant' if te_leveren(x) else 'Melden als binnen (Voorraad)' if x.get('status') == 'besteld' else ''})
    orders.sort(key=lambda o: ({'open': 0, 'besteld': 1, 'binnen': 2 if o['toDeliver'] else 3}.get(o['status'], 4)))
    lic = []
    if tid:
        for x in lic_stand():
            if str(x.get('ticketId') or '') == tid:
                lic.append({'id': x['id'], 'what': f"{naam_soort(x)}: {x.get('qty', 0):+d} {x.get('product') or ''}", 'status': x.get('status'),
                            'statusLabel': {'open': 'Wacht op de directie', 'opgepakt': f"Opgepakt door {x.get('pickedBy') or 'directie'}", 'afgerond': 'Verwerkt op het contract'}.get(x.get('status'), x.get('status')),
                            'offer': x.get('offerNr') or '', 'at': x.get('at')})
    if tid:   # v2.124.11: ook wat direct op het contract is gezet (abonnement/licentie/pakket +/- vanuit dit ticket, vaste prijs-ticket)
        try:
            from .h_wijzigingen import SOORTEN as MW_SOORT, _lees as mw_lees
            al = {x['id'] for x in lic}
            samen: dict = {}   # v2.126.3: dezelfde licentie/dienst op hetzelfde contract = één regel met het totaal (+1 en +1 = +2)
            for y in mw_lees(False).get('items', []):
                if str(y.get('ticketId') or '') != tid or (y.get('requestId') and y['requestId'] in al):
                    continue
                k = (y.get('kind'), str(y.get('item') or ''), str(y.get('contract') or ''))
                if k in samen:
                    z = samen[k]
                    z['n'] += int(y.get('qty') or 0)
                    z['exact'] = z['exact'] and bool(y.get('exact'))
                    z['at'] = max(str(z['at'] or ''), str(y.get('at') or ''))
                    continue
                samen[k] = {'id': 'mw' + str(y.get('id')), 'kind': y.get('kind'), 'item': y.get('item') or '', 'contract': y.get('contract') or '',
                            'n': int(y.get('qty') or 0), 'exact': bool(y.get('exact')), 'at': y.get('at')}
            for z in samen.values():
                if not z['n']:
                    continue   # +1 en -1 heffen elkaar op
                lic.append({'id': z['id'], 'what': f"{MW_SOORT.get(z['kind'], 'Abonnement')}: {z['n']:+d} {z['item']}",
                            'status': 'afgerond', 'statusLabel': 'Verwerkt in Exact' if z['exact'] else 'Op het contract',
                            'offer': '', 'at': z['at'], 'contract': z['contract']})
        except Exception as e:  # noqa: BLE001
            log.info('Maandwijzigingen bij ticket %s: %s', tid, str(e)[:160])
    return {'offers': offertes, 'orders': orders, 'licenses': lic, 'canSales': is_sales(c.staat),
            **(_ticket_contract(int(tid)) if tid else {})}


_TC: dict = {}   # ticketId -> (tijd, {contract, charges}); 60 s, zodat het ticketvenster niet bij elke opbouw Autotask vraagt


def _ticket_contract(tid: int) -> dict:
    """Op welk contract het ticket staat (vaste prijs, Time & Materials, Full Service of geen) en welke producten erop staan.
    Voor de samenvatting bovenaan 'Loopt buiten dit ticket'. Fout = leeg (de kaart werkt dan gewoon zonder)."""
    import time
    from . import h_autotask as A
    oud = _TC.get(tid)
    if oud and time.time() - oud[0] < 60:
        return oud[1]
    uit: dict = {'contract': None, 'charges': []}
    try:
        if A._sleutel() is None:
            return {}
        at = A._at()
        t = at.req('GET', f'Tickets/{tid}').get('item') or {}
        if t.get('contractID'):
            k = at.req('GET', f"Contracts/{int(t['contractID'])}").get('item') or {}
            soort = next((p['label'] for p in at.picklists('Contracts').get('contractType', []) if str(p['value']) == str(k.get('contractType'))), '')
            uit['contract'] = {'id': k.get('id'), 'name': k.get('contractName') or '', 'type': soort,
                               'fixed': bool(re.search(r'fixed|vaste', soort + ' ' + str(k.get('contractName') or ''), re.I))}
        ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'ticketID', 'value': tid}])
        uit['charges'] = [{'what': f"{float(x.get('unitQuantity') or 1):g}x {x.get('name') or 'product'}", 'billed': bool(x.get('isBilled'))} for x in ch]
    except Exception as e:  # noqa: BLE001 - alleen een samenvatting
        log.info('Contract/producten van ticket %s: %s', tid, str(e)[:160])
        return {}   # onbekend: dan geen regel 'geen contract' tonen
    _TC[tid] = (time.time(), uit)
    return uit
