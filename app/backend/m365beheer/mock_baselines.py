"""Testmodus voor Baselines (v2.162): per klant een nep-tenant (Business Basic, Standard of Premium, afhankelijk van de tenant-ID) waarop de
echte meet- en zetlogica van h_baselineregels/h_baselines draait. Wijzigingen blijven in het geheugen. Geen echte namen of domeinen."""
from __future__ import annotations

import re
import time
import uuid
import zlib
from datetime import datetime, timedelta, timezone

from . import h_baselineregels as B
from . import h_baselines as BL
from . import h_klantstandaard as KS
from . import h_readiness as R
from .clients import ApiFout
from .context import API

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
        s.nood, s.geen_rol = nr % 5 != 4, nr % 2 == 0
        s.groepen = [{'id': 'g1', 'displayName': 'Projecten', 'visibility': 'Public'}, {'id': 'g2', 'displayName': 'Directie', 'visibility': 'Private'},
                     {'id': 'g3', 'displayName': 'Alle medewerkers', 'visibility': 'Private'}]
        # Eigen inrichting (om een baseline uit vast te leggen): alleen bij Premium, met kleine verschillen per klant
        s.loc, s.dc, s.gp, s.defs = [], [], [], {}
        s.col = {d: [] for d in COLS}
        s.col['deviceEnrollmentConfigurations'] = [{'id': f'enr-def{nr}', '@odata.type': '#microsoft.graph.deviceEnrollmentLimitConfiguration', 'priority': 0,
                                                    'displayName': 'All users and all devices', 'limit': 5 if nr % 2 else 15, 'assignments': []}]
        if soort == 'premium' and nr % 2 == 0:   # een voorbeeldklant met van alles om over te zetten
            s.col['assignmentFilters'] = [{'id': 'flt1', 'displayName': 'Alleen bedrijfsapparaten', 'platform': 'windows10AndLater', 'rule': '(device.deviceOwnership -eq "Corporate")'}]
            s.col['mobileApps'] = [
                {'id': 'app1', '@odata.type': '#microsoft.graph.winGetApp', 'displayName': 'Company Portal', 'packageIdentifier': '9WZDNCRFJ3PZ', 'publisher': 'Microsoft',
                 'installExperience': {'runAsAccount': 'user'}, 'isAssigned': True,
                 'assignments': [{'intent': 'required', 'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g3',
                                                                    'deviceAndAppManagementAssignmentFilterId': 'flt1', 'deviceAndAppManagementAssignmentFilterType': 'include'}}]},
                {'id': 'app2', '@odata.type': '#microsoft.graph.win32LobApp', 'displayName': 'Boekhoudpakket', 'fileName': 'setup.intunewin', 'assignments': []}]
            s.col['iosManagedAppProtections'] = [{'id': 'mam1', 'displayName': 'Outlook beveiligen', 'pinRequired': True, 'appGroupType': 'selectedPublicApps',
                                                  'apps': [{'id': 'x', 'mobileAppIdentifier': {'@odata.type': '#microsoft.graph.iosMobileAppIdentifier', 'bundleId': 'com.microsoft.Office.Outlook'}}],
                                                  'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g3'}}]}]
            s.col['androidManagedAppProtections'] = [{'id': 'mam2', 'displayName': 'Outlook beveiligen', 'pinRequired': False, 'appGroupType': 'selectedPublicApps', 'apps': [], 'assignments': []}]
            s.col['deviceManagementScripts'] = [{'id': 'scr1', 'displayName': 'Snelkoppeling intranet', 'scriptContent': 'V3JpdGUtSG9zdCAnaGFsbG8n', 'runAsAccount': 'user',
                                                 'fileName': 'snelkoppeling.ps1', 'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]}]
            s.col['deviceHealthScripts'] = [{'id': 'rem1', 'displayName': 'Schijfruimte opruimen', 'detectionScriptContent': 'ZXhpdCAx', 'remediationScriptContent': 'ZXhpdCAw',
                                             'isGlobalScript': False, 'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'},
                                                                                       'runRemediationScript': True, 'runSchedule': {'@odata.type': '#microsoft.graph.deviceHealthScriptDailySchedule', 'interval': 1, 'time': '09:00:00'}}]},
                                            {'id': 'rem-ms', 'displayName': 'Microsoft-script', 'isGlobalScript': True, 'assignments': []}]
            s.col['windowsFeatureUpdateProfiles'] = [{'id': 'upd1', 'displayName': 'Windows 11 24H2', 'featureUpdateVersion': 'Windows 11, version 24H2',
                                                      'endOfSupportDate': '2027-10-01', 'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g3'}}]}]
            s.col['deviceEnrollmentConfigurations'][0]['limit'] = 10
            s.col['deviceEnrollmentConfigurations'].append({'id': 'enr-esp', '@odata.type': '#microsoft.graph.windows10EnrollmentCompletionPageConfiguration', 'priority': 1,
                                                            'displayName': 'Inschrijvingsstatus', 'showInstallationProgress': True, 'selectedMobileAppIds': ['app1'],
                                                            'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g3'}}]})
            s.col['windowsAutopilotDeploymentProfiles'] = [{'id': 'apf1', 'displayName': 'Standaard Autopilot', 'deviceNameTemplate': 'JD-%RAND:5%',
                                                            'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': 'g2'}}]}]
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

    def _col(s, p):
        """Generieke Intune-verzameling (overzetten, v2.163): (lijst, id of '', rest) of None."""
        p = p.split('?')[0].replace('https://graph.microsoft.com/beta', '')
        delen = [d for d in p.split('/') if d]
        for i, d in enumerate(delen):
            if d in COLS:
                return s.col.setdefault(d, []), (delen[i + 1] if len(delen) > i + 1 else ''), '/'.join(delen[i + 2:]), d
        return None

    def batch_all(s, paden, tegelijk=4):
        """Groepseigenaren van sites (zoals Graph $batch): g2 (Archief) heeft geen eigenaar."""
        uit = []
        for p in paden:
            g = p.split('/')[2]
            uit.append([] if g == 'g2' else [{'displayName': 'Eigenaar Voorbeeld', 'mail': 'eigenaar@voorbeeld.nl'}, {'displayName': 'Tweede Eigenaar'}][:1 + (g == 'g0')])
        return uit

    def all(s, p):
        time.sleep(0.05)
        col = s._col(p)
        if col:
            l, pid, rest, _n = col
            if pid and rest == 'assignments':
                return [dict(a) for x in l if x['id'] == pid for a in x.get('assignments') or []]
            return [dict(x) for x in l]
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
        if '/definitionValues' in p:   # net als Microsoft: maar een niveau $expand, waarden per instelling apart
            if p.count('$expand') > 1:
                raise ApiFout('The query specified in the URI is not valid. Nested $expand is not supported.', 400)
            defs = s.defs.get(p.split('groupPolicyConfigurations/')[1].split('/')[0], [])
            if '/presentationValues' in p:
                did = p.split('/definitionValues/')[1].split('/')[0]
                return [dict(w) for d in defs if str(d.get('id')) == did for w in d.get('presentationValues') or []]
            return [{k: v for k, v in d.items() if k != 'presentationValues'} for d in defs]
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
        col = s._col(p)
        if col and col[1]:
            return dict(next((x for x in col[0] if x['id'] == col[1]), {}))
        if '/authenticationMethodConfigurations/' in p:
            return dict(next((x for x in s.methoden if x['id'] == p.rsplit('/', 1)[-1]), {}))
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
        col = s._col(p)
        if col and col[1]:
            for x in col[0]:
                if x['id'] == col[1]:
                    x.update({k: v for k, v in body.items() if k != 'id'})
            return {}
        if 'authorizationPolicy' in p:
            if s.geen_rol:   # net als bij een klant waarvan de GDAP-relatie de rol Privileged Role Administrator mist
                raise ApiFout('Insufficient privileges to complete the operation.', 403)
            for k, v in body.items():
                (s.authz['defaultUserRolePermissions'].update(v) if k == 'defaultUserRolePermissions' else s.authz.__setitem__(k, v))
        elif 'identitySecurityDefaults' in p:
            s.sd = body['isEnabled']
        elif p.startswith('/groups/'):
            next(g for g in s.groepen if g['id'] == p.rsplit('/', 1)[-1]).update(body)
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
        col = s._col(p)
        if col:
            l, pid, rest, naam = col
            if not pid:
                x = {**body, 'id': f'{naam}-n{len(l) + 1}', 'assignments': []}
                l.append(x)
                return x
            obj = next((x for x in l if x['id'] == pid), None)
            if obj is not None and rest == 'assign':
                obj['assignments'] = next(iter(body.values()))
            elif obj is not None and rest == 'assignments':
                obj.setdefault('assignments', []).append(body)
            elif obj is not None and rest == 'targetApps':
                obj['apps'] = body['apps']
            return {}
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


