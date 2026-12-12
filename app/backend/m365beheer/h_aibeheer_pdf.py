"""PDF 'AI-gebruik en beleid' voor de klant (bewijs: wat is gevonden, wat is ingesteld en wanneer). Huisstijl zoals de andere rapporten."""
from __future__ import annotations

from datetime import datetime

from .h_rapport import BLAUW, GRIJS, LEI, MAP, NAVY, _nl_datum

KLEUR = {'err': (190, 40, 40), 'warn': (200, 120, 0), 'info': (27, 126, 169), 'ok': (27, 138, 85)}


def _kort(s, n: int) -> str:
    s = str(s or '')
    return s if len(s) <= n else s[:n - 1] + '…'


def maak_pdf(klant: str, st: dict, namen: bool = True) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()

    class Rapport(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'AI-gebruik en beleid {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(16, 16, 16)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B = p.epw

    def kop(t):
        if p.get_y() > p.h - 50:
            p.add_page()
        p.ln(4)
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*NAVY)
        p.cell(0, 8, t, new_x='LMARGIN', new_y='NEXT')
        p.ln(1)

    def tekst(t, stijl='', grootte=10):
        p.set_font('Lato', stijl, grootte)
        p.set_text_color(*LEI)
        p.multi_cell(B, 5.2, t, new_x='LMARGIN', new_y='NEXT')

    def tabel(kolommen, rijen):
        breed = [B * w for _, w in kolommen]
        p.set_font('Lato', 'B', 8.5)
        p.set_fill_color(*NAVY)
        p.set_text_color(255, 255, 255)
        for (t, _), bw in zip(kolommen, breed):
            p.cell(bw, 7, ' ' + t, fill=True)
        p.ln(7)
        for i, r in enumerate(rijen):
            if p.get_y() > p.h - 26:
                p.add_page()
            p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*LEI)
            for v, bw in zip(r, breed):
                p.cell(bw, 6.4, ' ' + _kort(v, int(bw / 1.6)), fill=True)
            p.ln(6.4)

    # kopband
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, p.w, 38, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=p.w - 16 - 57.1, y=12.5, h=13)
    p.set_xy(16, 10)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(255, 255, 255)
    p.cell(0, 9, 'AI-gebruik en beleid')
    p.set_xy(16, 21)
    p.set_font('Lato', '', 12)
    p.cell(0, 7, klant)
    p.set_y(46)

    keuze = st.get('choice') or {}
    niveau = next((l for l in st.get('levels') or [] if l['key'] == st.get('level')), {'label': 'Alleen inzicht', 'text': ''})
    tekst(f'Peildatum: {_nl_datum(nu)}. Dit rapport laat zien welke AI-diensten buiten Microsoft Copilot binnen uw Microsoft 365-omgeving '
          'zijn aangetroffen, welk beleid Justdata heeft ingesteld en wanneer dat is gebeurd.')

    # tegels
    blok = [s for s in st['services'] if s['blocked']]
    gezien = [s for s in st['services'] if s['seen']]
    risk = [a for a in st.get('apps') or [] if a.get('risky') and a.get('enabled')]
    tegels = [('Ingesteld niveau', niveau['label']), ('AI-diensten aangetroffen', str(len(gezien))), ('Geblokkeerd', str(len(blok))), ('Apps met toegang tot gegevens', str(len(risk)))]
    p.ln(3)
    w = (B - 12) / 4
    y = p.get_y()
    for i, (t, v) in enumerate(tegels):
        x = 16 + i * (w + 4)
        p.set_fill_color(*((0, 63, 107) if i == 0 else (238, 245, 250)))
        p.rect(x, y, w, 22, 'F')
        p.set_xy(x + 3, y + 3)
        p.set_font('LatoBlack', '', 10.5 if i == 0 else 17)
        p.set_text_color(*((255, 255, 255) if i == 0 else NAVY))
        p.cell(w - 6, 9, _kort(v, 30))
        p.set_xy(x + 3, y + 13)
        p.set_font('Lato', '', 8)
        p.cell(w - 6, 5, t)
    p.set_y(y + 28)

    kop('Ingesteld beleid')
    if keuze:
        tekst(f"Niveau: {niveau['label']}. {niveau.get('text') or ''}")
        tekst(f"Ingesteld op {keuze.get('at') or '-'}{' door ' + keuze['by'] if keuze.get('by') else ''}.", 'I', 9)
        toeg = [s['name'] for s in st['services'] if s['allowed']]
        if toeg:
            tekst('Toegestaan op verzoek van de organisatie: ' + ', '.join(toeg) + '.')
        tekst(f"Copilot: altijd toegestaan (Microsoft Copilot Chat met zakelijke gegevensbescherming){'; ' + str(st['license'].get('copilot')) + ' Microsoft 365 Copilot-licentie(s)' if (st.get('license') or {}).get('copilot') else ''}.")
        g = st.get('group') or {}
        tekst(f"Uitzonderingen per medewerker (groep '{g.get('name') or 'AI - Uitzondering'}'): {len(g.get('members') or [])} medewerker(s)"
              + (': ' + ', '.join(m['name'] for m in g.get('members') or []) if namen and g.get('members') else '') + '.')
        maatr = []
        if st.get('consent') == 'none':
            maatr.append('Medewerkers kunnen apps geen toegang geven tot bedrijfsgegevens; alleen beheerders kunnen dat.')
        elif st.get('consent') == 'low':
            maatr.append('Medewerkers kunnen alleen apps van geverifieerde uitgevers met beperkte rechten toestaan.')
        if st.get('policy'):
            maatr.append(f"Browserbeleid in Intune actief (Microsoft Edge en Google Chrome): {len(blok)} AI-dienst(en) geblokkeerd.")
        if st.get('indicators'):
            maatr.append(f"Microsoft Defender blokkeert {st['indicators']} AI-domein(en) ook buiten de browser.")
        uitgeschakeld = [a['name'] for a in st.get('apps') or [] if not a.get('enabled')]
        if uitgeschakeld:
            maatr.append('Uitgeschakelde AI-apps in Microsoft Entra: ' + ', '.join(uitgeschakeld) + '.')
        for m in maatr:
            tekst('-  ' + m)
    else:
        tekst('Er is nog geen beleid ingesteld; dit rapport is een nulmeting.')

    kop('AI-diensten')
    tabel([('Dienst', .44), ('Soort', .2), ('Aangetroffen', .18), ('Beleid', .18)],
          [(s['name'], s['kindLabel'].split(' (')[0], ('ja' + (f", {len(s['users'])} gebr." if s['users'] else '') + (f", {s['devices']} pc" if s['devices'] else '')) if s['seen'] else 'nee',
            'geblokkeerd' if s['blocked'] else ('toegestaan' if s['allowed'] else 'niet geblokkeerd')) for s in st['services']])

    if st.get('apps'):
        kop('AI-apps met een koppeling aan Microsoft 365')
        tabel([('App', .3), ('Toegang tot', .36), ('Aanmeldingen (30 d.)', .19), ('Status', .15)],
              [(a['name'], ', '.join(a.get('risky') or a.get('scopes') or [])[:80] or 'aanmelden', str((a.get('signins') or {}).get('count') or 0),
                'aan' if a.get('enabled') else 'uitgeschakeld') for a in st['apps']])
    if st.get('programs'):
        kop('AI-programma\'s op computers')
        tabel([('Programma', .4), ('Versie', .15), ('Computers', .45)],
              [(x['name'], x['version'], (', '.join(x.get('deviceNames') or []) if namen else '') or str(x['devices'])) for x in st['programs']])

    kop('Bevindingen')
    for f in st.get('findings') or []:
        if p.get_y() > p.h - 30:
            p.add_page()
        p.set_fill_color(*KLEUR.get(f['level'], LEI))
        p.rect(16, p.get_y() + 1.2, 2.2, 4.2, 'F')
        p.set_x(21)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        p.multi_cell(B - 5, 5.4, f['title'], new_x='LMARGIN', new_y='NEXT')
        p.set_x(21)
        p.set_font('Lato', '', 9)
        p.multi_cell(B - 5, 4.8, f['text'], new_x='LMARGIN', new_y='NEXT')
        p.ln(1.5)

    hist = list(reversed(keuze.get('history') or []))
    if hist:
        kop('Logboek van wijzigingen')
        for h in hist[:25]:
            if p.get_y() > p.h - 30:
                p.add_page()
            p.set_font('Lato', 'B', 9.5)
            p.set_text_color(*NAVY)
            lv = next((l['label'] for l in st.get('levels') or [] if l['key'] == h.get('level')), h.get('level') or '')
            p.cell(0, 5.6, f"{h.get('at')}  -  {lv}{'  (' + h['by'] + ')' if h.get('by') else ''}", new_x='LMARGIN', new_y='NEXT')
            p.set_font('Lato', '', 8.8)
            p.set_text_color(*LEI)
            for s in h.get('steps') or []:
                p.multi_cell(B, 4.6, '-  ' + s, new_x='LMARGIN', new_y='NEXT')
            for s in h.get('errors') or []:
                p.set_text_color(190, 40, 40)
                p.multi_cell(B, 4.6, '-  Niet gelukt: ' + s, new_x='LMARGIN', new_y='NEXT')
                p.set_text_color(*LEI)
            if h.get('note'):
                p.set_font('Lato', 'I', 8.8)
                p.multi_cell(B, 4.6, h['note'], new_x='LMARGIN', new_y='NEXT')
            p.ln(1.5)

    kop('Wat dit rapport wel en niet laat zien')
    tekst('Zichtbaar: AI-apps die gekoppeld zijn aan Microsoft 365 (en welke gegevens ze mogen lezen), aanmeldingen bij die apps met het '
          'Microsoft-account en AI-programma\'s op computers die door Intune worden beheerd. Niet zichtbaar: welke websites medewerkers '
          'bezoeken en wat zij daar invoeren; daarvoor is Microsoft Defender for Cloud Apps nodig. De blokkade in de browser geldt voor '
          'Microsoft Edge en Google Chrome op beheerde Windows-computers.', '', 9)
    return bytes(p.output())
