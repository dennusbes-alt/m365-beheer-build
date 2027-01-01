"""Jaarlijks alignement als PDF (h_alignement): totaalrapport (alle kaders) of één kader (NIS2, ISO 27001, AVG).

Opbouw: voorblad, managementsamenvatting (score per kader, verschil met vorig jaar, belangrijkste verbeterpunten), per kader een
hoofdstuk (uitleg van het kader, technische maatregelen per onderwerp, organisatorische maatregelen), bewijs uit onze diensten,
verbeterplan (wie, wanneer, prioriteit) en een woordenlijst. Gewone taal; vaktermen worden uitgelegd.
"""
from __future__ import annotations

from datetime import datetime

from . import h_grafiek_pdf as G
from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
RAND = (220, 228, 235)
WIT = (255, 255, 255)
STATUS_NL = {'ok': 'In orde', 'warn': 'Aandacht', 'err': 'Niet in orde', 'unknown': 'Niet te meten'}
ANTW_NL = {'ja': 'Ja', 'deels': 'Deels', 'nee': 'Nee', 'nvt': 'N.v.t.', '': 'Open'}
EIGENAAR = {'justdata': 'Justdata', 'klant': 'Uw organisatie', 'samen': 'Samen'}
WOORDEN = {
    'Alignement': 'De jaarlijkse ronde waarin we samen kijken of de beveiliging en afspraken nog passen bij de eisen (NIS2, ISO 27001, AVG).',
    'Technische meting': 'Een controle die de app automatisch uitvoert in uw Microsoft 365-omgeving, zoals of meerstapsverificatie aan staat.',
    'Organisatorische maatregel': 'Afspraken, beleid en procedures die niet technisch te meten zijn, zoals een datalekprocedure.',
    'MFA': 'Meerstapsverificatie: naast het wachtwoord een tweede stap, bijvoorbeeld een melding in de Authenticator-app.',
    'Verbeterplan': 'De lijst met punten die nog niet in orde zijn, met wie het oppakt en wanneer.',
    'ISMS': 'Managementsysteem voor informatiebeveiliging: de manier waarop een organisatie beveiliging plant, uitvoert, controleert en verbetert (ISO 27001).',
    'Zorgplicht': 'De NIS2-verplichting om passende maatregelen te nemen voor de beveiliging van netwerk- en informatiesystemen.',
    'Verwerkersovereenkomst': 'Afspraken met een leverancier die persoonsgegevens voor u verwerkt (AVG artikel 28).',
}


def _kleur(pct):
    return GRIJS if pct is None else GROEN if pct >= 80 else ORANJE if pct >= 55 else ROOD


