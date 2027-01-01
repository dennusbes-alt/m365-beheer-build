"""Configuratieprofielen inhoudelijk bewerken (v2.89): naam, omschrijving en alle instellingen.

- Sjablonen en nalevingsbeleid (deviceConfigurations, deviceCompliancePolicies): de eigenschappen van het profiel als velden
  (aan/uit, getal, tekst, keuze, lijst); ingewikkelde onderdelen (bijv. OMA-URI-regels) als JSON. Opslaan = PATCH met alleen de wijzigingen.
- Settings catalog en endpoint security (configurationPolicies, beta): elke instelling met de naam en de keuzes uit de definitie;
  wijzigen, weghalen en nieuwe instellingen zoeken en toevoegen. Opslaan = PUT van het hele beleid (zo werkt de API).
- Beheersjablonen (ADMX, groupPolicyConfigurations): elke instelling aan/uit, weghalen en nieuwe toevoegen (updateDefinitionValues).
Rechten: DeviceManagementConfiguration.ReadWrite.All. GDAP-rol: Intune Administrator. NIET getest met een echte tenant.
"""
from __future__ import annotations

import json
import logging
import re

from .clients import ApiFout, parallel
from .context import Ctx, api
from .h_intune import BETA, _probeer

log = logging.getLogger('m365beheer')
PADB = {'dc': BETA + '/deviceManagement/deviceConfigurations', 'cp': BETA + '/deviceManagement/deviceCompliancePolicies',
        'sc': BETA + '/deviceManagement/configurationPolicies', 'es': BETA + '/deviceManagement/configurationPolicies',
        'gp': BETA + '/deviceManagement/groupPolicyConfigurations'}
OVERSLAAN = {'id', 'createdDateTime', 'lastModifiedDateTime', 'version', 'roleScopeTagIds', 'supportsScopeTags', 'assignments', 'displayName', 'description',
             'deviceStatusOverview', 'userStatusOverview', 'deviceSettingStateSummaries', 'deviceStatuses', 'userStatuses', 'scheduledActionsForRule',
             'deviceManagementApplicabilityRuleOsEdition', 'deviceManagementApplicabilityRuleOsVersion', 'deviceManagementApplicabilityRuleDeviceMode',
             'groupAssignments', 'deviceConfigurationStateSummaries'}
# lege (null) velden die een getal zijn: herkenbaar aan de naam
GETAL = re.compile(r'(Days|Minutes|Count|Length|Hours|Seconds|Number|Previous(Password|Passcode)?BlockCount|Age|Limit|Size|Percentage|Timeout|InMinutes|InDays|Interval)$')


def _label(k: str) -> str:
    t = re.sub(r'(?<=[a-z0-9])([A-Z])', r' \1', k).replace('_', ' ').strip()
    return t[:1].upper() + t[1:]


def _veld(k: str, v) -> dict:
    if isinstance(v, bool):
        t = 'bool'
    elif isinstance(v, int) and not isinstance(v, bool):
        t = 'int'
    elif isinstance(v, str) or v is None:
        t = 'str'
    elif v is None and GETAL.search(k):
        t = 'int'
    elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        t = 'list'   # (een lege lijst kan ook uit objecten bestaan, bijv. OMA-URI-regels: dan als JSON)
    else:
        t = 'json'
    return {'key': k, 'label': _label(k), 'type': t, 'value': v if t != 'json' else json.dumps(v, ensure_ascii=False, indent=2)}


# ---------------------------------------------------------------- settings catalog: instellingen plat maken met een pad
def _defs(lijst: list) -> dict:
    uit = {}
    for s in lijst:
        for d in s.get('settingDefinitions') or []:
            uit[d['id']] = d
    return uit


def _naam(defs: dict, did: str) -> str:
    d = defs.get(did) or {}
    return d.get('displayName') or d.get('name') or did.split('_')[-1]


def _opties(defs: dict, did: str) -> list:
    return [{'id': o.get('itemId'), 'name': o.get('displayName') or o.get('name') or o.get('itemId')} for o in (defs.get(did) or {}).get('options') or []]


