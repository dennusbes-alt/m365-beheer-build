"""Standaardinrichting van Intune: wat er al staat vervangen, zodat niets dubbel blijft bestaan (v2.137, 'std.').

- `kandidaten` zoekt profielen, apps, Autopilot-profielen en update-ringen die hetzelfde regelen als de standaard, ook als ze nergens voor gebruikt worden.
  Per stuk: wat regelt het voor de standaard (`covers` per onderdeel) en wat regelt het VERDER nog (`extra`), want dat gaat mee als je het hele profiel weghaalt.
- Keuzes: 'weg' (hele profiel), 'eruit' (alleen wat dubbel is, de rest van het profiel blijft; instellingencatalogus en beheersjablonen), 'los' (app niet meer
  toewijzen, pakket blijft bewaard) en 'houden'. Bewust gehouden wordt onthouden, dan blijft het scherm er niet om vragen.
- Volgorde: eerst staat de volledige standaard erin en is hij toegewezen, pas daarna gaat het oude weg (`opruimen`). Regelt een profiel meer gekozen onderdelen,
  dan gaat het pas weg bij het laatste. Bij een proefgroep gaat er nooit iets weg: de rest van de klant zou dan zonder zitten.
- Van alles wat weggaat staat eerst een versleutelde kopie in SharePoint van Justdata (zelfde opslag als pfSense); lukt de kopie niet, dan gaat het niet weg.
  `std.terug` zet hem terug. Alleen de inhoud van een eigen app-pakket (Win32, MSI) is niet te bewaren: daarom is 'los' daar de eerste keus.
"""
from __future__ import annotations

import base64
import gzip
import json
import logging
import re
import secrets
from datetime import datetime
from urllib.parse import quote

from .clients import ApiFout, parallel
from .context import Ctx, api
from .h_backup import GEDEELD
from .h_intune import BETA, PAD, _probeer

log = logging.getLogger(__name__)
G = '#microsoft.graph.'
MAP = 'Justdata beheer/Intune'
HOUDEN, LOGBOEK = 'intune-behouden', 'intune-vervangen'
BASIS = {'sc': BETA + '/deviceManagement/configurationPolicies', 'dc': BETA + '/deviceManagement/deviceConfigurations', 'gp': PAD['gp'], 'in': BETA + '/deviceManagement/intents',
         'scr': BETA + '/deviceManagement/deviceManagementScripts', 'app': BETA + '/deviceAppManagement/mobileApps', 'ap': BETA + '/deviceManagement/windowsAutopilotDeploymentProfiles'}
SOORT = {'sc': 'Configuratieprofiel', 'dc': 'Configuratieprofiel (sjabloon)', 'gp': 'Beheersjabloon', 'in': 'Endpoint security', 'app': 'App', 'scr': 'PowerShell-script', 'ap': 'Autopilot-profiel'}
VASTE_APPS = {'excel': 'Excel', 'word': 'Word', 'powerpoint': 'PowerPoint', 'outlook': 'Outlook (klassiek)', 'onenote': 'OneNote', 'access': 'Access', 'teams': 'Teams'}
_NAMEN: dict = {}


# ---------------------------------------------------------------- wat regelt een profiel nog meer
_LEEG = {None, '', False, 0, 'notConfigured', 'userDefined', 'deviceDefault', 'none', 'unspecified'}
_DC_BASIS = {'id', 'displayName', 'description', 'version', 'createdDateTime', 'lastModifiedDateTime', 'roleScopeTagIds', 'supportsScopeTags', 'assignments'}
_DC_ONS = {'bitLockerEncryptDevice', 'bitLockerDisableWarningForOtherDiskEncryption', 'bitLockerAllowStandardUserEncryption', 'bitLockerSystemDrivePolicy',
           'bitLockerRecoveryPasswordRotation', 'windowsHelloForBusinessBlocked', 'securityDeviceRequired', 'pinMinimumLength', 'pinRecoveryEnabled', 'unlockWithBiometricsEnabled'}


