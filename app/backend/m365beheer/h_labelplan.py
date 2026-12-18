"""Labelplan voor gevoeligheidslabels (classificatie) in een project (v2.143).

Gevoeligheidslabels zijn voor klanten en medewerkers lastig: welke labels, wat doet elk label, wat merkt een medewerker ervan.
Het labelplan maakt dat logisch en voorspelbaar:
- `VOORSTEL` per soort organisatie ('zorg' bij NEN 7510, 'algemeen' anders): labels met kleur, wanneer gebruiken, voorbeelden en bescherming
  (markering, versleuteling, alleen intern, extern delen). Aan te passen per klant.
- Instellingen: standaardlabel voor documenten en mail, verplicht labelen, reden bij verlagen, labels voor Teams en sites, automatisch labelen.
- Impact vooraf (`IMPACT`): vragen die problemen bij de uitrol voorkomen (externe ontvangers van versleutelde mail, koppelingen en scanners,
  mobiele apps, gedeelde postvakken, licenties) met per antwoord wat er moet gebeuren.
- Uitrol: proefgroep, datum, training, wie communiceert.
- Uitvoer: `pr.labels.pdf {soort: 'klant'|'medewerkers'}` = het labelplan voor de klant (besluit en impact) of de instructie voor medewerkers
  ('Welk label kies ik?' met stappen in Outlook, Word/Excel en Teams). Beide ook als bijlage via Klant informeren (report.phaseId 'labels-klant' /
  'labels-medewerkers') en het plan gaat met de projectdocumentatie naar IT Glue (feitendocument).
- Stand (`stand`): concept / klaar voor akkoord / akkoord klant / medewerkers geïnstrueerd / labels in de tenant (meting 'labels').
  De labels zelf worden in Microsoft Purview aangemaakt (Microsoft biedt daarvoor geen Graph-API); het plan staat daarvoor stap voor stap klaar.
"""
from __future__ import annotations

import copy
import logging
import re
from datetime import datetime
from pathlib import Path

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')

# kleur, naam, wanneer, voorbeelden, bescherming
_L = lambda naam, kleur, wanneer, voorbeelden, markering='', versleuteld=False, intern=False, extern='toegestaan', gasten=True: {  # noqa: E731
    'name': naam, 'color': kleur, 'when': wanneer, 'examples': voorbeelden, 'marking': markering, 'encrypt': versleuteld, 'internalOnly': intern, 'external': extern,
    'guests': gasten}


def normaal(x: dict) -> dict:
    """v2.161.9 (Microsoft-standaard, keuze Justdata): 'alleen met aanmelden' bij delen met externen betekent versleuteld (collega's
    bewerken, externen alleen lezen na aanmelden); zonder versleuteling deed het niets. Intern: Teams en sites zonder gasten.
    Ook voor labelplannen die al bewaard zijn."""
    x = dict(x)
    if 'aanmeld' in str(x.get('external') or '').lower() and not x.get('internalOnly'):
        x['encrypt'] = True
    if x.get('guests') is None or x.get('internalOnly'):
        x['guests'] = not x.get('internalOnly') and str(x.get('name') or '').strip().lower() != 'intern'
    return x