def _plat(inst: dict, defs: dict, pad: list, diepte: int, uit: list) -> None:
    """Loopt een settingInstance af en zet bewerkbare bladeren in uit (met pad om ze terug te vinden)."""
    t = (inst.get('@odata.type') or '').replace('#microsoft.graph.deviceManagementConfiguration', '')
    did = inst.get('settingDefinitionId') or ''
    basis = {'path': pad, 'name': _naam(defs, did), 'desc': ((defs.get(did) or {}).get('description') or '')[:400], 'depth': diepte, 'def': did}
    if t == 'ChoiceSettingInstance':
        v = inst.get('choiceSettingValue') or {}
        uit.append({**basis, 'type': 'choice', 'value': v.get('value'), 'options': _opties(defs, did)})
        for i, ch in enumerate(v.get('children') or []):
            _plat(ch, defs, pad + ['choiceSettingValue', 'children', i], diepte + 1, uit)
    elif t == 'SimpleSettingInstance':
        v = inst.get('simpleSettingValue') or {}
        soort = 'int' if 'Integer' in (v.get('@odata.type') or '') else 'secret' if 'Secret' in (v.get('@odata.type') or '') else 'str'
        uit.append({**basis, 'type': soort, 'value': v.get('value') if soort != 'secret' else ''})
    elif t == 'SimpleSettingCollectionInstance':
        uit.append({**basis, 'type': 'list', 'value': [str(x.get('value')) for x in inst.get('simpleSettingCollectionValue') or []]})
    elif t == 'ChoiceSettingCollectionInstance':
        uit.append({**basis, 'type': 'multi', 'value': [x.get('value') for x in inst.get('choiceSettingCollectionValue') or []], 'options': _opties(defs, did)})
    elif t == 'GroupSettingCollectionInstance':
        uit.append({**basis, 'type': 'group', 'value': None})
        for gi, grp in enumerate(inst.get('groupSettingCollectionValue') or []):
            for ci, ch in enumerate(grp.get('children') or []):
                _plat(ch, defs, pad + ['groupSettingCollectionValue', gi, 'children', ci], diepte + 1, uit)
    elif t == 'GroupSettingInstance':
        uit.append({**basis, 'type': 'group', 'value': None})
        for ci, ch in enumerate((inst.get('groupSettingValue') or {}).get('children') or []):
            _plat(ch, defs, pad + ['groupSettingValue', 'children', ci], diepte + 1, uit)
    else:
        uit.append({**basis, 'type': 'readonly', 'value': json.dumps(inst, ensure_ascii=False)[:300]})


def _ga(obj, pad: list):
    for p in pad:
        obj = obj[p]
    return obj


