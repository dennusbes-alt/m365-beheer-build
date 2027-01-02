"""Meldingen in de app (bel bovenin + bureaubladmelding): alles wat voor jou nu aandacht vraagt, op één plek.

Elke minuut (`meld.lijst`, licht, 25 s hergebruik) per medewerker:
- To-do voor jou (h_todo).
- Service call van jou begint binnen 30 minuten (of is net begonnen).
- Reactie van de klant op een open ticket van jou (TicketNotes van een contactpersoon, laatste 24 uur).
- Ticket net aan jou toegewezen (laatste 8 uur, door iemand anders; niet als je het zelf via de app oppakte).
- Licenties: nieuwe aanvraag (directie), aanvraag opgepakt / besteld (de aanvrager).
- Voorraad: product dat jij liet bestellen is besteld of binnen.
- Ticket dat jij liet wachten op een derde partij of leverancier wacht al 5 werkdagen of langer (even navragen).
Elke melding heeft een vast id; de interface onthoudt welke je al gezien hebt.
"""
from __future__ import annotations

import logging
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _tijd(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _servicecalls(at, ik: dict) -> list[dict]:
    nu = datetime.now(timezone.utc)
    calls = at.query('ServiceCalls', [{'op': 'gte', 'field': 'startDateTime', 'value': _z(nu - timedelta(minutes=10))},
                                      {'op': 'lte', 'field': 'startDateTime', 'value': _z(nu + timedelta(minutes=30))}],
                     ['id', 'startDateTime', 'description', 'isComplete', 'companyID'], 100)
    calls = [x for x in calls if not x.get('isComplete')]
    if not calls:
        return []
    sct = at.query('ServiceCallTickets', [{'op': 'in', 'field': 'serviceCallID', 'value': [x['id'] for x in calls]}], ['id', 'serviceCallID', 'ticketID'], 200)
    if not sct:
        return []
    res = at.query('ServiceCallTicketResources', [{'op': 'in', 'field': 'serviceCallTicketID', 'value': [x['id'] for x in sct]}], ['serviceCallTicketID', 'resourceID'], 200)
    mijn = {r['serviceCallTicketID'] for r in res if r.get('resourceID') == ik['id']}
    per_call = {x['id']: x for x in calls}
    uit = []
    for s in sct:
        if s['id'] not in mijn:
            continue
        cl = per_call.get(s['serviceCallID']) or {}
        st = _tijd(cl.get('startDateTime'))
        minuten = int((st - nu).total_seconds() // 60) if st else 0
        uit.append({'id': f"sc-{cl.get('id')}", 'kind': 'servicecall', 'title': 'Service call begint ' + (f'over {minuten} min' if minuten > 0 else 'nu'),
                    'text': (cl.get('description') or '').split('\n')[0][:140], 'at': st.astimezone().strftime('%H:%M') if st else '',
                    'ticketId': s.get('ticketID'), 'go': 'mijn', 'urgent': True})
    return uit


def _reacties(at, ik: dict, klaar: set) -> list[dict]:
    from .h_autotask import mijn_tickets
    mijn = mijn_tickets(at, ik, [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], ['id', 'ticketNumber', 'title'], 300)
    if not mijn:
        return []
    per = {t['id']: t for t in mijn}
    sinds = _z(datetime.now(timezone.utc) - timedelta(hours=24))
    uit = []
    for i in range(0, len(mijn), 200):
        notities = at.query('TicketNotes', [{'op': 'in', 'field': 'ticketID', 'value': [t['id'] for t in mijn[i:i + 200]]},
                                            {'op': 'gte', 'field': 'createDateTime', 'value': sinds}, {'op': 'exist', 'field': 'createdByContactID'}],
                            ['id', 'ticketID', 'title', 'description', 'createDateTime', 'createdByContactID'], 200)
        for n in notities:
            t = per.get(n.get('ticketID')) or {}
            d = _tijd(n.get('createDateTime'))
            uit.append({'id': f"rc-{n['id']}", 'kind': 'reactie', 'title': f"Reactie van de klant op {t.get('ticketNumber', '')}",
                        'text': f"{t.get('title', '')}: {(n.get('description') or n.get('title') or '').strip()[:140]}", 'at': d.astimezone().strftime('%d-%m %H:%M') if d else '',
                        'ticketId': n.get('ticketID'), 'go': 'mijn'})
    return uit


_ZELF_LOCK = threading.Lock()
_ZELF_DAGEN = 2


def zelf_opgepakt(tid) -> None:
    """Audit T10: ticket dat je zelf via de app op je naam zette (Oppakken, Zelf oppakken, Toewijzen aan jezelf). Daarover krijg je
    geen melding 'staat op jouw naam': dat is geen nieuws. Lokaal bewaard (ook na een herstart), 2 dagen."""
    from . import lokaal
    with _ZELF_LOCK:
        grens = time.time() - _ZELF_DAGEN * 86400
        d = {k: v for k, v in (lokaal.lees('meldingen-zelf.json', {}) or {}).items() if isinstance(v, (int, float)) and v > grens}
        d[str(int(tid))] = time.time()
        lokaal.schrijf('meldingen-zelf.json', d)


def _zelf() -> set:
    from . import lokaal
    grens = time.time() - _ZELF_DAGEN * 86400
    return {k for k, v in (lokaal.lees('meldingen-zelf.json', {}) or {}).items() if isinstance(v, (int, float)) and v > grens}


def _toegewezen(at, ik: dict, klaar: set) -> list[dict]:
    sinds = _z(datetime.now(timezone.utc) - timedelta(hours=8))
    from .h_autotask import mijn_tickets
    r = mijn_tickets(at, ik, [{'op': 'gte', 'field': 'lastActivityDate', 'value': sinds}]
                     + [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar], ['id', 'ticketNumber', 'title', 'createDate', 'lastActivityDate', 'creatorResourceID'], 50, False)
    # Alleen tickets die je niet zelf hebt aangemaakt en niet zelf hebt opgepakt (anders is het geen nieuws, audit T10)
    zelf = _zelf()
    return [{'id': f"tk-{t['id']}", 'kind': 'ticket', 'title': f"Ticket {t.get('ticketNumber', '')} staat op jouw naam", 'text': t.get('title') or '',
             'at': '', 'ticketId': t['id'], 'go': 'mijn'} for t in r if t.get('creatorResourceID') != ik['id'] and str(t['id']) not in zelf]


def _licenties(c: Ctx, mail: str) -> list[dict]:
    from .h_licenties import alle
    from .rechten import is_directie
    uit, dir_ = [], is_directie(c.staat)
    grens = datetime.now().timestamp() - 7 * 86400
    for x in alle():
        wat = f"{x['qty']:+d} {x['product']} voor {x.get('company') or 'een klant'}"
        if dir_ and x.get('status') == 'open':
            uit.append({'id': f"lic-open-{x['id']}", 'kind': 'licentie', 'title': 'Licentie aangevraagd: oppakken?', 'text': f"{wat} (door {x.get('by')})",
                        'at': x.get('at', '')[11:], 'go': 'licenties', 'requestId': x['id'], 'urgent': True})
        if x.get('byMail') == mail and x.get('status') == 'opgepakt' and x.get('pickedMail') != mail:
            uit.append({'id': f"lic-op-{x['id']}", 'kind': 'licentie', 'title': f"{x.get('pickedBy')} heeft je licentieaanvraag opgepakt", 'text': wat,
                        'at': (x.get('pickedAt') or '')[11:], 'go': 'mijn' if x.get('ticketId') else 'licenties', 'ticketId': x.get('ticketId'), 'requestId': x['id']})
        if x.get('byMail') == mail and x.get('status') == 'afgerond' and (x.get('doneTs') or 0) > grens and x.get('doneMail') != mail:
            uit.append({'id': f"lic-af-{x['id']}", 'kind': 'licentie', 'title': 'Licentie ' + ('besteld' if x['qty'] > 0 else 'afgezegd') + f" door {x.get('doneBy')}",
                        'text': wat + ((f" · maak nu {x['newUser'].get('given', '')} {x['newUser'].get('sur', '')} aan in ticket {x.get('ticketNumber', '')}" if x.get('newUser') and not x.get('userCreated')
                                        else f" · ticket {x['ticketNumber']} kan weer verder") if x.get('ticketNumber') else ''), 'at': (x.get('doneAt') or '')[11:],
                        'ticketId': x.get('ticketId'), 'requestId': x['id'], 'go': 'mijn' if x.get('ticketId') else 'licenties', 'urgent': bool(x.get('newUser'))})
    return uit


def _voorraad(naam: str) -> list[dict]:
    from .h_voorraad import _stand, open_afwijkingen, te_laat, te_leveren
    uit = []
    grens = (datetime.now() - timedelta(days=3)).isoformat(timespec='minutes')
    dag = (datetime.now() - timedelta(days=1)).isoformat(timespec='minutes')
    for o in _stand()['orders']:
        wat = f"{o.get('qty') or 1}x {(str(o.get('brand') or '') + ' ' + str(o.get('name') or '')).strip()}"
        waar = f" (ticket {o['ticketNumber']})" if o.get('ticketNumber') else ''
        # te laat en afwijkingen: wie het liet bestellen, wie het bestelde en wie het opvolgt
        if naam and naam in (o.get('by'), o.get('orderedBy'), o.get('responsible')):
            laat = te_laat(o)
            if laat:
                uit.append({'id': f"vr-laat-{o['id']}", 'kind': 'voorraad', 'title': 'Bestelling is te laat', 'text': f'{wat}{waar}: {laat}', 'at': '', 'go': 'voorraad'})
            for x in open_afwijkingen(o)[:1]:
                uit.append({'id': f"vr-afw-{o['id']}-{x.get('id')}", 'kind': 'voorraad', 'title': 'Bestelling wijkt af', 'text': f"{wat}{waar}: {x.get('text') or ''}", 'at': '', 'go': 'voorraad'})
        # een dag binnen en nog niet geleverd: wie het aanvroeg of opvolgt (zolang dat niet gemeld is, wacht de factuur)
        if naam and naam in (o.get('by'), o.get('responsible')) and te_leveren(o) and (o.get('receivedAt') or '') < dag:
            uit.append({'id': f"vr-leveren-{o['id']}", 'kind': 'voorraad', 'title': 'Nog niet geleverd aan de klant', 'text': f'{wat}{waar}: meld het als het bij de klant is, dan kan het op de factuur',
                        'at': '', 'ticketId': o.get('ticketId'), 'go': 'mijn' if o.get('ticketId') else 'voorraad'})
        if o.get('by') != naam:
            continue
        if o.get('status') == 'besteld' and (o.get('orderedAt') or o.get('at') or '') >= grens:
            uit.append({'id': f"vr-besteld-{o['id']}", 'kind': 'voorraad', 'title': 'Je bestelling is besteld', 'text': wat + (f" (ticket {o['ticketNumber']})" if o.get('ticketNumber') else ''),
                        'at': '', 'go': 'voorraad'})
        if o.get('status') == 'binnen' and (o.get('receivedAt') or '') >= grens and o.get('receivedBy') != naam:
            uit.append({'id': f"vr-binnen-{o['id']}", 'kind': 'voorraad', 'title': 'Je bestelling is binnen', 'text': wat + (f" · staat op ticket {o['ticketNumber']}" if o.get('ticketNumber') else ''),
                        'at': (o.get('receivedAt') or '')[11:16], 'ticketId': o.get('ticketId'), 'go': 'mijn' if o.get('ticketId') else 'voorraad'})
    return uit


def _prijzen(c: Ctx) -> list[dict]:
    """Binnen gemeld zonder prijs (v2.124.3): sales en administratie vullen de prijs in."""
    from .h_voorraad import _stand, mag_prijs
    if not mag_prijs(c):
        return []
    return [{'id': f"vr-prijs-{pid}", 'kind': 'voorraad', 'title': 'Prijs invullen', 'urgent': True,
             'text': f"{x.get('name') or 'Product'}: binnen gemeld door {x.get('by') or 'een collega'} zonder prijs"
                     + (f", staat op {len(x['tickets'])} ticket(s)" if x.get('tickets') else '') + '.',
             'at': (x.get('at') or '')[11:16], 'go': 'voorraad'} for pid, x in (_stand().get('priceOpen') or {}).items()]


def _inkoopmails(c: Ctx) -> list[dict]:
    """v2.160: inkoopmails (pakbonnen, facturen, verzendberichten) waar de app twijfelt of die niet gelezen konden worden: voor wie
    verwerkt op de bestellijst (sales en directie)."""
    from .h_pakbon import te_controleren
    from .rechten import is_voorraadbeheer
    if not is_voorraadbeheer(c.staat):
        return []
    n, fout = te_controleren()
    uit = []
    if n:
        uit.append({'id': f'pb-controle-{n}', 'kind': 'voorraad', 'title': f"{n} inkoopmail{'s' if n != 1 else ''} te controleren",
                    'text': 'Pakbonnen, facturen of verzendberichten waar de app niet zeker is: bevestig het voorstel of loop ze na.', 'at': '', 'go': 'voorraad'})
    if fout:
        uit.append({'id': f'pb-fout-{fout}', 'kind': 'voorraad', 'title': f"{fout} inkoopmail{'s' if fout != 1 else ''} niet gelezen", 'urgent': True,
                    'text': 'De app kon deze mail niet uitlezen. Probeer het opnieuw in Voorraad > Pakbonnen.', 'at': '', 'go': 'voorraad'})
    return uit


def _offertes(c: Ctx) -> list[dict]:
    from .h_offerteaanvraag import meldingen
    return meldingen(c)


def _wachten(naam: str) -> list[dict]:
    from .h_wachten import SOORTEN, _stand
    uit = []
    for tid, w in _stand().items():
        if w.get('by') != naam or w.get('soort') == 'collega':
            continue
        try:
            sinds = datetime.strptime(w['at'], '%d-%m-%Y %H:%M')
        except (KeyError, ValueError):
            continue
        werkdagen = sum(1 for i in range((datetime.now() - sinds).days) if (sinds + timedelta(days=i + 1)).weekday() < 5)
        if werkdagen >= 5:
            uit.append({'id': f"wacht-{tid}-{datetime.now():%Y%W}", 'kind': 'wachten', 'title': f"Ticket wacht al {werkdagen} werkdagen",
                        'text': f"{SOORTEN.get(w['soort'], ('Wachten',))[0]}" + (f": {w['reden']}" if w.get('reden') else '') + '. Even navragen?',
                        'at': w['at'][:5], 'ticketId': int(tid), 'go': 'mijn'})
    return uit


def _tijdgoedkeuring(ik: dict) -> list[dict]:
    """Tijdgoedkeuring: weken die op mij wachten (goedkeurder), mijn afgekeurde weken en op vrijdag/in het weekend: week indienen.
    (Heette eerst _tijd en overschreef daarmee _tijd(s) hierboven: de meldingen van service calls en klantreacties vielen weg.)"""
    from .h_tijdgoedkeuring import AUTOTASK_LEIDEND, _rk, _stand, goedkeurder_van, ingericht, mijn_rol, status, week_van
    if not ingericht():
        return []
    nu = datetime.now()
    deze = week_van(nu)
    if AUTOTASK_LEIDEND:   # vrijdag en in het weekend: herinnering om de timesheet in Autotask in te dienen
        if nu.weekday() >= 4 and goedkeurder_van(ik['id']):
            return [{'id': f"tg-in-{deze}", 'kind': 'tijd', 'title': 'Timesheet indienen in Autotask',
                     'text': f"Week {int(deze[6:])}: dien je timesheet in Autotask in (Timesheets > Submit), dan kan hij worden goedgekeurd.", 'at': '', 'go': 'timesheet'}]
        return []
    uit, wacht = [], []
    mijn = _rk(ik['id'], mijn_rol(ik))   # gedeeld account: mijn eigen rij (rol), zoals de goedkeurder die gebruikt (audit B1)
    for k, w in _stand()['weeks'].items():
        rij, wk = k.split('@')
        rid = int(rij.split(':')[0])
        if w.get('status') == 'ingediend' and goedkeurder_van(rid) == ik['id'] and rij != mijn:
            wacht.append(f"{w.get('name') or rid} (week {int(wk[6:])})")
        if rij == mijn and w.get('status') == 'afgekeurd':
            uit.append({'id': f"tg-af-{wk}", 'kind': 'tijd', 'title': f"Week {int(wk[6:])} afgekeurd door {w.get('rejectedBy') or 'de goedkeurder'}",
                        'text': f"{w.get('reason') or ''} · pas aan en dien opnieuw in", 'at': (w.get('rejectedAt') or '')[11:], 'go': 'timesheet', 'urgent': True})
    if wacht:
        uit.append({'id': 'tg-wacht-' + '-'.join(sorted(wacht))[:80], 'kind': 'tijd', 'title': f"{len(wacht)} timesheet(s) wachten op jouw goedkeuring",
                    'text': ', '.join(wacht[:6]), 'at': '', 'go': 'tijdgoedkeuring', 'urgent': True})
    if goedkeurder_van(ik['id']):   # vorige weken die nog niet zijn ingediend (tot v2.170 alleen deze week); elke week opnieuw
        from .h_tijdgoedkeuring import instellingen
        sinds = instellingen()['since']
        eerder = [wk for wk in (week_van(nu - timedelta(weeks=n)) for n in range(6, 0, -1)) if wk >= sinds and status(ik['id'], wk, mijn_rol(ik)) == 'concept']
        if eerder:
            uit.append({'id': f"tg-oud-{deze}-{'-'.join(w[6:] for w in eerder)}", 'kind': 'tijd', 'title': f"Week {', '.join(str(int(w[6:])) for w in eerder)} nog niet ingediend",
                        'text': 'Zonder ingediende week kunnen je uren niet worden goedgekeurd en niet op de factuur. Dien hem in via Timesheet.', 'at': '', 'go': 'timesheet', 'urgent': True})
    if nu.weekday() >= 4 and goedkeurder_van(ik['id']) and status(ik['id'], deze, mijn_rol(ik)) == 'concept':
        uit.append({'id': f"tg-in-{deze}", 'kind': 'tijd', 'title': f"Week {int(deze[6:])} indienen",
                    'text': 'Klaar met je week? Dien hem in via Servicedesk > Timesheet, dan kan hij worden goedgekeurd.', 'at': '', 'go': 'timesheet'})
    return uit


def _soc() -> list[dict]:
    """Open SOC-meldingen van Kaseya SIEM die nog niet zijn afgehandeld: de SOC verwacht mogelijk actie van ons."""
    from .h_siem import soc_open_kort
    return [{'id': f"soc-{i['key']}", 'kind': 'soc', 'title': f"SOC-melding: {i['title']}", 'text': f"{i['customer'] or 'onbekende klant'} · bekijk wat de SOC vond en vraagt",
             'at': i['timeText'][-5:] if i.get('timeText') else '', 'go': 'siem', 'urgent': True} for i in soc_open_kort()[:10]]


def _darkweb() -> list[dict]:
    """Nieuwe Dark Web ID-lekken met een wachtwoord die nog open staan en waarover de gebruiker nog niet is gemaild."""
    from .h_darkweb import open_kort
    lekken = open_kort()
    if not lekken:
        return []
    klanten = sorted({e['company'] for e in lekken if e['company']})
    return [{'id': 'dw-' + '-'.join(str(e['ticketId']) for e in lekken[:20]), 'kind': 'darkweb', 'go': 'darkweb', 'urgent': True, 'at': '',
             'title': f"{len(lekken)} gelekt(e) wachtwoord(en) op het dark web",
             'text': f"{', '.join(klanten[:4])}{' en meer' if len(klanten) > 4 else ''} · gebruiker informeren en afhandelen"}]


def _signify(staat) -> list[dict]:
    """Contractdocumenten in Signify: ondertekend, geweigerd of niet verstuurd (alleen sales)."""
    from .h_signify import meldingen
    return meldingen(staat)


# D8: meldingen van de app zelf (bijv. het consoleverslag kwam niet op het ticket): 24 uur in de lijst, op deze pc
_EIGEN: dict = {}
_EIGEN_LK = threading.Lock()


def app_melding(mid: str, titel: str, tekst: str, ticket_id=None, urgent: bool = False) -> None:
    """Melding van de app zelf in het meldingencentrum (bel bovenin en bureaubladmelding), 24 uur zichtbaar. Met ticket_id opent
    een klik het ticket."""
    x = {'id': f'app-{mid}', 'kind': 'app', 'title': str(titel)[:200], 'text': str(tekst)[:500], 'at': datetime.now().strftime('%d-%m %H:%M'),
         'urgent': bool(urgent)}
    if ticket_id:
        x['ticketId'] = int(ticket_id)
    with _EIGEN_LK:
        _EIGEN[x['id']] = (time.time(), x)


def _met_eigen(d: dict) -> dict:
    with _EIGEN_LK:
        for k in [k for k, (t, _) in _EIGEN.items() if time.time() - t > 86400]:
            _EIGEN.pop(k, None)
        eigen = [x for _, x in _EIGEN.values()]
    if not eigen:
        return d
    return {**d, 'items': eigen + [x for x in (d.get('items') or []) if not str(x.get('id', '')).startswith('app-')]}


@api('meld.lijst')
def meld_lijst(c: Ctx, b: dict) -> dict:
    return _met_eigen(_meld_lijst(c, b))


def _meld_lijst(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    if A._sleutel() is None:
        return {'items': []}
    from .h_reactiemail import start as _reactiemail
    _reactiemail()   # klantreacties -> e-mail aan de behandelaar (op de achtergrond, eens per 2 minuten)
    from .h_mailantwoord import start as _mailantwoord
    _mailantwoord()  # antwoorden via e-mail (antwoordpostvak) -> Autotask, eens per minuut
    from .h_pakbon import start as _pakbon
    _pakbon(c.staat)   # pakbonnen, facturen en verzendberichten uit het pakbonnenpostvak (eens per 3 minuten)
    from .h_wachten import periodiek as _autowacht
    _autowacht()     # ticketstatus volgt bestellingen/offertes/licenties (ook wijzigingen door pakbonnen of Signify), eens per 2 minuten
    item = _CACHE.get('lijst')
    if item and time.time() - item[0] < (50 if A.DRUK['pct'] < 40 else 170):
        return item[1]
    if item and time.time() - item[0] < 900:
        # v2.108: nooit laten wachten (duurde 2-70 s, elke minuut): het bekende direct, bijwerken op de achtergrond
        if not _BEZIG.is_set():
            _BEZIG.set()
            threading.Thread(target=achtergrond_fn(_ververs), args=(c,), daemon=True, name='meldingen').start()
        return item[1]
    return _bereken(c)


_BEZIG = threading.Event()


def _ververs(c: Ctx) -> None:
    try:
        _bereken(c)
    except Exception as e:  # noqa: BLE001 - volgende ronde opnieuw
        log.info('Meldingen bijwerken niet gelukt: %s', str(e)[:160])
    finally:
        _BEZIG.clear()


def _zonder_autotask(c: Ctx) -> dict:
    """Zonder eigen Autotask-medewerker (de administratie) vervalt wat op een medewerker zoekt, maar niet wat bij je rol hoort: een product
    zonder prijs, de maand afsluiten, een licentie- of offerteaanvraag. Niet onthouden: het kan ook een storing van Autotask zijn."""
    from .h_controle import melding as _controles
    from .h_mail import afzender
    items = []
    for fn, *a in ((_licenties, c, afzender(c.staat)), (_controles, c), (_offertes, c), (_prijzen, c), (_inkoopmails, c)):
        try:
            items += fn(*a)
        except Exception as e:  # noqa: BLE001 - een bron die faalt mag de rest niet tegenhouden
            log.info('Meldingen (%s): %s', getattr(fn, '__name__', fn), str(e)[:160])
    return {'items': items}


def _bereken(c: Ctx) -> dict:
    from . import h_autotask as A
    from .h_mail import afzender
    at = A._at()
    A.druk_meten(at)
    try:
        ik = A._ik(at)
    except ApiFout:
        return _zonder_autotask(c)
    mail = afzender(c.staat)
    from .h_servicedesk import afgerond_statussen
    klaar = afgerond_statussen(at)   # zelfde 'afgerond' als de ticketlijsten, ook Ready to Invoice (audit T2)

    def veilig(fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001 - één bron die faalt mag de rest niet tegenhouden
            log.info('Meldingen (%s): %s', getattr(fn, '__name__', fn), str(e)[:160])
            return []

    def todos():
        from .h_todo import todo_melding
        return [{'id': f"todo-{x['id']}", 'kind': 'todo', 'title': f"To-do voor jou{(' van ' + x['by']) if x.get('by') else ''}", 'text': x['text'], 'at': '',
                 'go': 'todo', 'urgent': True} for x in todo_melding(c, {}).get('todos', [])]
    with ThreadPoolExecutor(max_workers=4) as ex:
        delen = [ex.submit(veilig, todos), ex.submit(veilig, _servicecalls, at, ik), ex.submit(veilig, _reacties, at, ik, klaar),
                 ex.submit(veilig, _toegewezen, at, ik, klaar)]
        items = [x for f in delen for x in f.result()]
    items += veilig(_licenties, c, mail) + veilig(_voorraad, ik['name']) + veilig(_wachten, ik['name']) + veilig(_tijdgoedkeuring, ik) + veilig(_soc) + veilig(_darkweb)
    items += veilig(_signify, c.staat)
    from .h_inuit import melding as _inuit
    items += veilig(_inuit, ik)
    from .h_afwijkingen import melding as _afwijkingen
    items += veilig(_afwijkingen, ik)
    from .h_controle import melding as _controles
    items += veilig(_controles, c)
    items += veilig(_offertes, c)
    items += veilig(_prijzen, c)
    items += veilig(_inkoopmails, c)
    from .h_telproc import melding as _vrije_extensies
    items += veilig(_vrije_extensies, c)
    from .h_draytek import melding as _draytek
    items += veilig(_draytek)
    from .h_orbi import melding as _orbi
    items += veilig(_orbi)
    from .h_pfupdate import melding as _pfsense
    items += veilig(_pfsense)
    from .h_baselinebewaking import melding as _baselines
    items += veilig(_baselines)
    from .h_tevredenheid import melding as _klanten
    items += veilig(_klanten, c)
    volgorde = {'soc': 0, 'inuit': 1, 'darkweb': 1, 'draytek': 2, 'orbi': 1, 'signify': 2, 'servicecall': 0, 'todo': 1, 'licentie': 2, 'offerte': 2, 'tijd': 2, 'reactie': 3, 'ticket': 4, 'voorraad': 5, 'wachten': 6}
    items.sort(key=lambda x: (volgorde.get(x['kind'], 9), x.get('at') or ''))
    uit = {'items': items}
    _CACHE['lijst'] = (time.time(), uit)
    return uit


def vergeet() -> None:
    _CACHE.clear()


# ---------------------------------------------------------------- gelezen (lokaal bewaard: de app draait elke keer op een andere poort,
# dus localStorage van de webweergave is na een herstart leeg)
@api('meld.gezien')
def meld_gezien(c: Ctx, b: dict) -> dict:
    """{ids?: [...]} toevoegen; geeft altijd de bewaarde gelezen ids terug (max. 1000, nieuwste)."""
    from . import lokaal
    from .h_mail import afzender
    sleutel = (afzender(c.staat) or 'anoniem').lower()
    d = lokaal.lees('meldingen-gezien.json', {}) or {}
    lijst = list(d.get(sleutel) or [])
    nieuw = [str(i) for i in (b.get('ids') or []) if str(i) not in lijst]
    if nieuw:
        lijst = (lijst + nieuw)[-1000:]
        d[sleutel] = lijst
        lokaal.schrijf('meldingen-gezien.json', d)
    return {'ids': lijst}
