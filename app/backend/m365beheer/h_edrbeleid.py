"""Datto EDR: licenties (EDR en AV) per apparaat toewijzen/weghalen (ook in bulk), actieve policies per organisatie/klant,
een policy bewerken en snel exclusions toevoegen (ook vanuit een melding). Bewaking > Datto EDR, tabblad Policies en de apparaten.

De Datto EDR-API (LoopBack, voorheen Infocyte) heeft geen openbare documentatie. De omgeving beschrijft zichzelf wel in
/explorer/openapi.json: de app zoekt daarin de paden en velden voor licenties, policies en toewijzingen (`_doc`, `_ops`,
`_body_velden`) en logt die één keer ('Datto EDR API: ...'). Welke variant werkt wordt onthouden (`E._WERKT`).
Bekend uit de Datto-help: twee licenties per apparaat, EDR (policies Datto EDR, Ransomware Detection, Automated Response,
Microsoft Defender) en AV (policy Datto AV). AV weghalen verwijdert de AV-engine en maakt quarantaine onherstelbaar; handmatig
weghalen gaat voor automatisch toewijzen (daarna handmatig weer toewijzen). AV-exclusions: bestand, map (met \\ aan het eind,
recursief), proces (volledig pad) en hash (SHA-256, alleen Windows); * mag, niet in stationsletter/netwerkpad/omgevingsvariabelen.
NIET getest met een echte Datto EDR-omgeving: na het eerste gebruik het logboek bekijken ('Datto EDR API', 'policy: velden').
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time

from . import h_edr as E
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
SOORT_NL = {'av': 'AV (Datto AV)', 'edr': 'EDR'}
EXCL_SOORTEN = {'bestand': 'Bestand', 'map': 'Map', 'proces': 'Proces', 'hash': 'Hash (SHA-256)'}


# ---------------------------------------------------------------- de API van de eigen omgeving (swagger)
_DOC_LOCK = __import__('threading').Lock()


def _doc(wacht: float = 0) -> dict:
    """De API-beschrijving van de omgeving: /explorer/openapi.json (snel). De oude swagger.json bestaat bij Justdata wel maar antwoordt niet
    (time-out), die is alleen nog terugval. Lezen gaat op de achtergrond: wie hem nodig heeft krijgt wat er al is (anders leeg), met
    wacht = zoveel seconden wachten tot hij binnen is."""
    item = _CACHE.get('doc')
    if item and time.time() - item[0] < (6 * 3600 if item[1] else 60 if wacht else 900):
        return item[1]
    if _DOC_LOCK.acquire(blocking=False):
        klaar = _CACHE['doc-klaar'] = __import__('threading').Event()

        def lees():
            t, d = time.time(), {}
            for pad, duur in (('/explorer/openapi.json', 90), ('/explorer/swagger.json', 240)):
                try:
                    d = E._req('GET', pad, timeout=(10, duur), pogingen=1)
                    d = d if isinstance(d, dict) and d.get('paths') else {}
                except ApiFout as e:
                    log.info('Datto EDR %s niet gelezen (%.1f s): %s', pad, time.time() - t, e)
                    d = {}
                if d:
                    log.info('Datto EDR %s gelezen in %.1f s', pad, time.time() - t)
                    break
            if d and 'api' not in E._GELOGD:
                E._GELOGD.add('api')
                p = d.get('paths') or {}
                log.info('Datto EDR API: %d paden; licenties/policies/exclusions/organisaties/locaties: %s', len(p),
                         sorted(f"{m.upper()} {k}" for k, v in p.items() if re.search(r'licen|polic|exclu|suppress|organi|assign|locat', k, re.I)
                                for m in (v or {}) if m in ('get', 'post', 'put', 'patch', 'delete'))[:200])
            _CACHE['doc'] = (time.time(), d)
            klaar.set()
            _DOC_LOCK.release()
        __import__('threading').Thread(target=lees, daemon=True).start()
    if wacht and _CACHE.get('doc-klaar'):
        _CACHE['doc-klaar'].wait(wacht)
        item = _CACHE.get('doc')
    return (item or (0, {}))[1]


def _basis(d: dict) -> str:
    """Het begin van elk pad: basePath (swagger 2) of het pad in servers (OpenAPI 3); anders /api, want daar staat alles onder."""
    server = next((str(x.get('url') or '') for x in d.get('servers') or [] if isinstance(x, dict)), '')
    b = str(d.get('basePath') or re.sub(r'^https?://[^/]+', '', server)).strip('/')
    return '/' + (b or 'api')


def _ops(regex: str, methoden: tuple = ('get', 'post', 'put', 'patch', 'delete')) -> list[tuple[str, str, str]]:
    """[(METHODE, volledig pad, swagger-pad)] waarvan het pad op regex past."""
    d = _doc()
    b = _basis(d)
    uit = []
    for p, v in (d.get('paths') or {}).items():
        if not re.search(regex, p, re.I):
            continue
        for m in v or {}:
            if m in methoden:
                uit.append((m.upper(), p if p.startswith(b + '/') else b + p, p))
    return uit


def _schema(d: dict, s: dict | None, diepte: int = 0) -> dict:
    s = s or {}
    if '$ref' in s and diepte < 4:
        naam = s['$ref'].split('/')[-1]
        return _schema(d, (d.get('definitions') or {}).get(naam) or (d.get('components', {}).get('schemas') or {}).get(naam), diepte + 1)
    return s


def _body_velden(swagger_pad: str, methode: str) -> dict:
    """Velden (naam -> schema) van de body, of van form/query-parameters, van één operatie."""
    d = _doc()
    op = ((d.get('paths') or {}).get(swagger_pad) or {}).get(methode.lower()) or {}
    uit: dict = {}
    for prm in op.get('parameters') or []:
        if prm.get('in') == 'body':
            uit.update((_schema(d, prm.get('schema')).get('properties') or {}))
        elif prm.get('in') in ('formData', 'query') and prm.get('name') not in ('filter', 'access_token'):
            uit[prm['name']] = prm
    rb = (((op.get('requestBody') or {}).get('content') or {}).get('application/json') or {}).get('schema')
    if rb:
        uit.update(_schema(d, rb).get('properties') or {})
    return uit


def _enum(s: dict) -> list:
    return list(s.get('enum') or (s.get('items') or {}).get('enum') or [])


# ---------------------------------------------------------------- licenties
def _lic_kandidaten(aan: bool) -> list[tuple[str, str, str]]:
    """Operaties om een licentie toe te wijzen (aan) of weg te halen, de meest waarschijnlijke eerst."""
    alle = _ops(r'licen')
    if aan:
        ok = [o for o in alle if o[0] in ('POST', 'PUT', 'PATCH') and re.search(r'(?<!un)assign|allocat|add|grant|apply', o[2], re.I) and not re.search(r'unassign|remove|revoke', o[2], re.I)]
    else:
        ok = [o for o in alle if (o[0] in ('POST', 'PUT', 'PATCH') and re.search(r'unassign|remove|revoke|deallocat|release', o[2], re.I))
              or (o[0] == 'DELETE' and re.search(r'agent|device', o[2], re.I))]
    # alleen wat over apparaten gaat: de naam van het pad zegt dat, of er gaat een lijst met apparaten mee
    ok = [o for o in ok if re.search(r'agent|device', o[2], re.I) or any(_IDS.fullmatch(n) for n in _body_velden(o[2], o[0]))]
    return sorted(ok, key=lambda o: (not re.search(r'agent|device', o[2], re.I), '{' in o[2], len(o[2])))


LIC_ZELF = 'Wijs licenties toe of haal ze weg in Datto EDR zelf: Devices > kies de apparaten > Assign License of Unassign License.'


def licentie_stand(wacht: float = 15) -> dict:
    """Kan de app licenties toewijzen en weghalen in deze omgeving? {aan, uit: True/False/None (niet te zeggen), tekst}: voor de knoppen, vooraf."""
    if not _doc(wacht):
        return {'aan': None, 'uit': None, 'tekst': 'De app kan nu niet nagaan of licenties via de API te wijzigen zijn: Datto EDR gaf geen beschrijving van de API. '
                                                   'Probeer het over een paar minuten opnieuw. ' + LIC_ZELF}
    aan, uit = bool(_lic_kandidaten(True)), bool(_lic_kandidaten(False))
    tekst = '' if aan and uit else ('Deze Datto EDR-omgeving biedt via de API geen licentiebeheer aan. ' if not aan and not uit else
                                    f"Deze Datto EDR-omgeving kan via de API licenties niet {'weghalen' if aan else 'toewijzen'}. ") + LIC_ZELF
    return {'aan': aan, 'uit': uit, 'tekst': tekst}


_IDS = re.compile(r'(agent|device|host)?ids|agents|devices|hosts|targets', re.I)
_LICVELD = re.compile(r'type|product|licen|app|kind|module|feature', re.I)


def _lic_lijst(naam: str, s: dict) -> bool:
    return s.get('type') == 'array' or naam[-1:].lower() == 's'


def _lic_body(velden: dict, ids: list[str], soorten: list[str], een_id: str | None) -> dict:
    body: dict = {}
    for naam, s in velden.items():
        n = naam.lower()
        if _IDS.fullmatch(n):
            body[naam] = ids
        elif re.fullmatch(r'(agent|device|host)?id', n) and een_id:
            body[naam] = een_id
        elif _LICVELD.search(n):
            opties = _enum(s)
            w = [next((o for o in opties if E._lic_soort(o) == x), None) for x in soorten] if opties else ['AV' if x == 'av' else 'EDR' for x in soorten]
            if None in w:
                raise ApiFout(f"Datto EDR kent voor {naam} geen {' of '.join(SOORT_NL[x] for x, o in zip(soorten, w) if o is None)}-licentie (wel: {', '.join(map(str, opties))[:120]}).")
            body[naam] = w if _lic_lijst(naam, s) else w[0]
    if not body:   # geen velden bekend: de meest gebruikte vorm
        body = {'agentIds': ids, 'licenseTypes': ['AV' if x == 'av' else 'EDR' for x in soorten]}
    return body


def _lic_gezien(agent_ids: list[str], soorten: list[str], aan: bool) -> int:
    """Bij hoeveel van deze apparaten Datto EDR de gevraagde stand nu echt laat zien."""
    try:
        per = {g['id']: g['licenses'] for g in E._agents(vers=True)}
    except ApiFout as e:
        log.info('Datto EDR: licenties niet nagelezen: %s', e)
        return 0
    return sum(1 for i in agent_ids if i in per and all(per[i].get(s) is aan for s in soorten))


def licentie_actie(agent_ids: list[str], soorten: list[str], aan: bool) -> dict:
    stand = licentie_stand(95)
    kand = _lic_kandidaten(aan)
    sleutel = 'lic-aan' if aan else 'lic-uit'
    w = E._WERKT.get(sleutel)
    if w:
        kand = [k for k in kand if k[1] == w] + [k for k in kand if k[1] != w]
    if not kand:
        raise ApiFout(stand['tekst'])
    fouten = []
    for m, pad, sw in kand[:4]:
        velden = _body_velden(sw, m)
        # kan het veld maar een licentie bevatten, dan per licentie een opdracht
        rondes = [[x] for x in soorten] if any(_LICVELD.search(n) and not _IDS.fullmatch(n) and not _lic_lijst(n, s) for n, s in velden.items()) else [soorten]
        gedaan = 0
        try:
            if '{' in pad:   # per apparaat
                for aid in agent_ids:
                    p = re.sub(r'\{[^}]+\}', aid, pad, count=1)
                    for x in ([soorten] if m == 'DELETE' else rondes):
                        E._req(m, p, body=None if m == 'DELETE' else _lic_body(velden, [aid], x, aid))
                    gedaan += 1
            else:
                for x in rondes:
                    E._req(m, pad, body=_lic_body(velden, agent_ids, x, agent_ids[0] if len(agent_ids) == 1 else None))
                gedaan = len(agent_ids)
            if E._WERKT.get(sleutel) != pad:
                E._WERKT[sleutel] = pad
                log.info('Datto EDR licentie %s werkt via %s %s (velden %s)', 'toewijzen' if aan else 'weghalen', m, pad, sorted(velden)[:12])
            E._CACHE.pop('agents', None)
            return {'ok': _lic_gezien(agent_ids, soorten, aan), 'asked': gedaan, 'via': f'{m} {pad}'}
        except ApiFout as e:
            if gedaan:   # halverwege gestopt: zeggen hoever het kwam, niet opnieuw beginnen via een ander pad
                raise ApiFout(f'Gestopt na {gedaan} van de {len(agent_ids)} apparaten: {str(e)[:200]}', e.status) from e
            if e.status in (401, 403, 429) or (e.status or 0) >= 500:
                raise
            fouten.append(f'{m} {pad}: {str(e)[:160]}')
            log.info('Datto EDR licentie %s via %s %s: %s', 'toewijzen' if aan else 'weghalen', m, pad, e)
    raise ApiFout('Datto EDR weigerde de licentie-actie: ' + ' | '.join(fouten[:3]))


@api('edr.licentie')
def edr_licentie(c: Ctx, b: dict) -> dict:
    """{ids: [agentId], types: ['edr'|'av'], assign: bool}: licenties weghalen (standaard) of toewijzen, ook voor veel apparaten tegelijk."""
    _zet_auth(c)
    ids = list(dict.fromkeys(str(x) for x in b.get('ids') or [] if str(x).strip()))
    if len(ids) > 500:
        raise ApiFout(f'Kies hooguit 500 apparaten per keer (nu {len(ids)}). Er is nog niets gewijzigd.')
    soorten = [x for x in b.get('types') or [] if x in ('edr', 'av')]
    if not ids or not soorten:
        raise ApiFout('Kies minstens één apparaat en welke licentie (EDR en/of AV).')
    aan = bool(b.get('assign'))
    r = licentie_actie(ids, soorten, aan)
    c.L(f"Datto EDR: {' en '.join(SOORT_NL[s] for s in soorten)}-licentie {'toewijzen aan' if aan else 'weghalen bij'} {r['asked']} apparaat/apparaten aangevraagd; {r['ok']} al te zien in Datto EDR.")
    return r


# ---------------------------------------------------------------- policies
def _beleid_pad() -> str | None:
    kand = [o for o in _ops(r'polic', ('get',)) if '{' not in o[2] and not re.search(r'count|exist|change|assign|target|histor|templat|default', o[2], re.I)]
    kand.sort(key=lambda o: (not re.fullmatch(r'/(api/)?polic(y|ies)', o[1], re.I), len(o[1])))
    if kand:
        return kand[0][1]
    return '/api/Policies' if not _doc() else None


_BEKEND = ('/api/Policies', '/api/policies', '/api/Policy', '/api/policy')


def _ruw_beleid(vers: bool = False) -> list[dict]:
    """Eerst de gangbare paden direct (snel, zonder op swagger te wachten); pas als die niet bestaan de API-beschrijving."""
    item = _CACHE.get('beleid')
    if item and not vers and time.time() - item[0] < 60:
        return item[1]
    t = time.time()
    fouten = []
    kand = ([_CACHE['beleidpad']] if _CACHE.get('beleidpad') else []) + [p for p in _BEKEND if p != _CACHE.get('beleidpad')]
    for i, pad in enumerate(kand + ['swagger']):
        if pad == 'swagger':
            pad = _beleid_pad()
            if not pad or pad in kand:
                break
        try:
            r = E._alle(pad, None, None, 3000, timeout=(5, 30), pogingen=1)
        except ApiFout as e:
            fouten.append(f'{pad}: {str(e)[:120]}')
            if not re.match(r'Datto EDR (400|404)', str(e)):
                break   # geen 'bestaat niet' maar een andere fout (time-out, rechten): niet de hele lijst langs
            continue
        if r:
            E._log_velden('policy', r[0])
        log.info('Datto EDR policies: %d via %s in %.1f s', len(r), pad, time.time() - t)
        _CACHE['beleid'] = (time.time(), r)
        _CACHE['beleidpad'] = pad
        return r
    log.info('Datto EDR policies niet opgehaald (%.1f s): %s', time.time() - t, ' | '.join(fouten))
    raise ApiFout('Policies niet opgehaald uit Datto EDR: ' + (' | '.join(fouten[:3]) or 'de omgeving biedt via de API geen policies aan.'))


def _organisaties() -> dict:
    """id -> naam van de organisaties (10 min)."""
    item = _CACHE.get('orgs')
    if item and time.time() - item[0] < 600:
        return item[1]
    uit: dict = {}
    for pad in ['/api/Organizations', '/api/organizations']:
        try:
            r = E._req('GET', pad, params=E._flt(limit=1000), timeout=(5, 20), pogingen=1)
        except ApiFout:
            continue
        for x in r if isinstance(r, list) else (r.get('data') or []):
            if x.get('id') is not None:
                uit[str(x['id'])] = str(x.get('name') or x['id'])
        if uit:
            break
    _CACHE['orgs'] = (time.time(), uit)
    return uit


def _locaties_ruw() -> list[dict]:
    item = _CACHE.get('locs')
    if item and time.time() - item[0] < 600:
        return item[1]
    r: list = []
    for pad in ('/api/Locations', '/api/locations', '/api/targets'):
        try:
            j = E._req('GET', pad, params=E._flt(limit=1000), timeout=(5, 20), pogingen=1)
            r = j if isinstance(j, list) else (j.get('data') or [])
            if r:
                break
        except ApiFout:
            continue
    _CACHE['locs'] = (time.time(), r)
    return r


_LOC_REL = ('/api/Locations/{id}/policies', '/api/locations/{id}/policies', '/api/targets/{id}/policies', '/api/Locations/{id}/policyAssignments',
            '/api/targets/{id}/policyAssignments', '/api/Locations/{id}/assignedPolicies')
_ORG_REL = ('/api/Organizations/{id}/policies', '/api/organizations/{id}/policies', '/api/Organizations/{id}/policyAssignments')
_POL_REL = ('/api/Policies/{id}/locations', '/api/Policies/{id}/targets', '/api/Policies/{id}/targetGroups', '/api/Policies/{id}/assignments')
_LIJST = ('/api/PolicyAssignments', '/api/policyAssignments', '/api/LocationPolicies', '/api/PolicyLocations', '/api/TargetPolicies', '/api/PolicyTargets')


def _probeer(pad: str):
    try:
        j = E._req('GET', pad, params=E._flt(limit=1000), timeout=(5, 15), pogingen=1)
        return j if isinstance(j, list) else (j.get('data') if isinstance(j, dict) and isinstance(j.get('data'), list) else None)
    except ApiFout:
        return None


def _pid(x) -> str:
    return str(E._v(x, 'policyId', 'policy.id', 'id', standaard='') if isinstance(x, dict) else x)


def _per(relaties: tuple, ids: list[str], soort: str) -> list[dict]:
    """Relatie per locatie/organisatie: de eerste route die bij de eerste id een lijst geeft, dan voor alle id's (4 tegelijk)."""
    if not ids:
        return []
    werkend = E._WERKT.get(f'rel-{soort}')
    for rel in ([werkend] if werkend else []) + [r for r in relaties if r != werkend]:
        eerste = _probeer(rel.replace('{id}', ids[0]))
        if eerste is None:
            continue
        if E._WERKT.get(f'rel-{soort}') != rel:
            E._WERKT[f'rel-{soort}'] = rel
            log.info('Datto EDR policies per %s via %s (voorbeeld: %s)', soort, rel, sorted(eerste[0].keys())[:20] if eerste and isinstance(eerste[0], dict) else eerste[:3])
        from .clients import Draden
        with Draden(max_workers=4) as ex:
            res = list(ex.map(lambda i: (i, _probeer(rel.replace('{id}', i)) or []), ids[1:]))
        uit = []
        for i, lijst in [(ids[0], eerste)] + res:
            veld = 'organizationId' if soort == 'organisatie' else 'locationId'
            uit += [{'policyId': _pid(x), veld: i} for x in lijst if _pid(x)]
        return uit
    return []


