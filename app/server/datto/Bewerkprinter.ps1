<#
  Bewerkprinter voor labels (Loftware Designer) op ARM-laptops, uitgerold door Justdata beheer via Intune.
  Zet de printer ALLEEN_BEWERKEN klaar, zodat Designer een etiketformaat krijgt in plaats van A4. Hij drukt niets af (poort NUL:).
  Draait als SYSTEM. tsc-driver.zip staat naast dit script. -Weg haalt de printer weer weg (de driver blijft staan).
  Uitkomst: exitcode (zie h_bewerkprinter.CODES) en %ProgramData%\Justdata\Bewerkprinter\log.txt. Alleen ASCII in dit bestand.
#>
param([int]$Breedte = 55, [int]$Hoogte = 100, [string]$Versie = '', [switch]$Weg)
$ErrorActionPreference = 'Stop'
$printer = 'ALLEEN_BEWERKEN'
$wanted  = 'TSC TE310'
$sleutel = 'HKLM:\SOFTWARE\Justdata\Bewerkprinter'
$logmap  = Join-Path $env:ProgramData 'Justdata\Bewerkprinter'

function Zeg([string]$Tekst) {
    Write-Output $Tekst
    try {
        if (-not (Test-Path -LiteralPath $logmap)) { $null = New-Item -ItemType Directory -Path $logmap -Force }
        Add-Content -LiteralPath (Join-Path $logmap 'log.txt') -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $Tekst)
    } catch { }
}

$cpu = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE
if ($cpu -ne 'ARM64') { Zeg "NIET NODIG: deze computer is $cpu."; exit 71 }

