"""Teksten van de contractdocumenten voor een nieuwe klant: geheimhoudingsovereenkomst (NDA), verwerkersovereenkomst en SLA.

Afgeleid van de documenten die Justdata eind 2026 met een nieuwe klant sloot, algemeen gemaakt: alles wat per klant verschilt
komt uit `k` (klantgegevens, ingevuld in Sales) en alles van Justdata zelf uit `j` (instellingen, gedeeld). Hier staan GEEN
klant- of persoonsnamen (de code gaat naar de openbare bouwrepository): ondertekenaars en contactpersonen komen uit de instellingen.

Een document is een dict met titel, kop (voor de koptekst), bestandsnaam en blokken:
  ('titel', titel, ondertitel, inleiding) | ('h1', t) | ('h2', t) | ('p', t) | ('lijst', [t, ...])
  ('tabel', [koppen], [[cel, ...], ...], [breedteverhouding, ...]) | ('klein', t) | ('teken', links, rechts) | ('pagina',)
"""
from __future__ import annotations

from datetime import date, datetime

MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']

# Subverwerkers (verwerkersovereenkomst bijlage 3). 'altijd' = gebruikt Justdata bij elke klant (beheer, servicedesk, documentatie);
# 'niveau' = standaard aangevinkt vanaf dat pakket (none = Basis, extra = Extra Veilig, extraPlus = Extra Veilig++).
SUBVERWERKERS = [
    {'key': 'rmm', 'naam': 'Datto RMM', 'functie': 'Endpointbeheer', 'groep': 'Kaseya', 'altijd': True,
     'gegevens': 'Inventarisatie, monitoring en beheer op afstand. Apparaatnamen, IP-adressen, gebruikers-ID’s en beheerlogs.'},
    {'key': 'autotask', 'naam': 'Autotask PSA', 'functie': 'Servicedesk', 'groep': 'Kaseya', 'altijd': True,
     'gegevens': 'Registratie en afhandeling van tickets. Contactgegevens, correspondentie, ticketinhoud en eventueel bijlagen.'},
    {'key': 'itglue', 'naam': 'IT Glue', 'functie': 'IT-documentatie', 'groep': 'Kaseya', 'altijd': True,
     'gegevens': 'Vastleggen van systemen, configuraties en beheerprocedures. Contacten, accountnamen en, als die worden vastgelegd, toegangsgegevens.'},
    {'key': 'portal', 'naam': 'Datto Partner Portal', 'functie': 'MSP-beheer', 'groep': 'Kaseya', 'altijd': True,
     'gegevens': 'Beheer van klanten, licenties, producten en support. Contacten, portalaccounts, apparaat-ID’s en ondersteuningsgegevens.'},
    {'key': 'myitprocess', 'naam': 'myITprocess', 'functie': 'MSP-beheer', 'groep': 'Kaseya', 'altijd': True,
     'gegevens': 'IT-beoordelingen, planning en rapportage. Contactgegevens, namen van verantwoordelijken en notities voor zover ingevoerd.'},
    {'key': 'edr', 'naam': 'Datto EDR', 'functie': 'Endpointbeveiliging', 'groep': 'Kaseya', 'niveau': 'none',
     'gegevens': 'Detectie en beoordeling van dreigingen. Apparaat- en gebruikers-ID’s, procesgegevens, bestandspaden en beveiligingsmeldingen.'},
    {'key': 'inky', 'naam': 'INKY', 'functie': 'E-mailbeveiliging', 'groep': 'Kaseya', 'niveau': 'extra',
     'gegevens': 'Phishingdetectie. Analyse van e-mailadressen, berichtmetadata, inhoud, links en bijlagen, afhankelijk van de configuratie.'},
    {'key': 'bullphish', 'naam': 'BullPhish ID', 'functie': 'Awareness', 'groep': 'Kaseya', 'niveau': 'extra',
     'gegevens': 'Training en phishingsimulaties. Namen, zakelijke e-mailadressen, campagne-interacties en trainingsresultaten.'},
    {'key': 'darkweb', 'naam': 'Dark Web ID', 'functie': 'Monitoring', 'groep': 'Kaseya', 'niveau': 'extra',
     'gegevens': 'Signaleren van mogelijk blootgestelde accounts. Zakelijke e-mailadressen, accountidentificatoren en bevindingen over blootstelling.'},
    {'key': 'saasalerts', 'naam': 'SaaS Alerts', 'functie': 'Cloudmonitoring', 'groep': 'Kaseya', 'niveau': 'extra',
     'gegevens': 'Detectie van afwijkend gebruik van cloudaccounts. Gebruikers-ID’s, IP-adressen, aanmeld- en auditgegevens.'},
    {'key': 'rocketcyber', 'naam': 'RocketCyber', 'functie': 'Managed SOC', 'groep': 'Kaseya', 'niveau': 'extraPlus',
     'gegevens': 'Monitoring en triage van incidenten. Gebruikers-, endpoint-, netwerk- en incidentgegevens.'},
    {'key': 'uniview', 'naam': 'UniView', 'functie': 'Back-upbeheer', 'groep': 'Kaseya',
     'gegevens': 'Centraal beheer en monitoring van back-ups. Account- en apparaat-ID’s, bronverwijzingen en taaklogs.'},
    {'key': 'saasprotection', 'naam': 'Datto SaaS Protection', 'functie': 'Back-up Microsoft 365', 'groep': 'Kaseya',
     'gegevens': 'Versleutelde back-up en herstel van mailboxen, OneDrive, SharePoint en Teams. Alle gegevens in de geselecteerde bronnen.'},
    {'key': 'vpentest', 'naam': 'vPenTest', 'functie': 'Beveiligingstoetsing', 'groep': 'Kaseya',
     'gegevens': 'Rapportage over beveiligingstests. Mogelijk herleidbare IP-adressen, hostnamen, accountnamen en bevindingen.'},
    {'key': 'rapidfire', 'naam': 'RapidFire Tools', 'functie': 'IT-beoordeling', 'groep': 'Kaseya',
     'gegevens': 'Bij inventarisatie of beoordeling kunnen accountnamen, apparaatnamen, IP-adressen en bevindingen worden vastgelegd.'},
    {'key': 'siem', 'naam': 'Kaseya SIEM', 'functie': 'Loganalyse', 'groep': 'Kaseya',
     'gegevens': 'Verzamelen en correleren van beveiligingslogs. Gebruikers-ID’s, IP-adressen, systeemgebeurtenissen en alarmen.'},
    {'key': 'mdr', 'naam': 'Kaseya MDR', 'functie': 'Detectie en respons', 'groep': 'Kaseya',
     'gegevens': 'Beoordeling en opvolging van dreigingen. Telemetrie, account- en apparaat-ID’s en onderzoeksgegevens.'},
    {'key': 'microsoft', 'naam': 'Microsoft / Microsoft 365', 'functie': 'Cloud, e-mail en samenwerking', 'groep': 'Overig', 'altijd': True,
     'gegevens': 'Accountgegevens, communicatie, bestanden en gebruiksgegevens, afhankelijk van de afgenomen dienst.'},
    {'key': 'easydmarc', 'naam': 'EasyDMARC', 'functie': 'E-mailauthenticatie', 'groep': 'Overig', 'niveau': 'none',
     'gegevens': 'Domeinen, verzendende IP-adressen en rapportgegevens. Bij forensische rapportage mogelijk e-mailadressen of berichtgegevens.'},
    {'key': 'pax8', 'naam': 'Pax8', 'functie': 'Licentiedistributie', 'groep': 'Overig',
     'gegevens': 'Bestellen en beheren van licenties. Bedrijfsnaam, contactgegevens en tenant-ID.'},
]
_NIVEAU_ORDE = {'none': 0, 'extra': 1, 'extraPlus': 2}


def standaard_subverwerkers(niveau: str | None, pakket: bool) -> list[str]:
    """Voorstel: wat Justdata altijd gebruikt, plus wat het gekozen pakket meebrengt (geen pakket = alleen de basis)."""
    n = _NIVEAU_ORDE.get(niveau or '', -1) if pakket else -1
    return [s['key'] for s in SUBVERWERKERS if s.get('altijd') or ('niveau' in s and n >= _NIVEAU_ORDE[s['niveau']])]


PAKKETTEN = {'none': 'Basis', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++', 'tm': 'Geen pakket (uurtje-factuurtje en losse diensten)'}


# ---------------------------------------------------------------- hulpjes
def datum_nl(s: str | date | None, lang: bool = False) -> str:
    if not s:
        return ''
    try:
        d = s if isinstance(s, date) else datetime.fromisoformat(str(s)[:10]).date()
    except ValueError:
        return str(s)
    return f'{d.day} {MAANDEN[d.month - 1]} {d.year}' if lang else d.strftime('%d-%m-%Y')


def eur(v) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v or '')
    s = f'{x:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return f'€ {s[:-3]}' if s.endswith(',00') else f'€ {s}'


def _adres(x: dict) -> str:
    return ', '.join(p for p in (str(x.get('adres') or '').strip(), ' '.join(p for p in (str(x.get('postcode') or '').strip(), str(x.get('plaats') or '').strip()) if p)) if p)


def _partij(x: dict, kvk_woord: str = 'KvK') -> str:
    delen = [x.get('naam') or '']
    if x.get('omschrijving'):
        delen[0] += f", {x['omschrijving']}"
    if _adres(x):
        delen.append(_adres(x))
    if x.get('kvk'):
        delen.append(f"{kvk_woord} {x['kvk']}")
    return ', '.join(d for d in delen if d)


def _teken(j: dict, k: dict, datum: str) -> tuple:
    return ('teken',
            {'voor': f"Voor {j.get('naam') or 'Justdata B.V.'}", 'naam': j.get('ondertekenaar') or '', 'functie': j.get('functie') or '',
             'plaats': f"{j.get('plaats') or ''}, {datum}".strip(', '), 'functieLabel': 'Functie'},
            {'voor': f"Voor {k.get('kort') or k.get('naam')}", 'naam': k.get('ondertekenaar') or '', 'functie': k.get('functie') or '',
             'plaats': k.get('plaatsTeken') or k.get('plaats') or '', 'functieLabel': 'Functie en bevoegdheid'})


def _contacten(lijst: list[dict]) -> str:
    uit = []
    for c in lijst or []:
        if not str(c.get('naam') or '').strip():
            continue
        extra = ', '.join(p for p in (c.get('rol'), c.get('tel'), c.get('email')) if p)
        uit.append(f"{c['naam']}{(' (' + extra + ')') if extra else ''}")
    return '; '.join(uit)


