"""Uitleg in gewone taal bij een policy of app (v2.163.1): wat doet het, voor wie geldt het, wat merken mensen en wat gebeurt er bij
overzetten. Gebruikt door Baselines > Overzetten (Bekijken en het voorbeeld). Werkt op de neutrale vorm (h_baselinebeleid.neutraal) en
geeft nooit een fout: wat niet herkend wordt, komt als leesbare 'instelling: waarde' in de lijst.

uitleg(item, namen) -> {kort, wat: [..], voor: [..], merk: [..], over: [..], let: [..], code}
`namen` (optioneel): {definitionId: weergavenaam, optie-id: weergavenaam} voor de settings catalog (Graph settingDefinitions).
"""
from __future__ import annotations

import base64
import re

MAX = 30
NUL = '00000000-0000-0000-0000-000000000000'
JA, NEE = 'ja', 'nee'

STAAT = {'enabled': 'aan', 'disabled': 'uit', 'enabledForReportingButNotEnforced': 'alleen rapporteren'}
GRANT = {'block': 'toegang blokkeren', 'mfa': 'meervoudige verificatie (MFA)', 'compliantDevice': 'een apparaat dat voldoet aan het Intune-beleid',
         'domainJoinedDevice': 'een hybride aan het domein gekoppeld apparaat', 'approvedApplication': 'een door Microsoft goedgekeurde app',
         'compliantApplication': 'een app met app-beveiligingsbeleid', 'passwordChange': 'het wachtwoord wijzigen'}
APPS = {'All': 'alle apps en diensten van Microsoft 365', 'Office365': 'Office 365 (Outlook, Teams, SharePoint, OneDrive e.d.)',
        'MicrosoftAdminPortals': 'de beheerportals van Microsoft', 'None': 'geen apps'}
ACTIES = {'urn:user:registersecurityinfo': 'het registreren van beveiligingsgegevens (MFA instellen)', 'urn:user:registerdevice': 'een apparaat registreren of koppelen'}
GEBRUIKERS = {'All': 'iedereen', 'GuestsOrExternalUsers': 'gasten en externe gebruikers', 'None': 'niemand'}
CLIENT = {'all': 'alle programma\'s', 'browser': 'de browser', 'mobileAppsAndDesktopClients': 'apps en desktopprogramma\'s',
          'exchangeActiveSync': 'Exchange ActiveSync (oude mail-apps op telefoons)', 'other': 'oude programma\'s (zoals IMAP, POP en SMTP)'}
PLATFORM = {'android': 'Android', 'iOS': 'iPhone/iPad', 'windows': 'Windows', 'macOS': 'macOS', 'linux': 'Linux', 'windowsPhone': 'Windows Phone', 'all': 'alle platforms'}
RISICO = {'high': 'hoog', 'medium': 'gemiddeld', 'low': 'laag', 'none': 'geen'}
ROLLEN = {'62e90394-69f5-4237-9190-012177145e10': 'Global Administrator', '194ae4cb-b126-40b2-bd5b-6091b380977d': 'Security Administrator',
          'f28a1f50-f6e7-4571-818b-6a12f2af6b6c': 'SharePoint Administrator', '29232cdf-9323-42fd-ade2-1d097af3e4de': 'Exchange Administrator',
          'b1be1c3e-b65d-4f19-8427-f6fa0d97feb9': 'Conditional Access Administrator', 'fe930be7-5e62-47db-91af-98c3a49a38b1': 'User Administrator',
          '729827e3-9c14-49f7-bb1b-9608f156bbb8': 'Helpdesk Administrator', '3a2c62db-5318-420d-8d74-23affee5d9d5': 'Intune Administrator',
          'e8611ab8-c189-46e8-94e1-60213ab1f814': 'Privileged Role Administrator', '9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3': 'Application Administrator',
          '158c047a-c907-4556-b7ef-446551a6b5f7': 'Cloud Application Administrator', 'c4e39bd9-1100-46d3-8c65-fb160da0071f': 'Authentication Administrator',
          '7be44c8a-adaf-4e2a-84d6-ab2649e08a13': 'Privileged Authentication Administrator', '966707d0-3269-4727-9be2-8c3a10f19b9d': 'Password Administrator',
          'b0f54661-2d74-4c50-afa3-1ec803f12efe': 'Billing Administrator', '17315797-102d-40b4-93e0-432062caca18': 'Compliance Administrator',
          'e6d1a23a-da11-4be4-9570-befc86d067a7': 'Compliance Data Administrator', '5d6b6bb7-de71-4623-b4af-96380a352509': 'Security Reader',
          'f2ef992c-3afb-46b9-b7cf-a126ee74c451': 'Global Reader', '892c5842-a9a6-463a-8041-72aa08ca3cf6': 'Cloud Device Administrator',
          '9f06204d-73c1-4d4c-880a-6edb90606fd8': 'Azure AD Joined Device Local Administrator', '69091246-20e8-4a56-aa4d-066075b2a7a8': 'Teams Administrator'}
LANDEN = {'NL': 'Nederland', 'BE': 'Belgie', 'DE': 'Duitsland', 'FR': 'Frankrijk', 'LU': 'Luxemburg', 'GB': 'Verenigd Koninkrijk', 'IE': 'Ierland',
          'US': 'Verenigde Staten', 'CA': 'Canada', 'ES': 'Spanje', 'PT': 'Portugal', 'IT': 'Italie', 'AT': 'Oostenrijk', 'CH': 'Zwitserland',
          'DK': 'Denemarken', 'SE': 'Zweden', 'NO': 'Noorwegen', 'FI': 'Finland', 'PL': 'Polen', 'CZ': 'Tsjechie', 'GR': 'Griekenland', 'TR': 'Turkije',
          'CN': 'China', 'RU': 'Rusland', 'IN': 'India', 'BR': 'Brazilie', 'AU': 'Australie', 'JP': 'Japan', 'MA': 'Marokko', 'SR': 'Suriname',
          'CW': 'Curacao', 'AW': 'Aruba', 'BG': 'Bulgarije', 'RO': 'Roemenie', 'HU': 'Hongarije', 'UA': 'Oekraine', 'IL': 'Israel', 'AE': 'Verenigde Arabische Emiraten'}
METHODE = {'password': 'wachtwoord', 'microsoftAuthenticatorPush': 'melding in Authenticator', 'softwareOath': 'code uit een app', 'hardwareOath': 'hardwaretoken',
           'sms': 'sms', 'voice': 'spraakoproep', 'fido2': 'passkey (FIDO2)', 'windowsHelloForBusiness': 'Windows Hello',
           'x509CertificateMultiFactor': 'certificaat', 'x509CertificateSingleFactor': 'certificaat', 'temporaryAccessPassOneTime': 'tijdelijke toegangspas',
           'temporaryAccessPassMultiUse': 'tijdelijke toegangspas', 'microsoftAuthenticatorPasswordless': 'Authenticator zonder wachtwoord',
           'federatedMultiFactor': 'externe MFA', 'federatedSingleFactor': 'externe aanmelding', 'email': 'e-mailcode', 'qrCodePin': 'QR-code met pincode'}
GAST = {'a0b1b346-4d3e-4e8b-98f8-753987be4970': 'gasten hebben dezelfde leesrechten als medewerkers',
        '10dae51f-b6af-4016-8d66-8c2a99b929b3': 'gasten zien beperkt informatie over andere gebruikers en groepen',
        '2af84b1e-32c8-42b7-82bc-daa82404023b': 'gasten zien alleen hun eigen gegevens (meest beperkt)'}
UITNODIGEN = {'everyone': 'iedereen, ook gasten zelf', 'adminsGuestInvitersAndAllMembers': 'alle medewerkers (gasten niet)',
              'adminsAndGuestInviters': 'alleen beheerders en mensen met de rol Guest Inviter', 'none': 'niemand'}
INTENT = {'required': 'verplicht (wordt automatisch geinstalleerd)', 'available': 'beschikbaar (zelf te installeren via de Bedrijfsportal)',
          'uninstall': 'wordt verwijderd', 'availableWithoutEnrollment': 'beschikbaar zonder inschrijving'}
APP_BEKEND = {'com.microsoft.office.outlook': 'Outlook', 'com.microsoft.teams': 'Teams', 'com.microsoft.skype.teams': 'Teams', 'com.microsoft.office.word': 'Word',
              'com.microsoft.office.excel': 'Excel', 'com.microsoft.office.powerpoint': 'PowerPoint', 'com.microsoft.skydrive': 'OneDrive',
              'com.microsoft.onedrive': 'OneDrive', 'com.microsoft.sharepoint': 'SharePoint', 'com.microsoft.emmx': 'Edge', 'com.microsoft.msedge': 'Edge',
              'com.microsoft.office.onenote': 'OneNote', 'com.microsoft.onenote': 'OneNote', 'com.microsoft.office.officehub': 'Microsoft 365 (Office)',
              'com.microsoft.office.officehubrow': 'Microsoft 365 (Office)', 'com.microsoft.todos': 'To Do', 'com.microsoft.planner': 'Planner',
              'com.microsoft.stream': 'Stream', 'com.microsoft.loop': 'Loop', 'com.microsoft.copilot': 'Copilot'}
