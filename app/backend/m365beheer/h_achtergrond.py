"""Bureaubladachtergrond die op elk scherm goed staat (v2.172, 'ach.', Microsoft 365 > Apparaten > Bureaubladachtergrond).

De gewone Intune-instelling (Personalization, DesktopImageUrl) kent geen keuze voor vullen of passend: dezelfde afbeelding valt op een laptop (16:10 of 3:2) anders
uit dan op een beeldscherm (16:9). Hier kiest de collega dat zelf, met een voorbeeld per soort scherm:
- vullen: geen randen, wel valt er iets buiten beeld;
- passend: de hele afbeelding is te zien, met een rand in een kleur die erbij past.
De afbeelding gaat in delen mee in gewone Intune-scripts (werkt met Business Premium, geen webserver nodig). Het laatste deel voegt ze samen, controleert de afdruk en
maakt een geplande taak die bij elke aanmelding de achtergrond zet, in de sessie en met de rechten van de gebruiker zelf. Windows past hem daarna per scherm aan.
Intune is de enige opslag: de keuzes staan als regel in de omschrijving van het eerste script.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re

from . import h_intune as I, h_klantstandaard as K
from .clients import ApiFout, parallel
from .context import Ctx, VERS, api

G = '#microsoft.graph.'
SCRIPTS = I.BETA + '/deviceManagement/deviceManagementScripts'
VOOR, WEG = 'Justdata - Achtergrond', 'Justdata - Achtergrond weghalen'
MERK = 'jd-achtergrond:'
UITLEG = 'Gemaakt door Justdata beheer. Bureaubladachtergrond die op elk scherm past.'
NAAM = re.compile(re.escape(VOOR) + r' \(([0-9a-f]{12}), deel (\d+) van (\d+)\)')
DEEL_MAX, BEELD_MAX = 135_000, 820_000   # bytes per script (Intune: 200 kB) en in totaal
KLAAR = 'De achtergrond staat klaar.'

# Draait bij de gebruiker zelf (geplande taak bij aanmelden). Alleen ASCII.
_ZET = r"""$pad = '{PAD}'
if (-not (Test-Path -LiteralPath $pad)) { exit 0 }
Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
public static class JdBeeld {
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern bool SystemParametersInfoW(int a, int b, string c, int d);
    [DllImport("user32.dll")] public static extern bool SetSysColors(int n, int[] i, int[] k);
}
"@
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name WallpaperStyle -Value '{STIJL}'
Set-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name TileWallpaper -Value '0'
Set-ItemProperty -Path 'HKCU:\Control Panel\Colors' -Name Background -Value '{R} {G} {B}'
[void][JdBeeld]::SetSysColors(1, [int[]]@(1), [int[]]@({BGR}))
[void][JdBeeld]::SystemParametersInfoW(20, 0, $pad, 3)
"""

_DEEL = r"""$ErrorActionPreference = 'Stop'
$map = "$env:ProgramFiles\Justdata\Achtergrond"
$af = '{AF}'
$sha = '{SHA}'
$aantal = {N}
$oud = [string](Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP' -ErrorAction SilentlyContinue).DesktopImagePath
if ($oud -like '*\Justdata\Kiosk\*') { Write-Output 'Kioskcomputer: deze houdt zijn eigen achtergrond.'; exit 0 }
New-Item -ItemType Directory -Force -Path $map | Out-Null
$doel = Join-Path $map "achtergrond-$af.jpg"
if (-not (Test-Path -LiteralPath $doel)) {
    [IO.File]::WriteAllBytes((Join-Path $map "$af.{I}.deel"), [Convert]::FromBase64String('{DATA}'))
    $delen = @(1..$aantal | ForEach-Object { Join-Path $map "$af.$_.deel" })
    if (@($delen | Where-Object { Test-Path -LiteralPath $_ }).Count -lt $aantal) { Write-Output 'Deel {I} ontvangen, de rest volgt.'; exit 0 }
    $m = New-Object IO.MemoryStream
    foreach ($d in $delen) { $b = [IO.File]::ReadAllBytes($d); $m.Write($b, 0, $b.Length) }
    $b = $m.ToArray()
    if (([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($b)) -replace '-').ToLower() -ne $sha) { $delen | ForEach-Object { Remove-Item -LiteralPath $_ -Force }; throw 'De afbeelding kwam beschadigd aan.' }
    [IO.File]::WriteAllBytes($doel, $b)
    $delen | ForEach-Object { Remove-Item -LiteralPath $_ -Force }
}
$zet = Join-Path $map 'zetten.ps1'
[IO.File]::WriteAllText($zet, [Text.Encoding]::ASCII.GetString([Convert]::FromBase64String('{ZET}')).Replace('{PAD}', $doel.Replace("'", "''")), [Text.Encoding]::ASCII)
$wat = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$zet`""
$wie = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Limited
$hoe = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances Parallel -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName '{TAAK}' -Action $wat -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Principal $wie -Settings $hoe -Force | Out-Null
try { Start-ScheduledTask -TaskName '{TAAK}' } catch { }   # wie nu is aangemeld, ziet hem meteen
Get-ChildItem -LiteralPath $map -File | Where-Object { $_.Name -notlike "*$af*" -and $_.Name -ne 'zetten.ps1' } | Remove-Item -Force -ErrorAction SilentlyContinue
Write-Output ('{KLAAR}' + $(if ($oud) { ' JD-OUD' }))
exit 0
"""

_WEG = r"""$ErrorActionPreference = 'Stop'
Unregister-ScheduledTask -TaskName '{TAAK}' -Confirm:$false -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "$env:ProgramFiles\Justdata\Achtergrond\zetten.ps1" -Force -ErrorAction SilentlyContinue
Write-Output 'Weggehaald.'
exit 0
""".replace('{TAAK}', VOOR)


def _stijl(b: dict) -> tuple[str, str]:
    kleur = str(b.get('color') or '#000000').lower()
    if b.get('style') not in ('vul', 'pas') or not re.fullmatch(r'#[0-9a-f]{6}', kleur):
        raise ApiFout('Kies hoe de afbeelding op het scherm komt.')
    return b['style'], kleur


def scripts(jpg: bytes, stijl: str, kleur: str) -> tuple[str, list[str]]:
    """(afdruk, scripts) voor een JPEG-afbeelding."""
    if not (jpg[:3] == b'\xff\xd8\xff' and jpg[-2:] == b'\xff\xd9'):
        raise ApiFout('Deze afbeelding is niet te gebruiken. Kies een JPG- of PNG-bestand.')
    if len(jpg) > BEELD_MAX:
        raise ApiFout('Deze afbeelding is te groot. Kies een kleinere.')
    r, g, bl = (int(kleur[i:i + 2], 16) for i in (1, 3, 5))
    zet = _ZET
    for k, v in {'STIJL': '10' if stijl == 'vul' else '6', 'R': r, 'G': g, 'B': bl, 'BGR': r | g << 8 | bl << 16}.items():
        zet = zet.replace('{' + k + '}', str(v))
    sha = hashlib.sha256(jpg).hexdigest()
    af = hashlib.sha256(f'{sha}{stijl}{kleur}'.encode()).hexdigest()[:12]   # andere keuze = nieuwe scripts: Intune draait een script maar een keer
    stuk = [jpg[i:i + DEEL_MAX] for i in range(0, len(jpg), DEEL_MAX)]
    uit = []
    for i, s in enumerate(stuk, 1):
        t = _DEEL
        for k, v in {'AF': af, 'SHA': sha, 'N': len(stuk), 'I': i, 'TAAK': VOOR, 'KLAAR': KLAAR, 'ZET': base64.b64encode(zet.encode('ascii')).decode(), 'DATA': base64.b64encode(s).decode()}.items():
            t = t.replace('{' + k + '}', str(v))
        uit.append(t.replace('\r\n', '\n'))
    return af, uit


def _lijst(c: Ctx) -> tuple[list, list]:
    """(delen van de achtergrond, weghaalscripts)"""
    l = c.g.all(SCRIPTS + '?$expand=assignments')
    return sorted((s for s in l if NAAM.fullmatch(str(s.get('displayName') or ''))), key=lambda s: int(NAAM.fullmatch(s['displayName'])[2])), [s for s in l if s.get('displayName') == WEG]


def _nu(delen: list) -> dict | None:
    """De achtergrond die compleet in Intune staat."""
    per: dict = {}
    for s in delen:
        per.setdefault(NAAM.fullmatch(s['displayName'])[1], []).append(s)
    for af, l in per.items():
        if len(l) == int(NAAM.fullmatch(l[0]['displayName'])[3]):
            m = re.search(re.escape(MERK) + r'(\{.*\})', str(l[0].get('description') or ''))
            try:
                x = json.loads(m[1]) if m else {}
            except ValueError:
                x = {}
            doel = [a.get('target') or {} for a in l[0].get('assignments') or []]
            return {'af': af, 'scripts': l, 'name': str(x.get('n') or ''), 'style': 'pas' if x.get('s') == 'pas' else 'vul', 'color': str(x.get('k') or '#000000'),
                    'all': any(str(d.get('@odata.type') or '').endswith('allDevicesAssignmentTarget') for d in doel), 'groups': [d['groupId'] for d in doel if d.get('groupId') and 'exclusion' not in str(d.get('@odata.type')).lower()]}
    return None


# ---------------------------------------------------------------- een andere achtergrond die al via Intune komt
_BEELD_ID = re.compile(r'personalization_desktopimage|desktop_wallpaper', re.I)
_EIGEN_ID = re.compile(r'personalization_(desktop|lockscreen)image|desktop_wallpaper', re.I)


def _ids(x) -> list[str]:
    """Alle settingDefinitionId's, ook van onderliggende instellingen."""
    if isinstance(x, dict):
        return ([x['settingDefinitionId']] if isinstance(x.get('settingDefinitionId'), str) else []) + [i for v in x.values() for i in _ids(v)]
    return [i for v in x for i in _ids(v)] if isinstance(x, list) else []


def _andere(c: Ctx) -> list[dict]:
    dc, sc, gp = (x if isinstance(x, list) else [] for x in parallel({
        'dc': lambda: c.g.all(I.BETA + '/deviceManagement/deviceConfigurations?$expand=assignments'),
        'sc': lambda: c.g.all(I.BETA + '/deviceManagement/configurationPolicies?$expand=assignments'),
        'gp': lambda: c.g.all(I.BETA + '/deviceManagement/groupPolicyConfigurations?$expand=assignments')}).values())
    uit = []
    for x in dc:
        oma = [str(o.get('omaUri') or '').lower() for o in x.get('omaSettings') or []]
        if any('personalization/desktopimageurl' in o for o in oma):
            uit.append((x, 'dc', all('/personalization/' in o for o in oma)))
        elif x.get('personalizationDesktopImageUrl') or x.get('desktopImageUrl'):
            uit.append((x, 'dc', False))
    sc = [x for x in sc if x.get('assignments') and 'windows' in str(x.get('platforms') or 'windows').lower() and str((x.get('templateReference') or {}).get('templateFamily') or 'none') == 'none']
    gp = [x for x in gp if x.get('assignments')]
    r = parallel({('sc', x['id']): (lambda x=x: c.g.all(I.BETA + f"/deviceManagement/configurationPolicies/{x['id']}/settings")) for x in sc}
                 | {('gp', x['id']): (lambda x=x: c.g.all(I.BETA + f"/deviceManagement/groupPolicyConfigurations/{x['id']}/definitionValues?$expand=definition")) for x in gp}) if sc or gp else {}
    for x in sc:
        s = r[('sc', x['id'])]
        ids = [_ids(y) for y in s] if isinstance(s, list) else []
        if any(_BEELD_ID.search(i) for l in ids for i in l):
            uit.append((x, 'sc', all(_EIGEN_ID.search(l[0]) for l in ids if l)))
    for x in gp:
        s = r[('gp', x['id'])]
        namen = [str((y.get('definition') or {}).get('displayName') or '') for y in s] if isinstance(s, list) else []
        if 'Desktop Wallpaper' in namen:
            uit.append((x, 'gp', set(namen) <= {'Desktop Wallpaper'}))
    return [{'id': x['id'], 'kind': k, 'name': x.get('displayName') or x.get('name') or 'Profiel zonder naam', 'only': bool(a)} for x, k, a in uit if x.get('assignments')]


def _stand(c: Ctx) -> dict:
    f = parallel({'s': lambda: _lijst(c), 'oud': lambda: _andere(c), 'dev': lambda: c.g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,userDisplayName,lastSyncDateTime"),
                  'grp': lambda: c.g.all('/groups?$select=id,displayName&$top=999')})
    for x in (f['s'], f['dev']):
        if isinstance(x, Exception):
            raise x
    nu, weg = _nu(f['s'][0]), f['s'][1]
    groepen = {} if isinstance(f['grp'], Exception) else {g['id']: g.get('displayName') or '' for g in f['grp']}
    uit = {'now': None, 'other': [] if isinstance(f['oud'], Exception) else f['oud'], 'devices': [], 'count': len(f['dev']), 'removing': bool(weg) and not nu,
           'groups': sorted(({'id': i, 'name': n} for i, n in groepen.items()), key=lambda g: g['name'].lower())}
    if not nu:
        return uit
    uit['now'] = {k: nu[k] for k in ('af', 'name', 'style', 'color', 'all', 'groups')} | {'groupNames': [groepen.get(g, 'verwijderde groep') for g in nu['groups']]}
    r = parallel({s['id']: (lambda s=s: c.g.all(f"{SCRIPTS}/{s['id']}/deviceRunStates?$expand=managedDevice($select=id,deviceName)")) for s in nu['scripts']})
    per, totaal = {}, len(nu['scripts'])
    for l in r.values():
        for x in l if isinstance(l, list) else []:
            d = x.get('managedDevice') or {}
            if d.get('id'):
                per.setdefault(d['id'], {'name': d.get('deviceName') or '', 'l': []})['l'].append(x)
    bekend = {d['id']: d for d in f['dev']}
    for i, p in per.items():
        tekst = [str(x.get('resultMessage') or '') for x in p['l']]
        mis = [x for x in p['l'] if str(x.get('runState') or '').lower() in ('fail', 'scripterror')]
        goed = sum(str(x.get('runState') or '').lower() == 'success' for x in p['l'])
        d = bekend.get(i) or {}
        y = {'id': i, 'name': d.get('deviceName') or p['name'], 'user': d.get('userDisplayName') or '', 'seen': d.get('lastSyncDateTime') or ''}
        if any('Kioskcomputer' in t for t in tekst):
            y.update(state='nvt', text='Kioskcomputer: houdt zijn eigen achtergrond')
        elif any(KLAAR in t for t in tekst):
            y.update(state='ok', text='Ingesteld' + ('. Er stond toen nog een andere achtergrond via Intune op; na het weghalen daarvan opnieuw opstarten' if any('JD-OUD' in t for t in tekst) else ''))
        elif mis:
            y.update(state='fout', text='Niet gelukt: ' + (re.sub(r'\s+', ' ', str(mis[0].get('resultMessage') or mis[0].get('errorDescription') or 'Intune geeft geen reden'))[:160]))
        else:
            y.update(state='wacht', text=f'{goed} van {totaal} delen ontvangen')
        uit['devices'].append(y)
    if nu['all']:   # wie nog niets heeft gemeld
        uit['devices'] += [{'id': d['id'], 'name': d.get('deviceName') or '', 'user': d.get('userDisplayName') or '', 'seen': d.get('lastSyncDateTime') or '', 'state': 'wacht', 'text': 'Nog niet opgehaald'} for d in f['dev'] if d['id'] not in per]
    uit['devices'].sort(key=lambda d: ({'fout': 0, 'wacht': 1, 'ok': 2, 'nvt': 3}[d['state']], d['name'].lower()))
    return uit


@api('ach.stand')
def ach_stand(c: Ctx, b: dict) -> dict:
    return I._probeer(c, lambda: c.t.cache('ach.stand', lambda: _stand(c), VERS, bool(b.get('fresh'))))


@api('ach.beeld')
def ach_beeld(c: Ctx, b: dict) -> dict:
    """De afbeelding die nu in Intune staat, teruggelezen uit de scripts."""
    nu = I._probeer(c, lambda: _nu(_lijst(c)[0]))
    if not nu:
        raise ApiFout('Er staat geen achtergrond van deze app in Intune.')
    r = parallel({s['id']: (lambda s=s: c.g.get(f"{SCRIPTS}/{s['id']}")) for s in nu['scripts']})
    uit = b''
    for s in nu['scripts']:
        if isinstance(r[s['id']], Exception):
            raise r[s['id']]
        m = re.search(r"FromBase64String\('([A-Za-z0-9+/=]+)'\)\)\n    \$delen", base64.b64decode(r[s['id']].get('scriptContent') or '').decode('ascii', 'replace'))
        if not m:
            raise ApiFout('De huidige afbeelding is niet terug te lezen. Kies het bestand opnieuw.')
        uit += base64.b64decode(m[1])
    return {'image': 'data:image/jpeg;base64,' + base64.b64encode(uit).decode()}


def _doelen(b: dict) -> list[dict]:
    if b.get('all'):
        return [{'target': {'@odata.type': G + 'allDevicesAssignmentTarget'}}]
    gr = [str(x) for x in b.get('groups') or []]
    if not gr:
        raise ApiFout('Kies voor welke computers de achtergrond is.')
    return [{'target': {'@odata.type': G + 'groupAssignmentTarget', 'groupId': g}} for g in gr]


def _maak(c: Ctx, naam: str, uitleg: str, bestand: str, tekst: str, doelen: list, gemaakt: list) -> None:
    x = I._probeer(c, lambda: c.g.post(SCRIPTS, {'@odata.type': G + 'deviceManagementScript', 'displayName': naam, 'description': uitleg, 'runAsAccount': 'system', 'enforceSignatureCheck': False, 'runAs32Bit': False,
                                                 'fileName': bestand, 'roleScopeTagIds': ['0'], 'scriptContent': base64.b64encode(tekst.encode('ascii')).decode('ascii')}))
    gemaakt.append(x['id'])
    I._probeer(c, lambda: K._nog_eens(lambda: c.g.post(f"{SCRIPTS}/{x['id']}/assign", {'deviceManagementScriptAssignments': doelen})))


def _zet(c: Ctx, maken) -> None:
    """maken(gemaakt): nieuwe scripts neerzetten; daarna pas de oude weg. Mislukt er iets, dan blijft er niets half achter."""
    oud = [s['id'] for l in I._probeer(c, lambda: _lijst(c)) for s in l]
    gemaakt: list = []
    try:
        maken(gemaakt)
    except Exception:
        for i in gemaakt:
            try:
                c.g.delete(f'{SCRIPTS}/{i}')
            except ApiFout:
                pass
        raise
    for i in oud:
        I._probeer(c, lambda i=i: c.g.delete(f'{SCRIPTS}/{i}'))
    c.t.weg('ach.stand')


@api('ach.zet')
def ach_zet(c: Ctx, b: dict) -> dict:
    """{image: 'data:image/jpeg;base64,...', name, style: vul|pas, color, all | groups: [id]}"""
    stijl, kleur = _stijl(b)
    m = re.match(r'^data:image/jpeg;base64,([A-Za-z0-9+/=]+)$', str(b.get('image') or ''))
    if not m:
        raise ApiFout('Kies een afbeelding.')
    doelen = _doelen(b)
    naam = re.sub(r'[^\w .()-]', '', str(b.get('name') or ''))[:60]
    af, l = scripts(base64.b64decode(m[1]), stijl, kleur)
    nu = I._probeer(c, lambda: _nu(_lijst(c)[0]))
    wie = 'alle Windows-computers' if b.get('all') else f"{len(doelen)} {'groep' if len(doelen) == 1 else 'groepen'}"
    if nu and nu['af'] == af:   # zelfde afbeelding en keuze: alleen voor wie
        r = parallel({s['id']: (lambda s=s: c.g.post(f"{SCRIPTS}/{s['id']}/assign", {'deviceManagementScriptAssignments': doelen})) for s in nu['scripts']})
        for x in r.values():
            if isinstance(x, Exception):
                raise x
        c.t.weg('ach.stand')
        c.L(f'Bureaubladachtergrond: nu voor {wie}.')
        return {'parts': 0}
    merk = MERK + json.dumps({'n': naam, 's': stijl, 'k': kleur}, separators=(',', ':'))

    def maken(gemaakt: list) -> None:
        for i, t in enumerate(l, 1):
            _maak(c, f'{VOOR} ({af}, deel {i} van {len(l)})', f'{UITLEG} {merk}', f'justdata-achtergrond-{i}.ps1', t, doelen, gemaakt)
    _zet(c, maken)
    c.L(f"Bureaubladachtergrond '{naam or 'afbeelding'}' klaargezet voor {wie} ({'vult het scherm' if stijl == 'vul' else 'hele afbeelding zichtbaar'}).")
    return {'parts': len(l)}


@api('ach.weg')
def ach_weg(c: Ctx, b: dict) -> dict:
    """De achtergrond niet meer zetten. Wat er nu staat, blijft staan tot iemand zelf iets anders kiest."""
    nu = I._probeer(c, lambda: _nu(_lijst(c)[0]))
    if not nu:
        raise ApiFout('Er staat geen achtergrond van deze app in Intune.')
    _zet(c, lambda gemaakt: _maak(c, WEG, UITLEG, 'justdata-achtergrond-weg.ps1', _WEG, _doelen(nu), gemaakt))
    c.L('Bureaubladachtergrond weggehaald uit Intune.')
    return {}


@api('ach.sync')
def ach_sync(c: Ctx, b: dict) -> dict:
    """Alle computers vragen nu bij Intune te kijken."""
    ids = [str(x) for x in b.get('devices') or []][:500]
    r = parallel({i: (lambda i=i: c.g.post(f'/deviceManagement/managedDevices/{i}/syncDevice')) for i in ids}) if ids else {}
    n = sum(not isinstance(x, Exception) for x in r.values())
    if ids and not n:
        raise next(iter(r.values()))
    c.L(f"Synchroniseren gevraagd voor {n} {'computer' if n == 1 else 'computers'}.")
    return {'n': n}


@api('ach.oud.uit')
def ach_oud_uit(c: Ctx, b: dict) -> dict:
    """{id}: de toewijzing weghalen van een profiel waar alleen een achtergrond in staat. Het profiel zelf blijft staan."""
    x = next((x for x in I._probeer(c, lambda: _andere(c)) if x['id'] == b.get('id')), None)
    if not x:
        raise ApiFout('Dit profiel is al niet meer toegewezen.')
    if not x['only']:
        raise ApiFout('In dit profiel staan ook andere instellingen. Haal de achtergrond er zelf uit in het Intune-beheercentrum.')
    I.in_profile_assign(c, {'kind': x['kind'], 'id': x['id'], 'name': x['name'], 'assignments': []})
    c.t.weg('ach.stand')
    return {'name': x['name']}
