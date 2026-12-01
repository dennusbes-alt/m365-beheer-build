"""Windows: het app-venster bedienen zonder pywebview-aanroepen vanuit andere threads (v2.70).

Waarom: pywebview (WinForms via pythonnet) voert venster-acties uit met Invoke op de GUI-thread en houdt intussen de Python-GIL
vast. Draait er op dat moment Python-code op de GUI-thread (bijv. een moved/resized-event), dan wachten beide op elkaar: het
venster 'reageert niet' (zag je direct na het inloggen, als de app zichzelf naar voren haalde terwijl je het venster aanklikte).
Daarom hier alles via de Win32-API met ctypes: ctypes geeft de GIL vrij tijdens de aanroep en heeft de GUI-thread niet nodig.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes

log = logging.getLogger('m365beheer')
_user32 = ctypes.windll.user32 if os.name == 'nt' else None
_HWND: dict = {}


def _vind(titel: str) -> int:
    """Het hoofdvenster van dit proces met deze titel (of het eerste zichtbare venster van dit proces)."""
    if not _user32:
        return 0
    h = _HWND.get('h')
    if h and _user32.IsWindow(h):
        return h
    pid = os.getpid()
    gevonden: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def per(hwnd, _):
        p = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and _user32.IsWindowVisible(hwnd):
            n = _user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            _user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.startswith(titel):
                gevonden.insert(0, hwnd)
            elif buf.value:
                gevonden.append(hwnd)
        return True
    _user32.EnumWindows(per, 0)
    if gevonden:
        _HWND['h'] = gevonden[0]
        return gevonden[0]
    return 0


def naar_voren(titel: str) -> None:
    """Venster naar voren (en herstellen als het geminimaliseerd is), zonder pywebview."""
    h = _vind(titel)
    if not h:
        return
    try:
        if _user32.IsIconic(h):
            _user32.ShowWindow(h, 9)   # SW_RESTORE (gemaximaliseerd blijft gemaximaliseerd)
        # Windows staat voorgrond alleen toe na invoer: een toets zonder betekenis (0xE8). Geen ALT: die zette het menu van het actieve
        # venster (bijv. Windows Verkenner) aan, waardoor dat venster leek vast te lopen.
        _user32.keybd_event(0xE8, 0, 0, 0)
        _user32.keybd_event(0xE8, 0, 2, 0)
        _user32.SetForegroundWindow(h)
    except Exception as e:  # noqa: BLE001
        log.info('Venster naar voren: %s', e)


def proces_tonen(pid: int, titel: str = '') -> bool:
    """Venster van een ander proces (bijv. extern bureaublad) terughalen: herstellen, op een scherm zetten en naar voren."""
    gevonden: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def per(hwnd, _):
        p = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and _user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(300)
            _user32.InternalGetWindowText(hwnd, buf, 300)   # stuurt geen bericht: nooit wachten op een bezig venster
            if buf.value and (not titel or titel in buf.value):
                gevonden.append(hwnd)
        return True
    _user32.EnumWindows(per, 0)
    for h in gevonden[:1]:
        if _user32.IsIconic(h):
            _user32.ShowWindowAsync(h, 9)
        r = wintypes.RECT()
        _user32.GetWindowRect(h, ctypes.byref(r))
        balk = wintypes.RECT(r.left + 60, r.top + 4, r.right - 60, r.top + 40)   # de balk moet te pakken zijn
        _user32.MonitorFromRect.restype = ctypes.c_void_p
        if not _user32.IsIconic(h) and not _user32.MonitorFromRect(ctypes.byref(balk), 0):
            _user32.SetWindowPos(wintypes.HWND(h), wintypes.HWND(0), 80, 60, 0, 0, 0x4001 | 0x0004)   # NOSIZE | ASYNC | NOZORDER
        _user32.keybd_event(0xE8, 0, 0, 0)
        _user32.keybd_event(0xE8, 0, 2, 0)
        for waar in (-1, -2):   # even bovenop, daarna gewoon
            _user32.SetWindowPos(wintypes.HWND(h), wintypes.HWND(waar), 0, 0, 0, 0, 0x4003)
        _user32.SetForegroundWindow(h)
    return bool(gevonden)


class _WP(ctypes.Structure):
    _fields_ = [('length', wintypes.UINT), ('flags', wintypes.UINT), ('showCmd', wintypes.UINT), ('ptMin', wintypes.POINT),
                ('ptMax', wintypes.POINT), ('rc', wintypes.RECT)]


def stand_bewaken(titel: str, bewaar, interval: float = 2.0) -> None:
    """Vensterstand (grootte, positie, gemaximaliseerd) elke paar seconden uitlezen en bewaren als hij veranderd is.
    Vervangt de moved/resized-events van pywebview (die liepen op de GUI-thread)."""
    def lus():
        vorige = None
        while True:
            time.sleep(interval)
            h = _vind(titel)
            if not h:
                continue
            try:
                wp = _WP()
                wp.length = ctypes.sizeof(_WP)
                if not _user32.GetWindowPlacement(h, ctypes.byref(wp)):
                    continue
                if wp.showCmd == 2:   # geminimaliseerd: niets bewaren
                    continue
                mx = wp.showCmd == 3
                r = wp.rc   # 'normale' positie, ook als het venster gemaximaliseerd is
                st = {'max': mx, 'x': int(r.left), 'y': int(r.top), 'w': int(r.right - r.left), 'h': int(r.bottom - r.top)}
                if st != vorige and st['w'] > 300 and st['h'] > 200:
                    vorige = st
                    bewaar(**st)
            except Exception as e:  # noqa: BLE001
                log.info('Vensterstand: %s', e)
    threading.Thread(target=lus, daemon=True, name='vensterstand').start()