ODATA = {'windows10GeneralConfiguration': 'Windows: algemene instellingen (apparaatbeperkingen)', 'windows10CustomConfiguration': 'Windows: eigen instellingen (OMA-URI)',
         'windows10EndpointProtectionConfiguration': 'Windows: eindpuntbeveiliging', 'windowsHealthMonitoringConfiguration': 'Windows: statusbewaking',
         'windowsUpdateForBusinessConfiguration': 'Windows: update-ring', 'windowsWifiConfiguration': 'Windows: wifi', 'windows81VpnConfiguration': 'Windows: VPN',
         'windows10VpnConfiguration': 'Windows: VPN', 'iosGeneralDeviceConfiguration': 'iPhone/iPad: apparaatbeperkingen', 'iosCustomConfiguration': 'iPhone/iPad: eigen profiel',
         'macOSCustomConfiguration': 'macOS: eigen profiel', 'macOSGeneralDeviceConfiguration': 'macOS: apparaatbeperkingen',
         'androidWorkProfileGeneralDeviceConfiguration': 'Android werkprofiel: apparaatbeperkingen', 'androidDeviceOwnerGeneralDeviceConfiguration': 'Android (volledig beheerd): apparaatbeperkingen',
         'windows10CompliancePolicy': 'Windows', 'iosCompliancePolicy': 'iPhone/iPad', 'androidWorkProfileCompliancePolicy': 'Android werkprofiel',
         'androidDeviceOwnerCompliancePolicy': 'Android (volledig beheerd)', 'macOSCompliancePolicy': 'macOS', 'androidCompliancePolicy': 'Android'}
SJABLOON = {'6078910e': 'Windows Firewall', 'e8c053d6': 'Regels voor het verkleinen van het aanvalsoppervlak (ASR)', '804339ad': 'Microsoft Defender Antivirus',
            '0385b795': 'Eindpuntdetectie en -reactie (EDR)', '46ddfc50': 'BitLocker (schijfversleuteling)', 'adc46e5a': 'Lokale beheerderswachtwoorden (LAPS)',
            'fcef01f2': 'Accountbeveiliging', 'a2f4a3b6': 'Account protection'}

