"""Standaardinrichting voor Macs per klant (v2.165, 'mstd.', Microsoft 365 > Apparaten > Standaardinrichting Mac).

Zelfde opzet als de Windows-variant (h_klantstandaard.py), met de Mac-onderdelen uit `DELEN`. De Apple-koppeling staat in h_macapple.py.
- `mstd.stand` leest alleen: per onderdeel punten met ok / mist / deels / anders. Er wordt naar de instellingen gekeken, niet naar namen.
- `mstd.zet` zet per onderdeel eigen profielen neer ('Justdata - Mac ...'). Regelt een ander profiel een blok al, dan slaat de app dat blok over
  (twee profielen die elkaar tegenspreken geven een conflict), tenzij de collega kiest om dat profiel uit te zetten. Uitzetten = de toewijzing eraf;
  het profiel zelf blijft in Intune staan en is dus terug te zetten. Nog een keer uitvoeren werkt bij en maakt niets dubbel.
- Inloggen (Platform SSO) gaat naar gebruikers, de rest naar Macs. Eén SSO-profiel per Mac: een tweede geeft een fout op de Mac.
- Rechten van de medewerker: een keuze per klant, alleen voor nieuwe Macs en nieuwe accounts. Bestaande accounts worden nooit verlaagd.
- Datto EDR komt via het beleid in Datto RMM; Datto publiceert geen gegevens om volledige schijftoegang vooraf toe te staan, dus dat klikt de medewerker aan.
- Definitienamen gecontroleerd tegen een openbare kopie van de instellingencatalogus (test_macstandaard.py). NIET getest met een echte klant.
"""
from __future__ import annotations

import base64
import logging
import re

from . import h_klantdatto as D, h_klantstandaard as K, h_macapple as A, klussen
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api
from .h_intune import BETA, _groepnamen, _probeer, in_restrict_set

log = logging.getLogger('m365beheer')
G = '#microsoft.graph.'
VOOR = 'Justdata - Mac '
UITLEG = 'Gemaakt door Justdata beheer (Standaardinrichting Mac). Niet handmatig aanpassen.'
CAT, APPS = K.CAT, K.APPS
CP = BETA + '/deviceManagement/deviceCompliancePolicies'
SCRIPTS = BETA + '/deviceManagement/deviceShellScripts'
MIN_MACOS = '15.0'   # oudste versie met updates van Apple (15, 26 en 27); elk najaar ophogen
MAC_GROEP = 'Justdata - Zakelijke Macs'
MAC_REGEL = '(device.deviceOwnership -eq "Company") and (device.deviceOSType -startsWith "Mac")'
BEHEERDER = 'jdbeheer'

# ---------------------------------------------------------------- instellingen opschrijven
X, P = 'com.apple.', 'com.apple.managedclient.preferences_'


def _c(did: str, v: str, *kids) -> dict:
    return K._keuze(did, v, list(kids))


def _g(did: str, *rijen) -> dict:
    """Groep; elke rij is een lijst onderliggende instellingen."""
    return {'@odata.type': G + 'deviceManagementConfigurationGroupSettingCollectionInstance', 'settingDefinitionId': did,
            'groupSettingCollectionValue': [{'@odata.type': G + 'deviceManagementConfigurationGroupSettingValue', 'children': r} for r in rijen]}


def _l(did: str, *w) -> dict:
    return {'@odata.type': G + 'deviceManagementConfigurationSimpleSettingCollectionInstance', 'settingDefinitionId': did,
            'simpleSettingCollectionValue': [{'@odata.type': G + 'deviceManagementConfigurationStringSettingValue', 'value': v} for v in w]}


_t, _n = K._tekst, K._getal


def _ondertekend(app: str, team: str) -> str:
    return (f'identifier "{app}" and anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] /* exists */ and '
            f'certificate leaf[field.1.2.840.113635.100.6.1.13] /* exists */ and certificate leaf[subject.OU] = "{team}"')


_TCC = X + 'tcc.configuration-profile-policy'


def _mag(soort: str, app: str, team: str, recht: str = '_0') -> dict:
    """Toestemming vooraf (PPPC). recht _0 = toestaan, _2 = een gewone gebruiker mag het zelf aanzetten (schermopname kan niet anders)."""
    b = f'{_TCC}_services_{soort}_item_'
    return _g(f'{_TCC}_services_{soort}', [_t(b + 'identifier', app), _c(b + 'identifiertype', '_0'), _t(b + 'coderequirement', _ondertekend(app, team)),
                                           _c(b + 'staticcode', '_false'), _c(b + 'authorization', recht)])


def _toestemming(*soorten) -> dict:
    return _g(f'{_TCC}_{_TCC}', [_g(_TCC + '_services', list(soorten))])


def _achtergrond(team: str, wat: str) -> dict:
    """Onderdelen van deze maker op de achtergrond toestaan, zonder melding en niet uit te zetten."""
    b = X + 'servicemanagement'
    return _g(f'{b}_{b}', [_g(b + '_rules', [_c(b + '_rules_item_ruletype', '_4'), _t(b + '_rules_item_rulevalue', team), _t(b + '_rules_item_comment', wat)])])


MS, DATTO = 'UBF8T346G9', '9SE992588M'
RMM_APP = 'com.centrastage.tray'


def _sso(k: dict) -> list:
    b = X + 'extensiblesso'
    p = b + '_platformsso_'

    def extra(sleutel: str, w) -> list:
        soort = _t(b + '_extensiondata_generickey_string', w) if isinstance(w, str) else _n(b + '_extensiondata_generickey_integer', w)
        soortkeuze = _c(b + '_ignored_$typepicker', '', soort)
        soortkeuze['choiceSettingValue']['value'] = b + ('_ignored_0' if isinstance(w, str) else '_ignored_1')   # wijkt af: hier hoort de naam van de instelling er niet in
        return [_t(b + '_extensiondata_generickey_keytobereplaced', sleutel), soortkeuze]
    return [_g(f'{b}_{b}', [
        _c(b + '_authenticationmethod', '_1'), _t(b + '_extensionidentifier', 'com.microsoft.CompanyPortalMac.ssoextension'), _t(b + '_teamidentifier', MS), _c(b + '_type', '_1'),
        _l(b + '_urls', 'https://login.microsoftonline.com', 'https://login.microsoft.com', 'https://sts.windows.net'), _t(b + '_registrationtoken', '{{DEVICEREGISTRATION}}'),
        _c(b + '_screenlockedbehavior', '_0'),
        _g(b + '_platformsso', [_c(p + 'authenticationmethod', '_1'), _c(p + 'useshareddevicekeys', '_true'), _c(p + 'enableauthorization', '_true'), _c(p + 'enablecreateuseratlogin', '_true'),
                                _c(p + 'newuserauthorizationmode', '_1' if k['beheerder'] else '_0'),
                                _g(p + 'tokentousermapping', [_t(p + 'tokentousermapping_accountname', 'com.apple.PlatformSSO.AccountShortName'), _t(p + 'tokentousermapping_fullname', 'name')])]),
        _g(b + '_extensiondata', extra('AppPrefixAllowList', 'com.microsoft.,com.apple.'), extra('browser_sso_interaction_enabled', 1), extra('disable_explicit_app_prompt', 1))])]


def _filevault(k: dict) -> list:
    b, e = X + 'mcx.filevault2', X + 'security.fderecoverykeyescrow'
    return [_g(f'{b}_{b}', [_c(b + '_enable', '_0'), _c(b + '_defer', '_true'), _c(b + '_userecoverykey', '_true'), _c(b + '_showrecoverykey', '_false'), _c(b + '_recoverykeyrotationinmonths', '_6'),
                            _n(b + '_deferforceatuserloginmaxbypassattempts', 3)]),
            _g(X + 'mcx_com.apple.mcx-fdefilevaultoptions', [_c(X + 'mcx_dontallowfdedisable', '_true')]),
            _g(f'{e}_{e}', [_t(e + '_location', 'Je herstelsleutel wordt veilig bewaard door Justdata. Sleutel nodig? Neem contact op met de servicedesk van Justdata.')])]


def _firewall(k: dict) -> list:
    f, s = X + 'security.firewall', X + 'systempolicy.control'
    return [_g(f'{f}_{f}', [_c(f + '_enablefirewall', '_true'), _c(f + '_enablestealthmode', '_true'), _c(f + '_blockallincoming', '_false')]),
            _g(f'{s}_{s}', [_c(s + '_enableassessment', '_true'), _c(s + '_allowidentifieddevelopers', '_true')])]


