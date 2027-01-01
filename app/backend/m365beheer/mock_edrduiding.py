"""Testmodus voor het duiden van Datto EDR-meldingen (v2.170): meldingen van elk soort (AI-programma, eigen Datto RMM-script, nagemaakt AI-programma,
ongewenste software, gecodeerde opdracht) en de controle op de computer zelf. De echte handlers van h_edrduiding draaien hierop."""
from __future__ import annotations

import base64
import json
import time

from .clients import ApiFout

COMP = {'uid': 'c-edrc', 'name': 'Justdata EDR-controle', 'variables': [{'name': 'EdrPath'}, {'name': 'EdrProcess'}]}
PS = 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe'
CLAUDE = 'C:\\Users\\anna\\AppData\\Local\\AnthropicClaude\\app-1.9.2\\claude.exe'
CURSOR = 'C:\\Users\\receptie\\AppData\\Local\\Programs\\cursor\\Cursor.exe'
RMM = 'C:\\ProgramData\\CentraStage\\AEMAgent\\AEMAgent.exe'
JOBS: dict = {}


def code(t: str) -> str:
    return base64.b64encode(t.encode('utf-16-le')).decode()


def regel(i: str, naam: str, host: str, agent: str, cmd: str, ouders: list[str], ernst: str = 'high', pad: str = PS, **x) -> dict:
    """Een melding van een gedragsregel, met de opdracht en de stamboom van programma's."""
    # de echte vorm van Datto EDR (gezien 1-1-2027): geen stamboom, maar losse velden voor ouder en grootouder; detectionEngine is de scanner, geen dreiging
    namen = ('parentProcess', 'grandParentProcess')
    familie = {k: w for n, p in zip(namen, reversed(ouders)) for k, w in ((n + 'Path', p), (n + 'Name', p.split('\\')[-1]))}
    return {'id': i, 'name': naam, 'severity': ernst, 'hostname': host, 'organizationName': 'Default RMM Org', 'type': 'rule', 'sourceName': naam, 'sourceType': 'rule', 'signal': 'process',
            'createdOn': '2026-12-30T10:12:00Z', 'eventTime': '2026-12-30T10:11:00Z', 'archived': False, 'agentId': agent, 'signed': True, 'avRatio': '0/71',
            'data': {'path': pad, 'commandLine': cmd, 'username': x.pop('user', 'KORENAAR\\anna'), 'name': pad.split('\\')[-1], 'md5': 'a' * 32, 'sha1': 'b' * 40, 'sha256': 'c' * 64,
                     'detectionEngine': 'rules', 'ruleId': 'r-' + i, 'ruleName': naam, 'ruleActions': {'alert': False, 'observe': True, 'test': False}, 'failed': False, **familie}, 'responseData': {}, **x}


MELDINGEN = [
    regel('ai1', 'Encoded PowerShell Command', 'KOR-LT-001', 'g1', f'powershell.exe -NoProfile -EncodedCommand {code("Get-ChildItem -Recurse | Select-Object Name, Length")}', ['C:\\Windows\\explorer.exe', CLAUDE]),
    *[regel(f'ai1{n}', naam, 'KOR-LT-001', 'g1', f'powershell.exe -NoProfile -Command "{cmd}"', [CLAUDE, 'C:\\Program Files\\Git\\usr\\bin\\bash.exe'], 'low', signal='True', flagName='Good', mitreTactic=groep)
      for n, naam, groep, cmd in (('a', 'Wallpaper Defacement', 'Impact', "Get-ItemProperty 'HKCU:\\Control Panel\\Desktop' -Name Wallpaper"), ('b', 'Process Discovery', 'Discovery', 'Get-Process'),
                                  ('c', 'Ingress Tool Transfer', 'Command and Control', 'curl.exe https://voorbeeld.test/x.json'))],
    regel('ai2', 'Browser Credential File Access', 'KOR-PC-RECEPTIE', 'g4', 'powershell.exe -Command "Copy-Item \'$env:LOCALAPPDATA\\Google\\Chrome\\User Data\\Default\\Login Data\' C:\\Temp\\x.db"', [CURSOR], user='KORENAAR\\receptie'),
    regel('ai3', 'Suspicious PowerShell Execution', 'KOR-LT-002', 'g5', 'powershell.exe -w hidden -Command "Get-Process"', ['C:\\Users\\Public\\claude.exe']),
    regel('rmm1', 'PowerShell Script Execution', 'DEWIT-SRV01', 'g2', 'powershell.exe -ExecutionPolicy Bypass -File C:\\ProgramData\\CentraStage\\Packages\\a1b2\\command.ps1', [RMM], 'medium', user='NT AUTHORITY\\SYSTEM'),
    regel('leeg1', 'Suspicious Process Chain', 'KOR-LT-001', 'g1', '', [CLAUDE], 'medium'),
    {'id': 'pua1', 'name': 'PUA/InstallCore.Gen', 'severity': 'low', 'hostname': 'KOR-PC-RECEPTIE', 'organizationName': 'Default RMM Org', 'type': 'epp', 'sourceName': 'Datto AV', 'sourceType': 'epp',
     'createdOn': '2026-12-30T11:00:00Z', 'archived': False, 'agentId': 'g4', 'data': {'threatName': 'PUA/InstallCore.Gen', 'filePath': 'C:\\Users\\receptie\\Downloads\\gratis-pdf-maker.exe',
                                                                                    'sha256': 'd' * 64}, 'responseData': {}, 'avRatio': '6/71', 'signed': False},
]


