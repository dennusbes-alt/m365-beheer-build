"""Offerte als PDF (v2.104.13): combinatie van de twee offertes van Justdata.

- Uitstraling en uitleg van de 'ICT Offerte' (pakketofferte): kopbalk in navy, configuratie, licenties, prijstegels en per
  pakketniveau wat er inbegrepen is (per organisatie / per gebruiker / per server) met wat het de klant oplevert.
- Kostenopbouw van de 'Offerte Systeembeheer': AAN-kaart met status, artikeltabel (artikel, omschrijving, aantal, prijs,
  totaal; maandelijks '/mnd', eenmalig apart), totaalblok Eenmalig / Maandelijks, KvK/btw/IBAN en 'Akkoord & ondertekening'.

`maak_offerte_pdf(doc, j, anker, paraaf)` krijgt het model uit h_contractdocs_tekst.offerte (doc['offerte']). Signify: dezelfde
onzichtbare ankers als de andere contractdocumenten (ANKER bovenin het handtekeningvak, PARAAF in de parafeervakjes), zodat de
offerte samen met de NDA, verwerkersovereenkomst en SLA in één envelop kan."""
from __future__ import annotations

from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY

LICHT = (244, 247, 250)
RAND = (214, 222, 232)
IJS = (230, 244, 251)        # licht cyaan (groepsregels, kaarten)
GROEN = (34, 160, 90)
ORANJE = (230, 140, 20)
NAVY_DONKER = (6, 24, 48)

# Wat elk onderdeel van een pakket de klant oplevert (eigen tekst, in gewone taal; sleutel = naam in h_prijzen.INBEGREPEN, klein)
UITLEG = {
    'beheer & monitoring netwerkcomponenten': 'Switches, routers en firewalls worden dag en nacht bewaakt. Knelpunten zien we voordat ze tot uitval leiden: '
                                              'minder storingen en geen dure spoedreparaties.',
    'documentatiesysteem': 'Alle kennis van uw ICT-omgeving staat centraal vastgelegd en hangt niet af van één persoon. Dat helpt bij '
                           'continuïteit en bij de AVG (aantoonbaar beheer).',
    'jaarlijks basis alignement (security)': 'Eén keer per jaar toetsen we uw beveiliging aan de actuele dreigingen en standaarden en bespreken '
                                             'we de prioriteiten, zodat u gericht investeert.',
    'audit: secure7': 'Een analyse van de zeven belangrijkste pijlers van uw IT-beveiliging, met een helder overzicht van waar u staat.',
    'back-up controle/strategie': 'We controleren de back-ups en hebben een herstelplan. Gaat er iets mis, dan is uw bedrijf snel weer aan het werk.',
    'rapportage': 'Periodieke rapportages die techniek vertalen naar begrijpelijke managementinformatie over prestaties en beveiliging.',
    'opvolging alerts': 'Meldingen van verdachte activiteit of fouten worden direct bekeken en opgevolgd, zodat een incident niet escaleert.',
    'monitoring desktop/notebook': 'Werkplekken worden bewaakt op prestaties en hardware. We grijpen in voordat een medewerker stilvalt.',
    'installatie (microsoft) updates': 'Updates en beveiligingspatches worden automatisch en gecontroleerd uitgerold op alle werkplekken.',
    'software t.b.v. remote ondersteuning': 'We helpen direct op afstand, waar de medewerker ook werkt: kortere storingen en geen reistijd.',
    'antivirus & anti-malware': 'Realtime bescherming tegen virussen en malware, gestopt bij de bron voordat het zich verspreidt.',
    'endpoint detection & response (edr)': 'Herkent onbekende en gerichte aanvallen aan het gedrag op de werkplek; een besmette computer kan '
                                           'direct worden geïsoleerd.',
    'ransomware detection': 'Een extra laag die gijzelsoftware herkent en stopt voordat bestanden versleuteld worden.',
    'all-in support': 'Een vast bedrag per gebruiker, hoe vaak u ook belt. Geen verrassingen op de factuur.',
    'beheer microsoft 365 intune/teams/sharepoint': 'Bedrijfsgegevens in Teams en SharePoint alleen op veilige, beheerde apparaten; apparaten '
                                                    'worden centraal ingericht met Intune.',
    'spf, dkim en dmarc monitoring': 'Bewaking van de e-mailbeveiliging van uw domein: voorkomt dat anderen mail versturen uit uw naam.',
    'jaarlijks alignement t.b.v. nis2, iso, avg': 'Jaarlijks afstemmen van uw ICT-beleid en maatregelen op NIS2, ISO 27001 en de AVG.',
    'saas alerts': 'Bewaakt Microsoft 365 op ongebruikelijk gedrag, zoals inloggen vanuit het buitenland of massaal downloaden.',
    'security awareness training': 'Korte trainingen en phishingtests: medewerkers herkennen aanvallen en worden uw menselijke firewall.',
    'bitlocker audit': 'Controle dat de schijven van alle laptops en computers versleuteld zijn; een verloren laptop is geen datalek.',
    'windows policy audit': 'Periodieke controle dat alle werkplekken aan de afgesproken beveiligingsinstellingen voldoen.',
    'endpoint detection and response': 'Gedragsdetectie en directe isolatie, ook op uw servers.',
    'vulnerability scanner': 'Scant uw servers regelmatig op bekende kwetsbaarheden en ontbrekende updates.',
    'managed unifi ultimate firewall': 'Een professionele firewall, door ons beheerd en bijgehouden.',
    'managed soc': '24/7 een Security Operations Center dat meekijkt en direct ingrijpt bij een aanval.',
    'managed soc (user focus)': 'Het SOC bewaakt ook de accounts van uw medewerkers op misbruik.',
    'jaarlijkse netwerk-pentest': 'Eén keer per jaar een gecontroleerde aanval op uw netwerk om zwakke plekken te vinden.',
    'password manager': 'Een zakelijke wachtwoordkluis voor elke medewerker: sterke, unieke wachtwoorden zonder gedoe.',
}
WAAROM = ('Deze offerte is gebaseerd op actuele marktprijzen, bewezen technologie en onze ervaring in het MKB. We combineren moderne '
          'standaarden (Microsoft 365, NIS2-gerichte beveiliging) met een praktische aanpak en vaste aanspreekpunten. De prijzen zijn '
          'transparant: u weet vooraf wat u per maand betaalt en wat eenmalig is.')