def _slot(k: dict) -> list:
    s = X + 'screensaver'
    return [_g(f'{s}_{s}', [_c(s + '_askforpassword', '_true'), _n(s + '_askforpassworddelay', 5), _n(s + '_loginwindowidletime', 900)]),
            _g(f'{s}.user_{s}.user', [_n(s + '.user_idletime', 900)]),
            _g(X + 'mcx_com.apple.mcx-accounts', [_c(X + 'mcx_disableguestaccount', '_true')])]


def _updates(k: dict) -> list:
    d, a = 'ddm-latestsoftwareupdate', 'softwareupdate_automaticactions'
    return [_g(f'{d}_{d}', [_c(d + '_enforcelatestsoftwareupdateversion', '_0', _n(d + '_delayindays', 14), _t(d + '_installtime', '18:00'))]),
            _g('softwareupdate_softwareupdate', [_g(a, [_c(a + '_download', '_1'), _c(a + '_installsecurityupdate', '_1')])])]


def _mau(k: dict) -> list:
    return [_c(P + 'howtocheck', '_0'), _c(P + 'acknowledgeddatacollectionpolicy', '_0'), _c(P + 'channelname', '_0'), _c(P + 'startdaemononapplaunch', '_true'),
            _c(P + 'enablecheckforupdatesbutton', '_true'), _c(P + 'disableinsidercheckbox', '_true'), _n(P + 'updatedeadline.daysbeforeforcedquit', 5), _achtergrond(MS, 'Microsoft')]


def _onedrive(k: dict) -> list:
    e, app = X + 'system-extension-policy', 'com.microsoft.OneDrive'
    return [_t(P + 'kfmsilentoptin', k['tenant']), _c(P + 'kfmsilentoptindesktop', '_true'), _c(P + 'kfmsilentoptindocuments', '_true'), _c(P + 'kfmsilentoptinwithnotification', '_false'),
            _c(P + 'kfmblockoptout', '_true'), _c(P + 'filesondemandenabled', '_true'), _c(P + 'openatlogin', '_true'), _c(P + 'disabletutorial', '_true'),
            _toestemming(_mag('systempolicyallfiles', app, MS)),
            _g(f'{e}_{e}', [_g(e + '_allowedsystemextensions', [_l(e + '_allowedsystemextensions_generickey', app + '.FinderSync'), _t(e + '_allowedsystemextensions_generickey_keytobereplaced', MS)])])]


def _office(k: dict) -> list:
    return [_c(P + 'officeautosignin', '_true'), _t(P + 'officeactivationemailaddress', '{{userprincipalname}}')]


def _edge(k: dict) -> list:
    adres = {s: next(w[1:] for r in K.EDGE if r['id'].endswith(s) for w in r['kids'].values()) for s in ('searchurl', 'suggesturl')}   # dezelfde zoekadressen als op Windows
    return [_c(P + 'browsersignin', '_1'), _c(P + 'forcesync', '_true'), _c(P + 'hidefirstrunexperience', '_true'), _c(P + 'favoritesbarenabled', '_true'),
            _c(P + 'defaultsearchproviderenabled', '_true'), _t(P + 'defaultsearchprovidername', 'Google'), _t(P + 'defaultsearchprovidersearchurl', adres['searchurl']),
            _t(P + 'defaultsearchprovidersuggesturl', adres['suggesturl']), _c(P + 'newtabpagesearchbox', '_1'), _c(P + 'addressbarmicrosoftsearchinbingproviderenabled', '_false'),
            _c(P + 'searchinsidebarenabled', '_2'), _c(P + 'visualsearchenabled', '_false')]


def _rmm(k: dict) -> list:
    return [_toestemming(_mag('accessibility', RMM_APP, DATTO), _mag('screencapture', RMM_APP, DATTO, '_2')), _achtergrond(DATTO, 'Datto RMM')]


def _rmm27(k: dict) -> list:
    """macOS 27 kent toestemming vooraf alleen nog op deze manier; oudere Macs slaan dit profiel over."""
    b = 'app_privacy_permissiondefaults'
    return [_g('app_app', [_g('app_privacy', [_g(b, [_t(b + '_generickey_keytobereplaced', f'{RMM_APP} ({DATTO})'), _g(b + '_generickey', [
        _c(b + '_generickey_accessibility', '_1'), _c(b + '_generickey_localnetwork', '_1'), _t(b + '_generickey_organizationjustification', 'Required for Datto RMM remote support functionality.')])])])])]


MDM, DDM = 'mdm,appleRemoteManagement', 'appleRemoteManagement'
# onderdeel -> [(naam, technologie, doel, instellingen, [(punt, instelling, waarde)])]; waarde: vast, '<=n' (hooguit), '>=n', '~tekst' (komt erin voor)
_E, _S = X + 'extensiblesso', X + 'screensaver'
PROFIEL = {
    'sso': [('Inloggen met Microsoft', 'mdm', 'gebruikers', _sso, [
        ('Eén keer aanmelden voor alle Microsoft-apps', _E + '_extensionidentifier', 'com.microsoft.CompanyPortalMac.ssoextension'),
        ('Mac-wachtwoord en Touch ID blijven werken', _E + '_platformsso_authenticationmethod', '_1')])],
    'filevault': [('FileVault', 'mdm', 'macs', _filevault, [
        ('De schijf wordt vanzelf versleuteld', X + 'mcx.filevault2_enable', '_0'), ('De herstelsleutel wordt bewaard in Intune', X + 'security.fderecoverykeyescrow_location', ''),
        ('De medewerker kan het niet uitzetten', X + 'mcx_dontallowfdedisable', '_true')])],
    'firewall': [('Firewall', MDM, 'macs', _firewall, [
        ('Firewall staat aan', X + 'security.firewall_enablefirewall', '_true'), ('De Mac is niet zichtbaar voor vreemden op het netwerk', X + 'security.firewall_enablestealthmode', '_true'),
        ('Alleen apps van bekende makers', X + 'systempolicy.control_enableassessment', '_true')])],
    'slot': [('Schermvergrendeling', MDM, 'macs', _slot, [
        ('Vergrendelt na 15 minuten', _S + '.user_idletime', '<=900'), ('Vraagt daarna om wachtwoord of Touch ID', _S + '_askforpassword', '_true'), ('Geen gastaccount', X + 'mcx_disableguestaccount', '_true')])],
    'updates': [('macOS-updates', DDM, 'macs', _updates, [
        ('De nieuwste macOS-versie staat er binnen 14 dagen op', 'ddm-latestsoftwareupdate_delayindays', '<=14'), ('Beveiligingsupdates gaan vanzelf', 'softwareupdate_automaticactions_installsecurityupdate', '_1')]),
                ('Microsoft-updates', MDM, 'macs', _mau, [('Office en andere Microsoft-apps werken zichzelf bij', P + 'howtocheck', '_0')])],
    'onedrive': [('OneDrive', MDM, 'macs', _onedrive, [
        ('Bureaublad en Documenten staan in OneDrive', P + 'kfmsilentoptin', '{tenant}'), ('Start vanzelf', P + 'openatlogin', '_true'), ('Bestanden op aanvraag: kost geen schijfruimte', P + 'filesondemandenabled', '_true'),
        ('Zonder vragen toegang tot de mappen', _TCC + '_services_systempolicyallfiles_item_identifier', 'com.microsoft.OneDrive')])],
    'officebeleid': [('Office', MDM, 'macs', _office, [('Meldt zich aan met het werkaccount', P + 'officeautosignin', '_true'), ('Het e-mailadres is al ingevuld', P + 'officeactivationemailaddress', '~userprincipalname')])],
    'edgebeleid': [('Edge', MDM, 'macs', _edge, [
        ('Aangemeld met het werkaccount', P + 'browsersignin', '_1'), ('Gegevens gaan mee naar een andere computer', P + 'forcesync', '_true'), ('Zoeken met Google', P + 'defaultsearchprovidername', 'google'),
        ('Favorietenbalk in beeld', P + 'favoritesbarenabled', '_true'), ('Geen welkomstschermen', P + 'hidefirstrunexperience', '_true')])],
    'rmm': [('Datto RMM', MDM, 'zakelijk', _rmm, [('Meekijken en overnemen is vooraf toegestaan', _TCC + '_services_accessibility_item_identifier', RMM_APP)]),
            ('Datto RMM (macOS 27)', DDM, 'zakelijk', _rmm27, [('Ook op macOS 27', 'app_privacy_permissiondefaults_generickey_keytobereplaced', '~' + RMM_APP)])],
}
SAMEN = (_TCC, X + 'servicemanagement', X + 'system-extension-policy', 'app_')   # hiervan mogen meer profielen naast elkaar bestaan: macOS telt ze op

