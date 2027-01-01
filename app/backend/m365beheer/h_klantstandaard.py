"""Standaardinrichting van Intune per klant (v2.137, 'std.', Microsoft 365 > Apparaten > Standaardinrichting).

Een klant met Business Premium (of een andere licentie met Intune) wordt in een keer ingericht volgens de standaard van Justdata, en bij een
bestaande klant zie je per onderdeel wat er al goed staat en wat er ontbreekt.

- `std.stand` leest alleen. Per onderdeel (`DELEN`) punten met: ok / mist / deels (geldt niet voor iedereen) / anders (een ander profiel zet het anders).
  Er wordt naar de INSTELLINGEN gekeken, niet naar namen: instellingencatalogus, beheersjablonen (ADMX), endpoint security (oud en nieuw) en de
  sjablonen voor versleuteling en Windows Hello tellen allemaal mee.
- `std.zet` zet per onderdeel een profiel neer met een naam die begint met 'Justdata - '. Wat er al stond en hetzelfde regelt, wordt vervangen als de beheerder
  dat kiest (h_klantvervang.py, standaard aan), zodat niets dubbel bestaat. Blijft een profiel bewust staan, dan slaat de app de instellingen daaruit over
  (twee profielen die elkaar tegenspreken leveren in Intune een conflict op). Nog een keer uitvoeren werkt de eigen profielen bij en maakt niets dubbel.
- Eerst een proefgroep kan: dan gelden apps en profielen alleen voor die groep; nog een keer voor alle computers zet de toewijzing om.
- Office: Business Premium bevat 'Apps for business' en dat luistert maar naar een klein deel van het Office-beleid. Daarom gaan OpenXML, automatisch
  aanmelden in Outlook en 'geen nieuwe Outlook' OOK mee in de installatie zelf (Office-XML, AppSettings), naast het beleid.
- Definitienamen gecontroleerd tegen een openbare kopie van de instellingencatalogus (test_klantstandaard.py). NIET getest met een echte klant.
"""
from __future__ import annotations

import base64
import logging
import re
import time

from . import h_klantdatto as D, h_klantvervang as V, klussen
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api
from .h_intune import BETA, INTUNE_APP, PAD, _groepnamen, _patch_conf, _probeer, in_app_add, in_mdm_set, in_restrict_set, in_whfb_set

log = logging.getLogger('m365beheer')
VOOR = 'Justdata - '
UITLEG = 'Gemaakt door Justdata beheer (Standaardinrichting). Niet handmatig aanpassen.'
CAT = BETA + '/deviceManagement/configurationPolicies'
APPS = BETA + '/deviceAppManagement/mobileApps'
AUTOPILOT = BETA + '/deviceManagement/windowsAutopilotDeploymentProfiles'
G = '#microsoft.graph.'
ALLE = {'kind': 'all_devices'}
FOXIT = 'XPFCG5NRKXQPKT'
AP_NAAM = 'Justdata Autopilot'   # zonder streepje: Intune weigert dat in een Autopilot-profiel, met alleen 'An error has occurred'
AP_GROEP = VOOR + 'Autopilot-computers'
NIEUW_GROEP = VOOR + 'Nieuwe computers'


# ---------------------------------------------------------------- de standaard
def R(tekst: str, did: str, kids: dict | None = None, gp: str = '', v: str = '_1') -> dict:
    """Een instelling: uitleg, definitie-id, waarde, onderliggende waarden {achtervoegsel: waarde} en de naam in een beheersjabloon."""
    return {'tekst': tekst, 'id': did, 'v': v, 'kids': kids or {}, 'gp': gp}


_D, _U = 'device_vendor_msft_policy_config_', 'user_vendor_msft_policy_config_'
_OD = _D + 'onedrivengscv2~policy~onedrivengsc_'
_KFM = _D + 'onedrivengscv2.updates~policy~onedrivengsc_kfmoptinnowizard'
_BL = 'device_vendor_msft_bitlocker_'

ONEDRIVE = [
    R('Automatisch aanmelden', _OD + 'silentaccountconfig', gp='Silently sign in users to the OneDrive sync app with their Windows credentials'),
    R('Bureaublad, Documenten en Afbeeldingen automatisch in OneDrive', _KFM,
      {'_kfmoptinnowizard_textbox': '{tenant}', '_kfmoptinnowizard_desktop_checkbox': '_1', '_kfmoptinnowizard_documents_checkbox': '_1',
       '_kfmoptinnowizard_pictures_checkbox': '_1', '_kfmoptinnowizard_dropdown': '_0'}, gp='Silently move Windows known folders to OneDrive'),
    R('Gebruiker kan de back-up van mappen niet uitzetten', _OD + 'kfmblockoptout', gp='Prevent users from redirecting their Windows known folders to their PC'),
    R('Bestanden op aanvraag (neemt geen schijfruimte in)', _OD + 'filesondemandenabled', gp='Use OneDrive Files On-Demand'),
]
_W = _U + 'word16v2~policy~l_microsoftofficeword~l_wordoptions~l_save_l_savewordfilesas'
_X = _U + 'excel16v2~policy~l_microsoftofficeexcel~l_exceloptions~l_save_l_saveexcelfilesas'
_P = _U + 'ppt16v2~policy~l_microsoftofficepowerpoint~l_powerpointoptions~l_save_l_savepowerpointfilesas'
OFFICE = [
    R('Outlook maakt het postvak zelf aan', _U + 'outlk16v2~policy~l_microsoftofficeoutlook~l_toolsaccounts~l_exchangesettings_l_automaticallyconfigureprofilebasedonactive',
      gp='Automatically configure profile based on Active Directory Primary SMTP address'),
    R('Outlook (klassiek) blijft: niet vanzelf naar de nieuwe Outlook',
      _U + 'outlk16v16~policy~l_microsoftofficeoutlook~l_outlookoptions~l_other_l_newoutlookautomigrationusersettingpolicy',
      {'_l_newoutlookautomigrationusersettingpolicyid': 2}),   # 2 = overzetten niet toegestaan (0 = gebruiker kiest zelf, 1 = toegestaan)
    R('Word bewaart als .docx', _W, {'_l_savewordfilesas3': '_'}),
    R('Excel bewaart als .xlsx', _X, {'_l_saveexcelfilesas1': '_51'}),
    R('PowerPoint bewaart als .pptx', _P, {'_l_savepowerpointfilesas1': '_27'}),
    R('Geen startvragen bij de eerste keer openen', _U + 'office16v2~policy~l_microsoftofficesystem~l_firstrun_l_disableofficefirstrun', gp='Disable Office First Run on application boot'),
    R('Geen privacyvragen bij de eerste keer openen', _U + 'office16v2~policy~l_microsoftofficesystem~l_privacy~l_trustcenter_l_disableoptinwizard', gp='Disable Opt-in Wizard on first run'),
]
_E = _D + 'microsoft_edge'
_Z = _E + '~policy~microsoft_edge~defaultsearchprovider_defaultsearchprovider'
EDGE = [
    R('Automatisch aanmelden met het werkaccount', _E + 'v78diff~policy~microsoft_edge_nonremovableprofileenabled',
      gp='Configure whether a user always has a default profile automatically signed in with their work or school account'),
    R('Aanmelden in Edge staat aan', _E + '~policy~microsoft_edge_browsersignin', {'_browsersignin': '_1'}, gp='Browser sign-in settings'),
    R('Synchroniseren staat altijd aan, zonder vraag', _E + 'v86~policy~microsoft_edge_forcesync', gp='Force synchronization of browser data and do not show the sync consent prompt'),
    R('Geen welkomstscherm', _E + 'v80diff~policy~microsoft_edge_hidefirstrunexperience', gp='Hide the First-run experience and splash screen'),
    R('Favorietenbalk is altijd te zien', _E + '~policy~microsoft_edge_favoritesbarenabled', gp='Enable favorites bar'),
    # Google overal (v2.137.1): vast ingesteld, dus niet terug te zetten naar Bing. De eerste vier horen bij elkaar; Edge negeert ze als er een ontbreekt.
    R('Zoeken gaat met een vaste zoekmachine', _Z + 'enabled', gp='Enable the default search provider'),
    R('Die zoekmachine is Google', _Z + 'name', {'_defaultsearchprovidername': '=Google'}),
    R('Zoeken in de adresbalk gaat naar Google', _Z + 'searchurl', {'_defaultsearchprovidersearchurl': '={google:baseURL}search?q={searchTerms}&ie={inputEncoding}'}),
    R('Zoeksuggesties komen van Google', _Z + 'suggesturl', {'_defaultsearchprovidersuggesturl': '={google:baseURL}complete/search?output=chrome&q={searchTerms}'}),
    R('Zoekvak op een nieuw tabblad gebruikt ook Google', _E + 'v85diff~policy~microsoft_edge~defaultsearchprovider_newtabpagesearchbox', {'_newtabpagesearchbox': '_redirect'}),
    R('Geen suggesties van Bing in de adresbalk', _E + 'v81diff~policy~microsoft_edge_addressbarmicrosoftsearchinbingproviderenabled', v='_0'),
    R('Geen zoeken met Bing in de zijbalk', _E + 'v110~policy~microsoft_edge_searchinsidebarenabled', {'_searchinsidebarenabled': '_2'}),
    R('Geen Bing-knop op afbeeldingen', _E + 'v95~policy~microsoft_edge_visualsearchenabled', v='_0'),
]
BITLOCKER = [
    R('Schijf wordt automatisch versleuteld', _BL + 'requiredeviceencryption'),
    R('Zonder vragen aan de gebruiker, ook zonder beheerdersrechten', _BL + 'allowwarningforotherdiskencryption', {'=' + _BL + 'allowstandarduserencryption': '_1'}, v='_0'),
    R('Geen pincode bij het opstarten (chip in de computer regelt het)', _BL + 'systemdrivesrequirestartupauthentication',
      {'_configuretpmpinkeyusagedropdown_name': '_0', '_configurepinusagedropdown_name': '_0', '_configuretpmusagedropdown_name': '_1',
       '_configurenontpmstartupkeyusage_name': '_0', '_configuretpmstartupkeyusagedropdown_name': '_0'}, gp='Require additional authentication at startup'),
    R('Herstelsleutel staat eerst in Entra, daarna pas versleutelen', _BL + 'systemdrivesrecoveryoptions',
      {'_oshiderecoverypage_name': '_1', '_osallowdra_name': '_0', '_osactivedirectorybackupdropdown_name': '_1', '_osrequireactivedirectorybackup_name': '_1',
       '_osactivedirectorybackup_name': '_1', '_osrecoverypasswordusagedropdown_name': '_1', '_osrecoverykeyusagedropdown_name': '_0'},
      gp='Choose how BitLocker-protected operating system drives can be recovered'),
    R('Sterke versleuteling (XTS-AES 256)', _BL + 'encryptionmethodbydrivetype',
      {'_encryptionmethodwithxtsrdvdropdown_name': '_4', '_encryptionmethodwithxtsfdvdropdown_name': '_7', '_encryptionmethodwithxtsosdropdown_name': '_7'}),
    R('Sleutel wordt na gebruik vanzelf vernieuwd', _BL + 'configurerecoverypasswordrotation'),
]
_HL = 'device_vendor_msft_passportforwork_{tenantid}'
HELLO = [
    R('Windows Hello instellen is verplicht', _HL + '_policies_usepassportforwork', v='_true'),
    R('Alleen met de beveiligingschip van de computer', _HL + '_policies_requiresecuritydevice', v='_true'),
    R('Pincode van minimaal 6 tekens', _HL + '_policies_pincomplexity_minimumpinlength', v='6'),
    R('Pincode vergeten? Zelf opnieuw instellen', _HL + '_policies_enablepinrecovery', v='_true'),
]
# endpoint security: sjabloon en per instelling (instellingssjabloon, waardesjabloon), zoals Intune die zelf verwacht
SJ_BITLOCKER = '46ddfc50-d10f-4867-b852-9434254b3bff_1'
SJ_HELLO = 'fcef01f2-439d-4c3f-9184-823fd6e97646_1'
SJ = {
    'systemdrivesrequirestartupauthentication': ('a5673a18-196d-49a0-a460-a8f35b807b45', 'f742e25d-2f09-41f7-9556-6af75960f42b'),
    'systemdrivesrecoveryoptions': ('5a350519-4bc6-4443-9c4b-6859a054ff83', '2a756c45-f135-442f-9c01-829a9c9b5407'),
    'encryptionmethodbydrivetype': ('d1625438-8db8-424f-b605-cf001b7a2f97', '7cd99564-6bd0-42c8-be6a-5d92c6c1faaf'),
    'requiredeviceencryption': ('20ec1f6e-0d7a-4b6f-9a4f-9ed33e69ce51', '86da5fa5-67cf-48d1-8215-8787a9900ae6'),
    'allowwarningforotherdiskencryption': ('e40531ee-2225-406b-b07b-1c17186c088c', '7d348597-0f2a-43db-9fad-8b55c4f89bfe'),
    'configurerecoverypasswordrotation': ('48c938a7-afa0-40ef-914f-40b5da5735b4', '48278072-3b30-48e9-b654-ad683fdb9aae'),
}
SJ_HELLO_GROEP = '0ece2bdc-57c1-4be9-93e9-ac9c395a9c94'
SJ_HELLO_CHIP = ('04df0c8b-5d87-494e-865e-6bfeef5a24a5', 'c36f290a-cac2-4a0b-96b8-596a75e4890d')
SJ_HELLO_PIN = 'b2cec844-c747-466e-ae20-92969da2a10c'

