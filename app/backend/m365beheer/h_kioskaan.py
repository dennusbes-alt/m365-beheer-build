"""Kioskcomputers die vanzelf aanmelden met een Microsoft 365-account (v2.168, hoort bij h_kiosk.py).

De automatische aanmelding die in een kioskprofiel zelf zit, maakt een lokaal account zonder Microsoft 365. Hier gebruikt Windows zijn gewone automatische aanmelding
(Winlogon), met een account van de klant. Het wachtwoord staat op de computer in de beveiligde opslag van Windows (LSA-geheim), niet leesbaar in het register.

Hoe het wachtwoord daar komt: een Intune-script is voor elke Intune-beheerder te lezen en komt in een logboek op de computer. Daarom maakt elke computer een eigen
sleutelpaar (de geheime helft kan alleen SYSTEM gebruiken en verlaat de computer niet) en meldt de openbare helft via het controlescript. De app versleutelt het
wachtwoord per computer met die sleutel; alleen dat staat in het script. De app zelf bewaart het wachtwoord nergens.

Een geplande taak op de computer houdt het in stand (meldt een beheerder zich aan, dan zet Windows die naam neer) en ruimt alles op zodra de kiosk weg is.

Achtergrond: de afbeelding gaat in delen mee in gewone Intune-scripts (een script mag 200 kB zijn), zodat hij nergens op een server hoeft te staan. De computer voegt ze
samen, controleert de afdruk (SHA-256) en zet hem via PersonalizationCSP in het register; dat werkt ook op Windows Pro en geldt voor iedereen op die computer.

Grenzen van Windows (Microsoft, 'turn-on-automatic-logon' en 'users-cannot-logon-windows-multi-app-kiosk'): geen MFA of gebruiksvoorwaarden voor deze accounts,
wachtwoordbeleid op de computer en een aanmeldmelding houden het tegen, en Windows wacht na het opstarten niet op het netwerk. Daarom eerst een keer zelf aanmelden.
Dat 'AzureAD' als domein en het volledige adres als naam werken staat niet bij Microsoft beschreven. NIET getest op een echte computer.
"""
from __future__ import annotations

import base64
import hashlib
import re

from . import h_kiosksso as S
from .clients import ApiFout

TAAK = 'Justdata - Kiosk aanmelden'