# ---------------------------------------------------------------- NDA
def nda(k: dict, j: dict) -> dict:
    K, J = k.get('kort') or k.get('naam'), 'Justdata'
    datum = datum_nl(k.get('documentdatum'))
    b = k.get('nda') or {}
    per, dag, mx = b.get('perSchending', 5000), b.get('perDag', 500), b.get('maximum', 50000)
    jaren = int(b.get('jaren') or 3)
    rijen = [
        [J, f"{j.get('naam')}, handelend onder de naam {j.get('handelsnaam')}, {_adres(j)}, KvK-nummer {j.get('kvk')}" if j.get('handelsnaam') else _partij(j, 'KvK-nummer')],
        [K, _partij(k, 'KvK-nummer')],
        ['Doel', f'De voorbereiding en uitvoering van de ICT-dienstverlening van Justdata aan {K}, waaronder het beheer en de beveiliging van de ICT-omgeving van {K}'],
        ['Overeenkomst', k.get('overeenkomst') or 'De overeenkomst voor ICT-dienstverlening tussen partijen'],
        ['Algemene Voorwaarden', f"{j.get('avTitel') or 'Algemene voorwaarden'} van Justdata, van toepassing vanaf {datum_nl(j.get('avDatum'), True)}"],
        ['Verwerkersovereenkomst', f'Verwerkersovereenkomst Justdata en {K} van {datum}'],
        ['Ingangsdatum', datum_nl(k.get('ingangsdatum'))],
    ]
    bl = [
        ('titel', 'Geheimhoudingsovereenkomst', f'Wederzijdse geheimhouding (NDA) bij de ICT-dienstverlening\n{j.get("naam")} en {K} • {datum}',
         f'Deze overeenkomst regelt hoe Justdata en {K} omgaan met vertrouwelijke informatie die zij elkaar verstrekken of waartoe zij '
         'toegang krijgen. De verplichtingen gelden voor beide partijen in gelijke mate.'),
        ('h2', 'Partijen en documenten'),
        ('tabel', ['Begrip', 'Betekenis'], rijen, [1, 3.2]),
        ('h2', 'Afspraken'),
        ('h2', 'Artikel 1 · Begrippen'),
        ('p', '1.1 Vertrouwelijke Informatie is alle informatie die een partij (de Verstrekker) in het kader van het Doel aan de andere partij '
              '(de Ontvanger) verstrekt of waartoe de Ontvanger toegang krijgt, en die als vertrouwelijk is aangemerkt of waarvan de Ontvanger '
              'redelijkerwijs moet begrijpen dat zij vertrouwelijk is. Daaronder vallen in elk geval:'),
        ('lijst', ['a. inloggegevens, beheerdersrechten, configuraties en netwerk- en beveiligingsgegevens;',
                   'b. bedrijfs-, financiële en personeelsgegevens en gegevens van klanten, bezoekers, relaties en leveranciers;',
                   'c. prijzen, offertes, werkwijzen, scripts en documentatie van Justdata.']),
        ('p', '1.2 De overige begrippen met een hoofdletter hebben de betekenis uit de tabel hierboven.'),
        ('h2', 'Artikel 2 · Geheimhouding en gebruik'),
        ('p', '2.1 De Ontvanger houdt Vertrouwelijke Informatie geheim en gebruikt deze uitsluitend voor het Doel.'),
        ('p', '2.2 De Ontvanger maakt Vertrouwelijke Informatie niet aan derden bekend zonder voorafgaande schriftelijke toestemming van de Verstrekker.'),
        ('p', '2.3 De Ontvanger beschermt Vertrouwelijke Informatie met ten minste dezelfde zorg als zijn eigen vertrouwelijke informatie, '
              'en in elk geval met passende technische en organisatorische maatregelen.'),
        ('h2', 'Artikel 3 · Toegang van medewerkers en derden'),
        ('p', '3.1 De Ontvanger geeft alleen toegang aan medewerkers en ingeschakelde derden die de informatie voor het Doel nodig hebben en '
              'die aan een gelijkwaardige geheimhoudingsplicht gebonden zijn.'),
        ('p', '3.2 De Ontvanger staat in voor de naleving van deze overeenkomst door die medewerkers en derden.'),
        ('p', '3.3 Voor leveranciers die Justdata als subverwerker inschakelt, geldt de Verwerkersovereenkomst.'),
        ('h2', 'Artikel 4 · Uitzonderingen'),
        ('p', '4.1 De geheimhoudingsplicht geldt niet voor informatie waarvan de Ontvanger aantoont dat deze:'),
        ('lijst', ['a. algemeen bekend is of wordt, zonder dat de Ontvanger deze overeenkomst heeft geschonden;',
                   'b. al rechtmatig in zijn bezit was voordat hij deze van de Verstrekker ontving;',
                   'c. rechtmatig en zonder geheimhoudingsplicht van een derde is verkregen;',
                   'd. zelfstandig door de Ontvanger is ontwikkeld, zonder gebruik van Vertrouwelijke Informatie.']),
        ('p', '4.2 Moet de Ontvanger Vertrouwelijke Informatie bekendmaken op grond van de wet of een bevel van een rechter of toezichthouder, '
              'dan informeert hij de Verstrekker vooraf, voor zover dat is toegestaan, en beperkt hij de bekendmaking tot wat verplicht is.'),
        ('h2', 'Artikel 5 · Melding van een inbreuk'),
        ('p', '5.1 De Ontvanger meldt ongeoorloofde toegang tot of bekendmaking van Vertrouwelijke Informatie, of een ernstig vermoeden daarvan, '
              'zonder onredelijke vertraging aan de Verstrekker en neemt maatregelen om de gevolgen te beperken.'),
        ('p', '5.2 Voor een inbreuk in verband met persoonsgegevens geldt de Verwerkersovereenkomst.'),
        ('h2', 'Artikel 6 · Teruggave en vernietiging'),
        ('p', '6.1 Op verzoek van de Verstrekker, en in elk geval binnen 30 kalenderdagen na het einde van de samenwerking, geeft de Ontvanger '
              'de Vertrouwelijke Informatie terug of vernietigt hij deze, en bevestigt hij dat schriftelijk.'),
        ('p', '6.2 Dit geldt niet voor informatie die de Ontvanger op grond van de wet moet bewaren en niet voor kopieën in routinematige back-ups. '
              'Daarvoor blijft de geheimhoudingsplicht gelden zolang de Ontvanger de informatie heeft.'),
    ]
    if k.get('addendum'):
        bl.append(('p', '6.3 De afspraken over de overdracht bij beëindiging in de Overeenkomst en het addendum daarbij blijven gelden.'))
    bl += [
        ('h2', 'Artikel 7 · Geen overdracht van rechten'),
        ('p', '7.1 Deze overeenkomst draagt geen eigendomsrechten of intellectuele-eigendomsrechten over en verleent geen gebruiksrecht dat '
              'verder gaat dan het Doel.'),
        ('h2', 'Artikel 8 · Duur'),
        ('p', '8.1 Deze overeenkomst gaat in op de Ingangsdatum. Zij geldt ook voor Vertrouwelijke Informatie die partijen vóór de Ingangsdatum '
              'in het kader van het Doel hebben uitgewisseld.'),
        ('p', f'8.2 De geheimhoudingsplicht geldt zolang de samenwerking duurt en tot {jaren} jaar na het einde daarvan. Voor inloggegevens, '
              'beveiligingsgegevens en persoonsgegevens blijft de geheimhoudingsplicht daarna gelden zolang zij vertrouwelijk zijn.'),
        ('p', f'8.3 Komt de Overeenkomst niet tot stand, dan geldt de geheimhoudingsplicht tot {jaren} jaar na de Ingangsdatum.'),
        ('h2', 'Artikel 9 · Schending'),
        ('p', '9.1 Voor de gevolgen van een schending van deze overeenkomst gelden de aansprakelijkheidsafspraken uit de Overeenkomst.'),
        ('p', f'9.2 Bij een toerekenbare schending van artikel 2 verbeurt de schendende partij een direct opeisbare boete van {eur(per)} per schending, '
              f'vermeerderd met {eur(dag)} voor elke dag dat de schending voortduurt, met een maximum van {eur(mx)}. De boete laat het recht op '
              'nakoming en op vergoeding van de schade boven het boetebedrag onverlet.'),
        ('h2', 'Artikel 10 · Verhouding tot andere afspraken'),
        ('p', f"10.1 Deze overeenkomst vervangt tussen partijen artikel {j.get('avGeheimArtikelen') or '25 en artikel 26'} van de Algemene Voorwaarden."),
        ('p', '10.2 Voor de verwerking van persoonsgegevens gaat de Verwerkersovereenkomst voor op deze overeenkomst.'),
    ]
    if k.get('addendum'):
        bl.append(('p', f'10.3 Deze overeenkomst beperkt niet het recht van {K} om de specifiek voor {K} ingerichte documentatie, configuraties en '
                        'policies te delen met een opvolgende ICT-partner, zoals geregeld in het addendum bij de Overeenkomst.'))
    bl += [
        ('h2', 'Artikel 11 · Slotbepalingen'),
        ('p', '11.1 Partijen kunnen deze overeenkomst alleen schriftelijk wijzigen, via hun bevoegde vertegenwoordigers.'),
        ('p', '11.2 Op deze overeenkomst is Nederlands recht van toepassing. Geschillen worden voorgelegd aan de bevoegde rechter in het '
              'arrondissement waar Justdata is gevestigd, tenzij de wet dwingend anders voorschrijft.'),
        ('h2', 'Ondertekening'),
        _teken(j, k, datum),
    ]
    return {'key': 'nda', 'titel': 'Geheimhoudingsovereenkomst', 'kop': f'Geheimhoudingsovereenkomst {K}',
            'bestand': f'Geheimhoudingsovereenkomst (NDA) Justdata en {K}', 'blokken': bl}


