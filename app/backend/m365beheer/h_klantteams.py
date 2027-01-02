"""Standaardinrichting: mappen van Teams vanzelf in Verkenner, via OneDrive en Intune (v2.137.1, 'std.teams.').

- Per team kies je bibliotheken. Die komen in EEN Intune-profiel ('Justdata - Teams-mappen', OneDrive-instelling AutoMountTeamSites, voor gebruikers). Bewust een
  profiel en niet een per team: wie in twee teams zit zou twee profielen met dezelfde instelling krijgen, en dat geeft bij Intune een conflict.
- Het profiel gaat rechtstreeks naar de groepen van de gekozen teams. De groep van een team krijgt daarvoor 'securityEnabled': dan is het ook een beveiligingsgroep,
  met altijd exact dezelfde leden. Er hoeft dus niets te worden gelijkgehouden: een tweede groep zou altijd achterlopen, en groepen die een andere groep volgen
  vragen een extra licentie. OneDrive koppelt alleen bibliotheken waar de medewerker zelf bij mag.
- OneDrive doet er zelf tot 8 uur over. Het script (bekend van call4cloud: 'Timerautomount') laat OneDrive meteen kijken. Het draait als de medewerker, omdat het
  om zijn eigen OneDrive gaat. Mislukt het script, dan blijft de gewone weg van Microsoft over.
- De nummers van site en bibliotheek staan alleen in SharePoint zelf. Een GDAP-account mag daar niet in: dan dezelfde toegang als bij Mapmachtigingen (h_spmappen).
"""
from __future__ import annotations

import base64
import logging
import re
from urllib.parse import quote, unquote

from . import klussen
from .clients import ApiFout, parallel
from .context import Ctx, api

log = logging.getLogger('m365beheer')
NAAM = 'Justdata - Teams-mappen'
SCRIPT_NAAM = 'Justdata - Teams-mappen sneller'
_A = 'user_vendor_msft_policy_config_onedrivengscv2~policy~onedrivengsc_automountteamsites'
STAART = 'onedrivengsc_automountteamsites'
_LIJST = _A + '_automountteamsiteslistbox'
VEEL = 5000   # advies van Microsoft: niet vanzelf koppelen boven dit aantal bestanden en mappen
MAX = 60
_GUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', re.I)
_NIET = ('Form Templates', 'Formuliersjablonen', 'Site Assets', 'Siteactiva', 'Style Library', 'Stijlbibliotheek', 'Teams Wiki Data')


# ---------------------------------------------------------------- bibliotheek-ID van OneDrive
def _streng(t: str) -> str:
    """Zoals OneDrive het zelf schrijft: ook streepjes en punten als %2D en %2E."""
    return quote(t, safe='').replace('-', '%2D').replace('.', '%2E').replace('_', '%5F')


def lib_id(tenant: str, site: str, web: str, lijst: str, url: str) -> str:
    for g in (tenant, site, web, lijst):
        if not _GUID.fullmatch(g or ''):
            raise ApiFout('SharePoint gaf geen geldig nummer voor deze bibliotheek. Probeer het opnieuw.')
    return (f"tenantId={_streng(tenant)}&siteId={_streng('{' + site + '}')}&webId={_streng('{' + web + '}')}&listId={_streng(lijst)}&webUrl={_streng(url)}&version=1")


def lees_id(v: str) -> dict:
    d = dict(x.partition('=')[::2] for x in str(v or '').split('&'))
    d = {k.lower(): unquote(w) for k, w in d.items()}
    return {'listId': d.get('listid', '').strip('{}').lower(), 'siteId': d.get('siteid', '').strip('{}').lower(), 'url': d.get('weburl', '')}


def _regels(inst: dict) -> list[dict]:
    """[{name, listId, siteId, url}] uit een instelling van de catalogus (gebruiker of computer)."""
    uit = []
    for k in (inst.get('choiceSettingValue') or {}).get('children') or []:
        for g in k.get('groupSettingCollectionValue') or []:
            w = {str(x.get('settingDefinitionId') or '').rsplit('_', 1)[-1]: (x.get('simpleSettingValue') or {}).get('value') or '' for x in g.get('children') or []}
            uit.append({'name': w.get('key', ''), **lees_id(w.get('value', ''))})
    return uit


