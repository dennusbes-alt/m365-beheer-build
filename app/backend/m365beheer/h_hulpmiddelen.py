"""Hulpmiddelen in het consolevenster (v2.171): schijfruimte en netwerkscan op een computer, zonder iets te installeren.

Zelfde versleutelde kanaal als de verkenner (h_verkenner, console/verkenner.ps1); in Datto RMM hoeft niets te veranderen. Meten en scannen is alleen lezen.
- Schijfruimte: alle mappen en de grootste bestanden van een schijf of map. Bestanden die alleen online staan (OneDrive) tellen niet mee.
  Opruimen (v2.173, con.ruimte.weg): gekozen mappen en bestanden definitief weg, of alleen leeg (prullenbak, tijdelijke bestanden, oude updates).
  `vast()` bepaalt wat nooit weg mag; het scherm toont daar geen knop en de app weigert het ook zelf.
- Netwerkscan: welke apparaten zijn er in het netwerk van deze computer (ping, ARP, DNS, NetBIOS, zes bekende poorten). Alleen privenetwerken,
  hooguit 1024 adressen per keer. Merk uit een korte lijst van bekende MAC-adressen (MERKEN), nooit via internet; onbekend blijft onbekend.
"""
from __future__ import annotations

import ipaddress
import re

from . import h_console as H, h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api

PRIVE = [ipaddress.ip_network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]
MAX_ADRES = 1024
DIENST = {80: 'Webpagina', 443: 'Webpagina (https)', 445: 'Windows-delen', 3389: 'Extern bureaublad', 22: 'SSH', 9100: 'Printer'}
# eerste zes tekens van het MAC-adres per merk (openbare IEEE-toewijzingen); alleen wat je bij klanten vaak ziet
MERKEN = {
    'VMware (virtueel)': '005056 000C29 000569', 'Hyper-V (virtueel)': '00155D', 'VirtualBox (virtueel)': '080027', 'Raspberry Pi': 'B827EB DCA632 E45F01 D83ADD 28CDC1',
    'Synology': '001132 9009D0', 'QNAP': '245EBE 00089B', 'Fortinet': '00090F 906CAC 085B0E 704CA5 E81CBA', 'WatchGuard': '00907F', 'Netgate (pfSense)': '0008A2 90EC77',
    'Ubiquiti': '00156D 002722 0418D6 18E829 245A4C 24A43C 44D9E7 687251 68D79A 70A741 7483C2 74ACB9 788A20 784558 802AA8 AC8BA9 B4FBE4 D021F9 D8B370 DC9FDB E063DA E43883 F09FC2 F492BF FCECDA',
    'Yealink': '001565 805EC0 805E0C 249AD8', 'Brother': '008077 001BA9 30055C', 'Canon': '000085 001E8F 180CAC', 'Epson': '000048 0026AB 64EB8C', 'Kyocera': '00C0EE', 'Ricoh': '000074 002673',
    'Konica Minolta': '00206B', 'Xerox': '0000AA 9C934E', 'Lexmark': '000400 002000', 'Zebra': '00074D', 'Axis': '00408C ACCC8E B8A44F', 'Hikvision': 'C056E3 4419B6 4CBD8F BCAD28', 'Dahua': '3CEF8C 9002A9',
    'Sonos': '000E58 5CAAFD 949F3E 7828CA B8E937 347E5C 48A6B8 542A1B', 'Philips Hue': '001788 ECB5FA', 'TP-Link': '50C7BF 98DAC4 B04E26', 'Netgear': '00146C A040A0 9C3DCF 28C68E',
    'Cisco Meraki': '00180A 881544 E0553D 0C8DDB AC17C8', 'Aruba': '000B86 24DEC6 94B40F', 'HP': '3CD92B 9C8E99 0017A4', 'Dell': '001422 B8CA3A F8BC12 1866DA D4BED9',
}
_MERK = {x: m for m, l in MERKEN.items() for x in l.split()}


# ---------------------------------------------------------------- schijfruimte
@api('con.schijven')
def con_schijven(c: Ctx, b: dict) -> dict:
    s, v = V._v(c, b)
    return {'l': V._doe(v, {'a': 'schijven'}, 60).get('l') or []}