# sleutel, groep, titel, wat het doet, wat de medewerker merkt
DELEN = [
    ('nieuw', 'Basis', 'Nieuwe Macs', 'Een nieuwe Mac hoort meteen bij de klant en richt zichzelf in.', 'Aanzetten, wifi kiezen en inloggen met het werkaccount. Daarna kiest de medewerker een wachtwoord voor de Mac.'),
    ('portal', 'Basis', 'Bedrijfsportal', 'De app van Microsoft waarmee een Mac bij het bedrijf hoort. Nodig voor inloggen met Microsoft.', 'Een extra app: Bedrijfsportal.'),
    ('sso', 'Basis', 'Inloggen met Microsoft', 'Eén keer aanmelden voor alle Microsoft-apps en websites. Het wachtwoord van de Mac en Touch ID blijven.', 'Eén melding "Registratie vereist": daarop klikken en één keer inloggen met het werkaccount.'),
    ('updates', 'Basis', 'Updates', 'macOS en Microsoft-apps blijven vanzelf bij. Na 14 dagen installeert een macOS-update zichzelf om 18:00 uur.', 'Een paar dagen van tevoren een melding dat de Mac opnieuw gaat starten.'),
    ('naleving', 'Basis', 'Controle op veiligheid', f'Intune houdt bij of elke Mac versleuteld is, een wachtwoord heeft en minstens macOS {MIN_MACOS.split(".")[0]} draait.', 'Een te kort wachtwoord moet worden gewijzigd (minstens 8 tekens).'),
    ('rmm', 'Datto', 'Datto RMM', 'Zet Datto RMM vanzelf op elke zakelijke Mac, bij de juiste klant.', 'Bij de eerste keer meekijken vraagt macOS één keer om toestemming voor schermopname.'),
    ('edr', 'Datto', 'Datto EDR', 'Bescherming tegen virussen en aanvallen. Komt via het beleid in Datto RMM.', 'Eén keer Volledige schijftoegang aanzetten; Apple laat dat niet op afstand toe.'),
    ('office', 'Apps', 'Microsoft 365-apps', 'Word, Excel, PowerPoint, Outlook, OneNote, Teams en OneDrive.', 'Office staat er vanzelf op.'),
    ('edge', 'Apps', 'Microsoft Edge', 'De browser, altijd de nieuwste versie.', 'Een extra app: Edge. Safari blijft gewoon staan.'),
    ('filevault', 'Instellingen', 'FileVault', 'De schijf is versleuteld en de herstelsleutel staat in Intune.', 'Bij het inloggen vraagt de Mac om het wachtwoord om de versleuteling te starten.'),
    ('firewall', 'Instellingen', 'Firewall en bekende apps', 'Houdt vreemden buiten en laat alleen apps toe van makers die Apple kent.', 'Niets, behalve bij apps van onbekende makers.'),
    ('slot', 'Instellingen', 'Schermvergrendeling', 'Na 15 minuten op slot, en geen gastaccount.', 'De Mac vraagt na een pauze om wachtwoord of Touch ID.'),
    ('onedrive', 'Instellingen', 'OneDrive', 'Bewaart Bureaublad en Documenten veilig in de cloud.', 'De mappen verhuizen op de achtergrond naar OneDrive. Bij veel bestanden duurt dat even.'),
    ('officebeleid', 'Instellingen', 'Office instellen', 'Meldt zich zelf aan met het werkaccount.', 'Geen vragen meer bij de eerste keer openen.'),
    ('edgebeleid', 'Instellingen', 'Edge instellen', 'Aangemeld met het werkaccount, zoeken met Google en de favorietenbalk in beeld.', 'Edge zoekt met Google in plaats van Bing. Dat staat vast.'),
]
TITEL = {k: t for k, _, t, _, _ in DELEN}
ZELF = {'edr'}   # kan de app niet zelf regelen

# ---------------------------------------------------------------- scripts
PORTAL_NAAM, RMM_NAAM = VOOR + 'Bedrijfsportal', VOOR + 'Datto RMM'
PORTAL_SCRIPT = r"""#!/bin/zsh
# Gemaakt door Justdata beheer (Standaardinrichting Mac). Niet handmatig aanpassen.
# Zet de Bedrijfsportal van Microsoft op deze Mac. Staat hij er al, dan gebeurt er niets.
set -u
if [ -d "/Applications/Company Portal.app" ]; then echo "Bedrijfsportal staat er al."; exit 0; fi
map=$(/usr/bin/mktemp -d) || exit 1
trap '/bin/rm -rf "$map"' EXIT
/usr/bin/curl -fsSL --retry 5 --retry-delay 20 --connect-timeout 30 -o "$map/portal.pkg" 'https://go.microsoft.com/fwlink/?linkid=853070' || { echo "FOUT: downloaden lukte niet"; exit 1; }
if ! /usr/sbin/pkgutil --check-signature "$map/portal.pkg" | /usr/bin/grep -q 'UBF8T346G9'; then echo "FOUT: de handtekening van Microsoft klopt niet"; exit 1; fi
/usr/sbin/installer -pkg "$map/portal.pkg" -target / || { echo "FOUT: installeren lukte niet"; exit 1; }
[ -d "/Applications/Company Portal.app" ] || { echo "FOUT: de app staat er niet"; exit 1; }
echo "Bedrijfsportal is geinstalleerd."
"""
RMM_SCRIPT = r"""#!/bin/zsh
# Gemaakt door Justdata beheer (Standaardinrichting Mac). Niet handmatig aanpassen.
# Zet Datto RMM op deze Mac. Staat het er al, dan gebeurt er niets.
# Site: {SITE}
set -u
if [ -d "/Applications/RMM Agent.app" ] || [ -d "/Applications/AEM Agent.app" ] || [ -d "/usr/local/share/CentraStage" ]; then echo "Datto RMM staat er al."; exit 0; fi
map=$(/usr/bin/mktemp -d) || exit 1
trap '/bin/rm -rf "$map"' EXIT
/usr/bin/curl -fsSL --retry 5 --retry-delay 20 --connect-timeout 30 --proto '=https' --proto-redir '=https' -o "$map/agent.zip" '{URL}' || { echo "FOUT: downloaden lukte niet"; exit 1; }
/usr/bin/unzip -q -o "$map/agent.zip" -d "$map" || { echo "FOUT: het bestand van Datto is niet te openen"; exit 1; }
pkg="$map/AgentSetup/CAG.pkg"
[ -f "$pkg" ] || { echo "FOUT: het installatiebestand van Datto ontbreekt"; exit 1; }
/usr/sbin/installer -pkg "$pkg" -target / || { echo "FOUT: installeren lukte niet"; exit 1; }
echo "Datto RMM is geinstalleerd."
"""


def _adres(uid: str) -> str:
    from .h_apparaatbeheer import _platform, links
    return links(_platform(), uid)['mac']['url']


def rmm_script(uid: str, url: str) -> str:
    if not D._UUID.fullmatch(uid) or not re.fullmatch(r'https://[a-z]+\.rmm\.datto\.com/download-agent/mac/[0-9A-Fa-f-]+', url):
        raise ApiFout('De Datto-site van deze klant klopt niet.')
    return RMM_SCRIPT.replace('{SITE}', uid).replace('{URL}', url)


# ---------------------------------------------------------------- wat staat er bij de klant
def _plat(inst: dict, uit: list) -> None:
    did = str(inst.get('settingDefinitionId') or '').lower()
    kinderen = []
    if 'choiceSettingValue' in inst:
        v = inst.get('choiceSettingValue') or {}
        uit.append((did, str(v.get('value') or '').lower().replace(did, '', 1)))
        kinderen = v.get('children') or []
    elif 'simpleSettingValue' in inst:
        uit.append((did, str((inst.get('simpleSettingValue') or {}).get('value')).lower()))
    for x in inst.get('simpleSettingCollectionValue') or []:
        uit.append((did, str(x.get('value')).lower()))
    for g in inst.get('groupSettingCollectionValue') or []:
        kinderen = kinderen + (g.get('children') or [])
    for x in kinderen:
        _plat(x, uit)


