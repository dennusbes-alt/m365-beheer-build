"""Schermvoorbeelden in de handleidingen die eruitzien als het echte programma (v2.152).

Per scherm kiest `huid(app)` op de naam (bijv. 'Outlook - Agenda', 'Microsoft', 'Authenticator', 'FortiClient') een 'huid': het venster
(Windows 11-venster, Edge met adresbalk en tabblad, iPhone, het Microsoft-aanmeldscherm, het Windows-vergrendelscherm, de blauwe
Windows-installatie) met het eigen pictogram/logo, de eigen kleuren en de eigen indeling (Outlook met mappen links, Teams met de paarse
balk, Verkenner, Instellingen met het menu links, Word/Excel met lint, Bedrijfsportal, MyGlue, VPN-programma's, extern bureaublad).
De inhoud (koppen, knoppen, velden, meldingen) komt uit de handleiding; de huid bepaalt hoe die eruitziet. Alles wordt getekend met
fpdf2 (geen schermafdrukken of plaatjes van derden nodig); logo's zijn eenvoudige nagetekende vormen in de kleuren van het product.
"""
from __future__ import annotations

import random

ORANJE = (217, 119, 6)
WIT = (255, 255, 255)
ZWART = (32, 31, 30)
GRIJS = (96, 94, 92)
LIJN = (209, 209, 209)

# merkkleuren
MS_BLAUW = (0, 103, 184)          # Microsoft-aanmelden
FLUENT = (15, 108, 189)           # Outlook / Windows 11-knoppen
WIN_BLAUW = (0, 120, 212)
TEAMS = (91, 95, 199)
WORD = (24, 90, 189)
EXCEL = (16, 124, 65)
IOS = (0, 122, 255)
MYGLUE = (0, 145, 147)
MYGLUE_DONKER = (24, 37, 58)
FORTI = (218, 41, 28)
WATCHGUARD = (206, 17, 38)
OPENVPN = (234, 126, 32)
EDGE_BALK = (247, 247, 247)


class Huid(dict):
    """Eigenschappen van een schermsoort. __getattr__ voor leesbaarheid."""
    __getattr__ = dict.get


def _h(**kw) -> Huid:
    basis = dict(chrome='win', kleur=FLUENT, knoptekst=WIT, radius=1.2, veld='box', titel='', icoon=None, url='', paneel=None,
                 achter=WIT, tekst=ZWART, kop=ZWART, breed=128, minhoog=0)
    basis.update(kw)
    return Huid(basis)


def huid(app: str) -> Huid:
    a = (app or '').lower()
    naam = app or ''
    vpn = _vpn_huid(a, naam)
    if vpn:
        return vpn
    if a.startswith('microsoft - ') or a == 'microsoft' or 'authenticator instellen' in a and not a.startswith('authenticator'):
        return _h(chrome='login', kleur=MS_BLAUW, radius=0, veld='lijn', url='login.microsoftonline.com', breed=122, titel=naam.split(' - ', 1)[-1])
    if a.startswith('windows - aanmelden'):
        return _h(chrome='lock', kleur=(255, 255, 255), knoptekst=ZWART, veld='lock', tekst=WIT, kop=WIT, breed=122, minhoog=74)
    if a.startswith('windows instellen'):
        return _h(chrome='oobe', kleur=MS_BLAUW, radius=1, breed=128, minhoog=62)
    if a.startswith('bitlocker'):
        return _h(chrome='bitlocker', kleur=WIT, knoptekst=(0, 99, 177), achter=(0, 99, 177), tekst=WIT, kop=WIT, veld='bitlocker', breed=128)
    if a.startswith('authenticator'):
        return _h(chrome='phone', app='authenticator', kleur=WIN_BLAUW, radius=5, veld='ios', breed=64)
    if a.startswith('app store'):
        return _h(chrome='phone', app='appstore', kleur=IOS, radius=5, veld='ios', breed=64)
    if a.startswith('instellingen - wifi') and 'tel' in a:
        return _h(chrome='phone', app='iosinst', kleur=IOS, radius=5, veld='ios', breed=64)
    if a.startswith('outlook') or a in ('ontvanger',):
        sub = naam.split(' - ', 1)[1] if ' - ' in naam else ''
        return _h(chrome='win', paneel='outlook', titel='Outlook', sub=sub, icoon='outlook', minhoog=58, breed=140)
    if 'teams' in a:
        sub = naam.split(' - ', 1)[1] if ' - ' in naam else ''
        return _h(chrome='win', paneel='teams', titel='Microsoft Teams', sub=sub, icoon='teams', kleur=TEAMS, radius=1.5, minhoog=56, breed=140)
    if a.startswith('word'):
        return _h(chrome='office', titel='Offerte 2027.docx - Word', icoon='word', kleur=WORD, band=WORD, minhoog=44, breed=140)
    if a.startswith('excel'):
        return _h(chrome='office', titel='wachtwoorden.csv - Excel', icoon='excel', kleur=EXCEL, band=EXCEL, minhoog=40, breed=140)
    if a.startswith('verkenner') or a == 'onedrive':
        return _h(chrome='win', paneel='verkenner', titel='OneDrive' if a == 'onedrive' else 'Verkenner', icoon='map', minhoog=52, breed=140)
    if a == 'delen':
        return _h(chrome='win', titel='Delen', icoon='onedrive', breed=118)
    if a.startswith('instellingen') or a.startswith('windows hello') or a.startswith('windows update') or a == 'windows - wifi':
        sectie = ('Bluetooth en apparaten' if 'printer' in a else 'Windows Update' if 'update' in a else 'Netwerk en internet' if 'wifi' in a else 'Accounts')
        return _h(chrome='win', paneel='instellingen', titel='Instellingen', icoon='tandwiel', sectie=sectie, minhoog=60, breed=140,
                  paginatitel={'Accounts': 'Accounts > Aanmeldingsopties', 'Bluetooth en apparaten': 'Bluetooth en apparaten > Printers en scanners',
                               'Windows Update': 'Windows Update', 'Netwerk en internet': 'Netwerk en internet > Wifi'}[sectie])
    if a.startswith('windows-beveiliging'):
        return _h(chrome='dialoog', titel='Windows-beveiliging', icoon='schild', breed=110)
    if a.startswith('beveiliging') or a.startswith('meekijken'):
        return _h(chrome='melding', titel='Windows-beveiliging' if a.startswith('beveiliging') else 'Meekijken op afstand', icoon='schild' if a.startswith('beveiliging') else 'beeld', breed=118)
    if a.startswith('verbinding met extern bureaublad'):
        return _h(chrome='rdp', titel='Verbinding met extern bureaublad', icoon='rdp', kleur=(225, 225, 225), knoptekst=ZWART, breed=118)
    if ' - extern bureaublad' in a or (' - start' in a and not a.startswith('start')):
        return _h(chrome='sessie', titel=naam.split(' - ')[0], icoon='rdp', breed=140, minhoog=58)
    if a == 'start':
        return _h(chrome='start', breed=128, minhoog=70)
    if a == 'windows':
        return _h(chrome='ctrlaltdel', breed=128, minhoog=66, kleur=(255, 255, 255), knoptekst=ZWART)
    if a.startswith('bedrijfsportal'):
        return _h(chrome='win', paneel='portal', titel='Bedrijfsportal', icoon='portal', kleur=WIN_BLAUW, minhoog=54, breed=140)
    if a.startswith('mijn aanmeldingen') or a.startswith('beveiligingsgegevens'):
        return _h(chrome='browser', paneel='mysignins', url='mysignins.microsoft.com/security-info', tab='Mijn aanmeldingen', favicon='ms', kleur=MS_BLAUW, radius=0.8, minhoog=50, breed=140)
    if a.startswith('myglue-extensie'):
        return _h(chrome='popup', kleur=MYGLUE, titel='MyGlue', icoon='myglue', breed=84)
    if a.startswith('myglue'):
        return _h(chrome='browser', paneel='myglue', url='app.eu.myglue.com', tab='MyGlue', favicon='myglue', kleur=MYGLUE, radius=1.2, minhoog=50, breed=140,
                  sub=naam.split(' - ', 1)[1] if ' - ' in naam else '')
    if a.startswith('microsoft edge') or a.startswith('browser'):
        sub = naam.split(' - ', 1)[1] if ' - ' in naam else ''
        url = {'wachtwoorden': 'edge://wallet/passwords', 'invoegtoepassingen': 'microsoftedge.microsoft.com/addons', 'training': 'training.bullphish.com'}.get(sub.lower(),
              'edge://extensions' if a == 'microsoft edge' else 'oefening.voorbeeld.nl')
        return _h(chrome='browser', url=url, tab=sub or ('Extensies' if a == 'microsoft edge' else 'Oefenmail'), favicon='edge', kleur=FLUENT, breed=140)
    if a.startswith('afdrukken'):
        return _h(chrome='win', titel='Afdrukken', icoon='printer', breed=118)
    if a.startswith('knipprogramma'):
        return _h(chrome='win', titel='Knipprogramma', icoon='knip', breed=118)
    if a.startswith('installatie'):
        return _h(chrome='win', titel='Installatie', icoon='pakket', breed=118)
    if a.startswith('oud mailprogramma'):
        return _h(chrome='win', titel='Mail', icoon='mail', breed=118)
    return _h(titel=naam, icoon='venster')


