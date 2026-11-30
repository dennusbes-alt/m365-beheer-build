<#
Datto RMM-component "AD-gebruikers lijst" (PowerShell, draait als SYSTEM op de domeincontroller).
Geeft de echte medewerkersaccounts uit Active Directory terug, zodat de app er een keuzelijst van maakt bij
'Nieuwe medewerker' (kopie van) en 'Uit dienst'. Alleen lezen: er wordt niets gewijzigd.

Wat er NIET in komt:
- uitgeschakelde accounts, systeemaccounts (isCriticalSystemObject), computer- en serviceaccounts (eindigend op $)
- alles in de standaardcontainers CN=Users, CN=Builtin, CN=Managed Service Accounts en de OU Domain Controllers
  (daar staan Administrator, Guest, krbtgt, testgebruikers e.d.)
- groepen (alleen Get-ADUser)
- bekende technische accounts: krbtgt, Guest, Administrator, DefaultAccount, HealthMailbox*, SM_*, MSOL_*, AAD_*, Sync_*,
  en namen die beginnen met test, svc, service, scan, backup of admin

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "AD-gebruikers lijst",
dit script plakken. Geen variabelen nodig. Uitvoer: per gebruiker één regel
ADU|sAMAccountName|weergavenaam|UPN|OU-pad|laatste aanmelding (jjjj-mm-dd)|functie
#>
$ErrorActionPreference = 'Stop'
try {
    Import-Module ActiveDirectory
} catch {
    Write-Output "FOUT: de ActiveDirectory-module ontbreekt. Draai dit component op een domeincontroller (of een server met RSAT-AD-PowerShell)."
    exit 1
}
$weg = '^(krbtgt|guest|gast|administrator|administrateur|defaultaccount|wdagutilityaccount|healthmailbox.*|sm_.*|msol_.*|aad_.*|sync_.*|test.*|svc.*|service.*|scan.*|backup.*|admin.*)$'
$n = 0
try {
    $lijst = Get-ADUser -Filter 'Enabled -eq $true' -Properties DisplayName, UserPrincipalName, LastLogonDate, Title, isCriticalSystemObject
} catch {
    Write-Output "FOUT bij ophalen: $($_.Exception.Message)"
    exit 1
}
foreach ($u in $lijst) {
    $dn = "$($u.DistinguishedName)"
    if ($u.isCriticalSystemObject) { continue }
    if ("$($u.SamAccountName)" -like '*$') { continue }
    if ($dn -match ',CN=(Users|Builtin|Managed Service Accounts|Microsoft Exchange System Objects),DC=' -or $dn -match ',OU=Domain Controllers,DC=') { continue }
    if ("$($u.SamAccountName)" -match $weg) { continue }
    $ou = ($dn -replace '^CN=.*?(?<!\\),', '')
    $pad = (($ou -split '(?<!\\),') | Where-Object { $_ -like 'OU=*' } | ForEach-Object { $_.Substring(3) })
    [array]::Reverse($pad)
    $naam = if ($u.DisplayName) { $u.DisplayName } else { $u.Name }
    $laatst = if ($u.LastLogonDate) { $u.LastLogonDate.ToString('yyyy-MM-dd') } else { '' }
    $vel = @($u.SamAccountName, $naam, $u.UserPrincipalName, ($pad -join '/'), $laatst, $u.Title) | ForEach-Object { "$_" -replace '\|', '/' -replace "[\r\n]", ' ' }
    Write-Output ('ADU|' + ($vel -join '|'))
    $n++
}
Write-Output "AANTAL $n"
Write-Output 'KLAAR'
exit 0
