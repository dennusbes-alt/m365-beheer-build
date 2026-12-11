"""Achtergrondklussen met voortgang (bulkacties): de interface vraagt de status op met 'job.status'."""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .clients import achtergrond_fn
from .context import Ctx, api

_KLUSSEN: dict[str, dict] = {}
_lock = threading.Lock()


def stap(c, tekst: str, deel: float | None = None) -> None:
    """Vanuit een klus: wat gebeurt er nu ('Patchbeleid lezen: 4 van 12'), en hoever is dit item (0 tot 1). Buiten een klus doet dit niets."""
    fn = getattr(c, '_stap', None)
    if fn:
        fn(tekst, deel)


def start(c: Ctx, titel: str, items: list[Any], fn: Callable[[Ctx, Any], dict], naam: Callable[[Any], str],
          tegelijk: int = 4) -> dict:
    """Voert fn(ctx, item) uit voor elk item (tegelijk 'tegelijk' stuks). fn geeft een dict terug (komt in resultaten)."""
    kid = uuid.uuid4().hex[:12]
    k = {'id': kid, 'titel': titel, 'totaal': len(items), 'klaar': 0, 'ok': 0, 'fout': 0, 'bezig': True,
         'resultaten': [], 'start': time.time(), 'tenant': c.tid, 'bij': {}}
    with _lock:
        _KLUSSEN[kid] = k
        for oud in [i for i, x in _KLUSSEN.items() if not x['bezig'] and time.time() - x['start'] > 3600]:
            _KLUSSEN.pop(oud, None)

    def een(item: Any) -> None:
        sub = Ctx(c.staat, c.naam, c.tid)   # eigen log per item
        mij = {'naam': naam(item), 'stap': '', 'deel': 0.0}

        def _stap(tekst: str, deel: float | None = None) -> None:
            mij['stap'] = tekst
            if deel is not None:
                mij['deel'] = max(mij['deel'], min(0.95, float(deel)))
        sub._stap = _stap
        with _lock:
            k['bij'][id(mij)] = mij
        try:
            r = fn(sub, item) or {}
            res = {'naam': naam(item), 'ok': True, **r, 'log': sub.log}
            k['ok'] += 1
        except Exception as e:  # noqa: BLE001
            res = {'naam': naam(item), 'ok': False, 'fout': str(e)[:400], 'log': sub.log}
            k['fout'] += 1
            sub.L(f'FOUT {naam(item)}: {e}')
        with _lock:
            k['bij'].pop(id(mij), None)
            k['resultaten'].append(res)
            k['klaar'] += 1

    def alles() -> None:
        try:
            with ThreadPoolExecutor(max_workers=max(1, tegelijk)) as ex:
                list(ex.map(achtergrond_fn(een), items))
        finally:
            k['bezig'] = False
    threading.Thread(target=alles, daemon=True, name=f'klus-{kid}').start()
    return status_van(kid)


def status_van(kid: str) -> dict:
    k = _KLUSSEN.get(kid)
    if not k:
        return {'id': kid, 'bezig': False, 'onbekend': True}
    with _lock:
        nu = [dict(x) for x in k['bij'].values()]
    pct = 100 if not k['bezig'] else min(99, round(100 * (k['klaar'] + sum(x['deel'] for x in nu)) / max(1, k['totaal'])))
    return {**{x: v for x, v in k.items() if x not in ('start', 'bij')}, 'nu': nu, 'pct': pct, 'sec': int(time.time() - k['start'])}


@api('job.status')
def job_status(c: Ctx, b: dict) -> dict:
    return status_van(str(b.get('id') or ''))
