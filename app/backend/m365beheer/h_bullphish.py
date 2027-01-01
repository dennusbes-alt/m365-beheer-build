"""BullPhish ID (v2.98): security awareness training en phishingsimulaties per klant inzien (Bewaking > BullPhish ID).

BullPhish ID heeft geen API. Wel automatische rapporten (BullPhish: Reporting > Automate Report > User report, CSV, per
organisatie, wekelijks/maandelijks) per e-mail. Keuze Justdata: die rapporten gaan naar een vaste mailbox van Justdata; de app
leest ze zelf in met het app-token (toepassingsrecht Mail.Read, Instellingen > E-mail > Nu inrichten) en toont per klant:
- training: hoeveel gebruikers (die het product hebben = in het rapport staan) de trainingen echt volgen en afronden, per cursus;
- phishing: per simulatie verzonden, geopend, geklikt, gegevens ingevuld; gebruikers met risico (klikken/invullen);
- verloop over de rapporten heen; export als PDF in de huisstijl (om aan de klant te geven) en CSV.
Gebruikersrapport (CSV): Name, Email, Position, per campagne een kolom (kop: kit/cursus, campagnenaam, datum) met de status
(phishing: Sent, Email Opened, Clicked Link, Submitted Data; training: Sent, Opened Email, Opened Training, Completed / Failed),
'-' = geen doelwit, eventueel Completion Rate. Kolomsoort uit de sectiekop, anders uit de waarden, anders uit de kop.
Klant = meest voorkomende e-maildomein in het rapport, gekoppeld aan de Microsoft 365-klant op domein (handmatig: 'bullphish').
Alleen lezen; niets wordt in BullPhish gewijzigd.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import logging
import re
import threading
import time
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder, is_directie

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
_BERICHT: dict = {}    # bericht-id -> geparste rapporten (verandert nooit)
_lock = threading.Lock()
ADRES = re.compile(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$', re.I)

PHISH = [('submitted', 'Gegevens ingevuld', ('submitted',)), ('clicked', 'Geklikt', ('clicked',)), ('reported', 'Gemeld', ('reported',)),
         ('opened', 'Mail geopend', ('email opened', 'opened')), ('sent', 'Verzonden', ('sent', 'delivered'))]
TRAIN = [('failed', 'Niet geslaagd', ('failed',)), ('completed', 'Voltooid', ('completed', 'passed')), ('started', 'Gestart', ('opened training', 'started', 'in progress')),
         ('opened', 'Mail geopend', ('opened email', 'email opened')), ('sent', 'Niet begonnen', ('sent', 'not started', 'no action'))]
PHISH_NL = {k: l for k, l, _ in PHISH}
TRAIN_NL = {k: l for k, l, _ in TRAIN}


def _instellingen(vers: bool = False) -> dict:
    w = GEDEELD.lees_raw('bullphish', 0 if vers else 300)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'mailbox': str(d.get('mailbox') or ''), 'map': d.get('map') or {}, 'days': int(d.get('days') or 180)}


def _bewaar(d: dict) -> None:
    GEDEELD.schrijf_raw('bullphish', json.dumps(d))


def _vers() -> dict:
    """De instellingen om te wijzigen. Beschadigd = niets wijzigen (anders vallen de klantkoppelingen weg)."""
    try:
        d = json.loads(GEDEELD.lees_raw('bullphish', 0) or '{}')
        if isinstance(d, dict):
            return d
    except ValueError:
        pass
    raise ApiFout('De BullPhish-instellingen in de gedeelde opslag zijn beschadigd en kunnen niet gelezen worden. Er is niets gewijzigd.')


# ---------------------------------------------------------------- CSV lezen
NIET = re.compile(r"\b(?:not|no|never|did not|didn't|has not|hasn't)\s+(?:yet\s+)?(?:been\s+)?(?:(?:data|email|e-mail|mail|link|links|training)\s+)?[a-z]+")


def _status(waarde: str, soort: str) -> str:
    w = waarde.strip().lower()
    if not w or w in ('-', 'n/a', 'na'):
        return ''
    # Ontkenningen eerst: 'Not Completed' is niet voltooid en 'Not Started' is niet gestart
    ontkend = ' '.join(NIET.findall(w))
    w = re.sub(r'\b(?:incomplete|unopened|unread)\b', ' ', NIET.sub(' ', w))
    if soort == 'training':
        if 'pass' in ontkend:
            return 'failed'
        if ('complet' in ontkend or 'finish' in ontkend or 'incomplete' in waarde.lower()) and not any(x in w for x in ('failed', 'completed', 'passed')):
            return 'started'   # wel toegewezen, niet voltooid
    for k, _, woorden in (PHISH if soort == 'phishing' else TRAIN):
        if any(x in w for x in woorden):
            return k
    return 'sent'


def _soort_kolom(kop: str, waarden: list[str], sectie: str) -> str:
    if sectie:
        return sectie
    w = ' '.join(waarden).lower()
    if 'training' in w or 'course' in w or 'completed' in w or 'failed' in w or 'opened email' in w:
        return 'training'
    if 'clicked' in w or 'submitted' in w or 'email opened' in w or 'reported' in w:
        return 'phishing'
    return 'training' if re.search(r'train|course|cursus|module|awareness', kop, re.I) else 'phishing'


MAANDEN = r'(January|February|March|April|May|June|July|August|September|October|November|December)'


def _campagne(kop: str) -> dict:
    regels = [r.strip() for r in kop.splitlines() if r.strip()]
    m = re.search(MAANDEN + r'\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})', kop)
    if len(regels) > 1 or m:   # BullPhish-export: 'Naam campagne' + nieuwe regel + 'August 9th, 2026 at 9:00 AM CEST'
        datum = ''
        if m:
            try:
                datum = datetime.strptime(f'{m.group(1)} {m.group(2)} {m.group(3)}', '%B %d %Y').strftime('%Y-%m-%d')
            except ValueError:
                datum = ''
        naam = regels[0] if len(regels) > 1 else re.sub(MAANDEN + r'.*$', '', kop).strip(' -|,;')
        return {'name': (naam or kop)[:160], 'date': datum}
    m = re.search(r'(\d{4}-\d{2}-\d{2})|(\d{1,2}/\d{1,2}/\d{4})', kop)
    datum = ''
    if m:
        try:
            datum = m.group(1) or datetime.strptime(m.group(2), '%m/%d/%Y').strftime('%Y-%m-%d')
        except ValueError:
            datum = ''
    naam = re.sub(r'[\s(\[-]*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})[\d: APMapm]*[)\]]?', '', kop).strip(' -|,;') or kop
    return {'name': naam[:160], 'date': datum}


def lees_csv(tekst: str, soort: str = '') -> list[dict]:
    """Secties [{kind?, header, rows}] uit een gebruikersrapport (een of twee tabellen: phishing en/of training). soort: uit de
    bestandsnaam (BullPhish-export '..._Training.csv' / '..._Phishing.csv')."""
    tekst = tekst.lstrip('\ufeff')
    try:
        dialect = csv.Sniffer().sniff(tekst[:4000], delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    secties, huidig, sectie = [], None, soort if soort in ('training', 'phishing') else ''
    for rij in csv.reader(io.StringIO(tekst), dialect):
        cellen = [c.strip() for c in rij]
        if not any(cellen):
            continue
        laag = [c.lower() for c in cellen]
        if 'email' in laag and any(c in ('name', 'naam', 'full name', 'first name') for c in laag):
            huidig = {'kind': sectie, 'header': cellen, 'rows': []}
            secties.append(huidig)
            continue
        if len([c for c in cellen if c]) == 1 and len(cellen[0]) < 80 and not ADRES.match(cellen[0]):
            t = cellen[0].lower()
            sectie = 'phishing' if 'phish' in t else 'training' if ('train' in t or 'course' in t) else sectie
            continue
        if huidig is not None:
            huidig['rows'].append(cellen)
    return secties


def rapport(secties: list[dict]) -> dict:
    """Een gebruikersrapport -> gebruikers, trainingscampagnes en phishingcampagnes met tellingen."""
    gebruikers: dict = {}
    training, phishing = [], []
    for s in secties:
        h = [c.lower() for c in s['header']]
        i_mail = h.index('email')
        i_naam = next((i for i, c in enumerate(h) if c in ('name', 'naam', 'full name')), None)
        i_voor = h.index('first name') if 'first name' in h else None
        i_achter = h.index('last name') if 'last name' in h else None
        i_fn = next((i for i, c in enumerate(h) if c in ('position', 'job title', 'title', 'functie')), None)
        vast = {i for i in (i_mail, i_naam, i_voor, i_achter, i_fn) if i is not None}
        for j, kop in enumerate(s['header']):
            if j in vast or not kop or re.search(r'completion rate|group|department|phone|^id$', kop, re.I):
                continue
            waarden = [r[j] if j < len(r) else '' for r in s['rows']]
            soort = _soort_kolom(kop, waarden, s['kind'])
            camp = {**_campagne(kop), 'kind': soort, 'counts': Counter(), 'targets': 0}
            for r, w in zip(s['rows'], waarden):
                mail = (r[i_mail] if i_mail < len(r) else '').strip().lower()
                if not ADRES.match(mail):
                    continue
                naam = (r[i_naam] if i_naam is not None and i_naam < len(r) else
                        ' '.join(r[i] for i in (i_voor, i_achter) if i is not None and i < len(r))).strip()
                g = gebruikers.setdefault(mail, {'email': mail, 'name': naam or mail, 'position': (r[i_fn] if i_fn is not None and i_fn < len(r) else '').strip(),
                                                 'training': {}, 'phishing': {}})
                st = _status(w, soort)
                if not st:
                    continue
                camp['targets'] += 1
                camp['counts'][st] += 1
                g[soort][camp['name'] + '|' + camp['date']] = st
            if camp['targets']:
                (training if soort == 'training' else phishing).append(camp)
    for c_ in training:
        n = c_['counts']
        c_.update({'completed': n['completed'], 'failed': n['failed'], 'started': n['started'], 'notStarted': n['sent'] + n['opened'],
                   'rate': round(n['completed'] * 100 / c_['targets']) if c_['targets'] else 0})
    for c_ in phishing:
        n = c_['counts']
        geopend = n['opened'] + n['clicked'] + n['submitted']
        c_.update({'sent': c_['targets'], 'opened': geopend, 'clicked': n['clicked'] + n['submitted'], 'submitted': n['submitted'], 'reported': n['reported'],
                   'clickRate': round((n['clicked'] + n['submitted']) * 100 / c_['targets']) if c_['targets'] else 0,
                   'submitRate': round(n['submitted'] * 100 / c_['targets']) if c_['targets'] else 0})
    for camp in training + phishing:
        camp['counts'] = dict(camp['counts'])
    lijst = []
    for g in gebruikers.values():
        tr = list(g['training'].values())
        ph = list(g['phishing'].values())
        g['trAssigned'], g['trCompleted'], g['trFailed'] = len(tr), tr.count('completed'), tr.count('failed')
        g['trStarted'] = tr.count('started')
        g['trRate'] = round(g['trCompleted'] * 100 / len(tr)) if tr else None
        g['phTargeted'], g['phClicked'], g['phSubmitted'] = len(ph), sum(1 for x in ph if x in ('clicked', 'submitted')), ph.count('submitted')
        g['phReported'] = ph.count('reported')
        g['risk'] = 'hoog' if g['phSubmitted'] or g['phClicked'] >= 2 else 'middel' if g['phClicked'] or (tr and g['trCompleted'] == 0) else 'laag'
        lijst.append(g)
    lijst.sort(key=lambda g: ({'hoog': 0, 'middel': 1, 'laag': 2}[g['risk']], g['name'].lower()))
    met_tr = [g for g in lijst if g['trAssigned']]
    ph_doel = sum(c_['sent'] for c_ in phishing)
    totaal = {'users': len(lijst), 'trainingUsers': len(met_tr), 'fullyTrained': sum(1 for g in met_tr if g['trCompleted'] == g['trAssigned']),
              'anyCompleted': sum(1 for g in met_tr if g['trCompleted']), 'neverStarted': sum(1 for g in met_tr if not g['trCompleted'] and not g['trStarted']),
              'assignments': sum(g['trAssigned'] for g in met_tr), 'completedAssignments': sum(g['trCompleted'] for g in met_tr),
              'phishSent': ph_doel, 'phishClicked': sum(c_['clicked'] for c_ in phishing), 'phishSubmitted': sum(c_['submitted'] for c_ in phishing),
              'phishReported': sum(c_['reported'] for c_ in phishing), 'riskUsers': sum(1 for g in lijst if g['risk'] == 'hoog')}
    totaal['completionRate'] = round(totaal['completedAssignments'] * 100 / totaal['assignments']) if totaal['assignments'] else None
    totaal['participation'] = round(totaal['anyCompleted'] * 100 / totaal['trainingUsers']) if totaal['trainingUsers'] else None
    totaal['clickRate'] = round(totaal['phishClicked'] * 100 / ph_doel) if ph_doel else None
    totaal['submitRate'] = round(totaal['phishSubmitted'] * 100 / ph_doel) if ph_doel else None
    # (bijna) iedereen klikt op elke simulatie: vrijwel zeker een linkscanner (bijv. Defender Safe Links) en geen mensen
    totaal['scannerSuspect'] = bool(ph_doel >= 10 and totaal['phishClicked'] * 100 >= 90 * ph_doel)
    for c_ in phishing:
        c_['scannerSuspect'] = c_['sent'] >= 5 and c_['clickRate'] >= 90
    for g in lijst:
        g['camps'] = {'training': g.pop('training'), 'phishing': g.pop('phishing')}   # per ontvanger de status per campagne (campagneplanning)
    training.sort(key=lambda x: x['date'], reverse=True)
    phishing.sort(key=lambda x: x['date'], reverse=True)
    return {'users': lijst, 'training': training, 'phishing': phishing, 'totals': totaal}


# ---------------------------------------------------------------- mailbox lezen
def _graph(pad: str) -> dict:
    from .h_servicecall import _graph as g
    try:
        return g('GET', pad)
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout('De app mag de BullPhish-mailbox nog niet lezen: de directie geeft het recht Mail.Read via Instellingen > '
                          'E-mail > Nu inrichten (of Instellingen > BullPhish ID > Rechten bijwerken).') from None
        if e.status == 404:
            raise ApiFout('De BullPhish-mailbox is niet gevonden. Controleer het adres onder Instellingen > Dark Web ID en BullPhish ID.') from None
        raise


def _bijlagen(mbx: str, mid: str) -> list[tuple[str, str]]:
    uit = []
    for a in _graph(f'/users/{quote(mbx)}/messages/{mid}/attachments').get('value') or []:
        naam = str(a.get('name') or '')
        data = base64.b64decode(a.get('contentBytes') or '') if a.get('contentBytes') else b''
        if naam.lower().endswith('.csv'):
            uit.append((naam, data.decode('utf-8-sig', 'replace')))
        elif naam.lower().endswith('.zip') and data:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    uit += [(n, z.read(n).decode('utf-8-sig', 'replace')) for n in z.namelist() if n.lower().endswith('.csv')]
            except zipfile.BadZipFile:
                pass
    return uit


def _org_uit_tekst(onderwerp: str, bestand: str) -> str:
    for t in (onderwerp, re.sub(r'[_]+', ' ', bestand.rsplit('.', 1)[0])):
        m = re.search(r'(?:for|voor|organi[sz]ation|org)\s*[:\-]?\s*(.+?)(?:\s*[-|(]\s*(?:weekly|monthly|quarterly|user|report).*)?$', t, re.I)
        if m and 2 < len(m.group(1).strip()) < 80:
            return m.group(1).strip()
    return ''


def _berichten(mbx: str, dagen: int) -> list[dict]:
    van = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT%H:%M:%SZ')
    pad = (f"/users/{quote(mbx)}/messages?$filter=receivedDateTime ge {van} and hasAttachments eq true"
           '&$orderby=receivedDateTime desc&$select=id,subject,receivedDateTime,from&$top=100')
    uit = []
    while pad and len(uit) < 600:
        r = _graph(pad)
        uit += r.get('value') or []
        nxt = r.get('@odata.nextLink') or ''
        pad = nxt.replace('https://graph.microsoft.com/v1.0', '') if nxt else ''
    return uit


def _rapporten(vers: bool = False) -> list[dict]:
    """Alle gebruikersrapporten: ingelezen exports en de mailbox (nieuwste eerst). Is de mailbox niet te lezen, dan wat er wel is;
    de reden staat in _CACHE['mailfout'] (getoond in het scherm) en wordt na een minuut opnieuw geprobeerd."""
    inst = _instellingen()
    item = _CACHE.get('rapporten')
    if item and not vers and time.time() - item[0] < (60 if _CACHE.get('mailfout') else 900):
        return item[1]
    uit = _ingelezen()
    fout = ''
    if inst['mailbox']:
        try:
            _uit_mailbox(inst, uit)
        except ApiFout as e:
            log.info('BullPhish: mailbox niet gelezen: %s', e)
            fout = str(e)
    uit.sort(key=lambda r: r['received'], reverse=True)
    _CACHE['mailfout'] = fout
    _CACHE['rapporten'] = (time.time(), uit)
    return uit


def _uit_mailbox(inst: dict, uit: list[dict]) -> None:
    """Rapporten uit de mailbox aan uit toevoegen, per bericht onthouden."""
    from .h_importexport import herken
    for m in _berichten(inst['mailbox'], inst['days']):
        if m['id'] not in _BERICHT:
            lijst = []
            try:
                groepen: dict = {}   # training en phishing van dezelfde organisatie (twee bijlagen) samen
                for naam, tekst in _bijlagen(inst['mailbox'], m['id']):
                    h = herken(naam, tekst)
                    secties = lees_csv(tekst, h.get('part') or '')
                    if secties:
                        g = groepen.setdefault((h.get('org') or naam).lower(), {'files': [], 'secties': [], 'org': h.get('org') or ''})
                        g['files'].append(naam)
                        g['secties'] += secties
                for g in groepen.values():
                    r = rapport(g['secties'])
                    if not r['users']:
                        continue
                    doms = Counter(u['email'].split('@')[1] for u in r['users'])
                    r.update({'file': ', '.join(g['files']), 'domain': doms.most_common(1)[0][0], 'domains': [d for d, _ in doms.most_common(5)],
                              'orgHint': g['org'] or _org_uit_tekst(m.get('subject') or '', g['files'][0])})
                    lijst.append(r)
            except ApiFout:
                raise
            except Exception as e:  # noqa: BLE001 - een onleesbare bijlage mag de rest niet tegenhouden
                log.info('BullPhish: bijlage van "%s" niet gelezen: %s', m.get('subject'), e)
            _BERICHT[m['id']] = lijst
        for r in _BERICHT[m['id']]:
            uit.append({**r, 'received': str(m.get('receivedDateTime') or '')[:16].replace('T', ' '), 'subject': m.get('subject') or '', 'messageId': m['id']})


def _ingelezen() -> list[dict]:
    """Rapporten uit ingelezen BullPhish-exports (h_importexport), in dezelfde vorm als die uit de mailbox."""
    from .h_importexport import alle
    uit = []
    for d in alle('bullphish'):
        for r in d.get('reports') or []:
            r = {k: v for k, v in r.items() if k != '_secties'}
            doms = Counter(u['email'].split('@')[1] for u in r['users'])
            dom = doms.most_common(1)[0][0] if doms else 'org:' + d['key']
            per = r.get('period') if isinstance(r.get('period'), dict) else {}
            tot = _iso(per.get('to')) or _iso(d.get('importedAt'))
            uit.append({**r, 'file': 'export', 'domain': dom, 'domains': [x for x, _ in doms.most_common(5)], 'orgHint': d['org'],
                        'companyId': d.get('companyId'), 'company': d.get('company') or '', 'imported': True,
                        'received': f'{tot} 23:59' if tot else '',
                        'subject': f"Export {per.get('from') or '?'} t/m {per.get('to') or '?'}" if per else 'Export', 'messageId': 'export:' + d['key']})
    return uit


def _tenants(c: Ctx) -> list[dict]:
    try:
        from .context import API
        r = API['customers'](c, {})
        return [{'tid': str(x.get('id') or '').lower(), 'name': x.get('name') or '', 'domain': str(x.get('domain') or '').lower()} for x in r.get('customers') or []]
    except Exception:  # noqa: BLE001
        return []


def _klant(c: Ctx, sleutel: str, r: dict, tenants: list[dict], kaart: dict) -> dict:
    from . import h_autotask as A
    h = kaart.get(sleutel) or {}
    t = next((x for x in tenants if h.get('tid') and x['tid'] == h['tid']), None) or next((x for x in tenants if x['domain'] and x['domain'] in r['domains']), None)
    tid = (t or {}).get('tid', '') or h.get('tid', '')
    k = (A._klanten() or {}).get(tid) if tid else None
    cid = (h.get('companyId') if h.get('companyId') is not None else r.get('companyId') if r.get('companyId') is not None
           else (k.get('companyId') if isinstance(k, dict) else k))
    if cid is None and tid:   # centrale klantkoppeling (Microsoft 365 <-> Autotask <-> Pax8), ook voor nieuwe klanten
        try:
            from .h_koppel import klant as koppel_klant
            cid = koppel_klant(c.staat, None, tid, '', '').get('companyId')
        except Exception:  # noqa: BLE001 - zonder koppeling gewoon zonder bedrijf
            pass
    naam = h.get('name') or r.get('company') or (t or {}).get('name') or r['orgHint'] or r['domain']
    return {'key': sleutel, 'name': naam, 'tid': tid, 'companyId': cid, 'manual': bool(h)}


def _per_klant(c: Ctx, vers: bool = False) -> dict:
    rapporten = _rapporten(vers)
    tenants = _tenants(c)
    kaart = _instellingen()['map']
    per: dict = {}
    for r in rapporten:   # nieuwste eerst: de eerste per klant is de huidige stand
        per.setdefault(r['domain'], []).append(r)
    uit = {}
    for sleutel, lijst in per.items():
        uit[sleutel] = {**_klant(c, sleutel, lijst[0], tenants, kaart), 'latest': lijst[0],
                        'history': [{'received': r['received'], 'completionRate': r['totals']['completionRate'], 'participation': r['totals']['participation'],
                                     'clickRate': r['totals']['clickRate'], 'users': r['totals']['users']} for r in lijst[:26]][::-1]}
    return uit


def _iso(w) -> str:
    """'jjjj-mm-dd' of leeg als het geen geldige datum is."""
    try:
        return datetime.strptime(str(w or '')[:10], '%Y-%m-%d').strftime('%Y-%m-%d')
    except ValueError:
        return ''


def _rij(k: dict) -> dict:
    t = k['latest']['totals']
    dag = _iso(k['latest']['received'])
    oud = (datetime.now() - datetime.strptime(dag, '%Y-%m-%d')).days if dag else None
    return {'key': k['key'], 'name': k['name'], 'tid': k['tid'], 'companyId': k['companyId'], 'manual': k['manual'], 'received': k['latest']['received'],
            'ageDays': oud, 'domain': k['latest']['domain'], **t, 'lastTraining': (k['latest']['training'] or [{}])[0].get('date', ''),
            'lastPhishing': (k['latest']['phishing'] or [{}])[0].get('date', ''), 'trend': k['history'], 'imported': bool(k['latest'].get('imported')),
            'period': ' t/m '.join(_nl(x) for x in ((k['latest'].get('period') or {}).get('from', ''), (k['latest'].get('period') or {}).get('to', '')) if x)
            if isinstance(k['latest'].get('period'), dict) else ''}


def _nl(iso: str) -> str:
    return '-'.join(reversed(str(iso)[:10].split('-')))


# ---------------------------------------------------------------- API
@api('bp.status')
def bp_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    inst = _instellingen()
    try:
        from .h_appinrichting import _rollen
        rollen = _rollen()
    except Exception:  # noqa: BLE001
        rollen = []
    try:
        from .h_importexport import alle
        ingelezen = len(alle('bullphish'))
    except Exception:  # noqa: BLE001
        ingelezen = 0
    gereed = bool(inst['mailbox']) or ingelezen > 0
    return {'mailbox': inst['mailbox'], 'configured': gereed, 'problem': '' if gereed else GEDEELD.fout, 'imports': ingelezen,
            'canImport': is_beheerder(c.staat) or is_directie(c.staat), 'mailRead': 'Mail.Read' in rollen or 'Mail.ReadWrite' in rollen,
            'admin': is_beheerder(c.staat), 'directie': is_directie(c.staat), 'days': inst['days']}


@api('bp.instellingen.set')
def bp_instellingen_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    mbx = str(b.get('mailbox') or '').strip().lower()
    if mbx and not ADRES.match(mbx):
        raise ApiFout('Ongeldig e-mailadres.')
    with _lock:
        d = _vers()
        d['mailbox'] = mbx
        d['days'] = max(30, min(int(b.get('days') or d.get('days') or 180), 730))
        _bewaar(d)
    _CACHE.clear()
    c.L(f'BullPhish ID: rapporten lezen uit {mbx or "(geen mailbox)"}.')
    return {'mailbox': mbx}


@api('bp.test')
def bp_test(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    r = _rapporten(True)
    if _CACHE.get('mailfout'):
        raise ApiFout(_CACHE['mailfout'])
    if not r and not _instellingen()['mailbox']:
        raise ApiFout('Nog geen BullPhish-rapporten: stel de mailbox in (Instellingen > Dark Web ID en BullPhish ID) of lees exports in.')
    return {'reports': len(r), 'customers': len({x['domain'] for x in r}), 'last': max((x['received'] for x in r), default='')}


@api('bp.overzicht')
def bp_overzicht(c: Ctx, b: dict) -> dict:
    """Per klant de laatste stand: training (deelname, afronding) en phishing (klikken, invullen), met verloop."""
    _zet_auth(c)
    per = _per_klant(c, bool(b.get('fresh')))
    rijen = sorted((_rij(k) for k in per.values()), key=lambda r: r['name'].lower())
    som = lambda k: sum(r[k] or 0 for r in rijen)  # noqa: E731
    from .h_bpcampagne import per_klant as plannen
    planfout = ''
    try:
        pl = plannen(c)
    except ApiFout as e:   # de rapporten zijn er wel: die gewoon tonen, met de reden waarom de planning ontbreekt
        pl, planfout = {}, str(e)
    for r in rijen:   # campagneplanning per klant: eerstvolgende ronde en wat nog in BullPhish moet worden ingericht
        p = pl.pop(r['key'], [])
        r['plans'] = len(p)
        r['nextPlan'] = min(((x['next'], x['name'], x['kind']) for x in p if x['next'] and x.get('active', True)), default=None)
        r['setupDue'] = sum(len(x['setupDue']) for x in p)
    alleen = [{'key': k, 'name': p[0].get('company') or k, 'domain': k, 'companyId': p[0].get('companyId'), 'tid': p[0].get('tid') or '', 'plans': len(p),
               'nextPlan': min(((x['next'], x['name'], x['kind']) for x in p if x['next'] and x.get('active', True)), default=None), 'setupDue': sum(len(x['setupDue']) for x in p)}
              for k, p in pl.items() if k]
    return {'customers': rijen, 'planOnly': alleen, 'at': datetime.now().strftime('%H:%M'), 'error': _CACHE.get('mailfout') or planfout,
            'totals': {'customers': len(rijen), 'users': som('users'), 'trainingUsers': som('trainingUsers'), 'anyCompleted': som('anyCompleted'),
                       'fullyTrained': som('fullyTrained'), 'neverStarted': som('neverStarted'), 'phishSent': som('phishSent'),
                       'phishClicked': som('phishClicked'), 'phishSubmitted': som('phishSubmitted'), 'riskUsers': som('riskUsers'),
                       'stale': sum(1 for r in rijen if (r['ageDays'] or 0) > 10 and not r['imported']), 'scanner': sum(1 for r in rijen if r.get('scannerSuspect')),
                       'plans': sum(r['plans'] for r in rijen + alleen), 'setupDue': sum(r['setupDue'] for r in rijen + alleen)}}


@api('bp.klant')
def bp_klant(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    k = _per_klant(c).get(str(b.get('key') or ''))
    if not k:
        raise ApiFout('Deze klant staat niet (meer) in de BullPhish-rapporten; vernieuw het overzicht.')
    return {**_rij(k), 'report': k['latest'], 'history': k['history'], 'phishNl': PHISH_NL, 'trainNl': TRAIN_NL}


@api('bp.koppel')
def bp_koppel(c: Ctx, b: dict) -> dict:
    """{key, name?, tid?, companyId?}: klant (e-maildomein in de rapporten) vast koppelen of de naam aanpassen; leeg = weghalen."""
    _zet_auth(c)
    if not (is_directie(c.staat) or is_beheerder(c.staat)):
        raise ApiFout('Alleen de directie kan klanten koppelen.')
    if not str(b.get('key') or ''):
        raise ApiFout('Kies de klant uit de rapporten.')
    with _lock:
        d = _vers()
        kaart = d.setdefault('map', {})
        w = {k: b.get(k) for k in ('name', 'tid', 'companyId') if b.get(k) not in (None, '')}
        if w:
            kaart[str(b.get('key'))] = w
        else:
            kaart.pop(str(b.get('key')), None)
        _bewaar(d)
    c.L(f"BullPhish ID: {b.get('key')} gekoppeld als {b.get('name') or '(automatisch)'}.")
    return {}


@api('bp.pdf')
def bp_pdf(c: Ctx, b: dict) -> dict:
    """{key, users: bool}: rapport voor de klant (PDF in de huisstijl) in Downloads en openen."""
    from pathlib import Path
    from .h_bullphish_pdf import maak_pdf
    from .h_rapport import _openen
    _zet_auth(c)
    k = _per_klant(c).get(str(b.get('key') or ''))
    if not k:
        raise ApiFout('Deze klant staat niet (meer) in de BullPhish-rapporten.')
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    naam = re.sub(r'[^\w\- ]', '', k['name']).strip().replace(' ', '-') or 'klant'
    pad = map_ / f'Security-awareness-{naam}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = pad.with_name(f'Security-awareness-{naam}-{datetime.now():%Y-%m-%d}-{n}.pdf')
        n += 1
    pad.write_bytes(maak_pdf(k['name'], k['latest'], k['history'], bool(b.get('users', True))))
    c.L(f'Rapport security awareness opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
