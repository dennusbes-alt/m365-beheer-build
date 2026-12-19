"""Baselines fase 4: SharePoint voor alle klanten tegelijk en het klantrapport (PDF).

- `bl.sp.overzicht` (klus): per klant de deelinstelling van de organisatie en alle sites (delen, opslag, eigenaar) via dezelfde functies als
  Samenwerken > SharePoint (h_sharepoint.sp_sites); `bl.sp.delen` (klus) zet de deelinstelling van gekozen sites bij meerdere klanten tegelijk.
- `bl.rapport.pdf` (één klant, live gemeten) en `bl.rapport.alle` (klus, map in Downloads): score per baseline, per onderdeel in gewone taal
  met normverwijzing, afwijkingen en wat eraan te doen is, geaccepteerde afwijkingen met reden, organisatorische punten van normenkaders,
  wijzigingen in de periode (historie) en wat Business Premium zou toevoegen. Zelfde huisstijl als de andere rapporten (fpdf2, Lato).
NIET getest met een echte klant.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import h_baselines as H
from . import klussen
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
STATUS_NL = {'ok': 'In orde', 'afwijking': 'Afwijking', 'rapport': 'Alleen rapporteren', 'geaccepteerd': 'Bewust anders', 'nvt': 'Niet in licentie',
             'onbekend': 'Niet te meten'}


# ------------------------------------------------------------------------------------------------ SharePoint over alle klanten
@api('bl.sp.overzicht')
def bl_sp_overzicht(c: Ctx, b: dict) -> dict:
    """{tids?}: deelinstellingen en sites van de gekozen klanten (standaard: alle klanten met een baseline)."""
    from .h_sharepoint import eigenaren, sp_sites
    toe = H._laad(c).get('toewijzing') or {}
    tids = [str(x) for x in b.get('tids') or [] if x] or sorted(toe)
    if not tids:
        raise ApiFout('Kies klanten (of wijs eerst baselines toe).')

    def een(sub: Ctx, tid: str) -> dict:
        k = H._ctx_klant(sub, tid, H._naam(c, tid))
        klussen.stap(k, 'Sites lezen', 0.3)
        r = sp_sites(k, {'fresh': True})
        sites = [dict(x) for x in r['sites']]
        klussen.stap(k, 'Eigenaren lezen', 0.6)
        eigenaren(k, sites)
        return {'tid': tid, 'tenantSharing': r.get('tenantSharing'), 'tenantSharingText': r.get('tenantSharingText') or '', 'sites': sites[:2000],
                'n': f"{len(sites)} sites", 'anyone': sum(1 for s in sites if s.get('sharing') == 2),
                'noOwner': sum(1 for s in sites if not s.get('owner') and not s.get('system')),
                'full': sum(1 for s in sites if s.get('maxMb') and s['usedMb'] >= 0.9 * s['maxMb']),
                'usedGb': round(sum(s['usedMb'] for s in sites) / 1024, 1), 'options': r.get('options') or []}
    return klussen.start(c, 'SharePoint bij alle klanten', tids, een, lambda t: H._naam(c, t), tegelijk=4)


@api('bl.sp.delen')
def bl_sp_delen(c: Ctx, b: dict) -> dict:
    """{items: [{tid, url}], value}: deelinstelling van sites bij meerdere klanten tegelijk (per klant na elkaar)."""
    from .h_sharepoint import DELEN, sp_sharing_set
    waarde = int(b.get('value') if b.get('value') is not None else -1)
    if waarde not in DELEN:
        raise ApiFout('Kies een deelinstelling.')
    per: dict[str, list[str]] = {}
    for x in b.get('items') or []:
        if x.get('tid') and x.get('url'):
            per.setdefault(str(x['tid']), []).append(str(x['url']))
    if not per:
        raise ApiFout('Kies een of meer sites.')

    def een(sub: Ctx, tid: str) -> dict:
        k = H._ctx_klant(sub, tid, H._naam(c, tid))
        goed, fout = 0, []
        for i, url in enumerate(per[tid]):
            klussen.stap(k, url[-60:], i / max(1, len(per[tid])))
            try:
                sp_sharing_set(k, {'url': url, 'value': waarde})
                goed += 1
            except ApiFout as e:
                fout.append(f'{url}: {e}')
        if fout and not goed:
            raise ApiFout('; '.join(fout)[:400])
        return {'tid': tid, 'n': f'{goed} site(s)', 'problems': fout}
    c.L(f"Deelinstelling '{DELEN[waarde][1]}' voor {sum(len(v) for v in per.values())} site(s) bij {len(per)} klant(en).")
    return klussen.start(c, 'SharePoint: delen instellen', list(per), een, lambda t: H._naam(c, t), tegelijk=3)


# ------------------------------------------------------------------------------------------------ rapport
def _gegevens(c: Ctx, tid: str, dagen: int) -> dict:
    from .h_baselinebewaking import _hist_lees
    k = H.bl_klant(c, {'tid': tid})
    try:
        hist = _hist_lees(tid)
    except Exception as e:  # noqa: BLE001 - zonder historie gaat het rapport gewoon door
        log.info('Baselinerapport historie: %s', e)
        hist = []
    van = (datetime.now(timezone.utc) - timedelta(days=dagen)).isoformat()
    k['history'] = [e for e in hist if str(e.get('at') or '') >= van][:60]
    k['days'] = dagen
    return k


def _bestandsnaam(naam: str) -> str:
    return re.sub(r'[^\w\- ]', '', naam).strip().replace(' ', '-')[:60] or 'klant'


def maak_pdf(d: dict) -> bytes:
    from fpdf import FPDF

    from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum
    kleur = {'ok': GROEN, 'afwijking': ROOD, 'rapport': ORANJE, 'geaccepteerd': BLAUW, 'nvt': GRIJS, 'onbekend': GRIJS}
    nu = datetime.now()
    klant = d['name']

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Beveiligingsbaseline {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(18, 18, 18)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    W = p.epw

    def mc(*a, **k):
        return p.multi_cell(*a, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', **k})

    def kop(t, g=16, kl=NAVY, voor=4):
        if p.get_y() > 245:
            p.add_page()
        p.ln(voor)
        p.set_font('LatoBlack', '', g)
        p.set_text_color(*kl)
        mc(W, g * 0.5, t)
        p.ln(2)

    def tekst(t, g=10, kl=LEI, st='', h=5.2):
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(W, h, '' if t is None else str(t))

    def tegels(rij):
        w = (W - 4 * (len(rij) - 1)) / len(rij)
        y = p.get_y()
        for i, (lab, waarde, kl) in enumerate(rij):
            x = p.l_margin + i * (w + 4)
            p.set_fill_color(244, 247, 250)
            p.rect(x, y, w, 22, 'F')
            p.set_fill_color(*kl)
            p.rect(x, y, 1.6, 22, 'F')
            p.set_xy(x + 5, y + 3)
            p.set_font('LatoBlack', '', 16)
            p.set_text_color(*kl)
            p.cell(w - 6, 8, str(waarde))
            p.set_xy(x + 5, y + 12)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*LEI)
            p.cell(w - 6, 6, lab[:40])
        p.set_y(y + 26)

    def regel(status: str, titel: str, uitleg: str, ref: str = ''):
        """Eén onderdeel: gekleurd label, titel, uitleg (en normverwijzing)."""
        if p.get_y() > 262:
            p.add_page()
        y = p.get_y()
        p.set_fill_color(*kleur.get(status, GRIJS))
        p.rect(p.l_margin, y + 1, 1.4, 4.2, 'F')
        p.set_xy(p.l_margin + 3.5, y)
        p.set_font('Lato', 'B', 9.5)
        p.set_text_color(*LEI)
        p.cell(W - 40, 6, titel[:95])
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*kleur.get(status, GRIJS))
        p.cell(36.5, 6, STATUS_NL.get(status, status), align='R')
        p.ln(6)
        p.set_x(p.l_margin + 3.5)
        p.set_font('Lato', '', 8.5)
        p.set_text_color(*GRIJS)
        p.multi_cell(W - 3.5, 4.4, uitleg + (f'  [{ref}]' if ref else ''), new_x='LMARGIN', new_y='NEXT')
        p.ln(1.5)

    # ------------------------------------------------ voorblad
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 92, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=21, y=22, h=16)
    p.set_xy(18, 52)
    p.set_font('LatoBlack', '', 26)
    p.set_text_color(255, 255, 255)
    mc(W, 11, 'Beveiligingsbaseline\nMicrosoft 365')
    p.set_xy(18, 104)
    p.set_font('Lato', '', 11)
    p.set_text_color(*GRIJS)
    p.cell(0, 6, 'Opgesteld voor')
    p.set_xy(18, 111)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    mc(W, 9, klant)
    p.ln(6)
    for k, v in (('Datum', _nl_datum(nu)), ('Baseline(s)', ', '.join(x['name'] for x in d['baselines']) or '-'),
                 ('Licentie', d.get('product') or '-'), ('Opgesteld door', 'Justdata')):
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(46, 7, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(W - 46, 7, v)

    regels = d['rules']
    afw = [r for r in regels if r['status'] in ('afwijking', 'rapport')]
    # ------------------------------------------------ samenvatting
    p.add_page()
    kop('1. Samenvatting', 18)
    tekst('Een baseline is de vaste beveiligingsinrichting die Justdata voor Microsoft 365 hanteert: aanmelden met MFA, veilige e-mail, veilig '
          'delen van bestanden en beheerde computers. Dit rapport laat zien in hoeverre uw omgeving daaraan voldoet. Onderdelen die niet in uw '
          'licentie zitten, tellen niet mee in de score.')
    p.ln(3)
    rij = [(x['name'], f"{x['score']}%" if x.get('score') is not None else '-', GROEN if (x.get('score') or 0) >= 90 else ORANJE if (x.get('score') or 0) >= 70 else ROOD)
           for x in d['baselines']]
    rij.append(('Aandachtspunten', len(afw), GROEN if not afw else ORANJE))
    for i in range(0, len(rij), 3):
        tegels(rij[i:i + 3])
    for x in d['baselines']:
        if x.get('org'):
            tekst(f"{x['name']}: {x['org']['done']} van de {x['org']['total']} organisatorische maatregelen zijn afgerond (zie hoofdstuk 4).", 9.5)
    tekst('Alle technische onderdelen zijn ingericht.' if not afw else
          f'{len(afw)} onderdeel/onderdelen vragen nog aandacht; in hoofdstuk 2 staat per onderdeel wat er speelt en wat Justdata doet.', 10, NAVY, 'B')

    # ------------------------------------------------ aandachtspunten
    kop('2. Aandachtspunten', 15)
    if not afw:
        tekst('Er zijn geen afwijkingen.')
    for r in afw:
        uitleg = r['text'] + (' ' + r['what'] if r.get('what') else '')
        if r['status'] == 'rapport':
            uitleg += ' Het beleid kijkt nu eerst een week mee zonder iemand te blokkeren; daarna zet Justdata het aan.'
        regel(r['status'], r['title'], uitleg, ', '.join((r.get('refs') or {}).values()))

    # ------------------------------------------------ alle onderdelen per gebied
    kop('3. Alle onderdelen', 15)
    gebieden: dict[str, list] = {}
    for r in regels:
        gebieden.setdefault(r['product'], []).append(r)
    for gebied, lijst in gebieden.items():
        ok = sum(1 for r in lijst if r['status'] in ('ok', 'geaccepteerd'))
        tel = sum(1 for r in lijst if r['status'] not in ('nvt', 'onbekend'))
        kop(f'{gebied}  ({ok} van {tel} in orde)', 12, NAVY, 2)
        for r in sorted(lijst, key=lambda r: ['afwijking', 'rapport', 'geaccepteerd', 'ok', 'onbekend', 'nvt'].index(r['status'])
                        if r['status'] in STATUS_NL else 9):
            uitleg = r['text']
            if r['status'] == 'geaccepteerd' and r.get('accepted'):
                uitleg += f" Bewust anders: {r['accepted'].get('reason')}"
            regel(r['status'], r['title'], uitleg, ', '.join((r.get('refs') or {}).values()))

    # ------------------------------------------------ organisatorische maatregelen
    h = 4
    if d.get('manual'):
        kop(f'{h}. Organisatorische maatregelen', 15)
        h += 1
        tekst('Een normenkader vraagt meer dan techniek. Deze punten regelt de organisatie zelf (eventueel met hulp van Justdata).', 9.5, GRIJS)
        for m in d['manual']:
            kop(m['baselineName'], 12, NAVY, 2)
            for it in m['items']:
                regel('ok' if it.get('done') else 'afwijking', it['title'], (it.get('note') or ('Afgerond.' if it.get('done') else 'Nog te doen.')),
                      it.get('ref') or '')

    # ------------------------------------------------ wijzigingen
    kop(f'{h}. Wijzigingen in de afgelopen {d["days"]} dagen', 15)
    h += 1
    if not d.get('history'):
        tekst('Er zijn in deze periode geen wijzigingen vastgelegd.')
    for e in d.get('history') or []:
        try:
            wanneer = datetime.fromisoformat(e['at']).astimezone().strftime('%d-%m-%Y')
        except (KeyError, ValueError):
            wanneer = ''
        regel('afwijking' if e.get('serious') else 'ok' if e.get('kind') in ('hersteld', 'herstel', 'teruggezet') else 'rapport',
              f"{wanneer}  {e.get('text') or ''}", '; '.join((e.get('details') or [])[:6])[:600])

    # ------------------------------------------------ advies
    if d.get('premiumAdds'):
        kop(f'{h}. Wat Microsoft 365 Business Premium toevoegt', 15)
        tekst('Deze onderdelen van de baseline zitten niet in uw huidige licentie. Met Business Premium (of de losse uitbreiding) kan Justdata '
              'ze ook inrichten:')
        p.ln(1)
        for t in d['premiumAdds']:
            tekst(f'-  {t}', 9.5)
    return bytes(p.output())


def _opslaan(data: bytes, naam: str, map_: Path | None = None) -> Path:
    basis = map_ or (Path.home() / 'Downloads')
    if not basis.is_dir():
        basis = Path.home()
    pad = basis / f'Baselinerapport-{_bestandsnaam(naam)}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = pad.with_name(f'Baselinerapport-{_bestandsnaam(naam)}-{datetime.now():%Y-%m-%d}-{n}.pdf')
        n += 1
    pad.write_bytes(data)
    return pad


@api('bl.rapport.pdf')
def bl_rapport_pdf(c: Ctx, b: dict) -> dict:
    """{tid, days?}: klantrapport (live gemeten) in Downloads, direct geopend."""
    from .h_rapport import _openen
    tid = str(b.get('tid') or '')
    if not tid:
        raise ApiFout('Kies een klant.')
    d = _gegevens(c, tid, int(b.get('days') or 90))
    if not d['baselines']:
        raise ApiFout('Deze klant heeft nog geen baseline.')
    pad = _opslaan(maak_pdf(d), d['name'])
    c.L(f'Baselinerapport opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}


@api('bl.rapport.alle')
def bl_rapport_alle(c: Ctx, b: dict) -> dict:
    """{tids?, days?}: rapport voor elke klant (met een baseline) in één map in Downloads."""
    toe = H._laad(c).get('toewijzing') or {}
    tids = [str(x) for x in b.get('tids') or [] if x in toe] or sorted(toe)
    if not tids:
        raise ApiFout('Er zijn nog geen klanten met een baseline.')
    basis = Path.home() / 'Downloads'
    map_ = (basis if basis.is_dir() else Path.home()) / f'Baselinerapporten-{datetime.now():%Y-%m-%d}'
    map_.mkdir(parents=True, exist_ok=True)
    dagen = int(b.get('days') or 90)

    def een(sub: Ctx, tid: str) -> dict:
        d = _gegevens(sub, tid, dagen)
        pad = _opslaan(maak_pdf(d), d['name'], map_)
        return {'tid': tid, 'n': pad.name}
    c.L(f'Baselinerapporten voor {len(tids)} klant(en) in {map_}')
    uit = klussen.start(c, 'Baselinerapporten', tids, een, lambda t: H._naam(c, t), tegelijk=3)
    uit['folder'] = str(map_)
    return uit
