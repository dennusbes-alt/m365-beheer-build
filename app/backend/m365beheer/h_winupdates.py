"""Bewaking > Windows-updates: van alle klanten zien welke computers een beveiligingsupdate missen, en die update forceren.

- Overzicht (achtergrondklus, alleen in het geheugen): Intune per klant (managedDevices: exact patchniveau, Entra-lidmaatschap, licentie)
  en Datto RMM (alle sites in een keer: patchstatus, herstart nodig, online). Computers worden op naam samengevoegd, binnen dezelfde
  organisatie (Autotask-bedrijf), anders alleen als de naam bij alle klanten maar een keer voorkomt.
- Maatstaf = de updatecatalogus van Microsoft (Graph beta windowsUpdateCatalogItems: per update het patchniveau per Windows-versie),
  niet het nieuwste apparaat van de klant zelf. Zonder catalogus: het hoogste patchniveau bij alle klanten samen.
- Patchbeheer van Datto RMM is leidend (h_wupatch.py): op zulke computers nooit Intune, en forceren alleen met `policy` (spoed), via Datto.
- Forceren (alleen directie), per computer een route:
    intune  versneld beleid (windowsQualityUpdateProfiles, Expedite) op een eigen groep met precies de gekozen computers; gaat voor het
            uitstel in update-ringen. Vereist Intune, Entra (hybrid) joined en een licentie met `PLAN` (o.a. Business Premium, E3, E5).
    datto   component 'Windows-update forceren' (server/datto/Windows-update-forceren.ps1) als quickjob, alleen op computers die online zijn.
  Servers, prive-apparaten via Intune en te oude Windows-versies worden nooit geforceerd. De server bepaalt de route zelf opnieuw
  (nooit wat de interface meestuurt).
- Vooraf (`wu.vooraf`): per klant nagaan of Intune en Datto het ook echt accepteren, voordat er iets verandert. Weigert Intune alsnog,
  dan neemt Datto die computers over (als ze daar online zijn).
- Windows 10 naar 11 (h_win11.py): eigen route (`via11`), alleen computers die aan de vereisten voldoen.
- Rondes (wie, wanneer, welke update, welke computers; kind update / w11 / w11check) staan gedeeld in 'windows-updates' (laatste 12),
  samen met de uitkomst van de controle op Windows 11 via Datto ('w11' per apparaat).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta

from .clients import ApiFout, Draden as ThreadPoolExecutor, achtergrond_fn, ms_tekst, parallel
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .h_compliance import WINDOWS, _dt, _versie
from .rechten import is_directie
from . import h_patchstand as PS, h_wubeheer as BH, h_wulokaal as LO, h_wumeting as MT, h_wupatch as PB

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
PROFIEL = BETA + '/deviceManagement/windowsQualityUpdateProfiles'
PLAN = '7bf960f6-2cd9-443a-8046-5dbff9558365'   # WINDOWSUPDATEFORBUSINESS_DEPLOYMENTSERVICE (Business Premium, E3, E5, A3, A5)
SLEUTEL = 'windows-updates'
VOORVOEGSEL = 'Justdata versnelde Windows-update'
COMPONENT = re.compile(r'windows[\s-]*update[\s-]*forceren', re.I)
INTUNE_ROLLEN = {'3a2c62db-5318-420d-8d74-23affee5d9d5', '62e90394-69f5-4237-9190-012177145e10'}   # Intune Administrator, Global Administrator
WEG_DAGEN = 14     # zo lang niet gezien = 'lang niet online'
SCRIPT = 'Windows-update-forceren.ps1'
MAANDEN = 'januari februari maart april mei juni juli augustus september oktober november december'.split()

_JOB: dict = {'bezig': False, 'start': 0.0, 'eind': 0.0, 'totaal': 0, 'klaar': 0, 'nu': '', 'intune': {}, 'datto': None, 'dattoFout': '',
              'fouten': {}, 'zonder': {}, 'catalogus': [], 'versies': []}
_FORCEER: dict = {'bezig': False, 'tekst': '', 'klaar': 0, 'totaal': 0, 'fout': '', 'ronde': '', 'wat': 'computers', 'uitslag': []}
_DATTO_BUILD: dict = {}    # uid -> (build, ubr) uit de uitvoer van het component
_ONBEKEND = 'unknown quality update release'
_GEWEIGERD: dict = {}      # update die Intune (nog) niet versneld aanbiedt -> wanneer gemerkt
WEIGER_SEC = 6 * 3600      # daarna weer proberen: Microsoft voegt hem meestal binnen een paar dagen toe
_lock = threading.Lock()
_schrijf = threading.Lock()


def vergeet() -> None:
    """Bij afmelden: niets van klanten in het geheugen laten staan."""
    _JOB.update(intune={}, datto=None, dattoFout='', fouten={}, zonder={}, catalogus=[], versies=[], eind=0.0, totaal=0, klaar=0)
    _DATTO_BUILD.clear()
    PB.vergeet()
    PS.vergeet()


# ---------------------------------------------------------------- ophalen
def _catalogus(g) -> list[dict]:
    """Beveiligingsupdates uit de catalogus van Microsoft, nieuwste eerst: [{release, name, kb, expedite, builds: {build: [ubr, ...]}}]."""
    per: dict = {}
    alles = g.all(BETA + '/deviceManagement/windowsUpdateCatalogItems')
    from .h_win11 import versies
    _JOB['versies'] = versies(alles)
    for x in alles:
        if 'quality' not in str(x.get('@odata.type') or 'quality').lower() or str(x.get('classification') or 'security').lower() != 'security':
            continue
        dag = str(x.get('releaseDateTime') or '')[:10]
        if len(dag) != 10:
            continue
        r = per.setdefault(dag, {'release': dag, 'name': f'Beveiligingsupdate van {int(dag[8:])} {MAANDEN[int(dag[5:7]) - 1]} {dag[:4]}', 'kb': [], 'expedite': False, 'builds': {}})
        r['expedite'] = r['expedite'] or bool(x.get('isExpeditable'))
        if x.get('kbArticleId'):
            r['kb'].append(str(x['kbArticleId']))
        for p in x.get('productRevisions') or []:
            o = p.get('osBuild') or {}
            if o.get('buildNumber') and o.get('updateBuildRevision'):
                r['builds'].setdefault(int(o['buildNumber']), set()).add(int(o['updateBuildRevision']))
            kb = (p.get('knowledgeBaseArticle') or {}).get('articleId')
            if kb:
                r['kb'].append(str(kb))
    uit = []
    for r in per.values():
        if r['builds']:
            uit.append({**r, 'kb': sorted({'KB' + m[1] for m in (re.fullmatch(r'(?:KB)?(\d{6,8})', k.strip(), re.I) for k in r['kb']) if m}), 'builds': {b: sorted(u) for b, u in r['builds'].items()}})
    return sorted(uit, key=lambda r: r['release'], reverse=True)


def _open(staat, tid: str, naam: str) -> Ctx:
    """Verbinding met een klant (opent hem zo nodig, zonder browserlogin)."""
    from .h_automatisering import _klant_openen
    return Ctx(staat, 'wu', _klant_openen(staat, tid, naam).id)


class GeenIntune(Exception):
    """De klant heeft geen Intune: geen fout, de computers komen dan uit Datto."""


def _geen_intune(tekst: str) -> bool:
    return 'not applicable to target tenant' in tekst.lower()


def _leesbaar(tekst: str) -> str:
    t = tekst.lower()
    if 'forbidden' in t or 'not authorized' in t or 'unauthorized' in t or '403' in t:
        return 'Geen rechten voor Intune bij deze klant (de GDAP-relatie mist waarschijnlijk de rol Intune Administrator).'
    return tekst[:160]


def _intune_klant(staat, k: dict) -> dict:
    from . import h_win11 as W11
    g = _open(staat, k['id'], k['name']).g
    vraag = {
        'dev': lambda: g.all("/deviceManagement/managedDevices?$filter=operatingSystem eq 'Windows'&$select=id,deviceName,operatingSystem,osVersion,"
                             'userId,userDisplayName,userPrincipalName,lastSyncDateTime,azureADDeviceId,managedDeviceOwnerType,model,manufacturer'),
        'entra': lambda: g.all('/devices?$select=id,deviceId,displayName,operatingSystem,trustType&$top=999'),
        'sku': lambda: g.all('/subscribedSkus'),
        'w11': lambda: W11.geschikt(g),
        'ring': lambda: PB.configs(g),
    }
    if not _JOB['catalogus']:
        vraag['cat'] = lambda: _catalogus(g)
    r = parallel(vraag)
    if isinstance(r.get('cat'), list) and r['cat'] and not _JOB['catalogus']:
        _JOB['catalogus'] = r['cat']
    elif isinstance(r.get('cat'), Exception) and not _geen_intune(str(r['cat'])):
        log.info('Windows-updates: catalogus bij %s: %s', k['name'], str(r['cat'])[:160])
    if isinstance(r['dev'], Exception):
        if _geen_intune(str(r['dev'])):
            raise GeenIntune()
        raise ApiFout('Intune niet beschikbaar: ' + str(r['dev'])[:140])
    skus = r['sku'] if not isinstance(r['sku'], Exception) else None
    lic = None if skus is None else any(s.get('capabilityStatus') in ('Enabled', 'Warning') and any(p.get('servicePlanId') == PLAN for p in s.get('servicePlans') or [])
                                        for s in skus)
    entra = {str(e.get('deviceId') or '').lower(): e for e in r['entra']} if not isinstance(r['entra'], Exception) else {}
    w11 = r['w11'] if isinstance(r['w11'], dict) else {}
    per: dict = {}
    for d in r['dev']:
        if not str(d.get('operatingSystem') or '').lower().startswith('windows'):
            continue
        e = entra.get(str(d.get('azureADDeviceId') or '').lower()) or {}
        x = {'iid': d['id'], 'name': d.get('deviceName') or '', 'user': d.get('userDisplayName') or d.get('userPrincipalName') or '', 'osv': d.get('osVersion') or '',
             'last': d.get('lastSyncDateTime') or '', 'owner': str(d.get('managedDeviceOwnerType') or '').lower(), 'entraId': e.get('id') or '', 'userId': d.get('userId') or '',
             'trust': e.get('trustType') or '', 'os': e.get('operatingSystem') or 'Windows', 'model': ' '.join(str(v) for v in (d.get('manufacturer'), d.get('model')) if v),
             'w11': w11.get(d['id'])}
        oud = per.get(x['name'].lower())
        if not oud or x['last'] > oud['last']:   # opnieuw geinstalleerd: zelfde naam twee keer, de laatst geziene telt
            per[x['name'].lower()] = x
    bron = BH.bronnen(g, r['ring']) if isinstance(r['ring'], list) else None
    BH.toepassen(per.values(), bron or [])
    return {'devices': list(per.values()), 'lic': lic, 'bron': bron, 'ring': None if bron is None else [x['name'] for x in bron], 'meting': MT.meting(r['ring'], r['w11'])}


def _datto(vers: bool = True) -> list[dict]:
    from . import h_rmm as R
    from .h_apparatenrapport import _patch, _telt
    if not R._sleutels():
        raise ApiFout('Datto RMM is niet gekoppeld.')
    uit = []
    for d in R._apparaten(vers):
        if not _telt(d) or 'windows' not in str(d['os']).lower():
            continue
        try:
            b = R._bedrijf(d['siteUid'], d['site'])
        except Exception:  # noqa: BLE001
            b = None
        uit.append({'uid': d['uid'], 'name': str(d['name']), 'user': str(d['user'] or '').split('\\')[-1], 'os': str(d['os']), 'online': d['online'], 'lastMs': d['lastSeen'],
                    'patch': _patch(d), 'patchRaw': d['patch'], 'patchPend': d.get('patchPend') or 0, 'patchNot': d.get('patchNot') or 0, 'reboot': bool(d.get('reboot')), 'server': 'server' in f"{d['os']} {d['type']}".lower(),
                    'org': f"c{b['id']}" if b else f"s{d['siteUid']}", 'orgName': (b or {}).get('name') or d['site']})
    return uit


def _lees(staat, k: dict, fouten: dict, zonder: dict) -> None:
    """Een klant uit Intune lezen; het resultaat, de fout (met oorzaak) of 'geen Intune' vastleggen."""
    from .h_apparatenrapport import _org_van_tenant
    org, naam = f"t{k['id']}", k['name']
    try:
        org, naam = _org_van_tenant(k['id'], k['name'])
        if k.get('access', True) is False:
            raise ApiFout('Geen toegang: de GDAP-relatie mist de rol Application Administrator of is verlopen.')
        _JOB['intune'][k['id']] = {'name': k['name'], 'org': org, 'orgName': naam, **_intune_klant(staat, k)}
        fouten.pop(k['id'], None)
    except GeenIntune:
        zonder[k['id']] = {'name': k['name'], 'org': org, 'why': 'Gebruikt geen Intune'}
        fouten.pop(k['id'], None)
        _JOB['intune'].pop(k['id'], None)
    except Exception as e:  # noqa: BLE001
        log.info('Windows-updates bij %s niet gelezen: %s', k['name'], str(e)[:300])
        _JOB['intune'].pop(k['id'], None)
        soort, tekst = BH.waarom(staat, k, str(e))
        if soort == 'licentie':
            zonder[k['id']] = {'name': k['name'], 'org': org, 'why': tekst}
            fouten.pop(k['id'], None)
        else:
            fouten[k['id']] = {'name': k['name'], 'org': org, 'orgName': naam, 'kind': soort, 'text': tekst}


@api('wu.start')
def wu_start(c: Ctx, b: dict) -> dict:
    """{customers: [{id, name, access}]}: stand van alle klanten op de achtergrond ophalen (alleen lezen)."""
    _zet_auth(c)
    return ophalen(c.staat, [k for k in (b.get('customers') or []) if k.get('id')])


def ophalen(staat, klanten: list) -> dict:
    with _lock:
        if _JOB['bezig']:
            return _stand()
        _JOB.update(bezig=True, start=time.time(), totaal=len(klanten) + 1, klaar=0, nu='')
    fouten: dict = {}
    zonder: dict = {}

    def datto():
        _componenten_vers()
        try:
            _JOB['datto'], _JOB['dattoFout'] = _datto(), ''
        except Exception as e:  # noqa: BLE001
            _JOB['dattoFout'] = str(e)[:200]
        finally:
            _JOB['klaar'] += 1

    def een(k):
        try:
            _lees(staat, k, fouten, zonder)
        finally:
            _JOB['klaar'] += 1
            _JOB['nu'] = k['name']

    def alles():
        try:
            _JOB['catalogus'] = []   # elke keer vers: er kan een nieuwe update zijn
            for tid in set(_JOB['intune']) - {k['id'] for k in klanten}:
                _JOB['intune'].pop(tid, None)
            with ThreadPoolExecutor(max_workers=5, thread_name_prefix='winupd') as ex:
                f = ex.submit(achtergrond_fn(datto))
                list(ex.map(achtergrond_fn(een), klanten))
                f.result()
            PB.verrijken(_JOB['datto'])
            _jobs_bijwerken()
        except Exception as e:  # noqa: BLE001
            log.warning('Windows-updates ophalen: %s', e)
        finally:
            MT.automatisch(staat)   # start alleen een thread; voor 'bezig' uit gaat, zodat het scherm blijft volgen
            _JOB.update(bezig=False, eind=time.time(), fouten=fouten, zonder=zonder)
            BH.bijhouden(staat)
            PS.na_ophalen(staat)
            log.info('Windows-updates: Datto %d, Intune %d klant(en), %d zonder Intune, %d fout(en), catalogus %s', len(_JOB['datto'] or []), len(_JOB['intune']), len(zonder), len(fouten),
                     (_JOB['catalogus'] or [{}])[0].get('release') or 'niet beschikbaar')
    threading.Thread(target=alles, daemon=True, name='winupdates').start()
    return _stand()


def _stand() -> dict:
    return {'busy': _JOB['bezig'], 'total': _JOB['totaal'], 'done': _JOB['klaar'], 'now': _JOB['nu'], 'ready': bool(_JOB['eind']),
            'at': datetime.fromtimestamp(_JOB['eind']).strftime('%d-%m-%Y %H:%M') if _JOB['eind'] else '',
            'old': bool(_JOB['eind']) and time.time() - _JOB['eind'] > 3600, 'force': dict(_FORCEER), 'policy': PB.stand(), 'measure': MT.stand(), 'track': PS.stand()}


@api('wu.stand')
def wu_stand(c: Ctx, b: dict) -> dict:
    return _stand()


# ---------------------------------------------------------------- beoordelen
def _mag(r: dict) -> bool:
    """Is deze update versneld te installeren? De catalogus zegt soms ja terwijl Intune hem nog weigert (gezien bij 10-12-2026)."""
    return bool(r['expedite']) and time.time() - _GEWEIGERD.get(r['release'], 0) > WEIGER_SEC


def _vorige(rel: str) -> dict | None:
    """De nieuwste update voor `rel` die wel versneld kan, hooguit twee maanden ouder."""
    grens = (date.fromisoformat(rel) - timedelta(days=62)).isoformat()
    return next((x for x in _JOB['catalogus'] if grens <= x['release'] < rel and _mag(x)), None)


def _maatstaf(release: str = '') -> tuple[dict, dict | None]:
    """({build: [toegestane patchniveaus]}, update). Zonder catalogus: het hoogste niveau bij alle klanten samen."""
    cat = _JOB['catalogus']
    if cat:
        r = next((x for x in cat if x['release'] == release), None) or next((x for x in cat if _mag(x)), cat[0])
        return r['builds'], r
    hoog: dict = {}
    for k in _JOB['intune'].values():
        for d in k['devices']:
            v = _versie(d['osv'])
            if len(v) >= 4:
                hoog[v[2]] = max(hoog.get(v[2], 0), v[3])
    return {b: [u] for b, u in hoog.items()}, None


def _dagen(w) -> int | None:
    if isinstance(w, (int, float)) or str(w or '').isdigit():
        return max(0, int((time.time() - int(w) / 1000) // 86400)) if w else None
    d = _dt(w)
    return max(0, int((time.time() - d.timestamp()) // 86400)) if d else None


def _beoordeel(d: dict, ref: dict) -> None:
    """status: ok / behind / reboot / plan (komt vanzelf, zie _volgorde) / old (Windows-versie te oud) / unknown, met een reden in gewone taal."""
    v = tuple(d['v'])
    if len(v) >= 4:
        build, ubr = v[2], v[3]
        info = WINDOWS.get(build)
        d['release'] = info[0] if info else f'Windows (build {build})'
        d['build'] = f'{build}.{ubr}'
        if 10240 <= build < 20348 and not d['server'] and not (build in ref and ubr >= max(ref[build])):
            # ook als de catalogus nog een update voor Windows 10 heeft: die is er alleen met de betaalde verlenging (ESU)
            d['status'], d['reason'] = 'old', 'Windows 10 krijgt geen gewone updates meer (alleen met de betaalde verlenging van Microsoft).'
            return
        if build in ref:
            nodig = ref[build]
            # een hotpatch-computer heeft een lager nummer dat ook in de catalogus staat
            if ubr >= max(nodig) or ubr in nodig:
                d['status'], d['reason'] = 'ok', 'Deze update of een nieuwere staat erop.'
            elif d.get('reboot'):
                d['status'], d['reason'] = 'reboot', f'Wacht op een herstart (nu {build}.{ubr}, nodig {build}.{max(nodig)}).'
            else:
                d['status'], d['reason'] = 'behind', f'Nu {build}.{ubr}, nodig {build}.{max(nodig)}.'
            return
        if (info and info[2] < date.today().isoformat()) or (ref and build < min(ref)):
            d['status'], d['reason'] = 'old', f"{d['release']} krijgt deze update niet meer. Eerst naar een nieuwere Windows-versie."
        else:
            d['status'], d['reason'] = 'unknown', f"Voor {d['release']} staat deze update niet in de catalogus van Microsoft."
        return
    # alleen Datto: geen exact patchniveau bekend
    m = re.search(r'10\.0\.(\d{5})', d.get('osText') or '')
    bekend = WINDOWS.get(int(m[1])) if m and not d['server'] else None
    d['release'] = bekend[0] if bekend else re.sub(r'^Microsoft\s+|\s+10\.0\.\d{5}.*$', '', d.get('osText') or '') or 'Windows'
    d['build'] = m[1] if m else ''
    p = d.get('patch')
    if not d['server'] and re.search(r'windows (7|8|10)\b', d['release'], re.I):
        d['status'], d['reason'] = 'old', 'Deze Windows-versie krijgt geen gewone updates meer.'
    elif d.get('reboot'):
        d['status'], d['reason'] = 'reboot', 'Datto meldt dat deze computer opnieuw gestart moet worden.'
    elif p == 'ok':
        d['status'], d['reason'] = 'ok', 'Volledig bijgewerkt volgens Datto (exact patchniveau niet bekend).'
    elif p == 'achter':
        d['status'], d['reason'] = 'behind', 'Er staan updates klaar volgens Datto.'
    else:
        d['status'], d['reason'] = 'unknown', 'Datto heeft geen patchgegevens van deze computer, dus niet bekend wat er mist.'


GEWOON = 16   # dagen: zo lang mag een gewone uitrol duren (wachttijd, uiterste datum en respijt bij 'rustig' samen 15)


def _volgorde(d: dict, upd: dict | None, vorige: dict, sinds: int | None) -> None:
    """Mist hij de update, maar staat patchbeheer aan en is het nog op tijd? Dan 'plan' (komt vanzelf) in plaats van 'behind'.
    Op tijd: de nieuwste update is net uit en die van de maand ervoor staat erop, of patchbeheer is hier pas net ingesteld."""
    if d['status'] != 'behind' or d['beheer'] not in ('datto', 'intune', 'lokaal'):
        return
    uit = _dagen((upd or {}).get('release'))
    v = d['v']
    maand = len(v) >= 4 and v[2] in vorige and v[3] >= min(vorige[v[2]])
    wie = {'datto': 'Datto', 'intune': 'Intune', 'lokaal': 'De app' if (d.get('lokaal') or {}).get('home') else 'Windows zelf'}[d['beheer']]
    if uit is not None and uit <= GEWOON and (maand or len(v) < 4):
        d['status'], d['reason'] = 'plan', f"{wie} installeert dit vanzelf. De update is {'vandaag' if not uit else 'gisteren' if uit == 1 else f'{uit} dagen geleden'} uitgebracht."
    elif sinds is not None and sinds <= GEWOON:
        d['status'], d['reason'] = 'plan', f"{wie} werkt deze computer bij. Patchbeheer staat hier pas {'sinds vandaag' if not sinds else 'sinds gisteren' if sinds == 1 else f'{sinds} dagen'} aan. {d['reason']}"
    else:
        d['reason'] += f' {wie} had dit al moeten doen: kijk waarom het niet lukt.'


def _route(d: dict, lic, upd: dict | None, comp: str) -> None:
    """via: 'intune' / 'datto' / '' met uitleg waarom forceren niet kan (why)."""
    d['via'], d['why'] = '', ''
    if d['status'] == 'ok':
        return
    if d['status'] == 'held':
        d['why'] = 'Deze update wordt bewust tegengehouden. Geef hem eerst vrij.'
        return
    if d['server']:
        d['why'] = 'Server: bijwerken en herstarten plan je bij Servers.'
        return
    if d['status'] == 'old':
        d['why'] = 'Plan de upgrade naar Windows 11 in.' if d['w10'] else 'Windows-versie te oud: eerst upgraden.'
        return
    redenen = []
    if d['beheer'] == 'datto':   # nooit Intune eroverheen; alleen met spoed (policy) en dan via Datto
        if comp and d['online']:
            d['via'] = 'datto'
        else:
            d['why'] = 'Datto-patchbeheer regelt dit. Met spoed nu installeren kan niet: ' + ('de computer staat uit of is offline.' if comp else "het Datto-component 'Windows-update forceren' is nog niet klaargezet.")
        return
    if d['iid']:
        if d['owner'] == 'personal':
            redenen.append('privéapparaat')
        elif lic is False:
            redenen.append('geen licentie voor versneld updaten (Business Premium, E3 of E5)')
        elif not d['entraId'] or d['trust'] not in ('AzureAd', 'ServerAd'):
            redenen.append('niet gekoppeld aan Entra (joined of hybride)')
        elif not upd or not upd['expedite']:
            redenen.append('deze update is bij Microsoft niet te versnellen')
        else:
            d['via'] = 'intune'
            return
    else:
        redenen.append('niet in Intune')
    if d['uid'] and d['owner'] != 'personal':
        if not comp:
            redenen.append("het Datto-component 'Windows-update forceren' is nog niet klaargezet")
        elif not d['online']:
            redenen.append('staat uit of is offline (Datto)')
        else:
            d['via'] = 'datto'
            return
    elif not d['uid']:
        redenen.append('niet in Datto RMM')
    d['why'] = (redenen[0][:1].upper() + redenen[0][1:] + (', ' + ', '.join(redenen[1:]) if redenen[1:] else '') + '.')


def _component_stand(naam: re.Pattern = COMPONENT) -> tuple[str, str]:
    """(uid, '') als het Datto-component klaar is voor gebruik, anders ('', wat er mist)."""
    from .h_omgevingen import _componentenlijst
    heet, nodig = ('Windows-update forceren', ('RebootHours',)) if naam is COMPONENT else ('Justdata Patchbeheer', ('Mode', 'When', 'Update')) if naam is PS.COMPONENT else ('Windows-updatebeheer', ('Mode', 'Settings')) if naam is LO.COMPONENT else ('Windows 11-upgrade', ('Mode', 'Version', 'StartAt'))
    try:
        x = next((x for x in _componentenlijst() if naam.search(x['name'])), None)
    except Exception as e:  # noqa: BLE001
        log.info('Datto-component zoeken: %s', str(e)[:120])
        return '', 'De componenten van Datto RMM zijn niet op te vragen.'
    if not x:
        return '', f"Niet gevonden in Datto RMM; de naam moet '{heet}' zijn."
    mist = [v for v in nodig if v.lower() not in {str(y).lower() for y in x.get('variables') or []}]
    return ('', f"Aangemaakt, maar zonder de variabele {' en '.join(mist)}.") if mist else (x['uid'], '')


def _componenten_vers() -> None:
    """De componentenlijst wordt 5 minuten onthouden; na aanmaken in Datto moet de melding meteen weg kunnen."""
    from .h_omgevingen import _componentenlijst
    try:
        _componentenlijst(True)
    except Exception as e:  # noqa: BLE001
        log.info('Datto-componenten verversen: %s', str(e)[:120])


def _component(naam: re.Pattern = COMPONENT) -> str:
    return _component_stand(naam)[0]


def _organisaties(release: str = '') -> tuple[list[dict], dict | None, str]:
    ref, upd = _maatstaf(release)
    from . import h_win11 as W11
    comp = _component() if _JOB['datto'] else ''
    comp11 = _component(W11.COMPONENT) if _JOB['datto'] else ''
    try:
        doc = _doc()
    except Exception:  # noqa: BLE001
        doc = {}
    gecontroleerd, lokaal = doc.get('w11') or {}, LO.home_omzetten(doc.get('lokaal') or {}) if comp else doc.get('lokaal') or {}
    orgs: dict = {}
    datto = list(_JOB['datto'] or [])
    per_org: dict = {}
    per_naam: dict = {}
    for x in datto:
        per_org.setdefault((x['org'], x['name'].lower()), x)
        per_naam.setdefault(x['name'].lower(), []).append(x)
    intune = [(tid, k, d) for tid, k in list(_JOB['intune'].items()) for d in k['devices']]
    aantal: dict = {}
    for _, _, d in intune:
        aantal[d['name'].lower()] = aantal.get(d['name'].lower(), 0) + 1
    gebruikt = set()
    for tid, k in list(_JOB['intune'].items()):
        orgs.setdefault(k['org'], {'key': k['org'], 'name': k['orgName'], 'tid': tid, 'lic': k['lic'], 'ring': k.get('ring'), 'devices': []})
    for tid, k, d in intune:
        n = d['name'].lower()
        x = per_org.get((k['org'], n))
        if not x and aantal[n] == 1 and len(per_naam.get(n) or []) == 1:
            x = per_naam[n][0]
        if x:
            gebruikt.add(x['uid'])
        o = orgs[k['org']]
        o['devices'].append({'id': 'i' + d['iid'], 'iid': d['iid'], 'uid': x['uid'] if x else '', 'tid': tid, 'name': d['name'], 'user': d['user'], 'owner': d['owner'],
                             'entraId': d['entraId'], 'userId': d.get('userId', ''), 'rings': d.get('rings') or [], 'trust': d['trust'], 'model': d['model'], 'w11': d.get('w11'), 'v': _versie(d['osv']), 'online': x['online'] if x else None,
                             'reboot': bool(x and x['reboot']), 'patch': x['patch'] if x else '', **({k2: x[k2] for k2 in ('patchRaw', 'patchPend', 'patchNot')} if x else {}), 'server': bool(x and x['server']) or 'server' in d['os'].lower(),
                             'days': min([z for z in (_dagen(d['last']), _dagen(x['lastMs']) if x else None, 0 if x and x['online'] else None) if z is not None], default=None)})
    for x in datto:
        if x['uid'] in gebruikt:
            continue
        o = orgs.setdefault(x['org'], {'key': x['org'], 'name': x['orgName'], 'tid': '', 'lic': None, 'ring': None, 'devices': []})
        m = re.search(r'10\.0\.(\d{5})(?:\.(\d+))?', x['os'])
        o['devices'].append({'id': 'd' + x['uid'], 'iid': '', 'uid': x['uid'], 'tid': '', 'name': x['name'], 'user': x['user'], 'owner': '', 'entraId': '', 'trust': '',
                             'model': '', 'osText': x['os'], 'v': (10, 0, int(m[1]), int(m[2])) if m and m[2] else (), 'online': x['online'], 'reboot': x['reboot'],
                             'patch': x['patch'], **{k2: x[k2] for k2 in ('patchRaw', 'patchPend', 'patchNot')}, 'server': x['server'], 'days': 0 if x['online'] else _dagen(x['lastMs'])})
    # zelfde klant uit Intune en uit Datto (nog niet aan hetzelfde Autotask-bedrijf gekoppeld): een regel
    op_naam: dict = {}
    for sleutel in sorted(orgs, key=lambda x: not orgs[x]['tid']):
        o = orgs[sleutel]
        eerste = op_naam.setdefault(BH.sleutelnaam(o['name']), o)
        if eerste is not o and not o['tid']:
            eerste['devices'] += o['devices']
            o['devices'] = []
    al_uit = [r for r in _JOB['catalogus'] if upd and r['release'] < upd['release'] and (_dagen(r['release']) or 0) - (_dagen(upd['release']) or 0) >= 20]
    vorige = al_uit[0]['builds'] if al_uit else {}
    dicht = {f.get('org') for f in _JOB['fouten'].values()} | {BH.sleutelnaam(f['name']) for f in _JOB['fouten'].values()}
    PB.sites(datto)
    for o in orgs.values():
        blind = not o['tid'] and (o['key'] in dicht or BH.sleutelnaam(o['name']) in dicht)   # klant heeft misschien Intune, maar dat is niet te lezen
        _van_klant = BH._van(doc, o) or {}
        gezet = _van_klant.get('at')
        sinds = _dagen('-'.join(reversed(str(gezet)[:10].split('-')))) if gezet else None   # bewaard als dd-mm-jjjj
        for d in o['devices']:
            vers = _DATTO_BUILD.get(d['uid'])
            if vers and (len(d['v']) < 4 or (vers[0], vers[1]) > (d['v'][2], d['v'][3])):   # net gemeten door het component
                d['v'] = (10, 0, *vers)
            PS.versie(d)
            build = d['v'][2] if len(d['v']) > 2 else 0
            tekst = d.get('osText') or ''
            m = re.search(r'10\.0\.(\d{5})', tekst)
            build = build or (int(m[1]) if m else 0)
            d['w10'] = not d['server'] and (10240 <= build < 22000 if build else bool(re.search(r'windows 10\b', tekst, re.I)))
            d['ltsc'] = 'ltsc' in tekst.lower() or 'ltsb' in tekst.lower()
            _beoordeel(d, ref)
            if d['server']:
                PS.beoordeel_server(d)
            d['m'] = PS.kort(d)
            d['lokaal'] = lokaal.get(d['uid']) if d['uid'] else None
            PB.bepaal(d, o['ring'], blind)
            if d['server']:
                PS.volgorde_server(d)
            else:
                _volgorde(d, upd, vorige, sinds)
            PS.beoordeel_held(d, upd)
            d['when'] = BH.moment(d, _van_klant)
            d['wacht'] = d['beheer'] == 'geen' and (d.get('lokaal') or {}).get('mode') == 'aan' and d['lokaal'].get('s') != 'fout'   # ingesteld, wacht tot hij online is
            lic = (_JOB['intune'].get(d['tid']) or {}).get('lic', o['lic']) if d['tid'] else o['lic']   # twee tenants bij een bedrijf: de licentie van de eigen tenant telt
            _route(d, lic, upd, comp)
            d['meting'] = (_JOB['intune'].get(d['tid']) or {}).get('meting', '') if d['iid'] else ''
            W11.route(d, lic, comp11, gecontroleerd.get(d['uid']) if d['uid'] else None)
            d['away'] = d['days'] is None or d['days'] > WEG_DAGEN
            d.pop('v')
        o['devices'].sort(key=lambda d: ({'behind': 0, 'reboot': 1, 'old': 2, 'held': 3, 'plan': 4, 'unknown': 5, 'ok': 6}[d['status']], d['server'], d['name'].lower()))
        o['n'] = _tel(o['devices'])
        o.pop('ring', None)
    lijst = [o for o in orgs.values() if o['devices']]
    lijst.sort(key=lambda o: (-(o['n']['behind'] + o['n']['reboot']), -o['n']['old'], o['name'].lower()))
    return lijst, upd, comp


MIST = ('behind', 'reboot', 'plan')   # heeft de gekozen update nog niet


def _tel(dev: list) -> dict:
    n = {s: sum(1 for d in dev if d['status'] == s) for s in ('ok', 'plan', 'behind', 'reboot', 'old', 'unknown', 'held')}
    return {**n, 'total': len(dev), 'w10': sum(1 for d in dev if d['w10']), 'w11': sum(1 for d in dev if d['w10'] and d['elig'] == 'ja'),
            'w11plan': sum(1 for d in dev if d['via11']), 'away': sum(1 for d in dev if d['status'] != 'ok' and d['away']), 'force': sum(1 for d in dev if d['via'] and d['beheer'] != 'datto' and d['status'] in MIST),
            'geen': sum(1 for d in dev if d['beheer'] == 'geen'), 'patch': sum(1 for d in dev if d['beheer'] == 'datto'), 'dubbel': sum(1 for d in dev if d['dubbel']),
            'intune': sum(1 for d in dev if d['via'] == 'intune' and d['status'] in MIST), 'datto': sum(1 for d in dev if d['via'] == 'datto' and d['status'] in MIST)}


INTERN = ('lokaal', 'entraId', 'userId', 'trust', 'patch', 'patchRaw', 'patchPend', 'patchNot', 'osText', 'iid', 'w11', 'ltsc', 'meting')


@api('wu.overzicht')
def wu_overzicht(c: Ctx, b: dict) -> dict:
    """{release?}: alle klanten met hun computers, beoordeeld op de gekozen update (standaard de nieuwste)."""
    _zet_auth(c)
    from . import h_win11 as W11
    PS.doc()
    orgs, upd, comp = _organisaties(str(b.get('release') or ''))
    alle = [d for o in orgs for d in o['devices']]
    rondes = []
    try:
        rondes = _rondes_met_stand(_rondes())
    except Exception as e:  # noqa: BLE001
        log.info('Windows-updates: rondes lezen: %s', str(e)[:120])
    try:
        doc = _doc()
    except Exception:  # noqa: BLE001
        doc = {}
    mis = sorted(({'name': _JOB['intune'][t]['name'], 'text': x['error']} for t, x in (doc.get('meting') or {}).items()
                  if x.get('error') and (_JOB['intune'].get(t) or {}).get('meting') == 'uit'), key=lambda x: x['name'].lower())
    return {**_stand(), 'auto': doc.get('auto') is not False, 'measureErrors': mis, 'may': is_directie(c.staat), 'datto': bool(_JOB['datto']), 'componentMissing': '' if comp or not _JOB['datto'] else _component_stand()[1], 'dattoError': _JOB['dattoFout'], 'errors': sorted(_JOB['fouten'].values(), key=lambda x: x['name'].lower()), 'noIntune': sorted((x['name'] for x in _JOB['zonder'].values()), key=str.lower),
            'release': upd and {k: upd[k] for k in ('release', 'name', 'kb', 'expedite')}, 'catalog': bool(_JOB['catalogus']),
            'versions': _JOB['versies'] or ['Windows 11, version 25H2'], 'component11Missing': _component_stand(W11.COMPONENT)[1] if _JOB['datto'] else '',
            'componentBeheerMissing': _component_stand(LO.COMPONENT)[1] if _JOB['datto'] else '', 'componentPatchMissing': _component_stand(PS.COMPONENT)[1] if _JOB['datto'] else '',
            'releases': [{k: r[k] for k in ('release', 'name', 'kb', 'expedite')} for r in _JOB['catalogus'][:6]],
            'customers': BH.klanten(orgs, doc) if _JOB['eind'] else [],
            'orgs': [{**o, 'devices': [{k: v for k, v in d.items() if k not in INTERN} for d in o['devices']]} for o in orgs], 'n': _tel(alle), 'days': PS.totaal(), 'rounds': rondes}


@api('wu.componenten')
def wu_componenten(c: Ctx, b: dict) -> dict:
    """Opnieuw in Datto kijken of de componenten klaarstaan."""
    _zet_auth(c)
    from . import h_win11 as W11
    _componenten_vers()
    return {'update': _component_stand()[1], 'w11': _component_stand(W11.COMPONENT)[1], 'beheer': _component_stand(LO.COMPONENT)[1], 'patch': _component_stand(PS.COMPONENT)[1]}


@api('wu.script')
def wu_script(c: Ctx, b: dict) -> dict:
    """{which: 'update' | 'w11' | 'beheer' | 'patch'}: het script voor het Datto-component (om te kopieren)."""
    import sys
    from pathlib import Path
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
    from .h_win11 import SCRIPT as SCRIPT11
    return {'text': (basis / ({'w11': SCRIPT11, 'beheer': LO.SCRIPT, 'patch': PS.SCRIPT}.get(b.get('which'), SCRIPT))).read_text(encoding='utf-8-sig')}


# ---------------------------------------------------------------- rondes (gedeeld)
def _doc(vers: bool = False) -> dict:
    ruw = GEDEELD.lees_raw(SLEUTEL, 0) if vers else GEDEELD.lees_raw(SLEUTEL)
    return json.loads(ruw or '{}')


def _rondes(vers: bool = False) -> list[dict]:
    return _doc(vers).get('rounds') or []


def _doc_zetten(wijzig) -> None:
    """Altijd vers lezen, wijzigen en wegschrijven (collega's delen dit)."""
    with _schrijf:
        doc = _doc(True)
        wijzig(doc)
        doc['rounds'] = (doc.get('rounds') or [])[:12]
        GEDEELD.schrijf_raw(SLEUTEL, json.dumps(doc, ensure_ascii=False, separators=(',', ':')))


def _ronde_zetten(rid: str, wijzig) -> None:
    def zet(doc):
        lijst = doc.setdefault('rounds', [])
        r = next((x for x in lijst if x['id'] == rid), None)
        if r is None:
            r = {'id': rid}
            lijst.insert(0, r)
        wijzig(r)
    _doc_zetten(zet)


def _fouttekst(t: str) -> str:
    t = ms_tekst(t)
    if _ONBEKEND in t.lower():
        return 'Intune biedt deze update nog niet versneld aan. Kies de vorige update, of probeer het over een paar dagen opnieuw.'
    return t


def _rondes_met_stand(lijst: list[dict]) -> list[dict]:
    """Per ronde de stand van nu, beoordeeld op de update van die ronde."""
    from . import h_win11 as W11
    uit, per_release = [], {}
    for r in lijst:
        rel = r.get('release') or ''
        if rel not in per_release:
            per_release[rel] = {d['id']: d for o in _organisaties(rel)[0] for d in o['devices']} if _JOB['eind'] else {}
        nu = per_release[rel]
        kind = r.get('kind') or 'update'
        dev = []
        for d in r.get('devices') or []:
            x = nu.get(d['id'])
            if d.get('error'):
                st, tekst = 'fout', _fouttekst(d['error'])
            elif kind != 'update':
                st, tekst = W11.stand(r, d, x)
            elif x and x['status'] == 'ok' or d.get('done'):
                st, tekst = 'klaar', 'Bijgewerkt.'
            elif d.get('jobOk') is False:
                st, tekst = 'fout', d.get('text') or 'De Datto-job is mislukt.'
            elif x and x['status'] == 'reboot' or d.get('text', '').startswith('Wacht op herstart'):
                st, tekst = 'herstart', 'Geïnstalleerd, wacht op herstart.'
            elif d.get('jobOk'):   # D6: 'geïnstalleerd' of 'geen updates' van de Datto-job is de eindstand (Datto zelf loopt achter)
                st, tekst = 'klaar', d.get('text') or 'Bijgewerkt.'
            elif x and x['away']:
                st, tekst = 'weg', f"Al {x['days']} dagen niet online." if x['days'] is not None else 'Nooit online gezien.'
            else:
                st, tekst = 'bezig', d.get('text') or ('Beleid staat klaar; de computer pakt het op zodra hij online is.' if d['via'] == 'intune' else 'Datto-job gestart.')
            dev.append({'id': d['id'], 'name': d['name'], 'org': d['org'], 'via': d['via'], 'state': st, 'text': tekst, 'build': (x or {}).get('build') or ''})
        uit.append({**{k: r.get(k) for k in ('id', 'at', 'by', 'release', 'name', 'days', 'cleaned', 'notes', 'version', 'start')}, 'kind': kind, 'devices': dev,
                    'n': {s: sum(1 for d in dev if d['state'] == s) for s in ('klaar', 'bezig', 'gepland', 'herstart', 'weg', 'fout')},
                    # D6: Datto-jobs waarvan de uitkomst nog komt (alleen dan hoeft het scherm vaak te vragen)
                    'lopend': sum(1 for d in r.get('devices') or [] if d.get('job') and d.get('jobOk') is None and not d.get('error'))})
    return uit


def _jobs_bijwerken() -> None:
    """Uitkomst van lopende Datto-jobs ophalen (bij elke keer vernieuwen)."""
    from .h_omgevingen import _resultaat
    try:
        lijst = _rondes()
    except Exception:  # noqa: BLE001
        return
    from . import h_win11 as W11
    for r in lijst:   # D6: ook oudere rondes (er staan er hooguit 12; rondes zonder lopende job kosten niets)
        uitkomst = _uitkomst if (r.get('kind') or 'update') == 'update' else W11.uitkomst
        open_ = [d for d in r.get('devices') or [] if d.get('job') and d.get('jobOk') is None and not d.get('error')]
        if not open_:
            continue

        def een(d):
            try:
                return d['id'], _resultaat(d['job'], d['id'][1:] if d['id'].startswith('d') else d.get('uid') or '')
            except Exception as e:  # noqa: BLE001
                log.info('Windows-update: job van %s: %s', d['name'], str(e)[:100])
                return d['id'], None
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix='winjob') as ex:
            nieuw = {i: uitkomst(x) for i, x in ex.map(achtergrond_fn(een), open_) if x}
        nieuw = {i: x for i, x in nieuw.items() if x}
        for d in open_:
            x = nieuw.get(d['id'])
            if x and x.get('build'):
                _DATTO_BUILD[d.get('uid') or d['id'][1:]] = tuple(x['build'])
        if nieuw:
            def zet(q, nieuw=nieuw):
                for d in q.get('devices') or []:
                    if d['id'] in nieuw:
                        d.update({k: v for k, v in nieuw[d['id']].items() if k != 'build'})
            _ronde_zetten(r['id'], zet)
            W11.onthoud(open_, nieuw)


