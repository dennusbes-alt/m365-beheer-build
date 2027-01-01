"""Tenanthardening: de vijf documenten als PDF (fpdf2, Lato, logo; zelfde huisstijl als het baseline- en inrichtingsrapport).

- nulmeting(): stand vóór het project, per onderwerp met alle punten, plus overzichten (Teams, postvakken, kwetsbaarheden, patchstatus).
- ontwerp('fo'): functioneel ontwerp: per onderwerp waarom, wat het oplevert, wat medewerkers merken, de gemaakte keuzes en de aanpak.
- ontwerp('to'): technisch ontwerp: per onderwerp de objecten en waarden die worden ingesteld, licenties, handmatige stappen met portalpad.
- oplevering(): opleverdocument: wat is ingericht (eindmeting), keuzes, handmatige stappen met wie/wanneer, restpunten, beheer en aftekenen.
- eindrapport(): vergelijking nulmeting -> eindmeting: score, verbeterd, achteruit, nog open, kerncijfers voor/na.
Opgeslagen in Downloads (`opslaan`).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from . import h_hardeningregels as HR

TITEL = {'nul': 'Nulmeting', 'fo': 'Functioneel ontwerp', 'to': 'Technisch ontwerp', 'opl': 'Opleverdocument', 'eind': 'Eindrapport'}
BESTAND = {'nul': 'Nulmeting', 'fo': 'Functioneel-ontwerp', 'to': 'Technisch-ontwerp', 'opl': 'Opleverdocument', 'eind': 'Eindrapport'}
ONDERWERP = 'Tenanthardening Microsoft 365'
STAND = {'ok': 'In orde', 'rapport': 'Alleen rapporteren', 'afwijking': 'Nog inrichten', 'onbekend': 'Niet te meten', 'lic': 'Niet in licentie'}
RANG = {'afwijking': 0, 'rapport': 1, 'onbekend': 2, 'lic': 3, 'ok': 4}


def _pct(score) -> str:
    return '-' if score is None else f'{score}%'


def _datum(iso: str | None) -> str:
    from .h_rapport import _nl_datum
    try:
        return _nl_datum(datetime.fromisoformat(str(iso)).astimezone())
    except (TypeError, ValueError):
        return '-'


class Doc:
    """Opmaakhulp rond fpdf2: voorblad, koppen, tekst, tegels, statusregels, tabellen en een aftekenblok."""

    def __init__(self, titel: str, klant: str):
        from fpdf import FPDF

        from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum
        self.K = {'blauw': BLAUW, 'grijs': GRIJS, 'groen': GROEN, 'lei': LEI, 'navy': NAVY, 'oranje': ORANJE, 'rood': ROOD}
        self.kleur = {'ok': GROEN, 'rapport': ORANJE, 'afwijking': ROOD, 'onbekend': GRIJS, 'lic': GRIJS}
        self.map, self.titel, self.klant = MAP, titel, klant
        self.dag = _nl_datum(datetime.now())
        dag, t = self.dag, titel

        class P(FPDF):
            def footer(self):
                if self.page_no() == 1:
                    return
                self.set_y(-14)
                self.set_font('Lato', '', 8)
                self.set_text_color(*GRIJS)
                self.cell(0, 6, f'{t} tenanthardening  |  {klant}  |  {dag}  |  Pagina {self.page_no()} van {{nb}}', align='R')

        p = P(format='A4')
        p.set_auto_page_break(True, margin=20)
        p.set_margins(18, 18, 18)
        for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
            p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
        p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
        p.alias_nb_pages()
        self.p, self.W, self.h = p, p.epw, 0

    # ------------------------------------------------------------------ bouwstenen
    def mc(self, *a, **k):
        return self.p.multi_cell(*a, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', **k})

    def voorblad(self, gegevens: list[tuple[str, str]]):
        p, K = self.p, self.K
        p.add_page()
        p.set_fill_color(*K['blauw'])
        p.rect(0, 0, 210, 92, 'F')
        p.image(str(self.map / 'logo-wit.png'), x=21, y=22, h=16)
        p.set_xy(18, 52)
        p.set_font('LatoBlack', '', 26)
        p.set_text_color(255, 255, 255)
        self.mc(self.W, 11, f'{self.titel}\n{ONDERWERP}')
        p.set_xy(18, 104)
        p.set_font('Lato', '', 11)
        p.set_text_color(*K['grijs'])
        p.cell(0, 6, 'Opgesteld voor')
        p.set_xy(18, 111)
        p.set_font('LatoBlack', '', 20)
        p.set_text_color(*K['navy'])
        self.mc(self.W, 9, self.klant)
        p.ln(6)
        for k, v in [('Datum', self.dag), *gegevens]:
            p.set_font('Lato', '', 10)
            p.set_text_color(*K['grijs'])
            p.cell(46, 7, k)
            p.set_font('Lato', 'B', 10)
            p.set_text_color(*K['lei'])
            self.mc(self.W - 46, 7, v)

    def hoofdstuk(self, t: str, nieuw: bool = False):
        self.h += 1
        if nieuw:
            self.p.add_page()
        self.kop(f'{self.h}. {t}', 16 if nieuw else 15)

    def kop(self, t, g=16, kl=None, voor=4, ruimte=30):
        p = self.p
        if p.get_y() > 277 - ruimte:
            p.add_page()
        p.ln(voor)
        p.set_font('LatoBlack', '', g)
        p.set_text_color(*(kl or self.K['navy']))
        self.mc(self.W, g * 0.5, t)
        p.ln(2)

    def tekst(self, t, g=10, kl=None, st='', h=5.2):
        self.p.set_font('Lato', st, g)
        self.p.set_text_color(*(kl or self.K['lei']))
        self.mc(self.W, h, '' if t is None else str(t))

    def label(self, lab: str, t: str):
        """'Label: tekst' met een vet label."""
        p = self.p
        if p.get_y() > 265:
            p.add_page()
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*self.K['navy'])
        self.mc(self.W, 4.8, lab)
        p.set_font('Lato', '', 9)
        p.set_text_color(*self.K['lei'])
        self.mc(self.W, 4.6, t)
        p.ln(1.2)

    def tegels(self, rij):
        p, K = self.p, self.K
        w = (self.W - 4 * (len(rij) - 1)) / len(rij)
        if p.get_y() > 245:
            p.add_page()
        y = p.get_y()
        for i, (lab, waarde, kl, sub) in enumerate(rij):
            x = p.l_margin + i * (w + 4)
            p.set_fill_color(244, 247, 250)
            p.rect(x, y, w, 25, 'F')
            p.set_fill_color(*kl)
            p.rect(x, y, 1.6, 25, 'F')
            p.set_xy(x + 5, y + 3)
            p.set_font('LatoBlack', '', 16)
            p.set_text_color(*kl)
            p.cell(w - 6, 8, str(waarde))
            p.set_xy(x + 5, y + 12)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*K['lei'])
            p.cell(w - 6, 5, lab[:42])
            if sub:
                p.set_xy(x + 5, y + 17.5)
                p.set_font('Lato', '', 7.5)
                p.set_text_color(*K['grijs'])
                p.cell(w - 6, 5, sub[:48])
        p.set_y(y + 29)

    def regel(self, status: str, titel: str, uitleg: str = '', rechts: str = '', kl=None):
        p, K = self.p, self.K
        if p.get_y() > 262:
            p.add_page()
        kl = kl or self.kleur.get(status, K['grijs'])
        y = p.get_y()
        p.set_fill_color(*kl)
        p.rect(p.l_margin, y + 1, 1.4, 4.2, 'F')
        p.set_xy(p.l_margin + 3.5, y)
        p.set_font('Lato', 'B', 9.5)
        p.set_text_color(*K['lei'])
        p.cell(self.W - 48, 6, titel[:92])
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*kl)
        p.cell(44.5, 6, (rechts or STAND.get(status, status))[:30], align='R')
        p.ln(6)
        if uitleg:
            p.set_x(p.l_margin + 3.5)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*K['grijs'])
            p.multi_cell(self.W - 3.5, 4.4, uitleg, new_x='LMARGIN', new_y='NEXT')
        p.ln(1.5)

    def tabel(self, kolommen: list[str], rijen: list[list], breedtes: list[float], wrap: bool = False):
        """Tabel; met wrap mag de laatste kolom over meerdere regels lopen (technisch ontwerp)."""
        p, K = self.p, self.K
        if p.get_y() > 250:
            p.add_page()
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*K['grijs'])
        for k, b in zip(kolommen, breedtes):
            p.cell(b, 6, k)
        p.ln(6)
        p.set_draw_color(220, 226, 232)
        for r in rijen:
            if p.get_y() > 266:
                p.add_page()
            p.line(p.l_margin, p.get_y(), p.l_margin + sum(breedtes), p.get_y())
            y0 = p.get_y()
            if wrap:
                hoog = []
                for i, (v, b) in enumerate(zip(r, breedtes)):
                    p.set_xy(p.l_margin + sum(breedtes[:i]), y0)
                    p.set_font('Lato', 'B' if i == 0 else '', 8.8)
                    p.set_text_color(*K['lei'])
                    p.multi_cell(b - 2, 5, str(v)[:600], new_x='LMARGIN', new_y='NEXT')
                    hoog.append(p.get_y())
                    if p.page != len(p.pages) or p.get_y() < y0:   # over de paginagrens: verder op de nieuwe pagina
                        y0 = p.t_margin
                p.set_y(max(max(hoog), y0 + 6) + 0.8)
            else:
                for i, (v, b) in enumerate(zip(r, breedtes)):
                    p.set_font('Lato', 'B' if i == 0 else '', 9)
                    p.set_text_color(*K['lei'])
                    p.cell(b, 6.5, str(v)[:int(b / 1.75)])
                p.ln(6.5)
        p.ln(2)

    def scorekleur(self, s):
        if s is None:   # niets te meten
            return self.K['grijs']
        return self.K['groen'] if s >= 85 else self.K['oranje'] if s >= 60 else self.K['rood']

    def aftekenen(self, regels: list[str]):
        p, K = self.p, self.K
        if p.get_y() > 200:
            p.add_page()
        p.ln(4)
        w = (self.W - 10) / 2
        y = p.get_y()
        for i, wie in enumerate(('Namens de klant', 'Namens Justdata')):
            x = p.l_margin + i * (w + 10)
            p.set_xy(x, y)
            p.set_font('Lato', 'B', 10)
            p.set_text_color(*K['navy'])
            p.cell(w, 6, wie)
            for j, lab in enumerate(regels):
                yy = y + 14 + j * 13
                p.set_xy(x, yy)
                p.set_font('Lato', '', 8.5)
                p.set_text_color(*K['grijs'])
                p.cell(w, 5, lab)
                p.set_draw_color(180, 190, 200)
                p.line(x, yy + 10, x + w, yy + 10)
        p.set_y(y + 18 + len(regels) * 13)

    def uit(self) -> bytes:
        return bytes(self.p.output())


# ------------------------------------------------------------------ gedeelde hoofdstukken
def _uniek(paren):
    """(onderwerp, regel)-paren zonder dubbele regels (een instelling kan bij meer onderwerpen horen)."""
    gezien, uit = set(), []
    for t, x in paren:
        if x['k'] not in gezien:
            gezien.add(x['k'])
            uit.append((t, x))
    return uit


def _onderwerpen(topics: list[str]) -> list[dict]:
    return [HR.PER_ONDERWERP[t] for t in topics if t in HR.PER_ONDERWERP]


def _keuzes_tabel(d: Doc, o: dict, v: dict):
    rijen = [[x['t'], HR.waarde_tekst(x, v.get(x['k']))] for x in o['vars'] if not x.get('als') or v.get(x['als'])]
    if rijen:
        d.tabel(['Keuze', 'Afgesproken'], rijen, [d.W - 70, 70])


def _overzichten(d: Doc, rv: dict):
    """Overzichten uit de meting: postvakken, Teams, kwetsbaarheden, patchstatus."""
    K = d.K
    if not any(k in rv for k in ('mbx', 'teams', 'vuln', 'patch')):
        return
    d.hoofdstuk('Overzichten van de omgeving')
    m = rv.get('mbx')
    if m:
        d.kop('Postvakken', 12, voor=2)
        d.tabel(['Postvakken', 'Aantal'], [['Gebruikerspostvakken', m['user']], ['Gedeelde postvakken', m['shared']],
                                         ['Met online archief', f"{m['archive']} van {m['total']}"],
                                         [f"Op het beleid '{HR.MRM_BELEID}'", f"{m['policy']} van {m['total']}"]], [d.W - 50, 50])
    t = rv.get('teams')
    if t:
        d.kop('Teams', 12, voor=2)
        d.tegels([('Teams', t['total'], K['navy'], ''), ('Zonder eigenaar', t['noOwner'], K['rood'] if t['noOwner'] else K['groen'], ''),
                  ('Met één eigenaar', t['oneOwner'], K['oranje'] if t['oneOwner'] else K['groen'], ''),
                  ('Openbaar', t['public'], K['oranje'] if t['public'] else K['groen'], '')])
        lijst = [x for x in t.get('list') or [] if x['o'] < 2 or str(x['v']).lower() == 'public' or x['g']]
        if lijst:
            d.tekst('Teams die aandacht vragen (te weinig eigenaren, openbaar of met gasten):', 9, K['grijs'])
            d.tabel(['Team', 'Eigenaren', 'Gasten', 'Zichtbaarheid'],
                    [[x['n'], x['o'], x['g'], 'Openbaar' if str(x['v']).lower() == 'public' else 'Privé'] for x in lijst[:60]], [d.W - 75, 22, 22, 31])
    v = rv.get('vuln')
    if v and v.get('available'):
        d.kop('Kwetsbaarheden (Microsoft Defender)', 12, voor=2)
        c = v['count']
        d.tegels([('Blootstellingsscore', v.get('score') if v.get('score') is not None else '-', K['navy'], 'lager is beter'),
                  ('Kritiek', c['Critical'], K['rood'] if c['Critical'] else K['groen'], ''), ('Hoog', c['High'], K['oranje'] if c['High'] else K['groen'], ''),
                  ('Gemiddeld / laag', c['Medium'] + c['Low'], K['grijs'], '')])
        if v.get('top'):
            d.tabel(['Kwetsbaarheid', 'Ernst', 'Apparaten', 'Exploit'], [[x['name'], {'Critical': 'Kritiek', 'High': 'Hoog', 'Medium': 'Gemiddeld'}.get(x['sev'], x['sev']),
                                                                       x['n'], 'Ja' if x['exploit'] else ''] for x in v['top'][:25]], [d.W - 70, 25, 25, 20])
        if v.get('recommendations'):
            d.tekst('Belangrijkste aanbevelingen van Defender:', 9, K['grijs'], 'B')
            d.tabel(['Aanbeveling', 'Apparaten'], [[x['t'], x['n']] for x in v['recommendations'][:12]], [d.W - 25, 25])
    elif v:
        d.kop('Kwetsbaarheden (Microsoft Defender)', 12, voor=2)
        d.tekst(v.get('reason') or 'Niet beschikbaar.', 9, K['grijs'])
    pa = rv.get('patch')
    if pa and pa.get('available'):
        d.kop('Patchstatus (Datto RMM)', 12, voor=2)
        n = pa['count']
        d.tegels([('Apparaten', pa['total'], K['navy'], ''), ('Volledig bijgewerkt', n['ok'], K['groen'], ''),
                  ('Lopen achter', n['achter'], K['oranje'] if n['achter'] else K['groen'], ''), ('Zonder patchbeleid', n['geen'], K['rood'] if n['geen'] else K['groen'], '')])
        if pa.get('behind'):
            d.tabel(['Apparaat', 'Status', 'Gebruiker', 'Laatst gezien'], [[x['name'], x['status'], x['user'] or '', x['last'] or ''] for x in pa['behind'][:40]],
                    [50, 40, d.W - 125, 35])
    elif pa:
        d.kop('Patchstatus (Datto RMM)', 12, voor=2)
        d.tekst(pa.get('reason') or 'Niet beschikbaar.', 9, K['grijs'])


def _alle_onderwerpen(d: Doc, m: dict, uitleg: bool = True):
    for t in m['topics']:
        o = HR.PER_ONDERWERP.get(t['k'], {})
        ok = sum(x['s'] == 'ok' for x in t['r'])
        tel = sum(x['s'] not in ('onbekend', 'lic') for x in t['r'])
        p = d.p
        if p.get_y() > 236:
            p.add_page()
        p.ln(3)
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*d.K['navy'])
        p.cell(d.W - 40, 7, (f"{t['t']}  ({ok} van {tel} in orde)" if tel else t['t'])[:72])
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*d.kleur.get(t['s'], d.K['grijs']))
        p.cell(40, 7, STAND.get(t['s'], t['s']), align='R')
        p.ln(8)
        if uitleg and o.get('short'):
            d.tekst(o['short'], 9, d.K['grijs'], h=4.6)
            p.ln(1)
        for x in sorted(t['r'], key=lambda y: RANG.get(y['s'], 9)):
            d.regel(x['s'], x['t'], x['x'])
        for h in t.get('hand') or []:
            d.regel('ok' if h.get('done') else 'rapport', f"Handmatig: {h['t']}",
                    (f"Afgevinkt door {h.get('by') or '-'} op {_datum(h.get('at'))}" + (f": {h['note']}" if h.get('note') else '')) if h.get('done') else
                    f"{h['what']} ({h['where']})", 'Afgevinkt' if h.get('done') else 'Nog doen')


# ------------------------------------------------------------------ 1. nulmeting
def nulmeting(klant: str, m: dict, v: dict, topics: list[str], door: str) -> bytes:
    d = Doc('Nulmeting', klant)
    K = d.K
    d.voorblad([('Onderwerpen', str(len(m['topics']))), ('Licentie', m.get('product') or '-'),
                ('Opgesteld door', f'Justdata{" (" + door + ")" if door else ""}')])
    d.hoofdstuk('Samenvatting', True)
    d.tekst('Deze nulmeting legt vast hoe de Microsoft 365-omgeving er nu voor staat op de onderwerpen die met u zijn afgesproken voor de '
            'tenanthardening. Op basis hiervan maakt Justdata het functioneel en technisch ontwerp. Na het inrichten laat het eindrapport zien '
            'wat er is verbeterd.')
    d.p.ln(3)
    alle = [x for _t, x in _uniek([(t, x) for t in m['topics'] for x in t['r']])]
    open_ = [x for x in alle if x['s'] in ('afwijking', 'rapport')]
    d.tegels([('Score', _pct(m['score']), d.scorekleur(m['score']), 'gewogen, zonder niet-meetbare punten'),
              ('Onderwerpen in orde', f"{sum(t['s'] == 'ok' for t in m['topics'])} van {len(m['topics'])}", K['navy'], ''),
              ('Punten nog in te richten', len(open_), K['groen'] if not open_ else K['oranje'], '')])
    d.tabel(['Kerncijfer', 'Waarde'], [[k, val] for k, val in m['kpi']], [d.W - 60, 60])
    d.kop('Stand per onderwerp', 12, voor=2)
    d.tabel(['Onderwerp', 'Score', 'Stand'], [[t['t'], '-' if t['s'] in ('onbekend', 'lic') else _pct(t['score']), STAND.get(t['s'], t['s'])] for t in m['topics']],
            [d.W - 70, 25, 45])
    d.hoofdstuk('Wat nog ingericht moet worden', True)
    if not open_:
        d.tekst('Alle punten die gemeten kunnen worden, staan al goed.')
    for t, x in sorted(_uniek([(t, x) for t in m['topics'] for x in t['r'] if x['s'] in ('afwijking', 'rapport')]), key=lambda y: RANG.get(y[1]['s'], 9)):
        d.regel(x['s'], f"{t['t']}: {x['t']}", x['x'])
    nm = _uniek([(t, x) for t in m['topics'] for x in t['r'] if x['s'] in ('onbekend', 'lic')])
    if nm:
        d.kop('Niet te meten of niet in de licentie', 12, voor=2)
        for t, x in nm:
            d.regel(x['s'], f"{t['t']}: {x['t']}", x['x'])
    d.hoofdstuk('Alle onderwerpen', True)
    _alle_onderwerpen(d, m)
    _overzichten(d, m.get('review') or {})
    return d.uit()


# ------------------------------------------------------------------ 2. functioneel / technisch ontwerp
def ontwerp(soort: str, klant: str, topics: list[str], v: dict, nul: dict | None, door: str) -> bytes:
    fo = soort == 'fo'
    d = Doc(TITEL[soort], klant)
    K = d.K
    ow = _onderwerpen(topics)
    d.voorblad([('Onderwerpen', str(len(ow))), ('Nulmeting', _datum((nul or {}).get('at')) if nul else 'nog niet gedaan'),
                ('Versie', '1.0 (concept, ter goedkeuring)'), ('Opgesteld door', f'Justdata{" (" + door + ")" if door else ""}')])
    nul_t = {t['k']: t for t in (nul or {}).get('topics') or []}
    d.hoofdstuk('Inleiding', True)
    if fo:
        d.tekst('Dit functioneel ontwerp beschrijft welke beveiligingsmaatregelen Justdata in uw Microsoft 365-omgeving inricht, waarom, wat het '
                'oplevert en wat uw medewerkers ervan merken. Per onderwerp staan de keuzes die met u zijn afgesproken. Na uw akkoord werkt het '
                'technisch ontwerp dit uit tot op de instelling, en richt Justdata het in.')
    else:
        d.tekst('Dit technisch ontwerp werkt het functioneel ontwerp uit tot op de instelling: per onderwerp de objecten die worden aangemaakt of '
                'gewijzigd, met naam en waarden, de benodigde licenties en de stappen die handmatig in een beheercentrum gebeuren. Objecten die de '
                f"app aanmaakt, beginnen met '{HR.VOOR}'.")
    d.p.ln(2)
    if nul:
        d.tekst(f"Uitgangspunt is de nulmeting van {_datum(nul.get('at'))} (score {_pct(nul.get('score'))}).", 9.5, K['grijs'])
    d.kop('Uitgangspunten', 12, voor=3)
    for t in ['Voorwaardelijke toegang wordt eerst neergezet als "alleen rapporteren" en pas na controle van de aanmeldingen aangezet.',
              'Er is altijd een noodaccount dat buiten voorwaardelijke toegang valt, zodat niemand buitengesloten raakt.',
              'Bestaande instellingen van de klant worden niet verwijderd; de app voegt eigen beleid toe of past het aan waar dat nodig is.',
              'Wat de app niet via een API kan instellen, staat als handmatige stap met het pad in het beheercentrum en wordt afgevinkt.',
              'Na het inrichten volgt een eindmeting, een opleverdocument en een eindrapport met de vergelijking ten opzichte van de nulmeting.']:
        d.regel('ok', t, kl=K['navy'], rechts=' ')
    d.kop('Overzicht', 12, voor=3)
    d.tabel(['Onderwerp', 'Groep', 'Nulmeting'], [[o['title'], o['group'], STAND.get((nul_t.get(o['key']) or {}).get('s'), '-') if nul else '-'] for o in ow],
            [d.W - 90, 55, 35])
    planning = []
    for g in HR.GROEPEN:
        delen = [o for o in ow if o['group'] == g]
        if delen:
            planning.append([g, ', '.join(o['title'] for o in delen)])
    d.hoofdstuk('Aanpak en volgorde', False)
    d.tekst('Justdata richt de onderwerpen in de volgende volgorde in. Onderwerpen met impact voor medewerkers (voorwaardelijke toegang, '
            'installatierechten, sms uit) worden vooraf aangekondigd.', 9.5)
    d.tabel(['Stap', 'Onderwerpen'], [[f'{i + 1}. {g}', t] for i, (g, t) in enumerate(planning)], [60, d.W - 60], wrap=True)
    for o in ow:
        d.hoofdstuk(o['title'], True)
        regels = HR.regels_van(o, v)
        if fo:
            d.label('Doel en werking', o['func'])
            d.label('Wat merken medewerkers', o['notice'])
            if o.get('deps'):
                d.label('Let op', o['deps'])
            if o['vars']:
                d.kop('Gemaakte keuzes', 11, voor=1)
                _keuzes_tabel(d, o, v)
            d.kop('Wat wordt ingericht', 11, voor=1)
            for r in regels:
                d.regel('ok' if r['zet'] else 'rapport', r['title'], r['what'] + (f" Medewerkers: {r['notice']}" if r.get('notice') and r['notice'] != 'Niets.' else ''),
                        'Automatisch' if r['zet'] else 'Handmatig', K['navy'] if r['zet'] else K['oranje'])
            for h in o['hand']:
                d.regel('rapport', h['t'], HR.hand_tekst(h, v), 'Handmatig', K['oranje'])
        else:
            d.tekst(o['short'], 9.5, K['grijs'])
            if o['vars']:
                d.kop('Parameters', 11, voor=1)
                _keuzes_tabel(d, o, v)
            for r in regels:
                if d.p.get_y() > 245:
                    d.p.add_page()
                d.kop(r['title'], 10.5, voor=2, ruimte=24)
                lic = ', '.join(HR.B.LIC_NL.get(x, x) for x in r['lic']) or 'Geen bijzondere licentie'
                rijen = [['Product', r['product']], ['Licentie', lic], ['Uitvoering', 'Automatisch (Justdata beheer)' if r['zet'] else 'Handmatig']]
                rijen += [[k, w] for k, w in HR.tech(r, v, klant)]
                if not r['zet'] and r.get('manual'):
                    rijen.append(['Handmatig', r['manual']])
                d.tabel(['Instelling', 'Waarde'], rijen, [52, d.W - 52], wrap=True)
            if o['hand']:
                d.kop('Handmatige stappen', 11, voor=2)
                d.tabel(['Stap', 'Waar', 'Wat'], [[h['t'], h['where'], HR.hand_tekst(h, v)] for h in o['hand']], [45, 55, d.W - 100], wrap=True)
    if fo:
        d.hoofdstuk('Akkoord', True)
        d.tekst('Met ondertekening gaat de klant akkoord met de beschreven maatregelen en keuzes. Wijzigingen na akkoord worden in een nieuwe '
                'versie van dit document vastgelegd.')
        d.aftekenen(['Naam', 'Datum', 'Handtekening'])
    return d.uit()


# ------------------------------------------------------------------ 3. opleverdocument
def oplevering(klant: str, m: dict, v: dict, topics: list[str], st: dict, door: str) -> bytes:
    d = Doc('Opleverdocument', klant)
    K = d.K
    nul = st.get('nul')
    d.voorblad([('Onderwerpen', str(len(m['topics']))), ('Nulmeting', _datum((nul or {}).get('at')) if nul else '-'),
                ('Eindmeting', _datum(m['at'])), ('Opgesteld door', f'Justdata{" (" + door + ")" if door else ""}')])
    alle = [x for _t, x in _uniek([(t, x) for t in m['topics'] for x in t['r']])]
    hand = [h for t in m['topics'] for h in t['hand']]
    open_ = _uniek([(t, x) for t in m['topics'] for x in t['r'] if x['s'] in ('afwijking', 'rapport')])
    d.hoofdstuk('Oplevering', True)
    d.tekst('Justdata heeft de tenanthardening van uw Microsoft 365-omgeving uitgevoerd volgens het functioneel en technisch ontwerp. Dit '
            'document legt vast wat er is ingericht, welke keuzes zijn gemaakt, welke stappen handmatig zijn uitgevoerd en wat er eventueel nog openstaat.')
    d.p.ln(3)
    d.tegels([('Score eindmeting', _pct(m['score']), d.scorekleur(m['score']), f"nulmeting {_pct(nul.get('score'))}" if nul else ''),
              ('Instellingen in orde', f"{sum(x['s'] == 'ok' for x in alle)} van {sum(x['s'] not in ('onbekend', 'lic') for x in alle)}", K['navy'], ''),
              ('Handmatige stappen', f"{sum(bool(h.get('done')) for h in hand)} van {len(hand)}", K['groen'] if all(h.get('done') for h in hand) else K['oranje'], 'afgevinkt')])
    docs = st.get('docs') or {}
    rijen = [[TITEL[k], _datum(x.get('at')), x.get('by') or ''] for k, x in docs.items() if k in TITEL]
    if rijen:
        d.kop('Projectdocumenten', 12, voor=2)
        d.tabel(['Document', 'Datum', 'Door'], rijen, [d.W - 90, 45, 45])
    ca = st.get('ca') or {}
    d.kop('Voorwaardelijke toegang', 12, voor=2)
    if ca.get('at'):
        d.tekst(f"Voorwaardelijke toegang is na controle aangezet op {_datum(ca['at'])} door {ca.get('by') or 'Justdata'}.", 9.5)
    elif any(x['s'] == 'rapport' for x in alle):
        d.tekst('Voorwaardelijke toegang staat nog op "alleen rapporteren". Zet het aan na controle van de aanmeldlogboeken.', 9.5, K['oranje'])
    else:
        d.tekst('Er is geen beleid voor voorwaardelijke toegang dat nog alleen meekijkt.', 9.5, K['grijs'])
    d.hoofdstuk('Openstaande punten', False)
    if not open_:
        d.tekst('Er staan geen technische punten meer open.', 10, K['groen'], 'B')
    for t, x in open_:
        d.regel(x['s'], f"{t['t']}: {x['t']}", x['x'])
    nog = [(t, h) for t in m['topics'] for h in t['hand'] if not h.get('done')]
    for t, h in nog:
        d.regel('rapport', f"{t['t']}: {h['t']} (handmatig)", f"{h['what']} ({h['where']})", 'Nog doen')
    d.hoofdstuk('Wat is ingericht', True)
    ap = st.get('applied') or {}
    for t in m['topics']:
        o = HR.PER_ONDERWERP.get(t['k'], {})
        d.kop(t['t'], 12, voor=3, ruimte=40)
        if o.get('vars'):
            _keuzes_tabel(d, o, v)
        for x in sorted(t['r'], key=lambda y: RANG.get(y['s'], 9)):
            a = ap.get(x['k']) or {}
            extra = f" Ingericht op {_datum(a['at'])} door {a.get('by') or 'Justdata'}." if a.get('at') and a.get('ok') else ''
            d.regel(x['s'], x['t'], x['x'] + extra)
        for h in t['hand']:
            d.regel('ok' if h.get('done') else 'rapport', f"Handmatig: {h['t']}",
                    f"Afgevinkt door {h.get('by') or '-'} op {_datum(h.get('at'))}" + (f": {h['note']}" if h.get('note') else '') if h.get('done') else f"{h['what']} ({h['where']})",
                    'Afgevinkt' if h.get('done') else 'Nog doen')
    d.hoofdstuk('Beheer na oplevering', True)
    for t in ['Justdata bewaakt de instellingen met de baselines in Justdata beheer: een afwijking wordt zichtbaar in de baselinescore.',
              f"Objecten met de naam '{HR.VOOR}...' horen bij deze inrichting; pas ze niet handmatig aan, maar via Justdata.",
              'Nieuwe medewerkers vallen automatisch onder het beleid (voorwaardelijke toegang, archief en retentie, Intune).',
              'Exchange past retentie ongeveer eens per 7 dagen per postvak toe; Purview-retentie voor Teams binnen 1 tot 7 dagen.',
              'Kwetsbaarheden en updates worden doorlopend gevolgd via Microsoft Defender en ' +
              ('Datto RMM.' if any(x['k'] == 'th_vuln_patch' for t in m['topics'] for x in t['r']) else 'Intune.')]:
        d.regel('ok', t, kl=K['navy'], rechts=' ')
    d.kop('Aftekenen', 12, voor=4)
    d.tekst('Met ondertekening bevestigt de klant dat de tenanthardening is opgeleverd zoals in dit document beschreven.', 9.5)
    d.aftekenen(['Naam', 'Datum', 'Handtekening'])
    return d.uit()


# ------------------------------------------------------------------ 4. eindrapport
def eindrapport(klant: str, m: dict, verg: dict, v: dict, topics: list[str], st: dict, door: str) -> bytes:
    d = Doc('Eindrapport', klant)
    K = d.K
    heeft_nul = bool(verg.get('at'))
    d.voorblad([('Nulmeting', _datum(verg.get('at')) if heeft_nul else 'niet vastgelegd'), ('Eindmeting', _datum(m['at'])),
                ('Onderwerpen', str(len(m['topics']))), ('Opgesteld door', f'Justdata{" (" + door + ")" if door else ""}')])
    d.hoofdstuk('Samenvatting', True)
    if heeft_nul:
        d.tekst(f"Dit eindrapport vergelijkt de stand van uw Microsoft 365-omgeving na de tenanthardening met de nulmeting van {_datum(verg['at'])}.")
    else:
        d.tekst('Voor deze klant is geen nulmeting vastgelegd; dit rapport laat de stand na de tenanthardening zien.')
    d.p.ln(3)
    sub = ''
    if heeft_nul:
        sub = f"was {_pct(verg['scoreWas'])}"
        if m['score'] is not None and verg['scoreWas'] is not None:
            dv = m['score'] - int(verg['scoreWas'])
            sub += f" ({'+' if dv >= 0 else ''}{dv})"
    d.tegels([('Score', _pct(m['score']), d.scorekleur(m['score']), sub),
              ('Verbeterd', len(verg['better']), K['groen'] if verg['better'] else K['grijs'], 'punten sinds de nulmeting'),
              ('Achteruit', len(verg['worse']), K['rood'] if verg['worse'] else K['groen'], ''),
              ('Nog open', len(verg['open']), K['oranje'] if verg['open'] else K['groen'], '')])
    if not verg['open']:
        d.tekst('Alle afgesproken maatregelen die gemeten kunnen worden, zijn ingericht.', 10, K['navy'], 'B')
    else:
        d.tekst(f"{len(verg['open'])} punt{'en staan' if len(verg['open']) != 1 else ' staat'} nog open; zie hoofdstuk 3.", 10, K['navy'], 'B')
    p2 = d.p
    p2.ln(2)
    bk = {k: x for k, x in (verg.get('kpiWas') or [])}
    if heeft_nul:
        d.tabel(['Kerncijfer', 'Nulmeting', 'Nu'], [[k, bk.get(k, '-'), x] for k, x in m['kpi']], [d.W - 80, 40, 40])
    else:
        d.tabel(['Kerncijfer', 'Waarde'], [[k, x] for k, x in m['kpi']], [d.W - 60, 60])
    d.hoofdstuk('Resultaat per onderwerp', True)
    d.tabel(['Onderwerp', 'Nulmeting', 'Nu', 'Score'], [[x['t'], STAND.get(x['was'], '-') if x['was'] else '-', STAND.get(x['s'], x['s']),
                                                     (f"{_pct(x['scoreWas'])} > {_pct(x['score'])}" if x.get('scoreWas') is not None else _pct(x['score']))]
                                                    for x in verg['topics']], [d.W - 105, 35, 35, 35])
    d.kop('Verbeterd', 12, K['groen'], 2)
    if not verg['better']:
        d.tekst('Geen punten verbeterd.' if heeft_nul else 'Geen nulmeting om mee te vergelijken.', 9.5, K['grijs'])
    for x in verg['better']:
        d.regel(x['s'], f"{x['topic']}: {x['t']}", x['x'], f"{STAND.get(x['was'], '-')} > {STAND.get(x['s'])}")
    if verg['worse']:
        d.kop('Achteruitgegaan', 12, K['rood'], 2)
        for x in verg['worse']:
            d.regel(x['s'], f"{x['topic']}: {x['t']}", x['x'], f"{STAND.get(x['was'], '-')} > {STAND.get(x['s'])}")
    d.hoofdstuk('Nog open en aanbevelingen', True)
    if not verg['open']:
        d.tekst('Er staan geen technische punten meer open.')
    for x in verg['open']:
        d.regel(x['s'], f"{x['topic']}: {x['t']}", x['x'])
    nog = [(t, h) for t in m['topics'] for h in t['hand'] if not h.get('done')]
    if nog:
        d.kop('Handmatige stappen die nog openstaan', 12, voor=2)
        for t, h in nog:
            d.regel('rapport', f"{t['t']}: {h['t']}", f"{h['what']} ({h['where']})", 'Nog doen')
    rv = m.get('review') or {}
    adv = []
    if (rv.get('vuln') or {}).get('available') and (rv['vuln']['count']['Critical'] or rv['vuln']['count']['High']):
        adv.append('Werk de kritieke en hoge kwetsbaarheden bij (overzicht in hoofdstuk 5); plan dit maandelijks in.')
    if (rv.get('teams') or {}).get('noOwner'):
        adv.append('Wijs eigenaren aan voor Teams zonder eigenaar, of archiveer ze.')
    if not any(t['k'] == 'copilot' for t in m['topics']):
        adv.append('Overweeg Copilot pas breed in te zetten nadat delen en gevoeligheidslabels op orde zijn.')
    adv.append('Laat de baselines in Justdata beheer de instellingen bewaken; herhaal deze meting jaarlijks.')
    d.kop('Aanbevelingen', 12, voor=2)
    for a in adv:
        d.regel('ok', a, kl=K['navy'], rechts=' ')
    d.hoofdstuk('Alle onderwerpen na de inrichting', True)
    _alle_onderwerpen(d, m, False)
    _overzichten(d, rv)
    return d.uit()


def opslaan(data: bytes, soort: str, klant: str) -> Path:
    from .h_baselinerapport import _bestandsnaam
    basis = Path.home() / 'Downloads'
    if not basis.is_dir():
        basis = Path.home()
    voor = f"Tenanthardening-{BESTAND[soort]}-{_bestandsnaam(klant)}-{datetime.now():%Y-%m-%d}"
    pad = basis / f'{voor}.pdf'
    n = 2
    while pad.exists():
        pad = basis / f'{voor}-{n}.pdf'
        n += 1
    pad.write_bytes(data)
    return pad
