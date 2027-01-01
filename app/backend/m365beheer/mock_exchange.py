"""Testmodus: strenge nagebootste Exchange en SharePoint (v2.170). De echte code van h_exchange, h_bedreiging, h_sharepoint en de bulkacties
draait hierop. Streng zoals Microsoft: een cmdlet of parameter die niet bestaat, een ongeldige keuze of een ontbrekend verplicht veld geeft een fout."""
from __future__ import annotations

import json
import threading
import time
import uuid

from .clients import NULL, ApiFout

_DOM = 'korenaar.test'
_ID = {'Identity'}
_RM = {'Identity', 'Confirm', 'Force'}
_SPAM = {'BulkThreshold', 'MarkAsSpamBulkMail', 'QuarantineRetentionPeriod', 'InlineSafetyTipsEnabled', 'SpamZapEnabled', 'PhishZapEnabled',
         'IncreaseScoreWithImageLinks', 'IncreaseScoreWithNumericIps', 'IncreaseScoreWithRedirectToOtherPort', 'IncreaseScoreWithBizOrInfoUrls',
         'MarkAsSpamEmptyMessages', 'MarkAsSpamJavaScriptInHtml', 'MarkAsSpamFramesInHtml', 'MarkAsSpamObjectTagsInHtml', 'MarkAsSpamEmbedTagsInHtml',
         'MarkAsSpamFormTagsInHtml', 'MarkAsSpamWebBugsInHtml', 'MarkAsSpamSensitiveWordList', 'MarkAsSpamSpfRecordHardFail', 'MarkAsSpamFromAddressAuthFail',
         'MarkAsSpamNdrBackscatter', 'EnableLanguageBlockList', 'LanguageBlockList', 'EnableRegionBlockList', 'RegionBlockList', 'SpamAction',
         'HighConfidenceSpamAction', 'PhishSpamAction', 'HighConfidencePhishAction', 'BulkSpamAction', 'AddXHeaderValue', 'ModifySubjectValue',
         'AllowedSenders', 'AllowedSenderDomains', 'BlockedSenders', 'BlockedSenderDomains', 'AdminDisplayName', 'IntraOrgFilterState', 'RedirectToRecipients'}
_PHISH = {'PhishThresholdLevel', 'EnableSpoofIntelligence', 'HonorDmarcPolicy', 'EnableUnauthenticatedSender', 'EnableViaTag', 'EnableFirstContactSafetyTips',
          'EnableMailboxIntelligence', 'EnableMailboxIntelligenceProtection', 'EnableTargetedUserProtection', 'TargetedUsersToProtect',
          'EnableOrganizationDomainsProtection', 'EnableTargetedDomainsProtection', 'TargetedDomainsToProtect', 'ExcludedDomains', 'ExcludedSenders',
          'EnableSimilarUsersSafetyTips', 'EnableSimilarDomainsSafetyTips', 'EnableUnusualCharactersSafetyTips', 'AuthenticationFailAction',
          'DmarcQuarantineAction', 'DmarcRejectAction', 'MailboxIntelligenceProtectionAction', 'TargetedUserProtectionAction',
          'TargetedDomainProtectionAction', 'AdminDisplayName', 'Enabled'}
_REGEL = {'Name', 'Priority', 'RecipientDomainIs', 'SentTo', 'SentToMemberOf', 'Comments', 'ExceptIfRecipientDomainIs', 'ExceptIfSentTo', 'ExceptIfSentToMemberOf'}
_TR = {'Name', 'Enabled', 'Mode', 'Priority', 'Comments', 'From', 'SentTo', 'SubjectContainsWords', 'SubjectOrBodyContainsWords', 'SenderDomainIs',
       'RecipientDomainIs', 'FromScope', 'SentToScope', 'AttachmentExtensionMatchesWords', 'RedirectMessageTo', 'BlindCopyTo', 'AddToRecipients',
       'PrependSubject', 'SetSCL', 'RejectMessageReasonText', 'ModerateMessageByUser', 'SetHeaderName', 'SetHeaderValue', 'ApplyHtmlDisclaimerText',
       'ApplyHtmlDisclaimerLocation', 'ApplyHtmlDisclaimerFallbackAction', 'DeleteMessage', 'StopRuleProcessing'}
