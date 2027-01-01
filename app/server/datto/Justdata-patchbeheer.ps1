<#
Datto RMM-component "Justdata Patchbeheer" (PowerShell, draait als SYSTEM).
Vraagt Windows Update op de computer zelf wat er mist, wat er de laatste tijd is geinstalleerd of mislukt, en of er een herstart wacht.
Mode:
  controle     alleen kijken, er verandert niets (servers elke dag, computers buiten Intune elke week, en bij Nu controleren)
  installeren  ALLEEN OP SERVERS: ontbrekende beveiligingsupdates installeren; herstart op het tijdstip in When, of geen herstart
  terugdraaien de update in Update (KB-nummer) verwijderen en tegenhouden, zodat Windows hem niet opnieuw installeert
  vrijgeven    een tegengehouden update weer toelaten
  herstart     herstart plannen op het tijdstip in When
  annuleer     een geplande herstart intrekken

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Justdata Patchbeheer",
dit script plakken, timeout 10800 seconden en deze variabelen (type String) toevoegen:
  Mode   standaardwaarde: controle
  When   standaardwaarde: nee        nee, of een tijdstip als 2027-01-31T22:00
  Update standaardwaarde: nee        nee, of een KB-nummer als KB5135566
Uitvoer: een regel "PATCHC|<base64 van gzip van json>" en "KLAAR" (of "FOUT: ...").
#>
$ErrorActionPreference = 'SilentlyContinue'

function Dag($d) { if ($d) { ([datetime]$d).ToString('yyyy-MM-dd') } else { '' } }
function Tijd($d) { if ($d -and ([datetime]$d).Year -gt 2000) { ([datetime]$d).ToString('yyyy-MM-dd HH:mm') } else { '' } }
function Kort([string]$t, [int]$n) { $t = ($t -replace '\s+', ' ').Trim(); if ($t.Length -gt $n) { $t.Substring(0, $n) } else { $t } }
function Kb([string]$t) { if ($t -match 'KB(\d{6,8})') { $Matches[1] } else { '' } }
$uitslag = 0

