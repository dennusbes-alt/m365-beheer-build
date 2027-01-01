"""Lokale opslag op deze computer (geen accounts, wachtwoorden of tokens).

Wordt gebruikt voor voorkeuren (favoriete klanten) en een cache van het klantenoverzicht,
zodat dat direct verschijnt en daarna op de achtergrond ververst wordt.
Persoonsgegevens van klanten (gebruikers, apparaten) worden alleen in het geheugen gecachet.
"""
from __future__ import annotations

import json
import logging
import os
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any

_lock = threading.Lock()
log = logging.getLogger('m365beheer')


def app_map() -> Path:
    if sys.platform == 'win32':
        p = Path(os.environ.get('APPDATA') or Path.home()) / 'Justdata' / 'M365Beheer'
    elif sys.platform == 'darwin':
        p = Path.home() / 'Library' / 'Application Support' / 'Justdata M365Beheer'
    else:
        p = Path.home() / '.config' / 'justdata-m365beheer'
    return p


def _volhouden(fn, sec: float = 1.5):
    """Windows weigert een bestand dat een ander net open heeft (virusscanner, tweede venster van de app): kort opnieuw proberen. Vervangen houdt langer vol (een drukke pc):
    een gemiste wijziging is erger dan even wachten."""
    eind, wacht = time.monotonic() + sec, 0.003
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() > eind:
                raise
            time.sleep(wacht * random.uniform(0.5, 1.5))   # wisselend, zodat we niet steeds gelijk opgaan met het andere programma
            wacht = min(wacht * 1.3, 0.04)


def lees(naam: str, standaard: Any = None) -> Any:
    try:
        with _lock:   # niet tijdens het vervangen: Windows weigert dan het een of het ander
            tekst = _volhouden(lambda: (app_map() / naam).read_text(encoding='utf-8'))
        return json.loads(tekst)
    except (OSError, ValueError):
        return standaard


def schrijf(naam: str, data: Any) -> None:
    with _lock:
        try:
            p = app_map()
            p.mkdir(parents=True, exist_ok=True)
            tmp = p / (naam + '.tmp')
            inhoud = json.dumps(data, ensure_ascii=False)
            _volhouden(lambda: tmp.write_text(inhoud, encoding='utf-8'), 5)
            if sys.platform != 'win32':
                os.chmod(tmp, 0o600)
            _volhouden(lambda: os.replace(tmp, p / naam), 5)  # atomair: nooit een half bestand
        except OSError as e:
            log.warning('Lokaal bewaren van %s is niet gelukt: %s', naam, type(e).__name__)


def wis(naam: str) -> None:
    try:
        (app_map() / naam).unlink()
    except OSError:
        pass
