"""INKY per klant in gewone taal (v2.173): welke instellingen er zijn, wat ze doen, wat de keuzes betekenen en wat verstandig is.

Alleen gegevens, geen logica: het scherm (InkyInstellingen.jsx) en h_inkybeleid.py werken er allebei mee.
- VELDEN: elke instelling met kaart, uitleg en keuzes. `meer` = alleen zichtbaar onder 'Meer instellingen'.
- PROFIEL: de drie standen voor strengheid. 'advies' voor de bezorging is wat INKY zelf aanraadt (help.inky.com, Quarantine Features).
- PUNTEN: wat er niet goed staat, met wat je ervan merkt en de oplossing (`zet`).
- KLACHTEN: 'Ik heb last van ...': van klacht naar de juiste instelling, zodat niemand het scherm van INKY hoeft te kennen.
Veldnamen en keuzes nagekeken in het beheerscherm van INKY op 2-1-2027.
"""
from __future__ import annotations

GROEPEN = [
    {'k': 'banner', 'l': 'Balken', 'h': 'De gekleurde balk boven een e-mail: hoe groot, wat erin staat en wanneer hij komt.'},
    {'k': 'streng', 'l': 'Controle', 'h': 'Waar INKY op let en hoe snel INKY waarschuwt.'},
    {'k': 'bezorging', 'l': 'Bezorging', 'h': 'Waar de e-mail terechtkomt: Postvak IN, Ongewenste e-mail of in quarantaine.'},
    {'k': 'uitzondering', 'l': 'Uitzonderingen', 'h': 'Afzenders, systemen en websites die INKY anders moet behandelen.'},
    {'k': 'tekst', 'l': 'Teksten en melden', 'h': 'Eigen uitleg in de balken en wat medewerkers zelf kunnen doen.'},
]

_BALK = [['NEUTRAL', 'Altijd een balk', 'Blauw of grijs bij gewone e-mail, geel en rood bij verdachte e-mail.'],
         ['CAUTION', 'Alleen bij verdachte e-mail', 'Geel en rood. Gewone e-mail blijft zonder balk.'],
         ['DANGER', 'Alleen bij gevaarlijke e-mail', 'Alleen rood. Medewerkers zien gele waarschuwingen dan niet meer.']]
_AANPASSEN = [['NEUTRAL', 'Altijd aanpassen', ''], ['CAUTION', 'Alleen bij geel en rood', ''], ['DANGER', 'Alleen bij rood', ''], ['NONE', 'Nooit aanpassen', '']]
_LINK = [['NEUTRAL', 'Bij elke link', 'Veilig maar hinderlijk: bij elke link een extra klik.'], ['CAUTION', 'Bij geel en rood', 'Bij verdachte en gevaarlijke e-mail of websites.'],
         ['DANGER', 'Alleen bij rood', 'Alleen bij gevaarlijke e-mail of websites.'], ['NONE', 'Nooit', 'Medewerkers gaan altijd direct door. INKY houdt de kliks wel bij.']]
_DOEL = [['INBOX', 'Postvak IN', ''], ['JUNK', 'Ongewenste e-mail', ''], ['USER_Q', 'Quarantaine (medewerker mag vrijgeven)', ''], ['ADMIN_Q', 'Quarantaine (alleen de beheerder)', '']]


def _v(groep, kaart, k, soort, label, uitleg, opties=None, **x):
    return {'g': groep, 'kaart': kaart, 'k': k, 's': soort, 'l': label, 'h': uitleg, **({'o': opties} if opties else {}), **x}


