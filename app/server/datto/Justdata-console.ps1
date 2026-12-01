<#
Datto RMM-component "Justdata console" (PowerShell, draait als SYSTEM op de computer). Opent een PowerShell- en CMD-sessie voor een
Justdata-medewerker, die in de app Justdata beheer bediend wordt. De computer maakt zelf verbinding naar buiten (https); er gaat geen poort open.

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Justdata console", dit script plakken,
Timeout 7500 seconden, en deze variabelen (type String, standaardwaarde -) toevoegen. De app vult ze per sessie in:
  ConsoleRelay     adres van het doorgeefluik (https)
  ConsoleSession   nummer van de sessie
  ConsoleToken     toegang tot deze ene sessie op het doorgeefluik
  ConsoleBoot      eenmalige code waarmee deze computer zich bij de app bewijst
  ConsoleKey       openbare sleutel van de app (voor deze ene sessie)

Beveiliging: berichten zijn versleuteld en gewaarmerkt van app tot computer (ECDH P-256, AES-256-CBC + HMAC-SHA256, oplopende nummers).
Alleen wie de geheime sleutel van de app heeft kan een opdracht geven; die sleutel verlaat de app niet. Het doorgeefluik en Datto kunnen dat dus niet.
De sessie stopt bij: venster dicht, 15 minuten geen opdracht, 2 uur, 90 seconden niets van de app gehoord, of een bericht dat niet klopt.
#>
$ErrorActionPreference = 'Stop'
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess -and $PSCommandPath) {   # altijd de 64-bits shell
    & "$env:windir\sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $PSCommandPath
    exit $LASTEXITCODE
}
$relay = "$env:ConsoleRelay".Trim(); $sessie = "$env:ConsoleSession".Trim(); $token = "$env:ConsoleToken".Trim()
$boot = "$env:ConsoleBoot".Trim(); $sleutelApp = "$env:ConsoleKey".Trim()
'ConsoleRelay', 'ConsoleSession', 'ConsoleToken', 'ConsoleBoot', 'ConsoleKey' | ForEach-Object { [Environment]::SetEnvironmentVariable($_, $null) }   # niet doorgeven aan de shells
if ($sessie -notmatch '^[0-9a-f]{32}$' -or $token -notmatch '^[0-9a-f]{64}$' -or $boot -notmatch '^[0-9a-f]{64}$' -or $sleutelApp.Length -ne 88) {
    Write-Output 'FOUT: dit component wordt alleen vanuit Justdata beheer gestart (variabelen ontbreken).'; exit 1
}
if ($relay -notmatch '^https://' -and $relay -notmatch '^http://127\.0\.0\.1:\d+/') { Write-Output 'FOUT: het doorgeefluik moet https zijn.'; exit 1 }

