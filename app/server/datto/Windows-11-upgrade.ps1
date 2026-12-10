<#
Datto RMM-component "Windows 11-upgrade" (PowerShell, draait als SYSTEM op de computer zelf).
  Mode = controle   alleen nagaan of de computer aan de vereisten van Windows 11 voldoet (verandert niets)
  Mode = upgrade    controleren en de upgrade inplannen als geplande taak (StartAt 'direct' = over 5 minuten)
  Mode = annuleren  de geplande taak weghalen
De upgrade zelf loopt via Windows Update, met het door Microsoft ondersteunde beleid voor een doelversie. Windows Update doet
daarbij zelf ook de controle op geschiktheid. Daarna volgt een melding en binnen 24 uur een herstart. Servers worden overgeslagen.

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Windows 11-upgrade",
dit script plakken en deze variabelen (type String) toevoegen:
  Mode      (standaardwaarde: controle)
  Version   (standaardwaarde: 25H2)
  StartAt   (standaardwaarde: direct)      of een moment, bijvoorbeeld 2027-01-15T18:00
Logboek op de computer: C:\Program Files\Justdata\Windows11\logboek.txt
#>
$ErrorActionPreference = 'Stop'
$taak = 'Justdata Windows 11-upgrade'
# Program Files: alleen beheerders kunnen hier schrijven, dus niemand kan het script van de taak vervangen
$map = Join-Path $env:ProgramFiles 'Justdata\Windows11'

function Test-Geschikt {
    $mis = @()
    $letter = $env:SystemDrive.Substring(0, 1)
    $cpu = @(Get-CimInstance Win32_Processor)[0]
    if ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory -lt 3.7GB) { $mis += 'te weinig geheugen (minimaal 4 GB)' }
    try {
        $schijf = Get-Partition -DriveLetter $letter | Get-Disk
        if ($schijf.Size -lt 59GB) { $mis += 'schijf te klein (minimaal 64 GB)' }
    } catch { }
    if (-not [Environment]::Is64BitOperatingSystem) { $mis += 'geen 64-bits Windows' }
    if ($cpu.NumberOfLogicalProcessors -lt 2) { $mis += 'te weinig processorkernen' }
    if ($cpu.MaxClockSpeed -lt 1000) { $mis += 'processor te langzaam' }
    # Processorgeneratie: dezelfde grenzen als het controlescript van Microsoft (HardwareReadiness)
    if ($cpu.Caption -match 'Family (\d+) Model (\d+) Stepping (\d+)') {
        $fam = [int]$Matches[1]; $mod = [int]$Matches[2]; $step = [int]$Matches[3]
        if ($cpu.Manufacturer -eq 'GenuineIntel') {
            if ($fam -lt 6 -or ($fam -eq 6 -and $mod -le 95 -and $mod -ne 85)) { $mis += 'processor te oud' }
            elseif ($fam -eq 6 -and ($mod -eq 142 -or $mod -eq 158) -and $step -eq 9) {
                $veld = (Get-ItemProperty 'HKLM:\HARDWARE\DESCRIPTION\System\CentralProcessor\0' -ErrorAction SilentlyContinue).'Platform Specific Field 1'
                if (($mod -eq 142 -and $veld -ne 16) -or ($mod -eq 158 -and $veld -ne 8)) { $mis += 'processor te oud' }
            }
        } elseif ($cpu.Manufacturer -eq 'AuthenticAMD') {
            if ($fam -lt 23 -or ($fam -eq 23 -and ($mod -eq 1 -or $mod -eq 17))) { $mis += 'processor te oud' }
        }
    }
    $tpm = Get-CimInstance -Namespace 'root\cimv2\Security\MicrosoftTpm' -ClassName Win32_Tpm -ErrorAction SilentlyContinue
    if (-not $tpm) { $mis += 'geen TPM 2.0 (of uit in het BIOS)' }
    elseif (-not "$($tpm.SpecVersion)".Trim().StartsWith('2.0')) { $mis += 'geen TPM 2.0' }
    # UEFI is genoeg: Secure Boot hoeft niet aan te staan, het moet wel kunnen
    try { [void](Confirm-SecureBootUEFI) }
    catch [PlatformNotSupportedException] { $mis += 'geen UEFI/Secure Boot' }
    catch { }
    $vrij = (Get-PSDrive $letter).Free
    if ($vrij -lt 25GB) { $mis += "te weinig vrije schijfruimte ($([int]($vrij / 1GB)) GB vrij, 25 GB nodig)" }
    return $mis
}

