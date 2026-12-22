"""Standaard-projecttemplates voor compliance (v2.111): NIS2-securitypakket en NEN 7510 / HKZ readiness.

Opbouw volgt de offerte (NIS2) en het projectvoorstel (NEN 7510, 32 uur fixed price). Per taak: uren, uitleg, en waar je hem in de
app afhandelt (app), welke gegevens je verzamelt (info) en of er een meting bij hoort (meting); zie h_projectwerk.
Elke fase: (titel, vanaf dag, tot dag, [(taak, uren, uitleg, app, info, meting)]). Geen klantnamen (openbare bouwrepo).
"""
from __future__ import annotations

NEN7510 = [
    ('1. Inventarisatie en gap-analyse', 0, 5, [
        ('Kick-off en intake met de klant', 0.5, 'Contactpersoon, beslisser, planning en communicatie naar de medewerkers afspreken.', ['bedrijf'], ['intake'], []),
        ('Auditbevindingen en bestaande voorbereiding doornemen', 0.5, 'Elke bevinding uit het auditrapport overnemen met normverwijzing en de actie in dit project.', [], ['nen-audit'], []),
        ('Persoons- en patiëntgegevens inventariseren', 0.25, 'Systemen met patiënt- en persoonsgegevens, waar ze staan en wie erbij kan.', [], ['nen-gegevens'], []),
        ('Beleidsstukken en procedures controleren', 0.25, 'Risicoanalyse, informatiebeveiligingsbeleid, acceptabel gebruik, incident-, autorisatie- en in/uit-dienstprocedure.',
         [], ['nen-beleid', 'procedures'], []),
        ('NEN 7510-nulmeting in de tenant vastleggen', 0.25, 'Technische meting in Microsoft 365 als startpunt en bewijs. Vult ook de e-maildomeinen aan.', ['nen7510'], [], ['nen']),
        ('Microsoft 365 globaal inventariseren', 0.25, 'Gebruikers, gasten, (gedeelde) postvakken, Teams/SharePoint, mobiele en beheerde apparaten, externe koppelingen.',
         ['users', 'groepen'], ['m365'], []),
    ]),
    ('2. Identiteit en toegang', 5, 10, [
        ('MFA verplicht voor gebruikers en beheerders', 1, 'Afdwingen via voorwaardelijke toegang; medewerkers begeleiden bij het registreren.', ['mfa', 'auth'], [], []),
        ('Voorwaardelijke toegang: baseline toepassen', 1, 'Eerst alleen rapporteren, na controle aan. Beheerders van Justdata (GDAP) uitgesloten.', ['ca'], [], []),
        ('Verouderde aanmeldmethoden (legacy) blokkeren', 0.25, 'Beleid "oude authenticatie blokkeren"; controleren dat niets meer via oude protocollen aanmeldt.', ['ca'], [], []),
        ('Beheerdersrollen beperken en aparte beheeraccounts', 0.5, 'Zo min mogelijk Global Administrators; beheer met een apart account.', ['users'], ['beheerders'], []),
        ('Noodaccount controleren en vastleggen in IT Glue', 0.25, 'Break-glass-account met sterk wachtwoord, uitgesloten van voorwaardelijke toegang, wachtwoord in IT Glue.',
         ['users', 'documentatie'], ['beheerders'], []),
    ]),
    ('3. Endpointbeveiliging', 8, 14, [
        ('Datto EDR uitrollen of controleren op alle werkplekken', 1, 'Alle beheerde werkplekken actief in Datto EDR; aantallen vergelijken met Datto RMM.', ['edr', 'rmm'], ['endpoints'], []),
        ('Kaseya 365 User-inrichting controleren', 0.5, 'Beheeragent, monitoring en patchbeleid per werkplek.', ['rmm'], [], []),
        ('BitLocker, firewall, antivirus en Windows Update controleren', 1, 'Versleuteling met sleutels in Entra, firewall aan, updates bijgewerkt.', ['bitlocker', 'rmm'], ['endpoints'], []),
        ('Lokale beheerdersrechten controleren', 0.25, 'Gebruikers zonder lokale beheerdersrechten (LAPS of Intune-accountbescherming).', ['rmm'], ['endpoints'], []),
        ('Endpointstatus vastleggen voor het auditdossier', 0.25, 'Afwijkende werkplekken met actie vastleggen.', [], ['endpoints'], []),
    ]),
    ('4. E-mailbeveiliging', 10, 16, [
        ('SPF, DKIM en DMARC valideren', 0.75, 'Per domein, ook domeinen die niet mailen.', ['domeinen', 'dmarc'], ['mail'], []),
        ('EasyDMARC configureren of controleren', 0.5, 'Domeinen in EasyDMARC, rapporten komen binnen, beleid stapsgewijs naar quarantine/reject.', ['dmarc'], ['mail'], []),
        ('INKY configureren of controleren', 0.5, 'Mailstroom via INKY, allow/block-lijst, uitleg melden van verdachte mail.', ['inky'], ['mail'], []),
        ('SaaS Alerts activeren of controleren', 0.5, 'Meldingen naar de servicedesk; landen en gebruikers ingesteld.', ['siem'], ['mail'], []),
        ('Anti-spoofing en markering externe afzenders beoordelen', 0.5, 'Anti-phishingbeleid en "extern"-markering in Exchange.', ['bedreiging', 'exchange'], [], []),
        ('Mail-auditing en message trace vastleggen', 0.25, 'Wat er te herleiden is bij een incident en hoe lang.', ['exchange'], ['logging'], []),
    ]),
    ('5. Gegevensbescherming', 14, 19, [
        ('Extern delen in SharePoint en OneDrive beoordelen', 1, 'Instellingen voor extern delen en standaard deellink.', ['sharepoint'], ['data'], []),
        ('Anonieme links uitschakelen of beperken', 0.5, 'Waar passend: geen "iedereen met de link".', ['sharepoint'], ['data'], []),
        ('Gastgebruikers controleren en opschonen', 0.75, 'Oude gasten verwijderen; gasttoegang beperken.', ['users', 'opruim'], ['data'], []),
        ('Versiebeheer, verwijderbeleid en retentie beoordelen', 1, 'Op hoofdlijnen; bewaartermijnen afstemmen met de klant.', ['archief'], ['data'], []),
        ("Risico's rond open deelkoppelingen vastleggen", 0.75, 'Gevonden open koppelingen met besluit.', ['spmappen'], ['data'], []),
    ]),
    ('6. Compliance en logging', 16, 22, [
        ('Unified Audit Log controleren en aanzetten', 1, 'Auditlog aan en de bewaartermijn bekend.', ['nen7510'], ['logging'], []),
        ('Aanmeldlogging, beheerdersactiviteiten en mailactiviteiten controleren', 1.5, 'Postvak-auditing aan; beschikbare logs per soort.', ['nen7510', 'exchange'], ['logging'], []),
        ('Dataclassificatie adviseren (Openbaar, Intern, Vertrouwelijk, Medisch)', 1.5, 'Basisadvies: wat valt waaronder en waar staat het. Leg het vast in het labelplan en stuur het naar de klant.', ['labels'], ['nen-gegevens'], []),
        ('Gevoeligheidslabels in Microsoft 365 zetten (na akkoord van de klant)', 1, 'Labels en labelbeleid volgens het goedgekeurde labelplan, met één klik vanuit het labelplan; daarna de instructie naar de medewerkers.', ['labels', 'mlabels'], [], []),
        ('Logs en rapportages voor incidentonderzoek vastleggen', 1, 'Welke logs en rapportages beschikbaar zijn voor incidentonderzoek en auditvragen.', [], ['logging'], []),
        ('Tweede NEN 7510-meting na de inrichting', 1, 'Meting opnieuw vastleggen als bewijs van de verbetering.', ['nen7510'], [], ['nen']),
    ]),
    ('7. Monitoring en securitybewaking', 20, 24, [
        ('Monitoring op aanmeldingen, mail en bestanden beschrijven', 0.5, 'SaaS Alerts, SOC en wie de meldingen opvolgt.', ['siem'], ['logging'], []),
        ('Incidentmeldprocedure vastleggen', 0.5, 'Inclusief datalekken en melden bij de Autoriteit Persoonsgegevens.', [], ['procedures'], []),
        ('Escalatieprocedure vastleggen', 0.5, 'Wie belt wie, ook buiten kantoortijd.', [], ['procedures'], []),
        ('Maandelijkse security review als beheerdienst afspreken', 0.5, 'Terugkerende afspraak met de klant.', ['bedrijf'], ['logging'], []),
    ]),
    ('8. Documentatie en auditdossier', 20, 27, [
        ('Technisch tenantoverzicht opstellen', 1.5, 'Wordt opgebouwd uit de verzamelde gegevens en metingen (IT Glue).', ['itglue'], [], []),
        ('MFA- en voorwaardelijke-toegangsoverzicht opnemen', 0.5, 'Huidige beleidsregels en uitzonderingen.', ['mfa', 'ca'], [], []),
        ('Exchange, SharePoint, OneDrive en endpoints documenteren', 1.5, 'Inrichting en instellingen; afwijkingen met reden.', ['itglue'], [], []),
        ('Procedures opstellen of actualiseren', 2, 'Acceptabel gebruik, autorisatie, in en uit dienst, incidentprocedure, rollen en verantwoordelijkheden.',
         ['itglue'], ['procedures'], []),
        ('Auditor-map samenstellen', 1.5, 'Per onderwerp het bewijs en waar het staat (IT Glue: Auditor-map).', ['itglue', 'documentatie'], [], []),
    ]),
    ('9. Projectmanagement en oplevering', 24, 30, [
        ('Afstemming over uitgangspunten en ontbrekende informatie', 0.5, 'Open punten uit de lijsten nalopen met de klant.', [], ['intake'], []),
        ('Eindcontrole op configuraties en documentatie', 0.5, 'Laatste meting en controle van het dossier.', ['nen7510'], [], ['nen']),
        ('Oplevering projectdossier en oplevergesprek', 0.5, 'Dossier doornemen en akkoord vastleggen.', ['itglue'], ['oplevering'], []),
        ('Aanbevelingen en het nieuwe maandabonnement vastleggen', 0.5, 'Vervolgmaatregelen buiten scope; beheerde security- en compliancewerkplek op het contract.',
         ['bedrijf', 'pax8'], ['oplevering'], []),
    ]),
]

