"""Projecttemplate 'Intune-inrichting' (v2.137.1): fasen, taken en uren, en de klantteksten voor het voortgangsrapport en het
opleveringsdocument.

- `TEMPLATES` heeft dezelfde vorm als h_projecttemplates_compliance: (naam, uitleg, fasen). De uren zijn de urenschatting voor het werk
  van begin tot eind (voorbereiden, inrichten, testen, begeleiden, documenteren) bij een klant tot ongeveer 25 computers.
- Het inrichten zelf doe je bij Microsoft 365 > Apparaten > Standaardinrichting; die knop ('istandaard') staat bij elke taak die daar hoort.
- `onderdelen(c, d)`: wat er bij de klant is ingericht, gelezen uit Intune (std.stand); lukt lezen niet, dan volgens de afgeronde taken.
Teksten in dit bestand gaan naar de klant: gewone taal, geen productnamen van ons beheer, geen klantnamen (openbare bouwrepo).
"""
from __future__ import annotations

import logging

from .clients import ApiFout
from .context import API, Ctx

log = logging.getLogger('m365beheer')
SI = 'istandaard'

INTUNE = [
    ('1. Voorbereiding en inventarisatie', 0, 5, [
        ('Intake: wensen, planning en contactpersoon', 1, 'Wie beslist, hoeveel computers, welke programma\'s en welke mappen mensen nodig hebben, en wanneer het uitkomt.', ['bedrijf'], ['intake', 'intune-keuzes'], []),
        ('Licenties controleren en toewijzen', 0.5, 'Elke medewerker met een computer heeft een licentie met Intune nodig (Microsoft 365 Business Premium).', ['lic', 'pax8'], [], []),
        ('Computers inventariseren', 1, 'Windows-versie, Home of Pro, leeftijd, wie hem gebruikt en of hij al in beheer is. Te oude computers met de klant bespreken.', ['rmm', 'bitlocker'], [], []),
        ('Bestaande instellingen in kaart brengen', 1.5, 'Welke profielen, programma\'s en groepsbeleid er al zijn, en wat dubbel of tegenstrijdig is.', [SI, 'iprofielen', 'iapps'], [], []),
        ('Proefgroep en planning afspreken', 0.5, 'Twee tot vier medewerkers uit verschillende afdelingen; datum voor de proef en de uitrol.', ['klantbericht'], ['intune-keuzes'], []),
    ]),
    ('2. Basis: inschrijving, beheer en beveiliging', 5, 10, [
        ('Automatische inschrijving inrichten', 0.5, 'Computers komen vanzelf in beheer zodra een medewerker zich aanmeldt met het werkaccount.', [SI, 'iinschrijving'], [], []),
        ('Autopilot inrichten voor nieuwe computers', 2, 'Profiel, vaste computernaam en met de klant kiezen: wel of geen inrichtingsscherm waarop de medewerker wacht tot alles klaar is.', [SI, 'autopilot'], [], []),
        ('Bestaande computers inschrijven en duidelijk benoemen', 1, 'Alle zakelijke computers in beheer, met een herkenbare naam.', [SI, 'intune'], [], []),
        ('Windows-updates inrichten', 1.5, 'Updates automatisch en buiten werktijd, met een uiterste datum voor herstarten.', [SI], [], []),
        ('Schijfversleuteling (BitLocker) inrichten', 1.5, 'Versleuteling zonder vragen aan de gebruiker; herstelsleutel veilig bewaard in Microsoft Entra.', [SI, 'bitlocker'], [], []),
        ('Windows Hello inrichten', 1, 'Inloggen met gezicht, vinger of pincode.', [SI, 'iinschrijving'], [], []),
        ('Beheer en bewaking op elke computer', 1, 'Datto RMM komt vanzelf op elke zakelijke computer, bij de juiste klant.', [SI, 'rmm'], [], []),
    ]),
    ('3. Programma\'s', 8, 12, [
        ('Microsoft 365 Apps klaarzetten', 1, 'Nederlandstalig, juiste versie bij de licentie, updates automatisch.', [SI, 'iapps'], [], []),
        ('PDF-lezer en browser klaarzetten', 0.5, 'Foxit PDF Reader en Microsoft Edge.', [SI, 'iapps'], [], []),
        ('Overige programma\'s van de klant toevoegen', 1.5, 'Branchesoftware en andere programma\'s uit de keuzelijst; installatie en bijwerken testen.', ['iapps'], ['intune-keuzes'], []),
    ]),
    ('4. Instellingen voor de medewerkers', 10, 14, [
        ('OneDrive: automatisch aanmelden en mappen beschermen', 1.5, 'Bureaublad, Documenten en Afbeeldingen staan veilig in de cloud.', [SI], [], []),
        ('Teams-mappen in Verkenner', 1.5, 'Per team kiezen welke mappen medewerkers vanzelf in Verkenner krijgen; de ledenlijst van het team bepaalt wie.', [SI, 'spmappen'], ['intune-keuzes'], []),
        ('Office en Outlook instellen', 1, 'Aanmelden zonder vragen en standaard bestandsformaten.', [SI], [], []),
        ('Edge instellen: Google, favorietenbalk en aanmelden', 1, 'Zoeken met Google, favorietenbalk in beeld, aangemeld met het werkaccount.', [SI], [], []),
    ]),
    ('5. Testen met de proefgroep', 14, 19, [
        ('Proefgroep inrichten en begeleiden', 1.5, 'Instellingen eerst alleen voor de proefgroep; ervaringen ophalen.', [SI, 'klantbericht'], ['intune-controle'], []),
        ('Nieuwe computer van begin tot eind testen', 1.5, 'Een lege computer aanzetten, inloggen en elk onderdeel nalopen.', ['autopilot', SI], ['intune-controle'], []),
        ('Bevindingen oplossen', 1, 'Aanpassen wat niet klopt en opnieuw testen.', [SI], ['intune-controle'], []),
    ]),
    ('6. Uitrol naar alle computers', 19, 26, [
        ('Medewerkers informeren', 0.5, 'Wat er verandert, wanneer, en wat ze zelf moeten doen (pincode instellen, een keer herstarten).', ['klantbericht'], [], []),
        ('Uitrollen en opvolgen', 2.5, 'Alle computers, met controle per computer en hulp waar het niet vanzelf gaat.', [SI, 'intune', 'rmm'], [], []),
        ('Oude en dubbele instellingen opruimen', 1, 'Wat vervangen is, gaat weg; van alles is een kopie bewaard.', [SI, 'iprofielen'], [], []),
        ('Eindcontrole: versleuteling, updates en namen', 1, 'Elke schijf versleuteld met sleutel in Entra, updates lopen, elke computer een duidelijke naam.', [SI, 'bitlocker'], ['intune-controle'], []),
    ]),
    ('7. Documentatie, oplevering en nazorg', 24, 42, [
        ('Documentatie en werkinstructie nieuwe computer', 1.5, 'Wat is ingericht, de keuzes en uitzonderingen, en hoe een nieuwe computer wordt klaargezet.', ['itglue', 'documentatie'], [], []),
        ('Opleverrapport en oplevergesprek', 1, 'Rapport versturen vanuit dit project en samen doornemen.', ['klantbericht'], ['oplevering'], []),
        ('Overdracht aan de servicedesk', 0.5, 'Bijzonderheden bekend bij Level 1 en Level 2.', ['servicedesk', 'itglue'], [], []),
        ('Nazorg na twee weken', 1, 'Vragen en meldingen nalopen, achterblijvende computers oplossen.', [SI, 'klantbericht'], [], []),
    ]),
]