def maak_pdf(d: dict, kader: str | None, door: str = '') -> bytes:
    from fpdf import FPDF
    from .h_alignement import KADERS
    nu = datetime.now()
    klant, jaar = d['name'], d['year']
    kaders = [kader] if kader else list(d['frameworks'])
    titel = f"Jaarlijks alignement {KADERS[kader]['name']}" if kader else 'Jaarlijks alignement'

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_draw_color(*RAND)
            self.line(20, self.get_y() - 1, 190, self.get_y() - 1)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(110, 6, f'{titel} {jaar}  |  {klant}'[:90])
            self.cell(60, 6, f'Justdata  |  pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    B = p.epw

    def mc(*a, **kw):
        return p.multi_cell(*a, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', 'align': 'L', **kw})

    def ruimte(mm):
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def tekst(t, g=10, kl=LEI, st='', h=5.4):
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(B, h, t)

    def hoofdstuk(nr, t, intro=''):
        p.add_page()
        p.set_fill_color(*BLAUW)
        p.rect(20, p.get_y(), 4, 11, 'F')
        p.set_x(27)
        p.set_font('LatoBlack', '', 19)
        p.set_text_color(*NAVY)
        p.cell(B - 7, 11, f'{nr}  {t}', new_x='LMARGIN', new_y='NEXT')
        p.ln(2)
        if intro:
            tekst(intro, 10, GRIJS)
            p.ln(2)

    def kop(t, blok=0):
        ruimte(max(22, blok + 16))
        p.ln(4)
        p.set_font('LatoBlack', '', 12.5)
        p.set_text_color(*NAVY)
        mc(B, 6.5, t)
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.6)
        p.line(20, p.get_y() + 0.5, 34, p.get_y() + 0.5)
        p.set_line_width(0.2)
        p.ln(3.5)

    def kader_(t, kop_='Wat betekent dit?'):
        p.set_font('Lato', '', 9.3)
        regels = len(p.multi_cell(B - 14, 4.8, t, dry_run=True, output='LINES'))
        hoogte = 9 + regels * 4.8 + 3
        ruimte(hoogte + 3)
        y = p.get_y()
        p.set_fill_color(*ACCENT)
        p.rect(20, y, B, hoogte, style='F', round_corners=True, corner_radius=2)
        p.set_fill_color(*CYAAN)
        p.rect(20, y, 1.6, hoogte, style='F')
        p.set_xy(27, y + 3)
        p.set_font('Lato', 'B', 9.3)
        p.set_text_color(*NAVY)
        p.cell(B - 14, 5, kop_, new_x='LEFT', new_y='NEXT')
        p.set_x(27)
        p.set_font('Lato', '', 9.3)
        p.set_text_color(*LEI)
        p.multi_cell(B - 14, 4.8, t, align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_y(y + hoogte + 4)

    def tabel(koppen, rijen, kleuren=None):
        """koppen: (titel, breedte-fractie). Tekst loopt door over meerdere regels (multi_cell per rij)."""
        ws = [B * f for _, f in koppen]

        def kopregel():
            p.set_font('Lato', 'B', 8.5)
            p.set_fill_color(*NAVY)
            p.set_text_color(*WIT)
            for (t, _), w in zip(koppen, ws):
                p.cell(w, 7, '  ' + t, fill=True)
            p.ln(7)
        ruimte(18)
        kopregel()
        for i, r in enumerate(rijen):
            p.set_font('Lato', '', 8.3)
            hoog = max(len(p.multi_cell(w - 4, 4.4, str(v), dry_run=True, output='LINES')) for w, v in zip(ws, r)) * 4.4 + 2.6
            if p.get_y() + hoog > p.h - 20:
                p.add_page()
                kopregel()
            y = p.get_y()
            p.set_fill_color(*(LICHT if i % 2 else WIT))
            p.rect(20, y, B, hoog, 'F')
            x = 20
            for j, (w, v) in enumerate(zip(ws, r)):
                kl = (kleuren[i][j] if kleuren and kleuren[i] and j < len(kleuren[i]) and kleuren[i][j] else LEI)
                p.set_text_color(*kl)
                p.set_font('Lato', 'B' if kl != LEI else '', 8.3)
                p.set_xy(x + 2, y + 1.3)
                p.multi_cell(w - 4, 4.4, str(v), align='L')
                x += w
            p.set_xy(20, y + hoog)
        p.ln(3)

    def niets(t):
        p.set_font('Lato', '', 9.5)
        regels = len(p.multi_cell(B - 10, 5, t, dry_run=True, output='LINES'))
        h = regels * 5 + 6
        ruimte(h + 2)
        y = p.get_y()
        p.set_fill_color(*LICHT)
        p.rect(20, y, B, h, style='F', round_corners=True, corner_radius=2)
        p.set_xy(25, y + 3)
        p.set_text_color(*GRIJS)
        p.multi_cell(B - 10, 5, t, align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_y(y + h + 3)

    def punten(zinnen, kl=CYAAN):
        for zin in zinnen:
            p.set_font('Lato', '', 10)
            regels = len(p.multi_cell(B - 7, 5.6, zin, dry_run=True, output='LINES'))
            ruimte(regels * 5.6 + 2)
            y = p.get_y()
            p.set_fill_color(*kl)
            p.ellipse(21, y + 1.6, 2.6, 2.6, style='F')
            p.set_xy(27, y)
            p.set_text_color(*LEI)
            p.multi_cell(B - 7, 5.6, zin, align='L', new_x='LMARGIN', new_y='NEXT')
            p.ln(0.8)

    def meters(items):
        """items: (label, pct). Halve-cirkelmeters naast elkaar."""
        ruimte(42)
        y = p.get_y() + 22
        w = B / max(1, len(items))
        for i, (lab, pct) in enumerate(items):
            G.meter(p, 20 + w * i + w / 2, y, 19, pct, lab, drempels=(80, 55))
        p.set_y(y + 12)

    # ------------------------------------------------------------ voorblad
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 150, 'F')
    p.set_fill_color(*NAVY)
    p.rect(0, 150, 210, 4, 'F')
    G.ring(p, 182, 34, 46, 38, 0, 359.99, (40, 140, 184))
    G.ring(p, 182, 34, 30, 26, 0, 359.99, (52, 152, 196))
    p.image(str(MAP / 'logo-wit.png'), x=24, y=24, h=16)
    p.set_xy(20, 74)
    p.set_font('Lato', '', 13)
    p.set_text_color(*WIT)
    mc(B, 7, titel)
    p.set_x(20)
    p.set_font('LatoBlack', '', 30)
    mc(B, 13, klant)
    p.set_x(20)
    p.set_font('Lato', 'B', 14)
    mc(B, 8, f"{jaar}  ·  {', '.join(KADERS[k]['long'] for k in kaders)}")
    p.set_xy(20, 166)
    for a, b in (('Voor', klant), ('Jaar', str(jaar)), ('Datum', _nl_datum(nu)), ('Opgesteld door', f'{door}, Justdata' if door else 'Justdata'),
                 ('Kaders', ', '.join(KADERS[k]['long'] for k in kaders))):
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(36, 7.5, a)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(B - 36, 7.5, b)
    p.ln(8)
    tekst('Elk jaar kijken we samen of de beveiliging van uw organisatie nog past bij de eisen en afspraken. Dit rapport laat zien hoe u ervoor staat, '
          'wat er sinds vorig jaar is veranderd en welke verbeterpunten er nog zijn, met wie ze oppakt. Achterin staat een korte woordenlijst.', 10, GRIJS, h=5.6)

    # ------------------------------------------------------------ samenvatting
    nr = 1
    hoofdstuk(f'{nr}.', 'Managementsamenvatting', 'De belangrijkste punten op één pagina.')
    meters([(KADERS[k]['name'], d['perFramework'][k]['scores']['total']) for k in kaders])
    zinnen = [z for z in d['summary'] if not any(KADERS[o]['name'] + ':' in z for o in d['frameworks'] if o not in kaders)] if kader else d['summary']
    punten(zinnen)
    hoort = lambda a: not kader or kader in (a.get('frameworks') or [a.get('framework')]) or not (a.get('frameworks') or a.get('framework'))  # noqa: E731
    acties = [a for a in d['actions'] if a.get('status') == 'open' and hoort(a)]
    hoog = [a for a in acties if a.get('prio') == 'hoog'][:6]
    if hoog:
        kop('Belangrijkste verbeterpunten')
        punten([f"{a['text']} ({EIGENAAR.get(a.get('owner'), 'Justdata')}{', vóór ' + a['due'] if a.get('due') else ''})" for a in hoog], ORANJE)
    kader_('Een score van 80% of meer is goed. Tussen 55% en 80% is er werk aan de winkel; daaronder zijn er belangrijke punten die snel aandacht nodig hebben. '
           'De score combineert de technische meting in Microsoft 365 en de afspraken en procedures binnen uw organisatie.')

    # ------------------------------------------------------------ per kader
    for k in kaders:
        nr += 1
        f = d['perFramework'][k]
        hoofdstuk(f'{nr}.', f['long'], f['intro'])
        s, v = f['scores'], f.get('prev') or {}
        meters([('Techniek', s['tech']), ('Organisatie', s['org']), ('Totaal', s['total'])])
        if v and v.get('total') is not None and s['total'] is not None:
            tekst(f"Vorig jaar: {v['total']}%. Nu: {s['total']}% ({'+' if s['total'] >= v['total'] else ''}{s['total'] - v['total']} punten).", 10, GRIJS)
        m = f.get('measurement')
        kop('Technische maatregelen (gemeten in Microsoft 365)')
        if not m:
            niets('Er is dit jaar nog geen technische meting gedaan.')
        else:
            tekst(f"Gemeten op {m.get('at') or '-'} in {m.get('tenant') or 'uw Microsoft 365-omgeving'}: {m['score']}% in orde.", 9.5, GRIJS)
            per_cat: dict = {}
            for c in m['checks']:
                per_cat.setdefault(c['category'], []).append(c)
            for cat, lijst in per_cat.items():
                kop(cat, 20)
                tabel([('Maatregel', .36), ('Stand', .14), ('Toelichting', .38), ('Verwijzing', .12)],
                      [[c['title'], STATUS_NL.get(c['status'], c['status']), c.get('text') or '', c.get('ref') or ''] for c in lijst],
                      [[None, {'ok': GROEN, 'warn': ORANJE, 'err': ROOD}.get(c['status'], GRIJS)] for c in lijst])
        kop('Organisatorische maatregelen')
        vr = f['questions']
        if not any(q['answer'] for q in vr):
            niets('De vragenlijst is nog niet ingevuld. Die nemen we samen met u door.')
        else:
            tabel([('Onderwerp', .2), ('Vraag', .38), ('Antwoord', .12), ('Toelichting', .2), ('Verwijzing', .1)],
                  [[q['topic'], q['question'], ANTW_NL.get(q['answer'], q['answer']), q.get('note') or '', q['ref']] for q in vr],
                  [[None, None, {'ja': GROEN, 'deels': ORANJE, 'nee': ROOD}.get(q['answer'], GRIJS)] for q in vr])

    # ------------------------------------------------------------ bewijs
    bewijs = d.get('evidence') or {}
    if bewijs:
        nr += 1
        hoofdstuk(f'{nr}.', 'Wat onze diensten aantonen', 'Bewijs uit de dagelijkse beveiliging en het beheer door Justdata. Dit kunt u laten zien aan opdrachtgevers en auditors.')
        for x in bewijs.values():
            kop(x['title'])
            if x.get('summary'):
                punten(x['summary'], GROEN)
            else:
                niets('Geen gegevens beschikbaar.' if str(x.get('none') or '').startswith('Niet op te halen') else x.get('none') or 'Geen gegevens.')   # geen technische fout naar de klant

    # ------------------------------------------------------------ verbeterplan
    nr += 1
    hoofdstuk(f'{nr}.', 'Verbeterplan', 'Wat er nog moet gebeuren, wie het oppakt en wanneer. Afgeronde punten staan onderaan.')
    alle = [a for a in d['actions'] if hoort(a)]
    volg = {'hoog': 0, 'midden': 1, 'laag': 2}

    def kn(a):
        return ', '.join(KADERS[x]['name'] for x in (a.get('frameworks') or [a.get('framework')]) if x in KADERS)
    open_ = sorted([a for a in alle if a.get('status') == 'open'], key=lambda a: (volg.get(a.get('prio'), 1), a.get('due') or '9999'))
    klaar = [a for a in alle if a.get('status') in ('klaar', 'opgelost')]
    if open_:
        tabel([('Verbeterpunt', .42), ('Kader', .17), ('Prioriteit', .11), ('Wie', .14), ('Wanneer', .16)],
              [[a['text'], kn(a), a.get('prio') or '', EIGENAAR.get(a.get('owner'), a.get('owner') or ''), a.get('due') or 'in overleg'] for a in open_],
              [[None, None, {'hoog': ROOD, 'midden': ORANJE}.get(a.get('prio'), GRIJS)] for a in open_])
    else:
        niets('Er staan geen verbeterpunten open.')
    if klaar:
        kop('Afgerond')
        tabel([('Verbeterpunt', .7), ('Kader', .15), ('Stand', .15)],
              [[a['text'], kn(a), 'Opgelost' if a.get('status') == 'opgelost' else 'Afgerond'] for a in klaar],
              [[None, None, GROEN] for _a in klaar])

    # ------------------------------------------------------------ woordenlijst
    nr += 1
    hoofdstuk(f'{nr}.', 'Woordenlijst')
    for w, uitleg in WOORDEN.items():
        ruimte(14)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*NAVY)
        mc(B, 5.6, w)
        tekst(uitleg, 9.5, LEI)
        p.ln(1.5)
    return bytes(p.output())