def _body(tenant: str, libs: list[dict]) -> dict:
    from .h_klantstandaard import G, UITLEG, _keuze, _tekst
    inst = _keuze(_A, '_1', [{'@odata.type': G + 'deviceManagementConfigurationGroupSettingCollectionInstance', 'settingDefinitionId': _LIJST, 'groupSettingCollectionValue': [
        {'@odata.type': G + 'deviceManagementConfigurationGroupSettingValue',
         'children': [_tekst(_LIJST + '_key', x['name']), _tekst(_LIJST + '_value', lib_id(tenant, x['siteId'], x['webId'], x['listId'], x['url']))]} for x in libs]}])
    return {'name': NAAM, 'description': UITLEG, 'platforms': 'windows10', 'technologies': 'mdm', 'roleScopeTagIds': ['0'],
            'settings': [{'@odata.type': G + 'deviceManagementConfigurationSetting', 'settingInstance': inst}]}


# ---------------------------------------------------------------- het script
def script(urls: list[str]) -> str:
    """urls = adres van elke bibliotheek; als %-code, want Intune-scripts horen alleen gewone tekens te hebben."""
    return SCRIPT.replace('{LIBS}', ',\n    '.join("'" + quote(unquote(u).rstrip('/'), safe=':/').replace("'", '%27') + "'" for u in urls))


SCRIPT = r"""# Gemaakt door Justdata beheer (Standaardinrichting). Niet handmatig aanpassen.
# Laat OneDrive de Teams-mappen meteen koppelen in plaats van binnen 8 uur. Draait als de medewerker zelf.
$ErrorActionPreference = 'Stop'
$libs = @(
    {LIBS}
)
$basis   = 'HKCU:\Software'
$account = "$basis\Microsoft\OneDrive\Accounts\Business1"
$beleid  = "$basis\Policies\Microsoft\OneDrive\TenantAutoMount"
$einde   = (Get-Date).AddMinutes(24)
$sessie  = (Get-Process -Id $PID).SessionId

function Get-Waarde($pad, $naam) { if (Test-Path $pad) { (Get-Item $pad).GetValue($naam) } }
function Get-Open {
    # bibliotheken die nog niet in Verkenner staan
    $er = @(Get-ChildItem "$basis\SyncEngines\Providers\OneDrive" -ErrorAction SilentlyContinue |
        ForEach-Object { [uri]::UnescapeDataString([string]$_.GetValue('UrlNamespace')).TrimEnd('/') } | Where-Object { $_ })
    $libs | Where-Object { $er -notcontains [uri]::UnescapeDataString($_) }
}
function Get-OneDrive { Get-Process OneDrive -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq $sessie } }
function Get-Programma {
    @((Get-Waarde "$basis\Microsoft\OneDrive" 'OneDriveTrigger'), "$env:ProgramFiles\Microsoft OneDrive\OneDrive.exe", "$env:LOCALAPPDATA\Microsoft\OneDrive\OneDrive.exe") |
        Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
function Restart-OneDrive($exe) {
    Start-Process -FilePath $exe -ArgumentList '/shutdown'
    for ($i = 0; $i -lt 30 -and @(Get-OneDrive).Count; $i++) { Start-Sleep -Seconds 1 }
    Start-Process -FilePath $exe -ArgumentList '/background'
}

try {
    if (-not @(Get-Open).Count) { Write-Output 'Alle Teams-mappen staan er al.'; exit 0 }
    while (-not ((Get-Waarde $account 'UserEmail') -and (Test-Path $beleid) -and (Get-Item $beleid).ValueCount -and @(Get-OneDrive).Count)) {
        if ((Get-Date) -gt $einde.AddMinutes(-4)) { Write-Output 'OneDrive is nog niet aangemeld of het beleid is nog niet binnen. Volgende keer opnieuw.'; exit 1 }
        Start-Sleep -Seconds 20
    }
    $exe = Get-Programma
    if (-not $exe) { throw 'OneDrive is niet gevonden' }
    $stil = 0
    while (@(Get-Open).Count -and $stil -lt 2 -and (Get-Date) -lt $einde.AddMinutes(-3)) {
        $voor = @(Get-Open).Count
        New-ItemProperty -Path $account -Name 'Timerautomount' -PropertyType QWord -Value 1 -Force | Out-Null
        Restart-OneDrive $exe
        for ($i = 0; $i -lt 12 -and @(Get-Open).Count -eq $voor; $i++) { Start-Sleep -Seconds 10 }
        if (@(Get-Open).Count -lt $voor) { $stil = 0; Start-Sleep -Seconds 15 } else { $stil++ }
    }
    $over = @(Get-Open).Count
    Write-Output "$($libs.Count - $over) van $($libs.Count) Teams-mappen staan in Verkenner."
    # wat overblijft is een map waar deze medewerker niet bij mag, of OneDrive doet het zelf binnen 8 uur
    if ($over -eq $libs.Count) { exit 1 } else { exit 0 }
} catch {
    Write-Output "FOUT: $($_.Exception.Message)"
    exit 1
}
"""