_IN = {'Name', 'ConnectorType', 'Enabled', 'SenderDomains', 'Comment', 'RequireTls', 'SenderIPAddresses', 'RestrictDomainsToIPAddresses',
       'RestrictDomainsToCertificate', 'TlsSenderCertificateName'}
_UIT = {'Name', 'ConnectorType', 'Enabled', 'RecipientDomains', 'Comment', 'SmartHosts', 'UseMXRecord', 'TlsSettings', 'TlsDomain', 'IsTransportRuleScoped',
        'RouteAllMessagesViaOnPremises'}

# soort -> (parameters bij New, extra bij Set, kent Enable/Disable)
SOORTEN = {
    'HostedContentFilterPolicy': (_SPAM | {'Name'}, _ID | _SPAM | {'MakeDefault'}, False),
    'HostedContentFilterRule': (_REGEL | {'HostedContentFilterPolicy', 'Enabled'}, _ID | _REGEL | {'HostedContentFilterPolicy'}, True),
    'AntiPhishPolicy': (_PHISH | {'Name'}, _ID | _PHISH | {'MakeDefault'}, False),
    'AntiPhishRule': (_REGEL | {'AntiPhishPolicy', 'Enabled'}, _ID | _REGEL | {'AntiPhishPolicy'}, True),
    'TransportRule': (_TR, (_TR - {'Enabled'}) | _ID, True),
    'InboundConnector': (_IN, _IN | _ID, False),
    'OutboundConnector': (_UIT, _UIT | _ID, False),
    'DkimSigningConfig': ({'DomainName', 'Enabled', 'KeySize'}, _ID | {'Enabled'}, False),
}
GET_PARAMS = {'Get-TransportRule': {'Identity', 'ResultSize', 'State', 'Filter'}, 'Get-MessageTraceDetailV2': {'MessageTraceId', 'RecipientAddress', 'StartDate', 'EndDate'}}
KEUZES = {
    'SpamAction': {'MoveToJmf', 'AddXHeader', 'ModifySubject', 'Redirect', 'Delete', 'Quarantine', 'NoAction'},
    'HighConfidenceSpamAction': {'MoveToJmf', 'AddXHeader', 'ModifySubject', 'Redirect', 'Delete', 'Quarantine'},
    'PhishSpamAction': {'MoveToJmf', 'AddXHeader', 'ModifySubject', 'Redirect', 'Delete', 'Quarantine'},
    'HighConfidencePhishAction': {'Redirect', 'Quarantine'},
    'BulkSpamAction': {'MoveToJmf', 'AddXHeader', 'ModifySubject', 'Redirect', 'Delete', 'Quarantine', 'NoAction'},
    'AuthenticationFailAction': {'MoveToJmf', 'Quarantine'}, 'DmarcQuarantineAction': {'MoveToJmf', 'Quarantine'}, 'DmarcRejectAction': {'Reject', 'Quarantine'},
    'MailboxIntelligenceProtectionAction': {'NoAction', 'BccMessage', 'Delete', 'MoveToJmf', 'Quarantine', 'Redirect'},
    'TargetedUserProtectionAction': {'NoAction', 'BccMessage', 'Delete', 'MoveToJmf', 'Quarantine', 'Redirect'},
    'TargetedDomainProtectionAction': {'NoAction', 'BccMessage', 'Delete', 'MoveToJmf', 'Quarantine', 'Redirect'},
    'Mode': {'Enforce', 'Audit', 'AuditAndNotify'}, 'FromScope': {'InOrganization', 'NotInOrganization'},
    'SentToScope': {'InOrganization', 'NotInOrganization', 'ExternalPartner', 'ExternalNonPartner'},
    'ApplyHtmlDisclaimerLocation': {'Append', 'Prepend'}, 'ApplyHtmlDisclaimerFallbackAction': {'Wrap', 'Ignore', 'Reject'},
    'ConnectorType': {'Partner', 'OnPremises'}, 'TlsSettings': {'EncryptionOnly', 'CertificateValidation', 'DomainValidation'},
    'MarkAsSpamBulkMail': {'On', 'Off', 'Test'}, 'MarkAsSpamSpfRecordHardFail': {'On', 'Off', 'Test'}, 'MarkAsSpamEmptyMessages': {'On', 'Off', 'Test'},
}
GETAL = {'BulkThreshold': (1, 9), 'QuarantineRetentionPeriod': (1, 30), 'PhishThresholdLevel': (1, 4), 'SetSCL': (-1, 9)}
SELECTOR = {'KeySize': {1024, 2048}}