# ---------------------------------------------------------------- Verwerkersovereenkomst
def vwo(k: dict, j: dict) -> dict:
    K = k.get('kort') or k.get('naam')
    datum = datum_nl(k.get('documentdatum'))
    termijn = int(j.get('meldtermijnUren') or 24)
    kies = set(k.get('subverwerkers') or [])
    gekozen = [s for s in SUBVERWERKERS if s['key'] in kies]
    extra = [x for x in (k.get('extraSubverwerkers') or []) if str(x.get('naam') or '').strip()]
    bl = [
        ('titel', f'Verwerkersovereenkomst Justdata & {K}', f"{j.get('plaats') or ''}, {datum_nl(k.get('documentdatum'), True)}".strip(', '), ''),
        ('h2', 'Partijen en toepassingsgebied'),
        ('p', f'{_partij(k)}, hierna “{K}” of “Verwerkingsverantwoordelijke”.'),
        ('p', f'{_partij(j)}, hierna “Justdata” of “Verwerker”.'),
        ('p', f'Deze overeenkomst geldt voor persoonsgegevens die Justdata namens {K} verwerkt bij de ICT-dienstverlening uit de schriftelijke '
              'hoofdovereenkomst, offerte of opdrachtbevestiging zoals geïdentificeerd in bijlage 1. De begrippen uit artikel 4 AVG hebben '
              'dezelfde betekenis in deze overeenkomst. Bijlagen 1 tot en met 4 maken deel uit van deze overeenkomst.'),
        ('p', 'Alleen schriftelijk vastgelegde verwerkingen vallen onder de opdracht. Bestaande inzet valt onder deze overeenkomst zodra partijen '
              'die in de bijlagen hebben vastgelegd.'),
        ('h2', 'Artikel 1 · Rollen en instructies'),
        ('p', f'{K} bepaalt het doel en de essentiële middelen van de verwerking, zorgt voor een geldige grondslag en transparantie, geeft '
              f'rechtmatige instructies en ziet toe op de naleving. Justdata verwerkt uitsluitend namens {K} volgens haar gedocumenteerde instructies, '
              'waaronder bijlage 1 en latere schriftelijke instructies van bevoegde contactpersonen. Dit geldt ook voor verstrekking en doorgifte '
              'naar derde landen of internationale organisaties. Justdata gebruikt de gegevens uitsluitend voor de opgedragen verwerking.'),
        ('p', f'Als toepasselijk Unierecht of lidstatelijk recht Justdata tot verwerking verplicht, informeert Justdata {K} vooraf over die '
              'verplichting, behoudens een wettelijk verbod op kennisgeving wegens gewichtige redenen van algemeen belang. Justdata waarschuwt '
              f'{K} onmiddellijk als een instructie naar haar oordeel de AVG of andere Unierechtelijke of lidstatelijke '
              f'gegevensbeschermingsbepalingen schendt. Justdata schort de betreffende instructie op totdat {K} deze schriftelijk heeft '
              'verduidelijkt, aangepast of ingetrokken en uitvoering rechtmatig mogelijk is.'),
        ('h2', 'Artikel 2 · Geheimhouding en toegang'),
        ('p', 'Justdata beperkt toegang tot bevoegde personen die de gegevens nodig hebben voor hun taak. Die personen zijn vooraf contractueel tot '
              'geheimhouding verplicht of vallen onder een passende wettelijke geheimhoudingsplicht. Zij krijgen instructies over veilig gebruik en '
              'verwerken uitsluitend in opdracht, behoudens wettelijke verplichtingen. De geheimhoudingsplicht blijft gelden na beëindiging.'),
        ('h2', 'Artikel 3 · Beveiliging'),
        ('p', 'Justdata treft alle uit artikel 32 AVG voortvloeiende maatregelen. Partijen houden rekening met de stand van de techniek, '
              'uitvoeringskosten, aard, omvang, context en doelen van de verwerking en de waarschijnlijkheid en ernst van risico’s voor '
              'betrokkenen. Justdata voert de overeengekomen maatregelen uit bijlage 2 uit, toetst en evalueert de doeltreffendheid periodiek en '
              f'werkt ze bij wanneer het risico of de dienstverlening verandert. Justdata meldt materiële wijzigingen vooraf aan {K} en legt '
              'deze vast. Bij een spoedmaatregel ter voorkoming van schade volgt melding onverwijld.'),
        ('h2', 'Artikel 4 · Subverwerkers'),
        ('p', f'Justdata schakelt een subverwerker alleen in na voorafgaande specifieke schriftelijke toestemming van {K}. De subverwerkers in '
              'bijlage 3 zijn met ondertekening van deze overeenkomst goedgekeurd voor de daar beschreven inzet. Aanvulling, vervanging of '
              'materiële wijziging vereist opnieuw voorafgaande schriftelijke toestemming. Justdata verstrekt tijdig informatie over taken, '
              f'gegevens, waarborgen, locaties, doorgifte en verdere verwerkers, zodat {K} de inzet kan beoordelen.'),
        ('p', 'Justdata verifieert dat iedere ingeschakelde partij afdoende garanties biedt en legt schriftelijk dezelfde toepasselijke '
              'gegevensbeschermingsverplichtingen op als in deze overeenkomst, met inbegrip van passende beveiliging, bijstand, incidentmelding, '
              f'audit en verwijdering. Justdata borgt die verplichtingen in de verdere keten, houdt de keteninformatie actueel en blijft tegenover {K} '
              'volledig verantwoordelijk voor nakoming door haar subverwerkers.'),
        ('h2', 'Artikel 5 · Locaties en internationale doorgifte'),
        ('p', 'Justdata verwerkt uitsluitend op de schriftelijk goedgekeurde locaties en vanuit de goedgekeurde toegangslanden in bijlagen 1 en 3. '
              'Zij brengt ook opslag van back-ups, beheer, ondersteuning op afstand en verdere doorgifte in kaart. Voor doorgifte die onder '
              f'hoofdstuk V AVG valt, zijn een gedocumenteerde instructie van {K} en een geldige doorgiftegrond vereist.'),
        ('p', 'Justdata documenteert vooraf het toepasselijke adequaatheidsbesluit en de reikwijdte daarvan, of de passende waarborg zoals de '
              'toepasselijke EU-standaardbepalingen voor internationale doorgifte. Waar vereist beoordeelt zij de gevolgen van de doorgifte en treft '
              f'zij aanvullende maatregelen. Zij deelt de onderbouwing met {K}, bewaakt wijzigingen en schort doorgifte op zodra rechtmatige '
              'doorgifte niet meer kan worden gewaarborgd. Bij wettelijk verplichte verwerking geldt ook de kennisgevingsregel van artikel 1.'),
        ('h2', 'Artikel 6 · Rechten van betrokkenen'),
        ('p', f'Justdata stuurt een ontvangen verzoek over gegevens van {K} onverwijld beveiligd door naar {K} en handelt het alleen af op '
              'gedocumenteerde instructie, tenzij de wet anders vereist. Rekening houdend met de aard van de verwerking helpt Justdata '
              f'{K}, voor zover mogelijk, met passende technische en organisatorische maatregelen bij alle rechten uit hoofdstuk III AVG. '
              'Daaronder vallen het lokaliseren, exporteren, corrigeren, wissen en beperken van gegevens. Partijen stemmen de reactietijd af op '
              f'de wettelijke termijnen van {K}.'),
        ('h2', 'Artikel 7 · Bijstand en incidenten'),
        ('p', f'Justdata ondersteunt {K} bij de naleving van artikelen 32 tot en met 36 AVG, rekening houdend met de aard van de verwerking en de '
              'beschikbare informatie. Zij verstrekt waar nodig beveiligingsinformatie, relevante feiten over datalekken, gegevens voor de '
              'gegevensbeschermingseffectbeoordeling en ondersteuning bij voorafgaande raadpleging van de toezichthouder.'),
        ('p', f'Justdata meldt iedere inbreuk in verband met persoonsgegevens van {K} zonder onredelijke vertraging zodra zij daarvan kennis '
              f'heeft, uiterlijk binnen {termijn} uur als contractuele bovengrens. Justdata past ook bij een ernstig vermoeden de escalatie uit '
              'bijlage 4 toe. Dit geldt ook voor incidenten in haar leveranciersketen. Beschikbare informatie volgt direct, ontbrekende informatie '
              'zo spoedig mogelijk in fasen.'),
        ('h2', 'Artikel 8 · Aantoonbaarheid en toezicht'),
        ('p', 'Justdata stelt alle informatie ter beschikking die nodig is om naleving van artikel 28 AVG aan te tonen. Zij maakt audits en '
              f'inspecties door {K} of een door {K} aangewezen controleur mogelijk en draagt daaraan bij, ook met informatie over de keten. '
              'Partijen plannen reguliere audits in overleg en beschermen vertrouwelijke informatie en andere klanten. Urgente incidenten, '
              'concrete aanwijzingen voor niet-naleving en toezicht kunnen onmiddellijke controle vereisen. Documentatie, certificaten of '
              f'onafhankelijke rapportages kunnen een audit ondersteunen. Justdata verhelpt tekortkomingen binnen een met {K} afgestemde '
              'risicogebaseerde termijn en toont herstel aan.'),
        ('p', 'Partijen werken desgevraagd samen met de bevoegde toezichthouder. Justdata houdt waar verplicht het register van '
              'verwerkingscategorieën bij volgens artikel 30 lid 2 AVG en stelt dat desgevraagd aan de toezichthouder ter beschikking.'),
        ('h2', 'Artikel 9 · Looptijd en einde van de verwerking'),
        ('p', 'Deze schriftelijke overeenkomst treedt in werking op de datum van de laatste ondertekening en geldt zolang Justdata namens '
              f'{K} verwerkt. {K} kan de verwerking opschorten bij een materiële tekortkoming of een concreet risico op onrechtmatige '
              'verwerking en het betreffende dienstonderdeel beëindigen bij een ernstige of niet binnen redelijke termijn herstelde '
              'tekortkoming, onverminderd haar overige rechten.'),
        ('p', f'Na afloop van de verwerkingsdiensten kiest {K} schriftelijk voor teruggave via een beveiligde overdracht of verwijdering van alle '
              'persoonsgegevens. Na teruggave wist Justdata ook alle kopieën. Justdata borgt dit bij subverwerkers en bevestigt uitvoering en '
              'eventuele restkopieën schriftelijk. Partijen leggen de uitvoerings- en back-uptermijnen vast in bijlage 1. Tot definitieve wissing '
              'blijven afgeschermde back-ups onder deze overeenkomst vallen. Herstel uit een back-up gebeurt uitsluitend op instructie en eerder '
              'verwijderde gegevens worden dan opnieuw gewist. Bij verplichte bewaring op grond van Unierecht of lidstatelijk recht meldt Justdata, '
              'voor zover toegestaan, de grondslag, gegevens en termijn, schermt ze af en wist ze na afloop.'),
        ('h2', 'Artikel 10 · Aansprakelijkheid en rangorde'),
        ('p', 'Nederlands recht geldt. Bij strijd over verwerking prevaleert deze overeenkomst boven de hoofdovereenkomst. Dwingend recht en '
              'toepasselijke standaardbepalingen voor internationale doorgifte behouden hun voorrang. Onderlinge aansprakelijkheid volgt de '
              'hoofdovereenkomst voor zover verenigbaar met dwingend recht. Artikel 82 AVG en de rechten van betrokkenen blijven onverkort gelden.'),
        ('h2', 'Ondertekening'),
        ('p', 'Partijen bevestigen met hun handtekening de tekst en de ingevulde bijlagen. Zij kunnen elektronisch ondertekenen. Wijzigingen worden '
              'schriftelijk vastgelegd door bevoegde vertegenwoordigers of, voor operationele instructies binnen de goedgekeurde opdracht, door '
              'aangewezen contactpersonen.'),
        _teken(j, k, datum),
        ('klein', 'Controleer vóór ondertekening de vertegenwoordigers en tekenbevoegdheid aan de hand van actuele KvK-uittreksels en '
                  'eventuele volmachten.'),
        ('pagina',),
        ('h1', 'Bijlage 1 · Verwerkingen en instructies'),
        ('p', f"Doel is de schriftelijk overeengekomen ICT-dienstverlening voor {K}"
              f"{(' (' + k['overeenkomst'] + ')') if k.get('overeenkomst') else ''}. Duur is vanaf de overeengekomen startdatum "
              f"{datum_nl(k.get('ingangsdatum'))} tot het einde van de betreffende dienst, inclusief de afwikkeling volgens artikel 9."),
        ('tabel', ['Dienst en doel', 'Aard van de verwerking', 'Potentiële betrokkenen en gegevens'], [
            ['Werkplek, accounts en support', 'Aanmaken, wijzigen en blokkeren van accounts. Raadplegen bij storing, beheer op afstand en ticketregistratie.',
             f"{k.get('betrokkenen') or 'Medewerkers en ingehuurde krachten'}. Naam, zakelijk contact, gebruikers-ID, rol, apparaat-ID en ticketinhoud."],
            ['Cloud, bestanden en e-mail', 'Configureren, opslaan, raadplegen, migreren en herstellen, voor zover opgenomen in de opdracht.',
             'Gebruikers en correspondenten. Contactgegevens, mailmetadata en inhoud, documenten en bijlagen.'],
            ['Beveiliging en monitoring', 'Verzamelen en beoordelen van loggegevens, detectie van afwijkingen, triage en herstel op instructie.',
             'Gebruikers en correspondenten. IP-adressen, aanmeldingen, apparaat- en account-ID’s, waarschuwingen en incidentgegevens.'],
            ['Back-up en herstel', 'Kopiëren, versleuteld opslaan, testen, herstellen en wissen van overeengekomen bronnen.',
             'De betrokkenen en gegevens in de geselecteerde bronbestanden, mailboxen of systemen.'],
        ], [1, 1.4, 1.6]),
        ('tabel', ['Onderwerp', 'Afspraak'], [
            ['Locaties van verwerking', k.get('locaties') or ''],
            ['Bewaartermijn back-ups', f"{(k.get('backup') or {}).get('retentieDagen') or 365} dagen, daarna automatisch verwijderd"],
            ['Teruggave of verwijdering na einde', f"Binnen {k.get('exitDagen') or 30} dagen na het einde van de dienst, volgens de keuze van {K} (artikel 9)"],
            ['Bijzondere persoonsgegevens', k.get('bijzondereGegevens') or 'Niet bewust verwerkt; uitsluitend als onderdeel van de door de klant opgeslagen bestanden en e-mail.'],
        ], [1, 2.6]),
        ('pagina',),
        ('h1', 'Bijlage 2 · Technische en organisatorische maatregelen'),
        ('tabel', ['Onderwerp', 'Beveiligingsafspraken'], [
            ['Identiteit en toegang', 'Persoonsgebonden beheerdersaccounts, MFA voor beheer en externe toegang, minimale rechten, scheiding van beheer en '
                                      'regulier gebruik. Tijdige intrekking bij vertrek of rolwijziging. Periodieke toegangsreview.'],
            ['Vertrouwelijkheid en integriteit', 'Versleuteling tijdens transport en bij opslag waar passend, waaronder voor draagbare media en back-ups. '
                                                 'Beperkt sleutelbeheer, afscherming per klant en beveiligde gegevensoverdracht. Pseudonimisering waar passend '
                                                 'en beperking van persoonsgegevens in tickets en testomgevingen.'],
            ['Werkplekken en systemen', 'Beveiligde configuratie, beheerde updates, risicoafhankelijke hersteltermijnen voor kwetsbaarheden en bescherming '
                                        'van eindpunten. Alleen geautoriseerde en herleidbare sessies voor beheer op afstand.'],
            ['Logging en detectie', 'Loggen van relevante toegang en beheerhandelingen. Beschermen van logs tegen ongeoorloofde wijziging en toegang. '
                                    'Triage en opvolging van meldingen volgens afgesproken dekking en bewaartermijn.'],
            ['Continuïteit en herstel', 'Waar back-up is overeengekomen, geïsoleerde of tegen ongewenste wijziging beschermde kopieën, '
                                             'beperkte toegang en periodieke hersteltests. Borg tijdig herstel en blijvende beschikbaarheid en '
                                             'veerkracht. RPO en RTO per dienst staan in de SLA (bijlage B).'],
            ['Organisatie en leveranciers', 'Geheimhouding, passende beveiligingstraining, vastgelegde rollen, leveranciersbeoordeling en wijzigingsbeheer. '
                                            'Fysieke toegangsbeveiliging voor locaties waar gegevens worden verwerkt of opgeslagen.'],
            ['Toetsing en afvoer', 'Periodiek testen en evalueren van beveiligingsmaatregelen, herstelacties volgen en veilig wissen van gegevens en '
                                   'gegevensdragers. Aantoonbaar bewijs blijft beschikbaar.'],
        ], [1, 2.8]),
        ('pagina',),
        ('h1', 'Bijlage 3 · Subverwerkers'),
        ('p', f'Justdata zet voor {K} de onderstaande subverwerkers in. Met ondertekening van deze overeenkomst geeft {K} specifieke toestemming '
              'voor deze inzet (artikel 4). Een nieuwe subverwerker of een andere inzet legt Justdata eerst ter goedkeuring voor.'),
        ('tabel', ['Subverwerker en functie', 'Verwerking van persoonsgegevens'],
         [[f"{s['naam']} · {s['functie']}", s['gegevens']] for s in gekozen]
         + [[x['naam'] + ((' · ' + x['functie']) if x.get('functie') else ''), x.get('gegevens') or ''] for x in extra], [1.2, 2.6]),
        ('pagina',),
        ('h1', 'Bijlage 4 · Incidentprocedure'),
        ('h2', '1 Signaleren en beperken'),
        ('p', f'Justdata registreert direct de melding en relevante tijdstippen, bepaalt welke gegevens van {K} mogelijk zijn geraakt, betrekt zo '
              'nodig de subverwerker, treft passende maatregelen om schade te beperken en stelt relevante logs en bewijs veilig. Zij legt ook het '
              'tijdstip van kennisname vast.'),
        ('h2', '2 Melden en escaleren'),
        ('p', f'Justdata informeert het aangewezen contact van {K} direct bij een ernstig vermoeden. Bij kennisname van een datalek geldt artikel 7. '
              'Justdata belt bij urgentie en bevestigt via het beveiligde kanaal. Bij uitblijven van ontvangstbevestiging escaleert zij via het '
              'vervangende contact. Bij ontbrekende incidentcontacten gebruikt zij de bekende gemachtigde contactpersonen uit de opdracht en deelt '
              'zij alleen noodzakelijke informatie via een beveiligde route.'),
        ('p', 'De melding vermeldt, voor zover bekend, incident-ID en tijdlijn, aard en omvang van het lek, betrokken systemen en leveranciers, '
              'categorieën en geschatte aantallen betrokkenen en gegevensrecords, waarschijnlijke gevolgen, genomen en voorgestelde '
              'maatregelen, contactpunt voor nadere informatie en de eerstvolgende update. Ontbrekende feiten volgen zodra beschikbaar.'),
        ('h2', '3 Beoordelen en opvolgen'),
        ('p', f'{K} beoordeelt het risico en meldt het datalek zo nodig onverwijld en waar mogelijk binnen 72 uur na eigen kennisname aan de '
              f'bevoegde toezichthouder, tenzij risico voor betrokkenen onwaarschijnlijk is. Bij te late melding motiveert {K} de vertraging. '
              'Bij waarschijnlijk hoog risico informeert zij betrokkenen onverwijld, behoudens een toepasselijke wettelijke uitzondering. '
              f'Justdata ondersteunt en doet een externe melding namens {K} uitsluitend met een afzonderlijke schriftelijke machtiging, behoudens '
              f'een eigen wettelijke verplichting. {K} blijft eindverantwoordelijk voor de beoordeling en meldplicht.'),
        ('h2', '4 Registreren en afsluiten'),
        ('p', f'{K} registreert alle datalekken, met feiten, gevolgen en corrigerende maatregelen, ook wanneer zij geen externe melding doet. '
              'Justdata actualiseert haar incidentdossier en levert na afronding de tijdlijn, bevindingen, bekende oorzaak, impact, genomen '
              'maatregelen en openstaande herstelacties met eigenaar en termijn.'),
        ('h2', '5 Contactgegevens'),
        ('tabel', ['Partij', 'Contactpersonen voor incidenten'], [
            [K, _contacten(k.get('contacten'))],
            ['Justdata', '; '.join(p for p in (_contacten(j.get('contacten')),
                                              f"Servicedesk: {j['servicedeskTel']}" if j.get('servicedeskTel') else '',
                                              f"Escalatielijn: {j['escalatieTel']}" if j.get('escalatieTel') else '') if p)],
        ], [1, 3]),
    ]
    return {'key': 'vwo', 'titel': 'Verwerkersovereenkomst', 'kop': f'Verwerkersovereenkomst {K}',
            'bestand': f'Verwerkersovereenkomst Justdata en {K}', 'blokken': bl}


# ---------------------------------------------------------------- SLA
# Prioriteitenmatrix van de SLA (hoofdstuk 3.2); ook in de IT Glue-documentatie 'Afspraken en procedures' (h_dochtml.procedures)
PRIORITEITEN = [
    ('P1 Kritiek', 'Kritieke dienst uitgevallen, essentieel proces ligt stil zonder bruikbaar alternatief, of ernstig actief beveiligingsincident.',
     '30 minuten', '4 kantooruren', 'Iedere 60 minuten'),
    ('P2 Hoog', 'Belangrijke dienst ernstig beperkt, meerdere gebruikers ernstig gehinderd of essentieel proces gedeeltelijk verstoord.',
     '2 kantooruren', '8 kantooruren', 'Iedere 4 kantooruren'),
    ('P3 Normaal', 'Beperkte verstoring. Het werk kan grotendeels doorgaan.', '4 kantooruren', '3 werkdagen', 'Iedere werkdag'),
    ('P4 Laag', 'Geringe impact of vraag zonder directe verstoring. Een verzoek wordt apart ingepland.', '1 werkdag', '5 werkdagen¹',
     'Bij statuswijziging'),
]