def _leeg(v) -> bool:
    if isinstance(v, dict):
        return all(_leeg(x) for k, x in v.items() if not k.startswith('@'))
    if isinstance(v, list):
        return not v
    return v in _LEEG


def _mens(s: str) -> str:
    s = re.sub(r'([a-z])([A-Z])', r'\1 \2', re.sub(r'^(device|user)_vendor_msft_(policy_config_)?', '', str(s or '')).split('~')[-1]).replace('_', ' ').strip().lower()
    return s[:1].upper() + s[1:]


def _toppen(inst: dict) -> list[str]:
    """Definitie-id's op het hoogste niveau; een verzamelinstelling (Windows Hello) telt per onderliggende instelling."""
    if inst.get('groupSettingCollectionValue'):
        return [str(x.get('settingDefinitionId') or '') for g in inst['groupSettingCollectionValue'] for x in g.get('children') or []]
    return [str(inst.get('settingDefinitionId') or '')]


def _extra(soort: str, p: dict, ruw: list, ons: set) -> list[str]:
    from .h_klantstandaard import _GP, staart
    if soort == 'sc':
        return [d for s in ruw for d in _toppen(s.get('settingInstance') or {}) if staart(d) not in ons]
    if soort == 'gp':
        return [n for s in ruw if (n := str((s.get('definition') or {}).get('displayName') or '')).lower() not in _GP]
    if soort == 'in':
        w = {str(s.get('definitionId') or '').split('_')[-1]: str(s.get('valueJson') or '').strip('"') for s in ruw}
        return [k for k, v in w.items() if k not in _DC_ONS and v not in ('', 'null', 'false', '0', '[]', '{}', 'notConfigured', 'userDefined', 'deviceDefault')]
    return [k for k, v in p.items() if '@' not in k and k not in _DC_BASIS and k not in _DC_ONS and not _leeg(v)]


def _namen(c: Ctx, ids: list[str]) -> None:
    """Leesbare namen van instellingen uit de catalogus; lukt dat niet, dan de technische naam."""
    weg = [i for i in dict.fromkeys(ids) if '_vendor_msft_' in i and i not in _NAMEN][:40]
    if weg:
        r = parallel({i: (lambda i=i: c.g.get(f"{BETA}/deviceManagement/configurationSettings/{quote(i, safe='')}?$select=id,displayName")) for i in weg})
        _NAMEN.update({i: x['displayName'] for i, x in r.items() if isinstance(x, dict) and x.get('displayName')})


# ---------------------------------------------------------------- apps
def office_mist(a: dict, sku: list) -> str:
    """Wat er aan een bestaande Office-app niet klopt ('' = goed)."""
    from .h_klantstandaard import UITLEG, product
    if not str(a.get('@odata.type') or '').endswith('officeSuiteApp'):
        return 'een eigen pakket, de app kan niet zien wat erin zit'
    if UITLEG in str(a.get('description') or ''):
        return ''
    xml = a.get('officeConfigurationXml')
    if xml:
        try:
            t = base64.b64decode(xml).decode('utf-8', 'ignore').lower()
        except ValueError:
            return 'niet te lezen'
        uit, prod = set(re.findall(r'excludeapp\s+id="([a-z]+)"', t)), re.findall(r'product\s+id="([a-z0-9]+)"', t)
    else:
        uit, prod = {k.lower() for k, v in (a.get('excludedApps') or {}).items() if v}, [str(x).lower() for x in a.get('productIds') or []]
    mis = [n for k, n in VASTE_APPS.items() if k in uit]
    if mis:
        return 'zonder ' + ', '.join(mis)
    hoofd = [x for x in prod if x.startswith('o365')]
    if hoofd and product(sku).lower() not in hoofd:
        return 'de Office-soort hoort niet bij de licentie van deze klant en kan dan niet worden geactiveerd'
    return ''


def app_goed(a: dict, sleutel: str, sku: list) -> bool:
    from .h_klantstandaard import FOXIT
    if sleutel == 'office':
        return not office_mist(a, sku)
    return a.get('packageIdentifier') == FOXIT if sleutel == 'foxit' else str(a.get('@odata.type') or '').endswith('windowsMicrosoftEdgeApp')


