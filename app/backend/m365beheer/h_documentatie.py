"""Documentatie (startscherm > Documentatie) en automatische projectdocumentatie in IT Glue (v2.43, 'doc.').

- Overzicht: de IT Glue-index (h_itglue: kennistypes, eigen types en Documents) per klant, zoeken, lezen. Alles is te bewerken
  (andere types: tekstvelden zonder afbeeldingen; Documents: titel en eenvoudige inhoud), te verwijderen en te archiveren, ook in bulk (v2.104.2).
- Projectdocumentatie: per project vier documenten in IT Glue bij de klant (eigen type 'Projectdocumentatie (Justdata beheer)'):
  Functioneel ontwerp, Technisch ontwerp, Beheerdocumentatie, Projectverslag. Bron: projectgegevens, aanlevering van sales,
  fasen, taken (omschrijving, status), notities en tijdregels per taak. De AI schrijft ze (alleen op basis van die gegevens,
  open punten als 'nog aan te vullen'); zonder AI alleen het projectverslag uit de gegevens zelf.
- Automatisch: na een afgeronde taak, een nieuwe notitie, een statuswijziging of een nieuw project wordt de documentatie van dat
  project ingepland (5 minuten na de laatste wijziging, zodat meerdere wijzigingen samen één keer gaan). Bijwerken = dezelfde
  IT Glue-items bijwerken (gedeeld 'project-docs': projectId -> {soort: assetId}). Alles gelogd.
- v2.111: NIS2- en NEN 7510-projecten (h_projectwerk) krijgen hun eigen set documenten (bijv. Gap-analyse, Auditor-map,
  Bewijsdossier) en bij elk project met verzamelde informatie of metingen ook 'Verzamelde informatie en metingen': zonder AI
  opgebouwd uit de antwoorden en metingen zelf (betrouwbare bron; de AI-documenten verwijzen ernaar). Open (verplichte) punten
  gaan mee naar de AI en komen als 'nog aan te vullen' in de documenten.
NIET getest met een echte IT Glue (aanmaken van het eigen type, PATCH/DELETE van flexible assets).
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from datetime import datetime

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
PROJECT_TYPE = 'Projectdocumentatie (Justdata beheer)'
DOC_TYPE = 'Documentatie (Justdata beheer)'
DOC_SOORTEN = ['Netwerkdocumentatie', 'Opleverdocument', 'Configuratie', 'Handleiding', 'Procedure', 'Overig']
SOORTEN = ['Functioneel ontwerp', 'Technisch ontwerp', 'Beheerdocumentatie', 'Projectverslag']
_lock = threading.Lock()
_TIMERS: dict = {}
_TYPE: dict = {}


# ---------------------------------------------------------------- IT Glue: eigen type voor projectdocumentatie
def _project_type() -> str:
    from . import h_itglue as IG
    if _TYPE.get('id'):
        return _TYPE['id']
    for t in IG._alle('/flexible_asset_types'):
        if (t.get('attributes') or {}).get('name') == PROJECT_TYPE:
            _TYPE['id'] = t['id']
            return t['id']
    velden = [('Titel', 'Text', True, True), ('Project', 'Text', True, True), ('Soort', 'Text', True, True), ('Inhoud', 'Textbox', True, False),
              ('Bijgewerkt', 'Text', False, True)]
    body = {'data': {'type': 'flexible_asset_types', 'attributes': {
        'name': PROJECT_TYPE, 'description': 'Projectdocumentatie, opgebouwd uit Autotask-projecten.',
        'icon': 'folder-open', 'show-in-menu': True, 'enabled': True},
        'relationships': {'flexible_asset_fields': {'data': [
            {'type': 'flexible_asset_fields', 'attributes': {'order': i + 1, 'name': n, 'kind': k, 'required': req, 'show-in-list': lijst, 'use-for-title': i == 0}}
            for i, (n, k, req, lijst) in enumerate(velden)]}}}}
    r = IG._req('POST', '/flexible_asset_types', body=body)
    _TYPE['id'] = (r.get('data') or {}).get('id')
    log.info('IT Glue: type %s aangemaakt', PROJECT_TYPE)
    return _TYPE['id']


def _html(tekst: str) -> str:
    """Eenvoudige opmaak (koppen met #, opsommingen met - of 1.) naar HTML voor IT Glue."""
    uit, lijst = [], None
    for regel in (tekst or '').splitlines():
        r = regel.rstrip()
        m = re.match(r'^(#{1,3})\s+(.*)', r)
        li = re.match(r'^\s*(?:[-*]|\d+[.)])\s+(.*)', r)
        if lijst and not li:
            uit.append(f'</{lijst}>')
            lijst = None
        if m:
            uit.append(f'<h{len(m.group(1)) + 1}>{html.escape(m.group(2))}</h{len(m.group(1)) + 1}>')
        elif li:
            soort = 'ol' if re.match(r'^\s*\d', r) else 'ul'
            if lijst != soort:
                if lijst:
                    uit.append(f'</{lijst}>')
                uit.append(f'<{soort}>')
                lijst = soort
            uit.append(f'<li>{html.escape(li.group(1))}</li>')
        elif r.strip():
            uit.append(f'<p>{html.escape(r)}</p>')
    if lijst:
        uit.append(f'</{lijst}>')
    return ''.join(uit)


def _docs_stand(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('project-docs', 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _docs_zet(pid: int, fn) -> None:
    """fn(oud) -> nieuw voor een project; met versiecontrole, zodat een collega of een onleesbaar moment niets van andere projecten wist."""
    from .h_afwijkingen import muteer
    muteer('project-docs', lambda d: d.update({str(pid): fn(d.get(str(pid)) or {})}))


def _asset_opslaan(org_id, titel: str, project: str, soort: str, inhoud_html: str, asset_id=None) -> dict:
    from . import h_itglue as IG
    traits = {'titel': titel[:250], 'project': project[:250], 'soort': soort, 'inhoud': inhoud_html, 'bijgewerkt': datetime.now().strftime('%d-%m-%Y %H:%M')}
    if asset_id:
        try:
            r = IG._req('PATCH', f'/flexible_assets/{asset_id}', body={'data': {'type': 'flexible-assets', 'attributes': {'traits': traits}}})
            d = r.get('data') or {}
            return {'id': d.get('id') or asset_id, 'url': (d.get('attributes') or {}).get('resource-url') or ''}
        except ApiFout as e:
            if e.status not in (404,):
                raise
    r = IG._req('POST', '/flexible_assets', body={'data': {'type': 'flexible-assets', 'attributes': {
        'organization-id': org_id, 'flexible-asset-type-id': _project_type(), 'traits': traits}}})
    d = r.get('data') or {}
    return {'id': d.get('id'), 'url': (d.get('attributes') or {}).get('resource-url') or ''}


# ---------------------------------------------------------------- projectgegevens verzamelen
def _project_gegevens(at, pid: int) -> dict:
    from .h_management import _in
    p = at.req('GET', f'Projects/{int(pid)}').get('item') or {}
    if not p:
        raise ApiFout('Project niet gevonden.')
    klant = (at.req('GET', f"Companies/{p['companyID']}").get('item') or {}).get('companyName') or '' if p.get('companyID') is not None else ''
    try:
        fasen = at.query('Phases', [{'op': 'eq', 'field': 'projectID', 'value': int(pid)}], ['id', 'title', 'description', 'startDate', 'dueDate'], 200)
    except ApiFout:
        fasen = []
    taken = at.query('Tasks', [{'op': 'eq', 'field': 'projectID', 'value': int(pid)}],
                     ['id', 'title', 'description', 'status', 'phaseID', 'assignedResourceID', 'completedDateTime', 'estimatedHours'], 1000)
    st = {str(x['value']): x['label'] for x in at.picklists('Tasks').get('status', [])}
    try:
        notities = at.query('ProjectNotes', [{'op': 'eq', 'field': 'projectID', 'value': int(pid)}], ['title', 'description', 'createDateTime'], 300)
    except ApiFout:
        notities = []
    try:
        tijd = at.query('TimeEntries', [{'op': 'in', 'field': 'taskID', 'value': [t['id'] for t in taken][:500]}], ['taskID', 'summaryNotes', 'dateWorked', 'hoursWorked'], 3000) if taken else []
    except ApiFout:
        tijd = []
    mensen = {m['id']: f"{m.get('firstName') or ''} {m.get('lastName') or ''}".strip() for m in _in(at, 'Resources', {t.get('assignedResourceID') for t in taken}, ['id', 'firstName', 'lastName'])}
    per_taak: dict = {}
    for x in tijd:
        if (x.get('summaryNotes') or '').strip():
            per_taak.setdefault(x['taskID'], []).append(f"{str(x.get('dateWorked'))[:10]}: {x['summaryNotes'].strip()[:400]}")
    fasenaam = {f['id']: f.get('title') or '' for f in fasen}
    from .h_projectwerk import markeringen
    kans = ''
    if p.get('opportunityID'):
        try:
            kans = (at.req('GET', f"Opportunities/{p['opportunityID']}").get('item') or {}).get('description') or ''
        except ApiFout:
            pass
    return {'id': p['id'], 'naam': p.get('projectName') or '', 'nummer': p.get('projectNumber') or '', 'klant': klant, 'omschrijving': p.get('description') or '',
            'sales': kans, 'start': str(p.get('startDateTime') or '')[:10], 'eind': str(p.get('endDateTime') or '')[:10],
            'fasen': [{'titel': f.get('title') or '', 'omschrijving': f.get('description') or ''} for f in fasen],
            'taken': [{'id': t['id'], 'titel': t.get('title') or '', 'omschrijving': markeringen(t.get('description') or '')[0][:1500],
                       'marks': markeringen(t.get('description') or '')[1], 'status': st.get(str(t.get('status')), ''),
                       'fase': fasenaam.get(t.get('phaseID'), ''), 'wie': mensen.get(t.get('assignedResourceID'), ''), 'gereed': str(t.get('completedDateTime') or '')[:10],
                       'werk': per_taak.get(t['id'], [])[-8:]} for t in taken],
            'notities': [f"{str(n.get('createDateTime'))[:10]} {n.get('title') or ''}: {(n.get('description') or '')[:800]}" for n in notities][-40:]}


DOC_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['functioneelOntwerp', 'technischOntwerp', 'beheerdocumentatie', 'projectverslag'],
    'properties': {
        'functioneelOntwerp': {'type': 'string', 'description': 'Doel, scope, wensen/eisen van de klant, gebruikers, afspraken en wat buiten scope valt. '
                                                                 'Koppen met #, opsommingen met -.'},
        'technischOntwerp': {'type': 'string', 'description': 'Technische inrichting: systemen, configuratie, licenties, beveiliging, migratie-aanpak, '
                                                              'keuzes en waarom. Koppen met #, opsommingen met -.'},
        'beheerdocumentatie': {'type': 'string', 'description': 'Hoe de opgeleverde omgeving beheerd wordt: wat waar staat, terugkerende taken, '
                                                                'aandachtspunten, contactpersonen (rollen, geen wachtwoorden). Koppen met #.'},
        'projectverslag': {'type': 'string', 'description': 'Verloop per fase: wat is gedaan, status, open punten, risico\'s, volgende stappen. Koppen met #.'},
    }}


def _verslag_zonder_ai(g: dict) -> str:
    regels = [f"# {g['naam']}", f"Klant: {g['klant']} · periode {g['start']} t/m {g['eind']}", '', '# Omschrijving', g['omschrijving'] or g['sales'] or '-', '']
    for f in g['fasen'] or [{'titel': 'Taken', 'omschrijving': ''}]:
        regels.append(f"# {f['titel']}")
        for t in [t for t in g['taken'] if t['fase'] == f['titel'] or not g['fasen']]:
            regels.append(f"- {t['titel']} ({t['status'] or 'open'}{', ' + t['wie'] if t['wie'] else ''})")
    if g['notities']:
        regels += ['', '# Notities'] + [f'- {n}' for n in g['notities'][-15:]]
    return '\n'.join(regels)


def _schema_voor(docset: list[tuple]) -> dict:
    return {'type': 'object', 'additionalProperties': False, 'required': [k for k, _, _ in docset],
            'properties': {k: {'type': 'string', 'description': f'{titel}: {wat} Koppen met #, opsommingen met -.'} for k, titel, wat in docset}}


def bouw(at, pid: int, door: str = 'automatisch', org_id=None) -> dict:
    """Projectdocumentatie van één project opbouwen/bijwerken in IT Glue."""
    from . import h_advies as AD
    from . import h_itglue as IG
    from .h_projectwerk import DOCSETS, voor_doc
    g = _project_gegevens(at, pid)
    org = IG.eis_organisatie(g['klant'] or '', org_id)
    try:
        werk = voor_doc(pid, g['naam'], g['klant'], g['taken'])
    except Exception as e:  # noqa: BLE001 - zonder verzamelde informatie gewoon de standaarddocumentatie
        log.info('Projectwerk %s niet gelezen: %s', pid, e)
        werk = {'kind': None, 'verzameld': {}, 'open': [], 'metingen': [], 'feiten': ''}
    for x in g['taken']:
        x.pop('marks', None)
    if werk.get('taakinfo'):   # v2.115: informatie die bij taken is vastgelegd
        g['vastgelegdBijTaken'] = werk['taakinfo']
    if werk['verzameld'] or werk['metingen']:
        g['soortProject'] = werk.get('kindName') or ''
        g['verzameldeInformatie'] = werk['verzameld']
        g['metingen'] = werk['metingen']
        g['nogAanTeVullen'] = werk['open']
    docset = DOCSETS.get(werk['kind'] or '')
    teksten = {}
    stand = _docs_stand()
    eigen = stand.get(str(pid)) or {}
    ai = AD.beschikbaar()
    if ai:
        prompt = (f"Projectgegevens uit Autotask en de app (JSON):\n{AD.schoon(json.dumps(g, ensure_ascii=False), 48000 if docset else 24000)}\n\n"
                  'Schrijf de projectdocumentatie voor IT Glue in het Nederlands, zakelijk en concreet. Gebruik ALLEEN deze gegevens; '
                  'wat ontbreekt markeer je als "nog aan te vullen" in plaats van te verzinnen. Geen wachtwoorden of persoonlijke gegevens. '
                  + ('De verzamelde informatie en de metingen zijn de belangrijkste bron; noem bij een maatregel de normverwijzing als die er is. '
                     'De punten onder "nogAanTeVullen" komen als open punt terug. Verwijs voor de letterlijke antwoorden en meetresultaten naar het document '
                     '"Verzamelde informatie en metingen".' if docset else ''))
        try:
            if docset:
                a = AD._vraag(prompt, _schema_voor(docset), 'medium', 32000)
                teksten = {titel: a[k] for k, titel, _ in docset}
            else:
                a = AD._vraag(prompt, DOC_SCHEMA, 'medium', 16000)
                teksten = {'Functioneel ontwerp': a['functioneelOntwerp'], 'Technisch ontwerp': a['technischOntwerp'],
                           'Beheerdocumentatie': a['beheerdocumentatie'], 'Projectverslag': a['projectverslag']}
        except ApiFout as e:
            if any(not k.startswith('_') for k in eigen):   # er staan al goede documenten: niet overschrijven met een kort verslag
                raise
            log.info('Projectdocumentatie %s zonder AI: %s', pid, str(e)[:160])
            ai = False
    if not ai:
        teksten = {'Projectverslag': _verslag_zonder_ai(g)}
    if werk.get('feiten'):   # altijd, ook met AI: de letterlijke antwoorden en metingen (betrouwbare bron voor de auditor)
        teksten['Verzamelde informatie en metingen'] = werk['feiten']
    uit = []
    from . import h_itgluemap as MAP
    projmap = (f'p:{pid}', f"{g['nummer']} {g['naam']}".strip()[:200])
    for soort, tekst in teksten.items():
        titel = f"{g['naam']} - {soort}"
        r = None
        try:   # v2.116: als document in 8. Projectdocumentatie / <project>
            r = MAP.bewaar(org['id'], 'project', f'p:{pid}:{soort}', titel, _html(tekst), sub=projmap)
            MAP.archiveer_asset(eigen.get(soort))
            r = {**r, 'id': f"d{r['id']}"}
        except MAP.MapNiet:
            oud = eigen.get(soort)
            r = _asset_opslaan(org['id'], titel, f"{g['nummer']} {g['naam']}".strip(), soort, _html(tekst), None if str(oud or '').startswith('d') else oud)
        eigen[soort] = r['id']
        uit.append({'soort': soort, 'url': r['url'], 'folder': r.get('folder', '')})
    eigen.pop('_fout', None)   # gelukt: een eerdere fout geldt niet meer
    _docs_zet(pid, lambda _oud: {**eigen, '_at': datetime.now().isoformat(timespec='minutes'), '_door': door, '_naam': g['naam'], '_klant': g['klant']})
    with IG._lock:
        if IG._INDEX['t']:
            IG._INDEX['t'] = time.time() - IG.INDEX_VERS - 1   # index op de achtergrond verversen
    log.info('Projectdocumentatie %s (%s): %s bijgewerkt in IT Glue (%s)', g['naam'], g['klant'], ', '.join(teksten), door)
    return {'project': g['naam'], 'company': g['klant'], 'docs': uit, 'ai': ai}


GEPLAND = 'project-docs-gepland'   # gedeeld {projectId: {due, reason}}: geplande bijwerkingen, ook na een herstart (audit B11)


def _gepland(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(GEPLAND, 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _gepland_zet(pid: int, due: float | None = None, reden: str = '') -> None:
    """Geplande bijwerking vastleggen (due) of weghalen (None), zodat hij na een herstart van de app alsnog loopt."""
    try:
        if due is None and str(pid) not in _gepland(True):
            return
        from .h_afwijkingen import muteer
        muteer(GEPLAND, lambda g: g.pop(str(pid), None) if due is None else g.update({str(pid): {'due': int(due), 'reason': str(reden)[:80]}}))
    except Exception as e:  # noqa: BLE001
        log.info('Projectdocumentatie %s: planning vastleggen niet gelukt: %s', pid, e)


def _fout_vastleggen(pid: int, tekst: str) -> None:
    """Laatste fout van het automatisch bijwerken bewaren: de projectbalk toont hem (audit B11)."""
    try:
        _docs_zet(pid, lambda e: {**e, '_fout': {'at': datetime.now().isoformat(timespec='minutes'), 'text': str(tekst)[:300]}})
    except Exception as x:  # noqa: BLE001
        log.info('Projectdocumentatie %s: fout vastleggen niet gelukt: %s', pid, x)


def plan(pid: int, reden: str, wacht: int = 300) -> None:
    """Na een wijziging aan een project: over 5 minuten de documentatie bijwerken (wijzigingen samen één keer).
    De planning staat ook gedeeld vast, zodat hij na een herstart alsnog loopt (inhalen); een fout blijft zichtbaar in de balk."""
    from . import h_autotask as A
    from . import h_itglue as IG
    if IG._sleutel() is None:
        return
    with _lock:
        oud = _TIMERS.pop(int(pid), None)
        if oud:
            oud.cancel()

        def werk():
            _TIMERS.pop(int(pid), None)
            try:
                bouw(A._at(), int(pid), f'automatisch ({reden})')
            except Exception as e:  # noqa: BLE001
                log.info('Projectdocumentatie %s automatisch: %s', pid, e)
                _fout_vastleggen(int(pid), str(e))
            finally:
                _gepland_zet(int(pid))   # gelopen (gelukt of niet): niet nog eens na een herstart
        t = threading.Timer(wacht, achtergrond_fn(werk))
        t.daemon = True
        _TIMERS[int(pid)] = t
        t.start()
    if not oud:   # eerste wijziging in deze ronde: vastleggen (op de achtergrond; de actie zelf wacht er niet op)
        from .clients import ACHTER_POOL
        ACHTER_POOL.submit(_gepland_zet, int(pid), time.time() + wacht, reden)
    log.info('Projectdocumentatie %s ingepland (%s)', pid, reden)


def inhalen() -> None:
    """Na het inloggen: bijwerkingen die gepland stonden maar niet meer zijn gelopen (app binnen 5 minuten gesloten) alsnog doen.
    Alleen wat al ruim over tijd is: een app die nog open staat, doet zijn eigen planning."""
    from . import h_itglue as IG
    if IG._sleutel() is None:
        return
    nu = time.time()
    for k, v in _gepland(True).items():
        if str(k).isdigit() and int((v or {}).get('due') or 0) < nu - 120 and int(k) not in _TIMERS:
            plan(int(k), f"{(v or {}).get('reason') or 'gepland'}, ingehaald na herstart", 30)


@api('doc.project')
def doc_project(c: Ctx, b: dict) -> dict:
    """{projectId, orgId?, kiezen?}: kiezen = geef bij geen of meer organisaties {chooseOrg, orgs} terug."""
    from . import h_autotask as A
    from . import h_itglue as IG
    _zet_auth(c)
    try:
        r = bouw(A._at(), int(b['projectId']), 'handmatig', b.get('orgId'))
    except IG.GeenOrg as e:
        if b.get('kiezen'):
            return IG.org_keuze(e)
        raise
    c.L(f"Projectdocumentatie {r['project']} bijgewerkt in IT Glue ({', '.join(d['soort'] for d in r['docs'])}).")
    return r


@api('doc.project.stand')
def doc_project_stand(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    pid = int(b['projectId'])
    e = _docs_stand().get(str(pid)) or {}
    f = e.get('_fout') or {}
    return {'at': e.get('_at', ''), 'by': e.get('_door', ''), 'docs': [k for k in e if not k.startswith('_')],
            'planned': pid in _TIMERS or str(pid) in _gepland(), 'error': f.get('text', ''), 'errorAt': f.get('at', '')}


# ---------------------------------------------------------------- documentatie-overzicht en beheer
EIGEN = {'werkinstructie': 'Werkinstructie (M365 beheer)', 'project': PROJECT_TYPE, 'document': DOC_TYPE}
AFVINK = 'Afvinklijst medewerker (Justdata beheer)'


@api('doc.overzicht')
def doc_overzicht(c: Ctx, b: dict) -> dict:
    """Klanten met aantallen, en de documenten van één klant (of zoekresultaten over alles)."""
    from . import h_itglue as IG
    _zet_auth(c)
    if IG._sleutel() is None:
        return {'configured': False}
    klaar = IG.index_achtergrond()
    try:
        alle_orgs = IG.orgs_snel()   # v2.116.4: klantenlijst direct, ook als de index nog wordt opgebouwd
    except ApiFout as e:
        log.info('IT Glue-organisaties: %s', e)
        alle_orgs = []
    idnaam = {str(o['id']): o['name'] for o in alle_orgs if o.get('name')}
    docs = [{**d, 'org': idnaam.get(str(d.get('orgId'))) or d['org']} for d in IG._INDEX.get('docs') or []]   # één naam per organisatie (op id)
    per_org: dict = {}
    for d in docs:
        per_org[d['org'] or 'Algemeen'] = per_org.get(d['org'] or 'Algemeen', 0) + 1
    for o in alle_orgs:   # v2.116.3: alle klanten uit IT Glue (via Autotask gesynchroniseerd), ook zonder documenten
        if o.get('name') and not re.search(r'inactie?f|inactive', str(o.get('status') or ''), re.I):
            per_org.setdefault(o['name'], 0)
    q = str(b.get('q') or '').strip().lower()
    org = str(b.get('org') or '')
    soorten: dict = {}
    for d in docs:
        soorten[d['type']] = soorten.get(d['type'], 0) + 1
    recent = not (org or q)
    lijst = ([d for d in docs if (not org or (d['org'] or 'Algemeen') == org) and (not q or q in f"{d['title']} {d['text']}".lower())] if not recent
             else sorted(docs, key=lambda d: d.get('updated') or '', reverse=True)[:40])
    vorm = lambda d: {'id': d['id'], 'title': d['title'], 'org': d['org'] or 'Algemeen', 'type': d['type'], 'updated': d['updated'], 'url': d['url'],  # noqa: E731
                      'own': d['type'] in EIGEN.values(), 'isDoc': str(d['id']).startswith('d'), 'snippet': re.sub(r'\s+', ' ', d['text'])[:180]}
    volgorde = (lambda d: d.get('updated') or '') if recent else (lambda d: (d['type'], d['title'].lower()))
    # v2.126.13: dezelfde klant twee keer in IT Glue (bijv. 'A.P.K. de Polder' en 'APK de Polder'): bij elkaar melden
    sleutel = lambda n: re.sub(r'[^a-z0-9]', '', n.lower())  # noqa: E731
    per_sleutel: dict = {}
    for k in per_org:
        per_sleutel.setdefault(sleutel(k), []).append(k)
    tweeling = lambda k: [{'name': n, 'count': per_org[n]} for n in per_sleutel.get(sleutel(k), []) if n != k]  # noqa: E731
    return {'configured': True, 'loading': not klaar,
            'orgs': sorted(({'name': k, 'count': v, 'twins': tweeling(k)} for k, v in per_org.items()), key=lambda x: x['name'].lower()),
            'docs': [vorm(d) for d in sorted(lijst, key=volgorde, reverse=recent)[:500]], 'total': len(docs), 'recent': recent,
            'types': sorted(({'name': k, 'count': v} for k, v in soorten.items()), key=lambda x: -x['count'])}


LABELS = {'titel': 'Titel', 'vraag-of-probleem': 'Vraag of probleem', 'oplossing': 'Oplossing', 'ticket': 'Ticket', 'trefwoorden': 'Trefwoorden',
          'project': 'Project', 'soort': 'Soort', 'inhoud': 'Inhoud', 'bijgewerkt': 'Bijgewerkt', 'medewerker': 'Medewerker', 'status': 'Status',
          'afvinklijst': 'Afvinklijst', 'koppeling': 'Gekoppeld aan'}


def _label(k: str) -> str:
    return LABELS.get(k) or str(k).replace('-', ' ').replace('_', ' ').strip().capitalize()


def _waarde(v):
    """Trait-waarde: tekst/HTML, een lijst gekoppelde items ({values: [{name}]}) of iets anders."""
    if isinstance(v, dict) and isinstance(v.get('values'), list):
        return ', '.join(str(x.get('name') or '') for x in v['values'] if isinstance(x, dict))
    if isinstance(v, bool):
        return 'ja' if v else 'nee'
    if isinstance(v, (list, dict)):
        return ''
    return str(v if v is not None else '')


def _document_inhoud(d: dict) -> str:
    """Inhoud van een IT Glue Document live ophalen (secties of HTML)."""
    from . import h_docweergave as DW
    from . import h_itglue as IG
    did = str(d['id'])[1:]
    for pad in (f"/organizations/{d.get('orgId')}/relationships/documents/{did}", f'/documents/{did}'):
        try:
            a = (IG._req('GET', pad).get('data') or {}).get('attributes') or {}
        except ApiFout:
            continue
        h = DW.document_html(a.get('content'))
        if DW.tekst(h):
            return h
    try:   # nieuwere documenten: losse secties
        secties = IG._alle(f'/documents/{did}/relationships/sections', None, 500)
        h = DW.document_html(secties)
        if DW.tekst(h):
            return h
    except ApiFout:
        pass
    return DW.veilig(d.get('text') or '')


def _een_tekstsectie(did: str) -> bool:
    """Bestaat het document uit precies een tekstblok? Alleen dan kan de app de inhoud wijzigen zonder iets kwijt te raken."""
    from . import h_itglue as IG
    try:
        s = IG._alle(f'/documents/{did}/relationships/sections', None, 500)
    except ApiFout:
        return False
    return len(s) == 1 and str((s[0].get('attributes') or {}).get('resource-type') or '').endswith('Text')


@api('doc.lees')
def doc_lees(c: Ctx, b: dict) -> dict:
    """Document netjes leesbaar: korte velden als gegevens bovenaan, tekstvelden (HTML) als opgemaakte secties."""
    from . import h_docweergave as DW
    from . import h_itglue as IG
    _zet_auth(c)
    d = _vind(b.get('id'))
    if not d:
        raise ApiFout('Document niet gevonden (vernieuw de lijst).')
    uit = {'id': d['id'], 'title': d['title'], 'org': d['org'], 'type': d['type'], 'url': d['url'], 'updated': d['updated'], 'own': d['type'] in EIGEN.values(),
           'text': d['text'], 'fields': None, 'meta': [], 'sections': []}
    if str(d['id']).startswith('d'):
        h = _document_inhoud(d)
        uit['sections'] = [{'label': '', 'html': h}]
        # IT Glue Document: titel altijd te wijzigen; de inhoud alleen als die geen afbeeldingen of bijlagen bevat (anders gaat er iets
        # verloren) en uit een tekstblok bestaat (IT Glue laat de inhoud zelf niet wijzigen, alleen de blokken)
        from . import h_itgluemap as MAP
        did = str(d['id'])[1:]
        rijk = bool(re.search(r'<(img|table|iframe)\b|\[afbeelding', h, re.I)) or not (MAP.is_eigen(d.get('orgId'), did) or _een_tekstsectie(did))
        uit['docEdit'] = {'title': True, 'content': not rijk}
        uit['fields'] = {'titel': d['title'], **({} if rijk else {'inhoud': DW.naar_opmaak(h)})}
        uit['long'] = ['inhoud']
        uit['editable'] = True
        return uit
    try:
        a = (IG._req('GET', f"/flexible_assets/{d['id']}").get('data') or {}).get('attributes') or {}
    except ApiFout as e:
        log.info('Document %s lezen: %s', d['id'], e)
        uit['sections'] = [{'label': '', 'html': DW.veilig(d['text'])}]
        return uit
    tr = a.get('traits') or {}
    for k, v in tr.items():
        w = _waarde(v)
        if not w.strip() or k in ('titel', 'name'):
            continue
        lang = len(w) > 140 or bool(re.search(r'<(p|ul|ol|li|br|h\d|table|div)\b', w, re.I)) or k in ('afvinklijst', 'inhoud', 'oplossing', 'vraag-of-probleem')
        if lang:
            uit['sections'].append({'label': _label(k), 'html': DW.veilig(w)})
        else:
            uit['meta'].append({'label': _label(k), 'value': DW.tekst(w)})
    if uit['own']:   # eigen type: alle velden (volledig) als eenvoudige opmaak om te bewerken
        uit['fields'] = {k: DW.naar_opmaak(_waarde(v)) for k, v in tr.items() if not isinstance(v, (list, dict)) or isinstance(v, dict) and 'values' in v}
    else:   # ander type: tekstvelden zonder afbeeldingen zijn te bewerken; gekoppelde items en velden met afbeeldingen blijven zoals ze zijn
        uit['fields'] = {k: DW.naar_opmaak(v) for k, v in tr.items() if isinstance(v, str) and not re.search(r'<(img|table|iframe)\b', v, re.I)}
        uit['locked'] = [_label(k) for k, v in tr.items() if k not in uit['fields'] and _waarde(v).strip()]
    uit['long'] = sorted(k for k, v in tr.items() if isinstance(v, str) and (len(v) > 140 or re.search(r'<(p|ul|ol|li|br|h\d|div)\b', v, re.I))
                         or k in ('afvinklijst', 'inhoud', 'oplossing', 'vraag-of-probleem'))
    uit['labels'] = {k: _label(k) for k in tr}
    uit['editable'] = True
    return uit


def _doc_type() -> str:
    from . import h_itglue as IG
    if _TYPE.get('doc'):
        return _TYPE['doc']
    for t in IG._alle('/flexible_asset_types'):
        if (t.get('attributes') or {}).get('name') == DOC_TYPE:
            _TYPE['doc'] = t['id']
            return t['id']
    velden = [('Titel', 'Text', True, True), ('Soort', 'Text', True, True), ('Inhoud', 'Textbox', True, False), ('Gekoppeld aan', 'Text', False, True),
              ('Bijgewerkt', 'Text', False, True)]
    body = {'data': {'type': 'flexible_asset_types', 'attributes': {
        'name': DOC_TYPE, 'description': 'Documentatie bij een klant (netwerk, oplevering, configuratie).',
        'icon': 'file-text', 'show-in-menu': True, 'enabled': True},
        'relationships': {'flexible_asset_fields': {'data': [
            {'type': 'flexible_asset_fields', 'attributes': {'order': i + 1, 'name': n, 'kind': k, 'required': req, 'show-in-list': lijst, 'use-for-title': i == 0}}
            for i, (n, k, req, lijst) in enumerate(velden)]}}}}
    r = IG._req('POST', '/flexible_asset_types', body=body)
    _TYPE['doc'] = (r.get('data') or {}).get('id')
    log.info('IT Glue: type %s aangemaakt', DOC_TYPE)
    return _TYPE['doc']


def _veilig_html(h: str) -> str:
    """HTML uit het eigen invulformulier: alleen opmaak, nooit scripts, event-handlers of javascript:-links."""
    h = re.sub(r'(?is)<(script|style|iframe|object|embed)[^>]*>.*?</\1>', '', h)
    h = re.sub(r'(?is)<(script|iframe|object|embed)[^>]*/?>', '', h)
    h = re.sub(r'''(?i)\son\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)''', '', h)
    return re.sub(r'(?i)javascript:', '', h).strip()[:200000]


def _doc_kop(soort: str, klant: str, koppeling: str, c: Ctx) -> str:
    """Kopblok bovenaan elk document: soort, klant, wie en wanneer (en de koppeling met een ticket of taak)."""
    wie = ''
    try:
        from .h_projectklant import _ik
        wie = (_ik(c) or {}).get('name') or ''
    except Exception:  # noqa: BLE001
        pass
    rijen = [('Soort', soort), ('Klant', klant), ('Vastgelegd', f"{datetime.now():%d-%m-%Y %H:%M}" + (f' door {wie}' if wie else '')),
             ('Gekoppeld aan', koppeling)]
    cel = 'style="padding:4px 10px;border:1px solid #d7e3ec"'
    return ('<table style="border-collapse:collapse;margin-bottom:12px;font-size:12px" border="1" cellpadding="4"><tbody>'
            + ''.join(f'<tr><th {cel} align="left">{html.escape(k)}</th><td {cel}>{html.escape(v)}</td></tr>' for k, v in rijen if v)
            + '</tbody></table>')


def _zonder_lege_punten(t: str) -> str:
    """Niet ingevulde sjabloonregels ('- Vast IP-adres:', '- ', '1. ') en koppen zonder inhoud weghalen."""
    regels = [r for r in t.splitlines() if not re.match(r'^\s*(?:[-*]|\d+[.)])\s*(?:[^:]{0,60}:)?\s*$', r)]
    uit = []
    for i, r in enumerate(regels):
        if re.match(r'^#{1,3}\s', r):
            volgende = next((x for x in regels[i + 1:] if x.strip()), '')
            if not volgende or re.match(r'^#{1,3}\s', volgende) and len(re.match(r'^(#+)', volgende).group(1)) <= len(re.match(r'^(#+)', r).group(1)):
                continue
        uit.append(r)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(uit)).strip()


@api('doc.nieuw')
def doc_nieuw(c: Ctx, b: dict) -> dict:
    """Los document (netwerkdocumentatie, opleverdocument, ...) bij een klant in IT Glue, optioneel gekoppeld aan een ticket of
    projecttaak (dan komt er een notitie met de link op dat ticket/die taak)."""
    from . import h_itglue as IG
    _zet_auth(c)
    titel, inhoud = str(b.get('title') or '').strip(), str(b.get('content') or '').strip()
    soort = str(b.get('kind') or 'Overig')[:100]
    if not titel or not inhoud:
        raise ApiFout('Vul een titel en de inhoud in.')
    inhoud = _zonder_lege_punten(inhoud)
    try:
        org = IG.eis_organisatie(str(b.get('org') or ''), b.get('orgId'))
    except IG.GeenOrg as e:
        if b.get('kiezen'):
            return IG.org_keuze(e)
        raise
    k = b.get('link') or None
    koppeling = ''
    if k:
        koppeling = (f"Ticket {k.get('number') or k.get('id')}" if k.get('soort') != 'taak' else f"Projecttaak {k.get('title') or k.get('id')}"
                     + (f" ({k['project']})" if k.get('project') else ''))
    from . import h_itgluemap as MAP
    mapk = str(b.get('folder') or '') if str(b.get('folder') or '') in MAP.LABEL else MAP.SOORT_MAP.get(soort, 'procedures')
    map_naam = ''
    body_html = _veilig_html(str(b.get('html') or '')) or _html(inhoud)   # v2.116.2: gestructureerd formulier (tabellen per onderdeel)
    try:   # v2.116: als document in de gekozen vaste map van de klant
        if b.get('folderId'):   # v2.116.4: elke bestaande map uit het klantdossier (ook submappen en eigen mappen van de klant)
            n = MAP._nieuw_document(org['id'], str(b['folderId']), titel)
            MAP._secties_zetten(n['id'], _doc_kop(soort, org['name'], koppeling, c) + body_html)
            MAP._stand_zet('itglue-docs', org['id'], f'doc:{int(time.time() * 1000)}', n['id'])   # telt als document van de app (te bewerken)
            d, url, map_naam = {'id': f"d{n['id']}"}, n['url'], str(b.get('folderName') or '')
        else:
            x = MAP.bewaar(org['id'], mapk, f'doc:{int(time.time() * 1000)}', titel, _doc_kop(soort, org['name'], koppeling, c) + body_html)
            d, url, map_naam = {'id': f"d{x['id']}"}, x['url'], x['folder']
    except MAP.MapNiet:
        traits = {'titel': titel[:250], 'soort': soort, 'inhoud': body_html, 'gekoppeld-aan': koppeling[:250],
                  'bijgewerkt': f"{datetime.now():%d-%m-%Y %H:%M}"}
        r = IG._req('POST', '/flexible_assets', body={'data': {'type': 'flexible-assets', 'attributes': {
            'organization-id': org['id'], 'flexible-asset-type-id': _doc_type(), 'traits': traits}}})
        d = r.get('data') or {}
        url = (d.get('attributes') or {}).get('resource-url') or ''
    c.L(f"{soort} '{titel}' vastgelegd in IT Glue bij {org['name']}" + (f" (map {map_naam})." if map_naam else '.'))
    notitie = ''
    if k and k.get('id'):
        try:
            from . import h_autotask as A
            A._notitie(A._at(), int(k['id']), f'Documentatie vastgelegd: {titel}'[:250],
                       f"{soort} '{titel}' is vastgelegd in IT Glue bij {org['name']}." + (f'\n{url}' if url else ''), A._instellingen(),
                       soort='taak' if k.get('soort') == 'taak' else 'ticket')
            notitie = koppeling
        except Exception as e:  # noqa: BLE001
            log.info('Notitie bij documentatie niet gelukt: %s', e)
            notitie = f'niet gelukt: {str(e)[:120]}'
    with IG._lock:
        IG._INDEX['t'] = time.time() - IG.INDEX_VERS - 1 if IG._INDEX['t'] else 0
    from . import h_docklant as DK
    DK.vergeet()
    IG.index_achtergrond()
    return {'id': d.get('id'), 'url': url, 'org': org['name'], 'note': notitie, 'folder': map_naam}


@api('doc.opslaan')
def doc_opslaan(c: Ctx, b: dict) -> dict:
    """Eigen documenten: nieuw (werkinstructie bij een klant) of bijwerken (werkinstructie of projectdocument)."""
    from . import h_itglue as IG
    _zet_auth(c)
    v = dict(b.get('fields') or {})
    oud0 = _vind(b.get('id')) if b.get('id') else None
    if not b.get('id') or (oud0 and oud0['type'] == EIGEN['werkinstructie']):   # werkinstructies (kennis) altijd eerst nalezen
        from . import h_advies as AD
        from .h_kennis import nalezen
        if not AD.beschikbaar():
            raise ApiFout('Opslaan kan nu niet: werkinstructies worden eerst nagelezen (inhoud, duidelijkheid, spelling) en de AI is niet beschikbaar.')
        n = nalezen(str(v.get('titel') or ''), str(v.get('vraag-of-probleem') or ''), str(v.get('oplossing') or ''), str(v.get('trefwoorden') or ''))
        if not n.get('goedgekeurd'):
            raise ApiFout(f"Niet opgeslagen: bij het nalezen afgekeurd. {n.get('opmerkingen') or ''}")
        v.update({'titel': n['titel'] or v.get('titel'), 'vraag-of-probleem': n['probleem'] or v.get('vraag-of-probleem'),
                  'oplossing': n['oplossing'] or v.get('oplossing'), 'trefwoorden': n['trefwoorden'] or v.get('trefwoorden')})
    if b.get('id'):
        oud = _vind(b['id'])
        if not oud:
            raise ApiFout('Document niet gevonden (vernieuw de lijst).')
        if str(oud['id']).startswith('d'):
            return _document_opslaan(c, oud, v)
        if oud['type'] not in EIGEN.values():
            return _ander_opslaan(c, oud, v)
        tekstvelden = {'oplossing', 'vraag-of-probleem', 'inhoud', 'afvinklijst'}
        traits = {k: (_html(val) if k in tekstvelden else str(val)[:250]) for k, val in v.items() if val is not None}
        if oud['type'] in (PROJECT_TYPE, DOC_TYPE):
            traits['bijgewerkt'] = datetime.now().strftime('%d-%m-%Y %H:%M') + ' (handmatig)'
        IG._req('PATCH', f"/flexible_assets/{b['id']}", body={'data': {'type': 'flexible-assets', 'attributes': {'traits': traits}}})
        c.L(f"Documentatie bijgewerkt in IT Glue: {v.get('titel') or oud['title']}.")
        r = {'id': b['id']}
    else:
        if not str(v.get('titel') or '').strip() or not str(v.get('oplossing') or '').strip():
            raise ApiFout('Vul titel en oplossing/inhoud in.')
        r = IG.vastleggen(str(b.get('org') or ''), str(v['titel']), str(v.get('vraag-of-probleem') or ''), str(v['oplossing']), str(v.get('ticket') or ''), str(v.get('trefwoorden') or ''))
        c.L(f"Werkinstructie '{v['titel']}' gemaakt in IT Glue bij {r['org']}.")
    with IG._lock:
        IG._INDEX['t'] = time.time() - IG.INDEX_VERS - 1 if IG._INDEX['t'] else 0
    from . import h_docklant as DK
    DK.vergeet()
    IG.index_achtergrond()
    return r


def _vind(doc_id) -> dict | None:
    """Document uit de kennisindex, anders uit het laatst geopende klantdossier (v2.116.4: dat hangt niet van de index af)."""
    from . import h_docklant as DK
    from . import h_itglue as IG
    return next((x for x in IG._INDEX.get('docs') or [] if str(x['id']) == str(doc_id)), None) or DK.vind(doc_id)


def _index_ververs(weg: set | None = None, titels: dict | None = None) -> None:
    from . import h_docklant as DK
    from . import h_itglue as IG
    DK.vergeet()
    with IG._lock:
        if weg:
            IG._INDEX['docs'] = [x for x in IG._INDEX['docs'] if str(x['id']) not in weg]
        for x in IG._INDEX.get('docs') or []:
            if titels and str(x['id']) in titels:
                x['title'] = titels[str(x['id'])]


def _probeer(pogingen: list, wat: str) -> None:
    """IT Glue kent per soort document andere adressen (en niet alles is gedocumenteerd): de varianten na elkaar, de werkende komt in het logboek."""
    from . import h_itglue as IG
    laatste = None
    for m, pad, body in pogingen:
        try:
            IG._req(m, pad, body=body)
            log.info('IT Glue %s gelukt via %s %s', wat, m, pad)
            return
        except ApiFout as e:
            laatste = e
            log.info('IT Glue %s via %s %s: %s', wat, m, pad, e)
            if e.status in (401, 403):
                break
    raise laatste or ApiFout(f'IT Glue: {wat} niet gelukt.')


def _document_opslaan(c: Ctx, d: dict, v: dict) -> dict:
    """IT Glue Document: titel en (eenvoudige) inhoud bijwerken."""
    titel = str(v.get('titel') or '').strip()
    if not titel:
        raise ApiFout('Vul een titel in.')
    did, org = str(d['id'])[1:], d.get('orgId')
    from . import h_itgluemap as MAP
    if v.get('inhoud') is not None and not MAP.is_eigen(org, did) and not _een_tekstsectie(did):
        raise ApiFout('De inhoud van dit document is alleen in IT Glue zelf te wijzigen (het bestaat uit meer blokken). Er is niets opgeslagen.')
    if v.get('inhoud') is not None:   # document van de app, of een document met precies een tekstblok
        from . import h_itglue as IG
        IG._req('PATCH', f'/organizations/{org}/relationships/documents/{did}', body={'data': {'type': 'documents', 'attributes': {'name': titel[:250]}}})
        MAP.inhoud_bijwerken(did, _html(str(v['inhoud'])))
        _index_ververs(titels={str(d['id']): titel[:200]})
        c.L(f"Document '{titel}' bijgewerkt in IT Glue ({d['org']}).")
        return {'id': d['id']}
    body = {'data': {'type': 'documents', 'attributes': {'name': titel[:250]}}}
    _probeer([('PATCH', f'/organizations/{org}/relationships/documents/{did}', body), ('PATCH', f'/documents/{did}', body)], 'document bijwerken')
    _index_ververs(titels={str(d['id']): titel[:200]})
    c.L(f"Document '{titel}' bijgewerkt in IT Glue ({d['org']}).")
    return {'id': d['id']}


def _ander_opslaan(c: Ctx, d: dict, v: dict) -> dict:
    """Flexible asset van een ander type: IT Glue wist velden die niet meegaan, dus alle huidige velden mee (gekoppelde items als id's)."""
    from . import h_itglue as IG
    a = (IG._req('GET', f"/flexible_assets/{d['id']}").get('data') or {}).get('attributes') or {}
    traits = {}
    for k, w in (a.get('traits') or {}).items():
        if k in v and isinstance(w, str):
            nieuw_ = str(v[k] if v[k] is not None else '')
            traits[k] = _html(nieuw_) if re.search(r'<(p|ul|ol|li|br|h\d|div)\b', w, re.I) or len(nieuw_) > 250 or '\n' in nieuw_ else nieuw_
        elif isinstance(w, dict) and isinstance(w.get('values'), list):
            traits[k] = [x.get('id') for x in w['values'] if isinstance(x, dict) and x.get('id') is not None]
        elif w is not None:
            traits[k] = w
    IG._req('PATCH', f"/flexible_assets/{d['id']}", body={'data': {'type': 'flexible-assets', 'attributes': {'traits': traits}}})
    titel = str(v.get('titel') or v.get('name') or v.get('title') or d['title'])
    _index_ververs(titels={str(d['id']): titel[:200]})
    c.L(f"Document '{titel}' bijgewerkt in IT Glue ({d['org']}).")
    return {'id': d['id']}


def _verwijder_een(d: dict) -> None:
    if str(d['id']).startswith('d'):
        did = str(d['id'])[1:]
        _probeer([('DELETE', f"/organizations/{d.get('orgId')}/relationships/documents/{did}", None), ('DELETE', f'/documents/{did}', None),
                  ('DELETE', '/documents', {'data': [{'type': 'documents', 'attributes': {'id': int(did)}}]})], 'document verwijderen')
    else:
        _probeer([('DELETE', f"/flexible_assets/{d['id']}", None),
                  ('DELETE', '/flexible_assets', {'data': [{'type': 'flexible_assets', 'attributes': {'id': int(d['id'])}}]})], 'asset verwijderen')


def _archiveer_een(d: dict) -> None:
    if str(d['id']).startswith('d'):
        did = str(d['id'])[1:]
        body = {'data': {'type': 'documents', 'attributes': {'archived': True}}}
        _probeer([('PATCH', f"/organizations/{d.get('orgId')}/relationships/documents/{did}", body), ('PATCH', f'/documents/{did}', body)], 'document archiveren')
    else:
        body = {'data': {'type': 'flexible-assets', 'attributes': {'archived': True}}}
        _probeer([('PATCH', f"/flexible_assets/{d['id']}", body), ('PATCH', f"/flexible_assets/{d['id']}/archive", None)], 'asset archiveren')


@api('doc.bulk')
def doc_bulk(c: Ctx, b: dict) -> dict:
    """{ids, actie: 'verwijder' | 'archiveer'}: meerdere documenten tegelijk. Archiveren haalt ze uit de lijsten maar bewaart ze in IT Glue."""
    _zet_auth(c)
    actie = b.get('actie')
    if actie not in ('verwijder', 'archiveer'):
        raise ApiFout('Onbekende actie.')
    ids = [str(x) for x in (b.get('ids') or [])][:300]
    uit, weg = [], set()
    for i in ids:
        d = _vind(i)
        if not d:
            uit.append({'id': i, 'title': i, 'ok': False, 'error': 'niet gevonden (vernieuw de lijst)'})
            continue
        try:
            (_verwijder_een if actie == 'verwijder' else _archiveer_een)(d)
            weg.add(i)
            uit.append({'id': i, 'title': d['title'], 'ok': True})
        except ApiFout as e:
            uit.append({'id': i, 'title': d['title'], 'ok': False, 'error': str(e)[:200]})
    _index_ververs(weg=weg)
    if weg:
        c.L(f"{len(weg)} document(en) {'verwijderd' if actie == 'verwijder' else 'gearchiveerd'} in IT Glue: "
            + ', '.join(x['title'] for x in uit if x['ok'])[:400] + '.')
    return {'results': uit, 'ok': len(weg)}
