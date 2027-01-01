"""SharePoint-beheer: actieve sites met opslag en de deelinstelling per site.

Gebruikt de SharePoint-beheer-API van de klant (https://<tenant>-admin.sharepoint.com), net als het
SharePoint-beheercentrum en de SharePoint Online-module (Set-SPOSite -SharingCapability).
Vereist bij de klant de rol SharePoint Administrator.
"""
from __future__ import annotations

import json as jsonlib
import logging
import re
import time

from xml.sax.saxutils import escape

from .clients import ApiFout, _sessie, _verstuur
from .context import Ctx, api, VERS

DELEN = {
    0: ('Disabled', 'Alleen personen in de organisatie'),
    3: ('ExistingExternalUserSharingOnly', 'Bestaande gasten'),
    1: ('ExternalUserSharingOnly', 'Nieuwe en bestaande gasten'),
    2: ('ExternalUserAndGuestSharing', 'Iedereen (ook anonieme links)'),
}
log = logging.getLogger('m365beheer')
SP_BEHEERDER = 'f28a1f50-f6e7-4571-818b-6a12f2af6b6c'   # rol SharePoint Administrator (overal hetzelfde ID)
TENANT_TYPE = '{268004ae-ef6b-4e9b-8425-127220d84719}'   # Microsoft.Online.SharePoint.TenantAdministration.Tenant
FOUT_ROL = 'Hiervoor heb je bij deze klant de rol SharePoint Administrator nodig. Controleer de GDAP-relatie.'


def _ms_melding(r) -> str:
    """De echte reden van SharePoint (body of diagnoseheader), voor het logboek en de melding."""
    try:
        j = r.json()
        m = (j.get('error') or {}).get('message') or (j.get('odata.error') or {}).get('message', {}).get('value') or j.get('error_description')
        if isinstance(m, dict):
            m = m.get('value')
        if m:
            return str(m)[:250]
    except ValueError:
        pass
    return (r.headers.get('x-ms-diagnostics') or r.headers.get('WWW-Authenticate') or r.text or r.reason or '')[:250]


def _token_info(token: str) -> str:
    """Alleen voor het logboek bij een weigering: welke rollen (wids) en rechten (scp) zitten in het token. Nooit het token zelf."""
    import base64
    import json as _json
    try:
        deel = token.split('.')[1]
        j = _json.loads(base64.urlsafe_b64decode(deel + '=' * (-len(deel) % 4)))
        wids = j.get('wids') or []
        return f"aud={j.get('aud')} rollen={len(wids)} SharePoint-beheerder={'ja' if SP_BEHEERDER in wids else 'nee'} scp={str(j.get('scp', ''))[:1200]} idtyp={j.get('idtyp', '')}"
    except Exception:  # noqa: BLE001
        return 'onleesbaar'


def _rollen(c: Ctx) -> list[str] | None:
    k = next((k for k in (c.staat.klanten or []) if k.get('id') == c.t.id), None)
    return list(k.get('roles') or []) if k else None


def _sp(c: Ctx, methode: str, pad: str, json=None, data=None, ctype=None, _opnieuw: bool = True, token: str = ''):
    """token: van het klantaccount zelf (auth.token_klant); leeg = je Justdata-account via GDAP."""
    t = c.t
    klant, token = bool(token), token or t.sp_token()
    h = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json;odata=nometadata'}
    if json is not None:
        h['Content-Type'] = 'application/json;odata=nometadata'
    if ctype:
        h['Content-Type'] = ctype
    r = _verstuur(_sessie(), methode, t.sp_admin() + pad, json=json, data=data, headers=h, timeout=120)
    if r.status_code in (401, 403):
        ms = _ms_melding(r)
        logging.getLogger('m365beheer').info('SharePoint %s bij %s (%s): %s | token: %s', r.status_code, t.naam, pad.split('?')[0], ms, _token_info(token))
        if klant:
            raise ApiFout(f'SharePoint weigert de toegang ({r.status_code}). Melding van Microsoft: {ms or "geen"}.', r.status_code)
        # Misschien ontbreekt het SharePoint-recht nog in de koppeling: aanvullen en één keer opnieuw (met een vers token)
        if _opnieuw and t.id != c.staat.auth.home_tenant and t.rechten_nu() == 'aangevuld':
            time.sleep(5)
            return _sp(c, methode, pad, json=json, data=data, ctype=ctype, _opnieuw=False)
        rollen = _rollen(c)
        if rollen is not None and 'SharePoint Administrator' not in rollen:
            raise ApiFout('Je GDAP-rollen bij deze klant bevatten geen SharePoint Administrator'
                          + (f" (wel: {', '.join(rollen)})" if rollen else '') + '. Voeg die rol toe aan de GDAP-relatie en aan de toewijzing voor jouw groep.',
                          r.status_code)
        raise ApiFout(f'SharePoint weigert de toegang ({r.status_code}). Melding van Microsoft: {ms or "geen"}. Controleer dat de GDAP-rol '
                      'SharePoint Administrator voor jou actief is (een nieuwe toewijzing kan tot een uur duren).', r.status_code)
    if r.status_code >= 400:
        try:
            j = r.json()
            tekst = (j.get('error') or {}).get('message') or j.get('odata.error', {}).get('message', {}).get('value') or r.text
        except ValueError:
            tekst = r.text
        raise ApiFout(f'SharePoint: {str(tekst)[:300]}', r.status_code)
    return r


