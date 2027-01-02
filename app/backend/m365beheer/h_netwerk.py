"""Netwerkscan in het consolevenster (v2.174): welke apparaten zitten er in het netwerk van de klant, hoe heten ze en wat zijn het.

De scan draait op de computer van de klant (verkenner.ps1 'netscan' + console/netwerk.cs), alleen privenetwerken, hooguit 1024 adressen (h_hulpmiddelen.adressen).
- Naam: eigen naam (per klant bewaard, GEDEELD 'netwerk-namen'), Datto RMM, DNS, Windows, netwerknamen (mDNS, LLMNR, SNMP, UPnP), anders de titel van de webpagina.
  `naamBron` zegt waar de naam vandaan komt. Geen enkele bron meldt zich aan op een apparaat.
- Merk: officiele IEEE-lijst (rapport/merken.gz, gemaakt met Scripts/merken/maak.py uit oui.csv), anders wat het apparaat over zichzelf vertelt. Nooit via internet.
- Soort: uit merk, model, poorten en teksten (`soort`). Twijfel = leeg, nooit gokken.
Beheren van een apparaat (webpagina, extern bureaublad, SSH) gaat via h_netweb.
"""
from __future__ import annotations

import gzip
import ipaddress
import logging
import re
import sys
import time
from pathlib import Path

from . import h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api
from .h_hulpmiddelen import adressen

log = logging.getLogger('m365beheer')
NAMEN = 'netwerk-namen'
# poort -> (naam, hoe je hem opent): web/webs = webpagina, rdp, ssh, '' = alleen tonen
DIENST = {80: ('Webpagina', 'web'), 443: ('Webpagina (https)', 'webs'), 8080: ('Webpagina 8080', 'web'), 8443: ('Webpagina 8443 (https)', 'webs'), 5000: ('Webpagina 5000', 'web'), 5001: ('Webpagina 5001 (https)', 'webs'),
          3389: ('Extern bureaublad', 'rdp'), 22: ('SSH', 'ssh'), 445: ('Windows-delen', 'deel'), 9100: ('Printer', ''), 631: ('Printer (IPP)', ''), 21: ('FTP', ''), 23: ('Telnet', ''), 53: ('DNS-server', ''),
          554: ('Camerabeeld', ''), 5060: ('Telefonie (SIP)', ''), 5900: ('VNC', ''), 8009: ('Google Cast', ''), 8291: ('MikroTik-beheer', ''), 62078: ('iPhone of iPad', '')}
_MERK: dict[str, str] = {}


def _lees(naam: str, *deel: str) -> Path:
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    return basis.joinpath(*deel, naam)


def code() -> str:
    return _lees('netwerk.cs', 'console').read_text(encoding='utf-8-sig').replace('\r\n', '\n')


def fabrikant(mac: str) -> str:
    """Fabrikant bij een MAC-adres; een wisselend adres (telefoons, privacy) heeft er geen."""
    m = re.sub(r'[^0-9A-F]', '', (mac or '').upper())
    if len(m) != 12 or int(m[1], 16) & 2:
        return ''
    if not _MERK:
        try:
            with gzip.open(_lees('merken.gz', 'rapport'), 'rt', encoding='utf-8') as f:
                for r in f:
                    n, p = r.rstrip('\n').split('\t')
                    _MERK.update((p[i:i + 6], n) for i in range(0, len(p), 6))
        except (OSError, ValueError):
            log.warning('De merkenlijst is niet te lezen')
            _MERK['-'] = ''
    return _MERK.get(m[:6], '')


def wisselend(mac: str) -> bool:
    m = re.sub(r'[^0-9A-F]', '', (mac or '').upper())
    return len(m) == 12 and bool(int(m[1], 16) & 2)


