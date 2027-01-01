"""Testmodus voor h_m365extra (v2.170): strenge nagebootste Graph en Exchange voor de nieuwe beheerfuncties. De echte code draait hierop.

Streng zoals Microsoft: onbekende parameter of onbekend veld, ontbrekende verplichte parameter of ongeldige waarde = fout."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from . import mock_agenda as MA, mock_exchange as M
from .clients import ApiFout

_nu = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).strftime('%Y-%m-%dT%H:%M:%SZ')   # noqa: E731
DOM = M._DOM


def _begin() -> dict:
    return {
        'geblokkeerd': [{'SenderAddress': f'verkoop@{DOM}', 'Reason': 'OutboundSpamLast24Hours=812;ExceedingLimitType=RecipientRateLimit', 'CreatedDatetime': _nu(hours=5)}],
        'tabl': [{'Identity': 'RgAA1', 'Value': 'phish.voorbeeld.test', 'Action': 'Block', 'ListType': 'Sender', 'ExpirationDate': None, 'Notes': 'Nepfactuur', 'LastModifiedDateTime': _nu(days=9)},
                 {'Identity': 'RgAA2', 'Value': '*.nep-inlog.voorbeeld.test', 'Action': 'Block', 'ListType': 'Url', 'ExpirationDate': _nu(days=-20), 'Notes': '', 'LastModifiedDateTime': _nu(days=2)}],
        'mobiel': [{'Identity': f'korenaar/anna/ExchangeActiveSyncDevices/REST-Outlook-{i}', 'DeviceFriendlyName': n, 'DeviceModel': n, 'DeviceType': 'Outlook', 'DeviceOS': o, 'ClientType': 'Outlook',
                    'FirstSyncTime': _nu(days=300), 'LastSuccessSync': _nu(days=d), 'DeviceAccessState': 'Allowed'} for i, (n, o, d) in enumerate((('iPhone van Anna', 'iOS 19.1', 0), ('Oude Samsung', 'Android 13', 410)))],
        'dl': {'RequireSenderAuthenticationEnabled': True, 'ManagedBy': ['Anna de Vries']},
        'ruimtes': [{'PrimarySmtpAddress': f'vergaderruimte@{DOM}', 'DisplayName': 'Vergaderruimte 1e verdieping', 'RecipientTypeDetails': 'RoomMailbox', 'ResourceCapacity': 8,
                     'cal': {'AutomateProcessing': 'AutoAccept', 'AllowConflicts': False, 'BookingWindowInDays': 180}},
                    {'PrimarySmtpAddress': f'beamer@{DOM}', 'DisplayName': 'Beamer', 'RecipientTypeDetails': {'Value': 'EquipmentMailbox'}, 'ResourceCapacity': None,
                     'cal': {'AutomateProcessing': 'AutoUpdate', 'AllowConflicts': False, 'BookingWindowInDays': 180}}],
        'weg': [{'id': 'de1e7ed0-0000-4000-8000-000000000001', 'displayName': 'Hugo de Groot', 'userPrincipalName': 'de1e7ed000004000800000000000' + f'0001hugo.degroot@{DOM}', 'deletedDateTime': _nu(days=4)},
                {'id': 'de1e7ed0-0000-4000-8000-000000000002', 'displayName': 'Oud Stagiair', 'userPrincipalName': 'de1e7ed000004000800000000000' + f'0002stage@{DOM}', 'deletedDateTime': _nu(days=27)}],
        'manager': {'u1': 'u0'}, 'eigenaren': {}, 'tap': set(), 'acties': [], 'auditAan': True,
    }


ST = _begin()
SOORT = {'Sender', 'Url', 'FileHash', 'IP'}
_MB = {'Identity', 'DisplayName', 'ResourceCapacity', 'GrantSendOnBehalfTo', 'ForwardingSmtpAddress', 'DeliverToMailboxAndForward', 'HiddenFromAddressListsEnabled'}
# cmdlet -> (toegestane parameters, verplichte parameters); namen van Microsoft Learn
CMD = {
    'Get-BlockedSenderAddress': ({'SenderAddress'}, set()),
    'Remove-BlockedSenderAddress': ({'SenderAddress', 'Reason'}, {'SenderAddress'}),
    'Get-TenantAllowBlockListItems': ({'ListType', 'ExpirationDate', 'NoExpiration', 'Allow', 'Block', 'Entry', 'ListSubType', 'OutputJson'}, {'ListType'}),
    'New-TenantAllowBlockListItems': ({'Entries', 'ListType', 'ExpirationDate', 'NoExpiration', 'Allow', 'Block', 'ListSubType', 'LogExtraDetails', 'Notes', 'OutputJson', 'RemoveAfter', 'SubmissionID'}, {'Entries', 'ListType'}),
    'Remove-TenantAllowBlockListItems': ({'Entries', 'Ids', 'ListType', 'ListSubType', 'OutputJson'}, {'ListType'}),
    'Get-MobileDeviceStatistics': ({'Identity', 'Mailbox', 'ActiveSync', 'GetMailboxLog', 'OWAforDevices', 'RestApi', 'ShowRecoveryPassword', 'UniversalOutlook'}, set()),
    'Clear-MobileDevice': ({'Identity', 'AccountOnly', 'Cancel', 'Confirm', 'NotificationEmailAddresses'}, {'Identity'}),
    'Remove-MobileDevice': ({'Identity', 'Confirm'}, {'Identity'}),
    'Get-DistributionGroup': ({'Identity', 'ResultSize', 'Filter', 'ManagedBy', 'RecipientTypeDetails'}, set()),
    'Set-DistributionGroup': ({'Identity', 'ManagedBy', 'RequireSenderAuthenticationEnabled', 'BypassSecurityGroupManagerCheck', 'DisplayName', 'Name', 'HiddenFromAddressListsEnabled'}, {'Identity'}),
    'Get-Mailbox': ({'Identity', 'RecipientTypeDetails', 'ResultSize', 'Filter'}, set()),
    'New-Mailbox': ({'Name', 'DisplayName', 'Alias', 'PrimarySmtpAddress', 'Shared', 'Room', 'Equipment'}, {'Name'}),
    'Set-Mailbox': (_MB, {'Identity'}),
    'Get-CalendarProcessing': ({'Identity', 'ResultSize'}, {'Identity'}),
    'Set-CalendarProcessing': ({'Identity', 'AutomateProcessing', 'AllowConflicts', 'BookingWindowInDays', 'DeleteSubject', 'AddOrganizerToSubject', 'MaximumDurationInMinutes', 'ResourceDelegates'}, {'Identity'}),
    'Search-UnifiedAuditLog': ({'StartDate', 'EndDate', 'Formatted', 'FreeText', 'HighCompleteness', 'IPAddresses', 'ObjectIds', 'Operations', 'RecordType', 'ResultSize', 'SessionCommand', 'SessionId', 'SiteIds', 'UserIds'}, {'StartDate', 'EndDate'}),
    'Get-AdminAuditLogConfig': ({'Identity'}, set()),
}


def _audit(p: dict) -> list[dict]:
    if not 1 <= int(p.get('ResultSize', 100)) <= 5000 or p.get('SessionCommand') not in (None, 'ReturnLargeSet', 'ReturnNextPreviewPage'):
        raise ApiFout('Cannot process argument transformation on parameter SessionCommand.')
    if not ST['auditAan'] or p['SessionId'] in ST.setdefault('sessies', set()):   # zelfde sessie = volgende bladzijde, hier altijd leeg
        return []
    ST['sessies'].add(p['SessionId'])
    wie = f'anna.devries@{DOM}'
    r = [('New-InboxRule', 'Exchange', wie, '203.0.113.8:51234', 'facturen', {'Parameters': [{'Name': 'DeleteMessage', 'Value': 'True'}, {'Name': 'SubjectContainsWords', 'Value': 'factuur'}]}),
         ('FileDeleted', 'SharePoint', f'bram.jansen@{DOM}', '198.51.100.4', 'https://korenaar.sharepoint.com/sites/administratie/Gedeelde documenten/Offertes 2026.xlsx', {'SourceFileName': 'Offertes 2026.xlsx', 'SiteUrl': 'https://korenaar.sharepoint.com/sites/administratie/', 'SourceRelativeUrl': 'Gedeelde documenten'}),
         ('UserLoginFailed', 'AzureActiveDirectory', wie, '[2001:db8::1]:443', 'Office 365', {'ResultStatus': 'Failed'}), ('UserLoggedIn', 'AzureActiveDirectory', wie, '203.0.113.8', 'Office 365', {'ResultStatus': 'Success'}),
         ('AnonymousLinkCreated', 'SharePoint', f'bram.jansen@{DOM}', '198.51.100.4', 'https://korenaar.sharepoint.com/sites/winkels/Foto.jpg', {}), ('Add member to role.', 'AzureActiveDirectory', f'beheer@{DOM}', '', wie, {})]
    uit = []
    for i, (op, w, u, ip, obj, x) in enumerate(r):
        if p.get('Operations') and op not in p['Operations'] or p.get('UserIds') and u not in p['UserIds'] or p.get('FreeText') and p['FreeText'].lower() not in (op + obj).lower():
            continue
        t = (datetime.now(timezone.utc) - timedelta(hours=i * 3 + 1)).strftime('%Y-%m-%dT%H:%M:%S')
        uit.append({'Identity': f'audit-{i}', 'CreationDate': t, 'UserIds': u, 'Operations': op, 'RecordType': w, 'AuditData': json.dumps({'CreationTime': t, 'Operation': op, 'Workload': w, 'UserId': u, 'ClientIP': ip, 'ObjectId': obj, **x})})
    return uit


def _exo(cmdlet: str, p: dict):
    if cmdlet.startswith(('Clear-', 'Remove-MobileDevice')) and p.get('Confirm') is not False:
        raise ApiFout('A command that prompts the user failed because the host program does not support user interaction.')
    if cmdlet == 'Get-BlockedSenderAddress':
        return [dict(x) for x in ST['geblokkeerd']]
    if cmdlet == 'Remove-BlockedSenderAddress':
        voor = len(ST['geblokkeerd'])
        ST['geblokkeerd'] = [x for x in ST['geblokkeerd'] if x['SenderAddress'] != p['SenderAddress']]
        if len(ST['geblokkeerd']) == voor:
            raise ApiFout(f"The sender address {p['SenderAddress']} isn't blocked.", 404)
        return []
    if cmdlet.endswith('TenantAllowBlockListItems'):
        if p['ListType'] not in SOORT:
            raise ApiFout(f"Cannot bind parameter 'ListType'. {p['ListType']} is not valid.")
        if cmdlet.startswith('Get'):
            return [dict(x) for x in ST['tabl'] if x['ListType'] == p['ListType']]
        if cmdlet.startswith('New'):
            if bool(p.get('Allow')) == bool(p.get('Block')):
                raise ApiFout('You must specify either Allow or Block.')
            if p.get('Allow') and (p.get('NoExpiration') or not (p.get('ExpirationDate') or p.get('RemoveAfter'))):
                raise ApiFout("Allow entries can't be created without an expiration.")
            if p.get('Block') and p.get('RemoveAfter') or 'RemoveAfter' in p and p['RemoveAfter'] != 45:
                raise ApiFout('The RemoveAfter parameter is only valid with the value 45 and the Allow switch.')
            if p.get('NoExpiration') and p.get('ExpirationDate'):
                raise ApiFout('Parameter set cannot be resolved using the specified named parameters.')
            if any(x['Value'] == e and x['ListType'] == p['ListType'] for e in p['Entries'] for x in ST['tabl']):
                raise ApiFout('One or more entries already exist.')
            ST['tabl'] += [{'Identity': 'RgAA' + uuid.uuid4().hex[:8], 'Value': e, 'Action': 'Block' if p.get('Block') else 'Allow', 'ListType': p['ListType'], 'ExpirationDate': p.get('ExpirationDate'),
                            'Notes': p.get('Notes') or '', 'LastModifiedDateTime': _nu()} for e in p['Entries']]
            return []
        if bool(p.get('Ids')) == bool(p.get('Entries')):
            raise ApiFout('Parameter set cannot be resolved using the specified named parameters.')
        ids = {x['Identity'] for x in ST['tabl'] if x['ListType'] == p['ListType']}
        if not set(p.get('Ids') or []) <= ids:
            raise ApiFout("Entry not found.", 404)
        ST['tabl'] = [x for x in ST['tabl'] if x['Identity'] not in p['Ids']]
        return []
    if cmdlet == 'Get-MobileDeviceStatistics':
        if bool(p.get('Mailbox')) == bool(p.get('Identity')):
            raise ApiFout('Parameter set cannot be resolved using the specified named parameters.')
        return [dict(x) for x in ST['mobiel']]
    if cmdlet in ('Clear-MobileDevice', 'Remove-MobileDevice'):
        x = next((x for x in ST['mobiel'] if x['Identity'] == p['Identity']), None)
        if not x:
            raise ApiFout("The mobile device couldn't be found.", 404)
        if cmdlet.startswith('Remove'):
            ST['mobiel'].remove(x)
        else:
            x['DeviceWipeRequestTime'] = _nu()
            ST['acties'].append(('mobielwis', p.get('AccountOnly')))
        return []
    if cmdlet == 'Get-DistributionGroup':
        return [{'PrimarySmtpAddress': p.get('Identity'), **ST['dl']}]
    if cmdlet == 'Set-DistributionGroup':
        ST['dl'].update({k: v for k, v in p.items() if k in ST['dl']})
        return []
    if cmdlet == 'Get-Mailbox':
        return [{k: v for k, v in x.items() if k != 'cal'} for x in ST['ruimtes'] if p.get('RecipientTypeDetails') or x['PrimarySmtpAddress'] == p.get('Identity')]
    if cmdlet == 'New-Mailbox':
        if sum(bool(p.get(k)) for k in ('Room', 'Equipment', 'Shared')) != 1:
            raise ApiFout('Parameter set cannot be resolved using the specified named parameters.')
        if any(x['PrimarySmtpAddress'] == p['PrimarySmtpAddress'] for x in ST['ruimtes']):
            raise ApiFout(f"The proxy address \"SMTP:{p['PrimarySmtpAddress']}\" is already being used.")
        if not p.get('Shared'):
            ST['ruimtes'].append({'PrimarySmtpAddress': p['PrimarySmtpAddress'], 'DisplayName': p['DisplayName'], 'RecipientTypeDetails': 'RoomMailbox' if p.get('Room') else 'EquipmentMailbox', 'ResourceCapacity': None,
                                  'cal': {'AutomateProcessing': 'AutoUpdate', 'AllowConflicts': False, 'BookingWindowInDays': 180}})
        return []
    if cmdlet == 'Search-UnifiedAuditLog':
        return _audit(p)
    if cmdlet == 'Get-AdminAuditLogConfig':
        return [{'UnifiedAuditLogIngestionEnabled': ST['auditAan']}]
    x = next((x for x in ST['ruimtes'] if x['PrimarySmtpAddress'] == p['Identity']), None)
    if not x:
        if cmdlet == 'Set-Mailbox':
            return []
        raise ApiFout(f"The operation couldn't be performed because object '{p['Identity']}' couldn't be found.", 404)
    if cmdlet == 'Set-Mailbox':
        x.update({k: v for k, v in p.items() if k == 'ResourceCapacity'})
        return []
    if cmdlet == 'Set-CalendarProcessing':
        if p.get('AutomateProcessing') not in (None, 'None', 'AutoUpdate', 'AutoAccept'):
            raise ApiFout('Cannot bind parameter AutomateProcessing.')
        x['cal'].update({k: v for k, v in p.items() if k in x['cal']})
        return []
    return [dict(x['cal'])]


_run = M.NepExchange.run


def run(self, cmdlet, **p):
    p = {k: v for k, v in p.items() if v is not None}
    if cmdlet.endswith('-InboxRule'):
        return MA._NepAgendaExo().run(cmdlet, **p)
    if cmdlet in CMD:
        mag, moet = CMD[cmdlet]
        self._keur(cmdlet, p, mag)
        if moet - set(p):
            raise ApiFout(f'Cannot process command because of one or more missing mandatory parameters: {sorted(moet - set(p))[0]}.')
        return _exo(cmdlet, p)
    return _run(self, cmdlet, **p)


M.NepExchange.run = run


# ---------- Graph ----------
def _dev(i: str) -> dict:
    from .mock import DEVS
    d = next((d for d in DEVS if d['id'] == i), None)
    if not d:
        raise ApiFout(f"Resource '{i}' does not exist.", 404)
    return {'id': i, 'deviceName': d['name'], 'operatingSystem': d['os']}


def _aanmeldingen(uid: str) -> list[dict]:
    rij = [(2, 0, 'Office 365 Exchange Online', 'Utrecht', 'NL', 'success', 'none'), (5, 50126, 'Azure Portal', 'Lagos', 'NG', 'notApplied', 'high'), (6, 53003, 'Office 365 SharePoint Online', 'Lagos', 'NG', 'failure', 'high'),
           (20, 50074, 'Microsoft Teams', 'Utrecht', 'NL', 'success', 'none'), (29, 99999, 'Onbekende app', 'Utrecht', 'NL', 'notApplied', 'hidden')]
    return [{'id': f's{i}', 'userId': uid, 'createdDateTime': _nu(hours=h), 'appDisplayName': a, 'clientAppUsed': 'Browser', 'ipAddress': '203.0.113.8', 'location': {'city': s, 'countryOrRegion': l}, 'conditionalAccessStatus': ca,
             'deviceDetail': {'operatingSystem': 'Windows10', 'browser': 'Edge 141', 'displayName': ''}, 'riskLevelDuringSignIn': ri, 'status': {'errorCode': c, 'failureReason': 'Reden van Microsoft' if c else 'Other.'}}
            for i, (h, c, a, s, l, ca, ri) in enumerate(rij)]


_get, _all, _post, _delete = M.NepGraph.get, M.NepGraph.all, M.NepGraph.post, M.NepGraph.delete


def get(self, pad):
    d = re.sub(r'^https://graph\.microsoft\.com/beta/', '', pad).split('?')[0].strip('/').split('/')
    if d == ['auditLogs', 'signIns']:
        m = re.search(r"userId%20eq%20'([^']+)'%20and%20createdDateTime%20ge%20\d{4}-\d\d-\d\dT\d\d%3A\d\d%3A\d\dZ", pad)
        if not m:
            raise ApiFout('Invalid filter clause.', 400)
        return {'value': _aanmeldingen(m[1])}
    if d[0] == 'users' and d[2:] == ['manager']:
        self._u(d[1])
        if d[1] not in ST['manager']:
            raise ApiFout("Resource 'manager' does not exist or one of its queried reference-property objects are not present.", 404)
        u = self._u(ST['manager'][d[1]])
        return {'id': u['id'], 'displayName': u['name'], 'userPrincipalName': u['upn']}
    if d[:2] == ['deviceManagement', 'managedDevices'] and len(d) == 3:
        return _dev(d[2])
    if d[:2] == ['deviceManagement', 'managedDevices'] and d[3:] == ['getFileVaultKey']:
        if _dev(d[2])['operatingSystem'] != 'macOS':
            raise ApiFout('FileVault key not found.', 404)
        return {'value': 'ABCD-EFGH-IJKL-MNOP-QRST-UVWX'}
    return _get(self, pad)


def all_(self, pad):
    d = pad.split('?')[0].strip('/').split('/')
    if d == ['directory', 'deletedItems', 'microsoft.graph.user']:
        return [dict(x) for x in ST['weg']]
    if d[0] == 'groups' and d[2:] == ['owners']:
        return [{'id': u['id'], 'displayName': u['name'], 'userPrincipalName': u['upn']} for u in (self._u(i) for i in ST['eigenaren'].setdefault(d[1], ['u0']))]
    return _all(self, pad)


def _velden(body, mag):
    fout = set(body or {}) - mag
    if fout:
        raise ApiFout(f"The property '{sorted(fout)[0]}' does not exist on type. Make sure to only use property names that are defined by the type.", 400)


WIS = {'keepEnrollmentData', 'keepUserData', 'macOsUnlockCode', 'obliterationBehavior', 'persistEsimDataPlan'}
DEVACTIE = {'wipe': WIS, 'retire': set(), 'remoteLock': set(), 'resetPasscode': set(), 'windowsDefenderScan': {'quickScan'}, 'syncDevice': set()}


def post(self, pad, body=None):
    d = pad.strip('/').split('/')
    if d[:2] == ['directory', 'deletedItems'] and d[3:] == ['restore']:
        _velden(body, {'autoReconcileProxyConflict', 'newUserPrincipalName'})
        x = next((x for x in ST['weg'] if x['id'] == d[2]), None)
        if not x:
            raise ApiFout(f"Resource '{d[2]}' does not exist.", 404)
        if x['displayName'] == 'Oud Stagiair' and not (body or {}).get('autoReconcileProxyConflict'):
            raise ApiFout('Another object with the same value for property proxyAddresses already exists.', 409)
        ST['weg'].remove(x)
        return {'id': x['id'], 'userPrincipalName': (body or {}).get('newUserPrincipalName') or x['userPrincipalName'][32:]}
    if d == ['invitations']:
        _velden(body, {'invitedUserEmailAddress', 'invitedUserDisplayName', 'inviteRedirectUrl', 'sendInvitationMessage', 'invitedUserMessageInfo', 'invitedUserType', 'resetRedemption'})
        if not body.get('invitedUserEmailAddress') or not body.get('inviteRedirectUrl'):
            raise ApiFout('Invalid request: inviteRedirectUrl is required.', 400)
        return {'id': 'inv1', 'inviteRedeemUrl': 'https://login.microsoftonline.com/redeem?voorbeeld', 'invitedUser': {'id': str(uuid.uuid4())}}
    if d[0] == 'users' and d[2:] == ['authentication', 'temporaryAccessPassMethods']:
        _velden(body, {'lifetimeInMinutes', 'isUsableOnce', 'startDateTime'})
        self._u(d[1])
        if d[1] in ST['tap']:
            raise ApiFout('A Temporary Access Pass already exists for this user.', 400)
        if body['lifetimeInMinutes'] > 480:
            raise ApiFout('The lifetime is not allowed by the Temporary Access Pass policy.', 400)
        ST['tap'].add(d[1])
        return {'id': 'tap1', 'temporaryAccessPass': 'Voorbeeld-1234', 'lifetimeInMinutes': body['lifetimeInMinutes'], 'isUsableOnce': body.get('isUsableOnce')}
    if d[0] == 'groups' and d[2:] == ['owners', '$ref']:
        _velden(body, {'@odata.id'})
        uid = body['@odata.id'].rsplit('/', 1)[1]
        self._u(uid)
        l = ST['eigenaren'].setdefault(d[1], ['u0'])
        if uid in l:
            raise ApiFout("One or more added object references already exist for the following modified properties: 'owners'.", 400)
        l.append(uid)
        return {}
    if d[:2] == ['deviceManagement', 'managedDevices'] and len(d) == 4 and d[3] in DEVACTIE:
        _velden(body, DEVACTIE[d[3]])
        ST['acties'].append((d[3], _dev(d[2])['deviceName'], body))
        return {}
    if d[:2] == ['beta', 'deviceManagement'] or 'graph.microsoft.com/beta/deviceManagement/' in pad:
        soort = pad.rstrip('/').rsplit('/', 1)[1]
        eis = {'groupPolicyConfigurations': {'displayName', 'description', 'roleScopeTagIds'}, 'configurationPolicies': {'name', 'description', 'platforms', 'technologies', 'roleScopeTagIds', 'settings', 'templateReference'}}.get(soort)
        if eis:
            _velden(body, eis)
            return {'id': str(uuid.uuid4()), **body}
    return _post(self, pad, body)


def delete(self, pad):
    d = pad.strip('/').split('/')
    if d[0] == 'groups' and d[2:3] == ['owners'] and d[4:] == ['$ref']:
        ST['eigenaren'].setdefault(d[1], ['u0']).remove(d[3])
        return {}
    if d[0] == 'users' and d[2:] == ['manager', '$ref']:
        ST['manager'].pop(d[1], None)
        return {}
    return _delete(self, pad)


def req(self, methode, pad, body=None, headers=None):
    d = pad.strip('/').split('/')
    if methode == 'PUT' and d[0] == 'users' and d[2:] == ['manager', '$ref']:
        _velden(body, {'@odata.id'})
        self._u(d[1])
        ST['manager'][d[1]] = self._u(body['@odata.id'].rsplit('/', 1)[1])['id']
        return {}
    raise ApiFout(f"(testmodus) Resource not found for the segment '{pad}'.", 404)


M.NepGraph.get, M.NepGraph.all, M.NepGraph.post, M.NepGraph.delete = get, all_, post, delete
if not hasattr(M.NepGraph, 'req'):
    M.NepGraph.req = req