# Gedeeld door het controlescript, de geplande taak en het script om alles weg te halen. Alleen ASCII.
DELEN = r"""
$winlogon = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$merk = 'HKLM:\SOFTWARE\Justdata\Kiosk'
$aantaak = '{TAAK}'
function Geheim($naam, $waarde) {
    if (-not ('JdLsa' -as [type])) { Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class JdLsa {
    [StructLayout(LayoutKind.Sequential)] struct Tekst { public ushort Lengte; public ushort Max; public IntPtr Buffer; }
    [StructLayout(LayoutKind.Sequential)] struct Attr { public int Lengte; public IntPtr Root; public IntPtr Naam; public uint Vlag; public IntPtr Sd; public IntPtr Qos; }
    [DllImport("advapi32.dll")] static extern uint LsaOpenPolicy(IntPtr systeem, ref Attr a, uint recht, out IntPtr h);
    [DllImport("advapi32.dll")] static extern uint LsaStorePrivateData(IntPtr h, ref Tekst sleutel, IntPtr data);
    [DllImport("advapi32.dll")] static extern uint LsaClose(IntPtr h);
    [DllImport("advapi32.dll")] static extern int LsaNtStatusToWinError(uint s);
    static Tekst Maak(string s) { Tekst t = new Tekst(); t.Buffer = Marshal.StringToHGlobalUni(s); t.Lengte = (ushort)(s.Length * 2); t.Max = (ushort)(s.Length * 2 + 2); return t; }
    public static int Zet(string naam, string waarde) {
        Attr a = new Attr(); a.Lengte = Marshal.SizeOf(typeof(Attr)); IntPtr h;
        uint r = LsaOpenPolicy(IntPtr.Zero, ref a, 0x20, out h);
        if (r != 0) return LsaNtStatusToWinError(r);
        Tekst k = Maak(naam); IntPtr p = IntPtr.Zero; Tekst w = new Tekst();
        try {
            if (!String.IsNullOrEmpty(waarde)) { w = Maak(waarde); p = Marshal.AllocHGlobal(Marshal.SizeOf(typeof(Tekst))); Marshal.StructureToPtr(w, p, false); }
            return LsaNtStatusToWinError(LsaStorePrivateData(h, ref k, p));
        } finally {
            if (w.Buffer != IntPtr.Zero) Marshal.ZeroFreeGlobalAllocUnicode(w.Buffer);
            if (p != IntPtr.Zero) Marshal.FreeHGlobal(p);
            Marshal.FreeHGlobal(k.Buffer); LsaClose(h);
        }
    }
}
'@ }
    $r = [JdLsa]::Zet($naam, $waarde)
    if ($r -ne 0 -and -not (-not $waarde -and $r -eq 2)) { throw "Het wachtwoord bewaren lukte niet (Windows-fout $r)." }
}
function Slot($n) {
    # na de slaapstand niet om een wachtwoord vragen
    foreach ($s in '/setacvalueindex', '/setdcvalueindex') { & "$env:SystemRoot\System32\powercfg.exe" $s SCHEME_CURRENT SUB_NONE CONSOLELOCK $n 2>$null | Out-Null }
    & "$env:SystemRoot\System32\powercfg.exe" /setactive SCHEME_CURRENT 2>$null | Out-Null
}
function AanZet($naam) {
    foreach ($x in @{ AutoAdminLogon = '1'; ForceAutoLogon = '1'; DefaultUserName = $naam; DefaultDomainName = 'AzureAD' }.GetEnumerator()) { Set-ItemProperty -Path $winlogon -Name $x.Key -Value $x.Value -Type String }
    foreach ($x in 'DefaultPassword', 'AutoLogonCount') { Remove-ItemProperty -Path $winlogon -Name $x -ErrorAction SilentlyContinue }
}
function AanUit {
    Set-ItemProperty -Path $winlogon -Name AutoAdminLogon -Value '0' -Type String
    foreach ($x in 'ForceAutoLogon', 'DefaultUserName', 'DefaultPassword') { Remove-ItemProperty -Path $winlogon -Name $x -ErrorAction SilentlyContinue }
    Geheim 'DefaultPassword' ''
    Slot 1
    foreach ($x in 'aan', 'aanblob', 'aansinds', 'aanok') { Remove-ItemProperty -Path $merk -Name $x -ErrorAction SilentlyContinue }
}
$persoonlijk = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP'
$beeldmap = "$env:ProgramFiles\Justdata\Kiosk"
$hku = 'Registry::HKEY_USERS'
$beleid = 'Software\Microsoft\Windows\CurrentVersion\Policies\System'
function Aangemeld { @(([string](Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue).sids -split ',') | Where-Object { $_ -and (Test-Path "$hku\$_") }) }
function BeeldZet($af) {
    # waar als de afbeelding er staat en is ingesteld
    $pad = Join-Path $beeldmap "achtergrond-$af.jpg"
    if (-not (Test-Path -LiteralPath $pad)) { return $false }
    foreach ($k in $persoonlijk, $merk) { if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null } }
    Set-ItemProperty -Path $persoonlijk -Name DesktopImagePath -Value $pad -Type String
    Set-ItemProperty -Path $persoonlijk -Name DesktopImageUrl -Value $pad -Type String
    Set-ItemProperty -Path $persoonlijk -Name DesktopImageStatus -Value 1 -Type DWord
    Set-ItemProperty -Path $merk -Name beeld -Value $af
    # ook als beleid bij de kioskaccounts zelf: dat werkt op elke Windows-editie en gaat voor een achtergrond die met de hand is gezet. Alleen bij wie
    # nu is aangemeld: het profiel van een afgemeld account openen kan een aanmelding in de weg zitten.
    foreach ($s in Aangemeld) {
        $k = "$hku\$s\$beleid"
        if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }
        Set-ItemProperty -Path $k -Name Wallpaper -Value $pad -Type String
        Set-ItemProperty -Path $k -Name WallpaperStyle -Value '10' -Type String
        if ([string](Get-ItemProperty -Path "$hku\$s\Control Panel\Desktop" -ErrorAction SilentlyContinue).WallPaper -eq $pad) { Set-ItemProperty -Path $merk -Name beeldgezien -Value $af }
    }
    return $true
}
function BeeldUit {
    # alleen onze eigen afbeelding; het bestand blijft staan, want Intune stuurt het niet nog een keer
    if ([string](Get-ItemProperty -Path $persoonlijk -ErrorAction SilentlyContinue).DesktopImagePath -like "$beeldmap\*") {
        foreach ($x in 'DesktopImagePath', 'DesktopImageUrl', 'DesktopImageStatus') { Remove-ItemProperty -Path $persoonlijk -Name $x -ErrorAction SilentlyContinue }
    }
    foreach ($s in Aangemeld) {
        $k = "$hku\$s\$beleid"
        if ([string](Get-ItemProperty -Path $k -ErrorAction SilentlyContinue).Wallpaper -like "$beeldmap\*") { foreach ($x in 'Wallpaper', 'WallpaperStyle') { Remove-ItemProperty -Path $k -Name $x -ErrorAction SilentlyContinue } }
    }
    foreach ($x in 'beeld', 'beeldgezien') { Remove-ItemProperty -Path $merk -Name $x -ErrorAction SilentlyContinue }
}
function TaakUit { Unregister-ScheduledTask -TaskName $aantaak -Confirm:$false -ErrorAction SilentlyContinue }
""".replace('{TAAK}', TAAK) + S.DELEN