_B, _S, _D, _U, _T = (g['k'] for g in GROEPEN)
VELDEN = [
    # ---------------------------------------------------------------- balken
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.verbosityLevel', 'keuze', 'Hoe groot is de balk?', 'Hoe meer tekst, hoe hoger de balk. De uitleg blijft altijd bereikbaar via de knop Details.', [
        ['micro', 'Klein', 'Alleen de kleur en de afzender. De reden staat achter Details.'], ['minimal', 'Normaal', 'Ook de reden in een paar woorden, bijvoorbeeld Mogelijk phishing.'],
        ['verbose', 'Groot', 'De reden met een zin uitleg erbij.']]),
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.footerLinksInsideBanner', 'aan', 'Knoppen in het gekleurde vlak', 'Uit: de knoppen Veilig, Spam en Phishing staan onder de balk. Dat maakt het geheel iets hoger.'),
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.useFooterButtons', 'aan', 'Knoppen als echte knop tekenen', 'Uit: de knoppen zijn gewone onderstreepte woorden.'),
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.includeImageLeft', 'aan', 'Pictogram links in de balk', 'Een vinkje, uitroepteken of kruis. Handig voor wie kleuren slecht ziet, maar de balk wordt hoger.'),
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.includeImageRight', 'aan', 'Logo rechts in de balk', 'Standaard het logo van INKY. Je kunt hier het logo van de klant neerzetten.'),
    _v(_B, 'Grootte en inhoud', 'bannerConfiguration.useNeutralKnownColor', 'aan', 'Bekende afzenders blauw', 'Aan: collega\'s en bekende afzenders krijgen een blauwe balk, onbekende een grijze. Uit: alles grijs.'),
    _v(_B, 'Wanneer komt er een balk?', 'minimumThreatLevelToInjectExternally', 'keuze', 'E-mail van buiten', 'Advies: altijd. Dan ziet iedereen meteen dat een e-mail van buiten komt.', _BALK),
    _v(_B, 'Wanneer komt er een balk?', 'minimumThreatLevelToInjectInternally', 'keuze', 'E-mail van collega\'s', 'Vinden medewerkers de balken te druk, kies hier dan Alleen bij verdachte e-mail.', _BALK),
    _v(_B, 'Wanneer komt er een balk?', 'alwaysInjectAtLeastLinks', 'aan', 'Meldknop ook zonder balk', 'Staat er geen balk, dan staat er nog wel een klein regeltje waarmee een medewerker de e-mail kan melden.'),
    _v(_B, 'Taal', 'defaultLanguageCode', 'taal', 'Taal van de balken', 'Ook de pagina\'s achter de knoppen komen in deze taal. INKY vraagt om het aan support te melden als je dit wijzigt: bij e-mail naar buiten haalt INKY de balk weg op basis van de tekst.'),
    _v(_B, 'Taal', 'honorLangHeader', 'aan', 'Taal van de medewerker volgen', 'Alleen als de e-mailregels van de klant per medewerker een taal meegeven. Meestal uit.', meer=True),
    _v(_B, 'Bijzondere e-mail', 'minimumThreatLevelToModifyCalendar', 'keuze', 'Vergaderverzoeken', 'Een balk in een vergaderverzoek kan de uitnodiging onbruikbaar maken. INKY raadt aan: alleen bij rood.', _AANPASSEN),
    _v(_B, 'Bijzondere e-mail', 'minimumThreatLevelToModifyClearSigned', 'keuze', 'Digitaal ondertekende e-mail', 'Met een balk erin klopt de handtekening niet meer en geeft Outlook een melding.', _AANPASSEN, meer=True),
    _v(_B, 'Bijzondere e-mail', 'minimumThreatLevelToModifyEncryptedOpaqueSigned', 'keuze', 'Versleutelde e-mail', 'Met een balk erin kan de ontvanger de e-mail soms niet openen.', _AANPASSEN, meer=True),
    _v(_B, 'Bijzondere e-mail', 'upgradePlainText', 'aan', 'Ook een balk in e-mail met alleen tekst', 'INKY maakt er dan een gewone opgemaakte e-mail van.', meer=True),
    _v(_B, 'Bijzondere e-mail', 'includeReportLinkInPlainText', 'aan', 'Meldregel in e-mail met alleen tekst', 'Voor e-mail die niet wordt omgezet.', meer=True),
    _v(_B, 'Bijzondere e-mail', 'avoidBreakingDKIMIfNoBanner', 'aan', 'Zonder balk de e-mail helemaal niet aanpassen', 'Ook links worden dan niet meer beschermd in e-mail zonder balk.', meer=True),
    _v(_B, 'Bijzondere e-mail', 'sanitizeHTML', 'aan', 'Gevaarlijke code uit e-mail halen', 'Laat dit aan.', meer=True),
    # ---------------------------------------------------------------- controle
    _v(_S, 'Spam', 'spamSensitivity', 'schaal', 'Hoe snel is iets spam?', 'Naar rechts: er wordt meer als spam gezien, ook eens iets dat goed is. Naar links: er komt meer door.'),
    _v(_S, 'Spam', 'spamEnableInkyResults', 'aan', 'INKY controleert zelf op spam', 'Alleen uit als een ander spamfilter dit voor INKY doet.'),
    _v(_S, 'Spam', 'spamTrustUpstreamLabel', 'aan', 'Ook luisteren naar het spamfilter van Microsoft', 'Zegt Microsoft dat iets spam is, dan neemt INKY dat over.'),
    _v(_S, 'Spam', 'graymailEnabled', 'aan', 'Nieuwsbrieven en reclame herkennen', 'INKY noemt dit Graymail: geen gevaar, wel afleiding.'),
    _v(_S, 'Spam', 'graymailRuleAutomation', 'aan', 'Nieuwsbrieven vanzelf naar een eigen map', 'INKY maakt \'s nachts bij elke medewerker een regel aan. Meld dit vooraf, anders zoeken mensen hun nieuwsbrief.'),
    _v(_S, 'Spam', 'graymailResultBucket', 'keuze', 'Nieuwsbrieven behandelen als', '', [['CAUTION_NON_SPAM', 'Gele balk, geen spam', ''], ['CAUTION_SPAM', 'Spam', 'Volgt dan de bezorging van spam.']], meer=True),
    _v(_S, 'Nep-afzenders', 'enableInternalNameMatching', 'aan', 'Iemand doet zich voor als collega', 'INKY vergelijkt de naam van de afzender met de medewerkers in Microsoft 365.'),
    _v(_S, 'Nep-afzenders', 'enableVipSpoofingChecks', 'aan', 'Iemand doet zich voor als directie (VIP)', 'Werkt alleen voor de namen op de VIP-lijst van de klant.'),
    _v(_S, 'Nep-afzenders', 'requireAuthenticatedVipEmail', 'aan', 'Ook het echte adres van een VIP controleren', 'Het adres klopt, maar is de e-mail echt door die persoon verstuurd?', meer=True),
    _v(_S, 'Nep-afzenders', 'matchVipNamesInSubject', 'aan', 'VIP-namen ook in het onderwerp zoeken', '', meer=True),
    _v(_S, 'Nep-afzenders', 'spoofedInternalSenderAlwaysDanger', 'aan', 'Vervalst eigen e-maildomein is altijd rood', 'E-mail die van de klant zelf lijkt te komen, maar dat niet is.'),
    _v(_S, 'Nep-afzenders', 'enableSenderProfiling', 'aan', 'Waarschuwen bij een nieuwe afzender', 'Een gele melding bij wie voor het eerst mailt. INKY moet de klant eerst een of twee weken leren kennen.'),
    _v(_S, 'Links en bijlagen', 'rewriteLinks', 'aan', 'Links controleren op het moment van klikken', 'Zo is een link ook veilig als de website pas later gevaarlijk wordt.'),
    _v(_S, 'Links en bijlagen', 'minimumThreatLevelToBlockExternally', 'keuze', 'Eerst een waarschuwing bij een link in e-mail van buiten', '', _LINK),
    _v(_S, 'Links en bijlagen', 'minimumThreatLevelToBlockInternally', 'keuze', 'Eerst een waarschuwing bij een link in e-mail van collega\'s', '', _LINK, meer=True),
    _v(_S, 'Links en bijlagen', 'linkRewritingDisallowContinue', 'aan', 'Gevaarlijke website echt tegenhouden', 'Uit: de medewerker krijgt een waarschuwing maar mag toch door.'),
    _v(_S, 'Links en bijlagen', 'qrCodeResultsEnabled', 'aan', 'Waarschuwen bij een QR-code', 'QR-codes worden veel gebruikt om inloggegevens te stelen.'),
    _v(_S, 'Links en bijlagen', 'enableExternalSharingCheck', 'aan', 'Waarschuwen bij gedeelde bestanden van buiten', 'Links naar SharePoint en OneDrive van een andere organisatie.'),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'newlyRegisteredDomainAgeThreshold', 'getal', 'Een domein is verdacht nieuw tot en met', 'Oplichters gebruiken vaak een domein van een paar dagen oud. 0 = niet controleren.', min=0, max=60, eenheid='dagen'),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'newlyRegisteredDomainThreatLevel', 'keuze', 'E-mail van een nieuw domein', '', [['CAUTION', 'Gele balk', ''], ['DANGER', 'Rode balk', '']]),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'burstCheckEnabled', 'aan', 'Mailbom herkennen', 'Opeens tientallen e-mails bij een persoon, vaak gevolgd door een nep-helpdesk die belt.'),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'burstMessageThreshold', 'getal', 'Mailbom vanaf', 'Te laag ingesteld geeft vals alarm.', min=10, max=1000, eenheid='berichten', meer=True),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'burstIntervalSeconds', 'getal', 'Binnen', '', min=60, max=3600, eenheid='seconden', meer=True),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'burstResultBucket', 'keuze', 'Mailbom behandelen als', '', [['CAUTION_NON_SPAM', 'Gele balk', ''], ['CAUTION_SPAM', 'Spam', ''], ['CAUTION_HI_SPAM', 'Zeker spam', '']], meer=True),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'blockedCountryCodes', 'landen', 'E-mail uit deze landen altijd rood', 'Alleen als de klant daar echt geen contact mee heeft.', meer=True),
    _v(_S, 'Nieuwe domeinen en mailbommen', 'blockedTLDs', 'lijst', 'Domeinen met dit einde altijd rood', 'Bijvoorbeeld xyz of top. Geldt ook voor links in de e-mail.', vorm='tld', meer=True),
    # ---------------------------------------------------------------- bezorging
    _v(_D, 'Waar komt de e-mail?', 'useInkyResultsForDelivery', 'aan', 'INKY bepaalt waar e-mail terechtkomt', 'Uit: INKY zet alleen een balk boven de e-mail en houdt niets tegen.'),
    *[_v(_D, 'Waar komt de e-mail?', f'deliveryMapping{k}{kant}', 'keuze', l, h, _DOEL, kant=kant, rij=k) for k, l, h in (
        ('Neutral', 'Gewone e-mail', 'Niets aan de hand.'), ('CautionNonSpam', 'Verdacht, geen spam', 'Gele balk, bijvoorbeeld een nieuwe afzender.'), ('CautionSpam', 'Waarschijnlijk spam', ''),
        ('CautionHiSpam', 'Zeker spam', ''), ('Danger', 'Gevaarlijk', 'Rode balk: phishing of een virus.'), ('DangerHi', 'Zeker gevaarlijk', '')) for kant in ('External', 'Internal')],
    # ---------------------------------------------------------------- uitzonderingen
    _v(_U, 'Afzenders', 'knownExternalSenders', 'lijst', 'Bekende afzenders van buiten', 'Vaste relaties: accountant, leverancier, softwarepartij. Ze krijgen een blauwe balk. INKY blijft ze gewoon controleren.', vorm='afzender'),
    _v(_U, 'Afzenders', 'allowedSenderDomains', 'koppel', 'Systemen die namens de klant mailen', 'Bijvoorbeeld het boekhoudpakket of de nieuwsbrief. Zonder deze regel lijkt dat op een vervalste afzender en wordt de balk rood.'),
    _v(_U, 'Afzenders', 'treatAllowedSenderDomainsAsInternal', 'keuze', 'Die e-mail behandelen als', '', [[True, 'E-mail van een collega', ''], [False, 'Bekende afzender van buiten', '']]),
    _v(_U, 'Afzenders', 'internalIPRanges', 'lijst', 'Eigen apparaten en servers (IP-adres)', 'Scanner, printer of eigen server die e-mail verstuurt. E-mail vanaf dit adres is altijd van binnen.', vorm='ip', tekst=True),
    _v(_U, 'Afzenders', 'treatTeamDomainsAsInternal', 'aan', 'Alle e-maildomeinen van de klant zijn van binnen', 'Heeft de klant meer domeinen, dan is e-mail daartussen gewoon van een collega.', meer=True),
    _v(_U, 'Links en bestanden', 'rewriteLinksHostExceptions', 'lijst', 'Websites waarvan de link niet wordt aangepast', 'Werkt een link niet meer door INKY, zet de website dan hier. Bijvoorbeeld leverancier.nl.', vorm='host'),
    _v(_U, 'Links en bestanden', 'rewriteLinksSenderExceptions', 'lijst', 'Afzenders waarvan de links niet worden aangepast', '', vorm='afzender', meer=True),
    _v(_U, 'Links en bestanden', 'trustedMicrosoftSharingTenants', 'lijst', 'Organisaties die bestanden mogen delen', 'Alleen de naam voor .sharepoint.com, bijvoorbeeld leverancier. Dan komt er geen waarschuwing bij gedeelde bestanden.', vorm='tenant'),
    _v(_U, 'Technisch', 'upgradePlainTextSenderExceptions', 'lijst', 'E-mail met alleen tekst niet omzetten van', 'Voor systemen die hun eigen e-mail weer inlezen.', vorm='afzender', meer=True),
    _v(_U, 'Technisch', 'sanitizeHTMLSenderExceptions', 'lijst', 'Code niet weghalen bij deze afzenders', 'Alleen als een e-mail er anders kapot uitziet.', vorm='afzender', meer=True),
    _v(_U, 'Technisch', 'burstSkipSenders', 'lijst', 'Telt niet mee voor een mailbom: afzenders', 'Bijvoorbeeld een bewakingssysteem dat veel e-mail stuurt.', vorm='afzender', meer=True),
    _v(_U, 'Technisch', 'burstIgnoreRecipients', 'lijst', 'Nooit een mailbom bij deze ontvangers', 'Bijvoorbeeld een postvak voor meldingen.', vorm='afzender', meer=True),
    # ---------------------------------------------------------------- teksten en melden
    _v(_T, 'Uitleg bij een waarschuwing', 'firstTimeSenderCustomText', 'tekst', 'Bij een nieuwe afzender', 'Komt in de gele balk. Leeg = geen extra tekst.', url='firstTimeSenderCustomURL'),
    _v(_T, 'Uitleg bij een waarschuwing', 'internalNameMatchCustomText', 'tekst', 'Bij iemand met de naam van een collega', 'Bijvoorbeeld: bel je collega voordat je iets doet.'),
    _v(_T, 'Uitleg bij een waarschuwing', 'qrCodeCustomText', 'tekst', 'Bij een QR-code', '', url='qrCodeCustomURL'),
    _v(_T, 'Uitleg bij een waarschuwing', 'sensitiveContentCategoryPasswordEnabled', 'aan', 'Letten op vragen naar wachtwoorden', ''),
    _v(_T, 'Uitleg bij een waarschuwing', 'sensitiveContentPasswordText', 'tekst', 'Tekst bij vragen naar een wachtwoord', '', url='sensitiveContentPasswordURL'),
    _v(_T, 'Uitleg bij een waarschuwing', 'sensitiveContentCategoryMoneyEnabled', 'aan', 'Letten op betaalverzoeken', ''),
    _v(_T, 'Uitleg bij een waarschuwing', 'sensitiveContentMoneyText', 'tekst', 'Tekst bij een betaalverzoek', 'Bijvoorbeeld: controleer een nieuw rekeningnummer altijd telefonisch.', url='sensitiveContentMoneyURL'),
    _v(_T, 'Wat medewerkers kunnen doen', 'reportingQuickActionLinks', 'aan', 'Knoppen Veilig, Spam en Phishing', 'Uit: er staat alleen Deze e-mail melden.'),
    _v(_T, 'Wat medewerkers kunnen doen', 'userSpecificAllowListOffered', 'aan', 'Zelf een afzender vertrouwen bij spam', 'Geldt alleen voor de medewerker zelf en alleen voor spam en nieuwsbrieven, nooit voor phishing.'),
    _v(_T, 'Wat medewerkers kunnen doen', 'reportingAuthenticationOffered', 'aan', 'Inloggen om meer te kunnen', 'Ingelogd kan een medewerker een afzender ook zelf blokkeren en de e-mail laten verwijderen.'),
    _v(_T, 'Wat medewerkers kunnen doen', 'reportingAuthenticationRequired', 'aan', 'Alleen melden na inloggen', 'Maakt melden lastiger. Meestal uit.', meer=True),
    _v(_T, 'Wat medewerkers kunnen doen', 'reportingQuickActionImplicitAuth', 'aan', 'Knoppen werken zonder in te loggen', '', meer=True),
    _v(_T, 'Meldingen doorsturen', 'customReportMappingPhish', 'lijst', 'Gemelde phishing ook mailen naar', 'Gemelde e-mail staat ook al in de app bij Gemelde e-mails.', vorm='mail', tekst=True),
    _v(_T, 'Meldingen doorsturen', 'customReportMappingSpam', 'lijst', 'Gemelde spam ook mailen naar', '', vorm='mail', tekst=True, meer=True),
    _v(_T, 'Meldingen doorsturen', 'customReportMappingSafe', 'lijst', 'Gemeld als veilig ook mailen naar', '', vorm='mail', tekst=True, meer=True),
    _v(_T, 'Linkjes in de balk', 'brandingAnchorText', 'tekst', 'Eerste linkje', 'Standaard Protection by INKY.', url='brandingURL', meer=True),
    _v(_T, 'Linkjes in de balk', 'faqAnchorText', 'tekst', 'Tweede linkje', 'Standaard FAQ. Leeg = het linkje verdwijnt en de balk wordt rustiger.', url='faqURL', meer=True),
]
VELD = {v['k']: v for v in VELDEN}

