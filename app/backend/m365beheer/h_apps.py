"""App-registraties en Enterprise-apps (v2.89): aanmaken, bewerken, geheimen en certificaten, API-rechten en beheerderstoestemming,
eigenaren, gebruikers en groepen, verwijderen en terugzetten, galerie, en bulkacties.

Graph v1.0 /applications, /servicePrincipals, /oauth2PermissionGrants, appRoleAssignments, /directory/deletedItems,
/applicationTemplates. Aanmeldactiviteit per app (beta /reports/servicePrincipalSignInActivities) als het kan.
Gedelegeerde rechten: Application.ReadWrite.All, AppRoleAssignment.ReadWrite.All, DelegatedPermissionGrant.ReadWrite.All.
GDAP-rol: Application Administrator (of Cloud Application Administrator). Toestemming voor toepassingsrechten van Microsoft Graph
mag Microsoft alleen door een globale beheerder of Privileged Role Administrator laten geven: dan geeft de app de
toestemmingslink voor de klant. Een nieuw geheim wordt één keer getoond (zoals in Azure) en nooit gelogd of bewaard.
NIET getest met een echte tenant.
"""
from __future__ import annotations

import base64
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from datetime import datetime, timedelta, timezone

from .clients import ACHTER_POOL, ApiFout, achtergrond_fn, parallel
from .context import Ctx, VERS, VERS_ACHTER, api
from .h_migapp import na_aanmaak, sp_maak

log = logging.getLogger('m365beheer')
GRAPH_APP = '00000003-0000-0000-c000-000000000000'
BEKENDE_API = [GRAPH_APP, '00000002-0000-0ff1-ce00-000000000000', '00000003-0000-0ff1-ce00-000000000000', '00000007-0000-0000-c000-000000000000',
               'c5393580-f805-4401-95e8-94b7a6ef2fc2', '797f4846-ba00-4fd7-ba43-dac1f8f63013']
MICROSOFT = {'f8cdef31-a31e-4b4a-93e4-5f571e91255a', '72f988bf-86f1-41af-91ab-2d7cd011db47', 'cdc5aeea-15c5-4db6-b079-fcadd2505dc2', '33e01921-4d64-4f8c-a055-5bdaffd5e33d'}
# Rechten waarmee een app (bijna) alles kan: in het overzicht gemarkeerd
RISICO = {'Directory.ReadWrite.All', 'Application.ReadWrite.All', 'AppRoleAssignment.ReadWrite.All', 'RoleManagement.ReadWrite.Directory', 'Mail.ReadWrite',
          'Mail.Send', 'Mail.Read', 'Files.ReadWrite.All', 'Sites.FullControl.All', 'Sites.ReadWrite.All', 'User.ReadWrite.All', 'Group.ReadWrite.All',
          'full_access_as_app', 'Exchange.ManageAsApp', 'Directory.AccessAsUser.All', 'Policy.ReadWrite.ConditionalAccess', 'Calendars.ReadWrite',
          'Contacts.ReadWrite', 'MailboxSettings.ReadWrite', 'DeviceManagementConfiguration.ReadWrite.All', 'UserAuthenticationMethod.ReadWrite.All'}
PUBLIEK = {'AzureADMyOrg': 'Alleen deze organisatie', 'AzureADMultipleOrgs': 'Elke organisatie (multi-tenant)',
           'AzureADandPersonalMicrosoftAccount': 'Elke organisatie en persoonlijke Microsoft-accounts', 'PersonalMicrosoftAccount': 'Alleen persoonlijke Microsoft-accounts'}
SSO = {'saml': 'SAML', 'password': 'Wachtwoord', 'oidc': 'OpenID Connect', 'notSupported': '', 'linked': 'Gekoppeld', '': ''}
_R: dict = {}           # (tenant, appId of id) -> resource-app (rechten met namen)
_lk = threading.Lock()


def _rollen(c: Ctx) -> list[str] | None:
    k = next((k for k in (c.staat.klanten or []) if k.get('id') == c.t.id), None)
    return list(k.get('roles') or []) if k else None


def _a(c: Ctx, fn):
    """Bij 401/403: rechten aanvullen en één keer opnieuw; daarna een melding met wat er ontbreekt."""
    try:
        return fn()
    except ApiFout as e:
        if e.status not in (401, 403):
            raise
        if c.t.id != c.staat.auth.home_tenant and c.t.rechten_nu() == 'aangevuld':
            c.staat.auth.vergeet(c.t.id)
            try:
                return fn()
            except ApiFout as e2:
                if e2.status not in (401, 403):
                    raise
                e = e2
        rollen = _rollen(c) or []
        if rollen and not {'Application Administrator', 'Cloud Application Administrator', 'Global Administrator'} & set(rollen):
            raise ApiFout('Hiervoor is de GDAP-rol Application Administrator nodig; die zit niet in jouw toewijzing bij deze klant.', e.status) from None
        raise ApiFout(f'Microsoft weigert dit ({e.status}): {str(e)[:250]}', e.status) from None


def _nu() -> datetime:
    return datetime.now(timezone.utc)


