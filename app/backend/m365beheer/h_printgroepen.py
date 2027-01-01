"""Printergroepen (afdelingen en locaties) in de eigen opslag van de app, met per groep een standaardprinter en extra printers, en
uitrol met één klik via Intune of Datto RMM (hybride). Scherm: Microsoft 365 > Apparaten > Printers > Groepen en uitrol ('prt.pg.').

Opslag: GEDEELD 'printer-groepen' {tid: {gid: {id, name, kind: afdeling|locatie, members: [{type: device|user, id, name, sub, datto?, entra?}],
default: printerKey, printers: [printerKey], method: auto|intune|datto, site, entraId, entraOwn, intune: {pol, scr}, started: {pc: {key: ts}},
last: {at, by, text}, at, by}}}. Leden-ID's: Datto-apparaat 'datto:<uid>', Entra-object (GUID), Datto-gebruiker 'datto:<naam>'.

Waarom eigen opslag (v2.161): 'Nieuwe printergroep' maakte een Entra-groep en voegde direct daarna leden toe. Entra kent een net
aangemaakte groep de eerste seconden nog niet op elke server (replicatie), waardoor Graph antwoordde met "Resource '<id>' does not exist
or one of its queried reference-property objects are not present"; een verwijderde gebruiker of verwijderd apparaat in de keuzelijst gaf
dezelfde fout, en er bleef een lege groep achter. Nu staan groep en leden in de app (leden worden bij opslaan gecontroleerd tegen een
vers opgehaalde lijst); een Entra-groep 'Printers - <naam>' komt er alleen bij uitrol via Intune, met controle van alle ID's (getByIds),
opnieuw proberen bij replicatievertraging en opruimen als het halverwege misgaat.

Hybride: zonder Intune-licentie (of zonder Microsoft 365) altijd Datto RMM, en de uitrol doet dan geen enkele Graph- of Intune-aanroep
(leden komen uit Datto: computers van de site en hun laatst aangemelde gebruikers). Met Intune per groep en per printer 'Automatisch'
(= Intune), 'Intune' of 'Datto RMM'. Universal Print kan alleen via Intune (per gebruiker).
- Intune: per printer een platformscript (SYSTEM, hetzelfde script als het Datto-component 'Printer installeren') 'Justdata Printer -
  <printer> (groep)' en '(groep, standaard)', toegewezen aan de Entra-groepen van de printergroepen; Universal Print via het bestaande
  settings catalog-beleid. Toewijzingen die deze groep niet meer nodig heeft, worden weggehaald.
- Datto: 'Printer installeren' op elke online computer van de groep die de printer nog niet heeft (standaardprinter erbij); offline
  computers en nieuwe leden krijgen hem bij de planner (elk uur, na de eerste uitrol).
NIET getest met een echte tenant: getByIds met type device, Intune-platformscripts voor TCP/IP-printers, de Run-sleutel voor de standaardprinter.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import sys
import time
import uuid
from pathlib import Path

from . import h_printbeheer as P
from .clients import ApiFout
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
PG = 'printer-groepen'
SOORTEN = {'afdeling': 'Afdeling', 'locatie': 'Locatie'}
METHODEN = ('auto', 'intune', 'datto')
INTUNE_TTL = 3600
_INTUNE: dict = {}   # tid -> (tijd, {ok, reason})


# ================================================================ Intune of Datto
def _intune_lezen(c: Ctx) -> bool:
    from .h_wubeheer import heeft_intune
    return heeft_intune(c.g.all('/subscribedSkus?$select=skuPartNumber,capabilityStatus,servicePlans'))


def intune_stand(c: Ctx, tid: str) -> dict:
    """{ok, reason}: heeft deze klant Intune (licentie)? 1 uur onthouden; bij een leesfout na 5 minuten opnieuw."""
    if not tid or tid.startswith('site:'):
        return {'ok': False, 'reason': 'Geen Microsoft 365-tenant gekoppeld: uitrol via Datto RMM.'}
    t = _INTUNE.get(tid)
    if t and time.time() - t[0] < INTUNE_TTL:
        return t[1]
    try:
        ok = bool(_intune_lezen(c))
        st = {'ok': ok, 'reason': '' if ok else 'Geen Intune-licentie (zoals Business Premium): uitrol via Datto RMM.'}
        _INTUNE[tid] = (time.time(), st)
    except Exception as e:  # noqa: BLE001
        st = {'ok': False, 'unknown': True, 'reason': f'Licenties niet te lezen ({str(e)[:120]}): uitrol via Datto RMM.'}
        _INTUNE[tid] = (time.time() - INTUNE_TTL + 300, st)
    return st


def kies_methode(voorkeur: str, conn: str, intune: bool, datto: bool) -> tuple[str, str]:
    """Pure functie: (methode, reden). methode = 'intune', 'datto' of '' (kan niet)."""
    if conn == 'up':
        return ('intune', 'Universal Print gaat via Intune (per gebruiker)') if intune else ('', 'Universal Print kan alleen via Intune; deze klant heeft geen Intune')
    if not intune:
        return ('datto', 'geen Intune: via Datto RMM') if datto else ('', 'geen Intune en geen Datto-site voor deze klant')
    if voorkeur == 'datto':
        return ('datto', 'gekozen: Datto RMM') if datto else ('', 'Datto RMM gekozen, maar er is geen Datto-site voor deze klant')
    return 'intune', 'gekozen: Intune' if voorkeur == 'intune' else 'automatisch: Intune'


def voorkeur(p: dict, g: dict) -> str:
    """Pure functie: keuze van de printer gaat voor die van de groep."""
    return p.get('method') if p.get('method') in ('intune', 'datto') else (g.get('method') or 'auto')


def _site_veilig(c: Ctx) -> dict | None:
    try:
        return P._site(c)
    except Exception as e:  # noqa: BLE001
        log.info('Datto-site voor printergroepen: %s', str(e)[:160])
        return None


# ================================================================ leden
def gebruiker_kort(u) -> str:
    """Pure functie: 'DOMEIN\\\\jan', 'AzureAD\\\\JanJansen' of 'jan@x.nl' -> 'jan' / 'janjansen'."""
    return P._kort(str(u or '').split('\\')[-1].split('@')[0])


def gebruiker_tokens(m: dict) -> set:
    """Pure functie: namen waaronder een gebruiker als 'laatst aangemeld' in Datto kan staan."""
    if str(m.get('id') or '').startswith('datto:'):
        return {str(m['id'])[6:]}
    uit = {gebruiker_kort(m.get('sub')) if '@' in str(m.get('sub') or '') else '', P._kort(m.get('name'))}
    uit.discard('')
    return uit


def kandidaten(c: Ctx, tid: str, intune: bool, site: dict | None) -> dict:
    """Wie kan lid worden: computers (Datto, met Intune ook Entra) en gebruikers (met Intune uit Entra, anders de laatst aangemelde
    gebruikers in Datto). Zonder Intune geen enkele Graph-aanroep."""
    devs: dict = {}
    users: dict = {}
    if site:
        for d in P._site_apparaten(site):
            devs[P._kort(d['name'])] = {'id': 'datto:' + d['uid'], 'name': d['name'], 'datto': d['uid'],
                                        'sub': ('online' if d.get('online') else 'offline') + (f" · {d['user']}" if d.get('user') else '')}
            u = gebruiker_kort(d.get('user'))
            if u and not intune:
                users.setdefault('datto:' + u, {'id': 'datto:' + u, 'name': str(d['user']).split('\\')[-1], 'sub': f"laatst aangemeld op {d['name']}"})
    if intune:
        for x in P._kandidaten(c, 'devices'):
            k = P._kort(x['name'])
            if k in devs:
                devs[k]['entra'] = x['id']
            else:
                devs[k] = {'id': x['id'], 'name': x['name'], 'entra': x['id'], 'sub': 'alleen in Entra ID (niet in Datto RMM)'}
        for u in P._kandidaten(c, 'users'):
            users[u['id']] = {'id': u['id'], 'name': u['name'], 'sub': u.get('sub') or ''}
    return {'devices': sorted(devs.values(), key=lambda x: x['name'].lower()), 'users': sorted(users.values(), key=lambda x: x['name'].lower())}


def doel_computers(leden: list, devices: list, gebruiker_pcs: dict | None = None) -> tuple[dict, list]:
    """Pure functie: ({datto-uid: apparaat}, [leden zonder computer]) voor de leden van een groep.
    devices = Datto-apparaten van de site; gebruiker_pcs = {entra-user-id: {verkorte computernamen}} (alleen met Intune)."""
    per_uid = {d['uid']: d for d in devices}
    per_naam = {P._kort(d['name']): d for d in devices}
    doel: dict = {}
    zonder: list = []
    for m in leden:
        if m.get('type') == 'device':
            mid = str(m.get('id') or '')
            d = per_uid.get(m.get('datto') or (mid[6:] if mid.startswith('datto:') else '')) or per_naam.get(P._kort(m.get('name')))
            if d:
                doel[d['uid']] = d
            else:
                zonder.append(m.get('name') or mid)
            continue
        namen = set((gebruiker_pcs or {}).get(m.get('id')) or [])
        if not namen:
            tokens = gebruiker_tokens(m)
            namen = {P._kort(d['name']) for d in devices if gebruiker_kort(d.get('user')) in tokens}
        hits = [per_naam[n] for n in namen if n in per_naam]
        for d in hits:
            doel[d['uid']] = d
        if not hits:
            zonder.append(m.get('name') or str(m.get('id')))
    return doel, zonder


def groep_plan(doel: dict, keys: list, heeft: dict, started: dict, nu: float, opnieuw: bool) -> dict:
    """Pure functie: {doen: [(apparaat, [keys])], al: [naam], offline: [naam]}.
    heeft = {pc: {keys}} uit de uitlezing; started = {pc: {key: ts}}: eerder gestart telt 7 dagen als gedaan, behalve bij opnieuw (klik)."""
    uit: dict = {'doen': [], 'al': [], 'offline': []}
    for d in sorted(doel.values(), key=lambda d: d['name'].lower()):
        st = started.get(d['name']) or {}
        mist = [k for k in keys if k not in heeft.get(d['name'], set()) and (opnieuw or nu - float(st.get(k) or 0) >= P.OPNIEUW_SEC)]
        if not mist:
            uit['al'].append(d['name'])
        elif not d.get('online'):
            uit['offline'].append(d['name'])
        else:
            uit['doen'].append((d, mist))
    return uit


# ================================================================ catalogus en opslag
def _up_printers(c: Ctx) -> list[dict]:
    return (API['print.overzicht'](c, {'fresh': False}) or {}).get('printers') or []


def catalogus(c: Ctx, tid: str, intune: bool, site: dict | None) -> list[dict]:
    """Printers die een groep kan krijgen: uitgelezen + zelf toegevoegd (niet vervangen), met Intune ook Universal Print."""
    bron = P._inventaris(tid, site)['printers'] if site else P.klant_overlay([], P._kp(tid))
    uit = [p for p in bron if p.get('status') != 'vervangen' and (p['installable'] or p['kind'] == 'up')]
    if intune:
        try:
            namen = {P._kort(p['name']) for p in uit}
            for u in _up_printers(c):
                if P._kort(u['name']) not in namen:
                    uit.append({'key': 'up:' + u['id'], 'name': u['name'], 'kind': 'up', 'conn': 'up', 'status': '', 'installable': False, 'ip': '', 'path': '',
                                'drivers': [], 'method': 'auto', 'brand': u.get('manufacturer') or '', 'model': u.get('model') or '', 'up': True,
                                'shared': bool(u.get('shares'))})
        except Exception as e:  # noqa: BLE001
            log.info('Universal Print voor printergroepen: %s', str(e)[:160])
    return uit


def printer_kort(p: dict, intune: bool, datto: bool) -> dict:
    via, reden = kies_methode(p.get('method') or 'auto', p.get('conn') or 'tcp', intune, datto)
    return {'key': p['key'], 'name': p['name'], 'conn': p.get('conn') or 'tcp', 'kind': p['kind'], 'status': p.get('status') or '', 'ip': p.get('ip') or '',
            'path': p.get('path') or '', 'brand': p.get('brand') or '', 'model': p.get('model') or '', 'method': p.get('method') or 'auto', 'via': via, 'reason': reden}


def _groepen(tid: str) -> dict:
    return P._gedeeld(PG).get(tid) or {}


def groep_weergave(g: dict, per: dict, intune: bool, datto: bool) -> dict:
    keys = ([g['default']] if g.get('default') else []) + list(g.get('printers') or [])
    via, kan_niet = set(), []
    for k in keys:
        p = per.get(k)
        if not p:
            continue
        m, reden = kies_methode(voorkeur(p, g), p.get('conn') or 'tcp', intune, datto)
        if m:
            via.add(m)
        else:
            kan_niet.append(f"{p['name']}: {reden}")
    leden = g.get('members') or []
    return {'id': g['id'], 'name': g['name'], 'kind': g.get('kind') or 'afdeling', 'method': g.get('method') or 'auto', 'members': leden,
            'devices': sum(1 for m in leden if m.get('type') == 'device'), 'users': sum(1 for m in leden if m.get('type') == 'user'),
            'default': g.get('default') or '', 'printers': list(g.get('printers') or []), 'defaultName': (per.get(g.get('default')) or {}).get('name', ''),
            'printerNames': [per[k]['name'] for k in g.get('printers') or [] if k in per], 'missing': [k for k in keys if k not in per],
            'via': sorted(via), 'cannot': kan_niet, 'last': g.get('last') or None, 'entra': bool(g.get('entraId'))}


def printer_uit_groepen(tid: str, key: str) -> None:
    """Een vervangen of weggehaalde printer uit alle groepen van de klant halen (alleen schrijven als het nodig is)."""
    if not any(g.get('default') == key or key in (g.get('printers') or []) for g in _groepen(tid).values()):
        return

    def wijzig(t):
        for g in (t or {}).values():
            if g.get('default') == key:
                g['default'] = ''
            g['printers'] = [k for k in g.get('printers') or [] if k != key]
        return t
    P._gedeeld_wijzig(PG, tid, wijzig)


def voorstel_voor_apparaat(tid: str, dev: dict) -> dict:
    """Printers die de groepen van dit Datto-apparaat voorstellen (voor Servicedesk > Apparaten > Printer toevoegen)."""
    namen, keys, std = [], [], ''
    for g in sorted(_groepen(tid).values(), key=lambda g: g['name'].lower()):
        doel, _ = doel_computers(g.get('members') or [], [dev])
        if dev['uid'] not in doel:
            continue
        namen.append(g['name'])
        std = std or g.get('default') or ''
        for k in ([g['default']] if g.get('default') else []) + list(g.get('printers') or []):
            if k not in keys:
                keys.append(k)
    return {'groups': namen, 'keys': keys, 'default': std}


# ================================================================ Intune
def _installer() -> str:
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    try:
        return (basis / 'Printer-installeren.ps1').read_text(encoding='utf-8')
    except OSError as e:
        raise ApiFout('Het installatiescript voor printers ontbreekt in deze versie van de app; werk de app bij.') from e


def intune_script(lijst: list) -> str:
    var = base64.b64encode(json.dumps(lijst).encode('utf-8')).decode()
    return f"# Justdata beheer: printer(s) via Intune (SYSTEM)\n$env:Printers = '{var}'\n" + _installer()


def _entra_bestaat(c: Ctx, gid: str) -> bool:
    try:
        c.g.get(f'/groups/{gid}?$select=id')
        return True
    except ApiFout as e:
        if P.bestaat_niet(e):
            return False
        raise


def _entra_op_naam(c: Ctx, naam: str) -> str:
    q = naam.replace("'", "''")
    l = c.g.all(f"/groups?$filter=displayName eq '{q}'&$select=id")
    return l[0]['id'] if l else ''


def _entra_apparaat(c: Ctx, naam: str) -> str:
    q = str(naam or '').replace("'", "''")
    l = c.g.all(f"/devices?$filter=displayName eq '{q}'&$select=id")
    return l[0]['id'] if len(l) == 1 else ''


def _script_toewijzen(c: Ctx, sid: str, groepen: list) -> None:
    c.g.post(P.BETA + f'/deviceManagement/deviceManagementScripts/{sid}/assign',
             {'deviceManagementScriptAssignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': x}} for x in groepen]})


def _entra_groep(c: Ctx, g: dict) -> tuple[str, dict]:
    """Zorgt voor de Entra-groep 'Printers - <naam>' met precies de leden van de app-groep. Alle ID's worden eerst gecontroleerd;
    een net gemaakte groep krijgt leden met opnieuw proberen (replicatie). Gaat het mis bij een net gemaakte groep, dan wordt die weer verwijderd."""
    notes = {'nieuw': False, 'eigen': bool(g.get('entraOwn')), 'skipped': []}
    gid = str(g.get('entraId') or '')
    if gid and not _entra_bestaat(c, gid):
        gid = ''   # in Entra weggehaald: opnieuw
    if not gid:
        gid = _entra_op_naam(c, P.GROEP + g['name'])
        if not gid:
            gid = P._groep_maken(c, P.GROEP + g['name'], 'users')['id']
            notes['nieuw'] = notes['eigen'] = True
    gewenst: dict = {}
    for m in g.get('members') or []:
        mid = str(m.get('id') or '')
        if m.get('type') == 'user':
            if P.GUID.match(mid):
                gewenst[mid] = m['name']
            else:
                notes['skipped'].append(f"{m.get('name')} (gebruiker uit Datto, geen Microsoft 365-account)")
            continue
        eid = m.get('entra') or (mid if P.GUID.match(mid) else '') or _entra_apparaat(c, m.get('name'))
        if eid:
            gewenst[eid] = m['name']
        else:
            notes['skipped'].append(f"{m.get('name')} (niet in Entra ID)")
    try:
        bestaan = P._bestaande_ids(c, list(gewenst)) if gewenst else set()
        for oid in [x for x in gewenst if x not in bestaan]:
            notes['skipped'].append(f'{gewenst.pop(oid)} (niet meer in Entra ID)')
        huidig = set() if notes['nieuw'] else {x['id'] for x in P._groep_leden(c, gid)}
        for oid in gewenst:
            if oid not in huidig:
                P._lid_zeker(c, gid, oid, notes['nieuw'])
        if notes['eigen']:   # alleen in een groep die de app zelf maakte leden weghalen
            for oid in huidig - set(gewenst):
                try:
                    P._lid(c, gid, oid, False)
                except ApiFout as e:
                    if not P.bestaat_niet(e):
                        raise
    except Exception:
        if notes['nieuw']:
            _opruimen(c, gid)
        raise
    return gid, notes


def _opruimen(c: Ctx, gid: str) -> None:
    try:
        P._groep_weg(c, gid)
    except Exception as e:  # noqa: BLE001
        log.info('Printergroep %s opruimen in Entra: %s', gid, e)


def _up_zoek(p: dict, ups: list) -> dict | None:
    if str(p['key']).startswith('up:'):
        return next((u for u in ups if u['id'] == p['key'][3:]), None)
    doel = P._kort(str(p.get('upShare') or p['name']).rstrip('/').rsplit('/', 1)[-1])
    return next((u for u in ups if any(P._kort(s.get('name')) == doel for s in u.get('shares') or []) or P._kort(u['name']) == doel), None)


def _uitrol_intune(c: Ctx, g: dict, printers: list) -> dict:
    gid, notes = _entra_groep(c, g)
    pol, scr = P._uitrol_lezen(c)
    oud = g.get('intune') or {}
    nu_pol, nu_scr, gedaan, fouten = set(), set(), [], []
    ups = None
    for p in printers:
        std = p['key'] == g.get('default')
        try:
            if p.get('conn') == 'up':
                ups = _up_printers(c) if ups is None else ups
                up = _up_zoek(p, ups)
                if not up:
                    raise ApiFout(f"{p['name']}: niet gevonden in Universal Print.")
                sh = (up.get('shares') or [None])[0]
                if not sh:
                    raise ApiFout(f"{p['name']} is nog niet gedeeld in Universal Print; deel hem eerst (Universal Print > Delen).")
                naam = P.VOOR + up['name']
                x = next((x for x in pol if x['name'] == naam), None)
                pid = P._beleid_zet(c, naam, {'clouddeviceid': up['id'], 'printersharedid': sh['id'], 'printersharedname': sh['name']},
                                    sorted(set((x or {}).get('groups') or []) | {gid}), x and x['id'])
                if not sh.get('allowAll') and gid not in {a.get('id') for a in (P._toegang(c, sh['id']).get('groups') or [])}:
                    API['print.share.access.add'](c, {'id': sh['id'], 'name': sh['name'], 'groups': [gid]})
                nu_pol.add(pid)
                gedaan.append(f"{p['name']} (Universal Print, per gebruiker" + ('; de standaardprinter kan Intune hier niet instellen)' if std else ')'))
                continue
            drv = p['drivers'][0] if p.get('drivers') else {}
            url = drv.get('url') or ''
            if p.get('conn') == 'tcp' and not url and not P.INBOX.match(drv.get('name') or ''):
                raise ApiFout(f"{p['name']}: voor uitrol via Intune is een vaste downloadlink van de driver nodig (bewerk de printer: Driver-URL), "
                              'of kies voor deze printer Datto RMM.')
            naam = f"{P.VOOR}{p['name']} (groep{', standaard' if std else ''})"
            x = next((x for x in scr if x['name'] == naam), None)
            sid = P._script_zet(c, naam, intune_script([P.installatie_item(p, url, std)]), 'system', sorted(set((x or {}).get('groups') or []) | {gid}), x and x['id'])
            nu_scr.add(sid)
            gedaan.append(p['name'] + (' (standaard)' if std else ''))
        except ApiFout as e:
            fouten.append(str(e))
    if notes['nieuw'] and not nu_pol and not nu_scr:   # niets gelukt: de nieuwe Entra-groep niet laten staan
        _opruimen(c, gid)
        gid = ''
    else:   # toewijzingen van deze groep die niet meer nodig zijn
        for x in pol:
            if x['id'] in set(oud.get('pol') or []) - nu_pol and gid in x['groups']:
                P._beleid_zet(c, x['name'], {}, [y for y in x['groups'] if y != gid], x['id'])
        for x in scr:
            if x['id'] in set(oud.get('scr') or []) - nu_scr and gid in x['groups']:
                _script_toewijzen(c, x['id'], [y for y in x['groups'] if y != gid])
    return {'entraId': gid, 'entraOwn': notes['eigen'] if gid else False, 'done': gedaan, 'errors': fouten, 'skipped': notes['skipped'],
            'intune': {'pol': sorted(nu_pol), 'scr': sorted(nu_scr)}}


# ================================================================ Datto
def _uitrol_datto(tid: str, site: dict, g: dict, printers: list, graph=None, opnieuw: bool = True) -> dict:
    """Printers van de groep via Datto op de computers van de leden. graph (alleen met Intune) = Graph of een functie die hem geeft,
    voor de computers van gebruikers; zonder Intune: de computers waar de gebruiker laatst is aangemeld (Datto)."""
    inv = P._inventaris(tid, site)
    devices = P._site_apparaten(site)
    gpcs = None
    gr = None
    if graph is not None:
        try:
            gr = graph() if callable(graph) else graph
        except Exception as e:   # geen Graph (bijv. token of koppeling): terugval op de laatst aangemelde gebruiker in Datto
            log.info('Printergroep %s: computers van gebruikers via Datto (Graph niet beschikbaar: %s)', g.get('name'), str(e)[:120])
    if gr is not None:
        gpcs = {}
        for m in g.get('members') or []:
            if m.get('type') == 'user' and P.GUID.match(str(m.get('id') or '')):
                try:
                    gpcs[m['id']] = {P._kort(d.get('deviceName') or '') for d in gr.all(f"/users/{m['id']}/managedDevices?$select=deviceName")}
                except ApiFout as e:
                    log.info('Computers van %s (Intune): %s', m.get('name'), str(e)[:120])
    doel, zonder = doel_computers(g.get('members') or [], devices, gpcs)
    heeft = {x['name']: set(x['printers']) for x in inv.get('computers') or []}
    keys = [p['key'] for p in printers]
    plan = groep_plan(doel, keys, heeft, g.get('started') or {}, time.time(), opnieuw)
    std = g.get('default') or ''
    from .h_omgevingen import reeks
    gestart, nu = {}, time.time()

    def start(t: tuple) -> dict:
        d, mist = t
        j, _ = P._installeer_job(d, inv, mist, std if std in mist else '')
        gestart[d['name']] = {k: nu for k in mist}
        return {'job': j['uid'], 'device': d['uid'], 'name': d['name']}
    jobs, fouten = reeks(plan['doen'][:100], start, lambda t: t[0]['name'])
    return {'jobs': jobs, 'started': [j['name'] for j in jobs], 'already': plan['al'], 'offline': plan['offline'], 'missing': zonder, 'errors': fouten,
            'startedMap': gestart, 'rest': max(0, len(plan['doen']) - 100)}


def _started_bij(t: dict, gid: str, gestart: dict) -> None:
    g = (t or {}).get(gid)
    if g is not None:
        s = dict(g.get('started') or {})
        for pc, keys in gestart.items():
            s[pc] = {**(s.get(pc) or {}), **keys}
        g['started'] = s


def planner_ronde(staat) -> None:
    """Elk uur (h_printbeheer.planner): groepen die al eens zijn uitgerold, via Datto naar offline computers en nieuwe leden."""
    for tid, groepen in (P._gedeeld(PG) or {}).items():
        st = _INTUNE.get(tid)
        if not tid.startswith('site:') and not st:
            continue   # Intune-stand onbekend (geen Ctx): niets doen
        intune = bool(st and st[1].get('ok'))
        for g in list((groepen or {}).values()):
            site = g.get('site')
            if not site or not g.get('last') or not g.get('members'):
                continue
            try:
                inv = P._inventaris(tid, site)
                per = {p['key']: p for p in inv['printers']}
                keys = ([g['default']] if g.get('default') else []) + list(g.get('printers') or [])
                printers = [per[k] for k in keys if k in per and per[k]['installable'] and kies_methode(voorkeur(per[k], g), per[k].get('conn') or 'tcp', intune, True)[0] == 'datto']
                if not printers:
                    continue
                graph = None
                if intune:
                    from .h_omgevingen import graph_stil
                    graph = lambda: graph_stil(staat, tid)  # noqa: E731
                r = _uitrol_datto(tid, site, g, printers, graph, opnieuw=False)
                if r['startedMap']:
                    P._gedeeld_wijzig(PG, tid, lambda t, gid=g['id'], m=r['startedMap']: (_started_bij(t, gid, m), t)[1])
                    log.info('Printergroep %s: gestart op %s', g['name'], ', '.join(r['started']))
            except Exception as e:  # noqa: BLE001
                log.info('Printergroep %s (planner): %s', g.get('name'), str(e)[:160])


# ================================================================ API
def _context(c: Ctx) -> tuple[str, dict, dict | None]:
    tid = P._tid(c)
    return tid, intune_stand(c, tid), _site_veilig(c)


@api('prt.pg.lijst')
def pg_lijst(c: Ctx, b: dict) -> dict:
    tid, st, site = _context(c)
    cat = catalogus(c, tid, st['ok'], site)
    per = {p['key']: p for p in cat}
    groepen = sorted(_groepen(tid).values(), key=lambda g: g['name'].lower())
    return {'intune': st, 'site': site, 'groups': [groep_weergave(g, per, st['ok'], bool(site)) for g in groepen],
            'printers': [printer_kort(p, st['ok'], bool(site)) for p in cat]}


@api('prt.pg.kandidaten')
def pg_kandidaten(c: Ctx, b: dict) -> dict:
    tid, st, site = _context(c)
    if not st['ok'] and not site:
        raise ApiFout('Kies eerst de Datto-site van deze klant (tabblad Bij de computers): zonder Intune komen de leden uit Datto RMM.')
    return {**kandidaten(c, tid, st['ok'], site), 'source': 'intune' if st['ok'] else 'datto'}


def controleer_groep(b: dict, kand: dict, per: dict, intune: bool, datto: bool, andere_namen: set) -> dict:
    """Pure functie: invoer van een printergroep controleren tegen de vers opgehaalde leden (kand) en de catalogus (per).
    Fout = ApiFout met uitleg; er wordt dan niets opgeslagen."""
    naam = str(b.get('name') or '').strip()
    if not naam or len(naam) > 60 or re.search(r'[\x00-\x1f<>]', naam):
        raise ApiFout('Geef de groep een naam van hooguit 60 tekens (bijv. Receptie, Magazijn of Vestiging Noord).')
    if naam.lower() in andere_namen:
        raise ApiFout(f"Er is al een printergroep '{naam}'. Kies een andere naam.")
    soort = str(b.get('kind') or 'afdeling')
    if soort not in SOORTEN:
        raise ApiFout('Kies of het een afdeling of een locatie is.')
    methode = str(b.get('method') or 'auto')
    if methode not in METHODEN:
        raise ApiFout('Kies hoe de groep wordt uitgerold: automatisch, Intune of Datto RMM.')
    if methode == 'intune' and not intune:
        raise ApiFout('Deze klant heeft geen Intune; kies Datto RMM of Automatisch.')
    if methode == 'datto' and not datto:
        raise ApiFout('Er is nog geen Datto-site voor deze klant; kies die eerst (tabblad Bij de computers) of rol uit via Intune.')
    bekend = {x['id']: ('device', x) for x in kand['devices']}
    bekend.update({x['id']: ('user', x) for x in kand['users']})
    leden, onbekend = [], []
    for m in b.get('members') or []:
        mid = str(m.get('id') if isinstance(m, dict) else m or '')
        if mid in bekend:
            if any(x['id'] == mid for x in leden):
                continue
            soort_lid, x = bekend[mid]
            lid = {'type': soort_lid, 'id': mid, 'name': x['name'], 'sub': x.get('sub') or ''}
            lid.update({k: x[k] for k in ('datto', 'entra') if x.get(k)})
            leden.append(lid)
        else:
            onbekend.append(str(m.get('name') if isinstance(m, dict) and m.get('name') else mid))
    if onbekend:
        raise ApiFout(f"Niet (meer) gevonden: {', '.join(onbekend[:8])}{' ...' if len(onbekend) > 8 else ''}. Haal ze uit de groep of vernieuw de lijst; er is niets opgeslagen.")
    std = str(b.get('default') or '')
    extra = [str(k) for k in dict.fromkeys(b.get('printers') or []) if str(k) != std]
    for k in ([std] if std else []) + extra:
        p = per.get(k)
        if not p:
            raise ApiFout('Een gekozen printer staat niet (meer) in de printerlijst van de klant; vernieuw en kies opnieuw.')
        m, reden = kies_methode(voorkeur(p, {'method': methode}), p.get('conn') or 'tcp', intune, datto)
        if not m:
            raise ApiFout(f"{p['name']}: {reden}.")
    return {'name': naam, 'kind': soort, 'method': methode, 'members': leden, 'default': std, 'printers': extra}


@api('prt.pg.zet')
def pg_zet(c: Ctx, b: dict) -> dict:
    """{id?, name, kind, members: [{id, name}], default, printers: [key], method}: printergroep opslaan (één schrijfactie)."""
    from .h_mail import afzender
    tid, st, site = _context(c)
    gid = str(b.get('id') or '')
    groepen = _groepen(tid)
    if gid and gid not in groepen:
        raise ApiFout('Deze groep bestaat niet meer; vernieuw het overzicht.')
    kand = kandidaten(c, tid, st['ok'], site) if (st['ok'] or site) else {'devices': [], 'users': []}
    per = {p['key']: p for p in catalogus(c, tid, st['ok'], site)}
    andere = {g['name'].lower() for k, g in groepen.items() if k != gid}
    v = controleer_groep(b, kand, per, st['ok'], bool(site), andere)
    door = afzender(c.staat)
    nieuw_id = gid or 'pg' + uuid.uuid4().hex[:10]

    def wijzig(t):
        t = t or {}
        if gid and gid not in t:
            raise ApiFout('Deze groep is net door een collega verwijderd; vernieuw het overzicht.')
        if any(x['name'].lower() == v['name'].lower() and k != nieuw_id for k, x in t.items()):
            raise ApiFout(f"Er is al een printergroep '{v['name']}'. Kies een andere naam.")
        g = dict(t.get(nieuw_id) or {'id': nieuw_id})
        g.update(v, site={'uid': site['uid'], 'name': site.get('name') or ''} if site else g.get('site'), at=time.time(), by=door)
        t[nieuw_id] = g
        return t
    t = P._gedeeld_wijzig(PG, tid, wijzig)
    c.L(f"Printergroep '{v['name']}' ({SOORTEN[v['kind']].lower()}) {'bijgewerkt' if gid else 'aangemaakt'}: {len(v['members'])} lid/leden, "
        f"standaard {(per.get(v['default']) or {}).get('name') or 'geen'}, {len(v['printers'])} extra printer(s).")
    return {'group': groep_weergave(t[nieuw_id], per, st['ok'], bool(site))}


@api('prt.pg.weg')
def pg_weg(c: Ctx, b: dict) -> dict:
    """Groep weghalen. Met een Entra-groep van de app: eerst de Intune-toewijzingen en die groep weghalen (lukt dat niet, dan blijft
    alles staan). Printers op de computers blijven staan."""
    tid, st, _ = _context(c)
    gid = str(b.get('id') or '')
    g = _groepen(tid).get(gid)
    if not g:
        raise ApiFout('Deze groep bestaat niet meer; vernieuw het overzicht.')
    notitie = ''
    if g.get('entraId') and st['ok']:
        try:
            pol, scr = P._uitrol_lezen(c)
            oud = g.get('intune') or {}
            for x in pol:
                if x['id'] in (oud.get('pol') or []) and g['entraId'] in x['groups']:
                    P._beleid_zet(c, x['name'], {}, [y for y in x['groups'] if y != g['entraId']], x['id'])
            for x in scr:
                if x['id'] in (oud.get('scr') or []) and g['entraId'] in x['groups']:
                    _script_toewijzen(c, x['id'], [y for y in x['groups'] if y != g['entraId']])
            if g.get('entraOwn'):
                try:
                    P._groep_weg(c, g['entraId'])
                except ApiFout as e:
                    if not P.bestaat_niet(e):
                        raise
        except ApiFout as e:
            raise ApiFout(f'De groep is niet verwijderd: de Intune-toewijzingen weghalen lukte niet ({str(e)[:160]}). Er is niets gewijzigd.') from e
    elif g.get('entraId'):
        notitie = ' De Entra-groep en Intune-toewijzingen zijn niet aangeraakt (geen Intune meer).'

    def wijzig(t):
        (t or {}).pop(gid, None)
        return t or {}
    P._gedeeld_wijzig(PG, tid, wijzig)
    c.L(f"Printergroep '{g['name']}' verwijderd. Printers op de computers blijven staan.{notitie}")
    return {'text': f"Groep '{g['name']}' verwijderd; de printers blijven op de computers staan.{notitie}"}


@api('prt.pg.uitrol')
def pg_uitrol(c: Ctx, b: dict) -> dict:
    """Eén klik: de standaardprinter en extra printers van de groep naar alle leden, per printer via Intune of Datto RMM."""
    from .h_mail import afzender
    tid, st, site = _context(c)
    gid = str(b.get('id') or '')
    g = _groepen(tid).get(gid)
    if not g:
        raise ApiFout('Deze groep bestaat niet meer; vernieuw het overzicht.')
    keys = ([g['default']] if g.get('default') else []) + list(g.get('printers') or [])
    if not keys:
        raise ApiFout('Kies eerst een standaardprinter of extra printers voor deze groep (Bewerken).')
    if not g.get('members'):
        raise ApiFout('Deze groep heeft nog geen leden (Bewerken).')
    per = {p['key']: p for p in catalogus(c, tid, st['ok'], site)}
    via: dict = {'intune': [], 'datto': []}
    fouten = []
    for k in keys:
        p = per.get(k)
        if not p:
            fouten.append('een printer staat niet meer in de printerlijst')
            continue
        m, reden = kies_methode(voorkeur(p, g), p.get('conn') or 'tcp', st['ok'], bool(site))
        if m:
            via[m].append(p)
        else:
            fouten.append(f"{p['name']}: {reden}")
    if not via['intune'] and not via['datto']:
        raise ApiFout('Niets uit te rollen: ' + '; '.join(fouten))
    delen, ri, rd = [], None, None
    if via['datto']:
        rd = _uitrol_datto(tid, site, g, via['datto'], (lambda: c.g) if st['ok'] else None, opnieuw=True)
        d = [f"op {len(rd['started'])} computer(s) gestart"] if rd['started'] else []
        if rd['already']:
            d.append(f"{len(rd['already'])} hebben ze al")
        if rd['offline']:
            d.append(f"{len(rd['offline'])} offline (komt later vanzelf)")
        if rd['rest']:
            d.append(f"{rd['rest']} volgen vanzelf (elk uur hooguit 100)")
        if rd['missing']:
            d.append(f"zonder computer in Datto: {', '.join(rd['missing'][:5])}")
        fouten += rd['errors']
        delen.append(f"Datto RMM ({', '.join(p['name'] for p in via['datto'])}): " + ('; '.join(d) or 'geen computers bij de leden gevonden'))
    if via['intune']:
        ri = _uitrol_intune(c, g, via['intune'])
        fouten += ri['errors']
        if ri['done']:
            delen.append(f"Intune: {', '.join(ri['done'])} (bij de volgende synchronisatie)")
        if ri['skipped']:
            delen.append(f"niet in Intune: {', '.join(ri['skipped'][:5])}")
    tekst = '; '.join(delen) or 'niets gestart'
    door = afzender(c.staat)

    def wijzig(t):
        x = (t or {}).get(gid)
        if x is None:
            return t
        if rd:
            _started_bij(t, gid, rd['startedMap'])
        if ri:
            x.update(entraId=ri['entraId'], entraOwn=ri['entraOwn'], intune=ri['intune'])
        if site:
            x['site'] = {'uid': site['uid'], 'name': site.get('name') or ''}
        x['last'] = {'at': time.time(), 'by': door, 'text': tekst, 'errors': fouten[:10]}
        return t
    P._gedeeld_wijzig(PG, tid, wijzig)
    c.L(f"Printergroep '{g['name']}' uitgerold: {tekst}" + (f". Niet gelukt: {'; '.join(fouten[:5])}" if fouten else '') + '.')
    return {'text': tekst, 'errors': fouten, 'jobs': (rd or {}).get('jobs') or [], 'via': sorted(m for m in via if via[m])}


# ================================================================ per printer (zonder printergroep)
def naam_per_printer(naam: str) -> str:
    """Pure functie: naam van het Intune-script voor één eigen printer naar gekozen Entra-groepen."""
    return f"{P.VOOR}{naam} (per printer)"


def intune_driver(p: dict) -> str:
    """Pure functie: driverlink voor uitrol via Intune; ApiFout als een netwerkprinter geen vaste downloadlink heeft
    (behalve de drivers die Windows zelf meebrengt)."""
    drv = p['drivers'][0] if p.get('drivers') else {}
    url = drv.get('url') or ''
    if (p.get('conn') or 'tcp') == 'tcp' and not url and not P.INBOX.match(drv.get('name') or ''):
        raise ApiFout(f"{p['name']}: voor uitrol via Intune is een vaste downloadlink van de driver nodig (bewerk de printer: Driver-URL), "
                      'of kies Datto RMM.')
    return url


@api('prt.uitrol.printer')
def pg_uitrol_printer(c: Ctx, b: dict) -> dict:
    """{printerKey, groups: [{id, kind, name}], method: intune|datto}: een eigen of uitgelezen printer (geen Universal Print) per printer
    naar Entra-groepen. Intune = een script op die groepen; Datto RMM = installeren op de computers van die groepen (en later op nieuwe leden).
    De andere manier wordt voor deze printer opgeheven, zodat hij nooit dubbel wordt uitgerold. Lege lijst = niet meer uitrollen."""
    tid, st, site = _context(c)
    key = str(b.get('printerKey') or '')
    p = next((x for x in catalogus(c, tid, st['ok'], site) if x['key'] == key), None)
    if not p or p.get('kind') == 'up':
        raise ApiFout('Printer niet gevonden in de printerlijst van deze klant; vernieuw het overzicht.')
    if not p.get('installable'):
        raise ApiFout(f"{p['name']} is niet op afstand te installeren: {P._reden_niet(p)}.")
    via, reden = kies_methode(str(b.get('method') or p.get('method') or 'auto'), p.get('conn') or 'tcp', st['ok'], bool(site))
    if not via:
        raise ApiFout(reden[:1].upper() + reden[1:] + '.')
    groepen = [{'id': str(x['id']), 'kind': 'devices' if x.get('kind') == 'devices' else 'users', 'name': str(x.get('name') or '')}
               for x in b.get('groups') or [] if x.get('id')]
    gids = [g['id'] for g in groepen]
    scr = P._uitrol_lezen(c)[1] if st['ok'] else []
    x = next((s for s in scr if s['name'] == naam_per_printer(p['name'])), None)
    if via == 'intune':
        if gids:
            url = intune_driver(p)
            P._script_zet(c, naam_per_printer(p['name']), intune_script([P.installatie_item(p, url, False)]), 'system', gids, x and x['id'])
        elif x and x['groups']:
            _script_toewijzen(c, x['id'], [])
        if key in P.lokale_uitrol(tid) and site:   # niet ook nog via Datto
            API['prt.uitrol.lokaal'](c, {'printerKey': key, 'groups': []})
        tekst = (f"via Intune naar {', '.join(g['name'] for g in groepen)} (bij de volgende synchronisatie)" if gids
                 else 'niet meer automatisch uitrollen (geïnstalleerde printers blijven staan)')
        c.L(f"Printer {p['name']}: {tekst}.")
        return {'text': tekst[:1].upper() + tekst[1:], 'via': 'intune'}
    if x and x['groups']:   # niet ook nog via Intune
        _script_toewijzen(c, x['id'], [])
    r = API['prt.uitrol.lokaal'](c, {'printerKey': key, 'groups': groepen})
    return {**r, 'text': ('Via Datto RMM: ' if gids else '') + r['text'], 'via': 'datto'}


# ================================================================ Entra-groepen voor printers beheren (v2.161.2)
def entra_gebruik(gid: str, pol: list, scr: list, regels: dict) -> list[str]:
    """Pure functie: waar een Entra-groep nog voor printeruitrol wordt gebruikt (Intune-beleid, Intune-scripts, Datto-uitrol per printer)."""
    uit = [f"Intune: {x['name'][len(P.VOOR):] if x['name'].startswith(P.VOOR) else x['name']}" for x in pol + scr if gid in (x.get('groups') or [])]
    uit += [f"Datto RMM: {r.get('name') or k}" for k, r in (regels or {}).items() if any(g.get('id') == gid for g in r.get('groups') or [])]
    return uit


def _entra_controle(c: Ctx, gid: str) -> None:
    if not P.GUID.match(gid):
        raise ApiFout('Onbekende groep; vernieuw het overzicht.')
    if not P._groep_naam(c, gid).startswith(P.GROEP):
        raise ApiFout('Dit is geen printergroep (de naam begint niet met \'Printers - \'); die beheer je bij Groepen.')


@api('prt.groep.wijzig')
def prt_groep_wijzig(c: Ctx, b: dict) -> dict:
    """{id, name}: Entra-groep voor printers hernoemen (blijft 'Printers - ...'). Leden wijzigen gaat met prt.groep.leden."""
    gid = str(b.get('id') or '')
    _entra_controle(c, gid)
    naam = str(b.get('name') or '').strip()
    if naam.startswith(P.GROEP):
        naam = naam[len(P.GROEP):].strip()
    if not naam or len(naam) > 100 or re.search(r'[\x00-\x1f<>]', naam):
        raise ApiFout('Geef de groep een naam van hooguit 100 tekens (bijv. Receptie of Magazijn).')
    vol = P.GROEP + naam
    if [x for x in P._groep_op_naam(c, vol) if x != gid]:
        raise ApiFout(f"Er bestaat al een Entra-groep '{vol}'. Kies een andere naam.")
    P._groep_hernoem(c, gid, vol)
    c.L(f"Entra-groep voor printers hernoemd naar '{vol}'.")
    return {'name': vol}


@api('prt.groep.weg')
def prt_groep_weg(c: Ctx, b: dict) -> dict:
    """{id, force}: Entra-groep voor printers verwijderen. Wordt hij nog gebruikt (Intune of Datto), dan zonder force alleen de lijst
    ({deleted: False, used}); met force eerst die toewijzingen weg. Hoort hij bij een printergroep van de app, dan weigeren:
    die beheer je bovenaan. Geïnstalleerde printers blijven op de computers staan."""
    tid, st, site = _context(c)
    gid = str(b.get('id') or '')
    _entra_controle(c, gid)
    app = next((g for g in _groepen(tid).values() if g.get('entraId') == gid), None)
    if app:
        raise ApiFout(f"Deze Entra-groep hoort bij de printergroep '{app['name']}' (bovenaan). Verwijder of bewerk die printergroep; "
                      'de app ruimt de Entra-groep dan zelf op.')
    pol, scr = P._uitrol_lezen(c) if st['ok'] else ([], [])
    regels = P.lokale_uitrol(tid)
    gebruik = entra_gebruik(gid, pol, scr, regels)
    if gebruik and not b.get('force'):
        return {'deleted': False, 'used': gebruik}
    for x in pol:
        if gid in x['groups']:
            P._beleid_zet(c, x['name'], {}, [y for y in x['groups'] if y != gid], x['id'])
    for x in scr:
        if gid in x['groups']:
            _script_toewijzen(c, x['id'], [y for y in x['groups'] if y != gid])
    if any(any(g.get('id') == gid for g in r.get('groups') or []) for r in regels.values()):
        def zonder(t):
            t = dict(t or {})
            for k in list(t):
                rest = [g for g in t[k].get('groups') or [] if g.get('id') != gid]
                if rest:
                    t[k] = {**t[k], 'groups': rest}
                else:
                    t.pop(k)
            return t
        P._gedeeld_wijzig(P.UITROL, tid, zonder)
    try:
        P._groep_weg(c, gid)
    except ApiFout as e:
        if not P.bestaat_niet(e):
            raise
    c.L(f"Entra-groep voor printers {b.get('name') or gid} verwijderd" + (f" (eerst weggehaald bij: {', '.join(gebruik)})" if gebruik else '')
        + '; geïnstalleerde printers blijven staan.')
    return {'deleted': True, 'used': gebruik}