def _toewijzingen(policies: list[dict] | None = None, locs: list[dict] | None = None, orgs: dict | None = None) -> list[dict]:
    """Welke policy bij welke locatie (bij Justdata = de klanten onder 'Default RMM Organization') of organisatie hoort. De policies
    zelf hebben geen toewijzingsveld; Datto EDR houdt dat bij als relatie. Gangbare routes, de werkende onthouden; 10 min."""
    item = _CACHE.get('toew')
    if item and time.time() - item[0] < 600:
        return item[1]
    t = time.time()
    uit: list = []
    for pad in _LIJST:   # een aparte lijst met alle toewijzingen
        r = _probeer(pad)
        if r:
            E._log_velden('policy-toewijzing', r[0])
            uit = [{'policyId': _pid(x), 'locationId': str(E._v(x, 'locationId', 'targetGroupId', 'targetId', standaard='') or ''),
                    'organizationId': str(E._v(x, 'organizationId', 'orgId', standaard='') or '')} for x in r]
            break
    if not uit:
        uit = _per(_LOC_REL, [str(x['id']) for x in locs or [] if x.get('id') is not None], 'locatie') \
              + _per(_ORG_REL, list(orgs or {}), 'organisatie')
    if not uit and policies:   # andersom: per policy de locaties
        for rel in _POL_REL:
            eerste = _probeer(rel.replace('{id}', str(policies[0]['id'])))
            if eerste is None:
                continue
            log.info('Datto EDR locaties per policy via %s', rel)
            for pol in policies:
                for x in (_probeer(rel.replace('{id}', str(pol['id']))) or []):
                    lid = str(E._v(x, 'id', 'locationId', 'targetGroupId', standaard='') if isinstance(x, dict) else x)
                    uit.append({'policyId': str(pol['id']), 'locationId': lid})
            break
    if not uit:
        doc = _doc()   # de API-beschrijving (als die op de achtergrond al binnen is)
        for m, pad, sw in _ops(r'polic\w*assign|assign\w*polic|polic\w*target|target\w*polic|locat\w*polic', ('get',)) if doc else []:
            if '{' not in sw:
                r = _probeer(pad)
                if r:
                    uit = [{'policyId': _pid(x), 'locationId': str(E._v(x, 'locationId', 'targetGroupId', standaard='') or '')} for x in r]
                    break
        if 'geen-toew' not in E._GELOGD:
            E._GELOGD.add('geen-toew')
            log.info('Datto EDR: koppeling policy -> locatie nog niet gevonden; data-velden policy %s, locatie %s',
                     sorted(((policies or [{}])[0].get('data') or {}).keys())[:25] if isinstance((policies or [{}])[0].get('data'), dict) else type((policies or [{}])[0].get('data')).__name__,
                     sorted(((locs or [{}])[0].get('data') or {}).keys())[:25] if isinstance((locs or [{}])[0].get('data'), dict) else type((locs or [{}])[0].get('data')).__name__)
    log.info('Datto EDR toewijzingen: %d in %.1f s', len(uit), time.time() - t)
    _CACHE['toew'] = (time.time(), uit)
    return uit