def mappen(t: str) -> list:
    """Regels id, ouder, naam, bytes, bestanden, mappen, alleen online, gewijzigd; een map waarvan de ouder ontbreekt valt weg."""
    uit, er = [], {-1}
    for r in (t or '').split('\n'):
        d = r.split('\t')
        if len(d) != 8:
            continue
        x = {'i': int(d[0]), 'o': int(d[1]), 'n': d[2], 'g': int(d[3]), 'c': int(d[4]), 'd': int(d[5]), 'w': int(d[6]), 't': int(d[7])}
        uit.append(x)
        er.add(x['i'])
    return [x for x in uit if x['o'] in er]


_VAST = [(re.compile(r, re.I), t) for r, t in (
    (r'^[a-z]:$', 'Dit is de hele schijf.'),
    (r'^[a-z]:\\(pagefile|hiberfil|swapfile)\.sys$', 'Dit bestand hoort bij Windows.'),
    (r'^[a-z]:\\(system volume information|recovery|boot|efi|bootmgr|bootnxt|\$winreagent|\$windows\.~bt|perflogs|config\.msi)(\\|$)', 'Dit hoort bij Windows.'),
    (r'^[a-z]:\\windows\.old(\\|$)', 'Haal de vorige Windows weg met Schijfopruiming van Windows.'),
    (r'^[a-z]:\\windows(?!\.)(?!\\(temp|softwaredistribution\\download|logs|minidump|livekernelreports|memory\.dmp)(\\|$))(\\|$)', 'Dit hoort bij Windows.'),
    (r'^[a-z]:\\(program files|program files \(x86\))(\\[^\\]+)?$', 'Verwijder een programma met de verwijderfunctie van het programma zelf.'),
    (r'^[a-z]:\\program files\\windowsapps(\\|$)', 'Hier staan de apps van Windows.'),
    (r'^[a-z]:\\programdata(\\(microsoft|package cache|centrastage|packages))?$', 'Programma\'s hebben deze map nodig.'),
    (r'^[a-z]:\\programdata\\(package cache|centrastage)\\', 'Programma\'s hebben deze map nodig.'),
    (r'^[a-z]:\\users(\\[^\\]+)?$', 'Een heel gebruikersprofiel haal je niet hier weg: dan blijft het in Windows half bestaan.'),
    (r'^[a-z]:\\users\\[^\\]+\\(appdata(\\(local|locallow|roaming)(\\(microsoft|packages))?)?|ntuser\.[^\\]*)$', 'Het profiel van de gebruiker heeft dit nodig.'),
    (r'\.pst$', 'Een Outlook-archief kan de enige kopie van de mail zijn. Overleg eerst; weghalen kan in Bestanden.'),
    (r'\.a?vhdx?$', 'Dit is de schijf van een virtuele computer.'))]
_LEEG = re.compile(r'^[a-z]:\\(\$recycle\.bin|windows\\(temp|logs|softwaredistribution\\download|minidump|livekernelreports)|users\\[^\\]+\\(appdata\\local\\temp|downloads|desktop|documents|pictures|videos|music))$', re.I)


def vast(p: str) -> str:
    """Waarom dit niet weg mag in Schijfruimte ('' = mag)."""
    p = p.rstrip('\\')
    return next((t for r, t in _VAST if r.search(p)), '')


def alleen_leeg(p: str) -> bool:
    """Van deze mappen gaat alleen de inhoud weg: Windows of de gebruiker heeft de map zelf nodig."""
    return bool(_LEEG.match(p.rstrip('\\')))


def _paden(l: list) -> dict:
    op, uit = {x['i']: x for x in l}, {}
    for x in l:
        d, y = [], x
        while y:
            d.append(y['n'])
            y = op.get(y['o'])
        uit[x['i']] = '\\'.join(reversed(d))
    return uit