_MAP = ('NeutralExternal', 'CautionNonSpamExternal', 'CautionSpamExternal', 'CautionHiSpamExternal', 'DangerExternal', 'DangerHiExternal')


def _bezorg(*doel):
    return {f'deliveryMapping{k}': d for k, d in zip(_MAP, doel)}


_ALTIJD = {'spamEnableInkyResults': True, 'spamTrustUpstreamLabel': True, 'enableInternalNameMatching': True, 'enableVipSpoofingChecks': True, 'rewriteLinks': True, 'burstCheckEnabled': True, 'useInkyResultsForDelivery': True}
PROFIEL = {
    'soepel': {'l': 'Soepel', 'h': 'Weinig waarschuwingen. Er komt meer door, ook spam. Voor een klant die veel last heeft van waarschuwingen.', 'zet': {
        **_ALTIJD, 'spamSensitivity': 'INDEX6', 'enableSenderProfiling': False, 'requireAuthenticatedVipEmail': False, 'spoofedInternalSenderAlwaysDanger': True, 'newlyRegisteredDomainAgeThreshold': 14,
        'newlyRegisteredDomainThreatLevel': 'CAUTION', 'qrCodeResultsEnabled': False, 'enableExternalSharingCheck': False, 'minimumThreatLevelToBlockExternally': 'DANGER', 'linkRewritingDisallowContinue': False,
        **_bezorg('INBOX', 'INBOX', 'INBOX', 'JUNK', 'JUNK', 'ADMIN_Q')}},
    'advies': {'l': 'Aanbevolen', 'h': 'Goed beschermd zonder dat medewerkers er last van hebben. Past bij bijna elke klant.', 'zet': {
        **_ALTIJD, 'spamSensitivity': 'INDEX4', 'enableSenderProfiling': True, 'requireAuthenticatedVipEmail': True, 'spoofedInternalSenderAlwaysDanger': True, 'newlyRegisteredDomainAgeThreshold': 30,
        'newlyRegisteredDomainThreatLevel': 'CAUTION', 'qrCodeResultsEnabled': True, 'enableExternalSharingCheck': True, 'minimumThreatLevelToBlockExternally': 'DANGER', 'linkRewritingDisallowContinue': True,
        **_bezorg('INBOX', 'INBOX', 'JUNK', 'JUNK', 'ADMIN_Q', 'ADMIN_Q')}},
    'streng': {'l': 'Streng', 'h': 'Liever een keer te veel tegengehouden. Voor zorg, financien of een klant die net is aangevallen.', 'zet': {
        **_ALTIJD, 'spamSensitivity': 'INDEX2', 'enableSenderProfiling': True, 'requireAuthenticatedVipEmail': True, 'spoofedInternalSenderAlwaysDanger': True, 'newlyRegisteredDomainAgeThreshold': 60,
        'newlyRegisteredDomainThreatLevel': 'DANGER', 'qrCodeResultsEnabled': True, 'enableExternalSharingCheck': True, 'minimumThreatLevelToBlockExternally': 'CAUTION', 'linkRewritingDisallowContinue': True,
        **_bezorg('INBOX', 'INBOX', 'JUNK', 'USER_Q', 'ADMIN_Q', 'ADMIN_Q')}},
}
_ADV = PROFIEL['advies']['zet']
BEZORG_ADVIES = {k: v for k, v in _ADV.items() if k.startswith('deliveryMapping')}
# als = alle voorwaarden waar: veld -> lijst met waarden die niet goed zijn
PUNTEN = [
    {'k': 'stil', 'e': 'hoog', 'als': {'defaultOU': ['!', 'NONE', '', None]}, 't': 'INKY draait stil', 'h': 'Medewerkers zien geen balken. Dit hoort alleen tijdens een proef.', 'zet': {'defaultOU': 'NONE'}},
    {'k': 'niets-tegen', 'e': 'hoog', 'als': {'useInkyResultsForDelivery': [False]}, 't': 'INKY waarschuwt alleen en houdt niets tegen', 'h': 'Ook gevaarlijke e-mail komt gewoon in het Postvak IN.', 'zet': {'useInkyResultsForDelivery': True, **BEZORG_ADVIES}},
    {'k': 'gevaar-in', 'e': 'hoog', 'als': {'useInkyResultsForDelivery': [True], 'deliveryMappingDangerHiExternal': ['INBOX', 'JUNK', 'NONE']}, 't': 'Zeker gevaarlijke e-mail komt bij de medewerker', 'h': 'Die kan hem openen. In de quarantaine kan dat niet.', 'zet': {'deliveryMappingDangerHiExternal': 'ADMIN_Q'}},
    {'k': 'gevaar', 'e': 'midden', 'als': {'useInkyResultsForDelivery': [True], 'deliveryMappingDangerExternal': ['INBOX', 'JUNK', 'NONE']}, 't': 'Gevaarlijke e-mail gaat niet naar de quarantaine', 'h': 'Medewerkers vinden hem nog in hun postvak. INKY raadt de quarantaine aan.', 'zet': {'deliveryMappingDangerExternal': 'ADMIN_Q'}},
    {'k': 'gewoon-weg', 'e': 'hoog', 'als': {'useInkyResultsForDelivery': [True], 'deliveryMappingNeutralExternal': ['JUNK', 'USER_Q', 'ADMIN_Q']}, 't': 'Gewone e-mail komt niet in het Postvak IN', 'h': 'Medewerkers missen e-mail waar niets mee is.', 'zet': {'deliveryMappingNeutralExternal': 'INBOX'}},
    {'k': 'geel-weg', 'e': 'midden', 'als': {'useInkyResultsForDelivery': [True], 'deliveryMappingCautionNonSpamExternal': ['JUNK', 'USER_Q', 'ADMIN_Q']}, 't': 'Goede e-mail met een gele balk komt niet aan', 'h': 'Een nieuwe klant of leverancier verdwijnt zo ongemerkt.', 'zet': {'deliveryMappingCautionNonSpamExternal': 'INBOX'}},
    {'k': 'spam-in', 'e': 'midden', 'als': {'useInkyResultsForDelivery': [True], 'deliveryMappingCautionHiSpamExternal': ['INBOX', 'NONE']}, 't': 'Spam komt in het Postvak IN', 'h': 'INKY herkent het wel, maar legt het niet weg.', 'zet': {'deliveryMappingCautionSpamExternal': 'JUNK', 'deliveryMappingCautionHiSpamExternal': 'JUNK'}},
    {'k': 'geen-spam', 'e': 'hoog', 'als': {'spamEnableInkyResults': [False], 'spamTrustUpstreamLabel': [False]}, 't': 'Niemand controleert op spam', 'h': 'INKY kijkt niet zelf en neemt ook het oordeel van Microsoft niet over.', 'zet': {'spamEnableInkyResults': True, 'spamTrustUpstreamLabel': True}},
    {'k': 'spam-streng', 'e': 'midden', 'als': {'spamSensitivity': ['INDEX0', 'INDEX1']}, 't': 'Het spamfilter staat heel streng', 'h': 'Veel goede e-mail wordt als spam gezien.', 'zet': {'spamSensitivity': 'INDEX3'}},
    {'k': 'spam-los', 'e': 'midden', 'als': {'spamSensitivity': ['INDEX7', 'INDEX8']}, 't': 'Het spamfilter staat bijna open', 'h': 'Medewerkers krijgen veel spam.', 'zet': {'spamSensitivity': 'INDEX4'}},
    {'k': 'geel-verborgen', 'e': 'hoog', 'als': {'minimumThreatLevelToInjectExternally': ['DANGER', 'NONE']}, 't': 'Gele waarschuwingen zijn verborgen', 'h': 'Bij verdachte e-mail van buiten ziet een medewerker niets.', 'zet': {'minimumThreatLevelToInjectExternally': 'NEUTRAL'}},
    {'k': 'niet-melden', 'e': 'midden', 'als': {'alwaysInjectAtLeastLinks': [False], 'minimumThreatLevelToInjectExternally': ['CAUTION', 'DANGER', 'NONE']}, 't': 'Gewone e-mail kan niet gemeld worden', 'h': 'Mist INKY iets, dan heeft de medewerker geen knop om het te melden.', 'zet': {'alwaysInjectAtLeastLinks': True}},
    {'k': 'engels', 'e': 'laag', 'als': {'defaultLanguageCode': ['en-us', 'en-gb', 'en']}, 't': 'De balken zijn in het Engels', 'h': 'Niet iedereen begrijpt dan wat er staat.', 'zet': {'defaultLanguageCode': 'nl'}},
    {'k': 'vip', 'e': 'hoog', 'als': {'enableVipSpoofingChecks': [False]}, 't': 'Geen bescherming tegen directiefraude', 'h': 'Iemand kan zich als de directeur voordoen zonder waarschuwing.', 'zet': {'enableVipSpoofingChecks': True}},
    {'k': 'collega', 'e': 'midden', 'als': {'enableInternalNameMatching': [False]}, 't': 'Nep-collega\'s worden niet herkend', 'h': 'E-mail onder de naam van een collega krijgt geen waarschuwing.', 'zet': {'enableInternalNameMatching': True}},
    {'k': 'eigen-domein', 'e': 'midden', 'als': {'spoofedInternalSenderAlwaysDanger': [False]}, 't': 'Een vervalst eigen adres is niet altijd rood', 'h': 'E-mail die van de klant zelf lijkt te komen, kan met een gele balk aankomen.', 'zet': {'spoofedInternalSenderAlwaysDanger': True}},
    {'k': 'nieuw', 'e': 'laag', 'als': {'enableSenderProfiling': [False]}, 't': 'Geen melding bij een nieuwe afzender', 'h': 'Zet dit aan als INKY een of twee weken bij de klant draait.', 'zet': {'enableSenderProfiling': True}},
    {'k': 'links', 'e': 'hoog', 'als': {'rewriteLinks': [False]}, 't': 'Links worden niet gecontroleerd', 'h': 'Een link die na ontvangst gevaarlijk wordt, is dan gewoon te openen.', 'zet': {'rewriteLinks': True}},
    {'k': 'door', 'e': 'midden', 'als': {'rewriteLinks': [True], 'linkRewritingDisallowContinue': [False]}, 't': 'Medewerkers mogen toch naar een gevaarlijke website', 'h': 'Ze krijgen een waarschuwing, maar kunnen doorklikken.', 'zet': {'linkRewritingDisallowContinue': True}},
    {'k': 'door-nooit', 'e': 'midden', 'als': {'rewriteLinks': [True], 'minimumThreatLevelToBlockExternally': ['NONE']}, 't': 'Geen waarschuwing bij een gevaarlijke link', 'h': 'INKY houdt de klik alleen bij.', 'zet': {'minimumThreatLevelToBlockExternally': 'DANGER'}},
    {'k': 'domein-oud', 'e': 'laag', 'als': {'newlyRegisteredDomainAgeThreshold': [0]}, 't': 'Nieuwe domeinen worden niet gecontroleerd', 'h': 'Veel phishing komt van een domein dat een paar dagen bestaat.', 'zet': {'newlyRegisteredDomainAgeThreshold': 30}},
    {'k': 'agenda', 'e': 'midden', 'als': {'minimumThreatLevelToModifyCalendar': ['NEUTRAL']}, 't': 'Vergaderverzoeken kunnen kapotgaan', 'h': 'INKY zet in elke uitnodiging een balk. INKY raadt dit zelf af.', 'zet': {'minimumThreatLevelToModifyCalendar': 'DANGER'}},
    {'k': 'melden-inlog', 'e': 'laag', 'als': {'reportingAuthenticationRequired': [True]}, 't': 'Melden kan alleen na inloggen', 'h': 'Medewerkers melden dan minder.', 'zet': {'reportingAuthenticationRequired': False}},
    {'k': 'mailbom', 'e': 'laag', 'als': {'burstCheckEnabled': [False]}, 't': 'Een mailbom wordt niet herkend', 'h': 'Vaak belt er daarna een nep-helpdesk.', 'zet': {'burstCheckEnabled': True}},
]

