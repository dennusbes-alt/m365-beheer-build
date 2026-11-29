"""Begrijpelijke namen en uitleg voor licenties (SkuPartNumber -> (naam, uitleg))."""
import re

SKU_INFO = {
    'O365_BUSINESS_ESSENTIALS': ("Microsoft 365 Business Basic", "Mail, Teams, OneDrive en Office in de browser. Geen Office-programma's op de pc."),
    'O365_BUSINESS_PREMIUM': ("Microsoft 365 Business Standard", "Mail, Teams, OneDrive en Office-programma's (Word, Excel) op de pc."),
    'SPB': ("Microsoft 365 Business Premium", "Business Standard plus beveiliging en apparaatbeheer (Intune, Defender)."),
    'O365_BUSINESS': ("Microsoft 365 Apps for business", "Alleen de Office-programma's op de pc, geen mailbox."),
    'OFFICESUBSCRIPTION': ("Microsoft 365 Apps for enterprise", "Alleen de Office-programma's op de pc, geen mailbox."),
    'Office_365_w/o_Teams_Bundle_Business_Premium': ("Microsoft 365 Business Premium (zonder Teams)", "Zelfde als Business Premium, maar zonder Teams."),
    'Office_365_w/o_Teams_Bundle_Business_Standard': ("Microsoft 365 Business Standard (zonder Teams)", "Zelfde als Business Standard, maar zonder Teams."),
    'Office_365_w/o_Teams_Bundle_Business_Essentials': ("Microsoft 365 Business Basic (zonder Teams)", "Zelfde als Business Basic, maar zonder Teams."),
    'O365_w/o_Teams_Bundle_E3': ("Office 365 E3 (zonder Teams)", "Mail en Office-programma's, zonder Teams."),
    'O365_w/o_Teams_Bundle_E1': ("Office 365 E1 (zonder Teams)", "Mail en Office in de browser, zonder Teams."),
    'Microsoft_Teams_EEA_New': ("Microsoft Teams (los abonnement)", "Teams los van de Office-licentie. Nodig bij een licentie 'zonder Teams'."),
    'Microsoft_Teams_Essentials_(AAD_Identity)': ("Microsoft Teams Essentials", "Alleen Teams, zonder mail en Office."),
    'TEAMS_ESSENTIALS_AAD': ("Microsoft Teams Essentials", "Alleen Teams, zonder mail en Office."),
    'SPE_E3': ("Microsoft 365 E3", "Volledig pakket voor grotere organisaties: mail, Office, Teams en beveiliging."),
    'SPE_E5': ("Microsoft 365 E5", "E3 plus geavanceerde beveiliging en analyse."),
    'SPE_F1': ("Microsoft 365 F3", "Voor medewerkers zonder vaste werkplek (shop/productie)."),
    'DESKLESSPACK': ("Office 365 F3", "Voor medewerkers zonder vaste werkplek."),
    'STANDARDPACK': ("Office 365 E1", "Mail, Teams en Office in de browser."),
    'ENTERPRISEPACK': ("Office 365 E3", "Mail, Teams en Office-programma's."),
    'ENTERPRISEPREMIUM': ("Office 365 E5", "E3 plus geavanceerde beveiliging en telefonie."),
    'EXCHANGESTANDARD': ("Exchange Online (Plan 1)", "Alleen een mailbox van 50 GB."),
    'EXCHANGEENTERPRISE': ("Exchange Online (Plan 2)", "Alleen een mailbox van 100 GB met archief."),
    'EXCHANGEDESKLESS': ("Exchange Online Kiosk", "Eenvoudige mailbox van 2 GB."),
    'EXCHANGEARCHIVE_ADDON': ("Exchange Online archivering", "Extra archiefpostvak bij een mailbox."),
    'EXCHANGEATP': ("Exchange Online Advanced Threat Protection", "Extra beveiliging tegen phishing en malware in mail."),
    'ATP_ENTERPRISE': ("Defender for Office 365 (Plan 1)", "Beveiliging tegen phishing en schadelijke bijlagen."),
    'THREAT_INTELLIGENCE': ("Defender for Office 365 (Plan 2)", "Uitgebreide beveiliging en onderzoek bij mailaanvallen."),
    'DEFENDER_ENDPOINT_P1': ("Defender for Endpoint (Plan 1)", "Virusbescherming voor computers."),
    'MDATP_XPLAT': ("Defender for Endpoint (Plan 2)", "Geavanceerde virusbescherming voor computers."),
    'INTUNE_A': ("Intune (Plan 1)", "Beheer van computers en telefoons."),
    'EMS': ("Enterprise Mobility + Security E3", "Apparaatbeheer en identiteitsbeveiliging."),
    'EMSPREMIUM': ("Enterprise Mobility + Security E5", "Uitgebreider apparaat- en identiteitsbeheer."),
    'AAD_PREMIUM': ("Entra ID P1", "Extra inlogbeveiliging (o.a. voorwaardelijke toegang)."),
    'AAD_PREMIUM_P2': ("Entra ID P2", "Nog uitgebreidere inlogbeveiliging."),
    'RIGHTSMANAGEMENT': ("Azure Information Protection (Plan 1)", "Documenten beveiligen en labelen."),
    'WIN10_VDA_E3': ("Windows 10/11 Enterprise E3", "Windows Enterprise-licentie."),
    'WIN10_PRO_ENT_SUB': ("Windows 10/11 Enterprise E3", "Windows Enterprise-licentie."),
    'CPC_E_8C_32GB_512GB': ("Windows 365 Enterprise (8 vCPU, 32 GB, 512 GB)", "Een Windows-pc in de cloud."),
    'CPC_E_2C_8GB_128GB': ("Windows 365 Enterprise (2 vCPU, 8 GB, 128 GB)", "Een Windows-pc in de cloud."),
    'CPC_E_4C_16GB_256GB': ("Windows 365 Enterprise (4 vCPU, 16 GB, 256 GB)", "Een Windows-pc in de cloud."),
    'CPC_B_2C_8GB_128GB': ("Windows 365 Business (2 vCPU, 8 GB, 128 GB)", "Een Windows-pc in de cloud."),
    'DYN365_ENTERPRISE_PLAN1': ("Dynamics 365 Customer Engagement", "Klantrelatiebeheer (CRM) van Dynamics 365."),
    'Microsoft_365_Copilot': ("Microsoft 365 Copilot", "AI-assistent in Word, Excel, Outlook en Teams."),
    'MICROSOFT_365_COPILOT_FOR_BUSINESS': ("Microsoft 365 Copilot Bedrijven", "AI-assistent voor kleine en middelgrote bedrijven."),
    'MICROSOFT_DRAGON_COPILOT_USCAN': ("Dragon Copilot (Physician per gebruiker)", "Spraakassistent voor artsen. Meestal niet nodig."),
    'CCIBOTS_PRIVPREV_VIRAL': ("Copilot Studio (proefversie)", "Gratis proef van Copilot Studio."),
    'PHONESYSTEM_VIRTUALUSER': ("Teams Telefonie - virtuele gebruiker", "Voor een centrale nummer of keuzemenu (geen echte medewerker)."),
    'MCOEV': ("Teams Phone Standard", "Bellen via Teams met een telefoonnummer."),
    'MCOEV_VIRTUALUSER': ("Teams Telefonie - virtuele gebruiker", "Voor een centrale nummer of keuzemenu (geen echte medewerker)."),
    'MCOPSTN1': ("Teams Bellen binnen Nederland", "Belminuten naar vaste en mobiele nummers."),
    'MCOPSTN2': ("Teams Bellen internationaal", "Belminuten naar vaste en mobiele nummers wereldwijd."),
    'MCOMEETADV': ("Teams Audioconferencing", "Inbelnummer bij Teams-vergaderingen."),
    'Microsoft_Teams_Premium': ("Teams Premium", "Extra vergaderfuncties in Teams."),
    'Microsoft365_Lighthouse': ("Microsoft 365 Lighthouse", "Beheerportaal voor partners. Niet voor medewerkers."),
    'POWER_BI_PRO': ("Power BI Pro", "Rapporten en dashboards maken en delen."),
    'POWER_BI_STANDARD': ("Power BI (gratis)", "Gratis versie van Power BI."),
    'FLOW_FREE': ("Power Automate (gratis)", "Gratis versie voor automatische werkstromen."),
    'POWERAPPS_VIRAL': ("Power Apps (proefversie)", "Gratis proef."),
    'Power_Pages_vTrial_for_Makers': ("Power Pages (proefversie)", "Gratis proef voor websites bouwen."),
    'TEAMS_EXPLORATORY': ("Teams Exploratory (proefversie)", "Proefversie van Teams."),
    'PROJECTPREMIUM': ("Project Plan 5", "Projectplanning."),
    'PROJECTPROFESSIONAL': ("Project Plan 3", "Projectplanning."),
    'PROJECT_P1': ("Project Plan 1", "Projectplanning in de browser."),
    'VISIOCLIENT': ("Visio Plan 2", "Diagrammen en plattegronden tekenen."),
    'WINDOWS_STORE': ("Windows Store voor Bedrijven", "Technische licentie, hoeft niet toegewezen te worden."),
    'STREAM': ("Microsoft Stream (gratis)", "Gratis videodienst."),
    'SHAREPOINTSTORAGE': ("Extra SharePoint-opslag", "Extra opslagruimte, niet aan gebruikers toe te wijzen."),
}