VOORSTEL = {
    'zorg': [
        _L('Openbaar', '#1b8a55', 'Informatie die iedereen mag zien en die al openbaar is.', 'Folders, website-teksten, vacatures, openingstijden.'),
        _L('Intern', '#00aeef', 'Gewone werkinformatie voor collega\'s; geen persoonsgegevens van cliënten of patiënten.', 'Werkroosters, interne nieuwsbrief, notulen teamoverleg.',
           'Voettekst "Intern"', gasten=False),
        _L('Vertrouwelijk', '#c87800', 'Gevoelige bedrijfsinformatie of persoonsgegevens van medewerkers.', 'Contracten, personeelsdossiers, financiële overzichten, offertes.',
           'Voettekst "Vertrouwelijk"', True, False, 'alleen lezen na aanmelden'),
        _L('Medisch', '#be2828', 'Alles met gegevens over de gezondheid of zorg van een cliënt of patiënt, of een BSN.', 'Verwijsbrieven, behandelverslagen, uitslagen, '
           'zorgplannen, overzichten met BSN.', 'Kop- en voettekst "Medisch - vertrouwelijk"', True, False, 'alleen met aanmelden (versleuteld)'),
    ],
    'algemeen': [
        _L('Openbaar', '#1b8a55', 'Informatie die iedereen mag zien.', 'Brochures, website-teksten, persberichten.'),
        _L('Intern', '#00aeef', 'Gewone werkinformatie voor collega\'s.', 'Werkinstructies, planning, notulen.', 'Voettekst "Intern"', gasten=False),
        _L('Vertrouwelijk', '#c87800', 'Gevoelige informatie: klanten, personeel, financiën.', 'Offertes, contracten, personeelsdossiers, klantgegevens.',
           'Voettekst "Vertrouwelijk"', True, False, 'alleen lezen na aanmelden'),
        _L('Strikt vertrouwelijk', '#be2828', 'Informatie die grote schade geeft als ze uitlekt; alleen voor een kleine groep.', 'Directiestukken, fusies, beveiligingsrapporten, '
           'wachtwoordoverzichten.', 'Kop- en voettekst "Strikt vertrouwelijk"', True, True, 'niet toegestaan'),
    ],
}
INSTELLINGEN = {'defaultDoc': 'Intern', 'defaultMail': '', 'mandatory': False, 'justify': True, 'containers': True, 'auto': False}
IMPACT = [
    ('extern', 'Sturen medewerkers versleutelde informatie (bijv. Medisch) naar externe partijen?',
     'Externen openen versleutelde mail met een eenmalige code of hun Microsoft-account. Leg dit vooraf uit aan vaste ketenpartners.'),
    ('koppelingen', 'Lezen programma\'s of scanners bestanden uit SharePoint/OneDrive of uit mail (praktijksoftware, boekhouding, scan-naar-mail)?',
     'Versleutelde bestanden zijn voor zulke koppelingen niet leesbaar. Test ze in de proefgroep of gebruik voor die stroom geen versleuteld label.'),
    ('mobiel', 'Werken medewerkers op telefoons of tablets (Outlook-app, Teams-app)?', 'Labels werken in de Microsoft-apps; andere mailapps tonen versleutelde mail niet. '
     'Controleer in de proefgroep.'),
    ('gedeeld', 'Gebruiken medewerkers gedeelde postvakken of gedeelde mappen?', 'Versleutelde berichten in gedeelde postvakken vragen volledige toegang; controleer de rechten.'),
    ('oud', 'Zijn er veel bestaande documenten die een label moeten krijgen?', 'Bestaande bestanden krijgen geen label vanzelf. Spreek af: label bij de eerstvolgende bewerking.'),
    ('licentie', 'Hebben alle gebruikers Microsoft 365 Business Premium (of E3/E5)?', 'Handmatig labelen kan met Business Premium; automatisch labelen vraagt E5 of '
     'Microsoft Purview Information Protection.'),
]
STATUS = ['concept', 'akkoord', 'geinstrueerd']
STATUS_NL = {'concept': 'Concept', 'akkoord': 'Akkoord van de klant', 'geinstrueerd': 'Medewerkers geïnstrueerd'}


def _profiel(kind: str | None) -> str:
    return 'zorg' if kind == 'nen7510' else 'algemeen'


def leeg(kind: str | None) -> dict:
    return {'profile': _profiel(kind), 'labels': copy.deepcopy(VOORSTEL[_profiel(kind)]), 'settings': dict(INSTELLINGEN), 'impact': {}, 'rollout': {},
            'status': 'concept', 'by': '', 'at': ''}


def _labeltaak(taken: list[dict]) -> bool:
    return any(re.search(r'gevoeligheidslabel|sensitivity label|\blabels?\b|classific', str(t.get('title') or ''), re.I) for t in taken)


def relevant(st: dict, kind: str | None, taken: list[dict]) -> bool:
    return bool(st.get('labels')) or kind in ('nen7510', 'nis2') or _labeltaak(taken)


def stand(st: dict, kind: str | None, taken: list[dict]) -> dict | None:
    """Voor het kompas."""
    if not relevant(st, kind, taken):
        return None
    pl = st.get('labels')
    m = (st.get('metingen') or [])[-1:] or [None]
    lab = next((x for x in (m[0] or {}).get('checks') or [] if x['key'] == 'labels'), None)
    if not pl and kind == 'nis2' and not _labeltaak(taken):
        # v2.146.3: NIS2 verplicht geen gevoeligheidslabels (wel beheer van bedrijfsmiddelen en versleuteling, art. 21 lid 2 h en i).
        # Daarom bij NIS2 geen verplichte stap; wel te openen via 'Ook wat later komt tonen'.
        return {'relevant': True, 'state': 'nvt', 'text': 'Optioneel bij NIS2: gevoeligheidslabels zijn niet verplicht, maar helpen bij '
                'informatieclassificatie en versleuteling (art. 21 lid 2 h en i). Alleen als de klant dat wil.', 'action': 'Labelplan maken'}
    if not pl:
        return {'relevant': True, 'state': 'open', 'text': 'Nog geen labelplan. Begin met het voorstel (labels, wat ze doen, voor wie) en bespreek het met de klant.',
                'action': 'Labelplan maken'}
    imp_open = [t for k, t, _ in IMPACT if not (pl.get('impact') or {}).get(k)]
    detail = [f"{len(pl.get('labels') or [])} labels: {', '.join(x['name'] for x in pl.get('labels') or [])}"] + ([f'{len(imp_open)} impactvraag/-vragen open'] if imp_open else [])
    if lab:
        detail.append(f"In de tenant: {lab['text']}")
    ap = pl.get('applied') or {}
    if ap:
        detail.append(f"In Microsoft 365 gezet door de app op {ap.get('at')} ({ap.get('by')})" + ('' if ap.get('ok') else ', niet alles gelukt'))
    if pl.get('status') == 'geinstrueerd' and ap.get('ok'):
        return {'relevant': True, 'state': 'ok', 'text': 'Labels staan in Microsoft 365 en de medewerkers hebben de instructie gekregen.', 'detail': detail, 'action': 'Labelplan bekijken'}
    if pl.get('status') == 'akkoord' and not ap.get('ok'):
        return {'relevant': True, 'state': 'bezig', 'text': 'De klant is akkoord. Zet de labels met één klik in Microsoft 365 en stuur de medewerkers de instructie.', 'detail': detail,
                'action': 'Labels in Microsoft 365 zetten'}
    if pl.get('status') == 'geinstrueerd' and lab and lab['status'] == 'ok':
        return {'relevant': True, 'state': 'ok', 'text': 'Labels staan in de tenant en de medewerkers hebben de instructie gekregen.', 'detail': detail, 'action': 'Labelplan bekijken'}
    if pl.get('status') == 'geinstrueerd':
        return {'relevant': True, 'state': 'bezig', 'text': 'Medewerkers zijn geïnstrueerd; controleer met een meting of de labels in de tenant staan.', 'detail': detail}
    if pl.get('status') == 'akkoord':
        return {'relevant': True, 'state': 'bezig', 'text': 'De labels staan in Microsoft 365. Stuur de medewerkers nu de instructie.', 'detail': detail,
                'action': 'Instructie medewerkers'}
    return {'relevant': True, 'state': 'open' if imp_open else 'bezig', 'text': ('Beantwoord de impactvragen en ' if imp_open else '') + 'stuur het labelplan naar de klant voor akkoord.',
            'detail': detail, 'action': 'Labelplan afmaken'}


@api('pr.labels')
def pr_labels(c: Ctx, b: dict) -> dict:
    from .h_projectwerk import lees, soort_van
    _zet_auth(c)
    pid = int(b['projectId'])
    st = lees(pid)
    kind = soort_van(st, str(b.get('name') or ''), [])
    pl = st.get('labels') or None
    return {'plan': pl, 'proposal': leeg(kind), 'proposals': VOORSTEL, 'impact': [{'key': k, 'q': q, 'tip': t} for k, q, t in IMPACT],
            'statuses': STATUS_NL, 'tenantPlan': tenant_afwijking(pl)}


