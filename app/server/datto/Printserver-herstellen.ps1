<#
Datto RMM-component "Printserver herstellen" (PowerShell, draait als SYSTEM op de printserver). Wordt gestart vanuit de app
(Microsoft 365 > Printers) na een klik op 'Oplossen'.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printserver herstellen", dit script plakken.
Variabelen (String): Actie en Printer.
  Actie = spooler     spooler stoppen, vastgelopen bestanden uit de spoolmap halen, spooler starten
          taken       afdruktaken van Printer (leeg = alle printers) die fout staan of langer dan 10 minuten wachten verwijderen
          alletaken   alle afdruktaken van Printer verwijderen
          connector   de Universal Print-connector herstarten
          hervatten   Printer hervatten (stond gepauzeerd)
Uitvoer: regels die beginnen met OK of FOUT.
#>
$ErrorActionPreference = 'Stop'
$actie = [string]$env:Actie
$printer = [string]$env:Printer
function Taken-Weg([bool]$alles) {
    $lijst = if ($printer) { Get-PrintJob -PrinterName $printer } else { Get-Printer | ForEach-Object { Get-PrintJob -PrinterName $_.Name -ErrorAction SilentlyContinue } }
    $n = 0
    foreach ($j in @($lijst)) {
        $oud = ((Get-Date) - $j.SubmittedTime).TotalMinutes
        if ($alles -or [string]$j.JobStatus -match 'Error|Blocked|Offline|PaperOut|UserIntervention|Deleting' -or $oud -gt 10) {
            try { Remove-PrintJob -InputObject $j; $n++ } catch { Write-Output "FOUT taak $($j.Id) op $($j.PrinterName): $($_.Exception.Message)" }
        }
    }
    Write-Output "OK $n afdruktaak/-taken verwijderd$(if ($printer) { " van $printer" })"
}
try {
    switch ($actie) {
        'spooler' {
            Stop-Service -Name Spooler -Force
            Start-Sleep -Seconds 2
            $map = Join-Path $env:SystemRoot 'System32\spool\PRINTERS'
            $n = @(Get-ChildItem -Path $map -File -ErrorAction SilentlyContinue).Count
            Get-ChildItem -Path $map -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
            Start-Service -Name Spooler
            Start-Sleep -Seconds 3
            Write-Output "OK spooler herstart, $n vastgelopen bestand(en) weggehaald; status: $((Get-Service Spooler).Status)"
        }
        'taken' { Taken-Weg $false }
        'alletaken' { if (-not $printer) { Write-Output 'FOUT kies een printer'; exit 1 }; Taken-Weg $true }
        'connector' {
            $s = Get-Service | Where-Object { $_.DisplayName -like '*Print Connector*' -or $_.Name -like '*PrintConnector*' } | Select-Object -First 1
            if (-not $s) { Write-Output 'FOUT de Universal Print-connector staat niet op deze server'; exit 1 }
            Restart-Service -InputObject $s -Force
            Start-Sleep -Seconds 3
            Write-Output "OK $($s.DisplayName) herstart; status: $((Get-Service -Name $s.Name).Status)"
        }
        'hervatten' {
            if (-not $printer) { Write-Output 'FOUT kies een printer'; exit 1 }
            $p = Get-CimInstance Win32_Printer -Filter ("Name='" + $printer.Replace("'", "''") + "'")
            if (-not $p) { Write-Output "FOUT printer $printer niet gevonden"; exit 1 }
            Invoke-CimMethod -InputObject $p -MethodName Resume | Out-Null
            Write-Output "OK $printer hervat"
        }
        default { Write-Output "FOUT onbekende actie '$actie'"; exit 1 }
    }
} catch {
    Write-Output "FOUT $($_.Exception.Message)"
    exit 1
}
