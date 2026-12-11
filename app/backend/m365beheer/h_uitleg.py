"""Uitleg aan de klant en de medewerkers per onderdeel (v2.143).

Bij NIS2- en NEN 7510-projecten komen er maatregelen bij die medewerkers merken (MFA, labels, beheerde laptops ...). Per onderdeel staat
hier een vaste uitleg in gewone taal: wat het is, waarom, wat je merkt, wat je moet doen en wanneer je hulp vraagt. De app zoekt uit welke
onderdelen in dit project zitten en nieuw zijn voor de klant (taken + de nulmeting) en stuurt de uitleg als e-mail met PDF.

Opslag: project-werk 'uitleg' = {key: {at, by, to, audience}} (wanneer verstuurd).
`relevant()` en `stand()` zijn puur rekenwerk (testbaar).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')

# key: titel, wat, waarom, merk (wat je merkt), doe (wat moet je doen; lijst), hulp, taak (regex op taaktitels), controles (readiness-sleutels:
# al 'ok' in de nulmeting = niet nieuw), mw (raakt medewerkers direct)
ONDERDELEN = [
    {'key': 'mfa', 'title': 'Aanmelden met een tweede stap (MFA)',
     'wat': 'Naast je wachtwoord bevestig je het aanmelden met de Microsoft Authenticator-app op je telefoon.',
     'waarom': 'Een gestolen of geraden wachtwoord is de meest gebruikte manier om binnen te komen. Met de tweede stap kan iemand met alleen je wachtwoord niets.',
     'merk': 'Bij het aanmelden op een nieuw apparaat of na een tijd verschijnt een melding op je telefoon. Op je eigen werkplek vraagt het meestal weinig.',
     'doe': ['Installeer de app Microsoft Authenticator op je (werk)telefoon.', 'Meld je aan op je computer; Microsoft vraagt je dan om de app in te stellen. Volg de stappen en scan de QR-code.',
             'Keur een melding alleen goed als je zelf net aan het aanmelden bent. Krijg je een melding die je niet verwacht? Keur hem af en meld het direct.'],
     'hulp': 'Nieuwe telefoon of telefoon kwijt? Neem contact op met de servicedesk, dan zetten we het opnieuw klaar.',
     'taak': r'\bmfa\b|tweestaps|multi.?factor|authenticator', 'controles': ['mfa_reg', 'mfa_enf'], 'mw': True},
    {'key': 'legacy', 'title': 'Oude mailprogramma\'s werken niet meer',
     'wat': 'Verouderde manieren van aanmelden (zoals POP, IMAP en oude mailapps) worden geblokkeerd.',
     'waarom': 'Die oude methoden kennen geen tweede stap en worden veel misbruikt om wachtwoorden te proberen.',
     'merk': 'Gebruik je Outlook, de Outlook-app of de Mail-app van Apple/Android met een Microsoft-account, dan merk je niets. Een oud programma of een scanner die mailt kan stoppen.',
     'doe': ['Gebruik Outlook (computer, web of app) voor je werkmail.', 'Werkt een printer/scanner of ander apparaat dat mail verstuurt niet meer? Meld het, dan regelen we een veilige oplossing.'],
     'hulp': 'Lukt het verbinden met je mail niet meer? Neem contact op met de servicedesk.',
     'taak': r'oude aanmeld|legacy|basic auth|verouderde', 'controles': ['legacy'], 'mw': True},
    {'key': 'apps', 'title': 'Apps koppelen aan je werkaccount via de servicedesk',
     'wat': 'Je kunt niet meer zelf een app of website toestemming geven om bij je werkmail of bestanden te komen ("Aanmelden met Microsoft").',
     'waarom': 'Kwaadwillende apps vragen vaak zo\'n toestemming en kunnen dan stilletjes je mail lezen. Nu bekijkt de servicedesk eerst of een app veilig is.',
     'merk': 'Bij een nieuwe app zie je de melding dat er goedkeuring van een beheerder nodig is.',
     'doe': ['Vraag de app aan via de servicedesk (naam van de app en waarvoor je hem nodig hebt).'],
     'hulp': 'Meestal is een veilige app dezelfde dag geregeld.',
     'taak': r'toestemming|consent|app.?registratie|enterprise.?app', 'controles': ['consent', 'apps'], 'mw': True},
    {'key': 'extern', 'title': 'Label "Extern" bij e-mail van buiten',
     'wat': 'E-mail van buiten de organisatie krijgt in Outlook het label "Extern".',
     'waarom': 'Oplichters doen zich vaak voor als een collega of de directie. Het label laat direct zien dat een bericht van buiten komt.',
     'merk': 'Bovenaan mails van buiten staat "Extern".',
     'doe': ['Wees extra alert bij een mail met "Extern" die zich voordoet als een collega, of vraagt om te betalen, in te loggen of een bijlage te openen.', 'Twijfel je? Bel de afzender via een bekend nummer.'],
     'hulp': 'Verdachte mail? Stuur hem door naar de servicedesk of gebruik de knop "Rapporteren" in Outlook.',
     'taak': r'extern.{0,12}(markeren|label|tag)|externe afzender', 'controles': ['extern'], 'mw': True},
    {'key': 'forward', 'title': 'Automatisch doorsturen naar privé-adressen werkt niet meer',
     'wat': 'Werkmail kan niet meer automatisch worden doorgestuurd naar een adres buiten de organisatie (bijv. Gmail).',
     'waarom': 'Zo kan werkinformatie (en patiënt- of klantgegevens) niet ongemerkt naar buiten lekken, ook niet als een account is overgenomen.',
     'merk': 'Een bestaande doorstuurregel naar een privé-adres stopt.',
     'doe': ['Lees je werkmail in Outlook of de Outlook-app op je telefoon.', 'Moet mail echt naar een externe partij? Vraag het aan via de servicedesk.'],
     'hulp': 'Neem contact op met de servicedesk als je mail mist.',
     'taak': r'doorsturen|forward', 'controles': ['forward'], 'mw': True},
    {'key': 'bijlagen', 'title': 'Gevaarlijke bijlagen worden tegengehouden',
     'wat': 'Bijlagen die vaak gebruikt worden om computers te besmetten (zoals .exe, .js en .iso) worden niet meer afgeleverd.',
     'waarom': 'Dit soort bestanden zijn een veelgebruikte manier om ransomware binnen te halen.',
     'merk': 'Je ontvangt zo\'n bijlage niet; de afzender kan een melding krijgen.',
     'doe': ['Verwacht je een programma of installatiebestand van een leverancier? Vraag om een downloadlink en meld het bij de servicedesk.'],
     'hulp': 'De servicedesk kan een tegengehouden bericht controleren.',
     'taak': r'bijlage|attachment|antimalware', 'controles': ['bijlagen'], 'mw': True},
    {'key': 'delen', 'title': 'Bestanden delen met externen: alleen met aanmelden',
     'wat': 'Links voor "Iedereen met de link" bestaan niet meer. Je deelt bestanden met specifieke personen; externen melden zich aan of krijgen een code.',
     'waarom': 'Een link die iedereen kan openen kan worden doorgestuurd of uitlekken. Nu weet je altijd wie er bij een bestand kan.',
     'merk': 'Bij "Delen" in OneDrive, SharePoint of Teams kies je personen. Een externe ontvanger krijgt een mail met een code of meldt zich aan.',
     'doe': ['Deel met de naam of het e-mailadres van de persoon.', 'Oude "Iedereen"-links werken niet meer: deel het bestand opnieuw met de juiste personen.'],
     'hulp': 'Lukt het een externe partij niet om een bestand te openen? Neem contact op met de servicedesk.',
     'taak': r'delen|sharing|deellink|anonieme link', 'controles': ['sp', 'od', 'linktype'], 'mw': True},
    {'key': 'labels', 'title': 'Gevoeligheidslabels op documenten en e-mail',
     'wat': 'Documenten en e-mails krijgen een label dat aangeeft hoe gevoelig de inhoud is; sommige labels versleutelen het bestand.',
     'waarom': 'De bescherming gaat mee met het bestand, ook als het gedeeld of gedownload wordt.',
     'merk': 'In Outlook en Office staat de knop "Gevoeligheid". Een nieuw document kan een standaardlabel hebben.',
     'doe': ['Kies bij gevoelige informatie het juiste label (zie de aparte instructie "Welk label kies ik?").', 'Twijfel je? Kies het zwaardere label.'],
     'hulp': 'Vragen over labels? Neem contact op met de servicedesk.',
     'taak': r'gevoeligheidslabel|sensitivity|labels?\b', 'controles': ['labels'], 'mw': True},
    {'key': 'intune', 'title': 'Je laptop wordt beheerd door de organisatie',
     'wat': 'Werklaptops worden centraal beheerd (Microsoft Intune): instellingen, updates en beveiliging worden automatisch geregeld.',
     'waarom': 'Zo is elke werkplek op dezelfde, veilige manier ingericht en kan een verloren laptop op afstand worden gewist.',
     'merk': 'Er kunnen instellingen vastliggen en apps vanzelf verschijnen. Persoonlijke bestanden worden niet bekeken.',
     'doe': ['Laat de laptop af en toe aan staan en verbonden met internet, zodat instellingen en updates binnenkomen.', 'Laptop kwijt of gestolen? Meld het direct.'],
     'hulp': 'Werkt iets niet meer na een wijziging? Neem contact op met de servicedesk.',
     'taak': r'intune|autopilot|inschrijv|standaardinrichting|compliance.?beleid|configuratieprofiel', 'controles': ['intune', 'cpol'], 'mw': True},
    {'key': 'telefoon', 'title': 'Werkmail op je telefoon: beveiligd met de Outlook-app',
     'wat': 'Werkmail en -bestanden op je telefoon gebruik je via de Microsoft-apps (Outlook, Teams, OneDrive), met een pincode op de telefoon.',
     'waarom': 'Raakt je telefoon kwijt, dan kunnen alleen de werkgegevens op afstand worden gewist; je eigen foto\'s en apps blijven staan.',
     'merk': 'De ingebouwde mail-app werkt niet meer voor werkmail; de Outlook-app vraagt soms om je pincode.',
     'doe': ['Installeer Outlook (en zo nodig Teams en OneDrive) en meld je aan met je werkaccount.', 'Zet een pincode of vingerafdruk op je telefoon.'],
     'hulp': 'Hulp nodig bij het instellen? Neem contact op met de servicedesk.',
     'taak': r'mobiel|telefoon|app.?beveiliging|\bmam\b|app protection', 'controles': [], 'mw': True},
    {'key': 'bitlocker', 'title': 'Versleutelde harde schijf (BitLocker)',
     'wat': 'De schijf van je laptop wordt versleuteld.',
     'waarom': 'Bij verlies of diefstal kan niemand de gegevens op de laptop lezen.',
     'merk': 'Meestal niets. Soms vraagt de laptop na een grote wijziging om een herstelsleutel.',
     'doe': ['Vraagt je laptop om een herstelsleutel? Bel de servicedesk; wij hebben de sleutel veilig bewaard.'],
     'hulp': 'Geef een herstelsleutel nooit aan iemand die je zelf belt of mailt.',
     'taak': r'bitlocker|versleutel', 'controles': ['bitlocker'], 'mw': True},
    {'key': 'hello', 'title': 'Aanmelden met pincode of gezicht (Windows Hello)',
     'wat': 'Je meldt je op je laptop aan met een pincode, vingerafdruk of gezichtsherkenning.',
     'waarom': 'Snel én veilig: de pincode werkt alleen op dit apparaat en telt als sterke aanmelding.',
     'merk': 'Bij de eerste aanmelding vraagt Windows om een pincode in te stellen.',
     'doe': ['Kies een pincode van minimaal 6 cijfers die je niet elders gebruikt.'],
     'hulp': 'Pincode vergeten? Kies "Ik ben mijn pincode vergeten" of bel de servicedesk.',
     'taak': r'windows hello|hello for business', 'controles': [], 'mw': True},
    {'key': 'updates', 'title': 'Automatische updates en herstarten',
     'wat': 'Windows, Office en apps worden automatisch bijgewerkt.',
     'waarom': 'De meeste aanvallen misbruiken bekende lekken waarvoor al een update is.',
     'merk': 'Soms vraagt de laptop om te herstarten; na een paar dagen gebeurt dat automatisch buiten werktijd.',
     'doe': ['Herstart je laptop als daarom gevraagd wordt (bijvoorbeeld aan het eind van de dag).', 'Sla je werk op voordat je naar huis gaat.'],
     'hulp': 'Lukt een update niet? Neem contact op met de servicedesk.',
     'taak': r'windows.?update|\bupdates?\b|patchbeleid|patch ?management|patchen van (werkplek|computer|server)', 'controles': ['patch', 'os'], 'mw': True},
    {'key': 'edr', 'title': 'Beveiliging op je computer (EDR)',
     'wat': 'Op elke computer draait beveiligingssoftware die verdacht gedrag herkent en zo nodig de computer isoleert.',
     'waarom': 'Zo wordt een aanval (bijv. ransomware) vroeg gestopt, voordat bestanden of het netwerk geraakt worden.',
     'merk': 'Meestal niets. Bij een ernstige melding kan de servicedesk contact opnemen of de computer tijdelijk van het netwerk halen.',
     'doe': ['Zet de beveiliging nooit uit.', 'Krijg je een melding of doet de computer vreemd? Meld het direct.'],
     'hulp': 'Neem bij twijfel altijd contact op met de servicedesk.',
     'taak': r'\bedr\b|antivirus|endpoint', 'controles': [], 'mw': True},
    {'key': 'phishing', 'title': 'Training en oefenmails over phishing',
     'wat': 'Medewerkers krijgen korte online trainingen en af en toe een oefenmail die lijkt op een echte phishingmail.',
     'waarom': 'Mensen zijn de belangrijkste verdediging. Oefenen maakt het herkennen van nep-mails makkelijker.',
     'merk': 'Je ontvangt een uitnodiging voor een korte training en soms een oefenmail.',
     'doe': ['Rond de training af als je de uitnodiging krijgt (meestal 5 tot 10 minuten).', 'Klik je op een oefenmail? Geen probleem: je krijgt direct uitleg.'],
     'hulp': 'Vragen over de training? Neem contact op met de servicedesk.',
     'taak': r'phishing|bewustwording|awareness|bullphish|training', 'controles': [], 'mw': True},
    {'key': 'melden', 'title': 'Beveiligingsincidenten direct melden',
     'wat': 'Iets verdachts (een vreemde mail waarop je klikte, een verloren laptop, een melding die je niet verwacht) meld je direct.',
     'waarom': 'De organisatie moet ernstige incidenten snel melden aan de toezichthouder (NIS2: binnen 24 uur) en schade beperken. Hoe eerder we het weten, hoe beter.',
     'merk': 'Niets, zolang er niets gebeurt.',
     'doe': ['Meld het direct bij de servicedesk, ook als je twijfelt of zelf iets fout deed. Je krijgt geen verwijt.', 'Zet niets uit en wis niets; laat de computer aan.'],
     'hulp': 'Buiten werktijd? Gebruik het spoednummer van de servicedesk.',
     'taak': r'incident|meldplicht|meldprocedure|datalek', 'controles': [], 'mw': True},
    {'key': 'backup', 'title': 'Back-up van Microsoft 365',
     'wat': 'Mail, OneDrive, SharePoint en Teams worden dagelijks apart geback-upt.',
     'waarom': 'Bij per ongeluk verwijderen, ransomware of een fout kunnen we bestanden en mail terugzetten.',
     'merk': 'Niets.',
     'doe': ['Iets kwijt? Meld het zo snel mogelijk, met de naam en de plek van het bestand of de mail.'],
     'hulp': 'Neem contact op met de servicedesk voor het terugzetten.',
     'taak': r'back.?up|saas protection', 'controles': [], 'mw': False},
    {'key': 'logging', 'title': 'Vastleggen van activiteiten (logging)',
     'wat': 'Aanmeldingen en belangrijke handelingen in Microsoft 365 worden vastgelegd.',
     'waarom': 'De norm vraagt dat te kunnen nagaan wie wat deed, bijvoorbeeld na een incident. Het wordt niet gebruikt om je werk te volgen.',
     'merk': 'Niets.',
     'doe': ['Niets.'],
     'hulp': 'Vragen hierover kun je stellen aan je leidinggevende of de servicedesk.',
     'taak': r'audit.?log|logging|postvak.?audit', 'controles': ['ual', 'mbaudit'], 'mw': False},
    # v2.143: netwerkprojecten (UniFi)
    {'key': 'overstap', 'title': 'Overstap naar het nieuwe netwerk',
     'wat': 'Het netwerk op kantoor wordt vervangen door nieuwe apparatuur: een nieuwe router met firewall en, waar dat bij het project hoort, nieuwe switches en wifi.',
     'waarom': 'Een snel, stabiel en veilig netwerk dat centraal wordt bewaakt, zodat storingen snel worden gezien en opgelost.',
     'merk': 'Tijdens het overzetten is het internet korte tijd niet beschikbaar. Daarna werkt alles zoals voorheen, alleen sneller en stabieler.',
     'doe': ['Sla je werk op en sluit je programma\'s af voor het afgesproken moment van overstappen.', 'Start na de overstap je computer een keer opnieuw op.',
             'Werkt er daarna iets niet (printen, een gedeelde map, een programma)? Meld het direct bij de servicedesk.'],
     'hulp': 'Neem contact op met de servicedesk; wij zijn op de dag van de overstap extra bereikbaar.',
     'taak': r'internet overzetten|router plaatsen', 'controles': [], 'mw': True},
    {'key': 'wifi', 'title': 'Nieuwe wifi op kantoor',
     'wat': 'Er komt nieuwe wifi met access points in het hele pand, met een apart gastnetwerk voor bezoekers.',
     'waarom': 'Goede dekking in elke ruimte en gasten kunnen niet bij bestanden of printers van kantoor.',
     'merk': 'De wifi heeft een nieuwe naam en een nieuw wachtwoord. Lopend van ruimte naar ruimte blijft de verbinding behouden.',
     'doe': ['Verbind je laptop en telefoon een keer met de nieuwe wifi van kantoor (naam en wachtwoord krijg je van je leidinggevende of de servicedesk).',
             'Verwijder de oude wifi uit je lijst met netwerken.', 'Geef bezoekers het gastnetwerk, nooit het wachtwoord van de kantoorwifi.'],
     'hulp': 'Lukt verbinden niet, of is het signaal ergens slecht? Meld het bij de servicedesk met de plek in het pand.',
     'taak': r'access point|wifi-netwerk|wifi-dekking', 'controles': [], 'mw': True},
    {'key': 'gastnetwerk', 'title': 'Gescheiden netwerken',
     'wat': 'Kantoor, gasten en apparaten (zoals printers, camera\'s en telefonie) hebben elk een eigen netwerk.',
     'waarom': 'Gaat er op één netwerk iets mis, bijvoorbeeld een besmet apparaat van een bezoeker, dan blijft de rest veilig.',
     'merk': 'Niets, zolang je zakelijke apparaten op het kantoornetwerk gebruikt.',
     'doe': ['Sluit geen eigen apparaten (zoals een eigen router of slimme apparaten) aan op het kantoornetwerk zonder overleg met de servicedesk.'],
     'hulp': 'Wil je een nieuw apparaat aansluiten? Vraag het aan de servicedesk.',
     'taak': r'netwerken en firewallregels|gescheiden netwerk|vlan', 'controles': [], 'mw': True},
]
NETWERK = {'overstap', 'wifi', 'gastnetwerk'}
PER_KEY = {x['key']: x for x in ONDERDELEN}


def _ok_in_nulmeting(st: dict, controles: list[str]) -> bool:
    """Was dit al in orde bij de eerste meting? Dan is het niet nieuw voor de klant."""
    m = (st.get('metingen') or [None])[0]
    if not m or not controles:
        return False
    per = {x['key']: x['status'] for x in m.get('checks') or []}
    gevonden = [per[k] for k in controles if k in per]
    return bool(gevonden) and all(s == 'ok' for s in gevonden)


def relevant(taken: list[dict], st: dict) -> list[dict]:
    """Onderdelen die in dit project zitten (taaktitel past), met nieuw/al verstuurd."""
    titels = ' \n '.join(str(t.get('title') or '') for t in taken or []).lower()
    verstuurd = st.get('uitleg') or {}
    uit = []
    for o in ONDERDELEN:
        if not re.search(o['taak'], titels, re.I):
            continue
        uit.append({'key': o['key'], 'title': o['title'], 'mw': o['mw'], 'new': not _ok_in_nulmeting(st, o['controles']), 'sent': verstuurd.get(o['key'])})
    return uit


def stand(taken: list[dict], st: dict, intern: bool) -> dict | None:
    """Stap voor het kompas: zijn de medewerkers geïnformeerd over wat nieuw is?"""
    if intern:
        return None
    r = [x for x in relevant(taken, st) if x['new']]
    if not r:
        return None
    open_ = [x for x in r if not x['sent']]
    if not open_:
        return {'state': 'ok', 'text': f"Uitleg over alle {len(r)} nieuwe onderdelen is verstuurd.", 'detail': []}
    return {'state': 'open', 'text': f"{len(open_)} nieuwe onderdelen raken de medewerkers van de klant. Stuur een korte uitleg: wat het is, wat ze merken en wat ze moeten doen.",
            'detail': [x['title'] for x in open_[:8]]}


def tekst(keys: list[str]) -> str:
    """Platte tekst (voor de e-mail en IT Glue)."""
    r = []
    for k in keys:
        o = PER_KEY.get(k)
        if not o:
            continue
        r += [o['title'].upper(), f"Wat is het? {o['wat']}", f"Waarom? {o['waarom']}", f"Wat merk je? {o['merk']}", 'Wat moet je doen?']
        r += [f'- {d}' for d in o['doe']] + [f"Hulp: {o['hulp']}", '']
    return '\n'.join(r).strip()


def maak_pdf(keys: list[str], project: dict, publiek: str, door: dict) -> tuple[bytes, str]:
    from fpdf import FPDF

    from .h_projectklant import _justdata, _lang
    from .h_rapport import CYAAN, GRIJS, LEI, MAP, NAVY
    licht, rand = (244, 247, 250), (214, 222, 232)
    j = _justdata()
    L, R = 16, 194
    W = R - L
    klant = project.get('company') or ''
    voor_mw = publiek != 'klant'
    onderdelen = [PER_KEY[k] for k in keys if k in PER_KEY]
    titel = ('Wat verandert er voor jou?' if voor_mw else 'Het nieuwe netwerk: wat betekent het voor uw organisatie?'
             if onderdelen and all(o['key'] in NETWERK for o in onderdelen) else 'Nieuwe maatregelen: wat betekent het voor uw organisatie?')
    if not onderdelen:
        raise ApiFout('Kies minstens één onderdeel.')

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            self.cell(W * 0.75, 4, f"{j.get('handelsnaam') or j.get('naam') or 'Justdata'}  ·  {titel}  ·  {klant}")
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(L, 18, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f'{titel} - {klant}')
    p.add_page()

    def ruimte(n):
        if p.get_y() + n > p.h - 22:
            p.add_page()

    p.image(str(MAP / 'logo.png'), x=L, y=12, h=11)
    p.set_font('Lato', '', 8.5)
    p.set_text_color(*GRIJS)
    p.set_xy(100, 14)
    p.cell(R - 100, 4, _lang(datetime.now().strftime('%Y-%m-%d')), align='R')
    p.set_y(32)
    p.set_font('Lato', 'B', 9)
    p.set_text_color(*CYAAN)
    p.cell(W, 5, 'UITLEG VOOR MEDEWERKERS' if voor_mw else 'UITLEG VOOR DE ORGANISATIE', new_x='LMARGIN', new_y='NEXT')
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    p.multi_cell(W, 9.5, titel, new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 10.5)
    p.set_text_color(*LEI)
    p.cell(W, 6, klant, new_x='LMARGIN', new_y='NEXT')
    p.ln(3)
    p.set_font('Lato', '', 9.6)
    netwerk = all(o['key'] in NETWERK for o in onderdelen)
    intro = ('Ons netwerk op kantoor wordt vernieuwd. Hieronder lees je per onderdeel wat er verandert, waarom, wat je ervan merkt en wat je moet doen. '
             'Het kost je weinig tijd en zo werkt alles meteen goed.' if netwerk and voor_mw else
             'Uw netwerk wordt vernieuwd. Per onderdeel staat wat het is, waarom het gebeurt, wat uw medewerkers ervan merken en wat er van hen verwacht wordt. '
             'U kunt dit document ook doorsturen aan uw medewerkers.' if netwerk else
             'Om de informatie van onze organisatie en van de mensen voor wie we werken goed te beschermen, voeren we een aantal maatregelen in. Hieronder lees je per '
             'onderdeel wat het is, waarom we het doen, wat je ervan merkt en wat je moet doen. Het kost je weinig tijd en het maakt veel verschil.'
             if voor_mw else
             'Voor het voldoen aan de eisen van NIS2 en NEN 7510 worden de volgende maatregelen ingericht. Per onderdeel staat wat het is, waarom het nodig is, '
             'wat uw medewerkers ervan merken en wat er van hen verwacht wordt. U kunt dit document ook doorsturen aan uw medewerkers.')
    p.multi_cell(W, 5, intro, new_x='LMARGIN', new_y='NEXT')
    p.ln(2)
    # in het kort
    p.set_font('Lato', 'B', 9.6)
    p.set_text_color(*NAVY)
    p.cell(W, 6, 'In het kort: wat moet je doen?', new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 9.2)
    p.set_text_color(*LEI)
    for o in onderdelen:
        if o['doe'] and o['doe'] != ['Niets.']:
            p.multi_cell(W, 4.8, f"- {o['title']}: {o['doe'][0]}", new_x='LMARGIN', new_y='NEXT')
    p.ln(3)
    for o in onderdelen:
        blokken = [('Wat is het?', o['wat']), ('Waarom?', o['waarom']), ('Wat merk je?', o['merk'])]
        doe = [f'- {d}' for d in o['doe']]
        p.set_font('Lato', '', 9)
        h = 11 + sum(len(p.multi_cell(W - 14, 4.6, f'**{a}** {t}', markdown=True, dry_run=True, output='LINES')) * 4.6 for a, t in blokken) \
            + 5 + sum(len(p.multi_cell(W - 18, 4.6, d, dry_run=True, output='LINES')) * 4.6 for d in doe) \
            + len(p.multi_cell(W - 14, 4.6, o['hulp'], dry_run=True, output='LINES')) * 4.6 + 2
        ruimte(h + 3)
        y = p.get_y()
        p.set_fill_color(*licht)
        p.set_draw_color(*rand)
        p.rect(L, y, W, h, style='DF', round_corners=True, corner_radius=2)
        p.set_fill_color(*CYAAN)
        p.rect(L, y, 3, h, style='F')
        p.set_xy(L + 7, y + 2.5)
        p.set_font('LatoBlack', '', 11.5)
        p.set_text_color(*NAVY)
        p.cell(W - 14, 6, o['title'], new_x='LMARGIN', new_y='NEXT')
        for a, t in blokken:
            p.set_x(L + 7)
            p.set_text_color(*LEI)
            p.set_font('Lato', '', 9)
            p.multi_cell(W - 14, 4.6, f'**{a}** {t}', markdown=True, new_x='LMARGIN', new_y='NEXT')
        p.set_x(L + 7)
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*NAVY)
        p.cell(W - 14, 5, 'Wat moet je doen?', new_x='LMARGIN', new_y='NEXT')
        p.set_font('Lato', '', 9)
        p.set_text_color(*LEI)
        for d in doe:
            p.set_x(L + 10)
            p.multi_cell(W - 18, 4.6, d, new_x='LMARGIN', new_y='NEXT')
        p.set_x(L + 7)
        p.set_font('Lato', 'I', 9)
        p.set_text_color(*GRIJS)
        p.multi_cell(W - 14, 4.6, o['hulp'], new_x='LMARGIN', new_y='NEXT')
        p.set_y(y + h + 3)
    ruimte(20)
    p.ln(3)
    p.set_font('Lato', '', 9.2)
    p.set_text_color(*LEI)
    tel = str(j.get('servicedeskTel') or '')
    p.multi_cell(W, 5, 'Vragen of hulp nodig? Neem contact op met de servicedesk van '
                 f"{j.get('handelsnaam') or 'Justdata'}" + (f' via {tel}' if tel else '') + (f" of {door['mail']}" if door.get('mail') and not voor_mw else '') + '.',
                 new_x='LMARGIN', new_y='NEXT')
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-')[:50] or 'klant'
    return bytes(p.output()), f"{'Uitleg-medewerkers' if voor_mw else 'Uitleg-maatregelen'}-{veilig}-{datetime.now():%Y-%m-%d}.pdf"


def pdf_voor(c: Ctx, pid: int, keys: list[str], publiek: str, door: dict) -> tuple[bytes, str]:
    from .context import API
    d = API['pr.project'](c, {'id': pid})
    return maak_pdf([str(k) for k in keys or []], d['project'], publiek, door)


def markeer(st: dict, keys: list[str], door: dict, aan: list[str], publiek: str) -> None:
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    u = st.setdefault('uitleg', {})
    for k in keys:
        if k in PER_KEY:
            u[k] = {'at': nu, 'by': door.get('name') or door.get('mail') or '', 'to': aan[:10], 'audience': publiek}


@api('pr.uitleg')
def pr_uitleg(c: Ctx, b: dict) -> dict:
    from .context import API
    from .h_projectwerk import lees
    _zet_auth(c)
    pid = int(b['projectId'])
    d = API['pr.project'](c, {'id': pid})
    st = lees(pid)
    rel = {x['key']: x for x in relevant(d.get('tasks') or [], st)}
    verstuurd = st.get('uitleg') or {}
    items = [{'key': o['key'], 'title': o['title'], 'wat': o['wat'], 'merk': o['merk'], 'doe': o['doe'], 'mw': o['mw'],
              'inProject': o['key'] in rel, 'new': rel[o['key']]['new'] if o['key'] in rel else None, 'sent': verstuurd.get(o['key'])} for o in ONDERDELEN]
    items.sort(key=lambda x: (not x['inProject'], bool(x['sent']), x['new'] is False))
    return {'items': items, 'project': {'name': d['project'].get('name'), 'company': d['project'].get('company')}}


@api('pr.uitleg.pdf')
def pr_uitleg_pdf(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik, _openen
    _zet_auth(c)
    data, naam = pdf_voor(c, int(b['projectId']), b.get('keys') or [], 'klant' if b.get('audience') == 'klant' else 'medewerkers', _ik(c))
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    pad = map_ / naam
    n = 2
    while pad.exists():
        pad = map_ / naam.replace('.pdf', f'-{n}.pdf')
        n += 1
    pad.write_bytes(data)
    _openen(pad)
    return {'path': str(pad), 'name': pad.name}