def sla(k: dict, j: dict) -> dict:
    K = k.get('kort') or k.get('naam')
    datum = datum_nl(k.get('documentdatum'))
    versie = j.get('slaVersie') or '1.0'
    add = bool(k.get('addendum'))
    bu = k.get('backup') or {}
    open_ = j.get('openingstijden') or 'maandag tot en met vrijdag van 08:30 tot 17:00 uur'
    pakket = PAKKETTEN.get(k.get('pakket') or '', k.get('pakket') or '')
    rangorde = ('Bij strijdigheid gelden dwingendrechtelijke bepalingen. Voor verwerking van persoonsgegevens gaat de toepasselijke '
                'verwerkersovereenkomst voor op strijdige bepalingen over die verwerking. Een door bevoegde vertegenwoordigers overeengekomen '
                'wijziging gaat voor op de bepaling die zij uitdrukkelijk wijzigt. Voor het overige gaat de hoofdovereenkomst voor. '
                + ('Een addendum bij de hoofdovereenkomst gaat voor op de algemene voorwaarden en, voor de onderwerpen die het regelt, op deze SLA. ' if add else '')
                + 'Vervolgens gelden de klantspecifieke bijlagen A en B voor hun eigen onderwerp en voor afwijkingen die een SLA-bepaling '
                'uitdrukkelijk aanwijzen. Daarna gelden de generieke SLA en de toepasselijke algemene voorwaarden van Justdata. Voor '
                'aansprakelijkheid zijn de toepasselijke algemene voorwaarden leidend, behoudens dwingend recht en uitdrukkelijke afwijkingen in de '
                'hoofdovereenkomst' + (' of in een addendum daarbij' if add else '') + '.')
    hoofdstukken = ['1 Contractkader en dienstverlening', '2 Servicedesk en calamiteitendienst', '3 Incidenten en prioriteiten',
                    '4 Meting van serviceniveaus', '5 Escalatie en continue verbetering', '6 Operationeel beheer en onderhoud',
                    '7 Beveiliging, privacy en wettelijke verplichtingen', '8 Back-up, herstel en beschikbaarheid',
                    '9 Verantwoordelijkheden en RACI', '10 Tarieven, looptijd en overdracht', f'Bijlage A · Afspraken met {K}',
                    'Bijlage B · Back-up en disaster recovery per dienst', 'Vaststelling en ondertekening']
    bl = [
        ('titel', 'Service Level Agreement', f"Managed IT Services | {j.get('handelsnaam') or 'Justdata ICT'}\n{j.get('naam')} • Versie {versie}",
         f'Deze SLA beschrijft de dienstverlening van {j.get("naam")} voor managed IT en de manier waarop partijen de uitvoering meten, bespreken '
         f'en bijsturen. Bijlage A legt de toepasselijke diensten, locaties, contactpersonen en eventuele afwijkingen voor {K} vast. Bijlage B '
         'legt de back-up- en herstelafspraken per dienst vast.'),
        ('h2', 'Documentgegevens'),
        ('tabel', ['Onderdeel', 'Gegevens'], [
            ['Dienstverlener', f"{j.get('naam')}{(', handelend onder de naam ' + j['handelsnaam']) if j.get('handelsnaam') else ''}, {j.get('plaats') or ''}".rstrip(', ')],
            ['Opdrachtgever', _partij(k)],
            ['Pakket', pakket or '-'],
            ['Ingangsdatum', datum_nl(k.get('ingangsdatum'))],
        ], [1, 3]),
        ('h2', 'Inhoud'),
        ('lijst', hoofdstukken),
        ('pagina',),
        ('h1', '1 Contractkader en dienstverlening'),
        ('h2', '1.1 Toepassing en partijen'),
        ('p', f'{j.get("naam")} is de dienstverlener. Opdrachtgever is {k.get("naam")}, de rechtspersoon die de hoofdovereenkomst met Justdata sluit. '
              'De SLA geldt voor de in die overeenkomst en schriftelijk overeengekomen dienstbijlagen opgenomen diensten. De hoofdovereenkomst '
              'bepaalt de ingangsdatum en de contractduur.'),
        ('h2', '1.2 Contractuele rangorde'),
        ('p', rangorde),
        ('h2', '1.3 Pakket en dienstencatalogus'),
        ('p', f'Opdrachtgever neemt {("het pakket " + pakket) if k.get("pakket") in ("none", "extra", "extraPlus") else "de diensten"} af zoals vastgelegd '
              'in bijlage A. Alleen de ondertekende opdracht, dienstspecificatie en overeengekomen wijzigingen bepalen welke diensten, aantallen, '
              'locaties, systemen en beheertaken eronder vallen.'),
        ('tabel', ['Dienstcategorie', 'Per klant vastgelegd'], [
            ['Werkplekken en gebruikerssupport', 'Beheerde apparaten, gebruikers, standaardsoftware en ondersteunde besturingssystemen.'],
            ['Microsoft 365 en cloudbeheer', 'Tenant, licenties, identiteitsbeheer, configuratie en beheergrenzen.'],
            ['Netwerk en infrastructuur', 'Locaties, verbindingen, netwerkapparatuur, servers en leveranciersgrenzen.'],
            ['Monitoring en beveiliging', 'Objecten, signalen, patchbeleid, EDR, eventuele SOC-dienst en opvolging.'],
            ['Back-up en disaster recovery', 'Bronnen, toezicht, bewaartermijnen, testafspraken en hersteldoelen in bijlage B.'],
        ], [1.2, 2.6]),
        ('h2', '1.4 All-in support en meerwerk'),
        ('p', 'All-in support omvat incidentafhandeling en overeengekomen reguliere gebruikersondersteuning voor gecontracteerde diensten binnen '
              'de servicevensters. Regulier beheer dat al in het pakket staat valt onder de pakketafspraken. Uitbreidingen, wijzigingen op '
              'verzoek, migraties en projecten krijgen een aparte opdracht. Niet-gecontracteerde apparatuur, applicaties, leverancierswerk, '
              'licenties en werkzaamheden buiten kantooruren vallen buiten de all-in dekking, behoudens schriftelijke afspraak. Bij twijfel legt '
              'Justdata scope, kosten en toestemming vast voordat factureerbaar werk aanvangt.'),
        ('h1', '2 Servicedesk en calamiteitendienst'),
        ('h2', '2.1 Openingstijden'),
        ('p', f'De servicedesk is bereikbaar van {open_}, Nederlandse lokale tijd (Europe/Amsterdam), uitgezonderd Nederlandse algemeen erkende '
              'feestdagen en vooraf aangekondigde bedrijfssluitingen. Een werkdag is een dag waarop dit reguliere servicevenster geldt. Een '
              f"kantooruur is 60 minuten binnen dat venster. Voor de berekening van verstreken termijnen staat één werkdag gelijk aan "
              f"{j.get('werkdagUren') or '8 uur en 30 minuten'} kantoortijd."),
        ('h2', '2.2 Contact en registratie'),
        ('tabel', ['Kanaal', 'Gebruik'], [
            [j.get('servicedeskTel') or 'Telefoon servicedesk', 'Bel bij P1 en bij spoedeisende P2-meldingen. Laat de servicedesk het ticketnummer bevestigen.'],
            [j.get('servicedeskMail') or 'E-mail servicedesk', 'Meld overige incidenten en verzoeken. Vermeld een bestaand ticketnummer bij vervolgcontact.'],
            ['Calamiteitenroute', 'Voor P1 buiten kantooruren geldt de route in bijlage A.'],
        ], [1.2, 2.8]),
        ('p', 'Vermeld organisatie, contactpersoon, terugbelnummer, betrokken dienst of locatie, aanvangstijd, foutbeeld, impact, urgentie en een '
              'eventueel beschikbaar alternatief. Verstuur wachtwoorden, herstelsleutels en gevoelige bestanden via een daarvoor overeengekomen '
              'beveiligd kanaal. De servicedesk legt de melding vast en vraagt ontbrekende informatie gericht uit. Een e-mail over een mogelijke '
              'P1 blijft een melding en wordt bij kennisneming beoordeeld. Telefonische melding is de route voor directe triage.'),
        ('h2', '2.3 P1 op locatie'),
        ('p', f"Wanneer incidentdiagnose uitwijst dat interventie ter plaatse noodzakelijk is, arriveert Justdata binnen {j.get('p1LocatieUren') or 'vier'} "
              'kantooruren vanaf het tijdstip waarop die noodzaak aantoonbaar is vastgesteld. Deze termijn betreft aankomst op de overeengekomen, '
              'bereikbare locatie. De servicedesk legt vast wanneer fysieke inzet nodig bleek, welke toegang is afgesproken en wanneer aankomst '
              'plaatsvond. De termijn loopt parallel aan de streefhersteltijd. De regels voor aantoonbare blokkades in artikel 4 zijn van toepassing.'),
        ('h2', '2.4 P1 buiten kantooruren'),
        ('p', 'De betaalde calamiteitendienst is uitsluitend beschikbaar voor P1 en wordt ingezet voor zover capaciteit beschikbaar is. Een bevoegde '
              'contactpersoon gebruikt de afgesproken calamiteitenroute. Justdata bevestigt bij acceptatie de inzet, het calamiteitentarief en de '
              'eerstvolgende terugkoppeling. Het starten van het werk vereist voorafgaande toestemming of een schriftelijk vastgelegde machtiging.'),
        ('p', 'Bij uitblijven van acceptatie volgt behandeling in het reguliere servicevenster. De reguliere klok telt uitsluitend kantooruren. Werk '
              'buiten kantooruren telt als afzonderlijke inzet en wordt, waar relevant, geregistreerd als feitelijke respons of feitelijk herstel. '
              'Reguliere termijnen voor beschikbaarheid van medewerkers buiten kantooruren ontstaan alleen door een afzonderlijke schriftelijke afspraak.'),
        ('h1', '3 Incidenten en prioriteiten'),
        ('h2', '3.1 Afhandeling'),
        ('p', 'Een incident is een ongeplande onderbreking, verslechtering of beveiligingsverstoring van een gecontracteerde dienst. De servicedesk '
              'registreert de melding, valideert de eerste impact en urgentie, kent een prioriteit toe en wijst een behandelaar aan. Justdata '
              'onderzoekt, beperkt schade en herstelt de bruikbaarheid waar mogelijk met een tijdelijke oplossing. De behandelaar documenteert de '
              'uitgevoerde acties en licht opdrachtgever in over herstel en eventuele beperkingen.'),
        ('h2', '3.2 Prioriteitenmatrix'),
        ('tabel', ['Prioriteit', 'Impact en urgentie', 'Respons', 'Streefherstel', 'Voortgang'], [list(r) for r in PRIORITEITEN], [0.8, 2.4, 0.9, 1, 1]),
        ('klein', '¹ De streefhersteltijd voor P4 geldt uitsluitend voor incidenten. Voor wijzigingen, projecten en serviceverzoeken geldt de '
                  'overeengekomen uitvoerdatum. Voor gecontracteerde serviceverzoeken geldt P4 als standaardnorm voor eerste inhoudelijke reactie, '
                  'tenzij schriftelijk anders afgesproken.'),
        ('h2', '3.3 Vaststelling en wijziging van prioriteit'),
        ('p', 'Justdata weegt het aantal getroffen gebruikers en locaties, de kritikaliteit van het proces, de omvang van het beveiligingsrisico en de '
              'bruikbaarheid van een tijdelijke oplossing. Opdrachtgever kan herclassificatie vragen met actuele informatie over de bedrijfsimpact. '
              'Justdata legt de oorspronkelijke en gewijzigde prioriteit, het tijdstip en de reden vast. Een correctie wegens een onjuiste eerste '
              'classificatie werkt terug tot aanvang. Bij een aantoonbare wijziging van de impact vanaf een later tijdstip gelden de nieuwe normen '
              'vanaf dat tijdstip. Eerder ontstane overschrijdingen blijven zichtbaar.'),
        ('h2', '3.4 Herstel, definitieve oplossing en sluiting'),
        ('p', 'Herstel is het aantoonbaar weer bruikbaar zijn van de getroffen dienst, zo nodig via een veilige tijdelijke oplossing die het '
              'essentiële proces ondersteunt. De definitieve oplossing neemt de onderliggende oorzaak weg en kan een afzonderlijke wijziging '
              'vereisen. Justdata legt het feitelijke hersteltijdstip, verificatie en eventuele restpunten vast. Bij een betwist herstel onderzoekt '
              'Justdata of sprake is van hetzelfde incident. Als herstel onterecht was geregistreerd, corrigeert Justdata de oorspronkelijke meting.'),
        ('h1', '4 Meting van serviceniveaus'),
        ('h2', '4.1 Start en einde per norm'),
        ('tabel', ['Norm', 'Startpunt', 'Eindpunt'], [
            ['Inhoudelijke respons', 'Ontvangst van een geldige melding via het afgesproken kanaal. Bij proactieve signalering telt het tijdstip waarop '
                                     'Justdata het signaal als incident bevestigt.',
             'Eerste inhoudelijke reactie van een medewerker met beoordeling of vervolgstap. Automatische ontvangstbevestigingen tellen niet mee.'],
            ['Streefherstel', 'Registratie van het incident. Bij vertraagde registratie wordt het oorspronkelijke tijdstip aantoonbaar vastgelegd en '
                              'wordt de vertraging afzonderlijk zichtbaar gemaakt.',
             'Aantoonbaar functioneel herstel, inclusief een aanvaardbare tijdelijke oplossing.'],
            ['Aankomst op locatie', 'Vastgelegde vaststelling dat fysieke P1-interventie nodig is.', 'Geregistreerde aankomst op de overeengekomen locatie.'],
            ['Voortgang', 'Vanaf de eerste inhoudelijke respons en vervolgens volgens vaste intervallen van de geldende prioriteit.',
             'Feitelijke update aan de afgesproken contactpersoon, tot herstel of afsluiting van een verzoek.'],
        ], [1, 1.6, 1.6]),
        ('p', 'Een geldige melding identificeert de opdrachtgever en biedt voldoende aanknopingspunten voor triage. Justdata legt vast welke gegevens '
              'bij ontvangst beschikbaar waren. Een achteraf gevraagd detail verschuift het ontvangsttijdstip van een al geldige melding niet. Bij '
              'P3 volgt na de respons ten minste één update per volgende werkdag. Bij P4 volgt een update zodra de status inhoudelijk wijzigt.'),
        ('h2', '4.2 Berekening en opschorting'),
        ('p', 'Netto meettijd is de som van de minuten binnen het servicevenster tussen start en eindpunt, verminderd met aantoonbare en toegestane '
              'opschortingen binnen dat venster. De klok start of hervat bij opening.'),
        ('p', 'Opschorting kan gelden voor herstel of aankomst als die prestatie aantoonbaar wordt geblokkeerd door ontbrekende klanttoegang, een '
              'noodzakelijke klantbeslissing, een externe afhankelijkheid die Justdata niet kan omzeilen, of een met opdrachtgever afgesproken '
              'uitstel. Justdata noteert begin, einde, reden, verantwoordelijke, bewijs en vervolgactie in het ticket en meldt de blokkade aan '
              'opdrachtgever. De klok hervat zodra de blokkade vervalt. Beschikbaar parallel werk loopt door. De respons- en updateverplichtingen '
              'blijven gelden binnen hun servicevenster.'),
        ('h2', '4.3 Interpretatie en registratie'),
        ('p', 'Responstijden zijn contractuele servicenormen. Streefhersteltijden zijn meetbare inspanningsdoelen. De servicedesk gebruikt het '
              'ticketsysteem als primaire registratie en koppelt zo nodig monitoring-, leveranciers- en toegangsregistraties. Dubbeltickets worden '
              'gekoppeld aan het hoofdincident. Rapportages tonen bruto doorlooptijd, netto meettijd en oorzaken van afwijkingen.'),
        ('h1', '5 Escalatie en continue verbetering'),
        ('h2', '5.1 Escalatiepad'),
        ('tabel', ['Niveau', 'Wanneer', 'Verantwoordelijkheid'], [
            ['1 Servicedesk', 'Nieuwe melding, statusvraag of eerste signaal dat een termijn in gevaar is.', 'Triage, registratie, communicatie, regie en overdracht.'],
            ['2 Technisch specialist', 'P1 direct na triage, specialistische inzet nodig, herstelrisico of terugkerende storing.',
             'Diagnose, inperking, herstelplan, leverancierscontact en technisch advies.'],
            ['3 Directie Justdata', 'Dreigende of feitelijke overschrijding met wezenlijke impact, aanhoudend P1, herhaalde normafwijking of besluit buiten mandaat.',
             'Prioriteiten, capaciteit, klantafstemming en eigenaarschap van het verbeterplan.'],
        ], [1, 1.8, 1.8]),
        ('p', 'Opdrachtgever escaleert via de servicedesk met ticketnummer. Bij een ernstig incident wijst Justdata een coördinator aan voor acties, '
              'beslissingen en updates. Opdrachtgever wijst een contactpersoon aan voor bedrijfsbesluiten en interne communicatie. Bij een '
              'geconstateerde SLA-overschrijding registreert en escaleert Justdata de afwijking, voert een oorzaakanalyse uit en legt een '
              'verplicht verbeterplan vast met acties, eigenaren, termijnen en toetsing. De maandrapportage volgt de voortgang. Een overschrijding '
              'leidt niet automatisch tot servicecredits. Contractuele en wettelijke rechten blijven gelden.'),
        ('h2', '5.2 Problem management'),
        ('p', 'Justdata bundelt terugkerende incidenten en onderzoekt ernstige incidenten op onderliggende oorzaak. Het probleemdossier koppelt tickets, '
              'tijdelijke oplossingen, risico’s en structurele acties. Justdata deelt bevindingen en borgt vervolg via changemanagement. Als de '
              'oorzaak nog niet vaststaat, legt Justdata de open onderzoeksvragen vast.'),
        ('h2', '5.3 Maandrapportage en jaarevaluatie'),
        ('p', 'De maandrapportage bevat per prioriteit volumes, respons, herstel, voortgang, relevante opschorting, P1-bezoeken, open tickets over de '
              'norm, grote incidenten, onderhoud en gecontracteerde back-upuitkomsten. Justdata duidt trends en licht uitzonderingen toe. '
              'Opdrachtgever kan correcties voorleggen. Jaarlijks bespreken partijen scope, servicekwaliteit, risico’s, beveiliging, capaciteit, '
              'leveranciers en voortgang van verbeteracties. Zij leggen besluiten en contractwijzigingen schriftelijk vast.'),
        ('tabel', ['Indicator', 'Berekening en status'], [
            ['Respons en streefherstel', 'Aantal tijdig behaalde normen gedeeld door het aantal toetsbare normen waarvan de uiterste termijn in de '
                                         'rapportagemaand ligt. Open dossiers die bij het verstrijken van de norm te laat zijn tellen mee als overschrijding.'],
            ['P1-aankomst en updates', 'Dezelfde methode, per vereiste aankomst en per verschuldigde update. Updates bij P4 worden getoetst aan '
                                       'geregistreerde statuswijzigingen.'],
            ['Datakwaliteit', 'Niet-toetsbare gevallen staan apart met reden. Bij nul toetsbare gevallen vermeldt Justdata ‘niet van toepassing’.'],
        ], [1, 2.8]),
        ('p', 'Indicatieve managementdoelen zijn 95% respons, 98% P1-respons, 90% streefherstel en 95% updates. Contractuele maandpercentages '
              'gelden uitsluitend na schriftelijke vaststelling, inclusief populatie en rekenregels.'),
        ('h1', '6 Operationeel beheer en onderhoud'),
        ('h2', '6.1 Serviceverzoeken en wijzigingen'),
        ('p', 'Een serviceverzoek betreft bijvoorbeeld standaard gebruikersondersteuning, informatie of een geautoriseerde aanvraag voor toegang. De '
              'servicedesk controleert scope, bevoegdheid en volledigheid en bevestigt een uitvoerdatum waar nodig. Voor toegang en rechten vraagt '
              'Justdata goedkeuring van de klantbevoegde. Uitvoering van wijzigingen op verzoek en projecten gebeurt op basis van een aparte opdracht.'),
        ('p', 'Voor iedere relevante wijziging legt Justdata doel, impact, risico, toetsing, communicatie, uitvoerder en terugvaloptie vast. Een vooraf '
              'goedgekeurde standaardwijziging volgt de overeengekomen beheerprocedure. Een normale wijziging vraagt goedkeuring volgens de '
              'afgesproken bevoegdheden. Bij noodwijzigingen beperkt Justdata de impact, informeert zij opdrachtgever zodra dat praktisch mogelijk '
              'is en documenteert zij besluitvorming en evaluatie achteraf.'),
        ('h2', '6.2 Monitoring, configuratie en capaciteit'),
        ('p', 'Voor gecontracteerde monitoring legt Justdata bewaakte objecten, signalen en opvolging vast. Geautomatiseerde monitoring kan continu '
              'signaleren als het pakket dat dekt. Een extern SOC kan aanvullend signalen analyseren en doorzetten volgens zijn eigen contractvenster. '
              'Menselijke opvolging door Justdata verloopt volgens artikel 2 en de klantafspraken.'),
        ('p', 'Justdata houdt voor beheerde objecten de benodigde inventaris, configuraties, eigenaars, licentiegegevens en relevante wijzigingen bij. '
              'Zij meldt gesignaleerde capaciteitsproblemen, verlies van leveranciersondersteuning en relevante afhankelijkheden. Opdrachtgever '
              'verstrekt tijdig informatie over wijzigingen, nieuwe locaties of verwachte piekbelasting.'),
        ('h2', '6.3 Patchmanagement'),
        ('p', 'Voor gecontracteerde objecten beoordeelt Justdata meldingen en prioriteert updates op basis van risico, blootstelling, bedrijfsimpact en '
              'compatibiliteit. Zij plant patches in het afgesproken venster, legt uitkomsten vast en bespreekt geblokkeerde of mislukte updates. '
              'Bij uitstel legt Justdata de reden, tijdelijke risicobeperking en vervolgactie vast. Patchfrequenties en eventuele termijnen zijn '
              'dienstspecifiek.'),
        ('h2', '6.4 Gepland onderhoud en noodonderhoud'),
        ('p', 'Justdata kondigt gepland onderhoud minimaal vijf werkdagen vooraf aan via het overeengekomen kanaal. De aankondiging vermeldt dienst, '
              'venster, gevolgen, benodigde klantactie en contactpunt. Opdrachtgever meldt waar mogelijk conflicten met kritieke bedrijfsactiviteiten. '
              'Partijen stemmen uitstel of aanpassing af.'),
        ('p', 'Bij noodonderhoud kan Justdata handelen zodra dat nodig is om ernstige verstoring of schade te beperken. Zij informeert opdrachtgever zo '
              'spoedig mogelijk over aanleiding, impact en duur en documenteert de uitvoering. Gepland en noodonderhoud worden apart geregistreerd. '
              'Onverwachte uitloop en verstoringen buiten de aangekondigde onderhoudsimpact worden als incident beoordeeld.'),
        ('h1', '7 Beveiliging, privacy en wettelijke verplichtingen'),
        ('h2', '7.1 Informatiebeveiliging en incidenten'),
        ('p', 'Partijen beschermen vertrouwelijke informatie, beperken toegang tot bevoegde personen en gebruiken gegevens voor het overeengekomen doel. '
              'De maatregelen voor beheerde diensten worden naar risico gekozen en vastgelegd. Onderwerpen zijn onder meer sterke authenticatie, '
              'minimale toegangsrechten, logging, endpointbescherming, wijzigingsbeheer en veilige beheerkanalen.'),
        ('p', 'Bij een mogelijk beveiligingsincident beperkt Justdata de impact binnen haar mandaat, stelt relevante gegevens veilig, legt acties en '
              'tijdstippen vast en informeert opdrachtgever via de aangewezen contactroute. Ingrijpende maatregelen worden afgestemd met de bevoegde '
              'klantcontactpersoon, behalve voor zover directe maatregelen binnen een vooraf overeengekomen mandaat of op grond van de wet '
              'noodzakelijk zijn. Opdrachtgever beslist over bedrijfscontinuïteit, publiekscommunicatie en eigen wettelijke meldingen.'),
        ('h2', '7.2 AVG en datalekken'),
        ('p', 'Voor zover Justdata persoonsgegevens namens opdrachtgever verwerkt, leggen partijen de verwerking vast in een verwerkersovereenkomst '
              'conform artikel 28 AVG. Daarin staan de instructies, rollen, beveiligingsmaatregelen, subverwerkers, eventuele internationale '
              'doorgiften, bijstand, controlemogelijkheden en teruggave of verwijdering. Partijen treffen passende maatregelen als bedoeld in artikel 32 AVG.'),
        ('p', 'Justdata meldt een inbreuk in verband met persoonsgegevens bij verwerking namens opdrachtgever zonder onredelijke vertraging nadat zij '
              'daarvan kennis heeft genomen. Zij verstrekt beschikbare informatie over omvang, impact, maatregelen en contactpersoon en vult deze '
              'zo nodig gefaseerd aan. De verwerkingsverantwoordelijke beoordeelt of melding aan de Autoriteit Persoonsgegevens vereist is en meldt '
              'dit zo mogelijk binnen 72 uur na kennisname indien de meldplicht geldt. De verantwoordelijke beoordeelt tevens of betrokkenen moeten '
              'worden geïnformeerd. Wettelijke meldtermijnen lopen onafhankelijk van SLA-kantooruren.'),
        ('h2', '7.3 Cyberbeveiligingswet en ketenverplichtingen'),
        ('p', 'Partijen bepalen ieder hun eigen toepasselijkheid van de Cyberbeveiligingswet (Cbw) aan de hand van activiteiten, omvang, eventuele '
              'partner- en verbonden ondernemingen en bijzondere aanwijzing of uitzonderingen. Onderdeel hiervan is de beoordeling of een partij als '
              'aanbieder van beheerde diensten of in een andere toepasselijke sector kwalificeert. Een partij die onder de wet valt, organiseert '
              'haar eigen registratie, zorgplicht en meldingen. Partijen leveren elkaar tijdig informatie die nodig is voor toepasselijke '
              'verplichtingen en leggen aanvullende keten- en meldafspraken schriftelijk vast.'),
        ('h1', '8 Back-up, herstel en beschikbaarheid'),
        ('h2', '8.1 Back-up en toezicht'),
        ('p', 'De contractbijlage per dienst bepaalt wat Justdata back-upt of bewaakt (bijlage B). Justdata registreert de uitkomsten van '
              'overeengekomen controles en escaleert fouten volgens de ernst en het risico. De taakplanning van een back-up en een geslaagde '
              'back-uptaak worden apart geregistreerd van aantoonbaar herstel.'),
        ('p', 'Een gemachtigde contactpersoon keurt herstel van klantgegevens goed en bevestigt het gewenste herstelpunt en de bestemming. Justdata '
              'beoordeelt beschikbaarheid en integriteit van het herstelpunt, voert herstel uit binnen de afgesproken scope en legt validatie en '
              'restpunten vast. Bij medische, financiële of andere gevoelige gegevens gelden de afgesproken beveiligings- en '
              'verwerkingsafspraken ook voor herstelkopieën.'),
        ('h2', '8.2 Disaster recovery'),
        ('p', 'RPO is de overeengekomen doelgrens voor het verlies aan recente gegevens: het verschil tussen het afgesproken referentietijdstip van de '
              'calamiteit en het tijdstip van het meest recente aantoonbaar bruikbare herstelpunt. RTO is de overeengekomen streeftijd voor '
              'functioneel herstel na het in bijlage B vastgelegde startmoment. RPO en RTO gelden per gespecificeerde dienst en staan los van de '
              'incidentstreefhersteltijden.'),
        ('p', 'Bij een calamiteit beoordeelt Justdata technisch herstel en beoordeelt opdrachtgever de bedrijfsimpact. Bevoegde contactpersonen besluiten '
              'over activering, prioriteiten en vrijgave. Justdata registreert de daadwerkelijke tijden, validatie, eventuele terugval en uitkomsten. '
              'Hersteltests en oefeningen volgen de frequentie en scope in bijlage B. Afwijkingen krijgen een eigenaar en vervolgactie.'),
        ('h2', '8.3 Beschikbaarheid'),
        ('p', 'Een beschikbaarheidsdoel geldt als dit per dienst schriftelijk is overeengekomen. Partijen leggen dan meetpunt, bron, meetvenster, '
              'resolutie, drempel, meetperiode en geaccepteerde uitsluitingen vast. Het percentage is 100 × (in aanmerking komende minuten minus '
              'gemeten uitvalminuten) gedeeld door de in aanmerking komende minuten. Overeengekomen uitsluitingsminuten tellen niet mee. '
              'Overlappende uitvalminuten voor dezelfde dienst tellen eenmaal mee.'),
        ('h2', '8.4 Leveranciers en ketenafhankelijkheden'),
        ('p', 'De contracthouder bepaalt wie een ticket bij een derde mag openen. Justdata coördineert binnen de afgesproken scope, legt '
              'leveranciersreferenties vast en bewaakt de terugkoppeling. Bij rechtstreeks door opdrachtgever gecontracteerde leveranciers verschaft '
              'opdrachtgever zo nodig toegang of machtiging. Justdata blijft verantwoordelijk voor eigen afgesproken acties en updates tijdens '
              'wachten op een derde.'),
        ('h1', '9 Verantwoordelijkheden en RACI'),
        ('h2', '9.1 Justdata'),
        ('p', 'Justdata registreert en behandelt incidenten, zorgt voor opvolging, onderhoudt de overeengekomen beheerinformatie en rapporteert over '
              'prestaties en afwijkingen. Zij wijst een technisch behandelaar of incidentcoördinator aan waar nodig en geeft aan welke besluiten, '
              'toegangen of medewerking voor voortgang vereist zijn.'),
        ('h2', '9.2 Opdrachtgever'),
        ('p', 'Opdrachtgever wijst bevoegde contactpersonen en vervangers aan, actualiseert contact- en systeeminformatie, meldt incidenten en stelt '
              'veilige toegang en relevante gegevens beschikbaar. Opdrachtgever beslist over bedrijfsprioriteiten, wijzigingen, gebruikersrechten, '
              'risicobesluiten, leveranciersmandaten en acceptatie van herstelde processen. Opdrachtgever informeert eigen gebruikers en voorkomt '
              'ongeautoriseerde ingrepen in beheerde onderdelen.'),
        ('h2', '9.3 Verantwoordelijkhedenmatrix'),
        ('p', 'R voert uit. A draagt de eindverantwoordelijkheid. C wordt geraadpleegd. I wordt geïnformeerd. A/R omvat beide rollen.'),
        ('tabel', ['Activiteit', 'Servicedesk', 'Specialist', 'Directie Justdata', 'Opdrachtgever', 'Derde'], [
            ['Melden en bedrijfsimpact aangeven', 'C', '', '', 'A/R', ''],
            ['Registreren, triage en updates', 'A/R', 'C', 'I', 'C', 'I'],
            ['Technisch herstel en diagnose', 'C', 'A/R', 'I', 'C', 'C'],
            ['Goedkeuring bedrijfsimpact en betaald meerwerk', 'I', 'C', 'I', 'A/R', ''],
            ['Uitvoering goedgekeurde beheerwijziging', 'I', 'A/R', '', 'C', 'C'],
            ['Coördinatie externe incidentafhandeling', 'A/R', 'C', 'I', 'C', 'R'],
            ['Back-upbewaking en hersteltest binnen scope', 'I', 'A/R', '', 'C', 'C'],
            ['Besluit over activering DR en bedrijfsacceptatie', 'I', 'C', 'C', 'A/R', 'C'],
            ['Melding datalek aan klant door verwerker', 'R', 'C', 'A', 'I', 'C'],
            ['Melding aan AP door klant als verantwoordelijke', 'I', 'C', 'I', 'A/R', ''],
            ['Rapportage en opvolging verbeterplan', 'R', 'C', 'A', 'C', ''],
            ['Besluit over over te dragen klantgegevens', 'I', 'C', 'C', 'A/R', 'C'],
        ], [2.2, 0.85, 0.8, 0.9, 1.1, 0.6]),
        ('h1', '10 Tarieven, looptijd en overdracht'),
        ('h2', '10.1 Tarieven en opdrachtverlening'),
        ('tabel', ['Inzet', 'Tarief excl. btw', 'Toepassing'], [
            ['Regulier meerwerk', f"{eur(j.get('tariefRegulier') or 0)} per uur", 'Vooraf goedgekeurd factureerbaar werk binnen het reguliere servicevenster.'],
            ['Calamiteiteninzet', f"{eur(j.get('tariefCalamiteit') or 0)} per uur", 'Geaccepteerde en geautoriseerde P1-inzet buiten kantooruren, op basis van beschikbaarheid.'],
            ['Projecten en wijzigingen op verzoek', 'Afzonderlijke opdracht', 'Scope, raming, planning, acceptatie en prijs worden vooraf vastgelegd.'],
        ], [1.2, 1, 2]),
        ('p', 'Justdata specificeert factureerbare uren per ticket of opdracht. Reiskosten, reistijd, minimumafname, afronding, materiaal en '
              'betaalcondities volgen de overeengekomen contractafspraken.'),
        ('h2', '10.2 Aansprakelijkheid en overmacht'),
        ('p', 'Voor aansprakelijkheid, eventuele beperkingen en overmacht gelden de toepasselijke algemene voorwaarden van Justdata'
              + (', zoals gewijzigd door een addendum bij de hoofdovereenkomst' if add else '') + ', gelezen in samenhang met de hoofdovereenkomst en '
              'artikel 1.2 van deze SLA. De partij die zich op overmacht beroept informeert de wederpartij zo spoedig mogelijk en beperkt de '
              'gevolgen waar redelijkerwijs mogelijk. Een afwijkende SLA-meting bepaalt op zichzelf niet de aansprakelijkheid.'),
        ('h2', '10.3 Looptijd en wijziging'),
        ('p', 'Looptijd, verlenging, opzegtermijn en wijze van beëindiging volgen de hoofdovereenkomst. Partijen leggen wijzigingen in scope, '
              'serviceniveaus, tarieven of aansprakelijkheid schriftelijk vast via bevoegde vertegenwoordigers. Zij vermelden de ingangsdatum en '
              'vervangen of nummeren gewijzigde bijlagen.'),
        ('h2', '10.4 Exit en gegevensoverdracht'),
        ('p', 'Bij beëindiging spreken partijen overdrachtsdatum, ontvanger, objecten, formaten, beveiliging, volgorde, verantwoordelijkheden, '
              'raming en acceptatie af. Waar de scope dat omvat, draagt Justdata actuele klantdocumentatie, exporteerbare klantgegevens, relevante '
              'configuraties en overdraagbare beheerrechten over. Bij verwerking namens opdrachtgever volgt teruggave of verwijdering van '
              'persoonsgegevens de verwerkersovereenkomst en de wettelijke bewaarplichten. Exitwerk wordt uitgevoerd en afgerekend volgens de '
              'hoofdovereenkomst' + (', een addendum daarbij' if add else '') + ' of een vooraf goedgekeurde opdracht.'),
        ('pagina',),
        ('h1', f'Bijlage A · Afspraken met {K}'),
        ('tabel', ['Onderdeel', 'Afspraak'], [
            ['Opdrachtgever', _partij(k)],
            ['Hoofdovereenkomst', k.get('overeenkomst') or '-'],
            ['Pakket', pakket or '-'],
            ['Omvang', k.get('omvang') or '-'],
            ['Locaties', k.get('vestigingen') or _adres(k) or '-'],
            ['Bevoegde contactpersonen', _contacten(k.get('contacten')) or '-'],
            ['Calamiteitenroute (P1 buiten kantooruren)', k.get('calamiteitenroute') or (f"Bel {j['calamiteitTel']}" if j.get('calamiteitTel') else
                                                                                         f"Bel de servicedesk ({j.get('servicedeskTel') or ''}) en volg de keuze voor spoed")],
            ['Afwijkingen van deze SLA', k.get('afwijkingen') or 'Geen'],
        ], [1.2, 2.8]),
        *_afgenomen_diensten(k),
        ('pagina',),
        ('h1', 'Bijlage B · Back-up en disaster recovery per dienst'),
    ]
    if bu.get('m365', True):
        bl.append(('tabel', ['Onderdeel', 'Dienstspecifieke afspraak'], [
            ['Dienst', 'Microsoft 365 tenant: Exchange Online, SharePoint Online, OneDrive for Business en Microsoft Teams.'],
            ['Dekking en afhankelijkheden', 'Afhankelijk van Microsoft 365, Microsoft Entra ID, internetverbinding, Microsoft-datacenters en de gekoppelde back-updienst.'],
            ['Back-upregime', f"{bu.get('frequentie') or 'Dagelijkse automatische back-up van Microsoft 365-gegevens; meerdere herstelpunten per dag waar ondersteund'}."],
            ['Opslag en bewaartermijnen', f"Bewaartermijn {bu.get('retentieDagen') or 365} dagen. Gebruikersgegevens binnen Microsoft 365 kunnen gedurende deze "
                                          'periode worden hersteld naar een beschikbaar herstelpunt.'],
            ['Beveiliging en sleutelbeheer', 'Versleuteld tijdens transport en opslag. Toegang uitsluitend voor geautoriseerde beheerders via MFA. Toegang gelogd en gecontroleerd.'],
            ['Bewaking en foutopvolging', 'Dagelijkse controle van back-upresultaten. Fouten worden geregistreerd in het ticketsysteem en opgevolgd conform deze SLA.'],
            ['Herstelautorisatie', 'Herstel naar de oorspronkelijke locatie binnen de Microsoft 365-tenant of naar een alternatieve locatie na akkoord van opdrachtgever.'],
            ['RPO en referentiepunt', f"Maximale gegevensverliesdoelstelling: {bu.get('rpoUren') or 24} uur. Referentiepunt is de laatst succesvolle back-up voor het incident."],
            ['RTO en klok', f"Streeftijd voor herstel van individuele objecten: {bu.get('rtoUren') or 8} uur binnen kantooruren. Volledige herstelacties op basis van "
                            'impact en beschikbaarheid van systemen.'],
            ['Acceptatiecriteria', 'Gegevens zijn bereikbaar, volledig hersteld, functioneel getest en geaccepteerd door opdrachtgever of proceseigenaar.'],
            ['Hersteltest en evaluatie', 'Jaarlijkse hersteltest van geselecteerde gegevens. Bevindingen worden vastgelegd en verbetermaatregelen opgevolgd.'],
            ['Verantwoordelijkheden en tarieven', 'Justdata voert herstelwerkzaamheden uit binnen de contractuele afspraken. Niet-contractueel herstelwerk '
                                                  'wordt uitgevoerd op nacalculatie tegen het geldende uurtarief.'],
        ], [1.2, 2.8]))
    if str(bu.get('overig') or '').strip():
        bl += [('h2', 'Overige back-upafspraken'), ('p', bu['overig'].strip())]
    if not bu.get('m365', True) and not str(bu.get('overig') or '').strip():
        bl.append(('p', 'Er is geen back-updienst overeengekomen. Bij afname van een back-updienst leggen partijen de afspraken in deze bijlage vast.'))
    rijen = [['Justdata SLA', f'Versie {versie} / {datum}'], ['Hoofdovereenkomst', k.get('overeenkomst') or '-'],
             ['Algemene voorwaarden Justdata', f"Van toepassing vanaf {datum_nl(j.get('avDatum'))}"],
             ['Verwerkersovereenkomst', datum]]
    if add:
        rijen.append(['Addendum bij de hoofdovereenkomst', datum_nl(k.get('addendumDatum')) or datum])
    rijen.append(['Ingangsdatum SLA', datum_nl(k.get('ingangsdatum'))])
    bl += [
        ('pagina',),
        ('h1', 'Vaststelling en ondertekening'),
        ('p', 'Met ondertekening leggen partijen de toepasselijkheid van deze SLA en de hieronder aangeduide bijlagen vast binnen de hoofdovereenkomst. '
              'De ondertekenaars vermelden hun bevoegdheid en de overeengekomen ingangsdatum.'),
        ('tabel', ['Document', 'Versie, datum en referentie'], rijen, [1.4, 2.6]),
        ('h2', 'Handtekeningen'),
        _teken(j, k, datum),
    ]
    return {'key': 'sla', 'titel': 'Service Level Agreement', 'kop': f'SLA {versie} {K}',
            'bestand': f'SLA Justdata en {K}', 'blokken': bl}