@api('con.ruimte.weg')
def con_ruimte_weg(c: Ctx, b: dict) -> dict:
    """{id, l: [paden]}: definitief weghalen; wat in gebruik is blijft staan. -> {l: [{p, er, g}], n, m, g, niet, f, stop}"""
    l = list(dict.fromkeys(str(x).rstrip('\\') for x in b.get('l') or [] if str(x).strip()))[:500]
    if not l:
        raise ApiFout('Kies eerst wat er weg mag.')
    for p in l:
        if not re.match(r'^[A-Za-z]:\\', p + '\\') or re.search(r'(^|\\)\.\.?(\\|$)|[/*?"<>|]', p):
            raise ApiFout('Kies een map of bestand uit de lijst.')
        if w := vast(p):
            raise ApiFout(f'{p} kan hier niet weg. {w}')
    l = [p for p in l if not any(p.lower().startswith(q.lower() + '\\') for q in l)]   # een map neemt alles eronder al mee
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'ruim', 'l': l, 'leeg': [p for p in l if alleen_leeg(p)]}, 3600)
    mb = round((r.get('g') or 0) / 1048576)
    V._verslag(v, f"opgeruimd ({mb:,} MB vrij): ".replace(',', '.') + ', '.join(l[:15]) + (f' en {len(l) - 15} andere' if len(l) > 15 else '') + (f" ({r['niet']} onderdelen waren in gebruik en staan er nog)" if r.get('niet') else ''))
    return {'l': r.get('l') or [], 'n': r.get('n') or 0, 'm': r.get('m') or 0, 'g': r.get('g') or 0, 'niet': r.get('niet') or 0, 'f': r.get('f') or [], 'stop': bool(r.get('stop'))}


@api('con.ruimte')
def con_ruimte(c: Ctx, b: dict) -> dict:
    """{id, p}: een schijf ('C:') of map meten. Duurt even; voortgang via con.ruimte.stand, stoppen geeft wat er al is."""
    p = str(b.get('p') or '').strip().rstrip('\\')
    if re.fullmatch(r'[A-Za-z]:', p):
        p += '\\'
    elif not re.match(r'^[A-Za-z]:\\', p):
        raise ApiFout('Kies een schijf of map op deze computer.')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'ruimte', 'p': p}, 900)
    V._verslag(v, f"schijfruimte bekeken: {p}")
    gr = []
    for x in (r.get('b') or '').split('\n'):
        d = x.split('\t', 2)
        if len(d) == 3:
            gr.append({'g': int(d[0]), 't': int(d[1]), 'p': d[2], 'x': vast(d[2])})
    boom = mappen(r.get('l') or '')
    pad = _paden(boom)
    for x in boom:
        x.update(x=vast(pad[x['i']]), l=alleen_leeg(pad[x['i']]))
    return {'p': p.rstrip('\\'), 'mappen': boom, 'wolk': [w for w in (r.get('wolk') or '').split('\n') if w], 'bestanden': gr, 'n': r.get('n') or 0, 'm': r.get('m') or 0, 'g': r.get('g') or 0, 'totaal': r.get('totaal') or 0,
            'vrij': r.get('vrij') or 0, 'dicht': r.get('dicht') or 0, 'over': r.get('over') or 0, 'half': bool(r.get('half')), 'traag': bool(r.get('traag')), 'sec': r.get('sec') or 0}


@api('con.ruimte.stand')
def con_ruimte_stand(c: Ctx, b: dict) -> dict:
    """{id, stop?}: hoever is de meting; met stop: stoppen en laten zien wat er al is."""
    s = H._sessie(c, b)
    v = s.get('best')
    if not v or v['stand'] != 'open':
        return {'fase': '', 'n': 0, 'm': 0, 'g': 0}
    r = V._doe(v, {'a': 'ruimtestop' if b.get('stop') else 'ruimtestand'}, 30)
    return {k: r.get(k) or 0 for k in ('n', 'm', 'g')} | {'fase': r.get('fase') or ''}


# ---------------------------------------------------------------- netwerkscan
def fabrikant(mac: str) -> str:
    """Fabrikant bij een MAC-adres; een willekeurig adres (telefoons, privacy) heeft er geen."""
    m = re.sub(r'[^0-9A-F]', '', (mac or '').upper())
    if len(m) != 12:
        return ''
    if int(m[1], 16) & 2:
        return 'willekeurig adres'
    return _MERK.get(m[:6], '')


