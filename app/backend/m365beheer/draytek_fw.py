"""DrayTek-firmware: wat is de nieuwste versie en welk bestand hoort bij een router.

Bron is het openbare overzicht van draytek.nl/firmware. Harde regel (eis Justdata): ALLEEN een .all-bestand, NOOIT .rst. Een .rst wist
alle instellingen van de router. Daarom, op elkaar gestapeld:
- uit de zip wordt alleen het gekozen .all-bestand gelezen; een .rst wordt niet eens gedownload;
- in het .all-bestand staan model, versie en modemtype: die moeten kloppen met de router, anders stopt het;
- vlak voor het versturen controleert draytek_web nog een keer naam en inhoud (bewaak).
DrayOS 5 (.sfw) en modellen zonder die kenmerken in het bestand worden alleen gesignaleerd, niet door de app bijgewerkt.
"""
from __future__ import annotations

import io
import logging
import re
import time
import zipfile

import requests

from .clients import ApiFout

log = logging.getLogger('m365beheer')
BRON = 'https://www.draytek.nl/firmware/'
MERK = b'DkmfaaryTedecz\x00'
MAX_FW = 60 * 1024 * 1024
_CACHE: dict = {}
_KOP = {'User-Agent': 'Mozilla/5.0'}


def versie(t) -> tuple:
    """'4.5.3.3_STD' -> (4, 5, 3, 3)"""
    m = re.match(r'\s*v?(\d+(?:\.\d+)+)', str(t or ''), re.I)
    return tuple(int(x) for x in m[1].split('.')) if m else ()


def variant(t) -> str:
    """Modemtype achter de versie: '4.5.3.3_RC1_MDM1' -> 'MDM1'; zonder = ''."""
    m = re.search(r'_(STD|MDM\d|VT\d|BT)\b', str(t or ''), re.I)
    return m[1].upper() if m else ''


def model(t) -> tuple[str, str]:
    """'Vigor2926Vn+' -> ('2926', 'Vn+'); 'Vigor C410 serie' -> ('C410', '')"""
    m = re.search(r'vigor[\s_-]*(?:lte[\s_-]*)?(C?\d{3,4})\s*([A-Za-z+-]*)', str(t or ''), re.I)
    if not m:
        return '', ''
    return m[1].upper(), '' if m[2].lower() == 'serie' else m[2]


def lees_overzicht(html: str) -> list[dict]:
    uit = []
    for blok in html.split('firmware-item')[1:]:
        naam = re.search(r'<h3>([^<]+)', blok)
        v = re.search(r'versie:\s*<strong>([^<]*)', blok, re.I)
        d = re.search(r'datum:\s*<strong>([^<]*)', blok, re.I)
        z = re.search(r'href="(https://www\.draytek\.nl/storage/[^"]+\.zip)"', blok)
        n = re.search(r'href="(https://www\.draytek\.nl/storage/[^"]+\.pdf)"', blok)
        if not naam or not v or re.search(r'vigor\s*(ap|switch)', naam[1], re.I):
            continue
        serie, soort = model(naam[1])
        if not serie or not versie(v[1]):
            continue
        dd = (d[1].strip() if d else '').split('/')
        uit.append({'series': serie, 'suffix': soort, 'version': v[1].strip(), 'date': f'{dd[2]}-{dd[1]}-{dd[0]}' if len(dd) == 3 else '', 'zip': z[1] if z else '', 'notes': n[1] if n else ''})
    return uit