# Bekende instellingen (Intune, app-beveiliging, Defender/Exchange, Purview): naam in gewone taal. Sleutels in kleine letters.
NAMEN = {
    # naleving
    'passwordrequired': 'Wachtwoord of pincode verplicht', 'passwordminimumlength': 'Minimale lengte wachtwoord/pincode', 'passwordrequiredtype': 'Soort wachtwoord',
    'passwordminutesofinactivitybeforelock': 'Vergrendelen na (minuten niet gebruikt)', 'passwordexpirationdays': 'Wachtwoord verloopt na (dagen)',
    'passwordpreviouspasswordblockcount': 'Aantal vorige wachtwoorden niet opnieuw', 'passwordblocksimple': 'Eenvoudige wachtwoorden (1234) blokkeren',
    'bitlockerenabled': 'BitLocker (schijfversleuteling) verplicht', 'securebootenabled': 'Secure Boot verplicht', 'codeintegrityenabled': 'Code-integriteit verplicht',
    'storagerequireencryption': 'Versleutelde opslag verplicht', 'osminimumversion': 'Minimale versie besturingssysteem', 'osmaximumversion': 'Maximale versie besturingssysteem',
    'activefirewallrequired': 'Firewall moet aan staan', 'defenderenabled': 'Microsoft Defender moet aan staan', 'antivirusrequired': 'Virusscanner verplicht',
    'antispywarerequired': 'Antispyware verplicht', 'rtpenabled': 'Realtimebeveiliging moet aan staan', 'signatureoutofdate': 'Virusdefinities moeten actueel zijn',
    'tpmrequired': 'TPM-chip verplicht', 'devicethreatprotectionenabled': 'Apparaatrisico controleren (Defender)', 'devicethreatprotectionrequiredsecuritylevel': 'Maximaal toegestaan apparaatrisico',
    'securityblockjailbrokendevices': 'Gejailbreakte/geroote apparaten blokkeren', 'firewallenabled': 'Firewall moet aan staan', 'gatekeeperallowedappsource': 'Toegestane app-bronnen (Gatekeeper)',
    'systemintegrityprotectionenabled': 'Systeemintegriteitsbeveiliging verplicht', 'requirehealthyboot': 'Veilige opstart verplicht',
    # app-beveiliging (MAM)
    'pinrequired': 'Pincode voor de werk-apps verplicht', 'minimumpinlength': 'Minimale lengte pincode', 'pincharset': 'Soort pincode',
    'simplepinblocked': 'Eenvoudige pincodes blokkeren', 'fingerprintblocked': 'Vingerafdruk in plaats van pincode niet toestaan',
    'databackupblocked': 'Back-up van werkgegevens (iCloud/Google) blokkeren', 'devicecompliancerequired': 'Alleen op niet-gejailbreakte apparaten',
    'managedbrowsertoopenlinksrequired': 'Links openen in Edge', 'saveasblocked': 'Opslaan als naar privé-opslag blokkeren',
    'allowedoutbounddatatransferdestinations': 'Gegevens delen met', 'allowedinbounddatatransfersources': 'Gegevens ontvangen van',
    'allowedoutboundclipboardsharinglevel': 'Kopiëren en plakken naar', 'printblocked': 'Afdrukken blokkeren', 'contactssyncblocked': 'Contactpersonen synchroniseren blokkeren',
    'periodofflinebeforeaccesscheck': 'Opnieuw controleren na offline (tijd)', 'periodofflinebeforewipeisenforced': 'Werkgegevens wissen na offline (tijd)',
    'periodbeforepinreset': 'Pincode vernieuwen na', 'maximumpinretries': 'Maximaal aantal pogingen pincode', 'encryptappdata': 'Werkgegevens versleutelen',
    'disableappencryptionifdeviceencryptionisenabled': 'Geen app-versleuteling als het apparaat al versleuteld is', 'minimumrequiredosversion': 'Minimale versie besturingssysteem',
    'minimumrequiredappversion': 'Minimale app-versie', 'appactionifdevicecompliancerequired': 'Actie als het apparaat gejailbreakt is',
    'screencaptureblocked': 'Schermafdrukken blokkeren', 'organizationalcredentialsrequired': 'Werkaccount verplicht om de app te openen',
    # Autopilot / inschrijving
    'devicenametemplate': 'Naam van nieuwe computers', 'language': 'Taal', 'extractHardwareHash'.lower(): 'Hardware-hash vastleggen',
    'hideprivacysettings': 'Privacyvragen overslaan', 'hideeula': 'Licentievoorwaarden overslaan', 'usertype': 'Gebruiker wordt', 'skipkeyboardselectionpage': 'Toetsenbordkeuze overslaan',
    'hideescapelink': 'Knop "andere account" verbergen', 'devicetype': 'Soort apparaat', 'limit': 'Maximaal aantal apparaten per gebruiker',
    'showinstallationprogress': 'Installatievoortgang tonen', 'blockdevicesetupretrybyuser': 'Opnieuw proberen door gebruiker blokkeren',
    'allowdeviceresetonfailure': 'Apparaat resetten bij een fout toestaan', 'allowlogcollectiononinstallfailure': 'Logboek verzamelen bij een fout',
    'installprogresstimeoutinminutes': 'Wachten op installatie (minuten)', 'allownonblockingappinstallation': 'Niet op alle apps wachten',
    'allowdeviceuseonInstallfailure'.lower(): 'Apparaat toch gebruiken bij een fout', 'state': 'Stand', 'pinminimumlength': 'Minimale lengte pincode',
    'pinmaximumlength': 'Maximale lengte pincode', 'securitydevicerequired': 'TPM-chip verplicht', 'unlockwithbiometricsenabled': 'Ontgrendelen met gezicht of vingerafdruk',
    'enhancedbiometricsstate': 'Verbeterde biometrie', 'remotepassportenabled': 'Telefoon als aanmeldmiddel',
    # updates
    'featureupdateversion': 'Windows-versie', 'qualityupdatesdeferralperiodindays': 'Kwaliteitsupdates uitstellen (dagen)', 'featureupdatesdeferralperiodindays': 'Functie-updates uitstellen (dagen)',
    'deadlineforqualityupdatesindays': 'Deadline kwaliteitsupdates (dagen)', 'deadlineforfeatureupdatesindays': 'Deadline functie-updates (dagen)',
    'deadlinegraceperiodindays': 'Respijt voor herstart (dagen)', 'approvaltype': 'Goedkeuren', 'deploymentdeferralindays': 'Uitstellen (dagen)',
    'expeditedupdatesettings': 'Versneld installeren',
    # scripts
    'runasaccount': 'Draait als', 'enforcesignaturecheck': 'Alleen ondertekende scripts', 'runas32bit': 'Als 32-bits proces', 'filename': 'Bestandsnaam',
    'executionfrequency': 'Hoe vaak', 'retrycount': 'Aantal herhalingen', 'blockexecutionnotifications': 'Geen meldingen tijdens uitvoeren',
    # filters
    'platform': 'Platform', 'rule': 'Regel',
    # Defender / Exchange
    'enablesafelinksforemail': 'Links in e-mail controleren', 'enablesafelinksforteams': 'Links in Teams controleren', 'enablesafelinksforoffice': 'Links in Office-bestanden controleren',
    'trackclicks': 'Klikken vastleggen', 'allowclickthrough': 'Toch doorklikken toestaan', 'scanurls': 'Links realtime scannen',
    'enableforinternalsenders': 'Ook voor interne e-mail', 'delivermessageafterscan': 'E-mail pas afleveren na de controle', 'disableurlrewrite': 'Links niet herschrijven',
    'donotrewriteurls': 'Deze links niet herschrijven', 'action': 'Actie', 'redirect': 'Doorsturen naar beheerder', 'redirectaddress': 'Doorstuuradres', 'enable': 'Aan',
    'enablemailboxintelligence': 'Postvakintelligentie (wie mailt normaal met wie)', 'enablemailboxintelligenceprotection': 'Bescherming op basis van postvakintelligentie',
    'enablespoofintelligence': 'Nagemaakte afzenders herkennen', 'phishthresholdlevel': 'Strengheid phishingfilter (1 = standaard, 4 = zeer streng)',
    'enabletargeteduserprotection': 'Bescherming tegen nadoen van belangrijke personen', 'targeteduserstoprotect': 'Personen die niet nagedaan mogen worden',
    'enableorganizationdomainsprotection': 'Bescherming tegen nadoen van de eigen domeinen', 'enabletargeteddomainsprotection': 'Bescherming tegen nadoen van andere domeinen',
    'targeteddomainstoprotect': 'Domeinen die niet nagedaan mogen worden', 'targeteduserprotectionaction': 'Actie bij nagedane persoon',
    'targeteddomainprotectionaction': 'Actie bij nagedaan domein', 'mailboxintelligenceprotectionaction': 'Actie bij postvakintelligentie',
    'enablefirstcontactsafetytips': 'Melding bij eerste contact met een afzender', 'enablesimilaruserssafetytips': 'Melding bij lijkende namen',
    'enablesimilardomainssafetytips': 'Melding bij lijkende domeinen', 'enableunusualcharacterssafetytips': 'Melding bij vreemde tekens',
    'enableunauthenticatedsender': 'Vraagteken bij niet-geverifieerde afzender', 'enableviatag': 'Label "via" tonen', 'authenticationfailaction': 'Actie bij mislukte verificatie',
    'spamaction': 'Spam', 'highconfidencespamaction': 'Zeker spam', 'phishspamaction': 'Phishing', 'highconfidencephishaction': 'Zeker phishing', 'bulkspamaction': 'Bulkmail',
    'bulkthreshold': 'Grens bulkmail (1 = streng, 9 = soepel)', 'spamzapenabled': 'Spam achteraf uit postvakken halen', 'phishzapenabled': 'Phishing achteraf uit postvakken halen',
    'quarantineretentionperiod': 'Bewaren in quarantaine (dagen)', 'inlinesafetytipsenabled': 'Veiligheidstips tonen', 'markasspambulkmail': 'Bulkmail als spam markeren',
    'allowedsenders': 'Altijd toegestane afzenders', 'allowedsenderdomains': 'Altijd toegestane domeinen', 'blockedsenders': 'Geblokkeerde afzenders',
    'blockedsenderdomains': 'Geblokkeerde domeinen', 'languageblocklist': 'Talen blokkeren', 'regionblocklist': 'Landen blokkeren', 'enablelanguageblocklist': 'Talen blokkeren',
    'enableregionblocklist': 'Landen blokkeren', 'increasescorewithimagelinks': 'Strenger bij afbeeldingslinks', 'testmodeaction': 'Testmodus',
    'autoforwardingmode': 'Automatisch doorsturen naar buiten', 'recipientlimitexternalperhour': 'Max. externe ontvangers per uur',
    'recipientlimitinternalperhour': 'Max. interne ontvangers per uur', 'recipientlimitperday': 'Max. ontvangers per dag', 'actionwhenthresholdreached': 'Actie bij overschrijden',
    'bccsuspiciousoutboundmail': 'Kopie van verdachte uitgaande mail', 'notifyoutboundspam': 'Melden bij uitgaande spam',
    'enablefilefilter': 'Gevaarlijke bestandstypes blokkeren', 'filetypes': 'Geblokkeerde bestandstypes', 'filetypeaction': 'Actie bij verboden bestandstype',
    'enableinternalsendernotifications': 'Interne afzender waarschuwen', 'enableexternalsendernotifications': 'Externe afzender waarschuwen', 'zapenabled': 'Malware achteraf uit postvakken halen',
    'mode': 'Modus', 'priority': 'Volgorde', 'fromscope': 'Afzender', 'senttoscope': 'Ontvanger', 'prependsubject': 'Onderwerp begint met',
    'applyhtmldisclaimertext': 'Tekst toevoegen aan het bericht', 'applyhtmldisclaimerlocation': 'Plaats van de tekst', 'applyhtmldisclaimerfallbackaction': 'Als toevoegen niet lukt',
    'setscl': 'Spamscore zetten (-1 = nooit spam)', 'rejectmessagereasontext': 'Weigeren met de tekst', 'deletemessage': 'Bericht verwijderen', 'redirectmessageto': 'Omleiden naar',
    'blindcopyto': 'Bcc naar', 'copyto': 'Kopie naar', 'moderatemessagebyuser': 'Eerst laten goedkeuren door', 'attachmentextensionmatcheswords': 'Bijlage met extensie',
    'subjectorbodycontainswords': 'Onderwerp of tekst bevat', 'subjectcontainswords': 'Onderwerp bevat', 'fromaddresscontainswords': 'Afzenderadres bevat',
    'senderdomainis': 'Afzenderdomein is', 'recipientdomainis': 'Ontvangerdomein is', 'setheadername': 'Kopregel', 'setheadervalue': 'Waarde kopregel',
    'quarantine': 'In quarantaine', 'stopruleprocessing': 'Daarna geen andere regels meer', 'senderaddresslocation': 'Afzender bekijken in', 'comments': 'Opmerking',
    'messagesizeover': 'Bericht groter dan', 'attachmenthasexecutablecontent': 'Bijlage bevat uitvoerbare code', 'headercontainsmessageheader': 'Kopregel',
    'headercontainswords': 'Kopregel bevat', 'exceptifsenderdomainis': 'Behalve afzenderdomein', 'exceptiffromaddresscontainswords': 'Behalve afzenderadres met',
    'exceptifsubjectcontainswords': 'Behalve onderwerp met',
    # Purview
    'retentionduration': 'Bewaartermijn', 'retentioncomplianceaction': 'Wat gebeurt er', 'expirationdateoption': 'Termijn telt vanaf', 'retentionduration2': 'Bewaartermijn',
    'exchangelocation': 'E-mail', 'sharepointlocation': 'SharePoint', 'onedrivelocation': 'OneDrive', 'teamschatlocation': 'Teams-chats', 'teamschannellocation': 'Teams-kanalen',
    'modernggrouplocation': 'Microsoft 365-groepen', 'moderngrouplocation': 'Microsoft 365-groepen', 'endpointdlplocation': 'Computers', 'onpremisesscannerdlplocation': 'Lokale bestanden',
    'restrictaccess': 'Toegang beperken', 'blockaccess': 'Toegang blokkeren', 'notifyuser': 'Gebruiker waarschuwen', 'generateincidentreport': 'Incidentrapport naar',
    'notifyusertype': 'Soort melding', 'contentcontainssensitiveinformation': 'Bevat gevoelige gegevens', 'accessscope': 'Gedeeld met', 'reportseveritylevel': 'Ernst',
    'recordtypes': 'Soorten activiteiten', 'operations': 'Activiteiten', 'userids': 'Gebruikers', 'unifiedauditlogingestionenabled': 'Auditlogboek (Unified Audit Log)',
    'mailboxauditing': 'Audit op postvakken',
}
WAARDEN = {'movetojmf': 'naar Ongewenste e-mail', 'quarantine': 'in quarantaine', 'delete': 'verwijderen', 'redirect': 'doorsturen', 'addxheader': 'kopregel toevoegen',
           'modifysubject': 'onderwerp aanpassen', 'nothing': 'niets doen', 'off': 'uit', 'on': 'aan', 'automatic': 'automatisch (Microsoft bepaalt)',
           'blockuser': 'gebruiker blokkeren', 'alert': 'alleen melden', 'notinorganization': 'van buiten de organisatie', 'inorganization': 'binnen de organisatie',
           'notinorganization ': 'van buiten de organisatie', 'keep': 'bewaren', 'keepanddelete': 'bewaren en daarna verwijderen', 'enable': 'aan', 'enforce': 'afdwingen',
           'testwithnotifications': 'testen met meldingen', 'testwithoutnotifications': 'testen zonder meldingen', 'standard': 'standaardgebruiker', 'administrator': 'beheerder',
           'system': 'systeem (op het apparaat)', 'user': 'aangemelde gebruiker', 'managedapps': 'alleen werk-apps', 'allapps': 'alle apps', 'none': 'niets',
           'manageddestinations': 'alleen werk-apps', 'blocked': 'geblokkeerd', 'allowed': 'toegestaan', 'notconfigured': 'niet ingesteld', 'block': 'blokkeren', 'warn': 'waarschuwen',
           'wipe': 'werkgegevens wissen', 'manual': 'handmatig', 'automatic ': 'automatisch', 'append': 'onderaan', 'prepend': 'bovenaan', 'wrap': 'als bijlage',
           'threemonths': '3 maanden', 'sixmonths': '6 maanden', 'ninemonths': '9 maanden', 'twelvemonths': '1 jaar', 'tenyears': '10 jaar',
           'ignore': 'toch doorsturen', 'reject': 'weigeren', 'creationageindays': 'aanmaakdatum', 'modificationageindays': 'laatste wijziging'}
