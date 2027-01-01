"""Projecten naar de klant (v2.115): voortgangsrapport als PDF, klantcommunicatie en informatie per taak.

- `pr.klant.opties` {projectId}: contactpersonen van de klant (met e-mail), afzender (de ingelogde projectmedewerker), historie van
  de berichten uit dit project en per taak de vastgelegde informatie.
- `pr.rapport` {projectId, phaseId?, intro?, descriptions?, info?}: rapport als PDF in Downloads (voorbeeld, wordt geopend).
  Met phaseId = faserapport (die fase en haar taken, plus de stand van het hele project en de volgende stap); zonder = hele project.
- `pr.bericht` {projectId, kind, to[], cc[], subject, message, progress?, report?: {phaseId|'project', intro, descriptions, info}}:
  e-mail aan de klant vanuit de mailbox van wie het stuurt (Graph sendMail met het app-token, h_mail), optioneel met het rapport als
  bijlage. Vastgelegd in de historie van het project (gedeeld, 'project-werk:<id>' -> 'comm') en als projectnotitie in Autotask.
- `pr.taakinfo` {projectId, taskId, text} en `pr.taakinfo.weg` {projectId, taskId, index}: informatie bij een taak (elke taak van elk
  project). Bewaard in 'project-werk:<id>' -> 'taken' en altijd meegenomen in de projectdocumentatie in IT Glue (h_projectwerk.voor_doc,
  document 'Verzamelde informatie en metingen'); opslaan plant het bijwerken van IT Glue in (h_documentatie.plan).
Geen klant- of persoonsnamen in deze code (openbare bouwrepo).
"""
from __future__ import annotations

import base64
import html
import logging
import re
from datetime import datetime
from pathlib import Path

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')

SOORTEN = {
    'voortgang': 'Voortgang',
    'fase': 'Fase afgerond',
    'planning': 'Planning en afspraken',
    'vraag': 'Vraag aan de klant',
    'oplevering': 'Oplevering',
    'audit': 'Auditdossier',
    'labels': 'Gevoeligheidslabels',
    'labels-mw': 'Instructie medewerkers',
    'uitleg': 'Uitleg nieuwe maatregelen',
    'afspraak': 'Uitnodiging afspraak',
    'netwerk-ontwerp': 'Netwerkontwerp',
    'netwerk': 'Netwerkdocument',
    'vrij': 'Bericht',
}
BEZIG = re.compile(r'in progress|bezig|in behandeling|started|gestart', re.I)
ADRES = re.compile(r'^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$', re.I)


# ---------------------------------------------------------------- gegevens (los van Autotask te vervangen in de testmodus)
def _contacten(company_id) -> list[dict]:
    from . import h_autotask as A
    if company_id in (None, ''):
        return []
    at = A._at()
    r = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': int(company_id)}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                 ['id', 'firstName', 'lastName', 'emailAddress', 'title', 'primaryContact'], 500)
    uit = [{'id': x['id'], 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(), 'email': str(x.get('emailAddress') or '').strip(),
            'title': x.get('title') or '', 'primary': bool(x.get('primaryContact'))} for x in r]
    return sorted([x for x in uit if x['email']], key=lambda x: (not x['primary'], x['name'].lower()))


def _ik(c: Ctx) -> dict:
    from . import h_autotask as A
    from .h_mail import afzender
    naam = ''
    try:
        naam = A._ik(A._at()).get('name') or ''
    except Exception:  # noqa: BLE001 - naam is alleen voor de ondertekening
        pass
    mail = afzender(c.staat)
    return {'name': naam or mail.split('@')[0].replace('.', ' ').title(), 'mail': mail}


def _verstuur(van: str, aan: list[str], onderwerp: str, inhoud: str, cc: list[str], bijlagen: list[dict]) -> None:
    from .h_mail import verstuur
    verstuur(van, aan, onderwerp, inhoud, cc=cc, antwoord=van, bijlagen=bijlagen)


def _openen(pad: Path) -> None:
    from .h_rapport import _openen as o
    o(pad)


def _justdata() -> dict:
    try:
        from .h_contractdocs import instellingen
        return instellingen()
    except Exception:  # noqa: BLE001
        from .h_contractdocs import STANDAARD_J
        return dict(STANDAARD_J)


# ---------------------------------------------------------------- voortgang berekenen (zelfde regels als het scherm)
def _taakstand(t: dict) -> str:
    if t.get('done'):
        return 'af'
    if BEZIG.search(str(t.get('status') or '')) or float(t.get('worked') or 0) > 0:
        return 'bezig'
    if t.get('late'):
        return 'laat'
    return 'open'


