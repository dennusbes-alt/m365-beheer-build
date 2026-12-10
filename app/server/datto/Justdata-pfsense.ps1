<#
Datto RMM-component "Justdata pfSense" (PowerShell, draait als SYSTEM op een server van de klant in hetzelfde netwerk als de pfSense).
De app Justdata beheer leest en beheert hiermee de pfSense van een serveromgeving via de REST API van pfSense
(pakket pfSense-pkg-RESTAPI, v2), zonder dat de beheerkant van de pfSense open hoeft op internet.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Justdata pfSense", dit script plakken.
Variabelen (beide String, leeg als standaard):
  Actie    init | run
  Verzoek  (alleen bij run) versleuteld verzoek van de app

Beveiliging:
- init maakt op deze server eenmalig een RSA-sleutelpaar (2048). Het geheime deel staat versleuteld met DPAPI (LocalMachine) in
  C:\ProgramData\Justdata\pfsense, alleen leesbaar voor SYSTEM en Administrators. Het openbare deel gaat naar de app.
- Elk verzoek van de app is versleuteld voor deze server (RSA-OAEP + AES-256-CBC + HMAC-SHA256) en verloopt na 2 uur; een verzoek
  wordt maar een keer uitgevoerd. Datto ziet dus geen API-sleutel, wachtwoord of opdracht.
- De API-sleutel van de pfSense staat alleen op deze server (DPAPI), niet in Datto en niet in de app.
- Het eigen (niet-ondertekende) certificaat van de pfSense is prima: het wordt bij het koppelen vastgelegd (vingerafdruk); daarna
  wordt alleen die pfSense vertrouwd. Is de beheerkant op IP beperkt, dan moet het LAN-adres van deze server toegang hebben.
- Het antwoord gaat versleuteld terug met een sleutel die alleen de app op dat moment heeft: in de Datto-uitvoer staat niets leesbaars.
#>
$ErrorActionPreference = 'Stop'
trap { Write-Output ("FOUT: " + $_.Exception.Message + " (regel " + $_.InvocationInfo.ScriptLineNumber + ")"); exit 1 }
Add-Type -AssemblyName System.Security
$map = Join-Path $env:ProgramData 'Justdata\pfsense'
if ($env:JDPF_TESTMAP) { $map = $env:JDPF_TESTMAP; New-Item -ItemType Directory -Path $map -Force | Out-Null }   # alleen voor de test van de app
if (-not (Test-Path $map)) { New-Item -ItemType Directory -Path $map -Force | Out-Null }
# Rechten op SID (S-1-5-18 = SYSTEM, S-1-5-32-544 = Administrators), want op een Nederlandse Windows heten ze anders
# (SYSTEEM); elke keer opnieuw, zodat ook een eerder half gezette map wordt hersteld.
if (-not $env:JDPF_TESTMAP) { & icacls $map /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /inheritance:r *> $null }
function Bewaar([string]$naam, [byte[]]$data) {
    $p = [System.Security.Cryptography.ProtectedData]::Protect($data, $null, 'LocalMachine')
    [IO.File]::WriteAllBytes((Join-Path $map $naam), $p)
}
function Lees([string]$naam) {
    $f = Join-Path $map $naam
    if (-not (Test-Path $f)) { return $null }
    return [System.Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($f), $null, 'LocalMachine')
}
function Hash([string]$t) { $s = [System.Security.Cryptography.SHA256]::Create(); return (-join ($s.ComputeHash([Text.Encoding]::UTF8.GetBytes($t)) | ForEach-Object { $_.ToString('x2') })).Substring(0, 24) }

# ---- eigen sleutelpaar
# Sleutel in het geheugen en in de machine-store (SYSTEM heeft op sommige servers geen bruikbaar gebruikersprofiel voor sleutels);
# niets blijft in de Windows-sleutelopslag staan: het paar staat alleen versleuteld (DPAPI) in server.key.
$csp = New-Object System.Security.Cryptography.CspParameters
$csp.Flags = [System.Security.Cryptography.CspProviderFlags]::UseMachineKeyStore
$rsa = New-Object System.Security.Cryptography.RSACryptoServiceProvider(2048, $csp)
$rsa.PersistKeyInCsp = $false
$bestaand = Lees 'server.key'
if ($bestaand) { $rsa.FromXmlString([Text.Encoding]::UTF8.GetString($bestaand)) } else { Bewaar 'server.key' ([Text.Encoding]::UTF8.GetBytes($rsa.ToXmlString($true))) }

