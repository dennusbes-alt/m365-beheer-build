"""Standaardinrichting van Intune: Datto RMM vanzelf op elke computer, en herkenbare computernamen (v2.137, 'std.').

Datto RMM
- Alleen als de klant het afneemt: er is een site in Datto RMM (op Autotask-bedrijf, anders op naam). Zonder site staat het onderdeel er niet.
- Een PowerShell-script in Intune (deviceManagementScripts) zet de agent van precies die site erop. Staat de agent er al, dan doet het niets. Het script eist https en
  een geldige handtekening van Datto; mislukt het, dan probeert Intune het vanzelf opnieuw.
- Het script gaat naar een groep die zichzelf vult met zakelijke Windows-computers: beheer op afstand hoort niet op een privecomputer.
- Wat er al stond (eigen script of app-pakket voor Datto) telt mee en is te vervangen, zie h_klantvervang.py.
- Recht: DeviceManagementScripts.ReadWrite.All (nieuw in 2.137; bij klanten vanzelf aangevuld, in de Justdata-tenant via Instellingen).

Computernamen
- Het sjabloon staat in het Autopilot-profiel (deviceNameTemplate) en geldt dus voor nieuwe computers. `std.namen` en `std.hernoem` geven bestaande computers een
  naam volgens hetzelfde sjabloon (setDeviceName; werkt na de eerstvolgende herstart, de app herstart niets). Niet voor computers in een eigen domein.
"""
from __future__ import annotations

import base64
import logging
import re
import secrets

from . import klussen
from .clients import ApiFout, parallel
from .context import Ctx, api
from .h_intune import BETA, _probeer

log = logging.getLogger('m365beheer')
SCRIPTS = BETA + '/deviceManagement/deviceManagementScripts'
NAAM = 'Justdata - Datto RMM'
GROEP = 'Justdata - Zakelijke computers'
_UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)
_NIET_SITE = re.compile(r'verwijder|^deleted devices$|^managed$|^ondemand$', re.I)


# ---------------------------------------------------------------- Datto: welke site
def sites(tid: str, naam: str) -> list[dict]:
    """Datto-sites van deze klant [{uid, name}]: gekoppeld aan het Autotask-bedrijf, anders op naam."""
    from . import h_rmm as R
    from .h_apparatenrapport import _org_van_tenant
    if not R._sleutels():
        return []
    org, oms = _org_van_tenant(tid, naam)
    alle = [s for s in R._sites().values() if s.get('uid') and not _NIET_SITE.search(str(s.get('name') or ''))]

    def nr(s: dict):
        return s.get('autotaskCompanyId', s.get('psaCompanyId'))
    goed = [s for s in alle if org.startswith('c') and nr(s) not in (None, '') and f'c{int(nr(s))}' == org]
    if not goed:
        los = [s for s in alle if nr(s) in (None, '')] if org.startswith('c') else alle   # hoort de site al bij een ander bedrijf, dan is het deze klant niet
        goed = [s for s in los if R.zelfde_naam(oms, str(s.get('name') or '')) or R.zelfde_naam(naam, str(s.get('name') or ''))]
    return sorted(({'uid': str(s['uid']).lower(), 'name': str(s.get('name') or '')} for s in goed), key=lambda s: s['name'].lower())


def adres(uid: str) -> str:
    from .h_apparaatbeheer import _platform, links
    return links(_platform(), uid)['windows']['url']


def script(uid: str, url: str) -> str:
    if not _UUID.fullmatch(uid) or not re.fullmatch(r'https://[a-z]+\.rmm\.datto\.com/download-agent/windows/[0-9A-Fa-f-]+', url):
        raise ApiFout('De Datto-site van deze klant klopt niet.')
    return SCRIPT.replace('{SITE}', uid).replace('{URL}', url)


