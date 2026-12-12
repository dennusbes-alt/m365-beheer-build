"""E-mail en agenda inrichten vanuit de app (Instellingen > E-mail / Agenda), zonder opzetten_app.py.

Wat het doet (zelfde als stap 6 van opzetten_app.py, alleen de directie kan het starten; een Global Administrator van Justdata
logt in de browser in en geeft daarmee toestemming):
- de app-registratie (appid.CLIENT_ID) krijgt de toepassingsrechten Microsoft Graph Calendars.ReadWrite, Mail.Send en Mail.Read
  (beheerderstoestemming; Mail.Read voor de BullPhish-rapporten in de Justdata-mailbox);
- een clientgeheim (2 jaar) gaat direct in de verborgen lijst ('agenda-app'), nooit op het scherm, op schijf of in het logboek.
`app.mail.status` controleert echt: een app-token ophalen en kijken welke rechten (roles) erin staan.
Tip voor de beheerder: beperk Mail.Send/Calendars met RBAC for Applications in Exchange tot de Justdata-postvakken.
"""
from __future__ import annotations

import base64
import json
import logging
import threading
from datetime import datetime, timedelta, timezone

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
GRAPH_CLI = '14d82eec-204b-4c2f-b7e8-296a70dab67e'
GRAPH_ID = '00000003-0000-0000-c000-000000000000'
GB = 'https://graph.microsoft.com/v1.0'
RECHTEN = ['Calendars.ReadWrite', 'Mail.Send', 'Mail.Read']   # Mail.Read: BullPhish-rapporten uit de Justdata-mailbox (v2.98)
GEHEIM_NAAM = 'Agenda (service calls)'
LIJST = 'M365BeheerKoppelingen'
_JOB: dict = {'busy': False, 'steps': [], 'error': '', 'done': False}
_lk = threading.Lock()


def _stap(t: str) -> None:
    _JOB['steps'].append(t)
    log.info('E-mail/agenda inrichten: %s', t)


def _rollen() -> list[str]:
    """Rechten in een vers app-token (leeg = geen geheim of geweigerd)."""
    from . import h_servicecall as S
    S._TOKEN.clear()
    try:
        GEDEELD.lees_raw('agenda-app', 0)   # vers: misschien net ingericht (ook door een collega)
    except ApiFout:
        pass
    tok = S._app_token()
    deel = tok.split('.')[1]
    claims = json.loads(base64.urlsafe_b64decode(deel + '=' * (-len(deel) % 4)))
    return list(claims.get('roles') or [])


@api('app.mail.status')
def mail_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    try:
        rollen = _rollen()
        fout = ''
    except ApiFout as e:
        rollen, fout = [], str(e)
    return {'roles': rollen, 'mail': 'Mail.Send' in rollen, 'calendar': 'Calendars.ReadWrite' in rollen, 'mailRead': 'Mail.Read' in rollen, 'error': fout,
            'canSetup': is_directie(c.staat), 'job': dict(_JOB, steps=list(_JOB['steps']))}


@api('app.mail.inrichten')
def mail_inrichten(c: Ctx, b: dict) -> dict:
    if not is_directie(c.staat):
        raise ApiFout('E-mail en agenda inrichten kan alleen de directie.')
    with _lk:
        if _JOB['busy']:
            return {'started': False, 'job': _JOB}
        _JOB.update(busy=True, steps=[], error='', done=False)
    threading.Thread(target=_uitvoeren, daemon=True, name='mail-inrichten').start()
    c.L('E-mail en agenda inrichten gestart (inloggen als Global Administrator in de browser).')
    return {'started': True}


def _uitvoeren() -> None:
    try:
        _inrichten()
        _JOB['done'] = True
    except Exception as e:  # noqa: BLE001
        _JOB['error'] = str(e)[:400]
        log.info('E-mail/agenda inrichten mislukt: %s', e)
    finally:
        _JOB['busy'] = False


