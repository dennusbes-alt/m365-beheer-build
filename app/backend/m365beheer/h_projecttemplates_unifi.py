"""Projecttemplates 'UniFi-netwerk' (v2.143): een nieuw netwerk of een vervanging met UniFi, in drie varianten:
router (gateway), router + switches, router + switches + wifi (access points). Elke variant bevat alles van de variant ervoor.

- `TEMPLATES` heeft dezelfde vorm als h_projecttemplates_intune/compliance: (naam, uitleg, fasen met (taak, uren, uitleg, app, info, meting)).
- `netwerk(c, company_id)`: de UniFi-sites van de klant (Bewaking > Netwerk, toewijzing of naam) met apparaten, netwerken en wifi;
  daarmee volgt de app het project (kompasstap 'Netwerk in UniFi'), het opleverrapport en het netwerkdocument.
- Documenten voor de klant (huisstijl, via pr.bericht): netwerkontwerp (`ontwerp_pdf`: uit de lijst 'Netwerkontwerp' en de producten
  op het project, vóór de installatie) en het netwerkdocument zoals opgeleverd (`netwerk_pdf`: live uit UniFi, h_unifi_pdf).
Teksten in dit bestand gaan naar de klant: gewone taal, geen klantnamen (openbare bouwrepo). Wifi-wachtwoorden gaan nooit in een document.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
UN = 'unifi'
VARIANTEN = {'r': 'router', 's': 'router en switches', 'w': 'router, switches en wifi'}
VOLGORDE = ['r', 's', 'w']

# (fase, vanaf dag, tot dag, [(variant, taak, uren, uitleg, app, info, meting)])
FASEN = [
    ('1. Intake en ontwerp', 0, 7, [
        ('r', 'Intake: wensen, locatie en contactpersoon', 1, 'Wie beslist, wat er nu niet goed gaat, wat er moet komen en wanneer het mag (buiten werktijd?).', ['bedrijf', 'klantbericht'], ['intake', 'unifi-ontwerp'], []),
        ('r', 'Huidig netwerk inventariseren', 1.5, 'Internetverbinding en provider, modem/router, kabels en meterkast, vaste adressen (printers, server, camera\'s), VPN en wat er aan het netwerk hangt.', ['rmm', 'unifi', 'vastleggen'], ['unifi-ontwerp'], []),
        ('r', 'Netwerkontwerp maken: adressen, netwerken en beveiliging', 2, 'IP-plan, gescheiden netwerken (kantoor, gasten, apparaten, telefonie), firewallregels en VPN. Komt in het netwerkontwerp voor de klant.', ['vastleggen'], ['unifi-ontwerp'], []),
        ('s', 'Switches bepalen: poorten, PoE en plaats in de kast', 1, 'Aantal aansluitingen met reserve, stroom via de kabel (PoE) voor access points, telefoons en camera\'s, rackruimte en uplinks.', ['vastleggen'], ['unifi-ontwerp'], []),
        ('w', 'Wifi-dekking bepalen en access points plaatsen (site survey)', 2, 'Per ruimte dekking en aantal gebruikers, plaats en montage van de access points, bekabeling naar elk punt.', ['vastleggen'], ['unifi-ontwerp'], []),
        ('r', 'Netwerkontwerp en planning met de klant afstemmen', 1, 'Netwerkontwerp (PDF) en planning vanuit dit project sturen en akkoord vragen.', ['klantbericht'], [], []),
    ]),
    ('2. Bestellen en voorbereiden', 5, 14, [
        ('r', 'Producten op het project zetten en bestellen', 0.5, 'UniFi-gateway' + ', eventueel switches, access points, montagemateriaal en patchkabels. Wat binnenkomt staat op het project en wordt gefactureerd.', ['producten', 'bedrijf'], [], []),
        ('r', 'Internetverbinding regelen met de provider', 1, 'Vast IP-adres, PPPoE-gegevens of modem in bridge, en het moment van overzetten. Bij een nieuwe verbinding de opleverdatum vastleggen.', ['vastleggen'], ['unifi-ontwerp'], []),
        ('r', 'Console voorbereiden en firmware bijwerken', 1, 'UniFi-site aanmaken onder Justdata, apparaten adopteren en bijwerken, site koppelen aan de klant in Bewaking > Netwerk.', [UN], [], []),
        ('r', 'Configuratie vooraf klaarzetten', 2, 'Netwerken, DHCP, firewallregels, VPN en (bij wifi) de wifi-netwerken volgens het ontwerp.', [UN], ['unifi-ontwerp'], []),
        ('r', 'Afspraak voor de installatie inplannen', 0.5, 'Service call op de installatietaak, in de agenda van de monteur en een uitnodiging aan de contactpersoon van de klant.', ['afspraak'], [], []),
        ('r', 'Medewerkers informeren over de overstap', 0.5, 'Wanneer het internet even weg is, wat er verandert (nieuwe wifi-naam en wachtwoord) en wat ze zelf moeten doen.', ['klantbericht'], [], []),
    ]),
    ('3. Installatie op locatie', 12, 18, [
        ('r', 'Router plaatsen en internet overzetten', 2, 'Gateway plaatsen, internet overzetten, controleren dat alles weer online komt.', [UN], [], []),
        ('s', 'Switches plaatsen, patchen en labelen', 2, 'Switches in de kast, aansluitingen patchen en labelen volgens het ontwerp, uplinks naar de router.', [UN], [], []),
        ('w', 'Access points ophangen en in gebruik nemen', 2, 'Access points monteren, aansluiten op PoE, adopteren en de wifi-netwerken uitzenden.', [UN], [], []),
        ('r', 'Apparaten met een vast adres overzetten', 1, 'Printers, server, NAS, camera\'s en telefonie: vaste adressen en reserveringen volgens het IP-plan.', [UN, 'rmm'], [], []),
        ('r', 'Oude apparatuur weghalen of terugsturen', 0.5, 'Oude router/modem van de provider terug, oude switches en access points weg (met de klant afgesproken).', [], [], []),
    ]),
    ('4. Testen en controle', 16, 20, [
        ('r', 'Internet, snelheid en bereikbaarheid testen', 0.5, 'Snelheid, vertraging, vast IP en bereikbaarheid van diensten van buitenaf (als die er zijn).', [UN], ['unifi-controle'], []),
        ('r', 'Netwerken en firewallregels testen', 1, 'Gasten kunnen niet bij kantoor, apparaten alleen waar het moet, printen en de server werken.', [UN], ['unifi-controle'], []),
        ('s', 'Poorten, PoE en uplinks controleren', 0.5, 'Alle aansluitingen werken op de juiste snelheid, PoE-apparaten krijgen stroom, geen fouten op de poorten.', [UN], ['unifi-controle'], []),
        ('w', 'Wifi-dekking en overstappen tussen access points testen', 1, 'In elke ruimte goed signaal en vlot overstappen tijdens het lopen; gastnetwerk werkt.', [UN], ['unifi-controle'], []),
        ('r', 'VPN testen', 0.5, 'Thuiswerkers en eventuele andere locaties maken verbinding.', [UN], ['unifi-controle'], []),
    ]),
    ('5. Documentatie, oplevering en nazorg', 18, 32, [
        ('r', 'Netwerk uitlezen en documentatie maken in IT Glue', 1, 'De app leest het netwerk uit UniFi (apparaten, netwerken, wifi, VPN) en zet het in de documentatie van de klant. Wachtwoorden in IT Glue Passwords.', [UN, 'itglue', 'documentatie'], [], []),
        ('r', 'Netwerkdocument naar de klant sturen', 0.5, 'Het netwerk zoals het is opgeleverd, als PDF in huisstijl, vanuit dit project.', [UN, 'klantbericht'], [], []),
        ('r', 'Bewaking en meldingen aanzetten', 0.5, 'Uitval van internet of apparaten komt bij de servicedesk binnen; firmware-updates in het onderhoud.', [UN, 'servicedesk'], [], []),
        ('r', 'Opleverrapport en oplevergesprek', 1, 'Opleverdocument versturen vanuit dit project en samen doornemen.', ['klantbericht'], ['oplevering'], []),
        ('r', 'Overdracht aan de servicedesk', 0.5, 'Bijzonderheden van dit netwerk bekend bij Level 1 en Level 2.', ['servicedesk', 'itglue'], [], []),
        ('r', 'Nazorg na twee weken', 0.5, 'Storingen en meldingen nalopen, wifi-klachten oplossen, firmware controleren.', [UN, 'klantbericht'], [], []),
    ]),
]

_UITLEG = {
    'r': 'Een nieuwe UniFi-router (gateway) met firewall en VPN: snel en veilig internet, gescheiden netwerken, centraal beheerd en bewaakt. Van intake tot nazorg, circa 3 tot 4 weken.',
    's': 'Een nieuwe UniFi-router met firewall en VPN en beheerde switches (met stroom via de kabel voor access points, telefoons en camera\'s): een netwerk dat centraal beheerd en bewaakt wordt. Circa 3 tot 5 weken.',
    'w': 'Een compleet UniFi-netwerk: router met firewall en VPN, beheerde switches en wifi met access points voor dekking in het hele pand, inclusief gastnetwerk. Centraal beheerd en bewaakt. Circa 4 tot 6 weken.',
}


def fasen_voor(variant: str) -> list:
    mag = set(VOLGORDE[:VOLGORDE.index(variant) + 1])
    uit = []
    for titel, van, tot, taken in FASEN:
        t = [(n, u, d, app, info, met) for v, n, u, d, app, info, met in taken if v in mag]
        if t:
            uit.append((titel, van, tot, t))
    return uit


TEMPLATES = {f'unifi-{k}': (f'UniFi-netwerk: {VARIANTEN[k]}', _UITLEG[k], fasen_voor(k)) for k in VOLGORDE}
SOORTEN = set(TEMPLATES)

# ---------------------------------------------------------------- klanttaal per onderdeel
# onderdeel -> (naam, wat er nu is geregeld, wat de medewerker merkt, varianten, taaktitels)
KLANT = {
    'router': ('Router en firewall', 'Een nieuwe UniFi-router regelt het internet en beschermt het netwerk met een firewall. Hij wordt door ons bewaakt en bijgewerkt.',
               'Na de overstap werkt alles zoals voorheen, alleen sneller en stabieler.', 'r', ['Router plaatsen en internet overzetten']),
    'netwerken': ('Gescheiden netwerken', 'Kantoor, gasten en apparaten (zoals printers, camera\'s en telefonie) hebben elk een eigen netwerk. Gaat er op één netwerk iets mis, dan blijft de rest veilig.',
                  'Gasten gebruiken het gastnetwerk en kunnen niet bij bestanden of printers van kantoor.', 'r', ['Netwerken en firewallregels testen']),
    'vpn': ('Veilig op afstand werken (VPN)', 'Medewerkers en eventuele andere locaties maken een versleutelde verbinding met kantoor.', 'Thuiswerkers maken verbinding met de VPN zoals uitgelegd.', 'r', ['VPN testen']),
    'switches': ('Beheerde switches', 'De aansluitingen in de kast zijn vervangen door beheerde switches. Access points, telefoons en camera\'s krijgen stroom via de netwerkkabel.',
                 'Niets; vaste aansluitingen werken zoals voorheen.', 's', ['Switches plaatsen, patchen en labelen']),
    'wifi': ('Wifi in het hele pand', 'Access points zorgen voor goede wifi in elke ruimte. Lopend van ruimte naar ruimte blijft de verbinding behouden. Er is een apart gastnetwerk.',
             'Een keer verbinden met de nieuwe wifi-naam en het nieuwe wachtwoord.', 'w', ['Access points ophangen en in gebruik nemen']),
    'beheer': ('Beheer en bewaking', 'Het netwerk staat in ons beheer: uitval van internet of apparaten zien wij direct en firmware houden wij actueel.',
               'Niets. Merkt u toch een storing, meld het dan bij de servicedesk.', 'r', ['Bewaking en meldingen aanzetten']),
}


def variant_van(taken: list[dict]) -> str:
    titels = ' '.join(str(t.get('title') or '').lower() for t in taken)
    return 'w' if re.search(r'access point|wifi-dekking', titels) else 's' if 'switch' in titels else 'r'


# ---------------------------------------------------------------- UniFi van de klant
def netwerk(c: Ctx, company_id, naam: str = '') -> dict:
    """{configured, sites: [details van un.site], error?}. Klant = sites met dit Autotask-bedrijf (Bewaking > Netwerk). Nooit een fout."""
    try:
        k = API['un.klant'](c, {'companyId': company_id})
    except Exception as e:  # noqa: BLE001
        return {'configured': True, 'sites': [], 'error': str(e)}
    if not k.get('configured'):
        return {'configured': False, 'sites': []}
    uit = []
    for s in (k.get('sites') or [])[:6]:
        try:
            uit.append(API['un.site'](c, {'key': s['key']}))
        except Exception as e:  # noqa: BLE001
            log.info('UniFi-site %s voor project: %s', s.get('name'), e)
            uit.append({'site': s, 'devices': [], 'networks': [], 'wifi': [], 'vpn': [], 'clients': [], 'error': str(e)})
    return {'configured': True, 'sites': uit, 'error': k.get('error') or ''}


def tellen(net: dict) -> dict:
    devs = [d for s in net.get('sites') or [] for d in s.get('devices') or []]
    n = {'gateway': 0, 'switch': 0, 'ap': 0, 'overig': 0}
    for d in devs:
        n[d.get('kind') or 'overig'] = n.get(d.get('kind') or 'overig', 0) + 1
    off = [d for d in devs if d.get('state') and d['state'] not in ('ONLINE', 'CONNECTED')]
    upd = [d for d in devs if d.get('updatable')]
    nets = [x for s in net.get('sites') or [] for x in s.get('networks') or []]
    wifi = [x for s in net.get('sites') or [] for x in s.get('wifi') or []]
    vpn = [x for s in net.get('sites') or [] for x in (s.get('vpn') or []) + (s.get('tunnels') or [])]
    return {'sites': len(net.get('sites') or []), 'gateways': n['gateway'], 'switches': n['switch'], 'aps': n['ap'], 'offline': len(off), 'updates': len(upd),
            'networks': len(nets), 'wifi': len(wifi), 'openWifi': sum(1 for w in wifi if str(w.get('security') or '').upper() in ('OPEN', 'NONE')),
            'vpn': len(vpn), 'clients': sum(len(s.get('clients') or []) for s in net.get('sites') or []),
            'offlineNames': [d.get('name') or d.get('model') for d in off][:6]}


def kompas_stap(c: Ctx, d: dict, st: dict) -> dict | None:
    """Stap 'Netwerk in UniFi' voor het projectkompas: site gekoppeld, apparaten volgens de variant, alles online, document verstuurd."""
    p = d.get('project') or {}
    variant = variant_van(d.get('tasks') or [])
    net = netwerk(c, p.get('companyId'), p.get('company') or '')
    if not net['configured']:
        return {'state': 'open', 'text': 'De UniFi-koppeling is nog niet ingericht (Instellingen > UniFi). Daarna leest de app het netwerk van de klant uit.', 'detail': [], 'action': {'kind': 'unifi', 'label': 'Netwerk openen'}}
    if not net['sites']:
        return {'state': 'bezig', 'text': 'Nog geen UniFi-site gekoppeld aan deze klant. Voeg de console toe onder Justdata en koppel de site aan de klant in Bewaking > Netwerk; '
                                          'daarna leest de app het netwerk uit en maakt hij de documentatie.', 'detail': [], 'action': {'kind': 'unifi', 'label': 'Site koppelen'}}
    t = tellen(net)
    mist = []
    if not t['gateways']:
        mist.append('Nog geen router (gateway) in de site')
    if variant in ('s', 'w') and not t['switches']:
        mist.append('Nog geen switch in de site')
    if variant == 'w' and not t['aps']:
        mist.append('Nog geen access point in de site')
    if t['offline']:
        mist.append(f"Offline: {', '.join(t['offlineNames'])}")
    if t['updates']:
        mist.append(f"{t['updates']} apparaat/apparaten met een firmware-update")
    if t['openWifi']:
        mist.append(f"{t['openWifi']} wifi-netwerk(en) zonder wachtwoord")
    tekst = (f"{t['sites']} site(s): {t['gateways']} router(s), {t['switches']} switch(es), {t['aps']} access point(s), {t['networks']} netwerk(en), "
             f"{t['wifi']} wifi-netwerk(en), {t['clients']} verbonden apparaten.")
    verstuurd = any(x.get('phaseId') == 'netwerk' or x.get('network') for x in st.get('comm') or [])
    if mist:
        return {'state': 'bezig', 'text': tekst + ' Nog te doen staat hieronder.', 'detail': mist, 'action': {'kind': 'unifi', 'label': 'Netwerk openen'}}
    if not verstuurd:
        return {'state': 'open', 'text': tekst + ' Alles is online: stuur de klant het netwerkdocument.', 'detail': [],
                'action': {'kind': 'bericht', 'start': {'kind': 'netwerk', 'phaseId': 'netwerk', 'bijlagen': ['netwerk']}, 'label': 'Netwerkdocument sturen'}}
    return {'state': 'ok', 'text': tekst + ' Netwerkdocument is naar de klant gestuurd.', 'detail': [], 'action': {'kind': 'unifi', 'label': 'Netwerk openen'}}


# ---------------------------------------------------------------- opleverrapport
def onderdelen(c: Ctx, d: dict) -> dict:
    """{items: [{title, what, notice, state}], numbers, live} voor het voortgangsrapport en het opleveringsdocument."""
    p = d['project']
    variant = variant_van(d['tasks'])
    try:
        net = netwerk(c, p.get('companyId'), p.get('company') or '')
        t = tellen(net) if net['sites'] else None
    except Exception as e:  # noqa: BLE001
        log.info('UniFi-rapport %s: %s', p.get('id'), e)
        t = None
    af = {str(x['title']).strip().lower() for x in d['tasks'] if x.get('done')}
    live = {'router': t and t['gateways'] > 0, 'switches': t and t['switches'] > 0, 'wifi': t and t['aps'] > 0, 'netwerken': t and t['networks'] > 1, 'vpn': t and t['vpn'] > 0}
    mag = set(VOLGORDE[:VOLGORDE.index(variant) + 1])
    items = []
    for k, (titel, wat, merkt, v, taken) in KLANT.items():
        if v not in mag:
            continue
        klaar = bool(live.get(k)) if t and k in live and live.get(k) else all(x.lower() in af for x in taken)
        items.append({'key': k, 'title': titel, 'what': wat, 'notice': merkt, 'state': 'klaar' if klaar else 'open'})
    cijfers = []
    if t:
        cijfers = [(a, str(b)) for a, b in (('Routers', t['gateways']), ('Switches', t['switches']), ('Access points', t['aps']), ('Netwerken', t['networks']),
                                            ('Wifi-netwerken', t['wifi']), ('Verbonden apparaten', t['clients'])) if b]
    return {'items': items, 'numbers': cijfers, 'live': t is not None}


def sjabloon(o: dict) -> dict:
    klaar = [x for x in o['items'] if x['state'] == 'klaar']
    rest = [x for x in o['items'] if x['state'] != 'klaar']
    return {
        'aanleiding': 'Doel van dit project is een snel, stabiel en veilig netwerk dat centraal wordt beheerd en bewaakt, zodat storingen snel worden gezien en opgelost.',
        'opgeleverd': '\n'.join(f"- {x['title']}: {x['what']}" for x in klaar),
        'technisch': '\n'.join([f"# {x['title']}\n- {x['what']}" for x in klaar] + (['# Aantallen'] + [f'- {a}: {b}' for a, b in o['numbers']] if o['numbers'] else [])
                               + ['# Documentatie', '- Het netwerk (apparaten, netwerken, wifi en VPN) staat in onze documentatie en in het netwerkdocument dat u van ons heeft ontvangen.']),
        'gebruikers': '\n'.join(f"- {x['title']}: {x['notice']}" for x in klaar if not x['notice'].startswith('Niets')),
        'beheer': ('Wij bewaken het netwerk en houden de firmware actueel. Uitval van internet of apparaten zien wij direct. Wijzigingen (nieuwe aansluiting, extra wifi, '
                   'een apparaat met een vast adres) regelen wij via de servicedesk.\n\n# Wat wij van u vragen\n- Zet de netwerkapparatuur niet zelf uit en verplaats geen kabels in de kast.\n'
                   '- Deel het wifi-wachtwoord van kantoor niet met gasten; zij gebruiken het gastnetwerk.\n- Meld een nieuwe internetverbinding of een verhuizing op tijd.'),
        **({'aanbevelingen': '\n'.join(f"- {x['title']} is nog niet (volledig) geregeld. Wij stemmen met u af of en wanneer dit gebeurt." for x in rest)} if rest else {}),
    }


# ---------------------------------------------------------------- documenten voor de klant
def _veilig(s: str) -> str:
    return re.sub(r'[^\w\- ]+', '', s or '').strip().replace(' ', '-') or 'klant'


def netwerk_pdf(c: Ctx, d: dict) -> tuple[bytes, str]:
    """Het netwerk zoals opgeleverd, live uit UniFi (zelfde rapport als Bewaking > Netwerk, zonder wachtwoorden)."""
    from .h_unifi_pdf import maak_pdf
    p = d['project']
    net = netwerk(c, p.get('companyId'), p.get('company') or '')
    if not net['configured']:
        raise ApiFout('De UniFi-koppeling is nog niet ingericht (Instellingen > UniFi).')
    if not net['sites']:
        raise ApiFout('Er is nog geen UniFi-site aan deze klant gekoppeld (Bewaking > Netwerk).')
    klant = p.get('company') or net['sites'][0]['site'].get('company') or ''
    return maak_pdf(klant, net['sites'], False), f"Netwerkdocument-{_veilig(klant)}-{datetime.now():%Y-%m-%d}.pdf"


def ontwerp_pdf(d: dict, info: dict, producten: list[dict], door: dict) -> tuple[bytes, str]:
    """Netwerkontwerp voor de klant (vóór de installatie): uit de lijst 'Netwerkontwerp' en de producten op het project."""
    from fpdf import FPDF

    from .h_projectklant import _justdata, _lang
    from .h_rapport import CYAAN, GRIJS, LEI, MAP, NAVY
    p = d['project']
    klant = p.get('company') or ''
    o = info.get('unifi-ontwerp') or {}
    variant = variant_van(d['tasks'])
    j = _justdata()
    L, R = 16, 194
    W = R - L
    titel = 'Netwerkontwerp'

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            self.cell(W * 0.75, 4, f"{j.get('handelsnaam') or j.get('naam') or 'Justdata'}  ·  {titel}  ·  {klant}")
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    pdf = Pdf(format='A4')
    pdf.set_auto_page_break(True, margin=20)
    pdf.set_margins(L, 18, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        pdf.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    pdf.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    pdf.alias_nb_pages()
    pdf.set_title(f'{titel} - {klant}')
    pdf.add_page()
    pdf.image(str(MAP / 'logo.png'), x=L, y=12, h=11)
    pdf.set_font('Lato', '', 8.5)
    pdf.set_text_color(*GRIJS)
    pdf.set_xy(100, 14)
    pdf.cell(R - 100, 4, _lang(datetime.now().strftime('%Y-%m-%d')), align='R')
    pdf.set_y(32)
    pdf.set_font('Lato', 'B', 9)
    pdf.set_text_color(*CYAAN)
    pdf.cell(W, 5, 'NETWERKONTWERP', new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('LatoBlack', '', 20)
    pdf.set_text_color(*NAVY)
    pdf.multi_cell(W, 9.5, f"Uw nieuwe netwerk: {VARIANTEN[variant]}", new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Lato', '', 10.5)
    pdf.set_text_color(*LEI)
    pdf.cell(W, 6, f"{klant}  ·  project {p.get('name') or ''}", new_x='LMARGIN', new_y='NEXT')
    pdf.ln(3)

    def kop(t):
        if pdf.get_y() > pdf.h - 50:
            pdf.add_page()
        pdf.ln(2)
        pdf.set_fill_color(*CYAAN)
        pdf.rect(L, pdf.get_y() + 1, 1.4, 5.5, 'F')
        pdf.set_x(L + 4)
        pdf.set_font('Lato', 'B', 12)
        pdf.set_text_color(*NAVY)
        pdf.cell(W - 4, 7.5, t, new_x='LMARGIN', new_y='NEXT')
        pdf.set_font('Lato', '', 9.6)
        pdf.set_text_color(*LEI)

    def tekst(t):
        pdf.multi_cell(W, 5, t, new_x='LMARGIN', new_y='NEXT', markdown=True)

    def tabel(kol, rijen, br):
        if not rijen:
            return
        pdf.set_font('Lato', 'B', 8.8)
        pdf.set_fill_color(234, 241, 247)
        pdf.set_text_color(*NAVY)
        for i, k in enumerate(kol):
            pdf.cell(br[i], 6.5, k, fill=True)
        pdf.ln()
        pdf.set_font('Lato', '', 8.8)
        pdf.set_text_color(*LEI)
        for r in rijen:
            if pdf.get_y() > pdf.h - 28:
                pdf.add_page()
            for i, w in enumerate(r):
                pdf.cell(br[i], 6, str(w or '')[:int(br[i] / 1.7)], border='B')
            pdf.ln()
        pdf.ln(2)

    tekst('In dit document leest u hoe uw nieuwe netwerk wordt opgebouwd: welke apparatuur er komt, hoe het netwerk is ingedeeld en beveiligd, hoe de overstap verloopt '
          'en wat u van ons kunt verwachten. Wilt u het doorlezen en laten weten of u akkoord bent? Dan plannen wij de installatie in.')
    kop('Wat er komt')
    for k, (t, wat, _m, v, _t) in KLANT.items():
        if VOLGORDE.index(v) <= VOLGORDE.index(variant):
            tekst(f'**{t}.** {wat}')
    if producten:
        kop('Apparatuur')
        tabel(['Product', 'Aantal'], [(x.get('name'), x.get('qty')) for x in producten], [W - 30, 30])

    def veld(k):
        v = o.get(k)
        return v.strip() if isinstance(v, str) else v

    if veld('internet'):
        kop('Internetverbinding')
        tekst(str(veld('internet')))
    nets = veld('netwerken')
    if isinstance(nets, list) and nets:
        kop('Indeling van het netwerk')
        tekst('Het netwerk wordt verdeeld in gescheiden netwerken. Apparaten op verschillende netwerken kunnen alleen bij elkaar waar dat nodig is.')
        tabel(['Netwerk', 'Voor', 'Adressen', 'VLAN'], [(r.get('Netwerk'), r.get('Voor'), r.get('Adresbereik'), r.get('VLAN')) for r in nets if any(r.values())],
              [W * 0.24, W * 0.36, W * 0.26, W * 0.14])
    wifi = veld('wifi')
    if variant == 'w' and isinstance(wifi, list) and wifi:
        kop('Wifi')
        tekst('De wachtwoorden ontvangt u apart van ons; ze staan bewust niet in dit document.')
        tabel(['Wifi-naam', 'Voor', 'Netwerk'], [(r.get('Wifi-naam'), r.get('Voor'), r.get('Netwerk')) for r in wifi if any(r.values())], [W * 0.34, W * 0.4, W * 0.26])
    if variant == 'w' and veld('dekking'):
        tekst(f"**Dekking en access points.** {veld('dekking')}")
    if variant in ('s', 'w') and veld('switches'):
        kop('Switches en aansluitingen')
        tekst(str(veld('switches')))
    vast = veld('vast')
    if isinstance(vast, list) and vast:
        kop('Apparaten met een vast adres')
        tabel(['Apparaat', 'Adres', 'Netwerk'], [(r.get('Apparaat'), r.get('IP-adres'), r.get('Netwerk')) for r in vast if any(r.values())], [W * 0.44, W * 0.28, W * 0.28])
    if veld('vpn'):
        kop('Op afstand werken (VPN)')
        tekst(str(veld('vpn')))
    kop('Beveiliging')
    tekst('- Een firewall laat alleen verkeer door dat nodig is; van buitenaf is het netwerk niet bereikbaar, tenzij dat bewust is afgesproken.\n'
          '- Gasten en apparaten zoals camera\'s en slimme apparaten staan op een eigen netwerk en kunnen niet bij bestanden of computers van kantoor.\n'
          '- Alle apparatuur wordt bijgewerkt met de nieuwste firmware en door ons bewaakt.')
    kop('De overstap')
    tekst((f"**Moment.** {veld('overstap')}\n" if veld('overstap') else '')
          + 'Tijdens het overzetten is het internet korte tijd niet beschikbaar. Wij stemmen het moment met u af en informeren uw medewerkers vooraf: '
            'wat er verandert, wanneer, en wat ze zelf moeten doen (bijvoorbeeld een keer verbinden met de nieuwe wifi).')
    if veld('bijzonderheden'):
        kop('Bijzonderheden')
        tekst(str(veld('bijzonderheden')))
    kop('Na de oplevering')
    tekst('U ontvangt van ons het netwerkdocument met het netwerk zoals het is opgeleverd. Het netwerk staat daarna in ons beheer: storingen en wijzigingen meldt u bij de servicedesk.')
    pdf.ln(4)
    pdf.set_font('Lato', '', 9)
    pdf.set_text_color(*GRIJS)
    pdf.multi_cell(W, 4.6, f"Opgesteld door {door.get('name') or ''}{(' (' + door['mail'] + ')') if door.get('mail') else ''}.", new_x='LMARGIN', new_y='NEXT')
    return bytes(pdf.output()), f"Netwerkontwerp-{_veilig(klant)}-{datetime.now():%Y-%m-%d}.pdf"


def pdf_voor(c: Ctx, pid: int, soort: str, door: dict) -> tuple[bytes, str]:
    """soort 'netwerk' (zoals opgeleverd, live uit UniFi) of 'netwerk-ontwerp'."""
    from .h_projectwerk import lees
    d = API['pr.project'](c, {'id': pid})
    if soort == 'netwerk':
        return netwerk_pdf(c, d)
    try:
        pr = API['vr.project'](c, {'projectId': pid})
        prod = [{'name': x.get('name'), 'qty': x.get('qty')} for x in pr.get('charges') or []] + \
               [{'name': x.get('name') or x.get('product') or '', 'qty': x.get('qty')} for x in pr.get('orders') or [] if x.get('status') != 'binnen']
    except Exception as e:  # noqa: BLE001 - zonder producten komt het ontwerp er ook
        log.info('Producten voor netwerkontwerp %s: %s', pid, e)
        prod = []
    return ontwerp_pdf(d, lees(pid).get('info') or {}, prod, door)


@api('pr.netwerk')
def pr_netwerk(c: Ctx, b: dict) -> dict:
    """{projectId}: UniFi van de klant van dit project, kort (voor de kaart in het project)."""
    _zet_auth(c)
    d = API['pr.project'](c, {'id': int(b['projectId'])})
    p = d['project']
    net = netwerk(c, p.get('companyId'), p.get('company') or '')
    return {'configured': net['configured'], 'variant': variant_van(d['tasks']), 'variantName': VARIANTEN[variant_van(d['tasks'])],
            'counts': tellen(net) if net['sites'] else None, 'sites': [{'key': s['site'].get('key'), 'name': s['site'].get('name'), 'url': s.get('url')} for s in net['sites']],
            'error': net.get('error') or ''}


@api('pr.netwerk.pdf')
def pr_netwerk_pdf(c: Ctx, b: dict) -> dict:
    """{projectId, kind: netwerk|netwerk-ontwerp}: voorbeeld in Downloads (en openen)."""
    from pathlib import Path

    from .h_projectklant import _ik
    from .h_rapport import _openen
    _zet_auth(c)
    data, naam = pdf_voor(c, int(b['projectId']), 'netwerk-ontwerp' if b.get('kind') == 'netwerk-ontwerp' else 'netwerk', _ik(c))
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    pad = map_ / naam
    pad.write_bytes(data)
    _openen(pad)
    return {'name': naam, 'path': str(pad)}