# De geplande taak: bij opstarten, na elke aanmelding en elk uur. Leest de kiosk drie keer voordat hij besluit dat die weg is.
_TAAKSCRIPT = "$ErrorActionPreference = 'Stop'\n" + DELEN + r"""
$naam = [string](Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue).aan
$er = $false
try {
    for ($i = 0; $i -lt 3 -and -not $er; $i++) {
        if ($i) { Start-Sleep 60 }
        $er = [string](Get-CimInstance -Namespace 'root\cimv2\mdm\dmmap' -ClassName 'MDM_AssignedAccess').Configuration -like '*JD-*'
    }
} catch { exit 0 }
if ($er) {
    if ($naam) { AanZet $naam }
    $beeld = [string](Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue).beeld
    if ($beeld) { [void](BeeldZet $beeld) }
    Sso
}
else { if ($naam) { AanUit }; BeeldUit; BeleidUit; TaakUit }
"""


def taak_b64() -> str:
    return base64.b64encode(_TAAKSCRIPT.replace('\r\n', '\n').encode('ascii')).decode('ascii')


# Stap 4 van het controlescript. $rijen = 'vingerafdruk,computer,nummer van het account,versleuteld wachtwoord;...'
STAP = r"""
# 4. vanzelf aanmelden. Het wachtwoord hieronder is versleuteld en alleen op de computer zelf te openen.
$rijen = '{AAN}'
$sso = '{SSO}'
function TaakAan {
    # als bestand: de opdracht is te lang voor een opdrachtregel. In Program Files kan alleen een beheerder hem wijzigen.
    New-Item -ItemType Directory -Force -Path $beeldmap | Out-Null
    [IO.File]::WriteAllBytes((Join-Path $beeldmap 'kiosktaak.ps1'), [Convert]::FromBase64String('{TAAKB64}'))
    $start = New-ScheduledTaskTrigger -AtStartup
    $elk = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(30) -RepetitionInterval (New-TimeSpan -Hours 1)
    $doe = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f (Join-Path $beeldmap 'kiosktaak.ps1'))
    $als = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    $hoe = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances Queue -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
    Register-ScheduledTask -TaskName $aantaak -Trigger $start, (New-ScheduledTaskTrigger -AtLogOn), $elk -Action $doe -Principal $als -Settings $hoe -Force | Out-Null
}
$namen = @((Tekst '{NAMEN}') | ConvertFrom-Json | ForEach-Object { $_ })
try {
    $csp = New-Object System.Security.Cryptography.CspParameters 24, 'Microsoft Enhanced RSA and AES Cryptographic Provider', 'JustdataKiosk'
    $csp.Flags = [System.Security.Cryptography.CspProviderFlags]'UseMachineKeyStore, UseNonExportableKey'
    $csp.CryptoKeySecurity = New-Object System.Security.AccessControl.CryptoKeySecurity
    $csp.CryptoKeySecurity.AddAccessRule((New-Object System.Security.AccessControl.CryptoKeyAccessRule ([Security.Principal.SecurityIdentifier]'S-1-5-18'), 'FullControl', 'Allow'))
    $rsa = New-Object System.Security.Cryptography.RSACryptoServiceProvider 2048, $csp
    $sha = [Security.Cryptography.SHA256]::Create()
    $mod = $rsa.ExportParameters($false).Modulus
    $u.k = [Convert]::ToBase64String($mod)
    $vinger = ([BitConverter]::ToString($sha.ComputeHash($mod)) -replace '-').Substring(0, 16).ToLower()
    $rij = @($rijen -split ';' | Where-Object { $_.StartsWith("$vinger,") })[0]
    $nu = Get-ItemProperty -Path $merk -ErrorAction SilentlyContinue
    if (-not $rij) { if ($nu.aan) { AanUit } }
    elseif ($u.c -eq 'ok') {
        $null, $null, $nr, $blob = $rij -split ',', 4
        $naam = [string]$namen[[int]$nr]
        $bytes = [Convert]::FromBase64String($blob)
        $af = ([BitConverter]::ToString($sha.ComputeHash($bytes)) -replace '-').Substring(0, 12).ToLower()
        if (-not (Test-Path $merk)) { New-Item -Path $merk -Force | Out-Null }
        if ($nu.aanblob -ne $af) {
            Geheim 'DefaultPassword' ([Text.Encoding]::UTF8.GetString($rsa.Decrypt($bytes, $true)))
            Remove-ItemProperty -Path $merk -Name aanok -ErrorAction SilentlyContinue
            Set-ItemProperty -Path $merk -Name aansinds -Value (Get-Date).ToString('o')
        }
        AanZet $naam
        Slot 0
        Set-ItemProperty -Path $merk -Name aan -Value $naam
        TaakAan
        Set-ItemProperty -Path $merk -Name aanblob -Value $af   # pas als alles gelukt is
        $u.af = $af
        # bewijs: na het instellen opnieuw opgestart, en binnen tien minuten stond het bureaublad van dit account er
        $nu = Get-ItemProperty -Path $merk
        $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
        if (-not $nu.aanok -and $boot -gt [datetime]$nu.aansinds) {
            foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='explorer.exe'")) {
                if ($p.CreationDate -lt $boot.AddMinutes(10) -and (Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid).Sid -eq $sids[[int]$nr]) { Set-ItemProperty -Path $merk -Name aanok -Value $af }
            }
        }
        if ((Get-ItemProperty -Path $merk).aanok -eq $af) { $u.ai = 1 }
        # wat het tegenhoudt
        $pol = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -ErrorAction SilentlyContinue
        $wl = Get-ItemProperty -Path $winlogon
        $dl = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\PolicyManager\current\device\DeviceLock' -ErrorAction SilentlyContinue
        if ("$($pol.legalnoticecaption)$($pol.legalnoticetext)$($wl.LegalNoticeCaption)$($wl.LegalNoticeText)".Trim()) { $u.ab += 'melding' }
        if ($null -ne $dl.DevicePasswordEnabled -and [int]$dl.DevicePasswordEnabled -eq 0) { $u.ab += 'wachtwoordbeleid' }
        $min = @(@([Math]::Ceiling([int]$pol.InactivityTimeoutSecs / 60), [int]$dl.MaxInactivityTimeDeviceLock) | Where-Object { $_ -gt 0 } | Sort-Object)[0]
        if ($min) { $u.ab += "slot=$min" }
    }
} catch { $u.ae = ([string]$_.Exception.Message -replace '\s+', ' ').Trim(); if ($u.ae.Length -gt 200) { $u.ae = $u.ae.Substring(0, 200) } }

# 5. achtergrond: de afbeelding zelf komt met eigen scripts mee
$beeld = '{BEELD}'
try {
    if (-not (Test-Path $merk)) { New-Item -Path $merk -Force | Out-Null }
    Set-ItemProperty -Path $merk -Name sids -Value ($sids -join ',')
    if ($beeld) { if ($u.c -eq 'ok' -and (BeeldZet $beeld)) { $u.bg = $beeld; $u.bz = [int]([string](Get-ItemProperty -Path $merk).beeldgezien -eq $beeld); TaakAan } }
    else { BeeldUit; if (-not $u.af -and -not $sso) { TaakUit } }
} catch { $u.be = ([string]$_.Exception.Message -replace '\s+', ' ').Trim(); if ($u.be.Length -gt 150) { $u.be = $u.be.Substring(0, 150) } }
""" + S.STAP

