"""Postvakken van tenant naar tenant KOPIËREN zonder licentie (v2.90): mail (met mappenstructuur), agenda's en contactpersonen via Graph.

Alternatief voor de verhuizing door Microsoft (h_crosstenant), die per gebruiker de licentie Cross-Tenant User Data Migration vraagt.
Werkt vanuit de DOELklant met dezelfde twee tijdelijke apps als OneDrive/SharePoint (h_migapp):
- bron: 'Justdata migratie bron (alleen lezen)' met Mail.Read, Calendars.Read, Contacts.Read (toestemming via de link, ook zonder GDAP);
- doel: 'Justdata migratie (tijdelijk)' met Mail.ReadWrite, Calendars.ReadWrite, Contacts.ReadWrite.
Berichten worden net zo aangemaakt als bij de PST-import (getest met een echt postvak): gelezen/ongelezen, verzonden/ontvangen-datum,
afzender, ontvangers, vlaggen, categorieën, bijlagen (ook ingesloten berichten als .eml) en het Message-ID (geen dubbelingen bij opnieuw draaien).
Postvak IN, Verzonden items enz. gaan naar dezelfde standaardmap in het doel; eigen mappen houden hun plek.
Agenda: afspraken en reeksen zonder deelnemers (er gaan dus geen uitnodigingen uit); losse wijzigingen in een reeks gaan niet mee.
Niet mee: online archief, regels, gedeelde-postvakrechten, Teams-chats. Synchroniseren = opnieuw draaien (alleen wat nieuw is).
"""
from __future__ import annotations

import base64
import logging
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import h_migapp as M
from .clients import ApiFout
from .context import Ctx, api
from .h_m365kopie import _bron_tid, _brontoken, _brontoken_nodig, _koppel
from .h_pst import _bestaand, _json, _kindmap, _zet_bericht, contact_url, overslaan

log = logging.getLogger('m365beheer')
_JOBS: dict = {}
BRON_MAIL = ('Mail.Read', 'Calendars.Read', 'Contacts.Read')
DOEL_MAIL = ('Mail.ReadWrite', 'Calendars.ReadWrite', 'Contacts.ReadWrite')
STANDAARD = ('inbox', 'sentitems', 'deleteditems', 'drafts', 'junkemail', 'archive')
NL_TIJD = {'Prefer': 'outlook.timezone="W. Europe Standard Time", outlook.body-content-type="html"'}
VELDEN = ('subject,body,from,sender,toRecipients,ccRecipients,bccRecipients,replyTo,importance,isRead,isDraft,receivedDateTime,sentDateTime,'
          'internetMessageId,flag,categories,hasAttachments')
WEG_CONTACT = {'id', 'changeKey', 'createdDateTime', 'lastModifiedDateTime', 'parentFolderId', 'photo', '@odata.etag', '@odata.context', 'flag'}


def _alle(tok, url: str, kop: dict | None = None) -> list[dict]:
    uit: list = []
    while url:
        r = M.graph(tok, 'GET', url, headers=kop)
        j = _json(r, 'Ophalen')
        uit += j.get('value') or []
        url = j.get('@odata.nextLink')
    return uit


def _rollen(tok) -> list[str]:
    for _ in range(4):
        try:
            return tok.rollen()
        except ApiFout as e:
            if 'toestemming' in str(e):
                raise
            time.sleep(4)
    return tok.rollen()


@api('pk.status')
def pk_status(c: Ctx, b: dict) -> dict:
    """{source}: stand van de lees-app in de bron en de schrijf-app hier, voor postvakken."""
    tid, naam = _bron_tid(c, b)
    doel = M.status(c)
    bapp = M.app_zoek(c, bron=True)
    nodig_bron = ('User.Read.All',) + BRON_MAIL
    bron = {'app': bool(bapp), 'appId': (bapp or {}).get('appId') or '', 'consented': [], 'missing': list(nodig_bron), 'error': '',
            'consentUrl': M.toestemmingslink(tid, bapp['appId']) if bapp else ''}
    if bapp:
        heeft = {x['id'] for r in bapp.get('requiredResourceAccess') or [] for x in r.get('resourceAccess') or []}
        _, rollen_id = M._graph_rollen(c)  # noqa: SLF001
        if any(rollen_id[r] not in heeft for r in nodig_bron):
            M.app_maak(c, bron=True)   # oudere lees-app (alleen bestanden): mailrechten erbij, daarna opnieuw toestemming via de link
        try:
            rollen = _rollen(_brontoken(c, tid))
            bron['consented'] = [r for r in nodig_bron if r in rollen]
            bron['missing'] = [r for r in nodig_bron if r not in rollen]
        except ApiFout as e:
            bron['error'] = str(e)[:250]
    doel = {**doel, 'missing': [r for r in ('User.Read.All',) + DOEL_MAIL if r not in doel.get('consented', [])]}
    job = _JOBS.get(c.t.id)
    return {'source': {'id': tid, 'name': naam}, 'target': {'id': c.t.id, 'name': c.t.naam}, 'doel': doel, 'bron': bron, 'job': _uit(job) if job else None}