def _ids(w) -> list[str]:
    if w is None:
        return []
    if isinstance(w, (list, tuple)):
        return [str(x.get('id') if isinstance(x, dict) else x) for x in w if x is not None]
    if isinstance(w, dict):
        return [str(w.get('id'))] if w.get('id') is not None else []
    return [str(w)]


def _soort(p: dict) -> str:
    t = ' '.join(str(E._v(p, k, standaard='') or '') for k in ('typeName', 'type', 'policyType', 'kind', 'category', 'product', 'name'))
    for r_, l in ((r'ransom', 'Ransomware Detection'), (r'defender', 'Microsoft Defender'), (r'automat|response', 'Automated Response'),
                  (r'antivirus|\bav\b|datto ?av|epp', 'Datto AV'), (r'edr|detect|hunt', 'Datto EDR')):
        if re.search(r_, t, re.I):
            return l
    return str(E._v(p, 'typeName', 'type', 'policyType', standaard='') or 'Policy')


def _excl_lijsten(p, pad: str = '') -> list[tuple[str, list]]:
    """Alle lijsten met exclusions in een policy: [(pad, lijst)], bijv. ('exclusions', [...]) of ('settings.av.exclusions', [...])."""
    uit = []
    if isinstance(p, dict):
        for k, w in p.items():
            q = f'{pad}.{k}' if pad else k
            if isinstance(w, list) and re.search(r'exclu|whitelist|allow', k, re.I):
                uit.append((q, w))
            elif isinstance(w, dict) and pad.count('.') < 4:
                uit += _excl_lijsten(w, q)
    return uit