def _sjabloon(p: dict) -> list:
    """Oude Mac-sjablonen, voor zover ze hetzelfde regelen."""
    o, uit = str(p.get('@odata.type') or ''), []
    if o.endswith('macOSEndpointProtectionConfiguration'):
        if p.get('fileVaultEnabled'):
            uit += [(X + 'mcx.filevault2_enable', '_0'), (X + 'security.fderecoverykeyescrow_location', str(p.get('fileVaultPersonalRecoveryKeyHelpMessage') or 'x').lower())]
            if p.get('fileVaultDisablePromptAtSignOut') is not None:
                uit.append((X + 'mcx.filevault2_defer', '_true'))
        if p.get('firewallEnabled'):
            uit += [(X + 'security.firewall_enablefirewall', '_true'), (X + 'security.firewall_enablestealthmode', '_true' if p.get('firewallEnableStealthMode') else '_false')]
        if p.get('gatekeeperAllowedAppSource') in ('macAppStore', 'macAppStoreAndIdentifiedDevelopers', 'anywhere'):
            uit.append((X + 'systempolicy.control_enableassessment', '_false' if p['gatekeeperAllowedAppSource'] == 'anywhere' else '_true'))
    elif o.endswith('macOSDeviceFeaturesConfiguration'):
        s = p.get('macOSSingleSignOnExtension') or p.get('singleSignOnExtension')
        if s:
            uit += [(_E + '_extensionidentifier', str(s.get('extensionIdentifier') or ('com.microsoft.companyportalmac.ssoextension' if 'AzureAd' in str(s.get('@odata.type')) else 'andere')).lower()),
                    (_E + '_platformsso_authenticationmethod', 'geen')]
    return uit


def _gezet(c: Ctx, f: dict) -> dict:
    """{instelling: [{v, pol, pid, eigen, alle, groep}]} van alle toegewezen Mac-profielen."""
    uit: dict = {}
    r = parallel({p['id']: (lambda i=p['id']: c.g.all(f"{CAT}('{i}')/settings?$top=1000")) for p in f['sc']}) if f['sc'] else {}
    for soort, p in [('sc', p) for p in f['sc']] + [('dc', p) for p in f['dc']]:
        naam, pid = p.get('name') or p.get('displayName') or '', f"{soort}:{p['id']}"
        alle, groep = K._voor(p.get('assignments'), f['groepen'])
        if not (alle or groep):
            continue
        lijst: list = []
        if soort == 'sc':
            if not isinstance(r.get(p['id']), list):
                f['nietGelezen'].append(naam)
                log.info('Standaardinrichting Mac: profiel niet te lezen: %s', str(r.get(p['id']))[:160])
                continue
            for s in r[p['id']]:
                _plat(s.get('settingInstance') or {}, lijst)
        else:
            lijst = _sjabloon(p)
            if not lijst:   # eigen .mobileconfig of een sjabloon met andere instellingen: niet te beoordelen
                f['nietGelezen'].append(naam)
        eigen = naam.startswith(VOOR)
        for did, v in lijst:
            uit.setdefault(did, []).append({'v': v, 'pol': naam, 'pid': pid, 'eigen': eigen, 'alle': alle or eigen and groep == MAC_GROEP, 'groep': groep})
    return uit


def _scripts(c: Ctx) -> list[dict]:
    alle = c.g.all(SCRIPTS + '?$expand=assignments')
    r = parallel({s['id']: (lambda i=s['id']: c.g.get(f'{SCRIPTS}/{i}')) for s in alle[:80]}) if alle else {}
    return [{**s, 'scriptContent': x.get('scriptContent')} if isinstance(x := r.get(s['id']), dict) else s for s in alle]


def _rmm_macs(uids: list) -> list[dict]:
    """Macs van deze klant in Datto RMM, met wat Datto over de antivirus weet."""
    from .h_rmm import _apparaten
    return [d for d in _apparaten() if str(d.get('siteUid') or '').lower() in uids and 'mac' in str(d.get('os') or '').lower()] if uids else []


def _feiten(c: Ctx) -> dict:
    g = c.g
    r = parallel({
        'sku': lambda: g.all('/subscribedSkus'), 'sc': lambda: g.all(CAT + '?$expand=assignments&$top=100'), 'dc': lambda: g.all(BETA + '/deviceManagement/deviceConfigurations?$expand=assignments'),
        'cp': lambda: g.all(CP + '?$expand=assignments'), 'apps': lambda: g.all(APPS + '?$expand=assignments&$top=500'), 'scripts': lambda: _scripts(c),
        'conf': lambda: g.all(BETA + '/deviceManagement/deviceEnrollmentConfigurations?$expand=assignments&$top=100'),
        'dev': lambda: g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'macOS'&$select=id,deviceName,serialNumber,userDisplayName,osVersion,isEncrypted,complianceState,managedDeviceOwnerType,lastSyncDateTime"),
        'datto': lambda: D.sites(c.t.id, c.t.naam), **A.lezen(c)})
    for k in ('sc', 'dc', 'apps', 'conf', 'cp', 'dev'):   # zonder deze is er geen eerlijk oordeel te geven
        if isinstance(r[k], Exception):
            raise r[k]
    f = {k: v if not isinstance(v, Exception) else {} if k in ('cert', 'akkoord') else [] for k, v in r.items()}
    f['fouten'] = {k: str(v)[:200] for k, v in r.items() if isinstance(v, Exception)}
    f['sc'] = [p for p in f['sc'] if 'macos' in str(p.get('platforms') or '').lower()]
    f['dc'] = [p for p in f['dc'] if str(p.get('@odata.type') or '').startswith(G + 'macOS')]
    f['cp'] = [p for p in f['cp'] if str(p.get('@odata.type') or '').endswith('macOSCompliancePolicy')]
    f['rmm'] = []
    if f['datto']:
        try:
            f['rmm'] = _rmm_macs([s['uid'] for s in f['datto']])
        except Exception as e:  # noqa: BLE001   Datto even niet bereikbaar houdt de rest niet tegen
            f['fouten']['rmm'] = str(e)[:200]
    f['nietGelezen'], f['tenant'] = [], c.t.id
    f['groepen'] = _groepnamen(c, {(a.get('target') or {}).get('groupId') for k in ('sc', 'dc', 'cp', 'apps', 'scripts') for p in f[k] for a in p.get('assignments') or []})
    f['gezet'] = _gezet(c, f)
    return f


# ---------------------------------------------------------------- beoordelen
_punt = K._punt


def _goed(wil: str, v: str, tenant: str) -> bool:
    if wil.startswith(('<=', '>=')):
        return v.lstrip('-').isdigit() and (0 < int(v) <= int(wil[2:]) if wil[0] == '<' else int(v) >= int(wil[2:]))
    if wil.startswith('~'):
        return wil[1:].lower() in v
    return bool(v) if not wil else v.strip('{}') == tenant.lower() if wil == '{tenant}' else v == wil.lower()


def _optelbaar(did: str) -> bool:
    return did.startswith(SAMEN)


def _oordeel(tekst: str, did: str, wil: str, f: dict, blok: set) -> dict:
    rijen = f['gezet'].get(did) or []
    goed = [x for x in rijen if _goed(wil, x['v'], f['tenant'])]
    fout = None if _optelbaar(did) else next((x for x in rijen if not x['eigen'] and x not in goed), None)
    if fout:
        return _punt(tekst, 'anders', f"Staat anders in het profiel '{fout['pol']}'", fout['pid'])
    vol = next((x for x in goed if x['alle']), None)
    if vol:
        return _punt(tekst, 'ok', '' if vol['eigen'] else f"Via '{vol['pol']}'")
    if goed:
        return _punt(tekst, 'deels', f"Geldt alleen voor {goed[0]['groep'] or 'een deel'}")
    ander = None if _optelbaar(did) else next((x for d in blok for x in f['gezet'].get(d) or [] if not x['eigen'] and x['alle']), None)   # de rest van dit blok regelt iemand anders al
    return _punt(tekst, 'anders', f"Ontbreekt in het profiel '{ander['pol']}', dat dit nu regelt", ander['pid']) if ander else _punt(tekst, 'mist')


def _dids(inst: dict) -> set:
    l: list = []
    _plat(inst, l)
    return {d for d, _ in l}


def _blok(sleutel: str, did: str, k: dict) -> set:
    """Alles wat samen met deze instelling in hetzelfde blok (een payload) zit."""
    for _, _, _, fn, _ in PROFIEL[sleutel]:
        for inst in fn(k):
            d = _dids(inst)
            if did in d:
                return d
    return {did}


def _mac_beperking(f: dict) -> dict | None:
    for x in f['conf']:
        o = str(x.get('@odata.type') or '')
        if not x.get('priority') and o.endswith('deviceEnrollmentPlatformRestrictionsConfiguration'):
            return {'id': x['id'], 'odata': o, 'field': 'macOSRestriction', 'v': x.get('macOSRestriction') or {}}
        if not x.get('priority') and o.endswith('deviceEnrollmentPlatformRestrictionConfiguration') and str(x.get('platformType') or '').lower() in ('mac', 'macos'):
            return {'id': x['id'], 'odata': o, 'field': 'platformRestriction', 'v': x.get('platformRestriction') or {}}
    return None


ADE_NAAM = 'Justdata - Mac'