@api('wu.voortgang')
def wu_voortgang(c: Ctx, b: dict) -> dict:
    """Uitkomst van lopende Datto-jobs ophalen; geeft alleen de rondes (licht, het scherm vraagt dit elke minuut)."""
    _zet_auth(c)
    if not _JOB['bezig'] and not _FORCEER['bezig']:
        _jobs_bijwerken()
    return {'rounds': _rondes_met_stand(_rondes()), 'force': dict(_FORCEER)}


def _uitkomst(x: dict) -> dict | None:
    """Uitvoer van het component -> stand van deze computer (None = nog bezig)."""
    t = x.get('output') or ''
    if x.get('ok') is None and x.get('status') not in ('completed', 'expired', 'failed'):
        return None
    m = re.search(r'BUILD=(\d+)\.(\d+)', t)
    uit: dict = {'jobOk': x.get('ok') is not False and 'FOUT' not in t, 'build': [int(m[1]), int(m[2])] if m else None}
    if x.get('status') == 'expired':
        return {'jobOk': False, 'text': 'De Datto-job is verlopen: de computer was niet online.', 'build': None}
    fout = re.search(r'FOUT:?\s*(.+)', t)
    if x.get('ok') is None and uit['jobOk'] and not re.search(r'KLAAR|HERSTART=ja|GEEN-UPDATES', t):   # job klaar zonder uitslag: nooit 'geïnstalleerd' noemen
        from .h_omgevingen import ONBEKEND
        return {'jobOk': False, 'text': ONBEKEND, 'build': None}
    if not uit['jobOk']:
        uit['text'] = (fout[1].strip() if fout else 'De Datto-job is mislukt.')[:200]
    elif 'HERSTART=ja' in t:
        uit['text'] = 'Wacht op herstart.'
    elif 'GEEN-UPDATES' in t:
        uit['text'] = 'Windows Update vindt geen beveiligingsupdates voor deze computer.'
    else:
        uit['text'] = 'Updates geïnstalleerd.'
    return uit


