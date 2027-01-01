"""Tekst op het klembord zetten vanuit de app zelf (v2.170), voor als het venster dat niet mag (Mac) of geen focus heeft.
De tekst kan een wachtwoord zijn: nooit loggen, nooit op schijf, en via stdin (nooit in de opdrachtregel)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .clients import ApiFout
from .context import Ctx, api

MAX = 2_000_000


def _windows(t: str) -> bool:
    import ctypes
    from ctypes import wintypes as w
    u, k = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True)
    k.GlobalAlloc.argtypes, k.GlobalAlloc.restype = [w.UINT, ctypes.c_size_t], w.HGLOBAL
    k.GlobalLock.argtypes, k.GlobalLock.restype = [w.HGLOBAL], w.LPVOID
    k.GlobalUnlock.argtypes = [w.HGLOBAL]
    k.GlobalFree.argtypes = [w.HGLOBAL]
    u.OpenClipboard.argtypes, u.SetClipboardData.argtypes, u.SetClipboardData.restype = [w.HWND], [w.UINT, w.HANDLE], w.HANDLE
    import time
    for _ in range(10):   # een ander programma kan het klembord even vasthouden
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        u.EmptyClipboard()
        data = t.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le') + b'\0\0'
        h = k.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        p = k.GlobalLock(h) if h else None
        if not p:
            return False
        ctypes.memmove(p, data, len(data))
        k.GlobalUnlock(h)
        if not u.SetClipboardData(13, h):   # CF_UNICODETEXT; daarna is het geheugen van Windows
            k.GlobalFree(h)
            return False
        return True
    finally:
        u.CloseClipboard()


def zet(t: str) -> bool:
    if os.name == 'nt':
        return _windows(t)
    if sys.platform == 'darwin':
        opdrachten = [['/usr/bin/pbcopy']]
    else:
        opdrachten = [x for x in (['wl-copy'], ['xclip', '-selection', 'clipboard'], ['xsel', '--clipboard', '--input']) if shutil.which(x[0])]
    for cmd in opdrachten:
        try:
            if subprocess.run(cmd, input=t.encode('utf-8'), timeout=5, env={**os.environ, 'LC_CTYPE': 'UTF-8'}, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


@api('app.klembord')
def app_klembord(c: Ctx, b: dict) -> dict:
    t = str(b.get('text') or '')
    if len(t) > MAX:
        raise ApiFout('Deze tekst is te lang om te kopiëren.')
    if not zet(t):
        raise ApiFout('Kopiëren lukt niet. Selecteer de tekst en druk op Ctrl+C (Mac: Cmd+C).')
    return {}