if ($env:Actie -eq 'init') {
    $p = $rsa.ExportParameters($false)
    Write-Output ("JDPF-PUB:" + [Convert]::ToBase64String($p.Modulus) + "|" + [Convert]::ToBase64String($p.Exponent) + "|" + $env:COMPUTERNAME)
    exit 0
}
if ($env:Actie -ne 'run') { Write-Output "FOUT: onbekende actie '$($env:Actie)'"; exit 1 }

# ---- verzoek ontsleutelen
try {
    $d = $env:Verzoek.Split('|')
    $sl = $rsa.Decrypt([Convert]::FromBase64String($d[0]), $true)
    $iv = [Convert]::FromBase64String($d[1]); $ct = [Convert]::FromBase64String($d[2]); $mac = [Convert]::FromBase64String($d[3])
    $h = New-Object System.Security.Cryptography.HMACSHA256(, $sl[32..63])
    $reken = $h.ComputeHash([byte[]]($iv + $ct))
    if ([Convert]::ToBase64String($reken) -ne [Convert]::ToBase64String($mac)) { throw 'waarmerk klopt niet' }
    $aes = [System.Security.Cryptography.Aes]::Create(); $aes.Key = $sl[0..31]; $aes.IV = $iv; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
    $plat = $aes.CreateDecryptor().TransformFinalBlock($ct, 0, $ct.Length)
    $v = [Text.Encoding]::UTF8.GetString($plat) | ConvertFrom-Json
} catch { Write-Output "FOUT: het verzoek kon niet worden gelezen ($($_.Exception.Message)). Koppel de pfSense opnieuw in de app."; exit 1 }
$nu = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
if ($v.exp -lt $nu) { Write-Output 'FOUT: dit verzoek is verlopen.'; exit 1 }
$gebruiktF = Join-Path $map 'gebruikt.txt'
$gebruikt = @(); if (Test-Path $gebruiktF) { $gebruikt = @(Get-Content $gebruiktF | Select-Object -Last 500) }
if ($gebruikt -contains $v.nr) { Write-Output 'FOUT: dit verzoek is al uitgevoerd.'; exit 1 }
($gebruikt + $v.nr) | Set-Content $gebruiktF