# ---------------------------------------------------------------- wat staat er
def _teams(c: Ctx) -> list[dict]:
    return c.t.cache('std.teams', lambda: c.g.all(
        "/groups?$filter=resourceProvisioningOptions/Any(x:x eq 'Team')&$select=id,displayName,visibility,securityEnabled&$top=999"), 120)


def _beleid(c: Ctx) -> tuple[dict | None, list[dict], list[str]]:
    """(ons profiel met regels en groepen, andere profielen die dit ook regelen, wat niet te lezen was)."""
    from .h_klantstandaard import CAT, PAD, staart
    r = parallel({'sc': lambda: c.g.all(CAT + '?$expand=assignments&$top=100'), 'gp': lambda: c.g.all(PAD['gp'] + '?$expand=assignments')})
    if isinstance(r['sc'], Exception):
        raise r['sc']
    sc = [p for p in r['sc'] if 'windows' in str(p.get('platforms') or '').lower()]
    gp = r['gp'] if isinstance(r['gp'], list) else []
    inh = parallel({**{('sc', p['id']): (lambda i=p['id']: c.g.all(f"{CAT}('{i}')/settings?$top=1000")) for p in sc},
                    **{('gp', p['id']): (lambda i=p['id']: c.g.all(f"{PAD['gp']}/{i}/definitionValues?$expand=definition($select=id,displayName)")) for p in gp}}) if sc or gp else {}
    ons, anders, mis = None, [], []
    for soort, lijst in (('sc', sc), ('gp', gp)):
        for p in lijst:
            x, naam = inh.get((soort, p['id'])), p.get('name') or p.get('displayName') or ''
            if not isinstance(x, list):
                mis.append(naam)
                continue
            if soort == 'gp':
                raak = [s for s in x if str((s.get('definition') or {}).get('displayName') or '').lower().startswith('configure team site libraries')]
                libs = []
            else:
                raak = [s for s in x if staart((s.get('settingInstance') or {}).get('settingDefinitionId')) == STAART]
                libs = [y for s in raak for y in _regels(s['settingInstance'])]
            if not raak:
                continue
            if naam == NAAM:
                ons = {'id': p['id'], 'libs': libs, 'groups': [(a.get('target') or {}).get('groupId') for a in p.get('assignments') or [] if (a.get('target') or {}).get('groupId')]}
            else:
                anders.append({'id': f"{soort}:{p['id']}", 'name': naam, 'libs': libs, 'used': bool(p.get('assignments')), 'action': 'weg' if len(raak) == len(x) else 'eruit', 'rest': len(x) - len(raak)})
    return ons, anders, mis


def _sites(c: Ctx) -> dict:
    """{groepId: adres van de site}; lukt de beheer-API niet, dan volgt het adres pas bij het kiezen."""
    from .h_sharepoint import sp_sites
    try:
        return {str(s.get('groupId') or '').lower(): s['url'] for s in sp_sites(c, {})['sites'] if s.get('groupId')}
    except ApiFout as e:
        log.info('Teams-mappen: sites via de beheer-API niet gelukt: %s', str(e)[:160])
        return {}