def _vpn_huid(a: str, naam: str) -> Huid | None:
    if 'forticlient' in a:
        return _h(chrome='win', titel='FortiClient VPN', icoon='forti', kleur=(0, 121, 193), band=(46, 46, 46), bandtekst='FortiClient VPN', breed=122)
    if 'watchguard' in a:
        return _h(chrome='win', titel='WatchGuard Mobile VPN', icoon='watchguard', kleur=WATCHGUARD, band=(34, 34, 34), bandtekst='WatchGuard Mobile VPN', breed=122)
    if 'openvpn' in a:
        return _h(chrome='win', titel='OpenVPN Connect', icoon='openvpn', kleur=OPENVPN, band=OPENVPN, bandtekst='OpenVPN Connect', radius=3.5, breed=122)
    if a.startswith('windows (ingebouwd)') or a == 'vpn':
        return _h(chrome='win', paneel='instellingen', titel='Instellingen', icoon='tandwiel', sectie='Netwerk en internet', paginatitel='Netwerk en internet > VPN', minhoog=60, breed=140)
    return None


# ---------------------------------------------------------------- pictogrammen en logo's (eenvoudig nagetekend)
def ms_logo(p, x, y, s):
    g = s * 0.08
    d = (s - g) / 2
    for (i, j), kl in zip(((0, 0), (1, 0), (0, 1), (1, 1)), ((242, 80, 34), (127, 186, 0), (0, 164, 239), (255, 185, 0))):
        p.set_fill_color(*kl)
        p.rect(x + i * (d + g), y + j * (d + g), d, d, style='F')


def windows_logo(p, x, y, s, kleur=WIN_BLAUW):
    g = s * 0.07
    d = (s - g) / 2
    p.set_fill_color(*kleur)
    for i in (0, 1):
        for j in (0, 1):
            p.rect(x + i * (d + g), y + j * (d + g), d, d, style='F')


def _tegel(p, x, y, s, kleur, letter, tekst=WIT, r=None):
    p.set_fill_color(*kleur)
    p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=r if r is not None else s * 0.22)
    p.set_font('Lato', 'B', s * 2.0)
    p.set_text_color(*tekst)
    p.set_xy(x, y + s * 0.13)
    p.cell(s, s * 0.74, letter, align='C')


def icoon(p, soort, x, y, s):
    """Pictogram van s mm breed/hoog."""
    if soort == 'outlook':
        p.set_fill_color(40, 168, 234)
        p.rect(x + s * 0.35, y + s * 0.12, s * 0.65, s * 0.76, style='F', round_corners=True, corner_radius=s * 0.1)
        _tegel(p, x, y + s * 0.2, s * 0.6, (16, 104, 189), 'O', r=s * 0.08)
    elif soort == 'teams':
        p.set_fill_color(123, 131, 235)
        p.ellipse(x + s * 0.58, y + s * 0.06, s * 0.32, s * 0.32, style='F')
        p.rect(x + s * 0.45, y + s * 0.38, s * 0.55, s * 0.5, style='F', round_corners=True, corner_radius=s * 0.15)
        _tegel(p, x, y + s * 0.18, s * 0.62, TEAMS, 'T', r=s * 0.08)
    elif soort == 'word':
        _tegel(p, x, y, s, WORD, 'W')
    elif soort == 'excel':
        _tegel(p, x, y, s, EXCEL, 'X')
    elif soort in ('onedrive', 'wolk'):
        p.set_fill_color(0, 120, 212)
        p.ellipse(x + s * 0.05, y + s * 0.38, s * 0.5, s * 0.42, style='F')
        p.ellipse(x + s * 0.28, y + s * 0.18, s * 0.5, s * 0.5, style='F')
        p.set_fill_color(28, 144, 243)
        p.ellipse(x + s * 0.5, y + s * 0.38, s * 0.48, s * 0.42, style='F')
        p.rect(x + s * 0.25, y + s * 0.55, s * 0.5, s * 0.25, style='F')
    elif soort == 'map':
        p.set_fill_color(230, 176, 40)
        p.rect(x, y + s * 0.15, s * 0.45, s * 0.2, style='F', round_corners=True, corner_radius=s * 0.05)
        p.set_fill_color(255, 200, 61)
        p.rect(x, y + s * 0.25, s, s * 0.62, style='F', round_corners=True, corner_radius=s * 0.06)
    elif soort == 'tandwiel':
        p.set_fill_color(110, 110, 110)
        p.ellipse(x + s * 0.1, y + s * 0.1, s * 0.8, s * 0.8, style='F')
        p.set_fill_color(*WIT)
        p.ellipse(x + s * 0.33, y + s * 0.33, s * 0.34, s * 0.34, style='F')
    elif soort == 'schild':
        p.set_fill_color(*WIN_BLAUW)
        p.polygon([(x + s * 0.5, y), (x + s * 0.92, y + s * 0.18), (x + s * 0.86, y + s * 0.62), (x + s * 0.5, y + s), (x + s * 0.14, y + s * 0.62), (x + s * 0.08, y + s * 0.18)], style='F')
    elif soort == 'rdp':
        p.set_fill_color(*WIN_BLAUW)
        p.rect(x, y + s * 0.1, s, s * 0.62, style='F', round_corners=True, corner_radius=s * 0.06)
        p.set_fill_color(150, 200, 240)
        p.rect(x + s * 0.08, y + s * 0.18, s * 0.84, s * 0.46, style='F')
        p.set_fill_color(90, 90, 90)
        p.rect(x + s * 0.4, y + s * 0.72, s * 0.2, s * 0.14, style='F')
        p.rect(x + s * 0.25, y + s * 0.84, s * 0.5, s * 0.07, style='F')
    elif soort == 'portal':
        p.set_fill_color(*WIN_BLAUW)
        p.rect(x, y + s * 0.25, s, s * 0.65, style='F', round_corners=True, corner_radius=s * 0.1)
        p.set_draw_color(*WIN_BLAUW)
        p.set_line_width(s * 0.08)
        p.rect(x + s * 0.32, y + s * 0.08, s * 0.36, s * 0.22, style='D', round_corners=True, corner_radius=s * 0.06)
        p.set_line_width(0.2)
    elif soort == 'myglue':
        p.set_fill_color(*MYGLUE)
        p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=s * 0.22)
        p.set_fill_color(*WIT)
        p.rect(x + s * 0.3, y + s * 0.45, s * 0.4, s * 0.32, style='F', round_corners=True, corner_radius=s * 0.05)
        p.set_draw_color(*WIT)
        p.set_line_width(s * 0.08)
        p.ellipse(x + s * 0.36, y + s * 0.2, s * 0.28, s * 0.36, style='D')
        p.set_line_width(0.2)
    elif soort == 'authenticator':
        p.set_fill_color(*WIN_BLAUW)
        p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=s * 0.22)
        p.set_fill_color(*WIT)
        p.ellipse(x + s * 0.36, y + s * 0.2, s * 0.28, s * 0.28, style='F')
        p.rect(x + s * 0.26, y + s * 0.5, s * 0.48, s * 0.3, style='F', round_corners=True, corner_radius=s * 0.12)
    elif soort == 'appstore':
        p.set_fill_color(*IOS)
        p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=s * 0.22)
        p.set_draw_color(*WIT)
        p.set_line_width(s * 0.08)
        p.line(x + s * 0.5, y + s * 0.2, x + s * 0.28, y + s * 0.72)
        p.line(x + s * 0.5, y + s * 0.2, x + s * 0.72, y + s * 0.72)
        p.line(x + s * 0.22, y + s * 0.56, x + s * 0.78, y + s * 0.56)
        p.set_line_width(0.2)
    elif soort == 'edge':
        p.set_fill_color(12, 89, 164)
        p.ellipse(x, y, s, s, style='F')
        p.set_fill_color(53, 196, 160)
        p.ellipse(x + s * 0.12, y + s * 0.35, s * 0.62, s * 0.55, style='F')
        p.set_fill_color(12, 89, 164)
        p.ellipse(x + s * 0.3, y + s * 0.42, s * 0.42, s * 0.3, style='F')
    elif soort == 'forti':
        p.set_fill_color(*FORTI)
        p.polygon([(x + s * 0.5, y), (x + s, y + s * 0.2), (x + s * 0.9, y + s * 0.7), (x + s * 0.5, y + s), (x + s * 0.1, y + s * 0.7), (x, y + s * 0.2)], style='F')
        p.set_fill_color(*WIT)
        p.rect(x + s * 0.3, y + s * 0.3, s * 0.4, s * 0.1, style='F')
        p.rect(x + s * 0.3, y + s * 0.5, s * 0.3, s * 0.1, style='F')
    elif soort == 'watchguard':
        _tegel(p, x, y, s, WATCHGUARD, 'W', r=s * 0.12)
    elif soort == 'openvpn':
        p.set_fill_color(*OPENVPN)
        p.ellipse(x, y, s, s, style='F')
        p.set_fill_color(*WIT)
        p.ellipse(x + s * 0.32, y + s * 0.22, s * 0.36, s * 0.36, style='F')
        p.rect(x + s * 0.42, y + s * 0.5, s * 0.16, s * 0.3, style='F')
    elif soort == 'printer':
        p.set_fill_color(120, 120, 120)
        p.rect(x, y + s * 0.3, s, s * 0.45, style='F', round_corners=True, corner_radius=s * 0.08)
        p.set_fill_color(*WIT)
        p.rect(x + s * 0.2, y + s * 0.08, s * 0.6, s * 0.25, style='F')
        p.rect(x + s * 0.2, y + s * 0.62, s * 0.6, s * 0.3, style='F')
    elif soort == 'knip':
        p.set_draw_color(196, 43, 28)
        p.set_line_width(s * 0.1)
        p.ellipse(x + s * 0.05, y + s * 0.55, s * 0.35, s * 0.35, style='D')
        p.ellipse(x + s * 0.6, y + s * 0.55, s * 0.35, s * 0.35, style='D')
        p.line(x + s * 0.3, y + s * 0.6, x + s * 0.75, y)
        p.line(x + s * 0.7, y + s * 0.6, x + s * 0.25, y)
        p.set_line_width(0.2)
    elif soort == 'mail':
        p.set_fill_color(*WIN_BLAUW)
        p.rect(x, y + s * 0.18, s, s * 0.64, style='F', round_corners=True, corner_radius=s * 0.08)
        p.set_draw_color(*WIT)
        p.set_line_width(s * 0.07)
        p.line(x + s * 0.06, y + s * 0.26, x + s * 0.5, y + s * 0.58)
        p.line(x + s * 0.94, y + s * 0.26, x + s * 0.5, y + s * 0.58)
        p.set_line_width(0.2)
    elif soort == 'pakket':
        p.set_fill_color(196, 140, 70)
        p.rect(x, y + s * 0.15, s, s * 0.75, style='F', round_corners=True, corner_radius=s * 0.06)
        p.set_fill_color(230, 190, 120)
        p.rect(x + s * 0.42, y + s * 0.15, s * 0.16, s * 0.75, style='F')
    elif soort == 'beeld':
        p.set_fill_color(0, 120, 212)
        p.rect(x, y + s * 0.1, s, s * 0.6, style='F', round_corners=True, corner_radius=s * 0.06)
        p.set_fill_color(90, 90, 90)
        p.rect(x + s * 0.4, y + s * 0.72, s * 0.2, s * 0.16, style='F')
    elif soort == 'ms':
        ms_logo(p, x, y, s)
    else:
        p.set_fill_color(*WIN_BLAUW)
        p.rect(x, y, s, s, style='F', round_corners=True, corner_radius=s * 0.15)
        p.set_fill_color(*WIT)
        p.rect(x + s * 0.12, y + s * 0.3, s * 0.76, s * 0.58, style='F')


