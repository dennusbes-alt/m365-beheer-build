"""Datto EDR opruimen: apparaten die niet meer in Datto RMM staan of lang niet gezien zijn, in bulk verwijderen (Bewaking > Datto EDR >
Per klant en apparaat). De collega kiest zelf de reden en welke apparaten; er gaat nooit iets vanzelf weg.

Twee opdrachten, precies zoals de knoppen in Datto EDR zelf (nagekeken in de API-beschrijving en de code van de console, 28-12-2026):
- POST /api/Agents/{id}/uninstall (body {}): de agent gaat van de computer af zodra die contact maakt; het apparaat verdwijnt daarna uit de lijst.
- DELETE /api/Agents/{id}: alleen uit de lijst (licentie direct vrij). Staat de agent nog op de computer en gaat die ooit weer aan, dan kan
  hij opnieuw in de lijst komen.
Datto: een apparaat dat langer dan 30 dagen stil is ('stale') kan niet meer worden gedeinstalleerd. Daarom: tot 30 dagen uninstall, daarna DELETE.
LET OP: DELETE /api/Agents zonder id verwijdert ALLE agents. Daarom alleen id's die in de net opgehaalde lijst staan, met een vaste vorm.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone

from . import h_edr as E
from .clients import ApiFout
from .clients import Draden as ThreadPoolExecutor
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_beheerder, is_sales

log = logging.getLogger('m365beheer')
STIL_NA = 30   # dagen: Datto noemt een apparaat daarna 'stale'; deinstalleren kan dan niet meer


def dagen_stil(heartbeat) -> int | None:
    """Hele dagen sinds het laatste contact van de agent; None = Datto geeft geen (bruikbare) datum."""
    if heartbeat in (None, ''):
        return None
    try:
        if isinstance(heartbeat, (int, float)):
            sec = heartbeat / 1000 if heartbeat > 1e11 else float(heartbeat)
        else:
            t = datetime.fromisoformat(str(heartbeat).replace('Z', '+00:00'))
            sec = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    return max(0, int((time.time() - sec) // 86400)) if sec > 0 else None


def _kaal(w) -> str:
    return re.sub(r'[^0-9a-z]', '', str(w or '').lower())


def _zelfde_klant(a: str, b: str) -> bool:
    a, b = _kaal(a), _kaal(b)
    return not a or not b or a in b or b in a   # 'Bakkerij Voorbeeld' en 'Bakkerij Voorbeeld B.V.'; onbekend = niet te zeggen


def rmm_lijst(vers: bool = False) -> list[dict] | None:
    """Alle Datto RMM-apparaten; None als RMM niet gekoppeld is, niet antwoordt of niets teruggeeft. Dan weten we het niet, en is
    'niet in RMM' dus ook niet te zeggen (anders zou bij een storing elk apparaat om verwijderen vragen)."""
    from . import h_rmm
    try:
        if not h_rmm._sleutels():
            return None
        return h_rmm._apparaten(vers) or None
    except ApiFout as e:
        log.info('Datto EDR opruimen: Datto RMM-apparaten niet opgehaald: %s', e)
        return None


def keur(agents: list[dict], rmm: list[dict] | None, klant_van) -> dict:
    """{agentId: {'inRmm': True|False|None, 'elders': site, 'rmm': apparaat|None}}.
    Eerst op het RMM-nummer dat de agent zelf meegeeft (data.rmmUid), anders op computernaam. Een RMM-apparaat dat via zijn nummer al bij
    een andere agent hoort telt niet mee op naam (dubbele oude registratie na een herinstallatie). Staat de naam alleen nog bij een
    andere klant in RMM, dan is dat waarschijnlijk een andere computer: 'elders' = die site."""
    if rmm is None:
        return {g['id']: {'inRmm': None, 'elders': '', 'rmm': None} for g in agents}
    op_uid = {_kaal(d['uid']): d for d in rmm if d.get('uid')}
    op_naam: dict = {}
    for d in rmm:
        op_naam.setdefault(E._host(d['name']), []).append(d)
    bezet = {_kaal(g.get('rmmUid')) for g in agents} & set(op_uid)
    uit = {}
    for g in agents:
        nr = _kaal(g.get('rmmUid'))
        d, elders = op_uid.get(nr) if nr else None, ''
        if not d:
            kand = op_naam.get(E._host(g['hostname']), []) if g['hostname'] else []
            if nr:   # het eigen nummer bestaat niet meer in RMM
                kand = [x for x in kand if _kaal(x['uid']) not in bezet]
                klant = klant_van(g)
                zelfde = [x for x in kand if _zelfde_klant(klant, x['site'])]
                if kand and not zelfde:
                    elders = kand[0]['site']
                kand = zelfde
            d = kand[0] if kand else None
        uit[g['id']] = {'inRmm': d is not None, 'elders': elders, 'rmm': d}
    return uit


def _een(g: dict) -> tuple[str, str]:
    """Eén agent verwijderen: ('weg'|'aangevraagd'|'fout', melding)."""
    kort = g['seenDays'] < STIL_NA if g.get('seenDays') is not None else bool(g.get('active'))
    pad = f"/api/Agents/{g['id']}"
    try:
        if kort:
            E._req('POST', pad + '/uninstall', body={})
            return 'aangevraagd', ''
        r = E._req('DELETE', pad)
        if isinstance(r, dict) and r.get('count') == 0:
            return 'fout', 'Datto EDR heeft niets verwijderd'
        return 'weg', ''
    except ApiFout as e:
        st = getattr(e, 'status', 0)
        if st == 404:
            return 'weg', ''
        if st in (401, 403):
            return 'recht', ''
        return 'fout', str(e)[:140]


@api('edr.opruimen')
def edr_opruimen(c: Ctx, b: dict) -> dict:
    """{ids, more?, before?: {weg, aangevraagd}}: apparaten uit Datto EDR verwijderen. De interface stuurt grote aantallen in porties.
    -> {gone: [id], requested: [id], failed: [id], errors: [tekst]}."""
    _zet_auth(c)
    if not (is_beheerder(c.staat) or is_sales(c.staat)):
        raise ApiFout('Apparaten uit Datto EDR verwijderen kan alleen de directie of sales.')
    ids = list(dict.fromkeys(str(x) for x in b.get('ids') or []))
    if not ids:
        raise ApiFout('Kies de apparaten.')
    if len(ids) > 50:
        raise ApiFout('Hooguit 50 apparaten per keer.')
    bekend = {g['id']: g for g in E._agents()}
    mee = [bekend[i] for i in ids if i in bekend and re.fullmatch(r'[0-9A-Za-z][0-9A-Za-z_-]*', i)]
    uit: dict = {'gone': [i for i in ids if i not in bekend], 'requested': [], 'failed': [], 'errors': []}
    geen_recht = False
    with ThreadPoolExecutor(max_workers=4) as ex:
        for g, (stand, fout) in zip(mee, ex.map(_een, mee)):
            if stand == 'weg':
                uit['gone'].append(g['id'])
                log.info('Datto EDR: %s verwijderd (%s dagen stil)', g['hostname'], g.get('seenDays'))
            elif stand == 'aangevraagd':
                uit['requested'].append(g['id'])
                g['marked'] = True
                log.info('Datto EDR: agent verwijderen van %s aangevraagd (%s dagen stil)', g['hostname'], g.get('seenDays'))
            else:
                geen_recht = geen_recht or stand == 'recht'
                uit['failed'].append(g['id'])
                if fout:
                    uit['errors'].append(f"{g['hostname']}: {fout}")
    item = E._CACHE.get('agents')
    if item and uit['gone']:   # meteen uit de bekende lijst, zonder alles opnieuw op te halen
        E._CACHE['agents'] = (item[0], [g for g in item[1] if g['id'] not in set(uit['gone'])])
    if geen_recht and not uit['gone'] and not uit['requested']:
        raise ApiFout('Datto EDR staat verwijderen niet toe met het API-token dat nu is ingesteld. Maak in Datto EDR een token aan met een '
                      'beheerdersaccount (Admin > Users & Tokens > API Tokens) en vul dat in bij Instellingen > Datto EDR.')
    if geen_recht:
        uit['errors'].append('een deel is geweigerd door Datto EDR (te weinig rechten)')
    if not b.get('more'):   # bij porties: alleen na de laatste een melding, met het totaal
        voor = b.get('before') or {}
        weg, aan = int(voor.get('gone') or 0) + len(uit['gone']), int(voor.get('requested') or 0) + len(uit['requested'])
        c.L(f'Datto EDR opgeruimd: {weg} apparaat/apparaten verwijderd' + (f'; bij {aan} gaat de agent van de computer zodra die aan staat' if aan else '') + '.')
    return uit
