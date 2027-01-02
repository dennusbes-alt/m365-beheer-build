"""Kioskcomputers: Edge en OneDrive melden vanzelf aan, een SharePoint-map staat vanzelf in Verkenner, en websites krijgen hun eigen logo (v2.173, hoort bij h_kiosk.py).

Wie met een Microsoft 365-account in Windows is aangemeld, heeft daar al een aanmeldbewijs. Edge en OneDrive gebruiken dat pas vanzelf als het beleid dat zegt:
- Edge: BrowserSignin, ImplicitSignInEnabled, NonRemovableProfileEnabled; HideFirstRunExperience en ForceSync zodat er geen vragen komen.
- OneDrive: SilentAccountConfig. Lukte het eerder niet of is het half gebeurd, dan probeert OneDrive het nooit meer, tot de vier waarden in $odweg weg zijn (Microsoft,
  'use-silent-account-configuration').
- SharePoint-map: TenantAutoMount per account. OneDrive kijkt daar maar eens per 8 uur naar; 'Timerautomount' op 1 en OneDrive opnieuw starten doet het meteen (niet van
  Microsoft, wel al langer gebruikt bij Teams-mappen, h_klantteams.py).
In een kiosk mag het account geen PowerShell starten. Daarom doet SYSTEM het: het script zet alles klaar en de geplande taak kijkt na elke aanmelding of het gelukt is.
Alleen waarden die er nog niet stonden worden gezet en later weer weggehaald; een bestaand beleid van de klant blijft staan en wordt gemeld.

Moet het account MFA doen, dan lukt dit nooit: Windows zelf laat het account wel binnen, Edge en OneDrive niet. De computer meldt daarom de foutcode van Entra.

Logo: een snelkoppeling naar Edge toont het Edge-logo. De computer haalt het echte logo op bij de website zelf. De AppUserModelID op de snelkoppeling is precies de naam die
Edge aan zo'n venster geeft (gemeten met Edge 159), zodat het open venster onder hetzelfde pictogram valt.
"""
from __future__ import annotations

import base64
import json
import re
from urllib.parse import quote, unquote, urlsplit

from .clients import ApiFout

MAX_MAPPEN = 10