# ---------------------------------------------------------------- forceren
@api('wu.forceer')
def wu_forceer(c: Ctx, b: dict) -> dict:
    """{devices: [id], release: 'JJJJ-MM-DD', days: 0|1|2, policy?: bool}: de update nu laten installeren; herstart afgedwongen na `days` dagen.
    Computers met Datto-patchbeheer alleen met policy=true (spoed): normaal regelt het beleid het."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan updates forceren.')
    try:
        dagen = int(b.get('days'))
    except (TypeError, ValueError):
        dagen = -1
    if dagen not in (0, 1, 2):
        raise ApiFout('Kies na hoeveel dagen de herstart verplicht is: 0, 1 of 2.')
    ids = {str(i) for i in b.get('devices') or []}
    if not _JOB['eind']:
        raise ApiFout('Haal eerst de stand van alle klanten op.')
    rel = str(b.get('release') or '')
    orgs, upd, comp = _organisaties(rel)
    if (upd or {}).get('release', '') != rel:
        raise ApiFout('Deze update staat niet meer in de lijst van Microsoft. Vernieuw het overzicht en kies opnieuw.')
    gekozen = [{**d, 'orgName': o['name']} for o in orgs for d in o['devices'] if d['id'] in ids and d['via'] and d['status'] != 'ok' and (b.get('policy') is True or d['beheer'] != 'datto')]
    if not gekozen:
        raise ApiFout('Bij geen van de gekozen computers kan de update geforceerd worden.')
    rid = _ronde_starten(c, {'kind': 'update', 'release': rel, 'name': (upd or {}).get('name') or '', 'days': dagen}, gekozen, comp)
    n = len({d['orgName'] for d in gekozen})
    c.L(f"Windows-update {rel or ''} geforceerd op {len(gekozen)} computer(s) bij {n} klant(en), herstart binnen {dagen} dag(en).")
    return {'id': rid, 'devices': len(gekozen), 'skipped': len(ids) - len(gekozen)}


def _rol_mist(g) -> bool:
    try:
        rollen = {str(r.get('roleTemplateId') or '') for r in g.all('/me/transitiveMemberOf/microsoft.graph.directoryRole?$select=id,roleTemplateId')}
    except ApiFout:
        return False   # bij GDAP niet altijd op te vragen: dan beslist Microsoft bij het uitvoeren zelf
    return bool(rollen) and not rollen & INTUNE_ROLLEN


@api('wu.vooraf')
def wu_vooraf(c: Ctx, b: dict) -> dict:
    """{devices: [id], kind: 'update' | 'w11' | 'w11check', release?}: nagaan of het straks lukt, zonder iets te wijzigen.
    ok: [{id, name, org, via, note}], not: [{id, name, org, why}], policy: [{id, name, org, note}] = Datto-patchbeheer regelt het, alleen met spoed."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan dit.')
    from . import h_win11 as W11
    from .h_intune import _probeer
    kind = b.get('kind') or 'update'
    veld = {'update': 'via', 'w11': 'via11', 'w11check': 'check11'}[kind]
    reden = 'why' if kind == 'update' else 'why11'
    ids = {str(i) for i in b.get('devices') or []}
    if kind != 'w11check':   # eerst het beleid weten: 'alleen controleren' telt niet als patchbeheer
        PB.haal([d['uid'] for o in _organisaties('')[0] for d in o['devices'] if d['id'] in ids and PB.onzeker(d) and not d['server']])
    orgs, _, comp = _organisaties(str(b.get('release') or ''))
    if kind != 'update':
        comp = _component(W11.COMPONENT)
    wel, niet, beleid, gevraagd = [], [], [], 0
    for o in orgs:
        for d in o['devices']:
            if d['id'] not in ids:
                continue
            rij = {'id': d['id'], 'name': d['name'], 'org': o['name'], 'tid': d['tid'], 'datto': bool(d['uid'] and d['online'] and comp and d['owner'] != 'personal'), 'note': ''}
            if not d[veld] or kind == 'update' and d['status'] == 'ok':
                niet.append({**rij, 'why': 'Is al bijgewerkt.' if kind == 'update' and d['status'] == 'ok' else d[reden] or ('Al gecontroleerd: geschikt.' if kind == 'w11check' and d['elig'] == 'ja' else 'Niet van toepassing.')})
            elif kind == 'update' and d['beheer'] == 'datto':
                t = PB.tekst(d['uid'])
                beleid.append({**rij, 'via': 'datto', 'note': ' '.join(x for x in (f'Beleid: {t}.' if t else '', d['beheerWhy']) if x)})
            else:
                if kind == 'w11' and d['beheer'] == 'datto' and gevraagd < 100:
                    gevraagd += 1
                    if PB.win11_via_beleid(d['uid']):
                        niet.append({**rij, 'why': 'Staat al goedgekeurd in Datto-patchbeheer: dat installeert Windows 11 op het volgende patchmoment.'})
                        continue
                wel.append({**rij, 'via': d[veld] if kind != 'w11check' else 'datto'})
    pad = PROFIEL if kind == 'update' else W11.PROFIEL

    def klant(tid: str) -> str:
        """Leeg = in orde, anders waarom Intune het bij deze klant niet gaat doen."""
        try:
            naam = next(x['org'] for x in wel if x['tid'] == tid)
            cx = _open(c.staat, tid, naam)
            _probeer(cx, lambda: cx.g.all(pad))
            if kind == 'w11':
                ring = W11.uitstel(cx.g)
                if ring:
                    let_op.append({'org': naam, 'text': ring})
            if _rol_mist(cx.g):
                return 'jouw rol bij deze klant mag geen Intune-beleid maken'
            return ''
        except Exception as e:  # noqa: BLE001
            return str(e)[:160]
    let_op: list = []
    tids = sorted({x['tid'] for x in wel if x['via'] == 'intune'})
    with ThreadPoolExecutor(max_workers=5, thread_name_prefix='winvooraf') as ex:
        fout = dict(zip(tids, ex.map(klant, tids)))
    ok = []
    for x in wel:
        if x['via'] == 'intune' and fout.get(x['tid']):
            if not x['datto']:
                niet.append({**x, 'why': 'Intune weigert bij deze klant: ' + fout[x['tid']]})
                continue
            x = {**x, 'via': 'datto', 'note': 'Intune weigert, gaat via Datto.'}
        ok.append(x)
    kaal = ('id', 'name', 'org', 'via', 'note', 'why')
    return {'ok': [{k: v for k, v in x.items() if k in kaal} for x in ok], 'not': [{k: v for k, v in x.items() if k in kaal} for x in niet], 'policy': [{k: v for k, v in x.items() if k in kaal} for x in beleid], 'warn': let_op}