$werk = @'
param([string]$Versie)
$ErrorActionPreference = 'Stop'
$map = Split-Path -Parent $MyInvocation.MyCommand.Path
function Schrijf($t) { Add-Content -Path (Join-Path $map 'logboek.txt') -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $t" -Encoding UTF8 }
$wu = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$namen = 'ProductVersion', 'TargetReleaseVersion', 'TargetReleaseVersionInfo'
$uitstel = @{}
$oud = @{}
try {
    if ([int](Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').CurrentBuildNumber -ge 22000) { Schrijf 'Deze computer heeft al Windows 11.'; exit 0 }
    Schrijf "Start upgrade naar Windows 11 $Versie."
    if (-not (Test-Path $wu)) { New-Item $wu -Force | Out-Null }
    $nu = Get-ItemProperty $wu
    foreach ($n in $namen) { $oud[$n] = $nu.$n }
    New-ItemProperty $wu -Name ProductVersion -Value 'Windows 11' -PropertyType String -Force | Out-Null
    New-ItemProperty $wu -Name TargetReleaseVersion -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty $wu -Name TargetReleaseVersionInfo -Value $Versie -PropertyType String -Force | Out-Null
    # uitstel van nieuwe Windows-versies (bijvoorbeeld uit het Windows Update-beleid van Datto) even opzij; wordt onderaan teruggezet
    foreach ($n in 'DeferFeatureUpdates', 'DeferFeatureUpdatesPeriodInDays') {
        if ($null -ne $nu.$n -and [int]$nu.$n -ne 0) { $uitstel[$n] = [int]$nu.$n; Set-ItemProperty $wu -Name $n -Value 0 }
    }
    $sessie = New-Object -ComObject Microsoft.Update.Session
    $sessie.ClientApplicationID = 'Justdata beheer'
    $zoeker = $sessie.CreateUpdateSearcher()
    $zoeker.ServerSelection = 2
    $lijst = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($u in $zoeker.Search("IsInstalled=0 and IsHidden=0 and Type='Software'").Updates) {
        $cat = @($u.Categories | ForEach-Object { "$($_.CategoryID)".ToLower() })
        if ($cat -contains '3689bdc8-b205-4af4-8d4a-a63924c5e9d5' -and $u.Title -match 'Windows 11') {
            if (-not $u.EulaAccepted) { $u.AcceptEula() }
            Schrijf "Gevonden: $($u.Title)"
            [void]$lijst.Add($u)
            break
        }
    }
    if ($lijst.Count -eq 0) { Schrijf 'FOUT: Windows Update biedt Windows 11 niet aan op deze computer (niet geschikt, of door Microsoft tegengehouden).'; exit 1 }
    $o = $sessie.CreateUpdateDownloader(); $o.Updates = $lijst
    $r = $o.Download()
    if ($r.ResultCode -notin 2, 3) { Schrijf "FOUT: downloaden mislukt (code $($r.ResultCode), 0x$('{0:X8}' -f $r.HResult))."; exit 1 }
    $i = $sessie.CreateUpdateInstaller()
    $tot = (Get-Date).AddMinutes(90)
    while ($i.IsBusy -and (Get-Date) -lt $tot) { Start-Sleep -Seconds 30 }   # Datto-patchbeheer of Windows is zelf bezig
    if ($i.IsBusy) { Schrijf 'FOUT: er loopt al een installatie van updates op deze computer.'; exit 1 }
    $i.Updates = $lijst
    $r = $i.Install()
    if ($r.ResultCode -notin 2, 3) { Schrijf "FOUT: installeren mislukt (code $($r.ResultCode), 0x$('{0:X8}' -f $r.HResult))."; exit 1 }
    Schrijf 'Geinstalleerd, herstart gepland binnen 24 uur.'
    $ErrorActionPreference = 'Continue'
    & "$env:SystemRoot\System32\shutdown.exe" /r /t 86400 /c 'Windows 11 staat klaar. Sla je werk op en start de computer opnieuw; het afronden duurt ongeveer een half uur. Binnen 24 uur gebeurt dit vanzelf. Justdata' 2>&1 | Out-Null
    exit 0
} catch { Schrijf "FOUT: $($_.Exception.Message)"; exit 1 }
finally {
    foreach ($n in @($uitstel.Keys)) { Set-ItemProperty $wu -Name $n -Value $uitstel[$n] -ErrorAction SilentlyContinue }
    # beleid terugzetten zoals het was, anders blijft de computer op deze versie staan
    if ($oud.Count) {
        foreach ($n in $namen) {
            if ($null -eq $oud[$n]) { Remove-ItemProperty $wu -Name $n -ErrorAction SilentlyContinue }
            else { Set-ItemProperty $wu -Name $n -Value $oud[$n] -ErrorAction SilentlyContinue }
        }
    }
}
'@

try {
    $mode = "$env:Mode".Trim().ToLower(); if (-not $mode) { $mode = 'controle' }
    if ($mode -eq 'annuleren') {
        Unregister-ScheduledTask -TaskName $taak -Confirm:$false -ErrorAction SilentlyContinue
        Write-Output 'De geplande upgrade is weggehaald.'; Write-Output 'KLAAR'; exit 0
    }
    if ((Get-CimInstance Win32_OperatingSystem).ProductType -ne 1) { Write-Output 'FOUT: dit is een server.'; exit 1 }
    if ([int](Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').CurrentBuildNumber -ge 22000) {
        Write-Output 'Deze computer heeft al Windows 11.'; Write-Output 'CONTROLE=ok'; Write-Output 'KLAAR'; exit 0
    }
    $mis = @(Test-Geschikt)
    if ($mis.Count) { Write-Output "CONTROLE=nee: $($mis -join ', ')"; Write-Output 'KLAAR'; exit 0 }
    Write-Output 'CONTROLE=ok'
    if ($mode -ne 'upgrade') { Write-Output 'KLAAR'; exit 0 }

    $versie = "$env:Version".Trim()
    if ($versie -notmatch '^\d\dH\d$') { Write-Output 'FOUT: geen geldige Windows 11-versie opgegeven.'; exit 1 }
    $start = (Get-Date).AddMinutes(5)
    $wens = "$env:StartAt".Trim()
    if ($wens -and $wens -ne 'direct') {
        $start = [datetime]::ParseExact($wens, 'yyyy-MM-ddTHH:mm', [Globalization.CultureInfo]::InvariantCulture)
        if ($start -lt (Get-Date).AddMinutes(5)) { $start = (Get-Date).AddMinutes(5) }
    }
    New-Item -ItemType Directory -Force -Path $map | Out-Null
    $bestand = Join-Path $map 'upgrade.ps1'
    Set-Content -Path $bestand -Value $werk -Encoding UTF8
    $actie = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$bestand`" -Versie $versie"
    $inst = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 8) -RunOnlyIfNetworkAvailable
    Register-ScheduledTask -TaskName $taak -Action $actie -Trigger (New-ScheduledTaskTrigger -Once -At $start) -Settings $inst -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
    Write-Output "GEPLAND=$($start.ToString('dd-MM-yyyy HH:mm'))"
    Write-Output 'KLAAR'
    exit 0
} catch { Write-Output "FOUT: $($_.Exception.Message)"; exit 1 }
