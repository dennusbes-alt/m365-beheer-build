"""PDF's van Klanttevredenheid: gespreksverslag, verbeterplan (met nulmeting) en verbeterrapport (voor en na). Zelfde stijl en
bouwstenen als de klantrapportage (h_klantrapportage_pdf.maak_pdf met 'eigen' hoofdstukken)."""
from __future__ import annotations

from datetime import date, datetime

from . import h_grafiek_pdf as G
from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, NAVY, ORANJE, ROOD

nl = G.nl
STATUS = {'open': 'Nog te doen', 'bezig': 'Mee bezig', 'klaar': 'Klaar'}
STATUS_KL = {'open': ORANJE, 'bezig': BLAUW, 'klaar': GROEN}


def _dag(s: str) -> str:
    return f'{s[8:10]}-{s[5:7]}-{s[:4]}' if len(s or '') >= 10 else '-'


def _maak(naam: str, titel: str, label: str, voorwoord: str, hoofdstukken: list, door: str) -> bytes:
    from .h_klantrapportage_pdf import maak_pdf
    per = {'label': label, 'short': label, 'range': label}
    return maak_pdf({'company': {'name': naam}, 'period': per, 'prev': per, 'title': titel, 'order': [], 'labels': {}, 'parts': {}, 'eigen': hoofdstukken, 'voorwoord': voorwoord}, door)


def _w(v, eenheid: str) -> str:
    return '-' if v is None else f'{nl(v, 1 if v % 1 else 0)}{eenheid}'


def gesprek(naam: str, g: dict, vorig: dict | None, door: str) -> bytes:
    from .h_tevredenheid import OPEN, SOORT_GESPREK, VORM, VRAGEN

    def cijfers(h) -> None:
        t = []
        if g.get('grade'):
            d = g['grade'] - vorig['grade'] if vorig else 0
            t.append(('Rapportcijfer', nl(g['grade'], 1 if g['grade'] % 1 else 0), (f"{'+' if d > 0 else '-'}{nl(abs(d), 1 if d % 1 else 0)} t.o.v. {_dag(vorig['date'])}" if vorig and d else 'gelijk aan vorige keer' if vorig else 'van 1 tot 10'),
                      GROEN if d > 0 else ORANJE if d < 0 else GRIJS, GROEN if g['grade'] >= 8 else BLAUW if g['grade'] >= 6 else ROOD))
        if g.get('nps') is not None:
            t.append(('Zou u ons aanbevelen?', nl(g['nps']), 'van 0 tot 10', GRIJS, GROEN if g['nps'] >= 9 else BLAUW if g['nps'] >= 7 else ORANJE))
        if t:
            h.tegels(t, 2)
        rij = [(l, g['answers'][k]) for k, l, _ in VRAGEN if g['answers'].get(k)]
        if rij:
            h.kop('Cijfer per onderwerp (1 tot 5)', len(rij) * 7.2)
            h.p.set_y(G.staven(h.p, 20, h.p.get_y(), h.B, rij, kl=[GROEN if w >= 4 else CYAAN if w == 3 else ORANJE for _, w in rij], label_w=58, mx=5) + 2)
            laag = [l for l, w in rij if w <= 2]
            if laag:
                h.kader('Deze onderwerpen pakken wij als eerste op: ' + ', '.join(laag).lower() + '.', 'Hier gaan wij aan werken', ORANJE, (253, 243, 231))
        if not t and not rij:
            h.niets('Er zijn in dit gesprek geen cijfers gevraagd.')

    def besproken(h) -> None:
        leeg = True
        for k, l in OPEN:
            if g.get(k):
                leeg = False
                h.kop(l)
                regels = [x.strip(' -•\t') for x in g[k].splitlines() if x.strip(' -•\t')]
                h.vinkjes(regels, GROEN if k in ('good', 'agreements') else BLAUW) if len(regels) > 1 else h.tekst(regels[0])
        if leeg:
            h.niets('Er zijn geen aantekeningen gemaakt.')
    info = f"{SOORT_GESPREK[g['soort']]} op {_dag(g['date'])}, {VORM[g['form']][0].lower() + VORM[g['form']][1:]}" + (f", met {g['with']}" if g.get('with') else '') + f". Namens Justdata: {g.get('who') or door}."
    return _maak(naam, 'Gespreksverslag', _dag(g['date']), f'{info} Hierin staat wat wij hebben besproken en wat wij hebben afgesproken. Klopt er iets niet? Laat het ons weten.',
                 [('Hoe tevreden bent u?', 'Uw antwoorden in het gesprek.', cijfers), ('Wat is er besproken?', '', besproken)], door)


def _vergelijk(pl: dict) -> list[dict]:
    from .h_tevredenheid import METING
    uit = []
    a, z = (pl.get('nul') or {}).get('kpi') or {}, (pl.get('na') or {}).get('kpi') or {}
    for k, l, u, hoog in METING:
        if k in a or k in z:
            x, y = a.get(k), z.get(k)
            beter = None if hoog is None or x is None or y is None or x == y else (y > x) == hoog
            uit.append({'key': k, 'label': l, 'unit': u, 'nul': x, 'na': y, 'better': beter, 'same': x is not None and x == y})
    return uit