# Eén deel van de afbeelding. Wie als laatste binnenkomt, voegt ze samen.
_DEEL = "$ErrorActionPreference = 'Stop'\n" + DELEN + r"""
$af = '{AF}'
$sha = '{SHA}'
$aantal = {N}
New-Item -ItemType Directory -Force -Path $beeldmap | Out-Null
$doel = Join-Path $beeldmap "achtergrond-$af.jpg"
if (-not (Test-Path -LiteralPath $doel)) {
    [IO.File]::WriteAllBytes((Join-Path $beeldmap "$af.{I}.deel"), [Convert]::FromBase64String('{DATA}'))
    $delen = @(1..$aantal | ForEach-Object { Join-Path $beeldmap "$af.$_.deel" })
    if (@($delen | Where-Object { Test-Path -LiteralPath $_ }).Count -lt $aantal) { Write-Output 'Deel {I} ontvangen, de rest volgt.'; exit 0 }
    $m = New-Object IO.MemoryStream
    foreach ($d in $delen) { $b = [IO.File]::ReadAllBytes($d); $m.Write($b, 0, $b.Length) }
    $b = $m.ToArray()
    if (([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($b)) -replace '-').ToLower() -ne $sha) { $delen | ForEach-Object { Remove-Item -LiteralPath $_ -Force }; throw 'De afbeelding kwam beschadigd aan.' }
    [IO.File]::WriteAllBytes($doel, $b)
    $delen | ForEach-Object { Remove-Item -LiteralPath $_ -Force }
}
[void](BeeldZet $af)
Write-Output 'De achtergrond staat klaar.'
exit 0
"""
DEEL_MAX, BEELD_MAX = 135_000, 560_000   # bytes per script (base64 maakt er 180 kB van) en in totaal


