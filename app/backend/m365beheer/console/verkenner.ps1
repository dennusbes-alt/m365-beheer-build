# Verkenner van de Justdata console (v2.82). Wordt door de app via de versleutelde console gestart en draait naast de PowerShell van de console.
# Eigen versleuteld kanaal (zelfde opbouw als de console) voor opdrachten; bestanden gaan in versleutelde stukken van 1 MB, meerdere tegelijk.
param([string]$relay, [string]$sessie, [string]$token, [string]$boot, [string]$sleutelApp)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
[Net.ServicePointManager]::FindServicePoint([Uri]$relay).ConnectionLimit = 48   # de console zette hem op 8; lange aanvragen zouden elkaar dan blokkeren
[Net.ServicePointManager]::Expect100Continue = $false
Add-Type -AssemblyName System.Net.Http
Add-Type -AssemblyName System.Core
$utf8 = New-Object System.Text.UTF8Encoding($false)
$http = New-Object System.Net.Http.HttpClient
$http.Timeout = [TimeSpan]::FromSeconds(60)
$STUK = 1048576

function ConvertFrom-Hex([string]$h) { $b = New-Object byte[] ($h.Length / 2); for ($i = 0; $i -lt $b.Length; $i++) { $b[$i] = [Convert]::ToByte($h.Substring(2 * $i, 2), 16) }; , $b }
function Join-Bytes { $ms = New-Object IO.MemoryStream; foreach ($x in $args) { $ms.Write($x, 0, $x.Length) }; , $ms.ToArray() }
function Get-Mac([byte[]]$sleutel, [byte[]]$data) { $h = New-Object System.Security.Cryptography.HMACSHA256 (, $sleutel); try { , $h.ComputeHash($data) } finally { $h.Dispose() } }
function Test-Gelijk([byte[]]$a, [byte[]]$b) { if ($a.Length -ne $b.Length) { return $false }; $v = 0; for ($i = 0; $i -lt $a.Length; $i++) { $v = $v -bor ($a[$i] -bxor $b[$i]) }; $v -eq 0 }
function Get-Volgnr([long]$n) { $b = [BitConverter]::GetBytes($n); [Array]::Reverse($b); , $b }
function Protect-Bytes([byte[]]$kE, [byte[]]$kM, [byte[]]$kop, [byte[]]$in, [int]$len) {
    $aes = New-Object System.Security.Cryptography.AesCryptoServiceProvider
    $aes.KeySize = 256; $aes.Key = $kE; $aes.GenerateIV(); $iv = $aes.IV
    $ct = $aes.CreateEncryptor().TransformFinalBlock($in, 0, $len); $aes.Dispose()
    $uit = New-Object byte[] (48 + $ct.Length)
    [Buffer]::BlockCopy($iv, 0, $uit, 0, 16); [Buffer]::BlockCopy($ct, 0, $uit, 16, $ct.Length)
    $h = New-Object System.Security.Cryptography.HMACSHA256 (, $kM)
    [void]$h.TransformBlock($kop, 0, $kop.Length, $null, 0); [void]$h.TransformFinalBlock($uit, 0, 16 + $ct.Length)
    [Buffer]::BlockCopy($h.Hash, 0, $uit, 16 + $ct.Length, 32); $h.Dispose()
    , $uit
}
function Unprotect-Bytes([byte[]]$kE, [byte[]]$kM, [byte[]]$kop, [byte[]]$d) {
    if ($d.Length -lt 64) { throw 'kort' }
    $h = New-Object System.Security.Cryptography.HMACSHA256 (, $kM)
    [void]$h.TransformBlock($kop, 0, $kop.Length, $null, 0); [void]$h.TransformFinalBlock($d, 0, $d.Length - 32)
    $mac = New-Object byte[] 32; [Buffer]::BlockCopy($d, $d.Length - 32, $mac, 0, 32)
    $goed = Test-Gelijk $mac $h.Hash; $h.Dispose()
    if (-not $goed) { throw 'waarmerk' }
    $iv = New-Object byte[] 16; [Buffer]::BlockCopy($d, 0, $iv, 0, 16)
    $aes = New-Object System.Security.Cryptography.AesCryptoServiceProvider
    $aes.KeySize = 256; $aes.Key = $kE; $aes.IV = $iv
    $x = $aes.CreateDecryptor().TransformFinalBlock($d, 16, $d.Length - 48); $aes.Dispose()
    , $x
}

