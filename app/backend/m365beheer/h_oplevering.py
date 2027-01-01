"""Opleveringsdocument (v2.116): na het afronden van een project (alle fasen en taken af) een compleet, zakelijk document voor de klant.

- `pr.oplevering.concept` {projectId, fresh?}: teksten per hoofdstuk. Eerst wat eerder is opgeslagen; anders (of met fresh) opgesteld
  door de AI uit alle projectgegevens (project, aanlevering van sales, fasen, taken met omschrijving en tijdregels, notities, informatie bij
  taken, verzamelde lijsten en metingen, documenten in IT Glue). Zonder AI een degelijk sjabloon uit dezelfde gegevens. De medewerker past
  de teksten aan in de app (`pr.oplevering.opslaan`); bewaard in 'project-werk:<id>' -> 'oplevering'.
- `pr.oplevering.pdf` {projectId, texts?}: voorbeeld in Downloads (geopend).
- Versturen gaat via `pr.bericht` met report {phaseId: 'oplevering'} (mail vanuit de eigen mailbox, PDF als bijlage, historie + projectnotitie).
  Daarna (`na_versturen`, achtergrond): het document komt in IT Glue in 8. Projectdocumentatie / <project> ('Opleveringsdocument' met de
  samenvatting en de PDF als bijlage) en het project krijgt 'opgeleverd' {at, by, to} in de projectstand.
Hoofdstukken: managementsamenvatting, aanleiding en doel, wat is opgeleverd, uitvoering per fase (uit Autotask), technisch overzicht,
wat verandert er voor uw medewerkers, beheer en ondersteuning (met servicedeskgegevens), documentatie, aandachtspunten en aanbevelingen,
afspraken na oplevering, overdracht en acceptatie (handtekeningen). Geen klant- of persoonsnamen in deze code (openbare bouwrepo).
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime
from pathlib import Path

from .clients import ApiFout, achtergrond_fn
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')

HOOFDSTUKKEN = [
    ('samenvatting', 'Managementsamenvatting'),
    ('aanleiding', 'Aanleiding en doel'),
    ('opgeleverd', 'Wat is opgeleverd'),
    ('technisch', 'Technisch overzicht'),
    ('gebruikers', 'Wat verandert er voor uw medewerkers'),
    ('beheer', 'Beheer en ondersteuning'),
    ('aanbevelingen', 'Aandachtspunten en aanbevelingen'),
    ('afspraken', 'Afspraken na de oplevering'),
]
SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': [k for k, _ in HOOFDSTUKKEN],
    'properties': {
        'samenvatting': {'type': 'string', 'description': 'Managementsamenvatting in 2-3 alinea\'s (lege regel ertussen): wat was het doel, wat is bereikt, '
                                                         'wat levert het de organisatie op, en de stand bij oplevering. Voor de directie van de klant.'},
        'aanleiding': {'type': 'string', 'description': 'Aanleiding, doel en scope van het project in 1-2 alinea\'s; daarna eventueel opsomming (- ) van '
                                                       'wat binnen de scope viel en (kop "# Buiten de scope") wat er bewust buiten viel als dat bekend is.'},
        'opgeleverd': {'type': 'string', 'description': 'Opsomming (- ) van alle concrete resultaten/opgeleverde onderdelen, elk één heldere zin.'},
        'technisch': {'type': 'string', 'description': 'Technisch overzicht van de opgeleverde inrichting: per onderdeel een kop (# ) en daaronder '
                                                      'opsomming (- ) met de belangrijkste instellingen en keuzes. Geen wachtwoorden, geen geheime gegevens.'},
        'gebruikers': {'type': 'string', 'description': 'Wat verandert er voor de medewerkers van de klant in de dagelijkse praktijk, in gewone taal, '
                                                       'met concrete tips (- ). Leeg laten als het project medewerkers niet raakt.'},
        'beheer': {'type': 'string', 'description': 'Hoe de opgeleverde omgeving wordt beheerd en ondersteund: wat Justdata bewaakt/onderhoudt, '
                                                   'terugkerende taken, en wat de klant zelf doet. Niet de contactgegevens (die staan er al).'},
        'aanbevelingen': {'type': 'string', 'description': 'Aandachtspunten en aanbevelingen voor de komende periode (- ), concreet en zakelijk, '
                                                          'alleen afgeleid uit de gegevens (open punten, metingen, keuzes).'},
        'afspraken': {'type': 'string', 'description': 'Afspraken na de oplevering: nazorgperiode, evaluatie, eventuele restpunten met wie/wanneer (- ). '
                                                      'Zijn er geen restpunten, zeg dat dan.'},
    }}


# ---------------------------------------------------------------- gegevens
def _stand(pid: int, vers: bool = False) -> dict:
    from .h_projectklant import _lees
    return _lees(pid, vers)


def _gegevens(c: Ctx, pid: int, d: dict) -> dict:
    """Alles wat bekend is over het project, compact voor de AI en het sjabloon."""
    g: dict = {}
    try:
        from . import h_autotask as A
        from .h_documentatie import _project_gegevens
        g = _project_gegevens(A._at(), pid)
        for t in g.get('taken') or []:
            t.pop('marks', None)
    except Exception as e:  # noqa: BLE001 - zonder extra gegevens gaat het ook (bijv. testmodus)
        log.info('Oplevering %s: projectgegevens beperkt (%s)', pid, e)
        p = d['project']
        fasen = {f['id']: f['title'] for f in d['phases']}
        g = {'naam': p.get('name') or '', 'nummer': p.get('number') or '', 'klant': p.get('company') or '', 'omschrijving': p.get('description') or '',
             'start': p.get('start') or '', 'eind': p.get('end') or '', 'fasen': [{'titel': f['title']} for f in d['phases']],
             'taken': [{'titel': t['title'], 'omschrijving': t.get('description') or '', 'status': t.get('status') or '', 'fase': fasen.get(t.get('phaseId'), ''),
                        'gereed': t.get('completed') or ''} for t in d['tasks']],
             'notities': [f"{n.get('date') or n.get('created') or ''} {n.get('title') or ''}: {(n.get('text') or n.get('description') or '')[:600]}" for n in d.get('notes') or []][-30:]}
    st = _stand(pid)
    namen = {str(t['id']): t['title'] for t in d['tasks']}
    if st.get('taken'):
        g['vastgelegdBijTaken'] = {namen.get(k, k): [x.get('text') for x in v] for k, v in st['taken'].items()}
    try:
        from .h_projectwerk import voor_doc
        w = voor_doc(pid, g.get('naam') or '', g.get('klant') or '', [{'id': t['id'], 'title': t['title'], 'description': t.get('description') or ''} for t in d['tasks']])
        if w.get('verzameld'):
            g['verzameldeInformatie'] = w['verzameld']
        if w.get('metingen'):
            g['metingen'] = w['metingen']
    except Exception as e:  # noqa: BLE001
        log.info('Oplevering %s: verzamelde informatie niet gelezen (%s)', pid, e)
    from .h_projectklant import ingericht
    o = ingericht(c, pid, d)
    if o:
        g['ingericht'] = o
    g['klantcommunicatie'] = [f"{x['at']} {x['subject']}: {str(x.get('message') or '')[:500]}" for x in (st.get('comm') or [])[-15:]]
    g['documentatieInItGlue'] = _docs(pid)
    return g


def _docs(pid: int) -> list[str]:
    try:
        from .h_documentatie import _docs_stand
        e = _docs_stand().get(str(pid)) or {}
        return [k for k in e if not k.startswith('_')]
    except Exception:  # noqa: BLE001
        return []


def _sjabloon(d: dict, g: dict) -> dict:
    """Zonder AI: degelijke teksten uit de gegevens."""
    p = d['project']
    klant = (p.get('company') or 'uw organisatie').rstrip('.')
    fasen = [f['title'] for f in d['phases']] or ['het project']
    taken = [t for t in d['tasks'] if t.get('done')]
    stand = (f"Alle {len(d['tasks'])} taken in {len(fasen)} fase(n) zijn uitgevoerd en afgerond." if len(taken) == len(d['tasks'])
             else f"Van de {len(d['tasks'])} taken zijn er {len(taken)} afgerond; de overige staan bij de afspraken na de oplevering.")
    oms = (g.get('omschrijving') or g.get('sales') or '').strip()
    if g.get('ingericht', {}).get('kind') == 'unifi':
        from .h_projecttemplates_unifi import sjabloon
    else:
        from .h_projecttemplates_intune import sjabloon
    eigen = {k: v for k, v in sjabloon(g['ingericht']).items() if v} if g.get('ingericht') else {}
    return {
        'samenvatting': (f"Met dit document leveren wij het project '{p.get('name') or ''}' op aan {klant}. {stand}\n\nIn dit document leest u wat er is opgeleverd, hoe het project is "
                         'uitgevoerd, hoe de omgeving wordt beheerd en waar u terecht kunt met vragen. Wij vragen u de oplevering te bevestigen '
                         'met het acceptatieformulier aan het einde van dit document.'),
        'aanleiding': oms or f"Het project '{p.get('name') or ''}' is uitgevoerd in opdracht van {klant}.",
        'opgeleverd': '\n'.join(f"- {t['title']}" for t in taken[:40]),
        'technisch': '\n'.join(f"# {f}\n" + '\n'.join(f"- {t['title']}" for t in d['tasks'] if any(x['id'] == t.get('phaseId') and x['title'] == f for x in d['phases']))
                               for f in fasen if d['phases']),
        'gebruikers': '',
        'beheer': ('Na de oplevering valt de opgeleverde omgeving onder het reguliere beheer van Justdata volgens de geldende afspraken. '
                   'Meldingen en vragen lopen via onze servicedesk; de documentatie van dit project is vastgelegd in ons documentatiesysteem.'),
        'aanbevelingen': '- Wij adviseren de inrichting periodiek samen te evalueren, bijvoorbeeld bij het eerstvolgende servicegesprek.',
        'afspraken': ('- Na de oplevering geldt een nazorgperiode van twee weken: meldingen over dit project krijgen in die periode voorrang.\n'
                      + ('- Er staan geen restpunten open.' if len(taken) == len(d['tasks'])
                         else '\n'.join(f"- Nog af te ronden: {t['title']}" for t in d['tasks'] if not t.get('done')))),
        **eigen,
    }


def concept(c: Ctx, pid: int, d: dict) -> tuple[dict, bool]:
    from . import h_advies as AD
    g = _gegevens(c, pid, d)
    if not AD.beschikbaar():
        return _sjabloon(d, g), False
    prompt = (f"Projectgegevens (JSON):\n{AD.schoon(json.dumps(g, ensure_ascii=False), 60000)}\n\n"
              'Schrijf het opleveringsdocument van dit afgeronde IT-project voor de klant, in het Nederlands, zakelijk, professioneel en helder; '
              'spreek de klant aan met "u". De eindklant moet er echt iets aan hebben: concreet, volledig en begrijpelijk voor de directie, '
              'met technische details in het technische hoofdstuk. Gebruik ALLEEN deze gegevens; verzin niets. Ontbreekt iets dat je nodig hebt, '
              'laat het dan weg (geen "nog aan te vullen" in een klantdocument). Geen wachtwoorden, sleutels of persoonlijke gegevens van '
              'medewerkers van de klant. Opmaak: alinea\'s gescheiden door een lege regel, opsommingen met "- ", koppen met "# ".')
    try:
        a = AD._vraag(prompt, SCHEMA, 'medium', 16000)
    except ApiFout as e:   # AI net op (geen tegoed, druk, geen verbinding): het document komt er altijd, dan uit de projectgegevens
        log.info('Oplevering %s: AI niet beschikbaar (%s); teksten uit de projectgegevens', pid, str(e)[:160])
        return _sjabloon(d, g), False
    return {k: str(a.get(k) or '').strip() for k, _ in HOOFDSTUKKEN}, True


# ---------------------------------------------------------------- PDF
def maak_pdf(d: dict, teksten: dict, door: dict, vast: bool = False) -> tuple[bytes, str]:
    """vast = project voor een vaste prijs (Intune-inrichting): dan staan er geen bestede uren in."""
    from fpdf import FPDF

    from .h_projectklant import _datum, _justdata, _lang, voortgang
    from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY
    groen, licht, rand = (27, 138, 85), (244, 247, 250), (214, 222, 232)
    p_ = d['project']
    v = voortgang(d)
    j = _justdata()
    L, R = 18, 192
    W = R - L
    klant = p_.get('company') or ''
    leider = next((m.get('name') for m in d.get('people') or [] if str(m.get('id')) == str(p_.get('leadId'))), '') or door.get('name') or ''
    vandaag = datetime.now().strftime('%Y-%m-%d')
    opgeleverd = max((t.get('completed') or '' for t in d['tasks']), default='') or vandaag
    bedrijf = str(j.get('handelsnaam') or j.get('naam') or 'Justdata')

    class Pdf(FPDF):
        def header(self):
            if self.page_no() == 1:
                return
            self.image(str(MAP / 'logo.png'), x=L, y=10, h=7.5)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.set_xy(80, 11)
            self.cell(R - 80, 4, f"Opleveringsdocument  ·  {p_.get('name') or ''}  ·  {klant}"[:110], align='R')
            self.set_draw_color(*CYAAN)
            self.set_line_width(0.6)
            self.line(L, 20.5, L + 30, 20.5)
            self.set_draw_color(*rand)
            self.set_line_width(0.2)
            self.line(L + 30, 20.5, R, 20.5)
            self.set_y(28)

        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_draw_color(*rand)
            self.line(L, self.get_y() - 2, R, self.get_y() - 2)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            adres = ', '.join(x for x in (str(j.get('adres') or ''), f"{j.get('postcode') or ''} {j.get('plaats') or ''}".strip()) if x.strip())
            self.cell(W * 0.75, 4, '  ·  '.join(x for x in (bedrijf, adres, str(j.get('website') or '')) if x))
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=22)
    p.set_margins(L, 28, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f"Opleveringsdocument - {p_.get('name') or ''}")
    p.set_author(str(j.get('naam') or 'Justdata'))
    p.set_subject(f'Oplevering project voor {klant}')

    # ---- voorblad (zonder automatische pagina-overgang: de band onderaan gaf anders een lege pagina)
    p.add_page()
    p.set_auto_page_break(False)
    p.set_fill_color(*NAVY)
    p.rect(0, 0, 210, 7, style='F')
    p.set_fill_color(*CYAAN)
    p.rect(0, 7, 70, 1.6, style='F')
    p.image(str(MAP / 'logo.png'), x=L, y=22, h=13)
    p.set_y(78)
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*CYAAN)
    p.cell(W, 6, 'OPLEVERINGSDOCUMENT', new_x='LMARGIN', new_y='NEXT')
    p.ln(1)
    p.set_font('LatoBlack', '', 27)
    p.set_text_color(*NAVY)
    p.multi_cell(W, 12, p_.get('name') or 'Project', new_x='LMARGIN', new_y='NEXT')
    p.ln(2)
    p.set_font('Lato', '', 14)
    p.set_text_color(*LEI)
    p.multi_cell(W, 7, klant, new_x='LMARGIN', new_y='NEXT')
    p.set_fill_color(*CYAAN)
    p.rect(L, p.get_y() + 4, 22, 1.2, style='F')
    # gegevensblok onderaan het voorblad
    rijen = [('Projectnummer', p_.get('number') or '-'), ('Opdrachtgever', klant or '-'), ('Projectleider', leider or '-'),
             ('Looptijd', f"{_datum(p_.get('start')) or '-'} t/m {_datum(opgeleverd)}"), ('Datum oplevering', _lang(vandaag)), ('Versie', '1.0 (definitief)')]
    y = 196
    p.set_fill_color(*licht)
    p.set_draw_color(*rand)
    p.rect(L, y, W, 8 + 7 * len(rijen), style='DF', round_corners=True, corner_radius=2.5)
    for i, (k, w) in enumerate(rijen):
        p.set_xy(L + 8, y + 5 + i * 7)
        p.set_font('Lato', '', 9.5)
        p.set_text_color(*GRIJS)
        p.cell(48, 6, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*NAVY)
        p.cell(W - 64, 6, str(w)[:80])
    p.set_fill_color(*NAVY)
    p.rect(0, 287, 210, 10, style='F')
    p.set_xy(L, 289)
    p.set_font('Lato', '', 8)
    p.set_text_color(255, 255, 255)
    p.cell(W, 5, f"{bedrijf}  ·  {j.get('website') or ''}  ·  {j.get('servicedeskTel') or ''}", align='C')
    p.set_auto_page_break(True, margin=22)

    def ruimte(n: float) -> None:
        if p.get_y() + n > p.h - 24:
            p.add_page()

    nr = {'n': 0}

    def kop(t: str, nummer: bool = True) -> None:
        ruimte(30)
        p.ln(4)
        if nummer:
            nr['n'] += 1
        p.set_font('LatoBlack', '', 15)
        p.set_text_color(*NAVY)
        p.set_x(L)
        p.cell(W, 8, (f"{nr['n']}.  " if nummer else '') + t, new_x='LMARGIN', new_y='NEXT')
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.8)
        p.line(L, p.get_y() + 0.6, L + 16, p.get_y() + 0.6)
        p.set_line_width(0.2)
        p.ln(4.5)

    def subkop(t: str) -> None:
        ruimte(16)
        p.ln(1.5)
        p.set_font('Lato', 'B', 11)
        p.set_text_color(*BLAUW)
        p.multi_cell(W, 6, t, new_x='LMARGIN', new_y='NEXT')
        p.ln(0.5)

    def tekst(t: str) -> None:
        """Alinea's, opsommingen (- / 1.) en koppen (#)."""
        for blok in re.split(r'\n\s*\n', (t or '').strip()):
            for regel in blok.splitlines():
                r = regel.rstrip()
                if not r.strip():
                    continue
                m = re.match(r'^#{1,3}\s+(.*)', r)
                li = re.match(r'^\s*(?:[-*•]|(\d+)[.)])\s+(.*)', r)
                if m:
                    subkop(m.group(1))
                elif li:
                    p.set_font('Lato', '', 10)
                    h = len(p.multi_cell(W - 8, 5.3, li.group(2), dry_run=True, output='LINES')) * 5.3
                    ruimte(h + 1)
                    y0 = p.get_y()
                    if li.group(1):
                        p.set_xy(L + 0.5, y0)
                        p.set_font('Lato', 'B', 9.5)
                        p.set_text_color(*CYAAN)
                        p.cell(7, 5.3, f'{li.group(1)}.')
                    else:
                        p.set_fill_color(*CYAAN)
                        p.ellipse(L + 2, y0 + 1.9, 1.7, 1.7, style='F')
                    p.set_xy(L + 7, y0)
                    p.set_font('Lato', '', 10)
                    p.set_text_color(*LEI)
                    p.multi_cell(W - 8, 5.3, li.group(2), new_x='LMARGIN', new_y='NEXT', align='L')
                    p.ln(0.8)
                else:
                    p.set_font('Lato', '', 10)
                    p.set_text_color(*LEI)
                    ruimte(11)
                    p.multi_cell(W, 5.4, r.strip(), new_x='LMARGIN', new_y='NEXT', align='L')
            p.ln(2.4)

    # ---- inhoud en projectgegevens
    p.add_page()
    kop('Inhoud', False)
    hfd = [(k, t) for k, t in HOOFDSTUKKEN if str(teksten.get(k) or '').strip()]
    lijst = [t for _, t in hfd[:3]] + ['Uitvoering per fase'] + [t for _, t in hfd[3:]] + ['Documentatie', 'Overdracht en acceptatie']
    for i, t in enumerate(lijst):
        p.set_font('Lato', 'B', 10.5)
        p.set_text_color(*CYAAN)
        p.cell(10, 7, f'{i + 1}.')
        p.set_font('Lato', '', 10.5)
        p.set_text_color(*LEI)
        p.cell(W - 10, 7, t, new_x='LMARGIN', new_y='NEXT')
    p.ln(4)
    subkop('Projectgegevens')
    uren = round(sum(float(t.get('worked') or 0) for t in d['tasks']), 1)
    gegevens = [('Project', f"{p_.get('name') or ''}" + (f" ({p_['number']})" if p_.get('number') else '')), ('Opdrachtgever', klant),
                ('Projectleider', leider), ('Startdatum', _lang(p_.get('start')) or '-'), ('Geplande einddatum', _lang(p_.get('end')) or '-'),
                ('Laatste taak afgerond', _lang(opgeleverd) or '-'), ('Fasen', f"{len(v['phases'])} (alle afgerond)" if v['pct'] == 100 else f"{len(v['phases'])}"),
                ('Taken', f"{v['done']} van {v['total']} afgerond")]
    if uren and not vast:
        gegevens.append(('Bestede uren', f'{uren:g} uur'.replace('.', ',')))
    for i, (k, w) in enumerate(gegevens):
        y0 = p.get_y()
        if i % 2 == 0:
            p.set_fill_color(*licht)
            p.rect(L, y0, W, 7, style='F')
        p.set_xy(L + 3, y0)
        p.set_font('Lato', '', 9.5)
        p.set_text_color(*GRIJS)
        p.cell(55, 7, k)
        p.set_font('Lato', 'B', 9.8)
        p.set_text_color(*NAVY)
        p.cell(W - 58, 7, str(w)[:95], new_x='LMARGIN', new_y='NEXT')

    # ---- hoofdstukken
    nr['n'] = 0
    p.add_page()
    for k, t in hfd[:3]:
        kop(t)
        tekst(teksten[k])
        if k == 'samenvatting':   # kerncijfers onder de samenvatting
            ruimte(30)
            tegels = [('Project gereed', f"{v['pct']}%"), ('Fasen afgerond', f"{sum(1 for f in v['phases'] if f['state'] == 'af')}/{len(v['phases'])}"),
                      ('Taken afgerond', f"{v['done']}/{v['total']}"), ('Opgeleverd op', _datum(opgeleverd) or '-')]
            tw = (W - 3 * 4) / 4
            y0 = p.get_y() + 1
            for i, (lab, waarde) in enumerate(tegels):
                x = L + i * (tw + 4)
                p.set_fill_color(*licht)
                p.set_draw_color(*rand)
                p.rect(x, y0, tw, 19, style='DF', round_corners=True, corner_radius=2)
                p.set_fill_color(*(groen if i < 3 and v['pct'] == 100 else CYAAN))
                p.rect(x, y0 + 3, 1.2, 13, style='F')
                p.set_xy(x + 5, y0 + 3)
                p.set_font('Lato', '', 7.8)
                p.set_text_color(*GRIJS)
                p.cell(tw - 7, 4, lab)
                p.set_xy(x + 5, y0 + 8)
                p.set_font('LatoBlack', '', 14)
                p.set_text_color(*NAVY)
                p.cell(tw - 7, 7, waarde)
            p.set_y(y0 + 25)

    # uitvoering per fase
    kop('Uitvoering per fase')
    tekst('Het project is in de onderstaande fasen uitgevoerd. Per fase staan de uitgevoerde taken met de datum waarop ze zijn afgerond.')
    for f in v['phases']:
        tk = [t for t in d['tasks'] if (t.get('phaseId') == f['id']) or (f['id'] is None and not any(x['id'] == t.get('phaseId') for x in d['phases']))]
        ruimte(24)
        y0 = p.get_y()
        p.set_fill_color(230, 244, 251)
        p.rect(L, y0, W, 9, style='F', round_corners=True, corner_radius=1.5)
        p.set_xy(L + 3, y0 + 1.5)
        p.set_font('Lato', 'B', 10.5)
        p.set_text_color(*NAVY)
        p.cell(W - 50, 6, f['title'][:80])
        klaar_op = max((t.get('completed') or '' for t in tk), default='')
        p.set_font('Lato', '', 8.5)
        p.set_text_color(*(groen if f['state'] == 'af' else GRIJS))
        p.cell(44, 6, ('Afgerond' + (f' op {_datum(klaar_op)}' if klaar_op else '')) if f['state'] == 'af' else f"{f['pct']}% gereed", align='R')
        p.set_y(y0 + 11)
        for t in sorted(tk, key=lambda t: (t.get('completed') or t.get('end') or '9999', t['title'].lower())):
            p.set_font('Lato', '', 9.6)
            h = len(p.multi_cell(W - 36, 5, t['title'], dry_run=True, output='LINES')) * 5
            ruimte(h + 1.5)
            y1 = p.get_y()
            p.set_fill_color(*(groen if t.get('done') else GRIJS))
            p.ellipse(L + 3, y1 + 1.7, 1.8, 1.8, style='F')
            p.set_xy(L + 8, y1)
            p.set_text_color(*LEI)
            p.multi_cell(W - 36, 5, t['title'], new_x='LMARGIN', new_y='NEXT')
            yend = p.get_y()
            p.set_xy(R - 26, y1)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*GRIJS)
            p.cell(26, 5, _datum(t.get('completed')) if t.get('done') else 'open', align='R')
            p.set_y(yend + 0.8)
        p.ln(3)

    for k, t in hfd[3:]:
        kop(t)
        tekst(teksten[k])
        if k == 'beheer':   # vaste contactgegevens servicedesk
            ruimte(40)
            y0 = p.get_y() + 1
            rijen = [('Servicedesk (telefoon)', str(j.get('servicedeskTel') or '')), ('Servicedesk (e-mail)', str(j.get('servicedeskMail') or '')),
                     ('Bereikbaar', str(j.get('openingstijden') or '')), ('Uw projectleider', f"{leider}" + (f" ({door['mail']})" if door.get('mail') and door.get('name') == leider else ''))]
            rijen = [r for r in rijen if r[1].strip()]
            p.set_fill_color(*licht)
            p.set_draw_color(*rand)
            p.rect(L, y0, W, 8 + 6.5 * len(rijen), style='DF', round_corners=True, corner_radius=2)
            for i, (a, b) in enumerate(rijen):
                p.set_xy(L + 6, y0 + 4 + i * 6.5)
                p.set_font('Lato', '', 9.5)
                p.set_text_color(*GRIJS)
                p.cell(50, 6, a)
                p.set_font('Lato', 'B', 9.8)
                p.set_text_color(*NAVY)
                p.cell(W - 62, 6, b[:90])
            p.set_y(y0 + 12 + 6.5 * len(rijen))

    # documentatie
    kop('Documentatie')
    docs = _docs(p_['id']) if p_.get('id') else []
    tekst('Alle documentatie van dit project is vastgelegd in ons documentatiesysteem (IT Glue), in de vaste mappenstructuur van uw organisatie '
          f"onder '8. Projectdocumentatie / {(str(p_.get('number') or '') + ' ' + (p_.get('name') or '')).strip()}'. Onze servicedesk gebruikt deze "
          'documentatie bij elke melding, zodat u altijd snel en goed geholpen wordt.'
          + ('\n\nDe projectdocumentatie bestaat uit:\n' + '\n'.join(f'- {x}' for x in docs) if docs else '')
          + '\n\nDit opleveringsdocument wordt daar ook bewaard. Op verzoek stellen wij de documentatie die voor u relevant is beschikbaar.')

    # acceptatie
    kop('Overdracht en acceptatie')
    tekst(f"Met ondertekening van dit document bevestigt {klant or 'de opdrachtgever'} dat het project '{p_.get('name') or ''}' is opgeleverd "
          'zoals beschreven en dat de omgeving is overgedragen aan het reguliere beheer. Eventuele restpunten zijn opgenomen in het hoofdstuk '
          "'Afspraken na de oplevering'. Heeft u binnen 14 dagen na ontvangst geen opmerkingen gemeld, dan beschouwen wij het project als geaccepteerd.")
    ruimte(64)
    p.ln(4)
    y0 = p.get_y()
    bw = (W - 10) / 2
    for i, (wie, naam_) in enumerate(((f'Namens {klant or "de opdrachtgever"}', ''), (f'Namens {bedrijf}', leider))):
        x = L + i * (bw + 10)
        p.set_draw_color(*rand)
        p.set_fill_color(255, 255, 255)
        p.rect(x, y0, bw, 56, style='D', round_corners=True, corner_radius=2)
        p.set_xy(x + 5, y0 + 4)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*NAVY)
        p.cell(bw - 10, 6, wie[:60])
        for k, (lab, waarde) in enumerate((('Naam', naam_), ('Functie', 'Projectleider' if naam_ else ''), ('Datum', ''), ('Handtekening', '')),):
            yy = y0 + 14 + k * 9.5
            p.set_xy(x + 5, yy)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*GRIJS)
            p.cell(26, 5, lab)
            p.set_font('Lato', '', 9.5)
            p.set_text_color(*LEI)
            p.cell(bw - 36, 5, waarde[:40])
            p.set_draw_color(*rand)
            p.line(x + 31, yy + 5.5, x + bw - 5, yy + 5.5)
    p.set_y(y0 + 62)

    veilig = lambda s: re.sub(r'[^\w\- ]+', '', str(s or '')).strip().replace(' ', '-')[:50] or 'project'  # noqa: E731
    return bytes(p.output()), f"Opleveringsdocument-{veilig(klant)}-{veilig(p_.get('name'))}-{datetime.now():%Y-%m-%d}.pdf"