@api('std.teams.stand')
def std_teams_stand(c: Ctx, b: dict) -> dict:
    from .h_klantstandaard import _probeer
    r = parallel({'teams': lambda: _teams(c), 'beleid': lambda: _probeer(c, lambda: _beleid(c)), 'sites': lambda: _sites(c),
                  'scr': lambda: c.g.all(_scripts() + '?$expand=assignments')})
    for k in ('teams', 'beleid'):
        if isinstance(r[k], Exception):
            raise r[k]
    ons, anders, mis = r['beleid']
    sites = r['sites'] if isinstance(r['sites'], dict) else {}
    teams = sorted([{'id': t['id'], 'name': t.get('displayName') or '', 'public': str(t.get('visibility') or '').lower() == 'public', 'site': sites.get(t['id'].lower(), '')} for t in r['teams']],
                   key=lambda t: t['name'].lower())
    if ons:   # site van een ingesteld team niet gevonden via de beheer-API: rechtstreeks opvragen, anders lijkt het team weg
        los = [t for t in teams if t['id'] in ons['groups'] and not t['site']]
        extra = parallel({t['id']: (lambda i=t['id']: c.g.get(f'/groups/{i}/sites/root?$select=webUrl')) for t in los}) if los else {}
        for t in los:
            t['site'] = (extra[t['id']].get('webUrl') or '') if isinstance(extra[t['id']], dict) else ''
    bij = {t['site'].rstrip('/').lower(): t['id'] for t in teams if t['site']}
    gekozen = [{**x, 'teamId': bij.get(x['url'].rstrip('/').lower(), '')} for x in (ons or {}).get('libs') or []]
    snel = next((s for s in r['scr'] if s.get('displayName') == SCRIPT_NAAM), None) if isinstance(r['scr'], list) else None
    return {'teams': teams, 'chosen': gekozen, 'groups': (ons or {}).get('groups') or [], 'active': bool(ons), 'fast': bool(snel and snel.get('assignments')),
            'fastPossible': isinstance(r['scr'], list), 'others': anders, 'unread': mis, 'many': VEEL}


def _bibliotheken(c: Ctx, groep: str) -> dict:
    """Site en bibliotheken van een team, met de nummers die OneDrive nodig heeft."""
    url = _sites(c).get(groep.lower()) or str(c.g.get(f'/groups/{groep}/sites/root?$select=webUrl').get('webUrl') or '')
    if not url:
        raise ApiFout('Dit team heeft nog geen SharePoint-site. Open in Teams een keer het tabblad Bestanden en probeer het daarna opnieuw.')
    return bibliotheken_van(c, url)


def bibliotheken_van(c: Ctx, url: str) -> dict:
    """Hetzelfde voor elke SharePoint-site, ook zonder team."""
    from .h_spmappen import _req
    web = _req(c, url, 'GET', '/_api/web', params={'$select': 'Id,Title,Url'})
    site = _req(c, url, 'GET', '/_api/site', params={'$select': 'Id,Url'})
    j = _req(c, url, 'GET', '/_api/web/lists', params={'$filter': 'BaseTemplate eq 101 and Hidden eq false', '$select': 'Id,Title,ItemCount,RootFolder/ServerRelativeUrl', '$expand': 'RootFolder'})
    host = '/'.join(url.split('/')[:3])
    adres = str(web.get('Url') or url).rstrip('/')
    libs = [{'listId': str(x['Id']).strip('{}').lower(), 'title': x.get('Title') or '', 'count': x.get('ItemCount') or 0, 'folder': host + str((x.get('RootFolder') or {}).get('ServerRelativeUrl') or ''),
             'name': f"{web.get('Title') or ''} - {x.get('Title') or ''}"[:200]} for x in j.get('value') or [] if x.get('Title') not in _NIET]
    libs.sort(key=lambda x: (x['title'].lower() not in ('documenten', 'documents'), x['title'].lower()))
    return {'url': adres, 'siteId': str(site.get('Id') or '').strip('{}').lower(), 'webId': str(web.get('Id') or '').strip('{}').lower(), 'title': web.get('Title') or '', 'libs': libs}