def _ade_goed(t: dict) -> dict | None:
    """Het profiel dat nieuwe Macs uit deze koppeling krijgen."""
    return next((p for p in t['profielen'] if p['id'] == t['standaard'] and str(p.get('@odata.type') or '').endswith('depMacOSEnrollmentProfile')), None)


def _nieuw(f: dict) -> list[dict]:
    uit = []
    w = _mac_beperking(f)
    if w:
        dicht = w['v'].get('platformBlocked')
        uit.append(_punt('Macs mogen zich inschrijven', 'mist' if dicht else 'ok', 'Macs zijn nu geblokkeerd in Intune' if dicht else
                         'Privé-Macs niet. Meld bestaande Macs onderaan eerst aan met hun serienummer' if w['v'].get('personalDeviceEnrollmentBlocked') else ''))
    if 'ade' in f['fouten']:
        return [*uit, _punt('Gekoppeld met Apple Business', 'onbekend', f['fouten']['ade'])]
    klaar = [t for t in f['ade'] if A.ade_beeld(t)['state'] in ('ok', 'bijna')]
    if not klaar:
        return [*uit, _punt('Gekoppeld met Apple Business', 'mist', 'Doe eerst stap 2 van de Apple-koppeling hierboven')]
    uit.append(_punt('Gekoppeld met Apple Business', 'ok'))
    for t in klaar:
        p, van = _ade_goed(t), f" ({A.ade_beeld(t)['name']})" if len(klaar) > 1 else ''
        uit.append(_punt('Nieuwe Macs richten zichzelf in' + van, 'ok' if p else 'mist', '' if not p or p.get('displayName') == ADE_NAAM else f"Via '{p.get('displayName')}'"))
    return uit


NALEVING = [('Schijf versleuteld', 'storageRequireEncryption', True), ('Firewall aan', 'firewallEnabled', True), ('Beveiliging van macOS zelf aan', 'systemIntegrityProtectionEnabled', True),
            ('Wachtwoord verplicht, minstens 8 tekens', 'passwordMinimumLength', 8), (f'Minstens macOS {MIN_MACOS.split(".")[0]}', 'osMinimumVersion', MIN_MACOS)]


def _versie(v) -> tuple:
    return tuple(int(x) for x in re.findall(r'\d+', str(v or ''))[:3])


def _naleving(f: dict) -> list[dict]:
    uit = []
    for tekst, veld, wil in NALEVING:
        def goed(p: dict) -> bool:
            v = p.get(veld)
            return bool(v) if wil is True else bool(p.get('passwordRequired')) and (v or 0) >= wil if isinstance(wil, int) else bool(v) and _versie(v) >= _versie(wil)
        beste = ('mist', '')
        for p in f['cp']:
            alle, groep = K._voor(p.get('assignments'), f['groepen'])
            if not (alle or groep) or not goed(p):
                continue
            if alle:
                beste = ('ok', '' if str(p.get('displayName')).startswith(VOOR) else f"Via '{p.get('displayName')}'")
                break
            beste = ('deels', f'Geldt alleen voor {groep}')
        uit.append(_punt(tekst, *beste))
    return uit


def _app_van(f: dict, sleutel: str) -> list[dict]:
    soort = {'office': 'macOSOfficeSuiteApp', 'edge': 'macOSMicrosoftEdgeApp'}[sleutel]
    return [a for a in f['apps'] if str(a.get('@odata.type') or '').endswith(soort)]


def _app_oordeel(f: dict, sleutel: str) -> list[dict]:
    beste = ('mist', '')
    for a in _app_van(f, sleutel):
        alle, groep = K._voor([x for x in a.get('assignments') or [] if x.get('intent') == 'required'], f['groepen'])
        if alle:
            beste = ('ok', '')
            break
        beste = ('deels', f'Alleen voor {groep}') if groep else beste if beste[0] == 'deels' else ('mist', 'De app staat klaar, maar wordt niet vanzelf geïnstalleerd')
    return [_punt('Staat vanzelf op elke Mac', *beste)]


def _script_oordeel(f: dict, tekst: str, herken: str, naam: str) -> tuple[dict, dict | None]:
    """(punt, script dat het regelt)."""
    if 'scripts' in f['fouten']:
        return _punt(tekst, 'onbekend', f['fouten']['scripts']), None
    beste, wie = ('mist', ''), None
    for s in f['scripts']:
        if s.get('displayName') != naam and not re.search(herken, D.tekst_van(s), re.I):
            continue
        alle, groep = K._voor(s.get('assignments'), f['groepen'])
        if alle or groep == MAC_GROEP:
            return _punt(tekst, 'ok', '' if s.get('displayName') == naam else f"Via '{s.get('displayName')}'"), s
        if groep and beste[0] == 'mist':
            beste, wie = ('deels', f'Alleen voor {groep}'), s
    return _punt(tekst, *beste), wie


def _edr(f: dict) -> list[dict]:
    tekst = 'Elke Mac in Datto RMM heeft Datto EDR'
    if 'rmm' in f['fouten'] or 'datto' in f['fouten']:
        return [_punt(tekst, 'onbekend', 'Datto RMM is nu niet te lezen')]
    if not f['rmm']:
        return [_punt(tekst, 'mist', 'Er staan nog geen Macs van deze klant in Datto RMM')]
    zonder = [d for d in f['rmm'] if 'datto' not in str(d.get('av') or '').lower() or 'notrunning' in str(d.get('avStatus') or '').lower().replace('_', '').replace(' ', '')]
    namen = ', '.join(str(d.get('name')) for d in zonder[:5]) + (f' en nog {len(zonder) - 5}' if len(zonder) > 5 else '')
    return [_punt(tekst, 'mist' if len(zonder) == len(f['rmm']) else 'deels', 'Nog niet op ' + namen) if zonder else _punt(tekst, 'ok', f"{len(f['rmm'])} {'Mac' if len(f['rmm']) == 1 else 'Macs'}")]


def _punten(f: dict, sleutel: str) -> list[dict]:
    if sleutel == 'nieuw':
        return _nieuw(f)
    if sleutel == 'naleving':
        return _naleving(f)
    if sleutel == 'edr':
        return _edr(f)
    if sleutel in ('office', 'edge'):
        return _app_oordeel(f, sleutel)
    if sleutel == 'portal':
        return [_script_oordeel(f, 'Staat vanzelf op elke Mac', r'linkid=853070|CompanyPortal[^\n]*\.pkg', PORTAL_NAAM)[0]]
    k = {'tenant': f['tenant'], 'beheerder': False}
    uit = [_oordeel(tekst, did, wil, f, _blok(sleutel, did, k)) for _, _, _, _, punten in PROFIEL[sleutel] for tekst, did, wil in punten]
    if sleutel == 'rmm':
        p, s = _script_oordeel(f, 'Nieuwe Macs krijgen vanzelf Datto RMM', r'rmm\.datto\.com/download-agent/mac|centrastage', RMM_NAAM)
        site, mijn = D.site_van(s) if s else '', {x['uid']: x['name'] for x in f['datto']}
        if s and site and site not in mijn:
            p = _punt(p['text'], 'mist' if s.get('displayName') == RMM_NAAM else 'anders', f"'{s.get('displayName')}' zet ze bij een andere Datto-site")
        elif p['s'] == 'ok' and site:
            p['why'] = f'In Datto bij {mijn[site]}'
        uit.insert(0, p)
    return uit


def _beheerder_nu(f: dict) -> bool:
    """Wat er nu voor nieuwe Macs is gekozen: is de medewerker daar beheerder?"""
    for t in f['ade']:
        p = _ade_goed(t)
        if p:
            return not p.get('setPrimarySetupAccountAsRegularUser')
    return any(x['v'] == '_1' for x in f['gezet'].get(_E + '_platformsso_newuserauthorizationmode') or [])


def _anderen(f: dict) -> list[dict]:
    """Profielen van een ander die iets uit de standaard al regelen: {id, name, who, covers, extra: aantal andere instellingen}. Alleen wat elkaar in de weg zit."""
    k, uit, van_ons = {'tenant': f['tenant'], 'beheerder': False}, {}, set()
    for sleutel, profielen in PROFIEL.items():
        for _, _, _, fn, _ in profielen:
            alle = {d for inst in fn(k) for d in _dids(inst)}
            van_ons |= alle
            for did in {d for d in alle if not _optelbaar(d)}:
                for x in f['gezet'].get(did) or []:
                    if not x['eigen']:
                        y = uit.setdefault(x['pid'], {'id': x['pid'], 'name': x['pol'], 'who': 'iedereen' if x['alle'] else x['groep'], 'covers': [], 'extra': 0})
                        if sleutel not in y['covers']:
                            y['covers'].append(sleutel)
    for did, rijen in f['gezet'].items():   # wat er nog meer in staat; dat valt weg als het profiel uitgaat
        for pid in {x['pid'] for x in rijen} & set(uit) if did not in van_ons else ():
            uit[pid]['extra'] += 1
    return sorted(uit.values(), key=lambda x: x['name'].lower())


