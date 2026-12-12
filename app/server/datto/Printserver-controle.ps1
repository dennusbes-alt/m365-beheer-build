<#
Datto RMM-component "Printserver controle" (PowerShell, draait als SYSTEM op de printserver). Alleen lezen: er wordt niets gewijzigd.
De app (Microsoft 365 > Printers) leest de uitvoer en toont per printer de status, wat er mis is en hoe het op te lossen.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printserver controle", dit script plakken.
Geen variabelen. Uitvoer: een regel per onderdeel, telkens een voorvoegsel met JSON erachter:
  PSRV|{...}   de server: spooler, Universal Print-connector, schijfruimte, bestanden in de spoolmap
  PPRN|{...}   per printer: naam, share, driver, poort, IP, bereikbaar (ping en poort 9100/515/631), status, taken
  PJOB|{...}   per afdruktaak die fout staat of langer dan 10 minuten wacht
  PEVT|{...}   fouten en waarschuwingen uit het logboek PrintService (laatste 24 uur, max. 40)
#>
$ErrorActionPreference = 'Continue'
function Uit($soort, $obj) { Write-Output ($soort + '|' + ($obj | ConvertTo-Json -Compress -Depth 4)) }

# ---- server
$spooler = Get-Service -Name Spooler -ErrorAction SilentlyContinue
$con = Get-Service -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like '*Print Connector*' -or $_.Name -like '*PrintConnector*' } | Select-Object -First 1
$spool = Join-Path $env:SystemRoot 'System32\spool\PRINTERS'
$spoolN = 0; $spoolOud = 0
try {
    $bestanden = Get-ChildItem -Path $spool -File -ErrorAction Stop
    $spoolN = @($bestanden).Count
    $spoolOud = @($bestanden | Where-Object { $_.LastWriteTime -lt (Get-Date).AddMinutes(-30) }).Count
} catch {}
$schijf = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($env:SystemDrive)'" -ErrorAction SilentlyContinue
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
Uit 'PSRV' ([ordered]@{
    host = $env:COMPUTERNAME
    spooler = if ($spooler) { [string]$spooler.Status } else { 'Ontbreekt' }
    spoolerStart = if ($spooler) { [string]$spooler.StartType } else { '' }
    connector = if ($con) { [string]$con.Status } else { '' }
    connectorName = if ($con) { $con.DisplayName } else { '' }
    spoolFiles = $spoolN
    spoolOld = $spoolOud
    diskFreeGb = if ($schijf) { [math]::Round($schijf.FreeSpace / 1GB, 1) } else { $null }
    uptimeH = if ($os) { [math]::Round(((Get-Date) - $os.LastBootUpTime).TotalHours, 1) } else { $null }
    os = if ($os) { $os.Caption } else { '' }
})

# ---- printers
$poorten = @{}
foreach ($p in (Get-PrinterPort -ErrorAction SilentlyContinue)) { $poorten[$p.Name] = $p }
$drivers = @{}
foreach ($d in (Get-PrinterDriver -ErrorAction SilentlyContinue)) { $drivers[$d.Name] = $d }
$gezien = @{}
foreach ($pr in (Get-Printer -ErrorAction SilentlyContinue)) {
    if ($pr.Name -match '^(Microsoft (Print to PDF|XPS Document Writer)|Fax|OneNote|Send To OneNote)') { continue }
    $poort = $poorten[$pr.PortName]
    $ip = ''
    if ($poort) { $ip = [string]($poort.PrinterHostAddress) }
    if (-not $ip -and $pr.PortName -match '^(IP_)?(\d{1,3}(\.\d{1,3}){3})') { $ip = $Matches[2] }
    $ping = $null; $tcp = $null; $tcpPoort = $null
    if ($ip -and -not $gezien.ContainsKey($ip)) {
        $ping = Test-Connection -ComputerName $ip -Count 1 -Quiet -ErrorAction SilentlyContinue
        foreach ($nr in @(9100, 515, 631)) {
            try {
                $c = New-Object Net.Sockets.TcpClient
                $a = $c.BeginConnect($ip, $nr, $null, $null)
                if ($a.AsyncWaitHandle.WaitOne(1500) -and $c.Connected) { $tcp = $true; $tcpPoort = $nr; $c.Close(); break }
                $c.Close()
            } catch {}
        }
        if ($tcp -ne $true) { $tcp = $false }
        $gezien[$ip] = @($ping, $tcp, $tcpPoort)
    } elseif ($ip) { $ping, $tcp, $tcpPoort = $gezien[$ip] }
    $taken = @(Get-PrintJob -PrinterName $pr.Name -ErrorAction SilentlyContinue)
    $fout = 0
    foreach ($j in $taken) {
        $oud = ((Get-Date) - $j.SubmittedTime).TotalMinutes
        $st = [string]$j.JobStatus
        if ($st -match 'Error|Blocked|Offline|PaperOut|UserIntervention|Deleting' -or $oud -gt 10) {
            $fout++
            Uit 'PJOB' ([ordered]@{ printer = $pr.Name; id = $j.Id; document = [string]$j.DocumentName; user = [string]$j.UserName; status = $st
                minutes = [math]::Round($oud); pages = $j.TotalPages; size = $j.Size })
        }
    }
    $drv = $drivers[$pr.DriverName]
    Uit 'PPRN' ([ordered]@{
        name = $pr.Name; share = [string]$pr.ShareName; shared = [bool]$pr.Shared; published = [bool]$pr.Published
        driver = [string]$pr.DriverName; driverVersion = if ($drv) { [string]$drv.DriverVersion } else { '' }; driverType = if ($drv -and $drv.MajorVersion -eq 4) { 'v4' } else { 'v3' }
        port = [string]$pr.PortName; ip = $ip; ping = $ping; tcp = $tcp; tcpPort = $tcpPoort
        status = [string]$pr.PrinterStatus; location = [string]$pr.Location; comment = [string]$pr.Comment
        jobs = $taken.Count; jobsProblem = $fout
    })
}

# ---- logboek
try {
    $ev = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-PrintService/Admin'; Level = 1, 2, 3; StartTime = (Get-Date).AddHours(-24) } -MaxEvents 40 -ErrorAction Stop
    foreach ($e in $ev) {
        Uit 'PEVT' ([ordered]@{ time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm'); id = $e.Id; level = [string]$e.LevelDisplayName
            message = ([string]$e.Message -replace '\s+', ' ').Substring(0, [math]::Min(300, ([string]$e.Message -replace '\s+', ' ').Length)) })
    }
} catch {}
Write-Output 'KLAAR'
