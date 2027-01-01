"""Extra soorten policies en apps (v2.163): wat Inforcer 'Deploy' kan overzetten tussen klanten, en daarmee ook vastleggen in een eigen
baseline, de nachtelijke back-up en terugzetten (h_baselinebeleid stuurt elke soort uit SOORT hierheen door).

Intune (Graph beta): apps (mobileApps; alleen soorten zonder eigen installatiebestand), app-beveiliging (MAM, iOS/Android/Windows),
app-configuratie (MAM en beheerde apparaten), scripts (Windows PowerShell en macOS shell), herstelscripts (remediations), Windows-updates
(functie, kwaliteit, stuurprogramma's), inschrijving (ESP, Windows Hello, beperkingen, limieten; standaardinstellingen worden bijgewerkt),
Autopilot-profielen, toewijzingsfilters en de oude eindpuntbeveiligingssjablonen (intents).
Entra ID: eigen authenticatiesterktes, authenticatiemethoden (per methode) en gebruikers- en gastinstellingen (authorizationPolicy).
Defender en Exchange (Exchange REST, zelfde route als de EXO-module): Safe Links, Safe Attachments, anti-phishing, anti-spam inkomend en
uitgaand, anti-malware (beleid + regel; de standaardpolicy wordt bijgewerkt, voorinstellingen van Microsoft niet) en transportregels.
Purview (Security & Compliance, h_labelsm365._ipps): gevoeligheidslabels (via label_maken), labelbeleid, DLP- en retentiebeleid met regels.

Neutraal maken: groepen, filters en apps op naam ('grp:', 'flt:', app-namen), adressen en domeinen van de bronklant gaan eruit (met een
melding), 'eigen domeinen' in Defender-regels wordt bij de doelklant zijn eigen domeinen. Cmdlets: een parameter die de doelklant weigert
('parameter cannot be found', 'cannot bind' e.d.) wordt weggelaten en gemeld (`_ps_doe`), zodat een kleine afwijking het niet blokkeert.
NIET getest met een echte klant: vooral de PowerShell-route (welke velden New-/Set- accepteren), DLP-regels met gevoelige informatie,
labelbeleid met geavanceerde instellingen, mobileAppConfigurations, intents (createInstance) en $expand=assignments per verzameling.
"""
from __future__ import annotations

import copy
import logging
import re
import threading
import time

from . import h_baselinebeleid as BB
from .clients import ApiFout

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
DM = BETA + '/deviceManagement'
DAM = BETA + '/deviceAppManagement'
G = '#microsoft.graph.'
NUL = '00000000-0000-0000-0000-000000000000'

# Groepen in het scherm (volgorde), en voor de bestaande soorten van h_baselinebeleid
GROEPEN = ['Entra ID', 'Intune: instellingen', 'Intune: apps', 'Intune: scripts', 'Intune: inschrijving en updates', 'Defender en Exchange', 'Purview']
GROEP = {'ca': 'Entra ID', 'loc': 'Entra ID', 'sc': 'Intune: instellingen', 'cp': 'Intune: instellingen', 'dc': 'Intune: instellingen', 'gp': 'Intune: instellingen'}
VOLGORDE = {'flt': 1, 'loc': 2, 'str': 3, 'app': 5, 'plab': 6, 'plbp': 7, 'ca': 90}   # wat andere policies nodig hebben eerst


class Soort:
    """Basis: één soort policy. `lijst` geeft objecten met 'id'; `neutraal` vult item (body, assign, ...); `zet` geeft een korte tekst."""
    key = titel = product = kort = groep = ''
    lic: list = []
    assign = False

    def naam(self, x: dict) -> str:
        return str(x.get('displayName') or x.get('name') or x.get('Name') or '')

    def sub(self, x: dict) -> str:
        return ''

    def lijst(self, c) -> list[dict]:
        raise NotImplementedError

    def vol(self, c, x: dict) -> dict:
        return x

    def noot(self, x: dict) -> tuple[str, bool]:
        """(uitleg in de lijst, kan niet worden overgezet)."""
        return '', False

    def info(self, x: dict) -> str:
        return ''

    def zoek(self, lijst: list[dict], item: dict) -> dict | None:
        return next((x for x in lijst if self.naam(x) == item['name'] and self.sub(x) == item.get('sub', '')), None)

    def neutraal(self, c, x: dict, ids: bool, nm, w: list, item: dict) -> None:
        raise NotImplementedError

    def kern(self, item: dict):
        b = item.get('body') or {}
        return BB._sorteer({k: v for k, v in b.items() if k not in ('displayName', 'name', 'Name', 'description', 'Comment')})

    def zet(self, c, item: dict, keus: dict, nm, bestaand: dict | None) -> str:
        raise NotImplementedError