def _begin() -> dict:
    spam = {'BulkThreshold': 7, 'MarkAsSpamBulkMail': 'On', 'QuarantineRetentionPeriod': 15, 'SpamAction': 'MoveToJmf', 'HighConfidenceSpamAction': 'MoveToJmf',
            'PhishSpamAction': 'Quarantine', 'HighConfidencePhishAction': 'Quarantine', 'BulkSpamAction': 'MoveToJmf', 'SpamZapEnabled': True, 'PhishZapEnabled': True,
            'InlineSafetyTipsEnabled': True, 'AllowedSenders': [], 'AllowedSenderDomains': [], 'BlockedSenders': [], 'BlockedSenderDomains': [],
            'EnableLanguageBlockList': False, 'LanguageBlockList': [], 'EnableRegionBlockList': False, 'RegionBlockList': [], 'MarkAsSpamSpfRecordHardFail': 'Off'}
    phish = {'Enabled': True, 'PhishThresholdLevel': 1, 'EnableSpoofIntelligence': True, 'HonorDmarcPolicy': True, 'EnableUnauthenticatedSender': True, 'EnableViaTag': True,
             'EnableFirstContactSafetyTips': False, 'EnableMailboxIntelligence': True, 'EnableMailboxIntelligenceProtection': False, 'EnableTargetedUserProtection': False,
             'TargetedUsersToProtect': [], 'EnableOrganizationDomainsProtection': False, 'EnableTargetedDomainsProtection': False, 'TargetedDomainsToProtect': [],
             'ExcludedDomains': [], 'ExcludedSenders': [], 'AuthenticationFailAction': 'MoveToJmf', 'DmarcQuarantineAction': 'Quarantine', 'DmarcRejectAction': 'Reject',
             'MailboxIntelligenceProtectionAction': 'NoAction', 'TargetedUserProtectionAction': 'NoAction', 'TargetedDomainProtectionAction': 'NoAction'}
    u = lambda: str(uuid.uuid4())   # noqa: E731
    return {
        'HostedContentFilterPolicy': [{'Name': 'Default', 'IsDefault': True, **spam}, {'Name': 'Directie strenger', 'IsDefault': False, **spam, 'BulkThreshold': 5},
                                      {'Name': 'Strict Preset Security Policy1', 'IsDefault': False, **spam}],
        'HostedContentFilterRule': [{'Name': 'Directie strenger', 'State': 'Enabled', 'Priority': 0, 'HostedContentFilterPolicy': 'Directie strenger', 'SentTo': [f'directie@{_DOM}']}],
        'AntiPhishPolicy': [{'Name': 'Office365 AntiPhish Default', 'IsDefault': True, **phish}, {'Name': 'Imitatie directie', 'IsDefault': False, **phish, 'PhishThresholdLevel': 3}],
        'AntiPhishRule': [{'Name': 'Imitatie directie', 'State': 'Enabled', 'Priority': 0, 'AntiPhishPolicy': 'Imitatie directie', 'RecipientDomainIs': [_DOM]}],
        'TransportRule': [{'Name': 'Waarschuwing externe afzender', 'Guid': u(), 'State': 'Enabled', 'Mode': 'Enforce', 'Priority': 0, 'Comments': '',
                           'Description': 'Als de afzender buiten de organisatie zit: zet [EXTERN] voor het onderwerp.', 'WhenChanged': '2026-10-02T09:00:00Z'},
                          {'Name': 'Facturen naar administratie', 'Guid': u(), 'State': 'Disabled', 'Mode': 'Enforce', 'Priority': 1, 'Comments': 'tijdelijk',
                           'Description': 'Als het onderwerp "factuur" bevat: kopie naar administratie.', 'WhenChanged': '2026-11-12T09:00:00Z'}],
        'InboundConnector': [{'Name': 'Van INKY', 'Guid': u(), 'Enabled': True, 'ConnectorType': 'Partner', 'SenderDomains': ['*'], 'SenderIPAddresses': ['192.0.2.10'], 'RequireTls': True}],
        'OutboundConnector': [{'Name': 'Naar INKY', 'Guid': u(), 'Enabled': True, 'ConnectorType': 'Partner', 'RecipientDomains': ['*'], 'SmartHosts': ['mx.voorbeeld.nl'],
                               'TlsSettings': 'EncryptionOnly', 'UseMXRecord': False}],
        'DkimSigningConfig': [{'Domain': _DOM, 'Name': _DOM, 'Enabled': True, 'Status': 'Valid', 'Selector1KeySize': 2048, 'KeyCreationTime': '2026-02-01T09:00:00Z',
                               'Selector1CNAME': 'selector1-korenaar-nl._domainkey.korenaar.onmicrosoft.com', 'Selector2CNAME': 'selector2-korenaar-nl._domainkey.korenaar.onmicrosoft.com'}],
    }