def voortgang(d: dict) -> dict:
    """{'pct', 'done', 'total', 'phases': [{id, title, end, done, total, busy, late, pct, state}], 'next'}"""
    taken = d.get('tasks') or []
    fasen = []
    lijst = list(d.get('phases') or [])
    if any(not t.get('phaseId') or not any(f['id'] == t.get('phaseId') for f in lijst) for t in taken):
        lijst.append({'id': None, 'title': 'Overige taken', 'end': ''})
    for f in lijst:
        tk = [t for t in taken if (t.get('phaseId') == f['id']) or (f['id'] is None and not any(x['id'] == t.get('phaseId') for x in d.get('phases') or []))]
        if not tk:
            continue
        st = [_taakstand(t) for t in tk]
        af = st.count('af')
        staat = 'af' if af == len(tk) else 'bezig' if af or 'bezig' in st else 'open'
        fasen.append({'id': f['id'], 'title': f.get('title') or '', 'end': f.get('end') or '', 'done': af, 'total': len(tk), 'busy': st.count('bezig'),
                      'late': st.count('laat'), 'pct': round(af * 100 / len(tk)), 'state': staat})
    af = sum(1 for t in taken if t.get('done'))
    volgende = next((f for f in fasen if f['state'] != 'af'), None)
    return {'pct': round(af * 100 / len(taken)) if taken else 0, 'done': af, 'total': len(taken), 'phases': fasen, 'next': volgende}


def _datum(s: str) -> str:
    return '-'.join(reversed(str(s)[:10].split('-'))) if s else ''


MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']


def _lang(s: str) -> str:
    try:
        d = datetime.strptime(str(s)[:10], '%Y-%m-%d')
    except ValueError:
        return ''
    return f'{d.day} {MAANDEN[d.month - 1]} {d.year}'


