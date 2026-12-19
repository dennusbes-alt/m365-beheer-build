"""Testmodus voor Baselines (v2.162): per klant een nep-tenant (Business Basic, Standard of Premium, afhankelijk van de tenant-ID) waarop de
echte meet- en zetlogica van h_baselineregels/h_baselines draait. Wijzigingen blijven in het geheugen. Geen echte namen of domeinen."""
from __future__ import annotations

import time
import zlib
from datetime import datetime, timedelta, timezone

from . import h_baselineregels as B
from . import h_baselines as BL
from . import h_klantstandaard as KS
from . import h_readiness as R
from .clients import ApiFout

SKU = {
    'basic': [{'capabilityStatus': 'Enabled', 'skuPartNumber': 'O365_BUSINESS_ESSENTIALS',
               'servicePlans': [{'servicePlanName': x} for x in ('EXCHANGE_S_STANDARD', 'SHAREPOINTSTANDARD', 'INTUNE_O365')]}],
    'standard': [{'capabilityStatus': 'Enabled', 'skuPartNumber': 'O365_BUSINESS_PREMIUM',
                  'servicePlans': [{'servicePlanName': x} for x in ('EXCHANGE_S_STANDARD', 'SHAREPOINTSTANDARD', 'INTUNE_O365')]}],
    'premium': [{'capabilityStatus': 'Enabled', 'skuPartNumber': 'SPB',
                 'servicePlans': [{'servicePlanName': x} for x in ('EXCHANGE_S_STANDARD', 'SHAREPOINTSTANDARD', 'AAD_PREMIUM', 'INTUNE_A', 'ATP_ENTERPRISE', 'MDE_SMB')]}],
}
_TENANTS: dict = {}


def _soort(tid: str) -> str:
    return ['premium', 'premium', 'standard', 'basic'][zlib.crc32(tid.encode()) % 4]