def _sp_klant(c: Ctx, methode: str, pad: str, **kw):
    """Zoals _sp, maar met het beheeraccount van de klant als daarmee is ingelogd. Weigert SharePoint het Justdata-account (ook met de juiste
    GDAP-rol komt dat voor), dan biedt het scherm aan om met een beheeraccount van de klant in te loggen."""
    from .h_spmappen import KlantLoginNodig
    a = getattr(c.staat, 'auth', None)
    bij_klant = hasattr(a, 'token_klant') and c.t.id != getattr(a, 'home_tenant', None)
    eigen = (a.token_klant(c.t.id, c.t.sp_admin()) or '') if bij_klant else ''
    try:
        return _sp(c, methode, pad, token=eigen, **kw)
    except ApiFout as e:
        if e.status not in (401, 403) or not bij_klant:
            raise
        raise KlantLoginNodig(f"{'Het beheeraccount van de klant heeft geen toegang tot het SharePoint-beheer.' if eigen else str(e)} "
                              'Log in met een beheeraccount van de klant zelf (SharePoint-beheerder of globale beheerder; alleen deze sessie).', e.status) from e


# ------------------------------------------------------------------ tenantinstellingen (Get-/Set-SPOTenant)
# Microsoft noemt de OneDrive-instelling in de API ODBSharingCapability (in PowerShell heet hij OneDriveSharingCapability).
_CSOM_NAAM = {'OneDriveSharingCapability': 'ODBSharingCapability'}
_GEEN_TOEGANG = re.compile(r'access ?denied|unauthorized|not have permission|toegang geweigerd', re.I)


def _met_od(d: dict) -> dict:
    if d.get('OneDriveSharingCapability') is None and d.get('ODBSharingCapability') is not None:
        d['OneDriveSharingCapability'] = d['ODBSharingCapability']
    return d


def tenant_lees(c: Ctx) -> dict:
    """Alle tenantinstellingen van SharePoint en OneDrive."""
    return _met_od(_sp(c, 'GET', '/_api/SPO.Tenant').json())


def _csom(c: Ctx, acties: str, paden: str, token: str = '') -> list:
    """Eén CSOM-verzoek. Een fout van SharePoint komt met code 200 terug, in ErrorInfo; die staat altijd in het logboek."""
    xml = (f'<Request AddExpandoFieldTypeSuffix="true" SchemaVersion="15.0.0.0" LibraryVersion="16.0.0.0" ApplicationName="M365Beheer" '
           f'xmlns="http://schemas.microsoft.com/sharepoint/clientquery/2009"><Actions>{acties}</Actions><ObjectPaths>{paden}</ObjectPaths></Request>')
    r = _sp(c, 'POST', '/_vti_bin/client.svc/ProcessQuery', data=xml.encode('utf-8'), ctype='text/xml', token=token)
    try:
        j = jsonlib.loads(r.content.decode('utf-8-sig'))
    except ValueError as e:
        raise ApiFout('SharePoint gaf een onleesbaar antwoord; de instelling is mogelijk niet gewijzigd.') from e
    fout = (j[0] or {}).get('ErrorInfo') if isinstance(j, list) and j and isinstance(j[0], dict) else None
    if fout:
        tekst = str(fout.get('ErrorMessage') or fout)[:300]
        log.info('SharePoint-beheer: %s (%s)', tekst, fout.get('ErrorTypeName') or fout.get('ErrorCode') or '')
        raise ApiFout('SharePoint: ' + tekst, 403 if _GEEN_TOEGANG.search(f"{tekst} {fout.get('ErrorTypeName') or ''}") else 0)
    return j if isinstance(j, list) else []