# wat een apparaat zelf vertelt -> merk. Alleen gebruikt als het MAC-adres niets of alleen de netwerkkaart zegt.
_TEKSTMERK = [(r'fritz!?', 'AVM (Fritz!Box)'), (r'draytek|vigor', 'DrayTek'), (r'synology|diskstation', 'Synology'), (r'qnap', 'QNAP'), (r'unifi|ubiquiti|ubnt|edgeos|airos', 'Ubiquiti'), (r'yealink', 'Yealink'), (r'gigaset', 'Gigaset'),
              (r'snom', 'Snom'), (r'grandstream', 'Grandstream'), (r'hikvision|dnvrs-webs|app-webs', 'Hikvision'), (r'dahua', 'Dahua'), (r'\baxis\b', 'Axis'), (r'sonos', 'Sonos'), (r'pfsense', 'pfSense'), (r'opnsense', 'OPNsense'),
              (r'fortigate|fortinet', 'Fortinet'), (r'watchguard|fireware', 'WatchGuard'), (r'mikrotik|routeros', 'MikroTik'), (r'tp-?link|omada', 'TP-Link'), (r'netgear|orbi', 'Netgear'), (r'zyxel', 'Zyxel'), (r'aruba|procurve', 'HPE Aruba'),
              (r'meraki', 'Cisco Meraki'), (r'\bcisco\b', 'Cisco'), (r'hp (laserjet|officejet|color|envy|smart|ethernet)|\bhp\b.*(laserjet|officejet)|jetdirect|hewlett', 'HP'), (r'brother|\bbrn[0-9a-f]{12}', 'Brother'), (r'\bcanon\b', 'Canon'),
              (r'epson', 'Epson'), (r'kyocera|ecosys|taskalfa', 'Kyocera'), (r'ricoh', 'Ricoh'), (r'konica|bizhub', 'Konica Minolta'), (r'xerox', 'Xerox'), (r'lexmark', 'Lexmark'), (r'\bzebra\b|zebranet', 'Zebra'),
              (r'chromecast|google home|nest', 'Google'), (r'philips hue|\bhue bridge', 'Philips Hue'), (r'shelly', 'Shelly'), (r'vmware|esxi', 'VMware'), (r'proxmox', 'Proxmox'), (r'\bidrac\b', 'Dell'), (r'\bilo\b ?\d', 'HPE')]
_KAART = re.compile(r'netwerkkaart|wifi-kaart|wifi-onderdeel|laptop of pc|virtueel', re.I)
_SAAI = re.compile(r'^(index|home|home ?page|login|log ?in|log on|sign ?in|inloggen|aanmelden|welcome|welkom|web ?(server|service|interface|page|ui|admin|manager|client)?|default( web)? ?(page|site)?|untitled( document)?|document|loading.*|redirect.*|main( page)?|dashboard|portal|router|test( page)?|'
                   r'\d{3}\b.*|(object |document |page )?(moved|not found).*|error.*|forbidden.*|unauthorized.*|bad request.*|access denied.*|it works!?|apache.*|nginx.*|iis.*|microsoft-iis.*|localhost(\.localdomain)?|title|management|administration|device|status|system|http server.*|url=.*|.*\bplease wait\b.*)$', re.I)


def _net(t) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f<>]', ' ', str(t or ''))).strip(' .\t')[:120]


def _hostnaam(t: str) -> str:
    """'printer-balie.local' / 'pc01.klant.lan' -> zonder de staart van het lokale netwerk; een adres is geen naam."""
    t = re.sub(r'\.(local|lan|home|localdomain|fritz\.box|internal|home\.arpa)$', '', _net(t), flags=re.I)
    if not t or re.fullmatch(r'[\d.\-]+', t) or t.endswith('.arpa') or re.fullmatch(r'(ip|host|dhcp|unknown|unallocated|client)?[-_.]?(\d{1,3}[-_.]){3}\d{1,3}(\..*)?', t, re.I):
        return ''
    return t


def naam(x: dict, i: dict, rmm: str = '', eigen: str = '') -> tuple[str, str]:
    """(naam, bron): de beste naam die bekend is."""
    for w, bron in ((eigen, 'zelf ingevuld'), (rmm, 'Datto RMM'), (x.get('naam') if x.get('zelf') else '', 'Windows')):
        if w:
            return _net(w), bron
    for k, bron in (('dns', 'DNS'), ('win', 'Windows'), ('netbios', 'Windows'), ('mdns', 'netwerknaam'), ('llmnr', 'netwerknaam'), ('snmp', 'apparaatnaam')):
        w = _hostnaam(x.get('dns') if k == 'dns' else i.get(k))
        if w and not _SAAI.match(w):
            win = _hostnaam(i.get('win'))   # 'dc01.klant.nl' en Windows zegt DC01: dan gewoon DC01 (het domein staat bij de details)
            return (win if win and w.lower().startswith(win.lower() + '.') else w), bron
    for k, bron in (('vriend', 'apparaatnaam'), ('upnp', 'apparaatnaam'), ('dienst', 'apparaatnaam'), ('titel', 'webpagina'), ('realm', 'webpagina')):
        w = re.sub(r'^[0-9A-F]{12}@', '', _net(i.get(k)), flags=re.I)
        w = re.sub(r'\s*\(?\b\d{1,3}(\.\d{1,3}){3}\b\)?:?\s*', ' ', w).strip(' -|:')
        w = re.sub(r'^(welcome to|welkom bij|log ?in( to)?|inloggen( bij)?)\s+|\s*[-|:]\s*(log ?in|sign ?in|inloggen|home|index)$', '', w, flags=re.I).strip(' -|:')
        if len(w) > 2 and not _SAAI.match(w) and not re.fullmatch(r'[0-9a-f:\-]{12,}', w, re.I):
            return w[:70], bron
    w = _hostnaam(i.get('cert'))
    if w and re.search('[a-z]', w, re.I) and ' ' not in w and not re.search(r'^(localhost|ssl|self|default|example|router|device)|self-?signed|\*', w, re.I) and len(w) < 50:
        return w, 'certificaat'
    return '', ''


