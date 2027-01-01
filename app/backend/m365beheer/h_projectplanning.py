"""Planning voorleggen aan de klant met een akkoordknop in de e-mail (v2.143).

- `pr.planning {projectId}`: fasen met start- en einddatum (uit Autotask) en de versies die al zijn voorgelegd, met de stand
  (verstuurd / akkoord / wijziging gevraagd), wie en wanneer.
- `pr.planning.versturen {projectId, phases: [{id, title, start, end, note}], to, cc, message}`: nieuwe versie. De inhoud gaat (ondertekend,
  api.php actie `pzet`) naar de to-do-server, zodat de klant de planning ziet zonder in te loggen; de e-mail komt uit de mailbox van de medewerker
  met de planning als tabel en de knop 'Planning bekijken en akkoord geven' (ondertekende link naar server/todo/planning.php, 60 dagen).
  Vastgelegd in project-werk `planning.versions`, in de klantcommunicatie (`comm`) en als ProjectNote.
- Antwoord van de klant (planning.php: akkoord met naam, of wijziging vragen met toelichting; een nieuwere versie vervangt de oude):
  `sync_klaar()` (vanuit pr.kompas, pr.planning en elke minuut in de declaratie-lus) haalt het op (`pklaar`), legt het vast, zet bij akkoord de
  fasedata in Autotask zoals voorgelegd, maakt een ProjectNote, mailt de medewerker die het verstuurde en bevestigt (`pbevestigd`).
- Geen Autotask-sleutels of persoonsgegevens behalve projectnaam, klantnaam, fasen en de naam die de klant invult op de server.
"""
from __future__ import annotations

import html
import logging
import re
import threading
import time
from datetime import datetime
from urllib.parse import urlencode

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
GELDIG_DAGEN = 60
_SYNC = {'t': 0.0}
_SYNC_LOCK = threading.Lock()
DATUM = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _lang(s: str) -> str:
    from .h_projectklant import _lang as l_
    return l_(s) or s


def link(geheim: str, pid: int, nr: int) -> str:
    from . import h_todo as T
    exp = int(time.time()) + GELDIG_DAGEN * 86400
    s = T._teken(geheim, f'p|{pid}|{nr}|{exp}')
    return T.SERVER + 'planning.php?' + urlencode({'p': pid, 'n': nr, 'e': exp, 's': s})


def _fasen_van(d: dict) -> list[dict]:
    p = d['project']
    uit = []
    for f in d.get('phases') or []:
        uit.append({'id': f['id'], 'title': f.get('title') or '', 'start': f.get('start') or '', 'end': f.get('end') or ''})
    # fasen zonder startdatum: einde van de vorige fase, anders de projectstart
    vorige = p.get('start') or ''
    for f in uit:
        if not f['start']:
            f['start'] = vorige
        vorige = f['end'] or vorige
    if not uit:   # project zonder fasen: het hele project als één regel (de fasedata in Autotask blijven dan ongemoeid)
        uit.append({'id': None, 'title': p.get('name') or 'Project', 'start': str(p.get('start') or '')[:10], 'end': str(p.get('end') or '')[:10]})
    return uit


@api('pr.planning')
def pr_planning(c: Ctx, b: dict) -> dict:
    from .h_projectwerk import lees
    _zet_auth(c)
    pid = int(b['projectId'])
    try:
        sync_klaar()
    except Exception as e:  # noqa: BLE001
        log.info('Planning ophalen: %s', e)
    d = API['pr.project'](c, {'id': pid})
    st = lees(pid)
    return {'phases': _fasen_van(d), 'project': {'start': d['project'].get('start'), 'end': d['project'].get('end'), 'name': d['project'].get('name'),
                                                 'company': d['project'].get('company')},
            'versions': list(reversed((st.get('planning') or {}).get('versions') or []))}


KLEUREN = ['#1b7ea9', '#00aeef', '#2e9e6b', '#e08a1e', '#7b5cc4', '#d0457a', '#4b6584', '#3fa7a0']
MAANDEN = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']


