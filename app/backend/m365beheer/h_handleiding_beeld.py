"""Echte schermvoorbeelden in de handleiding-PDF (v2.155).

De afbeeldingen zijn nagemaakte schermen van de echte programma's (gemaakt met app/schermen/maak.py, alleen bij het ontwikkelen) en staan
als PNG in rapport/schermen met schermen.json. Plekken met klantgegevens (slots: klantnaam, servicedesk, servernaam, labelnamen) zijn in de
afbeelding leeg; hier wordt de echte waarde erop geschreven in dezelfde lettergrootte, dikte en kleur.

Een stap verwijst met 'b' naar een afbeelding: 'b': 'naam' of 'b': {'n': 'naam', 'v': {slot: waarde}}.
"""
from __future__ import annotations

import json
import os
import re
import threading

from .h_rapport import MAP

DIR = MAP / 'schermen'
MM_PX = 170 / 1060            # vaste schaal voor pc-schermen: 1060 px = 170 mm (de volle breedte)
TEL_MM = 54                   # telefoon: naast de tekst
SLOT_WAARDEN = ('klant', 'servicedesk', 'server_naam')

_META: dict | None = None
_SLOT = threading.Lock()


def meta() -> dict:
    global _META
    with _SLOT:
        if _META is None:
            try:
                _META = json.loads((DIR / 'schermen.json').read_text('utf-8'))
            except (OSError, ValueError):
                _META = {}
        return _META


def bestaat(naam: str) -> bool:
    return naam in meta() and (DIR / f'{naam}.png').exists()


def kies(b) -> tuple[str, dict] | None:
    """('naam', waarden) voor de afbeelding van een stap, of None als die er (nog) niet is."""
    if not b:
        return None
    naam, v = (b, {}) if isinstance(b, str) else (b.get('n') or '', b.get('v') or {})
    return (naam, v) if bestaat(naam) else None


def is_tel(naam: str) -> bool:
    return meta().get(naam, {}).get('soort') == 'tel'


def breedte(naam: str) -> float:
    """Breedte in mm in de PDF: telefoon vast, pc op vaste schaal (smallere schermen worden niet opgeblazen)."""
    m = meta()[naam]
    return TEL_MM if is_tel(naam) else min(170.0, m['w'] * MM_PX)


def hoogte(naam: str, w_mm: float | None = None) -> float:
    m = meta()[naam]
    return m['h'] * (w_mm or breedte(naam)) / m['w']


def slotwaarden(w: dict) -> dict:
    """De standaardwaarden voor slots uit de invulwaarden van de handleiding (klant, servicedesk, server)."""
    uit = {}
    if str(w.get('klant') or '').strip():
        uit['klant'] = str(w['klant']).strip()
    sd = str(w.get('servicedesk') or '')
    mail = re.search(r'[\w.+-]+@[\w-]+(\.[\w-]+)+', sd)
    if mail or sd.strip():
        uit['servicedesk'] = mail.group(0) if mail else sd.strip()
    if str(w.get('server') or '').strip():
        uit['server_naam'] = str(w['server']).strip()
    return uit


# ------------------------------------------------------------------ tekenen

def _lettertype(p) -> str:
    """Segoe UI (zoals in de echte schermen) als Windows die heeft; anders Lato (staat al in het document)."""
    if 'segoeui' in p.fonts:
        return 'SegoeUI'
    import logging
    logging.getLogger('fontTools.subset').setLevel(logging.ERROR)   # Segoe UI heeft een MERG-tabel die niet mee kan: onschuldig
    windir = os.environ.get('WINDIR', r'C:\Windows')
    pad = {'': 'segoeui.ttf', 'B': 'seguisb.ttf'}
    try:
        if all(os.path.exists(os.path.join(windir, 'Fonts', f)) for f in pad.values()):
            for stijl, f in pad.items():
                p.add_font('SegoeUI', stijl, os.path.join(windir, 'Fonts', f))
            return 'SegoeUI'
    except Exception:  # noqa: BLE001
        pass
    return 'Lato'


def _kleur(css: str) -> tuple[int, int, int]:
    m = re.findall(r'[\d.]+', css or '')
    if css.startswith('#') and len(css) in (4, 7):
        h = css[1:]
        h = ''.join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))
    return tuple(int(float(x)) for x in m[:3]) if len(m) >= 3 else (36, 36, 36)


def plaats(p, naam: str, x: float, y: float, waarden: dict | None = None, w_mm: float | None = None) -> float:
    """Zet de afbeelding op (x, y) en schrijft de slots erop. Geeft de hoogte in mm terug."""
    m = meta()[naam]
    w_mm = w_mm or breedte(naam)
    s = w_mm / m['w']                       # mm per css-pixel
    h_mm = m['h'] * s
    p.image(str(DIR / f'{naam}.png'), x=x, y=y, w=w_mm, h=h_mm)
    waarden = waarden or {}
    font = None
    for sl in m.get('slots') or []:
        k = sl['k']
        tekst = str(waarden.get(k) if waarden.get(k) not in (None, '') else sl.get('tekst') or '')
        achter = str(sl.get('achter') or '')   # vaste tekst direct na de waarde (bijv. 'Welkom bij Voorbeeld BV!')
        bx, by, bw, bh = x + sl['x'] * s, y + sl['y'] * s, sl['w'] * s, sl['h'] * s
        if sl.get('vorm') == 'kleur':
            p.set_fill_color(*_kleur(tekst or '#8a8a8a'))
            p.ellipse(bx, by, bw, bh, style='F') if bw == bh else p.rect(bx, by, bw, bh, style='F')
            continue
        if not tekst:
            continue
        font = font or _lettertype(p)
        pt = sl['px'] * s / 0.3528
        p.set_font(font, 'B' if int(sl.get('gewicht') or 400) >= 600 else '', pt)
        while p.get_string_width(tekst) > bw and pt > sl['px'] * s / 0.3528 * 0.72:
            pt -= 0.25
            p.set_font_size(pt)
        while p.get_string_width(tekst + achter) > bw and pt > sl['px'] * s / 0.3528 * 0.72:
            pt -= 0.25
            p.set_font_size(pt)
        if p.get_string_width(tekst + achter) > bw:
            while len(tekst) > 1 and p.get_string_width(tekst + '…' + achter) > bw:
                tekst = tekst[:-1]
            tekst = tekst.rstrip() + '…'
        tekst += achter
        p.set_text_color(*_kleur(sl.get('kleur') or ''))
        p.set_xy(bx, by)
        p.cell(bw, bh, tekst, align={'C': 'C', 'R': 'R'}.get(sl.get('uitlijn') or 'L', 'L'))
    return h_mm