def _stand(c: Ctx) -> dict:
    lic = K._licentie(c.g.all('/subscribedSkus'))
    if not lic['intune']:
        return {'license': lic, 'parts': [], 'devices': 0}
    f = _feiten(c)
    delen = []
    for k, groep, titel, wat, merkt in DELEN:
        if groep == 'Datto' and not f['datto'] and 'datto' not in f['fouten']:   # neemt Datto RMM niet af
            continue
        try:
            p = _punten(f, k)
        except Exception as e:  # noqa: BLE001   een onderdeel dat niet te lezen is houdt de rest niet tegen
            log.warning('Standaardinrichting Mac %s: %s', k, e)
            p = [_punt('Kon niet worden gecontroleerd', 'onbekend', str(e)[:160])]
        kan = k not in ZELF and not (k == 'nieuw' and not any(A.ade_beeld(t)['state'] in ('ok', 'bijna') for t in f['ade']) and all(x['s'] == 'ok' or 'Apple Business' in x['text'] for x in p))
        delen.append({'key': k, 'group': groep, 'title': titel, 'what': wat, 'notice': merkt, 'state': K._samen(p), 'points': p, 'self': k in ZELF,
                      'todo': sum(x['s'] in ('mist', 'deels') or x['s'] == 'anders' and bool(x['pid']) for x in p) if kan else 0})
    macs = [{'id': d['id'], 'name': d.get('deviceName') or '', 'serial': d.get('serialNumber') or '', 'user': d.get('userDisplayName') or '', 'os': d.get('osVersion') or '', 'encrypted': bool(d.get('isEncrypted')),
             'compliant': d.get('complianceState') or '', 'company': str(d.get('managedDeviceOwnerType') or '').lower() == 'company', 'old': bool(d.get('osVersion')) and _versie(d['osVersion']) < _versie(MIN_MACOS)} for d in f['dev']]
    w = _mac_beperking(f)
    nieuw = [p for p in (_ade_goed(t) for t in f['ade']) if p]
    return {'license': lic, 'parts': delen, 'devices': len(macs), 'macs': sorted(macs, key=lambda m: m['name'].lower()), 'cert': A.cert_beeld(f), 'ade': [A.ade_beeld(t) for t in f['ade']],
            'adeError': f['fouten'].get('ade') or '', 'datto': f['datto'], 'inRmm': len(f['rmm']), 'admin': _beheerder_nu(f), 'phone': next((p.get('supportPhoneNumber') for p in nieuw if p.get('supportPhoneNumber')), ''),
            'adeOther': next((p.get('displayName') or 'naamloos' for p in nieuw if p.get('displayName') != ADE_NAAM), ''), 'existing': _anderen(f), 'unread': sorted(set(f['nietGelezen'])),
            'personalBlocked': bool(w and w['v'].get('personalDeviceEnrollmentBlocked')), 'minMacos': MIN_MACOS.split('.')[0]}


