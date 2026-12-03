"""PDF Security awareness (BullPhish ID) per klant, in de huisstijl van de andere rapporten: om aan de klant te geven.
Gewone taal: wat is er getraind, wie doet mee, hoe ging de phishingtest, en wat adviseren we."""
from __future__ import annotations

from datetime import datetime

from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

RISICO_KLEUR = {'hoog': ROOD, 'middel': ORANJE, 'laag': GROEN}
RISICO_TEKST = {'hoog': 'Extra aandacht', 'middel': 'Aandacht', 'laag': 'Goed'}


def _pct(v) -> str:
    return '-' if v is None else f'{v}%'


def _datum(iso: str) -> str:
    try:
        return datetime.strptime(iso[:10], '%Y-%m-%d').strftime('%d-%m-%Y')
    except ValueError:
        return iso or '-'


def advies(t: dict) -> list[str]:
    uit = []
    if t['trainingUsers'] and (t['participation'] or 0) < 80:
        uit.append(f"{t['trainingUsers'] - t['anyCompleted']} medewerker(s) hebben nog geen enkele training afgerond. Vraag leidinggevenden om hen "
                   'hierop aan te spreken; een korte training kost 5 tot 10 minuten.')
    if t['neverStarted']:
        uit.append(f"{t['neverStarted']} medewerker(s) zijn nog niet eens begonnen. Controleer of de uitnodigingsmails aankomen (niet in de spam).")
    if (t['clickRate'] or 0) >= 10:
        uit.append(f"Bij de phishingtest klikte {t['clickRate']}% op de link. Dat is hoog: herhaal de training over herkennen van phishing en "
                   'bespreek de voorbeelden in een teamoverleg.')
    if t['phishSubmitted']:
        uit.append(f"{t['phishSubmitted']} keer werden er (nep)inloggegevens ingevuld. Bij een echte aanval had dit een account kunnen kosten. "
                   'Deze medewerkers krijgen een extra training.')
    if not uit:
        uit.append('Ga zo door: blijf maandelijks een korte training en een phishingtest doen, zodat het herkennen van aanvallen een gewoonte blijft.')
    uit.append('Meld verdachte e-mails altijd bij Justdata en klik bij twijfel niet. Justdata vraagt nooit om uw wachtwoord.')
    return uit


