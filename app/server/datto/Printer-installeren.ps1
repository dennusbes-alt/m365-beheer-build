<#
Datto RMM-component "Printer installeren" (PowerShell, draait als SYSTEM op een werkplek). Zet een of meer printers op deze
computer voor iedereen die er inlogt, zoals ze op andere computers van dezelfde klant staan (gestart vanuit de app:
Microsoft 365 > Printers > Bij de computers > Op een computer zetten).

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printer installeren", dit script plakken.
Variabele (String): Printers = base64 van JSON [{name, kind: ip|wsd|ipp|share, ip, path, driver, driverUrl}] (vult de app).

v2.148: WSD/IPP-printers via hun adres; de driver van het merk uit het pakket (staat de exacte naam er niet in, dan het model dat
het best bij de printernaam past); met alleen de algemene Microsoft IPP-driver via IPP (http://adres:631/ipp/print).

Netwerkprinter (ip): driver al aanwezig > driver uit de Windows-driveropslag > downloadlink van de driver (zip met .inf, ingesteld
in de app) > anders FOUT met uitleg. Daarna de TCP/IP-poort en de printer.
Printserver (share): printui /ga (de driver komt dan van de printserver; de computer moet de server kunnen bereiken).
Uitvoer per printer: OK of FOUT.
#>
$ErrorActionPreference = 'Stop'
try {
    $lijst = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(([string]$env:Printers).Trim())) | ConvertFrom-Json
} catch { Write-Output "FOUT de variabele Printers is leeg of onleesbaar"; exit 1 }

$herstart = $false
foreach ($p in @($lijst)) {
    try {
        if ($p.kind -eq 'share') {
            $pad = [string]$p.path
            if ($pad -notmatch '^\\\\[^\\]+\\.+') { throw "geen geldig pad '$pad'" }
            $server = ($pad -split '\\')[2]
            if (-not (Test-Connection -ComputerName $server -Count 1 -Quiet)) { Write-Output "LET OP printserver $server reageert niet op ping vanaf $env:COMPUTERNAME" }
            Start-Process -FilePath rundll32.exe -ArgumentList "printui.dll,PrintUIEntry /ga /n`"$pad`" /q" -Wait -NoNewWindow
            $herstart = $true
            Write-Output "OK $pad toegevoegd (voor alle gebruikers, zichtbaar na opnieuw aanmelden)"
            continue
        }
        $naam = [string]$p.name; $ip = [string]$p.ip; $driver = [string]$p.driver
        if (-not $ip) { throw "geen IP-adres bekend voor '$naam'" }
        if (Get-Printer -Name $naam -ErrorAction SilentlyContinue) { Write-Output "OK $naam stond er al"; continue }
        if (-not (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) {
            try { Add-PrinterDriver -Name $driver -ErrorAction Stop } catch {
                if (-not $p.driverUrl) { throw "driver '$driver' staat niet op deze computer en er is geen downloadlink ingesteld (zet in de app bij deze driver de link naar het driverpakket (zip) van de fabrikant)" }
                $map = Join-Path $env:TEMP ("jd-driver-" + [guid]::NewGuid().ToString('N'))
                New-Item -ItemType Directory -Path $map | Out-Null
                $bestand = Join-Path $map 'driver.zip'
                [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                Invoke-WebRequest -Uri ([string]$p.driverUrl) -OutFile $bestand -UseBasicParsing
                Expand-Archive -Path $bestand -DestinationPath (Join-Path $map 'uit') -Force
                $infs = Get-ChildItem (Join-Path $map 'uit') -Recurse -Filter *.inf
                if (-not $infs) { throw "het driverpakket bevat geen .inf-bestand (alleen zip met .inf wordt ondersteund, geen setup.exe)" }
                foreach ($inf in $infs) { & pnputil.exe /add-driver $inf.FullName /install | Out-Null }
                try { Add-PrinterDriver -Name $driver -ErrorAction Stop } catch {
                    # exacte naam niet in het pakket: het model kiezen dat het best bij de printer past (namen uit de INF-bestanden)
                    $modellen = @($infs | ForEach-Object { Select-String -Path $_.FullName -Pattern '^\s*"([^"]+)"\s*=' -AllMatches } | ForEach-Object { $_.Matches.Groups[1].Value } | Sort-Object -Unique)
                    $woorden = @(("$naam $driver" -replace '\[[^\]]*\]', ' ') -split '[^A-Za-z0-9]+' | Where-Object { $_.Length -ge 2 })
                    $best = $modellen | Sort-Object { $m = $_; -(@($woorden | Where-Object { $m -match [regex]::Escape($_) }).Count) }, { $_.Length } | Select-Object -First 1
                    if (-not $best) { throw "het driverpakket bevat geen printermodel dat bij '$naam' past" }
                    Add-PrinterDriver -Name $best -ErrorAction Stop
                    Write-Output "LET OP driver '$driver' niet in het pakket; gekozen model: $best"
                    $driver = $best
                }
                Remove-Item $map -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        if ($driver -match 'IPP Class Driver' -and $p.kind -ne 'ip') {
            try {
                Add-Printer -Name $naam -IppURL "http://${ip}:631/ipp/print" -ErrorAction Stop
                Write-Output "OK $naam geinstalleerd via IPP ($ip, algemene Microsoft-driver; beter: de driver van het merk instellen in de app)"
                continue
            } catch { Write-Output "LET OP IPP lukte niet ($($_.Exception.Message)); via TCP/IP" }
        }
        $poort = "IP_$ip"
        if (-not (Get-PrinterPort -Name $poort -ErrorAction SilentlyContinue)) { Add-PrinterPort -Name $poort -PrinterHostAddress $ip }
        Add-Printer -Name $naam -DriverName $driver -PortName $poort
        $bereik = Test-Connection -ComputerName $ip -Count 1 -Quiet
        Write-Output ("OK {0} geinstalleerd ({1}, driver {2}){3}" -f $naam, $ip, $driver, $(if (-not $bereik) { '; LET OP: de printer reageert nu niet op ping' } else { '' }))
    } catch {
        Write-Output "FOUT $($p.name): $($_.Exception.Message)"
    }
}
if ($herstart) { Restart-Service -Name Spooler -Force; Start-Sleep -Seconds 3 }