def _vorm_beleid(p: dict, loc_naam: dict, loc_org: dict, orgs: dict, toew: list) -> dict:
    pid = str(E._v(p, 'id', standaard=''))
    org_ids = _ids(E._v(p, 'organizationId', 'orgId', 'organizationIds', 'organizations', standaard=None))
    loc_ids = _ids(E._v(p, 'locationId', 'locationIds', 'locations', 'targetGroupId', 'targetGroupIds', 'targets', 'targetIds', standaard=None))
    for t in toew:   # aparte toewijzingenlijst
        if str(E._v(t, 'policyId', 'policy.id', standaard='')) == pid:
            org_ids += _ids(E._v(t, 'organizationId', 'orgId', standaard=None))
            loc_ids += _ids(E._v(t, 'locationId', 'targetGroupId', 'targetId', standaard=None))
    aan = E._v(p, 'enabled', 'active', 'isEnabled', 'isActive', standaard=None)
    aan = True if aan is None else bool(aan) and not re.search(r'disab|inactive|uit', str(E._v(p, 'status', standaard='')), re.I)
    if p.get('disabled') is True:
        aan = False
    # toegewezen aan locaties (bij Justdata = klanten): die tonen; alleen aan een organisatie: de organisatie (niet allebei, anders dubbel)
    klanten = sorted({loc_naam[i] for i in loc_ids if i in loc_naam}) or sorted({f"{orgs.get(i, f'Organisatie {i}')} · alle locaties" for i in org_ids})
    excl = sum(len(l) for _, l in _excl_lijsten(p))
    return {'id': pid, 'name': str(E._v(p, 'name', 'title', standaard='Policy')), 'type': _soort(p), 'enabled': aan,
            'description': str(E._v(p, 'description', standaard='') or '')[:300],
            'orgIds': sorted(set(org_ids) | {loc_org[i] for i in loc_ids if loc_org.get(i)}), 'locationIds': sorted(set(loc_ids)),
            'assignedTo': klanten, 'global': bool(E._v(p, 'global', 'isGlobal', 'isDefault', 'default', standaard=False)),
            'exclusions': excl, 'updated': E._tijd(E._v(p, 'updatedOn', 'modifiedOn', 'updatedAt', 'createdOn', standaard=''))}