SCRIPT = r"""# Gemaakt door Justdata beheer (Standaardinrichting). Niet handmatig aanpassen.
# Zet Datto RMM op deze computer. Staat het er al, dan gebeurt er niets.
# Site: {SITE}
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (Get-Service CagService -ErrorAction SilentlyContinue) { Write-Output 'Datto RMM staat er al.'; exit 0 }
$map = Join-Path $env:ProgramData ('Justdata-' + [guid]::NewGuid().ToString('N'))
try {
    New-Item -ItemType Directory -Path $map | Out-Null
    # alleen het systeem en beheerders mogen bij deze map
    & "$env:SystemRoot\System32\icacls.exe" $map /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'de map is niet af te schermen' }
    $exe = Join-Path $map 'AgentInstall.exe'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    for ($i = 1; $i -le 3; $i++) {
        try { Invoke-WebRequest -UseBasicParsing -Uri '{URL}' -OutFile $exe -TimeoutSec 600; break }
        catch { if ($i -eq 3) { throw }; Start-Sleep -Seconds 20 }
    }
    $h = Get-AuthenticodeSignature $exe
    if ($h.Status -ne 'Valid' -or $h.SignerCertificate.Subject -notmatch 'O="?(Datto|Kaseya)') { throw "de handtekening van Datto klopt niet ($($h.Status))" }
    Start-Process -FilePath $exe -WindowStyle Hidden | Out-Null
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 5
        if ((Get-Service CagService -ErrorAction SilentlyContinue).Status -eq 'Running') { Write-Output 'Datto RMM is geinstalleerd.'; exit 0 }
    }
    throw 'de agent is na 5 minuten nog niet gestart'
} catch {
    Write-Output "FOUT: $($_.Exception.Message)"
    exit 1
} finally {
    Remove-Item $map -Recurse -Force -ErrorAction SilentlyContinue
}
"""


# ---------------------------------------------------------------- Datto: wat staat er
def tekst_van(s: dict) -> str:
    try:
        return base64.b64decode(s.get('scriptContent') or '').decode('utf-8', 'ignore')
    except ValueError:
        return ''


def lezen(c: Ctx) -> list[dict]:
    """Scripts in Intune die met Datto RMM te maken hebben, met inhoud en toewijzing."""
    alle = c.g.all(SCRIPTS + '?$expand=assignments')
    r = parallel({s['id']: (lambda i=s['id']: c.g.get(f'{SCRIPTS}/{i}')) for s in alle[:80]}) if alle else {}
    uit = []
    for s in alle:
        x = r.get(s['id'])
        s = {**s, 'scriptContent': x.get('scriptContent')} if isinstance(x, dict) else s
        if s.get('displayName') == NAAM or re.search(r'centrastage|rmm\.datto\.com|cagservice', tekst_van(s), re.I):
            uit.append(s)
    return uit


def is_app(a: dict) -> bool:
    n = f"{a.get('displayName') or ''} {a.get('fileName') or ''}".lower()
    return bool(re.search(r'datto\s*rmm|centrastage|agentsetup|(datto|rmm).{0,12}agent', n)) and not re.search(r'edr|back-?up|workplace|file protection|verwijder|uninstall|remove', n)


def site_van(s: dict) -> str:
    """De Datto-site in een script ('' = niet te zien)."""
    m = re.search(r'(?:download-?agent(?:/windows)?/|Site: )(' + _UUID.pattern + ')', t := tekst_van(s), re.I) or re.search('(' + _UUID.pattern + ')', t, re.I)
    return m[1].lower() if m else ''


def oordeel(f: dict) -> list[dict]:
    from .h_klantstandaard import _dubbel, _punt, _voor
    tekst = 'Nieuwe computers krijgen vanzelf Datto RMM'
    if 'datto' in f['fouten'] or 'scripts' in f['fouten']:
        w = f['fouten'].get('datto') or f['fouten']['scripts']
        return [_punt(tekst, 'onbekend', w if 'scripts' in f.get('recht', []) and 'datto' not in f['fouten'] else 'Niet te lezen: ' + w[:140])]
    mijn, uit, sets, beste = {s['uid']: s['name'] for s in f['datto']}, [], [], ('mist', '')
    for soort, lijst in (('scr', f['scripts']), ('app', [a for a in f['apps'] if is_app(a)])):
        for x in lijst:
            alle, groep = _voor([a for a in x.get('assignments') or [] if soort == 'scr' or a.get('intent') == 'required'], f['groepen'])
            if not (alle or groep):
                continue
            naam, i = x.get('displayName') or '', f"{soort}:{x['id']}"
            site = site_van(x) if soort == 'scr' else ''
            if site and site not in mijn:
                uit.append(_punt('Computers komen bij de juiste klant in Datto', 'anders', f"'{naam}' zet ze bij een andere Datto-site", i if naam != NAAM else ''))
                continue
            alle = alle or groep == GROEP
            sets.append((i, naam, alle))
            if alle:
                beste = ('ok', f'In Datto bij {mijn[site]}' if site else f"Via '{naam}'")
            elif beste[0] == 'mist':
                beste = ('deels', f'Alleen voor {groep}')
    if any(x['s'] == 'anders' and not x['pid'] for x in uit):   # het eigen script wijst naar een site die niet (meer) van deze klant is: opnieuw inrichten
        uit = [{**x, 's': 'mist' if not x['pid'] else x['s']} for x in uit]
    d = _dubbel([sets], f)
    return [_punt(tekst, *beste), *uit] + ([d] if d else [])