$soort = "$env:Mode".Trim().ToLower()
if (-not $soort) { $soort = 'controle' }
if ($soort -ne 'controle') {
    if ($soort -eq 'installeren' -and (Get-CimInstance Win32_OperatingSystem).ProductType -eq 1) { Write-Output 'FOUT: dit is geen server. Installeren gaat hier via het gewone patchbeheer.'; exit 1 }
    $kbNr = if ("$env:Update".Trim() -match '^(KB)?(\d{6,8})$') { $Matches[2] } else { '' }
    $taak = "Justdata update tegenhouden KB$kbNr"
    $moment = $null
    if ("$env:When".Trim() -match '^\d{4}-\d\d-\d\dT\d\d:\d\d$') { $moment = [datetime]::ParseExact("$env:When".Trim(), 'yyyy-MM-ddTHH:mm', [Globalization.CultureInfo]::InvariantCulture) }
    function Plan-Herstart {
        if (-not $moment) { Write-Output 'HERSTART=nee'; return }
        $sec = [int]($moment - (Get-Date)).TotalSeconds
        if ($sec -lt 60) { Write-Output 'HERSTART=voorbij'; return }   # nooit onverwacht herstarten als het installeren uitliep
        $ErrorActionPreference = 'Continue'   # native programma: een melding op stderr mag het script niet stoppen
        & "$env:SystemRoot\System32\shutdown.exe" /r /t $sec /c "Geplande herstart voor Windows-updates (Justdata) op $($moment.ToString('dd-MM-yyyy HH:mm')). Sla je werk op tijd op." 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { Write-Output "HERSTART=$($moment.ToString('yyyy-MM-ddTHH:mm'))" }
        elseif ($LASTEXITCODE -eq 1190) { Write-Output 'HERSTART=al' }
        else { Write-Output "FOUT: de herstart kon niet worden gepland (code $LASTEXITCODE)."; $script:uitslag = 1 }
    }
    if ($soort -eq 'annuleer') {
        & "$env:SystemRoot\System32\shutdown.exe" /a 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { Write-Output 'INGETROKKEN' } else { Write-Output 'FOUT: er stond geen herstart gepland.'; $uitslag = 1 }
    } elseif ($soort -eq 'herstart') { Plan-Herstart }
    elseif ($soort -in 'terugdraaien', 'vrijgeven' -and -not $kbNr) { Write-Output 'FOUT: er is geen geldig KB-nummer meegegeven.'; exit 1 }
    elseif ($soort -eq 'vrijgeven') {
        Unregister-ScheduledTask -TaskName $taak -Confirm:$false
        $aantal = 0
        foreach ($u in (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher().Search('IsInstalled=0 and IsHidden=1').Updates) {
            if (@($u.KBArticleIDs) -contains $kbNr) { $u.IsHidden = $false; $aantal++ }
        }
        Write-Output "VRIJ=$aantal"
    }
    elseif ($soort -eq 'terugdraaien') {
        # bij welk pakket hoort dit KB-nummer? Dat staat in de installatiemap van het pakket. wusa kan de maandelijkse updates niet verwijderen, dism wel
        $pakketten = @(Get-ChildItem 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\Packages' |
            Where-Object { $_.PSChildName -match '^Package_for_' -and $_.PSChildName -notmatch 'ServicingStack' -and $_.GetValue('CurrentState') -eq 112 -and
                           ("$($_.PSChildName) $($_.GetValue('InstallLocation'))" -match "KB$kbNr(\D|$)") } | ForEach-Object { $_.PSChildName })
        $weg = 0
        foreach ($naam in $pakketten) {
            & "$env:SystemRoot\System32\dism.exe" /Online /Remove-Package "/PackageName:$naam" /Quiet /NoRestart 2>&1 | Out-Null
            $code = $LASTEXITCODE
            if ($code -in 0, 3010) { $weg++ }
            elseif ($code -eq -2146498523) { Write-Output 'FOUT: Windows staat niet toe dat deze update wordt verwijderd (vaste update).'; $uitslag = 1 }
            else { Write-Output ('FOUT: verwijderen lukte niet (code 0x{0:X8}).' -f $code); $uitslag = 1 }
        }
        Write-Output "TERUG=$weg/$($pakketten.Count)"
        if (-not $uitslag) {
            # tegenhouden: nu al als Windows hem aanbiedt, en anders direct na de herstart (dan pas ziet Windows hem weer als ontbrekend)
            $blok = @"
`$n = 0
for (`$i = 0; `$i -lt 10 -and -not `$n; `$i++) {
  foreach (`$u in (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher().Search('IsInstalled=0').Updates) { if (@(`$u.KBArticleIDs) -contains '$kbNr') { if (-not `$u.IsHidden) { `$u.IsHidden = `$true }; `$n++ } }
  if (-not `$n -and $weg) { Start-Sleep -Seconds 60 } else { break }
}
if (`$n) { Unregister-ScheduledTask -TaskName '$taak' -Confirm:`$false }
"@
            if ($weg) {
                $start = New-ScheduledTaskTrigger -AtStartup
                $start.EndBoundary = (Get-Date).AddDays(35).ToString('s')
                $doe = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand ' + [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($blok)))
                $wie = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -RunLevel Highest
                $hoe = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -DeleteExpiredTaskAfter (New-TimeSpan -Days 1)
                if (Register-ScheduledTask -TaskName $taak -Trigger $start -Action $doe -Principal $wie -Settings $hoe -Force) { Write-Output 'TEGEN=straks' }
                else { Write-Output 'FOUT: de update is verwijderd, maar het tegenhouden kon niet worden klaargezet.'; $uitslag = 1 }
                Plan-Herstart
            } else {
                & ([scriptblock]::Create($blok))
                Write-Output $(if ($n) { 'TEGEN=ja' } else { 'TEGEN=nietnodig' })
            }
        }
    }
    elseif ($soort -eq 'installeren') {
        try {
            $ErrorActionPreference = 'Stop'
            if ((Get-PSDrive $env:SystemDrive.TrimEnd(':')).Free -lt 5GB) { throw 'Minder dan 5 GB vrij op de systeemschijf. Maak eerst ruimte.' }
            if ((Get-Service wuauserv).StartType -eq 'Disabled') { Set-Service wuauserv -StartupType Manual }
            $s = New-Object -ComObject Microsoft.Update.Session
            $s.ClientApplicationID = 'Justdata beheer'
            $zetten = $s.CreateUpdateInstaller()
            if ($zetten.IsBusy) { throw 'Er loopt al een installatie van updates op deze server. Probeer het later opnieuw.' }
            # beveiligingsupdates en essentiele updates; nooit voorlopige (preview) updates, stuurprogramma's of nieuwe Windows-versies
            $goedSoort = '0fa1201d-4330-4fa8-8ae9-b877473b6441', 'e6cf1350-c01b-414d-a61f-263d14d133b4'
            $lijst = New-Object -ComObject Microsoft.Update.UpdateColl
            foreach ($u in $s.CreateUpdateSearcher().Search("IsInstalled=0 and IsHidden=0 and Type='Software'").Updates) {
                $raak = $false
                foreach ($c in $u.Categories) { if ($goedSoort -contains "$($c.CategoryID)") { $raak = $true } }
                if (-not $raak -or $u.Title -match 'Preview|Voorbeeld' -or $u.InstallationBehavior.CanRequestUserInput) { continue }
                if (-not $u.EulaAccepted) { $u.AcceptEula() }
                [void]$lijst.Add($u)
            }
            if ($lijst.Count -eq 0) { Write-Output 'INSTALLATIE=0/0' }
            else {
                $haal = $s.CreateUpdateDownloader(); $haal.Updates = $lijst; [void]$haal.Download()
                $klaar = New-Object -ComObject Microsoft.Update.UpdateColl
                foreach ($u in $lijst) { if ($u.IsDownloaded) { [void]$klaar.Add($u) } }
                if ($klaar.Count -eq 0) { throw 'Het downloaden van de updates is mislukt.' }
                $zetten.Updates = $klaar
                $res = $zetten.Install()
                $ok = 0
                for ($i = 0; $i -lt $klaar.Count; $i++) { if ($res.GetUpdateResult($i).ResultCode -in 2, 3) { $ok++ } }
                Write-Output "INSTALLATIE=$ok/$($lijst.Count)"
                if ($ok -lt $lijst.Count) { $uitslag = 1 }
                if ($res.RebootRequired) { Plan-Herstart } else { Write-Output 'HERSTART=nietnodig' }
            }
        } catch { Write-Output "FOUT: $($_.Exception.Message -replace '\s+', ' ')"; $uitslag = 1 }
        $ErrorActionPreference = 'SilentlyContinue'
    } else { Write-Output 'FOUT: onbekende opdracht.'; exit 1 }
}

$virus = 'KB2267602|KB4052623|Security Intelligence|beveiligingsinformatie|Definition Update|definitie-update'

$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$os = Get-CimInstance Win32_OperatingSystem
$schijf = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'"
$r = [ordered]@{
    v = 1; build = "$($cv.CurrentBuildNumber).$($cv.UBR)"; os = Kort $os.Caption 60; server = $os.ProductType -ne 1; dc = $os.ProductType -eq 2
    boot = Tijd $os.LastBootUpTime; free = [math]::Round($schijf.FreeSpace / 1GB, 1); now = Tijd (Get-Date)
}
$r.reboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
            (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')

# welke instellingen gelden er nu
$wu = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$au = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'
$r.au = [ordered]@{ off = $au.NoAutoUpdate -eq 1; opt = $au.AUOptions; day = $au.ScheduledInstallDay; hour = $au.ScheduledInstallTime; wsus = $(if ($au.UseWUServer -eq 1) { Kort $wu.WUServer 80 } else { '' }) }
$r.dienst = [string](Get-Service wuauserv).StartType
$res = (New-Object -ComObject Microsoft.Update.AutoUpdate).Results
$r.scan = Tijd $res.LastSearchSuccessDate

# wat is er geinstalleerd of mislukt (antivirusdefinities tellen niet mee)
$sessie = New-Object -ComObject Microsoft.Update.Session
$zoek = $sessie.CreateUpdateSearcher()
$goed = @(); $mis = @(); $gehad = @{}
$n = $zoek.GetTotalHistoryCount()
if ($n -gt 0) {
    foreach ($h in $zoek.QueryHistory(0, [Math]::Min($n, 250))) {
        if ($h.Operation -ne 1 -or "$($h.Title)" -match $virus -or -not $h.Title) { continue }
        $kb = Kb $h.Title
        $sleutel = if ($kb) { $kb } else { "$($h.Title)" }
        if ($gehad[$sleutel]) { continue }          # alleen de laatste keer telt
        $gehad[$sleutel] = 1
        $regel = (Dag $h.Date), $kb, (Kort $h.Title 90) -join "`t"
        if ($h.ResultCode -in 2, 3) { $goed += $regel }
        elseif ($h.ResultCode -in 4, 5) { $mis += "$regel`t" + ('0x{0:X8}' -f $h.HResult) }
    }
}
# updates die Windows zelf bijhoudt (staan na een upgrade niet meer in de geschiedenis)
foreach ($q in Get-HotFix | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 12) {
    $kb = "$($q.HotFixID)" -replace '\D', ''
    if ($kb -and -not ($goed | Where-Object { $_.Contains("`t$kb`t") })) { $goed += (Dag $q.InstalledOn), $kb, "$($q.Description) (KB$kb)" -join "`t" }
}
$r.done = @($goed | Sort-Object -Descending | Select-Object -First 12 | ForEach-Object { [string]$_ })
$r.failed = @($mis | Sort-Object -Descending | Select-Object -First 5 | ForEach-Object { [string]$_ })

# wat mist er nu volgens Windows Update
$ErrorActionPreference = 'Stop'
try {
    $gevonden = $zoek.Search('IsInstalled=0').Updates
    $mist = @(); $dicht = @()
    foreach ($u in $gevonden) {
        if ("$($u.Title)" -match $virus) { continue }
        $kb = @($u.KBArticleIDs)[0]
        if ($u.IsHidden) { if ($kb) { $dicht += "$kb" }; continue }
        $soort = @(foreach ($c in $u.Categories) { "$($c.CategoryID)" })
        $groep = if ($u.Type -eq 2) { 'driver' } elseif ($soort -contains '0fa1201d-4330-4fa8-8ae9-b877473b6441' -or $u.MsrcSeverity) { 'security' } elseif ($soort -contains '3689bdc8-b205-4af4-8d4a-a63924c5e9d5') { 'upgrade' } else { 'other' }
        $volg = @{ security = 0; other = 1; upgrade = 2; driver = 3 }[$groep]
        $mist += "$volg`t$kb", (Kort $u.Title 100), $groep, (Dag $u.LastDeploymentChangeTime), ([int][bool]$u.IsDownloaded) -join "`t"
    }
    $r.n = $mist.Count
    $r.hidden = @($dicht | Select-Object -Unique -First 10)
    $r.missing = @($mist | Sort-Object | Select-Object -First 15 | ForEach-Object { ([string]$_).Substring(2) })
} catch {
    $r.fout = Kort $_.Exception.Message 160
}

$json = $r | ConvertTo-Json -Compress -Depth 5
$geheugen = New-Object IO.MemoryStream
$zip = New-Object IO.Compression.GZipStream($geheugen, [IO.Compression.CompressionMode]::Compress)
$bytes = [Text.Encoding]::UTF8.GetBytes($json)
$zip.Write($bytes, 0, $bytes.Length)
$zip.Close()
Write-Output "BUILD=$($r.build)"
Write-Output ('PATCHC|' + [Convert]::ToBase64String($geheugen.ToArray()))
Write-Output 'KLAAR'
exit $uitslag
