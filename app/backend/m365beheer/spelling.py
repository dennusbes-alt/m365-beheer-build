"""Spellingscontrole in het app-venster (v2.103.3, Windows/WebView2).

- WebView2 gebruikt de spellingscontrole van Windows. Het woordenboek wordt in het profiel (Preferences) op Nederlands gezet,
  anders controleert het venster soms in het Engels en is normale Nederlandse tekst overal rood.
- Heeft Windows geen Nederlands (taal niet geïnstalleerd), dan zet de app de rode lijnen uit: die zouden alleen in het Engels
  controleren. De schrijfhulp (AI) controleert dan de spelling.
- pywebview zet het rechtermuismenu uit; daardoor zag je geen suggesties. `rechtsklik_aan` zet het standaardmenu weer aan
  (de interface laat het alleen in tekstvelden en bij geselecteerde tekst toe).
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

log = logging.getLogger('m365beheer')


def windows_heeft_nederlands() -> bool:
    """True als Nederlands bij de Windows-talen van de gebruiker staat (daar hoort het spellingswoordenboek bij)."""
    if sys.platform != 'win32':
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Control Panel\International\User Profile') as k:
            try:
                talen, _ = winreg.QueryValueEx(k, 'Languages')
                if any(str(t).lower().startswith('nl') for t in talen or []):
                    return True
            except OSError:
                pass
            i = 0
            while True:
                try:
                    naam = winreg.EnumKey(k, i)
                except OSError:
                    break
                if naam.lower().startswith('nl'):
                    return True
                i += 1
    except OSError:
        return False
    return False


def profiel_instellen(profiel: Path) -> bool:
    """Zet in het WebView2-profiel de spellingscontrole op Nederlands (of uit zonder Nederlands woordenboek). Geeft aan of hij aan staat."""
    nl = windows_heeft_nederlands()
    pad = profiel / 'EBWebView' / 'Default' / 'Preferences'
    try:
        data = json.loads(pad.read_text(encoding='utf-8')) if pad.exists() else {}
    except (OSError, ValueError):
        data = {}
    sp = data.setdefault('spellcheck', {})
    sp['dictionaries'] = ['nl-NL', 'nl'] if nl else []
    sp['dictionary'] = 'nl-NL' if nl else ''
    sp['use_spelling_service'] = False
    data.setdefault('browser', {})['enable_spellchecking'] = nl
    data.setdefault('intl', {})['accept_languages'] = 'nl-NL,nl,en-US,en'
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        pad.write_text(json.dumps(data), encoding='utf-8')
    except OSError as e:
        log.warning('Spellingscontrole instellen lukte niet: %s', e)
    log.info('Spellingscontrole: %s', 'Nederlands' if nl else 'uit (Windows heeft geen Nederlands woordenboek)')
    return nl


def rechtsklik_aan() -> None:
    """Rechtermuismenu van WebView2 aan (spellingssuggesties). pywebview zet het buiten debug uit."""
    try:
        from webview.platforms import edgechromium as ec
    except Exception:  # noqa: BLE001
        return
    oud = ec.EdgeChrome.on_webview_ready
    if getattr(oud, '_jd', False):
        return

    def on_webview_ready(self, sender, args):
        oud(self, sender, args)
        try:
            if args.IsSuccess:
                sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
        except Exception as e:  # noqa: BLE001
            log.warning('Rechtermuismenu aanzetten lukte niet: %s', e)
    on_webview_ready._jd = True
    ec.EdgeChrome.on_webview_ready = on_webview_ready


def rechtsklik_mac() -> bool:
    """Rechtermuismenu op de Mac aan (v2.130.1). pywebview maakt het menu buiten debug altijd leeg, waardoor knippen, kopieren en
    plakken met de rechtermuisknop nergens werkte. De interface laat het menu alleen toe in invoervelden en bij geselecteerde tekst."""
    try:
        import objc
        from webview.platforms import cocoa

        def willOpenMenu_withEvent_(self, menu, event):  # noqa: N802
            return None   # menu van macOS laten staan
        objc.classAddMethods(cocoa.BrowserView.WebKitHost, [willOpenMenu_withEvent_])
        return True
    except Exception as e:  # noqa: BLE001
        log.warning('Rechtermuismenu op de Mac aanzetten lukte niet: %s', e)
        return False