@api('in.profile.detail')
def in_profile_detail(c: Ctx, b: dict) -> dict:
    """{kind, id}: alles om het profiel te bewerken."""
    soort, pid = str(b.get('kind') or ''), str(b.get('id') or '')
    if soort not in PADB:
        raise ApiFout('Onbekend soort profiel.')
    if soort in ('dc', 'cp'):
        p = _probeer(c, lambda: c.g.get(f'{PADB[soort]}/{pid}'))
        velden = [_veld(k, v) for k, v in p.items() if k not in OVERSLAAN and not k.startswith('@')]
        velden.sort(key=lambda x: (x['type'] == 'json', x['label'].lower()))
        return {'kind': soort, 'name': p.get('displayName') or '', 'desc': p.get('description') or '', 'odata': p.get('@odata.type') or '', 'fields': velden}
    if soort in ('sc', 'es'):
        r = _probeer(c, lambda: parallel({'p': lambda: c.g.get(f'{PADB[soort]}/{pid}'), 's': lambda: c.g.all(f'{PADB[soort]}/{pid}/settings?$expand=settingDefinitions&$top=1000')}))
        for k in ('p', 's'):
            if isinstance(r[k], Exception):
                raise r[k]
        defs = _defs(r['s'])
        rijen: list = []
        for i, s in enumerate(r['s']):
            _plat(s.get('settingInstance') or {}, defs, [i, 'settingInstance'], 0, rijen)
        top = [i for i, x in enumerate(rijen) if x['depth'] == 0]
        p = r['p']
        return {'kind': soort, 'name': p.get('name') or '', 'desc': p.get('description') or '', 'platforms': p.get('platforms') or '', 'technologies': p.get('technologies') or '',
                'settings': rijen, 'top': top, 'templated': bool((p.get('templateReference') or {}).get('templateId'))}
    from .h_klantvervang import gp_waarden
    l = _probeer(c, lambda: gp_waarden(c.g, f'{PADB[soort]}/{pid}', 'id,displayName,classType,categoryPath,explainText'))
    p = _probeer(c, lambda: c.g.get(f'{PADB[soort]}/{pid}?$select=displayName,description'))
    uit = []
    for x in l:
        d = x.get('definition') or {}
        waarden = []
        for pv in x.get('presentationValues') or []:
            lab = (pv.get('presentation') or {}).get('label') or ''
            w = pv.get('value', pv.get('values'))
            waarden.append(f"{lab} {json.dumps(w, ensure_ascii=False) if not isinstance(w, str) else w}".strip())
        uit.append({'id': x['id'], 'enabled': bool(x.get('enabled')), 'name': d.get('displayName') or '', 'category': d.get('categoryPath') or '',
                    'scope': 'Gebruiker' if d.get('classType') == 'user' else 'Computer', 'explain': (d.get('explainText') or '')[:600], 'values': waarden})
    uit.sort(key=lambda x: (x['category'], x['name']))
    return {'kind': soort, 'name': p.get('displayName') or '', 'desc': p.get('description') or '', 'admx': uit}


GPD = BETA + '/deviceManagement/groupPolicyDefinitions'


def _vul_of_weg(c: Ctx, nid: str, fn) -> None:
    """Kopie van een beheersjabloon vullen; weigert Microsoft dat, dan de lege kopie weer weghalen."""
    try:
        _probeer(c, fn)
    except ApiFout:
        try:
            c.g.delete(f"{PADB['gp']}/{nid}")
        except ApiFout as e:
            c.L(f'FOUT De lege kopie staat er nog; verwijder hem zelf. {str(e)[:150]}')
        raise


def _gp_mee(did: str, waarden: list) -> list[dict]:
    """Ingevulde waarden van een instelling (presentationValues) in de vorm die Microsoft bij aanmaken wil."""
    return [{**{k: v for k, v in w.items() if k in ('@odata.type', 'value', 'values')}, 'presentation@odata.bind': f"{GPD}('{did}')/presentations('{w['presentation']['id']}')"}
            for w in waarden or [] if (w.get('presentation') or {}).get('id')]


def _gp_begin(c: Ctx, did: str) -> list[dict]:
    """Beginwaarden voor een instelling die net wordt ingeschakeld: de standaard van Microsoft per invulveld. Is een verplicht veld zonder
    standaard, dan duidelijk zeggen dat het hier niet kan (Microsoft weigert de instelling anders, of hij doet niets)."""
    uit, mist = [], []
    for p in c.g.all(f"{GPD}('{did}')/presentations"):
        t = str(p.get('@odata.type') or '').rsplit('.', 1)[-1]
        soort, w = '', None
        if t == 'groupPolicyPresentationCheckBox':
            soort, w = 'Boolean', bool(p.get('defaultChecked'))
        elif t in ('groupPolicyPresentationDecimalTextBox', 'groupPolicyPresentationLongDecimalTextBox'):
            soort, w = 'LongDecimal' if 'Long' in t else 'Decimal', p.get('defaultValue')
        elif t == 'groupPolicyPresentationDropdownList':
            soort, w = 'Text', (p.get('defaultItem') or {}).get('value')
        elif t in ('groupPolicyPresentationTextBox', 'groupPolicyPresentationComboBox'):
            soort, w = 'Text', p.get('defaultValue') or None
        elif t not in ('groupPolicyPresentationListBox', 'groupPolicyPresentationMultiTextBox'):
            continue   # alleen uitlegtekst
        if w is not None:
            uit.append({'@odata.type': f'#microsoft.graph.groupPolicyPresentationValue{soort}', 'value': w, 'presentation': {'id': p['id']}})
        elif p.get('required') or t in ('groupPolicyPresentationListBox', 'groupPolicyPresentationDropdownList'):
            mist.append(str(p.get('label') or 'een waarde').strip().rstrip(':'))
    if mist:
        d = c.g.get(f"{GPD}('{did}')?$select=id,displayName")
        raise ApiFout(f"Bij de instelling '{d.get('displayName') or did}' moet je zelf iets invullen ({', '.join(mist)}). Dat kan niet in dit scherm: "
                      'haal hem hier uit de lijst en voeg hem toe in het Intune-beheercentrum. Er is nog niets opgeslagen.')
    return _gp_mee(did, uit)