def tijdlijn_html(fasen: list[dict]) -> str:
    """v2.154: visuele tijdlijn voor in een e-mail (alleen tabellen en inline stijl, werkt ook in Outlook): per fase een gekleurde balk over de weken."""
    from datetime import date as _date, timedelta
    e = html.escape

    def d(x):
        try:
            return datetime.strptime(str(x)[:10], '%Y-%m-%d').date()
        except ValueError:
            return None
    geldig = [f for f in fasen if d(f.get('start')) and d(f.get('end'))]
    if not geldig:
        return ''
    begin = min(d(f['start']) for f in geldig)
    eind = max(d(f['end']) for f in geldig)
    ma = begin - timedelta(days=begin.weekday())
    weken = max(1, ((eind - ma).days // 7) + 1)
    stap = 1 if weken <= 14 else 2 if weken <= 28 else 4   # nooit meer dan ~14 kolommen
    kolommen = []
    k = ma
    while k <= eind:
        kolommen.append((k, k + timedelta(days=7 * stap - 1)))
        k += timedelta(days=7 * stap)
    breed = max(26, int(400 / len(kolommen)))
    kop = ''.join(f'<td style="padding:0 0 4px;font-size:10px;color:#6b7785;text-align:center;width:{breed}px;border-left:1px solid #e4eaf0">'
                  f'{a.day} {MAANDEN[a.month - 1]}</td>' for a, _ in kolommen)
    rijen = ''
    for i, f in enumerate(geldig):
        kleur = KLEUREN[i % len(KLEUREN)]
        fa, fb = d(f['start']), d(f['end'])
        cellen = ''
        for a, b in kolommen:
            raak = fa <= b and fb >= a
            links = raak and fa >= a
            rechts = raak and fb <= b
            rond = f"border-radius:{'6px' if links else '0'} {'6px' if rechts else '0'} {'6px' if rechts else '0'} {'6px' if links else '0'};"
            cellen += ('<td style="padding:5px 0;border-left:1px solid #eef2f5">'
                       + (f'<div style="height:16px;background:{kleur};{rond}margin:0 {"2px" if rechts else "0"} 0 {"2px" if links else "0"}">&nbsp;</div>' if raak else '&nbsp;')
                       + '</td>')
        rijen += (f'<tr><td style="padding:5px 10px 5px 0;font-size:13px;color:#323841;white-space:nowrap;border-top:1px solid #eef2f5">'
                  f'<span style="display:inline-block;width:10px;height:10px;border-radius:3px;background:{kleur};margin-right:6px"></span><b>{e(f.get("title") or "")}</b>'
                  f'<br><span style="font-size:11px;color:#6b7785;padding-left:16px">{e(_lang(f["start"]))} t/m {e(_lang(f["end"]))}</span>'
                  + (f'<br><span style="font-size:11px;color:#6b7785;padding-left:16px">{e(f["note"])}</span>' if f.get('note') else '')
                  + f'</td>{cellen}</tr>')
    vandaag = _date.today()
    nu = next((i for i, (a, b) in enumerate(kolommen) if a <= vandaag <= b), None)
    voet = (f'<p style="margin:6px 0 0;font-size:11px;color:#6b7785">Elke kolom is {"een week" if stap == 1 else f"{stap} weken"}. '
            f'Totale doorlooptijd: {_lang(begin.isoformat())} t/m {_lang(eind.isoformat())}.</p>')
    _ = nu
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:10px 0 4px;border-collapse:collapse">'
            f'<tr><td></td>{kop}</tr>{rijen}</table>{voet}')


def _mail_html(project: dict, fasen: list[dict], bericht: str, door: dict, url: str, nr: int) -> str:
    from .h_mail import DONKER, KLEUR, LEI
    from .h_projectklant import _justdata
    e = html.escape
    j = _justdata()
    alinea = ''.join(f'<p style="margin:0 0 12px;color:{LEI};font-size:14px;line-height:1.55">{"<br>".join(e(r) for r in blok.splitlines())}</p>'
                     for blok in re.split(r'\n\s*\n', bericht.strip()) if blok.strip())
    rijen = ''.join(f'<tr><td style="padding:8px 10px 8px 0;border-top:1px solid #e4eaf0;color:{LEI};font-size:13px"><b>{e(f["title"])}</b>'
                    f'{"<br><span style=color:#6b7785;font-size:12px>" + e(f["note"]) + "</span>" if f.get("note") else ""}</td>'
                    f'<td style="padding:8px 0;border-top:1px solid #e4eaf0;color:{DONKER};font-size:13px;white-space:nowrap;text-align:right">'
                    f'{e(_lang(f["start"]))} t/m {e(_lang(f["end"]))}</td></tr>' for f in fasen)
    knop = (f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:20px 0 6px"><tr><td style="background:{KLEUR};border-radius:8px">'
            f'<a href="{e(url)}" style="display:inline-block;padding:13px 22px;color:#ffffff;font-size:15px;font-weight:bold;text-decoration:none">'
            f'Planning bekijken en akkoord geven</a></td></tr></table>'
            f'<p style="margin:0;color:#6b7785;font-size:12px">Werkt de knop niet? Antwoord dan op deze e-mail. Klopt er iets niet, dan kunt u via dezelfde knop een wijziging vragen.</p>')
    tel = str(j.get('servicedeskTel') or '')
    onder = (f'<p style="margin:22px 0 0;color:{LEI};font-size:14px;line-height:1.5">Met vriendelijke groet,<br><b>{e(door.get("name") or "")}</b><br>'
             f'{e(str(j.get("handelsnaam") or j.get("naam") or "Justdata"))}{"<br>" + e(door["mail"]) if door.get("mail") else ""}{"<br>" + e(tel) if tel else ""}</p>')
    titel = f'Planning {project.get("name") or ""}'
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(titel)}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:24px 12px"><table role="presentation" width="620" cellpadding="0" cellspacing="0" '
            f'style="max-width:620px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:{KLEUR};padding:18px 24px;color:#ffffff;font-size:20px;font-weight:bold">Justdata'
            f'<span style="float:right;font-size:12px;font-weight:normal;opacity:.85;padding-top:5px">{e(project.get("name") or "")}</span></td></tr>'
            f'<tr><td style="padding:24px"><h1 style="margin:0 0 14px;font-size:19px;color:{DONKER}">Planning voor uw akkoord{f" (versie {nr})" if nr > 1 else ""}</h1>'
            f'{alinea}{tijdlijn_html(fasen) or ("<table role=presentation width=100% cellpadding=0 cellspacing=0 style=margin-top:8px>" + rijen + "</table>")}{knop}{onder}</td></tr>'
            f'</table></td></tr></table></body></html>')


