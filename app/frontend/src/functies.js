// Alles wat je in de app kunt doen, doorzoekbaar via de zoekbalk bovenin.
// l = wat je ziet, v = scherm (menu-sleutel, of 'start:<tab>' voor het startscherm), t = tabblad in dat scherm,
// d = tabblad bij de eerstvolgende gebruiker/apparaat die je opent, k = extra zoekwoorden (synoniemen, Engels), h = korte uitleg.
export const FUNCTIES = [
  // ---------- Gebruikers
  { l: 'Nieuwe medewerker aanmaken', v: 'nieuw', k: 'nieuwe gebruiker account aanmaken onboarding indienst in dienst nieuw personeel user create toevoegen', h: 'Account, licentie, groepen en gedeelde postvakken' },
  { l: 'Meerdere medewerkers tegelijk aanmaken (bulk)', v: 'nieuw', t: 'bulk', k: 'bulk csv excel import veel gebruikers aanmaken onboarding', h: 'Uit een lijst of CSV' },
  { l: 'Medewerker uit dienst', v: 'uit', k: 'offboarding uitdienst vertrek ontslag account blokkeren licenties weghalen archiveren gedeeld postvak omzetten', h: 'Blokkeren, licenties eraf, postvak omzetten' },
  { l: 'Gebruiker zoeken en beheren', v: 'users', k: 'gebruikers medewerker account user wijzigen bewerken', h: 'Alle gegevens van een gebruiker' },
  { l: 'Wachtwoord resetten', v: 'users', d: 'gegevens', k: 'wachtwoord password reset vergeten nieuw wachtwoord opnieuw instellen', h: 'Kies de gebruiker > Wachtwoord' },
  { l: 'Account blokkeren of deblokkeren', v: 'users', d: 'gegevens', k: 'blokkeren deblokkeren uitschakelen inschakelen aanmelden blokkeren sign-in block', h: 'Kies de gebruiker' },
  { l: 'Alle sessies afmelden', v: 'users', d: 'gegevens', k: 'sessies afmelden uitloggen revoke sign out gehackt overal afmelden', h: 'Kies de gebruiker' },
  { l: 'Naam, functie of telefoonnummer wijzigen', v: 'users', d: 'gegevens', k: 'gegevens functie afdeling telefoon mobiel naam wijzigen weergavenaam manager', h: 'Kies de gebruiker > Gegevens' },
  { l: 'E-mailalias toevoegen', v: 'users', d: 'alias', k: 'alias aliassen extra e-mailadres proxyaddresses smtp adres primair adres wijzigen', h: 'Kies de gebruiker > Aliassen' },
  { l: 'Gebruiker aan groep toevoegen', v: 'users', d: 'groepen', k: 'groepen lidmaatschap lid toevoegen team distributielijst security groep', h: 'Kies de gebruiker > Groepen' },
  { l: 'Licentie toewijzen of weghalen', v: 'users', d: 'lic', k: 'licentie licenties toewijzen weghalen business premium standard e3 e5 sku', h: 'Kies de gebruiker > Licenties' },
  { l: 'OneDrive openen of overdragen', v: 'users', d: 'onedrive', k: 'onedrive bestanden toegang overdragen eigenaar provisionen klaarzetten', h: 'Kies de gebruiker > OneDrive' },
  { l: 'Toegang tot gedeeld postvak geven', v: 'users', d: 'shared', k: 'gedeeld postvak shared mailbox toegang volledige toegang verzenden als namens', h: 'Kies de gebruiker > Gedeelde postvakken' },
  { l: 'Wie heeft toegang tot dit postvak?', v: 'users', d: 'rechten', k: 'postvakrechten mailbox rechten full access send as automapping wie kan meelezen', h: 'Kies de gebruiker > Postvakrechten' },
  { l: 'MFA resetten of methoden bekijken', v: 'users', d: 'mfa', k: 'mfa authenticator tweestaps 2fa telefoon nieuwe telefoon opnieuw registreren methoden verwijderen tap', h: 'Kies de gebruiker > Beveiliging (MFA)' },
  { l: 'Licenties in bulk wijzigen', v: 'users', k: 'bulk licenties meerdere gebruikers tegelijk selecteren', h: 'Vink gebruikers aan in de lijst' },
  { l: 'Gasten bekijken', v: 'users', k: 'gasten guest extern externe gebruikers b2b', h: 'Filter Gasten' },
  // ---------- Tenant
  { l: 'Licenties en vrije licenties', v: 'lic', k: 'licenties overzicht vrij tekort kopen aantal sku abonnement', h: '' },
  { l: 'Inactieve gebruikers opruimen', v: 'opruim', k: 'inactief niet aangemeld opruimen ongebruikte licenties besparen 90 dagen', h: '' },
  { l: 'Authenticatiemethoden (beleid)', v: 'auth', k: 'authenticatie methoden beleid fido2 passkey sms authenticator tap', h: '' },
  { l: 'Wachtwoord zelf herstellen (SSPR)', v: 'auth', t: 'sspr', k: 'sspr self service wachtwoord herstellen zelf resetten', h: '' },
  { l: 'Migratie Microsoft 365 naar Microsoft 365 (tenant naar tenant)', v: 'migratie', t: 'tenant', k: 'cross tenant migratie tenant naar tenant overname fusie postvak verhuizen exchange online naar exchange online', h: '' },
  { l: 'OneDrive en SharePoint van tenant naar tenant (kopiëren en synchroniseren)', v: 'migratie', t: 'bestanden', k: 'onedrive sharepoint migratie tenant naar tenant bestanden kopieren synchroniseren bibliotheek site overname', h: '' },
  { l: 'PST-import naar postvak (zonder Outlook)', v: 'migratie', t: 'pst', k: 'pst import outlook gegevensbestand archief postvak importeren mailbox ost', h: '' },
  { l: 'Google Drive naar OneDrive en SharePoint', v: 'migratie', t: 'drive', k: 'google drive migratie bestanden onedrive sharepoint gedeelde drive workspace overzetten', h: '' },
  { l: 'App-registraties (geheimen, rechten, redirect-URI, eigenaren)', v: 'appreg', k: 'app registratie registraties app registration client secret geheim certificaat api rechten permissions toestemming consent redirect uri entra azure ad', h: '' },
  { l: 'Enterprise-apps (toegang, rechten, toestemming, galerie)', v: 'entapps', k: 'enterprise applications apps service principal toewijzen toegang sso saml galerie gallery toestemming consent intrekken risico rechten', h: '' },
  { l: 'Universal Print (printers, delen, afdruktaken)', v: 'print', k: 'printer printers printen universal print afdrukken share delen connector afdruktaak wachtrij toner papier', h: '' },
  { l: 'Voorwaardelijke toegang', v: 'ca', k: 'conditional access ca beleid mfa afdwingen blokkeren landen', h: '' },
  { l: 'Benoemde locaties (IP, landen)', v: 'ca', t: 'locaties', k: 'locaties ip adres land landen named locations vertrouwd kantoor', h: '' },
  { l: 'Domeinen en DNS', v: 'domeinen', k: 'domein dns mx spf dkim dmarc toevoegen verifieren txt records', h: '' },
  { l: 'Huisstijl aanmeldpagina', v: 'huisstijl', k: 'branding logo achtergrond aanmeldscherm inlogpagina huisstijl', h: '' },
  // ---------- Samenwerken
  { l: 'Agendarechten', v: 'agenda', k: 'agenda kalender rechten delen machtiging gemachtigde lezen bewerken', h: '' },
  { l: 'Groepen en gedeelde postvakken', v: 'groepen', k: 'groep team teams distributielijst gedeeld postvak shared mailbox aanmaken leden eigenaren', h: '' },
  { l: 'Gedeeld postvak aanmaken', v: 'groepen', k: 'gedeeld postvak aanmaken nieuw shared mailbox info@ algemeen adres', h: 'Groepen en postvakken > Nieuw' },
  { l: 'Distributielijst aanmaken', v: 'groepen', k: 'distributielijst distributiegroep mailgroep aanmaken nieuw', h: 'Groepen en postvakken > Nieuw' },
  { l: 'SharePoint-sites en extern delen', v: 'sharepoint', k: 'sharepoint sites extern delen sharing gasten site', h: '' },
  { l: 'Mapmachtigingen SharePoint', v: 'spmappen', k: 'mappen map machtigingen rechten sharepoint toegang map bibliotheek lezen bewerken', h: '' },
  { l: 'Toegang per map geven (onboarding)', v: 'spmappen', k: 'onboarding mappen nieuwe medewerker toegang sharepointgroepen zelfde als collega', h: 'Kies de site > Toegang per map' },
  // ---------- E-mail
  { l: 'Message trace (waar is mijn mail?)', v: 'exchange', t: 'trace', k: 'message trace mail kwijt niet aangekomen bezorging spoor zoeken e-mail volgen', h: '' },
  { l: 'Transportregels', v: 'exchange', t: 'regels', k: 'regels transportregels mail flow disclaimer handtekening', h: '' },
  { l: 'Connectors', v: 'exchange', t: 'connectors', k: 'connector connectors smarthost relay', h: '' },
  { l: 'Automatisch antwoord (afwezig)', v: 'afwezig', t: 'instellen', k: 'afwezig automatisch antwoord out of office ooo vakantie autoreply', h: '' },
  { l: 'Wie heeft automatisch antwoord aan?', v: 'afwezig', t: 'overzicht', k: 'afwezig overzicht out of office wie', h: '' },
  { l: 'Mail doorsturen', v: 'afwezig', t: 'doorsturen', k: 'doorsturen forward forwarding mail doorsturen naar extern', h: '' },
  { l: 'Archief en retentie', v: 'archief', k: 'archief online archief retentie bewaren verwijderen beleid litigation hold', h: '' },
  { l: 'Anti-spam', v: 'bedreiging', t: 'spam', k: 'spam anti-spam quarantaine blokkeren afzender toestaan', h: '' },
  { l: 'Anti-phishing', v: 'bedreiging', t: 'phish', k: 'phishing anti-phishing impersonatie spoofing', h: '' },
  { l: 'DKIM', v: 'bedreiging', t: 'dkim', k: 'dkim ondertekenen cname selector', h: '' },
  // ---------- Apparaten
  { l: 'Apparaten (Intune)', v: 'apparaten', k: 'apparaten laptop pc telefoon intune devices synchroniseren', h: '' },
  { l: 'BitLocker-herstelsleutel', v: 'apparaten', k: 'bitlocker herstelsleutel recovery key sleutel blauw scherm versleuteling', h: 'Zoek op sleutel-ID of kies het apparaat' },
  { l: 'Apparaat herstarten, wissen of verwijderen', v: 'apparaten', k: 'herstarten reboot wissen wipe verwijderen retire buiten gebruik', h: 'Kies het apparaat of vink er meerdere aan' },
  { l: 'Autopilot', v: 'autopilot', k: 'autopilot group tag registreren hardware hash reset', h: '' },
  { l: 'Configuratieprofielen', v: 'iprofielen', k: 'profielen configuratie beleid policies settings catalog compliance toewijzen', h: '' },
  { l: 'Apps uitrollen (Intune)', v: 'iapps', k: 'apps software installeren uitrollen store office edge winget', h: '' },
  { l: 'Inschrijving en Windows Hello', v: 'iinschrijving', k: 'inschrijving enrollment windows hello pincode esp', h: '' },
  { l: 'Android-inschrijving (QR-code)', v: 'iinschrijving', t: 'android', k: 'android qr code inschrijven telefoon enterprise', h: '' },
  // ---------- Compliance
  { l: 'Secure Score', v: 'securescore', k: 'secure score beveiligingsscore verbeteren', h: '' },
  { l: 'Apparaten compliance (Windows-versie, BitLocker)', v: 'capparaten', k: 'compliance apparaten windows 10 11 einde ondersteuning updates achter opschonen', h: '' },
  { l: 'MFA-overzicht per gebruiker', v: 'cgebruikers', t: 'mfa', k: 'mfa overzicht wie heeft geen mfa compliance gebruikers', h: '' },
  { l: 'Beheerders (Global Admins)', v: 'cgebruikers', t: 'admins', k: 'beheerders global admin rollen admins', h: '' },
  { l: 'Copilot-readiness', v: 'copilot', k: 'copilot ai readiness klaar', h: '' },
  { l: 'NEN 7510 (rapport)', v: 'nen7510', k: 'nen 7510 zorg rapport pdf compliance', h: '' },
  // ---------- Overig per klant
  { l: 'Migratie (IMAP, Google, Exchange)', v: 'migratie', k: 'migratie imap google gmail exchange overzetten mailbox verhuizen', h: '' },
  { l: 'Nieuwe migratie starten', v: 'migratie', t: 'nieuw', k: 'migratie starten nieuwe imap batch', h: '' },
  { l: 'Automatisering (processen)', v: 'automatisering', k: 'automatisering proces workflow bouwstenen sjabloon power automate', h: '' },
  { l: 'Servicestatus Microsoft', v: 'health', k: 'storing servicestatus health microsoft down incident', h: '' },
  { l: 'Berichtencentrum Microsoft', v: 'health', t: 'berichten', k: 'berichtencentrum message center wijzigingen aankondigingen', h: '' },
  // ---------- Startscherm (geen klant nodig)
  { l: 'Nieuw ticket aanmaken', v: 'start:servicedesk', t: 'nieuw', k: 'ticket aanmaken nieuw autotask melding', h: 'Servicedesk' },
  { l: 'Mijn tickets', v: 'start:servicedesk', t: 'mijn', k: 'mijn tickets open tickets afronden afsluiten tijd boeken notitie', h: 'Servicedesk' },
  { l: 'Tickets afronden (Complete of Ready to Invoice)', v: 'start:servicedesk', t: 'mijn', k: 'afronden afsluiten complete ready to invoice facturatie meerdere tickets', h: 'Servicedesk > Mijn tickets' },
  { l: 'Tijd boeken op een ticket', v: 'start:servicedesk', t: 'mijn', k: 'tijd boeken uren registreren tijdregel', h: 'Servicedesk > Mijn tickets' },
  { l: 'Servicedeskqueue (L1) en triage', v: 'start:servicedesk', t: 'l1', k: 'l1 level 1 queue triage nieuwe tickets oppakken toewijzen servicedesk eerste lijn intake', h: 'Servicedesk' },
  { l: 'Escaleren naar L2', v: 'start:servicedesk', t: 'l1', k: 'escaleren escalatie l2 level 2 tweede lijn doorzetten specialist', h: 'Servicedesk > L1 > Escaleren' },
  { l: 'Escalaties (L2)', v: 'start:servicedesk', t: 'l2', k: 'l2 level 2 escalaties tweede lijn queue specialist', h: 'Servicedesk' },
  { l: 'Change approvals goedkeuren of afkeuren', v: 'start:servicedesk', t: 'changes', k: 'change changes approval goedkeuren afkeuren cab change request wijziging', h: 'Servicedesk' },
  { l: "Monitoring servicedesk (doelen en productiviteit)", v: 'start:servicedesk', t: 'monitor', k: 'kpi monitoring dashboard deadlines deadline op tijd te laat productiviteit medewerkers per klant tickets per klant bezetting declarabel l1 percentage escalatiepercentage doorlooptijd sla eerste reactie drukte prestaties rapportage', h: 'Servicedesk' },
  { l: 'Inrichting servicedesk (L1/L2, queues, tarieven)', v: 'start:instellingen', k: 'inrichting l1 l2 queue tarief instellingen niveaus doelen', h: 'Servicedesk > Instellingen' },
  { l: 'Console: PowerShell en CMD op een computer', v: 'start:servicedesk', k: 'powershell cmd console terminal shell opdrachtprompt command agent browser', h: 'Servicedesk > Apparaten > computer, of vanuit een ticket' },
  { l: 'Services op een computer (starten, stoppen, herstarten, opstarttype)', v: 'start:servicedesk', k: 'services service diensten herstarten restart stoppen starten opstarttype spooler agent browser', h: 'Servicedesk > Apparaten > computer > Services, of in de console' },
  { l: 'Windows-logboeken op een computer (Logboeken, Event Viewer)', v: 'start:servicedesk', k: 'logboeken logboek eventlog event viewer gebeurtenissen windows logs eventvwr systeem toepassing beveiliging fout waarschuwing event-id agent browser', h: 'Servicedesk > Apparaten > computer > Logboeken, of in de console' },
  { l: 'Register op een computer (lezen, bewerken, toevoegen, verwijderen)', v: 'start:servicedesk', k: 'register registry regedit sleutel waarde hklm hkcu dword agent browser', h: 'Servicedesk > Apparaten > computer > Register, of in de console' },
  { l: 'Datto-agent installeren voor een klant (Windows, macOS, Linux)', v: 'start:servicedesk', k: 'agent installeren downloaden add device datto rmm nieuwe computer koppelen installatie link opdracht mac linux', h: 'Servicedesk > Apparaten > Agent installeren, of Bedrijven > bedrijf > Datto RMM' },
  { l: 'Verkenner: bestanden op een computer (uploaden en downloaden)',v: 'start:servicedesk', k: 'bestanden verkenner explorer upload download map kopieren file manager agent browser', h: 'Servicedesk > Apparaten > computer, of vanuit een ticket' },
  { l: 'NIS2-project (template)', v: 'start:projecten', k: 'nis2 nis 2 zorgplicht cyberbeveiligingswet cbw compliance securitypakket mdr soc pentest grc template', h: 'Begeleid NIS2-project: fasen, taken, informatie verzamelen, meting en IT Glue-documentatie' },
  { l: 'NEN 7510 / HKZ readiness-project (template)', v: 'start:projecten', k: 'nen7510 nen 7510 hkz zorg audit auditor gap-analyse compliance readiness template', h: 'Begeleid NEN 7510-project met gap-analyse, meting en auditor-map in IT Glue' },
  { l: 'Informatie verzamelen in een project', v: 'start:projecten', k: 'inventarisatie vragenlijst intake gegevens verzamelen checklist projectinformatie meting nulmeting eindmeting', h: 'Lijsten per project, gedeeld met collega\'s, komen in de documentatie' },
  { l: 'Klant informeren over een project', v: 'start:projecten', k: 'klant informeren voortgang update mail e-mail projectrapport faserapport fase afgerond pdf rapportage oplevering planning communicatie', h: 'Vanuit het project: e-mail uit je eigen mailbox met het voortgangs- of faserapport als PDF' },
  { l: 'Informatie vastleggen bij een projecttaak', v: 'start:projecten', k: 'taakinformatie vastleggen notitie taak it glue documentatie projectdocumentatie', h: 'Bij elke taak van elk project; gaat altijd mee naar IT Glue' },
  { l: 'Projecten en projecttaken', v: 'start:projecten', k: 'project projecten projecttaak taken fase planning voortgang projecttijd projectleider klantproject', h: 'Taken oppakken, status, tijd boeken' },
  { l: 'Apparaten zoeken (Datto RMM)', v: 'start:servicedesk', t: 'apparaten', k: 'apparaat apparaten computer pc laptop rmm datto ingelogd gebruiker meekijken remote web remote overnemen', h: 'Op naam of ingelogde gebruiker, meekijken' },
  { l: 'Service call inplannen', v: 'start:servicedesk', t: 'mijn', k: 'service call afspraak agenda inplannen gepland planned outlook bezoek', h: 'Vanuit een ticket: knop Service call' },
  { l: 'Documentatie (IT Glue)', v: 'start:documentatie', k: 'documentatie itglue it glue kennis werkinstructie projectdocumentatie functioneel technisch ontwerp handleiding', h: 'Per klant zoeken, lezen, bewerken' },
  { l: 'Netwerkdocumentatie of opleverdocument vastleggen', v: 'start:documentatie', k: 'netwerkdocumentatie opleverdocument oplevering configuratie documenteren nieuw document itglue klant', h: 'Documentatie > Nieuw document' },
  { l: 'Bedrijven in bulk: inactief maken, type wijzigen, opruimen', v: 'start:bedrijven', k: 'bedrijven bulk inactief inactiveren geen klant meer opruimen type former customer prospect nieuw bedrijf aanmaken datto site csv', h: 'Bedrijven > aanvinken' },
  { l: 'Onboardinglink nieuwe klant (GDAP)', v: 'start:technisch', k: 'onboarding gdap link nieuwe klant tijdelijk proefmeting toegang relatie partner adminagents', h: 'Microsoft 365 beheer (klantenoverzicht) > Onboardinglink' },
  { l: 'Afvinklijst nieuwe medewerker / uit dienst', v: 'start:servicedesk', t: 'mijn', k: 'afvinklijst checklist onboarding offboarding nieuwe medewerker uit dienst', h: 'Bij het ticket: knop Afvinklijst' },
  { l: 'Voorraad en producten', v: 'start:voorraad', k: 'voorraad inventaris inventory producten product hardware laptop merk inkoopprijs verkoopprijs marge stock', h: 'Merk, product, inkoop/verkoop, aantal op voorraad' },
  { l: 'Bestellijst (te bestellen)', v: 'start:voorraad', k: 'bestellen bestellijst besteld bestelling binnen ontvangen post niet op voorraad inkoop', h: 'Wat besteld moet worden, besteld zetten, binnen melden' },
  { l: 'Offerte aanvragen bij sales', v: 'start:servicedesk', t: 'offertes', k: 'offerte aanvragen offertetraject sales prijs klant wil afnemen wifi hardware telefoon yealink access point licentie telefonie abonnement arbeid', h: 'Vanuit een ticket (Klant wil iets afnemen) of projecttaak; stand onder Servicedesk > Offertes' },
  { l: 'Offerteaanvragen (overzicht, wie is aan zet)', v: 'start:servicedesk', t: 'offertes', k: 'offertes offerteaanvragen overzicht status goedkeuren akkoord klant sales directie', h: 'Servicedesk > Offertes' },
  { l: 'Offerteaanvragen behandelen (sales)', v: 'start:sales', t: 'offertes', k: 'offerte maken offerteaanvraag oppakken goedkeuring indienen versturen akkoord klant', h: 'Sales > Offerteaanvragen' },
  { l: 'Vaste prijs-ticket (sales)', v: 'start:sales', k: 'vaste prijs fixed price contract nieuwe computer installatie ticket product sales', h: 'Product + vaste prijs installatie, contract en ticket in één keer' },
  { l: 'Full Service-contract / vaste prijs project', v: 'start:sales', k: 'full service recurring contract contractklant vaste prijs migratie project after hours emergency', h: 'Bij een saleskans: contracten van de klant' },
  { l: 'Offerte maken (pakket, licenties, bedragen, akkoord klant)', v: 'start:sales', k: 'offerte offreren prijsopgave voorstel aanbieding quote pakket licenties tekenen akkoord salestraject salesproces', h: 'Sales > Offerte maken of bij een kans: eerste stap, daarna akkoord en contractdocumenten' },
  { l: 'Contractdocumenten: NDA, verwerkersovereenkomst en SLA', v: 'start:sales', t: 'docs', k: 'contractdocumenten nda geheimhouding verwerkersovereenkomst avg verwerker sla service level agreement contract nieuwe klant tekenen pdf word', h: 'Sales > Contractdocumenten of bij een kans: op naam van de klant als PDF en Word' },
  { l: 'Contractdocumenten ter ondertekening via Signify', v: 'start:sales', t: 'docs', k: 'signify ondertekenen digitaal tekenen handtekening envelop contractmanagement nda verwerkersovereenkomst sla', h: 'Contractdocumenten > Ter ondertekening via Signify; stand in het bedrijfsvenster > Contracten' },
  { l: 'Signify koppelen (instellingen)', v: 'start:instellingen', k: 'signify koppeling api client secret ondertekenen herinneringen', h: 'Instellingen > Signify (ondertekenen)' },
  { l: 'Contractcontrole: contract, gebruik en Kaseya-kosten', v: 'start:management', k: 'contractcontrole kaseya factuur inkoop marge pakket gebruikers apparaten rmm edr pax8 nog niet gefactureerd verschil', h: 'Management > Contractcontrole' },
  { l: 'Contractdocumenten terugvinden (overzicht, versies, status ondertekening)', v: 'start:sales', t: 'docs', k: 'contractdocumenten overzicht terugvinden versies weghalen opnieuw maken getekend go status ondertekening historie signify ingetrokken geweigerd nda sla verwerkersovereenkomst e-mail versturen', h: 'Sales > Contractdocumenten' },
  { l: 'Saleskansen (sales)', v: 'start:sales', t: 'kansen', k: 'sales kans kansen opportunity pipeline offerte verkoop definitief gewonnen project maken template', h: 'Invoeren, definitief maken, project van maken' },
  { l: 'Timesheet (tijd boeken in je agenda)', v: 'start:servicedesk', t: 'timesheet', k: 'timesheet urenstaat uren tijd boeken agenda schema week dag blokken projecttijd algemene tijd overleg interne tijd', h: 'Tickets en taken naar je dag slepen' },
  { l: 'Facturatie (uren buiten contract)', v: 'start:facturatie', k: 'facturatie billing factuur facturen uurtje factuurtje exact goedkeuren nacalculatie', h: 'Goedkeuren, PDF, verwerkt in Exact' },
  { l: 'Maandwijzigingen (licenties, telefonie, pakketten naar Exact)', v: 'start:facturatie', k: 'maandwijzigingen wijzigingen maand ready to invoice exact abonnement pakket licentie telefonie erbij eraf contractwijziging afvinken verwerkt', h: 'Facturatie > Maandwijzigingen (Exact); ook Servicedesk > Licenties' },
  { l: 'Licentie- of telefoniewijziging bij afronden', v: 'start:servicedesk', t: 'mijn', k: 'afronden ready to invoice licentie telefonie gewijzigd erbij eraf wijziging vastleggen timesheet', h: "Kies 'Afgerond + licentie/telefonie gewijzigd' en vul in welke" },
  { l: 'Back-upcontrole', v: 'start:backup', k: 'backup back-up controle afvinken datto unitrends saas protection', h: '' },
  { l: 'Kaseya SIEM en SaaS Alerts (meldingen, SOC, onderdrukken)', v: 'start:siem', k: 'siem kaseya siem saas alerts saasalerts soc rocketcyber melding alert onderdrukken suppress suppression ruis vakantie buitenland locatie fortify', h: '' },
  { l: 'Fortify en Secure Score (Kaseya SIEM / SaaS Alerts)', v: 'start:siem', k: 'fortify secure score beveiligingsscore template snapshot apply dismiss', h: 'Bewaking > Kaseya SIEM > Fortify en Secure Score, of Microsoft 365 beheer > Secure Score' },
  { l: 'Dark Web ID (gelekte e-mailadressen en wachtwoorden)', v: 'start:darkweb', k: 'dark web darkweb id lek datalek gelekt wachtwoord breach compromise id agent', h: '' },
  { l: 'BullPhish ID (security awareness training en phishingtests)', v: 'start:bullphish', k: 'bullphish phishing simulatie training awareness cursus security awareness rapport klant', h: '' },
  { l: 'Datto EDR (meldingen, isoleren, apparaten per klant)', v: 'start:edr', k: 'edr datto edr endpoint detection alert melding isoleren isolatie ransomware virus dreiging infocyte', h: '' },
  { l: 'E-mailbeveiliging (DMARC)', v: 'start:dmarc', k: 'dmarc spf dkim e-mailbeveiliging easydmarc rapport', h: '' },
  { l: 'INKY: spam en phishing (inkomende mail)', v: 'start:dmarc', k: 'inky spamfilter spam phishing inkomend gemeld reported mail observaties quarantaine blokkeren allow block rapport', h: 'E-mailbeveiliging > INKY (inkomend)' },
  { l: 'Gemelde e-mails afhandelen (INKY)', v: 'start:dmarc', k: 'inky gemeld reported phishing melding afhandelen veilig spam', h: 'E-mailbeveiliging > INKY > Gemelde e-mails' },
  { l: 'Management en kwartaalrapportage', v: 'start:management', k: 'management directie rapportage kwartaal klantrapport pdf grafieken', h: '' },
  { l: 'Mijn dag (alles wat ik moet opvolgen)', v: 'start:dashboard', k: 'dashboard mijn dag startpagina opvolgen overzicht mijn werk vandaag te laat verlopen', h: 'Tickets, to-do, service calls, projecttaken, licenties, bestellingen' },
  { l: "To-do's en terugbelverzoeken", v: 'start:servicedesk', t: 'todo', k: 'todo to-do terugbellen terugbelverzoek bellen vraag collega', h: 'Servicedesk > To-do' },
  { l: 'Licentieaanvragen (Pax8)', v: 'start:servicedesk', t: 'licenties', k: 'licentie aanvragen pax8 bestellen oppakken afronden contract plussen minnen', h: 'Servicedesk > Licenties' },
  { l: 'Telefonie aanvragen (IPOne)', v: 'start:servicedesk', t: 'licenties', k: 'telefonie telefoon vast mobiel simkaart abonnement ipone toestel nummer aanvragen bestellen opzeggen', h: 'Vanuit een ticket: knop Telefonie; afronden in Servicedesk > Licenties' },
  { l: 'Wijzigingen per maand (Ready to Invoice)', v: 'start:servicedesk', t: 'licenties', k: 'ready to invoice wijzigingen maand licenties telefonie bak nalopen complete', h: 'Servicedesk > Licenties > Wijzigingen per maand' },
  { l: 'Tijd goedkeuren (timesheets)', v: 'start:servicedesk', t: 'tijd', k: 'tijd goedkeuren timesheet week indienen afkeuren approve post goedkeuring uren', h: 'Servicedesk > Tijd goedkeuren' },
  { l: 'Week indienen (timesheet)', v: 'start:servicedesk', t: 'timesheet', k: 'week indienen timesheet goedkeuring uren klaar', h: 'Servicedesk > Timesheet' },
  { l: 'Licenties vergelijken: Pax8, Microsoft en Autotask', v: 'start:management', k: 'licenties vergelijken pax8 microsoft autotask verschil corrigeren gelijkzetten contract aantallen', h: 'Management > Licenties (directie)' },
  { l: 'Abonnementen: Intune-beheer en Secudoc (prijzen, huidige klanten en aantallen)', v: 'start:instellingen', k: 'abonnement abonnementen intune telefoonbeheer tabletbeheer telefoon tablet mdm secudoc beveiligd mailen aantallen beginstand', h: 'Instellingen > Abonnementen' },
  { l: 'Telefonieproducten en prijzen (IPOne)', v: 'start:instellingen', k: 'ipone telefonie producten prijzen factuur inlezen csv inkoop verkoop', h: 'Instellingen > Telefonie (IPOne)' },
  { l: 'Bedrijven, contactpersonen en contracten', v: 'start:bedrijven', k: 'bedrijf bedrijven klant klanten contactpersoon contact contract contracten opruimen autotask company', h: 'Bedrijfsvenster met alles van de klant' },
  { l: 'Contract aanmaken (Full Service of uurtje factuurtje)', v: 'start:bedrijven', k: 'contract aanmaken full service service bundle pakket time materials t&m uurtje factuurtje losse diensten', h: 'Open het bedrijf > Contracten > Nieuw contract' },
  { l: 'Bedrijf verwijderen / opruimen', v: 'start:bedrijven', k: 'bedrijf verwijderen opruimen inactief datto site', h: 'Open het bedrijf > Gegevens' },
  { l: 'Computer hernoemen (Datto RMM)', v: 'start:servicedesk', t: 'apparaten', k: 'hernoemen rename computernaam apparaat naam wijzigen datto bulk', h: 'Apparaten aanvinken > Hernoemen' },
  { l: 'Wachtwoord lokaal account justdata resetten (Datto RMM)', v: 'start:servicedesk', t: 'apparaten', k: 'justdata wachtwoord reset lokaal beheeraccount admin administrator verlopen account aanmaken datto', h: 'Apparaten > apparaat > Wachtwoord justdata resetten' },
  { l: 'Datto-component uitvoeren (bijv. installatie)', v: 'start:servicedesk', t: 'apparaten', k: 'component job script uitvoeren installeren software office printer coligo quickjob datto', h: 'Apparaten aanvinken > Datto-component uitvoeren' },
  { l: 'Apparaat naar andere klant / uit RMM halen', v: 'start:servicedesk', t: 'apparaten', k: 'verplaatsen site andere klant verwijderen uit rmm opruimen datto', h: 'Apparaten aanvinken' },
  { l: 'E-mail en agenda inrichten (Mail.Send)', v: 'start:instellingen', k: 'mail e-mail agenda inrichten mail.send calendars opzetten_app toestemming', h: 'Instellingen > E-mail > Nu inrichten' },
  { l: 'Klantdashboard (organisatie met onderdelen, blokuren)', v: 'start:servicedesk', t: 'klant', k: 'klantdashboard dashboard scholen koepel organisatie blokuren uren ingekocht gebruikt beschikbaar langlopend sla', h: 'Servicedesk > Klantdashboard' },
  { l: 'Mark (AI companion) openen of weer aanzetten', v: 'mark', k: 'mark ai companion assistent hulp helpen vraag chat claude aanzetten uitzetten collega', h: 'Je AI-collega rechtsonder: vraag wat je wilt doen' },
  { l: 'Klantenoverzicht', v: 'start:technisch', k: 'klanten overzicht gdap toegang regelen klant kiezen', h: '' },
];


