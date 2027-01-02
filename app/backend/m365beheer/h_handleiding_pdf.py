"""Handleiding voor medewerkers als PDF (h_handleiding): voorblad, in het kort, stap voor stap met echte schermvoorbeelden (h_handleiding_beeld),
voorbeelden goed/fout, veelgestelde vragen en hulp. Justdata-huisstijl (Lato), groot en rustig, voor mensen die niet technisch zijn."""
from __future__ import annotations

from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
RAND = (205, 214, 223)
WIT = (255, 255, 255)


def maak_pdf(h: dict, t: dict, klant: str) -> bytes:
    """h = h_handleiding.inhoud(), t = h_aankondiging.tekst_van() (onderwerp, wat, waarom, hulp)."""
    from fpdf import FPDF
    titel = t['onderwerp']

    class Doc(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(120, 6, f'Handleiding: {titel}'[:80])
            self.cell(50, 6, f'pagina {self.page_no()} van {{nb}}', align='R')

    p = Doc(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    B = p.epw

    def mc(w, hoog, tekst, **kw):
        return p.multi_cell(w, hoog, tekst, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', 'align': 'L', **kw})

    def regels(w, hoog, tekst, grootte, stijl=''):
        p.set_font('Lato', stijl, grootte)
        return len(p.multi_cell(w, hoog, tekst, dry_run=True, output='LINES'))

    def ruimte(mm):
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def kop(tekst):
        ruimte(24)
        p.ln(3)
        p.set_font('LatoBlack', '', 15)
        p.set_text_color(*NAVY)
        mc(B, 8, tekst)
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.7)
        p.line(20, p.get_y() + 0.5, 36, p.get_y() + 0.5)
        p.set_line_width(0.2)
        p.ln(4)

    def kader(tekst, kopje='', kleur=ACCENT, streep=CYAAN):
        n = regels(B - 14, 5.4, tekst, 10.5)
        hoog = n * 5.4 + (12 if kopje else 7)
        ruimte(hoog + 3)
        y = p.get_y()
        p.set_fill_color(*kleur)
        p.rect(20, y, B, hoog, style='F', round_corners=True, corner_radius=2)
        p.set_fill_color(*streep)
        p.rect(20, y, 1.8, hoog, style='F')
        p.set_xy(27, y + 3.5)
        if kopje:
            p.set_font('Lato', 'B', 10.5)
            p.set_text_color(*NAVY)
            p.cell(B - 14, 5, kopje, new_x='LEFT', new_y='NEXT')
            p.set_x(27)
        p.set_font('Lato', '', 10.5)
        p.set_text_color(*LEI)
        p.multi_cell(B - 14, 5.4, tekst, align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_y(y + hoog + 4)

    # ---------------------------------------------------------------- voorblad
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 118, 'F')
    p.set_fill_color(*NAVY)
    p.rect(0, 118, 210, 3, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=20, y=18, h=13)
    p.set_xy(20, 52)
    p.set_font('Lato', 'B', 12)
    p.set_text_color(*WIT)
    mc(B, 7, 'HANDLEIDING  ·  STAP VOOR STAP')
    p.set_x(20)
    p.set_font('LatoBlack', '', 25)
    mc(B, 11, titel)
    p.set_x(20)
    p.set_font('Lato', '', 12)
    mc(B, 7, f'Voor de medewerkers van {klant}')
    p.set_y(130)
    kader(h['doel'], 'Na deze handleiding')
    # tegels: duur en nodig
    y = p.get_y()
    p.set_fill_color(*LICHT)
    p.rect(20, y, 52, 24, style='F', round_corners=True, corner_radius=2)
    p.set_xy(25, y + 4)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    p.cell(45, 5, 'Hoe lang?')
    p.set_xy(25, y + 10)
    p.set_font('Lato', 'B', 12)
    p.set_text_color(*NAVY)
    p.multi_cell(45, 6, h.get('duur') or '', align='L')
    nodig = h.get('nodig') or ['Niets bijzonders']
    n_regels = sum(regels(B - 66, 5.2, '•  ' + n, 10, 'B') for n in nodig)   # lange regels afbreken binnen het kader
    p.set_fill_color(*LICHT)
    hn = max(24, 12 + n_regels * 5.2)
    p.rect(76, y, B - 56, hn, style='F', round_corners=True, corner_radius=2)
    p.set_xy(81, y + 4)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    p.cell(B - 66, 5, 'Dit heb je nodig')
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*LEI)
    yy = y + 10
    for n in nodig:
        p.set_xy(81, yy)
        p.multi_cell(B - 66, 5.2, '•  ' + n, align='L')
        yy = p.get_y()
    p.set_y(y + hn + 6)
    kop('In het kort')
    for k, v in (('Wat is het?', t['wat']), ('Waarom?', t['waarom'])):
        p.set_font('Lato', 'B', 10.5)
        p.set_text_color(*BLAUW)
        mc(B, 6, k)
        p.set_font('Lato', '', 10.5)
        p.set_text_color(*LEI)
        mc(B, 5.6, v)
        p.ln(2)

    # ---------------------------------------------------------------- overzicht op een pagina (INKY: kleuren en knoppen)
    from . import h_handleiding_beeld as beeld
    if h.get('kleuren'):
        p.add_page()
        kop('Wat betekent de kleur?')
        bw, tx = 84, 109
        for k in h['kleuren']:
            hb = beeld.hoogte(k['b'], bw) if beeld.bestaat(k['b']) else 0
            n = regels(B - 89, 4.9, k['x'], 9.8)
            hoog = max(hb, 6.5 + n * 4.9)
            ruimte(hoog + 5)
            y = p.get_y()
            if hb:
                beeld.plaats(p, k['b'], 20, y, None, bw)
            p.set_xy(tx, y - 0.5)
            p.set_font('Lato', 'B', 11.5)
            p.set_text_color(*NAVY)
            p.cell(B - 89, 6, k['t'])
            p.set_xy(tx, y + 6)
            p.set_font('Lato', '', 9.8)
            p.set_text_color(*LEI)
            p.multi_cell(B - 89, 4.9, k['x'], align='L')
            p.set_y(y + hoog + 5)
    if h.get('knoppen'):
        kop('Wat doen de knoppen in de balk?')
        for naam, uitleg in h['knoppen']:
            n = regels(B - 42, 5, uitleg, 10)
            hoog = max(7.5, n * 5 + 1.5)
            ruimte(hoog + 1.5)
            y = p.get_y()
            p.set_fill_color(*ACCENT)
            p.rect(20, y, 35, 7, style='F', round_corners=True, corner_radius=1.5)
            p.set_xy(20, y + 0.8)
            p.set_font('Lato', 'B', 10)
            p.set_text_color(*NAVY)
            p.cell(35, 5.4, naam, align='C')
            p.set_xy(61, y + 1)
            p.set_font('Lato', '', 10)
            p.set_text_color(*LEI)
            p.multi_cell(B - 42, 5, uitleg, align='L')
            p.set_y(y + hoog + 1.2)
        if h.get('knoppen_noot'):
            p.set_font('Lato', '', 9.5)
            p.set_text_color(*GRIJS)
            mc(B, 5, h['knoppen_noot'])
        p.ln(3)
    if h.get('blok'):
        kader(h['blok'][1], h['blok'][0])

    # ---------------------------------------------------------------- stappen
    p.add_page()
    kop(h.get('stappen_kop') or 'Stap voor stap')
    for i, s in enumerate(h['stappen'], 1):
        b = beeld.kies(s.get('b'))                    # v2.155: echt schermvoorbeeld (PNG); geen afbeelding = alleen tekst
        tel = bool(b) and beeld.is_tel(b[0])
        tw = B - 15 - (beeld.TEL_MM + 6 if tel else 0)
        n = regels(tw, 5.8, s['x'], 11)
        th = regels(tw, 7, s['t'], 13, 'B') * 7 + n * 5.8 + 6
        bh = beeld.hoogte(b[0]) if b else 0
        ruimte(max(th, bh) + 6 if tel else th + bh + 6)
        y = p.get_y()
        p.set_fill_color(*BLAUW)
        p.ellipse(20, y, 11, 11, style='F')
        p.set_xy(20, y + 2.2)
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*WIT)
        p.cell(11, 6.5, str(i), align='C')
        p.set_xy(35, y + 1.6)
        p.set_font('Lato', 'B', 13)
        p.set_text_color(*NAVY)
        p.multi_cell(tw, 7, s['t'], align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_x(35)
        p.set_font('Lato', '', 11)
        p.set_text_color(*LEI)
        p.multi_cell(tw, 5.8, s['x'], align='L', new_x='LMARGIN', new_y='NEXT')
        p.ln(2)
        if b and tel:
            beeld.plaats(p, b[0], 20 + B - beeld.TEL_MM, y, b[1])
            p.set_y(max(p.get_y(), y + bh + 2))
        elif b:
            y2 = p.get_y()
            bw = beeld.breedte(b[0])
            beeld.plaats(p, b[0], 20 + (B - bw) / 2, y2, b[1])
            p.set_y(y2 + bh + 1)
        if s.get('tip'):
            kader(s['tip'], 'Tip', (255, 248, 230), ORANJE)
        p.ln(3)
        if i < len(h['stappen']):
            p.set_draw_color(*RAND)
            p.set_dash_pattern(dash=1, gap=1.5)
            p.line(25.5, p.get_y() - 2, 25.5, p.get_y() + 1)
            p.set_dash_pattern()

    # ---------------------------------------------------------------- voorbeelden
    vb = h.get('voorbeeld')
    if vb:
        kop(vb.get('t') or 'Voorbeelden')
        kol = (B - 6) / 2
        goed, fout = vb.get('goed') or [], vb.get('fout') or []
        hk = 12 + max(sum(regels(kol - 12, 5, x, 10) * 5 + 2 for x in goed), sum(regels(kol - 12, 5, x, 10) * 5 + 2 for x in fout))
        ruimte(hk + 4)
        y = p.get_y()
        for j, (lijst, kl, bg, label) in enumerate(((goed, GROEN, (230, 245, 236), 'Goed / veilig'), (fout, ROOD, (253, 232, 232), 'Fout / verdacht'))):
            x = 20 + j * (kol + 6)
            p.set_fill_color(*bg)
            p.rect(x, y, kol, hk, style='F', round_corners=True, corner_radius=2)
            p.set_xy(x + 5, y + 3.5)
            p.set_font('Lato', 'B', 10.5)
            p.set_text_color(*kl)
            p.cell(kol - 10, 5, label)
            yy = y + 11
            for it in lijst:
                p.set_xy(x + 5, yy)
                p.set_font('Lato', 'B', 10)
                p.cell(5, 5, '+' if j == 0 else 'x')
                p.set_xy(x + 10, yy)
                p.set_font('Lato', '', 10)
                p.set_text_color(*LEI)
                nn = regels(kol - 12, 5, it, 10)
                p.multi_cell(kol - 12, 5, it, align='L')
                p.set_text_color(*kl)
                yy += nn * 5 + 2
        p.set_y(y + hk + 4)

    # ---------------------------------------------------------------- vragen en hulp
    if h.get('vragen'):
        kop('Veelgestelde vragen')
        for v, a in h['vragen']:
            nv, na = regels(B, 6, v, 11, 'B'), regels(B, 5.6, a, 10.5)
            ruimte(nv * 6 + na * 5.6 + 6)
            p.set_font('Lato', 'B', 11)
            p.set_text_color(*NAVY)
            mc(B, 6, v)
            p.set_font('Lato', '', 10.5)
            p.set_text_color(*LEI)
            mc(B, 5.6, a)
            p.ln(3)
    kop('Hulp nodig?')
    kader(t['hulp'], 'De servicedesk helpt je graag', (230, 245, 236), GROEN)
    return bytes(p.output())