@api('in.profile.save')
def in_profile_save(c: Ctx, b: dict) -> dict:
    """{kind, id, name, desc, changes}: opslaan.
    dc/cp: changes = {key: waarde} (json-velden als tekst). sc/es: changes = [{path, value}] + remove = [index] + add = [settingInstance].
    gp: changes = [{id, enabled}] + remove = [ids] + add = [definitionId]."""
    soort, pid = str(b.get('kind') or ''), str(b.get('id') or '')
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('De naam mag niet leeg zijn.')
    if soort in ('dc', 'cp'):
        p = _probeer(c, lambda: c.g.get(f'{PADB[soort]}/{pid}'))
        body = {'@odata.type': p.get('@odata.type'), 'displayName': naam, 'description': str(b.get('desc') or '')}
        for k, v in (b.get('changes') or {}).items():
            if k in OVERSLAAN or k.startswith('@') or k not in p:
                continue
            if isinstance(p[k], (dict, list)) and isinstance(v, str) and not (isinstance(p[k], list) and all(isinstance(x, str) for x in p[k])):
                try:
                    v = json.loads(v)
                except ValueError as e:
                    raise ApiFout(f'{_label(k)}: geen geldige JSON ({e}).') from e
            if isinstance(p[k], bool):
                v = bool(v)
            elif (isinstance(p[k], int) or (p[k] is None and GETAL.search(k))) and v not in (None, ''):
                try:
                    v = int(v)
                except (TypeError, ValueError) as e:
                    raise ApiFout(f'{_label(k)}: vul een getal in.') from e
            elif v == '' and (p[k] is None or isinstance(p[k], int)):
                v = None   # leeg = niet ingesteld
            body[k] = v
        _probeer(c, lambda: c.g.patch(f'{PADB[soort]}/{pid}', body))
        c.L(f"Profiel '{naam}' bijgewerkt ({len(body) - 3} instelling(en) gewijzigd).")
        return {}
    if soort in ('sc', 'es'):
        r = _probeer(c, lambda: parallel({'p': lambda: c.g.get(f'{PADB[soort]}/{pid}'), 's': lambda: c.g.all(f'{PADB[soort]}/{pid}/settings?$top=1000')}))
        for k in ('p', 's'):
            if isinstance(r[k], Exception):
                raise r[k]
        instellingen = [{'settingInstance': s.get('settingInstance')} for s in r['s']]
        for w in b.get('changes') or []:
            pad = list(w.get('path') or [])
            try:
                inst = _ga(instellingen, pad)
            except (KeyError, IndexError, TypeError) as e:
                raise ApiFout('Het profiel is intussen gewijzigd; open het opnieuw.') from e
            t = (inst.get('@odata.type') or '')
            if t.endswith('ChoiceSettingInstance'):
                oud = (inst.get('choiceSettingValue') or {}).get('value')
                if w.get('value') != oud:
                    inst['choiceSettingValue']['value'] = w.get('value')
                    inst['choiceSettingValue']['children'] = []   # onderliggende instellingen horen bij de oude keuze
            elif t.endswith('SimpleSettingInstance'):
                v = inst['simpleSettingValue']
                if 'Integer' in (v.get('@odata.type') or ''):
                    try:
                        v['value'] = int(w.get('value'))
                    except (TypeError, ValueError) as e:
                        raise ApiFout('Vul een getal in.') from e
                elif 'Secret' in (v.get('@odata.type') or ''):
                    if w.get('value'):
                        v['value'] = str(w['value'])
                        v['valueState'] = 'notEncrypted'
                else:
                    v['value'] = str(w.get('value') or '')
            elif t.endswith('SimpleSettingCollectionInstance'):
                soortw = ((inst.get('simpleSettingCollectionValue') or [{}])[0] or {}).get('@odata.type') or '#microsoft.graph.deviceManagementConfigurationStringSettingValue'
                inst['simpleSettingCollectionValue'] = [{'@odata.type': soortw, 'value': x} for x in (w.get('value') or []) if str(x).strip()]
            elif t.endswith('ChoiceSettingCollectionInstance'):
                inst['choiceSettingCollectionValue'] = [{'value': x, 'children': []} for x in (w.get('value') or [])]
        weg = {int(i) for i in b.get('remove') or []}
        instellingen = [s for i, s in enumerate(instellingen) if i not in weg]
        for inst in b.get('add') or []:
            instellingen.append({'settingInstance': inst})
        p = r['p']
        body = {'name': naam, 'description': str(b.get('desc') or ''), 'platforms': p.get('platforms'), 'technologies': p.get('technologies'),
                'roleScopeTagIds': p.get('roleScopeTagIds') or ['0'], 'settings': [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', **s} for s in instellingen]}
        if (p.get('templateReference') or {}).get('templateId'):   # alleen bij endpoint security; een lege verwijzing weigert Intune
            body['templateReference'] = {'templateId': p['templateReference'].get('templateId')}
        try:
            _probeer(c, lambda: c.g.req('PUT', f'{PADB[soort]}/{pid}', body))
        except ApiFout as e:
            raise ApiFout(f'Intune accepteerde de wijziging niet: {str(e)[:300]}. Sommige keuzes vragen extra onderliggende instellingen; stel die dan in het Intune-beheercentrum in.', e.status) from e
        c.L(f"Profiel '{naam}' bijgewerkt ({len(b.get('changes') or [])} gewijzigd, {len(weg)} weg, {len(b.get('add') or [])} erbij).")
        return {}
    if soort == 'gp':
        body = {'added': [{'definition@odata.bind': f"{GPD}('{d}')", 'enabled': True, 'presentationValues': _probeer(c, lambda d=d: _gp_begin(c, d))} for d in b.get('add') or []],
                'updated': [{'id': w['id'], 'enabled': bool(w.get('enabled'))} for w in b.get('changes') or []], 'deletedIds': list(b.get('remove') or [])}
        if body['added'] or body['updated'] or body['deletedIds']:
            _probeer(c, lambda: c.g.post(f'{PADB[soort]}/{pid}/updateDefinitionValues', body))
        _probeer(c, lambda: c.g.patch(f'{PADB[soort]}/{pid}', {'displayName': naam, 'description': str(b.get('desc') or '')}))
        c.L(f"Beheersjabloon '{naam}' bijgewerkt.")
        return {}
    raise ApiFout('Onbekend soort profiel.')


@api('in.setting.search')
def in_setting_search(c: Ctx, b: dict) -> dict:
    """{kind, q, platforms?}: instellingen zoeken om toe te voegen (settings catalog of ADMX)."""
    q = str(b.get('q') or '').strip().replace("'", "''").replace('"', '')
    if len(q) < 2:
        return {'results': []}
    if b.get('kind') == 'gp':
        l = _probeer(c, lambda: c.g.all(f"{BETA}/deviceManagement/groupPolicyDefinitions?$filter=contains(displayName,'{q}')&$top=50&$select=id,displayName,categoryPath,classType,explainText"))
        return {'results': [{'id': x['id'], 'name': x.get('displayName') or '', 'category': x.get('categoryPath') or '', 'scope': 'Gebruiker' if x.get('classType') == 'user' else 'Computer',
                             'desc': (x.get('explainText') or '')[:300]} for x in l[:50]]}
    plat = str(b.get('platforms') or '')
    l = _probeer(c, lambda: c.g.all(f'{BETA}/deviceManagement/configurationSettings?$search="{q}"&$top=50'))
    uit = []
    for d in l:
        if plat and d.get('applicability', {}).get('platform') and plat.split(',')[0].lower() not in str(d['applicability']['platform']).lower():
            continue
        t = (d.get('@odata.type') or '')
        if 'ChoiceSettingDefinition' in t and 'Collection' not in t:
            soort = 'choice'
        elif 'SimpleSettingDefinition' in t and 'Collection' not in t:
            soort = 'simple'
        else:
            continue   # groepen en verzamelingen: in het Intune-beheercentrum toevoegen
        uit.append({'id': d['id'], 'name': d.get('displayName') or d.get('name') or '', 'desc': (d.get('description') or '')[:300], 'kind': soort, 'category': (d.get('categoryId') or ''),
                    'options': [{'id': o.get('itemId'), 'name': o.get('displayName') or o.get('itemId')} for o in d.get('options') or []],
                    'default': d.get('defaultOptionId') or ((d.get('options') or [{}])[0] or {}).get('itemId'),
                    'valueType': 'int' if 'Integer' in str((d.get('valueDefinition') or {}).get('@odata.type') or '') else 'str',
                    'defaultValue': ((d.get('defaultValue') or {}).get('value'))})
    return {'results': uit[:40]}


def instantie(r: dict, waarde) -> dict:
    """Nieuwe settingInstance voor een gekozen definitie uit in.setting.search."""
    if r['kind'] == 'choice':
        return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': r['id'],
                'choiceSettingValue': {'value': waarde or r.get('default'), 'children': []}}
    vt = '#microsoft.graph.deviceManagementConfigurationIntegerSettingValue' if r.get('valueType') == 'int' else '#microsoft.graph.deviceManagementConfigurationStringSettingValue'
    return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': r['id'],
            'simpleSettingValue': {'@odata.type': vt, 'value': int(waarde) if r.get('valueType') == 'int' else str(waarde or '')}}