AUDIT = {'AzureActiveDirectoryStsLogon': 'aanmeldingen', 'AzureActiveDirectory': 'Entra ID-beheer', 'ExchangeAdmin': 'Exchange-beheer', 'ExchangeItem': 'e-mail',
         'ExchangeItemGroup': 'e-mail', 'SharePointFileOperation': 'bestanden in SharePoint en OneDrive', 'SharePoint': 'SharePoint', 'OneDrive': 'OneDrive',
         'SharePointSharingOperation': 'delen in SharePoint en OneDrive', 'MicrosoftTeams': 'Teams', 'PowerBIAudit': 'Power BI', 'SecurityComplianceCenterEOPCmdlet': 'beveiligingsbeheer'}
OVERSLAAN = {'@odata.type', 'id', 'displayname', 'description', 'name', 'roleScopeTagIds'.lower(), 'version', 'createddatetime', 'lastmodifieddatetime', 'supportsscopetags',
             'comment', 'admindisplayname', 'identity', 'guid', 'isvalid', 'whenchanged', 'whencreated', 'distinguishedname', 'policy', 'state', 'enabled', 'isdefault',
             'scriptcontent', 'detectionscriptcontent', 'remediationscriptcontent', 'publisher', 'developer', 'owner', 'notes', 'informationurl', 'privacyinformationurl',
             'largeicon', 'packageidentifier', 'installexperience', 'appstoreurl', 'bundleid', 'minimumsupportedoperatingsystem', 'applicableDeviceType'.lower(),
             'omasettings', 'selectedmobileappids', 'outofboxexperiencesettings', 'templatereference', 'settings', 'technologies', 'platforms', 'apps', 'priority'}


def _woorden(k: str) -> str:
    """'enableSafeLinksForEmail' -> 'Enable safe links for email' (als er geen Nederlandse naam is)."""
    k = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(k)).replace('_', ' ').strip()
    return (k[:1].upper() + k[1:].lower()) if k else k


def naam_van(k: str) -> str:
    return NAMEN.get(str(k).lower()) or _woorden(k)


def waarde(v, k: str = '') -> str:
    if isinstance(v, bool):
        return JA if v else NEE
    if v is None:
        return '-'
    if isinstance(v, (int, float)):
        if str(k).lower() == 'retentionduration' and v:
            return f'{v} dagen' + (f' (ongeveer {round(v / 365, 1):g} jaar)' if v >= 365 else '')
        return f'{v:g}' if isinstance(v, float) else str(v)
    if isinstance(v, list):
        vv = [waarde(x) for x in v if x not in (None, '')]
        return ', '.join(vv[:12]) + (f' en {len(vv) - 12} meer' if len(vv) > 12 else '') if vv else '-'
    if isinstance(v, dict):
        if 'Name' in v or 'DisplayName' in v:
            return str(v.get('DisplayName') or v.get('Name'))
        delen = [f'{naam_van(a).lower()} {waarde(b)}' for a, b in v.items() if not str(a).startswith('@') and b not in (None, '', [], {})]
        return '; '.join(delen[:6]) or '-'
    s = str(v)
    if s == '@eigen':
        return 'alle eigen domeinen van de klant'
    if s.startswith('grp:'):
        return f"groep '{s[4:]}'"
    if s.startswith('loc:'):
        return f"locatie '{s[4:]}'"
    if s.startswith('lbl:'):
        return f"label '{s[4:]}'"
    return WAARDEN.get(s.lower(), s)


def _velden(body: dict, alleen_gezet: bool = True) -> list[str]:
    """Instellingen als 'naam: waarde'; standaard alleen wat echt iets doet (geen nee/uit/leeg/niet ingesteld)."""
    uit = []
    for k, v in (body or {}).items():
        kl = str(k).lower()
        if kl in OVERSLAAN or kl.startswith('@') or kl.endswith('@odata.type') or v in (None, '', [], {}):
            continue
        if alleen_gezet and (v is False or v == 0 or str(v).lower() in ('notconfigured', 'none', 'userdefined', 'devicedefault')):
            continue
        uit.append(f'{naam_van(k)}: {waarde(v, k)}')
    return uit


def _toewijzing(assign: list) -> list[str]:
    uit = []
    for a in assign or []:
        t = a.get('target') or {}
        s = str(t.get('@odata.type') or a.get('soort') or '').replace('#microsoft.graph.', '')
        g = str(t.get('groupId') or '')
        wie = {'allLicensedUsersAssignmentTarget': 'alle gebruikers', 'allDevicesAssignmentTarget': 'alle apparaten'}.get(s)
        if not wie:
            wie = f"groep '{g[4:] if g.startswith('grp:') else g}'"
            if s == 'exclusionGroupAssignmentTarget':
                wie = 'behalve ' + wie
        f = str(t.get('deviceAndAppManagementAssignmentFilterId') or '')
        if f and f != NUL:
            soort = t.get('deviceAndAppManagementAssignmentFilterType')
            wie += f" ({'alleen' if soort != 'exclude' else 'niet voor'} apparaten volgens filter '{f[4:] if f.startswith('flt:') else f}')"
        ex = a.get('extra') or {}
        if ex.get('intent'):
            wie += f": {INTENT.get(ex['intent'], ex['intent'])}"
        sch = ex.get('runSchedule') or {}
        if sch:
            wie += f", {_schema(sch)}"
        uit.append(wie[:1].upper() + wie[1:])
    return uit


def _schema(s: dict) -> str:
    t = str(s.get('@odata.type') or '')
    n = s.get('interval') or 1
    if 'Hourly' in t:
        return f'elke {n} uur'
    if 'Daily' in t:
        return f"elke {n} dag(en) om {str(s.get('time') or '')[:5]}"
    if 'RunOnce' in t:
        return f"eenmalig op {s.get('date') or ''} {str(s.get('time') or '')[:5]}".strip()
    return 'volgens schema'


def _ps_toewijzing(item: dict) -> list[str]:
    uit = []
    for r in item.get('rules') or []:
        b = r.get('body') or {}
        delen = []
        for k in ('RecipientDomainIs', 'SentToMemberOf', 'ExceptIfRecipientDomainIs', 'ExceptIfSentToMemberOf'):
            if b.get(k):
                delen.append(f"{'behalve ' if k.startswith('Except') else ''}{'ontvangers in ' if 'Domain' in k else 'leden van '}{waarde(b[k])}")
        st = 'aan' if str(r.get('state') or '').lower() == 'enabled' else 'uit'
        uit.append(f"Regel '{r['name']}' ({st}): " + (', '.join(delen) if delen else 'alle ontvangers'))
    return uit


def _locaties(body: dict) -> list[str]:
    uit = []
    for k in ('ExchangeLocation', 'SharePointLocation', 'OneDriveLocation', 'TeamsChatLocation', 'TeamsChannelLocation', 'ModernGroupLocation', 'EndpointDlpLocation'):
        if body.get(k):
            uit.append(f"{naam_van(k)}: {'alle' if str(body[k]).lower() in ('all', "['all']") else waarde(body[k])}")
    return uit


