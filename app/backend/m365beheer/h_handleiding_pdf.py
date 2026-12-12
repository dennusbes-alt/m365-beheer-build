"""Handleiding voor medewerkers als PDF (h_handleiding): voorblad, in het kort, stap voor stap met nagetekende schermvoorbeelden,
voorbeelden goed/fout, veelgestelde vragen en hulp. Justdata-huisstijl (Lato), groot en rustig, voor mensen die niet technisch zijn."""
from __future__ import annotations

from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
RAND = (205, 214, 223)
WIT = (255, 255, 255)
MELD = {'g': ((230, 245, 236), GROEN), 'o': ((255, 243, 224), ORANJE), 'r': ((253, 232, 232), ROOD), 'b': (ACCENT, BLAUW)}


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

    # ---------------------------------------------------------------- scherm natekenen
    def scherm_hoogte(s, w):
        hh = 9 + 4
        for r in s.get('r') or []:
            soort = r[0]
            if soort in ('t',):
                hh += regels(w - 10, 4.6, r[1], 9) * 4.6 + 2
            elif soort == 'h':
                hh += regels(w - 10, 5.6, r[1], 11, 'B') * 5.6 + 2
            elif soort in ('k', 'K'):
                hh += 10
            elif soort in ('v', 'V'):
                hh += 13
            elif soort == 'x':
                hh += 7
            elif soort == 'm':
                hh += regels(w - 16, 4.6, r[1], 9) * 4.6 + 6
            elif soort == 'mail':
                hh += 15
            elif soort == 'qr':
                hh += 28
        return hh + 3

    def scherm(s):
        tel = bool(s.get('tel'))
        w = 62 if tel else 118
        hh = scherm_hoogte(s, w) + (8 if tel else 0)
        ruimte(hh + 6)
        x0 = 20 + (B - w) / 2
        y0 = p.get_y() + 1
        # schaduw + rand
        p.set_fill_color(225, 230, 236)
        p.rect(x0 + 1.2, y0 + 1.2, w, hh, style='F', round_corners=True, corner_radius=4 if tel else 2)
        p.set_fill_color(*WIT)
        p.set_draw_color(*RAND)
        p.rect(x0, y0, w, hh, style='DF', round_corners=True, corner_radius=4 if tel else 2)
        # titelbalk
        yb = y0 + (4 if tel else 0)
        p.set_fill_color(*(LEI if tel else BLAUW))
        p.rect(x0 + (3 if tel else 0), yb, w - (6 if tel else 0), 8, style='F', round_corners=not tel, corner_radius=2)
        if not tel:
            for i, kl in enumerate(((237, 106, 94), (245, 191, 79), (98, 197, 84))):
                p.set_fill_color(*kl)
                p.ellipse(x0 + 3 + i * 4, yb + 2.8, 2.4, 2.4, style='F')
        p.set_xy(x0 + (4 if tel else 16), yb + 1.5)
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*WIT)
        p.cell(w - 20, 5, str(s.get('app') or '')[:48])
        y = yb + 12
        xi, wi = x0 + 5, w - 10
        for r in s.get('r') or []:
            soort = r[0]
            if soort == 't':
                p.set_xy(xi, y)
                p.set_font('Lato', '', 9)
                p.set_text_color(*LEI)
                n = regels(wi, 4.6, r[1], 9)
                p.multi_cell(wi, 4.6, r[1], align='L')
                y += n * 4.6 + 2
            elif soort == 'h':
                p.set_xy(xi, y)
                p.set_font('Lato', 'B', 11)
                p.set_text_color(*NAVY)
                n = regels(wi, 5.6, r[1], 11, 'B')
                p.multi_cell(wi, 5.6, r[1], align='L')
                y += n * 5.6 + 2
            elif soort in ('k', 'K'):
                p.set_font('Lato', 'B', 9)
                bw = min(wi, p.get_string_width(r[1]) + 12)
                if soort == 'K':
                    p.set_fill_color(*BLAUW)
                    p.set_draw_color(*ORANJE)
                    p.set_line_width(1.1)
                    p.rect(xi - 1.2, y - 1.2, bw + 2.4, 9.4, style='D', round_corners=True, corner_radius=2)
                    p.set_line_width(0.2)
                    p.rect(xi, y, bw, 7, style='F', round_corners=True, corner_radius=1.5)
                    p.set_text_color(*WIT)
                else:
                    p.set_fill_color(*LICHT)
                    p.set_draw_color(*RAND)
                    p.rect(xi, y, bw, 7, style='DF', round_corners=True, corner_radius=1.5)
                    p.set_text_color(*LEI)
                p.set_xy(xi, y + 1)
                p.cell(bw, 5, r[1], align='C')
                if soort == 'K':
                    pijl(xi + bw + 3, y + 3.5, w - (xi - x0) - bw - 6, 'klik hier')
                y += 10
            elif soort in ('v', 'V'):
                p.set_xy(xi, y)
                p.set_font('Lato', '', 7.5)
                p.set_text_color(*GRIJS)
                p.cell(wi, 3.5, r[1])
                fw = wi * (0.78 if soort == 'V' else 1)
                p.set_fill_color(*WIT)
                if soort == 'V':
                    p.set_draw_color(*ORANJE)
                    p.set_line_width(0.9)
                else:
                    p.set_draw_color(*RAND)
                p.rect(xi, y + 4, fw, 7, style='DF', round_corners=True, corner_radius=1)
                p.set_line_width(0.2)
                p.set_xy(xi + 2, y + 5)
                p.set_font('Lato', '', 9)
                p.set_text_color(*LEI)
                p.cell(fw - 4, 5, str(r[2])[:60])
                if soort == 'V':
                    pijl(xi + fw + 2, y + 7.5, wi - fw - 2, 'typ')
                y += 13
            elif soort == 'x':
                p.set_draw_color(*RAND)
                p.set_fill_color(*(BLAUW if r[2] else WIT))
                p.rect(xi, y + 0.8, 4, 4, style='DF', round_corners=True, corner_radius=0.8)
                if r[2]:
                    p.set_draw_color(*WIT)
                    p.set_line_width(0.6)
                    p.line(xi + 0.9, y + 2.9, xi + 1.8, y + 3.9)
                    p.line(xi + 1.8, y + 3.9, xi + 3.2, y + 1.6)
                    p.set_line_width(0.2)
                p.set_xy(xi + 6, y)
                p.set_font('Lato', '', 9)
                p.set_text_color(*LEI)
                p.cell(wi - 6, 5.6, r[1])
                y += 7
            elif soort == 'm':
                bg, fg = MELD.get(r[2] if len(r) > 2 else 'b', MELD['b'])
                n = regels(wi - 6, 4.6, r[1], 9)
                hm = n * 4.6 + 4
                p.set_fill_color(*bg)
                p.rect(xi, y, wi, hm, style='F', round_corners=True, corner_radius=1.5)
                p.set_fill_color(*fg)
                p.rect(xi, y, 1.4, hm, style='F')
                p.set_xy(xi + 4, y + 2)
                p.set_font('Lato', 'B', 9)
                p.set_text_color(*fg)
                p.multi_cell(wi - 6, 4.6, r[1], align='L')
                y += hm + 2
            elif soort == 'mail':
                p.set_fill_color(*LICHT)
                p.rect(xi, y, wi, 13, style='F')
                p.set_fill_color(*CYAAN)
                p.ellipse(xi + 2, y + 3, 7, 7, style='F')
                p.set_xy(xi + 11, y + 1.5)
                p.set_font('Lato', 'B', 8.5)
                p.set_text_color(*LEI)
                p.cell(wi - 12, 4.5, str(r[1])[:64])
                p.set_xy(xi + 11, y + 6.5)
                p.set_font('Lato', '', 8.5)
                p.cell(wi - 30, 4.5, str(r[2])[:58])
                if len(r) > 3 and r[3]:
                    p.set_fill_color(255, 243, 224)
                    p.rect(xi + wi - 16, y + 6.6, 14, 4.4, style='F', round_corners=True, corner_radius=1)
                    p.set_xy(xi + wi - 16, y + 6.6)
                    p.set_font('Lato', 'B', 7)
                    p.set_text_color(*ORANJE)
                    p.cell(14, 4.4, 'Extern', align='C')
                y += 15
            elif soort == 'qr':
                q = 24
                qx = xi + (wi - q) / 2
                p.set_fill_color(*LEI)
                import random
                rnd = random.Random(7)
                c = q / 12
                for i in range(12):
                    for j in range(12):
                        hoek = (i < 3 and j < 3) or (i < 3 and j > 8) or (i > 8 and j < 3)
                        if hoek or rnd.random() < 0.45:
                            p.rect(qx + i * c, y + j * c, c, c, style='F')
                y += 28
        p.set_y(y0 + hh + 5)

    def pijl(x, y, ruimte_mm, woord='klik'):
        if ruimte_mm < 14:
            return
        p.set_draw_color(*ORANJE)
        p.set_fill_color(*ORANJE)
        p.set_line_width(0.8)
        p.line(x + 3, y, x + 9, y)
        p.polygon([(x, y), (x + 3.5, y - 2), (x + 3.5, y + 2)], style='F')
        p.set_line_width(0.2)
        p.set_xy(x + 10, y - 2.5)
        p.set_font('Lato', 'B', 8)
        p.set_text_color(*ORANJE)
        p.cell(ruimte_mm - 10, 5, woord)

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
    nodig = h.get('nodig') or []
    p.set_fill_color(*LICHT)
    hn = max(24, 10 + len(nodig) * 5.5)
    p.rect(76, y, B - 56, hn, style='F', round_corners=True, corner_radius=2)
    p.set_xy(81, y + 4)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    p.cell(B - 66, 5, 'Dit heb je nodig')
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*LEI)
    yy = y + 10
    for n in nodig or ['Niets bijzonders']:
        p.set_xy(81, yy)
        p.cell(B - 66, 5.5, '•  ' + n)
        yy += 5.5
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

    # ---------------------------------------------------------------- stappen
    p.add_page()
    kop('Stap voor stap')
    for i, s in enumerate(h['stappen'], 1):
        n = regels(B - 16, 5.8, s['x'], 11)
        ruimte(n * 5.8 + 22 + (40 if s.get('s') else 0))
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
        p.multi_cell(B - 15, 7, s['t'], align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_x(35)
        p.set_font('Lato', '', 11)
        p.set_text_color(*LEI)
        p.multi_cell(B - 15, 5.8, s['x'], align='L', new_x='LMARGIN', new_y='NEXT')
        p.ln(2)
        if s.get('s'):
            scherm(s['s'])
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