# ------------------------------------------------------------------------------------------------ Graph-verzamelingen (Intune)
class GraphCol(Soort):
    """Een of meer Graph-verzamelingen (colls: [(pad, label, expand)]). Toewijzen via POST {pad}/{id}/assign {sleutel: [...]}
    (of `los`: POST {pad}/{id}/assignments per toewijzing)."""

    def __init__(self, key, titel, kort, groep, lic, colls, *, assign=True, sleutel='assignments', odata=None, extra=(), ro=(), vol_get=False,
                 filter=None, los=False, info=None, noot=None):
        self.key, self.titel, self.kort, self.groep, self.lic = key, titel, kort, groep, lic
        self.product = 'Intune'
        self.colls = [(p, l, e) for p, l, e in colls]
        self.assign, self.sleutel, self.odata, self.extra, self.ro, self.vol_get = assign, sleutel, odata, tuple(extra), set(ro), vol_get
        self._filter, self.los, self._info, self._noot = filter, los, info, noot

    def sub(self, x: dict) -> str:
        return self.colls[x.get('_c', 0)][1] if len(self.colls) > 1 else ''

    def info(self, x: dict) -> str:
        return self._info(x) if self._info else self.sub(x)

    def noot(self, x: dict) -> tuple[str, bool]:
        return self._noot(x) if self._noot else ('', False)

    def lijst(self, c) -> list[dict]:
        uit, fouten = [], []
        for i, (pad, _l, exp) in enumerate(self.colls):
            try:
                try:
                    l = c.g.all(pad + (f'?{exp}' if exp else ''))
                except ApiFout as e:
                    if not exp or e.status not in (400, 501):
                        raise
                    l = c.g.all(pad)     # $expand wordt niet overal ondersteund: toewijzingen dan bij vol()
            except ApiFout as e:
                if len(self.colls) == 1:
                    raise
                fouten.append(str(e))
                continue
            for x in l:
                if isinstance(x, dict) and x.get('id') and (not self._filter or self._filter(x)):
                    uit.append({**x, '_c': i})
        if fouten and not uit and len(fouten) == len(self.colls):
            raise ApiFout(fouten[0])
        return uit

    def pad(self, item_of_x: dict) -> str:
        return self.colls[item_of_x.get('_c', item_of_x.get('c', 0)) or 0][0]

    def vol(self, c, x: dict) -> dict:
        x = dict(x)
        pad = self.pad(x)
        if self.vol_get:
            r = c.g.get(f"{pad}/{x['id']}")
            if r:
                x = {**x, **r}
        if self.assign and 'assignments' not in x:
            try:
                x['assignments'] = c.g.all(f"{pad}/{x['id']}/assignments")
            except ApiFout:
                x['assignments'] = []
        return self.vol_extra(c, x, pad)

    def vol_extra(self, c, x: dict, pad: str) -> dict:
        return x

    def neutraal(self, c, x: dict, ids: bool, nm, w: list, item: dict) -> None:
        body = BB._zonder_meta({k: v for k, v in x.items() if not k.startswith('_')})
        for k in self.ro | {'assignments', 'id'}:
            body.pop(k, None)
        item['c'] = x.get('_c', 0)
        item['sub'] = self.sub(x)
        item['body'] = body
        if self.assign:
            item['assign'] = BB._toewijzing(x.get('assignments'), nm, ids, w, item=item, extra=self.extra)
        self.na_neutraal(c, x, ids, nm, w, item)

    def na_neutraal(self, c, x, ids, nm, w, item) -> None:
        pass

    def body_voor_zet(self, c, item: dict, nm) -> dict:
        b = copy.deepcopy(item['body'])
        b['name' if 'name' in b and 'displayName' not in b else 'displayName'] = item['name']
        return b

    def maken(self, c, pad: str, body: dict) -> str:
        return c.g.post(pad, body)['id']

    def bijwerken(self, c, pad: str, pid: str, body: dict) -> None:
        c.g.patch(f'{pad}/{pid}', body)

    def na_zet(self, c, item: dict, pad: str, pid: str, nm, bestond: bool) -> None:
        pass

    def zet(self, c, item: dict, keus: dict, nm, bestaand: dict | None) -> str:
        pad = self.pad(item)
        body = self.body_voor_zet(c, item, nm)
        if bestaand:
            pid = bestaand['id']
            self.bijwerken(c, pad, pid, body)
        else:
            pid = self.maken(c, pad, body)
        self.na_zet(c, item, pad, pid, nm, bool(bestaand))
        if self.assign:
            BB._toewijzen(c, f'{pad}/{pid}', item, nm, sleutel=self.sleutel, odata=self.odata, los=self.los)
        return 'bijgewerkt' if bestaand else 'aangemaakt'


# ---- apps
APP_KOPIE = {'winGetApp': 'Microsoft Store', 'officeSuiteApp': 'Microsoft 365 Apps (Windows)', 'windowsMicrosoftEdgeApp': 'Microsoft Edge (Windows)',
             'webApp': 'Webkoppeling', 'windowsWebApp': 'Webkoppeling (Windows)', 'iosStoreApp': 'App Store (iOS)', 'androidStoreApp': 'Google Play (zonder beheer)',
             'macOSMicrosoftEdgeApp': 'Microsoft Edge (macOS)', 'macOSOfficeSuiteApp': 'Microsoft 365 Apps (macOS)',
             'macOSMicrosoftDefenderApp': 'Microsoft Defender (macOS)', 'macOSWebClip': 'Webkoppeling (macOS)', 'iosiPadOSWebClip': 'Webkoppeling (iOS)'}
APP_BESTAND = {'win32LobApp', 'windowsMobileMSI', 'macOSLobApp', 'macOSPkgApp', 'macOSDmgApp', 'iosLobApp', 'androidLobApp', 'windowsAppX',
               'windowsUniversalAppX', 'win32CatalogApp', 'managedIOSLobApp', 'managedAndroidLobApp'}


APP_SOORT = {'win32LobApp': 'Win32-app', 'win32CatalogApp': 'Win32-app (catalogus)', 'windowsMobileMSI': 'MSI', 'windowsAppX': 'AppX', 'windowsUniversalAppX': 'MSIX',
             'macOSLobApp': 'macOS-app (LOB)', 'macOSPkgApp': 'macOS-pakket (PKG)', 'macOSDmgApp': 'macOS-app (DMG)', 'iosLobApp': 'iOS-app (LOB)',
             'androidLobApp': 'Android-app (LOB)', 'iosVppApp': 'App Store (VPP)', 'macOsVppApp': 'Mac App Store (VPP)', 'androidManagedStoreApp': 'Managed Google Play',
             'microsoftStoreForBusinessApp': 'Microsoft Store voor Bedrijven'}


def _app_type(x: dict) -> str:
    return str(x.get('@odata.type') or '').replace(G, '')


def _app_noot(x: dict) -> tuple[str, bool]:
    t = _app_type(x)
    if t in APP_KOPIE:
        return '', False
    if t in APP_BESTAND or t == 'win32LobApp':
        return 'Heeft een eigen installatiebestand; dat geeft Microsoft niet terug. Upload het bij de doelklant opnieuw.', True
    if 'vpp' in t.lower():
        return 'Gekocht via Apple Business Manager (VPP): elke klant heeft een eigen token.', True
    if t == 'androidManagedStoreApp':
        return 'Managed Google Play: keur de app goed in de Google Play-koppeling van de doelklant.', True
    return 'Deze soort app kan niet worden overgezet.', True


class Apps(GraphCol):
    def na_zet(self, c, item, pad, pid, nm, bestond):
        if not bestond and item.get('assign') and nm.assign:   # een nieuwe app is pas toe te wijzen als Intune hem heeft gepubliceerd
            from .h_intune import wacht_op_publicatie
            wacht_op_publicatie(c, pid)

    def zoek(self, lijst, item):
        t = item['body'].get('@odata.type')
        return next((x for x in lijst if self.naam(x) == item['name'] and x.get('@odata.type') == t), None)


# ---- app-beveiliging en app-configuratie (MAM): apps via targetApps
class MetApps(GraphCol):
    def na_neutraal(self, c, x, ids, nm, w, item):
        if not (self.key == 'acfg' and x.get('_c', 0) == 1):
            item['apps'] = [{'mobileAppIdentifier': BB._schoon(a['mobileAppIdentifier'])} for a in x.get('apps') or [] if a.get('mobileAppIdentifier')]
        item['body'].pop('apps', None)
        if self.key == 'acfg' and item['c'] == 1:   # beheerde apparaten: apps van de klant zelf, op naam
            namen = nm.app_namen()
            item['appnames'] = [namen.get(i, i) for i in x.get('targetedMobileApps') or []]
            item['body'].pop('targetedMobileApps', None)

    def body_voor_zet(self, c, item, nm):
        b = super().body_voor_zet(c, item, nm)
        if item.get('appnames') is not None and self.key == 'acfg' and item.get('c') == 1:
            ids = []
            for n in item['appnames']:
                i = nm.app_id(n)
                if not i:
                    raise ApiFout(f"App '{n}' ontbreekt bij deze klant: zet die app eerst over.")
                ids.append(i)
            b['targetedMobileApps'] = ids
        return b

    def na_zet(self, c, item, pad, pid, nm, bestond):
        if item.get('apps') is not None and not (self.key == 'acfg' and item.get('c') == 1):
            c.g.post(f'{pad}/{pid}/targetApps', {'apps': item['apps'], 'appGroupType': item['body'].get('appGroupType') or 'selectedPublicApps'})