def _inrichten() -> None:
    import msal
    from . import appid
    _stap('Browser geopend: log in als Global Administrator van Justdata en geef toestemming.')
    app = msal.PublicClientApplication(GRAPH_CLI, authority=f'https://login.microsoftonline.com/{appid.PARTNER_TENANT}')
    res = app.acquire_token_interactive(['https://graph.microsoft.com/Application.ReadWrite.All', 'https://graph.microsoft.com/AppRoleAssignment.ReadWrite.All',
                                         'https://graph.microsoft.com/Sites.ReadWrite.All'], prompt='select_account', timeout=300)
    if 'access_token' not in res:
        raise ApiFout('Inloggen mislukt of geannuleerd: ' + str(res.get('error_description') or res.get('error') or '')[:200])
    if (res.get('id_token_claims') or {}).get('tid') != appid.PARTNER_TENANT:
        raise ApiFout('Log in met een account van de Justdata-tenant.')
    s = requests.Session()
    s.headers['Authorization'] = 'Bearer ' + res['access_token']

    def g(m, pad, body=None):
        r = s.request(m, GB + pad, json=body, timeout=60)
        if r.status_code >= 400:
            msg = (r.json().get('error') or {}).get('message', '') if r.content else ''
            if r.status_code == 403:
                raise ApiFout(f'Microsoft weigert ({msg[:160]}). Dit moet een Global Administrator (of Privileged Role Administrator) doen.')
            raise ApiFout(f'Graph {r.status_code} bij {m} {pad.split("?")[0]}: {msg[:200]}')
        return r.json() if r.content else {}
    _stap('Ingelogd als ' + str((res.get('id_token_claims') or {}).get('preferred_username') or ''))
    apps = g('GET', f"/applications?$filter=appId eq '{appid.CLIENT_ID}'&$select=id,appId,requiredResourceAccess,passwordCredentials")['value']
    if not apps:
        raise ApiFout('De app-registratie van Justdata beheer is niet gevonden in deze tenant.')
    app_obj = apps[0]
    sp = g('GET', f"/servicePrincipals?$filter=appId eq '{appid.CLIENT_ID}'&$select=id")['value'][0]
    graph = g('GET', f"/servicePrincipals?$filter=appId eq '{GRAPH_ID}'&$select=id,appRoles")['value'][0]
    rollen = [r for r in graph.get('appRoles') or [] if r.get('value') in RECHTEN]
    # 1. rechten op de app-registratie (zodat ze in de portal kloppen), bestaande rechten blijven staan
    toegang = app_obj.get('requiredResourceAccess') or []
    gr = next((x for x in toegang if x.get('resourceAppId') == GRAPH_ID), None)
    if not gr:
        gr = {'resourceAppId': GRAPH_ID, 'resourceAccess': []}
        toegang.append(gr)
    bestaand = {(a['id'], a['type']) for a in gr['resourceAccess']}
    for r in rollen:
        if (r['id'], 'Role') not in bestaand:
            gr['resourceAccess'].append({'id': r['id'], 'type': 'Role'})
    g('PATCH', f"/applications/{app_obj['id']}", {'requiredResourceAccess': toegang})
    _stap('Rechten Calendars.ReadWrite, Mail.Send en Mail.Read op de app-registratie gezet.')
    # 2. beheerderstoestemming voor de toepassingsrechten
    al = g('GET', f"/servicePrincipals/{sp['id']}/appRoleAssignments")['value']
    for r in rollen:
        if not any(a.get('appRoleId') == r['id'] and a.get('resourceId') == graph['id'] for a in al):
            g('POST', f"/servicePrincipals/{sp['id']}/appRoleAssignments", {'principalId': sp['id'], 'resourceId': graph['id'], 'appRoleId': r['id']})
        _stap(f"Toestemming gegeven: {r['value']}.")
    # 3. geheim in de verborgen lijst (alleen nieuw als er geen geldig is)
    site = g('GET', '/sites/root?$select=id')['id']
    lijst = g('GET', f"/sites/{site}/lists?$filter=displayName eq '{LIJST}'&$select=id")['value']
    if not lijst:
        raise ApiFout('De verborgen koppelingenlijst bestaat nog niet; open eerst eenmaal Back-up of Instellingen in de app.')
    lid = lijst[0]['id']
    items = g('GET', f"/sites/{site}/lists/{lid}/items?$expand=fields($select=Title,Waarde)&$top=500")['value']
    item = next((i for i in items if (i.get('fields') or {}).get('Title') == 'agenda-app'), None)
    grens = (datetime.now(timezone.utc) + timedelta(days=60)).isoformat()
    if item:
        try:
            eind = json.loads(item['fields'].get('Waarde') or '{}').get('end', '')
        except ValueError:
            eind = ''
        if eind > grens:
            _stap(f'Geheim is nog geldig tot {eind[:10]}.')
            return _klaar()
    for cr in app_obj.get('passwordCredentials') or []:
        if cr.get('displayName') == GEHEIM_NAAM:
            g('POST', f"/applications/{app_obj['id']}/removePassword", {'keyId': cr['keyId']})
    eind = (datetime.now(timezone.utc) + timedelta(days=730)).replace(microsecond=0)
    nieuw = g('POST', f"/applications/{app_obj['id']}/addPassword",
              {'passwordCredential': {'displayName': GEHEIM_NAAM, 'endDateTime': eind.isoformat().replace('+00:00', 'Z')}})
    waarde = json.dumps({'secret': nieuw['secretText'], 'end': eind.isoformat()})
    if item:
        g('PATCH', f"/sites/{site}/lists/{lid}/items/{item['id']}/fields", {'Waarde': waarde})
    else:
        g('POST', f'/sites/{site}/lists/{lid}/items', {'fields': {'Title': 'agenda-app', 'Waarde': waarde}})
    _stap(f'Nieuw geheim aangemaakt (geldig tot {eind:%d-%m-%Y}) en veilig opgeslagen.')
    _klaar()


