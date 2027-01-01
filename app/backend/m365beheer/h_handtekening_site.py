"""De openbare website van een klant uitlezen voor een voorstel van de e-mailhandtekening (v2.170): logo's, kleuren, adres, telefoon,
social media en een knop als 'Afspraak maken'. Zie h_handtekening.

Alleen lezen, zonder inloggen en zonder gegevens mee te sturen. Nooit naar adressen binnen een netwerk (`_openbaar`, ook na een doorverwijzing).
Wat de website zegt is alleen tekst en beeld: het wordt nooit uitgevoerd en alles gaat later nog door `h_handtekening._schoon`.
`ontleed` en `kleuren_uit_css` zijn pure functies (test: test_handtekening_site.py).
"""
from __future__ import annotations

import base64
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from html.parser import HTMLParser
from urllib.parse import unquote_to_bytes, urljoin, urlparse

import requests

from .clients import ApiFout, Draden, achtergrond_fn

log = logging.getLogger('m365beheer')
KOP = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36', 'Accept-Language': 'nl,en;q=0.7'}
SOCIAL = {'LinkedIn': r'linkedin\.com/(company|in|school|showcase)/[^/?#]+', 'Facebook': r'facebook\.com/(?!sharer|share|dialog|plugins|tr\b)[^/?#]+', 'Instagram': r'instagram\.com/(?!p/|reel/)[^/?#]+',
          'YouTube': r'youtube\.com/(@|c/|channel/|user/)[^/?#]+', 'Twitter (X)': r'(twitter|//(www\.)?x)\.com/(?!intent|share|home)[^/?#]+', 'TikTok': r'tiktok\.com/@[^/?#]+'}
BEELD = {b'\x89PNG': 'image/png', b'\xff\xd8\xff': 'image/jpeg', b'GIF8': 'image/gif', b'RIFF': 'image/webp'}
NIET_LOGO = re.compile(r'search|zoek|\bmenu|cart|winkelwagen|hamburger|account|close|sluit|arrow|chevron|caret|toggle|dropdown|flag|star')   # getekende pictogrammen in de kop
VREEMD = re.compile(r'(?i)(?<![a-z])(microsoft|office-?365|google|apple|adobe|trustpilot|thuiswinkel|ideal|visa|mastercard|paypal|wordpress|elementor|cookiebot|iso-?\d{4,5})(?![a-z])')   # merken die vaak op een website staan zonder dat het de klant is
LEEG = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