# ---------------------------------------------------------------- PDF
def maak_pdf(d: dict, fase_id, intro: str, door: dict, omschrijving: bool, info: dict | None, inricht: dict | None = None,
             auditd: dict | None = None) -> tuple[bytes, str]:
    """Rapport als PDF. fase_id None = hele project. info = {taskId: [{text, by, at}]} als die mee moet."""
    from fpdf import FPDF

    from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY
    groen, oranje, licht, rand = (27, 138, 85), (200, 120, 0), (244, 247, 250), (214, 222, 232)
    p_ = d['project']
    v = voortgang(d)
    fase = next((f for f in v['phases'] if str(f['id']) == str(fase_id)), None) if fase_id not in (None, '', 'project') else None
    j = _justdata()
    L, R = 16, 194
    W = R - L
    titel = (f"Faserapportage: {fase['title']}" if fase else 'Voortgangsrapportage')
    klant = p_.get('company') or ''

    class Pdf(FPDF):
        def header(self):
            if self.page_no() == 1:
                return
            self.image(str(MAP / 'logo.png'), x=L, y=9, h=8)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.set_xy(90, 10)
            self.cell(R - 90, 4, f"{p_.get('name') or ''}  ·  {klant}", align='R')
            self.set_draw_color(*CYAAN)
            self.set_line_width(0.6)
            self.line(L, 20, L + 30, 20)
            self.set_draw_color(*rand)
            self.set_line_width(0.2)
            self.line(L + 30, 20, R, 20)
            self.set_y(26)

        def footer(self):
            self.set_y(-14)
            self.set_draw_color(*rand)
            self.line(L, self.get_y() - 2, R, self.get_y() - 2)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            adres = ', '.join(x for x in (str(j.get('adres') or ''), f"{j.get('postcode') or ''} {j.get('plaats') or ''}".strip()) if x.strip())
            self.cell(W * 0.75, 4, '  ·  '.join(x for x in (str(j.get('handelsnaam') or j.get('naam') or 'Justdata'), adres, str(j.get('website') or '')) if x))
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(L, 26, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f"{titel} - {p_.get('name') or ''}")
    p.set_author(str(j.get('naam') or 'Justdata'))
    p.add_page()

    def ruimte(n: float) -> None:
        if p.get_y() + n > p.h - 22:
            p.add_page()

    def kop(t: str) -> None:
        ruimte(22)
        p.ln(3)
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*NAVY)
        p.set_x(L)
        p.cell(W, 7, t, new_x='LMARGIN', new_y='NEXT')
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.7)
        p.line(L, p.get_y() + 0.5, L + 14, p.get_y() + 0.5)
        p.set_line_width(0.2)
        p.ln(3.5)

    def chip(x: float, y: float, tekst: str, kleur) -> float:
        p.set_font('Lato', 'B', 7.5)
        bw = p.get_string_width(tekst) + 5
        p.set_fill_color(*kleur)
        p.rect(x, y, bw, 5, style='F', round_corners=True, corner_radius=1.4)
        p.set_text_color(255, 255, 255)
        p.set_xy(x, y)
        p.cell(bw, 5, tekst, align='C')
        return bw

    def balk(x: float, y: float, w: float, pct: int, kleur) -> None:
        p.set_fill_color(228, 234, 240)
        p.rect(x, y, w, 2.6, style='F', round_corners=True, corner_radius=1.3)
        if pct > 0:
            p.set_fill_color(*kleur)
            p.rect(x, y, max(2.6, w * pct / 100), 2.6, style='F', round_corners=True, corner_radius=1.3)

    STAND = {'af': ('Afgerond', groen), 'bezig': ('Bezig', BLAUW), 'laat': ('Loopt uit', oranje), 'open': ('Gepland', GRIJS)}
    FSTAND = {'af': ('Afgerond', groen), 'bezig': ('Bezig', BLAUW), 'open': ('Gepland', GRIJS)}

    # voorblad-kop
    p.image(str(MAP / 'logo.png'), x=L, y=12, h=11)
    p.set_font('Lato', '', 8.5)
    p.set_text_color(*GRIJS)
    p.set_xy(100, 14)
    p.cell(R - 100, 4, f'{_lang(datetime.now().strftime("%Y-%m-%d"))}', align='R')
    p.set_xy(100, 18)
    p.cell(R - 100, 4, f"Project {p_.get('number') or ''}".strip(), align='R')
    p.set_y(34)
    p.set_font('Lato', 'B', 9)
    p.set_text_color(*CYAAN)
    p.cell(W, 5, ('FASE AFGEROND' if fase and fase['state'] == 'af' else 'FASERAPPORTAGE' if fase else 'VOORTGANGSRAPPORTAGE'), new_x='LMARGIN', new_y='NEXT')
    p.set_font('LatoBlack', '', 21)
    p.set_text_color(*NAVY)
    p.multi_cell(W, 9.5, fase['title'] if fase else (p_.get('name') or ''), new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 10.5)
    p.set_text_color(*LEI)
    p.multi_cell(W, 5.5, f"{p_.get('name') or ''}  ·  {klant}" if fase else klant, new_x='LMARGIN', new_y='NEXT')
    p.ln(5)

    # tegels
    fasen_af = sum(1 for f in v['phases'] if f['state'] == 'af')
    tegels = [('Project gereed', f"{v['pct']}%", f"{v['done']} van {v['total']} taken"),
              ('Fasen afgerond', f"{fasen_af}/{len(v['phases'])}", 'fasen volledig klaar'),
              (('Deze fase' if fase else 'Nu bezig'), (f"{fase['pct']}%" if fase else str(sum(f['busy'] for f in v['phases']))),
               (f"{fase['done']} van {fase['total']} taken" if fase else 'taken in uitvoering')),
              ('Geplande oplevering', _datum(p_.get('end')) or '-', 'volgens de planning')]
    tw = (W - 3 * 4) / 4
    y0 = p.get_y()
    for i, (lab, waarde, sub) in enumerate(tegels):
        x = L + i * (tw + 4)
        p.set_fill_color(*licht)
        p.set_draw_color(*rand)
        p.rect(x, y0, tw, 24, style='DF', round_corners=True, corner_radius=2)
        p.set_fill_color(*CYAAN)
        p.rect(x, y0 + 3, 1.2, 18, style='F')
        p.set_xy(x + 5, y0 + 3)
        p.set_font('Lato', '', 7.8)
        p.set_text_color(*GRIJS)
        p.cell(tw - 7, 4, lab)
        p.set_xy(x + 5, y0 + 8)
        p.set_font('LatoBlack', '', 16)
        p.set_text_color(*NAVY)
        p.cell(tw - 7, 8, waarde)
        p.set_xy(x + 5, y0 + 17)
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*LEI)
        p.cell(tw - 7, 4, sub)
    p.set_y(y0 + 29)
    balk(L, p.get_y(), W, v['pct'], groen if v['pct'] == 100 else CYAAN)
    p.ln(7)

    if intro.strip():
        p.set_font('Lato', '', 10)
        p.set_text_color(*LEI)
        y = p.get_y()
        p.set_x(L + 5)
        p.multi_cell(W - 6, 5.4, intro.strip(), new_x='LMARGIN', new_y='NEXT')
        p.set_fill_color(*CYAAN)
        p.rect(L, y, 1.2, p.get_y() - y, style='F')
        p.ln(3)

    # voortgang per fase
    kop('Voortgang per fase')
    for f in v['phases']:
        ruimte(13)
        y = p.get_y()
        if fase and f['id'] == fase['id']:
            p.set_fill_color(230, 244, 251)
            p.rect(L - 2, y - 1.5, W + 4, 12, style='F', round_corners=True, corner_radius=1.5)
        p.set_xy(L, y)
        p.set_font('Lato', 'B', 9.8)
        p.set_text_color(*NAVY)
        p.cell(86, 5, f['title'][:70])
        lab, kl = FSTAND[f['state']]
        chip(L + 88, y, lab, kl)
        balk(L + 112, y + 1.2, 44, f['pct'], groen if f['state'] == 'af' else CYAAN)
        p.set_xy(L + 158, y)
        p.set_font('Lato', 'B', 9.5)
        p.set_text_color(*NAVY)
        p.cell(W - 158, 5, f"{f['pct']}%", align='R')
        p.set_xy(L, y + 5.2)
        p.set_font('Lato', '', 8)
        p.set_text_color(*GRIJS)
        p.cell(W, 4, f"{f['done']} van {f['total']} taken afgerond" + (f" · {f['busy']} bezig" if f['busy'] else '')
               + (f" · gepland klaar {_datum(f['end'])}" if f['end'] and f['state'] != 'af' else ''))
        p.set_y(y + 12)

    if inricht and inricht['items'] and not fase:
        kop('Wat er voor u is ingericht')
        p.set_font('Lato', '', 9.6)
        p.set_text_color(*LEI)
        p.multi_cell(W, 5.2, 'Per onderdeel leest u wat het voor uw organisatie doet en wat uw medewerkers ervan merken.'
                     + (' ' + ', '.join(f'{a.lower()}: {b}' for a, b in inricht['numbers']).capitalize() + '.' if inricht['numbers'] else ''), new_x='LMARGIN', new_y='NEXT')
        p.ln(2)
        for x in inricht['items']:
            lab, kl = {'klaar': ('Klaar', groen), 'deels': ('Bezig', BLAUW)}.get(x['state'], ('Gepland', GRIJS))
            merkt = f"Wat merkt u ervan: {x['notice'][:1].lower() + x['notice'][1:]}"
            p.set_font('Lato', '', 9)
            ruimte(8 + sum(len(p.multi_cell(W - 24, 4.6, r, dry_run=True, output='LINES')) * 4.6 for r in (x['what'], merkt)))
            y = p.get_y()
            chip(L, y + 0.3, lab, kl)
            p.set_xy(L + 24, y)
            p.set_font('Lato', 'B', 10)
            p.set_text_color(*NAVY)
            p.multi_cell(W - 24, 5.2, x['title'], new_x='LEFT', new_y='NEXT')
            p.set_font('Lato', '', 9)
            p.set_text_color(*LEI)
            p.multi_cell(W - 24, 4.6, x['what'], align='L', new_x='LEFT', new_y='NEXT')
            p.set_text_color(*GRIJS)
            p.multi_cell(W - 24, 4.6, merkt, align='L', new_x='LMARGIN', new_y='NEXT')
            p.set_draw_color(*rand)
            p.line(L + 24, p.get_y() + 1.3, R, p.get_y() + 1.3)
            p.ln(3)

    # v2.143: stand per onderdeel van NIS2 / NEN 7510 (voortgangs- en faserapport)
    if auditd:
        kop(f"Stand {auditd['name'].replace('-dossier', '')} per onderdeel")
        p.set_font('Lato', '', 9.2)
        p.set_text_color(*LEI)
        m_ = auditd.get('measurement')
        p.multi_cell(W, 4.8, f"{auditd['complete']} van de {auditd['total']} onderdelen zijn volledig ingericht en onderbouwd."
                     + (f" De laatste technische meting ({m_['at'][:10]}) geeft een score van {m_['score']}%." if m_ else ''), new_x='LMARGIN', new_y='NEXT')
        p.ln(2)
        AST = {'compleet': ('Compleet', groen), 'deels': ('Bezig', BLAUW), 'leeg': ('Nog te doen', GRIJS)}
        for x in auditd['parts']:
            ruimte(8)
            y = p.get_y()
            lab, kl = AST[x['state']]
            chip(L, y + 0.4, lab, kl)
            p.set_xy(L + 26, y)
            p.set_font('Lato', 'B', 9.2)
            p.set_text_color(*LEI)
            p.cell(W - 80, 5.8, x['title'])
            balk(R - 50, y + 1.6, 36, x['pct'], groen if x['state'] == 'compleet' else BLAUW)
            p.set_xy(R - 12, y)
            p.set_font('Lato', 'B', 8.6)
            p.set_text_color(*NAVY)
            p.cell(12, 5.8, f"{x['pct']}%", align='R', new_x='LMARGIN', new_y='NEXT')
            p.ln(0.8)

    # taken van de fase (of alle fasen)
    def taken_van(f: dict) -> None:
        tk = [t for t in d['tasks'] if (t.get('phaseId') == f['id']) or (f['id'] is None and not any(x['id'] == t.get('phaseId') for x in d['phases']))]
        kop(f"{'Wat er is gedaan' if fase else f['title']}" + (f": {f['title']}" if fase else ''))
        for t in sorted(tk, key=lambda t: (not t.get('done'), t.get('completed') or t.get('end') or '9999', t['title'].lower())):
            st = _taakstand(t)
            regels = []
            if omschrijving and t.get('description'):
                regels.append(re.sub(r'\s+', ' ', t['description'])[:420])
            for x in (info or {}).get(str(t['id'])) or []:
                regels.append(f"Vastgelegd: {re.sub(r'\s+', ' ', str(x.get('text') or ''))[:420]}")
            p.set_font('Lato', '', 8.4)
            hoogte = 6 + sum(len(p.multi_cell(W - 52, 4.2, r, dry_run=True, output='LINES')) * 4.2 for r in regels)
            ruimte(hoogte + 2)
            y = p.get_y()
            lab, kl = STAND[st]
            chip(L, y + 0.3, lab, kl)
            p.set_xy(L + 24, y)
            p.set_font('Lato', 'B', 9.6)
            p.set_text_color(*LEI)
            p.multi_cell(W - 52, 5.2, t['title'], new_x='LMARGIN', new_y='NEXT')
            p.set_xy(R - 26, y)
            p.set_font('Lato', '', 8)
            p.set_text_color(*GRIJS)
            p.cell(26, 5.2, (_datum(t.get('completed')) if st == 'af' else (f"tot {_datum(t.get('end'))}" if t.get('end') else '')), align='R')
            p.set_y(max(p.get_y(), y + 5.6))
            for r in regels:
                p.set_x(L + 24)
                p.set_font('Lato', 'I' if r.startswith('Vastgelegd:') else '', 8.4)
                p.set_text_color(*GRIJS)
                p.multi_cell(W - 52, 4.2, r, new_x='LMARGIN', new_y='NEXT')
            p.set_draw_color(*rand)
            p.line(L + 24, p.get_y() + 1.2, R, p.get_y() + 1.2)
            p.ln(2.6)

    for f in ([fase] if fase else v['phases']):
        taken_van(f)

    # volgende stap
    volg = next((f for f in v['phases'] if f['state'] != 'af' and (not fase or f['id'] != fase['id'])), None)
    if volg:
        kop('Volgende stap')
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*NAVY)
        p.multi_cell(W, 5.4, volg['title'] + (f"  (gepland klaar {_datum(volg['end'])})" if volg['end'] else ''), new_x='LMARGIN', new_y='NEXT')
        p.ln(1)
        open_ = [t for t in d['tasks'] if t.get('phaseId') == volg['id'] and not t.get('done')][:12]
        for t in open_:
            ruimte(6)
            p.set_x(L + 2)
            p.set_fill_color(*CYAAN)
            p.ellipse(L + 2, p.get_y() + 1.8, 1.6, 1.6, style='F')
            p.set_x(L + 6)
            p.set_font('Lato', '', 9.2)
            p.set_text_color(*LEI)
            p.multi_cell(W - 6, 5, t['title'], new_x='LMARGIN', new_y='NEXT')
    elif v['pct'] == 100:
        kop('Afronding')
        p.set_font('Lato', '', 10)
        p.set_text_color(*LEI)
        p.multi_cell(W, 5.4, 'Alle fasen van dit project zijn afgerond. Wij nemen contact met u op voor de oplevering en de overdracht aan onze servicedesk.',
                     new_x='LMARGIN', new_y='NEXT')

    # contact
    ruimte(30)
    p.ln(6)
    y = p.get_y()
    p.set_fill_color(*licht)
    p.set_draw_color(*rand)
    p.rect(L, y, W, 22, style='DF', round_corners=True, corner_radius=2)
    p.set_xy(L + 6, y + 4)
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*NAVY)
    p.cell(W - 12, 5, 'Vragen over dit project?')
    p.set_xy(L + 6, y + 10)
    p.set_font('Lato', '', 9)
    p.set_text_color(*LEI)
    tel = str(j.get('servicedeskTel') or '')
    p.multi_cell(W - 12, 4.8, f"Neem contact op met {door.get('name') or 'uw projectleider'}" + (f" ({door['mail']})" if door.get('mail') else '')
                 + (f" of bel {tel}." if tel else '.'), new_x='LMARGIN', new_y='NEXT')

    veilig = lambda s: re.sub(r'[^\w\- ]+', '', str(s or '')).strip().replace(' ', '-')[:50] or 'project'  # noqa: E731
    naam = f"{'Faserapport' if fase else 'Voortgangsrapport'}-{veilig(klant)}-{veilig(fase['title'] if fase else p_.get('name'))}-{datetime.now():%Y-%m-%d}.pdf"
    return bytes(p.output()), naam


