"""Managementrapporten als PDF (v2.117): compleet (financieel, medewerkers, klanten, operationeel) of per onderdeel.
Huisstijl Justdata (Lato, navy/blauw/cyaan), grafieken uit h_grafiek_pdf. Alle bedragen excl. btw.
"""
from __future__ import annotations

from datetime import date, datetime

from . import h_grafiek_pdf as G
from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

LICHT = (244, 247, 250)
RAND = (220, 228, 235)
WIT = (255, 255, 255)
PAARS = (124, 92, 170)


def eur(v, dec: int = 0) -> str:
    return '-' if v is None else ('-' if v < 0 else '') + 'EUR ' + G.nl(abs(v), dec)


def pc(v) -> str:
    return '-' if v is None else f'{G.nl(v, 1 if v % 1 else 0)}%'


def uur(v) -> str:
    return '-' if v is None else G.nl(v, 1 if v % 1 else 0)


def duur(h) -> str:
    if h is None:
        return '-'
    if h < 1:
        return f'{max(1, round(h * 60))} min'
    if h < 24:
        return f'{G.nl(h, 1 if h < 10 and h % 1 else 0)} u'
    return f'{G.nl(h / 24, 1)} d'


def groei(nu, toen) -> tuple[str, tuple]:
    if not toen:
        return '', GRIJS
    g = (nu - toen) * 100 / abs(toen)
    return (f"{'+' if g >= 0 else '-'}{G.nl(abs(g), 0)}% t.o.v. vorige periode", GROEN if g >= 0 else ROOD)


def _datum(s: str) -> str:
    try:
        return _nl_datum(date.fromisoformat(s))
    except (TypeError, ValueError):
        return s