class NepExchange:
    """Kleine Exchange in het geheugen: Get/New/Set/Remove/Enable/Disable op de soorten hierboven."""

    def __init__(self):
        self.d = _begin()
        self.slot = threading.Lock()

    def een(self, cmdlet, **p):
        r = self.run(cmdlet, **p)
        return r[0] if r else None

    def _zoek(self, soort, naam):
        for x in self.d[soort]:
            if str(naam).lower() in (str(x.get('Name')).lower(), str(x.get('Guid')).lower(), str(x.get('Domain')).lower()):
                return x
        raise ApiFout(f"The operation couldn't be performed because object '{naam}' couldn't be found.", 404)

    def _keur(self, cmdlet, p, mag):
        fout = set(p) - mag - {'ErrorAction', 'WarningAction'}
        if fout:
            raise ApiFout(f"A parameter cannot be found that matches parameter name '{sorted(fout)[0]}'. ({cmdlet})")
        for k, v in p.items():
            if k in KEUZES and v is not NULL and str(v) not in KEUZES[k]:
                raise ApiFout(f"Cannot process argument transformation on parameter '{k}'. Unable to match the identifier name {v} to a valid enumerator name.")
            if k in GETAL and not (isinstance(v, int) or str(v).lstrip('-').isdigit()) or k in GETAL and not GETAL[k][0] <= int(v) <= GETAL[k][1]:
                raise ApiFout(f"The value of property '{k}' is out of range ({GETAL[k][0]}-{GETAL[k][1]}).")
            if k == 'KeySize' and v not in SELECTOR['KeySize']:
                raise ApiFout('KeySize must be 1024 or 2048.')

    def run(self, cmdlet, **p):
        time.sleep(0.15)
        p = {k: v for k, v in p.items() if v is not None}
        werk, _, soort = cmdlet.partition('-')
        if cmdlet == 'Get-AcceptedDomain':
            return [{'DomainName': _DOM, 'Default': True}, {'DomainName': 'korenaar-winkel.nl', 'Default': False}, {'DomainName': 'korenaar.onmicrosoft.com', 'Default': False}]
        if cmdlet in ('Remove-Mailbox', 'Remove-DistributionGroup'):
            self._keur(cmdlet, p, _RM | ({'BypassSecurityGroupManagerCheck'} if cmdlet == 'Remove-DistributionGroup' else {'PermanentlyDelete'}))
            if p.get('Confirm') is not False:
                raise ApiFout('A command that prompts the user failed because the host program does not support user interaction.')
            return []
        if cmdlet == 'Get-MessageTraceDetailV2':
            self._keur(cmdlet, p, GET_PARAMS[cmdlet])
            return [{'Date': '2026-12-30T10:00:00Z', 'Event': 'Receive', 'Action': '', 'Detail': 'Message received by: VI1PR01', 'Data': '<root/>'},
                    {'Date': '2026-12-30T10:00:02Z', 'Event': 'Deliver', 'Action': '', 'Detail': 'The message was successfully delivered.', 'Data': ''}]
        if soort not in SOORTEN or werk not in ('Get', 'New', 'Set', 'Remove', 'Enable', 'Disable', 'Rotate'):
            raise ApiFout(f"The term '{cmdlet}' is not recognized as the name of a cmdlet, function, script file, or operable program.")
        nieuw, zet, schakel = SOORTEN[soort]
        with self.slot:
            lijst = self.d[soort]
            if werk == 'Get':
                self._keur(cmdlet, p, GET_PARAMS.get(cmdlet, _ID))
                return [dict(self._zoek(soort, p['Identity']))] if p.get('Identity') else [dict(x) for x in lijst]
            if werk == 'New':
                self._keur(cmdlet, p, nieuw)
                self._nieuw(soort, p, lijst)
                return [dict(lijst[-1])]
            if werk == 'Rotate':
                if soort != 'DkimSigningConfig':
                    raise ApiFout(f"The term '{cmdlet}' is not recognized.")
                self._keur(cmdlet, p, {'Identity', 'KeySize'})
                self._zoek(soort, p['Identity'])['RotateOnDate'] = '2027-01-05T09:00:00Z'
                return []
            if not p.get('Identity'):
                raise ApiFout('Cannot process command because of one or more missing mandatory parameters: Identity.')
            x = self._zoek(soort, p['Identity'])
            if werk in ('Enable', 'Disable'):
                if not schakel:
                    raise ApiFout(f"The term '{cmdlet}' is not recognized as the name of a cmdlet.")
                self._keur(cmdlet, p, {'Identity', 'Confirm', 'Mode'} if soort == 'TransportRule' else {'Identity', 'Confirm'})
                x['State'] = 'Enabled' if werk == 'Enable' else 'Disabled'
                return []
            if werk == 'Remove':
                self._keur(cmdlet, p, _RM)
                if soort == 'DkimSigningConfig':
                    raise ApiFout(f"The term '{cmdlet}' is not recognized.")
                if p.get('Confirm') is not False:   # zonder dit wacht Exchange op een bevestiging die via de API nooit komt
                    raise ApiFout('A command that prompts the user failed because the host program or the command type does not support user interaction.')
                if x.get('IsDefault'):
                    raise ApiFout("You can't remove the default policy.")
                if soort.endswith('Policy') and any(r.get(soort) == x['Name'] for r in self.d[soort.replace('Policy', 'Rule')]):
                    raise ApiFout("The policy can't be deleted because it's associated with a rule.")
                lijst.remove(x)
                return []
            self._keur(cmdlet, p, zet)
            if soort == 'DkimSigningConfig' and p.get('Enabled') and x.get('Status') == 'CnameMissing':
                raise ApiFout(f"CNAME record does not exist for this config. Please publish the following two CNAME records first. Domain Name : {x['Domain']}")
            if soort.endswith('Rule') and 'Priority' in p and not 0 <= int(p['Priority']) < len(lijst):
                raise ApiFout(f"The priority value is out of range. Use a value between 0 and {len(lijst) - 1}.")
            x.update({k: ([] if v is NULL else v) for k, v in p.items() if k != 'Identity'})
            return []

    def _nieuw(self, soort, p, lijst):
        naam = p.get('Name') or p.get('DomainName')
        if not naam:
            raise ApiFout('Cannot process command because of one or more missing mandatory parameters: Name.')
        if any(str(x.get('Name')).lower() == str(naam).lower() for x in lijst):
            raise ApiFout(f"The name '{naam}' is already being used. Please try another name.")
        x = {'Name': naam, 'Guid': str(uuid.uuid4()), **p}
        if soort.endswith('Policy'):
            basis = {k: v for k, v in self.d[soort][0].items() if k not in ('Name', 'IsDefault')}
            x = {**basis, **x, 'IsDefault': False}
        if soort in ('HostedContentFilterRule', 'AntiPhishRule'):
            pol = soort.replace('Rule', 'Policy')
            if p.get(pol) not in [y['Name'] for y in self.d[pol]]:
                raise ApiFout(f'The {pol} could not be found.')
            if not any(p.get(k) for k in ('RecipientDomainIs', 'SentTo', 'SentToMemberOf')):
                raise ApiFout('You need to specify at least one condition.')
        if soort.endswith('Rule'):
            if 'Priority' in p and not 0 <= int(p['Priority']) <= len(lijst):
                raise ApiFout(f'The priority value is out of range. Use a value between 0 and {len(lijst)}.')
            x.update(State='Enabled' if p.get('Enabled', True) else 'Disabled', Priority=p.get('Priority', len(lijst)))
        if soort == 'TransportRule':
            if bool(p.get('SetHeaderName')) != bool(p.get('SetHeaderValue')):
                raise ApiFout('SetHeaderName and SetHeaderValue must be used together.')
            x.update(Description='Nieuwe regel', WhenChanged=time.strftime('%Y-%m-%dT%H:%M:%SZ'))
        if soort == 'OutboundConnector':
            if not (p.get('RecipientDomains') or p.get('IsTransportRuleScoped')):
                raise ApiFout('You must specify at least one recipient domain for the outbound connector, or set IsTransportRuleScoped.')
            if p.get('TlsSettings') == 'DomainValidation' and not p.get('TlsDomain'):
                raise ApiFout('TlsDomain must be specified when TlsSettings is DomainValidation.')
            if p.get('ConnectorType') == 'OnPremises' and not p.get('SmartHosts'):
                raise ApiFout('OnPremises connectors require smart hosts.')
        if soort == 'InboundConnector' and p.get('ConnectorType') == 'OnPremises' and not (p.get('SenderIPAddresses') or p.get('TlsSenderCertificateName')):
            raise ApiFout('SenderIPAddresses or TlsSenderCertificateName must be specified for an OnPremises connector.')
        if soort == 'DkimSigningConfig':
            basis = str(naam).replace('.', '-')
            x.update(Domain=naam, Status='CnameMissing', Selector1KeySize=p.get('KeySize'), Selector1CNAME=f'selector1-{basis}._domainkey.korenaar.onmicrosoft.com',
                     Selector2CNAME=f'selector2-{basis}._domainkey.korenaar.onmicrosoft.com')
        lijst.append(x)


