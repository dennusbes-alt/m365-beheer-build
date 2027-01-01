"""v2.149: Datto SaaS Protection per gebruiker automatisch gelijk houden met de mailboxlicenties in Microsoft 365.

Doel: iedereen met een mailboxlicentie heeft back-up, niemand zonder mailboxlicentie kost onnodig geld, en dat blijft zo bij veel
verloop (geen handwerk in de Datto-portal).

Wat Datto toestaat (help SaaS Protection, REST API bulkSeatChange; PUT /saas/{saasCustomerId}/{externalSubscriptionId}/bulkSeatChange):
- action_type 'License' = beschermen (actief, kost een licentie);
- 'Pause' = geen nieuwe back-ups, gegevens blijven bewaard, telt WEL mee als licentie;
- 'Unlicense' = niet beschermd: geen kosten meer, maar Datto WIST de bestaande back-ups (na 30 dagen);
- archiveren kan NIET via de API: Datto archiveert een seat zelf als de gebruiker uit Microsoft 365 verwijderd is (gearchiveerd blijft
  bewaard en wordt apart gefactureerd). Maximaal 100 seats per aanroep (advies van Datto).

Per SaaS-klant een beleid (gedeeld 'saas-beleid' {saasCustomerId: {...}}):
- mode: 'uit' | 'melden' (alleen tonen wat er moet gebeuren) | 'auto' (de app voert het uit, elk uur gecontroleerd, per klant hooguit
  eens per 6 uur);
- bijLeaver: 'pauzeren' | 'stoppen' | 'melden': wat er gebeurt als een beschermde gebruiker geen mailboxlicentie meer heeft;
- wachtDagen (standaard 7): pas na zoveel dagen zonder mailboxlicentie (licentiewissel, tijdelijk weg = geen actie);
- gedeeld: 'beschermen' | 'negeren' (gedeelde postvakken hebben geen licentie nodig);
- geblokkeerdIsLeaver: aanmelden geblokkeerd telt als uit dienst (standaard uit);
- uitzonderingen: e-mailadressen die altijd beschermd blijven; tid: tenant (anders gevonden via het domein).
Veiligheid: nooit pauzeren/stoppen als de licenties niet gelezen konden worden of als de tenant niet zeker is; meer dan
max(5, 15% van de beschermde gebruikers) tegelijk = wachten op een klik ('vastgehouden'). Beschermen gaat altijd door.
Alles in het logboek (gedeeld 'saas-log', laatste 500) en in het app-logboek.
NIET getest met een echte Datto-koppeling: de waarden van seatState en of remoteId het object-ID uit Entra is.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import time

from .clients import ApiFout, Graph
from .context import Ctx, api

log = logging.getLogger('m365beheer')

BELEID = 'saas-beleid'
LOGBOEK = 'saas-log'
STANDAARD = {'mode': 'uit', 'bijLeaver': 'pauzeren', 'wachtDagen': 7, 'gedeeld': 'beschermen', 'geblokkeerdIsLeaver': False, 'uitzonderingen': [], 'tid': ''}
RONDE_SEC = 6 * 3600
MAX_PER_KEER = 100   # zie h_backup.SEATS_PER_KEER
_ANALYSE: dict = {}   # sid -> (tijd, uitkomst)
_LOCK = threading.Lock()


# ---------------------------------------------------------------- pure functies (getest in Scripts/tests/test_saasbeleid.py)
# Exchange-onderdelen ZONDER postvak (v2.151.3). Ze staan in assignedPlans ook als service 'exchange', maar zitten in gratis of
# aanvullende licenties (Power Automate Free, Teams Exploratory, Power BI (free), MyAnalytics, archief-, EOP- en Defender-add-ons).
# Zonder deze uitzondering telde iemand met alleen zo'n licentie als 'heeft een mailboxlicentie' en verscheen nooit bij onnodige kosten.
GEEN_POSTVAK_ID = {
    '113feb6c-3fe4-4440-bddc-54d774bf0318',   # EXCHANGE_S_FOUNDATION
    '34c0d7a0-a70f-4668-9238-47f9fc208882',   # EXCHANGE_ANALYTICS (MyAnalytics)
    '176a09a6-7ec5-4039-ac02-b2791c6ba793',   # EXCHANGEARCHIVE_ADDON
    '326e2b78-9d27-42c9-8509-46c827743a17',   # EOP_ENTERPRISE
    'f20fedf3-f3c3-43c3-8267-2bfdd51c0939',   # ATP_ENTERPRISE (Defender voor Office 365 P1)
    '8e0c0a52-6a6c-4d40-8370-dd62790dcd70',   # THREAT_INTELLIGENCE (Defender P2)
    '9f431833-0334-42de-a7dc-70aa40db46db',   # LOCKBOX_ENTERPRISE
}
GEEN_POSTVAK_NAAM = re.compile(r'FOUNDATION|ANALYTICS|ARCHIVE|^EOP|^ATP|THREAT|LOCKBOX|MIP_|BARRIER|INSIGHTS|PAM_', re.I)


def heeft_mailbox(u: dict, plannamen: dict | None = None) -> bool:
    """Mailboxlicentie = een ingeschakeld Exchange-onderdeel MET postvak in assignedPlans (Business Basic/Standard/Premium, E3/E5,
    F3, Exchange Online Plan 1/2). plannamen = {servicePlanId: servicePlanName} uit subscribedSkus (als bekend, extra zeker)."""
    for p in u.get('assignedPlans') or []:
        if str(p.get('service') or '').lower() != 'exchange' or str(p.get('capabilityStatus') or '').lower() != 'enabled':
            continue
        pid = str(p.get('servicePlanId') or '').lower()
        if pid in GEEN_POSTVAK_ID or GEEN_POSTVAK_NAAM.search(str((plannamen or {}).get(pid) or '')):
            continue
        return True
    return False


def adressen(u: dict) -> set:
    uit = {str(x).lower() for x in (u.get('userPrincipalName'), u.get('mail')) if x}
    uit |= {str(p)[5:].lower() for p in (u.get('proxyAddresses') or []) if str(p).lower().startswith('smtp:')}
    return uit


def seat_stand(s: dict) -> str:
    """'actief' | 'pauze' | 'niet' | 'archief' uit seatState (of de status die h_backup._seat al bepaalde)."""
    st = str(s.get('state') or '').lower()
    if 'archiv' in st or s.get('status') == 'archived':
        return 'archief'
    if 'pause' in st or s.get('status') == 'paused':
        return 'pauze'
    if re.search(r'unprotect|unlicens|inactive', st) or s.get('status') == 'unprotected':
        return 'niet'
    return 'actief'


def plan_van(seats: list[dict], users: list[dict] | None, beleid: dict, gemist: dict, nu: float, plannamen: dict | None = None) -> dict:
    """Wat er moet gebeuren. seats = Datto-seats (type User/SharedMailbox, name, address, remoteId, state/status, billable);
    users = Microsoft 365-gebruikers (None = niet te lezen); gemist = {seatsleutel: eerste keer zonder mailboxlicentie}.
    Geeft {beschermen, leaver, wachten, ontbreekt, ok, uitzondering, verwijderd, archief, gedeeld, gemist (nieuw), veilig, reden}."""
    b = {**STANDAARD, **(beleid or {})}
    uitz = {str(x).strip().lower() for x in b.get('uitzonderingen') or [] if str(x).strip()}
    uit = {k: [] for k in ('beschermen', 'leaver', 'wachten', 'ontbreekt', 'ok', 'uitzondering', 'verwijderd', 'archief', 'gedeeld', 'zonderLicentie', 'geenKosten')}
    mb = lambda u: heeft_mailbox(u, plannamen)  # noqa: E731
    nieuw_gemist: dict = {}
    if users is None:
        return {**uit, 'gemist': dict(gemist or {}), 'veilig': False, 'reden': 'De Microsoft 365-licenties van deze klant konden niet gelezen worden: de app doet niets.'}
    op_id = {str(u.get('id') or '').lower(): u for u in users}
    op_adres = {}
    for u in users:
        for a in adressen(u):
            op_adres[a] = u
    wacht = max(0, int(b.get('wachtDagen') or 0)) * 86400
    gezien_users = set()
    for s in seats:
        stand = seat_stand(s)
        adres = str(s.get('address') or s.get('name') or '').lower()
        sleutel = f"{s.get('type')}|{s.get('remoteId')}"
        regel = {'key': sleutel, 'type': s.get('type'), 'remoteId': s.get('remoteId'), 'name': s.get('name'), 'address': adres, 'stand': stand}
        if s.get('type') == 'SharedMailbox':
            if b.get('gedeeld') == 'beschermen' and stand in ('niet', 'pauze'):
                uit['beschermen'].append({**regel, 'reden': 'gedeeld postvak'})
            else:
                uit['gedeeld'].append(regel)
            continue
        if s.get('type') != 'User':
            continue
        u = op_id.get(str(s.get('remoteId') or '').lower()) or op_adres.get(adres)
        if u:
            gezien_users.add(str(u.get('id')))
        if stand == 'archief':
            uit['archief'].append(regel)
            continue
        if adres in uitz or (u and adressen(u) & uitz):
            uit['uitzondering'].append(regel)
            if stand in ('niet', 'pauze'):
                uit['beschermen'].append({**regel, 'reden': 'uitzondering: altijd beschermen'})
            continue
        if not u:
            # niet (meer) in Microsoft 365: Datto archiveert de seat normaal zelf. Staat hij nog op beschermd, dan kost hij nog geld.
            uit['verwijderd'].append(regel)
            if stand == 'actief' and op_id:
                uit['zonderLicentie'].append({**regel, 'reden': 'niet meer in Microsoft 365, nog beschermd'})
            continue
        actief_lic = mb(u) and (u.get('accountEnabled', True) or not b.get('geblokkeerdIsLeaver'))
        regel['user'] = u.get('displayName') or ''
        if actief_lic:
            if stand in ('niet', 'pauze'):
                uit['beschermen'].append({**regel, 'reden': 'heeft een mailboxlicentie'})
            else:
                uit['ok'].append(regel)
            continue
        # beschermd (of gepauzeerd) zonder mailboxlicentie
        reden = 'geen mailboxlicentie meer' if not mb(u) else 'aanmelden geblokkeerd'
        if stand == 'niet':
            uit['geenKosten'].append({**regel, 'reden': reden})   # niet beschermd en geen licentie: klopt, kost niets
            continue
        if stand == 'pauze' and b.get('bijLeaver') != 'stoppen':
            uit['zonderLicentie'].append({**regel, 'reden': reden})
            continue
        eerst = float((gemist or {}).get(sleutel) or nu)
        nieuw_gemist[sleutel] = eerst
        r2 = {**regel, 'reden': reden, 'sinds': eerst, 'over': max(0, math.ceil((eerst + wacht - nu) / 86400))}
        if nu - eerst >= wacht:
            uit['leaver'].append(r2)
        else:
            uit['wachten'].append(r2)
    for u in users:
        if str(u.get('id')) in gezien_users or str(u.get('userType') or 'Member') == 'Guest':
            continue
        if mb(u) and u.get('accountEnabled', True):
            uit['ontbreekt'].append({'name': u.get('displayName') or '', 'address': str(u.get('mail') or u.get('userPrincipalName') or '').lower(),
                                     'created': u.get('createdDateTime') or ''})
    beschermd = sum(1 for s in seats if s.get('type') == 'User' and seat_stand(s) == 'actief')
    grens = max(5, int(beschermd * 0.15))
    veilig, reden = True, ''
    if len(uit['leaver']) > grens:
        veilig, reden = False, f"{len(uit['leaver'])} gebruikers tegelijk uit de back-up is meer dan de veiligheidsgrens ({grens}): controleer de lijst en klik zelf op Toepassen."
    return {**uit, 'gemist': nieuw_gemist, 'veilig': veilig, 'reden': reden, 'grens': grens}


def leaver_actie(beleid: dict, stand: str) -> str | None:
    """Datto-actie voor een gebruiker zonder mailboxlicentie: 'Pause' / 'Unlicense' / None (alleen melden)."""
    w = (beleid or {}).get('bijLeaver') or STANDAARD['bijLeaver']
    if w == 'pauzeren':
        return 'Pause' if stand == 'actief' else None
    if w == 'stoppen':
        return 'Unlicense' if stand in ('actief', 'pauze') else None
    return None


# ---------------------------------------------------------------- opslag
def _lees(titel: str, vers: bool = False):
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(titel, 0 if vers else 120) or 'null')
    except Exception:  # noqa: BLE001
        return None


def alle_beleid(vers: bool = False) -> dict:
    return _lees(BELEID, vers) or {}


def _beleid_zeker(sid: str) -> dict:
    """Het beleid van deze klant, echt gelezen. Lukt dat niet, dan stoppen: met het standaardbeleid zouden uitzonderingen uit de back-up gaan."""
    from .h_backup import GEDEELD
    try:
        alles = json.loads(GEDEELD.lees_raw(BELEID, 0) or '{}')
    except ValueError:
        alles = None
    if not isinstance(alles, dict):
        raise ApiFout('Het back-upbeleid van de klanten is niet te lezen. Er is niets gewijzigd; meld dit bij de beheerder van de app.')
    return {**STANDAARD, **(alles.get(sid) or {})}


def _beleid_bijwerken(sid: str, fn) -> dict:
    """Vers lezen, aanpassen, schrijven (nooit op een oude kopie verder bouwen, en nooit op een mislukte lezing: dan was het beleid van alle
    andere klanten weg)."""
    from .h_backup import wijzig_vers

    def zet(alles: dict) -> dict:
        b = {**STANDAARD, **(alles.get(sid) or {})}
        fn(b)
        alles[sid] = b
        return b
    with _LOCK:
        return wijzig_vers(BELEID, zet)


def _log(sid: str, klant: str, tekst: str, door: str) -> None:
    log.info('SaaS-beleid %s: %s', klant, tekst)
    from .h_backup import wijzig_vers

    def erbij(lijst: list) -> None:
        lijst.append({'at': time.time(), 'sid': sid, 'klant': klant, 'text': tekst, 'by': door})
        del lijst[:-500]
    try:
        with _LOCK:
            wijzig_vers(LOGBOEK, erbij, list)
    except Exception as e:  # noqa: BLE001
        log.info('SaaS-logboek niet bijgewerkt: %s', e)


# ---------------------------------------------------------------- Datto en Microsoft 365
def _klanten() -> list[dict]:
    from .h_backup import _datto_alle, _veld, _SAAS_INFO
    uit = []
    for d in _datto_alle('/saas/domains'):
        sid = str(_veld(d, 'saasCustomerId', 'customerId', 'id', standaard='') or '')
        if not sid:
            continue
        info = {'sid': sid, 'name': str(_veld(d, 'organizationName', 'saasCustomerName', 'customerName', 'domain', standaard='(onbekende klant)')),
                'domain': str(_veld(d, 'domain', standaard='') or '').lower(), 'sub': str(_veld(d, 'externalSubscriptionId', 'subscriptionId', standaard='') or ''),
                'product': str(_veld(d, 'productType', 'product', standaard='') or '')}
        _SAAS_INFO.setdefault(sid, {}).update(domain=info['domain'], sub=info['sub'], customer=info['name'])
        uit.append(info)
    return uit


def _seats(sid: str) -> list[dict]:
    from datetime import datetime, timezone
    from .h_backup import _datto_alle, _seat
    nu = datetime.now(timezone.utc)
    uit = []
    for code, label in (('User', 'Gebruiker'), ('SharedMailbox', 'Gedeeld postvak')):
        try:
            for s in _datto_alle(f'/saas/{sid}/seats', {'seatType': code}):
                if isinstance(s, dict):
                    x = _seat(s, code, label, nu)
                    x['billable'] = bool(s.get('billable')) if 'billable' in s else None
                    uit.append(x)
        except ApiFout as e:
            if e.status not in (400, 404):
                raise
    return uit


def _tenant(staat, klant: dict, beleid: dict, seats: list[dict]) -> str:
    if beleid.get('tid'):
        return beleid['tid']
    doms = {klant.get('domain') or ''} | {str(s.get('address') or s.get('name')).split('@')[-1].lower() for s in seats if '@' in str(s.get('address') or s.get('name'))}
    doms.discard('')
    gevonden = {k['id'] for k in (getattr(staat, 'klanten', None) or []) if not k.get('own') and str(k.get('domain') or '').lower() in doms}
    for t in list((getattr(staat, 'tenants', None) or {}).values()):
        if any(str(d.get('id', '')).lower() in doms for d in (getattr(t, 'domeinen', None) or [])):
            gevonden.add(t.id)
    return next(iter(gevonden)) if len(gevonden) == 1 else ''   # meerdere = niet zeker: dan zelf kiezen


def _plannamen(staat, tid: str) -> dict:
    """{servicePlanId: servicePlanName} van de licenties van de klant (subscribedSkus); leeg als het niet lukt."""
    try:
        g = Graph(lambda: staat.auth.token(tid, 'graph', interactief=False))
        return {str(p.get('servicePlanId') or '').lower(): str(p.get('servicePlanName') or '')
                for sku in g.all('/subscribedSkus') for p in sku.get('servicePlans') or []}
    except Exception as e:  # noqa: BLE001
        log.info('SaaS-beleid: licentieonderdelen van %s niet te lezen: %s', tid, str(e)[:160])
        return {}


def _gebruikers(staat, tid: str) -> list[dict] | None:
    if not tid:
        return None
    try:
        g = Graph(lambda: staat.auth.token(tid, 'graph', interactief=False))
        return g.all('/users?$select=id,displayName,userPrincipalName,mail,proxyAddresses,assignedPlans,accountEnabled,userType,createdDateTime&$top=999')
    except Exception as e:  # noqa: BLE001
        log.info('SaaS-beleid: licenties van %s niet te lezen: %s', tid, str(e)[:160])
        return None


class DeelsFout(ApiFout):
    """Datto weigerde (een deel van) de wijziging; gedaan = aantal dat wel lukte."""
    def __init__(self, tekst: str, gedaan: int = 0):
        super().__init__(tekst)
        self.gedaan = gedaan


def _wijzig(klant: dict, seat_type: str, actie: str, ids: list[str]) -> int:
    from .h_backup import seats_wijzigen
    if not klant.get('sub'):
        raise ApiFout('Het Datto-abonnement van deze klant is niet gevonden (externalSubscriptionId).')
    n, fout = seats_wijzigen(klant['sid'], klant['sub'], seat_type, actie, ids)
    if fout:
        raise DeelsFout(fout, n)
    return n


def analyse(staat, klant: dict, vers: bool = False) -> dict:
    """Seats + licenties + beleid -> plan, 2 min onthouden. Werkt het 'gemist'-geheugen bij (eerste dag zonder mailboxlicentie)."""
    sid = klant['sid']
    oud = _ANALYSE.get(sid)
    if oud and not vers and time.time() - oud[0] < 120:
        return oud[1]
    beleid = _beleid_zeker(sid)
    seats = _seats(sid)
    tid = _tenant(staat, klant, beleid, seats)
    users = _gebruikers(staat, tid)
    namen = _plannamen(staat, tid) if users is not None else {}
    plan = plan_van(seats, users, beleid, beleid.get('gemist') or {}, time.time(), namen)
    log.info('SaaS-beleid %s: %d seats, %d M365-gebruikers; beschermen %d, onnodig %d, wachttijd %d, niet in M365 %d, zonder licentie en niet beschermd %d',
             klant.get('name'), len(seats), len(users or []), len(plan['beschermen']), len(plan['leaver']) + len(plan['zonderLicentie']),
             len(plan['wachten']), len(plan['verwijderd']), len(plan['geenKosten']))
    if not tid:
        plan.update(veilig=False, reden='Niet zeker welke Microsoft 365-klant hierbij hoort: kies de klant bij het beleid.')
    if users is not None and plan['gemist'] != (beleid.get('gemist') or {}):
        try:
            _beleid_bijwerken(sid, lambda b: b.update(gemist=plan['gemist']))
        except Exception as e:  # noqa: BLE001
            log.info('SaaS-beleid gemist niet bewaard: %s', e)
    tel = {
        'users': sum(1 for s in seats if s['type'] == 'User'),
        'actief': sum(1 for s in seats if s['type'] == 'User' and seat_stand(s) == 'actief'),
        'pauze': sum(1 for s in seats if seat_stand(s) == 'pauze'),
        'archief': sum(1 for s in seats if seat_stand(s) == 'archief'),
        'gedeeldActief': sum(1 for s in seats if s['type'] == 'SharedMailbox' and seat_stand(s) == 'actief'),
        'betaald': sum(1 for s in seats if s.get('billable')) if any(s.get('billable') is not None for s in seats) else None,
        'mailbox': sum(1 for u in users or [] if heeft_mailbox(u, namen) and u.get('accountEnabled', True)) if users is not None else None,
    }
    uitkomst = {'sid': sid, 'name': klant['name'], 'domain': klant.get('domain'), 'tid': tid, 'licensesRead': users is not None,
                'policy': {k: v for k, v in beleid.items() if k != 'gemist'}, 'plan': {k: v for k, v in plan.items() if k != 'gemist'}, 'counts': tel, 'at': time.time()}
    _ANALYSE[sid] = (time.time(), uitkomst)
    return uitkomst


def toepassen(staat, klant: dict, door: str, force: bool = False, alleen: list[str] | None = None) -> dict:
    """Plan uitvoeren in Datto. alleen = seatsleutels (anders alles). Pauzeren/stoppen alleen als het veilig is of met force."""
    a = analyse(staat, klant, vers=True)
    p, beleid = a['plan'], a['policy']
    kies = (lambda r: r['key'] in alleen) if alleen else (lambda r: True)
    gedaan, overgeslagen, fouten = [], [], []
    per: dict = {}
    for r in p['beschermen']:
        if kies(r):
            per.setdefault((r['type'], 'License'), []).append(r)
    if p['leaver']:
        if not a['licensesRead'] or not a['tid']:
            overgeslagen.append(p['reden'] or 'licenties niet te lezen')
        elif not p['veilig'] and not force:
            overgeslagen.append(p['reden'])
        else:
            for r in p['leaver']:
                act = leaver_actie(beleid, r['stand'])
                if act and kies(r):
                    per.setdefault((r['type'], act), []).append(r)
    for (soort, actie), lijst in per.items():
        lijst = [r for r in lijst if r.get('remoteId')]
        if not lijst:
            continue
        try:
            n = _wijzig(klant, soort, actie, [str(r['remoteId']) for r in lijst])
        except ApiFout as e:   # de andere soorten gaan gewoon door; wat lukte staat in het logboek
            n = getattr(e, 'gedaan', 0)
            fouten.append(f"{len(lijst) - n} van {len(lijst)} niet {'beschermd' if actie == 'License' else 'aangepast'}: {e}")
            lijst = lijst[:n]
            if not n:
                continue
        wat = {'License': 'beschermd', 'Pause': 'gepauzeerd', 'Unlicense': 'uit de back-up gehaald (Datto wist de gegevens na 30 dagen)'}[actie]
        namen = ', '.join(r['address'] or r['name'] for r in lijst[:15]) + (f' en {len(lijst) - 15} meer' if len(lijst) > 15 else '')
        gedaan.append(f'{n} {wat}: {namen}')
        _log(klant['sid'], klant['name'], f'{n} {wat}: {namen}', door)
    _ANALYSE.pop(klant['sid'], None)
    samen = '; '.join(gedaan) or 'niets te doen'
    _beleid_bijwerken(klant['sid'], lambda b: b.update(last={'at': time.time(), 'by': door, 'text': samen, 'held': '; '.join(overgeslagen + [f'Fout: {x}' for x in fouten])}))
    return {'done': gedaan, 'held': overgeslagen, 'errors': fouten}


# ---------------------------------------------------------------- API
def _klant_van(sid: str) -> dict:
    k = next((x for x in _klanten() if x['sid'] == str(sid)), None)
    if not k:
        raise ApiFout('Deze klant staat niet (meer) in Datto SaaS Protection.')
    return k


def _wie(c: Ctx) -> str:
    from .h_mail import afzender
    return afzender(c.staat) or 'onbekend'


@api('bk.saasbeleid.overzicht')
def overzicht(c: Ctx, b: dict) -> dict:
    """Alle SaaS-klanten met beleid en (bekende) analyse. {sid} of {vers} rekent een klant (opnieuw) door."""
    from .h_backup import _zet_auth
    _zet_auth(c)
    beleid = alle_beleid()
    klanten = _klanten()
    uit = []
    for k in klanten:
        a = (_ANALYSE.get(k['sid']) or (0, None))[1]
        bl = {**STANDAARD, **(beleid.get(k['sid']) or {})}
        uit.append({**k, 'policy': {x: v for x, v in bl.items() if x != 'gemist'}, 'analysis': a})
    uit.sort(key=lambda x: (x['policy']['mode'] == 'uit', x['name'].lower()))
    from .rechten import is_directie
    return {'customers': uit, 'canPolicy': is_directie(c.staat), 'tenants': [{'id': t['id'], 'name': t['name'], 'domain': t.get('domain')} for t in (c.staat.klanten or []) if not t.get('own')]}


@api('bk.saasbeleid.klant')
def klant(c: Ctx, b: dict) -> dict:
    from .h_backup import _zet_auth
    _zet_auth(c)
    return analyse(c.staat, _klant_van(b['sid']), vers=bool(b.get('fresh')))


@api('bk.saasbeleid.zet')
def zet(c: Ctx, b: dict) -> dict:
    """{sid, mode, bijLeaver, wachtDagen, gedeeld, geblokkeerdIsLeaver, uitzonderingen, tid}: beleid (directie)."""
    from .rechten import is_directie
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie stelt het back-upbeleid in (het gaat over kosten en het wissen van back-ups).')
    k = _klant_van(b['sid'])
    if b.get('mode') not in (None, 'uit', 'melden', 'auto') or b.get('bijLeaver') not in (None, 'pauzeren', 'stoppen', 'melden') or b.get('gedeeld') not in (None, 'beschermen', 'negeren'):
        raise ApiFout('Onbekende keuze.')

    def pas(x):
        for veld in ('mode', 'bijLeaver', 'gedeeld', 'tid'):
            if veld in b:
                x[veld] = b[veld] or ('' if veld == 'tid' else STANDAARD[veld])
        if 'wachtDagen' in b:
            x['wachtDagen'] = max(0, min(90, int(b['wachtDagen'] or 0)))
        if 'geblokkeerdIsLeaver' in b:
            x['geblokkeerdIsLeaver'] = bool(b['geblokkeerdIsLeaver'])
        if 'uitzonderingen' in b:
            x['uitzonderingen'] = sorted({str(e).strip().lower() for e in b['uitzonderingen'] or [] if '@' in str(e)})
        x['name'], x['at'], x['by'] = k['name'], time.time(), _wie(c)
    nieuw = _beleid_bijwerken(k['sid'], pas)
    _ANALYSE.pop(k['sid'], None)
    tekst = {'uit': 'uit', 'melden': 'alleen melden', 'auto': 'automatisch'}[nieuw['mode']]
    _log(k['sid'], k['name'], f"Beleid: {tekst}; zonder mailboxlicentie: {nieuw['bijLeaver']} na {nieuw['wachtDagen']} dagen; gedeelde postvakken: {nieuw['gedeeld']}"
         + (f"; {len(nieuw['uitzonderingen'])} uitzondering(en)" if nieuw['uitzonderingen'] else ''), _wie(c))
    c.L(f"Back-upbeleid SaaS Protection voor {k['name']}: {tekst}.")
    return {'policy': {x: v for x, v in nieuw.items() if x != 'gemist'}}


@api('bk.saasbeleid.toepassen')
def pas_toe(c: Ctx, b: dict) -> dict:
    """{sid, keys?: [seatsleutels], force?}: plan nu uitvoeren. Beschermen mag iedereen bij Justdata; pauzeren/stoppen alleen de directie."""
    from .h_backup import _zet_auth
    from .rechten import is_directie
    _zet_auth(c)
    k = _klant_van(b['sid'])
    if not is_directie(c.staat):
        a = analyse(c.staat, k, vers=True)
        alleen = [r['key'] for r in a['plan']['beschermen'] if not b.get('keys') or r['key'] in b['keys']]
        if not alleen:
            raise ApiFout('Alleen de directie mag gebruikers uit de back-up halen of pauzeren.')
        r = toepassen(c.staat, k, _wie(c), alleen=alleen)
    else:
        r = toepassen(c.staat, k, _wie(c), force=bool(b.get('force')), alleen=b.get('keys') or None)
    for x in r['done']:
        c.L(f"SaaS Protection {k['name']}: {x}.")
    for x in r['errors']:
        c.L(f"SaaS Protection {k['name']}: {x}")
    return r


@api('bk.saasbeleid.log')
def logboek(c: Ctx, b: dict) -> dict:
    lijst = _lees(LOGBOEK) or []
    if b.get('sid'):
        lijst = [x for x in lijst if x.get('sid') == str(b['sid'])]
    return {'items': list(reversed(lijst[-200:]))}


# ---------------------------------------------------------------- planner (elk uur; per klant hooguit eens per 6 uur, gedeeld over alle apps)
_PLANNER: dict = {}


def ronde(staat) -> None:
    beleid = alle_beleid(vers=True)
    auto = {sid for sid, x in beleid.items() if (x or {}).get('mode') == 'auto'}
    if not auto:
        return
    for k in _klanten():
        if k['sid'] not in auto:
            continue
        laatst = ((alle_beleid(vers=True).get(k['sid']) or {}).get('last') or {}).get('at') or 0
        if time.time() - laatst < RONDE_SEC:
            continue
        try:
            _beleid_bijwerken(k['sid'], lambda b: b.update(last={**(b.get('last') or {}), 'at': time.time()}))   # claimen: andere apps slaan over
            r = toepassen(staat, k, 'automatisch (Justdata beheer)')
            if r['held']:
                log.info('SaaS-beleid %s vastgehouden: %s', k['name'], '; '.join(r['held']))
            if r['errors']:
                log.warning('SaaS-beleid %s niet gelukt: %s', k['name'], '; '.join(r['errors']))
        except Exception as e:  # noqa: BLE001
            log.info('SaaS-beleid %s: %s', k['name'], str(e)[:200])
            fout = f'Fout: {str(e)[:200]}'
            try:
                _beleid_bijwerken(k['sid'], lambda b: b.update(last={'at': time.time(), 'by': 'automatisch', 'text': '', 'held': fout}))
            except Exception:  # noqa: BLE001
                pass


def planner(staat) -> None:
    _PLANNER['staat'] = staat
    if _PLANNER.get('gestart'):
        return
    _PLANNER['gestart'] = True
    from .clients import achtergrond_fn
    from .rechten import is_justdata
    from .h_backup import _AUTH

    def loop():
        time.sleep(300)
        while True:
            st = _PLANNER['staat']
            try:
                if st.auth.ingelogd and is_justdata(st):
                    _AUTH['auth'] = st.auth
                    ronde(st)
            except Exception as e:  # noqa: BLE001
                log.info('SaaS-beleid planner: %s', str(e)[:160])
            time.sleep(3600)
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='saasbeleid').start()