NIS2 = [
    ('1. Voorbereiding en kick-off', 0, 5, [
        ('Overdracht van sales: offerte, diensten en aantallen', 0.5, 'Gebruikers, verzendende domeinen, diensten per gebruiker en per organisatie, startdatum.', ['bedrijf'], ['intake'], []),
        ('Contract en diensten in Autotask controleren', 0.5, 'Maandelijkse diensten per gebruiker en per organisatie, eenmalige implementatie.', ['bedrijf'], [], []),
        ('Kick-off en gefaseerde planning met de klant', 1, 'Planning zo dat de dagelijkse werkzaamheden niet verstoord worden; NIS2-positie van de klant.', [], ['intake', 'nis2-intake'], []),
        ('Medewerkers informeren over de veranderingen', 0.5, 'MFA, wachtwoordmanager, awareness-training en wat er van hen verwacht wordt.', [], ['intake'], []),
    ]),
    ('2. Nulmeting en inventarisatie', 3, 10, [
        ('NIS2-nulmeting in de tenant vastleggen', 0.5, 'Technische meting in Microsoft 365 per NIS2-maatregel; vult ook de e-maildomeinen aan.', ['securescore'], [], ['nis2']),
        ('Microsoft 365-tenant en licenties inventariseren', 0.75, 'Licenties nu en na de upgrade, gebruikers, apparaten, koppelingen.', ['lic', 'users'], ['m365'], []),
        ('Beheerdersaccounts en noodaccount inventariseren', 0.5, 'Wie heeft beheerrechten, MFA, aparte accounts, noodaccount in IT Glue.', ['users'], ['beheerders'], []),
        ('E-maildomeinen inventariseren', 0.5, 'Alle domeinen en welke mail versturen; diensten die namens de klant mailen.', ['domeinen'], ['mail'], []),
        ('Ketenpartners en leveranciers inventariseren', 0.75, 'Partijen, diensten, afspraken en beveiligingseisen (art. 21 d).', [], ['keten'], []),
        ('NIS2-zorgplicht per beveiligingsmaatregel beoordelen (art. 21)', 1, 'Stand per beveiligingsmaatregel a t/m j en de meldplicht (zorgplicht = de NIS2-term, niet de zorgsector).', [], ['nis2-zorgplicht'], []),
    ]),
    ('3. Microsoft 365 Business Premium en security-inrichting', 7, 21, [
        ('Licenties upgraden naar Business Premium', 0.5, 'Bestellen via Pax8; oude licenties opzeggen.', ['pax8', 'lic'], ['m365'], []),
        ('MFA-hardening voor alle gebruikers en beheerders', 1, 'Sterke methoden (Authenticator, passkeys), beheerders phishingbestendig.', ['mfa', 'auth'], [], []),
        ('Voorwaardelijke toegang inrichten', 1.5, 'Eerst alleen rapporteren, daarna aan. Beheerders van Justdata (GDAP) uitgesloten.', ['ca'], [], []),
        ('Intune: inschrijving, nalevingsbeleid en configuratieprofielen', 3, 'Automatische inschrijving, Windows Hello, compliance en baseline-profielen.', ['iinschrijving', 'iprofielen'], [], []),
        ('Defender for Business en bedreigingsbeleid', 1.5, 'Anti-phishing, anti-malware, veilige bijlagen en koppelingen.', ['bedreiging', 'securescore'], [], []),
        ('BitLocker en updates op alle apparaten', 1, 'Versleuteling met sleutels in Entra, updates bijgewerkt.', ['bitlocker'], ['endpoints'], []),
        ('Extern delen en gasttoegang beperken', 0.5, 'Geen anonieme links; gasten opgeschoond.', ['sharepoint'], [], []),
    ]),
    ('4. E-mailauthenticatie', 10, 42, [
        ('EasyDMARC: domeinen toevoegen en monitoring aanzetten', 1, 'Alle verzendende domeinen (en extra domeinen) in EasyDMARC.', ['dmarc'], ['mail'], []),
        ('SPF en DKIM per domein corrigeren', 1, 'Records controleren en DKIM aanzetten in Exchange.', ['domeinen', 'dmarc'], ['mail'], []),
        ('Afzenders namens de klant regelen', 0.5, 'Nieuwsbrief, facturatie e.d. via SPF/DKIM laten slagen.', ['dmarc'], ['mail'], []),
        ('DMARC stapsgewijs naar quarantine en reject', 0.5, 'Na enkele weken monitoring; afwijzingen controleren.', ['dmarc'], [], []),
        ('Niet-mailende domeinen afschermen', 0.25, 'SPF "-all" en DMARC "p=reject" op domeinen die geen mail versturen.', ['domeinen'], ['mail'], []),
    ]),
    ('5. Detectie en respons (MDR en 24/7 SOC)', 10, 24, [
        ('MDR-agents uitrollen op alle werkplekken en servers', 1.5, 'Aantallen vergelijken met Datto RMM.', ['rmm', 'edr'], ['mdr'], []),
        ('SOC koppelen: organisatie en Microsoft 365', 1, 'Logbronnen en meldroute naar de servicedesk.', ['siem'], ['mdr'], []),
        ('Escalatie, isolatie en contactpersonen buiten kantoortijd afspreken', 0.5, 'Wanneer het SOC mag isoleren en wie gebeld wordt.', [], ['mdr', 'procedures'], []),
        ('Tuning en testmelding', 0.5, 'Testmelding laten afgaan en de opvolging controleren.', ['siem'], ['mdr'], []),
    ]),
    ('6. Tenant alignment (baseline)', 14, 24, [
        ('Baseline voor de tenant opstellen', 1, 'Vastleggen welke instellingen de standaard zijn.', ['securescore'], ['baseline'], []),
        ('Afwijkingen herstellen of met de klant besluiten', 1.5, 'Elke afwijking: herstellen of bewust accepteren met reden.', ['securescore', 'ca'], ['baseline'], []),
        ('Bewaking en meldingen bij nieuwe afwijkingen inrichten', 0.5, 'Wijzigt iemand een instelling, dan komt er een melding.', [], ['baseline'], []),
    ]),
    ('7. Kwetsbaarheden (penetratietest)', 21, 42, [
        ('Scope en planning interne penetratietest afstemmen', 0.5, 'Netwerken en segmenten, uitgesloten systemen, datum (binnen 6 weken na opdracht).', [], ['pentest'], []),
        ('Initiële penetratietest uitvoeren', 2, 'Intern netwerk; rapport met bevindingen en herstelplan.', [], ['pentest'], []),
        ('Rapport bespreken en bevindingen als tickets opvolgen', 1, 'Elke bevinding een ticket met eigenaar.', [], ['pentest'], []),
        ('Retests inplannen (elke 6 maanden)', 0.25, 'Terugkerende afspraak; effectiviteit van maatregelen aantonen.', ['bedrijf'], ['pentest'], []),
    ]),
    ('8. Wachtwoordmanager', 21, 35, [
        ('Wachtwoordmanager uitrollen: app en browserextensie', 1.5, 'Alle medewerkers een persoonlijke kluis.', ['documentatie'], ['wachtwoorden'], []),
        ('Gedeelde kluizen inrichten en wachtwoorden migreren', 1, 'Uit browsers en oude managers overzetten.', [], ['wachtwoorden'], []),
        ('MFA op de wachtwoordmanager afdwingen', 0.25, 'Audit-trail van toegang tot gedeelde wachtwoorden.', [], ['wachtwoorden'], []),
    ]),
    ('9. Security awareness', 14, 35, [
        ('Awareness-platform inrichten en gebruikers laden', 0.75, 'Alle gebruikers, Nederlandstalig.', ['bullphish'], ['awareness'], []),
        ('Nulmeting phishingsimulatie', 0.5, 'Klikpercentage als startpunt.', ['bullphish'], ['awareness'], []),
        ('Trainingsplan opstellen en eerste campagne starten', 0.75, 'Onderwerpen en ritme; rapportage naar de klant.', ['bullphish'], ['awareness'], []),
    ]),
    ('10. Aantoonbaarheid (compliance-platform)', 28, 49, [
        ('Baseline-assessment uitvoeren', 1.5, 'NIS2-assessment; technisch bewijs automatisch verzamelen (patches, back-ups, MFA).', [], ['grc'], []),
        ('Policies en procedures genereren en laten accorderen', 1.5, 'Medewerkers lezen en accorderen via het medewerkersportaal.', [], ['grc', 'procedures'], []),
        ('Verbeterplan (PoA&M) opstellen', 1, 'Open punten met eigenaar en deadline.', [], ['grc'], []),
        ('Trainingsresultaten koppelen aan het dossier', 0.25, 'Awareness-resultaten als bewijs.', ['bullphish'], ['grc', 'awareness'], []),
        ('Meldprocedure vastleggen (24 uur, 72 uur, een maand)', 0.5, 'Wie meldt wat, wanneer en waar.', [], ['nis2-zorgplicht', 'procedures'], []),
    ]),
    ('11. Documentatie en oplevering', 45, 56, [
        ('Tweede NIS2-meting na de inrichting', 0.5, 'Meting opnieuw vastleggen als bewijs van de verbetering.', ['securescore'], [], ['nis2']),
        ('Projectdocumentatie en bewijsdossier in IT Glue', 2, 'NIS2-aansluiting, inrichting per dienst, bewijsdossier, ketenpartners en meldplicht.', ['itglue', 'documentatie'], [], []),
        ('Oplevergesprek met de klant', 1, 'Dossier doornemen en akkoord vastleggen.', [], ['oplevering'], []),
        ('Overdracht aan de servicedesk en terugkerende afspraken', 0.5, 'Retests, DMARC-monitoring, awareness, assessments en reviews ingepland.', ['bedrijf'], ['oplevering'], []),
    ]),
]