def _dt(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')) if s else None
    except ValueError:
        return None


def _cred(x: dict, soort: str) -> dict:
    eind = _dt(x.get('endDateTime'))
    dagen = int((eind - _nu()).total_seconds() // 86400) if eind else None
    return {'keyId': x.get('keyId'), 'name': x.get('displayName') or '', 'start': x.get('startDateTime') or '', 'end': x.get('endDateTime') or '',
            'days': dagen, 'hint': x.get('hint') or '', 'type': soort, 'thumb': x.get('customKeyIdentifier') or ''}


def _res(c: Ctx, appid: str = '', spid: str = '') -> dict | None:
    """Resource-app (API) met de namen van zijn rechten, per tenant onthouden."""
    sl = (c.t.id, appid or spid)
    with _lk:
        if sl in _R:
            return _R[sl]
    sel = '$select=id,appId,displayName,appRoles,oauth2PermissionScopes,publisherName'
    try:
        if appid:
            l = c.g.all(f"/servicePrincipals?$filter=appId eq '{appid}'&{sel}")
            sp = l[0] if l else None
        else:
            sp = c.g.get(f'/servicePrincipals/{spid}?{sel}')
    except ApiFout as e:
        if e.status != 404:   # haperde even: niet onthouden, anders heet deze API tot het afsluiten 'niet gevonden'
            return None
        sp = None
    x = None
    if sp:
        x = {'id': sp['id'], 'appId': sp.get('appId'), 'name': sp.get('displayName') or '',
             'roles': {r['id']: {'value': r.get('value') or '', 'name': r.get('displayName') or '', 'desc': r.get('description') or ''} for r in sp.get('appRoles') or []},
             'scopes': {s['id']: {'value': s.get('value') or '', 'name': s.get('adminConsentDisplayName') or '', 'desc': s.get('adminConsentDescription') or '',
                                  'admin': s.get('type') == 'Admin'} for s in sp.get('oauth2PermissionScopes') or []}}
    with _lk:
        _R[sl] = x
        if x:
            _R[(c.t.id, x['appId'])] = x
            _R[(c.t.id, x['id'])] = x
    return x


def _activiteit(c: Ctx) -> dict:
    """appId -> laatste aanmelding (beta-rapport; vereist Entra ID P1). Leeg als het niet kan."""
    try:
        l = c.g.all('https://graph.microsoft.com/beta/reports/servicePrincipalSignInActivities?$top=999')
    except ApiFout:
        return {}
    return {x.get('appId'): ((x.get('lastSignInActivity') or {}).get('lastSignInDateTime') or '') for x in l}


# ---------------------------------------------------------------- overzicht
SP_SEL = ('$select=id,appId,displayName,accountEnabled,appOwnerOrganizationId,servicePrincipalType,'
          'appRoleAssignmentRequired,homepage,preferredSingleSignOnMode,publisherName,verifiedPublisher,tags,info,notes')
SNEL_WACHT = 2.5   # zo lang mag de volledige lijst duren; daarna eerst de snelle lijst tonen


@api('apps.list')
def apps_list(c: Ctx, b: dict) -> dict:
    """v2.116.14: een klant kan duizenden service principals hebben (vooral van Microsoft); die allemaal pagina voor pagina ophalen
    duurde 20-30 s. Nu: is de volledige lijst bekend, dan direct (30 s vers, daarna op de achtergrond ververst). Anders de volledige
    lijst op de achtergrond, en na hooguit SNEL_WACHT de snelle lijst (alle app-registraties + Enterprise-apps met de tag
    WindowsAzureActiveDirectoryIntegratedApp, de standaardweergave) met partial=True; de interface vraagt dan opnieuw tot hij compleet is."""
    t = c.t
    vers = bool(b.get('fresh'))
    item = None if vers else t._cache.get('apps.list')
    if item and time.time() - item[0] < VERS + VERS_ACHTER:
        return t.cache('apps.list', lambda: _apps_list(c, True), VERS)
    vol = ACHTER_POOL.submit(achtergrond_fn(lambda: t.cache('apps.list', lambda: _apps_list(c, True), VERS, vers)))
    try:
        return vol.result(timeout=SNEL_WACHT)
    except FutTimeout:
        pass
    snel = t.cache('apps.list.snel', lambda: _apps_list(c, False), VERS, vers)
    if vol.done() and not vol.exception():
        return vol.result()
    return {**snel, 'partial': True}


def _apps_list(c: Ctx, volledig: bool = True) -> dict:
    """Alle app-registraties en Enterprise-apps (met risico, eigenaar-organisatie, verlopende geheimen en laatste aanmelding).
    volledig=False: alleen de service principals met de Enterprise-app-tag (snel, zonder de duizenden Microsoft-apps)."""
    g = c.g
    tid = c.t.id
    begin = time.time()

    def sp_ophalen():
        if not volledig:
            try:
                return g.all(f"/servicePrincipals?$filter=tags/any(t:t eq 'WindowsAzureActiveDirectoryIntegratedApp')&$top=999&{SP_SEL}")
            except ApiFout as e:
                if e.status in (401, 403):
                    raise
                log.info('Apps: snelle lijst (tag-filter) lukte niet (%s); volledige lijst', str(e)[:150])
        return g.all(f'/servicePrincipals?$top=999&{SP_SEL}')

    def ophalen():
        r = parallel({
            'reg': lambda: g.all('/applications?$top=999&$select=id,appId,displayName,createdDateTime,signInAudience,passwordCredentials,keyCredentials,'
                                 'requiredResourceAccess,web,spa,publicClient,notes,isFallbackPublicClient,identifierUris'),
            'sp': sp_ophalen,
            'grants': lambda: g.all('/oauth2PermissionGrants?$top=999'),
            'act': lambda: _activiteit(c),
        })
        if isinstance(r['reg'], Exception):
            raise r['reg']
        if isinstance(r['sp'], Exception):
            raise r['sp']
        return r
    r = _a(c, ophalen)
    sps = r['sp']
    act = r['act'] if isinstance(r['act'], dict) else {}
    per_app = {s.get('appId'): s for s in sps}
    gedel: dict = {}
    for gr in (r['grants'] if isinstance(r['grants'], list) else []):
        x = gedel.setdefault(gr.get('clientId'), {'scopes': set(), 'all': False, 'users': set()})
        x['scopes'].update((gr.get('scope') or '').split())
        if gr.get('consentType') == 'AllPrincipals':
            x['all'] = True
        elif gr.get('principalId'):
            x['users'].add(gr['principalId'])

    regs = []
    for a in r['reg']:
        creds = [_cred(x, 'secret') for x in a.get('passwordCredentials') or []] + [_cred(x, 'cert') for x in a.get('keyCredentials') or []]
        dagen = [x['days'] for x in creds if x['days'] is not None]
        n_rechten = sum(len(x.get('resourceAccess') or []) for x in a.get('requiredResourceAccess') or [])
        sp = per_app.get(a.get('appId'))
        regs.append({'id': a['id'], 'appId': a.get('appId'), 'name': a.get('displayName') or '', 'created': a.get('createdDateTime') or '',
                     'audience': a.get('signInAudience') or '', 'audienceNl': PUBLIEK.get(a.get('signInAudience') or '', a.get('signInAudience') or ''),
                     'secrets': sum(1 for x in creds if x['type'] == 'secret'), 'certs': sum(1 for x in creds if x['type'] == 'cert'),
                     'nextDays': min(dagen) if dagen else None, 'permissions': n_rechten, 'spId': sp['id'] if sp else '',
                     'redirects': len(((a.get('web') or {}).get('redirectUris') or [])) + len(((a.get('spa') or {}).get('redirectUris') or [])) + len(((a.get('publicClient') or {}).get('redirectUris') or [])),
                     'lastSignIn': act.get(a.get('appId'), ''), 'notes': a.get('notes') or ''})
    regs.sort(key=lambda x: x['name'].lower())

    # toepassingsrechten per Enterprise-app (alleen apps die niet van Microsoft zijn), parallel
    ent = []
    for s in sps:
        tags = s.get('tags') or []
        org = s.get('appOwnerOrganizationId') or ''
        soort = 'eigen' if org == tid else 'microsoft' if org in MICROSOFT or s.get('publisherName') in ('Microsoft Services', 'Microsoft Corporation') else 'extern'
        if s.get('servicePrincipalType') not in (None, 'Application'):
            continue   # managed identities en oude soorten niet in de lijst
        ent.append({'id': s['id'], 'appId': s.get('appId'), 'name': s.get('displayName') or '', 'enabled': s.get('accountEnabled', True) is not False,
                    'assignmentRequired': bool(s.get('appRoleAssignmentRequired')), 'visible': 'HideApp' not in tags,
                    'enterprise': 'WindowsAzureActiveDirectoryIntegratedApp' in tags or soort != 'microsoft', 'kind': soort,
                    'publisher': (s.get('verifiedPublisher') or {}).get('displayName') or s.get('publisherName') or '',
                    'verified': bool((s.get('verifiedPublisher') or {}).get('verifiedPublisherId')), 'sso': SSO.get(s.get('preferredSingleSignOnMode') or '', s.get('preferredSingleSignOnMode') or ''),
                    'homepage': s.get('homepage') or '', 'logo': (s.get('info') or {}).get('logoUrl') or '', 'lastSignIn': act.get(s.get('appId'), ''),
                    'delegated': sorted((gedel.get(s['id']) or {}).get('scopes') or []), 'delegatedAll': bool((gedel.get(s['id']) or {}).get('all')),
                    'delegatedUsers': len((gedel.get(s['id']) or {}).get('users') or []), 'application': [], 'risk': []})
    kandidaten = [e for e in ent if e['kind'] != 'microsoft'][:400]

    # v2.108: via Graph $batch (20 per aanvraag) i.p.v. per app een losse aanvraag (was 77 s bij een klant met veel apps)
    lijsten = g.batch_all([f"/servicePrincipals/{e['id']}/appRoleAssignments?$top=999" for e in kandidaten])
    resources = {x.get('resourceId') for l in lijsten if isinstance(l, list) for x in l} - {None, ''}
    with ThreadPoolExecutor(max_workers=6) as ex:   # de paar resource-apps (Graph, Exchange, SharePoint...) vooraf, tegelijk
        list(ex.map(lambda rid: _res(c, spid=rid), resources))
    for e, l in zip(kandidaten, lijsten):
        for x in (l if isinstance(l, list) else []):
            res = _res(c, spid=x.get('resourceId') or '')
            rol = ((res or {}).get('roles') or {}).get(x.get('appRoleId')) or {}
            e['application'].append(f"{rol.get('value') or x.get('appRoleId')} ({x.get('resourceDisplayName') or (res or {}).get('name', '')})")
            if rol.get('value') in RISICO:
                e['risk'].append(rol['value'])
    for e in ent:
        e['risk'] += [s for s in e['delegated'] if s in RISICO]
        e['risk'] = sorted(set(e['risk']))
    ent.sort(key=lambda x: (x['kind'] == 'microsoft', x['name'].lower()))
    log.info('Apps %s opgehaald in %.1f s (%s service principals, %s registraties)', 'volledig' if volledig else 'snel', time.time() - begin, len(sps), len(regs))
    return {'registrations': regs, 'enterprise': ent, 'tenantId': tid, 'activity': bool(act),
            'portal': f'https://entra.microsoft.com/{tid}/#view/Microsoft_AAD_IAM/StartboardApplicationsMenuBlade/~/AppAppsPreview'}


# ---------------------------------------------------------------- app-registratie: detail
def _rechten(c: Ctx, rra: list, sp_id: str) -> list[dict]:
    """requiredResourceAccess met namen en of er toestemming is (gedelegeerd: AllPrincipals-grant; toepassing: appRoleAssignment)."""
    gegeven_d: dict = {}
    gegeven_a: dict = {}
    if sp_id:
        r = parallel({'d': lambda: c.g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp_id}'"),
                      'a': lambda: c.g.all(f'/servicePrincipals/{sp_id}/appRoleAssignments?$top=999')})
        for gr in (r['d'] if isinstance(r['d'], list) else []):
            if gr.get('consentType') == 'AllPrincipals':
                gegeven_d.setdefault(gr.get('resourceId'), set()).update((gr.get('scope') or '').split())
        for x in (r['a'] if isinstance(r['a'], list) else []):
            gegeven_a.setdefault(x.get('resourceId'), set()).add(x.get('appRoleId'))
    uit = []
    for blok in rra or []:
        res = _res(c, appid=blok.get('resourceAppId') or '')
        for ra in blok.get('resourceAccess') or []:
            if ra.get('type') == 'Role':
                info = ((res or {}).get('roles') or {}).get(ra['id']) or {}
                ok = bool(res and ra['id'] in gegeven_a.get(res['id'], set()))
            else:
                info = ((res or {}).get('scopes') or {}).get(ra['id']) or {}
                ok = bool(res and info.get('value') in gegeven_d.get(res['id'], set()))
            uit.append({'resourceAppId': blok.get('resourceAppId'), 'resource': (res or {}).get('name') or blok.get('resourceAppId'), 'id': ra['id'],
                        'type': 'Toepassing' if ra.get('type') == 'Role' else 'Gedelegeerd', 'raw': ra.get('type'), 'value': info.get('value') or ra['id'],
                        'name': info.get('name') or '', 'desc': info.get('desc') or '', 'admin': ra.get('type') == 'Role' or bool(info.get('admin')),
                        'consented': ok, 'risk': info.get('value') in RISICO})
    return uit


@api('apps.reg.detail')
def apps_reg_detail(c: Ctx, b: dict) -> dict:
    aid = str(b.get('id') or '')

    def ophalen():
        r = parallel({'a': lambda: c.g.get(f'/applications/{aid}'), 'o': lambda: c.g.all(f'/applications/{aid}/owners?$select=id,displayName,userPrincipalName')})
        if isinstance(r['a'], Exception):
            raise r['a']
        return r
    r = _a(c, ophalen)
    a = r['a']
    sp = None
    try:
        l = c.g.all(f"/servicePrincipals?$filter=appId eq '{a.get('appId')}'&$select=id,accountEnabled")
        sp = l[0] if l else None
    except ApiFout:
        pass
    web = a.get('web') or {}
    return {'id': a['id'], 'appId': a.get('appId'), 'name': a.get('displayName') or '', 'created': a.get('createdDateTime') or '', 'notes': a.get('notes') or '',
            'audience': a.get('signInAudience') or '', 'tenantId': c.t.id, 'spId': (sp or {}).get('id') or '',
            'web': web.get('redirectUris') or [], 'spa': (a.get('spa') or {}).get('redirectUris') or [], 'public': (a.get('publicClient') or {}).get('redirectUris') or [],
            'logoutUrl': web.get('logoutUrl') or '', 'homepage': web.get('homePageUrl') or '',
            'idToken': bool((web.get('implicitGrantSettings') or {}).get('enableIdTokenIssuance')), 'accessToken': bool((web.get('implicitGrantSettings') or {}).get('enableAccessTokenIssuance')),
            'publicFlows': bool(a.get('isFallbackPublicClient')), 'identifierUris': a.get('identifierUris') or [],
            'secrets': [_cred(x, 'secret') for x in a.get('passwordCredentials') or []], 'certs': [_cred(x, 'cert') for x in a.get('keyCredentials') or []],
            'permissions': _rechten(c, a.get('requiredResourceAccess') or [], (sp or {}).get('id') or ''),
            'appRoles': [{'id': x['id'], 'name': x.get('displayName') or '', 'value': x.get('value') or '', 'desc': x.get('description') or '', 'enabled': x.get('isEnabled', True),
                          'members': x.get('allowedMemberTypes') or []} for x in a.get('appRoles') or []],
            'owners': [{'id': o['id'], 'name': o.get('displayName') or '', 'upn': o.get('userPrincipalName') or ''} for o in (r['o'] if isinstance(r['o'], list) else [])],
            'consentUrl': f"https://login.microsoftonline.com/{c.t.id}/adminconsent?client_id={a.get('appId')}",
            'portal': f"https://entra.microsoft.com/{c.t.id}/#view/Microsoft_AAD_RegisteredApps/ApplicationMenuBlade/~/Overview/appId/{a.get('appId')}"}


# ---------------------------------------------------------------- app-registratie: wijzigen
def _uris(l) -> list[str]:
    uit = []
    for u in l or []:
        u = str(u).strip()
        if not u:
            continue
        if not re.match(r'^(https://|http://localhost|ms-appx-web://|msal[0-9a-f-]+://|[a-z][a-z0-9+.-]*://)', u, re.I):
            raise ApiFout(f'Ongeldige redirect-URI: {u} (begin met https://, http://localhost of een app-schema).')
        uit.append(u[:256])
    return list(dict.fromkeys(uit))


@api('apps.reg.create')
def apps_reg_create(c: Ctx, b: dict) -> dict:
    """{name, audience, platform: web|spa|public|'' , redirect, sp: bool}"""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de app een naam.')
    body: dict = {'displayName': naam[:120], 'signInAudience': b.get('audience') if b.get('audience') in PUBLIEK else 'AzureADMyOrg'}
    if b.get('redirect') and b.get('platform') in ('web', 'spa', 'public'):
        body[{'web': 'web', 'spa': 'spa', 'public': 'publicClient'}[b['platform']]] = {'redirectUris': _uris([b['redirect']])}
    a = _a(c, lambda: c.g.post('/applications', body))
    sp_id = ''
    if b.get('sp', True):
        try:
            sp_id = sp_maak(c.g, a['appId'])
        except ApiFout as e:
            log.info('Service principal bij nieuwe app: %s', str(e)[:150])
    c.L(f"App-registratie '{naam}' aangemaakt (app-ID {a.get('appId')}).")
    return {'id': a['id'], 'appId': a.get('appId'), 'spId': sp_id}


@api('apps.reg.save')
def apps_reg_save(c: Ctx, b: dict) -> dict:
    """{id, name?, notes?, audience?, web?, spa?, public?, logoutUrl?, homepage?, idToken?, accessToken?, publicFlows?, identifierUris?}"""
    aid = str(b.get('id') or '')
    body: dict = {}
    if 'name' in b:
        if not str(b['name']).strip():
            raise ApiFout('De naam mag niet leeg zijn.')
        body['displayName'] = str(b['name']).strip()[:120]
    if 'notes' in b:
        body['notes'] = str(b['notes'] or '')[:1024] or None
    if b.get('audience') in PUBLIEK:
        body['signInAudience'] = b['audience']
    if any(k in b for k in ('web', 'logoutUrl', 'homepage', 'idToken', 'accessToken')):
        w: dict = {}
        if 'web' in b:
            w['redirectUris'] = _uris(b['web'])
        if 'logoutUrl' in b:
            w['logoutUrl'] = str(b['logoutUrl'] or '').strip() or None
        if 'homepage' in b:
            w['homePageUrl'] = str(b['homepage'] or '').strip() or None
        if 'idToken' in b or 'accessToken' in b:
            w['implicitGrantSettings'] = {'enableIdTokenIssuance': bool(b.get('idToken')), 'enableAccessTokenIssuance': bool(b.get('accessToken'))}
        body['web'] = w
    if 'spa' in b:
        body['spa'] = {'redirectUris': _uris(b['spa'])}
    if 'public' in b:
        body['publicClient'] = {'redirectUris': _uris(b['public'])}
    if 'publicFlows' in b:
        body['isFallbackPublicClient'] = bool(b['publicFlows'])
    if 'identifierUris' in b:
        body['identifierUris'] = [str(x).strip() for x in b['identifierUris'] or [] if str(x).strip()]
    if not body:
        raise ApiFout('Niets om op te slaan.')
    _a(c, lambda: c.g.patch(f'/applications/{aid}', body))
    c.L(f"App-registratie '{b.get('label') or body.get('displayName') or aid}' bijgewerkt ({', '.join(body)}).")
    return {}


@api('apps.reg.secret.add')
def apps_reg_secret_add(c: Ctx, b: dict) -> dict:
    """{id, name, months}: nieuw clientgeheim. De waarde gaat één keer terug naar het venster; nooit in een logboek."""
    aid = str(b.get('id') or '')
    maanden = min(24, max(1, int(b.get('months') or 6)))
    eind = (_nu() + timedelta(days=round(maanden * 30.5))).strftime('%Y-%m-%dT%H:%M:%SZ')
    r = _a(c, lambda: c.g.post(f'/applications/{aid}/addPassword', {'passwordCredential': {'displayName': str(b.get('name') or 'Justdata beheer')[:60], 'endDateTime': eind}}))
    c.L(f"Nieuw clientgeheim '{b.get('name') or ''}' bij app '{b.get('label') or aid}', geldig {maanden} maanden (waarde niet gelogd).")
    return {'secret': r.get('secretText') or '', 'keyId': r.get('keyId'), 'end': r.get('endDateTime')}


@api('apps.reg.secret.remove')
def apps_reg_secret_remove(c: Ctx, b: dict) -> dict:
    aid = str(b.get('id') or '')
    _a(c, lambda: c.g.post(f'/applications/{aid}/removePassword', {'keyId': b.get('keyId')}))
    c.L(f"Clientgeheim '{b.get('name') or b.get('keyId')}' verwijderd bij app '{b.get('label') or aid}'.")
    return {}


@api('apps.reg.cert.add')
def apps_reg_cert_add(c: Ctx, b: dict) -> dict:
    """{id, name, data}: openbaar certificaat (.cer/.crt/.pem, base64 of PEM). Kan alleen als de app nog geen certificaat heeft
    (Microsoft vraagt bij bestaande certificaten een bewijs met de privésleutel; dat heeft de app niet)."""
    aid = str(b.get('id') or '')
    ruw = str(b.get('data') or '')
    m = re.search(r'-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----', ruw, re.S)
    b64 = re.sub(r'\s', '', m.group(1) if m else ruw)
    try:
        der = base64.b64decode(b64, validate=True)
    except ValueError as e:
        raise ApiFout('Dit is geen geldig certificaat (.cer, .crt of .pem, alleen het openbare deel).') from e
    try:
        from cryptography import x509
        cert = x509.load_der_x509_certificate(der)
        eind = cert.not_valid_after_utc if hasattr(cert, 'not_valid_after_utc') else cert.not_valid_after.replace(tzinfo=timezone.utc)
        begin = cert.not_valid_before_utc if hasattr(cert, 'not_valid_before_utc') else cert.not_valid_before.replace(tzinfo=timezone.utc)
    except Exception as e:  # noqa: BLE001
        raise ApiFout('Dit certificaat kan niet worden gelezen. Gebruik het openbare deel (.cer/.crt/.pem), geen .pfx.') from e
    huidig = _a(c, lambda: c.g.get(f'/applications/{aid}?$select=keyCredentials')).get('keyCredentials') or []
    if huidig:
        raise ApiFout('Deze app heeft al een certificaat. Microsoft laat een extra certificaat alleen toevoegen met een bewijs van de bestaande '
                      'privésleutel; doe dit in het Entra-beheercentrum (knop Entra) of verwijder eerst het bestaande certificaat.')
    body = {'keyCredentials': [{'type': 'AsymmetricX509Cert', 'usage': 'Verify', 'key': base64.b64encode(der).decode(), 'displayName': f"CN={str(b.get('name') or 'certificaat')[:60]}",
                                'startDateTime': begin.strftime('%Y-%m-%dT%H:%M:%SZ'), 'endDateTime': eind.strftime('%Y-%m-%dT%H:%M:%SZ')}]}
    _a(c, lambda: c.g.patch(f'/applications/{aid}', body))
    c.L(f"Certificaat toegevoegd aan app '{b.get('label') or aid}' (geldig tot {eind:%d-%m-%Y}).")
    return {}


@api('apps.reg.cert.remove')
def apps_reg_cert_remove(c: Ctx, b: dict) -> dict:
    """{id, keyId}: certificaat weg. Kan alleen als het het enige is (zie apps.reg.cert.add)."""
    aid = str(b.get('id') or '')
    huidig = _a(c, lambda: c.g.get(f'/applications/{aid}?$select=keyCredentials')).get('keyCredentials') or []
    rest = [k for k in huidig if k.get('keyId') != b.get('keyId')]
    if rest:
        raise ApiFout('Deze app heeft meerdere certificaten. Microsoft laat er dan maar één verwijderen met een bewijs van de privésleutel; doe dit in het Entra-beheercentrum.')
    _a(c, lambda: c.g.patch(f'/applications/{aid}', {'keyCredentials': []}))
    c.L(f"Certificaat verwijderd bij app '{b.get('label') or aid}'.")
    return {}


@api('apps.reg.owner')
def apps_reg_owner(c: Ctx, b: dict) -> dict:
    """{id, userId, add: bool, sp?: bool}: eigenaar toevoegen of verwijderen (app-registratie of Enterprise-app)."""
    wat = 'servicePrincipals' if b.get('sp') else 'applications'
    oid, uid = str(b.get('id') or ''), str(b.get('userId') or '')
    if b.get('add'):
        _a(c, lambda: c.g.post(f'/{wat}/{oid}/owners/$ref', {'@odata.id': f'https://graph.microsoft.com/v1.0/directoryObjects/{uid}'}))
    else:
        _a(c, lambda: c.g.delete(f'/{wat}/{oid}/owners/{uid}/$ref'))
    c.L(f"Eigenaar {b.get('who') or uid} {'toegevoegd aan' if b.get('add') else 'verwijderd bij'} '{b.get('label') or oid}'.")
    return {}


@api('apps.reg.role')
def apps_reg_role(c: Ctx, b: dict) -> dict:
    """{id, role: {id?, name, value, desc, members}, remove?: id}: app-rollen (voor toewijzen aan gebruikers/groepen of apps)."""
    aid = str(b.get('id') or '')
    rollen = _a(c, lambda: c.g.get(f'/applications/{aid}?$select=appRoles')).get('appRoles') or []
    if b.get('remove'):
        rid = b['remove']
        # Microsoft eist: eerst uitzetten, dan pas weghalen
        uit = [dict(r, isEnabled=False) if r['id'] == rid else r for r in rollen]
        _a(c, lambda: c.g.patch(f'/applications/{aid}', {'appRoles': uit}))
        _a(c, lambda: c.g.patch(f'/applications/{aid}', {'appRoles': [r for r in uit if r['id'] != rid]}))
        c.L(f"App-rol verwijderd bij '{b.get('label') or aid}'.")
        return {}
    r = b.get('role') or {}
    if not str(r.get('name') or '').strip() or not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', str(r.get('value') or '')):
        raise ApiFout('Vul een naam in en een waarde zonder spaties (bijv. Lezer of Taken.Beheren).')
    nieuw = {'id': r.get('id') or __import__('uuid').uuid4().__str__(), 'displayName': r['name'].strip(), 'value': r['value'], 'description': str(r.get('desc') or r['name']).strip(),
             'allowedMemberTypes': [m for m in (r.get('members') or ['User']) if m in ('User', 'Application')] or ['User'], 'isEnabled': True}
    rollen = [x for x in rollen if x['id'] != nieuw['id']] + [nieuw]
    _a(c, lambda: c.g.patch(f'/applications/{aid}', {'appRoles': rollen}))
    c.L(f"App-rol '{nieuw['displayName']}' opgeslagen bij '{b.get('label') or aid}'.")
    return {}


# ---------------------------------------------------------------- API-rechten en toestemming
@api('apps.apis')
def apps_apis(c: Ctx, b: dict) -> dict:
    """{q?}: API's om rechten van te kiezen (Microsoft Graph, Exchange, SharePoint, ... en wat in de tenant staat), met hun rechten."""
    q = str(b.get('q') or '').strip().replace("'", "''")
    if q:
        l = _a(c, lambda: c.g.all(f"/servicePrincipals?$filter=startswith(displayName,'{q}')&$top=25&$select=id,appId,displayName"))
        ids = [x['appId'] for x in l]
    else:
        ids = BEKENDE_API
    uit = []
    for aid in ids[:25]:
        r = _res(c, appid=aid)
        if r and (r['roles'] or r['scopes']):
            uit.append({'appId': r['appId'], 'name': r['name'],
                        'scopes': sorted([{'id': k, **v} for k, v in r['scopes'].items()], key=lambda x: x['value'].lower()),
                        'roles': sorted([{'id': k, **v} for k, v in r['roles'].items()], key=lambda x: x['value'].lower())})
    return {'apis': uit}


@api('apps.reg.perm')
def apps_reg_perm(c: Ctx, b: dict) -> dict:
    """{id, resourceAppId, add: [{id, type: Scope|Role}], remove: [ids]}: API-rechten van een app-registratie (zonder toestemming)."""
    aid = str(b.get('id') or '')
    rra = _a(c, lambda: c.g.get(f'/applications/{aid}?$select=requiredResourceAccess')).get('requiredResourceAccess') or []
    rid = str(b.get('resourceAppId') or '')
    blok = next((x for x in rra if x.get('resourceAppId') == rid), None)
    if not blok:
        blok = {'resourceAppId': rid, 'resourceAccess': []}
        rra.append(blok)
    weg = set(b.get('remove') or [])
    blok['resourceAccess'] = [x for x in blok['resourceAccess'] if x['id'] not in weg]
    al = {x['id'] for x in blok['resourceAccess']}
    for x in b.get('add') or []:
        if x.get('id') not in al and x.get('type') in ('Scope', 'Role'):
            blok['resourceAccess'].append({'id': x['id'], 'type': x['type']})
    rra = [x for x in rra if x['resourceAccess']]
    _a(c, lambda: c.g.patch(f'/applications/{aid}', {'requiredResourceAccess': rra}))
    c.L(f"API-rechten van '{b.get('label') or aid}' gewijzigd ({len(b.get('add') or [])} erbij, {len(weg)} eraf).")
    return {}


def _sp_voor(c: Ctx, app_id: str) -> str:
    l = c.g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
    if l:
        return l[0]['id']
    return sp_maak(c.g, app_id)


@api('apps.consent.grant')
def apps_consent_grant(c: Ctx, b: dict) -> dict:
    """{appId}: beheerderstoestemming voor alle aangevraagde rechten van een eigen app-registratie (gedelegeerd voor iedereen + toepassing).
    Wat Microsoft niet toestaat via GDAP (toepassingsrechten van Microsoft Graph) komt terug in 'failed' met de toestemmingslink."""
    app_id = str(b.get('appId') or '')
    a = _a(c, lambda: c.g.all(f"/applications?$filter=appId eq '{app_id}'&$select=id,displayName,requiredResourceAccess"))
    if not a:
        raise ApiFout('Deze app staat niet als app-registratie in deze tenant. Gebruik de toestemmingslink.')
    sp = _a(c, lambda: _sp_voor(c, app_id))
    gelukt, mislukt = [], []
    for blok in a[0].get('requiredResourceAccess') or []:
        res = _res(c, appid=blok.get('resourceAppId'))
        if not res:
            mislukt.append(f"{blok.get('resourceAppId')}: API niet gevonden in deze tenant")
            continue
        scopes = [((res['scopes'].get(x['id']) or {}).get('value')) for x in blok.get('resourceAccess') or [] if x.get('type') == 'Scope']
        scopes = [s for s in scopes if s]
        if scopes:
            try:
                l = c.g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp}' and resourceId eq '{res['id']}' and consentType eq 'AllPrincipals'")
                if l:
                    nieuw = sorted(set((l[0].get('scope') or '').split()) | set(scopes))
                    c.g.patch(f"/oauth2PermissionGrants/{l[0]['id']}", {'scope': ' '.join(nieuw)})
                else:
                    na_aanmaak(lambda: c.g.post('/oauth2PermissionGrants', {'clientId': sp, 'consentType': 'AllPrincipals', 'resourceId': res['id'], 'scope': ' '.join(scopes)}))
                gelukt += [f'{s} ({res["name"]})' for s in scopes]
            except ApiFout as e:
                mislukt.append(f"gedelegeerd {', '.join(scopes)} ({res['name']}): {str(e)[:120]}")
        bestaand = set()
        try:
            bestaand = {x.get('appRoleId') for x in c.g.all(f'/servicePrincipals/{sp}/appRoleAssignments?$top=999') if x.get('resourceId') == res['id']}
        except ApiFout:
            pass
        for x in blok.get('resourceAccess') or []:
            if x.get('type') != 'Role' or x['id'] in bestaand:
                continue
            naam = (res['roles'].get(x['id']) or {}).get('value') or x['id']
            try:
                na_aanmaak(lambda x=x: c.g.post(f"/servicePrincipals/{res['id']}/appRoleAssignedTo", {'principalId': sp, 'resourceId': res['id'], 'appRoleId': x['id']}))
                gelukt.append(f'{naam} ({res["name"]}, toepassing)')
            except ApiFout as e:
                mislukt.append(f"{naam} ({res['name']}, toepassing): {'alleen een globale beheerder mag dit geven' if e.status == 403 else str(e)[:120]}")
    c.L(f"Beheerderstoestemming voor '{a[0].get('displayName')}': {len(gelukt)} gegeven" + (f', {len(mislukt)} niet' if mislukt else '') + '.')
    return {'granted': gelukt, 'failed': mislukt, 'consentUrl': f'https://login.microsoftonline.com/{c.t.id}/adminconsent?client_id={app_id}'}