# ---- inschrijving: de standaardinstellingen (priority 0) bestaan altijd en worden bijgewerkt
class Inschrijving(GraphCol):
    def noot(self, x):
        if x.get('priority') == 0:
            return 'Standaardinstelling (geldt voor iedereen): wordt bij de doelklant bijgewerkt.', False
        return '', False

    def info(self, x):
        t = _app_type(x)
        return {'windows10EnrollmentCompletionPageConfiguration': 'Inschrijvingsstatuspagina', 'deviceEnrollmentWindowsHelloForBusinessConfiguration': 'Windows Hello',
                'deviceEnrollmentLimitConfiguration': 'Apparaatlimiet', 'deviceEnrollmentPlatformRestrictionsConfiguration': 'Platformbeperkingen',
                'deviceEnrollmentPlatformRestrictionConfiguration': 'Platformbeperking'}.get(t, t)

    def na_neutraal(self, c, x, ids, nm, w, item):
        item['default'] = x.get('priority') == 0
        item['otype'] = x.get('@odata.type') or ''
        if item['body'].get('selectedMobileAppIds'):
            namen = nm.app_namen()
            item['appnames'] = [namen.get(i, i) for i in item['body'].pop('selectedMobileAppIds') or []]
        if item['default']:
            item['assign'] = []

    def zoek(self, lijst, item):
        if item.get('default'):
            return next((x for x in lijst if x.get('priority') == 0 and x.get('@odata.type') == item.get('otype')), None)
        return next((x for x in lijst if self.naam(x) == item['name'] and x.get('@odata.type') == item.get('otype')), None)

    def body_voor_zet(self, c, item, nm):
        b = super().body_voor_zet(c, item, nm)
        if item.get('default'):
            b.pop('displayName', None)    # de standaardinstelling houdt de naam van Microsoft
        if item.get('appnames'):
            ids = [nm.app_id(n) for n in item['appnames']]
            if not all(ids):
                nm.waarsch.append('Niet alle apps van de inschrijvingsstatuspagina bestaan bij deze klant (zet ze eerst over).')
            b['selectedMobileAppIds'] = [i for i in ids if i]
        return b

    def zet(self, c, item, keus, nm, bestaand):
        if item.get('default') and not bestaand:
            raise ApiFout('De standaardinstelling van deze soort ontbreekt bij de klant.')
        return super().zet(c, item, keus, nm, bestaand)


# ---- eindpuntbeveiliging (oude sjablonen, intents)
class Intents(GraphCol):
    def vol_extra(self, c, x, pad):
        x['_settings'] = c.g.all(f"{DM}/intents/{x['id']}/settings")
        return x

    def neutraal(self, c, x, ids, nm, w, item):
        item['c'], item['sub'] = 0, ''
        item['body'] = {'displayName': x.get('displayName'), 'description': x.get('description') or '', 'templateId': x.get('templateId'),
                        'settings': sorted(({'@odata.type': s.get('@odata.type'), 'definitionId': s.get('definitionId'), 'valueJson': s.get('valueJson')}
                                            for s in x.get('_settings') or []), key=lambda s: str(s['definitionId']))}
        item['assign'] = BB._toewijzing(x.get('assignments'), nm, ids, w, item=item)

    def zet(self, c, item, keus, nm, bestaand):
        b = item['body']
        if bestaand:
            pid = bestaand['id']
            c.g.post(f'{DM}/intents/{pid}/updateSettings', {'settings': b['settings']})
            c.g.patch(f'{DM}/intents/{pid}', {'displayName': item['name'], 'description': b.get('description') or ''})
        else:
            pid = c.g.post(f"{DM}/templates/{b['templateId']}/createInstance",
                           {'displayName': item['name'], 'description': b.get('description') or '', 'settingsDelta': b['settings']})['id']
        BB._toewijzen(c, f'{DM}/intents/{pid}', item, nm)
        return 'bijgewerkt' if bestaand else 'aangemaakt'


# ------------------------------------------------------------------------------------------------ Entra ID
class Sterktes(Soort):
    key, titel, product, kort, groep, lic = 'str', 'Authenticatiesterkte (eigen)', 'Entra ID', 'authenticatiesterkte', 'Entra ID', ['p1']

    def lijst(self, c):
        return [x for x in c.g.all(BB.STERKTE_PAD) if x.get('policyType') == 'custom']

    def neutraal(self, c, x, ids, nm, w, item):
        item['body'] = {'displayName': x.get('displayName'), 'description': x.get('description') or '', 'allowedCombinations': sorted(x.get('allowedCombinations') or [])}

    def zet(self, c, item, keus, nm, bestaand):
        b = {**item['body'], 'displayName': item['name']}
        if bestaand:
            c.g.patch(f"{BB.STERKTE_PAD}/{bestaand['id']}", {'displayName': b['displayName'], 'description': b['description']})
            c.g.post(f"{BB.STERKTE_PAD}/{bestaand['id']}/updateAllowedCombinations", {'allowedCombinations': b['allowedCombinations']})
            return 'bijgewerkt'
        c.g.post(BB.STERKTE_PAD, b)
        return 'aangemaakt'


METHODEN = {'MicrosoftAuthenticator': 'Microsoft Authenticator', 'Fido2': 'Passkeys (FIDO2)', 'Sms': 'Sms', 'Voice': 'Spraakoproep',
            'Email': 'Eenmalige code per e-mail', 'TemporaryAccessPass': 'Tijdelijke toegangspas', 'SoftwareOath': 'Software-OATH-tokens',
            'HardwareOath': 'Hardware-OATH-tokens', 'X509Certificate': 'Certificaat (X.509)', 'QRCodePin': 'QR-code'}
AM_PAD = '/policies/authenticationMethodsPolicy/authenticationMethodConfigurations'


def _doelen_naar_namen(v, nm, ids: bool):
    """includeTargets/excludeTargets/featureSettings: groeps-ids -> 'grp:Naam' (recursief, alleen velden 'id' naast 'targetType')."""
    if isinstance(v, list):
        return [_doelen_naar_namen(x, nm, ids) for x in v]
    if isinstance(v, dict):
        uit = {k: _doelen_naar_namen(w, nm, ids) for k, w in v.items()}
        i = str(v.get('id') or '')
        if 'targetType' in v and i and i not in ('all_users', NUL) and not ids:
            nm.groepen([i])
            uit['id'] = 'grp:' + nm.groep.get(i, i)
        return uit
    return v


