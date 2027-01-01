"""Windows-updates: patchbeheer per klant: zien wie het regelt, wat er ontbreekt, en het instellen. Doel: elke klant volledig geregeld.

- `bronnen`: wat er bij een klant in Intune de updates regelt (update-ring, instellingencatalogus of eigen OMA-URI) en voor welke computers
  dat geldt (toewijzing aan alle apparaten, aan groepen, met uitzonderingen). Dus per computer, niet alleen 'de klant heeft een ring'.
- Datto op 'alleen controleren' (audit) is bij klanten met Intune een bewuste keuze: Datto kijkt mee, Intune moet het doen. Zo'n computer telt
  als 'intune' zolang Intune hem echt raakt; anders staat hij bij 'geen patchbeheer' en is hij hier in te stellen.
- `klanten`: een regel per klant die we kennen, ook zonder computers, met de taken op volgorde (instellen, lezen, server, leeg, wacht, dubbel).
- Instellen (`wu.beheer.zet`, directie), per computer een route:
    Intune  een update-ring `NAAM` op alle apparaten, min de groep `GROEP` (computers van Datto, van een andere ring, prive).
    Datto   computers buiten Intune: het component 'Windows-updatebeheer' zet het beleid op de computer zelf (h_wulokaal.py).
  `bijhouden` (na elk ophalen) neemt nieuwe computers mee, werkt de uitzonderingen bij en haalt de instelling weg waar Datto of Intune het
  overneemt, zodat er nooit twee tegelijk aan een computer werken. Stoppen (`wu.beheer.uit`) haalt alleen weg wat de app zelf maakte.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime

from concurrent.futures import wait

from .clients import ApiFout, Draden as ThreadPoolExecutor, achtergrond_fn
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie
from . import h_patchstand as PS, h_wulokaal as LO, h_wupatch as PB

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
PAD = BETA + '/deviceManagement/deviceConfigurations'
CATALOGUS = BETA + '/deviceManagement/configurationPolicies'
NAAM = 'Justdata updatebeheer'
GROEP = 'Justdata updatebeheer - uitgezonderd'
UITLEG = 'Gemaakt door Justdata beheer (Windows-updates > Per klant).'
# uitstel, uiterste installatiedatum en respijt voor de herstart, in dagen
STANDEN = {'snel': (0, 2, 1), 'normaal': (3, 3, 2), 'rustig': (7, 5, 3)}
METHODEN = ('intune', 'datto')
DAGNAAM = ('elke dag', 'zondag', 'maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag')
FUNCTIE_UITSTEL = 60    # nieuwe Windows-versies pas na 60 dagen
_INSTELLING = re.compile(r'update[_/](allowautoupdate|configuredeadlineforqualityupdates|deferqualityupdates|scheduledinstall)', re.I)
_BIJ = threading.Lock()
MAX_VOORAF = 90   # seconden voor de hele controle vooraf; een klant die dan nog niet klaar is, wordt overgeslagen
_VOORAF: dict = {'klaar': 0, 'totaal': 0, 'id': ''}
_TEL = threading.Lock()


# ---------------------------------------------------------------- wat regelt Intune bij deze klant
def _is_ring(x: dict) -> bool:
    return 'windowsupdateforbusiness' in str(x.get('@odata.type') or '').lower()


def _doel(g, x: dict, naam: str, groepen: dict) -> dict:
    """Voor wie geldt dit beleid: {name, all, in, out}. Is een groep niet te lezen, dan telt het voorzichtig voor iedereen."""
    def leden(gid):
        if gid not in groepen:
            try:
                groepen[gid] = {m['id'] for m in g.all(f'/groups/{gid}/transitiveMembers?$select=id')}
            except ApiFout as e:
                log.info('Updatebeheer: groep niet te lezen: %s', str(e)[:120])
                groepen[gid] = set() if e.status == 404 else None   # verwijderde groep: niemand, niet iedereen
        return groepen[gid]
    r = {'name': naam, 'all': False, 'in': set(), 'out': set(), 'paused': bool(x.get('qualityUpdatesPaused')), 'back': bool(x.get('qualityUpdatesWillBeRolledBack'))}
    for a in x.get('assignments') or []:
        t = a.get('target') or {}
        soort = str(t.get('@odata.type') or '').lower()
        if 'exclusiongroup' in soort:
            r['out'] |= leden(t.get('groupId')) or set()
        elif 'groupassignment' in soort:
            x_ = leden(t.get('groupId'))
            if x_ is None:
                r['all'] = True
            else:
                r['in'] |= x_
        else:
            r['all'] = True
    return r


def bronnen(g, configs: list) -> list[dict]:
    groepen: dict = {}
    uit = [_doel(g, x, str(x.get('displayName') or 'Update-ring'), groepen) for x in configs if x.get('assignments')
           and (_is_ring(x) or any(_INSTELLING.search(str(o.get('omaUri') or '')) for o in x.get('omaSettings') or []))]
    if any(x['all'] and not x['out'] for x in uit):
        return uit
    try:   # updates kunnen ook via de instellingencatalogus geregeld zijn
        for p in g.all(CATALOGUS + '?$expand=assignments'):
            if not p.get('assignments') or 'windows' not in str(p.get('platforms') or '').lower() or str((p.get('templateReference') or {}).get('templateFamily') or 'none').lower() != 'none':
                continue
            if _INSTELLING.search(str(g.all(f"{CATALOGUS}('{p['id']}')/settings"))):
                uit.append(_doel(g, p, str(p.get('name') or 'Instellingencatalogus'), groepen))
    except ApiFout as e:
        log.info('Updatebeheer: instellingencatalogus niet te lezen: %s', str(e)[:120])
    return uit


def raakt(r: dict, d: dict) -> bool:
    ids = {d.get('entraId'), d.get('userId')} - {'', None}
    return not ids & r['out'] and (r['all'] or bool(ids & r['in']))


def toepassen(devices: list, bron: list) -> None:
    for d in devices:
        d['rings'] = [r['name'] + (' (updates gepauzeerd)' if r['paused'] and r['name'] != NAAM else '') for r in bron if raakt(r, d)]


# ---------------------------------------------------------------- waarom is Intune niet te lezen
def heeft_intune(skus: list) -> bool:
    """Echte Intune-licentie; het beperkte 'INTUNE_O365' zit in elk Office-pakket en telt niet."""
    return any(s.get('capabilityStatus') in ('Enabled', 'Warning') and any(re.match(r'INTUNE(?!_O365)', str(p.get('servicePlanName') or '').upper()) for p in s.get('servicePlans') or [])
               for s in skus)


def waarom(staat, k: dict, fout: str) -> tuple[str, str]:
    """(soort, uitleg) bij een klant die niet te lezen is. licentie = geen Intune, dus geen fout."""
    from . import h_winupdates as W
    t = fout.lower()
    if 'application administrator' in t:
        return 'toegang', 'De GDAP-relatie mist de rol Application Administrator, waardoor de app niet bij deze klant kan. Maak een nieuwe GDAP-relatie aan.'
    if 'aadsts500014' in t:
        return 'uit', 'De Intune-dienst staat bij deze klant uitgeschakeld in Entra (bedrijfstoepassingen > Microsoft Intune API).'
    if not ('forbidden' in t or 'not authorized' in t or 'unauthorized' in t or '403' in t):
        return 'fout', fout[:200]
    try:
        if not heeft_intune(W._open(staat, k['id'], k['name']).g.all('/subscribedSkus')):
            return 'licentie', 'Geen Intune-licentie'
    except Exception as e:  # noqa: BLE001
        log.info('Updatebeheer: licenties bij %s niet te lezen: %s', k['name'], str(e)[:120])
    rollen = set(next((x.get('roles') or [] for x in getattr(staat, 'klanten', None) or [] if x.get('id') == k['id']), []))
    if rollen and not rollen & {'Intune Administrator', 'Global Administrator'}:
        return 'rol', 'De GDAP-relatie mist de rol Intune Administrator. Maak een nieuwe GDAP-relatie aan; de klant keurt die goed.'
    return 'fout', "De klant heeft Intune, maar Microsoft weigert de toegang. Kies 'Toegang herstellen': de app vult de rechten bij deze klant aan en probeert het opnieuw."


# ---------------------------------------------------------------- per klant
def sleutelnaam(naam: str) -> str:
    return re.sub(r'\W', '', re.sub(r'\bb\.?v\.?$', '', naam.strip().lower()))


def _pl(n: int) -> str:
    return f"{n} computer{'' if n == 1 else 's'}"


def _van(doc: dict, o: dict) -> dict | None:
    """Wat er voor deze klant is ingesteld (op Autotask-bedrijf of, voor de koppeling, op tenant)."""
    al = doc.get('beheer') or {}
    return al.get(o['key']) or next((r for r in al.values() if o.get('tid') and r.get('tid') == o['tid']), None)


def _ringstand(tid: str) -> str:
    """Eigen ring van de app bij deze klant: '' (geen), aan, pauze of terug (laatste maandupdate wordt verwijderd)."""
    from . import h_winupdates as W
    r = next((x for x in (W._JOB['intune'].get(tid) or {}).get('bron') or [] if x['name'] == NAAM), None)
    return '' if not r else 'terug' if r.get('back') else 'pauze' if r['paused'] else 'aan'


def _rij(o: dict, fout: dict | None, zonder: str, doc: dict) -> dict:
    dev = o['devices']
    pcs = [d for d in dev if not d['server']]
    gezet = _van(doc, o)
    methode = (gezet or {}).get('method') or ''
    geen = [d for d in dev if d['beheer'] == 'geen']
    wacht = [d for d in geen if (d.get('lokaal') or {}).get('mode') == 'aan' and d['lokaal']['s'] != 'fout']
    mis = [d for d in geen if d not in wacht and not d['server']]
    lokaal = [d for d in mis if _naar_datto(d, methode)]
    intune = [d for d in mis if d not in lokaal]
    srv = [d for d in geen if d['server'] and d not in wacht]
    klaargezet = len(wacht)
    stil = [d for d in wacht if (d.get('days') or 0) > 14]   # ingesteld, maar al weken niet gezien: houdt 'in orde' niet tegen
    wacht = [d for d in wacht if d not in stil]
    taken = []
    if mis:
        audit, fouten = sum(1 for d in intune if d['audit']), [f"{d['name']}: {d['lokaal']['text']}" for d in lokaal if (d.get('lokaal') or {}).get('s') == 'fout']
        taken.append({'kind': 'instellen', 'n': len(mis), 'intune': len(intune), 'local': len(lokaal), 'names': [d['name'] for d in mis], 'errors': fouten,
                      'text': f"Bij {_pl(len(mis))} regelt niemand de updates. "
                      + (f"Instellen kan hier: {len(intune)} via Intune en {len(lokaal)} via Datto RMM." if intune and lokaal else f"Instellen kan hier, via {'Intune' if intune else 'Datto RMM'}.")
                      + (f" Datto staat bij {audit} op alleen controleren." if audit else '') + (f" Bij {_pl(len(fouten))} lukte het instellen niet." if fouten else '')})
    if fout:
        taken.append({'kind': 'lezen', 'why': fout['kind'], 'n': sum(1 for d in dev if d['beheer'] == 'onbekend'), 'names': [d['name'] for d in dev if d['beheer'] == 'onbekend'], 'errors': [], 'text': fout['text']})
    if srv:
        taken.append({'kind': 'server', 'n': len(srv), 'names': [d['name'] for d in srv], 'errors': [f"{d['name']}: {d['lokaal']['text']}" for d in srv if (d.get('lokaal') or {}).get('s') == 'fout'],
                      'text': f"{len(srv)} server{'' if len(srv) == 1 else 's'} zonder patchbeheer. Kies een vast moment in de week, want een server herstart daarbij."})
    if not dev and not fout:
        taken.append({'kind': 'leeg', 'n': 0, 'names': [], 'errors': [], 'text': 'Geen enkele Windows-computer bekend, niet in Datto RMM en niet in Intune. Zet de Datto-agent op de computers, of geef aan dat wij hier geen computers beheren.'})
    if wacht:
        taken.append({'kind': 'wacht', 'n': len(wacht), 'names': [d['name'] for d in wacht], 'errors': [], 'text': f"{_pl(len(wacht))} {'wordt' if len(wacht) == 1 else 'worden'} vanzelf ingesteld zodra {'hij' if len(wacht) == 1 else 'ze'} online {'is' if len(wacht) == 1 else 'zijn'}."})
    dubbel = [d for d in dev if d['dubbel']]
    if dubbel:
        taken.append({'kind': 'dubbel', 'n': len(dubbel), 'names': [d['name'] for d in dubbel], 'errors': [],
                      'text': f"{_pl(len(dubbel))} {'krijgt' if len(dubbel) == 1 else 'krijgen'} updates van Datto én Intune. Kies er één: zet Datto op alleen controleren, of haal ze in Intune uit de update-ring."})
    anders = [d for d in pcs if methode == 'intune' and d['beheer'] == 'datto' and d['iid'] and not d['dubbel'] and not PB.onzeker(d)] + [
        d for d in pcs if methode == 'datto' and d['beheer'] == 'intune' and d['uid'] and NAAM not in (d.get('rings') or [])]
    if anders:
        namen = sorted({p['name'] for d in anders for p in PB._bekend(d['uid']) or [] if PB._werkt(p)} if methode == 'intune' else {PB.mooi(x) for d in anders for x in d.get('rings') or []})[:3]
        taken.append({'kind': 'methode', 'n': len(anders), 'names': [d['name'] for d in anders], 'errors': [],
                      'text': (f"Gekozen is Intune, maar {_pl(len(anders))} {'krijgt' if len(anders) == 1 else 'krijgen'} de updates nog van Datto RMM. Zet het patchbeleid {', '.join(namen)} in Datto uit of op alleen controleren; daarna neemt Intune het vanzelf over." if methode == 'intune'
                               else f"Gekozen is Datto RMM, maar {_pl(len(anders))} {'valt' if len(anders) == 1 else 'vallen'} nog onder een update-ring in Intune die niet van deze app is ({', '.join(namen)}). Haal ze daar uit; daarna gaat het vanzelf via Datto.")})
    bel: dict = {}
    for d in geen:
        for p in PB._bekend(d['uid']) or [] if d['uid'] else []:
            w = 'uitgeschakeld' if not p['on'] else 'controleert alleen' if p['audit'] else 'eenmalig en voorbij' if p['past'] else ''
            if w:
                bel.setdefault((p['name'], w), set()).add(d['name'])
    achter = [d for d in pcs if d['status'] in ('behind', 'reboot')]
    plan = [d for d in pcs if d['status'] == 'plan']
    nvt = (doc.get('nvt') or {}).get(o['key'])
    if nvt:
        taken = []
    return {'key': o['key'], 'tid': o['tid'] or (fout or {}).get('tid', ''), 'name': o['name'], 'total': len(dev), 'servers': len(dev) - len(pcs),
            'by': {**{b: sum(1 for d in dev if d['beheer'] == b) for b in ('datto', 'intune', 'lokaal', 'onbekend', 'prive')}, 'geen': len(geen) - klaargezet, 'wacht': klaargezet}, 'audit': sum(1 for d in dev if d['audit']),
            'ok': sum(1 for d in pcs if d['status'] == 'ok'), 'pcs': len(pcs), 'plan': len(plan), 'silent': [d['name'] for d in stil], 'behind': len(achter), 'old': sum(1 for d in pcs if d['status'] == 'old'), 'w10': o['n']['w10'],
            'force': [d['id'] for d in achter + plan if d['via']], 'noIntune': zonder, 'tasks': taken, 'state': 'nvt' if nvt else taken[0]['kind'] if taken else 'ok', 'nvt': nvt,
            'policies': [{'name': n, 'why': w, 'n': len(v)} for (n, w), v in bel.items()], 'set': gezet, 'method': methode, 'intune': any(d['iid'] for d in pcs), 'datto': any(d['uid'] for d in pcs),
            'srv': {s: sum(1 for d in dev if d['server'] and d['status'] == s) for s in ('ok', 'plan', 'behind', 'reboot', 'old', 'unknown', 'held')}, 'held': sum(1 for d in dev if d['held']), 'ring': _ringstand(o['tid']), 'trend': PS.trend(o['key'])}


def klanten(orgs: list, doc: dict) -> list[dict]:
    """Alle klanten die we kennen (Microsoft 365, Intune of Datto RMM), ook zonder computers: zo valt niemand buiten beeld."""
    from . import h_winupdates as W
    fouten = [{**f, 'tid': t} for t, f in W._JOB['fouten'].items() if t not in W._JOB['intune']]
    zonder = {sleutelnaam(z['name']): z['why'] for z in W._JOB['zonder'].values()} | {z['org']: z['why'] for z in W._JOB['zonder'].values() if z.get('org')}
    uit, gebruikt = [], set()
    for o in orgs:
        f = next((f for f in fouten if f['tid'] not in gebruikt and (f.get('org') == o['key'] or sleutelnaam(f['name']) == sleutelnaam(o['name']))), None)
        if f:
            gebruikt.add(f['tid'])
        uit.append(_rij(o, f, zonder.get(o['key']) or zonder.get(sleutelnaam(o['name'])) or '', doc))
    al = {r['key'] for r in uit} | {sleutelnaam(r['name']) for r in uit}
    rest = [(f.get('org') or 't' + f['tid'], f.get('orgName') or f['name'], f, '') for f in fouten if f['tid'] not in gebruikt]
    rest += [(z.get('org') or 't' + t, z['name'], None, z['why']) for t, z in W._JOB['zonder'].items()] + [(k['org'], k['orgName'], None, '') for k in W._JOB['intune'].values() if not k['devices']]
    for sleutel, naam, f, z in rest:
        if sleutel in al or sleutelnaam(naam) in al:
            continue
        al |= {sleutel, sleutelnaam(naam)}
        uit.append(_rij({'key': sleutel, 'tid': '', 'name': naam, 'devices': [], 'n': {'w10': 0}}, f, z, doc))
    volg = {'instellen': 0, 'lezen': 1, 'server': 2, 'leeg': 3, 'wacht': 4, 'dubbel': 5, 'methode': 6, 'ok': 7, 'nvt': 8}
    return sorted(uit, key=lambda r: (volg[r['state']], -(r['tasks'][0]['n'] if r['tasks'] else 0), r['name'].lower()))


# ---------------------------------------------------------------- instellen
def _eis(c: Ctx) -> None:
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan patchbeheer instellen.')


def _org(tid: str) -> dict:
    from . import h_winupdates as W
    o = next((o for o in W._organisaties('')[0] if tid and tid in (o['key'], o['tid'])), None)
    if not o:
        raise ApiFout('Deze klant staat niet in het overzicht. Kies eerst Vernieuwen.')
    return o


def moment(d: dict, r: dict) -> str:
    """Wanneer deze computer wordt bijgewerkt, voor zover bekend: schema uit Datto of wat hier is ingesteld."""
    if d['beheer'] == 'datto':
        return next((p['when'] for p in PB._bekend(d['uid']) or [] if PB._werkt(p) and p['when']), '')
    if d['beheer'] == 'lokaal' and d['server'] and re.fullmatch(r'[0-7]-\d+', r.get('server') or ''):
        dag, uur = r['server'].split('-')
        return f'{DAGNAAM[int(dag)]} om {int(uur):02d}:00'
    return f"buiten {r['from']:02d}:00 tot {r['to']:02d}:00" if r.get('level') and d['beheer'] in ('lokaal', 'intune') and not d['server'] and (d['beheer'] == 'lokaal' or NAAM in (d.get('rings') or [])) else ''


def _naar_datto(d: dict, methode: str) -> bool:
    """Hoort deze computer via Datto RMM? Servers altijd; anders volgens de keuze bij de klant. Wat maar in een van de twee staat, kan alleen daar."""
    return bool(d['uid']) and (d['server'] or not d['iid'] or methode == 'datto')


def _verdeel(o: dict, methode: str = '') -> tuple[list, list[tuple[dict, str]]]:
    """(computers die de ring krijgen, [(uitgezonderd, waarom)]). Twijfel over Datto = uitzonderen: Datto is leidend."""
    wel, niet = [], []
    for d in o['devices']:
        if not d['iid']:
            continue
        ander = [r for r in d.get('rings') or [] if r != NAAM]
        if d['beheer'] == 'prive':
            niet.append((d, 'privéapparaat'))
        elif d['beheer'] == 'datto' or PB.onzeker(d):
            niet.append((d, 'wordt bijgewerkt door Datto RMM' if not PB.onzeker(d) else 'patchbeleid in Datto is nog niet gelezen'))
        elif ander:
            niet.append((d, f'valt al onder {ander[0]}'))
        elif methode == 'datto' and d['uid'] and not d['server']:
            niet.append((d, 'gaat via Datto RMM, zoals gekozen bij deze klant'))
        elif d['beheer'] == 'lokaal' and (methode != 'intune' or (d.get('lokaal') or {}).get('home')):
            niet.append((d, 'is al ingesteld via Datto RMM'))
        elif d['server']:
            niet.append((d, 'server'))
        else:
            wel.append(d)
    return wel, niet


def _lokaal(o: dict, servers: bool, ook_ingesteld: bool = False, methode: str = '', vooraf: bool = False) -> list:
    """Computers die via Datto RMM ingesteld moeten worden en waar niemand de updates regelt. vooraf: ook wie nu nog onder onze eigen ring
    valt en straks naar Datto gaat."""
    return [d for d in o['devices'] if _naar_datto(d, methode) and not PB.onzeker(d) and (servers or not d['server'])
            and (d['beheer'] == 'geen' or ook_ingesteld and d['beheer'] == 'lokaal' or vooraf and d['beheer'] == 'intune' and not [r for r in d.get('rings') or [] if r != NAAM])]


@api('wu.beheer.vooraf.stand')
def vooraf_stand(c: Ctx, b: dict) -> dict:
    """Hoever is de controle vooraf ({id} uit hetzelfde venster)."""
    _eis(c)
    return {'done': _VOORAF['klaar'], 'total': _VOORAF['totaal']} if b.get('id') and b['id'] == _VOORAF['id'] else {'done': 0, 'total': 0}


@api('wu.beheer.vooraf')
def vooraf(c: Ctx, b: dict) -> dict:
    """{keys, id, method?}: nagaan wat er bij deze klanten gaat gebeuren en of het kan. Wijzigt niets.
    Bij veel klanten wordt het Datto-patchbeleid hier niet gelezen (honderden aanvragen achter elkaar, dat duurde vijf minuten);
    dat gebeurt bij het instellen zelf, per klant en altijd voordat er iets verandert."""
    _eis(c)
    from . import h_winupdates as W
    from .h_intune import _probeer
    comp = W._component_stand(LO.COMPONENT)[1]
    methode = _methode(b)

    def een(key: str) -> dict:
        r = {'key': key, 'name': '', 'ok': False, 'why': '', 'new': [], 'local': [], 'servers': [], 'skip': [], 'exists': False, 'notes': [], 'unread': 0}
        try:
            o = _org(key)
            r['name'] = o['name']
            if len(keys) <= 3:
                PB.haal([d['uid'] for d in o['devices'] if PB.onzeker(d)], 25, 8)
                o = _org(key)
            alles = _lokaal(o, True, True, methode, True)
            r['local'], r['servers'] = [d['name'] for d in alles if not d['server']], [d['name'] for d in alles if d['server']]
            if o['tid']:
                wel, niet = _verdeel(o, methode)
                try:
                    cx = W._open(c.staat, o['tid'], o['name'])
                    lijst = _probeer(cx, lambda: PB.configs(cx.g))
                    r['exists'] = any(_is_ring(x) and x.get('displayName') == NAAM for x in lijst)
                    los = [str(x.get('displayName')) for x in lijst if _is_ring(x) and not x.get('assignments') and x.get('displayName') != NAAM]
                    vast = [d['name'] for d, w in niet if not d['entraId'] and d['beheer'] == 'datto']
                    vreemd = [d['name'] for d in o['devices'] if methode == 'datto' and d['uid'] and not d['server'] and d['beheer'] == 'intune' and [x for x in d.get('rings') or [] if x != NAAM]]
                    if vreemd:
                        r['notes'].append(f"{', '.join(vreemd[:4])}{' en meer' if len(vreemd) > 4 else ''}: valt onder een update-ring in Intune die niet van deze app is. Die blijft gelden tot je de computer daar uithaalt.")
                    if los:
                        r['notes'].append(f"Er staat ook een update-ring zonder toewijzing in Intune ({', '.join(los[:2])}). Die doet niets en blijft zo staan.")
                    if vast:
                        r['why'] = f"{', '.join(vast[:3])} krijgt updates van Datto, maar staat niet goed in Entra en is dus niet uit te zonderen. Los dat eerst op."
                    elif W._rol_mist(cx.g):
                        r['why'] = 'Jouw rol bij deze klant mag geen Intune-beleid maken.'
                    elif wel or r['exists']:
                        r['new'], r['skip'] = [d['name'] for d in wel], [{'name': d['name'], 'why': w} for d, w in niet]
                except Exception as e:  # noqa: BLE001
                    r['why'] = 'Intune: ' + W._leesbaar(str(e))
            nog = r['unread'] = sum(1 for d in o['devices'] if PB.onzeker(d))
            if nog:
                r['notes'].append(f"Van {_pl(nog)} wordt het patchbeleid in Datto nog gelezen; dat gebeurt voor het instellen. Wie in Datto op alleen controleren staat, gaat dan ook mee.")
            r['ok'] = not r['why'] and bool(r['new'] or r['exists'] or r['local'] or r['servers'] or nog)
            if not r['ok'] and not r['why']:
                r['why'] = 'Hier is niets in te stellen: elke computer wordt al bijgewerkt.'
        except Exception as e:  # noqa: BLE001
            r['why'] = W._leesbaar(str(e))
        finally:
            if _VOORAF['id'] == loop:
                with _TEL:
                    _VOORAF['klaar'] += 1
        return r
    keys = list(dict.fromkeys(str(t) for t in b.get('keys') or []))
    if not keys:
        raise ApiFout('Kies minimaal één klant.')
    loop = str(b.get('id') or time.time())
    _VOORAF.update(klaar=0, totaal=len(keys), id=loop)
    ex = ThreadPoolExecutor(max_workers=8, thread_name_prefix='wubeheer')
    taken = {k: ex.submit(een, k) for k in keys}
    wait(taken.values(), timeout=MAX_VOORAF)
    ex.shutdown(wait=False, cancel_futures=True)
    uit = []
    for k, f in taken.items():
        if f.done() and not f.cancelled():
            uit.append(f.result())
            continue
        naam = next((o['name'] for o in W._organisaties('')[0] if k in (o['key'], o['tid'])), '')
        log.info('Updatebeheer: controle vooraf bij %s duurde te lang', naam or k)
        uit.append({'key': k, 'name': naam, 'ok': False, 'why': 'De controle duurde hier te lang. Probeer deze klant apart.', 'new': [], 'local': [], 'servers': [], 'skip': [], 'exists': False, 'notes': [], 'unread': 0})
    return {'customers': uit, 'levels': {k: {'defer': v[0], 'deadline': v[1], 'grace': v[2]} for k, v in STANDEN.items()}, 'feature': FUNCTIE_UITSTEL, 'componentMissing': comp}


def _ring(stand: str, van: int, tot: int, drivers: bool) -> dict:
    uitstel, deadline, respijt = STANDEN[stand]
    return {'@odata.type': '#microsoft.graph.windowsUpdateForBusinessConfiguration', 'displayName': NAAM, 'description': UITLEG + ' Niet handmatig aanpassen.',
            'automaticUpdateMode': 'autoInstallAtMaintenanceTime', 'microsoftUpdateServiceAllowed': True, 'driversExcluded': not drivers,
            'qualityUpdatesDeferralPeriodInDays': uitstel, 'featureUpdatesDeferralPeriodInDays': FUNCTIE_UITSTEL, 'qualityUpdatesPaused': False, 'qualityUpdatesWillBeRolledBack': False, 'featureUpdatesPaused': False,
            'installationSchedule': {'@odata.type': '#microsoft.graph.windowsUpdateActiveHoursInstall', 'activeHoursStart': f'{van:02d}:00:00.0000000', 'activeHoursEnd': f'{tot:02d}:00:00.0000000'},
            'deadlineForQualityUpdatesInDays': deadline, 'deadlineForFeatureUpdatesInDays': 14, 'deadlineGracePeriodInDays': respijt, 'postponeRebootUntilAfterDeadline': False,
            'allowWindows11Upgrade': False, 'userPauseAccess': 'disabled', 'userWindowsUpdateScanAccess': 'enabled', 'updateNotificationLevel': 'defaultNotifications'}


def _uitzonderen(cx: Ctx, dev: list) -> str:
    """De groep met uitzonderingen precies gelijk maken aan dev; geeft het groep-id. Eerst erbij, dan pas eraf."""
    from . import h_winupdates as W
    dev = [d for d in dev if d['entraId']]
    gid, mis = W._groep(cx, dev, GROEP, UITLEG + ' Computers die al door Datto RMM of een andere ring worden bijgewerkt.')
    if mis:
        raise ApiFout(f'{_pl(len(mis))} kon niet worden uitgezonderd, dus is er niets ingesteld. ' + next(iter(mis.values())))
    goed = {d['entraId'] for d in dev}
    for m in W._nog_eens(lambda: cx.g.all(f'/groups/{gid}/members?$select=id')):
        if m['id'] not in goed:
            cx.g.delete(f"/groups/{gid}/members/{m['id']}/$ref")
    return gid


def _opnieuw_lezen(cx: Ctx, tid: str, uitgezonderd: set | None = None) -> None:
    """Na een wijziging de stand van deze klant in het overzicht bijwerken vanuit wat Microsoft nu teruggeeft."""
    from . import h_winupdates as W
    k = W._JOB['intune'].get(tid)
    if not k:
        return
    bron = bronnen(cx.g, PB.configs(cx.g))
    for r in bron:
        if r['name'] == NAAM and uitgezonderd is not None:   # groepsleden zijn bij Microsoft soms pas later overal zichtbaar
            r['out'] = set(uitgezonderd)
    k['bron'], k['ring'] = bron, [r['name'] for r in bron]
    toepassen(k['devices'], bron)


def ring_zetten(cx: Ctx, body: dict, gid: str) -> None:
    """De update-ring van de app maken of bijwerken: voor alle apparaten, min de groep met uitzonderingen."""
    from . import h_winupdates as W
    g = cx.g
    oud = next((x for x in PB.configs(g) if _is_ring(x) and x.get('displayName') == NAAM), None)
    if oud:
        g.patch(f"{PAD}/{oud['id']}", body)
    pid = oud['id'] if oud else g.post(PAD, body)['id']
    try:
        W._nog_eens(lambda: g.post(f'{PAD}/{pid}/assign', {'assignments': [
            {'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}},
            {'target': {'@odata.type': '#microsoft.graph.exclusionGroupAssignmentTarget', 'groupId': gid}}]}))
    except ApiFout:
        if not oud:   # niets half achterlaten
            g.delete(f'{PAD}/{pid}')
        raise


def _ring_weg(cx: Ctx) -> None:
    """Alleen wat de app zelf maakte: de eigen ring en de groep met uitzonderingen."""
    for x in PB.configs(cx.g):
        if _is_ring(x) and x.get('displayName') == NAAM:
            cx.g.delete(f"{PAD}/{x['id']}")
    for x in cx.g.all(f"/groups?$filter=displayName eq '{GROEP}'&$select=id,displayName"):
        if x.get('displayName') == GROEP:
            cx.g.delete(f"/groups/{x['id']}")


def _methode(b: dict) -> str:
    m = str(b.get('method') or '')
    if m and m not in METHODEN:
        raise ApiFout('Kies Intune of Datto RMM.')
    return m


def _een(staat, tid: str, body: dict, methode: str = '') -> int:
    from . import h_winupdates as W
    from .h_intune import _probeer
    cx = W._open(staat, tid, _org(tid)['name'])
    _opnieuw_lezen(cx, tid)   # vers: een collega kan net een ring hebben gemaakt
    o = _org(tid)
    wel, niet = _verdeel(o, methode)
    if methode == 'datto' and not wel:   # alles gaat via Datto: de ring van de app is niet meer nodig
        _probeer(cx, lambda: _ring_weg(cx))
        _opnieuw_lezen(cx, tid)
        return 0
    if any(not d['entraId'] and d['beheer'] == 'datto' for d, _ in niet):
        raise ApiFout('Een computer met Datto-patchbeheer staat niet goed in Entra en is niet uit te zonderen.')
    if not wel and not any(r['name'] == NAAM for r in W._JOB['intune'][tid].get('bron') or []):
        raise ApiFout('Hier is niets in te stellen: elke computer in Intune wordt al bijgewerkt.')
    g = cx.g
    gid = _probeer(cx, lambda: _uitzonderen(cx, [d for d, _ in niet]))

    _probeer(cx, lambda: ring_zetten(cx, body, gid))
    _opnieuw_lezen(cx, tid, {d['entraId'] for d, _ in niet if d['entraId']})
    if NAAM not in W._JOB['intune'][tid]['ring']:
        raise ApiFout('Microsoft heeft de instelling niet overgenomen. Probeer het over een paar minuten opnieuw.')
    W._sync(g, wel)
    return len(wel)


def _klant_instellen(staat, key: str, body: dict, rij: dict, instel: str, comp: str, stap=None) -> str:
    """Intune en Datto samen voor een klant; geeft de uitslag in gewone taal, of een fout."""
    from . import h_winupdates as W
    o = _org(key)
    stap = stap or (lambda *a: None)
    PB.haal([d['uid'] for d in o['devices'] if PB.onzeker(d)], 1500, stap=lambda n, t: stap(f'Patchbeleid in Datto RMM lezen: {n} van {t} computers', 0.3 + 0.4 * n / t))
    o = _org(key)
    delen, methode = [], rij.get('method') or ''
    if methode == 'datto' and comp and _lokaal(o, rij['server'] != 'nee', True, methode, True):   # eerst weten dat Datto het kan overnemen, dan pas iets in Intune weghalen
        raise ApiFout("Nog niet ingesteld: het component 'Windows-updatebeheer' staat nog niet klaar in Datto. Er is niets gewijzigd.")
    stap('Update-ring in Intune instellen', 0.75)
    terug = [d for d in o['devices'] if methode == 'intune' and d['iid'] and not d['server'] and d['beheer'] == 'lokaal' and not (d.get('lokaal') or {}).get('home')]
    if o['tid'] and (_verdeel(o, methode)[0] or NAAM in (W._JOB['intune'].get(o['tid']) or {}).get('ring', [])):
        n = _een(staat, o['tid'], body, methode)
        if n or methode != 'datto':
            delen.append(f'Via Intune ingesteld voor {_pl(n)}.')
            rij['intune'] = True
        else:
            delen.append('De update-ring van de app in Intune is weggehaald.')
    dev = _lokaal(_org(key), rij['server'] != 'nee', True, methode)
    if dev and comp:
        raise ApiFout((' '.join(delen) + ' ' if delen else '') + f"{_pl(len(dev))} via Datto RMM nog niet: het component 'Windows-updatebeheer' staat nog niet klaar in Datto.")

    def zet_(doc):
        al = doc.setdefault('beheer', {})
        for k in [k for k, r in al.items() if k != o['key'] and o['tid'] and r.get('tid') == o['tid']]:
            al.pop(k)
        al[o['key']] = {**rij, 'tid': o['tid']}
        LO.zet_klaar(doc, dev, 'aan', instel)
        LO.zet_klaar(doc, terug, 'uit')   # die doet Intune voortaan
    W._doc_zetten(zet_)
    if dev:
        uit_ = sum(1 for d in dev if not d['online'])
        delen.append(f"Via Datto RMM klaargezet voor {_pl(len(dev))}" + (f"; {uit_} daarvan {'staat' if uit_ == 1 else 'staan'} nu uit en {'volgt' if uit_ == 1 else 'volgen'} vanzelf zodra {'hij' if uit_ == 1 else 'ze'} online {'is' if uit_ == 1 else 'zijn'}." if uit_ else '.'))
    return ' '.join(delen) or 'Alles werd al bijgewerkt; nieuwe computers vallen er voortaan vanzelf onder.'


@api('wu.beheer.zet')
def zet(c: Ctx, b: dict) -> dict:
    """{keys, level: snel|normaal|rustig, from, to (werktijd, hele uren), drivers, server: 'nee' | 'dag-uur', method: intune|datto}: patchbeheer instellen of aanpassen."""
    _eis(c)
    from . import h_winupdates as W
    from .h_omgevingen import _wie
    stand, server = str(b.get('level') or ''), str(b.get('server') or 'nee')
    try:
        van, tot = int(b.get('from')), int(b.get('to'))
    except (TypeError, ValueError):
        van = tot = -1
    if stand not in STANDEN:
        raise ApiFout('Kies hoe snel de updates moeten komen.')
    if not (0 <= van < tot <= 23 and tot - van <= 18):
        raise ApiFout('De werktijd klopt niet: het begin moet voor het einde liggen en hooguit 18 uur duren.')
    if server != 'nee' and not re.fullmatch(r'[0-7]-(\d|1\d|2[0-3])', server):
        raise ApiFout('Kies een dag en een uur voor de servers.')
    keys = list(dict.fromkeys(str(t) for t in b.get('keys') or []))
    if not keys:
        raise ApiFout('Kies minimaal één klant.')
    if W._JOB['bezig']:
        raise ApiFout('De stand van alle klanten wordt nog opgehaald. Wacht tot dat klaar is.')
    methode = _methode(b)
    namen = {t: _org(t)['name'] for t in keys}
    drivers = b.get('drivers') is not False
    body = _ring(stand, van, tot, drivers)
    instel = ';'.join(str(x) for x in (*STANDEN[stand], van, tot, 'ja' if drivers else 'nee', server))
    rij = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'by': _wie() or str((c.staat.auth.account or {}).get('name') or ''), 'level': stand, 'from': van, 'to': tot, 'drivers': drivers, 'server': server, 'set': instel, 'method': methode}
    comp = W._component_stand(LO.COMPONENT)[1]
    with W._lock:
        if W._FORCEER['bezig']:
            raise ApiFout('Er wordt al iets klaargezet. Wacht tot dat klaar is.')
        W._FORCEER.update(bezig=True, tekst='Voorbereiden', klaar=0, totaal=len(keys), fout='', ronde='', wat='klanten', uitslag=[])
    staat = c.staat

    def alles():
        uitslag = []
        try:
            with _BIJ:
                for t in keys:
                    W._FORCEER['tekst'] = namen[t]
                    try:
                        tekst = _klant_instellen(staat, t, body, dict(rij), instel, comp)
                        uitslag.append({'name': namen[t], 'ok': True, 'text': tekst})
                        log.info('Updatebeheer bij %s (%s): %s', namen[t], stand, tekst)
                    except Exception as e:  # noqa: BLE001
                        log.warning('Updatebeheer bij %s: %s', namen[t], str(e)[:300])
                        uitslag.append({'name': namen[t], 'ok': False, 'text': W._leesbaar(str(e)) if 'Datto' not in str(e) else str(e)[:300]})
                    W._FORCEER['klaar'] += 1
            LO.sturen(staat)
        finally:
            W._FORCEER.update(bezig=False, tekst='', uitslag=uitslag)
    threading.Thread(target=alles, daemon=True, name='wubeheer').start()
    c.L(f'Patchbeheer instellen bij {len(keys)} klant(en) gestart.')
    return {'customers': len(keys)}


@api('wu.beheer.uit')
def uit(c: Ctx, b: dict) -> dict:
    """{key}: het updatebeheer van de app bij deze klant weghalen (alleen wat de app zelf heeft gemaakt)."""
    _eis(c)
    from . import h_winupdates as W
    if W._FORCEER['bezig'] or W._JOB['bezig']:
        raise ApiFout('Er loopt nog iets op de achtergrond. Probeer het daarna opnieuw.')
    o = _org(str(b.get('key') or ''))
    tid = o['tid']
    with _BIJ:
        if tid:
            cx = W._open(c.staat, tid, o['name'])
            _ring_weg(cx)
            _opnieuw_lezen(cx, tid)

        def weg(doc):
            al = doc.get('beheer') or {}
            for k in [k for k, r in al.items() if k == o['key'] or tid and r.get('tid') == tid]:
                al.pop(k)
            LO.zet_klaar(doc, [d for d in o['devices'] if d['uid'] and d.get('lokaal')], 'uit')
        W._doc_zetten(weg)
    LO.sturen(c.staat)
    c.L(f"Patchbeheer gestopt bij {o['name']}.")
    return {'ok': True}


@api('wu.beheer.nvt')
def nvt(c: Ctx, b: dict) -> dict:
    """{key, reason}: bij deze klant beheren wij geen computers (lege reden = toch wel)."""
    _eis(c)
    from . import h_winupdates as W
    from .h_omgevingen import _wie
    key, reden = str(b.get('key') or ''), str(b.get('reason') or '').strip()[:200]
    if not key or reden and len(reden) < 5:
        raise ApiFout('Schrijf kort op waarom wij hier geen updates beheren.')

    def zet_(doc):
        al = doc.setdefault('nvt', {})
        if reden:
            al[key] = {'at': datetime.now().strftime('%d-%m-%Y'), 'by': _wie() or '', 'reason': reden}
        else:
            al.pop(key, None)
    W._doc_zetten(zet_)
    return {'ok': True}


@api('wu.beheer.lezen')
def lezen(c: Ctx, b: dict) -> dict:
    """{tid}: rechten bij deze klant aanvullen en Intune opnieuw lezen."""
    _zet_auth(c)
    from . import h_winupdates as W
    from .h_intune import _probeer
    tid = str(b.get('tid') or '')
    f = W._JOB['fouten'].get(tid)
    if not f:
        raise ApiFout('Deze klant is al gelezen. Kies Vernieuwen.')
    k = {'id': tid, 'name': f['name']}
    try:
        cx = W._open(c.staat, tid, f['name'])
        _probeer(cx, lambda: cx.g.get('/deviceManagement/managedDevices?$top=1&$select=id'))
    except Exception as e:  # noqa: BLE001
        log.info('Updatebeheer: toegang herstellen bij %s: %s', f['name'], str(e)[:200])
    W._lees(c.staat, k, W._JOB['fouten'], W._JOB['zonder'])
    nog = W._JOB['fouten'].get(tid)
    return {'ok': not nog, 'text': nog['text'] if nog else ''}


# ---------------------------------------------------------------- bijhouden
def bijhouden(staat) -> None:
    """Na het ophalen: uitzonderingen gelijk houden met Datto, alleen bij klanten waar dit hier is ingesteld."""
    from . import h_winupdates as W
    if not is_directie(staat):
        return

    def loop():
        for _ in range(360):   # eerst moet het patchbeleid uit Datto bekend zijn
            if not PB.stand()['busy']:
                break
            time.sleep(5)
        if PB.stand()['busy'] or PB.stand()['error'] or W._JOB['dattoFout'] or W._JOB['datto'] is None or W._JOB['bezig'] or W._FORCEER['bezig']:
            return
        with _BIJ:
            for key, r in list((W._doc(True).get('beheer') or {}).items()):
                try:
                    o = _org(key)
                except ApiFout:
                    continue   # nu niet in beeld (klant weg, of niet te lezen)
                tid = o['tid']
                try:
                    eigen = next((x for x in (W._JOB['intune'].get(tid) or {}).get('bron') or [] if x['name'] == NAAM), None)
                    if eigen:
                        _, niet = _verdeel(o, r.get('method') or '')
                        nodig = {d['entraId'] for d, _ in niet if d['entraId']}
                        if nodig != eigen['out']:
                            cx = W._open(staat, tid, o['name'])
                            _uitzonderen(cx, [d for d, _ in niet])
                            _opnieuw_lezen(cx, tid, nodig)
                            log.info('Updatebeheer bij %s: uitzonderingen bijgewerkt (%d)', o['name'], len(nodig))
                            o = _org(key)
                    nieuw = [d for d in _lokaal(o, r.get('server', 'nee') != 'nee', False, r.get('method') or '') if not d['lokaal']]
                    dubbel = [d for d in o['devices'] if (d['lokaal'] or {}).get('mode') == 'aan' and d['beheer'] in ('datto', 'intune') and not PB.onzeker(d)]
                    if nieuw or dubbel:
                        def zet_(doc, nieuw=nieuw, dubbel=dubbel, r=r):
                            LO.zet_klaar(doc, nieuw, 'aan', r['set'])
                            LO.zet_klaar(doc, dubbel, 'uit')
                        W._doc_zetten(zet_)
                        log.info('Updatebeheer bij %s: %d nieuw, %d nu door Datto of Intune', o['name'], len(nieuw), len(dubbel))
                except Exception as e:  # noqa: BLE001
                    log.warning('Updatebeheer bijhouden bij %s: %s', o['name'], str(e)[:200])
        LO.sturen(staat)
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='wubijhouden').start()