@api('apps.consent.revoke')
def apps_consent_revoke(c: Ctx, b: dict) -> dict:
    """{spId, grantId? | assignmentId? | scope?}: toestemming intrekken (hele gedelegeerde grant, één scope eruit, of één toepassingsrecht)."""
    sp = str(b.get('spId') or '')
    if b.get('assignmentId'):
        _a(c, lambda: c.g.delete(f"/servicePrincipals/{sp}/appRoleAssignments/{b['assignmentId']}"))
    elif b.get('grantId') and b.get('scope'):
        gr = _a(c, lambda: c.g.get(f"/oauth2PermissionGrants/{b['grantId']}"))
        rest = [s for s in (gr.get('scope') or '').split() if s != b['scope']]
        if rest:
            _a(c, lambda: c.g.patch(f"/oauth2PermissionGrants/{b['grantId']}", {'scope': ' '.join(rest)}))
        else:
            _a(c, lambda: c.g.delete(f"/oauth2PermissionGrants/{b['grantId']}"))
    elif b.get('grantId'):
        _a(c, lambda: c.g.delete(f"/oauth2PermissionGrants/{b['grantId']}"))
    else:
        raise ApiFout('Kies wat je wilt intrekken.')
    c.L(f"Toestemming ingetrokken bij '{b.get('label') or sp}': {b.get('what') or ''}.")
    return {}


