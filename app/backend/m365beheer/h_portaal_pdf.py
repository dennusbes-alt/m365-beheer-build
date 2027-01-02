"""Klantenportaal: de aankondiging per e-mail en de handleiding als pdf (v2.174). Zie h_portaal.

Allebei passen ze zich aan: alleen de onderdelen die deze persoon echt ziet staan erin, met de juiste manier van inloggen.
De schermafbeeldingen komen uit het echte portaal met verzonnen gegevens (Scripts/tests/portaal/beelden.py).
u = h_portaal._uitleg(): {bedrijf, naam, email, login, rol, rechten[], ms, adres, contact{tel, mail, uren, spoed}, aanspreek, dagen}
"""
from __future__ import annotations

from datetime import date

from .h_inky_pdf import _t
from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
DIENST = {'cijfers': ('Servicedesk', 'hoeveel vragen er waren, hoe snel ze zijn opgelost en het verbeterplan'), 'werkplekken': ('Werkplekken', 'uw computers en servers, en of ze bijgewerkt zijn'),
          'backup': ('Back-up', 'of elke back-up is gelukt'), 'beveiliging': ('Beveiliging', 'antivirus, bewaking, e-mailbeveiliging en gelekte gegevens'),
          'm365': ('Microsoft 365', 'welke licenties u hebt en hoeveel er vrij zijn'), 'training': ('Training', 'hoe de training tegen phishing loopt, zonder namen'),
          'contract': ('Contract en uren', 'blokuren, waar de uren aan zijn besteed en uw lopende contracten')}


def _en(l: list[str]) -> str:
    return ', '.join(l[:-1]) + (' en ' if len(l) > 1 else '') + l[-1] if l else ''


def kan(u: dict) -> list[str]:
    """Wat deze persoon met het portaal kan, in korte zinnen (mail en eerste bladzijde)."""
    r = set(u['rechten'])
    uit = ['De tickets van uw hele organisatie volgen: wat is de status en wat is er gedaan' if 'tickets_alle' in r else 'Uw eigen tickets volgen: wat is de status en wat is er gedaan']
    if r & {'ticket_nieuw', 'ticket_reactie'}:
        uit.append(_en([t for k, t in (('ticket_nieuw', 'Een nieuw ticket maken'), ('ticket_reactie', 'reageren op een ticket')) if k in r]).replace('reageren', 'Reageren' if 'ticket_nieuw' not in r else 'reageren') + ', ook met een bestand erbij')
    if 'projecten' in r:
        uit.append('Zien hoe ver uw projecten zijn, per taak')
    if 'afspraken' in r:
        uit.append('Zien wanneer wij langskomen of voor u aan het werk zijn')
    if 'dienst' in r:
        uit.append('Medewerkers in en uit dienst melden')
    d = [n for k, (n, _) in DIENST.items() if k in r]
    if d:
        uit.append('Zien hoe uw ICT ervoor staat: ' + _en([x if x in ('Microsoft 365',) else x[0].lower() + x[1:] for x in d]))
    if 'documenten' in r:
        uit.append('Rapporten en handleidingen openen')
    if 'toegang' in r:
        uit.append('Zien wie van uw organisatie toegang heeft, en wijzigingen doorgeven')
    return uit