# Gedeeld door het controlescript, de geplande taak en het weghaalscript. Alleen ASCII.
DELEN = r"""
$beleidpad = 'HKLM:\SOFTWARE\Policies\Microsoft'
$profielen = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList'
$odtaak = 'Justdata - Kiosk OneDrive'
$odexe = "$env:ProgramFiles\Microsoft OneDrive\OneDrive.exe"
$odweg = 'SilentBusinessConfigCompleted', 'ClientEverSignedIn', 'PersonalUnlinkedTimeStamp', 'OneAuthUnrecoverableTimestamp'
function Waarde($pad, $naam) { if (Test-Path $pad) { (Get-Item -Path $pad).GetValue($naam) } }
function BeleidZet($wat) {
    # geeft terug wat een ander beleid juist uitzet
    $lijst = @()
    if ($wat -like '*edge*') { $lijst += 'Edge|BrowserSignin', 'Edge|ImplicitSignInEnabled', 'Edge|NonRemovableProfileEnabled', 'Edge|HideFirstRunExperience', 'Edge|ForceSync' }
    if ($wat -like '*onedrive*') { $lijst += 'OneDrive|SilentAccountConfig', 'OneDrive|FilesOnDemandEnabled' }
    $gezet = @([string](Waarde $merk 'beleid') -split ';' | Where-Object { $_ })
    foreach ($x in $lijst) {
        $m, $n = $x -split '\|'
        $nu = Waarde "$beleidpad\$m" $n
        if ($null -eq $nu) {
            if (-not (Test-Path "$beleidpad\$m")) { New-Item -Path "$beleidpad\$m" -Force | Out-Null }
            Set-ItemProperty -Path "$beleidpad\$m" -Name $n -Value 1 -Type DWord
            if ($gezet -notcontains $x) { $gezet += $x }
        } elseif ([string]$nu -eq '0' -and $n -in 'BrowserSignin', 'ImplicitSignInEnabled', 'SilentAccountConfig') { $m }
    }
    Set-ItemProperty -Path $merk -Name beleid -Value ($gezet -join ';')
}
function Mappen { @([string](Waarde $merk 'mappen') | Where-Object { $_ } | ForEach-Object { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($_)) | ConvertFrom-Json } | ForEach-Object { $_ }) }
function MappenZet($s, $libs) {
    # de mappen die OneDrive bij dit account vanzelf koppelt; van een ander blijft alles staan
    $k = "$hku\$s\Software\Policies\Microsoft\OneDrive\TenantAutoMount"
    $oud = @([string](Waarde $merk "mapnamen_$s") -split '\|' | Where-Object { $_ })
    $nieuw = @($libs | ForEach-Object { [string]$_.n })
    if (Test-Path $k) { foreach ($n in $oud) { if ($nieuw -notcontains $n) { Remove-ItemProperty -Path $k -Name $n -ErrorAction SilentlyContinue } } }
    if ($libs.Count -and -not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }
    foreach ($l in $libs) { New-ItemProperty -Path $k -Name $l.n -Value $l.i -PropertyType String -Force | Out-Null }
    Set-ItemProperty -Path $merk -Name "mapnamen_$s" -Value ($nieuw -join '|')
}
function BeleidUit {
    foreach ($x in @([string](Waarde $merk 'beleid') -split ';' | Where-Object { $_ })) { $m, $n = $x -split '\|'; Remove-ItemProperty -Path "$beleidpad\$m" -Name $n -ErrorAction SilentlyContinue }
    foreach ($s in Aangemeld) { MappenZet $s @() }
    foreach ($x in 'beleid', 'sso', 'mappen') { Remove-ItemProperty -Path $merk -Name $x -ErrorAction SilentlyContinue }
}
function SsoStand($s, $libs) {
    # 'OneDrive aangemeld, Edge aangemeld, aantal gekoppelde mappen'; blijft bewaard als het account weer is afgemeld
    $o = [int][bool](Waarde "$hku\$s\Software\Microsoft\OneDrive\Accounts\Business1" 'UserEmail')
    $e = 0
    try {
        $map = [string](Get-ItemProperty -Path "$profielen\$s").ProfileImagePath
        if ((Get-Content -LiteralPath "$map\AppData\Local\Microsoft\Edge\User Data\Local State" -Raw -Encoding UTF8) -match '"user_name"\s*:\s*"[^"@]+@[^"]+"') { $e = 1 }
    } catch { }
    $er = @(Get-ChildItem "$hku\$s\Software\SyncEngines\Providers\OneDrive" -ErrorAction SilentlyContinue | ForEach-Object { [uri]::UnescapeDataString([string]$_.GetValue('UrlNamespace')).TrimEnd('/') } | Where-Object { $_ })
    $n = @($libs | Where-Object { $er -contains [uri]::UnescapeDataString($_.f).TrimEnd('/') }).Count
    Set-ItemProperty -Path $merk -Name "stand_$s" -Value "$o,$e,$n"
    @($o, $e, $n)
}
function Processen($naam, $s) { @(Get-CimInstance Win32_Process -Filter "Name='$naam'" | Where-Object { (Invoke-CimMethod -InputObject $_ -MethodName GetOwnerSid).Sid -eq $s }) }
function OdDoe($s, $arg) {
    # OneDrive moet als het account zelf starten, niet als SYSTEM
    $hoe = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5
    Register-ScheduledTask -TaskName $odtaak -Action (New-ScheduledTaskAction -Execute $odexe -Argument $arg) -Principal (New-ScheduledTaskPrincipal -UserId $s -LogonType Interactive) -Settings $hoe -Force | Out-Null
    Start-ScheduledTask -TaskName $odtaak
    Start-Sleep 5
    Unregister-ScheduledTask -TaskName $odtaak -Confirm:$false -ErrorAction SilentlyContinue
}
function OdOpnieuw($s) {
    OdDoe $s '/shutdown'
    for ($w = 0; $w -lt 15 -and @(Processen 'OneDrive.exe' $s).Count; $w++) { Start-Sleep 2 }
    OdDoe $s '/background'
}
function Sso {
    # na elke aanmelding: kijken of OneDrive is aangemeld en de mappen er staan, en zo niet hooguit twee keer per aanmelding een zetje geven
    $wat = [string](Waarde $merk 'sso')
    if (-not $wat) { return }
    [void](BeleidZet $wat)
    $libs = @(Mappen)
    foreach ($s in Aangemeld) {
        $bureau = @(Processen 'explorer.exe' $s)[0]
        if (-not $bureau) { continue }
        if ($wat -notlike '*onedrive*' -or -not (Test-Path -LiteralPath $odexe)) { [void](SsoStand $s $libs); continue }
        MappenZet $s $libs
        $sessie = ([datetime]$bureau.CreationDate).ToString('yyyyMMddHHmmss')
        $was, $keer = [string](Waarde $merk "zetje_$s") -split '\|'
        $keer = if ($was -eq $sessie) { [int]$keer } else { 0 }
        $start = 0
        for ($i = 0; $i -lt 20; $i++) {
            $st = SsoStand $s $libs
            if ($st[0] -and $st[2] -ge $libs.Count) { break }
            if (-not @(Processen 'OneDrive.exe' $s).Count) { if ($start -ge 3) { break }; $start++; OdDoe $s '/background'; Start-Sleep 20; continue }
            if ($keer -ge 2) { if ($i -ge 8 -or $was -eq $sessie) { break } }
            elseif ($st[0] -or $i -ge 3 * ($keer * 2 + 1)) {
                $od = "$hku\$s\Software\Microsoft\OneDrive"
                if ($st[0]) { New-ItemProperty -Path "$od\Accounts\Business1" -Name Timerautomount -PropertyType QWord -Value 1 -Force | Out-Null }
                else { foreach ($x in $odweg) { Remove-ItemProperty -Path $od -Name $x -ErrorAction SilentlyContinue } }
                $keer++
                Set-ItemProperty -Path $merk -Name "zetje_$s" -Value "$sessie|$keer"
                OdOpnieuw $s
                if ($st[0]) { for ($w = 0; $w -lt 12 -and (SsoStand $s $libs)[2] -le $st[2]; $w++) { Start-Sleep 10 } }
            }
            Start-Sleep 30
        }
    }
}
"""

