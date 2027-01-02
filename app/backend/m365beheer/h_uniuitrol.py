"""v2.173: UniView Endpoint Backup (pc-back-up) uitrollen op computers, altijd onder de organisatie van de klant zelf.

Hoe het werkt (documentatie van Kaseya/Datto, 2-1-2027):
- Een uitrolcode (Deployment token) hoort in UniView vast bij een organisatie, opslaglocatie, licentie en back-upbeleid. De organisatie is later niet te
  wijzigen. Een code maken kan alleen in UniView zelf (Endpoint Backup > Deployment Tokens); de openbare API kan het niet. Dat is een keer per klant.
- Installeren: het component 'Datto Endpoint Backup Agent v2 [WIN]' uit de ComStore van Datto RMM met de code in usrDEBToken. De standaardactie van het
  component is installeren, daarom gaat usrAction niet mee.
- Controle: GET /api/epb/v1/assets geeft per computer de organisatie (customerName). Staat een computer die met deze code is uitgerold onder een andere
  organisatie, dan is de code verkeerd en rolt de app er niet mee verder uit.
Codes staan alleen in de verborgen gedeelde lijst ('uniview-codes'), gaan nooit terug naar het scherm en nooit in een logboek.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from . import h_backup as B
from .clients import ApiFout, parallel
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
COMPONENT = 'Datto Endpoint Backup Agent v2 [WIN]'
_COMP = re.compile(r'^(?!.*monitor).*endpoint\s*backup.*\bv2\b', re.I)
NIEUW_DAGEN, WACHT_DAGEN, MAX = 30, 7, 100
_ASSETS: dict = {}


def _lees(naam: str, vers: bool = False) -> dict:
    w = B.GEDEELD.lees_raw(naam, 0 if vers else 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def kort(naam: str) -> str:
    """Computernaam om te vergelijken: zonder domein, kleine letters."""
    return str(naam or '').strip().split('.')[0].lower()


def zelfde_org(a: str, b: str) -> bool:
    return bool(a and b) and ' '.join(a.lower().split()) == ' '.join(b.lower().split())


def _assets(vers: bool = False) -> list[dict]:
    w = _ASSETS.get('w')
    if w and not vers and time.time() - w[0] < 60:
        return w[1]
    l = B._ut_alle('/api/epb/v1/assets')
    _ASSETS['w'] = (time.time(), l)
    return l


def component(vers: bool = False) -> dict | None:
    from . import h_omgevingen as O
    return next((x for x in O._componentenlijst(vers) if _COMP.search(x['name'])), None)


def _bedrijf(c: Ctx, b: dict) -> tuple[int, str]:
    from . import h_rmm as R
    if b.get('companyId') not in (None, ''):
        return int(b['companyId']), str(b.get('company') or '')
    x = R._bedrijf(str(b.get('siteUid') or ''), str(b.get('site') or '')) if b.get('siteUid') else None
    if not x:
        raise ApiFout('Kies eerst de klant. Bij deze computer kon de app de klant niet vinden; koppel de site in Datto RMM aan het bedrijf in Autotask.')
    return int(x['id']), str(b.get('company') or x['name'])


def _dagen(w) -> float | None:
    if w in (None, ''):
        return None
    t = datetime.fromtimestamp(int(w) / 1000, timezone.utc) if str(w).isdigit() else B._tijd(w)
    return (datetime.now(timezone.utc) - t).total_seconds() / 86400 if t else None


def beoordeel(d: dict, org: str, naam_klant: str, assets: list[dict], elders: dict, job: dict | None) -> dict:
    """Stand van een computer. state: ok | let | fout | bezig | geen | elders; weg = uitrollen kan (niet al beveiligd)."""
    from .h_rmm import zelfde_naam
    alle = [a for a in assets if kort(a.get('name')) == kort(d['name'])]
    mijn = [a for a in alle if (zelfde_org(a.get('customerName') or '', org) if org else zelfde_naam(a.get('customerName') or '', naam_klant))]
    if mijn:
        a = max(mijn, key=lambda x: str(x.get('createdTimestamp') or ''))
        ok_t = B._tijd(a.get('lastSuccessfulBackupTimestamp'))
        if a.get('backupEnabled') is False:
            return {'state': 'let', 'text': 'In UniView, maar de back-up staat uit'}
        if not ok_t:
            return {'state': 'bezig', 'text': 'In UniView, de eerste back-up loopt nog'}
        oud = (datetime.now(timezone.utc) - ok_t).days
        return {'state': 'ok' if oud < 3 else 'let', 'text': f"Laatste back-up {ok_t.astimezone():%d-%m-%Y %H:%M}", 'last': ok_t.isoformat()}
    if job:
        sinds = _dagen(job.get('at')) or 0
        anders = [a for a in alle if (B._tijd(a.get('createdTimestamp')) or datetime.min.replace(tzinfo=timezone.utc)) >= (B._tijd(job.get('at')) or datetime.max.replace(tzinfo=timezone.utc)) - timedelta(minutes=5)]
        if anders:
            return {'state': 'fout', 'text': f"Staat in UniView onder '{anders[0].get('customerName')}', niet onder '{org or naam_klant}'", 'org': anders[0].get('customerName') or ''}
        return {'state': 'bezig' if sinds < WACHT_DAGEN else 'let', 'text': 'Uitrol gestart, nog niet in UniView' + (f' (al {int(sinds)} dagen)' if sinds >= 1 else '') + ('' if d.get('online') else '. De computer staat uit')}
    if e := elders.get(kort(d['name'])):
        return {'state': 'elders', 'text': f'Heeft al back-up via {e}'}
    return {'state': 'geen', 'text': 'Nog geen pc-back-up'}


def _elders(naam_klant: str) -> dict:
    """Computers die al via Datto (Endpoint Backup of BCDR) een back-up hebben: niet dubbel uitrollen. Leeg zolang het overzicht nog niet is opgehaald."""
    from .h_rmm import zelfde_naam
    uit = {}
    for k in B._stand()['customers']:
        if zelfde_naam(k['name'], naam_klant):
            uit.update({kort(it['name']): it['source'] for it in k['items'] if it['source'] in ('Datto Endpoint Backup', 'Datto BCDR') and it.get('kind') != 'Appliance'})
    return uit


@api('bk.uitrol')
def uitrol(c: Ctx, b: dict) -> dict:
    """{companyId | siteUid, company?, fresh?}: computers van de klant met hun back-up, en of uitrollen kan."""
    from . import h_rmm as R
    B._zet_auth(c)
    if not R._sleutels():
        raise ApiFout('Datto RMM is nog niet gekoppeld (Instellingen > Datto RMM). Zonder die koppeling kan de app niets op computers installeren.')
    if not B._sleutels('unitrends'):
        raise ApiFout('UniView is nog niet gekoppeld (Instellingen > Back-up). Zonder die koppeling kan de app niet controleren of de back-up onder de juiste klant staat.')
    cid, naam = _bedrijf(c, b)
    vers = bool(b.get('fresh'))
    w = parallel({'dev': lambda: API['rmm.siteapparaten'](c, {'companyId': cid, 'companyName': naam, 'fresh': vers}), 'ass': lambda: _assets(vers), 'comp': lambda: component(vers),
                  'kl': lambda: B._ut_alle('/v1/customers')})
    codes, jobs = _lees('uniview-codes', vers), _lees('uniview-uitrol', vers)
    code = codes.get(str(cid)) or {}
    orgs = sorted({str(k.get('name') or '').strip() for k in w['kl']} | {str(a.get('customerName') or '').strip() for a in w['ass']} - {''}, key=str.lower)
    orgs = [o for o in orgs if o]
    elders, lijst, niet = _elders(naam), [], {'server': 0, 'anders': 0}
    ruw = {d['uid']: d for d in R._apparaten()}
    for d in w['dev'].get('devices') or []:
        os_ = f"{d.get('type') or ''} {d.get('os') or ''}"
        if re.search(r'server', os_, re.I):
            niet['server'] += 1
            continue
        if not re.search(r'windows', d.get('os') or '', re.I):
            niet['anders'] += 1
            continue
        oud = _dagen((ruw.get(d['uid']) or {}).get('created'))
        lijst.append({**{k: d.get(k) for k in ('uid', 'name', 'user', 'online', 'lastSeen', 'os')}, 'isNew': oud is not None and oud <= NIEUW_DAGEN,
                      **beoordeel(d, code.get('org') or '', naam, w['ass'], elders, jobs.get(d['uid']))})
    mis = next((d for d in lijst if d['state'] == 'fout'), None)
    volg = {'fout': 0, 'geen': 1, 'let': 2, 'bezig': 3, 'elders': 4, 'ok': 5}
    lijst.sort(key=lambda d: (volg[d['state']], not d['isNew'], d['name'].lower()))
    past = [o for o in orgs if R.zelfde_naam(o, naam)]
    return {'companyId': cid, 'company': naam, 'devices': lijst, 'skipped': niet, 'orgs': orgs, 'orgSuggest': past[0] if len(past) == 1 else '', 'component': bool(w['comp']), 'componentName': COMPONENT,
            'code': {k: code.get(k) for k in ('org', 'by', 'at')} if code.get('token') else None, 'wrong': {'name': mis['name'], 'org': mis['org']} if mis else None, 'portal': B.PORTAL_STD['unitrends'],
            'noBackupList': not B._stand()['sources']}


@api('bk.uitrol.code')
def uitrol_code(c: Ctx, b: dict) -> dict:
    """{companyId, company, org, token} of {companyId, weg: true}: de uitrolcode van een klant bewaren (gedeeld met collega's) of weghalen."""
    B._zet_auth(c)
    cid, naam = _bedrijf(c, b)
    if b.get('weg'):
        B.wijzig_vers('uniview-codes', lambda d: d.pop(str(cid), None) and None)
        c.L(f'UniView: uitrolcode van {naam} weggehaald.')
        return {}
    org, token = str(b.get('org') or '').strip(), str(b.get('token') or '').strip()
    if not org:
        raise ApiFout('Kies de organisatie in UniView waar de computers onder moeten komen.')
    if not re.match(r'^[A-Za-z0-9._~+/=:-]{16,4000}$', token):
        raise ApiFout('Dit lijkt geen uitrolcode. Kopieer hem in UniView bij Endpoint Backup > Deployment Tokens en plak hem hier in zijn geheel.')
    from .h_omgevingen import _wie
    nieuw = {'token': token, 'org': org, 'company': naam, 'by': _wie(), 'at': datetime.now(timezone.utc).isoformat()}

    def zet(d: dict) -> bool:
        for k, v in d.items():
            if k != str(cid) and v.get('token') == token:
                raise ApiFout(f"Deze code is al in gebruik voor {v.get('company') or 'een andere klant'}. Elke klant heeft een eigen code; maak er in UniView een aan voor '{org}'.")
        oud = (d.get(str(cid)) or {}).get('token')
        d[str(cid)] = nieuw
        return bool(oud and oud != token)
    if B.wijzig_vers('uniview-codes', zet):   # andere code: eerdere uitrol van deze klant telt niet meer als bewijs dat de code verkeerd is
        B.wijzig_vers('uniview-uitrol', lambda d: [d.pop(u) for u in [u for u, j in d.items() if str(j.get('cid')) == str(cid)]] and None)
    c.L(f"UniView: uitrolcode voor {naam} bewaard (organisatie '{org}').")
    return {}


@api('bk.uitrol.start')
def uitrol_start(c: Ctx, b: dict) -> dict:
    """{companyId, company, devices: [uid], ticketId?, ticketNumber?}: pc-back-up installeren op gekozen computers van deze klant."""
    st = uitrol(c, {**b, 'fresh': True})
    cid, naam = st['companyId'], st['company']
    code = _lees('uniview-codes').get(str(cid)) or {}
    if not code.get('token'):
        raise ApiFout('Vul eerst de uitrolcode van deze klant in.')
    if st['wrong']:
        raise ApiFout(f"{st['wrong']['name']} is met deze code onder '{st['wrong']['org']}' gekomen in plaats van '{code['org']}'. Vul eerst de goede code in; er is niets gestart.")
    k = component()
    if not k:
        raise ApiFout(f"Het component '{COMPONENT}' staat nog niet in jullie Datto RMM. Voeg het eenmalig toe: Automation > ComStore > zoek op Endpoint Backup > Add.")
    wil = set(b.get('devices') or [])
    kies = [d for d in st['devices'] if d['uid'] in wil]
    if not kies:
        raise ApiFout('Kies minstens één computer van deze klant.')
    if len(kies) > MAX:
        raise ApiFout(f'Kies hooguit {MAX} computers per keer. Er is nog niets gestart.')
    al = [d['name'] for d in kies if d['state'] in ('ok', 'elders')]
    if al:
        raise ApiFout(f"Al beveiligd: {', '.join(al[:5])}{' en meer' if len(al) > 5 else ''}. Haal die uit de keuze; er is nog niets gestart.")
    var = next((v for v in k['variables'] if 'debtoken' in v.lower()), 'usrDEBToken')
    r = API['rmm.job.start'](c, {'devices': [{'uid': d['uid'], 'name': d['name']} for d in kies], 'components': [{'uid': k['uid'], 'name': 'Pc-back-up (UniView)'}], 'variables': {var: code['token']},
                                 'ticketId': b.get('ticketId'), 'ticketNumber': b.get('ticketNumber')})
    gestart = {j['device'] for j in r['jobs']}
    if gestart:
        nu = datetime.now(timezone.utc).isoformat()

        def erbij(d: dict) -> None:
            for u in [u for u, j in d.items() if (_dagen(j.get('at')) or 0) >= 90]:
                d.pop(u)
            d.update({x['uid']: {'at': nu, 'cid': cid, 'name': x['name'], 'org': code['org']} for x in kies if x['uid'] in gestart})
        B.wijzig_vers('uniview-uitrol', erbij)
    c.L(f"UniView pc-back-up voor {naam}: gestart op {len(gestart)} computer(s), organisatie '{code['org']}'.")
    return r