TEMPLATES = {'intune': ('Intune-inrichting', 'Alle computers centraal beheerd: nieuwe computers richten zichzelf in, updates en versleuteling zijn geregeld, programma\'s en '
                        'mappen staan vanzelf klaar. Van intake tot nazorg, circa 4 tot 6 weken, voor klanten tot ongeveer 25 computers.', INTUNE)}

# Voor de klant: onderdeel -> (naam, wat er nu is geregeld, wat de medewerker merkt, taken waaraan te zien is dat het klaar is)
KLANT = {
    'autopilot': ('Nieuwe computers richten zichzelf in', 'Een nieuwe computer hoeft alleen nog uit de doos: de medewerker meldt zich aan en programma\'s, instellingen en beveiliging komen vanzelf.',
                  'Bij een nieuwe computer inloggen; programma\'s en instellingen komen vanzelf, met of zonder inrichtingsscherm.', ['Autopilot inrichten voor nieuwe computers']),
    'updates': ('Windows-updates', 'Beveiligingsupdates worden automatisch geïnstalleerd, zo veel mogelijk buiten werktijd.', 'Af en toe een melding dat de computer opnieuw moet starten.', ['Windows-updates inrichten']),
    'bitlocker': ('Schijfversleuteling', 'De schijf is versleuteld. Raakt een computer kwijt of wordt hij gestolen, dan kan niemand bij de bestanden. De herstelsleutel is veilig bewaard.',
                  'Niets.', ['Schijfversleuteling (BitLocker) inrichten']),
    'hello': ('Windows Hello', 'Inloggen gaat met gezicht, vinger of pincode. Dat is sneller en veiliger dan steeds een wachtwoord typen.', 'Een keer een pincode instellen, en gezicht of vinger als de computer dat kan.', ['Windows Hello inrichten']),
    'rmm': ('Beheer en bewaking', 'Elke zakelijke computer wordt bewaakt en kan op afstand worden geholpen door onze servicedesk.', 'Niets.', ['Beheer en bewaking op elke computer']),
    'office': ('Microsoft 365 Apps', 'Word, Excel, PowerPoint, Outlook en Teams staan vanzelf op elke nieuwe computer, in het Nederlands.', 'De programma\'s staan klaar.', ['Microsoft 365 Apps klaarzetten']),
    'foxit': ('PDF-lezer', 'Foxit PDF Reader staat klaar en houdt zichzelf bij.', 'Een programma om pdf-bestanden te openen.', ['PDF-lezer en browser klaarzetten']),
    'edge': ('Browser', 'Microsoft Edge staat klaar en houdt zichzelf bij.', 'Niets.', ['PDF-lezer en browser klaarzetten']),
    'onedrive': ('Bestanden veilig in de cloud', 'Bureaublad, Documenten en Afbeeldingen worden bewaard in OneDrive. Gaat een computer stuk, dan staan de bestanden er nog.',
                 'De mappen blijven op dezelfde plek; bestanden zijn ook op een andere computer te openen.', ['OneDrive: automatisch aanmelden en mappen beschermen']),
    'teams': ('Teams-mappen in Verkenner', 'De gekozen mappen van Teams staan vanzelf in Verkenner. Wie lid is van het team ziet de map; wie het team verlaat niet meer.',
              'Bestanden van het team openen vanuit Verkenner, zoals een gewone map.', ['Teams-mappen in Verkenner']),
    'officebeleid': ('Office en Outlook', 'Aanmelden gaat vanzelf en bestanden worden in de gewone Office-formaten bewaard.', 'Geen vragen meer bij de eerste keer openen.', ['Office en Outlook instellen']),
    'edgebeleid': ('Browserinstellingen', 'Zoeken gaat met Google, de favorietenbalk staat in beeld en medewerkers zijn aangemeld met hun werkaccount.', 'Favorieten gaan mee naar een andere computer.',
                   ['Edge instellen: Google, favorietenbalk en aanmelden']),
}


