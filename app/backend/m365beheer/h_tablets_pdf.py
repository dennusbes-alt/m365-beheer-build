"""Instructie voor de medewerker: een Android-tablet inschrijven met de QR-code, of met afw#setup (v2.170). Zie h_tablets."""
from __future__ import annotations

import base64
import io

from .h_inky_pdf import _t
from .h_rapport import CYAAN, GRIJS, LEI, MAP, NAVY

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
VOORAF = ['Een opgeladen tablet, of een tablet aan de oplader.', 'De naam en het wachtwoord van de wifi op de plek waar je nu bent.',
          'Is de tablet al eens gebruikt? Zet hem dan eerst terug naar de fabrieksinstellingen. Alles wat erop staat, wordt gewist.']
QR = ['Zet de tablet aan. Je ziet het welkomstscherm. Kies nog niets.',
      'Tik zes keer snel achter elkaar op dezelfde lege plek van het scherm. De camera gaat open. Gebeurt er niets? Tik dan nog een paar keer.',
      'Vraagt de tablet om wifi? Kies het netwerk en vul het wachtwoord in.',
      'Houd de camera voor de QR-code op deze pagina.',
      'Volg de stappen op het scherm en kies steeds Volgende of Accepteren. Zet de tablet niet uit. Dit duurt 10 tot 20 minuten.',
      'Klaar als je het startscherm met de apps ziet. De apps verschijnen een voor een.']
AFW = ['Zet de tablet aan, kies de taal Nederlands en tik op Start.',
       'Kies het wifi-netwerk en vul het wachtwoord in.',
       'Ga akkoord met de voorwaarden van Google en tik steeds op Volgende, tot de tablet om een Google-account vraagt.',
       'Typ in het veld voor het e-mailadres precies dit, zonder spaties: afw#setup',
       'Tik op Volgende en daarna op Installeren. De tablet haalt de app Android Device Policy op.',
       'Scan de QR-code op de vorige pagina, of kies handmatig invoeren en typ de code die eronder staat.',
       'Volg de stappen op het scherm en zet de tablet niet uit. Klaar als je het startscherm met de apps ziet.']


def _slot(s: dict) -> list[str]:
    """Uitleg bij een pincode of wachtwoord, in de woorden van de medewerker."""
    k = s.get('slot') or {}
    if k.get('soort') not in ('pin', 'wachtwoord'):
        return []
    pin = k['soort'] == 'pin'
    naam = 'pincode' if pin else 'wachtwoord'
    uit = [f"Aan het begin vraagt de tablet je om een {naam} te kiezen" + (f" van minstens {k['min']} {'cijfers' if pin else 'tekens'}" if k.get('min') else '') + '. Kies er een die je onthoudt.']
    if k.get('eis') == 'numericComplex':
        uit.append('Een makkelijke reeks zoals 1234 of 0000 keurt de tablet af.')
    bio = ' of '.join(n for v, n in (('vinger', 'je vingerafdruk'), ('gezicht', 'je gezicht')) if k.get(v))
    if bio:
        uit.append(f"Kan jouw tablet het, dan mag je hem daarna ook met {bio} openen.")
    if k.get('fouten'):
        uit.append(f"Let op: na {k['fouten']} keer een verkeerde {naam} wist de tablet zichzelf." if pin else f"Let op: na {k['fouten']} keer een verkeerd wachtwoord wist de tablet zichzelf.")
    return uit + [f"{'Pincode' if pin else 'Wachtwoord'} vergeten? Bel Justdata, dan zetten we een nieuwe op de tablet."]


RECHTEN = ['De eerste keer vraagt Managed Home Screen om een paar rechten, bijvoorbeeld om over andere apps heen te tonen. Kies steeds Toestaan.',
           'Opent de tablet een lijst met apps, tik dan op Managed Home Screen en zet het schuifje aan. Ga terug met de pijl.']


def _wifi(s: dict) -> list[str]:
    return ['Tik op het startscherm op het tandwiel of op de drie puntjes bovenaan.', 'Tik op Wi-Fi.',
            'Vraagt de tablet om je locatie of om apparaten in de buurt? Kies Toestaan tijdens gebruik. Zonder dat ziet de tablet geen netwerken.',
            'Kies het netwerk en vul het wachtwoord in.', 'Vraagt Android of Managed Home Screen verbinding mag maken? Kies Verbinden.'] + (
                [f"Op deze tablet kun je alleen deze netwerken kiezen: {', '.join(s['ssids'])}."] if s.get('ssids') else [])


