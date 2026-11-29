<#
Datto RMM-component "AD-gebruiker kopieren" (PowerShell, draait als SYSTEM op de domeincontroller).
Maakt een nieuwe AD-gebruiker als kopie van een bestaande gebruiker (zoals "Kopieren..." in Active Directory Users and Computers):
zelfde OU, dezelfde groepen en de gangbare velden (afdeling, functie, bedrijf, kantoor, adres, aanmeldscript, profielpad en
basismap met de nieuwe gebruikersnaam). Wachtwoord moet bij de eerste aanmelding worden gewijzigd.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam "AD-gebruiker kopieren", dit script plakken en
deze variabelen (type String) toevoegen:
  TemplateUser, FirstName, LastName, SamAccountName, Password, UpnSuffix, DisplayName, ChangeAtLogon
Daarna in Justdata beheer: Instellingen > Datto RMM > component kiezen.
Het wachtwoord wordt nooit in de uitvoer gezet.
#>
$ErrorActionPreference = 'Stop'
function Schrijf($t) { Write-Output $t }

try {
    Import-Module ActiveDirectory
} catch {
    Schrijf "FOUT: de ActiveDirectory-module ontbreekt. Draai dit component op een domeincontroller (of een server met RSAT-AD-PowerShell)."
    exit 1
}

$tpl = "$env:TemplateUser".Trim()
$voor = "$env:FirstName".Trim()
$achter = "$env:LastName".Trim()
$sam = "$env:SamAccountName".Trim()
$suffix = "$env:UpnSuffix".Trim()
$weergave = "$env:DisplayName".Trim()
if (-not $weergave -or $weergave -eq "-") { $weergave = "$voor $achter" }
$wijzig = ("$env:ChangeAtLogon" -ne 'false')

if (-not $tpl -or -not $voor -or -not $achter -or -not $sam -or -not $env:Password) {
    Schrijf "FOUT: TemplateUser, FirstName, LastName, SamAccountName en Password zijn verplicht."
    exit 1
}
if (-not $suffix -or $suffix -in @("auto", "-")) { $suffix = (Get-ADDomain).DNSRoot }

if (Get-ADUser -Filter "SamAccountName -eq '$sam'" -ErrorAction SilentlyContinue) {
    Schrijf "FOUT: er bestaat al een gebruiker met de naam $sam."
    exit 1
}

$velden = 'MemberOf', 'Department', 'Title', 'Company', 'Office', 'StreetAddress', 'City', 'PostalCode', 'State', 'Country', 'Description',
          'ScriptPath', 'ProfilePath', 'HomeDirectory', 'HomeDrive', 'Manager', 'OfficePhone', 'Fax', 'HomePage'
try {
    $bron = Get-ADUser -Identity $tpl -Properties $velden
} catch {
    Schrijf "FOUT: voorbeeldgebruiker '$tpl' niet gevonden."
    exit 1
}

$ou = ($bron.DistinguishedName -split '(?<!\\),', 2)[1]
$vervang = { param($w) if ($w) { $w -replace [regex]::Escape($bron.SamAccountName), $sam } else { $null } }

$param = @{
    Name              = $weergave
    DisplayName       = $weergave
    GivenName         = $voor
    Surname           = $achter
    SamAccountName    = $sam
    UserPrincipalName = "$sam@$suffix"
    Path              = $ou
    AccountPassword   = (ConvertTo-SecureString $env:Password -AsPlainText -Force)
    Enabled           = $true
    ChangePasswordAtLogon = $wijzig
}
foreach ($v in 'Department', 'Title', 'Company', 'Office', 'StreetAddress', 'City', 'PostalCode', 'State', 'Country', 'Description', 'ScriptPath', 'Manager', 'Fax', 'HomePage') {
    if ($bron.$v) { $param[$v] = $bron.$v }
}
if ($bron.ProfilePath) { $param['ProfilePath'] = & $vervang $bron.ProfilePath }
if ($bron.HomeDirectory) { $param['HomeDirectory'] = & $vervang $bron.HomeDirectory; if ($bron.HomeDrive) { $param['HomeDrive'] = $bron.HomeDrive } }

try {
    New-ADUser @param
} catch {
    Schrijf "FOUT bij aanmaken: $($_.Exception.Message)"
    exit 1
}
Schrijf "Gebruiker aangemaakt: $sam ($weergave) in $ou, UPN $sam@$suffix."

# Groepen van de voorbeeldgebruiker
$ok = 0; $mis = @()
foreach ($g in $bron.MemberOf) {
    try { Add-ADGroupMember -Identity $g -Members $sam; $ok++ } catch { $mis += (($g -split ',')[0] -replace '^CN=') }
}
Schrijf "Groepen overgenomen: $ok."
if ($mis.Count) { Schrijf "Niet gelukt voor groep(en): $($mis -join ', ')" }

# Basismap aanmaken met rechten voor de nieuwe gebruiker (als de voorbeeldgebruiker er een heeft)
if ($param.ContainsKey('HomeDirectory')) {
    try {
        if (-not (Test-Path $param.HomeDirectory)) { New-Item -ItemType Directory -Path $param.HomeDirectory | Out-Null }
        $acl = Get-Acl $param.HomeDirectory
        $nb = (Get-ADDomain).NetBIOSName
        $regel = New-Object System.Security.AccessControl.FileSystemAccessRule("$nb\$sam", 'Modify', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($regel)
        Set-Acl $param.HomeDirectory $acl
        Schrijf "Basismap: $($param.HomeDirectory) ($($param.HomeDrive))"
    } catch {
        Schrijf "Let op: basismap $($param.HomeDirectory) niet aangemaakt of geen rechten gezet: $($_.Exception.Message)"
    }
}

# Synchronisatie naar Microsoft 365 (alleen als Entra Connect op deze server draait)
if (Get-Command Start-ADSyncSyncCycle -ErrorAction SilentlyContinue) {
    try { Start-ADSyncSyncCycle -PolicyType Delta | Out-Null; Schrijf "Entra Connect: synchronisatie gestart." } catch { }
}
Schrijf "KLAAR"
exit 0