@api('std.teams.libs')
def std_teams_libs(c: Ctx, b: dict) -> dict:
    groep = str(b.get('groupId') or '')
    if not any(t['id'] == groep for t in _teams(c)):
        raise ApiFout('Dit team is niet gevonden bij deze klant.')
    j = _bibliotheken(c, groep)
    try:
        n = len(c.g.all(f'/groups/{groep}/members?$select=id&$top=999'))
    except ApiFout:
        n = None
    return {'url': j['url'], 'libs': [{k: x[k] for k in ('listId', 'title', 'count', 'name')} for x in j['libs']], 'members': n}


# ---------------------------------------------------------------- inrichten
def _scripts() -> str:
    from .h_klantdatto import SCRIPTS
    return SCRIPTS


def _namen(libs: list[dict]) -> None:
    """De naam is de sleutel in het beleid en moet dus uniek zijn."""
    gezien: dict = {}
    for x in libs:
        n = gezien[x['name'].lower()] = gezien.get(x['name'].lower(), 0) + 1
        if n > 1:
            x['name'] += f' ({n})'


def _script_zet(c: Ctx, urls: list[str], doelen: list[dict]) -> str:
    """'' = goed, anders waarom niet: het versnellen is extra, de mappen komen ook zonder."""
    from .h_klantstandaard import UITLEG, _nog_eens
    S = _scripts()
    try:
        oud = next((s for s in c.g.all(S) if s.get('displayName') == SCRIPT_NAAM), None)
        if not urls:
            if oud:
                c.g.delete(f"{S}/{oud['id']}")
            return ''
        body = {'@odata.type': '#microsoft.graph.deviceManagementScript', 'displayName': SCRIPT_NAAM, 'description': UITLEG, 'runAsAccount': 'user', 'enforceSignatureCheck': False, 'runAs32Bit': False,
                'fileName': 'Justdata-Teams-mappen.ps1', 'roleScopeTagIds': ['0'], 'scriptContent': base64.b64encode(script(urls).encode('ascii')).decode('ascii')}
        if oud:
            c.g.patch(f"{S}/{oud['id']}", body)
        sid = oud['id'] if oud else c.g.post(S, body)['id']
        _nog_eens(lambda: c.g.post(f'{S}/{sid}/assign', {'deviceManagementScriptAssignments': [{'@odata.type': '#microsoft.graph.deviceManagementScriptAssignment', 'target': t} for t in doelen]}))
        return ''
    except ApiFout as e:
        log.warning('Teams-mappen: versnellen niet gelukt: %s', e)
        return str(e)[:160]


