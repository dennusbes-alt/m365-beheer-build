"""Afspraken in projecten (v2.143): een service call op een projecttaak, in de Outlook-agenda van de medewerker, met de klant uitgenodigd.

- Autotask: POST ServiceCalls (companyID van het project, start, eind, omschrijving), daarna de taak eraan (ServiceCalls/{id}/Tasks, terugval
  ServiceCallTasks) en de medewerker (ServiceCallTasks/{id}/Resources, terugval ServiceCallTaskResources). Zo staat het ook in de
  Autotask-planning/dispatch.
- Agenda: zelfde app-token en agenda-koppeling als service calls bij tickets (h_servicecall). Met `invite` worden contactpersonen van de klant
  als deelnemer toegevoegd: Outlook stuurt hun dan zelf een uitnodiging (met eventueel een Teams-link, isOnlineMeeting).
- Afsluiten: gaat een taak via de app op Complete (pr.taak), of is er na het begin van de afspraak tijd op de taak geschreven en is de afspraak
  voorbij, dan wordt de service call afgerond (isComplete = 1). Gecontroleerd bij pr.taak en bij het ophalen van de afspraken.
Gedeelde stand: 'servicecalls' (zelfde als h_servicecall) met taskId/projectId/invite.
NIET getest met een echte Autotask (ServiceCallTasks/-TaskResources-URL's) en Exchange (uitnodigingen via een app-token).
"""
from __future__ import annotations

import html
import logging
import threading
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth
from . import h_servicecall as SC

log = logging.getLogger('m365beheer')
KLAAR_TAAK = 5   # Autotask: taakstatus Complete
PLEKKEN = {'locatie': 'Op locatie bij de klant', 'online': 'Online (Teams)', 'afstand': 'Op afstand (zonder de klant)', 'kantoor': 'Bij Justdata'}


def _post_kind(at, pad: str, los: str, body: dict):
    return SC._post_kind(at, pad, los, body)


def _project(at, pid: int) -> dict:
    p = at.req('GET', f'Projects/{pid}').get('item') or {}
    if not p:
        raise ApiFout('Project niet gevonden.')
    naam = (at.req('GET', f"Companies/{p['companyID']}").get('item') or {}).get('companyName') or '' if p.get('companyID') is not None else ''
    return {'id': p['id'], 'name': p.get('projectName') or '', 'number': p.get('projectNumber') or '', 'companyId': p.get('companyID'), 'company': naam}


def _taak(at, pid: int, tid: int) -> dict:
    try:
        t = at.req('GET', f'Projects/{pid}/Tasks/{tid}').get('item') or {}
    except ApiFout:
        t = at.req('GET', f'Tasks/{tid}').get('item') or {}
    if not t:
        raise ApiFout('Taak niet gevonden.')
    return {'id': t['id'], 'title': t.get('title') or '', 'status': t.get('status')}