@api('edr.beleid.lijst')
def edr_beleid_lijst(c: Ctx, b: dict) -> dict:
    """Policies per organisatie/klant: welke actief zijn (aan en toegewezen), met soort, toewijzing en aantal exclusions."""
    _zet_auth(c)
    if not E._sleutels():
        return {'configured': False, 'groups': []}
    t = time.time()
    from .clients import Draden
    with Draden(max_workers=3) as ex:
        f_l, f_o = ex.submit(_locaties_ruw), ex.submit(_organisaties)
        ruw = _ruw_beleid(bool(b.get('fresh')))
        locs, orgs = f_l.result(), f_o.result()
    heeft = any(E._v(p, 'organizationId', 'orgId', 'organizationIds', 'organizations', 'locationId', 'locationIds', 'locations', 'targetGroupId',
                     'targetGroupIds', 'targets', 'targetIds', standaard=None) is not None for p in ruw)
    toew = [] if heeft else _toewijzingen(ruw, locs, orgs)
    log.info('Datto EDR policylijst klaar in %.1f s (%d policies, %d locaties, %d organisaties)', time.time() - t, len(ruw), len(locs), len(orgs))
    loc_naam = {str(x['id']): str(x.get('name') or x['id']) for x in locs if x.get('id') is not None}
    loc_org = {str(x['id']): str(x.get('organizationId')) for x in locs if x.get('id') is not None and x.get('organizationId') is not None}
    lijst = [_vorm_beleid(p, loc_naam, loc_org, orgs, toew) for p in ruw]
    groepen: dict = {}
    zonder = not any(p['assignedTo'] for p in lijst)   # koppeling policy -> locatie (nog) onbekend: dan per soort
    for p in lijst:
        namen = [p['type']] if zonder else (p['assignedTo'] or (['Standaard (nieuwe locaties)'] if p['global'] else ['Niet toegewezen']))
        for n in namen:
            groepen.setdefault(n, []).append(p)
    uit = [{'name': n, 'policies': sorted(v, key=lambda p: (not p['enabled'], p['type'], p['name'].lower())),
            'active': sum(1 for p in v if p['enabled']), 'org': '· alle locaties' in n} for n, v in groepen.items()]
    # eerst organisatiebrede policies (gelden voor alle klanten), dan de klanten op naam, 'Niet toegewezen' achteraan
    uit.sort(key=lambda g: (g['name'] == 'Niet toegewezen', not g['org'], g['name'].lower()))
    return {'configured': True, 'groups': uit, 'policies': lijst, 'count': len(lijst), 'at': time.strftime('%H:%M'),
            'path': _CACHE.get('beleidpad') or '', 'unassigned': zonder, 'locations': len(loc_naam)}


def _een(pid: str) -> tuple[str, dict]:
    if not _CACHE.get('beleidpad'):
        _ruw_beleid()   # bepaalt het werkende pad (snel, zonder swagger)
    pad = _CACHE.get('beleidpad') or '/api/Policies'
    try:
        p = E._req('GET', f'{pad}/{pid}', timeout=(5, 30), pogingen=2)
    except ApiFout:
        p = next((x for x in _ruw_beleid(True) if str(x.get('id')) == str(pid)), None)
    if not p:
        raise ApiFout('Policy niet gevonden in Datto EDR.')
    return pad, p