CATALOGUS = {'onedrive': ('OneDrive', ONEDRIVE, ''), 'officebeleid': ('Office en Outlook', OFFICE, ''), 'edgebeleid': ('Edge', EDGE, ''),
             'bitlocker': ('BitLocker', BITLOCKER, SJ_BITLOCKER), 'hello': ('Windows Hello', HELLO, SJ_HELLO)}

# sleutel, groep, titel, wat het doet, wat de gebruiker merkt
DELEN = [
    ('updates', 'Basis', 'Windows-updates', 'Updates komen vanzelf, buiten werktijd, volgens het patchbeheer van Justdata.', 'Af en toe een melding dat de computer opnieuw moet starten.'),
    ('autopilot', 'Basis', 'Inschrijving en Autopilot', 'Een nieuwe computer richt zichzelf in zodra de medewerker zich aanmeldt.', 'Alleen bij een nieuwe computer: inloggen, daarna gaat het vanzelf. Met het inrichtingsscherm wacht de medewerker tot alles klaar is, zonder kan hij direct beginnen.'),
    ('rmm', 'Basis', 'Datto RMM', 'Zet Datto RMM vanzelf op elke zakelijke computer, bij de juiste klant.', 'Niets: installeren gebeurt op de achtergrond.'),
    ('office', 'Apps', 'Microsoft 365 Apps', 'Word, Excel, PowerPoint, Outlook (klassiek), OneNote, Teams en Access, in het Nederlands.', 'Office staat er vanzelf op.'),
    ('foxit', 'Apps', 'Foxit PDF Reader', 'Uit de Microsoft Store; werkt zichzelf bij.', 'Een extra programma om pdf\'s te openen.'),
    ('edge', 'Apps', 'Microsoft Edge', 'De browser, altijd de nieuwste versie.', 'Niets: Edge staat meestal al op de computer.'),
    ('onedrive', 'Instellingen', 'OneDrive', 'Meldt zich zelf aan en bewaart Bureaublad, Documenten en Afbeeldingen veilig in de cloud.', 'Mappen verhuizen op de achtergrond naar OneDrive. Bij veel bestanden duurt dat even.'),
    ('officebeleid', 'Instellingen', 'Office en Outlook', 'Meldt zich zelf aan en bewaart bestanden altijd als .docx, .xlsx en .pptx.', 'Geen vragen meer bij de eerste keer openen.'),
    ('edgebeleid', 'Instellingen', 'Edge instellen', 'Aangemeld met het werkaccount, zoeken altijd met Google en de favorietenbalk in beeld.', 'Edge zoekt overal met Google in plaats van Bing. Dat staat vast.'),
    ('hello', 'Instellingen', 'Windows Hello', 'Inloggen met gezicht, vinger of pincode in plaats van steeds het wachtwoord.', 'Elke gebruiker stelt bij de eerstvolgende keer inloggen een pincode in.'),
    ('bitlocker', 'Instellingen', 'BitLocker', 'De schijf is versleuteld en de herstelsleutel staat in Entra. Je vindt hem terug bij Apparaten.', 'Niets: versleutelen gebeurt op de achtergrond.'),
]
TITEL = {k: t for k, _, t, _, _ in DELEN}


def staart(did: str) -> str:
    """Instelling herkennen, los van gebruiker/computer en de versie van het sjabloon ('...onedrivengscv6~policy~onedrivengsc_x' = 'onedrivengsc_x')."""
    s = str(did or '').lower()
    if 'recommended' in s:
        return ''
    if '~' in s:
        return s.split('~')[-1]
    return re.sub(r'^(device|user)_vendor_msft_', '', s)


def _kid(r: dict, k: str) -> str:
    return k[1:] if k.startswith('=') else r['id'] + k


# ---------------------------------------------------------------- wat staat er bij de klant
def _plat(inst: dict, uit: list) -> None:
    """Een instelling uit de catalogus plat maken: [(staart, waarde)]."""
    did = str(inst.get('settingDefinitionId') or '')
    kinderen = []
    if 'choiceSettingValue' in inst:
        v = inst.get('choiceSettingValue') or {}
        uit.append((staart(did), str(v.get('value') or '').lower().replace(did.lower(), '', 1)))
        kinderen = v.get('children') or []
    elif 'simpleSettingValue' in inst:
        uit.append((staart(did), str((inst.get('simpleSettingValue') or {}).get('value'))))
    for g in inst.get('groupSettingCollectionValue') or []:
        kinderen += g.get('children') or []
    for x in kinderen:
        _plat(x, uit)


_GP = {r['gp'].lower(): staart(r['id']) for _, lijst, _ in CATALOGUS.values() for r in lijst if r['gp']}