def _vergelijk(pl: dict) -> tuple:
    ls = tuple((str(x.get('name') or '').strip().lower(), str(x.get('color') or '').lower(), str(x.get('when') or '').strip(), str(x.get('marking') or '').strip(),
                bool(x.get('encrypt')) or bool(x.get('internalOnly')) or 'aanmeld' in str(x.get('external') or '').lower(), bool(x.get('internalOnly')),
                'aanmeld' in str(x.get('external') or '').lower() and not x.get('internalOnly'), x.get('guests') is not False and not x.get('internalOnly'))
               for x in (normaal(y) for y in pl.get('labels') or []))
    s = pl.get('settings') or {}
    return ls, str(s.get('defaultDoc') or '').lower(), str(s.get('defaultMail') or '').lower(), bool(s.get('mandatory')), bool(s.get('justify'))


def tenant_afwijking(pl: dict | None) -> dict | None:
    """v2.161.12: is het labelplan van dit project al in Microsoft 365 gezet en daarna in de app (Gevoeligheidslabels) gewijzigd, dan
    de stand in Microsoft 365 (om over te nemen; de instructie aan de medewerkers volgt altijd Microsoft 365)."""
    tid = ((pl or {}).get('applied') or {}).get('tenant')
    if not tid:
        return None
    from .h_labeluitleg import van
    tp = van(str(tid))
    if not tp or not tp.get('labels') or _vergelijk(tp) == _vergelijk(pl):
        return None
    return {'labels': tp['labels'], 'settings': tp.get('settings') or {}}


def schoon_labels(lijst) -> list[dict]:
    """Labels uit de interface nalopen (labelplan van een project of eigen plan in Gevoeligheidslabels)."""
    labels = [{'name': str(x.get('name') or '').strip()[:60], 'color': str(x.get('color') or '#00aeef')[:9], 'when': str(x.get('when') or '')[:400],
               'examples': str(x.get('examples') or '')[:400], 'marking': str(x.get('marking') or '')[:120], 'encrypt': bool(x.get('encrypt')),
               'internalOnly': bool(x.get('internalOnly')), 'external': str(x.get('external') or '')[:80],
               **({'guests': bool(x['guests'])} if x.get('guests') is not None else {})} for x in lijst or [] if str(x.get('name') or '').strip()]
    if not labels:
        raise ApiFout('Een labelplan heeft minstens één label.')
    namen = [x['name'].lower() for x in labels]
    if len(set(namen)) != len(namen):
        raise ApiFout('Twee labels hebben dezelfde naam.')
    if len(labels) > 8:
        raise ApiFout('Houd het overzichtelijk: hooguit 8 labels (Microsoft raadt er 5 aan).')
    return labels


