"""PDF 'Netwerkrapport' voor de klant (UniFi): per locatie de internetverbinding, apparaten, wifi en netwerken. Huisstijl zoals
de andere rapporten: wit logo direct op de blauwe band."""
from __future__ import annotations

from datetime import datetime

from . import h_grafiek_pdf as G
from .h_rapport import BLAUW, GRIJS, GROEN, LEI, MAP, NAVY, ORANJE, ROOD, _nl_datum

BEVEILIGING = {'WPA2_PERSONAL': 'WPA2 (wachtwoord)', 'WPA3_PERSONAL': 'WPA3 (wachtwoord)', 'WPA2_WPA3_PERSONAL': 'WPA2/WPA3 (wachtwoord)',
               'WPA2_ENTERPRISE': 'WPA2 Enterprise (per gebruiker)', 'WPA3_ENTERPRISE': 'WPA3 Enterprise (per gebruiker)', 'OPEN': 'Open (geen wachtwoord)'}
STATUS = {'ONLINE': ('Online', GROEN), 'OFFLINE': ('Offline', ROOD), 'UPDATING': ('Wordt bijgewerkt', BLAUW), 'PENDING_ADOPTION': ('Nog toevoegen', ORANJE)}


def _kort(s, n: int) -> str:
    s = str(s if s is not None else '')
    return s if len(s) <= n else s[:n - 1] + '…'


def _pct(v) -> str:
    return '-' if v is None or v == '' else f"{G.nl(v, 1 if isinstance(v, float) and v % 1 else 0)}%"