@api('pr.planning.versturen')
def pr_planning_versturen(c: Ctx, b: dict) -> dict:
    from . import h_todo as T
    from .h_projectklant import ADRES, _ik, _verstuur
    from .h_projectwerk import _lock, lees, wijzig
    _zet_auth(c)
    pid = int(b['projectId'])
    aan = [str(x).strip() for x in (b.get('to') or []) if ADRES.match(str(x).strip())]
    cc = [str(x).strip() for x in (b.get('cc') or []) if ADRES.match(str(x).strip())]
    if not aan:
        raise ApiFout('Kies minstens één ontvanger met een geldig e-mailadres.')
    fasen = []
    for f in b.get('phases') or []:
        start, eind = str(f.get('start') or '')[:10], str(f.get('end') or '')[:10]
        titel = str(f.get('title') or '').strip()[:200]
        if not titel:
            continue
        if not DATUM.match(start) or not DATUM.match(eind):
            raise ApiFout(f"Vul bij '{titel}' een begin- en einddatum in.")
        if eind < start:
            raise ApiFout(f"Bij '{titel}' ligt de einddatum voor de begindatum.")
        fasen.append({'id': f.get('id'), 'title': titel, 'start': start, 'end': eind, 'note': str(f.get('note') or '').strip()[:300]})
    if not fasen:
        raise ApiFout('Er staan geen fasen in de planning.')
    bericht = str(b.get('message') or '').strip()[:6000]
    door = _ik(c)
    if not door.get('mail'):
        raise ApiFout('Je e-mailadres is niet bekend (log opnieuw in).')
    d = API['pr.project'](c, {'id': pid})
    proj = {'name': d['project'].get('name') or '', 'company': d['project'].get('company') or ''}
    geheim = T._geheim(maken=True)
    with _lock:
        st = lees(pid, True)
        versies = (st.get('planning') or {}).get('versions') or []
        nr = len(versies) + 1
    r = T._post({'actie': 'pzet', 'pid': pid, 'nr': nr, 'inhoud': {'project': proj['name'], 'klant': proj['company'], 'fasen': fasen, 'bericht': bericht[:2000],
                                                                   'van': door.get('name') or '', 'mail': door.get('mail') or ''}})
    if not r.get('ok'):
        raise ApiFout('De planning kon niet klaargezet worden op de server van Justdata (akkoordpagina). Probeer het op kantoor of via de VPN opnieuw.'
                      + (f" ({r.get('fout')})" if r.get('fout') else ''))
    url = link(geheim, pid, nr)
    onderwerp = str(b.get('subject') or '').strip()[:240] or f"Planning {proj['name']}: graag uw akkoord"
    _verstuur(door['mail'], aan, onderwerp, _mail_html(proj, fasen, bericht or 'Hierbij de planning van het project. Wilt u deze bekijken en akkoord geven?', door, url, nr),
              cc, [])
    nu = datetime.now().strftime('%Y-%m-%d %H:%M')
    versie = {'nr': nr, 'at': nu, 'by': door.get('name') or door['mail'], 'from': door['mail'], 'to': aan, 'cc': cc, 'phases': fasen, 'message': bericht[:2000],
              'status': 'verstuurd', 'project': proj['name']}

    def vastleggen(st):
        pl = st.setdefault('planning', {})
        lijst = pl.setdefault('versions', [])
        for v in lijst:   # een oudere versie die nog openstaat vervalt
            if v.get('status') == 'verstuurd':
                v['status'] = 'vervangen'
        lijst.append(versie)
        st['comm'] = (st.get('comm') or []) + [{'at': nu, 'by': versie['by'], 'from': door['mail'], 'kind': 'planning', 'to': aan, 'cc': cc, 'subject': onderwerp,
                                                  'message': (bericht or '')[:4000] + '\n\n' + '\n'.join(f"- {f['title']}: {f['start']} t/m {f['end']}" for f in fasen),
                                                  'report': '', 'phaseId': None, 'planning': nr}]
        st['comm'] = st['comm'][-200:]
    try:
        wijzig(pid, vastleggen)
    except Exception as e:  # noqa: BLE001 - de mail is al weg: nooit een fout, anders krijgt de klant hem nog een keer
        log.info('Planning versie %s van project %s vastleggen: %s', nr, pid, str(e)[:160])
        c.L('FOUT: de planning is naar de klant gemaild, maar de app kon de versie niet vastleggen (SharePoint gaf geen antwoord). Stuur hem niet '
            'opnieuw; het antwoord van de klant komt dan ook niet in het project. Vraag de klant zo nodig per mail om akkoord.')
    try:
        API['pr.notitie'](c, {'projectId': pid, 'title': f'Planning versie {nr} voorgelegd aan de klant'[:250],
                              'text': f"Aan: {', '.join(aan)}\nVan: {door['mail']}\n\n" + '\n'.join(f"- {f['title']}: {f['start']} t/m {f['end']}" for f in fasen)})
    except Exception as e:  # noqa: BLE001
        log.info('Projectnotitie planning: %s', e)
    _itglue(pid)
    c.L(f"Planning versie {nr} van project {pid} voorgelegd aan {', '.join(aan)}.")
    return {'version': versie}