def verwijdert(a: dict) -> bool:
    return any(x.get('intent') == 'uninstall' and 'exclusion' not in str((x.get('target') or {}).get('@odata.type')) for x in a.get('assignments') or [])


def _verplicht(a: dict) -> bool:
    return any(x.get('intent') == 'required' for x in a.get('assignments') or [])


def beste_app(f: dict, sleutel: str, apps: list) -> dict | None:
    """De app die blijft: een goede die al verplicht is, anders een goede."""
    goed = [a for a in apps if app_goed(a, sleutel, f['sku']) and not verwijdert(a)]
    return next((a for a in goed if _verplicht(a)), None) or (goed[0] if goed else None)


def _eigen_pakket(a: dict) -> bool:
    return not str(a.get('@odata.type') or '').endswith(('officeSuiteApp', 'winGetApp', 'windowsMicrosoftEdgeApp', 'microsoftStoreForBusinessApp', 'windowsStoreApp'))


# ---------------------------------------------------------------- kandidaten
def behouden(tid: str) -> dict:
    try:
        return GEDEELD.lees_json(HOUDEN).get(tid) or {}
    except ApiFout as e:
        log.info('Standaardinrichting: bewuste keuzes niet te lezen: %s', e)
        return {}


def kandidaten(c: Ctx, f: dict) -> list[dict]:
    """Alles wat hetzelfde regelt als de standaard en niet van de app is."""
    from . import h_klantstandaard as K, h_wubeheer as B
    per = {k: {K.staart(r['id']) for r in lijst} for k, (_, lijst, _) in K.CATALOGUS.items()}
    ons = set().union(*per.values())
    uit = []

    def erbij(soort: str, p: dict, naam: str, wie: tuple, covers: dict, extra: list, kan: list, houd: bool = False, opm: str = '') -> None:
        i = f"{soort}:{p['id']}"
        uit.append({'id': i, 'name': naam, 'kind': SOORT[soort], 'who': 'alle computers' if wie[0] else wie[1], 'used': bool(wie[0] or wie[1]), 'covers': covers, 'extra': extra,
                    'can': kan, 'keep': houd or i in f['bewust'], 'chosen': i in f['bewust'], 'note': opm})
    for (soort, _), x in f['prof'].items():
        if x['naam'].startswith(K.VOOR):
            continue
        tails = {s for s, _ in x['lijst']}
        covers = {k: len(tails & t) for k, t in per.items() if tails & t}
        if covers:
            erbij(soort, x['p'], x['naam'], (x['alle'], x['groep']), covers, _extra(soort, x['p'], x['ruw'], ons), ['weg', 'eruit'] if soort in ('sc', 'gp') else ['weg'])
    for k in ('office', 'foxit', 'edge'):
        apps = K._app_van(f, k)
        blijft = beste_app(f, k, apps)
        for a in apps:
            if a is blijft or _eigen_pakket(a) and not a.get('assignments'):   # een los pakket dat nergens voor gebruikt wordt, zit niemand in de weg
                continue
            weg, eigen = verwijdert(a), _eigen_pakket(a)
            wat = 'verwijdert deze app nu juist van computers' if weg else office_mist(a, f['sku']) if k == 'office' else ''
            erbij('app', a, a.get('displayName') or '', K._voor(a.get('assignments'), f['groepen']), {k: 1}, [], ['los', 'weg'] if eigen else ['weg'], weg, wat[:1].upper() + wat[1:])
    if f['datto']:   # Datto RMM: eigen scripts en pakketten die de agent installeren
        from . import h_klantdatto as D
        mijn = {s['uid'] for s in f['datto']}
        for s in f['scripts']:
            if s.get('displayName') != D.NAAM:
                anders = D.site_van(s) and D.site_van(s) not in mijn
                erbij('scr', s, s.get('displayName') or '', K._voor(s.get('assignments'), f['groepen']), {'rmm': 1}, [], ['weg'], False, 'Zet computers bij een andere Datto-site' if anders else '')
        for a in f['apps']:
            if D.is_app(a) and a.get('assignments'):
                erbij('app', a, a.get('displayName') or '', K._voor(a['assignments'], f['groepen']), {'rmm': 1}, [], ['los', 'weg'] if _eigen_pakket(a) else ['weg'], verwijdert(a))
    if not any(K._voor(p.get('assignments'), f['groepen'])[0] or K._voor(p.get('assignments'), f['groepen'])[1] == K.AP_GROEP for p in f['ap']):
        for p in f['ap']:
            if p.get('displayName') != K.AP_NAAM:
                oobe = p.get('outOfBoxExperienceSetting') or p.get('outOfBoxExperienceSettings') or {}
                apart = 'activeDirectory' in str(p.get('@odata.type')) or oobe.get('deviceUsageType') == 'shared'
                erbij('ap', p, p.get('displayName') or '', K._voor(p.get('assignments'), f['groepen']), {'autopilot': 1}, [], ['weg'], apart,
                      'Voor gedeelde computers of een eigen domein: meestal bewust zo' if apart else '')
    for p in f['dc']:
        if B._is_ring(p) and p.get('displayName') != B.NAAM and p.get('assignments'):
            erbij('dc', p, p.get('displayName') or '', K._voor(p.get('assignments'), f['groepen']), {'updates': 1}, [], ['weg'])
    _namen(c, [e for x in uit for e in x['extra']])
    for x in uit:
        x['extra'] = list(dict.fromkeys(_NAMEN.get(e) or _mens(e) for e in x['extra']))
    return uit


