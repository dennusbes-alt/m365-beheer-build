"""SOC van Kaseya SIEM (RocketCyber): de onderdrukkingsregels die daar echt aan staan, en de agents van de SOC. Alleen lezen.

Officiele API v3: GET /suppression/rules (status active|expired, page, pageSize <= 1000, accountId) en GET /agents (page, accountId). Er staat geen
voorbeeldantwoord bij; van /agents is alleen de oude vorm (v2) bekend. Daarom meerdere veldnamen proberen, de velden een keer loggen, en een
antwoord dat niet te herkennen is melden in plaats van 'er is niets'. NIET getest met een echte koppeling.
"""
from __future__ import annotations

import logging
import time

from . import h_siem as S
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
MAX_PAG = 60
ONLEESBAAR = 'de SOC gaf een antwoord dat de app niet herkent. Kijk in het portaal van Kaseya SIEM.'


def vergeet() -> None:
    _CACHE.clear()


def _rijen(d, *namen) -> list[dict]:
    for n in namen:
        if isinstance(d, dict) and isinstance(d.get(n), list):
            return [x for x in d[n] if isinstance(x, dict)]
    r = S._lijst(d)
    bekend = isinstance(d, list) or isinstance(d, dict) and (any(isinstance(w, list) for w in d.values()) or d.get('totalCount') == 0)   # leeg of onleesbaar is niet 'geen'
    if not r and not bekend:
        raise ApiFout(ONLEESBAAR)
    return r


def _alle(sl: dict, pad: str, params: dict, *namen) -> tuple[list[dict], bool]:
    """Alle pagina's; True als er meer zijn. Een herhaalde pagina (de API negeert 'page') telt niet dubbel."""
    uit, gezien = [], set()
    for n in range(1, MAX_PAG + 1):
        d = S._rc(sl, pad, {**params, 'page': n})
        deel = _rijen(d, *namen)
        nieuw = [x for x in deel if str(S._v(x, 'id', 'ruleId', 'agentId', standaard=repr(x))) not in gezien]
        gezien |= {str(S._v(x, 'id', 'ruleId', 'agentId', standaard=repr(x))) for x in nieuw}
        uit += nieuw
        try:
            paginas = int(d.get('totalPages') or 0) if isinstance(d, dict) else 0
        except (TypeError, ValueError):
            paginas = 0
        if not nieuw or (n >= paginas if paginas else len(deel) < int(params.get('pageSize') or 1)):
            return uit, False
    return uit, True


def _haal(sl: dict, pad: str, params: dict, *namen) -> tuple[list[dict], bool]:
    if sl.get('rcAccount'):
        try:
            return _alle(sl, pad, {**params, 'accountId': sl['rcAccount']}, *namen)
        except ApiFout as e:
            if e.status != 400:   # account-ID is van de partner zelf: zonder filter alle klanten (zoals bij de meldingen)
                raise
    return _alle(sl, pad, params, *namen)


def _per_platform(soort: str, vers: bool, haal, wat: str) -> dict:
    k = {p: sl for p, sl in S._koppeling().items() if sl.get('rcKey')}
    if not k:
        return {'configured': False, 'items': [], 'errors': []}
    uit, fouten = [], []
    for p, sl in k.items():
        item = _CACHE.get((soort, p, sl['rcKey']))
        if not item or vers or time.time() - item[0] > 300:
            try:
                rijen, meer = haal(sl)
            except ApiFout as e:
                fouten.append(f"{S.PLATFORMS[p]['naam']}: " + (f'deze koppeling geeft {wat} niet. Controleer de sleutel en de rechten bij Instellingen > Kaseya SIEM.' if e.status in (401, 403)
                                                                 else f'deze koppeling geeft {wat} niet.' if e.status == 404 else str(e)))
                continue
            item = _CACHE[(soort, p, sl['rcKey'])] = (time.time(), rijen, meer)
        uit += item[1]
        if item[2]:
            fouten.append(f"{S.PLATFORMS[p]['naam']}: er zijn er meer dan de app ophaalt. Kijk voor de rest in het portaal.")
    return {'configured': True, 'items': uit, 'errors': fouten}


def _klant(x: dict) -> str:
    w = S._v(x, 'accountName', 'account.accountName', 'account.name', 'customerName', 'customer.name', 'organization', 'accountPath', standaard='')
    if isinstance(w, list):
        w = w[-1] if w else ''
    if isinstance(w, dict):
        w = S._v(w, 'name', 'accountName', standaard='')
    if not w:
        nr = S._v(x, 'accountId', 'customerId', 'account.id', standaard='')
        w = f'klant {nr}' if nr not in ('', None) and not isinstance(nr, (list, dict)) else ''
    return str(w)