@api('in.setting.instance')
def in_setting_instance(c: Ctx, b: dict) -> dict:
    """{setting, value}: maakt de instelling klaar om toe te voegen (de interface stuurt hem mee in 'add' bij opslaan)."""
    r = b.get('setting') or {}
    try:
        return {'instance': instantie(r, b.get('value'))}
    except (TypeError, ValueError) as e:
        raise ApiFout('Vul een geldige waarde in.') from e



# ---------------------------------------------------------------- nieuw profiel (v2.122.4)
PLATFORM = {'windows10': ('windows10', 'mdm'), 'macOS': ('macOS', 'mdm'), 'iOS': ('iOS', 'mdm'), 'linux': ('linux', 'linuxMdm')}
WEG_BIJ_KOPIE = {'id', 'createdDateTime', 'lastModifiedDateTime', 'version', 'assignments', 'deviceStatusOverview', 'userStatusOverview', 'deviceSettingStateSummaries',
                 'deviceStatuses', 'userStatuses', 'groupAssignments', 'deviceConfigurationStateSummaries', 'supportsScopeTags', 'settingCount', 'creationSource',
                 'isAssigned', 'priorityMetaData'}


@api('in.profile.new')
def in_profile_new(c: Ctx, b: dict) -> dict:
    """{mode: 'sc'|'gp'|'copy', name, desc, platform?, settings?: [settingInstance], from?: {kind, id}}: nieuw configuratieprofiel.
    sc = settings catalog met de gekozen instellingen; gp = leeg beheersjabloon (ADMX); copy = kopie van een bestaand profiel in deze tenant.
    Het nieuwe profiel is nog aan niemand toegewezen."""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef het profiel een naam.')
    oms = str(b.get('desc') or '')
    mode = str(b.get('mode') or '')
    if mode == 'sc':
        plat, tech = PLATFORM.get(str(b.get('platform') or 'windows10'), PLATFORM['windows10'])
        inst = [x for x in (b.get('settings') or []) if isinstance(x, dict)]
        if not inst:
            raise ApiFout('Kies minstens een instelling (Intune maakt geen leeg settings catalog-profiel).')
        body = {'name': naam, 'description': oms, 'platforms': plat, 'technologies': tech, 'roleScopeTagIds': ['0'],
                'settings': [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', 'settingInstance': x} for x in inst]}
        try:
            r = _probeer(c, lambda: c.g.post(PADB['sc'], body))
        except ApiFout as e:
            raise ApiFout(f'Intune maakte het profiel niet aan: {str(e)[:300]}', e.status) from e
        c.L(f"Configuratieprofiel '{naam}' aangemaakt (settings catalog, {plat}, {len(inst)} instelling(en)).")
        return {'id': (r or {}).get('id'), 'kind': 'sc'}
    if mode == 'gp':
        r = _probeer(c, lambda: c.g.post(PADB['gp'], {'displayName': naam, 'description': oms}))
        c.L(f"Beheersjabloon '{naam}' aangemaakt (nog leeg).")
        return {'id': (r or {}).get('id'), 'kind': 'gp'}
    if mode == 'copy':
        van = b.get('from') or {}
        soort, pid = str(van.get('kind') or ''), str(van.get('id') or '')
        if soort not in PADB:
            raise ApiFout('Kies het profiel dat je wilt kopieren.')
        if soort in ('dc', 'cp'):
            p = _probeer(c, lambda: c.g.get(f'{PADB[soort]}/{pid}' + ('?$expand=scheduledActionsForRule($expand=scheduledActionConfigurations)' if soort == 'cp' else '')))
            body = {k: v for k, v in p.items() if k not in WEG_BIJ_KOPIE and (not k.startswith('@') or k == '@odata.type')}
            body['displayName'], body['description'] = naam, oms
            if soort == 'cp':
                regels = p.get('scheduledActionsForRule') or [{'ruleName': 'PasswordRequired', 'scheduledActionConfigurations': [{'actionType': 'block', 'gracePeriodHours': 0}]}]
                body['scheduledActionsForRule'] = [{'ruleName': x.get('ruleName') or 'PasswordRequired', 'scheduledActionConfigurations': [
                    {k: v for k, v in a.items() if k in ('actionType', 'gracePeriodHours', 'notificationTemplateId', 'notificationMessageCCList')}
                    for a in x.get('scheduledActionConfigurations') or [{'actionType': 'block', 'gracePeriodHours': 0}]]} for x in regels]
            r = _probeer(c, lambda: c.g.post(PADB[soort], body))
        elif soort in ('sc', 'es'):
            d = _probeer(c, lambda: parallel({'p': lambda: c.g.get(f'{PADB[soort]}/{pid}'), 's': lambda: c.g.all(f'{PADB[soort]}/{pid}/settings?$top=1000')}))
            for k in ('p', 's'):
                if isinstance(d[k], Exception):
                    raise d[k]
            p = d['p']
            body = {'name': naam, 'description': oms, 'platforms': p.get('platforms'), 'technologies': p.get('technologies'), 'roleScopeTagIds': p.get('roleScopeTagIds') or ['0'],
                    'settings': [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', 'settingInstance': s.get('settingInstance')} for s in d['s']]}
            if (p.get('templateReference') or {}).get('templateId'):
                body['templateReference'] = {'templateId': p['templateReference']['templateId']}
            r = _probeer(c, lambda: c.g.post(PADB[soort], body))
        else:
            from .h_klantvervang import gp_waarden
            vals = _probeer(c, lambda: gp_waarden(c.g, f'{PADB[soort]}/{pid}'))
            r = _probeer(c, lambda: c.g.post(PADB['gp'], {'displayName': naam, 'description': oms}))
            nid = (r or {}).get('id')
            if nid and vals:
                _vul_of_weg(c, nid, lambda: c.g.post(f"{PADB['gp']}/{nid}/updateDefinitionValues", {'added': [
                    {'definition@odata.bind': f"{GPD}('{x['definition']['id']}')", 'enabled': bool(x.get('enabled')), 'presentationValues': _gp_mee(x['definition']['id'], x.get('presentationValues'))}
                    for x in vals if (x.get('definition') or {}).get('id')], 'updated': [], 'deletedIds': []}))
        c.L(f"Configuratieprofiel '{naam}' aangemaakt als kopie.")
        return {'id': (r or {}).get('id'), 'kind': soort}
    raise ApiFout('Kies wat voor profiel je wilt maken.')