def _uit_sjabloon(p: dict) -> list:
    """Oude sjablonen: Endpoint Protection (BitLocker) en Identiteitsbescherming (Windows Hello)."""
    o, uit = str(p.get('@odata.type') or ''), []
    if o.endswith('windows10EndpointProtectionConfiguration'):
        if p.get('bitLockerEncryptDevice'):
            uit.append(('bitlocker_requiredeviceencryption', '_1'))
        if p.get('bitLockerDisableWarningForOtherDiskEncryption'):
            uit.append(('bitlocker_allowwarningforotherdiskencryption', '_0'))
        s = p.get('bitLockerSystemDrivePolicy') or {}
        if s.get('startupAuthenticationRequired'):
            pin = 'required' in (s.get('startupAuthenticationTpmPinUsage'), s.get('startupAuthenticationTpmPinAndKeyUsage'))
            uit.append(('bitlocker_systemdrivesrequirestartupauthentication', '_pin' if pin else '_1'))
        if (s.get('recoveryOptions') or {}).get('enableRecoveryInformationSaveToStore'):
            uit.append(('bitlocker_systemdrivesrecoveryoptions', '_1'))
        if s.get('encryptionMethod'):
            uit.append(('bitlocker_encryptionmethodbydrivetype', '_1'))
        if str(p.get('bitLockerRecoveryPasswordRotation') or '').startswith('enabled'):
            uit.append(('bitlocker_configurerecoverypasswordrotation', '_1'))
    elif o.endswith('windowsIdentityProtectionConfiguration'):
        b = 'passportforwork_{tenantid}_policies_'
        if p.get('windowsHelloForBusinessBlocked') is not None:
            uit.append((b + 'usepassportforwork', '_false' if p['windowsHelloForBusinessBlocked'] else '_true'))
        if p.get('securityDeviceRequired'):
            uit.append((b + 'requiresecuritydevice', '_true'))
        if p.get('pinMinimumLength'):
            uit.append((b + 'pincomplexity_minimumpinlength', str(p['pinMinimumLength'])))
        if p.get('pinRecoveryEnabled'):
            uit.append((b + 'enablepinrecovery', '_true'))
    return uit


def _voor(assignments: list, namen: dict) -> tuple[bool, str]:
    """(geldt voor iedereen, anders: voor welke groepen)."""
    g = []
    for a in assignments or []:
        t = a.get('target') or {}
        s = str(t.get('@odata.type') or '')
        if 'allDevices' in s or 'allLicensedUsers' in s:
            return True, ''
        if t.get('groupId') and 'exclusion' not in s:
            g.append(namen.get(t['groupId']) or 'een groep')
    return False, ', '.join(g)


def _gezet(c: Ctx, f: dict) -> dict:
    """{staart: [{v, kids, pol, pid, eigen, alle, groep}]} van alle toegewezen Windows-profielen; f['prof'] = elk profiel, ook wat nergens voor gebruikt wordt."""
    g, uit, taken = c.g, {}, {}
    for p in f['sc']:
        if 'windows' in str(p.get('platforms') or '').lower():
            taken['sc', p['id']] = (p.get('name') or '', p, f"{CAT}('{p['id']}')/settings?$top=1000")
    for p in f['gp']:
        taken['gp', p['id']] = (p.get('displayName') or '', p, f"{PAD['gp']}/{p['id']}/definitionValues?$expand=definition($select=id,displayName)")
    for p in f['intents']:
        taken['in', p['id']] = (p.get('displayName') or '', p, f"{BETA}/deviceManagement/intents/{p['id']}/settings")
    r = parallel({k: (lambda u=u: g.all(u)) for k, (_, _, u) in taken.items()}) if taken else {}

    def erbij(soort: str, lijst: list, naam: str, p: dict, ruw: list) -> None:
        alle, groep = _voor(p.get('assignments'), f['groepen']) if soort != 'in' else (bool(p.get('isAssigned')), '')
        f['prof'][soort, p['id']] = {'naam': naam, 'p': p, 'ruw': ruw, 'lijst': lijst, 'alle': alle, 'groep': groep}
        for s, v in lijst if alle or groep else []:
            if s:
                uit.setdefault(s, []).append({'v': v, 'kids': dict(lijst), 'pol': naam, 'pid': f"{soort}:{p['id']}", 'eigen': naam.startswith(VOOR), 'alle': alle, 'groep': groep})
    for (soort, pid), (naam, p, _) in taken.items():
        x = r.get((soort, pid))
        if not isinstance(x, list):
            if p.get('assignments') or p.get('isAssigned'):
                f['nietGelezen'].append(naam)
            log.info('Standaardinrichting: profiel %s niet te lezen: %s', soort, str(x)[:160])
            continue
        lijst: list = []
        if soort == 'sc':
            for s in x:
                _plat(s.get('settingInstance') or {}, lijst)
        elif soort == 'gp':
            lijst = [(_GP[n], '_1' if s.get('enabled') else '_0') for s in x if (n := str((s.get('definition') or {}).get('displayName') or '').lower()) in _GP]
        else:
            w = {str(s.get('definitionId') or '').split('_')[-1]: str(s.get('valueJson') or '').lower() for s in x}
            if w.get('bitLockerEncryptDevice') == 'true':
                lijst.append(('bitlocker_requiredeviceencryption', '_1'))
            if w.get('bitLockerDisableWarningForOtherDiskEncryption') == 'true':
                lijst.append(('bitlocker_allowwarningforotherdiskencryption', '_0'))
            if w.get('windowsHelloForBusinessBlocked') in ('true', 'false'):
                lijst.append(('passportforwork_{tenantid}_policies_usepassportforwork', '_false' if w['windowsHelloForBusinessBlocked'] == 'true' else '_true'))
        erbij(soort, lijst, naam, p, x)
    for p in f['dc']:
        erbij('dc', _uit_sjabloon(p), p.get('displayName') or '', p, [])
    return uit


_AANGEVULD: dict = {}   # klant -> wanneer de rechten voor het laatst zijn aangevuld


def _feiten(c: Ctx) -> dict:
    g = c.g
    taken = {
        'sku': lambda: g.all('/subscribedSkus'),
        'sc': lambda: g.all(CAT + '?$expand=assignments&$top=100'),
        'dc': lambda: g.all(BETA + '/deviceManagement/deviceConfigurations?$expand=assignments'),
        'gp': lambda: g.all(PAD['gp'] + '?$expand=assignments'),
        'intents': lambda: g.all(BETA + '/deviceManagement/intents'),
        'apps': lambda: g.all(APPS + '?$expand=assignments&$top=500'),
        'conf': lambda: g.all(BETA + '/deviceManagement/deviceEnrollmentConfigurations?$expand=assignments&$top=100'),
        'mdm': lambda: g.get(f'{BETA}/policies/mobileDeviceManagementPolicies?$expand=includedGroups').get('value') or [],
        'ap': lambda: g.all(AUTOPILOT + '?$expand=assignments'),
        'join': lambda: g.get(BETA + '/policies/deviceRegistrationPolicy'),
        'dev': lambda: g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,azureADDeviceId,isEncrypted,managedDeviceOwnerType"),
        'scripts': lambda: D.lezen(c),
        'datto': lambda: D.sites(c.t.id, c.t.naam),
        'keys': lambda: g.all('/informationProtection/bitlocker/recoveryKeys?$select=deviceId'),
    }
    r = parallel(taken)
    recht = [k for k, v in r.items() if isinstance(v, ApiFout) and v.status in (401, 403) and 'scope' in str(v).lower()]   # de app mist een recht, niet de beheerder
    thuis = c.t.id == c.staat.auth.home_tenant
    if recht and not thuis and time.time() - _AANGEVULD.get(c.t.id, 0) > 600:   # nieuw recht in deze versie: bij de klant aanvullen en dat deel opnieuw lezen
        _AANGEVULD[c.t.id] = time.time()
        log.info('Standaardinrichting bij %s: recht ontbreekt (%s), koppeling: %s', c.t.naam, ', '.join(recht), c.t.rechten_nu())
        c.staat.auth.vergeet(c.t.id)
        r.update(parallel({k: taken[k] for k in recht}))
        recht = [k for k in recht if isinstance(r[k], ApiFout)]
    for k in ('sc', 'dc', 'apps', 'conf'):   # zonder deze is er geen eerlijk oordeel te geven
        if isinstance(r[k], Exception):
            raise r[k]
    f = {k: (v if not isinstance(v, Exception) else ([] if k not in ('join',) else {})) for k, v in r.items()}
    f['fouten'] = {k: str(v)[:200] for k, v in r.items() if isinstance(v, Exception)}
    f['recht'] = recht
    for k in recht:
        f['fouten'][k] = 'De app mist hier nog een recht. ' + ('Bovenaan dit scherm kan het worden bijgewerkt.' if thuis else 'Meestal is dat binnen een paar minuten vanzelf aangevuld; vernieuw daarna dit scherm.')
    f['nietGelezen'] = []
    f['groepen'] = _groepnamen(c, {(a.get('target') or {}).get('groupId') for k in ('sc', 'dc', 'gp', 'apps', 'ap', 'scripts') for p in f[k] for a in p.get('assignments') or []})
    f['tenant'], f['prof'], f['bewust'] = c.t.id, {}, V.behouden(c.t.id)
    f['gezet'] = _gezet(c, f)
    f['kand'] = V.kandidaten(c, f)
    return f


# ---------------------------------------------------------------- beoordelen
def _punt(tekst: str, s: str, uitleg: str = '', pid: str = '') -> dict:
    return {'text': tekst, 's': s, 'why': uitleg, 'pid': pid}