def _doelen_naar_ids(v, nm):
    if isinstance(v, list):
        uit = [_doelen_naar_ids(x, nm) for x in v]
        return [x for x in uit if x is not None]
    if isinstance(v, dict):
        i = str(v.get('id') or '')
        if 'targetType' in v and i.startswith('grp:'):
            g = nm.groep_id(i[4:], maak=nm.maak)
            if not g:
                nm.waarsch.append(f"Groep '{i[4:]}' ontbreekt bij deze klant: niet meegenomen.")
                return None
            v = {**v, 'id': g}
        return {k: _doelen_naar_ids(w, nm) for k, w in v.items()}
    return v


class Methoden(Soort):
    key, titel, product, kort, groep, lic = 'amp', 'Authenticatiemethode', 'Entra ID', 'authenticatiemethode', 'Entra ID', []

    def lijst(self, c):
        r = c.g.get('/policies/authenticationMethodsPolicy') or {}
        return [{**x, 'displayName': METHODEN.get(x['id'], x['id'])} for x in r.get('authenticationMethodConfigurations') or [] if x.get('id')]

    def vol(self, c, x):
        try:
            r = c.g.get(f"{AM_PAD}/{x['id']}")
        except ApiFout:
            r = {}
        return {**x, **(r or {}), 'displayName': x['displayName']}

    def info(self, x):
        return 'aan' if x.get('state') == 'enabled' else 'uit'

    def zoek(self, lijst, item):
        return next((x for x in lijst if x['id'] == item.get('mid')), None)

    def neutraal(self, c, x, ids, nm, w, item):
        item['mid'] = x['id']
        body = BB._schoon({k: v for k, v in x.items() if k not in ('id', 'displayName') and not k.startswith('_')})
        item['body'] = _doelen_naar_namen(body, nm, ids)

    def zet(self, c, item, keus, nm, bestaand):
        if not bestaand:
            raise ApiFout('Deze authenticatiemethode bestaat niet bij de klant.')
        c.g.patch(f"{AM_PAD}/{item['mid']}", _doelen_naar_ids(copy.deepcopy(item['body']), nm))
        return 'bijgewerkt'


AZ_VELDEN = ('allowInvitesFrom', 'allowedToSignUpEmailBasedSubscriptions', 'allowedToUseSSPR', 'allowEmailVerifiedUsersToJoinOrganization',
             'blockMsolPowerShell', 'guestUserRoleId')
AZ_GEBRUIKER = ('allowedToCreateApps', 'allowedToCreateSecurityGroups', 'allowedToCreateTenants', 'allowedToReadBitlockerKeysForOwnedDevice', 'allowedToReadOtherUsers')


class Autorisatie(Soort):
    key, titel, product, kort, groep, lic = 'azp', 'Gebruikers- en gastinstellingen', 'Entra ID', 'gebruikers- en gastinstellingen', 'Entra ID', []

    def lijst(self, c):
        x = c.g.get('/policies/authorizationPolicy') or {}
        if isinstance(x.get('value'), list):
            x = x['value'][0] if x['value'] else {}
        return [{**x, 'id': 'authorizationPolicy', 'displayName': 'Gebruikers- en gastinstellingen'}] if x else []

    def zoek(self, lijst, item):
        return lijst[0] if lijst else None

    def neutraal(self, c, x, ids, nm, w, item):
        d = x.get('defaultUserRolePermissions') or {}
        item['body'] = {**{k: x[k] for k in AZ_VELDEN if k in x}, 'defaultUserRolePermissions': {k: d[k] for k in AZ_GEBRUIKER if k in d}}

    def zet(self, c, item, keus, nm, bestaand):
        from .h_compliance import authz_zet
        authz_zet(c, item['body'])
        return 'bijgewerkt'


# ------------------------------------------------------------------------------------------------ Defender, Exchange en Purview (cmdlets)
PS_RO = {'Identity', 'Id', 'Guid', 'DistinguishedName', 'ObjectCategory', 'ObjectClass', 'WhenChanged', 'WhenCreated', 'WhenChangedUTC', 'WhenCreatedUTC',
         'OrganizationId', 'OriginatingServer', 'IsValid', 'ObjectState', 'ExchangeVersion', 'ExchangeObjectId', 'IsDefault', 'IsBuiltInProtection',
         'RecommendedPolicyType', 'RunspaceId', 'Name', 'id', 'ImmutableId', 'RuleVersion', 'Description', 'Size', 'CreatedBy', 'LastModifiedBy',
         'ModificationTimeUtc', 'CreationTimeUtc', 'DistributionStatus', 'DistributionResults', 'LastStatusUpdateTime', 'ObjectVersion', 'Workload',
         'PolicyId', 'State', 'Priority', 'Enabled', 'Disabled', 'ParentPolicyName', 'Policy', 'Conditions', 'Exceptions', 'Actions', 'Mode2',
         'ReadOnly', 'IsHidden', 'IsValidAsPolicy', 'ExpirationDate', 'Type', 'ContentMatchQuery2', 'TeamsPolicy', 'Comments2', 'RuleErrorAction2',
         'LastModifiedTime', 'CreatedTime', 'Version', 'Revision', 'IsTenantDefault', 'ApplyVersion', 'ObjectId', 'SourcePolicyId', 'AdminDisplayName2'}
_PARAM_RE = re.compile(r'''parameter (?:name )?["']([A-Za-z0-9]+)["']''', re.I)
_PS_CACHE: dict = {}
_ps_lk = threading.Lock()


def _tkey(c):
    return getattr(c.t, 'id', None) or id(c.t)


def _ps_doe(run, cmd: str, params: dict, w: list):
    """Cmdlet uitvoeren; weigert de klant een parameter, dan zonder die parameter opnieuw (gemeld in w)."""
    params = dict(params)
    for _ in range(40):
        try:
            return run(cmd, **params)
        except ApiFout as e:
            m = _PARAM_RE.search(str(e))
            p = m.group(1) if m else ''
            if p and p in params and p not in ('Identity', 'Name'):
                params.pop(p)
                w.append(f'{p} niet overgenomen ({cmd}: {str(e)[:120]})')
                continue
            raise
    raise ApiFout(f'{cmd}: te veel instellingen geweigerd.')


def _eigen(v, dom: list[str]) -> bool:
    s = str(v or '').strip().lower()
    return any(s == d or s.endswith('@' + d) or s.endswith('.' + d) for d in dom)


def _domeinen(c) -> list[str]:
    try:
        return [str(d['id']).lower() for d in c.t.domeinen or [] if d.get('id')]
    except Exception:  # noqa: BLE001
        return []


def _loc_naam(e) -> str:
    return str((e.get('Name') or e.get('DisplayName') or '') if isinstance(e, dict) else e)