// Voor het AI-advies bij een ticket: welke functies de app heeft (nummer | wat | waar), zodat de AI kan zeggen waar je het in de app doet.
const START_NAAM = { servicedesk: 'Servicedesk', instellingen: 'Instellingen', management: 'Management', voorraad: 'Voorraad', sales: 'Sales', facturatie: 'Facturatie',
  backup: 'Back-up', dmarc: 'E-mailbeveiliging', documentatie: 'Documentatie', bedrijven: 'Bedrijven', projecten: 'Projecten', edr: 'Datto EDR', siem: 'Kaseya SIEM', darkweb: 'Dark Web ID', bullphish: 'BullPhish ID' };
export const functiesVoorAi = () => FUNCTIES.map((f, nr) => ({ nr, l: f.l, w: f.v === 'mark' ? 'Rechtsonder' : f.v.startsWith('start:') ? (START_NAAM[f.v.slice(6)] || f.v.slice(6)) : 'Microsoft 365 van de klant' }));

// Een functie openen vanuit een ticket: Microsoft 365-functies bij de klant van het ticket, andere op het startscherm (met tabblad)
export function openFunctie(nr, t, zetTab, naarM365) {
  const f = FUNCTIES[nr];
  if (!f) return false;
  if (f.v === 'mark') { window.dispatchEvent(new CustomEvent('jd-mark', { detail: { on: true } })); return true; }
  if (f.v.startsWith('start:')) {
    const s = f.v.slice(6);
    if (f.t) zetTab(s, f.t);
    window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: s, sd: s === 'servicedesk' ? f.t : undefined } }));
    return true;
  }
  if (f.t) zetTab(f.v, f.t);
  if (f.d) zetTab(f.v === 'apparaten' ? 'dev-detail' : 'users-detail', f.d);
  // functie bij één gebruiker (wachtwoord, MFA, licentie ...): meteen de contactpersoon van het ticket opzoeken (exacte treffer opent direct)
  const mail = t?.contact?.email || '';
  naarM365({ companyId: t?.companyId ?? null, company: t?.company || '', email: mail, view: f.v, ...(f.v === 'users' && f.d && mail ? { zoek: { soort: 'user', q: mail } } : {}) });
  return true;
}
