<#
Datto RMM-component "Windows-update forceren" (PowerShell, draait als SYSTEM op de computer zelf).
Installeert de beveiligingsupdates van Windows die nog ontbreken, rechtstreeks van Microsoft, en plant daarna een herstart
als dat nodig is. De gebruiker krijgt daar een melding van. Servers worden altijd overgeslagen.
Uitstel van updates (Windows Update-beleid van Datto) staat alleen tijdens het zoeken even op 0 en wordt daarna teruggezet.
Is Datto-patchbeheer of Windows zelf al aan het installeren, dan wacht het script daar maximaal een uur op.

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Windows-update forceren",
dit script plakken en deze variabele (type String) toevoegen:
  RebootHours   (standaardwaarde: 24)   na hoeveel uur de herstart verplicht is: 0, 24 of 48 (0 = na 15 minuten)
Zet de maximale looptijd (timeout) van het component op 3 uur: downloaden en installeren kan lang duren.
#>
$ErrorActionPreference = 'Stop'
function Toon-Build {
    $k = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    Write-Output "BUILD=$($k.CurrentBuildNumber).$($k.UBR)"
}
function Plan-Herstart([int]$uren) {
    $sec = if ($uren -le 0) { 900 } else { $uren * 3600 }
    $wanneer = (Get-Date).AddSeconds($sec).ToString('dd-MM-yyyy HH:mm')
    $tekst = "Er is een belangrijke beveiligingsupdate geinstalleerd. Sla je werk op en start de computer opnieuw. Uiterlijk $wanneer gebeurt dit vanzelf. Justdata"
    # native programma: een melding op stderr mag het script niet stoppen
    $ErrorActionPreference = 'Continue'
    & "$env:SystemRoot\System32\shutdown.exe" /r /t $sec /c $tekst 2>&1 | Out-Null
    $code = $LASTEXITCODE
    if ($code -eq 0) { Write-Output "Herstart gepland op $wanneer." }
    elseif ($code -eq 1190) { Write-Output 'Er stond al een herstart gepland.' }
    else { Write-Output "FOUT: de herstart kon niet worden gepland (code $code)."; return }
    Write-Output 'HERSTART=ja'
}

$wu = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$uitstel = @{}
function Uitstel-Opzij {
    # alleen waarden die er al staan; wat er niet is, wordt ook niet gemaakt
    $nu = Get-ItemProperty $wu -ErrorAction SilentlyContinue
    if (-not $nu) { return }
    foreach ($n in 'DeferQualityUpdates', 'DeferQualityUpdatesPeriodInDays') {
        if ($null -ne $nu.$n -and [int]$nu.$n -ne 0) { $script:uitstel[$n] = [int]$nu.$n; Set-ItemProperty $wu -Name $n -Value 0 }
    }
    if ($script:uitstel.Count) { Write-Output "Uitstel van updates tijdelijk opzij gezet ($($nu.DeferQualityUpdatesPeriodInDays) dagen)." }
}
function Uitstel-Terug {
    foreach ($n in @($script:uitstel.Keys)) { Set-ItemProperty $wu -Name $n -Value $script:uitstel[$n] }
    $script:uitstel = @{}
}

$uren = 24
if ("$env:RebootHours".Trim() -match '^\d+$') { $uren = [Math]::Min([int]"$env:RebootHours".Trim(), 48) }
try {
    if ((Get-CimInstance Win32_OperatingSystem).ProductType -ne 1) { Write-Output 'FOUT: dit is een server. Plan de update zelf in.'; exit 1 }
    Toon-Build
    foreach ($s in 'wuauserv', 'bits') {
        $d = Get-Service $s -ErrorAction SilentlyContinue
        if ($d -and $d.StartType -eq 'Disabled') { Set-Service $s -StartupType Manual }
    }
    $sessie = New-Object -ComObject Microsoft.Update.Session
    $sessie.ClientApplicationID = 'Justdata beheer'
    $zoeker = $sessie.CreateUpdateSearcher()
    $zoeker.ServerSelection = 2     # rechtstreeks bij Windows Update, niet via een eigen updateserver (WSUS)
    $zetten = $sessie.CreateUpdateInstaller()
    $tot = (Get-Date).AddMinutes(60)
    while ($zetten.IsBusy -and (Get-Date) -lt $tot) { Start-Sleep -Seconds 30 }
    if ($zetten.IsBusy) { Write-Output 'FOUT: er loopt al een installatie van updates op deze computer (Datto-patchbeheer of Windows zelf). Probeer het later opnieuw.'; exit 1 }
    Uitstel-Opzij
    try { $gevonden = $zoeker.Search("IsInstalled=0 and IsHidden=0 and Type='Software'").Updates }
    finally { Uitstel-Terug }

    # Beveiligingsupdates en essentiele updates; nooit voorlopige (preview) updates of nieuwe Windows-versies
    $soorten = '0fa1201d-4330-4fa8-8ae9-b877473b6441', 'e6cf1350-c01b-414d-a61f-263d14d133b4'
    $lijst = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($u in $gevonden) {
        $cat = @($u.Categories | ForEach-Object { "$($_.CategoryID)".ToLower() })
        $raak = @($cat | Where-Object { $soorten -contains $_ }).Count -gt 0
        if (-not $raak -or $u.Title -match 'Preview|Voorbeeld') { continue }
        if (-not $u.EulaAccepted) { $u.AcceptEula() }
        Write-Output "Gevonden: $($u.Title)"
        [void]$lijst.Add($u)
    }
    if ($lijst.Count -eq 0) {
        if ((New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired) {
            Write-Output 'De updates staan er al op; alleen de herstart ontbreekt nog.'
            Plan-Herstart $uren
        } else { Write-Output 'GEEN-UPDATES: er zijn geen ontbrekende beveiligingsupdates gevonden.' }
        Write-Output 'KLAAR'
        exit 0
    }
    $ophalen = $sessie.CreateUpdateDownloader()
    $ophalen.Updates = $lijst
    $r = $ophalen.Download()
    if ($r.ResultCode -notin 2, 3) { Write-Output "FOUT: downloaden is niet gelukt (code $($r.ResultCode))."; exit 1 }

    $klaar = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($u in $lijst) { if ($u.IsDownloaded) { [void]$klaar.Add($u) } }
    if ($klaar.Count -eq 0) { Write-Output 'FOUT: geen enkele update is gedownload.'; exit 1 }
    $zetten.Updates = $klaar
    $r = $zetten.Install()
    $mis = 0
    for ($i = 0; $i -lt $klaar.Count; $i++) {
        $x = $r.GetUpdateResult($i)
        if ($x.ResultCode -in 2, 3) { Write-Output "Geinstalleerd: $($klaar.Item($i).Title)" }
        else { $mis++; Write-Output ("Niet gelukt (0x{0:X8}): {1}" -f $x.HResult, $klaar.Item($i).Title) }
    }
    Toon-Build
    if ($r.RebootRequired) { Plan-Herstart $uren }
    if ($mis -gt 0) { Write-Output "FOUT: $mis update(s) niet geinstalleerd."; exit 1 }
    Write-Output 'KLAAR'
    exit 0
} catch {
    Write-Output "FOUT: $($_.Exception.Message)"
    exit 1
}