# ---------------------------------------------------------------- e-mail
def _mail_html(d: dict, onderwerp: str, bericht: str, door: dict, met_voortgang: bool, bijlage: str) -> str:
    from .h_mail import DONKER, KLEUR, LEI
    e = html.escape
    v = voortgang(d)
    j = _justdata()
    alinea = ''.join(f'<p style="margin:0 0 12px;color:{LEI};font-size:14px;line-height:1.55">{"<br>".join(e(r) for r in blok.splitlines())}</p>'
                     for blok in re.split(r'\n\s*\n', bericht.strip()) if blok.strip())
    rijen = ''
    if met_voortgang and v['phases']:
        for f in v['phases']:
            kleur = '#1b8a55' if f['state'] == 'af' else '#00aeef'
            staat = 'Afgerond' if f['state'] == 'af' else 'Bezig' if f['state'] == 'bezig' else 'Gepland'
            rijen += (f'<tr><td style="padding:7px 10px 7px 0;color:{LEI};font-size:13px;vertical-align:middle">{e(f["title"])}</td>'
                      f'<td style="padding:7px 10px;color:#6b7785;font-size:12px;white-space:nowrap">{staat}</td>'
                      f'<td style="padding:7px 0;width:140px"><table role="presentation" width="140" cellpadding="0" cellspacing="0" style="background:#e4eaf0;border-radius:4px">'
                      f'<tr><td style="background:{kleur};height:8px;width:{max(1, f["pct"])}%;border-radius:4px;font-size:0;line-height:0">&nbsp;</td>'
                      f'<td style="font-size:0;line-height:0">&nbsp;</td></tr></table></td>'
                      f'<td style="padding:7px 0 7px 10px;color:{DONKER};font-size:13px;font-weight:bold;text-align:right">{f["pct"]}%</td></tr>')
        rijen = (f'<p style="margin:18px 0 6px;color:{DONKER};font-size:15px;font-weight:bold">Stand van het project: {v["pct"]}% gereed</p>'
                 f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e4eaf0">{rijen}</table>')
    bij = (f'<p style="margin:16px 0 0;padding:10px 14px;background:#f2f6f9;border-left:3px solid {KLEUR};color:{LEI};font-size:13px">'
           f'Bijgevoegd: <b>{e(bijlage)}</b></p>') if bijlage else ''
    tel = str(j.get('servicedeskTel') or '')
    onder = (f'<p style="margin:22px 0 0;color:{LEI};font-size:14px;line-height:1.5">Met vriendelijke groet,<br><b>{e(door.get("name") or "")}</b><br>'
             f'{e(str(j.get("handelsnaam") or j.get("naam") or "Justdata"))}'
             f'{"<br>" + e(door["mail"]) if door.get("mail") else ""}{"<br>" + e(tel) if tel else ""}</p>')
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(onderwerp)}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:24px 12px"><table role="presentation" width="620" cellpadding="0" cellspacing="0" '
            f'style="max-width:620px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:{KLEUR};padding:18px 24px;color:#ffffff;font-size:20px;font-weight:bold;letter-spacing:.3px">Justdata'
            f'<span style="float:right;font-size:12px;font-weight:normal;opacity:.85;padding-top:5px">{e(d["project"].get("name") or "")}</span></td></tr>'
            f'<tr><td style="padding:24px"><h1 style="margin:0 0 14px;font-size:19px;color:{DONKER}">{e(onderwerp)}</h1>{alinea}{rijen}{bij}{onder}</td></tr>'
            f'</table></td></tr></table></body></html>')