EXO = NepExchange()

# ---------- SharePoint: sites en extern delen ----------
SITES = [{'Url': f'https://korenaar.sharepoint.com/sites/{n.lower()}', 'Title': n, 'Template': 'GROUP#0', 'StorageUsage': mb, 'StorageMaximumLevel': 1048576, 'SharingCapability': s,
          'LastContentModifiedDate': '2026-12-20T09:00:00', 'Owner': '', 'OwnerEmail': '', 'GroupId': f'1111111{i}-0000-4000-8000-000000000000', 'Status': 'Active'}
         for i, (n, mb, s) in enumerate((('Directie', 2048, 0), ('Administratie', 9216, 1), ('Winkels', 512, 2)))]
TENANT = {'SharingCapability': 2, 'StorageQuota': 1572864, 'StorageQuotaAllocated': 0}


class _Antwoord:
    def __init__(self, j):
        self.j = j
        self.text = json.dumps(j)
        self.status_code = 200

    def json(self):
        return self.j


def sp(c, methode, pad, json=None, data=None, ctype=None, **_):
    """Vervangt h_sharepoint._sp: dezelfde adressen, alleen voor de nagebootste klant."""
    import re
    time.sleep(0.2)
    if 'GetSitePropertiesFromSharePointByFilters' in pad:
        return _Antwoord({'value': [dict(x) for x in SITES]})
    if pad.startswith('/_api/SPO.Tenant?'):
        return _Antwoord(dict(TENANT))
    if 'ProcessQuery' in pad:
        x = (data or b'').decode('utf-8') if isinstance(data, bytes) else str(data or '')
        url = re.search(r'https://korenaar\.sharepoint\.com[^<"]*', x)
        site = next((s for s in SITES if url and s['Url'] == url[0]), None)
        zet = {m[1]: m[2] for m in re.finditer(r'<SetProperty[^>]*Name="(\w+)"[^>]*>\s*<Parameter Type="\w+">([^<]*)</Parameter>', x)}
        doel = site if site is not None else TENANT
        for k, v in zet.items():
            if site is not None and k == 'SharingCapability' and int(v) > TENANT['SharingCapability'] and int(v) != 3:
                return _Antwoord([{'ErrorInfo': {'ErrorMessage': 'The sharing capability cannot be more permissive than the tenant setting.', 'ErrorTypeName': 'x'}}])
            doel[k] = int(v) if v.lstrip('-').isdigit() else v == 'true'
        return _Antwoord([{'SchemaVersion': '15.0.0.0', 'ErrorInfo': None}, 5, {'_ObjectIdentity_': 'nep|Tenant', **doel}])
    raise ApiFout(f'(testmodus) SharePoint: onbekend adres {pad}')


