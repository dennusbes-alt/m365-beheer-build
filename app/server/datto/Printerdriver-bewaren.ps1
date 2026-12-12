<#
Datto RMM-component "Printerdriver bewaren" (PowerShell, draait als SYSTEM op een werkplek). Pakt het driverpakket van een printer
op deze computer in (de map in de Windows-driveropslag) en uploadt het als zip naar de SharePoint van Justdata, zodat de app die
driver later op andere computers kan zetten, ook als deze computer uit staat of weg is (gestart vanuit de app na het uitlezen).

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printerdriver bewaren", dit script plakken.
Variabelen (String): Driver = naam van de printerdriver, UploadUrl = upload-sessie van Microsoft Graph (vult de app; tijdelijk,
geen sleutels of wachtwoorden). Alleen lezen op deze computer. Uitvoer: OK <grootte> of FOUT <reden>.
#>
$ErrorActionPreference = 'Stop'
$naam = ([string]$env:Driver).Trim()
$url = ([string]$env:UploadUrl).Trim()
if (-not $naam -or $url -notmatch '^https://') { Write-Output 'FOUT de variabelen Driver en UploadUrl zijn nodig'; exit 1 }
$map = Join-Path $env:TEMP ('jd-drv-' + [guid]::NewGuid().ToString('N'))
try {
    $d = Get-PrinterDriver -Name $naam -ErrorAction Stop | Select-Object -First 1
    $inf = [string]$d.InfPath
    if (-not $inf -or -not (Test-Path $inf)) { throw "geen driverpakket gevonden voor '$naam' (InfPath leeg)" }
    $bron = Split-Path $inf -Parent
    New-Item -ItemType Directory -Path (Join-Path $map 'pakket') -Force | Out-Null
    Copy-Item -Path (Join-Path $bron '*') -Destination (Join-Path $map 'pakket') -Recurse -Force
    $zip = Join-Path $map 'driver.zip'
    Compress-Archive -Path (Join-Path $map 'pakket\*') -DestinationPath $zip -Force
    $bytes = [IO.File]::ReadAllBytes($zip)
    $totaal = $bytes.Length
    if ($totaal -gt 250MB) { throw "driverpakket te groot ($([math]::Round($totaal / 1MB)) MB)" }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $stuk = 5242880   # 5 MB (veelvoud van 320 kB, eis van Microsoft)
    for ($start = 0; $start -lt $totaal; $start += $stuk) {
        $eind = [math]::Min($start + $stuk, $totaal) - 1
        $deel = New-Object byte[] ($eind - $start + 1)
        [Array]::Copy($bytes, $start, $deel, 0, $deel.Length)
        Invoke-WebRequest -Method Put -Uri $url -Body $deel -ContentType 'application/octet-stream' -Headers @{ 'Content-Range' = "bytes $start-$eind/$totaal" } -UseBasicParsing | Out-Null
    }
    Write-Output ("OK {0} bewaard ({1} kB, versie {2}, pakket {3})" -f $naam, [math]::Round($totaal / 1KB), [string]$d.DriverVersion, (Split-Path $bron -Leaf))
} catch {
    Write-Output "FOUT $($_.Exception.Message)"
} finally {
    Remove-Item $map -Recurse -Force -ErrorAction SilentlyContinue
}
