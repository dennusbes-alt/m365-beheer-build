<#
Datto RMM-component "AD-gebruiker uitschakelen" (PowerShell, draait als SYSTEM op de domeincontroller).
Voor een medewerker die uit dienst gaat: het AD-account wordt uitgeschakeld (niet verwijderd, dus terug te draaien),
de omschrijving krijgt 'Uit dienst <datum>' en optioneel een willekeurig nieuw wachtwoord en uit alle groepen
(behalve Domain Users). De groepen worden in de uitvoer gezet, zodat je ze later kunt terugzetten.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "AD-gebruiker uitschakelen",
dit script plakken en deze variabelen (type String) toevoegen:
  SamAccountName   de gebruikersnaam (sAMAccountName) van de medewerker
  Description      tekst in het veld Omschrijving (standaard: Uit dienst <datum>)
  ResetPassword    true / false: willekeurig nieuw wachtwoord (standaard true)
  RemoveGroups     true / false: uit alle groepen behalve Domain Users (standaard false)
#>
$ErrorActionPreference = 'Stop'
function Schrijf($t) { Write-Output $t }

try {
    Import-Module ActiveDirectory
} catch {
    Schrijf "FOUT: de ActiveDirectory-module ontbreekt. Draai dit component op een domeincontroller (of een server met RSAT-AD-PowerShell)."
    exit 1
}

$sam = "$env:SamAccountName".Trim()
if (-not $sam -or $sam -eq '-') { Schrijf 'FOUT: geen gebruikersnaam opgegeven (SamAccountName).'; exit 1 }
$u = Get-ADUser -Filter "SamAccountName -eq '$sam'" -Properties Description, MemberOf, Enabled -ErrorAction SilentlyContinue
if (-not $u) { Schrijf "FOUT: gebruiker $sam bestaat niet in het domein."; exit 1 }

$oms = "$env:Description".Trim()
if (-not $oms -or $oms -eq '-') { $oms = "Uit dienst $(Get-Date -Format 'dd-MM-yyyy')" }

try {
    Disable-ADAccount -Identity $u
    Set-ADUser -Identity $u -Description $oms
    Schrijf "Uitgeschakeld: $sam ($($u.Name)). Omschrijving: $oms"
    if ("$env:ResetPassword" -ne 'false') {
        $tekens = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!#%+=?'.ToCharArray()
        $pw = -join (1..24 | ForEach-Object { $tekens | Get-Random })
        Set-ADAccountPassword -Identity $u -Reset -NewPassword (ConvertTo-SecureString $pw -AsPlainText -Force)
        Schrijf 'Wachtwoord vervangen door een willekeurig wachtwoord (niet getoond).'
    }
    if ("$env:RemoveGroups" -eq 'true') {
        $weg = @()
        foreach ($g in @($u.MemberOf)) {
            try { Remove-ADGroupMember -Identity $g -Members $u -Confirm:$false; $weg += (Get-ADGroup $g).Name } catch { Schrijf "Niet uit groep ${g}: $($_.Exception.Message)" }
        }
        if ($weg.Count) { Schrijf "Uit groepen gehaald: $($weg -join ', ')" } else { Schrijf 'Geen groepen om uit te halen (alleen Domain Users).' }
    }
} catch {
    Schrijf "FOUT bij uitschakelen: $($_.Exception.Message)"
    exit 1
}
Schrijf 'KLAAR'
exit 0