def _uitvoeren(c: Ctx, keus: dict) -> dict:
    from . import h_klantvervang as V
    from .h_klantstandaard import CAT, _doel, _nog_eens, _probeer
    stap = lambda t, d=None: klussen.stap(c, t, d)   # noqa: E731
    teams = {t['id']: t for t in _teams(c)}
    stap('Bibliotheken opzoeken in SharePoint', 0.05)
    libs: list[dict] = []
    for i, (gid, lijsten) in enumerate(keus['teams'].items()):
        j = _bibliotheken(c, gid)
        er = {x['listId']: x for x in j['libs']}
        for l in lijsten:
            if l not in er:
                raise ApiFout(f"Een gekozen bibliotheek van '{teams[gid]['displayName']}' bestaat niet meer. Open het scherm opnieuw.")
            libs.append({**er[l], 'siteId': j['siteId'], 'webId': j['webId'], 'url': j['url']})
        stap(f"Bibliotheken opzoeken: {i + 1} van {len(keus['teams'])} teams", 0.05 + 0.25 * (i + 1) / len(keus['teams']))
    _namen(libs)
    ons, anders, _ = _probeer(c, lambda: _beleid(c))
    if not libs:
        if ons:
            c.g.delete(f"{CAT}/{ons['id']}")
            c.L(f"Intune-profiel '{NAAM}' weggehaald.")
        _script_zet(c, [], [])
        return {'tekst': 'Er worden geen Teams-mappen meer gekoppeld. Mappen die al in Verkenner staan, blijven daar tot de medewerker ze zelf loskoppelt.'}
    for i, gid in enumerate(keus['teams']):
        if not teams[gid].get('securityEnabled'):
            stap(f"Leden van '{teams[gid]['displayName']}' bruikbaar maken voor Intune", 0.3 + 0.2 * i / len(keus['teams']))
            c.g.patch(f'/groups/{gid}', {'securityEnabled': True})
            teams[gid]['securityEnabled'] = True
            c.L(f"Team '{teams[gid]['displayName']}' is nu ook een beveiligingsgroep.")
    stap('Intune-profiel klaarzetten', 0.5)
    body, doelen = _body(c.t.id, libs), [_doel({'kind': 'group', 'groupId': g}) for g in keus['teams']]
    if ons:
        c.g.req('PUT', f"{CAT}/{ons['id']}", body)
    pid = ons['id'] if ons else c.g.post(CAT, body)['id']
    try:
        _nog_eens(lambda: c.g.post(f'{CAT}/{pid}/assign', {'assignments': [{'target': d} for d in doelen]}))
    except ApiFout:
        if not ons:
            c.g.delete(f'{CAT}/{pid}')
        raise
    n, t = len(libs), len(keus['teams'])
    c.L(f"Intune-profiel '{NAAM}' {'bijgewerkt' if ons else 'aangemaakt'}: {n} {'map' if n == 1 else 'mappen'} van {t} {'team' if t == 1 else 'teams'}.")
    stap('Sneller koppelen instellen', 0.7)
    mis = _script_zet(c, [x['folder'] for x in libs] if keus['snel'] else [], doelen)
    tekst = f"{n} {'map' if n == 1 else 'mappen'} van {t} {'team' if t == 1 else 'teams'} " + ('komen' if n > 1 else 'komt') + ' vanzelf in Verkenner.'
    if mis:
        tekst += ' LET OP: sneller koppelen lukte niet (' + mis + '). De mappen komen dan binnen 8 uur.'
    elif not keus['snel']:
        tekst += ' OneDrive doet daar tot 8 uur over.'
    for x in anders:
        if x['id'] not in keus['vervang']:
            continue
        stap('Het oude weghalen (kopie wordt bewaard)', 0.85)
        soort, oid = x['id'].split(':', 1)
        try:
            V._weghalen(c, soort, oid, x['action'], 'teams')
            tekst += f" Vervangen: {x['name']}."
        except Exception as e:  # noqa: BLE001
            log.warning('Teams-mappen: %s niet weggehaald: %s', x['id'], e)
            tekst += f" LET OP: '{x['name']}' kon niet weg: {str(e)[:120]}"
    return {'tekst': tekst}


@api('std.teams.zet')
def std_teams_zet(c: Ctx, b: dict) -> dict:
    """{teams: {groepId: [listId]}, fast: bool, replace: [profiel-id]}: precies deze mappen, al het andere van ons profiel gaat eruit."""
    from .h_klantstandaard import _licentie
    bekend = {t['id'] for t in _teams(c)}
    keus = {str(g): list(dict.fromkeys(str(x).lower() for x in l)) for g, l in (b.get('teams') or {}).items() if l}
    if set(keus) - bekend:
        raise ApiFout('Een van de gekozen teams bestaat niet meer. Open het scherm opnieuw.')
    if any(not _GUID.fullmatch(x) for l in keus.values() for x in l):
        raise ApiFout('Onbekende bibliotheek.')
    if sum(map(len, keus.values())) > MAX:
        raise ApiFout(f'Dat zijn te veel mappen voor OneDrive. Kies er hooguit {MAX}.')
    if not _licentie(c.g.all('/subscribedSkus'))['intune']:
        raise ApiFout('Deze klant heeft geen licentie met Intune (zoals Microsoft 365 Business Premium).')
    k = {'teams': keus, 'snel': bool(b.get('fast', True)), 'vervang': {str(x) for x in b.get('replace') or []}}
    c.L(f'Teams-mappen instellen gestart ({len(keus)} teams).')
    return klussen.start(c, 'Teams-mappen', [k], _uitvoeren, lambda _: 'Teams-mappen in Verkenner', tegelijk=1)
