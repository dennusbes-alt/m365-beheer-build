"""Nagebootste Netgear Orbi voor de testmodus (mock.py) en voor de test van het echte script (een kleine webserver eromheen).
Antwoorden en pagina's hebben de opbouw van de openbare Orbi-firmware. Alle namen zijn verzonnen."""
from __future__ import annotations

import base64
import re

KOP = '<?xml version="1.0"?><soap-env:Envelope xmlns:soap-env="http://schemas.xmlsoap.org/soap/envelope/"><soap-env:Body>'
VOET = '</soap-env:Body></soap-env:Envelope>'


class Orbi:
    def __init__(self, wachtwoord: str = 'proef-Orbi&<1>'):
        self.ww = wachtwoord
        self.meter = True
        self.vandaag = (14210.55, 1890.20)      # MB: binnen, buiten
        self.gisteren = (11020.10, 1204.00)
        self.herstarts = 0
        self.ts = 1000
        self.vreemd = False                      # ander model: formulier niet herkend
        self.weigert = False                     # neemt een vast adres niet over
        self.pagina_ok = True
        self.post: list[str] = []
        self.vast = [['192.168.1.20', '02:00:00:00:00:20', 'Printer balie']]
        self.satellieten = [
            {'ip': '192.168.1.250', 'mac': '02:00:00:00:01:01', 'name': 'Orbi behandelkamer', 'sta': 'Good', 'sig': 78},
            {'ip': '192.168.1.251', 'mac': '02:00:00:00:01:02', 'name': 'Orbi wachtkamer', 'sta': 'Poor', 'sig': 31}]
        self.apparaten = [
            ('192.168.1.20', '02:00:00:00:00:20', 'Printer balie', 'wired', 'Orbi Router', 100, 1000),
            ('192.168.1.31', '02:00:00:00:00:31', 'BALIE-PC01', 'wired', 'Orbi Router', 100, 1000),
            ('192.168.1.32', '02:00:00:00:00:32', 'KAMER-PC02', '5GHz', 'Orbi behandelkamer', 71, 866),
            ('192.168.1.33', '02:00:00:00:00:33', 'KAMER-PC03', '5GHz', 'Orbi behandelkamer', 64, 650),
            ('192.168.1.40', '02:00:00:00:00:40', 'TV wachtkamer', '2.4GHz', 'Orbi wachtkamer', 38, 72),
            ('192.168.1.41', '02:00:00:00:00:41', '&lt;unknown&gt;', '2.4GHz', 'Orbi wachtkamer', 45, 72),
            ('192.168.1.52', '02:00:00:00:00:52', "Telefoon d'achterkamer", '5GHz', 'Orbi Router', 59, 433)]

    # ------------------------------------------------------------ SOAP
    def _ok(self, methode: str, inhoud: str = '', code: str = '000') -> tuple[int, str]:
        return 200, f'{KOP}<m:{methode}Response xmlns:m="urn:NETGEAR-ROUTER:service:x:1">{inhoud}</m:{methode}Response><ResponseCode>{code}</ResponseCode>{VOET}'

    def soap(self, methode: str, body: str, ingelogd: bool) -> tuple[int, str, bool]:
        """(status, tekst, sessie): sessie True = de Orbi geeft een cookie mee."""
        if methode == 'SOAPLogin':
            m = re.search(r'<Password>(.*?)</Password>', body, re.S)
            import html
            goed = bool(m) and html.unescape(m[1]) == self.ww
            return *self._ok(methode, code='000' if goed else '401'), goed
        if methode == 'Authenticate':
            return *self._ok(methode, code='401'), False
        if not ingelogd:
            return *self._ok(methode, code='401'), False
        t = lambda p: f'{p[0]:,.2f}', lambda p: f'{p[1]:,.2f}'  # noqa: E731
        if methode == 'GetInfo' and 'DeviceInfo' in body:
            uit = '<ModelName>NBR750</ModelName><DeviceName>Orbi Router</DeviceName><SerialNumber>TEST0001</SerialNumber><Firmwareversion>V4.6.14.3</Firmwareversion>'
        elif methode == 'GetInfo':
            uit = '<NewExternalIPAddress>203.0.113.20</NewExternalIPAddress>'
        elif methode == 'GetSystemInfo':
            uit = '<NewCPUUtilization>12%</NewCPUUtilization><NewMemoryUtilization>48%</NewMemoryUtilization>'
        elif methode == 'GetSysUpTime':
            uit = '<SysUpTime>3 days 04:12:09</SysUpTime>' if not self.herstarts else '<SysUpTime>0 days 00:03:40</SysUpTime>'
        elif methode == 'GetAttachDevice2':
            rij = ''.join(f'<Device><IP>{a[0]}</IP><Name>{a[2]}</Name><NameUserSet>false</NameUserSet><MAC>{a[1]}</MAC><ConnectionType>{a[3]}</ConnectionType><Linkspeed>{a[6]}</Linkspeed>'
                          f'<SignalStrength>{a[5]}</SignalStrength><AllowOrBlock>Allow</AllowOrBlock><SSID>Praktijk</SSID></Device>' for a in self.apparaten)
            uit = f'<NewAttachDevice>{rij}</NewAttachDevice>'
        elif methode == 'GetAllSatellites':
            uit = '<CurrentSatellites>' + ''.join(
                f"<satellite><IP>{s['ip']}</IP><MAC>{s['mac']}</MAC><DeviceName>{s['name']}</DeviceName><ModelName>RBS750</ModelName><SerialNumber>TEST{i}</SerialNumber><SignalStrength>{s['sig']}</SignalStrength>"
                f"<FWVersion>V4.6.14.3</FWVersion><Hop>1</Hop><BHConnType>5GHz</BHConnType><BHConnStatus>2</BHConnStatus></satellite>" for i, s in enumerate(self.satellieten)) + '</CurrentSatellites>'
        elif methode == 'GetTrafficMeterEnabled':
            uit = f'<NewTrafficMeterEnable>{int(self.meter)}</NewTrafficMeterEnable>'
        elif methode == 'EnableTrafficMeter':
            self.meter = True
            uit = ''
        elif methode == 'GetTrafficMeterStatistics':
            if not self.meter:
                return *self._ok(methode, code='501'), False
            uit = (f'<NewTodayConnectionTime>08:12</NewTodayConnectionTime><NewTodayUpload>{t[1](self.vandaag)}</NewTodayUpload><NewTodayDownload>{t[0](self.vandaag)}</NewTodayDownload>'
                   f'<NewYesterdayUpload>{t[1](self.gisteren)}</NewYesterdayUpload><NewYesterdayDownload>{t[0](self.gisteren)}</NewYesterdayDownload>'
                   '<NewWeekUpload>6,100.00/871.00</NewWeekUpload><NewWeekDownload>61,200.00/8,742.00</NewWeekDownload><NewMonthUpload>14,100.00/1,410.00</NewMonthUpload><NewMonthDownload>140,300.50/14,030.00</NewMonthDownload>')
        elif methode == 'Reboot':
            self.herstarts += 1
            uit = ''
        else:
            uit = ''
        return *self._ok(methode, uit), False

    # ------------------------------------------------------------ beheerpagina's
    def mag(self, auth: str) -> bool:
        try:
            return base64.b64decode((auth or '').split(' ', 1)[1]).decode('utf-8') == f'admin:{self.ww}'
        except (IndexError, ValueError):
            return False

    def pagina(self, pad: str) -> tuple[int, str]:
        p = pad.split('?')[0]
        if p == '/DEV_device_info.htm' and self.pagina_ok:
            regels = [f'{{"ip":"{a[0]}","mac":"{a[1]}","contype":"{a[3]}","attachtype":"0","devtype_name":"","model":"","name":"{a[2]}","conn_orbi_name":"{a[4]}","conn_orbi_mac":"","backhaul_sta":""}}' for a in self.apparaten]
            regels += [f'{{"ip":"{s["ip"]}","mac":"{s["mac"]}","contype":"5GHz","attachtype":"2","devtype_name":"","model":"RBS750","name":"{s["name"]}","conn_orbi_name":"Orbi Router","conn_orbi_mac":"","backhaul_sta":"{s["sta"]}","module_name":"RBS750"}}'
                       for s in self.satellieten]
            return 200, '\ndevice=[ ' + ',\n'.join(regels) + ' ]\n'
        if p == '/LAN_lan.htm':
            rij = ''.join(f'var resevArray{i}="{v[0]} {v[1]} {v[2]}";\n' for i, v in enumerate(self.vast, 1))
            return 200, (f'<html><body><form method="post" action="/apply.cgi?/LAN_lan.htm timestamp={self.ts}"><input type="hidden" name="submit_flag" value="lan">\n<script>var old_lanip="192.168.1.1";\n'
                         f"var dhcp_start='192.168.1.2';\nvar dhcp_end='192.168.1.254';\nvar lanmask=\"255.255.255.0\";\nvar array_num={len(self.vast)};\n{rij}</script>\n"
                         '<input type="hidden" name="select_del"><input type="hidden" name="lan_ipaddr"></form></body></html>')
        if p == '/reservation_add.htm':
            if self.vreemd:
                return 200, '<html><body><div id="app"></div></body></html>'
            return 200, (f'<html><body><form method="post" action="/apply.cgi?/LAN_lan.htm timestamp={self.ts}"><input type="hidden" name="submit_flag" value="reservation_add">\n<input type="hidden" name="reservation_ipaddr">'
                         '<input type="hidden" name="duplicated_reservation"><input type="hidden" name="duplicated_num" value=0><script>document.write(\'<input type="text" name="rsv_ip1" id="a">\');</script>'
                         '<input type="text" name="rsv_ip4"><input type="text" value="" name="rsv_mac"><input type="text" name="dv_name"></form></body></html>')
        return 404, 'Not Found'

    def apply(self, pad: str, velden: dict) -> tuple[int, str]:
        self.post.append(velden.get('submit_flag', ''))
        if f'timestamp={self.ts}' not in pad.replace('%20', ' '):
            return 403, 'verouderd formulier'
        self.ts += 1
        if velden.get('submit_flag') == 'reservation_add' and not self.weigert:
            self.vast.append([velden['reservation_ipaddr'], velden['rsv_mac'], velden['dv_name']])
        elif velden.get('submit_flag') == 'reservation_del':
            del self.vast[int(velden['select_del']) - 1]
        elif velden.get('submit_flag') not in ('reservation_add', 'reservation_del'):
            raise AssertionError('andere instelling van de Orbi aangeraakt')
        return 200, '<html>ok</html>'

    # ------------------------------------------------------------ zelfde werk als het script (testmodus zonder PowerShell)
    def voer_uit(self, reqs: list[dict]) -> list[dict]:
        uit = []
        for r in reqs:
            x = {'s': 0, 'b': '', 'e': ''}
            if r['soort'] == 'soap':
                x['s'], x['b'], _ = self.soap(r['m'], r['d'], True)
            elif r['soort'] == 'web':
                x['s'], x['b'] = self.pagina(r['p'])
            elif r['soort'] == 'slaap':
                x['s'] = 200
            else:
                s, t = self.pagina(r['p'])
                velden = dict(r['v'])
                if not all(f'name="{n}"' in t for n in r['eis']):
                    x['e'] = 'Dit model heeft een andere beheerpagina. Er is niets gewijzigd.'
                else:
                    if r.get('zoek'):
                        velden[r['zoekveld']] = str(next(i for i, v in enumerate(self.vast, 1) if v[1].upper() == r['zoek'].upper()))
                    x['s'], x['b'] = self.apply(re.search(r'action="([^"]+)"', t)[1], velden)
            uit.append(x)
            if r.get('stop') and (x['e'] or x['s'] != 200):
                break
        return uit
