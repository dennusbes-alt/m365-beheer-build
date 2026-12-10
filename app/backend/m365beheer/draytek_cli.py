"""Opdrachten op een DrayTek-router via SSH, en de antwoorden omzetten naar gegevens.

De opdrachten komen uit de handleidingen van DrayTek (Vigor2926 en Vigor2962, hoofdstuk Telnet Commands). Nooit Telnet of HTTP: dan gaat
het wachtwoord leesbaar over internet. De SSH-sleutel van de router wordt bij het toevoegen vastgelegd; verandert die, dan stuurt de app
het wachtwoord niet. DrayOS 5 (versie 5.x) en de Linux-modellen (2960, 3900) kennen andere opdrachten: daar leest de app alleen wat lukt.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import logging
import re
import socket
import time

from .clients import ApiFout

log = logging.getLogger('m365beheer')
PROMPT = re.compile(r'(?:^|\n)[^\n]{0,40}[>#]\s*$')
MEER = re.compile(r'-+\s*MORE\s*-+[^\n]*$', re.I)
IP = r'(\d{1,3}(?:\.\d{1,3}){3})'
MAC = r'([0-9A-Fa-f]{2}(?:[-:][0-9A-Fa-f]{2}){5})'
VERBIND = 12


class SleutelAnders(ApiFout):
    """De router heeft een andere SSH-sleutel of een ander certificaat dan vastgelegd."""


def bereikbaar(host: str, poort: int, wacht: float = 4) -> bool:
    try:
        with socket.create_connection((host, int(poort)), timeout=wacht):
            return True
    except OSError:
        return False


def niet_bereikbaar(host: str, poort) -> ApiFout:
    return ApiFout(f'Geen verbinding met {host} op poort {poort}. De router laat alleen het internetadres van Justdata toe: ben je op kantoor of via de VPN verbonden? '
                   'Zo ja, controleer of SSH aan staat bij System Maintenance > Management en of de poort klopt.')


def opdrachten(host: str, poort: int, user: str, ww: str, regels: list[str], pin: str = '', wacht: float = 25) -> tuple[list[str], str]:
    """Voert de regels na elkaar uit in een sessie. Geeft (uitvoer per regel, vingerafdruk van de SSH-sleutel)."""
    import paramiko
    if any(re.search(r'[\r\n\x00]', r) for r in regels):
        raise ApiFout('Ongeldige tekens in de opdracht.')
    try:
        sok = socket.create_connection((host, int(poort)), timeout=VERBIND)
    except OSError as e:
        raise niet_bereikbaar(host, poort) from e
    tr = None
    try:
        tr = paramiko.Transport(sok)
        tr.banner_timeout = tr.auth_timeout = VERBIND + 8
        tr.start_client(timeout=VERBIND + 8)
        vinger = 'SHA256:' + base64.b64encode(hashlib.sha256(tr.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        if pin and pin != vinger:   # voor het inloggen: het wachtwoord gaat er dan niet heen
            raise SleutelAnders('De SSH-sleutel van deze router is anders dan bij het toevoegen. Dat hoort bij een vervangen of teruggezette router. Controleer dat eerst en kies dan Opnieuw vertrouwen.')
        try:
            tr.auth_password(user, ww)
        except paramiko.BadAuthenticationType:
            tr.auth_interactive(user, lambda t, i, velden: [ww for _ in velden])
        k = tr.open_session(timeout=VERBIND)
        k.get_pty(width=200, height=1000)
        k.invoke_shell()
        k.settimeout(1)
        begin = _lees(k, wacht)
        for _ in range(3):   # sommige modellen vragen het in de sessie nog een keer
            if re.search(r'(account|user\s*name|login)\s*:\s*$', begin, re.I):
                k.send(user + '\r')
            elif re.search(r'password\s*:\s*$', begin, re.I):
                k.send(ww + '\r')
            else:
                break
            begin = _lees(k, wacht)
        uit = []
        for r in regels:
            k.send(r + '\r')
            uit.append(_schoon(_lees(k, wacht), r))
        return uit, vinger
    except paramiko.AuthenticationException as e:
        raise ApiFout('De router weigert de gebruikersnaam of het wachtwoord.') from e
    except (paramiko.SSHException, EOFError, OSError) as e:
        raise ApiFout(f'De SSH-verbinding met de router viel weg: {str(e)[:120] or type(e).__name__}') from e
    finally:
        (tr or sok).close()


def _lees(k, wacht: float) -> str:
    buf, eind, stil = '', time.time() + wacht, 0
    while time.time() < eind:
        try:
            d = k.recv(65535)
        except (socket.timeout, TimeoutError):
            stil += 1
            if stil >= 4 and buf.strip():
                break
            continue
        if not d:
            break
        stil = 0
        buf += re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', d.decode('utf-8', 'replace')).replace('\r', '')
        if MEER.search(buf):
            buf = MEER.sub('', buf)
            k.send(' ')
        elif PROMPT.search(buf) or re.search(r'(password|account|login|user\s*name)\s*:\s*$', buf, re.I):
            break
    return buf


def _schoon(t: str, regel: str) -> str:
    l = [x.replace('\x08', '').rstrip() for x in t.split('\n')]
    if l and regel in l[0]:
        l = l[1:]
    if l and re.fullmatch(r'\s*\S{0,40}[>#]\s*', l[-1]):
        l = l[:-1]
    return '\n'.join(l).strip('\n')


def onbekend(t: str) -> bool:
    return bool(re.search(r'unknown command|invalid command|command not found|%\s*unknown|syntax error|% error', t or '', re.I))


# ---------------------------------------------------------------- antwoorden lezen
def versie_lees(t: str) -> dict:
    g = lambda p: (re.search(p, t, re.I) or [None, ''])[1].strip()  # noqa: E731
    return {'model': g(r'Router Model\s*:\s*(.+?)\s+Version\s*:') or g(r'(?:Router )?Model(?: Name)?\s*:\s*(\S+(?: \S+)?)'), 'version': g(r'\bVersion\s*:\s*([\d.]+[\w.]*)'),
            'name': g(r'Router Name\s*:\s*(\S[^\n]*)'), 'lan': g(rf'Router IP\s*:\s*{IP}'), 'mask': g(rf'Netmask\s*:\s*{IP}'), 'build': g(r'Build Date/Time\s*:\s*([^\n]+)')}


def status_lees(t: str) -> dict:
    up = re.search(r'System Uptime\s*:\s*(\d+):(\d+):(\d+)', t, re.I)
    wans = []
    delen = re.split(r'(?=WAN\s*\d+\s*Status\s*:)', t)
    for d in delen[1:]:
        k = re.match(r'WAN\s*(\d+)\s*Status\s*:\s*(\w+)', d)
        g = lambda p: (re.search(p, d) or [None, ''])[1].strip()  # noqa: B023, E731
        aan = g(r'Enable\s*:\s*(\w+)').lower() != 'no'
        wans.append({'n': int(k[1]), 'up': k[2].lower().startswith('connect'), 'enabled': aan, 'line': g(r'Line\s*:\s*([\w/+-]+)'), 'mode': g(r'Mode\s*:\s*(.+?)\s{0,}Up Time'),
                     'uptime': g(r'Up Time\s*:\s*([\d:]+)'), 'ip': g(rf'(?<!GW )IP\s*:\s*{IP}'), 'gw': g(rf'GW IP\s*:\s*{IP}')})
    return {'uptime': int(up[1]) * 3600 + int(up[2]) * 60 + int(up[3]) if up else None, 'wans': wans}


def mac(m: str) -> str:
    return re.sub('[^0-9A-Fa-f]', '', m or '').upper()


def mac_toon(m: str) -> str:
    h = mac(m)
    return ':'.join(h[i:i + 2] for i in range(0, 12, 2))


def apparaten_lees(dhcp: str, arp: str) -> list[dict]:
    """DHCP-leases en ARP-tabel samen: wie zit er nu op het netwerk."""
    uit: dict = {}
    for t, bron in ((dhcp, 'dhcp'), (arp, 'arp')):
        for r in (t or '').split('\n'):
            m = re.search(rf'{IP}\s+{MAC}(.*)', r)
            if not m or mac(m[2]) in ('000000000000', 'FFFFFFFFFFFF'):
                continue
            x = uit.setdefault(m[1], {'ip': m[1], 'mac': mac_toon(m[2]), 'host': '', 'lease': '', 'dhcp': False, 'seen': False})
            rest = m[3].split()
            if bron == 'dhcp':
                x['dhcp'] = True
                x['lease'] = next((w for w in rest if re.fullmatch(r'\d+:\d+:\d+', w)), '')
                x['host'] = next((w for w in reversed(rest) if not re.fullmatch(r'[\d:]+|---*|LAN\d*', w)), '')
            else:
                x['seen'] = True
                x['host'] = x['host'] or next((w for w in rest if re.search('[A-Za-z]', w) and not re.fullmatch(r'(LAN|VLAN|WAN|P)\d*', w, re.I)), '')
    return sorted(uit.values(), key=lambda x: ipaddress.ip_address(x['ip']))


def bind_lees(t: str) -> dict:
    b = [{'ip': m[1], 'mac': mac_toon(m[2]), 'comment': (m[3] or '').strip()} for m in re.finditer(rf'IP\s*:\s*{IP}\s+bind MAC\s*:\s*{MAC}(?:\s+Comment\s*:\s*([^\n]*))?', t, re.I)]
    strikt = bool(re.search(r'strict[^\n]{0,40}\bON\b', t, re.I))
    return {'on': strikt or bool(re.search(r'turned\s+ON', t, re.I)), 'strict': strikt, 'items': b}


def lans_lees(t: str) -> list[dict]:
    return [{'name': m[2], 'on': m[1].upper() == 'V', 'ip': m[3], 'mask': m[4], 'dhcp': m[5].upper() == 'V', 'start': m[6]}
            for m in re.finditer(rf'\[([VX])\]\s*(LAN\d+)\s+{IP}\s+{IP}\s+\[([VX])\]\s+{IP}', t, re.I)]


def toegang_lees(t: str) -> list[dict]:
    return [{'ip': m[1], 'mask': m[2]} for m in re.finditer(rf'^\s*\d+\s+{IP}\s+{IP}', t or '', re.M) if m[1] != '0.0.0.0']


def poorten_lees(t: str) -> list[dict]:
    """srv nat portmap table. De tabel breekt regels af; daarom op het vaste stuk 'protocol poort ip poort' zoeken."""
    uit = []
    for m in re.finditer(rf'(?:^|\n)\s*(\d+)\s+(\S+)?\s+(\d+)\s+(\d+(?:[-~]\d+)?)\s+{IP}\s+(\d+)', t or ''):
        if m[5] != '0.0.0.0':
            uit.append({'n': int(m[1]), 'name': m[2] or '', 'proto': {'6': 'TCP', '17': 'UDP', '0': 'alle'}.get(m[3], m[3]), 'port': m[4], 'ip': m[5], 'to': m[6]})
    return uit


def sessies_lees(t: str) -> dict:
    g = lambda p: int(m[1]) if (m := re.search(p, t or '', re.I)) else None  # noqa: E731
    return {'max': g(r'Maximum Session Number\s*:\s*(\d+)'), 'now': g(r'Current Session Usage\s*:\s*(\d+)')}


LEES = {'versie': 'sys version', 'status': 'show status', 'lan': 'show lan', 'dhcp': 'srv dhcp status', 'arp': 'ip arp status', 'bind': 'ip bindmac show',
        'toegang': 'mngt accesslist list', 'poorten': 'srv nat portmap table', 'sessies': 'show session'}


def stand(uitvoer: dict) -> dict:
    v = versie_lees(uitvoer.get('versie') or '')
    ok = lambda k: bool(uitvoer.get(k)) and not onbekend(uitvoer[k])  # noqa: E731
    mis = [k for k in LEES if not ok(k)]

    def deel(naam, fn, anders):
        """Elk model schrijft het net anders op: een onderdeel dat niet te lezen is, mag de rest niet tegenhouden."""
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            log.warning('DrayTek %s %s: onderdeel %s niet te lezen: %s: %s', v['model'], v['version'], naam, type(e).__name__, str(e)[:120])
            if naam not in mis:
                mis.append(naam)
            return anders
    u = lambda k: uitvoer.get(k) or ''  # noqa: E731
    return {**v, **deel('status', lambda: status_lees(u('status')), {'uptime': None, 'wans': []}), 'lans': deel('lan', lambda: lans_lees(u('lan')), []),
            'clients': deel('dhcp', lambda: apparaten_lees(u('dhcp'), u('arp')), []),
            'bind': deel('bind', lambda: bind_lees(u('bind')), None) if ok('bind') else None,
            'access': deel('toegang', lambda: toegang_lees(u('toegang')), None) if ok('toegang') and re.search(r'access list', u('toegang'), re.I) else None,
            'ports': deel('poorten', lambda: poorten_lees(u('poorten')), None) if ok('poorten') else None, 'sessions': deel('sessies', lambda: sessies_lees(u('sessies')), {'max': None, 'now': None}),
            'missing': mis}


def herstart_opdracht(vers: str) -> str:
    return 'exec reboot_system 0' if str(vers or '').startswith('5.') else 'sys reboot'