# ---------------------------------------------------------------- opslag
def _lees(pid: int, vers: bool = False) -> dict:
    from .h_projectwerk import lees
    d = lees(pid, vers)
    d.setdefault('comm', [])
    d.setdefault('taken', {})
    return d


def _wijzig(pid: int, fn):
    """Als h_projectwerk.wijzig, met de lijsten voor berichten en taakinformatie erbij."""
    from .h_projectwerk import wijzig

    def doe(d):
        d.setdefault('comm', [])
        d.setdefault('taken', {})
        return fn(d)
    return wijzig(pid, doe)


def _project(c: Ctx, pid: int) -> dict:
    return API['pr.project'](c, {'id': pid})


# ---------------------------------------------------------------- API
@api('pr.klant.opties')
def pr_klant_opties(c: Ctx, b: dict) -> dict:
    """{projectId, companyId?}: contactpersonen, afzender, historie en vastgelegde taakinformatie."""
    _zet_auth(c)
    pid = int(b['projectId'])
    d = _lees(pid)
    try:
        contacten = _contacten(b.get('companyId'))
    except ApiFout as e:
        log.info('Contactpersonen project %s: %s', pid, e)
        contacten = []
    return {'contacts': contacten, 'me': _ik(c), 'history': list(reversed(d['comm'][-100:])), 'taskInfo': d['taken'], 'kinds': SOORTEN}