@api('edr.beleid')
def edr_beleid(c: Ctx, b: dict) -> dict:
    """{id}: één policy, helemaal (om te bewerken), met de exclusion-lijsten en de soorten exclusions."""
    _zet_auth(c)
    pid = str(b.get('id') or '')
    if not pid:
        raise ApiFout('Kies de policy.')
    _, p = _een(pid)
    return {'policy': p, 'type': _soort(p), 'exclusionLists': [{'path': k, 'count': len(v)} for k, v in _excl_lijsten(p)],
            'kinds': EXCL_SOORTEN}


_VAST = {'id', 'createdOn', 'createdBy', 'updatedOn', 'updatedBy', 'modifiedOn', 'createdAt', 'updatedAt', 'version', 'organizationId'}


def _gewijzigd(oud: dict, nieuw: dict) -> dict:
    return {k: v for k, v in nieuw.items() if k not in _VAST and oud.get(k) != v}


def _opslaan(pad: str, pid: str, oud: dict, nieuw: dict) -> dict:
    """Alleen de gewijzigde velden: PATCH {pad}/{id}; weigert de omgeving dat, dan PUT met de hele policy."""
    gewijzigd = _gewijzigd(oud, nieuw)
    if not gewijzigd:
        return oud
    fouten = []
    for m, body in (('PATCH', gewijzigd), ('PUT', {**oud, **gewijzigd})):
        if E._WERKT.get('beleid') and E._WERKT['beleid'] != m and m == 'PATCH':
            continue
        try:
            r = E._req(m, f'{pad}/{pid}', body=body)
            E._WERKT['beleid'] = m
            _CACHE.pop('beleid', None)
            return r if isinstance(r, dict) and r else {**oud, **gewijzigd}
        except ApiFout as e:
            fouten.append(f'{m}: {str(e)[:200]}')
            log.info('Datto EDR policy %s opslaan via %s: %s', pid, m, e)
    raise ApiFout('Datto EDR weigerde de wijziging: ' + ' | '.join(fouten))


@api('edr.beleid.opslaan')
def edr_beleid_opslaan(c: Ctx, b: dict) -> dict:
    """{id, policy}: de bewerkte policy opslaan (alleen gewijzigde velden gaan naar Datto EDR)."""
    _zet_auth(c)
    pid = str(b.get('id') or '')
    nieuw = b.get('policy')
    if not isinstance(nieuw, dict):
        raise ApiFout('Geen policy om op te slaan.')
    pad, oud = _een(pid)
    if not _gewijzigd(oud, nieuw):
        return {'policy': oud, 'unchanged': True}
    r = _opslaan(pad, pid, oud, nieuw)
    c.L(f"Datto EDR-policy '{E._v(oud, 'name', standaard=pid)}' gewijzigd.")
    return {'policy': r}


def _excl_kies(lijsten: list[tuple[str, list]], soort: str) -> str | None:
    """De lijst die bij dit soort past (bijv. processExclusions), anders de algemene lijst; None = deze policy heeft er geen."""
    echt = [k for k, _ in lijsten if re.search(r'exclu|whitelist', k.split('.')[-1], re.I)]
    pat = {'bestand': r'file|path', 'map': r'folder|path|dir', 'proces': r'proc', 'hash': r'hash|sha'}[soort]
    return (next((k for k in echt if re.search(pat, k.split('.')[-1], re.I)), None)
            or next((k for k in echt if not re.search(r'file|path|folder|dir|proc|hash|sha|exten|cert|domain|ip', k.split('.')[-1], re.I)), None))


def _excl_heeft(lijst: list, waarde: str) -> bool:
    return any(waarde.lower() == str(w).strip().lower() for x in lijst for w in (x.values() if isinstance(x, dict) else [x]))


def _excl_item(lijst: list, soort: str, waarde: str, notitie: str):
    """Nieuw exclusion-item in dezelfde vorm als de bestaande (tekst, of object met type + pad/waarde)."""
    voorbeeld = next((x for x in lijst if x is not None), None)
    if isinstance(voorbeeld, str):
        return waarde
    if isinstance(voorbeeld, dict):
        tk = next((k for k in voorbeeld if re.fullmatch(r'type|kind|exclusionType|category', k, re.I)), 'type')
        vk = next((k for k in voorbeeld if re.fullmatch(r'path|value|hash|pattern|item|name', k, re.I)), 'path')
        bestaand = {str(x.get(tk)) for x in lijst if isinstance(x, dict) and x.get(tk) is not None}
        patroon = {'bestand': r'file', 'map': r'folder|dir', 'proces': r'proc', 'hash': r'hash|sha'}[soort]
        tw = next((t for t in bestaand if re.search(patroon, t, re.I)), None)
        if tw is None:   # nog niet gebruikt: zelfde schrijfwijze als de bestaande (hoofdletters of niet)
            basis = {'bestand': 'file', 'map': 'folder', 'proces': 'process', 'hash': 'hash'}[soort]
            tw = basis.upper() if any(t.isupper() for t in bestaand) else basis.capitalize() if any(t[:1].isupper() for t in bestaand) else basis
        item = {tk: tw, vk: waarde}
        nk = next((k for k in voorbeeld if re.fullmatch(r'note|comment|description|reason', k, re.I)), None)
        if nk and notitie:
            item[nk] = notitie
        return item
    return {'type': {'bestand': 'file', 'map': 'folder', 'proces': 'process', 'hash': 'hash'}[soort], 'path': waarde, **({'comment': notitie} if notitie else {})}


def _zet_diep(d: dict, pad: str, w) -> None:
    delen = pad.split('.')
    for k in delen[:-1]:
        d = d.setdefault(k, {})
    d[delen[-1]] = w


def _haal_diep(d: dict, pad: str):
    for k in pad.split('.'):
        d = (d or {}).get(k) if isinstance(d, dict) else None
    return d