def zetten(c: Ctx, f: dict, doel: dict, uid: str) -> str:
    from .h_klantstandaard import UITLEG, _doel, _groep_op_regel, _nog_eens
    if 'datto' in f['fouten']:
        raise ApiFout('Datto RMM is nu niet te lezen: ' + f['fouten']['datto'][:200])
    if not f['datto']:
        raise ApiFout('Deze klant heeft geen site in Datto RMM. Maak die eerst aan bij Bedrijven, of koppel de site in Datto aan het Autotask-bedrijf.')
    site = next((s for s in f['datto'] if s['uid'] == uid.lower()), None) if uid else f['datto'][0] if len(f['datto']) == 1 else None
    if not site:
        raise ApiFout(f"Deze klant heeft {len(f['datto'])} sites in Datto RMM. Kies bij welke de computers horen.")
    body = {'@odata.type': '#microsoft.graph.deviceManagementScript', 'displayName': NAAM, 'description': UITLEG, 'runAsAccount': 'system', 'enforceSignatureCheck': False,
            'runAs32Bit': False, 'fileName': 'Justdata-Datto-RMM.ps1', 'roleScopeTagIds': ['0'],
            'scriptContent': base64.b64encode(script(site['uid'], adres(site['uid'])).encode('utf-8')).decode('ascii')}
    oud = next((s for s in f['scripts'] if s.get('displayName') == NAAM), None)
    if doel['kind'] == 'all_devices':
        doel = {'kind': 'group', 'groupId': _groep_op_regel(c, GROEP, '(device.deviceOwnership -eq "Company") and (device.deviceOSType -eq "Windows")')}
    if oud:
        c.g.patch(f"{SCRIPTS}/{oud['id']}", body)
        sid = oud['id']
    else:
        sid = c.g.post(SCRIPTS, body)['id']
    try:
        _nog_eens(lambda: c.g.post(f'{SCRIPTS}/{sid}/assign', {'deviceManagementScriptAssignments': [{'@odata.type': '#microsoft.graph.deviceManagementScriptAssignment', 'target': _doel(doel)}]}))
    except ApiFout:
        if not oud:
            c.g.delete(f'{SCRIPTS}/{sid}')
        raise
    c.L(f"Intune-script '{NAAM}' {'bijgewerkt' if oud else 'aangemaakt'} voor de Datto-site {site['name']}.")
    return f"Computers komen vanzelf in Datto RMM bij {site['name']}."


# ---------------------------------------------------------------- computernamen
SLECHT = re.compile(r'^(DESKTOP|LAPTOP|WIN|MININT|PC)-[A-Z0-9]{5,}$', re.I)
_MACRO = re.compile(r'%(SERIAL|RAND:(\d{1,2}))%', re.I)
_GEEN_SN = re.compile(r'o\.?e\.?m|default|string|none|serial|invalid|^0+$|^x+$|1234567', re.I)


def sjabloon(t: str) -> str:
    """Naamsjabloon voor Autopilot controleren: vaste tekst met precies een %SERIAL% of %RAND:x%, samen hooguit 15 tekens."""
    t = str(t or '').strip()
    m = list(_MACRO.finditer(t))
    vast = _MACRO.sub('', t)
    if len(m) != 1:
        raise ApiFout('Zet in de computernaam één keer %SERIAL% (serienummer) of %RAND:5% (willekeurig getal), anders krijgen alle computers dezelfde naam.')
    if not re.fullmatch(r'[A-Za-z0-9-]*', vast) or t.startswith('-') or t.endswith('-'):
        raise ApiFout('Een computernaam mag alleen letters, cijfers en streepjes hebben, en niet met een streepje beginnen of eindigen.')
    if not re.search('[A-Za-z]', vast):
        raise ApiFout('Zet minstens één letter in de computernaam.')
    n = int(m[0][2]) if m[0][2] else 0
    if m[0][2] and not 3 <= n <= 10:
        raise ApiFout('Kies 3 tot 10 willekeurige cijfers.')
    if len(vast) + (n or 6) > 15:
        raise ApiFout('De computernaam wordt te lang: Windows staat 15 tekens toe.' + ('' if n else ' Houd minstens 6 tekens over voor het serienummer.'))
    return _MACRO.sub(lambda x: x[0].upper(), t)