def _ronde_starten(c: Ctx, meta: dict, gekozen: list, comp: str) -> str:
    """Ronde vastleggen en op de achtergrond uitvoeren. Elke computer heeft `via` intune of datto."""
    with _lock:
        if _FORCEER['bezig']:
            raise ApiFout('Er wordt al iets klaargezet. Wacht tot dat klaar is.')
        rid = datetime.now().strftime('%Y%m%d%H%M%S')
        _FORCEER.update(bezig=True, tekst='Voorbereiden', klaar=0, totaal=len(gekozen), fout='', ronde=rid, wat='computers', uitslag=[])
    from .h_omgevingen import _wie
    try:
        wie = _wie() or str((c.staat.auth.account or {}).get('name') or '')
        regels = {d['id']: {'id': d['id'], 'uid': d['uid'], 'name': d['name'], 'org': d['orgName'], 'via': d['via']} for d in gekozen}
        # eerst vastleggen, dan pas doen: ook als de app stopt is te zien wat er gestart is
        _ronde_zetten(rid, lambda r: r.update(meta, at=datetime.now().strftime('%d-%m-%Y %H:%M'), by=wie, devices=list(regels.values()), notes=[]))
    except Exception:
        _FORCEER['bezig'] = False
        raise
    threading.Thread(target=_uitvoeren, args=(c.staat, rid, regels, gekozen, meta, comp), daemon=True, name='winforceer').start()
    return rid


