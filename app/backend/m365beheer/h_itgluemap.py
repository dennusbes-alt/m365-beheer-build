"""Vaste mappenstructuur in IT Glue per klant (v2.116).

Elke klant krijgt in IT Glue (Documents) dezelfde mappen, zodat documentatie overal herkenbaar op dezelfde plek staat:
  1. Microsoft 365-omgeving   2. Werkplekken en servers   3. Back-up en herstel   4. Contactpersonen en escalatie
  5. Netwerk   6. Beheeraccounts en toegang   7. Afspraken en procedures   8. Projectdocumentatie   9. Servicedesk
De nummers houden de volgorde in IT Glue gelijk (IT Glue sorteert op naam). Bestaande mappen met (bijna) dezelfde naam worden
hergebruikt en hernoemd naar de vaste naam; er wordt nooit iets verwijderd of verplaatst.

Wat de app naar IT Glue schrijft, komt als Document in de juiste map (`bewaar`):
- automatische documenten (Microsoft 365, werkplekken, back-up, contactpersonen) in map 1-4,
- projectdocumentatie en opleveringsdocumenten in 8. Projectdocumentatie/<projectnummer projectnaam>,
- oplossingen uit tickets (werkinstructies, kennisopbouw) in 9. Servicedesk,
- 'Nieuw document' in de map die je kiest (standaard op soort).
IT Glue-API: GET/POST/PATCH /organizations/{org}/relationships/document_folders (name, parent-id), documenten met document_folder_id,
inhoud als secties (POST /documents/{id}/relationships/sections, Document::Text) en daarna PATCH /documents/{id}/publish.
Kent de omgeving nog geen mappen via de API (IT Glue rolt dat uit tot in 2026), dan `MapNiet` en de oude werkwijze (flexible assets).
Stand gedeeld: 'itglue-mappen' {orgId: {sleutel: mapId, 'p:<projectId>': mapId}} en 'itglue-docs' {orgId: {sleutel: documentId}}.
NIET getest met een echte IT Glue: veldnamen bij POST documents (underscore of streepje: beide geprobeerd), publish, attachments op documents.
"""
from __future__ import annotations

import base64
import html as _h
import logging
import re
import threading
import time
import uuid
from datetime import datetime

from .clients import ApiFout, achtergrond_fn
from .context import API, Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')

MAPPEN = [
    ('m365', 'Microsoft 365-omgeving', r'microsoft ?365|m365|office ?365|o365|tenant'),
    ('werkplekken', 'Werkplekken en servers', r'werkplek|server|hardware|apparat|computers?'),
    ('backup', 'Back-up en herstel', r'back-?up|herstel|recovery'),
    ('contacten', 'Contactpersonen en escalatie', r'contactperso|escalat'),
    ('netwerk', 'Netwerk', r'^netwerk|network'),
    ('toegang', 'Beheeraccounts en toegang', r'beheer.?account|toegang|access'),
    ('procedures', 'Afspraken en procedures', r'afspra|procedure'),
    ('project', 'Projectdocumentatie', r'^project'),
    ('servicedesk', 'Servicedesk', r'servicedesk|service ?desk|tickets?$'),
]
LABEL = {k: n for k, n, _ in MAPPEN}
# Soort van 'Nieuw document' -> map
SOORT_MAP = {'Netwerkdocumentatie': 'netwerk', 'Opleverdocument': 'project', 'Configuratie': 'm365', 'Handleiding': 'procedures', 'Procedure': 'procedures', 'Overig': 'procedures'}


def naam(k: str) -> str:
    i = next(i for i, (x, _, _) in enumerate(MAPPEN) if x == k)
    return f'{i + 1}. {LABEL[k]}'


class MapNiet(ApiFout):
    """IT Glue-omgeving kent (nog) geen mappen via de API."""


_lock = threading.Lock()
_GEHEUGEN: dict = {}          # orgId -> (tijd, {sleutel: id})
_NIET = {'t': 0.0, 'reden': ''}   # mappen-API geweigerd: 30 min niet opnieuw proberen


def _ig():
    from . import h_itglue as IG
    if IG._sleutel() is None:
        raise ApiFout('IT Glue is nog niet gekoppeld (app-beheerder: Instellingen > IT Glue).')
    return IG


def _schoon(n: str) -> str:
    return re.sub(r'^[\s\d.)\-_]+', '', str(n or '')).strip().lower()


def _stand(titel: str, vers: bool = False) -> dict:
    return GEDEELD.lees_json(titel, 0 if vers else 120)


def _stand_zet(titel: str, org_id, sleutel: str, waarde) -> None:
    from .h_afwijkingen import muteer

    def doe(d):   # met versiecontrole: raakt een document-id zoek, dan komt er een tweede document in IT Glue
        e = d.setdefault(str(org_id), {})
        if waarde is None:
            e.pop(sleutel, None)
        else:
            e[sleutel] = waarde
    with _lock:
        muteer(titel, doe)


def _mappen_van(org_id) -> list[dict]:
    IG = _ig()
    if _NIET['t'] and time.time() - _NIET['t'] < 1800:
        raise MapNiet(_NIET['reden'])
    try:
        lijst = IG._alle(f'/organizations/{org_id}/relationships/document_folders', None, 2000)
    except ApiFout as e:
        if e.status in (403, 404, 405, 501):
            _NIET.update(t=time.time(), reden=f'IT Glue staat mappen (Document Folders) via de API nog niet toe ({e}).')
            log.info('IT Glue-mappen: %s', e)
            raise MapNiet(_NIET['reden'], e.status) from None
        raise
    _NIET['t'] = 0.0
    uit = []
    for f in lijst:
        a = f.get('attributes') or {}
        uit.append({'id': str(f['id']), 'name': a.get('name') or '', 'parent': str(a.get('parent-id') or '') or None,
                    'count': a.get('total-documents-count') if a.get('total-documents-count') is not None else a.get('documents-count'),
                    'url': a.get('resource-url') or ''})
    return uit


def _maak_map(org_id, naam_: str, parent: str | None = None) -> str:
    IG = _ig()
    attr = {'name': naam_[:250], 'parent-id': int(parent) if parent else None}
    r = IG._req('POST', f'/organizations/{org_id}/relationships/document_folders', body={'data': {'type': 'document-folders', 'attributes': attr}})
    return str((r.get('data') or {}).get('id'))


def structuur(org_id, toepassen: bool = True) -> dict:
    """Mappen van één organisatie controleren en (toepassen) ontbrekende aanmaken / bestaande hernoemen. Geeft {sleutel: map} terug."""
    IG = _ig()
    mappen = _mappen_van(org_id)
    top = [m for m in mappen if not m['parent']]
    ouders = {m['parent'] for m in mappen if m['parent']}   # mappen met submappen = eigen indeling (bijv. een IT Glue-sjabloon): niet overnemen op een losse woordtreffer
    uit, gedaan = {}, []
    for k, label, rx in MAPPEN:
        doel = naam(k)
        m = next((x for x in top if x['name'] == doel), None) or next((x for x in top if _schoon(x['name']) == label.lower()), None) \
            or next((x for x in top if x['id'] not in ouders and re.search(rx, _schoon(x['name']), re.I)), None)
        if m and m['name'] != doel and toepassen:
            try:
                IG._req('PATCH', f"/organizations/{org_id}/relationships/document_folders/{m['id']}",
                        body={'data': {'type': 'document-folders', 'attributes': {'name': doel}}})
                gedaan.append(f"'{m['name']}' hernoemd naar '{doel}'")
                log.info('IT Glue-map %s: %s hernoemd naar %s', org_id, m['name'], doel)
                m = {**m, 'name': doel}
            except ApiFout as e:
                log.info('IT Glue-map hernoemen (%s): %s', m['name'], e)
        if not m and toepassen:
            m = {'id': _maak_map(org_id, doel), 'name': doel, 'parent': None, 'count': 0, 'url': ''}
            gedaan.append(f"'{doel}' aangemaakt")
        if m:
            top = [x for x in top if x['id'] != m['id']]
        uit[k] = {'key': k, 'label': label, 'name': doel, 'id': m['id'] if m else None, 'present': bool(m) and m['name'] == doel,
                  'count': (m or {}).get('count'), 'url': (m or {}).get('url') or ''}
    if toepassen:
        ids = {k: v['id'] for k, v in uit.items() if v['id']}
        with _lock:
            _GEHEUGEN[str(org_id)] = (time.time(), ids)
        with _lock:
            d = GEDEELD.lees_json('itglue-mappen', 0)
            d[str(org_id)] = {**(d.get(str(org_id)) or {}), **ids}
            GEDEELD.schrijf_raw('itglue-mappen', d)
    overig = [{'name': x['name'], 'count': x['count']} for x in top]
    return {'folders': [uit[k] for k, _, _ in MAPPEN], 'other': overig, 'done': gedaan,
            'complete': all(v['present'] for v in uit.values())}


def map_id(org_id, k: str, vers: bool = False) -> str:
    """Id van de vaste map (wordt zo nodig met de hele structuur aangemaakt). vers = opnieuw kijken in IT Glue."""
    if not vers:
        with _lock:
            g = _GEHEUGEN.get(str(org_id))
        if g and time.time() - g[0] < 3600 and g[1].get(k):
            return g[1][k]
        bekend = (_stand('itglue-mappen').get(str(org_id)) or {}).get(k)
        if bekend:
            return bekend
    return structuur(org_id, True)['folders'][[x for x, _, _ in MAPPEN].index(k)]['id']


def submap(org_id, k: str, sleutel: str, titel: str) -> str:
    """Submap onder een vaste map (bijv. per project), op naam gevonden of aangemaakt; id gedeeld onthouden."""
    bekend = (_stand('itglue-mappen').get(str(org_id)) or {}).get(sleutel)
    if bekend:
        return bekend
    ouder = map_id(org_id, k)
    m = next((x for x in _mappen_van(org_id) if x['parent'] == str(ouder) and x['name'].strip().lower() == titel.strip().lower()), None)
    mid = m['id'] if m else _maak_map(org_id, titel, ouder)
    _stand_zet('itglue-mappen', org_id, sleutel, mid)
    return mid


# ---------------------------------------------------------------- documenten in een map
def _publiceer(did: str) -> None:
    IG = _ig()
    for pad in (f'/documents/{did}/publish',):
        try:
            IG._req('PATCH', pad)
        except ApiFout as e:
            log.info('IT Glue-document %s publiceren: %s', did, e)


def _secties_zetten(did: str, inhoud_html: str) -> None:
    IG = _ig()
    try:
        secties = IG._alle(f'/documents/{did}/relationships/sections', None, 500)
    except ApiFout:
        secties = []
    tekst = [s for s in secties if str((s.get('attributes') or {}).get('resource-type') or '').endswith('Text')]
    if tekst:
        IG._req('PATCH', f"/documents/{did}/relationships/sections/{tekst[0]['id']}",
                body={'data': {'type': 'document-sections', 'attributes': {'content': inhoud_html}}})
        for s in secties:   # alleen wat de app zelf eerder schreef staat erin; extra tekstsecties weg zodat er niets dubbel staat
            if s['id'] != tekst[0]['id'] and str((s.get('attributes') or {}).get('resource-type') or '').endswith('Text'):
                try:
                    IG._req('DELETE', f"/documents/{did}/relationships/sections/{s['id']}")
                except ApiFout:
                    pass
    else:
        IG._req('POST', f'/documents/{did}/relationships/sections',
                body={'data': {'type': 'document-sections', 'attributes': {'resource-type': 'Document::Text', 'content': inhoud_html}}})
    _publiceer(did)


def _nieuw_document(org_id, folder: str, titel: str) -> dict:
    IG = _ig()
    fout = None
    for attr in ({'organization_id': int(org_id), 'name': titel, 'document_folder_id': int(folder)},
                 {'organization-id': int(org_id), 'name': titel, 'document-folder-id': int(folder)}):
        try:
            r = IG._req('POST', f'/organizations/{org_id}/relationships/documents', body={'data': {'type': 'documents', 'attributes': attr}})
            d = r.get('data') or {}
            a = d.get('attributes') or {}
            if str(a.get('document-folder-id') or folder) != str(folder):
                log.info('IT Glue-document %s kwam niet in map %s (%s)', d.get('id'), folder, a.get('document-folder-id'))
                continue
            return {'id': str(d.get('id')), 'url': a.get('resource-url') or ''}
        except ApiFout as e:
            fout = e
            log.info('IT Glue-document aanmaken: %s', e)
            if e.status in (401, 403):
                break
    raise fout or ApiFout('IT Glue: document aanmaken in de map lukte niet.')


def bewaar(org_id, k: str, sleutel: str, titel: str, inhoud_html: str, sub: tuple[str, str] | None = None) -> dict:
    """Document in de vaste map (of submap) aanmaken of bijwerken. sleutel = vaste naam bij de app (bijv. 'auto:m365', 'p:123:Projectverslag').
    Gooit MapNiet als de omgeving geen mappen kent (dan schrijft de aanroeper zoals vroeger)."""
    IG = _ig()
    titel = titel.strip()[:250]
    folder = submap(org_id, k, sub[0], sub[1]) if sub else map_id(org_id, k)
    did = (_stand('itglue-docs', True).get(str(org_id)) or {}).get(sleutel)
    url = ''
    if did:
        try:
            r = IG._req('PATCH', f'/organizations/{org_id}/relationships/documents/{did}', body={'data': {'type': 'documents', 'attributes': {'name': titel}}})
            url = ((r.get('data') or {}).get('attributes') or {}).get('resource-url') or ''
        except ApiFout as e:
            if e.status == 404:
                did = None   # weggehaald in IT Glue: opnieuw aanmaken
            else:
                raise
    if not did:
        try:
            n = _nieuw_document(org_id, folder, titel)
        except ApiFout as e:
            if e.status in (401, 403) or sub:
                raise
            folder = map_id(org_id, k, vers=True)   # map in IT Glue weggehaald of hernoemd: structuur opnieuw en nog een keer
            n = _nieuw_document(org_id, folder, titel)
        did, url = n['id'], n['url']
        _stand_zet('itglue-docs', org_id, sleutel, did)
    _secties_zetten(did, inhoud_html)
    _index_verlopen()
    return {'id': did, 'url': url, 'folder': naam(k) + (f' / {sub[1]}' if sub else ''), 'kind': 'document'}


def bijlage(did: str, bestandsnaam: str, data: bytes) -> bool:
    """PDF e.d. als bijlage bij een document (fout = alleen logboek)."""
    IG = _ig()
    body = {'data': {'type': 'attachments', 'attributes': {'attachment': {'content': base64.b64encode(data).decode(), 'file_name': bestandsnaam}}}}
    for pad in (f'/documents/{did}/relationships/attachments',):
        try:
            IG._req('POST', pad, body=body)
            return True
        except ApiFout as e:
            log.info('IT Glue-bijlage bij document %s: %s', did, e)
    return False


def archiveer_asset(aid) -> None:
    """Oud flexible asset van de app (vervangen door een document in de map) archiveren: omkeerbaar, niets verdwijnt."""
    if not aid or str(aid).startswith('d'):
        return
    try:
        _ig()._req('PATCH', f'/flexible_assets/{aid}', body={'data': {'type': 'flexible-assets', 'attributes': {'archived': True}}})
        log.info('IT Glue: oud asset %s gearchiveerd (staat nu als document in de mappenstructuur)', aid)
    except ApiFout as e:
        log.info('IT Glue: oud asset %s archiveren: %s', aid, e)


def is_eigen(org_id, did: str) -> bool:
    return str(did) in {str(v) for v in (_stand('itglue-docs').get(str(org_id)) or {}).values()}


def inhoud_bijwerken(did: str, inhoud_html: str) -> None:
    _secties_zetten(str(did), inhoud_html)


def _index_verlopen() -> None:
    from . import h_docklant as DK
    from . import h_itglue as IG
    DK.vergeet()
    with IG._lock:
        if IG._INDEX['t']:
            IG._INDEX['t'] = time.time() - IG.INDEX_VERS - 1


def map_ids(org_id) -> list[str]:
    """Alle mappen die de app kent bij deze organisatie (voor de zoekindex)."""
    return [str(v) for v in (_stand('itglue-mappen', False).get(str(org_id)) or {}).values() if v]


def html_regels(paren: list[tuple[str, str]]) -> str:
    """Eenvoudig document: kopjes met tekst (regels -> <br>)."""
    return ''.join(f'<h2>{_h.escape(k)}</h2><p>{_h.escape(str(v or "")).replace(chr(10), "<br>")}</p>' for k, v in paren if str(v or '').strip())


# ---------------------------------------------------------------- API
@api('doc.structuur')
def doc_structuur(c: Ctx, b: dict) -> dict:
    """Mappenstructuur van één klant bekijken (apply=False) of toepassen."""
    from .h_docitglue import _org
    _zet_auth(c)
    o = _org(str(b.get('org') or ''))
    try:
        r = structuur(o['id'], bool(b.get('apply')))
    except MapNiet as e:
        return {'org': o['name'], 'supported': False, 'error': str(e), 'folders': [{'key': k, 'name': naam(k), 'label': l} for k, l, _ in MAPPEN]}
    if r['done']:
        c.L(f"IT Glue-mappen bij {o['name']}: {', '.join(r['done'])}.")
    from . import h_docitglue as DI
    DI._CACHE.pop(('dossier', o['id']), None)
    return {'org': o['name'], 'orgId': o['id'], 'supported': True, **r}