def plan(naam: str, pl: dict, door: str, na: bool) -> bytes:
    pt = pl['points']
    klaar = sum(1 for x in pt if x['status'] == 'klaar')
    rij = _vergelijk(pl)

    def punten(h) -> None:
        h.tegels([('Verbeterpunten', nl(len(pt)), '', GRIJS, BLAUW), ('Klaar', nl(klaar), '', GRIJS, GROEN), ('Mee bezig', nl(sum(1 for x in pt if x['status'] == 'bezig')), '', GRIJS, CYAAN),
                  ('Nog te doen', nl(sum(1 for x in pt if x['status'] == 'open')), '', GRIJS, ORANJE if klaar < len(pt) else GRIJS)])
        if pl.get('reason'):
            h.kop('Waarom dit plan?')
            h.tekst(pl['reason'])
        h.kop('De punten')
        for i, x in enumerate(pt, 1):
            h.ruimte(26)
            h.p.set_font('LatoBlack', '', 11)
            h.p.set_text_color(*NAVY)
            h.p.multi_cell(h.B, 6, f"{i}. {x['text']}", align='L', new_x='LMARGIN', new_y='NEXT')
            if x['goal']:
                h.tekst(f"Doel: {x['goal']}", 9.5)
            h.tekst('  ·  '.join(y for y in (f"Wie: {x['owner']}" if x['owner'] else '', f"Klaar op: {_dag(x['due'])}" if x['due'] else '') if y) or 'Nog geen naam of datum afgesproken', 9, GRIJS)
            h.tekst(STATUS[x['status']], 9, STATUS_KL[x['status']], 'B')
            if x['result']:
                h.tekst(f"Resultaat: {x['result']}", 9.5)
            h.p.ln(3)

    def nul(h) -> None:
        m = pl.get('nul')
        if not m:
            h.niets('De nulmeting is nog niet gedaan.')
            return
        h.tabel([('Wat meten wij?', 0.7, 'L'), ('Nu', 0.3, 'R')], [[r['label'], _w(r['nul'], r['unit'])] for r in rij if r['nul'] is not None])
        h.kader(f"Dit is de stand over {m['period']}. Op {_dag(pl['measure'])} meten wij opnieuw, op precies dezelfde manier. Dan ziet u zwart op wit of het beter gaat.", 'Waarom meten wij dit?')

    def verschil(h) -> None:
        beter, slechter = [r for r in rij if r['better']], [r for r in rij if r['better'] is False]
        h.tegels([('Verbeterd', nl(len(beter)), 'onderdelen', GRIJS, GROEN), ('Gelijk gebleven', nl(sum(1 for r in rij if r['same'])), 'onderdelen', GRIJS, BLAUW),
                  ('Nog niet beter', nl(len(slechter)), 'onderdelen', GRIJS, ORANJE if slechter else GRIJS), ('Punten afgerond', f'{klaar}/{len(pt)}', '', GRIJS, NAVY)])
        h.kop('Voor en na')
        h.tabel([('Wat hebben wij gemeten?', 0.46, 'L'), ('Voor', 0.16, 'R'), ('Na', 0.16, 'R'), ('Verschil', 0.22, 'L')],
                [[r['label'], _w(r['nul'], r['unit']), _w(r['na'], r['unit']), 'Beter' if r['better'] else 'Nog niet beter' if r['better'] is False else 'Gelijk' if r['same'] else '-'] for r in rij],
                [[None, None, None, GROEN if r['better'] else ORANJE if r['better'] is False else None] for r in rij])
        h.tekst(f"Voor: {pl['nul']['period']}. Na: {pl['na']['period']}.", 8.5, GRIJS)
        h.p.ln(2)
        proc = [r for r in rij if r['unit'] == '%' and r['nul'] is not None and r['na'] is not None]
        if proc:
            kort = {'within1': 'Binnen een dag', 'backup': 'Back-ups', 'av': 'Bescherming', 'patch': 'Bijgewerkt', 'dmarc': 'E-mail', 'click': 'Nep-phishing'}
            h.kop('In procenten', 62)
            y = h.p.get_y()
            G.kolommen(h.p, 33, y + 4, h.B - 13, 46, [kort.get(r['key'], r['label']) for r in proc], [('Voor', [r['nul'] for r in proc], GRIJS), ('Na', [r['na'] for r in proc], GROEN)])
            h.p.set_y(y + 62)
        if beter:
            h.kop('Wat gaat er beter?')
            h.vinkjes([f"{r['label']}: van {_w(r['nul'], r['unit'])} naar {_w(r['na'], r['unit'])}." for r in beter])
        if slechter:
            h.kader(', '.join(r['label'] for r in slechter) + '. Hier maken wij nieuwe afspraken over.', 'Hier blijven wij aan werken', ORANJE, (253, 243, 231))
    if na:
        return _maak(naam, f"Verbeterrapport: {pl['name']}", datetime.now().strftime('%d-%m-%Y'), 'Wij hebben samen een verbeterplan gemaakt. In dit rapport leest u wat daarvan is gekomen, met de cijfers van voor en na.',
                     [('Wat is het resultaat?', 'De cijfers van voor het plan naast die van nu.', verschil), ('Wat hebben wij gedaan?', '', punten)], door)
    return _maak(naam, f"Verbeterplan: {pl['name']}", date.today().strftime('%d-%m-%Y'), 'In dit plan staat wat wij voor u gaan verbeteren, wie dat doet en wanneer het klaar is. Met de nulmeting leggen wij vast hoe het er nu voor staat.',
                 [('Wat gaan wij verbeteren?', '', punten), ('Nulmeting', 'De cijfers bij de start van het plan.', nul)], door)
