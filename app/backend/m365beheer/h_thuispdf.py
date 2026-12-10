"""Handleiding thuiswerken als PDF voor de eindgebruiker (geen ICT'er): OpenVPN eenmalig instellen, verbinden, de server openen en weer afsluiten.

Gaat mee met de mail uit h_vpnmail. De echte bestandsnamen staan erin, zodat de gebruiker precies ziet wat hij moet openen. Er staan nooit
wachtwoorden in. De schermvoorbeelden zijn getekend (geen schermafdrukken), dus ze blijven kloppen als een knop net ergens anders staat.
Nagekeken op 10-12-2026: installeren en importeren (openvpn.net/connect-docs), de waarschuwing bij een .rdp-bestand sinds april 2026
(learn.microsoft.com, 'understanding security warnings': koppelingen staan daar standaard uit).
"""
from __future__ import annotations

from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE

LICHT, RAND, WIT = (242, 247, 251), (212, 222, 231), (255, 255, 255)
OPENVPN_KORT = 'openvpn.net/client'
OPENVPN = 'https://openvpn.net/client/'


def maak_pdf(klant: str, ovpn: str, rdp: str = '', naam: str = '', rdp_user: bool = False) -> bytes:
    """ovpn / rdp = de namen van de meegestuurde bestanden; zonder rdp gaat de handleiding alleen over de VPN."""
    from fpdf import FPDF

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-13)
            self.set_font('Lato', '', 8.5)
            self.set_text_color(*GRIJS)
            self.cell(120, 6, 'Vragen? Beantwoord de e-mail waar deze handleiding bij zat. Justdata helpt u graag.')
            self.cell(0, 6, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_title('Thuiswerken: zo werkt het')
    p.set_author('Justdata')
    p.set_lang('nl')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(18, 16, 18)
    for stijl, best in (('', 'Regular'), ('B', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{best}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B, X = p.epw, 18

    def tekst(s: str, x: float = X, b: float = 0, maat: float = 11, kleur=LEI, vet: bool = False, h: float = 5.6) -> None:
        p.set_x(x)
        p.set_font('Lato', 'B' if vet else '', maat)
        p.set_text_color(*kleur)
        p.multi_cell(b or B - (x - X), h, s, align='L', markdown=not vet, new_x='LMARGIN', new_y='NEXT')

    def hoogte(s: str, b: float, maat: float = 11, h: float = 5.6) -> float:
        p.set_font('Lato', '', maat)
        return p.multi_cell(b, h, s, align='L', markdown=True, dry_run=True, output='HEIGHT')

    def kop(titel: str, onder: str, blok: float) -> None:
        if p.get_y() + blok > p.h - 20:
            p.add_page()
        y = p.get_y() + 3
        p.set_fill_color(*BLAUW)
        p.rect(X, y, B, 11, 'F', round_corners=True, corner_radius=2)
        p.set_xy(X + 4, y)
        p.set_font('LatoBlack', '', 13.5)
        p.set_text_color(*WIT)
        p.cell(0, 11, titel)
        if onder:
            p.set_xy(X, y)
            p.set_font('Lato', '', 10)
            p.cell(B - 4, 11, onder, align='R')
        p.set_y(y + 15)

    # ---------------------------------------------------------------- getekende schermvoorbeelden (x, y, breedte 62, hoogte 34)
    def venster(x, y, titel):
        p.set_draw_color(*RAND)
        p.set_fill_color(*WIT)
        p.rect(x, y, 62, 34, 'DF', round_corners=True, corner_radius=2)
        p.set_fill_color(*LICHT)
        p.rect(x + .2, y + .2, 61.6, 7, 'F')
        regel(x + 3, y + 1.4, titel, 7.5, NAVY, True)

    def regel(x, y, s, maat=8, kleur=LEI, vet=False, b=55, uit='L'):
        p.set_xy(x, y)
        p.set_font('Lato', 'B' if vet else '', maat)
        p.set_text_color(*kleur)
        while p.get_string_width(s) > b and len(s) > 6:
            s = s[:-4] + '...' if not s.endswith('...') else s[:-5] + '...'
        p.cell(b, 4.4, s, align=uit)

    def knop(x, y, s, b=18, kleur=BLAUW):
        p.set_fill_color(*kleur)
        p.rect(x, y, b, 6, 'F', round_corners=True, corner_radius=1.2)
        regel(x, y + .8, s, 7.8, WIT, True, b, 'C')

    def schakelaar(x, y, aan):
        p.set_fill_color(*(GROEN if aan else (176, 187, 197)))
        p.rect(x, y, 11, 5.6, 'F', round_corners=True, corner_radius=2.8)
        p.set_fill_color(*WIT)
        p.ellipse(x + (6 if aan else .8), y + .7, 4.2, 4.2, 'F')

    def s_download(x, y):
        venster(x, y, OPENVPN_KORT)
        regel(x, y + 10, 'OpenVPN Connect', 10, NAVY, True, 62, 'C')
        regel(x, y + 15.5, 'voor Windows 10 en 11', 7.5, GRIJS, False, 62, 'C')
        knop(x + 17, y + 23, 'Downloaden', 28)

    def s_import(x, y):
        venster(x, y, 'OpenVPN Connect')
        regel(x + 4, y + 9.5, 'Profiel toevoegen?', 9, NAVY, True)
        regel(x + 4, y + 15, ovpn, 7.6, GRIJS)
        knop(x + 39, y + 24, 'OK', 18)

    def s_aan(x, y):
        venster(x, y, 'OpenVPN Connect')
        schakelaar(x + 5, y + 15, True)
        regel(x + 19, y + 13.2, klant, 8.6, NAVY, True, 40)
        regel(x + 19, y + 17.4, 'Verbonden', 8, GROEN, True, 40)

    def s_rdp(x, y):
        venster(x, y, 'Verbinding met extern bureaublad')
        regel(x + 4, y + 9.5, 'Onbekende uitgever', 8.8, ORANJE, True)
        regel(x + 4, y + 14.5, rdp, 7.6, GRIJS)
        knop(x + 19, y + 24, 'Verbinden', 19)
        knop(x + 40, y + 24, 'Annuleren', 19, (150, 161, 172))

    def s_uit(x, y):
        venster(x, y, 'OpenVPN Connect')
        schakelaar(x + 5, y + 15, False)
        regel(x + 19, y + 13.2, klant, 8.6, NAVY, True, 40)
        regel(x + 19, y + 17.4, 'Niet verbonden', 8, GRIJS, False, 40)

    def stap(nr: int, titel: str, s: str, plaatje=None) -> None:
        b = B - 14 - (67 if plaatje else 0)
        h = max(7 + hoogte(s, b), 35 if plaatje else 0) + 5
        if p.get_y() + h > p.h - 20:
            p.add_page()
        y = p.get_y()
        p.set_fill_color(*NAVY)
        p.ellipse(X, y, 9, 9, 'F')
        p.set_xy(X, y)
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*WIT)
        p.cell(9, 9, str(nr), align='C')
        p.set_xy(X + 14, y + .8)
        p.set_font('Lato', 'B', 12)
        p.set_text_color(*NAVY)
        p.cell(b, 6, titel)
        p.set_y(y + 7.4)
        tekst(s, X + 14, b)
        if plaatje:
            plaatje(X + B - 62, y)
        p.set_y(max(p.get_y(), y + h - 5) + 5)

    def kader(s: str, kleur=BLAUW) -> None:
        h = hoogte(s, B - 12, 10.5, 5.3) + 7
        if p.get_y() + h > p.h - 20:
            p.add_page()
        y = p.get_y()
        p.set_fill_color(*LICHT)
        p.rect(X, y, B, h, 'F')
        p.set_fill_color(*kleur)
        p.rect(X, y, 1.6, h, 'F')
        p.set_y(y + 3.5)
        tekst(s, X + 6, B - 12, 10.5, h=5.3)
        p.set_y(y + h + 4)

    # ---------------------------------------------------------------- inhoud
    p.image(str(MAP / 'logo.png'), x=X, y=14, h=11)
    p.set_y(31)
    p.set_font('LatoBlack', '', 24)
    p.set_text_color(*NAVY)
    p.cell(0, 11, 'Thuiswerken: zo werkt het', new_x='LMARGIN', new_y='NEXT')
    tekst(f"{f'Voor {naam}, {klant}' if naam else f'Voor medewerkers van {klant}'}", kleur=GRIJS)
    p.ln(2)
    tekst('Met het programma OpenVPN maakt uw laptop een beveiligde verbinding met kantoor. ' + ('Daarna opent u de server, met uw eigen programma\'s en bestanden. ' if rdp else '')
          + 'Het instellen doet u één keer en duurt ongeveer tien minuten. Daarna bent u elke keer binnen een minuut verbonden.')
    p.ln(3)
    kader('**Dit heeft u nodig**\n' + f'•  een laptop met Windows en een internetverbinding\n•  het bestand **{ovpn}** (uit de e-mail)\n'
          + (f'•  het bestand **{rdp}** (uit de e-mail)\n' if rdp else '')
          + '•  de gebruikersnaam en het wachtwoord voor de VPN' + (', en die voor de server' if rdp else '') + '. Die ontvangt u apart van de bestanden.')

    kop('Deel 1: instellen', 'Dit doet u maar één keer', 60)
    stap(1, 'Sla de bestanden op', f"Open de e-mail en sla {'de twee bestanden' if rdp else 'het bestand'} op uw **bureaublad** op. Klik met de rechtermuisknop op een bestand in de e-mail en kies **Opslaan als**.")
    stap(2, 'Installeer OpenVPN Connect', f'Ga naar **{OPENVPN_KORT}** en download het programma voor Windows. Open het gedownloade bestand en volg de stappen op het scherm. Vraagt Windows of het programma '
         'wijzigingen mag aanbrengen? Kies dan **Ja**.', s_download)
    stap(3, 'Voeg de verbinding toe', f'Dubbelklik op het bestand **{ovpn}** op uw bureaublad. OpenVPN Connect opent en vraagt of u het profiel wilt toevoegen (Import Profile). Klik op **OK**. Vraagt het programma '
         'eerst om akkoord met de voorwaarden? Ga dan akkoord en dubbelklik daarna nog een keer op het bestand.', s_import)
    stap(4, 'Vul uw gebruikersnaam in', 'Ziet u een veld voor de gebruikersnaam (Username)? Vul daar uw **VPN-gebruikersnaam** in. Let op kleine letters en hoofdletters. Daarna is de laptop klaar.')

    kop('Deel 2: verbinden', 'Dit doet u elke keer dat u thuiswerkt', 75)
    stap(1, 'Zet de VPN aan', 'Open **OpenVPN Connect** via het Startmenu. Klik op het schuifje of op **Connect**. Vul uw **VPN-wachtwoord** in als het programma erom vraagt. Wordt het schuifje **groen**? Dan bent u verbonden.', s_aan)
    if rdp:
        stap(2, 'Open de server', f'Dubbelklik op **{rdp}** op uw bureaublad. Windows vraagt of u deze verbinding vertrouwt, omdat het bestand geen bekende uitgever heeft. Dat klopt: het bestand komt van Justdata. '
             'Klik op **Verbinden**. Ziet u daarna een melding over het certificaat of de identiteit van de server? Klik dan op **Ja**.', s_rdp)
        kader('**Wilt u thuis kunnen printen, of tekst kopiëren tussen uw laptop en de server?** Zet dan in het scherm van Windows een vinkje bij **Printers** en **Klembord** voordat u op Verbinden klikt. '
              'Andere vinkjes heeft u niet nodig.')
        stap(3, 'Log in op de server', ('Uw gebruikersnaam staat al ingevuld. Vul het wachtwoord van de server in.' if rdp_user else 'Vul de gebruikersnaam en het wachtwoord van de **server** in.')
             + ' Dit is een ander wachtwoord dan dat van de VPN. U ziet nu het bureaublad van de server en kunt aan het werk.')

    kop('Klaar met werken?', '', 48)
    if rdp:
        stap(1, 'Meld u af van de server', 'Sla uw werk op. Klik op de server op **Start**, dan op uw naam en kies **Afmelden**.')
    stap(2 if rdp else 1, 'Zet de VPN uit', 'Klik in OpenVPN Connect op het groene schuifje. Het schuifje wordt grijs en de verbinding is verbroken.', s_uit)

    vragen = [('Het wachtwoord wordt niet geaccepteerd', 'Controleer of u het juiste wachtwoord gebruikt: de VPN' + (' en de server hebben elk' if rdp else ' heeft') + ' een eigen wachtwoord. Let ook op hoofdletters en of Caps Lock uit staat.'),
              ('OpenVPN maakt geen verbinding', 'Controleer of u internet heeft door een website te openen. Op sommige openbare netwerken, zoals in een hotel, is VPN geblokkeerd. Probeer dan de hotspot van uw telefoon.')]
    if rdp:
        vragen.append(('De server opent niet', 'Kijk eerst of het schuifje in OpenVPN Connect groen is. Zonder VPN is de server thuis niet bereikbaar.'))
        vragen.append(('Ik wil de server op één beeldscherm', f'De server opent op al uw beeldschermen. Liever op één? Klik met de rechtermuisknop op **{rdp}**, kies **Bewerken** en haal bij **Weergave** het vinkje weg bij het gebruik van alle beeldschermen. Klik daarna bij **Algemeen** op **Opslaan**.'))
    vragen.append(('Het lukt nog steeds niet', 'Beantwoord de e-mail waar deze handleiding bij zat. Schrijf erbij bij welke stap het misgaat en wat er op het scherm staat. Een foto van de melding helpt ons.'))
    kop('Lukt het niet?', '', 55)
    for v, a in vragen:
        if p.get_y() + 6 + hoogte(a, B) > p.h - 20:
            p.add_page()
        tekst(v, vet=True, kleur=NAVY)
        tekst(a)
        p.ln(2.2)
    p.ln(1)
    kader('**Veilig thuiswerken.** De bestanden en wachtwoorden zijn alleen voor u. Stuur ze niet door en geef uw wachtwoord aan niemand. Laptop kwijt of gestolen? Meld het meteen, dan blokkeren wij de toegang.', ORANJE)
    return bytes(p.output())