# ---------------------------------------------------------------- Offerte (v2.104.12): eerste document in het salestraject
OFFERTE_INTRO = ('Bedankt voor het prettige gesprek en de mogelijkheid om een offerte uit te brengen. Hierbij ontvangt u ons voorstel voor '
                 'het beheer en de beveiliging van uw ICT-omgeving, met de tarieven en voorwaarden. Heeft u vragen of wilt u iets aanpassen, '
                 'neem dan gerust contact met ons op.')
KLUS_INTRO = ('Bedankt voor het prettige gesprek en de mogelijkheid om een offerte uit te brengen. Hierbij ontvangt u ons voorstel voor '
              'de levering en de werkzaamheden, met de prijzen en voorwaarden. Dit is een eenmalige opdracht. Heeft u vragen of wilt u iets '
              'aanpassen, neem dan gerust contact met ons op.')
PERIODE = {'maand': '/mnd', 'jaar': '/jaar', 'eenmalig': ''}


KLUS_CODES = ('P', 'L', 'S', 'X')
KLUS_VOORWAARDEN = ('Dit is een eenmalige opdracht: er is geen contract met een looptijd of verlenging. Hardware wordt na akkoord besteld en bij '
                    'levering gefactureerd; werkzaamheden worden na uitvoering gefactureerd volgens deze offerte.')   # hardware/producten, arbeid, eenmalige kosten