# ---------- De klant zelf: gebruikers, groepen en apparaten op een kleine, strenge Graph ----------
class NepGraph:
    """Alleen wat de bulkacties, het voorbeeld voor een nieuwe gebruiker, BitLocker en Autopilot-import nodig hebben. Onbekend adres = fout."""

    def __init__(self, tid):
        self.tid, self.import_ = tid, {}

    def _u(self, uid):
        from .context import API
        for u in API['users'](None, {})['users']:
            if u['id'] == uid:
                return u
        raise ApiFout(f"Resource '{uid}' does not exist or one of its queried reference-property objects are not present.", 404)

    def get(self, pad):
        time.sleep(0.1)
        kaal = pad.split('?')[0].strip('/')
        d = kaal.split('/')
        if d[0] == 'users' and len(d) == 2:
            u = self._u(d[1])
            return {'id': u['id'], 'displayName': u['name'], 'userPrincipalName': u['upn'], 'jobTitle': u.get('title') or 'Medewerker', 'department': u.get('dept') or 'Kantoor',
                    'officeLocation': 'Utrecht', 'companyName': '', 'usageLocation': 'NL', 'assignedLicenses': [{'skuId': x} for x in u.get('lic') or []],
                    'licenseAssignmentStates': [{'skuId': x, 'assignedByGroup': None, 'state': 'Active'} for x in u.get('lic') or []], 'accountEnabled': True}
        if kaal == 'deviceManagement/managedDevices':
            return {'value': [{'id': 'md1', 'deviceName': 'LT-KANTOOR-01', 'userDisplayName': 'Anna de Vries'}]}
        if kaal == 'devices':
            return {'value': [{'id': 'e1', 'displayName': 'LT-KANTOOR-01'}]}
        if d[:2] == ['informationProtection', 'bitlocker']:
            return {'id': d[-1], 'key': '000000-111111-222222-333333-444444-555555-666666-777777'}
        if d[:2] == ['deviceManagement', 'importedWindowsAutopilotDeviceIdentities'] and len(d) == 3:
            return {'id': d[2], 'state': {'deviceImportStatus': 'complete'}, 'serialNumber': self.import_.get(d[2], '')}
        raise ApiFout(f"(testmodus) Resource not found for the segment '{kaal}'.", 404)

    def all(self, pad):
        time.sleep(0.1)
        kaal = pad.split('?')[0].strip('/')
        if kaal.endswith('/memberOf'):
            return [{'id': 'gr1'}, {'id': 'gr2'}, {'id': 'gr4'}]
        if kaal == 'informationProtection/bitlocker/recoveryKeys':
            return [{'id': 'a1b2c3d4-0000-4000-8000-00000000000%d' % i, 'createdDateTime': '2026-05-01T09:00:00Z', 'deviceId': f'dev{i}', 'volumeType': 'operatingSystemVolume'} for i in (1, 2)]
        if kaal == 'deviceManagement/importedWindowsAutopilotDeviceIdentities':
            return [{'id': i, 'serialNumber': n, 'state': {'deviceImportStatus': 'complete'}} for i, n in self.import_.items()]
        r = self.get(pad)
        return r.get('value') or []

    def post(self, pad, body=None):
        time.sleep(0.2)
        d = pad.strip('/').split('/')
        if d[0] == 'users' and d[2:] == ['assignLicense']:
            self._u(d[1])
            if set(body) != {'addLicenses', 'removeLicenses'}:   # Microsoft eist beide velden, ook leeg
                raise ApiFout("One or more parameters of the function import 'assignLicense' are missing from the request payload.")
            return {}
        if pad.strip('/') == 'deviceManagement/importedWindowsAutopilotDeviceIdentities':
            if not body.get('hardwareIdentifier'):
                raise ApiFout('Invalid hardwareIdentifier.')
            i = str(uuid.uuid4())
            self.import_[i] = body.get('serialNumber')
            return {'id': i}
        if d[-1] in ('revokeSignInSessions', 'syncDevicesRequest'):
            return {'value': True}
        raise ApiFout(f"(testmodus) Resource not found for the segment '{pad}'.", 404)

    def patch(self, pad, body):
        d = pad.strip('/').split('/')
        if d[0] == 'users':
            self._u(d[1])
            return {}
        raise ApiFout(f"(testmodus) Resource not found for the segment '{pad}'.", 404)

    def delete(self, pad):
        d = pad.strip('/').split('/')
        if d[0] == 'users':
            self._u(d[1])
        elif d[0] not in ('groups', 'deviceManagement'):
            raise ApiFout(f"(testmodus) Resource not found for the segment '{pad}'.", 404)
        return {}


