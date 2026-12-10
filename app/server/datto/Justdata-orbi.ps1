<#
Datto RMM-component "Justdata Orbi" (PowerShell, draait als SYSTEM op een Windows-computer van de klant in hetzelfde netwerk als de Orbi).
De app Justdata beheer leest en beheert hiermee een Netgear Orbi die alleen lokaal te bereiken is. Er hoeft niets open op internet.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Justdata Orbi", dit script plakken.
Variabelen (beide String, leeg als standaard):
  Actie    init | run | verbruik
  Verzoek  versleuteld verzoek van de app (run) of de openbare sleutel voor het antwoord (verbruik)

Beveiliging:
- init maakt op deze computer een RSA-sleutelpaar; het geheime deel staat met DPAPI (LocalMachine) in C:\ProgramData\Justdata\orbi,
  alleen leesbaar voor SYSTEM en Administrators. Elk verzoek is voor deze computer versleuteld, verloopt en werkt maar een keer.
- Het wachtwoord van de Orbi staat alleen op deze computer (DPAPI), niet in Datto en niet in de app.
- Bij het koppelen wordt het MAC-adres van de Orbi vastgelegd. Zit deze computer later op een ander netwerk (een laptop thuis), dan
  gaat het wachtwoord nergens heen.
- Het antwoord gaat versleuteld terug: in de Datto-uitvoer staat niets leesbaars.
verbruik meet alleen hoeveel data Windows en elk programma vandaag gebruikte; geen websites en geen inhoud.
#>
$ErrorActionPreference = 'Stop'
trap { Write-Output ("FOUT: " + $_.Exception.Message + " (regel " + $_.InvocationInfo.ScriptLineNumber + ")"); exit 1 }
Add-Type -AssemblyName System.Security
$map = Join-Path $env:ProgramData 'Justdata\orbi'
if ($env:JDOB_TESTMAP) { $map = $env:JDOB_TESTMAP }   # alleen voor de test van de app
if (-not (Test-Path $map)) { New-Item -ItemType Directory -Path $map -Force | Out-Null }
if (-not $env:JDOB_TESTMAP) { & icacls $map /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /inheritance:r *> $null }

function Bewaar([string]$naam, [string]$tekst) {
    $p = [System.Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($tekst), $null, 'LocalMachine')
    [IO.File]::WriteAllBytes((Join-Path $map $naam), $p)
}
function Lees([string]$naam) {
    $f = Join-Path $map $naam
    if (-not (Test-Path $f)) { return $null }
    return [Text.Encoding]::UTF8.GetString([System.Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($f), $null, 'LocalMachine'))
}
function Hash([string]$t) { $s = [System.Security.Cryptography.SHA256]::Create(); return (-join ($s.ComputeHash([Text.Encoding]::UTF8.GetBytes($t)) | ForEach-Object { $_.ToString('x2') })).Substring(0, 24) }
function Antwoord($uit, [string]$n, [string]$e) {
    $json = [Text.Encoding]::UTF8.GetBytes(($uit | ConvertTo-Json -Depth 6 -Compress))
    $ms = New-Object IO.MemoryStream; $gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionMode]::Compress); $gz.Write($json, 0, $json.Length); $gz.Close()
    $plat = $ms.ToArray()
    $app = New-Object System.Security.Cryptography.RSACryptoServiceProvider
    $ap = New-Object System.Security.Cryptography.RSAParameters
    $ap.Modulus = [Convert]::FromBase64String($n); $ap.Exponent = [Convert]::FromBase64String($e); $app.ImportParameters($ap)
    $nieuw = New-Object byte[] 64; [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($nieuw)
    $aes = [System.Security.Cryptography.Aes]::Create(); $aes.Key = $nieuw[0..31]; $aes.GenerateIV(); $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
    $ct = $aes.CreateEncryptor().TransformFinalBlock($plat, 0, $plat.Length)
    $mac = (New-Object System.Security.Cryptography.HMACSHA256(, $nieuw[32..63])).ComputeHash([byte[]]($aes.IV + $ct))
    $t = [Convert]::ToBase64String($app.Encrypt($nieuw, $true)) + '|' + [Convert]::ToBase64String($aes.IV) + '|' + [Convert]::ToBase64String($ct) + '|' + [Convert]::ToBase64String($mac)
    Write-Output 'JDPF-RES:'
    for ($i = 0; $i -lt $t.Length; $i += 2000) { Write-Output $t.Substring($i, [Math]::Min(2000, $t.Length - $i)) }
    Write-Output 'JDPF-END'
}
function MacVan([string]$ip) {
    if ($env:JDOB_TESTMAC) { return $env:JDOB_TESTMAC }
    try { [void](New-Object Net.NetworkInformation.Ping).Send($ip, 1500) } catch { }
    try {
        $n = Get-NetNeighbor -IPAddress $ip -ErrorAction Stop | Where-Object { $_.LinkLayerAddress -and $_.LinkLayerAddress -notmatch '^(00-?)+$' } | Select-Object -First 1
        if ($n) { return ($n.LinkLayerAddress -replace '[^0-9A-Fa-f]', '').ToUpper() }
    } catch { }
    $r = (& arp -a $ip 2>$null | Out-String)
    if ($r -match '([0-9a-fA-F]{2}([-:][0-9a-fA-F]{2}){5})') { return ($Matches[1] -replace '[^0-9A-Fa-f]', '').ToUpper() }
    return ''
}

