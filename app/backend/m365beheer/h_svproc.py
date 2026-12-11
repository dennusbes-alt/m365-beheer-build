"""Vaste procedure in dienst / uit dienst bij klanten met een server, en de korte versie voor klanten zonder server (v2.135, 'tel.proc.').

Bouwt voort op h_telproc (zelfde opslag, kaart op het ticket, stap Microsoft 365 en de rem op afronden). Een procedure heeft een variant:
- tel    Microsoft 365, telefonie (h_telproc, klanten in T.KLANTEN)
- server in dienst: Microsoft 365, serveraccount, thuiswerken (mag overgeslagen), gegevens mailen; uit dienst: Microsoft 365, serveraccount, VPN
- m365   alle andere klanten: Microsoft 365 en bij in dienst de gegevens mailen. Wordt aangeboden, niet verplicht zolang niemand hem start.

Wachtwoorden staan alleen in de interne notities 'Inloggegevens ...' op het ticket (h_inlog), nooit in de procedure, de gedeelde opslag of het
logboek. De stap 'gegevens' leest ze daaruit, zodat de medewerker alleen nog een tekstje typt. Die mail gaat altijd apart van de mail met het
VPN-bestand (h_vpnmail): wie een van de twee onderschept, kan er nog niets mee.
Synchroniseert de server met Microsoft 365 (Entra Connect), dan gaat het serveraccount voor: het Microsoft-account ontstaat daar vanzelf uit.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from datetime import datetime

from . import h_telproc as T
from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
# SHA-256 van het eerste woord, of van de eerste twee woorden, van de bedrijfsnaam ('en' telt niet mee): geen klantnamen in de code
SERVER = {'32a6582dbbc37aab52cc2c11c4d4410c5165e125c1f2eab7d1165b60063a33ea',
          'ce52ae67649162f4bd6bfdd6cd161ddbcd1714b47a185466ca824e9d59258ba7',
          'c18da4dad2bdd98164a11ff7f4eef531a2f64a46fbaa7b89bf3a7b3083a001f6',
          'b262949c3e260542b7a7fb2a89c75b150c732d6cc6abe099285a43cc4647f2e6',
          'b6bae2530bc96cd733483944be388c77c37e9fe805ec2c6f74a80ee0f47afe41',
          '286cf2731b3cbc9893e4182db5efbb14efd1f181e69f518e4b99dc1025096d2a'}
EIGEN_KNOP = {'server': 'serveraccount', 'thuis': 'thuiswerken', 'vpn': 'VPN-gebruiker', 'gegevens': 'inloggegevens'}
JOB_MAX = 30 * 60   # s: zo lang blijft de app kijken of Datto het serveraccount heeft verwerkt
JOB_STAP = 4        # s tussen twee keer kijken; na vijf minuten rustiger (RUSTIG)
RUSTIG = 12
GEEN_ANTWOORD = 'De server gaf binnen een half uur geen antwoord. Kijk in Datto RMM of de server online is.'
_VOLGT: set[str] = set()   # opdrachten die deze app zelf volgt
_ONLINE: dict = {}


def variant(naam: str) -> str:
    """'tel' of 'server' bij een klant met een vaste procedure, anders leeg."""
    if T.geldt(naam):
        return 'tel'
    w = [x for x in re.split(r'[^a-z0-9]+', str(naam or '').strip().lower()) if x and x != 'en']
    return 'server' if any(hashlib.sha256(' '.join(w[:n]).encode()).hexdigest() in SERVER for n in (1, 2) if len(w) >= n) else ''


def van(r: dict) -> str:
    return r.get('variant') or 'tel'   # procedures van voor v2.135


def wat(v: str) -> str:
    return {'tel': 'Microsoft 365 en telefonie', 'server': 'Microsoft 365, serveraccount en thuiswerken'}.get(v, 'Microsoft 365')


def synct(company_id) -> bool:
    try:
        from .h_omgevingen import voor_bedrijf
        return bool((voor_bedrijf(company_id).get('server') or {}).get('sync'))
    except Exception:  # noqa: BLE001 - zonder klantomgeving de gewone volgorde
        return False


# ---------------------------------------------------------------- De onderdelen (kaart) en de stappen
def fasen(v: str, soort: str, sync: bool = False) -> list[dict]:
    """De onderdelen in volgorde: {deel, titel, icoon, tekst}."""
    uit = soort == 'uit'
    m = {'deel': 'm365', 'titel': 'Microsoft 365', 'icoon': 'm365', 'tekst': 'Blokkeren, licentie eraf en opzeggen in Pax8' if uit else 'Licentie vrij of aanvragen, account en e-mailadres'}
    if v == 'tel':
        return [{**m, 'tekst': 'Blokkeren, postvak gedeeld maken, licenties eraf' if uit else 'Account, licentie en e-mailadres'},
                {'deel': 'tel', 'titel': 'Telefonie', 'icoon': 'tel', 'tekst': 'Kan na Microsoft 365: extensie vrijmaken' if uit else 'Kan zodra het e-mailadres bestaat'}]
    mail = {'deel': 'mail', 'titel': 'Gegevens mailen', 'icoon': 'mail', 'tekst': 'Gebruikersnamen en wachtwoorden naar de contactpersoon'}
    if v != 'server':
        return [m] if uit else [m, mail]
    s = {'deel': 'server', 'titel': 'Serveraccount', 'icoon': 'server', 'tekst': 'Account op de server uitschakelen' if uit else 'Account op de server, als kopie van een collega'}
    rest = [{'deel': 'vpn', 'titel': 'VPN-gebruiker', 'icoon': 'thuis', 'tekst': 'Verwijderen, als de medewerker er een heeft'}] if uit else \
        [{'deel': 'thuis', 'titel': 'Thuiswerken', 'icoon': 'thuis', 'tekst': 'Alleen als het nodig is: VPN en verbinding met de server'}, mail]
    return [*([s, m] if sync else [m, s]), *rest]


def _m365(r: dict) -> dict:
    n, uit = r['naam'] or 'de medewerker', r['soort'] == 'uit'
    if uit:
        u = ['Klik op de knop hieronder. Kies welke licentie eraf kan; de app geeft de opzegging in Pax8 door.', 'Daarna opent het scherm Medewerker uit dienst, met de medewerker al gekozen. Klik daar op Uit dienst melden.',
             'De app controleert het resultaat en de volgende stap gaat open.' if van(r) == 'server' else 'De app controleert het resultaat.']
        return {'key': 'm365', 'deel': 'm365', 'titel': f'Zet {n} uit dienst in Microsoft 365 en zeg de licentie op', 'uitleg': u,
                'let_op': 'Sla deze stap niet over: zonder blokkering kan de medewerker nog bij e-mail en bestanden, en de licentie loopt door.'}
    if r.get('sync'):
        u = ['Deze klant synchroniseert de server met Microsoft 365: het account verschijnt vanzelf, meestal binnen een half uur na het serveraccount.',
             'Maak dus geen tweede account aan. Wijs in Microsoft 365 wel de licentie toe; is er geen vrij, vraag hem dan aan op dit ticket.', 'Vul hieronder het e-mailadres in en klik op Controleren.']
    else:
        u = ['Klik op de knop hieronder. De app vraagt eerst of er een licentie vrij is. Zo niet, dan vraag je de juiste licentie meteen aan (Pax8).',
             'Daarna opent het scherm Nieuwe gebruiker, al ingevuld. Kies de licentie en de groepen en klik op Gebruiker aanmaken.', 'De app controleert of het e-mailadres werkt en bewaart de inloggegevens op dit ticket.']
    return {'key': 'm365', 'deel': 'm365', 'titel': f'Maak {n} aan in Microsoft 365', 'uitleg': u}


def stappen(r: dict) -> list[dict]:
    n, uit = r['naam'] or 'de medewerker', r['soort'] == 'uit'
    alle = {'m365': _m365(r)}
    if uit:
        alle['server'] = {'key': 'server', 'titel': f'Schakel het serveraccount van {n} uit',
                          'uitleg': ['Klik op de knop en kies het account van de medewerker. De app doet het werk op de server.',
                                     'Het account wordt uitgeschakeld met een nieuw wachtwoord, niet verwijderd. Het is dus terug te draaien.', 'De stap gaat vanzelf af zodra de server klaar is.']}
        alle['vpn'] = {'key': 'vpn', 'titel': f'Verwijder de VPN-gebruiker van {n}', 'uitleg': ['De app kijkt op de firewall van de klant of er een VPN-gebruiker is voor deze medewerker.']}
    else:
        alle['server'] = {'key': 'server', 'titel': f'Maak het serveraccount van {n} aan',
                          'uitleg': ['Klik op de knop en kies een collega met hetzelfde werk. Het nieuwe account krijgt dezelfde rechten en mappen.', 'De app maakt het account op de server en bewaart gebruikersnaam en wachtwoord op dit ticket.',
                                     'De stap gaat vanzelf af zodra de server klaar is, meestal binnen een paar minuten.']}
        alle['thuis'] = {'key': 'thuis', 'titel': f'Gaat {n} ook thuiswerken?',
                         'uitleg': ['Ja, bijvoorbeeld met een laptop van de werkgever: de app maakt een VPN-gebruiker en mailt het VPN-bestand, de verbinding met de server en een handleiding in PDF naar de contactpersoon.',
                                    'Nee, of nog niet bekend: sla deze stap over. Het kan later altijd nog vanuit een ticket.']}
        alle['mail'] = {'key': 'gegevens', 'titel': 'Mail de inloggegevens naar de contactpersoon',
                        'uitleg': ['Alle gebruikersnamen en wachtwoorden van dit ticket staan al klaar. Controleer ze, typ er eventueel iets bij en verstuur.']}
    return [{**alle[f['deel']], 'deel': f['deel']} for f in fasen(van(r), r['soort'], bool(r.get('sync')))]


def stand_server(r: dict, st: list[dict], nu: str) -> tuple[str, str]:
    """(naast, nu): zolang de server bezig is, is de volgende stap (VPN, thuiswerken) ook open. Ging het mis, dan staat de server voorop
    en blijft de andere stap open: die kan al half gedaan zijn."""
    open_ = [s['key'] for s in st if not s['klaar']]
    sv = r.get('server') or {}
    if len(open_) < 2 or open_[1] not in ('vpn', 'thuis') or not (sv.get('bezig') or sv.get('fout')):
        return '', nu
    return ('server', open_[1]) if (sv.get('bezig') or 0) > time.time() - JOB_MAX else (open_[1], 'server')


def server_beeld(sv: dict, t: float) -> dict:
    begin = sv.get('bezig') or 0
    bezig = begin > t - JOB_MAX
    return {**sv, 'bezig': bezig, 'sec': int(t - begin) if bezig else 0, 'fout': sv.get('fout') or (GEEN_ANTWOORD if begin and not bezig else '')}


def stand_fasen(r: dict, st: list[dict], naast: str = '', nu_stap: str = '') -> list[dict]:
    """De onderdelen met hun stand voor de kaart: af, nu of slot."""
    f, uit, nu = fasen(van(r), r['soort'], bool(r.get('sync'))), [], False
    beide = {naast, nu_stap} if naast else set()
    kort = lambda s: f'{s[8:10]}-{s[5:7]} {s[11:16]}' if s else ''  # noqa: E731
    for x in f:
        s = [y for y in st if y['deel'] == x['deel']]
        n = sum(1 for y in s if y['klaar'])
        af = (bool(s) and n == len(s) and (x['deel'] != 'tel' or r['status'] == 'klaar')) or (r['status'] == 'klaar')
        tekst = x['tekst']
        if af:
            k = s[-1]['klaar'] if s else None
            tekst = 'Niet nodig' if x['deel'] == 'thuis' and (r.get('thuis') or {}).get('nee') else f"Klaar: {k['by']}, {kort(k['at'])}" if k else 'Klaar'
        elif not nu:
            bezig = (r.get('m365') or {}).get('bezig') if x['deel'] == 'm365' else (r.get('server') or {}).get('bezig') if x['deel'] == 'server' else 0
            tekst = ('De server is ermee bezig...' if x['deel'] == 'server' else 'De app controleert of het klopt...') if (bezig or 0) > time.time() - (300 if x['deel'] == 'm365' else JOB_MAX) else f"{n} stap{'' if n == 1 else 'pen'} gedaan" if n else x['tekst'] if x['deel'] != 'tel' else 'Nu aan de beurt'
        uit.append({**x, 'tekst': tekst, 'stand': 'af' if af else 'slot' if nu and x['deel'] not in beide else 'nu'})
        nu = nu or not af
    return uit


def samenvatting(r: dict) -> list[str]:
    """Regels voor de notitie op het ticket als alles klaar is (nooit wachtwoorden)."""
    uit, s, t, v = [], r.get('server') or {}, r.get('thuis') or {}, r.get('vpn') or {}
    if 'server' in r['klaar']:
        uit.append(f"Serveraccount: {s.get('sam') or 'nagekeken'}" + (' uitgeschakeld' if r['soort'] == 'uit' and s.get('sam') else '') + (f" ({s['hand']})" if s.get('hand') else ''))
    if 'thuis' in r['klaar']:
        uit.append(f"Thuiswerken: {t['nee']}" if t.get('nee') else f"Thuiswerken: VPN-gebruiker {t.get('user', '')}, bestanden gemaild aan {t.get('aan', '')}")
    if 'vpn' in r['klaar']:
        uit.append(f"VPN: {v.get('tekst', '')}")
    if r.get('gegevens'):
        uit.append(f"Inloggegevens: {r['gegevens']}")
    return uit


def _open(rid: str, tid, stap: str) -> dict:
    """De lopende procedure, als deze stap aan de beurt is."""
    r = T._run(T._lees(True), rid, tid)
    x = T._beeld(r, None)
    if stap not in (x['nu'], x['naast'] or x['nu']):
        raise ApiFout('Deze stap is al gedaan of nog niet aan de beurt (misschien door een collega). Het overzicht is bijgewerkt.')
    return r


def _bewaar(rid: str, stap: str, veld: str, w: dict) -> None:
    with T._lock:
        d = T._lees(True)
        r = next((x for x in d['runs'] if x['id'] == rid and x['status'] == 'open' and stap not in x['klaar']), None)
        if r:
            r[veld] = {**(r.get(veld) or {}), **w}
            T._schrijf(d)


# ---------------------------------------------------------------- Serveraccount
def server_gestart(c: Ctx, rid: str, ticket_id, sam: str, job_uid: str, device: str = '', naam: str = '') -> None:
    """Vanuit h_omgevingen: de Datto-job loopt. Op de achtergrond kijken tot hij klaar is en dan de stap afronden."""
    if not rid:
        return
    _bewaar(rid, 'server', 'server', {'sam': sam, 'bezig': time.time(), 'fout': '', 'job': job_uid, 'device': device, 'dc': naam})
    _VOLGT.add(job_uid)
    threading.Thread(target=achtergrond_fn(lambda: _volg_job(c, rid, ticket_id, sam, job_uid)), daemon=True, name='procedure-server').start()


def _volg_job(c: Ctx, rid: str, ticket_id, sam: str, job_uid: str) -> None:
    begin = time.time()
    try:
        while time.time() < begin + JOB_MAX:
            time.sleep(JOB_STAP if time.time() < begin + 300 else RUSTIG)
            try:
                if _verwerk(c, rid, ticket_id, sam, job_uid):
                    log.info('Procedure, serveraccount: uitslag van Datto na %d s', time.time() - begin)
                    return None
            except Exception as e:  # noqa: BLE001 - Datto of de opslag even niet bereikbaar
                log.info('Procedure, serveraccount volgen: %s', str(e)[:160])
        return _bewaar(rid, 'server', 'server', {'bezig': 0, 'fout': GEEN_ANTWOORD})
    finally:
        _VOLGT.discard(job_uid)


def _verwerk(c: Ctx, rid: str, ticket_id, sam: str, job_uid: str) -> bool:
    """Een keer kijken bij Datto; is de opdracht klaar, dan de stap afronden (of de fout bewaren). True = er valt niets meer te volgen."""
    from . import h_omgevingen as O
    j = (O.omg_job(c, {'jobs': [{'uid': job_uid}]}).get('jobs') or [{}])[0]
    if not j.get('done'):
        return False
    if j.get('ok') is False or j.get('status') in ('expired', 'failed'):
        regels = [x.strip() for x in str(j.get('output') or '').splitlines() if x.strip() and not x.strip().startswith('{')]
        _bewaar(rid, 'server', 'server', {'bezig': 0, 'fout': (next((x for x in regels if x.startswith('FOUT')), '') or (regels or ['De server gaf een fout.'])[-1])[:300]})
        return True
    if j.get('ok') is not True:   # Datto noemt de opdracht klaar, maar de uitslag is er nog niet: nooit 'uitgeschakeld' melden zonder bewijs
        return False
    r = next((x for x in T._lees(True)['runs'] if x['id'] == rid), {})
    if r.get('status') != 'open' or 'server' in r['klaar']:   # een collega was eerder, of de procedure is gestopt
        return True
    T._rond_stap_af(c, {'id': rid, 'ticketId': ticket_id, 'stap': 'server'}, {'server': {'sam': sam, 'bezig': 0, 'fout': ''}})
    return True


def _online(uid: str) -> dict | None:
    """Is de server volgens Datto RMM online? Halve minuut onthouden; None = niet te zeggen."""
    from . import h_rmm as R
    al = _ONLINE.get(uid)
    if al and time.time() - al[0] < 30:
        return al[1]
    try:
        d = R._vorm(R._req('GET', f'/api/v2/device/{uid}'))
        w = {'name': d['name'], 'online': d['online'], 'seen': R._laatst(d['lastSeen'])}
    except Exception as e:  # noqa: BLE001 - alleen extra uitleg op het scherm
        log.info('Procedure, server online: %s', str(e)[:160])
        w = None
    _ONLINE[uid] = (time.time(), w)
    return w


@api('tel.proc.server.kijk')
def server_kijk(c: Ctx, b: dict) -> dict:
    """{id, ticketId}: de stand nu. Is de app die de opdracht gaf intussen gestopt, dan neemt deze app het volgen over."""
    _zet_auth(c)
    from . import h_omgevingen as O

    def lees() -> dict:
        r = next((x for x in T._lees(True)['runs'] if x['id'] == b['id'] and x['ticketId'] == int(b['ticketId'])), None)
        if not r:
            raise ApiFout('Deze procedure bestaat niet meer. Open het ticket opnieuw.')
        return r
    r = lees()
    sv = r.get('server') or {}
    begin = sv.get('bezig') or 0
    loopt = r['status'] == 'open' and 'server' not in r['klaar'] and begin > time.time() - JOB_MAX
    if not loopt:
        return {'run': T._beeld(r, None), 'dc': None}
    uid = sv.get('device') or ((O.voor_bedrijf(r['companyId']).get('server') or {}).get('deviceUid') or '')
    if uid and sv.get('job') and sv['job'] not in _VOLGT and time.time() - begin > 45:
        O._JOBS.setdefault(sv['job'], {'device': uid})
        try:
            if _verwerk(c, r['id'], r['ticketId'], sv.get('sam') or '', sv['job']):
                r = lees()
        except ApiFout as e:   # volgende keer weer
            log.info('Procedure, serveraccount overnemen: %s', str(e)[:160])
    return {'run': T._beeld(r, None), 'dc': _online(uid) if uid else None}


@api('tel.proc.server')
def server(c: Ctx, b: dict) -> dict:
    """{id, ticketId, sam?, hoe}: het serveraccount is buiten de app geregeld, of is er niet; hoe = toelichting voor op het ticket."""
    _zet_auth(c)
    sam, hoe = str(b.get('sam') or '').strip()[:64], re.sub(r'\s+', ' ', str(b.get('hoe') or '')).strip()
    if len(hoe) < 8:
        raise ApiFout('Schrijf kort hoe het serveraccount is geregeld, of waarom het niet nodig is.')
    r = _open(b['id'], b.get('ticketId'), 'server')
    return T._rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'server'}, {'server': {'sam': sam, 'hand': hoe[:200], 'bezig': 0, 'fout': ''}})


# ---------------------------------------------------------------- Thuiswerken
def thuis_klaar(c: Ctx, rid: str, ticket_id: int, user: str, aan: str) -> None:
    """Vanuit h_vpnmail: VPN-gebruiker gemaakt en de bestanden zijn gemaild."""
    try:
        T._rond_stap_af(c, {'id': rid, 'ticketId': ticket_id, 'stap': 'thuis'}, {'thuis': {'user': user, 'aan': aan}})
    except ApiFout as e:
        log.info('Procedure, stap thuiswerken: %s', str(e)[:160])


@api('tel.proc.thuis')
def thuis(c: Ctx, b: dict) -> dict:
    """{id, ticketId, reden?}: thuiswerken is (nu) niet nodig."""
    _zet_auth(c)
    reden = re.sub(r'\s+', ' ', str(b.get('reden') or '')).strip()[:200] or 'niet nodig'
    return T._rond_stap_af(c, {'id': b['id'], 'ticketId': b.get('ticketId'), 'stap': 'thuis'}, {'thuis': {'nee': reden}})


# ---------------------------------------------------------------- Uit dienst: VPN-gebruiker
def _woorden(s) -> set:
    return {y for y in re.findall(r'[a-z0-9]+', str(s or '').lower()) if len(y) > 2 and y not in ('van', 'den', 'der', 'het')}


def _past(u: dict, r: dict) -> bool:
    """Hoort deze VPN-gebruiker bij de medewerker? Op de naam in de omschrijving, het serveraccount, het e-mailadres of een gebruikelijke schrijfwijze."""
    d = [x for x in re.findall(r'[a-z0-9]+', r['naam'].lower())]
    kaal = lambda s: re.sub(r'[^a-z0-9]', '', str(s or '').lower())  # noqa: E731
    namen = {kaal(x) for x in (r['naam'], (r.get('server') or {}).get('sam'), str(r.get('email') or '').split('@')[0]) if x}
    if d:
        namen |= {d[0][0] + ''.join(d[1:]), d[0][0] + d[-1], d[0] + d[-1], d[0] + d[-1][0]} if len(d) > 1 else {d[0]}
    w = _woorden(r['naam'])
    return kaal(u.get('name')) in namen or (bool(w) and len(w & _woorden(u.get('descr'))) >= min(2, len(w)))


@api('tel.proc.vpn')
def vpn(c: Ctx, b: dict) -> dict:
    """{id, ticketId, vers?}: VPN-gebruikers op de firewall(s) van deze klant, met wie er bij de medewerker past. Leest de firewall zo nodig opnieuw uit."""
    from . import h_pfsense as P
    from .h_vpnmail import _voor_klant
    _zet_auth(c)
    r = T._run(T._lees(), b['id'], b.get('ticketId'))
    uit = []
    for f in _voor_klant(r['companyId'], r['company']):
        x = P.pf_status(c, {'id': f['id'], 'vers': b.get('vers')})
        st, job = x.get('stand'), x.get('job') or {}
        users = [u for u in (st or {}).get('users') or [] if u.get('name') != 'admin' and u.get('scope') != 'system']
        uit.append({'id': f['id'], 'name': f.get('name'), 'busy': bool(x.get('busy')), 'known': bool(st), 'at': (st or {}).get('ts'), 'error': job.get('error') if job.get('state') == 'fout' else '',
                    'users': [{'id': u['id'], 'name': u['name'], 'descr': u.get('descr') or '', 'disabled': bool(u.get('disabled')), 'match': _past(u, r)} for u in users]})
    return {'firewalls': uit}


@api('tel.proc.vpn.weg')
def vpn_weg(c: Ctx, b: dict) -> dict:
    """{id, ticketId, fw, namen: [..]}: deze VPN-gebruiker(s) met certificaat verwijderen; daarna is de stap af. Geeft de job (pf.job)."""
    from . import h_pfsense as P
    from .h_vpnmail import _voor_klant
    _zet_auth(c)
    r = _open(b['id'], b.get('ticketId'), 'vpn')
    fw = next((f for f in _voor_klant(r['companyId'], r['company']) if f['id'] == b.get('fw')), None)
    if not fw:
        raise ApiFout('Deze firewall hoort niet bij de klant van het ticket.')
    namen = [str(x) for x in b.get('namen') or []][:5]
    per = {u['name']: u['id'] for u in (P._stand(fw['id']) or {}).get('users') or []}
    if not namen or any(x not in per for x in namen):
        raise ApiFout('Deze VPN-gebruiker staat niet meer op de firewall. Vernieuw de lijst.')
    job = P.pf_actie(c, {'id': fw['id'], 'soort': 'vpn.weg', 'items': [per[x] for x in namen], 'labels': namen})['job']

    def wacht() -> None:
        while P._JOBS.get(job, {}).get('state') == 'wacht':
            time.sleep(1)
        j = P._JOBS.get(job) or {}
        if j.get('state') != 'klaar' or (j.get('uitkomst') or {}).get('failed'):
            return   # de interface toont de fout; de stap blijft open
        try:
            T._rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'vpn'}, {'vpn': {'weg': namen, 'tekst': f"{', '.join(namen)} verwijderd van {fw.get('name')}"}})
        except ApiFout as e:
            log.info('Procedure, stap VPN: %s', str(e)[:160])
    threading.Thread(target=achtergrond_fn(wacht), daemon=True, name='procedure-vpn').start()
    return {'job': job}


@api('tel.proc.vpn.geen')
def vpn_geen(c: Ctx, b: dict) -> dict:
    """{id, ticketId, reden?}: er is geen VPN-gebruiker. Ziet de app er wel een die past, of kent hij de firewall niet, dan is een reden nodig."""
    _zet_auth(c)
    r = _open(b['id'], b.get('ticketId'), 'vpn')
    reden = re.sub(r'\s+', ' ', str(b.get('reden') or '')).strip()[:200]
    fws = vpn(c, {'id': r['id'], 'ticketId': r['ticketId']})['firewalls']
    if len(reden) < 8 and (not fws or any(not f['known'] or any(u['match'] for u in f['users']) for f in fws)):
        raise ApiFout('Schrijf kort hoe je hebt gecontroleerd dat er geen VPN-gebruiker weg hoeft.')
    return T._rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'vpn'}, {'vpn': {'tekst': reden or 'de medewerker had geen VPN-gebruiker (nagekeken op de firewall)'}})


# ---------------------------------------------------------------- In dienst: alle gegevens in een mail
SOORT = (('vpn', 'VPN voor thuiswerken', re.compile(r'^Inloggegevens VPN', re.I)), ('server', 'Server', re.compile(r'^Inloggegevens server', re.I)), ('m365', 'Microsoft 365', re.compile(r'^Inloggegevens', re.I)))


def lees_notitie(titel: str, tekst: str) -> dict | None:
    """Notitie 'Inloggegevens ...: naam' -> {soort, titel, naam, gebruiker, wachtwoord, wijzigen}"""
    s = next((x for x in SOORT if x[2].match(str(titel or ''))), None)
    v = lambda p: (re.search(rf'^[ \t]*{p}:[ \t]*(.+?)[ \t]*$', str(tekst or ''), re.M | re.I) or [None, ''])[1]  # noqa: E731
    if not s or not v('Gebruikersnaam'):
        return None
    return {'soort': s[0], 'titel': s[1], 'naam': v('Naam') or str(titel).split(':', 1)[-1].strip(), 'gebruiker': re.sub(r'\s*\(of .*\)$', '', v('Gebruikersnaam')),
            'wachtwoord': v('(?:Tijdelijk )?wachtwoord'), 'wijzigen': bool(re.search(r'moet het wachtwoord worden gewijzigd', str(tekst or ''), re.I))}


@api('tel.proc.gegevens')
def gegevens(c: Ctx, b: dict) -> dict:
    """{id, ticketId}: inloggegevens van deze medewerker uit de interne notities op het ticket (de nieuwste per soort)."""
    from . import h_autotask as A
    _zet_auth(c)
    r = T._run(T._lees(), b['id'], b.get('ticketId'))
    n = A._at().query('TicketNotes', [{'op': 'eq', 'field': 'ticketID', 'value': int(r['ticketId'])}, {'op': 'beginsWith', 'field': 'title', 'value': 'Inloggegevens'}], ['id', 'title', 'description'], 100)
    per = {}
    for x in sorted(n, key=lambda x: x['id']):
        g = lees_notitie(x.get('title'), x.get('description'))
        if g and (T._lijkt_op(g['naam'], r['naam']) or (g['soort'] == 'vpn' and g['gebruiker'] == (r.get('thuis') or {}).get('user')) or (g['soort'] == 'server' and g['gebruiker'] == (r.get('server') or {}).get('sam'))):
            per[g['soort']] = g
    verwacht = ['m365'] + (['server'] if 'server' in r['klaar'] else []) + (['vpn'] if (r.get('thuis') or {}).get('user') else [])
    leeg = {'m365': {'titel': 'Microsoft 365', 'gebruiker': r.get('email') or ''}, 'server': {'titel': 'Server', 'gebruiker': (r.get('server') or {}).get('sam') or ''},
            'vpn': {'titel': 'VPN voor thuiswerken', 'gebruiker': (r.get('thuis') or {}).get('user') or ''}}
    return {'blokken': [per.get(s) or {'soort': s, 'wachtwoord': '', 'wijzigen': False, 'naam': r['naam'], **leeg[s]} for s in ('m365', 'server', 'vpn') if s in per or s in verwacht]}


@api('tel.proc.gegevens.mail')
def gegevens_mail(c: Ctx, b: dict) -> dict:
    """{id, ticketId, contactId, tekst?, blokken: [{soort, gebruiker, wachtwoord, wijzigen}]} of {anders}: mailen en de stap afronden."""
    from . import h_autotask as A
    from . import h_mail as M
    from .h_vpnmail import _contact
    _zet_auth(c)
    r = _open(b['id'], b.get('ticketId'), 'gegevens')
    klaar = lambda hoe: T._rond_stap_af(c, {'id': r['id'], 'ticketId': r['ticketId'], 'stap': 'gegevens'}, {'gegevens': hoe})  # noqa: E731
    if b.get('anders') is not None:
        hoe = re.sub(r'\s+', ' ', str(b['anders'])).strip()
        if len(hoe) < 5:
            raise ApiFout('Vul in hoe en aan wie je de gegevens hebt gegeven.')
        return klaar(hoe[:200])
    if not b.get('contactId'):
        raise ApiFout('Kies naar welke contactpersoon de gegevens gaan.')
    titels = {k: t for k, t, _ in SOORT}
    regels, wijzigen, vpn_ = [], False, False
    for x in b.get('blokken') or []:
        s, g, w = x.get('soort'), str(x.get('gebruiker') or '').strip()[:120], str(x.get('wachtwoord') or '').strip()[:120]
        if s not in titels:
            continue
        if not g or not w:
            raise ApiFout(f'Vul bij {titels[s]} de gebruikersnaam en het wachtwoord in, of laat dit onderdeel weg.')
        regels += [(f'{titels[s]}: gebruikersnaam', g), (f'{titels[s]}: wachtwoord', w)]
        wijzigen, vpn_ = wijzigen or bool(x.get('wijzigen')), vpn_ or s == 'vpn'
    if not regels:
        raise ApiFout('Kies minstens een onderdeel om te mailen.')
    ct = _contact(A._at(), b['contactId'])
    if str(ct['companyId']) != str(r['companyId']):
        raise ApiFout(f"{ct['naam']} is geen contactpersoon van {r['company']}.")
    tekst = str(b.get('tekst') or '').strip()[:3000]
    uitleg = (['Bij de eerste keer aanmelden bij Microsoft 365 en de server vraagt het systeem om een eigen wachtwoord te kiezen.'] if wijzigen else []) \
        + (['De bestanden en de handleiding voor thuiswerken staan in een aparte e-mail.'] if vpn_ else []) + ['Geef deze gegevens alleen aan de medewerker zelf en verwijder deze e-mail daarna.']
    M.verstuur(M.afzender(c.staat), [ct['adres']], (f"{r['ticketNumber']} - " if r.get('ticketNumber') else '') + f"Nieuwe medewerker {r['naam']}",
               M.opmaak(f"Gegevens voor {r['naam']}", f"Beste {ct['voor']}, het account van {r['naam']} staat klaar. Hieronder vindt u de gegevens om aan te melden.", regels, '\n'.join(([tekst, ''] if tekst else []) + uitleg),
                        None, 'U kunt op deze e-mail antwoorden. Met vriendelijke groet, Justdata'), None, M.instellingen().get('klantCc') or '')
    c.L(f"Inloggegevens van {r['naam']} gemaild aan {ct['naam']} ({', '.join(titels[x['soort']] for x in b['blokken'] if x.get('soort') in titels)}).")
    return klaar(f"gemaild aan {ct['naam']} ({ct['adres']}) op {datetime.now():%d-%m-%Y}")