def adressen(t: str) -> list[str]:
    """'192.168.1.0/24', '192.168.1.10-50', '192.168.1.1-192.168.2.20' of losse adressen met een komma -> lijst."""
    uit: list[ipaddress.IPv4Address] = []
    for deel in [x for x in re.split(r'[,;\s]+', re.sub(r'\s*-\s*', '-', t or '')) if x]:
        try:
            if '/' in deel:
                n = ipaddress.ip_network(deel, strict=False)
                if n.version != 4 or n.num_addresses > MAX_ADRES * 2:
                    raise ApiFout(f'Dat netwerk is te groot. Scan hooguit {MAX_ADRES} adressen per keer, bijvoorbeeld 192.168.1.0/24.')
                uit += list(n.hosts())
            elif '-' in deel:
                van, tot = deel.split('-', 1)
                a = ipaddress.IPv4Address(van)
                z = ipaddress.IPv4Address(tot if '.' in tot else f"{van.rsplit('.', 1)[0]}.{tot}")
                if z < a or int(z) - int(a) >= MAX_ADRES * 2:
                    raise ApiFout(f'Dat bereik klopt niet of is te groot (hooguit {MAX_ADRES} adressen per keer).')
                uit += [ipaddress.IPv4Address(i) for i in range(int(a), int(z) + 1)]
            else:
                uit.append(ipaddress.IPv4Address(deel))
        except ValueError:
            raise ApiFout(f"'{deel[:40]}' is geen geldig adres of bereik. Voorbeeld: 192.168.1.0/24 of 192.168.1.10-50.") from None
    uit = sorted(set(uit))
    if not uit:
        raise ApiFout('Vul een netwerk in, bijvoorbeeld 192.168.1.0/24.')
    if any(not any(x in n for n in PRIVE) for x in uit):
        raise ApiFout('Alleen netwerken van de klant zelf (10.x, 172.16-31.x en 192.168.x) kun je scannen, geen adressen op internet.')
    if len(uit) > MAX_ADRES:
        raise ApiFout(f'Dit zijn {len(uit)} adressen. Scan er hooguit {MAX_ADRES} per keer.')
    return [str(x) for x in uit]


@api('con.netten')
def con_netten(c: Ctx, b: dict) -> dict:
    """{id}: de netwerken waar deze computer in zit, met het voorstel om te scannen (nooit groter dan 254 adressen)."""
    s, v = V._v(c, b)
    l = []
    for x in V._doe(v, {'a': 'netten'}, 60).get('l') or []:
        try:
            i = ipaddress.ip_interface(f"{x['ip']}/{x.get('mask') or '255.255.255.0'}")
        except ValueError:
            continue
        if not any(i.ip in n for n in PRIVE):
            continue
        net = i.network if i.network.prefixlen >= 24 else ipaddress.ip_network(f'{i.ip}/24', strict=False)
        l.append({**x, 'net': str(i.network), 'scan': str(net), 'deel': net != i.network})
    l.sort(key=lambda x: (not x.get('gw'), bool(re.search(r'vpn|tap|hyper-v|virtual|vmware|docker|wsl', f"{x.get('n')} {x.get('d')}", re.I))))
    return {'l': l}


@api('con.netscan')
def con_netscan(c: Ctx, b: dict) -> dict:
    """{id, bereik}: apparaten in het netwerk van de klant, gezien vanaf deze computer."""
    bereik = str(b.get('bereik') or '').strip()[:400]
    l = adressen(bereik)
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'netscan', 'l': l}, 240)
    uit = []
    for x in r.get('l') or []:
        mac, po = str(x.get('mac') or ''), sorted(int(p) for p in (x.get('p') or []))
        uit.append({'ip': x['ip'], 'ms': x.get('ms', -1), 'ping': bool(x.get('ping')), 'mac': mac, 'vendor': fabrikant(mac), 'name': str(x.get('naam') or ''), 'self': bool(x.get('zelf')),
                    'ports': [{'p': p, 'n': DIENST.get(p, str(p))} for p in po]})
    uit.sort(key=lambda x: int(ipaddress.IPv4Address(x['ip'])))
    V._verslag(v, f"netwerkscan {bereik}: {len(uit)} apparaten gevonden")
    return {'l': uit, 'n': len(l)}