# ---------------------------------------------------------------- kopie
def _opslaan(pad: str, data: bytes) -> None:
    from .h_pfsense import _schrijf_bestand
    _schrijf_bestand(pad, data)


def _laden(pad: str) -> bytes | None:
    from .h_pfsense import _lees_bestand
    return _lees_bestand(pad)


def gp_waarden(g, pad: str, velden: str = 'id,displayName') -> list[dict]:
    """Instellingen van een beheersjabloon met hun waarden. Microsoft staat maar een niveau $expand toe, dus de waarden per instelling apart."""
    l = g.all(f'{pad}/definitionValues?$expand=definition($select={velden})')
    r = parallel({str(x['id']): (lambda i=x['id']: g.all(f'{pad}/definitionValues/{i}/presentationValues?$expand=presentation')) for x in l}) if l else {}
    for x in l:
        w = r[str(x['id'])]
        if isinstance(w, Exception):
            raise w
        x['presentationValues'] = w
    return l


def _ophalen(c: Ctx, soort: str, oid: str) -> dict:
    """Het hele object zoals het nu bij Microsoft staat, met toewijzingen."""
    g, pad = c.g, f'{BASIS[soort]}/{oid}'
    p = g.get(pad + ('' if soort == 'in' else '?$expand=assignments'))
    if soort == 'sc':
        p['settings'] = g.all(f"{BASIS['sc']}('{oid}')/settings?$top=1000")
    elif soort == 'gp':
        p['waarden'] = gp_waarden(g, pad)
    elif soort == 'in':
        p['settings'], p['assignments'] = g.all(pad + '/settings'), g.all(pad + '/assignments')
    return p


def _kopie(c: Ctx, soort: str, oid: str, actie: str) -> tuple[dict, dict]:
    from .h_omgevingen import _wie
    p = _ophalen(c, soort, oid)
    bestand = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{soort}-{oid}-{secrets.token_hex(2)}.bin"
    _opslaan(f'{MAP}/{c.t.id}/{bestand}', gzip.compress(json.dumps({'kind': soort, 'id': oid, 'action': actie, 'data': p}).encode()))
    return p, {'file': bestand, 'name': p.get('name') or p.get('displayName') or '', 'kind': SOORT[soort], 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': _wie() or '',
               'action': actie, 'back': not (soort == 'in' or soort == 'app' and actie == 'weg' and _eigen_pakket(p))}


