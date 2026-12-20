"""Policies vastleggen, vergelijken, overzetten en terugzetten (v2.162 fase 2 en 3; de Inforcer-functie 'policies van tenants overzetten').

Soorten (SOORTEN): voorwaardelijke toegang (ca), benoemde locaties (loc), Intune-instellingen uit de catalogus en eindpuntbeveiliging (sc,
configurationPolicies), nalevingsbeleid (cp), configuratieprofielen (dc, deviceConfigurations) en beheersjablonen (gp, ADMX).

- `neutraal(c, soort, obj)` maakt van een policy een tenant-onafhankelijke vorm: groepen, locaties en eigen authenticatiesterktes worden
  namen ('grp:Naam', 'loc:Naam', 'str:Naam'), losse gebruikers vallen weg (die bestaan bij een andere klant niet), ids en tijden gaan eruit.
  Met `ids=True` (terugzetten bij dezelfde klant) blijven alle ids staan.
- `vinger(soort, item)` = vingerafdruk van de inhoud (zonder naam, status en uitzonderingen die de app zelf toevoegt): gelijk = zelfde policy.
- `zet(c, item, keus)` zet een vastgelegde policy bij een klant: bestaand (op naam) bijwerken, anders aanmaken; groepen die ontbreken
  worden als lege beveiligingsgroep aangemaakt (melding), locaties uit de vastlegging aangemaakt. Voorwaardelijke toegang: altijd met
  noodaccount en GDAP-beheerders uitgesloten en nieuw als 'Alleen rapporteren' (bestaand en al aan blijft aan).
- `lees_alles(c, kan)` leest alles (voor de nachtelijke back-up), `herstel(c, soort, obj)` zet een versie uit de back-up terug.
NIET getest met een echte klant: vooral configurationPolicies PUT, beheersjablonen (updateDefinitionValues) en nalevingsacties.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import secrets

from . import h_m365standaard as M
from .clients import ApiFout

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
DM = BETA + '/deviceManagement'
CA_PAD = '/identity/conditionalAccess/policies'
LOC_PAD = '/identity/conditionalAccess/namedLocations'
STERKTE_PAD = '/policies/authenticationStrengthPolicies'
RAPPORT = 'enabledForReportingButNotEnforced'

# soort: (naam, product, licentie-eisen, korte naam)
SOORTEN = {
    'ca': ('Voorwaardelijke toegang', 'Entra ID', ['p1'], 'CA-beleid'),
    'loc': ('Benoemde locatie', 'Entra ID', ['p1'], 'locatie'),
    'sc': ('Intune-instellingen (catalogus of eindpuntbeveiliging)', 'Intune', ['intune'], 'Intune-instellingen'),
    'cp': ('Nalevingsbeleid', 'Intune', ['intune'], 'nalevingsbeleid'),
    'dc': ('Configuratieprofiel', 'Intune', ['intune'], 'configuratieprofiel'),
    'gp': ('Beheersjabloon (ADMX)', 'Intune', ['intune'], 'beheersjabloon'),
}
META = {'id', 'createdDateTime', 'modifiedDateTime', 'lastModifiedDateTime', 'version', 'templateId', 'assignments', 'scheduledActionsForRule',
        'supportsScopeTags', 'settingCount', 'creationSource', 'isAssigned', 'priorityMetaData', 'roleScopeTagIds', 'deviceStatusOverview',
        'partialEnablementStrategy', 'definitionValues', 'policyConfigurationIngestionType', 'deviceManagementApplicabilityRuleDeviceMode'}
SLEUTELWOORD = {'All', 'None', 'GuestsOrExternalUsers'}
NUL_ID = '00000000-0000-0000-0000-000000000000'
GDAP = 'serviceProvider'
ALLE_TENANTS = {'@odata.type': '#microsoft.graph.conditionalAccessAllExternalTenants', 'membershipKind': 'all'}


def naam(soort: str, x: dict) -> str:
    if soort in X.SOORT and soort:
        return X.SOORT[soort].naam(x)
    return str(x.get('displayName') or x.get('name') or x.get('Name') or '')


def _schoon(x):
    """Zonder lege waarden en Graph-hulpvelden (behalve @odata.type), recursief."""
    if isinstance(x, dict):
        return {k: _schoon(v) for k, v in x.items() if v is not None and not (k.startswith('@odata.') and k != '@odata.type')
                and not k.endswith(('@odata.navigationLink', '@odata.associationLink', '@odata.context'))}
    if isinstance(x, list):
        return [_schoon(v) for v in x]
    return x


def _zonder_meta(x: dict) -> dict:
    return {k: v for k, v in _schoon(x).items() if k not in META}


# ------------------------------------------------------------------------------------------------ lezen
def lijst(c, soort: str) -> list[dict]:
    """Alle policies van deze soort (alleen objecten met een id: zonder id kan er niets mee)."""
    return [x for x in _lijst(c, soort) if isinstance(x, dict) and x.get('id')]


def _lijst(c, soort: str) -> list[dict]:
    if soort in X.SOORT:
        return X.SOORT[soort].lijst(c)
    if soort == 'ca':
        b = M._ca_beleid(c)
        if b is None:
            raise ApiFout('Voorwaardelijke toegang is bij deze klant niet beschikbaar (Entra ID P1 nodig).')
        return b
    if soort == 'loc':
        return c.g.all(LOC_PAD)
    if soort == 'sc':
        return c.g.all(DM + '/configurationPolicies?$expand=assignments&$top=100')
    if soort == 'cp':
        return c.g.all(DM + '/deviceCompliancePolicies?$expand=assignments')
    if soort == 'dc':
        return c.g.all(DM + '/deviceConfigurations?$expand=assignments')
    if soort == 'gp':
        return c.g.all(DM + '/groupPolicyConfigurations?$expand=assignments')
    raise ApiFout('Onbekende soort policy.')


def vol(c, soort: str, x: dict) -> dict:
    """Het hele object, met wat de lijst niet meegeeft (instellingen, nalevingsacties, ADMX-waarden)."""
    if soort in X.SOORT:
        return X.SOORT[soort].vol(c, x)
    x = dict(x)
    if soort == 'sc':
        r = c.g.get(f"{DM}/configurationPolicies/{x['id']}?$expand=settings")
        r['assignments'] = x.get('assignments') or []
        return r
    if soort == 'cp':
        try:
            x['scheduledActionsForRule'] = c.g.all(f"{DM}/deviceCompliancePolicies/{x['id']}/scheduledActionsForRule?$expand=scheduledActionConfigurations")
        except ApiFout:
            x['scheduledActionsForRule'] = []
        return x
    if soort == 'gp':
        x['definitionValues'] = c.g.all(f"{DM}/groupPolicyConfigurations/{x['id']}/definitionValues"
                                        '?$expand=definition($select=id,displayName),presentationValues($expand=presentation($select=id))')
        return x
    return x


class Namen:
    """Tenant-specifieke ids <-> namen (groepen, locaties, authenticatiesterktes), per klant per bewerking onthouden."""

    def __init__(self, c):
        self.c = c
        self.groep: dict[str, str] = {}
        self._loc: list | None = None
        self._sterkte: list | None = None
        self.gemaakt: list[str] = []
        self.maak = True            # ontbrekende groepen aanmaken (overzetten: keuze)
        self.assign = True          # toewijzingen meenemen (overzetten: keuze)
        self.waarsch: list[str] = []
        self._flt: list | None = None
        self._apps: list | None = None

    def groepen(self, ids) -> None:
        nieuw = [i for i in {str(i) for i in ids if i} if i not in self.groep and i not in SLEUTELWOORD and not i.startswith('grp:')]
        for i in range(0, len(nieuw), 900):
            try:
                r = self.c.g.post('/directoryObjects/getByIds', {'ids': nieuw[i:i + 900], 'types': ['group']})
                for g in r.get('value') or []:
                    self.groep[g['id']] = g.get('displayName') or g['id']
            except ApiFout as e:
                log.info('Groepsnamen ophalen: %s', e)

    def locaties(self) -> list[dict]:
        if self._loc is None:
            try:
                self._loc = self.c.g.all(LOC_PAD)
            except ApiFout:
                self._loc = []
        return self._loc

    def sterktes(self) -> list[dict]:
        if self._sterkte is None:
            try:
                self._sterkte = self.c.g.all(STERKTE_PAD)
            except ApiFout:
                self._sterkte = []
        return self._sterkte

    # ---- naam -> id bij de klant (zo nodig aanmaken)
    def groep_id(self, n: str, maak: bool = True) -> str | None:
        for i, x in self.groep.items():
            if x == n:
                return i
        q = n.replace("'", "''")
        r = self.c.g.get(f"/groups?$filter=displayName eq '{q}'&$select=id,displayName&$top=2")
        v = r.get('value') or []
        if v:
            self.groep[v[0]['id']] = n
            return v[0]['id']
        if not maak:
            return None
        nick = re.sub(r'[^A-Za-z0-9]', '', n)[:40] or 'groep'
        g = self.c.g.post('/groups', {'displayName': n, 'mailEnabled': False, 'securityEnabled': True, 'mailNickname': f'{nick}{secrets.token_hex(2)}',
                                      'description': 'Aangemaakt door Justdata beheer (baseline): vul de leden aan.'})
        self.groep[g['id']] = n
        self.gemaakt.append(n)
        return g['id']

    def loc_id(self, n: str, body: dict | None) -> str | None:
        x = next((x for x in self.locaties() if x.get('displayName') == n), None)
        if x:
            return x['id']
        if not body:
            return None
        x = self.c.g.post(LOC_PAD, {**body, 'displayName': n})
        self.locaties().append(x)
        return x['id']

    def sterkte_id(self, n: str) -> str | None:
        return next((x['id'] for x in self.sterktes() if x.get('displayName') == n), None)

    # ---- toewijzingsfilters en apps (Intune), op naam
    def filters(self) -> list[dict]:
        if self._flt is None:
            try:
                self._flt = self.c.g.all(DM + '/assignmentFilters')
            except ApiFout:
                self._flt = []
        return self._flt

    def filter_id(self, n: str, body: dict | None) -> str | None:
        x = next((x for x in self.filters() if x.get('displayName') == n), None)
        if x:
            return x['id']
        if not body:
            return None
        x = self.c.g.post(DM + '/assignmentFilters', {**body, 'displayName': n})
        self.filters().append(x)
        self.waarsch.append(f"Toewijzingsfilter '{n}' aangemaakt.")
        return x.get('id')

    def apps(self) -> list[dict]:
        if self._apps is None:
            try:
                self._apps = self.c.g.all(BETA + '/deviceAppManagement/mobileApps?$select=id,displayName')
            except ApiFout:
                self._apps = []
        return self._apps

    def app_namen(self) -> dict[str, str]:
        return {x['id']: x.get('displayName') or x['id'] for x in self.apps() if x.get('id')}

    def app_id(self, n: str) -> str | None:
        return next((x['id'] for x in self.apps() if x.get('displayName') == n), None)


def _ingebouwd_sterkte(i: str) -> bool:
    return str(i).startswith('00000000-0000-0000-0000-00000000000')


# ------------------------------------------------------------------------------------------------ neutraal maken
def _toewijzing(a: list, nm: Namen, ids: bool, waarsch: list, item: dict | None = None, extra=()) -> list[dict]:
    """Toewijzingen tenant-onafhankelijk: groepen als 'grp:Naam', toewijzingsfilters als 'flt:Naam' (de filter zelf gaat mee in
    item['filters'] en wordt bij de doelklant aangemaakt als hij ontbreekt). `extra` = velden naast target (intent, settings, schema)."""
    nm.groepen([((x.get('target') or {}).get('groupId')) for x in a or [] if (x.get('target') or {}).get('groupId')])
    uit = []
    for x in a or []:
        t = dict(x.get('target') or {})
        soort = str(t.get('@odata.type') or '')
        fid = t.get('deviceAndAppManagementAssignmentFilterId')
        if fid and fid != NUL_ID and not ids:
            f = next((y for y in nm.filters() if y.get('id') == fid), None)
            if f and item is not None:
                n = f.get('displayName') or fid
                item.setdefault('filters', {})[n] = {k: v for k, v in _schoon(f).items() if k in ('@odata.type', 'description', 'platform', 'rule',
                                                                                                    'assignmentFilterManagementType')}
                t['deviceAndAppManagementAssignmentFilterId'] = 'flt:' + n
            else:
                waarsch.append('Een toewijzingsfilter is niet overgenomen (niet gevonden).')
                t.pop('deviceAndAppManagementAssignmentFilterId', None)
                t.pop('deviceAndAppManagementAssignmentFilterType', None)
        if 'groupId' in t and not ids:
            t['groupId'] = 'grp:' + nm.groep.get(t['groupId'], t['groupId'])
        y = {'target': _schoon({k: v for k, v in t.items() if k in ('@odata.type', 'groupId', 'deviceAndAppManagementAssignmentFilterId',
                                                                     'deviceAndAppManagementAssignmentFilterType')}), 'soort': soort}
        ex = {k: _schoon(x[k]) for k in extra if x.get(k) is not None}
        if ex:
            y['extra'] = ex
        uit.append(y)
    return uit


def neutraal(c, soort: str, x: dict, ids: bool = False, nm: Namen | None = None) -> dict:
    """Policy in tenant-onafhankelijke vorm: {kind, name, body, assign, locs, warn, skip}."""
    nm = nm or Namen(c)
    w: list[str] = []
    item = {'kind': soort, 'name': naam(soort, x), 'warn': w, 'locs': {}, 'assign': [], 'skip': ''}
    if soort in X.SOORT:
        S = X.SOORT[soort]
        tekst, skip = S.noot(x)
        if skip:
            item['skip'] = tekst
        S.neutraal(c, x, ids, nm, w, item)
        item['warn'] = sorted(set(w))
        item['fp'] = vinger(item)
        return item
    if soort == 'ca':
        body = {k: copy.deepcopy(x.get(k)) for k in ('displayName', 'state', 'conditions', 'grantControls', 'sessionControls')}
        body = _schoon(body)
        cnd = body.setdefault('conditions', {})
        u = cnd.setdefault('users', {})
        nm.groepen((u.get('includeGroups') or []) + (u.get('excludeGroups') or []))
        if not ids:
            weg_in = [i for i in u.get('includeUsers') or [] if i not in SLEUTELWOORD]
            if weg_in:
                w.append(f'{len(weg_in)} losse gebruiker(s) bij "geldt voor" niet overgenomen (die bestaan bij een andere klant niet).')
            u['includeUsers'] = [i for i in u.get('includeUsers') or [] if i in SLEUTELWOORD]
            u['excludeUsers'] = [i for i in u.get('excludeUsers') or [] if i in SLEUTELWOORD]
            for k in ('includeGroups', 'excludeGroups'):
                u[k] = ['grp:' + nm.groep.get(i, i) for i in u.get(k) or []]
            lo = cnd.get('locations') or {}
            lijst_loc = {l['id']: l for l in nm.locaties()}
            for k in ('includeLocations', 'excludeLocations'):
                if lo.get(k):
                    nieuw = []
                    for i in lo[k]:
                        if i in ('All', 'AllTrusted', '00000000-0000-0000-0000-000000000000'):
                            nieuw.append(i)
                        elif i in lijst_loc:
                            n = lijst_loc[i].get('displayName') or i
                            nieuw.append('loc:' + n)
                            item['locs'][n] = _zonder_meta(lijst_loc[i])
                        else:
                            w.append('Een onbekende locatie is niet overgenomen.')
                    lo[k] = nieuw
            st = (body.get('grantControls') or {}).get('authenticationStrength')
            if st and not _ingebouwd_sterkte(st.get('id', '')):
                n = st.get('displayName') or next((s.get('displayName') for s in nm.sterktes() if s['id'] == st.get('id')), '')
                body['grantControls']['authenticationStrength'] = {'id': 'str:' + n}
            elif st:
                body['grantControls']['authenticationStrength'] = {'id': st['id']}
        else:
            st = (body.get('grantControls') or {}).get('authenticationStrength')
            if st:
                body['grantControls']['authenticationStrength'] = {'id': st.get('id')}
        item['body'] = body
    elif soort == 'loc':
        item['body'] = _zonder_meta(x)
    elif soort == 'sc':
        inst = []
        for s in x.get('settings') or []:
            si = _schoon(s.get('settingInstance') or {})
            inst.append({'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', 'settingInstance': si})
        tr = (x.get('templateReference') or {}).get('templateId') or ''
        item['body'] = _schoon({'name': x.get('name'), 'description': x.get('description') or '', 'platforms': x.get('platforms'),
                                'technologies': x.get('technologies'), 'templateReference': {'templateId': tr} if tr else None, 'settings': inst})
        item['assign'] = _toewijzing(x.get('assignments'), nm, ids, w, item=item)
    elif soort == 'cp':
        item['body'] = _zonder_meta(x)
        acties = []
        for r in x.get('scheduledActionsForRule') or []:
            conf = [{k: v for k, v in _schoon(a).items() if k in ('actionType', 'gracePeriodHours', 'notificationTemplateId', 'notificationMessageCCList')}
                    for a in r.get('scheduledActionConfigurations') or []]
            if not ids:
                for a in conf:
                    if a.get('notificationTemplateId') and not str(a['notificationTemplateId']).startswith('00000000-0000-0000-0000-000000000000'):
                        a['notificationTemplateId'] = '00000000-0000-0000-0000-000000000000'
                        w.append('De e-mailmelding bij niet-naleven is niet overgenomen (meldingssjablonen zijn per klant).')
                    a['notificationMessageCCList'] = []
            acties.append({'ruleName': r.get('ruleName') or 'PasswordRequired', 'scheduledActionConfigurations': conf})
        item['acties'] = acties or [{'ruleName': 'PasswordRequired', 'scheduledActionConfigurations': [
            {'actionType': 'block', 'gracePeriodHours': 0, 'notificationTemplateId': '00000000-0000-0000-0000-000000000000', 'notificationMessageCCList': []}]}]
        item['assign'] = _toewijzing(x.get('assignments'), nm, ids, w, item=item)
    elif soort == 'dc':
        body = _zonder_meta(x)
        if any(o.get('isEncrypted') for o in body.get('omaSettings') or []):
            item['skip'] = 'Bevat versleutelde instellingen (bijvoorbeeld een sleutel of wachtwoord); die geeft Microsoft niet terug.'
        item['body'] = body
        item['assign'] = _toewijzing(x.get('assignments'), nm, ids, w, item=item)
    elif soort == 'gp':
        item['body'] = {'displayName': x.get('displayName'), 'description': x.get('description') or ''}
        defs = []
        for d in x.get('definitionValues') or []:
            pres = []
            for p in d.get('presentationValues') or []:
                q = {k: v for k, v in _schoon(p).items() if k in ('@odata.type', 'value', 'values')}
                q['pid'] = (p.get('presentation') or {}).get('id')
                pres.append(q)
            defs.append({'def': (d.get('definition') or {}).get('id'), 'name': (d.get('definition') or {}).get('displayName') or '',
                         'enabled': bool(d.get('enabled')), 'pres': sorted(pres, key=lambda q: str(q.get('pid')))})
        item['defs'] = sorted(defs, key=lambda d: str(d['def']))
        item['assign'] = _toewijzing(x.get('assignments'), nm, ids, w, item=item)
    else:
        raise ApiFout('Onbekende soort policy.')
    item['fp'] = vinger(item)
    return item


def _sorteer(x):
    if isinstance(x, dict):
        return {k: _sorteer(v) for k, v in sorted(x.items())}
    if isinstance(x, list):
        v = [_sorteer(i) for i in x]
        return sorted(v, key=lambda i: json.dumps(i, sort_keys=True)) if all(not isinstance(i, (dict, list)) for i in v) else v
    return x


def kern(item: dict):
    """Wat telt bij vergelijken (zonder naam, status en de uitzonderingen die de app zelf toevoegt)."""
    s, b = item['kind'], item.get('body') or {}
    if s in X.SOORT:
        return X.SOORT[s].kern(item)
    if s == 'ca':
        cnd = copy.deepcopy(b.get('conditions') or {})
        u = cnd.get('users') or {}
        u.pop('excludeGuestsOrExternalUsers', None)
        u['excludeUsers'] = [i for i in u.get('excludeUsers') or [] if i in SLEUTELWOORD]
        u['includeUsers'] = [i for i in u.get('includeUsers') or [] if i in SLEUTELWOORD]
        return _sorteer({'conditions': cnd, 'grant': b.get('grantControls') or {}, 'session': b.get('sessionControls') or {}})
    if s == 'sc':
        return {'t': (b.get('templateReference') or {}).get('templateId', ''), 'platforms': b.get('platforms'),
                's': sorted(json.dumps(_sorteer(x['settingInstance']), sort_keys=True) for x in b.get('settings') or [])}
    if s == 'gp':
        return [_sorteer({k: v for k, v in d.items() if k != 'name'}) for d in item.get('defs') or []]
    return _sorteer({k: v for k, v in b.items() if k not in ('displayName', 'description', 'name')})


def vinger(item: dict) -> str:
    return hashlib.sha1(json.dumps(kern(item), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def verschillen(a, b, pad: str = '', uit: list | None = None) -> list[str]:
    """Paden die verschillen tussen twee kernen (hooguit 12), voor 'wat is er anders'."""
    uit = [] if uit is None else uit
    if len(uit) >= 12:
        return uit
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                verschillen(a.get(k), b.get(k), f'{pad}.{k}' if pad else k, uit)
    elif a != b:
        uit.append(pad or '(inhoud)')
    return uit


# ------------------------------------------------------------------------------------------------ meten
class Stand:
    """Wat een klant heeft, per soort: lijst + namen (één keer per meting opgehaald)."""

    def __init__(self, c):
        self.c, self.nm, self._l, self._v = c, Namen(c), {}, {}

    def lijst(self, soort: str) -> list[dict]:
        if soort not in self._l:
            self._l[soort] = lijst(self.c, soort)
        return self._l[soort]

    def zoek(self, soort: str, n: str) -> dict | None:
        return next((x for x in self.lijst(soort) if naam(soort, x) == n), None)

    def zoek_item(self, item: dict) -> dict | None:
        return zoek(self.lijst(item['kind']), item)

    def neutraal(self, soort: str, x: dict) -> dict:
        k = (soort, x.get('_c', 0), x['id'])     # ids zijn alleen uniek per verzameling
        if k not in self._v:
            self._v[k] = neutraal(self.c, soort, vol(self.c, soort, x), nm=self.nm)
        return self._v[k]


def zoek(lijst_: list[dict], item: dict) -> dict | None:
    """Het object bij de klant dat bij dit item hoort (op naam; per soort kan dat anders zijn, zoals standaardbeleid)."""
    s = item['kind']
    if s in X.SOORT:
        return X.SOORT[s].zoek(lijst_, item)
    return next((x for x in lijst_ if naam(s, x) == item['name']), None)


def meet(stand: Stand, item: dict) -> tuple[str, str]:
    soort, n = item['kind'], item['name']
    s = SOORTEN[soort][3]
    try:
        x = stand.zoek_item(item)
    except ApiFout as e:
        return 'onbekend', f'Kon niet worden gelezen: {str(e)[:160]}'
    if not x:
        return 'afwijking', f"{s[:1].upper() + s[1:]} '{n}' ontbreekt."
    try:
        nu = stand.neutraal(soort, x)
    except ApiFout as e:
        return 'onbekend', f'Kon niet worden gelezen: {str(e)[:160]}'
    if nu['fp'] != item['fp']:
        dif = verschillen(kern(item), kern(nu))
        return 'afwijking', f"'{n}' wijkt af van de baseline" + (f" ({', '.join(dif[:5])})" if dif else '') + '.'
    if soort == 'ca':
        if x.get('state') == RAPPORT:
            return 'rapport', f"'{n}' is gelijk aan de baseline, maar kijkt nog alleen mee (alleen rapporteren)."
        if x.get('state') != 'enabled':
            return 'afwijking', f"'{n}' is gelijk aan de baseline, maar staat uit."
    if soort in ('sc', 'cp', 'dc', 'gp') + tuple(k for k, v in X.SOORT.items() if v.assign) and item.get('assign') and 'assignments' in x \
            and not x.get('assignments'):
        return 'afwijking', f"'{n}' is gelijk aan de baseline, maar nergens toegewezen."
    return 'ok', f"'{n}' is gelijk aan de baseline."


# ------------------------------------------------------------------------------------------------ zetten
def _doel(target: dict, nm: Namen, filters: dict | None = None) -> dict | None:
    """Doel bij deze klant: groep op naam (zo nodig aanmaken, behalve als nm.maak uit staat: dan None) en filter op naam."""
    t = dict(target)
    g = str(t.get('groupId') or '')
    if g.startswith('grp:'):
        t['groupId'] = nm.groep_id(g[4:], maak=nm.maak)
        if not t['groupId']:
            nm.waarsch.append(f"Groep '{g[4:]}' ontbreekt bij deze klant: die toewijzing is overgeslagen.")
            return None
    f = str(t.get('deviceAndAppManagementAssignmentFilterId') or '')
    if f.startswith('flt:'):
        fid = nm.filter_id(f[4:], (filters or {}).get(f[4:]))
        if fid:
            t['deviceAndAppManagementAssignmentFilterId'] = fid
        else:
            nm.waarsch.append(f"Toewijzingsfilter '{f[4:]}' ontbreekt: toegewezen zonder filter.")
            t.pop('deviceAndAppManagementAssignmentFilterId', None)
            t.pop('deviceAndAppManagementAssignmentFilterType', None)
    return t


def _toewijzen(c, pad: str, item: dict, nm: Namen, sleutel: str = 'assignments', odata: str | None = None, los: bool = False) -> None:
    if not item.get('assign') or not nm.assign:
        return
    lijst_ = []
    for a in item['assign']:
        t = _doel(a['target'], nm, item.get('filters'))
        if t is None:
            continue
        y = {'target': t, **(a.get('extra') or {})}
        if odata:
            y['@odata.type'] = odata
        lijst_.append(y)
    if los:
        for y in lijst_:
            c.g.post(pad + '/assignments', y)
        return
    c.g.post(pad + '/assign', {sleutel: lijst_})


def _ca_body(c, item: dict, keus: dict, nm: Namen, bestaand: dict | None) -> dict:
    b = copy.deepcopy(item['body'])
    cnd = b.setdefault('conditions', {})
    u = cnd.setdefault('users', {})
    for k in ('includeGroups', 'excludeGroups'):
        u[k] = [x for x in (nm.groep_id(i[4:], maak=nm.maak) if str(i).startswith('grp:') else i for i in u.get(k) or []) if x]
    lo = cnd.get('locations') or {}
    for k in ('includeLocations', 'excludeLocations'):
        if lo.get(k):
            lo[k] = [x for x in (nm.loc_id(i[4:], item.get('locs', {}).get(i[4:])) if str(i).startswith('loc:') else i for i in lo[k]) if x]
    st = (b.get('grantControls') or {}).get('authenticationStrength')
    if st and str(st.get('id', '')).startswith('str:'):
        i = nm.sterkte_id(st['id'][4:])
        if i:
            st['id'] = i
        else:
            b['grantControls'].pop('authenticationStrength', None)
            b['grantControls']['builtInControls'] = sorted(set(b['grantControls'].get('builtInControls') or []) | {'mfa'})
    if not keus.get('restore'):
        if not (u.get('includeUsers') or u.get('includeGroups') or u.get('includeRoles') or u.get('includeGuestsOrExternalUsers')):
            raise ApiFout('Dit beleid gold in de voorbeeldklant alleen voor losse gebruikers; pas het daar aan (gebruik een groep) en leg opnieuw vast.')
        u['excludeUsers'] = sorted(set(u.get('excludeUsers') or []) | set(keus.get('exclude') or []))
        eg = u.get('excludeGuestsOrExternalUsers') or {}
        soorten = [s for s in str(eg.get('guestOrExternalUserTypes') or '').split(',') if s]
        if GDAP not in soorten:
            soorten.append(GDAP)
        u['excludeGuestsOrExternalUsers'] = {'guestOrExternalUserTypes': ','.join(soorten), 'externalTenants': eg.get('externalTenants') or ALLE_TENANTS}
        aan = (bestaand or {}).get('state') == 'enabled' or keus.get('mode') == 'on'
        b['state'] = 'enabled' if aan else RAPPORT
    b['displayName'] = item['name']
    return b


def zet(c, item: dict, keus: dict | None = None) -> str:
    """Policy bij deze klant zoals in de baseline (of de back-up: keus.restore). Geeft een korte tekst terug."""
    keus = keus or {}
    soort, n = item['kind'], item['name']
    if item.get('skip'):
        raise ApiFout(f"'{n}' kan niet worden overgezet: {item['skip']}")
    nm = Namen(c)
    nm.maak, nm.assign = keus.get('groups', True), keus.get('assign', True)
    bestaand = None
    alle = lijst(c, soort)
    if keus.get('restore') and keus.get('id'):
        bestaand = next((x for x in alle if x.get('id') == keus['id']), None)
    bestaand = bestaand or zoek(alle, item)
    extra = ''
    if soort in X.SOORT:
        tekst = X.SOORT[soort].zet(c, item, keus, nm, bestaand)
        if nm.gemaakt:
            tekst += f"; lege groep(en) aangemaakt, vul de leden aan: {', '.join(nm.gemaakt)}"
        if nm.waarsch:
            tekst += '; ' + '; '.join(dict.fromkeys(nm.waarsch))[:600]
        return tekst
    if soort == 'ca':
        if (bestaand or {}).get('state') == 'enabled' and 'exclude' in keus and not keus['exclude'] and not keus.get('restore') and not keus.get('noBreakglass'):
            raise ApiFout(f"'{n}' staat bij deze klant al aan en er is geen noodaccount gevonden (naam met nood of breakglass). Aanpassen werkt direct en kan iemand "
                          'buitensluiten: maak eerst een noodaccount aan en probeer het opnieuw.')
        body = _ca_body(c, item, keus, nm, bestaand)
        M._ca_post(c, bestaand['id'] if bestaand else None, body)
        extra = ' (alleen rapporteren)' if body.get('state') == RAPPORT else ''
    elif soort == 'loc':
        body = {**item['body'], 'displayName': n}
        if bestaand:
            c.g.patch(f"{LOC_PAD}/{bestaand['id']}", body)
        else:
            c.g.post(LOC_PAD, body)
    elif soort == 'sc':
        body = {**item['body'], 'name': n}
        if bestaand:
            c.g.req('PUT', f"{DM}/configurationPolicies/{bestaand['id']}", body)
            pid = bestaand['id']
        else:
            pid = c.g.post(f'{DM}/configurationPolicies', body)['id']
        _toewijzen(c, f'{DM}/configurationPolicies/{pid}', item, nm)
    elif soort == 'cp':
        body = {**item['body'], 'displayName': n}
        if bestaand:
            c.g.patch(f"{DM}/deviceCompliancePolicies/{bestaand['id']}", body)
            pid = bestaand['id']
        else:
            pid = c.g.post(f'{DM}/deviceCompliancePolicies', {**body, 'scheduledActionsForRule': item.get('acties') or []})['id']
        _toewijzen(c, f'{DM}/deviceCompliancePolicies/{pid}', item, nm)
    elif soort == 'dc':
        body = {**item['body'], 'displayName': n}
        if bestaand:
            c.g.patch(f"{DM}/deviceConfigurations/{bestaand['id']}", body)
            pid = bestaand['id']
        else:
            pid = c.g.post(f'{DM}/deviceConfigurations', body)['id']
        _toewijzen(c, f'{DM}/deviceConfigurations/{pid}', item, nm)
    elif soort == 'gp':
        if bestaand:
            pid = bestaand['id']
            c.g.patch(f'{DM}/groupPolicyConfigurations/{pid}', {**item['body'], 'displayName': n})
            oud = [d['id'] for d in c.g.all(f'{DM}/groupPolicyConfigurations/{pid}/definitionValues?$select=id')]
        else:
            pid = c.g.post(f'{DM}/groupPolicyConfigurations', {**item['body'], 'displayName': n})['id']
            oud = []
        bij = []
        for d in item.get('defs') or []:
            pres = []
            for p in d.get('pres') or []:
                q = {k: v for k, v in p.items() if k != 'pid'}
                q['presentation@odata.bind'] = f"{DM}/groupPolicyDefinitions('{d['def']}')/presentations('{p['pid']}')"
                pres.append(q)
            bij.append({'enabled': d['enabled'], 'definition@odata.bind': f"{DM}/groupPolicyDefinitions('{d['def']}')", 'presentationValues': pres})
        c.g.post(f'{DM}/groupPolicyConfigurations/{pid}/updateDefinitionValues', {'added': bij, 'updated': [], 'deletedIds': oud})
        _toewijzen(c, f'{DM}/groupPolicyConfigurations/{pid}', item, nm)
    else:
        raise ApiFout('Onbekende soort policy.')
    if nm.gemaakt:
        extra += f"; lege groep(en) aangemaakt, vul de leden aan: {', '.join(nm.gemaakt)}"
    if nm.waarsch:
        extra += '; ' + '; '.join(dict.fromkeys(nm.waarsch))[:600]
    return f"{'bijgewerkt' if bestaand else 'aangemaakt'}{extra}"


# ------------------------------------------------------------------------------------------------ vastleggen en back-up
def beschikbaar(c, kan: dict) -> list[dict]:
    """Wat er bij een (voorbeeld)klant vast te leggen is, per soort (alleen wat de licentie toestaat)."""
    from .clients import Draden
    soorten = [(s, v) for s, v in SOORTEN.items() if all(kan.get(x) for x in v[2])]

    def een(sv) -> list[dict]:
        soort, (titel, _p, _lic, _k) = sv
        uit = []
        try:
            for x in lijst(c, soort):
                n = naam(soort, x)
                noot, skip, info = '', False, ''
                if soort in X.SOORT:
                    noot, skip = X.SOORT[soort].noot(x)
                    info = X.SOORT[soort].info(x)
                elif soort == 'ca' and n.startswith('Justdata - '):
                    noot = 'Zit al in de pakketten van de app.'
                elif soort == 'dc' and any(o.get('isEncrypted') for o in x.get('omaSettings') or []):
                    noot, skip = 'Bevat versleutelde instellingen: kan niet worden overgezet.', True
                if soort == 'ca':
                    info = {'enabled': 'aan', 'disabled': 'uit', RAPPORT: 'alleen rapporteren'}.get(x.get('state') or '', '')
                uit.append({'kind': soort, 'kindText': titel, 'group': X.GROEP.get(soort, ''), 'id': x['id'], 'name': n, 'note': noot, 'skip': skip,
                            'info': info, 'state': x.get('state') or '', 'assigned': bool(x.get('assignments'))})
        except Exception as e:  # noqa: BLE001 - één soort mag de rest niet tegenhouden
            uit.append({'kind': soort, 'kindText': titel, 'group': X.GROEP.get(soort, ''), 'id': '', 'name': '', 'error': str(e)[:200]})
        return uit
    with Draden(max_workers=6) as ex:
        return [x for deel in ex.map(een, soorten) for x in deel]


def vastleggen(c, soort: str, pid: str) -> dict:
    x = next((x for x in lijst(c, soort) if x.get('id') == pid), None)
    if not x:
        raise ApiFout('Deze policy bestaat niet (meer) bij de voorbeeldklant.')
    return neutraal(c, soort, vol(c, soort, x))


def lees_alles(c, kan: dict) -> dict:
    """Alle policies van een klant, volledig (voor de back-up). Per soort; een soort die faalt geeft {'_fout': tekst}."""
    from .clients import Draden
    uit: dict = {}
    for soort, (_t, _p, lic, _k) in SOORTEN.items():
        if soort not in BASIS or not all(kan.get(x) for x in lic):   # v2.163: de extra soorten (overzetten) niet in de nachtelijke back-up
            continue
        try:
            l = lijst(c, soort)
            with Draden(max_workers=6) as ex:
                uit[soort] = [_schoon(v) for v in ex.map(lambda x: vol(c, soort, x), l)]
        except Exception as e:  # noqa: BLE001 - één soort mag de rest niet tegenhouden
            uit[soort] = {'_fout': str(e)[:200]}
    return uit


def herstel(c, soort: str, obj: dict) -> str:
    """Een versie uit de back-up terugzetten bij dezelfde klant (alle ids blijven gelden, status zoals in de back-up)."""
    item = neutraal(c, soort, obj, ids=True)
    if soort == 'ca':
        item['body']['state'] = obj.get('state') or RAPPORT
    return zet(c, item, {'restore': True, 'id': obj.get('id')})


# ------------------------------------------------------------------------------------------------ extra soorten (v2.163)
BASIS = frozenset(SOORTEN)   # de soorten van v2.162 (back-up en bewaking)
from . import h_beleidsoorten as X  # noqa: E402 - onderaan: h_beleidsoorten gebruikt de functies hierboven
SOORTEN.update(X.META)