# v2.164 Tenanthardening: de app-stappen staan in Compliance > Tenanthardening (knop bovenaan het project via KIND_START).
HARDENING = [
    ('1. Intake en nulmeting', 0, 5, [
        ('Kick-off: onderwerpen afspreken met de klant', 0.5, 'Welke onderwerpen meegaan (identiteit, e-mail en archief, Teams, apparaten, beveiliging, Copilot) en wie beslist.',
         ['hardening', 'bedrijf'], ['intake'], []),
        ('Onderwerpen aanvinken en nulmeting vastleggen', 0.5, 'In Tenanthardening de afgesproken onderwerpen kiezen, meten en de nulmeting als PDF maken (komt bij het project).',
         ['hardening'], ['m365'], []),
        ('Beheerders en noodaccount controleren', 0.25, 'Aantal Global Administrators, aparte beheeraccounts, noodaccount in de kluis.', ['users', 'hardening'], ['beheerders'], []),
    ]),
    ('2. Ontwerp en akkoord', 3, 8, [
        ('Keuzes per onderwerp invullen', 1, 'Bewaartermijnen, archief, Teams-retentie, LAPS, firewall, Edge-favorieten, authenticatiemethoden, Copilot.', ['hardening'], [], []),
        ('Functioneel en technisch ontwerp maken', 0.5, 'Beide PDF\'s in Tenanthardening maken en het functioneel ontwerp met de klant doornemen.', ['hardening'], [], []),
        ('Akkoord van de klant op het ontwerp', 0.25, 'Ondertekend functioneel ontwerp terug; daarna pas inrichten.', [], [], []),
    ]),
    ('3. Inrichten', 7, 18, [
        ('Identiteit en toegang inrichten', 1, 'Authenticatiemethoden, tenantinstellingen; voorwaardelijke toegang start als alleen rapporteren.', ['hardening', 'ca', 'auth'], [], []),
        ('E-mail: archief, retentie en beveiliging', 1, 'Online archief, retentie naar archief en verwijderen, Defender-beleid.', ['hardening', 'archief'], [], []),
        ('Teams en delen', 0.5, 'Teams-retentie, eigenaren nalopen, extern delen en gasten.', ['hardening', 'groepen'], [], []),
        ('Apparaten: installatierechten, updates, BitLocker, firewall, Edge', 1.5, 'Geen lokale beheerders (LAPS), Company Portal, updatebeleid, BitLocker, firewall, Edge.',
         ['hardening', 'istandaard'], [], []),
        ('Beveiliging, audit en kwetsbaarheden', 1, 'Defender for Endpoint, auditlog, kwetsbaarheden in Defender en patchstatus in Datto RMM nalopen.', ['hardening'], [], []),
        ('Copilot-instellingen', 0.5, 'Delen, openbare groepen, labels en de handmatige Copilot-instellingen in het beheercentrum.', ['hardening'], [], []),
        ('Voorwaardelijke toegang aanzetten', 0.5, 'Na een week alleen rapporteren de aanmeldingen controleren en het beleid aanzetten.', ['hardening', 'ca'], [], []),
    ]),
    ('4. Oplevering', 17, 21, [
        ('Handmatige stappen afvinken en opnieuw meten', 0.5, 'Alle handmatige stappen afvinken met een notitie; daarna opnieuw meten.', ['hardening'], [], []),
        ('Opleverdocument en eindrapport maken', 0.5, 'Beide PDF\'s in Tenanthardening; het eindrapport vergelijkt met de nulmeting.', ['hardening'], ['oplevering'], []),
        ('Oplevering met de klant doornemen', 0.5, 'Opleverdocument laten aftekenen; open punten en vervolg afspreken.', [], ['oplevering'], []),
    ]),
]

TEMPLATES = {
    'nis2': ('NIS2-securitypakket', 'Implementatie van het NIS2-securitypakket: Business Premium, e-mailauthenticatie, MDR met 24/7 SOC, tenant alignment, '
             'penetratietest, wachtwoordmanager, awareness en aantoonbaarheid. Circa 6 tot 8 weken, gefaseerd.', NIS2),
    'nen7510': ('NEN 7510 / HKZ readiness', 'Readiness-traject NEN 7510 / HKZ voor Microsoft 365 en de beheerde werkplekken: gap-analyse, security baseline, '
                'procedures en auditor-map. Fixed price, circa 32 uur.', NEN7510),
    'hardening': ('Tenanthardening', 'Tenanthardening van Microsoft 365: nulmeting, functioneel en technisch ontwerp, automatisch inrichten van de afgesproken onderwerpen '
                  '(identiteit, e-mail en archief, Teams, apparaten, beveiliging, Copilot), opleverdocument en eindrapport. Circa 3 weken.', HARDENING),
}