# ------------------------------------------------------------------------------------------------ per soort
def _ca(item: dict) -> dict:
    b = item.get('body') or {}
    c = b.get('conditions') or {}
    u = c.get('users') or {}
    voor = []
    inc = [GEBRUIKERS.get(i, i) for i in u.get('includeUsers') or []] + [waarde(g) for g in u.get('includeGroups') or []] + \
        [f"beheerders met de rol {ROLLEN.get(r, 'onbekende rol')}" for r in u.get('includeRoles') or []]
    if u.get('includeGuestsOrExternalUsers'):
        inc.append('gasten en externe gebruikers')
    voor.append('Geldt voor: ' + (', '.join(inc) if inc else 'niemand (nog niemand gekozen)'))
    exc = [GEBRUIKERS.get(i, i) for i in u.get('excludeUsers') or []] + [waarde(g) for g in u.get('excludeGroups') or []] + \
        [f"de rol {ROLLEN.get(r, 'onbekend')}" for r in u.get('excludeRoles') or []]
    if u.get('excludeGuestsOrExternalUsers'):
        exc.append('gasten/externe gebruikers (o.a. de beheerders van Justdata)')
    voor.append('Uitgezonderd: ' + ', '.join(exc + ['het noodaccount en de beheerders van Justdata (altijd)']))
    ap = c.get('applications') or {}
    apps = [APPS.get(a, 'een specifieke app') for a in ap.get('includeApplications') or []] + [ACTIES.get(a, a) for a in ap.get('includeUserActions') or []]
    n_app = sum(1 for a in ap.get('includeApplications') or [] if a not in APPS)
    if n_app > 1:
        apps = [x for x in apps if x != 'een specifieke app'] + [f'{n_app} specifieke apps']
    wat = [f"Bij aanmelden op: {', '.join(dict.fromkeys(apps)) or '-'}"]
    if ap.get('excludeApplications'):
        wat.append(f"Behalve {len(ap['excludeApplications'])} app(s)")
    lo = c.get('locations') or {}
    if lo.get('includeLocations') and lo['includeLocations'] != ['All'] or lo.get('excludeLocations'):
        il = ', '.join({'All': 'overal', 'AllTrusted': 'vertrouwde locaties'}.get(x, waarde(x)) for x in lo.get('includeLocations') or ['All'])
        el = ', '.join({'All': 'overal', 'AllTrusted': 'vertrouwde locaties'}.get(x, waarde(x)) for x in lo.get('excludeLocations') or [])
        wat.append(f"Waar: {il}" + (f", behalve {el}" if el else ''))
    pl = c.get('platforms') or {}
    if pl.get('includePlatforms'):
        wat.append('Apparaten: ' + ', '.join(PLATFORM.get(p, p) for p in pl['includePlatforms']) +
                   (', behalve ' + ', '.join(PLATFORM.get(p, p) for p in pl['excludePlatforms']) if pl.get('excludePlatforms') else ''))
    ct = c.get('clientAppTypes') or []
    if ct and ct != ['all']:
        wat.append('Programma\'s: ' + ', '.join(CLIENT.get(x, x) for x in ct))
    for k, t in (('signInRiskLevels', 'Aanmeldrisico'), ('userRiskLevels', 'Gebruikersrisico')):
        if c.get(k):
            wat.append(f"{t}: {', '.join(RISICO.get(x, x) for x in c[k])}")
    g = b.get('grantControls') or {}
    ctl = g.get('builtInControls') or []
    merk = []
    if 'block' in ctl:
        wat.append('Dan: toegang blokkeren')
        merk.append('Wie hieronder valt, kan zich niet meer aanmelden (krijgt een melding dat de toegang geblokkeerd is).')
    else:
        eis = [GRANT.get(x, x) for x in ctl]
        st = (g.get('authenticationStrength') or {}).get('id')
        if st:
            eis.append(f"authenticatiesterkte '{st[4:]}'" if str(st).startswith('str:') else 'een vaste authenticatiesterkte (bijv. phishingbestendige MFA)')
        if g.get('termsOfUse'):
            eis.append('akkoord met de gebruiksvoorwaarden')
        if eis:
            wat.append('Dan eisen: ' + (' of ' if g.get('operator') == 'OR' else ' en ').join(eis))
        if 'mfa' in ctl or st:
            merk.append('Gebruikers moeten hun aanmelding bevestigen met MFA (Authenticator e.d.); wie dat nog niet heeft ingesteld, moet het eerst instellen.')
        if 'compliantDevice' in ctl or 'domainJoinedDevice' in ctl:
            merk.append('Alleen vanaf beheerde apparaten; op privé-apparaten lukt aanmelden dan niet' + (' (tenzij een andere eis wordt gehaald)' if g.get('operator') == 'OR' else '') + '.')
        if 'approvedApplication' in ctl or 'compliantApplication' in ctl:
            merk.append('Op telefoons alleen via de apps van Microsoft (zoals Outlook), niet via de standaard mail-app.')
    s = b.get('sessionControls') or {}
    if (s.get('signInFrequency') or {}).get('isEnabled'):
        f = s['signInFrequency']
        wat.append(f"Opnieuw aanmelden: elke {f.get('value')} {'uur' if f.get('type') == 'hours' else 'dagen'}" if f.get('value') else 'Opnieuw aanmelden: elke keer')
        merk.append('Gebruikers moeten vaker opnieuw aanmelden.')
    if (s.get('persistentBrowser') or {}).get('isEnabled'):
        wat.append('Browser blijft aangemeld: ' + ('nooit' if s['persistentBrowser'].get('mode') == 'never' else 'altijd'))
    if 'exchangeActiveSync' in ct or 'other' in ct:
        merk.append('Oude programma\'s (zoals de ingebouwde mail-app via IMAP/POP of oude Outlook) werken niet meer.')
    kort = ('Blokkeert ' if 'block' in ctl else 'Eist ' + (', '.join(GRANT.get(x, x) for x in ctl if x != 'block') or 'iets') + ' bij ') + \
        (', '.join(dict.fromkeys(apps))[:80] or 'aanmelden')
    return {'kort': kort, 'wat': [f"Staat nu bij de bronklant: {STAAT.get(b.get('state'), b.get('state') or '-')}"] + wat, 'voor': voor, 'merk': merk}


def _loc(item: dict) -> dict:
    b = item.get('body') or {}
    if 'countriesAndRegions' in b:
        landen = [LANDEN.get(x, x) for x in b.get('countriesAndRegions') or []]
        wat = [f"Landen: {', '.join(landen)}"] + (['Onbekende landen (bijv. via VPN) horen er ook bij'] if b.get('includeUnknownCountriesAndRegions') else [])
        if b.get('countryLookupMethod') == 'authenticatorAppGps':
            wat.append('Land bepaald via de GPS van Authenticator')
        kort = f"Landenlijst: {', '.join(landen[:4])}" + ('...' if len(landen) > 4 else '')
    else:
        r = [x.get('cidrAddress') for x in b.get('ipRanges') or [] if x.get('cidrAddress')]
        wat = [f"IP-adressen: {', '.join(r[:10])}" + (f' en {len(r) - 10} meer' if len(r) > 10 else '')] + (['Gemarkeerd als vertrouwde locatie'] if b.get('isTrusted') else [])
        kort = f'{len(r)} IP-adres(sen)' + (', vertrouwd' if b.get('isTrusted') else '')
    return {'kort': kort, 'wat': wat, 'merk': ['Doet op zichzelf niets: voorwaardelijke toegang gebruikt deze locatie (bijv. "blokkeren buiten deze landen").']}


def _instellingen_sc(item: dict, namen: dict) -> list[str]:
    uit: list[str] = []

    def nm(d: str) -> str:
        if d in namen:
            return namen[d]
        k = re.sub(r'^(device|user)_vendor_msft_(policy_config_)?|^vendor_msft_', '', d)
        delen = [x for x in k.split('_') if x]
        return _woorden(' '.join(delen[-3:])) if delen else d

    def keus(d: str, v: str) -> str:
        if v in namen:
            return namen[v]
        rest = v[len(d) + 1:] if v.startswith(d + '_') else v.rsplit('_', 1)[-1]
        return {'0': 'uit', '1': 'aan', 'true': 'aan', 'false': 'uit', 'block': 'blokkeren', 'audit': 'alleen controleren', 'warn': 'waarschuwen',
                'off': 'uit', 'on': 'aan', 'enabled': 'aan', 'disabled': 'uit'}.get(rest.lower(), rest.replace('_', ' '))

    def loop(si: dict, diep: int = 0) -> None:
        if len(uit) >= MAX or not isinstance(si, dict):
            return
        d = str(si.get('settingDefinitionId') or '')
        t = str(si.get('@odata.type') or '')
        pre = '  ' * diep
        if 'ChoiceSettingInstance' in t and 'Collection' not in t:
            cv = si.get('choiceSettingValue') or {}
            uit.append(f"{pre}{nm(d)}: {keus(d, str(cv.get('value') or ''))}")
            for ch in cv.get('children') or []:
                loop(ch, diep + 1)
        elif 'SimpleSettingInstance' in t and 'Collection' not in t:
            uit.append(f"{pre}{nm(d)}: {waarde((si.get('simpleSettingValue') or {}).get('value'))}")
        elif 'SimpleSettingCollectionInstance' in t:
            uit.append(f"{pre}{nm(d)}: {waarde([x.get('value') for x in si.get('simpleSettingCollectionValue') or []])}")
        elif 'ChoiceSettingCollectionInstance' in t:
            uit.append(f"{pre}{nm(d)}: {', '.join(keus(d, str(x.get('value') or '')) for x in si.get('choiceSettingCollectionValue') or [])}")
        elif 'GroupSettingCollectionInstance' in t or 'GroupSettingInstance' in t:
            for g in si.get('groupSettingCollectionValue') or ([si.get('groupSettingValue')] if si.get('groupSettingValue') else []):
                for ch in (g or {}).get('children') or []:
                    loop(ch, diep)
        elif d:
            uit.append(f'{pre}{nm(d)}')
    for s in (item.get('body') or {}).get('settings') or []:
        loop(s.get('settingInstance') or {})
    return uit


def _sc(item: dict, namen: dict) -> dict:
    b = item.get('body') or {}
    tid = ((b.get('templateReference') or {}).get('templateId') or '')[:8]
    soort = item.get('tpl') or SJABLOON.get(tid) or ('Eindpuntbeveiliging' if tid else 'Instellingencatalogus')
    inst = _instellingen_sc(item, namen)
    n = len((b.get('settings') or []))
    plat = PLATFORM.get(str(b.get('platforms') or '').replace('windows10', 'windows'), b.get('platforms') or '')
    wat = [f"Soort: {soort}" + (f' ({plat})' if plat else ''), f'{n} instelling(en):'] + inst
    merk = ['Apparaten in de toewijzing krijgen deze instellingen bij de volgende synchronisatie (meestal binnen enkele uren).']
    if tid == 'e8c053d6':
        merk.append('ASR-regels op "blokkeren" kunnen programma\'s of macro\'s tegenhouden; bekijk eerst de meldingen in de modus "controleren".')
    if tid == '6078910e':
        merk.append('Een firewallregel die iets blokkeert, kan programma\'s of printers onbereikbaar maken.')
    return {'kort': f'{soort}: {n} instelling(en)', 'wat': wat, 'merk': merk}