def _itglue(pid: int) -> None:
    try:
        from .h_documentatie import plan
        plan(pid, 'planning')
    except Exception:  # noqa: BLE001
        pass


def _fasen_bijwerken(pid: int, fasen: list[dict]) -> int:
    """Bij akkoord: fasedata in Autotask zoals voorgelegd (alleen waar ze afwijken)."""
    from . import h_autotask as A
    at = A._at()
    bestaand = {f['id']: f for f in at.query('Phases', [{'op': 'eq', 'field': 'projectID', 'value': pid}], ['id', 'startDate', 'dueDate'], 500)}
    n = 0
    for f in fasen:
        x = bestaand.get(f.get('id'))
        if not x:
            continue
        body = {'id': x['id']}
        if str(x.get('startDate') or '')[:10] != f['start']:
            body['startDate'] = f"{f['start']}T08:00:00Z"
        if str(x.get('dueDate') or '')[:10] != f['end']:
            body['dueDate'] = f"{f['end']}T17:00:00Z"
        if len(body) == 1:
            continue
        try:
            at.req('PATCH', f'Projects/{pid}/Phases', body)
        except ApiFout:
            at.req('PATCH', 'Phases', body)
        n += 1
    return n


def _mail_medewerker(v: dict, project: str, pid: int) -> None:
    from .h_mail import opmaak, verstuur
    if not v.get('from'):
        return
    akk = v['status'] == 'akkoord'
    tekst = (f"{v.get('name') or 'De klant'} heeft de planning van {project} (versie {v['nr']}) goedgekeurd." if akk else
             f"{v.get('name') or 'De klant'} vraagt een wijziging in de planning van {project} (versie {v['nr']}):\n\n{v.get('reply') or ''}")
    try:
        verstuur(v['from'], [v['from']], f"{'Akkoord' if akk else 'Wijziging gevraagd'}: planning {project}",
                 opmaak('Planning akkoord' if akk else 'Wijziging in de planning gevraagd', tekst, []))
    except Exception as e:  # noqa: BLE001
        log.info('Mail over planning-antwoord: %s', e)