def _klaar() -> None:
    try:
        GEDEELD.lees_raw('agenda-app', 0)
    except ApiFout:
        pass
    _stap('Klaar. Microsoft kan er tot een paar minuten over doen voordat de nieuwe rechten werken.')


# ---------------------------------------------------------------- gedelegeerde rechten in de Justdata-tenant bijwerken (v2.90.1)
# Nieuwe app-versies vragen soms nieuwe gedelegeerde rechten (bijv. Universal Print). Bij klanten vult `rechten_compleet` dat via
# Partner Center aan; in de eigen Justdata-tenant moest opzetten_app.py opnieuw. Dit doet hetzelfde vanuit de app (Global Administrator).
_RJOB: dict = {'busy': False, 'steps': [], 'error': '', 'done': False}


def ontbrekende_scopes(c: Ctx) -> list[str]:
    """Gedelegeerde Graph-rechten die de app wil maar die niet in het huidige token van de eigen tenant staan."""
    from .auth import GRAPH_RECHTEN
    tok = c.staat.auth.token(c.staat.auth.home_tenant, 'graph', interactief=False)
    deel = tok.split('.')[1]
    scp = set((json.loads(base64.urlsafe_b64decode(deel + '=' * (-len(deel) % 4))).get('scp') or '').split())
    mist = [r for r in GRAPH_RECHTEN if r not in scp]
    try:   # Defender-API (v2.146.1): staat het recht op de app-registratie en is er toestemming in Justdata?
        c.staat.auth.token(c.staat.auth.home_tenant, 'mde', interactief=False)
    except Exception as e:  # noqa: BLE001
        if 'AADSTS' in str(e):
            mist.append('Defender: Ti.ReadWrite')
    return mist


@api('app.rechten.status')
def rechten_status(c: Ctx, b: dict) -> dict:
    try:
        mist = ontbrekende_scopes(c)
    except Exception as e:  # noqa: BLE001
        mist = [f'controle mislukt: {str(e)[:120]}']
    return {'missing': mist, 'job': dict(_RJOB, steps=list(_RJOB['steps']))}