def maak_pdf(klant: str, details: list[dict], met_clients: bool = False) -> bytes:
    from fpdf import FPDF
    nu = datetime.now()

    class Rapport(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 6, f'Netwerkrapport {klant}  |  {_nl_datum(nu)}  |  Pagina {self.page_no()} van {{nb}}', align='R')

    p = Rapport(format='A4')
    p.set_auto_page_break(True, margin=18)
    p.set_margins(16, 16, 16)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B = p.epw

    p.set_fill_color(*BLAUW)
    p.rect(0, 0, p.w, 38, 'F')
    p.image(str(MAP / 'logo-wit.png'), x=p.w - 16 - 57.1, y=12.5, h=13)
    p.set_xy(16, 10)
    p.set_font('LatoBlack', '', 20)
    p.set_text_color(255, 255, 255)
    p.cell(0, 9, 'Netwerkrapport')
    p.set_xy(16, 21)
    p.set_font('Lato', '', 12)
    p.cell(0, 7, klant)
    p.set_y(46)

    p.set_font('Lato', '', 10)
    p.set_text_color(*LEI)
    p.multi_cell(B, 5.2, f'Peildatum: {_nl_datum(nu)}. Dit rapport laat zien hoe uw netwerk ervoor staat: de internetverbinding, '
                         'de netwerkapparatuur (router, switches en wifi-punten), de wifi-netwerken en de interne netwerken. '
                         'Justdata beheert en bewaakt deze apparatuur via UniFi.', new_x='LMARGIN', new_y='NEXT')
    p.ln(4)

    alle_dev = [d for x in details for d in x.get('devices') or []]
    online = sum(1 for d in alle_dev if d.get('state') == 'ONLINE')
    up7 = [x['isp7d'].get('uptime') for x in details if (x.get('isp7d') or {}).get('uptime') is not None]
    tegels = [('Locaties', len(details)), ('Apparaten', f'{online}/{len(alle_dev)} online'),
              ('Wifi-netwerken', sum(len(x.get('wifi') or []) for x in details)),
              ('Verbonden apparaten', sum(len(x.get('clients') or []) or (x['site']['counts']['wifiClients'] + x['site']['counts']['wiredClients']) for x in details)),
              ('Internet (7 dagen)', _pct(round(sum(up7) / len(up7), 2)) if up7 else '-')]
    w = (B - 4 * (len(tegels) - 1)) / len(tegels)
    y = p.get_y()
    for i, (t, n) in enumerate(tegels):
        x = 16 + i * (w + 4)
        p.set_fill_color(*((0, 63, 107) if i == 0 else (238, 245, 250)))
        p.rect(x, y, w, 20, 'F')
        p.set_xy(x + 3, y + 2.5)
        p.set_font('LatoBlack', '', 14)
        p.set_text_color(*((255, 255, 255) if i == 0 else NAVY))
        p.cell(w - 6, 9, str(n))
        p.set_xy(x + 3, y + 11.5)
        p.set_font('Lato', '', 8)
        p.cell(w - 6, 5, t)
    p.set_y(y + 27)

    def kop(t: str, ruimte: float = 30):
        if p.get_y() > p.h - 18 - ruimte:
            p.add_page()
        p.set_font('LatoBlack', '', 12)
        p.set_text_color(*NAVY)
        p.cell(0, 7, t, new_x='LMARGIN', new_y='NEXT')
        p.ln(0.5)

    def tabel(kolommen: list[tuple], rijen: list[list], kleur_kol: int | None = None):
        tot = sum(k[1] for k in kolommen)
        breed = [B * k[1] / tot for k in kolommen]

        def kopregel():
            p.set_font('Lato', 'B', 8.5)
            p.set_fill_color(*NAVY)
            p.set_text_color(255, 255, 255)
            for (t, _), bw in zip(kolommen, breed):
                p.cell(bw, 6.6, ' ' + t, fill=True)
            p.ln(6.6)
        kopregel()
        for i, r in enumerate(rijen):
            if p.get_y() > p.h - 24:
                p.add_page()
                kopregel()
            p.set_fill_color(*((244, 247, 250) if i % 2 else (255, 255, 255)))
            for j, (v, bw) in enumerate(zip(r, breed)):
                kl = LEI
                if isinstance(v, tuple):
                    v, kl = v
                p.set_text_color(*kl)
                p.set_font('Lato', 'B' if j == 0 else '', 8.5)
                p.cell(bw, 6.2, ' ' + _kort(v, int(bw / 1.6)), fill=True)
            p.ln(6.2)
        p.ln(4)

    for x in details:
        s = x['site']
        if p.get_y() > p.h - 110:
            p.add_page()
        p.set_fill_color(238, 245, 250)
        p.rect(16, p.get_y(), B, 13, 'F')
        p.set_xy(19, p.get_y() + 2)
        p.set_font('LatoBlack', '', 13)
        p.set_text_color(*NAVY)
        p.cell(B - 6, 9, f"Locatie: {s['name']}")
        p.ln(15)

        # aandachtspunten in gewone taal
        if s.get('reasons'):
            p.set_font('Lato', 'B', 9.5)
            p.set_text_color(*(ROOD if s['state'] == 'err' else ORANJE if s['state'] == 'warn' else LEI))
            p.multi_cell(B, 5, 'Aandachtspunten: ' + '; '.join(s['reasons']) + '.', new_x='LMARGIN', new_y='NEXT')
            p.ln(2)
        else:
            p.set_font('Lato', 'B', 9.5)
            p.set_text_color(*GROEN)
            p.cell(0, 5, 'Alles werkt zoals het hoort: geen aandachtspunten.', new_x='LMARGIN', new_y='NEXT')
            p.ln(2)

        kop('Internetverbinding', 60)
        m1, m7 = x.get('isp24h') or {}, x.get('isp7d') or {}
        tabel([('', 3), ('Laatste 24 uur', 2), ('Laatste 7 dagen', 2)], [
            ['Provider', s.get('isp') or m7.get('isp') or '-', s.get('isp') or m7.get('isp') or '-'],
            ['Beschikbaarheid', _pct(m1.get('uptime', s.get('wanUptime'))), _pct(m7.get('uptime'))],
            ['Gemiddelde vertraging', f"{G.nl(m1.get('latency'))} ms" if m1.get('latency') is not None else '-', f"{G.nl(m7.get('latency'))} ms" if m7.get('latency') is not None else '-'],
            ['Pakketverlies', _pct(m1.get('loss')), _pct(m7.get('loss'))]])
        pts = [q for q in (m7.get('points') or []) if q.get('lat') is not None]
        if len(pts) > 6:
            stap = max(1, len(pts) // 56)
            pts = pts[::stap]
            if p.get_y() > p.h - 70:
                p.add_page()
            p.set_font('Lato', 'B', 9)
            p.set_text_color(*LEI)
            p.cell(0, 5, 'Vertraging van de internetverbinding (ms), laatste 7 dagen', new_x='LMARGIN', new_y='NEXT')
            y0 = p.get_y() + 2
            labels = [str(q.get('t') or '')[8:10] + '-' + str(q.get('t') or '')[5:7] for q in pts]
            G.lijn(p, 26, y0, B - 14, 38, labels, [('vertraging', [q['lat'] or 0 for q in pts], BLAUW)], 'ms', elke=max(1, len(pts) // 7))
            p.set_y(y0 + 48)

        devs = x.get('devices') or []
        if devs:
            kop(f'Netwerkapparatuur ({len(devs)})')
            rijen = []
            for d in sorted(devs, key=lambda d: (d.get('state') != 'OFFLINE', str(d.get('name')).lower())):
                st, kl = STATUS.get(d.get('state'), (str(d.get('state') or '-').capitalize(), LEI))
                rijen.append([d.get('name') or '-', d.get('model') or '-', d.get('ip') or '-', d.get('version') or '-', (st, kl),
                              ('update klaar', ORANJE) if d.get('updatable') else ('actueel', GROEN)])
            tabel([('Naam', 3), ('Model', 2.2), ('IP-adres', 1.8), ('Firmware', 1.6), ('Status', 1.4), ('Software', 1.4)], rijen)
        wifi = x.get('wifi') or []
        if wifi:
            kop(f'Wifi-netwerken ({len(wifi)})')
            tabel([('Naam (SSID)', 3), ('Beveiliging', 3), ('Netwerk', 2), ('Status', 1.3)],
                  [[w.get('name') or '-', (BEVEILIGING.get(str(w.get('security')).upper(), str(w.get('security') or '-')),
                                           ROOD if str(w.get('security')).upper() == 'OPEN' and not w.get('guest') else LEI),
                    w.get('network') or '-', 'aan' if w.get('enabled', True) else 'uit'] for w in wifi])
        net = x.get('networks') or []
        if net:
            kop(f'Netwerken ({len(net)})')
            tabel([('Naam', 3), ('VLAN', 1), ('Adresbereik', 2.5), ('Status', 1.3)],
                  [[n.get('name') or '-', str(n.get('vlan') or ('-' if not n.get('default') else '1')), n.get('subnet') or '-', 'aan' if n.get('enabled', True) else 'uit'] for n in net])
        vpn = (x.get('vpn') or []) + (x.get('tunnels') or [])
        if vpn:
            kop('VPN-verbindingen')
            tabel([('Naam', 3), ('Soort', 2), ('Status', 1.3)], [[v.get('name') or '-', v.get('type') or '-', 'aan' if v.get('enabled', True) else 'uit'] for v in vpn])
        cl = x.get('clients') or []
        if cl:
            draadloos = sum(1 for q in cl if q.get('type') == 'WIRELESS')
            kop('Verbonden apparaten', 20)
            p.set_font('Lato', '', 9.5)
            p.set_text_color(*LEI)
            p.multi_cell(B, 5, f'Op het moment van dit rapport waren {len(cl)} apparaten verbonden: {draadloos} via wifi en {len(cl) - draadloos} met een kabel'
                               f"{', waarvan ' + str(sum(1 for q in cl if q.get('guest'))) + ' gasten' if any(q.get('guest') for q in cl) else ''}.",
                         new_x='LMARGIN', new_y='NEXT')
            p.ln(2)
            if met_clients:
                tabel([('Naam', 3), ('IP-adres', 1.8), ('Verbinding', 1.4), ('Via', 2.4)],
                      [[q.get('name') or '-', q.get('ip') or '-', 'wifi' if q.get('type') == 'WIRELESS' else 'kabel' if q.get('type') == 'WIRED' else q.get('type', '-').lower(),
                        q.get('uplink') or '-'] for q in sorted(cl, key=lambda q: str(q.get('name')).lower())])

    p.ln(4)
    kop('Wat betekent dit?', 30)
    p.set_font('Lato', '', 9.5)
    p.set_text_color(*LEI)
    for t in ('Beschikbaarheid: het deel van de tijd dat uw internetverbinding werkte. Boven 99,9% is uitstekend.',
              'Vertraging: hoe snel gegevens heen en weer gaan. Onder 30 ms merkt u niets; boven 60 ms kan bellen en videovergaderen haperen.',
              'Pakketverlies: gegevens die onderweg verloren gaan. Dit hoort 0% te zijn; vanaf 1% merkt u het bij bellen en vergaderen.',
              'Software (firmware): updates verhelpen fouten en beveiligingslekken. Justdata plant updates buiten werktijd.'):
        p.multi_cell(B, 5, '- ' + t, new_x='LMARGIN', new_y='NEXT')
        p.ln(0.6)
    return bytes(p.output())