def _bijhouden(tid: str, fn) -> None:
    d = GEDEELD.lees_json(LOGBOEK, 0)
    d[tid] = fn(list(d.get(tid) or []))[-200:]
    GEDEELD.schrijf_raw(LOGBOEK, d)


def keuzes_onthouden(tid: str, keus: dict, namen: dict) -> None:
    """Bewust gehouden: de volgende keer niet opnieuw voorstellen."""
    d = GEDEELD.lees_json(HOUDEN, 0)
    oud = d.get(tid) or {}
    nu = {k: v for k, v in oud.items() if keus.get(k, 'houden') == 'houden'}
    for k, a in keus.items():
        if a == 'houden':
            nu.setdefault(k, {'name': namen.get(k) or '', 'at': datetime.now().strftime('%d-%m-%Y')})
    if nu != oud:
        GEDEELD.schrijf_raw(HOUDEN, {**d, tid: nu})


# ---------------------------------------------------------------- weghalen
def _filter(inst: dict, weg: set) -> dict | None:
    from .h_klantstandaard import staart
    if inst.get('groupSettingCollectionValue'):
        groepen = [{**g, 'children': k} for g in inst['groupSettingCollectionValue'] if (k := [x for x in g.get('children') or [] if staart(x.get('settingDefinitionId')) not in weg])]
        return {**inst, 'groupSettingCollectionValue': groepen} if groepen else None
    return None if staart(inst.get('settingDefinitionId')) in weg else inst


def _sc_body(p: dict, settings: list) -> dict:
    b = {k: p.get(k) for k in ('name', 'description', 'platforms', 'technologies', 'roleScopeTagIds') if p.get(k) is not None}
    sj = (p.get('templateReference') or {}).get('templateId')
    if sj:
        b['templateReference'] = {'templateId': sj}
    return {**b, 'settings': [{'@odata.type': G + 'deviceManagementConfigurationSetting', 'settingInstance': s['settingInstance']} for s in settings]}


def _weghalen(c: Ctx, soort: str, oid: str, actie: str, deel: str) -> None:
    """Eerst de kopie en de regel in het logboek, dan pas weg: zo is het altijd terug te vinden."""
    p, regel = _kopie(c, soort, oid, actie)
    _bijhouden(c.t.id, lambda l: l + [regel])
    try:
        heel = _echt_weg(c, soort, oid, actie, deel, p)
    except Exception:
        try:
            _bijhouden(c.t.id, lambda l: [x for x in l if x['file'] != regel['file']])
        except Exception as e:  # noqa: BLE001
            log.warning('Standaardinrichting: regel over %s niet weggehaald: %s', oid, e)
        raise
    c.L(f"Intune: {SOORT[soort].lower()} '{regel['name']}' " + ('vervangen en weggehaald' if heel else 'niet meer toegewezen' if actie == 'los' else 'opgeschoond: wat dubbel stond is eruit') + ' (kopie bewaard).')


def _echt_weg(c: Ctx, soort: str, oid: str, actie: str, deel: str, p: dict) -> bool:
    from . import h_klantstandaard as K
    g, pad = c.g, f'{BASIS[soort]}/{oid}'
    heel = actie == 'weg'
    if actie == 'eruit':
        weg = {'onedrivengsc_automountteamsites'} if deel == 'teams' else {K.staart(r['id']) for r in K.CATALOGUS[deel][1]}
        if soort == 'sc':
            rest = [{**s, 'settingInstance': i} for s in p['settings'] if (i := _filter(s.get('settingInstance') or {}, weg))]
            heel = not rest
            if rest:
                g.req('PUT', pad, _sc_body(p, rest))
        else:
            naam = lambda s: str((s.get('definition') or {}).get('displayName') or '').lower()   # noqa: E731
            ids = [s['id'] for s in p['waarden'] if (naam(s).startswith('configure team site libraries') if deel == 'teams' else K._GP.get(naam(s)) in weg)]
            heel = len(ids) == len(p['waarden'])
            if not heel:
                g.post(pad + '/updateDefinitionValues', {'added': [], 'updated': [], 'deletedIds': ids})
    elif actie == 'los':
        g.post(pad + '/assign', {'mobileAppAssignments': []})
    if heel:
        if soort == 'ap':   # Microsoft weigert een Autopilot-profiel dat nog is toegewezen
            for a in p.get('assignments') or []:
                g.delete(f"{pad}/assignments/{a['id']}")
        g.delete(pad)
    return heel