def _cp(item: dict) -> dict:
    b = item.get('body') or {}
    t = str(b.get('@odata.type') or '').replace('#microsoft.graph.', '')
    eisen = _velden(b)
    acties = []
    for r in item.get('acties') or []:
        for a in r.get('scheduledActionConfigurations') or []:
            u = a.get('gracePeriodHours') or 0
            acties.append({'block': 'als niet-compliant markeren', 'notification': 'e-mail sturen', 'retire': 'werkgegevens van het apparaat halen',
                           'pushNotification': 'melding op het apparaat', 'remoteLock': 'apparaat vergrendelen'}.get(a.get('actionType'), a.get('actionType') or '') +
                          (f' na {round(u / 24, 1):g} dag(en)' if u else ' direct'))
    wat = [f"Voor: {ODATA.get(t, t)}", 'Eisen:'] + (eisen or ['(geen eisen ingesteld)']) + ([f"Als een apparaat niet voldoet: {', '.join(acties)}"] if acties else [])
    return {'kort': f'Nalevingsbeleid {ODATA.get(t, t)}: {len(eisen)} eis(en)', 'wat': wat,
            'merk': ['Apparaten die niet voldoen, staan als niet-compliant. Eist voorwaardelijke toegang een compliant apparaat, dan verliezen die apparaten de toegang '
                     'tot mail en bestanden tot het is opgelost.']}


def _dc(item: dict) -> dict:
    b = item.get('body') or {}
    t = str(b.get('@odata.type') or '').replace('#microsoft.graph.', '')
    wat = [f"Soort: {ODATA.get(t, _woorden(t))}"]
    oma = b.get('omaSettings') or []
    for o in oma[:MAX]:
        wat.append(f"{o.get('displayName') or o.get('omaUri')}: {waarde(o.get('value'))}" + (f" ({o.get('omaUri')})" if o.get('displayName') else ''))
    wat += _velden(b)[:MAX]
    return {'kort': f"{ODATA.get(t, _woorden(t))}" + (f': {len(oma)} eigen instelling(en)' if oma else ''), 'wat': wat,
            'merk': ['Apparaten in de toewijzing krijgen deze instellingen bij de volgende synchronisatie.']}


def _gp(item: dict) -> dict:
    defs = item.get('defs') or []
    wat = [f"{d.get('name') or d.get('def')}: {'ingeschakeld' if d.get('enabled') else 'uitgeschakeld'}" +
           (f" ({', '.join(waarde(p.get('value') if 'value' in p else p.get('values')) for p in d.get('pres') or [])})" if d.get('pres') else '') for d in defs[:MAX]]
    return {'kort': f'Beheersjabloon (ADMX): {len(defs)} instelling(en)', 'wat': wat,
            'merk': ['Werkt als groepsbeleid: computers in de toewijzing krijgen deze instellingen bij de volgende synchronisatie.']}


def _generiek(item: dict, S) -> dict:
    b = item.get('body') or {}
    v = _velden(b)
    titel = getattr(S, 'titel', item.get('kind'))
    return {'kort': f"{titel}" + (f': {len(v)} instelling(en)' if v else ''), 'wat': v or ['(alleen standaardinstellingen)']}


def _app(item: dict) -> dict:
    from .h_beleidsoorten import APP_KOPIE, APP_SOORT
    b = item.get('body') or {}
    t = str(b.get('@odata.type') or '').replace('#microsoft.graph.', '')
    soort = APP_KOPIE.get(t) or APP_SOORT.get(t) or t
    wat = [f'Soort: {soort}']
    if b.get('publisher'):
        wat.append(f"Uitgever: {b['publisher']}")
    if b.get('packageIdentifier'):
        wat.append(f"Store-id: {b['packageIdentifier']}")
    if b.get('appUrl') or b.get('appStoreUrl'):
        wat.append(f"Adres: {b.get('appUrl') or b.get('appStoreUrl')}")
    if t == 'officeSuiteApp':
        wat.append('Onderdelen: ' + (', '.join(_woorden(x) for x in (b.get('excludedApps') or {}) if (b.get('excludedApps') or {}).get(x) is False and not x.startswith('@')) or 'standaard'))
        wat += [x for x in _velden({k: b.get(k) for k in ('updateChannel', 'officePlatformArchitecture', 'localesToInstall', 'autoAcceptEula')}) if x]
    if (b.get('installExperience') or {}).get('runAsAccount'):
        wat.append(f"Installeert als: {waarde(b['installExperience']['runAsAccount'])}")
    intents = {(a.get('extra') or {}).get('intent') for a in item.get('assign') or []}
    merk = []
    if 'required' in intents:
        merk.append('Wordt automatisch geinstalleerd bij de gebruikers/apparaten in de toewijzing (binnen enkele uren).')
    if 'available' in intents:
        merk.append('Staat in de Bedrijfsportal; medewerkers kunnen hem zelf installeren.')
    if 'uninstall' in intents:
        merk.append('Wordt verwijderd van de apparaten in de toewijzing.')
    return {'kort': f'App ({soort})', 'wat': wat, 'merk': merk or ['Niet toegewezen: de app staat klaar maar wordt nergens geinstalleerd.']}


def _mam(item: dict) -> dict:
    b = item.get('body') or {}
    apps = []
    for a in item.get('apps') or []:
        m = a.get('mobileAppIdentifier') or {}
        i = str(m.get('bundleId') or m.get('packageId') or m.get('windowsAppId') or '')
        apps.append(APP_BEKEND.get(i.lower(), i))
    wat = [f"Platform: {item.get('sub') or '-'}", f"Apps: {', '.join(dict.fromkeys(apps)) or {'allApps': 'alle apps', 'allMicrosoftApps': 'alle apps van Microsoft', 'allCoreMicrosoftApps': 'de kern-apps van Microsoft'}.get(b.get('appGroupType'), 'geen')}"]
    wat += _velden(b)
    return {'kort': f"App-beveiliging {item.get('sub') or ''} voor {len(apps) or 'alle'} app(s)".replace('  ', ' '), 'wat': wat,
            'merk': ['Medewerkers merken het in de gekozen apps op hun telefoon of tablet: bijvoorbeeld een pincode bij openen, en werkgegevens kunnen niet naar privé-apps '
                     '(kopiëren, opslaan, delen). Het werkt ook op privé-telefoons zonder inschrijving.']}


def _acfg(item: dict) -> dict:
    b = item.get('body') or {}
    inst = b.get('customSettings') or b.get('settings') or []
    wat = [f"Voor: {item.get('sub') or '-'}"] + ([f"Apps: {', '.join(item.get('appnames') or [])}"] if item.get('appnames') else [])
    wat += [f"{x.get('name') or x.get('appConfigKey')}: {x.get('value') or x.get('appConfigKeyValue')}" for x in inst[:MAX] if isinstance(x, dict)]
    return {'kort': f'App-configuratie: {len(inst)} instelling(en)', 'wat': wat, 'merk': ['Instellingen van de app worden vooraf ingevuld; medewerkers hoeven ze niet zelf in te stellen.']}


def _script(item: dict, code_key: str) -> tuple[list[str], str]:
    b = item.get('body') or {}
    code = ''
    try:
        code = base64.b64decode(b.get(code_key) or '').decode('utf-8', 'replace')
    except Exception:  # noqa: BLE001
        code = ''
    return [f"{len(code.splitlines())} regel(s) code"] if code else [], code[:6000]


def _scr(item: dict) -> dict:
    b = item.get('body') or {}
    r, code = _script(item, 'scriptContent')
    wat = [f"Voor: {item.get('sub') or 'Windows'}", f"Bestand: {b.get('fileName') or '-'}", f"Draait als: {waarde(b.get('runAsAccount') or 'system')}"] + r
    if b.get('executionFrequency'):
        wat.append(f"Herhalen: elke {b['executionFrequency']}")
    return {'kort': f"Script {b.get('fileName') or ''} ({waarde(b.get('runAsAccount') or 'system')})", 'wat': wat, 'code': code,
            'merk': ['Draait één keer op elk apparaat in de toewijzing (bij een fout wordt het nog een paar keer geprobeerd). Controleer de code: het kan alles op de computer veranderen.']}


def _rem(item: dict) -> dict:
    b = item.get('body') or {}
    r1, c1 = _script(item, 'detectionScriptContent')
    r2, c2 = _script(item, 'remediationScriptContent')
    wat = [f"Draait als: {waarde(b.get('runAsAccount') or 'system')}", 'Controlescript: ' + (r1[0] if r1 else 'leeg'), 'Herstelscript: ' + (r2[0] if r2 else 'geen (alleen controleren)')]
    code = (f'# Controlescript\n{c1}\n\n# Herstelscript\n{c2}' if c2 else c1)[:8000]
    return {'kort': 'Herstelscript: controleert en lost zelf op', 'wat': wat, 'code': code,
            'merk': ['Draait volgens schema op apparaten in de toewijzing: eerst de controle, bij een probleem het herstelscript.']}


def _upd(item: dict) -> dict:
    b = item.get('body') or {}
    wat = [f"Soort: {item.get('sub') or 'Windows-updates'}"] + _velden(b)
    merk = {'Functie-updates': 'Apparaten worden bijgewerkt naar deze Windows-versie (of blijven erop staan). Een upgrade duurt even en vraagt een herstart.',
            'Kwaliteitsupdates': 'Beveiligingsupdates worden versneld geïnstalleerd; apparaten kunnen eerder een herstart vragen.',
            'Stuurprogramma-updates': 'Bepaalt welke stuurprogramma\'s (drivers) via Windows Update komen.'}.get(item.get('sub') or '', 'Bepaalt welke updates apparaten krijgen.')
    return {'kort': f"{item.get('sub') or 'Updates'}: {b.get('featureUpdateVersion') or b.get('displayName') or ''}".strip(': '), 'wat': wat, 'merk': [merk]}