COLS = ('assignmentFilters', 'mobileApps', 'iosManagedAppProtections', 'androidManagedAppProtections', 'windowsManagedAppProtections',
        'targetedManagedAppConfigurations', 'mobileAppConfigurations', 'deviceManagementScripts', 'deviceShellScripts', 'deviceHealthScripts',
        'windowsFeatureUpdateProfiles', 'windowsQualityUpdateProfiles', 'windowsDriverUpdateProfiles', 'deviceEnrollmentConfigurations',
        'windowsAutopilotDeploymentProfiles', 'intents')
_PS_RE = re.compile(r'^(New|Set|Enable|Disable)-(\w+)$')


def _ps_generiek(st: dict, cmd: str, kw: dict) -> None:
    """New-/Set-/Enable-/Disable- voor cmdlets zonder eigen afhandeling (overzetten): werkt op st['Get-<zelfde>']."""
    if 'NietBestaand' in kw:
        raise ApiFout("A parameter cannot be found that matches parameter name 'NietBestaand'.")
    m = _PS_RE.match(cmd)
    if not m:
        return
    werk, naam = m.groups()
    l = st.setdefault('Get-' + naam, [])
    if werk == 'New':
        oud = next((x for x in l if x.get('Name') == kw.get('Name')), None)
        if oud:
            raise ApiFout(f"Er bestaat al een object met de naam {kw.get('Name')}.")
        l.append({'Name': kw.get('Name'), **kw, 'Guid': uuid.uuid4().hex, **({'State': 'Enabled'} if naam.endswith('Rule') else {})})
        return
    ident = str(kw.get('Identity') or '')
    x = next((x for x in l if ident in (str(x.get('Name')), str(x.get('Identity')), str(x.get('Guid')))), None)
    if x is None:
        raise ApiFout(f"Couldn't find object \"{ident}\".")
    if werk == 'Set':
        x.update({k: v for k, v in kw.items() if k != 'Identity'})
    else:
        x['State'] = 'Enabled' if werk == 'Enable' else 'Disabled'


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
        if soort == 'premium' and nr % 2 == 0:   # voorbeeldklant voor overzetten
            s.st['Get-AntiPhishPolicy'].append({'Name': 'Anti-phishing directie', 'IsDefault': False, 'EnableMailboxIntelligence': True, 'PhishThresholdLevel': 3,
                                                'TargetedUsersToProtect': ['directeur@voorbeeld.nl'], 'Guid': 'aph1'})
            s.st['Get-AntiPhishRule'] = [{'Name': 'Anti-phishing directie', 'AntiPhishPolicy': 'Anti-phishing directie', 'RecipientDomainIs': ['voorbeeld.nl'],
                                          'State': 'Enabled', 'Priority': 0}]
            s.st['Get-TransportRule'] = [{'Name': 'Waarschuwing externe afzender', 'State': 'Enabled', 'FromScope': 'NotInOrganization',
                                          'PrependSubject': '[Extern] ', 'NietBestaand': 'x', 'Guid': 'tr1'}]
            s.st['Get-SafeLinksPolicy'] = [{'Name': 'Safe Links iedereen', 'EnableSafeLinksForEmail': True, 'TrackClicks': True, 'Guid': 'sl1'}]
            s.st['Get-SafeLinksRule'] = [{'Name': 'Safe Links iedereen', 'SafeLinksPolicy': 'Safe Links iedereen', 'RecipientDomainIs': ['voorbeeld.nl'], 'State': 'Enabled'}]
        s.ipps = {'Get-DlpCompliancePolicy': [], 'Get-DlpComplianceRule': [], 'Get-RetentionCompliancePolicy': [], 'Get-RetentionComplianceRule': [],
                  'Get-Label': [], 'Get-LabelPolicy': [], 'Get-UnifiedAuditLogRetentionPolicy': []}
        if soort == 'premium' and nr % 2 == 0:
            s.ipps['Get-UnifiedAuditLogRetentionPolicy'] = [{'Name': 'Aanmeldingen 1 jaar bewaren', 'RetentionDuration': 'TwelveMonths', 'Priority': 100,
                                                             'RecordTypes': ['AzureActiveDirectoryStsLogon'], 'UserIds': ['iemand@voorbeeld.nl'], 'Guid': 'aud1'}]
            s.ipps['Get-RetentionCompliancePolicy'] = [{'Name': 'E-mail 7 jaar bewaren', 'ExchangeLocation': [{'Name': 'All'}], 'Enabled': True, 'Guid': 'ret1'}]
            s.ipps['Get-RetentionComplianceRule'] = [{'Name': 'E-mail 7 jaar bewaren', 'Policy': 'E-mail 7 jaar bewaren', 'RetentionDuration': 2555,
                                                      'RetentionComplianceAction': 'Keep'}]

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
            doel = next((x for x in s.st[k] if kw.get('Identity') and kw.get('Identity') in (x.get('Name'), x.get('Guid'))), s.st[k][0])
            doel.update({a: b for a, b in w.items() if a != 'Identity'})
        if cmd == 'Set-ExternalInOutlook':
            s.st['Get-ExternalInOutlook'] = [{'Enabled': True}]
        if cmd == 'Set-DkimSigningConfig' or cmd == 'New-DkimSigningConfig':
            s.st['Get-DkimSigningConfig'] = [{'Domain': 'voorbeeld.nl', 'Enabled': True}]
        if cmd not in zet and cmd not in ('Set-ExternalInOutlook', 'Set-DkimSigningConfig', 'New-DkimSigningConfig'):
            _ps_generiek(s.st, cmd, kw)
        return [dict(x) for x in s.st.get(cmd, [])]

    def een(s, cmd, **kw):
        r = s.run(cmd, **kw)
        return r[0] if r else None


