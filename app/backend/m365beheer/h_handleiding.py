"""Handleidingen voor medewerkers bij de aankondigingen (v2.151, h_aankondiging).

De aankondigingsmail blijft kort; als bijlage gaat een uitgebreide handleiding (PDF, h_handleiding_pdf) mee: stap voor stap, met een
nagetekend schermvoorbeeld bij de stappen, voorbeelden van goed en fout, veelgestelde vragen en hulp. Gewone taal, 'je'.

Per product (sleutel zoals in h_aankondiging: 'phishing', 'myglue', 'u:mfa' ...):
  doel     wat je na het lezen kunt
  duur     hoe lang het kost
  nodig    wat je bij de hand moet hebben
  stappen  [{t: titel, x: uitleg, s: scherm (optioneel), tip: (optioneel)}]
  voorbeeld {t: kop, goed: [...], fout: [...]}  (optioneel)
  vragen   [(vraag, antwoord)]
Scherm: {'app': naam in de titelbalk, 'tel': True voor een telefoon, 'r': [regels]}; regels:
  ('h', tekst) kop   ('t', tekst) tekst   ('k', label) knop   ('K', label) knop waarop je klikt (gemarkeerd)
  ('v', label, waarde) invulveld   ('V', label, waarde) invulveld dat je invult (gemarkeerd)   ('x', label, aan) vinkje
  ('m', tekst, 'g'|'o'|'r'|'b') melding   ('mail', afzender, onderwerp, extern) mail in de lijst   ('qr',) QR-code
Teksten mogen {klant}, {servicedesk} en de velden van de aankondiging bevatten (zie h_aankondiging.waarden_van).
"""
from __future__ import annotations

SD = 'Neem contact op met de servicedesk: {servicedesk}.'