@api('app.rechten.inrichten')
def rechten_inrichten(c: Ctx, b: dict) -> dict:
    with _lk:
        if _RJOB['busy']:
            return {'started': False}
        _RJOB.update(busy=True, steps=[], error='', done=False)
    staat = c.staat

    def doe():
        try:
            _rechten_bijwerken()
            staat.auth.vergeet(staat.auth.home_tenant)   # nieuw token met de nieuwe rechten
            _RJOB['done'] = True
        except Exception as e:  # noqa: BLE001
            _RJOB['error'] = str(e)[:400]
            log.info('Rechten Justdata-tenant bijwerken mislukt: %s', e)
        finally:
            _RJOB['busy'] = False
    threading.Thread(target=doe, daemon=True, name='rechten-inrichten').start()
    c.L('Rechten van de app in de Justdata-tenant bijwerken gestart (inloggen als Global Administrator in de browser).')
    return {'started': True}


def _rechten_bijwerken() -> None:
    import msal
    from . import appid
    from .auth import GRAPH_RECHTEN

    def stap(t):
        _RJOB['steps'].append(t)
        log.info('Rechten Justdata-tenant: %s', t)
    stap('Browser geopend: log in als Global Administrator van Justdata.')
    app = msal.PublicClientApplication(GRAPH_CLI, authority=f'https://login.microsoftonline.com/{appid.PARTNER_TENANT}')
    res = app.acquire_token_interactive(['https://graph.microsoft.com/Application.ReadWrite.All', 'https://graph.microsoft.com/DelegatedPermissionGrant.ReadWrite.All'],
                                        prompt='select_account', timeout=300)
    if 'access_token' not in res:
        raise ApiFout('Inloggen mislukt of geannuleerd: ' + str(res.get('error_description') or res.get('error') or '')[:200])
    if (res.get('id_token_claims') or {}).get('tid') != appid.PARTNER_TENANT:
        raise ApiFout('Log in met een account van de Justdata-tenant.')
    s = requests.Session()
    s.headers['Authorization'] = 'Bearer ' + res['access_token']

    def g(m, pad, body=None):
        r = s.request(m, GB + pad, json=body, timeout=60)
        if r.status_code >= 400:
            msg = (r.json().get('error') or {}).get('message', '') if r.content else ''
            if r.status_code == 403:
                raise ApiFout(f'Microsoft weigert ({msg[:160]}). Dit moet een Global Administrator doen.')
            raise ApiFout(f'Graph {r.status_code} bij {m} {pad.split("?")[0]}: {msg[:200]}')
        return r.json() if r.content else {}
    app_obj = g('GET', f"/applications?$filter=appId eq '{appid.CLIENT_ID}'&$select=id,requiredResourceAccess")['value'][0]
    sp = g('GET', f"/servicePrincipals?$filter=appId eq '{appid.CLIENT_ID}'&$select=id")['value'][0]
    graph = g('GET', f"/servicePrincipals?$filter=appId eq '{GRAPH_ID}'&$select=id,oauth2PermissionScopes")['value'][0]
    ids = {x['value']: x['id'] for x in graph.get('oauth2PermissionScopes') or []}
    # 1. op de app-registratie (bestaande rechten blijven staan)
    toegang = app_obj.get('requiredResourceAccess') or []
    gr = next((x for x in toegang if x.get('resourceAppId') == GRAPH_ID), None)
    if not gr:
        gr = {'resourceAppId': GRAPH_ID, 'resourceAccess': []}
        toegang.append(gr)
    heeft = {(a['id'], a['type']) for a in gr['resourceAccess']}
    nieuw = [r for r in GRAPH_RECHTEN if r in ids and (ids[r], 'Scope') not in heeft]
    for r in nieuw:
        gr['resourceAccess'].append({'id': ids[r], 'type': 'Scope'})
    if nieuw:
        g('PATCH', f"/applications/{app_obj['id']}", {'requiredResourceAccess': toegang})
    stap(f"App-registratie: {len(nieuw)} recht(en) erbij" + (f" ({', '.join(nieuw[:8])}{'...' if len(nieuw) > 8 else ''})" if nieuw else '') + '.')
    # 2. beheerderstoestemming voor iedereen in Justdata (bestaande scopes blijven)
    v = g('GET', f"/oauth2PermissionGrants?$filter=clientId eq '{sp['id']}' and resourceId eq '{graph['id']}'")['value']
    alle = [x for x in v if x.get('consentType') == 'AllPrincipals']
    oud = set((alle[0].get('scope') or '').split()) if alle else set()
    scope = ' '.join(sorted(oud | set(GRAPH_RECHTEN) | {'openid', 'profile', 'offline_access'}))
    if alle:
        g('PATCH', f"/oauth2PermissionGrants/{alle[0]['id']}", {'scope': scope})
    else:
        g('POST', '/oauth2PermissionGrants', {'clientId': sp['id'], 'consentType': 'AllPrincipals', 'resourceId': graph['id'], 'scope': scope})
    stap(f'Beheerderstoestemming bijgewerkt ({len(set(GRAPH_RECHTEN) - oud)} nieuw).')
    _mde_recht(g, app_obj, sp, stap)
    stap('Klaar: de app haalt nu een nieuw token op.')


