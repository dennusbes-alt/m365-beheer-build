<#
Datto RMM-component "Printers inventaris" (PowerShell, draait als SYSTEM op een werkplek). ALLEEN LEZEN.
Leest de printers van deze computer uit: printers voor de hele computer (netwerk/IP, USB, gedeeld) en de printers van de
gebruikers die nu zijn aangemeld (verbindingen met een printserver staan per gebruiker in het register).
Gestart vanuit de app (Microsoft 365 > Printers > Bij de computers > Computers uitlezen).

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printers inventaris", dit script plakken.
Geen variabelen. Uitvoer: regels "PINV|{json}" per printer, "PCMP|{json}" met de computer, en "KLAAR".
#>
$ErrorActionPreference = 'SilentlyContinue'
$overslaan = 'Microsoft Print to PDF|Microsoft XPS Document Writer|OneNote|Fax|Send To OneNote|Adobe PDF|PDF24|Snagit|CutePDF|PDFCreator'

function Uit($soort, $obj) { Write-Output ("{0}|{1}" -f $soort, ($obj | ConvertTo-Json -Compress -Depth 4)) }

$drivers = @{}
foreach ($d in Get-PrinterDriver) {
    $v = ''
    try { $v = ([version]::new(($d.DriverVersion -shr 48) -band 0xffff, ($d.DriverVersion -shr 32) -band 0xffff, ($d.DriverVersion -shr 16) -band 0xffff, $d.DriverVersion -band 0xffff)).ToString() } catch {}
    $drivers[$d.Name] = @{ version = $v; manufacturer = [string]$d.Manufacturer; inf = [string]$d.InfPath; type = [string]$d.MajorVersion }
}
$poorten = @{}
foreach ($p in Get-PrinterPort) { $poorten[$p.Name] = $p }
$standaard = (Get-CimInstance Win32_Printer | Where-Object { $_.Default } | Select-Object -First 1).Name

foreach ($p in Get-Printer) {
    if ($p.Name -match $overslaan) { continue }
    $poort = $poorten[$p.PortName]
    $ip = ''
    if ($poort -and $poort.PrinterHostAddress) { $ip = [string]$poort.PrinterHostAddress }
    elseif ($p.PortName -match '^(IP_)?(\d{1,3}(\.\d{1,3}){3})') { $ip = $Matches[2] }
    $soort = if ($p.Type -eq 'Connection' -or $p.Name -like '\\*') { 'share' } elseif ($ip) { 'ip' } elseif ($p.PortName -match '^WSD') { 'wsd' } elseif ($p.PortName -match '^USB|^DOT4|^LPT') { 'usb' } else { 'overig' }
    $dr = $drivers[$p.DriverName]
    Uit 'PINV' ([ordered]@{
        name = [string]$p.Name; kind = $soort; ip = $ip; port = [string]$p.PortName
        path = $(if ($soort -eq 'share') { [string]$p.Name } else { '' })
        driver = [string]$p.DriverName; driverVersion = [string]$dr.version; manufacturer = [string]$dr.manufacturer; inf = [string]$dr.inf
        shared = [bool]$p.Shared; location = [string]$p.Location; default = ($p.Name -eq $standaard); scope = 'computer'; user = ''
    })
}

# per gebruiker: verbindingen met een printserver (alleen geladen profielen = aangemelde gebruikers)
foreach ($k in Get-ChildItem 'Registry::HKEY_USERS' | Where-Object { $_.PSChildName -match '^S-1-5-21-[\d-]+$' }) {
    $naam = ''
    try { $naam = (New-Object System.Security.Principal.SecurityIdentifier($k.PSChildName)).Translate([System.Security.Principal.NTAccount]).Value } catch {}
    $std = ''
    try { $std = ((Get-ItemProperty "Registry::HKEY_USERS\$($k.PSChildName)\Software\Microsoft\Windows NT\CurrentVersion\Windows").Device -split ',')[0] } catch {}
    foreach ($c in Get-ChildItem "Registry::HKEY_USERS\$($k.PSChildName)\Printers\Connections") {
        $pad = ($c.PSChildName -replace ',', '\')
        $dn = ''
        try { $dn = (Get-ItemProperty $c.PSPath).'Driver' } catch {}
        Uit 'PINV' ([ordered]@{
            name = $pad; kind = 'share'; ip = ''; port = ''; path = $pad; driver = [string]$dn; driverVersion = ''; manufacturer = ''; inf = ''
            shared = $false; location = ''; default = ($std -eq $pad); scope = 'user'; user = $naam
        })
    }
}

$os = Get-CimInstance Win32_OperatingSystem
$gebruiker = (Get-CimInstance Win32_ComputerSystem).UserName
Uit 'PCMP' ([ordered]@{ host = $env:COMPUTERNAME; os = [string]$os.Caption; build = [string]$os.BuildNumber; user = [string]$gebruiker; installed = [string]$os.InstallDate })
Write-Output 'KLAAR'
