"""Nagebootste Intune-omgeving (Graph) voor de testmodus en voor Scripts/tests/test_klantstandaard.py: onthoudt wat er wordt gemaakt en toegewezen."""
from __future__ import annotations

import base64
import copy
import re
import threading

from .clients import ApiFout

G = '#microsoft.graph.'
ALLE = {'target': {'@odata.type': G + 'allDevicesAssignmentTarget'}}
CONF = '/deviceManagement/deviceEnrollmentConfigurations'
SOORTEN = {'/deviceManagement/configurationPolicies': 'sc', '/deviceManagement/deviceConfigurations': 'dc', '/deviceManagement/groupPolicyConfigurations': 'gp',
           '/deviceManagement/intents': 'intents', '/deviceAppManagement/mobileApps': 'apps', CONF: 'conf', '/deviceManagement/windowsAutopilotDeploymentProfiles': 'ap', '/groups': 'groepen',
           '/deviceManagement/deviceManagementScripts': 'scr', '/deviceManagement/deviceCompliancePolicies': 'cp', '/deviceManagement/deviceShellScripts': 'shell',
           '/deviceManagement/androidDeviceOwnerEnrollmentProfiles': 'aprof', '/deviceAppManagement/mobileAppConfigurations': 'oem'}
STORE = '/deviceManagement/androidManagedStoreAccountEnterpriseSettings'
OEMVELDEN = '/deviceManagement/androidManagedStoreAppConfigurationSchemas/'
QR = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=='
ADE = '/deviceManagement/depOnboardingSettings'


def keuze(did: str, v: str, kids: list | None = None) -> dict:
    return {'settingInstance': {'@odata.type': G + 'deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': did,
                                'choiceSettingValue': {'value': did + v, 'children': kids or []}}}


def _velden(regels: list) -> dict:
    """[(niveau, sleutel, naam, soort, keuzes)] -> de platte lijst zoals Microsoft hem geeft."""
    uit, pad = [], {}
    for i, (n, k, naam, soort, *keuzes) in enumerate(regels, 1):
        pad[n] = i
        uit.append({'index': i, 'parentIndex': pad.get(n - 1), 'schemaItemKey': k, 'displayName': naam, 'dataType': soort, 'selections': [{'name': x, 'value': x if soort == 'multiselect' else str(j)} for j, x in enumerate(keuzes)]})
    return {'nestedSchemaItems': uit, 'exampleJson': ''}


# Verzonnen sleutels, de namen zoals Microsoft ze in de handleiding noemt.
OEM = {'com.samsung.android.knox.kpu': _velden([
           (0, 'profileName', 'Profile name', 'string'), (0, 'doPolicies', 'Device-wide policies (Selectively applicable to Fully Managed Device)', 'bundle'), (1, 'doPoliciesIsControlled', 'Enable device policy controls', 'bool'),
           (1, 'doAppPolicies', 'Application management policies', 'bundle'), (2, 'doAppOn', 'Enable application management controls', 'bool'), (2, 'doPermOn', 'Enable permission controls', 'bool'),
           (0, 'permControls', 'Permission Controls', 'bundleArray'), (1, 'permControl', 'Permission Configuration', 'bundle'),
           (2, 'permPolicy', 'Permission Policy', 'multiselect', 'All files access', 'Appear on top', 'Change system settings', 'Notification access', 'Alarms & Reminders', 'ALL'), (2, 'permPkg', 'Package Name', 'string')]),
       'com.lenovo.oemconfig.rel': _velden([(0, 'apps', 'Application', 'bundle'), (1, 'permAll', 'Enable Permissions for All Applications', 'bool')]),
       'com.zebra.oemconfig.release': _velden([
           (0, 'pkgConfig', 'Package Configuration', 'bundleArray'), (1, 'package', 'Package', 'bundle'), (2, 'packagePackageNameName', 'Package Name', 'string'), (2, 'packagePackageSigningCertifcate', 'Signing Certificate', 'string'),
           (2, 'packagePermissions', 'Permissions', 'bundleArray'), (3, 'packagePermission', 'Permission', 'bundle'), (4, 'permissionName', 'Permission Name', 'string'), (4, 'permissionState', 'Permission State', 'choice', 'Deny', 'Grant')])}