def maak_pdf(klant: str, s: dict, q: dict) -> bytes:
    """s = h_tablets.lees_spec(), q = {qr: data-url, token, expires}"""
    from fpdf import FPDF

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-13)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Tablet inschrijven, {_t(klant, 60)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()

    def mc(h, t, **k):
        p.multi_cell(k.pop('w', p.epw), h, t, new_x='LMARGIN', new_y='NEXT', align=k.pop('align', 'L'), **k)

    def kop(t, grootte=15):
        p.set_font('LatoBlack', '', grootte)
        p.set_text_color(*NAVY)
        mc(grootte * 0.55, t)
        p.ln(2)

    def tekst(t, kleur=LEI, grootte=11):
        p.set_font('Lato', '', grootte)
        p.set_text_color(*kleur)
        mc(grootte * 0.52, t)

    def stappen(lijst):
        for i, t in enumerate(lijst, 1):
            p.set_font('Lato', '', 11)
            n = len(p.multi_cell(p.epw - 12, 5.8, t, dry_run=True, output='LINES'))
            h = max(8, n * 5.8 + 2)
            if p.get_y() + h > 277:
                p.add_page()
            y = p.get_y()
            p.set_fill_color(*CYAAN)
            p.ellipse(20, y, 7, 7, 'F')
            p.set_font('Lato', 'B', 10)
            p.set_text_color(255, 255, 255)
            p.set_xy(20, y)
            p.cell(7, 7, str(i), align='C')
            p.set_font('Lato', '', 11)
            p.set_text_color(*LEI)
            p.set_xy(32, y + 0.6)
            p.multi_cell(p.epw - 12, 5.8, t, align='L')
            p.set_y(y + h + 1.2)

    def lijst(items):
        for t in items:
            y = p.get_y()
            p.set_fill_color(*CYAAN)
            p.ellipse(21, y + 2, 1.8, 1.8, 'F')
            p.set_font('Lato', '', 11)
            p.set_text_color(*LEI)
            p.set_xy(26, y)
            p.multi_cell(p.epw - 6, 5.8, t, align='L', new_x='LMARGIN', new_y='NEXT')
            p.ln(0.8)

    p.add_page()
    logo = MAP / 'logo.png'
    if logo.exists():
        p.image(str(logo), x=150, y=14, w=40)
    kop('Je tablet klaarmaken', 22)
    tekst(f"{_t(klant, 80)}{' - ' + _t(s['name'], 60) if s.get('name') else ''}", GRIJS)
    p.ln(4)
    kop('Dit heb je nodig')
    lijst(VOORAF)
    p.ln(3)
    kop('Zo schrijf je de tablet in')
    stappen(QR)
    if p.get_y() + 78 > 277:
        p.add_page()
    y = p.get_y() + 2
    p.set_fill_color(*LICHT)
    p.rect(20, y, p.epw, 74, 'F')
    p.image(io.BytesIO(base64.b64decode(q['qr'].split(',', 1)[1])), x=75, y=y + 3, w=58, h=58)
    p.set_xy(20, y + 62)
    p.set_font('Lato', 'B', 11)
    p.set_text_color(*NAVY)
    p.cell(p.epw, 6, 'Code: ' + q['token'], align='C', new_x='LMARGIN', new_y='NEXT')
    e = str(q.get('expires') or '')[:10]
    if len(e) == 10:
        p.set_font('Lato', '', 9)
        p.set_text_color(*GRIJS)
        p.cell(p.epw, 5, f'Geldig tot {e[8:10]}-{e[5:7]}-{e[:4]}. Deel deze code niet buiten je organisatie.', align='C', new_x='LMARGIN', new_y='NEXT')

    p.add_page()
    kop('Gaat de camera niet open? Gebruik afw#setup')
    tekst('Op sommige tablets werkt zes keer tikken niet. Doe het dan zo:')
    p.ln(3)
    stappen(AFW)
    p.ln(3)
    for titel, regels in (('De tablet openen', _slot(s)), ('Vragen over rechten', RECHTEN if s.get('rechtenZelf') else [])):
        if regels:
            if p.get_y() + 14 + 12 * len(regels) > 277:
                p.add_page()
            kop(titel)
            lijst(regels)
            p.ln(3)
    if s.get('wifi'):
        if p.get_y() + 70 > 277:
            p.add_page()
        kop('Later een ander wifi-netwerk kiezen')
        stappen(_wifi(s))
        p.ln(3)
    kan = [t for k, t in (('zaklamp', 'de zaklamp aanzetten'), ('volume', 'het geluid harder of zachter zetten'), ('bluetooth', 'een bluetooth-apparaat koppelen')) if s.get(k)]
    if kan:
        if p.get_y() + 24 > 277:
            p.add_page()
        kop('Dit kun je in hetzelfde menu')
        lijst([t[0].upper() + t[1:] + '.' for t in kan])
        p.ln(3)
    if p.get_y() + 44 > 277:
        p.add_page()
    kop('Lukt het niet?')
    lijst(['Blijft de tablet hangen of mist er een app? Laat hem een half uur aan staan op wifi en start hem dan opnieuw op.',
           'Vraagt een app om een recht, bijvoorbeeld voor de camera? Kies Toestaan.', 'Kom je er niet uit? Neem contact op met Justdata.'])
    return bytes(p.output())
