"""Rechtsklik op de app in de Windows-taakbalk (v2.115): 'Nieuw ticket' en 'Nieuw venster' (jump list, taken van de app).

- `instellen()` zet bij het opstarten (alleen de gebouwde Windows-app) de taken in de jump list via de shell-API
  (ICustomDestinationList met ShellLinks naar de eigen exe met `--actie ticket` / `--actie venster`). Pure ctypes, geen extra pakketten.
- Klik je een taak aan terwijl de app al draait, dan start Windows de exe met dat argument; die tweede start geeft de actie door aan de
  lopende app (main.andere_instantie -> server /api/_instantie) en stopt. Draait de app nog niet, dan start hij gewoon en voert de actie
  na het inloggen uit.
- De interface haalt openstaande acties op met `app.actie` (bij het starten en zodra het venster de focus krijgt) en opent dan het
  venster Nieuw ticket. Zo roept niets buiten de GUI-thread het venster aan (zie main.py: dat kon vastlopen).
Mac: het Dock-menu kent pywebview niet; daar blijft de knop '+ Ticket' (Alt+N) in de app.
"""
from __future__ import annotations

import logging
import sys
import threading
from collections import deque

from .context import Ctx, api

log = logging.getLogger('m365beheer')
ACTIES = {'ticket', 'venster'}
_WACHT: deque = deque(maxlen=5)
_lock = threading.Lock()


def voeg_toe(actie: str) -> bool:
    if actie not in ACTIES:
        return False
    with _lock:
        _WACHT.append(actie)
    return True


@api('app.actie')
def app_actie(c: Ctx, b: dict) -> dict:
    """Openstaande acties uit de taakbalk ophalen (en wissen)."""
    with _lock:
        uit = list(_WACHT)
        _WACHT.clear()
    return {'acties': uit}


# ---------------------------------------------------------------- jump list (Windows-shell via COM, ctypes)
def instellen() -> None:
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return
    threading.Thread(target=_veilig, daemon=True, name='taakbalk').start()


def _veilig() -> None:
    try:
        _jumplist([('Nieuw ticket', '--actie ticket', 'Nieuw ticket aanmaken in Autotask'),
                   ('Nieuw venster', '--actie venster', 'Nog een venster van de app (zelfde login)')])
        log.info('Taakbalk: snelmenu (Nieuw ticket, Nieuw venster) ingesteld.')
    except Exception as e:  # noqa: BLE001 - nooit fataal: dan alleen geen snelmenu
        log.info('Taakbalk-snelmenu niet ingesteld: %s', e)


def _jumplist(taken: list[tuple[str, str, str]], app_id: str = '') -> None:
    import ctypes
    from ctypes import HRESULT, POINTER, WINFUNCTYPE, byref, c_int, c_uint, c_ushort, c_void_p, c_wchar_p, wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('a', wintypes.DWORD), ('b', wintypes.WORD), ('c', wintypes.WORD), ('d', ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [('vt', c_ushort), ('r1', c_ushort), ('r2', c_ushort), ('r3', c_ushort), ('p', c_void_p), ('p2', c_void_p)]

    ole32 = ctypes.oledll.ole32

    def guid(s: str) -> GUID:
        g = GUID()
        ole32.CLSIDFromString(c_wchar_p('{' + s + '}'), byref(g))
        return g

    def methode(obj: c_void_p, index: int, *args_t):
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        fn = WINFUNCTYPE(HRESULT, c_void_p, *args_t)(vtbl[index])
        return lambda *a: fn(obj, *a)

    def maak(clsid: str, iid: str) -> c_void_p:
        p = c_void_p()
        ole32.CoCreateInstance(byref(guid(clsid)), None, 1, byref(guid(iid)), byref(p))   # CLSCTX_INPROC_SERVER
        return p

    def vraag(obj: c_void_p, iid: str) -> c_void_p:
        p = c_void_p()
        methode(obj, 0, POINTER(GUID), POINTER(c_void_p))(byref(guid(iid)), byref(p))
        return p

    def los(obj: c_void_p) -> None:
        if obj:
            vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
            WINFUNCTYPE(c_uint, c_void_p)(vtbl[2])(obj)

    IID_IOBJECTARRAY = '92ca9dcd-5622-4bba-a805-5e9f541bd8c9'
    ole32.CoInitializeEx(None, 2)   # COINIT_APARTMENTTHREADED (eigen thread)
    exe = sys.executable
    lijst = maak('77f10cf0-3db5-4966-b520-b7c54fd35ed6', '6332debf-87b5-4670-90c0-5e57b408a49e')   # DestinationList / ICustomDestinationList
    if app_id:   # alleen voor de test: eigen AppUserModelID
        methode(lijst, 3, c_wchar_p)(app_id)
    weg = c_void_p()
    methode(lijst, 4, POINTER(c_uint), POINTER(GUID), POINTER(c_void_p))(byref(c_uint()), byref(guid(IID_IOBJECTARRAY)), byref(weg))   # BeginList
    los(weg)
    verz = maak('2d3468c1-36a7-43b6-ac24-d3f02fd9607a', '5632b1a4-e38a-400a-928a-d4cd63230295')   # EnumerableObjectCollection / IObjectCollection
    titel_key = PROPERTYKEY(guid('F29F85E0-4FF9-1068-AB91-08002B27B3D9'), 2)   # PKEY_Title
    bewaar = []
    for titel, args, uitleg in taken:
        link = maak('00021401-0000-0000-C000-000000000046', '000214F9-0000-0000-C000-000000000046')   # ShellLink / IShellLinkW
        methode(link, 20, c_wchar_p)(exe)                        # SetPath
        methode(link, 11, c_wchar_p)(args)                       # SetArguments
        methode(link, 7, c_wchar_p)(uitleg)                      # SetDescription
        methode(link, 17, c_wchar_p, c_int)(exe, 0)              # SetIconLocation
        winkel = vraag(link, '886d8eeb-8cf2-4446-8d02-cdba1dbdcf99')   # IPropertyStore
        buf = ctypes.create_unicode_buffer(titel)
        bewaar.append(buf)
        pv = PROPVARIANT(31, 0, 0, 0, ctypes.cast(buf, c_void_p), None)   # VT_LPWSTR
        methode(winkel, 6, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(byref(titel_key), byref(pv))   # SetValue
        methode(winkel, 7)()                                     # Commit
        los(winkel)
        methode(verz, 5, c_void_p)(link)                         # AddObject
        los(link)
    rij = vraag(verz, IID_IOBJECTARRAY)
    methode(lijst, 7, c_void_p)(rij)                             # AddUserTasks
    methode(lijst, 8)()                                          # CommitList
    los(rij)
    los(verz)
    los(lijst)