def _tenant_object(c: Ctx, token: str = '') -> dict:
    """Het Tenant-object met alle instellingen en zijn identiteit (nodig om het te wijzigen)."""
    j = _csom(c, '<ObjectPath Id="4" ObjectPathId="3" /><Query Id="5" ObjectPathId="3"><Query SelectAllProperties="true"><Properties /></Query></Query>',
              f'<Constructor Id="3" TypeId="{TENANT_TYPE}" />', token)
    d = next((x for x in reversed(j) if isinstance(x, dict) and x.get('_ObjectIdentity_')), None)
    if not d:
        raise ApiFout('SharePoint gaf de instellingen van de organisatie niet terug.')
    return {k.split('$')[0].strip(): v for k, v in d.items()}


def _gelijk(nu, moet) -> bool:
    if isinstance(moet, bool):
        return bool(nu) is moet
    try:
        return int(nu) == int(moet)
    except (TypeError, ValueError):
        return False


def tenant_zet(c: Ctx, waarden: list[tuple[str, str, object]]) -> None:
    """Tenantinstellingen wijzigen: [(naam, 'Enum'|'Boolean'|'Int32', waarde)]. Eerst het object ophalen, dan wijzigen op zijn identiteit
    (zoals Set-SPOTenant en CLI for Microsoft 365), daarna nalezen of de waarde er echt staat. Is er ingelogd met een beheerder van de
    klant, dan met dat account."""
    from .h_compliance import RolOntbreekt
    a = getattr(c.staat, 'auth', None)
    eigen = ''
    if hasattr(a, 'token_klant') and c.t.id != getattr(a, 'home_tenant', None):
        eigen = a.token_klant(c.t.id, c.t.sp_admin()) or ''
    lijst = [(_CSOM_NAAM.get(n, n), t, v) for n, t, v in waarden]

    def tekst(t, v):
        return ('true' if v else 'false') if t == 'Boolean' else str(int(v))
    try:
        obj = _tenant_object(c, eigen)
        acties = ''.join(f'<SetProperty Id="{10 + i}" ObjectPathId="7" Name="{n}"><Parameter Type="{t}">{tekst(t, v)}</Parameter></SetProperty>'
                         for i, (n, t, v) in enumerate(lijst))
        ident = escape(str(obj['_ObjectIdentity_'])).replace('\n', '&#xA;')
        _csom(c, acties + f'<Method Name="Update" Id="{10 + len(lijst)}" ObjectPathId="7" />', f'<Identity Id="7" Name="{ident}" />', eigen)
    except ApiFout as e:
        if e.status not in (401, 403):
            raise
        raise RolOntbreekt('Het beheeraccount van de klant mag de SharePoint-instellingen niet wijzigen. Log in met een Global Administrator van de klant.' if eigen else
                           f'SharePoint staat het Justdata-account niet toe deze instelling te wijzigen ({e}). Log in met een Global Administrator van de klant.', 403) from e
    for i in range(3):
        nu = _tenant_object(c, eigen)
        mis = [n for n, _t, v in lijst if not _gelijk(nu.get(n), v)]
        if not mis:
            return
        time.sleep(2 + 2 * i)
    raise ApiFout(f"SharePoint nam de wijziging aan, maar houdt de oude waarde vast ({', '.join(f'{n} = {nu.get(n)}' for n in mis)}).")


def _naam_delen(v) -> str:
    try:
        return DELEN.get(int(v), (str(v), str(v)))[1]
    except (TypeError, ValueError):
        return str(v or '')


