"""Servernetwerken (pfSense) per klant, onder Bewaking > Netwerk (los van UniFi).

Route (keuze Justdata, veiligst): de app praat NOOIT rechtstreeks met een pfSense. Een Datto-job met het component
'Justdata pfSense' (script server/datto/Justdata-pfsense.ps1) draait op een server van de klant in hetzelfde netwerk en praat
daar met de REST API van de pfSense (pakket pfSense-pkg-RESTAPI v2, header X-API-Key). De beheerkant van de pfSense hoeft dus
niet open op internet.
- Eenmalig per firewall 'init': de server maakt een eigen RSA-sleutelpaar (geheim deel DPAPI LocalMachine op de server) en geeft het
  openbare deel; de app bewaart dat bij de firewall (GEDEELD 'pfsense').
- Elke opdracht is een envelop voor die server (RSA-OAEP-SHA1 + AES-256-CBC + HMAC-SHA256, verloopt na 2 uur, nonce = eenmalig)
  met daarin het pfSense-adres, de REST-verzoeken en een openbare sleutel die de app per job maakt; het antwoord komt gzip +
  versleuteld voor die sleutel terug in de Datto-uitvoer (JDPF-RES: ... JDPF-END). Datto ziet dus geen API-sleutel, wachtwoord of
  configuratie. De API-sleutel van de pfSense gaat een keer mee (koppelen) en staat daarna alleen op de server (DPAPI).
- Het certificaat van de pfSense wordt bij het koppelen vastgepind (vingerafdruk op de server en in de app).
Gegevens: laatste stand per firewall in het geheugen en versleuteld (Fernet, sleutel in GEDEELD 'pfsense') in SharePoint
'Justdata beheer/pfSense/<id>/stand.bin'; configuratieback-ups (config.xml via /api/v2/diagnostics/command_prompt) versleuteld in
dezelfde map, dagelijks automatisch (alleen bij wijziging een nieuwe versie). NIET getest met een echte pfSense of Datto-job:
veldnamen van de REST API v2 worden bij de eerste stand gelogd ('pfSense-<soort>: velden').
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, padding as sympad
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from . import vpninstaller
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
_JOBS: dict[str, dict] = {}
_STAND: dict[str, tuple[float, dict]] = {}
_BEZIG: dict[str, str] = {}          # firewall-id -> job-id van de lopende verversing
_GELOGD: set = set()
_CACHE: dict = {}
STAND_VERS = 15 * 60                  # ouder: op de achtergrond verversen
JOB_MAX = 15 * 60
BACKUP_ELKE = 24 * 3600
MAP = 'Justdata beheer/pfSense'
UITVOER = None                        # testmodus: vervangt de Datto-job (mock.py)

# Leesverzoeken (REST API v2). Ontbreekt een pad op een firewall (404), dan wordt het onthouden en overgeslagen.
LEES = {
    'system': '/api/v2/status/system', 'version': '/api/v2/system/version', 'ifstatus': '/api/v2/status/interfaces',
    'interfaces': '/api/v2/interfaces', 'gateways': '/api/v2/status/gateways', 'vlans': '/api/v2/interface/vlans',
    'leases': '/api/v2/status/dhcp_server/leases', 'dhcp': '/api/v2/services/dhcp_servers', 'rules': '/api/v2/firewall/rules',
    'nat': '/api/v2/firewall/nat/port_forwards', 'aliases': '/api/v2/firewall/aliases', 'ovpn': '/api/v2/status/openvpn/servers',
    'ovpnc': '/api/v2/status/openvpn/clients', 'ipsec': '/api/v2/status/ipsec/sas', 'wg': '/api/v2/vpn/wireguard/tunnels',
    'users': '/api/v2/users', 'services': '/api/v2/status/services', 'certs': '/api/v2/system/certificates',
    'cas': '/api/v2/system/certificate_authorities', 'ovpncfg': '/api/v2/vpn/openvpn/servers',
}
NA = {   # na een wijziging alleen deze lijsten opnieuw lezen
    'dhcp.vast': ('dhcp', 'leases'), 'dhcp.weg': ('dhcp', 'leases'), 'regel': ('rules',), 'nat': ('nat',),
    'gebruiker': ('users',), 'gebruiker.nieuw': ('users',), 'wachtwoord': ('users',), 'dienst': ('services',), 'herstart': (),
    'nat.nieuw': ('nat', 'rules'), 'nat.wijzig': ('nat', 'rules'), 'nat.weg': ('nat', 'rules'),
    'regel.nieuw': ('rules',), 'regel.wijzig': ('rules',), 'regel.weg': ('rules',),
    'vpn.nieuw': ('users', 'certs'), 'cert.vernieuw': ('users', 'certs'), 'cert.nieuw': ('users', 'certs'),
    'vpn.weg': ('users', 'certs'), 'cert.weg': ('certs', 'users'),
}
MARGES = (7200, 36 * 3600, 400 * 86400)   # geldigheid van een verzoek; ruimer alleen als de klok van de server voorloopt
CERT_DAGEN = 3650     # standaard looptijd van een gebruikerscertificaat (zoals pfSense)
BIJNA = 30            # 'verloopt binnenkort'


# ---------------------------------------------------------------- gedeelde instellingen
def _instellingen(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('pfsense', 0 if vers else 120)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        return {}
    return _stand_recht(d)


def _stand_recht(d: dict) -> dict:
    for fw in d.get('firewalls') or []:
        # Al gekoppeld op deze server: de API-sleutel staat daar nog, ook als een latere voorbereiding de stand terugzette.
        if fw.get('state') == 'sleutel' and fw.get('linkedAt') and fw.get('pub'):
            fw['state'] = 'gekoppeld'
    return d


def _wijzig(fn) -> dict:
    """Vers lezen, aanpassen, opslaan; schreef een collega tegelijk, dan opnieuw (fn kan dus vaker dan een keer draaien)."""
    def doe(d):
        _stand_recht(d).setdefault('firewalls', [])
        uit = fn(d)
        return uit if uit is not None else d
    with _lock:
        return wijzig_vers('pfsense', doe, g=GEDEELD)


def _fw(fid: str, vers: bool = False) -> dict:
    fw = next((x for x in _instellingen(vers).get('firewalls') or [] if x.get('id') == fid), None)
    if not fw:
        raise ApiFout('Deze firewall staat niet (meer) in de app.')
    return fw


def _zet_fw(fid: str, **velden) -> dict:
    def fn(d):
        fw = next((x for x in d['firewalls'] if x.get('id') == fid), None)
        if fw is None:
            raise ApiFout('Deze firewall staat niet (meer) in de app.')
        fw.update(velden)
        return fw
    return _wijzig(fn)


def _fernet() -> Fernet:
    d = _instellingen()
    if not d.get('dataKey'):
        d = _wijzig(lambda x: x.setdefault('dataKey', Fernet.generate_key().decode()) and None)
    return Fernet(d['dataKey'].encode())


# ---------------------------------------------------------------- versleuteling (zelfde opbouw als het script)
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _int(b64: str) -> int:
    return int.from_bytes(base64.b64decode(b64), 'big')


def _envelop(pub: dict, plat: bytes) -> str:
    sleutel = rsa.RSAPublicNumbers(_int(pub['e']), _int(pub['n'])).public_key()
    sl = secrets.token_bytes(64)
    iv = secrets.token_bytes(16)
    p = sympad.PKCS7(128).padder()
    data = p.update(plat) + p.finalize()
    e = Cipher(algorithms.AES(sl[:32]), modes.CBC(iv)).encryptor()
    ct = e.update(data) + e.finalize()
    mac = hmac.new(sl[32:], iv + ct, hashlib.sha256).digest()
    gewikkeld = sleutel.encrypt(sl, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None))
    return '|'.join(_b64(x) for x in (gewikkeld, iv, ct, mac))


def _open(priv, tekst: str) -> bytes:
    d = [base64.b64decode(x) for x in tekst.strip().split('|')]
    sl = priv.decrypt(d[0], padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None))
    if not hmac.compare_digest(hmac.new(sl[32:], d[1] + d[2], hashlib.sha256).digest(), d[3]):
        raise ApiFout('Het antwoord van de server is niet echt (waarmerk klopt niet).')
    dec = Cipher(algorithms.AES(sl[:32]), modes.CBC(d[1])).decryptor()
    data = dec.update(d[2]) + dec.finalize()
    u = sympad.PKCS7(128).unpadder()
    return gzip.decompress(u.update(data) + u.finalize())


def _pub_van(priv) -> dict:
    n = priv.public_key().public_numbers()
    return {'n': _b64(n.n.to_bytes(256, 'big')), 'e': _b64(n.e.to_bytes(3, 'big'))}


# ---------------------------------------------------------------- Datto-jobs
_OUD: set = set()     # componenten in Datto die nog het script van voor v2.136 hebben (volgt een doorverwijzing van http naar https niet)


def _script_gezien(fw: dict, reqs: list, res: dict) -> None:
    """Komt een opdracht (geen leesverzoek) als GET bij de pfSense aan, dan heeft dit component het oude script. Lukt hij, dan is het in orde."""
    uit = [r for q, r in zip(reqs, res.get('results') or []) if q.get('m') != 'GET' and r]
    oud = any(r.get('s') == 405 and 'method `GET`' in str(r.get('b')) for r in uit)
    if not oud and not any(200 <= int(r.get('s') or 0) < 300 for r in uit):
        return
    uid = (_CACHE.get('comp') or (0, ''))[1]
    if uid and oud and uid not in _OUD:
        _OUD.add(uid)
        _CACHE.pop('comp', None)
    elif not oud:
        _OUD.discard(uid)
    if bool(fw.get('scriptOud')) != oud:
        _zet_fw(fw['id'], scriptOud=oud)


def component(vers: bool = False) -> str:
    item = _CACHE.get('comp')
    if item and time.time() - item[0] < 600 and not vers:
        return item[1]
    uid = ''
    try:
        from .h_omgevingen import _componentenlijst
        kan = [x['uid'] for x in _componentenlijst(vers) if re.search(r'justdata\s*pf\s*sense', x['name'], re.I)]
        uid = next((u for u in kan if u not in _OUD), kan[0] if kan else '')   # staan er twee, dan niet die met het oude script
        _CACHE['compN'] = len(kan)
    except Exception as e:  # noqa: BLE001
        log.info('Component Justdata pfSense zoeken: %s', e)
    _CACHE['comp'] = (time.time(), uid)
    return uid


def _doel(fw: dict) -> str:
    sch = 'http' if fw.get('scheme') == 'http' else 'https'
    return f"{sch}://{fw['address']}:{int(fw.get('port') or (80 if sch == 'http' else 443))}"


def _job(fw: dict, soort: str, reqs: list | None = None, key: str = '', wie: str = '', na=None, eerst: str = '') -> str:
    """Start een Datto-job op de server van de klant. soort 'init' of een werksoort. na(job) draait als hij klaar is.
    eerst = id van de voorbereiding waarop gewacht wordt (de sleutel blijft zolang alleen in het geheugen)."""
    jid = secrets.token_hex(8)
    job = {'id': jid, 'fw': fw['id'], 'soort': soort, 'state': 'wacht', 'start': time.time(), 'by': wie, 'error': '', 'result': None}
    if soort != 'init' and not eerst and not fw.get('pub'):
        raise ApiFout('De server van deze firewall is nog niet voorbereid. Kies Opnieuw voorbereiden.')
    if eerst:
        job['fase'] = 'voorbereiden'
    _JOBS[jid] = job

    def verzoek_voor(doel: dict, marge: int) -> tuple:
        if soort == 'init':
            return None, {'Actie': 'init', 'Verzoek': ''}
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        verzoek = {'t': _doel(doel), 'reqs': reqs or [], 'pub': _pub_van(priv), 'nr': secrets.token_hex(12), 'exp': int(time.time()) + marge}
        if key:
            verzoek['k'] = key
        return priv, {'Actie': 'run', 'Verzoek': _envelop(doel['pub'], json.dumps(verzoek).encode())}

    def draai() -> None:
        from .clients import achtergrond
        try:
            with achtergrond():
                doel = fw
                if eerst:
                    while _JOBS[eerst]['state'] == 'wacht':
                        time.sleep(0.5)
                    if _JOBS[eerst]['state'] == 'fout':
                        raise ApiFout(_JOBS[eerst]['error'])
                    doel = _fw(fw['id'], True)
                    if not doel.get('pub'):
                        raise ApiFout('De server is nog niet voorbereid. Kies Opnieuw voorbereiden.')
                    job['fase'] = ''
                # v2.129.0: loopt de klok van de server voor, dan noemt het script elk verzoek verlopen (er is dan nog niets uitgevoerd).
                # Opnieuw met een ruimere geldigheid en die per firewall onthouden; herhaling blijft geblokkeerd door het eenmalige nummer.
                eerder = int(doel.get('klokMarge') or 0)
                for marge in [m for m in MARGES if m >= eerder]:
                    priv, variabelen = verzoek_voor(doel, marge)
                    try:
                        tekst = UITVOER(doel, variabelen) if UITVOER else _datto(doel, soort, variabelen)
                    except ApiFout as e:
                        if 'verzoek is verlopen' not in str(e):
                            raise
                        tekst = 'FOUT: dit verzoek is verlopen.'
                    if 'verzoek is verlopen' not in _fout_uit(tekst):
                        if soort != 'init' and marge != (eerder or MARGES[0]):
                            _zet_fw(fw['id'], klokMarge=marge)
                        break
                    job['fase'] = 'klok'
                    log.info("pfSense '%s': klok van %s loopt meer dan %d uur voor", fw.get('name'), fw.get('deviceName'), marge // 3600)
                else:
                    raise ApiFout(f"De klok van {fw.get('deviceName')} staat helemaal verkeerd (meer dan een jaar vooruit). Zet datum en tijd van die server goed.")
                job['fase'] = ''
            if soort == 'init':
                m = re.search(r'JDPF-PUB:([A-Za-z0-9+/=]+)\|([A-Za-z0-9+/=]+)\|?(\S*)', tekst or '')
                if not m:
                    raise ApiFout(_fout_uit(tekst) or 'De server gaf geen sleutel terug.')
                job['result'] = {'pub': {'n': m.group(1), 'e': m.group(2)}, 'server': m.group(3)}
            else:
                m = re.search(r'JDPF-RES:\s*(.*?)\s*JDPF-END', tekst or '', re.S)
                if not m:
                    raise ApiFout(_fout_uit(tekst) or 'De server gaf geen antwoord terug.')
                res = json.loads(_open(priv, re.sub(r'\s+', '', m.group(1))))
                if not res.get('ok'):
                    raise ApiFout(res.get('err') or 'onbekende fout op de server')
                job['result'] = res
                _script_gezien(_fw(fw['id']), reqs or [], res)
            if na:
                na(job)
            job['state'] = 'klaar'
        except Exception as e:  # noqa: BLE001
            job['state'], job['error'] = 'fout', str(e)[:400]
            log.info('pfSense-job %s (%s) %s: %s', soort, fw.get('name'), jid, str(e)[:300])
            if soort == 'init':
                try:
                    _zet_fw(fw['id'], prepError=str(e)[:400])
                except Exception:  # noqa: BLE001
                    pass
        finally:
            job['end'] = time.time()
            if _BEZIG.get(fw['id']) == jid:
                _BEZIG.pop(fw['id'], None)
    threading.Thread(target=draai, daemon=True, name=f'pf-{jid}').start()
    return jid


def _fout_uit(tekst: str) -> str:
    m = re.search(r'FOUT:\s*(.+)', tekst or '')
    return m.group(1).strip()[:300] if m else ''


def _datto(fw: dict, soort: str, variabelen: dict) -> str:
    from .h_omgevingen import _quickjob, _resultaat, _stdout_volledig
    comp = component()
    if not comp:
        raise ApiFout("Het Datto-component 'Justdata pfSense' staat nog niet in de Datto ComStore (script server/datto/Justdata-pfsense.ps1).")
    j = _quickjob(fw['deviceUid'], f"pfSense {fw.get('name') or ''}: {soort} (Justdata beheer)", comp, variabelen)
    eind = time.time() + JOB_MAX
    while time.time() < eind:
        time.sleep(6)
        r = _resultaat(j['uid'], fw['deviceUid'])
        if r['ok'] is not None or r['status'] in ('completed', 'failed', 'expired'):
            tekst = _stdout_volledig(j['uid'], fw['deviceUid'])
            if r['ok'] is False and 'JDPF-' not in tekst:
                ruw = (r.get('output') or tekst or '').strip()
                log.info("pfSense '%s': Datto-job mislukt, uitvoer: %s", fw.get('name'), ruw[-1500:])
                _CACHE.pop('comp', None)   # net een nieuw component geplaatst: niet nog 10 minuten het oude gebruiken
                if 'verzoek is verlopen' in _fout_uit(ruw):
                    return ruw
                kort = _fout_uit(ruw) or next((x.strip() for x in reversed(ruw.splitlines()) if x.strip() and not x.startswith('[')), '')
                raise ApiFout(f"De Datto-job op {fw.get('deviceName')} is mislukt" + (f": {kort[:300]}" if kort else
                              ". Bekijk de uitvoer in Datto RMM (apparaat > Activity).") + ' Zet het nieuwste script in het component en kies Opnieuw voorbereiden.')
            return tekst
    raise ApiFout(f"De Datto-job op {fw.get('deviceName')} is na 15 minuten nog niet klaar (staat de server aan?).")


# ---------------------------------------------------------------- REST-antwoorden omzetten
def _data(r: dict):
    if not r:
        return None
    if r.get('e'):
        raise ApiFout(r['e'])
    try:
        j = json.loads(r.get('b') or 'null')
    except ValueError:
        j = None
    if r.get('s') == 404:
        return 404
    if r.get('s') in (401, 403):
        raise ApiFout('De pfSense weigert de API-sleutel (401/403). Maak een nieuwe sleutel en koppel opnieuw.')
    if not (200 <= int(r.get('s') or 0) < 300):
        msg = (j or {}).get('message') if isinstance(j, dict) else ''
        if r.get('s') == 405 and 'method `GET`' in str(msg):   # wij lezen alleen waar dat kan: dit was een opdracht die onderweg een leesverzoek werd
            n = _CACHE.get('compN') or 1
            raise ApiFout("Het component 'Justdata pfSense' in Datto RMM heeft nog het oude script. Er is niets gewijzigd. Klik op Script kopiëren, open in Datto RMM het bestaande "
                          "component (Edit), haal het hele script weg, plak het nieuwe en klik op Save. Probeer het daarna opnieuw."
                          + (f" Let op: er staan {n} componenten met deze naam, laat er één over." if n > 1 else ''))
        raise ApiFout(f"pfSense gaf {r.get('s')}: {msg or str(r.get('b'))[:160]}")
    return j.get('data') if isinstance(j, dict) and 'data' in j else j


def _v(x: dict, *namen, standaard=None):
    for n in namen:
        if isinstance(x, dict) and x.get(n) not in (None, ''):
            return x[n]
    return standaard


def _lijst(x) -> list:
    return x if isinstance(x, list) else list(x.values()) if isinstance(x, dict) else []


def _velden(soort: str, lijst) -> None:
    eerste = (lijst[0] if isinstance(lijst, list) and lijst else lijst) if lijst not in (None, 404) else None
    if isinstance(eerste, dict) and soort not in _GELOGD:
        _GELOGD.add(soort)
        log.info('pfSense-%s: velden %s', soort, sorted(eerste.keys())[:60])


def _adres(x) -> str:
    if isinstance(x, dict):
        return ' '.join(str(v) for v in (x.get('network') or x.get('address') or x.get('any') and 'alle', x.get('port')) if v) or 'alle'
    return str(x or 'alle')


def _vorm(ruw: dict, vorige: dict | None) -> dict:
    """Ruwe REST-gegevens -> stand voor de interface en documentatie. Onbekende/ontbrekende onderdelen blijven uit de vorige stand."""
    st = dict(vorige or {})
    fouten = {}
    for k, v in ruw.items():
        if isinstance(v, Exception):
            fouten[k] = str(v)[:200]
    g = lambda k: None if isinstance(ruw.get(k), Exception) or ruw.get(k) == 404 else ruw.get(k)  # noqa: E731
    for k in ruw:
        _velden(k, g(k))
    s = g('system')
    if isinstance(s, dict):
        st.update(cpu=_v(s, 'cpu_usage', 'cpu'), mem=_v(s, 'mem_usage', 'memory_usage'), disk=_v(s, 'disk_usage'), swap=_v(s, 'swap_usage'),
                  uptime=_v(s, 'uptime'), platform=_v(s, 'platform', 'system_platform'), serial=_v(s, 'serial', 'netgate_id'),
                  temp=_v(s, 'temp_c', 'temperature'), cpuModel=_v(s, 'cpu_model'), cpuCount=_v(s, 'cpu_count'), bios=_v(s, 'bios_version'))
    ve = g('version')
    if isinstance(ve, dict):
        st.update(version=_v(ve, 'version'), base=_v(ve, 'base'), patch=_v(ve, 'patch'), buildtime=_v(ve, 'buildtime'))
    if g('ifstatus') is not None or g('interfaces') is not None:
        cfg = {str(_v(i, 'id', 'if')): i for i in _lijst(g('interfaces'))}
        uit = []
        for i in _lijst(g('ifstatus')) or list(cfg.values()):
            c = cfg.get(str(_v(i, 'name', 'id'))) or {}
            uit.append({'id': _v(i, 'name', 'id'), 'name': _v(i, 'descr', standaard=_v(c, 'descr', standaard=_v(i, 'name', 'id'))), 'if': _v(i, 'hwif', 'if', standaard=_v(c, 'if')),
                        'status': _v(i, 'status', standaard='up' if c.get('enable') else ''), 'ip': _v(i, 'ipaddr', standaard=_v(c, 'ipaddr')),
                        'subnet': _v(i, 'subnet', standaard=_v(c, 'subnet')), 'gateway': _v(i, 'gateway', standaard=_v(c, 'gateway')),
                        'mac': _v(i, 'macaddr'), 'media': _v(i, 'media'), 'type': _v(c, 'typev4'), 'vlan': _v(i, 'vlan_tag'),
                        'inErr': _v(i, 'inerrs'), 'outErr': _v(i, 'outerrs'), 'inBytes': _v(i, 'inbytes'), 'outBytes': _v(i, 'outbytes')})
        st['interfaces'] = uit
    if g('gateways') is not None:
        st['gateways'] = [{'name': _v(x, 'name'), 'ip': _v(x, 'srcip'), 'monitor': _v(x, 'monitorip'), 'delay': _v(x, 'delay'), 'loss': _v(x, 'loss'),
                           'status': _v(x, 'status'), 'sub': _v(x, 'substatus')} for x in _lijst(g('gateways'))]
    if g('vlans') is not None:
        st['vlans'] = [{'tag': _v(x, 'tag'), 'parent': _v(x, 'if'), 'if': _v(x, 'vlanif'), 'descr': _v(x, 'descr', standaard='')} for x in _lijst(g('vlans'))]
    if g('dhcp') is not None:
        st['dhcp'] = [{'iface': _v(x, 'id', 'interface'), 'enable': bool(_v(x, 'enable', standaard=False)), 'from': _v(x, 'range_from'), 'to': _v(x, 'range_to'),
                       'dns': _v(x, 'dnsserver', standaard=[]), 'domain': _v(x, 'domain'), 'gateway': _v(x, 'gateway'), 'lease': _v(x, 'defaultleasetime'),
                       'static': [{'id': _v(m, 'id'), 'mac': str(_v(m, 'mac', standaard='')).lower(), 'ip': _v(m, 'ipaddr'), 'hostname': _v(m, 'hostname', standaard=''),
                                   'descr': _v(m, 'descr', standaard='')} for m in _lijst(_v(x, 'staticmap', standaard=[]))]} for x in _lijst(g('dhcp'))]
    if g('leases') is not None:
        vast = {m['mac'] for d in st.get('dhcp') or [] for m in d['static']}
        st['leases'] = [{'ip': _v(x, 'ip'), 'mac': str(_v(x, 'mac', standaard='')).lower(), 'hostname': _v(x, 'hostname', standaard=''), 'iface': _v(x, 'if', 'interface'),
                         'start': _v(x, 'starts'), 'end': _v(x, 'ends'), 'online': str(_v(x, 'online_status', standaard='')).lower().startswith('online'),
                         'state': _v(x, 'active_status', 'act'), 'descr': _v(x, 'descr', standaard=''),
                         'static': str(_v(x, 'mac', standaard='')).lower() in vast or _v(x, 'active_status') == 'static'} for x in _lijst(g('leases'))]
    if g('rules') is not None:
        st['rules'] = [{'id': _v(x, 'id'), 'tracker': _v(x, 'tracker'), 'iface': ', '.join(map(str, _v(x, 'interface', standaard=[]) if isinstance(_v(x, 'interface'), list) else [_v(x, 'interface', standaard='')])),
                        'type': _v(x, 'type', standaard='pass'), 'proto': _v(x, 'protocol', standaard='any'), 'ipv': _v(x, 'ipprotocol'),
                        'src': _adres(_v(x, 'source')), 'srcPort': _v(x, 'source_port'), 'dst': _adres(_v(x, 'destination')), 'dstPort': _v(x, 'destination_port'),
                        'descr': _v(x, 'descr', standaard=''), 'disabled': bool(_v(x, 'disabled', standaard=False)), 'log': bool(_v(x, 'log', standaard=False)),
                        'floating': bool(_v(x, 'floating', standaard=False)), 'assoc': _v(x, 'associated_rule_id', standaard=''),
                        'gw': _v(x, 'gateway', standaard=''), 'sched': _v(x, 'sched', standaard='')} for x in _lijst(g('rules'))]
    if g('nat') is not None:
        st['nat'] = [{'id': _v(x, 'id'), 'iface': _v(x, 'interface'), 'proto': _v(x, 'protocol'), 'src': _adres(_v(x, 'source')), 'dst': _adres(_v(x, 'destination')),
                      'srcRaw': _v(x, 'source', standaard='any') if not isinstance(_v(x, 'source'), dict) else _adres(_v(x, 'source')),
                      'dstRaw': _v(x, 'destination', standaard='wanip') if not isinstance(_v(x, 'destination'), dict) else _adres(_v(x, 'destination')),
                      'srcPort': _v(x, 'source_port'), 'reflection': _v(x, 'natreflection'), 'ruleId': _v(x, 'associated_rule_id'),
                      'port': _v(x, 'destination_port'), 'target': _v(x, 'target'), 'localPort': _v(x, 'local_port'), 'descr': _v(x, 'descr', standaard=''),
                      'disabled': bool(_v(x, 'disabled', standaard=False))} for x in _lijst(g('nat'))]
    if g('aliases') is not None:
        st['aliases'] = [{'name': _v(x, 'name'), 'type': _v(x, 'type'), 'n': len(_lijst(_v(x, 'address', standaard=[]))), 'descr': _v(x, 'descr', standaard='')} for x in _lijst(g('aliases'))]
    vpn = dict(st.get('vpn') or {})
    if g('ovpn') is not None:
        vpn['openvpn'] = [{'name': _v(x, 'name', 'description'), 'port': _v(x, 'port'), 'mode': _v(x, 'mode'), 'conns': len(_lijst(_v(x, 'conns', standaard=[]))),
                           'users': [_v(c, 'common_name', 'user_name') for c in _lijst(_v(x, 'conns', standaard=[]))][:50]} for x in _lijst(g('ovpn'))]
    if g('ovpnc') is not None:
        vpn['openvpnClients'] = [{'name': _v(x, 'name', 'description'), 'status': _v(x, 'status', 'state'), 'remote': _v(x, 'remote_host')} for x in _lijst(g('ovpnc'))]
    if g('ipsec') is not None:
        vpn['ipsec'] = [{'name': _v(x, 'con_id', 'name', 'description'), 'remote': _v(x, 'remote_host', 'remote-host'), 'state': _v(x, 'state'),
                         'child': len(_lijst(_v(x, 'child_sas', 'child-sas', standaard=[])))} for x in _lijst(g('ipsec'))]
    if g('wg') is not None:
        vpn['wireguard'] = [{'name': _v(x, 'name'), 'port': _v(x, 'listenport'), 'enabled': bool(_v(x, 'enabled', standaard=True)), 'descr': _v(x, 'descr', standaard='')} for x in _lijst(g('wg'))]
    st['vpn'] = vpn
    if g('users') is not None:
        st['users'] = [{'id': _v(x, 'id'), 'name': _v(x, 'name'), 'descr': _v(x, 'descr', standaard=''), 'disabled': bool(_v(x, 'disabled', standaard=False)),
                        'scope': _v(x, 'scope'), 'priv': _v(x, 'priv', standaard=[]), 'expires': _v(x, 'expires', standaard='')}
                       for x in _lijst(g('users')) if _v(x, 'scope') != 'system' or _v(x, 'name') == 'admin']
    if g('cas') is not None:
        st['cas'] = [{'refid': _v(x, 'refid'), 'descr': _v(x, 'descr', standaard=''), **_cert_info(_v(x, 'crt'))} for x in _lijst(g('cas'))]
    if g('certs') is not None:
        st['certs'] = [{'id': _v(x, 'id'), 'refid': _v(x, 'refid'), 'descr': _v(x, 'descr', standaard=''), 'caref': _v(x, 'caref'), 'type': _v(x, 'type'),
                        **_cert_info(_v(x, 'crt'))} for x in _lijst(g('certs'))]
    if g('ovpncfg') is not None:
        st['ovpnServers'] = [{'id': _v(x, 'vpnid', 'id'), 'name': _v(x, 'description', standaard=f"OpenVPN {_v(x, 'vpnid', 'id')}"), 'mode': _v(x, 'mode'),
                              'proto': _v(x, 'protocol'), 'port': _v(x, 'local_port'), 'iface': _v(x, 'interface'), 'caref': _v(x, 'caref'), 'certref': _v(x, 'certref'),
                              'dev': _v(x, 'dev_mode'), 'auth': _v(x, 'authmode', standaard=''), 'tlsType': _v(x, 'tls_type'), 'disabled': bool(_v(x, 'disable', standaard=False))} for x in _lijst(g('ovpncfg'))]
    if st.get('users') is not None and st.get('certs') is not None and (g('users') is not None or g('certs') is not None):
        per = {c['refid']: c for c in st['certs']}
        ruw_users = {str(_v(x, 'id')): x for x in _lijst(g('users'))} if g('users') is not None else {}
        for u in st['users']:
            refs = _v(ruw_users.get(str(u['id'])) or {}, 'cert', standaard=None)
            if refs is not None:
                u['certrefs'] = refs if isinstance(refs, list) else [refs]
            u['certs'] = [{k: per[r].get(k) for k in ('refid', 'cn', 'notAfter', 'days', 'caref', 'descr')} for r in u.get('certrefs') or [] if r in per]
    if g('services') is not None:
        st['services'] = [{'id': _v(x, 'id'), 'name': _v(x, 'name'), 'descr': _v(x, 'description', 'descr', standaard=''), 'running': bool(_v(x, 'status', standaard=False))}
                          for x in _lijst(g('services'))]
    st['errors'] = {**{k: v for k, v in (st.get('errors') or {}).items() if k not in ruw}, **fouten}
    st['missing'] = sorted({*(st.get('missing') or []), *[k for k, v in ruw.items() if v == 404]} - {k for k, v in ruw.items() if v not in (404,) and not isinstance(v, Exception)})
    return st


def _pem(x) -> bytes | None:
    """pfSense bewaart certificaten/sleutels als base64 van de PEM-tekst; de REST API geeft soms de PEM zelf."""
    if not x:
        return None
    t = str(x).strip()
    if '-----BEGIN' in t:
        return t.encode()
    try:
        d = base64.b64decode(t)
        return d if b'-----BEGIN' in d else None
    except ValueError:
        return None


def _cert_info(crt) -> dict:
    pem = _pem(crt)
    if not pem:
        return {}
    try:
        from cryptography import x509
        c = x509.load_pem_x509_certificate(pem)
        eind = c.not_valid_after_utc
        cn = next((a.value for a in c.subject if a.oid == x509.NameOID.COMMON_NAME), '')
        return {'cn': cn, 'notAfter': eind.strftime('%d-%m-%Y'), 'days': int((eind.timestamp() - time.time()) // 86400)}
    except Exception:  # noqa: BLE001
        return {}


def _verwerk_lees(fw: dict, sleutels: list, res: dict) -> dict:
    ruw = {}
    for k, r in zip(sleutels, res.get('results') or []):
        try:
            ruw[k] = _data(r)
        except ApiFout as e:
            ruw[k] = e
    if ruw and all(isinstance(v, Exception) for v in ruw.values()):
        raise next(iter(ruw.values()))
    vorige = (_STAND.get(fw['id']) or (0, None))[1] or _stand_bestand(fw['id'])
    st = _vorm(ruw, vorige)
    st.update(at=datetime.now().strftime('%d-%m-%Y %H:%M'), ts=time.time(), server=res.get('server') or fw.get('deviceName'))
    _STAND[fw['id']] = (time.time(), st)
    _doc_na_lezen(fw, st)
    threading.Thread(target=_stand_bewaar, args=(fw['id'], st), daemon=True).start()
    return st


# ---------------------------------------------------------------- opslag in SharePoint (versleuteld)
def _sp():
    from .h_declaratie import _graph
    return _graph()


def _schrijf_bestand(pad: str, data: bytes) -> None:
    from .h_declaratie import _upload
    g, site = _sp()
    _upload(g, site, pad, _fernet().encrypt(data))


def _lees_bestand(pad: str) -> bytes | None:
    from .clients import GB
    g, site = _sp()
    try:
        r = g.s.get(f"{GB}/sites/{site}/drive/root:/{quote(pad)}:/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=60)
    except requests.RequestException as e:
        raise ApiFout('SharePoint is niet bereikbaar. Probeer het opnieuw.') from e
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise ApiFout(f'Bestand lezen in SharePoint lukte niet ({r.status_code}).')
    try:
        return _fernet().decrypt(r.content)
    except InvalidToken as e:
        raise ApiFout('Het bestand kon niet worden ontsleuteld.') from e


def _stand_bewaar(fid: str, st: dict) -> None:
    try:
        _schrijf_bestand(f'{MAP}/{fid}/stand.bin', gzip.compress(json.dumps(st).encode()))
    except Exception as e:  # noqa: BLE001
        log.info('pfSense-stand bewaren (%s): %s', fid, e)


def _stand_bestand(fid: str) -> dict | None:
    try:
        b = _lees_bestand(f'{MAP}/{fid}/stand.bin')
        if b:
            st = json.loads(gzip.decompress(b))
            _STAND.setdefault(fid, (st.get('ts') or 0, st))
            return st
    except Exception as e:  # noqa: BLE001
        log.info('pfSense-stand lezen (%s): %s', fid, e)
    return None


def _stand(fid: str) -> dict | None:
    item = _STAND.get(fid)
    return item[1] if item else _stand_bestand(fid)


# ---------------------------------------------------------------- lezen en verversen
def _ververs(fw: dict, wie: str = '', sleutels: list | None = None) -> str:
    if _BEZIG.get(fw['id']) and (_JOBS.get(_BEZIG[fw['id']]) or {}).get('state') == 'wacht':
        return _BEZIG[fw['id']]
    weg = set(fw.get('missing') or [])
    sl = [k for k in (sleutels or LEES) if k not in weg]
    reqs = [{'m': 'GET', 'p': LEES[k]} for k in sl]

    def na(job):
        st = _verwerk_lees(fw, sl, job['result'])
        if set(st.get('missing') or []) != weg:
            _zet_fw(fw['id'], missing=st.get('missing') or [])
    jid = _job(fw, 'lezen', reqs, wie=wie, na=na)
    _BEZIG[fw['id']] = jid
    return jid


def _inrichting(fid: str) -> dict | None:
    """De laatste voorbereiding of koppeling van deze firewall in deze app (loopt of net klaar/mislukt)."""
    j = next((x for x in reversed(list(_JOBS.values())) if x['fw'] == fid and x['soort'] in ('init', 'koppelen')), None)
    return {k: j.get(k) for k in ('id', 'soort', 'state', 'error', 'fase')} | {'seconds': int((j.get('end') or time.time()) - j['start'])} if j else None


def _updates():
    from . import h_pfupdate   # die module gebruikt deze
    return h_pfupdate


def _naar_buiten(fw: dict) -> dict:
    return {k: fw.get(k) for k in ('id', 'companyId', 'companyName', 'name', 'address', 'port', 'scheme', 'deviceUid', 'deviceName', 'state', 'version', 'linkedAt', 'linkedBy',
                                   'lastBackup', 'backupChanged', 'pin', 'missing', 'prepError', 'vpnHost', 'rdpHost', 'klokMarge', 'docAt', 'scriptOud')} | {'prepared': bool(fw.get('pub')), 'update': _updates().naar_buiten(fw)}


def _gateways(st: dict | None) -> list[dict]:
    """Gateways met een eigen oordeel ('check'). pfSense zet een gateway al op 'down' als het controle-adres geen ping beantwoordt, terwijl internet
    gewoon werkt. Deze stand kwam zelf via Datto (dus over internet) binnen: is er geen andere werkende lijn, dan doet deze het aantoonbaar.
    ok = goed, info = niets aan de hand (met uitleg), warn = tweede lijn antwoordt niet, err = de netwerkpoort heeft geen verbinding."""
    gw = (st or {}).get('gateways') or []
    stat = lambda g: str(g.get('status') or '').lower()  # noqa: E731
    goed = lambda g: stat(g) in ('online', 'none', '')  # noqa: E731
    poort = {str(i.get('ip')): i for i in (st or {}).get('interfaces') or [] if i.get('ip')}
    v6 = lambda g: ':' in f"{g.get('ip') or ''}{g.get('monitor') or ''}" or str(g.get('name') or '').upper().endswith(('6', 'V6'))  # noqa: E731
    ander = any(stat(g) == 'online' and not v6(g) for g in gw)
    uit = []
    for g in gw:
        i = poort.get(str(g.get('ip') or '')) or {}
        mon = g.get('monitor') or 'onbekend'
        if goed(g):
            k, t = 'ok', ''
        elif 'force' in f"{stat(g)} {g.get('sub') or ''}".lower():
            k, t = 'info', 'In pfSense met de hand uitgezet.'
        elif i and str(i.get('status') or '').lower() in ('down', 'no carrier'):
            k, t = 'err', f"De netwerkpoort {i.get('name') or ''} heeft geen verbinding."
        elif v6(g):
            k, t = 'info', 'IPv6-gateway zonder antwoord. Gebruikt de klant geen IPv6, dan is dit normaal.'
        elif ander:
            k, t = 'warn', f'Controle-adres {mon} antwoordt niet via deze lijn. Internet loopt via de andere lijn; controleer of deze lijn nog in gebruik is.'
        else:
            k, t = 'info', f'Internet werkt. Alleen het controle-adres {mon} beantwoordt de ping van pfSense niet. Kies in pfSense bij System > Routing een ander Monitor IP, bijvoorbeeld 1.1.1.1.'
        uit.append({**g, 'check': k, 'note': t})
    return uit


def _samenvatting(st: dict | None) -> dict:
    if not st:
        return {}
    gw = _gateways(st)
    return {'at': st.get('at'), 'version': st.get('version'), 'gwDown': sum(1 for x in gw if x['check'] == 'err'), 'gwWarn': sum(1 for x in gw if x['check'] == 'warn'),
            'gateways': len(gw), 'cpu': st.get('cpu'), 'mem': st.get('mem'), 'leases': len(st.get('leases') or []),
            'vpn': sum(x.get('conns') or 0 for x in (st.get('vpn') or {}).get('openvpn') or []),
            'servicesDown': sum(1 for x in st.get('services') or [] if not x.get('running')), 'errors': len(st.get('errors') or {}),
            'certsSoon': sum(1 for u in st.get('users') or [] if not u.get('disabled') and u.get('certs')
                             and max((x.get('days') if x.get('days') is not None else -99999) for x in u['certs']) <= BIJNA)}


_LADEN: set = set()


def _standen_laden(fws: list) -> bool:
    """Na het starten van de app staan de standen alleen in SharePoint: op de achtergrond ophalen. Geeft of er nog iets komt."""
    nodig = [f['id'] for f in fws if f.get('state') == 'gekoppeld' and f['id'] not in _STAND and f['id'] not in _LADEN]
    _LADEN.update(nodig)

    def run():
        from .clients import achtergrond
        with achtergrond():
            for fid in nodig:
                if not _stand_bestand(fid):
                    _STAND.setdefault(fid, (0, None))
    if nodig:
        threading.Thread(target=run, daemon=True, name='pf-standen').start()
    return any(f.get('state') == 'gekoppeld' and f['id'] not in _STAND for f in fws)


def _besteld(certs: list) -> dict | None:
    return max(certs, key=lambda x: x.get('days') if x.get('days') is not None else -99999) if certs else None


def _punten(fw: dict, st: dict | None) -> list[dict]:
    """Waarom een firewall aandacht vraagt, in gewone taal, met het tabblad waar het staat."""
    p = []
    if fw.get('state') != 'gekoppeld':
        p.append({'level': 'warn', 'text': 'Nog niet gekoppeld: ' + ('de API-sleutel ontbreekt' if fw.get('state') == 'sleutel' else 'de server is nog niet voorbereid'), 'tab': ''})
    if fw.get('klokMarge'):
        p.append({'level': 'warn', 'text': f"De klok van {fw.get('deviceName')} loopt meer dan {'een dag' if fw['klokMarge'] > 90 * 3600 else 'twee uur'} voor. Zet de tijd van die server goed.", 'tab': ''})
    p += _updates().punten(fw)
    if not st:
        return p
    for g in _gateways(st):
        if g['check'] in ('err', 'warn'):
            p.append({'level': g['check'], 'text': f"Gateway {g.get('name')}: {g['note']}", 'tab': 'overzicht'})
    for x in st.get('services') or []:
        if not x.get('running'):
            p.append({'level': 'err', 'text': f"Dienst {x.get('descr') or x.get('name')} draait niet", 'tab': 'diensten'})
    n = [c for c in _certs(fw, st) if c['days'] <= BIJNA]
    if n:
        op = sum(1 for c in n if c['days'] < 0)
        p.append({'level': 'err' if op else 'warn', 'text': f"{len(n)} VPN-certificaat/certificaten: {op} verlopen, {len(n) - op} binnen {BIJNA} dagen", 'tab': 'vpn'})
    return p


def _certs(fw: dict, st: dict | None) -> list[dict]:
    """Per actieve VPN-gebruiker het langst geldige certificaat (zoals de telling in _samenvatting)."""
    uit = []
    for u in (st or {}).get('users') or []:
        c = _besteld(u.get('certs') or [])
        if c and not u.get('disabled') and c.get('days') is not None:
            uit.append({'fw': fw['id'], 'company': fw.get('companyName'), 'firewall': fw.get('name'), 'user': u.get('name'), 'descr': u.get('descr') or '',
                        'notAfter': c.get('notAfter'), 'days': c['days'] - int(max(0, time.time() - (st.get('ts') or time.time())) // 86400)})
    return uit


@api('pf.overzicht')
def pf_overzicht(c: Ctx, b: dict) -> dict:
    """Wat er achter de cijfers bovenaan zit: aandachtspunten, VPN-certificaten en verbonden gebruikers van alle firewalls (laatste stand)."""
    _zet_auth(c)
    fws = _instellingen().get('firewalls') or []
    laden = _standen_laden(fws)
    uit, certs, conns = [], [], []
    for fw in fws:
        st = (_STAND.get(fw['id']) or (0, None))[1]
        s = _samenvatting(st)
        uit.append({**{k: fw.get(k) for k in ('id', 'companyName', 'name', 'address', 'deviceName', 'state', 'version')}, 'at': s.get('at') or '', 'cpu': s.get('cpu'),
                    'mem': s.get('mem'), 'vpn': s.get('vpn') or 0, 'busy': bool(_BEZIG.get(fw['id'])), 'issues': _punten(fw, st)})
        certs += _certs(fw, st)
        for srv in ((st or {}).get('vpn') or {}).get('openvpn') or []:
            namen = srv.get('users') or []
            for u in namen + [None] * max(0, (srv.get('conns') or 0) - len(namen)):
                conns.append({'fw': fw['id'], 'company': fw.get('companyName'), 'firewall': fw.get('name'), 'server': srv.get('name') or 'OpenVPN', 'user': u or 'onbekend', 'at': s.get('at') or ''})
    return {'firewalls': sorted(uit, key=lambda x: (-len(x['issues']), str(x['companyName'] or '').lower())), 'certs': sorted(certs, key=lambda x: x['days']),
            'conns': sorted(conns, key=lambda x: (str(x['company'] or '').lower(), str(x['user']).lower())), 'loading': laden, 'soon': BIJNA}


@api('pf.ververs')
def pf_ververs(c: Ctx, b: dict) -> dict:
    """Alle gekoppelde firewalls opnieuw uitlezen (elk een eigen Datto-job)."""
    _zet_auth(c)
    n = 0
    for fw in _instellingen().get('firewalls') or []:
        if fw.get('state') == 'gekoppeld' and not _BEZIG.get(fw['id']):
            _ververs(fw, _wie(c))
            n += 1
    return {'started': n}


@api('pf.lijst')
def pf_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    d = _instellingen(bool(b.get('fresh')))
    uit = []
    for fw in d.get('firewalls') or []:
        x = _naar_buiten(fw)
        x['summary'] = _samenvatting((_STAND.get(fw['id']) or (0, None))[1])
        x['nPunten'] = len(_punten(fw, (_STAND.get(fw['id']) or (0, None))[1]))   # D12: zelfde punten als de lijst achter de tegel
        x['busy'] = bool(_BEZIG.get(fw['id']))
        x['setup'] = _inrichting(fw['id'])
        uit.append(x)
    start(c.staat)
    return {'loading': _standen_laden(d.get('firewalls') or []), 'firewalls': sorted(uit, key=lambda x: (str(x.get('companyName') or '').lower(), str(x.get('name') or ''))),
            'component': bool(component()), 'directie': is_directie(c.staat)}


@api('pf.status')
def pf_status(c: Ctx, b: dict) -> dict:
    """{id, vers}: laatste stand direct, en verversen via Datto als hij ouder is dan 15 min (of bij vers)."""
    _zet_auth(c)
    fw = _fw(str(b.get('id') or ''))
    st = _stand(fw['id'])
    jid = _BEZIG.get(fw['id'])
    if fw.get('state') == 'gekoppeld' and not jid and (b.get('vers') or not st or time.time() - (st.get('ts') or 0) > STAND_VERS):
        jid = _ververs(fw, _wie(c))
    job = _JOBS.get(jid) if jid else None
    return {'firewall': _naar_buiten(fw), 'stand': {**st, 'gateways': _gateways(st)} if st else st, 'busy': bool(job and job['state'] == 'wacht'), 'setup': _inrichting(fw['id']), 'exe': vpninstaller.kan(),
            'job': {k: job.get(k) for k in ('id', 'state', 'error', 'start', 'soort')} if job else None}


@api('pf.job')
def pf_job(c: Ctx, b: dict) -> dict:
    j = _JOBS.get(str(b.get('job') or ''))
    if not j:
        return {'state': 'onbekend'}
    uit = {k: j.get(k) for k in ('id', 'state', 'error', 'start', 'end', 'soort', 'fase')}
    uit['seconds'] = int((j.get('end') or time.time()) - j['start'])
    if j['state'] == 'klaar' and j.get('uitkomst') is not None:
        uit['result'] = j['uitkomst']
        if 'inline' in j['uitkomst']:   # bevat de private sleutel: een keer doorgeven, niet in het geheugen houden
            j['uitkomst'] = {k: v for k, v in j['uitkomst'].items() if k != 'inline'}
    return uit


# ---------------------------------------------------------------- toevoegen, koppelen, verwijderen (directie)
def _eis_directie(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout('Een firewall toevoegen, koppelen of verwijderen mag alleen de directie.')


def _check_adres(a: str) -> str:
    a = str(a or '').strip().lower()
    a = re.sub(r'^https?://', '', a).split('/')[0]
    try:
        ipaddress.ip_address(a)
        return a
    except ValueError:
        if re.fullmatch(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*', a):
            return a
    raise ApiFout(f"'{a}' is geen geldig IP-adres of hostnaam van de pfSense.")


@api('pf.script')
def pf_script(c: Ctx, b: dict) -> dict:
    """Het script voor het Datto-component (om te kopiëren)."""
    import sys
    from pathlib import Path
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    return {'text': (basis / 'Justdata-pfsense.ps1').read_text(encoding='utf-8-sig')}


@api('pf.toevoegen')
def pf_toevoegen(c: Ctx, b: dict) -> dict:
    """{companyId, companyName, name, address, port, deviceUid, deviceName}: firewall vastleggen en de server voorbereiden (init-job)."""
    _zet_auth(c)
    _eis_directie(c)
    if not b.get('deviceUid'):
        raise ApiFout('Kies de server van de klant waarop de Datto-job draait.')
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    if not component():
        raise ApiFout("Maak eerst in Datto RMM het component 'Justdata pfSense' (zie de uitleg in het venster).")
    adres = _check_adres(b.get('address'))
    schema = 'http' if b.get('scheme') == 'http' else 'https'
    try:
        poort = int(str(b.get('port') or '').strip() or (80 if schema == 'http' else 443))
    except ValueError:
        raise ApiFout('Ongeldige poort.') from None
    if not 1 <= poort <= 65535:
        raise ApiFout('Ongeldige poort.')
    if any(x.get('address') == adres and x.get('port') == poort and str(x.get('companyId')) == str(b['companyId']) for x in _instellingen(True).get('firewalls') or []):
        raise ApiFout(f'{adres} van deze klant staat al in de app.')
    fw = {'id': secrets.token_hex(6), 'companyId': int(b['companyId']), 'companyName': str(b.get('companyName') or ''), 'name': str(b.get('name') or 'pfSense').strip()[:60],
          'address': adres, 'port': poort, 'scheme': schema, 'deviceUid': str(b['deviceUid']), 'deviceName': str(b.get('deviceName') or ''), 'state': 'voorbereiden',
          'addedAt': datetime.now().strftime('%d-%m-%Y %H:%M'), 'addedBy': _wie(c)}
    _wijzig(lambda d: d['firewalls'].append(fw))
    jid = _init(fw)
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']} toegevoegd; server {fw['deviceName']} wordt voorbereid via Datto.")
    return {'id': fw['id'], 'job': jid}


def _init(fw: dict) -> str:
    def na(job):
        r = job['result']
        nu = _fw(fw['id'], True)
        if nu.get('deviceUid') != fw.get('deviceUid'):
            return   # intussen een andere server gekozen
        # Al gekoppeld (ook als dat tijdens deze job gebeurde): zo laten, de API-sleutel staat nog op de server.
        _zet_fw(fw['id'], pub=r['pub'], state='gekoppeld' if nu.get('linkedAt') else 'sleutel', serverName=r.get('server') or fw.get('deviceName'), prepError='', klokMarge=0)
    return _job(fw, 'init', na=na)


@api('pf.voorbereiden')
def pf_voorbereiden(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    fw = _fw(str(b.get('id') or ''), True)
    if b.get('deviceUid') and str(b['deviceUid']) != str(fw.get('deviceUid')):   # andere server: daar staat de API-sleutel niet
        fw = _zet_fw(fw['id'], deviceUid=str(b['deviceUid']), deviceName=str(b.get('deviceName') or ''), pub=None, state='voorbereiden', linkedAt=None)
    else:
        loopt = _inrichting(fw['id'])
        if loopt and loopt['state'] == 'wacht':   # nooit twee tegelijk
            return {'job': loopt['id']}
    return {'job': _init(fw)}


@api('pf.koppel')
def pf_koppel(c: Ctx, b: dict) -> dict:
    """{id, apiKey, address?, port?}: API-sleutel een keer naar de server (versleuteld), certificaat vastpinnen en testen."""
    _zet_auth(c)
    _eis_directie(c)
    fw = _fw(str(b.get('id') or ''), True)
    sleutel = str(b.get('apiKey') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._\-]{16,200}', sleutel):
        raise ApiFout('Plak de API-sleutel die je in pfSense hebt gemaakt (System > REST API > Keys).')
    if b.get('address'):   # adres, verbinding of poort verbeterd (bijv. https ingevuld terwijl de pfSense op http draait)
        schema = 'http' if b.get('scheme') == 'http' else 'https'
        try:
            poort = int(str(b.get('port') or '').strip() or (80 if schema == 'http' else 443))
        except ValueError:
            raise ApiFout('Ongeldige poort.') from None
        if not 1 <= poort <= 65535:
            raise ApiFout('Ongeldige poort.')
        oud = f"{fw.get('scheme') or 'https'}://{fw.get('address')}:{fw.get('port')}"
        fw = _zet_fw(fw['id'], address=_check_adres(b['address']), port=poort, scheme=schema)
        nieuw = f"{schema}://{fw['address']}:{poort}"
        if nieuw != oud:
            c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: adres gewijzigd van {oud} naar {nieuw}.")
    wie = _wie(c)

    def na(job):
        res = job['result']['results']
        v = _data(res[0])
        if v == 404:
            raise ApiFout('De pfSense antwoordt, maar het REST API-pakket (v2) is er niet: installeer pfSense-pkg-RESTAPI.')
        _zet_fw(fw['id'], state='gekoppeld', version=(v or {}).get('version') if isinstance(v, dict) else None, pin=job['result'].get('pin') or '',
                linkedAt=datetime.now().strftime('%d-%m-%Y %H:%M'), linkedBy=wie, missing=[])
        job['uitkomst'] = {'version': (v or {}).get('version') if isinstance(v, dict) else None}
    eerst = ''
    if not fw.get('pub'):   # server nog niet klaar: wachten op de lopende voorbereiding, of er een starten
        loopt = _inrichting(fw['id'])
        if loopt and loopt['state'] == 'wacht' and loopt['soort'] == 'koppelen':
            raise ApiFout('Deze firewall wordt al gekoppeld. Wacht tot dat klaar is.')
        eerst = loopt['id'] if loopt and loopt['state'] == 'wacht' else _init(fw)
    jid = _job(fw, 'koppelen', [{'m': 'GET', 'p': LEES['version']}], key=sleutel, wie=wie, na=na, eerst=eerst)
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: API-sleutel gaat versleuteld naar {fw.get('deviceName')} om te koppelen" + (' zodra die is voorbereid.' if eerst else '.'))
    return {'job': jid}


@api('pf.wijzig')
def pf_wijzig(c: Ctx, b: dict) -> dict:
    """{id, name?, companyId?, companyName?}: naam of klant aanpassen."""
    _zet_auth(c)
    _eis_directie(c)
    velden = {}
    if b.get('name'):
        velden['name'] = str(b['name']).strip()[:60]
    if b.get('companyId') not in (None, ''):
        velden.update(companyId=int(b['companyId']), companyName=str(b.get('companyName') or ''))
    if 'rdpHost' in b:   # adres van de server in het .rdp-bestand voor thuiswerkers
        from .h_vpnmail import _rdp_adres
        velden['rdpHost'] = _rdp_adres(b['rdpHost']) if str(b['rdpHost'] or '').strip() else ''
    fw = _zet_fw(str(b.get('id') or ''), **velden)
    c.L(f"pfSense '{fw['name']}' gewijzigd.")
    return {'ok': True}


@api('pf.verwijder')
def pf_verwijder(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis_directie(c)
    fid = str(b.get('id') or '')
    fw = _fw(fid, True)
    _wijzig(lambda d: d.__setitem__('firewalls', [x for x in d['firewalls'] if x.get('id') != fid]))
    _STAND.pop(fid, None)
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']} uit de app gehaald (de sleutel blijft op {fw.get('deviceName')} tot je die map leegt).")
    return {'ok': True}


def _wie(c: Ctx) -> str:
    try:
        from .h_omgevingen import _wie as w
        return w() or ''
    except Exception:  # noqa: BLE001
        return ''


# ---------------------------------------------------------------- beheren (iedereen met Justdata-login)
def _ip_in(ip: str, iface: str, st: dict) -> None:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError as e:
        raise ApiFout(f"'{ip}' is geen geldig IP-adres.") from e
    i = next((x for x in st.get('interfaces') or [] if str(x.get('id')) == str(iface)), None)
    if i and i.get('ip') and i.get('subnet'):
        n = ipaddress.ip_network(f"{i['ip']}/{i['subnet']}", strict=False)
        if a not in n:
            raise ApiFout(f"{ip} valt niet in {i.get('name')} ({n}).")
        if str(a) == i['ip'] or a in (n.network_address, n.broadcast_address):
            raise ApiFout(f'{ip} is het adres van de pfSense zelf of het netwerk-/broadcastadres.')
    for d in st.get('dhcp') or []:
        if str(d.get('iface')) == str(iface) and d.get('from') and d.get('to'):
            try:
                if ipaddress.ip_address(d['from']) <= a <= ipaddress.ip_address(d['to']):
                    raise ApiFout(f"{ip} ligt in de DHCP-reeks ({d['from']} - {d['to']}); kies een adres daarbuiten.")
            except ValueError:
                pass
        for m in d.get('static') or []:
            if m.get('ip') == ip:
                raise ApiFout(f"{ip} is al vast toegewezen aan {m.get('hostname') or m.get('mac')}.")


@api('pf.actie')
def pf_actie(c: Ctx, b: dict) -> dict:
    """{id, soort, ...}: wijziging op de pfSense via Datto. Soorten:
    dhcp.vast {items: [{iface, mac, ip, hostname, descr}]}   vast DHCP-adres (ook in bulk)
    dhcp.weg  {items: [{iface, id, mac}]}                    vaste toewijzing weghalen
    regel     {items: [id], disabled: bool}                  firewallregel(s) aan/uit (daarna toepassen)
    regel.nieuw {regel: {type, iface, ipv, proto, src, srcPort, dst, dstPort, descr, disabled, log}, plek: ''|'boven'|'onder'|<id>}
    regel.wijzig {ruleId, regel, plek}                       alleen wat echt verandert gaat naar de pfSense
    regel.weg {items: [id]}                                  firewallregel(s) verwijderen
    vpn.weg   {items: [userId], alleen?: 'cert'}             VPN-gebruiker(s) met certificaat verwijderen, of alleen het certificaat
    cert.weg  {items: [refid]}                               losse gebruikerscertificaten (zonder gebruiker) verwijderen
    nat       {items: [id], disabled: bool}                  port forward(s) aan/uit
    gebruiker {items: [id], disabled: bool}                  (VPN-)gebruiker(s) aan/uit
    gebruiker.nieuw {name, password, descr}                  lokale gebruiker (bijv. OpenVPN)
    wachtwoord {items: [id], password}                       wachtwoord van een gebruiker
    dienst    {items: [id], action: restart|start|stop}      dienst herstarten
    herstart  {}                                             de pfSense zelf herstarten"""
    _zet_auth(c)
    fw = _fw(str(b.get('id') or ''))
    if fw.get('state') != 'gekoppeld':
        raise ApiFout('Deze firewall is nog niet gekoppeld.')
    st = _stand(fw['id']) or {}
    soort = str(b.get('soort') or '')
    items = b.get('items') or []
    reqs, wat, toepassen = [], '', ''
    ctl, plekctl = set(), set()   # stappen die eerst controleren of een regel nog dezelfde is (zie _controle)
    if soort == 'dhcp.vast':
        gezien = set()
        for x in items[:100]:
            mac = str(x.get('mac') or '').strip().lower()
            if not re.fullmatch(r'[0-9a-f]{2}(:[0-9a-f]{2}){5}', mac):
                raise ApiFout(f"'{x.get('mac')}' is geen geldig MAC-adres.")
            ip = str(x.get('ip') or '').strip()
            if ip in gezien:
                raise ApiFout(f'{ip} staat dubbel in de keuze.')
            gezien.add(ip)
            _ip_in(ip, x.get('iface'), st)
            host = re.sub(r'[^A-Za-z0-9-]', '-', str(x.get('hostname') or ''))[:63].strip('-')
            reqs.append({'m': 'POST', 'p': '/api/v2/services/dhcp_server/static_mapping',
                         'b': {'parent_id': x.get('iface'), 'mac': mac, 'ipaddr': ip, 'hostname': host, 'descr': str(x.get('descr') or '')[:120]}})
        wat = f"vast DHCP-adres voor {len(reqs)} apparaat/apparaten ({', '.join(f'{x.get('hostname') or x.get('mac')} = {x.get('ip')}' for x in items[:8])})"
        toepassen = '/api/v2/services/dhcp_server/apply'
    elif soort == 'dhcp.weg':
        for x in items[:100]:
            reqs.append({'m': 'DELETE', 'p': f"/api/v2/services/dhcp_server/static_mapping?parent_id={quote(str(x.get('iface')))}&id={quote(str(x.get('id')))}"})
        wat = f"{len(reqs)} vaste DHCP-toewijzing(en) weggehaald ({', '.join(str(x.get('label') or x.get('mac') or x.get('id')) for x in items[:8])})"
        toepassen = '/api/v2/services/dhcp_server/apply'
    elif soort in ('regel', 'nat', 'gebruiker'):
        pad = {'regel': '/api/v2/firewall/rule', 'nat': '/api/v2/firewall/nat/port_forward', 'gebruiker': '/api/v2/user'}[soort]
        uit = bool(b.get('disabled'))
        for i in sorted({int(x) for x in items}, reverse=True)[:200]:
            if soort == 'gebruiker':
                n = _controle(reqs, ctl, soort, st, i)
                reqs.append({'m': 'PATCH', 'p': pad, 'als': n, 'b': {'id': f'@@{n}:data.id@@', 'disabled': uit}})
            else:
                n = _controle(reqs, ctl, soort, st, i)
                reqs.append({'m': 'PATCH', 'p': pad, 'als': n, 'b': {'id': f'@@{n}:data.id@@', 'disabled': uit}})
        naam = {'regel': 'firewallregel(s)', 'nat': 'port forward(s)', 'gebruiker': 'gebruiker(s)'}[soort]
        wat = f"{len(set(map(str, items)))} {naam} {'uitgezet' if uit else 'aangezet'} ({', '.join(str(x) for x in (b.get('labels') or items)[:8])})"
        toepassen = '/api/v2/firewall/apply' if soort in ('regel', 'nat') else ''
    elif soort == 'gebruiker.nieuw':
        naam = str(b.get('name') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9._-]{2,32}', naam):
            raise ApiFout('Gebruikersnaam: 2-32 tekens, letters, cijfers, punt, streepje of underscore.')
        _sterk(b.get('password'))
        reqs.append({'m': 'POST', 'p': '/api/v2/user', 'b': {'name': naam, 'password': b['password'], 'descr': str(b.get('descr') or '')[:120],
                                                              'priv': [p for p in (b.get('priv') or []) if re.fullmatch(r'[a-z0-9-]+', str(p))]}})
        wat = f"gebruiker {naam} aangemaakt"
    elif soort == 'wachtwoord':
        _sterk(b.get('password'))
        for i in items[:20]:
            n = _controle(reqs, ctl, 'gebruiker', st, i)
            reqs.append({'m': 'PATCH', 'p': '/api/v2/user', 'als': n, 'b': {'id': f'@@{n}:data.id@@', 'password': b['password']}})
        wat = f"wachtwoord gewijzigd van {', '.join(str(x) for x in (b.get('labels') or items)[:8])}"
    elif soort == 'dienst':
        act = str(b.get('action') or 'restart')
        if act not in ('restart', 'start', 'stop'):
            raise ApiFout('Onbekende dienstactie.')
        for i in items[:30]:
            reqs.append({'m': 'POST', 'p': '/api/v2/status/service', 'b': {'id': int(i), 'action': act}})
        wat = f"dienst(en) {', '.join(str(x) for x in (b.get('labels') or items)[:8])}: {act}"
    elif soort in ('nat.nieuw', 'nat.wijzig'):
        x = b.get('nat') or {}
        if soort == 'nat.wijzig':
            oud = _uit_stand(st, 'nat', b.get('natId'))
            # bestemming (bijv. een virtueel WAN-adres) behouden zolang de interface gelijk blijft
            body = _nat_body({**x, 'dst': oud.get('dstRaw') if str(x.get('iface')) == str(oud.get('iface')) else ''}, st)
            n = _controle(reqs, ctl, 'nat', st, oud['id'])
            body['id'] = f'@@{n}:data.id@@'
            reqs.append({'m': 'PATCH', 'p': '/api/v2/firewall/nat/port_forward', 'als': n, 'b': body})
            wat = f"port forward '{body['descr']}' gewijzigd ({body['protocol']} {body['destination_port']} -> {body['target']}:{body['local_port']})"
        else:
            body = _nat_body(x, st)
            reqs.append({'m': 'POST', 'p': '/api/v2/firewall/nat/port_forward', 'b': body})
            if x.get('rule', True):   # bijbehorende firewallregel (zonder regel komt het verkeer er niet door)
                reqs.append({'m': 'POST', 'p': '/api/v2/firewall/rule', 'als': 0, 'b': {
                    'type': 'pass', 'interface': [body['interface']], 'ipprotocol': 'inet', 'protocol': body['protocol'], 'source': body['source'],
                    'destination': body['target'], 'destination_port': _lokale_reeks(body), 'descr': f"NAT {body['descr']}"[:120]}})
            wat = f"port forward '{body['descr']}' aangemaakt ({body['protocol']} {body['destination_port']} -> {body['target']}:{body['local_port']}{', met firewallregel' if x.get('rule', True) else ''})"
        toepassen = '/api/v2/firewall/apply'
    elif soort == 'nat.weg':
        ids = sorted({int(i) for i in items}, reverse=True)   # van achter naar voren: pfSense nummert na verwijderen opnieuw
        for i in ids[:100]:
            reqs.append({'m': 'DELETE', 'p': _precies('nat', st, i)})
        wat = f"{len(reqs)} port forward(s) verwijderd ({', '.join(str(x) for x in (b.get('labels') or items)[:8])}); bijbehorende firewallregels blijven staan"
        toepassen = '/api/v2/firewall/apply'
    elif soort in ('regel.nieuw', 'regel.wijzig'):
        x, plek = b.get('regel') or {}, str(b.get('plek') if b.get('plek') is not None else '')
        oud = _uit_stand(st, 'regel', b.get('ruleId')) if soort == 'regel.wijzig' else None
        body = _regel_body(x, st, oud)
        naam = str(x.get('descr') or '').strip() or f"{x.get('src') or 'any'} -> {x.get('dst') or 'any'}"
        anker = _plek(st, oud, str((oud or {}).get('iface') or body.get('interface', [''])[0]), plek)
        if anker is not None:
            n = _controle(reqs, plekctl, 'regel', st, anker)
            body['placement'] = f'@@{n}:data.id@@'
        if oud:
            if not body:
                raise ApiFout('Er is niets gewijzigd.')
            n = _controle(reqs, ctl, 'regel', st, oud['id'])
            reqs.append({'m': 'PATCH', 'p': '/api/v2/firewall/rule', 'als': n, 'b': {**body, 'id': f'@@{n}:data.id@@'}})
            wat = f"firewallregel '{naam}' gewijzigd ({', '.join(k for k in body)})"
        else:
            reqs.append({'m': 'POST', 'p': '/api/v2/firewall/rule', 'b': body})
            wat = (f"firewallregel '{naam}' aangemaakt op {body['interface'][0]} ({body['type']} {body['protocol'] or 'any'} "
                   f"{body['source']} -> {body['destination']}{' poort ' + str(body['destination_port']) if body.get('destination_port') else ''})")
        toepassen = '/api/v2/firewall/apply'
    elif soort == 'regel.weg':
        for i in sorted({int(i) for i in items}, reverse=True)[:100]:   # van achter naar voren: pfSense nummert opnieuw
            reqs.append({'m': 'DELETE', 'p': _precies('regel', st, i)})
        wat = f"{len(reqs)} firewallregel(s) verwijderd ({', '.join(str(x) for x in (b.get('labels') or items)[:8])})"
        toepassen = '/api/v2/firewall/apply'
    elif soort == 'vpn.nieuw':
        naam = str(b.get('name') or '').strip().lower()   # pfSense let op hoofdletters bij het inloggen: altijd kleine letters
        if not re.fullmatch(r'[A-Za-z0-9._-]{2,32}', naam):
            raise ApiFout('Gebruikersnaam: 2-32 tekens, letters, cijfers, punt, streepje of underscore.')
        if any(str(u.get('name')).lower() == naam for u in st.get('users') or []):
            raise ApiFout(f'Gebruiker {naam} bestaat al op deze pfSense.')
        _sterk(b.get('password'))
        ca = _ca_kiezen(st, b.get('caref'), b.get('serverId'))
        reqs.append({'m': 'POST', 'p': '/api/v2/system/certificate/generate', 'b': _cert_body(naam, ca, b.get('days'))})
        reqs.append({'m': 'POST', 'p': '/api/v2/user', 'als': 0, 'b': {'name': naam, 'password': b['password'], 'descr': str(b.get('descr') or '')[:120],
                                                                        'cert': ['@@0:data.refid@@']}})
        wat = f"OpenVPN-gebruiker {naam} met eigen certificaat aangemaakt (CA {ca.get('descr') or ca.get('cn') or ca['refid']})"
    elif soort in ('cert.vernieuw', 'cert.nieuw'):
        # vernieuwen: eerst de renew-functie van de REST API; ontbreekt die (of soort cert.nieuw), dan een nieuw certificaat
        # met dezelfde naam bij dezelfde CA aanmaken en aan de gebruiker hangen (het oude valt daarmee weg bij de gebruiker).
        per = {str(u['id']): u for u in st.get('users') or []}
        nieuw = soort == 'cert.nieuw' or fw.get('noRenew')
        for x in items[:50]:
            u = per.get(str(x.get('userId')))
            if not u:
                raise ApiFout('Gebruiker niet gevonden; ververs eerst.')
            oud = next((c for c in u.get('certs') or [] if c['refid'] == x.get('refid')), None) or (u.get('certs') or [None])[0]
            if nieuw or not oud:
                ca = _ca_kiezen(st, (oud or {}).get('caref'), b.get('serverId'))
                i = len(reqs)
                reqs.append({'m': 'POST', 'p': '/api/v2/system/certificate/generate', 'b': _cert_body(u['name'], ca, b.get('days'))})
                andere = [r for r in u.get('certrefs') or [] if oud and r != oud['refid'] and r]
                reqs.append({'m': 'PATCH', 'p': '/api/v2/user', 'als': i, 'b': {'id': int(u['id']), 'cert': andere + [f'@@{i}:data.refid@@']}})
            else:
                reqs.append({'m': 'POST', 'p': '/api/v2/system/certificate/renew', 'b': {'certref': oud['refid'], 'reusekey': False}})
        wat = f"certificaat {'opnieuw gemaakt' if nieuw else 'vernieuwd'} voor {', '.join(str(x) for x in (b.get('labels') or [x.get('userId') for x in items])[:10])}"
    elif soort == 'vpn.weg':
        # Op naam en refid (uniek), nooit op id: dat is alleen de plek in de lijst en schuift op na elke verwijdering.
        alleen = b.get('alleen') == 'cert'
        weg = [_uit_stand(st, 'gebruiker', i) for i in dict.fromkeys(str(x) for x in items[:50])]
        if any(u.get('scope') == 'system' or u.get('name') == 'admin' for u in weg):
            raise ApiFout('Het beheeraccount van de pfSense kan niet worden verwijderd.')
        namen = {u['name'] for u in weg}
        delen = {r for u in st.get('users') or [] if u['name'] not in namen for r in u.get('certrefs') or []}   # ook bij een ander in gebruik
        soorten = {x['refid']: x.get('type') for x in st.get('certs') or []}
        al = set()
        for u in weg:
            if alleen:
                if not any(u.get('certrefs') or []):
                    raise ApiFout(f"{u['name']} heeft geen certificaat.")
                n = _controle(reqs, ctl, 'gebruiker', st, u['id'])
                reqs.append({'m': 'PATCH', 'p': '/api/v2/user', 'als': n, 'b': {'id': f'@@{n}:data.id@@', 'cert': []}})
            else:
                reqs.append({'m': 'DELETE', 'p': f"/api/v2/users?name={quote(u['name'], safe='')}&limit=1"})
            stap = len(reqs) - 1
            for r in u.get('certrefs') or []:
                if r and r not in delen and r not in al and r in soorten and soorten[r] != 'server':
                    al.add(r)
                    reqs.append({'m': 'DELETE', 'als': stap, 'p': f"/api/v2/system/certificates?refid={quote(str(r), safe='')}&limit=1"})
        wat = f"{'certificaat' if alleen else 'VPN-gebruiker met certificaat'} verwijderd: {', '.join(u['name'] for u in weg[:10])}"
    elif soort == 'cert.weg':
        per = {x['refid']: x for x in st.get('certs') or []}
        bezet = {r for u in st.get('users') or [] for r in u.get('certrefs') or []}
        for r in dict.fromkeys(str(x) for x in items[:100]):
            if r not in per or r in bezet or per[r].get('type') == 'server':
                raise ApiFout('Dit certificaat is niet (meer) los te verwijderen; ververs eerst.')
            reqs.append({'m': 'DELETE', 'p': f"/api/v2/system/certificates?refid={quote(r, safe='')}&limit=1"})
        wat = f"{len(reqs)} los(se) gebruikerscertificaat/-certificaten verwijderd ({', '.join(str(x) for x in (b.get('labels') or items)[:8])})"
    elif soort == 'herstart':
        reqs.append({'m': 'POST', 'p': '/api/v2/diagnostics/reboot', 'b': {}})
        wat = 'de pfSense herstart'
    else:
        raise ApiFout('Onbekende actie.')
    if not reqs:
        raise ApiFout('Kies minstens een onderdeel.')
    n_schrijf = len(reqs)
    if toepassen:
        reqs.append({'m': 'POST', 'p': toepassen, 'b': {}})
    sl = [k for k in NA.get(soort, ()) if k not in set(fw.get('missing') or [])]
    reqs += [{'m': 'GET', 'p': LEES[k]} for k in sl]
    wie = _wie(c)
    label = f"pfSense '{fw['name']}' van {fw['companyName']}"

    def na(job):
        res = job['result'].get('results') or []
        fout, leeg = [], set()
        n_doen = n_schrijf - len(ctl) - len(plekctl)
        renew404 = soort == 'cert.vernieuw' and any(r.get('s') == 404 and q['p'].endswith('/renew') for r, q in zip(res, reqs))
        if renew404:   # deze REST API kent vernieuwen niet: onthouden en meteen een nieuw certificaat maken
            _zet_fw(fw['id'], noRenew=True)
            b2 = {**b, 'soort': 'cert.nieuw'}
            job['uitkomst'] = {'next': pf_actie(c, b2)['job'], 'ok': 0, 'failed': []}
            return
        for nr, (q, r) in enumerate(zip(reqs[:n_schrijf], res[:n_schrijf])):
            if nr in plekctl or q.get('als') in leeg:
                continue
            if r.get('e') == 'overgeslagen' and q['m'] == 'DELETE':
                leeg.add(nr)   # de stap ervoor mislukte en is al gemeld
                continue
            if nr in ctl or (q['m'] == 'DELETE' and q['p'].startswith(('/api/v2/firewall/', '/api/v2/users?', '/api/v2/system/certificates?'))):
                try:
                    d = _data(r)
                except ApiFout as e:
                    fout.append(str(e))
                    leeg.add(nr)
                    continue
                if d == 404:
                    fout.append(f"deze functie ontbreekt in de REST API van deze pfSense ({q['p'].split('?')[0]})")
                    leeg.add(nr)
                elif not d and '/certificates?' in q['p']:
                    pass   # was al weg
                elif not d and q['p'].startswith('/api/v2/users?'):
                    fout.append('de gebruiker staat niet meer zo op de pfSense en is daarom niet aangepast; de lijst is nu ververst')
                    leeg.add(nr)
                elif not d:
                    fout.append('de regel is intussen in pfSense zelf gewijzigd of verplaatst en daarom niet aangepast; de lijst is nu ververst, probeer het opnieuw')
                    leeg.add(nr)
                continue
            if r.get('e') == 'overgeslagen':
                fout.append('overgeslagen omdat de stap ervoor mislukte')
                continue
            try:
                if _data(r) == 404:
                    fout.append(f"deze functie ontbreekt in de REST API van deze pfSense ({q['p'].split('?')[0]})")
            except ApiFout as e:
                fout.append(str(e))
        if toepassen and len(res) > n_schrijf:
            try:
                _data(res[n_schrijf])
            except ApiFout as e:
                fout.append(f'toepassen: {e}')
        if sl:
            _verwerk_lees(fw, sl, {'results': res[n_schrijf + (1 if toepassen else 0):], 'server': job['result'].get('server')})
        n_fout = len(fout)
        for nr in plekctl:
            try:
                goed = bool(_data(res[nr])) if nr < len(res) else False
            except ApiFout:
                goed = False
            if not goed and not n_fout:
                fout.append('de gekozen plek in de lijst is intussen verschoven; controleer de volgorde')
        job['uitkomst'] = {'ok': n_doen - len([f for f in fout[:n_fout] if not f.startswith('toepassen')]), 'failed': fout[:10]}
        if soort == 'vpn.nieuw' and isinstance(b.get('pakket'), dict) and not fout:
            # D5: het VPN-pakket meteen als vervolgstap in de backend (gaat ook door als je intussen van firewall of tabblad wisselt)
            pk = b['pakket']
            try:
                job['uitkomst']['next'] = vpn_config(c, {'id': fw['id'], 'userName': str(b.get('name') or '').strip().lower(), 'host': pk.get('host'),
                                                         'serverId': b.get('serverId'), 'soorten': pk.get('soorten')})
            except ApiFout as e:
                job['uitkomst']['failed'] = [f'VPN-pakket maken: {e}'[:300]]
        log.info('%s: %s door %s (%d gelukt, %d fout)', label, wat, wie or '?', job['uitkomst']['ok'], len(fout))
        if n_fout and n_fout >= n_doen:
            raise ApiFout(fout[0])
    jid = _job(fw, soort, reqs, wie=wie, na=na)
    c.L(f"{label}: {wat} (via Datto op {fw.get('deviceName')}).")
    return {'job': jid}


_POORT = re.compile(r'^\d{1,5}(:\d{1,5})?$|^[A-Za-z_][A-Za-z0-9_]{0,31}$')
_NAAM = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,31}$')


def _poort(x, leeg: bool = False) -> str | None:
    """Nummer, reeks (8000:8010 of 8000-8010) of alias. leeg = niets/any mag (alle poorten)."""
    t = re.sub(r'^(\d+)\s*[-:]\s*(\d+)$', r'\1:\2', str(x if x is not None else '').strip())
    if leeg and t.lower() in ('', 'any', '*'):
        return None
    if not _POORT.match(t) or any(not 1 <= int(n) <= 65535 for n in t.split(':') if n.isdigit()):
        raise ApiFout(f"Poort '{t}': een nummer (443), een reeks (8000:8010) of een alias.")
    if ':' in t and int(t.split(':')[0]) > int(t.split(':')[1]):
        raise ApiFout(f"Poortreeks '{t}': het eerste nummer moet het laagste zijn.")
    return t


def _filteradres(x, st: dict, wat: str) -> str:
    """Adres zoals de REST API het kent: any, IP, netwerk, alias, interface (lan = heel het netwerk, lan:ip = alleen het adres), (self);
    met ! ervoor = alles behalve."""
    t = str(x or 'any').strip() or 'any'
    kaal = t[1:].strip() if t.startswith('!') else t
    if kaal.lower() in ('any', '*', 'alle'):
        if t.startswith('!'):
            raise ApiFout(f"{wat}: '!' kan niet samen met any.")
        return 'any'
    if kaal in ('(self)', 'l2tp', 'pppoe'):
        return t
    ifs = {str(i.get('id')) for i in st.get('interfaces') or []}
    if kaal.removesuffix(':ip') in ifs:
        return ('!' if t.startswith('!') else '') + kaal
    try:
        kaal = str(ipaddress.ip_network(kaal, strict=False)) if '/' in kaal else str(ipaddress.ip_address(kaal))
    except ValueError:
        if not _NAAM.match(kaal):
            raise ApiFout(f"{wat} '{x}': any, een IP-adres, een netwerk (192.168.1.0/24), een alias of een interface.") from None
    return ('!' if t.startswith('!') else '') + kaal


def _uit_stand(st: dict, soort: str, i) -> dict:
    r = next((x for x in st.get({'regel': 'rules', 'gebruiker': 'users'}.get(soort, 'nat')) or [] if str(x.get('id')) == str(i)), None)
    if not r and soort == 'gebruiker':
        raise ApiFout('Deze gebruiker staat niet meer in de lijst; ververs eerst.')
    if not r:
        raise ApiFout('Deze regel staat niet meer in de lijst; ververs eerst.')
    return r


def _precies(soort: str, st: dict, i) -> str:
    """Zoekpad dat precies een regel aanwijst. Het id is alleen de plek in de lijst: wijzigt iemand intussen iets in pfSense zelf, dan wijst
    hetzelfde id naar een andere regel. Daarom moet ook het kenmerk kloppen (tracker, bij NAT het doel en de poort); anders geen treffer."""
    r = _uit_stand(st, soort, i)
    w = lambda v: quote(str(v if v not in (None, '') else 'null'), safe='')  # noqa: E731
    if soort == 'gebruiker':
        return f"/api/v2/users?name={w(r.get('name'))}&limit=1"
    if soort == 'regel':
        return f"/api/v2/firewall/rules?id={int(r['id'])}&tracker={w(r.get('tracker'))}&limit=1"
    return f"/api/v2/firewall/nat/port_forwards?id={int(r['id'])}&target={w(r.get('target'))}&destination_port={w(r.get('port'))}&limit=1"


def _controle(reqs: list, ctl: set, soort: str, st: dict, i) -> int:
    reqs.append({'m': 'GET', 'p': _precies(soort, st, i)})
    ctl.add(len(reqs) - 1)
    return len(reqs) - 1


def _plek(st: dict, oud: dict | None, iface: str, plek: str) -> int | None:
    """Regel (id) waarvan de nieuwe plek wordt overgenomen; None = plek niet wijzigen (nieuw: onderaan). pfSense haalt de regel eerst weg
    en zet hem dan op 'placement': schuift hij omlaag, dan is dat een plek lager dan de regel waar hij boven moet komen."""
    if not plek or (plek == 'onder' and not oud):
        return None
    alle = sorted(int(r['id']) for r in st.get('rules') or [])
    zelfde = sorted(int(r['id']) for r in st.get('rules') or [] if r.get('iface') == iface and not r.get('floating') and not (oud and r['id'] == oud['id']))
    if not zelfde:
        return None
    if plek == 'onder':
        voor = zelfde[-1] + 1
    elif plek == 'boven':
        voor = zelfde[0]
    else:
        voor = int(_uit_stand(st, 'regel', plek)['id'])
    if not oud:
        return voor
    nu = int(oud['id'])
    doel = voor - 1 if nu < voor else voor
    return None if doel == nu or doel not in alle else doel


def _regel_body(x: dict, st: dict, oud: dict | None) -> dict:
    """Firewallregel voor de REST API. Bij wijzigen alleen de velden die echt veranderen, zodat geavanceerde opties (gateway, schema,
    limiters) van een bestaande regel blijven staan."""
    soort = str(x.get('type') or 'pass')
    if soort not in ('pass', 'block', 'reject'):
        raise ApiFout('Actie: toestaan, blokkeren of weigeren.')
    iface = str(x.get('iface') or '').strip()
    if not oud or (not oud.get('floating') and iface != str(oud.get('iface'))):
        if not iface or (st.get('interfaces') and not any(str(i.get('id')) == iface for i in st['interfaces']) and iface not in {r.get('iface') for r in st.get('rules') or []}):
            raise ApiFout(f"Interface '{iface}' bestaat niet op deze pfSense.")
    ipv = str(x.get('ipv') or 'inet')
    if ipv not in ('inet', 'inet6', 'inet46'):
        raise ApiFout('IP-versie: IPv4, IPv6 of beide.')
    proto = str(x.get('proto') or 'any').lower()
    if proto not in ('any', 'tcp', 'udp', 'tcp/udp', 'icmp', 'esp', 'ah', 'gre', 'ipv6', 'igmp', 'pim', 'ospf', 'carp', 'pfsync'):
        raise ApiFout(f"Protocol '{proto}' kan niet.")
    poorten = proto in ('tcp', 'udp', 'tcp/udp')
    bron, doel = _filteradres(x.get('src'), st, 'Bron'), _filteradres(x.get('dst'), st, 'Bestemming')
    for a in (bron, doel):
        try:
            v = ipaddress.ip_network(a.lstrip('!'), strict=False).version
        except ValueError:
            continue
        if ipv == 'inet46' or (v == 6) != (ipv == 'inet6'):
            raise ApiFout(f"{a} past niet bij de gekozen IP-versie.")
    nieuw = {'type': soort, 'interface': [iface], 'ipprotocol': ipv, 'protocol': None if proto == 'any' else proto, 'source': bron, 'destination': doel,
             'descr': re.sub(r'[\r\n]+', ' ', str(x.get('descr') or '')).strip()[:200], 'disabled': bool(x.get('disabled')), 'log': bool(x.get('log'))}
    if poorten:
        nieuw.update(source_port=_poort(x.get('srcPort'), leeg=True), destination_port=_poort(x.get('dstPort'), leeg=True))
    if not oud:
        for k, v in (('gateway', x.get('gw')), ('sched', x.get('sched'))):   # bij kopieren op dezelfde firewall
            if v and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(v)):
                nieuw[k] = str(v)
        return nieuw
    was = {'type': oud.get('type'), 'interface': [oud.get('iface')], 'ipprotocol': oud.get('ipv') or 'inet', 'protocol': None if oud.get('proto') in (None, '', 'any') else oud['proto'],
           'source': oud.get('src'), 'destination': oud.get('dst'), 'descr': oud.get('descr') or '', 'disabled': bool(oud.get('disabled')), 'log': bool(oud.get('log')),
           'source_port': str(oud['srcPort']) if oud.get('srcPort') else None, 'destination_port': str(oud['dstPort']) if oud.get('dstPort') else None}
    if oud.get('floating'):
        nieuw.pop('interface')
    anders = {k: v for k, v in nieuw.items() if v != was[k]}
    if 'protocol' in anders and poorten:   # van bijv. any naar tcp: poorten altijd meesturen
        anders.update(source_port=nieuw['source_port'], destination_port=nieuw['destination_port'])
    return anders


def _lokale_reeks(body: dict) -> str:
    """Interne poorten van een port forward: bij extern 5000:5010 naar 6000 is dat 6000:6010 (voor de firewallregel)."""
    van, _, tot = body['destination_port'].partition(':')
    if not tot or not body['local_port'].isdigit():
        return body['local_port']
    return f"{body['local_port']}:{int(body['local_port']) + int(tot) - int(van)}"


def _nat_body(x: dict, st: dict) -> dict:
    iface = str(x.get('iface') or 'wan')
    if st.get('interfaces') and not any(str(i.get('id')) == iface for i in st['interfaces']):
        raise ApiFout(f'Interface {iface} bestaat niet op deze pfSense.')
    proto = str(x.get('proto') or 'tcp').lower()
    if proto not in ('tcp', 'udp', 'tcp/udp', 'icmp', 'any'):
        raise ApiFout('Protocol: tcp, udp of tcp/udp.')
    if proto not in ('tcp', 'udp', 'tcp/udp'):
        raise ApiFout('Port forwards met dit protocol wijzig je in pfSense zelf.')
    poort = _poort(x.get('port'))
    lpoort = _poort(x.get('localPort') or poort)
    if lpoort.split(':')[0].isdigit():   # bij een reeks wil pfSense alleen het eerste nummer
        lpoort = lpoort.split(':')[0]
    doel = str(x.get('target') or '').strip()
    try:
        ipaddress.ip_address(doel)
    except ValueError:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,31}', doel):
            raise ApiFout(f"'{doel}' is geen geldig intern IP-adres of alias.") from None
    bron = _filteradres(x.get('src'), st, 'Bron')
    return {'interface': iface, 'ipprotocol': 'inet', 'protocol': proto, 'source': bron, 'destination': str(x.get('dst') or '').strip() or f'{iface}:ip',
            'destination_port': poort, 'target': doel, 'local_port': lpoort, 'descr': str(x.get('descr') or '').strip()[:120] or f'{proto} {poort} naar {doel}',
            'disabled': bool(x.get('disabled'))}


def _ca_kiezen(st: dict, caref=None, server_id=None) -> dict:
    cas = st.get('cas') or []
    if not cas:
        raise ApiFout('Er zijn nog geen certificaatautoriteiten bekend van deze pfSense. Kies Vernieuwen en probeer het daarna opnieuw.')
    if caref:
        ca = next((x for x in cas if x['refid'] == caref), None)
        if ca:
            return ca
    srv = [x for x in st.get('ovpnServers') or [] if not x.get('disabled') and (server_id is None or str(x['id']) == str(server_id))]
    ca = next((x for s_ in srv for x in cas if x['refid'] == s_.get('caref')), None)
    return ca or cas[0]


def _cert_body(naam: str, ca: dict, dagen=None) -> dict:
    d = int(dagen or CERT_DAGEN)
    if not 1 <= d <= 3650:
        raise ApiFout('Looptijd: 1 tot 3650 dagen.')
    return {'descr': naam, 'caref': ca['refid'], 'keytype': 'RSA', 'keylen': 2048, 'digest_alg': 'sha256', 'lifetime': d,
            'dn_commonname': naam, 'type': 'user'}


# ---------------------------------------------------------------- OpenVPN-pakket voor een gebruiker (.ovpn met alles erin)
def _ovpn(srv_ruw: dict, ca_pem: bytes, crt_pem: bytes, key_pem: bytes, host: str, auth_user: bool, server_cn: str = '') -> str:
    proto = str(_v(srv_ruw, 'protocol', standaard='UDP4')).lower()
    tcp = proto.startswith('tcp')
    proto = ('tcp4-client' if '4' in proto else 'tcp6-client' if '6' in proto else 'tcp-client') if tcp else (proto if proto in ('udp4', 'udp6', 'udp') else 'udp4')
    ciphers = _v(srv_ruw, 'data_ciphers', standaard=['AES-256-GCM', 'AES-128-GCM', 'CHACHA20-POLY1305'])
    if isinstance(ciphers, str):
        ciphers = [x for x in re.split(r'[,:\s]+', ciphers) if x]
    r = ['dev ' + str(_v(srv_ruw, 'dev_mode', standaard='tun')), 'persist-tun', 'persist-key', f"data-ciphers {':'.join(ciphers)}",
         f"data-ciphers-fallback {_v(srv_ruw, 'data_ciphers_fallback', standaard='AES-256-CBC')}", f"auth {_v(srv_ruw, 'digest', standaard='SHA256')}",
         'tls-client', 'client', 'resolv-retry infinite', f"remote {host} {_v(srv_ruw, 'local_port', standaard='1194')} {proto}", 'nobind',
         'verb 3']
    if server_cn and '"' not in server_cn:
        r.append(f'verify-x509-name "{server_cn}" name')   # zoals de export van pfSense: alleen deze server vertrouwen
    if auth_user:
        r.append('auth-user-pass')
    r.append('remote-cert-tls server')
    if not tcp:
        r.append('explicit-exit-notify')
    r += ['<ca>', ca_pem.decode().strip(), '</ca>', '<cert>', crt_pem.decode().strip(), '</cert>', '<key>', key_pem.decode().strip(), '</key>']
    tls = _v(srv_ruw, 'tls')
    if tls:
        t = str(tls).strip()
        if 'BEGIN OpenVPN' not in t:
            try:
                t = base64.b64decode(t).decode().strip()
            except ValueError:
                t = ''
        if t:
            soort = 'tls-crypt' if str(_v(srv_ruw, 'tls_type', standaard='auth')).lower() == 'crypt' else 'tls-auth'
            if soort == 'tls-auth':
                r.append('key-direction 1')
            r += [f'<{soort}>', t, f'</{soort}>']
    return '\n'.join(r) + '\n'


def _config_geheimen(r) -> dict:
    """Uit config.xml: private sleutels per certificaat-refid en TLS-sleutels per OpenVPN-server (vpnid). Nooit een fout."""
    uit = {'prv': {}, 'tls': {}}
    try:
        import xml.etree.ElementTree as ET
        d = _data(r) if r else None
        tekst = (d or {}).get('output') if isinstance(d, dict) else None
        if not tekst:
            return uit
        root = ET.fromstring(tekst)
        for c in root.iter('cert'):
            if c.findtext('refid') and c.findtext('prv'):
                uit['prv'][c.findtext('refid')] = c.findtext('prv').strip()
        for o in root.iter('openvpn-server'):
            if o.findtext('vpnid') and o.findtext('tls'):
                uit['tls'][o.findtext('vpnid').strip()] = o.findtext('tls').strip()
    except Exception as e:  # noqa: BLE001
        log.info('pfSense config.xml lezen voor VPN-pakket: %s', e)
    return uit


VPN_SOORTEN = ('exe', 'inline', 'windows', 'viscosity')


def _vpn_bestand(map_: Path, basis: str, soort: str, tekst: str, titel: str, gebruiker: str = '') -> Path:
    """Een bestand per soort. Windows met CRLF, de rest met LF (ook als de app zelf op Windows draait)."""
    if soort == 'exe':
        return vpninstaller.maak(map_ / f'{basis}-installer.exe', basis, tekst, titel, gebruiker)
    if soort == 'viscosity':   # bundel zoals de pfSense-export: map <naam>.visc met config.conf, in een zip
        kop = f'#viscosity startonopen false\n#viscosity dhcp true\n#viscosity dnssupport true\n#viscosity name {titel}\n'
        doel = map_ / f'{basis}-viscosity.visc.zip'
        with zipfile.ZipFile(doel, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(f'{basis}.visc/config.conf', kop + tekst)
        return doel
    doel = map_ / f'{basis}-{soort}.ovpn'
    doel.write_bytes((tekst.replace('\n', '\r\n') if soort == 'windows' else tekst).encode('utf-8'))
    return doel


_PAKKET: dict = {}   # job-id -> {bestandsnaam: pad}; alleen zelf gemaakte bestanden zijn te verplaatsen of aan te wijzen


def _pakket(b: dict) -> Path:
    p = (_PAKKET.get(str(b.get('job'))) or {}).get(str(b.get('file')))
    if not p or not p.is_file():
        raise ApiFout('Dit VPN-bestand staat niet meer op de oude plek. Maak het pakket opnieuw.')
    return p


@api('pf.vpn.opslaan')
def pf_vpn_opslaan(c: Ctx, b: dict) -> dict:
    """{job, file}: venster 'Opslaan als'; het bestand verhuist van Downloads naar de gekozen plek (de private sleutel staat zo maar op een plek)."""
    p = _pakket(b)
    try:
        import webview
        w = webview.windows[0] if webview.windows else None
    except Exception:  # noqa: BLE001
        w = None
    if not w:
        raise ApiFout(f'Opslaan als kan hier niet; het bestand staat in {p.parent}.')
    soort = getattr(getattr(webview, 'FileDialog', None), 'SAVE', None) or webview.SAVE_DIALOG
    types = ('Viscosity bundel (*.zip)',) if p.suffix == '.zip' else ('Windows installer (*.exe)',) if p.suffix == '.exe' else ('OpenVPN configuratie (*.ovpn)', 'Alle bestanden (*.*)')
    naar = w.create_file_dialog(soort, directory=str(p.parent), save_filename=p.name, file_types=types)
    naar = naar[0] if isinstance(naar, (list, tuple)) and naar else naar
    if not naar:
        return {'cancelled': True, 'path': str(p.parent)}
    doel = Path(naar)
    if not doel.suffix:
        doel = doel.with_suffix(p.suffix)
    if doel.resolve() != p.resolve():
        try:
            shutil.move(str(p), str(doel))
        except OSError as e:
            raise ApiFout(f'Opslaan op die plek lukte niet: {e}') from e
        _PAKKET[str(b['job'])][str(b['file'])] = doel
    return {'path': str(doel.parent), 'name': doel.name}


@api('pf.vpn.tonen')
def pf_vpn_tonen(c: Ctx, b: dict) -> dict:
    """{job, file}: het VPN-bestand aanwijzen in Verkenner of Finder."""
    p = _pakket(b)
    if sys.platform == 'darwin':
        subprocess.Popen(['/usr/bin/open', '-R', str(p)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys.platform == 'win32':
        subprocess.Popen(f'explorer.exe /select,"{p}"', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return {}


@api('pf.vpn.export')
def pf_vpn_export(c: Ctx, b: dict) -> dict:
    """{id, userId of userName, refid?, serverId?, host, soorten: [exe|inline|windows|viscosity]}: OpenVPN-configuratie met CA, certificaat,
    sleutel en TLS-sleutel naar Downloads. 'exe' = Windows-installer met OpenVPN erin (vpninstaller.py; de REST API kan dat niet zelf),
    'inline' = los .ovpn-bestand (Mac, telefoon) en de tekst om te kopieren."""
    _zet_auth(c)
    return {'job': vpn_config(c, b)}


def vpn_config(c: Ctx, b: dict, mailen=None) -> str:
    """Zie pf.vpn.export. mailen(tekst) (h_vpnmail): de configuratie daaraan geven in plaats van bestanden in Downloads te zetten."""
    fw = _fw(str(b.get('id') or ''))
    st = _stand(fw['id']) or {}
    soorten = [x for x in VPN_SOORTEN if x in (b.get('soorten') or ['windows'])]
    if not soorten:
        raise ApiFout('Kies minstens een soort VPN-bestand.')
    if 'exe' in soorten and not vpninstaller.kan():
        raise ApiFout('Een Windows-installer (.exe) maken kan alleen in de Windows-versie van de app.')
    u = next((x for x in st.get('users') or [] if (x.get('name') == b['userName'] if b.get('userName') else str(x['id']) == str(b.get('userId')))), None)
    if not u:
        raise ApiFout('Gebruiker niet gevonden; ververs eerst.')
    cert = next((x for x in u.get('certs') or [] if x['refid'] == b.get('refid')), None) or next(iter(sorted(u.get('certs') or [], key=lambda x: -(x.get('days') or -99999))), None)
    if not cert:
        raise ApiFout(f"{u['name']} heeft geen certificaat. Maak eerst een certificaat (Certificaat vernieuwen).")
    host = _check_adres(b.get('host') or fw.get('vpnHost') or '')
    if host != fw.get('vpnHost'):
        _zet_fw(fw['id'], vpnHost=host)
    wie = _wie(c)

    def na(job):
        res = job['result'].get('results') or []
        certs, cas, srvs = (_lijst(_data(r)) for r in res[:3])
        crt = next((x for x in certs if _v(x, 'refid') == cert['refid']), None)
        # De REST API geeft geheime velden (prv, tls) standaard niet door; dan uit config.xml (stap 4, versleuteld onderweg).
        cfg = _config_geheimen(res[3] if len(res) > 3 else None)
        if crt is not None and not _pem(_v(crt, 'prv')) and cfg['prv'].get(cert['refid']):
            crt = {**crt, 'prv': cfg['prv'][cert['refid']]}
        if not crt or not _pem(_v(crt, 'prv')):
            raise ApiFout('De private sleutel van dit certificaat staat niet op de pfSense (buiten pfSense gemaakt?). Kies Vernieuwen voor een nieuw certificaat.')
        ca = next((x for x in cas if _v(x, 'refid') == _v(crt, 'caref')), None)
        actief = [x for x in srvs if not _v(x, 'disable', standaard=False)]
        srv = next((x for x in actief if str(_v(x, 'vpnid', 'id')) == str(b.get('serverId'))), None) or \
            next((x for x in actief if _v(x, 'caref') == _v(crt, 'caref')), None) or (actief or [None])[0]
        if not ca or not srv:
            raise ApiFout('Geen passende OpenVPN-server of CA gevonden op deze pfSense.')
        if not _v(srv, 'tls') and cfg['tls'].get(str(_v(srv, 'vpnid', 'id'))):
            srv = {**srv, 'tls': cfg['tls'][str(_v(srv, 'vpnid', 'id'))]}
        tekst = _ovpn(srv, _pem(_v(ca, 'crt')), _pem(_v(crt, 'crt')), _pem(_v(crt, 'prv')), host,
                      'user' in str(_v(srv, 'mode', standaard='server_tls_user')),
                      _cert_info(_v(next((x for x in certs if _v(x, 'refid') == _v(srv, 'certref')), {}), 'crt')).get('cn', ''))
        tekst = f"# Gebruikersnaam: {re.sub(r'[^ -~]', '?', u['name'])} (let op hoofdletters)\n" + tekst
        if mailen:
            mailen(tekst)
            job['uitkomst'] = {}
            return
        map_ = Path.home() / 'Downloads'
        if not map_.is_dir():
            map_ = Path.home()
        veilig = re.sub(r'[^A-Za-z0-9._-]', '-', f"{fw['companyName']}-{u['name']}")[:80].strip('-')
        titel = re.sub(r'[\r\n]+', ' ', f"{fw['companyName']} VPN")
        namen = [_vpn_bestand(map_, veilig, s, tekst, titel, u['name']).name for s in soorten]
        _PAKKET[jid] = {n: map_ / n for n in namen}
        job['uitkomst'] = {'path': str(map_), 'files': namen, 'exportJob': jid, 'user': u['name'], 'valid': cert.get('notAfter')} | ({'inline': tekst} if 'inline' in soorten else {})
        log.info("pfSense '%s': OpenVPN-pakket van %s (%s) geexporteerd door %s", fw['name'], u['name'], ', '.join(soorten), wie or '?')
    jid = _job(fw, 'vpn.export', [{'m': 'GET', 'p': LEES['certs']}, {'m': 'GET', 'p': LEES['cas']}, {'m': 'GET', 'p': LEES['ovpncfg']},
                                  {'m': 'POST', 'p': '/api/v2/diagnostics/command_prompt', 'b': {'command': 'cat /conf/config.xml'}}], wie=wie, na=na)
    if not mailen:
        c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: OpenVPN-pakket voor {u['name']} ({', '.join(soorten)}) wordt gemaakt.")
    return jid


def _sterk(pw) -> None:
    pw = str(pw or '')
    if len(pw) < 12 or not re.search(r'[A-Z]', pw) or not re.search(r'[a-z]', pw) or not re.search(r'\d', pw):
        raise ApiFout('Wachtwoord: minimaal 12 tekens met hoofdletter, kleine letter en cijfer.')


# ---------------------------------------------------------------- configuratieback-ups
def _backup_job(fw: dict, wie: str = 'automatisch') -> str:
    def na(job):
        r = (job['result'].get('results') or [None])[0]
        d = _data(r)
        if d == 404:
            raise ApiFout('Deze pfSense kent /api/v2/diagnostics/command_prompt niet (REST API v2 bijwerken).')
        xml = str((d or {}).get('output') if isinstance(d, dict) else d or '')
        if '<pfsense' not in xml[:500]:
            raise ApiFout('De pfSense gaf geen geldige configuratie terug.')
        h = hashlib.sha256(xml.encode()).hexdigest()
        oud = _fw(fw['id'], True)
        nu = datetime.now()
        if oud.get('backupHash') == h:
            _zet_fw(fw['id'], lastBackup=nu.strftime('%d-%m-%Y %H:%M'), lastBackupTs=time.time())
            job['uitkomst'] = {'changed': False}
            return
        naam = f"config-{nu.strftime('%Y%m%d-%H%M')}.xml"
        _schrijf_bestand(f"{MAP}/{fw['id']}/backups/{naam}.bin", gzip.compress(xml.encode()))
        _zet_fw(fw['id'], lastBackup=nu.strftime('%d-%m-%Y %H:%M'), lastBackupTs=time.time(), backupHash=h,
                backupChanged=nu.strftime('%d-%m-%Y %H:%M') if oud.get('backupHash') else oud.get('backupChanged'))
        if oud.get('backupHash'):
            log.info("pfSense '%s' van %s: configuratie gewijzigd sinds de vorige back-up (%s)", fw['name'], fw['companyName'], naam)
        job['uitkomst'] = {'changed': bool(oud.get('backupHash')), 'name': naam}
    return _job(fw, 'backup', [{'m': 'POST', 'p': '/api/v2/diagnostics/command_prompt', 'b': {'command': 'cat /conf/config.xml'}}], wie=wie, na=na)


@api('pf.backup')
def pf_backup(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    fw = _fw(str(b.get('id') or ''))
    if fw.get('state') != 'gekoppeld':
        raise ApiFout('Deze firewall is nog niet gekoppeld.')
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: configuratieback-up gestart.")
    return {'job': _backup_job(fw, _wie(c))}


@api('pf.backups')
def pf_backups(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    fw = _fw(str(b.get('id') or ''))
    g, site = _sp()
    try:
        r = g.get(f"/sites/{site}/drive/root:/{quote(f'{MAP}/{fw['id']}/backups')}:/children?$select=name,size,createdDateTime,createdBy&$top=200")
    except ApiFout as e:
        if e.status == 404:
            return {'items': []}
        raise
    items = [{'name': x['name'][:-4], 'size': x.get('size'), 'at': x.get('createdDateTime'), 'by': ((x.get('createdBy') or {}).get('user') or {}).get('displayName')}
             for x in r.get('value') or [] if x['name'].endswith('.bin')]
    return {'items': sorted(items, key=lambda x: x['name'], reverse=True)}


@api('pf.backup.download')
def pf_backup_download(c: Ctx, b: dict) -> dict:
    """{id, name}: back-up ontsleutelen naar Downloads (bevat wachtwoord-hashes en VPN-sleutels: alleen de directie)."""
    _zet_auth(c)
    _eis_directie(c)
    fw = _fw(str(b.get('id') or ''))
    naam = str(b.get('name') or '')
    if not re.fullmatch(r'config-\d{8}-\d{4}\.xml', naam):
        raise ApiFout('Ongeldige naam.')
    data = _lees_bestand(f"{MAP}/{fw['id']}/backups/{naam}.bin")
    if not data:
        raise ApiFout('Deze back-up bestaat niet meer.')
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    veilig = re.sub(r'[^A-Za-z0-9 ._-]', '', f"{fw['companyName']} {fw['name']}")[:60].strip() or 'pfsense'
    doel = map_ / f'{veilig} {naam}'
    doel.write_bytes(gzip.decompress(data))
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: back-up {naam} opgeslagen in Downloads.")
    return {'path': str(doel), 'name': doel.name}


_BEWAKER: dict = {}


_STAAT: dict = {}


def start(staat) -> None:
    """Na inloggen of bij het openen van het scherm: dagelijkse back-up en uitlezen (alleen als er firewalls zijn)."""
    _STAAT['staat'] = staat
    if _instellingen().get('firewalls'):
        _backup_bewaker_start()
        _updates()._lus_start()


def _backup_bewaker_start() -> None:
    """Een keer per uur kijken welke gekoppelde firewalls langer dan een dag geen back-up hebben (gedeeld tijdstip, vers gelezen)."""
    if _BEWAKER.get('t'):
        return

    def lus() -> None:
        from .clients import achtergrond
        time.sleep(90)
        while True:
            try:
                with achtergrond():
                    for fw in _instellingen(True).get('firewalls') or []:
                        if fw.get('state') == 'gekoppeld' and time.time() - float(fw.get('lastBackupTs') or 0) > BACKUP_ELKE \
                                and time.time() - float(fw.get('backupTry') or 0) > 6 * 3600:
                            _zet_fw(fw['id'], backupTry=time.time())   # andere apps van collega's slaan hem dan over
                            _backup_job(fw)
                            time.sleep(30)
                        # v2.129.0: een keer per dag uitlezen, zodat de netwerkdocumentatie in IT Glue actueel blijft zonder dat iemand het scherm opent
                        if fw.get('state') == 'gekoppeld' and time.time() - float(fw.get('readTry') or 0) > BACKUP_ELKE \
                                and time.time() - ((_stand(fw['id']) or {}).get('ts') or 0) > BACKUP_ELKE:
                            _zet_fw(fw['id'], readTry=time.time())
                            _ververs(fw)
                            time.sleep(30)
            except Exception as e:  # noqa: BLE001
                log.info('pfSense-back-upbewaker: %s', e)
            time.sleep(3600)
    _BEWAKER['t'] = threading.Thread(target=lus, daemon=True, name='pf-backup')
    _BEWAKER['t'].start()


def vergeet() -> None:
    """Afmelden: standen (klantgegevens) uit het geheugen."""
    _STAND.clear()
    _CACHE.clear()
    _LADEN.clear()
    _DOCSTAND.clear()
    _STAAT.clear()


# ---------------------------------------------------------------- documentatie (IT Glue)
_DOCSTAND: dict = {}
_DOCDELEN = ('version', 'platform', 'interfaces', 'gateways', 'dhcp', 'nat', 'ovpnServers', 'users', 'vpn')
_DOCNIET = {'status', 'sub', 'delay', 'loss', 'days', 'media', 'inErr', 'outErr', 'inBytes', 'outBytes', 'conns', 'state', 'child'}   # wisselt vanzelf


def _docafdruk(st: dict) -> str:
    def kaal(x):
        if isinstance(x, dict):
            return {k: kaal(v) for k, v in x.items() if k not in _DOCNIET}
        return [kaal(v) for v in x] if isinstance(x, list) else x
    d = {k: kaal(st.get(k)) for k in _DOCDELEN}
    for srv in (d.get('vpn') or {}).get('openvpn') or []:
        srv.pop('users', None)   # wie er nu verbonden is
    return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _doc_na_lezen(fw: dict, st: dict) -> None:
    """v2.129.0: is er op de pfSense iets veranderd dat in de netwerkdocumentatie staat, dan werkt de app dat document bij. Alleen bij
    klanten die in IT Glue al netwerkdocumentatie hebben; de app maakt het niet aan om alleen een pfSense. Afdruk gedeeld (docHash)."""
    try:
        afdruk = _docafdruk(st)
        if not _STAAT.get('staat') or (_DOCSTAND.get(fw['id']) or fw.get('docHash')) == afdruk:
            return
        _DOCSTAND[fw['id']] = afdruk
        from .h_docitglue import bijwerken_als_bestaat

        def klaar(gelukt: bool) -> None:
            if gelukt:
                _zet_fw(fw['id'], docHash=afdruk, docAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
            else:
                _DOCSTAND.pop(fw['id'], None)
        bijwerken_als_bestaat(Ctx(_STAAT['staat'], 'doc.auto'), fw.get('companyName') or '', 'netwerk', klaar)
    except Exception as e:  # noqa: BLE001
        log.info('pfSense-documentatie na lezen (%s): %s', fw.get('name'), e)


def voor_documentatie(company_id, naam: str = '') -> list[dict]:
    """Laatste stand van de pfSense(s) van een klant, zonder Datto-job (die duurt te lang). Klant = het gekozen Autotask-bedrijf, anders
    dezelfde naam. Geeft NOOIT een fout; geen pfSense = lege lijst en dus geen hoofdstuk."""
    try:
        from .h_rmm import zelfde_naam
        fws = [f for f in _instellingen().get('firewalls') or [] if f.get('state') == 'gekoppeld']
        mijn = [f for f in fws if company_id is not None and str(f.get('companyId')) == str(company_id)]
        if not mijn and naam:
            mijn = [f for f in fws if f.get('companyName') and zelfde_naam(naam, f['companyName'])]
        return [{'firewall': _naar_buiten(f), 'stand': {**st, 'gateways': _gateways(st)}} for f in mijn if (st := _stand(f['id']))]
    except Exception as e:  # noqa: BLE001
        log.info('pfSense-documentatie %s: %s', naam, e)
        return []
