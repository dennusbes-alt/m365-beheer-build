<#
Datto RMM-component "Lokaal account justdata" (PowerShell, draait als SYSTEM op de computer zelf).
Zet het wachtwoord van het lokale beheeraccount 'justdata' opnieuw, zet het account aan, haalt een blokkering weg, zorgt dat het
wachtwoord niet meer verloopt en dat het account lid is van de lokale groep Administrators (op SID, dus ook op een Nederlandse
Windows waar de groep Administrators heet). Bestaat het account niet, dan meldt het script 'ACCOUNT ONTBREEKT' (de app vraagt dan
of het moet worden aangemaakt), of maakt het aan als CreateIfMissing = true.

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Lokaal account justdata",
dit script plakken en deze variabelen (type String) toevoegen:
  Password         (standaardwaarde: -)       het nieuwe wachtwoord (wordt nooit in de uitvoer gezet)
  CreateIfMissing  (standaardwaarde: false)   true = het account aanmaken als het nog niet bestaat
Werkt alleen op Windows en niet op een domeincontroller (die heeft geen lokale accounts). Gebruikt ADSI (WinNT), dus werkt ook
in 32-bit PowerShell (waar de module LocalAccounts ontbreekt).
#>
$ErrorActionPreference = 'Stop'
$naam = 'justdata'
$pc = $env:COMPUTERNAME
$pw = "$env:Password"
$maak = "$env:CreateIfMissing".Trim() -match '^(true|1|ja|yes)$'
if (-not $pw -or $pw -eq '-') { Write-Output 'FOUT: geen wachtwoord opgegeven (Password).'; exit 1 }
$cs = Get-CimInstance Win32_ComputerSystem
if ($cs.DomainRole -ge 4) { Write-Output "FOUT: $pc is een domeincontroller; die heeft geen lokale accounts."; exit 1 }
$sid = New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')
$groep = $sid.Translate([System.Security.Principal.NTAccount]).Value.Split('\')[-1]
$pad = "WinNT://$pc/$naam,user"
$nieuw = $false
try {
    if (-not [ADSI]::Exists($pad)) {
        if (-not $maak) {
            Write-Output "ACCOUNT ONTBREEKT: het lokale account $naam bestaat niet op $pc."
            Write-Output 'KLAAR'
            exit 0
        }
        $computer = [ADSI]"WinNT://$pc,computer"
        $u = $computer.Create('User', $naam)
        $u.SetPassword($pw)
        $u.SetInfo()
        $u.Put('FullName', 'Justdata')
        $u.Put('Description', 'Lokaal beheeraccount Justdata')
        $u.SetInfo()
        $nieuw = $true
    }
    $u = [ADSI]$pad
    if (-not $nieuw) { $u.SetPassword($pw) }
    $vlag = [int]$u.UserFlags.Value
    $vlag = ($vlag -bor 0x10000) -band (-bnot 0x2)   # wachtwoord verloopt niet, account niet uitgeschakeld
    $u.Put('UserFlags', $vlag)
    $u.Put('PasswordExpired', 0)
    $u.SetInfo()
    try { if ($u.IsAccountLocked) { $u.IsAccountLocked = $false; $u.SetInfo() } } catch { }
    $g = [ADSI]"WinNT://$pc/$groep,group"
    $lid = $g.Invoke('IsMember', "WinNT://$pc/$naam")
    if (-not $lid) { $g.Add("WinNT://$pc/$naam,user") }
} catch {
    $m = $null
    if ($_.Exception.InnerException) { $m = $_.Exception.InnerException.Message }
    if (-not $m) { $m = $_.Exception.Message }
    Write-Output "FOUT: $m"
    if ($m -match 'password|wachtwoord') { Write-Output 'Het wachtwoord voldoet waarschijnlijk niet aan het wachtwoordbeleid van deze computer (lengte of complexiteit).' }
    exit 1
}
if ($nieuw) {
    Write-Output "Lokaal account $naam aangemaakt op $pc en lid gemaakt van $groep. Het wachtwoord verloopt niet."
} else {
    Write-Output "Wachtwoord van het lokale account $naam opnieuw ingesteld op $pc. Het account staat aan, is lid van $groep en het wachtwoord verloopt niet meer."
}
Write-Output 'KLAAR'
exit 0