def _venstertoetsen(p, x_rechts, y, kleur=(60, 60, 60)):
    """— □ × rechtsboven in een Windows-venster."""
    p.set_draw_color(*kleur)
    p.set_line_width(0.25)
    x = x_rechts - 22
    p.line(x, y, x + 2.6, y)
    p.rect(x + 7.5, y - 1.3, 2.6, 2.6, style='D')
    p.line(x + 15, y - 1.3, x + 17.6, y + 1.3)
    p.line(x + 15, y + 1.3, x + 17.6, y - 1.3)
    p.set_line_width(0.2)


def _tekst(p, x, y, w, t, grootte=8, stijl='', kleur=ZWART, align='L'):
    p.set_font('Lato', stijl, grootte)
    p.set_text_color(*kleur)
    p.set_xy(x, y)
    p.cell(w, grootte * 0.45, str(t), align=align)


def _zoekveld(p, x, y, w, t='Zoeken', bg=(255, 255, 255), rand=LIJN, kleur=GRIJS, r=1.5):
    p.set_fill_color(*bg)
    p.set_draw_color(*rand)
    p.rect(x, y, w, 5, style='DF', round_corners=True, corner_radius=r)
    p.set_draw_color(*kleur)
    p.ellipse(x + 1.6, y + 1.2, 2.2, 2.2, style='D')
    p.line(x + 3.5, y + 3.1, x + 4.3, y + 3.9)
    _tekst(p, x + 5.6, y + 1.3, w - 7, t, 6.5, '', kleur)


