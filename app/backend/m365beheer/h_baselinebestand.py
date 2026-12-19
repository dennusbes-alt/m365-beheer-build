"""Bestanden van Baselines op de Justdata-rootsite (SharePoint, map 'Justdata beheer/Baselines'), versleuteld en gecomprimeerd.

Voor alles wat te groot is voor de gedeelde lijst: vastgelegde policies van eigen baselines (sjablonen/<baseline>.bin), de dagelijkse
back-up per klant (backup/<tid>/<datum>.bin) en de wijzigingshistorie (historie/<tid>.bin). Sleutel (Fernet) gedeeld als
'baselines-sleutel' in de verborgen lijst; zonder Justdata-login niets.
"""
from __future__ import annotations

import gzip
import json
import threading
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from .clients import ApiFout

MAP = 'Justdata beheer/Baselines'
_lk = threading.Lock()
_SLEUTEL: dict = {}


def _fernet() -> Fernet:
    from .h_backup import GEDEELD
    with _lk:
        if 'f' in _SLEUTEL:
            return _SLEUTEL['f']
        d = GEDEELD.lees_json('baselines-sleutel', 3600)
        if not isinstance(d, dict) or not d.get('key'):
            w, tag = GEDEELD.lees_vers_tag('baselines-sleutel')
            try:
                d = json.loads(w) if w else {}
            except ValueError:
                d = {}
            if not d.get('key'):
                from .h_backup import Botsing
                nieuw = {'key': Fernet.generate_key().decode()}
                try:
                    GEDEELD.schrijf_als('baselines-sleutel', json.dumps(nieuw), tag)
                    d = nieuw
                except Botsing:   # een collega was net eerder: diens sleutel gebruiken
                    d = json.loads(GEDEELD.lees_vers_tag('baselines-sleutel')[0] or '{}')
                if not d.get('key'):
                    raise ApiFout('De sleutel voor de baseline-bestanden kon niet worden aangemaakt.')
        _SLEUTEL['f'] = Fernet(d['key'].encode())
        return _SLEUTEL['f']


def _sp():
    from .h_declaratie import _graph
    return _graph()


def schrijf(pad: str, obj) -> None:
    from .h_declaratie import _upload
    g, site = _sp()
    _upload(g, site, f'{MAP}/{pad}', _fernet().encrypt(gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode())))


def lees(pad: str):
    from .clients import GB
    g, site = _sp()
    r = g.s.get(f"{GB}/sites/{site}/drive/root:/{quote(MAP + '/' + pad)}:/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=90)
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise ApiFout(f'Bestand lezen in SharePoint lukte niet ({r.status_code}).', r.status_code)
    try:
        return json.loads(gzip.decompress(_fernet().decrypt(r.content)))
    except (InvalidToken, OSError, ValueError) as e:
        raise ApiFout('Het bestand kon niet worden gelezen of ontsleuteld.') from e


def lijst(map_: str) -> list[str]:
    """Bestandsnamen in een map (leeg als de map niet bestaat)."""
    from .clients import GB
    g, site = _sp()
    url, uit = f"{GB}/sites/{site}/drive/root:/{quote(MAP + '/' + map_)}:/children?$select=name&$top=999", []
    while url:
        r = g.s.get(url, headers={'Authorization': 'Bearer ' + g._token()}, timeout=60)
        if r.status_code == 404:
            return []
        if r.status_code >= 400:
            raise ApiFout(f'Map lezen in SharePoint lukte niet ({r.status_code}).', r.status_code)
        j = r.json()
        uit += [x['name'] for x in j.get('value') or []]
        url = j.get('@odata.nextLink')
    return sorted(uit)


def weg(pad: str) -> None:
    from .clients import GB
    g, site = _sp()
    r = g.s.delete(f"{GB}/sites/{site}/drive/root:/{quote(MAP + '/' + pad)}", headers={'Authorization': 'Bearer ' + g._token()}, timeout=60)
    if r.status_code >= 400 and r.status_code != 404:
        raise ApiFout(f'Bestand verwijderen in SharePoint lukte niet ({r.status_code}).', r.status_code)
