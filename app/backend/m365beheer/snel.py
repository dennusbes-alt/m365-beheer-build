"""Stale-while-revalidate voor zware leesacties (v2.124.3).

`swr(cache, sleutel, fn, vers, oud)`: jonger dan `vers` seconden = direct het bekende antwoord; tot `oud` seconden = direct het
bekende antwoord en op de achtergrond bijwerken (één tegelijk per sleutel); ouder, `fresh` of nog niets = nu uitrekenen
(gelijktijdige verzoeken wachten op dezelfde berekening). De waarde staat in de eigen cache van de module als (tijd, waarde),
zodat bestaande code die na een wijziging `cache.pop(sleutel)` doet gewoon blijft werken.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future

from .clients import achtergrond_fn

log = logging.getLogger('m365beheer')

_BEZIG: dict = {}
_LOCK = threading.Lock()


def _rekenen(cache: dict, sleutel, fn) -> Future:
    """Start (of hergebruik) één berekening per sleutel; geeft de Future en of deze aanroep hem moet uitvoeren."""
    with _LOCK:
        f = _BEZIG.get((id(cache), sleutel))
        if f is not None:
            return f, False
        f = _BEZIG[(id(cache), sleutel)] = Future()
    return f, True


def _uitvoeren(cache: dict, sleutel, fn, f: Future) -> None:
    try:
        w = fn()
        cache[sleutel] = (time.time(), w)
        f.set_result(w)
    except BaseException as e:  # noqa: BLE001 - doorgeven aan wie wacht
        f.set_exception(e)
    finally:
        with _LOCK:
            _BEZIG.pop((id(cache), sleutel), None)


def swr(cache: dict, sleutel, fn, vers: float = 20, oud: float = 600, fresh: bool = False):
    item = cache.get(sleutel)
    leeftijd = time.time() - item[0] if item else None
    if item and not fresh and leeftijd < vers:
        return item[1]
    if item and not fresh and leeftijd < oud:
        f, eigen = _rekenen(cache, sleutel, fn)
        if eigen:
            def werk():
                _uitvoeren(cache, sleutel, fn, f)
                e = f.exception()
                if e is not None:
                    log.info('Bijwerken %s niet gelukt: %s', sleutel, str(e)[:160])
            threading.Thread(target=achtergrond_fn(werk), daemon=True, name=f'swr-{sleutel}').start()
        return item[1]
    f, eigen = _rekenen(cache, sleutel, fn)
    if eigen:
        _uitvoeren(cache, sleutel, fn, f)
    return f.result()