# v2.139: eenmalige opdracht met een abonnement erbij (bijv. een router met een beveiligingsabonnement per jaar)
KLUS_INTRO_ABO = KLUS_INTRO.replace('Dit is een eenmalige opdracht.', 'Dit is een eenmalige opdracht, met een doorlopend abonnement erbij.')
KLUS_VOORWAARDEN_ABO = ('Hardware wordt na akkoord besteld en bij levering gefactureerd; werkzaamheden worden na uitvoering gefactureerd volgens deze '
                        'offerte. De abonnementen in deze offerte lopen door en worden per maand, of per jaar vooraf, gefactureerd.')


def is_klus(o: dict) -> bool:
    """v2.122.11: eenmalige opdracht (producten, werk, inrichting) of doorlopend contract (pakket, licenties, abonnementen)?
    Keuze in de offerte (`soort` 'klus' / 'contract'); zonder keuze: klus als alle regels hardware, arbeid of eenmalig zijn.
    Een klus heeft geen looptijd, verlenging of ingangsdatum: alles is eenmalig."""
    soort = str((o or {}).get('soort') or '')
    regels = [r for r in (o or {}).get('regels') or [] if str(r.get('naam') or '').strip()]
    if soort == 'klus':
        return True
    if soort == 'contract':   # v2.123: een 'contract' zonder één doorlopende regel is een eenmalige opdracht (nooit looptijd of verlenging)
        return bool(regels) and all(r.get('periode') == 'eenmalig' for r in regels)
    return any(not klus_abo(r) for r in regels) and all(
        str(r.get('code') or '')[:1].upper() in KLUS_CODES or r.get('periode') == 'eenmalig' or klus_abo(r) for r in regels)