def _ps_schoon(x: dict, dom: list[str], w: list, weg=()) -> dict:
    uit = {}
    for k, v in x.items():
        if k in PS_RO or k in weg or k.startswith(('_', 'PS', '@')) or v is None or v == '' or v == []:
            continue
        if k.endswith('LocationException') or k.endswith('LocationExclusion'):
            w.append(f'{k}: uitzonderingen voor locaties zijn per klant en niet overgenomen.')
            continue
        if k.endswith('Location') and isinstance(v, list):
            namen = [_loc_naam(e) for e in v]
            if any(n.lower() == 'all' for n in namen):
                uit[k] = 'All'
            elif namen:
                w.append(f'{k}: alleen "alle" wordt overgenomen, losse locaties (postvakken, sites) niet.')
            continue
        if isinstance(v, list):
            vv = [e for e in v if not _eigen(e, dom)]
            if len(vv) < len(v):
                w.append(f'{k}: adressen of domeinen van de bronklant weggelaten.')
            if not vv:
                continue
            v = vv
        elif isinstance(v, str) and '@' in v and _eigen(v, dom):
            w.append(f'{k}: adres van de bronklant weggelaten.')
            continue
        uit[k] = v
    return uit


def _ipps(c):
    from .h_labelsm365 import _ipps as ip
    return ip(c)


class Cmdlets(Soort):
    """Beleid + regel(s) via cmdlets. pol = (Get, New, Set); regel = (Get, New, Set, Enable, Disable) of None; koppel = parameter van de
    regel met de naam van het beleid; aanuit = (Enable, Disable) voor beleid zonder aparte regel (transportregels)."""

    def __init__(self, key, titel, kort, groep, lic, dienst, pol, regel=None, koppel='', aanuit=None, meer=False):
        self.key, self.titel, self.kort, self.groep, self.lic = key, titel, kort, groep, lic
        self.product = 'Purview' if dienst == 'ipps' else 'Defender en Exchange'
        self.dienst, self.pol, self.regel, self.koppel, self.aanuit, self.meer = dienst, pol, regel, koppel, aanuit, meer

    def run(self, c):
        return c.x.run if self.dienst == 'x' else _ipps(c).run

    def naam(self, x):
        return str(x.get('Name') or x.get('Identity') or '')

    def _lees(self, c, cmd: str) -> list[dict]:
        """Get-cmdlet, 60 s onthouden per klant (vol() vraagt de regels per beleid)."""
        sleutel = (_tkey(c), cmd)
        with _ps_lk:
            t, v = _PS_CACHE.get(sleutel, (0, None))
        if v is not None and time.time() - t < 60:
            return v
        v = [x for x in self.run(c)(cmd) or [] if isinstance(x, dict)]
        with _ps_lk:
            _PS_CACHE[sleutel] = (time.time(), v)
        return v

    def _weg_cache(self, c):
        with _ps_lk:
            for k in [k for k in _PS_CACHE if k[0] == _tkey(c)]:
                _PS_CACHE.pop(k, None)

    def lijst(self, c):
        uit = []
        for x in self._lees(c, self.pol[0]):
            n = self.naam(x)
            if n:
                uit.append({**x, 'id': str(x.get('Guid') or x.get('ExchangeObjectId') or x.get('ImmutableId') or n)})
        return uit

    def noot(self, x):
        n = self.naam(x).lower()
        if x.get('IsBuiltInProtection') or str(x.get('RecommendedPolicyType') or '').lower() in ('standard', 'strict') \
                or n.startswith(('standard preset security policy', 'strict preset security policy', 'built-in protection policy')):
            return 'Voorinstelling van Microsoft (Standaard of Strikt): zet die bij de doelklant aan via de voorinstellingen in Defender.', True
        if x.get('IsDefault'):
            return 'Standaardbeleid: wordt bij de doelklant bijgewerkt.', False
        return '', False

    def info(self, x):
        st = str(x.get('State') or x.get('Mode') or '')
        return {'enabled': 'aan', 'disabled': 'uit', 'enable': 'aan', 'testwithnotifications': 'test met meldingen',
                'testwithoutnotifications': 'test'}.get(st.lower(), st)

    def _hoort(self, r: dict, x: dict) -> bool:
        v = str(r.get(self.koppel) or r.get('ParentPolicyName') or r.get('Policy') or '')
        return bool(v) and v in {str(x.get('Name') or ''), str(x.get('Identity') or ''), str(x.get('Guid') or ''), str(x.get('id') or '')}

    def vol(self, c, x):
        x = dict(x)
        if self.regel:
            x['_rules'] = [r for r in self._lees(c, self.regel[0]) if self._hoort(r, x)]
        return x

    def neutraal(self, c, x, ids, nm, w, item):
        dom = _domeinen(c)
        item['body'] = _ps_schoon(x, dom, w)
        if self.key == 'pret' and x.get('Enabled') is False:   # staat uit: bij de doelklant ook uit, anders gaat het daar meteen bewaren of wissen
            item['body']['Enabled'] = False
        item['default'] = bool(x.get('IsDefault'))
        item['srcname'] = self.naam(x)
        item['state'] = str(x.get('State') or '')
        regels = []
        for r in x.get('_rules') or []:
            rb = _ps_schoon(r, dom, w, weg=(self.koppel,))
            for k in ('RecipientDomainIs', 'ExceptIfRecipientDomainIs'):
                v = r.get(k) or []
                if v and any(_eigen(d, dom) for d in v):
                    rb[k] = sorted({*rb.get(k, []), '@eigen'})    # bij de doelklant: zijn eigen domeinen
            for k in ('SentTo', 'ExceptIfSentTo'):
                if r.get(k):
                    rb.pop(k, None)
                    w.append(f'Regel {r.get("Name")}: losse ontvangers ({k}) niet overgenomen.')
            if rb.get('SentToMemberOf') or rb.get('ExceptIfSentToMemberOf'):
                w.append(f'Regel {r.get("Name")}: groepen in de regel moeten bij de doelklant met dezelfde naam bestaan.')
            st = str(r.get('State') or ('Disabled' if r.get('Disabled') else 'Enabled'))
            regels.append({'name': str(r.get('Name') or ''), 'body': rb, 'state': st, 'prio': r.get('Priority')})
        item['rules'] = sorted(regels, key=lambda r: r['name'])

    def kern(self, item):
        return BB._sorteer({'b': {k: v for k, v in (item.get('body') or {}).items() if k not in ('Comment', 'AdminDisplayName')},
                            'r': [{**r['body'], 's': r['state']} for r in item.get('rules') or []]})

    def zoek(self, lijst, item):
        if item.get('default'):
            return next((x for x in lijst if x.get('IsDefault')), None)
        return next((x for x in lijst if self.naam(x) == item['name']), None)

    def zet(self, c, item, keus, nm, bestaand):
        run, w = self.run(c), nm.waarsch
        params = copy.deepcopy(item['body'])
        try:
            if bestaand:
                ident = str(bestaand.get('Identity') or bestaand.get('Name'))
                _ps_doe(run, self.pol[2], {'Identity': ident, **params}, w)
                naam = self.naam(bestaand)
            else:
                if item.get('default'):
                    raise ApiFout('Het standaardbeleid is bij deze klant niet gevonden.')
                _ps_doe(run, self.pol[1], {'Name': item['name'], **params}, w)
                naam = item['name']
            if self.aanuit and item.get('state'):
                try:
                    run(self.aanuit[0] if item['state'].lower() == 'enabled' else self.aanuit[1], Identity=naam)
                except ApiFout as e:
                    w.append(f'Aan/uit zetten: {str(e)[:120]}')
            if self.regel and item.get('rules') and not item.get('default'):
                self._regels(c, run, item, naam, w)
        finally:
            self._weg_cache(c)
        return 'standaardbeleid bijgewerkt' if item.get('default') else ('bijgewerkt' if bestaand else 'aangemaakt')

    def _regels(self, c, run, item, naam, w):
        bestaand = [r for r in self._lees(c, self.regel[0]) if self._hoort(r, {'Name': naam})]
        eigen = None
        for r in item['rules']:
            rp = copy.deepcopy(r['body'])
            for k in ('RecipientDomainIs', 'ExceptIfRecipientDomainIs'):
                if '@eigen' in (rp.get(k) or []):
                    if eigen is None:
                        eigen = [str(d.get('DomainName') or d.get('Name')) for d in run('Get-AcceptedDomain') or [] if d.get('DomainName') or d.get('Name')]
                    rp[k] = sorted({*[d for d in rp[k] if d != '@eigen'], *eigen})
            if self.key == 'pdlp' and str(r.get('state') or '').lower() == 'disabled':   # geen Disable-cmdlet voor DLP-regels: als parameter meegeven
                rp['Disabled'] = True
            rnaam = r['name'] if item['name'] == item.get('srcname', item['name']) else f"{r['name']} (kopie)"
            oud = next((x for x in bestaand if x.get('Name') == rnaam), None) or (bestaand[0] if len(bestaand) == 1 and len(item['rules']) == 1 else None)
            if oud:
                _ps_doe(run, self.regel[2], {'Identity': str(oud.get('Identity') or oud['Name']), **rp}, w)
                rnaam = str(oud.get('Name'))
            else:
                _ps_doe(run, self.regel[1], {'Name': rnaam, self.koppel: naam, **rp}, w)
            if len(self.regel) > 4 and self.regel[3] and r.get('state'):
                try:
                    run(self.regel[3] if r['state'].lower() == 'enabled' else self.regel[4], Identity=rnaam)
                except ApiFout as e:
                    w.append(f'Regel aan/uit: {str(e)[:120]}')