def _klant_stand(c: Ctx, company_id, bedrijf: str) -> dict:
    """{onderdeel: ok|deels|mist|...} plus 'cijfers' uit Intune van de klant. De testmodus vervangt dit."""
    from .context import Ctx as _Ctx
    from .h_automatisering import _klant_openen
    from .h_omgevingen import tenant_van
    k = tenant_van(c.staat, company_id, bedrijf)
    if not k or k.get('access') is False:
        raise ApiFout('Microsoft 365 van deze klant is niet gekoppeld.')
    cx = _Ctx(c.staat, 'pr.rapport', _klant_openen(c.staat, k['id'], k.get('name') or bedrijf).id)
    return _vorm(API['std.stand'](cx, {'fresh': True}), lambda: API['std.teams.stand'](cx, {}))


def _vorm(s: dict, teams) -> dict:
    uit = {p['key']: p['state'] for p in s['parts']}
    try:
        uit['teams'] = 'ok' if teams()['active'] else 'mist'
    except Exception as e:  # noqa: BLE001 - zonder Teams-stand gaat de rest gewoon door
        log.info('Intune-rapport: Teams-mappen niet gelezen: %s', e)
    b = s.get('bitlocker') or {}
    return {'delen': uit, 'computers': s.get('devices') or 0, 'versleuteld': b.get('encrypted'), 'schijven': b.get('total')}