# ---------------------------------------------------------------- Enterprise-app: detail en wijzigen
@api('apps.sp.detail')
def apps_sp_detail(c: Ctx, b: dict) -> dict:
    sid = str(b.get('id') or '')

    def ophalen():
        r = parallel({
            'sp': lambda: c.g.get(f'/servicePrincipals/{sid}'),
            'toe': lambda: c.g.all(f'/servicePrincipals/{sid}/appRoleAssignedTo?$top=999'),
            'del': lambda: c.g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sid}'"),
            'app': lambda: c.g.all(f'/servicePrincipals/{sid}/appRoleAssignments?$top=999'),
            'own': lambda: c.g.all(f'/servicePrincipals/{sid}/owners?$select=id,displayName,userPrincipalName'),
        })
        if isinstance(r['sp'], Exception):
            raise r['sp']
        return r
    r = _a(c, ophalen)
    s = r['sp']
    rollen = {x['id']: x.get('displayName') or x.get('value') or '' for x in s.get('appRoles') or []}
    rollen['00000000-0000-0000-0000-000000000000'] = 'Standaardtoegang'
    lijst = lambda k: r[k] if isinstance(r[k], list) else []  # noqa: E731
    toew = [{'id': x['id'], 'principalId': x.get('principalId'), 'name': x.get('principalDisplayName') or '', 'type': {'User': 'Gebruiker', 'Group': 'Groep', 'ServicePrincipal': 'App'}.get(x.get('principalType'), x.get('principalType') or ''),
             'role': rollen.get(x.get('appRoleId'), x.get('appRoleId') or ''), 'created': x.get('createdDateTime') or ''} for x in lijst('toe')]
    gedel = []
    namen = {}
    ids = {x.get('principalId') for x in lijst('del') if x.get('principalId')}
    if ids:
        try:
            for x in c.g.post('/directoryObjects/getByIds', {'ids': list(ids)[:1000], 'types': ['user']}).get('value', []):
                namen[x['id']] = x.get('displayName') or x.get('userPrincipalName') or ''
        except ApiFout:
            pass
    for gr in lijst('del'):
        res = _res(c, spid=gr.get('resourceId') or '')
        for sc in (gr.get('scope') or '').split():
            info = next((v for v in ((res or {}).get('scopes') or {}).values() if v['value'] == sc), {})
            gedel.append({'grantId': gr['id'], 'scope': sc, 'name': info.get('name') or '', 'resource': (res or {}).get('name') or '', 'risk': sc in RISICO,
                          'who': 'Iedereen (beheerder)' if gr.get('consentType') == 'AllPrincipals' else namen.get(gr.get('principalId'), 'één gebruiker')})
    toep = []
    for x in lijst('app'):
        res = _res(c, spid=x.get('resourceId') or '')
        info = ((res or {}).get('roles') or {}).get(x.get('appRoleId')) or {}
        toep.append({'id': x['id'], 'value': info.get('value') or x.get('appRoleId'), 'name': info.get('name') or '', 'desc': info.get('desc') or '',
                     'resource': x.get('resourceDisplayName') or (res or {}).get('name') or '', 'risk': info.get('value') in RISICO, 'created': x.get('createdDateTime') or ''})
    tags = s.get('tags') or []
    eigen = (s.get('appOwnerOrganizationId') or '') == c.t.id
    return {'id': s['id'], 'appId': s.get('appId'), 'name': s.get('displayName') or '', 'enabled': s.get('accountEnabled', True) is not False,
            'assignmentRequired': bool(s.get('appRoleAssignmentRequired')), 'visible': 'HideApp' not in tags, 'notes': s.get('notes') or '',
            'homepage': s.get('homepage') or '', 'loginUrl': s.get('loginUrl') or '', 'logo': (s.get('info') or {}).get('logoUrl') or '', 'own': eigen,
            'publisher': (s.get('verifiedPublisher') or {}).get('displayName') or s.get('publisherName') or '', 'sso': SSO.get(s.get('preferredSingleSignOnMode') or '', ''),
            'type': s.get('servicePrincipalType') or '', 'appRoles': [{'id': k, 'name': v} for k, v in rollen.items()],
            'assignments': toew, 'delegated': gedel, 'application': toep,
            'owners': [{'id': o['id'], 'name': o.get('displayName') or '', 'upn': o.get('userPrincipalName') or ''} for o in lijst('own')],
            'consentUrl': f"https://login.microsoftonline.com/{c.t.id}/adminconsent?client_id={s.get('appId')}",
            'portal': f"https://entra.microsoft.com/{c.t.id}/#view/Microsoft_AAD_IAM/ManagedAppMenuBlade/~/Overview/objectId/{s['id']}/appId/{s.get('appId')}"}