def _goed(r: dict, rij: dict, tenant: str) -> bool:
    def gelijk(wil: str, v: str) -> bool:
        if str(wil).startswith('='):
            return v.strip().lower() == wil[1:].lower()
        return v.strip('{}').lower() in (tenant.lower(), '%organizationid%') if wil == '{tenant}' else v == str(wil)
    if r['v'].isdigit():   # minimumlengte: langer mag ook
        return rij['v'].isdigit() and int(rij['v']) >= int(r['v'])
    if rij['v'] != r['v']:
        return False
    return all(gelijk(wil, rij['kids'][staart(_kid(r, k))]) for k, wil in r['kids'].items() if staart(_kid(r, k)) in rij['kids'])


def _oordeel(r: dict, f: dict) -> dict:
    rijen = f['gezet'].get(staart(r['id'])) or []
    fout = next((x for x in rijen if not x['eigen'] and not _goed(r, x, f['tenant'])), None)
    if fout:
        return _punt(r['tekst'], 'anders', f"{'Bewust anders' if fout['pid'] in f['bewust'] else 'Staat anders'} in het profiel '{fout['pol']}'", fout['pid'])
    goed = [x for x in rijen if _goed(r, x, f['tenant'])]
    vol = next((x for x in goed if x['alle']), None)
    if vol:
        return _punt(r['tekst'], 'ok', '' if vol['eigen'] else f"Via '{vol['pol']}'")
    if goed:
        return _punt(r['tekst'], 'deels', f"Geldt alleen voor {goed[0]['groep'] or 'een deel'}")
    return _punt(r['tekst'], 'mist')


def _dubbel(sets: list, f: dict) -> dict | None:
    """sets = per instelling wie hem regelt [(id, naam, voor iedereen)]. Meer dan een, terwijl er een voor iedereen geldt = dubbel. Bewust gehouden telt niet mee."""
    namen = {}
    for rij in sets:
        over = {i: n for i, n, _ in rij if i not in f['bewust']}
        if len(over) > 1 and any(a for _, _, a in rij):
            namen.update(over)
    return _punt('Alles staat op één plek', 'dubbel', 'Nu dubbel geregeld: ' + ', '.join(f"'{n}'" for n in dict.fromkeys(namen.values()))) if namen else None


def _windows_beperking(f: dict) -> dict | None:
    for x in f['conf']:
        if x.get('priority'):
            continue
        o = str(x.get('@odata.type') or '')
        if o.endswith('deviceEnrollmentPlatformRestrictionsConfiguration'):
            return {'id': x['id'], 'odata': o, 'field': 'windowsRestriction', 'v': x.get('windowsRestriction') or {}}
        if o.endswith('deviceEnrollmentPlatformRestrictionConfiguration') and str(x.get('platformType') or '').lower() == 'windows':
            return {'id': x['id'], 'odata': o, 'field': 'platformRestriction', 'v': x.get('platformRestriction') or {}}
    return None


def _standaard_conf(f: dict, soort: str) -> dict | None:
    l = [x for x in f['conf'] if str(x.get('@odata.type') or '').endswith(soort)]
    return next((x for x in l if not x.get('priority')), None) or (l[0] if l else None)


def _autopilot(f: dict) -> list[dict]:
    uit = []
    mdm = next((x for x in f['mdm'] if x.get('id') == INTUNE_APP), None)
    bereik = (mdm or {}).get('appliesTo') or 'none'
    if 'mdm' in f['fouten']:
        uit.append(_punt('Computers komen vanzelf in Intune', 'onbekend', 'Niet te lezen: ' + f['fouten']['mdm'][:120]))
    else:
        groepen = ', '.join(str(x.get('displayName') or '') for x in (mdm or {}).get('includedGroups') or [])
        uit.append(_punt('Computers komen vanzelf in Intune', {'all': 'ok', 'selected': 'deels'}.get(bereik, 'mist'),
                         f'Alleen voor {groepen or "gekozen groepen"}' if bereik == 'selected' else ''))
    w = _windows_beperking(f)
    if w:
        uit.append(_punt('Windows mag zich inschrijven', 'mist' if w['v'].get('platformBlocked') else 'ok'))
    sleutel = (f['join'].get('azureADJoin') or {}) if isinstance(f['join'], dict) else {}
    soort = str((sleutel.get('allowedToJoin') or {}).get('@odata.type') or '')
    if soort.endswith('noDeviceRegistrationMembership'):
        uit.append(_punt('Gebruikers mogen een computer koppelen aan Entra', 'anders', 'Staat uit in Entra (Apparaten > Apparaatinstellingen). Zet dat daar aan.'))
    if 'ap' in f['fouten']:
        uit.append(_punt('Autopilot-profiel', 'onbekend', 'Niet te lezen: ' + f['fouten']['ap'][:120]))
    else:
        oordeel = [(_voor(p.get('assignments'), f['groepen']), p) for p in f['ap']]
        vol = next((p for (a, _), p in oordeel if a), None)
        deel = next(((g, p) for (_, g), p in oordeel if g), None)
        if vol:
            uit.append(_punt('Autopilot-profiel voor alle computers', 'ok', '' if vol.get('displayName') == AP_NAAM else f"Via '{vol.get('displayName')}'"))
        elif deel:
            automatisch = deel[0] == AP_GROEP
            uit.append(_punt('Autopilot-profiel voor alle computers', 'ok' if automatisch else 'deels', '' if automatisch else f"'{deel[1].get('displayName')}' geldt alleen voor {deel[0]}"))
        else:
            uit.append(_punt('Autopilot-profiel voor alle computers', 'mist'))
        p = D.profiel(f)
        if not D.domein(p):
            sj = (p or {}).get('deviceNameTemplate') or ''
            uit.append(_punt('Nieuwe computers krijgen een herkenbare naam', 'ok' if sj else 'mist', f'Volgens {sj}' if sj else 'Nu kiest Windows zelf, zoals DESKTOP-4F7K2LQ' if p else ''))
    if 'conf' not in f['fouten']:   # een keuze per klant (v2.164.3): met of zonder scherm is allebei goed
        uit.append(_punt('Inrichtingsscherm bij een nieuwe computer', 'ok', 'Staat aan: de medewerker wacht tot alles klaar is' if _scherm(f)
                         else 'Staat uit: de medewerker kan direct beginnen, de rest komt vanzelf op de achtergrond'))
    return uit


def _schermen(f: dict) -> list[dict]:
    return [x for x in f['conf'] if str(x.get('@odata.type') or '').endswith('windows10EnrollmentCompletionPageConfiguration')]


def _scherm(f: dict) -> bool:
    return any(x.get('showInstallationProgress') for x in _schermen(f))


def _scherm_zet(c: Ctx, f: dict, aan: bool) -> bool:
    """Het scherm met de voortgang (inschrijvingsstatuspagina) aan of uit. Uit = overal uit, anders ziet een deel van de medewerkers het toch."""
    if 'conf' in f['fouten']:
        raise ApiFout('Het inrichtingsscherm is niet te lezen: ' + f['fouten']['conf'][:160])
    if aan == _scherm(f):
        return False
    soort = 'windows10EnrollmentCompletionPageConfiguration'
    if not aan:
        for x in _schermen(f):
            if x.get('showInstallationProgress'):
                _patch_conf(c, x['id'], G + soort, {'showInstallationProgress': False})
        return True
    s = _standaard_conf(f, soort)
    if not s:
        raise ApiFout('Intune kent bij deze klant geen inrichtingsscherm.')
    _patch_conf(c, s['id'], G + soort, {
        'showInstallationProgress': True, 'allowLogCollectionOnInstallFailure': True, 'allowDeviceResetOnInstallFailure': True, 'allowDeviceUseOnInstallFailure': True,
        'blockDeviceSetupRetryByUser': False, 'installProgressTimeoutInMinutes': 60, 'trackInstallProgressForAutopilotOnly': True,
        'customErrorMessage': 'Het klaarzetten lukte niet helemaal. Probeer het opnieuw of neem contact op met Justdata.'})
    return True


def _app_van(f: dict, sleutel: str) -> list[dict]:
    if sleutel == 'rmm':
        return [a for a in f['apps'] if D.is_app(a)]

    def past(a: dict) -> bool:
        o, n = str(a.get('@odata.type') or ''), str(a.get('displayName') or '').lower()
        if not o.lower().startswith((G + 'win', G + 'officesuite', G + 'microsoftstore')):
            return False
        if sleutel == 'office':
            return o.endswith('officeSuiteApp') or bool(re.search(r'(microsoft|office) 365.*(apps|office)|microsoft 365 apps|office 365', n)) and 'verwijder' not in n and 'uninstall' not in n and 'remove' not in n
        if sleutel == 'foxit':
            return a.get('packageIdentifier') == FOXIT or 'foxit' in n and 'editor' not in n
        return o.endswith('windowsMicrosoftEdgeApp') or bool(re.fullmatch(r'microsoft edge.*', n)) and 'webview' not in n
    return [a for a in f['apps'] if past(a)]


