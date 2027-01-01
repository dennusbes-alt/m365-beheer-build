"""v2.163.9: nulmeting en voortgangsrapport (PDF) voor de Standaardinrichting (Intune) en de Inrichting NEN 7510 / NIS2.

- `ir.stand {kind}`: de vastgelegde nulmeting van deze klant voor die soort (datum, door wie, score), of niets.
- `ir.nulmeting {kind}`: meet vers (std.stand / cstd.stand), legt de stand vast als nulmeting (gedeeld in de verborgen lijst, per klant per
  soort; een nieuwe nulmeting vervangt de oude) en maakt de PDF 'Nulmeting'.
- `ir.rapport {kind}`: meet vers en maakt het voortgangsrapport: de stand nu, en ten opzichte van de nulmeting wat beter is geworden,
  wat achteruit ging en wat nog open staat. Zonder nulmeting is het een rapport van de huidige stand.
Soorten: 'std' (Standaardinrichting), 'mac' (Standaardinrichting Mac), 'nen' (NEN 7510), 'nis2' (NIS2). PDF in Downloads, direct geopend; zelfde huisstijl als het
baselinerapport (fpdf2, Lato, logo).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from .clients import ApiFout
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')

SOORTEN = {
    'std': ('Standaardinrichting', 'Standaardinrichting computers (Intune)', 'Standaardinrichting'),
    'mac': ('Standaardinrichting Mac', 'Standaardinrichting Macs (Intune)', 'Standaardinrichting-Mac'),
    'nen': ('NEN 7510', 'Inrichting Microsoft 365 volgens NEN 7510', 'NEN7510'),
    'nis2': ('NIS2', 'Inrichting Microsoft 365 volgens NIS2', 'NIS2'),
}
METING = 'inrichting-metingen-'
DEEL_NL = {'ok': 'In orde', 'deels': 'Deels geregeld', 'mist': 'Nog inrichten', 'anders': 'Wijkt af', 'onbekend': 'Niet te lezen'}
PUNT_NL = {'ok': 'In orde', 'warn': 'Aandacht', 'err': 'Ontbreekt', 'unknown': 'Niet te meten'}
STD_PUNT = {'ok': 'ok', 'mist': 'err', 'deels': 'warn', 'dubbel': 'warn', 'anders': 'warn', 'onbekend': 'unknown'}
CA_PUNT = {'ok': ('ok', 'staat aan'), 'report': ('warn', 'kijkt alleen mee (alleen rapporteren)'), 'off': ('err', 'staat uit'),
           'missing': ('err', 'nog niet aanwezig')}
RANG = {'ok': 3, 'warn': 1, 'err': 0, 'unknown': -1}
INTRO = {
    'std': 'De Standaardinrichting is de vaste manier waarop Justdata Windows-computers inricht via Microsoft Intune: updates, '
           'Autopilot, Office en andere apps, OneDrive, beleid voor Office en Edge, Windows Hello en BitLocker-versleuteling.',
    'mac': 'De Standaardinrichting Mac is de vaste manier waarop Justdata Macs inricht via Microsoft Intune: inloggen met het werkaccount, '
           'updates, FileVault-versleuteling, firewall, schermvergrendeling, Office en andere apps, OneDrive en beheer op afstand.',
    'nen': 'NEN 7510 is de norm voor informatiebeveiliging in de zorg. Dit rapport gaat over de technische maatregelen in Microsoft 365 '
           'die de norm vraagt: aanmelden met MFA, veilige e-mail, veilig delen, logging, beheer van accounts en apparaten en '
           'classificatie van gegevens.',
    'nis2': 'NIS2 is de Europese richtlijn voor de digitale weerbaarheid van organisaties. Dit rapport gaat over de technische maatregelen in '
            'Microsoft 365 die daarbij horen: aanmelden met MFA, veilige e-mail, veilig delen, logging, beheer van accounts en apparaten '
            'en classificatie van gegevens.',
}


def _soort(b: dict) -> str:
    k = str(b.get('kind') or '')
    if k not in SOORTEN:
        raise ApiFout('Onbekende soort rapport.')
    return k


def _ik(c: Ctx) -> str:
    a = c.staat.auth.account or {}
    return str(a.get('name') or a.get('username') or '')


# ------------------------------------------------------------------------------------------------ meten en gelijk trekken
def _meten(c: Ctx, soort: str) -> dict:
    """Verse meting in één vorm voor beide schermen: score, kerncijfers en per onderdeel de punten (status ok/warn/err/unknown)."""
    if soort in ('std', 'mac'):
        d = API['std.stand' if soort == 'std' else 'mstd.stand'](c, {'fresh': True})
        delen = []
        for p in d.get('parts') or []:
            punten = [{'k': x.get('text') or '', 't': x.get('text') or '', 'x': x.get('why') or '', 's': STD_PUNT.get(x.get('s'), 'unknown'), 'r': ''}
                      for x in p.get('points') or []]
            delen.append({'k': p['key'], 't': p['title'], 'w': p.get('what') or '', 'n': p.get('notice') or '', 'm': '',
                          's': p.get('state') or 'onbekend', 'p': punten})
        bl = d.get('bitlocker') or {}
        lic = d.get('license') or {}
        kpi = [['Onderdelen in orde', f"{sum(p['s'] == 'ok' for p in delen)} van {len(delen)}"],
               ['Windows-computers in Intune', str(d.get('devices') or 0)],
               ['Schijven versleuteld (BitLocker)', f"{bl.get('encrypted', 0)} van {bl.get('total', 0)}" if bl.get('total') else '-'],
               ['Zonder herstelsleutel in Entra', str(len(bl.get('noKey') or [])) if bl.get('readable') else 'niet te lezen']]
        if soort == 'mac':
            macs, cert = d.get('macs') or [], d.get('cert') or {}
            kpi = [kpi[0], ['Macs in Intune', str(len(macs))], ['Schijven versleuteld (FileVault)', f"{sum(m['encrypted'] for m in macs)} van {len(macs)}" if macs else '-'],
                   ['Apple-certificaat', {'ok': 'In orde', 'bijna': 'Bijna verlopen', 'verlopen': 'Verlopen', 'mist': 'Ontbreekt'}.get(cert.get('state'), 'Niet te lezen')]]
        if soort == 'std' and lic.get('premium'):
            kpi.append(['Business Premium in gebruik', f"{lic.get('used', 0)} van {lic.get('seats', 0)}"])
        uit = {'score': _score(delen), 'parts': delen, 'kpi': kpi}
        if not lic.get('intune'):
            uit['note'] = ('Deze klant heeft (nog) geen licentie met Intune. Die zit in Microsoft 365 Business Premium; zonder die licentie '
                           'kan dit niet worden ingericht.')
        return uit
    d = API['cstd.stand'](c, {'profile': soort, 'fresh': True})
    delen = []
    for p in d.get('parts') or []:
        punten = [{'k': x.get('key') or x.get('title') or '', 't': x.get('title') or '', 'x': x.get('text') or '',
                   's': x.get('status') if x.get('status') in PUNT_NL else 'unknown', 'r': x.get('ref') or ''} for x in p.get('points') or []]
        for a in p.get('actions') or []:
            if str(a.get('key') or '').startswith('ca_'):
                s, tekst = CA_PUNT.get(a.get('state') or 'missing', CA_PUNT['missing'])
                punten.append({'k': 'ca:' + a['key'], 't': f"Voorwaardelijke toegang: {a.get('title') or ''}", 'x': f"Beleid {tekst}.", 's': s, 'r': ''})
        delen.append({'k': p['key'], 't': p['title'], 'w': p.get('what') or '', 'n': p.get('notice') or '', 'm': p.get('manual') or '',
                      's': p.get('state') or 'onbekend', 'p': punten})
    kpi = [['Onderdelen in orde', f"{sum(p['s'] == 'ok' for p in delen)} van {len(delen)}"],
           ['Entra ID P1 (voorwaardelijke toegang)', 'Ja' if d.get('p1') else 'Nee'],
           ['Security Defaults', 'Aan' if d.get('securityDefaults') else 'Uit'],
           ['Noodaccounts', str(len(d.get('breakglass') or []))],
           ['Gebruikers', str(d.get('users') or 0)]]
    uit = {'score': int(d.get('score') or 0), 'parts': delen, 'kpi': kpi}
    if d.get('errors'):
        uit['note'] = f"Niet alles kon worden gelezen ({', '.join(d['errors'])}); die controles tellen niet mee in de score."
    return uit


def _score(delen: list) -> int:
    """Standaardinrichting heeft geen eigen score: in orde = 1, aandacht = 0,5, ontbreekt = 0; niet te meten telt niet mee."""
    w = {'ok': 1.0, 'warn': 0.5, 'err': 0.0}
    tel = [w[x['s']] for p in delen for x in p['p'] if x['s'] in w]
    return round(100 * sum(tel) / len(tel)) if tel else 0


def _compact(m: dict, c: Ctx) -> dict:
    """Wat er van een nulmeting bewaard wordt: genoeg om later te vergelijken en het rapport opnieuw te maken."""
    return {'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'by': _ik(c), 'name': c.t.naam, 'score': m['score'], 'kpi': m['kpi'],
            'parts': [{'k': p['k'], 't': p['t'], 's': p['s'], 'p': [{'k': x['k'][:200], 't': x['t'][:200], 's': x['s']} for x in p['p']]}
                      for p in m['parts']]}


# ------------------------------------------------------------------------------------------------ opslag (gedeeld, 16 emmers op tenant-ID)
def _emmer(tid: str) -> str:
    t = (tid or '0')[:1].lower()
    return METING + (t if t in '0123456789abcdef' else '0')


def _nulmeting(c: Ctx, soort: str, vers: bool = False) -> dict | None:
    from .h_backup import GEDEELD, _zet_auth
    _zet_auth(c)
    d = GEDEELD.lees_json(_emmer(c.t.id), 0 if vers else 60)
    x = ((d if isinstance(d, dict) else {}).get(c.t.id) or {}).get(soort)
    return x if isinstance(x, dict) else None


def _bewaar(c: Ctx, soort: str, meting: dict) -> None:
    from .h_backup import GEDEELD, Botsing, _zet_auth
    _zet_auth(c)
    titel = _emmer(c.t.id)
    for poging in range(5):
        w, tag = GEDEELD.lees_vers_tag(titel)
        try:
            d = json.loads(w) if w else {}
        except ValueError:
            d = {}
        if not isinstance(d, dict):
            d = {}
        d.setdefault(c.t.id, {})[soort] = meting
        try:
            GEDEELD.schrijf_als(titel, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega legde tegelijk een nulmeting vast; probeer het opnieuw.')


def _kort(x: dict | None) -> dict | None:
    return {'at': x.get('at'), 'by': x.get('by') or '', 'score': x.get('score')} if x else None


# ------------------------------------------------------------------------------------------------ vergelijken
def vergelijk(basis: dict, nu: dict) -> dict:
    """Per punt (zelfde onderdeel en sleutel) wat er sinds de nulmeting veranderde."""
    oud = {(p['k'], x['k']): x['s'] for p in basis.get('parts') or [] for x in p.get('p') or []}
    oud_deel = {p['k']: p['s'] for p in basis.get('parts') or []}
    beter, slechter, open_ = [], [], []
    for p in nu['parts']:
        for x in p['p']:
            was = oud.get((p['k'], x['k'][:200]))   # zo is de sleutel bewaard (_compact)
            item = {'part': p['t'], 't': x['t'], 'x': x['x'], 's': x['s'], 'was': was, 'r': x.get('r') or ''}
            if was is not None and RANG.get(x['s'], -1) > RANG.get(was, -1) and x['s'] != 'unknown':
                beter.append(item)
            elif was is not None and was != 'unknown' and RANG.get(x['s'], -1) < RANG.get(was, -1):
                slechter.append(item)
            if x['s'] in ('err', 'warn'):
                open_.append(item)
    delen = [{'t': p['t'], 'was': oud_deel.get(p['k']), 's': p['s']} for p in nu['parts']]
    return {'better': beter, 'worse': slechter, 'open': open_, 'parts': delen, 'scoreWas': basis.get('score'), 'at': basis.get('at'),
            'by': basis.get('by') or ''}


# ------------------------------------------------------------------------------------------------ PDF
def _datum(iso: str | None) -> str:
    from .h_rapport import _nl_datum
    try:
        return _nl_datum(datetime.fromisoformat(str(iso)).astimezone())
    except (TypeError, ValueError):
        return '-'


def maak_pdf(soort: str, klant: str, nu: dict, verg: dict | None, nulmeting: bool, door: str) -> bytes:
    from fpdf import FPDF

    from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum
    kort, lang, _ = SOORTEN[soort]
    kleur = {'ok': GROEN, 'warn': ORANJE, 'err': ROOD, 'unknown': GRIJS}
    deelkleur = {'ok': GROEN, 'deels': ORANJE, 'anders': ORANJE, 'mist': ROOD, 'onbekend': GRIJS}
    soortnaam = 'Nulmeting' if nulmeting else 'Voortgangsrapport'
    dag = _nl_datum(datetime.now())

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'{soortnaam} {kort}  |  {klant}  |  {dag}  |  Pagina {self.page_no()} van {{nb}}', align='R')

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

    def kop(t, g=16, kl=NAVY, voor=4, ruimte=30):
        if p.get_y() > 277 - ruimte:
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
            p.set_text_color(*LEI)
            p.cell(w - 6, 5, lab[:42])
            if sub:
                p.set_xy(x + 5, y + 17.5)
                p.set_font('Lato', '', 7.5)
                p.set_text_color(*GRIJS)
                p.cell(w - 6, 5, sub[:48])
        p.set_y(y + 29)

    def regel(status: str, titel: str, uitleg: str, rechts: str = '', kl=None):
        if p.get_y() > 262:
            p.add_page()
        kl = kl or kleur.get(status, GRIJS)
        y = p.get_y()
        p.set_fill_color(*kl)
        p.rect(p.l_margin, y + 1, 1.4, 4.2, 'F')
        p.set_xy(p.l_margin + 3.5, y)
        p.set_font('Lato', 'B', 9.5)
        p.set_text_color(*LEI)
        p.cell(W - 48, 6, titel[:90])
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*kl)
        p.cell(44.5, 6, rechts or PUNT_NL.get(status, status), align='R')
        p.ln(6)
        if uitleg:
            p.set_x(p.l_margin + 3.5)
            p.set_font('Lato', '', 8.5)
            p.set_text_color(*GRIJS)
            p.multi_cell(W - 3.5, 4.4, uitleg, new_x='LMARGIN', new_y='NEXT')
        p.ln(1.5)

    def tabel(kolommen: list[str], rijen: list[list[str]], breedtes: list[float]):
        if p.get_y() > 250:
            p.add_page()
        p.set_font('Lato', 'B', 8.5)
        p.set_text_color(*GRIJS)
        for k, b in zip(kolommen, breedtes):
            p.cell(b, 6, k)
        p.ln(6)
        p.set_draw_color(220, 226, 232)
        for r in rijen:
            if p.get_y() > 268:
                p.add_page()
            p.line(p.l_margin, p.get_y(), p.l_margin + sum(breedtes), p.get_y())
            for i, (v, b) in enumerate(zip(r, breedtes)):
                p.set_font('Lato', 'B' if i == 0 else '', 9)
                p.set_text_color(*LEI)
                p.cell(b, 6.5, str(v)[:60])
            p.ln(6.5)
        p.ln(2)

    def scorekleur(s):
        return GROEN if s >= 85 else ORANJE if s >= 60 else ROOD

    delen = nu['parts']
    ok_delen = sum(x['s'] == 'ok' for x in delen)
    open_ = [(d, x) for d in delen for x in d['p'] if x['s'] in ('err', 'warn')]
    # ------------------------------------------------ voorblad
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 92, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=21, y=22, h=16)
    p.set_xy(18, 52)
    p.set_font('LatoBlack', '', 26)
    p.set_text_color(255, 255, 255)
    mc(W, 11, f'{soortnaam}\n{lang}')
    p.set_xy(18, 104)
    p.set_font('Lato', '', 11)
    p.set_text_color(*GRIJS)
    p.cell(0, 6, 'Opgesteld voor')
    p.set_xy(18, 111)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    mc(W, 9, klant)
    p.ln(6)
    gegevens = [('Datum', dag), ('Onderwerp', lang)]
    if verg:
        gegevens.append(('Nulmeting van', _datum(verg['at'])))
    gegevens.append(('Opgesteld door', f'Justdata{" (" + door + ")" if door else ""}'))
    for k, v in gegevens:
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(46, 7, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(W - 46, 7, v)

    # ------------------------------------------------ samenvatting
    p.add_page()
    h = 1
    kop(f'{h}. Samenvatting', 18)
    tekst(INTRO[soort])
    p.ln(2)
    if nulmeting:
        tekst(f'Dit is de nulmeting: de stand van de omgeving op {dag}, vóórdat Justdata (verder) inricht. Na het inrichten laat het '
              'voortgangsrapport zien wat er sindsdien verbeterd is.', 9.5, GRIJS)
    elif verg:
        tekst(f'Dit rapport vergelijkt de stand van nu met de nulmeting van {_datum(verg["at"])}.', 9.5, GRIJS)
    else:
        tekst('Er is voor deze klant nog geen nulmeting vastgelegd; dit rapport laat daarom alleen de huidige stand zien.', 9.5, GRIJS)
    p.ln(3)
    score = int(nu['score'] or 0)
    sub = ''
    if verg and verg.get('scoreWas') is not None:
        v = score - int(verg['scoreWas'])
        sub = f"was {verg['scoreWas']}% ({'+' if v >= 0 else ''}{v})"
    tegels([('Score technische maatregelen', f'{score}%', scorekleur(score), sub),
            ('Onderdelen in orde', f'{ok_delen} van {len(delen)}', GROEN if ok_delen == len(delen) else ORANJE, ''),
            ('Open punten', len(open_), GROEN if not open_ else ORANJE, '')])
    if verg:
        tegels([('Verbeterd sinds de nulmeting', len(verg['better']), GROEN if verg['better'] else GRIJS, ''),
                ('Achteruitgegaan', len(verg['worse']), ROOD if verg['worse'] else GROEN, ''),
                ('Nog open', len(verg['open']), ORANJE if verg['open'] else GROEN, '')])
    if nu.get('note'):
        tekst(nu['note'], 9.5, ORANJE)
        p.ln(1)
    if not any(x['s'] != 'unknown' for d in delen for x in d['p']):
        tekst('Er kon niets worden gemeten; de score zegt daarom nog niets.', 10, ORANJE, 'B')
    elif not open_:
        tekst('Alle onderdelen die gemeten kunnen worden, staan goed.', 10, NAVY, 'B')
    else:
        tekst(f'{len(open_)} punt{"en vragen" if len(open_) != 1 else " vraagt"} nog aandacht; in hoofdstuk {3 if verg else 2} staat per punt wat er speelt.',
              10, NAVY, 'B')
    p.ln(2)
    if verg:
        bk = {k: v for k, v in (verg.get('kpiWas') or [])}
        tabel(['Kerncijfer', 'Nulmeting', 'Nu'], [[k, bk.get(k, '-'), v] for k, v in nu['kpi']], [W - 70, 35, 35])
    else:
        tabel(['Kerncijfer', 'Waarde'], [[k, v] for k, v in nu['kpi']], [W - 50, 50])

    # ------------------------------------------------ voortgang
    if verg:
        h += 1
        kop(f'{h}. Wat is er veranderd sinds de nulmeting', 15)
        tabel(['Onderdeel', 'Nulmeting', 'Nu'], [[x['t'], DEEL_NL.get(x['was'], '-') if x['was'] else '-', DEEL_NL.get(x['s'], x['s'])]
                                               for x in verg['parts']], [W - 76, 38, 38])
        kop('Verbeterd', 12, GROEN, 2)
        if not verg['better']:
            tekst('Geen punten verbeterd.', 9.5, GRIJS)
        for x in verg['better']:
            regel(x['s'], f"{x['part']}: {x['t']}", x['x'], f"{PUNT_NL.get(x['was'], '-')} > {PUNT_NL.get(x['s'])}")
        if verg['worse']:
            kop('Achteruitgegaan', 12, ROOD, 2)
            for x in verg['worse']:
                regel(x['s'], f"{x['part']}: {x['t']}", x['x'], f"{PUNT_NL.get(x['was'], '-')} > {PUNT_NL.get(x['s'])}")

    # ------------------------------------------------ open punten
    h += 1
    kop(f'{h}. Nog te doen', 15)
    if not open_:
        tekst('Er staan geen punten meer open.')
    for d, x in sorted(open_, key=lambda t: RANG.get(t[1]['s'], 0)):
        regel(x['s'], f"{d['t']}: {x['t']}", x['x'] + (f"  [{x['r']}]" if x.get('r') else ''))
    hand = [d for d in delen if d.get('m') and d['s'] != 'ok']
    if hand:
        kop('Wat de app niet automatisch regelt', 12, NAVY, 2)
        for d in hand:
            regel('unknown', d['t'], d['m'], 'Handmatig', NAVY)

    # ------------------------------------------------ alle onderdelen
    h += 1
    kop(f'{h}. Alle onderdelen', 15)
    for d in delen:
        ok = sum(x['s'] == 'ok' for x in d['p'])
        tel = sum(x['s'] != 'unknown' for x in d['p'])
        if p.get_y() > 240:
            p.add_page()
        p.ln(3)
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        p.cell(W - 40, 7, (f"{d['t']}  ({ok} van {tel} in orde)" if tel else d['t'])[:70])
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*deelkleur.get(d['s'], GRIJS))
        p.cell(40, 7, DEEL_NL.get(d['s'], d['s']), align='R')
        p.ln(8)
        if d.get('w'):
            tekst(d['w'], 9, GRIJS, h=4.6)
        if d.get('n') and d['n'] != 'Niets.':
            tekst(f"Wat merken medewerkers: {d['n']}", 9, GRIJS, h=4.6)
        p.ln(1.5)
        for x in sorted(d['p'], key=lambda t: RANG.get(t['s'], 0)):
            regel(x['s'], x['t'], x['x'] + (f"  [{x['r']}]" if x.get('r') else ''))
    return bytes(p.output())


def _opslaan(data: bytes, soort: str, klant: str, nulmeting: bool) -> Path:
    from .h_baselinerapport import _bestandsnaam
    basis = Path.home() / 'Downloads'
    if not basis.is_dir():
        basis = Path.home()
    voor = f"{'Nulmeting' if nulmeting else 'Voortgang'}-{SOORTEN[soort][2]}-{_bestandsnaam(klant)}-{datetime.now():%Y-%m-%d}"
    pad = basis / f'{voor}.pdf'
    n = 2
    while pad.exists():
        pad = basis / f'{voor}-{n}.pdf'
        n += 1
    pad.write_bytes(data)
    return pad


def _maak(c: Ctx, soort: str, nu: dict, basis: dict | None, nulmeting: bool) -> dict:
    from .h_rapport import _openen
    verg = None
    if basis and not nulmeting:
        verg = vergelijk(basis, nu)
        verg['kpiWas'] = basis.get('kpi') or []
    pad = _opslaan(maak_pdf(soort, c.t.naam, nu, verg, nulmeting, _ik(c)), soort, c.t.naam, nulmeting)
    c.L(f'{"Nulmeting" if nulmeting else "Voortgangsrapport"} {SOORTEN[soort][0]} opgeslagen: {pad}')
    _openen(pad)
    uit = {'path': str(pad), 'score': nu['score']}
    if verg:
        uit.update({'better': len(verg['better']), 'worse': len(verg['worse']), 'open': len(verg['open']), 'scoreWas': verg['scoreWas']})
    return uit


# ------------------------------------------------------------------------------------------------ API
@api('ir.stand')
def ir_stand(c: Ctx, b: dict) -> dict:
    """{kind}: vastgelegde nulmeting (datum, door wie, score) of null."""
    soort = _soort(b)
    try:
        return {'baseline': _kort(_nulmeting(c, soort))}
    except ApiFout as e:
        return {'baseline': None, 'error': str(e)}


@api('ir.nulmeting')
def ir_nulmeting(c: Ctx, b: dict) -> dict:
    """{kind}: vers meten, vastleggen als nulmeting (vervangt een eerdere) en de PDF maken."""
    soort = _soort(b)
    nu = _meten(c, soort)
    meting = _compact(nu, c)
    _bewaar(c, soort, meting)
    uit = _maak(c, soort, nu, None, True)
    uit['baseline'] = _kort(meting)
    return uit


@api('ir.rapport')
def ir_rapport(c: Ctx, b: dict) -> dict:
    """{kind}: vers meten en het voortgangsrapport maken (vergeleken met de nulmeting als die er is)."""
    soort = _soort(b)
    nu = _meten(c, soort)
    try:
        basis = _nulmeting(c, soort, True)
    except ApiFout as e:
        log.info('Nulmeting %s niet te lezen: %s', soort, e)   # geen rapport maken dat zegt dat er geen nulmeting is
        raise ApiFout(f'De nulmeting kon niet worden gelezen, dus het rapport kan nu niet vergelijken. Probeer het zo opnieuw. {str(e)[:150]}') from e
    uit = _maak(c, soort, nu, basis, False)
    uit['baseline'] = _kort(basis)
    return uit