def ingericht(c: Ctx, pid: int, d: dict) -> dict | None:
    """Bij een Intune- of UniFi-project: wat er bij de klant is ingericht, in klanttaal (met 'kind')."""
    from .h_projectwerk import soort_van
    soort = soort_van(_lees(pid), d['project'].get('name') or '', d['tasks'])
    if soort == 'intune':
        from .h_projecttemplates_intune import onderdelen
    elif soort == 'unifi':
        from .h_projecttemplates_unifi import onderdelen
    else:
        return None
    return {**onderdelen(c, d), 'kind': soort}


def _rapport(c: Ctx, pid: int, r: dict, door: dict) -> tuple[bytes, str]:
    d = _project(c, pid)
    info = _lees(pid)['taken'] if r.get('info') else None
    fase = r.get('phaseId')
    auditd = None
    try:   # v2.143: stand per NIS2/NEN-onderdeel in het rapport
        from .h_projectkompas import audit_voor
        a = audit_voor(c, pid)
        auditd = a[1] if a else None
    except Exception as e:  # noqa: BLE001
        log.info('Auditstand in rapport: %s', e)
    return maak_pdf(d, None if fase in (None, '', 'project') else fase, str(r.get('intro') or ''), door, bool(r.get('descriptions')), info,
                    ingericht(c, pid, d) if fase in (None, '', 'project') else None, auditd)