def _sp_patch(c: Ctx, sid: str, b: dict) -> dict:
    body: dict = {}
    if 'enabled' in b:
        body['accountEnabled'] = bool(b['enabled'])
    if 'assignmentRequired' in b:
        body['appRoleAssignmentRequired'] = bool(b['assignmentRequired'])
    if 'notes' in b:
        body['notes'] = str(b['notes'] or '')[:1024] or None
    if 'visible' in b:
        tags = c.g.get(f'/servicePrincipals/{sid}?$select=tags').get('tags') or []
        tags = [t for t in tags if t != 'HideApp'] + ([] if b['visible'] else ['HideApp'])
        body['tags'] = tags
    if body:
        c.g.patch(f'/servicePrincipals/{sid}', body)
    return body


@api('apps.sp.save')
def apps_sp_save(c: Ctx, b: dict) -> dict:
    """{id, enabled?, assignmentRequired?, visible?, notes?}"""
    sid = str(b.get('id') or '')
    body = _a(c, lambda: _sp_patch(c, sid, b))
    c.L(f"Enterprise-app '{b.get('label') or sid}' bijgewerkt ({', '.join(body) or 'niets'}).")
    return {}


def _per_stuk(ids, fn, weg_is_goed: bool = True) -> tuple[int, list[str]]:
    """Elk onderdeel apart: een weigering houdt de rest niet tegen, en wat al weg is (404, bijv. na een time-out nog een keer) telt als gelukt."""
    n, f = 0, []
    for x in ids or []:
        try:
            fn(x)
            n += 1
        except ApiFout as e:
            if e.status == 404 and weg_is_goed:
                n += 1
            else:
                f.append(str(e)[:150])
    return n, f


