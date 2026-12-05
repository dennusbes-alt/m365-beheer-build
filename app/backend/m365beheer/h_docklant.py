"""Klantdossier met de documenten per map, direct in de app (v2.116.4).

`doc.klant {org, fresh}` haalt bij één IT Glue-organisatie live de mappen (document_folders) en de documenten op (zonder map en per map,
6 tegelijk) en geeft een boom terug: eerst de 9 vaste mappen (h_itgluemap.MAPPEN, ook als ze nog niet bestaan), daarna overige mappen,
met submappen (bijv. per project onder 8. Projectdocumentatie). Flexible assets van de klant (werkinstructies, oude app-documenten) komen
uit de kennisindex als die er al is. 5 minuten per klant onthouden; lezen gaat via doc.lees (vindt deze documenten via `vind`).
Hangt niet af van de volledige kennisindex: de klant opent dus direct, ook vlak na het starten van de app.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
VERS = 300
_CACHE: dict = {}            # orgId -> (tijd, ruw)
_BEKEND: dict = {}           # documentId ('d123') -> document (voor doc.lees / doc.bulk / doc.opslaan)
_lock = threading.Lock()


def ophalen_klantdocs(org_id) -> dict:
    """Mappen en documenten van één organisatie (los te vervangen in de testmodus)."""
    from . import h_docweergave as DW
    from . import h_itglue as IG
    from . import h_itgluemap as MAP
    from .clients import Draden
    try:
        mappen, ok, fout = MAP._mappen_van(org_id), True, ''
    except MAP.MapNiet as e:
        mappen, ok, fout = [], False, str(e)
    pad = f'/organizations/{org_id}/relationships/documents'

    def lijst(fid):
        try:
            return fid, IG._alle(pad, {'filter[document_folder_id]': fid or 'null', 'filter[archived]': 'false'}, 3000)
        except ApiFout as e:
            log.info('IT Glue-documenten (organisatie %s, map %s): %s', org_id, fid, e)
            return fid, []
    with Draden(max_workers=6) as ex:
        res = list(ex.map(lijst, [None] + [m['id'] for m in mappen]))
    docs, gezien = [], set()
    for fid, l in res:
        for d in l:
            if str(d['id']) in gezien:
                continue
            gezien.add(str(d['id']))
            a = d.get('attributes') or {}
            docs.append({'id': f"d{d['id']}", 'title': str(a.get('name') or 'Zonder titel')[:200], 'folder': str(a.get('document-folder-id') or fid or '') or None,
                         'updated': (a.get('updated-at') or '')[:10], 'url': a.get('resource-url') or '',
                         'text': DW.tekst(DW.document_html(a.get('content')))[:6000]})
    return {'folders': mappen, 'docs': docs, 'supported': ok, 'error': fout}


def vergeet(org_id=None) -> None:
    with _lock:
        if org_id is None:
            _CACHE.clear()
        else:
            _CACHE.pop(str(org_id), None)


def vind(doc_id) -> dict | None:
    with _lock:
        return _BEKEND.get(str(doc_id))


def _ruw(org_id, vers: bool) -> dict:
    k = str(org_id)
    with _lock:
        item = _CACHE.get(k)
    if item and not vers and time.time() - item[0] < VERS:
        return item[1]
    begin = time.time()
    r = ophalen_klantdocs(org_id)
    log.info('Klantdossier IT Glue %s: %d mappen, %d documenten in %.1f s', org_id, len(r['folders']), len(r['docs']), time.time() - begin)
    with _lock:
        _CACHE[k] = (time.time(), r)
    return r


@api('doc.klant')
def doc_klant(c: Ctx, b: dict) -> dict:
    """Mappen met hun documenten (boom) + losse documenten + flexible assets van één klant."""
    from . import h_itglue as IG
    from . import h_itgluemap as MAP
    from .h_docitglue import _org
    from .h_documentatie import EIGEN
    _zet_auth(c)
    o = _org(str(b.get('org') or ''))
    r = _ruw(o['id'], bool(b.get('fresh')))
    snip = lambda t: re.sub(r'\s+', ' ', t or '')[:180]  # noqa: E731
    vorm = lambda d: {'id': d['id'], 'title': d['title'], 'updated': d['updated'], 'url': d['url'], 'snippet': snip(d.get('text')),  # noqa: E731
                      'own': MAP.is_eigen(o['id'], str(d['id'])[1:]), 'type': 'Document'}
    with _lock:
        for d in r['docs']:
            _BEKEND[d['id']] = {**d, 'org': o['name'], 'orgId': o['id'], 'type': 'Document', 'soort': ''}
    knopen = {m['id']: {'id': m['id'], 'name': m['name'], 'parent': m['parent'], 'url': m.get('url') or '', 'key': None, 'present': True,
                        'docs': [], 'children': []} for m in r['folders']}
    los = []
    for d in sorted(r['docs'], key=lambda x: x['title'].lower()):
        (knopen[d['folder']]['docs'] if d['folder'] in knopen else los).append(vorm(d))
    top = []
    for k in knopen.values():
        (knopen[k['parent']]['children'] if k['parent'] in knopen else top).append(k)
    vaste = []
    for sl, label, _ in MAP.MAPPEN:
        naam = MAP.naam(sl)
        k = next((x for x in top if x['name'] == naam), None)
        if k:
            top.remove(k)
            k['key'] = sl
        else:
            k = {'id': None, 'name': naam, 'parent': None, 'url': '', 'key': sl, 'present': False, 'docs': [], 'children': []}
        vaste.append(k)

    def tel(k):
        k['children'].sort(key=lambda x: x['name'].lower())
        k['count'] = len(k['docs']) + sum(tel(x) for x in k['children'])
        return k['count']
    for k in vaste + top:
        tel(k)
    assets = [{'id': d['id'], 'title': d['title'], 'type': d['type'], 'updated': d.get('updated') or '', 'url': d.get('url') or '',
               'snippet': snip(d.get('text')), 'own': d['type'] in EIGEN.values()}
              for d in IG._INDEX.get('docs') or [] if not str(d['id']).startswith('d') and str(d.get('orgId')) == str(o['id'])]
    return {'org': o['name'], 'orgId': o['id'], 'supported': r['supported'], 'error': r['error'], 'folders': vaste + sorted(top, key=lambda x: x['name'].lower()),
            'loose': los, 'assets': sorted(assets, key=lambda x: (x['type'], x['title'].lower())), 'assetsLoading': not IG._INDEX.get('t'),
            'total': len(r['docs']) + len(assets), 'at': datetime.now().strftime('%H:%M')}