@api('pk.sources')
def pk_sources(c: Ctx, b: dict) -> dict:
    """{source}: gebruikers met een postvak in bron en doel, met een voorstel voor de koppeling (zelfde naam vóór de @ of weergavenaam)."""
    tid, _ = _bron_tid(c, b)
    tok = _brontoken_nodig(c, tid)
    sel = 'id,displayName,userPrincipalName,mail,accountEnabled,userType'
    bu = [u for u in M.alle(tok, f'/users?$select={sel}&$top=999') if u.get('mail') and '#EXT#' not in str(u.get('userPrincipalName'))]
    du = [u for u in c.g.all(f'/users?$select={sel}&$top=999') if '#EXT#' not in str(u.get('userPrincipalName'))]
    lokaal = lambda u: [str(u.get('userPrincipalName') or '').split('@')[0].lower(), str(u.get('mail') or '').split('@')[0].lower(), str(u.get('displayName') or '').lower()]  # noqa: E731
    return {'users': sorted([{'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('mail') or u.get('userPrincipalName') or '', 'enabled': u.get('accountEnabled', True)} for u in bu],
                            key=lambda x: x['name'].lower()),
            'targetUsers': sorted([{'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or '', 'mail': u.get('mail') or ''} for u in du],
                                  key=lambda x: x['name'].lower()),
            'userMap': _koppel(bu, du, lokaal)}


@api('pk.count')
def pk_count(c: Ctx, b: dict) -> dict:
    """{source, user}: mappen met aantallen van één bronpostvak (vooraf zien wat er overgaat)."""
    tid, _ = _bron_tid(c, b)
    u = str(b.get('user') or '')
    if not u:
        raise ApiFout('Kies eerst een postvak.')
    tok = _brontoken_nodig(c, tid)
    mappen = _mappen(tok, f'/users/{u}')
    return {'folders': [{'path': m['path'], 'count': m['count']} for m in mappen], 'total': sum(m['count'] for m in mappen)}


# ---------------------------------------------------------------- bron lezen
def _mappen(tok, basis: str) -> list[dict]:
    """Alle mailmappen van de bron met pad, diepte, aantallen en welke standaardmap het is (Postvak IN, Verzonden items, ...)."""
    std = {}
    for n in STANDAARD:
        r = M.graph(tok, 'GET', f'{basis}/mailFolders/{n}?$select=id')
        if r.status_code < 400:
            std[r.json()['id']] = n
    uit: list[dict] = []

    def loop(url: str, ouder: str, diepte: int, top: str):
        for f in _alle(tok, url):
            naam = f.get('displayName') or ''
            if overslaan(naam) or naam.lower() in ('outbox', 'postvak uit'):
                continue
            pad = f'{ouder}/{naam}' if ouder else naam
            soort = std.get(f['id'], '') if diepte == 0 else ''
            m = {'id': f['id'], 'name': naam, 'path': pad, 'parentPath': ouder, 'depth': diepte, 'count': f.get('totalItemCount') or 0,
                 'target': soort, 'top': soort if diepte == 0 else top}
            uit.append(m)
            if f.get('childFolderCount'):
                loop(f"{basis}/mailFolders/{f['id']}/childFolders?$top=200&$select=id,displayName,totalItemCount,childFolderCount", pad, diepte + 1, m['top'])
    loop(f'{basis}/mailFolders?$top=200&$select=id,displayName,totalItemCount,childFolderCount', '', 0, '')
    return uit


def _bijlagen(tok, basis: str, mid: str) -> list[dict]:
    uit = []
    for a in _alle(tok, f'{basis}/messages/{mid}/attachments'):
        t = a.get('@odata.type') or ''
        if t.endswith('fileAttachment'):
            data = base64.b64decode(a.get('contentBytes') or '') if a.get('contentBytes') else M.graph(tok, 'GET', f"{basis}/messages/{mid}/attachments/{a['id']}/$value").content
            uit.append({'name': a.get('name') or 'bijlage', 'type': a.get('contentType') or '', 'data': data, 'inline': bool(a.get('isInline')), 'cid': a.get('contentId') or ''})
        elif t.endswith('itemAttachment'):   # ingesloten bericht of afspraak: als .eml
            r = M.graph(tok, 'GET', f"{basis}/messages/{mid}/attachments/{a['id']}/$value")
            if r.status_code < 400 and r.content:
                naam = (a.get('name') or 'bericht').strip()[:200]
                uit.append({'name': naam if naam.lower().endswith('.eml') else naam + '.eml', 'type': 'message/rfc822', 'data': r.content, 'inline': False, 'cid': ''})
        # referenceAttachment (link naar OneDrive): gaat niet mee
    return uit


def _bericht(tok, basis: str, m: dict, concept: bool) -> dict:
    """Graph-bericht uit de bron -> aan te maken bericht in het doel (zelfde vorm als h_pst.bericht)."""
    vl = next((int(x['value']) for x in m.get('singleValueExtendedProperties') or [] if x.get('id', '').lower().endswith('0x0e07')), None)
    if vl is None:
        vl = 1 if m.get('isRead') else 0
    vl = (vl | 1) if m.get('isRead') else (vl & ~1)
    if not (concept and m.get('isDraft')):
        vl &= ~0x8
    g = {'subject': (m.get('subject') or '')[:255], 'body': m.get('body') or {'contentType': 'text', 'content': ''}, 'importance': m.get('importance') or 'normal'}
    for k in ('from', 'sender'):
        if (m.get(k) or {}).get('emailAddress', {}).get('address'):
            g[k] = m[k]
    for k in ('toRecipients', 'ccRecipients', 'bccRecipients', 'replyTo'):
        l = [x for x in m.get(k) or [] if (x.get('emailAddress') or {}).get('address')]
        if l:
            g[k] = l[:500]
    if m.get('categories'):
        g['categories'] = m['categories']
    if (m.get('flag') or {}).get('flagStatus') in ('flagged', 'complete'):
        g['flag'] = {'flagStatus': m['flag']['flagStatus']}
    ext = [{'id': 'Integer 0x0E07', 'value': str(vl)}]
    if m.get('receivedDateTime'):
        ext.append({'id': 'SystemTime 0x0E06', 'value': m['receivedDateTime']})
    if m.get('sentDateTime'):
        ext.append({'id': 'SystemTime 0x0039', 'value': m['sentDateTime']})
    mid = m.get('internetMessageId') or ''
    if mid:
        ext.append({'id': 'String 0x1035', 'value': mid[:500]})
    g['singleValueExtendedProperties'] = ext
    sleutel = mid.lower() if mid else f"{g['subject'].lower()}|{(m.get('receivedDateTime') or '')[:19]}Z"
    return {'graph': g, 'attachments': _bijlagen(tok, basis, m['id']) if m.get('hasAttachments') else [], 'key': sleutel}


# ---------------------------------------------------------------- kopiëren
def _uit(job: dict) -> dict:
    with job['lk']:
        tot = {k: sum(x[k] for x in job['items']) for k in ('total', 'done', 'skipped', 'failed', 'bytes')}
        return {k: job[k] for k in ('state', 'started', 'ended', 'items', 'errors', 'current', 'round', 'repeat', 'next', 'options')} | {'totals': tot}


def _fout(job: dict, it: dict, map_: str, onderwerp: str, tekst: str) -> None:
    with job['lk']:
        it['failed'] += 1
        if len(job['errors']) < 1000:
            job['errors'].append({'source': it['label'], 'folder': map_, 'item': onderwerp[:120], 'error': tekst[:250]})


def _werkers(job: dict, it: dict, pad: str):
    """Wachtrij met 4 schrijvers (Exchange: max. 4 tegelijk per postvak)."""
    werk: queue.Queue = queue.Queue(maxsize=16)

    def werker():
        while True:
            taak = werk.get()
            if taak is None:
                return
            try:
                taak()
            except Exception as e:  # noqa: BLE001
                _fout(job, it, pad, '', str(e))
    draden = [threading.Thread(target=werker, daemon=True) for _ in range(4)]
    for d in draden:
        d.start()

    def klaar():
        for _ in draden:
            werk.put(None)
        for d in draden:
            d.join()
    return werk, klaar


def _mail(job: dict, it: dict) -> None:
    bt, dt, o = job['bron'], job['tok'], job['options']
    bb, db = f"/users/{it['src']}", f"/users/{it['dst']}"
    mappen = _mappen(bt, bb)
    weg = ({'deleteditems'} if not o.get('deleted') else set()) | ({'junkemail'} if not o.get('junk') else set())
    mappen = [m for m in mappen if m['top'] not in weg]
    if o.get('folders'):   # alleen gekozen mappen (bovenste niveau, met hun submappen)
        kies = {str(x).lower() for x in o['folders']}
        mappen = [m for m in mappen if (m['top'] or m['path'].split('/')[0].lower()) in kies or m['path'].split('/')[0].lower() in kies]
    sinds = o.get('since') or ''
    if not sinds:   # met een datum tellen we per bericht dat echt in aanmerking komt
        with job['lk']:
            it['total'] += sum(m['count'] for m in mappen)
    root = _json(M.graph(dt, 'GET', f'{db}/mailFolders/msgfolderroot?$select=id'), 'Postvak')['id']
    sub = (o.get('subfolder') or '').strip()
    if sub:
        root = _kindmap(dt, db, root, sub[:200], 'mail')
    doel: dict = {}
    for m in mappen:
        if job['stop']:
            return
        with job['lk']:
            it['folder'] = m['path']
        try:
            if m['depth'] == 0:
                fid = _json(M.graph(dt, 'GET', f"{db}/mailFolders/{m['target']}?$select=id"), m['name'])['id'] if m['target'] and not sub else _kindmap(dt, db, root, m['name'], 'mail')
            else:
                fid = _kindmap(dt, db, doel[m['parentPath']], m['name'], 'mail')
            doel[m['path']] = fid
            al = _bestaand(dt, db, 'mail', fid) if m['count'] else set()
        except (ApiFout, KeyError) as e:
            _fout(job, it, m['path'], '', f'map: {e}')
            continue
        if not m['count']:
            continue
        werk, klaar = _werkers(job, it, m['path'])
        try:
            url = (f"{bb}/mailFolders/{m['id']}/messages?$top=50&$select={VELDEN}&$expand=singleValueExtendedProperties($filter=id eq 'Integer 0x0E07')"
                   + (f'&$filter=receivedDateTime ge {sinds}T00:00:00Z' if sinds else ''))
            while url and not job['stop']:
                j = _json(M.graph(bt, 'GET', url, headers={'Prefer': 'outlook.body-content-type="html"'}), 'Berichten lezen')
                if sinds:
                    with job['lk']:
                        it['total'] += len(j.get('value') or [])
                for x in j.get('value') or []:
                    mid = (x.get('internetMessageId') or '').lower()
                    sleutel = mid or f"{(x.get('subject') or '').lower()}|{(x.get('receivedDateTime') or '')[:19]}Z"
                    if sleutel in al:
                        with job['lk']:
                            it['skipped'] += 1
                        continue
                    al.add(sleutel)

                    def zet(x=x, fid=fid, p=m['path'], concept=m['target'] == 'drafts'):
                        try:
                            b = _bericht(bt, bb, x, concept)
                        except ApiFout as e:
                            _fout(job, it, p, x.get('subject') or '', f'lezen: {e}')
                            return
                        _zet_bericht(job, it, db, fid, p, b)
                    werk.put(zet)
                url = j.get('@odata.nextLink')
        except ApiFout as e:   # deze map niet verder te lezen: de andere mappen gaan gewoon door
            _fout(job, it, m['path'], '', str(e))
        finally:
            klaar()


def _event(e: dict) -> dict:
    ev = {k: e[k] for k in ('subject', 'body', 'start', 'end', 'isAllDay', 'showAs', 'sensitivity', 'importance', 'categories', 'recurrence', 'isReminderOn',
                            'reminderMinutesBeforeStart') if e.get(k) not in (None, [], '')}
    loc = (e.get('location') or {}).get('displayName')
    if loc:
        ev['location'] = {'displayName': loc}
    deeln = [a for a in e.get('attendees') or [] if (a.get('emailAddress') or {}).get('address')]
    org = ((e.get('organizer') or {}).get('emailAddress') or {})
    if deeln or (org.get('address') and not e.get('isOrganizer', True)):   # geen deelnemers meesturen (geen uitnodigingen); wel in de tekst
        regels = ([f"Organisator: {org.get('name') or ''} <{org.get('address')}>"] if org.get('address') else []) + \
            [f"Deelnemer: {(a['emailAddress'].get('name') or '')} <{a['emailAddress']['address']}>" for a in deeln[:100]]
        b = ev.get('body') or {'contentType': 'html', 'content': ''}
        sep = '<br>' if b.get('contentType') == 'html' else '\n'
        ev['body'] = {'contentType': b.get('contentType') or 'html', 'content': (b.get('content') or '') + sep + sep + sep.join(regels)}
    return ev


def _agenda(job: dict, it: dict) -> None:
    bt, dt, o = job['bron'], job['tok'], job['options']
    bb, db = f"/users/{it['src']}", f"/users/{it['dst']}"
    sinds = o.get('since') or ''
    std = _json(M.graph(bt, 'GET', f'{bb}/calendar?$select=id'), 'Agenda')['id']
    for cal in _alle(bt, f'{bb}/calendars?$select=id,name,canEdit'):
        if job['stop']:
            return
        naam = cal.get('name') or 'Agenda'
        if cal['id'] != std and cal.get('canEdit') is False:   # agenda's van anderen (gedeeld) niet
            continue
        pad = f'Agenda: {naam}'
        with job['lk']:
            it['folder'] = pad
        try:
            if cal['id'] == std:
                fid = _json(M.graph(dt, 'GET', f'{db}/calendar?$select=id'), 'Agenda')['id']
            else:
                l = [x for x in _alle(dt, f'{db}/calendars?$select=id,name') if (x.get('name') or '').lower() == naam.lower()]
                fid = l[0]['id'] if l else _json(M.graph(dt, 'POST', f'{db}/calendars', json={'name': naam[:255]}), f"Agenda '{naam}'")['id']
            al = {f"{(e.get('subject') or '').lower()}|{((e.get('start') or {}).get('dateTime') or '')[:16]}" for e in
                  _alle(dt, f'{db}/calendars/{fid}/events?$top=500&$select=subject,start', NL_TIJD)}
            bron = _alle(bt, f"{bb}/calendars/{cal['id']}/events?$top=100&$select=subject,body,start,end,isAllDay,showAs,sensitivity,importance,categories,"
                             'recurrence,isReminderOn,reminderMinutesBeforeStart,location,attendees,organizer,isOrganizer,type,isCancelled', NL_TIJD)
        except ApiFout as e:
            _fout(job, it, pad, '', str(e))
            continue
        bron = [e for e in bron if not e.get('isCancelled') and (not sinds or e.get('recurrence') or ((e.get('end') or {}).get('dateTime') or '') >= sinds)]
        with job['lk']:
            it['total'] += len(bron)
        werk, klaar = _werkers(job, it, pad)
        try:
            for e in bron:
                if job['stop']:
                    break
                sl = f"{(e.get('subject') or '').lower()}|{((e.get('start') or {}).get('dateTime') or '')[:16]}"
                if sl in al:
                    with job['lk']:
                        it['skipped'] += 1
                    continue
                al.add(sl)

                def zet(e=e, fid=fid):
                    try:
                        _json(M.graph(dt, 'POST', f'{db}/calendars/{fid}/events', json=_event(e)), 'Afspraak')
                        with job['lk']:
                            it['done'] += 1
                    except ApiFout as x:
                        _fout(job, it, pad, e.get('subject') or '', str(x))
                werk.put(zet)
        finally:
            klaar()


def _contact(x: dict) -> dict:
    return {k: v for k, v in x.items() if k not in WEG_CONTACT and not k.startswith('@') and v not in (None, '', [], {})}


def _contacten(job: dict, it: dict) -> None:
    bt, dt = job['bron'], job['tok']
    bb, db = f"/users/{it['src']}", f"/users/{it['dst']}"
    dstd = ''   # standaardmap Contactpersonen
    mappen = [('Contactpersonen', f'{bb}/contacts', dstd)]

    def loop(url: str, ouder_doel: str, pad: str):
        for f in _alle(bt, url):
            naam = f.get('displayName') or 'Contacten'
            try:
                fid = _kindmap(dt, db, ouder_doel, naam, 'contacten')
            except ApiFout as e:
                _fout(job, it, f'{pad}/{naam}', '', f'map: {e}')
                continue
            mappen.append((f'{pad}/{naam}', f"{bb}/contactFolders/{f['id']}/contacts", fid))
            loop(f"{bb}/contactFolders/{f['id']}/childFolders?$top=200", fid, f'{pad}/{naam}')
    loop(f'{bb}/contactFolders?$top=200', dstd, 'Contactpersonen')
    for pad, url, fid in mappen:
        if job['stop']:
            return
        with job['lk']:
            it['folder'] = pad
        try:
            al = _bestaand(dt, db, 'contacten', fid)
            bron = _alle(bt, url + '?$top=200')
        except ApiFout as e:
            _fout(job, it, pad, '', str(e))
            continue
        with job['lk']:
            it['total'] += len(bron)
        werk, klaar = _werkers(job, it, pad)
        try:
            for x in bron:
                sl = f"{(x.get('displayName') or '').lower()}|{((x.get('emailAddresses') or [{}])[0] or {}).get('address', '').lower()}"
                if sl in al:
                    with job['lk']:
                        it['skipped'] += 1
                    continue
                al.add(sl)

                def zet(x=x, fid=fid):
                    try:
                        _json(M.graph(dt, 'POST', contact_url(db, fid), json=_contact(x)), 'Contactpersoon')
                        with job['lk']:
                            it['done'] += 1
                    except ApiFout as e:
                        _fout(job, it, pad, x.get('displayName') or '', str(e))
                werk.put(zet)
        finally:
            klaar()


def _postvak(job: dict, it: dict) -> None:
    o = job['options']
    r = M.graph(job['tok'], 'GET', f"/users/{it['dst']}/mailFolders/inbox?$select=id")
    if r.status_code == 404:
        raise ApiFout('De doelgebruiker heeft (nog) geen postvak. Geef eerst een licentie met Exchange Online.')
    _json(r, 'Doelpostvak openen')
    r = M.graph(job['bron'], 'GET', f"/users/{it['src']}/mailFolders/inbox?$select=id")
    if r.status_code == 404:
        raise ApiFout('De brongebruiker heeft geen postvak (of het is een gedeeld postvak zonder toegang).')
    _json(r, 'Bronpostvak openen')
    with job['lk']:
        it.update(state='bezig', total=0, done=0, skipped=0, failed=0, bytes=0)
    for wat, fn in (('mail', _mail), ('calendar', _agenda), ('contacts', _contacten)):
        if job['stop']:
            return
        if o.get(wat, True):
            try:
                fn(job, it)
            except Exception as e:  # noqa: BLE001 - mail mislukt: agenda en contacten toch proberen
                _fout(job, it, {'mail': 'Mail', 'calendar': 'Agenda', 'contacts': 'Contactpersonen'}[wat], '', str(e))


def _een(job: dict, it: dict) -> None:
    if job['stop']:
        return
    with job['lk']:
        it['state'] = 'bezig'
    try:
        _postvak(job, it)
        it['state'] = 'gestopt' if job['stop'] else ('klaar' if not it['failed'] else 'klaar met fouten')
    except Exception as e:  # noqa: BLE001
        with job['lk']:
            it['state'] = 'fout'
            job['errors'].append({'source': it['label'], 'folder': '', 'item': '', 'error': str(e)[:300]})
    with job['lk']:
        it['folder'] = ''


def _draai(job: dict) -> None:
    from .clients import achtergrond
    try:
        with achtergrond():
            while not job['stop']:
                with job['lk']:
                    job['round'] += 1
                    job['errors'] = []   # fouten horen bij deze ronde
                    job['current'] = f"{len(job['items'])} postvak(ken)"
                with ThreadPoolExecutor(max_workers=3) as ex:   # 3 postvakken tegelijk, elk max. 4 schrijvers
                    list(ex.map(lambda it: _een(job, it), job['items']))
                if not job['repeat'] or job['stop']:
                    break
                with job['lk']:
                    job['state'], job['current'] = 'wacht', ''
                    job['next'] = datetime.fromtimestamp(time.time() + job['repeat'] * 60).strftime('%H:%M')
                tot = time.time() + job['repeat'] * 60
                while time.time() < tot and not job['stop']:
                    time.sleep(2)
                with job['lk']:
                    job['state'], job['next'] = 'bezig', ''
    finally:
        with job['lk']:
            job['state'] = 'gestopt' if job['stop'] else 'klaar'
            job['ended'] = datetime.now().strftime('%d-%m %H:%M')
            job['current'] = ''
        for app, key, tok in job['opruimen']:
            M.geheim_weg(job['g'], app, key)
            tok.wis()


@api('pk.start')
def pk_start(c: Ctx, b: dict) -> dict:
    """{source, items: [{src, dst, label}], options: {mail, calendar, contacts, since: 'JJJJ-MM-DD', deleted, junk, subfolder, folders[]}, repeat: minuten}"""
    tid, naam = _bron_tid(c, b)
    oud = _JOBS.get(c.t.id)
    if oud and oud['state'] in ('bezig', 'wacht'):
        raise ApiFout('Er loopt al een postvakkopie bij deze klant. Stop die eerst.')
    o = b.get('options') or {}
    opties = {'mail': o.get('mail', True) is not False, 'calendar': o.get('calendar', True) is not False, 'contacts': o.get('contacts', True) is not False,
              'since': str(o.get('since') or '')[:10], 'deleted': bool(o.get('deleted')), 'junk': bool(o.get('junk')),
              'subfolder': str(o.get('subfolder') or '').strip()[:120], 'folders': [str(x) for x in o.get('folders') or []][:50]}
    if not (opties['mail'] or opties['calendar'] or opties['contacts']):
        raise ApiFout('Kies minimaal mail, agenda of contactpersonen.')
    items = [{'src': str(x['src']), 'dst': str(x['dst']), 'label': str(x.get('label') or x['src'])[:140], 'state': 'wacht', 'folder': '',
              'total': 0, 'done': 0, 'skipped': 0, 'failed': 0, 'bytes': 0} for x in b.get('items') or [] if x.get('src') and x.get('dst')]
    if not items:
        raise ApiFout('Kies minimaal één postvak met een doel.')
    dapp, bapp = M.app_zoek(c), M.app_zoek(c, bron=True)
    if not dapp or not bapp:
        raise ApiFout('Maak eerst beide tijdelijke apps aan (stap 1 en 2).')
    nodig_b = tuple(r for r, aan in (('Mail.Read', opties['mail']), ('Calendars.Read', opties['calendar']), ('Contacts.Read', opties['contacts'])) if aan)
    nodig_d = tuple(r for r, aan in (('Mail.ReadWrite', opties['mail']), ('Calendars.ReadWrite', opties['calendar']), ('Contacts.ReadWrite', opties['contacts'])) if aan)
    opruimen = []
    try:
        g1, k1 = M.geheim_maak(c, bapp)
        opruimen.append((bapp, k1))
        btok = M.token_klaar(tid, bapp['appId'], g1, nodig_b)
        g2, k2 = M.geheim_maak(c, dapp)
        opruimen.append((dapp, k2))
        dtok = M.token_klaar(c.t.id, dapp['appId'], g2, nodig_d)
    except Exception:
        for app, key in opruimen:
            M.geheim_weg(c.g, app, key)
        raise
    job = {'bron': btok, 'tok': dtok, 'items': items, 'errors': [], 'state': 'bezig', 'stop': False, 'round': 0, 'options': opties,
           'repeat': max(0, min(1440, int(b.get('repeat') or 0))), 'next': '', 'started': datetime.now().strftime('%d-%m %H:%M'), 'ended': '', 'current': '',
           'lk': threading.Lock(), 'g': c.g, 'opruimen': [(bapp, k1, btok), (dapp, k2, dtok)]}
    _JOBS[c.t.id] = job
    threading.Thread(target=_draai, args=(job,), daemon=True, name='postvak-kopie').start()
    wat = ', '.join(w for w, k in (('mail', 'mail'), ('agenda', 'calendar'), ('contactpersonen', 'contacts')) if opties[k])
    c.L(f'Postvakken van {naam} naar {c.t.naam}: kopiëren gestart ({len(items)} postvak(ken), {wat}' + (f", vanaf {opties['since']}" if opties['since'] else '')
        + (f", elke {job['repeat']} min opnieuw" if job['repeat'] else '') + ').')
    return {'job': _uit(job)}


@api('pk.job')
def pk_job(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    return {'job': _uit(job) if job else None}


@api('pk.stop')
def pk_stop(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    if job and job['state'] in ('bezig', 'wacht'):
        job['stop'] = True
        c.L('Postvakkopie wordt gestopt.')
    return {}