def _uitvoeren(staat, rid: str, regels: dict, gekozen: list, meta: dict, comp: str) -> None:
    from . import h_win11 as W11
    update = meta['kind'] == 'update'
    opm: list[str] = []
    try:
        per: dict = {}
        for d in gekozen:
            if d['via'] == 'intune':
                per.setdefault(d['tid'], []).append(d)
        for tid, dev in per.items():
            _FORCEER['tekst'] = f"Intune: {dev[0]['orgName']}"
            try:
                cx = _open(staat, tid, dev[0]['orgName'])
                if update:
                    gevraagd = meta['release']
                    mis, rel = _met_vorige(cx, dev, gevraagd, meta['days'])
                    meta['used'] = sorted({*(meta.get('used') or []), rel})
                    if rel != gevraagd:   # geldt voor heel Microsoft: de rest van de ronde gaat meteen met deze update
                        x = next(y for y in _JOB['catalogus'] if y['release'] == rel)
                        meta.update(release=rel, name=x['name'])
                        opm.append(f"Intune biedt de update van {_dagtekst(gevraagd)} nog niet versneld aan. Daarom is de update van {_dagtekst(rel)} gebruikt.")
                        log.info('Windows-update forceren: %s geweigerd, %s gebruikt', gevraagd, rel)
                else:
                    mis = W11.intune_plan(cx, dev, meta)
                for i, tekst in mis.items():
                    regels[i]['error'] = tekst
            except Exception as e:  # noqa: BLE001
                log.warning('Windows-update forceren bij %s: %s', dev[0]['orgName'], e)
                for d in dev:
                    regels[d['id']]['error'] = 'Intune: ' + _fouttekst(str(e))[:220]
            for d in dev:   # Intune lukte niet: Datto neemt het over als de computer daar online is
                r = regels[d['id']]
                if r.get('error') and d['uid'] and d['online'] and comp:
                    log.info('Windows-updates: %s naar Datto na %s', d['name'], r.pop('error'))
                    r['via'] = d['via'] = 'datto'
                else:
                    _FORCEER['klaar'] += 1
        from .h_omgevingen import _quickjob
        stop = ''   # het tempo bewaakt h_rmm (100 opdrachten per minuut)
        for d in gekozen:
            if d['via'] != 'datto':
                continue
            if stop:
                regels[d['id']]['error'] = stop
                _FORCEER['klaar'] += 1
                continue
            _FORCEER['tekst'] = f"Datto: {d['name']}"
            try:
                regels[d['id']]['job'] = (
                    _quickjob(d['uid'], f"Windows-update forceren - {d['name']}", comp, {'RebootHours': str(meta['days'] * 24)}) if update
                    else _quickjob(d['uid'], f"Windows 11-upgrade - {d['name']}", comp, W11.variabelen(meta)))['uid']
            except Exception as e:  # noqa: BLE001
                regels[d['id']]['error'] = 'Datto: ' + str(e)[:220]
                if getattr(e, 'status', 0) in (403, 429):   # doorgaan maakt de blokkade alleen langer
                    stop = 'Datto: niet gestart, want Datto RMM laat nu niets meer toe. Probeer het over een paar minuten opnieuw.'
            _FORCEER['klaar'] += 1
    except Exception as e:  # noqa: BLE001
        log.exception('Windows-update forceren')
        _FORCEER['fout'] = str(e)[:200]
        opm.append(str(e)[:200])
    finally:
        try:
            _ronde_zetten(rid, lambda r: r.update({k: meta[k] for k in ('release', 'name', 'used') if update and k in meta}, devices=list(regels.values()), notes=opm))
        except Exception as e:  # noqa: BLE001
            _FORCEER['fout'] = 'De uitkomst kon niet worden opgeslagen: ' + str(e)[:150]
        _FORCEER.update(bezig=False, tekst='')


