"""Automatisch koppelen van de app aan een klant-tenant (GDAP) via de Partner Center API.

Bij GDAP mag een partner in een klant-tenant alleen apps gebruiken die daar zijn toegestaan; anders geeft
Microsoft AADSTS90099. Microsoft biedt daarvoor de Partner Center API "applicationconsents": de partner geeft
namens de klant toestemming voor de eigen (multi-tenant) app. Vereist in de GDAP-relatie van die klant de rol
Application Administrator of Cloud Application Administrator, en dat je account in de bijbehorende
beveiligingsgroep zit.
"""
from __future__ import annotations

import base64
import json
import logging
import time
import uuid

from .appid import PARTNER_TENANT
from .auth import CLIENT_ID, GRAPH_RECHTEN, MDE_ID, MDE_RECHTEN, SHAREPOINT_RECHTEN, KoppelingNodig, LoginFout
from .clients import ApiFout, _sessie, _verstuur

log = logging.getLogger('m365beheer')

PC = 'https://api.partnercenter.microsoft.com/v1/customers/{tid}/applicationconsents'
GRAPH_ID = '00000003-0000-0000-c000-000000000000'
EXO_ID = '00000002-0000-0ff1-ce00-000000000000'
SP_ID = '00000003-0000-0ff1-ce00-000000000000'
GRANTS = [
    {'enterpriseApplicationId': GRAPH_ID, 'scope': ','.join(GRAPH_RECHTEN)},
    {'enterpriseApplicationId': EXO_ID, 'scope': 'Exchange.Manage'},
    {'enterpriseApplicationId': SP_ID, 'scope': ','.join(SHAREPOINT_RECHTEN)},
]
# Optioneel (v2.146.1): Defender-API voor 'AI buiten Copilot'. Eerst met dit recht koppelen; weigert Partner Center dat (bijv. geen
# Defender in de tenant), dan zonder, zodat de koppeling zelf nooit stukgaat. Telt niet mee in rechten_compleet.
GRANT_MDE = {'enterpriseApplicationId': MDE_ID, 'scope': ','.join(MDE_RECHTEN)}


def rechten_compleet(graph) -> bool:
    """Heeft de koppeling in deze klant-tenant alle rechten van deze app-versie? (Nieuwe versies kunnen rechten toevoegen.)"""
    sp = (graph.get(f"/servicePrincipals?$filter=appId eq '{CLIENT_ID}'&$select=id").get('value') or [None])[0]
    if not sp:
        return False
    nodig = {GRAPH_ID: set(GRAPH_RECHTEN), EXO_ID: {'Exchange.Manage'}, SP_ID: set(SHAREPOINT_RECHTEN)}
    heeft: dict[str, set] = {}
    for gr in graph.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp['id']}'"):
        res = graph.get(f"/servicePrincipals/{gr['resourceId']}?$select=appId").get('appId')
        heeft.setdefault(res, set()).update(s.lower() for s in (gr.get('scope') or '').split())
    return all({s.lower() for s in v} <= heeft.get(k, set()) for k, v in nodig.items())
UITLEG = ('Controleer in de GDAP-relatie met deze klant dat de rol Application Administrator of Cloud Application '
          'Administrator is toegewezen, en dat jouw account in de beveiligingsgroep van die toewijzing zit.')


def _scopes(tok: str) -> set:
    """Rechten in een Graph-token (alleen lezen, het token zelf wordt nergens getoond)."""
    try:
        deel = tok.split('.')[1]
        return set((json.loads(base64.urlsafe_b64decode(deel + '=' * (-len(deel) % 4))).get('scp') or '').lower().split())
    except (IndexError, ValueError, AttributeError):
        return set()


def recht_erbij(t, auth, recht: str, max_sec: int = 90) -> bool:
    """Een extra gedelegeerd Graph-recht voor de app bij een klant (v2.169.4). Het komt bij de bestaande toestemming; de koppeling blijft staan.
    True = het token heeft het recht nu (of had het al). False = niet gelukt (dan geldt de melding van de aanroeper). Nooit in de eigen tenant."""
    if str(t.id).lower() in (str(auth.home_tenant or '').lower(), str(PARTNER_TENANT).lower()):
        return False
    try:
        if recht.lower() in _scopes(auth.token(t.id, 'graph', interactief=False)):
            return True
        g = t.graph
        sp = g.get(f"/servicePrincipals?$filter=appId eq '{CLIENT_ID}'&$select=id")['value'][0]['id']
        res = g.get(f"/servicePrincipals?$filter=appId eq '{GRAPH_ID}'&$select=id")['value'][0]['id']
        gr = next(x for x in g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp}'") if x.get('resourceId') == res and x.get('consentType') == 'AllPrincipals')
        nu = (gr.get('scope') or '').split()
        if recht.lower() not in {s.lower() for s in nu}:
            g.patch(f"/oauth2PermissionGrants/{gr['id']}", {'scope': ' '.join([*nu, recht])})
            log.info('Recht %s toegevoegd aan de koppeling van %s', recht, t.id)
        begin = time.monotonic()
        while time.monotonic() - begin < max_sec:
            time.sleep(4)
            auth.vergeet(t.id)
            if recht.lower() in _scopes(auth.token(t.id, 'graph', interactief=False)):
                log.info('Recht %s actief na %.0f s', recht, time.monotonic() - begin)
                return True
        log.info('Recht %s: na %d s nog niet in het token', recht, max_sec)
    except (ApiFout, LoginFout, KoppelingNodig, KeyError, IndexError, StopIteration) as e:
        log.info('Recht %s aanvullen bij %s niet gelukt: %s', recht, t.id, str(e)[:300] or type(e).__name__)
    return False