def begin(naam: str) -> str:
    """Voorstel voor het begin van de naam: 'Bakkerij De Korenaar' = BK, 'Justdata' = JUST."""
    from .h_rmm import _RUIS
    w = [x for x in re.findall(r'[a-z0-9]+', str(naam or '').lower()) if x not in _RUIS and x not in ('en', 'van', 'der', 'den', 'voor', 'and')]
    t = ''.join(x[0] for x in w[:4]) if len(w) > 1 else (w[0][:4] if w else 'pc')
    return (t if re.search('[a-z]', t) else 'pc' + t)[:4].upper()


def nieuwe_naam(sj: str, serie: str, bezet: set) -> str:
    """Naam volgens het sjabloon, zoals Windows het zelf doet: een te lang serienummer wordt vooraan ingekort. Nooit een naam die al bestaat."""
    m = _MACRO.search(sj)
    ruimte = 15 - len(_MACRO.sub('', sj))
    sn = re.sub(r'[^A-Za-z0-9]', '', serie or '').upper()
    if not m[2] and len(sn) >= 4 and not _GEEN_SN.search(serie or ''):
        n = _MACRO.sub(sn[-ruimte:], sj)
        if n.upper() not in bezet:
            return n
    cijfers = min(int(m[2] or 5), ruimte)
    for _ in range(200):
        n = _MACRO.sub(str(secrets.randbelow(10 ** cijfers)).zfill(cijfers), sj)
        if n.upper() not in bezet:
            return n
    raise ApiFout('Er zijn geen vrije namen meer met dit sjabloon. Kies meer cijfers.')


def past(naam: str, sj: str) -> bool:
    m = _MACRO.search(sj)
    if not m:
        return False
    return bool(re.fullmatch(re.escape(sj[:m.start()]) + (r'[A-Z0-9]+' if not m[2] else r'\d{%d}' % int(m[2])) + re.escape(sj[m.end():]), naam or '', re.I))


def profiel(f: dict) -> dict | None:
    """Het Autopilot-profiel dat voor alle computers geldt."""
    from .h_klantstandaard import AP_GROEP, _voor
    for p in f['ap']:
        alle, groep = _voor(p.get('assignments'), f['groepen'])
        if (alle or groep == AP_GROEP) and 'ap:' + p['id'] not in (f.get('weg') or ()):
            return p
    return None


def domein(p: dict | None) -> bool:
    return 'activeDirectory' in str((p or {}).get('@odata.type'))


def namen_stand(c: Ctx, f: dict) -> dict:
    """Voor het scherm: het sjabloon, een voorstel voor het begin en hoeveel computers een nietszeggende naam hebben."""
    p = profiel(f)
    return {'template': '' if domein(p) else (p or {}).get('deviceNameTemplate') or '', 'start': begin(c.t.naam), 'domain': domein(p),
            'bad': sum(1 for d in f['dev'] if SLECHT.match(str(d.get('deviceName') or '')) and str(d.get('managedDeviceOwnerType') or '').lower() != 'personal')}


def zet_sjabloon(c: Ctx, p: dict, sj: str) -> bool:
    if domein(p) or (p.get('deviceNameTemplate') or '') == sj:
        return False
    from .h_klantstandaard import AUTOPILOT
    pad, klein = f"{AUTOPILOT}/{p['id']}", {'@odata.type': p.get('@odata.type') or '#microsoft.graph.azureADWindowsAutopilotDeploymentProfile', 'deviceNameTemplate': sj}
    try:
        c.g.patch(pad, klein)
    except ApiFout as e:   # sommige omgevingen willen het hele profiel terugzien
        if e.status not in (400, 500):
            raise
        log.info('Autopilot-naamsjabloon: los wijzigen geweigerd (%s), nu met het hele profiel', str(e)[:120])
        c.g.patch(pad, {**{k: p[k] for k in ('displayName', 'description', 'locale', 'deviceType', 'hardwareHashExtractionEnabled', 'preprovisioningAllowed', 'roleScopeTagIds', 'outOfBoxExperienceSetting') if k in p}, **klein})
    c.L(f"Nieuwe computers heten voortaan volgens {sj}.")
    return True


