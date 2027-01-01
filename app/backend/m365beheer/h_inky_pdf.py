"""PDF-rapportage INKY (inkomende mail) per klant of voor alle klanten, in begrijpelijke taal (huisstijl NEN 7510-rapport)."""
from __future__ import annotations

from datetime import date, datetime

from .h_grafiek_pdf import donut, legenda, lijn, nl, staven
from .h_rapport import BLAUW, CYAAN, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum   # noqa: F401

CAT = {'neutral': 'Veilig', 'caution-non-spam': 'Verdacht (geen spam)', 'caution-spam': 'Spam', 'caution-hi-spam': 'Zeker spam',
       'danger': 'Gevaarlijk', 'danger-hi': 'Zeer gevaarlijk'}
CAT_KL = {'neutral': GROEN, 'caution-non-spam': (240, 190, 60), 'caution-spam': ORANJE, 'caution-hi-spam': (200, 110, 20), 'danger': ROOD, 'danger-hi': (140, 20, 30)}
STATUS = {'open': 'Open', 'waiting': 'Wacht', 'closed': 'Afgehandeld'}
LABEL = {'phish': 'phishing', 'spam': 'spam', 'safe': 'veilig'}
RES = {'resolved': 'opgelost', 'duplicate': 'dubbel', 'no_action': 'geen actie', 'not_reproducible': 'niet te reproduceren', 'wont_fix': 'geen actie', 'simulation': 'phishing-simulatie'}


def _t(s, n: int = 0) -> str:
    """Tekst zonder tekens die het lettertype niet kent (emoji e.d.)."""
    s = ''.join(ch for ch in str(s or '') if ord(ch) < 0x2000 or ch in '€–—‘’“”…•')
    s = ' '.join(s.replace('\u00a0', '\x00').split()).replace('\x00', '\u00a0')   # een vaste spatie houdt een nummer of postcode bij elkaar
    return (s[:n - 1] + '…') if n and len(s) > n else s


def _d(s) -> str:
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')).astimezone().strftime('%d-%m-%Y %H:%M')
    except ValueError:
        return str(s or '')[:16]