def beeld_delen(jpg: bytes) -> tuple[str, list[str]]:
    """(afdruk, scripts) voor een JPEG-afbeelding."""
    if not (jpg[:3] == b'\xff\xd8\xff' and jpg[-2:] == b'\xff\xd9'):
        raise ApiFout('Deze afbeelding is niet te gebruiken. Kies een JPG- of PNG-bestand.')
    if len(jpg) > BEELD_MAX:
        raise ApiFout('Deze afbeelding is te groot. Kies een kleinere.')
    sha = hashlib.sha256(jpg).hexdigest()
    stuk = [jpg[i:i + DEEL_MAX] for i in range(0, len(jpg), DEEL_MAX)]
    uit = []
    for i, s in enumerate(stuk, 1):
        t = _DEEL
        for k, v in {'AF': sha[:12], 'SHA': sha, 'N': str(len(stuk)), 'I': str(i), 'DATA': base64.b64encode(s).decode('ascii')}.items():
            t = t.replace('{' + k + '}', v)
        uit.append(t.replace('\r\n', '\n'))
    return sha[:12], uit

def beeld_stap(af: str, r: dict, zet) -> None:
    if r.get('be'):
        zet('fout', 'De achtergrond instellen lukte niet', str(r['be']))
    elif r.get('bg') == af:
        if r.get('bz'):
            zet('ok', 'De achtergrond is te zien')
        else:
            zet('ok', 'De achtergrond staat klaar: te zien na opnieuw opstarten')
    else:
        zet('wacht', 'De achtergrond is nog onderweg', 'De computer haalt de afbeelding op via Intune. Na opnieuw opstarten gaat het sneller.')


_RIJ = re.compile(r'^([0-9a-f]{16}),([\w-]{1,64}),(\d{1,2}),([A-Za-z0-9+/]{342}==)$')


def _modulus(k) -> bytes:
    try:
        b = base64.b64decode(str(k or ''), validate=True)
    except ValueError:
        return b''
    return b if len(b) == 256 and b[0] >= 0x80 and b[-1] & 1 else b''


def vinger(k) -> str:
    """Herkenning van de sleutel die een computer meldt ('' = geen geldige sleutel)."""
    m = _modulus(k)
    return hashlib.sha256(m).hexdigest()[:16] if m else ''


def afdruk(blob: str) -> str:
    return hashlib.sha256(base64.b64decode(blob)).hexdigest()[:12]


