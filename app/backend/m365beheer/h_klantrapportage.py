"""Klantrapportages (Management > Klantrapportages, alleen directie): rapportages richting de klant, per onderdeel los te draaien en
te exporteren, samen te voegen tot bundels en automatisch per periode te mailen aan een contactpersoon van de klant.

Onderdelen (elk een eigen verzamelfunctie, fouten per onderdeel blijven binnen dat onderdeel):
- tickets:     Autotask-tickets en uren (h_klantrapport.ophalen + cijfers, vergeleken met de vorige periode)
- projecten:   Autotask-projecten van de klant: status, voortgang van de taken, uren in de periode
- apparaten:   Datto RMM-apparaten van de klant (site gekoppeld aan het Autotask-bedrijf of zelfde naam)
- backup:      back-upoverzicht (Datto/Unitrends) op klantnaam
- beveiliging: antivirus/EDR en patches (Datto RMM), Datto EDR-agents en meldingen, Dark Web ID-lekken, SIEM/SaaS Alerts, DMARC
- m365:        Microsoft 365-gebruikers en licenties (GDAP-tenant via de klantkoppeling)
- bullphish:   BullPhish ID (training en phishing)
- blokuren:    blokurencontract: ingekocht, gebruikt en over (h_blokuren.onderdeel, v2.173)

Periodes: maand (M-JJJJ-MM), kwartaal (K-JJJJ-n), halfjaar (H-JJJJ-n), jaar (J-JJJJ) en zelf gekozen (V-JJJJMMDD-JJJJMMDD, t/m).
Versturen (v2.173): automatisch (planning), los (mg.rp.los) of zelf gegeven (mg.rp.gegeven); alles komt in de verzendlijst van de klant
(h_tevredenheid). Wat voor een klant niet geldt of geen gegevens heeft, gaat niet mee.
Gedeeld (GEDEELD): 'rapport-bundels' {bundles: [...]} en 'rapport-planning' {plans: [...]}; altijd vers lezen vóór schrijven.
Planning: elke app met een Justdata-login kijkt elke 15 minuten of er een rapport verstuurd moet worden; per (plan, periode)
claimt één app het versturen (vers lezen, vastleggen, opnieuw lezen), dan PDF maken en mailen (h_mail, Mail.Send).
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import GEDEELD

log = logging.getLogger('m365beheer')

MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december']
KORT = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']

ONDERDELEN = [
    {'key': 'tickets', 'label': 'Tickets en servicedesk', 'desc': 'Vragen en meldingen, oplostijd, uren, wie u hielp.'},
    {'key': 'projecten', 'label': 'Projecten', 'desc': 'Lopende en afgeronde projecten, voortgang en uren.'},
    {'key': 'blokuren', 'label': 'Blokuren', 'desc': 'Ingekochte uren, gebruikte uren en wat er over is.'},
    {'key': 'apparaten', 'label': 'Apparaten (Datto RMM)', 'desc': 'Computers en servers in beheer, online, besturingssysteem.'},
    {'key': 'backup', 'label': 'Back-up', 'desc': 'Stand van de back-ups per systeem.'},
    {'key': 'beveiliging', 'label': 'Beveiliging en antivirus', 'desc': 'Antivirus/EDR, updates, meldingen, gelekte gegevens, e-mailbeveiliging.'},
    {'key': 'm365', 'label': 'Microsoft 365 gebruikers en licenties', 'desc': 'Licenties, gebruik en mogelijke besparing.'},
    {'key': 'bullphish', 'label': 'Security awareness (BullPhish ID)', 'desc': 'Training en phishingtests van medewerkers.'},
]
SLEUTELS = [o['key'] for o in ONDERDELEN]
SOORTEN = {'M': 'Maand', 'K': 'Kwartaal', 'H': 'Halfjaar', 'J': 'Jaar'}
STANDAARD_BUNDELS = [
    {'id': 'std-maand', 'name': 'Maandrapportage', 'parts': ['tickets', 'beveiliging', 'backup'], 'std': True},
    {'id': 'std-kwartaal', 'name': 'Kwartaalrapportage (compleet)', 'parts': list(SLEUTELS), 'std': True},
    {'id': 'std-blokuren', 'name': 'Blokurenrapportage', 'parts': ['tickets', 'projecten', 'blokuren'], 'std': True},
    {'id': 'std-security', 'name': 'Beveiligingsrapport', 'parts': ['beveiliging', 'apparaten', 'bullphish'], 'std': True},
]
_CACHE: dict = {}
_lk = threading.Lock()
VERS = 600


# ---------------------------------------------------------------- periodes
def _mnd(j: int, m: int) -> datetime:   # m mag buiten 1-12 vallen
    return datetime(j + (m - 1) // 12, (m - 1) % 12 + 1, 1)


def _bouw(soort: str, j: int, n: int) -> dict:
    if soort == 'M':
        van, aantal = _mnd(j, n), 1
        label, short, woord = f'{MAANDEN[n - 1]} {j}', f'{KORT[n - 1]} {j}', ('deze maand', 'de maand')
    elif soort == 'K':
        van, aantal = _mnd(j, 3 * n - 2), 3
        label, short, woord = f'{n}e kwartaal {j}', f'K{n} {j}', ('dit kwartaal', 'het kwartaal')
    elif soort == 'H':
        van, aantal = _mnd(j, 6 * n - 5), 6
        label, short, woord = f'{n}e halfjaar {j}', f'H{n} {j}', ('dit halfjaar', 'het halfjaar')
    else:
        van, aantal, n = _mnd(j, 1), 12, 1
        label, short, woord = f'jaar {j}', str(j), ('dit jaar', 'het jaar')
    tot = _mnd(van.year, van.month + aantal)
    maanden = [(_mnd(van.year, van.month + i)) for i in range(aantal)]
    lijst = [MAANDEN[d.month - 1] if aantal <= 6 else KORT[d.month - 1] for d in maanden]
    rng = label if aantal == 1 else f'{MAANDEN[van.month - 1]} t/m {MAANDEN[maanden[-1].month - 1]} {maanden[-1].year}'
    key = f'{soort}-{j}' if soort == 'J' else f'{soort}-{j}-{n:02d}' if soort == 'M' else f'{soort}-{j}-{n}'
    return {'key': key, 'kind': soort, 'kindLabel': SOORTEN[soort], 'year': j, 'n': n, 'label': label, 'short': short, 'range': rng,
            'months': lijst, 'van': van, 'tot': tot, 'dit': woord[0], 'het': woord[1]}


def _eigen(a: date, z: date) -> dict:
    """Zelf gekozen periode, beide dagen meegerekend. Maanden = de kalendermaanden die erin vallen."""
    if z < a:
        raise ApiFout('De einddatum ligt voor de begindatum.')
    if (z - a).days > 1100:
        raise ApiFout('Kies een periode van hoogstens drie jaar.')
    van, tot = datetime(a.year, a.month, a.day), datetime(z.year, z.month, z.day) + timedelta(days=1)
    maanden = [_mnd(a.year, a.month + i) for i in range((z.year - a.year) * 12 + z.month - a.month + 1)]
    lijst = [MAANDEN[d.month - 1] if len(maanden) <= 6 else f'{KORT[d.month - 1]} {d.year % 100}' if a.year != z.year else KORT[d.month - 1] for d in maanden]
    label = f"{a.day} {MAANDEN[a.month - 1]}{f' {a.year}' if a.year != z.year else ''} t/m {z.day} {MAANDEN[z.month - 1]} {z.year}"
    return {'key': f'V-{a:%Y%m%d}-{z:%Y%m%d}', 'kind': 'V', 'kindLabel': 'Eigen periode', 'year': a.year, 'n': 1, 'label': label, 'short': f'{a:%d-%m-%Y} t/m {z:%d-%m-%Y}',
            'range': label, 'months': lijst, 'van': van, 'tot': tot, 'dit': 'deze periode', 'het': 'de periode'}


def _vorige(p: dict) -> dict:
    s, j, n = p['kind'], p['year'], p['n']
    if s == 'V':   # even lang, direct ervoor
        z = p['van'].date() - timedelta(days=1)
        return _eigen(z - (p['tot'] - p['van']) + timedelta(days=1), z)
    if s == 'J':
        return _bouw('J', j - 1, 1)
    maxn = {'M': 12, 'K': 4, 'H': 2}[s]
    return _bouw(s, j - 1, maxn) if n == 1 else _bouw(s, j, n - 1)


def _huidig(soort: str, d: datetime | None = None) -> dict:
    d = d or datetime.now()
    n = {'M': d.month, 'K': (d.month - 1) // 3 + 1, 'H': (d.month - 1) // 6 + 1, 'J': 1}[soort]
    return _bouw(soort, d.year, n)


def periode(sleutel: str) -> dict:
    """Uit de sleutel; onbekend = het vorige (volledige) kwartaal. Met 'vorig' voor h_klantrapport.cijfers."""
    if str(sleutel or '').startswith('V'):
        m = re.fullmatch(r'V-(\d{8})-(\d{8})', str(sleutel))
        try:
            p = _eigen(*(datetime.strptime(x, '%Y%m%d').date() for x in m.groups()))
        except (AttributeError, ValueError):
            raise ApiFout('Kies een begindatum en een einddatum.') from None
        if p['van'] > datetime.now():
            raise ApiFout('Deze periode moet nog beginnen.')
        p['vorig'] = _vorige(p)
        return p
    m = re.fullmatch(r'([MKHJ])-(\d{4})(?:-(\d{1,2}))?', str(sleutel or ''))
    if m and (m[1] == 'J' or m[3]):
        n = int(m[3] or 1)
        if (m[1] == 'M' and 1 <= n <= 12) or (m[1] == 'K' and 1 <= n <= 4) or (m[1] == 'H' and 1 <= n <= 2) or m[1] == 'J':
            p = _bouw(m[1], int(m[2]), n)
        else:
            p = _vorige(_huidig('K'))
    else:
        p = _vorige(_huidig('K'))
    p['vorig'] = _vorige(p)
    return p


def _openbaar(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in ('van', 'tot', 'vorig')} | {'current': p['tot'] > datetime.now()}


def periodes() -> dict:
    uit = {}
    for s, n in (('M', 13), ('K', 8), ('H', 4), ('J', 3)):
        p, lijst = _huidig(s), []
        for _ in range(n):
            lijst.append(_openbaar(p))
            p = _vorige(p)
        uit[s] = lijst
    return uit


def laatst_afgerond(soort: str, d: datetime | None = None) -> dict:
    return _vorige(_huidig(soort, d))


# ---------------------------------------------------------------- hulpjes
def _zelfde(a: str, b: str) -> bool:
    from .h_klantrapport import _zelfde as z
    try:
        from .h_rmm import zelfde_naam
        return bool(a and b) and (z(a, b) or zelfde_naam(a, b))
    except Exception:  # noqa: BLE001
        return z(a, b)


def _nl(n, dec: int = 0) -> str:
    from .h_klantrapport import _nl as f
    return f(n, dec)


def _tijd(v) -> datetime | None:
    from .h_klantrapport import _tijd as f
    return f(v)


def _datum(v, tijd: bool = True) -> str:
    """ISO-tijd -> 'dd-mm-jjjj hh:mm' (lokale tijd); andere tekst blijft staan."""
    t = _tijd(v) if isinstance(v, str) and len(v) >= 10 and v[4:5] == '-' else None
    if not t:
        return str(v or '')
    t = t.astimezone()
    return t.strftime('%d-%m-%Y %H:%M' if tijd else '%d-%m-%Y')


def _pct(a, b) -> float | None:
    return round(a * 100 / b, 1) if b else None


def _bewaar(sleutel, fn, vers: bool = False):
    with _lk:
        item = _CACHE.get(sleutel)
    if item and not vers and time.time() - item[0] < VERS:
        return item[1]
    w = fn()
    with _lk:
        _CACHE[sleutel] = (time.time(), w)
    return w


def _ids(comp: int) -> list[int]:
    """Het bedrijf zelf, plus de onderliggende organisaties als die bij deze klant meetellen (h_tevredenheid.organisatie)."""
    try:
        from .h_tevredenheid import organisatie
        return organisatie(comp)['ids']
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage onderliggende organisaties: %s', str(e)[:160])
        return [int(comp)]


# ---------------------------------------------------------------- onderdelen
def _tickets(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    from . import h_klantrapport as KR
    ids = _ids(comp)
    raw = _bewaar(('raw', tuple(ids), p['key']), lambda: KR.ophalen(comp if len(ids) == 1 else ids, p['vorig']['van'], p['tot']), vers)
    d = KR.cijfers(raw, p)
    zinnen = KR.samenvatting({**d, 'extra': {}})
    vervang = [('In dit kwartaal', 'In ' + p['dit']), ('Dit kwartaal', p['dit'][0].upper() + p['dit'][1:]),
               ('het einde van het kwartaal', 'het einde van ' + p['het']), ('het kwartaal ervoor', p['het'] + ' ervoor')]
    for a, b in vervang:
        zinnen = [z.replace(a, b) for z in zinnen]
    d['summary'] = zinnen
    d['companyName'] = raw.get('name') or ''
    return d


def _projecten(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    from . import h_autotask as A
    from .h_klantrapport import _blokken, _iso, _utc

    ids_ = _ids(comp)

    def haal():
        at = A._at()
        pr = at.query('Projects', [{'op': 'eq', 'field': 'companyID', 'value': comp} if len(ids_) == 1 else {'op': 'in', 'field': 'companyID', 'value': ids_}],
                      ['id', 'projectName', 'projectNumber', 'status', 'startDateTime', 'endDateTime', 'completedDateTime', 'projectLeadResourceID',
                       'projectType', 'description'], 500)
        lab = {str(x['value']): x.get('label') or '' for x in at.picklists('Projects').get('status', [])}
        klaar_p = {str(v) for v in A._klaar(at, 'Projects')}
        klaar_t = {str(v) for v in A._klaar(at, 'Tasks')}
        ids = [x['id'] for x in pr]
        taken = []
        if ids:
            try:
                taken = _blokken(at, 'Tasks', 'projectID', ids, [], ['id', 'projectID', 'status', 'estimatedHours', 'endDateTime', 'title'])
            except ApiFout as e:
                log.info('Klantrapportage projecttaken: %s', e)
        uren = []
        tids = [t['id'] for t in taken]
        if tids:
            try:
                uren = _blokken(at, 'TimeEntries', 'taskID', tids, [{'op': 'gte', 'field': 'dateWorked', 'value': _iso(_utc(p['vorig']['van']))}],
                                ['id', 'taskID', 'dateWorked', 'hoursWorked'])
            except ApiFout as e:
                log.info('Klantrapportage projecturen: %s', e)
        leads = {x['projectLeadResourceID'] for x in pr if x.get('projectLeadResourceID')}
        namen = {}
        if leads:
            try:
                for r in at.query('Resources', [{'op': 'in', 'field': 'id', 'value': list(leads)}], ['id', 'firstName', 'lastName'], 200):
                    namen[r['id']] = f"{r.get('firstName') or ''} {r.get('lastName') or ''}".strip()
            except ApiFout:
                pass
        return {'projects': pr, 'tasks': taken, 'time': uren, 'labels': lab, 'doneP': list(klaar_p), 'doneT': list(klaar_t), 'leads': namen}

    raw = _bewaar(('proj', tuple(ids_), p['vorig']['van']), haal, vers)
    van, tot, nu = _utc(p['van']), _utc(p['tot']), datetime.now(timezone.utc)
    taak_proj = {t['id']: t['projectID'] for t in raw['tasks']}
    in_p = [x for x in raw['time'] if (d := _tijd(x.get('dateWorked'))) and van <= d < tot]
    uren_p: dict = {}
    for x in in_p:
        pid = taak_proj.get(x.get('taskID'))
        uren_p[pid] = uren_p.get(pid, 0) + float(x.get('hoursWorked') or 0)
    lijst = []
    for x in raw['projects']:
        if re.search(r'template', str(x.get('projectName') or ''), re.I):
            continue
        start, eind, af = _tijd(x.get('startDateTime')), _tijd(x.get('endDateTime')), _tijd(x.get('completedDateTime'))
        klaar = str(x.get('status')) in raw['doneP']
        if start and start >= tot:
            continue
        if klaar and (af or eind) and (af or eind) < van and not uren_p.get(x['id']):
            continue   # al eerder afgerond en niets in deze periode
        tk = [t for t in raw['tasks'] if t['projectID'] == x['id']]
        af_t = sum(1 for t in tk if str(t.get('status')) in raw['doneT'])
        afgerond_in = klaar and (af or eind) and van <= (af or eind) < tot
        lijst.append({'id': x['id'], 'name': x.get('projectName') or '', 'number': x.get('projectNumber') or '', 'status': raw['labels'].get(str(x.get('status')), ''),
                      'done': klaar, 'doneInPeriod': bool(afgerond_in), 'start': start.astimezone().strftime('%d-%m-%Y') if start else '',
                      'end': eind.astimezone().strftime('%d-%m-%Y') if eind else '', 'late': bool(not klaar and eind and eind < nu),
                      'lead': raw['leads'].get(x.get('projectLeadResourceID'), ''), 'tasks': len(tk), 'tasksDone': af_t,
                      'progress': round(af_t * 100 / len(tk)) if tk else (100 if klaar else 0), 'hours': round(uren_p.get(x['id'], 0), 1),
                      'estimate': round(sum(float(t.get('estimatedHours') or 0) for t in tk), 1)})
    lijst.sort(key=lambda r: (r['done'], -r['hours'], r['name'].lower()))
    k = {'active': sum(1 for r in lijst if not r['done']), 'completed': sum(1 for r in lijst if r['doneInPeriod']), 'hours': round(sum(r['hours'] for r in lijst), 1),
         'late': sum(1 for r in lijst if r['late']), 'tasksDone': sum(r['tasksDone'] for r in lijst if not r['done'] or r['doneInPeriod'])}
    z = []
    if not lijst:
        z.append(f"In {p['dit']} liepen er geen projecten voor u.")
    else:
        if k['active']:
            z.append(f"Er {'loopt' if k['active'] == 1 else 'lopen'} {_nl(k['active'])} {'project' if k['active'] == 1 else 'projecten'} voor u.")
        if k['completed']:
            z.append(f"In {p['dit']} {'is' if k['completed'] == 1 else 'zijn'} {_nl(k['completed'])} {'project' if k['completed'] == 1 else 'projecten'} afgerond.")
        if k['hours']:
            z.append(f"Wij hebben {_nl(k['hours'], 1 if k['hours'] % 1 else 0)} uur aan uw projecten gewerkt.")
    return {'kpi': k, 'projects': lijst, 'summary': z}


def _datto_klant(comp: int, naam: str) -> list[dict]:
    from .h_apparatenrapport import _datto
    alle = _bewaar(('datto',), _datto)
    return [d for d in alle if d['org'] == f'c{comp}' or (not d['org'].startswith('c') and _zelfde(d['orgName'], naam))]


def _apparaten(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    from .h_rmm import _sleutels
    if not _sleutels():
        return {'none': 'Datto RMM is niet gekoppeld.'}
    dev = _datto_klant(comp, naam)
    if not dev:
        return {'none': 'Er zijn bij deze klant geen apparaten in Datto RMM gevonden (site niet gekoppeld aan het Autotask-bedrijf?).'}
    nu = datetime.now()

    def dagen(d):
        try:
            return (nu - datetime.strptime(str(d['last'])[:10], '%Y-%m-%d')).days
        except ValueError:
            try:
                return (nu - datetime.strptime(str(d['last'])[:10], '%d-%m-%Y')).days
            except ValueError:
                return None
    srv = [d for d in dev if re.search(r'server', str(d.get('os') or ''), re.I)]
    os_tel: dict = {}
    for d in dev:
        o = str(d.get('os') or 'Onbekend')
        o = re.sub(r'\s*\(.*$', '', o)
        o = ('Windows 11' if 'windows 11' in o.lower() else 'Windows 10' if 'windows 10' in o.lower() else
             re.sub(r'^(Microsoft\s+)?(Windows Server \d{4}).*$', r'\2', o) if 'server' in o.lower() else
             'macOS' if re.search(r'mac|os x', o, re.I) else o[:30])
        os_tel[o] = os_tel.get(o, 0) + 1
    oud = [d for d in dev if (x := dagen(d)) is not None and x > 30]
    lijst = sorted(({'name': d['name'], 'user': d.get('user') or '', 'os': d.get('os') or '', 'online': bool(d.get('online')), 'last': d.get('last') or '',
                     'av': d['av'], 'patch': d['patchState'], 'reboot': bool(d.get('reboot'))} for d in dev), key=lambda r: r['name'].lower())
    k = {'total': len(dev), 'servers': len(srv), 'workstations': len(dev) - len(srv), 'online': sum(1 for d in dev if d.get('online')),
         'stale': len(oud), 'reboot': sum(1 for d in dev if d.get('reboot')),
         'win10': sum(1 for d in dev if 'windows 10' in str(d.get('os') or '').lower())}
    z = [f"Wij beheren {_nl(k['total'])} {'apparaat' if k['total'] == 1 else 'apparaten'} voor u: {_nl(k['workstations'])} "
         f"{'werkplek' if k['workstations'] == 1 else 'werkplekken'} en {_nl(k['servers'])} {'server' if k['servers'] == 1 else 'servers'}."]
    if k['stale']:
        z.append(f"{_nl(k['stale'])} {'apparaat is' if k['stale'] == 1 else 'apparaten zijn'} al meer dan 30 dagen niet online geweest. Zijn die nog in gebruik?")
    if k['win10']:
        z.append(f"Op {_nl(k['win10'])} {'apparaat' if k['win10'] == 1 else 'apparaten'} draait nog Windows 10. Microsoft ondersteunt dat niet meer; wij adviseren te vervangen of bij te werken.")
    return {'kpi': k, 'os': sorted(({'label': a, 'count': b} for a, b in os_tel.items()), key=lambda x: -x['count']), 'devices': lijst, 'summary': z}


def _backup(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    bk = API['bk.overzicht'](c, {})
    if not bk.get('configured'):
        return {'none': 'Back-up is niet gekoppeld.'}
    k = next((k for k in bk.get('customers') or [] if _zelfde(k['name'], naam)), None)
    if not k:
        return {'none': 'Voor deze klant is geen back-up gevonden in de gekoppelde back-upomgevingen.'}
    n = k['counts']
    beoordeeld = n.get('ok', 0) + n.get('warn', 0) + n.get('err', 0)
    items = [{'name': it['name'], 'source': it.get('source') or '', 'status': it['status'], 'last': _datum(it.get('lastText') or it.get('last') or '')} for it in k['items']]
    kp = {'status': k['status'], 'ok': n.get('ok', 0), 'warn': n.get('warn', 0), 'err': n.get('err', 0), 'total': len(items),
          'pct': _pct(n.get('ok', 0), beoordeeld), 'sources': k.get('sources') or []}
    z = [f"Wij maken back-ups van {_nl(kp['total'])} {'systeem' if kp['total'] == 1 else 'systemen'} voor u."]
    if kp['pct'] is not None:
        z.append(f"Op dit moment {'is' if kp['ok'] == 1 else 'zijn'} {_nl(kp['ok'])} van de {_nl(beoordeeld)} back-ups in orde ({_nl(kp['pct'], 0)}%).")
    if kp['err'] or kp['warn']:
        z.append('Waar een back-up niet goed ging, onderzoeken wij de oorzaak en lossen wij het op.')
    return {'kpi': kp, 'items': items[:60], 'summary': z, 'note': 'Stand op het moment van opmaken van dit rapport.'}


def _beveiliging(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    uit: dict = {'parts': [], 'summary': []}
    van, tot = p['van'], p['tot']
    z = uit['summary']
    # 1. antivirus en updates uit Datto RMM
    try:
        from .h_rmm import _sleutels
        dev = _datto_klant(comp, naam) if _sleutels() else []
        if dev:
            av = {k: sum(1 for d in dev if d['av'] == k) for k in ('datto', 'ander', 'verouderd', 'geen')}
            pt = {k: sum(1 for d in dev if d['patchState'] == k) for k in ('ok', 'achter', 'geen', 'onbekend')}
            uit['av'] = {'total': len(dev), **av, 'protectedPct': _pct(av['datto'] + av['ander'], len(dev)),
                         'unprotected': [d['name'] for d in dev if d['av'] in ('geen', 'verouderd')][:30]}
            uit['patch'] = {'total': len(dev), **pt, 'okPct': _pct(pt['ok'], len(dev) - pt['onbekend']),
                            'behind': [d['name'] for d in dev if d['patchState'] == 'achter'][:30]}
            uit['parts'].append('av')
            z.append(f"{_nl(av['datto'] + av['ander'])} van de {_nl(len(dev))} {'apparaat' if len(dev) == 1 else 'apparaten'} {'is' if av['datto'] + av['ander'] == 1 else 'zijn'} beschermd met antivirus."
                     + (f" Op {_nl(av['geen'] + av['verouderd'])} ontbreekt bescherming of is die verouderd; dat pakken wij op." if av['geen'] + av['verouderd'] else ''))
            if pt['ok'] + pt['achter']:
                z.append(f"{_nl(pt['ok'])} {'apparaat is' if pt['ok'] == 1 else 'apparaten zijn'} helemaal bijgewerkt met de laatste updates"
                         + (f", {_nl(pt['achter'])} {'loopt' if pt['achter'] == 1 else 'lopen'} nog achter." if pt['achter'] else '.'))
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage antivirus: %s', str(e)[:200])
    # 2. Datto EDR
    try:
        r = API['edr.apparaten'](c, {})
        if r.get('configured'):
            namen = {d['name'].lower() for d in _datto_klant(comp, naam)} if uit.get('av') else set()
            mijn = [d for d in r['devices'] if _zelfde(str(d.get('klant') or ''), naam) or str(d.get('hostname') or '').split('.')[0].lower() in namen]
            if mijn:
                uit['edr'] = {'devices': len(mijn), 'withAlerts': sum(1 for d in mijn if d.get('open')), 'openAlerts': sum(int(d.get('open') or 0) for d in mijn),
                              'isolated': sum(1 for d in mijn if d.get('isolated'))}
                uit['parts'].append('edr')
                z.append(f"{_nl(len(mijn))} {'apparaat wordt' if len(mijn) == 1 else 'apparaten worden'} dag en nacht bewaakt met Datto EDR (detectie en respons)."
                         + (f" Er {'staat' if uit['edr']['openAlerts'] == 1 else 'staan'} nog {_nl(uit['edr']['openAlerts'])} {'melding' if uit['edr']['openAlerts'] == 1 else 'meldingen'} open die wij onderzoeken." if uit['edr']['openAlerts'] else ''))
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage EDR: %s', str(e)[:200])
    # 3. SIEM / SaaS Alerts (max. 30 dagen terug beschikbaar)
    try:
        grens = datetime.now() - timedelta(days=30)
        if tot > grens:
            r = API['siem.meldingen'](c, {'days': 30, 'low': True})
            if r.get('configured'):
                ev = [e for e in r['events'] if (str(e.get('companyId')) == str(comp) or _zelfde(str(e.get('customer') or ''), naam))
                      and (t := _tijd(e.get('time'))) and van <= t.astimezone().replace(tzinfo=None) < tot]
                from .h_siem import uitleg
                soorten: dict = {}
                for e in ev:   # soort in gewone taal (zelfde uitleg als in het SIEM-scherm), niet de technische code
                    s = uitleg(e.get('type') or '', e.get('desc') or '').get('title') or 'Overige melding'
                    soorten[s] = soorten.get(s, 0) + 1
                uit['siem'] = {'total': len(ev), 'critical': sum(1 for e in ev if e['severity'] == 'critical'), 'medium': sum(1 for e in ev if e['severity'] == 'medium'),
                               'low': sum(1 for e in ev if e['severity'] == 'low'), 'handled': sum(1 for e in ev if e.get('handled') or e.get('suppressed')),
                               'types': sorted(({'label': a, 'count': b} for a, b in soorten.items()), key=lambda x: -x['count'])[:8],
                               'partial': van < grens}
                uit['parts'].append('siem')
                if ev:
                    z.append(f"Onze beveiligingsbewaking zag {_nl(len(ev))} {'gebeurtenis' if len(ev) == 1 else 'gebeurtenissen'} rond uw accounts en systemen"
                             + (f", waarvan {_nl(uit['siem']['critical'])} belangrijk." if uit['siem']['critical'] else '.') + ' Elke melding is door ons beoordeeld.')
                else:
                    z.append('Onze beveiligingsbewaking zag geen verdachte gebeurtenissen rond uw accounts.')
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage SIEM: %s', str(e)[:200])
    # 4. Dark Web ID
    try:
        dagen = max(7, min(3650, (datetime.now() - van).days + 2))
        r = API['dw.lijst'](c, {'days': dagen})
        lk = [e for e in r.get('leaks') or [] if str(e.get('companyId')) == str(comp)]
        in_p = [e for e in lk if e.get('created') and van.strftime('%Y-%m-%d') <= str(e['created'])[:10] < tot.strftime('%Y-%m-%d')]
        uit['darkweb'] = {'found': len(in_p), 'high': sum(1 for e in in_p if e['risk'] == 'hoog'), 'people': len({e['email'] for e in in_p if e.get('email')}),
                          'handled': sum(1 for e in in_p if not e['open']), 'open': sum(1 for e in lk if e['open'])}
        uit['parts'].append('darkweb')
        if in_p:
            z.append(f"Op het dark web {'is' if len(in_p) == 1 else 'zijn'} {_nl(len(in_p))} {'gelekt gegeven' if len(in_p) == 1 else 'gelekte gegevens'} van uw organisatie gevonden"
                     f" ({_nl(uit['darkweb']['people'])} {'persoon' if uit['darkweb']['people'] == 1 else 'personen'}). Wij hebben de betrokken medewerkers geïnformeerd en waar nodig het wachtwoord laten wijzigen.")
        else:
            z.append('Er zijn geen nieuwe gelekte gegevens van uw organisatie op het dark web gevonden.')
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage Dark Web ID: %s', str(e)[:200])
    # 5. e-mailbeveiliging (DMARC)
    try:
        em = API['dm.overzicht'](c, {'days': 30 if p['kind'] == 'M' else 90})
        o = next((o for o in em.get('orgs') or [] if _zelfde(o['name'], naam)), None) if em.get('configured') else None
        if o:
            uit['email'] = {'status': o['status'], 'volume': o.get('volume') or 0, 'passed': o.get('passed') or 0, 'failed': o.get('failed') or 0,
                            'pct': o.get('compliance'), 'domains': [{'domain': d['domain'], 'policy': d['policy'], 'status': d['status']} for d in o['domains']]}
            uit['parts'].append('email')
            if uit['email']['pct'] is not None:
                z.append(f"{_nl(uit['email']['pct'], 0)} van de 100 e-mails die namens uw domein zijn verstuurd, waren echt van u en goed beveiligd (DMARC).")
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage e-mail: %s', str(e)[:200])
    if not uit['parts']:
        return {'none': 'Er zijn geen beveiligingsgegevens van deze klant gevonden (antivirus, EDR, SIEM, Dark Web ID, DMARC).'}
    return uit


def _m365(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    from . import h_autotask as A
    tids = [tid for tid, v in (A._klanten() or {}).items() if isinstance(v, dict) and v.get('companyId') is not None and int(v['companyId']) == int(comp)]
    k = None
    try:
        adm = API['adm.status'](c, {})
        k = next((k for k in adm.get('klanten') or [] if k.get('ok') and (k['id'] in tids or _zelfde(k.get('name') or '', naam))), None)
    except Exception as e:  # noqa: BLE001
        log.info('Klantrapportage licentieoverzicht: %s', str(e)[:200])
    if not k and tids:
        try:
            from .h_administratie import klant_overzicht
            k = _bewaar(('m365', tids[0]), lambda: klant_overzicht(c.staat.auth, tids[0], naam), vers)
        except Exception as e:  # noqa: BLE001
            log.info('Klantrapportage Microsoft 365: %s', str(e)[:200])
            return {'none': f'Microsoft 365 van deze klant kon niet worden gelezen ({str(e)[:120]}).'}
    if not k:
        return {'none': 'Deze klant is niet gekoppeld aan een Microsoft 365-omgeving.'}
    skus = [x for x in k.get('skus') or [] if x.get('paid')]
    gebruikers: dict = {}
    for x in skus:
        for u in x.get('users') or []:
            gebruikers[u.get('upn') or u.get('name')] = u.get('use')
    tel = {s: sum(1 for v in gebruikers.values() if v == s) for s in ('actief', 'nieuw', 'inactief', 'ongebruikt', 'uit')}
    kp = {'bought': k.get('bought') or 0, 'assigned': k.get('assigned') or 0, 'free': k.get('free') or 0, 'saving': k.get('saving') or 0,
          'users': len(gebruikers), **tel, 'renew': k.get('renew') or ''}
    lijst = [{'name': x['name'], 'bought': x['bought'], 'assigned': x['assigned'], 'free': x['free'], 'unused': (x.get('ongebruikt') or 0) + (x.get('uit') or 0),
              'renew': _datum(x.get('renew') or '', False)} for x in skus]
    z = [f"Uw organisatie heeft {_nl(kp['bought'])} betaalde Microsoft 365-{'licentie' if kp['bought'] == 1 else 'licenties'}, waarvan er {_nl(kp['assigned'])} in gebruik zijn."]
    if kp['users']:
        z.append(f"Van de {_nl(kp['users'])} gebruikers met een licentie {'was' if tel['actief'] == 1 else 'waren'} {_nl(tel['actief'] + tel['nieuw'])} de afgelopen 30 dagen actief.")
    if kp['saving']:
        z.append(f"Mogelijk kunnen er {_nl(kp['saving'])} licenties af (niet toegewezen, uitgeschakelde of al lang niet gebruikte accounts). Wij bespreken dat graag met u.")
    return {'kpi': kp, 'skus': lijst, 'summary': z, 'note': 'Stand op het moment van opmaken van dit rapport.'}


def _bullphish(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    r = API['bp.overzicht'](c, {})
    k = next((x for x in r.get('customers') or [] if (x.get('companyId') is not None and str(x['companyId']) == str(comp))), None) \
        or next((x for x in r.get('customers') or [] if _zelfde(x.get('name') or '', naam)), None)
    if not k:
        return {'none': 'Voor deze klant zijn geen BullPhish ID-gegevens gevonden.'}
    d = API['bp.klant'](c, {'key': k['key']})
    kp = {x: d.get(x) for x in ('users', 'trainingUsers', 'anyCompleted', 'fullyTrained', 'neverStarted', 'completionRate', 'participation',
                                'phishSent', 'phishClicked', 'phishSubmitted', 'clickRate', 'riskUsers', 'lastTraining', 'lastPhishing', 'period')}
    trend = [{'label': str(h.get('received') or '')[:10], 'completionRate': h.get('completionRate'), 'clickRate': h.get('clickRate')} for h in d.get('history') or []]
    z = []
    if kp.get('users'):
        z.append(f"{_nl(kp['users'])} medewerkers doen mee aan de security awareness-training.")
    if kp.get('completionRate') is not None:
        z.append(f"{_nl(kp['completionRate'], 0)}% van de trainingen is afgerond.")
    if kp.get('phishSent'):
        z.append(f"Er zijn {_nl(kp['phishSent'])} nep-phishingmails verstuurd als oefening; {_nl(kp.get('phishClicked') or 0)} keer werd er op een link geklikt"
                 + (f" en {_nl(kp['phishSubmitted'])} keer gegevens ingevuld." if kp.get('phishSubmitted') else '.'))
    if kp.get('riskUsers'):
        z.append(f"{_nl(kp['riskUsers'])} {'medewerker verdient' if kp['riskUsers'] == 1 else 'medewerkers verdienen'} extra aandacht; wij helpen graag met een vervolgtraining.")
    return {'kpi': kp, 'trend': trend, 'summary': z, 'note': (f"Laatste rapport: {kp['period']}" if kp.get('period') else '')}


def _blokuren(c: Ctx, comp: int, naam: str, p: dict, vers: bool) -> dict:
    from .h_blokuren import onderdeel
    ids = _ids(comp)
    return _bewaar(('blok', tuple(ids), p['key']), lambda: onderdeel(comp, ids, p), vers)


VERZAMEL = {'tickets': _tickets, 'projecten': _projecten, 'blokuren': _blokuren, 'apparaten': _apparaten, 'backup': _backup, 'beveiliging': _beveiliging, 'm365': _m365, 'bullphish': _bullphish}


def _bedrijfsnaam(comp: int) -> str:
    from . import h_autotask as A
    try:
        for v in (A._klanten() or {}).values():
            if isinstance(v, dict) and v.get('companyId') is not None and int(v['companyId']) == comp and v.get('name'):
                return v['name']
        r = A._at().query('Companies', [{'op': 'eq', 'field': 'id', 'value': comp}], ['id', 'companyName'], 1)
        return (r[0].get('companyName') if r else '') or f'Bedrijf {comp}'
    except Exception:  # noqa: BLE001
        return f'Bedrijf {comp}'


def rapport(c: Ctx, comp: int, sleutel: str, delen: list[str], vers: bool = False, naam: str = '') -> dict:
    p = periode(sleutel)
    delen = [d for d in SLEUTELS if d in (delen or SLEUTELS)]
    naam = naam or _bewaar(('naam', comp), lambda: _bedrijfsnaam(comp))
    begin = time.time()

    def een(k):
        try:
            return k, VERZAMEL[k](c, comp, naam, p, vers)
        except ApiFout as e:
            return k, {'none': str(e)[:300], 'error': True}
        except Exception as e:  # noqa: BLE001
            log.exception('Klantrapportage %s', k)
            return k, {'none': f'Dit onderdeel kon niet worden opgehaald ({str(e)[:150]}).', 'error': True}
    from .clients import achtergrond_fn
    with ThreadPoolExecutor(max_workers=4) as ex:
        uit = dict(ex.map(achtergrond_fn(een) if c.naam.endswith('.auto') else een, delen))
    log.info('Klantrapportage %s %s (%s): %.1f s', naam, p['key'], ','.join(delen), time.time() - begin)
    t = uit.get('tickets') or {}
    if t.get('companyName'):
        naam = t['companyName']
    return {'company': {'id': comp, 'name': naam}, 'period': _openbaar(p), 'prev': _openbaar(p['vorig']), 'parts': uit, 'order': delen,
            'labels': {o['key']: o['label'] for o in ONDERDELEN}, 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}


# ---------------------------------------------------------------- gedeelde opslag
def _lees(titel: str, vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(titel, 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _met_standaard(lijst) -> list[dict]:
    """De voorbeeldbundels altijd zoals ze nu zijn (ook als de lijst is bewaard voordat er een onderdeel bij kwam), dan de eigen bundels."""
    return [dict(b) for b in STANDAARD_BUNDELS] + [b for b in (lijst if isinstance(lijst, list) else []) if not b.get('std')]


def _zet_bundels(fn) -> list[dict]:
    """fn(lijst) -> nieuwe lijst; met versiecontrole, zodat een collega die tegelijk opslaat niets kwijtraakt."""
    from .h_afwijkingen import muteer

    def doe(d):
        d['bundles'] = fn(_met_standaard(d.get('bundles')))
        return d['bundles']
    with _lk:
        return muteer('rapport-bundels', doe)


def _zet_plannen(fn) -> list[dict]:
    from .h_afwijkingen import muteer

    def doe(d):
        d['plans'] = fn(d.get('plans') or [])
        return d['plans']
    with _lk:
        return muteer('rapport-planning', doe)


def bundels(vers: bool = False) -> list[dict]:
    return _met_standaard(_lees('rapport-bundels', vers).get('bundles'))


def plannen(vers: bool = False) -> list[dict]:
    return _lees('rapport-planning', vers).get('plans') or []


def _wie(c: Ctx) -> str:
    b = getattr(c.staat, 'beheerder', None) or {}
    return b.get('name') or b.get('mail') or ''


# ---------------------------------------------------------------- API
@api('mg.rp.opties')
def mg_rp_opties(c: Ctx, b: dict) -> dict:
    from .h_klantrapport import mg_kwartalen
    from . import h_mail as M
    try:
        k = mg_kwartalen(c, {'q': b.get('q') or ''})
    except ApiFout as e:   # storing is iets anders dan niet gekoppeld
        k = {'configured': False, 'companies': [], 'error': str(e)}
    pl = plannen()
    for x in pl:
        x['next'] = _volgende(x)
    return {'configured': k.get('configured', False), 'error': k.get('error', ''), 'companies': k.get('companies') or [], 'periods': periodes(), 'kinds': SOORTEN,
            'parts': ONDERDELEN, 'bundles': bundels(), 'plans': pl, 'sender': M.instellingen().get('klantCc') or '', 'me': M.afzender(c.staat)}


@api('mg.rp.data')
def mg_rp_data(c: Ctx, b: dict) -> dict:
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies eerst een klant.')
    return rapport(c, int(b['companyId']), str(b.get('period') or ''), list(b.get('parts') or SLEUTELS), bool(b.get('fresh')), str(b.get('company') or ''))


def _titel(soort: str) -> str:
    return f'{SOORTEN[soort]}rapportage' if soort in SOORTEN else 'Rapportage'


def _leeg(k: str, x: dict) -> bool:
    return not x.get('error') and (bool(x.get('none')) or (k == 'projecten' and not x.get('projects')))


def _bestandsnaam(d: dict, titel: str) -> str:
    naam = re.sub(r'[^\w\- ]+', '', d['company']['name']).strip().replace(' ', '-')[:60] or 'Klant'
    t = re.sub(r'[^\w\- ]+', '', titel).strip().replace(' ', '-')[:40] or 'Rapportage'
    return f"{t}-{naam}-{d['period']['short'].replace(' ', '-')}"


def maak(c: Ctx, comp: int, sleutel: str, delen: list[str], titel: str = '', naam: str = '', door: str = '', mail: bool = False) -> tuple[dict, bytes, str]:
    from .h_klantrapportage_pdf import maak_pdf
    d = rapport(c, comp, sleutel, delen, naam=naam)
    titel = titel or (d['labels'][delen[0]] if len(delen) == 1 else _titel(d['period']['kind']))
    d['title'] = titel
    if mail:   # alleen wat er voor deze klant is; een storing blijft erin staan, zodat die niet stil verdwijnt
        weg = [k for k in d['order'] if _leeg(k, d['parts'][k])]
        d['order'] = [k for k in d['order'] if k not in weg]
        d['skipped'] = [{'label': d['labels'][k], 'why': d['parts'].pop(k).get('none') or 'In deze periode is er niets te melden.'} for k in weg]
        if not [k for k in d['order'] if not d['parts'][k].get('error')]:
            raise ApiFout('Er is niets verstuurd. ' + ('De gegevens zijn nu niet op te halen. Probeer het later opnieuw.' if d['order'] else 'Voor deze klant zijn er in deze periode geen gegevens bij deze onderdelen.'))
    for k, x in d['parts'].items() if mail else ():   # de klant krijgt geen technische foutmelding te lezen; de collega wel
        if x.get('error'):
            c.L(f"FOUT: {d['labels'][k]} kon niet worden opgehaald en ontbreekt in het rapport: {x['none']}")
            x['none'] = 'Over dit onderdeel zijn op dit moment geen gegevens beschikbaar.'
    return d, maak_pdf(d, door), _bestandsnaam(d, titel)


@api('mg.rp.pdf')
def mg_rp_pdf(c: Ctx, b: dict) -> dict:
    from pathlib import Path
    from .h_rapport import _openen
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies eerst een klant.')
    delen = list(b.get('parts') or SLEUTELS)
    d, pdf, basis = maak(c, int(b['companyId']), str(b.get('period') or ''), delen, str(b.get('title') or ''), str(b.get('company') or ''), _wie(c))
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    pad, n = map_ / f'{basis}.pdf', 2
    while pad.exists():
        pad, n = map_ / f'{basis}-{n}.pdf', n + 1
    pad.write_bytes(pdf)
    c.L(f'Klantrapportage opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad), 'name': pad.name}


@api('mg.rp.bundel.opslaan')
def mg_rp_bundel_opslaan(c: Ctx, b: dict) -> dict:
    naam = str(b.get('name') or '').strip()[:80]
    delen = [d for d in SLEUTELS if d in (b.get('parts') or [])]
    if not naam or not delen:
        raise ApiFout('Geef de bundel een naam en kies minstens één onderdeel.')
    bid = str(b.get('id') or '') or 'b' + uuid.uuid4().hex[:10]
    item = {'id': bid, 'name': naam, 'parts': delen, 'intro': str(b.get('intro') or '').strip()[:1500], 'by': _wie(c), 'at': datetime.now().strftime('%d-%m-%Y')}
    return {'bundles': _zet_bundels(lambda alle: [x for x in alle if x['id'] != bid] + [item]), 'id': bid}


@api('mg.rp.bundel.weg')
def mg_rp_bundel_weg(c: Ctx, b: dict) -> dict:
    if any(p.get('bundleId') == str(b.get('id')) for p in plannen(True)):
        raise ApiFout('Deze bundel wordt gebruikt in een geplande rapportage; pas die eerst aan.')
    return {'bundles': _zet_bundels(lambda alle: [x for x in alle if x['id'] != str(b.get('id'))])}


def _volgende(pl: dict) -> str:
    """Wanneer dit plan de volgende keer verstuurt (tekst)."""
    if not pl.get('active', True):
        return 'gepauzeerd'
    p = laatst_afgerond(pl['kind'])
    if pl.get('lastPeriod') == p['key']:
        p = _huidig(pl['kind'])
    moment = p['tot'] + timedelta(days=int(pl.get('day') or 1) - 1, hours=8)
    return f"{moment.strftime('%d-%m-%Y')} (over {p['label']})"


@api('mg.rp.plan.opslaan')
def mg_rp_plan_opslaan(c: Ctx, b: dict) -> dict:
    from .h_mail import ADRES, afzender
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies een klant.')
    soort = str(b.get('kind') or 'M')
    if soort not in SOORTEN:
        raise ApiFout('Kies hoe vaak (maand, kwartaal, halfjaar of jaar).')
    aan = [a.strip().lower() for a in re.split(r'[;,\s]+', str(b.get('to') or '')) if a.strip()]
    cc = [a.strip().lower() for a in re.split(r'[;,\s]+', str(b.get('cc') or '')) if a.strip()]
    if not aan or any(not ADRES.match(a) for a in aan + cc):
        raise ApiFout('Vul een geldig e-mailadres van de contactpersoon in.')
    delen = [d for d in SLEUTELS if d in (b.get('parts') or [])]
    if not b.get('bundleId') and not delen:
        raise ApiFout('Kies een bundel of minstens één onderdeel.')
    pid = str(b.get('id') or '') or 'p' + uuid.uuid4().hex[:10]

    def doe(alle):
        oud = next((x for x in alle if x['id'] == pid), {})
        item = {**oud, 'id': pid, 'companyId': int(b['companyId']), 'company': str(b.get('company') or '')[:120], 'kind': soort,
                'day': max(1, min(int(b.get('day') or 1), 28)), 'bundleId': str(b.get('bundleId') or ''), 'parts': delen,
                'title': str(b.get('title') or '').strip()[:80], 'contactId': b.get('contactId'), 'contactName': str(b.get('contactName') or '')[:120],
                'to': aan, 'cc': cc, 'message': str(b.get('message') or '').strip()[:2000], 'active': b.get('active', True) is not False,
                'sender': str(b.get('sender') or 'servicedesk'), 'from': oud.get('from') or afzender(c.staat),
                'by': oud.get('by') or _wie(c), 'changed': datetime.now().strftime('%d-%m-%Y %H:%M')}
        if not oud:   # nieuw plan: de al afgeronde periode niet alsnog versturen (daarvoor is 'Nu versturen')
            item['lastPeriod'] = laatst_afgerond(soort)['key']
            item['created'] = datetime.now().strftime('%d-%m-%Y %H:%M')
        elif oud.get('kind') != soort:
            item['lastPeriod'] = laatst_afgerond(soort)['key']
        return [x for x in alle if x['id'] != pid] + [item]
    alle = [dict(x) for x in _zet_plannen(doe)]
    for x in alle:
        x['next'] = _volgende(x)
    return {'plans': alle, 'id': pid}


@api('mg.rp.plan.weg')
def mg_rp_plan_weg(c: Ctx, b: dict) -> dict:
    alle = [dict(x) for x in _zet_plannen(lambda alle: [x for x in alle if x['id'] != str(b.get('id'))])]
    for x in alle:
        x['next'] = _volgende(x)
    return {'plans': alle}


@api('mg.rp.plan.nu')
def mg_rp_plan_nu(c: Ctx, b: dict) -> dict:
    """{id, test, period}: nu versturen (de laatst afgeronde periode, of de gekozen), of als proef naar jezelf."""
    from . import h_mail as M
    pl = next((x for x in plannen(True) if x['id'] == str(b.get('id'))), None)
    if not pl:
        raise ApiFout('Deze planning bestaat niet meer.')
    p = periode(str(b.get('period') or '')) if b.get('period') else laatst_afgerond(pl['kind'])
    test = bool(b.get('test'))
    ik = M.afzender(c.staat)
    if test and not ik:
        raise ApiFout('Je e-mailadres is onbekend; log opnieuw in.')
    r = versturen(c, pl, p['key'], [ik] if test else None, test)
    if not test:
        try:
            _resultaat(pl['id'], p['key'], r)
        except ApiFout as e:   # de mail is al weg: geen fout, anders krijgt de klant hem nog een keer
            log.info('Klantrapportage %s verstuurd, vastleggen lukte niet: %s', pl['id'], str(e)[:160])
            c.L('FOUT: het rapport is verstuurd, maar de app kon dat niet vastleggen. Stuur het niet opnieuw.')
    return {**r, 'to': [ik] if test else pl['to']}


def _adressen(v) -> list[str]:
    from .h_mail import ADRES
    r = [a.strip().lower() for a in re.split(r'[;,\s]+', ', '.join(v) if isinstance(v, list) else str(v or '')) if a.strip()]
    fout = next((a for a in r if not ADRES.match(a)), None)
    if fout:
        raise ApiFout(f'{fout} is geen geldig e-mailadres.')
    return r


@api('mg.rp.los')
def mg_rp_los(c: Ctx, b: dict) -> dict:
    """{companyId, company, period, parts|bundleId, title, to, cc, contactName, message, sender, test}: één keer versturen, over elke periode."""
    from . import h_mail as M
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies eerst een klant.')
    p, test, ik = periode(str(b.get('period') or '')), bool(b.get('test')), M.afzender(c.staat)
    aan = [ik] if test else _adressen(b.get('to'))
    if not aan or not aan[0]:
        raise ApiFout('Je e-mailadres is onbekend; log opnieuw in.' if test else 'Vul een e-mailadres van de contactpersoon in.')
    pl = {'companyId': int(b['companyId']), 'company': str(b.get('company') or '')[:120], 'parts': [d for d in SLEUTELS if d in (b.get('parts') or [])], 'bundleId': str(b.get('bundleId') or ''),
          'title': str(b.get('title') or '').strip()[:80], 'contactName': str(b.get('contactName') or '')[:120], 'to': aan, 'cc': _adressen(b.get('cc')),
          'message': str(b.get('message') or '').strip()[:2000], 'sender': str(b.get('sender') or 'servicedesk'), 'from': ik, 'by': _wie(c)}
    return {**versturen(c, pl, p['key'], aan, test), 'to': aan}


@api('mg.rp.gegeven')
def mg_rp_gegeven(c: Ctx, b: dict) -> dict:
    """{companyId, company, period, parts, note}: rapport zelf gegeven of besproken (bijv. in een gesprek): alleen in de verzendlijst zetten."""
    from .h_tevredenheid import verstuurd
    delen = [d for d in SLEUTELS if d in (b.get('parts') or [])]
    if b.get('companyId') in (None, '') or not delen:
        raise ApiFout('Kies een klant en minstens één onderdeel.')
    p = periode(str(b.get('period') or ''))
    verstuurd(int(b['companyId']), str(b.get('company') or ''), p, delen, str(b.get('note') or '').strip()[:200] or 'Zelf gegeven of besproken', [], _wie(c), 'zelf')
    c.L(f"Rapport over {p['label']} genoteerd als gegeven.")
    return {'ok': True}


@api('mg.rp.mailvoorbeeld')
def mg_rp_mailvoorbeeld(c: Ctx, b: dict) -> dict:
    """HTML van de e-mail zoals de klant hem krijgt (zonder gegevens op te halen)."""
    pl = {'company': str(b.get('company') or 'Voorbeeld B.V.'), 'contactName': str(b.get('contactName') or ''), 'message': str(b.get('message') or ''),
          'title': str(b.get('title') or ''), 'kind': str(b.get('kind') or 'M')}
    if b.get('period'):   # los versturen: geen vaste frequentie
        p, pl['kind'] = periode(str(b['period'])), ''
    elif pl['kind'] not in SOORTEN:
        raise ApiFout('Kies hoe vaak (maand, kwartaal, halfjaar of jaar).')
    else:
        p = laatst_afgerond(pl['kind'])
    titel = pl['title'] or _titel(pl['kind'])
    delen = [o['label'] for o in ONDERDELEN if o['key'] in (b.get('parts') or [])] or ['(onderdelen van de bundel)']
    return {'html': mail_html(pl, p, titel, delen, ['Hier komen de belangrijkste punten uit het rapport.'], _wie(c)),
            'subject': f"{titel} {p['label']} - {pl['company']}"}   # zelfde onderwerp als bij versturen


# ---------------------------------------------------------------- e-mail
FREQ = {'M': 'elke maand', 'K': 'elk kwartaal', 'H': 'elk halfjaar', 'J': 'elk jaar'}


def mail_html(pl: dict, p: dict, titel: str, delen: list[str], punten: list[str], door: str) -> str:
    import html as H
    from .h_mail import KLEUR, LEI
    e = H.escape
    voornaam = (str(pl.get('contactName') or '').split() or [''])[0]
    aanhef = f'Beste {voornaam},' if voornaam else 'Beste relatie,'
    tekst = pl.get('message') or (f"Hierbij ontvangt u de {titel.lower()} van Justdata over {p['label']}. In de bijlage leest u wat wij in deze periode "
                                  'voor uw organisatie hebben gedaan en hoe uw IT-omgeving ervoor staat.')
    lijst = ''.join(f'<tr><td style="padding:4px 10px 4px 0;vertical-align:top;color:{KLEUR};font-size:14px">&#10003;</td>'
                    f'<td style="padding:4px 0;color:{LEI};font-size:14px;line-height:1.5">{e(x)}</td></tr>' for x in punten[:6])
    inhoud = ', '.join(delen)
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(titel)}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:28px 12px"><table role="presentation" width="600" cellpadding="0" cellspacing="0" '
            f'style="max-width:600px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:#003f6b;padding:22px 28px"><div style="color:#ffffff;font-size:20px;font-weight:bold;letter-spacing:.3px">Justdata</div>'
            f'<div style="color:#9fd6f2;font-size:13px;margin-top:2px">{e(titel)} &middot; {e(p["label"])}</div></td></tr>'
            f'<tr><td style="height:4px;background:{KLEUR};line-height:4px;font-size:0">&nbsp;</td></tr>'
            f'<tr><td style="padding:28px">'
            f'<p style="margin:0 0 14px;color:{LEI};font-size:15px">{e(aanhef)}</p>'
            f'<p style="margin:0 0 18px;color:{LEI};font-size:15px;line-height:1.6">{"<br>".join(e(x) for x in tekst.splitlines())}</p>'
            + (f'<p style="margin:0 0 8px;color:#003f6b;font-size:15px;font-weight:bold">In het kort</p><table role="presentation" cellpadding="0" cellspacing="0">{lijst}</table>' if lijst else '')
            + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:22px 0 0;background:#f2f6f9;border-radius:8px">'
            f'<tr><td style="padding:14px 16px;color:{LEI};font-size:13px;line-height:1.6"><b>Bijlage:</b> {e(titel)} {e(pl["company"])} ({e(p["label"])}, PDF)<br>'
            f'<b>Onderdelen:</b> {e(inhoud)}</td></tr></table>'
            f'<p style="margin:22px 0 0;color:{LEI};font-size:15px;line-height:1.6">Heeft u vragen over dit rapport of wilt u iets bespreken? '
            f'Beantwoord deze e-mail, dan nemen wij contact met u op.</p>'
            f'<p style="margin:18px 0 0;color:{LEI};font-size:15px">Met vriendelijke groet,<br><b>{e(door or "Team Justdata")}</b><br>Justdata</p>'
            f'</td></tr><tr><td style="padding:14px 28px;background:#f7f9fb;color:#8a97a5;font-size:11px;line-height:1.5">'
            + (f'Dit rapport wordt automatisch {e(FREQ[pl["kind"]])} verstuurd. Wilt u het niet meer ontvangen of naar iemand anders laten sturen? Laat het ons weten.'
               if pl.get('kind') in FREQ else 'Justdata - Full service ICT-beheer')
            + '</td></tr>'
            f'</table></td></tr></table></body></html>')


def versturen(c: Ctx, pl: dict, sleutel: str, aan: list[str] | None = None, test: bool = False) -> dict:
    from . import h_mail as M
    delen = pl.get('parts') or []
    titel = pl.get('title') or ''
    if pl.get('bundleId'):
        bu = next((x for x in bundels(True) if x['id'] == pl['bundleId']), None)
        if bu:
            delen, titel = bu['parts'], titel or bu['name']
            if bu.get('intro') and not pl.get('message'):
                pl = {**pl, 'message': bu['intro']}
    if not delen:
        raise ApiFout('Kies minstens één onderdeel (of de bundel is verwijderd).')
    from .h_tevredenheid import verstuurd as vastleggen, zonder_uitgezet
    delen = zonder_uitgezet(int(pl['companyId']), delen)
    inst = M.instellingen()
    van = (inst.get('klantCc') if pl.get('sender', 'servicedesk') == 'servicedesk' else '') or pl.get('from') or M.afzender(c.staat)
    door = pl.get('by') or 'Team Justdata'
    d, pdf, basis = maak(c, int(pl['companyId']), sleutel, delen, titel, pl.get('company') or '', door, True)
    titel = d['title']
    punten = []
    for k in d['order']:
        z = (d['parts'].get(k) or {}).get('summary') or []
        if z:
            punten.append(z[0])
    p = periode(sleutel)
    html_ = mail_html({**pl, 'company': d['company']['name']}, p, titel, [d['labels'][k] for k in d['order']], punten, door)
    onderwerp = f"{'[PROEF] ' if test else ''}{titel} {p['label']} - {d['company']['name']}"
    if len(pdf) > 2_800_000:
        raise ApiFout('Het rapport is te groot om te mailen (meer dan 2,8 MB). Kies minder onderdelen.')
    M.verstuur(van, aan or pl['to'], onderwerp, html_, cc=[] if test else (pl.get('cc') or []),   # geen kopie naar de servicedesk (Autotask maakt er anders een ticket van)
               antwoord=inst.get('klantCc') or '', bijlagen=[{'name': f'{basis}.pdf', 'type': 'application/pdf', 'data': base64.b64encode(pdf).decode()}])
    log.info('Klantrapportage verstuurd: %s %s naar %d ontvanger(s)%s', d['company']['name'], sleutel, len(aan or pl['to']), ' (proef)' if test else '')
    if not test:
        try:   # de mail is weg: vastleggen mag het versturen niet laten mislukken
            vastleggen(int(pl['companyId']), d['company']['name'], p, [k for k in d['order'] if not d['parts'][k].get('error')], titel, aan or pl['to'], door, 'auto' if pl.get('id') else 'los')
        except ApiFout as e:
            log.info('Klantrapportage niet in de verzendlijst gezet: %s', str(e)[:160])
            c.L('FOUT: het rapport is verstuurd, maar staat niet in de verzendlijst van de klant. Stuur het niet opnieuw; zet het daar zelf bij met Zelf gegeven.')
    return {'sent': True, 'period': p['label'], 'subject': onderwerp, 'size': len(pdf), 'parts': [d['labels'][k] for k in d['order']], 'skipped': d.get('skipped') or []}


def _resultaat(pid: str, sleutel: str, r: dict | None, fout: str = '') -> None:
    def doe(alle):
        for x in alle:
            if x['id'] == pid:
                if fout:
                    x['lastError'] = f"{datetime.now().strftime('%d-%m-%Y %H:%M')}: {fout[:300]}"
                    x['tries'] = int(x.get('tries') or 0) + 1
                    if x['tries'] < 3:   # nog een keer proberen (bij de volgende ronde)
                        x['lastPeriod'] = x.get('prevPeriod') or ''
                else:
                    x.update(lastPeriod=sleutel, lastSent=datetime.now().strftime('%d-%m-%Y %H:%M'), lastSentPeriod=(r or {}).get('period', ''), lastError='', tries=0)
                    x.setdefault('history', [])
                    x['history'] = ([{'at': x['lastSent'], 'period': x['lastSentPeriod'], 'to': x['to']}] + x['history'])[:12]
        return alle
    _zet_plannen(doe)


# ---------------------------------------------------------------- planner
_PLANNER = {'gestart': False, 'staat': None}
ELKE = 900


def start(staat) -> None:
    _PLANNER['staat'] = staat
    with _lk:
        if _PLANNER['gestart']:
            return
        _PLANNER['gestart'] = True
    threading.Thread(target=_lus, daemon=True, name='klantrapportage').start()


def _lus() -> None:
    time.sleep(90)
    while True:
        try:
            controleer()
            from .rechten import is_directie
            if _PLANNER['staat'] and is_directie(_PLANNER['staat']):   # metingen van verbeterplannen
                from . import h_tevredenheid
                h_tevredenheid.controleer(_PLANNER['staat'])
        except Exception as e:  # noqa: BLE001
            log.info('Klantrapportage planner: %s', e)
        time.sleep(ELKE)


def _te_versturen(pl: dict, nu: datetime) -> dict | None:
    if not pl.get('active', True) or pl.get('kind') not in SOORTEN:
        return None
    p = laatst_afgerond(pl['kind'], nu)
    if pl.get('lastPeriod') == p['key']:
        return None
    if nu < p['tot'] + timedelta(days=int(pl.get('day') or 1) - 1, hours=8):
        return None
    return p


def controleer() -> int:
    from .rechten import is_justdata
    staat = _PLANNER['staat']
    if not staat or not is_justdata(staat):
        return 0
    nu = datetime.now()
    klaar = [(pl, p) for pl in plannen() if (p := _te_versturen(pl, nu))]
    n = 0
    for pl, p in klaar:
        mijn: dict = {}
        claim = f"{nu.strftime('%d-%m-%Y %H:%M')} {uuid.uuid4().hex[:6]}"   # eigen merk: twee pc's in dezelfde minuut gaven dezelfde claim

        def claimen(alle, pl=pl, p=p, mijn=mijn, claim=claim):   # vers, met versiecontrole: een andere app ziet dan dat deze periode al wordt verstuurd
            mijn.clear()
            x = next((x for x in alle if x['id'] == pl['id']), None)
            if x and _te_versturen(x, nu):
                x['prevPeriod'], x['lastPeriod'], x['claim'] = x.get('lastPeriod') or '', p['key'], claim
                mijn.update(x)
            return alle
        _zet_plannen(claimen)
        if not mijn:
            continue
        x = mijn
        time.sleep(3)
        if next((y for y in plannen(True) if y['id'] == pl['id']), {}).get('claim') != x['claim']:
            continue
        try:
            r = versturen(Ctx(staat, 'mg.rp.auto'), x, p['key'])
        except Exception as e:  # noqa: BLE001
            log.info('Klantrapportage automatisch versturen (%s): %s', x.get('company'), e)
            _resultaat(x['id'], p['key'], None, str(e))
            continue
        n += 1
        try:   # los van het versturen: mislukt alleen dit, dan mag de mail niet nog een keer
            _resultaat(x['id'], p['key'], r)
        except ApiFout as e:
            log.info('Klantrapportage %s verstuurd, vastleggen lukte niet: %s', x['id'], str(e)[:160])
    return n