def _nog_eens(fn, keer: int = 6):
    """Een net gemaakte groep is bij Microsoft soms pas na enkele seconden overal bekend."""
    for i in range(keer):
        try:
            return fn()
        except ApiFout as e:
            if i == keer - 1 or e.status not in (400, 404):
                raise
            time.sleep(3 + 2 * i)


def _naam(rel: str) -> str:
    return f'{VOORVOEGSEL} {rel}'


def _groep(c: Ctx, dev: list, naam: str, uitleg: str) -> tuple[str, dict]:
    """(groep-id, {id: fouttekst}): beveiligingsgroep met deze naam maken of aanvullen met de computers."""
    from .h_intune import _probeer
    g = c.g
    mis: dict = {}

    def groep() -> str:
        best = g.all(f"/groups?$filter=displayName eq '{naam}'&$select=id,displayName,securityEnabled,mailEnabled")
        x = next((y for y in best if y.get('securityEnabled') and not y.get('mailEnabled')), None)
        if x:
            return x['id']
        return g.post('/groups', {'displayName': naam, 'description': uitleg,
                                  'mailNickname': re.sub(r'[^A-Za-z0-9-]', '', naam.replace(' ', '-'))[:60], 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': []})['id']
    gid = _probeer(c, groep)
    al = {m['id'] for m in _nog_eens(lambda: g.all(f'/groups/{gid}/members?$select=id'))}
    erbij = [d for d in dev if d['entraId'] not in al]
    for i in range(0, len(erbij), 20):
        blok = erbij[i:i + 20]
        try:
            _nog_eens(lambda blok=blok: g.patch(f'/groups/{gid}', {'members@odata.bind': [f"https://graph.microsoft.com/v1.0/directoryObjects/{d['entraId']}" for d in blok]}), 4)
        except ApiFout:   # een van de twintig klopt niet: los proberen
            for d in blok:
                try:
                    g.post(f'/groups/{gid}/members/$ref', {'@odata.id': f"https://graph.microsoft.com/v1.0/directoryObjects/{d['entraId']}"})
                except ApiFout as e:
                    if 'already exist' not in str(e).lower():
                        mis[d['id']] = 'Niet in de updategroep gezet: ' + str(e)[:160]
    if dev and len(mis) == len(dev):
        raise ApiFout('geen enkele computer kon in de updategroep worden gezet. ' + next(iter(mis.values())))
    return gid, mis


def _toewijzen(g, pad: str, pid: str, gid: str, soort: str) -> None:
    _nog_eens(lambda: g.post(f'{pad}/{pid}/assign', {'assignments': [{'@odata.type': f'#microsoft.graph.{soort}Assignment',
                                                                      'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': gid}}]}))


def _sync(g, dev: list) -> None:
    """Sneller laten oppakken en het patchniveau laten melden; lukt het niet, dan volgt het vanzelf."""
    def een(d):
        try:
            g.post(f"/deviceManagement/managedDevices/{d['iid']}/syncDevice")
        except ApiFout:
            pass
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix='winsync') as ex:
        list(ex.map(een, dev))