def versleutel(k: str, wachtwoord: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    m = _modulus(k)
    data = wachtwoord.encode('utf-8')
    if not m:
        raise ApiFout('Deze computer heeft nog geen sleutel gemeld. Klik op Opnieuw controleren en start hem opnieuw op.')
    if not data or len(data) > 200 or any(ord(x) < 32 for x in wachtwoord):
        raise ApiFout('Vul het wachtwoord van het account in.')
    sleutel = rsa.RSAPublicNumbers(65537, int.from_bytes(m, 'big')).public_key()
    # OAEP met SHA-1: dat is wat RSACryptoServiceProvider in Windows PowerShell 5.1 kan openen
    return base64.b64encode(sleutel.encrypt(data, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None))).decode('ascii')  # noqa: S303


def rijen(spec: dict) -> str:
    """spec['auto'] = {computer: {fp, user, blob}} als tekst voor in het script. Een account dat niet meer in de kiosk zit, valt weg."""
    nr = {u['id']: i for i, u in enumerate(spec['users'])}
    uit = [f"{a['fp']},{d},{nr[a['user']]},{a['blob']}" for d, a in (spec.get('auto') or {}).items() if a['user'] in nr]
    if any(not _RIJ.match(r) for r in uit):
        raise ApiFout('De gegevens voor automatisch aanmelden kloppen niet. Stel het opnieuw in.')
    return ';'.join(uit)


def lees(inhoud: str, spec: dict) -> dict:
    m = re.search(r"(?m)^\$rijen = '([^']*)'", inhoud or '')
    uit = {}
    for r in (m[1].split(';') if m and m[1] else []):
        x = _RIJ.match(r)
        if x and int(x[3]) < len(spec['users']):
            uit[x[2]] = {'fp': x[1], 'user': spec['users'][int(x[3])]['id'], 'blob': x[4]}
    return uit


def stappen(spec: dict, a: dict, r: dict, zet) -> None:
    """Hoe staat het met het vanzelf aanmelden op deze computer? r = wat de computer meldde over de opzet van nu."""
    i = next((n for n, u in enumerate(spec['users']) if u['id'] == a['user']), -1)
    if i < 0:
        return
    wie = spec['users'][i]['upn']
    lijst = lambda v: v if isinstance(v, list) else [] if v in (None, '') else [v]   # noqa: E731  (PowerShell pakt een lijst van één soms uit)
    ab = [str(x) for x in lijst(r.get('ab'))]
    if r.get('ae'):
        return zet('fout', 'Vanzelf aanmelden instellen lukte niet', str(r['ae']))
    if r.get('k') and vinger(r['k']) != a['fp']:
        return zet('fout', 'Vanzelf aanmelden opnieuw instellen', 'Deze computer is opnieuw geïnstalleerd en kan het oude wachtwoord niet meer openen. Klik op Vanzelf aanmelden en vul het opnieuw in.')
    if r.get('af') != afdruk(a['blob']):
        return zet('wacht', f'Vanzelf aanmelden met {wie} wordt nog ingesteld', 'Start de computer opnieuw op, dan haalt hij het sneller op.')
    slot = next((x.partition('=')[2] for x in ab if x.startswith('slot=')), '')
    if slot:
        zet('fout', f"Vergrendelt na {slot} {'minuut' if slot == '1' else 'minuten'} niets doen", 'Daarna vraagt Windows toch om het wachtwoord. Dit komt uit een beleid. Laat dat beleid niet voor deze computers gelden als dat hier mag.')
    if r.get('ai'):
        return zet('ok', f'Meldt vanzelf aan met {wie}')
    if 'melding' in ab:
        zet('fout', 'Een melding vóór het aanmelden houdt het tegen', 'Een beleid toont eerst een tekst waar iemand op OK moet klikken. Zet die tekst voor deze computers uit.')
    if 'wachtwoordbeleid' in ab:
        zet('fout', 'Wachtwoordbeleid kan het tegenhouden', 'Intune verplicht op deze computer een wachtwoord (apparaatbeperking of nalevingsbeleid). Windows voert automatisch aanmelden dan vaak niet uit.')
    if i not in lijst(r.get('wie')):
        return zet('wacht', f'Meld één keer zelf aan met {wie}', 'Daarna kent de computer het account en kan hij het zelf, ook als het netwerk na het opstarten nog niet klaar is.')
    zet('wacht', f'Vanzelf aanmelden met {wie} staat klaar', 'Start de computer opnieuw op en kijk of hij vanzelf aanmeldt. Laat hem aan staan en klik hier op Opnieuw controleren. '
        'Lukt het niet, controleer dan het wachtwoord en of het account geen MFA hoeft te doen.')