@api('apps.sp.assign')
def apps_sp_assign(c: Ctx, b: dict) -> dict:
    """{id, principals: [ids], roleId?}: gebruikers of groepen toegang geven tot de app."""
    sid = str(b.get('id') or '')
    rol = str(b.get('roleId') or '00000000-0000-0000-0000-000000000000')
    n, f = 0, []
    for pid in b.get('principals') or []:
        try:
            _a(c, lambda pid=pid: c.g.post(f'/servicePrincipals/{sid}/appRoleAssignedTo', {'principalId': pid, 'resourceId': sid, 'appRoleId': rol}))
            n += 1
        except ApiFout as e:
            if 'already exists' in str(e).lower():   # stond er al (bijv. na een time-out nog een keer geklikt)
                n += 1
            elif 'not found on application' in str(e).lower():
                f.append('Deze app heeft eigen rollen: kies bij "Met rol" een rol van de app in plaats van Standaardtoegang.')
            else:
                f.append(str(e)[:150])
    if f and not n:
        raise ApiFout('Niet toegewezen: ' + ' '.join(dict.fromkeys(f)))
    c.L(f"Enterprise-app '{b.get('label') or sid}': {n} gebruiker(s)/groep(en) toegewezen" + (f' ({len(f)} niet gelukt)' if f else '') + '.')
    return {'n': n, 'failed': f}