def lijst(vers: bool = False) -> list[dict]:
    """Alle routers uit het overzicht van draytek.nl (6 uur onthouden). Lukt het niet: de vorige lijst, anders leeg."""
    oud = _CACHE.get('lijst')
    if oud and not vers and time.time() - oud[0] < 6 * 3600:
        return oud[1]
    uit: list = []
    try:
        for p in range(1, 12):
            r = requests.get(BRON if p == 1 else f'{BRON}page/{p}/', headers=_KOP, timeout=30)
            if r.status_code == 404 or 'firmware-item' not in r.text:
                break
            r.raise_for_status()
            uit += lees_overzicht(r.text)
            if f'/firmware/page/{p + 1}/' not in r.text:
                break
    except requests.RequestException as e:
        log.info('DrayTek-firmwarelijst ophalen: %s', str(e)[:150])
    if not uit:
        return oud[1] if oud else []
    _CACHE['lijst'] = (time.time(), uit)
    return uit


def nieuwste(modelnaam: str) -> dict | None:
    """De regel uit het overzicht voor dit model: eerst de eigen uitvoering (L = LTE, B = bonding), anders de gewone serie."""
    serie, soort = model(modelnaam)
    kand = [x for x in lijst() if x['series'] == serie]
    if not kand:
        return None
    letter = soort[:1].upper() if soort[:1].upper() in ('L', 'B') else ''
    if letter == 'B' and not any(x['suffix'] == 'B' for x in kand):
        letter = ''
    return next((x for x in kand if x['suffix'].upper() == letter and x['zip']), None) or next((x for x in kand if not x['suffix'] and x['zip']), None) or kand[0]


def stand(modelnaam: str, nu: str) -> dict:
    """{state: ok|achter|ver|onbekend, latest, date, notes, steps}. 'ver' = twee of meer tussenversies achter: DrayTek adviseert tussenstappen."""
    n = nieuwste(modelnaam)
    if not n or not versie(nu):
        return {'state': 'onbekend', 'latest': n['version'] if n else '', 'date': n['date'] if n else '', 'notes': n['notes'] if n else ''}
    a, b = versie(nu), versie(n['version'])
    lang = max(len(a), len(b))
    a, b = a + (0,) * (lang - len(a)), b + (0,) * (lang - len(b))
    ver = a[0] != b[0] or b[1] - a[1] > 1
    return {'state': 'ok' if a >= b else 'ver' if ver else 'achter', 'latest': n['version'], 'date': n['date'], 'notes': n['notes']}


# ---------------------------------------------------------------- het juiste .all-bestand
class _Deel(io.RawIOBase):
    """Leest een bestand op een webserver in stukken, zodat uit een zip alleen het gekozen bestand wordt opgehaald."""

    def __init__(self, url: str):
        if not url.startswith('https://www.draytek.nl/storage/'):
            raise ApiFout('Firmware komt alleen van draytek.nl.')
        self.s = requests.Session()
        self.s.headers.update(_KOP)
        self.url = url
        r = self.s.head(url, timeout=40)
        r.raise_for_status()
        self.n, self.p = int(r.headers['Content-Length']), 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.p

    def seek(self, o, w=0):
        self.p = o if w == 0 else self.p + o if w == 1 else self.n + o
        return self.p

    def readinto(self, b):
        n = min(len(b), self.n - self.p)
        if n <= 0:
            return 0
        r = self.s.get(self.url, headers={'Range': f'bytes={self.p}-{self.p + n - 1}'}, timeout=120)
        if r.status_code != 206 or len(r.content) != n:
            raise ApiFout('De firmware kon niet volledig worden opgehaald bij draytek.nl.')
        b[:n] = r.content
        self.p += n
        return n


def kenmerk(kop: bytes) -> dict | None:
    """Model en versie uit het begin van een firmwarebestand. None = niet te herkennen."""
    i = kop.find(MERK)
    if i < 0 or i > 40:
        return None
    rest = kop[i + len(MERK):]
    m = re.match(rb'v(C?\d{3,4})\x00+(\d[\w.]+)\x00', rest)
    if not m:
        return None
    v = m[2].decode('ascii', 'replace')
    return {'series': m[1].decode().upper(), 'version': v, 'variant': variant(v)}