class Audit(Soort):
    """Auditlogboek (v2.163.1): Unified Audit Log en postvak-audit. Bestaat bij elke klant (één item). Alleen aanzetten wordt overgezet:
    staat het bij de bronklant uit, dan zet de app het bij een andere klant niet uit."""
    key, titel, product, kort, groep, lic = 'paud', 'Auditlogboek', 'Purview', 'auditlogboek', 'Purview', ['exo']

    def lijst(self, c):
        a = c.x.run('Get-AdminAuditLogConfig') or []
        a = (a[0] if isinstance(a, list) and a else a) or {}
        try:
            o = c.x.run('Get-OrganizationConfig') or []
            o = (o[0] if isinstance(o, list) and o else o) or {}
        except ApiFout:
            o = {}
        aan = a.get('UnifiedAuditLogIngestionEnabled')
        return [{'id': 'auditlog', 'Name': 'Auditlogboek', 'UnifiedAuditLogIngestionEnabled': bool(aan),
                 'MailboxAuditing': not o.get('AuditDisabled') if o else None}]

    def zoek(self, lijst, item):
        return lijst[0] if lijst else None

    def info(self, x):
        return 'aan' if x.get('UnifiedAuditLogIngestionEnabled') else 'uit'

    def noot(self, x):
        if not x.get('UnifiedAuditLogIngestionEnabled'):
            return 'Staat bij deze klant uit; uitzetten bij een andere klant doet de app niet.', True
        return 'Bestaat bij elke klant: wordt bij de doelklant aangezet.', False

    def neutraal(self, c, x, ids, nm, w, item):
        item['default'] = True
        item['body'] = {'UnifiedAuditLogIngestionEnabled': bool(x.get('UnifiedAuditLogIngestionEnabled')),
                        'MailboxAuditing': x.get('MailboxAuditing') is not False}

    def zet(self, c, item, keus, nm, bestaand):
        b, gedaan = item['body'], []
        if b.get('UnifiedAuditLogIngestionEnabled') and not (bestaand or {}).get('UnifiedAuditLogIngestionEnabled'):
            c.x.run('Set-AdminAuditLogConfig', UnifiedAuditLogIngestionEnabled=True)
            gedaan.append('auditlogboek aangezet (zichtbaar in Purview binnen ongeveer een uur)')
        if b.get('MailboxAuditing') and (bestaand or {}).get('MailboxAuditing') is False:
            try:
                c.x.run('Set-OrganizationConfig', AuditDisabled=False)
                gedaan.append('postvak-audit aangezet')
            except ApiFout as e:
                nm.waarsch.append(f'Postvak-audit aanzetten lukte niet: {str(e)[:140]}')
        return ', '.join(gedaan) or 'stond al aan'


class AuditBewaar(Cmdlets):
    """Bewaarbeleid voor het auditlogboek (Audit Premium). Losse gebruikers (UserIds) gaan niet mee."""

    def neutraal(self, c, x, ids, nm, w, item):
        super().neutraal(c, {k: v for k, v in x.items() if k != 'UserIds'}, ids, nm, w, item)
        if x.get('UserIds'):
            w.append('Losse gebruikers in het bewaarbeleid zijn niet overgenomen (die bestaan bij een andere klant niet): het geldt bij de doelklant voor iedereen.')


class Labels(Soort):
    key, titel, product, kort, groep, lic = 'plab', 'Gevoeligheidslabel', 'Purview', 'gevoeligheidslabel', 'Purview', ['exo']

    def naam(self, x):
        from .h_labelsm365 import _naam
        return _naam(x)

    def lijst(self, c):
        from .h_labelsm365 import wordt_verwijderd
        uit = []
        for x in _ipps(c).run('Get-Label') or []:
            if isinstance(x, dict) and self.naam(x) and not wordt_verwijderd(getattr(c.t, 'id', ''), x):
                uit.append({**x, 'id': str(x.get('Guid') or x.get('ImmutableId') or self.naam(x))})
        return uit

    def noot(self, x):
        if x.get('ParentId') and str(x.get('ParentId')) not in ('', NUL):
            return 'Sublabel: sublabels kunnen (nog) niet worden overgezet.', True
        return '', False

    def neutraal(self, c, x, ids, nm, w, item):
        from .h_labelsm365 import NAAM_MARKERING, label_bewerkbaar
        e = label_bewerkbaar(x)
        item['body'] = {'color': e['color'] or '#00aeef', 'when': e['when'], 'examples': e['examples'],
                        'marking': (f"{NAAM_MARKERING[e['markingKind']]} \"{e['markingText']}\"" if e['markingKind'] in NAAM_MARKERING and e['markingText'] else ''),
                        'encrypt': e['encrypt'], 'external': e['external'], 'internalOnly': e['internalOnly'], 'guests': (e['guests'] is not False) and not e['internalOnly']}
        item['containers'] = bool(e['containers'])
        if e['encrypt']:
            w.append('Versleuteling: "de eigen organisatie" wordt bij de doelklant zijn eigen domeinen.')

    def zet(self, c, item, keus, nm, bestaand):
        from .h_labelsm365 import _domeinen as doms, label_maken
        r = label_maken(_ipps(c), {**item['body'], 'name': item['name']}, doms(c), item.get('containers', True), bestaand, c)
        if not r.get('ok'):
            raise ApiFout(str(r.get('text') or 'Label niet opgeslagen.'))
        return ('bijgewerkt' if bestaand else 'aangemaakt') + (f"; {r['text']}" if r.get('partial') and r.get('text') else '')


