"""Dark Web ID (v2.98): gelekte gegevens van klanten opvolgen (Bewaking > Dark Web ID).

Route (keuze Justdata, het meest stabiel): de officiele Dark Web ID-API werkt alleen vanaf vooraf bij Kaseya aangemelde vaste
IP-adressen en de documentatie is niet openbaar. Dark Web ID heeft wel een eigen Autotask-koppeling die per NIEUW lek een
ticket maakt (Integrations > PSA > Autotask). De app laat in die koppeling een vaste titel en omschrijving instellen
(TITEL/OMSCHRIJVING hieronder, met de tokens van Dark Web ID) en leest die tickets uit Autotask:
- overzicht per klant en per persoon, met risico (wachtwoord gelekt = hoog), bron, datum en de stand in Microsoft 365
  (bestaat het account nog, is het wachtwoord na het lek gewijzigd);
- gebruiker informeren: nette e-mail namens de medewerker (servicedeskpostvak in kopie en als antwoordadres), tekst ook als
  notitie op het ticket;
- afhandelen: uitkomst + notitie, ticket afronden met tijd op jouw naam (sd.afsluiten). Snel afhandelen = alles in een keer.
Afhandeling en verstuurde mails staan ook in GEDEELD 'darkweb-afhandeling' {ticketId: {...}} (180 dagen).
Tickets zonder de vaste opbouw (bijv. van voor de instelling) worden zo goed mogelijk gelezen (e-mailadres uit titel/tekst).
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
_LAATST = {'dagen': 365}   # periode die het scherm het laatst toonde: daarmee wordt een lek na een wijziging teruggezocht
_lock = threading.Lock()
VOORVOEGSEL = 'Dark Web ID'
VELDEN = [('type', 'Type', '[record_type]'), ('waarde', 'Gevonden', '[search_value]'), ('wachtwoord', 'Wachtwoord', '[obscured_password]'),
          ('criteria', 'Wachtwoordcriteria', '[password_criteria]'), ('bron', 'Bron', '[source]'), ('herkomst', 'Herkomst', '[origin]'),
          ('lek', 'Lek', '[compromise]'), ('gevonden', 'Gevonden-op', '[date_found]'), ('toegevoegd', 'Toegevoegd-op', '[date_added]'),
          ('pii', 'PII', '[pii]'), ('id', 'ID', '[uuid]')]
UITKOMST = {'geinformeerd': 'Gebruiker geinformeerd', 'gereset': 'Wachtwoord gereset en gebruiker geinformeerd',
            'oud': 'Oud lek, wachtwoord al gewijzigd', 'geen-account': 'Account bestaat niet (meer)', 'geen-actie': 'Geen actie nodig'}
EMAIL = re.compile(r'[\w.+\'-]+@[\w-]+(?:\.[\w-]+)+')


def titel_sjabloon(prefix: str) -> str:
    return f'{prefix}: [search_value] ([record_type])'


def oms_sjabloon() -> str:
    return '\n'.join(f'DWID-{label}: {token}' for _, label, token in VELDEN)


def _instellingen() -> dict:
    w = GEDEELD.lees_raw('darkweb-instellingen', 300)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'prefix': str(d.get('prefix') or VOORVOEGSEL)}


def _gedeeld(titel: str, vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(titel, 0 if vers else 60)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _wie(c: Ctx) -> str:
    try:
        a = c.staat.auth.account or {}
        return str(a.get('name') or a.get('username') or 'onbekend')
    except Exception:  # noqa: BLE001
        return 'onbekend'


def _datum(w: str) -> tuple[str, str]:
    """('jjjj-mm-dd' voor sorteren, 'dd-mm-jjjj') uit de datumnotaties van Dark Web ID."""
    w = str(w or '').strip()
    for f in ('%Y-%m-%d', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%m/%d/%Y', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %I:%M:%S %p', '%d-%m-%Y', '%b %d, %Y', '%B %d, %Y'):
        for kandidaat in (w, w[:19], w[:10]):
            try:
                d = datetime.strptime(kandidaat, f)
                return d.strftime('%Y-%m-%d'), d.strftime('%d-%m-%Y')
            except ValueError:
                continue
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', w)
    if m:
        return m.group(0), f'{m.group(3)}-{m.group(2)}-{m.group(1)}'
    return '', w


def lees_ticket(t: dict) -> dict:
    """Velden uit de omschrijving (DWID-...: waarde), met een terugval voor tickets zonder vaste opbouw."""
    oms = str(t.get('description') or '')
    v: dict = {}
    namen = {label.lower(): k for k, label, _ in VELDEN}
    for regel in oms.splitlines():
        m = re.match(r'\s*DWID-([\w-]+)\s*:\s*(.*)$', regel)
        if m and m.group(1).lower() in namen:
            w = m.group(2).strip()
            v[namen[m.group(1).lower()]] = '' if re.fullmatch(r'\[[a-z_]+\]', w) else w
    vast = bool(v)
    if not vast:   # standaardtekst van Dark Web ID of handmatig: zoek de bekende woorden
        for regel in oms.splitlines():
            m = re.match(r'\s*([A-Za-z][\w /-]{1,30}?)\s*:\s*(.+)$', regel)
            if not m:
                continue
            k, w = m.group(1).lower(), m.group(2).strip()
            sleutel = ('wachtwoord' if 'password' in k and 'criteria' not in k else 'criteria' if 'criteria' in k else
                       'bron' if k in ('source', 'source type') else 'herkomst' if k in ('origin', 'website', 'site') else
                       'gevonden' if 'found' in k else 'toegevoegd' if 'added' in k or 'compromise date' in k else 'type' if 'type' in k and 'source' not in k else
                       'pii' if 'pii' in k else None)
            if sleutel and sleutel not in v:
                v[sleutel] = w
    titel = str(t.get('title') or '')
    if not v.get('waarde'):
        m = EMAIL.search(titel) or EMAIL.search(oms)
        v['waarde'] = m.group(0) if m else re.sub(rf'^{re.escape(_instellingen()["prefix"])}\s*:?\s*', '', titel, flags=re.I)[:120]
    soort = (v.get('type') or ('Email' if EMAIL.fullmatch(v['waarde'] or '') else '')).strip()
    g_iso, g_tekst = _datum(v.get('gevonden') or v.get('toegevoegd') or '')
    a_iso, a_tekst = _datum(v.get('toegevoegd') or '')
    ww = (v.get('wachtwoord') or '').strip()
    heeft_ww = bool(ww) and ww.lower() not in ('none', 'n/a', 'not disclosed', '-', 'no password', 'null')
    oud = bool(g_iso) and g_iso < (datetime.now() - timedelta(days=3 * 365)).strftime('%Y-%m-%d')
    risico = 'laag' if soort.lower() in ('domain', 'ip', 'ip address') else 'hoog' if heeft_ww and not oud else 'middel'
    return {'value': v['waarde'], 'email': v['waarde'].lower() if EMAIL.fullmatch(v['waarde'] or '') else '', 'kind': soort or 'Onbekend',
            'password': ww if heeft_ww else '', 'criteria': v.get('criteria', ''), 'source': v.get('bron', ''), 'origin': v.get('herkomst', ''),
            'breach': v.get('lek', ''), 'found': g_iso, 'foundText': g_tekst, 'added': a_iso, 'addedText': a_tekst, 'pii': v.get('pii', ''),
            'uuid': v.get('id', ''), 'risk': risico, 'old': oud, 'structured': vast, 'raw': oms[:4000]}


# ---------------------------------------------------------------- tickets ophalen
def _tickets_ruw(at, dagen: int) -> list[dict]:
    prefix = _instellingen()['prefix']
    van = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT00:00:00Z')
    return at.query('Tickets', [{'op': 'contains', 'field': 'title', 'value': prefix}, {'op': 'gte', 'field': 'createDate', 'value': van}],
                    ['id', 'ticketNumber', 'title', 'description', 'status', 'createDate', 'completedDate', 'companyID', 'contactID',
                     'assignedResourceID', 'priority'], 2000, 2000)


def _bedrijfsnamen(at, ids: set) -> dict:
    from .h_management import _in
    return {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', ids, ['id', 'companyName'])}


def _tid_van(company_id) -> tuple[str, str]:
    from . import h_autotask as A
    for tid, k in (A._klanten() or {}).items():
        cid = k.get('companyId') if isinstance(k, dict) else k
        if cid is not None and str(cid) == str(company_id):
            return tid, (k.get('tenant') or k.get('name') or '') if isinstance(k, dict) else ''
    return '', ''


def _lekken(dagen: int, vers: bool = False) -> list[dict]:
    from . import h_autotask as A
    item = _CACHE.get(('lekken', dagen))
    if item and not vers and time.time() - item[0] < 120:
        return item[1]
    from .h_importexport import alle
    ingelezen = alle('darkweb')
    if A._sleutel() is None and not ingelezen:
        raise ApiFout(GEDEELD.fout or 'Autotask is niet gekoppeld: Dark Web ID-lekken komen als Autotask-tickets binnen (of lees exports in).')
    afh = _gedeeld('darkweb-afhandeling').get('t') or {}
    uit = []
    if A._sleutel() is not None:
        uit = _ticketlekken(A, dagen, afh)
    uit += _exportlekken(ingelezen, dagen, afh, {e['uuid'] for e in uit if e.get('uuid')})
    uit.sort(key=lambda x: x['created'], reverse=True)
    uit.sort(key=lambda x: (not x['open'], {'hoog': 0, 'middel': 1, 'laag': 2}[x['risk']]))
    _CACHE[('lekken', dagen)] = (time.time(), uit)
    return uit


COMPROMIS = {'breach': 'datalek', 'combolist': 'combolijst (e-mail + wachtwoord)', 'keylogged/phished': 'keylogger of phishing',
             'not disclosed': ''}


def _exportlekken(ingelezen: list[dict], dagen: int, afh: dict, al: set) -> list[dict]:
    """Lekken uit ingelezen Compromise Lists (h_importexport), in dezelfde vorm als die uit de tickets."""
    grens = (datetime.now() - timedelta(days=dagen)).strftime('%Y-%m-%d')
    drie = (datetime.now() - timedelta(days=3 * 365)).strftime('%Y-%m-%d')
    uit = []
    for d in ingelezen:
        tid, tnaam = _tid_van(d.get('companyId')) if d.get('companyId') is not None else ('', '')
        for x in d.get('records') or []:
            if (x.get('added') or '') < grens or x['id'] in al:
                continue
            soort = (x.get('compromise') or '').lower()
            ww = x.get('password') or ''
            oud = bool(x.get('found')) and x['found'] < drie
            risico = ('hoog' if 'keylog' in soort or 'phish' in soort or (ww and not oud) else 'laag' if not x.get('email') else 'middel')
            sleutel = f"i-{d['key']}-{x['id']}"
            h = afh.get(sleutel)
            bron = (x.get('source') or '')
            uit.append({'value': x['value'], 'email': x.get('email') or '', 'kind': 'E-mailadres' if x.get('email') else (x.get('type') or 'Domein'),
                        'password': ww, 'criteria': '', 'source': '' if bron.lower() == 'not disclosed' else bron,
                        'origin': '' if (x.get('origin') or '').lower() == 'not disclosed' else x.get('origin') or '',
                        'breach': COMPROMIS.get(soort, x.get('compromise') or ''), 'compromise': soort,
                        'found': x.get('found') or '', 'foundText': _datum(x.get('found') or '')[1], 'added': x.get('added') or '',
                        'addedText': _datum(x.get('added') or '')[1], 'pii': ', '.join(x.get('pii') or []), 'uuid': x['id'], 'risk': risico, 'old': oud,
                        'structured': True, 'raw': '', 'ticketId': sleutel, 'number': '', 'title': '', 'companyId': d.get('companyId'),
                        'company': d.get('company') or d.get('org') or '', 'tid': tid, 'tenant': tnaam, 'status': 'Uit export Dark Web ID',
                        'open': not (h or {}).get('outcome'), 'created': x.get('added') or '', 'createdText': _datum(x.get('added') or '')[1],
                        'assigned': '', 'contactId': None, 'handled': h, 'imported': True})
    return uit


def _ticketlekken(A, dagen: int, afh: dict) -> list[dict]:
    at = A._at()
    ruw = _tickets_ruw(at, dagen)
    klaar = A._klaar(at, 'Tickets')
    st = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    namen = _bedrijfsnamen(at, {t.get('companyID') for t in ruw if t.get('companyID') is not None})
    try:
        mw = {m['id']: m['name'] for m in A.medewerkers(at)}
    except ApiFout:
        mw = {}
    uit = []
    for t in ruw:
        x = lees_ticket(t)
        tid, tnaam = _tid_van(t.get('companyID'))
        h = afh.get(str(t['id'])) or {}
        ticket_open = t.get('status') not in klaar
        x.update({'ticketId': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'companyId': t.get('companyID'),
                  'company': namen.get(t.get('companyID'), ''), 'tid': tid, 'tenant': tnaam, 'status': st.get(str(t.get('status')), ''),
                  'open': ticket_open and (not h.get('outcome') or bool(h.get('notClosed'))), 'ticketOpen': ticket_open, 'created': str(t.get('createDate') or '')[:10],
                  'createdText': _datum(str(t.get('createDate') or '')[:10])[1], 'assigned': mw.get(t.get('assignedResourceID'), ''),
                  'contactId': t.get('contactID'), 'handled': afh.get(str(t['id']))})
        uit.append(x)
    return uit


@api('dw.status')
def dw_status(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    inst = _instellingen()
    return {'autotask': A._sleutel() is not None, 'prefix': inst['prefix'], 'titleTemplate': titel_sjabloon(inst['prefix']),
            'descriptionTemplate': oms_sjabloon(), 'problem': '' if A._sleutel() is not None else GEDEELD.fout, 'admin': is_beheerder(c.staat)}


@api('dw.instellingen.set')
def dw_instellingen_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    prefix = re.sub(r'[^\w .-]', '', str(b.get('prefix') or '')).strip()[:40] or VOORVOEGSEL
    GEDEELD.schrijf_raw('darkweb-instellingen', json.dumps({'prefix': prefix}))
    _CACHE.clear()
    c.L(f'Dark Web ID: tickets herkennen aan "{prefix}".')
    return {'prefix': prefix, 'titleTemplate': titel_sjabloon(prefix)}


@api('dw.test')
def dw_test(c: Ctx, b: dict) -> dict:
    """Controle na het instellen van de Dark Web ID-koppeling: hoeveel tickets gevonden (90 dagen) en of de vaste opbouw klopt."""
    _zet_auth(c)
    x = _lekken(90, True)
    return {'found': len(x), 'structured': sum(1 for e in x if e['structured']), 'companies': len({e['companyId'] for e in x}),
            'last': max((e['created'] for e in x), default='')}


@api('dw.lijst')
def dw_lijst(c: Ctx, b: dict) -> dict:
    """{days: 30-730, fresh}: lekken (Dark Web ID-tickets) met risico en afhandeling, plus telling per klant."""
    _zet_auth(c)
    dagen = max(7, min(int(b.get('days') or 365), 3650))
    lekken = _lekken(dagen, bool(b.get('fresh')))
    _LAATST['dagen'] = dagen
    per: dict = {}
    for e in lekken:
        k = per.setdefault(str(e['companyId']), {'companyId': e['companyId'], 'company': e['company'] or 'Onbekend bedrijf', 'tid': e['tid'],
                                                 'open': 0, 'high': 0, 'total': 0, 'people': set(), 'last': ''})
        k['total'] += 1
        k['open'] += e['open']
        k['high'] += e['open'] and e['risk'] == 'hoog'
        if e['email']:
            k['people'].add(e['email'])
        k['last'] = max(k['last'], e['created'])
    klanten = sorted(({**k, 'people': len(k['people'])} for k in per.values()), key=lambda k: (-k['high'], -k['open'], k['company'].lower()))
    open_ = [e for e in lekken if e['open']]
    from .rechten import is_beheerder, is_directie
    return {'leaks': lekken, 'customers': klanten, 'at': datetime.now().strftime('%H:%M'), 'canImport': is_beheerder(c.staat) or is_directie(c.staat),
            'counts': {'open': len(open_), 'high': sum(1 for e in open_ if e['risk'] == 'hoog'), 'people': len({e['email'] for e in open_ if e['email']}),
                       'customers': len({e['companyId'] for e in open_}), 'notInformed': sum(1 for e in open_ if e['email'] and not (e['handled'] or {}).get('mails')),
                       'done': sum(1 for e in lekken if not e['open'])}}


def _bekend(ticket_id) -> dict | None:
    for k_, v in list(_CACHE.items()):
        if isinstance(k_, tuple) and k_[0] == 'lekken':
            x = next((e for e in v[1] if str(e['ticketId']) == str(ticket_id)), None)
            if x:
                return x
    return None


def _zoek(ticket_id) -> dict:
    x = _bekend(ticket_id)
    if not x:   # na een wijziging is de lijst uit het geheugen gewist: eerst opnieuw ophalen
        _lekken(_LAATST['dagen'])
        x = _bekend(ticket_id)
    if x:
        return x
    raise ApiFout('Dit lek is niet (meer) gevonden; vernieuw de lijst.')


def _m365(c: Ctx, e: dict) -> dict:
    """Stand van het account in Microsoft 365 van de klant: bestaat het, actief, wanneer het wachtwoord voor het laatst wijzigde."""
    from .context import Ctx as _Ctx
    from .h_automatisering import _klant_openen
    if not e.get('tid') or not e.get('email'):
        return {'checked': False, 'reason': 'Klant niet gekoppeld aan Microsoft 365.' if e.get('email') else 'Geen e-mailadres.'}
    try:
        _klant_openen(c.staat, e['tid'], e.get('tenant') or e.get('company') or e['tid'])
        cx = _Ctx(c.staat, 'dw.m365', e['tid'])
        mail = e['email'].replace("'", "''")
        r = cx.g.get(f"/users?$filter=mail eq '{mail}' or userPrincipalName eq '{mail}'"
                     '&$select=id,displayName,givenName,userPrincipalName,accountEnabled,lastPasswordChangeDateTime')
        u = (r.get('value') or [None])[0]
    except Exception as x:  # noqa: BLE001 - geen toegang tot de klant: gewoon zonder deze controle
        return {'checked': False, 'reason': f'Microsoft 365 niet bereikbaar: {str(x)[:140]}'}
    if not u:
        return {'checked': True, 'exists': False}
    pw = str(u.get('lastPasswordChangeDateTime') or '')[:10]
    return {'checked': True, 'exists': True, 'id': u['id'], 'name': u.get('displayName') or '', 'firstName': u.get('givenName') or '',
            'upn': u.get('userPrincipalName') or '', 'enabled': u.get('accountEnabled') is not False, 'pwChanged': pw,
            'pwChangedText': _datum(pw)[1] if pw else '', 'pwAfterLeak': bool(pw and e.get('found') and pw > e['found'])}


@api('dw.detail')
def dw_detail(c: Ctx, b: dict) -> dict:
    """{id: ticketId, m365: bool}: lek met de andere lekken van dezelfde persoon/klant en (optioneel) de stand in Microsoft 365."""
    _zet_auth(c)
    e = _zoek(b.get('id'))
    zelfde = []
    for k_, v in list(_CACHE.items()):
        if isinstance(k_, tuple) and k_[0] == 'lekken':
            zelfde = [x for x in v[1] if x['ticketId'] != e['ticketId'] and e['email'] and x['email'] == e['email']]
            break
    return {'leak': e, 'same': zelfde, 'm365': _m365(c, e) if b.get('m365', True) else None, 'outcomes': UITKOMST}


def mail_tekst(e: dict, gereset: bool) -> str:
    regels = [f"Bij onze controle op het dark web is uw e-mailadres {e['email']} gevonden in gegevens die bij een datalek zijn buitgemaakt"
              + (f" ({e['origin'] or e['breach']})" if (e.get('origin') or e.get('breach')) else '') + '.']
    if e.get('password'):
        regels.append('Daarbij stond ook een wachtwoord dat (ooit) bij dit e-mailadres hoorde.')
    if gereset:
        regels.append('Wij hebben uit voorzorg het wachtwoord van uw Microsoft 365-account opnieuw ingesteld; u ontvangt daarover apart bericht.')
    regels += ['', 'Wat vragen wij u te doen:',
               '1. Gebruikt u dit wachtwoord (of een variant ervan) nog ergens? Wijzig het daar direct. Gebruik voor elke dienst een ander wachtwoord; een wachtwoordmanager helpt daarbij.',
               '2. Zet waar mogelijk tweestapsverificatie (MFA) aan.',
               '3. Wees de komende tijd extra alert op phishing: e-mails of berichten die om uw wachtwoord of een betaling vragen. Justdata vraagt nooit om uw wachtwoord.',
               '', 'Heeft u vragen, of denkt u dat er iets mis is met uw account? Antwoord dan op deze e-mail.']
    return '\n'.join(regels)


@api('dw.mailvoorbeeld')
def dw_mailvoorbeeld(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    e = _zoek(b.get('id'))
    return {'to': e['email'], 'subject': 'Uw e-mailadres is gevonden in een datalek', 'text': mail_tekst(e, bool(b.get('reset'))),
            'greeting': f"Beste {b.get('firstName') or 'collega'},"}


@api('dw.informeren')
def dw_informeren(c: Ctx, b: dict) -> dict:
    """{ids, to, subject, greeting, text}: de gebruiker mailen namens de medewerker (servicedeskpostvak als antwoordadres, niet in kopie)
    en dezelfde tekst als notitie op elk ticket. Vastgelegd in 'darkweb-afhandeling'."""
    from . import h_autotask as A
    from . import h_mail as M
    _zet_auth(c)
    ids = list(dict.fromkeys(str(i) for i in (b.get('ids') or []) if str(i)))
    if not ids:
        raise ApiFout('Kies de lekken.')
    lekken = [_zoek(i) for i in ids]
    aan = [a.strip().lower() for a in re.split(r'[;, ]+', str(b.get('to') or '')) if a.strip()]
    if not aan or not all(M.ADRES.match(a) for a in aan):
        raise ApiFout('Vul een geldig e-mailadres in.')
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 20:
        raise ApiFout('De tekst van de e-mail is te kort.')
    s = M.instellingen()
    regels = [('E-mailadres', ', '.join(sorted({e['email'] for e in lekken if e['email']}))),
              ('Gevonden', ', '.join(sorted({e['foundText'] for e in lekken if e['foundText']})) or None),
              ('Bron', ', '.join(sorted({e['origin'] or e['breach'] or e['source'] for e in lekken if (e['origin'] or e['breach'] or e['source'])}))[:200] or None)]
    inhoud = M.opmaak(str(b.get('subject') or 'Uw e-mailadres is gevonden in een datalek'), str(b.get('greeting') or 'Beste collega,'), regels, tekst,
                      None, 'U kunt op deze e-mail antwoorden. Met vriendelijke groet, Justdata')
    M.verstuur(M.afzender(c.staat), aan, str(b.get('subject') or 'Uw e-mailadres is gevonden in een datalek'), inhoud,
               None, s.get('klantCc') or '')   # geen kopie naar de servicedesk: de Autotask-e-mailverwerking maakt er anders een reactie/ticket van
    wie, nu = _wie(c), datetime.now().strftime('%Y-%m-%d %H:%M')
    at = A._at() if A._sleutel() is not None else None
    inst = A._instellingen() if at else {}
    notitiefouten: list[str] = []
    for e in (lekken if at else []):
        if not str(e['ticketId']).isdigit():   # uit een export: geen ticket
            continue
        try:
            A._notitie(at, e['ticketId'], f"E-mail aan {', '.join(aan)}", f"{b.get('greeting') or ''}\n\n{html.unescape(tekst)}", inst)
        except ApiFout as x:
            log.info('Dark Web ID: notitie bij mail: %s', x)
            notitiefouten.append(f"Notitie op ticket {e.get('number') or e['ticketId']}: {str(x)[:160]}")
    try:
        _vastleggen(ids, lambda w: w.setdefault('mails', []).append({'to': aan, 'by': wie, 'at': nu}))
    except ApiFout as x:   # de e-mail is al weg: geen fout geven, anders wordt hij nog eens verstuurd
        log.info('Dark Web ID: mail niet vastgelegd: %s', x)
        notitiefouten.append(f'Vastleggen dat de gebruiker is gemaild: {str(x)[:160]}')
    c.L(f"Dark Web ID: {', '.join(aan)} geinformeerd over {len(ids)} lek(ken).")
    return {'ok': True, 'noteErrors': notitiefouten}


def _vastleggen(ids: list, wijzig) -> None:
    with _lock:
        alles = _gedeeld('darkweb-afhandeling', True)
        t = alles.setdefault('t', {})
        for i in ids:
            w = t.setdefault(str(i), {})
            wijzig(w)
        grens = (datetime.now() - timedelta(days=180)).strftime('%Y-%m-%d')
        alles['t'] = {k: v for k, v in t.items() if max([str(v.get('at', ''))] + [m.get('at', '') for m in v.get('mails', [])])[:10] >= grens}
        GEDEELD.schrijf_raw('darkweb-afhandeling', json.dumps(alles))
    for k_, v in list(_CACHE.items()):   # direct zichtbaar in de lijst
        if isinstance(k_, tuple) and k_[0] == 'lekken':
            for e in v[1]:
                if str(e['ticketId']) in ids:
                    e['handled'] = alles['t'].get(str(e['ticketId']))


@api('dw.afhandelen')
def dw_afhandelen(c: Ctx, b: dict) -> dict:
    """{ids, outcome, note, close: bool, minutes, end}: afhandeling vastleggen, notitie op de tickets en eventueel afronden met tijd."""
    from . import h_autotask as A
    _zet_auth(c)
    ids = list(dict.fromkeys(str(i) for i in (b.get('ids') or []) if str(i)))
    if not ids:
        raise ApiFout('Kies de lekken.')
    tickets = [int(i) for i in ids if i.isdigit()]   # lekken uit een export hebben geen ticket
    gesloten = {i for i in tickets if (_bekend(i) or {}).get('ticketOpen') is False}
    tickets = [i for i in tickets if i not in gesloten]   # al afgerond in Autotask: niet nog eens afronden en geen tijd boeken
    uitkomst = b.get('outcome') if b.get('outcome') in UITKOMST else 'geinformeerd'
    notitie = str(b.get('note') or '').strip()
    tekst = f"Dark Web ID: {UITKOMST[uitkomst]}." + (f'\n{notitie}' if notitie else '')
    wie, nu = _wie(c), datetime.now().strftime('%Y-%m-%d %H:%M')
    minuten = 10 if b.get('minutes') in (None, '') else int(b['minutes'])   # 0 = geen tijd boeken
    _vastleggen(ids, lambda w: (w.pop('notClosed', None), w.update({'by': wie, 'at': nu, 'outcome': uitkomst, 'note': notitie[:2000]})))
    uit = {'ok': len(ids), 'already': len(gesloten), 'noteErrors': []}
    if b.get('close'):
        try:
            r = API['sd.afsluiten'](c, {'items': [{'id': i, 'text': tekst, 'minutes': minuten, 'reden': 'auto', 'end': b.get('end') or 'complete'} for i in tickets]}) if tickets else {}
        except ApiFout as e:   # D10: vastgelegd is het wel; het afronden is dan een deelresultaat (oranje in het scherm)
            r = {'results': [{'id': i, 'ok': False, 'error': str(e)[:200]} for i in tickets]}
        uit.update({'closed': sum(1 for x in r.get('results', []) if x.get('ok')), 'failed': [x for x in r.get('results', []) if not x.get('ok')]})
        mis = [str(x['id']) for x in uit['failed'] if x.get('id')]
        if mis:   # ticket staat nog open: het lek blijft onder Open staan tot het ticket is afgerond
            try:
                _vastleggen(mis, lambda w: w.update(notClosed=True))
            except ApiFout as x:
                log.info('Dark Web ID: niet afgerond vastleggen: %s', x)
    else:
        at, inst = (A._at(), A._instellingen()) if tickets else (None, None)
        for i in tickets:
            try:
                A._notitie(at, i, 'Dark Web ID afgehandeld', tekst, inst)
            except ApiFout as x:
                log.info('Dark Web ID: notitie: %s', x)
                uit['noteErrors'].append(f"Notitie op ticket {(_bekend(i) or {}).get('number') or i}: {str(x)[:160]}")
    _CACHE.clear()
    c.L(f'Dark Web ID: {len(ids)} lek(ken) afgehandeld ({UITKOMST[uitkomst]})' + (', tickets afgerond' if b.get('close') else '') + '.')
    return uit


def open_kort() -> list[dict]:
    """Voor het meldingencentrum: nieuwe lekken met wachtwoord (hoog risico) die nog open staan en nog niet zijn gemaild."""
    try:
        lekken = _lekken(30)
    except ApiFout:
        return []
    return [e for e in lekken if e['open'] and e['risk'] == 'hoog' and not (e['handled'] or {}).get('mails')]
