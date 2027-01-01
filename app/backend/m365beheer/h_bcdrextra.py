"""Back-up: meldingen van een Datto BCDR-toestel en virtuele machines die er nu op draaien (openstaande virtualisaties). Alleen lezen.

GET /v1/bcdr/device/{serienummer}/alert (alleen _page) -> items {type, threshold, unit, dateTriggered, dateSent} en
GET /v1/bcdr/device/{serienummer}/vm-restores (_page, _perPage) -> items {restoreId, assetId, cpuCount, ramSize, networkName, ...}.
De beschrijving komt uit een module van derden (DattoBackupAPI), niet van Datto zelf: geeft de koppeling een onderdeel niet, dan zegt het scherm
dat rustig en blijft de rest werken.
"""
from __future__ import annotations

import logging
import re

from . import h_backup as B
from .clients import ApiFout, Draden as ThreadPoolExecutor
from .context import Ctx, api

log = logging.getLogger('m365beheer')
GEEFT_NIET = 'deze koppeling geeft dit niet'
SOORT = (('not seen', 'Toestel niet gezien'), ('offsite', 'Kopie naar de cloud loopt achter'), ('screenshot', 'Controle met schermafdruk mislukt'), ('local verification', 'Controle van de back-up mislukt'),
         ('backup', 'Back-up loopt achter of mislukt'), ('storage', 'Opslag raakt vol'), ('space', 'Opslag raakt vol'), ('disk', 'Probleem met een schijf'), ('raid', 'Probleem met een schijf'))
EENHEID = {'minute': 'minuten', 'hour': 'uur', 'day': 'dagen', 'percent': 'procent', '%': 'procent'}


def _alle(pad: str, params: dict, max_pag: int = 20) -> list[dict]:
    uit = []
    for n in range(1, max_pag + 1):
        j = B._datto_get(pad, {**params, '_page': n})
        rij = j if isinstance(j, list) else j.get('items') if isinstance(j, dict) else None
        if not isinstance(rij, list):
            raise ApiFout('Datto gaf een antwoord dat de app niet herkent.')
        uit += [x for x in rij if isinstance(x, dict)]
        if isinstance(j, list) or not rij or n >= int((j.get('pagination') or {}).get('totalPages') or 1):
            break
    return uit


def _melding(x: dict) -> dict:
    ruw = str(x.get('type') or '').strip()
    grens = ''
    if x.get('threshold') not in (None, ''):
        een = str(x.get('unit') or '')
        grens = f"grens: {x['threshold']} {next((nl for en, nl in EENHEID.items() if een.lower().startswith(en)), een)}".strip()
    t, s = B._tijd(x.get('dateTriggered')), B._tijd(x.get('dateSent'))
    return {'type': next((nl for en, nl in SOORT if en in ruw.lower()), ruw or 'Melding'), 'raw': ruw, 'limit': grens, 'at': t.isoformat() if t else '', 'sent': s.isoformat() if s else ''}


def _gb(mb) -> str:
    try:
        return f'{float(mb) / 1024:.1f}'.rstrip('0').rstrip('.').replace('.', ',') + ' GB'
    except (TypeError, ValueError):
        return ''


@api('bk.bcdr.extra')
def bcdr_extra(c: Ctx, b: dict) -> dict:
    """{serial}: meldingen en draaiende virtuele machines van een BCDR-toestel. Per onderdeel een eigen melding als het er niet is."""
    B._zet_auth(c)
    serie = str(b.get('serial') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{3,64}', serie):
        raise ApiFout('Het serienummer van dit toestel is niet bekend.')
    basis = f'/bcdr/device/{serie}'
    uit: dict = {'alerts': [], 'vms': [], 'notes': {}}

    def deel(sleutel: str, pad: str, params: dict) -> list[dict]:
        try:
            rijen = _alle(basis + pad, params)
        except ApiFout as e:
            log.info('Back-up BCDR %s: %s', sleutel, str(e)[:150])
            uit['notes'][sleutel] = GEEFT_NIET if e.status in (400, 401, 403, 404, 405) else str(e)[:200]
            return []
        if rijen:
            B._velden_loggen(f'BCDR-{sleutel}', rijen[0])
        return rijen
    with ThreadPoolExecutor(max_workers=2) as ex:
        fa, fv = ex.submit(deel, 'alerts', '/alert', {}), ex.submit(deel, 'vms', '/vm-restores', {'_perPage': 100})
        meld, vms = fa.result(), fv.result()
    namen = {}
    if vms:
        try:
            namen = {str(a.get('assetId')): str(a.get('name') or '') for a in B._datto_alle(basis + '/asset') if a.get('assetId') is not None}
        except ApiFout as e:
            log.info('Back-up BCDR: namen bij de virtualisaties: %s', str(e)[:120])
    uit['alerts'] = sorted((_melding(x) for x in meld), key=lambda x: x['at'], reverse=True)
    uit['vms'] = [{'id': x.get('restoreId'), 'name': namen.get(str(x.get('assetId'))) or (f"Onderdeel {x['assetId']}" if x.get('assetId') is not None else 'Onbekend onderdeel'),
                   'cpu': x.get('cpuCount'), 'ram': _gb(x.get('ramSize')), 'network': str(x.get('networkName') or '')} for x in vms]
    return uit