# ---------------------------------------------------------------- dataverbruik van deze computer
if ($env:Actie -eq 'verbruik') {
    $uit = [ordered]@{ ok = $true; server = $env:COMPUTERNAME; bron = ''; down = 0; up = 0; apps = @(); sinds = ''; gw = ''; err = '' }
    try {
        $g = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction Stop | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
        if ($g) { $uit.gw = MacVan $g.NextHop }
    } catch { }
    try {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        $taak = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
        function Wacht($op, $soort) { $x = $taak.MakeGenericMethod($soort).Invoke($null, @($op)); if (-not $x.Wait(60000)) { throw 'duurde te lang' }; return $x.Result }
        [void][Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
        $st = New-Object Windows.Networking.Connectivity.NetworkUsageStates
        $st.Roaming = 'DoNotCare'; $st.Shared = 'DoNotCare'
        $van = [DateTimeOffset](Get-Date).Date; $tot = [DateTimeOffset](Get-Date)
        $lijstT = [System.Collections.Generic.IReadOnlyList[Windows.Networking.Connectivity.NetworkUsage]]
        $lijstA = [System.Collections.Generic.IReadOnlyList[Windows.Networking.Connectivity.AttributedNetworkUsage]]
        $per = @{}; $down = 0.0; $up = 0.0; $n = 0
        foreach ($p in [Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles()) {
            $n++
            $d = 0.0; $u = 0.0
            foreach ($x in (Wacht ($p.GetNetworkUsageAsync($van, $tot, 'Total', $st)) $lijstT)) { $d += $x.BytesReceived; $u += $x.BytesSent }
            if (($d + $u) -lt 1MB) { continue }   # netwerken van vroeger overslaan
            $down += $d; $up += $u
            foreach ($a in (Wacht ($p.GetAttributedNetworkUsageAsync($van, $tot, $st)) $lijstA)) {
                $naam = [string]$a.AttributionName; if (-not $naam) { $naam = [string]$a.AttributionId }
                $naam = ($naam -split '[\\/]')[-1]; if (-not $naam) { $naam = 'Onbekend' }
                if (-not $per[$naam]) { $per[$naam] = @(0.0, 0.0) }
                $per[$naam][0] += $a.BytesReceived; $per[$naam][1] += $a.BytesSent
            }
        }
        if (-not $n) { throw 'geen netwerkprofielen' }
        $uit.bron = 'windows'; $uit.down = [int64]$down; $uit.up = [int64]$up; $uit.sinds = (Get-Date).Date.ToString('yyyy-MM-ddTHH:mm:ss')
        $uit.apps = @($per.GetEnumerator() | Sort-Object { $_.Value[0] + $_.Value[1] } -Descending | Select-Object -First 15 | Where-Object { ($_.Value[0] + $_.Value[1]) -gt 1MB } |
            ForEach-Object { [ordered]@{ n = $_.Key; d = [int64]$_.Value[0]; u = [int64]$_.Value[1] } })
    } catch {   # alleen het totaal sinds de laatste start van Windows
        $uit.err = $_.Exception.Message
        $uit.bron = 'kaart'
        $k = @(Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' } | Get-NetAdapterStatistics)
        $uit.down = [int64]($k | Measure-Object ReceivedBytes -Sum).Sum; $uit.up = [int64]($k | Measure-Object SentBytes -Sum).Sum
        $uit.sinds = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('yyyy-MM-ddTHH:mm:ss')
    }
    $s = $env:Verzoek.Split('|')
    Antwoord $uit $s[0] $s[1]
    exit 0
}

# ---------------------------------------------------------------- eigen sleutelpaar
$csp = New-Object System.Security.Cryptography.CspParameters
$csp.Flags = [System.Security.Cryptography.CspProviderFlags]::UseMachineKeyStore
$rsa = New-Object System.Security.Cryptography.RSACryptoServiceProvider(2048, $csp)
$rsa.PersistKeyInCsp = $false
$bestaand = Lees 'server.key'
if ($bestaand) { $rsa.FromXmlString($bestaand) } else { Bewaar 'server.key' ($rsa.ToXmlString($true)) }
if ($env:Actie -eq 'init') {
    $p = $rsa.ExportParameters($false)
    Write-Output ("JDPF-PUB:" + [Convert]::ToBase64String($p.Modulus) + "|" + [Convert]::ToBase64String($p.Exponent) + "|" + $env:COMPUTERNAME)
    exit 0
}
if ($env:Actie -ne 'run') { Write-Output "FOUT: onbekende actie '$($env:Actie)'"; exit 1 }

# ---------------------------------------------------------------- verzoek ontsleutelen
try {
    $d = $env:Verzoek.Split('|')
    $sl = $rsa.Decrypt([Convert]::FromBase64String($d[0]), $true)
    $iv = [Convert]::FromBase64String($d[1]); $ct = [Convert]::FromBase64String($d[2])
    $h = New-Object System.Security.Cryptography.HMACSHA256(, $sl[32..63])
    if ([Convert]::ToBase64String($h.ComputeHash([byte[]]($iv + $ct))) -ne $d[3]) { throw 'waarmerk klopt niet' }
    $aes = [System.Security.Cryptography.Aes]::Create(); $aes.Key = $sl[0..31]; $aes.IV = $iv; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
    $v = [Text.Encoding]::UTF8.GetString($aes.CreateDecryptor().TransformFinalBlock($ct, 0, $ct.Length)) | ConvertFrom-Json
} catch { Write-Output "FOUT: het verzoek kon niet worden gelezen ($($_.Exception.Message)). Koppel de Orbi opnieuw in de app."; exit 1 }
if ($v.exp -lt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) { Write-Output 'FOUT: dit verzoek is verlopen.'; exit 1 }
$gebruiktF = Join-Path $map 'gebruikt.txt'
$gebruikt = @(); if (Test-Path $gebruiktF) { $gebruikt = @(Get-Content $gebruiktF | Select-Object -Last 500) }
if ($gebruikt -contains $v.nr) { Write-Output 'FOUT: dit verzoek is al uitgevoerd.'; exit 1 }
($gebruikt + $v.nr) | Set-Content $gebruiktF

# ---------------------------------------------------------------- Orbi benaderen
if (-not ('JdOrbi' -as [type])) {   # eigen certificaat van de Orbi toestaan (alleen dit proces, alleen het lokale netwerk)
    Add-Type @"
using System.Net; using System.Net.Security; using System.Security.Cryptography.X509Certificates;
public static class JdOrbi { static bool Ja(object s, X509Certificate c, X509Chain h, SslPolicyErrors e) { return true; }
  public static void Aan() { ServicePointManager.ServerCertificateValidationCallback = new RemoteCertificateValidationCallback(Ja); ServicePointManager.Expect100Continue = false; } }
"@
}
[JdOrbi]::Aan()
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls11 -bor [Net.SecurityProtocolType]::Tls
$ip = [string]$v.t
$id = Hash $ip
$uit = [ordered]@{ ok = $true; server = $env:COMPUTERNAME; results = @(); mac = ''; basis = ''; err = '' }
$script:koek = @{}; $script:webbasis = ''
function Vraag([string]$m, [string]$url, $body, [hashtable]$kop, [string]$soort, [int]$wacht = 30) {
    $w = [Net.HttpWebRequest]::Create($url)
    $w.Method = $m; $w.Timeout = $wacht * 1000; $w.ReadWriteTimeout = 60000; $w.KeepAlive = $false; $w.AllowAutoRedirect = $false; $w.Proxy = $null
    $w.UserAgent = 'Justdata beheer'
    foreach ($k in $kop.Keys) { $w.Headers.Add($k, $kop[$k]) }
    if ($script:koek.Count) { $w.Headers.Add('Cookie', (($script:koek.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join '; ')) }
    if ($null -ne $body) {
        $bytes = [Text.Encoding]::UTF8.GetBytes([string]$body)
        $w.ContentType = $soort; $s = $w.GetRequestStream(); $s.Write($bytes, 0, $bytes.Length); $s.Close()
    }
    try { $a = $w.GetResponse() } catch [Net.WebException] { $a = $_.Exception.Response; if (-not $a) { throw } }
    foreach ($c in @($a.Headers.GetValues('Set-Cookie'))) { if ($c -match '^\s*([^=;\s]+)=([^;]*)') { $script:koek[$Matches[1]] = $Matches[2] } }
    $r = @{ s = [int]$a.StatusCode; b = (New-Object IO.StreamReader($a.GetResponseStream(), [Text.Encoding]::UTF8)).ReadToEnd() }
    $a.Close()
    return $r
}
function Veilig([string]$t) { return [Security.SecurityElement]::Escape($t) }
function Soap([string]$dienst, [string]$methode, $velden, [int]$wacht = 40) {
    $urn = "urn:NETGEAR-ROUTER:service:$dienst"
    $p = ''; if ($velden) { foreach ($x in $velden.PSObject.Properties) { $p += "<$($x.Name)>$(Veilig ([string]$x.Value))</$($x.Name)>`n" } }
    $blok = if ($methode -eq 'Authenticate') { "<Authenticate>`n$p</Authenticate>" } else { "<M1:$methode xmlns:M1=`"$urn`">`n$p</M1:$methode>" }
    $x = '<?xml version="1.0" encoding="utf-8" standalone="no"?><SOAP-ENV:Envelope xmlns:SOAPSDK1="http://www.w3.org/2001/XMLSchema" xmlns:SOAPSDK2="http://www.w3.org/2001/XMLSchema-instance" xmlns:SOAPSDK3="http://schemas.xmlsoap.org/soap/encoding/" xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"><SOAP-ENV:Header><SessionID>A7D88AE69687E58D9A00</SessionID></SOAP-ENV:Header><SOAP-ENV:Body>' + "`n$blok`n" + '</SOAP-ENV:Body></SOAP-ENV:Envelope>'
    return (Vraag 'POST' "$($script:basis)/soap/server_sa/" $x @{ SOAPAction = "$urn#$methode"; 'Cache-Control' = 'no-cache' } 'multipart/form-data' $wacht)
}
function Gelukt($r) { return ($r.s -eq 200 -and $r.b -match '<ResponseCode>\s*0*[0-3]?\s*</ResponseCode>') }
function Inloggen([string]$ww) {
    $script:koek = @{}
    $r = Soap 'DeviceConfig:1' 'SOAPLogin' ([pscustomobject]@{ Username = 'admin'; Password = $ww }) 20
    if ((Gelukt $r) -and $script:koek.Count) { return '' }
    $script:koek = @{}
    $r2 = Soap 'ParentalControl:1' 'Authenticate' ([pscustomobject]@{ NewUsername = 'admin'; NewPassword = $ww }) 20
    if (Gelukt $r2) { return '' }
    if ("$($r.b)$($r2.b)" -match '<ResponseCode>\s*401') { return 'wachtwoord' }   # alleen het antwoord van de Orbi zelf telt
    return "geen antwoord ($($r.s)/$($r2.s))"
}
function Web([string]$m, [string]$pad, $body) {   # beheerpagina's: gewone aanmelding; de eerste keer geeft de Orbi vaak alleen een cookie
    $kop = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("admin:$($script:ww)")) }
    $soort = 'application/x-www-form-urlencoded'
    $r = $null; $mis = ''
    $adressen = if ($script:webbasis) { @($script:webbasis) } else { @($script:basis, "https://$ip", "http://$ip") | Select-Object -Unique }
    foreach ($b in $adressen) {
        try {
            $r = Vraag $m "$b$pad" $body $kop $soort 40
            if ($r.s -eq 401 -and $m -eq 'GET') { $r = Vraag $m "$b$pad" $body $kop $soort 40 }
            if ($r.s -eq 200) { $script:webbasis = $b; return $r }
        } catch { $mis = $_.Exception.Message }
    }
    if (-not $r) { throw "De beheerpagina antwoordt niet. $mis" }
    return $r
}

$script:ww = if ($v.k) { [string]$v.k } else { Lees "$id.key" }
$mac = MacVan $ip
$uit.mac = $mac
$vast = if ($v.k) { $null } else { Lees "$id.mac" }
if (-not $script:ww) { $uit.ok = $false; $uit.err = 'Op deze computer staat geen wachtwoord van de Orbi: koppel hem opnieuw.' }
elseif (-not $mac) { $uit.ok = $false; $uit.err = "De Orbi ($ip) is vanaf $($env:COMPUTERNAME) niet te bereiken. Zit die computer op het netwerk van de klant?" }
elseif ($vast -and $vast -ne $mac) { $uit.ok = $false; $uit.err = "$($env:COMPUTERNAME) zit nu op een ander netwerk: op $ip zit een ander apparaat. Er is niets verstuurd." }
else {
    $kandidaten = @("https://${ip}:5555", "https://$ip", "http://${ip}:5000", "http://$ip")
    if ($v.basis) { $kandidaten = @([string]$v.basis) + @($kandidaten | Where-Object { $_ -ne $v.basis }) }
    $fout = 'geen verbinding'; $in = $false
    foreach ($b in $kandidaten) {
        $script:basis = $b
        try { $fout = Inloggen $script:ww } catch { if ($fout -ne 'wachtwoord') { $fout = $_.Exception.Message }; continue }
        if ($fout -eq '') { $in = $true; break }
        if ($fout -eq 'wachtwoord') { break }   # niet blijven proberen: de Orbi blokkeert na een paar pogingen
    }
    if (-not $in) {
        $uit.ok = $false
        $uit.err = if ($fout -eq 'wachtwoord') { 'De Orbi weigert het wachtwoord. Koppel hem opnieuw met het juiste beheerwachtwoord.' } else { "Inloggen op de Orbi lukt niet: $fout" }
    } else {
        $uit.basis = $script:basis
        if ($v.k) { Bewaar "$id.key" $script:ww; Bewaar "$id.mac" $mac }
        foreach ($r in @($v.reqs)) {
            $res = [ordered]@{ s = 0; b = ''; e = '' }
            try {
                if ($r.soort -eq 'soap') { $a = Soap $r.d $r.m $r.v }
                elseif ($r.soort -eq 'web') { $a = Web 'GET' $r.p $null }
                elseif ($r.soort -eq 'slaap') { Start-Sleep -Seconds ([Math]::Min(60, [int]$r.n)); $a = @{ s = 200; b = '' } }
                elseif ($r.soort -eq 'form') {
                    # Formulier van de Orbi zelf ophalen (het adres bevat een tijdstempel) en alleen versturen als het precies het bedoelde formulier is
                    $f = Web 'GET' $r.p $null
                    $act = [regex]::Match($f.b, '(?i)action\s*=\s*"(/apply\.cgi\?/[^"]+)"').Groups[1].Value
                    $heeft = @($r.eis | Where-Object { $f.b -notmatch ('(?i)name\s*=\s*\\?["'']?' + [regex]::Escape([string]$_) + '\b') }).Count -eq 0
                    if ($r.vlag -and $f.b -notmatch ('(?i)value\s*=\s*"?' + [regex]::Escape([string]$r.vlag) + '\b')) { $heeft = $false }
                    if ($f.s -ne 200 -or -not $act -or -not $heeft) { throw 'Dit model heeft een andere beheerpagina. Er is niets gewijzigd.' }
                    $velden = [ordered]@{}; foreach ($x in $r.v.PSObject.Properties) { $velden[$x.Name] = [string]$x.Value }
                    if ($r.zoek) {   # regelnummer van dit MAC-adres in de lijst op de pagina
                        $m = [regex]::Match($f.b, 'resevArray(\d+)\s*=\s*"[0-9.]+ ' + [regex]::Escape([string]$r.zoek) + '[ "]', 'IgnoreCase')
                        if (-not $m.Success) { throw 'Dit vaste IP-adres staat niet meer in de Orbi.' }
                        $velden[[string]$r.zoekveld] = $m.Groups[1].Value
                    }
                    $t = ($velden.GetEnumerator() | ForEach-Object { [Uri]::EscapeDataString($_.Key) + '=' + [Uri]::EscapeDataString($_.Value) }) -join '&'
                    $a = Web 'POST' ($act -replace ' ', '%20') $t
                    if ($a.s -ge 400) { throw "De Orbi weigerde de wijziging ($($a.s))." }
                } else { throw 'onbekend verzoek' }
                $res.s = $a.s; $res.b = $a.b
            } catch { $res.e = $_.Exception.Message }
            $uit.results += $res
            if ($r.stop -and ($res.e -or $res.s -ne 200)) { break }
        }
        try { if (-not $r.weg) { [void](Soap 'DeviceConfig:1' 'SOAPLogout' $null 8) } } catch { }   # anders kan een beheerder niet inloggen
    }
}
Antwoord $uit $v.pub.n $v.pub.e