@api('pr.rapport')
def pr_rapport(c: Ctx, b: dict) -> dict:
    """Voorbeeld: rapport als PDF in Downloads en openen."""
    _zet_auth(c)
    pid = int(b['projectId'])
    data, naam = _rapport(c, pid, b, _ik(c))
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    pad = map_ / naam
    n = 2
    while pad.exists():
        pad = map_ / naam.replace('.pdf', f'-{n}.pdf')
        n += 1
    pad.write_bytes(data)
    _openen(pad)
    c.L(f'Projectrapport opgeslagen: {pad.name}')
    return {'path': str(pad), 'name': pad.name}


@api('pr.bericht')
def pr_bericht(c: Ctx, b: dict) -> dict:
    """E-mail aan de klant vanuit dit project (mailbox van wie het stuurt), optioneel met het rapport als PDF."""
    _zet_auth(c)
    pid = int(b['projectId'])
    aan = [str(x).strip() for x in (b.get('to') or []) if ADRES.match(str(x).strip())]
    cc = [str(x).strip() for x in (b.get('cc') or []) if ADRES.match(str(x).strip())]
    onderwerp = str(b.get('subject') or '').strip()[:240]
    bericht = str(b.get('message') or '').strip()[:12000]
    soort = str(b.get('kind') or 'vrij')
    if not aan:
        raise ApiFout('Kies minstens één ontvanger met een geldig e-mailadres.')
    if len(onderwerp) < 3 or len(bericht) < 10:
        raise ApiFout('Vul een onderwerp en een bericht in.')
    door = _ik(c)
    if not door.get('mail'):
        raise ApiFout('Je e-mailadres is niet bekend (log opnieuw in).')
    d = _project(c, pid)
    bijlagen, bijlage = [], ''
    rap = b.get('report') or None
    opl = None
    if rap and rap.get('phaseId') == 'oplevering':   # v2.116: opleveringsdocument
        from . import h_oplevering as OPL
        data, bijlage, opl = OPL.pdf_voor(c, pid, rap, door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    elif rap and rap.get('phaseId') == 'audit':   # v2.143: auditdossier
        from .h_projectkompas import audit_voor, maak_pdf as audit_pdf
        a = audit_voor(c, pid)
        if not a:
            raise ApiFout('Dit project heeft geen auditdossier.')
        data, bijlage = audit_pdf(a[0], a[1], door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    elif rap and str(rap.get('phaseId') or '').startswith('labels-'):   # v2.143: labelplan of instructie medewerkers
        from .h_labelplan import pdf_voor
        data, bijlage = pdf_voor(c, pid, 'medewerkers' if rap['phaseId'] == 'labels-medewerkers' else 'klant', door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    elif rap and rap.get('phaseId') in ('netwerk', 'netwerk-ontwerp'):   # v2.143: UniFi-netwerkdocument of netwerkontwerp
        from .h_projecttemplates_unifi import pdf_voor as netwerk_pdf
        data, bijlage = netwerk_pdf(c, pid, rap['phaseId'], door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    elif rap and rap.get('phaseId') == 'uitleg':   # v2.143: uitleg per onderdeel voor de klant of de medewerkers
        from .h_uitleg import pdf_voor as uitleg_pdf
        data, bijlage = uitleg_pdf(c, pid, rap.get('keys') or [], 'klant' if rap.get('audience') == 'klant' else 'medewerkers', door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    elif rap:
        data, bijlage = _rapport(c, pid, rap, door)
        bijlagen.append({'name': bijlage, 'type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')})
    inhoud = _mail_html(d, onderwerp, bericht, door, bool(b.get('progress', True)), bijlage)
    _verstuur(door['mail'], aan, onderwerp, inhoud, cc, bijlagen)
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    fase = rap.get('phaseId') if rap else None
    item = {'at': nu, 'by': door.get('name') or door['mail'], 'from': door['mail'], 'kind': soort, 'to': aan, 'cc': cc, 'subject': onderwerp,
            'message': bericht[:4000], 'report': bijlage, 'network': fase if fase in ('netwerk', 'netwerk-ontwerp') else None, 'phaseId': fase if fase not in ('', 'project', 'oplevering', 'audit', 'uitleg', 'netwerk', 'netwerk-ontwerp') and not str(fase or '').startswith('labels-') else None, 'pct': voortgang(d)['pct'],
            'delivery': bool(opl)}

    def historie(st):
        st['comm'] = (st['comm'] + [item])[-200:]
        if fase == 'labels-medewerkers' and st.get('labels'):   # v2.143: instructie verstuurd = medewerkers geïnstrueerd
            st['labels']['status'] = 'geinstrueerd'
        if fase == 'uitleg':   # v2.143: per onderdeel onthouden dat de uitleg verstuurd is
            from .h_uitleg import markeer
            markeer(st, [str(k) for k in rap.get('keys') or []], door, aan, rap.get('audience') or 'medewerkers')
    try:
        _wijzig(pid, historie)
    except Exception as e:  # noqa: BLE001 - de mail is al weg: nooit een fout, anders stuurt iemand hem nog een keer
        log.info('Klantbericht project %s in de historie: %s', pid, str(e)[:160])
        c.L('FOUT: de e-mail is verstuurd, maar staat niet in de projecthistorie (SharePoint gaf geen antwoord). Stuur hem niet opnieuw.')
    try:   # ook in Autotask, zodat het in het project terug te vinden is
        API['pr.notitie'](c, {'projectId': pid, 'title': f'E-mail aan klant: {onderwerp}'[:250],
                              'text': f"Aan: {', '.join(aan)}{(' · cc: ' + ', '.join(cc)) if cc else ''}\nVan: {door['mail']}"
                                      f"{chr(10) + 'Bijlage: ' + bijlage if bijlage else ''}\n\n{bericht}"[:3200]})
    except Exception as e:  # noqa: BLE001 - de mail is verstuurd; de notitie is extra
        log.info('Projectnotitie bij klantbericht niet gelukt: %s', e)
    if opl:
        from . import h_oplevering as OPL
        OPL.na_versturen(c, pid, d, data, bijlage, opl, item)
    c.L(f"Klantbericht verstuurd ({SOORTEN.get(soort, soort)}): {onderwerp} aan {', '.join(aan)}{' met rapport' if bijlage else ''}.")
    return {'sent': item}


@api('pr.taakinfo')
def pr_taakinfo(c: Ctx, b: dict) -> dict:
    """Informatie bij een taak vastleggen; gaat met de projectdocumentatie naar IT Glue."""
    _zet_auth(c)
    pid, tid = int(b['projectId']), str(int(b['taskId']))
    tekst = str(b.get('text') or '').strip()[:6000]
    if len(tekst) < 3:
        raise ApiFout('Schrijf op wat je wilt vastleggen.')
    door = _ik(c)
    regel = {'text': tekst, 'by': door.get('name') or door.get('mail') or '', 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}

    def doe(d):
        d['taken'][tid] = ((d['taken'].get(tid) or []) + [regel])[-50:]
        return d['taken'][tid]
    items = _wijzig(pid, doe)
    c.L(f'Project {pid}: informatie vastgelegd bij taak {tid}.')
    _itglue(pid)
    return {'items': items}


@api('pr.taakinfo.weg')
def pr_taakinfo_weg(c: Ctx, b: dict) -> dict:
    """{projectId, taskId, index, text?}: text = wat er op die regel stond; een collega kan de lijst intussen hebben gewijzigd."""
    _zet_auth(c)
    pid, tid, i = int(b['projectId']), str(int(b['taskId'])), int(b['index'])

    def doe(d):
        lijst = d['taken'].get(tid) or []
        if not 0 <= i < len(lijst) or (b.get('text') is not None and lijst[i].get('text') != b['text']):
            raise ApiFout('Deze regel is intussen gewijzigd of al weg. Open de informatie bij de taak opnieuw.')
        lijst.pop(i)
        d['taken'][tid] = lijst
        return lijst
    items = _wijzig(pid, doe)
    _itglue(pid)
    return {'items': items}


def _itglue(pid: int) -> None:
    try:
        from .h_documentatie import plan
        plan(pid, 'informatie bij een taak')
    except Exception:  # noqa: BLE001 - documentatie mag opslaan nooit hinderen
        pass