def maak_pdf(klant: str, stats: list[dict], cats: dict, gemeld: list | None, gevaar: list, dns: list, periode: tuple[date, date],
             stat_periode: tuple[date, date], per_klant: bool) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()
    van, tot = periode
    svan, stot = stat_periode

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'INKY e-mailbeveiliging {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(20, 18, 20)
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
        mc(B, h, _t(t))

    def ruimte(mm):
        if p.get_y() + mm > 277:
            p.add_page()

    def tabel(koppen: list[tuple[str, float]], rijen: list[list], kleuren: list | None = None, g: float = 8.5):
        p.set_font('Lato', 'B', g)
        p.set_fill_color(*NAVY)
        p.set_text_color(255, 255, 255)
        for t, w in koppen:
            p.cell(B * w, 7, '  ' + t if t else '', fill=True)
        p.ln(7)
        for i, r in enumerate(rijen):
            ruimte(7)
            p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
            p.set_font('Lato', '', g)
            for j, ((_, w), v) in enumerate(zip(koppen, r)):
                kl = (kleuren[i][j] if kleuren and kleuren[i] and kleuren[i][j] else LEI)
                p.set_text_color(*kl)
                breedte = B * w
                tx = _t(v)
                while p.get_string_width('  ' + tx) > breedte - 1 and len(tx) > 3:
                    tx = tx[:-2]
                p.cell(breedte, 6.5, '  ' + (tx if tx == _t(v) else tx[:-1] + '…'), fill=True)
            p.ln(6.5)

    tot_n = sum(s['neutral'] for s in stats)
    tot_c = sum(s['caution'] for s in stats)
    tot_d = sum(s['danger'] for s in stats)
    totaal = tot_n + tot_c + tot_d
    pct = lambda x: f'{round(x * 100 / totaal, 1)}%'.replace('.', ',') if totaal else '-'  # noqa: E731

    # Titelpagina
    p.add_page()
    p.set_fill_color(*BLAUW)
    p.rect(0, 0, 210, 92, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=23, y=22, h=16)
    p.set_xy(20, 52)
    p.set_font('LatoBlack', '', 26)
    p.set_text_color(255, 255, 255)
    mc(B, 11, 'E-mailbeveiliging\nInkomende mail (INKY)')
    p.set_xy(20, 104)
    p.set_font('Lato', '', 11)
    p.set_text_color(*GRIJS)
    p.cell(0, 6, 'Opgesteld voor')
    p.set_xy(20, 111)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    mc(B, 9, _t(klant))
    p.ln(6)
    for k, v in (('Datum', _nl_datum(nu)), ('Periode', f'{van:%d-%m-%Y} t/m {tot:%d-%m-%Y}'), ('Opgesteld door', 'Justdata'),
                 ('Bron', 'INKY Phish Fence (spam- en phishingfilter voor inkomende mail)')):
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(38, 7, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(B - 38, 7, v)
    p.ln(8)
    p.set_fill_color(*(ROOD if tot_d else GROEN))
    p.set_text_color(255, 255, 255)
    p.set_font('LatoBlack', '', 13)
    mc(B, 10, f'  {nl(totaal)} berichten gecontroleerd, {nl(tot_d)} gevaarlijk en {nl(tot_c)} verdacht', fill=True)

    # 1. Samenvatting
    p.add_page()
    kop('1. Samenvatting', 18)
    tekst('INKY controleert elke binnenkomende e-mail op phishing, spam, nagemaakte afzenders en gevaarlijke links of bijlagen. '
          'Verdachte en gevaarlijke berichten krijgen een duidelijke waarschuwingsbanner of worden tegengehouden. Medewerkers kunnen '
          'twijfelachtige mail met één klik melden; Justdata beoordeelt die meldingen. Dit rapport laat zien wat er in deze periode is binnengekomen en tegengehouden.')
    p.ln(3)
    y0 = p.get_y()
    delen = [('Veilig', tot_n, GROEN), ('Verdacht (spam/let op)', tot_c, ORANJE), ('Gevaarlijk', tot_d, ROOD)]
    donut(p, 48, y0 + 30, 26, delen, nl(totaal), 'berichten')
    legenda(p, 84, y0 + 14, delen, w=100, regel=8)
    p.set_xy(84, y0 + 42)
    p.set_font('Lato', '', 9)
    p.set_text_color(*GRIJS)
    mc(B - 64, 4.6, f'Statistiek over {svan:%d-%m-%Y} t/m {stot:%d-%m-%Y} (volledige dagen). Gevaarlijk: {pct(tot_d)}, verdacht: {pct(tot_c)}.')
    p.set_y(y0 + 64)
    if gemeld is not None:
        open_ = len([r for r in gemeld if r['status'] != 'closed'])
        tekst(f'Gemelde e-mails door medewerkers: {len(gemeld)} (waarvan {open_} nog open).', 10, NAVY, 'B')

    # 2. Verloop
    dagen: dict = {}
    for s in stats:
        for d in s['days']:
            g = dagen.setdefault(d['date'], [0, 0, 0])
            g[0] += d['neutral']
            g[1] += d['caution']
            g[2] += d['danger']
    if dagen:
        ruimte(90)
        kop('2. Verloop per dag', 14, voor=6)
        lab = sorted(dagen)
        labels = [f'{x[8:10]}-{x[5:7]}' for x in lab]
        lijn(p, 30, p.get_y() + 2, B - 12, 52, labels, [('Verdacht', [dagen[x][1] for x in lab], ORANJE), ('Gevaarlijk', [dagen[x][2] for x in lab], ROOD)],
             elke=max(1, len(lab) // 10))
        p.set_y(p.get_y() + 68)

    # 3. Redenen
    som: dict = {}
    for s in stats:
        for r in s['reasons']:
            g = som.setdefault(r['code'], [r['label'], 0])
            g[1] += r['count']
    if som:
        rij = sorted(som.values(), key=lambda x: -x[1])[:12]
        ruimte(20 + 7.2 * len(rij))
        kop('3. Waarom werd mail tegengehouden of gemarkeerd?', 14, voor=6)
        tekst('De meest voorkomende redenen die INKY gaf (een bericht kan meerdere redenen hebben).', 9, GRIJS)
        p.ln(2)
        y = staven(p, 20, p.get_y(), B, [(_t(l, 60), v) for l, v in rij], kl=BLAUW, label_w=88)
        p.set_y(y + 4)

    if per_klant and cats:
        ruimte(70)
        kop('4. Indeling van alle berichten', 14, voor=6)
        y0 = p.get_y()
        delen = [(CAT.get(k, k), v, CAT_KL.get(k, GRIJS)) for k, v in sorted(cats.items(), key=lambda x: -x[1]) if v]
        donut(p, 48, y0 + 26, 22, delen, nl(sum(cats.values())), 'berichten')
        legenda(p, 84, y0 + 8, delen, w=100, regel=7)
        p.set_y(y0 + 56)

    if not per_klant:
        p.add_page()
        kop('4. Per klant', 18)
        per_team = {}
        for r in gemeld or []:
            per_team[r['teamId']] = per_team.get(r['teamId'], 0) + 1
        rijen, kl = [], []
        for s in sorted(stats, key=lambda x: (-x['danger'], -x['caution'], x['name'].lower())):
            t = s['total']
            rijen.append([s['name'], nl(t), nl(s['caution']), nl(s['danger']), f"{round(s['danger'] * 100 / t, 1)}%".replace('.', ',') if t else '-',
                          str(per_team.get(s['id'], 0)) if gemeld is not None else '-'])
            kl.append([None, None, ORANJE if s['caution'] else None, ROOD if s['danger'] else None, None, None])
        tabel([('Klant', .34), ('Berichten', .14), ('Verdacht', .13), ('Gevaarlijk', .14), ('% gevaar', .12), ('Gemeld', .13)], rijen, kl)

    # Gemelde e-mails
    if gemeld:
        p.add_page()
        kop('5. Gemelde e-mails', 18)
        tekst('Berichten die medewerkers zelf als verdacht (of juist als veilig) hebben gemeld, en hoe ze zijn beoordeeld.')
        p.ln(2)
        st: dict = {}
        for r in gemeld:
            st[r['status']] = st.get(r['status'], 0) + 1
        tekst('  |  '.join(f'{STATUS.get(k, k)}: {v}' for k, v in st.items()), 10, NAVY, 'B')
        p.ln(2)
        rijen, kl = [], []
        for r in gemeld[:40]:
            rijen.append([_d(r['created'])[:10], r['title'] or '(geen onderwerp)', ', '.join(r['reporters'][:2]) or '-',
                          ', '.join(LABEL.get(x, x) for x in r['labels']) or '-',
                          STATUS.get(r['status'], r['status']) + (f" ({RES.get(r['resolution'], r['resolution'])})" if r['resolution'] else '')] + ([] if per_klant else []))
            kl.append([None, None, None, ROOD if 'phish' in r['labels'] else None, GROEN if r['status'] == 'closed' else ORANJE])
        tabel([('Datum', .13), ('Onderwerp', .37), ('Gemeld door', .2), ('Als', .12), ('Status', .18)], rijen, kl, g=8)
        if len(gemeld) > 40:
            tekst(f'... en nog {len(gemeld) - 40} gemelde e-mail(s).', 8.5, GRIJS)

    # Gevaarlijke berichten
    if per_klant and gevaar:
        p.add_page()
        kop('6. Gevaarlijke berichten (laatste 25)', 18)
        tekst('Deze berichten zijn door INKY als gevaarlijk beoordeeld (bijv. phishing of een nagemaakte afzender) en zijn tegengehouden of kregen een rode waarschuwing.', 9.5, GRIJS)
        p.ln(2)
        tabel([('Ontvangen', .15), ('Afzender', .27), ('Onderwerp', .33), ('Reden', .25)],
              [[_d(m['received']), m['from'], m['subject'] or '(geen onderwerp)', ', '.join(r['label'] for r in m['reasons'][:2]) or '-'] for m in gevaar[:25]], g=8)

    # DMARC/DNS
    if per_klant and dns:
        ruimte(60)
        kop('7. Domeinen: DMARC, SPF en DKIM', 14, voor=8)
        tekst('Live gecontroleerd in DNS op de dag van dit rapport. Deze records voorkomen dat anderen mail versturen uit naam van uw domein.', 9, GRIJS)
        p.ln(2)
        pol = {'reject': 'weigeren', 'quarantine': 'quarantaine', 'none': 'alleen monitoren', 'missing': 'ontbreekt'}
        tabel([('Domein', .3), ('DMARC', .22), ('SPF', .16), ('DKIM', .14), ('Status', .18)],
              [[d['domain'], pol.get(d['policy'], d['policy']), 'aanwezig' if d['spf'] else 'ontbreekt', 'aan' if d['dkim'] else 'niet gevonden',
                {'ok': 'In orde', 'warn': 'Aandacht', 'err': 'Actie nodig'}[d['status']]] for d in dns],
              [[None, ROOD if d['policy'] == 'missing' else ORANJE if d['policy'] == 'none' else GROEN, GROEN if d['spf'] else ROOD,
                GROEN if d['dkim'] else ORANJE, {'ok': GROEN, 'warn': ORANJE, 'err': ROOD}[d['status']]] for d in dns])
        for d in dns:
            for pr in d['problems']:
                if pr['level'] != 'info':
                    tekst(f"- {d['domain']}: {pr['text']}", 9, ROOD if pr['level'] == 'err' else ORANJE)

    # Advies
    ruimte(50)
    kop('Advies', 14, voor=8)
    adv = []
    if tot_d:
        adv.append(f'Er kwamen {nl(tot_d)} gevaarlijke berichten binnen. Blijf medewerkers erop wijzen nooit in te loggen of te betalen via een link uit een onverwachte mail, en verdachte mail te melden via de INKY-knop.')
    if gemeld and any(r['status'] != 'closed' for r in gemeld):
        adv.append('Er staan nog gemelde e-mails open; Justdata beoordeelt deze.')
    if any(d['policy'] in ('none', 'missing') for d in dns):
        adv.append('Zet DMARC stapsgewijs naar quarantaine en daarna weigeren, zodat niemand mail kan versturen uit uw naam.')
    if any(not d['dkim'] for d in dns):
        adv.append('Zet DKIM aan in Microsoft 365 voor alle domeinen die mail versturen.')
    if not adv:
        adv.append('Alles ziet er goed uit. Wij blijven de meldingen en het filter dagelijks volgen.')
    for a in adv:
        tekst(f'- {a}', 10)
    return bytes(p.output())