# ------------------------------------------------------------ sleutels
$kopP = [byte[]](0x45, 0x43, 0x4B, 0x31, 0x20, 0, 0, 0)
$pubApp = [Convert]::FromBase64String($sleutelApp)
$ec = New-Object System.Security.Cryptography.ECDiffieHellmanCng 256
$ec.KeyDerivationFunction = [System.Security.Cryptography.ECDiffieHellmanKeyDerivationFunction]::Hash
$ec.HashAlgorithm = [System.Security.Cryptography.CngAlgorithm]::Sha256
$pubHier = New-Object byte[] 64; [Array]::Copy($ec.PublicKey.ToByteArray(), 8, $pubHier, 0, 64)
$g = $ec.DeriveKeyMaterial([System.Security.Cryptography.CngKey]::Import((Join-Bytes $kopP $pubApp), [System.Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob))
$bind = Join-Bytes ($utf8.GetBytes($sessie)) $pubHier $pubApp
$k = @{}; foreach ($n in 'app-enc', 'app-mac', 'dev-enc', 'dev-mac', 'app-fenc', 'app-fmac', 'dev-fenc', 'dev-fmac') { $k[$n] = Get-Mac $g (Join-Bytes ($utf8.GetBytes($n)) $bind) }
$ec.Dispose()

# ------------------------------------------------------------ bestandsacties (elk in een eigen runspace, zodat bladeren nooit op kopieren wacht)
$acties = {
    param([string]$json)
    $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
    $o = ConvertFrom-Json $json
    function Pad([string]$p) {
        if ($p -notmatch '^[A-Za-z]:\\' -and $p -notmatch '^\\\\[^\\?.]+\\[^\\]+') { throw 'Dit is geen geldig pad.' }
        if ($p.IndexOf([char]0) -ge 0 -or $p.Substring(2) -match '[*?"<>|:]') { throw 'Het pad bevat ongeldige tekens.' }
        [IO.Path]::GetFullPath($p)
    }
    function Naam([string]$n) { $n = $n.Trim(); if (-not $n -or $n -in '.', '..' -or $n.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0) { throw 'Deze naam kan niet: \ / : * ? " < > | mogen er niet in staan.' }; $n }
    function Item([IO.FileSystemInfo]$f) {
        $map = $f -is [IO.DirectoryInfo]; $a = [int]$f.Attributes; $t = 0L
        try { $t = [long]($f.LastWriteTimeUtc - [DateTime]'1970-01-01').TotalSeconds } catch { }
        $s = -1L; if (-not $map) { try { $s = $f.Length } catch { } }
        "$($f.Name)`t$([int]$map)`t$s`t$t`t$($a -band 0x407)"   # 1 alleen-lezen, 2 verborgen, 4 systeem, 0x400 koppeling
    }
    function Bestaat([string]$p) { [IO.File]::Exists($p) -or [IO.Directory]::Exists($p) }
    function Vrij([string]$p) { if (-not (Bestaat $p)) { return $p }; $m = [IO.Path]::GetDirectoryName($p); $e = if ([IO.Directory]::Exists($p)) { '' } else { [IO.Path]::GetExtension($p) }; $b = [IO.Path]::GetFileName($p); if ($e) { $b = $b.Substring(0, $b.Length - $e.Length) }; for ($i = 2; $i -lt 10000; $i++) { $q = Join-Path $m "$b ($i)$e"; if (-not (Bestaat $q)) { return $q } }; throw 'Geen vrije naam gevonden.' }
    function Beschermd([string]$p) {
        $q = $p.TrimEnd('\')
        $vast = @($env:SystemDrive, $env:windir, "$env:windir\System32", "$env:windir\SysWOW64", $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, "$env:SystemDrive\Users") + @([IO.DriveInfo]::GetDrives() | ForEach-Object { $_.Name.TrimEnd('\') })
        if ($q -in $vast -or $q -like "$env:windir\System32\*" -or $q -like "$env:windir\WinSxS*") { throw "$p hoort bij Windows en kan hier niet worden verwijderd, verplaatst of hernoemd." }
    }
    function Weg([string]$p) {   # nooit door een koppeling (junction) heen verwijderen
        $f = if ([IO.Directory]::Exists($p)) { New-Object IO.DirectoryInfo $p } else { New-Object IO.FileInfo $p }
        if (-not $f.Exists) { throw "$p bestaat niet meer." }
        if ($f -is [IO.DirectoryInfo]) { if (-not ([int]$f.Attributes -band 0x400)) { foreach ($x in $f.GetFileSystemInfos()) { Weg $x.FullName } }; if ([int]$f.Attributes -band 1) { $f.Attributes = 'Directory' }; [IO.Directory]::Delete($f.FullName, $false) }
        else { if ([int]$f.Attributes -band 1) { $f.Attributes = 'Normal' }; $f.Delete() }
    }
    function Kopie([string]$v, [string]$n) {
        if ([IO.Directory]::Exists($v)) {
            if ([int](New-Object IO.DirectoryInfo $v).Attributes -band 0x400) { return }
            [void][IO.Directory]::CreateDirectory($n); foreach ($x in (New-Object IO.DirectoryInfo $v).GetFileSystemInfos()) { Kopie $x.FullName (Join-Path $n $x.Name) }
        } else { [IO.File]::Copy($v, $n, $false) }
    }
    function Inpakken([string[]]$paden, [string]$zip) {
        Add-Type -AssemblyName System.IO.Compression; $over = New-Object System.Collections.ArrayList; $n = 0
        $fs = [IO.File]::Open($zip, 'CreateNew', 'ReadWrite', 'None'); $z = New-Object IO.Compression.ZipArchive ($fs, [IO.Compression.ZipArchiveMode]::Create, $false, [Text.Encoding]::UTF8)
        try {
            $rij = New-Object System.Collections.Queue; foreach ($p in $paden) { $rij.Enqueue(@($p, [IO.Path]::GetFileName($p.TrimEnd('\')))) }
            while ($rij.Count) {
                $w = $rij.Dequeue()
                try {
                    if ([IO.Directory]::Exists($w[0])) {
                        $d = New-Object IO.DirectoryInfo $w[0]; if ([int]$d.Attributes -band 0x400) { [void]$over.Add($w[0]); continue }
                        $in = $d.GetFileSystemInfos(); if (-not $in.Count) { [void]$z.CreateEntry($w[1] + '/') }
                        foreach ($x in $in) { if ($x.FullName -ne $zip) { $rij.Enqueue(@($x.FullName, ($w[1] + '/' + $x.Name))) } }
                    } else {
                        $b = [IO.File]::Open($w[0], 'Open', 'Read', 'ReadWrite, Delete')
                        try { $e = $z.CreateEntry($w[1], [IO.Compression.CompressionLevel]::Fastest); $t = [IO.File]::GetLastWriteTime($w[0]); if ($t.Year -ge 1980 -and $t.Year -lt 2107) { $e.LastWriteTime = $t }; $u = $e.Open(); try { $b.CopyTo($u, 1048576) } finally { $u.Dispose() } } finally { $b.Dispose() }
                        $n++
                    }
                } catch { [void]$over.Add($w[0]) }
            }
        } finally { $z.Dispose(); $fs.Dispose() }
        @{ n = $n; over = @($over | Select-Object -First 20); overN = $over.Count }
    }
    function Service($s, $uitgesteld) {
        @{ n = "$($s.Name)"; d = "$($s.DisplayName)"; s = "$($s.State)"; m = "$($s.StartMode)"; v = [int]$uitgesteld.ContainsKey("$($s.Name)"); u = "$($s.StartName)"; p = "$($s.PathName)"; b = "$($s.Description)"; i = [int]$s.ProcessId }
    }
    function Sleutel([string]$p, [bool]$schrijf) {   # HKLM\..., HKU\..., HKCR\..., HKCC\... (altijd het 64-bits register)
        # NIET $p.Split('\', 2): PowerShell 5 maakt van de 2 een extra scheidingsteken en opent dan een te hoge sleutel
        $i = $p.IndexOf([char]92); $kop = if ($i -lt 0) { $p } else { $p.Substring(0, $i) }; $rest = if ($i -lt 0) { '' } else { $p.Substring($i + 1) }
        $h = @{ HKLM = 'LocalMachine'; HKU = 'Users'; HKCR = 'ClassesRoot'; HKCC = 'CurrentConfig' }[$kop]
        if (-not $h) { throw 'Onbekend deel van het register.' }
        $b = [Microsoft.Win32.RegistryKey]::OpenBaseKey($h, [Microsoft.Win32.RegistryView]::Registry64)
        if (-not $rest) { return $b }
        $k = $b.OpenSubKey($rest, $schrijf); if (-not $k) { throw "De sleutel $p bestaat niet (meer)." }; $k
    }
    function Waarde($k, [string]$n) {
        $soort = "$($k.GetValueKind($n))"; $w = $k.GetValue($n, $null, 'DoNotExpandEnvironmentNames'); $x = $null; $lang = 0
        switch ($soort) {
            'DWord' { $x = "$([BitConverter]::ToUInt32([BitConverter]::GetBytes([int]$w), 0))" }
            'QWord' { $x = "$([BitConverter]::ToUInt64([BitConverter]::GetBytes([long]$w), 0))" }
            'MultiString' { $x = @($w | ForEach-Object { "$_" }) }
            { $_ -in 'String', 'ExpandString' } { $x = "$w"; if ($x.Length -gt 100000) { $lang = $x.Length; $x = $x.Substring(0, 100000) } }
            default { $bb = if ($w -is [byte[]]) { $w } else { [byte[]]@() }; $lang = $bb.Length; $x = if ($bb.Length) { [BitConverter]::ToString($bb, 0, [Math]::Min($bb.Length, 8192)).Replace('-', '') } else { '' } }
        }
        @{ n = $n; k = $soort; w = $x; lang = $lang }
    }
    $r = @{}
    try {
        switch ([string]$o.a) {
            'start' {
                $r.schijven = @([IO.DriveInfo]::GetDrives() | ForEach-Object { $x = @{ p = $_.Name; soort = "$($_.DriveType)"; klaar = $_.IsReady }; if ($_.IsReady) { $x.naam = $_.VolumeLabel; $x.groot = $_.TotalSize; $x.vrij = $_.AvailableFreeSpace; $x.fs = $_.DriveFormat }; $x })
                $wie = ''; try { $wie = "$((Get-CimInstance Win32_ComputerSystem).UserName)" } catch { }
                $prof = @(); try { $prof = @(Get-CimInstance Win32_UserProfile -Filter 'Special=False' | Where-Object { $_.LocalPath -and [IO.Directory]::Exists($_.LocalPath) } | Sort-Object LastUseTime -Descending | Select-Object -First 15) } catch { }
                $huidig = ''; if ($wie) { try { $huidig = (New-Object Security.Principal.NTAccount $wie).Translate([Security.Principal.SecurityIdentifier]).Value } catch { } }
                $r.profielen = @($prof | ForEach-Object {
                        $p = $_.LocalPath; $m = @{}
                        foreach ($w in @('Desktop', 'Bureaublad'), @('Downloads', 'Downloads'), @('Personal', 'Documenten')) {
                            $q = ''; try { $sl = [Microsoft.Win32.Registry]::Users.OpenSubKey("$($_.SID)\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"); if ($sl) { $naam = if ($w[0] -eq 'Downloads') { '{374DE290-123F-4565-9164-39C4925E467B}' } else { $w[0] }; $q = [string]$sl.GetValue($naam, '', 'DoNotExpandEnvironmentNames'); $sl.Close() } } catch { }
                            $q = $q -replace '(?i)%USERPROFILE%', $p.Replace('$', '$$'); $std = Join-Path $p $(if ($w[0] -eq 'Personal') { 'Documents' } else { $w[0] })
                            if (-not $q -or $q -match '%' -or -not [IO.Directory]::Exists($q)) { $q = $std }
                            if ([IO.Directory]::Exists($q)) { $m[$w[1]] = $q }
                        }
                        @{ p = $p; naam = [IO.Path]::GetFileName($p); nu = ($huidig -and $_.SID -eq $huidig); m = $m } })
                $r.wie = $wie
            }
            'ls' {
                $p = Pad $o.p; $d = New-Object IO.DirectoryInfo $p; if (-not $d.Exists) { throw "De map $p bestaat niet (meer)." }
                $l = New-Object System.Collections.ArrayList; $meer = $false
                foreach ($f in $d.EnumerateFileSystemInfos()) { if ($l.Count -ge 20000) { $meer = $true; break }; [void]$l.Add((Item $f)) }
                $r.p = $p; $r.l = ($l -join "`n"); $r.meer = $meer
                try { $s = New-Object IO.DriveInfo $p; $r.vrij = $s.AvailableFreeSpace } catch { }
            }
            'mkdir' { $p = Join-Path (Pad $o.p) (Naam $o.naam); if (Bestaat $p) { throw 'Er bestaat al een bestand of map met deze naam.' }; [void][IO.Directory]::CreateDirectory($p); $r.p = $p }
            'mkpad' { foreach ($x in @($o.l)) { [void][IO.Directory]::CreateDirectory((Pad $x)) } }
            'naam' { $p = Pad $o.p; Beschermd $p; $n = Join-Path ([IO.Path]::GetDirectoryName($p)) (Naam $o.naam); if ((Bestaat $n) -and $n -ne $p) { throw 'Er bestaat al een bestand of map met deze naam.' }; if ([IO.Directory]::Exists($p)) { if ($n -ieq $p) { [IO.Directory]::Move($p, "$p.jd"); $p = "$p.jd" }; [IO.Directory]::Move($p, $n) } else { [IO.File]::Move($p, $n) }; $r.p = $n }
            'weg' { $f = @(); $n = 0; foreach ($x in @($o.l)) { try { $p = Pad $x; Beschermd $p; Weg $p; $n++ } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $f += "$([IO.Path]::GetFileName("$x")): $($e.Message)" } }; $r.n = $n; $r.f = @($f) }
            { $_ -in 'kopie', 'zet' } {
                $doel = Pad $o.p; $f = @(); $n = 0; if (-not [IO.Directory]::Exists($doel)) { throw 'De doelmap bestaat niet.' }
                foreach ($x in @($o.l)) {
                    try {
                        $p = Pad $x; $q = Join-Path $doel ([IO.Path]::GetFileName($p.TrimEnd('\')))
                        if (("$doel\").StartsWith("$p\", 'OrdinalIgnoreCase')) { throw 'een map kan niet in zichzelf' }
                        if ($o.a -eq 'zet') {
                            Beschermd $p; if ($q -ieq $p) { continue }; $q = Vrij $q
                            if ([IO.Directory]::Exists($p)) { if ([IO.Path]::GetPathRoot($p) -ieq [IO.Path]::GetPathRoot($q)) { [IO.Directory]::Move($p, $q) } else { Kopie $p $q; Weg $p } } else { [IO.File]::Move($p, $q) }
                        } else { Kopie $p (Vrij $q) }
                        $n++
                    } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $f += "$([IO.Path]::GetFileName("$x")): $($e.Message)" }
                }
                $r.n = $n; $r.f = @($f)
            }
            'zip' { $doel = Vrij (Join-Path (Pad $o.p) (Naam $o.naam)); $z = Inpakken @(@($o.l) | ForEach-Object { Pad $_ }) $doel; $r.p = $doel; $r.n = $z.n; $r.over = $z.over; $r.overN = $z.overN }
            'ziptemp' { $doel = Join-Path ([IO.Path]::GetTempPath()) ("jdconsole-" + [Guid]::NewGuid().ToString('N') + '.zip'); try { $z = Inpakken @(@($o.l) | ForEach-Object { Pad $_ }) $doel } catch { try { [IO.File]::Delete($doel) } catch { }; throw }; $r.p = $doel; $r.n = $z.n; $r.over = $z.over; $r.overN = $z.overN; $r.groot = (New-Object IO.FileInfo $doel).Length }
            'unzip' {
                Add-Type -AssemblyName System.IO.Compression; $p = Pad $o.p; $doel = Vrij (Join-Path ([IO.Path]::GetDirectoryName($p)) ([IO.Path]::GetFileNameWithoutExtension($p))); [void][IO.Directory]::CreateDirectory($doel); $basis = [IO.Path]::GetFullPath("$doel\"); $n = 0
                $fs = [IO.File]::OpenRead($p); $z = $null
                try { $z = New-Object IO.Compression.ZipArchive ($fs, [IO.Compression.ZipArchiveMode]::Read)
                    foreach ($e in $z.Entries) { $q = [IO.Path]::GetFullPath((Join-Path $doel $e.FullName)); if (-not $q.StartsWith($basis, 'OrdinalIgnoreCase')) { throw 'Het zipbestand bevat een onveilig pad; uitpakken gestopt.' }
                        if ($e.FullName -match '[\\/]$') { [void][IO.Directory]::CreateDirectory($q) } else { [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($q)); $in = $e.Open(); try { $u = [IO.File]::Open($q, 'CreateNew'); try { $in.CopyTo($u, 1048576) } finally { $u.Dispose() } } finally { $in.Dispose() }; $n++ } }
                } finally { if ($z) { $z.Dispose() }; $fs.Dispose() }
                $r.p = $doel; $r.n = $n
            }
            'info' {
                $n = 0L; $m = 0L; $g = 0L; $f = 0; $tot = [DateTime]::UtcNow.AddSeconds(60); $rij = New-Object System.Collections.Queue; foreach ($x in @($o.l)) { $rij.Enqueue((Pad $x)) }
                while ($rij.Count -and [DateTime]::UtcNow -lt $tot) { $p = $rij.Dequeue(); try { if ([IO.Directory]::Exists($p)) { $m++; $d = New-Object IO.DirectoryInfo $p; if (-not ([int]$d.Attributes -band 0x400)) { foreach ($x in $d.EnumerateFileSystemInfos()) { if ($x -is [IO.DirectoryInfo]) { $rij.Enqueue($x.FullName) } else { $n++; $g += $x.Length } } } } else { $n++; $g += (New-Object IO.FileInfo $p).Length } } catch { $f++ } }
                $r.bestanden = $n; $r.mappen = $m; $r.groot = $g; $r.fouten = $f; $r.deel = ($rij.Count -gt 0)
                if (@($o.l).Count -eq 1) { $p = Pad @($o.l)[0]; $i = Get-Item -LiteralPath $p -Force; $r.gemaakt = $i.CreationTime.ToString('dd-MM-yyyy HH:mm'); $r.gewijzigd = $i.LastWriteTime.ToString('dd-MM-yyyy HH:mm'); try { $ac = Get-Acl -LiteralPath $p; $r.eigenaar = "$($ac.Owner)"; $r.rechten = @($ac.Access | Select-Object -First 25 | ForEach-Object { "$($_.IdentityReference): $(if ($_.AccessControlType -eq 'Deny') { 'geweigerd ' })$($_.FileSystemRights)" } | Select-Object -Unique) } catch { }; if ($i -is [IO.FileInfo]) { try { $r.versie = "$($i.VersionInfo.FileVersion)"; $r.bedrijf = "$($i.VersionInfo.CompanyName)" } catch { } } }
            }
            'zoek' {
                $q = "$($o.q)"; $l = New-Object System.Collections.ArrayList; $tot = [DateTime]::UtcNow.AddSeconds(45); $rij = New-Object System.Collections.Queue; $rij.Enqueue((Pad $o.p)); $mask = if ($q -match '[*?]') { (New-Object System.Management.Automation.WildcardPattern ($q, [System.Management.Automation.WildcardOptions]::IgnoreCase)) } else { $null }
                while ($rij.Count -and $l.Count -lt 1000 -and [DateTime]::UtcNow -lt $tot) { $p = $rij.Dequeue(); try { foreach ($x in (New-Object IO.DirectoryInfo $p).EnumerateFileSystemInfos()) { $past = if ($mask) { $mask.IsMatch($x.Name) } else { $x.Name.IndexOf($q, [StringComparison]::OrdinalIgnoreCase) -ge 0 }; if ($past) { [void]$l.Add((Item $x) + "`t$p"); if ($l.Count -ge 1000) { break } }; if ($x -is [IO.DirectoryInfo] -and -not ([int]$x.Attributes -band 0x400)) { $rij.Enqueue($x.FullName) } } } catch { } }
                $r.l = ($l -join "`n"); $r.meer = ($rij.Count -gt 0 -or $l.Count -ge 1000)
            }
            'lees' {
                $p = Pad $o.p; $fs = [IO.File]::Open($p, 'Open', 'Read', 'ReadWrite, Delete'); try { $n = [int][Math]::Min(262144, $fs.Length); $b = New-Object byte[] $n; $w = 0; while ($w -lt $n) { $c = $fs.Read($b, $w, $n - $w); if (-not $c) { break }; $w += $c }; $r.groot = $fs.Length } finally { $fs.Dispose() }
                $utf16 = $w -ge 2 -and (($b[0] -eq 255 -and $b[1] -eq 254) -or ($b[0] -eq 254 -and $b[1] -eq 255)); if (-not $utf16 -and [Array]::IndexOf($b, [byte]0, 0, $w) -ge 0) { $r.binair = $true } else { $sr = New-Object IO.StreamReader ((New-Object IO.MemoryStream ($b, 0, $w)), [Text.Encoding]::Default, $true); $x = $sr.ReadToEnd(); if (-not $utf16) { try { $x = (New-Object Text.UTF8Encoding($false, $true)).GetString($b, 0, $w).TrimStart([char]0xFEFF) } catch { } }; $r.x = $x }
            }
            'rdp' {
                $ts = 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server'; $w = Get-ItemProperty "$ts\WinStations\RDP-Tcp"; $r.poort = [int]$w.PortNumber
                $r.aan = ([int](Get-ItemProperty $ts).fDenyTSConnections -eq 0); try { $bel = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services' -ErrorAction Stop; if ($null -ne $bel.fDenyTSConnections) { $r.aan = ([int]$bel.fDenyTSConnections -eq 0) } } catch { }
                $c = New-Object Net.Sockets.TcpClient; try { $r.poortOpen = $c.ConnectAsync('127.0.0.1', $r.poort).Wait(3000) -and $c.Connected } catch { $r.poortOpen = $false } finally { $c.Close() }
                $r.server = ([int](Get-CimInstance Win32_OperatingSystem).ProductType -ne 1); $r.sessies = @()
                try { $r.sessies = @(& "$env:windir\System32\quser.exe" 2>$null | Select-Object -Skip 1 | ForEach-Object { ($_ -replace '^[>\s]+', '' -replace '\s{2,}', ' - ').Trim() } | Where-Object { $_ } | Select-Object -First 12) } catch { }
            }
            # ---- v2.88: services en register (zelfde versleutelde kanaal als de verkenner)
            'svc' {
                $uit = @{}; try { foreach ($x in @(Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\*' -Name DelayedAutostart -ErrorAction SilentlyContinue)) { if ([int]$x.DelayedAutostart -eq 1) { $uit[$x.PSChildName] = 1 } } } catch { }
                $r.l = @(Get-CimInstance Win32_Service | ForEach-Object { Service $_ $uit })
            }
            'svcdo' {
                Add-Type -AssemblyName System.ServiceProcess
                $n = "$($o.p)"; if (-not $n -or $n -match "['""\\/]") { throw 'Onbekende service.' }
                $sc = New-Object System.ServiceProcess.ServiceController $n; try { [void]$sc.Status } catch { throw "De service $n bestaat niet (meer)." }
                $t = [TimeSpan]::FromSeconds(60)
                try {
                    switch ("$($o.naam)") {
                        'start' { if ("$($sc.Status)" -ne 'Running') { $sc.Start(); $sc.WaitForStatus('Running', $t) } }
                        'stop' { if ("$($sc.Status)" -ne 'Stopped') { $sc.Stop(); $sc.WaitForStatus('Stopped', $t) } }
                        'herstart' { if ("$($sc.Status)" -ne 'Stopped') { $sc.Stop(); $sc.WaitForStatus('Stopped', $t) }; $sc.Start(); $sc.WaitForStatus('Running', $t) }
                        { $_ -in 'auto', 'uitgesteld', 'handmatig', 'uit' } {
                            $m = @{ auto = 'auto'; uitgesteld = 'delayed-auto'; handmatig = 'demand'; uit = 'disabled' }["$($o.naam)"]
                            $u = & "$env:windir\System32\sc.exe" config "$n" start= $m 2>&1; if ($LASTEXITCODE) { throw "Opstarttype wijzigen lukte niet: $(($u | Out-String).Trim())" }
                        }
                        default { throw 'Onbekende actie.' }
                    }
                } catch [System.ServiceProcess.TimeoutException] { $sc.Refresh(); throw "De service reageerde niet binnen 60 seconden (nu: $($sc.Status))." }
                $uit = @{}; try { if ([int](Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Services\$n" -Name DelayedAutostart -ErrorAction Stop).DelayedAutostart -eq 1) { $uit[$n] = 1 } } catch { }
                $r.s = Service (Get-CimInstance Win32_Service -Filter "Name='$n'") $uit
            }
            'regls' {
                $k = Sleutel $o.p $false
                try {
                    $sub = @($k.GetSubKeyNames()); $r.meer = $sub.Count -gt 20000; $r.sub = @($sub | Select-Object -First 20000)
                    $r.w = @($k.GetValueNames() | Select-Object -First 5000 | ForEach-Object { Waarde $k $_ })
                } finally { $k.Close() }
                if ($o.p -eq 'HKU') { $r.labels = @{}; foreach ($s in $r.sub) { try { $r.labels[$s] = (New-Object Security.Principal.SecurityIdentifier ($s -replace '_Classes$', '')).Translate([Security.Principal.NTAccount]).Value + $(if ($s -like '*_Classes') { ' (Classes)' } else { '' }) } catch { } } }
            }
            'regzet' {
                $k = Sleutel $o.p $true; $n = "$($o.naam)"
                try {
                    $namen = @($k.GetValueNames())
                    if ($o.oud -ne $null -and "$($o.oud)" -cne $n -and $namen -contains $n) { throw 'Er bestaat al een waarde met deze naam.' }
                    if ($o.nieuw -and $namen -contains $n) { throw 'Er bestaat al een waarde met deze naam.' }
                    $van = if ($o.oud -ne $null) { "$($o.oud)" } else { $n }
                    if ($namen -contains $van) { $r.oud = Waarde $k $van }
                    switch ("$($o.soort)") {
                        'String' { $k.SetValue($n, [string]$o.w, 'String') }
                        'ExpandString' { $k.SetValue($n, [string]$o.w, 'ExpandString') }
                        'MultiString' { $k.SetValue($n, [string[]]@(@($o.w) | Where-Object { $null -ne $_ } | ForEach-Object { "$_" }), 'MultiString') }
                        'DWord' { $k.SetValue($n, [BitConverter]::ToInt32([BitConverter]::GetBytes([uint32]"$($o.w)"), 0), 'DWord') }
                        'QWord' { $k.SetValue($n, [BitConverter]::ToInt64([BitConverter]::GetBytes([uint64]"$($o.w)"), 0), 'QWord') }
                        'Binary' { $h = "$($o.w)"; $b = New-Object byte[] ($h.Length / 2); for ($i = 0; $i -lt $b.Length; $i++) { $b[$i] = [Convert]::ToByte($h.Substring(2 * $i, 2), 16) }; $k.SetValue($n, [byte[]]$b, 'Binary') }
                        default { throw 'Onbekend soort waarde.' }
                    }
                    if ($o.oud -ne $null -and "$($o.oud)" -cne $n -and $namen -contains "$($o.oud)") { $k.DeleteValue("$($o.oud)", $false) }
                    $r.nu = Waarde $k $n
                } finally { $k.Close() }
            }
            'regnieuw' {
                $k = Sleutel $o.p $true; $n = "$($o.naam)"
                try { if (@($k.GetSubKeyNames()) -contains $n) { throw 'Er bestaat al een sleutel met deze naam.' }; $k.CreateSubKey($n).Close() } finally { $k.Close() }
                $r.p = "$($o.p)\$n"
            }
            'regweg' {
                if ($o.naam -eq 'sleutel') {   # hele sleutel: eerst een reservekopie (.reg) op de computer zelf
                    $p = "$($o.p)"; $i = $p.LastIndexOf('\'); $ouder = $p.Substring(0, $i); $naam = $p.Substring($i + 1)
                    $map = Join-Path $env:ProgramData 'Justdata\Registerbackup'; [void][IO.Directory]::CreateDirectory($map)
                    $f = Join-Path $map ((Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + ($naam -replace '[^\w\-]', '_') + '.reg')
                    $u = & "$env:windir\System32\reg.exe" export "$p" "$f" /y /reg:64 2>&1; if ($LASTEXITCODE) { throw "De reservekopie lukte niet, dus de sleutel is niet verwijderd: $(($u | Out-String).Trim())" }
                    $k = Sleutel $ouder $true; try { $k.DeleteSubKeyTree($naam, $true) } finally { $k.Close() }
                    $r.backup = $f
                } else {
                    $k = Sleutel $o.p $true; $f = @(); $n = 0; $oud = @()
                    try { foreach ($x in @($o.l)) { try { $oud += Waarde $k "$x"; $k.DeleteValue("$x", $true); $n++ } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $f += "$($x): $($e.Message)" } } } finally { $k.Close() }
                    $r.n = $n; $r.f = @($f); $r.oud = @($oud)
                }
            }
            'regzoek' {   # sleutelnamen, waardenamen en tekstwaarden onder een sleutel (max 45 s, 500 treffers)
                $q = "$($o.q)"; $l = New-Object System.Collections.ArrayList; $tot = [DateTime]::UtcNow.AddSeconds(45); $rij = New-Object System.Collections.Queue; $rij.Enqueue("$($o.p)")
                $past = { param($t) $t -and $t.IndexOf($q, [StringComparison]::OrdinalIgnoreCase) -ge 0 }
                while ($rij.Count -and $l.Count -lt 500 -and [DateTime]::UtcNow -lt $tot) {
                    $p = $rij.Dequeue()
                    try {
                        $k = Sleutel $p $false
                        try {
                            foreach ($v in $k.GetValueNames()) { $w = $null; try { $w = $k.GetValue($v, $null, 'DoNotExpandEnvironmentNames') } catch { }; $tw = if ($w -is [string]) { $w } elseif ($w -is [string[]]) { $w -join ' ' } else { '' }; if ((& $past $v) -or (& $past $tw)) { [void]$l.Add(@{ p = $p; n = $v; t = $tw.Substring(0, [Math]::Min(200, $tw.Length)) }) } }
                            foreach ($s in $k.GetSubKeyNames()) { if (& $past $s) { [void]$l.Add(@{ p = "$p\$s"; s = 1 }) }; $rij.Enqueue("$p\$s") }
                        } finally { $k.Close() }
                    } catch { }
                }
                $r.l = @($l | Select-Object -First 500); $r.meer = ($rij.Count -gt 0 -or $l.Count -ge 500)
            }
            # ---- v2.96: Windows-logboeken (Logboeken; alleen lezen)
            'evtlogs' {
                $r.l = @(Get-WinEvent -ListLog * -ErrorAction SilentlyContinue | Where-Object { $_.RecordCount -gt 0 } | ForEach-Object {
                        @{ n = "$($_.LogName)"; c = [long]$_.RecordCount; g = [long]$_.FileSize; t = $(if ($_.LastWriteTime) { $_.LastWriteTime.ToString('yyyy-MM-ddTHH:mm:ss') } else { '' }); aan = [bool]$_.IsEnabled } })
            }
            'evt' {
                $log = "$($o.p)"; if (-not $log) { throw 'Kies een logboek.' }
                $max = [int]$o.max; if ($max -lt 1 -or $max -gt 2000) { $max = 500 }
                $f = @{ LogName = $log }
                if ([double]$o.uren -gt 0) { $f.StartTime = (Get-Date).AddHours(-[double]$o.uren) }
                $lv = @(@($o.lv) | Where-Object { "$_" -match '^\d$' } | ForEach-Object { [int]$_ })
                $audit = @(@($o.audit) | Where-Object { $_ })   # Beveiliging: 'ok' (geslaagd) en/of 'fout' (mislukt)
                if ($lv.Count -and $lv.Count -lt 5) { if ($lv -contains 4) { $lv += 0 }; $f.Level = [int[]]$lv }
                if ($audit.Count -eq 1) { $f.Keywords = [long]$(if ($audit[0] -eq 'fout') { 4503599627370496 } else { 9007199254740992 }) }
                # bron: deel van de naam (bijv. Disk, Kerberos); niet in het filter van Windows, dat eist de exacte geregistreerde naam
                $bron = @("$($o.bron)" -split '[,;]' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
                $ids = @("$($o.id)" -split '[,; ]+' | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ })
                if ($ids.Count) { $f.Id = [int[]]$ids }
                $q = "$($o.q)".Trim(); $haal = if ($q -or $bron.Count) { [Math]::Min(20000, $max * 20) } else { $max }
                $ev = @(); try { $ev = @(Get-WinEvent -FilterHashtable $f -MaxEvents $haal -ErrorAction Stop) } catch { if ("$($_.FullyQualifiedErrorId)" -notlike 'NoMatchingEventsFound*' -and "$($_.Exception.Message)" -notmatch 'No events were found|Er zijn geen gebeurtenissen|do not write events') { throw } }
                $l = New-Object System.Collections.ArrayList; $gezien = 0
                foreach ($e in $ev) {
                    $gezien++
                    if ($bron.Count) { $pn = "$($e.ProviderName)"; if (-not @($bron | Where-Object { $pn.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 }).Count) { continue } }
                    $m = $null; try { $m = $e.FormatDescription() } catch { }
                    if (-not $m) { try { $m = $e.Message } catch { } }
                    if (-not $m) { $m = (@($e.Properties | ForEach-Object { "$($_.Value)" }) -join ' | ') }
                    if ($q -and "$($e.ProviderName) $($e.Id) $m".IndexOf($q, [StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
                    $kw = [long]0; try { $kw = [long]$e.Keywords } catch { }
                    $a = if ($kw -band 4503599627370496) { 'fout' } elseif ($kw -band 9007199254740992) { 'ok' } else { '' }
                    $cat = ''; try { $cat = "$($e.TaskDisplayName)" } catch { }
                    $u = ''; if ($e.UserId) { try { $u = $e.UserId.Translate([Security.Principal.NTAccount]).Value } catch { $u = "$($e.UserId)" } }
                    if ($m.Length -gt 8000) { $m = $m.Substring(0, 8000) + ' ...' }
                    [void]$l.Add(@{ r = [long]$e.RecordId; t = $e.TimeCreated.ToString('yyyy-MM-ddTHH:mm:ss'); l = [int]$e.Level; a = $a; id = [int]$e.Id; b = "$($e.ProviderName)"; k = $cat; u = $u; c = "$($e.MachineName)"; m = "$m" })
                    if ($l.Count -ge $max) { break }
                }
                $r.l = @($l); $r.meer = ($l.Count -ge $max -or (($q -or $bron.Count) -and $ev.Count -ge $haal)); $r.doorzocht = $gezien
            }
            # ---- v2.171: schijfruimte (wat neemt ruimte in) en netwerkscan; niets installeren, alleen lezen
            'schijven' {
                $r.l = @([IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -in 'Fixed', 'Removable' -and $_.IsReady } | ForEach-Object { @{ p = $_.Name.TrimEnd('\'); n = "$($_.VolumeLabel)"; g = [long]$_.TotalSize; v = [long]$_.TotalFreeSpace; f = "$($_.DriveFormat)" } })
            }
            'ruimtestand' { $s = [AppDomain]::CurrentDomain.GetData('jdRuimte'); if ($s) { foreach ($q in 'n', 'm', 'g', 'fase') { $r[$q] = $s[$q] } } else { $r.fase = '' } }
            'ruimtestop' { $s = [AppDomain]::CurrentDomain.GetData('jdRuimte'); if ($s) { $s.stop = $true } }
            'ruimte' {
                $top = (Pad "$($o.p)").TrimEnd('\'); if (-not [IO.Directory]::Exists("$top\")) { throw 'Deze map of schijf bestaat niet (meer).' }
                $s = [hashtable]::Synchronized(@{ n = 0L; m = 0L; g = 0L; fase = 'meten'; stop = $false }); [AppDomain]::CurrentDomain.SetData('jdRuimte', $s)
                # OneDrive- en SharePoint-synchronisatiemappen: als laatste en met een tijdslimiet (Windows haalt mappen die nog niet lokaal staan eerst van internet)
                $wolk = @(); try { foreach ($q in Get-ChildItem 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager' -ErrorAction Stop) { $u = Get-Item "$($q.PSPath)\UserSyncRoots" -ErrorAction SilentlyContinue; if ($u) { foreach ($w in $u.GetValueNames()) { $wolk += "$($u.GetValue($w))".TrimEnd('\') } } } } catch { }
                $wolk = [string[]]@($wolk | Where-Object { $_ } | Select-Object -Unique)
                $snel = $true
                if (-not ('JdSchijf1' -as [type])) { try { Add-Type -TypeDefinition @"
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text; using System.Threading;
public class JdSchijf1 {
  [StructLayout(LayoutKind.Sequential, Pack = 4, CharSet = CharSet.Unicode)] struct FD { public uint a; public long c, l, w; public uint hi, lo, r0, r1; [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string n; [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 14)] public string s; }
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr FindFirstFileExW(string p, int lvl, out FD d, int op, IntPtr f, int fl);
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool FindNextFileW(IntPtr h, out FD d);
  [DllImport("kernel32.dll")] static extern bool FindClose(IntPtr h);
  class M { public string N; public M O; public long G, W, T; public int C, D, I; public bool S; }
  class B { public string N; public M O; public long G, T; }
  public long Bestanden, Mappen, Bytes, Dicht, Overgeslagen; public volatile bool Stop; public int WolkSec = 45;
  M top; List<B> groot = new List<B>(); List<M> alle = new List<M>(); Stack<M> rij = new Stack<M>(), later = new Stack<M>(); int bezig; object lk = new object(); HashSet<string> sync; List<Thread> dr = new List<Thread>(); DateTime wolkTot = DateTime.MaxValue; bool dicht;
  static string Pad(M m) { var l = new List<string>(); while (m != null) { l.Add(m.N); m = m.O; } l.Reverse(); return string.Join("\\", l.ToArray()); }
  void Werk() {
    var mijn = new List<B>(); long drempel = 1048575;
    while (true) {
      M m;
      lock (lk) {
        while (true) {
          if (Stop) break;
          if (rij.Count > 0) break;
          if (bezig == 0) { if (later.Count == 0) break; if (wolkTot == DateTime.MaxValue) wolkTot = DateTime.UtcNow.AddSeconds(WolkSec); if (DateTime.UtcNow > wolkTot) { Overgeslagen += later.Count; later.Clear(); break; } rij.Push(later.Pop()); break; }
          if (later.Count > 0 && wolkTot != DateTime.MaxValue) { if (DateTime.UtcNow > wolkTot) { Overgeslagen += later.Count; later.Clear(); continue; } rij.Push(later.Pop()); break; }
          Monitor.Wait(lk, 100);
        }
        if (Stop || rij.Count == 0) { if (!dicht) groot.AddRange(mijn); Monitor.PulseAll(lk); return; }
        m = rij.Pop(); bezig++; m.I = alle.Count; alle.Add(m);
      }
      var sub = new List<M>(); FD d; string p = Pad(m); IntPtr h = FindFirstFileExW(@"\\?\" + p + @"\*", 1, out d, 0, IntPtr.Zero, 2);
      if (h == new IntPtr(-1)) h = FindFirstFileExW(@"\\?\" + p + @"\*", 0, out d, 0, IntPtr.Zero, 0);
      if (h == new IntPtr(-1)) Interlocked.Increment(ref Dicht);
      else try { do {
          if ((d.a & 16) != 0) { if (d.n == "." || d.n == "..") continue;
            if ((d.a & 0x400) != 0 && (d.r0 == 0xA0000003 || d.r0 == 0xA000000C)) continue;
            var x = new M { N = d.n, O = m, S = m.S }; if (!x.S && sync.Count > 0 && sync.Contains(p + "\\" + d.n)) x.S = true; sub.Add(x); }
          else { long g = ((long)d.hi << 32) + d.lo; m.C++; if (d.w > m.T) m.T = d.w;
            if ((d.a & 0x401000) != 0) m.W += g;
            else { m.G += g; if (g > drempel) { mijn.Add(new B { N = d.n, O = m, G = g, T = d.w }); if (mijn.Count > 2000) { mijn.Sort((x, y) => y.G.CompareTo(x.G)); mijn.RemoveRange(500, mijn.Count - 500); drempel = mijn[499].G; } } } }
        } while (!Stop && FindNextFileW(h, out d)); } finally { FindClose(h); }
      Interlocked.Add(ref Bestanden, m.C); Interlocked.Increment(ref Mappen); Interlocked.Add(ref Bytes, m.G);
      lock (lk) { foreach (var x in sub) (x.S ? later : rij).Push(x); bezig--; Monitor.PulseAll(lk); }
    }
  }
  public void Begin(string w, string[] s, int n) { sync = new HashSet<string>(s, StringComparer.OrdinalIgnoreCase); top = new M { N = w }; foreach (var q in s) if ((w + "\\").StartsWith(q + "\\", StringComparison.OrdinalIgnoreCase)) top.S = true; rij.Push(top); for (int i = 0; i < n; i++) { var t = new Thread(Werk); t.IsBackground = true; dr.Add(t); t.Start(); } }
  public bool Klaar() { foreach (var t in dr) if (t.IsAlive) return false; return true; }
  static long Sec(long t) { return t <= 0 ? 0 : (t - 116444736000000000L) / 10000000L; }
  static string Net(string n) { return n.Replace('\t', ' ').Replace('\n', ' ').Replace('\r', ' '); }
  public string[] Uit(int mm, int mb) {
    lock (lk) { dicht = true; }
    for (int i = alle.Count - 1; i > 0; i--) { var m = alle[i]; var o = m.O; o.G += m.G; o.W += m.W; o.C += m.C; o.D += m.D + 1; if (m.T > o.T) o.T = m.T; }
    var l = new List<M>(alle); l.Sort((x, y) => { int c = y.G.CompareTo(x.G); return c != 0 ? c : x.I.CompareTo(y.I); }); if (l.Count > mm) l.RemoveRange(mm, l.Count - mm);
    var a = new StringBuilder(); foreach (var m in l) a.Append(m.I).Append('\t').Append(m.O == null ? -1 : m.O.I).Append('\t').Append(Net(m.N)).Append('\t').Append(m.G).Append('\t').Append(m.C).Append('\t').Append(m.D).Append('\t').Append(m.W).Append('\t').Append(Sec(m.T)).Append('\n');
    groot.Sort((x, y) => y.G.CompareTo(x.G)); var b = new StringBuilder(); for (int i = 0; i < groot.Count && i < mb; i++) b.Append(groot[i].G).Append('\t').Append(Sec(groot[i].T)).Append('\t').Append(Net(Pad(groot[i].O) + "\\" + groot[i].N)).Append('\n');
    return new string[] { a.ToString(), b.ToString() };
  }
}
"@ } catch { $snel = $false } }
                if ($o.q -eq 'traag') { $snel = $false }
                $t0 = [DateTime]::UtcNow; $tot = $t0.AddMinutes(12)
                if ($snel) {
                    $j = New-Object JdSchijf1; $j.Begin($top, $wolk, [Math]::Max(2, [Math]::Min(4, [Environment]::ProcessorCount)))
                    $gestopt = $null; try { while (-not $j.Klaar()) { if ($s.stop -or [DateTime]::UtcNow -gt $tot) { $j.Stop = $true; if (-not $gestopt) { $gestopt = [DateTime]::UtcNow } elseif (([DateTime]::UtcNow - $gestopt).TotalSeconds -gt 3) { break } }; $s.n = $j.Bestanden; $s.m = $j.Mappen; $s.g = $j.Bytes; [Threading.Thread]::Sleep(200) } } finally { $half = $j.Stop; $j.Stop = $true }
                    $s.fase = 'tellen'; $u = $j.Uit(4000, 300); $r.l = $u[0]; $r.b = $u[1]; $r.n = $j.Bestanden; $r.m = $j.Mappen; $r.g = $j.Bytes; $r.dicht = $j.Dicht; $r.over = $j.Overgeslagen; $r.half = $half
                } else {   # mag de computer niets samenstellen (streng beleid), dan dezelfde meting in gewone PowerShell: trager
                    $pn = New-Object 'System.Collections.Generic.List[string]'; $po = New-Object 'System.Collections.Generic.List[int]'; $pg = New-Object 'System.Collections.Generic.List[long]'; $pc = New-Object 'System.Collections.Generic.List[int]'; $pw = New-Object 'System.Collections.Generic.List[long]'; $pd = New-Object 'System.Collections.Generic.List[int]'
                    $pn.Add($top); $po.Add(-1); $pg.Add(0); $pc.Add(0); $pw.Add(0); $pd.Add(0); $gr = New-Object System.Collections.ArrayList; $dr = 1048576L; $dicht = 0; $over = 0; $half = $false
                    for ($i = 0; $i -lt $pn.Count; $i++) {
                        if ($s.stop -or [DateTime]::UtcNow -gt $tot) { $half = $true; break }
                        $g = 0L; $c = 0; $w = 0L; $d = $pn[$i]; if ($wolk.Count -and $wolk -contains $d) { $over++; continue }
                        try { foreach ($x in (New-Object IO.DirectoryInfo "$d\").EnumerateFileSystemInfos()) { $a = [int]$x.Attributes
                                if ($a -band 16) { if (-not ($a -band 0x400)) { $pn.Add("$d\$($x.Name)"); $po.Add($i); $pg.Add(0); $pc.Add(0); $pw.Add(0); $pd.Add(0) } }
                                else { $c++; $z = $x.Length; if ($a -band 0x401000) { $w += $z } else { $g += $z; if ($z -gt $dr) { [void]$gr.Add([pscustomobject]@{ g = $z; t = [long]($x.LastWriteTimeUtc - [DateTime]'1970-01-01').TotalSeconds; p = "$d\$($x.Name)" }); if ($gr.Count -gt 2000) { $gr = [System.Collections.ArrayList]@($gr | Sort-Object g -Descending | Select-Object -First 300); $dr = $gr[299].g } } } } } } catch { $dicht++ }
                        $pg[$i] = $g; $pc[$i] = $c; $pw[$i] = $w; $s.n += $c; $s.m = $i + 1; $s.g += $g
                    }
                    for ($i = $pn.Count - 1; $i -gt 0; $i--) { $q = $po[$i]; $pg[$q] += $pg[$i]; $pc[$q] += $pc[$i]; $pw[$q] += $pw[$i]; $pd[$q] += $pd[$i] + 1 }
                    $r.l = (@(0..($pn.Count - 1) | Sort-Object @{ e = { $pg[$_] }; Descending = $true }, @{ e = { $_ } } | Select-Object -First 4000 | ForEach-Object { "$_`t$($po[$_])`t$(if ($_) { [IO.Path]::GetFileName($pn[$_]) } else { $top })`t$($pg[$_])`t$($pc[$_])`t$($pd[$_])`t$($pw[$_])`t0" }) -join "`n")
                    $r.b = (@($gr | Sort-Object g -Descending | Select-Object -First 300 | ForEach-Object { "$($_.g)`t$($_.t)`t$($_.p)" }) -join "`n"); $r.n = $s.n; $r.m = $s.m; $r.g = $pg[0]; $r.dicht = $dicht; $r.over = $over; $r.half = $half; $r.traag = $true
                }
                $r.sec = [Math]::Round(([DateTime]::UtcNow - $t0).TotalSeconds, 1); $s.fase = 'klaar'
                try { $di = New-Object IO.DriveInfo $top.Substring(0, 2); $r.totaal = [long]$di.TotalSize; $r.vrij = [long]$di.TotalFreeSpace } catch { }
            }
            'netten' {
                $r.l = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object { "$($_.OperationalStatus)" -eq 'Up' -and "$($_.NetworkInterfaceType)" -notin 'Loopback', 'Tunnel' } | ForEach-Object {
                        $n = $_; $e = $n.GetIPProperties(); $gw = "$(@($e.GatewayAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' -and "$($_.Address)" -ne '0.0.0.0' })[0].Address)"
                        foreach ($a in $e.UnicastAddresses) { if ($a.Address.AddressFamily -eq 'InterNetwork' -and "$($a.Address)" -notlike '169.254.*') { @{ ip = "$($a.Address)"; mask = "$($a.IPv4Mask)"; gw = $gw; n = "$($n.Name)"; d = "$($n.Description)"; mac = ($n.GetPhysicalAddress().ToString() -replace '(..)(?!$)', '$1:') } } } })
            }
            'netscan' {
                $l = @($o.l); if ($l.Count -lt 1 -or $l.Count -gt 1024) { throw 'Scan hooguit 1024 adressen per keer.' }
                $h = @{}; $nu = { param($taken, $ms) $tot = [DateTime]::UtcNow.AddMilliseconds($ms); while ([DateTime]::UtcNow -lt $tot -and @($taken | Where-Object { -not $_.IsCompleted }).Count) { [Threading.Thread]::Sleep(20) } }
                foreach ($ronde in 1, 2) {
                    $open = @($l | Where-Object { -not $h.ContainsKey($_) })
                    for ($i = 0; $i -lt $open.Count; $i += 128) {
                        $deel = @($open[$i..([Math]::Min($i + 127, $open.Count - 1))]); $p = @($deel | ForEach-Object { $q = New-Object Net.NetworkInformation.Ping; @{ ip = $_; q = $q; t = $q.SendPingAsync($_, 900) } })
                        & $nu @($p | ForEach-Object { $_.t }) 2500
                        foreach ($x in $p) { if ($x.t.IsCompleted -and -not $x.t.IsFaulted -and "$($x.t.Result.Status)" -eq 'Success') { $h[$x.ip] = @{ ip = $x.ip; ms = [long]$x.t.Result.RoundtripTime; ping = $true; mac = ''; naam = ''; p = @() } }; try { $x.q.Dispose() } catch { } }
                    }
                }
                # wie ping blokkeert, antwoordt in het eigen netwerk toch op ARP
                $wil = @{}; foreach ($x in $l) { $wil[$x] = $true }
                foreach ($x in @(& "$env:windir\System32\arp.exe" -a 2>$null)) { if ($x -match '^\s+(\d+\.\d+\.\d+\.\d+)\s+((?:[0-9a-f]{2}-){5}[0-9a-f]{2})\s' -and $wil[$matches[1]] -and $matches[2] -notmatch '^(ff-ff|01-00-5e|00-00-00-00)') { $ip = $matches[1]; $mac = $matches[2].ToUpper() -replace '-', ':'; if (-not $h.ContainsKey($ip)) { $h[$ip] = @{ ip = $ip; ms = -1L; ping = $false; naam = ''; p = @() } }; $h[$ip].mac = $mac } }
                foreach ($n in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) { foreach ($a in $n.GetIPProperties().UnicastAddresses) { $ip = "$($a.Address)"; if ($h.ContainsKey($ip) -and $a.Address.AddressFamily -eq 'InterNetwork') { $h[$ip].mac = $n.GetPhysicalAddress().ToString() -replace '(..)(?!$)', '$1:'; $h[$ip].zelf = $true; $h[$ip].naam = $env:COMPUTERNAME } } }
                $ips = @($h.Keys)
                # namen: DNS van de klant en daarna de Windows-naam (NetBIOS)
                $dns = @($ips | ForEach-Object { @{ ip = $_; t = [Net.Dns]::GetHostEntryAsync($_) } }); & $nu @($dns | ForEach-Object { $_.t }) 5000
                foreach ($x in $dns) { if ($x.t.IsCompleted -and -not $x.t.IsFaulted -and -not $x.t.IsCanceled) { $n = "$($x.t.Result.HostName)"; if ($n -and $n -ne $x.ip) { $h[$x.ip].naam = $n } } }
                try {
                    $udp = New-Object Net.Sockets.UdpClient 0; $udp.Client.IOControl(-1744830452, [byte[]](0, 0, 0, 0), $null) | Out-Null
                    $vraag = [byte[]](@(0x4A, 0x44, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0x20, 0x43, 0x4B) + @(0x41) * 30 + @(0, 0, 0x21, 0, 1))
                    foreach ($ip in @($ips | Where-Object { -not $h[$_].naam })) { try { [void]$udp.Send($vraag, $vraag.Length, $ip, 137) } catch { } }
                    $tot = [DateTime]::UtcNow.AddMilliseconds(1800)
                    while ([DateTime]::UtcNow -lt $tot) { if (-not $udp.Available) { [Threading.Thread]::Sleep(20); continue }
                        $van = New-Object Net.IPEndPoint ([Net.IPAddress]::Any, 0); $b = $udp.Receive([ref]$van); $ip = "$($van.Address)"
                        if ($b.Length -gt 57 -and $h.ContainsKey($ip)) { for ($i = 0; $i -lt $b[56] -and 57 + 18 * $i + 17 -lt $b.Length; $i++) { $q = 57 + 18 * $i; if ($b[$q + 15] -eq 0 -and -not ($b[$q + 16] -band 0x80)) { $h[$ip].naam = [Text.Encoding]::ASCII.GetString($b, $q, 15).Trim(); break } } } }
                } catch { } finally { if ($udp) { $udp.Close() } }
                # open diensten
                $w = @(foreach ($ip in $ips) { foreach ($po in 80, 443, 445, 3389, 22, 9100) { , @($ip, $po) } })
                for ($i = 0; $i -lt $w.Count; $i += 240) {
                    $deel = @(foreach ($x in $w[$i..([Math]::Min($i + 239, $w.Count - 1))]) { $c = New-Object Net.Sockets.TcpClient; @{ x = $x; c = $c; t = $c.ConnectAsync($x[0], $x[1]) } }); & $nu @($deel | ForEach-Object { $_.t }) 1200
                    foreach ($x in $deel) { if ($x.t.IsCompleted -and -not $x.t.IsFaulted -and $x.c.Connected) { $h[$x.x[0]].p += $x.x[1] }; try { $x.c.Close() } catch { } }
                }
                $r.l = @($h.Values); $r.n = $l.Count
            }
            'bestaat' { $r.l = @(@($o.l) | Where-Object { Bestaat (Pad $_) }) }
            default { throw 'Onbekende actie.' }
        }
        $r.ok = $true
    } catch {
        $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; $m = $e.Message
        if ($e -is [UnauthorizedAccessException]) { $m = "Geen toegang: $m" }
        $r = @{ ok = $false; fout = $m }
    }
    ConvertTo-Json $r -Depth 6 -Compress
}
$pool = [RunspaceFactory]::CreateRunspacePool(1, 5); $pool.Open()
$loopt = @{}          # id -> actie die bezig is
$xfer = @{}           # id -> overdracht
$uitRij = New-Object System.Collections.Queue
function Add-Uit([hashtable]$o) { $uitRij.Enqueue((ConvertTo-Json $o -Compress)) }
function Send-Antwoord([string]$id, [string]$json) {   # groot antwoord: gecomprimeerd, in delen
    $b = $utf8.GetBytes($json)
    if ($b.Length -lt 3000) { Add-Uit @{ t = 'r'; id = $id; i = 0; n = 1; x = $json }; return }
    $ms = New-Object IO.MemoryStream; $z = New-Object IO.Compression.GZipStream ($ms, [IO.Compression.CompressionMode]::Compress); $z.Write($b, 0, $b.Length); $z.Dispose()
    $t = [Convert]::ToBase64String($ms.ToArray()); $n = [int][Math]::Ceiling($t.Length / 60000)
    for ($i = 0; $i -lt $n; $i++) { Add-Uit @{ t = 'r'; id = $id; i = $i; n = $n; z = 1; x = $t.Substring($i * 60000, [Math]::Min(60000, $t.Length - $i * 60000)) } }
}
function Start-Post([hashtable]$d) {
    $d['s'] = $sessie; $d['t'] = $token; $d['r'] = 'd'
    $http.PostAsync($relay, (New-Object System.Net.Http.StringContent ((ConvertTo-Json $d -Compress), $utf8, 'application/json')))
}
function Read-Post($taak) { $r = $taak.Result; $t = $r.Content.ReadAsStringAsync().Result; $o = $null; if ($t) { $o = ConvertFrom-Json $t }; @{ code = [int]$r.StatusCode; d = $o } }
function Start-Stuk([string]$a, [string]$x, [long]$i, $bytes, [string]$weg, [bool]$snel) {
    $q = New-Object System.Net.Http.HttpRequestMessage ([System.Net.Http.HttpMethod]::Post, $relay)
    $q.Headers.Add('X-Console', "$a.$sessie.$token.d.$x.$i"); if ($weg) { $q.Headers.Add('X-Weg', $weg) }; if ($snel) { $q.Headers.Add('X-Snel', '1') }
    $q.Content = if ($bytes) { New-Object System.Net.Http.ByteArrayContent (, $bytes) } else { New-Object System.Net.Http.ByteArrayContent (, (New-Object byte[] 0)) }
    $q.Content.Headers.ContentType = New-Object System.Net.Http.Headers.MediaTypeHeaderValue 'application/octet-stream'
    $http.SendAsync($q)
}
function Get-Kop([string]$x, [long]$i) { , (Join-Bytes ($utf8.GetBytes($x)) (Get-Volgnr $i)) }
function Get-Fout($e) { while ($e.InnerException) { $e = $e.InnerException }; $e.Message }
function Stop-Xfer([string]$id, [string]$fout) {
    $x = $xfer[$id]; if (-not $x) { return }; $xfer.Remove($id)
    try { $x.fs.Dispose() } catch { }
    if ($x.soort -eq 'op' -and $x.deel) { try { [IO.File]::Delete($x.deel) } catch { } }
    if ($x.soort -eq 'neer' -and $x.temp) { try { [IO.File]::Delete($x.pad) } catch { } }
    if ($fout) { Add-Uit @{ t = 'x'; id = $id; fout = $fout } }
}
function Start-Xfer($o) {
    $id = [string]$o.x
    if ($id -notmatch '^[0-9a-f]{16}$' -or $xfer.ContainsKey($id)) { return }
    try {
        $p = [string]$o.p
        if ($p -notmatch '^[A-Za-z]:\\' -and $p -notmatch '^\\\\[^\\?.]+\\[^\\]+') { throw 'Dit is geen geldig pad.' }
        if ($p.Substring(2) -match '[*?"<>|:]') { throw 'De naam bevat tekens die Windows niet toestaat.' }
        $p = [IO.Path]::GetFullPath($p)
        if ($o.a -eq 'neer') {
            $temp = [bool]$o.temp -and ([IO.Path]::GetFileName($p) -match '^jdconsole-[0-9a-f]{32}\.zip$')
            $fs = New-Object IO.FileStream ($p, 'Open', 'Read', 'ReadWrite, Delete', 4096)
            $n = [long][Math]::Ceiling($fs.Length / $STUK)
            $xfer[$id] = @{ soort = 'neer'; pad = $p; fs = $fs; n = $n; groot = $fs.Length; v = 0L; af = 0L; taken = @{}; temp = $temp; wacht = [DateTime]::MinValue; mis = 0 }
            Add-Uit @{ t = 'x'; id = $id; groot = $fs.Length; n = $n }
        } else {
            $groot = [long]$o.groot; $best = [IO.File]::Exists($p)
            if ([IO.Directory]::Exists($p)) { throw 'Er bestaat al een map met deze naam.' }
            if ($best -and $o.mode -eq 'beide') { $e = [IO.Path]::GetExtension($p); $b = $p.Substring(0, $p.Length - $e.Length); for ($i = 2; [IO.File]::Exists("$b ($i)$e"); $i++) { }; $p = "$b ($i)$e" }
            elseif ($best -and $o.mode -ne 'over') { throw 'Dit bestand bestaat al.' }
            try { $sch = New-Object IO.DriveInfo $p; if ($sch.AvailableFreeSpace -lt $groot + 104857600) { throw 'Er is te weinig ruimte op de schijf.' } } catch [ArgumentException] { }
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($p))
            $deel = "$p.$id.jddeel"; $fs = New-Object IO.FileStream ($deel, 'CreateNew', 'ReadWrite', 'None', 4096); $fs.SetLength($groot)
            $n = [long][Math]::Ceiling($groot / $STUK)
            $xfer[$id] = @{ soort = 'op'; pad = $p; deel = $deel; fs = $fs; n = $n; groot = $groot; v = 0L; af = 0L; taken = @{}; weg = (New-Object System.Collections.ArrayList); tijd = [string]$o.tijd; laatst = [DateTime]::UtcNow; mis = 0 }
            Add-Uit @{ t = 'x'; id = $id; p = $p; n = $n }
        }
    } catch { Add-Uit @{ t = 'x'; id = $id; fout = (Get-Fout $_.Exception) } }
}
function Step-Xfer([string]$id) {   # een ronde: klare verzoeken verwerken, nieuwe starten. Geeft $true als er iets gebeurde
    $x = $xfer[$id]; $druk = $false; $nu = [DateTime]::UtcNow
    foreach ($i in @($x.taken.Keys)) {
        $w = $x.taken[$i]; if (-not $w.t.IsCompleted) { continue }
        $x.taken.Remove($i); $druk = $true; $code = 0; $data = $null
        try { $h = $w.t.Result; $code = [int]$h.StatusCode; if ($code -eq 200 -and $x.soort -eq 'op') { $data = $h.Content.ReadAsByteArrayAsync().Result }; $h.Dispose() } catch { }
        if ($code -eq 404) { $script:eind = 'de sessie is weg'; return $true }
        if ($x.soort -eq 'neer') {
            if ($code -eq 200) { $x.af++; $x.mis = 0 }
            else { if ($code -ne 429) { $x.mis++ }; $x.taken[$i] = @{ t = $null; b = $w.b; na = $nu.AddMilliseconds([Math]::Min(3000, 250 * (1 + $x.mis))) } }
        } elseif ($code -eq 200 -and $data.Length -ge 64) {
            $p = Unprotect-Bytes $k['app-fenc'] $k['app-fmac'] (Get-Kop $id $i) $data   # klopt het niet: alles stoppen (catch in de hoofdlus)
            $moet = [Math]::Min([long]$STUK, $x.groot - $i * $STUK); if ($p.Length -ne $moet) { throw 'maat' }
            try { [void]$x.fs.Seek($i * $STUK, 'Begin'); $x.fs.Write($p, 0, $p.Length) } catch { Stop-Xfer $id (Get-Fout $_.Exception); return $true }
            $x.af++; $x.mis = 0; $x.laatst = $nu; [void]$x.weg.Add($i)
        } elseif ($code -eq 204) { $x.taken[$i] = @{ t = $null; na = $nu } }
        else { $x.mis++; $x.taken[$i] = @{ t = $null; na = $nu.AddMilliseconds([Math]::Min(3000, 250 * $x.mis)) } }
        if ($x.mis -gt 40) { Stop-Xfer $id 'De verbinding is te slecht; de overdracht is gestopt.'; return $true }
    }
    if ($x.soort -eq 'op' -and ($nu - $x.laatst).TotalMinutes -gt 5) { Stop-Xfer $id 'Er kwam 5 minuten niets binnen; de overdracht is gestopt.'; return $true }
    foreach ($i in @($x.taken.Keys)) { $w = $x.taken[$i]; if (-not $w.t -and $nu -ge $w.na) { if ($x.soort -eq 'neer') { $x.taken[$i] = @{ t = (Start-Stuk 'put' $id $i $w.b ''); b = $w.b } } else { $x.taken[$i] = @{ t = (Start-Stuk 'get' $id $i $null '') } } } }
    while ($x.taken.Count -lt 4 -and $x.v -lt $x.n) {
        $i = $x.v; $x.v++; $druk = $true
        if ($x.soort -eq 'neer') {
            $len = [int][Math]::Min([long]$STUK, $x.groot - $i * $STUK); $b = New-Object byte[] $len; $w = 0
            try { [void]$x.fs.Seek($i * $STUK, 'Begin'); while ($w -lt $len) { $c = $x.fs.Read($b, $w, $len - $w); if (-not $c) { break }; $w += $c } } catch { Stop-Xfer $id (Get-Fout $_.Exception); return $true }
            if ($w -ne $len) { Stop-Xfer $id 'Het bestand is tijdens het downloaden kleiner geworden.'; return $true }
            $enc = Protect-Bytes $k['dev-fenc'] $k['dev-fmac'] (Get-Kop $id $i) $b $len
            $x.taken[$i] = @{ t = (Start-Stuk 'put' $id $i $enc ''); b = $enc }
        } else {
            $weg = ($x.weg | Select-Object -First 40) -join ','; $x.weg.Clear()
            $x.taken[$i] = @{ t = (Start-Stuk 'get' $id $i $null $weg) }
        }
    }
    if ($x.af -ge $x.n) {
        if ($x.soort -eq 'neer') { $xfer.Remove($id); $x.fs.Dispose(); if ($x.temp) { try { [IO.File]::Delete($x.pad) } catch { } }; Add-Uit @{ t = 'x'; id = $id; af = $x.af; verstuurd = $true } }
        else {
            try {
                $x.fs.Flush($true); $x.fs.Dispose()
                if ([IO.File]::Exists($x.pad)) { if ([int][IO.File]::GetAttributes($x.pad) -band 1) { [IO.File]::SetAttributes($x.pad, 'Normal') }; [IO.File]::Delete($x.pad) }
                [IO.File]::Move($x.deel, $x.pad)
                if ($x.tijd -match '^\d+$') { try { [IO.File]::SetLastWriteTimeUtc($x.pad, ([DateTime]'1970-01-01').AddMilliseconds([double]$x.tijd)) } catch { } }
                $xfer.Remove($id)
                [void](Start-Stuk 'wis' $id 0 $null '')
                Add-Uit @{ t = 'x'; id = $id; af = $x.af; klaar = $true; p = $x.pad }
            } catch { Stop-Xfer $id (Get-Fout $_.Exception) }
        }
        return $true
    }
    if ($druk -and (-not $x.gemeld -or ($nu - $x.gemeld).TotalMilliseconds -gt 700)) { $x.gemeld = $nu; Add-Uit @{ t = 'x'; id = $id; af = $x.af } }
    $druk
}

# ------------------------------------------------------------ extern bureaublad: alleen naar de eigen RDP-poort van deze computer
$tun = @{}
function Stop-Tun([string]$id, [string]$fout) { $t = $tun[$id]; if (-not $t) { return }; $tun.Remove($id); try { $t.c.Close() } catch { }; Add-Uit @{ t = 'tun'; x = $id; dicht = $true; n = $t.uit; fout = $fout } }
function Start-Tun([string]$id) {
    if ($id -notmatch '^[0-9a-f]{16}$' -or $tun.ContainsKey($id) -or $tun.Count -ge 4) { return }
    try { $poort = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp').PortNumber; if ($env:JD_TESTPOORT) { $poort = [int]$env:JD_TESTPOORT }
        $c = New-Object Net.Sockets.TcpClient; $c.NoDelay = $true; if (-not $c.ConnectAsync('127.0.0.1', $poort).Wait(5000)) { $c.Close(); throw 'De RDP-poort reageert niet.' }
        $s = $c.GetStream(); $b = New-Object byte[] 131072
        $tun[$id] = @{ c = $c; s = $s; b = $b; lees = $s.ReadAsync($b, 0, $b.Length); uit = 0L; zend = @{}; haal = @{}; vraag = 0L; in = 0L; klaar = @{}; weg = (New-Object System.Collections.ArrayList); einde = $false; mis = 0 }
        Add-Uit @{ t = 'tun'; x = $id; ok = $true }
    } catch { Add-Uit @{ t = 'tun'; x = $id; dicht = $true; n = 0; fout = (Get-Fout $_.Exception) } }
}
function Step-Tun([string]$id) {
    $t = $tun[$id]; $druk = $false
    foreach ($i in @($t.zend.Keys)) { $w = $t.zend[$i]; if (-not $w.t.IsCompleted) { continue }; $code = 0; try { $h = $w.t.Result; $code = [int]$h.StatusCode; $h.Dispose() } catch { }; $druk = $true
        if ($code -eq 200) { $t.zend.Remove($i); $t.mis = 0 } elseif ($code -eq 404) { $script:eind = 'weg'; return $true } else { if ($code -ne 429) { $t.mis++; [Threading.Thread]::Sleep(40) }; $t.zend[$i] = @{ t = (Start-Stuk 'put' $id $i $w.b '' $true); b = $w.b } } }
    if ($t.lees -and $t.lees.IsCompleted -and $t.zend.Count -lt 6) {
        $n = 0; try { $n = $t.lees.Result } catch { }; $t.lees = $null; $druk = $true
        if ($n -gt 0) { $e = Protect-Bytes $k['dev-fenc'] $k['dev-fmac'] (Get-Kop $id $t.uit) $t.b $n; $t.zend[$t.uit] = @{ t = (Start-Stuk 'put' $id $t.uit $e '' $true); b = $e }; $t.uit++; try { $t.lees = $t.s.ReadAsync($t.b, 0, $t.b.Length) } catch { $t.einde = $true } } else { $t.einde = $true }
    }
    foreach ($i in @($t.haal.Keys)) { $w = $t.haal[$i]; if (-not $w.IsCompleted) { continue }; $t.haal.Remove($i); $code = 0; $d = $null; try { $h = $w.Result; $code = [int]$h.StatusCode; if ($code -eq 200) { $d = $h.Content.ReadAsByteArrayAsync().Result }; $h.Dispose() } catch { }
        if ($code -eq 404) { $script:eind = 'weg'; return $true }
        if ($code -eq 200 -and $d.Length -ge 64) { $t.klaar[$i] = Unprotect-Bytes $k['app-fenc'] $k['app-fmac'] (Get-Kop $id $i) $d; [void]$t.weg.Add($i); $t.mis = 0; $druk = $true } else { if ($code -ne 204) { $t.mis++; [Threading.Thread]::Sleep(40) }; $t.haal[$i] = Start-Stuk 'get' $id $i $null '' $true } }
    if ($t.wr -and $t.wr.IsFaulted) { Stop-Tun $id ''; return $true }
    while ((-not $t.wr -or $t.wr.IsCompleted) -and $t.klaar.ContainsKey($t.in)) { $p = $t.klaar[$t.in]; $t.klaar.Remove($t.in); $t.in++; $druk = $true; try { $t.wr = $t.s.WriteAsync($p, 0, $p.Length) } catch { Stop-Tun $id ''; return $true } }   # nooit wachten: anders kan heen en terug op elkaar vastlopen
    while ($t.haal.Count -lt 4 -and $t.vraag -lt $t.in + 10) { $weg = ($t.weg | Select-Object -First 40) -join ','; $t.weg.Clear(); $t.haal[$t.vraag] = Start-Stuk 'get' $id $t.vraag $null $weg $true; $t.vraag++ }
    if ($t.mis -gt 60) { Stop-Tun $id 'De verbinding is te slecht.'; return $true }
    if ($t.einde -and -not $t.zend.Count) { Stop-Tun $id ''; return $true }
    $druk
}

$script:eind = ''; $nrUit = 0L; $nrIn = 1L; $zend = $null; $zendB64 = ''; $haal = $null; $storing = 0; $opnieuw = [DateTime]::MinValue
$begin = [DateTime]::UtcNow; $laatsteApp = $begin; $bevestigd = $false
try {
    $r = Read-Post (Start-Post @{ a = 'send'; q = 0; m = [Convert]::ToBase64String($utf8.GetBytes((ConvertTo-Json @{ pub = [Convert]::ToBase64String($pubHier); mac = [Convert]::ToBase64String((Get-Mac (ConvertFrom-Hex $boot) $bind)) } -Compress))) })
    if ($r.code -ne 200) { return }
    while (-not $script:eind) {
        $nu = [DateTime]::UtcNow; $druk = $false
        if (-not $haal -and $nu -ge $opnieuw) { $haal = Start-Post @{ a = 'recv'; n = $nrIn; w = 8 } }
        if ($haal -and $haal.IsCompleted) {
            $h = $haal; $haal = $null
            if ($h.IsFaulted -or $h.IsCanceled) { $storing++; $opnieuw = $nu.AddSeconds([Math]::Min(10, $storing)) }
            else {
                $r = Read-Post $h
                if ($r.code -eq 404) { break }
                if ($r.code -ne 200) { $storing++; $opnieuw = $nu.AddSeconds([Math]::Min(10, $storing)) }
                else {
                    $storing = 0
                    foreach ($m in @($r.d.m)) {
                        if ($null -eq $m -or [long]$m.q -lt $nrIn) { continue }
                        if ([long]$m.q -gt $nrIn) { break }
                        $tekst = $utf8.GetString((Unprotect-Bytes $k['app-enc'] $k['app-mac'] (Get-Volgnr $nrIn) ([Convert]::FromBase64String([string]$m.m))))
                        $nrIn++; $laatsteApp = $nu; $bevestigd = $true; $druk = $true
                        $o = ConvertFrom-Json $tekst
                        switch ([string]$o.t) {
                            'act' { $p = [PowerShell]::Create(); $p.RunspacePool = $pool; [void]$p.AddScript($acties.ToString()).AddArgument([string]$o.o); $loopt[[string]$o.id] = @{ p = $p; h = $p.BeginInvoke() } }
                            'stop' { $a = $loopt[[string]$o.id]; if ($a) { [void]$a.p.BeginStop($null, $null) } }
                            'xfer' { Start-Xfer $o }
                            'tun' { if ($o.a -eq 'open') { Start-Tun ([string]$o.x) } else { Stop-Tun ([string]$o.x) '' } }
                            'xstop' { Stop-Xfer ([string]$o.x) '' }
                            'bye' { $script:eind = 'dicht' }
                        }
                    }
                }
            }
        }
        foreach ($id in @($loopt.Keys)) {
            $a = $loopt[$id]; if (-not $a.h.IsCompleted) { continue }
            $loopt.Remove($id); $druk = $true
            $j = ''; try { $j = [string](@($a.p.EndInvoke($a.h))[-1]) } catch { }
            if (-not $j) { $j = '{"ok":false,"fout":"Gestopt."}' }
            $a.p.Dispose(); Send-Antwoord $id $j
        }
        foreach ($id in @($xfer.Keys)) { if ($xfer.ContainsKey($id)) { if (Step-Xfer $id) { $druk = $true } }; if ($script:eind) { break } }
        foreach ($id in @($tun.Keys)) { if ($tun.ContainsKey($id)) { if (Step-Tun $id) { $druk = $true } }; if ($script:eind) { break } }
        if ($zend -and $zend.IsCompleted) {
            $z = $zend; $zend = $null; $code = 0
            if (-not $z.IsFaulted -and -not $z.IsCanceled) { $code = (Read-Post $z).code }
            if ($code -eq 200) { $zendB64 = ''; $storing = 0; $druk = $true } elseif ($code -eq 404) { break } else { $storing++; $opnieuw = $nu.AddMilliseconds(400 * [Math]::Min(10, $storing)) }
        }
        if (-not $zend -and -not $zendB64 -and $uitRij.Count) {
            $pak = New-Object System.Collections.ArrayList; $lengte = 0
            while ($uitRij.Count -and ($pak.Count -eq 0 -or $lengte + $uitRij.Peek().Length -lt 90000)) { $q = $uitRij.Dequeue(); $lengte += $q.Length; [void]$pak.Add($q) }
            $nrUit++; $by = $utf8.GetBytes('[' + ($pak -join ',') + ']'); $zendB64 = [Convert]::ToBase64String((Protect-Bytes $k['dev-enc'] $k['dev-mac'] (Get-Volgnr $nrUit) $by $by.Length))
        }
        if (-not $zend -and $zendB64 -and $nu -ge $opnieuw) { $zend = Start-Post @{ a = 'send'; q = $nrUit; m = $zendB64 } }
        if ((-not $bevestigd -and ($nu - $begin).TotalSeconds -gt 60) -or ($nu - $laatsteApp).TotalSeconds -gt 90 -or ($nu - $begin).TotalMinutes -gt 122) { break }
        if (-not $druk) { [Threading.Thread]::Sleep($(if ($tun.Count) { 1 } else { 15 })) }
    }
}
catch { $global:jdFout = "$($_.Exception.Message) $($_.ScriptStackTrace)" }
finally {
    foreach ($id in @($xfer.Keys)) { try { Stop-Xfer $id '' } catch { } }
    foreach ($id in @($tun.Keys)) { try { $tun[$id].c.Close() } catch { } }
    foreach ($a in @($loopt.Values)) { try { $a.p.Stop() } catch { } }
    try { $pool.Close() } catch { }
    foreach ($x in @($k.Values)) { [Array]::Clear($x, 0, $x.Length) }; [Array]::Clear($g, 0, $g.Length)
    try { [void](Start-Post @{ a = 'end' }).Wait(3000) } catch { }
    $http.Dispose()
}