_JOB: dict = {'bezig': False, 'klaar': 0, 'totaal': 0, 'fouten': [], 'gedaan': 0, 'eind': ''}


@api('doc.structuur.alle')
def doc_structuur_alle(c: Ctx, b: dict) -> dict:
    """Vaste mappen bij alle klanten in IT Glue (achtergrondklus, 3 tegelijk)."""
    from . import h_itglue as IG
    _zet_auth(c)
    if _JOB['bezig']:
        return dict(_JOB)
    from .h_docitglue import actieve_orgs
    orgs = actieve_orgs() or [{'id': o['id'], 'name': (o.get('attributes') or {}).get('name') or ''} for o in IG._alle('/organizations')]
    _JOB.update(bezig=True, klaar=0, totaal=len(orgs), fouten=[], gedaan=0, eind='')

    def een(o):
        try:
            r = structuur(o['id'], True)
            if r['done']:
                _JOB['gedaan'] += 1
        except MapNiet as e:
            _JOB['fouten'].append(str(e))
            raise
        except Exception as e:  # noqa: BLE001
            _JOB['fouten'].append(f"{o['name']}: {str(e)[:120]}")
        finally:
            _JOB['klaar'] += 1

    def run():
        from .clients import Draden
        try:
            with Draden(max_workers=3) as ex:
                for f in [ex.submit(een, o) for o in orgs]:
                    try:
                        f.result()
                    except MapNiet:
                        break
        finally:
            _JOB.update(bezig=False, eind=datetime.now().strftime('%H:%M'), fouten=_JOB['fouten'][:50])
            log.info('IT Glue-mappenstructuur: %d van %d organisaties, %d bijgewerkt, %d fouten', _JOB['klaar'], len(orgs), _JOB['gedaan'], len(_JOB['fouten']))
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='itglue-mappen').start()
    c.L(f'IT Glue-mappenstructuur toepassen gestart voor {len(orgs)} klant(en).')
    return dict(_JOB)


def auto_alle(c: Ctx) -> None:
    """Eén keer per dag (gedeeld, dus voor heel Justdata) de vaste mappen bij elke klant controleren en aanvullen, zonder klikken.
    Aangeroepen bij het openen van Documentatie (doc.oporde)."""
    vandaag = datetime.now().strftime('%Y-%m-%d')
    try:
        if _JOB['bezig'] or GEDEELD.lees_raw('itglue-mappen-auto', 300) == vandaag:
            return
        # bezig-merk: een collega is er al mee begonnen. Het dagmerk komt pas als het gelukt is; na 2 uur zonder dagmerk mag het opnieuw.
        if time.time() - float(GEDEELD.lees_json('itglue-mappen-auto-bezig', 60).get('ts') or 0) < 7200:
            return
        ik = uuid.uuid4().hex
        GEDEELD.schrijf_raw('itglue-mappen-auto-bezig', {'ts': time.time(), 'wie': ik})
        if GEDEELD.lees_json('itglue-mappen-auto-bezig', 0).get('wie') != ik:   # twee tegelijk: de laatste schrijver gaat door
            return
    except Exception as e:  # noqa: BLE001
        log.info('IT Glue-mappen automatisch: %s', e)
        return
    try:
        API['doc.structuur.alle'](c, {})
    except Exception as e:  # noqa: BLE001
        log.info('IT Glue-mappen automatisch starten: %s', e)
        return

    def daarna():   # na de mappen: bij elke klant de automatische documenten uit de app (Microsoft 365, werkplekken, back-up, contacten)
        while _JOB['bezig']:
            time.sleep(5)
        try:
            from . import h_docitglue as DI
            n = API['doc.auto.alle'](c, {'alle': True}).get('totaal')
            while DI._JOB['bezig']:
                time.sleep(5)
            if _JOB['totaal'] and n:
                GEDEELD.schrijf_raw('itglue-mappen-auto', vandaag)
        except Exception as e:  # noqa: BLE001
            log.info('Automatische documenten dagelijks starten: %s', e)
    threading.Thread(target=achtergrond_fn(daarna), daemon=True, name='doc-auto-dag').start()