def onderdelen(c: Ctx, d: dict) -> dict:
    """{items: [{title, what, notice, state: klaar|deels|open}], numbers: [(label, waarde)], live: bool}"""
    p = d['project']
    try:
        st = _klant_stand(c, p.get('companyId'), p.get('company') or '')
    except Exception as e:  # noqa: BLE001 - het rapport komt er altijd, dan volgens de taken
        log.info('Intune-rapport %s: stand niet gelezen: %s', p.get('id'), e)
        st = None
    af = {str(t['title']).strip().lower() for t in d['tasks'] if t.get('done')}
    bekend = {str(t['title']).strip().lower() for t in d['tasks']}
    items = []
    for k, (titel, wat, merkt, taken) in KLANT.items():
        laag = [t.lower() for t in taken if t.lower() in bekend]
        s = (st or {}).get('delen', {}).get(k)
        if st and s is None and k != 'teams':   # neemt de klant niet af
            continue
        if not laag and s not in ('ok', 'deels', 'anders'):   # taak bewust uit het project gehaald en niet ingericht
            continue
        klaar = s == 'ok' if s else bool(laag) and all(t in af for t in laag)
        items.append({'key': k, 'title': titel, 'what': wat, 'notice': merkt, 'state': 'klaar' if klaar else 'deels' if s in ('deels', 'anders') else 'open'})
    cijfers = []
    if st and st['computers']:
        cijfers.append(('Computers in beheer', str(st['computers'])))
        if st.get('schijven'):
            cijfers.append(('Schijven versleuteld', f"{st['versleuteld']} van {st['schijven']}"))
    return {'items': items, 'numbers': cijfers, 'live': st is not None}


def sjabloon(o: dict) -> dict:
    """Hoofdstukken van het opleveringsdocument die bij elke Intune-inrichting hetzelfde zijn opgebouwd."""
    klaar = [x for x in o['items'] if x['state'] == 'klaar']
    rest = [x for x in o['items'] if x['state'] != 'klaar']
    return {
        'aanleiding': ('Doel van dit project is dat elke computer op dezelfde manier veilig is ingericht en centraal wordt beheerd. Een nieuwe computer is daardoor snel klaar voor gebruik, '
                       'updates en beveiliging lopen vanzelf en bestanden staan veilig in de cloud.'),
        'opgeleverd': '\n'.join(f"- {x['title']}: {x['what']}" for x in klaar),
        'technisch': '\n'.join([f"# {x['title']}\n- {x['what']}" for x in klaar] + (['# Aantallen'] + [f'- {a}: {b}' for a, b in o['numbers']] if o['numbers'] else [])),
        'gebruikers': '\n'.join(f"- {x['title']}: {x['notice']}" for x in klaar if x['notice'] != 'Niets.'),
        'beheer': ('Wij bewaken de computers en houden Windows en de programma\'s actueel. Instellingen wijzigen wij centraal, zodat ze voor iedereen gelijk blijven.\n\n'
                   '# Wat wij van u vragen\n- Meld nieuwe medewerkers en nieuwe computers op tijd, dan staat alles klaar.\n- Geef het direct door als een computer kwijt of gestolen is; wij kunnen hem dan op afstand wissen.\n'
                   '- Laat computers regelmatig aan staan en herstarten, zodat updates kunnen worden afgerond.'),
        **({'aanbevelingen': '\n'.join(f"- {x['title']} is nog niet (volledig) geregeld. Wij stemmen met u af of en wanneer dit gebeurt." for x in rest)} if rest else {}),
    }
