<#
Datto RMM-component "Printer installeren" (PowerShell, draait als SYSTEM op een werkplek). Zet een of meer printers op deze
computer voor iedereen die er inlogt (gestart vanuit de app: Microsoft 365 > Printers, Servicedesk > Apparaten > Printer
toevoegen, of de uitrol van een printergroep). Hetzelfde script gaat ook als Intune-script (SYSTEM) naar de computers als de
groep via Intune wordt uitgerold; de app zet dan $env:Printers bovenaan.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printer installeren", dit script plakken.
Variabele (String): Printers = base64 van JSON [{name, kind: ip|wsd|ipp|share|up, ip, path, driver, driverUrl, port, protocol: raw|lpr,
rawPort, lprQueue, default: true|false, prefs: {duplex, color, paper, tray, ticketXml}}] (vult de app).

Netwerkprinter (ip): driver al aanwezig > driver uit de Windows-driveropslag > downloadlink van de driver (zip met .inf, ingesteld
in de app; zonder drivernaam het model uit het pakket dat het best bij de printer past) > anders FOUT met uitleg. Daarna de poort
(naam uit de app, standaard IP_<adres>; RAW met poortnummer, standaard 9100, of LPR met wachtrij) en de printer.
Printserver (share): printui /ga (de driver komt dan van de printserver; de computer moet de server kunnen bereiken).
Universal Print (up): kan niet via Datto (alleen per gebruiker via Intune of Instellingen > Printers): FOUT met uitleg.
Afdrukvoorkeuren (prefs): Set-PrintConfiguration (dubbelzijdig, kleur, papierformaat, lade of een eigen PrintTicket-XML).
Standaardprinter (default): eenmalig per gebruiker bij het aanmelden (HKLM Run + C:\ProgramData\Justdata\standaardprinter.ps1)
en direct voor wie nu is aangemeld. Daarna mag de gebruiker zelf een andere standaardprinter kiezen.
Uitvoer per printer: OK, LET OP of FOUT.
#>
$ErrorActionPreference = 'Stop'
try {
    $lijst = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(([string]$env:Printers).Trim())) | ConvertFrom-Json
} catch { Write-Output "FOUT de variabele Printers is leeg of onleesbaar"; exit 1 }

function Set-JdVoorkeuren($naam, $prefs) {
    if (-not $prefs) { return }
    $instel = @{ PrinterName = $naam; ErrorAction = 'Stop' }
    if ($prefs.duplex) { $instel.DuplexingMode = [string]$prefs.duplex }
    if ($prefs.color -eq 'mono') { $instel.Color = $false } elseif ($prefs.color -eq 'color') { $instel.Color = $true }
    if ($prefs.paper) { $instel.PaperSize = [string]$prefs.paper }
    if ($instel.Count -gt 2) {
        try { Set-PrintConfiguration @instel; Write-Output "OK afdrukvoorkeuren ingesteld voor $naam" }
        catch { Write-Output "LET OP afdrukvoorkeuren voor $naam niet (allemaal) gelukt: $($_.Exception.Message)" }
    }
    if ($prefs.tray) {
        try {
            [xml]$pt = (Get-PrintConfiguration -PrinterName $naam -ErrorAction Stop).PrintTicketXML
            $ns = New-Object Xml.XmlNamespaceManager($pt.NameTable)
            $ns.AddNamespace('psf', 'http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework')
            $bak = $pt.SelectSingleNode("//psf:Feature[contains(@name,'PageInputBin') or contains(@name,'JobInputBin')]/psf:Option", $ns)
            if (-not $bak) { throw 'de driver kent geen papierlade-instelling' }
            $bak.SetAttribute('name', 'psk:' + [string]$prefs.tray)
            Set-PrintConfiguration -PrinterName $naam -PrintTicketXml $pt.OuterXml -ErrorAction Stop
            Write-Output "OK papierlade ingesteld voor $naam ($($prefs.tray))"
        } catch { Write-Output "LET OP papierlade voor $naam niet ingesteld: $($_.Exception.Message)" }
    }
    if ($prefs.ticketXml) {
        try { Set-PrintConfiguration -PrinterName $naam -PrintTicketXml ([string]$prefs.ticketXml) -ErrorAction Stop; Write-Output "OK PrintTicket ingesteld voor $naam" }
        catch { Write-Output "LET OP PrintTicket voor $naam niet ingesteld: $($_.Exception.Message)" }
    }
}