@api('mstd.stand')
def mstd_stand(c: Ctx, b: dict) -> dict:
    """Alleen lezen: de Apple-koppeling en per onderdeel wat er goed staat en wat er ontbreekt."""
    return _probeer(c, lambda: c.t.cache('mstd.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


# ---------------------------------------------------------------- maken
def _waarheen(c: Ctx, doel: dict, soort: str) -> dict:
    if doel['kind'] != 'all_devices':
        return K._doel(doel)
    if soort == 'gebruikers':
        return {'@odata.type': G + 'allLicensedUsersAssignmentTarget'}
    if soort == 'zakelijk':
        return K._doel({'kind': 'group', 'groupId': K._groep_op_regel(c, MAC_GROEP, MAC_REGEL)})
    return K._doel(doel)


def _elders(inst: dict, f: dict, wil: dict) -> bool:
    """Regelt een ander profiel (een deel van) dit blok al voor iedereen, of juist anders? Dan blijft de app eraf."""
    for did in _dids(inst):
        if _optelbaar(did):
            return False
        for x in f['gezet'].get(did) or []:
            if not x['eigen'] and (x['alle'] or did in wil and not _goed(wil[did], x['v'], f['tenant'])):
                return True
    return False


def _profielen(c: Ctx, f: dict, sleutel: str, doel: dict, k: dict) -> str:
    n, over = 0, 0
    for naam, tech, waar, fn, punten in PROFIEL[sleutel]:
        naam, alles, wil = VOOR + naam, fn(k), {d: w for _, d, w in punten}
        inst = [x for x in alles if not _elders(x, f, wil)]
        over += len(alles) - len(inst)
        oud = next((p for p in f['sc'] if p.get('name') == naam), None)
        if not inst:
            if oud and doel['kind'] == 'all_devices':
                c.g.delete(f"{CAT}/{oud['id']}")
            continue
        body = {'name': naam, 'description': UITLEG, 'platforms': 'macOS', 'technologies': tech, 'roleScopeTagIds': ['0'],
                'settings': [{'@odata.type': G + 'deviceManagementConfigurationSetting', 'settingInstance': x} for x in inst]}
        if oud:
            c.g.req('PUT', f"{CAT}/{oud['id']}", body)
            pid = oud['id']
        else:
            pid = c.g.post(CAT, body)['id']
        try:
            naar = _waarheen(c, doel, waar)
            K._nog_eens(lambda: c.g.post(f'{CAT}/{pid}/assign', {'assignments': [{'target': naar}]}))
        except ApiFout:
            if not oud:   # niets half achterlaten
                c.g.delete(f'{CAT}/{pid}')
            raise
        c.L(f"Intune-profiel '{naam}' {'bijgewerkt' if oud else 'aangemaakt'}.")
        n += 1
    return (('Ingesteld.' if n else 'Alles is al geregeld in bestaande profielen.')
            + (f" {over} {'instelling staat' if over == 1 else 'instellingen staan'} al in een ander profiel." if n and over else ''))


def _script(c: Ctx, f: dict, naam: str, bestand: str, inhoud: str, naar: dict) -> None:
    body = {'@odata.type': G + 'deviceShellScript', 'displayName': naam, 'description': UITLEG, 'runAsAccount': 'system', 'fileName': bestand, 'executionFrequency': 'PT0S', 'retryCount': 3,
            'blockExecutionNotifications': True, 'roleScopeTagIds': ['0'], 'scriptContent': base64.b64encode(inhoud.replace('\r\n', '\n').encode('utf-8')).decode('ascii')}
    oud = next((s for s in f['scripts'] if s.get('displayName') == naam), None)
    if oud:
        c.g.patch(f"{SCRIPTS}/{oud['id']}", body)
        sid = oud['id']
    else:
        sid = c.g.post(SCRIPTS, body)['id']
    try:
        K._nog_eens(lambda: c.g.post(f'{SCRIPTS}/{sid}/assign', {'deviceManagementScriptAssignments': [{'@odata.type': G + 'deviceManagementScriptAssignment', 'target': naar}]}))
    except ApiFout:
        if not oud:
            c.g.delete(f'{SCRIPTS}/{sid}')
        raise
    c.L(f"Mac-script '{naam}' {'bijgewerkt' if oud else 'aangemaakt'}.")


def _rmm_zet(c: Ctx, f: dict, doel: dict, k: dict) -> str:
    if 'datto' in f['fouten']:
        raise ApiFout('Datto RMM is nu niet te lezen: ' + f['fouten']['datto'][:200])
    if 'scripts' in f['fouten']:
        raise ApiFout('De Mac-scripts in Intune zijn niet te lezen: ' + f['fouten']['scripts'][:200])
    if not f['datto']:
        raise ApiFout('Deze klant heeft geen site in Datto RMM.')
    site = next((s for s in f['datto'] if s['uid'] == k['site'].lower()), None) if k['site'] else f['datto'][0] if len(f['datto']) == 1 else None
    if not site:
        raise ApiFout(f"Deze klant heeft {len(f['datto'])} sites in Datto RMM. Kies bij welke de Macs horen.")
    inhoud = rmm_script(site['uid'], _adres(site['uid']))
    _profielen(c, f, 'rmm', doel, k)   # eerst de toestemmingen, dan pas het programma
    ander = next((s for s in f['scripts'] if s.get('displayName') != RMM_NAAM and D.site_van(s) == site['uid'] and K._voor(s.get('assignments'), f['groepen'])[0]), None)
    if ander:
        return f"Toestemmingen ingesteld. Het installeren regelt '{ander.get('displayName')}' al."
    _script(c, f, RMM_NAAM, 'justdata-datto-rmm.sh', inhoud, _waarheen(c, doel, 'zakelijk'))
    return f"Zakelijke Macs komen vanzelf in Datto RMM bij {site['name']}."


def _app_zet(c: Ctx, f: dict, sleutel: str, doel: dict) -> str:
    apps = _app_van(f, sleutel)
    a = next((x for x in apps if any(t.get('intent') == 'required' for t in x.get('assignments') or [])), None) or (apps[0] if apps else None)
    nieuw = not a
    if nieuw:
        a = c.g.post(APPS, {'@odata.type': G + 'macOSOfficeSuiteApp', 'displayName': 'Microsoft 365-apps voor Mac', 'description': 'Word, Excel, PowerPoint, Outlook, OneNote, Teams en OneDrive. ' + UITLEG, 'publisher': 'Microsoft'}
                     if sleutel == 'office' else {'@odata.type': G + 'macOSMicrosoftEdgeApp', 'displayName': 'Microsoft Edge voor Mac', 'description': 'Browser. ' + UITLEG, 'publisher': 'Microsoft', 'channel': 'stable'})
    wil, al = K._doel(doel), a.get('assignments') or []
    zelfde = lambda t: (t.get('target') or {}).get('@odata.type') == wil['@odata.type'] and (t.get('target') or {}).get('groupId') == wil.get('groupId')   # noqa: E731
    houd = [{'@odata.type': G + 'mobileAppAssignment', **{x: t[x] for x in ('intent', 'target', 'settings') if t.get(x) is not None}} for t in al if not zelfde(t)]
    houd.append({'@odata.type': G + 'mobileAppAssignment', 'intent': 'required', 'target': wil})
    try:
        K._nog_eens(lambda: c.g.post(f"{APPS}/{a['id']}/assign", {'mobileAppAssignments': houd}), 9)
    except ApiFout:
        if nieuw:
            c.g.delete(f"{APPS}/{a['id']}")
        raise
    c.L(f"App '{TITEL[sleutel]}' voor Macs {'toegevoegd en ' if nieuw else ''}toegewezen.")
    return 'Wordt vanzelf geïnstalleerd.'


def _naleving_zet(c: Ctx, f: dict, doel: dict) -> str:
    naam = VOOR + 'Veiligheid'
    body = {'@odata.type': G + 'macOSCompliancePolicy', 'displayName': naam, 'description': UITLEG, 'roleScopeTagIds': ['0'], 'passwordRequired': True, 'passwordBlockSimple': True, 'passwordMinimumLength': 8,
            'passwordRequiredType': 'deviceDefault', 'osMinimumVersion': MIN_MACOS, 'systemIntegrityProtectionEnabled': True, 'storageRequireEncryption': True, 'firewallEnabled': True}
    oud = next((p for p in f['cp'] if p.get('displayName') == naam), None)
    if oud:
        c.g.patch(f"{CP}/{oud['id']}", body)
        pid = oud['id']
    else:   # Intune eist bij het maken wat er gebeurt met een Mac die niet voldoet: na 3 dagen als onveilig markeren
        pid = c.g.post(CP, {**body, 'scheduledActionsForRule': [{'ruleName': 'PasswordRequired', 'scheduledActionConfigurations': [
            {'actionType': 'block', 'gracePeriodHours': 72, 'notificationTemplateId': '', 'notificationMessageCCList': []}]}]})['id']
    try:
        K._nog_eens(lambda: c.g.post(f'{CP}/{pid}/assign', {'assignments': [{'target': K._doel(doel)}]}))
    except ApiFout:
        if not oud:
            c.g.delete(f'{CP}/{pid}')
        raise
    c.L(f"Nalevingsbeleid '{naam}' {'bijgewerkt' if oud else 'aangemaakt'}.")
    return 'Ingesteld. Een Mac die niet voldoet, krijgt drie dagen de tijd.'


def ade_profiel(beheerder: bool, telefoon: str) -> dict:
    """Wat een nieuwe Mac doet bij de eerste keer aanzetten. De medewerker logt in met het werkaccount (moderne aanmelding, dus ook met MFA)."""
    over = ('appleIdDisabled', 'applePayDisabled', 'siriDisabled', 'diagnosticsDisabled', 'displayToneSetupDisabled', 'privacyPaneDisabled', 'screenTimeScreenDisabled', 'registrationDisabled', 'fileVaultDisabled',
            'iCloudDiagnosticsDisabled', 'iCloudStorageDisabled', 'chooseYourLockScreenDisabled', 'autoUnlockWithWatchDisabled', 'zoomDisabled', 'termsAndConditionsDisabled')
    uit = {'@odata.type': G + 'depMacOSEnrollmentProfile', 'displayName': ADE_NAAM, 'description': UITLEG, 'requiresUserAuthentication': True, 'configurationWebUrl': True, 'enableAuthenticationViaCompanyPortal': False,
           'requireCompanyPortalOnSetupAssistantEnrolledDevices': False, 'supervisedModeEnabled': True, 'isMandatory': True, 'profileRemovalDisabled': True, 'waitForDeviceConfiguredConfirmation': True,
           'supportDepartment': 'Justdata', 'supportPhoneNumber': telefoon, **dict.fromkeys(over, True), 'touchIdDisabled': False, 'passCodeDisabled': False,
           'skipPrimarySetupAccountCreation': False, 'setPrimarySetupAccountAsRegularUser': not beheerder, 'dontAutoPopulatePrimaryAccountInfo': False,
           'primaryAccountFullName': '{{username}}', 'primaryAccountUserName': '{{partialupn}}', 'enableRestrictEditing': False}
    if not beheerder:   # macOS eist minstens een beheerder: een verborgen account met per Mac een eigen wachtwoord, dat Intune maakt en bewaart
        uit |= {'adminAccountUserName': BEHEERDER, 'adminAccountFullName': 'Justdata beheer', 'hideAdminAccount': True, 'depProfileAdminAccountPasswordRotationSetting': {
            '@odata.type': G + 'depProfileAdminAccountPasswordRotationSetting', 'autoRotationPeriodInDays': 180, 'depProfileDelayAutoRotationSetting': {
                '@odata.type': G + 'depProfileDelayAutoRotationSetting', 'onRetrievalAutoRotatePasswordEnabled': True, 'onRetrievalDelayAutoRotatePasswordInHours': 24}}}
    return uit


def _nieuw_zet(c: Ctx, f: dict, k: dict) -> str:
    gedaan = []
    w = _mac_beperking(f)
    if w and w['v'].get('platformBlocked'):
        in_restrict_set(c, {'id': w['id'], 'odata': w['odata'], 'field': w['field'], 'platform': 'mac', 'blocked': False, 'personalBlocked': w['v'].get('personalDeviceEnrollmentBlocked'),
                            'min': w['v'].get('osMinimumVersion'), 'max': w['v'].get('osMaximumVersion')})
        gedaan.append('Macs toegestaan')
    if 'ade' in f['fouten']:
        raise ApiFout('De koppeling met Apple Business is niet te lezen: ' + f['fouten']['ade'][:200])
    klaar = [t for t in f['ade'] if A.ade_beeld(t)['state'] in ('ok', 'bijna')]
    if not klaar and not gedaan:
        raise ApiFout('Koppel eerst Apple Business (stap 2 bovenaan). Daarna kan de app nieuwe Macs klaarzetten.')
    for t in klaar:
        basis = f"{A.ADE}/{t['id']}/enrollmentProfiles"
        ander = _ade_goed(t)
        eigen = next((p for p in t['profielen'] if p.get('displayName') == ADE_NAAM and str(p.get('@odata.type') or '').endswith('depMacOSEnrollmentProfile')), None)
        if ander and ander is not eigen and not k['adeVervang']:
            gedaan.append(f"'{ander.get('displayName')}' blijft het profiel voor nieuwe Macs")
            continue
        body = ade_profiel(k['beheerder'], k['telefoon'])
        if eigen:
            c.g.patch(f"{basis}/{eigen['id']}", body)
            pid = eigen['id']
        else:
            pid = c.g.post(basis, body)['id']
        K._nog_eens(lambda: c.g.post(f'{basis}/{pid}/setDefaultProfile'))
        # Macs die al in Apple Business stonden, krijgen het standaardprofiel niet vanzelf; zonder profiel mislukt hun eerste keer aanzetten
        try:
            los = [x['serialNumber'] for x in c.g.all(f"{A.ADE}/{t['id']}/importedAppleDeviceIdentities") if x.get('serialNumber') and str(x.get('platform') or '').lower() == 'macos' and not x.get('requestedEnrollmentProfileId')]
            for i in range(0, len(los), 100):
                c.g.post(f'{basis}/{pid}/updateDeviceProfileAssignment', {'deviceIds': los[i:i + 100]})
            if los:
                gedaan.append(f"{len(los)} {'Mac' if len(los) == 1 else 'Macs'} uit Apple Business klaargezet")
        except ApiFout as e:
            log.info('Standaardinrichting Mac: bestaande Macs in Apple Business niet toegewezen: %s', str(e)[:160])
            gedaan.append('kijk in Intune of Macs die al in Apple Business stonden dit profiel hebben')
        gedaan.append('nieuwe Macs richten zichzelf in')
        c.L(f"Inschrijvingsprofiel '{ADE_NAAM}' voor nieuwe Macs {'bijgewerkt' if eigen else 'aangemaakt'} (medewerker is {'beheerder' if k['beheerder'] else 'gewone gebruiker'}).")
    t = ', '.join(gedaan)
    return t[:1].upper() + t[1:] + '.'


def _uitzetten(c: Ctx, f: dict, sleutel: str, wie: list) -> tuple[list, list]:
    """Gekozen profielen van een ander die dit onderdeel regelen: [(pid, naam, oude toewijzing)]. Weggehaald wordt pas als het nieuwe klaarstaat."""
    weg = [x for x in _anderen(f) if x['id'] in wie and sleutel in x['covers']]
    ids = {x['id'] for x in weg}
    f['gezet'] = {d: [x for x in rijen if x['pid'] not in ids] for d, rijen in f['gezet'].items()}
    return weg, [x['name'] for x in weg]


def _uitvoeren(c: Ctx, sleutel: str, k: dict) -> dict:
    klussen.stap(c, 'Kijken wat er nu staat', 0.05)
    f = _probeer(c, lambda: _feiten(c))
    klussen.stap(c, 'Inrichten', 0.3)
    k = {**k, 'tenant': f['tenant']}
    doel = k['doel']
    weg, namen = _uitzetten(c, f, sleutel, k['uit']) if doel['kind'] == 'all_devices' else ([], [])   # bij een proefgroep zou de rest ineens zonder zitten
    if sleutel == 'nieuw':
        t = _probeer(c, lambda: _nieuw_zet(c, f, k))
    elif sleutel == 'naleving':
        t = _probeer(c, lambda: _naleving_zet(c, f, doel))
    elif sleutel in ('office', 'edge'):
        t = _probeer(c, lambda: _app_zet(c, f, sleutel, doel))
    elif sleutel == 'portal':
        if 'scripts' in f['fouten']:
            raise ApiFout('De Mac-scripts in Intune zijn niet te lezen: ' + f['fouten']['scripts'][:200])
        _probeer(c, lambda: _script(c, f, PORTAL_NAAM, 'justdata-bedrijfsportal.sh', PORTAL_SCRIPT, _waarheen(c, doel, 'macs')))
        t = 'Wordt vanzelf geïnstalleerd.'
    elif sleutel == 'rmm':
        t = _probeer(c, lambda: _rmm_zet(c, f, doel, k))
    else:
        t = _probeer(c, lambda: _profielen(c, f, sleutel, doel, k))
    for x in weg:
        soort, pid = x['id'].split(':', 1)
        pad = CAT if soort == 'sc' else BETA + '/deviceManagement/deviceConfigurations'
        _probeer(c, lambda: c.g.post(f'{pad}/{pid}/assign', {'assignments': []}))
        c.L(f"Intune-profiel '{x['name']}' uitgezet (toewijzing weg, het profiel staat er nog).")
    c.t.weg('mstd.stand', 'in.profielen', 'in.apps', 'in.inschrijving')
    return {'tekst': t + (' Uitgezet: ' + ', '.join(namen) + '.' if namen else '')}


@api('mstd.zet')
def mstd_zet(c: Ctx, b: dict) -> dict:
    """{parts: [sleutel], target?: {groupId, name}, admin: medewerker is beheerder op een nieuwe Mac, phone: nummer servicedesk, site: Datto-site, off: [id van profielen die uit mogen], adeReplace}: klus."""
    volg = [k for k, *_ in DELEN if k not in ZELF]
    delen = sorted({str(x) for x in b.get('parts') or []} & set(volg), key=volg.index)
    if not delen:
        raise ApiFout('Kies minimaal één onderdeel.')
    tel = re.sub(r'[^\d+ ()-]', '', str(b.get('phone') or '')).strip()[:30]
    if 'nieuw' in delen and len(re.sub(r'\D', '', tel)) < 8:
        raise ApiFout('Vul het telefoonnummer van de servicedesk in; dat staat op een nieuwe Mac als er iets misgaat.')
    if not K._licentie(c.g.all('/subscribedSkus'))['intune']:
        raise ApiFout('Deze klant heeft geen licentie met Intune (zoals Microsoft 365 Business Premium).')
    t = b.get('target') or {}
    k = {'doel': {'kind': 'group', 'groupId': str(t['groupId'])} if t.get('groupId') else dict(K.ALLE), 'beheerder': bool(b.get('admin')), 'telefoon': tel, 'site': str(b.get('site') or ''),
         'uit': [str(x) for x in b.get('off') or []], 'adeVervang': bool(b.get('adeReplace'))}
    c.L(f"Standaardinrichting Mac gestart: {', '.join(TITEL[x] for x in delen)}" + (f" (proefgroep {t.get('name') or ''})" if t.get('groupId') else '') + '.')
    return klussen.start(c, 'Standaardinrichting Mac', delen, lambda sub, x: {'key': x, **_uitvoeren(sub, x, k)}, lambda x: TITEL[x], tegelijk=1)


# ---------------------------------------------------------------- bestaande Macs
@api('mstd.serie')
def mstd_serie(c: Ctx, b: dict) -> dict:
    """{serials: [..]}: bestaande Macs vooraf aanmelden als zakelijk, zodat ze bij het inschrijven meteen Datto RMM en alles voor zakelijke Macs krijgen."""
    alle = list(dict.fromkeys(re.sub(r'[^A-Z0-9]', '', str(x).upper()) for x in b.get('serials') or []))
    goed = [x for x in alle if 8 <= len(x) <= 14]
    if not goed or len(goed) != len([x for x in alle if x]):
        raise ApiFout('Een serienummer van Apple heeft 8 tot 14 letters en cijfers (Apple-menu > Over deze Mac). Controleer: ' + ', '.join(x for x in alle if x and x not in goed)[:200])
    if len(goed) > 500:
        raise ApiFout('Voer hooguit 500 serienummers tegelijk in.')
    r = _probeer(c, lambda: c.g.post(BETA + '/deviceManagement/importedDeviceIdentities/importDeviceIdentityList', {'overwriteImportedDeviceIdentities': False, 'importedDeviceIdentities': [
        {'@odata.type': G + 'importedDeviceIdentity', 'importedDeviceIdentifier': x, 'importedDeviceIdentityType': 'serialNumber', 'platform': 'macOS', 'description': 'Justdata beheer'} for x in goed]}))
    mis = [str(x.get('importedDeviceIdentifier')) for x in (r or {}).get('value') or [] if x.get('status') is False]
    c.L(f"{len(goed) - len(mis)} {'Mac' if len(goed) - len(mis) == 1 else 'Macs'} vooraf aangemeld als zakelijk." + (f" Niet gelukt: {', '.join(mis)}." if mis else ''))
    return {'done': len(goed) - len(mis), 'failed': mis}


@api('mstd.zakelijk')
def mstd_zakelijk(c: Ctx, b: dict) -> dict:
    """{ids}: Macs die al in Intune staan als zakelijk aanmerken."""
    ids = [str(x) for x in b.get('ids') or []][:200]
    if not ids:
        raise ApiFout('Kies minimaal één Mac.')
    namen = {d['id']: d.get('deviceName') or d['id'] for d in _probeer(c, lambda: c.g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'macOS'&$select=id,deviceName"))}
    if any(i not in namen for i in ids):
        raise ApiFout('Een van deze Macs staat niet meer in Intune. Vernieuw het scherm.')
    r = parallel({i: (lambda i=i: c.g.patch(f'{BETA}/deviceManagement/managedDevices/{i}', {'managedDeviceOwnerType': 'company'})) for i in ids})
    fout = [i for i in ids if isinstance(r[i], Exception)]
    for i in fout:
        c.L(f'FOUT {namen[i]}: {str(r[i])[:160]}')
    if len(fout) == len(ids):
        raise r[ids[0]]
    c.t.weg('mstd.stand', 'apparaten')
    c.L(f"Zakelijk gemaakt: {', '.join(namen[i] for i in ids if i not in fout)}.")
    return {'done': len(ids) - len(fout), 'failed': [namen[i] for i in fout]}
