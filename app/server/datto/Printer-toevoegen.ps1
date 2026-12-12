<#
Datto RMM-component "Printer toevoegen" (PowerShell, draait als SYSTEM op een werkplek). Zet een printer van de printserver
direct op deze computer, voor iedereen die er inlogt (printui /ga), of haalt hem weg (/gd). Gestart vanuit de app
(Microsoft 365 > Printers > Op een computer zetten). Voor vaste uitrol per groep gebruikt de app Intune.

Aanmaken in Datto RMM: Components > New Component > Scripts > PowerShell, naam precies "Printer toevoegen", dit script plakken.
Variabelen (String): Pad (bijv. \\printserver\HP-Receptie) en Actie (toevoegen of verwijderen; leeg = toevoegen).
De computer moet de printserver kunnen bereiken (domein, VPN of cloud Kerberos). Uitvoer: OK of FOUT.
#>
$ErrorActionPreference = 'Stop'
$pad = ([string]$env:Pad).Trim()
$actie = ([string]$env:Actie).Trim().ToLower()
if ($pad -notmatch '^\\\\[^\\]+\\.+') { Write-Output "FOUT geen geldig pad: '$pad' (verwacht \\server\printer)"; exit 1 }
try {
    $server = ($pad -split '\\')[2]
    if (-not (Test-Connection -ComputerName $server -Count 1 -Quiet)) { Write-Output "FOUT de printserver $server is vanaf $env:COMPUTERNAME niet bereikbaar" }
    if ($actie -eq 'verwijderen') {
        Start-Process -FilePath rundll32.exe -ArgumentList "printui.dll,PrintUIEntry /gd /n`"$pad`" /q" -Wait -NoNewWindow
    } else {
        Start-Process -FilePath rundll32.exe -ArgumentList "printui.dll,PrintUIEntry /ga /n`"$pad`" /q" -Wait -NoNewWindow
    }
    Restart-Service -Name Spooler -Force
    Start-Sleep -Seconds 3
    Write-Output "OK $pad $(if ($actie -eq 'verwijderen') { 'weggehaald van' } else { 'toegevoegd aan' }) $env:COMPUTERNAME (voor alle gebruikers; verschijnt bij de volgende aanmelding of na opnieuw aanmelden)"
} catch {
    Write-Output "FOUT $($_.Exception.Message)"
    exit 1
}