# ---------------------------------------------------------------- e-mail
def mail(u: dict, link: str, tekst: str, door: str) -> str:
    """Tabellen en stijl in de tekst zelf, geen afbeeldingen: zo blijft de mail in Outlook en webmail heel."""
    import html as H
    from .h_mail import KLEUR, LEI as L
    e = H.escape
    voor = (u['naam'].split() or [''])[0]
    con = u['contact']
    p = lambda t, m='0 0 16px': f'<p style="margin:{m};color:{L};font-size:15px;line-height:1.6">{t}</p>'  # noqa: E731
    lijst = ''.join(f'<tr><td style="padding:4px 10px 4px 0;vertical-align:top;color:{KLEUR};font-size:15px">&#10003;</td><td style="padding:4px 0;color:{L};font-size:14px;line-height:1.5">{e(x)}</td></tr>' for x in kan(u))
    hoe = (f'Klik op de knop en kies <b>Inloggen met Microsoft</b>. U logt in als <b>{e(u["login"])}</b>, met het wachtwoord dat u al gebruikt.' if u['ms'] else
           f'Klik op de knop, kies een eigen wachtwoord en koppel een authenticator-app op uw telefoon. Uw gebruikersnaam is <b>{e(u["email"])}</b>.')
    hulp = ' of '.join(x for x in ('bel ' + e(con['tel']).replace(' ', '&nbsp;') if con.get('tel') else '', 'beantwoord deze e-mail') if x)
    return ('<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Uw klantenportaal</title></head>'
            '<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5"><tr><td align="center" style="padding:28px 12px">'
            '<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            '<tr><td style="background:#003f6b;padding:24px 28px"><div style="color:#ffffff;font-size:21px;font-weight:bold">Justdata</div><div style="color:#9fd6f2;font-size:14px;margin-top:3px">Uw klantenportaal staat klaar</div></td></tr>'
            '<tr><td style="height:4px;background:#00aeef;line-height:4px;font-size:0">&nbsp;</td></tr><tr><td style="padding:28px">'
            + p(f'Beste {e(voor)},' if voor else 'Beste relatie,') + p('<br>'.join(e(x) for x in tekst.splitlines()) if tekst else
                f'Vanaf nu hebt u voor {e(u["bedrijf"])} toegang tot het klantenportaal van Justdata. Op één plek ziet u wat er speelt en wat wij voor u doen.')
            + f'<p style="margin:0 0 6px;color:#003f6b;font-size:15px;font-weight:bold">Dit kunt u ermee</p><table role="presentation" cellpadding="0" cellspacing="0">{lijst}</table>'
            + '<p style="margin:22px 0 6px;color:#003f6b;font-size:15px;font-weight:bold">Zo begint u</p>' + p(hoe)
            + f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:4px 0 8px"><tr><td style="background:{KLEUR};border-radius:7px"><a href="{e(link)}" style="display:inline-block;padding:13px 24px;color:#ffffff;'
              f'text-decoration:none;font-weight:bold;font-size:15px">Naar het klantenportaal</a></td></tr></table>'
            + f'<p style="margin:0 0 18px;color:#6b7785;font-size:13px;line-height:1.5">Deze persoonlijke link werkt {u["dagen"]} dagen. Stuur hem niet door. Daarna logt u in via {e(u["adres"].split("//")[-1].rstrip("/"))}.</p>'
            + p('In de bijlage vindt u een handleiding met afbeeldingen.' + (f' Hebt u een vraag? {hulp[:1].upper()}{hulp[1:]}.' if hulp else '')) + p('Bellen en mailen kan gewoon blijven, net als u gewend bent.')
            + p(f'Met vriendelijke groet,<br><b>{e(door or "Team Justdata")}</b><br>Justdata', '18px 0 0')
            + '</td></tr><tr><td style="padding:14px 28px;background:#f7f9fb;color:#6b7785;font-size:12px;line-height:1.5">Justdata vraagt u nooit om uw wachtwoord of code. Twijfelt u aan deze e-mail? Bel ons op het nummer dat u van ons kent.</td></tr>'
              '</table></td></tr></table></body></html>')