def gekozen(f: dict, deel: str, keus: dict) -> dict:
    """{id: actie} voor dit onderdeel, alleen wat echt kandidaat is en wat mag."""
    return {x['id']: keus[x['id']] for x in f['kand'] if deel in x['covers'] and keus.get(x['id']) in x['can']}


def opruimen(c: Ctx, f: dict, deel: str, doen: dict, later: set) -> str:
    """Na het inrichten: het oude weg. later = onderdelen die in deze klus nog komen; wat die ook regelt, wacht tot dan."""
    weg, fout = [], []
    per = {x['id']: x for x in f['kand']}
    for i, actie in doen.items():
        if actie == 'weg' and set(per[i]['covers']) & later:
            continue
        soort, oid = i.split(':', 1)
        try:
            _weghalen(c, soort, oid, actie, deel)
            weg.append(per[i]['name'])
        except Exception as e:  # noqa: BLE001   de standaard staat er al goed in; dit ene oude ding meldt zich apart
            log.warning('Standaardinrichting: %s %s niet weggehaald: %s', soort, oid, e)
            fout.append(f"'{per[i]['name']}' kon niet weg: {str(e)[:140]}")
    return (f" Vervangen: {', '.join(weg)}." if weg else '') + (f" LET OP: {'; '.join(fout)}" if fout else '')


# ---------------------------------------------------------------- terugzetten
_ALLEEN_LEZEN = {'id', 'createdDateTime', 'lastModifiedDateTime', 'version', 'assignments', 'supportsScopeTags', 'isAssigned', 'uploadState', 'publishingState', 'dependentAppCount',
                 'supersedingAppCount', 'supersededAppCount', 'size', 'settings', 'waarden'}


def terugzetten(c: Ctx, d: dict) -> None:
    """Een bewaarde kopie weer in Intune zetten, met dezelfde toewijzingen."""
    from .h_klantstandaard import _nog_eens
    g, soort, oid, p = c.g, d['kind'], d['id'], d['data']
    basis, bestaat = BASIS[soort], False
    if d['action'] in ('eruit', 'los'):   # dan staat het origineel er meestal nog
        try:
            g.get(f'{basis}/{oid}')
            bestaat = True
        except ApiFout as e:
            if e.status != 404:
                raise
    if soort == 'sc':
        body = _sc_body(p, p['settings'])
        if bestaat:
            g.req('PUT', f'{basis}/{oid}', body)
        else:
            oid = g.post(basis, body)['id']
    elif not bestaat:
        kaal = {k: v for k, v in p.items() if k not in _ALLEEN_LEZEN and '@odata.context' not in k and v is not None}
        oid = g.post(basis, {k: kaal[k] for k in ('displayName', 'description', 'roleScopeTagIds') if k in kaal} if soort == 'gp' else kaal)['id']
    if soort == 'gp':
        al = {(s.get('definition') or {}).get('id') for s in g.all(f'{basis}/{oid}/definitionValues?$expand=definition($select=id)')} if bestaat else set()
        url = 'https://graph.microsoft.com/beta/deviceManagement/groupPolicyDefinitions'
        erbij = [{'enabled': s.get('enabled'), 'definition@odata.bind': f"{url}('{s['definition']['id']}')", 'presentationValues': [
            {**{k: v for k, v in w.items() if k in ('@odata.type', 'value', 'values')}, 'presentation@odata.bind': f"{url}('{s['definition']['id']}')/presentations('{w['presentation']['id']}')"}
            for w in s.get('presentationValues') or [] if w.get('presentation')]} for s in p['waarden'] if s['definition']['id'] not in al]
        g.post(f'{basis}/{oid}/updateDefinitionValues', {'added': erbij, 'updated': [], 'deletedIds': []})
    doelen = p.get('assignments') or []
    if bestaat and soort != 'app' or not doelen:
        return
    if soort == 'ap':
        for a in doelen:
            _nog_eens(lambda a=a: g.post(f'{basis}/{oid}/assignments', {'@odata.type': G + 'windowsAutopilotDeploymentProfileAssignment', 'target': a['target']}))
    elif soort == 'scr':
        _nog_eens(lambda: g.post(f'{basis}/{oid}/assign', {'deviceManagementScriptAssignments': [
            {'@odata.type': G + 'deviceManagementScriptAssignment', 'target': a['target']} for a in doelen]}))
    elif soort == 'app':
        _nog_eens(lambda: g.post(f'{basis}/{oid}/assign', {'mobileAppAssignments': [
            {'@odata.type': G + 'mobileAppAssignment', **{k: a[k] for k in ('intent', 'target', 'settings') if a.get(k) is not None}} for a in doelen]}))
    else:
        _nog_eens(lambda: g.post(f'{basis}/{oid}/assign', {'assignments': [{'target': a['target']} for a in doelen]}))


