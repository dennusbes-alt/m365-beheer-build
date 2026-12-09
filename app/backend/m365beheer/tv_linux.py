"""Linux (v2.129.0): de app in een eigen Chromium-venster. Bedoeld voor de tv-pc met het schermaccount (--scherm: schermvullend, vanzelf
bijwerken, nooit in slaap), maar zonder --scherm werkt dezelfde app ook als gewoon venster.

- Aanmelden gebeurt in datzelfde venster (server._aanmelden). Het browserprofiel onthoudt de Microsoft-aanmelding ('Aangemeld blijven'),
  zodat het scherm na een herstart vanzelf weer aanmeldt; tokens staan alleen in het geheugen van de app.
- Loopt de browser vast of valt hij weg, dan start de app hem opnieuw. Sluiten (Alt+F4) stopt de app.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import lokaal

log = logging.getLogger('m365beheer')
CHROMIUM = ['google-chrome-stable', 'google-chrome', '/snap/bin/chromium', 'chromium', 'chromium-browser', 'microsoft-edge-stable', 'microsoft-edge', 'brave-browser']
STIL = 20 * 60          # zo lang niets van het scherm gehoord: browser opnieuw starten
_slot = None


def browser() -> tuple[str, bool] | None:
    """(pad, is Firefox) van de eerste bruikbare browser."""
    for naam in CHROMIUM:
        if pad := shutil.which(naam):
            return pad, False
    pad = shutil.which('firefox') or shutil.which('firefox-esr')
    return (pad, True) if pad else None


def profiel(pad: str, firefox: bool) -> Path:
    """Een snap-browser mag niet in verborgen mappen schrijven: daar het profiel in de eigen snap-map."""
    snap = 'firefox' if firefox else 'chromium'
    if pad.startswith('/snap/') or '/snap/' in os.path.realpath(pad) or (firefox and Path('/snap/bin/firefox').exists()):
        p = Path.home() / 'snap' / snap / 'common' / 'justdata-scherm'
    else:
        p = lokaal.app_map() / ('firefox' if firefox else 'browser')
    p.mkdir(parents=True, exist_ok=True)
    os.chmod(p, 0o700)
    return p


def opdracht(url: str, scherm: bool) -> list[str] | None:
    b = browser()
    if not b:
        return None
    pad, firefox = b
    prof = profiel(pad, firefox)
    if firefox:
        return [pad, '--new-instance', '--profile', str(prof), *(['--kiosk'] if scherm else []), url]
    return [pad, f'--user-data-dir={prof}', '--no-first-run', '--no-default-browser-check', '--password-store=basic', '--lang=nl', '--disable-session-crashed-bubble',
            '--hide-crash-restore-bubble', '--noerrdialogs', '--disable-features=Translate', *(['--kiosk', url] if scherm else ['--start-maximized', f'--app={url}'])]


FIREFOX_STIL = {   # geen balken, vragen of welkomstpagina's over het dashboard
    'datareporting.policy.dataSubmissionEnabled': False, 'datareporting.policy.firstRunURL': '', 'datareporting.healthreport.uploadEnabled': False,
    'toolkit.telemetry.reportingpolicy.firstRun': False, 'browser.translations.automaticallyPopup': False, 'browser.translations.enable': False,
    'browser.aboutwelcome.enabled': False, 'browser.shell.checkDefaultBrowser': False, 'browser.sessionstore.resume_from_crash': False,
    'browser.startup.homepage_override.mstone': 'ignore', 'signon.rememberSignons': False, 'termsofuse.bypassNotification': True}


def stil_profiel(pad: str, firefox: bool) -> None:
    """Eigen browserprofiel: vertaalvenster, meldingsbalken en wachtwoord bewaren uit. Cookies blijven zoals ze zijn."""
    prof = profiel(pad, firefox)
    try:
        prof.mkdir(parents=True, exist_ok=True)
        if firefox:
            (prof / 'user.js').write_text(''.join(f'user_pref({json.dumps(k)}, {json.dumps(v)});\n' for k, v in FIREFOX_STIL.items()), encoding='utf-8')
            return
        p = prof / 'Default' / 'Preferences'
        p.parent.mkdir(parents=True, exist_ok=True)
        d = json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}
        d.setdefault('translate', {})['enabled'] = False
        d['credentials_enable_service'] = False
        p.write_text(json.dumps(d), encoding='utf-8')
    except (OSError, ValueError) as e:
        log.info('Browserprofiel instellen: %s', e)


def schoon_milieu() -> dict:
    """Omgeving voor andere programma's: zonder de bibliotheken van deze app (anders start de browser soms niet)."""
    env = dict(os.environ)
    oud = env.pop('LD_LIBRARY_PATH_ORIG', None)
    if getattr(sys, 'frozen', False):
        env.pop('LD_LIBRARY_PATH', None)
        if oud:
            env['LD_LIBRARY_PATH'] = oud
    return env