def _enr(item: dict) -> dict:
    b = item.get('body') or {}
    t = str(item.get('otype') or b.get('@odata.type') or '').replace('#microsoft.graph.', '')
    soort = {'windows10EnrollmentCompletionPageConfiguration': 'Inschrijvingsstatuspagina (ESP)', 'deviceEnrollmentWindowsHelloForBusinessConfiguration': 'Windows Hello voor Bedrijven',
             'deviceEnrollmentLimitConfiguration': 'Maximaal aantal apparaten per gebruiker', 'deviceEnrollmentPlatformRestrictionsConfiguration': 'Welke apparaten mogen inschrijven',
             'deviceEnrollmentPlatformRestrictionConfiguration': 'Welke apparaten mogen inschrijven'}.get(t, _woorden(t))
    wat = [f'Soort: {soort}'] + _velden(b)
    if item.get('appnames'):
        wat.append(f"Wachten op deze apps: {', '.join(item['appnames'])}")
    for k in ('windowsRestriction', 'iosRestriction', 'androidRestriction', 'macOSRestriction', 'androidForWorkRestriction', 'platformRestriction'):
        r = b.get(k) or {}
        if r:
            wat.append(f"{_woorden(k.replace('Restriction', ''))}: {'geblokkeerd' if r.get('platformBlocked') else 'toegestaan'}" +
                       (', privé-apparaten geblokkeerd' if r.get('personalDeviceEnrollmentBlocked') else ''))
    merk = {'windows10EnrollmentCompletionPageConfiguration': 'Bij het instellen van een nieuwe computer wacht Windows tot alles is geïnstalleerd voordat de gebruiker verder kan.',
            'deviceEnrollmentLimitConfiguration': 'Medewerkers kunnen niet meer apparaten inschrijven dan dit aantal.',
            'deviceEnrollmentWindowsHelloForBusinessConfiguration': 'Bij het instellen van een computer wordt gevraagd om een pincode of gezicht/vingerafdruk (of juist niet).',
            'deviceEnrollmentPlatformRestrictionsConfiguration': 'Apparaten die niet zijn toegestaan, kunnen niet worden ingeschreven.'}.get(t, 'Geldt bij het inschrijven van nieuwe apparaten.')
    return {'kort': soort + (' (standaard, voor iedereen)' if item.get('default') else ''), 'wat': wat, 'merk': [merk]}


def _apf(item: dict) -> dict:
    b = item.get('body') or {}
    o = b.get('outOfBoxExperienceSettings') or {}
    wat = _velden(b) + [x for x in _velden(o, alleen_gezet=False) if not x.startswith('Device usage type')]
    if b.get('hybridAzureADJoinSkipConnectivityCheck') is not None or 'activeDirectory' in str(b.get('@odata.type') or ''):
        wat.insert(0, 'Hybride (lokaal domein) Autopilot')
    return {'kort': f"Autopilot-profiel (naam: {b.get('deviceNameTemplate') or 'standaard'})", 'wat': wat,
            'merk': ['Geldt alleen bij het (opnieuw) instellen van computers die in Autopilot staan; bestaande computers merken niets.']}


def _flt(item: dict) -> dict:
    b = item.get('body') or {}
    return {'kort': f"Filter voor {PLATFORM.get(str(b.get('platform') or '').replace('windows10AndLater', 'windows'), b.get('platform'))}",
            'wat': [f"Platform: {b.get('platform')}", f"Regel: {b.get('rule')}"],
            'merk': ['Doet op zichzelf niets: bij een toewijzing bepaalt het filter welke apparaten wel of niet meedoen.']}


def _str(item: dict) -> dict:
    b = item.get('body') or {}
    comb = [' + '.join(METHODE.get(x, x) for x in str(c).split(',')) for c in b.get('allowedCombinations') or []]
    return {'kort': f'{len(comb)} toegestane manier(en) van aanmelden', 'wat': ['Toegestaan:'] + comb,
            'merk': ['Doet op zichzelf niets: voorwaardelijke toegang kan deze sterkte eisen (bijvoorbeeld alleen phishingbestendige MFA).']}


def _amp(item: dict) -> dict:
    from .h_beleidsoorten import METHODEN
    b = item.get('body') or {}
    aan = b.get('state') == 'enabled'
    m = METHODEN.get(item.get('mid') or '', item.get('mid') or '')
    voor = []
    for t in b.get('includeTargets') or []:
        voor.append('Voor: ' + ('alle gebruikers' if t.get('id') == 'all_users' else waarde(t.get('id'))))
    for t in b.get('excludeTargets') or []:
        voor.append('Behalve: ' + waarde(t.get('id')))
    wat = [f"{m}: {'aan' if aan else 'uit'}"] + _velden({k: v for k, v in b.items() if k not in ('state', 'includeTargets', 'excludeTargets')})
    return {'kort': f"{m} {'aan' if aan else 'uit'}", 'wat': wat, 'voor': voor,
            'merk': [f'Medewerkers kunnen {m} gebruiken om zich aan te melden of MFA te doen.' if aan else
                     f'Wie nu {m} gebruikt, moet een andere methode kiezen (bijvoorbeeld Authenticator).']}


def _azp(item: dict) -> dict:
    b = item.get('body') or {}
    d = b.get('defaultUserRolePermissions') or {}
    wat = []
    if 'allowInvitesFrom' in b:
        wat.append(f"Gasten uitnodigen mag: {UITNODIGEN.get(b['allowInvitesFrom'], b['allowInvitesFrom'])}")
    if b.get('guestUserRoleId'):
        wat.append(f"Rechten van gasten: {GAST.get(b['guestUserRoleId'], 'onbekend')}")
    for k, t in (('allowedToUseSSPR', 'Beheerders mogen zelf hun wachtwoord herstellen'), ('blockMsolPowerShell', 'Oude MSOnline-PowerShell blokkeren'),
                 ('allowedToSignUpEmailBasedSubscriptions', 'Medewerkers mogen zelf proefabonnementen aanmelden'),
                 ('allowEmailVerifiedUsersToJoinOrganization', 'Mensen met een adres op uw domein mogen zelf lid worden')):
        if k in b:
            wat.append(f'{t}: {waarde(b[k])}')
    for k, t in (('allowedToCreateApps', 'Medewerkers mogen app-registraties maken'), ('allowedToCreateSecurityGroups', 'Medewerkers mogen beveiligingsgroepen maken'),
                 ('allowedToCreateTenants', 'Medewerkers mogen nieuwe tenants maken'), ('allowedToReadBitlockerKeysForOwnedDevice', 'Medewerkers zien de BitLocker-sleutel van hun eigen apparaat'),
                 ('allowedToReadOtherUsers', 'Medewerkers zien andere gebruikers in het adresboek')):
        if k in d:
            wat.append(f'{t}: {waarde(d[k])}')
    return {'kort': 'Instellingen voor gasten en wat medewerkers zelf mogen', 'wat': wat,
            'merk': ['Geldt direct voor de hele organisatie. Staat "andere gebruikers zien" uit, dan werken sommige apps (zoals Teams-zoeken) beperkter.']}


MERK_PS = {'xsl': 'Links in e-mail (en eventueel Teams/Office) worden bij klikken gecontroleerd; gevaarlijke sites worden geblokkeerd met een waarschuwing.',
           'xsa': 'Bijlagen worden eerst veilig geopend en gecontroleerd; e-mail met een bijlage kan iets later binnenkomen.',
           'xph': 'E-mails die zich voordoen als een collega, directeur of bekend bedrijf gaan naar quarantaine of Ongewenste e-mail; medewerkers zien soms een waarschuwing.',
           'xsp': 'Spam en phishing worden volgens deze instellingen gefilterd; bij strenger beleid komt er meer in quarantaine of Ongewenste e-mail.',
           'xou': 'Grenzen voor uitgaande e-mail: wie te veel verstuurt of automatisch naar buiten doorstuurt, wordt tegengehouden.',
           'xmw': 'E-mail met malware of verboden bijlagen (bijv. .exe) wordt tegengehouden.',
           'xtr': 'Wordt toegepast op elke e-mail die aan de voorwaarden voldoet, voor iedereen in de organisatie.',
           'pdlp': 'Gevoelige gegevens (zoals BSN of creditcardnummers) worden herkend; afhankelijk van de modus volgt een melding of wordt delen tegengehouden.',
           'pret': 'Bepaalt hoe lang e-mail en bestanden bewaard blijven (ook als iemand ze verwijdert) en of ze daarna automatisch worden verwijderd. Verwijderen kan niet ongedaan worden gemaakt.',
           'paur': 'Bepaalt hoe lang het auditlogboek activiteiten bewaart. Medewerkers merken niets.'}