def merk(mac: str, tekst: str) -> str:
    m = fabrikant(mac)
    if m and not _KAART.search(m):
        return m
    uit = next((n for p, n in _TEKSTMERK if re.search(p, tekst, re.I)), '')
    return uit or m


def soort(x: dict, i: dict, po: list[int], m: str, tekst: str, gw: bool, rmm: dict | None) -> str:
    """Wat is het? Alleen als er een duidelijke aanwijzing is."""
    p, t, mk = set(po), tekst.lower(), m.lower()
    zit = lambda w: re.search(w, t)  # noqa: E731
    if gw:
        return 'router'
    if rmm:
        return 'server' if 'server' in f"{rmm.get('type')} {rmm.get('os')}".lower() else 'computer'
    if p & {9100} or zit(r'laserjet|officejet|jetdirect|bizhub|ecosys|taskalfa|imagerunner|\bprinter\b|\bmfc-|\b(hl|dcp)-l?\d|\bbrn[0-9a-f]{12}|workforce|ecotank|zebranet') or i.get('dsoort') in ('ipp', 'ipps', 'printer', 'pdl-datastream', 'uscan') or re.search(r'^(brother|kyocera|ricoh|konica|lexmark|xerox|zebra|seiko epson|epson)', mk):
        return 'printer'
    if re.search(r'synology|qnap|asustor|terramaster', mk) or zit(r'diskstation|synology|qnap|truenas|readynas'):
        return 'nas'
    if re.search(r'hikvision|dahua|axis|reolink|foscam|hanwha|vivotek|mobotix', mk) or 554 in p or zit(r'ip ?camera|\bnvr\b|\bdvr\b|network video'):
        return 'camera'
    if re.search(r'yealink|gigaset|snom|grandstream|polycom|^poly$|fanvil|mitel|auerswald', mk) or (5060 in p and 445 not in p and not re.search(r'avm|draytek', mk)):
        return 'telefoon'
    if zit(r'access ?point|\bu[67]-|unifi ap|\buap\b|\beap\d|instant on'):
        return 'wifi'
    if re.search(r'fortinet|watchguard|draytek|avm|netgate|pfsense|opnsense|sonicwall|sophos', mk) or zit(r'pfsense|opnsense|fortigate|fritz!?box|\brouter\b|firewall|edgerouter|\bgateway\b'):
        return 'router'
    if zit(r'\bswitch\b|procurve|catalyst|usw-|\bjg?l?\d{3}[a-z]\b.*switch'):
        return 'switch'
    if re.search(r'ubiquiti|aruba|ruckus|meraki|mikrotik|tp-link|netgear|zyxel|cambium|^cisco', mk):
        return 'netwerk'
    if re.search(r'sonos|philips hue|shelly|tuya|espressif|nest|ring|somfy|signify|securitas|honeywell|nuki|eneco|solaredge|sma solar|enphase', mk) or i.get('dsoort') in ('googlecast', 'airplay', 'raop', 'sonos', 'hue', 'hap', 'shelly', 'esphomelib') or 8009 in p:
        return 'slim'
    if zit(r'esxi|proxmox|\bidrac\b|integrated lights-out|\bilo\b') or (i.get('win') and p >= {53, 445}):
        return 'server'
    if 62078 in p or wisselend(x.get('mac') or ''):
        return 'mobiel'
    if i.get('win') or i.get('netbios') or p & {445, 3389} or x.get('zelf'):
        return 'computer'
    if re.search(r'laptop of pc|netwerkkaart|wifi-kaart', mk) or re.search(r'^(dell|lenovo|msi|gigabyte|asus|acer|micro-?star)', mk):
        return 'computer'
    return ''


SOORT = {'router': 'Router of firewall', 'server': 'Server', 'computer': 'Computer', 'printer': 'Printer', 'nas': 'NAS (opslag)', 'camera': 'Camera', 'telefoon': 'Telefoontoestel', 'wifi': 'Wifi-punt', 'switch': 'Switch', 'netwerk': 'Netwerkapparaat',
         'slim': 'Slim apparaat', 'mobiel': 'Telefoon of tablet'}
