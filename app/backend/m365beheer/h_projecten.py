"""Projecten (startscherm > Projecten): actieve klantprojecten met fasen en taken bijhouden, taken oppakken/toewijzen/afronden,
tijd boeken (via ts.nieuw), notities, projectstatus. En van een definitieve saleskans een klantproject maken.

Project from template: de Autotask-API kent geen 'maak vanuit template'. De app maakt het klantproject (projectType Client,
opportunityID = de kans) en kopieert de fasen en taken van een templateproject (projectType Template): titel, omschrijving,
geschatte uren, afdeling/werksoort en de datums verschoven naar de nieuwe startdatum. Zonder template: een leeg project.
Taakstatus 5 = Complete (Autotask). NIET getest met een echte Autotask (vooral child-URL's van Tasks/Phases en verplichte velden).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_sales

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
KLAAR = 5   # Tasks.status Complete
WEG = '(verwijderd) '   # titel-voorvoegsel voor wat Autotask niet laat verwijderen; de app verbergt het


def _tijd(s):
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _lab(at, ent: str, veld: str) -> dict:
    return {str(p['value']): p['label'] for p in at.picklists(ent).get(veld, [])}


def _projecttype(at, patroon: str):
    return next((p['value'] for p in at.picklists('Projects').get('projectType', []) if re.search(patroon, str(p.get('label') or ''), re.I)), None)


def _klaar_projecten(at) -> set:
    from . import h_autotask as A
    return A._klaar(at, 'Projects') | {p['value'] for p in at.picklists('Projects').get('status', []) if re.search(r'inactive|inactief|cancel|geannuleerd', str(p.get('label') or ''), re.I)}


def _mensen(at) -> list[dict]:
    item = _CACHE.get('mensen')
    if item and time.time() - item[0] < 900:
        return item[1]
    from .h_autotask import echte_resources
    uit = [{'id': x['id'], 'name': x['name']} for x in echte_resources(at)]   # actief, geen API-gebruikers
    _CACHE['mensen'] = (time.time(), uit)
    return uit


def meld_leider(c: Ctx, at, pid: int, lead, naam: str = '') -> None:
    """v2.123.9: wordt iemand anders projectleider, dan krijgt die een e-mail (op de achtergrond; een fout houdt de wijziging nooit tegen)."""
    from . import h_autotask as A
    if not lead:
        return
    try:
        ik = A._ik(at)
        if int(lead) in (A.eigen_resources(at, ik) | {ik['id']}):
            return
    except Exception:  # noqa: BLE001
        return
    from . import h_mail as M
    van = M.afzender(c.staat)
    door = (A._ik(at) or {}).get('name') or van

    def stuur():
        try:
            r = at.req('GET', f'Resources/{int(lead)}').get('item') or {}
            aan = str(r.get('email') or '').strip()
            p = at.req('GET', f'Projects/{int(pid)}').get('item') or {}
            titel = naam or p.get('projectName') or 'Project'
            bedr = ''
            if p.get('companyID') is not None:
                bedr = (at.req('GET', f"Companies/{int(p['companyID'])}").get('item') or {}).get('companyName') or ''
            if not aan:
                log.info('Projectleider %s heeft geen e-mailadres in Autotask: geen melding', lead)
                return
            inh = M.opmaak(f'Je bent projectleider: {titel}', f'{door} heeft jou projectleider gemaakt van dit project. Je vindt het in Justdata beheer onder Projecten > Mijn projecten.',
                           [('Project', f"{p.get('projectNumber') or ''} {titel}".strip()), ('Klant', bedr),
                            ('Start', str(p.get('startDateTime') or '')[:10]), ('Gepland klaar', str(p.get('endDateTime') or '')[:10])],
                           tekst=str(p.get('description') or '')[:1500])
            M.verstuur(van, [aan], f'Projectleider: {titel}', inh)
        except Exception as e:  # noqa: BLE001
            log.info('Melding aan projectleider lukt niet: %s', str(e)[:160])
    threading.Thread(target=stuur, daemon=True).start()


# ---------------------------------------------------------------- overzicht
@api('pr.overzicht')
def pr_overzicht(c: Ctx, b: dict) -> dict:
    """Actieve klant- en interne projecten met voortgang (taken af / totaal, uren gepland / geboekt) en of jij er taken in hebt."""
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    ik = A._ik(at)
    item = _CACHE.get('ov')
    if item and not b.get('fresh') and time.time() - item[0] < 60:
        p_lijst = item[1]
    else:
        klaar = _klaar_projecten(at)
        sjabloon = _projecttype(at, r'template|sjabloon')
        filters = [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar]
        if sjabloon is not None:
            filters.append({'op': 'noteq', 'field': 'projectType', 'value': sjabloon})
        pr = at.query('Projects', filters, ['id', 'projectName', 'projectNumber', 'companyID', 'status', 'startDateTime', 'endDateTime', 'projectLeadResourceID',
                                            'projectType', 'opportunityID', 'description'], 500)
        ids = [p['id'] for p in pr]
        tv = ['id', 'projectID', 'status', 'assignedResourceID', 'estimatedHours', 'endDateTime', 'title']
        with ThreadPoolExecutor(max_workers=4) as ex:
            f_t = [ex.submit(at.query, 'Tasks', [{'op': 'in', 'field': 'projectID', 'value': ids[i:i + 60]}], tv, 5000, 5000) for i in range(0, len(ids), 60)]
            f_b = ex.submit(_in, at, 'Companies', {p.get('companyID') for p in pr}, ['id', 'companyName'])
            f_m = ex.submit(_mensen, at)
            taken = [x for f in f_t for x in f.result() if not str(x.get('title') or '').startswith(WEG)]   # audit B10: zoals het projectdetail
            bedr = {x['id']: x.get('companyName') or '' for x in f_b.result()}
            namen = {m['id']: m['name'] for m in f_m.result()}
        st, tp = _lab(at, 'Projects', 'status'), _lab(at, 'Projects', 'projectType')
        nu = datetime.now(timezone.utc)
        p_lijst = []
        for p in pr:
            t = [x for x in taken if x.get('projectID') == p['id']]
            af = sum(1 for x in t if x.get('status') == KLAAR)
            eind = _tijd(p.get('endDateTime'))
            p_lijst.append({'id': p['id'], 'name': p.get('projectName') or '', 'number': p.get('projectNumber') or '', 'company': bedr.get(p.get('companyID'), ''),
                            'status': st.get(str(p.get('status')), ''), 'statusId': p.get('status'), 'type': tp.get(str(p.get('projectType')), ''),
                            'start': str(p.get('startDateTime') or '')[:10], 'end': str(p.get('endDateTime') or '')[:10],
                            'late': bool(eind and eind < nu and af < len(t)), 'lead': namen.get(p.get('projectLeadResourceID'), ''), 'leadId': p.get('projectLeadResourceID'),
                            'tasks': len(t), 'done': af, 'estimated': round(sum(float(x.get('estimatedHours') or 0) for x in t), 1),
                            'members': sorted({x.get('assignedResourceID') for x in t if x.get('assignedResourceID') and x.get('status') != KLAAR}),
                            'opportunityId': p.get('opportunityID')})
        p_lijst.sort(key=lambda p: (p['end'] or '9999', p['name'].lower()))
        _CACHE['ov'] = (time.time(), p_lijst)
    try:
        eigen = A.eigen_resources(at, ik) | {ik['id']}
    except Exception:  # noqa: BLE001
        eigen = {ik['id']}
    mijn = [p['id'] for p in p_lijst if eigen & set(p['members']) or p['leadId'] in eigen]
    return {'projects': p_lijst, 'mine': mijn, 'me': ik['id'], 'noLead': [p['id'] for p in p_lijst if not p['leadId']],
            'at': datetime.now().strftime('%H:%M')}


@api('pr.project')
def pr_project(c: Ctx, b: dict) -> dict:
    """Eén project: fasen, taken (met geboekte uren), notities, keuzelijsten."""
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    pid = int(b['id'])
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_p = ex.submit(at.req, 'GET', f'Projects/{pid}')
        f_f = ex.submit(at.query, 'Phases', [{'op': 'eq', 'field': 'projectID', 'value': pid}], ['id', 'title', 'startDate', 'dueDate', 'parentPhaseID'], 500)
        f_t = ex.submit(at.query, 'Tasks', [{'op': 'eq', 'field': 'projectID', 'value': pid}],
                        ['id', 'title', 'description', 'status', 'phaseID', 'assignedResourceID', 'estimatedHours', 'remainingHours', 'startDateTime', 'endDateTime',
                         'completedDateTime', 'priorityLabel'], 2000)
        f_n = ex.submit(lambda: _notities(at, pid))
        p, fasen, taken, notities = (f_p.result().get('item') or {}), f_f.result(), f_t.result(), f_n.result()
    fasen = [f for f in fasen if not str(f.get('title') or '').startswith(WEG)]   # 'verwijderd' als Autotask echt verwijderen weigert
    taken = [t for t in taken if not str(t.get('title') or '').startswith(WEG)]
    uren: dict = {}
    for i in range(0, len(taken), 200):
        for x in at.query('TimeEntries', [{'op': 'in', 'field': 'taskID', 'value': [t['id'] for t in taken[i:i + 200]]}], ['taskID', 'hoursWorked'], 10000, 10000):
            uren[x['taskID']] = uren.get(x['taskID'], 0) + float(x.get('hoursWorked') or 0)
    namen = {m['id']: m['name'] for m in _mensen(at)}
    bedr = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {p.get('companyID')}, ['id', 'companyName'])}
    ts = _lab(at, 'Tasks', 'status')
    nu = datetime.now(timezone.utc)
    from .h_projectwerk import markeringen
    taken_uit = [{'id': t['id'], 'title': t.get('title') or '', 'description': markeringen(t.get('description') or '')[0][:2000],
                  'marks': markeringen(t.get('description') or '')[1], 'status': ts.get(str(t.get('status')), ''),
                  'statusId': t.get('status'), 'done': t.get('status') == KLAAR, 'phaseId': t.get('phaseID'), 'assigned': namen.get(t.get('assignedResourceID'), ''),
                  'assignedId': t.get('assignedResourceID'), 'estimated': float(t.get('estimatedHours') or 0), 'worked': round(uren.get(t['id'], 0), 2),
                  'start': str(t.get('startDateTime') or '')[:10], 'end': str(t.get('endDateTime') or '')[:10], 'completed': str(t.get('completedDateTime') or '')[:10],
                  'late': bool(_tijd(t.get('endDateTime')) and _tijd(t.get('endDateTime')) < nu and t.get('status') != KLAAR)} for t in taken]
    taken_uit.sort(key=lambda t: (t['end'] or '9999', t['title'].lower()))
    from .h_servicedesk import _link
    web = getattr(at, 'web', '')
    return {'project': {'id': pid, 'name': p.get('projectName') or '', 'number': p.get('projectNumber') or '', 'company': bedr.get(p.get('companyID'), ''),
                        'companyId': p.get('companyID'), 'statusId': p.get('status'), 'start': str(p.get('startDateTime') or '')[:10], 'end': str(p.get('endDateTime') or '')[:10],
                        'leadId': p.get('projectLeadResourceID'), 'description': p.get('description') or '',
                        'url': f'{web}/Mvc/Projects/ProjectDetail.mvc?projectId={pid}' if web else ''},
            'phases': sorted([{'id': f['id'], 'title': f.get('title') or '', 'start': str(f.get('startDate') or '')[:10], 'end': str(f.get('dueDate') or '')[:10]} for f in fasen], key=lambda f: f['end'] or f['title']),
            'tasks': taken_uit, 'notes': notities, 'people': _mensen(at),
            'taskStatuses': [{'value': p_['value'], 'label': p_['label']} for p_ in at.picklists('Tasks').get('status', [])],
            'projectStatuses': [{'value': p_['value'], 'label': p_['label']} for p_ in at.picklists('Projects').get('status', [])], '_link': bool(_link)}


def _notities(at, pid: int) -> list[dict]:
    try:
        r = at.query('ProjectNotes', [{'op': 'eq', 'field': 'projectID', 'value': pid}], ['id', 'title', 'description', 'createDateTime', 'creatorResourceID'], 100)
    except ApiFout as e:
        log.info('Projectnotities niet opgehaald: %s', e)
        return []
    return sorted([{'id': n['id'], 'title': n.get('title') or '', 'text': n.get('description') or '', 'at': str(n.get('createDateTime') or '')[:16].replace('T', ' ')}
                   for n in r], key=lambda n: n['at'], reverse=True)


# ---------------------------------------------------------------- wijzigen
# 'billingCodeID is a required field when a Resource (primary/secondary) is assigned to a Task'; zelfde voor departmentID
MISTFOUT = re.compile(r'(billingCodeID|departmentID|roleID)\s+is a required field', re.I)


def _patch_ruw(at, pid: int, body: dict) -> None:
    try:
        at.req('PATCH', f'Projects/{pid}/Tasks', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('PATCH', 'Tasks', body)


def _patch_taak(at, pid: int, body: dict) -> None:
    """Taak wijzigen. Mist een taak (bijv. uit een template) het werktype of de afdeling, dan weigert Autotask elke wijziging, ook
    afronden. De app vult die dan aan en probeert het opnieuw; medewerker en rol blijven zoals ze waren."""
    try:
        return _patch_ruw(at, pid, body)
    except ApiFout as e:
        if not MISTFOUT.search(str(e)) or body.get('billingCodeID'):
            raise
        fout = e
    from . import h_autotask as A
    taak = at.req('GET', f"Tasks/{int(body['id'])}").get('item') or {}
    rid = body.get('assignedResourceID') or taak.get('assignedResourceID')
    if rid:
        _wijs_taak(at, lambda x: _patch_ruw(at, pid, {**body, 'assignedResourceID': rid, **x}), rid, taak, pid, A.rol_van(taak))
    else:   # alleen een tweede medewerker op de taak
        afd = taak.get('departmentID') or next(iter(_afdelingen(at)), None)
        code = taak.get('billingCodeID') or _werktype(at, pid)
        if not afd or not code:
            raise fout
        _patch_ruw(at, pid, {**body, 'billingCodeID': code, 'departmentID': afd})
    log.info('Projecttaak %s: werktype en afdeling aangevuld', body['id'])


def _werktype(at, pid: int | None = None):
    """Werktype (Work Type) voor een projecttaak; Autotask eist dat zodra er een medewerker op staat. Eerst de instelling, dan wat de
    andere taken (van dit project) gebruiken, anders een gewoon actief werktype (nooit after hours / spoed)."""
    from . import h_autotask as A
    code = A._instellingen().get('billingCodeID')
    if code:
        return code
    sl = f'werktype:{pid or 0}'
    if sl in _CACHE and time.time() - _CACHE[sl][0] < 1800:
        return _CACHE[sl][1]
    from collections import Counter
    from .h_contracten import BUITEN_UREN
    namen = {}
    try:
        wt = next((p['value'] for p in at.picklists('BillingCodes').get('useType', []) if re.search(r'work\s*type|werksoort|werktype', str(p.get('label') or ''), re.I)), 1)
        namen = {x['id']: x.get('name') or '' for x in at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': wt}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                                                                ['id', 'name'], 500) if not BUITEN_UREN.search(str(x.get('name') or ''))}
    except ApiFout as e:
        log.info('Werktypen ophalen: %s', e)
    uit = None
    for f in ([[{'op': 'eq', 'field': 'projectID', 'value': pid}]] if pid else []) + [[{'op': 'exist', 'field': 'billingCodeID'}]]:
        try:
            tel = Counter(x['billingCodeID'] for x in at.query('Tasks', f, ['id', 'billingCodeID'], 300) if x.get('billingCodeID') in namen)
        except ApiFout:
            tel = None
        if tel:
            uit = tel.most_common(1)[0][0]
            break
    if uit is None and namen:
        uit = next((i for i, n in namen.items() if re.search(r'remote|support|project|consult|regular|normal|regulier', n, re.I)), next(iter(namen)))
    _CACHE[sl] = (time.time(), uit)
    return uit


def _afdelingen(at) -> list:
    if 'afd' in _CACHE and time.time() - _CACHE['afd'][0] < 1800:
        return _CACHE['afd'][1]
    try:
        l = [x['id'] for x in at.query('Departments', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'name'], 50)]
    except ApiFout as e:
        log.info('Afdelingen ophalen: %s', e)
        l = []
    _CACHE['afd'] = (time.time(), l)
    return l


def _plekken(at, rid: int, voorkeur=None) -> list[tuple]:
    """(afdeling, rol) waarop deze medewerker een taak mag hebben: afdeling van de taak eerst, dan zijn standaardafdeling."""
    from . import h_autotask as A
    A.rollen_voor(at, rid, 'taak')   # vult de rollen van deze medewerker
    _, rr, dep, _sd = A._ROLLEN[(id(at), int(rid))]
    combos = [(x['departmentID'], x['roleID'], not x.get('isDefault')) for x in dep + rr if x.get('departmentID')]
    combos.sort(key=lambda x: (x[0] != voorkeur, x[2]))
    uit = list(dict.fromkeys((d, r) for d, r, _ in combos))
    rollen = A.rollen_voor(at, rid, 'taak', voorkeur)
    afd = list(dict.fromkeys(([voorkeur] if voorkeur else []) + [d for d, _ in uit] + ([] if uit else _afdelingen(at))))
    uit += [(d, r) for d in afd[:4] for r in rollen[:4]]   # geen rol per afdeling bekend: gewone rollen met een bestaande afdeling
    return list(dict.fromkeys(uit))[:14]


_GOED: dict = {}   # medewerker -> (afdeling, rol) die Autotask accepteerde
PLEKFOUT = re.compile(r'department|afdeling', re.I)


def _wie(x):
    """assignedId uit de interface: resource-id, of 'resource:rol' (collega op een gedeeld account) -> (id, voorkeursrol)."""
    if x in (None, ''):
        return None, None
    s = str(x)
    if ':' in s:
        a, b = s.split(':', 1)
        return int(a), int(b)
    return int(s), None


def _wijs_taak(at, doe, rid: int, taak: dict | None = None, pid: int | None = None, rol=None):
    """Taak met een medewerker: Autotask eist een werktype, een afdeling en een rol die de medewerker op die afdeling heeft. De app
    probeert zijn afdelingen/rollen op volgorde; alleen bij een afkeuring daarvan (er is dan niets opgeslagen) de volgende."""
    from . import h_autotask as A
    taak = taak or {}
    with ThreadPoolExecutor(max_workers=3) as ex:   # werktype, rollen en afdelingen tegelijk opzoeken (daarna uit het geheugen)
        f_c = ex.submit(lambda: taak.get('billingCodeID') or _werktype(at, pid))
        f_r = ex.submit(A.rollen_voor, at, rid, 'taak')
        code = f_c.result()
        f_r.result()
    eigen = [(taak.get('departmentID'), A.rol_van(taak))] if taak.get('assignedResourceID') == rid and A.rol_van(taak) else []
    fout = None
    if not code:
        raise ApiFout('Autotask eist een werktype (Work Type) op een taak met een medewerker, maar er is er geen gevonden. Stel het in bij Instellingen > Autotask.')
    goed = _GOED.get(rid)
    volgorde = list(dict.fromkeys(eigen + ([goed] if goed else []) + _plekken(at, rid, taak.get('departmentID'))))
    if rol is not None:   # gekozen collega op een gedeeld account: zijn rol eerst
        volgorde.sort(key=lambda p: p[1] != rol)
    for afd, rol in volgorde:
        x = {'assignedResourceroleID': rol, 'departmentID': afd, 'billingCodeID': code}
        try:
            r = doe({k: w for k, w in x.items() if w is not None})
            _GOED[rid] = (afd, rol)   # volgende keer meteen goed
            return r
        except ApiFout as e:
            if not (A.ROLFOUT.search(str(e)) or PLEKFOUT.search(str(e))):
                raise
            fout = e
    raise ApiFout('Autotask accepteert deze medewerker niet op de taak. Geef de medewerker in Autotask een afdeling met een rol (Admin > Resources > Associations > Departments).'
                  + (f' Melding: {fout}' if fout else ''), getattr(fout, 'status', 0) or 0)


def _post_taak(at, pid: int, body: dict) -> int | None:
    body = {k: w for k, w in {**body, 'projectID': pid}.items() if w is not None}
    try:
        return (at.req('POST', f'Projects/{pid}/Tasks', body) or {}).get('itemId')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        return (at.req('POST', 'Tasks', body) or {}).get('itemId')


def _post_fase(at, pid: int, body: dict) -> int | None:
    body = {k: w for k, w in {**body, 'projectID': pid}.items() if w is not None}
    try:
        return (at.req('POST', f'Projects/{pid}/Phases', body) or {}).get('itemId')
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        return (at.req('POST', 'Phases', body) or {}).get('itemId')


def _taak_basis(at) -> dict:
    """Verplichte velden van een nieuwe taak: status New en taaksoort Fixed Work."""
    tst = at.picklists('Tasks')
    status = next((p['value'] for p in tst.get('status', []) if re.fullmatch(r'\s*(new|nieuw)\s*', str(p.get('label') or ''), re.I)), 1)
    soort = next((p['value'] for p in tst.get('taskType', []) if re.search(r'fixed\s*work|vast\s*werk', str(p.get('label') or ''), re.I)),
                 (tst.get('taskType') or [{'value': 1}])[0]['value'])
    return {'status': status, 'taskType': soort}


@api('pr.taak')
def pr_taak(c: Ctx, b: dict) -> dict:
    """Taak wijzigen (één of meer): status (bijv. afronden), toewijzen, geschatte uren, einddatum, titel."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    body: dict = {}
    if b.get('status') not in (None, ''):
        body['status'] = int(b['status'])
    rid, rol = _wie(b.get('assignedId'))
    if 'assignedId' in b:
        body['assignedResourceID'] = rid
        if rid is None:
            body['assignedResourceroleID'] = None
    if b.get('estimated') not in (None, ''):
        body['estimatedHours'] = float(b['estimated'])
    if b.get('end'):
        body['endDateTime'] = str(b['end'])[:10] + 'T17:00:00Z'
    if b.get('start'):
        body['startDateTime'] = str(b['start'])[:10] + 'T08:00:00Z'
    if b.get('title'):
        body['title'] = str(b['title'])[:255]
    if not body:
        raise ApiFout('Niets te wijzigen.')
    fouten, gelukt = [], []
    for tid in b.get('ids') or [b.get('id')]:
        taak: dict = {}
        try:
            if rid:
                taak = at.req('GET', f'Tasks/{int(tid)}').get('item') or {}
                _wijs_taak(at, lambda x, t_=int(tid): _patch_taak(at, pid, {'id': t_, **body, **x}), rid, taak, pid, rol)
            else:
                _patch_taak(at, pid, {'id': int(tid), **body})
            gelukt.append(int(tid))
        except ApiFout as e:
            fouten.append(f"{taak.get('title') or f'taak {tid}'}: {str(e)[:200]}" if b.get('ids') else str(e)[:200])
    _CACHE.pop('ov', None)
    if not gelukt:
        raise ApiFout('; '.join(fouten))
    c.L('Projecttaak bijgewerkt.' if not b.get('ids') else f'{len(gelukt)} projecttaak/projecttaken bijgewerkt.')
    if fouten:   # een deel staat er al: geen fout, anders lijkt alles mislukt
        c.L('FOUT: niet bijgewerkt: ' + '; '.join(fouten)[:400])
    try:
        from .h_documentatie import plan
        plan(pid, 'taak bijgewerkt')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {'ok': len(gelukt), 'done': gelukt, 'errors': fouten}