def _wakker() -> None:
    """Schermbeveiliging en energiestand uit (X11). De interface houdt het scherm ook zelf wakker (Wake Lock)."""
    for cmd in (['xset', 's', 'off'], ['xset', 's', 'noblank'], ['xset', '-dpms']):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, env=schoon_milieu(), capture_output=True, timeout=10, check=False)


def _bijwerken() -> None:
    """Scherm zonder toetsenbord: nieuwe versies vanzelf installeren, bij het opstarten en anders 's nachts."""
    from .updater import UPDATER
    begin = time.time()
    while True:
        try:
            s = UPDATER.status()
            if s.get('canInstall') and (time.time() - begin < 600 or 2 <= datetime.now().hour < 5):
                log.info('Scherm: versie %s installeren', s.get('latest'))
                UPDATER.installeren()
                return
        except Exception as e:  # noqa: BLE001
            log.info('Scherm bijwerken: %s', e)
        time.sleep(3600)
        UPDATER._controleer()


def alleen() -> bool:
    """Maar één keer tegelijk: een tweede start zou het browserprofiel delen met de eerste."""
    global _slot
    import fcntl
    p = lokaal.app_map()
    p.mkdir(parents=True, exist_ok=True)
    _slot = open(p / 'scherm.lock', 'w')
    try:
        fcntl.flock(_slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def start(app, url: str, scherm: bool) -> bool:
    """Venster openen en bewaken tot de app stopt. False = geen geschikte browser gevonden."""
    cmd = opdracht(url, scherm)
    if not cmd:
        return False
    os.environ.setdefault('PYTHON_KEYRING_BACKEND', 'keyring.backends.null.Keyring')   # nooit een wachtwoordvraag van de sleutelbos op het scherm
    if scherm:
        try:
            _wakker()
        except (OSError, subprocess.SubprocessError) as e:
            log.info('Scherm wakker houden: %s', e)
        if not os.environ.get('M365_GEEN_UPDATE'):
            threading.Thread(target=_bijwerken, daemon=True, name='scherm-update').start()
    import signal
    signal.signal(signal.SIGTERM, lambda *_: app.stop.set())   # bijwerken of afsluiten van de pc: ook de browser netjes sluiten
    merk = next((x.split('=', 1)[1] for x in cmd if x.startswith('--user-data-dir=')), '')
    if merk and shutil.which('pkill'):   # achtergebleven browser van een vorige keer: die zou het adres van toen blijven tonen
        subprocess.run(['pkill', '-f', '--', f'--user-data-dir={merk}'], capture_output=True, check=False)
        time.sleep(1)
    stil_profiel(*browser())
    kort = 0
    while not app.stop.is_set():
        begin = time.time()
        app.laatste_ping = begin
        log.info('Browser starten: %s', cmd[0])
        p = subprocess.Popen(cmd, env=schoon_milieu(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        herstart = False
        while p.poll() is None and not app.stop.wait(1):
            if scherm and time.time() - app.laatste_ping > STIL:
                log.info('Scherm: %d minuten niets gehoord, browser opnieuw starten', STIL // 60)
                herstart = True
                break
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
        if app.stop.is_set() or (p.returncode == 0 and not herstart and time.time() - begin > 5):
            break   # gewoon gesloten
        kort = kort + 1 if time.time() - begin < 20 else 0
        log.info('Browser gestopt (code %s)', p.returncode)
        if kort >= (30 if scherm else 2):
            return False
        app.stop.wait(min(60, 3 * (kort + 1)))
    app.afsluiten()
    return True