def klus_abo(r: dict) -> bool:
    """v2.139: bewust gekozen abonnement (per maand / per jaar) in een eenmalige opdracht. Alleen met het merkteken `abo` uit de offerte: in
    oude offertes stond 'maand' er soms per ongeluk. Pakketregels en arbeid zijn in een eenmalige opdracht nooit doorlopend."""
    return bool(r.get('abo')) and r.get('periode') in ('maand', 'jaar') and str(r.get('code') or '')[:1].upper() not in ('B', 'V', 'E', 'L')


def klus_regels(regels: list[dict]) -> list[dict]:
    """Bij een klus is alles eenmalig (ook arbeid die per ongeluk 'per maand' stond), behalve een bewust gekozen abonnement (klus_abo)."""
    return [dict(r) if klus_abo(r) else {**r, 'periode': 'eenmalig'} for r in regels or []]


def op_volgorde(regels: list[dict]) -> list[tuple]:
    """[(groep, regel, product)] zoals het in de offerte staat: per groep, en een abonnement dat bij een product hoort (`bij` = de artikelcode
    van dat product) direct onder dat product."""
    prod: dict = {}
    for r in regels:
        code = str(r.get('code') or '')
        if code[:1].upper() == 'P' and not r.get('bij'):
            prod.setdefault(code, r)

    def ouder(r):
        return prod.get(str(r['bij'])) if r.get('bij') else None
    uit = []
    for r in sorted((r for r in regels if not ouder(r)), key=lambda x: _groep_volgorde(groep_van(x))):
        g = groep_van(r)
        uit.append((g, r, None))
        uit += [(g, x, r) for x in regels if ouder(x) is r]
    return uit


def bij_tekst(r: dict, product: dict | None) -> str:
    """Omschrijving van een regel; bij een gekoppeld abonnement eerst waar het bij hoort."""
    oms = str(r.get('omschrijving') or '')
    if not product:
        return oms
    soort = {'maand': 'Abonnement per maand', 'jaar': 'Abonnement per jaar'}.get(r.get('periode'), 'Hoort')
    return f"{soort} bij {str(product.get('naam') or '').strip()}" + (f" · {oms}" if oms else '')


def offerte_totalen(regels: list[dict]) -> dict:
    t = {'maand': 0.0, 'jaar': 0.0, 'eenmalig': 0.0}
    for r in regels or []:
        try:
            t[r.get('periode') if r.get('periode') in t else 'maand'] += float(r.get('prijs') or 0) * float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            continue
    return {k: round(v, 2) for k, v in t.items()}


def offerte(k: dict, j: dict) -> dict:
    o = k.get('offerte') or {}
    K = k.get('naam') or k.get('kort') or ''
    datum = datum_nl(k.get('documentdatum'), True)
    nummer = o.get('nummer') or ''
    titel = o.get('titel') or 'Offerte systeembeheer'
    regels = [r for r in o.get('regels') or [] if str(r.get('naam') or '').strip()]
    klus = is_klus(o)
    if klus:
        regels = klus_regels(regels)
    klus_met_abo = klus and any(klus_abo(r) for r in regels)
    tot = offerte_totalen(regels)
    aan = [K]
    if k.get('ondertekenaar'):
        aan.append(f"t.a.v. {k['ondertekenaar']}")
    if _adres(k):
        aan.append(_adres(k))
    contact = ' · '.join(p for p in (o.get('email') or '', o.get('telefoon') or '') if p)
    if contact:
        aan.append(contact)
    gegevens = [['Aan', '\n'.join(aan)], ['Van', f"{j.get('naam')}{(' (' + j['handelsnaam'] + ')') if j.get('handelsnaam') else ''}, {_adres(j)}"],
                ['Datum', datum]]
    if nummer:
        gegevens.append(['Offertenummer', nummer])
    if o.get('geldigDagen'):
        gegevens.append(['Geldig tot', datum_nl(_plus_dagen(k.get('documentdatum'), int(o['geldigDagen'])), True)])
    if klus:
        gegevens.append(['Soort opdracht', 'Eenmalige opdracht met abonnement' if klus_met_abo else 'Eenmalige opdracht (geen contract of looptijd)'])
        if o.get('uitvoerdatum'):
            gegevens.append(['Gewenste uitvoering', datum_nl(o.get('uitvoerdatum'), True)])
    else:
        if o.get('looptijdMaanden'):
            gegevens.append(['Looptijd', f"{int(o['looptijdMaanden'])} maanden, daarna steeds stilzwijgend met dezelfde periode verlengd"
                             if o.get('verlengen') is True else f"{int(o['looptijdMaanden'])} maanden"])
        if k.get('ingangsdatum'):
            gegevens.append(['Gewenste ingangsdatum', datum_nl(k.get('ingangsdatum'), True)])
    rijen = []
    vorige = None
    for g, r, product in op_volgorde(regels):   # v2.109: per groep (pakket, licenties, abonnementen, ...)
        if g != vorige:
            rijen.append(['', g.upper(), '', '', ''])
            vorige = g
        p = PERIODE.get(r.get('periode') or 'maand', '/mnd')
        naam = str(r.get('naam') or '') + (f"\n{bij_tekst(r, product)}" if bij_tekst(r, product) else '')
        aantal = r.get('aantal') or 0
        aantal = int(aantal) if float(aantal).is_integer() else aantal
        rijen.append([str(r.get('code') or ''), naam, str(aantal), f"{eur(r.get('prijs'))}{p}", f"{eur(float(r.get('prijs') or 0) * float(r.get('aantal') or 0))}{p}"])
    bl = [('titel', titel, f'{K} • {datum}', o.get('intro') or (KLUS_INTRO_ABO if klus_met_abo else KLUS_INTRO if klus else OFFERTE_INTRO)),
          ('tabel', ['Gegevens', ''], gegevens, [1, 3.2]),
          ('h2', 'Producten en diensten'),
          ('tabel', ['Artikel', 'Omschrijving', 'Aantal', 'Prijs', 'Totaal'], rijen or [['', 'Nog geen regels', '', '', '']], [0.8, 3.2, 0.6, 1.1, 1.1])]
    som = [[l, w] for l, w in (('Eenmalig', eur(tot['eenmalig']) if tot['eenmalig'] else ''), ('Maandelijks', f"{eur(tot['maand'])}/mnd" if tot['maand'] else ''),
                               ('Jaarlijks (vooraf)', f"{eur(tot['jaar'])}/jaar" if tot['jaar'] else '')) if w]
    if som:
        bl.append(('tabel', ['Totaal', 'Bedrag (excl. btw)'], som, [3.2, 1.4]))
    tr = tarieven(o)
    bl += [('h2', 'Tarieven arbeid'), ('tabel', ['Soort werk', 'Tarief (excl. btw)'],
            [['Level 1 support (eerste lijn: vragen, storingen, gebruikers en werkplekken)', f"{eur(tr['l1'])} per uur"],
             ['Level 2 support (tweede lijn: servers, netwerk, security en projecten)', f"{eur(tr['l2'])} per uur"]], [3.2, 1.4]),
           ('klein', 'Meerwerk buiten deze offerte wordt per kwartier gefactureerd tegen deze tarieven.' if klus else
                     'Werk dat niet onder het pakket valt (of zonder pakket) wordt per kwartier gefactureerd tegen deze tarieven.')]
    bl.append(('klein', 'Alle bedragen zijn exclusief btw. Licenties van Microsoft volgen de prijzen en voorwaarden van Microsoft; '
                        'een jaarcommitment kan tussentijds niet worden verlaagd.'))
    if o.get('inbegrepen'):
        bl += [('h2', 'Wat is inbegrepen'), ('lijst', [str(x) for x in o['inbegrepen'] if str(x).strip()])]
    if str(o.get('opmerkingen') or '').strip():
        bl += [('h2', 'Toelichting'), ('p', str(o['opmerkingen']).strip())]
    bl += [('h2', 'Voorwaarden'),
           ('p', f"Op deze offerte en de overeenkomst die daaruit volgt zijn de {j.get('avTitel') or 'algemene voorwaarden'} van "
                 f"{j.get('naam') or 'Justdata'} van toepassing{(', versie van ' + datum_nl(j.get('avDatum'), True)) if j.get('avDatum') else ''}. "
                 + (KLUS_VOORWAARDEN_ABO if klus_met_abo else KLUS_VOORWAARDEN if klus else 'Na akkoord ontvangt u de geheimhoudingsovereenkomst, de verwerkersovereenkomst en de Service Level Agreement, '
                    'die samen met deze offerte de overeenkomst vormen.')),
           ('h2', 'Akkoord en ondertekening'),
           ('p', f'Door ondertekening gaat {K} akkoord met deze offerte' + (' en geeft opdracht voor de uitvoering.' if klus else '.')),
           _teken(j, k, datum_nl(k.get('documentdatum')))]
    return {'key': 'offerte', 'titel': titel, 'kop': f'{titel} {K}'.strip(), 'bestand': f"Offerte {nummer + ' ' if nummer else ''}Justdata - {k.get('kort') or K}",
            'blokken': bl, 'offerte': _offerte_model(k, j, o, regels, tot, titel, nummer)}


GROEP = {'B': 'Beheerpakket', 'V': 'Beheerpakket', 'E': 'Beheerpakket', 'M': 'Microsoft 365-licenties', 'A': 'Abonnementen', 'T': 'Telefonie',
         'D': 'Overige diensten', 'L': 'Arbeid', 'P': 'Hardware en producten', 'S': 'Eenmalige kosten', 'X': 'Eenmalige kosten'}
GROEP_VOLGORDE = ['Beheerpakket', 'Microsoft 365-licenties', 'Abonnementen', 'Telefonie', 'Overige diensten', 'Arbeid', 'Hardware en producten', 'Eenmalige kosten']
TARIEVEN = {'l1': 75.0, 'l2': 127.5}   # v2.109: uurtarieven arbeid (Level 1 / Level 2), per offerte aan te passen (offerte.tarieven)
GROEP_UITLEG = {'Beheerpakket': 'systeembeheer, support en beveiliging', 'Microsoft 365-licenties': 'via Pax8, per licentie',
                'Abonnementen': 'o.a. telefoon- en tabletbeheer, Secudoc', 'Telefonie': 'vaste telefonie en mobiel',
                'Overige diensten': 'losse diensten', 'Arbeid': 'uren tegen het tarief Level 1 of Level 2', 'Hardware en producten': 'eenmalig, levering na akkoord',
                'Eenmalige kosten': 'inrichting, migratie en projecturen'}


def _afgenomen_diensten(k: dict) -> list:
    """v2.109: SLA bijlage A: de doorlopende diensten uit de offerte (pakket, licenties, abonnementen, telefonie, diensten) en de
    tarieven voor arbeid. Hardware en eenmalige kosten horen niet bij de SLA."""
    o = k.get('offerte') or {}
    rijen = []
    for r in sorted(o.get('regels') or [], key=lambda x: _groep_volgorde(groep_van(x))):
        if not str(r.get('naam') or '').strip() or r.get('periode') == 'eenmalig' or groep_van(r) in ('Hardware en producten', 'Eenmalige kosten'):
            continue
        try:
            aantal = float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            aantal = 0
        rijen.append([groep_van(r), str(r.get('naam') or ''), (str(int(aantal)) if aantal.is_integer() else str(aantal).replace('.', ','))
                      + (' uur' if groep_van(r) == 'Arbeid' else '')])
    tr = tarieven(o)
    uit = []
    if rijen:
        uit += [('h2', 'Afgenomen diensten'), ('tabel', ['Soort', 'Dienst', 'Aantal'], rijen, [1.2, 2.4, 0.6])]
    uit += [('h2', 'Tarieven arbeid'),
            ('tabel', ['Soort werk', 'Tarief (excl. btw)'], [['Level 1 support (eerste lijn)', f"{eur(tr['l1'])} per uur"],
                                                             ['Level 2 support (tweede lijn)', f"{eur(tr['l2'])} per uur"]], [2.8, 1.2]),
            ('klein', 'Werk buiten het pakket wordt per kwartier gefactureerd tegen deze tarieven.')]
    return uit


