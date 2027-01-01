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


def in_mappen(lijst: list[dict]) -> bool:
    """Zitten er documenten uit mappen in dit antwoord? De lijst 'zonder map' geeft bij IT Glue meestal alle documenten van de organisatie."""
    return any((d.get('attributes') or {}).get('document-folder-id') for d in lijst)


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

    mist = []

    def lijst(fid):
        try:
            return fid, IG._alle(pad, {'filter[document_folder_id]': fid or 'null', 'filter[archived]': 'false'}, 3000)
        except ApiFout as e:
            log.info('IT Glue-documenten (organisatie %s, map %s): %s', org_id, fid, e)
            mist.append(fid)
            return fid, []
    res = [lijst(None)]
    if not in_mappen(res[0][1]):
        with Draden(max_workers=6) as ex:
            res += list(ex.map(lijst, [m['id'] for m in mappen]))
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
    return {'folders': mappen, 'docs': docs, 'supported': ok, 'error': fout, 'incomplete': bool(mist)}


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


# ---------------------------------------------------------------- Mappen beheren (v2.122.4): toevoegen, hernoemen en verwijderen (ook in bulk)
def _mappen_org(c: Ctx, b: dict) -> tuple[dict, list[dict]]:
    from .h_docitglue import _org
    _zet_auth(c)
    o = _org(str(b.get('org') or ''))
    return o, _ruw(o['id'], True)['folders']


def _vaste_ids(org_id) -> set:
    """De 9 vaste mappen van de app: niet hernoemen of verwijderen (de app maakt ze anders opnieuw en zet er documenten in)."""
    from . import h_itgluemap as MAP
    namen = {MAP.naam(k) for k, _, _ in MAP.MAPPEN}
    return {str(m['id']) for m in _ruw(org_id, False)['folders'] if not m['parent'] and m['name'] in namen}


def _klaar(org_id) -> None:
    with _lock:
        _CACHE.pop(str(org_id), None)


@api('doc.map.nieuw')
def doc_map_nieuw(c: Ctx, b: dict) -> dict:
    """{org, names: [..] of name, parent?}: een of meer nieuwe mappen (in de gekozen map, anders bovenaan)."""
    from . import h_itgluemap as MAP
    o, mappen = _mappen_org(c, b)
    parent = str(b.get('parent') or '') or None
    if parent and parent not in {str(m['id']) for m in mappen}:
        raise ApiFout('De bovenliggende map bestaat niet meer; vernieuw de lijst.')
    namen = [str(x).strip()[:250] for x in (b.get('names') or [b.get('name')]) if str(x or '').strip()]
    if not namen:
        raise ApiFout('Geef de map een naam.')
    al = {m['name'].lower() for m in mappen if str(m['parent'] or '') == str(parent or '')}
    gemaakt, fout = [], []
    for n in namen:
        if n.lower() in al:
            fout.append(f'{n}: bestaat al op deze plek')
            continue
        try:
            MAP._maak_map(o['id'], n, parent)
            gemaakt.append(n)
            al.add(n.lower())
        except ApiFout as e:
            fout.append(f'{n}: {e}')
    _klaar(o['id'])
    if gemaakt:
        c.L(f"IT Glue {o['name']}: map{'pen' if len(gemaakt) > 1 else ''} {', '.join(gemaakt)} aangemaakt.")
    return {'made': gemaakt, 'errors': fout}


@api('doc.map.hernoem')
def doc_map_hernoem(c: Ctx, b: dict) -> dict:
    """{org, items: [{id, name}]}: mappen hernoemen."""
    from . import h_itglue as IG
    o, mappen = _mappen_org(c, b)
    per = {str(m['id']): m for m in mappen}
    vast = _vaste_ids(o['id'])
    klaar, fout = [], []
    for x in b.get('items') or []:
        mid, n = str(x.get('id') or ''), str(x.get('name') or '').strip()[:250]
        m = per.get(mid)
        if not m:
            fout.append(f'{mid}: bestaat niet meer')
            continue
        if not n or n == m['name']:
            continue
        if mid in vast:
            fout.append(f"{m['name']}: vaste map van de app, de naam blijft zo")
            continue
        try:
            IG._req('PATCH', f"/organizations/{o['id']}/relationships/document_folders/{mid}",
                    body={'data': {'type': 'document-folders', 'attributes': {'name': n}}})
            klaar.append(f"{m['name']} -> {n}")
        except ApiFout as e:
            fout.append(f"{m['name']}: {e}")
    _klaar(o['id'])
    if klaar:
        c.L(f"IT Glue {o['name']}: hernoemd: {'; '.join(klaar)}.")
    return {'done': klaar, 'errors': fout}