REGEL_BEKEND = {'id', 'ruleId', 'ruleName', 'name', 'title', 'status', 'state', 'accountId', 'accountName', 'account', 'customerId', 'customerName', 'organization', 'accountPath', 'startDate', 'stopDate',
                'endDate', 'expiresAt', 'expirationDate', 'modifiedBy', 'createdBy', 'updatedBy', 'updatedAt', 'createdAt', 'description', 'reason', 'note', 'notes', 'comment', 'appName', 'app', 'application'}


def _regel(x: dict) -> dict:
    S._log_velden('soc-onderdrukking', x)
    tot_iso, tot = S._tijd(S._v(x, 'stopDate', 'endDate', 'expiresAt', 'expirationDate')) if S._v(x, 'stopDate', 'endDate', 'expiresAt', 'expirationDate') else ('', '')
    bij = S._v(x, 'updatedAt', 'createdAt')
    st = str(S._v(x, 'status', 'state', standaard='') or '').lower()
    wie = S._v(x, 'modifiedBy', 'updatedBy', 'createdBy', standaard='')
    app = S._v(x, 'appName', 'application', 'app', standaard='')
    return {'id': str(S._v(x, 'id', 'ruleId', standaard='')), 'name': str(S._v(x, 'ruleName', 'name', 'title', standaard='') or 'Regel zonder naam'), 'customer': _klant(x),
            'reason': str(S._v(x, 'reason', 'description', 'note', 'notes', 'comment', standaard='') or '')[:1000], 'until': tot, 'untilIso': tot_iso, 'expired': st == 'expired',
            'by': str((S._v(wie, 'name', 'email', standaard='') if isinstance(wie, dict) else wie) or ''), 'changed': S._tijd(bij)[1] if bij else '',
            'app': str((S._v(app, 'name', standaard='') if isinstance(app, dict) else app) or ''),
            # wat de API nog meer geeft en de app niet kent: laten zien zoals het is
            'extra': [f'{k}: {w}'[:200] for k, w in x.items() if k not in REGEL_BEKEND and isinstance(w, (str, int, float)) and not isinstance(w, bool) and w != ''][:6]}


@api('siem.soc.regels')
def siem_soc_regels(c: Ctx, b: dict) -> dict:
    """{status: active|expired, fresh}: onderdrukkingsregels zoals ze nu bij de SOC staan."""
    _zet_auth(c)
    st = 'expired' if b.get('status') == 'expired' else 'active'

    def haal(sl):
        ruw, meer = _haal(sl, '/suppression/rules', {'status': st, 'pageSize': 1000}, 'rules', 'suppressionRules')
        return [{**_regel(x), 'expired': st == 'expired'} for x in ruw], meer
    r = _per_platform('regels-' + st, bool(b.get('fresh')), haal, 'de onderdrukkingsregels')
    return {'configured': r['configured'], 'rules': sorted(r['items'], key=lambda x: (x['customer'].lower(), x['name'].lower())), 'errors': r['errors']}


def _agent(x: dict) -> dict:
    S._log_velden('soc-agent', x)
    con = str(S._v(x, 'connectivity', 'status', standaard='') or '').lower()
    laatst = S._v(x, 'lastConnected', 'lastConnectedAt', 'lastSeen', 'updatedAt')
    return {'id': str(S._v(x, 'id', 'agentId', standaard='')), 'name': str(S._v(x, 'hostname', 'name', standaard='') or '?'), 'customer': _klant(x),
            'state': con if con in ('online', 'offline', 'isolated') else '', 'last': S._tijd(laatst)[1] if laatst else '',
            'os': ' '.join(str(w) for w in (S._v(x, 'family', 'platform', 'os', standaard=''), S._v(x, 'edition', standaard='')) if w and not isinstance(w, dict)),
            'version': str(S._v(x, 'agentVersion', standaard='') or ''), 'ip': str(S._v(x, 'ipv4Address', 'ip', 'ipAddress', standaard='') or '')}


@api('siem.soc.agents')
def siem_soc_agents(c: Ctx, b: dict) -> dict:
    """{fresh}: computers met een agent van de SOC, met of die nu verbinding heeft."""
    _zet_auth(c)

    def haal(sl):
        ruw, meer = _haal(sl, '/agents', {}, 'agents')
        return [_agent(x) for x in ruw], meer
    r = _per_platform('agents', bool(b.get('fresh')), haal, 'de agents')
    a = r['items']
    return {'configured': r['configured'], 'agents': sorted(a, key=lambda x: (x['customer'].lower(), x['name'].lower())), 'errors': r['errors'],
            'counts': {k: sum(1 for x in a if x['state'] == k) for k in ('online', 'offline', 'isolated')}}