def _intune_forceer(c: Ctx, dev: list, rel: str, dagen: int) -> dict:
    """Groep met de gekozen computers + versneld beleid op die groep. Bestaat het beleid voor deze update al, dan wordt het aangevuld.
    Geeft {id: fouttekst} van computers die niet zijn toegevoegd."""
    from .h_intune import _probeer
    g, naam = c.g, _naam(rel)
    inst = {'@odata.type': 'microsoft.graph.expeditedWindowsQualityUpdateSettings', 'qualityUpdateRelease': f'{rel}T00:00:00Z', 'daysUntilForcedReboot': dagen}

    def beleid() -> tuple[str, bool]:
        p = next((x for x in g.all(PROFIEL) if x.get('displayName') == naam), None)
        if not p:
            return g.post(PROFIEL, {'@odata.type': '#microsoft.graph.windowsQualityUpdateProfile', 'displayName': naam,
                                    'description': 'Gemaakt door Justdata beheer (Windows-updates). Versneld: gaat voor het uitstel in update-ringen.',
                                    'expeditedUpdateSettings': inst, 'roleScopeTagIds': ['0']})['id'], True
        if (p.get('expeditedUpdateSettings') or {}).get('daysUntilForcedReboot') != dagen:
            g.patch(f"{PROFIEL}/{p['id']}", {'@odata.type': '#microsoft.graph.windowsQualityUpdateProfile', 'displayName': naam, 'expeditedUpdateSettings': inst})
        return p['id'], False
    pid, nieuw = _probeer(c, beleid)   # eerst het beleid: weigert Microsoft de update, dan blijft er geen lege groep achter
    try:
        gid, mis = _groep(c, dev, naam, 'Gemaakt door Justdata beheer: computers die deze beveiligingsupdate versneld krijgen. Mag weg als de update overal op staat.')
        _toewijzen(g, PROFIEL, pid, gid, 'windowsQualityUpdateProfile')
    except Exception:
        if nieuw:
            try:
                g.delete(f'{PROFIEL}/{pid}')
            except ApiFout as e:
                log.info('Versneld beleid zonder groep niet weggehaald: %s', e)
        raise
    _sync(g, [d for d in dev if d['id'] not in mis])
    return mis