@api('apps.sp.unassign')
def apps_sp_unassign(c: Ctx, b: dict) -> dict:
    sid = str(b.get('id') or '')
    n, f = _per_stuk(b.get('ids'), lambda x: _a(c, lambda: c.g.delete(f'/servicePrincipals/{sid}/appRoleAssignedTo/{x}')))
    c.L(f"Enterprise-app '{b.get('label') or sid}': {n} toewijzing(en) verwijderd" + (f' ({len(f)} niet gelukt)' if f else '') + '.')
    if f:
        raise ApiFout(f'{n} toewijzing(en) verwijderd, {len(f)} niet: {f[0]}')
    return {}


@api('apps.sp.bulk')
def apps_sp_bulk(c: Ctx, b: dict) -> dict:
    """{ids, action: aan|uit|verbergen|tonen|toewijzing|vrij|verwijderen}: meerdere Enterprise-apps tegelijk."""
    actie = str(b.get('action') or '')
    veld = {'aan': {'enabled': True}, 'uit': {'enabled': False}, 'verbergen': {'visible': False}, 'tonen': {'visible': True},
            'toewijzing': {'assignmentRequired': True}, 'vrij': {'assignmentRequired': False}}.get(actie)
    if not veld and actie != 'verwijderen':
        raise ApiFout('Onbekende actie.')
    ids = [str(x) for x in b.get('ids') or []][:500]

    def een(sid):
        try:
            if veld:
                _sp_patch(c, sid, veld)
            else:
                c.g.delete(f'/servicePrincipals/{sid}')
            return None
        except ApiFout as e:
            return f'{sid}: {str(e)[:120]}'
    with ThreadPoolExecutor(max_workers=6) as ex:
        fouten = [x for x in ex.map(een, ids) if x]
    wat = {'aan': 'aanmelden aangezet', 'uit': 'aanmelden uitgezet', 'verbergen': 'verborgen voor gebruikers', 'tonen': 'zichtbaar gemaakt',
           'toewijzing': 'toewijzing vereist', 'vrij': 'toewijzing niet meer vereist', 'verwijderen': 'verwijderd'}[actie]
    c.L(f'Enterprise-apps {wat}: {len(ids) - len(fouten)} van {len(ids)}.')
    return {'ok': len(ids) - len(fouten), 'failed': fouten}