def is_all(naam: str) -> bool:
    """Precies een .all-bestand: geen .rst, .sfw of dubbele extensie."""
    kort = str(naam or '').replace('\\', '/').split('/')[-1]
    return bool(re.fullmatch(r'[A-Za-z0-9._ -]+\.all', kort)) and not re.search(r'rst|sfw', kort, re.I)


def _open(url: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BufferedReader(_Deel(url), 1 << 20))
    except (requests.RequestException, zipfile.BadZipFile, KeyError, ValueError) as e:
        raise ApiFout(f'De firmware is niet op te halen bij draytek.nl: {str(e)[:120]}') from e


def kies(modelnaam: str, nu: str, z: zipfile.ZipFile | None = None) -> dict:
    """Het .all-bestand voor deze router: {zip, file, version, variant, size}. Twijfel = een fout met uitleg, nooit een gok."""
    n = nieuwste(modelnaam)
    serie, soort = model(modelnaam)
    if not n or not n['zip']:
        raise ApiFout(f'Voor {modelnaam} staat geen firmware op draytek.nl.')
    z = z or _open(n['zip'])
    namen = [i for i in z.infolist() if not i.is_dir()]
    alle = [i for i in namen if is_all(i.filename)]
    if not alle:
        raise ApiFout(f'Voor {modelnaam} levert DrayTek geen .all-bestand. De app installeert alleen .all; werk deze router bij via zijn eigen beheerpagina.')
    bond = soort[:1].upper() == 'B'
    alle = [i for i in alle if ('bond' in i.filename.lower()) == bond]
    wil, goed = variant(nu), []
    for i in alle:
        with z.open(i) as f:
            k = kenmerk(f.read(160))
        if k and k['series'] == serie and versie(k['version']) == versie(n['version']):
            goed.append((i, k))
    if not goed:
        raise ApiFout(f'Bij {modelnaam} kan de app niet controleren of het bestand bij deze router hoort. Werk deze router bij via zijn eigen beheerpagina.')
    past = [x for x in goed if x[1]['variant'] == wil]
    if len(past) != 1:
        er = ', '.join(sorted({x[1]['variant'] or 'zonder type' for x in goed}))
        raise ApiFout(f"Deze router heeft modemtype {wil or 'onbekend'}; op draytek.nl staat {er}. Een ander modemtype kan de internetlijn verstoren, dus de app kiest niet zelf.")
    i, k = past[0]
    if not 1024 * 1024 < i.file_size < MAX_FW:
        raise ApiFout('De grootte van het firmwarebestand klopt niet.')
    return {'zip': n['zip'], 'path': i.filename, 'file': i.filename.split('/')[-1], 'version': k['version'], 'variant': k['variant'], 'size': i.file_size, 'series': serie}


def haal(modelnaam: str, nu: str) -> dict:
    """kies() plus de inhoud in 'data' (zipfile controleert de CRC)."""
    n = nieuwste(modelnaam)
    z = _open(n['zip']) if n and n['zip'] else None
    f = kies(modelnaam, nu, z)
    try:
        data = z.read(f['path'])
    except (requests.RequestException, zipfile.BadZipFile) as e:
        raise ApiFout(f'De firmware is niet goed binnengekomen: {str(e)[:120]}') from e
    bewaak(f['file'], data, f['series'], f['version'])
    return {**f, 'data': data}


def bewaak(naam: str, data: bytes, serie: str, vers: str) -> None:
    """Laatste controle, ook direct voor het versturen. Klopt er iets niet, dan gaat er niets naar de router."""
    k = kenmerk(data[:160])
    if not is_all(naam):
        raise ApiFout(f"Tegengehouden: '{naam}' is geen .all-bestand. Er is niets naar de router gestuurd.")
    if not k or k['series'] != serie or k['version'] != vers:
        raise ApiFout('Tegengehouden: het firmwarebestand hoort niet bij deze router. Er is niets naar de router gestuurd.')