def uitvoer(var: dict) -> str:
    """Wat het component op de computer zou melden: bekende makers hebben een geldige handtekening."""
    def b(p: str) -> dict:
        maker = 'Anthropic, PBC' if 'AnthropicClaude' in p else 'Anysphere, Inc.' if '\\cursor\\' in p.lower() else 'Microsoft Windows' if p.startswith('C:\\Windows\\') else ''
        return {'path': p, 'exists': True, 'size': 123456, 'created': '2026-12-01 09:00', 'modified': '2026-12-01 09:00', 'company': maker, 'product': '', 'description': '', 'original': '',
                'signature': 'Valid' if maker else 'NotSigned', 'signer': maker, 'sha256': 'e' * 64, 'internet': 'Downloads' in p, 'from': 'https://voorbeeld-downloads.test' if 'Downloads' in p else ''}
    d = {'v': 1, 'host': 'TEST', 'at': '2026-12-30 12:00', 'user': 'TEST\\gebruiker', 'file': b(var['EdrPath']) if var['EdrPath'] != '-' else {'path': '', 'exists': False},
         'program': b(var['EdrProcess']) if var['EdrProcess'] not in ('-', var['EdrPath']) else None, 'running': [], 'autostart': [], 'ai': []}
    return 'EDRC|' + base64.b64encode(json.dumps(d).encode()).decode() + '\nKLAAR\n'


def zet(alerts: list) -> None:
    from . import h_omgevingen as O, h_rmm as R
    alerts.extend(m for m in MELDINGEN if m['id'] not in {x['id'] for x in alerts})
    oud = R._req

    def req(methode, pad, sl=None, **kw):
        if pad.startswith('/api/v2/account/components'):
            r = oud(methode, pad, sl, **kw) or {}
            return {**r, 'components': [*(r.get('components') or []), COMP]}
        if methode == 'PUT' and pad.endswith('/quickjob') and kw['json']['jobComponent'].get('componentUid') == COMP['uid']:
            var = {v['name']: v['value'] for v in kw['json']['jobComponent']['variables']}
            if set(var) != {'EdrPath', 'EdrProcess'} or not all(var.values()):   # zoals Datto: geen lege of onbekende variabelen
                raise ApiFout('Datto RMM 400: (testmodus) variabelen kloppen niet', 400)
            uid = f'edrc-{len(JOBS) + 1}'
            JOBS[uid] = (time.time(), var)
            return {'job': {'uid': uid}}
        if pad.startswith('/api/v2/job/edrc-'):
            t, var = JOBS[pad.split('/')[4]]
            klaar = time.time() - t > 2
            if pad.endswith('/stdout'):
                return [{'stdData': uitvoer(var)}] if klaar else []
            if pad.endswith('/stderr'):
                return []
            if '/results/' in pad:
                return {'componentResults': [{'componentStatus': 'success'}], 'jobDeploymentStatus': 'success'} if klaar else {}
            return {'job': {'uid': pad.split('/')[4], 'status': 'completed' if klaar else 'active'}}
        return oud(methode, pad, sl, **kw)
    R._req = req
    O._CACHE.pop('comp', None)
    O._CACHE.pop('edrcontrole', None)