# ---------------------------------------------------------------- pdf
def maak_pdf(u: dict) -> bytes:
    from fpdf import FPDF
    r, con, adres = set(u['rechten']), u['contact'], u['adres'].split('//')[-1].rstrip('/')
    tel = _t(con.get('tel')).replace(' ', '\u00a0')   # een nummer nooit over twee regels
    klein = not r & {'tickets_alle', 'projecten', *DIENST}   # alleen eigen tickets: dan ook afbeeldingen met het korte menu

    class Pdf(FPDF):
        def header(self):
            if self.page_no() > 1:
                self.set_draw_color(*CYAAN)
                self.set_line_width(0.8)
                self.line(20, 12, 34, 12)
                self.set_y(18)

        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_font('Lato', '', 8.5)
            self.set_text_color(*GRIJS)
            self.cell(85, 6, 'Handleiding klantenportaal')
            self.cell(0, 6, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    p.set_title('Handleiding klantenportaal Justdata')
    p.set_lang('nl-NL')
    p.set_author('Justdata')
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()

    def mc(h, t, w=None, x=None):
        if x is not None:
            p.set_x(x)
        p.multi_cell(w or p.epw, h, _t(t), new_x='LMARGIN', new_y='NEXT', align='L')

    def ruimte(h):
        if p.get_y() + h > 277:
            p.add_page()

    def hoofdstuk(t, uitleg=''):
        p.add_page()
        p.start_section(t)
        p.set_font('LatoBlack', '', 22)
        p.set_text_color(*NAVY)
        mc(10, t)
        if uitleg:
            p.ln(1.5)
            tekst(uitleg)
        p.ln(4)

    def kop(t, h=26):
        ruimte(h)
        p.ln(2)
        p.set_font('LatoBlack', '', 13.5)
        p.set_text_color(*NAVY)
        mc(7, t)
        p.ln(1)

    def tekst(t, kleur=LEI, grootte=11.0):
        p.set_font('Lato', '', grootte)
        p.set_text_color(*kleur)
        mc(grootte * 0.53, t)

    def regels(t, w):
        p.set_font('Lato', '', 11)
        return len(p.multi_cell(w, 5.8, _t(t), dry_run=True, output='LINES'))

    def stappen(lijst):
        for i, t in enumerate(lijst, 1):
            h = max(8.0, regels(t, p.epw - 12) * 5.8 + 2)
            ruimte(h)
            y = p.get_y()
            p.set_fill_color(*BLAUW)
            p.ellipse(20, y, 7, 7, 'F')
            p.set_font('Lato', 'B', 10)
            p.set_text_color(255, 255, 255)
            p.set_xy(20, y)
            p.cell(7, 7, str(i), align='C')
            p.set_font('Lato', '', 11)
            p.set_text_color(*LEI)
            p.set_xy(32, y + 0.6)
            p.multi_cell(p.epw - 12, 5.8, _t(t), align='L')
            p.set_y(y + h + 1.2)

    def punten(items):
        for t in items:
            ruimte(regels(t, p.epw - 6) * 5.8)
            y = p.get_y()
            p.set_fill_color(*CYAAN)
            p.ellipse(21, y + 2, 1.8, 1.8, 'F')
            p.set_font('Lato', '', 11)
            p.set_text_color(*LEI)
            p.set_xy(26, y)
            p.multi_cell(p.epw - 6, 5.8, _t(t), align='L', new_x='LMARGIN', new_y='NEXT')
            p.ln(1)

    def tip(t, titel='Goed om te weten'):
        h = regels(t, p.epw - 12) * 5.8 + 14
        ruimte(h + 2)
        y = p.get_y() + 1
        p.set_fill_color(*ACCENT)
        p.rect(20, y, p.epw, h, 'F', round_corners=True, corner_radius=2.5)
        p.set_xy(26, y + 3.5)
        p.set_font('Lato', 'B', 11)
        p.set_text_color(*NAVY)
        p.cell(0, 5.8, titel)
        p.set_xy(26, y + 9.6)
        p.set_font('Lato', '', 11)
        p.set_text_color(*LEI)
        p.multi_cell(p.epw - 12, 5.8, _t(t), align='L')
        p.set_y(y + h + 3)

    def beeld(naam, breed=170.0, uitleg=''):
        from PIL import Image
        pad = MAP / 'portaal' / f'{naam}.jpg'
        if klein and (MAP / 'portaal' / f'{naam}-eigen.jpg').exists():
            pad = MAP / 'portaal' / f'{naam}-eigen.jpg'
        if not pad.exists():
            return
        with Image.open(pad) as im:
            h = breed * im.height / im.width
        ruimte(h + 10)
        x, y = 20 + (p.epw - breed) / 2, p.get_y() + 1
        p.image(str(pad), x=x, y=y, w=breed, alt_text=uitleg or naam)
        p.set_draw_color(205, 214, 222)
        p.set_line_width(0.25)
        p.rect(x, y, breed, h)
        p.set_y(y + h + 2)
        if uitleg:
            p.set_font('Lato', '', 9)
            p.set_text_color(*GRIJS)
            p.multi_cell(p.epw, 4.6, _t(uitleg), align='C', new_x='LMARGIN', new_y='NEXT')
        p.ln(3)

    # ---------- voorblad
    p.add_page()
    p.set_fill_color(*NAVY)
    p.rect(0, 0, 210, 112, 'F')
    p.set_fill_color(*CYAAN)
    p.rect(0, 112, 210, 1.6, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=20, y=20, h=15, alt_text='Justdata')
    p.set_xy(20, 56)
    p.set_font('LatoBlack', '', 32)
    p.set_text_color(255, 255, 255)
    mc(13, 'Uw klantenportaal')
    p.set_font('Lato', '', 14)
    p.set_text_color(190, 224, 242)
    p.ln(1)
    mc(7, f"Handleiding voor {u['naam'] + ', ' if u['naam'] else ''}{u['bedrijf']}")
    p.set_y(126)
    p.set_font('LatoBlack', '', 15)
    p.set_text_color(*NAVY)
    mc(8, 'Dit kunt u ermee')
    p.ln(1)
    punten([x + '.' for x in kan(u)])
    y = max(p.get_y() + 5, 218)
    p.set_fill_color(*LICHT)
    p.rect(20, y, p.epw, 38, 'F', round_corners=True, corner_radius=3)
    rijen = [('Adres', adres), ('U logt in als', (u['login'] if u['ms'] else u['email'])), ('Hulp nodig?', _en([x for x in (tel, _t(con.get('mail'))) if x]))]
    p.set_y(y + 5)
    for k, v in rijen:
        p.set_x(26)
        p.set_font('Lato', '', 11)
        p.set_text_color(*GRIJS)
        p.cell(36, 9, k)
        p.set_font('Lato', 'B', 12)
        p.set_text_color(*NAVY)
        p.cell(0, 9, _t(v, 70), new_x='LMARGIN', new_y='NEXT')
    p.set_auto_page_break(False)
    p.set_y(-16)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    maand = ('januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december')[date.today().month - 1]
    p.cell(0, 6, f'Justdata, {maand} {date.today().year}. De namen en gegevens in de afbeeldingen zijn verzonnen.')
    p.set_auto_page_break(True, margin=18)

    # ---------- inloggen
    hoofdstuk('De eerste keer inloggen', 'U doet dit één keer. Het duurt een paar minuten.')
    if u['ms']:
        stappen(['Open de e-mail met de uitnodiging en klik op Naar het klantenportaal.', 'Klik op Inloggen met Microsoft.',
                 f"Kies het account {u['login']}. Dit is hetzelfde account als van uw e-mail en Teams.", 'Vraagt Microsoft om een wachtwoord of een bevestiging op uw telefoon? Doe dat zoals u gewend bent.', 'Klaar. U ziet het overzicht van uw organisatie.'])
        p.ln(1)
        beeld('welkom', 108, 'Het welkomscherm na het klikken op de link in de e-mail')
        tip('Meldt Microsoft dat een beheerder eerst toestemming moet geven? Bel ons dan even. Wij zetten dat één keer goed voor uw hele organisatie.')
        kop('Liever een eigen wachtwoord?')
        tekst('Klik op het welkomscherm op Liever een eigen wachtwoord instellen. U kiest een wachtwoord van minstens 12 tekens en koppelt een authenticator-app op uw telefoon.')
    else:
        stappen(['Zet op uw telefoon een authenticator-app klaar. Hebt u er nog geen? Installeer Microsoft Authenticator of Google Authenticator uit de App Store of Play Store. Beide zijn gratis.',
                 'Open op uw computer de e-mail met de uitnodiging en klik op Naar het klantenportaal.', 'Kies een wachtwoord van minstens 12 tekens. Een korte zin werkt goed en is makkelijk te onthouden. Vul het twee keer in.',
                 'Open de authenticator-app, kies het plusje en daarna QR-code scannen. Richt de camera op de code op uw scherm.', 'In de app staat nu Justdata klantenportaal met een code van 6 cijfers. Vul die code in.',
                 'Klik op Klaar, naar het portaal. U ziet het overzicht van uw organisatie.'])
        tip('De code verandert elke 30 seconden. Zo kan niemand met alleen uw wachtwoord inloggen. Werkt een code niet? Wacht dan op de volgende.')
        beeld('wachtwoord', 84, 'Op het welkomscherm stelt u uw wachtwoord en de code in')
    hoofdstuk('Daarna inloggen', f'Ga naar {adres}. Zet het adres bij uw favorieten, dan hebt u het altijd bij de hand.')
    if u['ms']:
        stappen(['Klik op Inloggen met Microsoft.', 'Kies uw account. Vaak bent u dan meteen binnen.'])
    else:
        stappen(['Klik op Inloggen met e-mailadres en wachtwoord.', 'Vul uw e-mailadres en wachtwoord in en klik op Verder.', 'Open de authenticator-app en vul de code van Justdata in.'])
    p.ln(1)
    beeld('inloggen', 108, 'Het inlogscherm')
    kop('Veilig gebruiken')
    punten(['Na 2 uur zonder gebruik logt het portaal vanzelf uit, en altijd na 12 uur.', 'Uitloggen doet u met het pijltje rechtsboven. Doe dat altijd op een computer die u deelt.',
            'Klik rechtsboven op uw naam om te zien wanneer er is ingelogd. Daar kunt u ook op alle andere apparaten uitloggen.', 'Uw toegang is persoonlijk. Heeft een collega ook toegang nodig? Vraag die aan, dan krijgt uw collega een eigen uitnodiging.'])
    kop('Lukt inloggen niet?')
    punten([*([] if u['ms'] else ['Wachtwoord vergeten of een nieuwe telefoon? Bel ons. U krijgt dan een nieuwe uitnodiging.']), f"Werkt de link in de e-mail niet meer? Hij is {u['dagen']} dagen geldig. Wij sturen graag een nieuwe.",
            *(['Geen toegang met dit account? Controleer of u het juiste Microsoft-account koos.'] if u['ms'] else [])])

    # ---------- overzicht
    hoofdstuk('Het overzicht', 'Dit is de eerste pagina na het inloggen. U ziet meteen wat er speelt.')
    beeld('overzicht', 170, 'Het overzicht. Wat u ziet hangt af van uw rol en van wat wij voor u doen.')
    punten(['Links staat het menu. Op een telefoon opent u het met de drie streepjes linksboven.', 'Wij wachten op u: hier hebben wij een antwoord van u nodig om verder te kunnen.',
            *(['Nieuw ticket staat altijd rechtsboven.'] if 'ticket_nieuw' in r else []), *(['Hoe staat uw ICT ervoor: per onderdeel ziet u of het in orde is of aandacht vraagt.'] if r & set(DIENST) else []),
            'Contact en spoed staat linksonder, met onze telefoonnummers.'])

    # ---------- tickets
    hoofdstuk('Uw tickets', 'Elke vraag of storing heet bij ons een ticket. ' + ('U ziet de tickets van uw hele organisatie.' if 'tickets_alle' in r else 'U ziet de tickets die op uw naam staan.'))
    if 'tickets_alle' in r or klein:
        beeld('tickets', 165 if 'tickets_alle' in r else 140, 'Uw open tickets. Onder Afgesloten vindt u wat is opgelost.')
    punten(['Zoek op onderwerp of nummer, of kies een status.', 'Klik op een ticket om te zien wat er is gedaan, door wie en wanneer.', *(['Met Opslaan voor Excel bewaart u de lijst op uw computer.'] if 'tickets_alle' in r else [])])
    kop('Wat betekent de status?')
    punten(['Ontvangen: uw vraag is binnen en wordt verdeeld.', 'In behandeling: een collega van Justdata is ermee bezig.', 'Wacht op uw reactie: wij hebben een antwoord van u nodig.',
            'Wacht op een leverancier: wij wachten op een ander bedrijf of op een bestelling.', 'Ingepland: er is een moment afgesproken.', 'Opgelost: het ticket is klaar.'])
    kop('Een ticket bekijken', 150)
    beeld('ticket', 150, 'Eén ticket: bovenaan de voortgang, daaronder alles wat er is gebeurd')
    if 'ticket_reactie' in r:
        tekst('Onderaan het ticket kunt u reageren en bestanden meesturen. Uw bericht komt direct bij de behandelaar. Is het probleem toch niet weg? Reageer dan op het afgesloten ticket. Na het oplossen kunt u met één klik laten weten hoe tevreden u bent.')

    if 'ticket_nieuw' in r:
        hoofdstuk('Een nieuw ticket maken')
        stappen(['Klik rechtsboven op Nieuw ticket.', 'Kies waar het om gaat: er werkt iets niet, u hebt een vraag of u wilt iets aanpassen.', 'Vul een kort onderwerp in en beschrijf wat u ziet. Een foto of schermafbeelding helpt ons enorm.',
                 'Geef aan hoe dringend het is en verstuur het ticket. U ziet meteen het nummer.'])
        p.ln(1)
        beeld('nieuw', 150, 'Het formulier voor een nieuw ticket')
        tip(f"Kan niemand werken, of is er mogelijk een virus of een datalek? Bel dan direct{': ' + tel if tel else ''}. Bellen gaat bij spoed altijd sneller dan een ticket.", 'Bij spoed: bellen')

    if 'projecten' in r:
        hoofdstuk('Projecten', 'Voor elk project ziet u hoe ver het is, wat er nog moet gebeuren en wie de projectleider is.')
        beeld('projecten', 165, 'Een project met fasen en taken')
        punten(['Klik op een fase om de taken te zien.', 'Afgeronde projecten blijven te vinden onder het tabblad Afgerond.'])
    if 'afspraken' in r:
        if 'projecten' in r:
            ruimte(70)
            kop('Afspraken')
            tekst('Onder Afspraken staat wanneer wij langskomen of op afstand voor u aan het werk zijn. Wilt u een afspraak verzetten? Stuur ons daar direct een bericht.')
        else:
            hoofdstuk('Afspraken', 'Hier staat wanneer wij langskomen of op afstand voor u aan het werk zijn.')
            beeld('afspraken', 160)
    if 'dienst' in r:
        hoofdstuk('Medewerkers in en uit dienst', 'Met dit formulier weten wij precies wat er nodig is. Meld het liefst minstens een week van tevoren.')
        kop('Een nieuwe medewerker')
        stappen(['Kies In en uit dienst en daarna Nieuwe medewerker.', 'Vul de naam, het gewenste e-mailadres en de eerste werkdag in.', 'Kies de toegang: dezelfde als een collega, of zelf gedeelde postvakken, Teams, groepen en SharePoint aanvinken.',
                 'Kies de licentie, en geef aan of er telefonie of apparatuur nodig is.', 'Controleer alles en verstuur de aanvraag. U volgt de voortgang onder Aanvragen.'])
        p.ln(1)
        beeld('dienst', 150, 'Het formulier gaat in vier korte stappen')
        kop('Iemand gaat uit dienst')
        punten(['Kies Medewerker uit dienst en vul de naam en de laatste werkdag in.', 'Geef aan wat er met het postvak en de bestanden moet gebeuren, en wat er wordt ingeleverd.',
                'Moet iemand per direct geen toegang meer hebben? Kies Zo snel mogelijk en bel ons daarna even.'])
    diensten = [(k, *DIENST[k]) for k in DIENST if k in r]
    if diensten:
        hoofdstuk('Onze dienstverlening', 'Hier laten wij zien wat wij voor u doen en hoe uw ICT ervoor staat. De gegevens worden elke dag bijgewerkt.')
        if 'cijfers' in r:
            beeld('cijfers', 165, 'Onder Servicedesk ziet u hoe snel uw vragen zijn opgelost')
        kop('Per tabblad')
        punten([f'{n}: {t}.' for _, n, t in diensten])
        tip('Bij Aandacht hoeft u niets te doen, tenzij wij u iets vragen. Wij zien hetzelfde en zijn er al mee bezig. Hebt u er een vraag over? Maak een ticket of bel ons.')
    if 'documenten' in r:
        hoofdstuk('Documenten', 'Hier staan de rapporten en handleidingen die wij voor u klaarzetten. Klik op een document om het te openen.')
        beeld('documenten', 160)
    if 'toegang' in r:
        hoofdstuk('Wie heeft er toegang?', 'Onder Toegang tot het portaal ziet u wie van uw organisatie kan inloggen en met welke rol.')
        beeld('toegang', 160)
        punten(['Wilt u iemand toegang geven? Vul de naam en het e-mailadres in en kies wat die persoon mag zien.', 'Gaat iemand weg, of hoort iemand er niet meer bij? Geef het door met Toegang weghalen. Dat doen wij met voorrang.',
                'Voor de veiligheid controleert Justdata elke wijziging voordat die ingaat.'])
        kop('De rollen')
        punten(['Directie: ziet alles, ook contract en uren.', 'Contactpersoon: ziet alle tickets, projecten en cijfers.', 'Personeelszaken: ziet de eigen tickets en meldt medewerkers in en uit dienst.', 'Medewerker: ziet alleen de eigen tickets.'])
        tekst('Een andere verdeling kan ook. Laat het ons weten, dan stellen wij het per persoon in.')

    # ---------- hulp
    hoofdstuk('Hulp en contact', 'Kom er gerust op terug. Wij helpen u graag op weg.')
    for k, v in (('Telefoon', con.get('tel')), ('E-mail', con.get('mail')), ('Bereikbaar', con.get('uren')), ('Bij spoed', con.get('spoed')), ('Uw aanspreekpunt', u.get('aanspreek')), ('Klantenportaal', adres)):
        if v:
            p.set_font('Lato', '', 11)
            p.set_text_color(*GRIJS)
            p.cell(42, 8, k)
            p.set_font('Lato', 'B', 11.5)
            p.set_text_color(*NAVY)
            p.multi_cell(p.epw - 42, 8, _t(v), align='L', new_x='LMARGIN', new_y='NEXT')
    p.ln(4)
    kop('Veelgestelde vragen')
    for v, a in (('Kan ik nog gewoon bellen en mailen?', 'Ja. Ook die vragen ziet u terug in het portaal.'),
                 ('Hoe actueel zijn de gegevens?', 'Tickets en projecten komen rechtstreeks uit ons ticketsysteem.' + (' De gegevens onder Onze dienstverlening werken wij elke dag bij.' if diensten else '')),
                 ('Kan ik het portaal op mijn telefoon gebruiken?', 'Ja, op elke telefoon, tablet en computer. U hoeft niets te installeren.'), ('Wie kan mijn gegevens zien?', 'Alleen mensen van uw eigen organisatie met toegang, en Justdata. Elke inlog wordt vastgelegd.'),
                 ('Waarom zie ik minder dan mijn collega?', 'Per persoon is ingesteld wat iemand ziet. Mist u iets? Vraag het aan uw contactpersoon of aan ons.')):
        ruimte(18)
        p.set_font('Lato', 'B', 11)
        p.set_text_color(*NAVY)
        mc(6, v)
        tekst(a)
        p.ln(2.5)
    tip('Justdata vraagt nooit om uw wachtwoord of code, ook niet aan de telefoon. Krijgt u toch zo\'n vraag? Hang op en bel ons op het nummer hierboven.', 'Veilig blijven')
    return bytes(p.output())