@api('std.vervangen')
def std_vervangen(c: Ctx, b: dict) -> dict:
    """Wat de app bij deze klant heeft weggehaald, nieuwste eerst."""
    return {'items': list(reversed(GEDEELD.lees_json(LOGBOEK).get(c.t.id) or []))}


@api('std.terug')
def std_terug(c: Ctx, b: dict) -> dict:
    """{file}: een vervangen profiel of app weer terugzetten."""
    bestand = str(b.get('file') or '')
    regel = next((x for x in GEDEELD.lees_json(LOGBOEK, 0).get(c.t.id) or [] if x['file'] == bestand), None)
    if not regel or not regel.get('back') or regel.get('restored'):
        raise ApiFout('Dit is niet (meer) terug te zetten.')
    ruw = _laden(f'{MAP}/{c.t.id}/{bestand}')
    if not ruw:
        raise ApiFout('De bewaarde kopie is niet gevonden.')
    d = json.loads(gzip.decompress(ruw))
    _probeer(c, lambda: terugzetten(c, d))
    nu = datetime.now().strftime('%d-%m-%Y %H:%M')
    _bijhouden(c.t.id, lambda l: [{**x, 'restored': nu} if x['file'] == bestand else x for x in l])
    c.t.weg('std.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'autopilot')
    c.L(f"Intune: '{regel['name']}' is teruggezet.")
    return {'ok': True}


# ---------------------------------------------------------------- update-ringen
def ringen_weg(c: Ctx, f: dict, doen: dict) -> list[dict]:
    """Bij updates andersom: zolang een andere ring de computers bijwerkt, slaat het patchbeheer ze over. Geeft de kopieen terug om te kunnen herstellen."""
    uit = []
    per = {x['id']: x for x in f['kand']}
    for i in doen:
        soort, oid = i.split(':', 1)
        data = _ophalen(c, soort, oid)
        try:
            _weghalen(c, soort, oid, 'weg', 'updates')
        except Exception as e:
            raise ApiFout(f"'{per[i]['name']}' kon niet weg: {str(e)[:200]}" + (ringen_terug(c, uit) if uit else '')) from e
        uit.append({'kind': soort, 'id': oid, 'action': 'weg', 'data': data, 'name': per[i]['name']})
    return uit


def ringen_terug(c: Ctx, weg: list) -> str:
    fout = []
    for d in weg:
        try:
            terugzetten(c, d)
        except Exception as e:  # noqa: BLE001
            log.warning('Standaardinrichting: update-ring niet teruggezet: %s', e)
            fout.append(d['name'])
    return f" LET OP: {', '.join(fout)} kon niet vanzelf worden teruggezet. Doe dat onderaan bij Vervangen onderdelen." if fout else ' De oude instelling staat weer terug.'
