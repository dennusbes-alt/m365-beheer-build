<#
Datto RMM-component "Windows-updatebeheer" (PowerShell, draait als SYSTEM op de computer zelf).
Zet op deze computer vast dat Windows zelf de updates installeert: hoeveel dagen na uitgave, de uiterste datum, de werktijd
waarin niet wordt herstart en of stuurprogramma's meegaan. Voor computers zonder Intune en zonder werkend patchbeleid in Datto.
Gebruikt de gewone beleidsinstellingen van Windows Update. Wat er stond wordt bewaard en bij Mode=uit teruggezet.

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Windows-updatebeheer",
dit script plakken en deze variabelen (type String) toevoegen:
  Mode       (standaardwaarde: aan)                    aan of uit
  Settings   (standaardwaarde: 3;3;2;8;18;ja;nee)      uitstel;uiterlijk;respijt;werktijd van;tot;stuurprogramma's;serverschema
             serverschema = nee, of dag-uur (dag 0 = elke dag, 1 = zondag tot 7 = zaterdag), bijvoorbeeld 1-3 = zondag 03:00
#>
$ErrorActionPreference = 'Stop'
$wu = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$au = "$wu\AU"
$eigen = 'HKLM:\SOFTWARE\Justdata\Updatebeheer'
$allen = @{
    $wu = 'DeferQualityUpdates', 'DeferQualityUpdatesPeriodInDays', 'DeferFeatureUpdates', 'DeferFeatureUpdatesPeriodInDays', 'ExcludeWUDriversInQualityUpdate',
          'SetActiveHours', 'ActiveHoursStart', 'ActiveHoursEnd', 'SetDisablePauseUXAccess', 'SetComplianceDeadline', 'SetComplianceDeadlineForQU', 'SetComplianceDeadlineForFU',
          'ConfigureDeadlineForQualityUpdates', 'ConfigureDeadlineGracePeriod', 'ConfigureDeadlineForFeatureUpdates', 'ConfigureDeadlineGracePeriodForFeatureUpdates'
    $au = 'NoAutoUpdate', 'AUOptions', 'ScheduledInstallDay', 'ScheduledInstallTime', 'AlwaysAutoRebootAtScheduledTime', 'AlwaysAutoRebootAtScheduledTimeMinutes', 'UseWUServer'
}
function Lees([string]$pad, [string]$naam) {
    $k = Get-ItemProperty $pad -ErrorAction SilentlyContinue
    if ($k) { $k.$naam }
}
function Zet([string]$pad, [string]$naam, $waarde) {
    if ($null -eq $waarde) { Remove-ItemProperty $pad -Name $naam -ErrorAction SilentlyContinue }
    else { New-ItemProperty $pad -Name $naam -Value ([int]$waarde) -PropertyType DWord -Force | Out-Null }
}
try {
    $uit = "$env:Mode".Trim() -eq 'uit'
    $server = (Get-CimInstance Win32_OperatingSystem).ProductType -ne 1
    if ($uit) {
        $oud = Lees $eigen 'Vorige'
        if ($oud) {
            $vorige = $oud | ConvertFrom-Json
            foreach ($pad in $allen.Keys) {
                if (-not (Test-Path $pad)) { continue }
                $soort = if ($pad -eq $au) { 'AU' } else { 'WU' }
                foreach ($n in $allen[$pad]) { Zet $pad $n $vorige."$soort.$n" }
            }
            Remove-Item $eigen -Recurse -Force
        }
        Write-Output 'UITGEZET'
        Write-Output 'KLAAR'
        exit 0
    }
    $s = "$env:Settings".Trim().Split(';')
    if ($s.Count -ne 7) { Write-Output 'FOUT: de variabele Settings klopt niet.'; exit 1 }
    $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    if ("$($cv.EditionID)" -like 'Core*') { Write-Output 'FOUT: Windows Home is niet centraal te beheren. Zet deze computer over naar Windows Pro.'; exit 1 }
    if ($server -and $s[6] -notmatch '^[0-7]-\d{1,2}$') { Write-Output 'FOUT: dit is een server en er is geen vast moment voor servers gekozen.'; exit 1 }
    $domein = (Get-CimInstance Win32_ComputerSystem).PartOfDomain
    $al = [bool](Lees $eigen 'Vorige')
    if ($domein -and (Lees $au 'UseWUServer') -eq 1 -and (Lees $wu 'WUServer')) {
        Write-Output "FOUT: het groepsbeleid van het domein stuurt deze computer naar een eigen updateserver ($(Lees $wu 'WUServer')). Haal dat beleid eerst weg."
        exit 1
    }
    foreach ($pad in $wu, $au, $eigen) { if (-not (Test-Path $pad)) { New-Item $pad -Force | Out-Null } }
    if (-not $al) {
        $vorige = @{}
        foreach ($pad in $allen.Keys) {
            $soort = if ($pad -eq $au) { 'AU' } else { 'WU' }
            foreach ($n in $allen[$pad]) { $vorige["$soort.$n"] = Lees $pad $n }
        }
        New-ItemProperty $eigen -Name Vorige -Value ($vorige | ConvertTo-Json -Compress) -PropertyType String -Force | Out-Null
    }
    $q = [int]$s[0]
    Zet $wu DeferQualityUpdates ([int]($q -gt 0))
    Zet $wu DeferQualityUpdatesPeriodInDays $q
    Zet $wu DeferFeatureUpdates 1
    Zet $wu DeferFeatureUpdatesPeriodInDays 60
    Zet $wu ExcludeWUDriversInQualityUpdate ([int]($s[5] -ne 'ja'))
    Zet $wu SetDisablePauseUXAccess 1
    Zet $au NoAutoUpdate 0
    Zet $au UseWUServer 0
    $deadlines = 'SetComplianceDeadline', 'SetComplianceDeadlineForQU', 'SetComplianceDeadlineForFU', 'ConfigureDeadlineForQualityUpdates', 'ConfigureDeadlineGracePeriod', 'ConfigureDeadlineForFeatureUpdates', 'ConfigureDeadlineGracePeriodForFeatureUpdates'
    if ($server) {
        $dag, $uur = $s[6].Split('-')
        foreach ($n in $deadlines) { Zet $wu $n $null }
        Zet $au AUOptions 4
        Zet $au ScheduledInstallDay $dag
        Zet $au ScheduledInstallTime $uur
        Zet $au AlwaysAutoRebootAtScheduledTime 1
        Zet $au AlwaysAutoRebootAtScheduledTimeMinutes 15
    } else {
        Zet $wu SetActiveHours 1
        Zet $wu ActiveHoursStart $s[3]
        Zet $wu ActiveHoursEnd $s[4]
        foreach ($n in 'SetComplianceDeadline', 'SetComplianceDeadlineForQU', 'SetComplianceDeadlineForFU') { Zet $wu $n 1 }
        Zet $wu ConfigureDeadlineForQualityUpdates $s[1]
        Zet $wu ConfigureDeadlineGracePeriod $s[2]
        Zet $wu ConfigureDeadlineForFeatureUpdates 14
        Zet $wu ConfigureDeadlineGracePeriodForFeatureUpdates $s[2]
        foreach ($n in 'AUOptions', 'ScheduledInstallDay', 'ScheduledInstallTime', 'AlwaysAutoRebootAtScheduledTime', 'AlwaysAutoRebootAtScheduledTimeMinutes') { Zet $au $n $null }
    }
    $d = Get-Service wuauserv
    if ($d.StartType -eq 'Disabled') { Set-Service wuauserv -StartupType Manual }
    # controleren of het er echt staat
    if ((Lees $au 'NoAutoUpdate') -ne 0 -or (Lees $wu 'DeferQualityUpdatesPeriodInDays') -ne $q) { Write-Output 'FOUT: Windows heeft de instellingen niet overgenomen.'; exit 1 }
    $uso = "$env:SystemRoot\System32\UsoClient.exe"
    if (Test-Path $uso) { Start-Process $uso -ArgumentList 'StartScan' -WindowStyle Hidden }
    Write-Output "BUILD=$($cv.CurrentBuildNumber).$($cv.UBR)"
    Write-Output "INGESTELD=$($s -join ';')"
    Write-Output 'KLAAR'
    exit 0
} catch {
    Write-Output "FOUT: $($_.Exception.Message)"
    exit 1
}