def _mde_recht(g, app_obj: dict, sp: dict, stap) -> None:
    """Defender-API (WindowsDefenderATP, gedelegeerd Ti.ReadWrite) op de app-registratie, zodat klantkoppelingen het recht krijgen
    (AI buiten Copilot: AI-domeinen blokkeren met indicatoren). Lukt het niet, dan gaat de rest gewoon door."""
    from .auth import MDE_ID, MDE_RECHTEN
    try:
        v = g('GET', f"/servicePrincipals?$filter=appId eq '{MDE_ID}'&$select=id,oauth2PermissionScopes")['value']
        mde = v[0] if v else g('POST', '/servicePrincipals', {'appId': MDE_ID})
        ids = {x['value'].lower(): x['id'] for x in mde.get('oauth2PermissionScopes') or []}
        if not all(r.lower() in ids for r in MDE_RECHTEN):
            stap('Defender-API: recht Ti.ReadWrite niet gevonden in deze tenant; overgeslagen.')
            return
        app_nu = g('GET', f"/applications/{app_obj['id']}?$select=requiredResourceAccess")
        toegang = app_nu.get('requiredResourceAccess') or []
        blok = next((x for x in toegang if x.get('resourceAppId') == MDE_ID), None)
        if not blok:
            blok = {'resourceAppId': MDE_ID, 'resourceAccess': []}
            toegang.append(blok)
        heeft = {a['id'] for a in blok['resourceAccess']}
        nieuw = [r for r in MDE_RECHTEN if ids[r.lower()] not in heeft]
        for r in nieuw:
            blok['resourceAccess'].append({'id': ids[r.lower()], 'type': 'Scope'})
        if nieuw:
            g('PATCH', f"/applications/{app_obj['id']}", {'requiredResourceAccess': toegang})
        w = g('GET', f"/oauth2PermissionGrants?$filter=clientId eq '{sp['id']}' and resourceId eq '{mde['id']}'")['value']
        alle = [x for x in w if x.get('consentType') == 'AllPrincipals']
        scope = ' '.join(sorted(set((alle[0].get('scope') or '').split()) | set(MDE_RECHTEN))) if alle else ' '.join(MDE_RECHTEN)
        if alle:
            g('PATCH', f"/oauth2PermissionGrants/{alle[0]['id']}", {'scope': scope})
        else:
            g('POST', '/oauth2PermissionGrants', {'clientId': sp['id'], 'consentType': 'AllPrincipals', 'resourceId': mde['id'], 'scope': scope})
        stap('Defender-API: Ti.ReadWrite op de app-registratie en toestemming gegeven' + ('' if nieuw else ' (stond er al)') + '.')
    except Exception as e:  # noqa: BLE001
        stap(f'Defender-API: niet gelukt ({str(e)[:160]}); de rest is wel bijgewerkt.')
