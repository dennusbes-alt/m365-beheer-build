"""Vervangingsrapport voor de klant als PDF (h_vervanging): de stand van alle computers, welke aan vervanging toe zijn en waarom.

Opbouw: voorblad, in het kort, per te vervangen computer een kaart met de redenen, wat binnenkort aan de beurt is, wat alleen bijgewerkt hoeft
te worden, alle computers in een tabel, waarom op tijd vervangen, hoe wij dit beoordelen, voorstel en contact. Alleen feiten uit de metingen;
geen percentages of besparingen die wij niet kunnen onderbouwen.
"""
from __future__ import annotations

from datetime import datetime

from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

LICHT, RAND, WIT = (244, 247, 250), (220, 228, 235), (255, 255, 255)
STAAT = {'nu': ('Nu vervangen', ROOD), 'plan': ('Vervanging plannen', ORANJE), 'bij': ('Bijwerken', BLAUW), 'onb': ('Te weinig gegevens', GRIJS), 'weg': ('Niet meer gezien', GRIJS), 'ok': ('In orde', GROEN)}


def euro(n: float) -> str:
    return '€ ' + f'{n:,.0f}'.replace(',', '.')


def maak_pdf(d: dict, door: dict, j: dict) -> bytes:
    from fpdf import FPDF
    dev, klant = d['devices'], d['company']
    per = {k: [x for x in dev if x['state'] == k] for k in STAAT}
    nu = datetime.now()

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-13)
            self.set_draw_color(*RAND)
            self.line(20, self.get_y() - 1, 190, self.get_y() - 1)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(110, 6, f'Uw computers  |  {klant}'[:80])
            self.cell(60, 6, f'Justdata  |  pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(20, 18, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f'Uw computers - {klant}')
    p.set_author('Justdata')
    B = p.epw

    def ruimte(mm: float) -> None:
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def tekst(t: str, g: float = 10, kl=LEI, st: str = '', h: float = 5.4, x: float = 20, w: float = 0) -> None:
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        p.set_x(x)
        p.multi_cell(w or B, h, t, align='L', new_x='LMARGIN', new_y='NEXT')

    def regels(t: str, g: float, w: float, st: str = '') -> int:
        p.set_font('Lato', st, g)
        return len(p.multi_cell(w, 5, t, dry_run=True, output='LINES'))

    def kop(t: str, intro: str = '', nodig: float = 40) -> None:
        ruimte(nodig)
        p.ln(5)
        p.set_font('LatoBlack', '', 15)
        p.set_text_color(*NAVY)
        p.multi_cell(B, 7.5, t, align='L', new_x='LMARGIN', new_y='NEXT')
        p.set_fill_color(*CYAAN)
        p.rect(20, p.get_y() + 1, 14, 0.8, 'F')
        p.ln(5)
        if intro:
            tekst(intro)
            p.ln(2)

    def chip(x: float, y: float, t: str, kl) -> None:
        p.set_font('Lato', 'B', 7.8)
        w = p.get_string_width(t) + 5
        p.set_fill_color(*kl)
        p.rect(x - w, y, w, 5.4, style='F', round_corners=True, corner_radius=1.6)
        p.set_text_color(*WIT)
        p.set_xy(x - w, y)
        p.cell(w, 5.4, t, align='C')

    # ---- voorblad
    p.add_page()
    p.set_fill_color(*NAVY)
    p.rect(0, 0, 210, 112, 'F')
    p.set_fill_color(*WIT)
    p.rect(20, 20, 62, 20, style='F', round_corners=True, corner_radius=2.5)
    p.image(str(MAP / 'logo.png'), x=26, y=24, h=12)
    p.set_xy(20, 56)
    p.set_font('LatoBlack', '', 29)
    p.set_text_color(*WIT)
    p.multi_cell(B, 12, 'De staat van uw computers', align='L', new_x='LMARGIN', new_y='NEXT')
    p.set_x(20)
    p.set_font('Lato', '', 14)
    p.set_text_color(205, 232, 247)
    p.multi_cell(B, 8, 'Wat goed is, wat aan vervanging toe is en waarom', align='L', new_x='LMARGIN', new_y='NEXT')
    p.set_y(124)
    p.set_font('LatoBlack', '', 18)
    p.set_text_color(*NAVY)
    p.multi_cell(B, 9, klant, align='L', new_x='LMARGIN', new_y='NEXT')
    tekst(f'{_nl_datum(nu)}  ·  gemeten op {d["at"]}', 10.5, GRIJS)
    p.ln(6)
    n, vv, srvs = len(dev), len(per['nu']), sum(x['kind'] == 'server' for x in dev)
    com = lambda a: 'computer' if a == 1 else 'computers'  # noqa: E731
    if d['intro']:
        tekst(d['intro'], 10.5, h=5.8)
        p.ln(4)
    zin = f'Wij beheren {n} {com(n)} voor u' + (f", waarvan {srvs} server{'s' if srvs > 1 else ''}" if srvs else '') + '. '
    zin += (f"{vv} {'is' if vv == 1 else 'zijn'} nu aan vervanging toe" if vv else 'Geen enkele is op dit moment aan directe vervanging toe')
    zin += f" en voor {len(per['plan'])} adviseren wij de vervanging in te plannen." if per['plan'] else '.'
    if per['bij']:
        zin += f" {len(per['bij'])} {'hoeft' if len(per['bij']) == 1 else 'hoeven'} alleen bijgewerkt te worden."
    tekst(zin, 11.5, NAVY, 'B', 6.2)

    # ---- tegels en verdeling
    p.ln(5)
    ruimte(58)
    vakken = [(STAAT[k][0], len(per[k]), STAAT[k][1]) for k in ('nu', 'plan', 'bij', 'ok')]
    w, y = (B - 12) / 4, p.get_y()
    for i, (lab, aantal, kl) in enumerate(vakken):
        x = 20 + i * (w + 4)
        p.set_fill_color(*LICHT)
        p.rect(x, y, w, 25, style='F', round_corners=True, corner_radius=2.5)
        p.set_fill_color(*kl)
        p.rect(x, y + 4, 1.5, 17, 'F')
        p.set_xy(x + 5, y + 3)
        p.set_font('LatoBlack', '', 21)
        p.set_text_color(*kl)
        p.cell(w - 7, 11, str(aantal))
        p.set_xy(x + 5, y + 15.5)
        p.set_font('Lato', '', 8.8)
        p.set_text_color(*LEI)
        p.cell(w - 7, 5, lab)
    y += 30
    x = 20.0
    deel = [(k, len(per[k])) for k in STAAT if per[k]]
    for i, (k, a) in enumerate(deel):
        bw = (B - 0.8 * (len(deel) - 1)) * a / n
        p.set_fill_color(*STAAT[k][1])
        p.rect(x, y, bw, 5, 'F')
        x += bw + 0.8
    p.set_y(y + 7)
    rest = [f'{len(per[k])} {STAAT[k][0].lower()}' for k in ('weg', 'onb') if per[k]]
    if rest:
        tekst('Niet meegeteld: ' + ' en ' .join(rest) + '. Zie het overzicht achterin.', 8.8, GRIJS)

    def kaart(x: dict) -> None:
        feiten = [('Leeftijd', x['ageText']), ('Windows', x['os'].replace('Windows Server', 'Server')), ('Processor', x['cpu'] or 'onbekend'), ('Geheugen', f"{x['ram']} GB" if x['ram'] else 'onbekend'), ('Garantie tot', x['warranty'] or 'onbekend')]
        if x['virtual']:
            feiten = feiten[1:2]
        red = x['reasons'] or [{'t': 'In overleg', 'd': 'Wij adviseren deze computer mee te nemen in de vervanging.'}]
        tips = [t if isinstance(t, str) else t['t'] for t in x['tips']]
        hoogte = 24 + sum(5.2 + regels(r['d'], 9.2, B - 17) * 4.7 + 1.6 for r in red) + sum(regels(t, 9, B - 17) * 4.7 for t in tips) + 3
        ruimte(min(hoogte + 4, 200))
        y0 = p.get_y()
        kl = STAAT[x['state']][1]
        p.set_draw_color(*RAND)
        p.set_fill_color(*WIT)
        p.rect(20, y0, B, hoogte, style='D', round_corners=True, corner_radius=2.5)
        p.set_fill_color(*kl)
        p.rect(20, y0 + 3, 1.6, hoogte - 6, 'F')
        p.set_xy(26, y0 + 3.5)
        p.set_font('LatoBlack', '', 11.5)
        p.set_text_color(*NAVY)
        p.cell(100, 6, x['name'])
        chip(186, y0 + 4, STAAT[x['state']][0], kl)
        p.set_xy(26, y0 + 9.5)
        p.set_font('Lato', '', 8.8)
        p.set_text_color(*GRIJS)
        p.cell(B - 12, 5, '  ·  '.join(s for s in (x['model'] or 'model onbekend', x['user'] and f"gebruikt door {x['user']}") if s)[:110])
        fw = (B - 12) / len(feiten)
        for i, (a, b) in enumerate(feiten):
            p.set_xy(26 + i * fw, y0 + 15)
            p.set_font('Lato', '', 7.2)
            p.set_text_color(*GRIJS)
            p.cell(fw, 3.4, a)
            p.set_xy(26 + i * fw, y0 + 18.2)
            p.set_font('Lato', 'B', 8.2)
            p.set_text_color(*LEI)
            while p.get_string_width(b) > fw - 2 and len(b) > 4:
                b = b[:-2] + '…'
            p.cell(fw, 4, b)
        p.set_y(y0 + 24.5)
        for r in red:
            yy = p.get_y()
            p.set_fill_color(*kl)
            p.ellipse(26.6, yy + 1.7, 1.8, 1.8, 'F')
            tekst(r['t'], 9.6, NAVY, 'B', 5.2, 31, B - 17)
            tekst(r['d'], 9.2, LEI, '', 4.7, 31, B - 17)
            p.ln(1.6)
        for t in tips:
            tekst(t, 9, GRIJS, '', 4.7, 31, B - 17)
        p.set_y(max(p.get_y(), y0 + hoogte) + 4)

    if per['nu']:
        p.add_page()
        kop(f'Nu vervangen ({vv})', 'Deze computers zijn een risico voor uw bedrijf of kunnen niet meer veilig worden gehouden. Per computer leest u waarom.')
        for x in per['nu']:
            kaart(x)
    if per['plan']:
        kop(f"Vervanging plannen ({len(per['plan'])})", 'Deze computers werken nog, maar het einde van de levensduur komt in zicht. Wij adviseren ze in het komende jaar te vervangen.', 100)
        for x in per['plan']:
            kaart(x)
    if per['bij']:
        kop(f"Alleen bijwerken ({len(per['bij'])})", 'Deze computers zijn goed genoeg. Een nieuwe versie van Windows of macOS is voldoende; dat regelen wij voor u.', 60)
        for x in per['bij']:
            ruimte(14)
            tekst(f"{x['name']}{'  ·  ' + x['user'] if x['user'] else ''}", 9.8, NAVY, 'B')
            tekst(' '.join(r['d'] for r in x['reasons']), 9.2, h=4.8)
            p.ln(2)

    # ---- alle computers
    p.add_page()
    kop(f'Alle computers ({n})', 'De complete lijst, met de computers die aandacht vragen bovenaan.')
    kol = [('Naam', .19, 'name'), ('Gebruiker', .17, 'user'), ('Model', .23, 'model'), ('Leeftijd', .12, 'ageText'), ('Windows', .13, 'os'), ('Oordeel', .16, 'state')]

    def koprij() -> None:
        p.set_font('Lato', 'B', 8.3)
        p.set_fill_color(*NAVY)
        p.set_text_color(*WIT)
        for t, f, _ in kol:
            p.cell(B * f, 7, '  ' + t, fill=True)
        p.ln(7)
    koprij()
    for i, x in enumerate(dev):
        if p.get_y() + 6.4 > p.h - 20:
            p.add_page()
            koprij()
        p.set_fill_color(*(LICHT if i % 2 else WIT))
        for _, f, k in kol:
            s = {'plan': 'Plannen', 'onb': 'Onbekend'}.get(x['state'], STAAT[x['state']][0]) if k == 'state' else str(x[k] or '-').replace('Windows ', 'W') if k == 'os' and 'Server' not in str(x[k]) else str(x[k] or '-').replace('Windows ', '')
            s = s.replace('minstens', '≥').replace(' jaar', ' jr') if k == 'ageText' else s
            p.set_font('Lato', 'B' if k in ('name', 'state') else '', 8)
            p.set_text_color(*(STAAT[x['state']][1] if k == 'state' else LEI))
            while p.get_string_width(s) > B * f - 4 and len(s) > 3:
                s = s[:-2] + '…'
            p.cell(B * f, 6.2, '  ' + s, fill=True)
        p.ln(6.2)
    p.ln(2)

    # ---- waarom
    kop('Waarom op tijd vervangen?', nodig=80)
    for t, u in (('Veiligheid', 'Een computer die geen updates meer krijgt, houdt bekende lekken open. Een aanvaller heeft aan een zwakke computer genoeg om bij de rest van het netwerk te komen. '
                  'Ook verzekeraars en grote opdrachtgevers vragen steeds vaker of alle systemen nog ondersteund worden.'),
                 ('Zekerheid', 'Oude onderdelen gaan vaker stuk, en dan meestal onverwacht. Met een planning kiest u zelf het moment en staat de nieuwe computer klaar voordat de oude het begeeft.'),
                 ('Prettig werken', 'Wachten op opstarten, openen en opslaan kost elke dag tijd. Een moderne computer is sneller, stiller en de accu gaat weer een werkdag mee.'),
                 ('Voorspelbare kosten', 'Door elk jaar een deel te vervangen spreidt u de kosten en staat u niet ineens voor een grote uitgave.')):
        ruimte(20)
        tekst(t, 10.5, NAVY, 'B')
        tekst(u)
        p.ln(2.5)

    kop('Hoe wij dit beoordelen', nodig=60)
    tekst('De gegevens komen rechtstreeks van uw computers. Wij kijken naar vier dingen:')
    for t in ('Krijgt Windows nog beveiligingsupdates, en zo niet: kan de computer naar een nieuwere versie?',
              f"Hoe oud is de computer? Vanaf {d['years']} jaar adviseren wij vervanging te plannen, vanaf {d['years'] + 2} jaar om nu te vervangen. De leeftijd leiden wij af van het processormodel; dat is een goede schatting, geen aankoopdatum.",
              'Is er genoeg werkgeheugen voor het dagelijkse werk?', 'Is er nog garantie, voor zover de einddatum bij ons bekend is?'):
        ruimte(10)
        p.set_fill_color(*CYAAN)
        p.ellipse(21.5, p.get_y() + 2, 1.7, 1.7, 'F')
        tekst(t, 9.8, x=26, w=B - 6, h=5.2)
    p.ln(1)

    # ---- voorstel
    kop('Ons voorstel', nodig=75)
    werk_nu, werk_plan = [sum(x['kind'] != 'server' for x in per[k]) for k in ('nu', 'plan')]
    srv = [x['name'] for k in ('nu', 'plan') for x in per[k] if x['kind'] == 'server']
    stappen = []
    if werk_nu:
        stappen.append(f'Vervang {werk_nu} {com(werk_nu)} nu.' + (f" Richtprijs: {euro(werk_nu * d['price'])} exclusief btw ({euro(d['price'])} per computer)." if d['price'] else ''))
    if werk_plan:
        stappen.append(f'Plan {werk_plan} {com(werk_plan)} in voor het komende jaar.' + (f" Richtprijs: {euro(werk_plan * d['price'])} exclusief btw." if d['price'] else ''))
    if srv:
        stappen.append(f"Voor {'de servers' if len(srv) > 1 else 'server'} {', '.join(srv)} maken wij graag een apart plan met u.")
    if per['bij']:
        stappen.append(f"Wij werken {len(per['bij'])} {com(len(per['bij']))} bij, in overleg over het moment.")
    if per['weg']:
        stappen.append(f"Laat ons weten of {', '.join(x['name'] for x in per['weg'][:6])}{' en andere' if len(per['weg']) > 6 else ''} nog in gebruik {'is' if len(per['weg']) == 1 else 'zijn'}.")
    if werk_nu or werk_plan:
        stappen.append('Wij richten de nieuwe computers in en zetten de bestanden over, op een moment dat u uitkomt.')
    for i, t in enumerate(stappen or ['Er is nu niets nodig. Wij houden uw computers in de gaten en laten het weten als er iets verandert.'], 1):
        ruimte(14)
        y0 = p.get_y()
        p.set_fill_color(*CYAAN)
        p.ellipse(20, y0, 6, 6, 'F')
        p.set_xy(20, y0 + 0.2)
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*WIT)
        p.cell(6, 5.6, str(i), align='C')
        p.set_xy(30, y0)
        tekst(t, 10.2, x=30, w=B - 10, h=5.6)
        p.set_y(max(p.get_y(), y0 + 7) + 2)
    ruimte(30)
    p.ln(4)
    y0 = p.get_y()
    p.set_fill_color(*LICHT)
    p.rect(20, y0, B, 22, style='F', round_corners=True, corner_radius=2.5)
    p.set_xy(26, y0 + 4)
    p.set_font('LatoBlack', '', 11)
    p.set_text_color(*NAVY)
    p.cell(B - 12, 5.5, 'Samen doornemen?')
    tel = str(j.get('servicedeskTel') or '')
    p.set_y(y0 + 11)
    tekst(f"Neem contact op met {door.get('name') or 'Justdata'}" + (f" via {door['mail']}" if door.get('mail') else '') + (f" of bel {tel}." if tel else '.'), 9.8, x=26, w=B - 12)
    return bytes(p.output())