class NepKlant:
    """Zelfde buitenkant als context.Tenant, zodat Ctx.g, Ctx.x en Ctx.exo_ok ook in de testmodus de echte code laten draaien."""

    def __init__(self, tid, naam):
        self.id, self.naam, self.exo, self.exo_fout, self.graph = tid, naam, EXO, '', NepGraph(tid)
        self.domeinen = [{'id': _DOM, 'def': True}, {'id': 'korenaar.onmicrosoft.com', 'def': False}]
        self.standaard_domein, self.agenda_cache, self._c = _DOM, {}, {}
        self.rechten_status, self.gekoppeld, self.stil = 'compleet', False, False

    def cache(self, sleutel, fn, ttl=300, vers=False):
        from .context import API
        vast = {'users': ('users', 'users'), 'skus': ('skus', 'skus'), 'groepen': ('groups.list', 'groups'), 'gedeeld': ('shared.list', 'shared')}.get(sleutel)
        if vast:
            return API[vast[0]](None, {})[vast[1]]
        if sleutel == 'gedeeldrechten':
            return {}
        if vers or sleutel not in self._c:
            self._c[sleutel] = fn()
        return self._c[sleutel]

    def weg(self, *sleutels):
        for k in sleutels:
            self._c.pop(k, None)

    def markeer(self, sleutel):
        pass

    def wacht_op_exo(self, *_):
        pass

    def exo_herstellen(self, wacht=False):
        pass

    def exo_status(self):
        return True

    def rechten_nu(self, *_):
        return ''

    def rechten_starten(self):
        pass

    def sp_admin(self):
        return 'https://korenaar-admin.sharepoint.com'

    def sp_token(self):
        return 'testtoken'