# Intune start dit in een geemuleerd (32-bits) proces; de printerfuncties hebben een echt ARM64-proces nodig.
# Uit een 32-bits proces is de echte cmd.exe alleen via sysnative te bereiken. In de opdracht zelf moet juist System32 staan:
# die cmd.exe is niet 32-bits en kent sysnative niet.
# De exitcode expliciet doorgeven: cmd /c met alleen start /wait geeft altijd 0 terug, en dan ziet Intune geen enkele fout.
$proc = [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture
if ("$proc" -ne 'Arm64' -and -not $env:JD_NATIVE) {
    $env:JD_NATIVE = '1'
    $cmd = if (Test-Path "$env:windir\sysnative\cmd.exe") { "$env:windir\sysnative\cmd.exe" } else { "$env:windir\System32\cmd.exe" }
    $arg = "-Breedte $Breedte -Hoogte $Hoogte" + $(if ($Versie) { " -Versie $Versie" }) + $(if ($Weg) { ' -Weg' })
    & $cmd /v:on /c "start `"`" /machine arm64 /b /wait $env:windir\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" $arg & exit !errorlevel!"
    exit $LASTEXITCODE
}
Zeg "Start: processor $cpu, proces $proc, $Breedte x $Hoogte mm$(if ($Weg) { ', weghalen' })"

if ($Weg) {
    try {
        if (Get-Printer -Name $printer -ErrorAction SilentlyContinue) { Remove-Printer -Name $printer -ErrorAction Stop }
        if (Test-Path -LiteralPath $sleutel) { Remove-Item -LiteralPath $sleutel -Recurse -Force }
        Zeg "OK: printer $printer weggehaald"; exit 0
    } catch { Zeg "FOUT: weghalen mislukt: $($_.Exception.Message)"; exit 76 }
}

Add-Type -TypeDefinition @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class JdPrn {
  const string W = "winspool.drv";
  [DllImport(W, CharSet = CharSet.Unicode, EntryPoint = "UploadPrinterDriverPackageW")]
  static extern int UploadW(string server, string inf, string env, uint flags, IntPtr hwnd, StringBuilder dest, ref uint size);
  [DllImport(W, CharSet = CharSet.Unicode, EntryPoint = "InstallPrinterDriverFromPackageW")]
  static extern int InstallW(string server, string inf, string name, string env, uint flags);
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
  struct DEFAULTS { public IntPtr DataType; public IntPtr DevMode; public uint Access; }
  [DllImport(W, CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "OpenPrinterW")]
  static extern bool OpenPrinter(string name, out IntPtr h, ref DEFAULTS d);
  [DllImport(W, SetLastError = true)] static extern bool ClosePrinter(IntPtr h);
  [DllImport(W, CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "DocumentPropertiesW")]
  static extern int DocProps(IntPtr hwnd, IntPtr h, string name, IntPtr output, IntPtr input, uint mode);
  [DllImport(W, SetLastError = true, EntryPoint = "SetPrinterW")]
  static extern bool SetPrinter(IntPtr h, uint level, ref IntPtr info, uint cmd);

  public static int Upload(string inf, StringBuilder dest) {
    uint n = (uint)dest.Capacity; return UploadW(null, inf, "Windows ARM64", 3, IntPtr.Zero, dest, ref n);
  }
  public static int Install(string inf, string name) { return InstallW(null, inf, name, "Windows ARM64", 0); }

  // Standaardformaat voor alle gebruikers, in mm. Geeft het formaat terug dat de driver accepteert.
  public static string SetSize(string printer, int widthMm, int heightMm) {
    var d = new DEFAULTS { Access = 0xF000C }; IntPtr h;
    if (!OpenPrinter(printer, out h, ref d)) return "fout openen " + Marshal.GetLastWin32Error();
    IntPtr a = IntPtr.Zero, b = IntPtr.Zero;
    try {
      int size = DocProps(IntPtr.Zero, h, printer, IntPtr.Zero, IntPtr.Zero, 0);
      if (size <= 0) return "fout grootte " + Marshal.GetLastWin32Error();
      a = Marshal.AllocHGlobal(size + 1024); b = Marshal.AllocHGlobal(size + 1024);
      if (DocProps(IntPtr.Zero, h, printer, a, IntPtr.Zero, 2) != 1) return "fout lezen " + Marshal.GetLastWin32Error();
      Marshal.WriteInt32(a, 72, Marshal.ReadInt32(a, 72) | 0x2 | 0x4 | 0x8);
      Marshal.WriteInt16(a, 78, 256);
      Marshal.WriteInt16(a, 80, (short)(heightMm * 10));
      Marshal.WriteInt16(a, 82, (short)(widthMm * 10));
      if (DocProps(IntPtr.Zero, h, printer, b, a, 2 | 8) != 1) return "fout instellen " + Marshal.GetLastWin32Error();
      IntPtr info = b;
      if (!SetPrinter(h, 8, ref info, 0)) return "fout opslaan " + Marshal.GetLastWin32Error();
      return (Marshal.ReadInt16(b, 82) / 10.0).ToString("0") + " x " + (Marshal.ReadInt16(b, 80) / 10.0).ToString("0") + " mm";
    } finally {
      if (a != IntPtr.Zero) Marshal.FreeHGlobal(a);
      if (b != IntPtr.Zero) Marshal.FreeHGlobal(b);
      ClosePrinter(h);
    }
  }
}
"@

# Drivernamen uit de ARM64-secties van een INF-bestand
function Get-ArmDriverName([string]$Path) {
    $lines = Get-Content -LiteralPath $Path
    $strings = @{}
    foreach ($l in $lines) { if ($l -match '^\s*([^\s=";%]+)\s*=\s*"([^"]*)"') { $strings[$Matches[1]] = $Matches[2] } }
    $in = $false
    $names = foreach ($l in $lines) {
        if ($l -match '^\s*\[(.+?)\]') { $in = $Matches[1] -match '\.NTarm64'; continue }
        if ($in -and $l -match '^\s*(?:"([^"]+)"|%([^%]+)%)\s*=') {
            if ($Matches[1]) { $Matches[1] } else { $strings[$Matches[2]] }
        }
    }
    @($names | Where-Object { $_ } | Sort-Object -Unique)
}

$tmp = $null
$stap = 72
try {
    if (-not (Get-Printer -Name $printer -ErrorAction SilentlyContinue)) {
        $zip = Join-Path $PSScriptRoot 'tsc-driver.zip'
        if (-not (Test-Path -LiteralPath $zip)) { throw 'tsc-driver.zip ontbreekt naast dit script.' }
        $tmp = Join-Path $env:windir ('Temp\Tsc_' + [guid]::NewGuid())
        Expand-Archive -LiteralPath $zip -DestinationPath $tmp
        $inf = $null; $name = $null; $all = @()
        foreach ($f in Get-ChildItem $tmp -Recurse -File -Filter *.inf) {
            $names = @(Get-ArmDriverName $f.FullName); $all += $names
            $hit = @($names | Where-Object { $_ -eq $wanted }) + @($names | Where-Object { $_ -like "*$wanted*" })
            if ($hit) { $inf = $f.FullName; $name = $hit[0]; break }
        }
        if (-not $name) { throw "geen ARM64-driver '$wanted' in de zip. Gevonden: $(($all | Select-Object -First 15) -join ' | ')" }
        $stap = 73
        $dest = New-Object Text.StringBuilder 1024
        $c = [JdPrn]::Upload($inf, $dest)
        if ($c -lt 0) { throw ('driver plaatsen mislukt, code 0x{0:X8}' -f $c) }
        $c = [JdPrn]::Install($dest.ToString(), $name)
        if ($c -lt 0) { throw ('driver installeren mislukt, code 0x{0:X8}' -f $c) }
        Zeg "OK: driver $name (ARM64)"
        $stap = 74
        if (-not (Get-PrinterPort -Name 'NUL:' -ErrorAction SilentlyContinue)) { Add-PrinterPort -Name 'NUL:' -ErrorAction Stop }
        Add-Printer -Name $printer -DriverName $name -PortName 'NUL:' -Comment 'Alleen om labels te bewerken; drukt niets af' -ErrorAction Stop
    }
    $stap = 74
    $null = Get-Printer -Name $printer -ErrorAction Stop
    Zeg "OK: printer $printer aanwezig"

    # Etiketformaat: klopt het niet precies, dan telt de uitrol niet als gelukt.
    $stap = 75
    $size = [JdPrn]::SetSize($printer, $Breedte, $Hoogte)
    if ($size -ne "$Breedte x $Hoogte mm") { throw "formaat niet ingesteld ($size), bedoeld is $Breedte x $Hoogte mm" }
    if (-not (Test-Path -LiteralPath $sleutel)) { $null = New-Item -Path $sleutel -Force }
    Set-ItemProperty -LiteralPath $sleutel -Name Versie -Value $Versie
    Zeg "OK: formaat $size"
    exit 0
}
catch { Zeg "FOUT ($stap): $($_.Exception.Message)"; exit $stap }
finally { if ($tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue } }
