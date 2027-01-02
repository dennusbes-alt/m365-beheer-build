"""Klantrapportage als PDF (Management > Klantrapportages): één of meer onderdelen in de stijl van de kwartaalrapportage.

Opbouw: voorblad, 'In het kort' (per onderdeel de belangrijkste zinnen en kerncijfers), dan per gekozen onderdeel een
hoofdstuk met tegels, grafieken en tabellen, met een kader 'Wat betekent dit?'. Onderdelen zonder gegevens krijgen een
korte uitleg in plaats van lege grafieken.
"""
from __future__ import annotations

from datetime import datetime

from . import h_grafiek_pdf as G
from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

LICHT = (244, 247, 250)
ACCENT = (227, 244, 251)
WAARSCHUW = (253, 243, 231)
RAND = (220, 228, 235)
WIT = (255, 255, 255)
PAARS = (111, 66, 193)
nl = G.nl

UITLEG = {
    'tickets': 'Elke vraag, storing of wens die bij ons binnenkomt, leggen wij vast als een ticket. Zo raakt er niets kwijt en kunnen wij precies laten zien wat er met uw vraag is gebeurd.',
    'projecten': 'Grotere klussen, zoals een migratie of de inrichting van nieuwe apparatuur, voeren wij uit als project met taken en een planning.',
    'blokuren': 'U heeft vooraf uren bij ons ingekocht. Alle tijd die wij daarvoor aan uw vragen en projecten besteden, gaat van deze uren af.',
    'apparaten': 'Deze computers en servers worden door ons op afstand bewaakt en onderhouden met Datto RMM. Zo zien wij problemen vaak al voordat u er last van heeft.',
    'backup': 'Een back-up is een reservekopie van uw gegevens. Gaat er iets mis (een fout, diefstal of ransomware), dan kunnen wij uw gegevens terugzetten.',
    'beveiliging': 'Beveiliging bestaat uit meerdere lagen: antivirus en EDR op de apparaten, actuele updates, bewaking van accounts, controle op gelekte gegevens en beveiliging van uw e-maildomein.',
    'm365': 'Voor Microsoft 365 betaalt u per gebruiker per maand. Wij kijken of de licenties passen bij wie ze echt gebruikt, zodat u niet te veel betaalt.',
    'bullphish': 'De meeste aanvallen beginnen met een e-mail. Met korte trainingen en nep-phishingmails leren medewerkers verdachte berichten herkennen.',
}
WOORDEN = {
    'tickets': [('Ticket', 'Een vraag, storing of wens die bij ons is binnengekomen en die wij hebben vastgelegd.'),
                ('Doorlooptijd', 'De tijd tussen uw melding en het moment waarop het ticket helemaal is opgelost.'),
                ('Mediaan', 'Het middelste getal: de helft is sneller, de andere helft langzamer.')],
    'blokuren': [('Blokuren', 'Uren die u vooraf inkoopt en daarna gebruikt wanneer u ons nodig heeft.')],
    'apparaten': [('Datto RMM', 'Het systeem waarmee wij uw computers en servers op afstand bewaken en onderhouden.')],
    'backup': [('Back-up', 'Een reservekopie van uw gegevens, zodat wij die kunnen terugzetten als er iets misgaat.')],
    'beveiliging': [('EDR', 'Endpoint Detection and Response: software die verdacht gedrag op een apparaat herkent en stopt.'),
                    ('Dark web', 'Een deel van internet waar criminelen gestolen gegevens zoals wachtwoorden verhandelen.'),
                    ('DMARC', 'Een controle die voorkomt dat criminelen e-mail versturen die van u lijkt te komen.')],
    'm365': [('Licentie', 'Het recht om een programma (zoals Microsoft 365) te gebruiken; u betaalt per gebruiker per maand.')],
    'bullphish': [('Phishing', 'Een nepbericht dat u probeert te verleiden op een link te klikken of gegevens in te vullen.')],
}


def uur(h) -> str:
    return nl(h, 1 if h and h % 1 else 0)


def _duur(h) -> str:
    from .h_klantrapport import _uren_tekst
    return _uren_tekst(h)


# Autotask geeft de stand van een project in het Engels
PROJECTSTATUS = {'new': 'Nieuw', 'in progress': 'Loopt', 'complete': 'Afgerond', 'completed': 'Afgerond', 'inactive': 'Gestopt', 'on hold': 'Wacht', 'waiting customer': 'Wacht op u',
                 'waiting vendor': 'Wacht op leverancier', 'waiting materials': 'Wacht op levering', 'change order': 'Wijziging', 'planned': 'Gepland', 'scheduled': 'Gepland'}


def maak_pdf(d: dict, door: str = '') -> bytes:
    from fpdf import FPDF
    nu = datetime.now()
    klant = d['company']['name']
    per, vorig = d['period'], d['prev']
    titel = d.get('title') or 'Rapportage'
    delen = [k for k in d['order']]
    eigen = d.get('eigen') or []   # v2.173 (h_tevredenheid_pdf): andere documenten in dezelfde stijl: [(titel, inleiding, fn(hulp))]

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_draw_color(*RAND)
            self.line(20, self.get_y() - 1, 190, self.get_y() - 1)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(110, 6, f'{titel} {per["short"]}  |  {klant}'[:90])
            self.cell(60, 6, f'Justdata  |  pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    B = p.epw

    def mc(*a, **kw_):
        return p.multi_cell(*a, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', 'align': 'L', **kw_})

    def ruimte(mm: float) -> None:
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def tekst(t: str, g: float = 10, kl=LEI, st: str = '', h: float = 5.4) -> None:
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(B, h, t)

    def hoofdstuk(nr: str, t: str, intro: str = '', door_: bool = False) -> None:
        if door_ and p.get_y() < p.h - 120:   # korte documenten: verder op dezelfde pagina als er ruimte is
            p.ln(8)
        else:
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

    def kop(t: str, blok: float = 0) -> None:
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

    def kader(t: str, kop_: str = 'Wat betekent dit?', kl=CYAAN, achter=ACCENT) -> None:
        p.set_font('Lato', '', 9.3)
        regels = len(p.multi_cell(B - 14, 4.8, t, dry_run=True, output='LINES'))
        hoogte = 9 + regels * 4.8 + 3
        ruimte(hoogte + 3)
        y = p.get_y()
        p.set_fill_color(*achter)
        p.rect(20, y, B, hoogte, style='F', round_corners=True, corner_radius=2)
        p.set_fill_color(*kl)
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

    def verschil(nu_, toen, hoger_goed=None) -> tuple[str, tuple]:
        if not toen:
            return '', GRIJS
        d_ = nu_ - toen
        if abs(d_) < max(1, toen * 0.05):
            return f'gelijk aan {vorig["short"]}', GRIJS
        pct = round(abs(d_) * 100 / toen)
        kl = GRIJS if hoger_goed is None else (GROEN if (d_ > 0) == hoger_goed else ORANJE)
        return f"{'+' if d_ > 0 else '-'}{pct}% t.o.v. {vorig['short']}", kl

    def tegels(items: list[tuple], per_rij: int = 4, hoogte: float = 30) -> None:
        """items: (label, waarde, toelichting, toelichting-kleur, accentkleur)"""
        gap = 4
        w = (B - gap * (per_rij - 1)) / per_rij
        for i in range(0, len(items), per_rij):
            ruimte(hoogte + 4)
            y = p.get_y()
            for j, (label, waarde, sub, skl, kl) in enumerate(items[i:i + per_rij]):
                x = 20 + j * (w + gap)
                p.set_fill_color(*LICHT)
                p.rect(x, y, w, hoogte, style='F', round_corners=True, corner_radius=2.5)
                p.set_fill_color(*kl)
                p.rect(x, y + 4, 1.5, hoogte - 8, style='F')
                p.set_xy(x + 5, y + 3.5)
                p.set_font('Lato', '', 8.3)
                p.set_text_color(*GRIJS)
                p.cell(w - 7, 4.5, label)
                p.set_xy(x + 5, y + 9.5)
                p.set_font('LatoBlack', '', 19)
                p.set_text_color(*kl)
                p.cell(w - 7, 9, str(waarde))
                if sub:
                    p.set_xy(x + 5, y + 20.5)
                    p.set_font('Lato', 'B' if skl != GRIJS else '', 7.6)
                    p.set_text_color(*skl)
                    p.multi_cell(w - 7, 3.6, sub[:80], align='L')
            p.set_xy(20, y + hoogte + gap)

    def tabel(koppen: list[tuple], rijen: list[list], kleuren: list | None = None) -> None:
        ws = [B * f for _, f, _ in koppen]

        def kopregel():
            p.set_font('Lato', 'B', 8.5)
            p.set_fill_color(*NAVY)
            p.set_text_color(*WIT)
            for (t, _, al), w in zip(koppen, ws):
                p.cell(w, 7, ('  ' + t) if al == 'L' else t + '  ', fill=True, align=al)
            p.ln(7)
        ruimte(16)
        kopregel()
        for i, r in enumerate(rijen):
            if p.get_y() + 6.5 > p.h - 20:
                p.add_page()
                kopregel()
            p.set_fill_color(*(LICHT if i % 2 else WIT))
            p.set_font('Lato', '', 8.3)
            for c_, ((_, _, al), w, val) in enumerate(zip(koppen, ws, r)):
                s = str(val)
                while p.get_string_width(s) > w - 4 and len(s) > 3:
                    s = s[:-2]
                if s != str(val):
                    s = s[:-1] + '…'
                kl = (kleuren[i][c_] if kleuren and kleuren[i] and c_ < len(kleuren[i]) and kleuren[i][c_] else LEI)
                p.set_text_color(*kl)
                p.cell(w, 6.3, ('  ' + s) if al == 'L' else s + '  ', fill=True, align=al)
            p.ln(6.3)
        p.ln(3)

    def niets(t: str) -> None:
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

    def vinkjes(zinnen: list[str], kl=GROEN) -> None:
        for zin in zinnen:
            p.set_font('Lato', '', 10)
            regels = len(p.multi_cell(B - 7, 5.6, zin, dry_run=True, output='LINES'))
            ruimte(regels * 5.6 + 2)
            y = p.get_y()
            p.set_fill_color(*kl)
            p.ellipse(21, y + 1.3, 3.2, 3.2, style='F')
            p.set_draw_color(*WIT)
            p.set_line_width(0.45)
            p.line(21.8, y + 2.9, 22.4, y + 3.6)
            p.line(22.4, y + 3.6, 23.5, y + 2.0)
            p.set_line_width(0.2)
            p.set_xy(27, y)
            p.set_text_color(*LEI)
            p.multi_cell(B - 7, 5.6, zin, align='L', new_x='LMARGIN', new_y='NEXT')
            p.ln(1.2)

    def donut_blok(delen_: list[tuple], midden: str, sub: str, hoogte: float = 54) -> None:
        ruimte(hoogte + 2)
        y0 = p.get_y()
        G.donut(p, 46, y0 + 25, 22, delen_, midden, sub)
        G.legenda(p, 80, y0 + 25 - len(delen_) * 3, delen_, 100)
        p.set_y(y0 + hoogte)

    # ------------------------------------------------------------ hoofdstukken per onderdeel
    def _tickets(x: dict) -> None:
        k, v = x['kpi'], x['prev']
        t1, k1 = verschil(k['created'], v['created'])
        t2, k2 = verschil(k['completed'], v['completed'], True)
        t3, k3 = verschil(k['hours'], v['hours'])
        tegels([('Vragen binnengekomen', nl(k['created']), t1, k1, BLAUW), ('Opgelost', nl(k['completed']), t2, k2, GROEN),
                ('Uren gewerkt', uur(k['hours']), t3, k3, NAVY),
                ('Helft opgelost binnen', _duur(k['leadMedian']) if k['leadMedian'] is not None else '-', 'doorlooptijd (mediaan)', GRIJS, CYAAN)])
        kop('In één oogopslag', 58)
        y0 = p.get_y()
        G.donut(p, 46, y0 + 25, 22, [('Opgelost', k['completed'], GROEN), ('Nog open', k['open'], ORANJE)], nl(k['completed']), 'opgelost')
        G.legenda(p, 76, y0 + 14, [('Opgelost', k['completed'], GROEN), ('Nog open', k['open'], ORANJE)], 50, pct=False)
        G.meter(p, 162, y0 + 34, 24, k['within1'], 'binnen een dag opgelost', (70, 50))
        p.set_y(y0 + 56)
        if len(x['months']) > 1:
            kop('Per maand', 62)
            y0 = p.get_y()
            G.kolommen(p, 33, y0 + 4, B - 13, 46, [m['label'][:3].capitalize() if len(x['months']) > 6 else m['label'].capitalize() for m in x['months']],
                       [('Binnengekomen', [m['created'] for m in x['months']], BLAUW), ('Opgelost', [m['completed'] for m in x['months']], GROEN)])
            p.set_y(y0 + 62)
        soorten = [s for s in x['types'] if s['count']][:7]
        if soorten and not (len(soorten) == 1 and soorten[0]['label'] in ('Algemeen', 'Overig')):
            kop('Waar gingen de vragen over?', len(soorten) * 7.2)
            p.set_y(G.staven(p, 20, p.get_y(), B, [(s['label'], s['count']) for s in soorten], kl=BLAUW) + 2)
        med = [m for m in x['employees'] if m['tickets'] or m['hours']][:8]
        if med:
            kop('Wie heeft u geholpen?', 30)
            tabel([('Medewerker', 0.6, 'L'), ('Opgelost', 0.2, 'R'), ('Uren', 0.2, 'R')], [[m['name'], nl(m['tickets']), uur(m['hours'])] for m in med])
        kader('Hoe sneller een vraag is opgelost, hoe minder last u ervan heeft. Wij streven ernaar de meeste vragen binnen een werkdag op te lossen. '
              'Staat een vraag langer open, dan wachten wij vaak op een leverancier of op een reactie.')
        if x['resolved']:
            kop(f"Opgelost ({len(x['resolved'])})")
            tabel([('Nummer', 0.18, 'L'), ('Onderwerp', 0.42, 'L'), ('Gemeld', 0.13, 'L'), ('Opgelost', 0.13, 'L'), ('Uren', 0.14, 'R')],
                  [[t['number'], t['title'], t['created'], t['completed'], nl(t['hours'], 1) if t['hours'] else '-'] for t in x['resolved'][-60:]])
        if x['openList']:
            kop(f"Nog open ({len(x['openList'])})")
            tabel([('Nummer', 0.18, 'L'), ('Onderwerp', 0.46, 'L'), ('Gemeld', 0.14, 'L'), ('Status', 0.22, 'L')],
                  [[t['number'], t['title'], t['created'], t['status']] for t in x['openList'][:40]])

    def _projecten(x: dict) -> None:
        k = x['kpi']
        tegels([('Lopende projecten', nl(k['active']), '', GRIJS, BLAUW), ('Afgerond', nl(k['completed']), 'in deze periode', GRIJS, GROEN),
                ('Uren aan projecten', uur(k['hours']), 'in deze periode', GRIJS, NAVY), ('Over de einddatum', nl(k['late']), '', GRIJS, ORANJE if k['late'] else GRIJS)])
        if not x['projects']:
            niets('In deze periode liepen er geen projecten.')
            return
        kop('Projecten')
        tabel([('Project', 0.36, 'L'), ('Status', 0.16, 'L'), ('Voortgang', 0.12, 'R'), ('Taken', 0.11, 'R'), ('Uren', 0.1, 'R'), ('Einddatum', 0.15, 'L')],
              [[r['name'], PROJECTSTATUS.get(str(r['status'] or '').strip().lower(), r['status']) or ('Afgerond' if r['done'] else 'Lopend'), f"{r['progress']}%", f"{r['tasksDone']}/{r['tasks']}", uur(r['hours']), r['end'] or '-']
               for r in x['projects']],
              [[None, None, None, None, None, ORANJE if r['late'] else None] for r in x['projects']])
        lopend = [r for r in x['projects'] if not r['done']][:10]
        if lopend:
            kop('Voortgang van de lopende projecten', len(lopend) * 7.2)
            p.set_y(G.staven(p, 20, p.get_y(), B, [(r['name'], r['progress']) for r in lopend], '%', CYAAN, mx=100) + 2)
        kader('De voortgang is het deel van de taken dat al is afgerond. Een project over de einddatum loopt uit; wij stemmen een nieuwe planning met u af.')

    def _blokuren(x: dict) -> None:
        k = x['kpi']
        u2 = lambda h: nl(h, 0 if h == int(h) else 2 if round(h * 10, 6) % 1 else 1)  # noqa: E731
        kl = ROOD if k['left'] <= 0 else ORANJE if (k['pct'] or 0) >= 80 else GROEN
        tegels([('Ingekochte uren', u2(k['bought']), '', GRIJS, BLAUW), ('Gebruikt', u2(k['used']), 'tot en met deze periode', GRIJS, NAVY),
                ('In deze periode', u2(k['usedPeriod']), '', GRIJS, CYAAN), ('Nog beschikbaar' if k['left'] >= 0 else 'Meer gebruikt', u2(abs(k['left'])), 'uur', GRIJS, kl)])
        kop('Stand van uw uren', 50)
        y0 = p.get_y()
        G.meter(p, 60, y0 + 34, 26, min(100, k['pct'] or 0), 'van de uren gebruikt', (-1, -1) if (k['pct'] or 0) < 80 else (200, -1) if (k['pct'] or 0) < 100 else (200, 200))
        G.legenda(p, 110, y0 + 12, [('Gebruikt (uur)', round(k['used']), NAVY), ('Beschikbaar (uur)', max(0, round(k['left'])), GROEN)], 70, pct=False)
        p.set_y(y0 + 48)
        if len(x['months']) > 1:
            kop('Gebruikte uren per maand', 62)
            y0 = p.get_y()
            G.kolommen(p, 33, y0 + 4, B - 13, 46, [m['label'] for m in x['months']], [('Uren', [m['hours'] for m in x['months']], BLAUW)])
            p.set_y(y0 + 62)
        kop('Uw contract' if len(x['contracts']) == 1 else 'Uw contracten')
        tabel([('Contract', 0.36, 'L'), ('Looptijd', 0.28, 'L'), ('Ingekocht', 0.12, 'R'), ('Gebruikt', 0.12, 'R'), ('Over', 0.12, 'R')],
              [[r['name'], f"{r['fromText']} t/m {r['toText']}", u2(r['bought']), u2(r['used']), u2(r['left'])] for r in x['contracts']],
              [[None, None, None, None, ROOD if r['left'] <= 0 else None] for r in x['contracts']])
        kader('Zijn de uren bijna op, dan laten wij dat op tijd weten. U kiest dan zelf of u uren wilt bijkopen.')
        if x['work']:
            kop('Waar zijn de uren aan besteed?', 18)
            tabel([('Nummer', 0.18, 'L'), ('Onderwerp', 0.54, 'L'), ('Laatste dag', 0.15, 'L'), ('Uren', 0.13, 'R')], [[w['ref'], w['title'], w['last'], u2(w['hours'])] for w in x['work']])
            if x.get('workMore'):
                tekst(f"En nog {nl(x['workMore'])} andere onderwerpen met minder uren.", 8.5, GRIJS)

    def _apparaten(x: dict) -> None:
        k = x['kpi']
        tegels([('Apparaten in beheer', nl(k['total']), '', GRIJS, BLAUW), ('Werkplekken', nl(k['workstations']), '', GRIJS, CYAAN),
                ('Servers', nl(k['servers']), '', GRIJS, NAVY), ('Nu online', nl(k['online']), '', GRIJS, GROEN)])
        if x['os']:
            kop('Besturingssystemen', len(x['os'][:8]) * 7.2)
            p.set_y(G.staven(p, 20, p.get_y(), B, [(o['label'], o['count']) for o in x['os'][:8]], kl=[BLAUW, CYAAN, NAVY, GROEN, ORANJE, GRIJS, BLAUW, CYAAN]) + 2)
        if k['stale'] or k['win10']:
            kader(' '.join(z for z in x['summary'][1:]), 'Aandachtspunten', ORANJE, WAARSCHUW)
        kop(f"Alle apparaten ({len(x['devices'])})")
        AV = {'datto': 'Datto', 'ander': 'Ja', 'verouderd': 'Verouderd', 'geen': 'Nee'}
        PT = {'ok': 'Bijgewerkt', 'achter': 'Achter', 'geen': 'Geen beleid', 'onbekend': '-'}
        rijen = x['devices'][:150]
        tabel([('Naam', 0.22, 'L'), ('Gebruiker', 0.2, 'L'), ('Besturingssysteem', 0.26, 'L'), ('Laatst gezien', 0.12, 'L'), ('Antivirus', 0.1, 'L'), ('Updates', 0.1, 'L')],
              [[r['name'], r['user'], r['os'], 'online' if r['online'] else r['last'], AV.get(r['av'], '-'), PT.get(r['patch'], '-')] for r in rijen],
              [[None, None, None, None, ROOD if r['av'] in ('geen', 'verouderd') else None, ORANJE if r['patch'] == 'achter' else None] for r in rijen])

    def _backup(x: dict) -> None:
        k = x['kpi']
        tegels([('Systemen met back-up', nl(k['total']), ', '.join(k.get('sources') or [])[:60], GRIJS, BLAUW), ('In orde', nl(k['ok']), '', GRIJS, GROEN),
                ('Aandacht', nl(k['warn']), '', GRIJS, ORANJE if k['warn'] else GRIJS), ('Niet gelukt', nl(k['err']), '', GRIJS, ROOD if k['err'] else GRIJS)])
        kop('Stand van de back-ups', 50)
        y0 = p.get_y()
        G.meter(p, 60, y0 + 34, 26, k['pct'], 'van de back-ups in orde', (95, 85))
        G.legenda(p, 110, y0 + 12, [('In orde', k['ok'], GROEN), ('Aandacht', k['warn'], ORANJE), ('Niet gelukt', k['err'], ROOD)], 70, pct=False)
        p.set_y(y0 + 48)
        ST = {'ok': 'In orde', 'warn': 'Aandacht', 'err': 'Niet gelukt', 'unknown': 'Onbekend'}
        if x['items']:
            kop('Per systeem')
            tabel([('Systeem', 0.4, 'L'), ('Soort', 0.25, 'L'), ('Laatste back-up', 0.2, 'L'), ('Stand', 0.15, 'L')],
                  [[i['name'], i['source'], i['last'], ST.get(i['status'], i['status'])] for i in x['items']],
                  [[None, None, None, {'ok': GROEN, 'warn': ORANJE, 'err': ROOD}.get(i['status'])] for i in x['items']])
        kader('Een back-up is pas iets waard als hij ook echt gelukt is. Wij controleren de back-ups elke werkdag en grijpen in als er iets misgaat.')

    def _beveiliging(x: dict) -> None:
        if x.get('av'):
            a = x['av']
            kop('Antivirus en EDR op de apparaten', 54)
            donut_blok([('Datto EDR/AV', a['datto'], GROEN), ('Andere antivirus', a['ander'], CYAAN), ('Verouderd', a['verouderd'], ORANJE), ('Geen bescherming', a['geen'], ROOD)],
                       f"{nl(a['protectedPct'] or 0)}%", 'beschermd')
            if a['unprotected']:
                kader('Zonder (actuele) bescherming: ' + ', '.join(a['unprotected']) + '. Wij zorgen dat deze apparaten zo snel mogelijk beschermd zijn.',
                      'Aandacht', ORANJE, WAARSCHUW)
        if x.get('patch'):
            t = x['patch']
            kop('Updates (Windows en software)', 54)
            donut_blok([('Bijgewerkt', t['ok'], GROEN), ('Loopt achter', t['achter'], ORANJE), ('Geen updatebeleid', t['geen'], GRIJS)],
                       f"{nl(t['okPct'] or 0)}%", 'bijgewerkt')
        if x.get('edr'):
            e = x['edr']
            kop('Datto EDR: bewaking van verdacht gedrag', 34)
            tegels([('Bewaakte apparaten', nl(e['devices']), '', GRIJS, BLAUW), ('Met open melding', nl(e['withAlerts']), '', GRIJS, ORANJE if e['withAlerts'] else GRIJS),
                    ('Open meldingen', nl(e['openAlerts']), '', GRIJS, ORANJE if e['openAlerts'] else GRIJS), ('Geïsoleerd', nl(e['isolated']), '', GRIJS, ROOD if e['isolated'] else GRIJS)])
        if x.get('siem'):
            s = x['siem']
            kop('Bewaking van accounts en systemen (SIEM / SaaS Alerts)', 34)
            tegels([('Gebeurtenissen', nl(s['total']), '', GRIJS, BLAUW), ('Belangrijk', nl(s['critical']), '', GRIJS, ROOD if s['critical'] else GRIJS),
                    ('Gemiddeld', nl(s['medium']), '', GRIJS, ORANJE if s['medium'] else GRIJS), ('Beoordeeld', nl(s['handled']), '', GRIJS, GROEN)])
            if s['types']:
                ruimte(len(s['types']) * 7.2 + 4)
                p.set_y(G.staven(p, 20, p.get_y(), B, [(t['label'], t['count']) for t in s['types']], kl=PAARS, label_w=70) + 2)
            if s.get('partial'):
                tekst('Deze bewaking bewaart gegevens 30 dagen; voor een langere periode ziet u hier alleen de laatste 30 dagen.', 8.5, GRIJS)
        if x.get('darkweb'):
            w = x['darkweb']
            kop('Gelekte gegevens op het dark web (Dark Web ID)', 34)
            tegels([('Nieuw gevonden', nl(w['found']), '', GRIJS, ROOD if w['high'] else ORANJE if w['found'] else GROEN),
                    ('Met wachtwoord', nl(w['high']), 'hoog risico', GRIJS, ROOD if w['high'] else GRIJS),
                    ('Personen', nl(w['people']), '', GRIJS, BLAUW), ('Afgehandeld', nl(w['handled']), '', GRIJS, GROEN)])
            kader('Gegevens lekken meestal uit bij andere websites waar een medewerker een account had. Wij informeren de medewerker en laten het wachtwoord '
                  'wijzigen; met tweestapsverificatie (MFA) is een gelekt wachtwoord alleen niet genoeg om in te loggen.')
        if x.get('email'):
            m = x['email']
            kop('Beveiliging van uw e-maildomein (DMARC)', 50)
            y0 = p.get_y()
            G.meter(p, 60, y0 + 34, 26, m['pct'], 'e-mail echt en veilig', (95, 85))
            G.legenda(p, 110, y0 + 12, [('Geslaagd', m['passed'], GROEN), ('Gefaald', m['failed'], ROOD)], 70)
            p.set_y(y0 + 48)
            if m['domains']:
                tabel([('Domein', 0.5, 'L'), ('Beleid', 0.25, 'L'), ('Stand', 0.25, 'L')], [[dm['domain'], dm['policy'] or '-', {'ok': 'In orde', 'warn': 'Aandacht', 'err': 'Actie nodig'}.get(dm['status'], dm['status'] or '-')] for dm in m['domains']])

    def _m365(x: dict) -> None:
        k = x['kpi']
        tegels([('Betaalde licenties', nl(k['bought']), '', GRIJS, BLAUW), ('In gebruik', nl(k['assigned']), '', GRIJS, GROEN),
                ('Niet toegewezen', nl(k['free']), '', GRIJS, ORANJE if k['free'] else GRIJS), ('Mogelijk minder', nl(k['saving']), 'besparing', GRIJS, CYAAN if k['saving'] else GRIJS)])
        if k['users']:
            kop('Gebruik door medewerkers', 54)
            donut_blok([('Actief (30 dagen)', k['actief'] + k['nieuw'], GROEN), ('30-90 dagen niet', k['inactief'], ORANJE),
                        ('Langer of nooit', k['ongebruikt'], ROOD), ('Account uitgeschakeld', k['uit'], GRIJS)], nl(k['users']), 'gebruikers')
        if x['skus']:
            kop('Licenties')
            tabel([('Licentie', 0.44, 'L'), ('Gekocht', 0.12, 'R'), ('In gebruik', 0.13, 'R'), ('Vrij', 0.1, 'R'), ('Ongebruikt', 0.11, 'R'), ('Verlenging', 0.1, 'L')],
                  [[s['name'], nl(s['bought']), nl(s['assigned']), nl(s['free']), nl(s['unused']), s['renew'] or '-'] for s in x['skus']])
        kader('Licenties die niet zijn toegewezen of horen bij accounts die al lang niet gebruikt worden, kunnen vaak worden opgezegd. '
              'Let op: bij een jaarcontract kan dat pas tegen de verlengdatum.')

    def _bullphish(x: dict) -> None:
        k = x['kpi']
        tegels([('Deelnemers', nl(k.get('users') or 0), '', GRIJS, BLAUW), ('Training afgerond', f"{nl(k.get('completionRate') or 0)}%", '', GRIJS, GROEN),
                ('Klikten op phishing', f"{nl(k.get('clickRate') or 0)}%", 'lager is beter', GRIJS, ORANJE if (k.get('clickRate') or 0) > 10 else GROEN),
                ('Extra aandacht', nl(k.get('riskUsers') or 0), 'medewerkers', GRIJS, ORANJE if k.get('riskUsers') else GRIJS)])
        tr = [t for t in x['trend'] if t.get('completionRate') is not None]
        if len(tr) >= 2:
            kop('Verloop', 60)
            y0 = p.get_y()
            G.lijn(p, 33, y0 + 4, B - 13, 46, [t['label'][5:] for t in tr], [('Training afgerond', [t['completionRate'] or 0 for t in tr], GROEN),
                                                                          ('Klikratio', [t['clickRate'] or 0 for t in tr], ORANJE)], '%', elke=max(1, len(tr) // 8))
            p.set_y(y0 + 60)
        if k.get('phishSent'):
            kop('Phishingtests')
            tabel([('Verstuurd', 0.25, 'R'), ('Geklikt', 0.25, 'R'), ('Gegevens ingevuld', 0.25, 'R'), ('Laatste test', 0.25, 'L')],
                  [[nl(k['phishSent']), nl(k.get('phishClicked') or 0), nl(k.get('phishSubmitted') or 0), k.get('lastPhishing') or '-']])
        kader('Een lage klikratio betekent dat medewerkers phishing goed herkennen. Wie klikt, krijgt automatisch een korte extra training.')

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
    mc(B, 8, f"{per['label'][0].upper() + per['label'][1:]}  ·  {per['range']}" if per['range'] != per['label'] else per['label'][0].upper() + per['label'][1:])
    p.set_xy(20, 166)
    for a, b in (('Voor', klant), ('Periode', f"{per['range']}{' (tot en met vandaag)' if per.get('current') else ''}"),
                 ('Datum', _nl_datum(nu)), ('Opgesteld door', f'{door}, Justdata' if door else 'Justdata'),
                 ('Inhoud', '  ·  '.join(h[0] for h in eigen) if eigen else ', '.join(d['labels'][k] for k in delen))):
        if eigen and a == 'Periode':
            continue
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(36, 7.5, a)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(B - 36, 7.5, b)
    p.ln(8)
    tekst(d.get('voorwoord') or f"In dit rapport leest u wat Justdata in {per['label']} voor uw organisatie heeft gedaan en hoe uw IT-omgeving ervoor staat. "
          'Wij gebruiken zo min mogelijk vaktermen; achterin staat een korte woordenlijst. Heeft u vragen over dit rapport? Neem gerust contact met ons op.',
          10, GRIJS, h=5.6)

    if eigen:
        from types import SimpleNamespace
        hulp = SimpleNamespace(p=p, B=B, kop=kop, kader=kader, tekst=tekst, tegels=tegels, tabel=tabel, niets=niets, vinkjes=vinkjes, ruimte=ruimte)
        for i, (titel_, intro_, fn) in enumerate(eigen, 1):
            hoofdstuk(f'{i}.', titel_, intro_, i > 1)
            fn(hulp)
        return bytes(p.output())
    # ------------------------------------------------------------ in het kort
    hoofdstuk('1.', 'In het kort', f"De belangrijkste punten over {per['label']}.")
    for k in delen:
        x = d['parts'].get(k) or {}
        zinnen = x.get('summary') or []
        if not zinnen:
            continue
        kop(d['labels'][k])
        vinkjes(zinnen[:4])

    # ------------------------------------------------------------ hoofdstukken
    nr = 2
    for k in delen:
        x = d['parts'].get(k) or {}
        hoofdstuk(f'{nr}.', d['labels'][k], UITLEG.get(k, ''))
        nr += 1
        if x.get('none'):
            niets(x['none'])
            continue
        if k == 'tickets':
            _tickets(x)
        elif k == 'projecten':
            _projecten(x)
        elif k == 'blokuren':
            _blokuren(x)
        elif k == 'apparaten':
            _apparaten(x)
        elif k == 'backup':
            _backup(x)
        elif k == 'beveiliging':
            _beveiliging(x)
        elif k == 'm365':
            _m365(x)
        elif k == 'bullphish':
            _bullphish(x)
        if x.get('note'):
            p.ln(2)
            tekst(x['note'], 8.5, GRIJS)

    # ------------------------------------------------------------ woordenlijst
    woorden = [w for k in delen for w in WOORDEN.get(k, [])]
    if woorden:
        hoofdstuk(f'{nr}.', 'Woordenlijst')
        for a, b in woorden:
            ruimte(14)
            p.set_font('Lato', 'B', 10)
            p.set_text_color(*NAVY)
            p.cell(42, 6, a)
            p.set_font('Lato', '', 10)
            p.set_text_color(*LEI)
            mc(B - 42, 6, b)
            p.ln(1.5)
    return bytes(p.output())