# Het logo van een website op de snelkoppeling. Mislukt het, dan blijft het Edge-logo staan en meldt de computer dat.
LOGO = r"""
function HaalLogo($url) {
    # het pictogram van de website zelf: wat de pagina opgeeft, anders /favicon.ico. Geeft het pad van een .ico terug.
    $sha = [Security.Cryptography.SHA256]::Create()
    $doel = Join-Path $beeldmap ('logo-' + ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($url))) -replace '-').Substring(0, 12).ToLower() + '.ico')
    if (Test-Path -LiteralPath $doel) { return $doel }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    New-Item -ItemType Directory -Force -Path $beeldmap | Out-Null
    $adres = @()
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 30
        $basis = if ($r.BaseResponse.ResponseUri) { $r.BaseResponse.ResponseUri } else { [uri]$url }
        foreach ($m in [regex]::Matches([string]$r.Content, '(?i)<link\b[^>]*>')) {
            if ($m.Value -match '(?i)\brel\s*=\s*["'']?[^"''>]*icon' -and $m.Value -match '(?i)\bhref\s*=\s*["'']?([^"''\s>]+)') { $a = [Net.WebUtility]::HtmlDecode($Matches[1]); if ($a -notmatch '(?i)^data:|\.svg(\?|$)') { $adres += [string](New-Object Uri $basis, $a) } }
        }
    } catch { }
    $adres += [string](New-Object Uri ([uri]$url), '/favicon.ico')
    foreach ($a in @($adres | Where-Object { $_ -like 'http*' } | Select-Object -Unique -First 6)) {
        $los = "$doel.los"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $a -OutFile $los -TimeoutSec 30
            $b = [IO.File]::ReadAllBytes($los)
            if ($b.Length -lt 60 -or $b.Length -gt 2MB) { continue }
            if ($b[0] -eq 0 -and $b[1] -eq 0 -and $b[2] -eq 1 -and $b[3] -eq 0) { [IO.File]::WriteAllBytes($doel, $b); return $doel }
            if (-not (($b[0] -eq 0x89 -and $b[1] -eq 0x50) -or ($b[0] -eq 0xFF -and $b[1] -eq 0xD8))) { continue }
            # png of jpg: omzetten naar een pictogram in vier maten
            Add-Type -AssemblyName System.Drawing
            $in = New-Object IO.MemoryStream (, $b)
            $img = [Drawing.Image]::FromStream($in)
            $stuk = @(foreach ($w in 16, 32, 48, 256) {
                $bmp = New-Object Drawing.Bitmap $w, $w
                $g = [Drawing.Graphics]::FromImage($bmp)
                $g.InterpolationMode = 'HighQualityBicubic'
                $f = $w / [Math]::Max($img.Width, $img.Height)
                $g.DrawImage($img, [single](($w - $img.Width * $f) / 2), [single](($w - $img.Height * $f) / 2), [single]($img.Width * $f), [single]($img.Height * $f))
                $g.Dispose(); $ms = New-Object IO.MemoryStream; $bmp.Save($ms, [Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
                [pscustomobject]@{ w = $w; d = $ms.ToArray() }
            })
            $img.Dispose()
            $uit = New-Object IO.MemoryStream
            $sch = New-Object IO.BinaryWriter $uit
            $sch.Write([uint16]0); $sch.Write([uint16]1); $sch.Write([uint16]$stuk.Count)
            $plek = 6 + 16 * $stuk.Count
            foreach ($x in $stuk) { $m = [byte]($x.w % 256); $sch.Write($m); $sch.Write($m); $sch.Write([uint16]0); $sch.Write([uint16]1); $sch.Write([uint16]32); $sch.Write([uint32]$x.d.Length); $sch.Write([uint32]$plek); $plek += $x.d.Length }
            foreach ($x in $stuk) { $sch.Write([byte[]]$x.d) }
            $sch.Flush(); [IO.File]::WriteAllBytes($doel, $uit.ToArray())
            return $doel
        } catch { } finally { Remove-Item -LiteralPath $los -Force -ErrorAction SilentlyContinue }
    }
}
function ZetAppId($lnk, $id) {
    # de naam waaronder Edge dit venster op de taakbalk zet: dan hoort het open venster bij dit pictogram
    if (-not ('JdLnk' -as [type])) { Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class JdLnk {
    [StructLayout(LayoutKind.Sequential, Pack = 4)] public struct Sleutel { public Guid F; public uint P; }
    [StructLayout(LayoutKind.Sequential)] public struct Waarde { public ushort Vt; public ushort A, B, C; public IntPtr P; public IntPtr Q; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IStore { void GetCount(out uint c); void GetAt(uint i, out Sleutel k); void GetValue(ref Sleutel k, out Waarde v); void SetValue(ref Sleutel k, ref Waarde v); void Commit(); }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)] static extern void SHGetPropertyStoreFromParsingName(string pad, IntPtr b, int vlag, ref Guid g, out IStore s);
    static Sleutel Id() { Sleutel k = new Sleutel(); k.F = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); k.P = 5; return k; }
    static IStore Open(string pad, int vlag) { Guid g = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"); IStore s; SHGetPropertyStoreFromParsingName(pad, IntPtr.Zero, vlag, ref g, out s); return s; }
    public static void Zet(string pad, string id) {
        IStore s = Open(pad, 2); Sleutel k = Id(); Waarde v = new Waarde(); v.Vt = 31; v.P = Marshal.StringToCoTaskMemUni(id);
        try { s.SetValue(ref k, ref v); s.Commit(); } finally { Marshal.FreeCoTaskMem(v.P); Marshal.ReleaseComObject(s); }
    }
    public static string Lees(string pad) { IStore s = Open(pad, 0); Sleutel k = Id(); Waarde v; s.GetValue(ref k, out v); string t = v.Vt == 31 ? Marshal.PtrToStringUni(v.P) : ""; Marshal.ReleaseComObject(s); return t; }
}
'@ }
    [JdLnk]::Zet($lnk, $id)
}
"""