_WIN = ((26100, 'Windows 11 24H2 of nieuwer / Server 2025'), (22000, 'Windows 11'), (20348, 'Windows Server 2022'), (19041, 'Windows 10'), (17763, 'Windows 10 1809 / Server 2019'), (14393, 'Windows 10 1607 / Server 2016'), (10240, 'Windows 10'),
        (9600, 'Windows 8.1 / Server 2012 R2'), (9200, 'Windows 8 / Server 2012'), (7600, 'Windows 7 / Server 2008 R2'))


def model(i: dict) -> str:
    """Model of systeem zoals het apparaat het zelf noemt."""
    for k in ('model', 'upmodel', 'descr'):
        w = _net(i.get(k))
        if w and not _SAAI.match(w):
            return w[:110]
    m = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', str(i.get('winver') or ''))
    if m and int(m[1]) == 10 or m and int(m[1]) == 6 and int(m[3]) >= 7600:
        return next((n for b, n in _WIN if int(m[3]) >= b), '')
    return ''


# ---------------------------------------------------------------- namen per klant en Datto RMM
def _klant(s: dict) -> tuple[str, list[dict]]:
    """Sleutel van de klant (Datto-site) en de computers van die klant die op dit netwerk kunnen zitten."""
    from .h_rmm import _apparaten, _vorm
    alle = [_vorm(d) for d in _apparaten()]
    ik = next((d for d in alle if d['uid'] == s.get('uid')), None)
    if not ik or not ik.get('siteUid'):
        return '', []
    return str(ik['siteUid']), [d for d in alle if d['siteUid'] == ik['siteUid'] and (d['uid'] == ik['uid'] or not ik['extIp'] or d['extIp'] == ik['extIp'])]


def _mac(t) -> str:
    m = re.sub(r'[^0-9A-F]', '', str(t or '').upper())
    return ':'.join(m[i:i + 2] for i in range(0, 12, 2)) if len(m) == 12 else ''


def _namen(site: str) -> dict:
    from .h_afwijkingen import lees
    d = (lees(NAMEN) or {}).get(site) if site else None
    return d if isinstance(d, dict) else {}


@api('con.netscan')
def con_netscan(c: Ctx, b: dict) -> dict:
    """{id, bereik}: apparaten in het netwerk van de klant, gezien vanaf deze computer."""
    bereik = str(b.get('bereik') or '').strip()[:400]
    l = adressen(bereik)
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'netscan', 'l': l, 'p': list(DIENST), 'cs': code()}, 240)
    site, rmm, eigen = '', [], {}
    try:
        site, rmm = _klant(s)
        eigen = _namen(site)
    except ApiFout as e:   # zonder Datto RMM of SharePoint werkt de scan gewoon
        log.info('Netwerkscan zonder namen uit de app: %s', str(e)[:120])
    opip: dict = {}
    for d in rmm:
        if d['ip'] and (d['online'] or d['uid'] == s.get('uid')):
            opip.setdefault(d['ip'], d)
    opnaam = {str(d['name']).split('.')[0].upper(): d for d in rmm if d['name']}
    gws, uit, gevonden = set(r.get('gw') or []), [], set()
    for x in r.get('l') or []:
        ip, mac = str(x['ip']), _mac(x.get('mac'))
        i = {str(k): str(w) for k, w in (x.get('i') or {}).items()}
        po = sorted({int(p) for p in (x.get('p') or [])})
        win = _hostnaam(i.get('win') or i.get('netbios') or (x.get('naam') if x.get('zelf') else '') or x.get('dns') or '').split('.')[0].upper()
        dev = opnaam.get(win) if win else None
        if not dev and not win:   # zonder Windows-naam telt alleen het adres; dat kan verouderd zijn, dus nooit tegen een andere naam in
            dev = opip.get(ip)
            if dev and not (po and set(po) & {445, 3389} or not po):
                dev = None
        zelf = eigen.get(mac) or {}
        tekst = ' '.join([str(x.get('dns') or ''), *(w for k, w in i.items() if k not in ('windom', 'winver', 'dsoort'))])
        m = merk(mac, tekst)
        n, bron = naam(x, i, dev['name'] if dev else '', str(zelf.get('n') or ''))
        mo = model(i)
        gevonden.add(mac)
        uit.append({'ip': ip, 'ms': x.get('ms', -1), 'ping': bool(x.get('ping')), 'mac': mac, 'vendor': m, 'wissel': wisselend(mac), 'name': n, 'naamBron': bron, 'eigen': str(zelf.get('n') or ''), 'self': bool(x.get('zelf')),
                    'model': '' if mo == n else mo, 'soort': soort(x, i, po, m, tekst + ' ' + mo, ip in gws, dev), 'gw': ip in gws, 'rmm': {'uid': dev['uid'], 'name': dev['name'], 'online': dev['online']} if dev else None,
                    'domein': _net(i.get('windom')) if (i.get('windom') or '').upper() != win else '', 'titel': _net(i.get('titel')), 'ports': [{'p': p, 'n': DIENST.get(p, (str(p), ''))[0], 'k': DIENST.get(p, ('', ''))[1]} for p in po]})
    uit.sort(key=lambda x: int(ipaddress.IPv4Address(x['ip'])))
    binnen = set(l)
    weg = [{'ip': str(w.get('ip') or ''), 'mac': m, 'name': str(w['n']), 'vendor': fabrikant(m), 'at': w.get('at')} for m, w in eigen.items() if m not in gevonden and w.get('ip') in binnen]
    v['netips'] = (v.get('netips') or {}) | {x['ip']: (x['name'] or x['vendor'] or x['ip']) for x in uit}
    if r.get('let'):
        log.warning('Netwerkscan: uitgebreid kijken lukte niet: %s', str(r['let'])[:200])
    V._verslag(v, f"netwerkscan {bereik}: {len(uit)} apparaten gevonden")
    return {'l': uit, 'n': len(l), 'weg': weg, 'kanNoemen': bool(site), 'beperkt': bool(r.get('let'))}