@api('apps.reg.bulk')
def apps_reg_bulk(c: Ctx, b: dict) -> dict:
    """{ids, action: verwijderen|eigenaar, userId?}: meerdere app-registraties tegelijk."""
    actie = str(b.get('action') or '')
    ids = [str(x) for x in b.get('ids') or []][:500]

    def een(aid):
        try:
            if actie == 'verwijderen':
                c.g.delete(f'/applications/{aid}')
            elif actie == 'eigenaar':
                try:
                    c.g.post(f'/applications/{aid}/owners/$ref', {'@odata.id': f"https://graph.microsoft.com/v1.0/directoryObjects/{b['userId']}"})
                except ApiFout as e:
                    if 'already exist' not in str(e).lower():
                        raise
            else:
                raise ApiFout('Onbekende actie.')
            return None
        except ApiFout as e:
            return f'{aid}: {str(e)[:120]}'
    with ThreadPoolExecutor(max_workers=6) as ex:
        fouten = [x for x in ex.map(een, ids) if x]
    c.L(f"App-registraties {'verwijderd (30 dagen terug te zetten)' if actie == 'verwijderen' else 'eigenaar toegevoegd'}: {len(ids) - len(fouten)} van {len(ids)}.")
    return {'ok': len(ids) - len(fouten), 'failed': fouten}


# ---------------------------------------------------------------- verwijderd, galerie
@api('apps.deleted')
def apps_deleted(c: Ctx, b: dict) -> dict:
    l = _a(c, lambda: c.g.all('/directory/deletedItems/microsoft.graph.application?$top=999&$select=id,appId,displayName,deletedDateTime'))
    return {'apps': sorted([{'id': x['id'], 'appId': x.get('appId'), 'name': x.get('displayName') or '', 'deleted': x.get('deletedDateTime') or ''} for x in l],
                           key=lambda x: x['deleted'], reverse=True)}


@api('apps.deleted.action')
def apps_deleted_action(c: Ctx, b: dict) -> dict:
    """{ids, action: terugzetten|definitief}"""
    actie = b.get('action')
    if actie not in ('terugzetten', 'definitief'):   # nooit definitief verwijderen omdat een keuze ontbreekt
        raise ApiFout('Kies terugzetten of definitief verwijderen.')
    n, f = _per_stuk(b.get('ids'), lambda x: _a(c, lambda: c.g.post(f'/directory/deletedItems/{x}/restore', {}) if actie == 'terugzetten'
                                                else c.g.delete(f'/directory/deletedItems/{x}')), actie == 'definitief')
    wat = 'teruggezet' if actie == 'terugzetten' else 'definitief verwijderd'
    c.L(f'Verwijderde app-registraties {wat}: {n}' + (f' ({len(f)} niet gelukt)' if f else '') + '.')
    if f:
        raise ApiFout(f'{n} {wat}, {len(f)} niet: {f[0]}')
    return {'n': n}


@api('apps.gallery')
def apps_gallery(c: Ctx, b: dict) -> dict:
    """{q}: apps uit de Microsoft Entra-galerie (bijv. Salesforce, Zoom) om als Enterprise-app toe te voegen."""
    q = str(b.get('q') or '').strip().replace("'", "''")
    if len(q) < 2:
        return {'apps': []}
    l = _a(c, lambda: c.g.all(f"/applicationTemplates?$filter=startswith(displayName,'{q}')&$top=30&$select=id,displayName,publisher,categories,supportedSingleSignOnModes,logoUrl,homePageUrl"))
    return {'apps': [{'id': x['id'], 'name': x.get('displayName') or '', 'publisher': x.get('publisher') or '', 'categories': x.get('categories') or [],
                      'sso': [SSO.get(m, m) for m in x.get('supportedSingleSignOnModes') or [] if SSO.get(m, m)], 'logo': x.get('logoUrl') or '', 'homepage': x.get('homePageUrl') or ''} for x in l[:30]]}


@api('apps.gallery.add')
def apps_gallery_add(c: Ctx, b: dict) -> dict:
    """{templateId, name}: galerie-app toevoegen (maakt app-registratie en Enterprise-app)."""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de app een naam.')
    r = _a(c, lambda: c.g.post(f"/applicationTemplates/{b.get('templateId')}/instantiate", {'displayName': naam[:120]}))
    sp = (r or {}).get('servicePrincipal') or {}
    c.L(f"Galerie-app '{naam}' toegevoegd als Enterprise-app.")
    return {'spId': sp.get('id') or '', 'appId': ((r or {}).get('application') or {}).get('appId') or ''}


@api('apps.sp.add')
def apps_sp_add(c: Ctx, b: dict) -> dict:
    """{appId}: Enterprise-app toevoegen voor een bestaande (multi-tenant) app via de app-ID."""
    aid = str(b.get('appId') or '').strip()
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', aid):
        raise ApiFout('Vul een geldige app-ID (GUID) in.')
    try:
        sp = _a(c, lambda: sp_maak(c.g, aid, 1))   # bestaat al of in een keer: bij een verkeerde app-ID niet anderhalve minuut blijven proberen
    except ApiFout as e:
        if e.status not in (400, 404):
            raise
        raise ApiFout(f'Microsoft kent deze app-ID niet, of de app is alleen voor zijn eigen organisatie bedoeld. Controleer de app-ID. (Microsoft meldt: {str(e)[:200]})', e.status) from None
    with _lk:   # was deze API eerder 'niet gevonden', dan is hij er nu wel
        for k in [k for k, v in _R.items() if k[0] == c.t.id and v is None]:
            _R.pop(k)
    c.L(f'Enterprise-app toegevoegd voor app-ID {aid}.')
    return {'spId': sp}
