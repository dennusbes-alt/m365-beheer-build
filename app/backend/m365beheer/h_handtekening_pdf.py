"""Voorbeeld van een e-mailhandtekening voor de klant (v2.170): nieuwe e-mail en antwoord, met ruimte voor akkoord. Zie h_handtekening."""
from __future__ import annotations

import io
from datetime import datetime

from .h_inky_pdf import _t
from .h_rapport import BLAUW, GRIJS, LEI, MAP, NAVY, _nl_datum

PX = 25.4 / 96   # mm per beeldpunt
NEP = {'name': 'Anna Voorbeeld', 'title': 'Medewerker binnendienst', 'dept': 'Verkoop', 'mail': 'anna@voorbeeld.nl', 'mobile': '+31 6 12345678', 'phone': '+31 20 1234567'}


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def regels(d: dict, soort: str, u: dict, velden: list | None = None) -> list[tuple[str, str, bool]]:
    """Regels van de handtekening zoals INKY ze toont: (soort, tekst, link); een veld zonder gegevens vervalt, ook dubbele witregels."""
    uit: list = []
    tekst = {'naam': u.get('name'), 'functie': u.get('title'), 'afdeling': u.get('dept'), 'werkdagen': u.get('days'), 'email': u.get('mail'),
             'vast': u.get('phone') and f"{d['vastLabel']} {u['phone']}".strip(), 'mobiel': u.get('mobile') and f"{d['mobielLabel']} {u['mobile']}".strip(),
             'linkedin': 'LinkedIn', 'adres': d['adres'], 'website': d['websiteUrl'] and d['websiteTekst'], 'cta': d['ctaUrl'] and d['ctaTekst'],
             'social': '   '.join(s['p'] for s in d['socials'])}
    for v in d[soort] if velden is None else velden:
        if v == 'wit':
            if uit and uit[-1][0] != 'wit':
                uit.append(('wit', '', False))
        elif tekst.get(v):
            uit.append((v, tekst[v], v in ('email', 'website', 'cta', 'social', 'linkedin')))
    while uit and uit[-1][0] == 'wit':
        uit.pop()
    return uit