def sync_klaar(force: bool = False) -> int:
    """Antwoorden van klanten ophalen en verwerken. Hooguit eens per 50 s (behalve force)."""
    from . import h_todo as T
    from .h_projectwerk import wijzig
    with _SYNC_LOCK:
        if not force and time.time() - _SYNC['t'] < 50:
            return 0
        _SYNC['t'] = time.time()
    if not T._geheim():
        return 0
    r = T._post({'actie': 'pklaar'})
    items = (r or {}).get('pklaar') or {}
    klaar = []
    for sleutel, a in items.items():
        try:
            pid, nr = (int(x) for x in str(sleutel).split('-', 1))
        except ValueError:
            continue

        def doe(st):   # met versiecontrole: halen twee pc's hetzelfde antwoord op, dan verwerkt er maar een het (geen dubbele notitie of mail)
            v = next((x for x in (st.get('planning') or {}).get('versions') or [] if int(x.get('nr') or 0) == nr), None)
            if not v or (v.get('status') in ('akkoord', 'wijziging') and v.get('answeredAt')):
                return None
            v['status'] = 'akkoord' if a.get('status') == 'akkoord' else 'wijziging'
            v['name'] = str(a.get('naam') or '')[:120]
            v['reply'] = str(a.get('tekst') or '')[:2000]
            v['answeredAt'] = datetime.fromtimestamp(int(a.get('at') or time.time())).strftime('%d-%m-%Y %H:%M')
            st['comm'] = ((st.get('comm') or []) + [{'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': v['name'] or 'klant', 'from': '', 'kind': 'planning-antwoord',
                                                      'to': [], 'cc': [], 'subject': f"Planning versie {nr}: {'akkoord' if v['status'] == 'akkoord' else 'wijziging gevraagd'}",
                                                      'message': v['reply'], 'report': '', 'phaseId': None, 'incoming': True}])[-200:]
            return v
        v = wijzig(pid, doe)
        if not v:
            klaar.append(sleutel)
            continue
        project = v.get('project') or ''
        try:
            from . import h_autotask as A
            at = A._at()
            project = project or ((at.req('GET', f'Projects/{pid}') or {}).get('item') or {}).get('projectName') or f'project {pid}'
            tekst = (f"Akkoord gegeven door {v['name']} op {v['answeredAt']} via de knop in de e-mail." if v['status'] == 'akkoord' else
                     f"Wijziging gevraagd door {v['name']} op {v['answeredAt']}:\n{v['reply']}")
            if v['status'] == 'akkoord':
                n = _fasen_bijwerken(pid, v.get('phases') or [])
                if n:
                    tekst += f'\nFasedata in Autotask bijgewerkt volgens de voorgelegde planning ({n} fase(n)).'
            from .h_projecten import _post_notitie
            _post_notitie(at, pid, f"Planning versie {nr}: {'akkoord van de klant' if v['status'] == 'akkoord' else 'wijziging gevraagd'}", tekst)
        except Exception as e:  # noqa: BLE001 - het antwoord is vastgelegd; Autotask is extra
            log.info('Planning-antwoord in Autotask (project %s): %s', pid, e)
        _mail_medewerker(v, project or v.get('project') or f'project {pid}', pid)
        _itglue(pid)
        log.info('Planning versie %s van project %s: %s', nr, pid, v['status'])
        klaar.append(sleutel)
    if klaar:
        T._post({'actie': 'pbevestigd', 'pids': klaar})
    return len(klaar)