@api('con.netnaam')
def con_netnaam(c: Ctx, b: dict) -> dict:
    """{id, mac, ip, name}: eigen naam voor een apparaat, per klant voor iedereen bewaard; leeg = weer de gevonden naam."""
    from .h_afwijkingen import muteer
    s, v = V._v(c, b)
    mac, n, ip = _mac(b.get('mac')), _net(b.get('name'))[:60], str(b.get('ip') or '')
    if not mac:
        raise ApiFout('Dit apparaat heeft geen bekend MAC-adres; daardoor is een eigen naam niet te bewaren.')
    if wisselend(mac):
        raise ApiFout('Dit apparaat wisselt steeds van MAC-adres (privacy van de telefoon). Een eigen naam zou na een paar dagen niet meer kloppen.')
    site, _ = _klant(s)
    if not site:
        raise ApiFout('Deze computer is niet gevonden in Datto RMM; daardoor weet de app niet bij welke klant de naam hoort.')

    def fn(d: dict) -> None:
        k = d.setdefault(site, {})
        if n:
            k[mac] = {'n': n, 'ip': ip if re.fullmatch(r'[\d.]{7,15}', ip) else '', 'at': int(time.time())}
        else:
            k.pop(mac, None)
            if not k:
                d.pop(site, None)
    muteer(NAMEN, fn)
    V._verslag(v, f"apparaat {ip} kreeg de naam '{n}'" if n else f'eigen naam van apparaat {ip} weggehaald')
    return {'name': n}


def _bekend(v: dict, b: dict) -> str:
    ip = str(b.get('ip') or '')
    if ip not in (v.get('netips') or {}):
        raise ApiFout('Dit apparaat staat niet in de laatste scan. Scan het netwerk opnieuw.')
    return ip


@api('con.netping')
def con_netping(c: Ctx, b: dict) -> dict:
    """{id, ip}: vier keer ping vanaf de computer van de klant."""
    _, v = V._v(c, b)
    l = [int(x) for x in V._doe(v, {'a': 'netping', 'ip': _bekend(v, b)}, 30).get('l') or []]
    goed = [x for x in l if x >= 0]
    return {'n': len(l), 'ok': len(goed), 'ms': round(sum(goed) / len(goed)) if goed else None}


@api('con.netwek')
def con_netwek(c: Ctx, b: dict) -> dict:
    """{id, mac, name?}: inschakelen via het netwerk (Wake-on-LAN). Het apparaat moet dat zelf toestaan; er komt geen antwoord terug."""
    _, v = V._v(c, b)
    mac = _mac(b.get('mac'))
    if not mac or wisselend(mac):
        raise ApiFout('Dit apparaat kan niet via het netwerk worden ingeschakeld.')
    if not V._doe(v, {'a': 'netwek', 'mac': mac}, 30).get('n'):
        raise ApiFout('Het signaal kon niet verstuurd worden.')
    V._verslag(v, f"signaal om in te schakelen gestuurd naar {_net(b.get('name')) or mac}")
    return {}
