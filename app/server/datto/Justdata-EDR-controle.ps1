<#
Datto RMM-component "Justdata EDR-controle" (PowerShell, draait als SYSTEM). ALLEEN LEZEN: dit script wijzigt, stopt en verwijdert niets.
Zoekt bij een melding van Datto EDR de feiten op de computer zelf op: bestaat het bestand nog, wie maakte het, is het echt ondertekend,
waar komt het vandaan, draait het nu (en wie startte het), start het vanzelf mee en welke AI-programma's zijn er actief.
Gestart vanuit de app (Beveiliging > Datto EDR > een melding > Controleer deze computer).

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Justdata EDR-controle", dit script plakken.
Variabelen (String, standaardwaarde -): EdrPath, EdrProcess. Uitvoer: een regel "EDRC|<base64 van json>" en "KLAAR".
#>
$ErrorActionPreference = 'SilentlyContinue'

function Schoon([string]$t) { $t = "$t".Trim().Trim('"'); if ($t -eq '-') { '' } else { $t } }
function Tijd($d) { if ($d) { ([datetime]$d).ToString('yyyy-MM-dd HH:mm') } else { '' } }

# alles over een bestand; het pad is altijd gegevens (LiteralPath), nooit een opdracht
function Bestand([string]$pad) {
    $r = [ordered]@{ path = $pad; exists = $false }
    if (-not $pad -or $pad -notmatch '^[A-Za-z]:\\' -or -not (Test-Path -LiteralPath $pad -PathType Leaf)) { return $r }
    $f = Get-Item -LiteralPath $pad -Force
    $s = Get-AuthenticodeSignature -LiteralPath $pad
    $r.exists = $true
    $r.size = [long]$f.Length
    $r.created = Tijd $f.CreationTime
    $r.modified = Tijd $f.LastWriteTime
    $r.company = [string]$f.VersionInfo.CompanyName
    $r.product = [string]$f.VersionInfo.ProductName
    $r.description = [string]$f.VersionInfo.FileDescription
    $r.original = [string]$f.VersionInfo.OriginalFilename
    $r.signature = [string]$s.Status
    $r.signer = ''
    if ($s.SignerCertificate) { $r.signer = $s.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false) }
    if ($f.Length -lt 500MB) { $r.sha256 = (Get-FileHash -LiteralPath $pad -Algorithm SHA256).Hash.ToLower() }
    $zone = (Get-Content -LiteralPath $pad -Stream Zone.Identifier) -join "`n"
    $r.internet = [bool]($zone -match 'ZoneId=[34]')
    $r.from = ''
    if ($zone -match 'HostUrl=(https?://[^/?#\s]+)') { $r.from = $Matches[1] }      # alleen de website, niet het hele adres
    return $r
}

$pad = Schoon $env:EdrPath
$programma = Schoon $env:EdrProcess
$alle = @(Get-CimInstance Win32_Process)
$perId = @{}
foreach ($p in $alle) { $perId[[int]$p.ProcessId] = $p }

# draait het bestand nu, en door wat is het gestart (hooguit vijf stappen terug)
$draait = @()
foreach ($p in $alle | Where-Object { $_.ExecutablePath -and ($_.ExecutablePath -eq $pad -or $_.ExecutablePath -eq $programma) } | Select-Object -First 5) {
    $keten = @(); $o = $p; $gezien = @{}
    while ($keten.Count -lt 5) {
        $gezien[[int]$o.ProcessId] = 1
        $ouder = $perId[[int]$o.ParentProcessId]
        if (-not $ouder -or $gezien.ContainsKey([int]$ouder.ProcessId) -or $ouder.CreationDate -gt $o.CreationDate) { break }   # nummer hergebruikt: geen echte ouder
        $keten += [ordered]@{ name = [string]$ouder.Name; path = [string]$ouder.ExecutablePath }
        $o = $ouder
    }
    $eig = Invoke-CimMethod -InputObject $p -MethodName GetOwner
    $draait += [ordered]@{ path = [string]$p.ExecutablePath; started = Tijd $p.CreationDate; user = [string]$eig.User; parents = @($keten) }
}

# start het vanzelf mee: Run-sleutels, opstartmappen en geplande taken die naar dit bestand wijzen
$mee = @()
if ($pad) {
    $sleutels = @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run')
    foreach ($g in Get-ChildItem Registry::HKEY_USERS) { $sleutels += "Registry::$($g.Name)\Software\Microsoft\Windows\CurrentVersion\Run" }
    foreach ($k in $sleutels) {
        $item = Get-Item -LiteralPath $k
        if (-not $item) { continue }
        foreach ($n in $item.GetValueNames()) { if ("$($item.GetValue($n))".ToLower().Contains($pad.ToLower())) { $mee += "opstartregel '$n'" } }
    }
    if ($pad -match '\\Start Menu\\Programs\\Startup\\') { $mee += 'opstartmap' }
    foreach ($t in Get-ScheduledTask) { foreach ($a in $t.Actions) { if ("$($a.Execute) $($a.Arguments)".ToLower().Contains($pad.ToLower())) { $mee += "geplande taak '$($t.TaskName)'" } } }
}

# AI-programma's die nu draaien, met hun echte handtekening
$ai = @(); $gehad = @{}
foreach ($p in $alle | Where-Object { $_.ExecutablePath -and $_.Name -match '^(claude|chatgpt|codex|cursor|windsurf|copilot|m365copilot|ollama|ollama app|lm studio|perplexity|comet|gemini)\.exe$' }) {
    if ($gehad.ContainsKey($p.ExecutablePath) -or $ai.Count -ge 8) { continue }
    $gehad[$p.ExecutablePath] = 1
    $b = Bestand $p.ExecutablePath
    $ai += [ordered]@{ name = [string]$p.Name; path = $b.path; signature = $b.signature; signer = $b.signer }
}

$uit = [ordered]@{
    v = 1; host = $env:COMPUTERNAME; at = Tijd (Get-Date); user = [string](Get-CimInstance Win32_ComputerSystem).UserName
    file = Bestand $pad
    program = $(if ($programma -and $programma -ne $pad) { Bestand $programma } else { $null })
    running = @($draait); autostart = @($mee | Select-Object -Unique -First 8); ai = @($ai)
}
$json = $uit | ConvertTo-Json -Compress -Depth 6
Write-Output ('EDRC|' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json)))
Write-Output 'KLAAR'
exit 0