def _excl_waarde(soort: str, w: str) -> str:
    w = str(w or '').strip().strip('"')
    if not w:
        raise ApiFout('Vul het pad, het proces of de hash in.')
    if soort == 'hash':
        if not re.fullmatch(r'[0-9a-fA-F]{64}', w):
            raise ApiFout('Vul de vingerafdruk (SHA-256) van het bestand volledig in: 64 tekens, alleen cijfers en de letters a t/m f.')
        return w.lower()
    if re.match(r'^(\\\\|%)', w) or re.match(r'^\*:', w):
        raise ApiFout('Geen netwerkpad, omgevingsvariabele of * als stationsletter (dat ondersteunt Datto AV niet).')
    if soort == 'map':
        streep = '/' if w.startswith('/') else '\\'   # Mac en Linux: /map/
        w = w if w.endswith(streep) else w.rstrip('/\\') + streep   # een map heeft een streep aan het eind (en geldt dan ook voor alles eronder)
    if soort in ('bestand', 'proces') and w.endswith(('\\', '/')):
        raise ApiFout('Een bestand of proces eindigt niet op \\ of / (kies Map voor een map).')
    return w


def _te_ruim(soort: str, w: str) -> str:
    """Waarom een automatische uitzondering te gevaarlijk is ('' = in orde): zo'n plek of programma kan een aanvaller ook gebruiken."""
    if soort == 'hash':
        return ''
    if re.search(r'\\(powershell(_ise)?|pwsh|cmd|wscript|cscript|mshta|rundll32|regsvr32|wmic|certutil|msbuild|explorer|svchost)\.exe$', w, re.I):
        return 'Dit programma hoort bij Windows en kan alles uitvoeren. Een uitzondering hiervoor zet de beveiliging feitelijk uit.'
    basis = re.sub(r'[^\\/]*\*.*$', '', w)   # alles voor het eerste sterretje
    if soort == 'map' or '*' in w:
        if re.match(r'^[a-z]:\\(|windows\\.*|users\\([^\\]+\\)?([^\\]+\\)?|program files( \(x86\))?\\|programdata\\)$', basis, re.I) or re.search(r'\\(temp|tmp|downloads|startup|inetcache)\\', basis, re.I):
            return 'Deze map is te ruim: er kan ook iets kwaadaardigs in terechtkomen. Kies alleen het bestand zelf.'
    return ''


def _auto_beleid(c: Ctx, b: dict) -> dict:
    """{hostname, agentId?} of {locationId}: het beleid dat voor deze computer (klant) geldt, zonder dat iemand hoeft te kiezen.
    {ids, names, customers: [naam], shared, reason}. Het meest eigen beleid wint: van de klant zelf, anders van de organisatie, anders het algemene.
    Nooit gokken: is het niet zeker, dan ids leeg met de reden in gewone taal."""
    leeg = {'ids': [], 'names': [], 'customers': [], 'shared': False}
    loc = str(b.get('locationId') or '')
    if not loc:
        g, _reden = E.Agenten(E._agents()).strikt(b.get('hostname'), b.get('agentId'))
        loc = str((g or {}).get('locationId') or (g or {}).get('targetGroupId') or '')
        if not loc:
            return {**leeg, 'reason': 'De app kan niet met zekerheid zien bij welke klant deze computer hoort in Datto EDR.'}
    lijst = edr_beleid_lijst(c, {}).get('policies') or []
    ruw = {str(x.get('id')): x for x in _ruw_beleid()}
    locs = {str(x['id']): x for x in _locaties_ruw() if x.get('id') is not None}
    org = str((locs.get(loc) or {}).get('organizationId') or '')
    past = [p for p in lijst if p['enabled'] and p['type'] == 'Datto AV' and _excl_kies(_excl_lijsten(ruw.get(p['id']) or {}), 'bestand')]
    van_klant = [p for p in past if loc in p['locationIds']]
    van_org = [p for p in past if not p['locationIds'] and org and org in p['orgIds']]
    gekozen = van_klant or van_org or [p for p in past if p['global'] and not p['locationIds']]
    if not gekozen:
        return {**leeg, 'reason': 'Voor deze klant staat er geen Datto AV-beleid aan waar een uitzondering in past.'}
    raakt = set().union(*(set(p['locationIds']) for p in gekozen)) if van_klant else {i for i, x in locs.items() if not van_org or str(x.get('organizationId') or '') == org}
    namen = sorted({str((locs.get(i) or {}).get('name') or 'onbekende klant') for i in raakt | {loc}}, key=str.lower)
    return {'ids': [p['id'] for p in gekozen], 'names': [p['name'] for p in gekozen], 'customers': namen, 'shared': len(namen) > 1, 'reason': ''}


