"""Windows-installer (.exe) voor een OpenVPN-gebruiker: de officiele OpenVPN-installatie plus de configuratie van die gebruiker in een bestand.

De pfSense-REST API kan de 'Windows Installer' van de client-export niet maken, dus de app bouwt hem zelf met IExpress (zit in Windows). De MSI komt
van OpenVPN en wordt alleen gebruikt als de digitale handtekening van OpenVPN Inc. klopt. Werkt alleen in de Windows-versie van de app.

Wat de exe doet: een keer beheerrechten vragen, OpenVPN installeren als het ontbreekt of ouder is dan 2.5, de configuratie in
C:\\Program Files\\OpenVPN\\config zetten (zoals de installer van pfSense, werkt ook zonder beheerrechten van de gebruiker) en OpenVPN GUI starten."""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from .clients import ApiFout
from .lokaal import app_map

log = logging.getLogger('m365beheer')

PAGINA = 'https://openvpn.net/community-downloads/'
STANDAARD = 'https://swupdate.openvpn.org/community/releases/OpenVPN-2.7.10-I001-amd64.msi'   # als de pagina niet te lezen is
BRON = ('swupdate.openvpn.org', 'swupdate.openvpn.net')
_SLOT = threading.Lock()
GEEN_VENSTER = 0x08000000

INSTALLEER = r"""@echo off
setlocal
title VPN installeren
cd /d "%~dp0"
set "PF=%ProgramW6432%"
if not defined PF set "PF=%ProgramFiles%"
set "BIN=%PF%\OpenVPN\bin"
if "%~1"=="beheer" goto beheer

echo.
echo   De VPN-verbinding wordt geinstalleerd.
echo   Windows vraagt zo om toestemming; kies Ja.
echo.
set "JDZELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $p = Start-Process -FilePath $env:JDZELF -ArgumentList 'beheer' -Verb RunAs -Wait -PassThru; exit $p.ExitCode } catch { exit 1223 }"
if errorlevel 1 goto mislukt
@@GEBRUIKER@@
tasklist /fi "imagename eq openvpn-gui.exe" 2>nul | find /i "openvpn-gui.exe" >nul
if errorlevel 1 (start "" "%BIN%\openvpn-gui.exe") else (start "" "%BIN%\openvpn-gui.exe" --command rescan)
echo   Klaar. Klik rechtsonder bij de klok op het OpenVPN-pictogram
echo   en kies Verbinden.
echo.
timeout /t 12 >nul
exit /b 0

:mislukt
echo.
echo   Installeren is niet gelukt. Sluit OpenVPN als het open staat en
echo   probeer het opnieuw, of neem contact op met de beheerder.
echo.
pause
exit /b 1

:beheer
set "NODIG="
if not exist "%BIN%\openvpn-gui.exe" set "NODIG=1"
if exist "%BIN%\openvpn.exe" "%BIN%\openvpn.exe" --version | findstr /r /c:"^OpenVPN 2\.[0-4]" >nul && set "NODIG=1"
if not defined NODIG goto config
echo   OpenVPN installeren...
msiexec /i "%~dp0openvpn.msi" /qb /norestart
if not exist "%BIN%\openvpn-gui.exe" exit /b 1
:config
if not exist "%PF%\OpenVPN\config" mkdir "%PF%\OpenVPN\config"
copy /y "%~dp0client.ovpn" "%PF%\OpenVPN\config\@@NAAM@@.ovpn" >nul
if errorlevel 1 exit /b 1
exit /b 0
"""

SED = """[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName=%TargetName%
FriendlyName=%FriendlyName%
AppLaunched=cmd.exe /c installeer.cmd
PostInstallCmd=<None>
AdminQuietInstCmd=
UserQuietInstCmd=
SourceFiles=SourceFiles
[Strings]
TargetName=@@DOEL@@
FriendlyName=@@TITEL@@
FILE0="installeer.cmd"
FILE1="openvpn.msi"
FILE2="client.ovpn"
[SourceFiles]
SourceFiles0=@@MAP@@
[SourceFiles0]
%FILE0%=
%FILE1%=
%FILE2%=
"""


def kan() -> bool:
    return sys.platform == 'win32' and (Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'iexpress.exe').is_file()


def _ondertekend(p: Path) -> bool:
    """Geldige digitale handtekening van OpenVPN Inc.?"""
    r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                        "$s = Get-AuthenticodeSignature -LiteralPath $env:JDMSI; \"$($s.Status)|$($s.SignerCertificate.Subject)\""],
                       env={**os.environ, 'JDMSI': str(p)}, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL, creationflags=GEEN_VENSTER)
    return bool(re.match(r'^Valid\|.*\bO="?OpenVPN', (r.stdout or '').strip()))