# ---------------------------------------------------------------- na versturen: IT Glue en projectstand
def na_versturen(c: Ctx, pid: int, d: dict, data: bytes, naam: str, teksten: dict, item: dict) -> None:
    from .h_projectklant import _wijzig

    def werk():
        try:
            _wijzig(pid, lambda st: st.update(opgeleverd={'at': item['at'], 'by': item['by'], 'to': item['to'], 'file': naam}))
        except Exception as e:  # noqa: BLE001 - het document moet ook dan nog naar IT Glue
            log.info('Oplevering project %s vastleggen: %s', pid, str(e)[:160])
        try:
            from . import h_itglue as IG
            from . import h_itgluemap as MAP
            from .h_documentatie import _html
            org = IG._organisatie(d['project'].get('company') or '')
            if not org:
                return
            inhoud = (f"<p><i>Opgeleverd op {item['at']} door {item['by']} aan {', '.join(item['to'])}. De volledige PDF is als bijlage bijgevoegd.</i></p>"
                      + ''.join(f'<h2>{t}</h2>' + _html(teksten.get(k) or '') for k, t in HOOFDSTUKKEN if str(teksten.get(k) or '').strip()))
            p_ = d['project']
            x = MAP.bewaar(org['id'], 'project', f'p:{pid}:oplevering', f"{p_.get('name') or ''} - Opleveringsdocument", inhoud,
                           sub=(f'p:{pid}', f"{p_.get('number') or ''} {p_.get('name') or ''}".strip()[:200]))
            MAP.bijlage(x['id'], naam, data)
            log.info('Opleveringsdocument project %s in IT Glue (%s)', pid, x['folder'])
        except Exception as e:  # noqa: BLE001 - de mail is verstuurd; IT Glue is extra
            log.info('Opleveringsdocument project %s niet in IT Glue: %s', pid, e)
    threading.Thread(target=achtergrond_fn(werk), daemon=True, name='oplevering').start()