@api('pr.labels.zet')
def pr_labels_zet(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik
    from .h_projectwerk import _bewaar, _lock, lees
    _zet_auth(c)
    pid = int(b['projectId'])
    pl = b.get('plan') or {}
    labels = schoon_labels(pl.get('labels'))
    status = pl.get('status') if pl.get('status') in STATUS else 'concept'
    door = _ik(c)
    schoon = {'profile': str(pl.get('profile') or 'algemeen'), 'labels': labels,
              'settings': {k: (pl.get('settings') or {}).get(k, v) for k, v in INSTELLINGEN.items()},
              'impact': {k: str((pl.get('impact') or {}).get(k) or '')[:400] for k, _, _ in IMPACT},
              'rollout': {k: str((pl.get('rollout') or {}).get(k) or '')[:300] for k in ('pilot', 'date', 'training', 'communicatie')},
              'status': status, 'by': door.get('name') or '', 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
    with _lock:
        st = lees(pid, True)
        if (st.get('labels') or {}).get('applied'):   # v2.145: in Microsoft 365 gezet blijft bewaard
            schoon['applied'] = st['labels']['applied']
        st['labels'] = schoon
        _bewaar(pid, st)
    try:
        from .h_documentatie import plan
        plan(pid, 'labelplan')
    except Exception:  # noqa: BLE001
        pass
    c.L(f"Labelplan van project {pid} opgeslagen ({STATUS_NL[status]}, {len(labels)} labels).")
    return {'plan': schoon}


def tekst(pl: dict) -> list[str]:
    """Voor het feitendocument in IT Glue."""
    if not pl:
        return []
    r = [f"# Labelplan gevoeligheidslabels ({STATUS_NL.get(pl.get('status'), '')}, {pl.get('by') or ''} {pl.get('at') or ''})"]
    for x in pl.get('labels') or []:
        bes = ', '.join(y for y in (x.get('marking'), 'versleuteld' if x.get('encrypt') else '', 'alleen intern' if x.get('internalOnly') else '',
                                    f"extern delen: {x.get('external')}" if x.get('external') else '') if y)
        r.append(f"- {x['name']}: {x.get('when')} Voorbeelden: {x.get('examples')}. Bescherming: {bes or 'geen'}.")
    s = pl.get('settings') or {}
    r.append(f"- Standaardlabel documenten: {s.get('defaultDoc') or 'geen'}; mail: {s.get('defaultMail') or 'geen'}; verplicht labelen: {'ja' if s.get('mandatory') else 'nee'}; "
             f"reden bij verlagen: {'ja' if s.get('justify') else 'nee'}; labels voor Teams/sites: {'ja' if s.get('containers') else 'nee'}; automatisch labelen: {'ja' if s.get('auto') else 'nee'}.")
    for k, q, _ in IMPACT:
        if (pl.get('impact') or {}).get(k):
            r.append(f"- Impact - {q} {pl['impact'][k]}")
    ro = pl.get('rollout') or {}
    if any(ro.values()):
        r.append(f"- Uitrol: proefgroep {ro.get('pilot') or '-'}, datum {ro.get('date') or '-'}, training {ro.get('training') or '-'}, communicatie {ro.get('communicatie') or '-'}.")
    return r + ['']


# ---------------------------------------------------------------- PDF
def maak_pdf(pl: dict, project: dict, soort: str, door: dict) -> tuple[bytes, str]:
    from fpdf import FPDF

    from .h_projectklant import _justdata, _lang
    from .h_rapport import CYAAN, GRIJS, LEI, MAP, NAVY
    licht, rand = (244, 247, 250), (214, 222, 232)
    j = _justdata()
    L, R = 16, 194
    W = R - L
    klant = project.get('company') or ''
    voor_mw = soort == 'medewerkers'
    titel = 'Welk label kies ik?' if voor_mw else 'Labelplan gevoeligheidslabels'

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            self.cell(W * 0.75, 4, f"{j.get('handelsnaam') or j.get('naam') or 'Justdata'}  ·  {titel}  ·  {klant}")
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(L, 18, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f'{titel} - {klant}')
    p.add_page()
    hex_ = lambda h: tuple(int(h.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)) if re.match(r'^#[0-9a-fA-F]{6}$', h or '') else CYAAN  # noqa: E731

    def ruimte(n):
        if p.get_y() + n > p.h - 22:
            p.add_page()

    def kop(t):
        ruimte(20)
        p.ln(3)
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*NAVY)
        p.cell(W, 7, t, new_x='LMARGIN', new_y='NEXT')
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.7)
        p.line(L, p.get_y() + 0.5, L + 14, p.get_y() + 0.5)
        p.set_line_width(0.2)
        p.ln(3.5)

    def alinea(t, grootte=9.6):
        p.set_font('Lato', '', grootte)
        p.set_text_color(*LEI)
        p.multi_cell(W, 5, t, new_x='LMARGIN', new_y='NEXT')
        p.ln(1.5)

    p.image(str(MAP / 'logo.png'), x=L, y=12, h=11)
    p.set_font('Lato', '', 8.5)
    p.set_text_color(*GRIJS)
    p.set_xy(100, 14)
    p.cell(R - 100, 4, _lang(datetime.now().strftime('%Y-%m-%d')), align='R')
    p.set_y(32)
    p.set_font('Lato', 'B', 9)
    p.set_text_color(*CYAAN)
    p.cell(W, 5, 'INSTRUCTIE VOOR MEDEWERKERS' if voor_mw else 'VOORSTEL EN AFSPRAKEN', new_x='LMARGIN', new_y='NEXT')
    p.set_font('LatoBlack', '', 21)
    p.set_text_color(*NAVY)
    p.multi_cell(W, 9.5, titel, new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 10.5)
    p.set_text_color(*LEI)
    p.cell(W, 6, klant, new_x='LMARGIN', new_y='NEXT')
    p.ln(3)
    if voor_mw:
        alinea('Documenten en e-mails krijgen een label dat zegt hoe gevoelig de inhoud is. Het label beschermt de informatie: sommige labels zetten een '
               'tekst op het document of versleutelen het, zodat alleen de juiste mensen het kunnen openen. Kies het label dat past bij de inhoud. Twijfel je? '
               'Kies dan het zwaardere label.')
    else:
        alinea('Gevoeligheidslabels geven aan hoe gevoelig een document of e-mail is en zorgen dat de bescherming automatisch meegaat, ook als het bestand '
               'wordt gedeeld of gedownload. Hieronder staat het voorstel voor uw organisatie: welke labels er komen, wat elk label doet, wat medewerkers '
               'ervan merken en hoe de invoering verloopt. Een goede voorbereiding voorkomt dat het werk wordt verstoord.')
    kop('De labels')
    for x in pl.get('labels') or []:
        bes = [y for y in (x.get('marking'), 'Versleuteld: alleen bevoegden kunnen openen' if x.get('encrypt') else '', 'Alleen binnen de organisatie' if x.get('internalOnly') else '',
                           f"Delen met externen: {x.get('external')}" if x.get('external') else '') if y]
        regels = [f"Wanneer: {x.get('when')}", f"Voorbeelden: {x.get('examples')}"] + ([f"Wat er gebeurt: {'; '.join(bes)}."] if bes else [])
        p.set_font('Lato', '', 9)
        h = 9 + sum(len(p.multi_cell(W - 14, 4.6, r, dry_run=True, output='LINES')) * 4.6 for r in regels)
        ruimte(h + 3)
        y = p.get_y()
        p.set_fill_color(*licht)
        p.set_draw_color(*rand)
        p.rect(L, y, W, h, style='DF', round_corners=True, corner_radius=2)
        p.set_fill_color(*hex_(x.get('color')))
        p.rect(L, y, 3, h, style='F')
        p.set_xy(L + 7, y + 2.5)
        p.set_font('LatoBlack', '', 11.5)
        p.set_text_color(*NAVY)
        p.cell(W - 14, 5.5, x['name'], new_x='LMARGIN', new_y='NEXT')
        for r in regels:
            p.set_x(L + 7)
            p.set_font('Lato', '', 9)
            p.set_text_color(*LEI)
            p.multi_cell(W - 14, 4.6, r, new_x='LMARGIN', new_y='NEXT')
        p.set_y(y + h + 3)
    s = pl.get('settings') or {}
    if voor_mw:
        kop('Zo kies je een label')
        for t_, stappen in (('Outlook (nieuwe e-mail)', 'Klik bovenin op "Gevoeligheid" (het schildje) en kies het label. Bij een versleuteld label kan de ontvanger '
                             'de mail alleen openen met zijn account of een eenmalige code.'),
                            ('Word, Excel en PowerPoint', 'Klik in het lint op "Gevoeligheid" (Start > Gevoeligheid) en kies het label. Het label blijft bij het bestand, '
                             'ook als je het opslaat of deelt.'),
                            ('Teams en SharePoint', 'Een team of site kan een label hebben; dan bepaalt dat label wie erbij kan. Vraag de eigenaar of de servicedesk bij twijfel.'),
                            ('Op de telefoon', 'In de Outlook- en Office-apps tik je op de drie puntjes of het schildje en kies je "Gevoeligheid".')):
            p.set_font('Lato', 'B', 9.8)
            p.set_text_color(*NAVY)
            ruimte(14)
            p.cell(W, 5.4, t_, new_x='LMARGIN', new_y='NEXT')
            alinea(stappen, 9.2)
        kop('Goed om te weten')
        punten = [f"Nieuwe documenten krijgen standaard het label {s['defaultDoc']}; pas het aan als de inhoud gevoeliger is." if s.get('defaultDoc') else '',
                  __import__('m365beheer.h_labeluitleg', fromlist=['x']).verplicht_tekst(s) if s.get('mandatory') else '',
                  'Kies je een lager label dan er stond, dan vraagt Office om een korte reden.' if s.get('justify') else '',
                  'Lukt iets niet, bijvoorbeeld een externe partij die een bericht niet kan openen? Neem contact op met de servicedesk.']
        for t_ in [x for x in punten if x]:
            alinea(f'- {t_}', 9.2)
    else:
        kop('Instellingen')
        for t_ in (f"Standaardlabel voor nieuwe documenten: {s.get('defaultDoc') or 'geen'}.", f"Standaardlabel voor e-mail: {s.get('defaultMail') or 'geen'}.",
                   f"Verplicht labelen: {'ja' if s.get('mandatory') else 'nee'}.", f"Reden opgeven bij een lager label: {'ja' if s.get('justify') else 'nee'}.",
                   f"Labels voor Teams en SharePoint-sites: {'ja' if s.get('containers') else 'nee'}.",
                   f"Automatisch labelen (bijv. herkennen van BSN): {'ja (vraagt een extra licentie)' if s.get('auto') else 'nee'}."):
            alinea(f'- {t_}', 9.2)
        kop('Wat betekent dit voor uw organisatie?')
        for k, q, tip in IMPACT:
            antw = (pl.get('impact') or {}).get(k)
            p.set_font('Lato', 'B', 9.4)
            p.set_text_color(*NAVY)
            ruimte(16)
            p.multi_cell(W, 5, q, new_x='LMARGIN', new_y='NEXT')
            alinea((f'Uw situatie: {antw}. ' if antw else '') + tip, 9)
        ro = pl.get('rollout') or {}
        kop('Invoering')
        alinea(f"Eerst een proefgroep ({ro.get('pilot') or 'nader te bepalen'}), daarna iedereen{' vanaf ' + ro['date'] if ro.get('date') else ''}. "
               f"Training en uitleg: {ro.get('training') or 'een korte instructie voor alle medewerkers (bijgevoegd bij de invoering)'}. "
               f"Communicatie naar de medewerkers: {ro.get('communicatie') or 'in overleg'}.", 9.4)
        alinea('Graag ontvangen wij uw akkoord op dit labelplan. Daarna richten wij de labels in en ontvangen uw medewerkers een duidelijke instructie.', 9.4)
    ruimte(22)
    p.ln(4)
    tel = str(j.get('servicedeskTel') or '')
    alinea(f"Vragen? Neem contact op met {door.get('name') or 'Justdata'}" + (f" ({door['mail']})" if door.get('mail') else '') + (f' of bel {tel}.' if tel else '.'), 9.2)
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-')[:50] or 'klant'
    return bytes(p.output()), f"{'Instructie-labels' if voor_mw else 'Labelplan'}-{veilig}-{datetime.now():%Y-%m-%d}.pdf"


def pdf_voor(c: Ctx, pid: int, soort: str, door: dict) -> tuple[bytes, str]:
    from .context import API
    from .h_projectwerk import lees
    pl = lees(pid).get('labels')
    if not pl:
        raise ApiFout('Maak eerst het labelplan.')
    tp = tenant_afwijking(pl) if soort == 'medewerkers' else None
    if tp:   # v2.161.12: instructie aan de medewerkers = wat echt in Microsoft 365 staat
        pl = {**pl, 'labels': tp['labels'], 'settings': {**(pl.get('settings') or {}), **tp['settings']}}
    d = API['pr.project'](c, {'id': pid})
    return maak_pdf(pl, d['project'], soort, door)


@api('pr.labels.pdf')
def pr_labels_pdf(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik, _openen
    _zet_auth(c)
    data, naam = pdf_voor(c, int(b['projectId']), 'medewerkers' if b.get('kind') == 'medewerkers' else 'klant', _ik(c))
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
    return {'path': str(pad), 'name': pad.name}
