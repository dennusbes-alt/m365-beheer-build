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

    kop('Introductie')
    tekst(o['intro'], 9.6, LEI, 5.1)
    p.ln(3)

    # links configuratie + licenties, rechts prijsoverzicht (tegels)
    ruimte(70)
    yk = p.get_y()
    lw = 92
    p.set_font('LatoBlack', '', 12)
    p.set_text_color(*NAVY)
    p.set_xy(L, yk)
    p.cell(lw, 6, 'Configuratie')
    yy = yk + 8
    for lab, w in o['config']:
        p.set_font('Lato', '', 9.2)
        p.set_text_color(*GRIJS)
        p.set_xy(L, yy)
        p.cell(38, 5.2, lab)
        p.set_font('Lato', 'B', 9.2)
        p.set_text_color(*LEI)
        p.multi_cell(lw - 38, 5.2, str(w), new_x='LMARGIN', new_y='NEXT')
        yy = p.get_y() + 0.6
    if o['groepen']:   # v2.109: alle onderdelen van de offerte in het kort (pakket, licenties, abonnementen, telefonie, hardware, eenmalig)
        yy += 4
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        p.set_xy(L, yy)
        p.cell(lw, 6, 'In deze offerte')
        yy += 8
        grens = p.h - onder_marge - 2
        p.set_auto_page_break(False)   # het voorblad loopt nooit door naar een volgende pagina
        for i, g in enumerate(o['groepen']):
            if yy + 5.4 > grens:
                p.set_font('Lato', '', 8)
                p.set_text_color(*GRIJS)
                p.set_xy(L + 4.5, yy - 0.6)
                p.cell(lw - 4.5, 4.2, f"en nog {len(o['groepen']) - i} onderdeel/onderdelen: zie de kostenopbouw")
                yy += 4.2
                break
            p.set_fill_color(*CYAAN)
            p.rect(L + 0.5, yy + 1.9, 1.8, 1.8, style='F')
            p.set_font('Lato', 'B', 9.2)
            p.set_text_color(*LEI)
            p.set_xy(L + 4.5, yy)
            p.cell(44, 5.4, g['titel'])
            p.set_font('Lato', '', 7.6)
            p.set_text_color(*GRIJS)
            p.cell(8, 5.4, f"{g['aantal']}x" if g.get('aantal', 0) > 1 else '')
            p.set_font('Lato', 'B', 8.4)
            p.set_text_color(*NAVY)
            p.set_xy(L + 56, yy)
            p.cell(lw - 56, 5.4, g['subtotaal'], align='R')
            yy += 6.2
        p.set_auto_page_break(True, margin=onder_marge)
    y_links = yy
    tx = L + lw + 8
    tw = R - tx
    p.set_font('LatoBlack', '', 12)
    p.set_text_color(*NAVY)
    p.set_xy(tx, yk)
    p.cell(tw, 6, 'Prijsoverzicht')
    yy = yk + 8
    for lab, w, sub, hoofd in o['tegels']:
        th = 21 if hoofd else 20
        p.set_fill_color(*(NAVY if hoofd else LICHT))
        p.rect(tx, yy, tw, th, style='F', round_corners=True, corner_radius=2.5)
        if hoofd:
            p.set_fill_color(*CYAAN)
            p.rect(tx, yy + 3, 1.4, th - 6, style='F')
        p.set_font('Lato', '', 7.8)
        p.set_text_color(*((190, 215, 235) if hoofd else GRIJS))
        p.set_xy(tx + 5, yy + 2.5)
        p.cell(tw - 10, 4, lab)
        p.set_font('LatoBlack', '', 15 if hoofd else 13)
        p.set_text_color(*((255, 255, 255) if hoofd else NAVY))
        p.set_xy(tx + 5, yy + 7)
        p.cell(tw - 10, 7, w)
        if sub:
            p.set_font('Lato', '', 7.4)
            p.set_text_color(*((190, 215, 235) if hoofd else GRIJS))
            p.set_xy(tx + 5, yy + 14.6)
            p.cell(tw - 10, 4, sub)
        yy += th + 3.5
    p.set_y(max(y_links, yy) + 2)
    if p.get_y() + 6 < p.h - onder_marge:   # anders past het niet meer op het voorblad (staat ook bij de kostenopbouw)
        tekst(f"Alle prijzen zijn exclusief btw. Deze offerte is {o['geldigDagen']} dagen geldig"
              f"{(' (tot en met ' + o['geldigTot'] + ')') if o.get('geldigTot') else ''}.", 7.8, GRIJS, 4)

    # ------------------------------------------------------------ pagina 2: kostenopbouw
    p.add_page()
    kop('Producten en diensten')
    tekst('Overzicht van alle onderdelen van deze offerte. Maandelijkse bedragen worden per maand gefactureerd, eenmalige kosten '
          'na oplevering.', 8.8, GRIJS, 4.5)
    p.ln(2)
    p.set_draw_color(*RAND)
    breedtes = (20, 86, 16, 30, 30)
    with p.table(col_widths=breedtes, width=W, align='LEFT', text_align=('LEFT', 'LEFT', 'RIGHT', 'RIGHT', 'RIGHT'), line_height=4.6,
                 padding=(2, 2.2), headings_style=FontFace(family='Lato', emphasis='B', size_pt=8.8, color=(255, 255, 255), fill_color=BLAUW),
                 borders_layout='SINGLE_TOP_LINE', repeat_headings=1, first_row_as_headings=True) as t:
        r = t.row()
        for kop_ in ('Artikel', 'Omschrijving', 'Aantal', 'Prijs', 'Totaal'):
            r.cell(kop_)
        for g in o['groepen']:
            r = t.row(style=FontFace(family='Lato', emphasis='B', size_pt=8.6, color=NAVY, fill_color=IJS))
            r.cell(g['titel'], colspan=3)
            r.cell(g.get('uitleg') or '', colspan=2, align='RIGHT', style=FontFace(family='Lato', size_pt=7.6, color=GRIJS, fill_color=IJS))
            for x in g['regels']:
                r = t.row(style=FontFace(family='Lato', size_pt=8.6, color=LEI))
                r.cell(x['code'], style=FontFace(family='Lato', size_pt=8, color=GRIJS))
                r.cell(x['naam'] + (f"\n{x['omschrijving']}" if x['omschrijving'] else ''))
                r.cell(x['aantal'])
                r.cell(x['prijs'])
                r.cell(x['totaal'], style=FontFace(family='Lato', emphasis='B', size_pt=8.6, color=LEI))
            if len(g['regels']) > 1:
                r = t.row(style=FontFace(family='Lato', size_pt=8.2, color=GRIJS))
                r.cell(f"Subtotaal {g['titel'][:1].lower() + g['titel'][1:] if not g['titel'].startswith('Microsoft') else g['titel']}", colspan=4, align='RIGHT')
                r.cell(g['subtotaal'], style=FontFace(family='Lato', emphasis='B', size_pt=8.4, color=NAVY))
        if not o['groepen']:
            r = t.row()
            r.cell('Nog geen regels', colspan=5)
    p.ln(5)
    # totaalblok rechts (zoals de Offerte Systeembeheer)
    som = o['som']
    ruimte(14 + 8 * len(som))
    bx, bw = 106, R - 106
    by = p.get_y()
    bh = 7 + 8.2 * len(som)
    p.set_fill_color(*LICHT)
    p.set_draw_color(*RAND)
    p.rect(bx, by, bw, bh, style='DF', round_corners=True, corner_radius=2.5)
    yy = by + 3.5
    for lab, w, hoofd in som:
        p.set_font('Lato', '', 9.2)
        p.set_text_color(*GRIJS)
        p.set_xy(bx + 5, yy)
        p.cell(40, 7, lab)
        p.set_font('LatoBlack' if hoofd else 'Lato', '' if hoofd else 'B', 12.5 if hoofd else 10.5)
        p.set_text_color(*(NAVY if hoofd else LEI))
        p.set_xy(bx + 40, yy)
        p.cell(bw - 45, 7, w, align='R')
        yy += 8.2
    p.set_y(by + bh + 3)
    # v2.109: tarieven arbeid (Level 1 / Level 2), altijd zichtbaar
    tr = o.get('tarieven') or {'l1': 75.0, 'l2': 127.5}
    ruimte(34)
    p.ln(1)
    by = p.get_y()
    p.set_fill_color(*IJS)
    p.rect(L, by, W, 25, style='F', round_corners=True, corner_radius=2.5)
    p.set_fill_color(*CYAAN)
    p.rect(L, by + 3, 1.4, 19, style='F')
    p.set_font('LatoBlack', '', 10.5)
    p.set_text_color(*NAVY)
    p.set_xy(L + 5, by + 2.5)
    p.cell(W - 10, 5.5, 'Tarieven arbeid')
    for i, (lab, uitl, w) in enumerate((('Level 1 support', 'eerste lijn: vragen, storingen, gebruikers en werkplekken', tr['l1']),
                                        ('Level 2 support', 'tweede lijn: servers, netwerk, security en projecten', tr['l2']))):
        yy = by + 8.6 + i * 5.4
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*LEI)
        p.set_xy(L + 5, yy)
        p.cell(32, 5, lab)
        p.set_font('Lato', '', 8.4)
        p.set_text_color(*GRIJS)
        p.cell(W - 75, 5, uitl)
        p.set_font('Lato', 'B', 9.4)
        p.set_text_color(*NAVY)
        p.set_xy(R - 40, yy)
        p.cell(35, 5, f'{eur2(w)} per uur', align='R')
    p.set_font('Lato', '', 7.6)
    p.set_text_color(*GRIJS)
    p.set_xy(L + 5, by + 19.6)
    p.cell(W - 10, 4, 'Werk buiten het pakket (of zonder pakket) wordt per kwartier gefactureerd tegen deze tarieven.')
    p.set_y(by + 28)
    tekst('Alle bedragen zijn exclusief btw. Microsoft-licenties volgen de prijzen en voorwaarden van Microsoft; een jaarcommitment '
          'kan tussentijds niet worden verlaagd.', 7.8, GRIJS, 4)

    # ------------------------------------------------------------ wat zit erin (per pakketniveau)
    for sec in o['inbegrepen']:
        kop(sec['titel'])
        for naam, uitl in sec['items']:
            ruimte(11 if uitl else 6)
            p.set_x(L)
            p.set_fill_color(*CYAAN)
            p.rect(L + 0.5, p.get_y() + 1.7, 1.8, 1.8, style='F')
            p.set_font('Lato', 'B', 9.4)
            p.set_text_color(*LEI)
            p.set_x(L + 4.5)
            p.multi_cell(W - 4.5, 5, naam, new_x='LMARGIN', new_y='NEXT')
            if uitl:
                p.set_font('Lato', '', 8.6)
                p.set_text_color(*GRIJS)
                p.set_x(L + 4.5)
                p.multi_cell(W - 4.5, 4.3, uitl, new_x='LMARGIN', new_y='NEXT')
            p.ln(1.6)

    if o.get('opmerkingen'):
        kop('Toelichting')
        tekst(o['opmerkingen'])
        p.ln(1)

    # waarom Justdata (kader)
    p.set_font('Lato', '', 9.2)
    regels_w = len(p.multi_cell(W - 14, 4.8, WAAROM, dry_run=True, output='LINES'))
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
    p.multi_cell(W - 14, 4.8, WAAROM, new_x='LMARGIN', new_y='NEXT')
    p.set_y(y + hw + 4)

    kop('Voorwaarden')
    tekst(o['voorwaarden'], 9, LEI, 4.7)

    # ------------------------------------------------------------ akkoord & ondertekening
    partijen = o['ondertekening']
    nodig = 20 + 42 * len(partijen)
    ruimte(nodig + 6)
    p.ln(4)
    y = p.get_y()
    p.set_fill_color(255, 255, 255)
    p.set_draw_color(*RAND)
    p.rect(L, y, W, nodig, style='D', round_corners=True, corner_radius=3)
    p.set_font('LatoBlack', '', 13)
    p.set_text_color(*NAVY)
    p.set_xy(L + 7, y + 5)
    p.cell(W - 14, 7, 'Akkoord & ondertekening')
    p.set_font('Lato', '', 8.6)
    p.set_text_color(*GRIJS)
    p.set_xy(L + 7, y + 12)
    p.cell(W - 14, 5, f"Door ondertekening gaat {o['klant']['naam']} akkoord met deze offerte.")
    yy = y + 20
    for wie, x in partijen:   # wie: 0 = Justdata, 1 = klant (ANKER)
        p.set_font('Lato', 'B', 9.6)
        p.set_text_color(*BLAUW)
        p.set_xy(L + 7, yy)
        p.cell(80, 5, x['voor'])
        ry = yy + 7
        for lab, w in (('Naam', x['naam']), ('Functie', x['functie']), ('Plaats', x['plaats']), ('Datum', x['datum'])):
            p.set_font('Lato', '', 8.8)
            p.set_text_color(*GRIJS)
            p.set_xy(L + 7, ry)
            p.cell(20, 6, lab)
            p.set_font('Lato', 'B', 9.4)
            p.set_text_color(*LEI)
            if w:
                p.cell(56, 6, str(w))
            else:
                p.set_draw_color(*RAND)
                p.line(L + 27, ry + 5, L + 80, ry + 5)
            ry += 7
        hx, hy, hw2, hh = L + 88, yy + 1, R - L - 95, 33
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*GRIJS)
        p.set_xy(hx, hy - 0.5)
        p.cell(40, 4, 'Handtekening')
        p.set_draw_color(*RAND)
        p.set_dash_pattern(dash=1.2, gap=1)
        p.rect(hx, hy + 4, hw2, hh - 4, round_corners=True, corner_radius=2)
        p.set_dash_pattern()
        if anker:   # Signify zet het handtekeningveld linksboven dit (witte, piepkleine) woord
            p.set_font('Lato', '', 1)
            p.set_text_color(255, 255, 255)
            p.set_xy(hx + 2, hy + 6)
            p.cell(20, 1, ANKER[wie])
        yy += 42
    p.set_y(y + nodig + 2)
    p.laatste = True
    return bytes(p.output())
