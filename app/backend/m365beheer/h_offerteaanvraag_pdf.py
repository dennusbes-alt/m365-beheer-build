"""Werkofferte als PDF (huisstijl Justdata): regels per groep, eenmalig / per maand / per jaar, arbeid vaste prijs of nacalculatie."""
from __future__ import annotations

from datetime import datetime, timedelta

from .h_rapport import GRIJS, LEI, MAP, NAVY, _nl_datum

LICHT = (244, 247, 250)
RAND = (220, 228, 235)
GROEP = [('pakket', 'Beheerpakket'), ('licentie', 'Microsoft 365-licenties'), ('abonnement', 'Abonnementen'), ('telefonie', 'Telefonie'),
         ('product', 'Hardware en producten'), ('arbeid', 'Arbeid'), ('eenmalig', 'Eenmalige kosten')]
PER = {'maand': 'p/m', 'jaar': 'p/j', 'eenmalig': 'eenmalig'}


def _eur(v: float) -> str:
    s = f'{float(v or 0):,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return f'EUR {s}'


def maak_pdf(o: dict, t: dict, concept: bool = False, anker: bool = False, paraaf: tuple = ()) -> bytes:
    """anker/paraaf: voor Signify (zelfde onzichtbare ankers als de contractdocumenten): handtekeningveld linksboven ANKER in het vak,
    parafeervakjes onderaan elke pagina behalve de laatste."""
    from fpdf import FPDF
    from .h_contractdocs_pdf import ANKER, PARAAF
    from .h_contractdocs_tekst import bij_tekst
    from .h_offerteaanvraag import soort_regel
    nu = datetime.now()
    q = o.get('quote') or {}

    class Pdf(FPDF):
        def header(self):
            if concept:
                self.set_font('LatoBlack', '', 50)
                self.set_text_color(235, 238, 242)
                with self.rotation(35, 105, 160):
                    self.text(45, 175, 'CONCEPT')

        def footer(self):
            if paraaf and not getattr(self, 'laatste', False):   # parafeervakjes (niet op de laatste pagina: daar de handtekening)
                bw, bh, y0 = 30, 11, self.h - 31
                for i, wie in enumerate(reversed(paraaf)):
                    x0 = 190 - bw - i * (bw + 4)
                    self.set_draw_color(*RAND)
                    self.rect(x0, y0, bw, bh)
                    self.set_font('Lato', '', 1)
                    self.set_text_color(255, 255, 255)
                    self.set_xy(x0 + 1, y0 + 1)
                    self.cell(20, 1, PARAAF[wie])
                    self.set_font('Lato', '', 6.5)
                    self.set_text_color(*GRIJS)
                    self.set_xy(x0, y0 + bh + 0.5)
                    self.cell(bw, 3, 'Paraaf ' + ('Justdata' if wie == 'justdata' else 'klant'), align='C')
            self.set_y(-13)
            self.set_draw_color(*RAND)
            self.line(20, self.get_y() - 1, 190, self.get_y() - 1)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(85, 6, f"Justdata  |  Offerte {o.get('nr')}")
            self.cell(85, 6, f'{_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    ONDER = 36 if paraaf else 18   # ondermarge: met parafeervakjes hoger (alle pagina-eindcontroles rekenen hiermee)
    p.set_auto_page_break(True, margin=ONDER)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B = p.epw
    p.image(str(MAP / 'logo.png'), x=20, y=16, h=13)
    p.set_xy(110, 16)
    p.set_font('LatoBlack', '', 18)
    p.set_text_color(*NAVY)
    p.cell(80, 8, 'Offerte', align='R', new_x='LMARGIN', new_y='NEXT')
    p.set_x(110)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    geldig = nu + timedelta(days=int(q.get('validDays') or 30))
    p.cell(80, 5, f"Nummer {o.get('nr')}  |  {nu:%d-%m-%Y}  |  geldig tot {geldig:%d-%m-%Y}", align='R', new_x='LMARGIN', new_y='NEXT')
    p.ln(10)
    p.set_font('Lato', '', 9)
    p.cell(B, 5, 'Voor', new_x='LMARGIN', new_y='NEXT')
    p.set_font('LatoBlack', '', 14)
    p.set_text_color(*NAVY)
    p.cell(B, 7, str(o.get('company') or ''), new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 9.5)
    p.set_text_color(*LEI)
    from .h_offerteaanvraag import contact_naam
    if contact_naam(o.get('contactName')):
        p.cell(B, 5.5, f"T.a.v. {contact_naam(o['contactName'])}", new_x='LMARGIN', new_y='NEXT')
    p.ln(3)
    p.set_font('Lato', 'B', 11)
    p.cell(B, 6, str(o.get('title') or ''), new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 9.5)
    if q.get('intro'):
        p.multi_cell(B, 5, q['intro'])
        p.ln(2)

    kol = [('Omschrijving', 92), ('Aantal', 18), ('Prijs', 28)]
    kol.append(('Totaal', B - sum(w for _, w in kol)))
    regels = [r for r in q.get('regels') or [] if str(r.get('naam') or '').strip()]
    producten = {str(r.get('code') or ''): r for r in regels if soort_regel(r) == 'product'}   # v2.139: 'Abonnement per jaar bij <product>'
    for sleutel, titel in GROEP:
        rijen = [r for r in regels if soort_regel(r) == sleutel]
        if not rijen:
            continue
        if p.get_y() > p.h - ONDER - 32:
            p.add_page()
        p.ln(2)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*NAVY)
        p.cell(B, 6, titel + (' (vaste prijs)' if sleutel == 'arbeid' and q.get('labour') == 'vast' else
                              ' (nacalculatie: werkelijk bestede uren, dit is een schatting)' if sleutel == 'arbeid' else ''), new_x='LMARGIN', new_y='NEXT')
        p.set_fill_color(*NAVY)
        p.set_text_color(255, 255, 255)
        p.set_font('Lato', 'B', 8.5)
        for k, w in kol:
            p.cell(w, 6.5, ' ' + k, fill=True, align='L' if k == 'Omschrijving' else 'R')
        p.ln(6.5)
        for n, r in enumerate(rijen):
            oms = bij_tekst(r, producten.get(str(r.get('bij') or '')))
            tekst = str(r['naam']) + (f"\n{oms}" if oms else '')
            p.set_font('Lato', '', 8.6)
            lijnen = p.multi_cell(kol[0][1] - 2, 4.3, tekst, dry_run=True, output='LINES')
            h = max(6.5, 4.3 * len(lijnen) + 2)
            if p.get_y() + h > p.h - ONDER - 4:
                p.add_page()
            y = p.get_y()
            if n % 2:
                p.set_fill_color(*LICHT)
                p.rect(20, y, B, h, 'F')
            p.set_text_color(*LEI)
            p.set_xy(21, y + 1)
            p.multi_cell(kol[0][1] - 2, 4.3, tekst)
            p.set_xy(20 + kol[0][1], y + 1)
            aantal = float(r.get('aantal') or 0)
            prijs = float(r.get('prijs') or 0)
            per = PER.get(r.get('periode') or ('eenmalig' if sleutel in ('product', 'arbeid', 'eenmalig') else 'maand'), '')
            p.cell(kol[1][1], 4.3, f'{aantal:g}' + (' u' if sleutel == 'arbeid' else ''), align='R')
            p.cell(kol[2][1], 4.3, _eur(prijs), align='R')
            p.cell(kol[3][1], 4.3, f"{_eur(aantal * prijs)} {per if per != 'eenmalig' else ''}".strip(), align='R')
            p.set_xy(20, y + h)

    p.ln(4)
    if p.get_y() > p.h - ONDER - 42:
        p.add_page()
    p.set_draw_color(*RAND)
    p.line(20, p.get_y(), 190, p.get_y())
    p.ln(2)
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*NAVY)
    for label, w in (('Eenmalig (excl. btw)', t.get('eenmalig')), ('Per maand (excl. btw)', t.get('maand')), ('Per jaar (excl. btw)', t.get('jaar'))):
        if w:
            p.cell(B - 45, 6, label, align='R')
            p.cell(45, 6, _eur(w), align='R', new_x='LMARGIN', new_y='NEXT')
    if q.get('labour') == 'nacalculatie' and t.get('arbeid'):
        p.set_font('Lato', '', 8.6)
        p.set_text_color(*LEI)
        p.cell(B, 5, f"Arbeid op nacalculatie, geschat {_eur(t['arbeid'])}: u betaalt de werkelijk bestede tijd tegen het genoemde uurtarief.",
               new_x='LMARGIN', new_y='NEXT')
    p.ln(6)
    p.set_font('Lato', '', 8.6)
    p.set_text_color(*LEI)
    p.multi_cell(B, 4.6, 'Alle prijzen zijn exclusief btw. Abonnementen en licenties worden maandelijks (of per jaar, waar vermeld) gefactureerd vanaf de '
                         'ingangsdatum; hardware en eenmalige kosten na levering. Op deze offerte zijn de algemene voorwaarden van Justdata van toepassing.')
    # ondertekening: twee vakken (klant links, Justdata rechts); bij Signify staat het handtekeningveld op het anker in het vak
    if p.get_y() > p.h - ONDER - 62:
        p.add_page()
    p.laatste = True   # vanaf hier geen parafeervakjes meer (laatste pagina = handtekening)
    p.ln(8)
    y = p.get_y()
    kw = (B - 10) / 2
    for k, (wie, kop, naam) in enumerate(((1, 'Voor akkoord (klant)', contact_naam(o.get('contactName'))), (0, 'Namens Justdata', o.get('salesBy') or ''))):
        x0 = 20 + k * (kw + 10)
        p.set_font('Lato', 'B', 9.5)
        p.set_text_color(*NAVY)
        p.set_xy(x0, y)
        p.cell(kw, 5, kop)
        p.set_text_color(*LEI)
        ry = y + 7
        for lab, w in (('Naam', naam if wie == 0 else ''), ('Datum', '')):
            p.set_font('Lato', '', 8.6)
            p.set_text_color(*GRIJS)
            p.set_xy(x0, ry)
            p.cell(15, 5.5, lab)
            p.set_font('Lato', 'B', 9)
            p.set_text_color(*LEI)
            if w:
                p.cell(kw - 15, 5.5, str(w))
            else:
                p.set_draw_color(*RAND)
                p.line(x0 + 15, ry + 4.6, x0 + kw, ry + 4.6)
            ry += 6.5
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*GRIJS)
        p.set_xy(x0, ry + 1)
        p.cell(40, 4, 'Handtekening')
        p.set_draw_color(*RAND)
        p.set_dash_pattern(dash=1.2, gap=1)
        p.rect(x0, ry + 5, kw, 26)
        p.set_dash_pattern()
        if anker:   # Signify zet het handtekeningveld linksboven dit (witte, piepkleine) woord
            p.set_font('Lato', '', 1)
            p.set_text_color(255, 255, 255)
            p.set_xy(x0 + 2, ry + 7)
            p.cell(20, 1, ANKER[wie])
    return bytes(p.output())