STAP = r"""
# 6. Edge en OneDrive melden vanzelf aan, en de gekozen SharePoint-mappen komen in Verkenner
try {
    if ($sso -and $u.c -eq 'ok') {
        Set-ItemProperty -Path $merk -Name sso -Value $sso
        Set-ItemProperty -Path $merk -Name mappen -Value '{MAPPEN}'
        $u.sb = @(BeleidZet $sso | Select-Object -Unique)
        $libs = @(Mappen)
        foreach ($s in Aangemeld) { if ($sso -like '*onedrive*') { MappenZet $s $libs }; [void](SsoStand $s $libs) }
        for ($i = 0; $i -lt $sids.Count -and $u.sa.Count -lt 20; $i++) { $v = [string](Waarde $merk "stand_$($sids[$i])"); if ($v) { $u.sa += "$i,$v" } }
        # waarom Entra het weigert: de laatste foutcode van deze accounts
        try { $u.sc = [string]@(Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-AAD/Operational'; StartTime = (Get-Date).AddDays(-1) } -MaxEvents 200 -ErrorAction Stop | Where-Object { $sids -contains [string]$_.UserId } | ForEach-Object { if ($_.Message -match 'AADSTS(\d{5,7})') { $Matches[1] } })[0] } catch { }
        TaakAan
        Start-ScheduledTask -TaskName $aantaak   # nu meteen, voor wie al is aangemeld
    } elseif (-not $sso -and (Waarde $merk 'sso')) { BeleidUit }
} catch { $u.se = ([string]$_.Exception.Message -replace '\s+', ' ').Trim(); if ($u.se.Length -gt 150) { $u.se = $u.se.Substring(0, 150) } }
"""