def _adres() -> str:
    try:
        t = requests.get(PAGINA, timeout=(10, 30)).text
        u = next(iter(re.findall(r'https://[^"\s<>]+/OpenVPN-\d+\.\d+\.\d+-I\d+-amd64\.msi', t)), '')
        if urlparse(u).hostname in BRON:
            return u
    except requests.RequestException as e:
        log.info('OpenVPN-downloadpagina niet te lezen: %s', e)
    return STANDAARD


def msi() -> Path:
    """De OpenVPN-installatie (x64): een keer ophalen bij OpenVPN, 30 dagen bewaren, altijd de handtekening controleren."""
    with _SLOT:
        map_ = app_map() / 'openvpn'
        p = map_ / 'openvpn-amd64.msi'
        if p.is_file() and time.time() - p.stat().st_mtime < 30 * 86400 and _ondertekend(p):
            return p
        map_.mkdir(parents=True, exist_ok=True)
        tmp = map_ / 'nieuw.msi'   # .msi-uitgang is nodig voor de controle van de handtekening
        try:
            u = _adres()
            with requests.get(u, timeout=(10, 120), stream=True) as r:
                r.raise_for_status()
                with open(tmp, 'wb') as f:
                    for blok in r.iter_content(1 << 16):
                        f.write(blok)
            if not _ondertekend(tmp):
                raise ApiFout('De gedownloade OpenVPN-installatie heeft geen geldige handtekening van OpenVPN en is niet gebruikt.')
            os.replace(tmp, p)
            log.info('OpenVPN-installatie opgehaald: %s (%d kB)', u, p.stat().st_size // 1024)
        except (requests.RequestException, OSError) as e:
            if p.is_file() and _ondertekend(p):
                return p   # liever een iets oudere, ondertekende versie dan niets
            raise ApiFout(f'De OpenVPN-installatie ophalen bij openvpn.net lukte niet: {e}') from e
        finally:
            tmp.unlink(missing_ok=True)
        return p


def _gebruiker_regel(naam: str, gebruiker: str) -> str:
    """OpenVPN GUI vult de gebruikersnaam alvast in (pfSense let op hoofdletters). De GUI bewaart hem als UTF-16 in het register."""
    if not gebruiker:
        return 'rem'
    waarde = (gebruiker + '\0').encode('utf-16-le').hex().upper()
    return f'reg add "HKCU\\Software\\OpenVPN-GUI\\configs\\{naam}" /v username /t REG_BINARY /d {waarde} /f >nul 2>nul'


def maak(doel: Path, naam: str, tekst: str, titel: str, gebruiker: str = '') -> Path:
    """doel = pad van de exe, naam = naam van de verbinding in OpenVPN, tekst = de .ovpn-configuratie."""
    if not kan():
        raise ApiFout('Een Windows-installer (.exe) maken kan alleen in de Windows-versie van de app.')
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', naam):
        raise ApiFout('Ongeldige naam voor de VPN-verbinding.')
    bron = msi()
    werk = Path(tempfile.mkdtemp(prefix='jdvpn-'))
    try:
        shutil.copyfile(bron, werk / 'openvpn.msi')
        (werk / 'client.ovpn').write_bytes(tekst.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))
        (werk / 'installeer.cmd').write_bytes(INSTALLEER.replace('@@NAAM@@', naam).replace('@@GEBRUIKER@@', _gebruiker_regel(naam, gebruiker)).replace('\n', '\r\n').encode('ascii'))
        uit = werk / 'uit.exe'
        sed = SED.replace('@@DOEL@@', str(uit)).replace('@@MAP@@', str(werk) + '\\').replace('@@TITEL@@', re.sub(r'[^A-Za-z0-9 .&()-]', ' ', titel)[:60])
        (werk / 'pakket.sed').write_bytes(sed.replace('\n', '\r\n').encode('mbcs'))
        ix = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'iexpress.exe'
        subprocess.run([str(ix), '/N', '/Q', str(werk / 'pakket.sed')], cwd=str(werk), timeout=180, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=GEEN_VENSTER)
        if not uit.is_file() or uit.stat().st_size < bron.stat().st_size // 2:
            raise ApiFout('De Windows-installer maken is mislukt (IExpress gaf geen bestand).')
        shutil.move(str(uit), str(doel))
        return doel
    except subprocess.TimeoutExpired as e:
        raise ApiFout('De Windows-installer maken duurde te lang.') from e
    finally:
        shutil.rmtree(werk, ignore_errors=True)   # hier stond ook de private sleutel