class _G:
    def __init__(s, soort, nr):
        s.skus, s.ca, s.sd, s.ep, s.cp = SKU[soort], ([] if soort == 'premium' else None), soort != 'premium' and nr % 2 == 0, [], []
        s.authz = {'allowInvitesFrom': 'everyone' if nr % 3 else 'adminsGuestInvitersAndAllMembers', 'guestUserRoleId': B.GAST_LIMIET,
                   'defaultUserRolePermissions': {'allowedToCreateApps': nr % 2 == 1, 'allowedToCreateTenants': True, 'allowedToReadBitlockerKeysForOwnedDevice': True,
                                                  'permissionGrantPoliciesAssigned': [] if nr % 2 else ['ManagePermissionGrantsForSelf.microsoft-user-default-legacy']}}
        s.methoden = [{'id': 'MicrosoftAuthenticator', 'state': 'enabled'}, {'id': 'Sms', 'state': 'enabled'}, {'id': 'Voice', 'state': 'disabled'}]
        s.nood = nr % 5 != 4
        s.groepen = [{'id': 'g1', 'displayName': 'Projecten', 'visibility': 'Public'}, {'id': 'g2', 'displayName': 'Directie', 'visibility': 'Private'},
                     {'id': 'g3', 'displayName': 'Alle medewerkers', 'visibility': 'Private'}]
        # Eigen inrichting (om een baseline uit vast te leggen): alleen bij Premium, met kleine verschillen per klant
        s.loc, s.dc, s.gp, s.defs = [], [], [], {}
        if soort == 'premium':
            s.loc = [{'@odata.type': '#microsoft.graph.countryNamedLocation', 'id': f'loc{nr}', 'displayName': 'Nederland en Belgie',
                      'countriesAndRegions': ['NL', 'BE'], 'includeUnknownCountriesAndRegions': False}]
            if nr % 2 == 0:
                s.ca.append({'id': f'cax{nr}', 'displayName': 'Blokkeren buiten Nederland en Belgie', 'state': 'enabled', 'createdDateTime': '2026-01-05T09:00:00Z',
                             'conditions': {'users': {'includeUsers': ['All'], 'excludeUsers': ['u-nood'], 'excludeGroups': ['g2']},
                                            'applications': {'includeApplications': ['All']}, 'clientAppTypes': ['all'],
                                            'locations': {'includeLocations': ['All'], 'excludeLocations': [f'loc{nr}']}},
                             'grantControls': {'operator': 'OR', 'builtInControls': ['block']}})
            s.ep.append({'id': f'epx{nr}', 'name': 'Firewall aan op alle computers', 'description': '', 'platforms': 'windows10', 'technologies': 'mdm,microsoftSense',
                         'templateReference': {'templateId': '6078910e-d808-4a9f-a51d-1b8a7bacb7c0_1'},
                         'settings': [{'settingInstance': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance',
                                                           'settingDefinitionId': 'vendor_msft_firewall_mdmstore_domainprofile_enablefirewall',
                                                           'choiceSettingValue': {'value': 'vendor_msft_firewall_mdmstore_domainprofile_enablefirewall_true' if nr % 3 else
                                                                                  'vendor_msft_firewall_mdmstore_domainprofile_enablefirewall_false', 'children': []}}}],
                         'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]})
            s.dc.append({'id': f'dcx{nr}', '@odata.type': '#microsoft.graph.windows10CustomConfiguration', 'displayName': 'Bureaubladachtergrond Justdata',
                         'omaSettings': [{'@odata.type': '#microsoft.graph.omaSettingString', 'displayName': 'Achtergrond', 'omaUri': './Vendor/MSFT/Personalization/DesktopImageUrl',
                                          'value': 'https://voorbeeld.nl/achtergrond.jpg', 'isEncrypted': False}],
                         'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g3'}}]})
            s.gp.append({'id': f'gpx{nr}', 'displayName': 'OneDrive bekende mappen', 'description': '', 'assignments': [{'target': {'@odata.type': '#microsoft.graph.allLicensedUsersAssignmentTarget'}}]})
            s.defs[f'gpx{nr}'] = [{'id': 'dv1', 'enabled': True, 'definition': {'id': 'def-kfm', 'displayName': 'Bekende mappen stil naar OneDrive verplaatsen'},
                                   'presentationValues': [{'@odata.type': '#microsoft.graph.groupPolicyPresentationValueText', 'value': 'tenant-id',
                                                           'presentation': {'id': 'pres-kfm'}}]}]

    def all(s, p):
        time.sleep(0.05)
        if p.startswith('/subscribedSkus'):
            return s.skus
        if 'namedLocations' in p:
            if s.ca is None:
                raise ApiFout('Benoemde locaties vragen Entra ID P1.', 403)
            return s.loc
        if 'authenticationStrengthPolicies' in p or 'scheduledActionsForRule' in p or 'auditEvents' in p:
            return []
        if p.startswith('/auditLogs/directoryAudits'):
            return [{'initiatedBy': {'user': {'userPrincipalName': 'beheerder@voorbeeld.nl'}}, 'targetResources': [{'id': x['id']} for x in s.ca or []]}]
        if '/definitionValues' in p:
            return s.defs.get(p.split('groupPolicyConfigurations/')[1].split('/')[0], [])
        if 'groupPolicyConfigurations' in p:
            return s.gp
        if 'deviceConfigurations' in p:
            return s.dc
        if 'conditionalAccess' in p:
            if s.ca is None:
                raise ApiFout('Voorwaardelijke toegang vraagt Entra ID P1.', 403)
            return s.ca
        if p.startswith('/users'):
            return [{'id': 'u1', 'displayName': 'Medewerker A', 'userPrincipalName': 'a@voorbeeld.nl'}, {'id': 'u2', 'displayName': 'Medewerker B', 'userPrincipalName': 'b@voorbeeld.nl'}] + \
                ([{'id': 'u-nood', 'displayName': 'Noodaccount Justdata', 'userPrincipalName': 'nood@voorbeeld.onmicrosoft.com'}] if s.nood else [])
        if p.startswith('/directoryRoles'):
            return [{'id': 'u-nood'}, {'id': 'u1'}]
        if p.startswith('/domains'):
            return [{'id': 'voorbeeld.nl', 'isVerified': True, 'authenticationType': 'Managed', 'passwordValidityPeriodInDays': 2147483647}]
        if p.startswith('/groups'):
            return s.groepen
        if 'configurationPolicies' in p:
            return s.ep
        if 'deviceCompliancePolicies' in p:
            return s.cp
        return []

    def get(s, p):
        time.sleep(0.05)
        if 'identitySecurityDefaults' in p:
            return {'isEnabled': s.sd}
        if p.startswith('/groups?$filter=displayName eq'):
            n = p.split("eq '", 1)[1].split("'&", 1)[0].replace("''", "'")
            return {'value': [g for g in s.groepen if g['displayName'] == n]}
        if '/configurationPolicies/' in p:
            pid = p.split('/configurationPolicies/')[1].split('?')[0]
            return dict(next(x for x in s.ep if x['id'] == pid))
        if 'authorizationPolicy' in p:
            return s.authz
        if 'authenticationMethodsPolicy' in p:
            return {'policyMigrationState': 'migrationComplete', 'authenticationMethodConfigurations': s.methoden}
        if p.startswith('/auditLogs/signIns'):
            rap = [x for x in s.ca or [] if x.get('state') == 'enabledForReportingButNotEnforced']
            nu = datetime.now(timezone.utc)
            uit = []
            for i in range(40):
                pol = [{'id': x['id'], 'result': 'reportOnlyFailure' if (i % 9 == 0 and 'oude' in x['displayName'].lower()) else 'reportOnlySuccess'} for x in rap]
                uit.append({'userPrincipalName': 'b@voorbeeld.nl' if i % 9 == 0 else 'a@voorbeeld.nl', 'userDisplayName': 'Medewerker B' if i % 9 == 0 else 'Medewerker A',
                            'appDisplayName': 'Office 365 Exchange Online', 'clientAppUsed': 'IMAP4' if i % 9 == 0 else 'Browser',
                            'createdDateTime': (nu - timedelta(hours=4 * i)).isoformat(), 'appliedConditionalAccessPolicies': pol})
            return {'value': uit}
        return {}

    def patch(s, p, body):
        time.sleep(0.1)
        if 'authorizationPolicy' in p:
            for k, v in body.items():
                (s.authz['defaultUserRolePermissions'].update(v) if k == 'defaultUserRolePermissions' else s.authz.__setitem__(k, v))
        elif 'identitySecurityDefaults' in p:
            s.sd = body['isEnabled']
        elif 'authenticationMethodConfigurations/' in p:
            mid = p.rsplit('/', 1)[-1]
            for x in s.methoden:
                if x['id'] == mid:
                    x['state'] = body['state']
        elif 'conditionalAccess' in p:
            for x in s.ca:
                if x['id'] == p.rsplit('/', 1)[-1]:
                    x.update(body)
        elif '/deviceCompliancePolicies/' in p or '/deviceConfigurations/' in p or '/groupPolicyConfigurations/' in p or 'namedLocations/' in p:
            pid = p.rsplit('/', 1)[-1]
            for x in s.cp + s.dc + s.gp + s.loc:
                if x['id'] == pid:
                    x.update({k: v for k, v in body.items() if k != 'id'})
        return {}

    def post(s, p, body=None):
        time.sleep(0.1)
        if p == '/directoryObjects/getByIds':
            return {'value': [g for g in s.groepen if g['id'] in body.get('ids', [])]}
        if p == '/groups':
            g = {'id': f'g{len(s.groepen) + 1}', 'displayName': body['displayName'], 'visibility': 'Private'}
            s.groepen.append(g)
            return g
        if p.endswith('/namedLocations'):
            x = {**body, 'id': f'loc-n{len(s.loc) + 1}'}
            s.loc.append(x)
            return x
        if p.endswith('/updateDefinitionValues'):
            pid = p.split('groupPolicyConfigurations/')[1].split('/')[0]
            s.defs[pid] = [{'id': f'dv{i}', 'enabled': d['enabled'], 'definition': {'id': d['definition@odata.bind'].split("('")[1].split("')")[0], 'displayName': ''},
                            'presentationValues': [{**{k: v for k, v in q.items() if k != 'presentation@odata.bind'},
                                                    'presentation': {'id': q['presentation@odata.bind'].rsplit("('", 1)[1].rstrip("')")}} for q in d.get('presentationValues') or []]}
                           for i, d in enumerate(body.get('added') or [])]
            return {}
        if p.endswith('/conditionalAccess/policies'):
            x = {**body, 'id': f'ca{len(s.ca) + 1}', 'createdDateTime': (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()}
            s.ca.append(x)
            return x
        for lijst, eind, voor in ((s.ep, '/configurationPolicies', 'ep'), (s.cp, '/deviceCompliancePolicies', 'cp'), (s.dc, '/deviceConfigurations', 'dc'),
                                  (s.gp, '/groupPolicyConfigurations', 'gp')):
            if p.endswith(eind):
                x = {**body, 'id': f'{voor}{len(lijst) + 1}', 'assignments': []}
                lijst.append(x)
                return x
        if p.endswith('/assign'):
            pid = p.split('/')[-2]
            for x in s.ep + s.cp + s.dc + s.gp:
                if x['id'] == pid:
                    x['assignments'] = body['assignments']
        return {}

    def req(s, m, p, body=None):
        if m == 'PUT' and '/configurationPolicies/' in p:
            pid = p.rsplit('/', 1)[-1]
            for x in s.ep:
                if x['id'] == pid:
                    x.update({k: v for k, v in body.items() if k != 'id'})
        return {}


class _X:
    def __init__(s, soort, nr):
        s.mdo = soort == 'premium'
        s.st = {'Get-AdminAuditLogConfig': [{'UnifiedAuditLogIngestionEnabled': nr % 2 == 0}],
                'Get-OrganizationConfig': [{'AuditDisabled': False, 'MailTipsExternalRecipientsTipsEnabled': nr % 3 != 0, 'OAuth2ClientProfileEnabled': True}],
                'Get-ExternalInOutlook': [{'Enabled': nr % 2 == 1}],
                'Get-HostedOutboundSpamFilterPolicy': [{'AutoForwardingMode': 'Off' if nr % 2 else 'Automatic', 'RecipientLimitExternalPerHour': 0, 'RecipientLimitPerDay': 0}],
                'Get-MalwareFilterPolicy': [{'EnableFileFilter': True}],
                'Get-HostedContentFilterPolicy': [{'SpamZapEnabled': True, 'PhishZapEnabled': True, 'HighConfidenceSpamAction': 'MoveToJmf',
                                                   'HighConfidencePhishAction': 'Quarantine', 'PhishSpamAction': 'MoveToJmf', 'BulkThreshold': 7}],
                'Get-AntiPhishPolicy': [{'Name': B.PHISH_STD, 'IsDefault': True, 'EnableSpoofIntelligence': True, 'PhishThresholdLevel': 1}],
                'Get-OwaMailboxPolicy': [{'AdditionalStorageProvidersAvailable': True}],
                'Get-TransportConfig': [{'SmtpClientAuthenticationDisabled': False}],
                'Get-DkimSigningConfig': [{'Domain': 'voorbeeld.nl', 'Enabled': nr % 2 == 1}],
                'Get-AcceptedDomain': [{'DomainName': 'voorbeeld.nl'}, {'DomainName': 'voorbeeld.onmicrosoft.com'}],
                'Get-SafeLinksPolicy': [], 'Get-SafeLinksRule': [], 'Get-SafeAttachmentPolicy': [], 'Get-SafeAttachmentRule': [],
                'Get-AtpPolicyForO365': [{'EnableATPForSPOTeamsODB': False}]}

    def run(s, cmd, **kw):
        time.sleep(0.05)
        if cmd.startswith(('Get-SafeLinks', 'Get-SafeAttachment', 'Get-Atp')) and not s.mdo:
            raise ApiFout(f"The term '{cmd}' is not recognized")
        zet = {'Set-AdminAuditLogConfig': ('Get-AdminAuditLogConfig', {'UnifiedAuditLogIngestionEnabled': True}),
               'Set-TransportConfig': ('Get-TransportConfig', kw), 'Set-HostedOutboundSpamFilterPolicy': ('Get-HostedOutboundSpamFilterPolicy', kw),
               'Set-HostedContentFilterPolicy': ('Get-HostedContentFilterPolicy', kw), 'Set-AntiPhishPolicy': ('Get-AntiPhishPolicy', kw),
               'Set-OrganizationConfig': ('Get-OrganizationConfig', kw), 'Set-MalwareFilterPolicy': ('Get-MalwareFilterPolicy', kw),
               'Set-OwaMailboxPolicy': ('Get-OwaMailboxPolicy', kw), 'Set-AtpPolicyForO365': ('Get-AtpPolicyForO365', kw)}
        if cmd in zet:
            k, w = zet[cmd]
            s.st[k][0].update({a: b for a, b in w.items() if a != 'Identity'})
        if cmd == 'Set-ExternalInOutlook':
            s.st['Get-ExternalInOutlook'] = [{'Enabled': True}]
        if cmd == 'Set-DkimSigningConfig' or cmd == 'New-DkimSigningConfig':
            s.st['Get-DkimSigningConfig'] = [{'Domain': 'voorbeeld.nl', 'Enabled': True}]
        for soort in ('SafeLinks', 'SafeAttachment'):
            if cmd == f'New-{soort}Policy':
                s.st[f'Get-{soort}Policy'] = [{'Name': kw['Name'], **kw}]
            if cmd == f'New-{soort}Rule':
                s.st[f'Get-{soort}Rule'] = [{'Name': kw['Name'], f'{soort}Policy': kw[f'{soort}Policy'], 'State': 'Enabled'}]
        return [dict(x) for x in s.st.get(cmd, [])]

    def een(s, cmd, **kw):
        r = s.run(cmd, **kw)
        return r[0] if r else None


class _T:
    domeinen = [{'id': 'voorbeeld.nl'}, {'id': 'voorbeeld.onmicrosoft.com'}]

    def cache(s, k, fn, ttl=None, vers=False):
        return fn()

    def weg(s, *k):
        pass


class _C:
    def __init__(s, staat, tid):
        nr = zlib.crc32(tid.encode()) % 97
        soort = _soort(tid)
        s.tid, s.staat, s.t, s.exo_ok, s.log, s.naam = tid, staat, _T(), True, [], 'bl'
        s.g, s.x, s.soort = _G(soort, nr), _X(soort, nr), soort
        s.sp = {'SharingCapability': 2 if nr % 2 else 1, 'OneDriveSharingCapability': 2, 'RequireAnonymousLinksExpireInDays': 0 if nr % 2 else 30,
                'DefaultSharingLinkType': 3 if nr % 3 == 0 else 1, 'DefaultLinkPermission': 1, 'PreventExternalUsersFromResharing': False,
                'ExternalUserExpirationRequired': False, 'ExternalUserExpireInDays': 60}
        s.std = {k: ('ok' if (nr + i) % 3 else 'mist') for i, k in enumerate(B.STD_DELEN.values())}
        s.sites = [{'url': f'https://voorbeeld{nr}.sharepoint.com/sites/{n.lower()}', 'title': n, 'template': 'GROUP#0', 'usedMb': u, 'maxMb': 1048576 if n != 'Archief' else u * 1.05,
                    'sharing': (2 if (nr + i) % 3 == 0 else 1) if n != 'Directie' else 0, 'modified': '2026-12-01T10:00:00Z', 'owner': '' if n == 'Archief' else 'a@voorbeeld.nl',
                    'group': True, 'groupId': f'g{i}'} for i, (n, u) in enumerate((('Projecten', 2400.0), ('Directie', 380.0), ('Archief', 51000.0), ('Marketing', 900.0)))]

    def L(s, t):
        s.log.append(t)


def _ctx(c, tid, naam=''):
    if tid not in _TENANTS:
        _TENANTS[tid] = _C(c.staat, tid)
    k = _TENANTS[tid]
    k._stap, k.log = getattr(c, '_stap', None), c.log
    return k


def _sp_zet(c, waarden):
    for n, _t, v in waarden:
        c.sp[n] = v


def _std(c, k):
    if not k.get('intune'):
        return {'parts': []}
    return {'parts': [{'key': d, 'state': st, 'what': 'Ingericht.', 'points': [] if st == 'ok' else [{'s': 'mist', 't': 'Nog niet ingericht.'}]} for d, st in c.std.items()]}


def _std_doe(c, deel, keus):
    time.sleep(0.3)
    c.std[deel] = 'ok'
    return {'tekst': 'Ingericht voor alle apparaten.'}


def _readiness_fix(fix):
    def fn(c):
        if not isinstance(c, _C):
            return _ECHT[fix](c)
        time.sleep(0.15)
        if fix == 'sp_sharing':
            c.sp['SharingCapability'] = 1
        elif fix == 'od_sharing':
            c.sp['OneDriveSharingCapability'] = 1
        elif fix == 'sp_linktype':
            c.sp['DefaultSharingLinkType'], c.sp['DefaultLinkPermission'] = 1, 1
        elif fix == 'public_groups':
            pass
        else:
            return _ECHT[fix](c)
    return fn


BL._ctx_klant = _ctx
B.BRONNEN['sp'] = lambda c, k: dict(c.sp)
B.BRONNEN['mail'] = lambda c, k: {'voorbeeld.nl': {'spf': ['v=spf1 include:spf.protection.outlook.com -all'], 'dmarc': ['v=DMARC1; p=none' if zlib.crc32(c.tid.encode()) % 2 else 'v=DMARC1; p=reject']}}
B.BRONNEN['std'] = _std
B.sp_zet = _sp_zet
KS_ECHT = KS._uitvoeren
_ECHT = {k: v['fn'] for k, v in R.FIXES.items()}
for _k in ('sp_sharing', 'od_sharing', 'sp_linktype', 'public_groups'):
    R.FIXES[_k] = {**R.FIXES[_k], 'fn': _readiness_fix(_k)}


def _ks_uitvoeren(c, deel, keus):
    if isinstance(c, _C):
        return _std_doe(c, deel, keus)
    return KS_ECHT(c, deel, keus)


KS._uitvoeren = _ks_uitvoeren


# ------------------------------------------------------------------ fase 2-4: bestanden in het geheugen, SharePoint-sites
from . import h_baselinebestand as _F  # noqa: E402
from . import h_sharepoint as _SP  # noqa: E402

_BESTANDEN: dict = {}


def _f_schrijf(pad, obj):
    import json
    _BESTANDEN[pad] = json.dumps(obj, ensure_ascii=False)


def _f_lees(pad):
    import json
    w = _BESTANDEN.get(pad)
    return json.loads(w) if w is not None else None


def _f_lijst(map_):
    return sorted(k[len(map_) + 1:] for k in _BESTANDEN if k.startswith(map_ + '/') and '/' not in k[len(map_) + 1:])


_F.schrijf, _F.lees, _F.lijst, _F.weg = _f_schrijf, _f_lees, _f_lijst, lambda pad: _BESTANDEN.pop(pad, None)
_SP_SITES, _SP_DELEN = _SP.sp_sites, _SP.sp_sharing_set


def _sp_sites(c, b):
    if not isinstance(c, _C):
        return _SP_SITES(c, b)
    time.sleep(0.2)
    return {'sites': [{**x, 'sharingText': _SP.DELEN[x['sharing']][1]} for x in c.sites], 'tenantSharing': c.sp['SharingCapability'],
            'tenantSharingText': _SP.DELEN[c.sp['SharingCapability']][1], 'options': [{'value': k, 'label': v[1]} for k, v in _SP.DELEN.items()]}


def _sp_delen(c, b):
    if not isinstance(c, _C):
        return _SP_DELEN(c, b)
    time.sleep(0.1)
    for x in c.sites:
        if x['url'] == b['url']:
            x['sharing'] = int(b['value'])
    return {}


_SP.sp_sites, _SP.sp_sharing_set = _sp_sites, _sp_delen