class _IP:
    """Security & Compliance (Purview) van een nep-klant."""

    def __init__(s, x):
        s.x = x

    def run(s, cmd, **kw):
        time.sleep(0.05)
        _ps_generiek(s.x.ipps, cmd, kw)
        return [dict(y) for y in s.x.ipps.get(cmd, [])]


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
        s.std.update(bitlocker='dubbel', edgebeleid='anders', hello='deels')
        s.sites = [{'url': f'https://voorbeeld{nr}.sharepoint.com/sites/{n.lower()}', 'title': n, 'template': 'GROUP#0', 'usedMb': u, 'maxMb': 1048576 if n != 'Archief' else u * 1.05,
                    'sharing': (2 if (nr + i) % 3 == 0 else 1) if n != 'Directie' else 0, 'modified': '2026-12-01T10:00:00Z', 'owner': '',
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
    punten = {'ok': [], 'mist': [{'s': 'mist', 'text': 'Nog niet ingericht.'}],
              'dubbel': [{'s': 'dubbel', 'text': 'Alles staat op één plek', 'why': "Nu dubbel geregeld: 'Windows - Versleuteling', 'Justdata - BitLocker'"}],
              'deels': [{'s': 'deels', 'text': 'Een pincode van minstens 6 tekens', 'why': "Geldt alleen voor 'Laptops'", 'pid': 'sc:h1'}],
              'anders': [{'s': 'anders', 'text': 'Aangemeld met het werkaccount', 'why': "Staat anders in het profiel 'Edge (oud)'", 'pid': 'sc:e1'}]}
    return {'parts': [{'key': d, 'state': st, 'what': 'Ingericht.', 'points': punten[st]} for d, st in c.std.items()],
            'existing': [{'id': 'sc:e1', 'name': 'Edge (oud)', 'can': ['weg', 'eruit'], 'extra': ['Startpagina']}]}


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
for _k in ('sp_sharing', 'od_sharing', 'sp_linktype'):
    R.FIXES[_k] = {**R.FIXES[_k], 'fn': _readiness_fix(_k)}


def _ks_uitvoeren(c, deel, keus):
    if isinstance(c, _C):
        return _std_doe(c, deel, keus)
    return KS_ECHT(c, deel, keus)


KS._uitvoeren = _ks_uitvoeren


def _klantlogin(c, b):
    """Nep-aanmelding met een beheeraccount van de klant: daarna weigert het autorisatiebeleid niet meer."""
    time.sleep(0.8)
    _ctx(c, str(b.get('tid') or '')).g.geen_rol = False
    return {'account': 'beheer@voorbeeld.onmicrosoft.com'}


API['bl.klantlogin'] = _klantlogin
BL._login_nodig = lambda c, tid: _ctx(c, tid).g.geen_rol
BL.NAKIJKEN = (0.5, 1)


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



# ------------------------------------------------------------------ v2.163 overzetten: Purview van de nep-klanten
from . import h_beleidsoorten as _BS  # noqa: E402

_IPPS_ECHT = _BS._ipps


def _ipps(c):
    return _IP(c.x) if isinstance(c, _C) else _IPPS_ECHT(c)


_BS._ipps = _ipps

# mock.py vervangt _ca_beleid voor zijn eigen testklant; de nep-klanten van Baselines gebruiken hun eigen beleid
from . import h_m365standaard as _M  # noqa: E402

_CA_ECHT = _M._ca_beleid


def _ca_beleid(c):
    if not isinstance(c, _C):
        return _CA_ECHT(c)
    try:
        return c.g.all('/identity/conditionalAccess/policies')
    except ApiFout:
        return None


_M._ca_beleid = _ca_beleid
_CA_POST_ECHT = _M._ca_post


def _ca_post(c, pid, body):
    if not isinstance(c, _C):
        return _CA_POST_ECHT(c, pid, body)
    pad = '/identity/conditionalAccess/policies'
    return c.g.patch(f'{pad}/{pid}', body) if pid else c.g.post(pad, body)


_M._ca_post = _ca_post