def voorbeeld_pdf(klant: str, d: dict, logo: bytes | None, personen: list[dict], banner: bytes | None = None) -> bytes:
    from fpdf import FPDF

    from .h_handtekening import heel, zonder_links
    d = heel(d)
    d['voettekst'] = zonder_links(d['voettekst'])
    voorbeeld = any(u.get('nep') for u in personen)
    banner = banner if d['banner'] else None

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-13)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Voorbeeld e-mailhandtekening {_t(klant, 60)}  |  {_nl_datum(datetime.now())}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()

    def mc(h, t, **k):
        p.multi_cell(k.pop('w', p.epw), h, t, new_x='LMARGIN', new_y='NEXT', align='L', **k)

    def maat(pt):
        return pt * 0.3528 * 1.35   # regelhoogte in mm

    def punt(v):
        return d['naamGrootte'] if v == 'naam' else d['stijl'].get(v, {}).get('pt') or d['grootte']

    def hoogte(soort, u):
        def som(rijen):
            return sum(maat(punt(v)) * (0.7 if v == 'wit' else 1) for v, _, _ in rijen)
        tekst = max(som(regels(d, soort, u)), som(regels(d, soort, u, d['kolom2'])) if soort == 'nieuw' else 0)
        if banner and (soort == 'nieuw' or d['bannerAntwoord']):
            tekst += d['banner']['hoogte'] * PX + 4
        if d['voettekst'] and (soort == 'nieuw' or d['voetAntwoord']):
            tekst += 4 + maat(d['grootte']) * sum(1 + len(r) // 90 for r in d['voettekst'].split('\n')) + maat(d['grootte'])
        return max(tekst, d['logoHoogte'] * PX, d['fotoHoogte'] * PX if d['foto'] else 0) + 30

    def handtekening(soort, u):
        """Kader met een nep-mail en de handtekening eronder."""
        h = hoogte(soort, u) + (10 if soort == 'nieuw' else 0)
        if p.get_y() + h > 276:
            p.add_page()
        y0, x0 = p.get_y(), 20
        p.set_draw_color(205, 215, 223)
        p.set_fill_color(232, 237, 241)
        y = y0 + 7
        for b in ((60, 130, 96) if soort == 'nieuw' else (88,)):   # grijze streepjes: de tekst van de e-mail
            p.rect(x0 + 7, y, b, 1.8, 'F')
            y += 5
        y += 5
        x = x0 + 7
        met_beeld = soort == 'nieuw' or d['logoAntwoord']
        met_foto = bool(d['foto']) and met_beeld
        met_logo = logo and met_beeld and d['foto'] != 'plaats'
        breedte = min(d['breedte'] * PX, 156)
        fh = d['fotoHoogte'] * PX if met_foto else 0.0
        foto_links = met_foto and (d['logoPlek'] == 'links') == (d['foto'] == 'plaats')
        lh = lb = 0.0
        if met_logo:
            from PIL import Image
            b0, h0 = Image.open(io.BytesIO(logo)).size
            lh = min(d['logoHoogte'], h0) * PX
            lb = min(lh * b0 / h0, breedte * 0.5)
            lh = lb * h0 / b0
        xl = x + (lb + 5 if met_logo and d['logoPlek'] == 'links' else 0) + (fh + 5 if foto_links else 0)
        vol = breedte - (lb + 5 if met_logo else 0) - (fh + 5 if met_foto else 0)
        kol2 = regels(d, soort, u, d['kolom2']) if soort == 'nieuw' else []
        bt = vol * 0.5 - 2 if kol2 else vol
        xt, yt, laagste = xl, y, y
        for v, tekst, link in regels(d, soort, u) + ([('kolom', '', False)] if kol2 else []) + kol2:
            if v == 'kolom':
                laagste, xt, yt = yt, xl + vol * 0.5 + 2, y
                continue
            pt, eigen = punt(v), d['stijl'].get(v, {})
            if v == 'wit':
                yt += maat(pt) * 0.7
                continue
            p.set_font('Lato', 'B' if (v == 'naam' and d['naamVet']) or eigen.get('vet') else '', pt)
            p.set_text_color(*_rgb(d['naamKleur'] if v == 'naam' else eigen.get('kleur') or (d['linkKleur'] if link else d['kleur'])))
            p.set_xy(xt, yt)
            p.multi_cell(bt, maat(pt), _t(tekst), new_x='LMARGIN', new_y='NEXT', align='L')
            if link and d['linkStreep']:
                p.set_draw_color(*_rgb(d['linkKleur']))
                p.line(xt + 1, yt + maat(pt) * 0.86, xt + 1 + p.get_string_width(_t(tekst)), yt + maat(pt) * 0.86)
            yt = p.get_y()
        onder = max(yt, laagste, y + lh, y + fh)
        if met_foto:
            fx = x if foto_links else x + breedte - fh
            p.set_fill_color(214, 224, 232)
            p.ellipse(fx, y, fh, fh, 'F')
            p.set_font('Lato', '', 8)
            p.set_text_color(*LEI)
            p.set_xy(fx, y + fh / 2 - 2)
            p.cell(fh, 4, 'foto', align='C')
        if met_logo:
            p.image(io.BytesIO(logo), x=x if d['logoPlek'] == 'links' else x + breedte - lb, y=y, w=lb)
            if d['lijn'] and d['logoPlek'] == 'links':
                p.set_draw_color(*_rgb(d['lijnKleur']))
                p.set_line_width(0.2 * d['lijnDikte'] * 1.3)
                p.line(x + lb + 2.5, y, x + lb + 2.5, onder)
                p.set_line_width(0.2)
        if banner and (soort == 'nieuw' or d['bannerAntwoord']):
            from PIL import Image
            b0, h0 = Image.open(io.BytesIO(banner)).size
            bb = min(d['banner']['hoogte'] * PX * b0 / h0, breedte)
            p.image(io.BytesIO(banner), x=x, y=onder + 3, w=bb)
            onder += 3 + bb * h0 / b0
        if d['voettekst'] and (soort == 'nieuw' or d['voetAntwoord']):
            p.set_font('Lato', '', max(7, d['grootte'] - 1))
            p.set_text_color(*_rgb(d['kleur']))
            p.set_xy(x, onder + 3)
            p.multi_cell(min(breedte, 155), maat(d['grootte'] - 1), '\n'.join(_t(r) for r in d['voettekst'].split('\n')), new_x='LMARGIN', new_y='NEXT', align='L')
            onder = p.get_y()
        p.set_draw_color(205, 215, 223)
        p.rect(x0, y0, p.epw, onder + 7 - y0)
        p.set_y(onder + 13)

    def kop(t):
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*NAVY)
        mc(7, t)
        p.ln(1)

    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 44, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=20, y=14, h=12)
    p.set_xy(90, 14)
    p.set_font('LatoBlack', '', 18)
    p.set_text_color(255, 255, 255)
    p.cell(100, 12, 'Nieuwe e-mailhandtekening', align='R')
    p.set_y(54)
    p.set_font('LatoBlack', '', 16)
    p.set_text_color(*NAVY)
    mc(8, _t(klant))
    p.set_font('Lato', '', 10)
    p.set_text_color(*LEI)
    mc(5.2, 'Zo komt de handtekening onder de e-mails van uw medewerkers te staan. Ieders naam, functie, telefoonnummer en e-mailadres worden automatisch '
            'ingevuld. Heeft iemand bijvoorbeeld geen 06-nummer, dan valt die regel weg.')
    p.ln(5)
    wie = personen or [NEP]
    kop('Nieuwe e-mail')
    for u in wie:
        handtekening('nieuw', u)
    if p.get_y() > 235:
        p.add_page()
    kop('Antwoord of doorgestuurde e-mail')
    handtekening('antwoord', wie[0])
    if d['disclaimer']:
        if p.get_y() > 245:
            p.add_page()
        kop('Onder elke e-mail')
        p.set_font('Lato', '', 8.5)
        p.set_text_color(*LEI)
        mc(4.4, '\n'.join(_t(r) for r in d['disclaimer'].split('\n')))
        p.ln(5)
    extra = [f"Het lettertype wordt {d['letter']}; in dit voorbeeld is dat een ander lettertype."]
    if d['socials'] and 'social' in d['nieuw'] + d['antwoord'] and d['socialVorm'] == 'icoon':
        extra.append('Social media verschijnt in de e-mail als icoontjes.')
    if d['foto']:
        extra.append('De foto komt uit Microsoft 365. Wie daar geen foto heeft, krijgt een handtekening zonder foto.')
    if banner and d['banner']['url']:
        extra.append('De banner is in de e-mail aan te klikken.')
    if voorbeeld:
        extra.append('Waar nog gegevens ontbreken, staan in dit voorbeeld verzonnen gegevens.')
    extra.append('Per e-mailprogramma kan het uiterlijk een klein beetje verschillen.')
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    mc(4.8, ' '.join(extra))
    p.ln(5)
    if p.get_y() > 225:
        p.add_page()
    kop('Akkoord')
    p.set_font('Lato', '', 10)
    p.set_text_color(*LEI)
    mc(5.2, 'Bent u akkoord met deze handtekening, of wilt u iets anders? Laat het ons weten door op onze e-mail te antwoorden, of vul dit in.')
    p.ln(4)
    p.set_draw_color(*GRIJS)
    for label in ('Naam', 'Datum', 'Handtekening'):
        p.cell(32, 9, label)
        y = p.get_y() + 8
        p.line(52, y, 130, y)
        p.ln(10)
    return bytes(p.output())