# `zet` = direct klaarzetten; `stap` = het spamfilter een stand strenger (-1) of soepeler (+1); `veld` = naar de juiste uitzondering; `naar` = ander tabblad van INKY
KLACHTEN = [
    {'k': 'spam', 't': 'Er komt te veel spam door', 'h': 'Het spamfilter gaat een stand strenger en spam gaat naar Ongewenste e-mail.', 'stap': -1,
     'zet': {'spamEnableInkyResults': True, 'spamTrustUpstreamLabel': True, 'useInkyResultsForDelivery': True, 'deliveryMappingCautionSpamExternal': 'JUNK', 'deliveryMappingCautionHiSpamExternal': 'JUNK'}},
    {'k': 'goed-weg', 't': 'Goede e-mail komt in Ongewenste e-mail', 'h': 'Gaat het om een afzender, sta die dan toe. Gebeurt het vaak, dan gaat het spamfilter een stand soepeler.', 'stap': 1, 'zet': {'deliveryMappingCautionNonSpamExternal': 'INBOX'}, 'naar': 'lijsten', 'naarT': 'Afzender toestaan'},
    {'k': 'phishing', 't': 'Er komt phishing door', 'h': 'Gevaarlijke e-mail gaat naar de quarantaine en gevaarlijke links gaan dicht.',
     'zet': {'useInkyResultsForDelivery': True, 'deliveryMappingDangerExternal': 'ADMIN_Q', 'deliveryMappingDangerHiExternal': 'ADMIN_Q', 'rewriteLinks': True, 'linkRewritingDisallowContinue': True, 'enableSenderProfiling': True, 'enableInternalNameMatching': True}},
    {'k': 'directeur', 't': 'Iemand doet zich voor als de directeur', 'h': 'De controle gaat aan. Zet daarna de namen van de directie op de VIP-lijst.', 'zet': {'enableVipSpoofingChecks': True, 'requireAuthenticatedVipEmail': True, 'enableInternalNameMatching': True}, 'naar': 'vips', 'naarT': 'Naar de VIP-lijst'},
    {'k': 'groot', 't': 'De balken zijn te groot', 'h': 'De kleinste balk: alleen kleur en afzender, zonder pictogram en logo.',
     'zet': {'bannerConfiguration.verbosityLevel': 'micro', 'bannerConfiguration.footerLinksInsideBanner': True, 'bannerConfiguration.useFooterButtons': False, 'bannerConfiguration.includeImageLeft': False, 'bannerConfiguration.includeImageRight': False}},
    {'k': 'veel', 't': 'Er staan te veel balken', 'h': 'E-mail van collega\'s krijgt alleen nog een balk als er iets mis is. E-mail van buiten houdt de balk.', 'zet': {'minimumThreatLevelToInjectInternally': 'CAUTION', 'alwaysInjectAtLeastLinks': True}},
    {'k': 'engels', 't': 'De balken zijn in het Engels', 'h': 'Balken en uitlegpagina\'s in het Nederlands.', 'zet': {'defaultLanguageCode': 'nl'}},
    {'k': 'bekend', 't': 'Een vaste relatie krijgt steeds een waarschuwing', 'h': 'Zet de afzender bij de bekende afzenders. INKY blijft controleren of hij echt is.', 'veld': 'knownExternalSenders'},
    {'k': 'systeem', 't': 'Ons eigen pakket of systeem krijgt een rode balk', 'h': 'Boekhoudpakket, website of nieuwsbrief: geef op welk domein namens de klant mag mailen.', 'veld': 'allowedSenderDomains'},
    {'k': 'scanner', 't': 'E-mail van de scanner of printer krijgt een rode balk', 'h': 'Zet het IP-adres van het apparaat of van de locatie bij de eigen apparaten.', 'veld': 'internalIPRanges'},
    {'k': 'link', 't': 'Een link werkt niet meer', 'h': 'Zet de website bij de uitzonderingen. INKY past die link dan niet meer aan.', 'veld': 'rewriteLinksHostExceptions'},
    {'k': 'delen', 't': 'Steeds een waarschuwing bij gedeelde bestanden', 'h': 'Zet de organisatie die deelt bij de uitzonderingen.', 'veld': 'trustedMicrosoftSharingTenants'},
    {'k': 'agenda', 't': 'Vergaderverzoeken of ondertekende e-mail gaan kapot', 'h': 'INKY past deze e-mail alleen nog aan als hij gevaarlijk is.', 'zet': {'minimumThreatLevelToModifyCalendar': 'DANGER', 'minimumThreatLevelToModifyClearSigned': 'DANGER', 'minimumThreatLevelToModifyEncryptedOpaqueSigned': 'DANGER'}},
    {'k': 'nieuws', 't': 'Te veel nieuwsbrieven', 'h': 'INKY herkent nieuwsbrieven en zet ze in een eigen map. Meld dit vooraf aan de medewerkers.', 'zet': {'graymailEnabled': True, 'graymailRuleAutomation': True}},
]

# alles wat de app leest: instellingen uit VELDEN, hun adresvelden en wat alleen voor het oordeel nodig is
LEZEN = list(dict.fromkeys(['lastModified', 'defaultOU', *(v['k'].split('.')[0] for v in VELDEN), *(v['url'] for v in VELDEN if v.get('url'))]))
BANNER = [v['k'].split('.')[1] for v in VELDEN if v['k'].startswith('bannerConfiguration.')] + ['imageLeftIconPack']