@api('pr.taak.nieuw')
def pr_taak_nieuw(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    titel = str(b.get('title') or '').strip()
    if len(titel) < 3:
        raise ApiFout('Geef de taak een titel.')
    body = {'projectID': pid, 'title': titel[:255], **_taak_basis(at), 'description': str(b.get('description') or '')[:7900] or None,
            'estimatedHours': float(b['estimated']) if b.get('estimated') else None, 'phaseID': int(b['phaseId']) if b.get('phaseId') else None,
            'endDateTime': str(b['end'])[:10] + 'T17:00:00Z' if b.get('end') else None}
    if b.get('assignedId'):
        rid, rol = _wie(b['assignedId'])
        nid = _wijs_taak(at, lambda x: _post_taak(at, pid, {**body, 'assignedResourceID': rid, **x}), rid, None, pid, rol)
    else:
        nid = _post_taak(at, pid, body)
    _CACHE.pop('ov', None)
    c.L(f'Projecttaak toegevoegd: {titel}.')
    try:
        from .h_documentatie import plan
        plan(pid, 'taak toegevoegd')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {'id': nid}


@api('pr.status')
def pr_status(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    body = {'id': int(b['id'])}
    if b.get('status') not in (None, ''):
        body['status'] = int(b['status'])
    if b.get('end'):
        body['endDateTime'] = str(b['end'])[:10] + 'T17:00:00Z'
    if b.get('leadId'):
        body['projectLeadResourceID'] = int(b['leadId'])
    at.req('PATCH', 'Projects', body)
    _CACHE.pop('ov', None)
    c.L('Project bijgewerkt.')
    if b.get('leadId'):
        meld_leider(c, at, int(b['id']), b['leadId'])
    try:
        from .h_documentatie import plan
        plan(int(b['id']), 'project bijgewerkt')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {}


def _post_notitie(at, pid: int, titel: str, tekst: str) -> None:
    from . import h_autotask as A
    inst = A._instellingen()
    pl = at.picklists('ProjectNotes')
    body = {'projectID': pid, 'title': str(titel or 'Notitie')[:250], 'description': str(tekst)[:3200], 'isAnnouncement': False,
            'noteType': (pl.get('noteType') or [{'value': inst.get('noteType') or 1}])[0]['value'], 'publish': inst.get('publish') or 1}
    try:
        at.req('POST', f'Projects/{pid}/Notes', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        at.req('POST', 'ProjectNotes', body)


@api('pr.notitie')
def pr_notitie(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    tekst = str(b.get('text') or '').strip()
    if not tekst:
        raise ApiFout('Schrijf de notitie.')
    pid = int(b['projectId'])
    _post_notitie(at, pid, str(b.get('title') or 'Notitie'), tekst)
    c.L('Projectnotitie toegevoegd.')
    try:
        from .h_documentatie import plan
        plan(pid, 'notitie')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {}


# ---------------------------------------------------------------- van saleskans naar project
@api('pr.templates')
def pr_templates(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    from .h_contracten import vast_van_kans
    from .h_projecttemplates import keuzes
    vast = vast_van_kans(at, int(b['opportunityId'])) if b.get('opportunityId') else {'linked': None, 'others': []}   # sales legde al een vaste prijs vast
    return {'templates': keuzes(at), 'people': _mensen(at), 'fixedContract': bool(vast['linked']), 'fixed': vast}


@api('pr.vankans')
def pr_vankans(c: Ctx, b: dict) -> dict:
    """Klantproject van een definitieve saleskans (alleen app-beheerder), optioneel met fasen en taken uit een templateproject."""
    from . import h_autotask as A
    from .h_sales import statussen
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Alleen sales maakt projecten van saleskansen.')
    at = A._at()
    kans = at.req('GET', f"Opportunities/{int(b['opportunityId'])}").get('item') or {}
    if not kans:
        raise ApiFout('Saleskans niet gevonden.')
    from .h_sales import getal
    if not b.get('leadId'):   # v2.123.9: een project zonder projectleider is voor niemand vindbaar (eerst controleren: anders staat de kans al op gewonnen)
        raise ApiFout('Kies een projectleider: wie voert dit project uit?')
    if b.get('end') and str(b['end'])[:10] < str(b.get('start') or datetime.now().strftime('%Y-%m-%d'))[:10]:
        raise ApiFout('De einddatum ligt voor de startdatum.')
    if getal(kans.get('status')) not in statussen(at)['wonAll']:
        # Project maken van een open kans = eerst definitief maken (gewonnen)
        from .h_sales import maak_definitief
        maak_definitief(at, kans['id'])
    bestaand = at.query('Projects', [{'op': 'eq', 'field': 'opportunityID', 'value': kans['id']}], ['id', 'projectName'], 5)
    if bestaand:
        raise ApiFout(f"Van deze kans is al een project gemaakt: {bestaand[0].get('projectName')}.")
    start = datetime.fromisoformat(str(b.get('start') or datetime.now().strftime('%Y-%m-%d'))[:10]).replace(hour=8, tzinfo=timezone.utc)
    eind = datetime.fromisoformat(str(b.get('end'))[:10]).replace(hour=17, tzinfo=timezone.utc) if b.get('end') else start + timedelta(days=30)
    klant = _projecttype(at, r'client|klant')
    if klant is None:
        raise ApiFout("Autotask kent geen projecttype 'Client'.")
    pst = at.picklists('Projects').get('status', [])
    status = next((p['value'] for p in pst if re.fullmatch(r'\s*(new|nieuw|active|actief)\s*', str(p.get('label') or ''), re.I)),
                  next((p['value'] for p in pst if p.get('default')), pst[0]['value'] if pst else 1))
    naam = str(b.get('name') or kans.get('title') or 'Project').strip()[:100]
    body = {'projectName': naam, 'companyID': kans['companyID'], 'projectType': klant, 'status': status, 'startDateTime': _iso(start), 'endDateTime': _iso(eind),
            'opportunityID': kans['id'], 'description': (str(b.get('description') or '') or str(kans.get('description') or ''))[:7900] or None}
    body['projectLeadResourceID'] = int(b['leadId'])
    from .h_contracten import vast_contract, vast_van_kans
    vast = vast_van_kans(at, kans['id'])
    if vast['linked']:   # vaste prijs (bijv. migratie) die al bij de kans is vastgelegd: nooit nog een keer
        body['contractID'] = vast['linked']['id']
    elif b.get('contractId'):   # bestaand vaste prijs-contract van de klant
        if int(b['contractId']) not in {x['id'] for x in vast['others']}:
            raise ApiFout('Dit vaste prijs-contract hoort niet (meer) bij de klant.')
        body['contractID'] = int(b['contractId'])
    elif b.get('fixedAmount') and float(b['fixedAmount']) > 0:   # vaste prijs gekozen in 'Project maken': Fixed Price-contract voor dit project
        maanden = max(1, round((eind - start).days / 30) + 1)
        con = vast_contract(at, kans['companyID'], f'Vaste prijs - {naam}'[:100], float(b['fixedAmount']), float(b.get('fixedHours') or 0), start, maanden,
                            str(b.get('description') or kans.get('description') or ''), kans=kans['id'])
        body['contractID'] = con['id']
    body = {k: v for k, v in body.items() if v is not None}
    r = at.req('POST', 'Projects', body)
    pid = (r or {}).get('itemId')
    if not pid:
        raise ApiFout('Autotask gaf geen projectnummer terug.')
    fasen_n, taken_n, fouten = maak_inhoud(at, int(pid), b, start)
    if b.get('templateId'):
        _soort_vastleggen(at, b['templateId'], int(pid))
    _CACHE.pop('ov', None)
    from . import h_sales
    h_sales.vergeet()
    meld_leider(c, at, int(pid), b['leadId'], naam)
    from .h_uitvoering import vergeet
    vergeet()
    werk = {}
    try:   # v2.123.14: project OF ticket: had de opdracht al een werkticket, dan neemt het project het werk over
        from .h_contractdocs import werk_naar_project
        werk = werk_naar_project(c, at, int(kans['companyID']), kans['id'], int(pid))
    except Exception as e:  # noqa: BLE001 - het project staat er; dit mag het nooit tegenhouden
        log.info('Werkticket naar project %s: %s', pid, e)
    c.L(f"Project '{naam}' aangemaakt van saleskans" + (f' met {fasen_n} fase(n) en {taken_n} taak/taken' if fasen_n or taken_n else '') + '.')
    try:
        from .h_documentatie import plan
        plan(int(pid), 'nieuw project')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {'id': pid, 'phases': fasen_n, 'tasks': taken_n, 'errors': fouten[:10], 'workTicket': werk or None}


def fase_sleutel(titel) -> str:
    """v2.142.1: fasen en taken van een template worden op titel aangewezen (ook bij een standaardtemplate dat nog niet in Autotask staat)."""
    return re.sub(r'\s+', ' ', str(titel or '').strip().lower())


def taak_sleutel(fase_titel, titel) -> str:
    return f'{fase_sleutel(fase_titel)}|{fase_sleutel(titel)}'


def _plan(b: dict) -> dict:
    """Keuze bij het maken van een project: {skipPhases: [sleutel], skipTasks: [sleutel], addTasks: {fasesleutel: [{title, hours, description}]},
    addPhases: [{title, description, tasks: [...]}]}. Leeg = het hele template."""
    p = b.get('plan') or {}
    schoon = lambda l: [{'title': str(t.get('title') or '').strip()[:255], 'hours': float(t['hours']) if t.get('hours') not in (None, '') else None,  # noqa: E731
                         'description': str(t.get('description') or '').strip()[:7900] or None} for t in (l or []) if len(str(t.get('title') or '').strip()) >= 2]
    return {'skipPhases': {str(x) for x in p.get('skipPhases') or []}, 'skipTasks': {str(x) for x in p.get('skipTasks') or []},
            'addTasks': {str(k): schoon(v) for k, v in (p.get('addTasks') or {}).items()},
            'addPhases': [{'title': str(f.get('title') or '').strip()[:255], 'description': str(f.get('description') or '').strip()[:7900] or None, 'tasks': schoon(f.get('tasks'))}
                          for f in p.get('addPhases') or [] if len(str(f.get('title') or '').strip()) >= 2]}


def _extra(at, pid: int, plan: dict, kaart_titel: dict, basis: dict) -> tuple[int, int, list]:
    """Zelf toegevoegde fasen en taken (bij het maken van het project)."""
    nf = nt = 0
    fouten: list = []

    def taak(t, fase_id):
        nonlocal nt
        body = {'title': t['title'], 'description': t['description'], 'estimatedHours': t['hours'], 'phaseID': fase_id, **basis}
        try:
            _post_taak(at, pid, body)
            nt += 1
        except ApiFout as e:
            fouten.append(f"Taak {t['title']}: {str(e)[:120]}")
    for k, lijst in plan['addTasks'].items():
        for t in lijst:
            taak(t, kaart_titel.get(k))
    for f in plan['addPhases']:
        try:
            fid = _post_fase(at, pid, {'title': f['title'], 'description': f['description']})
            nf += 1
        except ApiFout as e:
            fouten.append(f"Fase {f['title']}: {str(e)[:120]}")
            fid = None
        for t in f['tasks']:
            taak(t, fid)
    return nf, nt, fouten


def maak_inhoud(at, pid: int, b: dict, start: datetime) -> tuple[int, int, list]:
    """Fasen en taken van een nieuw project: uit het template (zonder wat is uitgevinkt) plus wat er zelf bij kwam."""
    plan = _plan(b)
    if b.get('templateId'):
        from .h_projecttemplates import template_id
        return _kopieer(at, template_id(at, b['templateId']), pid, start, plan)
    if not (plan['addPhases'] or plan['addTasks']):
        return 0, 0, []
    return _extra(at, pid, plan, {}, _taak_basis(at))


def _kopieer(at, tid: int, pid: int, start: datetime, plan: dict | None = None) -> tuple[int, int, list]:
    """Fasen en taken van templateproject tid naar project pid; datums schuiven mee met het verschil in startdatum.
    v2.142.1: `plan` = uitgevinkte fasen/taken (op titel) worden overgeslagen, zelf toegevoegde komen erbij."""
    plan = plan or _plan({})
    tpl = at.req('GET', f'Projects/{tid}').get('item') or {}
    t_start = _tijd(tpl.get('startDateTime')) or start
    schuif = start - t_start
    fasen = at.query('Phases', [{'op': 'eq', 'field': 'projectID', 'value': tid}], ['id', 'title', 'description', 'startDate', 'dueDate', 'parentPhaseID'], 500)
    taken = at.query('Tasks', [{'op': 'eq', 'field': 'projectID', 'value': tid}],
                     ['id', 'title', 'description', 'phaseID', 'estimatedHours', 'startDateTime', 'endDateTime', 'taskType', 'departmentID', 'billingCodeID',
                      'priorityLabel', 'isVisibleInClientPortal'], 2000)
    fasen = [f for f in fasen if not str(f.get('title') or '').startswith(WEG)]
    taken = [t for t in taken if not str(t.get('title') or '').startswith(WEG)]
    titel_van = {f['id']: f.get('title') for f in fasen}
    weg = {f['id'] for f in fasen if fase_sleutel(f.get('title')) in plan['skipPhases']}
    while True:   # een uitgevinkte fase neemt haar onderliggende fasen mee
        meer = {f['id'] for f in fasen if f.get('parentPhaseID') in weg and f['id'] not in weg}
        if not meer:
            break
        weg |= meer
    fasen = [f for f in fasen if f['id'] not in weg]
    taken = [t for t in taken if t.get('phaseID') not in weg and taak_sleutel(titel_van.get(t.get('phaseID'), ''), t.get('title')) not in plan['skipTasks']]
    laatste = max([x for x in [_tijd(f.get('dueDate')) for f in fasen] + [_tijd(t.get('endDateTime')) for t in taken] if x], default=None)
    project = at.req('GET', f'Projects/{pid}').get('item') or {}
    eind = _tijd(project.get('endDateTime'))
    if laatste and eind and laatste + schuif > eind:   # Autotask: het project eindigt nooit voor de laatste fase of taak
        try:
            at.req('PATCH', 'Projects', {'id': pid, 'endDateTime': _iso((laatste + schuif).replace(hour=17, minute=0))})
        except ApiFout as e:
            log.info('Einddatum project %s: %s', pid, e)
    basis = _taak_basis(at)
    tst = at.picklists('Tasks')
    nieuw_status = next((p['value'] for p in tst.get('status', []) if re.fullmatch(r'\s*(new|nieuw)\s*', str(p.get('label') or ''), re.I)), 1)
    verschuif = lambda s: _iso(_tijd(s) + schuif) if _tijd(s) else None  # noqa: E731
    kaart: dict = {}
    fouten: list = []
    # Fasen in volgorde (ouders eerst)
    rest = list(fasen)
    while rest:
        klaar = [f for f in rest if not f.get('parentPhaseID') or f['parentPhaseID'] in kaart]
        if not klaar:
            klaar = rest   # ouder onbekend: zonder ouder aanmaken
        for f in klaar:
            body = {'projectID': pid, 'title': f.get('title') or 'Fase', 'description': f.get('description') or None, 'startDate': verschuif(f.get('startDate')),
                    'dueDate': verschuif(f.get('dueDate')), 'parentPhaseID': kaart.get(f.get('parentPhaseID'))}
            body = {k: v for k, v in body.items() if v is not None}
            try:
                try:
                    r = at.req('POST', f'Projects/{pid}/Phases', body)
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    r = at.req('POST', 'Phases', body)
                kaart[f['id']] = (r or {}).get('itemId')
            except ApiFout as e:
                fouten.append(f"Fase {f.get('title')}: {str(e)[:120]}")
            rest.remove(f)
    n_taken = 0
    for t in taken:
        body = {'projectID': pid, 'title': t.get('title') or 'Taak', 'description': t.get('description') or None, 'status': nieuw_status,
                'taskType': t.get('taskType') or basis['taskType'], 'estimatedHours': t.get('estimatedHours'), 'phaseID': kaart.get(t.get('phaseID')),
                'startDateTime': verschuif(t.get('startDateTime')), 'endDateTime': verschuif(t.get('endDateTime')), 'departmentID': t.get('departmentID'),
                'billingCodeID': t.get('billingCodeID'), 'isVisibleInClientPortal': t.get('isVisibleInClientPortal')}
        body = {k: v for k, v in body.items() if v is not None}
        try:
            try:
                at.req('POST', f'Projects/{pid}/Tasks', body)
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                at.req('POST', 'Tasks', body)
            n_taken += 1
        except ApiFout as e:
            fouten.append(f"Taak {t.get('title')}: {str(e)[:120]}")
    kaart_titel = {fase_sleutel(f.get('title')): kaart.get(f['id']) for f in fasen}
    ef, et, ex = _extra(at, pid, plan, kaart_titel, {'status': nieuw_status, 'taskType': basis['taskType']})
    fouten += ex
    if fouten:
        log.info('Template kopiëren: %d fout(en): %s', len(fouten), fouten[:3])
    return len([v for v in kaart.values() if v]) + ef, n_taken + et, fouten


def vergeet() -> None:
    _CACHE.clear()


def _soort_vastleggen(at, template, pid: int) -> None:
    """NIS2- of NEN 7510-project: de soort vastleggen, zodat het project de juiste lijsten, meting en documenten krijgt."""
    try:
        from .h_projecttemplates import soort_van_template
        from .h_projectwerk import zet_soort
        zet_soort(pid, soort_van_template(at, template))
    except Exception as e:  # noqa: BLE001 - de soort is ook af te leiden uit naam en taken
        log.info('Projectsoort %s: %s', pid, e)



# ---------------------------------------------------------------- nieuw project, afsluiten, fasen, verwijderen
def _status_label(at, patroon: str):
    return next((p['value'] for p in at.picklists('Projects').get('status', []) if re.search(patroon, str(p.get('label') or ''), re.I)), None)


@api('pr.nieuw')
def pr_nieuw(c: Ctx, b: dict) -> dict:
    """{companyId (0 = intern), name, kind: 'client'|'internal', start, end, leadId?, description?, templateId?}: nieuw project
    (los van een saleskans), optioneel met fasen en taken uit een templateproject."""
    from . import h_autotask as A
    from .h_autotask import _heeft_bedrijf
    _zet_auth(c)
    at = A._at()
    naam = str(b.get('name') or '').strip()
    if len(naam) < 3 or not _heeft_bedrijf(b):
        raise ApiFout('Kies de klant en geef het project een naam.')
    intern = b.get('kind') == 'internal'
    soort = _projecttype(at, r'internal|intern') if intern else _projecttype(at, r'client|klant')
    if soort is None:
        soort = _projecttype(at, r'client|klant')
    if soort is None:
        raise ApiFout("Autotask kent geen projecttype 'Client'.")
    status = _status_label(at, r'^\s*(new|nieuw)\s*$') or _status_label(at, r'^\s*(active|actief)\s*$') or 1
    start = datetime.fromisoformat(str(b.get('start') or datetime.now().strftime('%Y-%m-%d'))[:10]).replace(hour=8, tzinfo=timezone.utc)
    eind = datetime.fromisoformat(str(b['end'])[:10]).replace(hour=17, tzinfo=timezone.utc) if b.get('end') else start + timedelta(days=30)
    if eind < start:
        raise ApiFout('De einddatum ligt voor de startdatum.')
    body = {'projectName': naam[:100], 'companyID': int(b['companyId']), 'projectType': soort, 'status': status, 'startDateTime': _iso(start), 'endDateTime': _iso(eind),
            'description': str(b.get('description') or '').strip()[:7900] or None,
            'projectLeadResourceID': int(b['leadId']) if b.get('leadId') else A._ik(at)['id']}
    r = at.req('POST', 'Projects', {k: v for k, v in body.items() if v is not None})
    pid = (r or {}).get('itemId')
    if not pid:
        raise ApiFout('Autotask gaf geen projectnummer terug.')
    fasen_n, taken_n, fouten = maak_inhoud(at, int(pid), b, start)
    if b.get('templateId'):
        _soort_vastleggen(at, b['templateId'], int(pid))
    _CACHE.pop('ov', None)
    meld_leider(c, at, int(pid), body['projectLeadResourceID'], naam)
    c.L(f"Project '{naam}' aangemaakt" + (f' met {fasen_n} fase(n) en {taken_n} taak/taken' if fasen_n or taken_n else '') + '.')
    try:
        from .h_documentatie import plan
        plan(int(pid), 'nieuw project')
    except Exception:  # noqa: BLE001 - documentatie mag een wijziging nooit hinderen
        pass
    return {'id': pid, 'phases': fasen_n, 'tasks': taken_n, 'errors': fouten[:10]}


@api('pr.afsluiten')
def pr_afsluiten(c: Ctx, b: dict) -> dict:
    """{ids, mode: 'complete' | 'inactive'}: afgerond (klaar) of 'ten onrechte' (inactief/geannuleerd; Autotask kan projecten niet
    verwijderen via de API). Daarna uit het overzicht."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ids = [int(i) for i in (b.get('ids') or [])][:200]
    if not ids:
        raise ApiFout('Kies de projecten.')
    if b.get('mode') == 'inactive':
        w = _status_label(at, r'inactive|inactief') or _status_label(at, r'cancel|geannuleerd')
        wat = 'op inactief gezet (ten onrechte)'
    else:
        klaar = A._klaar(at, 'Projects')
        w = _status_label(at, r'^\s*(complete|completed|afgerond|voltooid)\s*$') or (min(klaar) if klaar else None)
        wat = 'afgerond'
    if w is None:
        raise ApiFout('Autotask kent die projectstatus niet; zet het project in Autotask op de juiste status.')
    ok, fouten = 0, []
    for pid in ids:
        try:
            at.req('PATCH', 'Projects', {'id': pid, 'status': w})
            ok += 1
        except ApiFout as e:
            fouten.append(f'{pid}: {str(e)[:160]}')
    _CACHE.pop('ov', None)
    c.L(f'{ok} project(en) {wat}' + (f', {len(fouten)} niet' if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten}


@api('pr.fase.nieuw')
def pr_fase_nieuw(c: Ctx, b: dict) -> dict:
    """{projectId, title, start?, end?, description?}: nieuwe fase in het project."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    titel = str(b.get('title') or '').strip()
    if len(titel) < 2:
        raise ApiFout('Geef de fase een naam.')
    body = {'projectID': pid, 'title': titel[:255], 'description': str(b.get('description') or '').strip()[:7900] or None,
            'startDate': str(b['start'])[:10] + 'T08:00:00Z' if b.get('start') else None, 'dueDate': str(b['end'])[:10] + 'T17:00:00Z' if b.get('end') else None}
    body = {k: v for k, v in body.items() if v is not None}
    try:
        r = at.req('POST', f'Projects/{pid}/Phases', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        r = at.req('POST', 'Phases', body)
    c.L(f'Fase toegevoegd: {titel}.')
    try:
        from .h_documentatie import plan
        plan(pid, 'fase toegevoegd')
    except Exception:  # noqa: BLE001
        pass
    return {'id': (r or {}).get('itemId')}


def _taak_weg(at, pid: int, tid: int) -> str:
    """Taak echt verwijderen; weigert Autotask (bijv. omdat er tijd op geboekt is), dan afgerond + '(verwijderd)' en verborgen."""
    for pad in (f'Projects/{pid}/Tasks/{tid}', f'Tasks/{tid}'):
        try:
            at.req('DELETE', pad)
            return 'weg'
        except ApiFout as e:
            if e.status in (404, 405) and pad.startswith('Projects'):
                continue
            log.info('Taak %s verwijderen: %s', tid, e)
            break
    t = (at.req('GET', f'Tasks/{tid}') or {}).get('item') or {}
    _patch_taak(at, pid, {'id': tid, 'title': (WEG + str(t.get('title') or 'taak'))[:255], 'status': KLAAR})
    return 'verborgen'


@api('pr.taak.weg')
def pr_taak_weg(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    uit = [_taak_weg(at, pid, int(i)) for i in (b.get('ids') or [b.get('id')]) if i]
    _CACHE.pop('ov', None)
    c.L(f"{len(uit)} projecttaak/taken verwijderd" + (f" ({uit.count('verborgen')} met geboekte tijd: afgerond en verborgen)" if 'verborgen' in uit else '') + '.')
    return {'deleted': uit.count('weg'), 'hidden': uit.count('verborgen')}


@api('pr.fase.weg')
def pr_fase_weg(c: Ctx, b: dict) -> dict:
    """{projectId, id}: fase met haar taken verwijderen. Kan Autotask de fase niet verwijderen, dan '(verwijderd)' en verborgen."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid, fid = int(b['projectId']), int(b['id'])
    taken = at.query('Tasks', [{'op': 'eq', 'field': 'projectID', 'value': pid}, {'op': 'eq', 'field': 'phaseID', 'value': fid}], ['id'], 500)
    uit = [_taak_weg(at, pid, t['id']) for t in taken]
    fase = 'weg'
    for pad in (f'Projects/{pid}/Phases/{fid}', f'Phases/{fid}'):
        try:
            at.req('DELETE', pad)
            break
        except ApiFout as e:
            if e.status in (404, 405) and pad.startswith('Projects'):
                continue
            log.info('Fase %s verwijderen: %s', fid, e)
            f = (at.req('GET', f'Phases/{fid}') or {}).get('item') or {}
            body = {'id': fid, 'title': (WEG + str(f.get('title') or 'fase'))[:255]}
            try:
                at.req('PATCH', f'Projects/{pid}/Phases', body)
            except ApiFout:
                at.req('PATCH', 'Phases', body)
            fase = 'verborgen'
            break
    _CACHE.pop('ov', None)
    c.L(f'Fase verwijderd met {len(uit)} taak/taken.')
    return {'phase': fase, 'tasks': len(uit), 'hidden': uit.count('verborgen')}