def _dagtekst(rel: str) -> str:
    return f'{int(rel[8:])} {MAANDEN[int(rel[5:7]) - 1]}'


def _met_vorige(c: Ctx, dev: list, rel: str, dagen: int) -> tuple[dict, str]:
    """Als _intune_forceer, maar kent Intune de update nog niet, dan de vorige. Geeft ook welke update het geworden is."""
    while True:
        try:
            return _intune_forceer(c, dev, rel, dagen), rel
        except ApiFout as e:
            if _ONBEKEND not in str(e).lower():
                raise
            _GEWEIGERD[rel] = time.time()
            vorige = _vorige(rel)
            if not vorige:
                raise
            rel = vorige['release']


@api('wu.opruimen')
def wu_opruimen(c: Ctx, b: dict) -> dict:
    """{id}: het versnelde beleid en de updategroep van een ronde weghalen bij de klanten (stopt computers die nog niet begonnen zijn)."""
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan dit.')
    if _FORCEER['bezig'] or _JOB['bezig']:
        raise ApiFout('Er loopt nog iets op de achtergrond. Probeer het daarna opnieuw.')
    from . import h_win11 as W11
    r = next((x for x in _rondes(True) if x['id'] == b.get('id')), None)
    kind = (r or {}).get('kind') or 'update'
    if not r or kind == 'w11check' or kind == 'update' and not re.fullmatch(r'\d{4}-\d\d-\d\d', r.get('release') or ''):
        raise ApiFout('Deze ronde is niet gevonden.')
    namen = {d['org'] for d in r['devices'] if d['via'] == 'intune'}
    onze, pad, weg, fouten = ({_naam(x) for x in {*(r.get('used') or []), r['release']}}, PROFIEL, 0, []) if kind == 'update' else ({W11.naam(r)}, W11.PROFIEL, 0, [])
    gevonden = {k['orgName'] for k in _JOB['intune'].values()}
    fouten += [f'{n}: niet in het overzicht (vernieuw eerst)' for n in sorted(namen - gevonden)]
    for tid, k in list(_JOB['intune'].items()):
        if k['orgName'] not in namen:
            continue
        try:
            g = _open(c.staat, tid, k['name']).g
            for p in g.all(pad):
                if p.get('displayName') in onze:   # alleen wat de app zelf heeft gemaakt
                    g.delete(f"{pad}/{p['id']}")
            for naam in onze:
                for x in g.all(f"/groups?$filter=displayName eq '{naam}'&$select=id,displayName"):
                    if x.get('displayName') == naam:
                        g.delete(f"/groups/{x['id']}")
            weg += 1
        except Exception as e:  # noqa: BLE001
            fouten.append(f"{k['orgName']}: {str(e)[:140]}")
    if kind == 'w11':
        fouten += W11.annuleren(r)
    if not fouten:
        nu = datetime.now().strftime('%d-%m-%Y %H:%M')

        def zet(doc):
            for x in doc.get('rounds') or []:   # rondes met hetzelfde beleid bij dezelfde klanten zijn nu ook weg
                zelfde = kind == 'update' and (x.get('kind') or 'update') == 'update' and x.get('release') == r['release']
                if x['id'] == r['id'] or zelfde and {d['org'] for d in x.get('devices') or [] if d['via'] == 'intune'} <= namen:
                    x['cleaned'] = nu
        _doc_zetten(zet)
    wat = f"Versneld updatebeleid {r['release']}" if kind == 'update' else 'Geplande Windows 11-upgrade'
    c.L(f"{wat} gestopt bij {len({d['org'] for d in r['devices']})} klant(en)." + (f' Niet gelukt: {len(fouten)}.' if fouten else ''))
    return {'done': weg, 'errors': fouten}
