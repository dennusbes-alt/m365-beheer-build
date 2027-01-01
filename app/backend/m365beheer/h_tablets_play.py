"""Google Play doorzoeken voor Android-tablets (v2.170): een app vinden op naam, of de naam bij een link of pakketnaam.

Google heeft hier geen API voor; dit leest de openbare winkelpagina's (alleen de zoekterm gaat mee, niets over de klant). Wijzigt Google de opmaak, dan
valt een naam terug op de pagina van de app zelf, en blijft toevoegen met een link altijd werken."""
from __future__ import annotations

import base64
import html
import logging
import re
import time
from urllib.parse import quote

import requests

from .clients import ApiFout, parallel

log = logging.getLogger('m365beheer')
WINKEL = 'https://play.google.com/store/'
TAAL = '&hl=nl&gl=NL'
KOP = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36', 'Accept-Language': 'nl'}
_S = requests.Session()
_ONTHOUD: dict = {}   # sleutel -> (tijd, antwoord); een uur


def _haal(pad: str) -> tuple[int, str]:
    for poging in (0, 1):
        try:
            r = _S.get(WINKEL + pad, headers=KOP, timeout=15)
            return r.status_code, r.content[:4_000_000].decode('utf-8', 'replace')
        except requests.exceptions.RequestException as e:
            log.info('Google Play niet bereikt: %s', type(e).__name__)
            if poging:
                raise ApiFout('Google Play is nu niet te bereiken. Controleer de internetverbinding en probeer het opnieuw.') from None
    raise AssertionError


def _vers(sleutel: tuple, fn):
    x = _ONTHOUD.get(sleutel)
    if x and time.time() - x[0] < 3600:
        return x[1]
    r = fn()
    if len(_ONTHOUD) > 300:
        _ONTHOUD.clear()
    _ONTHOUD[sleutel] = (time.time(), r)
    return r


def _plaatje(adres: str) -> str:
    """Icoon als data-url, zodat het scherm zelf niets bij Google hoeft op te halen."""
    if not re.match(r'https://play-lh\.googleusercontent\.com/[\w=/-]+$', adres or ''):
        return ''
    try:
        r = _S.get(re.sub(r'=[\w-]+$', '', adres) + '=s64', headers=KOP, timeout=8)
        soort = r.headers.get('Content-Type', '').split(';')[0]
        return f'data:{soort};base64,' + base64.b64encode(r.content).decode() if r.ok and soort.startswith('image/') and len(r.content) < 60_000 else ''
    except requests.exceptions.RequestException:
        return ''


def app_info(pkg: str) -> dict | None:
    """{name, maker, icon} van de winkelpagina; None als de app daar niet (meer) staat. Een eigen app van de klant staat nooit in de openbare winkel."""
    def ophalen():
        st, t = _haal(f'apps/details?id={quote(pkg)}{TAAL}')
        if st in (400, 404):
            return None
        if st != 200:
            raise ApiFout(f'Google Play gaf geen antwoord (code {st}). Probeer het over een minuut opnieuw.')
        m = re.search(r'itemprop="name">([^<]+)<', t)
        og = re.search(r'<meta property="og:title" content="([^"]+)"', t)
        naam = m.group(1) if m else re.split(r'\s+[-–]\s+(?=[^-–]*Google Play)', og.group(1))[0] if og else ''
        ic = re.search(r'<meta property="og:image" content="([^"]+)"', t)
        mk = re.search(r'href="/store/apps/dev(?:eloper)?\?id=[^"]*"[^>]*>(?:<[^>]+>)*([^<]+)<', t)
        return {'name': html.unescape(naam).strip()[:100], 'maker': html.unescape(mk.group(1)).strip() if mk else '', 'icon': _plaatje(ic.group(1)) if ic else ''}
    return _vers(('app', pkg), ophalen)


def lees_treffers(t: str) -> list[dict]:
    """Zoekpagina -> apps op volgorde van Google."""
    uit, gehad = [], set()
    for blok in re.findall(r'<a [^>]*href="/store/apps/details\?id=[\w.]+.*?</a>', t, re.S):
        p = re.search(r'details\?id=([\w.]+)', blok).group(1)
        if p in gehad:
            continue
        gehad.add(p)
        tekst = [html.unescape(x).strip() for x in re.findall(r'<span[^>]*>([^<]{1,140})</span>', blok)]
        ic = re.findall(r'<img[^>]* src="(https://play-lh[^"]+)"', blok)
        uit.append({'pkg': p, 'name': tekst[0] if tekst else '', 'maker': tekst[1] if len(tekst) > 1 else '', 'beeld': ic[-1] if ic else ''})
    return uit


def zoek(q: str) -> list[dict]:
    """Apps bij een zoekterm: [{pkg, name, maker, icon}], hooguit 12."""
    q = ' '.join(str(q or '').split())[:80]

    def ophalen():
        st, t = _haal(f'search?q={quote(q)}&c=apps{TAAL}')
        if st != 200:
            raise ApiFout(f'Zoeken in Google Play lukt nu niet (code {st}). Plak de link van de app, of probeer het zo opnieuw.')
        l = lees_treffers(t)[:12]
        extra = parallel({a['pkg']: (lambda a=a: {'icon': _plaatje(a['beeld'])} if a['name'] else app_info(a['pkg']) or {}) for a in l}) if l else {}
        uit = []
        for a in l:
            x = extra.get(a['pkg'])
            a.update({k: v for k, v in (x if isinstance(x, dict) else {}).items() if v or k == 'icon'})
            a.pop('beeld')
            if a['name']:
                uit.append(a)
        return uit
    return _vers(('zoek', q.lower()), ophalen)