def maak(d: dict, deel: str, titel: str, door: str = '', overzicht: dict | None = None, alleen_mw=None, alleen_kl=None) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()
    periode = f"{_datum(d['from'])} t/m {_datum(d['to'])}"

    class R(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_draw_color(*RAND)
            self.line(15, self.get_y() - 1, 195, self.get_y() - 1)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            self.cell(90, 6, f'Justdata  |  {titel}  |  {periode}  |  vertrouwelijk')
            self.cell(90, 6, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = R(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(15, 16, 15)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    B = p.epw   # 180 mm

    def mc(w, h, t, **k):
        p.multi_cell(w, h, t, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', 'align': 'L', **k})

    def ruimte(mm):
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def hoofdstuk(nr, t, intro=''):
        p.add_page()
        p.set_fill_color(*NAVY)
        p.rect(0, 0, 210, 26, 'F')
        p.set_fill_color(*CYAAN)
        p.rect(0, 26, 210, 1.2, 'F')
        p.set_xy(15, 8)
        p.set_font('LatoBlack', '', 18)
        p.set_text_color(*WIT)
        p.cell(B, 10, f'{nr}  {t}')
        p.set_xy(15, 33)
        if intro:
            p.set_font('Lato', '', 9.5)
            p.set_text_color(*GRIJS)
            mc(B, 5, intro)
            p.ln(2)

    def kop(t, blok=30):
        ruimte(blok + 14)
        p.ln(4)
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        mc(B, 6.5, t)
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.6)
        p.line(15, p.get_y() + 0.5, 29, p.get_y() + 0.5)
        p.set_line_width(0.2)
        p.ln(3)

    def tekst(t, g=9.5, kl=LEI, st=''):
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(B, 4.8, t)

    def tegels(items, per_rij=4, hoogte=24):
        gap = 3.5
        w = (B - gap * (per_rij - 1)) / per_rij
        for i in range(0, len(items), per_rij):
            ruimte(hoogte + 4)
            y = p.get_y()
            for j, (label, waarde, sub, kl) in enumerate(items[i:i + per_rij]):
                x = 15 + j * (w + gap)
                p.set_fill_color(*LICHT)
                p.rect(x, y, w, hoogte, 'F', round_corners=True, corner_radius=1.6)
                p.set_fill_color(*(kl or BLAUW))
                p.rect(x, y, 1.6, hoogte, 'F')
                p.set_xy(x + 4.5, y + 3)
                p.set_font('Lato', '', 8)
                p.set_text_color(*GRIJS)
                p.cell(w - 6, 4, label)
                p.set_xy(x + 4.5, y + 7.5)
                p.set_font('LatoBlack', '', 14.5 if len(str(waarde)) < 12 else 12)
                p.set_text_color(*NAVY)
                p.cell(w - 6, 8, str(waarde))
                if sub:
                    txt, skl = sub if isinstance(sub, tuple) else (sub, GRIJS)
                    p.set_xy(x + 4.5, y + 16.5)
                    p.set_font('Lato', 'B' if skl != GRIJS else '', 7.3)
                    p.set_text_color(*skl)
                    p.multi_cell(w - 6, 3.3, str(txt)[:90], align='L')
            p.set_xy(15, y + hoogte + gap)

    def tabel(koppen, rijen, breedtes=None, kleur_kol=None, klein=False):
        """koppen: [(titel, 'L'|'R')]; breedtes in fracties; kleur_kol: fn(rij) -> (kolom-index, kleur) of None."""
        if not rijen:
            return
        n = len(koppen)
        fr = breedtes or ([0.3] + [0.7 / (n - 1)] * (n - 1) if n > 1 else [1.0])
        ws = [B * f / sum(fr) for f in fr]
        gr = 7.2 if klein else 8

        def kopregel():
            p.set_font('Lato', 'B', gr)
            p.set_fill_color(*NAVY)
            p.set_text_color(*WIT)
            for (t, al), w in zip(koppen, ws):
                p.cell(w, 6.5, (' ' + t) if al != 'R' else t + ' ', fill=True, align='R' if al == 'R' else 'L')
            p.ln(6.5)
        ruimte(20)
        kopregel()
        for i, r in enumerate(rijen):
            if p.get_y() + 6 > p.h - 20:
                p.add_page()
                kopregel()
            kk = kleur_kol(r) if kleur_kol else None
            p.set_fill_color(*(LICHT if i % 2 else WIT))
            p.set_font('Lato', '', gr)
            for j, ((t, al), w, v) in enumerate(zip(koppen, ws, r)):
                p.set_text_color(*(kk[1] if kk and kk[0] == j else LEI))
                if kk and kk[0] == j:
                    p.set_font('Lato', 'B', gr)
                s = str(v if v is not None else '')
                while p.get_string_width(s) > w - 2.5 and len(s) > 3:
                    s = s[:-2]
                p.cell(w, 5.8, (' ' + s) if al != 'R' else s + ' ', fill=True, align='R' if al == 'R' else 'L')
                p.set_font('Lato', '', gr)
            p.ln(5.8)
        p.ln(2)

    def grafiek_kolommen(labels, reeksen, eenheid='', h=48):
        ruimte(h + 20)
        y = p.get_y()
        G.kolommen(p, 27, y + 2, B - 14, h, labels, reeksen, eenheid, waarden=len(labels) <= 8)
        p.set_xy(15, y + h + (16 if len(reeksen) > 1 else 10))

    def grafiek_staven(rijen, eenheid='', kl=BLAUW, label_w=60):
        if not rijen:
            return
        ruimte(len(rijen) * 7 + 6)
        y = G.staven(p, 15, p.get_y(), B, rijen, eenheid, kl, label_w=label_w)
        p.set_xy(15, y + 3)

    def punten(lijst):
        kleur = {'err': ROOD, 'warn': ORANJE, 'info': BLAUW}
        for x in lijst:
            ruimte(14)
            y = p.get_y()
            p.set_fill_color(*kleur[x['level']])
            p.rect(15, y + 0.6, 1.6, 4.8, 'F')
            p.set_xy(19, y)
            p.set_font('Lato', 'B', 9)
            p.set_text_color(*NAVY)
            p.cell(30, 6, x['area'])
            p.set_font('Lato', '', 9)
            p.set_text_color(*LEI)
            p.multi_cell(B - 34, 6, x['text'], new_x='LMARGIN', new_y='NEXT')
            if x.get('items'):
                p.set_font('Lato', '', 8)
                p.set_text_color(*GRIJS)
                p.set_x(49)
                p.multi_cell(B - 34, 4.3, ' · '.join(f"{i['label']} ({i['sub']})" if i.get('sub') else i['label'] for i in x['items'][:10]),
                             new_x='LMARGIN', new_y='NEXT')
            p.ln(1.5)

    f, fp = d['financial'], d['financial'].get('prev') or {}
    mw = [m for m in d['employees'] if not alleen_mw or m['id'] in alleen_mw]
    kl = [k for k in d['customers'] if not alleen_kl or k['id'] in alleen_kl]

    # ------------------------------------------------------------ voorblad
    p.add_page()
    p.set_fill_color(*NAVY)
    p.rect(0, 0, 210, 297, 'F')
    p.set_fill_color(*BLAUW)
    p.rect(0, 205, 210, 92, 'F')
    p.set_fill_color(*CYAAN)
    p.rect(0, 203, 210, 2, 'F')
    try:
        p.image(str(MAP / 'logo-wit.png'), 15, 18, h=16)
    except Exception:  # noqa: BLE001
        pass
    p.set_xy(15, 90)
    p.set_font('LatoBlack', '', 32)
    p.set_text_color(*WIT)
    mc(B, 13, titel)
    p.set_font('Lato', '', 14)
    p.set_text_color(190, 215, 235)
    mc(B, 8, f'Periode {periode}')
    p.set_font('Lato', '', 10.5)
    mc(B, 6, f"Vergeleken met {_datum(d['prevFrom'])} t/m {_datum(d['prevTo'])}")
    p.set_xy(15, 215)
    p.set_font('Lato', 'B', 11)
    p.set_text_color(*WIT)
    mc(B, 6, 'Vertrouwelijk - alleen voor de directie')
    p.set_font('Lato', '', 10)
    mc(B, 6, f"Opgesteld {_nl_datum(nu)}{' door ' + door if door else ''} · gegevens uit Autotask (stand {d['at']}) · bedragen excl. btw")
    if f['staff'] is None:
        p.ln(3)
        mc(B, 5.5, 'Let op: er is nog geen kostprijs per uur ingesteld; marges, resultaat en toegevoegde waarde zijn daarom (deels) leeg.')

    nr = 0
    # ------------------------------------------------------------ samenvatting
    if deel == 'alles':
        nr += 1
        hoofdstuk(str(nr), 'Samenvatting', 'De belangrijkste cijfers van de periode en wat nu aandacht vraagt.')
        tegels([('Omzet', eur(f['revenue']), groei(f['revenue'], fp.get('revenue')), BLAUW),
                ('Brutomarge', eur(f['gross']), f"{pc(f['grossPct'])} van de omzet", GROEN),
                ('Resultaat (indicatief)', eur(f['result']), f"na personeelskosten {eur(f['staff'])}" if f['staff'] else 'kostprijs nog niet ingesteld', GROEN if (f['result'] or 0) >= 0 else ROOD),
                ('Terugkerend (MRR)', eur(f['mrr']), f"{eur(f['arr'])} per jaar · {f['contractCustomers']} klanten", CYAAN),
                ('Uren geregistreerd', uur(f['hours']), f"{uur(f['billableHours'])} facturabel buiten contract", NAVY),
                ('Effectief uurtarief', eur(f['effectiveRate'], 2), 'omzet uren / facturabele uren', NAVY),
                ('Gewonnen kansen', eur(f['won']), f"{f['wonN']} kans(en) · winratio {pc(f['winRate'])}", PAARS),
                ('Pipeline (gewogen)', eur(f['pipelineWeighted']), f"{f['pipelineN']} open kansen · {eur(f['pipeline'])}", PAARS)])
        kop('Aandachtspunten')
        punten(d['points']) if d['points'] else tekst('Geen aandachtspunten.', kl=GROEN, st='B')

    # ------------------------------------------------------------ financieel
    if deel in ('alles', 'financieel'):
        nr += 1
        hoofdstuk(str(nr), 'Financieel', 'Omzet = facturabele uren buiten contracten (tegen tarief) + producten + terugkerende contractomzet (naar rato) + vaste-prijsmijlpalen. '
                  'Brutomarge = omzet min inkoop (producten en diensten). Resultaat = brutomarge min personeelskosten (beschikbare uren x kostprijs).')
        tegels([('Omzet', eur(f['revenue']), groei(f['revenue'], fp.get('revenue')), BLAUW),
                ('Inkoop', eur(f['purchase']), 'producten en contractdiensten', ORANJE),
                ('Brutomarge', eur(f['gross']), f"{pc(f['grossPct'])} van de omzet", GROEN),
                ('Resultaat (indicatief)', eur(f['result']), f"{pc(f['resultPct'])} van de omzet" if f['result'] is not None else 'kostprijs nog niet ingesteld', GROEN if (f['result'] or 0) >= 0 else ROOD),
                ('MRR', eur(f['mrr']), f"ARR {eur(f['arr'])}", CYAAN),
                ('Nog niet geboekt', eur(f['unbilled']), 'facturabele uren zonder Approve & Post', ORANJE if f['unbilled'] else GRIJS),
                ('Geboekt in Autotask', eur(f['posted']), f"waarvan gefactureerd {eur(f['invoiced'])}", NAVY),
                ('Klanten met omzet', G.nl(f['customers']), f"top 5 = {pc(f['top5Share'])} van de omzet", NAVY)])
        kop('Omzet per maand en soort', 70)
        ms = f['months']
        grafiek_kolommen([m['label'] for m in ms], [('Uren', [m['revHours'] for m in ms], BLAUW), ('Producten', [m['revProducts'] for m in ms], ORANJE),
                                                    ('Terugkerend', [m['revRecurring'] for m in ms], CYAAN), ('Vast en blokuren', [m['revFixed'] for m in ms], PAARS)])
        tabel([('Maand', 'L'), ('Uren', 'R'), ('Producten', 'R'), ('Terugkerend', 'R'), ('Vast/blok', 'R'), ('Omzet', 'R'), ('Inkoop', 'R'), ('Personeel', 'R'), ('Resultaat', 'R')],
              [[m['label'], eur(m['revHours']), eur(m['revProducts']), eur(m['revRecurring']), eur(m['revFixed']), eur(m['revenue']), eur(m['purchase']),
                eur(m['staff']) if f['staff'] else '-', eur(m['result'])] for m in ms] +
              [['Totaal', eur(f['revHours']), eur(f['revProducts']), eur(f['revRecurring']), eur(f['revFixed']), eur(f['revenue']), eur(f['purchase']),
                eur(f['staff']), eur(f['result'])]],
              [1.1, 1, 1, 1.1, 1, 1.1, 1, 1, 1], kleur_kol=lambda r: (8, ROOD) if str(r[8]).startswith('-EUR') else None, klein=True)
        kop('Omzet per contractsoort')
        grafiek_staven([(x['label'], x['revenue']) for x in f['byKind']], kl=CYAAN)
        kop('Grootste klanten (omzet)')
        grafiek_staven([(k['name'], k['revenue']) for k in d['customers'][:15]])
        kop('Sales: gewonnen en open kansen')
        tegels([('Gewonnen', eur(f['won']), f"{f['wonN']} kans(en)", GROEN), ('Verloren', eur(f['lost']), f"{f['lostN']} kans(en)", ROOD),
                ('Winratio', pc(f['winRate']), 'gewonnen / beslist', PAARS), ('Pipeline', eur(f['pipeline']), f"gewogen {eur(f['pipelineWeighted'])}", PAARS)])
        if f['wonList']:
            tabel([('Gewonnen kans', 'L'), ('Klant', 'L'), ('Eigenaar', 'L'), ('Datum', 'L'), ('Bedrag', 'R')],
                  [[x['title'], x['company'], x['owner'], x['date'], eur(x['amount'])] for x in f['wonList'][:25]], [2.2, 1.6, 1.2, 0.8, 0.9])
        if f['openList']:
            tabel([('Open kans', 'L'), ('Klant', 'L'), ('Eigenaar', 'L'), ('Kans', 'R'), ('Bedrag', 'R')],
                  [[x['title'], x['company'], x['owner'], pc(x['probability']), eur(x['amount'])] for x in f['openList'][:25]], [2.2, 1.6, 1.2, 0.6, 0.9])

    # ------------------------------------------------------------ medewerkers
    if deel in ('alles', 'medewerkers'):
        nr += 1
        hoofdstuk(str(nr), 'Medewerkers', 'Beschikbaar = werkdagen x contracturen. Klantgebonden = uren voor klanten (facturabel, binnen contract en niet-facturabel) / beschikbare uren. '
                  'Geleverde waarde = facturabele uren + uren binnen contracten tegen tarief. Toegevoegde waarde = geleverde waarde - kosten (beschikbare uren x kostprijs).')
        tw = sum(m['value'] for m in mw)
        tegels([('Medewerkers', G.nl(len(mw)), f"{d['workdays']} werkdagen in de periode", NAVY),
                ('Uren geregistreerd', uur(sum(m['hours'] for m in mw)), f"van {uur(sum(m['available'] for m in mw))} beschikbaar", BLAUW),
                ('Geleverde waarde', eur(tw), 'facturabel + binnen contracten', GROEN),
                ('Toegevoegde waarde', eur(sum(m['added'] or 0 for m in mw)) if any(m['added'] is not None for m in mw) else '-', 'na kosten', GROEN)])
        kop('Geleverde waarde per medewerker', len(mw) * 7)
        grafiek_staven([(m['name'], m['value']) for m in mw], kl=GROEN)
        kop('Uren en productiviteit')
        tabel([('Medewerker', 'L'), ('Niv.', 'L'), ('Beschikb.', 'R'), ('Gewerkt', 'R'), ('Bezetting', 'R'), ('Facturabel', 'R'), ('Contract', 'R'), ('Intern', 'R'), ('Klantgeb.', 'R')],
              [[m['name'], m['level'], uur(m['available']), uur(m['hours']), pc(m['occupancy']), uur(m['billable']), uur(m['contract']), uur(m['internal']), pc(m['productivity'])] for m in mw],
              [2, 0.5, 0.9, 0.9, 0.9, 0.9, 0.9, 0.8, 0.9], klein=True)
        kop('Waarde en resultaat')
        tabel([('Medewerker', 'L'), ('Omzet uren', 'R'), ('Waarde contract', 'R'), ('Geleverd', 'R'), ('Kosten', 'R'), ('Toegevoegd', 'R'), ('Per uur', 'R'), ('Rendement', 'R')],
              [[m['name'], eur(m['revenue']), eur(m['valueContract']), eur(m['value']), eur(m['cost']) if m['cost'] else '-', eur(m['added']), eur(m['valuePerHour'], 2), pc(m['roi'])] for m in mw],
              [2, 1, 1.1, 1, 0.9, 1, 0.9, 0.9], kleur_kol=lambda r: (5, ROOD) if str(r[5]).startswith('-EUR') else (5, GROEN) if str(r[5]).startswith('EUR') else None, klein=True)
        kop('Servicedesk en projecten')
        tabel([('Medewerker', 'L'), ('Opgelost', 'R'), ('Doorloop', 'R'), ('1e reactie', 'R'), ('SLA', 'R'), ('Uur/ticket', 'R'), ('Open', 'R'), ('Te laat', 'R'), ('Taken af', 'R'), ('Klanten', 'R')],
              [[m['name'], G.nl(m['resolved']), duur(m['leadMedian']), duur(m['firstMedian']), pc(m['slaPct']), uur(m['hoursPerTicket']), G.nl(m['openNow']), G.nl(m['overdueNow']),
                G.nl(m['tasksDone']), G.nl(m['customers'])] for m in mw],
              [2, 0.8, 0.8, 0.8, 0.7, 0.8, 0.6, 0.7, 0.7, 0.7], kleur_kol=lambda r: (7, ROOD) if r[7] not in ('0', '-') else None, klein=True)
        kop('Per medewerker')
        for m in mw:
            ruimte(26)
            y = p.get_y()
            p.set_fill_color(*LICHT)
            p.rect(15, y, B, 21, 'F', round_corners=True, corner_radius=1.6)
            p.set_xy(19, y + 2.5)
            p.set_font('LatoBlack', '', 10.5)
            p.set_text_color(*NAVY)
            p.cell(80, 5, f"{m['name']}" + (f"  ({m['level']})" if m['level'] != '-' else ''))
            p.set_font('Lato', '', 8.3)
            p.set_text_color(*LEI)
            p.set_xy(19, y + 8.5)
            p.cell(B - 8, 4.2, f"{uur(m['hours'])} uur gewerkt van {uur(m['available'])} beschikbaar ({pc(m['occupancy'])}) · {pc(m['productivity'])} klantgebonden · "
                              f"geleverde waarde {eur(m['value'])}" + (f" · toegevoegd {eur(m['added'])}" if m['added'] is not None else ''))
            p.set_xy(19, y + 13.5)
            p.set_text_color(*GRIJS)
            top = ', '.join(f"{x['name']} ({uur(x['hours'])} u)" for x in m['topCustomers']) or 'geen klanturen'
            p.cell(B - 8, 4.2, (f"{m['resolved']} tickets opgelost · {m['tasksDone']} taken af · meeste uren bij: {top}" +
                                (f" · {m['wonN']} kans(en) gewonnen ({eur(m['won'])})" if m['wonN'] else ''))[:190])
            p.set_xy(15, y + 24)

    # ------------------------------------------------------------ klanten
    if deel in ('alles', 'klanten'):
        nr += 1
        hoofdstuk(str(nr), 'Klanten', 'Dekking = omzet - inkoop - uren x kostprijs: wat een klant werkelijk bijdraagt. ABC: A-klanten samen 80% van de omzet, B de volgende 15%, C de rest.')
        verlies = [k for k in kl if k['margin'] is not None and k['margin'] < 0]
        tegels([('Klanten', G.nl(len(kl)), f"{sum(1 for k in kl if k['abc'] == 'A')} A-klanten", NAVY),
                ('Omzet', eur(sum(k['revenue'] for k in kl)), groei(sum(k['revenue'] for k in kl), sum(k['prevRevenue'] for k in kl)), BLAUW),
                ('MRR', eur(sum(k['mrr'] for k in kl)), f"{sum(1 for k in kl if k['mrr'])} klanten met contract", CYAAN),
                ('Verlieslatend', G.nl(len(verlies)), 'klanten met negatieve dekking', ROOD if verlies else GROEN)])
        kop('Omzet per klant (top 20)', 140)
        grafiek_staven([(k['name'], k['revenue']) for k in kl[:20]])
        met_dekking = [k for k in kl if k['margin'] is not None]
        if met_dekking:
            kop('Hoogste en laagste dekking')
            s = sorted(met_dekking, key=lambda k: -k['margin'])
            grafiek_staven([(k['name'], k['margin']) for k in s[:8]], kl=GROEN)
            onder = [k for k in s[::-1][:8] if k['margin'] < 0]
            if onder:
                grafiek_staven([(k['name'], -k['margin']) for k in onder], eenheid=' tekort', kl=ROOD)
        kop('Alle klanten')
        tabel([('Klant', 'L'), ('ABC', 'L'), ('Contract', 'L'), ('Omzet', 'R'), ('Groei', 'R'), ('MRR', 'R'), ('Uren', 'R'), ('Omzet/uur', 'R'), ('Dekking', 'R'), ('Tickets', 'R')],
              [[k['name'], k['abc'], k['contract'], eur(k['revenue']), pc(k['growth']), eur(k['mrr']), uur(k['hours']), eur(k['revPerHour']), eur(k['margin']), G.nl(k['created'])] for k in kl],
              [2.2, 0.4, 1.3, 0.9, 0.7, 0.8, 0.6, 0.8, 0.9, 0.6], kleur_kol=lambda r: (8, ROOD) if str(r[8]).startswith('-EUR') else None, klein=True)
        kop('Opbouw omzet en uren per klant')
        tabel([('Klant', 'L'), ('Uren', 'R'), ('Producten', 'R'), ('Terugk.', 'R'), ('Vast', 'R'), ('Inkoop', 'R'), ('Fact. uren', 'R'), ('Contr. uren', 'R'), ('Open', 'R'), ('Doorloop', 'R')],
              [[k['name'], eur(k['revHours']), eur(k['revProducts']), eur(k['revRecurring']), eur(k['revFixed']), eur(k['purchase']), uur(k['hoursBillable']), uur(k['hoursContract']),
                G.nl(k['open']), duur(k['leadMedian'])] for k in kl],
              [2.2, 0.8, 0.8, 0.8, 0.7, 0.8, 0.7, 0.7, 0.5, 0.7], klein=True)

    # ------------------------------------------------------------ operationeel (uit het bestaande overzicht)
    if deel == 'alles' and overzicht:
        nr += 1
        hoofdstuk(str(nr), 'Operationeel', 'Servicedesk, back-up, e-mailbeveiliging en Microsoft 365 (stand van nu).')
        at = (overzicht.get('autotask') or {}).get('data')
        bk, em, m3 = overzicht.get('backup') or {}, overzicht.get('email') or {}, overzicht.get('m365') or {}
        t = []
        if at:
            k = at['kpi']
            t += [('Tickets afgerond', G.nl(k['completed']), f"{G.nl(k['created'])} binnengekomen", BLAUW), ('Open tickets', G.nl(k['open']), f"{G.nl(k['openOld'])} ouder dan 30 dagen", ORANJE)]
        if bk.get('kpi'):
            t.append(('Back-ups geslaagd', pc(bk['kpi']['pct']), f"{bk['kpi']['custErr']} klant(en) met fouten", GROEN if (bk['kpi']['pct'] or 0) >= 95 else ORANJE))
        if em.get('kpi'):
            t.append(('DMARC-naleving', pc(em['kpi']['pct']), f"{em['kpi']['protected']}/{em['kpi']['domains']} domeinen beschermd", CYAAN))
        g = m3.get('gdap') or {}
        if g:
            t.append(('GDAP-toegang', f"{g.get('access', 0)}/{g.get('customers', 0)}", f"{len(g.get('expiring') or [])} verloopt binnen 30 dagen", NAVY))
        if t:
            tegels(t)
        if overzicht.get('points'):
            kop('Operationele aandachtspunten')
            punten(overzicht['points'])
    return bytes(p.output())