function Set-JdStandaard($naam) {
    # Standaardprinter is per gebruiker (HKCU); SYSTEM zet een klein script klaar dat bij elke aanmelding draait en hem
    # eenmalig per gebruiker instelt (daarna mag de gebruiker zelf kiezen), en draait het nu voor wie is aangemeld.
    $map = Join-Path $env:ProgramData 'Justdata'
    if (-not (Test-Path $map)) { New-Item -ItemType Directory -Path $map | Out-Null }
    [IO.File]::WriteAllText((Join-Path $map 'standaardprinter.txt'), $naam, [Text.Encoding]::UTF8)
    $script = @'
$naam = [IO.File]::ReadAllText((Join-Path $env:ProgramData 'Justdata\standaardprinter.txt'), [Text.Encoding]::UTF8).Trim()
if (-not $naam) { return }
$sleutel = 'HKCU:\Software\Justdata'
if (-not (Test-Path $sleutel)) { New-Item -Path $sleutel -Force | Out-Null }
if ((Get-ItemProperty -Path $sleutel -Name Standaardprinter -ErrorAction SilentlyContinue).Standaardprinter -eq $naam) { return }
for ($i = 0; $i -lt 12; $i++) {
    try {
        Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Windows' -Name LegacyDefaultPrinterMode -Value 1 -Type DWord -ErrorAction SilentlyContinue
        (New-Object -ComObject WScript.Network).SetDefaultPrinter($naam)
        Set-ItemProperty -Path $sleutel -Name Standaardprinter -Value $naam
        return
    } catch { Start-Sleep -Seconds 10 }
}
'@
    $pad = Join-Path $map 'standaardprinter.ps1'
    [IO.File]::WriteAllText($pad, $script, [Text.Encoding]::UTF8)
    $opdracht = "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$pad`""
    Set-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run' -Name 'JustdataStandaardprinter' -Value $opdracht
    $wie = (Get-CimInstance Win32_ComputerSystem).UserName
    if ($wie) {
        try {
            $taak = 'Justdata standaardprinter'
            $actie = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$pad`""
            Register-ScheduledTask -TaskName $taak -Action $actie -Principal (New-ScheduledTaskPrincipal -UserId $wie -LogonType Interactive) -Force | Out-Null
            Start-ScheduledTask -TaskName $taak
            Start-Sleep -Seconds 8
            Unregister-ScheduledTask -TaskName $taak -Confirm:$false -ErrorAction SilentlyContinue
            Write-Output "OK $naam is de standaardprinter (nu voor $wie, voor andere gebruikers bij hun volgende aanmelding)"
        } catch { Write-Output "LET OP standaardprinter voor $wie niet direct gezet ($($_.Exception.Message)); gebeurt bij de volgende aanmelding" }
    } else { Write-Output "OK $naam wordt de standaardprinter bij de volgende aanmelding" }
}

function Add-JdDriver($p, $naam, $driver) {
    if ($driver -and (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) { return $driver }
    if ($driver) { try { Add-PrinterDriver -Name $driver -ErrorAction Stop; return $driver } catch { } }
    if (-not $p.driverUrl) {
        if (-not $driver) { throw "geen drivernaam en geen downloadlink ingesteld (vul in de app de driver van het merk in)" }
        throw "driver '$driver' staat niet op deze computer en er is geen downloadlink ingesteld (zet in de app bij deze printer de link naar het driverpakket (zip) van de fabrikant)"
    }
    $map = Join-Path $env:TEMP ("jd-driver-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $map | Out-Null
    try {
        $bestand = Join-Path $map 'driver.zip'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri ([string]$p.driverUrl) -OutFile $bestand -UseBasicParsing
        Expand-Archive -Path $bestand -DestinationPath (Join-Path $map 'uit') -Force
        $infs = Get-ChildItem (Join-Path $map 'uit') -Recurse -Filter *.inf
        if (-not $infs) { throw "het driverpakket bevat geen .inf-bestand (alleen zip met .inf wordt ondersteund, geen setup.exe)" }
        foreach ($inf in $infs) { & pnputil.exe /add-driver $inf.FullName /install | Out-Null }
        if ($driver) { try { Add-PrinterDriver -Name $driver -ErrorAction Stop; return $driver } catch { } }
        # exacte naam niet in het pakket (of geen naam): het model kiezen dat het best bij de printer past (namen uit de INF-bestanden)
        $modellen = @($infs | ForEach-Object { Select-String -Path $_.FullName -Pattern '^\s*"([^"]+)"\s*=' -AllMatches } | ForEach-Object { $_.Matches.Groups[1].Value } | Sort-Object -Unique)
        $woorden = @(("$naam $driver $($p.model)" -replace '\[[^\]]*\]', ' ') -split '[^A-Za-z0-9]+' | Where-Object { $_.Length -ge 2 })
        $best = $modellen | Sort-Object { $m = $_; -(@($woorden | Where-Object { $m -match [regex]::Escape($_) }).Count) }, { $_.Length } | Select-Object -First 1
        if (-not $best) { throw "het driverpakket bevat geen printermodel dat bij '$naam' past" }
        Add-PrinterDriver -Name $best -ErrorAction Stop
        if ($driver) { Write-Output "LET OP driver '$driver' niet in het pakket; gekozen model: $best" } else { Write-Output "OK driver gekozen uit het pakket: $best" }
        return $best
    } finally { Remove-Item $map -Recurse -Force -ErrorAction SilentlyContinue }
}

$herstart = $false
$standaard = $null
foreach ($p in @($lijst)) {
    try {
        if ($p.kind -eq 'up') { throw "Universal Print-printers kunnen niet via Datto RMM worden geinstalleerd; rol ze uit via Intune (per gebruiker) of voeg ze toe via Instellingen > Printers en scanners" }
        if ($p.kind -eq 'share') {
            $pad = [string]$p.path
            if ($pad -notmatch '^\\\\[^\\]+\\.+') { throw "geen geldig pad '$pad'" }
            $server = ($pad -split '\\')[2]
            if (-not (Test-Connection -ComputerName $server -Count 1 -Quiet)) { Write-Output "LET OP printserver $server reageert niet op ping vanaf $env:COMPUTERNAME" }
            Start-Process -FilePath rundll32.exe -ArgumentList "printui.dll,PrintUIEntry /ga /n`"$pad`" /q" -Wait -NoNewWindow
            $herstart = $true
            Write-Output "OK $pad toegevoegd (voor alle gebruikers, zichtbaar na opnieuw aanmelden)"
            if ($p.prefs) { Write-Output "LET OP afdrukvoorkeuren van een printserver-printer stel je in op de printserver zelf" }
            if ($p.default) { $standaard = $pad }
            continue
        }
        $naam = [string]$p.name; $ip = [string]$p.ip; $driver = [string]$p.driver
        if (-not $ip) { throw "geen IP-adres bekend voor '$naam'" }
        if (Get-Printer -Name $naam -ErrorAction SilentlyContinue) {
            Write-Output "OK $naam stond er al"
            Set-JdVoorkeuren $naam $p.prefs
            if ($p.default) { $standaard = $naam }
            continue
        }
        $driver = Add-JdDriver $p $naam $driver
        if ($driver -match 'IPP Class Driver' -and $p.kind -ne 'ip') {
            try {
                Add-Printer -Name $naam -IppURL "http://${ip}:631/ipp/print" -ErrorAction Stop
                Write-Output "OK $naam geinstalleerd via IPP ($ip, algemene Microsoft-driver; beter: de driver van het merk instellen in de app)"
                Set-JdVoorkeuren $naam $p.prefs
                if ($p.default) { $standaard = $naam }
                continue
            } catch { Write-Output "LET OP IPP lukte niet ($($_.Exception.Message)); via TCP/IP" }
        }
        $poort = if ([string]$p.port) { [string]$p.port } else { "IP_$ip" }
        if (-not (Get-PrinterPort -Name $poort -ErrorAction SilentlyContinue)) {
            if ($p.protocol -eq 'lpr') {
                if (-not $p.lprQueue) { throw "LPR zonder wachtrijnaam" }
                Add-PrinterPort -Name $poort -LprHostAddress $ip -LprQueueName ([string]$p.lprQueue) -LprByteCounting
            } else {
                $nummer = if ($p.rawPort) { [int]$p.rawPort } else { 9100 }
                Add-PrinterPort -Name $poort -PrinterHostAddress $ip -PortNumber $nummer
            }
        }
        Add-Printer -Name $naam -DriverName $driver -PortName $poort
        $bereik = Test-Connection -ComputerName $ip -Count 1 -Quiet
        Write-Output ("OK {0} geinstalleerd ({1}, poort {2}, driver {3}){4}" -f $naam, $ip, $poort, $driver, $(if (-not $bereik) { '; LET OP: de printer reageert nu niet op ping' } else { '' }))
        Set-JdVoorkeuren $naam $p.prefs
        if ($p.default) { $standaard = $naam }
    } catch {
        Write-Output "FOUT $($p.name): $($_.Exception.Message)"
    }
}
if ($herstart) { Restart-Service -Name Spooler -Force; Start-Sleep -Seconds 3 }
if ($standaard) {
    try { Set-JdStandaard $standaard } catch { Write-Output "LET OP standaardprinter niet ingesteld: $($_.Exception.Message)" }
}