# ---------------------------------------------------------------- het scherm
class Scherm:
    """Tekent één schermvoorbeeld. `regels(w, hoog, tekst, grootte, stijl)` en `pijl(x, y, ruimte, woord)` komen uit de PDF-maker."""

    def __init__(self, p, regels, pijl):
        self.p, self.regels, self.pijl = p, regels, pijl

    # -------- hoogte van de inhoud (rijen)
    def inhoud_hoogte(self, s, w, hu):
        R = self.regels
        hh = 2
        for r in s.get('r') or []:
            soort = r[0]
            if soort == 't':
                hh += R(w, 4.4, r[1], 8.5) * 4.4 + 1.6
            elif soort == 'h':
                hh += R(w, 6, r[1], 12, 'B') * 6 + 2.5
            elif soort in ('k', 'K'):
                hh += 10 if hu.chrome != 'phone' else 11
            elif soort in ('v', 'V'):
                hh += 13
            elif soort == 'x':
                hh += 7
            elif soort == 'm':
                hh += R(w - 10, 4.4, r[1], 8.5) * 4.4 + 6
            elif soort == 'mail':
                hh += 16
            elif soort == 'qr':
                hh += 30
        return hh + 2

    def teken(self, s, x_links, beschikbaar, ruimte):
        p = self.p
        hu = huid(str(s.get('app') or ''))
        self._s = s
        w = min(hu.breed, beschikbaar)
        x0 = x_links + (beschikbaar - w) / 2
        boven, links, rechts, onder = self._marges(hu, w)
        wi = w - links - rechts
        hi = max(self.inhoud_hoogte(s, wi, hu), hu.minhoog - boven - onder if hu.minhoog else 0)
        hh = boven + hi + onder
        ruimte(hh + 8)
        y0 = p.get_y() + 1
        self._chrome(hu, x0, y0, w, hh, s)
        self._rijen(s, hu, x0 + links, y0 + boven, wi, x0 + w)
        p.set_y(y0 + hh + 5)

    # -------- marges per huid: (boven, links, rechts, onder)
    def _marges(self, hu, w):
        c, pa = hu.chrome, hu.paneel
        if c == 'phone':
            return {'authenticator': 20, 'appstore': 32}.get(hu.app, 22), 7, 7, 10
        if c == 'login':
            return 34, 18, 18, 14
        if c == 'lock':
            return 34, 26, 26, 16
        if c in ('oobe',):
            return 14, 62, 8, 12
        if c == 'bitlocker':
            return 12, 8, 8, 8
        if c == 'start':
            return 18, 14, 14, 18
        if c == 'ctrlaltdel':
            return 18, 36, 36, 10
        if c == 'sessie':
            return 18, 10, 10, 12
        if c == 'popup':
            return 26, 5, 5, 5
        if c == 'office':
            return 26, 16, 16, 6
        if c == 'browser':
            top = 16 + (9 if pa in ('myglue', 'mysignins') else 0)
            return top, (34 if pa == 'myglue' else 8), 8, 6
        if c == 'rdp':
            return 22, 8, 8, 6
        if c in ('dialoog', 'melding'):
            return 14, 8, 8, 6
        top = 10
        if hu.band:
            top += 11
        if pa == 'outlook':
            return top + 8 + (6 if hu.sub else 0), 34, 6, 5
        if pa == 'teams':
            return top + 7, 22, 6, 5
        if pa == 'verkenner':
            return top + 13, 40, 6, 5
        if pa == 'instellingen':
            return top + 10, 44, 6, 6
        if pa == 'portal':
            return top + 4, 34, 6, 5
        return top + 2, 7, 7, 5

    # -------- buitenkant
    def _schaduw_en_vlak(self, x, y, w, h, kleur=WIT, r=2.0, rand=(200, 200, 200)):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.2, y + 1.4, w, h, style='F', round_corners=True, corner_radius=r)
        p.set_fill_color(*kleur)
        p.set_draw_color(*rand)
        p.rect(x, y, w, h, style='DF', round_corners=True, corner_radius=r)

    def _chrome(self, hu, x, y, w, h, s):
        p = self.p
        c = hu.chrome
        if c == 'phone':
            return self._telefoon(hu, x, y, w, h)
        if c == 'lock':
            return self._vergrendel(x, y, w, h)
        if c == 'oobe':
            return self._oobe(x, y, w, h)
        if c == 'bitlocker':
            self._schaduw_en_vlak(x, y, w, h, (0, 99, 177), 1.0, (0, 99, 177))
            _tekst(p, x + 8, y + 4, w - 16, 'BitLocker-herstel', 11, 'B', WIT)
            return
        if c == 'start':
            return self._startmenu(x, y, w, h)
        if c == 'ctrlaltdel':
            return self._ctrlaltdel(x, y, w, h)
        if c == 'sessie':
            return self._sessie(hu, x, y, w, h)
        if c == 'popup':
            return self._popup(hu, x, y, w, h)
        if c in ('browser', 'login'):
            return self._browser(hu, x, y, w, h)
        if c == 'office':
            return self._office(hu, x, y, w, h)
        # Windows 11-venster
        self._schaduw_en_vlak(x, y, w, h, hu.achter or WIT, 2.0)
        p.set_fill_color(243, 243, 243)
        p.rect(x + 0.2, y + 0.2, w - 0.4, 9, style='F', round_corners=True, corner_radius=2)
        p.rect(x + 0.2, y + 5, w - 0.4, 4.2, style='F')
        if hu.icoon:
            icoon(p, hu.icoon, x + 3, y + 2.2, 4.6)
        titel = hu.titel or ''
        if c == 'win' and hu.paneel == 'outlook':
            titel = 'Outlook'
        _tekst(p, x + 9.5, y + 3, w - 40, titel, 7.5, '', ZWART)
        _venstertoetsen(p, x + w - 2, y + 4.6)
        yy = y + 9.4
        if hu.band:
            p.set_fill_color(*hu.band)
            p.rect(x + 0.2, yy, w - 0.4, 11, style='F')
            if hu.icoon:
                icoon(p, hu.icoon, x + 5, yy + 2.5, 6)
            _tekst(p, x + 13, yy + 3.6, w - 20, hu.bandtekst or '', 10, 'B', WIT)
            yy += 11
        pa = hu.paneel
        if pa == 'outlook':
            self._outlook(hu, x, yy, w, y + h)
        elif pa == 'teams':
            self._teams(hu, x, yy, w, y + h)
        elif pa == 'verkenner':
            self._verkenner(hu, x, yy, w, y + h)
        elif pa == 'instellingen':
            self._instellingen(hu, x, yy, w, y + h)
        elif pa == 'portal':
            self._portal(hu, x, yy, w, y + h)
        elif c == 'rdp':
            p.set_fill_color(0, 84, 166)
            p.rect(x + 0.2, yy, w - 0.4, 12, style='F')
            p.set_fill_color(0, 120, 212)
            p.rect(x + 0.2, yy + 8, w - 0.4, 4, style='F')
            icoon(p, 'rdp', x + 5, yy + 2, 8)
            _tekst(p, x + 15, yy + 2.6, w - 20, 'Verbinding met extern', 8, '', WIT)
            _tekst(p, x + 15, yy + 6.4, w - 20, 'bureaublad', 10, 'B', WIT)
        elif c == 'melding':
            p.set_fill_color(*WIN_BLAUW)
            p.rect(x + 0.2, yy, 1.4, h - 9.6, style='F')

    def _telefoon(self, hu, x, y, w, h):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.4, y + 1.6, w, h, style='F', round_corners=True, corner_radius=8)
        p.set_fill_color(28, 28, 30)
        p.rect(x, y, w, h, style='F', round_corners=True, corner_radius=8)
        bg = (242, 242, 247) if hu.app in ('iosinst',) else WIT
        p.set_fill_color(*bg)
        p.rect(x + 2.2, y + 2.2, w - 4.4, h - 4.4, style='F', round_corners=True, corner_radius=6)
        p.set_fill_color(28, 28, 30)
        p.rect(x + w / 2 - 9, y + 3.6, 18, 4.2, style='F', round_corners=True, corner_radius=2.1)
        _tekst(p, x + 6, y + 4.2, 12, '9:41', 7, 'B', ZWART)
        p.set_draw_color(*ZWART)
        p.rect(x + w - 12, y + 4.6, 5, 2.4, style='D', round_corners=True, corner_radius=0.6)
        p.set_fill_color(*ZWART)
        p.rect(x + w - 11.6, y + 5, 3.6, 1.6, style='F')
        p.set_fill_color(28, 28, 30)
        p.rect(x + w / 2 - 10, y + h - 5, 20, 1.2, style='F', round_corners=True, corner_radius=0.6)
        yy = y + 10
        if hu.app == 'authenticator':
            icoon(p, 'authenticator', x + 6, yy, 6)
            _tekst(p, x + 14, yy + 1.3, w - 20, 'Authenticator', 9.5, 'B', ZWART)
            _tekst(p, x + w - 11, yy + 0.4, 5, '+', 13, '', WIN_BLAUW)
            p.set_draw_color(225, 225, 225)
            p.line(x + 4, yy + 8, x + w - 4, yy + 8)
        elif hu.app == 'appstore':
            kop1 = next((str(r[1]) for r in (self._s.get('r') or []) if r and r[0] == 'h'), '')
            koppen = kop1.lower()
            _zoekveld(p, x + 6, yy, w - 12, kop1 or 'Zoeken', (238, 238, 240), (238, 238, 240), GRIJS, 2.2)
            soort = 'authenticator' if 'authenticator' in koppen else 'myglue' if 'myglue' in koppen else 'appstore'
            icoon(p, soort, x + 7, yy + 7.5, 11)
            _tekst(p, x + 20, yy + 9.5, w - 26, 'App', 6.5, '', GRIJS)
        elif hu.app == 'iosinst':
            _tekst(p, x + 6, yy, w - 12, '< Instellingen', 7.5, '', IOS)
            _tekst(p, x + 6, yy + 4.6, w - 12, 'Wifi', 12, 'B', ZWART)

    def _vergrendel(self, x, y, w, h):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.2, y + 1.4, w, h, style='F', round_corners=True, corner_radius=2)
        # achtergrond zoals het Windows 11-vergrendelscherm: donkerblauw met lichte bloem
        stappen = 24
        for i in range(stappen):
            f = i / (stappen - 1)
            p.set_fill_color(int(10 + 20 * f), int(40 + 60 * f), int(90 + 90 * f))
            p.rect(x, y + h * i / stappen, w, h / stappen + 0.3, style='F')
        r1 = min(w * 0.4, h * 0.8)
        p.set_fill_color(45, 105, 190)
        p.ellipse(x + w - r1 - 3, y + h - r1 - 3, r1, r1, style='F')
        p.set_fill_color(70, 140, 220)
        p.ellipse(x + w - r1 * 0.75 - 6, y + h - r1 * 0.75 - 6, r1 * 0.55, r1 * 0.55, style='F')
        # gebruiker
        cx = x + w / 2
        p.set_fill_color(200, 205, 212)
        p.ellipse(cx - 9, y + 6, 18, 18, style='F')
        p.set_fill_color(150, 156, 166)
        p.ellipse(cx - 3.2, y + 9.5, 6.4, 6.4, style='F')
        p.ellipse(cx - 6, y + 16.5, 12, 10, style='F')
        p.set_fill_color(200, 205, 212)
        p.rect(cx - 9, y + 22, 18, 4, style='F')
        _tekst(p, x, y + 26.5, w, 'Andere gebruiker', 10, 'B', WIT, 'C')
        # taakbalk-symbolen rechtsonder
        _tekst(p, x + w - 30, y + h - 6, 26, 'NL   wifi   aan/uit', 6.5, '', (220, 230, 240), 'R')

    def _oobe(self, x, y, w, h):
        p = self.p
        self._schaduw_en_vlak(x, y, w, h, WIT, 2.0)
        for i in range(20):
            f = i / 19
            p.set_fill_color(int(0 + 20 * f), int(70 + 60 * f), int(140 + 70 * f))
            p.rect(x, y + h * i / 20, 56, h / 20 + 0.3, style='F')
        p.set_fill_color(255, 255, 255)
        p.ellipse(x + 14, y + h / 2 - 14, 28, 28, style='F')
        windows_logo(p, x + 21, y + h / 2 - 7, 14)
        _tekst(p, x + 62, y + 5, w - 70, 'Windows instellen', 7, '', GRIJS)

    def _startmenu(self, x, y, w, h):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.2, y + 1.4, w, h, style='F', round_corners=True, corner_radius=2)
        for i in range(20):
            f = i / 19
            p.set_fill_color(int(20 + 40 * f), int(60 + 70 * f), int(120 + 90 * f))
            p.rect(x, y + h * i / 20, w, h / 20 + 0.3, style='F')
        p.set_fill_color(243, 243, 243)
        p.rect(x + 8, y + 4, w - 16, h - 16, style='F', round_corners=True, corner_radius=3)
        _zoekveld(p, x + 12, y + 7, w - 24, 'Zoeken naar apps, instellingen en documenten', WIT, LIJN, GRIJS, 2.5)
        _tekst(p, x + 14, y + 14, 30, 'Vastgemaakt', 7, 'B', ZWART)
        # taakbalk
        p.set_fill_color(238, 241, 245)
        p.rect(x, y + h - 9, w, 9, style='F')
        bx = x + w / 2 - 22
        windows_logo(p, bx, y + h - 6.8, 4.6)
        for i, ic in enumerate(('map', 'edge', 'outlook', 'teams')):
            icoon(p, ic, bx + 9 + i * 9, y + h - 7, 5)
        _tekst(p, x + w - 22, y + h - 6, 20, '10:30', 6.5, '', ZWART, 'R')

    def _ctrlaltdel(self, x, y, w, h):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.2, y + 1.4, w, h, style='F', round_corners=True, corner_radius=2)
        for i in range(20):
            f = i / 19
            p.set_fill_color(int(8 + 20 * f), int(30 + 50 * f), int(70 + 70 * f))
            p.rect(x, y + h * i / 20, w, h / 20 + 0.3, style='F')
        _tekst(p, x, y + 7, w, 'Ctrl + Alt + Delete', 8, '', (200, 215, 235), 'C')

    def _sessie(self, hu, x, y, w, h):
        p = self.p
        p.set_fill_color(224, 228, 233)
        p.rect(x + 1.2, y + 1.4, w, h, style='F', round_corners=True, corner_radius=2)
        p.set_fill_color(0, 78, 140)
        p.rect(x, y, w, h, style='F', round_corners=True, corner_radius=2)
        # verbindingsbalk bovenaan het externe bureaublad
        p.set_fill_color(30, 64, 120)
        p.rect(x + w / 2 - 30, y, 60, 6, style='F')
        _tekst(p, x + w / 2 - 28, y + 1.4, 56, hu.titel or 'server', 7.5, 'B', WIT, 'C')
        _venstertoetsen(p, x + w / 2 + 31, y + 3, WIT)
        p.set_fill_color(243, 243, 243)
        p.rect(x + 6, y + 10, w - 12, h - 20, style='F', round_corners=True, corner_radius=2)
        p.set_fill_color(238, 241, 245)
        p.rect(x, y + h - 8, w, 8, style='F')
        windows_logo(p, x + w / 2 - 2.3, y + h - 6.2, 4.6)
        _tekst(p, x + 8, y + h - 5.8, 40, 'Extern bureaublad', 6.5, '', GRIJS)

    def _popup(self, hu, x, y, w, h):
        p = self.p
        # stukje van de Edge-werkbalk met het MyGlue-pictogram, daaronder het venster van de extensie
        p.set_fill_color(*EDGE_BALK)
        p.set_draw_color(*LIJN)
        p.rect(x - 10, y, w + 20, 9, style='DF', round_corners=True, corner_radius=2)
        p.set_fill_color(*WIT)
        p.rect(x - 6, y + 2, w - 8, 5, style='DF', round_corners=True, corner_radius=2.5)
        _tekst(p, x - 3, y + 3.2, w - 16, 'leveranciersportaal.voorbeeld.nl/login', 6.5, '', GRIJS)
        icoon(p, 'myglue', x + w - 0.5, y + 2, 5)
        p.set_draw_color(*ORANJE)
        p.set_line_width(0.8)
        p.rect(x + w - 1.3, y + 1.2, 6.6, 6.6, style='D', round_corners=True, corner_radius=1.5)
        p.set_line_width(0.2)
        self._schaduw_en_vlak(x, y + 11, w, h - 11, WIT, 2.0)
        p.set_fill_color(*MYGLUE_DONKER)
        p.rect(x + 0.2, y + 11.2, w - 0.4, 11, style='F', round_corners=True, corner_radius=2)
        p.rect(x + 0.2, y + 17, w - 0.4, 5.2, style='F')
        icoon(p, 'myglue', x + 4, y + 13.5, 6)
        _tekst(p, x + 12, y + 14.8, w - 16, 'MyGlue', 10, 'B', WIT)

    def _browser(self, hu, x, y, w, h):
        p = self.p
        self._schaduw_en_vlak(x, y, w, h, (242, 242, 242) if hu.chrome == 'login' else WIT, 2.0)
        # tabbladbalk
        p.set_fill_color(225, 230, 236)
        p.rect(x + 0.2, y + 0.2, w - 0.4, 8, style='F', round_corners=True, corner_radius=2)
        p.rect(x + 0.2, y + 4, w - 0.4, 4.2, style='F')
        icoon(p, 'edge', x + 3, y + 2, 4)
        p.set_fill_color(*EDGE_BALK)
        p.rect(x + 9, y + 1.6, 46, 6.6, style='F', round_corners=True, corner_radius=1.5)
        fav = hu.favicon or ('ms' if hu.chrome == 'login' else 'edge')
        icoon(p, fav, x + 11, y + 3, 3.4)
        tab = hu.tab or ('Aanmelden bij je account' if hu.chrome == 'login' else '')
        _tekst(p, x + 16, y + 3.2, 37, tab[:30], 6.5, '', ZWART)
        _venstertoetsen(p, x + w - 2, y + 4.2)
        # adresbalk
        p.set_fill_color(*EDGE_BALK)
        p.rect(x + 0.2, y + 8.2, w - 0.4, 7.4, style='F')
        _tekst(p, x + 3, y + 9.6, 12, '<   >   C', 7, '', GRIJS)
        p.set_fill_color(*WIT)
        p.set_draw_color(*LIJN)
        p.rect(x + 20, y + 9.4, w - 34, 5, style='DF', round_corners=True, corner_radius=2.5)
        p.set_draw_color(*GRIJS)
        p.rect(x + 22.4, y + 11.4, 2, 1.7, style='D')
        p.ellipse(x + 22.6, y + 10.4, 1.6, 1.8, style='D')
        _tekst(p, x + 26, y + 10.6, w - 42, hu.url or '', 6.8, '', (60, 60, 60))
        _tekst(p, x + w - 12, y + 10.2, 10, '...', 8, 'B', GRIJS)
        yy = y + 15.6
        if hu.chrome == 'login':
            # witte kaart met het Microsoft-logo, zoals login.microsoftonline.com
            kx, kw = x + 12, w - 24
            p.set_fill_color(205, 205, 205)
            p.rect(kx + 0.6, yy + 5.6, kw, h - 26, style='F')
            p.set_fill_color(*WIT)
            p.rect(kx, yy + 5, kw, h - 26, style='F')
            ms_logo(p, kx + 6, yy + 9, 4.2)
            _tekst(p, kx + 11.6, yy + 9.6, 30, 'Microsoft', 9, 'B', (115, 115, 115))
            _tekst(p, x, y + h - 7.5, w, 'Gebruiksvoorwaarden    Privacy en cookies    ...', 6, '', GRIJS, 'C')
            return
        if hu.paneel == 'myglue':
            p.set_fill_color(*MYGLUE_DONKER)
            p.rect(x + 0.2, yy, w - 0.4, 9, style='F')
            icoon(p, 'myglue', x + 4, yy + 1.6, 5.8)
            _tekst(p, x + 11.5, yy + 2.6, 30, 'MyGlue', 9.5, 'B', WIT)
            _zoekveld(p, x + w - 52, yy + 2, 40, 'Search', (44, 58, 82), (44, 58, 82), (190, 200, 215))
            p.set_fill_color(*MYGLUE)
            p.ellipse(x + w - 9, yy + 1.8, 5.4, 5.4, style='F')
            _tekst(p, x + w - 9, yy + 2.9, 5.4, 'AV', 6, 'B', WIT, 'C')
            # menu links
            p.set_fill_color(246, 248, 250)
            p.rect(x + 0.2, yy + 9, 28, y + h - yy - 9.2, style='F')
            sub = (hu.sub or '').lower()
            for i, it in enumerate(('Home', 'Passwords', 'Documents', 'Configurations', 'Contacts')):
                aan = (it == 'Passwords' and sub in ('passwords', 'import'))
                if aan:
                    p.set_fill_color(214, 240, 240)
                    p.rect(x + 1.5, yy + 11.5 + i * 6.2, 25.5, 5.4, style='F', round_corners=True, corner_radius=1)
                _tekst(p, x + 4, yy + 12.8 + i * 6.2, 22, it, 7, 'B' if aan else '', MYGLUE if aan else (70, 80, 95))
        elif hu.paneel == 'mysignins':
            p.set_fill_color(*WIT)
            p.set_draw_color(*LIJN)
            p.rect(x + 0.2, yy, w - 0.4, 9, style='F')
            p.line(x + 0.2, yy + 9, x + w - 0.2, yy + 9)
            p.set_fill_color(80, 80, 80)
            for i in range(3):
                for j in range(3):
                    p.rect(x + 4 + i * 1.4, yy + 2.6 + j * 1.4, 0.9, 0.9, style='F')
            ms_logo(p, x + 10, yy + 2.6, 3.8)
            _tekst(p, x + 15, yy + 2.8, 50, 'Mijn aanmeldingen', 8, 'B', ZWART)
            p.set_fill_color(*MS_BLAUW)
            p.ellipse(x + w - 9, yy + 1.8, 5.4, 5.4, style='F')
            _tekst(p, x + w - 9, yy + 2.9, 5.4, 'AV', 6, 'B', WIT, 'C')

    def _office(self, hu, x, y, w, h):
        p = self.p
        self._schaduw_en_vlak(x, y, w, h, (243, 243, 243), 2.0)
        band = hu.band or WORD
        p.set_fill_color(*band)
        p.rect(x + 0.2, y + 0.2, w - 0.4, 9, style='F', round_corners=True, corner_radius=2)
        p.rect(x + 0.2, y + 5, w - 0.4, 4.2, style='F')
        icoon(p, hu.icoon, x + 3, y + 2.2, 4.6)
        _tekst(p, x + 10, y + 3, w - 60, hu.titel or '', 7.5, '', WIT)
        _zoekveld(p, x + w / 2 - 6, y + 2, 36, 'Zoeken', tuple(min(255, c + 40) for c in band), tuple(min(255, c + 40) for c in band), WIT)
        _venstertoetsen(p, x + w - 2, y + 4.6, WIT)
        p.set_fill_color(*WIT)
        p.rect(x + 0.2, y + 9.2, w - 0.4, 15, style='F')
        tabs = ('Bestand', 'Start', 'Invoegen', 'Ontwerpen', 'Indeling', 'Verwijzingen', 'Controleren', 'Beeld')
        xx = x + 4
        for i, t in enumerate(tabs):
            p.set_font('Lato', 'B' if i == 1 else '', 7)
            tw = p.get_string_width(t) + 4
            if xx + tw > x + w - 4:
                break
            _tekst(p, xx, y + 10.6, tw, t, 7, 'B' if i == 1 else '', band if i == 1 else ZWART)
            if i == 1:
                p.set_fill_color(*band)
                p.rect(xx + 0.5, y + 14.2, tw - 3, 0.6, style='F')
            xx += tw
        p.set_draw_color(*LIJN)
        p.line(x + 0.2, y + 24.2, x + w - 0.2, y + 24.2)
        # pagina
        p.set_fill_color(*WIT)
        p.rect(x + 12, y + 25.5, w - 24, h - 26, style='F')

    def _outlook(self, hu, x, y, w, yb):
        p = self.p
        p.set_fill_color(*FLUENT)
        p.rect(x + 0.2, y, w - 0.4, 8, style='F')
        p.set_fill_color(*WIT)
        for i in range(3):
            for j in range(3):
                p.rect(x + 3.4 + i * 1.3, y + 2.2 + j * 1.3, 0.8, 0.8, style='F')
        _tekst(p, x + 9, y + 2.4, 20, 'Outlook', 8.5, 'B', WIT)
        _zoekveld(p, x + 36, y + 1.5, w - 70, 'Zoeken', (204, 226, 246), (204, 226, 246), (40, 60, 90))
        p.set_fill_color(*WIT)
        p.ellipse(x + w - 9, y + 1.4, 5.2, 5.2, style='F')
        _tekst(p, x + w - 9, y + 2.4, 5.2, 'AV', 6, 'B', FLUENT, 'C')
        y2 = y + 8
        if hu.sub:
            p.set_fill_color(250, 250, 250)
            p.rect(x + 0.2, y2, w - 0.4, 6, style='F')
            knoppen = {'Nieuw bericht': ('Verzenden', 'Bijvoegen', 'Ondertekenen'), 'Agenda': ('Nieuwe gebeurtenis', 'Vandaag', 'Week'),
                       'Instellingen': ('Account', 'Algemeen', 'E-mail'), 'Regels': ('E-mail', 'Regels', 'Ongewenste e-mail')}.get(hu.sub, (hu.sub,))
            xx = x + 36
            for k in knoppen:
                _tekst(p, xx, y2 + 1.5, 30, k, 6.5, '', ZWART)
                p.set_font('Lato', '', 6.5)
                xx += p.get_string_width(k) + 6
            y2 += 6
        # mappen of agenda links
        p.set_fill_color(245, 245, 245)
        p.rect(x + 0.2, y2, 30, yb - y2 - 0.2, style='F')
        if hu.sub == 'Agenda':
            items = (('December 2026', True), ('ma di wo do vr', False), ('Mijn agenda\'s', True), ('Agenda', False), ('Verjaardagen', False))
        else:
            items = (('Postvak IN', True), ('Concepten', False), ('Verzonden items', False), ('Verwijderde items', False), ('Ongewenste e-mail', False), ('Archief', False))
        for i, (t, b) in enumerate(items):
            yy = y2 + 3 + i * 5.6
            if yy > yb - 6:
                break
            if i == 0 and hu.sub != 'Agenda':
                p.set_fill_color(207, 228, 250)
                p.rect(x + 1.5, yy - 1, 27.5, 5, style='F', round_corners=True, corner_radius=1)
            _tekst(p, x + 4, yy, 25, t, 6.8, 'B' if b else '', ZWART)

    def _teams(self, hu, x, y, w, yb):
        p = self.p
        p.set_fill_color(235, 235, 235)
        p.rect(x + 0.2, y, w - 0.4, 7, style='F')
        _zoekveld(p, x + w / 2 - 30, y + 1, 60, 'Zoeken', WIT, WIT)
        p.set_fill_color(*TEAMS)
        p.ellipse(x + w - 9, y + 0.9, 5.2, 5.2, style='F')
        _tekst(p, x + w - 9, y + 1.9, 5.2, 'AV', 6, 'B', WIT, 'C')
        p.set_fill_color(235, 235, 235)
        p.rect(x + 0.2, y + 7, 18, yb - y - 7.2, style='F')
        sub = (hu.sub or '').lower()
        actief = 'Chat' if 'chat' in sub else 'Agenda' if 'vergadering' in sub else 'Teams' if sub in ('bestanden', '') and 'teams' in (hu.titel or '').lower() and sub else 'Activiteit'
        if not sub:
            actief = 'Teams'
        for i, t in enumerate(('Activiteit', 'Chat', 'Teams', 'Agenda', 'Bestanden')):
            yy = y + 9 + i * 8.6
            if yy > yb - 8:
                break
            aan = t == actief
            p.set_fill_color(*(TEAMS if aan else (190, 190, 200)))
            p.rect(x + 6.5, yy, 5, 4, style='F', round_corners=True, corner_radius=1)
            _tekst(p, x + 0.5, yy + 4.6, 17.5, t, 5.4, 'B' if aan else '', TEAMS if aan else GRIJS, 'C')
            if aan:
                p.set_fill_color(*TEAMS)
                p.rect(x + 0.4, yy - 0.5, 0.8, 5, style='F')

    def _verkenner(self, hu, x, y, w, yb):
        p = self.p
        p.set_fill_color(249, 249, 249)
        p.rect(x + 0.2, y, w - 0.4, 13, style='F')
        _tekst(p, x + 4, y + 1.6, 60, '+ Nieuw     Knippen   Kopiëren   Plakken   Delen   Sorteren   Weergave', 6.5, '', ZWART)
        p.set_fill_color(*WIT)
        p.set_draw_color(*LIJN)
        p.rect(x + 18, y + 6.6, w - 66, 5, style='DF', round_corners=True, corner_radius=1)
        _tekst(p, x + 4, y + 7.8, 14, '<  >  ^', 6.5, '', GRIJS)
        icoon(p, 'onedrive', x + 19.5, y + 7.2, 4)
        _tekst(p, x + 25, y + 7.8, w - 80, '>  OneDrive  >  Documenten', 6.5, '', ZWART)
        _zoekveld(p, x + w - 45, y + 6.6, 40, 'Zoeken in OneDrive')
        p.set_fill_color(*WIT)
        p.rect(x + 0.2, y + 13, 37, yb - y - 13.2, style='F')
        p.set_draw_color(230, 230, 230)
        p.line(x + 37.2, y + 13, x + 37.2, yb - 0.4)
        items = (('Start', 'huis'), ('Galerie', 'beeld'), ('OneDrive', 'onedrive'), ('Bureaublad', 'map'), ('Downloads', 'map'), ('Documenten', 'map'), ('Deze pc', 'beeld'))
        for i, (t, ic) in enumerate(items):
            yy = y + 15.5 + i * 5.4
            if yy > yb - 5:
                break
            icoon(p, ic if ic != 'huis' else 'map', x + 3, yy - 0.2, 3.6)
            _tekst(p, x + 8, yy, 28, t, 6.6, '', ZWART)

    def _instellingen(self, hu, x, y, w, yb):
        p = self.p
        p.set_fill_color(243, 243, 243)
        p.rect(x + 0.2, y, w - 0.4, yb - y - 0.2, style='F')
        p.set_fill_color(150, 160, 175)
        p.ellipse(x + 4, y + 2, 8, 8, style='F')
        _tekst(p, x + 13.5, y + 2.6, 28, 'Anna de Vries', 7, 'B', ZWART)
        _tekst(p, x + 13.5, y + 6, 28, 'anna@voorbeeld.nl', 5.6, '', GRIJS)
        _zoekveld(p, x + 3, y + 12, 37, 'Een instelling zoeken')
        items = ('Systeem', 'Bluetooth en apparaten', 'Netwerk en internet', 'Persoonlijke instellingen', 'Apps', 'Accounts', 'Tijd en taal', 'Privacy en beveiliging', 'Windows Update')
        for i, t in enumerate(items):
            yy = y + 19.5 + i * 5.2
            if yy > yb - 5:
                break
            if t == hu.sectie:
                p.set_fill_color(234, 234, 234)
                p.rect(x + 2.5, yy - 1, 38, 4.8, style='F', round_corners=True, corner_radius=1)
                p.set_fill_color(*WIN_BLAUW)
                p.rect(x + 2.6, yy - 0.1, 0.8, 3, style='F', round_corners=True, corner_radius=0.4)
            _tekst(p, x + 5, yy, 35, t, 6.6, 'B' if t == hu.sectie else '', ZWART)
        _tekst(p, x + 44, y + 1.4, w - 50, hu.paginatitel or hu.sectie or '', 11, 'B', ZWART)

    def _portal(self, hu, x, y, w, yb):
        p = self.p
        p.set_fill_color(*WIT)
        p.rect(x + 0.2, y, w - 0.4, yb - y - 0.2, style='F')
        p.set_fill_color(243, 246, 250)
        p.rect(x + 0.2, y, 30, yb - y - 0.2, style='F')
        for i, t in enumerate(('Start', 'Apps', 'Apparaten', 'Downloads en updates', 'Help')):
            yy = y + 4 + i * 6
            aan = t == 'Apps'
            if aan:
                p.set_fill_color(*WIN_BLAUW)
                p.rect(x + 0.4, yy - 1, 0.9, 4.6, style='F')
            _tekst(p, x + 4, yy, 26, t, 6.8, 'B' if aan else '', WIN_BLAUW if aan else ZWART)

    # -------- rijen in de stijl van de huid
    def _rijen(self, s, hu, xi, y, wi, x_rechts):
        p = self.p
        R = self.regels
        for r in s.get('r') or []:
            soort = r[0]
            if soort == 't':
                p.set_xy(xi, y)
                p.set_font('Lato', '', 8.5)
                p.set_text_color(*(hu.tekst or ZWART))
                n = R(wi, 4.4, r[1], 8.5)
                p.multi_cell(wi, 4.4, r[1], align='L')
                y += n * 4.4 + 1.6
            elif soort == 'h':
                p.set_xy(xi, y)
                grootte = 13 if hu.chrome in ('login', 'oobe') else 12
                p.set_font('Lato', 'B', grootte)
                p.set_text_color(*(hu.kop or ZWART))
                n = R(wi, 6, r[1], 12, 'B')
                p.multi_cell(wi, 6, r[1], align='C' if hu.chrome in ('lock', 'ctrlaltdel') else 'L')
                y += n * 6 + 2.5
            elif soort in ('k', 'K'):
                y = self._knop(hu, xi, y, wi, r[1], soort == 'K', x_rechts)
            elif soort in ('v', 'V'):
                y = self._veld(hu, xi, y, wi, r[1], r[2] if len(r) > 2 else '', soort == 'V', x_rechts)
            elif soort == 'x':
                kl = hu.kleur if hu.kleur != (255, 255, 255) else WIN_BLAUW
                if hu.chrome == 'phone':   # iOS-schakelaar
                    p.set_fill_color(*((52, 199, 89) if r[2] else (220, 220, 225)))
                    p.rect(xi + wi - 9, y + 0.3, 8, 4.6, style='F', round_corners=True, corner_radius=2.3)
                    p.set_fill_color(*WIT)
                    p.ellipse(xi + wi - (5 if r[2] else 8.6), y + 0.7, 3.8, 3.8, style='F')
                    _tekst(p, xi, y + 1, wi - 10, r[1], 8, '', ZWART)
                else:
                    p.set_draw_color(*((120, 120, 120) if not r[2] else kl))
                    p.set_fill_color(*(kl if r[2] else WIT))
                    p.rect(xi, y + 0.8, 4, 4, style='DF', round_corners=True, corner_radius=0.8)
                    if r[2]:
                        p.set_draw_color(*WIT)
                        p.set_line_width(0.6)
                        p.line(xi + 0.9, y + 2.9, xi + 1.8, y + 3.9)
                        p.line(xi + 1.8, y + 3.9, xi + 3.2, y + 1.6)
                        p.set_line_width(0.2)
                    _tekst(p, xi + 6, y + 1, wi - 6, r[1], 8, '', hu.tekst or ZWART)
                y += 7
            elif soort == 'm':
                y = self._melding(hu, xi, y, wi, r[1], r[2] if len(r) > 2 else 'b')
            elif soort == 'mail':
                y = self._mailregel(hu, xi, y, wi, r)
            elif soort == 'qr':
                q = 25
                qx = xi + (wi - q) / 2
                p.set_fill_color(*WIT)
                p.rect(qx - 1.5, y - 0.5, q + 3, q + 3, style='F')
                p.set_fill_color(20, 20, 20)
                rnd = random.Random(7)
                c = q / 21
                for i in range(21):
                    for j in range(21):
                        hoek = any(a <= i < a + 7 and b <= j < b + 7 for a, b in ((0, 0), (14, 0), (0, 14)))
                        if hoek:
                            rand = i in (0, 6, 14, 20) or j in (0, 6, 14, 20)
                            midden = any(a + 2 <= i <= a + 4 and b + 2 <= j <= b + 4 for a, b in ((0, 0), (14, 0), (0, 14)))
                            if rand or midden:
                                p.rect(qx + i * c, y + 1 + j * c, c, c, style='F')
                        elif rnd.random() < 0.48:
                            p.rect(qx + i * c, y + 1 + j * c, c, c, style='F')
                y += 30

    def _knop(self, hu, xi, y, wi, tekst, nadruk, x_rechts):
        p = self.p
        c = hu.chrome
        p.set_font('Lato', 'B', 8.5)
        tw = p.get_string_width(tekst)
        if c == 'phone':
            bw, bh, r = wi, 7.5, 3.75 if hu.app == 'appstore' else 2.2
            if hu.app == 'appstore':
                bw, bh = tw + 12, 6.5
        elif c == 'login':
            bw, bh, r = max(26, tw + 10), 7.5, 0
        elif c in ('lock', 'ctrlaltdel'):
            bw, bh, r = (wi if c == 'ctrlaltdel' else max(26, tw + 10)), 7, 1
        else:
            bw, bh, r = min(wi, tw + 12), 7, hu.radius or 1.2
        if c == 'login':
            bx = xi + wi - bw          # Microsoft zet de knop rechts
        elif c == 'phone' and hu.app == 'appstore':
            bx = xi + wi - bw
        elif c in ('lock',):
            bx = xi + (wi - bw) / 2
        else:
            bx = xi
        if c in ('start',):                     # vastgemaakte app in het startmenu
            return self._starttegel(hu, xi, y, wi, tekst, nadruk, x_rechts)
        hoofd = nadruk or c in ('login',) and False
        kl = hu.kleur or FLUENT
        if c == 'ctrlaltdel':
            kl_bg = (255, 255, 255, 40)
        if nadruk:
            p.set_draw_color(*ORANJE)
            p.set_line_width(1.1)
            p.rect(bx - 1.2, y - 1.2, bw + 2.4, bh + 2.4, style='D', round_corners=True, corner_radius=(r or 0) + 1)
            p.set_line_width(0.2)
        if c == 'ctrlaltdel':
            if nadruk:
                p.set_fill_color(255, 255, 255)
                p.rect(bx, y, bw, bh, style='F', round_corners=True, corner_radius=1)
                _tekst(p, bx, y + 1.6, bw, tekst, 8.5, 'B', ZWART, 'C')
            else:
                _tekst(p, bx, y + 1.6, bw, tekst, 8.5, '', WIT, 'C')
        elif nadruk or c in ('phone',) and hu.app != 'iosinst':
            p.set_fill_color(*kl)
            p.rect(bx, y, bw, bh, style='F', round_corners=bool(r), corner_radius=r)
            _tekst(p, bx, y + (bh - 3.8) / 2, bw, tekst, 8.5, 'B', hu.knoptekst or WIT, 'C')
        else:
            if c == 'phone':
                _tekst(p, bx, y + 1.6, bw, tekst, 8.5, '', IOS, 'L')
            else:
                p.set_fill_color(*((251, 251, 251) if hu.achter == WIT or not hu.achter else hu.achter))
                p.set_draw_color(*((210, 210, 210) if hu.chrome != 'bitlocker' else WIT))
                p.rect(bx, y, bw, bh, style='DF', round_corners=bool(r), corner_radius=r)
                _tekst(p, bx, y + (bh - 3.8) / 2, bw, tekst, 8.5, '', hu.tekst or ZWART, 'C')
        if nadruk:
            self.pijl(bx + bw + 3, y + bh / 2, x_rechts - (bx + bw) - 5, 'klik hier' if hu.chrome != 'phone' else 'tik')
        return y + bh + 3.2

    def _starttegel(self, hu, xi, y, wi, tekst, nadruk, x_rechts):
        p = self.p
        soort = {'outlook': 'outlook', 'teams': 'teams', 'onedrive': 'onedrive', 'word': 'word', 'excel': 'excel', 'edge': 'edge'}.get(tekst.lower(), 'venster')
        if nadruk:
            p.set_fill_color(225, 232, 240)
            p.rect(xi, y - 0.5, 50, 8.4, style='F', round_corners=True, corner_radius=1.5)
            p.set_draw_color(*ORANJE)
            p.set_line_width(1.0)
            p.rect(xi - 1, y - 1.5, 52, 10.4, style='D', round_corners=True, corner_radius=2)
            p.set_line_width(0.2)
        icoon(p, soort, xi + 2, y + 0.6, 6)
        _tekst(p, xi + 10, y + 2, 40, tekst, 8.5, 'B' if nadruk else '', ZWART)
        if nadruk:
            self.pijl(xi + 54, y + 3.8, x_rechts - xi - 56, 'klik hier')
        return y + 10

    def _veld(self, hu, xi, y, wi, label, waarde, nadruk, x_rechts):
        p = self.p
        c = hu.veld
        fw = wi * (0.74 if nadruk else 1)
        if c == 'lijn':                           # Microsoft-aanmelden: alleen een lijn onder het veld
            _tekst(p, xi, y + 4.4, fw, waarde or label, 9, '', ZWART if waarde else GRIJS)
            p.set_draw_color(*(ORANJE if nadruk else (102, 102, 102)))
            p.set_line_width(0.9 if nadruk else 0.3)
            p.line(xi, y + 9.6, xi + fw, y + 9.6)
            p.set_line_width(0.2)
            if nadruk:
                self.pijl(xi + fw + 2, y + 8, x_rechts - (xi + fw) - 4, 'typ')
            return y + 13
        if c == 'lock':
            fw = wi * (0.8 if nadruk else 1)
            fx = xi + (wi - fw) / 2 if not nadruk else xi
            p.set_fill_color(240, 244, 250)
            p.set_draw_color(*(ORANJE if nadruk else (240, 244, 250)))
            p.set_line_width(0.9 if nadruk else 0.2)
            p.rect(fx, y + 2, fw, 7.5, style='DF', round_corners=True, corner_radius=1)
            p.set_line_width(0.2)
            _tekst(p, fx + 2.5, y + 3.8, fw - 5, waarde or label, 9, '', ZWART if waarde else GRIJS)
            p.set_fill_color(*WIN_BLAUW)
            p.rect(fx + fw - 7, y + 2.8, 6, 6, style='F', round_corners=True, corner_radius=0.8)
            _tekst(p, fx + fw - 7, y + 4.1, 6, '>', 8, 'B', WIT, 'C')
            if nadruk:
                self.pijl(fx + fw + 2, y + 5.7, x_rechts - (fx + fw) - 4, 'typ')
            return y + 13
        _tekst(p, xi, y, wi, label, 7, '', hu.tekst if hu.chrome == 'bitlocker' else GRIJS)
        if c == 'ios':
            p.set_fill_color(242, 242, 247)
            p.set_draw_color(*(ORANJE if nadruk else (242, 242, 247)))
            p.set_line_width(0.9 if nadruk else 0.2)
            p.rect(xi, y + 4, fw, 7, style='DF', round_corners=True, corner_radius=2)
        else:
            p.set_fill_color(*WIT)
            p.set_draw_color(*(ORANJE if nadruk else (200, 200, 200)))
            p.set_line_width(0.9 if nadruk else 0.25)
            p.rect(xi, y + 4, fw, 7, style='DF', round_corners=True, corner_radius=1 if c != 'bitlocker' else 0)
            if not nadruk and c == 'box':
                p.set_draw_color(140, 140, 140)
                p.set_line_width(0.35)
                p.line(xi + 0.5, y + 10.9, xi + fw - 0.5, y + 10.9)
        p.set_line_width(0.2)
        _tekst(p, xi + 2, y + 5.6, fw - 4, str(waarde or '')[:60], 8.5, '', ZWART)
        if nadruk:
            self.pijl(xi + fw + 2, y + 7.5, x_rechts - (xi + fw) - 4, 'typ')
        return y + 13

    def _melding(self, hu, xi, y, wi, tekst, soort):
        p = self.p
        kleuren = {'g': ((223, 246, 221), (16, 124, 16)), 'o': ((255, 244, 206), (157, 93, 0)), 'r': ((253, 231, 233), (196, 43, 28)), 'b': ((235, 243, 252), WIN_BLAUW)}
        bg, fg = kleuren.get(soort, kleuren['b'])
        n = self.regels(wi - 10, 4.4, tekst, 8.5)
        hm = n * 4.4 + 4
        p.set_fill_color(*bg)
        p.set_draw_color(*tuple(max(0, c - 25) for c in bg))
        p.rect(xi, y, wi, hm, style='DF', round_corners=True, corner_radius=1.2)
        p.set_fill_color(*fg)
        p.ellipse(xi + 2, y + 1.9, 3.6, 3.6, style='F')
        _tekst(p, xi + 2, y + 2.3, 3.6, '!' if soort in ('o', 'r') else ('v' if soort == 'g' else 'i'), 6.5, 'B', WIT, 'C')
        p.set_xy(xi + 7.5, y + 2)
        p.set_font('Lato', '', 8.5)
        p.set_text_color(*ZWART)
        p.multi_cell(wi - 9, 4.4, tekst, align='L')
        return y + hm + 2

    def _mailregel(self, hu, xi, y, wi, r):
        """Een bericht in de berichtenlijst van Outlook (ongelezen: blauwe streep en vet)."""
        p = self.p
        p.set_fill_color(*WIT)
        p.set_draw_color(230, 230, 230)
        p.rect(xi, y, wi, 14, style='DF')
        p.set_fill_color(*FLUENT)
        p.rect(xi, y, 0.9, 14, style='F')
        afz = str(r[1])
        naam = afz.split('<')[0].strip() or afz
        kl = [(0, 120, 212), (202, 80, 16), (135, 100, 184), (0, 153, 188), (16, 124, 16)][sum(map(ord, naam)) % 5]
        p.set_fill_color(*kl)
        p.ellipse(xi + 2.4, y + 2.6, 7, 7, style='F')
        init = ''.join(w[0] for w in naam.split()[:2]).upper() or '?'
        _tekst(p, xi + 2.4, y + 4.4, 7, init, 7, 'B', WIT, 'C')
        _tekst(p, xi + 11, y + 1.6, wi - 30, naam[:44], 8.5, 'B', ZWART)
        _tekst(p, xi + wi - 16, y + 1.8, 14, '10:24', 6.5, '', GRIJS, 'R')
        _tekst(p, xi + 11, y + 5.6, wi - 13, str(r[2])[:60], 8, 'B', FLUENT)
        adres = afz[afz.find('<') + 1:afz.find('>')] if '<' in afz else ''
        _tekst(p, xi + 11, y + 9.4, wi - 30, adres[:60], 7, '', GRIJS)
        if len(r) > 3 and r[3]:
            p.set_fill_color(255, 244, 206)
            p.rect(xi + wi - 16, y + 8.8, 14, 4, style='F', round_corners=True, corner_radius=1)
            _tekst(p, xi + wi - 16, y + 9.4, 14, 'Extern', 6.5, 'B', (157, 93, 0), 'C')
        return y + 16