def _computers(c: Ctx) -> list[dict]:
    """Alle Windows-computers; het serienummer en de soort koppeling staan alleen in de beta-versie van Graph."""
    return c.g.all(f"{BETA}/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,serialNumber,joinType,managedDeviceOwnerType,userDisplayName,lastSyncDateTime")


def _waarom_niet(d: dict) -> str:
    if str(d.get('managedDeviceOwnerType') or '').lower() == 'personal':
        return 'Privécomputer'
    j = str(d.get('joinType') or '')
    if j == 'hybridAzureADJoined':
        return 'Zit in een eigen domein: hernoem via Servicedesk, Apparaten'
    return '' if j in ('', 'azureADJoined') else 'Niet gekoppeld aan Entra'


@api('std.namen')
def std_namen(c: Ctx, b: dict) -> dict:
    """{template}: bestaande computers met een voorstel voor hun nieuwe naam. Leest alleen."""
    sj = sjabloon(b.get('template'))
    dev = _probeer(c, lambda: _computers(c))
    bezet, uit = {str(d.get('deviceName') or '').upper() for d in dev}, []
    for d in sorted(dev, key=lambda d: str(d.get('deviceName') or '').lower()):
        naam, waarom = str(d.get('deviceName') or ''), _waarom_niet(d)
        goed = past(naam, sj)
        nieuw = '' if waarom or goed else nieuwe_naam(sj, str(d.get('serialNumber') or ''), bezet)
        if nieuw:
            bezet.add(nieuw.upper())
        uit.append({'id': d['id'], 'name': naam, 'user': d.get('userDisplayName') or '', 'last': str(d.get('lastSyncDateTime') or '')[:10], 'new': nieuw, 'why': waarom, 'ok': goed,
                    'bad': bool(SLECHT.match(naam))})
    return {'template': sj, 'devices': uit}


@api('std.hernoem')
def std_hernoem(c: Ctx, b: dict) -> dict:
    """{items: [{id, new}]}: klus die de computers via Intune een nieuwe naam geeft. Werkt na de eerstvolgende herstart; de app herstart niets."""
    items = {str(x.get('id')): str(x.get('new') or '').strip() for x in b.get('items') or [] if x.get('id')}
    if not items:
        raise ApiFout('Kies minstens één computer.')
    dev = {d['id']: d for d in _probeer(c, lambda: _computers(c))}
    anders = {str(d.get('deviceName') or '').upper() for i, d in dev.items() if i not in items}
    for i, n in items.items():
        if i not in dev:
            raise ApiFout('Een van deze computers staat niet meer in Intune. Open dit venster opnieuw.')
        oud = dev[i].get('deviceName') or ''
        if _waarom_niet(dev[i]):
            raise ApiFout(f'{oud} kan niet via Intune worden hernoemd: {_waarom_niet(dev[i])}.')
        if not re.fullmatch(r'(?!-)(?!.*-$)(?=.*[A-Za-z])[A-Za-z0-9-]{1,15}', n):
            raise ApiFout(f"'{n}' is geen geldige computernaam: hooguit 15 letters, cijfers of streepjes, met minstens één letter.")
        if n.upper() in anders:
            raise ApiFout(f"Er is al een computer die {n} heet.")
    if len({n.upper() for n in items.values()}) != len(items):
        raise ApiFout('Twee computers krijgen dezelfde naam.')

    def een(sub: Ctx, i: str) -> dict:
        sub.g.post(f'{BETA}/deviceManagement/managedDevices/{i}/setDeviceName', {'deviceName': items[i]})
        sub.L(f"Computer {dev[i].get('deviceName')} heet na een herstart {items[i]}.")
        return {'tekst': f'Heet na de volgende herstart {items[i]}.'}
    return klussen.start(c, 'Computers een andere naam geven', list(items), een, lambda i: dev[i].get('deviceName') or i, tegelijk=4)