# ---------------------------------------------------------------- ophalen
def _openbaar(url: str) -> None:
    """Alleen gewone webadressen op internet; nooit een apparaat in het netwerk van wie de app gebruikt."""
    p = urlparse(url)
    if p.scheme not in ('http', 'https') or not p.hostname or p.port not in (None, 80, 443) or p.username:
        raise ApiFout('Dit is geen gewoon webadres.')
    try:
        adressen = {a[4][0] for a in socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise ApiFout(f'De website {p.hostname} bestaat niet of is niet bereikbaar.') from None
    if not all(ipaddress.ip_address(a.split('%')[0]).is_global for a in adressen):
        raise ApiFout(f'{p.hostname} is geen openbare website.')


class _Verbinding:
    """Een verbinding per server, en daar alles na elkaar over (zoals een browser). Een nieuwe verbinding per bestand ziet een website als een aanval:
    die weigert dan met 429 (gezien 1-1-2027)."""
    def __init__(self):
        self.s = requests.Session()
        self.sloten: dict = {}
        self.druk: set = set()   # servers die 'te veel aanvragen' zeiden: daar nu niets meer vragen
        self.lock = threading.Lock()
        self.bewaard: dict = {}   # adres -> wat al binnen is; een volgende poging vraagt alleen het ontbrekende

    def slot(self, host: str) -> threading.Lock:
        with self.lock:
            return self.sloten.setdefault(host, threading.Lock())


DRUK = 'De website laat nu even geen nieuwe bezoeken toe.'


def _haal(url: str, maximum: int = 2_500_000, wacht: int = 12, v: _Verbinding | None = None) -> tuple[bytes, str, str]:
    """(inhoud, soort, uiteindelijk adres). Doorverwijzingen zelf volgen, zodat elk adres eerst wordt nagekeken."""
    v = v or _Verbinding()
    begin = url
    if begin in v.bewaard:
        return v.bewaard[begin]
    for _ in range(6):
        _openbaar(url)
        host = urlparse(url).hostname or ''
        try:
            with v.slot(host):
                if host in v.druk:
                    raise ApiFout(DRUK, 429)
                with v.s.get(url, headers=KOP, timeout=(6, wacht), stream=True, allow_redirects=False) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get('Location'):
                        url = urljoin(url, r.headers['Location'])
                        next(r.iter_content(65536), b'')
                        continue
                    if r.status_code == 429:
                        v.druk.add(host)
                        raise ApiFout(DRUK, 429)
                    if r.status_code >= 400:
                        raise ApiFout(f'De website gaf een foutmelding ({r.status_code}).' if r.status_code not in (401, 403) else 'De website laat zich niet automatisch uitlezen.', r.status_code)
                    data, tot = b'', time.time() + wacht
                    for stuk in r.iter_content(65536):
                        data += stuk
                        if len(data) > maximum or time.time() > tot:
                            raise ApiFout('De website is te groot of te traag om uit te lezen.')
                    v.bewaard[begin] = (data, r.headers.get('Content-Type', '').lower(), url)
                    return v.bewaard[begin]
        except requests.exceptions.SSLError:
            raise ApiFout('De beveiligde verbinding (certificaat) van de website klopt niet.') from None
        except requests.exceptions.RequestException as e:
            raise ApiFout(f'De website gaf geen antwoord ({type(e).__name__}).') from None
    raise ApiFout('De website verwijst steeds door naar een ander adres.')


def _tekst(data: bytes, soort: str) -> str:
    m = re.search(r'charset=["\']?([\w-]+)', soort) or re.search(rb'(?i)charset=["\']?([\w-]+)', data[:3000])
    naam = m.group(1) if m else 'utf-8'
    try:
        return data.decode(naam if isinstance(naam, str) else naam.decode('ascii'), 'replace')
    except LookupError:
        return data.decode('utf-8', 'replace')


# ---------------------------------------------------------------- pagina lezen
def _svg_los(s: str) -> str:
    """SVG uit de pagina als los bestand. currentColor krijgt een neutrale donkere kleur (de echte kleur staat in de stijl van de site)."""
    if 'xmlns=' not in s[:600]:
        s = s.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    if 'xlink:' in s and 'xmlns:xlink' not in s:
        s = s.replace('<svg', '<svg xmlns:xlink="http://www.w3.org/1999/xlink"', 1)
    return 'data:image/svg+xml;base64,' + base64.b64encode(s.replace('currentColor', '#222222').encode()).decode()


class _Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stapel: list = []       # (tag, hoort bij logo/kop)
        self.beelden: list = []      # (punten, adres)
        self.svg: list = []
        self._svg: list | None = None
        self._svgpunten = 0
        self.links: list = []        # (adres, tekst)
        self._a: list | None = None
        self.css: list = []
        self.stijl: list = []
        self.ld: list = []
        self.meta: dict = {}
        self.tekst: list = []
        self._vang = ''

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        merk = ' '.join(a.get(k, '') for k in ('class', 'id', 'alt', 'src', 'data-src', 'aria-label', 'title')).lower()
        logo = bool(re.search(r'logo|brand(?!ed)', merk)) and not re.search(r'partner|klant|client|footer-logos|keurmerk|review|payment|sponsor', merk)
        boven_logo = any(x[1] for x in self.stapel)
        boven_kop = any(x[2] for x in self.stapel)
        fout = any(x[3] for x in self.stapel)
        thuis = any(x[4] for x in self.stapel)   # het logo staat bijna altijd in een link naar de voorpagina
        if self._svg is not None:
            self._svg.append(self.get_starttag_text() or '')
        elif tag == 'svg' and (logo or boven_logo or thuis) and not fout and not NIET_LOGO.search(merk) and not any(x[5] for x in self.stapel):
            self._svg = [self.get_starttag_text() or '']
            self._svgpunten = 30 * logo + 20 * boven_logo + 30 * thuis + 15 * boven_kop - len(self.svg)
        if tag == 'img':
            bron = next((a[k] for k in ('data-src', 'data-lazy-src', 'src') if a.get(k) and not a[k].startswith('data:image/gif')), '')
            if not bron and a.get('srcset'):
                bron = a['srcset'].split(',')[-1].split()[0] if a['srcset'].split() else ''
            punten = 50 * logo + 30 * boven_logo + 30 * thuis + 20 * boven_kop - 60 * fout
            if bron and (punten >= 40 or boven_kop and not fout and not NIET_LOGO.search(merk)):   # een gewone afbeelding in de kop is vaker het logo dan het pictogram van de site
                self.beelden.append((punten, bron))
        elif tag == 'link':
            rel = a.get('rel', '').lower()
            if 'stylesheet' in rel and a.get('href'):
                self.css.append(a['href'])
            elif 'icon' in rel and a.get('href') and 'mask' not in rel:
                self.beelden.append((12 if 'apple' in rel else 10 if a['href'].lower().split('?')[0].endswith('.svg') else 4, a['href']))
        elif tag == 'meta':
            k = (a.get('property') or a.get('name') or '').lower()
            if k and a.get('content') and k not in self.meta:
                self.meta[k] = a['content'].strip()
        elif tag == 'a':
            self._a = [a.get('href', ''), '']
        elif tag == 'style':
            self._vang = 'stijl'
        elif tag == 'script':
            self._vang = 'ld' if 'ld+json' in a.get('type', '') else 'weg'
            if self._vang == 'ld':
                self.ld.append('')
        if a.get('style'):
            self.stijl.append(f'x{{{a["style"]}}}')
        if tag not in LEEG:
            self.stapel.append((tag, logo, tag in ('header', 'nav') or bool(re.search(r'\bheader|navbar|site-head|topbar', merk)),
                                bool(re.search(r'partner|klanten|clients|customers|keurmerk|review|sponsor|payment|certific', merk)),
                                tag == 'a' and re.fullmatch(r'(https?://[^/]+)?/?(nl/?|index\.\w+)?(#\w*)?', a.get('href', '-')) is not None and a.get('href', '') not in ('', '#'),
                                tag == 'button' or bool(NIET_LOGO.search(a.get('class', '').lower() + ' ' + a.get('id', '').lower()) and tag not in ('header', 'body', 'html', 'nav', 'div'))))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in LEEG:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self._svg is not None:
            self._svg.append(f'</{tag}>')
            if tag == 'svg':
                s = ''.join(self._svg)
                if 200 < len(s) < 200_000 and '<use' not in s:   # een verwijzing naar elders in de pagina is los niet te tekenen
                    self.svg.append((self._svgpunten, _svg_los(s)))
                self._svg = None
        if tag == 'a' and self._a:
            self.links.append((self._a[0], ' '.join(self._a[1].split())))
            self._a = None
        if tag in ('style', 'script'):
            self._vang = ''
        for n in range(len(self.stapel) - 1, -1, -1):
            if self.stapel[n][0] == tag:
                del self.stapel[n:]
                break

    def handle_data(self, t):
        if self._vang == 'stijl':
            self.stijl.append(t)
        elif self._vang == 'ld':
            self.ld[-1] += t
        elif not self._vang and self._svg is None:
            if self._a is not None:
                self._a[1] += t
            self.tekst.append(t)


def _bedrijf_ld(blokken: list[str]) -> dict:
    """Bedrijfsgegevens die de website zelf voor zoekmachines meegeeft (schema.org)."""
    uit: dict = {}

    def loop(x, diep=0):
        if diep > 8:
            return
        if isinstance(x, list):
            for y in x[:200]:
                loop(y, diep + 1)
        elif isinstance(x, dict):
            soort = ' '.join(x['@type']) if isinstance(x.get('@type'), list) and all(isinstance(s, str) for s in x['@type']) else str(x.get('@type') or '')
            if not re.search(r'Person|WebSite|WebPage|Article|Product|Offer|Event|Review|Posting|Breadcrumb|List|Action|ImageObject|PostalAddress', soort):
                lg = x.get('logo')
                lg = lg[0] if isinstance(lg, list) and lg else lg
                lg = (lg.get('url') or lg.get('contentUrl')) if isinstance(lg, dict) else lg
                ad = x.get('address')
                ad = ad[0] if isinstance(ad, list) and ad else ad
                if isinstance(ad, dict) and ad.get('streetAddress'):
                    plaats = ' '.join(str(ad[k]).strip() for k in ('postalCode', 'addressLocality') if isinstance(ad.get(k), str))
                    ad = ', '.join(s for s in (str(ad['streetAddress']).strip().strip(','), plaats) if s)
                for k, w in (('logo', lg), ('adres', ad), ('telefoon', x.get('telephone')), ('naam', x.get('name') if lg or ad or 'Organi' in soort or 'Business' in soort else None)):
                    if isinstance(w, str) and w.strip() and k not in uit:
                        uit[k] = ' '.join(w.split())
                zelfde = x.get('sameAs')
                uit.setdefault('links', []).extend(s for s in (zelfde if isinstance(zelfde, list) else [zelfde]) if isinstance(s, str))
            for w in x.values():
                if isinstance(w, (dict, list)):
                    loop(w, diep + 1)
    for b in blokken:
        try:
            loop(json.loads(b.strip().removeprefix('<!--').removesuffix('-->')))
        except (ValueError, RecursionError):
            continue
    return uit


_ADRES = re.compile(r"([A-Z][A-Za-zÀ-ÿ.'’\- ]{2,40}? \d{1,5}(?: ?[-/]? ?[A-Za-z0-9]{1,4})?)[\s,|·•–-]{1,12}(\d{4}) ?([A-Z]{2})[\s,|]{1,6}([A-Z][A-Za-zÀ-ÿ'’\-]+(?: (?:aan|de|den|der|het|ten|a/d|[A-Z][a-zà-ÿ]+)){0,4})")


def ontleed(tekst: str, url: str) -> dict:
    """HTML -> {naam, adres, telefoon, socials, cta, contact, logos: [adres], css: [adres], stijl, themakleur}."""
    p = _Pagina()
    try:
        p.feed(tekst)
        p.close()
    except (AssertionError, ValueError):   # kapotte HTML: wat al gelezen is, is bruikbaar
        pass
    ld = _bedrijf_ld(p.ld)

    def vol(a):
        try:
            w = urljoin(url, a.strip())
        except ValueError:
            return ''
        return w if w.startswith(('http://', 'https://', 'data:image/')) else ''
    links = [(vol(a), t) for a, t in p.links if a]
    socials, gehad = [], set()
    for a in [x for x, _ in links] + ld.get('links', []):
        for naam, patroon in SOCIAL.items():
            m = re.search(r'(?i)^https?://[^\s]*' + patroon, a) if naam not in gehad else None
            if m:
                gehad.add(naam)
                socials.append({'p': naam, 'url': re.sub(r'^http:', 'https:', m.group(0))})
    plat = ' | '.join(x for x in (' '.join(y.split()) for y in p.tekst) if x)   # per stukje tekst gescheiden: 'Bezoekadres' hoort niet bij de straat
    adres = ld.get('adres', '') if re.search(r'\d', ld.get('adres', '')) else ''
    if not adres:
        m = _ADRES.search(plat)
        adres = f'{m.group(1).strip()}, {m.group(2)} {m.group(3)} {m.group(4).strip()}' if m else ''
    adres = re.sub(r'(?i)\s+(kv|tel|btw|e-?mail|openingst|route|nederland|contact|bel|mail|bekijk|copyright|privacy|algemene)\w*(\s.*)?$', '', adres)
    tel = ld.get('telefoon') or next((re.sub(r'%20', ' ', a)[4:] for a, _ in p.links if a.lower().startswith('tel:')), '')
    eigen = urlparse(url).hostname or ''

    def zoek(patroon):
        return next(((a, t) for a, t in links if a.startswith('http') and (urlparse(a).hostname or '').removeprefix('www.') == eigen.removeprefix('www.')
                     and len(t) <= 40 and re.search(patroon, t, re.I)), None)
    cta = zoek(r'\b(afspraak|offerte|kennismak|adviesgesprek|reserve(er|ren)|bestel(len)? online|proefles|demo)\b')
    contact = zoek(r'\bcontact\b')
    beelden = ([(85, ld['logo'])] if ld.get('logo') else []) + sorted((x for x in p.svg if x[0] >= 45), key=lambda x: -x[0])[:2] + p.beelden + ([(2, p.meta['og:image'])] if p.meta.get('og:image') else [])
    logos: list = []
    for _, a in sorted(beelden, key=lambda x: -x[0]):
        w = vol(a)
        if w and VREEMD.search(w.rsplit('/', 1)[-1]) and not VREEMD.search(eigen):   # het logo van een leverancier of keurmerk, niet dat van de klant
            continue
        if w and w not in logos:
            logos.append(w)
    thema = p.meta.get('theme-color', '')
    return {'naam': ld.get('naam') or p.meta.get('og:site_name') or '', 'adres': adres[:160], 'telefoon': tel.strip()[:40], 'socials': socials,
            'cta': {'tekst': cta[1], 'url': cta[0]} if cta else None, 'contact': contact[0] if contact else '', 'logos': logos[:8],
            'css': [w for w in (vol(a) for a in p.css) if w.startswith('http')][:6], 'stijl': '\n'.join(p.stijl)[:400_000], 'themakleur': thema if re.fullmatch(r'#[0-9a-fA-F]{6}', thema) else ''}


def _hex(w: str) -> str:
    w = w.lower()
    if w.startswith('#'):
        return '#' + (''.join(c * 2 for c in w[1:4]) if len(w) in (4, 5) else w[1:7])
    n = re.findall(r'[\d.]+', w)
    return '#' + ''.join(f'{min(255, int(float(x))):02x}' for x in n[:3]) if len(n) >= 3 else ''


def kleuren_uit_css(css: str, thema: str = '') -> list[str]:
    """Huiskleuren: de echte kleuren (geen wit, zwart of grijs) die het vaakst voorkomen; namen als 'primary' en knoppen tellen zwaarder."""
    tel: dict = {}
    if thema:
        tel[thema.lower()] = 12.0
    for m in re.finditer(r'([\w-]{0,40})\s*:\s*[^;{}]{0,60}?(#[0-9a-fA-F]{3,8}\b|rgba?\([\d.,\s%/]+\))', css):
        h = _hex(m.group(2))
        if not re.fullmatch(r'#[0-9a-f]{6}', h):
            continue
        r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
        if max(r, g, b) - min(r, g, b) < 40 or min(r, g, b) > 200:
            continue
        naam = m.group(1).lower()
        if naam.startswith('--wp--preset') or re.search(r'facebook|twitter|linkedin|whatsapp|instagram|youtube|error|danger|success|warning|alert', naam):
            continue   # standaardkleuren van WordPress en merkkleuren van anderen zeggen niets over de klant
        tel[h] = tel.get(h, 0) + (8 if re.search(r'primary|brand|accent|main|hoofd|theme', naam) else 2 if naam.startswith('background') else 1)
    uit: list = []
    for h, _ in sorted(tel.items(), key=lambda x: -x[1]):
        k = [int(h[i:i + 2], 16) for i in (1, 3, 5)]
        if all(sum(abs(a - int(u[i:i + 2], 16)) for a, i in zip(k, (1, 3, 5))) > 90 for u in uit):
            uit.append(h)
        if len(uit) == 4:
            break
    return uit


def letter_uit_css(css: str) -> str:
    """Lettertype van de website -> het lettertype voor e-mail dat er het meest op lijkt (eigen lettertypen werken niet in e-mail)."""
    m = re.search(r'(?:^|[},\s])(?:body|html)\b[^{}]*\{[^}]*?font-family\s*:\s*([^;}]+)', css)
    w = (m.group(1) if m else '').lower()
    for patroon, naam in ((r'century gothic|futura|poppins|montserrat|raleway|nunito|quicksand|jost|urbanist', 'Century Gothic'), (r'segoe|open sans|noto sans|source sans', 'Segoe UI'),
                          (r'calibri|carlito|lato', 'Calibri'), (r'verdana|tahoma', 'Verdana')):
        if re.search(patroon, w):
            return naam
    return 'Arial'


# ---------------------------------------------------------------- alles samen
def _beeld(url: str, v: _Verbinding | None = None) -> dict | None:
    """Afbeelding als data-url voor het scherm (dat mag zelf niets van andere websites laden)."""
    try:
        if url.startswith('data:'):
            kop, _, rest = url.partition(',')
            data = base64.b64decode(rest) if ';base64' in kop else unquote_to_bytes(rest)
        else:
            data = _haal(url, 2_000_000, 8, v)[0]
    except (ApiFout, ValueError):
        return None
    soort = next((s for b, s in BEELD.items() if data.startswith(b)), '') or ('image/x-icon' if data.startswith(b'\0\0\1\0') else 'image/svg+xml' if b'<svg' in data[:3000].lower() else '')
    return {'url': f'data:{soort};base64,' + base64.b64encode(data).decode(), 'bron': '' if url.startswith('data:') else url} if soort and len(data) > 60 else None


_HALF: dict = {}   # website die halverwege om rust vroeg -> (tijd, wat al binnen is); een kwartier


def lees_website(url: str, genoeg: bool = False) -> dict:
    """Website uitlezen -> {url, naam, adres, telefoon, socials, cta, kleuren, letter, logos: [{url, bron}]}. Vraagt de website halverwege om rust, dan een fout met 429 en later verder
    waar het bleef; genoeg = neem genoegen met wat er is (bijvoorbeeld zonder logo)."""
    v = _Verbinding()
    for k in [k for k, x in _HALF.items() if time.time() - x[0] > 900]:
        _HALF.pop(k, None)
    v.bewaard = _HALF.setdefault(url, (time.time(), {}))[1]
    try:
        data, soort, eind = _haal(url, v=v)
    except ApiFout as e:
        if e.status == 429:   # niet nog eens via een ander adres: dat maakt het alleen drukker
            raise
        p = urlparse(url)   # www ervoor of juist eraf: bij veel kleine websites werkt er maar een
        ander = (p.hostname or '').removeprefix('www.') if (p.hostname or '').startswith('www.') else 'www.' + (p.hostname or '')
        try:
            data, soort, eind = _haal(f'https://{ander}/', v=v)
        except ApiFout:
            raise e from None
    if b'<' not in data[:5000]:
        raise ApiFout('Op dit adres staat geen gewone website.')
    d = ontleed(_tekst(data, soort), eind)

    def css(a):
        try:
            return _tekst(*_haal(a, 1_500_000, 8, v)[:2])
        except ApiFout:
            return ''

    def contact():
        if not d['contact'] or (d['adres'] and d['telefoon']):
            return None
        try:
            x = _haal(d['contact'], wacht=8, v=v)
            return ontleed(_tekst(x[0], x[1]), x[2])
        except ApiFout:
            return None
    with Draden(max_workers=6) as ex:
        beelden = [ex.submit(achtergrond_fn(_beeld), a, v) for a in d['logos'][:7]]   # het logo is het belangrijkst: dat eerst
        stijlen = [ex.submit(achtergrond_fn(css), a) for a in d['css']]
        extra = ex.submit(achtergrond_fn(contact)).result()
        alles = d['stijl'] + '\n'.join(x.result() for x in stijlen)
        logos, gehad = [], set()
        for f in beelden:
            x = f.result()
            if x and x['url'] not in gehad:
                gehad.add(x['url'])
                logos.append(x)
    v.s.close()
    if v.druk and not genoeg and ((d['logos'] and not logos) or (stijlen and not any(x.result() for x in stijlen))):
        raise ApiFout(DRUK, 429)
    _HALF.pop(url, None)
    for k in ('adres', 'telefoon', 'cta') if extra else ():
        d[k] = d[k] or extra[k]
    if extra:
        d['socials'] += [s for s in extra['socials'] if s['p'] not in {x['p'] for x in d['socials']}]
    log.info('Website uitgelezen voor een handtekening: %d logo(s), adres %s, telefoon %s, %d social', len(logos), bool(d['adres']), bool(d['telefoon']), len(d['socials']))
    return {'url': eind, **{k: d[k] for k in ('naam', 'adres', 'telefoon', 'socials', 'cta')}, 'kleuren': kleuren_uit_css(alles, d['themakleur']), 'letter': letter_uit_css(alles), 'logos': logos[:6]}