@api('edr.exclusie')
def edr_exclusie(c: Ctx, b: dict) -> dict:
    """{auto: true, hostname, agentId? | locationId, kind: bestand|map|proces|hash, value, note?}: de app kiest zelf het beleid (v2.170; een medewerker
    hoeft niet te weten wat een policy is). Of {policyIds: [id], ..., list?}: zelf gekozen policies. Bestaat de exclusion al, dan niets dubbel."""
    _zet_auth(c)
    soort = b.get('kind')
    if soort not in EXCL_SOORTEN:
        raise ApiFout('Kies het soort exclusion: bestand, map, proces of hash.')
    waarde = _excl_waarde(soort, b.get('value'))
    ids = [str(x) for x in (b.get('policyIds') or ([b['policyId']] if b.get('policyId') else []))][:50]
    if b.get('auto'):
        if (fout := _te_ruim(soort, waarde)):
            raise ApiFout(fout)
        auto = _auto_beleid(c, b)
        if not auto['ids']:
            raise ApiFout(auto['reason'] + ' Er is niets gewijzigd. Vraag de tweede lijn om de uitzondering te maken.')
        if auto['shared'] and soort == 'map':
            raise ApiFout(f"Dit beleid geldt voor {len(auto['customers'])} klanten. Een hele map overslaan voor al die klanten is te ruim. Kies alleen het bestand zelf, of vraag de tweede lijn.")
        ids = auto['ids']
    if not ids:
        raise ApiFout('Kies de policy (meestal de Datto AV-policy van de klant).')
    klaar, fouten = [], []
    try:
        alle = _ruw_beleid()
    except ApiFout:
        alle = []
    for pid in ids:
        naam = next((str(E._v(x, 'name', 'title', standaard='')) for x in alle if str(x.get('id')) == pid), '') or 'deze policy'
        try:
            pad, oud = _een(pid)
            naam = str(E._v(oud, 'name', 'title', standaard=naam))
            nieuw = copy.deepcopy(oud)
            lijsten = _excl_lijsten(nieuw)
            lp = b.get('list') if b.get('list') in [k for k, _ in lijsten] else _excl_kies(lijsten, soort)
            if not lp:   # zelf een lijst verzinnen lijkt te lukken, maar Datto doet er dan niets mee
                raise ApiFout(f"deze policy heeft geen lijst met exclusions waar een {EXCL_SOORTEN[soort].lower()} in past. Kies de Datto AV-policy van de klant, of voeg hem toe in Datto EDR zelf.")
            lijst = list(_haal_diep(nieuw, lp) or [])
            if _excl_heeft(lijst, waarde):
                klaar.append({'id': pid, 'name': naam, 'already': True})
                continue
            # een lege lijst laat niet zien welke vorm Datto verwacht: dan de vorm uit een andere policy
            vorm = lijst or next((w for w in (_haal_diep(x, lp) for x in alle) if isinstance(w, list) and w), None)
            if not vorm:
                raise ApiFout('er staat nog nergens een exclusion, dus de app weet niet in welke vorm Datto EDR hem wil. Voeg de eerste toe in Datto EDR zelf; daarna kan het hier.')
            lijst.append(_excl_item(vorm, soort, waarde, str(b.get('note') or '')[:200]))
            _zet_diep(nieuw, lp, lijst)
            _opslaan(pad, pid, oud, nieuw)
            if not _excl_heeft(_haal_diep(_een(pid)[1], lp) or [], waarde):   # nalezen
                raise ApiFout('Datto EDR nam de wijziging aan, maar de exclusion staat er niet in. Voeg hem toe in Datto EDR zelf.')
            klaar.append({'id': pid, 'name': naam, 'list': lp})
        except ApiFout as e:
            fouten.append(f'{naam}: {str(e)[:260]}')
    nieuw_bij = [str(k['name']) for k in klaar if not k.get('already')]
    if nieuw_bij:
        c.L(f"Datto EDR: exclusion ({EXCL_SOORTEN[soort]}) {waarde} toegevoegd aan {', '.join(nieuw_bij)}.")
    if fouten and not klaar:
        raise ApiFout('; '.join(fouten))
    return {'done': klaar, 'errors': fouten, 'value': waarde}


@api('edr.exclusie.weg')
def edr_exclusie_weg(c: Ctx, b: dict) -> dict:
    """{policyId, list, index, item}: één exclusion uit een policy halen. item = de regel zoals die op het scherm stond: heeft een collega de lijst
    intussen gewijzigd, dan wijst de index een andere aan."""
    _zet_auth(c)
    pid, lp, i = str(b.get('policyId') or ''), str(b.get('list') or ''), b.get('index')
    if not pid or not lp or not isinstance(i, int):
        raise ApiFout('Kies de exclusion die weg moet.')
    pad, oud = _een(pid)
    nieuw = copy.deepcopy(oud)
    lijst = list(_haal_diep(nieuw, lp) or [])
    if not 0 <= i < len(lijst):
        raise ApiFout('Deze exclusion bestaat niet (meer); vernieuw de policy.')
    if 'item' in b and lijst[i] != b['item']:
        raise ApiFout('De exclusions van deze policy zijn intussen gewijzigd. Er is niets weggehaald; open de policy opnieuw.')
    weg = lijst.pop(i)
    _zet_diep(nieuw, lp, lijst)
    _opslaan(pad, pid, oud, nieuw)
    if (_haal_diep(_een(pid)[1], lp) or []).count(weg) > lijst.count(weg):   # nalezen
        raise ApiFout('Datto EDR nam de wijziging aan, maar de exclusion staat er nog in. Haal hem weg in Datto EDR zelf.')
    c.L(f"Datto EDR: exclusion {json.dumps(weg)[:120]} uit '{E._v(oud, 'name', standaard=pid)}' gehaald.")
    return {'ok': True}


@api('edr.beleid.voor')
def edr_beleid_voor(c: Ctx, b: dict) -> dict:
    """{hostname, agentId? | locationId}: 'auto' = het beleid dat de app zelf kiest en voor welke klanten het geldt; 'customers' = keuzelijst als er
    geen computer bekend is; 'policies' = de policies die op dit apparaat van toepassing zijn (via zijn locatie/organisatie), AV-policies eerst; voor
    'Exclusion maken' vanuit een melding."""
    _zet_auth(c)
    lijst = edr_beleid_lijst(c, {}).get('policies') or []
    klanten = sorted(({'id': str(x['id']), 'name': str(x.get('name') or x['id'])} for x in _locaties_ruw() if x.get('id') is not None), key=lambda x: x['name'].lower())
    if not b.get('hostname') and not b.get('locationId'):
        return {'policies': lijst, 'all': True, 'auto': None, 'customers': klanten}
    g = E.Agenten(E._agents()).toon(b.get('hostname'), b.get('agentId')) if b.get('hostname') else None
    loc = str(b.get('locationId') or (g or {}).get('locationId') or (g or {}).get('targetGroupId') or '')
    org = next((str(x.get('organizationId')) for x in _locaties_ruw() if str(x.get('id')) == loc and x.get('organizationId') is not None), '')
    passend = [p for p in lijst if (loc and loc in p['locationIds']) or (org and org in p['orgIds']) or p['global']]
    if not passend:
        passend = lijst
    passend.sort(key=lambda p: (p['type'] != 'Datto AV', not p['enabled'], p['name'].lower()))
    return {'policies': passend, 'all': len(passend) == len(lijst), 'auto': _auto_beleid(c, b), 'customers': klanten}