@api('doc.map.weg')
def doc_map_weg(c: Ctx, b: dict) -> dict:
    """{org, ids}: lege mappen verwijderen (met hun lege submappen). Staan er nog documenten in, dan weigert de app: die blijven altijd staan."""
    from . import h_itgluemap as MAP
    from .h_documentatie import _probeer
    o, mappen = _mappen_org(c, b)
    per = {str(m['id']): m for m in mappen}
    kids: dict = {}
    for m in mappen:
        if m['parent']:
            kids.setdefault(str(m['parent']), []).append(str(m['id']))
    ruw = _ruw(o['id'], False)   # zojuist vers opgehaald door _mappen_org
    docs = ruw['docs']

    def onder(mid):
        return [mid] + [y for k in kids.get(mid, []) for y in onder(k)]
    vast = _vaste_ids(o['id'])
    gekozen = [str(i) for i in b.get('ids') or [] if str(i) in per]
    # alleen de bovenste van de keuze (een submap van een gekozen map gaat vanzelf mee)
    alle = {x for i in gekozen for x in onder(i)}
    top = [i for i in gekozen if not any(i in onder(j)[1:] for j in gekozen if j != i)]
    if any(i in vast for i in top):
        raise ApiFout('De vaste mappen van de app (1 t/m 9) kun je niet verwijderen; de app maakt ze anders opnieuw aan.')
    met_docs = sum(1 for d in docs if str(d.get('folder')) in alle)
    if met_docs:
        raise ApiFout(f"Er {'staat nog 1 document' if met_docs == 1 else f'staan nog {met_docs} documenten'} in {'deze map' if len(top) == 1 else 'deze mappen'} (of een submap). "
                      'Maak de map eerst leeg: verplaats of archiveer de documenten, daarna kun je de map verwijderen.')
    if ruw.get('incomplete'):
        raise ApiFout('IT Glue gaf niet alle documenten door, dus de app weet niet zeker of de map leeg is. Er is niets verwijderd; probeer het zo opnieuw.')
    klaar, fout = [], []
    for i in top:
        volgorde = list(reversed(onder(i)))   # eerst de diepste submappen
        for mid in volgorde:
            try:
                _probeer([('DELETE', f"/organizations/{o['id']}/relationships/document_folders/{mid}", None),
                          ('DELETE', f"/organizations/{o['id']}/relationships/document_folders",
                           {'data': [{'type': 'document-folders', 'attributes': {'id': int(mid)}}]})], 'map verwijderen')
                if mid == i:
                    klaar.append(per[mid]['name'])
            except ApiFout as e:
                fout.append(f"{per[mid]['name']}: {e}")
                break
    with MAP._lock:   # onthouden map-id's (bijv. projectmappen) van verwijderde mappen vergeten
        d = MAP.GEDEELD.lees_json('itglue-mappen', 0)
        e_ = d.get(str(o['id'])) or {}
        if any(str(v) in alle for v in e_.values()):
            d[str(o['id'])] = {k: v for k, v in e_.items() if str(v) not in alle}
            MAP.GEDEELD.schrijf_raw('itglue-mappen', d)
        MAP._GEHEUGEN.pop(str(o['id']), None)
    _klaar(o['id'])
    if klaar:
        c.L(f"IT Glue {o['name']}: map{'pen' if len(klaar) > 1 else ''} {', '.join(klaar)} verwijderd.")
    return {'done': klaar, 'errors': fout}