def _app_oordeel(f: dict, sleutel: str) -> list[dict]:
    apps = _app_van(f, sleutel)
    weg = next((a for a in apps if V.verwijdert(a)), None)
    if weg:
        return [_punt('Staat vanzelf op elke computer', 'anders', f"'{weg.get('displayName')}' verwijdert deze app nu juist van computers", 'app:' + weg['id'])]
    beste = ('mist', '')
    for a in apps:
        alle, groep = _voor([x for x in a.get('assignments') or [] if x.get('intent') == 'required'], f['groepen'])
        if alle:
            beste = ('ok', '' if UITLEG in str(a.get('description') or '') else f"Via '{a.get('displayName')}'")
            break
        if groep:
            beste = ('ok', 'Voor computers die vanaf nu via Autopilot binnenkomen') if groep == NIEUW_GROEP else ('deels', f'Alleen voor {groep}')
        elif beste[0] == 'mist':
            beste = ('mist', 'De app staat klaar, maar wordt niet vanzelf geïnstalleerd')
    uit = [_punt('Staat vanzelf op elke computer', *beste)]
    in_gebruik = [a for a in apps if any(x.get('intent') == 'required' for x in a.get('assignments') or [])]
    if sleutel == 'office':
        for a in in_gebruik:
            mis = V.office_mist(a, f['sku'])
            if mis:
                uit.append(_punt('Alle Office-programma\'s, met de klassieke Outlook', 'anders', f"'{a.get('displayName')}': {mis}", 'app:' + a['id']))
    else:
        for a in in_gebruik:
            if not V.app_goed(a, sleutel, f['sku']):
                uit.append(_punt('Werkt zichzelf altijd bij', 'anders', f"'{a.get('displayName')}' is een eigen pakket en blijft op die versie staan", 'app:' + a['id']))
    d = _dubbel([[('app:' + a['id'], a.get('displayName') or '', _voor([x for x in a['assignments'] if x.get('intent') == 'required'], f['groepen'])[0]) for a in in_gebruik]], f)
    return uit + ([d] if d else [])


def _updates(c: Ctx, f: dict) -> list[dict]:
    from . import h_wubeheer as B
    tekst = 'Updates zijn geregeld voor elke computer'
    try:
        o = B._org(c.t.id)
    except Exception:  # noqa: BLE001   (cijfers nog niet opgehaald, of nog geen computers)
        o = None
    if o and o['devices']:
        geen = [d for d in o['devices'] if d['beheer'] == 'geen']
        if geen:
            return [_punt(tekst, 'mist' if len(geen) == len(o['devices']) else 'deels', f"{B._pl(len(geen))} zonder patchbeheer")]
        return [_punt(tekst, 'ok', 'Via ' + ' en '.join(sorted({{'datto': 'Datto RMM', 'lokaal': 'Datto RMM', 'intune': 'Intune'}.get(d['beheer'], 'eigen beheer') for d in o['devices']})))]
    ringen = B.bronnen(c.g, f['dc'])
    for x in ringen:
        if x['all']:
            return [_punt(tekst, 'anders' if x['paused'] else 'ok', f"De updates staan op pauze in '{x['name']}'" if x['paused'] else '' if x['name'] == B.NAAM else f"Via '{x['name']}'")]
    return [_punt(tekst, 'deels' if ringen else 'mist', f"'{ringen[0]['name']}' geldt niet voor iedereen" if ringen else '')]


def _punten(c: Ctx, f: dict, sleutel: str) -> list[dict]:
    if sleutel in CATALOGUS:
        uit = [_oordeel(r, f) for r in CATALOGUS[sleutel][1]]
        if sleutel == 'hello':
            w = _standaard_conf(f, 'deviceEnrollmentWindowsHelloForBusinessConfiguration')
            if w:
                uit.insert(0, _punt('Wordt gevraagd bij een nieuwe computer', 'ok' if w.get('state') == 'enabled' else 'mist'))
        d = _dubbel([[(x['pid'], x['pol'], x['alle']) for x in f['gezet'].get(staart(r['id'])) or []] for r in CATALOGUS[sleutel][1]], f)
        return uit + ([d] if d else [])
    if sleutel == 'autopilot':
        return _autopilot(f)
    if sleutel == 'rmm':
        return D.oordeel(f)
    if sleutel == 'updates':
        from .h_wubeheer import NAAM as ring, _is_ring
        uit, r = _updates(c, f), [p for p in f['dc'] if _is_ring(p) and p.get('assignments')]
        d = _dubbel([[('dc:' + p['id'], p.get('displayName') or '', True) for p in r]], f) if any(p.get('displayName') == ring for p in r) else None
        return uit + ([d] if d else [])
    return _app_oordeel(f, sleutel)


def _samen(p: list[dict]) -> str:
    s = {x['s'] for x in p}
    if s <= {'ok'}:
        return 'ok'
    if s & {'mist', 'deels', 'dubbel'}:
        return 'mist' if not s & {'ok', 'deels', 'anders', 'dubbel'} else 'deels'
    return 'anders' if 'anders' in s else 'onbekend'


def _sleutels(f: dict) -> dict:
    """Versleuteling en herstelsleutels: hoeveel computers staan er goed voor."""
    dev = [d for d in f['dev'] if str(d.get('managedDeviceOwnerType') or '').lower() != 'personal']
    met = {str(k.get('deviceId') or '').lower() for k in f['keys']}
    dicht = [d for d in dev if d.get('isEncrypted')]
    zonder = [d for d in dicht if str(d.get('azureADDeviceId') or '').lower() not in met] if 'keys' not in f['fouten'] else []
    return {'total': len(dev), 'encrypted': len(dicht), 'noKey': [{'id': d['id'], 'name': d.get('deviceName') or ''} for d in zonder], 'readable': 'keys' not in f['fouten']}


def _licentie(skus: list) -> dict:
    from .h_wubeheer import heeft_intune
    aan = [s for s in skus if s.get('capabilityStatus') in ('Enabled', 'Warning')]
    bp = [s for s in aan if str(s.get('skuPartNumber') or '').upper() == 'SPB' or 'BUSINESS_PREMIUM' in str(s.get('skuPartNumber') or '').upper() and not str(s.get('skuPartNumber')).upper().startswith('O365')]
    return {'intune': heeft_intune(skus), 'premium': bool(bp), 'seats': sum((s.get('prepaidUnits') or {}).get('enabled') or 0 for s in bp), 'used': sum(s.get('consumedUnits') or 0 for s in bp)}


def product(skus: list) -> str:
    """Welke Office hoort bij de licentie; met de verkeerde kan Office niet geactiveerd worden."""
    plannen = {str(p.get('servicePlanName') or '').upper() for s in skus if s.get('capabilityStatus') in ('Enabled', 'Warning') for p in s.get('servicePlans') or []}
    return 'O365BusinessRetail' if 'OFFICE_BUSINESS' in plannen or 'OFFICESUBSCRIPTION' not in plannen else 'O365ProPlusRetail'


def _stand(c: Ctx) -> dict:
    sku = c.g.all('/subscribedSkus')
    lic = _licentie(sku)
    if not lic['intune']:
        return {'license': lic, 'parts': [], 'devices': 0}
    f = _feiten(c)
    delen = []
    for k, groep, titel, wat, merkt in DELEN:
        if k == 'rmm' and not f['datto'] and 'datto' not in f['fouten']:   # neemt Datto RMM niet af
            continue
        try:
            p = _punten(c, f, k)
        except Exception as e:  # noqa: BLE001   een onderdeel dat niet te lezen is houdt de rest niet tegen
            log.warning('Standaardinrichting %s: %s', k, e)
            p = [_punt('Kon niet worden gecontroleerd', 'onbekend', str(e)[:160])]
        kan = {x['id'] for x in f['kand'] if k in x['covers'] and not x['chosen']}
        delen.append({'key': k, 'group': groep, 'title': titel, 'what': wat, 'notice': merkt, 'state': _samen(p), 'points': p, 'todo': sum(x['s'] in ('mist', 'deels', 'dubbel') or x['s'] == 'anders' and x['pid'] in kan for x in p)})
    from .rechten import is_directie
    return {'license': lic, 'parts': delen, 'devices': len([d for d in f['dev'] if str(d.get('managedDeviceOwnerType') or '').lower() != 'personal']), 'bitlocker': _sleutels(f),
            'datto': f['datto'], 'names': D.namen_stand(c, f), 'unread': f['nietGelezen'], 'rights': bool(f['recht']) and c.t.id == c.staat.auth.home_tenant, 'existing': f['kand'], 'screen': _scherm(f), 'mayUpdates': is_directie(c.staat)}


