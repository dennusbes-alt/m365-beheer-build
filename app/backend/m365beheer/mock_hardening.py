"""Testmodus voor Tenanthardening (v2.164): breidt de nep-tenants van mock_baselines uit met postvakken en MRM-retentie, Teams,
apparaatregistratiebeleid, Autopilot, registratiecampagne, groepsverloop, Microsoft Defender-kwetsbaarheden en Datto RMM-patchstatus.
De echte meet- en zetlogica van h_hardeningregels draait hierop. Geen echte namen of domeinen."""
from __future__ import annotations

import uuid
import zlib

from . import h_aibeheer as _HAI
from . import h_apparatenrapport as _AR
from . import mock_baselines as MB
from .clients import ApiFout

LEEG = '00000000-0000-0000-0000-000000000000'


def _nr(x) -> int:
    return zlib.crc32(str(id(x)).encode()) % 7


# ------------------------------------------------------------------ Exchange: postvakken en MRM
_X_INIT = MB._X.__init__
_X_RUN = MB._X.run


def _x_init(s, soort, nr):
    _X_INIT(s, soort, nr)
    s.st['Get-Mailbox'] = [{'Name': n, 'Identity': f'{n}@voorbeeld.nl', 'PrimarySmtpAddress': f'{n}@voorbeeld.nl', 'DisplayName': d,
                            'RecipientTypeDetails': t, 'RetentionPolicy': 'Default MRM Policy', 'ArchiveGuid': (uuid.uuid4().hex if (nr + i) % 3 == 0 else LEEG)}
                           for i, (n, d, t) in enumerate((('a', 'Medewerker A', 'UserMailbox'), ('b', 'Medewerker B', 'UserMailbox'),
                                                          ('c', 'Medewerker C', 'UserMailbox'), ('info', 'Info', 'SharedMailbox')))]
    s.st['Get-RetentionPolicyTag'] = [{'Name': 'Default 2 year move to archive', 'Type': 'All', 'AgeLimitForRetention': '730.00:00:00', 'RetentionAction': 'MoveToArchive',
                                       'RetentionEnabled': True, 'SystemTag': False}]
    s.st['Get-RetentionPolicy'] = [{'Name': 'Default MRM Policy', 'IsDefault': True, 'RetentionPolicyTagLinks': ['Default 2 year move to archive']}]
    s.st['Get-OrganizationConfig'][0]['AutoExpandingArchiveEnabled'] = False


def _x_run(s, cmd, **kw):
    if cmd == 'Enable-Mailbox':
        mb = next((m for m in s.st['Get-Mailbox'] if kw.get('Identity') in (m['Identity'], m['PrimarySmtpAddress'])), None)
        if mb is None:
            raise ApiFout(f"Couldn't find object \"{kw.get('Identity')}\".")
        if mb['RecipientTypeDetails'] == 'SharedMailbox':
            raise ApiFout('The mailbox needs a license (Exchange Online Plan 2 or Exchange Online Archiving) to enable an archive.')
        mb['ArchiveGuid'] = uuid.uuid4().hex
        return []
    if cmd == 'Set-OrganizationConfig' and kw.get('AutoExpandingArchive'):
        s.st['Get-OrganizationConfig'][0]['AutoExpandingArchiveEnabled'] = True
        return []
    if cmd == 'Set-RetentionPolicy' and kw.get('IsDefault'):
        for p in s.st['Get-RetentionPolicy']:
            p['IsDefault'] = p.get('Name') == kw.get('Identity')
        return []
    return _X_RUN(s, cmd, **kw)


# ------------------------------------------------------------------ Purview: zoals echt (gezien 29-12-2026)
_IP_RUN = MB._IP.run


def _ip_run(s, cmd, **kw):
    if cmd in ('New-RetentionCompliancePolicy', 'Set-RetentionCompliancePolicy') and any('Teams' in k for k in kw):
        raise ApiFout('Teams Chat and Channel policies are not supported using this cmdlet, Use NewAppRetention cmdlet', 500)
    if cmd == 'Get-RetentionCompliancePolicy':
        alle = _IP_RUN(s, cmd)
        teams = [p for p in alle if p.get('TeamsChatLocation') or p.get('TeamsChannelLocation')]
        return teams if kw.get('TeamsPolicyOnly') else [p for p in alle if p not in teams]
    return _IP_RUN(s, cmd, **kw)


MB._IP.run = _ip_run
MB._X.__init__ = _x_init
MB._X.run = _x_run