[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
[Net.ServicePointManager]::DefaultConnectionLimit = 8
[Net.ServicePointManager]::Expect100Continue = $false
Add-Type -AssemblyName System.Net.Http
Add-Type -AssemblyName System.Core
$utf8 = New-Object System.Text.UTF8Encoding($false)
$http = New-Object System.Net.Http.HttpClient
$http.Timeout = [TimeSpan]::FromSeconds(25)

# ------------------------------------------------------------ sleutels
function ConvertFrom-Hex([string]$h) { $b = New-Object byte[] ($h.Length / 2); for ($i = 0; $i -lt $b.Length; $i++) { $b[$i] = [Convert]::ToByte($h.Substring(2 * $i, 2), 16) }; , $b }
function Join-Bytes { $ms = New-Object IO.MemoryStream; foreach ($x in $args) { $ms.Write($x, 0, $x.Length) }; , $ms.ToArray() }
function Get-Mac([byte[]]$sleutel, [byte[]]$data) { $h = New-Object System.Security.Cryptography.HMACSHA256 (, $sleutel); try { , $h.ComputeHash($data) } finally { $h.Dispose() } }
function Test-Gelijk([byte[]]$a, [byte[]]$b) { if ($a.Length -ne $b.Length) { return $false }; $v = 0; for ($i = 0; $i -lt $a.Length; $i++) { $v = $v -bor ($a[$i] -bxor $b[$i]) }; $v -eq 0 }
$kop = [byte[]](0x45, 0x43, 0x4B, 0x31, 0x20, 0, 0, 0)
$pubApp = [Convert]::FromBase64String($sleutelApp)
$ec = New-Object System.Security.Cryptography.ECDiffieHellmanCng 256
$ec.KeyDerivationFunction = [System.Security.Cryptography.ECDiffieHellmanKeyDerivationFunction]::Hash
$ec.HashAlgorithm = [System.Security.Cryptography.CngAlgorithm]::Sha256
$blob = $ec.PublicKey.ToByteArray()
$pubHier = New-Object byte[] 64; [Array]::Copy($blob, 8, $pubHier, 0, 64)
$cng = [System.Security.Cryptography.CngKey]::Import((Join-Bytes $kop $pubApp), [System.Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob)
$gedeeld = $ec.DeriveKeyMaterial($cng)
$bind = Join-Bytes ($utf8.GetBytes($sessie)) $pubHier $pubApp
$kAE = Get-Mac $gedeeld (Join-Bytes ($utf8.GetBytes('app-enc')) $bind); $kAM = Get-Mac $gedeeld (Join-Bytes ($utf8.GetBytes('app-mac')) $bind)
$kDE = Get-Mac $gedeeld (Join-Bytes ($utf8.GetBytes('dev-enc')) $bind); $kDM = Get-Mac $gedeeld (Join-Bytes ($utf8.GetBytes('dev-mac')) $bind)
$ec.Dispose()

function Get-Volgnr([long]$n) { $b = [BitConverter]::GetBytes($n); [Array]::Reverse($b); , $b }
function Protect-Bericht([long]$n, [string]$tekst) {
    $aes = New-Object System.Security.Cryptography.AesCryptoServiceProvider
    $aes.KeySize = 256; $aes.Key = $kDE; $aes.GenerateIV()
    $in = $utf8.GetBytes($tekst); $e = $aes.CreateEncryptor(); $ct = $e.TransformFinalBlock($in, 0, $in.Length); $iv = $aes.IV; $aes.Dispose()
    $mac = Get-Mac $kDM (Join-Bytes (Get-Volgnr $n) $iv $ct)
    [Convert]::ToBase64String((Join-Bytes $iv $ct $mac))
}
function Unprotect-Bericht([long]$n, [string]$b64) {
    $d = [Convert]::FromBase64String($b64)
    if ($d.Length -lt 64) { throw 'kort' }
    $iv = New-Object byte[] 16; $ct = New-Object byte[] ($d.Length - 48); $mac = New-Object byte[] 32
    [Array]::Copy($d, 0, $iv, 0, 16); [Array]::Copy($d, 16, $ct, 0, $ct.Length); [Array]::Copy($d, $d.Length - 32, $mac, 0, 32)
    if (-not (Test-Gelijk $mac (Get-Mac $kAM (Join-Bytes (Get-Volgnr $n) $iv $ct)))) { throw 'waarmerk' }
    $aes = New-Object System.Security.Cryptography.AesCryptoServiceProvider
    $aes.KeySize = 256; $aes.Key = $kAE; $aes.IV = $iv
    $x = $aes.CreateDecryptor().TransformFinalBlock($ct, 0, $ct.Length); $aes.Dispose()
    $utf8.GetString($x)
}

# ------------------------------------------------------------ doorgeefluik
function Start-Post([hashtable]$d) {
    $d['s'] = $sessie; $d['t'] = $token; $d['r'] = 'd'
    $c = New-Object System.Net.Http.StringContent ((ConvertTo-Json $d -Compress), $utf8, 'application/json')
    $http.PostAsync($relay, $c)
}
function Read-Post($taak) { $r = $taak.Result; $t = $r.Content.ReadAsStringAsync().Result; $o = $null; if ($t) { $o = ConvertFrom-Json $t }; @{ code = [int]$r.StatusCode; d = $o } }

# ------------------------------------------------------------ PowerShell (eigen runspace: variabelen, map en modules blijven bewaard)
$script:ps = $null; $script:psUit = $null; $script:psTaak = $null; $script:psTel = 0
$rs = [RunspaceFactory]::CreateRunspace(); $rs.Open()
$rs.SessionStateProxy.Path.SetLocation("$env:windir\System32") | Out-Null
function Get-PsPrompt { $p = [PowerShell]::Create(); $p.Runspace = $rs; try { $x = $p.AddScript('(Get-Location).Path').Invoke(); "PS $($x[0])> " } catch { 'PS> ' } finally { $p.Dispose() } }
function Start-Ps([string]$code) {
    $script:ps = [PowerShell]::Create(); $script:ps.Runspace = $rs
    [void]$script:ps.AddScript($code, $false).AddCommand('Out-String').AddParameter('Stream').AddParameter('Width', 180)
    $script:ps.Commands.Commands[0].MergeMyResults([System.Management.Automation.Runspaces.PipelineResultTypes]::Error, [System.Management.Automation.Runspaces.PipelineResultTypes]::Output)
    $script:psUit = New-Object 'System.Management.Automation.PSDataCollection[psobject]'
    $leeg = New-Object 'System.Management.Automation.PSDataCollection[psobject]'; $leeg.Complete()
    $script:psTel = 0
    $script:psTaak = $script:ps.BeginInvoke($leeg, $script:psUit)
}
function Read-Ps {   # nieuwe uitvoer van de lopende opdracht
    $sb = New-Object System.Text.StringBuilder
    foreach ($i in $script:ps.Streams.Information.ReadAll()) { [void]$sb.AppendLine("$i") }
    foreach ($i in $script:psUit.ReadAll()) { [void]$sb.AppendLine("$i"); $script:psTel++ }
    foreach ($i in $script:ps.Streams.Warning.ReadAll()) { [void]$sb.AppendLine("WARNING: $($i.Message)") }
    foreach ($i in $script:ps.Streams.Verbose.ReadAll()) { [void]$sb.AppendLine("VERBOSE: $($i.Message)") }
    $sb.ToString()
}

# ------------------------------------------------------------ CMD (echt cmd.exe met doorgekoppelde invoer en uitvoer)
$script:cmd = $null; $script:cmdOut = $null; $script:cmdErr = $null
$script:buf1 = New-Object char[] 8192; $script:buf2 = New-Object char[] 8192
function Start-CmdShell {
    $i = New-Object System.Diagnostics.ProcessStartInfo
    $i.FileName = "$env:windir\System32\cmd.exe"; $i.Arguments = '/K'; $i.UseShellExecute = $false; $i.CreateNoWindow = $true
    $i.RedirectStandardInput = $true; $i.RedirectStandardOutput = $true; $i.RedirectStandardError = $true
    $oem = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
    $i.StandardOutputEncoding = $oem; $i.StandardErrorEncoding = $oem; $i.WorkingDirectory = "$env:windir\System32"
    $script:cmd = [System.Diagnostics.Process]::Start($i); $script:cmdEnc = $oem
    $script:cmdOut = $script:cmd.StandardOutput.ReadAsync($script:buf1, 0, 8192)
    $script:cmdErr = $script:cmd.StandardError.ReadAsync($script:buf2, 0, 8192)
}
function Stop-Kinderen([int]$ouder, [bool]$zelf) {
    foreach ($k in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$ouder" -ErrorAction SilentlyContinue)) { Stop-Kinderen ([int]$k.ProcessId) $true }
    if ($zelf) { Stop-Process -Id $ouder -Force -ErrorAction SilentlyContinue }
}
function Read-Cmd {
    $sb = New-Object System.Text.StringBuilder
    if ($script:cmdOut -and $script:cmdOut.IsCompleted) { $n = $script:cmdOut.Result; if ($n -gt 0) { [void]$sb.Append($script:buf1, 0, $n); $script:cmdOut = $script:cmd.StandardOutput.ReadAsync($script:buf1, 0, 8192) } else { $script:cmdOut = $null } }
    if ($script:cmdErr -and $script:cmdErr.IsCompleted) { $n = $script:cmdErr.Result; if ($n -gt 0) { [void]$sb.Append($script:buf2, 0, $n); $script:cmdErr = $script:cmd.StandardError.ReadAsync($script:buf2, 0, 8192) } else { $script:cmdErr = $null } }
    $sb.ToString()
}

# ------------------------------------------------------------ hoofdlus
$uitRij = New-Object System.Collections.Queue     # berichten die nog weg moeten (tekst)
$nrUit = 0L; $nrIn = 1L; $zend = $null; $zendB64 = ''; $zendNr = 0L; $haal = $null; $storing = 0; $opnieuw = [DateTime]::MinValue
$begin = [DateTime]::UtcNow; $laatsteOpdracht = $begin; $laatsteApp = $begin; $eind = ''; $bevestigd = $false; $teVeel = 0
function Add-Uit([hashtable]$o) { $uitRij.Enqueue((ConvertTo-Json $o -Compress)) }
function Add-Tekst([string]$shell, [string]$t) { for ($i = 0; $i -lt $t.Length; $i += 24000) { Add-Uit @{ t = 'out'; s = $shell; x = $t.Substring($i, [Math]::Min(24000, $t.Length - $i)) } } }

try {
    # Bewijs aan de app dat dit de computer is waarop Datto de job startte (eenmalige code), met onze openbare sleutel
    $bewijs = Get-Mac (ConvertFrom-Hex $boot) $bind
    $r = Read-Post (Start-Post @{ a = 'send'; q = 0; m = [Convert]::ToBase64String($utf8.GetBytes((ConvertTo-Json @{ pub = [Convert]::ToBase64String($pubHier); mac = [Convert]::ToBase64String($bewijs) } -Compress))) })
    if ($r.code -ne 200) { Write-Output "FOUT: geen verbinding met het doorgeefluik (HTTP $($r.code))."; exit 1 }
    $os = Get-CimInstance Win32_OperatingSystem
    Add-Uit @{ t = 'hallo'; host = $env:COMPUTERNAME; user = [Security.Principal.WindowsIdentity]::GetCurrent().Name; os = "$($os.Caption) $($os.Version)"; ps = "$($PSVersionTable.PSVersion)" }
    Add-Uit @{ t = 'prompt'; s = 'ps'; x = (Get-PsPrompt) }
    while (-not $eind) {
        $nu = [DateTime]::UtcNow; $druk = $false
        # ontvangen
        if (-not $haal -and $nu -ge $opnieuw) { $haal = Start-Post @{ a = 'recv'; n = $nrIn; w = 8 } }
        if ($haal -and $haal.IsCompleted) {
            $h = $haal; $haal = $null
            if ($h.IsFaulted -or $h.IsCanceled) { $storing++; $opnieuw = $nu.AddSeconds([Math]::Min(10, $storing)) }
            else {
                $r = Read-Post $h
                if ($r.code -eq 404) { $eind = 'de sessie is beeindigd'; break }
                if ($r.code -ne 200) { $storing++; $opnieuw = $nu.AddSeconds([Math]::Min(10, $storing)) }
                else {
                    $storing = 0
                    foreach ($m in @($r.d.m)) {
                        if ($null -eq $m) { continue }
                        if ([long]$m.q -lt $nrIn) { continue }
                        if ([long]$m.q -gt $nrIn) { break }   # nog niet aan de beurt: volgende keer opnieuw ophalen
                        try { $o = ConvertFrom-Json (Unprotect-Bericht $nrIn ([string]$m.m)) } catch { $eind = 'een bericht klopte niet (beveiliging)'; break }
                        $nrIn++; $laatsteApp = $nu; $bevestigd = $true; $druk = $true
                        switch ([string]$o.t) {
                            'run' {
                                $laatsteOpdracht = $nu
                                if ($o.s -eq 'ps') { if ($script:ps) { Add-Tekst 'ps' "Er loopt nog een opdracht. Stop die eerst met Ctrl+C.`r`n" } else { Start-Ps ([string]$o.x) } }
                                else {
                                    if (-not $script:cmd -or $script:cmd.HasExited) { Start-CmdShell }
                                    if ($null -ne $o.x -and -not $o.start) { $by = $script:cmdEnc.GetBytes(([string]$o.x) + "`r`n"); $st = $script:cmd.StandardInput.BaseStream; $st.Write($by, 0, $by.Length); $st.Flush() }
                                }
                            }
                            'stop' {
                                $laatsteOpdracht = $nu
                                if ($o.s -eq 'ps') { if ($script:ps) { [void]$script:ps.BeginStop($null, $null); Add-Tekst 'ps' "^C`r`n" } }
                                elseif ($script:cmd -and -not $script:cmd.HasExited) { Stop-Kinderen $script:cmd.Id $false; Add-Tekst 'cmd' "^C`r`n" }
                            }
                            'bye' { $eind = 'het venster is gesloten' }
                        }
                        if ($eind) { break }
                    }
                }
            }
        }
        # uitvoer van de shells, alleen zolang de rij niet te lang wordt
        if ($uitRij.Count -lt 30) {
            if ($script:ps) {
                $t = Read-Ps
                if ($t) { $druk = $true; Add-Tekst 'ps' $t }
                if ($script:psTel -gt 200000) { [void]$script:ps.BeginStop($null, $null); Add-Tekst 'ps' "De uitvoer was te lang (meer dan 200.000 regels); de opdracht is gestopt.`r`n"; $script:psTel = 0 }
                if ($script:psTaak.IsCompleted) {
                    $t = Read-Ps; if ($t) { Add-Tekst 'ps' $t }
                    try { [void]$script:ps.EndInvoke($script:psTaak) } catch { $f = $_.Exception; while ($f.InnerException) { $f = $f.InnerException }; if ($f -isnot [System.Management.Automation.PipelineStoppedException]) { Add-Tekst 'ps' "$($f.Message)`r`n" } }
                    $t = Read-Ps; if ($t) { Add-Tekst 'ps' $t }
                    $script:ps.Dispose(); $script:ps = $null; $druk = $true
                    Add-Uit @{ t = 'prompt'; s = 'ps'; x = (Get-PsPrompt) }
                }
            }
            if ($script:cmd) {
                $t = Read-Cmd; if ($t) { $druk = $true; Add-Tekst 'cmd' $t }
                if ($script:cmd.HasExited -and -not $script:cmdOut -and -not $script:cmdErr) { Add-Uit @{ t = 'klaar'; s = 'cmd' }; $script:cmd.Dispose(); $script:cmd = $null }
            }
        }
        # versturen: een bericht tegelijk, in volgorde; kleine stukjes uitvoer samen
        if ($zend -and $zend.IsCompleted) {
            $z = $zend; $zend = $null; $code = 0
            if (-not $z.IsFaulted -and -not $z.IsCanceled) { $code = (Read-Post $z).code }
            if ($code -eq 200) { $zendB64 = ''; $storing = 0; $druk = $true } elseif ($code -eq 404) { $eind = 'de sessie is beeindigd'; break } else { $storing++; $opnieuw = $nu.AddMilliseconds(400 * [Math]::Min(10, $storing)) }
        }
        if (-not $zend -and -not $zendB64 -and $uitRij.Count) {
            $pak = New-Object System.Collections.ArrayList; $lengte = 0
            while ($uitRij.Count -and ($pak.Count -eq 0 -or $lengte + $uitRij.Peek().Length -lt 90000)) { $x = $uitRij.Dequeue(); $lengte += $x.Length; [void]$pak.Add($x) }
            $nrUit++; $zendNr = $nrUit; $zendB64 = Protect-Bericht $nrUit ('[' + ($pak -join ',') + ']')
        }
        if (-not $zend -and $zendB64 -and $nu -ge $opnieuw) { $zend = Start-Post @{ a = 'send'; q = $zendNr; m = $zendB64 } }
        # grenzen
        if (-not $bevestigd -and ($nu - $begin).TotalSeconds -gt 90) { $eind = 'de app heeft niet gereageerd' }
        elseif (($nu - $laatsteApp).TotalSeconds -gt 90) { $eind = 'de verbinding met de app is weg' }
        elseif (($nu - $laatsteOpdracht).TotalMinutes -gt 15 -and -not $script:ps) { $eind = '15 minuten geen opdracht' }
        elseif (($nu - $begin).TotalMinutes -gt 120) { $eind = 'maximale duur van 2 uur' }
        if (-not $druk) { [Threading.Thread]::Sleep(25) }
    }
}
catch { $eind = "fout: $($_.Exception.Message)" }
finally {
    try { if ($script:ps) { $script:ps.Stop(); $script:ps.Dispose() } } catch { }
    try { if ($script:cmd -and -not $script:cmd.HasExited) { Stop-Kinderen $script:cmd.Id $true } } catch { }
    try { $rs.Close() } catch { }
    try {
        if ($zend) { [void]$zend.Wait(4000) }
        if ($bevestigd -and $eind -notmatch 'beeindigd') { $nrUit++; [void](Start-Post @{ a = 'send'; q = $nrUit; m = (Protect-Bericht $nrUit ('[' + (ConvertTo-Json @{ t = 'einde'; x = $eind } -Compress) + ']')) }).Wait(6000) }
    } catch { }
    foreach ($k in $kAE, $kAM, $kDE, $kDM, $gedeeld) { if ($k) { [Array]::Clear($k, 0, $k.Length) } }
    $http.Dispose()
}
Write-Output "Justdata console beeindigd: $eind."