@api('std.stand')
def std_stand(c: Ctx, b: dict) -> dict:
    """Alleen lezen: per onderdeel wat er goed staat en wat er ontbreekt."""
    return _probeer(c, lambda: c.t.cache('std.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


# ---------------------------------------------------------------- maken
def _nog_eens(fn, keer: int = 6):
    """Een net gemaakte groep, app of profiel is bij Microsoft soms pas na enkele seconden overal bekend."""
    for i in range(keer):
        try:
            return fn()
        except ApiFout as e:
            if i == keer - 1 or e.status not in (400, 404, 409, 500):
                raise
            time.sleep(2 + 2 * i)


def _doel(d: dict) -> dict:
    return {'@odata.type': G + 'allDevicesAssignmentTarget'} if d['kind'] == 'all_devices' else {'@odata.type': G + 'groupAssignmentTarget', 'groupId': d['groupId']}


def _sj(soort: str, sid: str | None) -> dict:
    """Verwijzing naar het sjabloon (endpoint security eist die, de gewone catalogus heeft hem niet)."""
    if not sid:
        return {}
    if soort == 'i':
        return {'settingInstanceTemplateReference': {'settingInstanceTemplateId': sid}}
    return {'settingValueTemplateReference': {'settingValueTemplateId': sid, 'useTemplateDefault': False}}


def _keuze(did: str, v: str, kids: list | None = None, isj: str | None = None, vsj: str | None = None) -> dict:
    return {'@odata.type': G + 'deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': did, **_sj('i', isj),
            'choiceSettingValue': {'@odata.type': G + 'deviceManagementConfigurationChoiceSettingValue', 'value': did + v, 'children': kids or [], **_sj('v', vsj)}}


def _tekst(did: str, v: str) -> dict:
    return {'@odata.type': G + 'deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': did,
            'simpleSettingValue': {'@odata.type': G + 'deviceManagementConfigurationStringSettingValue', 'value': v}}


def _getal(did: str, v: int, vsj: str | None = None) -> dict:
    return {'@odata.type': G + 'deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': did,
            'simpleSettingValue': {'@odata.type': G + 'deviceManagementConfigurationIntegerSettingValue', 'value': v, **_sj('v', vsj)}}


def _inst(r: dict, tenant: str) -> dict:
    kids = [_tekst(_kid(r, k), tenant) if v == '{tenant}' else _tekst(_kid(r, k), v[1:]) if str(v).startswith('=') else _getal(_kid(r, k), v) if isinstance(v, int) else _keuze(_kid(r, k), v) for k, v in r['kids'].items()]
    isj, vsj = SJ.get(r['id'].replace(_BL, ''), (None, None)) if r['id'].startswith(_BL) else (None, None)
    return _keuze(r['id'], r['v'], kids, isj, vsj)


def _hello_inst(regels: list) -> list[dict]:
    kids = []
    for r in regels:
        if r['v'].isdigit():
            kids.append(_getal(r['id'], int(r['v']), SJ_HELLO_PIN))
        else:
            kids.append(_keuze(r['id'], r['v'], None, *(SJ_HELLO_CHIP if r['id'].endswith('requiresecuritydevice') else (None, None))))
    return [{'@odata.type': G + 'deviceManagementConfigurationGroupSettingCollectionInstance', 'settingDefinitionId': _HL, **_sj('i', SJ_HELLO_GROEP),
             'groupSettingCollectionValue': [{'@odata.type': G + 'deviceManagementConfigurationGroupSettingValue', 'children': kids}]}]


def _body(sleutel: str, regels: list, tenant: str) -> dict:
    naam, _, sj = CATALOGUS[sleutel]
    inst = _hello_inst(regels) if sleutel == 'hello' else [_inst(r, tenant) for r in regels]
    b = {'name': VOOR + naam, 'description': UITLEG, 'platforms': 'windows10', 'technologies': 'mdm', 'roleScopeTagIds': ['0'],
         'settings': [{'@odata.type': G + 'deviceManagementConfigurationSetting', 'settingInstance': x} for x in inst]}
    if sj:
        b['templateReference'] = {'templateId': sj}
    return b


def _elders(r: dict, f: dict) -> bool:
    """Al geregeld voor iedereen, of juist anders gezet, in een profiel dat niet van de app is: dan blijft de app eraf."""
    return any(not x['eigen'] and (x['alle'] or not _goed(r, x, f['tenant'])) for x in f['gezet'].get(staart(r['id'])) or [])


def _profiel(c: Ctx, f: dict, sleutel: str, doel: dict) -> str:
    regels = [r for r in CATALOGUS[sleutel][1] if not _elders(r, f)]
    naam = VOOR + CATALOGUS[sleutel][0]
    oud = next((p for p in f['sc'] if p.get('name') == naam), None)
    if not regels:
        if oud and doel['kind'] == 'all_devices':   # alles zit in een profiel dat bewust blijft: dan is het eigen profiel dubbel
            c.g.delete(f"{CAT}/{oud['id']}")
        return 'Alles is al geregeld in bestaande profielen.'
    body = _body(sleutel, regels, f['tenant'])
    if oud:
        c.g.req('PUT', f"{CAT}/{oud['id']}", body)
        pid = oud['id']
    else:
        pid = c.g.post(CAT, body)['id']
    try:
        _nog_eens(lambda: c.g.post(f'{CAT}/{pid}/assign', {'assignments': [{'target': _doel(doel)}]}))
    except ApiFout:
        if not oud:   # niets half achterlaten
            c.g.delete(f'{CAT}/{pid}')
        raise
    over = len(CATALOGUS[sleutel][1]) - len(regels)
    c.L(f"Intune-profiel '{naam}' {'bijgewerkt' if oud else 'aangemaakt'} ({len(regels)} instellingen).")
    return f"{len(regels)} instelling{'' if len(regels) == 1 else 'en'} {'bijgewerkt' if oud else 'ingesteld'}" + (f', {over} stond{"" if over == 1 else "en"} al in een ander profiel' if over else '') + '.'


# ---------------------------------------------------------------- apps
def office_xml(prod: str) -> str:
    """Office in het Nederlands, 64-bit, met de klassieke Outlook; voorkeuren gaan mee omdat Apps for business weinig beleid volgt."""
    k = 'software\\microsoft\\office\\16.0\\'
    keuzes = [('excel\\options', 'defaultformat', '51', 'REG_DWORD', 'excel16', 'L_SaveExcelfilesas'), ('powerpoint\\options', 'defaultformat', '27', 'REG_DWORD', 'ppt16', 'L_SavePowerPointfilesas'),
              ('word\\options', 'defaultformat', '', 'REG_SZ', 'word16', 'L_SaveWordfilesas'), ('common\\general', 'shownfilefmtprompt', '1', 'REG_DWORD', 'office16', 'L_DisableFileFormatPrompt'),
              ('outlook\\autodiscover', 'zeroconfigexchange', '1', 'REG_DWORD', 'outlk16', 'L_AutomaticallyConfigureProfileBasedOnActive'),
              ('outlook\\preferences', 'newoutlookmigrationusersetting', '0', 'REG_DWORD', 'outlk16', 'L_NewOutlookMigrationUserSetting')]
    regels = ''.join(f'<User Key="{k}{p}" Name="{n}" Value="{v}" Type="{t}" App="{a}" Id="{i}" />' for p, n, v, t, a, i in keuzes)
    weg = ''.join(f'<ExcludeApp ID="{x}" />' for x in ('Groove', 'Lync', 'OutlookForWindows', 'Publisher'))
    return (f'<Configuration><Add OfficeClientEdition="64" Channel="Current"><Product ID="{prod}"><Language ID="nl-nl" />{weg}</Product></Add>'
            '<Property Name="SharedComputerLicensing" Value="0" /><Property Name="FORCEAPPSHUTDOWN" Value="FALSE" /><Updates Enabled="TRUE" /><RemoveMSI />'
            f'<AppSettings>{regels}</AppSettings><Display Level="None" AcceptEULA="TRUE" /></Configuration>')


def _office_maken(c: Ctx, f: dict) -> str:
    prod = product(f['sku'])
    basis = {'@odata.type': G + 'officeSuiteApp', 'displayName': 'Microsoft 365 Apps voor Windows', 'publisher': 'Microsoft', 'isFeatured': False,
             'description': 'Word, Excel, PowerPoint, Outlook (klassiek), OneNote, Teams en Access. ' + UITLEG}
    try:
        app = c.g.post(APPS, {**basis, 'autoAcceptEula': True, 'officeConfigurationXml': base64.b64encode(office_xml(prod).encode('utf-8')).decode('ascii')})
    except ApiFout as e:
        if e.status != 400:
            raise
        log.info('Standaardinrichting: Office met XML geweigerd (%s), nu met losse velden', str(e)[:200])
        app = c.g.post(APPS, {**basis, 'productIds': [prod[0].lower() + prod[1:]], 'officePlatformArchitecture': 'x64', 'updateChannel': 'current', 'autoAcceptEula': True, 'useSharedComputerActivation': False,
                              'localesToInstall': ['nl-nl'], 'officeSuiteAppDefaultFileFormat': 'officeOpenXMLFormat', 'shouldUninstallOlderVersionsOfOffice': True, 'installProgressDisplayLevel': 'none',
                              'excludedApps': {'groove': True, 'infoPath': True, 'sharePointDesigner': True, 'lync': True, 'publisher': True, 'bing': True, 'visio': False, 'access': False, 'teams': False,
                                               'oneDrive': False, 'outlook': False, 'word': False, 'excel': False, 'powerPoint': False, 'oneNote': False}})
    return app['id']


def _groep_op_regel(c: Ctx, naam: str, regel: str) -> str:
    """Groep die zichzelf vult op een kenmerk van de computer."""
    best = c.g.all(f"/groups?$filter=displayName eq '{naam}'&$select=id,displayName,membershipRule")
    if best:
        return best[0]['id']
    return c.g.post('/groups', {'displayName': naam, 'description': UITLEG, 'mailNickname': re.sub(r'[^A-Za-z0-9]', '', naam)[:60], 'mailEnabled': False, 'securityEnabled': True,
                                'groupTypes': ['DynamicMembership'], 'membershipRule': regel, 'membershipRuleProcessingState': 'On'})['id']


def _app(c: Ctx, f: dict, sleutel: str, doel: dict) -> str:
    apps = [a for a in _app_van(f, sleutel) if 'app:' + a['id'] not in f['weg']]
    tegen = next((a for a in apps if V.verwijdert(a)), None)
    if tegen:
        raise ApiFout(f"'{tegen.get('displayName')}' verwijdert deze app nu juist van computers. Kies daar Vervangen, of pas hem aan bij Apps.")
    a = V.beste_app(f, sleutel, apps) or next((x for x in apps if any(t.get('intent') == 'required' for t in x.get('assignments') or [])), None) or (apps[0] if apps else None)
    nieuw = not a
    if nieuw:
        aid = (_office_maken(c, f) if sleutel == 'office' else
               in_app_add(c, {'kind': 'edge'} if sleutel == 'edge' else {'kind': 'store', 'packageId': FOXIT, 'name': 'Foxit PDF Reader', 'publisher': 'Foxit Software Inc.', 'description': 'Foxit PDF Reader. ' + UITLEG})['id'])
        al = []
    else:
        aid, al = a['id'], a.get('assignments') or []
    wil = _doel(doel)
    # bestaande toewijzingen blijven staan; alleen dezelfde doelgroep wordt 'verplicht', en de proefgroep vervalt als het nu voor iedereen is
    houd = [{'@odata.type': G + 'mobileAppAssignment', **{k: t[k] for k in ('intent', 'target', 'settings') if t.get(k) is not None}} for t in al
            if (t.get('target') or {}).get('@odata.type') != wil['@odata.type'] or (t.get('target') or {}).get('groupId') != wil.get('groupId')]
    houd.append({'@odata.type': G + 'mobileAppAssignment', 'intent': 'required', 'target': wil})
    try:
        _nog_eens(lambda: c.g.post(f'{APPS}/{aid}/assign', {'mobileAppAssignments': houd}), 9)
    except ApiFout:
        if nieuw:
            c.g.delete(f'{APPS}/{aid}')
        raise
    c.L(f"App '{TITEL[sleutel]}' {'toegevoegd en ' if nieuw else ''}toegewezen.")
    return ('Toegevoegd; wordt' if nieuw else 'Wordt nu') + ' vanzelf geïnstalleerd.'


# ---------------------------------------------------------------- inschrijving, Hello en updates
def _autopilot_zet(c: Ctx, f: dict, sjabloon: str, beheerder: bool, scherm: bool | None = None) -> str:
    gedaan = []
    mdm = next((x for x in f['mdm'] if x.get('id') == INTUNE_APP), None)
    if 'mdm' not in f['fouten'] and (mdm or {}).get('appliesTo') != 'all':
        in_mdm_set(c, {'appliesTo': 'all'})
        gedaan.append('automatisch inschrijven aan')
    w = _windows_beperking(f)
    if w and w['v'].get('platformBlocked'):
        in_restrict_set(c, {'id': w['id'], 'odata': w['odata'], 'field': w['field'], 'platform': 'windows', 'blocked': False, 'personalBlocked': w['v'].get('personalDeviceEnrollmentBlocked'),
                            'min': w['v'].get('osMinimumVersion'), 'max': w['v'].get('osMaximumVersion')})
        gedaan.append('Windows toegestaan')
    if scherm is not None and _scherm_zet(c, f, scherm):   # None = zo laten
        gedaan.append('inrichtingsscherm ' + ('aan' if scherm else 'uit'))
    if 'ap' not in f['fouten'] and not any(_voor(p.get('assignments'), f['groepen'])[0] or _voor(p.get('assignments'), f['groepen'])[1] == AP_GROEP
                                           for p in f['ap'] if 'ap:' + p['id'] not in f['weg']):
        _autopilot_profiel(c, f, sjabloon, beheerder)
        gedaan.append('Autopilot-profiel voor alle computers')
        if sjabloon:
            gedaan.append(f'computernaam {sjabloon}')
    elif sjabloon and 'ap' not in f['fouten'] and D.zet_sjabloon(c, D.profiel(f), sjabloon):
        gedaan.append(f'computernaam {sjabloon}')
    return ('Ingesteld: ' + ', '.join(gedaan) + '.') if gedaan else 'Stond al goed.'


def _autopilot_profiel(c: Ctx, f: dict, sjabloon: str, beheerder: bool) -> None:
    body = {'@odata.type': G + 'azureADWindowsAutopilotDeploymentProfile', 'displayName': AP_NAAM, 'description': 'Gemaakt door Justdata beheer', 'roleScopeTagIds': [], 'locale': 'nl-NL', 'deviceType': 'windowsPc',
            'hardwareHashExtractionEnabled': True, 'preprovisioningAllowed': True, 'deviceNameTemplate': sjabloon,
            'outOfBoxExperienceSetting': {'privacySettingsHidden': True, 'eulaHidden': True, 'userType': 'administrator' if beheerder else 'standard', 'deviceUsageType': 'singleUser',
                                          'keyboardSelectionPageSkipped': True, 'escapeLinkHidden': True}}
    oud = next((p for p in f['ap'] if p.get('displayName') == AP_NAAM), None)
    if oud and sjabloon:
        D.zet_sjabloon(c, oud, sjabloon)
    pid = oud['id'] if oud else c.g.post(AUTOPILOT, body)['id']

    def wijs(doel: dict) -> None:
        c.g.post(f'{AUTOPILOT}/{pid}/assignments', {'@odata.type': G + 'windowsAutopilotDeploymentProfileAssignment', 'target': doel})
    try:
        try:
            _nog_eens(lambda: wijs({'@odata.type': G + 'allDevicesAssignmentTarget'}), 3)
        except ApiFout as e:   # dan een groep die zichzelf vult met alles wat in Autopilot staat
            log.info('Standaardinrichting: Autopilot voor alle computers geweigerd (%s), nu via een groep', str(e)[:160])
            gid = _groep_op_regel(c, AP_GROEP, '(device.devicePhysicalIDs -any (_ -startsWith "[ZTDId]"))')
            _nog_eens(lambda: wijs({'@odata.type': G + 'groupAssignmentTarget', 'groupId': gid}), 8)
    except ApiFout:
        if not oud:
            c.g.delete(f'{AUTOPILOT}/{pid}')
        raise
    c.L(f"Autopilot-profiel '{AP_NAAM}' aangemaakt en toegewezen.")


def _hello_zet(c: Ctx, f: dict, doel: dict) -> str:
    w = _standaard_conf(f, 'deviceEnrollmentWindowsHelloForBusinessConfiguration')
    tekst = _profiel(c, f, 'hello', doel)
    if doel['kind'] == 'all_devices' and w and w.get('state') != 'enabled':   # geldt voor de hele klant: dus niet bij een proefgroep
        in_whfb_set(c, {'id': w['id'], 'values': {'state': 'enabled', 'securityDeviceRequired': True, 'unlockWithBiometricsEnabled': True,
                                                  'pinMinimumLength': max(6, int(w.get('pinMinimumLength') or 0)), 'pinMaximumLength': int(w.get('pinMaximumLength') or 127)}})
        tekst += ' Ook aan bij nieuwe computers.'
    return tekst


def _wacht_op_cijfers(c: Ctx, hooguit: int = 1800) -> None:
    """Loopt Windows-updates net alle klanten na, dan wachten in plaats van weigeren. Een update forceren zit niet in de weg: dat gaat over ander beleid."""
    from . import h_winupdates as W
    eind = time.time() + hooguit
    while W._JOB['bezig']:
        if time.time() > eind:
            raise ApiFout('Het ophalen van de updatecijfers van alle klanten duurt te lang. Er is niets gewijzigd bij deze klant.')
        klussen.stap(c, f"Wachten tot de updatecijfers van alle klanten binnen zijn: {W._JOB['klaar']} van {W._JOB['totaal']}")
        time.sleep(1)


def _updates_vervang(c: Ctx, f: dict, doen: dict) -> str:
    weg = V.ringen_weg(c, f, doen)
    try:
        t = _updates_zet(c, f)
    except Exception as e:   # nooit een klant zonder updates achterlaten
        raise ApiFout(str(e)[:300] + (V.ringen_terug(c, weg) if weg else '')) from e
    return t + (f" Vervangen: {', '.join(x['name'] for x in weg)}." if weg else '')


def _updates_zet(c: Ctx, f: dict) -> str:
    """Patchbeheer volgens de standaard (normaal, werktijd 8-18 uur). Dezelfde weg als Windows-updates > Patchbeheer per klant: Datto blijft leidend."""
    from datetime import datetime

    from . import h_winupdates as W, h_wubeheer as B, h_wulokaal as LO, h_wupatch as PB
    from .h_omgevingen import _wie
    B._eis(c)
    _wacht_op_cijfers(c)
    staat, tid, naam = c.staat, c.t.id, c.t.naam
    stap = lambda tekst, deel=None: klussen.stap(c, tekst, deel)   # noqa: E731
    if B._BIJ.locked():
        stap('Wachten tot de vorige updatewijziging klaar is')
    with B._BIJ:
        stap('Computers van deze klant ophalen', 0.1)
        if f['dev'] and tid not in W._JOB['intune']:   # cijfers van deze klant zijn er nog niet: zelf ophalen
            W._lees(staat, {'id': tid, 'name': naam}, W._JOB['fouten'], W._JOB['zonder'])
        B._opnieuw_lezen(c, tid)   # een net vervangen ring telt niet meer mee
        los = f['dev'] and W._JOB['datto'] is None
        if los:   # Windows-updates nog niet geopend: de bekende apparatenlijst is genoeg, het beleid van deze klant wordt zo vers gelezen
            stap('Computers in Datto RMM opzoeken', 0.2)
            W._JOB['datto'] = W._datto(False)
        try:
            o = B._org(tid)
        except ApiFout:
            o = None
        oud = (B._van(W._doc(), o) if o else None) or {}
        stand, van, tot, drivers, server = oud.get('level') or 'normaal', oud.get('from', 8), oud.get('to', 18), oud.get('drivers', True), oud.get('server') or 'nee'
        body = B._ring(stand, van, tot, drivers)
        instel = ';'.join(str(x) for x in (*B.STANDEN[stand], van, tot, 'ja' if drivers else 'nee', server))
        rij = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': _wie() or str((staat.auth.account or {}).get('name') or ''), 'level': stand, 'from': van, 'to': tot,
               'drivers': drivers, 'server': server, 'set': instel, 'method': oud.get('method') or ''}
        if o and o['devices']:
            tekst = B._klant_instellen(staat, o['key'], body, rij, instel, W._component_stand(LO.COMPONENT)[1], stap)
            stap('Afronden', 0.9)
            LO.sturen(staat)
            if los:
                PB.verrijken(W._JOB['datto'])   # de andere klanten rustig op de achtergrond
            return tekst
        if f['dev']:
            raise ApiFout('De computers van deze klant zijn niet te lezen. Stel het in bij Bewaking > Patchbeheer.')
        # nog geen computers: de ring staat klaar voor alles wat erbij komt
        from .h_apparatenrapport import _org_van_tenant
        B.ring_zetten(c, body, B._uitzonderen(c, []))
        key = _org_van_tenant(tid, naam)[0]
        W._doc_zetten(lambda doc: doc.setdefault('beheer', {}).__setitem__(key, {**rij, 'tid': tid, 'intune': True}))
    c.L('Windows-updates ingesteld volgens het patchbeheer.')
    return 'Klaargezet: nieuwe computers krijgen hun updates vanzelf.'


def _uitvoeren(c: Ctx, sleutel: str, b: dict) -> dict:
    """Een onderdeel. Leest de stand steeds vers: een collega of een vorig onderdeel kan net iets gewijzigd hebben."""
    if sleutel == 'updates':   # voor het weghalen van een oude ring: de klant zit dan nooit zonder terwijl er gewacht wordt
        _wacht_op_cijfers(c)
    klussen.stap(c, 'Kijken wat er nu staat', 0.05)
    f = _probeer(c, lambda: _feiten(c))
    klussen.stap(c, 'Inrichten', 0.3 if sleutel != 'updates' else None)
    doel = b['doel']
    # vervangen alleen als de standaard voor iedereen geldt; anders zou de rest van de klant ineens zonder zitten
    heel = doel['kind'] == 'all_devices' and not (sleutel == 'office' and b['office'] == 'nieuw')
    doen = V.gekozen(f, sleutel, b.get('vervang') or {}) if heel or sleutel in ('autopilot', 'updates') else {}
    f['weg'] = set(doen)
    f['gezet'] = {s: [x for x in rijen if x['pid'] not in doen] for s, rijen in f['gezet'].items()}
    if sleutel in ('onedrive', 'officebeleid', 'edgebeleid', 'bitlocker'):
        t = _probeer(c, lambda: _profiel(c, f, sleutel, doel))
    elif sleutel == 'hello':
        t = _probeer(c, lambda: _hello_zet(c, f, doel))
    elif sleutel == 'autopilot':
        t = _probeer(c, lambda: _autopilot_zet(c, f, b['sjabloon'], b['beheerder'], b.get('scherm')))
    elif sleutel == 'rmm':
        t = _probeer(c, lambda: D.zetten(c, f, doel, b.get('site') or ''))
    elif sleutel == 'updates':
        t, doen = _updates_vervang(c, f, doen), {}
    else:
        if sleutel == 'office' and doel['kind'] == 'all_devices' and b['office'] == 'nieuw':
            profiel = next((p.get('displayName') for p in f['ap'] if _voor(p.get('assignments'), f['groepen']) != (False, '')), AP_NAAM)
            doel = {'kind': 'group', 'groupId': _groep_op_regel(c, NIEUW_GROEP, f'(device.enrollmentProfileName -eq "{profiel}")')}
        t = _probeer(c, lambda: _app(c, f, sleutel, doel))
    if doen:
        klussen.stap(c, 'Het oude weghalen (kopie wordt bewaard)', 0.8)
        t += _probeer(c, lambda: V.opruimen(c, f, sleutel, doen, b['later'](sleutel) if b.get('later') else set()))
    c.t.weg('std.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'autopilot')
    return {'tekst': t}


@api('std.zet')
def std_zet(c: Ctx, b: dict) -> dict:
    """{parts: [sleutel], target?: {groupId, name}, office: 'alle'|'nieuw', template: 'JD-%SERIAL%', site: Datto-site, admin: false, screen: inrichtingsscherm (leeg = zo laten), replace: {id: 'weg'|'eruit'|'los'|'houden'}, names}: klus die de gekozen onderdelen na elkaar inricht."""
    volg = [k for k, *_ in DELEN]
    delen = sorted({str(x) for x in b.get('parts') or []} & set(volg), key=volg.index)
    if not delen:
        raise ApiFout('Kies minimaal één onderdeel.')
    sjabloon = D.sjabloon(b['template']) if 'autopilot' in delen and b.get('template') else ''
    t = b.get('target') or {}
    doel = {'kind': 'group', 'groupId': str(t['groupId'])} if t.get('groupId') else dict(ALLE)
    if 'autopilot' in delen:   # Office voor 'alleen nieuwe computers' heeft het Autopilot-profiel nodig
        delen = ['autopilot'] + [k for k in delen if k != 'autopilot']
    if not _licentie(c.g.all('/subscribedSkus'))['intune']:
        raise ApiFout('Deze klant heeft geen licentie met Intune (zoals Microsoft 365 Business Premium).')
    keus = {'doel': doel, 'office': 'nieuw' if b.get('office') == 'nieuw' else 'alle', 'sjabloon': sjabloon, 'site': str(b.get('site') or ''), 'beheerder': bool(b.get('admin')),
            'scherm': bool(b['screen']) if b.get('screen') is not None else None,
            'vervang': {str(i): str(a) for i, a in (b.get('replace') or {}).items() if a in ('weg', 'eruit', 'los', 'houden')}, 'later': lambda k: set(delen[delen.index(k) + 1:])}
    if keus['vervang']:
        V.keuzes_onthouden(c.t.id, keus['vervang'], {str(i): str(n)[:120] for i, n in (b.get('names') or {}).items()})
    c.L(f"Standaardinrichting gestart: {', '.join(TITEL[k] for k in delen)}" + (f" (proefgroep {t.get('name') or ''})" if doel['kind'] == 'group' else '') + '.')
    return klussen.start(c, 'Standaardinrichting', delen, lambda sub, k: {'key': k, **_uitvoeren(sub, k, keus)}, lambda k: TITEL[k], tegelijk=1)


@api('std.scherm')
def std_scherm(c: Ctx, b: dict) -> dict:
    """{on}: alleen het inrichtingsscherm bij een nieuwe computer aan of uit; de rest van Autopilot blijft zoals het is."""
    aan = bool(b.get('on'))
    gewijzigd = _probeer(c, lambda: _scherm_zet(c, _feiten(c), aan))
    c.t.weg('std.stand', 'in.inschrijving')
    c.L(('Inrichtingsscherm bij een nieuwe computer ' + ('aangezet' if aan else 'uitgezet') + '.') if gewijzigd else 'Het inrichtingsscherm stond al goed.')
    return {'screen': aan}


@api('std.sleutels')
def std_sleutels(c: Ctx, b: dict) -> dict:
    """Computers die al versleuteld waren zonder sleutel in Entra: nieuwe sleutel laten maken, die dan in Entra komt."""
    zonder = _sleutels(_probeer(c, lambda: _feiten(c)))['noKey']
    if not zonder:
        c.L('Van elke versleutelde computer staat de sleutel al in Entra.')
        return {'done': 0}
    r = parallel({d['id']: (lambda i=d['id']: c.g.post(f'{BETA}/deviceManagement/managedDevices/{i}/rotateBitLockerKeys')) for d in zonder[:200]})
    ok = [d for d in zonder[:200] if not isinstance(r[d['id']], Exception)]
    for d in zonder[:200]:
        if isinstance(r[d['id']], Exception):
            c.L(f"FOUT {d['name']}: {str(r[d['id']])[:160]}")
    if not ok:
        raise ApiFout('Microsoft heeft de opdracht voor geen enkele computer aangenomen. Richt eerst BitLocker in en probeer het een dag later opnieuw.')
    c.L(f"Nieuwe BitLocker-sleutel aangevraagd voor {len(ok)} computer(s). De sleutel staat in Entra zodra de computer online is geweest.")
    return {'done': len(ok)}