# ------------------------------------------------------------------ Graph
_G_INIT, _G_ALL, _G_GET, _G_PATCH, _G_POST, _G_REQ = MB._G.__init__, MB._G.all, MB._G.get, MB._G.patch, MB._G.post, MB._G.req


def _g_init(s, soort, nr):
    _G_INIT(s, soort, nr)
    s.devreg = {'id': 'deviceRegistrationPolicy', 'userDeviceQuota': 50, 'azureADJoin': {'isAdminConfigurable': True, 'localAdmins': {
        'enableGlobalAdmins': True, 'registeringUsers': {'@odata.type': '#microsoft.graph.allDeviceRegistrationMembership'}}},
        'localAdminPassword': {'isEnabled': False}}
    s.devreg_403 = nr % 4 == 1   # zoals echt: zonder Policy.ReadWrite.DeviceConfiguration weigert Microsoft het wijzigen
    s.regcamp = {'state': 'disabled' if nr % 2 else 'default'}
    s.lifecycle = []
    s.instellingen = {}
    if soort == 'premium':
        s.col['windowsAutopilotDeploymentProfiles'] = [{'id': f'ap{nr}', '@odata.type': '#microsoft.graph.azureADWindowsAutopilotDeploymentProfile',
                                                        'displayName': 'Standaard Autopilot', 'outOfBoxExperienceSetting': {'userType': 'administrator', 'hidePrivacySettings': True}}]


def _team_leden(p: str) -> list:
    g = p.split('/')[2]
    if '/owners' in p:
        return [] if g == 'g2' else [{'id': 'u1', 'displayName': 'Medewerker A', 'userType': 'Member'}][:1] + \
            ([{'id': 'u2', 'displayName': 'Medewerker B', 'userType': 'Member'}] if g == 'g3' else [])
    return [{'id': 'u1', 'userType': 'Member'}, {'id': 'u2', 'userType': 'Member'}] + ([{'id': 'x1', 'userType': 'Guest'}] if g == 'g1' else [])


def _g_batch(s, paden, tegelijk=4):
    if paden and ('/owners?' in paden[0] and 'userType' in paden[0] or '/members?' in paden[0]):
        return [_team_leden(p) for p in paden]
    return MB._G.__dict__['_batch_echt'](s, paden, tegelijk)


def _cp_id(p: str) -> str:
    return p.split("configurationPolicies('")[1].split("')")[0] if "configurationPolicies('" in p else p.split('/configurationPolicies/')[1].split('/')[0]


def _g_all(s, p):
    if 'configurationPolicies' in p and "name eq '" in p:
        n = p.split("name eq '", 1)[1].split("'", 1)[0]
        return [dict(x) for x in s.ep if x.get('name') == n]
    if 'configurationPolicies' in p and '/settings' in p:
        pid = _cp_id(p)
        return list(next((x.get('settings') or [] for x in s.ep if x['id'] == pid), []))
    if p.startswith('/groupLifecyclePolicies'):
        return [dict(x) for x in s.lifecycle]
    if 'winGetApp' in p:
        return [dict(x) for x in s.col.get('mobileApps') or [] if 'winGetApp' in str(x.get('@odata.type'))]
    return _G_ALL(s, p)


def _g_get(s, p):
    if 'deviceRegistrationPolicy' in p:
        return {'@odata.context': 'x', **{k: (dict(v) if isinstance(v, dict) else v) for k, v in s.devreg.items()}}
    if p.rstrip('/').endswith('/policies/authenticationMethodsPolicy'):
        r = _G_GET(s, p)
        r['registrationEnforcement'] = {'authenticationMethodsRegistrationCampaign': dict(s.regcamp)}
        return r
    return _G_GET(s, p)


def _g_patch(s, p, body):
    if p.rstrip('/').endswith('/policies/authenticationMethodsPolicy'):
        rc = ((body.get('registrationEnforcement') or {}).get('authenticationMethodsRegistrationCampaign')) or {}
        s.regcamp.update(rc)
        return {}
    if '/authenticationMethodConfigurations/' in p:
        mid = p.rsplit('/', 1)[-1]
        if not any(x['id'] == mid for x in s.methoden):
            s.methoden.append({'id': mid, 'state': body.get('state', 'disabled')})
            return {}
    if p.startswith('/groupLifecyclePolicies/'):
        for x in s.lifecycle:
            if x['id'] == p.rsplit('/', 1)[-1]:
                x.update(body)
        return {}
    return _G_PATCH(s, p, body)