def _pc(auth, methode: str, tid: str, body: dict | None = None, pad: str = ''):
    h = {'Authorization': 'Bearer ' + auth.token(auth.home_tenant, 'pc'), 'Accept': 'application/json',
         'ms-correlationid': str(uuid.uuid4()), 'ms-requestid': str(uuid.uuid4())}
    return _verstuur(_sessie(), methode, PC.format(tid=tid) + pad, json=body, headers=h, timeout=60)


def _melding(r) -> str:
    try:
        j = r.json()
        return str(j.get('description') or j.get('message') or j.get('error', {}).get('message') or r.text)[:300]
    except ValueError:
        return (r.text or r.reason or '')[:300]


def toestemming_geven(auth, tid: str) -> None:
    """Toestemming voor de app in de klant-tenant via Partner Center. Bestaat die al, dan wordt hij vernieuwd."""
    if str(tid).lower() in (str(getattr(auth, 'home_tenant', '') or '').lower(), str(PARTNER_TENANT).lower()):
        # NOOIT in de eigen Justdata-tenant: Partner Center vervangt dan de toestemming van de app door alleen de klantrechten,
        # waardoor o.a. de GDAP-relaties en de gedeelde lijst niet meer te lezen zijn (gebeurd in v2.146.1). Herstel: opzetten_app.py.
        log.warning('Koppelen via Partner Center geweigerd voor de eigen tenant %s', tid)
        raise ApiFout('De eigen Justdata-tenant wordt nooit via Partner Center gekoppeld. Rechten hier bijwerken gaat met "Toestemming bijwerken" '
                      '(Global Administrator) of opzetten_app.py.')
    body = {'applicationId': CLIENT_ID, 'applicationGrants': GRANTS, 'displayName': 'Justdata M365 Beheer'}
    met_mde = {**body, 'applicationGrants': GRANTS + [GRANT_MDE]}
    r = _pc(auth, 'POST', tid, met_mde)
    if r.status_code == 409:   # bestaat al (mogelijk met te weinig rechten): opnieuw aanmaken
        _pc(auth, 'DELETE', tid, pad='/' + CLIENT_ID)
        time.sleep(2)
        r = _pc(auth, 'POST', tid, met_mde)
    if r.status_code not in (200, 201, 409):   # Defender-recht geweigerd: zonder dat recht (de rest moet altijd werken)
        log.info('Partner Center koppeling met Defender-recht voor tenant %s: %s %s; opnieuw zonder', tid, r.status_code, _melding(r))
        r = _pc(auth, 'POST', tid, body)
    if r.status_code == 400:   # sommige tenants willen één resource per aanvraag
        for g in GRANTS:
            r = _pc(auth, 'POST', tid, {**body, 'applicationGrants': [g]})
            if r.status_code not in (200, 201, 409):
                break
    if r.status_code not in (200, 201, 409):
        log.info('Partner Center applicationconsents voor tenant %s: %s %s', tid, r.status_code, _melding(r))
        if r.status_code in (401, 403):
            raise ApiFout(f'Automatisch koppelen bij deze klant is niet toegestaan. {UITLEG} (Partner Center: {_melding(r)})', r.status_code)
        raise ApiFout(f'Automatisch koppelen bij deze klant is niet gelukt ({r.status_code}): {_melding(r)}. {UITLEG}', r.status_code)
    log.info('Koppeling gemaakt via Partner Center voor tenant %s', tid)


def toestemmingslink(tid: str) -> str:
    """Terugval als Partner Center niet kan koppelen (v2.104.5; bijv. een tenant zonder resellerrelatie met Justdata, zoals een eigen
    testtenant van een collega, of een tijdelijke GDAP-relatie): een Global Administrator van de klant geeft dan zelf eenmalig
    toestemming voor de app (dezelfde rechten als de app-registratie vraagt). Daarna werkt GDAP zoals bij elke andere klant."""
    return f'https://login.microsoftonline.com/{tid}/adminconsent?client_id={CLIENT_ID}&redirect_uri=http%3A%2F%2Flocalhost'


def koppelen(auth, tid: str, max_sec: int = 120, meld=None, soorten: tuple = ('graph', 'exo')) -> None:
    """Toestemming geven en wachten tot Microsoft die heeft verwerkt (meestal 5 tot 60 seconden).
    Wacht op Graph én Exchange: Exchange loopt soms achter (anders AADSTS65001 bij de Exchange-controle)."""
    toestemming_geven(auth, tid)
    begin, wacht = time.time(), 3.0
    laatste = ''
    while time.time() - begin < max_sec:
        time.sleep(wacht)
        auth.vergeet(tid)
        try:
            for s in soorten:
                auth.token(tid, s, interactief=False)
            log.info('Koppeling actief na %.0f s voor tenant %s', time.time() - begin, tid)
            return
        except KoppelingNodig as e:
            laatste = str(e)
        except LoginFout as e:
            laatste = str(e)
        if meld:
            meld(f'Wachten tot Microsoft de koppeling heeft verwerkt ({int(time.time() - begin)} s)...')
        wacht = min(wacht * 1.5, 10)
    raise ApiFout('De koppeling is gemaakt, maar Microsoft heeft hem nog niet verwerkt. Probeer het over een minuut opnieuw.'
                  + (f' ({laatste})' if laatste else ''))
