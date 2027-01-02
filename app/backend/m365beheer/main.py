"""Startpunt: Microsoft 365 beheer (Justdata)."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import (__version__, h_afwijkingen, h_controle, h_logboek, h_klembord, h_m365extra, h_procklaar, h_administratie, h_afwezig, h_apparaten, h_compliance, h_readiness, h_retentie, h_rapport, h_backup, h_bcdrextra, h_autotask, h_dmarc, h_inky, h_handtekening, h_inkyvenster, h_inkybeleid, h_intune, h_klantstandaard, h_macapple, h_edrduiding, h_edropruim, h_kiosk, h_tablets, h_bewerkprinter, h_macstandaard, h_klantteams, h_spmappen, h_spapp, h_ca, h_management, h_klantrapport, h_klantrapportage, h_tevredenheid, h_portaal, h_blokuren, h_mark, h_itglue, h_servicedesk, h_sdniveau, h_facturatie, h_timesheet, h_sales, h_vervanging, h_contractdocs, h_signify, h_toegang, h_wijzigingen, h_projecten, h_projecttemplates, h_projectwerk, h_projectklant, h_projectkompas, h_projectplanning, h_planvoorstel, h_labeluitleg, h_labelplan, h_m365standaard, h_baselines, h_baselinebewaking, h_baselinerapport, h_inrichtingrapport, h_hardening, h_overzetten, h_uitleg, h_aankondiging, h_wachtwoord, h_myglue_intune, h_saasbeleid, h_alignement, h_projectafspraak, h_licentieregelen, h_labelsm365, h_printbeheer, h_printgroepen, h_aibeheer, h_docitglue, h_docklant, h_itgluemap, h_oplevering, h_console, h_verkenner, h_rdp, h_problem, h_telproc, h_apparaatbeheer, h_hulpmiddelen, h_netwerk, h_netweb, h_uniuitrol, h_gebruikersrollen, h_taken, h_achtergrond, h_print, h_apps, h_profielbewerken, h_crosstenant, h_drive, h_m365kopie, h_postvakkopie, h_pst, h_inlog, h_rmm, h_rmmmeldingen, h_rmminfo, h_voorraad, h_inventaris, h_todo, h_ticketlog, h_ticket, h_ticketextra, h_appinrichting, h_bedrijf, h_reactiemail, h_mailantwoord, h_pakbon, h_productimport, h_bestelproces, h_taakticket, h_mgcijfers, h_dashboard, h_capaciteit, h_klantdashboard, h_edr, h_edrbeleid, h_unifi, h_pfsense, h_pfupdate, h_vpnmail, h_svproc, h_scherm, h_siem, h_siemsoc, h_darkweb, h_bullphish, h_importexport, h_pax8, h_pax8inkoop, h_pax8opzeggen, h_pax8contract, h_koppel, h_bpcampagne, h_gdapnieuw, h_kaseya, h_sla, h_abonnementen, h_kaseyacontrole, h_wachten, h_zoeken, h_licenties, h_offerteaanvraag, h_offerteverzend, h_ipone, h_tijdgoedkeuring, h_licentievergelijk, h_pax8concept, h_meldingen, h_apparatenrapport, h_winupdates, h_wupatch, h_wumeting, h_win11, h_omgevingen, h_contracten, h_servicecall, h_prijzen, h_kennis, h_documentatie, h_draytek, h_orbi, h_afvinklijst, h_inuit, h_mail, h_declaratie, h_tweede, h_zelftest, h_advies, h_auto_blokken, rechten, h_authenticatie, h_bedreiging, h_exchange, h_gebruikers, h_medewerkersrapport,  # noqa: F401  (registreert de API)
               h_domeinen, h_gebruikers_bulk, h_groepen, h_automatisering, h_health, h_huisstijl, h_migratie, h_sessie, h_sharepoint, klussen, voorkeuren, h_livetest)   # h_livetest als laatste: legt de echte handlers vast
from .server import App, bewaak_browser
from .updater import UPDATER, naam_bijwerken

TITEL = 'Justdata beheer'


# v2.77.2: klein genoeg voor Windows-snap (Win+pijltjes, snap-indelingen, kwart scherm op een laptop); de interface past zich aan.
VENSTER_MIN = (520, 420)

def bron_pad() -> Path:
    """Map met de gebouwde interface (ook binnen een PyInstaller-bundel)."""
    basis = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent.parent))
    for kandidaat in (basis / 'web', basis / 'frontend' / 'dist'):
        if (kandidaat / 'index.html').is_file():
            return kandidaat
    raise SystemExit('De interface is niet gevonden. Bouw eerst de frontend (npm run build).')


def logging_instellen() -> None:
    """Logboek in de gebruikersmap (of anders de tijdelijke map). Bevat nooit tokens of wachtwoorden."""
    lg = logging.getLogger('m365beheer')
    lg.setLevel(logging.INFO)
    logging.getLogger('msal').setLevel(logging.WARNING)
    for map_ in (Path(os.path.expanduser('~')), Path(tempfile.gettempdir())):
        try:
            h = RotatingFileHandler(map_ / 'm365-beheer-app-log.txt', maxBytes=1_000_000, backupCount=1, encoding='utf-8')
        except OSError:
            continue
        h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        lg.addHandler(h)
        return
    lg.addHandler(logging.NullHandler())


def schermen() -> list[tuple[int, int, int, int]]:
    """Alle schermen (x, y, breedte, hoogte) in dezelfde coördinaten als de vensters. Leeg als dat niet lukt."""
    try:
        import webview
        return [(int(s.x), int(s.y), int(s.width), int(s.height)) for s in webview.screens if s.width > 0 and s.height > 0]
    except Exception:  # noqa: BLE001
        return []


def scherm_bij(lijst: list, x=None, y=None):
    """Het scherm waar punt (x, y) op ligt; anders het hoofdscherm (dat 0,0 bevat), anders het eerste."""
    if x is not None and y is not None:
        for s in lijst:
            if s[0] <= x < s[0] + s[2] and s[1] <= y < s[1] + s[3]:
                return s
    return next((s for s in lijst if s[0] <= 0 < s[0] + s[2] and s[1] <= 0 < s[1] + s[3]), lijst[0] if lijst else None)


def binnen_scherm(lijst: list, w: int, h: int, x=None, y=None, cascade: int = 0, scherm=None) -> dict:
    """Grootte en positie voor een venster dat altijd op één scherm past (twee schermen: nooit over beide uitgerekt).
    Zonder geldige positie: gecentreerd op het scherm (met een kleine verschuiving per extra venster)."""
    s = scherm or scherm_bij(lijst, None if x is None else x + 80, None if y is None else y + 15)   # de titelbalk moet op een scherm liggen
    if not s:
        return {'w': w, 'h': h, 'x': x, 'y': y}
    w, h = min(w, max(VENSTER_MIN[0], s[2] - 16)), min(h, max(VENSTER_MIN[1], s[3] - 48))
    op_scherm = x is not None and s[0] <= x + 80 < s[0] + s[2] and s[1] <= y + 15 < s[1] + s[3]
    if not op_scherm:
        x, y = s[0] + (s[2] - w) // 2 + cascade, s[1] + max(0, (s[3] - h) // 2 - 20) + cascade
    x = max(s[0], min(x, s[0] + s[2] - w))   # helemaal op dit scherm, niet half op het andere
    y = max(s[1], min(y, s[1] + s[3] - h - 40))
    return {'w': w, 'h': h, 'x': x, 'y': y}


def venster_stand(lijst: list | None = None) -> dict:
    """Laatst gebruikte venstergrootte en -positie (alleen weergave-instellingen, geen accountgegevens), gecontroleerd tegen de
    schermen van nu: een losgekoppeld scherm of een venster dat over twee schermen was uitgerekt komt netjes op één scherm."""
    from . import lokaal
    st = {'w': 1440, 'h': 920}
    try:
        d = lokaal.lees('venster.json', {}) or {}
        if int(d.get('w', 0)) >= 1024 and int(d.get('h', 0)) >= 680:
            st.update(w=int(d['w']), h=int(d['h']))
        if d.get('x') is not None:
            st.update(x=int(d['x']), y=int(d.get('y', 0)))
        st['max'] = bool(d.get('max'))
    except (TypeError, ValueError):
        pass
    if lijst:
        st.update(binnen_scherm(lijst, st['w'], st['h'], st.get('x'), st.get('y')))
    elif st.get('x') is not None and not (-4000 < st['x'] < 8000 and -100 < st['y'] < 5000):
        st.pop('x', None)
        st.pop('y', None)
    return st


_venster_timer = None


def venster_stand_bewaren(st: dict) -> None:
    """Bewaren met een korte vertraging (tijdens slepen komen er veel gebeurtenissen)."""
    import threading
    from . import lokaal
    global _venster_timer
    if _venster_timer:
        _venster_timer.cancel()
    _venster_timer = threading.Timer(0.8, lambda: lokaal.schrijf('venster.json', dict(st)))
    _venster_timer.daemon = True
    _venster_timer.start()


def snelkoppelingen_herstellen() -> None:
    """Windows: snelkoppelingen naar deze app die nog argumenten van de oude PowerShell-versie bevatten (Start.vbs)
    op de achtergrond opschonen. Zo werkt starten vanuit het Startmenu en bureaublad weer zoals het hoort."""
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return
    import subprocess
    import threading
    exe = str(Path(sys.executable).resolve()).replace("'", "''")
    ps = ("$sh = New-Object -ComObject WScript.Shell; "
          "foreach ($m in @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))) { "
          "Get-ChildItem -LiteralPath $m -Filter '*.lnk' -ErrorAction SilentlyContinue | ForEach-Object { "
          "$l = $sh.CreateShortcut($_.FullName); "
          f"if ($l.TargetPath -eq '{exe}' -and $l.Arguments) {{ $l.Arguments = ''; $l.Save() }} }} }}")

    def run() -> None:
        try:
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps], timeout=60,
                           capture_output=True, creationflags=0x08000000)   # CREATE_NO_WINDOW
        except Exception as e:  # noqa: BLE001 - nooit fataal
            logging.getLogger('m365beheer').info('Snelkoppelingen controleren niet gelukt: %s', e)
    threading.Thread(target=run, daemon=True, name='snelkoppelingen').start()


def _instantie_pad() -> Path:
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Justdata' / 'M365Beheer-instantie.json'


def instantie_vastleggen(app) -> None:
    """Poort en een eenmalige sleutel van deze lopende app in het eigen gebruikersprofiel (geen tokens): een tweede start van de
    app vraagt hiermee een nieuw venster in deze sessie, in plaats van een nieuwe app waarin je opnieuw moet inloggen."""
    try:
        p = _instantie_pad()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({'port': app.port, 'key': app.instantie_sleutel, 'pid': os.getpid()}), encoding='utf-8')
    except OSError as e:
        logging.getLogger('m365beheer').info('Instantie vastleggen: %s', e)


def andere_instantie(actie: str = '') -> bool:
    """True als er al een app draait die een nieuw venster heeft geopend (of de actie uit de taakbalk uitvoert)."""
    import urllib.request
    try:
        d = json.loads(_instantie_pad().read_text(encoding='utf-8'))
        req = urllib.request.Request(f"http://127.0.0.1:{int(d['port'])}/api/_instantie", data=json.dumps({'actie': actie}).encode(), method='POST',
                                     headers={'X-Instantie': str(d['key']), 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=3) as r:
            ok = r.status == 200
        if ok:
            logging.getLogger('m365beheer').info('App draaide al: nieuw venster geopend in de lopende app.')
        return ok
    except Exception:  # noqa: BLE001 - geen lopende app (of oude stand): gewoon starten
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description=TITEL)
    ap.add_argument('--browser', action='store_true', help='Open in de standaardbrowser in plaats van een eigen venster')
    ap.add_argument('--dev', action='store_true', help='Ontwikkelmodus: vaste poort 8765, geen venster')
    ap.add_argument('--mock', action='store_true', help='Testgegevens gebruiken (geen Microsoft-verbinding)')
    ap.add_argument('--scherm', action='store_true', help='Linux: schermvullend op de tv, met het schermaccount')
    ap.add_argument('--actie', default='', help='Vanuit de taakbalk: ticket (nieuw ticket) of venster (nieuw venster)')
    # Onbekende argumenten negeren: een oude snelkoppeling kan nog argumenten meegeven, en dan mag de app niet stilletjes stoppen
    args, onbekend = ap.parse_known_args()

    logging_instellen()
    if onbekend:
        logging.getLogger('m365beheer').info('Onbekende startargumenten genegeerd: %s', onbekend)
    snelkoppelingen_herstellen()
    # Updatecontrole meteen starten: loopt parallel aan het opstarten en blokkeert nooit
    if not os.environ.get('M365_GEEN_UPDATE'):
        UPDATER.start()
        threading.Thread(target=naam_bijwerken, daemon=True, name="naam").start()
    else:
        UPDATER.klaar.set()
    if args.mock or os.environ.get('M365_MOCK'):
        from . import mock  # noqa: F401  (vervangt de API door testgegevens)

    from . import taakbalk
    if sys.platform == 'win32' and not args.dev and not args.browser and andere_instantie(args.actie):
        return   # de app draaide al: daar is een nieuw venster geopend (zelfde login), deze start stopt
    linux = sys.platform.startswith('linux') and not args.dev and not args.browser
    if linux:
        from . import tv_linux
        if not tv_linux.alleen():
            print('De app draait al op deze computer.')
            return
    if args.actie == 'ticket':
        taakbalk.voeg_toe('ticket')   # na het inloggen opent de app het venster Nieuw ticket
    taakbalk.instellen()
    app = App(bron_pad(), token=os.environ.get('M365_TOKEN') if args.dev else None)
    url = app.start(int(os.environ.get('M365_POORT') or 8765) if args.dev else 0)   # M365_POORT: tweede testserver naast een andere
    logging.getLogger('m365beheer').info('Versie %s gestart op poort %s', __version__, app.port)
    UPDATER.stoppen = app.afsluiten

    if args.dev:
        print(url, flush=True)
        bewaak_browser(app) if not os.environ.get('M365_GEEN_STOP') else app.stop.wait()
        return

    if linux:
        app.tv = app.staat.auth.geen_browser = True
        if tv_linux.start(app, url, args.scherm):
            return
        app.tv = app.staat.auth.geen_browser = False
        print('Geen Chrome of Chromium gevonden; de standaardbrowser wordt gebruikt.')
    elif not args.browser:
        try:
            # Een venster dat je niet ziet (geminimaliseerd of achter een ander venster) tekent niet en krijgt geen voorrang (v2.82): met de
            # vroegere opties (GPU altijd aan, nooit afremmen) werden Windows Verkenner en de taakbalk traag zolang de app open stond.
            # Alleen timers blijven normaal lopen, anders komen meldingen te laat.
            os.environ.setdefault('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', ' '.join([
                '--disable-features=ElasticOverscroll', '--allow-file-access-from-files', '--enable-accelerated-video-decode',
                '--disable-background-timer-throttling', '--lang=nl-NL', '--accept-lang=nl-NL,nl']))
            import webview
            webview.settings['ALLOW_DOWNLOADS'] = True
            # Venster zoals de gebruiker het de vorige keer had (grootte, positie, gemaximaliseerd)
            scherm_lijst = schermen()
            st = venster_stand(scherm_lijst)
            venster = webview.create_window(TITEL, url + '&hoofd=1', width=st['w'], height=st['h'], x=st.get('x'), y=st.get('y'),
                                            maximized=bool(st.get('max')), min_size=VENSTER_MIN, background_color='#06263d', text_select=True)   # v2.161: zelfde donkerblauw als het inlogscherm (geen lichte flits)
            stand = {'min': False, 'max': bool(st.get('max'))}

            def bij_afsluiten():   # timers open: eerst in de app vragen (boeken of weggooien), daarna sluit de app zelf
                try:
                    from .h_ticketlog import afsluiten_vragen
                    return False if afsluiten_vragen() else None
                except Exception:  # noqa: BLE001
                    return None
            venster.events.closing += bij_afsluiten

            def sluit_venster() -> None:
                try:
                    venster.destroy()
                except Exception:  # noqa: BLE001
                    app.afsluiten()
                    os._exit(0)
            app.sluit_venster = sluit_venster

            def bewaar(**kw) -> None:
                st.update(kw)
                venster_stand_bewaren(st)
            if sys.platform == 'win32':
                # Geen pywebview-events of venster-aanroepen vanuit andere threads: dat kon vastlopen (deadlock GIL/GUI-thread,
                # 'reageert niet' na het inloggen). Vensterstand en naar voren halen gaan via de Win32-API (venster_win).
                from . import venster_win
                venster_win.stand_bewaken(TITEL, bewaar)
                app.naar_voren = lambda: threading.Thread(target=venster_win.naar_voren, args=(TITEL,), daemon=True).start()
            else:
                venster.events.maximized += lambda: (stand.update(max=True, min=False), bewaar(max=True))
                venster.events.minimized += lambda: stand.update(min=True)
                venster.events.restored += lambda: (stand.update(min=False, max=False), bewaar(max=False))
                venster.events.resized += lambda w, h: (not stand['max'] and not stand['min']) and bewaar(w=int(w), h=int(h))
                # Bij maximaliseren meldt Windows kort een positie als -7,-7: die is geen echte vensterpositie
                venster.events.moved += lambda x, y: (not stand['max'] and not stand['min'] and not (x < 0 and y < 0)) and bewaar(x=int(x), y=int(y))

            def naar_voren() -> None:
                # Alleen naar voren halen; grootte en (gemaximaliseerde) stand blijven zoals de gebruiker ze heeft ingesteld
                try:
                    if stand['min']:
                        venster.restore()
                        if stand['max']:
                            venster.maximize()
                    venster.on_top = True
                    venster.on_top = False
                except Exception:
                    pass
            if sys.platform != 'win32':
                app.naar_voren = naar_voren

            def _hoofd_scherm():
                # Nieuwe vensters openen gecentreerd op het scherm van het hoofdvenster (laatst bekende plek); daarna vrij naar het andere scherm te slepen
                return scherm_bij(scherm_lijst, (st.get('x') or 0) + 80, (st.get('y') or 0) + 15)

            def meekijkvenster(url: str, titel: str, bij_sluiten):
                # Web remote (Datto RMM) in een eigen venster: sluiten = sessie klaar (tijd wordt geboekt).
                # Datto vraagt eerst om in te loggen en stuurt daarna naar de algemene startpagina: dan zelf terug naar
                # web remote van dit apparaat (tot de web remote-pagina één keer geladen is, max. 4 keer).
                import re as _re
                from urllib.parse import urlsplit
                pos = binnen_scherm(scherm_lijst, 1366, 860, cascade=40, scherm=_hoofd_scherm()) if scherm_lijst else {'w': 1366, 'h': 860, 'x': None, 'y': None}
                w = webview.create_window(titel, url, width=pos['w'], height=pos['h'], x=pos['x'], y=pos['y'], min_size=VENSTER_MIN, background_color='#ffffff', text_select=True)
                doel = urlsplit(url)
                stand = {'ok': False, 'n': 0}

                def geladen() -> None:
                    try:
                        nu = urlsplit(w.get_current_url() or '')
                    except Exception:
                        return
                    if nu.netloc == doel.netloc and nu.path.rstrip('/') == doel.path.rstrip('/'):
                        stand['ok'] = True   # web remote van dit apparaat is open
                        return
                    if nu.netloc.endswith('datto.com') and stand.get('fout', 0) < 2:
                        # v2.123.6: foutpagina van de Datto-login (bijv. 'Response code: 500' op auth.datto.com, meestal een verlopen
                        # inlogpoging): de inlog opnieuw beginnen vanaf de web remote-link in plaats van op de foutpagina te blijven.
                        try:
                            tekst = str(w.evaluate_js("document.body ? document.body.innerText.slice(0, 600) : ''") or '')
                        except Exception:
                            tekst = ''
                        if _re.search(r'problem serving this page|response code:\s*5\d\d|something went wrong', tekst, _re.I):
                            stand['fout'] = stand.get('fout', 0) + 1
                            logging.getLogger('m365beheer').info('Meekijken: foutpagina van Datto (%s), inloggen opnieuw starten (%d)', nu.netloc, stand['fout'])
                            time.sleep(1.5 * stand['fout'])
                            w.load_url(url)
                            return
                    if stand['ok'] or stand['n'] >= 4 or not nu.netloc:
                        return
                    if _re.search(r'login|signin|sso|oauth|auth|idp|microsoftonline|okta|mfa|2fa|verify', nu.netloc + nu.path, _re.I):
                        return   # nog aan het inloggen
                    if nu.netloc.endswith(('centrastage.net', 'datto.com', 'rmm.datto.com')):
                        stand['n'] += 1
                        logging.getLogger('m365beheer').info('Meekijken: na inloggen terug naar web remote (%s)', nu.netloc)
                        w.load_url(url)
                w.events.loaded += geladen
                w.events.closed += lambda: bij_sluiten()
                return w
            from . import h_rmm
            h_rmm.VENSTER = meekijkvenster
            from . import draytek_web   # beheerpagina van een DrayTek (back-up, firmware): onzichtbaar venster
            draytek_web.VENSTER = lambda adres: webview.create_window('DrayTek', adres, width=1280, height=900, hidden=True)
            from . import h_inkyvenster   # INKY: de medewerker logt zelf in, daarna zet de app de handtekening erin

            def inkyvenster(url: str, titel: str, bij_sluiten):
                pos = binnen_scherm(scherm_lijst, 1200, 820, cascade=40, scherm=_hoofd_scherm()) if scherm_lijst else {'w': 1200, 'h': 820, 'x': None, 'y': None}
                w = webview.create_window(titel, url, width=pos['w'], height=pos['h'], x=pos['x'], y=pos['y'], min_size=VENSTER_MIN, background_color='#ffffff', text_select=True)
                w.events.closed += lambda: bij_sluiten()
                return w
            h_inkyvenster.VENSTER = inkyvenster
            venster.events.closed += lambda: h_inkybeleid.sluit()   # het verborgen venster van INKY zou de app anders open houden
            teller = {'n': 1}

            def nieuw_venster(hash_: str = '') -> bool:
                # Tweede (derde, ...) venster van dezelfde app: zelfde Python-proces, dus dezelfde login (tokens alleen in het
                # geheugen hier). Het adres heeft het sessietoken, net als het hoofdvenster; niets gaat buiten deze pc.
                teller['n'] += 1
                pos = binnen_scherm(scherm_lijst, 1280, 840, cascade=30 * ((teller['n'] - 2) % 6), scherm=_hoofd_scherm()) if scherm_lijst else {'w': 1280, 'h': 840, 'x': None, 'y': None}
                webview.create_window(f"{TITEL} ({teller['n']})", url + (f'#{hash_}' if hash_ else ''), width=pos['w'], height=pos['h'], x=pos['x'], y=pos['y'],
                                      min_size=VENSTER_MIN, background_color='#f2f6f9', text_select=True)
                return True
            app.nieuw_venster = nieuw_venster
            if sys.platform == 'win32':
                instantie_vastleggen(app)

            def stoppen() -> None:   # na het starten van een update: afmelden en venster sluiten
                from .h_ticketlog import AFSLUITEN
                AFSLUITEN['ok'] = True
                app.afsluiten()
                try:
                    venster.destroy()
                except Exception:
                    os._exit(0)
            UPDATER.stoppen = stoppen
            # Keuze Justdata (v2.40): de Datto RMM-login in het meekijkvenster blijft bewaard, zodat niemand steeds opnieuw
            # inlogt. Daarvoor een vast webview-profiel buiten OneDrive. Microsoft-tokens blijven alleen in het geheugen
            # van de Python-kant; in het profiel staan alleen websitecookies (Datto) en weergave-instellingen.
            if sys.platform == 'win32':
                profiel = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Justdata' / 'M365Beheer-webview'
            else:
                from . import lokaal
                profiel = lokaal.app_map() / 'webview'
            try:
                profiel.mkdir(parents=True, exist_ok=True)
                if sys.platform == 'win32':
                    from . import spelling   # Nederlandse spellingscontrole + rechtsklik met suggesties (v2.103.3)
                    spelling.profiel_instellen(profiel)
                    spelling.rechtsklik_aan()
                if sys.platform == 'darwin':
                    from . import spelling
                    spelling.rechtsklik_mac()
                webview.start(private_mode=False, storage_path=str(profiel))
            except TypeError:   # oudere pywebview zonder storage_path
                webview.start(private_mode=False)
            app.afsluiten()      # venster dicht = afmelden
            return
        except Exception as e:  # geen WebView beschikbaar: dan de browser
            logging.getLogger('m365beheer').warning('Eigen venster niet beschikbaar (%s), browser wordt gebruikt.', e)

    webbrowser.open(url)
    bewaak_browser(app)


if __name__ == '__main__':
    main()