def _g_post(s, p, body=None):
    if p == '/groupLifecyclePolicies':
        x = {**body, 'id': f'lc{len(s.lifecycle) + 1}'}
        s.lifecycle.append(x)
        return x
    if p.endswith('/configurationPolicies') and body and body.get('settings'):
        x = _G_POST(s, p, body)
        return x
    return _G_POST(s, p, body)


def _g_req(s, m, p, body=None):
    if m == 'PUT' and 'deviceRegistrationPolicy' in p:
        if s.devreg_403:
            raise ApiFout('Insufficient privileges to complete the operation.', 403)
        s.devreg = {k: v for k, v in body.items() if k != '@odata.context'}
        return {}
    return _G_REQ(s, m, p, body)


MB._G.__init__ = _g_init
MB._G._batch_echt = MB._G.batch_all
MB._G.batch_all = _g_batch
MB._G.all, MB._G.get, MB._G.patch, MB._G.post, MB._G.req = _g_all, _g_get, _g_patch, _g_post, _g_req


# ------------------------------------------------------------------ Microsoft Defender (kwetsbaarheden)
def _mde(c, methode, pad, body=None):
    k = MB._TENANTS.get(getattr(c, 'tid', ''))
    if k is not None and k.soort != 'premium':
        raise ApiFout('Microsoft Defender for Endpoint/Business is niet beschikbaar bij deze klant (403 Forbidden).', 403)
    if pad.startswith('/exposureScore'):
        return {'score': 41.7}
    if pad.startswith('/vulnerabilities'):
        return {'value': [
            {'id': 'CVE-2026-21001', 'name': 'CVE-2026-21001', 'severity': 'Critical', 'exposedMachines': 3, 'publicExploit': True},
            {'id': 'CVE-2026-20777', 'name': 'CVE-2026-20777', 'severity': 'High', 'exposedMachines': 5, 'publicExploit': False},
            {'id': 'CVE-2026-19302', 'name': 'CVE-2026-19302', 'severity': 'High', 'exposedMachines': 1, 'exploitVerified': True},
            {'id': 'CVE-2026-17110', 'name': 'CVE-2026-17110', 'severity': 'Medium', 'exposedMachines': 6},
            {'id': 'CVE-2025-99001', 'name': 'CVE-2025-99001', 'severity': 'Low', 'exposedMachines': 2},
            {'id': 'CVE-2025-88000', 'name': 'CVE-2025-88000', 'severity': 'High', 'exposedMachines': 0}]}
    if pad.startswith('/recommendations'):
        return {'value': [{'recommendationName': 'Update Google Chrome', 'exposedMachinesCount': 4, 'severityScore': 8.1, 'status': 'Active'},
                          {'recommendationName': 'Update Microsoft Windows 11 (OS and built-in applications)', 'exposedMachinesCount': 2, 'severityScore': 7.4},
                          {'recommendationName': 'Turn on Microsoft Defender Credential Guard', 'exposedMachinesCount': 6, 'severityScore': 4.0}]}
    return {}


_HAI._mde = _mde


# ------------------------------------------------------------------ Datto RMM (patchstatus)
def _datto():
    rij = (('PC-KANTOOR-01', 'FullyPatched'), ('PC-KANTOOR-02', 'ApprovedPending'), ('LT-VERKOOP-03', 'FullyPatched'),
           ('LT-DIRECTIE-01', 'RebootRequired'), ('PC-RECEPTIE', 'NoPolicy'), ('SRV-DC01', 'FullyPatched'))
    return [{'name': n, 'site': 'Voorbeeldklant', 'user': 'VOORBEELD\\medewerker', 'os': 'Windows 11 Pro', 'online': True, 'last': '2026-12-21',
             'avProduct': 'Datto EDR', 'avStatus': 'RunningAndUpToDate', 'patchStatus': p, 'av': 'datto',
             'patchState': _AR._patch({'patch': p}), 'org': 'tmock', 'orgName': 'Voorbeeldklant', 'reboot': p == 'RebootRequired'} for n, p in rij]


_AR._datto = _datto
_AR_ORG = _AR._org_van_tenant


def _org_van_tenant(tid, naam):
    """Alleen voor de hardening-schermen hoort elke klant bij de nep-computers hierboven; elders elke klant zijn eigen organisatie."""
    import sys
    return ('tmock', naam) if sys._getframe(1).f_globals.get('__name__', '').endswith('h_hardeningregels') else _AR_ORG(tid, naam)


_AR._org_van_tenant = _org_van_tenant