@api('sp.sites')
def sp_sites(c: Ctx, b: dict) -> dict:
    def ophalen() -> list[dict]:
        sites, start = [], None
        for _ in range(50):   # max 50 pagina's
            body = {'speFilter': {'IncludePersonalSite': 0, 'IncludeDetail': True, 'StartIndex': start, 'Template': None, 'Filter': None}}
            j = _sp_klant(c, 'POST', '/_api/SPO.Tenant/GetSitePropertiesFromSharePointByFilters', json=body).json()
            sites.extend(j.get('value') or [])
            start = j.get('_nextStartIndexById')
            if not start or start == '-1':
                break
        return sites
    alle = c.t.cache('spsites', ophalen, VERS, bool(b.get('fresh')))
    uit = []
    for s in alle:
        url = s.get('Url') or ''
        if '/personal/' in url or s.get('Status') not in (None, 'Active'):
            continue
        uit.append({'url': url, 'title': s.get('Title') or url, 'template': s.get('Template') or '',
                    'usedMb': float(s.get('StorageUsage') or 0), 'maxMb': float(s.get('StorageMaximumLevel') or 0),
                    'sharing': s.get('SharingCapability'), 'sharingText': _naam_delen(s.get('SharingCapability')),
                    'modified': s.get('LastContentModifiedDate') or '', 'owner': s.get('OwnerEmail') or s.get('Owner') or '',
                    'group': bool(s.get('GroupId')) and s.get('GroupId') != '00000000-0000-0000-0000-000000000000',
                    'groupId': '' if str(s.get('GroupId') or '').startswith('00000000-0000') else str(s.get('GroupId') or '').strip('{}')})
    uit.sort(key=lambda s: -s['usedMb'])
    tenant = {}
    try:
        tenant = _sp_klant(c, 'GET', '/_api/SPO.Tenant?$select=SharingCapability,StorageQuota,StorageQuotaAllocated').json()
    except ApiFout:
        pass
    return {'sites': uit, 'tenantSharing': tenant.get('SharingCapability'), 'tenantSharingText': _naam_delen(tenant.get('SharingCapability')),
            'tenantQuotaMb': tenant.get('StorageQuota'), 'options': [{'value': k, 'label': v[1]} for k, v in DELEN.items()]}


# Systeemsites van Microsoft (zoekcentrum, app-catalogus, Viva-/publishing-portals, MySite-host): geen eigenaar nodig
SYSTEEM_TEMPLATES = ('SRCHCEN', 'SPSMSITEHOST', 'POINTPUBLISHING', 'APPCATALOG', 'REDIRECTSITE', 'TENANTADMIN', 'SPSPERS')


def _naam_eigenaar(x: dict) -> str:
    return str(x.get('displayName') or x.get('mail') or x.get('userPrincipalName') or '')


def eigenaren(c: Ctx, sites: list[dict], max_los: int = 60) -> None:
    """Vult 'owner'/'owners' aan (in place). De beheer-API geeft bij groepssites (Teams/Microsoft 365-groep) geen eigenaar: daar zijn de
    eigenaren van de groep de eigenaar (Graph, $batch). Overige sites zonder eigenaar: sitebeheerder via GetSitePropertiesByUrl (CSOM,
    hooguit `max_los`). Systeemsites krijgen system=True en tellen niet als 'zonder eigenaar'."""
    for s in sites:
        s['system'] = str(s.get('template') or '').upper().startswith(SYSTEEM_TEMPLATES) or s.get('url', '').rstrip('/').endswith('/search')
    groep = [s for s in sites if s.get('groupId')]
    if groep:
        try:
            res = c.g.batch_all([f"/groups/{s['groupId']}/owners?$select=displayName,mail,userPrincipalName" for s in groep])
        except ApiFout as e:
            log.info('Groepseigenaren ophalen: %s', e)
            res = [None] * len(groep)
        for s, r in zip(groep, res):
            if isinstance(r, list):
                namen = [n for n in (_naam_eigenaar(x) for x in r) if n]
                s['owners'] = namen
                s['owner'] = ', '.join(namen[:3]) + (f' +{len(namen) - 3}' if len(namen) > 3 else '')
            elif isinstance(r, ApiFout) and r.status == 404:
                s['owner'], s['owners'] = '', []      # groep bestaat niet meer
    los = [s for s in sites if not s.get('groupId') and not s.get('owner') and not s.get('system')][:max_los]

    def een(s: dict) -> None:
        xml = (f'<Request AddExpandoFieldTypeSuffix="true" SchemaVersion="15.0.0.0" LibraryVersion="16.0.0.0" ApplicationName="M365Beheer" '
               f'xmlns="http://schemas.microsoft.com/sharepoint/clientquery/2009"><Actions>'
               f'<ObjectPath Id="2" ObjectPathId="1" /><ObjectPath Id="4" ObjectPathId="3" />'
               f'<Query Id="5" ObjectPathId="3"><Query SelectAllProperties="false"><Properties>'
               f'<Property Name="Owner" ScalarProperty="true" /><Property Name="OwnerEmail" ScalarProperty="true" />'
               f'<Property Name="OwnerName" ScalarProperty="true" /><Property Name="OwnerLoginName" ScalarProperty="true" />'
               f'</Properties></Query></Query></Actions><ObjectPaths><Constructor Id="1" TypeId="{TENANT_TYPE}" />'
               f'<Method Id="3" ParentId="1" Name="GetSitePropertiesByUrl"><Parameters><Parameter Type="String">{escape(s["url"])}</Parameter>'
               f'<Parameter Type="Boolean">true</Parameter></Parameters></Method></ObjectPaths></Request>')
        try:
            j = _sp(c, 'POST', '/_vti_bin/client.svc/ProcessQuery', data=xml.encode('utf-8'), ctype='text/xml').json()
        except (ApiFout, ValueError) as e:
            log.info('Site-eigenaar %s: %s', s['url'], e)
            return
        for x in j if isinstance(j, list) else []:
            if isinstance(x, dict) and ('OwnerEmail' in x or 'Owner' in x):
                n = x.get('OwnerName') or x.get('OwnerEmail') or ''
                login = str(x.get('OwnerLoginName') or x.get('Owner') or '')
                if not n and login and '|' not in login:
                    n = login
                if n:
                    s['owner'], s['owners'] = n, [n]
                return
    if los:
        from .clients import Draden
        with Draden(max_workers=4) as ex:
            list(ex.map(een, los))


