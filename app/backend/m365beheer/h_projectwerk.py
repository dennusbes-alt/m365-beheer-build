"""Projectwerk (v2.111): begeleiding binnen een project. Hoort bij Projecten en de projecttemplates (h_projecttemplates).

- Koppelingen per taak: een taak verwijst naar het onderdeel van de app waar je hem afhandelt (bijv. Voorwaardelijke toegang of
  EasyDMARC). In de omschrijving van de taak (ook in Autotask) staan markeringen `[app:ca]`, `[info:beheerders]`, `[meting:nen]`;
  de app haalt ze uit de omschrijving en toont knoppen. Taken zonder markering krijgen een voorstel op basis van de titel (`raad`).
- Informatie verzamelen: vaste vragenlijsten en tabellen (`SETS`), per project ingevuld en gedeeld bewaard ('project-werk:<id>' in
  GEDEELD; wie/wanneer per veld). Voortgang per lijst en per taak. Wijzigen plant de IT Glue-documentatie opnieuw in.
- Metingen: de technische NEN 7510- of NIS2-controle (h_readiness, profiel 'nen' / 'nis2') voor de Microsoft 365-tenant van de klant,
  vastgelegd als momentopname (bewijs, max. 8 per project). De e-maildomeinen uit de meting vullen de domeinentabel aan.
- Documentatie: `voor_doc` geeft de soort project, de verzamelde informatie en de metingen aan h_documentatie; per soort een vaste
  set documenten (`DOCSETS`) en altijd het feitendocument 'Verzamelde informatie en metingen' (zonder AI, uit de antwoorden zelf).
Geen klant- of persoonsnamen in deze code (openbare bouwrepo).
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
_lock = threading.Lock()

# ---------------------------------------------------------------- koppelingen naar de app
# sleutel: (label, soort, doel, extra). soort m365 = scherm bij de klant in Microsoft 365 beheer; start = startscherm-tabblad
# (extra = servicedesk-tabblad of subtabblad); bedrijf = bedrijfsvenster; itglue = documentatie bijwerken; meting = meting uitvoeren.
LINKS: dict[str, tuple] = {
    'users': ('Gebruikers beheren', 'm365', 'users', None),
    'lic': ('Licenties in de tenant', 'm365', 'lic', None),
    'auth': ('Authenticatiemethoden', 'm365', 'auth', None),
    'ca': ('Voorwaardelijke toegang', 'm365', 'ca', None),
    'mfa': ('Gebruikers en MFA', 'm365', 'cgebruikers', None),
    'bitlocker': ('Apparaten: versleuteling en updates', 'm365', 'capparaten', None),
    'intune': ('Apparaten (Intune)', 'm365', 'apparaten', None),
    'istandaard': ('Standaardinrichting van Intune', 'm365', 'istandaard', None),
    'iprofielen': ('Intune-configuratieprofielen', 'm365', 'iprofielen', None),
    'iinschrijving': ('Intune-inschrijving en Windows Hello', 'm365', 'iinschrijving', None),
    'iapps': ('Intune-apps', 'm365', 'iapps', None),
    'autopilot': ('Autopilot', 'm365', 'autopilot', None),
    'securescore': ('Secure Score', 'm365', 'securescore', None),
    'nen7510': ('NEN 7510-check', 'm365', 'nen7510', None),
    'cstandaard': ('Inrichting NEN 7510 / NIS2 in Microsoft 365', 'm365', 'cstandaard', None),
    'hardening': ('Tenanthardening (nulmeting, ontwerp, inrichten, oplevering)', 'm365', 'hardening', None),   # v2.164
    'labels': ('Labelplan (na akkoord van de klant: in Microsoft 365 zetten)', 'labels', '', None),   # v2.145
    'mlabels': ('Gevoeligheidslabels in Microsoft 365', 'm365', 'labels', None),
    'domeinen': ('Domeinen en DNS (SPF, DKIM)', 'm365', 'domeinen', None),
    'exchange': ('Exchange (transportregels, connectors)', 'm365', 'exchange', None),
    'bedreiging': ('Bedreigingsbeheer (spam, phishing, malware)', 'm365', 'bedreiging', None),
    'sharepoint': ('SharePoint en extern delen', 'm365', 'sharepoint', None),
    'spmappen': ('Mapmachtigingen', 'm365', 'spmappen', None),
    'archief': ('Archief en retentie', 'm365', 'archief', None),
    'groepen': ('Groepen en postvakken', 'm365', 'groepen', None),
    'opruim': ('Inactieve gebruikers', 'm365', 'opruim', None),
    'appreg': ('App-registraties', 'm365', 'appreg', None),
    'entapps': ('Enterprise-apps', 'm365', 'entapps', None),
    'dmarc': ('E-mailbeveiliging: EasyDMARC', 'start', 'dmarc', 'easydmarc'),
    'inky': ('E-mailbeveiliging: INKY', 'start', 'dmarc', 'inky'),
    'edr': ('Datto EDR', 'start', 'edr', None),
    'siem': ('Kaseya SIEM, SaaS Alerts en SOC', 'start', 'siem', None),
    'bullphish': ('BullPhish ID (awareness)', 'start', 'bullphish', None),
    'darkweb': ('Dark web monitoring', 'start', 'darkweb', None),
    'backup': ('Back-up', 'start', 'backup', None),
    'rmm': ('Datto RMM-apparaten', 'start', 'servicedesk', 'apparaten'),
    'pax8': ('Licenties bestellen (Pax8)', 'start', 'servicedesk', 'licenties'),
    'documentatie': ('Documentatie (IT Glue)', 'start', 'documentatie', None),
    'bedrijf': ('Bedrijf: contracten en contactpersonen', 'bedrijf', '', None),
    'itglue': ('Projectdocumentatie in IT Glue bijwerken', 'itglue', '', None),
    # v2.115: ook buiten Microsoft 365 en de bewaking
    'sales': ('Sales: kans en aanlevering', 'start', 'sales', None),
    'servicedesk': ('Servicedesk', 'start', 'servicedesk', None),
    'klanten': ('Microsoft 365: klantenoverzicht en onboardinglink', 'start', 'technisch', None),
    'klantbericht': ('Klant informeren (vanuit dit project)', 'comm', '', None),
    'vastleggen': ('Informatie vastleggen (gaat naar IT Glue)', 'taakinfo', '', None),
    # v2.143
    'unifi': ('Netwerk (UniFi)', 'start', 'unifi', None),
    'producten': ('Producten op dit project', 'producten', '', None),
    'afspraak': ('Afspraak inplannen (service call en agenda)', 'afspraak', '', None),
}
METINGEN = {'nen': 'NEN 7510-meting', 'nis2': 'NIS2-meting'}

# Voorstel op basis van de taaktitel (voor taken zonder markering, bijv. uit oudere templates): eerste treffers tellen
RADEN: list[tuple[str, list[str]]] = [
    (r'gevoeligheidslabel|sensitivity label|classificatie', ['labels']),
    (r'(inricht|hardening|baseline|maatregelen).*(nen ?7510|nis ?2|microsoft 365)|(nen ?7510|nis ?2).*(inricht|maatregel|technisch)', ['cstandaard']),
    (r'voorwaardelijke toegang|conditional access', ['ca']),
    (r'\bmfa\b|meervoudig|aanmeldbeveiliging', ['mfa', 'auth']),
    (r'legacy|verouderde aanmeld', ['ca']),
    (r'break.?glass|noodaccount|beheer(der)?saccount|beheerdersrol', ['users']),
    (r'bitlocker|versleutel|encryptie', ['bitlocker']),
    (r'intune|inschrijving|windows hello', ['intune', 'iinschrijving']),
    (r'autopilot', ['autopilot']),
    (r'secure score|defender', ['securescore', 'bedreiging']),
    (r'dmarc|spf|dkim|easydmarc', ['dmarc', 'domeinen']),
    (r'\binky\b|e-?mailbeveiliging', ['inky']),
    (r'anti.?spoof|phishing|spam|bijlage', ['bedreiging']),
    (r'saas alerts|\bsoc\b|\bsiem\b|\bmdr\b', ['siem']),
    (r'\bedr\b|antivirus|anti-malware|ransomware', ['edr']),
    (r'awareness|bullphish|phishing.?simulatie|training', ['bullphish']),
    (r'datto rmm|rmm-agent|rmm-site|monitoringbeleid|patch', ['rmm']),
    (r'back-?up|testrestore|hersteltest', ['backup']),
    (r'sharepoint|onedrive|extern delen|deelkoppeling|gast', ['sharepoint']),
    (r'mapmachtiging', ['spmappen']),
    (r'retentie|archief|bewaartermijn', ['archief']),
    (r'audit ?log|logging|unified audit', ['nen7510']),
    (r'licentie|business premium|pax8', ['pax8', 'lic']),
    (r'it ?glue|documentatie|dossier', ['documentatie']),
    (r'contract|contactperso', ['bedrijf']),
    (r'tenant koppelen|gdap|onboardinglink', ['users']),
]

MARKERING = re.compile(r'\[(app|info|meting):([a-z0-9_.-]+)\]', re.I)


def markeringen(beschrijving: str) -> tuple[str, dict]:
    """Omschrijving zonder markeringen + {'app': [...], 'info': [...], 'meting': [...]}."""
    uit: dict = {'app': [], 'info': [], 'meting': []}
    for soort, k in MARKERING.findall(beschrijving or ''):
        lijst = uit[soort.lower()]
        if k.lower() not in lijst:
            lijst.append(k.lower())
    # regels 'In de app: ... [app:x]' e.d. helemaal weg (de app toont ze als knoppen), losse markeringen ook
    schoon = '\n'.join(r for r in (beschrijving or '').splitlines() if not (MARKERING.search(r) and re.match(r'\s*(In de app|Gegevens|Meting)\s*:', r)))
    schoon = MARKERING.sub('', schoon)
    return re.sub(r'[ \t]+\n', '\n', re.sub(r'\n{3,}', '\n\n', schoon)).strip(), uit


def raad(titel: str) -> list[str]:
    t = str(titel or '').lower()
    uit: list[str] = []
    for patroon, keys in RADEN:
        if re.search(patroon, t):
            uit += [k for k in keys if k not in uit]
        if len(uit) >= 2:
            break
    return uit[:2]


def vaste_links(titel: str) -> list[str]:
    """Vaste verwijzingen van de standaard-onboardingtaken (Basis, Extra Veilig, Extra Veilig++), ook voor templates en projecten
    die al bestonden voordat de omschrijving markeringen had."""
    from .h_projecttemplates import TAAK_APP
    return list(TAAK_APP.get(str(titel or '').strip().lower(), []))


def markeer(tekst: str, app=(), info=(), meting=()) -> str:
    """Omschrijving voor een templatetaak: leesbare regels met de markeringen erachter (ook in Autotask te zien)."""
    regels = [str(tekst or '').strip()]
    if app:
        regels.append('In de app: ' + ', '.join(f'{LINKS[k][0]} [app:{k}]' for k in app if k in LINKS))
    if info:
        regels.append('Gegevens: ' + ', '.join(f"{SETS[k]['title']} [info:{k}]" for k in info if k in SETS))
    if meting:
        regels.append('Meting: ' + ', '.join(f'{METINGEN[k]} [meting:{k}]' for k in meting if k in METINGEN))
    return '\n'.join(r for r in regels if r)


def link_info(k: str) -> dict | None:
    x = LINKS.get(k)
    if not x:
        return None
    return {'key': k, 'label': x[0], 'kind': x[1], 'target': x[2], 'sub': x[3]}


# ---------------------------------------------------------------- informatie verzamelen
JN = ['ja', 'deels', 'nee', 'nvt']   # antwoord bij type 'jn' (met toelichting)


def _v(k, label, soort='tekst', help_='', verplicht=False, kolommen=None, opties=None):
    d = {'k': k, 'l': label, 't': soort, 'h': help_, 'req': verplicht}
    if kolommen:
        d['cols'] = kolommen
    if opties:
        d['opts'] = opties
    return d


SETS: dict[str, dict] = {
    # ---- gedeeld door NEN 7510 en NIS2
    'intake': {'title': 'Intake en afspraken', 'intro': 'Wie is wie bij de klant, wat is afgesproken en wat is de planning.', 'fields': [
        _v('contact', 'Contactpersoon klant (rol)', verplicht=True), _v('beslisser', 'Beslisser / eigenaar informatiebeveiliging (rol)', verplicht=True),
        _v('werkplekken', 'Aantal gebruikers en werkplekken', 'getal', verplicht=True), _v('locaties', 'Locaties'),
        _v('planning', 'Afgesproken planning en mijlpalen', 'lang', verplicht=True),
        _v('communicatie', 'Communicatie naar de medewerkers (wie, wanneer)', 'lang'),
        _v('afspraken', 'Bijzondere afspraken en uitgangspunten', 'lang')]},
    'm365': {'title': 'Microsoft 365-inventaris', 'intro': 'Globaal beeld van de tenant. De meting vult een deel hiervan aan; vul de rest aan uit de app.', 'fields': [
        _v('gebruikers', 'Gebruikers (met licentie)', 'getal', verplicht=True), _v('gasten', 'Gastgebruikers', 'getal'),
        _v('gedeeld', 'Gedeelde postvakken', 'getal'), _v('teams', 'Teams en SharePoint-sites', 'getal'),
        _v('mobiel', 'Mobiele apparaten (telefoons, tablets)', 'getal'), _v('beheerd', 'Beheerde apparaten (Intune / Datto)', 'getal', verplicht=True),
        _v('licenties', 'Licenties nu', 'tabel', 'Bijvoorbeeld Business Standard 5 stuks -> Business Premium.', True,
           kolommen=['Licentie', 'Aantal', 'Wordt']),
        _v('koppelingen', 'Externe koppelingen en apps (bijv. praktijksoftware, scanners, boekhouding)', 'tabel', kolommen=['App of koppeling', 'Waarvoor', 'Toegang tot']),
    ]},
    'beheerders': {'title': 'Beheerdersaccounts en noodaccount', 'intro': 'Wie heeft beheerrechten. Nooit wachtwoorden invullen: die staan in IT Glue.', 'fields': [
        _v('accounts', 'Beheerdersaccounts', 'tabel', verplicht=True, kolommen=['Account', 'Rol(len)', 'MFA', 'Apart beheeraccount']),
        _v('breakglass', 'Noodaccount (break-glass) aanwezig en vastgelegd in IT Glue', 'jn', verplicht=True),
        _v('gdap', 'Justdata-toegang via GDAP (geen eigen accounts van Justdata in de tenant)', 'jn')]},
    'mail': {'title': 'E-maildomeinen', 'intro': 'Alle domeinen, ook domeinen die niet mailen (die krijgen SPF -all en DMARC reject). De meting vult de domeinen aan.', 'fields': [
        _v('domeinen', 'Domeinen', 'tabel', verplicht=True, kolommen=['Domein', 'Verstuurt mail', 'SPF', 'DKIM', 'DMARC-beleid']),
        _v('afzenders', 'Andere diensten die namens de klant mailen (nieuwsbrief, facturatie, praktijksoftware)', 'tabel', kolommen=['Dienst', 'Domein', 'Geregeld (SPF/DKIM)']),
        _v('inky', 'INKY ingericht (mailstroom, allow/block, melden van verdachte mail)', 'jn'),
        _v('saasalerts', 'SaaS Alerts gekoppeld en meldingen naar de servicedesk', 'jn')]},
    'endpoints': {'title': 'Werkplekken en endpointbeveiliging', 'intro': 'Stand van de werkplekken. Gebruik Datto RMM, Datto EDR en de apparatencontrole van Microsoft 365.', 'fields': [
        _v('edr', 'EDR / MDR actief op alle werkplekken en servers', 'jn', verplicht=True), _v('aantal', 'Werkplekken met agent / totaal', verplicht=True),
        _v('bitlocker', 'Versleuteling (BitLocker) op alle werkplekken, sleutels in Entra', 'jn', verplicht=True),
        _v('updates', 'Windows Update en patchbeleid actief', 'jn', verplicht=True), _v('firewall', 'Firewall aan op alle werkplekken', 'jn'),
        _v('lokaleadmin', 'Gebruikers zonder lokale beheerdersrechten', 'jn', verplicht=True),
        _v('afwijkingen', 'Afwijkende werkplekken (naam, wat, actie)', 'tabel', kolommen=['Werkplek', 'Wat', 'Actie'])]},
    'data': {'title': 'Gegevens en delen', 'intro': 'Hoe gegevens gedeeld worden in SharePoint, OneDrive en Teams.', 'fields': [
        _v('extern', 'Extern delen beperkt (geen anonieme links)', 'jn', verplicht=True), _v('gasten', 'Gastgebruikers gecontroleerd en opgeschoond', 'jn', verplicht=True),
        _v('openlinks', 'Open deelkoppelingen gevonden en beoordeeld', 'jn'), _v('retentie', 'Versiebeheer, verwijderbeleid en retentie beoordeeld', 'jn'),
        _v('risicos', 'Risico\'s rond delen (wat, waar, besluit)', 'tabel', kolommen=['Risico', 'Waar', 'Besluit'])]},
    'logging': {'title': 'Logging en monitoring', 'intro': 'Welke logs zijn er voor incidentonderzoek en auditvragen, en wie kijkt ernaar.', 'fields': [
        _v('ual', 'Unified Audit Log aan', 'jn', verplicht=True), _v('mbaudit', 'Postvak-auditing aan', 'jn'),
        _v('bewaar', 'Bewaartermijn van de logs (en licentie die dat bepaalt)'), _v('signalering', 'Signalering op aanmeldingen, mail en bestanden (bijv. SaaS Alerts, SOC)', 'lang'),
        _v('review', 'Maandelijkse security review afgesproken (wie, wanneer)', 'lang')]},
    'procedures': {'title': 'Procedures en verantwoordelijkheden', 'intro': 'Welke procedures er zijn, of ze actueel zijn en wie ze vaststelt.', 'fields': [
        _v('melden', 'Incident- en datalekprocedure (inclusief melden bij AP)', 'jn', verplicht=True),
        _v('escalatie', 'Escalatieprocedure (wie belt wie, ook buiten kantoortijd)', 'jn', verplicht=True),
        _v('autorisatie', 'Autorisatieprocedure (wie krijgt welke toegang, periodieke controle)', 'jn', verplicht=True),
        _v('inuit', 'Procedure in en uit dienst', 'jn', verplicht=True), _v('gebruik', 'Acceptabel-gebruikbeleid, ondertekend door medewerkers', 'jn', verplicht=True),
        _v('rollen', 'Rollen en verantwoordelijkheden vastgelegd', 'jn', verplicht=True),
        _v('contacten', 'Contactpersonen bij incidenten', 'tabel', kolommen=['Rol', 'Naam of functie', 'Bereikbaar'])]},
    'oplevering': {'title': 'Oplevering en acceptatie', 'intro': 'Acceptatiecriteria en wat er na het project gebeurt.', 'fields': [
        _v('scope', 'Alle onderdelen uit de scope uitgevoerd of met reden afgeweken', 'jn', verplicht=True),
        _v('baseline', 'Security baseline toegepast of gecontroleerd op tenant en werkplekken', 'jn', verplicht=True),
        _v('dossier', 'Documentatie opgeleverd en besproken met de klant', 'jn', verplicht=True),
        _v('afwijkingen', 'Afwijkingen van de scope (wat en waarom)', 'tabel', kolommen=['Onderdeel', 'Afwijking', 'Reden']),
        _v('vervolg', 'Aanbevolen vervolgmaatregelen (buiten scope)', 'lang', verplicht=True),
        _v('akkoord', 'Akkoord van de klant (rol en datum)', verplicht=True)]},
    # ---- UniFi-netwerk (v2.143); veldnamen van de tabellen worden gelezen door h_projecttemplates_unifi.ontwerp_pdf
    'unifi-ontwerp': {'title': 'Netwerkontwerp', 'intro': 'Wat er nu is en wat er komt. Hieruit maakt de app het netwerkontwerp voor de klant. Wachtwoorden horen in IT Glue, niet hier.', 'fields': [
        _v('huidig', 'Huidig netwerk (router, provider, switches, wifi, bijzonderheden)', 'lang', verplicht=True),
        _v('internet', 'Internetverbinding (provider, snelheid, vast IP, PPPoE of modem in bridge)', 'lang', verplicht=True),
        _v('netwerken', 'Indeling in netwerken', 'tabel', verplicht=True, kolommen=['Netwerk', 'Voor', 'Adresbereik', 'VLAN']),
        _v('vast', 'Apparaten met een vast adres', 'tabel', kolommen=['Apparaat', 'IP-adres', 'Netwerk']),
        _v('switches', 'Switches: aantal poorten, PoE, plaats in de kast', 'lang'),
        _v('wifi', 'Wifi-netwerken', 'tabel', kolommen=['Wifi-naam', 'Voor', 'Netwerk']),
        _v('dekking', 'Wifi-dekking: ruimtes, aantal en plaats van de access points', 'lang'),
        _v('vpn', 'VPN (thuiswerkers, andere locaties)', 'lang'),
        _v('overstap', 'Moment van overstappen (datum en tijd)', verplicht=True, help_='Bijvoorbeeld: vrijdag na 17:00 uur.'),
        _v('bijzonderheden', 'Bijzonderheden en afspraken met de klant', 'lang')]},
    'unifi-controle': {'title': 'Testresultaten netwerk', 'intro': 'Nalopen na de installatie.', 'fields': [
        _v('internet', 'Internet werkt op de afgesproken snelheid', 'jn', verplicht=True), _v('netwerken', 'Netwerken zijn gescheiden (gasten niet bij kantoor)', 'jn', verplicht=True),
        _v('vast', 'Printers, server en apparaten met een vast adres werken', 'jn', verplicht=True), _v('poorten', 'Alle aansluitingen en PoE werken', 'jn'),
        _v('wifi', 'Wifi-dekking in elke ruimte goed', 'jn'), _v('vpn', 'VPN werkt', 'jn'), _v('firmware', 'Alle apparaten hebben de nieuwste firmware', 'jn', verplicht=True),
        _v('bewaking', 'Bewaking en meldingen staan aan', 'jn', verplicht=True),
        _v('bevindingen', 'Bevindingen en oplossing', 'tabel', kolommen=['Onderdeel', 'Bevinding', 'Oplossing'])]},
    # ---- Intune-inrichting
    'intune-keuzes': {'title': 'Keuzes voor de inrichting', 'intro': 'Wat de klant wil en wat afwijkt van de standaard. Hiermee richt je in een keer goed in.', 'fields': [
        _v('proefgroep', 'Proefgroep (namen of afdelingen)', verplicht=True), _v('uitroldatum', 'Afgesproken datum van de uitrol', 'datum', verplicht=True),
        _v('programmas', 'Programma\'s die op elke computer moeten staan', 'tabel', verplicht=True, kolommen=['Programma', 'Voor wie', 'Wie levert de licentie']),
        _v('teams', 'Teams-mappen die in Verkenner moeten komen', 'tabel', kolommen=['Team', 'Map of bibliotheek', 'Bijzonderheden']),
        _v('updates', 'Moment waarop computers mogen herstarten', help_='Bijvoorbeeld: niet tijdens openingstijden.'),
        _v('afwijkingen', 'Afwijkingen van de standaard (wat en waarom)', 'lang')]},
    'intune-controle': {'title': 'Testresultaten', 'intro': 'Nalopen bij de proefgroep en bij een nieuwe computer.', 'fields': [
        _v('nieuw', 'Nieuwe computer richt zichzelf helemaal in', 'jn', verplicht=True), _v('bitlocker', 'Schijf versleuteld en herstelsleutel terug te vinden', 'jn', verplicht=True),
        _v('updates', 'Windows-updates komen binnen', 'jn', verplicht=True), _v('onedrive', 'Bureaublad, Documenten en Afbeeldingen staan in OneDrive', 'jn', verplicht=True),
        _v('teams', 'Teams-mappen staan in Verkenner', 'jn'), _v('hello', 'Inloggen met pincode, gezicht of vinger werkt', 'jn', verplicht=True),
        _v('programmas', 'Alle programma\'s starten en zijn geactiveerd', 'jn', verplicht=True), _v('printen', 'Printen werkt', 'jn'),
        _v('bevindingen', 'Bevindingen en oplossing', 'tabel', kolommen=['Computer', 'Bevinding', 'Oplossing'])]},
    # ---- NEN 7510
    'nen-audit': {'title': 'Auditbevindingen en scope (NEN 7510)', 'intro': 'Uitgangspunt van het traject: wat de auditor vond en wat er nodig is voor de heraudit.', 'fields': [
        _v('auditdatum', 'Datum (her)audit', 'datum'), _v('instelling', 'Certificerende instelling / auditor (organisatie)'),
        _v('bevindingen', 'Auditbevindingen', 'tabel', 'Neem elke bevinding over uit het auditrapport.', True,
           kolommen=['Bevinding', 'Norm (NEN 7510)', 'Prioriteit', 'Actie in dit project']),
        _v('hkz', 'Ook HKZ-eisen van toepassing', 'jn'), _v('buiten', 'Bewust buiten scope', 'lang')]},
    'nen-gegevens': {'title': 'Persoons- en patiëntgegevens', 'intro': 'Welke gevoelige gegevens er zijn, waar ze staan en wie erbij kan.', 'fields': [
        _v('systemen', 'Systemen met patiënt- of persoonsgegevens', 'tabel', verplicht=True, kolommen=['Systeem', 'Soort gegevens', 'Waar opgeslagen', 'Wie heeft toegang']),
        _v('bijzonder', 'Bijzondere persoonsgegevens (medisch, BSN)', 'jn', verplicht=True),
        _v('classificatie', 'Classificatie: wat is Openbaar, Intern, Vertrouwelijk, Medisch', 'lang', verplicht=True),
        _v('verwerkers', 'Verwerkers en verwerkersovereenkomsten', 'tabel', kolommen=['Leverancier', 'Dienst', 'Verwerkersovereenkomst'])]},
    'nen-beleid': {'title': 'Beleidsstukken (NEN 7510)', 'intro': 'Wat er al is. Ontbrekende stukken komen in de gap-analyse en worden in dit project opgesteld of geactualiseerd.', 'fields': [
        _v('risicoanalyse', 'Risicoanalyse informatiebeveiliging (6.1 / 5.12)', 'jn', verplicht=True),
        _v('ibbeleid', 'Informatiebeveiligingsbeleid vastgesteld door de directie (5.1)', 'jn', verplicht=True),
        _v('managementreview', 'Managementreview / jaarlijkse evaluatie (5.35 / 5.36)', 'jn'),
        _v('awareness', 'Security awareness-training en phishingsimulatie (6.3)', 'jn'),
        _v('backup', 'Back-up van Microsoft 365 met hersteltest (8.13)', 'jn', verplicht=True),
        _v('datalekregister', 'Datalekregister bijgehouden (5.26)', 'jn')]},
    # ---- NIS2
    'nis2-intake': {'title': 'NIS2-positie van de klant', 'intro': 'Waarom NIS2 speelt: eigen positie en wat opdrachtgevers vragen.', 'fields': [
        _v('positie', 'Positie onder NIS2', 'keuze', verplicht=True, opties=['Essentiële entiteit', 'Belangrijke entiteit', 'Leverancier in de keten van een NIS2-organisatie', 'Nog onbekend']),
        _v('opdrachtgevers', 'Opdrachtgevers die NIS2-maatregelen eisen', 'tabel', kolommen=['Opdrachtgever (soort)', 'Wat vragen ze aan', 'Wanneer']),
        _v('verantwoordelijk', 'Verantwoordelijke voor NIS2 bij de klant (rol)', verplicht=True),
        _v('bestuur', 'Bestuur kent zijn NIS2-verantwoordelijkheid (training bestuurders)', 'jn')]},
    'nis2-zorgplicht': {'title': 'NIS2-zorgplicht: beveiligingsmaatregelen (art. 21) en meldplicht', 'intro': 'Zorgplicht is de NIS2-term voor de verplichte beveiligingsmaatregelen (niets met de zorgsector te maken). Per maatregel de stand. "Ja" alleen als het ook aantoonbaar is.', 'fields': [
        _v('a', 'a. Risicoanalyse en beveiligingsbeleid', 'jn', verplicht=True), _v('b', 'b. Incidentbehandeling', 'jn', verplicht=True),
        _v('c', 'c. Bedrijfscontinuïteit (back-up, herstel, crisisbeheer)', 'jn', verplicht=True), _v('d', 'd. Beveiliging van de toeleveringsketen', 'jn', verplicht=True),
        _v('e', 'e. Beveiliging bij aanschaf en onderhoud, kwetsbaarheden', 'jn', verplicht=True), _v('f', 'f. Beoordelen of de maatregelen werken', 'jn', verplicht=True),
        _v('g', 'g. Cyberhygiëne en training', 'jn', verplicht=True), _v('h', 'h. Cryptografie en versleuteling', 'jn', verplicht=True),
        _v('i', 'i. Personeel, toegangsbeleid en beheer van bedrijfsmiddelen', 'jn', verplicht=True), _v('j', 'j. MFA en beveiligde communicatie', 'jn', verplicht=True),
        _v('meldplicht', 'Meldplicht geregeld: binnen 24 uur waarschuwing, 72 uur melding, eindrapport binnen een maand', 'jn', verplicht=True)]},
    'keten': {'title': 'Ketenpartners en leveranciers', 'intro': 'Partijen in de keten en de afspraken daarover (NIS2 art. 21 d).', 'fields': [
        _v('partners', 'Ketenpartners', 'tabel', verplicht=True, kolommen=['Partij', 'Dienst', 'Afspraken / verwerkersovereenkomst', 'Beveiligingseisen gesteld']),
        _v('beoordeling', 'Hoe en wanneer leveranciers beoordeeld worden', 'lang')]},
    'mdr': {'title': 'MDR en 24/7 SOC', 'intro': 'Uitrol van de detectiesoftware en de afspraken met het SOC.', 'fields': [
        _v('agents', 'Agents uitgerold / verwacht', verplicht=True), _v('servers', 'Servers gekoppeld', 'jn'),
        _v('isoleren', 'Afspraak over isoleren van apparaten door het SOC', 'lang', verplicht=True),
        _v('buiten', 'Contactpersonen buiten kantoortijd', 'tabel', verplicht=True, kolommen=['Rol', 'Naam of functie', 'Bereikbaar']),
        _v('test', 'Testmelding afgegaan en opgevolgd', 'jn')]},
    'baseline': {'title': 'Tenant alignment (baseline)', 'intro': 'De beveiligingsbaseline van de tenant en de afwijkingen die bij de start gevonden zijn.', 'fields': [
        _v('baseline', 'Toegepaste baseline (naam/versie)', verplicht=True), _v('afwijkingen', 'Afwijkingen bij de start', 'tabel', kolommen=['Instelling', 'Was', 'Wordt', 'Besluit']),
        _v('bewaking', 'Bewaking en melding bij nieuwe afwijkingen ingericht', 'jn', verplicht=True)]},
    'pentest': {'title': 'Penetratietest', 'intro': 'Scope, planning en bevindingen van de interne penetratietest en de retests.', 'fields': [
        _v('scope', 'Scope (netwerken, segmenten, uitgesloten systemen)', 'lang', verplicht=True), _v('datum', 'Datum eerste test', 'datum', verplicht=True),
        _v('bevindingen', 'Bevindingen', 'tabel', kolommen=['Bevinding', 'Ernst', 'Actie / ticket', 'Opgelost']),
        _v('retest', 'Datum eerste retest (6 maanden later)', 'datum'), _v('besproken', 'Rapport besproken met de klant', 'jn')]},
    'wachtwoorden': {'title': 'Wachtwoordmanager', 'intro': 'Uitrol van de wachtwoordmanager en de migratie van oude wachtwoorden.', 'fields': [
        _v('geactiveerd', 'Gebruikers geactiveerd / totaal', verplicht=True), _v('kluizen', 'Gedeelde kluizen (welke, wie)', 'tabel', kolommen=['Kluis', 'Voor wie']),
        _v('migratie', 'Oude wachtwoorden overgezet (browser, oude manager)', 'jn'), _v('mfa', 'MFA aan op de wachtwoordmanager', 'jn', verplicht=True)]},
    'awareness': {'title': 'Security awareness', 'intro': 'Awareness-training en phishingsimulatie.', 'fields': [
        _v('gebruikers', 'Gebruikers geladen / totaal', verplicht=True), _v('nulmeting', 'Nulmeting phishingsimulatie (klikpercentage)', verplicht=True),
        _v('plan', 'Trainingsplan (onderwerpen, ritme)', 'lang', verplicht=True), _v('rapportage', 'Rapportage naar de klant afgesproken', 'jn')]},
    'grc': {'title': 'Compliance-platform (GRC)', 'intro': 'Baseline-assessment, policies en het verbeterplan (Plan of Action & Milestones).', 'fields': [
        _v('assessment', 'Datum baseline-assessment', 'datum', verplicht=True), _v('score', 'Score baseline-assessment'),
        _v('policies', 'Policies gegenereerd en geaccordeerd door medewerkers', 'jn', verplicht=True),
        _v('poam', 'Verbeterpunten (PoA&M)', 'tabel', kolommen=['Punt', 'Eigenaar', 'Deadline', 'Status']),
        _v('training', 'Trainingsresultaten gekoppeld aan het dossier', 'jn')]},
}

# Welke lijsten standaard bij een soort project horen (ook als geen taak ernaar verwijst)
KIND_SETS = {
    'intune': ['intake', 'intune-keuzes', 'intune-controle', 'oplevering'],
    'unifi': ['intake', 'unifi-ontwerp', 'unifi-controle', 'oplevering'],
    'nen7510': ['intake', 'nen-audit', 'nen-gegevens', 'nen-beleid', 'm365', 'beheerders', 'endpoints', 'mail', 'data', 'logging', 'procedures', 'oplevering'],
    'hardening': ['intake', 'm365', 'beheerders', 'oplevering'],   # v2.164
    'nis2': ['intake', 'nis2-intake', 'nis2-zorgplicht', 'm365', 'beheerders', 'mail', 'keten', 'mdr', 'baseline', 'pentest', 'wachtwoorden', 'awareness', 'grc',
             'procedures', 'oplevering'],
}
KIND_NAAM = {'intune': 'Intune-inrichting', 'unifi': 'UniFi-netwerk', 'hardening': 'Tenanthardening', 'nen7510': 'NEN 7510 / HKZ readiness', 'nis2': 'NIS2-securitypakket'}
KIND_METING = {'nen7510': 'nen', 'nis2': 'nis2'}

# Documenten in IT Glue per soort project (sleutel, titel, wat erin moet)
KIND_START = {'intune': 'istandaard', 'unifi': 'unifi', 'hardening': 'hardening'}   # grote knop bovenaan het project
DOCSETS = {
    'unifi': [
        ('netwerk', 'Netwerkdocumentatie', 'Het netwerk zoals opgeleverd: internetverbinding, router, switches, access points (model, plaats, adres, firmware), netwerken en VLAN\'s, '
         'DHCP en vaste adressen, wifi-netwerken (zonder wachtwoorden), firewallregels, VPN en de UniFi-console. Gebruik de UniFi-gegevens en het netwerkontwerp.'),
        ('beheer', 'Beheer na oplevering', 'Terugkerend werk: firmware, nieuwe aansluitingen en apparaten met een vast adres, wifi-wachtwoord wijzigen, storing aan internet of apparaten, contact met de provider.'),
        ('verslag', 'Projectverslag', 'Verloop per fase: wat is gedaan, status, afwijkingen, open punten en volgende stappen.'),
    ],
    'hardening': [   # v2.164: de PDF's (nulmeting, ontwerp, oplevering, eindrapport) maakt Compliance > Tenanthardening en hangen aan het project
        ('beheer', 'Beheer na oplevering', 'Wat de klant en Justdata na de hardening bijhouden: voorwaardelijke toegang (eerst alleen rapporteren, daarna aan), archief en retentie, '
         'Teams-eigenaren, kwetsbaarheden en patchstatus, noodaccount, auditlog. Met de gemaakte keuzes uit het functioneel ontwerp.'),
        ('verslag', 'Projectverslag', 'Verloop per fase: wat is gedaan, status, afwijkingen, open punten en volgende stappen.'),
    ],
    'intune': [
        ('inrichting', 'Inrichting Intune', 'Wat is ingericht, per onderdeel: inschrijving en Autopilot, Windows-updates, BitLocker, Windows Hello, beheer, programma\'s, OneDrive, Teams-mappen, '
         'Office en Edge. Met de gemaakte keuzes, voor wie het geldt en de afwijkingen van de standaard.'),
        ('werkinstructie', 'Werkinstructie nieuwe computer', 'Stap voor stap: een nieuwe computer registreren, uitgeven en controleren; wat te doen als het niet lukt.'),
        ('beheer', 'Beheer na oplevering', 'Terugkerend werk: nieuwe en vertrokken medewerkers, achterblijvende computers, herstelsleutels, updates en wijzigingen in programma\'s.'),
        ('verslag', 'Projectverslag', 'Verloop per fase: wat is gedaan, status, afwijkingen, open punten en volgende stappen.'),
    ],
    'nen7510': [
        ('gap', 'Gap-analyse en prioriteitenlijst', 'Bevindingen per domein (organisatie, identiteit en toegang, endpoints, e-mail, gegevens, logging, monitoring) ten opzichte van '
         'NEN 7510, met normverwijzing, wat ontbreekt en de aanbevolen volgorde van maatregelen. Gebruik de auditbevindingen, de beleidsstatus en de meting.'),
        ('m365', 'Technisch Microsoft 365-dossier', 'Tenantoverzicht: gebruikers, beheerders en noodaccount, MFA en voorwaardelijke toegang, Exchange, SharePoint en OneDrive '
         '(extern delen, gasten), logging. Met de toegepaste security baseline: wat is ingesteld en waarom.'),
        ('mail', 'E-mail security rapport', 'Per domein SPF, DKIM, DMARC-beleid; EasyDMARC, INKY, SaaS Alerts, anti-spoofing, markering van externe afzenders en mail-auditing.'),
        ('endpoint', 'Endpoint security overzicht', 'Werkplekken: EDR, beheeragent, BitLocker, firewall, updates en lokale beheerdersrechten, met afwijkingen.'),
        ('procedures', 'Procedures en beleid', 'Stand en kern van acceptabel gebruik, autorisatieprocedure, in en uit dienst, incident- en datalekprocedure, escalatie, '
         'rollen en verantwoordelijkheden, dataclassificatie (Openbaar, Intern, Vertrouwelijk, Medisch) en de maandelijkse security review.'),
        ('auditor', 'Auditor-map', 'Inhoudsopgave voor de auditor: per onderwerp (met NEN 7510-normverwijzing) welk bewijs er is, waar het staat en de status. Markeer wat ontbreekt.'),
        ('advies', 'Aanbevelingen vervolgmaatregelen', 'Compact overzicht van maatregelen buiten dit traject die de volwassenheid verder verhogen, met prioriteit.'),
        ('verslag', 'Projectverslag', 'Verloop per fase: wat is gedaan, status, afwijkingen, open punten en volgende stappen.'),
    ],
    'nis2': [
        ('aansluiting', 'NIS2-aansluiting per aandachtsgebied', 'Per zorgplichtmaatregel (art. 21 lid 2 a t/m j) en de meldplicht: status, welke dienst het invult, bewijs en open punten.'),
        ('inrichting', 'Technische inrichting per dienst', 'Per onderdeel (Microsoft 365 Business Premium met Intune, voorwaardelijke toegang en Defender; e-mailauthenticatie; MDR en SOC; '
         'tenant alignment; penetratietest; wachtwoordmanager; awareness; compliance-platform): wat is ingericht, belangrijke instellingen, aantallen en uitzonderingen.'),
        ('bewijs', 'Bewijsdossier voor opdrachtgevers en auditors', 'Wat de klant kan laten zien (rapportages, scores, trainingsresultaten, pentestrapport, policies, verbeterplan) en waar het staat.'),
        ('keten', 'Ketenpartners en meldplicht', 'Ketenpartners en afspraken; meldprocedure (24 uur waarschuwing, 72 uur melding, eindrapport binnen een maand), contactpersonen en escalatie.'),
        ('beheer', 'Beheer na oplevering', 'Terugkerend werk: halfjaarlijkse retest, DMARC-monitoring, awareness-campagnes, assessments, baselinebewaking, SOC-rapportages; wie doet wat en wanneer.'),
        ('verslag', 'Projectverslag', 'Verloop per fase: wat is gedaan, status, afwijkingen, open punten en volgende stappen.'),
    ],
}

# NIS2-profiel voor de technische meting (h_readiness): zelfde controles, gewicht + art. 21 lid 2-onderdeel
NIS2 = {'mfa_reg': (3, 'j'), 'mfa_enf': (3, 'j'), 'legacy': (2, 'i'), 'admins_mfa': (3, 'j'), 'ga': (1, 'i'), 'breakglass': (1, 'c'), 'admin_apart': (1, 'i'),
        'consent': (1, 'i'), 'apps': (1, 'i'), 'inactief': (2, 'i'), 'gasten': (1, 'i'), 'intune': (2, 'i'), 'cpol': (2, 'i'), 'bitlocker': (3, 'h'), 'os': (2, 'e'),
        'patch': (3, 'e'), 'stale': (1, 'i'), 'spf': (2, 'j'), 'dkim': (2, 'j'), 'dmarc': (3, 'j'), 'extern': (1, 'g'), 'forward': (2, 'i'), 'bijlagen': (2, 'g'),
        'sp': (2, 'i'), 'od': (2, 'i'), 'linktype': (1, 'i'), 'openbaar': (1, 'i'), 'labels': (1, 'h'), 'ual': (3, 'b'), 'mbaudit': (2, 'b')}


def _nis2_profiel() -> None:
    from . import h_readiness as R
    for x in R.CONTROLES:
        if x[0] in NIS2 and 'nis2' not in x[5]:
            w, lid = NIS2[x[0]]
            x[5]['nis2'] = (w, f'art. 21 {lid}')


_nis2_profiel()


# ---------------------------------------------------------------- opslag per project
def _sleutel(pid) -> str:
    return f'project-werk:{int(pid)}'


def lees(pid, vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(_sleutel(pid), 0 if vers else 30)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return _vul(d)


def _vul(d: dict) -> dict:
    d.setdefault('info', {})
    d.setdefault('wie', {})
    d.setdefault('metingen', [])
    d.setdefault('nvt', [])   # v2.116: lijsten die niet van toepassing zijn (weggeklikt)
    return d


def wijzig(pid, fn):
    """Projectstand vers lezen, met fn(stand) aanpassen en bewaren met versiecontrole. Was een collega net eerder, dan opnieuw (fn draait dan
    nog een keer op de nieuwe stand): zo overschrijven twee mensen in hetzelfde project elkaars werk niet. Geeft wat fn teruggeeft."""
    from .h_afwijkingen import muteer
    with _lock:
        return muteer(_sleutel(pid), lambda d: fn(_vul(d)))


def _bewaar(pid, d: dict) -> None:
    GEDEELD.schrijf_raw(_sleutel(pid), json.dumps(d, ensure_ascii=False, separators=(',', ':')))


def zet_soort(pid, soort: str | None) -> None:
    """Soort project vastleggen (bij aanmaken van een NIS2- of NEN 7510-project uit een template)."""
    if soort not in KIND_SETS:
        return
    try:
        with _lock:
            d = lees(pid, True)
            if d.get('kind') != soort:
                d['kind'] = soort
                _bewaar(pid, d)
    except Exception as e:  # noqa: BLE001 - de soort is ook af te leiden uit de naam en de taken
        log.info('Projectsoort %s niet vastgelegd: %s', pid, e)


def soort_van(d: dict, naam: str, taken: list[dict]) -> str | None:
    if d.get('kind') in KIND_SETS:
        return d['kind']
    n = str(naam or '').lower()
    if re.search(r'nen ?7510|hkz', n):
        return 'nen7510'
    if re.search(r'nis ?2', n):
        return 'nis2'
    if re.search(r'hardening|harden', n):
        return 'hardening'
    if 'intune' in n and re.search(r'inricht|uitrol', n):
        return 'intune'
    if re.search(r'\bunifi\b', n):
        return 'unifi'
    sets = {k for t in taken for k in _marks(t)['info']}
    if sets & {'nen-audit', 'nen-gegevens', 'nen-beleid'}:
        return 'nen7510'
    if sets & {'nis2-intake', 'nis2-zorgplicht'}:
        return 'nis2'
    if sets & {'intune-keuzes', 'intune-controle'}:
        return 'intune'
    if sets & {'unifi-ontwerp', 'unifi-controle'}:
        return 'unifi'
    return None


def _marks(t: dict) -> dict:
    """Markeringen van een taak: al uitgepakt (pr.project geeft 'marks') of uit de omschrijving."""
    m = t.get('marks')
    if isinstance(m, dict):
        return {'app': list(m.get('app') or []), 'info': list(m.get('info') or []), 'meting': list(m.get('meting') or [])}
    return markeringen(t.get('description') or t.get('omschrijving_ruw') or '')[1]


def _gevuld(veld: dict, w) -> bool:
    if w is None:
        return False
    if veld['t'] == 'tabel':
        return any(any(str(c or '').strip() for c in (r or {}).values()) for r in (w or []))
    if veld['t'] == 'jn':
        return bool((w or {}).get('s'))
    return bool(str(w).strip())


def voortgang(info: dict, sk: str) -> dict:
    s = SETS.get(sk)
    if not s:
        return {'done': 0, 'total': 0, 'req': 0, 'reqDone': 0, 'missing': []}
    a = info.get(sk) or {}
    velden = s['fields']
    klaar = [v for v in velden if _gevuld(v, a.get(v['k']))]
    nodig = [v for v in velden if v['req']]
    return {'done': len(klaar), 'total': len(velden), 'req': len(nodig), 'reqDone': len([v for v in nodig if _gevuld(v, a.get(v['k']))]),
            'missing': [v['l'] for v in nodig if not _gevuld(v, a.get(v['k']))]}


# ---------------------------------------------------------------- API
@api('pr.werk')
def pr_werk(c: Ctx, b: dict) -> dict:
    """{projectId, name?, tasks?: [{id, title, description}]}: soort project, lijsten met antwoorden en voortgang, koppelingen per taak, metingen."""
    _zet_auth(c)
    pid = int(b['projectId'])
    d = lees(pid)
    taken = b.get('tasks') or []
    soort = soort_van(d, str(b.get('name') or ''), taken)
    per_taak = {}
    sets = list(KIND_SETS.get(soort) or [])
    for t in taken:
        m = _marks(t)
        vast = vaste_links(t.get('title') or '')
        app = m['app'] or vast or raad(t.get('title') or '')
        per_taak[str(t['id'])] = {'links': [x for x in (link_info(k) for k in app) if x], 'info': [k for k in m['info'] if k in SETS],
                                  'meting': [k for k in m['meting'] if k in METINGEN], 'guessed': not m['app'] and not vast and bool(app),
                                  'notes': len((d.get('taken') or {}).get(str(t['id'])) or [])}
        sets += [k for k in m['info'] if k in SETS and k not in sets]
    sets += [k for k in d['info'] if k in SETS and k not in sets]   # ook handmatig toegevoegde lijsten
    sets = [k for k in sets if k not in d['nvt']]                    # weggeklikt: niet van toepassing bij deze klant
    try:   # v2.143: stand bij de klant per taak die iets inricht (laatste meting + bijbehorende vragen)
        from .h_projectkompas import taak_stand
        laatste = d['metingen'][-1] if d['metingen'] else None
        for t in taken:
            x = per_taak[str(t['id'])]
            x['stand'] = taak_stand([l_['key'] for l_ in x['links']], laatste, d['info'], sets)
    except Exception as e:  # noqa: BLE001 - de stand is extra
        log.info('Stand per taak: %s', e)
    docs = [t for _, t, _ in DOCSETS[soort]] if soort in DOCSETS else ['Functioneel ontwerp', 'Technisch ontwerp', 'Beheerdocumentatie', 'Projectverslag']
    if sets:
        docs.append('Verzamelde informatie en metingen')
    return {'docs': docs, 'missing': sum(len(voortgang(d['info'], k)['missing']) for k in sets), 'kind': soort, 'kindName': KIND_NAAM.get(soort, ''), 'measure': KIND_METING.get(soort),
            'start': link_info(KIND_START[soort]) if soort in KIND_START else None,
            'sets': [{'key': k, 'title': SETS[k]['title'], 'intro': SETS[k]['intro'], 'fields': SETS[k]['fields'], 'answers': d['info'].get(k) or {},
                      'who': d['wie'].get(k) or {}, 'progress': voortgang(d['info'], k)} for k in sets],
            'catalog': [{'key': k, 'title': s['title']} for k, s in SETS.items() if k not in sets],
            'notApplicable': [{'key': k, 'title': SETS[k]['title']} for k in d['nvt'] if k in SETS],
            'tasks': per_taak, 'measurements': d['metingen'][-8:][::-1], 'jn': JN}


# v2.143: wat de app al weet, als voorstel bij het invullen van een lijst. (lijst, veld) -> controles uit de laatste meting (jn-vragen)
VOORSTEL_METING = {
    ('logging', 'ual'): ['ual'], ('logging', 'mbaudit'): ['mbaudit'], ('data', 'extern'): ['sp', 'od'], ('data', 'gasten'): ['gasten'],
    ('data', 'openlinks'): ['linktype'], ('endpoints', 'bitlocker'): ['bitlocker'], ('endpoints', 'updates'): ['patch', 'os'],
    ('beheerders', 'breakglass'): ['breakglass'], ('nis2-zorgplicht', 'h'): ['bitlocker'], ('nis2-zorgplicht', 'j'): ['mfa_enf', 'admins_mfa', 'dmarc'],
    ('nis2-zorgplicht', 'i'): ['inactief', 'gasten', 'admin_apart', 'intune'], ('nis2-zorgplicht', 'e'): ['os', 'patch'], ('nis2-zorgplicht', 'b'): ['ual', 'mbaudit'],
    ('nen-gegevens', 'classificatie'): [], ('oplevering', 'baseline'): [],
}


def _jn_uit(checks: list[dict]) -> dict | None:
    if not checks or any(c['status'] == 'unknown' for c in checks):
        return None
    st = 'ja' if all(c['status'] == 'ok' for c in checks) else 'nee' if all(c['status'] == 'err' for c in checks) else 'deels'
    return {'s': st, 't': '; '.join(f"{c['title']}: {c.get('text') or STATUS_NL.get(c['status'], '')}"[:140] for c in checks)}


def voorstel_waarden(sk: str, d: dict, contacten: list[dict], apparaten: int | None) -> dict:
    """Puur rekenwerk: {veld: (waarde, bron)} voor velden die nog leeg zijn."""
    s = SETS.get(sk)
    if not s:
        return {}
    a = d['info'].get(sk) or {}
    m = d['metingen'][-1] if d['metingen'] else None
    per = {x['key']: x for x in (m or {}).get('checks') or []}
    uit = {}
    for v in s['fields']:
        if _gevuld(v, a.get(v['k'])):
            continue
        keys = VOORSTEL_METING.get((sk, v['k']))
        if v['t'] == 'jn' and keys and m:
            w = _jn_uit([per[k] for k in keys if k in per])
            if w:
                uit[v['k']] = (w, f"meting {m['at'][:10]}")
        if sk == 'intake' and v['k'] == 'contact' and contacten:
            c0 = contacten[0]
            uit[v['k']] = (f"{c0['name']}{' (' + c0['title'] + ')' if c0.get('title') else ''}", 'Autotask (primaire contactpersoon)')
        if sk in ('intake', 'm365', 'endpoints') and v['k'] in ('werkplekken', 'beheerd', 'aantal') and apparaten:
            uit[v['k']] = (str(apparaten) if v['k'] != 'aantal' else f'{apparaten} / {apparaten}', 'Datto RMM (apparaten van de klant)')
        if sk == 'procedures' and v['k'] == 'contacten' and contacten:
            uit[v['k']] = ([{'Rol': c.get('title') or 'Contactpersoon', 'Naam of functie': c['name'], 'Bereikbaar': c.get('email') or ''} for c in contacten[:4]],
                           'Autotask (contactpersonen)')
    return uit


@api('pr.info.voorstel')
def pr_info_voorstel(c: Ctx, b: dict) -> dict:
    """{projectId, set, companyId, company}: voorstel voor lege velden uit de meting, Autotask en Datto RMM. Slaat niets op."""
    _zet_auth(c)
    pid = int(b['projectId'])
    d = lees(pid)
    contacten, apparaten = [], None
    try:
        from .h_projectklant import _contacten
        contacten = _contacten(b.get('companyId'))
    except Exception as e:  # noqa: BLE001
        log.info('Voorstel lijst: contactpersonen %s', e)
    if b.get('set') in ('intake', 'm365', 'endpoints'):
        try:
            from .context import API
            r = API['rmm.siteapparaten'](c, {'companyId': b.get('companyId'), 'companyName': b.get('company')})
            lijst = r.get('devices') if isinstance(r, dict) else r
            apparaten = len([x for x in lijst or [] if not re.search(r'server|network|printer', str(x.get('os') or ''), re.I)]) or None
        except Exception as e:  # noqa: BLE001
            log.info('Voorstel lijst: Datto RMM %s', e)
    w = voorstel_waarden(str(b.get('set') or ''), d, contacten, apparaten)
    return {'values': {k: v for k, (v, _) in w.items()}, 'sources': {k: bron for k, (_, bron) in w.items()}}


def _schoon_waarde(veld: dict, w):
    if veld['t'] == 'tabel':
        rijen = []
        for r in (w or [])[:200]:
            if isinstance(r, dict):
                rij = {str(k)[:60]: str(v or '')[:500] for k, v in r.items() if str(k) in (veld.get('cols') or [])}
                if any(x.strip() for x in rij.values()):
                    rijen.append(rij)
        return rijen
    if veld['t'] == 'jn':
        w = w if isinstance(w, dict) else {}
        s = str(w.get('s') or '')
        return {'s': s if s in JN else '', 't': str(w.get('t') or '')[:2000]}
    return str(w if w is not None else '')[:6000].strip()


@api('pr.info.zet')
def pr_info_zet(c: Ctx, b: dict) -> dict:
    """{projectId, set, values: {veld: waarde}}: antwoorden opslaan (vers lezen, alleen de gegeven velden)."""
    from . import h_autotask as A
    _zet_auth(c)
    pid, sk = int(b['projectId']), str(b.get('set') or '')
    s = SETS.get(sk)
    if not s:
        raise ApiFout('Onbekende lijst.')
    velden = {v['k']: v for v in s['fields']}
    try:
        wie = A._ik(A._at()).get('name') or ''
    except Exception:  # noqa: BLE001
        wie = ''
    nu = datetime.now().strftime('%d-%m-%Y %H:%M')

    def doe(d):
        a = d['info'].setdefault(sk, {})
        w = d['wie'].setdefault(sk, {})
        gewijzigd = []
        for k, waarde in (b.get('values') or {}).items():
            if k not in velden:
                continue
            nieuw = _schoon_waarde(velden[k], waarde)
            if a.get(k) != nieuw:
                a[k] = nieuw
                w[k] = [wie, nu]
                gewijzigd.append(velden[k]['l'])
        return d, a, w, gewijzigd
    d, a, w, gewijzigd = wijzig(pid, doe)
    if gewijzigd:
        c.L(f"Project {pid}, {s['title']}: {', '.join(gewijzigd)[:300]} bijgewerkt.")
        try:
            from .h_documentatie import plan
            plan(pid, 'informatie bijgewerkt')
        except Exception:  # noqa: BLE001 - documentatie mag opslaan nooit hinderen
            pass
    return {'changed': len(gewijzigd), 'progress': voortgang(d['info'], sk), 'answers': a, 'who': w}


@api('pr.info.lijst')
def pr_info_lijst(c: Ctx, b: dict) -> dict:
    """{projectId, set}: een extra lijst aan het project toevoegen (leeg)."""
    _zet_auth(c)
    pid, sk = int(b['projectId']), str(b.get('set') or '')
    if sk not in SETS:
        raise ApiFout('Onbekende lijst.')

    def doe(d):
        d['info'].setdefault(sk, {})
        d['nvt'] = [k for k in d['nvt'] if k != sk]
    wijzig(pid, doe)
    return {}


@api('pr.info.weg')
def pr_info_weg(c: Ctx, b: dict) -> dict:
    """{projectId, set}: lijst is niet van toepassing bij deze klant. Verdwijnt uit het project, telt niet meer als open punt en gaat niet
    naar IT Glue. Al ingevulde antwoorden blijven bewaard (terug via '+ Lijst toevoegen')."""
    _zet_auth(c)
    pid, sk = int(b['projectId']), str(b.get('set') or '')
    if sk not in SETS:
        raise ApiFout('Onbekende lijst.')

    def doe(d):
        if sk not in d['nvt']:
            d['nvt'].append(sk)
        if not any(v for v in (d['info'].get(sk) or {}).values()):
            d['info'].pop(sk, None)
    wijzig(pid, doe)
    c.L(f"Project {pid}: lijst '{SETS[sk]['title']}' niet van toepassing.")
    try:
        from .h_documentatie import plan
        plan(pid, 'lijst niet van toepassing')
    except Exception:  # noqa: BLE001
        pass
    return {}


def _meet(c: Ctx, profiel: str, company_id, bedrijf: str) -> tuple[dict, dict, str]:
    """Meting uitvoeren in de tenant van de klant: (rapport, feiten, tenantnaam). De testmodus vervangt dit."""
    from . import h_readiness as R
    from .context import Ctx as _Ctx
    from .h_automatisering import _klant_openen
    from .h_omgevingen import tenant_van
    k = tenant_van(c.staat, company_id, bedrijf)
    if not k:
        raise ApiFout(f'{bedrijf or "Deze klant"} staat niet in Microsoft 365 beheer (geen GDAP-relatie of niet gekoppeld). Koppel de tenant eerst aan het bedrijf.')
    if k.get('access') is False:
        raise ApiFout(f"Geen toegang tot Microsoft 365 van {k.get('name')} (GDAP). Regel eerst de toegang.")
    t = _klant_openen(c.staat, k['id'], k.get('name') or bedrijf)
    cx = _Ctx(c.staat, f'pr.meting:{profiel}', t.id)
    t.weg('readiness-feiten', 'compliance-gebruikers', 'compliance-apparaten')
    r = R._rapport(cx, profiel)
    f = t.cache('readiness-feiten', lambda: R._feiten(cx), R.VERS)
    return r, f or {}, k.get('name') or bedrijf


def _domeinen_uit(f: dict) -> list[dict]:
    """Domeinen met SPF/DKIM/DMARC uit de feiten van de meting."""
    mail = f.get('mail') or {}
    dkim = {str(x.get('Domain') or '').lower(): x.get('Enabled') for x in ((f.get('exo') or {}).get('dkim') or []) if isinstance(x, dict)}
    uit = []
    for dom, r in mail.items():
        r = r or {}
        spf = next((x for x in r.get('spf') or [] if 'v=spf1' in str(x).lower()), '')
        dmarc = next((x for x in r.get('dmarc') or [] if 'v=dmarc1' in str(x).lower()), '')
        p = re.search(r'\bp=(\w+)', dmarc or '', re.I)
        uit.append({'Domein': dom, 'SPF': ('aanwezig' + (' (-all)' if '-all' in spf else ' (~all)' if '~all' in spf else '')) if spf else 'ontbreekt',
                    'DKIM': 'aan' if dkim.get(dom.lower()) else ('uit' if dom.lower() in dkim else 'onbekend'), 'DMARC-beleid': p.group(1).lower() if p else 'geen'})
    return uit


@api('pr.meting')
def pr_meting(c: Ctx, b: dict) -> dict:
    """{projectId, profile: 'nen'|'nis2', companyId, company}: technische meting in Microsoft 365 vastleggen als momentopname (bewijs)."""
    from . import h_autotask as A
    _zet_auth(c)
    pid = int(b['projectId'])
    profiel = str(b.get('profile') or 'nen')
    if profiel not in METINGEN:
        raise ApiFout('Onbekende meting.')
    r, f, tenant = _meet(c, profiel, b.get('companyId'), str(b.get('company') or ''))
    try:
        wie = A._ik(A._at()).get('name') or ''
    except Exception:  # noqa: BLE001
        wie = ''
    snap = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': wie, 'profile': profiel, 'name': METINGEN[profiel], 'tenant': tenant, 'score': r.get('score'),
            'categories': r.get('categories') or [],
            'checks': [{'key': x['key'], 'title': x['title'], 'status': x['status'], 'text': str(x.get('text') or '')[:300], 'ref': x.get('ref') or '', 'category': x['category']}
                       for x in r.get('checks') or []],
            'errors': list((r.get('errors') or {}).keys())}
    doms = _domeinen_uit(f)

    def doe(d):
        d['metingen'] = (d['metingen'] + [snap])[-8:]
        if doms:   # domeinentabel aanvullen: nieuwe domeinen erbij, gemeten kolommen bijwerken, wat iemand zelf invulde blijft
            a = d['info'].setdefault('mail', {})
            rijen = a.get('domeinen') or []
            bekend = {str(x.get('Domein') or '').lower(): x for x in rijen}
            for x in doms:
                rij = bekend.get(x['Domein'].lower())
                if rij is None:
                    rijen.append({**x, 'Verstuurt mail': ''})
                else:
                    rij.update({k: v for k, v in x.items() if k != 'Domein'})
            a['domeinen'] = rijen
            d['wie'].setdefault('mail', {})['domeinen'] = [f'{wie} (meting)', snap['at']]
    wijzig(pid, doe)
    goed = sum(1 for x in snap['checks'] if x['status'] == 'ok')
    c.L(f"{METINGEN[profiel]} vastgelegd voor project {pid} ({tenant}): score {snap['score']}%, {goed} van {len(snap['checks'])} controles in orde.")
    try:
        from .h_documentatie import plan
        plan(pid, 'meting')
    except Exception:  # noqa: BLE001
        pass
    return {'measurement': snap, 'domains': len(doms)}


# ---------------------------------------------------------------- voor de documentatie in IT Glue
STATUS_NL = {'ok': 'in orde', 'warn': 'aandacht', 'err': 'actie nodig', 'unknown': 'onbekend'}
JN_NL = {'ja': 'Ja', 'deels': 'Deels', 'nee': 'Nee', 'nvt': 'N.v.t.'}


def _waarde_tekst(veld: dict, w) -> list[str]:
    if veld['t'] == 'tabel':
        cols = veld.get('cols') or []
        return [f"- {' | '.join(str(r.get(k) or '-') for k in cols)}" for r in (w or [])] or ['- (leeg)']
    if veld['t'] == 'jn':
        w = w or {}
        return [f"{JN_NL.get(w.get('s'), 'nog niet ingevuld')}{(': ' + w['t']) if w.get('t') else ''}"]
    return [str(w).strip() or 'nog niet ingevuld']


def feitendocument(naam: str, klant: str, d: dict, sets: list[str]) -> str:
    """Verzamelde informatie en metingen als document (zonder AI: precies wat er is ingevuld en gemeten)."""
    r = [f'# {naam}', f'Klant: {klant}', 'Dit document bevat letterlijk de verzamelde informatie en de technische metingen uit het project. '
         'Het wordt bij elke wijziging bijgewerkt.', '']
    for sk in sets:
        s = SETS.get(sk)
        if not s:
            continue
        a, wie = d['info'].get(sk) or {}, d['wie'].get(sk) or {}
        v = voortgang(d['info'], sk)
        r.append(f"# {s['title']} ({v['done']}/{v['total']} ingevuld)")
        for veld in s['fields']:
            w = a.get(veld['k'])
            regels = _waarde_tekst(veld, w) if _gevuld(veld, w) else ['nog niet ingevuld']
            door = f" ({wie[veld['k']][0]}, {wie[veld['k']][1]})" if wie.get(veld['k']) and wie[veld['k']][0] else ''
            if veld['t'] == 'tabel':
                r.append(f"## {veld['l']}{door}")
                if _gevuld(veld, w):
                    r.append(f"Kolommen: {' | '.join(veld.get('cols') or [])}")
                r += regels
            else:
                r.append(f"- {veld['l']}: {regels[0]}{door}")
        r.append('')
    r += extra_hoofdstukken(d)
    for m in d['metingen'][-3:][::-1]:
        r.append(f"# {m['name']} {m['at']} ({m.get('tenant') or ''}): score {m.get('score')}%")
        for x in m['checks']:
            r.append(f"- {x['title']}{(' (' + x['ref'] + ')') if x.get('ref') else ''}: {STATUS_NL.get(x['status'], x['status'])}. {x['text']}")
        r.append('')
    return '\n'.join(r)


def extra_hoofdstukken(d: dict, auditd: dict | None = None) -> list[str]:
    """v2.143: auditdossier per onderdeel, planning met akkoord, labelplan en communicatie met de klant (alles terug te vinden in IT Glue)."""
    r = []
    if auditd:
        r.append(f"# {auditd['name']}: {auditd['complete']} van {auditd['total']} onderdelen compleet")
        for x in auditd['parts']:
            r.append(f"## {x['title']} ({x['norm']}): {x['state']}, {x['pct']}%")
            r += [f"- {v['title']}: {v['text'] or STATUS_NL.get(v['status'], '')}" for v in x['questions']]
            r += [f"- Gemeten: {c_['title']}: {STATUS_NL.get(c_['status'], c_['status'])}" for c_ in x['checks']]
            r += [f"- Taak: {t['title']} ({'afgerond' if t['done'] else 'open'})" for t in x['tasks']]
            r += [f"- Bewijs: {e['text']} ({e.get('by') or ''}, {e.get('at') or ''})" for e in x['evidence']]
            r += [f"- Nog aan te vullen: {m_['text']}" for m_ in x['missing']]
        r.append('')
    pl = (d.get('planning') or {}).get('versions') or []
    if pl:
        r.append('# Planning en akkoord van de klant')
        for v in pl:
            r.append(f"## Versie {v['nr']} ({v.get('at')}, door {v.get('by')}): {v.get('status')}"
                     + (f", {v.get('name')} op {v.get('answeredAt')}" if v.get('answeredAt') else ''))
            r += [f"- {f['title']}: {f['start']} t/m {f['end']}{(' - ' + f['note']) if f.get('note') else ''}" for f in v.get('phases') or []]
            if v.get('reply'):
                r.append(f"- Reactie klant: {v['reply']}")
        r.append('')
    try:
        from .h_labelplan import tekst
        r += tekst(d.get('labels') or {})
    except Exception:  # noqa: BLE001
        pass
    comm = d.get('comm') or []
    if comm:
        r.append('# Communicatie met de klant')
        for x in comm[-60:]:
            r.append(f"- {x.get('at')} {x.get('by') or ''}{' (ontvangen)' if x.get('incoming') else ''}: {x.get('subject')}"
                     f"{' - aan ' + ', '.join(x.get('to') or []) if x.get('to') else ''}{' - bijlage ' + x['report'] if x.get('report') else ''}")
        r.append('')
    return r


def voor_doc(pid: int, naam: str, klant: str, taken: list[dict]) -> dict:
    """Voor h_documentatie: soort, verzamelde gegevens (compact voor de AI), open punten, feitendocument."""
    d = lees(pid)
    soort = soort_van(d, naam, taken)
    sets = list(KIND_SETS.get(soort) or [])
    for t in taken:
        sets += [k for k in _marks(t)['info'] if k in SETS and k not in sets]
    sets += [k for k in d['info'] if k in SETS and k not in sets]
    sets = [k for k in sets if k not in d['nvt']]
    verzameld = {}
    open_punten = []
    for sk in sets:
        s = SETS[sk]
        a = d['info'].get(sk) or {}
        verzameld[s['title']] = {v['l']: (a.get(v['k']) if _gevuld(v, a.get(v['k'])) else 'nog niet ingevuld') for v in s['fields']}
        open_punten += [f"{s['title']}: {m}" for m in voortgang(d['info'], sk)['missing']]
    metingen = [{'meting': m['name'], 'datum': m['at'], 'score': m.get('score'),
                 'controles': [f"{x['title']} ({x.get('ref') or ''}): {STATUS_NL.get(x['status'], x['status'])} - {x['text']}" for x in m['checks']]}
                for m in d['metingen'][-2:]]
    heeft = bool(sets and (any(d['info'].get(k) for k in sets) or d['metingen']))
    auditd = None
    try:
        from .h_projectkompas import audit
        tk = [{'id': t.get('id'), 'title': t.get('title') or t.get('titel') or '', 'done': bool(t.get('done') or t.get('gereed'))} for t in taken]
        auditd = audit(soort or '', d['info'], sets, d['metingen'], tk, d.get('taken') or {}, [])
    except Exception as e:  # noqa: BLE001
        log.info('Auditdossier voor IT Glue: %s', e)
    # v2.115: informatie die bij een taak is vastgelegd (elke taak van elk project) gaat altijd mee naar IT Glue
    titels = {str(t.get('id')): str(t.get('title') or t.get('titel') or '') for t in taken}
    per_taak = {titels.get(tid) or f'Taak {tid}': [f"{x.get('text')} ({x.get('by') or 'onbekend'}, {x.get('at') or ''})" for x in lijst]
                for tid, lijst in (d.get('taken') or {}).items() if lijst}
    feiten = feitendocument(naam, klant, d, sets) if heeft else ''
    extra = extra_hoofdstukken({**d, 'planning': {}, 'labels': None, 'comm': []}, auditd)   # (planning, labels en communicatie staan al in het feitendocument)
    if not heeft:
        extra = extra_hoofdstukken(d, auditd)
        heeft_extra = any(x.startswith('#') for x in extra)
        feiten = '\n'.join([f'# {naam}', f'Klant: {klant}', ''] + extra) if heeft_extra else ''
    elif auditd:
        feiten += '\n' + '\n'.join(extra)
    if per_taak:
        regels = [f'# {naam}', f'Klant: {klant}', ''] if not feiten else ['']
        regels.append('# Vastgelegd bij de taken')
        for titel, items in per_taak.items():
            regels.append(f'## {titel}')
            regels += [f'- {x}' for x in items]
        feiten = (feiten + '\n' if feiten else '') + '\n'.join(regels)
    return {'kind': soort, 'kindName': KIND_NAAM.get(soort, ''), 'sets': sets, 'verzameld': verzameld, 'open': open_punten[:60], 'metingen': metingen,
            'feiten': feiten, 'taakinfo': per_taak,
            'audit': {x['title']: {'stand': x['state'], 'pct': x['pct'], 'ontbreekt': [m_['text'] for m_ in x['missing']]} for x in auditd['parts']} if auditd else {}}