WAAROM_KLUS = ('Deze offerte is gebaseerd op actuele marktprijzen, bewezen apparatuur en onze ervaring in het MKB. U weet vooraf wat de '
               'levering en de werkzaamheden kosten; er is geen doorlopend contract.')
WAAROM_KLUS_ABO = WAAROM_KLUS.replace('; er is geen doorlopend contract.', ', en wat het abonnement per maand of per jaar kost.')
PILLS = ('ICT', 'Voip', 'Cloud', 'Web', 'Security')


def eur2(v) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v or '')
    return '€ ' + f'{x:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def uitleg(naam: str) -> str:
    return UITLEG.get(str(naam or '').strip().lower(), '')


def maak_offerte_pdf(doc: dict, j: dict, anker: bool = False, paraaf: tuple = ()) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    from .h_contractdocs_pdf import ANKER, PARAAF
    o = doc['offerte']
    concept = 'concept' in str(doc.get('kop') or '')
    L, R = 16, 194                      # marges
    W = R - L
    tel = str(j.get('servicedeskTel') or '').strip()
    adresregel = ', '.join(x for x in (str(j.get('adres') or '').strip(), ' '.join(x for x in (str(j.get('postcode') or '').strip(), str(j.get('plaats') or '').strip()) if x)) if x)
    web, mail = str(j.get('website') or '').strip(), str(j.get('email') or j.get('servicedeskMail') or '').strip()
    onder_marge = 62 if paraaf else 44

    class Pdf(FPDF):
        def header(self):
            if self.page_no() == 1:
                return
            self.image(str(MAP / 'logo.png'), x=L, y=9, h=9)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.set_xy(100, 10)
            self.cell(R - 100, 4, f"{o['titel']}{('  ·  ' + o['nummer']) if o.get('nummer') else ''}", align='R')
            self.set_xy(100, 14)
            self.cell(R - 100, 4, o['klant']['naam'], align='R')
            self.set_draw_color(*CYAAN)
            self.set_line_width(0.6)
            self.line(L, 21, L + 30, 21)
            self.set_draw_color(*RAND)
            self.set_line_width(0.2)
            self.line(L + 30, 21, R, 21)
            self.set_y(27)

        def footer(self):
            h = self.h
            if paraaf and not getattr(self, 'laatste', False):   # parafeervakjes (niet op de laatste pagina: daar de handtekening)
                bw, bh, y0 = 30, 11, h - 58
                for i, wie in enumerate(reversed(paraaf)):
                    x0 = R - bw - i * (bw + 4)
                    self.set_draw_color(*RAND)
                    self.rect(x0, y0, bw, bh, round_corners=True, corner_radius=1.5)
                    self.set_font('Lato', '', 1)
                    self.set_text_color(255, 255, 255)
                    self.set_xy(x0 + 1, y0 + 1)
                    self.cell(20, 1, PARAAF[wie])
                    self.set_font('Lato', '', 6.5)
                    self.set_text_color(*GRIJS)
                    self.set_xy(x0, y0 + bh + 0.5)
                    self.cell(bw, 3, 'Paraaf ' + ('Justdata' if wie == 'justdata' else 'klant'), align='C')
            # KvK / btw / IBAN links, diensten als pillen rechts
            y = h - 36
            self.set_font('Lato', '', 7)
            for i, (lab, w) in enumerate((('KVK', j.get('kvk')), ('BTW', j.get('btw')), ('IBAN', j.get('iban')))):
                if not str(w or '').strip():
                    continue
                self.set_xy(L, y + i * 3.6)
                self.set_text_color(*CYAAN)
                self.cell(10, 3.4, lab)
                self.set_text_color(*LEI)
                self.cell(60, 3.4, str(w))
            px = R
            for t in reversed(PILLS):
                self.set_font('Lato', 'B', 7.5)
                bw = self.get_string_width(t) + 8
                px -= bw
                self.set_fill_color(*CYAAN)
                self.rect(px, y + 1, bw, 6.5, style='F', round_corners=True, corner_radius=1.6)
                self.set_text_color(255, 255, 255)
                self.set_xy(px, y + 1)
                self.cell(bw, 6.5, t, align='C')
                px -= 2.5
            # navy balk met adres, website, e-mail en paginanummer
            self.set_fill_color(*NAVY_DONKER)
            self.rect(0, h - 16, 210, 16, style='F')
            self.set_fill_color(*CYAAN)
            self.rect(0, h - 16, 210, 0.8, style='F')
            self.set_font('Lato', '', 8.5)
            x = L
            for t in (adresregel, web, mail):
                if not t:
                    continue
                self.set_fill_color(*CYAAN)
                self.ellipse(x, h - 9.6, 2.2, 2.2, style='F')
                self.set_text_color(255, 255, 255)
                self.set_xy(x + 3.5, h - 11)
                w = self.get_string_width(t) + 2
                self.cell(w, 5, t)
                x += w + 10
            self.set_font('Lato', '', 7.5)
            self.set_text_color(170, 190, 210)
            self.set_xy(150, h - 11)
            self.cell(R - 150, 5, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=onder_marge)
    p.set_margins(L, 27, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f"{o['titel']} {o['klant']['naam']}".strip())
    p.set_author(str(j.get('naam') or 'Justdata'))

    def ruimte(nodig: float) -> None:
        if p.get_y() + nodig > p.h - onder_marge:
            p.add_page()

    def kop(tekst: str, groot: bool = True) -> None:
        ruimte(24)
        p.ln(2)
        p.set_font('LatoBlack' if groot else 'Lato', '' if groot else 'B', 13.5 if groot else 11)
        p.set_text_color(*NAVY)
        p.set_x(L)
        p.cell(W, 7, tekst, new_x='LMARGIN', new_y='NEXT')
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.7)
        p.line(L, p.get_y() + 0.6, L + 14, p.get_y() + 0.6)
        p.set_line_width(0.2)
        p.ln(3.5)

    def tekst(t: str, grootte: float = 9.6, kleur=LEI, hoogte: float = 5) -> None:
        p.set_font('Lato', '', grootte)
        p.set_text_color(*kleur)
        p.set_x(L)
        p.multi_cell(W, hoogte, t, new_x='LMARGIN', new_y='NEXT', align='L')

    # ------------------------------------------------------------ pagina 1: voorblad met de kern
    p.add_page()
    p.image(str(MAP / 'logo.png'), x=L, y=11, h=15)
    p.set_font('Lato', '', 8)
    regels_j = [str(j.get('naam') or ''), str(j.get('adres') or ''), ' '.join(x for x in (str(j.get('postcode') or ''), str(j.get('plaats') or '')) if x)]
    contact_j = [(tel, 'T'), (mail, 'E'), (web, 'W')]
    yy = 11
    for t in regels_j:
        if t.strip():
            p.set_text_color(*LEI)
            p.set_xy(120, yy)
            p.cell(R - 120, 3.8, t, align='R')
            yy += 3.8
    yy += 1.5
    for t, lab in contact_j:
        if t:
            p.set_text_color(*LEI)
            p.set_xy(120, yy)
            p.cell(R - 124, 3.8, t, align='R')
            p.set_text_color(*CYAAN)
            p.set_xy(R - 3, yy)
            p.cell(3, 3.8, lab, align='R')
            yy += 3.8

    # kopbalk (navy) met titel, klant en het belnummer
    yb, hb = 38, 46
    p.set_fill_color(*NAVY)
    p.rect(0, yb, 210, hb, style='F')
    with p.local_context(fill_opacity=0.25):   # decoratieve blokjes zoals in de huisstijl
        p.set_fill_color(*CYAAN)
        for x, y, s in ((150, yb + 4, 9), (163, yb + 10, 6), (171, yb + 30, 10), (186, yb + 6, 13), (196, yb + 26, 7), (140, yb + 32, 5)):
            p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=1.6)
    p.set_fill_color(*CYAAN)
    p.rect(0, yb + hb, 210, 1.2, style='F')
    p.set_xy(L, yb + 8)
    p.set_font('LatoBlack', '', 30)
    p.set_text_color(255, 255, 255)
    p.cell(120, 13, 'ICT Offerte')
    p.set_xy(L, yb + 22)
    p.set_font('Lato', 'B', 12)
    p.set_text_color(*CYAAN)
    p.cell(120, 6, o['titel'])
    p.set_xy(L, yb + 29)
    p.set_font('Lato', '', 10)
    p.set_text_color(220, 232, 242)
    p.cell(120, 5, f"voor {o['klant']['naam']}  ·  {o['datum']}")
    if tel:   # 'Bel voor informatie' als witte kaart in de balk
        bx, by, bw, bh = 132, yb + 13, 56, 17
        p.set_fill_color(255, 255, 255)
        p.rect(bx, by, bw, bh, style='F', round_corners=True, corner_radius=3)
        p.set_fill_color(*BLAUW)
        p.ellipse(bx + 4, by + 3.5, 10, 10, style='F')
        p.set_font('LatoBlack', '', 9)
        p.set_text_color(255, 255, 255)
        p.set_xy(bx + 4, by + 3.5)
        p.cell(10, 10, 'T', align='C')
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*LEI)
        p.set_xy(bx + 16, by + 3)
        p.cell(bw - 18, 4, 'Bel voor informatie')
        p.set_font('LatoBlack', '', 11.5)
        p.set_text_color(*NAVY)
        p.set_xy(bx + 16, by + 7.5)
        p.cell(bw - 18, 6, tel)

    # AAN-kaart (links) en offertegegevens (rechts)
    y0 = yb + hb + 8
    kw = 106
    p.set_fill_color(*LICHT)
    p.set_draw_color(*RAND)
    k = o['klant']
    aan = [x for x in (k.get('tav'), k.get('adres'), ' · '.join(x for x in (k.get('email'), k.get('telefoon')) if x)) if x]
    hk = 17 + 5 * len(aan)
    p.rect(L, y0, kw, hk, style='DF', round_corners=True, corner_radius=2.5)
    p.set_font('Lato', 'B', 7.5)
    p.set_text_color(*GRIJS)
    p.set_xy(L + 5, y0 + 4)
    p.cell(20, 4, 'AAN')
    status, kleur = ('CONCEPT', ORANJE) if concept else ('GEACCEPTEERD', GROEN) if o.get('akkoord') else ('', None)
    if status:
        p.set_font('Lato', 'B', 7.5)
        sw = p.get_string_width(status) + 9
        p.set_fill_color(*kleur)
        p.rect(L + kw - sw - 4, y0 + 3.5, sw, 6.5, style='F', round_corners=True, corner_radius=3.2)
        p.set_text_color(255, 255, 255)
        p.set_xy(L + kw - sw - 4, y0 + 3.5)
        p.cell(sw, 6.5, status, align='C')
    p.set_font('Lato', 'B', 11.5)
    p.set_text_color(*NAVY)
    p.set_xy(L + 5, y0 + 9.5)
    p.cell(kw - 10, 6, k['naam'])
    yy = y0 + 15.5
    for i, t in enumerate(aan):
        p.set_font('Lato', '', 9.4 if i == 0 and k.get('tav') else 8.6)
        p.set_text_color(*(LEI if i == 0 and k.get('tav') else GRIJS))
        p.set_xy(L + 5, yy)
        p.cell(kw - 10, 5, t)
        yy += 5
    mx = L + kw + 5
    mw = R - mx
    p.set_fill_color(255, 255, 255)
    p.rect(mx, y0, mw, hk, style='D', round_corners=True, corner_radius=2.5)
    meta = [(lab, w) for lab, w in o['meta'] if w]
    yy = y0 + 4
    rij_h = min(5.2, (hk - 6) / max(1, len(meta)))
    for lab, w in meta:
        p.set_font('Lato', '', 7.8)
        p.set_text_color(*GRIJS)
        p.set_xy(mx + 4, yy)
        p.cell(26, rij_h, lab)
        p.set_font('Lato', 'B', 8.4)
        p.set_text_color(*LEI)
        p.cell(mw - 31, rij_h, str(w), align='R')
        yy += rij_h
    p.set_y(y0 + hk + 7)

    # v2.110: het voorblad loopt nooit door (geen lege pagina's): alles hierna staat vast op pagina 1
    p.set_auto_page_break(False)
    grens1 = p.h - onder_marge - 3
    kop('Introductie')
    p.set_font('Lato', '', 9.6)
    intro_regels = p.multi_cell(W, 5.1, o['intro'], dry_run=True, output='LINES')
    if len(intro_regels) > 4:   # lange inleiding: ingekort op het voorblad
        intro_regels = intro_regels[:4]
        intro_regels[-1] = intro_regels[-1].rstrip() + ' ...'
    tekst('\n'.join(intro_regels), 9.6, LEI, 5.1)
    p.ln(3)

    # prijstegels naast elkaar over de hele breedte
    tegels = o['tegels'][:3]
    yk = p.get_y()
    gap = 4
    tw = (W - gap * (len(tegels) - 1)) / max(1, len(tegels))
    th = 19
    for i, (lab, w, sub, hoofd) in enumerate(tegels):
        tx = L + i * (tw + gap)
        p.set_fill_color(*(NAVY if hoofd else LICHT))
        p.rect(tx, yk, tw, th, style='F', round_corners=True, corner_radius=2.5)
        if hoofd:
            p.set_fill_color(*CYAAN)
            p.rect(tx, yk + 3, 1.4, th - 6, style='F')
        p.set_font('Lato', '', 7.8)
        p.set_text_color(*((190, 215, 235) if hoofd else GRIJS))
        p.set_xy(tx + 5, yk + 2.6)
        p.cell(tw - 10, 4, lab)
        p.set_font('LatoBlack', '', 15 if hoofd else 13.5)
        p.set_text_color(*((255, 255, 255) if hoofd else NAVY))
        p.set_xy(tx + 5, yk + 6.6)
        p.cell(tw - 10, 7, w)
        if sub:
            p.set_font('Lato', '', 7.4)
            p.set_text_color(*((190, 215, 235) if hoofd else GRIJS))
            p.set_xy(tx + 5, yk + 13.8)
            p.cell(tw - 10, 4, sub)
    p.set_font('Lato', '', 7.4)
    p.set_text_color(*GRIJS)
    p.set_xy(L, yk + th + 1.2)
    p.cell(W, 3.8, f"Alle prijzen zijn exclusief btw. Deze offerte is {o['geldigDagen']} dagen geldig"
                   f"{(' (tot en met ' + o['geldigTot'] + ')') if o.get('geldigTot') else ''}.")
    yk += th + 8

    # links de configuratie, rechts 'In deze offerte' (alle groepen met hun bedrag)
    lw = 70
    p.set_font('LatoBlack', '', 12)
    p.set_text_color(*NAVY)
    p.set_xy(L, yk)
    p.cell(lw, 6, 'Configuratie')
    yy = yk + 8
    for lab, w in o['config']:
        if yy + 5.6 > grens1:
            break
        p.set_font('Lato', '', 9)
        p.set_text_color(*GRIJS)
        p.set_xy(L, yy)
        p.cell(34, 5.4, lab)
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*LEI)
        p.cell(lw - 34, 5.4, str(w))
        yy += 5.8
    rx = L + lw + 8
    rw = R - rx
    if o['groepen']:
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        p.set_xy(rx, yk)
        p.cell(rw, 6, 'In deze offerte')
        yy = yk + 8
        for i, g in enumerate(o['groepen']):
            p.set_font('Lato', 'B', 8.4)
            bedragen = [g['subtotaal']] if p.get_string_width(g['subtotaal']) < rw - 56 else g['subtotaal'].split(' + ')   # te breed: onder elkaar
            gh = 5.6 + 4.6 * (len(bedragen) - 1)
            if yy + gh + 0.6 > grens1 and i < len(o['groepen']) - 1 or yy + gh > grens1:
                p.set_font('Lato', '', 8)
                p.set_text_color(*GRIJS)
                p.set_xy(rx, yy)
                p.cell(rw, 4.5, f"en nog {len(o['groepen']) - i} onderdeel/onderdelen: zie de kostenopbouw")
                break
            if i % 2 == 0:
                p.set_fill_color(*LICHT)
                p.rect(rx, yy - 0.2, rw, gh + 0.5, style='F', round_corners=True, corner_radius=1.2)
            p.set_fill_color(*CYAAN)
            p.rect(rx + 2.5, yy + 2.1, 1.8, 1.8, style='F')
            p.set_font('Lato', 'B', 9)
            p.set_text_color(*LEI)
            p.set_xy(rx + 6.5, yy)
            p.cell(46, 5.6, g['titel'])
            p.set_font('Lato', 'B', 8.4)
            p.set_text_color(*NAVY)
            for bi, bedrag in enumerate(bedragen):
                p.set_xy(rx + 52, yy + 4.6 * bi)
                p.cell(rw - 54, 5.6, bedrag, align='R')
            yy += gh + 0.5
    p.set_auto_page_break(True, margin=onder_marge)

    # ------------------------------------------------------------ pagina 2: kostenopbouw, per groep een eigen blok
    p.add_page()
    kop('Kostenopbouw')
    tekst('Alle onderdelen van deze eenmalige opdracht per groep. Hardware wordt bij levering gefactureerd, werkzaamheden na uitvoering. '
          + ('Abonnementen worden per maand, of per jaar vooraf, gefactureerd.' if o.get('abo') else 'Er is geen contract met een looptijd of verlenging.')
          if o.get('klus') else
          'Alle onderdelen van deze offerte per groep. Maandbedragen worden maandelijks gefactureerd, jaarbedragen eens per jaar '
          'vooraf, eenmalige kosten na levering of oplevering. Arbeid wordt gefactureerd op de werkelijk bestede tijd.', 8.8, GRIJS, 4.5)
    p.ln(3)
    p.set_draw_color(*RAND)
    breedtes = (16, 88, 18, 26, 30)
    uitlijn = ('LEFT', 'LEFT', 'RIGHT', 'RIGHT', 'RIGHT')
    onder = p.h - onder_marge

    def rij_h(x) -> float:
        p.set_font('Lato', '', 8.6)
        n = len(p.multi_cell(breedtes[1] - 4.4, 4.4, x['naam'], dry_run=True, output='LINES'))
        if x['omschrijving']:
            p.set_font('Lato', '', 7.8)
            n += len(p.multi_cell(breedtes[1] - 4.4, 4.4, x['omschrijving'], dry_run=True, output='LINES'))
        return n * 4.4 + 4.4

    for gi, g in enumerate(o['groepen']):
        hoogtes = [rij_h(x) for x in g['regels']]
        blok = 9 + sum(hoogtes) + (8 if len(g['regels']) > 1 else 0) + 4
        bruikbaar = onder - 27
        # een groep past op een pagina: helemaal bij elkaar; anders minstens de kop met de eerste regels
        nodig = blok if blok <= bruikbaar else 9 + sum(hoogtes[:3])
        if p.get_y() + nodig > onder:
            p.add_page()
        with p.table(col_widths=breedtes, width=W, align='LEFT', text_align=uitlijn, line_height=4.4, padding=(2.2, 2.2),
                     headings_style=FontFace(family='Lato', emphasis='B', size_pt=9.2, color=(255, 255, 255), fill_color=BLAUW),
                     borders_layout='HORIZONTAL_LINES', repeat_headings=1, first_row_as_headings=True,
                     cell_fill_color=(255, 255, 255), cell_fill_mode='ALL') as t:
            r = t.row()
            r.cell(g['titel'] + (f"   ·   {g['uitleg']}" if g.get('uitleg') else ''), colspan=2)
            r.cell('Aantal')
            r.cell('Prijs')
            r.cell('Totaal')
            for x in g['regels']:
                r = t.row(style=FontFace(family='Lato', size_pt=8.6, color=LEI))
                r.cell(x['code'], style=FontFace(family='Lato', size_pt=7.8, color=GRIJS))
                r.cell(x['naam'] + (f"\n{x['omschrijving']}" if x['omschrijving'] else ''))
                r.cell(x['aantal'])
                r.cell(x['prijs'])
                r.cell(x['totaal'], style=FontFace(family='Lato', emphasis='B', size_pt=8.6, color=LEI))
            if len(g['regels']) > 1:
                r = t.row(style=FontFace(family='Lato', size_pt=8.4, color=NAVY, fill_color=IJS))
                r.cell(f"Subtotaal {g['titel'][:1].lower() + g['titel'][1:] if not g['titel'].startswith('Microsoft') else g['titel']}",
                       colspan=4, align='RIGHT')
                r.cell(g['subtotaal'].replace(' + ', '\n'), style=FontFace(family='Lato', emphasis='B', size_pt=8.6, color=NAVY, fill_color=IJS))
        p.ln(4)
    if not o['groepen']:
        tekst('Nog geen regels.', 9, GRIJS)

    # totaal (links) en tarieven arbeid (rechts) naast elkaar, altijd samen op een pagina
    som = o['som']
    tr = o.get('tarieven') or {'l1': 75.0, 'l2': 127.5}
    bh = max(34, 9 + 8.2 * len(som))
    ruimte(bh + 14)
    p.ln(1)
    by = p.get_y()
    bw = (W - 6) / 2
    p.set_fill_color(*NAVY)
    p.rect(L, by, bw, bh, style='F', round_corners=True, corner_radius=2.5)
    p.set_font('LatoBlack', '', 10.5)
    p.set_text_color(255, 255, 255)
    p.set_xy(L + 6, by + 3)
    p.cell(bw - 12, 5.5, 'Totaal (excl. btw)')
    yy = by + 10
    for lab, w, hoofd in som:
        p.set_font('Lato', '', 9)
        p.set_text_color(190, 215, 235)
        p.set_xy(L + 6, yy)
        p.cell(36, 7, lab)
        p.set_font('LatoBlack' if hoofd else 'Lato', '' if hoofd else 'B', 13 if hoofd else 10.5)
        p.set_text_color(255, 255, 255)
        p.set_xy(L + 40, yy)
        p.cell(bw - 46, 7, w, align='R')
        yy += 8.2
    tx = L + bw + 6
    p.set_fill_color(*IJS)
    p.rect(tx, by, bw, bh, style='F', round_corners=True, corner_radius=2.5)
    p.set_fill_color(*CYAAN)
    p.rect(tx, by + 3, 1.4, bh - 6, style='F')
    p.set_font('LatoBlack', '', 10.5)
    p.set_text_color(*NAVY)
    p.set_xy(tx + 6, by + 3)
    p.cell(bw - 12, 5.5, 'Tarieven arbeid')
    for i, (lab, uitl, w) in enumerate((('Level 1 support', 'vragen, storingen, gebruikers, werkplekken', tr['l1']),
                                        ('Level 2 support', 'servers, netwerk, security, projecten', tr['l2']))):
        yy = by + 10 + i * 9
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*LEI)
        p.set_xy(tx + 6, yy)
        p.cell(40, 4.6, lab)
        p.set_font('Lato', 'B', 9.4)
        p.set_text_color(*NAVY)
        p.set_xy(tx + 46, yy)
        p.cell(bw - 52, 4.6, f'{eur2(w)} per uur', align='R')
        p.set_font('Lato', '', 7.6)
        p.set_text_color(*GRIJS)
        p.set_xy(tx + 6, yy + 4.4)
        p.cell(bw - 12, 3.8, uitl)
    p.set_font('Lato', '', 7.4)
    p.set_text_color(*GRIJS)
    p.set_xy(tx + 6, by + bh - 6)
    p.cell(bw - 12, 3.8, 'Meerwerk buiten deze offerte: per kwartier, tegen deze tarieven.' if o.get('klus') else 'Werk buiten het pakket: per kwartier, tegen deze tarieven.')
    p.set_y(by + bh + 3)
    tekst('Alle bedragen zijn exclusief btw.' if o.get('klus') else 'Alle bedragen zijn exclusief btw. Microsoft-licenties volgen de prijzen en voorwaarden van Microsoft; een jaarcommitment '
          'kan tussentijds niet worden verlaagd.', 7.8, GRIJS, 4)

    # ------------------------------------------------------------ wat zit erin: per onderdeel een blok in twee kolommen
    kw = (W - 6) / 2

    def item_h(naam, uitl) -> float:
        p.set_font('Lato', 'B', 9)
        h = len(p.multi_cell(kw - 9, 4.6, naam, dry_run=True, output='LINES')) * 4.6
        if uitl:
            p.set_font('Lato', '', 8)
            h += len(p.multi_cell(kw - 9, 4, uitl, dry_run=True, output='LINES')) * 4
        return h + 5

    def sectiekop(titel: str) -> None:
        p.set_font('Lato', 'B', 10.5)
        p.set_text_color(*NAVY)
        p.set_fill_color(*IJS)
        y0 = p.get_y()
        p.rect(L, y0, W, 8, style='F', round_corners=True, corner_radius=1.8)
        p.set_xy(L + 4, y0 + 1.2)
        p.cell(W - 8, 5.6, titel)
        p.set_y(y0 + 10)

    eerste = True
    for sec in o['inbegrepen']:
        rijen = [sec['items'][i:i + 2] for i in range(0, len(sec['items']), 2)]
        rh = [max(item_h(n, u) for n, u in rij) for rij in rijen]
        totaal = 10 + sum(rh)
        bruikbaar = onder - 27
        extra = 16 if eerste else 0   # de hoofdkop blijft altijd bij het eerste blok
        if p.get_y() + extra + (totaal if totaal <= bruikbaar - extra else 10 + sum(rh[:2])) > onder:
            p.add_page()
        if eerste:
            kop('Wat zit er in uw pakket')
            eerste = False
        sectiekop(sec['titel'])
        for rij, h in zip(rijen, rh):
            if p.get_y() + h > onder:
                p.add_page()
                sectiekop(sec['titel'] + ' (vervolg)')
            y0 = p.get_y()
            for k, (naam, uitl) in enumerate(rij):
                x0 = L + k * (kw + 6)
                p.set_fill_color(*CYAAN)
                p.rect(x0 + 1, y0 + 1.6, 1.8, 1.8, style='F')
                p.set_font('Lato', 'B', 9)
                p.set_text_color(*LEI)
                p.set_xy(x0 + 5, y0)
                p.multi_cell(kw - 9, 4.6, naam, new_x='LEFT', new_y='NEXT')
                if uitl:
                    p.set_font('Lato', '', 8)
                    p.set_text_color(*GRIJS)
                    p.set_x(x0 + 5)
                    p.multi_cell(kw - 9, 4, uitl, new_x='LEFT', new_y='NEXT')
            p.set_y(y0 + h)
        p.ln(2)

    if o.get('opmerkingen'):
        kop('Toelichting')
        tekst(o['opmerkingen'])
        p.ln(1)

    # waarom Justdata (kader)
    p.set_font('Lato', '', 9.2)
    regels_w = len(p.multi_cell(W - 14, 4.8, (WAAROM_KLUS_ABO if o.get('abo') else WAAROM_KLUS if o.get('klus') else WAAROM), dry_run=True, output='LINES'))
    hw = 14 + regels_w * 4.8
    ruimte(hw + 6)
    p.ln(3)
    y = p.get_y()
    p.set_fill_color(*IJS)
    p.rect(L, y, W, hw, style='F', round_corners=True, corner_radius=2.5)
    p.set_fill_color(*CYAAN)
    p.rect(L, y + 3, 1.6, hw - 6, style='F')
    p.set_font('LatoBlack', '', 11)
    p.set_text_color(*NAVY)
    p.set_xy(L + 7, y + 4)
    p.cell(W - 14, 5, 'Waarom deze offerte een sterke keuze is')
    p.set_font('Lato', '', 9.2)
    p.set_text_color(*LEI)
    p.set_xy(L + 7, y + 10.5)
    p.multi_cell(W - 14, 4.8, (WAAROM_KLUS_ABO if o.get('abo') else WAAROM_KLUS if o.get('klus') else WAAROM), new_x='LMARGIN', new_y='NEXT')
    p.set_y(y + hw + 4)

    # Voorwaarden en ondertekening blijven samen: nooit een pagina met alleen de handtekening
    p.set_font('Lato', '', 9)
    h_vw = 16 + len(p.multi_cell(W, 4.7, o['voorwaarden'], dry_run=True, output='LINES')) * 4.7
    if p.get_y() + h_vw + 98 > p.h - onder_marge:
        p.add_page()
    kop('Voorwaarden')
    tekst(o['voorwaarden'], 9, LEI, 4.7)

    # ------------------------------------------------------------ akkoord & ondertekening
    partijen = o['ondertekening']
    nodig = 88   # kop, gegevens, handtekeningvak; de partijen staan naast elkaar
    ruimte(nodig + 6)
    p.ln(4)
    y = p.get_y()
    p.set_fill_color(255, 255, 255)
    p.set_draw_color(*RAND)
    p.rect(L, y, W, nodig, style='D', round_corners=True, corner_radius=3)
    p.set_fill_color(*CYAAN)
    p.rect(L, y + 4, 1.4, 12, style='F')
    p.set_font('LatoBlack', '', 13)
    p.set_text_color(*NAVY)
    p.set_xy(L + 7, y + 5)
    p.cell(W - 14, 7, 'Akkoord & ondertekening')
    p.set_font('Lato', '', 8.6)
    p.set_text_color(*GRIJS)
    p.set_xy(L + 7, y + 12)
    p.cell(W - 14, 5, f"Door ondertekening gaat {o['klant']['naam']} akkoord met deze offerte" + (' en geeft opdracht voor de uitvoering.' if o.get('klus') else '.'))
    kw2 = (W - 14 - 8) / 2
    for k, (wie, x) in enumerate(partijen):   # wie: 0 = Justdata, 1 = klant (ANKER)
        x0 = L + 7 + k * (kw2 + 8)
        yy = y + 22
        p.set_font('Lato', 'B', 9.6)
        p.set_text_color(*BLAUW)
        p.set_xy(x0, yy)
        p.cell(kw2, 5, x['voor'])
        ry = yy + 6.5
        for lab, w in (('Naam', x['naam']), ('Functie', x['functie']), ('Plaats', x['plaats']), ('Datum', x['datum'])):
            p.set_font('Lato', '', 8.6)
            p.set_text_color(*GRIJS)
            p.set_xy(x0, ry)
            p.cell(17, 5.6, lab)
            p.set_font('Lato', 'B', 9.2)
            p.set_text_color(*LEI)
            if w:
                p.cell(kw2 - 17, 5.6, str(w))
            else:
                p.set_draw_color(*RAND)
                p.line(x0 + 17, ry + 4.6, x0 + kw2, ry + 4.6)
            ry += 6
        hy = yy + 31
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*GRIJS)
        p.set_xy(x0, hy)
        p.cell(40, 4, 'Handtekening')
        p.set_draw_color(*RAND)
        p.set_dash_pattern(dash=1.2, gap=1)
        p.rect(x0, hy + 4, kw2, 27, round_corners=True, corner_radius=2)
        p.set_dash_pattern()
        if anker:   # Signify zet het handtekeningveld linksboven dit (witte, piepkleine) woord
            p.set_font('Lato', '', 1)
            p.set_text_color(255, 255, 255)
            p.set_xy(x0 + 2, hy + 6)
            p.cell(20, 1, ANKER[wie])
    p.set_y(y + nodig + 2)
    p.laatste = True
    return bytes(p.output())
