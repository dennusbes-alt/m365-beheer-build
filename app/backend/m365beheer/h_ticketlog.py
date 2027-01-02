"""Ticketregistratie (v2.73: concept, nooit vanzelf tijd naar Autotask).

- Kleine handelingen (notitie, status, toewijzen, oppakken, escaleren, wachten, ...) zijn GEEN tijd: ze komen als regel in het
  concept van het ticket en later in de omschrijving van de tijdregel.
- Activiteiten met een echt begin en einde (meekijken, restore, serveraccount, Datto-component, installatie, hernoemen, EDR-acties)
  starten de timer van het ticket (`ACTIVITEIT`). De timer telt exact (pauzes niet).
- Pas bij Boeken (tijd boeken, afronden, meekijken boeken) wordt er één tijdregel gemaakt: timer afgerond op het kwartier (min. 15),
  alle regels als omschrijving. Het concept blijft lokaal bewaard (ticketlog.json + klokken.json) tot het geboekt is.
- Oude tijdregels die vorige versies automatisch maakten, worden nog bijgewerkt/opgenomen (legacy `tijd`).

Oorspronkelijke werkwijze (tot v2.72):

Werkwijze (eis Justdata, altijd en consequent):
- Per medewerker per ticket loopt een werksessie. Elke actie (notitie, status, toewijzen, wachten, licentie, product, service call,
  meekijken, Microsoft 365-acties vanuit het ticket, ...) komt er met tijdstip en omschrijving in.
- De sessie begint bij het openen van het ticketvenster (als daarna binnen 20 minuten iets gebeurt) of bij de eerste actie, en
  loopt door zolang er binnen 20 minuten (`STIL`) een volgende actie is.
- Tijd = van begin tot de laatste actie, per 15 minuten naar boven, minimaal 15 (binnen 15 minuten = 15, 25 minuten bezig = 30).
  Schatting per actie (bijv. Microsoft 365-acties) telt als ondergrens.
- In Autotask staat per sessie precies één tijdregel op jouw naam (start = begin sessie) met alle acties als omschrijving.
  Bij elke volgende actie wordt dezelfde tijdregel bijgewerkt (PATCH). Lukt dat even niet, dan probeert de bewaker het elke minuut
  opnieuw; er gaat niets verloren (ook niet na herstarten van de app: de stand staat lokaal in ticketlog.json, zonder gevoelige gegevens).
- Handmatig tijd boeken / afronden / meekijken boeken neemt de lopende sessie op (`opnemen`): één tijdregel, nooit dubbel.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import lokaal
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
STIL = 8 * 3600         # zo lang blijft een concept zonder timer bewaard (daarna geldt het als vergeten)
_S: dict[str, dict] = {}   # ticket-id -> sessie {tid, nummer, start, last, items[{t, tekst, est}], tijd {id,start}, dirty, fout}
_OPEN: dict[str, float] = {}
_lk = threading.RLock()
_tlk: dict[str, threading.Lock] = {}
_gestart = {'b': False}
BESTAND = 'ticketlog.json'


def _laad() -> None:
    if _S:
        return
    try:
        for k, s in (lokaal.lees(BESTAND, {}) or {}).items():
            if isinstance(s, dict) and s.get('items'):
                _S[str(k)] = s
    except Exception:  # noqa: BLE001
        pass


def _bewaar() -> None:
    try:
        with _lk:
            lokaal.schrijf(BESTAND, {k: {**s, 'dirty': bool(s.get('dirty'))} for k, s in _S.items()})
    except Exception:  # noqa: BLE001
        pass


def _slot(tid: str) -> threading.Lock:
    with _lk:
        return _tlk.setdefault(tid, threading.Lock())


def minuten(s: dict) -> int:
    from .h_autotask import _afgerond
    k = klok_sec(s['tid'])
    if k is not None:   # de timer telt (start/pauze, of gestart door een activiteit); pauzes niet
        return _afgerond(max(k / 60, 1))
    if (s.get('tijd') or {}).get('id'):   # oude versie: er staat al een automatische tijdregel (die niet stil laten verkleinen)
        span = max(0.0, (s['last'] - s['start']) / 60)
        return _afgerond(max(span, sum(float(i.get('est') or 0) for i in s['items']), 1))
    return 0   # alleen handelingen, geen tijd: niets vanzelf boeken


def _verlopen(s: dict, nu: float | None = None) -> bool:
    """Sessie voorbij: 20 min niets gedaan en geen timer (een lopende of gepauzeerde timer houdt de sessie open)."""
    return klok_sec(s['tid']) is None and (nu or time.time()) - s['last'] > STIL


def _tekst(s: dict, naam: str = '') -> str:
    van = datetime.fromtimestamp(s['start']).strftime('%H:%M')
    tot = datetime.fromtimestamp(s['last']).strftime('%H:%M')
    regels = [f"Werkzaamheden{(' ' + naam) if naam else ''} ({datetime.fromtimestamp(s['start']):%d-%m-%Y} {van}-{tot}):"]
    for i in s['items']:
        regels.append(f"- {datetime.fromtimestamp(i['t']):%H:%M} {i['tekst']}")
    return '\n'.join(regels)[:31000]


def stand(tid) -> dict | None:
    """Lopende registratie van een ticket (voor het ticketvenster en het tijd-boeken-venster)."""
    _laad()
    with _lk:
        s = _S.get(str(tid))
        if not s or _verlopen(s):
            return None
        return {'start': datetime.fromtimestamp(s['start']).strftime('%H:%M'), 'startTs': s['start'], 'minutes': minuten(s), 'count': len(s['items']),
                'items': [{'at': datetime.fromtimestamp(i['t']).strftime('%H:%M'), 'text': i['tekst']} for i in s['items']],
                'saved': bool((s.get('tijd') or {}).get('id')) and not s.get('dirty'), 'error': s.get('fout') or '', 'niveau': s.get('niveau') or '', 'warning': s.get('let') or '',
                'concept': not (s.get('tijd') or {}).get('id'), 'timer': klok_sec(s['tid']) is not None}


def geopend(tid) -> None:
    _OPEN[str(tid)] = time.time()


def voeg(tid, tekst: str, est: float = 0, nummer: str = '', wacht: bool = False, soort: str = 'ticket', niveau: str | None = None) -> None:
    """Actie toevoegen aan de sessie van dit ticket (of projecttaak: soort 'taak') en de tijdregel in Autotask bijwerken
    (op de achtergrond, of direct met wacht)."""
    if not tid or not tekst:
        return
    if soort == 'ticket':   # v2.116.20: werkticket van een projecttaak: de tijd hoort op de projecttaak
        from .h_taakticket import taak_van_ticket
        taak = taak_van_ticket(tid)
        if taak:
            tid, soort, nummer = taak, 'taak', ''
    _laad()
    _start_bewaker()
    k, nu = (f'taak:{int(tid)}' if soort == 'taak' else str(int(tid))), time.time()
    oud = None
    with _lk:
        s = _S.get(k)
        if s and _verlopen(s, nu):
            oud = _S.pop(k)
            s = None
        if not s:
            o = _OPEN.get(k)
            begin = o if o and 0 <= nu - o <= STIL else nu
            s = _S[k] = {'tid': k, 'nid': int(tid), 'soort': soort, 'nummer': nummer, 'start': begin, 'last': nu, 'items': [], 'tijd': None, 'dirty': True, 'fout': ''}
        if nummer:
            s['nummer'] = nummer
        if niveau and not s.get('niveauVast'):   # licentiewerk: Level 1 (tenzij de medewerker zelf een niveau koos)
            s['niveau'] = niveau
        elif not s.get('niveau') and _NIVEAU_KEUZE.get(k):
            s['niveau'] = _NIVEAU_KEUZE[k]
        laatste = s['items'][-1] if s['items'] else None
        if not (laatste and laatste['tekst'] == tekst and nu - laatste['t'] < 5):   # dubbele melding van dezelfde klik
            s['items'].append({'t': nu, 'tekst': tekst[:1500], 'est': est})
        s['last'], s['dirty'] = nu, True
    _bewaar()
    if oud and oud.get('dirty') and (oud.get('tijd') or {}).get('id'):
        _flush_veilig(oud)
    if (s.get('tijd') or {}).get('id'):   # alleen een oude, al bestaande automatische tijdregel bijwerken
        from .clients import ACHTER_POOL
        ACHTER_POOL.submit(_flush_veilig, s)


def _flush_veilig(s: dict) -> None:
    try:
        _flush(s)
    except Exception as e:  # noqa: BLE001 - de bewaker probeert het opnieuw
        log.info('Ticketregistratie %s: %s', s.get('nummer') or s.get('tid'), e)


def _flush(s: dict) -> None:
    from . import h_autotask as A
    with _slot(s['tid']):
        if not s.get('dirty'):
            return
        with _lk:
            s['dirty'] = False
            mins, tekst = minuten(s), None
        try:
            at = A._at()
            ik, inst = A._ik(at), A._instellingen()
            tekst = _tekst(s, ik['name'])
            start = datetime.fromtimestamp(s['start'], timezone.utc).replace(microsecond=0)
            taak = s.get('soort') == 'taak'
            t = {'id': int(s.get('nid') or s['tid']), **({'soort': 'taak'} if taak else {})}
            if not s.get('tijd') and not taak:
                try:
                    tk = at.req('GET', f"Tickets/{t['id']}").get('item') or {}
                    t['assignedResourceroleID'] = A.rol_van(tk) if tk.get('assignedResourceID') == ik['id'] else None
                    s['nummer'] = s.get('nummer') or tk.get('ticketNumber') or ''
                except ApiFout:
                    pass
            try:
                s['tijd'] = A._tijdregel(at, t, ik, mins, tekst, inst, bestaand=s.get('tijd'), start=start, niveau=s.get('niveau'))
                s['let'] = ''
            except ApiFout as e:
                if not s.get('niveau') or 'Level 1' not in str(e) or s.get('niveauVast'):
                    raise
                # automatisch Level 1 (licentiewerk) lukt niet: toch boeken met de gewone rol, met een duidelijke melding
                s['tijd'] = A._tijdregel(at, t, ik, mins, tekst, inst, bestaand=s.get('tijd'), start=start, niveau='eigen')
                s['let'] = str(e)[:300]
                log.info('Ticketregistratie %s: Level 1 niet mogelijk, gewone rol gebruikt: %s', s.get('nummer') or s['tid'], e)
            s['fout'] = ''
            log.info('Ticketregistratie %s: %d actie(s), %d min', s.get('nummer') or s['tid'], len(s['items']), mins)
        except Exception as e:
            with _lk:
                s['dirty'], s['fout'] = True, str(e)[:300]
            raise
        finally:
            _bewaar()


def opnemen(tid) -> dict | None:  # noqa: C901
    """Voor handmatig boeken (tijd boeken, afronden, meekijken): de lopende sessie stopt en de app-tijdregel verdwijnt; de
    handmatige tijdregel neemt alle acties op. Geeft {start (datetime), minutes, text} terug, of None.
    Lukt het boeken daarna niet, dan zet terugzetten() de registratie weer klaar."""
    _laad()
    k = str(int(tid))
    with _lk:
        s = _S.get(k)
        if not s:
            return None
        if _verlopen(s):
            if s.get('dirty') and (s.get('tijd') or {}).get('id'):
                _S.pop(k, None)
                _flush_veilig(s)   # oude sessie gewoon afmaken
            else:
                _S.pop(k, None)
            _bewaar()
            return None
        _S.pop(k, None)
    with _slot(k):
        if (s.get('tijd') or {}).get('id'):
            from . import h_autotask as A
            try:
                A._at().req('DELETE', f"TimeEntries/{s['tijd']['id']}")
            except ApiFout as e:   # weghalen lukt niet: tijdregel laten staan en de handmatige erna laten beginnen (nooit dubbel)
                log.info('App-tijdregel %s opnemen: %s', s['tijd']['id'], e)
                _bewaar()
                return {'start': None, 'after': datetime.fromtimestamp(s['start'], timezone.utc) + timedelta(minutes=minuten(s)),
                        'minutes': 0, 'text': '', 'kept': True}
    _bewaar()
    regels = '\n'.join(f"- {datetime.fromtimestamp(i['t']):%H:%M} {i['tekst']}" for i in s['items'])
    uit = {'start': datetime.fromtimestamp(s['start'], timezone.utc), 'minutes': minuten(s), 'text': 'Uitgevoerde acties:\n' + regels, 'niveau': s.get('niveau') or '', 'sessie': s}
    s['tijd'] = None   # die regel is weg (of was er niet)
    return uit


def terugzetten(opgenomen: dict | None) -> None:
    """Het boeken lukte niet: de opgenomen acties komen terug in de lopende registratie, zodat er geen tekst kwijt is."""
    s = (opgenomen or {}).get('sessie')
    if not s:
        return
    with _lk:
        nu = _S.get(s['tid'])   # intussen ging iemand verder: samenvoegen
        if nu and nu is not s:
            nu['items'] = s['items'] + [i for i in nu['items'] if i not in s['items']]
            nu['start'] = min(nu['start'], s['start'])
        else:
            s['last'] = time.time()
            _S[s['tid']] = s
    _bewaar()


def loskoppelen(tid, time_id) -> None:
    """Een medewerker past de tijdregel van de lopende sessie zelf aan of verwijdert hem: die sessie is dan klaar (de app
    overschrijft de correctie niet); volgende acties beginnen een nieuwe registratie."""
    if not tid:
        return
    _laad()
    with _lk:
        s = _S.get(str(int(tid)))
        if s and (s.get('tijd') or {}).get('id') == int(time_id):
            _S.pop(str(int(tid)), None)
    _bewaar()


def _bewaker_lus() -> None:
    while True:
        time.sleep(60)
        try:
            with _lk:
                lijst = list(_S.values())
            for s in lijst:
                if s.get('dirty') and (s.get('tijd') or {}).get('id'):   # alleen oude automatische tijdregels
                    _flush_veilig(s)
                if _verlopen(s) and not (s.get('dirty') and (s.get('tijd') or {}).get('id')):
                    with _lk:
                        if _S.get(s['tid']) is s:
                            _S.pop(s['tid'], None)
                    _bewaar()
            for k, t in list(_OPEN.items()):
                if time.time() - t > 4 * 3600:
                    _OPEN.pop(k, None)
        except Exception as e:  # noqa: BLE001
            log.info('Ticketregistratie-bewaker: %s', e)


def _start_bewaker() -> None:
    with _lk:
        if _gestart['b']:
            return
        _gestart['b'] = True
    threading.Thread(target=_bewaker_lus, daemon=True, name='ticketlog').start()


# ---------------------------------------------------------------- welke acties horen bij een ticket, en welke tekst
def _ids(b: dict, sleutel: str = 'id') -> list:
    if b.get('ids'):
        return [i for i in b['ids'] if i]
    if b.get('items'):
        return [x.get('id') for x in b['items'] if isinstance(x, dict) and x.get('id')]
    return [b.get(sleutel)] if b.get(sleutel) else []


def _kort(t, n: int = 300) -> str:
    """Op één regel en ingekort op een zinseinde (anders een heel woord), nooit midden in een woord (v2.103.8)."""
    t = ' '.join(str(t or '').split())
    if len(t) <= n:
        return t
    stuk = t[:n]
    zin = max(stuk.rfind('. '), stuk.rfind('! '), stuk.rfind('? '), stuk.rfind('.) '))
    if zin >= n * 0.4:
        return stuk[:zin + 1] + ' (...)'
    return stuk.rsplit(' ', 1)[0].rstrip(',;:-') + ' ...'


def _log(regels: list[str]) -> str:
    import re
    t = ' '.join(r for r in regels if r and not r.startswith('FOUT'))
    t = re.sub(r'(van |aan |op )?ticket T\d{8}\.\d+:?\s*', '', t, flags=re.I).strip()   # het ticketnummer staat al in het ticket
    return t[:1].upper() + t[1:] if t else ''


# actie -> (sleutel voor het ticket-id, tekst(b, d, regels)[, alleen in een lopende registratie])
ACTIES = {
    'sd.notitie': ('id', lambda b, d, r: f"Notitie toegevoegd: {_kort(b.get('title'), 80)} - {_kort(b.get('text'))}"),
    'sd.notitie.wijzig': ('ticketId', lambda b, d, r: f"Notitie gecorrigeerd: {_kort(b.get('title'), 80)}", True),
    'sd.notitie.weg': ('ticketId', lambda b, d, r: 'Notitie verwijderd (vergissing gecorrigeerd).', True),
    'sd.tijd.wijzig': ('ticketId', lambda b, d, r: 'Eerdere tijdregel gecorrigeerd.', True),
    'sd.tijd.weg': ('ticketId', lambda b, d, r: 'Eerdere tijdregel verwijderd (vergissing gecorrigeerd).', True),
    'sd.ticket.wijzig': ('id', lambda b, d, r: _log(r) or 'Ticketgegevens bijgewerkt.'),
    'sd.ticket.koppelapparaat': ('id', lambda b, d, r: _log(r)),
    'sd.status': ('id', lambda b, d, r: _log(r)),
    'sd.heropenen': ('id', lambda b, d, r: _log(r), True),
    'sd.soort': ('ids', lambda b, d, r: _log(r)),
    'sd.wacht': ('id', lambda b, d, r: _log(r) + (f" Reden: {_kort(b.get('reden') or b.get('reason'), 200)}" if b.get('reden') or b.get('reason') else '')),
    'sd.hervat': ('id', lambda b, d, r: _log(r)),
    'sd.collega': ('id', lambda b, d, r: f"Collega ingeschakeld: {_kort(b.get('message'), 200)}"),
    'sd.triage': ('ids', lambda b, d, r: _triage(b)),
    'edr.afhandelen': ('ticketId', lambda b, d, r: _log(r)),
    'edr.actie': ('ticketId', lambda b, d, r: _log(r)),
    'sd.escaleren': ('ids', lambda b, d, r: f"Geëscaleerd naar de tweede lijn. Reden: {_kort(b.get('reason'), 400)}"),
    'sd.terugnaarl1': ('id', lambda b, d, r: f"Terug naar de servicedesk (L1): {_kort(b.get('text'), 400)}"),
    'sd.langlopend': ('ids', lambda b, d, r: _log(r)),
    'sd.contact.mail': ('id', lambda b, d, r: _log(r)),
    'pf.vpn.mail': ('ticketId', lambda b, d, r: _log(r)),
    'sd.todo.nieuw': ('ticketId', lambda b, d, r: _log(r)),
    'ak.versturen': ('ticketId', lambda b, d, r: _log(r) or 'Uitleg aan medewerker verstuurd.'),
    'px.inkoop.bestel': ('ticketId', lambda b, d, r: f"Zelf besteld in Pax8 voor {_kort(b.get('companyName'), 80)}: {_kort((d or {}).get('what'), 200)}."),
    'px.inkoop.wijzig': ('ticketId', lambda b, d, r: _kort((d or {}).get('what'), 200) or 'Pax8-abonnement aangepast.'),
    'px.inkoop.opzeggen': ('ticketId', lambda b, d, r: _kort((d or {}).get('what'), 200) or 'Pax8-abonnement opgezegd.'),
    'px.inkoop.opzeg.uitvoeren': ('ticketId', lambda b, d, r: _kort((d or {}).get('what'), 400) or 'Pax8-licenties opgezegd of verlaagd.'),
    'lic.aanvragen': ('ticketId', lambda b, d, r: f"{'Telefonie' if b.get('soort') == 'telefonie' else 'Licentie'} {'opzeggen ' if int(b.get('qty') or 0) < 0 else ''}aangevraagd: {b.get('qty')} x {_kort(b.get('product'), 120)}" + (f" ({_kort(b.get('note'), 150)})" if b.get('note') else '')),
    'lic.regelen': ('ticketId', lambda b, d, r: 'Licenties en abonnementen geregeld: ' + '; '.join(f"{x['title']}{'' if x['ok'] else ' (niet gelukt)'}" for x in (d or {}).get('results') or [])),
    'lic.oppakken': ('ticketId', lambda b, d, r: f"{'Telefonie' if (d.get('request') or {}).get('soort') == 'telefonie' else 'Licentie'}{'' if (d.get('request') or {}).get('qty', 0) > 0 else ' opzegging'} in behandeling genomen: "
                     f"{abs((d.get('request') or {}).get('qty', 0))}x {(d.get('request') or {}).get('product', '')}."),
    'lic.afronden': ('ticketId', lambda b, d, r: f"{'Telefonie' if (d.get('request') or {}).get('soort') == 'telefonie' else 'Licentie'} {'besteld' if (d.get('request') or {}).get('qty', 0) > 0 else 'afgezegd'} in {'IPOne' if (d.get('request') or {}).get('soort') == 'telefonie' else 'Pax8'} en verwerkt: "
                     f"{(d.get('request') or {}).get('qty', 0):+d} {(d.get('request') or {}).get('product', '')}. {(d.get('request') or {}).get('result', '')}"),
    'lic.weg': ('ticketId', lambda b, d, r: _log(r)),
    'vr.ticket.product': ('ticketId', lambda b, d, r: _log(r) or 'Product op het ticket gezet.'),
    'vr.ticket.product.weg': ('ticketId', lambda b, d, r: _log(r) or 'Product van het ticket gehaald.'),
    'vr.bestellen': ('ticketId', lambda b, d, r: _log(r) or 'Product laten bestellen.'),
    'vr.geleverd': ('ticketId', lambda b, d, r: _log(r) or 'Product geleverd aan de klant.'),
    'vr.akkoord': ('ticketId', lambda b, d, r: _log(r)),
    'vr.bestelling.stop': ('ticketId', lambda b, d, r: _log(r)),
    'vr.afwijking.klaar': ('ticketId', lambda b, d, r: _log(r)),
    'sc.nieuw': ('ticketId', lambda b, d, r: _log(r)),
    'sc.wijzig': ('ticketId', lambda b, d, r: _log(r)),
    'sc.verwijder': ('ticketId', lambda b, d, r: _log(r)),
    'omg.servergebruiker': ('ticketId', lambda b, d, r: f"Serveraccount aangemaakt voor {b.get('firstName', '')} {b.get('lastName', '')} (gebruikersnaam {b.get('sam', '')}), "
                            f"met dezelfde rechten als {b.get('template', '')}. De inloggegevens staan in de notitie 'Inloggegevens serveraccount'."),
    'rmm.job.start': ('ticketId', lambda b, d, r: _log(r)),
    'rmm.hernoemen': ('ticketId', lambda b, d, r: _log(r)),
    'rmm.justdata': ('ticketId', lambda b, d, r: _log(r)),
    'omg.serveruitschakelen': ('ticketId', lambda b, d, r: f"Het serveraccount {b.get('sam', '')} van de medewerker die uit dienst gaat uitgeschakeld"
                               f"{' en uit alle groepen gehaald' if b.get('removeGroups') else ''}."),
    'omg.installatie': ('ticketId', lambda b, d, r: f"Programma's en instellingen op de computer {b.get('deviceName', '')} geïnstalleerd (op afstand)."),
    **{f'tel.proc.{k}': ('ticketId', lambda b, d, r: _log(r)) for k in ('start', 'm365', 'niet', 'stap', 'terug', 'stoppen', 'mail', 'besteld', 'server', 'thuis', 'vpn.weg', 'vpn.geen', 'gegevens.mail')},
    'lijst.aanvraag': ('ticketId', lambda b, d, r: _log(r) or 'Aanvraag in of uit dienst vastgelegd.'),
    'lijst.vink': ('ticketId', lambda b, d, r: _log(r) or 'Afvinklijst bijgewerkt.'),
    'adv.ticket': ('id', lambda b, d, r: 'Uitgezocht hoe het probleem op te lossen is.'),
    'adv.kennis': ('ticketId', lambda b, d, r: f"Bekende oplossing uit IT Glue bekeken: {_kort(b.get('docTitle'), 120)}" if b.get('docTitle') else 'Bekende oplossing uit IT Glue bekeken.'),
    'ig.vastleggen': ('ticketId', lambda b, d, r: f"Oplossing vastgelegd in IT Glue: {_kort(b.get('title'), 120)}"),
    'con.start': ('ticketId', lambda b, d, r: f"Op afstand gewerkt via de console op de computer {b.get('name', '')}."),
    'rmm.sessie.start': ('ticketId', lambda b, d, r: f"Op afstand meegekeken{(' op de computer ' + str(b.get('device'))) if b.get('device') else ''}."),
}


def _triage(b: dict) -> str:
    """Oppakken / toewijzen / prioriteit uit de queue in gewone taal."""
    from . import h_autotask as A
    from .h_ticket import _resnaam
    at = A._at()
    pl = at.picklists('Tickets')
    lab = lambda veld, w: next((p['label'] for p in pl.get(veld, []) if str(p['value']) == str(w)), str(w))  # noqa: E731
    delen = []
    if b.get('resourceId'):
        try:
            ik = A._ik(at)
            rid = int(str(b['resourceId']).split(':')[0])
            m = next((x for x in A.medewerkers(at) if x['key'] == str(b['resourceId'])), None)
            delen.append('Ticket opgepakt' if rid == ik['id'] and ':' not in str(b['resourceId']) else f"Toegewezen aan {m['name'] if m else _resnaam(at, rid)}")
        except ApiFout:
            delen.append('Toegewezen')
    if b.get('status') not in (None, ''):
        delen.append(f"status {lab('status', b['status'])}")
    if b.get('priority') not in (None, ''):
        delen.append(f"prioriteit {lab('priority', b['priority'])}")
    return (', '.join(delen) or 'Ticket bijgewerkt') + '.'


# Activiteiten met een echt begin en einde: de timer van het ticket gaat lopen (exacte tijd; klaar = boeken of verder werken)
ACT_TIMER = {'con.start': 'Console', 'rmm.sessie.start': 'Meekijken', 'omg.servergebruiker': 'Serveraccount', 'omg.serveruitschakelen': 'Serveraccount uitschakelen',
              'omg.installatie': 'Installatie op afstand', 'rmm.job.start': 'Datto-component', 'rmm.hernoemen': 'Computer hernoemen',
              'rmm.justdata': 'Lokaal account', 'edr.actie': 'EDR-actie', 'edr.afhandelen': 'EDR-melding afhandelen'}


_LABELS: dict[str, str] = {}   # timersleutel -> 'T... · onderwerp' (of taaknaam), zodat een nieuwe timer meteen het juiste label heeft


def _alleen(k: str, nu: float) -> None:
    """Er loopt altijd hooguit een timer: je werkt aan een ding tegelijk, dus nooit dubbele tijd. (Binnen _lk aanroepen.)"""
    for k2, w in _K.items():
        if k2 != k and w.get('run'):
            w['acc'] = float(w.get('acc') or 0) + max(0.0, nu - float(w['run']))
            w['run'], w['last'] = None, nu


def activiteit_start(tid, label: str = '', nummer: str = '', soort: str = 'ticket', titel: str = '', project=None, vooraf: float = 0) -> None:
    """Timer van het ticket (of de taak) starten of laten doorlopen: alles wat de app automatisch registreert, loopt via deze timer."""
    _klok_laad()
    k = _klok_sleutel(soort, tid)
    nu = time.time()
    lab = f'{nummer} · {titel}'.strip(' ·') if titel else _LABELS.get(k, '')
    with _lk:
        ACTIVITEIT['t'] = nu
        v = _K.get(k)
        if not v:
            v = _K[k] = {'acc': max(0.0, float(vooraf)), 'run': None, 'first': nu - max(0.0, float(vooraf)), 'label': ''}
        _alleen(k, nu)
        if not v.get('run'):
            v['run'] = nu
        v['last'] = nu
        if lab:
            v['label'] = _LABELS[k] = lab[:200]
        elif nummer and not v.get('label'):
            v['label'] = nummer
        if project:
            v['projectId'] = project
    _LABEL_GEPROBEERD.discard(k)
    _klok_bewaar()


def los(k: str, alles: bool = False) -> None:
    """Timer weg (geboekt of weggegooid) = klaar met dit ticket: koppeling bovenin los en, bij weggooien, ook het concept. Zo blijft
    nergens in de app nog 'je werkt aan ...' staan."""
    t = _ACTIEF.get('ticket')
    if t and _klok_sleutel('taak' if t.get('soort') == 'taak' else 'ticket', t['id']) == k:
        _ACTIEF['ticket'] = None
    _OPEN.pop(k, None)
    if alles:
        with _lk:
            s = _S.get(k)
            if s and not (s.get('tijd') or {}).get('id'):
                _S.pop(k, None)
        _bewaar()
        from .h_autotask import sessie_los
        sessie_los('taak' if k.startswith('taak:') else 'ticket', int(k.split(':')[-1]))


def na_actie(naam: str, b: dict, d: dict, regels: list[str]) -> bool:
    """Aangeroepen door de server na elke geslaagde actie (ook leesacties uit ACTIES, zoals advies opvragen).
    Geeft True als de actie bij een ticket hoorde (anders kan de server hem bij het gekozen ticket/de taak bovenin zetten)."""
    dicht = set()   # D3: tickets die deze actie zelf al afrondde (tijd geboekt): daar geen nieuwe timer of registratie op
    for x in (d or {}).get('closedTickets') or []:
        try:
            dicht.add(int(x))
        except (TypeError, ValueError):
            pass
    if naam in ACT_TIMER:
        tk = b.get('ticketId') or (d or {}).get('ticketId') or ((d or {}).get('session') or {}).get('ticketId')
        if tk and not b.get('noTicket'):
            try:
                if int(tk) not in dicht:
                    activiteit_start(int(tk), ACT_TIMER[naam], str(b.get('ticketNumber') or ''))
            except (TypeError, ValueError):
                pass
    reg = ACTIES.get(naam)
    if not reg:
        return False
    sleutel, fn = reg[0], reg[1]
    alleen_lopend = len(reg) > 2 and reg[2]   # correcties: alleen in een lopende registratie, starten zelf geen nieuwe tijd
    ids = _ids(b, 'id') if sleutel in ('id', 'ids') else ([b.get(sleutel)] if b.get(sleutel) else [])
    if not ids:   # ticket staat in het antwoord (bijv. een licentieaanvraag die bij een ticket hoort)
        v = (d or {}).get(sleutel) or ((d or {}).get('request') or {}).get(sleutel)
        ids = [v] if v else []
    if not ids:
        return False
    try:
        tekst = fn(b, d or {}, regels or []).strip()
    except Exception:  # noqa: BLE001
        tekst = _log(regels)
    if not tekst:
        return True
    for i in ids:
        try:
            if int(i) in dicht or (alleen_lopend and not stand(int(i))):
                continue
            # licenties aanschaffen/opzeggen is geen specialistisch werk: altijd het Level 1-tarief
            voeg(int(i), tekst, nummer=str(b.get('ticketNumber') or ''), niveau='l1' if naam.startswith(('lic.', 'px.')) else None)
        except (TypeError, ValueError):
            continue
    return True


_NIVEAU_KEUZE: dict = {}   # ticket -> 'l1'/'l2' zoals de medewerker het koos (ook als er nog geen sessie loopt)


@api('tl.niveau')
def tl_niveau(c: Ctx, b: dict) -> dict:
    """{id, niveau: 'l1'|'l2'}: de lopende registratie van dit ticket boeken als Level 1 of Level 2 (Level 2-medewerkers)."""
    _zet_auth(c)
    niv = b.get('niveau') if b.get('niveau') in ('l1', 'l2') else None
    k = str(int(b['id']))
    _NIVEAU_KEUZE[k] = niv
    with _lk:
        s = _S.get(k)
        if s:
            s['niveau'], s['niveauVast'], s['dirty'] = niv, True, True
    if s:
        _flush(s)   # meteen in Autotask (fout = melding in de interface)
    return {'session': stand(k), 'niveau': niv}


@api('tl.open')
def tl_open(c: Ctx, b: dict) -> dict:
    """Ticketvenster geopend: begin van de werksessie als er daarna binnen 20 minuten iets gebeurt."""
    if b.get('id'):
        geopend(int(b['id']))
    return {'session': stand(b.get('id'))}


@api('tl.stand')
def tl_stand(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'session': stand(b.get('id'))}


# ---------------------------------------------------------------- 'Koppel aan ticket' (bovenin de app, optioneel)
# Kiest de medewerker een ticket, dan komen alle acties in de app die zelf geen ticket hebben (bedrijven, voorraad, Datto,
# documentatie, Microsoft 365 zonder ticketbalk-keuze, ...) met tekst en tijd in dat ticket. Alleen in het geheugen (per sessie).
_ACTIEF: dict = {'ticket': None}
# Voorvoegsels van acties die gekoppeld mogen worden (geen lees- en instelacties; die komen via LEES/NIET niet hier)
KOPPEL = ('prt.', 'bd.', 'abo.', 'oa.', 'vr.', 'rmm.', 'omg.', 'doc.', 'pr.', 'sa.', 'bk.', 'dm.', 'lic.', 'sc.', 'sd.', 'mail.', 'ig.', 'kd.', 'edr.', 'un.', 'pf.', 'dt.', 'ob.', 'siem.', 'dw.', 'ak.', 'wm.', 'bl.', 'ik.', 'bp.')
NIET_KOPPELEN = ('ik.keys', 'ik.dmarc', 'ik.rapport', 'ik.uitleg', 'ik.beleid.stand', 'ik.beleid.start', 'ik.beleid.lees', 'ik.beleid.alle', 'ik.ht.lijst', 'ik.ht.get', 'ik.ht.bedrijf', 'ik.ht.website', 'ik.ht.klant', 'ik.ht.vink', 'ik.ht.logo', 'ik.ht.inky.stand', 'ik.ht.klantlijst', 'ik.ht.klantlijst.lees', 'ik.ht.pdf', 'bp.keys', 'bp.pdf', 'bp.status', 'bl.oz.lijst', 'bl.oz.voorbeeld', 'bl.oz.bekijk', 'bl.catalogus', 'bl.overzicht', 'bl.klant', 'bl.meten', 'bl.voorbeeld', 'bl.rapportcheck', 'bl.toewijzen', 'bl.accepteer', 'bl.vastleggen.lijst', 'bl.beleid', 'bl.nacht.status', 'bl.nacht.klanten', 'bl.historie', 'bl.backups', 'bl.backup', 'bl.backup.object', 'bl.sp.overzicht', 'bl.eigen.', 'bl.handmatig', 'bl.vastleggen', 'bl.rapport.', 'bl.backup.export', 'bl.nacht.nu', 'oa.lijst', 'oa.afname', 'oa.pdf', 'oa.verzend.opties', 'oa.verzending', 'omg.adusers', 'rmm.agent', 'sd.merge', 'sd.problem', 'sd.tijd', 'sd.afsluiten', 'ts.', 'sd.ticket', 'sd.snel', 'rmm.sessie', 'edr.keys', 'edr.status', 'sd.melding', 'tl.', 'dash.', 'meld.', 'bk.keys', 'at.keys', 'mail.instellingen', 'mail.test',
                 'sd.inrichting', 'kd.opslaan', 'omg.opslaan', 'omg.componenten', 'rmm.keys', 'ig.keys', 'adv.keys', 'pf.lijst', 'pf.overzicht', 'pf.ververs', 'pf.status', 'pf.job', 'pf.update.kijk', 'pf.vpn.klant', 'pf.backups', 'pf.vpn.opslaan', 'pf.vpn.tonen', 'dt.lijst', 'dt.status', 'dt.backups', 'dt.firmware.vooraf', 'dt.web', 'ob.lijst', 'ob.status', 'ob.script', 'pf.script', 'ob.lezen', 'ob.meten')


def actief() -> dict | None:
    return _ACTIEF.get('ticket')


# Pax8 bestellen/wijzigen/opzeggen zonder ticket in de aanroep: naar het gekozen ticket of de projecttaak bovenin
PX_KOPPEL = ('px.inkoop.bestel', 'px.inkoop.wijzig', 'px.inkoop.opzeggen', 'px.inkoop.opzeg.uitvoeren', 'px.inkoop.gepland.weg')


def koppel_actie(naam: str, b: dict, regels: list[str], d: dict | None = None) -> None:
    """Server: na een geslaagde actie die niet zelf bij een ticket hoort (of een ACTIES-actie zonder ticket, zoals Pax8 zonder ticketId)."""
    t = actief()
    if not t:
        return
    if naam not in PX_KOPPEL and (naam in ACTIES or not naam.startswith(KOPPEL) or naam.startswith(NIET_KOPPELEN)):
        return
    if any(b.get(k) for k in ('ticketId', 'ticket_id')):   # actie heeft al een eigen ticket
        return
    # servicedeskacties op een of meer tickets (id/ids/items) horen bij die tickets zelf, nooit bij het gekoppelde ticket
    if naam.startswith(('sd.', 'tl.', 'lic.', 'sc.')) and (b.get('id') or b.get('ids') or b.get('items')):
        return
    tekst = _log(regels)
    if naam in PX_KOPPEL and naam in ACTIES:
        try:
            tekst = ACTIES[naam][1](b, d or {}, regels or []).strip() or tekst
        except Exception:  # noqa: BLE001
            pass
    if tekst:
        soort = 'taak' if t.get('soort') == 'taak' else 'ticket'
        if naam in PX_KOPPEL:
            _px_notitie(t, soort, tekst)
        voeg(int(t['id']), tekst[:1500], nummer=str(t.get('number') or ''), soort=soort)
        activiteit_start(int(t['id']), nummer=str(t.get('number') or '') if soort == 'ticket' else '', soort=soort, titel=str(t.get('title') or ''), project=t.get('projectId'))


def _px_notitie(t: dict, soort: str, tekst: str) -> None:
    """Pax8-actie zonder eigen ticket: ook als notitie op het gekozen ticket of de projecttaak (zoals vanuit een ticket)."""
    def doe():
        try:
            from . import h_autotask as A
            A._notitie(A._at(), int(t['id']), 'Pax8', tekst[:3000], A._instellingen(), soort=soort)   # noqa: SLF001
        except Exception as e:  # noqa: BLE001 - de Pax8-actie zelf is gelukt; tijd en omschrijving staan in de registratie
            log.info('Pax8: notitie op %s %s mislukt: %s', soort, t.get('id'), e)
    threading.Thread(target=doe, daemon=True).start()


@api('tl.actief.set')
def tl_actief_set(c: Ctx, b: dict) -> dict:
    """{ticket: {id, number, title, company} | null}"""
    t = b.get('ticket')
    _ACTIEF['ticket'] = {k: t.get(k) for k in ('id', 'number', 'title', 'company', 'companyId', 'soort', 'project', 'projectId')} if isinstance(t, dict) and t.get('id') else None
    a = _ACTIEF['ticket']
    if a:
        if a.get('soort') != 'taak':
            geopend(int(a['id']))
        activiteit_start(int(a['id']), nummer=str(a.get('number') or '') if a.get('soort') != 'taak' else '', soort='taak' if a.get('soort') == 'taak' else 'ticket',
                         titel=str(a.get('title') or ''), project=a.get('projectId'))
    return tl_actief(c, {})


@api('tl.actief')
def tl_actief(c: Ctx, b: dict) -> dict:
    t = actief()
    return {'ticket': t, 'session': stand(f"taak:{t['id']}" if t and t.get('soort') == 'taak' else t['id']) if t else None}


# ---------------------------------------------------------------- timer (start / pauze / boeken) per ticket en projecttaak
# Zichtbaar in het ticket(venster), het taakvenster en bovenin. Loopt de timer (of staat hij op pauze), dan is dat de tijd die
# geboekt wordt (ook in de automatische registratie); pauzes tellen niet. Na boeken begint hij opnieuw. Lokaal bewaard (klokken.json).
KLOK_BESTAND = 'klokken.json'
_K: dict[str, dict] = {}
_k_geladen = {'b': False}


def _klok_sleutel(soort: str, i) -> str:
    return f'taak:{int(i)}' if soort == 'taak' else str(int(i))


def _klok_laad() -> None:
    if _k_geladen['b']:
        return
    _k_geladen['b'] = True
    # Keuze Justdata: de app start altijd zonder timers. Bij afsluiten vraagt de app eerst per timer: boeken of weggooien.
    # Wat er toch nog staat (app vastgelopen of hard gestopt) gaat alleen naar het logboek.
    try:
        oud = [v for v in (lokaal.lees(KLOK_BESTAND, {}) or {}).values() if isinstance(v, dict)]
        if oud:
            log.info('App gestart zonder timers; %d timer(s) van de vorige keer niet overgenomen: %s', len(oud),
                     '; '.join(f"{v.get('label') or '?'} ({round(float(v.get('acc') or 0) / 60)} min)" for v in oud)[:600])
            lokaal.schrijf(KLOK_BESTAND, {})
    except Exception:  # noqa: BLE001
        pass


def _klok_bewaar() -> None:
    try:
        with _lk:
            lokaal.schrijf(KLOK_BESTAND, dict(_K))
    except Exception:  # noqa: BLE001
        pass


def klok_sec(k: str) -> float | None:
    _klok_laad()
    v = _K.get(str(k))
    if not v:
        return None
    return float(v.get('acc') or 0) + (time.time() - v['run'] if v.get('run') else 0)


def _klok_uit(k: str) -> dict | None:
    v = _K.get(k)
    if not v:
        return None
    sec = klok_sec(k) or 0
    from .h_autotask import _afgerond
    return {'key': k, 'soort': 'taak' if k.startswith('taak:') else 'ticket', 'id': int(k.split(':')[-1]), 'running': bool(v.get('run')),
            'seconds': round(sec), 'minutes': _afgerond(max(sec / 60, 1)), 'first': v.get('first'), 'label': v.get('label') or '',
            'projectId': v.get('projectId'), 'nu': time.time(), 'last': v.get('last') or v.get('run') or v.get('first')}


def klok_reset(soort: str, i) -> None:
    _klok_laad()
    with _lk:
        _K.pop(_klok_sleutel(soort, i), None)
    _klok_bewaar()
    los(_klok_sleutel(soort, i))


def werk_einde(c: Ctx, ticket_id, sec: float, vooraf: bool) -> str:
    """Einde van meekijken of de console (D7: voor beide hetzelfde). Korter dan een minuut, vooraf liep er geen timer en er staat verder
    niets in de registratie van dit ticket: timer en concept weg (er is niets te boeken). Anders de timer op pauze: de medewerker boekt
    hem in de timerstrook. Geeft 'weg', 'pauze' of '' (er liep geen timer meer, bijv. al geboekt)."""
    try:
        k = _klok_sleutel('ticket', ticket_id)
    except (TypeError, ValueError):
        return ''
    if klok_sec(k) is None:
        return ''
    s = stand(k)
    weg = sec < 60 and not vooraf and (not s or s['count'] <= 1)
    tl_klok(c, {'soort': 'ticket', 'id': ticket_id, 'actie': 'reset' if weg else 'pauze'})
    return 'weg' if weg else 'pauze'


@api('tl.klok')
def tl_klok(c: Ctx, b: dict) -> dict:
    """{soort: 'ticket'|'taak', id, actie: 'start'|'pauze'|'stand'|'reset', label?, projectId?}"""
    _klok_laad()
    soort = 'taak' if b.get('soort') == 'taak' else 'ticket'
    k = _klok_sleutel(soort, b['id'])
    actie = b.get('actie') or 'stand'
    nu = time.time()
    with _lk:
        v = _K.get(k)
        if actie == 'start':
            ACTIVITEIT['t'] = nu
            if not v:
                v = _K[k] = {'acc': 0.0, 'run': None, 'first': nu, 'label': _LABELS.get(k, '')}   # begint altijd op nul (handelingen zijn geen tijd)
                _LABEL_GEPROBEERD.discard(k)
            _alleen(k, nu)
            if not v.get('run'):
                v['run'] = nu
            for x in ('label', 'projectId'):
                if b.get(x):
                    v[x] = b[x]
        elif actie == 'pauze' and v and v.get('run'):
            v['acc'] = float(v.get('acc') or 0) + nu - v['run']
            v['run'] = None
        elif actie == 'reset':
            _K.pop(k, None)
        if b.get('label') and _goed_label({'label': b['label']}):
            _LABELS[k] = str(b['label'])[:200]
        if actie in ('start', 'pauze') and v:
            v['last'] = nu
        if actie != 'reset' and v and b.get('label') and v.get('label') != b['label']:
            v['label'] = str(b['label'])[:200]
            if actie == 'stand':
                actie = 'label'   # wel opslaan
    if actie in ('start', 'pauze', 'reset', 'label'):
        _klok_bewaar()
        if actie == 'reset':
            los(k, True)
        s = _S.get(k)
        if s and actie in ('start', 'pauze'):
            with _lk:
                s['dirty'] = True   # tijdregel van de registratie volgt de timer
    return {'klok': _klok_uit(k), 'session': stand(k), 'actief': actief()}


def _goed_label(v: dict) -> bool:
    import re
    lab = str(v.get('label') or '').strip()
    return bool(lab) and not re.fullmatch(r'(Ticket|Projecttaak|Taak)\s*\d*', lab)


_SYNC_HB = {'t': 0.0}
ACTIVITEIT = {'t': time.time()}   # laatste muis/toets in de app (server 'activiteit')
INACTIEF = 20 * 60                # zo lang niets gedaan in de app: lopende timers op pauze (tijd telt tot de laatste activiteit)


def _meekijken_loopt() -> bool:
    try:
        from .h_rmm import _SESSIES
        from .h_console import _S as _consoles
        return any(not s.get('end') for s in _SESSIES.values()) or any(s['stand'] == 'open' and s['opdrachten'] and time.time() - s['opdrachten'][-1][0] < 600 for s in list(_consoles.values()))
    except Exception:  # noqa: BLE001
        return False


def _inactief_pauzeren(nu: float) -> list[str]:
    """Niets gedaan in de app (INACTIEF): lopende timers op pauze, tijd tot de laatste activiteit. Niet tijdens meekijken."""
    tot = ACTIVITEIT['t']
    if nu - tot < INACTIEF or _meekijken_loopt():
        return []
    gepauzeerd = []
    with _lk:
        for k, v in _K.items():
            if v.get('run'):
                v['acc'] = float(v.get('acc') or 0) + max(0.0, tot - float(v['run']))
                v['run'] = None
                v['last'] = tot
                gepauzeerd.append(v.get('label') or k)
    if gepauzeerd:
        _klok_bewaar()
        log.info('Timers gepauzeerd na %d min zonder activiteit: %d', INACTIEF // 60, len(gepauzeerd))
    return gepauzeerd
_LABEL_GEPROBEERD: set = set()
_LABEL_BEZIG = {'b': False}


def _labels_aanvullen(ks: list[str]) -> None:
    """Timers zonder (goed) label: ticketnummer + onderwerp of de taaknaam uit Autotask. Eén poging per timer per sessie, in een
    eigen draad en als achtergrondwerk (Autotask laat maar een paar verzoeken tegelijk toe: dit mag een klik nooit ophouden)."""
    todo = [k for k in ks if k not in _LABEL_GEPROBEERD and _K.get(k) and not _goed_label(_K[k])]
    if not todo or _LABEL_BEZIG['b']:
        return
    _LABEL_BEZIG['b'] = True
    _LABEL_GEPROBEERD.update(todo)

    def werk():
        try:
            from .clients import achtergrond
            with achtergrond():
                _labels_ophalen(todo)
        finally:
            _LABEL_BEZIG['b'] = False
    threading.Thread(target=werk, daemon=True, name='timerlabels').start()


def _labels_ophalen(ks: list[str]) -> None:
    from . import h_autotask as A
    if not A._sleutel():
        return
    gedaan = 0
    for k in ks:
        v = _K.get(k)
        if not v or _goed_label(v):
            continue
        gedaan += 1
        try:
            at = A._at()
            if k.startswith('taak:'):
                t = at.req('GET', f"Tasks/{int(k.split(':')[1])}").get('item') or {}
                lab = t.get('title') or ''
                if t.get('projectID'):
                    v.setdefault('projectId', t['projectID'])
            else:
                t = at.req('GET', f'Tickets/{int(k)}').get('item') or {}
                lab = f"{t.get('ticketNumber') or ''} · {t.get('title') or ''}".strip(' ·')
            if lab:
                v['label'] = _LABELS[k] = lab[:200]
        except Exception as e:  # noqa: BLE001
            log.info('Timerlabel %s: %s', k, e)
    if gedaan:
        _klok_bewaar()


@api('tl.klokken')
def tl_klokken(c: Ctx, b: dict) -> dict:
    """Alle timers (voor de balk bovenin): lopend en op pauze."""
    _zet_auth(c)
    _klok_laad()
    nu = time.time()
    idle = _inactief_pauzeren(nu)
    with _lk:
        ks = list(_K)
        for v in _K.values():
            if v.get('run'):
                v['hb'] = nu
    if any(_K[k].get('run') for k in ks if k in _K) and nu - _SYNC_HB['t'] > 60:   # hooguit eens per minuut naar schijf
        _SYNC_HB['t'] = nu
        _klok_bewaar()
    _labels_aanvullen(ks)
    return {'actief': actief(), 'klokken': [x for x in (_klok_uit(k) for k in ks) if x], 'nu': time.time(), 'idlePaused': idle, 'idleMin': INACTIEF // 60}


AFSLUITEN = {'vraag': 0.0, 'ok': False, 'poll': 0.0, 'gepauzeerd': []}


def afsluiten_vragen() -> bool:
    """Hoofdvenster wil dicht (GUI-draad, moet snel zijn). True = tegenhouden: de app vraagt eerst per timer boeken of weggooien.
    Nooit tegenhouden als de interface niet meer vraagt (vastgelopen) of als het afsluiten al bevestigd is."""
    if AFSLUITEN['ok'] or time.time() - AFSLUITEN['poll'] > 6:
        return False
    _klok_laad()
    with _lk:
        open_ = [k for k in _K if (klok_sec(k) or 0) >= 60]
        lopend = [k for k, v in _K.items() if v.get('run')]
    if not open_:
        return False
    if lopend:
        AFSLUITEN['gepauzeerd'] = lopend
    pauzeer_alles()
    AFSLUITEN['vraag'] = time.time()
    return True


def pauzeer_alles() -> None:
    """App gaat dicht: lopende timers op pauze (de tijd blijft als concept bewaard)."""
    _klok_laad()
    nu = time.time()
    with _lk:
        for v in _K.values():
            if v.get('run'):
                v['acc'] = float(v.get('acc') or 0) + nu - v['run']
                v['run'] = None
    _klok_bewaar()