def _event(m: dict, pr: dict, taak: dict, start, eind, tekst: str, plek: str, adres: str, wie: str, invite: list[str], teams: bool,
           event_id: str | None = None) -> str:
    e = html.escape
    onderwerp = f"{pr['company']}: {taak['title']}" if pr.get('company') else taak['title']
    inhoud = (f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#323841">'
              f'<p>{"<br>".join(e(x) for x in tekst.splitlines())}</p>'
              f'<table style="border-collapse:collapse;margin-top:8px">'
              + ''.join(f'<tr><td style="padding:3px 12px 3px 0;color:#6b7785">{e(k)}</td><td style="padding:3px 0"><b>{e(v)}</b></td></tr>'
                        for k, v in (('Project', f"{pr['name']} ({pr['number']})" if pr.get('number') else pr['name']), ('Onderdeel', taak['title']),
                                     ('Waar', PLEKKEN.get(plek, plek) + (f' - {adres}' if adres else '')), ('Wie van Justdata', m['name'].split(' (')[0]),
                                     ('Ingepland door', wie)) if v)
              + '</table><p style="color:#8a96a3;font-size:12px;margin-top:14px">Justdata - Full service ICT-beheer</p></div>')
    body = {'subject': onderwerp[:250], 'body': {'contentType': 'HTML', 'content': inhoud},
            'start': {'dateTime': start.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'},
            'end': {'dateTime': eind.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'},
            'location': {'displayName': adres or PLEKKEN.get(plek, '') or pr.get('company') or ''}, 'showAs': 'busy', 'isReminderOn': True,
            'reminderMinutesBeforeStart': 15, 'categories': ['Project'],
            'attendees': [{'emailAddress': {'address': a}, 'type': 'required'} for a in invite]}
    if teams:
        body.update({'isOnlineMeeting': True, 'onlineMeetingProvider': 'teamsForBusiness'})
    if event_id:
        SC._graph('PATCH', f"/users/{m['mail']}/events/{event_id}", body)
        return event_id
    return SC._graph('POST', f"/users/{m['mail']}/events", body).get('id', '')


@api('pr.afspraak.nieuw')
def pr_afspraak_nieuw(c: Ctx, b: dict) -> dict:
    """{projectId, taskId, who, start, end ('YYYY-MM-DDTHH:MM' lokaal), description, place, address, invite[], teams}."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    pid, tid = int(b['projectId']), int(b['taskId'])
    pr, taak = _project(at, pid), _taak(at, pid, tid)
    m = next((x for x in SC.mensen(at) if x['key'] == str(b.get('who'))), None)
    if not m:
        raise ApiFout('Kies wie de afspraak doet.')
    start, eind = SC._utc(b['start']), SC._utc(b['end'])
    if eind <= start:
        raise ApiFout('De eindtijd moet na de begintijd liggen.')
    tekst = str(b.get('description') or '').strip()
    if not tekst:
        raise ApiFout('Beschrijf wat er gaat gebeuren.')
    if pr['companyId'] is None:
        raise ApiFout('Het project heeft geen klant.')
    invite = [str(x).strip().lower() for x in b.get('invite') or [] if '@' in str(x)][:30]
    plek = str(b.get('place') or 'locatie')
    teams = bool(b.get('teams')) or plek == 'online'
    ik = A._ik(at)
    r = at.req('POST', 'ServiceCalls', {'companyID': pr['companyId'], 'startDateTime': SC._iso(start), 'endDateTime': SC._iso(eind),
                                        'description': f"{taak['title']}: {tekst}"[:2000]})
    sid = (r or {}).get('itemId')
    if not sid:
        raise ApiFout('Autotask gaf geen nummer voor de service call terug.')
    sct = _post_kind(at, f'ServiceCalls/{sid}/Tasks', 'ServiceCallTasks', {'serviceCallID': sid, 'taskID': tid})
    if sct:
        try:
            _post_kind(at, f'ServiceCallTasks/{sct}/Resources', 'ServiceCallTaskResources', {'serviceCallTaskID': sct, 'resourceID': m['resourceId']})
        except ApiFout as e:
            log.info('Medewerker aan service call (taak) koppelen: %s', e)
    event_id, agenda_fout = '', None
    if m['mail']:
        try:
            event_id = _event(m, pr, taak, start, eind, tekst, plek, str(b.get('address') or '').strip()[:200], ik['name'], invite, teams)
        except ApiFout as e:
            agenda_fout = str(e)
    else:
        agenda_fout = f"Geen e-mailadres bekend voor {m['name']} (Instellingen > Agenda)."
    d = SC._calls(True)
    d[str(sid)] = {'taskId': tid, 'projectId': pid, 'mail': m['mail'], 'eventId': event_id, 'name': m['name'], 'who': m['key'], 'by': ik['name'],
                   'invite': invite, 'place': plek, 'address': str(b.get('address') or '')[:200], 'teams': teams, 'at': datetime.now().isoformat(timespec='minutes')}
    SC._calls_bewaar(d)
    try:   # in de projecthistorie, zodat de communicatie met de klant compleet is
        from .h_projectwerk import _bewaar, _lock, lees
        if invite:
            with _lock:
                st = lees(pid, True)
                st['comm'] = (st.get('comm', []) + [{'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': ik['name'], 'from': m['mail'], 'kind': 'afspraak',
                                                     'to': invite, 'cc': [], 'subject': f"Uitnodiging: {taak['title']} ({start.astimezone():%d-%m-%Y %H:%M})",
                                                     'message': tekst[:2000], 'report': '', 'phaseId': None, 'pct': None, 'delivery': False}])[-200:]
                _bewaar(pid, st)
    except Exception as e:  # noqa: BLE001 - de afspraak staat er; de historie is extra
        log.info('Afspraak in projecthistorie: %s', e)
    c.L(f"Afspraak voor project {pr['number'] or pid} ingepland: {taak['title']}, {m['name']}, {start.astimezone():%d-%m %H:%M}-{eind.astimezone():%H:%M}"
        + (' (in de agenda' + (f', {len(invite)} uitgenodigd' if invite else '') + ')' if event_id else '') + '.')
    return {'id': sid, 'calendar': bool(event_id), 'calendarError': agenda_fout, 'invited': len(invite) if event_id else 0}


def _sluit(at, sid: int) -> bool:
    try:
        sc = at.req('GET', f'ServiceCalls/{int(sid)}').get('item') or {}
        if sc and not sc.get('isComplete'):
            at.req('PATCH', 'ServiceCalls', {'id': sc['id'], 'isComplete': 1})
            return True
    except ApiFout as e:
        log.info('Service call %s afronden: %s', sid, e)
    return False


def sluit_van_taken(at, taak_ids) -> int:
    ids = {int(x) for x in taak_ids or []}
    if not ids:
        return 0
    rij = at.query('ServiceCallTasks', [{'op': 'in', 'field': 'taskID', 'value': list(ids)}], ['serviceCallID', 'taskID'], 200)
    n = sum(1 for x in rij if _sluit(at, x['serviceCallID']))
    if n:
        log.info('Taak afgerond: %s service call(s) ook afgerond', n)
    return n


def _tijd_na(at, taak_id: int, datum: str) -> bool:
    """Is er vanaf de dag van de afspraak tijd op de taak geschreven?"""
    if not datum:
        return False
    try:
        return bool(at.query('TimeEntries', [{'op': 'eq', 'field': 'taskID', 'value': int(taak_id)}, {'op': 'gte', 'field': 'dateWorked', 'value': datum}], ['id'], 1))
    except ApiFout as e:
        log.info('Tijd op taak %s nagaan: %s', taak_id, e)
        return False


@api('pr.afspraken')
def pr_afspraken(c: Ctx, b: dict) -> dict:
    """Afspraken (service calls) van de taken van een project; voorbije afspraken met geboekte tijd of een afgeronde taak worden afgerond."""
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    pid = int(b['projectId'])
    d = API['pr.project'](c, {'id': pid})
    taken = {t['id']: t for t in d.get('tasks') or []}
    if not taken:
        return {'calls': []}
    sct = at.query('ServiceCallTasks', [{'op': 'in', 'field': 'taskID', 'value': list(taken)}], ['id', 'serviceCallID', 'taskID'], 300)
    if not sct:
        return {'calls': []}
    calls = {x['id']: x for x in _in(at, 'ServiceCalls', {x['serviceCallID'] for x in sct}, ['id', 'startDateTime', 'endDateTime', 'description', 'isComplete'])}
    eigen = SC._calls()
    nu = datetime.now(timezone.utc)
    uit, gesloten = [], 0
    for x in sct:
        sc = calls.get(x['serviceCallID'])
        if not sc:
            continue
        t = taken.get(x['taskID']) or {}
        e = eigen.get(str(sc['id'])) or {}
        klaar = bool(sc.get('isComplete'))
        eind = SC._utc(SC._lokaal(sc.get('endDateTime'))) if sc.get('endDateTime') else None
        if not klaar and eind and eind < nu:   # voorbij: afgerond als de taak af is of er na het begin tijd op geschreven is
            geboekt = _tijd_na(at, x['taskID'], SC._lokaal(sc.get('startDateTime'))[:10])
            if (t.get('done') or geboekt) and _sluit(at, sc['id']):
                klaar, gesloten = True, gesloten + 1
        uit.append({'id': sc['id'], 'taskId': x['taskID'], 'task': t.get('title') or '', 'start': SC._lokaal(sc.get('startDateTime')), 'end': SC._lokaal(sc.get('endDateTime')),
                    'description': sc.get('description') or '', 'done': klaar, 'who': e.get('name') or '', 'calendar': bool(e.get('eventId')),
                    'invite': e.get('invite') or [], 'place': PLEKKEN.get(e.get('place'), ''), 'teams': bool(e.get('teams')), 'past': bool(eind and eind < nu)})
    if gesloten:
        c.L(f'{gesloten} uitgevoerde afspraak/afspraken afgerond in Autotask.')
    return {'calls': sorted(uit, key=lambda y: y['start'])}


@api('pr.afspraak.wijzig')
def pr_afspraak_wijzig(c: Ctx, b: dict) -> dict:
    """Andere tijd: Autotask en de afspraak in de agenda (de klant krijgt de wijziging van Outlook)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    sid = int(b['id'])
    start, eind = SC._utc(b['start']), SC._utc(b['end'])
    if eind <= start:
        raise ApiFout('De eindtijd moet na de begintijd liggen.')
    at.req('PATCH', 'ServiceCalls', {'id': sid, 'startDateTime': SC._iso(start), 'endDateTime': SC._iso(eind)})
    e = SC._calls().get(str(sid)) or {}
    if e.get('eventId') and e.get('mail'):
        try:
            SC._graph('PATCH', f"/users/{e['mail']}/events/{e['eventId']}", {
                'start': {'dateTime': start.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'},
                'end': {'dateTime': eind.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'}})
        except ApiFout as x:
            return {'calendarError': str(x)}
    c.L('Afspraak verplaatst' + (' (de genodigden krijgen de wijziging)' if e.get('invite') else '') + '.')
    return {}


@api('pr.afspraak.weg')
def pr_afspraak_weg(c: Ctx, b: dict) -> dict:
    """Afspraak annuleren: weg uit Autotask en uit de agenda (Outlook stuurt de genodigden een annulering)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    sid = int(b['id'])
    e = SC._calls().get(str(sid)) or {}
    if e.get('eventId') and e.get('mail') and e.get('invite'):
        try:
            SC._graph('POST', f"/users/{e['mail']}/events/{e['eventId']}/cancel", {'comment': str(b.get('reason') or 'De afspraak is geannuleerd.')[:500]})
            d = SC._calls(True)
            d.get(str(sid), {}).pop('eventId', None)
            SC._calls_bewaar(d)
        except ApiFout as x:
            log.info('Afspraak annuleren bij genodigden: %s', x)
    return API['sc.verwijder'](c, {'id': sid})


def _na_taak(fn):
    """pr.taak omwikkelen: taak op Complete = de service calls van die taak afronden (op de achtergrond)."""
    def nieuw(c: Ctx, b: dict):
        r = fn(c, b)
        if str(b.get('status') or '') == str(KLAAR_TAAK):
            from . import h_autotask as A
            from .clients import achtergrond_fn
            ids = [i for i in (b.get('ids') or [b.get('id')]) if i is not None]
            at = A._at()
            threading.Thread(target=achtergrond_fn(lambda: sluit_van_taken(at, ids)), daemon=True).start()
        return r
    nieuw._afspraak = True
    return nieuw


def _registreer() -> None:
    if 'pr.taak' in API and not getattr(API['pr.taak'], '_afspraak', False):
        API['pr.taak'] = _na_taak(API['pr.taak'])


_registreer()