def _ps(item: dict, S) -> dict:
    b = item.get('body') or {}
    wat = _velden(b)
    for r in item.get('rules') or []:
        rv = [x for x in _velden(r.get('body') or {}) if not x.startswith(('Ontvangerdomein is', 'Volgorde'))]
        if rv:
            wat.append(f"Regel '{r['name']}': " + '; '.join(rv))
    if item['kind'] in ('pdlp', 'pret'):
        wat = _locaties(b) + [x for x in wat if not any(x.startswith(naam_van(k)) for k in ('ExchangeLocation', 'SharePointLocation', 'OneDriveLocation',
                                                                                              'TeamsChatLocation', 'TeamsChannelLocation', 'ModernGroupLocation'))]
    merk = [MERK_PS.get(item['kind'], 'Geldt voor de hele organisatie.')]
    kort = getattr(S, 'titel', item['kind']) + (' (standaardbeleid)' if item.get('default') else '')
    if item['kind'] == 'paur' and b.get('RetentionDuration'):
        kort = f"Auditlogboek {waarde(b['RetentionDuration'])} bewaren" + (f" ({', '.join(AUDIT.get(x, _woorden(x)) for x in b['RecordTypes'][:3])})" if b.get('RecordTypes') else ' (alle activiteiten)')
    if item['kind'] == 'pret':
        regel = (item.get('rules') or [{}])[0].get('body') or {}
        if regel.get('RetentionDuration'):
            kort = f"Bewaren: {waarde(regel['RetentionDuration'], 'RetentionDuration')}, daarna {waarde(regel.get('RetentionComplianceAction') or 'Keep')}"
    return {'kort': kort, 'wat': wat or ['(alleen standaardinstellingen)'], 'voor': _ps_toewijzing(item) + _locaties(b) if item['kind'] not in ('pdlp', 'pret') else _locaties(b),
            'merk': merk}


def _plab(item: dict) -> dict:
    b = item.get('body') or {}
    wat = [f"Kleur: {b.get('color')}"]
    if b.get('marking'):
        wat.append(f"Markering in het document: {b['marking']}")
    if b.get('encrypt'):
        wat.append('Versleutelen: ja' + (' (alleen de eigen organisatie kan openen)' if b.get('internalOnly') else '') + (', ook voor externen met toegang' if b.get('external') else ''))
    if b.get('when'):
        wat.append(f"Wanneer gebruiken: {b['when']}")
    return {'kort': 'Gevoeligheidslabel' + (', versleutelt' if b.get('encrypt') else '') + (', met markering' if b.get('marking') else ''), 'wat': wat,
            'merk': ['Medewerkers kunnen dit label kiezen in Word, Excel, PowerPoint en Outlook zodra een labelbeleid het publiceert.'
                     + (' Versleutelde documenten kunnen alleen geopend worden door wie toegang heeft.' if b.get('encrypt') else '')]}


def _plbp(item: dict) -> dict:
    b = item.get('body') or {}
    adv = b.get('adv') or {}
    wat = [f"Labels: {', '.join(b.get('Labels') or [])}"]
    for k, t in (('defaultlabelid', 'Standaardlabel'), ('requiredowngradejustification', 'Reden vragen bij lager label'), ('mandatory', 'Label verplicht'),
                 ('outlookdefaultlabel', 'Standaardlabel in Outlook'), ('disablemandatoryinoutlook', 'Niet verplicht in Outlook')):
        if adv.get(k):
            wat.append(f'{t}: {waarde(adv[k])}')
    return {'kort': f"Publiceert {len(b.get('Labels') or [])} label(s)", 'wat': wat,
            'merk': ['De labels verschijnen bij iedereen in Office (kan tot 24 uur duren).' + (' Een label kiezen wordt verplicht.' if str(adv.get('mandatory')).lower() == 'true' else '')]}


def _paud(item: dict) -> dict:
    b = item.get('body') or {}
    return {'kort': 'Auditlogboek ' + ('aan' if b.get('UnifiedAuditLogIngestionEnabled') else 'uit'),
            'wat': [f"Auditlogboek (aanmeldingen, bestanden, mail, beheer): {'aan' if b.get('UnifiedAuditLogIngestionEnabled') else 'uit'}",
                    f"Audit op postvakken: {'aan' if b.get('MailboxAuditing') else 'uit'}"],
            'merk': ['Activiteiten worden vastgelegd en zijn in Purview terug te zoeken (standaard 180 dagen). Medewerkers merken niets. Nodig voor onderzoek bij een incident '
                     '(en voor NIS2/NEN 7510).' if b.get('UnifiedAuditLogIngestionEnabled') else 'Er wordt niets vastgelegd: bij een incident is niet na te gaan wat er gebeurde.']}


PER = {'ca': _ca, 'loc': _loc, 'cp': _cp, 'dc': _dc, 'gp': _gp, 'app': _app, 'mam': _mam, 'acfg': _acfg, 'scr': _scr, 'rem': _rem, 'upd': _upd, 'enr': _enr,
       'apf': _apf, 'flt': _flt, 'str': _str, 'amp': _amp, 'azp': _azp, 'plab': _plab, 'plbp': _plbp, 'paud': _paud}
PS = {'xsl', 'xsa', 'xph', 'xsp', 'xou', 'xmw', 'xtr', 'pdlp', 'pret', 'paur'}
MET_TOEWIJZING = {'sc', 'cp', 'dc', 'gp', 'es', 'app', 'mam', 'acfg', 'scr', 'rem', 'upd', 'enr', 'apf'}
ALTIJD = {'amp', 'azp', 'paud'}   # bestaan bij elke klant: worden altijd bijgewerkt


def _over(item: dict, S) -> list[str]:
    s = item['kind']
    if item.get('skip'):
        return [f"Kan niet worden overgezet: {item['skip']}"]
    uit = []
    if item.get('default') or s in ALTIJD:
        uit.append('Bestaat bij elke klant: de huidige instelling bij de doelklant wordt vervangen door deze.')
    else:
        uit.append('Wordt bij de doelklant aangemaakt met dezelfde naam. Bestaat die naam al, dan volgt de keuze bij Opties (overslaan, bijwerken of als kopie).')
    if s == 'ca':
        uit.append('Komt eerst op "alleen rapporteren": niemand merkt iets tot je het na controle van de aanmeldingen aanzet. '
                   'Het noodaccount en de beheerders van Justdata worden altijd uitgesloten; is er nog geen noodaccount, dan kies je dat bij het aanzetten.')
        if any(str(g).startswith('grp:') for k in ('includeGroups', 'excludeGroups') for g in (((item.get('body') or {}).get('conditions') or {}).get('users') or {}).get(k) or []):
            uit.append('Groepen worden bij de doelklant op naam gezocht; ontbreekt er een, dan wordt die als lege groep aangemaakt (vul daarna de leden aan).')
        if item.get('locs'):
            uit.append(f"Benoemde locatie(s) {', '.join(item['locs'])} gaan mee en worden aangemaakt als ze ontbreken.")
    if s in MET_TOEWIJZING and not item.get('default'):
        if item.get('assign'):
            uit.append('Met toewijzingen meenemen geldt het direct na het overzetten (bij de volgende synchronisatie). Groepen worden op naam gezocht; '
                       'een ontbrekende groep wordt leeg aangemaakt of de toewijzing overgeslagen (keuze bij Opties).')
            if item.get('filters'):
                uit.append(f"Toewijzingsfilter(s) {', '.join(item['filters'])} gaan mee en worden aangemaakt als ze ontbreken.")
        else:
            uit.append('Niet toegewezen: doet bij de doelklant niets tot je het toewijst.')
    if s in ('xsl', 'xsa', 'xph', 'xsp', 'xou', 'xmw') and item.get('rules'):
        uit.append('De regel (voor wie het geldt) gaat mee; "eigen domeinen" worden de domeinen van de doelklant.')
    if s == 'plbp':
        uit.append('De labels moeten bij de doelklant bestaan: zet ze eerst (of tegelijk) over.')
    if s in ('app',) and (item.get('body') or {}).get('@odata.type', '').endswith('officeSuiteApp'):
        uit.append('Microsoft 365 Apps worden met dezelfde onderdelen en hetzelfde updatekanaal geïnstalleerd.')
    if s == 'pret':
        uit.append('Let op: een bewaartermijn met verwijderen haalt bij de doelklant oudere e-mail en bestanden echt weg.')
    return uit


def uitleg(item: dict, namen: dict | None = None) -> dict:
    """Nooit een fout: bij een probleem de algemene weergave."""
    from .h_beleidsoorten import SOORT
    s = item.get('kind') or ''
    S = SOORT.get(s)
    try:
        if s == 'sc':
            u = _sc(item, namen or {})
        elif s in PER:
            u = PER[s](item)
        elif s in PS:
            u = _ps(item, S)
        else:
            u = _generiek(item, S)
    except Exception:  # noqa: BLE001 - uitleg mag nooit het scherm breken
        u = _generiek(item, S)
    if 'voor' not in u:
        u['voor'] = _toewijzing(item.get('assign')) if s in MET_TOEWIJZING else []
    if s in MET_TOEWIJZING and not u['voor'] and not item.get('default'):
        u['voor'] = ['Niet toegewezen']
    u.setdefault('merk', [])
    u['over'] = _over(item, S)
    u['let'] = list(item.get('warn') or [])
    u['wat'] = [x for x in u.get('wat') or [] if x][:MAX + 5]
    u.setdefault('code', '')
    return u


def labels_sc(c, pid: str) -> dict:
    """Weergavenamen van de instellingen in een settings catalog-policy (Graph settingDefinitions); leeg als dat niet lukt."""
    from .h_beleidsoorten import DM
    from .clients import ApiFout
    uit: dict = {}
    try:
        for s in c.g.all(f'{DM}/configurationPolicies/{pid}/settings?$expand=settingDefinitions'):
            for d in s.get('settingDefinitions') or []:
                if d.get('id') and d.get('displayName'):
                    uit[d['id']] = d['displayName']
                for o in d.get('options') or []:
                    if o.get('itemId') and o.get('displayName'):
                        uit[o['itemId']] = o['displayName']
    except ApiFout:
        pass
    return uit