# ---------------------------------------------------------------- keuzes
def wat(spec: dict) -> str:
    """Wat moet er vanzelf aanmelden: 'edge', 'onedrive', 'edge,onedrive' of niets."""
    edge = any(p.lower().endswith('\\msedge.exe') for a in spec['apps'] for p in a['paths'])
    return ','.join(x for x, aan in (('edge', edge), ('onedrive', any(a['key'] == 'onedrive' for a in spec['apps']))) if aan)


def appid(url: str) -> str:
    """De AppUserModelID van een venster dat Edge opent met --app=<url> in het eerste profiel: 'MSEdge.<host>_<pad>', waarbij een lang stuk in het midden wordt ingekort."""
    u = urlsplit(url)
    naam = f"{(u.hostname or '').lower()}_{u.path or '/'}".replace(' ', '_')
    grens = (64 - 1) // 2
    if len(naam) > grens:
        naam = naam[:grens // 2] + naam[len(naam) - (grens + 1) // 2:]
    return 'MSEdge.' + naam


_MAPNAAM = re.compile(r'[\\/:*?"<>|\[\]`;\r\n\t]')


def keur_mappen(lijst) -> list[dict]:
    """[{n: naam, i: bibliotheek-ID van OneDrive, f: adres van de bibliotheek}] zoals het in het script staat."""
    uit, gezien = [], set()
    for x in lijst if isinstance(lijst, list) else []:
        n, i, f = (str(x.get(k) or '') for k in ('n', 'i', 'f')) if isinstance(x, dict) else ('', '', '')
        n = re.sub(r'\s+', ' ', _MAPNAAM.sub(' ', n)).strip()[:120]
        if not n or not re.match(r'^tenantId=[^\s"\']+&siteId=[^\s"\']+&webId=[^\s"\']+&listId=[^\s"\']+&webUrl=[^\s"\']+$', i) or not re.match(r'^https://[^\s"\']+$', f):
            continue
        basis, t = n, 2
        while n.lower() in gezien:
            n, t = f'{basis} ({t})', t + 1
        gezien.add(n.lower())
        uit.append({'n': n, 'i': i, 'f': f})
    return uit[:MAX_MAPPEN]


def map_van(naam: str, lib_id: str, folder: str) -> dict:
    return {'n': naam, 'i': lib_id, 'f': quote(unquote(folder).rstrip('/'), safe=':/')}


def mappen_b64(spec: dict) -> str:
    m = spec.get('mappen') or []
    return base64.b64encode(json.dumps(m, ensure_ascii=True).encode('ascii')).decode('ascii') if m else ''


def nodig_voor_mappen(spec: dict) -> str:
    """Wat ontbreekt er nog in de kiosk om een SharePoint-map te kunnen gebruiken ('' = niets)?"""
    er = {a['key'] for a in spec['apps']}
    mis = [n for k, n in (('onedrive', 'het programma OneDrive'), ('verkenner', 'het programma Verkenner')) if k not in er] + (['de keuze Alle mappen'] if spec['files'] != 'alles' else [])
    return ' en '.join(mis) if len(mis) < 3 else ', '.join(mis[:-1]) + ' en ' + mis[-1]


def eis_mappen(spec: dict) -> None:
    if mis := nodig_voor_mappen(spec):
        raise ApiFout(f'In deze kiosk ontbreekt nog {mis}. Klik op Aanpassen, voeg dat toe en rol de kiosk uit. Daarna kun je hier een map kiezen.')


# ---------------------------------------------------------------- beoordelen
_MFA = ('Het account moet MFA doen', 'Aanmelden bij Windows lukt dan wel, maar Edge en OneDrive vragen om een bevestiging die niemand op dit scherm kan geven. Zonder dit account uit van de regel die MFA vraagt '
        '(Voorwaardelijke toegang), liefst alleen op de eigen locatie van de klant. Staan de standaardinstellingen voor beveiliging aan, dan kan dat niet per account.')
CODES = {
    '50076': _MFA, '50079': _MFA, '50072': _MFA, '50074': _MFA, '50158': _MFA,
    '53003': ('Voorwaardelijke toegang houdt het account tegen', 'Kijk bij Voorwaardelijke toegang welke regel voor dit account geldt en zonder het daarvan uit.'),
    '53000': ('De computer voldoet niet aan het nalevingsbeleid', 'Voorwaardelijke toegang laat alleen computers toe die in orde zijn. Kijk in Intune wat er op deze computer niet klopt.'),
    '50126': ('Het wachtwoord van het account klopt niet', 'Vul het nieuwe wachtwoord in bij Vanzelf aanmelden.'),
    '50055': ('Het wachtwoord van het account is verlopen', 'Stel een nieuw wachtwoord in, zet verlopen uit voor dit account en vul het in bij Vanzelf aanmelden.'),
    '50144': ('Het wachtwoord van het account is verlopen', 'Stel een nieuw wachtwoord in en vul het in bij Vanzelf aanmelden.'),
    '50057': ('Het account is uitgeschakeld', 'Zet het account aan, of kies een ander account voor deze computer.'),
    '50053': ('Het account is geblokkeerd na te veel pogingen', 'Wacht een kwartier en controleer het wachtwoord bij Vanzelf aanmelden.'),
}
CODES['530003'] = CODES['530002'] = CODES['53001'] = CODES['53000']


def _lijst(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, '') else [v]


def stappen(spec: dict, r: dict, zet, account: str = '') -> None:
    """Zijn Edge en OneDrive op deze computer aangemeld en staan de mappen er? account = met wie deze computer vanzelf aanmeldt (object-ID), anders telt wie er het laatst was."""
    doel = wat(spec)
    if not doel or 'sa' not in r:   # nog een script van vóór v2.173
        return
    if r.get('se'):
        return zet('fout', 'Aanmelden in Edge en OneDrive instellen lukte niet', str(r['se']))
    for x in _lijst(r.get('sb')):
        zet('fout', f'Een ander beleid zet aanmelden in {x} uit', f'In Intune staat een profiel dat vanzelf aanmelden in {x} verbiedt op deze computer. Laat dat profiel niet voor de kioskcomputers gelden.')
    stand = {}
    for x in _lijst(r.get('sa')):
        d = str(x).split(',')
        if len(d) == 4 and all(y.isdigit() for y in d) and int(d[0]) < len(spec['users']):
            stand[spec['users'][int(d[0])]['id']] = [int(y) for y in d[1:]]
    if account:
        stand = {k: v for k, v in stand.items() if k == account}
    namen = ' en '.join({'edge': 'Edge', 'onedrive': 'OneDrive'}[x] for x in doel.split(','))
    libs = spec.get('mappen') or []
    if not stand:
        return zet('wacht', f"Aanmelden in {namen} is nog niet gezien", 'Start de computer opnieuw op, laat het kioskaccount een paar minuten aangemeld en klik hier op Opnieuw controleren.')
    od, edge, n = (max(v[i] for v in stand.values()) for i in range(3))
    dicht = ('onedrive' in doel and not od) or ('edge' in doel and not edge)
    code = CODES.get(str(r.get('sc') or '')) if dicht else None
    if code:
        zet('fout', code[0], code[1])
    nog = ('Als dit punt hierboven is opgelost, gaat het na opnieuw opstarten vanzelf.' if code else 'Start de computer opnieuw op, wacht een paar minuten en klik hier op Opnieuw controleren.'
           + (f" Entra gaf foutcode AADSTS{r['sc']}." if r.get('sc') and not code else ''))
    if 'onedrive' in doel:
        zet('ok', 'OneDrive is vanzelf aangemeld') if od else zet('wacht', 'OneDrive is nog niet aangemeld', nog)
    if 'edge' in doel:
        zet('ok', 'Edge is vanzelf aangemeld') if edge else zet('wacht', 'Edge is nog niet aangemeld', nog if code else 'Edge meldt aan zodra iemand het opent. Open het een keer en klik hier op Opnieuw controleren.')
    if libs:
        t = libs[0]['n'] if len(libs) == 1 else f'{len(libs)} SharePoint-mappen'
        if n >= len(libs):
            zet('ok', f"{t} {'staat' if len(libs) == 1 else 'staan'} in Verkenner")
        else:
            zet('wacht', f"{t} {'staat' if len(libs) == 1 else 'staan'} nog niet{'' if len(libs) == 1 or not n else ' allemaal'} in Verkenner", 'Controleer of het kioskaccount bij de site mag. Zo ja, dan komt de map vanzelf na het aanmelden van OneDrive.' if od else 'Dat volgt vanzelf zodra OneDrive is aangemeld.')