class LabelBeleid(Soort):
    key, titel, product, kort, groep, lic = 'plbp', 'Labelbeleid', 'Purview', 'labelbeleid', 'Purview', ['exo']

    def naam(self, x):
        return str(x.get('Name') or '')

    def lijst(self, c):
        return [{**x, 'id': str(x.get('Guid') or x.get('ImmutableId') or x.get('Name'))} for x in _ipps(c).run('Get-LabelPolicy') or [] if isinstance(x, dict) and x.get('Name')]

    def vol(self, c, x):
        return {**x, '_labels': Labels().lijst(c)}

    def neutraal(self, c, x, ids, nm, w, item):
        from .h_labelsm365 import _inst, _naam
        per = {}
        for l in x.get('_labels') or []:
            for k in (l.get('Guid'), l.get('ImmutableId'), l.get('Name'), l.get('DisplayName')):
                if k:
                    per[str(k).lower()] = _naam(l)
        namen = sorted({per.get(str(y).lower(), str(y)) for y in x.get('Labels') or x.get('ScopedLabels') or []})
        adv = {**_inst(x.get('Settings')), **_inst(x.get('AdvancedSettings'))}
        adv = {k: ('lbl:' + per[v.lower()] if v.lower() in per and k != 'color' else v) for k, v in adv.items()}
        alle = any(_loc_naam(e).lower() == 'all' for e in (x.get('ExchangeLocation') or [])) or not x.get('ExchangeLocation')
        if not alle:
            w.append('Het beleid gold voor losse personen; bij de doelklant geldt het voor iedereen.')
        item['body'] = {'Labels': namen, 'Comment': str(x.get('Comment') or ''), 'adv': adv}

    def zet(self, c, item, keus, nm, bestaand):
        cp = _ipps(c)
        labs = Labels().lijst(c)
        per = {Labels().naam(l): str(l.get('Guid') or l.get('ImmutableId') or '') for l in labs}
        mist = [n for n in item['body']['Labels'] if n not in per]
        if mist:
            raise ApiFout(f"Zet eerst de labels over: {', '.join(mist)}.")
        if bestaand:
            huidig = {str(y).lower() for y in bestaand.get('Labels') or []}
            bij = [n for n in item['body']['Labels'] if n.lower() not in huidig and per[n].lower() not in huidig]
            if bij:
                cp.run('Set-LabelPolicy', Identity=item['name'], AddLabels=bij)
        else:
            cp.run('New-LabelPolicy', Name=item['name'], Labels=item['body']['Labels'], ExchangeLocation='All', Comment=item['body'].get('Comment') or '')
        adv = {k: (per.get(v[4:], '') if str(v).startswith('lbl:') else v) for k, v in (item['body'].get('adv') or {}).items()}
        adv = {k: v for k, v in adv.items() if v != ''}
        if adv:
            try:
                from .h_labelsm365 import zet_ht
                zet_ht(cp, 'Set-LabelPolicy', item['name'], 'AdvancedSettings', adv)
            except ApiFout as e:
                nm.waarsch.append(f'Geavanceerde instellingen niet overgenomen: {str(e)[:150]}')
        return 'bijgewerkt' if bestaand else 'aangemaakt'


