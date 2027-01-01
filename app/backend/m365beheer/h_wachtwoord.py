"""Wachtwoordmanager (MyGlue in IT Glue) per klant: inrichten, monitoren en uitleggen (v2.148).

IT Glue zelf is ingewikkeld (MyGlue-accounts, organisaties, groepen, beperkte mappen, standaardbeveiliging). De app maakt er een
stappenplan van per klant:

  1. Keuzes: welke medewerkers (uit Microsoft 365), welke afdelingen of teams met een eigen afgeschermde map, MFA verplicht.
  2. Automatisch via de IT Glue-API: wachtwoordmappen ('Algemeen' + per afdeling een beperkte map) en groepen
     ('<klant> - Iedereen' + '<klant> - <afdeling>'), leden van de groepen zodra de medewerkers in IT Glue staan.
  3. Handmatig in IT Glue (daar is geen API voor): het MyGlue-account (naam, organisatie, MFA, standaardbeveiliging) en de
     medewerkers uitnodigen. De app zegt precies wat je waar invult, met kopieerknoppen, en je vinkt het af.
  4. Aankondiging aan de medewerkers (h_aankondiging, product 'myglue').
  5. Monitoren: wie heeft MyGlue in gebruik, hoeveel wachtwoorden staan erin en in welke map, wat vraagt aandacht.

Opslag: GEDEELD 'wachtwoordmanager' = {orgId: {name, keuzes, stappen, folders, groups, at, by}}. Geen wachtwoorden, alleen
aantallen en namen. De pure functies `voorstel_afdelingen`, `ledenplan`, `stappen_van` en `signalen_van` zijn testbaar.

NIET getest met een echte IT Glue: aanmaken van password_folders met 'restricted', groepsleden via accounts_user_ids, toegang van
een groep tot een beperkte map (resource_accesses, niet officieel gedocumenteerd; lukt het niet, dan een handmatige stap) en de
veldnamen van /users (eerste opvraging gelogd als 'IT Glue-gebruiker: velden').
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
SLEUTEL = 'wachtwoordmanager'
ALGEMEEN = 'Algemeen'
IEDEREEN = 'Iedereen'
_lock = threading.Lock()
_CACHE: dict = {'users': (0, None), 'stand': {}}
_GELOGD: set = set()


# ---------------------------------------------------------------- pure functies
def schoon_naam(t: str) -> str:
    t = re.sub(r'\s+', ' ', str(t or '')).strip()
    return t[:60]


def voorstel_afdelingen(medewerkers: list[dict]) -> list[dict]:
    """Afdelingen uit het Entra-veld 'department' (minstens 2 medewerkers, anders 'Overig' niet apart), grootste eerst."""
    per: dict[str, list[str]] = {}
    for m in medewerkers:
        d = schoon_naam(m.get('department'))
        if d:
            per.setdefault(d, []).append(str(m.get('mail') or '').lower())
    uit = [{'naam': k, 'leden': sorted(v)} for k, v in per.items() if len(v) >= 2]
    return sorted(uit, key=lambda x: (-len(x['leden']), x['naam'].lower()))


def groepsnaam(klant: str, afdeling: str) -> str:
    return f'{schoon_naam(klant)} - {schoon_naam(afdeling)}'


def ledenplan(keuzes: dict, users: list[dict]) -> dict:
    """Per groep: welke IT Glue-gebruikers erin horen (op e-mail) en wie nog uitgenodigd moet worden.
    users: [{id, email}]. Uitkomst {groep: {'ids': [...], 'missing': [mail]}} met groep = 'Iedereen' of de afdelingsnaam."""
    per_mail = {str(u.get('email') or '').lower(): str(u['id']) for u in users if u.get('email')}
    plan = {}
    groepen = [(IEDEREEN, keuzes.get('iedereen') or [])] + [(a['naam'], a.get('leden') or []) for a in keuzes.get('afdelingen') or []]
    for naam, leden in groepen:
        leden = sorted({str(x).lower() for x in leden if x})
        plan[naam] = {'ids': sorted(per_mail[x] for x in leden if x in per_mail), 'missing': [x for x in leden if x not in per_mail]}
    return plan


def medewerker_keuzes(keuzes: dict, email: str, afdelingen: list[str] | None, soort: str) -> dict:
    """Nieuwe medewerker erbij (in 'Iedereen' en de gekozen afdelingen) of uit dienst eruit (overal). Geeft nieuwe keuzes."""
    k = json.loads(json.dumps(keuzes or {}))
    mail = str(email or '').strip().lower()
    iedereen = [x for x in k.get('iedereen') or [] if str(x).lower() != mail]
    kies = {str(a).strip().lower() for a in afdelingen or []}
    for a in k.get('afdelingen') or []:
        leden = [x for x in a.get('leden') or [] if str(x).lower() != mail]
        if soort == 'nieuw' and a.get('naam', '').lower() in kies:
            leden.append(mail)
        a['leden'] = sorted(set(leden))
    if soort == 'nieuw':
        iedereen.append(mail)
    k['iedereen'] = sorted(set(iedereen))
    return k


def stappen_van(d: dict) -> list[dict]:
    """Het stappenplan met per stap de stand: 'ok', 'open', 'bezig' of 'let' (aandacht). d = opgeslagen klant + live gegevens."""
    k = d.get('keuzes') or {}
    st = d.get('stappen') or {}
    live = d.get('live') or {}
    afd = [a['naam'] for a in k.get('afdelingen') or []]
    mappen_nodig = [ALGEMEEN] + afd
    mappen = set(live.get('folderNames') or [])
    groepen = set(live.get('groupNames') or [])
    groepen_nodig = [groepsnaam(d.get('name', ''), g) for g in [IEDEREEN] + afd]
    plan = live.get('plan') or {}
    missend = sorted({m for g in plan.values() for m in g.get('missing') or []})
    totaal = len(k.get('iedereen') or [])
    actief = live.get('active') or 0
    toegang_open = [a for a in afd if a not in (d.get('access') or {})]

    def stap(key, titel, stand, uitleg, auto=False, extra=None):
        return {'key': key, 'title': titel, 'state': stand, 'text': uitleg, 'auto': auto, **(extra or {})}
    uit = [
        stap('keuzes', 'Keuzes gemaakt', 'ok' if totaal else 'open',
             f'{totaal} medewerker(s), ' + (f"{len(afd)} afdeling(en) met een eigen map: {', '.join(afd)}" if afd else 'één gedeelde kluis (geen afdelingen)') if totaal else 'Kies de medewerkers en eventueel afdelingen of teams.'),
        stap('mappen', 'Wachtwoordmappen in IT Glue', 'ok' if all(m in mappen for m in mappen_nodig) and totaal else 'open',
             'Mappen: ' + ', '.join(f"{m}{'' if m in mappen else ' (ontbreekt)'}" for m in mappen_nodig), auto=True),
        stap('groepen', 'Groepen in IT Glue', 'ok' if all(g in groepen for g in groepen_nodig) and totaal else 'open',
             'Groepen: ' + ', '.join(f"{g}{'' if g in groepen else ' (ontbreekt)'}" for g in groepen_nodig), auto=True),
        stap('account', 'MyGlue-account aanmaken', 'ok' if st.get('account') else 'open',
             'Handmatig in IT Glue (geen API). De app zegt precies wat je invult.', extra={'manual': True}),
        stap('mfa', 'MFA verplicht voor iedereen', 'ok' if st.get('mfa') else ('let' if k.get('mfa', True) else 'ok'),
             'In het MyGlue-account: "Require MFA for access to this MyGlue account" aanvinken.' if k.get('mfa', True) else 'Bewust geen verplichte MFA gekozen (niet aanbevolen).', extra={'manual': True}),
    ]
    if afd:
        uit.append(stap('toegang', 'Afdelingsmappen afgeschermd', 'ok' if not toegang_open else 'open',
                        'Elke afdelingsmap is alleen zichtbaar voor de groep van die afdeling.' if not toegang_open
                        else f"Nog toegang instellen voor: {', '.join(toegang_open)}", extra={'manual': bool(toegang_open)}))
    uit += [
        stap('uitnodigen', 'Medewerkers uitgenodigd in MyGlue', 'ok' if totaal and not missend else ('open' if totaal else 'open'),
             f'Nog uitnodigen: {len(missend)} medewerker(s).' if missend else ('Iedereen staat in IT Glue.' if totaal else 'Eerst keuzes maken.'),
             extra={'manual': True, 'missing': missend}),
        stap('leden', 'Medewerkers in de juiste groep', 'ok' if totaal and d.get('membersSynced') and not missend else 'open',
             'De app zet medewerkers in hun groepen zodra ze in IT Glue staan (knop "Groepen bijwerken").', auto=True),
        stap('intune', 'Extensie en app via Intune (optioneel)', 'ok' if d.get('intune') else 'open',
             (f"Uitgerold op {time.strftime('%d-%m-%Y', time.localtime(d['intune']['at']))}: {', '.join(d['intune'].get('what') or [])}." if d.get('intune')
              else 'De MyGlue-extensie in Edge en Chrome en de app op iPhone/iPad automatisch installeren. Zonder Intune installeren medewerkers het zelf via de links in de uitleg.'),
             extra={'optional': True}),
        stap('aankondiging', 'Uitleg naar de medewerkers', 'ok' if d.get('announced') else 'open',
             (f"Verstuurd op {d['announced'].get('date')} aan {d['announced'].get('n')} medewerker(s)." if d.get('announced')
              else 'Stuur de uitleg: wat MyGlue is, hoe je je account maakt en de extensie installeert.')),
        stap('gebruik', 'In gebruik', 'ok' if totaal and actief >= totaal else ('bezig' if actief else 'open'),
             f'{actief} van {totaal} medewerker(s) heeft ingelogd.' if totaal else 'Nog niemand.'),
    ]
    return uit


def signalen_van(d: dict) -> list[dict]:
    """Aandachtspunten in gewone taal (kritiek / aandacht / info)."""
    live = d.get('live') or {}
    uit = []
    if not d.get('keuzes'):
        return uit
    if not (d.get('stappen') or {}).get('mfa') and (d.get('keuzes') or {}).get('mfa', True):
        uit.append({'level': 'aandacht', 'text': 'MFA is nog niet bevestigd als verplicht in het MyGlue-account.'})
    pw = live.get('passwords')
    if pw is not None:
        if pw.get('total', 0) == 0 and (live.get('active') or 0) > 0:
            uit.append({'level': 'aandacht', 'text': 'Er wordt ingelogd, maar er staan nog geen gedeelde wachtwoorden in de mappen.'})
        if pw.get('noFolder'):
            uit.append({'level': 'info', 'text': f"{pw['noFolder']} wachtwoord(en) staan niet in een map: voor iedereen met toegang zichtbaar."})
        if pw.get('old'):
            uit.append({'level': 'info', 'text': f"{pw['old']} wachtwoord(en) zijn langer dan een jaar niet gewijzigd."})
    nooit = live.get('neverLoggedIn') or []
    if nooit and d.get('announced') and time.time() - float(d['announced'].get('at') or 0) > 14 * 86400:
        uit.append({'level': 'aandacht', 'text': f'{len(nooit)} medewerker(s) hebben twee weken na de uitleg nog niet ingelogd. Stuur een herinnering.'})
    if live.get('extraUsers'):
        uit.append({'level': 'info', 'text': f"{len(live['extraUsers'])} gebruiker(s) in IT Glue met het domein van de klant die niet in de keuzes staan (uit dienst?)."})
    return uit


def voortgang(stappen: list[dict]) -> int:
    tel = [s for s in stappen if not s.get('optional')]
    return round(100 * sum(1 for s in tel if s['state'] == 'ok') / max(1, len(tel)))


# ---------------------------------------------------------------- opslag
def _alles(vers: bool = False) -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60) or '{}')
    except ApiFout:
        raise
    except Exception:  # noqa: BLE001
        return {}


def _wijzig(fn):
    """Vers lezen, fn(alles) past aan, schrijven met versiecontrole: een collega die tegelijk een andere klant bijwerkt, raakt niets kwijt."""
    from .h_backup import GEDEELD, Botsing
    with _lock:
        for poging in range(6):
            w, tag = GEDEELD.lees_vers_tag(SLEUTEL)
            alles = json.loads(w or '{}')
            r = fn(alles)
            try:
                GEDEELD.schrijf_als(SLEUTEL, json.dumps(alles, ensure_ascii=False), tag)
                return r
            except Botsing:
                time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk; probeer het opnieuw.')


def _bewaar(org_id: str, fn) -> dict:
    """Vers lezen, fn(klant) past aan, terugschrijven."""
    def zet(alles):
        k = alles.get(str(org_id)) or {}
        fn(k)
        alles[str(org_id)] = k
        return k
    k = _wijzig(zet)
    _CACHE['stand'].pop(str(org_id), None)
    return k


# ---------------------------------------------------------------- IT Glue
def _ig():
    from . import h_itglue as IG
    return IG


def _org(org_id) -> dict:
    o = next((x for x in _ig().orgs_snel() if str(x['id']) == str(org_id)), None)
    if not o:
        raise ApiFout('Deze organisatie staat niet (meer) in IT Glue.')
    return o


def _a(x: dict) -> dict:
    return x.get('attributes') or {}


def _v(a: dict, *namen, standaard=None):
    for n in namen:
        if a.get(n) not in (None, ''):
            return a[n]
    return standaard


def _users(vers: bool = False) -> list[dict]:
    t, lijst = _CACHE['users']
    if lijst is not None and not vers and time.time() - t < 600:
        return lijst
    ruw = _ig()._alle('/users')
    if ruw and 'users' not in _GELOGD:
        _GELOGD.add('users')
        log.info('IT Glue-gebruiker: velden %s', sorted(_a(ruw[0]).keys()))
    lijst = [{'id': str(u['id']), 'email': str(_v(_a(u), 'email', 'email-address', standaard='')).lower(),
              'name': _v(_a(u), 'name', standaard='') or f"{_v(_a(u), 'first-name', standaard='')} {_v(_a(u), 'last-name', standaard='')}".strip(),
              'role': _v(_a(u), 'role-name', 'role', standaard=''),
              'lastLogin': _v(_a(u), 'last-sign-in-at', 'last-login-at', 'current-sign-in-at'),
              'invited': _v(_a(u), 'invitation-sent-at', 'invited-at'),
              'accepted': _v(_a(u), 'invitation-accepted-at', 'confirmed-at')} for u in ruw]
    _CACHE['users'] = (time.time(), lijst)
    return lijst


def _mappen(org_id) -> list[dict]:
    r = _ig()._alle(f'/organizations/{org_id}/relationships/password_folders')
    return [{'id': str(x['id']), 'name': _v(_a(x), 'name', standaard=''), 'restricted': bool(_v(_a(x), 'restricted', standaard=False)),
             'parent': _v(_a(x), 'parent-id', 'parent_id')} for x in r]


def _groepen() -> list[dict]:
    r = _ig()._alle('/groups')
    return [{'id': str(x['id']), 'name': _v(_a(x), 'name', standaard=''), 'members': _v(_a(x), 'accounts-user-ids', 'accounts_user_ids', 'user-ids', standaard=[]) or []}
            for x in r]


def _wachtwoorden(org_id, mappen: list[dict]) -> dict:
    r = _ig()._alle(f'/organizations/{org_id}/relationships/passwords', max_=5000)
    namen = {m['id']: m['name'] for m in mappen}
    per: dict[str, int] = {}
    zonder = oud = 0
    grens = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 365 * 86400))
    for p in r:
        a = _a(p)
        if a.get('archived'):
            continue
        fid = str(_v(a, 'password-folder-id', 'password_folder_id', standaard='') or '')
        if fid and fid in namen:
            per[namen[fid]] = per.get(namen[fid], 0) + 1
        else:
            zonder += 1
        if str(_v(a, 'password-updated-at', 'updated-at', standaard='9999'))[:10] < grens:
            oud += 1
    return {'total': sum(per.values()) + zonder, 'perFolder': per, 'noFolder': zonder, 'old': oud}


def _map_maken(org_id, naam: str, beperkt: bool) -> str:
    body = {'data': {'type': 'password-folders', 'attributes': {'name': naam, 'restricted': beperkt}}}
    r = _ig()._req('POST', f'/organizations/{org_id}/relationships/password_folders', body=body)
    return str((r.get('data') or {}).get('id') or '')


def _groep_maken(naam: str, omschrijving: str) -> str:
    body = {'data': {'type': 'groups', 'attributes': {'name': naam, 'description': omschrijving}}}
    r = _ig()._req('POST', '/groups', body=body)
    return str((r.get('data') or {}).get('id') or '')


def _groep_leden(gid: str, ids: list[str]) -> None:
    body = {'data': {'type': 'groups', 'attributes': {'accounts_user_ids': [int(x) if str(x).isdigit() else x for x in ids]}}}
    _ig()._req('PATCH', f'/groups/{gid}', body=body)


def _toegang(org_id, fid: str, gid: str) -> bool:
    """Groep toegang geven tot een beperkte map. Niet officieel gedocumenteerd: twee vormen proberen, uitkomst loggen."""
    body = {'data': {'type': 'resource-accesses', 'attributes': {'accessor-id': int(gid) if gid.isdigit() else gid, 'accessor-type': 'Group'}}}
    for pad in (f'/password_folders/{fid}/relationships/resource_accesses',
                f'/organizations/{org_id}/relationships/password_folders/{fid}/relationships/resource_accesses'):
        try:
            _ig()._req('POST', pad, body=body)
            log.info('IT Glue: groepstoegang tot map gelukt via %s', pad.split('/relationships/')[0].split('/')[1])
            return True
        except ApiFout as e:
            log.info('IT Glue: groepstoegang tot map via %s geweigerd: %s', pad.rsplit('/', 3)[0][-30:], str(e)[:120])
    return False


# ---------------------------------------------------------------- Microsoft 365
def _medewerkers(c: Ctx, naam: str, tid: str = '') -> tuple[list[dict], str]:
    from .h_aankondiging import _klant, _medewerkers as mw
    cx, klant, _cid = _klant(c, {'company': naam, 'tid': tid})
    return mw(cx), cx.t.id


def _domeinen(mails: list[str]) -> set:
    return {m.split('@')[1].lower() for m in mails if '@' in m}


# ---------------------------------------------------------------- stand per klant
def stand(org_id: str, vers: bool = False) -> dict:
    org_id = str(org_id)
    c = _CACHE['stand'].get(org_id)
    if c and not vers and time.time() - c[0] < 600:
        return c[1]
    d = dict(_alles(vers).get(org_id) or {})
    d.setdefault('name', _org(org_id)['name'])
    live: dict = {}
    if d.get('keuzes'):
        try:
            mappen = _mappen(org_id)
            live['folders'] = mappen
            live['folderNames'] = [m['name'] for m in mappen]
            prefix = schoon_naam(d['name']) + ' - '
            gr = [g for g in _groepen() if g['name'].startswith(prefix)]
            live['groups'] = gr
            live['groupNames'] = [g['name'] for g in gr]
            users = _users(vers)
            plan = ledenplan(d['keuzes'], users)
            live['plan'] = plan
            gekozen = {str(x).lower() for x in d['keuzes'].get('iedereen') or []}
            per_mail = {u['email']: u for u in users}
            live['users'] = [{'mail': m, 'name': (per_mail.get(m) or {}).get('name') or '', 'inItGlue': m in per_mail,
                              'lastLogin': (per_mail.get(m) or {}).get('lastLogin'), 'invited': (per_mail.get(m) or {}).get('invited')} for m in sorted(gekozen)]
            live['active'] = sum(1 for u in live['users'] if u['lastLogin'])
            live['neverLoggedIn'] = [u['mail'] for u in live['users'] if u['inItGlue'] and not u['lastLogin']]
            dom = _domeinen(list(gekozen))
            live['extraUsers'] = [u['email'] for u in users if u['email'] not in gekozen and '@' in u['email'] and u['email'].split('@')[1] in dom]
            live['passwords'] = _wachtwoorden(org_id, mappen)
        except ApiFout as e:
            live['error'] = str(e)
    d['live'] = live
    d['steps'] = stappen_van(d)
    d['progress'] = voortgang(d['steps'])
    d['signals'] = signalen_van(d)
    d['orgId'] = org_id
    _CACHE['stand'][org_id] = (time.time(), d)
    return d


def _kort(d: dict) -> dict:
    live = d.get('live') or {}
    return {'orgId': d['orgId'], 'name': d.get('name'), 'progress': d['progress'], 'users': len((d.get('keuzes') or {}).get('iedereen') or []),
            'active': live.get('active') or 0, 'passwords': (live.get('passwords') or {}).get('total'), 'departments': len((d.get('keuzes') or {}).get('afdelingen') or []),
            'signals': d['signals'], 'open': [s['title'] for s in d['steps'] if s['state'] != 'ok'][:3], 'error': live.get('error'), 'at': d.get('at')}


# ---------------------------------------------------------------- API
@api('wm.overzicht')
def wm_overzicht(c: Ctx, b: dict) -> dict:
    """Alle klanten met MyGlue in de app (met voortgang en aandachtspunten) en de IT Glue-organisaties om er een in te richten."""
    from .clients import parallel
    alles = _alles(bool(b.get('vers')))
    ids = [k for k, v in alles.items() if v.get('keuzes') or v.get('stappen')]
    standen = parallel({i: (lambda i=i: stand(i, bool(b.get('vers')))) for i in ids}) if ids else {}
    klanten = sorted((_kort(standen[i]) for i in ids if isinstance(standen.get(i), dict)), key=lambda x: (x['progress'] >= 100, (x['name'] or '').lower()))
    orgs = [{'id': o['id'], 'name': o['name']} for o in _ig().orgs_snel() if str(o['id']) not in ids and str(o.get('status') or 'Active').lower() != 'inactive']
    return {'klanten': klanten, 'orgs': sorted(orgs, key=lambda x: x['name'].lower())}


@api('wm.klant')
def wm_klant(c: Ctx, b: dict) -> dict:
    d = stand(str(b['orgId']), bool(b.get('vers')))
    k = d.get('keuzes') or {}
    instructies = {
        'account': {'where': 'IT Glue > Admin > MyGlue > New Account', 'fields': [
            ['Name', d['name']], ['Choose Organizations', f"zoek '{d['name']}' en klik op de organisatie (NIET op Add All)"],
            ['Multi-Factor Authentication', 'Require MFA ... aanvinken' if k.get('mfa', True) else 'uit laten'],
            ['Single Sign-On', 'uit laten'],
            ['Default Security > Password', 'All MyGlue users with access to the organization have access by default'],
            ['Opslaan', 'Save']],
            'why': "Wachtwoorden in de map 'Algemeen' ziet iedereen van de klant; de afdelingsmappen zijn apart afgeschermd. Zo hoeft niemand per wachtwoord rechten te kiezen."},
        'mfa': {'where': 'IT Glue > Admin > MyGlue > account van de klant > Edit', 'fields': [['Multi-Factor Authentication', 'Require MFA for access to this MyGlue account: aanvinken'], ['Opslaan', 'Save']]},
        'toegang': {'where': f"IT Glue > Organizations > {d['name']} > Passwords > (map) > Edit > Security",
                    'fields': [[a['naam'], f"alleen groep '{groepsnaam(d['name'], a['naam'])}'"] for a in k.get('afdelingen') or [] if a['naam'] not in (d.get('access') or {})]},
        'uitnodigen': {'where': 'IT Glue > Admin > Users > MyGlue > Invite User', 'fields': [['MyGlue Account', d['name']], ['E-mail', 'zie de lijst hieronder (kopieerknop)'],
                                                                                             ['Groepen', 'laat leeg: de app zet iedereen daarna zelf in de juiste groep']]},
    }
    return {**d, 'instructions': instructies}


@api('wm.voorstel')
def wm_voorstel(c: Ctx, b: dict) -> dict:
    """Medewerkers uit Microsoft 365 met een voorstel voor afdelingen (Entra-veld 'department')."""
    org = _org(b['orgId'])
    mw, tid = _medewerkers(c, org['name'], str(b.get('tid') or ''))
    bestaand = (_alles().get(str(b['orgId'])) or {}).get('keuzes') or {}
    return {'medewerkers': mw, 'tid': tid, 'voorstel': voorstel_afdelingen(mw), 'keuzes': bestaand}


@api('wm.inrichten')
def wm_inrichten(c: Ctx, b: dict) -> dict:
    """{orgId, keuzes: {iedereen: [mail], afdelingen: [{naam, leden}], mfa, extensie}, tid?}: keuzes bewaren en in IT Glue zetten."""
    org_id = str(b['orgId'])
    org = _org(org_id)
    k = b.get('keuzes') or {}
    iedereen = sorted({str(x).strip().lower() for x in k.get('iedereen') or [] if '@' in str(x)})
    if not iedereen:
        raise ApiFout('Kies minstens één medewerker.')
    afd, gezien = [], set()
    for a in k.get('afdelingen') or []:
        n = schoon_naam(a.get('naam'))
        if not n or n.lower() in gezien or n.lower() in (ALGEMEEN.lower(), IEDEREEN.lower()):
            continue
        gezien.add(n.lower())
        afd.append({'naam': n, 'leden': sorted({str(x).lower() for x in a.get('leden') or [] if str(x).lower() in iedereen})})
    keuzes = {'iedereen': iedereen, 'afdelingen': afd, 'mfa': bool(k.get('mfa', True)), 'extensie': bool(k.get('extensie'))}
    from .h_mail import afzender
    ik = afzender(c.staat)
    _bewaar(org_id, lambda x: x.update(name=org['name'], keuzes=keuzes, tid=b.get('tid') or x.get('tid'), at=time.time(), by=ik))
    regels, fouten = [], []
    # mappen
    mappen = {m['name']: m for m in _mappen(org_id)}
    folders = {}
    for naam, beperkt in [(ALGEMEEN, False)] + [(a['naam'], True) for a in afd]:
        if naam in mappen:
            folders[naam] = mappen[naam]['id']
            continue
        try:
            folders[naam] = _map_maken(org_id, naam, beperkt)
            regels.append(f"Map '{naam}' aangemaakt" + (' (afgeschermd)' if beperkt else ''))
        except ApiFout as e:
            fouten.append(f"Map '{naam}': {e}")
    # groepen
    alle_groepen = {g['name']: g for g in _groepen()}
    groups = {}
    for naam in [IEDEREEN] + [a['naam'] for a in afd]:
        gn = groepsnaam(org['name'], naam)
        if gn in alle_groepen:
            groups[naam] = alle_groepen[gn]['id']
            continue
        try:
            groups[naam] = _groep_maken(gn, f"MyGlue {org['name']}: {'alle medewerkers' if naam == IEDEREEN else 'afdeling ' + naam} (Justdata beheer)")
            regels.append(f"Groep '{gn}' aangemaakt")
        except ApiFout as e:
            fouten.append(f"Groep '{gn}': {e}")
    # toegang afdelingsmappen
    toegang = dict((_alles(True).get(org_id) or {}).get('access') or {})
    for a in afd:
        n = a['naam']
        if n in toegang or not folders.get(n) or not groups.get(n):
            continue
        if _toegang(org_id, folders[n], groups[n]):
            toegang[n] = time.time()
            regels.append(f"Map '{n}' alleen voor groep '{groepsnaam(org['name'], n)}'")
    _bewaar(org_id, lambda x: x.update(folders=folders, groups=groups, access=toegang))
    leden = _leden_bijwerken(org_id)
    regels += leden['lines']
    fouten += leden['errors']
    c.L(f"Wachtwoordmanager {org['name']} ingericht: " + ('; '.join(regels) or 'alles stond er al') + (f" (niet gelukt: {'; '.join(fouten)})" if fouten else ''))
    return {'lines': regels, 'errors': fouten, 'stand': wm_klant(c, {'orgId': org_id, 'vers': True})}


def _leden_bijwerken(org_id: str, leeg_ook: tuple = ()) -> dict:
    """leeg_ook: groepen waar net iemand uit is gehaald. Die worden ook bijgewerkt als er niemand overblijft; anders hield de laatste toegang."""
    d = _alles(True).get(org_id) or {}
    groups = d.get('groups') or {}
    plan = ledenplan(d.get('keuzes') or {}, _users(True))
    regels, fouten = [], []
    for naam, p in plan.items():
        gid = groups.get(naam)
        if not gid or not p['ids'] and naam not in leeg_ook:
            continue
        try:
            _groep_leden(gid, p['ids'])
            regels.append(f"{len(p['ids'])} medewerker(s) in groep '{groepsnaam(d.get('name', ''), naam)}'")
        except ApiFout as e:
            fouten.append(f"Leden van '{naam}': {e}")
    if regels and not fouten:
        _bewaar(org_id, lambda x: x.update(membersSynced=time.time()))
    return {'lines': regels, 'errors': fouten}


@api('wm.leden')
def wm_leden(c: Ctx, b: dict) -> dict:
    org_id = str(b['orgId'])
    r = _leden_bijwerken(org_id)
    c.L(f"Wachtwoordmanager {_org(org_id)['name']}: groepen bijgewerkt (" + ('; '.join(r['lines']) or 'niemand nieuw') + ').')
    for f in r['errors']:
        c.L(f'FOUT {f}')
    return {**r, 'stand': wm_klant(c, {'orgId': org_id, 'vers': True})}


@api('wm.stap')
def wm_stap(c: Ctx, b: dict) -> dict:
    """Handmatige stap afvinken of terugzetten: {orgId, stap: account|mfa|toegang, klaar, afdeling?}."""
    org_id, stap, klaar = str(b['orgId']), str(b['stap']), bool(b.get('klaar', True))
    if stap not in ('account', 'mfa', 'toegang'):
        raise ApiFout('Onbekende stap.')
    from .h_mail import afzender
    ik = afzender(c.staat)

    def zet(x):
        if stap == 'toegang':
            t = x.setdefault('access', {})
            for n in ([b['afdeling']] if b.get('afdeling') else [a['naam'] for a in (x.get('keuzes') or {}).get('afdelingen') or []]):
                if klaar:
                    t[n] = time.time()
                else:
                    t.pop(n, None)
        else:
            s = x.setdefault('stappen', {})
            if klaar:
                s[stap] = {'by': ik, 'at': time.time()}
            else:
                s.pop(stap, None)
    _bewaar(org_id, zet)
    return wm_klant(c, {'orgId': org_id})


@api('wm.aangekondigd')
def wm_aangekondigd(c: Ctx, b: dict) -> dict:
    """Na het versturen (of plannen) van de MyGlue-uitleg: vastleggen bij de klant."""
    org_id = str(b['orgId'])
    _bewaar(org_id, lambda x: x.update(announced={'at': time.time(), 'date': time.strftime('%d-%m-%Y'), 'n': int(b.get('n') or 0), 'planned': bool(b.get('planned'))}))
    return {}


@api('wm.stoppen')
def wm_stoppen(c: Ctx, b: dict) -> dict:
    """Klant uit het overzicht halen (IT Glue blijft ongemoeid)."""
    org_id = str(b['orgId'])
    x = _wijzig(lambda alles: alles.pop(org_id, None))
    _CACHE['stand'].pop(org_id, None)
    if x:
        c.L(f"Wachtwoordmanager {x.get('name')}: uit het overzicht gehaald (IT Glue ongewijzigd).")
    return {}


# ---------------------------------------------------------------- nieuwe medewerker / uit dienst (v2.153)
def klant_bij(tid: str = '', naam: str = '') -> tuple[str, dict] | tuple[None, None]:
    """Heeft deze klant de wachtwoordmanager (in de app ingericht)? Op tenant-ID, anders op naam. (orgId, stand) of (None, None)."""
    try:
        alles = _alles()
    except Exception:  # noqa: BLE001
        return None, None
    ingericht = {k: v for k, v in alles.items() if isinstance(v, dict) and v.get('keuzes')}
    for k, v in ingericht.items():
        if tid and str(v.get('tid') or '') == str(tid):
            return k, v
    if naam:
        from .h_rmm import zelfde_naam
        for k, v in ingericht.items():
            if v.get('name') and zelfde_naam(str(v['name']), str(naam)):
                return k, v
    return None, None


def _naam_van(tid: str, company: str, c: Ctx | None) -> str:
    if company:
        return company
    try:
        t = c.staat.tenants.get(tid) if c is not None and tid else None
        return (t.naam if t else '') or ''
    except Exception:  # noqa: BLE001
        return ''


@api('wm.medewerker.opties')
def wm_medewerker_opties(c: Ctx, b: dict) -> dict:
    """{tid?, company?, email?}: heeft de klant MyGlue, welke afdelingen zijn er, en waar staat deze medewerker nu."""
    tid = str(b.get('tid') or '')
    org_id, d = klant_bij(tid, _naam_van(tid, str(b.get('company') or ''), c))
    if not org_id:
        return {'myglue': False}
    k = d.get('keuzes') or {}
    mail = str(b.get('email') or '').lower()
    return {'myglue': True, 'orgId': org_id, 'name': d.get('name') or '', 'afdelingen': [a['naam'] for a in k.get('afdelingen') or []],
            'in': {'iedereen': mail in (k.get('iedereen') or []), 'afdelingen': [a['naam'] for a in k.get('afdelingen') or [] if mail in (a.get('leden') or [])]}}


@api('wm.medewerker')
def wm_medewerker(c: Ctx, b: dict) -> dict:
    """{orgId, email, naam, afdelingen, soort: nieuw|uit, ticketId?}: medewerker in de keuzes zetten (of eruit) en de groepen bijwerken.
    Het MyGlue-account zelf (uitnodigen / verwijderen) kan niet via de API: de app zegt precies wat je in IT Glue doet."""
    org_id, soort = str(b['orgId']), str(b.get('soort') or 'nieuw')
    mail = str(b.get('email') or '').strip().lower()
    if '@' not in mail or soort not in ('nieuw', 'uit'):
        raise ApiFout('Geef het e-mailadres van de medewerker.')
    d = _alles(True).get(org_id) or {}
    if not d.get('keuzes'):
        raise ApiFout('De wachtwoordmanager is voor deze klant nog niet ingericht in de app.')
    was = d['keuzes']
    eruit = tuple(n for n, l in [(IEDEREEN, was.get('iedereen') or [])] + [(a['naam'], a.get('leden') or []) for a in was.get('afdelingen') or []]
                  if mail in {str(x).lower() for x in l})
    keuzes = medewerker_keuzes(was, mail, b.get('afdelingen') or [], soort)
    _bewaar(org_id, lambda x: x.update(keuzes=keuzes))
    leden = _leden_bijwerken(org_id, eruit)
    users = _users(True)
    bestaat = next((u for u in users if u['email'] == mail), None)
    naam = str(b.get('naam') or mail)
    afd = [a['naam'] for a in keuzes.get('afdelingen') or [] if mail in a.get('leden', [])]
    if soort == 'nieuw':
        stap = ({'where': 'IT Glue > Admin > Users > MyGlue > Invite User', 'fields': [['MyGlue Account', d.get('name') or ''], ['E-mail', mail], ['Groepen', 'leeg laten: de app zet de medewerker zelf in de juiste groepen zodra de uitnodiging is geaccepteerd']]}
                if not bestaat else None)
        tekst = f"MyGlue {d.get('name')}: {naam} toegevoegd (Iedereen{', ' + ', '.join(afd) if afd else ''})" + ('; nog uitnodigen in IT Glue.' if not bestaat else '; staat al in IT Glue, groepen bijgewerkt.')
    else:
        stap = {'where': 'IT Glue > Admin > Users > MyGlue', 'fields': [['Zoek', mail], ['Actie', 'de gebruiker verwijderen (Delete) of op inactief zetten']]} if bestaat else None
        tekst = f"MyGlue {d.get('name')}: {naam} " + ('nog niet uit alle groepen gehaald (zie de melding)' if leden['errors'] else 'uit alle groepen gehaald') + ('; account nog verwijderen in IT Glue.' if bestaat else '; heeft geen MyGlue-account (meer).')
    c.L(tekst)
    if b.get('ticketId') and (soort == 'uit' or bestaat):
        try:
            from .h_afvinklijst import vink_sleutel
            if soort == 'nieuw' or not bestaat:
                vink_sleutel(c, b['ticketId'], 'myglue', mail)   # M7: de lijst van deze medewerker
        except Exception as e:  # noqa: BLE001
            log.info('MyGlue: afvinklijst niet bijgewerkt: %s', e)
    return {'ok': True, 'exists': bool(bestaat), 'step': stap, 'afdelingen': afd, 'lines': leden['lines'], 'errors': leden['errors']}


@api('wm.medewerker.klaar')
def wm_medewerker_klaar(c: Ctx, b: dict) -> dict:
    """{ticketId}: de handmatige stap in IT Glue is gedaan (uitgenodigd / verwijderd): afvinken op het ticket."""
    from .h_afvinklijst import vink_sleutel
    vink_sleutel(c, b['ticketId'], 'myglue', str(b.get('email') or ''))
    return {}


def myglue_bijwerken(tid: str, naam: str, email: str) -> bool:
    """Voor de afvinklijst (elke 15 min): staat de nieuwe medewerker inmiddels in IT Glue? Dan groepen bijwerken en True."""
    org_id, d = klant_bij(tid, naam)
    if not org_id or not email:
        return False
    if not any(u['email'] == email.lower() for u in _users(True)):
        return False
    _leden_bijwerken(org_id)
    return True

