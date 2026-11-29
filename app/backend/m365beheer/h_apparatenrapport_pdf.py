"""PDF Apparatenrapportage (Datto AV/EDR en patches, Intune compliance en updates) in de huisstijl van de andere rapporten.
Voor één organisatie (om aan de klant te geven) of voor alle organisaties (totaal + tabel per organisatie)."""
from __future__ import annotations

from datetime import datetime

from .h_apparatenrapport import AV_TEKST, COMP_TEKST, PATCH_TEKST, UPD_TEKST
from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

AV_KLEUR = {'datto': GROEN, 'verouderd': ORANJE, 'ander': ORANJE, 'geen': ROOD}
PATCH_KLEUR = {'ok': GROEN, 'achter': ORANJE, 'geen': ROOD, 'onbekend': GRIJS}
COMP_KLEUR = {'ok': GROEN, 'nee': ROOD, 'overig': ORANJE}
UPD_KLEUR = {'ok': GROEN, 'behind': ORANJE, 'unsupported': ROOD, 'unknown': GRIJS}


def _schoon(t) -> str:
    return '' if t is None else str(t)


def maak_pdf(data: dict, per_org: list, met_datto: bool, met_intune: bool, met_apparaten: bool, stand: datetime) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()
    klant = data['name']
    alle = not data['key']

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Apparatenrapportage {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(18, 18, 18)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    B = p.epw

    def mc(*a, **k):
        return p.multi_cell(*a, **{'new_x': 'LMARGIN', 'new_y': 'NEXT', **k})

    def kop(t, g=16, kl=NAVY, voor=4):
        p.ln(voor)
        p.set_font('LatoBlack', '', g)
        p.set_text_color(*kl)
        mc(B, g * 0.5, t)
        p.ln(2)

    def tekst(t, g=10, kl=LEI, st='', h=5.2):
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(B, h, _schoon(t))

    def tegels(rij: list):
        """[(label, waarde, kleur)] als blokken naast elkaar."""
        w = (B - 4 * (len(rij) - 1)) / len(rij)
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
            p.cell(w - 6, 6, lab)
        p.set_y(y + 26)

    def balk(delen: list, totaal: int):
        """Gestapelde balk [(label, aantal, kleur)] met legenda."""
        if not totaal:
            return
        y, x = p.get_y(), p.l_margin
        for lab, n, kl in delen:
            if not n:
                continue
            w = B * n / totaal
            p.set_fill_color(*kl)
            p.rect(x, y, w, 6, 'F')
            x += w
        p.set_y(y + 8)
        p.set_font('Lato', '', 8.5)
        for lab, n, kl in delen:
            p.set_fill_color(*kl)
            p.rect(p.get_x(), p.get_y() + 1.2, 2.6, 2.6, 'F')
            p.set_x(p.get_x() + 4)
            p.set_text_color(*LEI)
            p.cell(B / len(delen) - 4, 5, f'{lab}: {n} ({round(n * 100 / totaal)}%)')
        p.ln(8)

    def tabel(koppen: list, breedtes: list, rijen: list, kleuren: dict | None = None):
        p.set_font('Lato', 'B', 8.5)
        p.set_fill_color(*NAVY)
        p.set_text_color(255, 255, 255)
        for w, t in zip(breedtes, koppen):
            p.cell(B * w, 7, ' ' + t, fill=True)
        p.ln(7)
        for i, r in enumerate(rijen):
            if p.get_y() > 275:
                p.add_page()
            p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
            for j, (w, c) in enumerate(zip(breedtes, r)):
                kl = (kleuren or {}).get((i, j)) or LEI
                p.set_text_color(*kl)
                p.set_font('Lato', 'B' if kl != LEI else '', 8.5)
                tekst_ = _schoon(c)
                maxc = int(B * w / 1.75)
                p.cell(B * w, 6.5, ' ' + (tekst_ if len(tekst_) <= maxc else tekst_[:maxc - 1] + '.'), fill=True)
            p.ln(6.5)
        p.ln(3)

    # ------------------------------------------------ titelpagina
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 92, 'F')
    p.set_fill_color(255, 255, 255)
    p.rect(18, 20, 64, 20, 'F')
    p.image(str(MAP / 'logo.png'), x=21, y=22, h=16)
    p.set_xy(18, 52)
    p.set_font('LatoBlack', '', 26)
    p.set_text_color(255, 255, 255)
    mc(B, 11, 'Apparatenrapportage\n' + ' & '.join(x for x, m in (('Beveiliging', met_datto), ('Compliance', met_intune)) if m))
    p.set_xy(18, 104)
    p.set_font('Lato', '', 11)
    p.set_text_color(*GRIJS)
    p.cell(0, 6, 'Opgesteld voor')
    p.set_xy(18, 111)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    mc(B, 9, _schoon(klant))
    p.ln(6)
    bronnen = ', '.join(x for x, m in (('Datto RMM (antivirus/EDR en updatebeleid)', met_datto), ('Microsoft Intune (compliance en Windows-updates)', met_intune)) if m)
    for k, v in (('Datum', _nl_datum(nu)), ('Stand van de gegevens', stand.strftime('%d-%m-%Y %H:%M')), ('Opgesteld door', 'Justdata'), ('Bronnen', bronnen)):
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(46, 7, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(B - 46, 7, v)

    dt, it = data['datto'], data['intune']
    # ------------------------------------------------ samenvatting
    p.add_page()
    kop('1. Samenvatting', 18)
    tekst('Dit rapport laat zien hoe de computers en servers ervoor staan: zijn ze beschermd tegen virussen en aanvallen, krijgen ze '
          'de laatste beveiligingsupdates en voldoen ze aan de beveiligingsregels van de organisatie. Groen is in orde; oranje en rood vragen aandacht.')
    p.ln(3)
    rij = []
    if met_datto:
        rij += [('Apparaten (Datto)', dt['total'], NAVY), ('Beschermd (AV/EDR)', f"{dt['protectedPct'] if dt['protectedPct'] is not None else '-'}%", GROEN if (dt['protectedPct'] or 0) >= 95 else ORANJE),
                ('Volledig gepatcht', f"{dt['patchedPct'] if dt['patchedPct'] is not None else '-'}%", GROEN if (dt['patchedPct'] or 0) >= 90 else ORANJE)]
    if met_intune:
        rij += [('Apparaten (Intune)', it['total'], NAVY), ('Compliant', f"{it['compliantPct'] if it['compliantPct'] is not None else '-'}%", GROEN if (it['compliantPct'] or 0) >= 90 else ORANJE),
                ('Up-to-date', f"{it['upToDatePct'] if it['upToDatePct'] is not None else '-'}%", GROEN if (it['upToDatePct'] or 0) >= 90 else ORANJE)]
    for i in range(0, len(rij), 3):
        tegels(rij[i:i + 3])

    h = 2
    if met_datto:
        kop(f'{h}. Beveiliging (Datto RMM)', 15)
        h += 1
        if not dt['total']:
            tekst('Er zijn geen apparaten gevonden in Datto RMM.')
        else:
            tekst('Antivirus en EDR', 11, NAVY, 'B')
            tekst('Beschermd betekent: Datto Antivirus of Datto EDR is geinstalleerd en actief. Een ander antivirusprogramma telt hier als niet door Justdata beschermd.', 9, GRIJS)
            p.ln(1)
            balk([(AV_TEKST[k], dt['av'][k], AV_KLEUR[k]) for k in AV_TEKST], dt['total'])
            tekst('Updates (Datto-updatebeleid)', 11, NAVY, 'B')
            tekst('Volledig gepatcht betekent: alle goedgekeurde updates uit het updatebeleid zijn geinstalleerd.', 9, GRIJS)
            p.ln(1)
            balk([(PATCH_TEKST[k], dt['patch'][k], PATCH_KLEUR[k]) for k in PATCH_TEKST], dt['total'])
    if met_intune:
        kop(f'{h}. Compliance en updates (Microsoft Intune)', 15)
        h += 1
        if not it['total']:
            tekst('Er zijn geen apparaten in Intune gevonden (of Intune is niet beschikbaar voor deze organisatie).')
        else:
            tekst('Compliance', 11, NAVY, 'B')
            tekst('Compliant betekent: het apparaat voldoet aan de beveiligingsregels (bijv. versleuteling, wachtwoord, actuele Windows-versie).', 9, GRIJS)
            p.ln(1)
            balk([(COMP_TEKST[k], it['comp'][k], COMP_KLEUR[k]) for k in COMP_TEKST], it['total'])
            tekst('Windows- en systeemupdates', 11, NAVY, 'B')
            tekst('Up-to-date betekent: het apparaat heeft het nieuwste patchniveau dat in de organisatie voorkomt en de versie wordt nog ondersteund.', 9, GRIJS)
            p.ln(1)
            balk([(UPD_TEKST[k], it['upd'][k], UPD_KLEUR[k]) for k in UPD_TEKST], it['total'])

    # ------------------------------------------------ per organisatie (alleen bij 'alle')
    if alle and per_org:
        p.add_page()
        kop(f'{h}. Per organisatie', 15)
        h += 1
        koppen, br = ['Organisatie'], [0.34]
        if met_datto:
            koppen += ['Datto', 'Beschermd', 'Gepatcht']
            br += [0.1, 0.12, 0.11]
        if met_intune:
            koppen += ['Intune', 'Compliant', 'Up-to-date']
            br += [0.1, 0.12, 0.11]
        s = sum(br)
        br = [w / s for w in br]
        rijen, kl = [], {}
        for i, o in enumerate(per_org):
            r = [o['name']]
            if met_datto:
                r += [o['datto']['total'] or '-', f"{o['datto']['protectedPct']}%" if o['datto']['protectedPct'] is not None else '-',
                      f"{o['datto']['patchedPct']}%" if o['datto']['patchedPct'] is not None else '-']
            if met_intune:
                r += [o['intune']['total'] or '-', f"{o['intune']['compliantPct']}%" if o['intune']['compliantPct'] is not None else '-',
                      f"{o['intune']['upToDatePct']}%" if o['intune']['upToDatePct'] is not None else '-']
            for j, w in enumerate(r):
                if isinstance(w, str) and w.endswith('%'):
                    v = int(w[:-1])
                    kl[(i, j)] = GROEN if v >= 95 else ORANJE if v >= 80 else ROOD
            rijen.append(r)
        tabel(koppen, br, rijen, kl)

    # ------------------------------------------------ apparaten met aandacht
    if met_apparaten:
        if met_datto and dt.get('devices'):
            aandacht = [d for d in dt['devices'] if d['av'] != 'datto' or d['patchState'] != 'ok']
            p.add_page()
            kop(f'{h}. Apparaten met aandacht (Datto)', 15)
            h += 1
            if not aandacht:
                tekst('Alle apparaten zijn beschermd en volledig gepatcht.', 10, GROEN, 'B')
            else:
                tekst(f'{len(aandacht)} van de {dt["total"]} apparaten.' + (' De eerste 150 staan hieronder.' if len(aandacht) > 150 else ''), 9, GRIJS)
                kl = {}
                rijen = []
                for i, d in enumerate(aandacht[:150]):
                    kl[(i, 2)] = AV_KLEUR[d['av']]
                    kl[(i, 3)] = PATCH_KLEUR[d['patchState']]
                    rijen.append([d['name'], d['site'] if alle else (d['user'] or '-'), AV_TEKST[d['av']] + (f" ({d['avProduct']})" if d['av'] == 'ander' and d['avProduct'] else ''),
                                  PATCH_TEKST[d['patchState']], d['last']])
                tabel(['Apparaat', 'Organisatie' if alle else 'Gebruiker', 'Antivirus / EDR', 'Updates', 'Laatst gezien'], [0.2, 0.2, 0.26, 0.16, 0.18], rijen, kl)
        if met_intune and it.get('devices'):
            aandacht = [d for d in it['devices'] if d['comp'] != 'ok' or d['upd'] != 'ok']
            p.add_page()
            kop(f'{h}. Apparaten met aandacht (Intune)', 15)
            if not aandacht:
                tekst('Alle apparaten zijn compliant en up-to-date.', 10, GROEN, 'B')
            else:
                tekst(f'{len(aandacht)} van de {it["total"]} apparaten.' + (' De eerste 150 staan hieronder.' if len(aandacht) > 150 else ''), 9, GRIJS)
                kl = {}
                rijen = []
                for i, d in enumerate(aandacht[:150]):
                    kl[(i, 2)] = COMP_KLEUR[d['comp']]
                    kl[(i, 3)] = UPD_KLEUR.get(d['upd'], GRIJS)
                    rijen.append([d['name'], d['user'] or '-', COMP_TEKST[d['comp']], UPD_TEKST.get(d['upd'], d['upd']), d['release'] or d['os']])
                tabel(['Apparaat', 'Gebruiker', 'Compliance', 'Updates', 'Versie'], [0.22, 0.22, 0.15, 0.17, 0.24], rijen, kl)
    return bytes(p.output())