# ------------------------------------------------------------------------------------------------ register
_SOORTEN: list[Soort] = [
    GraphCol('flt', 'Toewijzingsfilter', 'filter', 'Intune: instellingen', ['intune'], [(DM + '/assignmentFilters', '', '')], assign=False, ro=('payloads',),
             info=lambda x: str(x.get('platform') or '')),
    Intents('es', 'Eindpuntbeveiliging (oud sjabloon)', 'eindpuntbeveiliging', 'Intune: instellingen', ['intune'], [(DM + '/intents', '', '')]),
    Apps('app', 'App', 'app', 'Intune: apps', ['intune'], [(DAM + '/mobileApps', '', '$expand=assignments')], sleutel='mobileAppAssignments',
         odata=G + 'mobileAppAssignment', extra=('intent', 'settings'),
         ro=('uploadState', 'publishingState', 'isAssigned', 'dependentAppCount', 'supersedingAppCount', 'supersededAppCount', 'committedContentVersion',
             'size', 'relationships', 'categories', 'manifestHash', 'installSummary', 'largeIcon', 'isBuiltIn'),
         filter=lambda x: not _app_type(x).startswith('managed') and not x.get('isBuiltIn'),
         info=lambda x: APP_KOPIE.get(_app_type(x)) or APP_SOORT.get(_app_type(x), _app_type(x)), noot=_app_noot),
    MetApps('mam', 'App-beveiliging (MAM)', 'app-beveiligingsbeleid', 'Intune: apps', ['intune'],
            [(DAM + '/iosManagedAppProtections', 'iOS', '$expand=apps,assignments'), (DAM + '/androidManagedAppProtections', 'Android', '$expand=apps,assignments'),
             (DAM + '/windowsManagedAppProtections', 'Windows', '$expand=apps,assignments')],
            ro=('deployedAppCount', 'isAssigned', 'deploymentSummary')),
    MetApps('acfg', 'App-configuratie', 'app-configuratiebeleid', 'Intune: apps', ['intune'],
            [(DAM + '/targetedManagedAppConfigurations', 'Beheerde apps', '$expand=apps,assignments'), (DAM + '/mobileAppConfigurations', 'Beheerde apparaten', '$expand=assignments')],
            ro=('deployedAppCount', 'isAssigned', 'deploymentSummary')),
    GraphCol('scr', 'Script', 'script', 'Intune: scripts', ['intune'],
             [(DM + '/deviceManagementScripts', 'Windows', '$expand=assignments'), (DM + '/deviceShellScripts', 'macOS', '$expand=assignments')],
             sleutel='deviceManagementScriptAssignments', vol_get=True),
    GraphCol('rem', 'Herstelscript (remediation)', 'herstelscript', 'Intune: scripts', ['intune'], [(DM + '/deviceHealthScripts', '', '$expand=assignments')],
             sleutel='deviceHealthScriptAssignments', extra=('runRemediationScript', 'runSchedule'), vol_get=True,
             ro=('highestAvailableVersion', 'isGlobalScript'), filter=lambda x: not x.get('isGlobalScript')),
    GraphCol('upd', 'Windows-updates', 'updateprofiel', 'Intune: inschrijving en updates', ['intune'],
             [(DM + '/windowsFeatureUpdateProfiles', 'Functie-updates', '$expand=assignments'),
              (DM + '/windowsQualityUpdateProfiles', 'Kwaliteitsupdates', '$expand=assignments'),
              (DM + '/windowsDriverUpdateProfiles', 'Stuurprogramma-updates', '$expand=assignments')],
             ro=('endOfSupportDate', 'deployableContentDisplayName', 'releaseDateDisplayName', 'inventorySyncStatus', 'newUpdates', 'deviceReporting', 'driverInventories')),
    Inschrijving('enr', 'Inschrijving', 'inschrijvingsinstelling', 'Intune: inschrijving en updates', ['intune'],
                 [(DM + '/deviceEnrollmentConfigurations', '', '$expand=assignments')], sleutel='enrollmentConfigurationAssignments',
                 ro=('priority', 'deviceEnrollmentConfigurationType'),
                 filter=lambda x: _app_type(x) not in ('deviceComanagementAuthorityConfiguration',)),
    GraphCol('apf', 'Autopilot-profiel', 'Autopilot-profiel', 'Intune: inschrijving en updates', ['intune'],
             [(DM + '/windowsAutopilotDeploymentProfiles', '', '$expand=assignments')], los=True, ro=('assignedDevices',)),
    Sterktes(), Methoden(), Autorisatie(),
    Cmdlets('xsl', 'Safe Links', 'Safe Links-beleid', 'Defender en Exchange', ['mdo'], 'x', ('Get-SafeLinksPolicy', 'New-SafeLinksPolicy', 'Set-SafeLinksPolicy'),
            ('Get-SafeLinksRule', 'New-SafeLinksRule', 'Set-SafeLinksRule', 'Enable-SafeLinksRule', 'Disable-SafeLinksRule'), 'SafeLinksPolicy'),
    Cmdlets('xsa', 'Safe Attachments', 'Safe Attachments-beleid', 'Defender en Exchange', ['mdo'], 'x',
            ('Get-SafeAttachmentPolicy', 'New-SafeAttachmentPolicy', 'Set-SafeAttachmentPolicy'),
            ('Get-SafeAttachmentRule', 'New-SafeAttachmentRule', 'Set-SafeAttachmentRule', 'Enable-SafeAttachmentRule', 'Disable-SafeAttachmentRule'), 'SafeAttachmentPolicy'),
    Cmdlets('xph', 'Anti-phishing', 'anti-phishingbeleid', 'Defender en Exchange', ['exo'], 'x', ('Get-AntiPhishPolicy', 'New-AntiPhishPolicy', 'Set-AntiPhishPolicy'),
            ('Get-AntiPhishRule', 'New-AntiPhishRule', 'Set-AntiPhishRule', 'Enable-AntiPhishRule', 'Disable-AntiPhishRule'), 'AntiPhishPolicy'),
    Cmdlets('xsp', 'Anti-spam (inkomend)', 'anti-spambeleid', 'Defender en Exchange', ['exo'], 'x',
            ('Get-HostedContentFilterPolicy', 'New-HostedContentFilterPolicy', 'Set-HostedContentFilterPolicy'),
            ('Get-HostedContentFilterRule', 'New-HostedContentFilterRule', 'Set-HostedContentFilterRule', 'Enable-HostedContentFilterRule', 'Disable-HostedContentFilterRule'),
            'HostedContentFilterPolicy'),
    Cmdlets('xou', 'Anti-spam (uitgaand)', 'uitgaand spambeleid', 'Defender en Exchange', ['exo'], 'x',
            ('Get-HostedOutboundSpamFilterPolicy', 'New-HostedOutboundSpamFilterPolicy', 'Set-HostedOutboundSpamFilterPolicy'),
            ('Get-HostedOutboundSpamFilterRule', 'New-HostedOutboundSpamFilterRule', 'Set-HostedOutboundSpamFilterRule', 'Enable-HostedOutboundSpamFilterRule',
             'Disable-HostedOutboundSpamFilterRule'), 'HostedOutboundSpamFilterPolicy'),
    Cmdlets('xmw', 'Anti-malware', 'anti-malwarebeleid', 'Defender en Exchange', ['exo'], 'x',
            ('Get-MalwareFilterPolicy', 'New-MalwareFilterPolicy', 'Set-MalwareFilterPolicy'),
            ('Get-MalwareFilterRule', 'New-MalwareFilterRule', 'Set-MalwareFilterRule', 'Enable-MalwareFilterRule', 'Disable-MalwareFilterRule'), 'MalwareFilterPolicy'),
    Cmdlets('xtr', 'Transportregel', 'transportregel', 'Defender en Exchange', ['exo'], 'x', ('Get-TransportRule', 'New-TransportRule', 'Set-TransportRule'),
            aanuit=('Enable-TransportRule', 'Disable-TransportRule')),
    Labels(), LabelBeleid(),
    Cmdlets('pdlp', 'DLP-beleid', 'DLP-beleid', 'Purview', ['exo'], 'ipps', ('Get-DlpCompliancePolicy', 'New-DlpCompliancePolicy', 'Set-DlpCompliancePolicy'),
            ('Get-DlpComplianceRule', 'New-DlpComplianceRule', 'Set-DlpComplianceRule'), 'Policy', meer=True),
    Cmdlets('pret', 'Retentiebeleid', 'retentiebeleid', 'Purview', ['exo'], 'ipps',
            ('Get-RetentionCompliancePolicy', 'New-RetentionCompliancePolicy', 'Set-RetentionCompliancePolicy'),
            ('Get-RetentionComplianceRule', 'New-RetentionComplianceRule', 'Set-RetentionComplianceRule'), 'Policy', meer=True),
    Audit(),
    AuditBewaar('paur', 'Bewaartermijn auditlogboek', 'bewaarbeleid voor het auditlogboek', 'Purview', ['exo'], 'ipps',
                ('Get-UnifiedAuditLogRetentionPolicy', 'New-UnifiedAuditLogRetentionPolicy', 'Set-UnifiedAuditLogRetentionPolicy')),
]
SOORT: dict[str, Soort] = {s.key: s for s in _SOORTEN}
META = {s.key: (s.titel, s.product, s.lic, s.kort) for s in _SOORTEN}
GROEP.update({s.key: s.groep for s in _SOORTEN})


def volgorde(soort: str) -> int:
    return VOLGORDE.get(soort, 50)