class NepIntune:
    """weiger: {(methode, stuk van het pad): (status, tekst)} om fouten van Microsoft na te doen."""

    def __init__(self, bestaand: bool = True, licentie: bool = True):
        self.n = 0
        self.slot = threading.Lock()
        self.weiger: dict = {}
        self.gedaan: list = []
        self.mdm = 'none' if bestaand else 'none'
        plannen = ['INTUNE_A', 'OFFICE_BUSINESS', 'EXCHANGE_S_STANDARD'] if licentie else ['OFFICE_BUSINESS', 'INTUNE_O365']
        self.sku = [{'skuPartNumber': 'SPB' if licentie else 'O365_BUSINESS_PREMIUM', 'capabilityStatus': 'Enabled', 'consumedUnits': 14, 'prepaidUnits': {'enabled': 15},
                     'servicePlans': [{'servicePlanName': p} for p in plannen]}]
        self.d: dict = {k: {} for k in SOORTEN.values()}
        self.d['conf'] = {
            'hello': {'@odata.type': G + 'deviceEnrollmentWindowsHelloForBusinessConfiguration', 'id': 'hello', 'priority': 0, 'state': 'notConfigured', 'pinMinimumLength': 4, 'pinMaximumLength': 127},
            'esp': {'@odata.type': G + 'windows10EnrollmentCompletionPageConfiguration', 'id': 'esp', 'priority': 0, 'showInstallationProgress': False},
            'bep': {'@odata.type': G + 'deviceEnrollmentPlatformRestrictionsConfiguration', 'id': 'bep', 'priority': 0, 'windowsRestriction': {'platformBlocked': False, 'personalDeviceEnrollmentBlocked': True}}}
        self.dev, self.keys, self.rollen, self.wachtrij = [], [], {}, []
        self.rapport, self.mensen = [], []
        self._mac_begin()
        self.store, self.goedgekeurd = 'boundAndValidated', []
        self.talen: dict = {}   # huisstijl per taal
        if not bestaand:
            return
        self.d['groepen'] = {'g1': {'id': 'g1', 'displayName': 'Intune - Laptops'}}
        od = 'device_vendor_msft_policy_config_onedrivengscv2~policy~onedrivengsc_'
        self.d['sc'] = {'p1': {'id': 'p1', 'name': 'Windows - OneDrive', 'platforms': 'windows10', 'assignments': [copy.deepcopy(ALLE)],
                               'settings': [keuze(od + 'silentaccountconfig', '_1'), keuze(od + 'filesondemandenabled', '_1')]}}
        self.d['sc']['p3'] = {'id': 'p3', 'name': 'Windows - Basis (oud)', 'platforms': 'windows10', 'technologies': 'mdm', 'assignments': [copy.deepcopy(ALLE)],
                              'settings': [keuze(od + 'filesondemandenabled', '_1'), keuze('device_vendor_msft_policy_config_microsoft_edge~policy~microsoft_edge_browsersignin', '_0'),
                                           keuze('device_vendor_msft_policy_config_start_hidepeoplebar', '_1')]}
        self.d['sc']['p4'] = {'id': 'p4', 'name': 'OneDrive test', 'platforms': 'windows10', 'technologies': 'mdm', 'assignments': [], 'settings': [keuze(od + 'silentaccountconfig', '_1')]}
        self.d['gp'] = {'gp1': {'id': 'gp1', 'displayName': 'OneDrive ADMX', 'assignments': [copy.deepcopy(ALLE)], 'waarden': [
            {'id': 'v1', 'enabled': True, 'definition': {'id': 'def1', 'displayName': 'Use OneDrive Files On-Demand'}, 'presentationValues': []},
            {'id': 'v2', 'enabled': True, 'definition': {'id': 'def2', 'displayName': 'Limit the sync app upload speed'}, 'presentationValues': []}]}}
        self.d['dc'] = {'p2': {'id': 'p2', '@odata.type': G + 'windows10EndpointProtectionConfiguration', 'displayName': 'Windows - Versleuteling', 'assignments': [copy.deepcopy(ALLE)],
                               'bitLockerEncryptDevice': True, 'bitLockerSystemDrivePolicy': {'startupAuthenticationRequired': True, 'startupAuthenticationTpmPinUsage': 'required'}}}
        self.d['apps'] = {'a1': {'id': 'a1', '@odata.type': G + 'officeSuiteApp', 'displayName': 'Office 365', 'productIds': ['o365BusinessRetail'], 'excludedApps': {'outlook': True, 'access': True}, 'assignments': [
            {'intent': 'required', 'target': {'@odata.type': G + 'groupAssignmentTarget', 'groupId': 'g1'}}]}}
        self.d['apps']['a2'] = {'id': 'a2', '@odata.type': G + 'win32LobApp', 'displayName': 'Foxit Reader 12 (pakket)', 'assignments': [{'intent': 'required', **copy.deepcopy(ALLE)}]}
        self.dev = [{'id': f'm{i}', 'deviceName': f'LT-{i:02}', 'azureADDeviceId': f'e{i}', 'isEncrypted': i < 4, 'managedDeviceOwnerType': 'company'} for i in range(6)]
        self.dev[2].update(deviceName='DESKTOP-4F7K2LQ'); self.dev[3].update(deviceName='LAPTOP-R92XNV1'); self.dev[4].update(deviceName='DESKTOP-9QX1ZZ7', joinType='hybridAzureADJoined')
        for i, d in enumerate(self.dev):
            d.setdefault('joinType', 'azureADJoined')
            d.update(serialNumber=f'PF3K{i}XY{i}', userDisplayName=['Anouk de Wit', 'Bram Smit', 'Carla Vos', 'Daan Kok', 'Eva Mol', 'Finn Pol'][i], lastSyncDateTime='2026-12-09T08:00:00Z')
        self.d['scr'] = {'s1': {'id': 's1', '@odata.type': G + 'deviceManagementScript', 'displayName': 'RMM installeren', 'fileName': 'rmm.ps1', 'runAsAccount': 'system', 'assignments': [copy.deepcopy(ALLE)],
                                'scriptContent': base64.b64encode(b'iwr https://pinotage.centrastage.net/csm/profile/downloadAgent/99999999-0000-4000-8000-000000000009 -OutFile a.exe; ./a.exe').decode()}}
        self.keys = [{'deviceId': 'e0'}, {'deviceId': 'e1'}]
        for i, (n, v, s) in enumerate([('Directie', 'Private', False), ('Bakkerij', 'Private', False), ('Administratie', 'Private', True), ('Iedereen', 'Public', False)], 1):
            gid = f'aaaaaaaa-0000-4000-8000-00000000000{i}'
            self.d['groepen'][gid] = {'id': gid, 'displayName': n, 'visibility': v, 'securityEnabled': s, 'resourceProvisioningOptions': ['Team'], 'leden': i * 3}

    # ---- pad ontleden
    def _pad(self, p: str) -> tuple:
        p = re.sub(r'^https://graph\.microsoft\.com/(beta|v1\.0)', '', p)
        p, _, vraag = p.partition('?')
        p = re.sub(r"\('([^']+)'\)", r'/\1', p)
        for basis, soort in SOORTEN.items():
            if p == basis or p.startswith(basis + '/'):
                rest = [x for x in p[len(basis):].split('/') if x]
                return soort, (rest[0] if rest else ''), '/'.join(rest[1:]), vraag
        return p, '', '', vraag

    def _check(self, m: str, p: str, body=None) -> None:
        if re.search(r'expand=[^&]*\([^)]*\$expand', p):   # net als Microsoft
            raise ApiFout('The query specified in the URI is not valid. The request includes a $expand path which is too deep. The maximum depth allowed is 1.', 400)
        if 'AutopilotDeploymentProfiles' in p and (body or {}).get('displayName') and re.search(r'[^\w :"?.@$&\[\]{}|\\]', body['displayName']):
            raise ApiFout('An error has occurred', 500)   # Intune weigert o.a. een streepje in de naam
        if '/beta/' not in p:   # net als Microsoft: deze onderdelen kent v1.0 niet
            if str((body or {}).get('@odata.type') or '').endswith('winGetApp'):
                raise ApiFout('Invalid OData type specified: "microsoft.graph.winGetApp".', 400)
            if re.search(r'configurationPolicies|groupPolicy|deviceManagementScripts|/intents|AutopilotDeploymentProfiles|rotateBitLocker|setDeviceName|deviceShellScripts|depOnboardingSettings|importedDeviceIdentities|dataSharingConsents', p):
                raise ApiFout('Resource not found for the segment ' + p, 400)
        for (mm, stuk), (st, tekst) in self.weiger.items():
            if mm == m and stuk in p:
                raise ApiFout(tekst, st)
        if m != 'GET':
            self.gedaan.append((m, p, body))

    # ---- Win32-app met inhoud (v2.169): inhoud, bestand, uploadadres, vastleggen; pas daarna is de app te publiceren en toe te wijzen
    opslag = 'https://opslag.voorbeeld.test/pakket?sig=geheim'

    def _win32(self, m: str, p: str, body=None):
        if m == 'POST' and 'AppInstallationStatusReport' in p:
            rijen = self.rapport[body['skip']:body['skip'] + body['top']]
            return {'TotalRowCount': len(self.rapport), 'Schema': [{'Column': k} for k in ('DeviceId', 'InstallState', 'ErrorCode')], 'Values': [list(x) for x in rijen]}
        x = re.search(r'/mobileApps/([^/]+)/microsoft\.graph\.win32LobApp/contentVersions(?:/(\d+)/files(?:/([^/]+)(/commit|/renewUpload)?)?)?$', p)
        if not x:
            return None
        app, (cv, f, daad) = self._een('apps', x[1]), x.groups()[1:]
        inhoud = app.setdefault('_inhoud', {})
        if not cv:
            nr = str(len(inhoud) + 1)
            inhoud[nr] = {}
            return {'id': nr}
        if not f:
            inhoud[cv]['f1'] = {**body, 'id': 'f1', 'uploadState': 'azureStorageUriRequestPending'}
            return copy.deepcopy(inhoud[cv]['f1'])
        b = inhoud[cv][f]
        if daad == '/commit':
            b.update(uploadState='commitFilePending', sleutels=body['fileEncryptionInfo'])
            return {}
        if daad == '/renewUpload':
            b['uploadState'] = 'azureStorageUriRenewalPending'
            return {}
        uit = copy.deepcopy(b)
        if b['uploadState'].endswith('Pending'):   # de volgende keer klaar
            b['uploadState'] = b['uploadState'].replace('Pending', 'Success')
            b['azureStorageUri'] = self.opslag
        return uit

    def _een(self, soort: str, oid: str) -> dict:
        if oid not in self.d[soort]:
            raise ApiFout('Resource not found', 404)
        return self.d[soort][oid]

    # ---- Mac: Apple-certificaat, Apple Business en Macs
    def _mac_begin(self) -> None:
        self.akkoord, self.cert, self.ade, self.ident, self.macs, self.serie = False, {}, {}, [], [], []

    def _apple(self, m: str, p: str, body=None):
        """Antwoord voor de Apple-onderdelen, of None als het pad daar niet bij hoort."""
        p = re.sub(r'^https://graph\.microsoft\.com/(beta|v1\.0)', '', p).partition('?')[0]
        if p.startswith('/deviceManagement/dataSharingConsents/appleMDMPushCertificate'):
            if m == 'POST':
                self.akkoord = True
            return {'id': 'appleMDMPushCertificate', 'granted': self.akkoord}
        if p.endswith('/downloadApplePushNotificationCertificateSigningRequest'):
            if not self.akkoord:
                raise ApiFout('Data sharing consent is required', 400)
            return {'value': 'UExJU1Q='}
        if p == '/deviceManagement/applePushNotificationCertificate':
            if m == 'PATCH':
                self.cert = {**body, 'topicIdentifier': body.get('topic') or 'com.apple.mgmt.External.nieuw', 'expirationDateTime': '2027-12-20T08:00:00Z'}
                return {}
            if not self.cert:
                raise ApiFout('Resource not found', 404)
            return dict(self.cert)
        if p.endswith('/importDeviceIdentityList'):
            self.serie += [x['importedDeviceIdentifier'] for x in body['importedDeviceIdentities']]
            return {'value': [{'importedDeviceIdentifier': x['importedDeviceIdentifier'], 'status': True} for x in body['importedDeviceIdentities']]}
        if m == 'PATCH' and p.startswith('/deviceManagement/managedDevices/'):
            next(x for x in self.macs if p.endswith('/' + x['id'])).update(body)
            return {}
        if not p.startswith(ADE):
            return None
        rest = [x for x in p[len(ADE):].split('/') if x]
        if not rest:
            if m == 'GET':
                return [{k: v for k, v in x.items() if k not in ('prof', 'std')} for x in self.ade.values()]
            if not body.get('dataSharingConsentGranted'):
                raise ApiFout('Data sharing consent is required', 400)
            i = f'ade{len(self.ade) + 1}'
            self.ade[i] = {**body, 'id': i, 'tokenExpirationDateTime': '0001-01-01T00:00:00Z', 'syncedDeviceCount': 0, 'prof': {}, 'std': ''}
            return {'id': i}
        t = self.ade[rest[0]]
        w = rest[1] if len(rest) > 1 else ''
        if w in ('getEncryptionPublicKey', 'generateEncryptionPublicKey'):
            if m == 'POST':
                t['sleutel'] = True
            elif not t.get('sleutel'):
                raise ApiFout('Not found', 404)
            return {'value': '-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----'}
        if w == 'uploadDepToken':
            t.update(tokenExpirationDateTime='2027-12-20T08:00:00Z', appleIdentifier=body['appleId'], token=body['depToken'])
            self.ident = [{'serialNumber': f'C02TEST{i}AA', 'platform': 'macOS'} for i in range(2)]
            return {}
        if w == 'syncWithAppleDeviceEnrollmentProgram':
            t.update(lastSuccessfulSyncDateTime='2026-12-27T08:00:00Z', syncedDeviceCount=len(self.ident))
            return {}
        if w == 'importedAppleDeviceIdentities':
            return [dict(x) for x in self.ident]
        if w == 'defaultMacOsEnrollmentProfile':
            if not t['std']:
                raise ApiFout('Not found', 404)
            return dict(t['prof'][t['std']])
        if len(rest) == 2:
            if m == 'GET':
                return [dict(x) for x in t['prof'].values()]
            i = f"mp{len(t['prof']) + 1}"
            t['prof'][i] = {**copy.deepcopy(body), 'id': i}
            return {'id': i}
        if m == 'PATCH':
            t['prof'][rest[2]].update(copy.deepcopy(body))
        elif rest[-1] == 'setDefaultProfile':
            t['std'] = rest[2]
        elif rest[-1] == 'updateDeviceProfileAssignment':
            for x in self.ident:
                if x['serialNumber'] in body['deviceIds']:
                    x['requestedEnrollmentProfileId'] = rest[2]
        return {}

    # ---- Android: beheerde Google Play en de inschrijfcode
    def _android(self, m: str, p: str, body=None):
        if STORE in p:
            if p.endswith(('/approveApps', '/addApps')):
                ids = body.get('packageIds') or body['productIds']
                if any(not x.startswith('app:') or 'bestaatniet' in x for x in ids):
                    raise ApiFout('Unknown product', 400)
                self.goedgekeurd += ids
            elif p.endswith('/syncApps'):
                for x in self.goedgekeurd:
                    k = x[4:]
                    if not any(a.get('packageId') == k for a in self.d['apps'].values()):
                        self.d['apps']['gp-' + k] = {'id': 'gp-' + k, '@odata.type': G + 'androidManagedStoreApp', 'displayName': k.split('.')[-1].capitalize(), 'packageId': k, 'publisher': 'Maker',
                                                     'appStoreUrl': 'https://play.google.com/store/apps/details?id=' + k, 'isSystemApp': False, 'assignments': []}
            return {'bindStatus': self.store}
        if OEMVELDEN in p and m == 'GET':
            v = OEM.get(p.split(OEMVELDEN)[1])
            if not v:
                raise ApiFout('Resource not found', 404)
            return copy.deepcopy(v)
        if '/branding/localizations' in p:
            taal = p.split('/branding/localizations')[1].strip('/')
            if m == 'POST':
                if not [k for k in body if k != 'id']:   # zo doet Microsoft het ook
                    raise ApiFout('Provide at least one property to configure branding.', 400)
                self.talen[body['id']] = {**body, 'cdnList': []}
                return {}
            return dict(self.talen[taal]) if taal else {'value': list(self.talen.values())}
        x = re.search(r'/androidDeviceOwnerEnrollmentProfiles/([^/?]+)/createToken$', p)
        if x:
            self._een('aprof', x[1]).update(tokenValue='12345678901234567890', tokenExpirationDateTime='2028-01-01T10:00:00Z', qrCodeImage={'type': 'image/png', 'value': QR})
            return {}
        return None

    # ---- Graph
    def all(self, p: str) -> list:
        self._check('GET', p)
        if (r := self._apple('GET', p)) is not None:
            return r
        if p.endswith('/branding/localizations'):
            return copy.deepcopy(list(self.talen.values()))
        if '/managedDevices' in p and "'macOS'" in p:
            return copy.deepcopy(self.macs)
        soort, oid, sub, vraag = self._pad(p)
        if soort == '/subscribedSkus':
            return self.sku
        if soort == '/deviceManagement/managedDevices':
            return copy.deepcopy(self.dev)
        if soort == '/users':
            return copy.deepcopy(self.mensen)
        if soort == '/informationProtection/bitlocker/recoveryKeys':
            return self.keys
        if sub == 'settings':
            return copy.deepcopy(self._een(soort, oid).get('settings') or [])
        if sub == 'definitionValues':
            return [{k: v for k, v in w.items() if k != 'presentationValues'} for w in copy.deepcopy(self._een(soort, oid).get('waarden') or [])]
        if sub.startswith('definitionValues/') and sub.endswith('/presentationValues'):
            return copy.deepcopy(next(w for w in self._een(soort, oid)['waarden'] if w['id'] == sub.split('/')[1]).get('presentationValues') or [])
        if soort == 'groepen' and "'Team'" in vraag:
            return [copy.deepcopy(g) for g in self.d['groepen'].values() if g.get('resourceProvisioningOptions')]
        if soort == 'groepen' and sub == 'members' and 'lid' in self._een(soort, oid):
            return copy.deepcopy(self._een(soort, oid)['lid'])
        if soort == 'groepen' and sub == 'members':
            return [{'id': f'u{i}'} for i in range(self._een(soort, oid).get('leden') or 0)]
        if soort == 'groepen' and 'displayName eq' in vraag:
            naam = re.search(r"displayName eq '([^']+)'", vraag)[1]
            return [copy.deepcopy(g) for g in self.d['groepen'].values() if g['displayName'] == naam]
        if sub in ('deviceRunStates', 'deviceStatuses'):
            return copy.deepcopy(self._een(soort, oid).get(sub) or [])
        if soort == '/devices':
            return [{'id': f"obj-{d['azureADDeviceId']}", 'deviceId': d['azureADDeviceId'], 'displayName': d['deviceName']} for d in self.dev]
        if soort.startswith('/users/') and 'directoryRole' in soort:
            return copy.deepcopy(self.rollen.get(soort.split('/')[2]) or [])
        if soort in self.d and not oid:
            return [{k: v for k, v in copy.deepcopy(x).items() if k not in ('settings', 'scriptContent')} for x in self.d[soort].values()]
        raise ApiFout('Resource not found for the segment ' + p, 404)

    def get(self, p: str) -> dict:
        self._check('GET', p)
        if (r := self._apple('GET', p)) is not None:
            return r
        if (r := self._android('GET', p)) is not None:
            return r
        if (r := self._win32('GET', p)) is not None:
            return r
        if '/managedDevices/' in p and 'processorArchitecture' in p:
            return next({'id': d['id'], 'processorArchitecture': d.get('cpu', 'unknown'), 'usersLoggedOn': d.get('usersLoggedOn') or []} for d in self.dev if f"/{d['id']}?" in p)
        if 'mobileDeviceManagementPolicies' in p:
            return {'value': [{'id': '0000000a-0000-0000-c000-000000000000', 'appliesTo': self.mdm, 'includedGroups': []}]}
        if 'deviceRegistrationPolicy' in p:
            return {'azureADJoin': {'allowedToJoin': {'@odata.type': G + 'allDeviceRegistrationMembership'}}}
        soort, oid, sub, _ = self._pad(p)
        if soort in self.d and oid and not sub:
            return {k: v for k, v in copy.deepcopy(self._een(soort, oid)).items() if k not in ('settings', 'waarden')}
        raise ApiFout('Resource not found', 404)

    def post(self, p: str, body=None) -> dict:
        if 'getByIds' in p:
            return {'value': [g for i, g in self.d['groepen'].items() if i in body['ids']]}
        self._check('POST', p, body)
        if (r := self._apple('POST', p, body)) is not None:
            return r
        if (r := self._android('POST', p, body)) is not None:
            return r
        if (r := self._win32('POST', p, body)) is not None:
            return r
        if p.endswith('/deviceCompliancePolicies') and not body.get('scheduledActionsForRule'):   # net als Microsoft
            raise ApiFout('Compliance policy must have at least one block action', 400)
        soort, oid, sub, _ = self._pad(p)
        if p.endswith(('/syncDevice', '/rebootNow')):
            self.wachtrij.append(tuple(p.split('/')[-2:]))
            return {}
        if soort == 'groepen' and sub == 'members/$ref':
            i = body['@odata.id'].rsplit('/', 1)[-1]
            self._een(soort, oid).setdefault('lid', []).append({'id': i, 'displayName': i, '@odata.type': G + ('device' if i.startswith('obj-') else 'user')})
            return {}
        if 'rotateBitLockerKeys' in p:
            d = next(x for x in self.dev if f"/{x['id']}/" in p)
            self.keys.append({'deviceId': d['azureADDeviceId']})
            return {}
        if 'setDeviceName' in p:
            next(x for x in self.dev if f"/{x['id']}/" in p)['deviceName'] = body['deviceName']
            return {}
        with self.slot:
            if not oid:
                self.n += 1
                oid = f'n{self.n}'
                self.d[soort][oid] = {**copy.deepcopy(body), 'id': oid, 'assignments': []}
                return copy.deepcopy(self.d[soort][oid])
            x = self._een(soort, oid)
            if sub == 'assign' and '_inhoud' in x and not x.get('committedContentVersion'):   # net als Microsoft
                raise ApiFout('The app is not published.', 400)
            if sub == 'assign':
                x['assignments'] = copy.deepcopy(body.get('assignments') or body.get('mobileAppAssignments') or body.get('deviceManagementScriptAssignments') or [])
            elif sub == 'assignments':
                self.n += 1
                x['assignments'].append({**copy.deepcopy(body), 'id': f'toe{self.n}'})
            elif sub == 'updateDefinitionValues':
                x['waarden'] = [w for w in x.get('waarden') or [] if w['id'] not in body['deletedIds']] + [
                    {'id': f'w{i}', 'enabled': w['enabled'], 'definition': {'id': w['definition@odata.bind'].split("'")[1], 'displayName': w['definition@odata.bind'].split("'")[1]},
                     'presentationValues': [{**{k: v for k, v in q.items() if k != 'presentation@odata.bind'}, 'presentation': {'id': q['presentation@odata.bind'].split("'")[3]}}
                                            for q in w.get('presentationValues') or []]}
                    for i, w in enumerate(body['added'])]
            else:
                raise ApiFout('Resource not found', 404)
        return {}

    def patch(self, p: str, body: dict) -> dict:
        self._check('PATCH', p, body)
        if 'mobileDeviceManagementPolicies' in p:
            self.mdm = body['appliesTo']
            return {}
        if (r := self._apple('PATCH', p, body)) is not None:
            return r
        soort, oid, _, _ = self._pad(p)
        self._een(soort, oid).update(copy.deepcopy(body))
        return {}

    def req(self, m: str, p: str, body=None, headers=None) -> dict:
        if m != 'PUT':
            raise ApiFout('Niet nagebootst', 400)
        self._check(m, p, body)
        soort, oid, _, _ = self._pad(p)
        oud = self._een(soort, oid)
        self.d[soort][oid] = {**copy.deepcopy(body), 'id': oid, 'assignments': oud['assignments']}
        return {}

    def delete(self, p: str) -> dict:
        self._check('DELETE', p)
        soort, oid, sub, _ = self._pad(p)
        x = self._een(soort, oid)
        if soort == 'groepen' and sub.startswith('members/'):
            x['lid'] = [y for y in x.get('lid') or [] if y['id'] != sub.split('/')[1]]
            return {}
        if sub.startswith('assignments/'):
            x['assignments'] = [a for a in x['assignments'] if a['id'] != sub.split('/')[1]]
            return {}
        if soort == 'ap' and x['assignments']:
            raise ApiFout('Profile is assigned', 400)
        self.d[soort].pop(oid)
        return {}


