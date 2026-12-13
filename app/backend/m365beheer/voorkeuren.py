"""Favoriete en recente klanten (alleen tenant-ID's, geen accounts of tokens)."""
from __future__ import annotations

import logging
import threading

from . import lokaal
from .context import Ctx, api

_lock = threading.Lock()
BESTAND = 'voorkeuren.json'


def _ids(x) -> list[str]:
    return [str(i) for i in x if isinstance(i, str) and len(i) <= 64][:200] if isinstance(x, list) else []


def _lees() -> dict:
    d = lokaal.lees(BESTAND, {})
    return d if isinstance(d, dict) else {}


@api('prefs.get')
def get(c: Ctx, b: dict) -> dict:
    d = _lees()
    return {'fav': _ids(d.get('fav')), 'recent': _ids(d.get('recent'))}


@api('prefs.fav')
def fav(c: Ctx, b: dict) -> dict:
    with _lock:
        d = _lees()
        f = [i for i in _ids(d.get('fav')) if i != b.get('id')]
        if b.get('on'):
            f.append(str(b.get('id')))
        d['fav'] = f
        lokaal.schrijf(BESTAND, d)
    return {'fav': f}


@api('prefs.recent')
def recent(c: Ctx, b: dict) -> dict:
    with _lock:
        d = _lees()
        d['recent'] = ([str(b.get('id'))] + [i for i in _ids(d.get('recent')) if i != b.get('id')])[:8]
        lokaal.schrijf(BESTAND, d)
    return {'recent': d['recent']}


# Weergave van de zijbalk (ingeklapt, geopende menugroep). Lokaal bestand: localStorage is na een herstart leeg (andere poort).
_UI_SLEUTELS = {'compact': (bool, type(None)), 'groep': (str,), 'sdMeer': (bool,), 'salesWeergave': (str,), 'tvDirect': (bool,)}   # sdMeer: Servicedesk L1/L2 'Meer inzicht' open; salesWeergave: lijst|pipeline; tvDirect: ticketvenster 'Direct naar' open (v2.161)


@api('prefs.ui')
def ui(c: Ctx, b: dict) -> dict:
    d = _lees().get('ui')
    return {'ui': d if isinstance(d, dict) else {}}


@api('prefs.ui.set')
def ui_set(c: Ctx, b: dict) -> dict:
    with _lock:
        d = _lees()
        u = d.get('ui') if isinstance(d.get('ui'), dict) else {}
        for k, soort in _UI_SLEUTELS.items():
            if k in b and isinstance(b[k], soort) and (not isinstance(b[k], str) or len(b[k]) <= 40):
                u[k] = b[k]
        d['ui'] = u
        lokaal.schrijf(BESTAND, d)
    return {'ui': u}


@api('prefs.fout')
def fout(c: Ctx, b: dict) -> dict:
    """Schermfout uit de interface (foutgrens) in het app-logboek, zodat hij later terug te vinden is."""
    logging.getLogger('m365beheer').warning(str(b.get('tekst') or '')[:900])
    return {'ok': True}