def maak_pdf(klant: str, r: dict, verloop: list, met_gebruikers: bool = True) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()
    t = r['totals']

    class Rapport(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Security awareness {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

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

    def kop(tk, g=16, kl=NAVY, voor=4):
        p.ln(voor)
        p.set_font('LatoBlack', '', g)
        p.set_text_color(*kl)
        mc(B, g * 0.5, tk)
        p.ln(2)

    def tekst(tk, g=10, kl=LEI, st='', h=5.2):
        p.set_font('Lato', st, g)
        p.set_text_color(*kl)
        mc(B, h, '' if tk is None else str(tk))

    def tegels(rij: list):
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
        if not totaal:
            return
        y, x = p.get_y(), p.l_margin
        for _, n, kl in delen:
            if n:
                p.set_fill_color(*kl)
                p.rect(x, y, B * n / totaal, 6, 'F')
                x += B * n / totaal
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
        def kopregel():
            p.set_font('Lato', 'B', 8.5)
            p.set_fill_color(*NAVY)
            p.set_text_color(255, 255, 255)
            for w, tk in zip(breedtes, koppen):
                p.cell(B * w, 7, ' ' + tk, fill=True)
            p.ln(7)
        kopregel()
        for i, rij in enumerate(rijen):
            if p.get_y() > 272:
                p.add_page()
                kopregel()
            p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
            for j, (w, c) in enumerate(zip(breedtes, rij)):
                kl = (kleuren or {}).get((i, j)) or LEI
                p.set_text_color(*kl)
                p.set_font('Lato', 'B' if kl != LEI else '', 8.5)
                s = '' if c is None else str(c)
                maxc = int(B * w / 1.75)
                p.cell(B * w, 6.5, ' ' + (s if len(s) <= maxc else s[:maxc - 1] + '.'), fill=True)
            p.ln(6.5)
        p.ln(3)

    def kleur_pct(v, goed=80, matig=50, omgekeerd=False):
        if v is None:
            return GRIJS
        if omgekeerd:
            return GROEN if v <= 5 else ORANJE if v <= 15 else ROOD
        return GROEN if v >= goed else ORANJE if v >= matig else ROOD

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
    mc(B, 11, 'Security awareness\nTraining en phishingtest')
    p.set_xy(18, 104)
    p.set_font('Lato', '', 11)
    p.set_text_color(*GRIJS)
    p.cell(0, 6, 'Opgesteld voor')
    p.set_xy(18, 111)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(*NAVY)
    mc(B, 9, klant)
    p.ln(6)
    for k, v in (('Datum', _nl_datum(nu)), ('Stand van de gegevens', r.get('received') or '-'), ('Opgesteld door', 'Justdata'),
                 ('Bron', 'BullPhish ID (security awareness training en phishingsimulaties)')):
        p.set_font('Lato', '', 10)
        p.set_text_color(*GRIJS)
        p.cell(46, 7, k)
        p.set_font('Lato', 'B', 10)
        p.set_text_color(*LEI)
        mc(B - 46, 7, v)

    # ------------------------------------------------ samenvatting
    p.add_page()
    kop('1. Samenvatting', 18)
    tekst('De meeste cyberaanvallen beginnen met een e-mail. Daarom trainen medewerkers met korte online trainingen hoe ze aanvallen '
          'herkennen, en sturen we af en toe een onschuldige nep-phishingmail om te zien of dat lukt. Dit rapport laat zien hoe uw '
          'organisatie ervoor staat. Groen is goed; oranje en rood vragen aandacht.')
    p.ln(3)
    tegels([('Medewerkers', t['users'], NAVY), ('Doet mee aan training', _pct(t['participation']), kleur_pct(t['participation'])),
            ('Trainingen afgerond', _pct(t['completionRate']), kleur_pct(t['completionRate']))])
    tegels([('Phishingmails verstuurd', t['phishSent'], NAVY), ('Klikte op de link', _pct(t['clickRate']), kleur_pct(t['clickRate'], omgekeerd=True)),
            ('Vulde gegevens in', _pct(t['submitRate']), kleur_pct(t['submitRate'], omgekeerd=True))])
    kop('Ons advies', 12, NAVY, 2)
    for a in advies(t):
        tekst(f'-  {a}', 10)
        p.ln(1)

    # ------------------------------------------------ training
    kop('2. Training en awareness', 15)
    if not t['trainingUsers']:
        tekst('In deze periode zijn er geen trainingen verstuurd.')
    else:
        tekst(f"{t['trainingUsers']} medewerkers kregen een of meer trainingen. {t['anyCompleted']} van hen rondden er minstens een af en "
              f"{t['fullyTrained']} rondden alles af. Samen werden {t['completedAssignments']} van de {t['assignments']} trainingen afgerond.", 10)
        p.ln(2)
        balk([('Alles afgerond', t['fullyTrained'], GROEN), ('Deels afgerond', t['anyCompleted'] - t['fullyTrained'], ORANJE),
              ('Nog niets afgerond', t['trainingUsers'] - t['anyCompleted'], ROOD)], t['trainingUsers'])
        rijen, kl = [], {}
        for i, c in enumerate(r['training'][:40]):
            rijen.append([c['name'], _datum(c['date']), c['targets'], c['completed'], c['failed'], c['started'] + c['notStarted'], f"{c['rate']}%"])
            kl[(i, 6)] = kleur_pct(c['rate'])
        tabel(['Training', 'Datum', 'Ontvangers', 'Afgerond', 'Niet geslaagd', 'Nog open', 'Afgerond %'],
              [0.36, 0.12, 0.1, 0.1, 0.11, 0.1, 0.11], rijen, kl)

    # ------------------------------------------------ phishing
    kop('3. Phishingtest', 15)
    if not r['phishing']:
        tekst('In deze periode zijn er geen phishingtests verstuurd.')
    else:
        tekst('Bij een phishingtest krijgen medewerkers een nep-phishingmail, net echt. Klikken op de link of inloggegevens invullen is wat '
              'een echte aanvaller wil. Wie klikt, ziet direct een uitleg en krijgt een extra korte training.', 10)
        p.ln(2)
        geopend = sum(c['opened'] for c in r['phishing']) - t['phishClicked']
        balk([('Niet geopend', t['phishSent'] - geopend - t['phishClicked'], GROEN), ('Alleen geopend', geopend, BLAUW),
              ('Geklikt', t['phishClicked'] - t['phishSubmitted'], ORANJE), ('Gegevens ingevuld', t['phishSubmitted'], ROOD)], t['phishSent'])
        rijen, kl = [], {}
        for i, c in enumerate(r['phishing'][:40]):
            rijen.append([c['name'], _datum(c['date']), c['sent'], c['opened'], c['clicked'], c['submitted'], f"{c['clickRate']}%"])
            kl[(i, 6)] = kleur_pct(c['clickRate'], omgekeerd=True)
        tabel(['Phishingtest', 'Datum', 'Verstuurd', 'Geopend', 'Geklikt', 'Ingevuld', 'Klik %'], [0.36, 0.12, 0.1, 0.1, 0.1, 0.1, 0.12], rijen, kl)

    # ------------------------------------------------ verloop
    if len(verloop) > 1:
        kop('4. Verloop', 15)
        tekst('Hoe de cijfers zich ontwikkelen over de laatste rapporten.', 9, GRIJS)
        tabel(['Rapport van', 'Medewerkers', 'Doet mee', 'Afgerond', 'Klik %'], [0.28, 0.18, 0.18, 0.18, 0.18],
              [[_datum(h['received']), h['users'], _pct(h['participation']), _pct(h['completionRate']), _pct(h['clickRate'])] for h in verloop[-12:]])

    # ------------------------------------------------ per medewerker
    if met_gebruikers and r['users']:
        p.add_page()
        kop(f"{5 if len(verloop) > 1 else 4}. Per medewerker", 15)
        tekst('Training: afgerond van ontvangen. Phishing: aantal keer geklikt of gegevens ingevuld. "Extra aandacht" = gegevens ingevuld of '
              'vaker geklikt; "Aandacht" = een keer geklikt of nog geen training afgerond.', 9, GRIJS)
        rijen, kl = [], {}
        for i, g in enumerate(r['users']):
            rijen.append([g['name'], g['email'], f"{g['trCompleted']} / {g['trAssigned']}" if g['trAssigned'] else '-',
                          f"{g['phClicked']} / {g['phTargeted']}" if g['phTargeted'] else '-', g['phSubmitted'] or '-', RISICO_TEKST[g['risk']]])
            kl[(i, 5)] = RISICO_KLEUR[g['risk']]
        tabel(['Naam', 'E-mail', 'Training', 'Geklikt', 'Ingevuld', 'Beoordeling'], [0.22, 0.32, 0.11, 0.11, 0.09, 0.15], rijen, kl)
    return bytes(p.output())