# ---------------------------------------------------------------- SharePoint (nummers van sites en bibliotheken)
TEAMSITE = 'https://voorbeeld.sharepoint.com/sites/'


def sites(g: NepIntune) -> dict:
    return {i: TEAMSITE + x['displayName'] for i, x in g.d['groepen'].items() if x.get('resourceProvisioningOptions')}


def sp_req(c, site: str, methode: str, pad: str, params=None, **_) -> dict:
    """Nagebootste SharePoint-REST voor h_klantteams: twee bibliotheken per team, plus wat Teams zelf aanmaakt."""
    naam = site.rstrip('/').split('/')[-1]
    nr = next(i for i, x in c.g.d['groepen'].items() if x['displayName'] == naam)[-1]
    if pad == '/_api/web':
        return {'Id': f'bbbbbbbb-0000-4000-8000-00000000000{nr}', 'Title': naam, 'Url': site}
    if pad == '/_api/site':
        return {'Id': f'cccccccc-0000-4000-8000-00000000000{nr}', 'Url': site}
    lijst = lambda k, t, n, m: {'Id': f'dddddddd-000{k}-4000-8000-00000000000{nr}', 'Title': t, 'ItemCount': n, 'RootFolder': {'ServerRelativeUrl': f'/sites/{naam}/{m}'}}  # noqa: E731
    return {'value': [lijst(3, 'Siteactiva', 4, 'SiteAssets'), lijst(2, 'Archief', 12840, 'Archief'), lijst(1, 'Documenten', 640 * int(nr), 'Gedeelde documenten')]}