def groep_van(r: dict) -> str:
    """Groep van een offerteregel: op de artikelcode (P = hardware/producten, T = telefonie ook als ze eenmalig zijn), anders eenmalig."""
    code = str(r.get('code') or '')[:1].upper()
    if code in ('P', 'T', 'L'):
        return GROEP[code]
    if r.get('periode') == 'eenmalig':
        return 'Eenmalige kosten'
    return GROEP.get(code, 'Overige diensten') if code else 'Overige diensten'


def _groep_volgorde(g: str) -> int:
    return GROEP_VOLGORDE.index(g) if g in GROEP_VOLGORDE else len(GROEP_VOLGORDE)
NIVEAU_NAAM = {'none': 'Basis', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++', 'tm': 'Geen pakket (op nacalculatie)'}


def _offerte_model(k: dict, j: dict, o: dict, regels: list, tot: dict, titel: str, nummer: str) -> dict:
    """Gegevens voor de offerte-PDF (h_offerte_pdf): v2.104.13, combinatie van de pakketofferte en de offerte systeembeheer."""
    import re as _re

    from .h_offerte_pdf import eur2, uitleg
    from .h_prijzen import INBEGREPEN
    K = k.get('naam') or k.get('kort') or ''
    klus = is_klus(o)
    met_abo = klus and any(klus_abo(r) for r in regels)
    per = {'maand': '/mnd', 'jaar': '/jaar', 'eenmalig': ''}
    groepen: dict = {}
    sub: dict = {}
    for g, r, product in op_volgorde(regels):
        periode = r.get('periode') if r.get('periode') in per else 'maand'
        code = str(r.get('code') or '')
        try:
            prijs, aantal = float(r.get('prijs') or 0), float(r.get('aantal') or 0)
        except (TypeError, ValueError):
            prijs, aantal = 0.0, 0.0
        groepen.setdefault(g, []).append({'code': code, 'naam': str(r.get('naam') or ''), 'omschrijving': bij_tekst(r, product),
                                          'aantal': str(int(aantal) if aantal.is_integer() else aantal).replace('.', ',') + (' uur' if code[:1].upper() == 'L' else ''),
                                          'prijs': eur2(prijs) + ('/uur' if code[:1].upper() == 'L' and periode == 'eenmalig' else per[periode]), 'totaal': eur2(prijs * aantal) + per[periode]})
        s = sub.setdefault(g, {})
        s[periode] = s.get(periode, 0) + prijs * aantal
    lijst = []
    for g in GROEP_VOLGORDE + [x for x in groepen if x not in GROEP_VOLGORDE]:
        if g in groepen:
            per_sub = {**per, 'eenmalig': '' if g == 'Eenmalige kosten' else ' eenmalig'}
            uitl = GROEP_UITLEG.get(g, '')
            if g == 'Hardware en producten' and any(sub[g].get(x) for x in ('maand', 'jaar')):
                uitl = 'levering na akkoord, met abonnement'
            lijst.append({'titel': g, 'uitleg': uitl, 'aantal': len(groepen[g]), 'regels': groepen[g],
                          'subtotaal': ' + '.join(eur2(v) + per_sub[p] for p, v in sub[g].items() if v) or eur2(0)})
    # configuratie: niveau en omvang (uit de samenstelling, anders de gegevens van de klant)
    niveau = o.get('niveau') or k.get('pakket') or ''
    gebruikers = o.get('gebruikers')
    servers = o.get('servers')
    if gebruikers in (None, '') and k.get('omvang'):
        m = _re.search(r'(\d+)\s*gebruiker', str(k['omvang']))
        gebruikers = int(m.group(1)) if m else None
        m = _re.search(r'(\d+)\s*server', str(k['omvang']))
        servers = int(m.group(1)) if m else servers
    config = [('Aantal gebruikers', gebruikers if gebruikers not in (None, '') else ''), ('Servers', servers if servers else 'Geen'),
              ('Beveiligingspakket', NIVEAU_NAAM.get(niveau, '') or ('Op maat' if lijst else ''))]
    if o.get('looptijdMaanden'):
        config.append(('Looptijd', f"{int(o['looptijdMaanden'])} maanden"))
    if klus:   # eenmalige opdracht: geen pakket, gebruikers of looptijd
        uren = sum(float(r.get('aantal') or 0) for r in regels if str(r.get('code') or '')[:1].upper() == 'L')
        hw = sum(1 for r in regels if str(r.get('code') or '')[:1].upper() == 'P' and not klus_abo(r))
        n_abo = sum(1 for r in regels if klus_abo(r))
        config = [('Soort opdracht', 'Eenmalig, met abonnement' if n_abo else 'Eenmalig'), ('Contract', '' if n_abo else 'Geen (geen looptijd)'),
                  ('Abonnementen', f'{n_abo} (doorlopend)' if n_abo else ''),
                  ('Hardware', f"{hw} product(en)" if hw else ''), ('Arbeid', (f"{uren:g} uur".replace('.', ',')) if uren else ''),
                  ('Gewenste uitvoering', datum_nl(o.get('uitvoerdatum'), True) if o.get('uitvoerdatum') else '')]
    config = [(a, b) for a, b in config if b not in (None, '')]
    licenties = []
    for r in groepen.get('Microsoft 365-licenties', []):
        termijn = ''
        n = r['naam']
        for woord, label in (('jaar-jaar', 'jaarlijks vooraf'), ('jaarlijks vooraf', 'jaarlijks vooraf'), ('maand-jaar', 'jaarcontract'),
                             ('jaarcommitment', 'jaarcontract'), ('maand-maand', 'flexibel'), ('maandelijks opzegbaar', 'flexibel')):
            if woord in n.lower():
                termijn = label
                n = _re.sub(r'\s*\([^)]*\)\s*$', '', n)
                break
        licenties.append(f"{n}: {r['aantal']}x{(' ' + termijn) if termijn else ''}")
    if klus:
        hw_t = sum(float(r.get('prijs') or 0) * float(r.get('aantal') or 0) for r in regels if str(r.get('code') or '')[:1].upper() == 'P' and not klus_abo(r))
        tegels = [('Totaal', eur2(tot['eenmalig']), 'eenmalig, excl. btw', True), ('Hardware en producten', eur2(hw_t), 'bij levering', False),
                  ('Werkzaamheden', eur2(tot['eenmalig'] - hw_t), 'na uitvoering', False)]
        if met_abo:   # v2.139: abonnementsbedragen horen naast het eenmalige totaal, nooit erbij opgeteld
            tegels = [('Eenmalig totaal', eur2(tot['eenmalig']), 'hardware en werk, excl. btw', True)]
            if tot['maand']:
                tegels.append(('Abonnement per maand', eur2(tot['maand']), 'per maand, excl. btw', False))
            if tot['jaar']:
                tegels.append(('Abonnement per jaar', eur2(tot['jaar']), 'per jaar vooraf, excl. btw', False))
    else:
        tegels = [('Maandelijks totaal', eur2(tot['maand']), 'per maand, excl. btw', True)]
    if not klus:
        tegels.append(('Eenmalige kosten', eur2(tot['eenmalig']), 'setup, inrichting en migratie' if tot['eenmalig'] else 'geen', False))
        if tot['jaar']:
            tegels.append(('Jaarlijks (vooraf)', eur2(tot['jaar']), 'jaarlicenties, eens per jaar', False))
        else:
            tegels.append(('Eerste jaar totaal', eur2(tot['eenmalig'] + 12 * tot['maand']), 'eenmalig + 12 maanden', False))
    som = [(lab, w, h) for lab, w, h in (('Eenmalig', eur2(tot['eenmalig']) if tot['eenmalig'] else '', False),
                                          ('Maandelijks', f"{eur2(tot['maand'])}/mnd" if tot['maand'] else '', True),
                                          ('Jaarlijks (vooraf)', f"{eur2(tot['jaar'])}/jaar" if tot['jaar'] else '', False)) if w]
    # wat is inbegrepen: per niveau en per organisatie / gebruiker / server, met uitleg; handmatige regels erachter
    gekozen = [str(x).strip() for x in o.get('inbegrepen') or [] if str(x).strip()]
    secties, gehad = [], set()
    if niveau in ('none', 'extra', 'extraPlus'):
        servers_aan = bool(servers)
        for nv in dict.fromkeys(('none', niveau)):
            ib = INBEGREPEN.get(nv) or {}
            for deel, label in (('org', 'per organisatie'), ('user', 'per gebruiker'), ('server', 'per server')):
                if deel == 'server' and not servers_aan:
                    continue
                items = [x for x in ib.get(deel) or [] if (not gekozen or x in gekozen) and (nv, deel, x) not in gehad]
                gehad.update((nv, deel, x) for x in items)
                if items:
                    secties.append({'titel': f"{'Inbegrepen' if nv == 'none' else NIVEAU_NAAM[nv]} - {label}", 'items': [(x, uitleg(x)) for x in items]})
    al = {x for s in secties for x, _ in s['items']}
    rest = [x for x in gekozen if x not in al]
    if rest:
        secties.append({'titel': 'Ook inbegrepen' if secties else 'Wat is inbegrepen', 'items': [(x, uitleg(x)) for x in rest]})
    meta = [('Offertenummer', nummer), ('Datum', datum_nl(k.get('documentdatum'), True)),
            ('Geldig tot', datum_nl(_plus_dagen(k.get('documentdatum'), int(o['geldigDagen'])), True) if o.get('geldigDagen') else ''),
            ('Ingangsdatum', datum_nl(k.get('ingangsdatum'), True) if k.get('ingangsdatum') and not klus else ''),
            ('Soort' if klus else 'Looptijd', 'Eenmalig + abonnement' if met_abo else 'Eenmalige opdracht' if klus else (f"{int(o['looptijdMaanden'])} mnd" + (', verlengt' if o.get('verlengen') is True else ''))
             if o.get('looptijdMaanden') else '')]
    voorwaarden = (f"Op deze offerte en de overeenkomst die daaruit volgt zijn de {j.get('avTitel') or 'algemene voorwaarden'} van "
                   f"{j.get('naam') or 'Justdata'} van toepassing{(', versie van ' + datum_nl(j.get('avDatum'), True)) if j.get('avDatum') else ''}. "
                   + (KLUS_VOORWAARDEN_ABO if met_abo else KLUS_VOORWAARDEN if klus else
                      (f"De looptijd is {int(o['looptijdMaanden'])} maanden" + (', daarna wordt de overeenkomst steeds stilzwijgend met dezelfde periode verlengd'
                                                                              if o.get('verlengen') is True else '') + '. ' if o.get('looptijdMaanden') else '')
                      + 'Na akkoord ontvangt u de geheimhoudingsovereenkomst, de verwerkersovereenkomst en de Service Level Agreement, '
                        'die samen met deze offerte de overeenkomst vormen.'))
    teken = []
    if str(j.get('ondertekenaar') or '').strip():
        teken.append((0, {'voor': f"Voor {j.get('naam') or 'Justdata B.V.'}", 'naam': j.get('ondertekenaar') or '', 'functie': j.get('functie') or '',
                          'plaats': j.get('plaats') or '', 'datum': datum_nl(k.get('documentdatum'))}))
    teken.append((1, {'voor': f"Voor {k.get('kort') or K}", 'naam': k.get('ondertekenaar') or '', 'functie': k.get('functie') or '',
                      'plaats': '', 'datum': ''}))
    return {'titel': titel, 'nummer': nummer, 'datum': datum_nl(k.get('documentdatum'), True), 'geldigDagen': int(o.get('geldigDagen') or 30),
            'geldigTot': datum_nl(_plus_dagen(k.get('documentdatum'), int(o['geldigDagen'])), True) if o.get('geldigDagen') else '',
            'intro': o.get('intro') or (KLUS_INTRO_ABO if met_abo else KLUS_INTRO if klus else OFFERTE_INTRO), 'akkoord': bool(o.get('akkoord')), 'klus': klus, 'abo': met_abo,
            'klant': {'naam': K, 'tav': f"t.a.v. {k['ondertekenaar']}" if k.get('ondertekenaar') else '', 'adres': _adres(k),
                      'email': o.get('email') or '', 'telefoon': o.get('telefoon') or ''},
            'meta': meta, 'config': config, 'licenties': licenties, 'tegels': tegels, 'groepen': lijst, 'som': som, 'inbegrepen': secties,
            'opmerkingen': str(o.get('opmerkingen') or '').strip(), 'voorwaarden': voorwaarden, 'ondertekening': teken,
            'tarieven': tarieven(o)}


def tarieven(o: dict) -> dict:
    """Uurtarieven arbeid voor de offerte: Level 1 en Level 2 (standaard EUR 75 en EUR 127,50, per offerte aan te passen)."""
    t = dict(TARIEVEN)
    for k in t:
        try:
            v = float(((o or {}).get('tarieven') or {}).get(k) or 0)
            if v > 0:
                t[k] = v
        except (TypeError, ValueError):
            pass
    return t


def _plus_dagen(s, n: int) -> str:
    from datetime import timedelta
    try:
        d = datetime.fromisoformat(str(s)[:10]).date() if s else date.today()
    except ValueError:
        d = date.today()
    return (d + timedelta(days=n)).isoformat()


DOCUMENTEN = {'offerte': ('Offerte', offerte), 'nda': ('Geheimhoudingsovereenkomst (NDA)', nda), 'vwo': ('Verwerkersovereenkomst', vwo),
              'sla': ('Service Level Agreement (SLA)', sla)}
CONTRACT_DOCS = ['nda', 'vwo', 'sla']   # de contractdocumenten na akkoord op de offerte
