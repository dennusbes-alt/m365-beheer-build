<#
Datto RMM-component "Computer hernoemen" (PowerShell, draait als SYSTEM op de computer zelf).
Geeft de computer een nieuwe naam. De computer wordt NIET herstart: de nieuwe naam werkt na de eerstvolgende herstart,
die de gebruiker zelf doet (de app vertelt dat).

Aanmaken in Datto RMM: Automation > Components > Create Component > Scripts > PowerShell, naam precies "Computer hernoemen",
dit script plakken en deze variabelen (type String) toevoegen:
  NewName          (standaardwaarde: -)      de nieuwe computernaam (maximaal 15 tekens: letters, cijfers en streepje)
  DomainUser       (standaardwaarde: leeg)   alleen nodig als SYSTEM de naam in het domein niet mag wijzigen (bijv. DOMEIN\beheerder)
  DomainPassword   (standaardwaarde: leeg)   wachtwoord van DomainUser (wordt nooit in de uitvoer gezet)
Werkt voor computers in een werkgroep, Entra ID (Azure AD) en meestal ook in een domein. Lukt het in een domein niet met SYSTEM,
dan meldt het script dat; vul dan DomainUser en DomainPassword in bij de job.
#>
$ErrorActionPreference = 'Stop'
$nieuw = "$env:NewName".Trim()
if (-not $nieuw -or $nieuw -eq '-') { Write-Output 'FOUT: geen nieuwe naam opgegeven (NewName).'; exit 1 }
if ($nieuw.Length -gt 15 -or $nieuw -notmatch '^[A-Za-z0-9-]+$' -or $nieuw -match '^[0-9]+$' -or $nieuw.StartsWith('-')) {
    Write-Output "FOUT: '$nieuw' is geen geldige computernaam (maximaal 15 tekens, letters, cijfers en streepje, niet alleen cijfers)."
    exit 1
}
$oud = $env:COMPUTERNAME
if ($oud -ieq $nieuw) { Write-Output "Deze computer heet al $nieuw."; exit 0 }
$cs = Get-CimInstance Win32_ComputerSystem
$param = @{ NewName = $nieuw; Force = $true; ErrorAction = 'Stop' }   # nooit -Restart: de gebruiker herstart zelf
$gebruiker = "$env:DomainUser".Trim()
if ($cs.PartOfDomain -and $gebruiker -and $gebruiker -ne '-' -and $env:DomainPassword) {
    $pw = ConvertTo-SecureString $env:DomainPassword -AsPlainText -Force
    $param['DomainCredential'] = New-Object System.Management.Automation.PSCredential($gebruiker, $pw)
}
try {
    Rename-Computer @param | Out-Null
} catch {
    $m = $_.Exception.Message
    if ($cs.PartOfDomain -and -not $param.ContainsKey('DomainCredential')) {
        Write-Output "FOUT: hernoemen in het domein $($cs.Domain) is niet toegestaan voor SYSTEM ($m). Start de job opnieuw met DomainUser en DomainPassword."
    } else {
        Write-Output "FOUT bij hernoemen: $m"
    }
    exit 1
}
Write-Output "Hernoemd: $oud -> $nieuw. De nieuwe naam werkt na de volgende herstart (niet automatisch herstart)."
Write-Output 'KLAAR'
exit 0