# ---------------------------------------------------------------- API
def _teksten(c: Ctx, pid: int, d: dict, b: dict) -> dict:
    t = b.get('texts')
    if isinstance(t, dict) and t:
        return {k: str(t.get(k) or '')[:20000] for k, _ in HOOFDSTUKKEN}
    st = _stand(pid)
    if (st.get('oplevering') or {}).get('texts'):
        return st['oplevering']['texts']
    return concept(c, pid, d)[0]


def pdf_voor(c: Ctx, pid: int, b: dict, door: dict) -> tuple[bytes, str, dict]:
    d = API['pr.project'](c, {'id': pid})
    tk = _teksten(c, pid, d, b)
    from .h_projectwerk import lees, soort_van
    data, naam = maak_pdf(d, tk, door, soort_van(lees(pid), d['project'].get('name') or '', d['tasks']) == 'intune')
    return data, naam, tk


@api('pr.oplevering.concept')
def pr_oplevering_concept(c: Ctx, b: dict) -> dict:
    """{projectId, fresh?}: teksten van het opleveringsdocument (opgeslagen, of nieuw opgesteld)."""
    from .h_projectklant import voortgang
    _zet_auth(c)
    pid = int(b['projectId'])
    d = API['pr.project'](c, {'id': pid})
    st = _stand(pid)
    opl = st.get('oplevering') or {}
    ai = opl.get('ai', False)
    if opl.get('texts') and not b.get('fresh'):
        tk = opl['texts']
    else:
        tk, ai = concept(c, pid, d)
        from .h_projectklant import _wijzig
        _wijzig(pid, lambda s2: s2.update(oplevering={'texts': tk, 'ai': ai, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': 'opgesteld door de app'}))
        c.L(f"Project {pid}: concept opleveringsdocument opgesteld{' met AI' if ai else ''}.")
    v = voortgang(d)
    return {'texts': tk, 'ai': ai, 'chapters': [{'key': k, 'title': t} for k, t in HOOFDSTUKKEN], 'saved': opl.get('at', ''),
            'complete': v['total'] > 0 and v['done'] == v['total'], 'open': [t['title'] for t in d['tasks'] if not t.get('done')][:30],
            'delivered': st.get('opgeleverd'), 'docs': _docs(pid)}


@api('pr.oplevering.opslaan')
def pr_oplevering_opslaan(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik, _wijzig
    _zet_auth(c)
    pid = int(b['projectId'])
    tk = {k: str((b.get('texts') or {}).get(k) or '')[:20000] for k, _ in HOOFDSTUKKEN}
    if not any(v.strip() for v in tk.values()):
        raise ApiFout('Het opleveringsdocument heeft geen tekst. Er is niets opgeslagen.')
    nieuw = {'texts': tk, 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': _ik(c).get('name') or ''}
    _wijzig(pid, lambda st: st.update(oplevering={**(st.get('oplevering') or {}), **nieuw}))
    return {'saved': nieuw['at']}


@api('pr.oplevering.pdf')
def pr_oplevering_pdf(c: Ctx, b: dict) -> dict:
    """Voorbeeld van het opleveringsdocument in Downloads (geopend)."""
    from .h_projectklant import _ik, _openen
    _zet_auth(c)
    pid = int(b['projectId'])
    data, naam, _ = pdf_voor(c, pid, b, _ik(c))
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
    c.L(f'Opleveringsdocument opgeslagen: {pad.name}')
    return {'path': str(pad), 'name': pad.name}