# ---- pfSense benaderen (certificaat vastpinnen)
if (-not ('JdPin' -as [type])) {
    Add-Type @"
using System; using System.Net; using System.Net.Security; using System.Security.Cryptography.X509Certificates;
public static class JdPin {
    public static string Pin = ""; public static string Gezien = "";
    public static bool Check(object s, X509Certificate c, X509Chain ch, SslPolicyErrors e) {
        if (c == null) return false; Gezien = c.GetCertHashString();
        return Pin == "" || string.Equals(Pin, Gezien, StringComparison.OrdinalIgnoreCase);
    }
    public static void Aan() { ServicePointManager.ServerCertificateValidationCallback = new RemoteCertificateValidationCallback(Check); }
}
"@
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
[JdPin]::Aan()
$doel = [string]$v.t
$id = Hash $doel
if ($v.k) { Bewaar "$id.key" ([Text.Encoding]::UTF8.GetBytes([string]$v.k)); Remove-Item (Join-Path $map "$id.pin") -ErrorAction SilentlyContinue }
$k = Lees "$id.key"
$pinB = Lees "$id.pin"
[JdPin]::Pin = if ($pinB) { [Text.Encoding]::UTF8.GetString($pinB) } else { '' }
$uit = [ordered]@{ ok = $true; server = $env:COMPUTERNAME; results = @(); pin = ''; err = '' }
if (-not $k) { $uit.ok = $false; $uit.err = 'geen API-sleutel op deze server: koppel de pfSense opnieuw' }
else {
    $sleutel = [Text.Encoding]::UTF8.GetString($k)
    $vorig = @{}   # antwoorden van eerdere stappen: '@@n:pad.naar.veld@@' in pad of body wordt daarmee ingevuld (bijv. refid van een nieuw certificaat)
    $vul = {
        param([string]$t)
        return [regex]::Replace($t, '"?@@(\d+):([A-Za-z0-9_.]+)@@"?', {
            param($m)
            $o = $vorig[[int]$m.Groups[1].Value]
            foreach ($n in $m.Groups[2].Value.Split('.')) { if ($null -ne $o) { $o = $o.$n } }
            if ($m.Value.StartsWith('"')) { return (ConvertTo-Json $o -Compress) } else { return [string]$o }
        })
    }
    $nr = -1
    $basis = $doel.TrimEnd('/')   # stuurt de pfSense door (http naar https), dan verder op dat adres
    foreach ($r in @($v.reqs)) {
        $nr++
        $res = [ordered]@{ s = 0; b = ''; e = '' }
        if ($r.als -ne $null -and -not ($vorig[[int]$r.als] -and $vorig[[int]$r.als].code -lt 300)) { $res.e = 'overgeslagen'; $uit.results += $res; continue }
        try {
            $pad = & $vul ([string]$r.p)
            $bytes = $null
            if ($null -ne $r.b) { $bytes = [Text.Encoding]::UTF8.GetBytes((& $vul ($r.b | ConvertTo-Json -Depth 20 -Compress))) }
            # Doorverwijzing zelf volgen: Windows maakt van een POST anders stilletjes een GET zonder inhoud. Alleen naar https op hetzelfde
            # adres, zodat de API-sleutel nooit ergens anders terechtkomt. Een doorverwezen opdracht is nog niet uitgevoerd.
            for ($poging = 0; $poging -lt 3; $poging++) {
                $w = [Net.HttpWebRequest]::Create($basis + $pad)
                $w.AllowAutoRedirect = $false
                $w.Method = $r.m; $w.Timeout = 60000; $w.ReadWriteTimeout = 120000; $w.Accept = 'application/json'
                $w.Headers.Add('X-API-Key', $sleutel)
                if ($null -ne $bytes) {
                    $w.ContentType = 'application/json'; $s = $w.GetRequestStream(); $s.Write($bytes, 0, $bytes.Length); $s.Close()
                }
                try { $a = $w.GetResponse() } catch [Net.WebException] { $a = $_.Exception.Response; if (-not $a) { throw } }
                if (@(301, 302, 307, 308) -notcontains [int]$a.StatusCode) { break }
                $van = New-Object Uri($basis + $pad); $naar = New-Object Uri($van, [string]$a.Headers['Location']); $a.Close()
                if ($naar.Scheme -ne 'https' -or $naar.Host -ne $van.Host -or $naar.PathAndQuery -ne $van.PathAndQuery -or $poging -eq 2) {
                    throw "de pfSense stuurt door naar $($naar.GetLeftPart([UriPartial]::Authority)); koppel hem opnieuw op dat adres"
                }
                $basis = $naar.GetLeftPart([UriPartial]::Authority)
            }
            $res.s = [int]$a.StatusCode
            $res.b = (New-Object IO.StreamReader($a.GetResponseStream(), [Text.Encoding]::UTF8)).ReadToEnd()
            $a.Close()
            try { $vorig[$nr] = $res.b | ConvertFrom-Json } catch { }
        } catch {
            $res.e = $_.Exception.Message
            if ($_.Exception.Message -match 'trust|vertrouw|SSL|TLS') { $res.e = 'het certificaat van de pfSense is veranderd of niet te controleren (koppel opnieuw als dat klopt)' }
        }
        $uit.results += $res
    }
    if ([JdPin]::Gezien -and -not $pinB) { Bewaar "$id.pin" ([Text.Encoding]::UTF8.GetBytes([JdPin]::Gezien)) }
    $uit.pin = [JdPin]::Gezien
}

# ---- antwoord versleutelen voor de app
$json = [Text.Encoding]::UTF8.GetBytes(($uit | ConvertTo-Json -Depth 6 -Compress))
$ms = New-Object IO.MemoryStream; $gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionMode]::Compress); $gz.Write($json, 0, $json.Length); $gz.Close()
$plat = $ms.ToArray()
$app = New-Object System.Security.Cryptography.RSACryptoServiceProvider
$ap = New-Object System.Security.Cryptography.RSAParameters
$ap.Modulus = [Convert]::FromBase64String($v.pub.n); $ap.Exponent = [Convert]::FromBase64String($v.pub.e); $app.ImportParameters($ap)
$nieuw = New-Object byte[] 64; [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($nieuw)
$aes = [System.Security.Cryptography.Aes]::Create(); $aes.Key = $nieuw[0..31]; $aes.GenerateIV(); $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
$ct = $aes.CreateEncryptor().TransformFinalBlock($plat, 0, $plat.Length)
$mac = (New-Object System.Security.Cryptography.HMACSHA256(, $nieuw[32..63])).ComputeHash([byte[]]($aes.IV + $ct))
$tekst = [Convert]::ToBase64String($app.Encrypt($nieuw, $true)) + '|' + [Convert]::ToBase64String($aes.IV) + '|' + [Convert]::ToBase64String($ct) + '|' + [Convert]::ToBase64String($mac)
Write-Output 'JDPF-RES:'
for ($i = 0; $i -lt $tekst.Length; $i += 2000) { Write-Output $tekst.Substring($i, [Math]::Min(2000, $tekst.Length - $i)) }
Write-Output 'JDPF-END'