def sku_info(part: str, totaal: int) -> dict:
    naam, uitleg = SKU_INFO.get(part, (part.replace('_', ' ').strip(), ''))
    gratis = (totaal >= 1000 or re.search(r'(?i)gratis|proef|trial|lighthouse|windows store|virtu', naam) is not None
              or re.search(r'(?i)FREE|VIRAL|TRIAL|STORE|VIRTUALUSER', part) is not None)
    return {'name': naam, 'desc': uitleg, 'kind': 'gratis' if gratis else 'betaald'}


# Licenties met een Exchange-postvak: servicePlans EXCHANGE_S_STANDARD/ENTERPRISE/DESKLESS/ESSENTIALS e.d. (niet FOUNDATION of
# ARCHIVE: die geven geen postvak). Zonder servicePlans (bijv. testgegevens) op de skuPartNumber.
_POSTVAK_PLAN = re.compile(r'^EXCHANGE_S_(STANDARD|ENTERPRISE|DESKLESS|ESSENTIALS|STANDARD_GOV|ENTERPRISE_GOV)|^EXCHANGE_B_STANDARD|^EXCHANGE_L_STANDARD', re.I)
_POSTVAK_PART = re.compile(r'EXCHANGE(STANDARD|ENTERPRISE|DESKLESS|ESSENTIALS)|O365_BUSINESS_(ESSENTIALS|PREMIUM)|SPB|SMB_BUSINESS|SPE_E[35]|SPE_F1|ENTERPRISEPACK|'
                          r'ENTERPRISEPREMIUM|STANDARDPACK|DESKLESSPACK|M365EDU_A[135]|STANDARDWOFFPACK|ENTERPRISEPACKPLUS|SPE_E3_USGOV|O365_W/O_TEAMS', re.I)


def heeft_postvak(part: str, plannen: list | None) -> bool:
    if plannen:
        return any(_POSTVAK_PLAN.search(str(p.get('servicePlanName') or '')) for p in plannen if str(p.get('appliesTo') or 'User') == 'User')
    return bool(_POSTVAK_PART.search(part or ''))
