"""PDF 'Overzicht actieve medewerkers' voor de klant (huisstijl zoals de andere rapporten)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from .h_rapport import BLAUW, GRIJS, LEI, MAP, NAVY, _nl_datum


def _kort(s: str, n: int) -> str:
    s = str(s or '')
    return s if len(s) <= n else s[:n - 1] + '…'


def maak_pdf(klant: str, rijen: list[dict], kol: dict, notitie: str = '') -> bytes:
    from fpdf import FPDF
    nu = datetime.now()

    class Rapport(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Actieve medewerkers {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4', orientation='L' if kol.get('dept') and kol.get('title') and kol.get('licenses') else 'P')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(16, 16, 16)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B = p.epw

    # Kop: band met logo, titel en klant
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, p.w, 38, 'F')
    p.set_fill_color(255, 255, 255)
    p.rect(p.w - 16 - 60.1, 10, 60.1, 18, 'F')
    p.image(str(MAP / 'logo.png'), x=p.w - 16 - 57.1, y=12.5, h=13)
    p.set_xy(16, 10)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(255, 255, 255)
    p.cell(0, 9, 'Overzicht actieve medewerkers')
    p.set_xy(16, 21)
    p.set_font('Lato', '', 12)
    p.cell(0, 7, klant)
    p.set_y(46)

    # Kerncijfers
    p.set_font('Lato', '', 10)
    p.set_text_color(*LEI)
    p.multi_cell(B, 5.2, f'Peildatum: {_nl_datum(nu)}. Dit overzicht bevat de medewerkers met een actief Microsoft 365-account en een licentie. '
                         'Functie- en systeemaccounts (zoals scanners en gedeelde postvakken) zijn niet meegeteld.',
                 new_x='LMARGIN', new_y='NEXT')
    if notitie:
        p.ln(1.5)
        p.set_font('Lato', 'I', 10)
        p.multi_cell(B, 5.2, notitie, new_x='LMARGIN', new_y='NEXT')
    p.ln(4)

    # Tegels: totaal + per licentie
    per_lic = Counter(l for r in rijen for l in (r.get('licenses') or []))
    tegels = [('Actieve medewerkers', len(rijen))] + (per_lic.most_common(3) if kol.get('licenses') else [])
    w = (B - 4 * (len(tegels) - 1)) / len(tegels)
    y = p.get_y()
    for i, (t, n) in enumerate(tegels):
        x = 16 + i * (w + 4)
        p.set_fill_color(*((0, 63, 107) if i == 0 else (238, 245, 250)))
        p.rect(x, y, w, 20, 'F')
        p.set_xy(x + 4, y + 2.5)
        p.set_font('LatoBlack', '', 17)
        p.set_text_color(*((255, 255, 255) if i == 0 else NAVY))
        p.cell(w - 8, 9, str(n))
        p.set_xy(x + 4, y + 11.5)
        p.set_font('Lato', '', 8.5)
        p.cell(w - 8, 5, _kort(t, int(w / 1.7)))
    p.set_y(y + 26)

    # Tabel
    kolommen = [('name', 'Naam', 3.0)]
    if kol.get('mail', True):
        kolommen.append(('mail', 'E-mailadres', 3.2))
    if kol.get('title'):
        kolommen.append(('title', 'Functie', 2.2))
    if kol.get('dept'):
        kolommen.append(('dept', 'Afdeling', 2.0))
    if kol.get('office'):
        kolommen.append(('office', 'Locatie', 1.8))
    if kol.get('licenses'):
        kolommen.append(('licenses', 'Licentie(s)', 4.0))
    tot = sum(k[2] for k in kolommen)
    breed = [B * k[2] / tot for k in kolommen]

    def kopregel():
        p.set_font('Lato', 'B', 8.5)
        p.set_fill_color(*NAVY)
        p.set_text_color(255, 255, 255)
        p.cell(8, 7, ' #', fill=True)
        for (_, t, _), bw in zip(kolommen, breed):
            p.cell(bw - 8 / len(kolommen), 7, ' ' + t, fill=True)
        p.ln(7)

    kopregel()
    for i, r in enumerate(rijen):
        if p.get_y() > p.h - 26:
            p.add_page()
            kopregel()
        p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
        p.set_font('Lato', '', 8.5)
        p.set_text_color(*GRIJS)
        p.cell(8, 6.4, f' {i + 1}', fill=True)
        p.set_text_color(*LEI)
        for (k, _, _), bw in zip(kolommen, breed):
            bw = bw - 8 / len(kolommen)
            v = r.get(k) or ''
            if k == 'mail':
                v = v or r.get('upn') or ''
            if isinstance(v, list):
                v = ', '.join(v)
            p.set_font('Lato', 'B' if k == 'name' else '', 8.5)
            p.cell(bw, 6.4, ' ' + _kort(v, int(bw / 1.55)), fill=True)
        p.ln(6.4)

    if kol.get('licenses') and per_lic:
        p.ln(6)
        if p.get_y() > p.h - 40:
            p.add_page()
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        p.cell(0, 7, 'Licenties van deze medewerkers', new_x='LMARGIN', new_y='NEXT')
        p.ln(1)
        for naam, n in per_lic.most_common():
            p.set_font('Lato', '', 9.5)
            p.set_text_color(*LEI)
            p.cell(B * 0.6, 6, naam)
            p.set_font('Lato', 'B', 9.5)
            p.cell(0, 6, str(n), new_x='LMARGIN', new_y='NEXT')
    return bytes(p.output())