@api('sp.sharing.set')
def sp_sharing_set(c: Ctx, b: dict) -> dict:
    """Deelinstelling van één site (zoals Set-SPOSite -SharingCapability), via de CSOM-beheer-API."""
    url, waarde = str(b['url']), int(b['value'])
    if waarde not in DELEN:
        raise ApiFout('Onbekende deelinstelling.')
    xml = (f'<Request AddExpandoFieldTypeSuffix="true" SchemaVersion="15.0.0.0" LibraryVersion="16.0.0.0" ApplicationName="M365Beheer" '
           f'xmlns="http://schemas.microsoft.com/sharepoint/clientquery/2009"><Actions>'
           f'<ObjectPath Id="2" ObjectPathId="1" /><ObjectPath Id="4" ObjectPathId="3" />'
           f'<SetProperty Id="5" ObjectPathId="3" Name="SharingCapability"><Parameter Type="Enum">{waarde}</Parameter></SetProperty>'
           f'<Method Name="Update" Id="6" ObjectPathId="3" /></Actions><ObjectPaths>'
           f'<Constructor Id="1" TypeId="{TENANT_TYPE}" />'
           f'<Method Id="3" ParentId="1" Name="GetSitePropertiesByUrl"><Parameters><Parameter Type="String">{escape(url)}</Parameter>'
           f'<Parameter Type="Boolean">false</Parameter></Parameters></Method></ObjectPaths></Request>')
    r = _sp_klant(c, 'POST', '/_vti_bin/client.svc/ProcessQuery', data=xml.encode('utf-8'), ctype='text/xml')
    try:
        j = r.json()
        fout = (j[0] or {}).get('ErrorInfo') if isinstance(j, list) and j else None
    except ValueError:
        fout = None
    if fout:
        tekst = fout.get('ErrorMessage') or str(fout)
        if 'sharing' in tekst.lower() and ('tenant' in tekst.lower() or 'organization' in tekst.lower()):
            tekst = 'Deze instelling is ruimer dan wat de organisatie toestaat. Verruim eerst de deelinstelling op organisatieniveau.'
        elif _GEEN_TOEGANG.search(f"{tekst} {fout.get('ErrorTypeName') or ''}"):
            from .h_spmappen import KlantLoginNodig
            raise KlantLoginNodig(f'SharePoint staat dit account niet toe deze instelling te wijzigen ({tekst}). Log in met een beheeraccount van de klant zelf '
                                  '(SharePoint-beheerder of globale beheerder; alleen deze sessie).', 403)
        raise ApiFout(f'SharePoint: {tekst}')
    c.t.weg('spsites')
    c.L(f"Delen voor {url}: {DELEN[waarde][1]}.")
    return {}