HANDLEIDINGEN: dict = {
    # ------------------------------------------------------------------ phishing
    'phishing': {
        'doel': 'Je herkent een nep-mail (phishing) en weet wat je doet als je twijfelt of toch hebt geklikt.',
        'duur': '5 minuten lezen', 'nodig': ['Je werkmail in Outlook'],
        'stappen': [
            {'t': 'Kijk eerst naar de afzender', 'x': 'Wijs met je muis op de naam van de afzender (niet klikken). Je ziet dan het echte e-mailadres. Klopt de naam van het bedrijf niet precies, of is het een vreemd adres? Dan is het verdacht.',
             's': {'app': 'Outlook', 'r': [('mail', 'PostNL Bezorging <info@postnl-pakket-track.com>', 'Je pakket kon niet worden bezorgd', True), ('m', 'Het adres eindigt op postnl-pakket-track.com, niet op postnl.nl', 'o')]},
             'tip': 'Staat er "Extern" bij een mail die zegt dat hij van een collega komt? Dan klopt er iets niet.'},
            {'t': 'Let op druk en haast', 'x': 'Nep-mails willen dat je snel handelt: "binnen 24 uur", "laatste waarschuwing", "je account wordt geblokkeerd". Een echt bedrijf zet je zelden zo onder druk.',
             's': {'app': 'Outlook', 'r': [('h', 'Je wachtwoord verloopt vandaag!'), ('t', 'Klik binnen 2 uur op de knop, anders wordt je account geblokkeerd.'), ('k', 'Wachtwoord behouden')]}},
            {'t': 'Controleer een link voordat je klikt', 'x': 'Wijs met je muis op de link of knop (niet klikken). Onderin het scherm of in een klein vakje zie je waar de link echt naartoe gaat. Is dat een onbekende website? Niet klikken.',
             's': {'app': 'Outlook', 'r': [('K', 'Bekijk je factuur'), ('m', 'Gaat naar: http://factuur-0365-login.top/inloggen', 'r')]}},
            {'t': 'Twijfel je? Meld de mail', 'x': 'Klik niet op links of bijlagen. Klik in Outlook bovenaan op "Rapporteren" (of "Phishing melden") en kies "Phishing rapporteren". Geen knop? Stuur de mail door naar de servicedesk.',
             's': {'app': 'Outlook', 'r': [('k', 'Beantwoorden'), ('k', 'Doorsturen'), ('K', 'Rapporteren'), ('t', 'Kies: Phishing rapporteren')]}},
            {'t': 'Toch geklikt op een oefenmail?', 'x': 'Dan zie je meteen een pagina met uitleg waaraan je de mail had kunnen herkennen. Lees die rustig door. Je krijgt geen straf of verwijt: het is een oefening.',
             's': {'app': 'Browser', 'r': [('m', 'Dit was een oefenmail van {klant}', 'b'), ('t', 'Geen zorgen: er is niets gebeurd. Hieronder zie je waaraan je deze mail had kunnen herkennen.')]}},
            {'t': 'Geklikt op een echte verdachte mail? Meld het direct', 'x': 'Heb je je wachtwoord ingevuld of een bijlage geopend en twijfel je? Bel of mail direct de servicedesk. Hoe sneller, hoe minder schade. Zet je computer niet uit.'},
        ],
        'voorbeeld': {'t': 'Echt of nep?', 'goed': ['Afzender eindigt op het echte domein (bijv. @postnl.nl)', 'Je verwachtte de mail (je hebt iets besteld)', 'Geen haast of dreiging', 'Link gaat naar de echte website'],
                      'fout': ['Afzender lijkt op een bekend bedrijf maar het adres klopt net niet', '"Binnen 24 uur", "laatste kans", "account geblokkeerd"', 'Vraagt om in te loggen, te betalen of een bijlage te openen', 'Spelfouten of een vreemde aanhef ("Geachte klant")']},
        'vragen': [('Ziet iemand dat ik geklikt heb?', 'Er wordt bijgehouden hoeveel mensen klikken, om te zien of de oefening helpt. Het gaat om leren, niet om controleren; niemand krijgt problemen.'),
                   ('Hoe vaak komen er oefenmails?', 'Af en toe, op wisselende momenten. Je weet niet wanneer; dat is de bedoeling.'),
                   ('Ik twijfel of een mail een oefening is. Wat nu?', 'Behandel hem als echt: niet klikken en melden met "Rapporteren". Dat is altijd goed.')]},
    # ------------------------------------------------------------------ training
    'training': {
        'doel': 'Je opent de uitnodiging voor een training en rondt de training af.',
        'duur': '5 tot 10 minuten per training', 'nodig': ['Je werkmail', 'Geluid of ondertiteling (er zit een korte video in)'],
        'stappen': [
            {'t': 'Zoek de uitnodiging in je mail', 'x': 'Je krijgt een mail van BullPhish ID (afzender met "BullPhish" of "Security Awareness"). Deze mail is echt en komt namens {klant}. Staat hij niet in je Postvak IN? Kijk dan ook bij "Overige" of in Ongewenste e-mail.',
             's': {'app': 'Outlook', 'r': [('mail', 'Security Awareness Training', 'Nieuwe training: Phishing herkennen', True)]}},
            {'t': 'Klik op de knop in de mail', 'x': 'Klik op de knop om de training te starten. Je hoeft geen account aan te maken en geen wachtwoord in te vullen: de link is persoonlijk.',
             's': {'app': 'Outlook', 'r': [('h', 'Nieuwe training voor jou'), ('t', 'Duur: ongeveer 7 minuten'), ('K', 'Start training')]}},
            {'t': 'Bekijk de video', 'x': 'De training opent in je browser. Bekijk de korte video. Je kunt pauzeren en later verdergaan.',
             's': {'app': 'Browser - Training', 'r': [('h', 'Phishing herkennen'), ('t', '[ video 4:30 ]'), ('k', 'Afspelen')]}},
            {'t': 'Beantwoord de vragen', 'x': 'Na de video volgen een paar vragen. Fout antwoord? Geen probleem: je krijgt uitleg en kunt het opnieuw proberen.',
             's': {'app': 'Browser - Training', 'r': [('t', 'Vraag 1: Wat doe je met een verdachte mail?'), ('x', 'Doorsturen naar collega\'s', False), ('x', 'Melden met "Rapporteren"', True), ('K', 'Volgende')]}},
            {'t': 'Klaar: je ziet een bevestiging', 'x': 'Na de laatste vraag zie je dat de training is afgerond{deadline_tekst}. Je kunt het venster sluiten. Je krijgt geen herinneringen meer voor deze training.',
             's': {'app': 'Browser - Training', 'r': [('m', 'Training afgerond. Goed gedaan!', 'g')]}},
        ],
        'vragen': [('De link werkt niet of is verlopen.', 'Laat het de servicedesk weten; die stuurt een nieuwe uitnodiging.'),
                   ('Kan ik de training op mijn telefoon doen?', 'Ja, de link werkt ook op je telefoon of tablet.'),
                   ('Is de uitnodiging zelf geen phishing?', 'De mail van BullPhish ID komt echt namens {klant}. Twijfel je? Vraag het de servicedesk.')]},
    # ------------------------------------------------------------------ MyGlue
    'myglue': {
        'doel': 'Je hebt een MyGlue-account met een tweede stap, de extensie in je browser en (op iPhone/iPad) de app.',
        'duur': '15 minuten', 'nodig': ['Je werkcomputer', 'Je telefoon met de app Microsoft Authenticator', 'De uitnodiging van MyGlue in je mail (alleen als je nog geen account hebt)'],
        'stappen': [
            {'t': 'Al een MyGlue-account? Sla stap 2 en 3 over', 'x': 'Heb je al eerder een MyGlue-account gemaakt (ook bij een andere organisatie)? Dan maak je niets nieuws aan. Ga naar {adres}, log in met je werkadres en je wachtwoord, en ga verder bij stap 4. {klant} staat er vanzelf bij. Wachtwoord kwijt? Klik op "Forgot password".',
             's': {'app': 'MyGlue - Inloggen', 'r': [('h', 'Sign in to MyGlue'), ('V', 'Email', 'anna@voorbeeld.nl'), ('v', 'Password', '••••••••••••'), ('K', 'Sign In'), ('t', 'Forgot password?')]}},
            {'t': 'Nieuw: open de uitnodiging van MyGlue', 'x': 'Zoek in je mailbox op "MyGlue" (kijk ook in Ongewenste e-mail). Open de uitnodiging en klik op de knop om de uitnodiging te accepteren. Alleen met deze uitnodiging kun je een account aanmaken; geen uitnodiging gekregen? Laat het de servicedesk weten.',
             's': {'app': 'Outlook', 'r': [('mail', 'MyGlue <noreply@myglue.com>', 'You have been invited to MyGlue', True), ('K', 'Accept invitation')]}},
            {'t': 'Kies een nieuw, sterk wachtwoord', 'x': 'Dit is het enige wachtwoord dat je nog hoeft te onthouden. Gebruik het nergens anders. Tip: maak een zin van vier losse woorden, bijvoorbeeld "fiets-wolk-tafel-zomer".',
             's': {'app': 'MyGlue', 'r': [('v', 'E-mailadres', 'anna@voorbeeld.nl'), ('V', 'Nieuw wachtwoord', '••••••••••••••••'), ('K', 'Create account')]},
             'tip': 'Schrijf dit wachtwoord niet op een briefje bij je computer.'},
            {'t': 'Stel de tweede stap in', 'x': 'MyGlue vraagt om een tweede stap. Open de app Microsoft Authenticator op je telefoon, tik op + en kies "Ander account". Scan de QR-code op het scherm en vul de 6 cijfers uit de app in.',
             's': {'app': 'MyGlue - Tweede stap', 'r': [('t', 'Scan deze code met je Authenticator-app'), ('qr',), ('V', 'Code uit de app', '482 913'), ('K', 'Verify')]}},
            {'t': 'Installeer de extensie in je browser', 'x': '{extensie_stap}',
             's': {'app': 'Microsoft Edge - Invoegtoepassingen', 'r': [('h', 'MyGlue'), ('t', 'Kaseya'), ('K', 'Ophalen / Toevoegen')]}},
            {'t': 'Zet MyGlue vast en log in', 'x': 'Klik rechtsboven in de browser op het puzzelstukje en klik op de punaise naast MyGlue. Het MyGlue-pictogram staat nu altijd in beeld. Klik erop en log in met je MyGlue-account{adres_tekst}.',
             's': {'app': 'Microsoft Edge', 'r': [('t', 'Extensies'), ('K', 'MyGlue   [punaise]'), ('m', 'Het MyGlue-pictogram staat nu naast de adresbalk', 'g')]}},
            {'t': 'Een wachtwoord invullen op een website', 'x': 'Ga naar de inlogpagina van een website. Klik op het MyGlue-pictogram, kies het juiste wachtwoord en klik op "Invullen". MyGlue vult gebruikersnaam en wachtwoord voor je in.',
             's': {'app': 'MyGlue-extensie', 'r': [('v', 'Zoeken', 'leverancier'), ('t', 'Leveranciersportaal - Algemeen'), ('K', 'Invullen')]}},
            {'t': 'iPhone of iPad: installeer de app', 'x': 'Open de App Store, zoek "MyGlue" (of gebruik de link in de mail) en installeer de app. Log in met je MyGlue-account. Op Android is er geen app: open MyGlue in de browser van je telefoon{adres_tekst}.',
             's': {'app': 'App Store', 'tel': True, 'r': [('h', 'MyGlue'), ('t', 'Kaseya'), ('K', 'Download')]}},
        ],
        'voorbeeld': {'t': 'Waar bewaar je wachtwoorden?', 'goed': ['In MyGlue, in de map van je team of als persoonlijk wachtwoord', 'Eén sterk hoofdwachtwoord dat je nergens anders gebruikt'],
                      'fout': ['In een Excel-bestand of Word-document', 'Op een briefje onder het toetsenbord', 'Rondmailen of in Teams zetten', 'Opgeslagen in de browser']},
        'vragen': [('Ik ben mijn MyGlue-wachtwoord vergeten.', 'Klik op het inlogscherm op "Forgot password". Lukt het niet? ' + SD),
                   ('Kunnen collega\'s mijn persoonlijke wachtwoorden zien?', 'Nee. Persoonlijke wachtwoorden ziet alleen jij. Gedeelde mappen zien alleen de collega\'s die erbij horen.'),
                   ('Nieuwe telefoon?', 'Zet de tweede stap opnieuw klaar via de servicedesk voordat je je oude telefoon weggeeft.')]},
    'myglue-import': {
        'doel': 'Je zet je bestaande wachtwoorden in één keer over naar MyGlue: {voor_wat}',
        'duur': '15 minuten', 'nodig': ['Je MyGlue-account (eerst aanmaken)', 'Je werkcomputer'],
        'stappen': [
            {'t': 'Wachtwoorden uit je browser halen', 'x': 'Microsoft Edge: typ edge://wallet/passwords in de adresbalk, klik op de drie puntjes bij Wachtwoorden en kies "Wachtwoorden exporteren". Google Chrome: typ chrome://password-manager/settings en kies "Wachtwoorden exporteren". Je krijgt een bestand (CSV) in Downloads.',
             's': {'app': 'Microsoft Edge - Wachtwoorden', 'r': [('h', 'Wachtwoorden   ...'), ('K', 'Wachtwoorden exporteren')]}},
            {'t': 'Of: wachtwoorden uit Excel', 'x': 'Zet in Excel vijf kolommen naast elkaar: naam, gebruikersnaam, wachtwoord, website, notities. Eén wachtwoord per regel. Kies Bestand > Opslaan als > "CSV UTF-8".',
             's': {'app': 'Excel', 'r': [('t', 'naam | gebruikersnaam | wachtwoord | website | notities'), ('t', 'Leveranciersportaal | info@... | •••• | https://... |'), ('K', 'Opslaan als: CSV UTF-8')]}},
            {'t': 'Open Import in MyGlue', 'x': 'Open MyGlue, ga naar {klant} en klik links op Passwords (Wachtwoorden). Klik rechtsboven op Import en kies je CSV-bestand.',
             's': {'app': 'MyGlue - Passwords', 'r': [('k', 'New'), ('K', 'Import'), ('t', 'Kies bestand: wachtwoorden.csv')]}},
            {'t': 'Koppel de kolommen', 'x': 'Zet "Allow partial import" aan. Koppel: name = naam, username = gebruikersnaam, password = wachtwoord, url = website, notes = notities. Andere kolommen op Ignore. Klik op Run Import.',
             's': {'app': 'MyGlue - Import', 'r': [('x', 'Allow partial import', True), ('v', 'name', 'naam'), ('v', 'password', 'wachtwoord'), ('K', 'Run Import')]}},
            {'t': 'Zet ze in de juiste map', 'x': '{voor_stap}',
             's': {'app': 'MyGlue - Passwords', 'r': [('x', 'Leveranciersportaal', True), ('x', 'Webshop beheer', True), ('K', 'Move to folder')]}},
            {'t': 'Ruim op: dit is belangrijk', 'x': 'Verwijder het CSV-bestand meteen, ook uit Downloads en uit de prullenbak: er staan je wachtwoorden leesbaar in. Verwijder daarna de wachtwoorden uit je browser en zet "Aanbieden om wachtwoorden op te slaan" uit.',
             's': {'app': 'Microsoft Edge - Wachtwoorden', 'r': [('x', 'Aanbieden om wachtwoorden op te slaan', False), ('m', 'Vanaf nu vult MyGlue je wachtwoorden in', 'g')]}},
        ],
        'vragen': [('De import geeft fouten.', 'Met "Allow partial import" gaan de goede regels wel door. Na afloop krijg je een mail met wat niet lukte. Of laat de servicedesk het doen.'),
                   ('Ik mag niet importeren.', 'Importeren kan alleen met bewerkrechten. ' + SD),
                   ('Mijn persoonlijke wachtwoorden?', 'Die voeg je toe met de extensie (bij opslaan "Personal Password" op Yes) of in MyGlue met "Only me".')]},
    # ------------------------------------------------------------------ uitleg-onderdelen
    'u:mfa': {
        'doel': 'Je meldt je aan met je wachtwoord én een bevestiging in de Authenticator-app.',
        'duur': '10 minuten (eenmalig)', 'nodig': ['Je telefoon', 'Je werkcomputer'],
        'stappen': [
            {'t': 'Installeer Microsoft Authenticator', 'x': 'Open op je telefoon de App Store (iPhone) of Play Store (Android), zoek "Microsoft Authenticator" en installeer de app. Let op: de maker is Microsoft Corporation.',
             's': {'app': 'App Store', 'tel': True, 'r': [('h', 'Microsoft Authenticator'), ('t', 'Microsoft Corporation'), ('K', 'Download')]}},
            {'t': 'Meld je aan op je computer', 'x': 'Ga op je computer naar https://aka.ms/mfasetup of meld je aan bij Outlook. Microsoft zegt "Meer informatie vereist". Klik op Volgende.',
             's': {'app': 'Microsoft', 'r': [('h', 'Meer informatie vereist'), ('t', 'Je organisatie heeft meer informatie nodig om je account te beveiligen.'), ('K', 'Volgende')]}},
            {'t': 'Scan de QR-code met de app', 'x': 'Open de Authenticator-app, tik op + en kies "Werk- of schoolaccount" > "QR-code scannen". Richt de camera op de code op je computerscherm.',
             's': {'app': 'Microsoft - Authenticator instellen', 'r': [('t', 'Scan de QR-code met de Microsoft Authenticator-app'), ('qr',), ('K', 'Volgende')]}},
            {'t': 'Keur de testmelding goed', 'x': 'Microsoft stuurt een testmelding. Op je computer staat een getal. Typ dat getal in de app op je telefoon en tik op Ja.',
             's': {'app': 'Authenticator', 'tel': True, 'r': [('h', 'Aanmelding goedkeuren?'), ('V', 'Voer het getal in', '47'), ('K', 'Ja')]}},
            {'t': 'Zo werkt het voortaan', 'x': 'Meld je je aan op een nieuw apparaat of na een tijd, dan verschijnt het getal op je scherm en een melding op je telefoon. Typ het getal over en tik op Ja.',
             's': {'app': 'Microsoft', 'r': [('h', 'Aanmeldingsaanvraag goedkeuren'), ('t', 'Open de Authenticator-app en voer dit getal in:'), ('h', '47')]}},
            {'t': 'Melding die je niet verwacht? Afwijzen!', 'x': 'Krijg je een melding terwijl je niet zelf aan het aanmelden bent? Tik op "Nee, dit ben ik niet" en meld het direct bij de servicedesk. Iemand anders kent dan waarschijnlijk je wachtwoord.',
             's': {'app': 'Authenticator', 'tel': True, 'r': [('h', 'Aanmelding goedkeuren?'), ('K', 'Nee, dit ben ik niet'), ('m', 'Daarna je wachtwoord wijzigen en de servicedesk bellen', 'r')]}},
        ],
        'voorbeeld': {'t': 'Goedkeuren of niet?', 'goed': ['Je bent zelf net aan het aanmelden en ziet het getal op je eigen scherm'], 'fout': ['Er komt een melding terwijl je niets doet', 'Iemand belt en vraagt je een melding goed te keuren of een code te noemen']},
        'vragen': [('Nieuwe telefoon of telefoon kwijt?', SD + ' Wij zetten het opnieuw klaar.'), ('Heb ik internet nodig op mijn telefoon?', 'Voor de melding wel. Zonder internet kun je de 6-cijferige code uit de app gebruiken.'),
                   ('Mag ik dit op mijn privételefoon?', 'Ja. De app kan alleen aanmeldingen bevestigen; hij kan niets op je telefoon zien.')]},
    'u:legacy': {
        'doel': 'Je weet welke programma\'s je voor je werkmail gebruikt en wat je doet als iets niet meer verbindt.',
        'duur': '3 minuten', 'nodig': ['Je werkmail'],
        'stappen': [
            {'t': 'Gebruik Outlook voor je werkmail', 'x': 'Op je computer: het programma Outlook of outlook.office.com in de browser. Op je telefoon: de app Outlook.',
             's': {'app': 'Outlook', 'r': [('m', 'Outlook werkt gewoon door', 'g'), ('t', 'Postvak IN')]}},
            {'t': 'Oud programma? Overstappen', 'x': 'Gebruik je Thunderbird, Windows Mail of een oud mailprogramma met POP of IMAP? Die werkt niet meer. Installeer Outlook of gebruik de browser.',
             's': {'app': 'Oud mailprogramma', 'r': [('m', 'Kan geen verbinding maken met de server', 'r')]}},
            {'t': 'Printer of scanner die mailt', 'x': 'Verstuurt een scanner of ander apparaat geen mail meer? Meld het bij de servicedesk. Wij regelen een veilige manier.'},
        ],
        'vragen': [('Mijn telefoon geeft een foutmelding bij mail.', 'Verwijder het account uit de ingebouwde mail-app en installeer de app Outlook.')]},
    'u:apps': {
        'doel': 'Je weet hoe je een app aanvraagt die bij je werkaccount wil.',
        'duur': '3 minuten', 'nodig': ['De naam van de app'],
        'stappen': [
            {'t': 'Je ziet "Goedkeuring nodig"', 'x': 'Je probeert met je werkaccount in te loggen bij een app of website ("Aanmelden met Microsoft") en ziet dat goedkeuring van een beheerder nodig is.',
             's': {'app': 'Microsoft', 'r': [('h', 'Goedkeuring nodig'), ('t', 'Deze app heeft toestemming nodig van een beheerder.'), ('k', 'Terug naar de app')]}},
            {'t': 'Vraag de app aan', 'x': 'Stuur de servicedesk de naam van de app, de website en waarvoor je hem nodig hebt. Een schermafbeelding van de melding helpt.',
             's': {'app': 'Outlook - Nieuw bericht', 'r': [('v', 'Aan', '{servicedesk}'), ('v', 'Onderwerp', 'App aanvragen: Planningstool'), ('K', 'Verzenden')]}},
            {'t': 'Wacht op bericht', 'x': 'De servicedesk controleert of de app veilig is. Meestal is het dezelfde dag geregeld. Daarna kun je inloggen.'},
        ],
        'vragen': [('Waarom mag ik dit niet zelf?', 'Nep-apps vragen vaak zo\'n toestemming en kunnen dan je mail lezen. Een korte controle voorkomt dat.')]},
    'u:extern': {
        'doel': 'Je herkent mail van buiten de organisatie aan het label "Extern".',
        'duur': '3 minuten', 'nodig': ['Je werkmail'],
        'stappen': [
            {'t': 'Kijk naar het label', 'x': 'Bovenaan of in de onderwerpregel van mail van buiten staat "Extern". Mail van collega\'s heeft dat niet.',
             's': {'app': 'Outlook', 'r': [('mail', 'Directeur <directeur.bedrijf@gmail.com>', '[Extern] Even snel een betaling', True), ('m', 'Extern: deze mail komt van buiten de organisatie', 'o')]}},
            {'t': 'Extern + doet alsof het een collega is = verdacht', 'x': 'Zegt de mail dat hij van een collega of de directie komt, maar staat er "Extern"? Dan is het bijna zeker oplichting. Reageer niet.'},
            {'t': 'Bel bij twijfel', 'x': 'Vraagt een mail om te betalen, in te loggen of gegevens te sturen? Bel de afzender via een nummer dat je al kent (niet het nummer uit de mail).'},
            {'t': 'Meld verdachte mail', 'x': 'Klik in Outlook op "Rapporteren" > "Phishing rapporteren" of stuur de mail door naar de servicedesk.',
             's': {'app': 'Outlook', 'r': [('K', 'Rapporteren'), ('t', 'Phishing rapporteren')]}},
        ],
        'voorbeeld': {'t': 'Normaal of verdacht?', 'goed': ['Extern bij een mail van een leverancier die je kent en die je verwacht'], 'fout': ['Extern bij een mail "van je directeur" die om een snelle betaling vraagt', 'Extern bij een mail "van IT" die vraagt in te loggen']},
        'vragen': [('Is elke externe mail gevaarlijk?', 'Nee. Het label is een geheugensteun om even extra op te letten.')]},
    'u:forward': {
        'doel': 'Je leest je werkmail veilig, ook onderweg, zonder doorsturen naar een privé-adres.',
        'duur': '5 minuten', 'nodig': ['Je telefoon'],
        'stappen': [
            {'t': 'Installeer de app Outlook', 'x': 'Wil je werkmail op je telefoon? Installeer de app Outlook en meld je aan met je werkaccount.',
             's': {'app': 'App Store', 'tel': True, 'r': [('h', 'Microsoft Outlook'), ('K', 'Download')]}},
            {'t': 'Doorstuurregel stopt', 'x': 'Had je een regel die mail naar Gmail of een ander privé-adres stuurt? Die werkt niet meer. Je hoeft niets te doen.',
             's': {'app': 'Outlook - Regels', 'r': [('m', 'Doorsturen naar privé-adressen is uitgeschakeld', 'o')]}},
            {'t': 'Moet mail echt naar buiten?', 'x': 'Bijvoorbeeld naar een boekhouder? Vraag het aan bij de servicedesk; wij regelen het veilig.'},
        ],
        'vragen': [('Ik mis mail.', SD)]},
    'u:bijlagen': {
        'doel': 'Je weet waarom sommige bijlagen niet aankomen en wat je dan doet.',
        'duur': '3 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Welke bijlagen worden tegengehouden?', 'x': 'Programma\'s en scripts, zoals .exe, .js, .vbs, .iso en .bat. Gewone bestanden (PDF, Word, Excel, foto\'s) komen gewoon aan.',
             's': {'app': 'Outlook', 'r': [('t', 'factuur.pdf   - komt aan'), ('m', 'factuur.pdf.exe - tegengehouden', 'r')]}},
            {'t': 'Verwacht je een programma?', 'x': 'Vraag de leverancier om een downloadlink en meld het bij de servicedesk. Wij controleren en installeren het.'},
        ],
        'vragen': [('Een collega stuurde iets en het kwam niet aan.', 'De servicedesk kan het bericht controleren en vrijgeven als het veilig is.')]},
    'u:delen': {
        'doel': 'Je deelt een bestand veilig met een collega of externe partij.',
        'duur': '5 minuten', 'nodig': ['Het e-mailadres van de ontvanger'],
        'stappen': [
            {'t': 'Klik op Delen', 'x': 'Open het bestand in OneDrive, SharePoint of Teams, of klik er met rechts op, en kies "Delen".',
             's': {'app': 'OneDrive', 'r': [('t', 'Offerte 2027.docx'), ('K', 'Delen')]}},
            {'t': 'Vul het e-mailadres in', 'x': 'Typ de naam of het e-mailadres van de persoon. Kies of die mag bewerken of alleen bekijken.',
             's': {'app': 'Delen', 'r': [('V', 'Naam of e-mailadres', 'jan@leverancier.nl'), ('v', 'Rechten', 'Kan weergeven'), ('K', 'Verzenden')]}},
            {'t': 'Wat de ontvanger ziet', 'x': 'Een externe ontvanger krijgt een mail met een link. Bij openen vraagt Microsoft om een code die per mail komt, of om aan te melden.',
             's': {'app': 'Ontvanger', 'r': [('m', 'Er is een code verzonden naar jan@leverancier.nl', 'b'), ('V', 'Code', '12345678'), ('K', 'Verifiëren')]}},
            {'t': 'Oude links werken niet meer', 'x': '"Iedereen met de link" bestaat niet meer. Deel het bestand opnieuw met de juiste personen.'},
        ],
        'vragen': [('De ontvanger krijgt geen code.', 'Laat hem in de map Ongewenste e-mail kijken. Lukt het niet? ' + SD)]},
    'u:labels': {
        'doel': 'Je kiest het juiste gevoeligheidslabel voor een document of e-mail.',
        'duur': '5 minuten', 'nodig': ['Word, Excel, PowerPoint of Outlook'],
        'stappen': [
            {'t': 'Vind de knop Gevoeligheid', 'x': 'In Word, Excel en PowerPoint staat bovenaan (tabblad Start) de knop "Gevoeligheid". In Outlook zie je hem bij een nieuw bericht.',
             's': {'app': 'Word', 'r': [('k', 'Plakken'), ('k', 'Lettertype'), ('K', 'Gevoeligheid')]}},
            {'t': 'Kies het label', 'x': 'Klik op Gevoeligheid en kies het label dat past. Het label staat daarna bovenaan het document.',
             's': {'app': 'Word - Gevoeligheid', 'r': [('t', 'Openbaar'), ('t', 'Algemeen'), ('K', 'Vertrouwelijk'), ('t', 'Strikt vertrouwelijk')]}},
            {'t': 'Welk label kies ik?', 'x': 'Openbaar: mag iedereen zien (folder, website). Algemeen: gewoon werk. Vertrouwelijk: persoons-, klant- of financiële gegevens. Strikt vertrouwelijk: alleen voor een paar mensen; het bestand wordt versleuteld.'},
            {'t': 'Twijfel? Kies het zwaardere label', 'x': 'Te zwaar is geen probleem; te licht wel. Een collega kan het label aanpassen als het nodig is.'},
        ],
        'voorbeeld': {'t': 'Voorbeelden', 'goed': ['Salarisoverzicht: Vertrouwelijk', 'Nieuwsbrief: Openbaar', 'Medisch dossier: Strikt vertrouwelijk'], 'fout': ['Klantenlijst met adressen als Openbaar', 'Contract zonder label naar buiten sturen']},
        'vragen': [('Iemand kan mijn bestand niet openen.', 'Bij Strikt vertrouwelijk kunnen alleen bevoegden het openen. Kies een ander label of vraag de servicedesk.')]},
    'u:intune': {
        'doel': 'Je weet wat centraal beheer van je laptop betekent en wat je zelf doet.',
        'duur': '3 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Laat de laptop af en toe aan staan', 'x': 'Instellingen en updates komen binnen als de laptop aan staat en internet heeft. Laat hem bijvoorbeeld een keer per week een uur aan.'},
            {'t': 'Apps uit de Bedrijfsportal', 'x': 'Extra programma\'s installeer je via de app "Bedrijfsportal" op je laptop. Staat iets er niet in? Vraag het de servicedesk.',
             's': {'app': 'Bedrijfsportal', 'r': [('h', 'Apps'), ('t', 'Adobe Acrobat Reader'), ('K', 'Installeren')]}},
            {'t': 'Laptop kwijt? Meteen melden', 'x': 'Dan kunnen wij de laptop op afstand blokkeren of wissen, zodat niemand bij de gegevens kan.'},
        ],
        'vragen': [('Kan de organisatie mijn bestanden zien?', 'Nee. Beheer gaat over instellingen, updates en beveiliging, niet over je bestanden of wat je doet.')]},
    'u:telefoon': {
        'doel': 'Je hebt werkmail, Teams en bestanden veilig op je telefoon.',
        'duur': '10 minuten', 'nodig': ['Je telefoon', 'Je werkaccount'],
        'stappen': [
            {'t': 'Zet een schermvergrendeling aan', 'x': 'Zet een pincode, vingerafdruk of gezichtsherkenning op je telefoon (Instellingen > Beveiliging of Face ID en toegangscode).'},
            {'t': 'Installeer Outlook', 'x': 'Installeer Outlook uit de App Store of Play Store. Open de app en vul je werkadres in.',
             's': {'app': 'Outlook', 'tel': True, 'r': [('h', 'Account toevoegen'), ('V', 'E-mailadres', 'anna@voorbeeld.nl'), ('K', 'Doorgaan')]}},
            {'t': 'Meld je aan en bevestig', 'x': 'Vul je wachtwoord in en bevestig met de Authenticator-app. Soms vraagt de app om een pincode voor Outlook in te stellen.',
             's': {'app': 'Outlook', 'tel': True, 'r': [('m', 'Je organisatie beschermt de gegevens in deze app', 'b'), ('V', 'Pincode instellen', '••••'), ('K', 'OK')]}},
            {'t': 'Teams en OneDrive', 'x': 'Installeer op dezelfde manier Teams en OneDrive als je die nodig hebt. Je bent dan meestal al aangemeld.'},
            {'t': 'Ingebouwde mail-app', 'x': 'De ingebouwde mail-app van je telefoon werkt niet meer voor werkmail. Verwijder daar je werkaccount.'},
        ],
        'vragen': [('Kan de organisatie mijn foto\'s zien?', 'Nee. Alleen de werkgegevens in de Microsoft-apps zijn beveiligd en kunnen op afstand worden gewist.')]},
    'u:bitlocker': {
        'doel': 'Je weet wat je doet als je laptop om een herstelsleutel vraagt.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Meestal merk je niets', 'x': 'De versleuteling werkt op de achtergrond. Je meldt je aan zoals altijd.'},
            {'t': 'Blauw scherm met "BitLocker-herstel"?', 'x': 'Na een grote wijziging kan de laptop om een herstelsleutel vragen. Noteer de sleutel-ID die op het scherm staat en bel de servicedesk.',
             's': {'app': 'BitLocker-herstel', 'r': [('h', 'Voer de herstelsleutel in'), ('t', 'Sleutel-ID: 3F2A...'), ('V', 'Herstelsleutel', '______-______-______')]}},
            {'t': 'Geef de sleutel nooit aan een beller', 'x': 'De servicedesk geeft jou de sleutel, nooit andersom. Belt iemand en vraagt om je herstelsleutel? Hang op en meld het.'},
        ],
        'vragen': [('Wordt mijn laptop trager?', 'Nee, daar merk je niets van.')]},
    'u:hello': {
        'doel': 'Je meldt je snel en veilig aan op je laptop met een pincode, vingerafdruk of gezicht.',
        'duur': '5 minuten (eenmalig)', 'nodig': ['Je laptop'],
        'stappen': [
            {'t': 'Windows vraagt om een pincode', 'x': 'Bij de eerste aanmelding vraagt Windows om Windows Hello in te stellen. Klik op Volgende en bevestig met de Authenticator-app.',
             's': {'app': 'Windows Hello', 'r': [('h', 'Een pincode instellen'), ('K', 'Volgende')]}},
            {'t': 'Kies een pincode', 'x': 'Kies minimaal 6 cijfers die je nergens anders gebruikt (niet 123456 en niet je geboortedatum).',
             's': {'app': 'Windows Hello', 'r': [('V', 'Nieuwe pincode', '••••••'), ('V', 'Pincode bevestigen', '••••••'), ('K', 'OK')]}},
            {'t': 'Vingerafdruk of gezicht (optioneel)', 'x': 'Heeft je laptop een vingerafdruklezer of camera? Ga naar Instellingen > Accounts > Aanmeldingsopties en stel het in.'},
        ],
        'vragen': [('Pincode vergeten?', 'Klik op het aanmeldscherm op "Ik ben mijn pincode vergeten" of bel de servicedesk.'), ('Waarom is een pincode veiliger dan een wachtwoord?', 'De pincode werkt alleen op deze laptop. Wie hem kent, kan er op een andere computer niets mee.')]},
    'u:updates': {
        'doel': 'Je laat updates goed binnenkomen zonder dat je werk verloren gaat.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Melding "Opnieuw opstarten vereist"', 'x': 'Rechtsonder of in het Start-menu zie je dat een herstart nodig is. Sla je werk op en kies een moment, bijvoorbeeld het eind van de dag.',
             's': {'app': 'Windows Update', 'r': [('m', 'Opnieuw opstarten vereist', 'o'), ('k', 'Herstart plannen'), ('K', 'Nu opnieuw opstarten')]}},
            {'t': 'Na een paar dagen gaat het vanzelf', 'x': 'Herstart je niet, dan gebeurt het automatisch buiten werktijd. Sla je werk daarom altijd op voordat je naar huis gaat.'},
        ],
        'vragen': [('De update duurt lang.', 'Laat de laptop aan staan en aan de stroom. Duurt het langer dan een uur? ' + SD)]},
    'u:edr': {
        'doel': 'Je weet wat de beveiliging op je computer doet en wanneer je iets meldt.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Je merkt er meestal niets van', 'x': 'De beveiliging werkt op de achtergrond en kijkt naar verdacht gedrag.'},
            {'t': 'Een melding of vreemd gedrag?', 'x': 'Zie je een beveiligingsmelding, gaan bestanden vreemd heten of wordt de computer ineens heel traag? Meld het direct en laat de computer aan.',
             's': {'app': 'Beveiliging', 'r': [('m', 'Verdachte activiteit geblokkeerd', 'r')]}},
            {'t': 'Geen internet meer na een melding?', 'x': 'Dan heeft de servicedesk de computer mogelijk tijdelijk van het netwerk gehaald om schade te voorkomen. Wij nemen contact met je op.'},
        ],
        'vragen': [('Mag ik de beveiliging uitzetten als iets niet werkt?', 'Nee, nooit. Bel de servicedesk; wij lossen het op.')]},
    'u:melden': {
        'doel': 'Je weet wat je meldt, hoe snel en bij wie.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Wat meld je?', 'x': 'Geklikt op een verdachte link, je wachtwoord ergens ingevuld, laptop of telefoon kwijt, een melding die je niet verwacht, mail naar de verkeerde persoon met gevoelige gegevens.'},
            {'t': 'Meld het direct', 'x': 'Bel of mail de servicedesk ({servicedesk}). Ook als je twijfelt of zelf iets fout deed: je krijgt geen verwijt.',
             's': {'app': 'Outlook - Nieuw bericht', 'r': [('v', 'Aan', '{servicedesk}'), ('v', 'Onderwerp', 'Melding: geklikt op verdachte link'), ('K', 'Verzenden')]}},
            {'t': 'Zet niets uit, wis niets', 'x': 'Laat de computer aan en verwijder geen mails. Zo kunnen wij uitzoeken wat er gebeurd is.'},
        ],
        'vragen': [('Buiten werktijd?', 'Gebruik het spoednummer van de servicedesk.')]},
    'u:backup': {
        'doel': 'Je weet hoe je een verloren bestand of mail terug laat zetten.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Kijk eerst in de prullenbak', 'x': 'Verwijderde mail staat 30 dagen in "Verwijderde items". Bestanden in OneDrive of SharePoint staan in de Prullenbak.'},
            {'t': 'Niet gevonden? Meld het', 'x': 'Geef door: de naam van het bestand of de mail, waar het stond en wanneer je het voor het laatst zag.',
             's': {'app': 'Outlook - Nieuw bericht', 'r': [('v', 'Onderwerp', 'Bestand terugzetten'), ('t', 'Offerte 2027.docx, map Verkoop, laatst gezien op maandag'), ('K', 'Verzenden')]}},
        ],
        'vragen': [('Hoe ver terug kan het?', 'Dat hangt af van de afspraken met {klant}; vraag het de servicedesk.')]},
    'u:logging': {
        'doel': 'Je weet wat er wordt vastgelegd en waarom.',
        'duur': '1 minuut', 'nodig': [],
        'stappen': [
            {'t': 'Wat wordt vastgelegd?', 'x': 'Aanmeldingen en belangrijke handelingen in Microsoft 365, zoals het delen of verwijderen van bestanden.'},
            {'t': 'Waarvoor?', 'x': 'Om na een incident te kunnen nagaan wat er gebeurd is. Het wordt niet gebruikt om je werk te volgen.'},
        ],
        'vragen': [('Moet ik iets doen?', 'Nee.')]},
    'u:overstap': {
        'doel': 'Je bent voorbereid op de overstap naar het nieuwe netwerk.',
        'duur': '2 minuten', 'nodig': [],
        'stappen': [
            {'t': 'Voor de overstap', 'x': 'Sla je werk op en sluit je programma\'s af voor het afgesproken moment. Het internet is dan even niet beschikbaar.'},
            {'t': 'Na de overstap', 'x': 'Start je computer een keer opnieuw op. Controleer of internet, printen en gedeelde mappen werken.'},
            {'t': 'Werkt iets niet?', 'x': 'Meld het direct bij de servicedesk met wat er niet werkt en op welke computer.'},
        ],
        'vragen': [('Hoe lang duurt het?', 'Meestal korter dan een uur. Het precieze moment hoor je van je leidinggevende.')]},
    'u:wifi': {
        'doel': 'Je laptop en telefoon zijn verbonden met de nieuwe wifi.',
        'duur': '5 minuten', 'nodig': ['De naam en het wachtwoord van de nieuwe wifi (van je leidinggevende of de servicedesk)'],
        'stappen': [
            {'t': 'Laptop verbinden', 'x': 'Klik rechtsonder op het wifi-pictogram, kies de nieuwe wifi van kantoor, vink "Automatisch verbinden" aan en vul het wachtwoord in.',
             's': {'app': 'Windows - Wifi', 'r': [('K', 'Kantoor (nieuw)'), ('x', 'Automatisch verbinden', True), ('V', 'Wachtwoord', '••••••••')]}},
            {'t': 'Telefoon verbinden', 'x': 'Ga naar Instellingen > Wifi, kies de nieuwe wifi en vul het wachtwoord in.',
             's': {'app': 'Instellingen - Wifi', 'tel': True, 'r': [('K', 'Kantoor (nieuw)'), ('t', 'Kantoor (oud)')]}},
            {'t': 'Oude wifi vergeten', 'x': 'Klik met rechts op de oude wifi en kies "Vergeten", zodat je apparaat niet meer naar het oude netwerk zoekt.'},
            {'t': 'Bezoekers', 'x': 'Geef bezoekers het gastnetwerk, nooit het wachtwoord van de kantoorwifi.'},
        ],
        'vragen': [('Slecht signaal ergens in het pand?', 'Meld het bij de servicedesk met de plek.')]},
    'u:gastnetwerk': {
        'doel': 'Je weet welk netwerk je waarvoor gebruikt.',
        'duur': '1 minuut', 'nodig': [],
        'stappen': [
            {'t': 'Kantoornetwerk', 'x': 'Voor je werklaptop en zakelijke apparaten.'},
            {'t': 'Gastnetwerk', 'x': 'Voor bezoekers en privé-apparaten.'},
            {'t': 'Nieuw apparaat?', 'x': 'Sluit geen eigen router, slimme lamp of ander apparaat aan op het kantoornetwerk. Vraag het eerst aan de servicedesk.'},
        ],
        'vragen': [('Mijn privételefoon?', 'Die gebruik je op het gastnetwerk.')]},
}


try:   # onderwerpen voor tickets (werkplek, thuiswerken, server ...)
    from .h_werkplek_uitleg import HANDLEIDINGEN as _WERKPLEK
    HANDLEIDINGEN.update(_WERKPLEK)
except Exception:  # noqa: BLE001
    pass


def heeft(key: str) -> bool:
    return key in HANDLEIDINGEN


def inhoud(key: str, w: dict) -> dict | None:
    """Pure functie: de handleiding met ingevulde waarden (zelfde waarden als de aankondiging), of None."""
    from .h_aankondiging import _vul
    h = HANDLEIDINGEN.get(key)
    if key == 'u:labels' and isinstance(w.get('labelplan'), dict):   # v2.154: de echte labels van de klant
        from .h_labeluitleg import handleiding
        h = handleiding(w['labelplan']) or h
    if not h:
        return None

    def v(x):
        if isinstance(x, str):
            return _vul(x, w)
        if isinstance(x, (list, tuple)):
            return type(x)(v(y) for y in x)
        if isinstance(x, dict):
            return {k: v(y) for k, y in x.items()}
        return x
    uit = v(h)
    uit['stappen'] = [s for s in uit['stappen'] if str(s.get('x') or '').strip()]
    return uit
